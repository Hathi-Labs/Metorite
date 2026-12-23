#!/usr/bin/env bash
# One round of the Studio build eval (task 6522). Read README.md first.
#
#   bash evals/studio_builds/run.sh --round r5 --budget-usd 20 [--stack DIR] [--only "a b"] [--minutes 25]
#   bash evals/studio_builds/run.sh --round r5 --captures-only [--stack DIR] [--only "a b"]
#
# --stack is the worktree whose dev stack runs (dev_up.sh --profile studio --model --files).
# The default is this checkout. The app URL comes from `dev_up.sh --env` of that worktree, so no
# port is written here. The spend log of its model router is <stack>/.dev_up/model-spend.jsonl.
#
# For each brief of briefs.json (or each slug of --only), it runs build.cjs, then saves the files,
# the screen check and the spend of that build. Then it takes the review captures of each built
# app, the preview rows and the mechanical check. Everything goes to results/<round>/.
# A build that has a `done` file is skipped, so a stopped round goes on where it stopped.
#
# THE BUDGET. Each build calls the model on the key of the stack. The round stops before a build
# when the spend of the round has reached --budget-usd, and a watcher presses Stop in the middle of
# a build when it reaches it. A round with no spend log does not start: it could not stop.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
ROUND="" BUDGET="" STACK="$REPO" ONLY="${ONLY:-}" MINUTES=25 CAPTURES_ONLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --round) ROUND="$2"; shift 2 ;;
    --budget-usd) BUDGET="$2"; shift 2 ;;
    --stack) STACK="$(cd "$2" && pwd)"; shift 2 ;;
    --only) ONLY="$2"; shift 2 ;;
    --minutes) MINUTES="$2"; shift 2 ;;
    --captures-only) CAPTURES_ONLY=1; shift ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) echo "run.sh: unknown option $1" >&2; exit 2 ;;
  esac
done
fail() { echo "run.sh: $*" >&2; exit 2; }
[[ "$ROUND" =~ ^r[0-9]+[a-z0-9-]*$ ]] || fail "--round takes a name such as r5"
if [ "$CAPTURES_ONLY" = 0 ]; then
  [[ "$BUDGET" =~ ^[0-9]+(\.[0-9]+)?$ ]] || fail "--budget-usd is required for a build round (the owner's budget line)"
fi

unset VIRTUAL_ENV
# spend.py, mech_check.py and the brief list use the standard library only, so they need no
# project environment. A fresh worktree has none.
py() { (cd "$REPO" && uv run --no-project --python 3.12 python "$@"); }
APP="$(cd "$STACK" && bash scripts/dev_up.sh --env 2>/dev/null | sed -n 's/^export DEV_UP_APP_URL=//p')"
[ -n "$APP" ] || fail "no dev stack in $STACK. Start it: bash scripts/dev_up.sh --profile studio --model --files"
curl -s -m 60 -o /dev/null "$APP/studio" || fail "the app at $APP does not answer"
export STUDIO_EVAL_APP="$APP"
SPEND_LOG="$STACK/.dev_up/model-spend.jsonl"
OUT="$HERE/results/$ROUND"
mkdir -p "$OUT"
STOP="$OUT/STOP"
NOW() { date -u +%Y-%m-%dT%H:%M:%SZ; }

if [ ! -f "$OUT/round.txt" ]; then
  {
    echo "round=$ROUND"
    echo "started=$(NOW)"
    echo "budget_usd=${BUDGET:-}"
    echo "served_sha=$(git -C "$STACK" rev-parse HEAD)"
    echo "app=$APP"
  } > "$OUT/round.txt"
fi
START="$(sed -n 's/^started=//p' "$OUT/round.txt")"

slugs() {
  py - "$HERE/briefs.json" "$ONLY" <<'EOF'
import json, sys
only = set(sys.argv[2].split())
for b in json.load(open(sys.argv[1], encoding="utf-8")):
    if not only or b["slug"] in only:
        print(b["slug"] + "\t" + b["brief"])
EOF
}

WATCH_PID=""
WATCH_END="$OUT/.watch-end"
# The watcher ends by itself when it sees WATCH_END: a kill of the subshell around `uv run` can
# leave the Python process alive on Windows.
stop_watch() { touch "$WATCH_END"; [ -n "$WATCH_PID" ] && kill "$WATCH_PID" 2>/dev/null || true; }
trap stop_watch EXIT

