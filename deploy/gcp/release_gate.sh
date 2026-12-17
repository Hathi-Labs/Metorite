#!/usr/bin/env bash
# Aroh release gate (AROH-GEMINI 16, task 6402). Run it on aroh-dev-1 before
# an aroh.si release. It runs the Aroh eval on the candidate commit, compares
# the result with the last passed baseline, and prints PASS or FAIL.
#
#   bash deploy/gcp/release_gate.sh <sha | origin/<branch>> [--rounds "1 2 3"] [--sets "crm mixed"]
#                                   [--baseline <run-dir>] [--no-promote]
#   bash deploy/gcp/release_gate.sh --compare-only <run-dir> [--baseline <run-dir>] [--no-promote]
#   bash deploy/gcp/release_gate.sh --set-baseline <run-dir>
#   bash deploy/gcp/release_gate.sh --show-baseline
#
# Exit 0 = PASS, 1 = FAIL, 2 = a usage or setup fault, 3 = the eval run failed.
#
# It reuses the eval harness of task 6393 (lane aroh-eval-loop) and does not
# copy it: $AROH_EVAL_HOME/prep_wt.sh makes an eval worktree of the candidate,
# and $AROH_EVAL_HOME/drive.sh runs the Aroh map (router/aroh.yaml) on it. The
# CHAT_* flags with a literal value in deploy/gcp/env/app.env.template of the
# candidate go to the run, so the eval sees the Aroh settings of that commit.
# The compare is release_gate.py (metrics of analyze6388.py).
#
# Safety: it only runs the eval on this box, on the fakes of the harness. It
# does not release, does not deploy, and does not reach aroh-prod-1 or aroh.si.
# The spend guard of drive.sh (CAP) holds. On PASS the run becomes the new
# baseline, unless --no-promote. On FAIL the baseline stays.
#
# Fence: tests/unit/test_aroh_release_gate.py.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
EVAL_HOME="${AROH_EVAL_HOME:-$HOME/eval-6388}"
GATE_HOME="${AROH_GATE_HOME:-$EVAL_HOME/gate}"
PY="${PYTHON:-python3}"

die() { echo "release_gate: $*" >&2; exit 2; }
ist() { TZ=Asia/Kolkata date '+%d %b %H:%M IST'; }

REF=""; ROUNDS="1 2 3"; SETS=""; BASE=""; PROMOTE=1; ONLY_DIR=""; MODE=run
while [ $# -gt 0 ]; do
  case "$1" in
    --rounds) ROUNDS="${2:?}"; shift 2 ;;
    --sets) SETS="${2:?}"; shift 2 ;;
    --baseline) BASE="${2:?}"; shift 2 ;;
    --no-promote) PROMOTE=0; shift ;;
    --compare-only) MODE="compare"; ONLY_DIR="${2:?}"; shift 2 ;;
    --set-baseline) MODE="set"; ONLY_DIR="${2:?}"; shift 2 ;;
    --show-baseline) MODE="show"; shift ;;
    -h|--help) sed -n '2,26p' "$0"; exit 0 ;;
    -*) die "unknown option $1" ;;
    *) [ -z "$REF" ] || die "one ref only"; REF="$1"; shift ;;
  esac
done

mkdir -p "$GATE_HOME" || die "cannot make $GATE_HOME"
POINTER="$GATE_HOME/BASELINE"
HISTORY="$GATE_HOME/history.log"

set_baseline() { # $1 = run dir
  local d; d="$(cd "$1" 2>/dev/null && pwd)" || die "no such run folder: $1"
  ls "$d"/chunk_aroh_*_r*.json >/dev/null 2>&1 || die "$d holds no chunk_aroh_* file"
  local s
  for s in email crm projects mixed fanout studio; do
    [ -f "$d/chunk_aroh_${s}_r1.json" ] || echo "release_gate: warning: $d has no chunk_aroh_${s}_r1.json; a gate on that set fails as incomplete" >&2
  done
  printf '%s\n' "$d" > "$POINTER.tmp" && mv "$POINTER.tmp" "$POINTER"
  echo "$(ist) baseline -> $d" >> "$HISTORY"
  echo "baseline: $d"
}

case "$MODE" in
  show) [ -s "$POINTER" ] && cat "$POINTER" || echo "no baseline yet: run --set-baseline <run-dir>"; exit 0 ;;
  set) set_baseline "$ONLY_DIR"; exit 0 ;;
esac

[ -n "$BASE" ] || { [ -s "$POINTER" ] && BASE="$(head -1 "$POINTER")"; }
[ -n "$BASE" ] || die "no baseline: pass --baseline <run-dir> or run --set-baseline <run-dir> once"
[ -d "$BASE" ] || die "the baseline folder is gone: $BASE"

flags_of() { # the CHAT_* lines a run used: flags.env of a gate run, AROH_FLAGS of a nightly
  local f
  for f in "$1/flags.env" "$1/AROH_FLAGS"; do
    [ -f "$f" ] && { grep -oE 'CHAT_[A-Z0-9_]+=[^[:space:]]*' "$f" | sort; return 0; }
  done
  echo "unknown"
}

