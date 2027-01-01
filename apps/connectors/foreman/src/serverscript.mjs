// @ts-check
/**
 * The texts that `foreman server` runs on a server (SRV-1a and SRV-1b, metorite_forge.md §23.2). Pure: it starts nothing.
 *
 * Each script is a FIXED text. A free word (a name, a folder, an address) is never a part of it. It goes beside the
 * script as base64url, and `dec` checks the pattern and decodes it there. So no shell reads a free word.
 *
 * How a script gets there: `ssh` joins its words and gives them to the login shell of the server. So the command holds
 * only `BOOT`, which is one short text in single quotes, and words of a strict pattern. `BOOT` decodes the script and
 * runs it with bash. It holds no double quote, because Windows would change one on the way.
 *
 * Who runs it: `sudo` and `runuser -u` both take a list of words and start no second shell. `su -c` and `sudo -i` do.
 * Root never reads or writes in the home of the new user. Each such act runs as that user.
 *
 * Keep the bash free of `$` with a brace, because these are template texts, and in ASCII. `server-add.test.mjs` checks it.
 */
import { gzipSync } from 'node:zlib';
import { INSTALL } from './connection.mjs';
import { testOn } from './store.mjs';

/** The Node of a new server. The two sums are those of https://nodejs.org/dist/v24.24.0/SHASUMS256.txt, read on 2026-12-31. */
export const NODE = Object.freeze({
  version: 'v24.24.0',
  base: 'https://nodejs.org/dist/v24.24.0',
  sha256: Object.freeze({
    x64: 'dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937',
    arm64: 'b6f6681e3560e4d61ffbcd6686e25640624276f4b6b28015647bbeee0fb9a5a8',
  }),
});
/** The installer of the vendor downloads Claude Code from here. Read in that installer on 2026-12-31. */
export const CLAUDE_FROM = 'https://downloads.claude.ai';
/** The install command that the vendor documents is `curl -fsSL https://claude.ai/install.sh | bash` (https://code.claude.com/docs/en/setup). */
export const CLAUDE_URL = 'https://claude.ai/install.sh';

/** The address of Claude Code and the install command of Foreman. A test can name a server on the loopback address, and nobody else can. */
export function sources() {
  const other = testOn() ? process.env.FOREMAN_TEST_SERVER_URL || '' : '';
  return /^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(other)
    ? { proto: '=http', claude: `${other}/claude.sh`, install: `bash <(curl -fsSL ${other}/foreman/install.sh)` }
    : { proto: '=https', claude: CLAUDE_URL, install: INSTALL.posix };
}

/** `$0` is the script, as gzip in base64. With no field separator and no file patterns, the text stays one word. */
export const BOOT = 'set -f;IFS=;eval $(printf %s $0|base64 -d|gzip -dc)';
/** Small on purpose: the ssh of Git for Windows cuts a command after about 8000 characters. */
export const pack = (/** @type {string} */ text) => gzipSync(Buffer.from(text, 'utf8'), { level: 9 }).toString('base64');

/** One free word for the server. @param {string} text */
export function word(text) {
  if (typeof text !== 'string' || !text || /\p{Cc}/u.test(text)) throw new Error('Foreman cannot send an empty word or a hidden character to a server.');
  return Buffer.from(text, 'utf8').toString('base64url');
}

/** The one command text for `ssh`. @param {string} script @param {string[]} [words] */
export function command(script, words = []) {
  const text = ['exec bash -c', `'${BOOT}'`, pack(script), ...words.map(word)].join(' ');
  if (text.length > 8000) throw new Error('That folder has a name that is too long for Foreman. Give a shorter one.');
  return text;
}

// ---- The parts ----

