param(
    [ValidateSet("auto", "conda", "venv")]
    [string] $EnvMode = "auto",

    [ValidateSet("auto", "cuda", "cpu")]
    [string] $TorchMode = "auto",

    [Alias("BootstrapMiniconda")]
    [switch] $BootstrapMiniforge,

    [string] $BootstrapCondaRoot = $(Join-Path (Join-Path $env:LOCALAPPDATA "NebulaMissionConsole") "bootstrap\Miniforge3"),

    [switch] $ForceRecreate
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$requirementsFile = Join-Path $scriptDir "requirements.txt"
$condaEnvPath = Join-Path $scriptDir ".conda-env"
$venvPath = Join-Path $scriptDir ".venv"
$setupReportPath = Join-Path $scriptDir "setup_report.json"
$setupLogPath = Join-Path $scriptDir "setup_project_env.log"
$env:PYTHONNOUSERSITE = "1"

$torchVersion = "2.10.0"
$torchvisionVersion = "0.25.0"
$torchaudioVersion = "2.10.0"
$cudaIndexUrl = "https://download.pytorch.org/whl/cu130"
$cpuIndexUrl = "https://download.pytorch.org/whl/cpu"
$bootstrapInstallerUrl = "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Windows-x86_64.exe"
$bootstrapChannels = @("conda-forge")
$extraPackages = @(
    "babel",
    "python-dateutil",
    "requests",
    "uritemplate",
    "httpx",
    "pyyaml",
    "typer",
    "jinja2",
    "pydantic"
)

$setupReport = [ordered]@{
    timestamp_utc = (Get-Date).ToUniversalTime().ToString("s") + "Z"
    env_mode_requested = $EnvMode
    torch_mode_requested = $TorchMode
    env_backend = $null
    env_path = $null
    env_python = $null
    torch_mode_effective = $null
    conda_executable = $null
    python_launcher = $null
    nvidia_smi_found = $false
    nvidia_detected = $false
    torch_version = $null
    torch_cuda_build = $null
    cuda_available = $null
    gpu_name = $null
}

function Get-CommandSource {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Name
    )

    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($null -eq $command) {
        return $null
    }
    return $command.Source
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [string] $FilePath,

        [Parameter(Mandatory = $true)]
        [string[]] $Arguments,

        [Parameter(Mandatory = $true)]
        [string] $Description
    )

    Write-Host "==> $Description"
    $previousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $FilePath @Arguments
    } finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($LASTEXITCODE -ne 0) {
        throw "$Description failed (exit code $LASTEXITCODE)."
    }
}

function Invoke-Capture {
    param(
        [Parameter(Mandatory = $true)]
        [string] $FilePath,

        [Parameter(Mandatory = $true)]
        [string[]] $Arguments
    )

    $output = & $FilePath @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        $joined = ($output | Out-String).Trim()
        throw "Command failed: $FilePath $($Arguments -join ' ')`n$joined"
    }
    return ($output | Out-String).Trim()
}

function Resolve-PythonLauncher {
    $candidates = @()
    $pySource = Get-CommandSource "py"
    if ($pySource) {
        $candidates += @{
            name = "py"
            file = $pySource
            args = @("-3")
        }
    }

    $pythonSource = Get-CommandSource "python"
    if ($pythonSource) {
        $candidates += @{
            name = "python"
            file = $pythonSource
            args = @()
        }
    }

    foreach ($candidate in $candidates) {
        try {
            $versionText = Invoke-Capture -FilePath $candidate.file -Arguments ($candidate.args + @("-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"))
            $version = [Version]("$versionText.0")
            if ($version -ge [Version]"3.10.0") {
                return $candidate
            }
        } catch {
            continue
        }
    }

    return $null
}

function Get-NvidiaSmiSource {
    $nvidia = Get-CommandSource "nvidia-smi"
    if (-not $nvidia) {
        return $null
    }

    try {
        Invoke-Capture -FilePath $nvidia -Arguments @("--query-gpu=name", "--format=csv,noheader") | Out-Null
        return $nvidia
    } catch {
        return $null
    }
}

function Resolve-CondaExecutable {
    $conda = Get-CommandSource "conda"
    if ($conda) {
        return $conda
    }

    foreach ($candidate in @(
        (Join-Path $BootstrapCondaRoot "condabin\conda.bat"),
        (Join-Path $BootstrapCondaRoot "Scripts\conda.exe"),
        (Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA "NebulaMissionConsole") "bootstrap\Miniconda3") "condabin\conda.bat"),
        (Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA "NebulaMissionConsole") "bootstrap\Miniconda3") "Scripts\conda.exe")
    )) {
        if (Test-Path $candidate) {
            return $candidate
        }
    }

    return $null
}

