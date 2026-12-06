#!/usr/bin/env bash
# The headersHelper of the box token entry (MCP-G17, task 1819, EA-19g).
#
# Claude Code runs this command each time it connects the user-scope MCP entry
# `metorite`, and again after a 401 or 403. It reads the box token from the
# file that box_connect.sh writes, and prints one JSON object:
#
#   {"Authorization":"Bearer <token>"}
#
# So a lane does not need METORITE_BOX_TOKEN in its environment. A lane that a
# long-lived `claude daemon` starts never loaded box.env, and a `${VAR}`
# header expands from the environment of that daemon.
#
#   mcp-box-headers [BOX_ENV]
#
# BOX_ENV is the path of the token file. The default is
# $HOME/.config/metorite/box.env. box_connect.sh writes the absolute path into
# the user-scope entry, so no project file can move it. There is no
# environment variable that changes the path: a project settings file can set
# an environment variable, and then point the lanes at a token of another
# member.
#
# It refuses when the file is missing, is not a regular file, is a symlink, has
# more than one hard link, is not mode 0600, is not owned by this user, or
# holds no token of the right shape. It opens the file once, and checks and
# reads that open descriptor. A refusal prints one short reason on stderr,
# never the token or a part of it.
#
# ⚠️ A refusal still prints an Authorization header, the sentinel
# {"Authorization":"Bearer box-token-helper-refused"}, and exits 0. Claude
# Code ignores the stdout of a helper that exits nonzero. With no
# Authorization header it then starts OAuth discovery and Dynamic Client
# Registration (proved with Claude Code 2.1.332, review of 2026-11-26). With
# the sentinel, the server answers 401, and Claude Code does not start OAuth
# when a helper supplies Authorization. An EXIT trap prints the sentinel on
# every other way out too, for example an unexpected error.
#
# box_connect.sh installs a copy outside the checkout, at
# ~/.local/bin/mcp-box-headers (mode 0700), so a worktree removal does not
# break the lanes. For the name `metorite` it also writes the copy under the
# old name, metorite-box-headers. box_connect.sh also sources this file to read
# TOKEN_RE, so the token shape has one definition.
#
# The line of box.env is `<BRAND>_BOX_TOKEN=<token>`. The helper takes each
# brand, because one installed name serves each brand (BOX-ON-0, task 4779).
# /connect-box.sh carries this file inline, with its comment lines dropped.
#
# Fence: tests/unit/test_box_token_secret_rules.py and
# tests/unit/test_box_token_claude_client.py.

# The one definition of the box token shape. box_connect.sh reads it from here.
TOKEN_RE='^mbt_[A-Za-z0-9_-]{43}$'
# The bearer of a refusal. It is never a token: it does not match TOKEN_RE.
REFUSED_BEARER='box-token-helper-refused'

if [ -z "${BASH_VERSION:-}" ]; then
  printf 'mcp-box-headers: run this with bash.\n' >&2
  printf '{"Authorization":"Bearer %s"}\n' "$REFUSED_BEARER"
  exit 0
fi