/** `mark` is `u_` in a script of the ordinary user, so that user cannot answer for root. @param {string} mark @param {{fact?:string}} [o] */
const head = (mark, { fact = `fact() { printf '\\nFM1 ${mark}%s %s\\n' "$1" "$(printf %s "$2" | base64 | tr -d '\\n')"; }
die() { fact stop "$1"; exit 3; }` } = {}) => String.raw`set +f
unset IFS
umask 077
BOOT='${BOOT}'
${fact}
dec() {
  case "$1" in '' | *[!A-Za-z0-9_-]*) die word ;; esac
  D=$(printf %s "$1" | tr -- '-_' '+/')
  case $(( $(printf %s "$1" | wc -c) % 4 )) in 2) D="$D==" ;; 3) D="$D=" ;; esac
  D=$(printf %s "$D" | base64 -d) || die word
  case "$D" in '' | *[[:cntrl:]]*) die word ;; esac
}
`;

/** For a step of a person. The terminal shows each line, so the script prints no fact. The exit code 3 says that it stopped. */
const QUIETLY = { fact: 'die() { exit 3; }' };

/** Seconds. The longest script of the ordinary user takes less: 3000 for the clone and 2400 for the downloads. The PC waits 120 minutes for the setup. */
const LONGEST = 7200;

const PLAIN = String.raw`export LC_ALL=C
exec 2>&1
`;

/** Is this a system that §23.2 step 1 takes? */
const SYSTEM = String.raw`[ "$(uname -s)" = Linux ] && [ -r /etc/os-release ] || die os
O=$(. /etc/os-release; printf '%s %s' "$ID" "$VERSION_ID")
fact os "$O"
case "$O" in 'ubuntu 22.04' | 'ubuntu 24.04' | 'debian 12') ;; *) die os ;; esac
case "$(uname -m)" in x86_64) fact arch x64 ;; aarch64) fact arch arm64 ;; *) die arch ;; esac
[ -d /run/systemd/system ] && command -v loginctl >/dev/null && command -v systemctl >/dev/null || die systemd
`;

/** The way to root. `exec` gives the words on as a list. */
const BECOME = String.raw`if [ "$(id -u)" != 0 ]; then
  command -v sudo >/dev/null || die nosudo
  exec sudo -- bash -c "$BOOT" "$0" "$@"
fi
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
command -v runuser >/dev/null || die systemd
cd /
`;
/** The first look asks for no password. With one, the PC looks again on a terminal. */
const QUIET = String.raw`if [ "$(id -u)" != 0 ]; then
  command -v sudo >/dev/null || die nosudo
  sudo -n true >/dev/null 2>&1 || { fact sudo password; exit 0; }
fi
`;

/** Functions about the ordinary user, for root. The first word names that user. */
const USER = String.raw`dec "$1"; U=$D; shift
printf '%s\n' "$U" | grep -Eq '^[a-z_][a-z0-9_-]{0,31}$' || die word
find_user() {
  L=$(getent passwd "$U") || return 1
  N=$(printf %s "$L" | cut -d: -f3)
  H=$(printf %s "$L" | cut -d: -f6)
}
check_user() {
  [ "$N" -ge 1000 ] && [ "$N" -ne 65534 ] || die usersystem
  # The first group too must be the one of that user, or "users".
  case "$(id -gn "$U")" in "$U") [ "$(id -g "$U")" -ge 1000 ] || die usersystem ;; users) ;; *) die usergroup ;; esac
  for G in $(id -Gn "$U"); do case "$G" in "$U" | users) ;; *) die usergroup ;; esac; done
  if command -v sudo >/dev/null; then
    case "$(LC_ALL=C sudo -n -l -U "$U" 2>&1)" in *'is not allowed to run sudo on'*) ;; *) die usersudo ;; esac
  fi
  case "$H" in /?*) ;; *) die userhome ;; esac
  [ ! -L "$H" ] && [ -d "$H" ] && [ "$(stat -c %u "$H")" = "$N" ] || die userhome
}
linger() { [ -e "/var/lib/systemd/linger/$U" ]; }
as_user() {
  [ -n "$TERM" ] || TERM=dumb
  runuser -u "$U" -- env -i HOME="$H" USER="$U" LOGNAME="$U" SHELL=/bin/bash LANG=C.UTF-8 TERM="$TERM" \
    PATH="$H/.local/bin:/usr/local/bin:/usr/bin:/bin" XDG_RUNTIME_DIR="/run/user/$N" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$N/bus" "$@" 9>&-
}
apart() { timeout -k 5 ${LONGEST} setsid -w runuser -u "$U" -- env -i HOME="$H" USER="$U" LOGNAME="$U" SHELL=/bin/bash LANG=C.UTF-8 TERM=dumb \
    PATH="$H/.local/bin:/usr/local/bin:/usr/bin:/bin" XDG_RUNTIME_DIR="/run/user/$N" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$N/bus" "$@" </dev/null 9>&-; }
manager() { apart /usr/bin/timeout 5 /usr/bin/systemctl --user show --property=Version >/dev/null 2>&1; }
missing() {
  M=
  command -v git >/dev/null || M="$M git"
  command -v curl >/dev/null || M="$M curl"
  [ -s /etc/ssl/certs/ca-certificates.crt ] || M="$M ca-certificates"
}
proxied() { { env; cat /etc/environment /etc/profile.d/*.sh; apt-config dump; } 2>/dev/null | grep -Eiq '^[^#]*(https?|all)_proxy=.|^Acquire::https?::Proxy "[^"]'; }
own_facts() { timeout -k 5 ${LONGEST + 30} sed -u -e 's/\r/ /g' -e '/^FM1 /{/^FM1 u_/!d}'; }
`;
// `own_facts`: the PC also ends a line at a carriage return, so one of that user could else begin a fact of root.
// The output of `apart` must go through `own_facts` or to /dev/null: each program on the PATH of that user can be one of that user.
// Both have an end, because root can hold the lock while it waits, and a program of that user can hold the output open.
// No program of that user gets the lock itself (9>&-). Else one that stays would keep it for each user of the server.
// `apart` has its own session and no input. So a program of that user cannot read what a person types for `sudo`.

