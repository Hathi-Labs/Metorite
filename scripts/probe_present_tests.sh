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
#   - Two limits. An id whose file is not in the tree passes with no pytest
#     run, also when the conftest does not load. An id that the -m filter of
#     the repo deselects is absent, when its file gives other node ids. The
#     collection applies that filter, so the id is not in the list.
#
# CIV-31h: the helper reads the run result, not only the exit code.
#   - The run loads a small pytest plugin (-p _probe_present_outcome_<x>).
#     The helper writes the plugin file in its temp dir, and puts that dir on
#     PYTHONPATH. <x> is the random suffix of the temp dir, so a file of the
#     probed tree cannot hide the plugin (the cwd comes before PYTHONPATH).
#     The temp dir belongs to the real user, so the plugin loads in the
#     private network as the real uid.
#   - The plugin records three things by the exact node id of pytest:
#       - each node id that the collection found. pytest_itemcollected reads
#         it before any modifyitems hook can drop it.
#       - each node id that a deselection named (-m, -k).
#       - the outcome of each phase (setup, call, teardown).
#     It writes them as JSON in the temp dir.
#   - A node id is due when the collection found it and no deselection named
#     it. A test that a conftest drops with no deselection stays due, and it
#     has no report.
#   - With --reruns, a new setup report starts the record of that node id
#     again, so the last run wins.
#   - When pytest exits 0, the helper reads that JSON. A present id passes
#     only when all three of these are true:
#       a. At least one node id that is due to run is the id, or starts with
#          the id and "::", or starts with the id and "/".
#       b. Each such node id has the call outcome "passed". An xpass is a
#          pass, because the body of the test ran and held.
#       c. No phase of such a node id failed, made an error, or skipped.
#     A skip, an xfail, a node id with no report, or no node id is no pass.
#   - The match uses the exact node id strings of pytest. A test that a class
#     takes from a base class in another file has the node id of the class
#     (test_sub.py::TestSub::test_inh), so the id of its file owns it.
#   - The helper writes NOT_PASSED_NOTE for such ids. auto_revert.py reads it
#     as it reads the absent notes: the answer is "absent", never "pass".
#   - Fail closed. When the JSON is not there or does not parse, the helper
#     exits 3. A green run with no result is not a pass.
#   - The loaded mark. In pytest_configure, the plugin writes the file
#     $PROBE_OUTCOME_FILE.loaded. When that file is not there after the run,
#     the plugin did not load, and the helper exits 3 for each exit of
#     pytest. A -p module that pytest cannot import makes pytest exit 1, and
#     that 1 is not a fail of a test. Examples: python -E, a wrapper that
#     clears the env, or a temp dir path with ":" in it.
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
#      pytest exited 0 for the ids that are present. CIV-31h: a present id
#      that did not pass is in NOT_PASSED_NOTE.
#   1  pytest failed a present id
#   2  no test id is given
#   3  CIV-31g: the private network, the sync or a wrapper call failed
#      before pytest started. CIV-31h: or pytest exited 0, and the JSON of
#      the plugin is not there or does not parse.
#   *  any other code of pytest: the caller cannot judge the commit
#
# Exit 0 does not always mean that a test ran. CIV-31f: auto_revert.py reads
# the notes below on stderr, and it calls such a probe "absent", not "pass".
# So the parent of a culprit that added the test is no proof of the revert,
# and a test that main moved or deleted is no sign of a fix. CIV-31h: the
# same holds for a test that skips. scripts/bisect_main.sh reads exit 0 as
# good, with or without a note.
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
#   PROBE_PYTHON      CIV-31h: the Python on the host that reads the JSON
#                     of the plugin. Default: python3.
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
# CIV-31h: the third note, in the same form as ABSENT_NOTE. auto_revert.py
# (PROBE_NOT_PASSED_NOTE there) reads it as absent. Same fence.
NOT_PASSED_NOTE="NOT_PASSED: these ids ran with no pass (a skip, an xfail, or no run), so they are no proof:"
PARSE_PY="${PROBE_PYTHON:-python3}"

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

# CIV-31h: the plugin of the run. It records the node ids that are due to
# run, and the outcome of each phase of each node id. It writes JSON to
# $PROBE_OUTCOME_FILE at the end of the session.
# The random suffix of the temp dir: a module of the probed tree cannot have
# the same name.
PLUGIN_NAME="_probe_present_outcome_${mark_dir##*.}"
# shellcheck disable=SC2016  # the Python text is literal.
PLUGIN_PY='"""CIV-31h: written by probe_present_tests.sh. It records each outcome."""
import json
import os

_collected = []
_seen = set()
_deselected = []
_items = None
_reports = {}


