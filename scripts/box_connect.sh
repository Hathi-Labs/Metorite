#!/usr/bin/env bash
# Connect a headless box to Metorite with a box token (EA-19e, D-EA-5).
#
# A member makes a box token in Integrations, AI agents. The token is `mbt_`
# and 43 URL-safe characters. It has no refresh token, so a stale session on
# the box cannot sign out the others (the incident of 2026-11-06,
# external_agent_access.md §10.9). This script puts the token on the box:
#
#   1. It reads the token from a hidden prompt, or from stdin when stdin is
#      not a terminal. Never from argv, because argv shows in `ps`.
#   2. It checks the shape `^mbt_[A-Za-z0-9_-]{43}$` before it writes a file.
#   3. It writes ~/.config/metorite/box.env (mode 0600, umask 077, temp file
#      and mv -T) with the one line METORITE_BOX_TOKEN=<token>.
#   4. It installs the header helper scripts/metorite_box_headers.sh as
#      ~/.local/bin/mcp-box-headers (mode 0700), outside the checkout. For the
#      name `metorite`, it also writes the same bytes under the old name,
#      metorite-box-headers, which our hooks and the answer watcher run.
#   5. It writes the user-scope MCP entry `metorite` with `headersHelper` set
#      to that helper and the path of box.env, and with no `headers`. Claude
#      Code runs the helper when it connects, so the token never goes into
#      .claude.json, and a lane does not load box.env (task 1819, EA-19g).
#   6. From the project folder, it runs `claude mcp get metorite` and then
#      `claude mcp list` (timeout 60 s each), with no METORITE_BOX_TOKEN in
#      their environment. The effective entry must be the user entry, and
#      .claude.json must hold the helper and no Authorization header.
#   7. It calls whoami once with BOX_WHOAMI_PY of the helper (BOX-ON-2), and
#      ends with "Connected as <member> on <box name>". A failed call prints
#      one plain line, and the exit code stays 0.
#
# Before step 1, when claude is missing and a terminal exists, the script asks
# once whether to install Claude Code with the official installer
# (https://claude.ai/install.sh). Only y or yes installs. Nothing secret exists
# yet at that point. No other tool is installed: python3 stays a message.
#
#   box_connect.sh [--url URL] [--project DIR] [--home DIR] [--config-dir DIR] [--replace] [--no-verify]
#
#   --url URL         the MCP address (default https://mcp.metorite.com/mcp)
#   --project DIR     the checkout where the lanes start claude. The default is
#                     the current folder when its .mcp.json names `metorite`.
#   --home DIR        use DIR as HOME (tests use a temp HOME)
#   --config-dir DIR  use DIR as CLAUDE_CONFIG_DIR (tests use a temp dir)
#   --replace         replace a user-scope or local-scope `metorite` entry.
#                     Without it the script refuses, and it writes nothing.
#   --no-verify       do not run `claude mcp get` and `claude mcp list`
#
# Exit codes: 0 connected (or written with --no-verify), 2 usage, 3 the token
# has the wrong shape or is empty, 4 a tool is missing, 5 a `metorite`
# entry exists and --replace is not set, 6 a write failed, 7 the effective
# `metorite` entry is not the user entry with the header helper, or it is not
# connected.
#
# ⚠️ A project entry wins over the user entry. In a checkout of this repo,
# `.mcp.json` names `metorite` with no header. When the settings of the user
# enable it (enabledMcpjsonServers), Claude Code uses it, sends no bearer and
# starts OAuth. The verify step finds this and stops with exit 7.
#
# ⚠️ It never prints the token or a part of it, on success and on every error
# path. It turns xtrace off first, so `bash -x box_connect.sh` shows no token.
# The token goes to builtins only (`read`, `printf`, `[[ =~ ]]`). No child
# gets it in argv or in its environment. The output of `claude mcp get` and
# `claude mcp list` goes through a mask for `mbt_` tokens before it reaches
# the terminal.
#
# The app serves this script too, as /connect-box.sh (BOX-ON-0, task 4779).
# The build makes it from this file and the header helper
# (workbench/control_plane/src/lib/connectBoxBuild.mjs). It fills the build
# slots below, puts the helper inline, drops each comment line, and puts the
# body in one function. So a fresh box needs no checkout, and this file is the
# one source. ⚠️ A line that starts with `#` must stay a comment: never start a
# line of a here document or of a string with `#`.
#
# Runbook: docs/box_connect.md.
# Fence: tests/unit/test_box_token_secret_rules.py,
# tests/unit/test_box_token_claude_client.py and
# tests/unit/test_box_connect_served.py.
{ set +x; } 2>/dev/null
set -Eeuo pipefail
umask 077
export LC_ALL=C

