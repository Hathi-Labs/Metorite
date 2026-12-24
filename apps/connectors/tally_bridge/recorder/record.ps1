<#
.SYNOPSIS
  Records the answers of TallyPrime to the bridge's requests. No Python needed.

.DESCRIPTION
  Each file of ..\fixtures\requests holds placeholders. This script fills
  them in, sends each file to TallyPrime with POST, and saves the answer, the
  headers and one line in run_log.txt. It reads only: every request is an
  Export (TALLYREQUEST Export), never an Import.

  The answers hold real company data. Scrub them before they leave this PC
  (RERECORD.md, "The scrub").

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File record.ps1 -Company "Alpha Co 2026-27" `
    -Ledger "HDFC Bank" -YearFrom 2026-04-01 -AsOf 2026-11-30 `
    -MonthFrom 2026-11-01 -MonthTo 2026-11-30 `
    -Guid "<a GUID from R09b>" -VoucherType "Sales" -VoucherNumber "101"
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Company,
  [Parameter(Mandatory = $true)][string]$Ledger,
  [Parameter(Mandatory = $true)][string]$YearFrom,
  [Parameter(Mandatory = $true)][string]$AsOf,
  [Parameter(Mandatory = $true)][string]$MonthFrom,
  [Parameter(Mandatory = $true)][string]$MonthTo,
  [string]$Guid = '',
  [string]$VoucherType = '',
  [string]$VoucherNumber = '',
  [string]$Url = 'http://127.0.0.1:9000',
  [string]$Requests = (Join-Path $PSScriptRoot '..\fixtures\requests'),
  [string]$Out = (Join-Path (Get-Location) ('tally-answers-' + (Get-Date -Format 'yyyyMMdd-HHmmss')))
)
$ErrorActionPreference = 'Stop'

function ConvertTo-TallyDate([string]$text, [string]$name) {
  try {
    return [datetime]::ParseExact($text, 'yyyy-MM-dd', $null).ToString('yyyyMMdd')
  } catch {
    throw "Write -$name as YYYY-MM-DD, for example 2026-04-01."
  }
}

# An input goes into the XML only as escaped text, never as markup.
function Escape([string]$text) { return [System.Security.SecurityElement]::Escape($text) }

$dates = @{
  'YEAR-FROM'  = (ConvertTo-TallyDate $YearFrom 'YearFrom')
  'AS-OF'      = (ConvertTo-TallyDate $AsOf 'AsOf')
  'MONTH-FROM' = (ConvertTo-TallyDate $MonthFrom 'MonthFrom')
  'MONTH-TO'   = (ConvertTo-TallyDate $MonthTo 'MonthTo')
}
if (-not ($dates['YEAR-FROM'] -le $dates['MONTH-FROM'] -and $dates['MONTH-FROM'] -le $dates['MONTH-TO'] -and $dates['MONTH-TO'] -le $dates['AS-OF'])) {
  throw 'Give YearFrom <= MonthFrom <= MonthTo <= AsOf.'
}

# The zero GUID of R11b. The bridge's tests check that this script names it.
$sampleGuid = '00000000-0000-0000-0000-000000000000-00000000'
$fills = [ordered]@{
  'COMPANY NAME' = (Escape $Company)
  'LEDGER NAME'  = (Escape $Ledger)
}
foreach ($k in $dates.Keys) { $fills[$k] = $dates[$k] }
# The same dates as TDL date text (01-Nov-2026), for the FILTER formula of a
# voucher collection. The month names are English under every Windows locale.
$tdl = @{ 'TDL-YEARSTART' = 'YEAR-FROM'; 'TDL-ASOF' = 'AS-OF'; 'TDL-MONTHSTART' = 'MONTH-FROM'; 'TDL-MONTHEND' = 'MONTH-TO' }
foreach ($k in $tdl.Keys) {
  $fills[$k] = [datetime]::ParseExact($dates[$tdl[$k]], 'yyyyMMdd', $null).ToString('dd-MMM-yyyy', [System.Globalization.CultureInfo]::InvariantCulture)
}
if ($Guid) { $fills[$sampleGuid] = (Escape $Guid) }
if ($VoucherType) { $fills['VOUCHER TYPE'] = (Escape $VoucherType) }
if ($VoucherNumber) { $fills['>NUMBER<'] = '>' + (Escape $VoucherNumber) + '<' }

$tokenPattern = New-Object System.Text.RegularExpressions.Regex (
  ((@($fills.Keys) | ForEach-Object { [regex]::Escape($_) }) -join '|')
)

New-Item -ItemType Directory -Force -Path $Out | Out-Null
$log = Join-Path $Out 'run_log.txt'
"run at $((Get-Date).ToString('o'))  url=$Url  year-from=$($dates['YEAR-FROM'])  as-of=$($dates['AS-OF'])  month=$($dates['MONTH-FROM'])..$($dates['MONTH-TO'])" |
  Set-Content -Encoding UTF8 $log

function Save-Answer($name, $response, [int]$ms) {
  $raw = $response.RawContentStream.ToArray()
  [System.IO.File]::WriteAllBytes((Join-Path $Out "$name.answer.xml"), $raw)
  $head = @("HTTP $($response.StatusCode)")
  foreach ($h in $response.Headers.Keys) { $head += "${h}: $($response.Headers[$h])" }
  $head | Set-Content -Encoding UTF8 (Join-Path $Out "$name.headers.txt")
  "$name  HTTP $($response.StatusCode)  $($raw.Length) bytes  $ms ms" | Add-Content -Encoding UTF8 $log
}

# R01: TallyPrime answers a plain GET with "TallyPrime Server is Running".
try {
  $r = Invoke-WebRequest -Uri $Url -Method Get -UseBasicParsing -TimeoutSec 30
  Save-Answer 'R01_get' $r 0
} catch {
  "R01_get  FAILED  $($_.Exception.Message)" | Add-Content -Encoding UTF8 $log
  throw "TallyPrime does not answer on $Url. Open TallyPrime, and turn on its port (F1 Help > Settings > Connectivity)."
}

# Wait until TallyPrime answers R01 again, up to $seconds. A heavy request can
# leave port 9000 silent (run 5: R03b hung Tally for 300 s), and then every
# later request fails. Returns $true when Tally answers.
function Wait-Tally([int]$seconds) {
  $end = (Get-Date).AddSeconds($seconds)
  while ((Get-Date) -lt $end) {
    try {
      $up = Invoke-WebRequest -Uri $Url -Method Get -UseBasicParsing -TimeoutSec 10
      if ($up.Content -match 'Server is Running') { return $true }
    } catch { }
    Start-Sleep -Seconds 5
  }
  return $false
}

foreach ($file in Get-ChildItem -Path $Requests -Filter 'R*.xml' | Sort-Object Name) {
  if (-not (Wait-Tally 300)) {
    "$($file.Name)  SKIPPED  TallyPrime did not answer R01 for 300 s" | Add-Content -Encoding UTF8 $log
    throw "TallyPrime stopped answering on $Url. Restart it (pick 'Use License From Network'), then run this script again."
  }
  $name = [System.IO.Path]::GetFileNameWithoutExtension($file.Name)
  $body = [System.IO.File]::ReadAllText($file.FullName, [System.Text.Encoding]::UTF8)
  # One pass: an input that holds a token text (a company named
  # "AS-OF Traders") is never filled a second time.
  $body = $tokenPattern.Replace($body, { param($m) $fills[$m.Value] })
  $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
  [System.IO.File]::WriteAllBytes((Join-Path $Out "$name.request.xml"), $bytes)
  $watch = [System.Diagnostics.Stopwatch]::StartNew()
  try {
    $r = Invoke-WebRequest -Uri $Url -Method Post -Body $bytes -ContentType 'text/xml; charset=utf-8' -UseBasicParsing -TimeoutSec 120
    Save-Answer $name $r $watch.ElapsedMilliseconds
  } catch {
    "$name  FAILED  $($_.Exception.Message)" | Add-Content -Encoding UTF8 $log
  }
}
Write-Host "The answers are in $Out. Scrub them before they leave this PC."
