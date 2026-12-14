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
# CONN-9b (task 5856): the machine must show only "<brand> Connector" in
# Services, Apps, the firewall and Task Scheduler. The script checks the names
# after the fresh install. Then it puts back the names and the folder of a build
# before CONN-9b, runs the setup again as an upgrade, and checks the names again.
#
# Needs administrator rights. A GitHub-hosted Windows runner has them. Run it
# only on a throwaway machine: it installs and removes a Windows service.
param(
    [Parameter(Mandatory = $true)][string]$Setup,
    [int]$Port = 8765,
    [int]$WaitSeconds = 120,
    [string]$ShotDir = "",
    [string]$WindowTitle = "",
    # CONN-9b: the shown name. Empty takes it from the setup file name
    # (ArohConnectorSetup-0.1.0.exe gives "Aroh Connector", and
    # MetoriteConnectorSetup-0.1.0.exe gives "Metorite Connector").
    [string]$Shown = ""
)
$ErrorActionPreference = "Stop"

$temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }
$setupLog = Join-Path $temp "tally-bridge-setup.log"
$bridgeLog = Join-Path $env:ProgramData "TallyBridge\logs\bridge.log"
$health = "http://127.0.0.1:$Port/health"
if (-not $Shown) {
    $leaf = Split-Path $Setup -Leaf
    if ($leaf -notmatch '^([A-Za-z]+)ConnectorSetup-') { throw "Cannot read the brand from '$leaf'. Give -Shown." }
    $Shown = "$($Matches[1]) Connector"
}
# CONN-10a: the window title is the shown name of the build, for each brand.
if (-not $WindowTitle) { $WindowTitle = $Shown }
# The install folder of this build, and the folder of a build before CONN-9b.
$appDir = Join-Path $env:ProgramFiles $Shown
$oldDir = Join-Path $env:ProgramFiles "Tally Bridge"
$oldRule = "Tally Bridge - block network access"
$oldTask = "Tally Bridge - Start TallyPrime"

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