# ── The build slots. /connect-box.sh fills them for the brand of its build. ──
# Each one is assigned here, so a variable of the caller changes nothing.
# 1 in /connect-box.sh: the helper is inline, and the token comes from /dev/tty.
BOX_INLINE=0
# The helper file next to this script in a checkout.
BOX_HELPER_FILE='metorite_box_headers.sh'
# The name of the MCP entry, and the folder of box.env under ~/.config.
BOX_NAME='metorite'
BOX_MCP_URL='https://mcp.metorite.com/mcp'
# The name of the one line of box.env.
BOX_TOKEN_VAR='METORITE_BOX_TOKEN'
# A second name for the installed helper, or '' for none.
BOX_LEGACY_HELPER='metorite-box-headers'

# No child gets a token through the environment, not even the caller's.
unset -v "$BOX_TOKEN_VAR"

NAME="$BOX_NAME"
URL="$BOX_MCP_URL"
PROJECT=""
REPLACE=0
VERIFY=1
# Printable ASCII only: no space, no control character, no DEL.
PRINTABLE_RE='^[!-~]+$'
box_token=""
tmp_env=""
helper_tmp=""
# The official Claude Code installer. The script offers it when claude is missing.
CLAUDE_INSTALL_URL='https://claude.ai/install.sh'
claude_installer_tmp=""
# The one command that closes the project route in a user settings file. The
# script prints it with the file and the entry name, and never runs it.
CLOSE_ROUTE_CMD='python3 -I -c '\''import json,os,sys; p,n=sys.argv[1:3]; d=json.load(open(p)) if os.path.exists(p) else {}; d["enabledMcpjsonServers"]=[x for x in d.get("enabledMcpjsonServers",[]) if x!=n]; d["disabledMcpjsonServers"]=sorted(set(d.get("disabledMcpjsonServers",[]))|{n}); text=json.dumps(d,indent=2); open(p,"w").write(text+"\n")'\'''

# shellcheck disable=SC2317  # the EXIT trap calls it.
cleanup() {
  unset -v box_token "$BOX_TOKEN_VAR"
  if [ -n "$tmp_env" ] && [ -e "$tmp_env" ]; then
    rm -f -- "$tmp_env"
  fi
  if [ -n "$helper_tmp" ] && [ -e "$helper_tmp" ]; then
    rm -f -- "$helper_tmp"
  fi
  if [ -n "$claude_installer_tmp" ] && [ -e "$claude_installer_tmp" ]; then
    rm -f -- "$claude_installer_tmp"
  fi
}
trap cleanup EXIT
# The ERR trap names the line only. $BASH_COMMAND is not printed.
trap 'printf "box-connect: ERROR: a command failed at line %s.\n" "$LINENO" >&2' ERR

# Task 4832. Each message goes through redact, so no message prints the
# value of an argument that holds a token shape. That covers --url, --project,
# --home, --config-dir and each path made from them, such as verify_dir. A
# token inside a longer value is masked too. Builtins only, so no child gets
# the text. redact sets REDACTED.
REDACTED=""
redact() {
  REDACTED="$1"
  while [[ "$REDACTED" =~ mbt_[A-Za-z0-9_-]{43} ]]; do
    REDACTED="${REDACTED//"${BASH_REMATCH[0]}"/mbt_[redacted]}"
  done
}
say() { redact "$*"; printf 'box-connect: %s\n' "$REDACTED"; }
die() { redact "$1"; printf 'box-connect: ERROR: %s\n' "$REDACTED" >&2; exit "${2:-1}"; }
mask() { sed -E 's/mbt_[A-Za-z0-9_-]{43}/mbt_[redacted]/g'; }

