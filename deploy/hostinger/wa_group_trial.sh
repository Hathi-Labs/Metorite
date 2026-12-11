#!/usr/bin/env bash
# The owner's commands for the listen-only WhatsApp group trial (FO-70a).
# Spec: project-docs/specs/front_office_apps.md section 2.7, TR1 to TR10.
# apps/services/wa_group_trial/README.md holds the rules of the service.
#
# ⚠️ Only a person runs this file, on the production box, with sudo. No deploy
# script calls it (tests/unit/test_wa_trial_isolation.py). The pairing and the
# first start are owner acts (TR10).
#
#   sudo bash deploy/hostinger/wa_group_trial.sh pair     # install, then show a QR code
#   sudo bash deploy/hostinger/wa_group_trial.sh groups   # list the groups on the screen
#   sudo bash deploy/hostinger/wa_group_trial.sh start    # start the service
#   sudo bash deploy/hostinger/wa_group_trial.sh stop     # stop the service
#   sudo bash deploy/hostinger/wa_group_trial.sh status   # is it running, and its counts
#   sudo bash deploy/hostinger/wa_group_trial.sh resume <group id>
#   sudo bash deploy/hostinger/wa_group_trial.sh install  # only the install
#
# No command prints a secret, a key, a message, a name or a phone. `groups`
# prints the group names on the screen, and that is its purpose.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/acb/app}"
GO_IMAGE="golang:1.26.12"
UNIT="acb-wa-group-trial"
USER_NAME="acb-wa-trial"
BIN_DIR="/usr/local/lib/acb-wa-group-trial"
BIN="$BIN_DIR/wa_group_trial"
ETC="/etc/acb-wa-group-trial"
STATE="/var/lib/acb-wa-group-trial"
# The gateway holds the same secret, and WA_GROUP_TRIAL_ORG. Empty is off (TR5).
APP_ENV="$APP_DIR/.env"

die() { echo "wa_group_trial: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run it with sudo"

# install builds the binary from the checkout, and makes the user, the folder,
# the key and the env file. It keeps a key and a secret that exist, so a second
# install never breaks a pairing. It starts nothing.
install_trial() {
  [ -f "$APP_DIR/apps/services/wa_group_trial/go.mod" ] || die "no service in $APP_DIR"
  command -v docker >/dev/null || die "docker is missing"
  local build
  build="$(mktemp -d)"
  docker run --rm -v "$APP_DIR/apps/services/wa_group_trial:/src:ro" -v "$build:/out" -w /src \
    -e CGO_ENABLED=0 "$GO_IMAGE" go build -trimpath -o /out/wa_group_trial . \
    || { rm -rf "$build"; die "the build failed"; }
  install -d -o root -g root -m 0755 "$BIN_DIR"
  install -o root -g root -m 0755 "$build/wa_group_trial" "$BIN"
  rm -rf "$build"

  id "$USER_NAME" >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin --no-create-home "$USER_NAME"
  install -d -o root -g root -m 0700 "$ETC"
  if [ ! -s "$ETC/store.key" ]; then
    (umask 077 && openssl rand -hex 64 > "$ETC/store.key")
  fi
  chmod 0600 "$ETC/store.key"
  if [ ! -s "$ETC/env" ]; then
    (umask 077 && printf 'WA_GROUP_TRIAL_GATEWAY=http://127.0.0.1:8080\nWA_GROUP_TRIAL_SECRET=%s\n' \
      "$(openssl rand -hex 32)" > "$ETC/env")
  fi
  chmod 0600 "$ETC/env"
  # The gateway gets the same secret, and the org setting EMPTY: the door stays
  # closed until the owner sets the org (TR1, TR5).
  if [ -f "$APP_ENV" ] && ! grep -q '^WA_GROUP_TRIAL_SECRET=' "$APP_ENV"; then
    local secret
    secret="$(sed -n 's/^WA_GROUP_TRIAL_SECRET=//p' "$ETC/env")"
    printf '\n# FO-70a: the WhatsApp group trial. Empty org = the door is closed.\nWA_GROUP_TRIAL_ORG=\nWA_GROUP_TRIAL_SECRET=%s\n' \
      "$secret" >> "$APP_ENV"
  fi
  [ -f "/etc/systemd/system/$UNIT.service" ] || install -m 0644 "$APP_DIR/deploy/hostinger/$UNIT.service" "/etc/systemd/system/$UNIT.service"
  systemctl daemon-reload
  echo "installed. Nothing runs yet."
}

# on_screen runs one command of the service in this terminal, as its own user,
# with the same files as the unit.
on_screen() {
  systemctl is-active --quiet "$UNIT" && die "stop the service first: sudo bash $0 stop"
  systemd-run --pty --collect --wait --quiet --unit="acb-wa-$1" \
    -p User="$USER_NAME" -p StateDirectory=acb-wa-group-trial -p StateDirectoryMode=0700 \
    -p EnvironmentFile="$ETC/env" -p LoadCredential=store-key:"$ETC/store.key" \
    -p MemorySwapMax=0 -p LimitCORE=0 \
    -E WA_GROUP_TRIAL_KEY_FILE="/run/credentials/acb-wa-$1.service/store-key" \
    "$BIN" "$@"
}

# The door must be open first. With it closed the gateway answers 404, and the
# service then drops each message for good.
door_open() {
  [ -f "$APP_ENV" ] && grep -q '^WA_GROUP_TRIAL_ORG=..*' "$APP_ENV"
}

case "${1:-}" in
  install) install_trial ;;
  pair)
    install_trial
    on_screen pair ;;
  groups) on_screen groups ;;
  resume)
    [ -n "${2:-}" ] || die "name the group: sudo bash $0 resume <group id>"
    on_screen resume "$2" ;;
  start)
    [ -x "$BIN" ] || die "not installed: sudo bash $0 pair"
    [ -s "$STATE/session.db" ] || die "no phone is paired: sudo bash $0 pair"
    door_open || die "the gateway door is closed: WA_GROUP_TRIAL_ORG is empty in $APP_ENV"
    systemctl start "$UNIT"
    sleep 5
    systemctl is-active --quiet "$UNIT" || die "it did not start: journalctl -u $UNIT -n 20"
    echo "started. It starts again after a reboot only if you run: sudo systemctl enable $UNIT" ;;
  stop)
    systemctl stop "$UNIT"
    echo "stopped." ;;
  status)
    systemctl is-active "$UNIT" || true
    # The state file holds counts and short codes only (state.go).
    [ -f "$STATE/state.json" ] && cat "$STATE/state.json" ;;
  *) sed -n '2,19p' "$0"; exit 2 ;;
esac