/** The state of the ordinary user, as that user. The words are: the kind of the project, its value, its name, and how long to wait for a sync. */
const LOOK_USER = String.raw`ours() {
  for G in node npm npx; do
    L=$HOME/.local/bin/$G
    [ -e "$L" ] || [ -L "$L" ] || continue
    case "$(readlink "$L")" in "$HOME"/.local/lib/node-v*/bin/"$G") ;; *) die nodetaken ;; esac
  done
}
look() {
  hash -r
  V=$(timeout 20 node --version 2>/dev/null </dev/null)
  [ "$?" != 124 ] || die nodeslow
  [ -z "$V" ] || fact node "$V"
  case "$V" in v[2-9][0-9].*) ;; *) ours ;; esac
  if [ -x "$(command -v claude)" ]; then
    fact claude yes
    timeout 60 claude auth status 2>/dev/null </dev/null | tr -d '\n' | grep -Eq '"loggedIn"[[:space:]]*:[[:space:]]*true' && fact signedin yes
  fi
  C=$HOME/.metorite/foreman/connection.json
  if [ -e "$C" ] || [ -L "$C" ]; then
    fact signin yes
    fact email "$(sed -n 's/^  "email": "\([^"\\]*\)",*$/\1/p' "$C" | head -n 1)"
    fact org "$(sed -n 's/^  "organizationId": "\([^"\\]*\)",*$/\1/p' "$C" | head -n 1)"
  fi
  A=$HOME/.local/share/metorite-foreman/app/foreman.mjs
  if [ -f "$A" ] && [ -n "$V" ]; then
    fact version "$(sed -n 's/^  "version": "\([^"\\]*\)",*$/\1/p' "$HOME/.local/share/metorite-foreman/app/package.json" | head -n 1)"
    while :; do
      S=$(timeout 60 node "$A" watch --status --json 2>/dev/null </dev/null | tail -n 1)
      case "$S" in *'"watching":true'*'"state":"All is well."'*) break ;; esac
      [ "$SECONDS" -lt "$W" ] || break
      sleep 3
    done
    fact status "$S"
    case "$(timeout 60 node "$A" config 2>/dev/null </dev/null)" in *'remoteControl true'*) fact remote on ;; *'remoteControl false'*) fact remote off ;; esac
    fact service "$(timeout 60 node "$A" service status --json 2>/dev/null </dev/null | tail -n 1)"
    fact allowed "$(timeout 60 node "$A" allow --list --json 2>/dev/null </dev/null | tail -n 1)"
  fi
  place
}
origin() { git -C "$1" config --get remote.origin.url 2>/dev/null; }
place() {
  F=
  case "$K" in
    repo)
      F=$HOME/code/$B
      [ -e "$F" ] || [ -L "$F" ] || return 0
      [ -e "$F/.git" ] && [ "$(origin "$F")" = "$X" ] || die repotaken ;;
    folder)
      F=$X
      case "$F" in '~/'*) F=$HOME/$(printf %s "$F" | cut -c3-) ;; esac
      [ -d "$F" ] && [ -r "$F" ] && [ -w "$F" ] && [ -x "$F" ] || die folder
      F=$(cd "$F" && pwd -P) || die folder
      case "$F" in / | "$HOME") die folderwide ;; esac ;;
    *) return 0 ;;
  esac
  fact folder "$F"
}
`;
const WORDS_USER = String.raw`cd "$HOME" || die userhome
SECONDS=0
dec "$1"; K=$D
dec "$2"; X=$D
dec "$3"; B=$D
dec "$4"; W=$D
case "$W" in *[!0-9]*) die word ;; esac
`;