compare() { # $1 = candidate run dir
  local rc bf cf
  bf="$(flags_of "$BASE")"; cf="$(flags_of "$1")"
  if [ "$bf" != "$cf" ]; then
    echo "release_gate: warning: the baseline and the candidate ran with other CHAT_* flags."
    echo "  The step and spend limits change runaways and calls, so read those numbers with care."
    echo "  baseline:  $(echo "$bf" | tr '\n' ' ')"
    echo "  candidate: $(echo "$cf" | tr '\n' ' ')"
  fi
  "$PY" -B -I "$HERE/release_gate.py" --baseline "$BASE" --candidate "$1" --json "$1/gate.json"
  rc=$?
  case $rc in
    0) echo "$(ist) PASS $1 against $BASE" >> "$HISTORY"
       if [ "$PROMOTE" = 1 ]; then set_baseline "$1"; else echo "baseline kept (--no-promote): $BASE"; fi ;;
    1) echo "$(ist) FAIL $1 against $BASE" >> "$HISTORY"; echo "baseline kept: $BASE" ;;
  esac
  return $rc
}

if [ "$MODE" = compare ]; then
  [ -d "$ONLY_DIR" ] || die "no such run folder: $ONLY_DIR"
  compare "$ONLY_DIR"; exit $?
fi

# ---- run mode ----
[ -n "$REF" ] || die "name the candidate: a commit sha or origin/<branch>"
[ -x "$EVAL_HOME/prep_wt.sh" ] || [ -f "$EVAL_HOME/prep_wt.sh" ] || die "no eval harness at $EVAL_HOME (task 6393): run this on aroh-dev-1"
[ -f "$EVAL_HOME/drive.sh" ] || die "no $EVAL_HOME/drive.sh"
[ -f "$EVAL_HOME/router/aroh.yaml" ] || die "no $EVAL_HOME/router/aroh.yaml"

exec 9>"$GATE_HOME/gate.lock"
flock -n 9 || die "another release gate runs now ($GATE_HOME/gate.lock)"

case "$REF" in origin/*) git -C "$REPO" fetch -q origin "${REF#origin/}" ;; *) git -C "$REPO" fetch -q origin ;; esac
SHA="$(git -C "$REPO" rev-parse --verify -q "$REF^{commit}")" || die "unknown commit: $REF"
SHORT="${SHA:0:10}"
STAMP="$(TZ=Asia/Kolkata date +%Y%m%d-%H%M)"
RUN="$EVAL_HOME/gate-$SHORT-$STAMP"
SLUG="gate-$SHORT-$STAMP"
mkdir -p "$RUN"
echo "$SHA" > "$RUN/CANDIDATE_SHA"
echo "=== $(ist) gate candidate $SHA, rounds \"$ROUNDS\", sets \"${SETS:-all}\", baseline $BASE"

# The eval worktree and its branch ($SLUG) exist only for this run. The trap
# goes first, so a prep that fails half way leaves no worktree either. The
# branch points at the candidate commit and holds no commit of its own.
cleanup() {
  (cd "$REPO" && bash scripts/worktree.sh remove --force "$SLUG" >>"$RUN/prep.log" 2>&1)
  git -C "$REPO" show-ref -q --verify "refs/heads/$SLUG" && git -C "$REPO" branch -q -D "$SLUG" >>"$RUN/prep.log" 2>&1
  return 0
}
trap cleanup EXIT
WT="$(bash "$EVAL_HOME/prep_wt.sh" "$SLUG" "$SHA" 2>>"$RUN/prep.log" | tail -1)"
[ -d "$WT" ] || { echo "release_gate: the eval worktree failed, see $RUN/prep.log" >&2; exit 3; }

# The Aroh settings of the candidate: CHAT_* lines with a literal value.
FLAGS=()
[ -n "$SETS" ] && FLAGS+=("ONLY_SETS=$SETS")
while IFS= read -r line; do FLAGS+=("$line"); done < <(
  grep -E '^CHAT_[A-Z0-9_]+=' "$WT/deploy/gcp/env/app.env.template" 2>/dev/null | grep -v '{{' || true)
printf '%s\n' "${FLAGS[@]}" > "$RUN/flags.env"
echo "run settings: $(grep -c '^CHAT_' "$RUN/flags.env") CHAT_* flags from the candidate's Aroh template (see $RUN/flags.env)"

( cd "$EVAL_HOME" && env "${FLAGS[@]}" LITELLM_LOCAL_MODEL_COST_MAP=False \
    CAP="${CAP:-500}" PORT_BASE="${PORT_BASE:-18161}" \
    bash drive.sh "$RUN" "$WT" "$ROUNDS" "aroh=$EVAL_HOME/router/aroh.yaml" ) > "$RUN/drive.log" 2>&1
DRC=$?
tail -3 "$RUN/drive.log"
if [ $DRC -ne 0 ] || [ ! -f "$RUN/DONE" ]; then
  echo "release_gate: the eval run did not finish (exit $DRC), see $RUN/drive.log" >&2
  echo "$(ist) ERROR $RUN: the eval did not finish" >> "$HISTORY"
  exit 3
fi
if ls "$RUN"/crashed_* >/dev/null 2>&1; then
  echo "release_gate: a chunk crashed (see $RUN/crashed_*); the compare counts its turns as missing" >&2
fi

compare "$RUN"
