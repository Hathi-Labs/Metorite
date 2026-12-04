#!/bin/bash
# FLEET-2 (task 5081): the forced command for the fleet key on this box.
#
# The key of metorite-78 can run this script and nothing else. sshd puts the
# command of the caller in SSH_ORIGINAL_COMMAND. This script reads it, allows
# five fixed verbs, and refuses every other string with exit 2.
#
# Install line in authorized_keys (copy this file to the path with mode 0700):
#   restrict,from="<home tailnet IP>",command="/home/vj/lanes/fleet-gate.sh" <key>
#
# The verbs, each with an exact token count:
#   hub status --json
#   hub switch <hash>        hash matches ^[0-9a-f]{8,64}$
#   hub verify
#   wake_box.sh <id>         id matches ^[0-9a-f]{8}$, the message comes on STDIN
#   lanes state
#
# Rules for the command string:
#   - The whole string matches ^[A-Za-z0-9 ._-]+$. This refuses newline, tab,
#     CR, every shell metacharacter, a slash and a tilde.
#   - One space separates two tokens. A leading space, a trailing space or two
#     spaces in a row is refused. The script never trims or joins.
#   - The script splits with read -r -a and never runs caller text as code.
#     It has no eval and no bash -c.
#
# The wake message (STDIN):
#   - At most 4000 bytes. An empty message is refused.
#   - Printable ASCII and newline only. Every other byte is refused: NUL, ESC,
#     tab, CR, DEL, C1 and every byte above 0x7F. So no UTF-8 text, no bidi
#     control and no zero-width character can reach a lane.
#   - Each newline becomes a space, so the lane sees one line.
#   - The first non-space character must not be "!", "/" or "#". In the
#     Claude Code input these start a shell command, a slash command or a
#     memory write. It must not be "-" either. tmux send-keys reads that as a
#     flag and drops the message with no error.
#   - "@" with a non-space character after it is refused anywhere. In the
#     Claude Code input that attaches a file. An email address is refused too.
#   - The message goes into a mktemp file of mode 0600 in $HOME/lanes.
#     wake_box.sh gets the id and that file. A trap deletes the file.
#     The script assumes that wake_box.sh reads the file before it returns.
#
# lanes state prints $HOME/lanes/limit-state.json unchanged when it is at most
# 64 KB and is a JSON object with "version" and "limits". Else it prints
# {"version":1,"limits":null,"error":"unreadable"}. It never reads
# keeper-state.json.
#
# The paths come from HOME only. sshd sets HOME from the passwd entry. The
# client cannot set it: the default AcceptEnv passes only LANG and LC_*,
# PermitUserEnvironment is off by default, and "restrict" stops
# environment= options in the key line. So the tests move HOME, and the script
# has no other override that a client could reach.
#   hub         $HOME/.local/bin/hub (FLEET-7 installs it. Absent gives exit 127.)
#   wake        $HOME/lanes/wake_box.sh, run with bash
#   state       $HOME/lanes/limit-state.json
#   log         $HOME/lanes/fleet-gate.log
#
# The log gets one line for each call, allowed or refused: UTC time, verdict,
# client IP, byte count of a wake message, and the command cut to 200 bytes
# with each byte outside 0x20-0x7E written as \xHH. So a newline cannot forge a
# second line. The log never holds the message text. When the script cannot
# write the log line, it refuses the call.
#
# Residual risk: free text that this key types into a lane is agent control of
# this box. A lane can run tools as this user. So this key is as strong as a
# shell on this box, and its private key must get that much care. The checks
# above stop a TUI prefix, not a plain instruction in the text.
#
# Fence: tests/unit/test_fleet_gate.py.

export LC_ALL=C
: "${HOME:?}"
# $HOME/.local/bin holds claude. wake_box.sh starts it in a tmux pane, so the
# pane needs it on PATH. The directory belongs to this user.
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
unset TMPDIR CDPATH ENV BASH_ENV
set -u
set -o pipefail
umask 077

HUB="$HOME/.local/bin/hub"
WAKE="$HOME/lanes/wake_box.sh"
STATE="$HOME/lanes/limit-state.json"
LOG="$HOME/lanes/fleet-gate.log"

readonly HASH_RE='^[0-9a-f]{8,64}$'
readonly ID_RE='^[0-9a-f]{8}$'
readonly CMD_RE='^[A-Za-z0-9 ._-]+$'
readonly MAX_MSG=4000
readonly MAX_STATE=65536
readonly UNREADABLE='{"version":1,"limits":null,"error":"unreadable"}'

CMD="${SSH_ORIGINAL_COMMAND-}"
MSG_BYTES=-
RAW=""
MSG=""

# shellcheck disable=SC2317  # The EXIT trap calls it.
cleanup() {
  if [[ -n "$RAW" ]]; then rm -f -- "$RAW"; fi
  if [[ -n "$MSG" ]]; then rm -f -- "$MSG"; fi
}
trap cleanup EXIT