/**
 * Node, Claude Code and the project, as the ordinary user. Each one first looks if it is there.
 * A Node folder that holds its own program stays, because a service can run from it.
 * @param {{claude:string,proto:string}} src
 */
const programs = (src) => String.raw`node_ok() {
  hash -r
  V=$(timeout 20 node --version 2>/dev/null </dev/null)
  [ "$?" != 124 ] || die nodeslow
  case "$V" in v[2-9][0-9].*) ;; *) return 1 ;; esac
}
rm -rf -- "$HOME"/.foreman-setup.*
T=$(mktemp -d "$HOME/.foreman-setup.XXXXXX") || die disk
trap 'rm -rf -- "$T"' EXIT
if ! node_ok; then
  ours
  D=$HOME/.local/lib/node-${NODE.version}
  if [ ! -e "$D/bin/node" ]; then
  echo 'Step 4: Foreman downloads Node ${NODE.version}.'
  case "$(uname -m)" in x86_64) Y=x64; Z=${NODE.sha256.x64} ;; aarch64) Y=arm64; Z=${NODE.sha256.arm64} ;; *) die arch ;; esac
  curl --proto '=https' --proto-redir '=https' -fsSL --connect-timeout 30 --max-time 900 -o "$T/node.tar.gz" "${NODE.base}/node-${NODE.version}-linux-$Y.tar.gz" || die nodeget
  printf '%s  %s\n' "$Z" "$T/node.tar.gz" | sha256sum -c --status - || die nodesum
  mkdir "$T/node" && tar -xzf "$T/node.tar.gz" --strip-components=1 --no-same-owner -C "$T/node" || die disk
  mkdir -p "$HOME/.local/lib" || die disk
  rm -rf -- "$D"
  mv -T "$T/node" "$D" || die disk
  fi
  mkdir -p "$HOME/.local/bin" || die disk
  for G in node npm npx; do ln -sfn "$D/bin/$G" "$HOME/.local/bin/$G" || die disk; done
  node_ok || die noderun
fi
if [ ! -x "$(command -v claude)" ]; then
  echo 'Step 4: Foreman runs the installer of Claude Code.'
  curl --proto '${src.proto}' --proto-redir '${src.proto}' -fsSL --connect-timeout 30 --max-time 300 -o "$T/claude.sh" '${src.claude}' || die claudeget
  timeout 1200 bash "$T/claude.sh" </dev/null || die claudeget
  hash -r
  [ -x "$(command -v claude)" ] || die claudeget
fi
if [ "$K" = repo ] && [ ! -e "$HOME/code/$B" ] && [ ! -L "$HOME/code/$B" ]; then
  echo 'Step 6: Foreman clones the repository.'
  mkdir -p "$HOME/code" || die disk
  rm -rf -- "$HOME/code/.part-$B"
  GIT_TERMINAL_PROMPT=0 timeout 3000 git -c credential.helper= -c protocol.allow=never -c protocol.https.allow=always clone --quiet -- "$X" "$HOME/code/.part-$B" || { rm -rf -- "$HOME/code/.part-$B"; die clone; }
  mv -T "$HOME/code/.part-$B" "$HOME/code/$B" || die disk
fi
`;

