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

Check (Refused { & $Ps1 -Action Enable -Job sweep }) 'Enable refuses before the install'
& $Ps1 -Action Install -Repo $env:METORITE_REPO -Ref HEAD
$want = git -C $env:METORITE_REPO rev-parse 'HEAD:scripts/home_server/maint.py'
$got = git -C $env:METORITE_REPO hash-object --no-filters $Maint
Check ($want -eq $got) 'the installed maint.py has the bytes of the commit'
Check ((Get-ChildItem -LiteralPath $Lib -Force).Count -eq 1) 'the install left no other file'
Check (-not (Task 'Metorite maint sweep')) 'the install registers no task'

Check (Refused { & $Ps1 -Action Enable -Job sweep }) 'Enable refuses with no dry run'
DryLine 'sweep' 'exit 1'
DryLine 'stalled' 'ok'
Check (Refused { & $Ps1 -Action Enable -Job sweep }) 'Enable refuses after a dry run that failed'
Check (-not (Task 'Metorite maint sweep')) 'a refusal registers no task'

DryLine 'sweep' 'ok'
& $Ps1 -Action Enable -Job sweep
& $Ps1 -Action Enable -Job stalled
& $Ps1 -Action Enable -Job stalled  # again: it replaces its own task
foreach ($job in 'sweep', 'stalled') {
  $t = Task "Metorite maint $job"
  Check ($null -ne $t) "$job is registered"
  Check ("$($t.Principal.RunLevel)" -eq 'Limited') "$job has no admin right"
  Check ($t.Settings.StartWhenAvailable) "$job runs after a missed time"
  Check ($t.Actions[0].Arguments -match "maint\.py`" run $job$") "$job starts the right job, and no dry run"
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
