#!/usr/bin/env bash
# box_health.sh — append one health line for the box to ~/lanes/box-health.tsv
# (BOX-RES, task 4235), and send the machine record (IDLE-6b, task 4496). The
# timer metorite-box-health.timer runs it each minute.
# SW-110 (machine health) and AMR-10 (task 4228) read the file.
#
# Line (TAB separated):
#   utc  cpu_some60  mem_some60  mem_full60  io_some60  io_full60  memavail_mb
#   swap_used_mb  load1  slots_busy  slots  queue  lanes_live  lanes_working  quota
#
# - The pressure fields are the avg60 values of /proc/pressure (percent).
# - slots_busy and queue come from heavy.sh: a held flock is a busy slot, and
#   each wait.* file is one job in the queue.
# - lanes_live counts `claude agents --json` entries. lanes_working counts
#   the ones whose state is working.
# - quota is "ok", or "limited:<n>" when the last keeper pass skipped <n>
#   lanes for a usage limit.
#
# IDLE-6b (task 4496) adds ONE write: the machine record. After the line, it
# counts the lines of the newest run of scripts/idle_work.py
# (~/lanes/idle-work.tsv) for each state, as `would` or `did` (column 4). The
# states S1 to S7 and UNKNOWN are the keys of BOX_IDLE_KEYS
# (acb_auth/agent_oauth.py). RESCUE, LBB-3 and REAPER have no key. It sends
# the counts, the free memory, the load, the lanes and the quota state with
# the MCP tool report_box_health, through the /mcp edge. That is the one
# channel of the record (SW-77a). Counts only: no item leaves the box.
#
# The token of that call is a box token with the scope box:runner alone. It
# lives in its own file, ~/.config/metorite/box-runner.env (mode 0600, the
# line METORITE_BOX_TOKEN=<token>). No environment variable moves that path.
# The header helper of box_connect.sh (~/.local/bin/metorite-box-headers,
# scripts/metorite_box_headers.sh) reads it, with the same checks as box.env.
# With no such file, it writes one log line that names the path and sends
# nothing. With machine-health.env AND a fresh sent-stamp, it sends nothing
# (MCAP-5b, task 5123): machine_health_report.py sends the one report.
# A failed send writes one log line, and the TSV line still stands.
#
# FLEET-8 (task 5089, agent_coordination.md §3.14 F2 to F4): when `hub`
# (claude-hub) is on the PATH, record_body runs `hub status --json` with a
# timeout of 20 seconds and sends `accounts`. Each item holds the 12-hex hub
# id, the provider, the plan, the live mark, two use percents, two reset
# times and one closed word for a usage error. No address, no token and no
# hub text leaves the box. With no hub, or a hub that fails, the record holds
# no `accounts`, and the server keeps what it has.
#
# It never names an account by its address. The token goes to builtins and to the stdin of
# curl (-H @-), never to argv, a log, the TSV or a file. Fence:
# tests/unit/test_heavy_sh.py (the box_health tests) and
# tests/unit/test_box_health_send.py (the record).
{ set +x; } 2>/dev/null
set -u

OUT="${BOX_HEALTH_OUT:-$HOME/lanes/box-health.tsv}"
PRESSURE="${BOX_HEALTH_PRESSURE:-/proc/pressure}"
MEMINFO="${HEAVY_MEMINFO:-/proc/meminfo}"
DIR="${HEAVY_DIR:-/tmp/metorite-heavy}"
SLOTS="${HEAVY_SLOTS:-3}"
KEEPER_LOG="${BOX_HEALTH_KEEPER_LOG:-$HOME/lanes/keeper.log}"
CLAUDE="${BOX_HEALTH_CLAUDE:-claude}"
IDLE_REPORT="${BOX_HEALTH_IDLE_REPORT:-$HOME/lanes/idle-work.tsv}"
HELPER="${BOX_HEALTH_HELPER:-$HOME/.local/bin/metorite-box-headers}"
CURL="${BOX_HEALTH_CURL:-curl}"
MCP_URL="${METORITE_MCP_URL:-https://mcp.metorite.com/mcp}"
# The runner token file. On purpose, no environment variable moves it.
RUNNER_ENV="$HOME/.config/metorite/box-runner.env"
# MCAP-5b: the token file of machine_health_report.py. If it exists, that
# script sends the one report, and this script sends nothing.
MACHINE_ENV="$HOME/.config/metorite/machine-health.env"
# The sent-stamp that machine_health_report.py writes after an accepted send.
MACHINE_STAMP="${XDG_STATE_HOME:-$HOME/.local/state}/metorite/machine-health.sent"
# A copy of agent_oauth.BOX_IDLE_KEYS. test_box_health_send.py holds the two equal.
BOX_IDLE_KEYS="S1 S2 S3 S4 S5 S6 S7 UNKNOWN"