# A here document, so the help needs no file to read (/connect-box.sh).
usage() {
  cat <<'USAGE'
Options: [--url URL] [--project DIR] [--home DIR] [--config-dir DIR] [--replace] [--no-verify]

  --url URL         the MCP address
  --project DIR     the folder where your agents start claude
  --home DIR        use DIR as HOME
  --config-dir DIR  use DIR as CLAUDE_CONFIG_DIR
  --replace         replace the old entry of this box
  --no-verify       do not run 'claude mcp get' and 'claude mcp list'

The token is never an argument. The script asks for it at a hidden prompt.
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --url) [ $# -ge 2 ] || die "--url needs a value." 2; URL="$2"; shift 2 ;;
    --project) [ $# -ge 2 ] || die "--project needs a value." 2; PROJECT="$2"; shift 2 ;;
    --home) [ $# -ge 2 ] || die "--home needs a value." 2; export HOME="$2"; shift 2 ;;
    --config-dir) [ $# -ge 2 ] || die "--config-dir needs a value." 2; export CLAUDE_CONFIG_DIR="$2"; shift 2 ;;
    --replace) REPLACE=1; shift ;;
    --no-verify) VERIFY=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument. The token is never an argument: the script reads it from a hidden prompt or from stdin. Run with --help." 2 ;;
  esac
done

# The header helper opens box.env with {fd}, which bash 4.1 added, and this
# script limits claude with timeout. A stock macOS has neither.
if [ "${BASH_VERSINFO[0]}" -lt 4 ] || { [ "${BASH_VERSINFO[0]}" -eq 4 ] && [ "${BASH_VERSINFO[1]}" -lt 1 ]; } \
  || ! command -v timeout >/dev/null 2>&1; then
  die "this box needs bash 4.1 or later and GNU coreutils. On macOS, run 'brew install bash coreutils' and put both first on the PATH." 4
fi

# The token shape has one definition, in the header helper (TOKEN_RE).
if [ "$BOX_INLINE" = 1 ]; then
  helper_tmp="$(mktemp "${TMPDIR:-/tmp}/box-headers.XXXXXX")" || die "could not make a temp file." 6
  box_helper_source >"$helper_tmp" || die "could not write the header helper." 6
  helper_src="$helper_tmp"
else
  script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
  helper_src="$script_dir/$BOX_HELPER_FILE"
  [ -f "$helper_src" ] || die "$helper_src is missing. Run the script from a full checkout." 4
fi
TOKEN_RE=""
REFUSED_BEARER=""
# BOX-ON-2. Empty first, so a variable of the caller never runs as the proof.
BOX_WHOAMI_PY=""
# shellcheck source=/dev/null  # it only sets TOKEN_RE, REFUSED_BEARER and BOX_WHOAMI_PY, then returns.
. "$helper_src"
if [ -z "$TOKEN_RE" ] || [ -z "$REFUSED_BEARER" ] || [ -z "$BOX_WHOAMI_PY" ]; then die "$helper_src does not define TOKEN_RE, REFUSED_BEARER and BOX_WHOAMI_PY." 4; fi

