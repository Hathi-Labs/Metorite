# shellcheck shell=bash
# ════════════════════════════════════════════════════════════════════════════
# The switch of a zero-downtime release (AROH-REL, task 6345).
#
# release.sh sources this file on the Aroh VM. The test
# tests/unit/test_gcp_release.py and the rehearsal
# scripts/aroh/zdr_rehearsal.sh source it too, with fake hooks, in a
# temporary folder. So this file holds the ORDER of the switch, and no
# command of the box. The caller defines these hooks:
#
#   zdr_cand_start DIR   start the candidates from the folder DIR on the side ports
#   zdr_cand_health DIR  0 when each candidate answers well, else not 0
#   zdr_cand_stop        stop the candidates (no error when none runs)
#   zdr_cand_keep        keep the candidates running with no time limit
#   zdr_live_stop        stop the live units (the gateway drains first)
#   zdr_live_start       start the live units on the folder that ZDR_LINK
#                        names now, and wait until each one answers. Not 0
#                        when one does not answer
#   zdr_settle           wait until the proxy sends to the live units again
#
# and these variables:
#
#   ZDR_LINK      the live path, a symlink to one release folder (/opt/acb/app)
#   ZDR_RELEASES  the folder of the releases (/opt/aroh/releases)
#   ZDR_PREVIOUS  a symlink to the release before the live one (/opt/aroh/previous)
#
# The order, and the rule of each step:
#   1. the candidates start from the NEW folder. The live units still serve,
#   2. the health check of the candidates. A failure stops the candidates and
#      ends with AROH-SWITCH state=refused. The live path does not change,
#   3. the live units stop, while the path still names the OLD folder. So a
#      draining process never loads a file of the new folder. The proxy
#      sends each request to a candidate from now on,
#   4. the live path moves to the new folder, in one rename,
#   5. the live units start on it. A failure moves the path back, starts the
#      live units on the old folder, and ends with state=rolled-back,
#   6. the candidates stop, and the old folder stays as ZDR_PREVIOUS.
# The candidates are never stopped while no live unit answers. When neither
# folder comes up, they keep serving with no time limit
# (state=failed-candidates-serve), until a person looks.
#
# The last line is the evidence:
#   AROH-SWITCH from=<sha> to=<sha> state=<state> seconds=<n> flip_at=<n>
# seconds counts from the start of the candidates to the end. flip_at is the
# second at which the live path moved (- when it did not move).
# ════════════════════════════════════════════════════════════════════════════

# zdr_sha_of DIR: the sha that names a release folder, or nothing. Each
# helper here returns 0, so a caller under `set -e` reads an empty value.
zdr_sha_of() {
  local b
  b="$(basename "$1")"
  if [[ "$b" =~ ^[0-9a-f]{40}$ ]]; then printf '%s' "$b"; fi
}

# zdr_release_dir SHA: the folder of SHA. It refuses anything that is not a
# full sha, so no path can come in through it.
zdr_release_dir() {
  [[ "$1" =~ ^[0-9a-f]{40}$ ]] || { printf '!! [aroh-switch] not a full sha: %s\n' "$1" >&2; return 1; }
  printf '%s/%s' "$ZDR_RELEASES" "$1"
}

