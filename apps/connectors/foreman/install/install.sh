# The installer of the Foreman for Linux and macOS (FORGE-8b, metorite_forge.md §14.2).
#
# The app serves it as /foreman/install.sh. `foremanInstallBuild.mjs` fills the four @@ slots, drops each
# comment line, puts the body in one function, and turns the trace off before the call. This file does not
# run by itself. It must run on bash 3.2, which macOS has.
#
# No token comes here: `foreman connect --code` asks for the setup code at its own hidden prompt.
set -eu
umask 077
stop() { printf '%s\n' "$1" >&2; exit 1; }

[ "$#" -eq 0 ] || stop 'Give nothing after this command. If you typed a token, revoke it in Metorite, because this terminal keeps what you type.'
case "$(uname -s)" in
  Linux | Darwin) ;;
  *) stop 'This command is for Linux and macOS. On Windows, use the PowerShell command.' ;;
esac
# An empty answer stops too: the check then did not run.
# Many servers start with root only, so a root with no other user gets the steps (FORGE-8f).
# The steps need the tools of a Linux with systemd, and so does the service. Alpine has neither.
case "$(uname -s) $(id -u) ${SUDO_USER:-}" in
  'Linux 0 ' | 'Linux 0 root')
    command -v useradd >/dev/null 2>&1 && command -v loginctl >/dev/null 2>&1 && stop 'Do not run this command as root or with sudo. Nothing was installed. Agents need an ordinary user. As root, run these 3 commands to make one with the name "agents":
  useradd --create-home --shell /bin/bash agents
  loginctl enable-linger agents
  su - agents
You are then the user "agents". Run these 2 commands. Run the first one again each time that you use "su - agents":
  export XDG_RUNTIME_DIR=/run/user/$(id -u)
  claude
This user needs Claude Code, Node @@NODE@@ or newer, and git. Install the ones that are not found. Sign in to Claude Code, close it, and run the install command again.' ;;
esac
case "$(id -u)" in
  '' | 0) stop 'Do not run this command as root or with sudo. Nothing was installed. Run it as an ordinary user.' ;;
esac
if ! command -v node >/dev/null 2>&1 || ! node -e 'process.exit(parseInt(process.versions.node)>=@@NODE@@?0:1)' </dev/null >/dev/null 2>&1; then
  stop 'Metorite Foreman needs Node @@NODE@@ or newer: install it from https://nodejs.org, open a new terminal, and run the command again.'
fi

boot='@@BOOT@@'
if [ -t 0 ]; then
  node --input-type=module -e "$boot" '@@URL@@' '@@SHA256@@'
elif { : </dev/tty; } 2>/dev/null; then
  node --input-type=module -e "$boot" '@@URL@@' '@@SHA256@@' </dev/tty
else
  stop 'There is no terminal to ask for the tokens. Sign in to this machine in a terminal, then run the command again.'
fi
