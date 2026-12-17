#!/usr/bin/env bash
# The commands of the WhatsApp link service: one linked device for each org
# (D272). Spec: project-docs/specs/team_chats.md section 7.12.
# apps/services/wa_group_trial/README.md holds the rules of the service.
#
# The pairing is in the app (Team chats, Connect WhatsApp). No command here
# shows a QR code or a group. The owner runs install, adopt and the first
# `systemctl enable --now` once (TR10). After that, each release runs
# `release` from scripts/vps_apply.sh.
#
#   sudo bash deploy/hostinger/wa_group_trial.sh install   # build, user, key, env file. Starts nothing
#   sudo bash deploy/hostinger/wa_group_trial.sh files     # the key and the env file only. No build
#   sudo bash deploy/hostinger/wa_group_trial.sh adopt <org id>   # move the old device, after a backup
#   sudo bash deploy/hostinger/wa_group_trial.sh resume <org id> <group id>
#   sudo bash deploy/hostinger/wa_group_trial.sh start     # start it once, with no enable
#   sudo bash deploy/hostinger/wa_group_trial.sh stop
#   sudo bash deploy/hostinger/wa_group_trial.sh status    # is it running, and the counts of each device
#   sudo bash deploy/hostinger/wa_group_trial.sh release   # the release: only when the unit is enabled
#
# No command prints a secret, a key, a message, a name or a phone.
#
# Three settings, for a host that is not the Hostinger box:
#   APP_DIR          the checkout that holds the service and the unit file.
#                    Give a clone that root owns, where one exists.
#   WA_APP_ENV       the app env file that gets the secret line once. The
#                    default is $APP_DIR/.env. `none` writes no line: a host
#                    whose own render writes the line at each render.
#   WA_UNIT_DROPINS  a folder of drop-ins (*.conf) for the unit. Empty (the
#                    default) leaves the drop-in folder as it is. A folder
#                    makes the drop-in folder hold its files and no others.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/acb/app}"
go_image="golang:1.26.12"
unit="acb-wa-group-trial"
user_name="acb-wa-trial"
bin_dir="/usr/local/lib/acb-wa-group-trial"
bin="$bin_dir/wa_group_trial"
etc="/etc/acb-wa-group-trial"
state="/var/lib/acb-wa-group-trial"
backups="/var/backups"
# The gateway holds the same secret. It reads it from the app env.
app_env="${WA_APP_ENV:-$APP_DIR/.env}"
dropins="${WA_UNIT_DROPINS:-}"
org_shape='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'

