#!/usr/bin/env bash
# Build the macOS package of the connector (CONN-3b, task 5630).
#
#   bash installer/macos/build_macos.sh -b aroh -l https://x.example
#   bash installer/macos/build_macos.sh -b aroh -n   # print the steps only
# -v is for a test build. Without it the version comes from
# tally_bridge/__init__.py, the one home of the version.
#
# Needs: an Apple silicon Mac and uv. pkgbuild and productbuild come with macOS.
# Output: dist/<Brand>Connector-<version>-arm64.pkg.
# The package is unsigned. Signing waits for the Apple Developer ID.
# -b sets the default brand of the words of the program. The BRAND key of the
# settings file still wins on the machine.
# -l sets the LINK_URL default of the build, as build.ps1 -LinkUrl does
# (CONN-7c). Empty packs none. LINK_URL in the settings file still wins.
set -euo pipefail

usage() {
  echo "usage: build_macos.sh [-v <X.Y.Z>] -b <aroh|metorite> [-l https://host] [-n]" >&2
  exit 2
}

version=""
brand=""
link_url=""
dry=0
while getopts "v:b:l:n" opt; do
  case "$opt" in
    v) version="$OPTARG" ;;
    b) brand="$OPTARG" ;;
    l) link_url="$OPTARG" ;;
    n) dry=1 ;;
    *) usage ;;
  esac
done
if [ -z "$version" ]; then
  version="$(sed -n 's/^__version__ = "\([^"]*\)"$/\1/p' "$(dirname "${BASH_SOURCE[0]}")/../../tally_bridge/__init__.py")"
fi
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || usage
# The same names as PRODUCT_NAMES of tally_bridge/brand.py (the test checks).
case "$brand" in
  aroh) product="Aroh" ;;
  metorite) product="Metorite" ;;
  *) usage ;;
esac
# A scheme and a host only, https: the rule of build.ps1. A bad value fails
# here, not on the Mac of the person.
if [ -n "$link_url" ] && ! [[ "$link_url" =~ ^https://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
  echo "-l must be https:// and a host only, such as https://x.example" >&2
  exit 2
fi

if [ "$dry" = 0 ] && { [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; }; then
  echo "Build on an Apple silicon Mac. To print the steps on another system, add -n." >&2
  exit 1
fi

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

app_name="$product Connector.app"
app="dist/$app_name"
work="build/macos"
pkg="dist/${product}Connector-$version-arm64.pkg"
brand_file="tally_bridge/brand_default.txt"
link_file="tally_bridge/link_url_default.txt"

# Print one step, then run it. With -n, print it only.
run() {
  printf '+'
  printf ' %q' "$@"
  printf '\n'
  if [ "$dry" = 0 ]; then "$@"; fi
}

# The postinstall names the app of this brand.
render_postinstall() {
  sed "s/@APP_NAME@/$app_name/g" installer/macos/scripts/postinstall >"$work/scripts/postinstall"
  chmod 755 "$work/scripts/postinstall"
}

# The spec packs these files next to tally_bridge/brand.py. The build removes
# them again, so the repo never holds one.
if [ "$dry" = 0 ]; then
  trap 'rm -f "$brand_file" "$link_file"' EXIT
  printf '%s' "$brand" >"$brand_file"
  rm -f "$link_file"
  if [ -n "$link_url" ]; then printf '%s' "$link_url" >"$link_file"; fi
fi

run rm -rf "$app" "$pkg" "$work"
run mkdir -p "$work/root" "$work/scripts"

# Only the locked versions (uv.lock, with hashes). Never the newest on PyPI.
run uv sync --frozen --group build --python 3.12
# PyInstaller only logs a hidden import that it cannot find, and ends well. So
# check the menu-bar library here, before the build.
run uv run --frozen --group build python -c "import pystray._darwin"
run env "CONNECTOR_VERSION=$version" uv run --frozen --group build \
  pyinstaller installer/macos/connector_macos.spec --noconfirm --distpath dist --workpath build

# The frozen command line must start. This does not start the menu-bar program.
run "$app/Contents/MacOS/tally_bridge" version

run ditto "$app" "$work/root/$app_name"
run render_postinstall

# A relocatable bundle lets the installer update a copy in another folder in
# place of /Applications. A version check refuses an older test build.
run pkgbuild --analyze --root "$work/root" "$work/component.plist"
run plutil -replace 0.BundleIsRelocatable -bool NO "$work/component.plist"
run plutil -replace 0.BundleIsVersionChecked -bool NO "$work/component.plist"

run pkgbuild --root "$work/root" --component-plist "$work/component.plist" \
  --install-location /Applications --ownership recommended \
  --scripts "$work/scripts" --identifier "com.$brand.connector.pkg" --version "$version" \
  "$work/component.pkg"
run productbuild --product installer/macos/requirements.plist \
  --package "$work/component.pkg" "$pkg"

echo "Built $pkg"
