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
go_image="golang:1.26.12"
unit="acb-wa-group-trial"
user_name="acb-wa-trial"
bin_dir="/usr/local/lib/acb-wa-group-trial"
bin="$bin_dir/wa_group_trial"
etc="/etc/acb-wa-group-trial"
state="/var/lib/acb-wa-group-trial"
# The gateway holds the same secret, and WA_GROUP_TRIAL_ORG. Empty is off (TR5).
app_env="$APP_DIR/.env"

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
    -e CGO_ENABLED=0 "$go_image" go build -trimpath -o /out/wa_group_trial . \
    || { rm -rf "$build"; die "the build failed"; }
  install -d -o root -g root -m 0755 "$bin_dir"
  install -o root -g root -m 0755 "$build/wa_group_trial" "$bin"
  rm -rf "$build"

  id "$user_name" >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin --no-create-home "$user_name"
  install -d -o root -g root -m 0700 "$etc"
  if [ ! -s "$etc/store.key" ]; then
    (umask 077 && openssl rand -hex 64 > "$etc/store.key")
  fi
  chmod 0600 "$etc/store.key"
  if [ ! -s "$etc/env" ]; then
    (umask 077 && printf 'WA_GROUP_TRIAL_GATEWAY=http://127.0.0.1:8080\nWA_GROUP_TRIAL_SECRET=%s\n' \
      "$(openssl rand -hex 32)" > "$etc/env")
  fi
  chmod 0600 "$etc/env"
  # The gateway gets the same secret, and the org setting EMPTY: the door stays
  # closed until the owner sets the org (TR1, TR5).
  if [ -f "$app_env" ] && ! grep -q '^WA_GROUP_TRIAL_SECRET=' "$app_env"; then
    local secret
    secret="$(sed -n 's/^WA_GROUP_TRIAL_SECRET=//p' "$etc/env")"
    printf '\n# FO-70a: the WhatsApp group trial. Empty org = the door is closed.\nWA_GROUP_TRIAL_ORG=\nWA_GROUP_TRIAL_SECRET=%s\n' \
      "$secret" >> "$app_env"
  fi
  [ -f "/etc/systemd/system/$unit.service" ] || install -m 0644 "$APP_DIR/deploy/hostinger/$unit.service" "/etc/systemd/system/$unit.service"
  systemctl daemon-reload
  echo "installed. Nothing runs yet."
}

# on_screen runs one command of the service in this terminal, as its own user,
# with the same files as the unit.
on_screen() {
  systemctl is-active --quiet "$unit" && die "stop the service first: sudo bash $0 stop"
  systemd-run --pty --collect --wait --quiet --unit="acb-wa-$1" \
    -p User="$user_name" -p StateDirectory=acb-wa-group-trial -p StateDirectoryMode=0700 \
    -p EnvironmentFile="$etc/env" -p LoadCredential=store-key:"$etc/store.key" \
    -p MemorySwapMax=0 -p LimitCORE=0 \
    -E WA_GROUP_TRIAL_KEY_FILE="/run/credentials/acb-wa-$1.service/store-key" \
    "$bin" "$@"
}

# The door must be open first. With it closed the gateway answers 404, and the
# service then drops each message for good.
door_open() {
  [ -f "$app_env" ] && grep -q '^WA_GROUP_TRIAL_ORG=..*' "$app_env"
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
    [ -x "$bin" ] || die "not installed: sudo bash $0 pair"
    [ -s "$state/session.db" ] || die "no phone is paired: sudo bash $0 pair"
    door_open || die "the gateway door is closed: WA_GROUP_TRIAL_ORG is empty in $app_env"
    systemctl start "$unit"
    sleep 5
    systemctl is-active --quiet "$unit" || die "it did not start: journalctl -u $unit -n 20"
    echo "started. It starts again after a reboot only if you run: sudo systemctl enable $unit" ;;
  stop)
    systemctl stop "$unit"
    echo "stopped." ;;
  status)
    systemctl is-active "$unit" || true
    # The state file holds counts and short codes only (state.go).
    [ -f "$state/state.json" ] && cat "$state/state.json" ;;
  *) sed -n '2,19p' "$0"; exit 2 ;;
esac