: "${HOME:?HOME is not set}"
if ! [[ "$URL" =~ $PRINTABLE_RE ]] || [[ "$URL" == *[\"\\]* ]]; then
  die "--url must be printable ASCII, with no space, no quote and no backslash." 2
fi
if ! [[ "$URL" =~ ^https://.+$ || "$URL" =~ ^http://(127\.0\.0\.1|localhost)(:[0-9]+)?/.*$ ]]; then
  die "--url must be https://, or http:// to 127.0.0.1 or localhost." 2
fi

# The installer puts claude in ~/.local/bin. A shell that was open before the
# install does not have that folder on its PATH.
claude_off_path=0
use_local_claude() {
  if ! command -v claude >/dev/null 2>&1 && [ -x "$HOME/.local/bin/claude" ]; then
    PATH="$HOME/.local/bin:$PATH"
    claude_off_path=1
  fi
}

# BOX-ON-1 (task 4779). Claude Code is the one tool that the script offers to
# install. It asks once, at the terminal, and only an explicit y or yes
# installs. The answer is never run, never printed and never a part of a
# command. With no terminal, or with any other answer, the function returns,
# and the check below stops the script with the old message.
# ⚠️ This runs BEFORE the token is read. No token exists yet, and the installer
# gets no token variable. The input of curl and of the installer is /dev/null.
# The script downloads the installer to a temp file first, so a download that
# stops early runs nothing. Python 3 is never installed: it stays a message.
claude_install_ran=0
offer_claude_install() {
  local answer="" rc=0 dl_rc=0
  # The served script has the terminal as /dev/tty only. In a checkout, a
  # person answers on the terminal that is stdin, as for the token.
  if [ "$BOX_INLINE" = 1 ]; then
    { : </dev/tty; } 2>/dev/null || return 0
  else
    [ -t 0 ] || return 0
    { : </dev/tty; } 2>/dev/null || return 0
  fi
  # ⚠️ The answer is read HIDDEN (read -s), as the token is. The member has
  # been told to paste the token at the hidden prompt, and this question comes
  # first on a box with no claude. A token pasted here must not show on the
  # terminal, in the scrollback or in a recording.
  printf 'Claude Code is not installed. Install it now with the official installer (%s)? [y/N]\nType y and press Enter, or just press Enter to stop. Nothing shows while you type: ' \
    "$CLAUDE_INSTALL_URL" >/dev/tty 2>/dev/null || return 0
  IFS= read -rs answer </dev/tty || answer=""
  printf '\n' >/dev/tty 2>/dev/null || true
  answer="${answer%$'\r'}"
  answer="${answer#"${answer%%[![:space:]]*}"}"
  answer="${answer%"${answer##*[![:space:]]}"}"
  # A token pasted at this question is never used and never printed.
  if [[ "$answer" =~ $TOKEN_RE || "$answer" =~ ^[A-Za-z0-9_-]{30,}$ ]]; then
    answer=""
    die "That looked like a token. It was not used. Run the command again after Claude Code is installed." 4
  fi
  case "${answer,,}" in
    y|yes) ;;
    *) return 0 ;;
  esac
  command -v curl >/dev/null 2>&1 \
    || die "curl is not on the PATH, so the script cannot download the Claude Code installer. Install Claude Code first: curl -fsSL $CLAUDE_INSTALL_URL | bash" 4
  claude_installer_tmp="$(mktemp "${TMPDIR:-/tmp}/claude-install.XXXXXX")" \
    || die "could not make a temp file for the Claude Code installer." 6
  say "downloading the Claude Code installer from $CLAUDE_INSTALL_URL ..."
  # 20 MB is far above the size of the installer. A bigger answer is not it.
  dl_rc=0
  curl -fsSL --proto '=https' --tlsv1.2 --max-filesize 20000000 -o "$claude_installer_tmp" "$CLAUDE_INSTALL_URL" </dev/null || dl_rc=$?
  if [ "$dl_rc" -eq 63 ]; then
    die "the Claude Code installer is larger than 20 MB, so the script did not run it. Nothing was installed." 4
  elif [ "$dl_rc" -ne 0 ]; then
    die "the download of the Claude Code installer failed. Nothing was installed. Check the network of this box, then run the script again." 4
  fi
  [ -s "$claude_installer_tmp" ] \
    || die "the download of the Claude Code installer was empty. Nothing was installed. Run the script again." 4
  say "running the Claude Code installer..."
  claude_install_ran=1
  env -u "$BOX_TOKEN_VAR" bash "$claude_installer_tmp" </dev/null || rc=$?
  rm -f -- "$claude_installer_tmp"
  claude_installer_tmp=""
  if [ "$rc" -ne 0 ]; then
    die "the Claude Code installer failed (exit $rc). Install Claude Code first: curl -fsSL $CLAUDE_INSTALL_URL | bash" 4
  fi
}

use_local_claude
if ! command -v claude >/dev/null 2>&1; then
  offer_claude_install
  use_local_claude
fi
if ! command -v claude >/dev/null 2>&1; then
  if [ "$claude_install_ran" = 1 ]; then
    die "the Claude Code installer ran, but claude is not in $HOME/.local/bin and not on the PATH. Install Claude Code by hand, then run this script again." 4
  fi
  die "claude is not on the PATH. Install Claude Code first: curl -fsSL https://claude.ai/install.sh | bash" 4
fi
command -v python3 >/dev/null 2>&1 || die "python3 is not on the PATH. The script reads the Claude config with it. Install python3 with the package manager of this box." 4

# The helper and the token file live under HOME. Claude Code runs the
# headersHelper string in a shell, so both paths must need no quoting.
helper_dir="$HOME/.local/bin"
helper_path="$helper_dir/mcp-box-headers"
env_dir="$HOME/.config/$BOX_NAME"
env_file="$env_dir/box.env"
if ! [[ "$HOME" =~ ^/[A-Za-z0-9_./-]*$ ]] || [[ "$HOME" == *..* ]]; then
  die "HOME must be an absolute path of letters, digits, '_', '.', '-' and '/' only. The header helper command cannot hold it safely." 2
fi
helper_cmd="$helper_path $env_file"

# The entry is proved to be valid JSON before anything is written or removed.
# It holds the helper command, and no header and no secret.
entry_json='{"type":"http","url":"'"$URL"'","headersHelper":"'"$helper_cmd"'"}'
if ! python3 -I -c 'import json,sys; json.loads(sys.argv[1])' "$entry_json" >/dev/null 2>&1; then
  die "the MCP entry for this --url is not valid JSON. Nothing was written." 2
fi

# ── The project folder: where the lanes start claude. ───────────────────────
if [ -n "$PROJECT" ]; then
  [ -d "$PROJECT" ] || die "--project $PROJECT is not a folder." 2
  PROJECT="$(cd -- "$PROJECT" && pwd)"
elif [ -f .mcp.json ] && python3 -I - .mcp.json "$NAME" <<'PY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as fh:
        servers = json.load(fh).get("mcpServers") or {}
except (OSError, ValueError, AttributeError):
    sys.exit(1)
sys.exit(0 if isinstance(servers, dict) and sys.argv[2] in servers else 1)
PY
then
  PROJECT="$(pwd)"
fi
verify_dir="${PROJECT:-$HOME}"
verify_dir_physical="$(cd -- "$verify_dir" && pwd -P)" || die "could not open $verify_dir." 2
if [ -n "$PROJECT" ]; then
  say "project folder: $PROJECT"
fi

# ── 1. Read the token. Never from argv. ─────────────────────────────────────
if [ "$BOX_INLINE" = 1 ]; then
  # The served command reads the terminal only, so no pipe can give a token.
  { : </dev/tty; } 2>/dev/null \
    || die "there is no terminal to read the token from. Sign in to the box in a terminal, then run the command again." 2
  printf 'Paste the box token (it does not show): ' >&2
  IFS= read -rs box_token </dev/tty || true
  printf '\n' >&2
elif [ -t 0 ]; then
  printf 'Paste the box token (it does not show): ' >&2
  IFS= read -rs box_token || true
  printf '\n' >&2
else
  IFS= read -r box_token || true
fi
box_token="${box_token%$'\r'}"

# ── 2. Check the shape before anything is written. ──────────────────────────
if [ -z "$box_token" ]; then
  die "no token was given. Paste the token from Integrations, AI agents." 3
fi
if ! [[ "$box_token" =~ $TOKEN_RE ]]; then
  die "the token does not have the shape of a box token (mbt_ and 43 URL-safe characters). Copy it again from Integrations, AI agents. Nothing was written." 3
fi

# ── 3. Look for existing entries, before anything is written. ───────────────
claude_json="${CLAUDE_CONFIG_DIR:-$HOME}/.claude.json"
# Prints "unreadable", or one line for each entry found:
# "<scope> <type> <url> <header kind>", where the scope is user or local.
# It never prints a header value: an old entry can hold a literal token. It
# masks a token in the address and drops each character that is not printable.
existing="$(python3 -I - "$claude_json" "$NAME" "$helper_cmd" "$BOX_TOKEN_VAR" "$verify_dir" "$verify_dir_physical" <<'PY'
import json, re, sys
path, name, helper_cmd, token_var, dirs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]
try:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
except FileNotFoundError:
    sys.exit(0)
except (OSError, ValueError):
    print("unreadable"); sys.exit(0)
if not isinstance(data, dict):
    print("unreadable"); sys.exit(0)

def describe(scope, entry):
    headers = entry.get("headers") if isinstance(entry.get("headers"), dict) else {}
    auth = str(headers.get("Authorization") or "")
    helper = entry.get("headersHelper")
    if auth == "Bearer ${" + token_var + "}":
        kind = "box-token-env-header"
    elif auth:
        kind = "another-authorization-header(value-not-shown)"
    elif helper == helper_cmd:
        kind = "box-token-headers-helper"
    elif helper:
        kind = "another-headers-helper(command-not-shown)"
    else:
        kind = "no-authorization-header(oauth)"
    url = str(entry.get("url") or entry.get("command") or "?")
    url = re.sub(r"mbt_[A-Za-z0-9_-]{43}", "mbt_[redacted]", url)
    url = "".join(c for c in url if "!" <= c <= "~")[:200] or "?"
    kind_type = "".join(c for c in str(entry.get("type", "?")) if "!" <= c <= "~")[:20] or "?"
    print(f"{scope} {kind_type} {url} {kind}")

entry = (data.get("mcpServers") or {}).get(name)
if isinstance(entry, dict):
    describe("user", entry)
projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}
for d in dict.fromkeys(dirs):
    proj = projects.get(d)
    if isinstance(proj, dict):
        local = (proj.get("mcpServers") or {}).get(name)
        if isinstance(local, dict):
            describe("local", local)
            break
PY
)"
if [ "$existing" = "unreadable" ]; then
  die "$claude_json is not valid JSON. Repair it, then run this script again." 6
fi
old_user=""
old_local=""
while IFS= read -r row; do
  case "$row" in
    "user "*) old_user="${row#user }" ;;
    "local "*) old_local="${row#local }" ;;
  esac