die() { echo "wa_group_trial: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run it with sudo"

# build_binary builds the service from the checkout in the Go image, and puts
# the binary where root owns it, outside the checkout that acb can write.
build_binary() {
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
}

# install_unit puts the unit file of this checkout in place, and the drop-ins
# of WA_UNIT_DROPINS when it names a folder.
install_unit() {
  if ! cmp -s "$APP_DIR/deploy/hostinger/$unit.service" "/etc/systemd/system/$unit.service"; then
    install -m 0644 "$APP_DIR/deploy/hostinger/$unit.service" "/etc/systemd/system/$unit.service"
  fi
  if [ -n "$dropins" ]; then
    [ -d "$dropins" ] || die "no drop-in folder $dropins"
    rm -rf -- "/etc/systemd/system/$unit.service.d"
    install -d -m 0755 "/etc/systemd/system/$unit.service.d"
    local c
    for c in "$dropins"/*.conf; do
      [ -f "$c" ] && install -m 0644 "$c" "/etc/systemd/system/$unit.service.d/"
    done
  fi
  systemctl daemon-reload
}

# make_files makes the folder, the store key and the env file. It keeps a key
# and a secret that exist, so a second run never breaks a pairing.
make_files() {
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
}

# install builds the binary, and makes the user, the folder, the key and the
# env file. It keeps a key and a secret that exist, so a second install never
# breaks a pairing. It starts nothing.
install_trial() {
  build_binary
  id "$user_name" >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin --no-create-home "$user_name"
  make_files
  # The gateway gets the same secret. The flag TEAM_CHATS_CONNECT_ORGS opens
  # the door, and it stays an owner act (team_chats.md section 10).
  if [ "$app_env" != none ] && [ -f "$app_env" ] && ! grep -q '^WA_GROUP_TRIAL_SECRET=' "$app_env"; then
    local secret
    secret="$(sed -n 's/^WA_GROUP_TRIAL_SECRET=//p' "$etc/env")"
    printf '\n# TC-WA: the WhatsApp link service. The same secret as /etc/acb-wa-group-trial/env.\nWA_GROUP_TRIAL_SECRET=%s\n' \
      "$secret" >> "$app_env"
  fi
  install_unit
  echo "installed. Nothing runs yet."
}

# as_service runs one command of the service as its own user, with the same
# files as the unit. The unit must be stopped. The service also takes the lock
# of the state folder, so a second copy refuses.
as_service() {
  systemctl is-active --quiet "$unit" && die "stop the service first: sudo bash $0 stop"
  systemd-run --pipe --collect --wait --quiet --unit="acb-wa-$1" \
    -p User="$user_name" -p StateDirectory=acb-wa-group-trial -p StateDirectoryMode=0700 \
    -p EnvironmentFile="$etc/env" -p LoadCredential=store-key:"$etc/store.key" \
    -p MemorySwapMax=0 -p LimitCORE=0 \
    -E WA_GROUP_TRIAL_KEY_FILE="/run/credentials/acb-wa-$1.service/store-key" \
    "$bin" "$@"
}

# backup_state writes a tar of the state folder before a change of it. The
# stores in it are encrypted, and the key is not in it. It keeps the mode of
# /var/backups, and writes in a folder of its own (0700).
backup_state() {
  local own="$backups/acb-wa-group-trial" to
  [ -d "$backups" ] || mkdir -p "$backups"
  install -d -o root -g root -m 0700 "$own"
  to="$own/state-$(date -u +%Y%m%dT%H%M%SZ).tar"
  (umask 077 && tar -C "$(dirname "$state")" -cf "$to" "$(basename "$state")")
  chmod 0600 "$to"
  echo "the state folder is backed up in $to"
}

case "${1:-}" in
  install) install_trial ;;
  files) make_files ;;
  adopt)
    [[ "${2:-}" =~ $org_shape ]] || die "name the org: sudo bash $0 adopt <org id>"
    [ -x "$bin" ] || die "not installed: sudo bash $0 install"
    [ -s "$state/session.db" ] || die "there is no device of the old layout in $state"
    systemctl is-active --quiet "$unit" && die "stop the service first: sudo bash $0 stop"
    backup_state
    as_service adopt "$2" ;;
  resume)
    [[ "${2:-}" =~ $org_shape ]] && [ -n "${3:-}" ] || die "sudo bash $0 resume <org id> <group id>"
    as_service resume "$2" "$3" ;;
  start)
    [ -x "$bin" ] || die "not installed: sudo bash $0 install"
    systemctl start "$unit"
    sleep 5
    systemctl is-active --quiet "$unit" || die "it did not start: journalctl -u $unit -n 20"
    echo "started. It starts after a reboot, and after each release, only when the owner enables the unit (README.md, the first start)" ;;
  stop)
    systemctl stop "$unit"
    echo "stopped." ;;
  status)
    systemctl is-active "$unit" || true
    # Each state file holds counts and short codes only (state.go).
    for f in "$state"/devices/*/state.json; do
      [ -f "$f" ] && cat "$f"
    done ;;
  release)
    # The release of scripts/vps_apply.sh. It never enables a unit, and
    # try-restart never starts a unit that the owner stopped.
    if ! systemctl is-enabled --quiet "$unit" 2>/dev/null; then
      echo "    $unit is not enabled here: the release builds and starts nothing"
      exit 0
    fi
    build_binary
    install_unit
    if ! systemctl is-active --quiet "$unit"; then
      echo "    $unit is stopped: it stays stopped, and it takes the new binary at its next start"
      exit 0
    fi
    systemctl try-restart "$unit"
    sleep 3
    systemctl is-active --quiet "$unit" || die "it did not start: journalctl -u $unit -n 20"
    echo "    $unit is active with the binary of this commit" ;;
  *) sed -n '2,30p' "$0"; exit 2 ;;
esac
