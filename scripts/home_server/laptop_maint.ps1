# The daily maintenance of a Windows PC: the sweep and the stalled report
# (task 7235, of task 7194). A box with systemd uses `maint.py install`.
#
#   laptop_maint.ps1 -Action Install                copy maint.py from origin/main. Starts nothing
#   laptop_maint.ps1 -Action DryRun -Job sweep      list what the job would do. Read the list
#   laptop_maint.ps1 -Action Enable -Job sweep      register the daily task of one job
#   laptop_maint.ps1 -Action Disable -Job sweep     remove the task of one job
#   laptop_maint.ps1 -Action Uninstall              remove the tasks of all jobs, and nothing else
#   laptop_maint.ps1 -Action Status                 the last run of each job and of each task
#
# Enable refuses a job with no good dry run on this PC. A task runs as the
# signed-in user, with no admin right, no stored password and no window. A PC
# that was off runs a missed task when it starts.
# The repo is -Repo, METORITE_REPO or ~\Metorite. The command of a task holds the
# full path, because a task does not get the variables of a shell.
# Windows PowerShell 5.1, ASCII only. Fence: laptop_maint.test.ps1.

param(
  [Parameter(Mandatory = $true)][ValidateSet('Install', 'DryRun', 'Enable', 'Disable', 'Uninstall', 'Status')][string]$Action,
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
  # The `python` of the Microsoft Store is a stub that can print nothing. The
  # python of a virtual environment goes away with its folder, so never that one.
  foreach ($name in 'python', 'python3', 'py') {
    $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $cmd) { continue }
    try { $exe = & $cmd.Source -c 'import sys; print(sys.executable if sys.version_info >= (3, 12) and sys.prefix == sys.base_prefix else 0)' 2>$null } catch { continue }
    if ($exe -and (Test-Path -LiteralPath "$exe")) { return "$exe" }
  }
  throw 'Python 3.12 or newer is not on the PATH. In a virtual environment, run `deactivate` first.'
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

if ($Action -in 'DryRun', 'Enable', 'Disable' -and -not $Job) { throw "-Action $Action needs -Job sweep or -Job stalled." }
if ($Action -in 'Install', 'DryRun', 'Enable') {
  if (-not (Test-Path -LiteralPath (Join-Path $Repo '.git'))) { throw "No repo at $Repo. Send -Repo." }
  $Repo = (Resolve-Path -LiteralPath $Repo).ProviderPath.TrimEnd('\')
}
if ($Action -in 'DryRun', 'Enable') {
  if (-not (Test-Path -LiteralPath $Maint)) { throw 'First run -Action Install.' }
  $py = Find-Python
}

switch ($Action) {
  'Install' {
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
    Write-Output 'Next: -Action DryRun -Job sweep. Read the list. Then -Action Enable -Job sweep.'
  }
  'DryRun' {
    & $py $Maint run $Job --dry --repo $Repo
    if ($LASTEXITCODE -ne 0) { throw "The dry run of $Job failed." }
  }
  'Enable' {
    # maint.py holds the rule: a good dry run of this job on this PC.
    & $py $Maint ready $Job
    if ($LASTEXITCODE -ne 0) { throw "The job $Job has no good dry run on this PC. No task was registered." }
    # conhost --headless: no window for the task or for a git that it starts.
    $run = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\conhost.exe" `
      -Argument "--headless `"$py`" `"$Maint`" run $Job --repo `"$Repo`""
    $at = [DateTime]::ParseExact($Times[$Job], 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
    $at = [DateTime]::SpecifyKind($at, [DateTimeKind]::Utc).ToLocalTime()
    $daily = New-ScheduledTaskTrigger -Daily -At $at
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $who = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    $how = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -Priority 7 `
      -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskPath '\' -TaskName (TaskName $Job) -Action $run -Trigger $daily -Principal $who -Settings $how `
      -Description "Metorite maintenance: $Job, daily (task 7194)" -Force | Out-Null
    Write-Output "Registered the task '$(TaskName $Job)' for $Repo, each day at $($at.ToString('HH:mm'))."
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
      if (-not $t) { Write-Output "$(TaskName $j): not registered"; continue }
      $ran = ($t | Get-ScheduledTaskInfo).LastRunTime
      $said = "$(TaskName $j): $($t.State), the task last started $(if ($ran -and $ran.Year -gt 2000) { $ran.ToString('yyyy-MM-dd HH:mm') } else { 'never' })"
      # conhost ends with 0 in each case, so the lines of maint.py decide.
      if ($ran -and $ran.Year -gt 2000 -and "$($t.State)" -ne 'Running') {
        $from = $ran.ToUniversalTime().AddMinutes(-1).ToString('yyyy-MM-ddTHH:mm:ssZ')
        $runs = Join-Path $env:USERPROFILE '.local\state\metorite\maint\runs.tsv'
        $lines = @(if (Test-Path -LiteralPath $runs) { Get-Content -LiteralPath $runs -Encoding UTF8 | Where-Object { $f = $_ -split "`t"; $f[2] -eq $j -and $f[3] -eq 'real' -and [string]::CompareOrdinal($f[0], $from) -ge 0 } })
        $said += if ($lines) { ", result: $(($lines[-1] -split "`t")[4])" } else { '. WARNING: that run wrote no line, so the job did not start' }
      }
      Write-Output $said
    }
  }
}