done <<<"$existing"
if [ -n "$old_user" ]; then
  say "a user-scope '$NAME' entry exists: $old_user"
fi
if [ -n "$old_local" ]; then
  say "a local-scope '$NAME' entry exists for $verify_dir: $old_local"
  say "a local-scope entry wins over the user entry in that folder."
fi
if [ -n "$old_user$old_local" ]; then
  if [ "$REPLACE" -ne 1 ]; then
    die "the script did not replace it, and it wrote nothing. Run again with --replace to replace it." 5
  fi
  say "--replace is set. The script replaces it."
fi

# ── 4. Write box.env: 0600, temp file in the same folder, then mv -T. ───────
mkdir -p -- "$env_dir" || die "could not make $env_dir." 6
chmod 700 -- "$env_dir" || die "could not set the mode of $env_dir." 6
tmp_env="$(mktemp "$env_dir/.box.env.XXXXXX")" || die "could not make a temp file in $env_dir." 6
chmod 600 -- "$tmp_env" || die "could not set the mode of the temp file." 6
# printf is a builtin, so the token makes no argv.
if ! printf '%s=%s\n' "$BOX_TOKEN_VAR" "$box_token" >"$tmp_env"; then
  die "could not write the temp file." 6
fi
# -T: when box.env is a folder, mv fails. It never moves the file into it.
mv -fT -- "$tmp_env" "$env_file" 2>/dev/null \
  || die "could not move the temp file to $env_file. Is it a folder?" 6