avg60() { # <file> <some|full>
  awk -v k="$2" '$1 == k { for (i = 2; i <= NF; i++) if ($i ~ /^avg60=/) { sub("avg60=", "", $i); print $i } }' \
    "$PRESSURE/$1" 2>/dev/null | head -1
}
mem() { awk -v k="$1:" '$1 == k { printf "%d", $2 / 1024 }' "$MEMINFO" 2>/dev/null; }

busy=0
for i in $(seq 1 "$SLOTS"); do
  f="$DIR/slot.$i"
  [ -e "$f" ] || continue
  # A read-only descriptor: flock(1) on a path opens with O_CREAT, which a
  # sticky directory refuses for another user's file (fs.protected_regular).
  exec {fd}<"$f" 2>/dev/null || continue
  if ! flock -n "$fd"; then busy=$((busy + 1)); else flock -u "$fd"; fi
  exec {fd}<&-
done
queue=$(find "$DIR" -maxdepth 1 -name 'wait.*' 2>/dev/null | wc -l)

lanes=$(timeout 30 "$CLAUDE" agents --json 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("-\t-"); raise SystemExit
work = sum(1 for a in d if a.get("state") == "working")
print("%d\t%d" % (len(d), work))' 2>/dev/null)
[ -n "$lanes" ] || lanes=$'-\t-'

# The last keeper pass: the lines that share the newest minute stamp.
quota=ok
if [ -r "$KEEPER_LOG" ]; then
  last=$(tail -200 "$KEEPER_LOG" | awk '{ print $1 " " substr($2, 1, 5) }' | tail -1)
  n=$(tail -200 "$KEEPER_LOG" | grep -F "$last" | grep -c -E "usage limit|no API credits")
  [ "${n:-0}" -gt 0 ] && quota="limited:$n"
fi

swap_used=$(( $(mem SwapTotal || echo 0) - $(mem SwapFree || echo 0) ))
mkdir -p "$(dirname "$OUT")" 2>/dev/null
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  "$(avg60 cpu some)" "$(avg60 memory some)" "$(avg60 memory full)" \
  "$(avg60 io some)" "$(avg60 io full)" \
  "$(mem MemAvailable)" "$swap_used" "$(cut -d' ' -f1 /proc/loadavg 2>/dev/null)" \
  "$busy" "$SLOTS" "$queue" "$lanes" "$quota" >> "$OUT"

# ── The machine record (IDLE-6b, task 4496) ────────────────────────────────

log() { printf 'box_health: %s\n' "$1"; }

# The JSON body of report_box_health: the idle counts of the newest run and
# the values of this line. No argument holds a token.
record_body() { # <memavail_mb> <load1> <lanes_live> <quota>
  python3 - "$IDLE_REPORT" "$BOX_IDLE_KEYS" "$@" <<'PY'
import datetime as dt, json, math, os, re, shutil, subprocess, sys, time

# idle_work.py runs every 2 hours (engineering_practice.md 7b.11). An older
# run is stale: send no idle_counts, so a hand run of last month never reads live.
MAX_AGE_S = 9000

path, keys, mem, load, live, quota = sys.argv[1:7]
keys = keys.split()
args = {}
try:
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - (1 << 20)))
        lines = fh.read().decode("utf-8", "replace").splitlines()
    if size > (1 << 20):
        lines = lines[1:]  # the first line of the tail can be a part
    rows = [ln.split("\t") for ln in lines if ln.count("\t") >= 3]
except OSError:
    rows = []
