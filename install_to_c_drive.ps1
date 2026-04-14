param(
    [string] $TargetDir = "C:\NebulaMissionConsole",
    [switch] $SkipEnvSetup,
    [switch] $SkipStartupInstall,
    [switch] $SkipDesktopShortcut,
    [ValidateSet("auto", "conda", "venv")]
    [string] $EnvMode = "auto",
    [ValidateSet("auto", "cuda", "cpu")]
    [string] $TorchMode = "auto",
    [Alias("BootstrapMiniconda")]
    [switch] $BootstrapMiniforge
)

$ErrorActionPreference = "Stop"

$sourceDir = $PSScriptRoot
$targetDir = [System.IO.Path]::GetFullPath($TargetDir)
$logPath = Join-Path $sourceDir "install_to_c_drive.log"
$startupInstallStatus = "installed"
$desktopShortcutStatus = "installed"
$excludedNames = @(
    ".git",
    ".conda-env",
    ".venv",
    "venv",
    "__pycache__",
    "data"
)

function Test-IsExcluded {
    param([string] $Name)
    return $excludedNames -contains $Name
}

function Copy-ProjectTree {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Source,
        [Parameter(Mandatory = $true)]
        [string] $Destination
    )

    Get-ChildItem -LiteralPath $Source -Force | ForEach-Object {
        if (Test-IsExcluded $_.Name) {
            return
        }

        $destPath = Join-Path $Destination $_.Name
        if ($_.PSIsContainer) {
            New-Item -ItemType Directory -Path $destPath -Force | Out-Null
            Copy-ProjectTree -Source $_.FullName -Destination $destPath
            return
        }

        Copy-Item -LiteralPath $_.FullName -Destination $destPath -Force
    }
}

function Invoke-InstallerScript {
    param(
        [Parameter(Mandatory = $true)]
        [string] $ScriptPath,

        [Parameter(Mandatory = $true)]
        [string] $FriendlyName
    )

    if (-not (Test-Path $ScriptPath)) {
        throw "$FriendlyName script not found in $targetDir"
    }

    & powershell -NoProfile -ExecutionPolicy Bypass -File $ScriptPath
    if ($LASTEXITCODE -ne 0) {
        throw "$FriendlyName failed."
    }
}

function Get-SourceGitCommit {
    if (-not (Test-Path -LiteralPath (Join-Path $sourceDir ".git"))) {
        return ""
    }
    $gitCommand = Get-Command git -ErrorAction SilentlyContinue
    if ($null -eq $gitCommand) {
        return ""
    }
    $sha = & $gitCommand.Source -C $sourceDir rev-parse HEAD 2>$null
    if ($LASTEXITCODE -ne 0) {
        return ""
    }
    return [string] $sha
}

function Seed-InstalledUpdateState {
    $configPath = Join-Path $targetDir "app_update_config.json"
    $statePath = Join-Path $targetDir "update_state.json"
    if (-not (Test-Path -LiteralPath $configPath)) {
        return
    }

    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $sourceSha = (Get-SourceGitCommit).Trim()
    $state = [ordered]@{
        remote_sha = $sourceSha
        repo_owner = [string] $config.repo_owner
        repo_name = [string] $config.repo_name
        branch = [string] $config.branch
        updated_at_utc = (Get-Date).ToUniversalTime().ToString("s") + "Z"
    }
    $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $statePath -Encoding UTF8
}

try {
    try {
        Start-Transcript -Path $logPath -Force | Out-Null
    } catch {
    }

    Write-Host "Source project:" $sourceDir
    Write-Host "Target install:" $targetDir

    if ($sourceDir -ieq $targetDir) {
        Write-Host "Project is already in the target folder."
    } else {
        if (-not (Test-Path $targetDir)) {
            New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
        }
        Copy-ProjectTree -Source $sourceDir -Destination $targetDir
        Write-Host "Project files copied to:" $targetDir
    }

    Seed-InstalledUpdateState

    if (-not $SkipEnvSetup) {
        $setupScript = Join-Path $targetDir "setup_project_env.ps1"
        if (-not (Test-Path $setupScript)) {
            throw "setup_project_env.ps1 not found in $targetDir"
        }
        Write-Host "Running project environment setup in the installed folder..."
        $setupArgs = @(
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            $setupScript,
            "-EnvMode",
            $EnvMode,
            "-TorchMode",
            $TorchMode
        )
        if ($BootstrapMiniforge) {
            $setupArgs += "-BootstrapMiniforge"
        }
        & powershell @setupArgs
        if ($LASTEXITCODE -ne 0) {
            throw "Environment setup failed in $targetDir. Check $targetDir\setup_project_env.log"
        }
    }

    if (-not $SkipStartupInstall) {
        Write-Host "Installing startup launcher..."
        Invoke-InstallerScript -ScriptPath (Join-Path $targetDir "install_startup_task.ps1") -FriendlyName "Startup launcher installation"
    } else {
        $startupInstallStatus = "skipped"
    }

    if (-not $SkipDesktopShortcut) {
        Write-Host "Installing desktop shortcut..."
        Invoke-InstallerScript -ScriptPath (Join-Path $targetDir "install_desktop_shortcut.ps1") -FriendlyName "Desktop shortcut installation"
    } else {
        $desktopShortcutStatus = "skipped"
    }

    Write-Host ""
    Write-Host "Installed successfully."
    Write-Host "Launch from:"
    Write-Host "  $targetDir\start_app.vbs"
    Write-Host ""
    Write-Host "Startup launcher:"
    Write-Host "  $startupInstallStatus"
    Write-Host "Desktop shortcut:"
    Write-Host "  $desktopShortcutStatus"
} catch {
    Write-Host ""
    Write-Host "Installation failed." -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Install log: $logPath"
    if (Test-Path (Join-Path $targetDir "setup_project_env.log")) {
        Write-Host "Setup log: $(Join-Path $targetDir 'setup_project_env.log')"
    }
    exit 1
} finally {
    try {
        Stop-Transcript | Out-Null
    } catch {
    }
}