tmp_env=""
say "wrote $env_file (mode 0600)."

# ── 4b. Install the header helper outside the checkout: 0700, then mv -T. ───
# A worktree removal must not break the lanes, so the entry never names a
# path inside a checkout.
mkdir -p -- "$helper_dir" || die "could not make $helper_dir." 6
install_helper() {  # $1: the path
  tmp_env="$(mktemp "$helper_dir/.box-headers.XXXXXX")" || die "could not make a temp file in $helper_dir." 6
  cat -- "$helper_src" >"$tmp_env" || die "could not copy the header helper." 6
  chmod 700 -- "$tmp_env" || die "could not set the mode of the header helper." 6
  mv -fT -- "$tmp_env" "$1" 2>/dev/null \
    || die "could not move the header helper to $1. Is it a folder?" 6
  tmp_env=""
}
install_helper "$helper_path"
say "installed the header helper $helper_path (mode 0700)."
if [ -n "$BOX_LEGACY_HELPER" ]; then
  # The same bytes under the old name. An old entry, the session hook and the
  # answer watcher of our own boxes run that path.
  install_helper "$helper_dir/$BOX_LEGACY_HELPER"
fi

# ── 5. Write the MCP entry, with the header helper and no header. ───────────
# ⚠️ No claude call gets the terminal as its input. `timeout` puts its child
# outside the foreground group of the terminal. A claude that then touches the
# terminal stops, and `claude mcp get` does nothing for the whole 60 seconds
# (Claude Code 2.1.333, task 4779).
restore_hint() {
  if [ -n "$old_user" ]; then
    say "the old user-scope entry was: $old_user"
  fi
  if [ -n "$old_local" ]; then
    say "the old local-scope entry for $verify_dir was: $old_local"
  fi
}
if [ -n "$old_local" ]; then
  (cd -- "$verify_dir" && claude mcp remove -s local "$NAME" </dev/null >/dev/null 2>&1) \
    || die "claude mcp remove -s local $NAME failed in $verify_dir. The old entry is still there." 6