# When box_connect.sh sources this file, stop here: define the constants.
if [ "${BASH_SOURCE[0]}" != "$0" ]; then
  # BOX-ON-2 (task 4895). The one identity proof of a box, for
  # box_connect.sh and metorite_switch_org.sh. Run it as
  #   python3 -I -c "$BOX_WHOAMI_PY" URL HELPER BOX_ENV REFUSED LABEL CLIENT
  # It runs the header helper in a child, so the header stays in that child,
  # and argv holds only paths. It calls initialize, then tools/call whoami.
  # It follows no redirect, so the header never goes to another address. It
  # prints "<email>\t<organization id>\t<box name>", and the box name can be
  # empty. A failure prints "LABEL: <reason>" on stderr, never a header, and
  # exits 1. Any other fault, such as a cut body or a bad address, also
  # prints one reason and exits 1, with no traceback. The box name is
  # untrusted text: it keeps no control or format character, and it has at
  # most 60 characters. The token check runs on the whole cleaned name
  # BEFORE the cut: a token, "mbt_" and 8 or more token characters, or a run
  # of 24 or more of [A-Za-z0-9_-] (a token body) shows no name. The check
  # reads a probe of the name: NFKC, with no control, format or mark
  # character and no Hangul filler, the rule of agent_oauth._token_probe
  # (BOX-ON-3). test_whoami_box_name.py runs both on one list of names, so
  # the two copies cannot drift. The line leaves as UTF-8 bytes, so a
  # latin-1 locale cannot stop the proof of a good token. It runs on Python
  # 3.6: subprocess.run takes stdout=PIPE and universal_newlines, not
  # capture_output and text (3.7).
  # shellcheck disable=SC2034  # the scripts that source this file read it.
  BOX_WHOAMI_PY='import json, re, subprocess, sys, unicodedata, urllib.error, urllib.request
url, helper, box_env, refused, label, client = sys.argv[1:7]

def fail(msg):
    print(f"{label}: {msg}", file=sys.stderr)
    sys.exit(1)

try:
    run = subprocess.run([helper, box_env], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         universal_newlines=True, timeout=30, check=False)
    auth = json.loads(run.stdout).get("Authorization", "")
except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
    fail("the header helper gave no header.")
if not isinstance(auth, str) or not auth or refused in auth:
    fail("the header helper refused box.env.")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None

opener = urllib.request.build_opener(NoRedirect)
version = "2025-06-18"
session = None

def call(n, method, params):
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "Authorization": auth}
    if method != "initialize":
        headers["MCP-Protocol-Version"] = version
        if session:
            headers["Mcp-Session-Id"] = session
    body = json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}).encode()
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with opener.open(req, timeout=20) as resp:
            sid = resp.headers.get("Mcp-Session-Id")
            text = resp.read(1 << 20).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        fail(f"{method} answered HTTP {exc.code}.")
    except (urllib.error.URLError, OSError) as exc:
        fail(f"{method} did not reach the server ({type(exc).__name__}).")
    except Exception as exc:
        fail(f"{method} failed ({type(exc).__name__}).")
    if text.lstrip().startswith(("event:", "data:")):
        datas = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = datas[-1] if datas else ""
    try:
        msg = json.loads(text)
    except ValueError:
        fail(f"{method} did not answer JSON.")
    if not isinstance(msg, dict) or "result" not in msg:
        fail(f"{method} answered an error.")
    return msg["result"], sid

result, sid = call(1, "initialize", {
    "protocolVersion": version, "capabilities": {},
    "clientInfo": {"name": client, "version": "1"}})
if isinstance(result, dict) and isinstance(result.get("protocolVersion"), str):
    version = result["protocolVersion"]
session = sid
result, _ = call(2, "tools/call", {"name": "whoami", "arguments": {}})
if not isinstance(result, dict) or result.get("isError"):
    fail("whoami answered a tool error.")
who = result.get("structuredContent")
if not isinstance(who, dict):
    try:
        who = json.loads(result["content"][0]["text"])
    except (KeyError, IndexError, TypeError, ValueError):
        who = {}
if not isinstance(who, dict):
    who = {}
clean = lambda v: re.sub(r"[^A-Za-z0-9_.@+:-]", "", str(v or ""))[:120]
email, org = clean(who.get("email")), clean(who.get("organization_id"))
if not email or not org:
    fail("whoami gave no email or no organization id.")
name = who.get("connection_name")
name = name.get("untrusted_text") if isinstance(name, dict) else None
name = "".join(" " if c.isspace() else c for c in str(name or "")
               if c.isspace() or not unicodedata.category(c).startswith("C"))