function Bootstrap-CondaRuntime {
    $existing = Resolve-CondaExecutable
    if ($existing) {
        return $existing
    }

    Write-Host "==> Bootstrapping Miniforge because neither Conda nor a suitable Python launcher was found."
    Write-Host "    Installer source: $bootstrapInstallerUrl"

    $bootstrapParent = Split-Path -Parent $BootstrapCondaRoot
    if (-not (Test-Path $bootstrapParent)) {
        New-Item -ItemType Directory -Path $bootstrapParent -Force | Out-Null
    }

    $installerPath = Join-Path $env:TEMP "Miniforge3-Windows-x86_64.exe"
    Invoke-WebRequest -Uri $bootstrapInstallerUrl -OutFile $installerPath

    $installArgs = @(
        "/InstallationType=JustMe",
        "/RegisterPython=0",
        "/AddToPath=0",
        "/S",
        "/D=$BootstrapCondaRoot"
    )
    $process = Start-Process -FilePath $installerPath -ArgumentList $installArgs -PassThru -Wait
    if ($process.ExitCode -ne 0) {
        throw "Miniforge silent install failed with exit code $($process.ExitCode)."
    }

    Remove-Item -LiteralPath $installerPath -Force -ErrorAction SilentlyContinue

    $conda = Resolve-CondaExecutable
    if (-not $conda) {
        throw "Miniforge bootstrap finished, but conda executable was not found."
    }
    return $conda
}

function Ensure-DirectoryAbsent {
    param(
        [Parameter(Mandatory = $true)]
        [string] $PathToRemove
    )

    if (Test-Path $PathToRemove) {
        Remove-Item -LiteralPath $PathToRemove -Recurse -Force
    }
}

function Create-CondaEnv {
    param(
        [Parameter(Mandatory = $true)]
        [string] $CondaExecutable
    )

    if ($ForceRecreate) {
        Ensure-DirectoryAbsent -PathToRemove $condaEnvPath
    }

    $createArgs = @(
        "create",
        "--override-channels"
    )
    foreach ($channel in $bootstrapChannels) {
        $createArgs += @("-c", $channel)
    }
    $createArgs += @(
        "-p",
        $condaEnvPath,
        "python=3.11",
        "-y"
    )

    Invoke-Checked -FilePath $CondaExecutable -Arguments $createArgs -Description "Creating Conda project environment at $condaEnvPath"
    return (Join-Path $condaEnvPath "python.exe")
}

function Create-Venv {
    param(
        [Parameter(Mandatory = $true)]
        [hashtable] $PythonLauncher
    )

    if ($ForceRecreate) {
        Ensure-DirectoryAbsent -PathToRemove $venvPath
    }

    $venvPython = Join-Path $venvPath "Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        Invoke-Checked -FilePath $PythonLauncher.file -Arguments ($PythonLauncher.args + @("-m", "venv", $venvPath)) -Description "Creating venv project environment at $venvPath"
    } else {
        Write-Host "==> Reusing existing venv at $venvPath"
    }
    return $venvPython
}

function Invoke-EnvPython {
    param(
        [Parameter(Mandatory = $true)]
        [string] $PythonExe,

        [Parameter(Mandatory = $true)]
        [string[]] $Arguments,

        [Parameter(Mandatory = $true)]
        [string] $Description
    )

    Invoke-Checked -FilePath $PythonExe -Arguments $Arguments -Description $Description
}

function Get-TorchRuntimeInfo {
    param(
        [Parameter(Mandatory = $true)]
        [string] $PythonExe
    )

    $json = Invoke-Capture -FilePath $PythonExe -Arguments @(
        "-c",
        "import json, sys, torch; print(json.dumps({'python': sys.executable, 'torch_version': torch.__version__, 'torch_cuda_build': torch.version.cuda, 'cuda_available': bool(torch.cuda.is_available()), 'device_count': int(torch.cuda.device_count()), 'gpu_name': (torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'n/a')}))"
    )
    return ($json | ConvertFrom-Json)
}

function Install-Torch {
    param(
        [Parameter(Mandatory = $true)]
        [string] $PythonExe,

        [Parameter(Mandatory = $true)]
        [ValidateSet("cuda", "cpu")]
        [string] $Mode
    )

    $args = @(
        "-m",
        "pip",
        "install",
        "torch=$torchVersion".Replace("=", "=="),
        "torchvision=$torchvisionVersion".Replace("=", "=="),
        "torchaudio=$torchaudioVersion".Replace("=", "=="),
        "--index-url",
        $(if ($Mode -eq "cuda") { $cudaIndexUrl } else { $cpuIndexUrl })
    )

    Invoke-EnvPython -PythonExe $PythonExe -Arguments $args -Description "Installing $Mode PyTorch wheels"
}

