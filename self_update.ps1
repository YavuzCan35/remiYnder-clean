param(
    [switch] $Quiet,
    [switch] $SkipEnvSetup,
    [switch] $AllowDevCheckout
)

$ErrorActionPreference = "Stop"

$scriptDir = [System.IO.Path]::GetFullPath((Split-Path -Parent $MyInvocation.MyCommand.Path))
$configPath = Join-Path $scriptDir "app_update_config.json"
$statePath = Join-Path $scriptDir "update_state.json"
$logPath = Join-Path $scriptDir "self_update.log"
$preserveNames = @(
    ".git",
    ".conda-env",
    ".venv",
    "venv",
    "__pycache__",
    "data",
    "install_to_c_drive.log",
    "setup_project_env.log",
    "self_update.log",
    "setup_report.json",
    "update_state.json"
)

function Write-UpdateMessage {
    param([string] $Message)
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "[$timestamp] $Message"
    Add-Content -Path $logPath -Value $line -Encoding UTF8
    if (-not $Quiet) {
        Write-Host $line
    }
}

function Test-PreservedName {
    param([string] $Name)
    return $preserveNames -contains $Name
}

function Load-UpdateState {
    if (-not (Test-Path $statePath)) {
        return @{}
    }
    try {
        $raw = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($null -ne $raw) {
            return @{
                remote_sha = [string] ($raw.remote_sha)
                repo_owner = [string] ($raw.repo_owner)
                repo_name = [string] ($raw.repo_name)
                branch = [string] ($raw.branch)
                updated_at_utc = [string] ($raw.updated_at_utc)
            }
        }
        return @{}
    } catch {
        return @{}
    }
}

function Save-UpdateState {
    param(
        [Parameter(Mandatory = $true)]
        [string] $RemoteSha,
        [Parameter(Mandatory = $true)]
        [pscustomobject] $Config
    )

    $state = [ordered]@{
        remote_sha = $RemoteSha
        repo_owner = [string] $Config.repo_owner
        repo_name = [string] $Config.repo_name
        branch = [string] $Config.branch
        updated_at_utc = (Get-Date).ToUniversalTime().ToString("s") + "Z"
    }
    $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $statePath -Encoding UTF8
}

function Sync-ProjectTree {
    param(
        [Parameter(Mandatory = $true)]
        [string] $SourceRoot,
        [Parameter(Mandatory = $true)]
        [string] $DestinationRoot
    )

    $resolvedSource = (Resolve-Path -LiteralPath $SourceRoot).Path
    $resolvedDestination = (Resolve-Path -LiteralPath $DestinationRoot).Path

    Get-ChildItem -LiteralPath $resolvedDestination -Force | ForEach-Object {
        if (Test-PreservedName $_.Name) {
            return
        }
        $sourcePath = Join-Path $resolvedSource $_.Name
        if (-not (Test-Path -LiteralPath $sourcePath)) {
            Remove-Item -LiteralPath $_.FullName -Recurse -Force
            Write-UpdateMessage "Removed outdated item: $($_.FullName)"
        }
    }

    Get-ChildItem -LiteralPath $resolvedSource -Force | ForEach-Object {
        if (Test-PreservedName $_.Name) {
            return
        }
        $destPath = Join-Path $resolvedDestination $_.Name
        if ($_.PSIsContainer) {
            if (-not (Test-Path -LiteralPath $destPath)) {
                New-Item -ItemType Directory -Path $destPath -Force | Out-Null
            }
            Sync-ProjectTree -SourceRoot $_.FullName -DestinationRoot $destPath
            return
        }
        Copy-Item -LiteralPath $_.FullName -Destination $destPath -Force
    }
}

function Resolve-EnvModeForUpdate {
    if (Test-Path -LiteralPath (Join-Path $scriptDir ".conda-env")) {
        return "conda"
    }
    if (Test-Path -LiteralPath (Join-Path $scriptDir ".venv")) {
        return "venv"
    }
    return "auto"
}

