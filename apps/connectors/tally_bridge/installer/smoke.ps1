# Install the built setup EXE, check that the installed service answers, and
# uninstall it again (CONN-7f, task 5701).
#
#   pwsh installer\smoke.ps1 -Setup dist\ArohConnectorSetup-0.1.0.exe
#
# Build main 5ff367dd25 passed every unit test, and its installed service
# crashed at every start on a real PC. This script runs the program the way a
# customer gets it: the service of the installer, with no console.
#
# Needs administrator rights. A GitHub-hosted Windows runner has them. Run it
# only on a throwaway machine: it installs and removes a Windows service.
param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [int]$Port = 8765,
    [int]$WaitSeconds = 120
)
$ErrorActionPreference = "Stop"

$temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }
$setupLog = Join-Path $temp "tally-bridge-setup.log"
$bridgeLog = Join-Path $env:ProgramData "TallyBridge\logs\bridge.log"
$health = "http://127.0.0.1:$Port/health"

function Show-Evidence {
    Write-Host "--- setup log (last 40 lines)"
    if (Test-Path $setupLog) { Get-Content $setupLog -Tail 40 }
    Write-Host "--- service"
    Get-Service TallyBridge -ErrorAction SilentlyContinue | Format-List Name, Status, StartType
    Write-Host "--- Application events of the service (last 15 minutes)"
    Get-WinEvent -FilterHashtable @{ LogName = "Application"; StartTime = (Get-Date).AddMinutes(-15) } `
        -ErrorAction SilentlyContinue |
        Where-Object { $_.ProviderName -match "Tally" -or $_.Message -match "Tally Bridge" } |
        Select-Object -First 20 |
        Format-List TimeCreated, ProviderName, Message
    Write-Host "--- bridge.log (last 40 lines)"
    if (Test-Path $bridgeLog) { Get-Content $bridgeLog -Tail 40 } else { Write-Host "(no $bridgeLog)" }
}

function Read-Health {
    # One read. $null when the bridge does not answer 200. /health asks Tally,
    # which is absent here, so one answer can take the Tally timeout (20 s).
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 40 -Uri $health
        if ($r.StatusCode -eq 200) { return $r.Content }
    } catch {
        Write-Host "health: $($_.Exception.Message)"
    }
    return $null
}

$p = Start-Process -FilePath $Setup -PassThru -Wait `
    -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$setupLog`""
if ($p.ExitCode -ne 0) {
    Show-Evidence
    throw "The setup exited with code $($p.ExitCode)."
}

try {
    $first = $null
    $end = (Get-Date).AddSeconds($WaitSeconds)
    while (-not $first -and (Get-Date) -lt $end) {
        $first = Read-Health
        if (-not $first) { Start-Sleep -Seconds 3 }
    }
    if (-not $first) {
        Show-Evidence
        throw "The installed service did not answer $health in $WaitSeconds s."
    }
    Write-Host "First /health: $first"

    # A service that crashes at start answers between two restarts. So read
    # again after 10 s, and the service must still run.
    Start-Sleep -Seconds 10
    $second = Read-Health
    $status = (Get-Service TallyBridge).Status
    if (-not $second -or $status -ne "Running") {
        Show-Evidence
        throw "The service did not stay up: status $status, second /health '$second'."
    }
    Write-Host "Second /health: $second (service $status)"
    if (-not (Test-Path $bridgeLog)) {
        Show-Evidence
        throw "The service wrote no $bridgeLog."
    }
    Write-Host "PASS: the installed service runs and answers /health."
} finally {
    $unins = Join-Path $env:ProgramFiles "Tally Bridge\unins000.exe"
    if (Test-Path $unins) {
        Start-Process -FilePath $unins -Wait -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"
        Write-Host "Uninstalled."
    }
}