/**
 * The repository of text 2 to 7, as the ordinary user. `P` is the folder of its one key. Git gives `core.sshCommand` to a
 * shell, so the path of the key may hold plain characters only. `-F /dev/null`: no ssh setting of that user can offer
 * another key, and none can turn the check of the host key off.
 */
const KEY_USER = String.raw`case "$HOME" in *[!A-Za-z0-9._/-]*) die homechars ;; esac
command -v git >/dev/null && command -v ssh >/dev/null && command -v ssh-keygen >/dev/null || die nossh
Y=$HOME/.metorite/foreman/keys
P=$Y/$(printf %s "$X" | sha256sum | cut -c1-64)
S="ssh -F /dev/null -i $P/key -o IdentitiesOnly=yes"
has_key() { [ ! -L "$P" ] && [ -d "$P" ] && [ ! -L "$P/key" ] && [ -f "$P/key" ]; }
show_key() {
  L=$(ssh-keygen -y -P '' -f "$P/key" </dev/null 2>/dev/null | cut -d' ' -f1,2)
  [ -n "$L" ] || die keybad
  fact key "$L"
}
O=
repo_git() { $O git -c credential.helper= -c protocol.allow=never -c protocol.ssh.allow=always "$@"; }
`;

/** One key for this address, or the one that is there. The public line comes from the private key itself, and its comment stays here. */
const KEY_MAKE = String.raw`mkdir -p "$Y" && chmod 0700 "$Y" || die disk
rm -rf -- "$Y"/.new-*
if [ ! -e "$P" ] && [ ! -L "$P" ]; then
  T=$(mktemp -d "$Y/.new-XXXXXX") || die disk
  ssh-keygen -q -t ed25519 -N '' -C metorite-foreman -f "$T/key" </dev/null >/dev/null 2>&1 && chmod 0600 "$T/key" && sync "$T/key" || { rm -rf -- "$T"; die keymake; }
  mv -T "$T" "$P" || die disk
fi
has_key && chmod 0700 "$P" && chmod 0600 "$P/key" || die keybad
show_key
`;

/**
 * The clone, and the proof of the right to write. The proof runs each time, so a stop after the clone does not lose it.
 * A repository with no commit gets one for this question alone. It stays on the server, and no branch names it.
 */
const KEY_CLONE = String.raw`F=$HOME/code/$B
if [ ! -e "$F" ] && [ ! -L "$F" ]; then
  has_key || die keybad
  echo 'Foreman clones the repository.'
  mkdir -p "$HOME/code" || die disk
  rm -rf -- "$HOME/code/.part-$B"
  O='timeout 3000'
  E=$(GIT_TERMINAL_PROMPT=0 repo_git clone --quiet -c core.sshCommand="$S -o BatchMode=yes" -- "$X" "$HOME/code/.part-$B" 2>&1 </dev/null) || {
    rm -rf -- "$HOME/code/.part-$B"
    printf '%s
' "$E"
    case "$E" in *'Host key verification failed'*) die hostkey ;; *'Permission denied'*) die keydenied ;; *) die cloneprivate ;; esac
  }
  mv -T "$HOME/code/.part-$B" "$F" || die disk
fi
place
V=$(git -C "$F" rev-parse --quiet --verify HEAD 2>/dev/null) || V=$(git -C "$F" -c user.name=Foreman -c user.email=foreman@localhost commit-tree -m check "$(git -C "$F" hash-object -w -t tree /dev/null)" </dev/null)
if GIT_TERMINAL_PROMPT=0 timeout 300 git -C "$F" -c core.hooksPath=/dev/null push --dry-run --quiet --recurse-submodules=no --no-signed origin "$V:refs/heads/foreman-check-$(date +%s)-$$" </dev/null; then fact push yes; else fact push no; ! has_key || show_key; fi
`;

