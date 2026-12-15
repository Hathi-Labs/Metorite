#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# A release of the Aroh VM with no downtime (AROH-REL, task 6345).
#
#   release.sh release <sha>   build <sha> beside the live release, then switch
#   release.sh rollback        switch back to the previous release
#
# `infra.sh release` and `infra.sh rollback` run it as root on the VM, over
# IAP SSH, as a transient unit, so a dropped SSH session does not stop it.
# The root clone (lib.sh SRC) is at <sha> first. It never restarts the VM.
#
# release <sha>, in order:
#   1. release_dir.sh: the folder /opt/aroh/releases/<sha>. The first run
#      adopts the old layout (release_dir.sh, ADOPT),
#   2. bootstrap.sh: the units, Caddy and the packages, as at a boot. Caddy
#      restarts only when its file changed (once, for the side ports),
#   3. render_env.sh: the env files of the NEW folder (render one),
#   4. deploy.sh, phase build, in the NEW folder: uv sync, the migrations
#      (db_init.sh), the deployment key (step 5b, render two), the two
#      Next.js builds. The live release serves the whole time. A failure
#      stops here: AROH-SWITCH state=refused, and nothing switched,
#   5. switch.sh: the candidates on the side ports (18090, 18080, 13001,
#      13002), their health check, the switch of /opt/acb/app, the restart
#      of the live units while Caddy sends to the candidates, and the stop
#      of the candidates. AROH-SWITCH is the evidence,
#   6. deploy.sh, phase after: step 7b and steps 8 to 9 (AROH-CC-KEY retire,
#      AROH-DEMO, AROH-ORG, AROH-CONSOLE, AROH-DEPLOYED, AROH-PROBE).
#
# A MIGRATION RUNS IN STEP 4, before the switch, while the OLD code serves.
# R6 (expand/contract) makes that safe. infra.sh takes the Cloud SQL backup
# first and prints AROH-BACKUP. Step 4 refuses to start without the line
# that infra.sh passes as AROH_BACKUP_ID.
#
# rollback: switch.sh with the previous folder, by the same order and the
# same health check. No build, no render and no migration. It prints
# AROH-SWITCH and AROH-DEPLOYED. The folder that leaves becomes the previous
# one, so a second rollback goes forward again.
#
# Fence: tests/unit/test_gcp_release.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# shellcheck source=deploy/gcp/switch.sh
. "$GCP_DIR/switch.sh"
require_aroh_vm

cmd="${1:-}"
case "$cmd" in release|rollback) ;; *) fail "usage: release.sh release <sha> | rollback" ;; esac

# One release at a time on this VM.
exec 9>"$AROH_RUN/release.lock"
flock -n 9 || fail "another release runs on this VM ($AROH_RUN/release.lock)"

# shellcheck disable=SC2034  # switch.sh reads the ZDR_* names
{
  ZDR_LINK="$APP_LINK"
  ZDR_RELEASES="$AROH_RELEASES"
  ZDR_PREVIOUS=/opt/aroh/previous
  ZDR_AS=as_acb
}
CAND="$AROH_RUN/cand"
CAND_UNITS=(aroh-cand-op aroh-cand-wb aroh-cand-gw aroh-cand-cc)
CAND_PROPS=()

# ── The hooks of switch.sh, on this VM ──────────────────────────────────────

# code URL: the HTTP code of URL, or 000.
code() { curl -s -o /dev/null -w '%{http_code}' -m 5 "$1" 2>/dev/null || true; }

# wait_code NAME URL SECONDS PATTERN: wait until URL answers a code that
# matches PATTERN (a bash regex). Not 0 when the time ends.
wait_code() {
  local _ c=""
  for _ in $(seq 1 "$3"); do
    c="$(code "$2")"
    if [[ "$c" =~ $4 ]]; then note "$1 answers $c on $2"; return 0; fi
    sleep 1
  done
  note "$1 did not answer on $2 in $3 s (last code ${c:-none})"
  return 1
}

# cand_env SRC DEST [SED...]: the env file of a candidate. acb reads the
# file of the release, so a symlink there gives root nothing that acb could
# not read. Each SED moves a port to its side port.
cand_env() {
  local src="$1" dest="$2"
  shift 2
  # shellcheck disable=SC2016  # $1 expands in the acb shell
  as_acb sh -c 'cat "$1"' sh "$src" | sed "$@" > "$dest" || return 1
  chmod 0600 "$dest"
}

# cand_unit NAME DIR ENVFILE CMD...: a transient unit as acb, with the
# sandbox of its live unit that matters for a few minutes. RuntimeMaxSec
# ends a candidate that a crashed release left behind.
cand_unit() {
  local name="$1" dir="$2" envf="$3"
  shift 3
  systemd-run --quiet --unit="$name" --collect \
    -p User=acb -p WorkingDirectory="$dir" -p EnvironmentFile="$envf" \
    -p NoNewPrivileges=yes -p PrivateTmp=yes -p RestrictSUIDSGID=yes \
    -p "IPAddressDeny=169.254.169.254/32 fd20:ce::254/128" \
    -p RuntimeMaxSec=1800 \
    "${CAND_PROPS[@]}" -- "$@"
}