fi
if [ -n "$old_user" ]; then
  claude mcp remove -s user "$NAME" </dev/null >/dev/null 2>&1 \
    || { restore_hint; die "claude mcp remove -s user $NAME failed. The old user entry is still there." 6; }
fi
if ! claude mcp add-json -s user "$NAME" "$entry_json" </dev/null >/dev/null 2>&1; then
  restore_hint
  die "claude mcp add-json -s user $NAME failed. box.env is written. Run the script again with --replace." 6
fi
say "wrote the user-scope '$NAME' entry: $URL with the header helper $helper_path."
say "No shell loads box.env. Claude Code runs the helper when it connects."

# ── 6. Verify, from the folder where the lanes start claude. ────────────────
if [ "$VERIFY" -ne 1 ]; then
  say "--no-verify is set. Run 'claude mcp get $NAME' and 'claude mcp list' in $verify_dir."
  exit 0
fi

# 6a. Which entry wins in that folder? `claude mcp get` names its scope.
say "running 'claude mcp get $NAME' in $verify_dir (up to 60 s)..."
get_rc=0
get_out="$(cd -- "$verify_dir" && env -u "$BOX_TOKEN_VAR" timeout 60 claude mcp get "$NAME" </dev/null 2>&1 | mask)" || get_rc=$?
scope_line="$(printf '%s\n' "$get_out" | grep -m 1 -E '^[[:space:]]*Scope:' || true)"
scope_line="${scope_line#"${scope_line%%[![:space:]]*}"}"
case "$scope_line" in
  *"User config"*) ;;
  *"Project config"*)
    say "$scope_line"
    say "this one command makes the move below in your user settings. The script does not run it:"
    # printf %q quotes each word for the shell that the member pastes into.
    printf -v close_line '  %s %q %q' "$CLOSE_ROUTE_CMD" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" "$NAME"
    redact "$close_line"
    printf '%s\n' "$REDACTED"
    die "in $verify_dir the project entry '$NAME' of .mcp.json wins over the user entry. It has no header, so Claude Code sends no box token and starts OAuth. The token does nothing here. An owner must close the project route. Move '$NAME' from enabledMcpjsonServers to disabledMcpjsonServers in the settings of the user (${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json, or the settings file that enables it). Then run this script again with --replace." 7
    ;;
  *"Local config"*)
    say "$scope_line"
    die "in $verify_dir a local-scope entry '$NAME' wins over the user entry. The token does nothing here. Remove it with: cd $verify_dir && claude mcp remove -s local $NAME. Or run this script again with --replace." 7
    ;;
  *)
    die "'claude mcp get $NAME' (exit $get_rc) did not name the scope of the entry in $verify_dir. The script cannot prove that the user entry wins." 7
    ;;
esac
# `claude mcp get` does not print a headersHelper (Claude Code 2.1.332), so
# the script reads the user entry from .claude.json. It must name this helper
# and hold no headers. It never prints a header value.
entry_rc=0
python3 -I - "$claude_json" "$NAME" "$helper_cmd" <<'PY' || entry_rc=$?
import json, sys
path, name, helper_cmd = sys.argv[1:4]
try:
    with open(path, encoding="utf-8") as fh:
        entry = (json.load(fh).get("mcpServers") or {}).get(name)
except (OSError, ValueError, AttributeError):
    sys.exit(2)
if not isinstance(entry, dict) or entry.get("headersHelper") != helper_cmd:
    sys.exit(3)
if entry.get("headers"):
    sys.exit(4)
