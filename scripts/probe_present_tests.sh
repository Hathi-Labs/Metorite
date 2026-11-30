#!/usr/bin/env bash
# CIV-31e: the default probe of scripts/bisect_main.sh and of
# scripts/home_server/auto_revert.py. It runs the given pytest node ids in the
# current directory, a checkout of the probed commit. It leaves out each id
# that is not in that tree.
#
# Usage: bash /abs/path/scripts/probe_present_tests.sh <test id>...
#
# Why. A failed test of a red batch can be new in the range. The good commit
# does not hold it, and pytest exits 4 there ("not found"). Before this helper,
# the probe called such a commit "cannot judge", and the bisect stopped.
#
# ⚠️ Run it by its ABSOLUTE path in the running checkout. The probed tree can be
# older than this file, and a relative path then exits 127 (cannot judge).
#
# The absent rule:
#   - CIV-31f: the helper first removes each trailing CR from each id. An id
#     from a CRLF file is then the same id.
#   - The file of an id is the text before its first "::". When that path is
#     not in the tree, the id is absent.
#   - The files that are in the tree are collected once:
#       $PROBE_PYTEST_CMD --collect-only -q -p no:cacheprovider -- <files>
#     When the collection exits 0 or 5, the helper reads the node id lines of
#     each file. CIV-31f: the rule applies to each file. A file that gives at
#     least one node id line is read: each id of that file whose exact node id
#     is not in that list is absent. A parametrize id can hold spaces, so the
#     match is exact (grep -Fx). A file that gives no node id line keeps its
#     ids. A module-level skip (pytest.importorskip, or pytest.skip with
#     allow_module_level=True) collects no test, and so does a file whose
#     tests the -m filter of the repo deselects. Those ids run, and pytest
#     exits 4 or 5: the caller cannot judge the commit.
#   - When the collection exits with another code (2: a collection error,
#     4: a usage or conftest error), no id is left out. pytest runs them all,
#     and its exit code stands. So while the file of an id is in the tree, a
#     collection error is never a pass.
#   - An id with no "::" names a whole path. It is absent only when the path
#     is not there.
#   - One limit. An id whose file is not in the tree passes with no pytest
#     run, also when the conftest does not load.
#
# CIV-31g: the probe runs as CI does. The box is not a GitHub runner. On the
# box, a connect to a CLOSED loopback port hangs, and it is not refused. A test
# that falls back to localhost:5432 then waits on many 10 s connects, and the
# pytest timeout fails it. A good commit then read "bad" (2026-11-30, 5 times).
#   - Each pytest call runs in a private network namespace with lo up
#     ($PROBE_NETNS_CMD). There, a closed loopback port refuses at once, as on
#     a GitHub runner, and no test can reach a service of the host.
#   - The tests run as the real user, not as root. "unshare -r" makes the
#     caller root, so the default wrapper then maps the real uid and gid back
#     in a nested user namespace. Root reads a mode-000 file, and a test that
#     skips for root always passes. CI runs as a normal user.
#   - The Python is 3.12 (UV_PYTHON), as in pr-check. With the default pytest
#     command, the helper syncs the venv once on the host first, because the
#     namespace has no network. The pytest calls then use uv run --no-sync.
#   - Fail closed. The helper first runs "true" in the wrapper. When that
#     fails (unshare is refused, or lo does not come up), the helper exits 3,
#     and no test runs on the shared network. A failed sync exits 3 too.
#   - The marker. Each call writes a marker file inside the wrapper, right
#     before it starts the command. When the marker is not there after a call,
#     the wrapper failed before pytest (a later unshare can fail under load).
#     The helper then exits 3, and the exit of the wrapper is never read as 1.
#
# Exit codes:
#   0  every id is absent (a test that is not in the tree cannot fail), or
#      pytest passed the ids that are present
#   1  pytest failed a present id
#   2  no test id is given
#   3  CIV-31g: the private network, the sync or a wrapper call failed
#      before pytest started
#   *  any other code of pytest: the caller cannot judge the commit
#
# Exit 0 does not always mean that a test ran. CIV-31f: auto_revert.py reads
# the two notes below on stderr, and it calls such a probe "absent", not
# "pass". So the parent of a culprit that added the test is no proof of the
# revert, and a test that main moved or deleted is no sign of a fix.
#
# Environment:
#   PROBE_PYTEST_CMD  the pytest command, as shell text. The helper adds the
#                     arguments after it. Default: uv run --no-sync python -m pytest
#   PROBE_NETNS_CMD   CIV-31g: the wrapper of each pytest call, as shell text.
#                     The helper adds the command after it. Default:
#                     unshare -rn sh -c 'ip link set lo up && exec unshare
#                     --user --map-user=<uid> --map-group=<gid> "$@"' sh
#                     The helper puts the marker step between the wrapper and
#                     the command.
#   PROBE_SYNC_CMD    CIV-31g: the sync on the host, before the first pytest
#                     call. Default: uv sync when PROBE_PYTEST_CMD is not set,
#                     else ":" (no sync).
#
# Stdout: the output of pytest. Stderr: the absent ids and the notes.
# Fence: tests/unit/test_probe_present_tests.py.
set -uo pipefail