zdr_cand_start() {
  local d="$1" p
  zdr_cand_stop
  install -d -m 0700 -o root -g root "$CAND"
  for p in 18090 18080 13001 13002; do
    ! ss -Hltn "sport = :$p" | grep -q . || { note "the side port $p is in use. Stop and look."; return 1; }
  done
  # The candidate gateway runs no timed loop: the live one runs them, and two
  # would fire each job twice. Each flag gates its loop inside the gateway
  # (gateway/main.py, WS-29). GATEWAY_PORT is the port its agents call back.
  cand_env "$d/.env" "$CAND/gw.env" -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' -e 's#^GATEWAY_PORT=.*#GATEWAY_PORT=18080#' || return 1
  printf '%s\n' EMAIL_SYNC_ENABLED=false WORKFLOW_SCHEDULER_ENABLED=false CONSOLE_BOOTSTRAP_ENABLED=false \
    MY_DAY_LOOP_ENABLED=false >> "$CAND/gw.env"
  cand_env "$d/apps/services/customer_console/.env" "$CAND/cc.env" -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' || return 1
  cand_env "$d/workbench/control_plane/.env.local" "$CAND/wb.env" \
    -e 's#127\.0\.0\.1:8080#127.0.0.1:18080#g' -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' || return 1
  cand_env "$d/workbench/operator_console/.env.local" "$CAND/op.env" -e 's#127\.0\.0\.1:8090#127.0.0.1:18090#g' || return 1
  local py_path="PATH=$d/.venv/bin:/home/acb/.local/bin:/usr/local/bin:/usr/bin:/bin"
  local node_path="PATH=/usr/local/bin:/usr/bin:/bin"
  CAND_PROPS=(-p "Environment=$py_path VIRTUAL_ENV=$d/.venv PYTHONUTF8=1")
  cand_unit aroh-cand-cc "$d" "$CAND/cc.env" \
    "$d/.venv/bin/uvicorn" customer_console.main:app --host 127.0.0.1 --port 18090 || return 1
  CAND_PROPS=(-p "Environment=$py_path VIRTUAL_ENV=$d/.venv PYTHONUTF8=1 MEM0_DIR=/var/lib/acb-gateway/mem0 UV_CACHE_DIR=/var/cache/acb-gateway/uv")
  cand_unit aroh-cand-gw "$d" "$CAND/gw.env" \
    "$d/.venv/bin/uvicorn" gateway.main:app --host 127.0.0.1 --port 18080 --timeout-graceful-shutdown 5 || return 1
  CAND_PROPS=(-p "Environment=$node_path NODE_ENV=production")
  cand_unit aroh-cand-wb "$d/workbench/control_plane" "$CAND/wb.env" \
    /usr/local/bin/node "$d/workbench/control_plane/node_modules/next/dist/bin/next" start -p 13001 || return 1
  cand_unit aroh-cand-op "$d/workbench/operator_console" "$CAND/op.env" \
    /usr/local/bin/node "$d/workbench/operator_console/node_modules/next/dist/bin/next" start -p 13002 || return 1
}

zdr_cand_health() {
  local d="$1" want live_signin v
  wait_code "candidate customer console" http://127.0.0.1:18090/health 90 '^200$' || return 1
  wait_code "candidate gateway" http://127.0.0.1:18080/health 120 '^200$' || return 1
  # The gateway names its build. When it names a sha, it must be the new one.
  v="$(curl -fsS -m 5 http://127.0.0.1:18080/version 2>/dev/null | tr -d '\n' | cut -c1-400 || true)"
  if [[ "$v" =~ [0-9a-f]{40} ]] && [[ "$v" != *"$(zdr_sha_of "$d")"* ]]; then
    note "the candidate gateway reports another build: $v"; return 1
  fi
  # The app answers 503 on each path while it has no sign-in provider. That
  # is a well app only when the live app answers 503 too (deploy.sh wait_up).
  want='^[23][0-9][0-9]$'
  live_signin="$(code http://127.0.0.1:3001/signin)"
  [ "$live_signin" != 503 ] || want='^([23][0-9][0-9]|503)$'
  wait_code "candidate app" http://127.0.0.1:13001/signin 90 "$want" || return 1
  wait_code "candidate operator console" http://127.0.0.1:13002/ 90 '^[23][0-9][0-9]$' || return 1
}

zdr_cand_stop() {
  local u
  for u in "${CAND_UNITS[@]}"; do
    systemctl stop "$u.service" 2>/dev/null || true
    systemctl reset-failed "$u.service" 2>/dev/null || true
  done
  rm -rf "$CAND"
}

