# Install the built setup EXE, check that the installed service answers, and
# uninstall it again (CONN-7f, task 5701).
#
#   pwsh installer\smoke.ps1 -Setup dist\ArohConnectorSetup-0.1.0.exe
#
# Build main 5ff367dd25 passed every unit test, and its installed service
# crashed at every start on a real PC. This script runs the program the way a
# customer gets it: the service of the installer, with no console.
#
# CONN-7g (task 5757): with -ShotDir, it also opens the window of the installed
# program on a new setup address, checks that the window lives, and saves
# captures there (window.png, screen.png).
#
# Needs administrator rights. A GitHub-hosted Windows runner has them. Run it
# only on a throwaway machine: it installs and removes a Windows service.
param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [int]$Port = 8765,
    [int]$WaitSeconds = 120,
    [string]$ShotDir = "",
    [string]$WindowTitle = "Aroh Connector",
    # CONN-9b: the shown name. The install folder, the Apps entry, the service
    # display name and the firewall rule all take it.
    [string]$Shown = "Aroh Connector"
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

function Test-Names {
    # CONN-9b: one name in Services, Apps, the firewall and Task Scheduler. The
    # old "Tally Bridge" must be gone, and the internal service name stays.
    $svc = Get-CimInstance Win32_Service -Filter "Name='TallyBridge'"
    if (-not $svc -or $svc.DisplayName -ne $Shown) { throw "Service display name is '$($svc.DisplayName)', want '$Shown'." }
    if (@(Get-CimInstance Win32_Service | Where-Object { $_.DisplayName -match "Tally Bridge" }).Count -ne 0) { throw "A service still says Tally Bridge." }
    $rules = @(Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "*Connector*" -or $_.DisplayName -like "Tally Bridge*" })
    if (@($rules | Where-Object { $_.DisplayName -eq "$Shown - block network access" }).Count -ne 1) { throw "Want one firewall rule '$Shown - block network access'." }
    if (@($rules | Where-Object { $_.DisplayName -like "Tally Bridge*" }).Count -ne 0) { throw "The old firewall rule is still there." }
    $tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -like "Tally Bridge*" })
    if ($tasks.Count -ne 0) { throw "The old scheduled task is still there." }
    $apps = @(Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "*Connector*" -or $_.DisplayName -like "Tally Bridge*" })
    if ($apps.Count -ne 1 -or $apps[0].DisplayName -ne $Shown) { throw "Apps must list only '$Shown': $($apps.DisplayName -join ', ')" }
    if (Test-Path (Join-Path $env:ProgramFiles "Tally Bridge")) { throw "The old install folder is still there." }
    if (-not (Test-Path (Join-Path $env:ProgramFiles $Shown))) { throw "No install folder '$Shown'." }
    Write-Host "PASS: only '$Shown' shows in Services, Apps, the firewall and Task Scheduler."
}

function Install-Setup {
    Install-Setup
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
    Test-Names
    Test-Upgrade
    if ($ShotDir) { Test-Window }
} finally {
    $unins = Join-Path $env:ProgramFiles "$Shown\unins000.exe"
    if (Test-Path $unins) {
        Start-Process -FilePath $unins -Wait -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"
        Write-Host "Uninstalled."
    }
}