# Write each byte outside 0x20-0x7E, and the backslash, as \xHH.
escape() {
  local s="$1" out="" c i
  for ((i = 0; i < ${#s}; i++)); do
    c="${s:i:1}"
    if [[ "$c" == [\ -~] && "$c" != "\\" ]]; then
      out+="$c"
    else
      out+=$(printf '\\x%02X' "'$c")
    fi
  done
  printf '%s' "$out"
}

client_ip() {
  local ip="${SSH_CONNECTION-}"
  ip="${ip%% *}"
  if [[ -n "$ip" && "$ip" =~ ^[0-9A-Fa-f.:]+$ ]]; then
    printf '%s' "$ip"
  else
    printf '-'
  fi
}

# One line for each call. It returns non-zero when the line cannot be written.
log_line() {
  local verdict="$1" when
  when=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  printf '%s %s ip=%s bytes=%s cmd=%s\n' "$when" "$verdict" "$(client_ip)" \
    "$MSG_BYTES" "$(escape "${CMD:0:200}")" >>"$LOG" 2>/dev/null
}

refuse() {
  log_line refuse
  printf 'fleet-gate: refused: %s\n' "$1" >&2
  exit 2
}

allow() {
  log_line allow || {
    printf 'fleet-gate: refused: cannot write the log\n' >&2
    exit 2
  }
}

run_hub() {
  if [[ ! -x "$HUB" || -d "$HUB" ]]; then
    log_line missing
    printf 'fleet-gate: hub is not installed at %s\n' "$HUB" >&2
    exit 127
  fi
  allow
  exec "$HUB" "$@" </dev/null
}

run_wake() {
  local id="$1" size bad first
  RAW=$(mktemp "$HOME/lanes/.fleet-wake-raw.XXXXXXXX") || refuse "no temp file"
  timeout 30 head -c $((MAX_MSG + 1)) >"$RAW" || refuse "cannot read the message"
  size=$(wc -c <"$RAW")
  MSG_BYTES="$size"
  ((size > 0)) || refuse "empty message"
  ((size <= MAX_MSG)) || refuse "message over $MAX_MSG bytes"
  # NUL cannot live in a shell variable, so check the bytes on the file.
  # Keep only the bytes that are not newline or printable ASCII.
  bad=$(tr -d '\n\040-\176' <"$RAW" | wc -c)
  ((bad == 0)) || refuse "message has a control or non-ASCII byte"
  MSG=$(mktemp "$HOME/lanes/.fleet-wake.XXXXXXXX") || refuse "no temp file"
  tr '\n' ' ' <"$RAW" >"$MSG" || refuse "cannot write the message"
  local text
  text=$(<"$MSG")
  first="${text#"${text%%[! ]*}"}"
  first="${first:0:1}"
  case "$first" in
    '!' | '/' | '#' | '-') refuse "message starts with $first" ;;
    '') refuse "blank message" ;;
  esac
  [[ "$text" =~ @[^\ ] ]] && refuse "message has @ before a path"
  allow
  bash "$WAKE" "$id" "$MSG" </dev/null
  exit $?
}

run_state() {
  allow
  if [[ -f "$STATE" && ! -L "$STATE" ]] && python3 -I -c '
import json, sys
with open(sys.argv[1], "rb") as f:
    data = f.read(int(sys.argv[2]) + 1)
if len(data) > int(sys.argv[2]):
    sys.exit(1)
obj = json.loads(data)
if not isinstance(obj, dict) or "version" not in obj or "limits" not in obj:
    sys.exit(1)
sys.stdout.buffer.write(data)
' "$STATE" "$MAX_STATE" 2>/dev/null; then
    exit 0
  fi
  printf '%s\n' "$UNREADABLE"
  exit 0
}

[[ -n "$CMD" ]] || refuse "no command"
[[ "$CMD" =~ $CMD_RE ]] || refuse "bad character"
[[ "$CMD" != " "* && "$CMD" != *" " && "$CMD" != *"  "* ]] || refuse "bad spacing"
read -r -a ARGV <<<"$CMD"

case "${ARGV[0]}" in
  hub)
    case "${#ARGV[@]}:${ARGV[1]-}" in
      "3:status") [[ "${ARGV[2]}" == "--json" ]] || refuse "bad hub status" ; run_hub status --json ;;
      "3:switch") [[ "${ARGV[2]}" =~ $HASH_RE ]] || refuse "bad hash" ; run_hub switch "${ARGV[2]}" ;;
      "2:verify") run_hub verify ;;
      *) refuse "bad hub verb" ;;
    esac
    ;;
  wake_box.sh)
    ((${#ARGV[@]} == 2)) || refuse "bad wake arity"
    [[ "${ARGV[1]}" =~ $ID_RE ]] || refuse "bad id"
    run_wake "${ARGV[1]}"
    ;;
  lanes)
    [[ ${#ARGV[@]} -eq 2 && "${ARGV[1]}" == "state" ]] || refuse "bad lanes verb"
    run_state
    ;;
  *) refuse "unknown verb" ;;
esac
refuse "unreachable"