# zdr_link_dir LINK: the release folder that LINK names, or nothing when
# LINK is not a symlink to a release folder that exists.
zdr_link_dir() {
  local t
  [ -L "$1" ] || return 0
  t="$(readlink "$1")"
  case "$t" in "$ZDR_RELEASES"/*) ;; *) return 0 ;; esac
  if [ "$(dirname "$t")" = "$ZDR_RELEASES" ] && [ -n "$(zdr_sha_of "$t")" ] && [ -d "$t" ]; then
    printf '%s' "$t"
  fi
}
zdr_live_dir() { zdr_link_dir "$ZDR_LINK"; }
zdr_previous_dir() { zdr_link_dir "$ZDR_PREVIOUS"; }

# zdr_point LINK DIR: make LINK a symlink to DIR in one rename, so no reader
# ever sees LINK missing. ZDR_AS runs the two commands (as acb on the VM,
# because acb owns the folder of the link). It is empty in the test.
zdr_point() {
  local link="$1" dir="$2" tmp
  tmp="$link.zdr-new"
  ${ZDR_AS:-} ln -sfn "$dir" "$tmp" && ${ZDR_AS:-} mv -Tf "$tmp" "$link"
}

zdr_line() {  # FROM TO STATE SECONDS [FLIP_AT]
  printf 'AROH-SWITCH from=%s to=%s state=%s seconds=%s flip_at=%s\n' "${1:-none}" "${2:-none}" "$3" "$4" "${5:--}"
}

# zdr_back OLD: start the live units on OLD again, after a failed step.
# Prints the state. The candidates stop only when the live units answer.
# The caller reads the state from stdout, so each hook prints to stderr.
zdr_back() {
  [ "$(zdr_live_dir)" = "$1" ] || zdr_point "$ZDR_LINK" "$1" >&2
  if zdr_live_start >&2; then
    zdr_settle >&2 || true
    zdr_cand_stop >&2 || true
    printf 'rolled-back'
  else
    printf '!! [aroh-switch] a live unit did not come up on %s either. The candidates keep serving. Read the journal.\n' \
      "$(zdr_sha_of "$1" | cut -c1-12)" >&2
    zdr_cand_keep >&2 || true
    printf 'failed-candidates-serve'
  fi
}

# zdr_switch DIR: switch the live path to the release folder DIR, by the
# order above. 0 only for switched and unchanged.
zdr_switch() {
  local new="$1" old old_sha new_sha t0 flip state
  t0="$SECONDS"
  new_sha="$(zdr_sha_of "$new")"
  { [ -n "$new_sha" ] && [ -d "$new" ] && [ "$(dirname "$new")" = "$ZDR_RELEASES" ]; } \
    || { printf '!! [aroh-switch] %s is not a release folder\n' "$new" >&2; return 1; }
  old="$(zdr_live_dir)"
  [ -n "$old" ] || { printf '!! [aroh-switch] %s is not a symlink to a release folder. Adopt it first.\n' "$ZDR_LINK" >&2; return 1; }
  old_sha="$(zdr_sha_of "$old")"
  if [ "$old" = "$new" ]; then
    printf '    the live path is at %s already. Nothing to switch.\n' "${new_sha:0:12}"
    zdr_line "$old_sha" "$new_sha" unchanged 0
    return 0
  fi

  printf '\n==> [aroh-switch] 1. The candidates of %s on the side ports\n' "${new_sha:0:12}"
  if ! zdr_cand_start "$new"; then
    zdr_cand_stop || true
    printf '!! [aroh-switch] the candidates did not start. The live path stays at %s.\n' "${old_sha:0:12}" >&2
    zdr_line "$old_sha" "$new_sha" refused $((SECONDS - t0))
    return 1
  fi
  printf '\n==> [aroh-switch] 2. The health check of the candidates\n'
  if ! zdr_cand_health "$new"; then
    zdr_cand_stop || true
    printf '!! [aroh-switch] a candidate failed its health check. The live path stays at %s.\n' "${old_sha:0:12}" >&2
    zdr_line "$old_sha" "$new_sha" refused $((SECONDS - t0))
    return 1
  fi

  printf '\n==> [aroh-switch] 3. The live units stop on %s. The candidates serve from now on.\n' "${old_sha:0:12}"
  if ! zdr_live_stop; then
    printf '!! [aroh-switch] a live unit did not stop. The live path stays at %s.\n' "${old_sha:0:12}" >&2
    state="$(zdr_back "$old")"
    [ "$state" = rolled-back ] && state=refused
    zdr_line "$old_sha" "$new_sha" "$state" $((SECONDS - t0))
    return 1
  fi

  printf '\n==> [aroh-switch] 4. The live path %s -> %s\n' "$ZDR_LINK" "$new"
  flip=$((SECONDS - t0))
  if ! zdr_point "$ZDR_LINK" "$new"; then
    state="$(zdr_back "$old")"
    zdr_line "$old_sha" "$new_sha" "$state" $((SECONDS - t0))
    return 1
  fi

  printf '\n==> [aroh-switch] 5. The live units start on %s\n' "${new_sha:0:12}"
  if ! zdr_live_start; then
    printf '!! [aroh-switch] a live unit did not come up on %s. Back to %s.\n' "${new_sha:0:12}" "${old_sha:0:12}" >&2
    zdr_live_stop || true
    state="$(zdr_back "$old")"
    zdr_line "$old_sha" "$new_sha" "$state" $((SECONDS - t0)) "$flip"
    return 1
  fi
  zdr_settle || true

  printf '\n==> [aroh-switch] 6. The candidates stop. %s stays as the previous release.\n' "${old_sha:0:12}"
  zdr_cand_stop || true
  zdr_point "$ZDR_PREVIOUS" "$old"
  zdr_line "$old_sha" "$new_sha" switched $((SECONDS - t0)) "$flip"
  return 0
}

# zdr_rollback: switch back to the previous release, by the same order, with
# the same health check. The folder of the release that leaves stays, and it
# becomes the previous release. So a second rollback goes forward again.
zdr_rollback() {
  local prev
  prev="$(zdr_previous_dir)"
  [ -n "$prev" ] || { printf '!! [aroh-switch] no previous release (%s)\n' "$ZDR_PREVIOUS" >&2; return 1; }
  zdr_switch "$prev"
}

# zdr_prune KEEP...: remove each release folder that is not the live one, not
# the previous one, and not one of KEEP. rm -rf does not follow a symlink.
zdr_prune() {
  local d live prev k skip
  live="$(zdr_live_dir)"; prev="$(zdr_previous_dir)"
  for d in "$ZDR_RELEASES"/*; do
    { [ -d "$d" ] && [ ! -L "$d" ]; } || continue
    [ -n "$(zdr_sha_of "$d")" ] || continue
    skip=""
    for k in "$live" "$prev" "$@"; do [ "$d" = "$k" ] && skip=1; done
    [ -n "$skip" ] && continue
    printf '    pruned the old release %s\n' "$(basename "$d" | cut -c1-12)"
    ${ZDR_AS:-} rm -rf --one-file-system -- "$d"
  done
}