try {
    try {
        Start-Transcript -Path $setupLogPath -Force | Out-Null
    } catch {
    }

    $pythonLauncher = Resolve-PythonLauncher
    if ($pythonLauncher) {
        $setupReport.python_launcher = if ($pythonLauncher.args.Count -gt 0) {
            "$($pythonLauncher.file) $($pythonLauncher.args -join ' ')"
        } else {
            $pythonLauncher.file
        }
    }

    $nvidiaSmi = Get-NvidiaSmiSource
    if ($nvidiaSmi) {
        $setupReport.nvidia_smi_found = $true
        $setupReport.nvidia_detected = $true
    }

    $condaExecutable = Resolve-CondaExecutable
    $shouldBootstrapCondaRuntime = $BootstrapMiniforge.IsPresent -or (($EnvMode -eq "auto") -and (-not $condaExecutable) -and (-not $pythonLauncher))

    if (($EnvMode -eq "conda") -and (-not $condaExecutable)) {
        $shouldBootstrapCondaRuntime = $true
    }

    if ($shouldBootstrapCondaRuntime) {
        $condaExecutable = Bootstrap-CondaRuntime
    }

    if ($condaExecutable) {
        $setupReport.conda_executable = $condaExecutable
    }

    $envBackend = $null
    switch ($EnvMode) {
        "conda" {
            if (-not $condaExecutable) {
                throw "Conda was requested, but no conda executable is available."
            }
            $envBackend = "conda"
        }
        "venv" {
            if (-not $pythonLauncher) {
                throw "venv was requested, but no suitable Python 3 launcher was found."
            }
            $envBackend = "venv"
        }
        default {
            if ($condaExecutable) {
                $envBackend = "conda"
            } elseif ($pythonLauncher) {
                $envBackend = "venv"
            } else {
                throw "No usable environment backend was found."
            }
        }
    }

    $envPython = $null
    if ($envBackend -eq "conda") {
        $envPython = Create-CondaEnv -CondaExecutable $condaExecutable
        $setupReport.env_path = $condaEnvPath
    } else {
        $envPython = Create-Venv -PythonLauncher $pythonLauncher
        $setupReport.env_path = $venvPath
    }
    $setupReport.env_backend = $envBackend
    $setupReport.env_python = $envPython

    Invoke-EnvPython -PythonExe $envPython -Arguments @("-m", "pip", "install", "--upgrade", "pip") -Description "Upgrading pip"
    Invoke-EnvPython -PythonExe $envPython -Arguments @("-m", "pip", "install", "-r", $requirementsFile) -Description "Installing app requirements"
    Invoke-EnvPython -PythonExe $envPython -Arguments (@("-m", "pip", "install") + $extraPackages) -Description "Installing explicitly pinned transitive packages"

    $effectiveTorchMode = $TorchMode
    if ($effectiveTorchMode -eq "auto") {
        $effectiveTorchMode = if ($setupReport.nvidia_detected) { "cuda" } else { "cpu" }
    }

    if ($effectiveTorchMode -eq "cuda") {
        try {
            Install-Torch -PythonExe $envPython -Mode "cuda"
            $runtimeInfo = Get-TorchRuntimeInfo -PythonExe $envPython
            if (-not $runtimeInfo.cuda_available) {
                if ($TorchMode -eq "auto") {
                    Write-Warning "CUDA wheels installed, but runtime CUDA is unavailable. Falling back to CPU wheels."
                    Install-Torch -PythonExe $envPython -Mode "cpu"
                    $effectiveTorchMode = "cpu"
                } else {
                    throw "CUDA torch installed, but torch.cuda.is_available() is False."
                }
            }
        } catch {
            if ($TorchMode -eq "auto") {
                Write-Warning "CUDA setup failed in auto mode. Falling back to CPU wheels. $($_.Exception.Message)"
                Install-Torch -PythonExe $envPython -Mode "cpu"
                $effectiveTorchMode = "cpu"
            } else {
                throw
            }
        }
    }

    if ($effectiveTorchMode -eq "cpu") {
        Install-Torch -PythonExe $envPython -Mode "cpu"
    }

    Invoke-EnvPython -PythonExe $envPython -Arguments @("-m", "pip", "check") -Description "Running pip check"
    $runtimeInfo = Get-TorchRuntimeInfo -PythonExe $envPython

    $setupReport.torch_mode_effective = $effectiveTorchMode
    $setupReport.torch_version = $runtimeInfo.torch_version
    $setupReport.torch_cuda_build = $runtimeInfo.torch_cuda_build
    $setupReport.cuda_available = $runtimeInfo.cuda_available
    $setupReport.gpu_name = $runtimeInfo.gpu_name

    $setupReport | ConvertTo-Json -Depth 4 | Set-Content -Path $setupReportPath -Encoding UTF8

    Write-Host "==> Verification"
    Write-Host "python $($runtimeInfo.python)"
    Write-Host "torch $($runtimeInfo.torch_version)"
    Write-Host "torch_cuda_build $($runtimeInfo.torch_cuda_build)"
    Write-Host "cuda_available $($runtimeInfo.cuda_available)"
    Write-Host "gpu $($runtimeInfo.gpu_name)"
    Write-Host ""
    Write-Host "Project environment is ready."
    Write-Host "Backend: $envBackend"
    Write-Host "Torch mode: $effectiveTorchMode"
    Write-Host "Setup report: $setupReportPath"
    Write-Host "Setup log: $setupLogPath"
    Write-Host "Launch the app with .\start_app.vbs or .\start_app.bat"
} catch {
    Write-Host ""
    Write-Host "Project environment setup failed." -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Setup log: $setupLogPath"
    exit 1
} finally {
    try {
        Stop-Transcript | Out-Null
    } catch {
    }
}