if rows:
    # One run shares one stamp, and each run writes its LBB-3 and REAPER lines.
    stamp = rows[-1][0]
    try:
        age = time.time() - dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt.UTC).timestamp()
    except ValueError:
        age = None
    if age is not None and -300 <= age <= MAX_AGE_S:
        counts = {k: {"did": 0, "would": 0} for k in keys}
        for row in rows:
            # A row with no target ("-") is a skip note, not an idle item.
            if (row[0] == stamp and row[2] in counts and row[3] in ("did", "would")
                    and len(row) > 4 and row[4] != "-"):
                counts[row[2]][row[3]] = min(counts[row[2]][row[3]] + 1, 1_000_000)
        args["idle_counts"] = counts
if mem.isdigit() and int(mem) <= 10_000_000:
    args["mem_free_mb"] = int(mem)
try:
    if 0 <= float(load) <= 1000:
        args["load_1m"] = float(load)
except ValueError:
    pass
if live.isdigit() and int(live) <= 1000:
    args["sessions"] = int(live)
args["quota_state"] = "limited" if quota.startswith("limited") else "ok"

# FLEET-8: the accounts of the box. The same rule as clean_accounts of
# scripts/machine_health_report.py (test_box_health_send.py holds them equal).
ACCOUNT_ID = re.compile(r"[0-9a-f]{12}")
ACCOUNT_PLAN = re.compile(r"[A-Za-z0-9 ._-]{1,40}")
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
                  r"(?:Z|[+-][0-9]{2}:[0-9]{2})")
WORDS = {"Not signed in": "signed_out", "Sign in again": "signed_out",
         "Token expired": "token_expired", "Token renews on the next request": "renewing",
         "Usage service unreachable": "unreachable", "Usage unavailable": "unavailable"}


def pct_of(window):
    pct = window.get("pct") if isinstance(window, dict) else None
    if isinstance(pct, bool) or not isinstance(pct, (int, float)):
        return None
    return pct if math.isfinite(pct) and 0 <= pct <= 100 else None


def reset_of(window):
    when = window.get("resetsAt") if isinstance(window, dict) else None
    if not isinstance(when, str) or not TIME.fullmatch(when):
        return None
    try:
        dt.datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    except (ValueError, OverflowError):
        return None
    return when


def word_of(text):
    if text is None:
        return None
    return WORDS.get(text, "unavailable") if isinstance(text, str) else "unavailable"


def accounts_of(status):
    items = status.get("accounts") if isinstance(status, dict) else None
    if not isinstance(items, list):
        return None
    out, seen = [], set()
    for item in items:
        if len(out) >= 8:
            break
        if not isinstance(item, dict):
            continue
        ident, provider, plan = item.get("id"), item.get("provider"), item.get("plan")
        if not isinstance(ident, str) or not ACCOUNT_ID.fullmatch(ident) or ident in seen:
            continue
        if not isinstance(provider, str) or provider not in ("claude", "codex", "gemini"):
            continue
        seen.add(ident)
        session, weekly = item.get("session"), item.get("weekly")
        out.append({
            "id": ident, "provider": provider,
            "plan": plan if isinstance(plan, str) and ACCOUNT_PLAN.fullmatch(plan) else None,
            "live": item.get("live") is True and not any(o["live"] for o in out),
            "session_pct": pct_of(session), "session_resets_at": reset_of(session),
            "weekly_pct": pct_of(weekly), "weekly_resets_at": reset_of(weekly),
            "usage_error": word_of(item.get("usageError")),
        })
    # Review: each listed account dropped out, so the hub format is unknown.
    # Send no field, so the stored list stays.
    if items and not out:
        return None
    return out


hub = shutil.which("hub")
# Review: the second send after a refusal leaves the accounts out.
if hub and os.environ.get("BOX_HEALTH_NO_ACCOUNTS") != "1":
    try:
        # The answer and the errors of the hub stay here: never a log line.
        done = subprocess.run([hub, "status", "--json"], capture_output=True, check=False,
                              stdin=subprocess.DEVNULL, timeout=20)
        if done.returncode == 0:
            accounts = accounts_of(json.loads(done.stdout[:1 << 20].decode("utf-8")))
            if accounts is not None:
                args["accounts"] = accounts
    except Exception:
        pass
print(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "report_box_health", "arguments": args}}))
PY
}