def pytest_configure(config):
    # The loaded mark: the helper reads an exit of pytest only when it is here.
    path = os.environ.get("PROBE_OUTCOME_FILE")
    if path:
        with open(path + ".loaded", "w", encoding="utf-8") as out:
            out.write("loaded\n")


def pytest_itemcollected(item):
    # Each node id that the collection found, before any hook can change the
    # list of items. A hookwrapper of a conftest cannot drop an item first.
    if item.nodeid not in _seen:
        _seen.add(item.nodeid)
        _collected.append(item.nodeid)


def pytest_deselected(items):
    # A deselection that says so (-m, -k): the batch does not run these.
    _deselected.extend(item.nodeid for item in items)


def pytest_collection_finish(session):
    global _items
    _items = [item.nodeid for item in session.items]


def pytest_runtest_logreport(report):
    if report.when == "setup":
        # A new run of the node id (--reruns): the last run wins.
        _reports[report.nodeid] = {}
    if hasattr(report, "wasxfail"):
        outcome = "xfailed" if report.skipped else report.outcome
    else:
        outcome = report.outcome
    _reports.setdefault(report.nodeid, {})[report.when] = outcome


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("PROBE_OUTCOME_FILE")
    if not path:
        return
    data = {
        "plugin": "probe_present_outcome/1",
        "collected": _collected,
        "deselected": _deselected,
        "items": _items,
        "reports": _reports,
    }
    with open(path + ".tmp", "w", encoding="utf-8") as out:
        json.dump(data, out)
    os.replace(path + ".tmp", path)
'

# CIV-31h: not_passed <json file> <id>...: print each id that did not pass,
# one on each line. Exit 3 when the file is not there or does not parse.
# shellcheck disable=SC2016  # the Python text is literal.
NOT_PASSED_PY='
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as src:
        data = json.load(src)
    if data.get("plugin") != "probe_present_outcome/1":
        raise ValueError("not the JSON of the probe plugin")
    items = data["items"]
    collected = data["collected"]
    deselected = set(data["deselected"])
    reports = data["reports"]
    if not isinstance(items, list) or not isinstance(collected, list):
        raise ValueError("the plugin saw no collection")
except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
    print(f"probe_present_tests: the run result does not parse: {exc}", file=sys.stderr)
    sys.exit(3)
# Due to run: each collected node id that no deselection named, and each item
# of the session. A node id that a conftest drops with no deselection stays
# due, and it has no report.
due = [n for n in collected if n not in deselected]
seen = set(due)
due += [n for n in items if n not in seen]


def passed(node_id):
    phases = reports.get(node_id) or {}
    return phases.get("call") == "passed" and all(v == "passed" for v in phases.values())


for test_id in sys.argv[2:]:
    folder = test_id.rstrip("/")
    mine = [
        n
        for n in due
        if n == test_id or n.startswith(test_id + "::") or n.startswith(folder + "/")
    ]
    if not mine or not all(passed(n) for n in mine):
        print(test_id)
'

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
# CIV-31h: the plugin and its JSON live in the temp dir of the helper.
outcome="$mark_dir/outcome.json"
printf '%s' "$PLUGIN_PY" >"$mark_dir/${PLUGIN_NAME}.py" || {
  note "CANNOT_JUDGE: the helper cannot write its pytest plugin."
  exit 3
}
export PROBE_OUTCOME_FILE="$outcome"
export PYTHONPATH="${mark_dir}${PYTHONPATH:+:${PYTHONPATH}}"
in_ns "$mark_dir/run" "$PYTEST_CMD" -p "$PLUGIN_NAME" -x -q -p no:cacheprovider -- "${present[@]}" || rc=$?
check_mark "$mark_dir/run" "$rc"
# CIV-31h: with no loaded mark, the plugin did not load. Then an exit of 1 is
# an import error of the plugin, not a fail of a test.
if [ ! -e "${outcome}.loaded" ]; then
  note "CANNOT_JUDGE: the pytest plugin of the helper did not load (pytest exit ${rc}). The probe cannot judge this commit."
  exit 3
fi
[ "$rc" -eq 0 ] || exit "$rc"

# CIV-31h: exit 0 is not a pass of each id. Read the result of each one.
prc=0
not_passed="$("$PARSE_PY" -I -c "$NOT_PASSED_PY" "$outcome" "${present[@]}")" || prc=$?
if [ "$prc" -ne 0 ]; then
  note "CANNOT_JUDGE: pytest exited 0, and the helper cannot read the run result (exit ${prc}). The probe cannot judge this commit."
  exit 3
fi
if [ -n "$not_passed" ]; then
  mapfile -t unproven <<<"${not_passed//$'\r'/}"
  note "$NOT_PASSED_NOTE"
  printf '  %s\n' "${unproven[@]}" >&2
fi
exit 0
