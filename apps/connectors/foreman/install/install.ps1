# The installer of the Foreman for Windows (FORGE-8b, metorite_forge.md §14.2).
#
# The app serves it as /foreman/install.ps1. `foremanInstallBuild.mjs` fills the four @@ slots, drops each
# comment line, and puts the body in one script block. PowerShell reads the whole block before it runs a
# line, so a download that stops early runs nothing. This file does not run by itself.
#
# It runs on Windows PowerShell 5.1. It uses no `exit`, because that closes the window of the person.
# No token comes here: `foreman connect --code` asks for the setup code at its own hidden prompt.
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { Write-Host 'This command is for Windows. On Linux and macOS, use the other command.'; return }
$who = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if ($who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host 'Do not run this command as an administrator. Nothing was installed. Open a normal PowerShell window and run it there.'
  return
}
$node = Get-Command 'node.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$good = $false
if ($node) {
  & $node.Source -e 'process.exit(parseInt(process.versions.node)>=@@NODE@@?0:1)'
  $good = $LASTEXITCODE -eq 0
}
if (-not $good) {
  Write-Host 'Metorite Foreman needs Node @@NODE@@ or newer: install it from https://nodejs.org, open a new terminal, and run the command again.'
  return
}
$boot = '@@BOOT@@'
& $node.Source --input-type=module -e $boot '@@URL@@' '@@SHA256@@'
