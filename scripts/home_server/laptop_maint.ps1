# The daily maintenance of a Windows PC: the sweep and the stalled report
# (task 7235, of task 7194). A box with systemd uses `maint.py install`.
#
#   laptop_maint.ps1 -Action Install                copy maint.py from origin/main. Starts nothing
#   python $HOME\.local\lib\metorite\maint.py run sweep --dry     read the list
#   laptop_maint.ps1 -Action Enable -Job sweep      register the daily task of one job
#   laptop_maint.ps1 -Action Disable -Job sweep     remove the task of one job
#   laptop_maint.ps1 -Action Uninstall              remove the tasks of all jobs, and nothing else
#   laptop_maint.ps1 -Action Status                 the last run of each job, and the tasks
#
# Enable refuses a job with no good dry run on this PC. A task runs as the
# signed-in user, with no admin right, no stored password and no window. A PC
# that was off runs a missed task when it starts.
# The repo is -Repo, METORITE_REPO or ~\Metorite. A task keeps the path.
# Windows PowerShell 5.1, ASCII only. Fence: laptop_maint.test.ps1.

param(
  [Parameter(Mandatory = $true)][ValidateSet('Install', 'Enable', 'Disable', 'Uninstall', 'Status')][string]$Action,
  [ValidateSet('sweep', 'stalled')][string]$Job,
  [string]$Repo = $(if ($env:METORITE_REPO) { $env:METORITE_REPO } else { Join-Path $env:USERPROFILE 'Metorite' }),
  [string]$Ref = 'origin/main'  # only the test sends another one
)

$ErrorActionPreference = 'Stop'
$Lib = Join-Path $env:USERPROFILE '.local\lib\metorite'
$Maint = Join-Path $Lib 'maint.py'
# UTC. The sweep must end before the freeze of 12:20, and its limit is 2 hours.
$Times = @{ sweep = '06:00'; stalled = '09:00' }

function TaskName([string]$job) { "Metorite maint $job" }

function Find-Python {
  # The `python` of the Microsoft Store is a stub that can print nothing.
  foreach ($name in 'python', 'python3', 'py') {
    $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $cmd) { continue }
    try { $exe = & $cmd.Source -c 'import sys; print(sys.executable if sys.version_info >= (3, 12) else 0)' 2>$null } catch { continue }
    if ($exe -and (Test-Path -LiteralPath "$exe")) { return "$exe" }
  }
  throw 'Python 3.12 or newer is not on the PATH.'
}

function Remove-Job([string]$job) {
  $name = TaskName $job
  if (Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false
    Write-Output "Removed the task '$name'."
  } else {
    Write-Output "The task '$name' is not there."
  }
}

if ($Action -in 'Enable', 'Disable' -and -not $Job) { throw "-Action $Action needs -Job sweep or -Job stalled." }

switch ($Action) {
  'Install' {
    if (-not (Test-Path -LiteralPath (Join-Path $Repo '.git'))) { throw "No repo at $Repo. Send -Repo." }
    New-Item -ItemType Directory -Force -Path $Lib | Out-Null
    if ($Ref -eq 'origin/main') {
      git -C $Repo fetch -q origin '+refs/heads/main:refs/remotes/origin/main'
      if ($LASTEXITCODE -ne 0) { throw 'git fetch failed. Nothing was installed.' }
    }
    # git writes the file itself. A pipe of PowerShell 5.1 and autocrlf change the bytes.
    $new = "$Maint.tmp"
    git -C $Repo -c core.autocrlf=false archive --format=zip -o "$new.zip" $Ref scripts/home_server/maint.py
    if ($LASTEXITCODE -ne 0) { throw "maint.py is not on $Ref. Nothing was installed." }
    $dir = "$new.d"
    if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }
    Expand-Archive -LiteralPath "$new.zip" -DestinationPath $dir -Force
    Move-Item -LiteralPath (Join-Path $dir 'scripts\home_server\maint.py') -Destination $Maint -Force
    Remove-Item -LiteralPath $dir, "$new.zip" -Recurse -Force
    Write-Output "Installed $Maint from $Ref. No task was registered."
    Write-Output "Next: python `"$Maint`" run sweep --dry   (read the list), then -Action Enable -Job sweep"
  }
  'Enable' {
    $py = Find-Python
    if (-not (Test-Path -LiteralPath $Maint)) { throw 'First run -Action Install.' }
    # maint.py holds the rule: a good dry run of this job on this PC.
    & $py $Maint ready $Job
    if ($LASTEXITCODE -ne 0) { throw "The job $Job has no good dry run on this PC. No task was registered." }
    if ($Repo -ne (Join-Path $env:USERPROFILE 'Metorite') -and $env:METORITE_REPO -ne $Repo) {
      throw "maint.py reads the repo from METORITE_REPO. Set it for your user first: setx METORITE_REPO `"$Repo`""
    }
    # conhost --headless: no window for the task or for a git that it starts.
    $run = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\conhost.exe" `
      -Argument "--headless `"$py`" `"$Maint`" run $Job"
    $at = [DateTime]::ParseExact($Times[$Job], 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
    $at = [DateTime]::SpecifyKind($at, [DateTimeKind]::Utc).ToLocalTime()
    $daily = New-ScheduledTaskTrigger -Daily -At $at
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $who = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    $how = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -Priority 7 `
      -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskPath '\' -TaskName (TaskName $Job) -Action $run -Trigger $daily -Principal $who -Settings $how `
      -Description "Metorite maintenance: $Job, daily (task 7194)" -Force | Out-Null
    Write-Output "Registered the task '$(TaskName $Job)', each day at $($at.ToString('HH:mm'))."
  }
  'Disable' { Remove-Job $Job }
  'Uninstall' {
    foreach ($j in $Times.Keys) { Remove-Job $j }
    Write-Output "The files stay: $Lib and $(Join-Path $env:USERPROFILE '.local\state\metorite\maint')."
  }
  'Status' {
    if (Test-Path -LiteralPath $Maint) { & (Find-Python) $Maint status }
    foreach ($j in $Times.Keys) {
      $t = Get-ScheduledTask -TaskPath '\' -TaskName (TaskName $j) -ErrorAction SilentlyContinue
      Write-Output "$(TaskName $j): $(if ($t) { $t.State } else { 'not registered' })"
    }
  }
}