PYTEST_CMD="${PROBE_PYTEST_CMD:-uv run --no-sync python -m pytest}"
# CIV-31g: a private loopback and Python 3.12, as on a GitHub runner.
# shellcheck disable=SC2016  # "$@" expands in the inner sh, not here.
# The nested unshare maps the real uid and gid back, so no test runs as root.
probe_uid="$(id -u)"
probe_gid="$(id -g)"
NETNS_CMD="${PROBE_NETNS_CMD:-unshare -rn sh -c 'ip link set lo up && exec unshare --user --map-user=${probe_uid} --map-group=${probe_gid} \"\$@\"' sh}"
if [ -z "${PROBE_PYTEST_CMD:-}" ]; then
  SYNC_CMD="${PROBE_SYNC_CMD:-uv sync}"
else
  SYNC_CMD="${PROBE_SYNC_CMD:-:}"
fi
export UV_PYTHON=3.12

# CIV-31f: the two absent notes are a contract with
# scripts/home_server/auto_revert.py (PROBE_ABSENT_NOTE and PROBE_ALL_ABSENT
# there). note() puts "probe_present_tests: " before each one. After
# ABSENT_NOTE, each absent id is on its own line, after two spaces. Change
# them only with the reader. Fence: test_civ31f_the_absent_notes_are_one_contract
# in tests/unit/test_auto_revert.py.
ABSENT_NOTE="these ids are absent from this tree, so they do not run:"
ALL_ABSENT_NOTE="ALL_ABSENT: every test id is absent from this tree. A test that is not in the tree cannot fail, so the probe passes."

note() { echo "probe_present_tests: $*" >&2; }

# CIV-31g: the marker step. It runs inside the wrapper, and it writes the
# marker ($1) right before it starts the command.
# shellcheck disable=SC2016  # "$@" and "$1" expand in the inner sh.
MARK_SH=': > "$1" && shift && exec "$@"'
mark_dir="$(mktemp -d "${TMPDIR:-/tmp}/probe-mark.XXXXXX")" || {
  echo "probe_present_tests: CANNOT_JUDGE: no temp dir for the marker." >&2
  exit 3
}
trap 'rm -rf "$mark_dir"' EXIT

# in_ns <marker> <command text> <args>: the command with the given arguments,
# in the private network, after the marker step.
in_ns() {
  local mark="$1" cmd="$2"
  shift 2
  rm -f "$mark"
  eval "$NETNS_CMD sh -c \"\$MARK_SH\" probe-mark \"\$mark\" $cmd"' "$@"'
}

# check_mark <marker> <exit code>: exit 3 when the wrapper did not reach the
# command. Its exit code is not the exit code of pytest.
check_mark() {
  if [ ! -e "$1" ]; then
    note "CANNOT_JUDGE: the private network failed before pytest started (exit ${2}). The probe cannot judge this commit."
    exit 3
  fi
}