# The live units, on the folder that /opt/acb/app names now. The two
# front ends stop first, so Caddy sends app and operator to the candidates,
# which call the candidate gateway. Then the gateway drains and stops, and
# Caddy sends api to the candidate gateway. Then each unit starts again on
# the new folder, back ends first.
zdr_live_restart() {
  systemctl daemon-reload
  systemctl stop acb-workbench.service acb-operator-console.service
  systemctl stop acb-gateway.service
  systemctl restart acb-customer-console.service
  wait_code acb-customer-console http://127.0.0.1:8090/health 90 '^200$' || return 1
  systemctl start acb-gateway.service
  wait_code acb-gateway http://127.0.0.1:8080/health 120 '^200$' || return 1
  systemctl start acb-workbench.service
  wait_code acb-workbench http://127.0.0.1:3001/ 90 '^([234][0-9][0-9]|503)$' || return 1
  systemctl start acb-operator-console.service
  wait_code acb-operator-console http://127.0.0.1:3002/ 90 '^[23][0-9][0-9]$' || return 1
}

# Caddy marks a down upstream for 2 s (fail_duration). Then it sends to the
# live units again, and the candidates may stop.
zdr_settle() { sleep 3; }

# ── The evidence after a rollback ───────────────────────────────────────────
# The same check as deploy.sh step 9, through Caddy on this VM.
public_codes() {
  local codes="" u h c insecure=()
  export_names "$AROH_ETC/stack.conf" APP_URL API_URL OPERATOR_URL
  [ "$(tls_mode)" = internal ] && insecure=(-k)
  for u in "$APP_URL/" "$OPERATOR_URL/" "$API_URL/health"; do
    h="${u#https://}"; h="${h%%/*}"
    c="$(curl -s "${insecure[@]}" -o /dev/null -w '%{http_code}' -m 20 --resolve "$h:443:127.0.0.1" "$u" || true)"
    codes="$codes $u=$c"
  done
  printf '%s' "$codes"
}

# shellcheck source=deploy/gcp/envfile.sh
. "$GCP_DIR/envfile.sh"

if [ "$cmd" = rollback ]; then
  say "Rollback to the previous release"
  rc=0
  zdr_rollback || rc=$?
  live="$(zdr_live_dir)"
  printf 'AROH-DEPLOYED sha=%s rollback=1%s\n' "$(zdr_sha_of "$live")" "$(public_codes)"
  exit "$rc"
fi

# ── release <sha> ───────────────────────────────────────────────────────────
sha="${2:-}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || fail "release needs a full commit sha"
[ "$(src_sha)" = "$sha" ] || fail "the root clone is at $(src_sha | cut -c1-12), not ${sha:0:12}. infra.sh moves it first."
# The backup before a migration (CLAUDE.md §3a rule 1). infra.sh took it.
[[ "${AROH_BACKUP_ID:-}" =~ ^[A-Za-z0-9._-]+$ ]] \
  || fail "no AROH_BACKUP_ID: infra.sh takes the Cloud SQL backup before a release, and passes its id"
printf 'AROH-RELEASE sha=%s backup=%s\n' "$sha" "$AROH_BACKUP_ID"

say "1. The release folder"
dir="$(zdr_release_dir "$sha")"
bash "$GCP_DIR/release_dir.sh" prepare "$sha" || fail "release_dir.sh failed. Nothing switched."
[ -d "$dir" ] && [ "$(as_acb git -C "$dir" rev-parse HEAD)" = "$sha" ] || fail "$dir is not at ${sha:0:12}"
old="$(zdr_live_dir)"
[ -n "$old" ] || fail "$APP_LINK is not a symlink to a release folder after release_dir.sh"

refuse() {  # WHY
  printf '!! [aroh] %s. The live release stays at %s.\n' "$1" "$(zdr_sha_of "$old" | cut -c1-12)" >&2
  zdr_line "$(zdr_sha_of "$old")" "$sha" refused 0
  exit 1
}
if [ "$old" = "$dir" ]; then
  note "${sha:0:12} is live already"
  zdr_line "$(zdr_sha_of "$old")" "$sha" unchanged 0
  exit 0
fi

say "2. bootstrap.sh"
bash "$GCP_DIR/bootstrap.sh" || refuse "bootstrap.sh failed"
say "3. The env files of the new folder"
AROH_APP_DIR="$dir" bash "$GCP_DIR/render_env.sh" || refuse "render_env.sh failed"
say "4. The build phase in the new folder (the migrations run here)"
AROH_APP_DIR="$dir" AROH_DEPLOY_PHASE=build bash "$GCP_DIR/deploy.sh" || refuse "the build phase failed"

say "5. The switch"
zdr_switch "$dir" || exit 1

say "6. The after phase on the live path"
AROH_DEPLOY_PHASE=after bash "$GCP_DIR/deploy.sh" || fail "the after phase failed. The switch stands: ${sha:0:12} serves."
say "Released ${sha:0:12}. The previous release is $(zdr_sha_of "$old" | cut -c1-12): bash deploy/gcp/infra.sh rollback"