PY
case "$entry_rc" in
  0) ;;
  4) die "the user-scope '$NAME' entry holds a static header next to the header helper. Run this script again with --replace." 7 ;;
  *) die "the user-scope '$NAME' entry in $claude_json does not name the header helper $helper_cmd. Run this script again with --replace." 7 ;;
esac
# The helper must read the token file now. A refusal exits 0 and prints the
# sentinel bearer, so the script checks the output and not the exit code. The
# output holds the token, so it stays in a variable and is never printed. The
# stderr of the helper never holds the token.
helper_rc=0
helper_out="$("$helper_path" "$env_file")" || helper_rc=$?
if [ "$helper_rc" -ne 0 ] || [ -z "$helper_out" ] || [[ "$helper_out" == *"$REFUSED_BEARER"* ]]; then
  unset -v helper_out
  die "the header helper $helper_path refused $env_file. See the line above." 7
fi
unset -v helper_out
say "in $verify_dir the effective '$NAME' entry is the user entry with the header helper."

# 6b. Does it connect?
say "running 'claude mcp list' in $verify_dir (up to 60 s)..."
list_rc=0
list_out="$(cd -- "$verify_dir" && env -u "$BOX_TOKEN_VAR" timeout 60 claude mcp list </dev/null 2>&1 | mask)" || list_rc=$?
printf '%s\n' "$list_out"
line="$(printf '%s\n' "$list_out" | grep -E "^${NAME}:" | head -n 1 || true)"
if [ "$list_rc" -eq 0 ] && [[ "$line" == *Connected* ]] && [[ "$line" != *Failed* ]]; then
  say "'$NAME' is connected."
  if [ "$claude_off_path" = 1 ]; then
    say "to run claude in a new shell, put ~/.local/bin on your PATH."
  fi
  # BOX-ON-2 (task 4895). One whoami call names the member and the box. It
  # is BOX_WHOAMI_PY of the helper, the proof of metorite_switch_org.sh: the
  # helper runs in a child, and argv holds only paths. A failed call prints
  # one plain line, and the box stays connected with exit 0.
  who_rc=0
  who="$(env -u "$BOX_TOKEN_VAR" timeout 90 python3 -I -c "$BOX_WHOAMI_PY" "$URL" "$helper_path" "$env_file" \
    "$REFUSED_BEARER" "could not read the name of this box" box-connect </dev/null 2>&1)" || who_rc=$?
  who="${who%%$'\n'*}"
  who_email="" who_name=""
  if [ "$who_rc" -eq 0 ]; then
    IFS=$'\t' read -r who_email _ who_name <<<"$who" || true
  elif [ -n "$who" ]; then
    say "$who The box is connected. An agent on this box can call whoami to see its name."
  else
    say "could not read the name of this box. The box is connected. An agent on this box can call whoami to see its name."
  fi
  unset -v who
  # BOX-ON-3 item 1. A box name is never empty, so a proof with an email and
  # no name means that the server or the proof hid the name: it holds a run
  # of 24 or more token characters, or the start of a token. The Agents map
  # hides it by the same rule (agent_oauth.box_name_shown). Say why, before
  # the last line.
  if [ -n "$who_email" ] && [ -z "$who_name" ]; then
    say "the box name is not shown here or on the Agents map, because it can hold a box token: mbt_ and 8 more characters, or a run of 24 or more letters, digits, dashes and underscores. To show a name, make the next token with a space or a dot in that run."
  fi
  # The last line. Step 5 of the Connect a box dialog reads it.
  if [ -n "$who_email" ] && [ -n "$who_name" ]; then
    say "Connected as $who_email on $who_name. The Agents map shows this box under its name when its first agent starts work."
  elif [ -n "$who_email" ]; then
    say "Connected as $who_email. The Agents map shows this box under its name when its first agent starts work."
  else
    say "Connected. The Agents map shows this box under its name when its first agent starts work."
  fi
  exit 0
fi
if [[ "$line" == *"OAuth fallback is disabled"* || "$line" == *"rejected the configured Authorization header"* ]]; then
  die "the server rejected the token. It is revoked, expired or wrong. Make a new token in Integrations, AI agents." 7
fi
die "'$NAME' is not connected (claude mcp list exit $list_rc). See the output above." 7