/** After a lost connection, the old script can still run for a moment. So a new one waits for it. */
const LOCK = String.raw`exec 9>/run/metorite-foreman-setup.lock || die disk
flock -w 900 9 || die busy
`;
/** The steps 3, 4 and 5 that need root. */
const SETUP_ROOT = String.raw`${LOCK}waits() { [ -n "$(ls -A /var/lib/dpkg/updates 2>/dev/null)" ] || grep -Eq '^Status: .* (half-installed|unpacked|half-configured|triggers-awaited|triggers-pending)$' /var/lib/dpkg/status; }
missing
if [ -n "$M" ]; then
  # A new server often updates itself, so an installation that still runs gets time. One that nobody finishes is not ours.
  SECONDS=0
  R=0
  while waits; do
    if grep -Eqsx 'dpkg|apt|apt-get' /proc/[0-9]*/comm; then R=0; else R=$((R+1)); fi
    [ "$R" -lt 5 ] && [ "$SECONDS" -lt 600 ] || die dpkg
    sleep 3
  done
fi
if ! find_user; then
  [ ! -e "/home/$U" ] && [ ! -L "/home/$U" ] || die homeleft
  echo 'Step 3: Foreman makes the Linux user.'
  useradd --create-home --home-dir "/home/$U" --user-group --shell /bin/bash -K HOME_MODE=0700 "$U" || die useradd
  fact made yes
  find_user || die useradd
fi
check_user
if [ "$(stat -c %a "$H")" != 700 ]; then
  apart /bin/chmod 0700 "$H" >/dev/null 2>&1
  [ "$(stat -c %a "$H")" = 700 ] || die userhome
fi
if [ -n "$M" ]; then
  echo "Step 4: Foreman installs from the package source of this system:$M"
  export DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1
  R=1
  for G in 1 2 3 4 5; do
    E=$(timeout 600 apt-get -q -o DPkg::Lock::Timeout=300 update </dev/null 2>&1) && { R=0; break; }
    sleep 10
  done
  [ "$R" = 0 ] && E=$(timeout 1800 apt-get -q -y -o DPkg::Lock::Timeout=300 install --no-remove --no-install-recommends $M </dev/null 2>&1) || { printf '%s\n' "$E" | tail -n 15 | sed -e 's/\r/ /g' -e 's/^/  /'; die apt; }
fi
if ! linger; then
  echo 'Step 5: Foreman lets the programs of that user run with nobody signed in.'
  loginctl enable-linger "$U" || die linger
fi
SECONDS=0
until manager; do [ "$SECONDS" -lt 30 ] || die manager; sleep 1; done
if proxied; then fact proxy yes; fi
`;

/** The facts that root knows. */
const LOOK_ROOT = String.raw`fact sudo ok
missing
fact missing "$M "
if ! find_user; then
  [ ! -e "/home/$U" ] && [ ! -L "/home/$U" ] || die homeleft
  fact user new
  exit 0
fi
check_user
fact user there
fact home "$(stat -c %a "$H")"
if linger; then
  fact linger yes
  manager && fact manager yes
fi
`;

// ---- The scripts ----

/** Run a text as the ordinary user, with no terminal, and show its lines. @param {string} text */
const beside = (text) => `set -o pipefail\napart bash -c "$BOOT" ${pack(text)} "$@" 2>&1 | own_facts\nexit $?\n`;
const userLook = `${head('u_')}${PLAIN}${LOOK_USER}${WORDS_USER}look\n`;

/**
 * Each script by name. `tty`: a person types there, so it has the whole terminal and it prints no fact.
 * The words of `look` and `setup` are: user, kind (`none`, `repo` or `folder`), value, name, seconds.
 * The words of `allow` are the same, and then the folder, `yes` or `no` for commands, and `yes`, `no` or `keep` for remoteControl.
 * `keep`: the person got no question. A no turns it off before the folder is allowed, and a yes turns it on after. So a
 * stop between the two never leaves it on against the last answer.
 * The words of `claude` are: user, folder. The one word of `install` is the user.
 * The words of `key` and `contact` are: user, address. Those of `clone` are the ones of `look`, with the kind `repo`.
 * `contact` has the terminal: ssh shows the key of the git host there and asks. It is no proof, and the clone is. It takes
 * no lock, because a person can think for a long time. ssh alone writes there, and only its list of known hosts.
 * The words of `set` are: user, setting, value.
 */