name = " ".join(name.split())
probe = "".join(" " if c.isspace() else c for c in unicodedata.normalize("NFKC", name)
                if c.isspace() or not (unicodedata.category(c)[0] in "CM"
                                       or c in "\u115f\u1160\u3164\uffa0"))
if (re.search(r"mbt_[A-Za-z0-9_-]{43}", probe) or re.search(r"mbt_[A-Za-z0-9_-]{8}", probe, re.I)
        or re.search(r"[A-Za-z0-9_-]{24}", probe)):
    name = ""
name = name[:60].strip()
sys.stdout.buffer.write(f"{email}\t{org}\t{name}\n".encode("utf-8"))
sys.stdout.buffer.flush()'
  return 0
fi

{ set +x; } 2>/dev/null
set -u
umask 077
export LC_ALL=C

printed=0
# shellcheck disable=SC2317  # the EXIT trap calls it.
on_exit() {
  if [ "$printed" != 1 ]; then
    printf '{"Authorization":"Bearer %s"}\n' "$REFUSED_BEARER"
    exit 0
  fi
}
trap on_exit EXIT

refuse() {
  unset -v line tok
  printf 'mcp-box-headers: %s\n' "$1" >&2
  exit 0  # the EXIT trap prints the sentinel header
}

# A build slot of /connect-box.sh: the folder of box.env with no argument.
BOX_DEFAULT_DIR='metorite'
box_env="${1:-}"
if [ -z "$box_env" ]; then
  [ -n "${HOME:-}" ] || refuse "HOME is not set."
  box_env="$HOME/.config/$BOX_DEFAULT_DIR/box.env"
fi

# Cheap checks by name first. A FIFO would block the open, so the type check
# comes before it.
[ ! -L "$box_env" ] || refuse "the token file is a symlink. Connect the box again."
[ -e "$box_env" ] || refuse "the token file $box_env is missing. Connect the box first."
[ -f "$box_env" ] || refuse "the token file is not a regular file. Connect the box again."

# Open the file once. Every later check and the read use this descriptor, so
# a swap of the name after the checks cannot change what is read.
{ exec {fd}<"$box_env"; } 2>/dev/null || refuse "could not open the token file."

# GNU stat first, then BSD stat, on the open descriptor: the mode in octal,
# the owner uid, the link count, then the type.
meta="$(stat -L -c '%a %u %h %F' "/dev/fd/$fd" 2>/dev/null \
  || stat -L -f '%Lp %u %l %HT' "/dev/fd/$fd" 2>/dev/null)" \
  || refuse "could not read the mode of the token file."
read -r mode owner nlink ftype <<<"$meta"
case "$ftype" in
  "regular file"|"Regular File") ;;
  *) refuse "the token file is not a regular file. Connect the box again." ;;
esac
[ "$mode" = "600" ] || refuse "the token file must have mode 0600, not $mode. Run: chmod 600 $box_env"
[ "$owner" = "$(id -u)" ] || refuse "the token file is not owned by this user."
# A hard link is a second name that another folder can expose.
[ "$nlink" = "1" ] || refuse "the token file has $nlink hard links, not 1. Connect the box again."

# Read the file with builtins only, from the open descriptor. Never source it:
# sourcing runs its text.
tok=""
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    *_BOX_TOKEN=*)
      [[ "${line%%=*}" =~ ^[A-Z][A-Z0-9]*_BOX_TOKEN$ ]] || continue
      tok="${line#*=}"; break ;;
  esac
done <&"$fd"
exec {fd}<&-
unset -v line
tok="${tok%$'\r'}"

[ -n "$tok" ] || refuse "the token file holds no box token line."
[[ "$tok" =~ $TOKEN_RE ]] || { unset -v tok; refuse "the token in the file does not have the shape of a box token."; }

# printf is a builtin, so the token makes no argv. The shape has no quote and
# no backslash, so the JSON needs no escape.
printf '{"Authorization":"Bearer %s"}\n' "$tok"
printed=1
unset -v tok
exit 0
