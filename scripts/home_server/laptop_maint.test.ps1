# The test of laptop_maint.ps1 on a real Windows (task 7235). It registers and
# removes real scheduled tasks, so it runs on a GitHub runner only
# (.github/workflows/laptop-maint-windows.yml).
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'This test changes the scheduled tasks. It runs on a GitHub runner only.' }

$Ps1 = Join-Path $PSScriptRoot 'laptop_maint.ps1'
$Lib = Join-Path $env:USERPROFILE '.local\lib\metorite'
$Maint = Join-Path $Lib 'maint.py'
$State = Join-Path $env:USERPROFILE '.local\state\metorite\maint'
$Runs = Join-Path $State 'runs.tsv'
$Other = 'Metorite maint other'  # near in name, and not ours

function Check([bool]$ok, [string]$what) {
  if (-not $ok) { throw "FAILED: $what" }
  Write-Output "ok: $what"
}
function Task([string]$name) { Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue }
function Refused([scriptblock]$do) { try { & $do | Out-Null; $false } catch { $true } }
function IsOn([string]$job) {
  $code = "import sys; sys.path.insert(0, sys.argv[1]); import maint; print(maint.is_on(sys.argv[2]))"
  (& python -c $code $Lib $job) -eq 'True'
}
function DryLine([string]$job, [string]$result) {
  New-Item -ItemType Directory -Force -Path $State | Out-Null
  $t = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
  [IO.File]::AppendAllText($Runs, (($t, $t, $job, 'dry', $result, 'abc') -join "`t") + "`n")
}

# The clone of a runner is not at ~\Metorite. A shell has the variable, and a task has not.
$Repo = $env:METORITE_REPO
Remove-Item Env:\METORITE_REPO
Check (Refused { & $Ps1 -Action Install -Ref HEAD }) 'the install refuses a repo that is not there'
Check (Refused { & $Ps1 -Action Enable -Job sweep -Repo $Repo }) 'Enable refuses before the install'
& $Ps1 -Action Install -Repo $Repo -Ref HEAD
$want = git -C $Repo rev-parse 'HEAD:scripts/home_server/maint.py'
$got = git -C $Repo hash-object --no-filters $Maint
Check ($want -eq $got) 'the installed maint.py has the bytes of the commit'
Check ((Get-ChildItem -LiteralPath $Lib -Force).Count -eq 1) 'the install left no other file'
Check (-not (Task 'Metorite maint sweep')) 'the install registers no task'

Check (Refused { & $Ps1 -Action Enable -Job sweep -Repo $Repo }) 'Enable refuses with no dry run'
DryLine 'sweep' 'exit 1'
DryLine 'stalled' 'ok'
Check (Refused { & $Ps1 -Action Enable -Job sweep -Repo $Repo }) 'Enable refuses after a dry run that failed'
Check (-not (Task 'Metorite maint sweep')) 'a refusal registers no task'

$venv = Join-Path $env:RUNNER_TEMP 'venv'
python -m venv $venv
$path = $env:PATH
$env:PATH = "$venv\Scripts;$env:SystemRoot\System32;$(Split-Path (Get-Command git).Source)"
DryLine 'sweep' 'ok'
Check (Refused { & $Ps1 -Action Enable -Job sweep -Repo $Repo }) 'Enable refuses the python of a virtual environment'
$env:PATH = $path

& $Ps1 -Action Enable -Job sweep -Repo $Repo
& $Ps1 -Action Enable -Job stalled -Repo $Repo
& $Ps1 -Action Enable -Job stalled -Repo $Repo  # again: it replaces its own task
foreach ($job in 'sweep', 'stalled') {
  $t = Task "Metorite maint $job"
  Check ($null -ne $t) "$job is registered"
  Check ("$($t.Principal.RunLevel)" -eq 'Limited') "$job has no admin right"
  Check ($t.Settings.StartWhenAvailable) "$job runs after a missed time"
  Check ($t.Actions[0].Arguments -match "maint\.py`" run $job --repo `"$([regex]::Escape($Repo))`"$") "$job starts the right job, and no dry run"
  Check (IsOn $job) "maint.py reads $job as on"
}
Disable-ScheduledTask -TaskPath '\' -TaskName 'Metorite maint sweep' | Out-Null
Check (-not (IsOn 'sweep')) 'maint.py reads a task that a person stopped as off'

# The command of the task works: the same program and the same words, with --dry.
$a = (Task 'Metorite maint stalled').Actions[0]
$p = Start-Process -FilePath $a.Execute -ArgumentList "$($a.Arguments) --dry" -PassThru -Wait
$last = (Get-Content -LiteralPath $Runs -Encoding UTF8)[-1] -split "`t"
Write-Output "the last line: $last (exit $($p.ExitCode))"
$log = Get-Content -LiteralPath (Join-Path $State 'stalled.dry.log') -Encoding UTF8
$log | ForEach-Object { Write-Output "  | $_" }
# The runner has no Metorite token, so a dry run that reads the rest ends with 1.
Check ($last[2] -eq 'stalled' -and $last[3] -eq 'dry' -and $last[4] -eq 'exit 1' -and $last[5] -ne 'abc') 'the command of the task runs the job'
Check (@($log)[-1] -match '^stalled: \d+ rows on .*: dry run, no comment$') 'the job runs to its end on Windows'

