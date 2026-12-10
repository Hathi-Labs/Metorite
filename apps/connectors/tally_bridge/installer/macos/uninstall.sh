#!/bin/bash
# Remove the connector from this Mac (CONN-3b, task 5630). Run it as yourself:
#
#   bash "/Applications/Aroh Connector.app/Contents/Resources/uninstall.sh"
#
# It runs `uninstall-macos` as you (the LaunchAgent, the Keychain key and the
# data folder), then removes the app. The removal asks for your password.
#   -a <app>   the app to remove, when this script is not inside it
#   -f         remove the app even when `uninstall-macos` fails
set -euo pipefail

usage() {
  echo "usage: uninstall.sh [-a <path of the app>] [-f]" >&2
  exit 2
}

# One function, so that bash reads the whole script before it removes the app
# that holds it.
main() {
  local app="" force=0 opt here user uid bin name brand failed_program=0
  local -a admin=() person=()
  while getopts "a:f" opt; do
    case "$opt" in
      a) app="$OPTARG" ;;
      f) force=1 ;;
      *) usage ;;
    esac
  done
  if [ -z "$app" ]; then
    here="$(cd "$(dirname "$0")" && pwd)"
    app="${here%/Contents/*}"
    [ "$app" != "$here" ] || usage
  fi
  # `rm -rf` follows a link whose path ends in a slash.
  while [[ "$app" == */ ]]; do app="${app%/}"; done
  name="$(basename "$app")"
  case "$name" in
    "Aroh Connector.app") brand="aroh" ;;
    "Metorite Connector.app") brand="metorite" ;;
    *)
      echo "Not a connector app: $app" >&2
      exit 2
      ;;
  esac
  bin="$app/Contents/MacOS/tally_bridge"
  if [ ! -d "$app" ] || [ -L "$app" ]; then
    echo "No app at $app" >&2
    exit 1
  fi

  if [ "$(id -u)" = 0 ]; then
    user="${SUDO_USER:-}"
    if [ -z "$user" ] || [ "$user" = root ]; then
      echo "Run this script as the person who uses the connector, not as root." >&2
      exit 1
    fi
    uid="$(id -u "$user")"
    if [ "$uid" = 0 ]; then
      echo "Run this script as the person who uses the connector, not as root." >&2
      exit 1
    fi
    person=(launchctl asuser "$uid" sudo -u "$user" -H)
  else
    uid="$(id -u)"
    admin=(sudo)
  fi
  ${person[@]+"${person[@]}"} "$bin" uninstall-macos || failed_program=1
  if [ "$failed_program" = 1 ]; then
    failed "$force"
    # The program did not unload its two agents, so this script does it.
    remove_agent "com.$brand.connector.menubar" "$uid" ${person[@]+"${person[@]}"}
    remove_agent "com.$brand.connector" "$uid" ${person[@]+"${person[@]}"}
  fi

  # The menu-bar program of this app only, by its full path: the one that a
  # double click started, and the one that `launchd` started.
  pkill -f "$app/Contents/MacOS/tally_bridge_tray" || true
  pkill -f "$app/Contents/MacOS/tally_bridge tray" || true
  ${admin[@]+"${admin[@]}"} rm -rf "$app"
  ${admin[@]+"${admin[@]}"} pkgutil --forget "com.$brand.connector.pkg" || true
  echo "Removed $name."
}

# remove_agent <label> <uid> [command that runs as the person...]
remove_agent() {
  local label="$1" uid="$2"
  shift 2
  "$@" launchctl bootout "gui/$uid/$label" || true
  # $HOME is the home of the person, so the inner shell reads it.
  # shellcheck disable=SC2016
  "$@" bash -c 'rm -f "$HOME/Library/LaunchAgents/$1.plist"' _ "$label" || true
}

failed() {
  if [ "$1" = 1 ]; then
    echo "uninstall-macos failed. The app is removed anyway (-f)." >&2
    return 0
  fi
  echo "uninstall-macos failed, so the app stays. To remove it anyway, add -f." >&2
  exit 1
}

main "$@"
