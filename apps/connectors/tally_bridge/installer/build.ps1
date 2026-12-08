# Build the Windows installer of the Tally bridge (TLY-5 PR B).
#
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 0.1.0
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Version 0.1.0 -Brand aroh
#
# Needs: uv, and Inno Setup 6 (ISCC.exe). Output: dist\<Brand>ConnectorSetup-<version>.exe.
# The build is unsigned. Signing waits for the owner's certificate.
# -Brand (AROH-3d, task 4272) sets the default brand of the words of the
# bridge. The BRAND key of the settings file still wins on the office PC.
param(
    [string]$Version = "0.1.0",
    [ValidateSet("metorite", "aroh")][string]$Brand = "metorite"
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

# The spec packs this file next to tally_bridge\brand.py. The build removes it
# again, so the repo never holds it.
$brandFile = "tally_bridge\brand_default.txt"
Set-Content -Path $brandFile -Value $Brand -NoNewline -Encoding ascii
try {

# Only the locked versions (uv.lock, with hashes): the program, pywin32 and
# the build group with PyInstaller. Never the newest versions on PyPI.
uv sync --frozen --group build --python 3.12
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }
uv run --frozen --group build pyinstaller installer\tally_bridge.spec --noconfirm --distpath dist --workpath build
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
} finally {
    Remove-Item -Path $brandFile -ErrorAction SilentlyContinue
}

$env:TALLY_BRIDGE_VERSION = $Version
# CONN-D1: the file name takes the product name of tally_bridge\brand.py.
$product = @{ aroh = "Aroh"; metorite = "Metorite" }[$Brand]
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 is not installed: $iscc" }
& $iscc "/DSetupBase=${product}ConnectorSetup" installer\tally_bridge.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (ISCC exit $LASTEXITCODE)" }
Write-Host "Built dist\${product}ConnectorSetup-$Version.exe"