if [ "$CAPTURES_ONLY" = 0 ]; then
  [ -f "$SPEND_LOG" ] || fail "no spend log at $SPEND_LOG. Start the stack with --model on a main that writes it."
  rm -f "$STOP" "$WATCH_END"
  py "$HERE/spend.py" "$SPEND_LOG" --since "$START" --budget-usd "$BUDGET" > "$OUT/spend.txt" \
    || fail "the round has reached its budget: $(cat "$OUT/spend.txt")"
  py "$HERE/spend.py" "$SPEND_LOG" --since "$START" --budget-usd "$BUDGET" --watch "$STOP" --end-file "$WATCH_END" >> "$OUT/watch.log" 2>&1 &
  WATCH_PID=$!
  while IFS=$'\t' read -r slug brief; do
    [ -f "$OUT/$slug/done" ] && continue
    if [ -f "$STOP" ]; then echo "$(date -u +%H:%M) budget reached, no more builds"; break; fi
    mkdir -p "$OUT/$slug"
    t0="$(NOW)"
    echo "$(date -u +%H:%M) start $slug"
    # A build with no done file starts again from the brief: a new browser cannot reopen the chat
    # of a stopped build. Keep what the stopped build left, for the report.
    if [ -e "$OUT/$slug/log.txt" ]; then
      n=1; while [ -e "$OUT/$slug.stopped-$n" ]; do n=$((n + 1)); done
      mv "$OUT/$slug" "$OUT/$slug.stopped-$n"
      mkdir -p "$OUT/$slug"
      echo "  kept the stopped build as $slug.stopped-$n"
    fi
    timeout $(( MINUTES * 60 + 300 )) node "$HERE/build.cjs" "$brief" "$OUT/$slug" "$MINUTES" "$STOP" > "$OUT/$slug.out" 2>&1 || true
    pkg="$(sed -n 's/^.* pkg=\([0-9a-f-]\{36\}\)$/\1/p' "$OUT/$slug/log.txt" 2>/dev/null | tail -1)"
    [ -z "$pkg" ] && [ -s "$OUT/$slug/pkg" ] && pkg="$(tr -d '[:space:]' < "$OUT/$slug/pkg")"
    if [ -n "$pkg" ]; then
      echo "$pkg" > "$OUT/$slug/pkg"
      curl -s -m 60 "$APP/api/studio/packages/$pkg/files" > "$OUT/$slug/files.json" || true
      curl -s -m 60 "$APP/api/studio/packages/$pkg/files/check" > "$OUT/$slug/check.json" || true
    fi
    py "$HERE/spend.py" "$SPEND_LOG" --since "$t0" --until "$(NOW)" --json > "$OUT/$slug/spend.json" || true
    touch "$OUT/$slug/done"
    echo "$(date -u +%H:%M) end $slug pkg=${pkg:-none} $(tail -2 "$OUT/$slug/log.txt" 2>/dev/null | head -1)"
  done < <(slugs)
fi

# The review captures. Opening the IDE runs its screen check in the browser, and the web app may
# ask the model for chat suggestions, so the watcher stays on.
while IFS=$'\t' read -r slug _; do
  [ -f "$OUT/$slug/pkg" ] || continue
  [ -f "$OUT/$slug/captured" ] && continue
  timeout 900 node "$HERE/capture.cjs" "$OUT/$slug" "$ROUND" || true
  timeout 600 node "$HERE/samples.cjs" "$OUT/$slug" "$ROUND" > /dev/null || true
  timeout 900 node "$HERE/walk.cjs" "$OUT/$slug" "$ROUND" "@auto" 1600x1300 ide || true
  # The phone walk uses the IDE Draft view too: the app page of a published app reads the live
  # store, which is empty until a member adds rows.
  timeout 900 node "$HERE/walk.cjs" "$OUT/$slug" "$ROUND-phone" "@auto" 390x844 ide || true
  touch "$OUT/$slug/captured"
done < <(slugs)

py "$HERE/mech_check.py" "$OUT" > "$OUT/mech_check.txt" || true
if [ -f "$SPEND_LOG" ]; then
  py "$HERE/spend.py" "$SPEND_LOG" --since "$START" > "$OUT/spend.txt" || true
fi
echo "$(date -u +%H:%M) round $ROUND: $(cat "$OUT/spend.txt" 2>/dev/null || echo 'no spend log')"
echo "results: $OUT"