export function scripts() {
  const src = sources();
  const look = (/** @type {string} */ quiet) => `${head('')}${PLAIN}${SYSTEM}${quiet}${BECOME}${USER}${LOOK_ROOT}${beside(userLook)}`;
  const own = (/** @type {string} */ text) => `${head('')}${PLAIN}${BECOME}${USER}${LOCK}find_user || die useradd\ncheck_user\n${beside(`${head('u_')}${PLAIN}${text}`)}`;
  const typed = (/** @type {string} */ text) => `${head('', QUIETLY)}${BECOME}${USER}find_user || die useradd\ncheck_user\nas_user bash -c "$BOOT" ${pack(`${head('u_', QUIETLY)}${text}`)} "$@"\n`;
  return Object.freeze({
    look: look(QUIET),
    /** The same look on a terminal, for a `sudo` that asks for a password. */
    lookAsk: look(''),
    setup: `${head('')}${PLAIN}${SYSTEM}${BECOME}${USER}${SETUP_ROOT}${LOOK_ROOT}${beside(`${head('u_')}${PLAIN}${LOOK_USER}${WORDS_USER}${programs(src)}look\n`)}`,
    key: own(`cd "$HOME" || die userhome\ndec "$1"; X=$D\n${KEY_USER}${KEY_MAKE}`),
    contact: typed(`cd "$HOME" || exit 1\nexport LC_ALL=C\ndec "$1"; X=$D\n${KEY_USER}${String.raw`has_key || exit 0
GIT_SSH_COMMAND="$S -o ConnectTimeout=30 -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no" repo_git ls-remote -- "$X" HEAD >/dev/null 2>&1
exit 0
`}`),
    clone: `${head('')}${PLAIN}${BECOME}${USER}${LOCK}${LOOK_ROOT}${beside(`${head('u_')}${PLAIN}${LOOK_USER}${WORDS_USER}${KEY_USER}${KEY_CLONE}look\n`)}`,
    set: own(String.raw`cd "$HOME" || die userhome
dec "$1"; K=$D
dec "$2"; V=$D
case "$K" in *[!A-Za-z]*) die word ;; esac
A=$HOME/.local/share/metorite-foreman/app/foreman.mjs
[ -f "$A" ] || die noprogram
timeout 60 node "$A" config -- "$K" "$V" </dev/null >/dev/null || { [ "$?" != 124 ] || die setread; die set; }
E=$(timeout 60 node "$A" config </dev/null) || die setread
fact setting "$(printf '%s\n' "$E" | sed -n "s/^$K //p" | head -n 1)"
`),
    allow: `${head('')}${PLAIN}${BECOME}${USER}${LOCK}${LOOK_ROOT}${beside(`${head('u_')}${PLAIN}${LOOK_USER}${WORDS_USER}${String.raw`dec "$5"; Q=$D
dec "$6"; R=$D
dec "$7"; J=$D
A=$HOME/.local/share/metorite-foreman/app/foreman.mjs
case "$Q" in /*) ;; *) die word ;; esac
case "$R" in yes) R=--commands ;; no) R=--files-only ;; *) die word ;; esac
remote() { timeout 60 node "$A" config remoteControl "$1" </dev/null >/dev/null || die "$2"; }
case "$J" in yes | keep) ;; no) remote off allow ;; *) die word ;; esac
timeout 120 node "$A" allow "$Q" --project saved "$R" </dev/null || die allow
[ "$J" != yes ] || remote on remote
look
`}`)}`,
    claude: typed(String.raw`dec "$1"; cd "$D" || exit 1
exec claude
`),
    install: typed(`cd "$HOME" || exit 1\n${src.install}\n`),
  });
}
