#!/usr/bin/env bash
# Build the sandbox image ON the sandbox box (task 5057, WS-43b, WS-43y1a).
#
# The context is a copy of apps/services/orchestrator (Dockerfile.coding-sandbox
# and sandbox/), which push.sh sends to $SANDBOX_BOX_LIB/context with the git
# commit in context/SOURCE_SHA. The image gets the name and tag
#   metorite-sandbox:<first 12 of the commit>
# and the broker runs it by its image id (sandbox_image=sha256:<id>), never by
# the tag (maf_coding_engine.md §7.2). /etc/metorite-sandbox/image.env records
# the tag, the id and the commit.
#
# The smoke test runs the image the way the broker does: runsc, no network,
# read-only root, no caps, a uid with no passwd entry. It imports the data
# toolkit and the door client, and uid 65534 reads the baked egress proxy.
#
# Usage:
#   build_image.sh --print   print the build and smoke commands (default)
#   build_image.sh --check   exit 0 when image.env names an image that exists
#   build_image.sh --apply   build, smoke, record (root, gate WS43-G2)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

readonly CONTEXT="${SANDBOX_IMAGE_CONTEXT:-$SANDBOX_BOX_LIB/context}"
readonly NAME=metorite-sandbox
readonly RECORD="$SANDBOX_BOX_ETC/image.env"

source_sha() {
  local sha
  sha="$(tr -d '[:space:]' <"$CONTEXT/SOURCE_SHA" 2>/dev/null || true)"
  if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then
    echo "refused: $CONTEXT/SOURCE_SHA must hold a full git commit" >&2
    exit 4
  fi
  printf '%s\n' "$sha"
}

tag() {
  local sha
  sha="$(source_sha)"
  printf '%s:%s\n' "$NAME" "${sha:0:12}"
}

smoke_args() {
  printf '%s\n' run --rm --runtime runsc --network none --read-only \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 \
    --memory 1g --memory-swap 1g --tmpfs /tmp:rw,nosuid,nodev,size=64m
}

print_plan() {
  local t
  t="$(tag)"
  echo "docker build --pull=false -f $CONTEXT/Dockerfile.coding-sandbox -t $t $CONTEXT"
  echo "docker $(smoke_args | tr '\n' ' ')--user 4242:4242 <id> python3 -I -c 'import pandas, duckdb, metorite_door'"
  echo "docker $(smoke_args | tr '\n' ' ')--user 65534:65534 <id> python3 -I -c 'open(\"/opt/mtr-egress/egress_proxy.py\").read()'"
  local sha
  sha="$(source_sha)"
  echo "write $RECORD: SANDBOX_IMAGE_TAG=$t SANDBOX_IMAGE=<id> SANDBOX_IMAGE_SOURCE=$sha"
}

smoke() {
  local id="$1" out
  mapfile -t args < <(smoke_args)
  out="$(docker "${args[@]}" --user 4242:4242 "$id" python3 -I -c \
    'import pandas, duckdb, metorite_door, platform; print("gvisor-ok", platform.release())')"
  [[ "$out" == gvisor-ok* ]] || { echo "FAIL import smoke: $out" >&2; return 1; }
  docker "${args[@]}" --user 65534:65534 "$id" python3 -I -c \
    'open("/opt/mtr-egress/egress_proxy.py").read(); print("proxy-ok")' | grep -q proxy-ok \
    || { echo "FAIL uid 65534 cannot read the baked egress proxy" >&2; return 1; }
  echo "PASS image smoke under runsc ($out)"
}

apply() {
  need_gate WS43-G2
  need_root --apply
  local t id
  t="$(tag)"
  DOCKER_BUILDKIT=1 docker build -f "$CONTEXT/Dockerfile.coding-sandbox" -t "$t" "$CONTEXT"
  id="$(docker image inspect --format '{{.Id}}' "$t")"
  smoke "$id"
  install -d -m 0755 "$SANDBOX_BOX_ETC"
  printf 'SANDBOX_IMAGE_TAG=%s\nSANDBOX_IMAGE=%s\nSANDBOX_IMAGE_SOURCE=%s\nSANDBOX_IMAGE_BUILT=%s\n' \
    "$t" "$id" "$(source_sha)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$RECORD"
  chmod 0644 "$RECORD"
  echo "built $t id $id"
}

check() {
  local id
  [[ -f "$RECORD" ]] || { echo "FAIL no $RECORD" >&2; return 1; }
  id="$(sed -n 's/^SANDBOX_IMAGE=//p' "$RECORD")"
  [[ "$id" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "FAIL $RECORD has no image id" >&2; return 1; }
  docker image inspect "$id" >/dev/null 2>&1 || { echo "FAIL image $id is gone" >&2; return 1; }
  echo "PASS image $(sed -n 's/^SANDBOX_IMAGE_TAG=//p' "$RECORD") $id"
}

case "${1:---print}" in
  --print) print_plan ;;
  --check) check ;;
  --apply) apply ;;
  *) echo "usage: $0 [--print|--check|--apply]" >&2; exit 64 ;;
esac