send_record() { # <memavail_mb> <load1> <lanes_live> <quota>
  umask 077
  # MCAP-5b (task 5123): ONE script sends for a box. The route sets every
  # column from the newest report, so a second sender nulls the fields of the
  # first. Skip only when machine_health_report.py proved a send lately: the
  # token file exists AND its sent-stamp is under 5 minutes old.
  if [ -e "$MACHINE_ENV" ] || [ -L "$MACHINE_ENV" ]; then
    local age
    age=$(python3 -c '
import os, sys, time
try:
    print(int(time.time() - os.stat(sys.argv[1]).st_mtime))
except OSError:
    print("none")' "$MACHINE_STAMP" 2>/dev/null)
    if [[ "$age" =~ ^-?[0-9]+$ ]] && [ "$age" -ge -300 ] && [ "$age" -le 300 ]; then
      log "machine_health_report.py sends for this box (stamp ${age}s). No send here."
      return 0
    fi
  fi
  if [ ! -e "$RUNNER_ENV" ] && [ ! -L "$RUNNER_ENV" ]; then
    log "no runner token file at $RUNNER_ENV. The machine record is not sent."
    return 0
  fi
  local hdr tok sent
  # tmp is not local: the EXIT trap reads it after the function returns.
  tmp="$(mktemp -d)" || { log "could not make a temp folder. The record is not sent."; return 0; }
  # send_record runs in a subshell, so its EXIT is the end of the send.
  trap 'rm -rf "$tmp"' EXIT
  # The helper checks the mode, the owner and the link count of the file, and
  # the shape of the token. A refusal prints a sentinel bearer, not a token.
  hdr="$("$HELPER" "$RUNNER_ENV" 2>"$tmp/helper.err")"
  tok="${hdr#*\"Bearer }"
  tok="${tok%%\"*}"
  unset -v hdr
  if [ -z "$tok" ] || [ "$tok" = "box-token-helper-refused" ] || [[ "$tok" == *[!A-Za-z0-9_-]* ]]; then
    unset -v tok
    log "the header helper refused the runner token file ($(head -c 300 "$tmp/helper.err" | tr -d '\r\n')). The record is not sent."
    return 0
  fi
  record_body "$@" > "$tmp/body.json" || { unset -v tok; log "could not build the record."; return 0; }
  post_record
  if [ "$sent" = refused ] && grep -q '"accounts"' "$tmp/body.json"; then
    # FLEET-8 review: an edge of an older release refuses the accounts key.
    # Send the record once more without it, as machine_health_report.py does.
    BOX_HEALTH_NO_ACCOUNTS=1 record_body "$@" > "$tmp/body.json" \
      || { unset -v tok; log "could not build the record."; return 0; }
    post_record
    [ "$sent" = ok ] && log "the edge refused the accounts. The record went without them."
  fi
  unset -v tok
  [ "$sent" = refused ] && log "the edge refused the record (a tool error). The record is not sent."
  return 0
}

# One POST of $tmp/body.json. Sets sent to ok, refused or failed.
post_record() {
  local code rc
  # printf is a builtin. curl reads the header from stdin, so argv holds no token.
  code="$(printf 'Authorization: Bearer %s\n' "$tok" | "$CURL" -sS -o "$tmp/answer.json" \
    -w '%{http_code}' --max-time 20 -H @- -H 'Content-Type: application/json' \
    -H 'Accept: application/json, text/event-stream' \
    --data-binary @"$tmp/body.json" "$MCP_URL" 2>/dev/null)"
  rc=$?
  sent=failed
  if [ "$rc" != 0 ]; then
    log "curl failed (exit $rc). The record is not sent."
  elif [ "$code" != 200 ]; then
    log "the edge answered HTTP $code. The record is not sent."
  elif python3 -c '
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
sys.exit(0 if isinstance(m, dict) and "error" not in m and not (m.get("result") or {}).get("isError") else 1)
' "$tmp/answer.json" 2>/dev/null; then
    sent=ok
  else
    sent=refused
  fi
}

( send_record "$(mem MemAvailable)" "$(cut -d' ' -f1 /proc/loadavg 2>/dev/null)" \
  "${lanes%%$'\t'*}" "$quota" ) || true