try {
    if (Test-Path -LiteralPath (Join-Path $scriptDir ".git")) {
        if (-not $AllowDevCheckout) {
            Write-UpdateMessage "Development checkout detected at $scriptDir. Auto-update skipped."
            exit 0
        }
    }

    if (-not (Test-Path -LiteralPath $configPath)) {
        Write-UpdateMessage "Update config not found. Auto-update skipped."
        exit 0
    }

    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $config.auto_update_on_launch) {
        Write-UpdateMessage "Auto-update disabled in app_update_config.json."
        exit 0
    }

    $owner = [string] $config.repo_owner
    $repo = [string] $config.repo_name
    $branch = [string] $config.branch
    if ([string]::IsNullOrWhiteSpace($owner) -or [string]::IsNullOrWhiteSpace($repo) -or [string]::IsNullOrWhiteSpace($branch)) {
        throw "app_update_config.json is missing repo owner, repo name, or branch."
    }

    $headers = @{
        "User-Agent" = "NebulaMissionConsoleUpdater"
        "Accept" = "application/vnd.github+json"
    }
    $commitApiUrl = "https://api.github.com/repos/$owner/$repo/commits/$branch"
    $zipUrl = "https://github.com/$owner/$repo/archive/refs/heads/$branch.zip"

    Write-UpdateMessage "Checking GitHub for updates: $owner/$repo ($branch)"
    $remoteCommit = Invoke-RestMethod -Uri $commitApiUrl -Headers $headers -Method Get -TimeoutSec 30
    $remoteSha = [string] $remoteCommit.sha
    if ([string]::IsNullOrWhiteSpace($remoteSha)) {
        throw "GitHub commit response did not include a SHA."
    }

    $state = Load-UpdateState
    $localSha = [string] ($state.remote_sha)
    if ($localSha -eq $remoteSha) {
        Write-UpdateMessage "Already up to date at $remoteSha."
        exit 0
    }

    Write-UpdateMessage "New version detected: $remoteSha"
    $tempRoot = Join-Path $env:TEMP ("NebulaMissionConsoleUpdate-" + [guid]::NewGuid().ToString("N"))
    $zipPath = Join-Path $tempRoot "$branch.zip"
    $extractDir = Join-Path $tempRoot "extract"
    New-Item -ItemType Directory -Path $extractDir -Force | Out-Null

    try {
        Invoke-WebRequest -Uri $zipUrl -Headers $headers -OutFile $zipPath
        Expand-Archive -LiteralPath $zipPath -DestinationPath $extractDir -Force
        $sourceRoot = Get-ChildItem -LiteralPath $extractDir -Directory | Select-Object -First 1
        if ($null -eq $sourceRoot) {
            throw "Expanded update archive did not contain a project folder."
        }

        foreach ($requiredName in @("daily_productivity_app.py", "start_app.vbs", "setup_project_env.ps1")) {
            if (-not (Test-Path -LiteralPath (Join-Path $sourceRoot.FullName $requiredName))) {
                throw "Update package is missing required file: $requiredName"
            }
        }

        Write-UpdateMessage "Applying update into $scriptDir"
        Sync-ProjectTree -SourceRoot $sourceRoot.FullName -DestinationRoot $scriptDir
        Save-UpdateState -RemoteSha $remoteSha -Config $config
        Write-UpdateMessage "Code update applied successfully."
    } finally {
        if (Test-Path -LiteralPath $tempRoot) {
            Remove-Item -LiteralPath $tempRoot -Recurse -Force
        }
    }

    if (-not $SkipEnvSetup) {
        $setupScript = Join-Path $scriptDir "setup_project_env.ps1"
        if (Test-Path -LiteralPath $setupScript) {
            $envMode = Resolve-EnvModeForUpdate
            Write-UpdateMessage "Refreshing project environment after update using EnvMode=$envMode."
            & powershell -NoProfile -ExecutionPolicy Bypass -File $setupScript -EnvMode $envMode -TorchMode auto
            if ($LASTEXITCODE -ne 0) {
                Write-UpdateMessage "Environment refresh failed after update. See setup_project_env.log."
            }
        }
    }

    exit 0
} catch {
    Write-UpdateMessage "Auto-update failed: $($_.Exception.Message)"
    exit 1
}