# The task itself, from Task Scheduler. It needs a signed-in user, and a runner can have none.
$status = (& $Ps1 -Action Status) -join "`n"
Write-Output $status
Check ($status -match 'stalled: Ready, the task last started never') 'Status names a task that never started'

# Task Scheduler starts the task by itself. The runner has no token, so the job writes no comment.
Start-ScheduledTask -TaskPath '\' -TaskName 'Metorite maint stalled'
$real = @()
foreach ($i in 1..60) {
  Start-Sleep -Seconds 3
  $real = @(Get-Content -LiteralPath $Runs -Encoding UTF8 | Where-Object { ($_ -split "`t")[2] -eq 'stalled' -and ($_ -split "`t")[3] -eq 'real' })
  if ($real -and "$((Task 'Metorite maint stalled').State)" -ne 'Running') { break }
}
Write-Output "the line of the task: $real"
Check ($real.Count -eq 1) 'Task Scheduler starts the job, and the job writes its line'
$status = (& $Ps1 -Action Status) -join "`n"
Check ($status -match 'stalled: Ready, .*, result: exit 1') 'Status shows the result of the task'
$keep = @(Get-Content -LiteralPath $Runs -Encoding UTF8 | Where-Object { ($_ -split "`t")[3] -ne 'real' })
[IO.File]::WriteAllText($Runs, ($keep -join "`n") + "`n")
DryLine 'stalled' 'ok'  # a later dry run is not the result of the task
$status = (& $Ps1 -Action Status) -join "`n"
Write-Output $status
Check ($status -match 'stalled: Ready, .*WARNING: that run wrote no line') 'Status warns when the task wrote no line'

Check (Refused { & $Ps1 -Action DryRun -Job stalled -Repo $Repo }) 'DryRun fails when the job fails'
$last = (Get-Content -LiteralPath $Runs -Encoding UTF8)[-1] -split "`t"
Check ($last[2] -eq 'stalled' -and $last[3] -eq 'dry' -and $last[4] -eq 'exit 1') 'DryRun runs the job in its dry mode'

# The job code of THIS commit. The installed file runs the code of origin/main.
$env:METORITE_REPO = $Repo
$head = git -C $Repo rev-parse HEAD
$code = Join-Path $Repo 'scripts\home_server\maint.py'
$env:PYTHONUTF8 = '1'
python $code job stalled --dry --sha $head
$log = Get-Content -LiteralPath (Join-Path $State 'stalled.dry.log') -Encoding UTF8
Check (@($log)[-1] -match '^stalled: \d+ rows') 'the stalled report of this commit runs to its end'
Check (-not ($log -match '^job\treaper')) 'it asks for no job that a Windows PC cannot have'
python $code job sweep --dry --sha $head
$last = (Get-Content -LiteralPath $Runs -Encoding UTF8)[-1] -split "`t"
$log = Get-Content -LiteralPath (Join-Path $State 'sweep.dry.log') -Encoding UTF8
# With no gh token it knows no PR. So it keeps everything, says so, and ends with 1.
Check ($last[2] -eq 'sweep' -and $last[4] -eq 'exit 1' -and ($log -match '^worktrees: 0 can go') -and ($log -match '^PR state: not known')) 'the sweep of this commit runs to its end, and keeps all when it cannot tell'
python (Join-Path $PSScriptRoot 'laptop_maint_test.py')
Check ($LASTEXITCODE -eq 0) 'the freeze rule and the removal work on Windows'
Remove-Item Env:\METORITE_REPO

$noop = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\whoami.exe"
Register-ScheduledTask -TaskPath '\' -TaskName $Other -Action $noop | Out-Null
$before = (Get-ScheduledTask).Count
$lines = (Get-Content -LiteralPath $Runs).Count
& $Ps1 -Action Disable -Job sweep
Check (-not (Task 'Metorite maint sweep') -and (Task 'Metorite maint stalled')) 'Disable removes the task of one job'
& $Ps1 -Action Uninstall
Check (-not (Task 'Metorite maint stalled')) 'the uninstall removes the task'
Check ($null -ne (Task $Other) -and (Get-ScheduledTask).Count -eq $before - 2) 'the uninstall removes no other task'
Check ((Test-Path -LiteralPath $Maint) -and (Get-Content -LiteralPath $Runs).Count -eq $lines) 'the uninstall removes no file'
Check (-not (IsOn 'stalled')) 'maint.py reads a removed task as off'
& $Ps1 -Action Uninstall  # with nothing there
Unregister-ScheduledTask -TaskPath '\' -TaskName $Other -Confirm:$false
Write-Output 'All checks passed.'