function Save-Shots([IntPtr]$Handle) {
    Add-Type -AssemblyName System.Drawing
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -Namespace Shot -Name Win -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern bool GetWindowRect(System.IntPtr hWnd, out RECT rect);
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern bool SetForegroundWindow(System.IntPtr hWnd);
public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
"@
    New-Item -ItemType Directory -Force -Path $ShotDir | Out-Null
    [Shot.Win]::SetForegroundWindow($Handle) | Out-Null
    Start-Sleep -Seconds 1
    $screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $screen.Width, $screen.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($screen.Location, [System.Drawing.Point]::Empty, $screen.Size)
    $bmp.Save((Join-Path $ShotDir "screen.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $rect = New-Object Shot.Win+RECT
    if ([Shot.Win]::GetWindowRect($Handle, [ref]$rect)) {
        # Clamp to the screen: a part of the window off screen fails Clone.
        $left = [Math]::Max($rect.Left, 0)
        $top = [Math]::Max($rect.Top, 0)
        $w = [Math]::Min($rect.Right, $screen.Width) - $left
        $h = [Math]::Min($rect.Bottom, $screen.Height) - $top
        if ($rect.Bottom -gt $screen.Height) { Write-Host "warning: the window is taller than the screen" }
        $crop = $bmp.Clone((New-Object System.Drawing.Rectangle $left, $top, $w, $h), $bmp.PixelFormat)
        $crop.Save((Join-Path $ShotDir "window.png"), [System.Drawing.Imaging.ImageFormat]::Png)
        $crop.Dispose()
        Write-Host "window: $($rect.Right - $rect.Left) x $($rect.Bottom - $rect.Top) at $($rect.Left),$($rect.Top)"
    }
    $g.Dispose()
    $bmp.Dispose()
}

function Test-Pipe {
    # CONN-7i: the installed service must serve the setup pipe, and a client
    # must get a key through it. The command prints "PIPE OK" and nothing of
    # the key. The service starts the pipe a moment after /health answers.
    $app = $appDir
    $end = (Get-Date).AddSeconds(30)
    $out = ""
    $code = -1
    while ($true) {
        $out = (& (Join-Path $app "tally_bridge.exe") setup-pipe-check 2>&1 | Out-String).Trim()
        $code = $LASTEXITCODE
        if ($code -eq 0 -and $out -eq "PIPE OK") { break }
        if ((Get-Date) -ge $end) { break }
        Start-Sleep -Seconds 2
    }
    if ($code -ne 0 -or $out -ne "PIPE OK") {
        Show-Evidence
        throw "The setup pipe check failed in 30 s (exit $code): $out"
    }
    Write-Host "PASS: the installed service gave a setup key through the pipe (PIPE OK)."
}

function Test-Window {
    # The installer's last step, as the CI account: a new setup address, then
    # the program with --open-url. Silent setups skip that step.
    $app = $appDir
    $urlFile = Join-Path $temp "setup-url.txt"
    Remove-Item $urlFile -ErrorAction SilentlyContinue
    & (Join-Path $app "tally_bridge.exe") setup-link --windows --url-file $urlFile
    if ($LASTEXITCODE -ne 0) { throw "setup-link exited with $LASTEXITCODE." }
    # CONN-7i: the window starts from this address. The pipe path would put a
    # key on a command line, where any process can read it, so Test-Pipe proves
    # the pipe and this proves the window.
    $url = (Get-Content $urlFile -Raw).Trim()
    $tray = Start-Process -FilePath (Join-Path $app "tally_bridge_tray.exe") -PassThru `
        -ArgumentList "--open-url", "`"$url`""
    try {
        $handle = [IntPtr]::Zero
        $end = (Get-Date).AddSeconds(45)
        while ((Get-Date) -lt $end) {
            $proc = Get-Process -Id $tray.Id -ErrorAction SilentlyContinue
            if (-not $proc) { throw "The window program ended at start (exit $($tray.ExitCode))." }
            if ($proc.MainWindowTitle -eq $WindowTitle) { $handle = $proc.MainWindowHandle; break }
            Start-Sleep -Seconds 1
        }
        if ($handle -eq [IntPtr]::Zero) {
            $t = (Get-Process -Id $tray.Id -ErrorAction SilentlyContinue).MainWindowTitle
            throw "No window titled '$WindowTitle' in 45 s (title '$t')."
        }
        # The page reads the state of the bridge, and asks Tally (absent here).
        Start-Sleep -Seconds 12
        if (-not (Get-Process -Id $tray.Id -ErrorAction SilentlyContinue)) {
            throw "The window program ended after it opened."
        }
        Save-Shots $handle
        Write-Host "PASS: the window '$WindowTitle' opened the setup page."
    } finally {
        Stop-Process -Id $tray.Id -Force -ErrorAction SilentlyContinue
    }
}

function Test-Names {
    # CONN-9b: one name in Services, Apps, the firewall and Task Scheduler. The
    # old "Tally Bridge" is gone, and the internal service name stays.
    $svc = Get-CimInstance Win32_Service -Filter "Name='TallyBridge'"
    if (-not $svc -or $svc.DisplayName -ne $Shown) { throw "The service display name is '$($svc.DisplayName)', want '$Shown'." }
    if ($svc.PathName -notlike "*$appDir\*") { throw "The service runs '$($svc.PathName)', want a file in '$appDir'." }
    $oldSvc = @(Get-CimInstance Win32_Service | Where-Object { $_.DisplayName -like "*Tally Bridge*" })
    if ($oldSvc.Count -ne 0) { throw "A service still says Tally Bridge: $($oldSvc.Name -join ', ')" }
    $rules = @(Get-NetFirewallRule -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "*Connector*" -or $_.DisplayName -like "Tally Bridge*" })
    $want = "$Shown - block network access"
    if (@($rules | Where-Object { $_.DisplayName -eq $want }).Count -ne 1) { throw "Want one firewall rule '$want'." }
    if (@($rules | Where-Object { $_.DisplayName -like "Tally Bridge*" }).Count -ne 0) { throw "The old firewall rule is still there." }
    $tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -like "Tally Bridge*" })
    if ($tasks.Count -ne 0) { throw "The old scheduled task is still there." }
    $apps = @(Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "*Connector*" -or $_.DisplayName -like "*Tally Bridge*" })
    if ($apps.Count -ne 1 -or $apps[0].DisplayName -ne $Shown) { throw "Apps must list only '$Shown': $($apps.DisplayName -join ', ')" }
    if (Test-Path $oldDir) { throw "The old install folder $oldDir is still there." }
    if (-not (Test-Path (Join-Path $appDir "tally_bridge.exe"))) { throw "No program in '$appDir'." }
    Write-Host "PASS: only '$Shown' shows in Services, Apps, the firewall and Task Scheduler."
}