# CIV-31g: prepare once, before the first pytest call. Fail closed: exit 3,
# and no test runs on the shared network of the host.
prepared=0
prepare() {
  [ "$prepared" -eq 0 ] || return 0
  prepared=1
  local rc=0
  eval "$SYNC_CMD" >&2 || rc=$?
  if [ "$rc" -ne 0 ]; then
    note "CANNOT_JUDGE: the sync on the host exited ${rc}. No test runs."
    exit 3
  fi
  in_ns "$mark_dir/check" true >&2 || rc=$?
  if [ "$rc" -ne 0 ] || [ ! -e "$mark_dir/check" ]; then
    note "CANNOT_JUDGE: the private network did not start (exit ${rc}). No test runs on the shared network."
    exit 3
  fi
}

if [ "$#" -eq 0 ]; then
  note "no test id is given."
  exit 2
fi

# CIV-31f (F4): an id with a trailing CR names no file in the tree.
ids=()
for id in "$@"; do
  while [[ "$id" == *$'\r' ]]; do id="${id%$'\r'}"; done
  ids+=("$id")
done
set -- "${ids[@]}"

absent=()
present=()
files=()
for id in "$@"; do
  file="${id%%::*}"
  if [ -z "$file" ] || [ ! -e "$file" ]; then
    absent+=("$id")
    continue
  fi
  present+=("$id")
  if [[ "$id" == *::* ]]; then
    known=0
    for f in "${files[@]+"${files[@]}"}"; do
      [ "$f" = "$file" ] && known=1
    done
    [ "$known" -eq 0 ] && files+=("$file")
  fi
done

if [ "${#files[@]}" -gt 0 ]; then
  prepare
  rc=0
  out="$(in_ns "$mark_dir/collect" "$PYTEST_CMD" --collect-only -q -p no:cacheprovider -- "${files[@]}")" || rc=$?
  check_mark "$mark_dir/collect" "$rc"
  out="${out//$'\r'/}"
  # The node id lines: the text before "::" is one of the collected files.
  # listed[<file>] marks a file that gave at least one node id line.
  nodes=""
  declare -A listed=()
  while IFS= read -r line; do
    for f in "${files[@]}"; do
      if [[ "$line" == "$f::"* ]]; then
        nodes+="$line"$'\n'
        listed["$f"]=1
        break
      fi
    done
  done <<<"$out"
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 5 ]; then
    keep=()
    for id in "${present[@]}"; do
      file="${id%%::*}"
      if [[ "$id" == *::* ]] && [ -n "${listed[$file]:-}" ] && ! grep -Fxq -e "$id" <<<"$nodes"; then
        absent+=("$id")
      else
        keep+=("$id")
      fi
    done
    present=("${keep[@]+"${keep[@]}"}")
    bare=0
    for f in "${files[@]}"; do
      if [ -z "${listed[$f]:-}" ]; then
        note "the collection (exit ${rc}) gives no node id of ${f}, so its ids are not left out. pytest runs them, and its exit code stands."
        bare=1
      fi
    done
    [ "$bare" -eq 0 ] || printf '%s\n' "$out" | tail -n 20 >&2
  else
    note "the collection exited ${rc}. No id is left out."
    printf '%s\n' "$out" | tail -n 20 >&2
  fi
fi

if [ "${#absent[@]}" -gt 0 ]; then
  note "$ABSENT_NOTE"
  printf '  %s\n' "${absent[@]}" >&2
fi
if [ "${#present[@]}" -eq 0 ]; then
  note "$ALL_ABSENT_NOTE"
  exit 0
fi

prepare
rc=0
in_ns "$mark_dir/run" "$PYTEST_CMD" -x -q -p no:cacheprovider -- "${present[@]}" || rc=$?
check_mark "$mark_dir/run" "$rc"
exit "$rc"
