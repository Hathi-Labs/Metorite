# shellcheck shell=bash
# ════════════════════════════════════════════════════════════════════════════
# The unit files of each release (AROH-ZDT follow-up 1, task 6378).
#
# The live units must run with the unit files of the code that they run. A
# release refused after bootstrap.sh, a step that went back to the old
# folder, or a rollback must not start the old code with the new files.
#
# So root keeps one SET of unit files for each release sha, in the store:
#   STORE/<sha>/<unit>             the unit file
#   STORE/<sha>/<unit>.d/*.conf    its drop-ins (the Hostinger ones, then GCP)
#
# The store is root's own folder. The release folders belong to acb, and root
# runs no file of them (lib.sh), so a set never comes from a release folder.
#
#   units_stage SHA ROOT       the set of SHA from the clone ROOT (root's clone)
#   units_save_installed SHA   the set of SHA from the files installed now,
#                              only when SHA has no set yet
#   units_install SHA          install the set of SHA. 1 when SHA has no set,
#                              and nothing changed. 2 when a copy failed: the
#                              installed units are then broken, so the caller
#                              stops (fail closed)
#   units_prune KEEP_SHA...    remove each set that is not in KEEP_SHA
#
# Each caller runs `systemctl daemon-reload` after units_install.
# The callers run these functions after `||`, where bash turns off `set -e`.
# So each step returns on its own failure: a set is whole, or it is not used.
# bootstrap.sh and release.sh source this file. So does the test
# tests/unit/test_aroh_release_units.py, with both folders in a temp folder.
# ════════════════════════════════════════════════════════════════════════════

AROH_UNITS_STORE="${AROH_UNITS_STORE:-/usr/local/lib/aroh/units}"
AROH_SYSTEMD_DIR="${AROH_SYSTEMD_DIR:-/etc/systemd/system}"
LIVE_UNITS=(acb.service acb-customer-console.service acb-gateway.service acb-workbench.service
            acb-operator-console.service acb-agent-edge.service)

_units_sha_ok() { [[ "${1:-}" =~ ^[0-9a-f]{40}$ ]]; }

units_stage() {
  local sha="$1" root="$2" tmp u c
  _units_sha_ok "$sha" || { printf '!! [aroh-units] not a full sha: %s\n' "$sha" >&2; return 1; }
  install -d -m 0755 "$AROH_UNITS_STORE" || return 1
  tmp="$(mktemp -d "$AROH_UNITS_STORE/.stage.XXXXXX")" || return 1
  [ -n "$tmp" ] && [ -d "$tmp" ] || return 1
  for u in "${LIVE_UNITS[@]}"; do
    [ -f "$root/deploy/hostinger/$u" ] || { rm -rf -- "$tmp"; printf '!! [aroh-units] %s has no %s\n' "$root" "$u" >&2; return 1; }
    install -m 0644 "$root/deploy/hostinger/$u" "$tmp/$u" || { rm -rf -- "$tmp"; return 1; }
    install -d -m 0755 "$tmp/$u.d" || { rm -rf -- "$tmp"; return 1; }
    for c in "$root/deploy/hostinger/$u.d"/*.conf "$root/deploy/gcp/units/$u.d"/*.conf; do
      [ -f "$c" ] || continue
      install -m 0644 "$c" "$tmp/$u.d/" || { rm -rf -- "$tmp"; return 1; }
    done
  done
  chmod 0755 "$tmp" || { rm -rf -- "$tmp"; return 1; }
  rm -rf -- "${AROH_UNITS_STORE:?}/$sha" || { rm -rf -- "$tmp"; return 1; }
  mv -T "$tmp" "$AROH_UNITS_STORE/$sha" || { rm -rf -- "$tmp"; return 1; }
}

units_save_installed() {
  local sha="$1" tmp u c
  _units_sha_ok "$sha" || { printf '!! [aroh-units] not a full sha: %s\n' "$sha" >&2; return 1; }
  [ -d "$AROH_UNITS_STORE/$sha" ] && return 0
  install -d -m 0755 "$AROH_UNITS_STORE" || return 1
  tmp="$(mktemp -d "$AROH_UNITS_STORE/.stage.XXXXXX")" || return 1
  [ -n "$tmp" ] && [ -d "$tmp" ] || return 1
  for u in "${LIVE_UNITS[@]}"; do
    [ -f "$AROH_SYSTEMD_DIR/$u" ] || { rm -rf -- "$tmp"; printf '!! [aroh-units] %s is not installed\n' "$u" >&2; return 1; }
    install -m 0644 "$AROH_SYSTEMD_DIR/$u" "$tmp/$u" || { rm -rf -- "$tmp"; return 1; }
    install -d -m 0755 "$tmp/$u.d" || { rm -rf -- "$tmp"; return 1; }
    for c in "$AROH_SYSTEMD_DIR/$u.d"/*.conf; do
      [ -f "$c" ] || continue
      install -m 0644 "$c" "$tmp/$u.d/" || { rm -rf -- "$tmp"; return 1; }
    done
  done
  chmod 0755 "$tmp" || { rm -rf -- "$tmp"; return 1; }
  mv -T "$tmp" "$AROH_UNITS_STORE/$sha" || { rm -rf -- "$tmp"; return 1; }
}

# A drop-in that the set does not hold leaves: the folder of each unit is
# emptied first, so a set of an older release drops a newer drop-in.
units_install() {
  local sha="$1" set u c
  _units_sha_ok "$sha" || { printf '!! [aroh-units] not a full sha: %s\n' "$sha" >&2; return 1; }
  set="$AROH_UNITS_STORE/$sha"
  for u in "${LIVE_UNITS[@]}"; do
    [ -f "$set/$u" ] || { printf '!! [aroh-units] no unit set for %s\n' "${sha:0:12}" >&2; return 1; }
  done
  for u in "${LIVE_UNITS[@]}"; do
    install -m 0644 "$set/$u" "$AROH_SYSTEMD_DIR/$u" || return 2
    rm -rf -- "${AROH_SYSTEMD_DIR:?}/$u.d" || return 2
    install -d -m 0755 "$AROH_SYSTEMD_DIR/$u.d" || return 2
    for c in "$set/$u.d"/*.conf; do
      [ -f "$c" ] || continue
      install -m 0644 "$c" "$AROH_SYSTEMD_DIR/$u.d/" || return 2
    done
  done
  printf '    installed the unit set of %s\n' "${sha:0:12}"
}

units_prune() {
  local d b k skip
  for d in "$AROH_UNITS_STORE"/* "$AROH_UNITS_STORE"/.stage.*; do
    { [ -d "$d" ] && [ ! -L "$d" ]; } || continue
    b="$(basename "$d")"
    skip=""
    for k in "$@"; do [ "$b" = "$k" ] && skip=1; done
    [ -n "$skip" ] && continue
    rm -rf --one-file-system -- "$d"
  done
}