function Install-Setup {
    $p = Start-Process -FilePath $Setup -PassThru -Wait `
        -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$setupLog`""
    if ($p.ExitCode -ne 0) {
        Show-Evidence
        throw "The setup exited with code $($p.ExitCode)."
    }
}

function Set-OldNames {
    # CONN-9b: make the machine look like an install of a build before CONN-9b.
    # The program runs from "Tally Bridge", and every shown name says Tally
    # Bridge. The next setup is then an upgrade over the old build.
    Stop-Service TallyBridge
    Copy-Item -Path $appDir -Destination $oldDir -Recurse -Force
    $svc = Get-CimInstance Win32_Service -Filter "Name='TallyBridge'"
    $oldPath = $svc.PathName -replace [regex]::Escape($appDir), $oldDir
    if ($oldPath -eq $svc.PathName) { throw "The service path '$($svc.PathName)' is not in '$appDir'." }
    $r = Invoke-CimMethod -InputObject $svc -MethodName Change `
        -Arguments @{ DisplayName = "Tally Bridge"; PathName = $oldPath }
    if ($r.ReturnValue -ne 0) { throw "Could not give the service the old names (code $($r.ReturnValue))." }
    & netsh advfirewall firewall delete rule "name=$Shown - block network access" | Out-Null
    & netsh advfirewall firewall add rule "name=$oldRule" dir=in action=block protocol=TCP localport=9000,8765 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not add the old firewall rule." }
    & schtasks /Create /TN $oldTask /TR "cmd.exe /c exit 0" /SC ONLOGON /RU SYSTEM /F | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not add the old scheduled task." }
    $key = Get-ChildItem "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall" -ErrorAction SilentlyContinue |
        Where-Object { $_.PSChildName -like "{6C1E2A1D-5B0F-4E9A-9C3B-2F7D8A4E1B60}*" } | Select-Object -First 1
    if (-not $key) { throw "The setup wrote no Apps entry." }
    Set-ItemProperty -Path $key.PSPath -Name DisplayName -Value "Tally Bridge"
    # The old entry points at the old folder: the uninstaller, the icon and
    # the "Inno Setup: App Path" value.
    $entry = Get-ItemProperty -Path $key.PSPath
    foreach ($prop in $entry.PSObject.Properties) {
        if ($prop.Value -is [string] -and $prop.Value -like "*$appDir*") {
            Set-ItemProperty -Path $key.PSPath -Name $prop.Name `
                -Value ($prop.Value -replace [regex]::Escape($appDir), $oldDir)
        }
    }
    Remove-Item -Path $appDir -Recurse -Force
    Start-Service TallyBridge
    Write-Host "The machine now has the names and the folder of the old build."
}

function Test-Service {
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
}

Install-Setup
try {
    Test-Service
    Test-Pipe
    Test-Names
    Set-OldNames
    Test-Service
    Install-Setup
    Write-Host "Upgrade over the old names is done."
    Test-Service
    Test-Pipe
    Test-Names
    if ($ShotDir) { Test-Window }
} finally {
    $unins = @(@($appDir, $oldDir) | ForEach-Object { Join-Path $_ "unins000.exe" } | Where-Object { Test-Path $_ })
    foreach ($u in $unins) {
        Start-Process -FilePath $u -Wait -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"
        Write-Host "Uninstalled ($u)."
    }
}
