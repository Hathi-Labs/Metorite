# Build the Windows installer of the Tally bridge (TLY-5 PR B).
#
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Brand aroh
# -Version is for a test build. Empty reads tally_bridge\__init__.py, the one
# home of the version.
#
# Needs: uv, and Inno Setup 6 (ISCC.exe). Output: dist\<Brand>ConnectorSetup-<version>.exe.
# The build is unsigned. Signing waits for the owner's certificate.
# -Brand (AROH-3d, task 4272) sets the default brand of the words of the
# bridge. The BRAND key of the settings file still wins on the office PC.
# -LinkUrl (CONN-7c, task 5689) sets the LINK_URL default of the build, so a
# fresh install shows the pairing code with no edit of settings.json. Empty
# packs no default. LINK_URL in the settings file still wins.
param(
    [string]$Version = "",
    [ValidateSet("metorite", "aroh")][string]$Brand = "metorite",
    [string]$LinkUrl = ""
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not $Version) {
    $m = Select-String -Path "tally_bridge\__init__.py" -Pattern '^__version__ = "([^"]+)"' | Select-Object -First 1
    if (-not $m) { throw "No __version__ line in tally_bridge\__init__.py" }
    $Version = $m.Matches[0].Groups[1].Value
}

# A scheme and a host only, https. A bad value fails here, not on the office PC.
if ($LinkUrl -and $LinkUrl -notmatch '^https://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$') {
    throw "-LinkUrl must be https:// and a host only, such as https://x.example: '$LinkUrl'"
}

# The spec packs this file next to tally_bridge\brand.py. The build removes it
# again, so the repo never holds it.
$brandFile = "tally_bridge\brand_default.txt"
Set-Content -Path $brandFile -Value $Brand -NoNewline -Encoding ascii
$linkFile = "tally_bridge\link_url_default.txt"
Remove-Item -Path $linkFile -ErrorAction SilentlyContinue
if ($LinkUrl) { Set-Content -Path $linkFile -Value $LinkUrl -NoNewline -Encoding ascii }
try {

# Only the locked versions (uv.lock, with hashes): the program, pywin32 and
# the build group with PyInstaller. Never the newest versions on PyPI.
uv sync --frozen --group build --python 3.12
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }
uv run --frozen --group build pyinstaller installer\tally_bridge.spec --noconfirm --distpath dist --workpath build
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
} finally {
    Remove-Item -Path $brandFile -ErrorAction SilentlyContinue
    Remove-Item -Path $linkFile -ErrorAction SilentlyContinue
}

$env:TALLY_BRIDGE_VERSION = $Version
# CONN-D1: the file name takes the product name of tally_bridge\brand.py.
$product = @{ aroh = "Aroh"; metorite = "Metorite" }[$Brand]
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 is not installed: $iscc" }
& $iscc "/DSetupBase=${product}ConnectorSetup" "/DProductName=$product" installer\tally_bridge.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (ISCC exit $LASTEXITCODE)" }
Write-Host "Built dist\${product}ConnectorSetup-$Version.exe"
