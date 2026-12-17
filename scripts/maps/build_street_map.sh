#!/usr/bin/env bash
# build_street_map.sh — cut our street map file from a Protomaps build (STU-MAPS 11c, task 6242).
#
# Usage:
#   bash scripts/maps/build_street_map.sh full    OUT.pmtiles   # the file of the box, about 4.0 GB
#   bash scripts/maps/build_street_map.sh local   OUT.pmtiles   # the local stack, about 22 MB
#   bash scripts/maps/build_street_map.sh fixture               # tests/fixtures/maps/street_map_fixture.pmtiles
#   bash scripts/maps/build_street_map.sh full --dry-run        # print the sizes, download no tile
#   ... --build 20261212                                        # another daily build of Protomaps
#
# The work is in workbench/control_plane/scripts/maps-street-map.mjs. It reads the build with HTTP
# range requests (header, directories, the tiles of the regions), so it never downloads the whole
# build. `full` is the world at zoom 0 to 6 and India in full (zoom 0 to 15), inside the DataMeet
# outline of gateway/maps/data/india-outline.geojson. Measured on the build of 2026-12-12:
# 4,743,320 tiles, 4,016,832,839 bytes.
#
# The file holds OpenStreetMap data (ODbL). The map part credits OpenStreetMap, always.
#
# A test never runs this script. The tests read the small fixture that `fixture` writes.
# Deploy: docs/street_map.md (grant deploy-write). The gateway reads the file at
# MAPS_PMTILES_PATH (MAPS-1a D6).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
CP="$REPO/workbench/control_plane"

preset="${1:-}"
case "$preset" in
  full|local)
    shift
    out=""
    if [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then out="$1"; shift; fi
    ;;
  fixture)
    shift
    out="$REPO/tests/fixtures/maps/street_map_fixture.pmtiles"
    ;;
  *) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac

[ -d "$CP/node_modules/pmtiles" ] || { echo "!! run: cd \"$CP\" && npm install"; exit 1; }

args=(--preset "$preset")
[ -n "$out" ] && args+=(--out "$(cd "$(dirname "$out")" && pwd)/$(basename "$out")")
cd "$CP"
# The full preset holds about 4.7 million entries: its dry run peaked at 2,442 MB (docs/street_map.md).
exec node --max-old-space-size=8192 scripts/maps-street-map.mjs "${args[@]}" "$@"
