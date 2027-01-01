#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Deploy the checked-out commit on the Aroh VM (AROH-2, task 4239).
#
# startup.sh runs it as root at each boot, after bootstrap.sh and
# render_env.sh. Each build step runs as acb with `sudo -u`. It is NOT
# scripts/vps_apply.sh: that file deploys Metorite production and refuses any
# DEPLOY_ENV that it does not know. This file reads no Hostinger setting.
#
#   1. the write paths of the gateway sandbox (50-hardening.conf),
#   2. the root copy /usr/local/lib/acb and /etc/acb/root.env, as on Hostinger,
#   3. Redis (acb.service with 60-aroh-redis-only.conf),
#   4. the Python env (uv sync), as acb,
#      4c. the connector installer (CONN-11e, task 6376): the pin of this
#          commit names the file, and the placement writes it to the shared
#          folder. An unpublished pin is a skip. Any other refusal stops it,
#   5. the databases (db_init.sh), as acb,
#      5b. the deployment key of the Console (cc_key.sh, task 5999), only
#          with aroh-cc-deployment-key=on, then the env files again,
#   6. the two Next.js builds, as acb, when the commit changed,
#      6b. the street map file (task 6441): the pin of this commit names its
#          parts, and the placement moves the checked file to the shared
#          folder. It prints AROH-STREET-MAP, and a failure never stops it,
#   7. the services, in order, each waited for. The MCP edge starts right
#      after the gateway (CONN-11d, task 6375), and its failure stops the
#      deploy, unless the metadata key aroh-edge-required is `off`. Its
#      checks run at step 4, before anything changes,
#   7b. the retire of a replaced Console key (cc_key.sh retire, task 5999),
#   7c. the WhatsApp link service (wa_link.sh, task 6398), after the gateway
#       is up. aroh-wa-link=on builds and restarts it, and `off` stops it. A
#       failure prints AROH-WA state=failed and never stops the deploy,
#   8. the demo seed, once: two made-up organizations, as dev_up.sh seeds,
#      and nothing at all when the metadata says aroh-seed=none (production),
#      8e. the Kaveri demo playground (AROH-DEMO), on the test VM when the
#          metadata says aroh-demo-playground=on, or on aroh-prod-1 when it
#          says aroh-demo-playground-prod=on (S11). A failure stops it.
#          It sits before 8c, right after the seed of step 8 that it needs,
#      8c. with no seed: the first org's name, domain and admins (AROH-ORG),
#      8d. the row of this box in the Console registry, with no key
#          (AROH-CONSOLE). A failure does not stop the deploy,
#   9. the evidence: the SHA and each public URL with its HTTP code
#      (AROH-DEPLOYED), then the database read (AROH-PROBE). Step 7 prints
#      the edge line (AROH-EDGE).
#
# THE PHASES (AROH-REL, task 6345). AROH_DEPLOY_PHASE picks the steps:
#   all     (the default, the boot path of startup.sh) every step, 1 to 9,
#   build   steps 1 to 6, in the NEW release folder (AROH_APP_DIR), while the
#           live release keeps serving. Step 3 keeps a running Redis,
#   after   the edge of step 7, then steps 7b to 9, after release.sh switched
#           the live path to the new folder. release.sh does the rest of
#           step 7 itself, with the candidates.
#
# Fence: tests/unit/test_gcp_deploy.py, tests/unit/test_gcp_release.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
phase="${AROH_DEPLOY_PHASE:-all}"
case "$phase" in all|build|after) ;; *) printf '!! AROH_DEPLOY_PHASE must be all, build or after\n' >&2; exit 1 ;; esac
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_aroh_vm
# shellcheck source=deploy/gcp/envfile.sh
. "$GCP_DIR/envfile.sh"
# The public facts that render_env.sh wrote (root-owned, no secret).
export_names "$AROH_ETC/stack.conf" APP_URL API_URL OPERATOR_URL DEMO_EMAIL BRAND SEED
[[ "$BRAND" =~ ^(aroh|metorite)$ ]] || fail "stack.conf holds no valid BRAND. Run render_env.sh."
[[ "$SEED" =~ ^(demo|none)$ ]] || fail "stack.conf holds no valid SEED. Run render_env.sh."
cd "$APP"
sha="$(src_sha)"
[ "$(as_acb git -C "$APP" rev-parse HEAD)" = "$sha" ] || fail "the app clone is not at the commit of the root clone (${sha:0:12})"
say "Deploying ${sha:0:12} (phase $phase, folder $APP)"
# build runs in a release folder, and after runs on the live path.
case "$phase" in
  build) [ "$APP" != "$APP_LINK" ] || fail "the build phase runs in a release folder (AROH_APP_DIR), never on the live path" ;;
  after) [ "$APP" = "$APP_LINK" ] || fail "the after phase runs on the live path $APP_LINK" ;;
esac

wait_ready() {  # NAME URL SECONDS
  local _
  for _ in $(seq 1 "$3"); do
    curl -fsS -o /dev/null -m 5 "$2" 2>/dev/null && { note "$1 answers on $2"; return 0; }
    sleep 1
  done
  journalctl -u "$1" --no-pager -n 40 >&2 || true
  fail "$1 did not answer on $2 in $3 s"
}

# wait_up NAME URL SECONDS: the server answers 2xx, 3xx, 4xx or 503. The app
# answers 503 on every path while it has no sign-in provider (proxy.ts fails
# closed), and that is a running server, not a failed one. Any other 5xx is a
# failed server, and it stops the deploy.
wait_up() {
  local _ c
  for _ in $(seq 1 "$3"); do
    c="$(curl -s -o /dev/null -w '%{http_code}' -m 5 "$2" 2>/dev/null || true)"
    case "$c" in
      [234][0-9][0-9]|503) note "$1 answers $c on $2"; printf '%s' "$c" > "$AROH_RUN/$1.code"; return 0 ;;
      000|502|504|"") sleep 1 ;;
      *) journalctl -u "$1" --no-pager -n 40 >&2 || true; fail "$1 answers $c on $2" ;;
    esac
  done
  journalctl -u "$1" --no-pager -n 40 >&2 || true
  fail "$1 did not answer on $2 in $3 s"
}

if [ "$phase" != after ]; then
# ── 1. The write paths of the gateway sandbox ───────────────────────────────
# deploy/hostinger/acb-gateway.service.d/50-hardening.conf binds each path,
# and a path that does not exist stops the start. scripts/vps_apply.sh makes
# the same ones (ensure_gateway_rw_paths).
say "1. The write paths of the gateway"
grep -q '^DATABASE_URL=.' "$APP/.env" || fail "$APP/.env holds no DATABASE_URL. Run render_env.sh."
as_acb mkdir -p "$APP/data" /home/acb/.acb/agents /home/acb/.copilot /home/acb/.cache/copilot
[ -f "$APP/infra/provider_models_cache.json" ] || as_acb sh -c "echo '{}' > '$APP/infra/provider_models_cache.json'"
[ -f "$APP/apps/services/gateway/agents.json" ] || as_acb sh -c "echo '[]' > '$APP/apps/services/gateway/agents.json'"

# ── 2. The root copy and root.env ───────────────────────────────────────────
# acb.service runs compose from /usr/local/lib/acb/infra with
# /etc/acb/root.env, never from the checkout (WS-49 BH-6). This VM needs only
# three files of deploy/hostinger/root_lib_files.txt. They come from
# `git archive` of the ROOT clone, never from the app clone, which acb owns.
say "2. The root copy /usr/local/lib/acb"
stage="$(mktemp -d -p "$AROH_RUN")"
git -C "$SRC" archive "$sha" scripts/root_env.sh deploy/hostinger/root_env_names.txt infra/docker-compose.yml \
  | tar -x -C "$stage"
install -d -m 0755 -o root -g root /usr/local/lib/acb /usr/local/lib/acb/infra
install -m 0755 -o root -g root "$stage/scripts/root_env.sh" /usr/local/lib/acb/root_env.sh
install -m 0644 -o root -g root "$stage/deploy/hostinger/root_env_names.txt" /usr/local/lib/acb/root_env_names.txt
install -m 0644 -o root -g root "$stage/infra/docker-compose.yml" /usr/local/lib/acb/infra/docker-compose.yml
rm -rf "$stage"
bash /usr/local/lib/acb/root_env.sh

# ── 3. Redis ────────────────────────────────────────────────────────────────
say "3. Redis"
# A release (phase build) keeps a running Redis: a restart stops the live
# gateway's queue for some seconds. A change of the compose file takes effect
# at the next boot, or at `infra.sh redeploy`.
if [ "$phase" = build ]; then
  # A restart of acb.service restarts the live gateway too (Requires=), with
  # no candidate. So a release never restarts it: it stops instead.
  docker exec acb-redis redis-cli ping 2>/dev/null | grep -qx PONG \
    || fail "Redis does not answer, and a release does not restart it. Use infra.sh redeploy."
  note "Redis runs, kept (phase build)"
else
  systemctl restart acb.service
fi
for _ in $(seq 1 30); do
  docker exec acb-redis redis-cli ping 2>/dev/null | grep -qx PONG && break
  sleep 1
done
docker exec acb-redis redis-cli ping 2>/dev/null | grep -qx PONG || fail "Redis did not answer"
note "Redis answers on 127.0.0.1:6379"

# ── 4. Python ───────────────────────────────────────────────────────────────
say "4. uv sync"
as_acb bash -c "cd '$APP' && /home/acb/.local/bin/uv sync -q"

# ── 4b. The checks of the MCP edge ──────────────────────────────────────────
# AROH-7b (task 4927). They run before the migrations and the restarts, so a
# failed check stops the deploy before anything changes. On this box they
# stand in for the pre-enable checks 1 and 3 of external_agent_access.md
# §15.3. The edge runs as a DynamicUser with ProtectHome=yes:
# - the venv must use a Python outside /home. A Python that uv put under
#   /home/acb cannot start under that sandbox.
# - the unit must deny the metadata server, on IPv4 and IPv6
#   (units/acb-agent-edge.service.d/60-aroh-no-metadata.conf).
# - a probe proves the effect: a DynamicUser with that deny gets no answer
#   from the metadata server. curl exits 7 (no connect) or 28 (timeout).
#   An answer (0), or any other exit, stops the deploy.
say "4b. The checks of the MCP edge"
edge_py="$(readlink -f "$APP/.venv/bin/python")"
case "$edge_py" in
  /home/*|"") fail "the venv Python is '${edge_py:-none}'. acb-agent-edge has ProtectHome=yes and cannot run it." ;;
esac
# A release (phase build) installs no unit yet (task 6378), so it checks the
# unit set of the new sha that bootstrap.sh stored. The after phase checks
# the installed unit again, before the edge restarts.
if [ "$phase" = build ]; then
  # shellcheck source=deploy/gcp/units.sh
  . "$GCP_DIR/units.sh"
  edge_deny="$(cat "$AROH_UNITS_STORE/$sha/acb-agent-edge.service.d/"*.conf 2>/dev/null | sed -n 's/^IPAddressDeny=//p' | tr '\n' ' ' || true)"
else
  edge_deny="$(systemctl show -p IPAddressDeny --value acb-agent-edge.service)"
fi
[[ "$edge_deny" == *169.254.169.254/32* && "$edge_deny" == *fd20:ce::254/128* ]] \
  || fail "acb-agent-edge does not deny the metadata server (IPAddressDeny='$edge_deny'). Run bootstrap.sh."
probe_rc=0
systemd-run --wait --pipe --quiet -p DynamicUser=yes -p IPAddressDeny=169.254.169.254/32 \
  "$(command -v curl)" -m 3 -s -o /dev/null -H 'Metadata-Flavor: Google' http://169.254.169.254/ \
  </dev/null || probe_rc=$?
case "$probe_rc" in
  7|28) note "the venv Python is $edge_py. A DynamicUser with the deny gets no answer from 169.254.169.254 (curl exit $probe_rc). OK." ;;
  0) fail "a DynamicUser with IPAddressDeny still reaches the metadata server. The deny does not work on this VM." ;;
  *) fail "the metadata probe of the edge gave exit $probe_rc, not 7 or 28. Stopping, to be safe." ;;
esac

# ── 4c. The connector installer (CONN-11e, task 6376) ───────────────────────
# The pin deploy/gcp/connector_dist.json of the ROOT clone names the asset and
# its SHA-256. scripts/connector_dist_place.py checks the brand, the link URL
# and the SHA-256, then writes tally-bridge-setup.exe into the shared folder.
# The edge serves that folder (CONNECTOR_DIST_DIR of agent_edge.env.template).
# The folder is in the tree of acb (release_dir.sh), so acb writes it, as the
# render does: root never writes through a path that acb can change.
#   - The pin says `unpublished`: the script refuses, and this step logs a
#     skip. The deploy goes on. No file is placed.
#   - Any other refusal (the brand, the link URL, the SHA-256, the download or
#     a missing folder) stops the deploy, before the migrations run.
# The script makes its file 0600 (mkstemp). The edge runs as a DynamicUser,
# so the step makes the file 0644 after the placement.
say "4c. The connector installer"
dist_dir="$AROH_SHARED/connector-dist"
install -d -m 0755 -o acb -g acb /opt/aroh
as_acb mkdir -p "$AROH_SHARED" "$dist_dir"
if [ -L "$AROH_SHARED" ] || [ -L "$dist_dir" ]; then fail "4c: $dist_dir or its parent is a symlink. Stop and look."; fi
# The edge must reach the folder: search on the parent, read on the folder.
as_acb chmod o+x "$AROH_SHARED"
as_acb chmod 0755 "$dist_dir"
dist_pin="$GCP_DIR/connector_dist.json"
dist_err="$AROH_RUN/connector-dist.err"
: > "$dist_err"
dist_rc=0
as_acb /usr/bin/python3 -I "$SRC/scripts/connector_dist_place.py" \
  --pin "$dist_pin" --box-brand aroh --dest "$dist_dir" </dev/null 2>"$dist_err" || dist_rc=$?
dist_state="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("state") or "")' "$dist_pin")" \
  || fail "4c: could not read the pin $dist_pin"
if [ "$dist_rc" = 0 ]; then
  as_acb chmod 0644 "$dist_dir/tally-bridge-setup.exe"
  printf 'AROH-CONNECTOR-DIST state=placed brand=aroh dir=%s\n' "$dist_dir"
elif [ "$dist_state" = unpublished ] && grep -q '^REFUSED: The pin is unpublished' "$dist_err"; then
  # The brand and the link URL checks ran first and passed. Only the asset
  # is missing, so this is a skip and not a failure.
  printf 'AROH-CONNECTOR-DIST state=skipped reason=unpublished\n'
  note "4c: the pin says unpublished. No installer is placed. The deploy goes on."
else
  cat "$dist_err" >&2
  printf 'AROH-CONNECTOR-DIST state=failed rc=%s\n' "$dist_rc"
  fail "4c: the connector placement refused (exit $dist_rc, pin state '${dist_state:-none}'). Read the line above."
fi

# ── 5. The databases ────────────────────────────────────────────────────────
say "5. The databases"
# The phase tells the change record (task 7485) a release (build) from a boot (all).
as_acb env APP_DIR="$APP" AROH_DEPLOY_PHASE="$phase" bash "$GCP_DIR/db_init.sh"

# ── 5b. The deployment key of the Console (task 5999) ───────────────────────
# Only with the metadata key aroh-cc-deployment-key=on. cc_key.sh mints the
# key when the box has no live one, mirrors the members of Dewin and Kaveri,
# and writes /run/aroh/cc-ai-arm only when that proof passes. Then the env
# files are rendered again, so step 7 starts the gateway on the arm that was
# proven in THIS run. A failure keeps the org key and never stops the deploy.
say "5b. The deployment key of the Console"
cc_switch="$(md_key instance/attributes/aroh-cc-deployment-key)" || exit 1
if [ "${cc_switch:-off}" = on ]; then
  bash "$GCP_DIR/cc_key.sh" || { rm -f "$AROH_RUN/cc-ai-arm"; printf 'AROH-CC-KEY state=failed\n'; }
  bash "$GCP_DIR/render_env.sh"
  # The render leaves the org key in /run for cc_key.sh. Nothing reads it after
  # this step, so it goes now.
  rm -f "$AROH_RUN/cc-org-key"
else
  rm -f "$AROH_RUN/cc-ai-arm" "$AROH_RUN/cc-org-key"
  printf 'AROH-CC-KEY state=off\n'
fi

# ── 6. The Next.js builds ───────────────────────────────────────────────────
# A build runs only when the commit changed, so a plain reboot is quick. The
# heap is the one of scripts/vps_apply.sh (NEXT_BUILD_HEAP_MB). BRAND goes to
# the build, because next.config inlines it as NEXT_PUBLIC_BRAND. The stamp
# holds the brand too, so a change of brand builds again.
# The heap of the build: 60% of the box's memory, at least 3072 MB (the old
# fixed value) and at most 8192 MB. The fixed 3072 MB ran out on main at
# 2026-12-02 11:44 UTC on aroh-prod-1 (16 GB): "JavaScript heap out of
# memory", SIGABRT, no deploy (task 4927). The two builds run one at a time.
mem_mb="$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo)"
[[ "$mem_mb" =~ ^[0-9]+$ ]] || fail "could not read MemTotal from /proc/meminfo"
heap_mb=$(( mem_mb * 6 / 10 ))
[ "$heap_mb" -ge 3072 ] || heap_mb=3072
[ "$heap_mb" -le 8192 ] || heap_mb=8192
note "the Next.js builds get a heap of $heap_mb MB (MemTotal $mem_mb MB)"
build_next() {  # DIR NAME
  local dir="$1" name="$2" stamp="$1/.aroh-build-sha"
  if [ -f "$dir/.next/BUILD_ID" ] && [ "$(cat "$stamp" 2>/dev/null || true)" = "$sha $BRAND" ]; then
    note "$name: built for ${sha:0:12} before, kept"
    return 0
  fi
  as_acb bash -c "cd '$dir' && PATH=/usr/local/bin:\$PATH npm ci --no-audit --no-fund --loglevel=error"
  as_acb bash -c "cd '$dir' && PATH=/usr/local/bin:\$PATH BRAND='$BRAND' NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=$heap_mb timeout -k 60 1800 npm run build"
  [ -f "$dir/.next/BUILD_ID" ] || fail "$name: no .next/BUILD_ID after the build"
  as_acb sh -c "printf '%s\n' '$sha $BRAND' > '$stamp'"
  note "$name: built (BRAND=$BRAND)"
}
say "6. The Next.js builds"
build_next "$APP/workbench/control_plane" "the app"
build_next "$APP/workbench/operator_console" "the operator console"

# ── 6b. The street map (task 6441) ──────────────────────────────────────────
# The pin deploy/gcp/street_map.json of the ROOT clone names the parts of the
# street map file and their SHA-256. scripts/street_map_place.py checks each
# one and moves the whole file to $AROH_STREET_MAP (lib.sh) in one rename. The
# gateway reads that path (MAPS_PMTILES_PATH of app.env.template). It runs as
# acb, as step 4c does, so root never writes through a path that acb can
# change, and the gateway (User=acb) can read the file. It runs before the
# gateway starts: step 7 at a boot, the candidates of release.sh in a release.
# A file of the same pin stays, and the stamp beside it spares a new hash.
#   - The pin says `unpublished` (exit 3): AROH-STREET-MAP state=skipped.
#   - Any failure: AROH-STREET-MAP state=failed rc=N. The deploy goes on, and
#     the file that was there stays (no file: each tile answers 503).
say "6b. The street map"
map_dir="${AROH_STREET_MAP%/*}"
map_err="$AROH_RUN/street-map.err"
: > "$map_err"
map_rc=0
map_out=""
if ! as_acb mkdir -p "$map_dir" 2>>"$map_err"; then
  map_rc=90
elif [ -L "$AROH_SHARED" ] || [ -L "$map_dir" ]; then
  printf '6b: %s or its parent is a symlink\n' "$map_dir" >> "$map_err"
  map_rc=91
else
  as_acb chmod 0755 "$map_dir" 2>>"$map_err" || true
  map_out="$(as_acb timeout -k 30 2400 /usr/bin/python3 -I "$SRC/scripts/street_map_place.py" \
    "$GCP_DIR/street_map.json" "$AROH_STREET_MAP" </dev/null 2>>"$map_err" | tail -n 1)" || map_rc=$?
fi
if { [ "$map_rc" = 0 ] || [ "$map_rc" = 3 ]; } && [[ "$map_out" == "AROH-STREET-MAP state="* ]]; then
  printf '%s\n' "$map_out"
else
  [ "$map_rc" != 0 ] || map_rc=92
  cat "$map_err" >&2 || true
  printf 'AROH-STREET-MAP state=failed rc=%s\n' "$map_rc"
  note "6b: the street map placement failed (exit $map_rc). The map stays as it was. The deploy goes on."
fi

fi  # phase != after: steps 1 to 6

if [ "$phase" = build ]; then
  say "Build phase done for ${sha:0:12} in $APP. release.sh starts the candidates next."
  exit 0
fi
if [ "$phase" = after ]; then
  # Step 5b ran in the build phase. Step 7b needs its switch.
  cc_switch="$(md_key instance/attributes/aroh-cc-deployment-key)" || exit 1
fi

if [ "$phase" = all ]; then
# ── 7. The services ─────────────────────────────────────────────────────────
say "7. The services"
systemctl restart acb-customer-console.service
wait_ready acb-customer-console http://127.0.0.1:8090/health 90
systemctl restart acb-gateway.service
wait_ready acb-gateway http://127.0.0.1:8080/health 120
fi  # phase all: the Console and the gateway. The edge below runs in all and after.

# The MCP edge (AROH-7b, task 4927. CONN-11d, task 6375). Ishaan turned agent
# access on for the Aroh edge on 2026-12-17, so its env file sets
# AGENT_ACCESS_ENABLED=true. The gateway checks the user code and the stamp
# that the edge makes with the shared key, so the edge restarts RIGHT AFTER
# the gateway, as scripts/vps_apply.sh does. In phase after, release.sh has
# just restarted the gateway, and the edge is the first act of this file.
# The edge FAILS CLOSED: an edge that does not come up stops the deploy. With
# the flag on, only a 200 counts as up. The metadata key aroh-edge-required
# (on or off, no key is on) turns the stop off with no code change. Then the
# step prints AROH-EDGE state=failed and the deploy goes on, as before.
edge_required="$(md_key instance/attributes/aroh-edge-required)" || exit 1
case "${edge_required:-on}" in on|off) edge_required="${edge_required:-on}" ;; *) fail "aroh-edge-required must be on or off" ;; esac
edge_env="$APP/apps/services/agent_edge/.env"
edge_want='^[234][0-9][0-9]$'
[ "$(val AGENT_ACCESS_ENABLED "$edge_env")" != true ] || edge_want='^200$'
edge_key=missing
if [ -n "$(val AGENT_EDGE_SIGNING_KEY "$edge_env")" ]; then edge_key="set"; fi
[ "$edge_key" = set ] || note "the edge env has no AGENT_EDGE_SIGNING_KEY: each pairing refuses. Run infra.sh secrets, then render again."
edge_url=http://127.0.0.1:8091/.well-known/oauth-authorization-server
edge_state=failed
edge_code=none
# The switch installed the unit set of this release. The edge must still
# deny the metadata server before it restarts on it (task 6378).
edge_deny="$(systemctl show -p IPAddressDeny --value acb-agent-edge.service)"
[[ "$edge_deny" == *169.254.169.254/32* && "$edge_deny" == *fd20:ce::254/128* ]] \
  || { systemctl stop acb-agent-edge.service || true
       fail "acb-agent-edge does not deny the metadata server (IPAddressDeny='$edge_deny'). The edge is stopped."; }
systemctl restart acb-agent-edge.service || true
for _ in $(seq 1 60); do
  edge_code="$(curl -s -o /dev/null -w '%{http_code}' -m 5 "$edge_url" 2>/dev/null || true)"
  [[ "$edge_code" =~ $edge_want ]] && break
  sleep 1
done
if [[ "$edge_code" =~ $edge_want ]] && systemctl is-active --quiet acb-agent-edge.service; then
  edge_state=active
  note "acb-agent-edge answers $edge_code on $edge_url"
else
  journalctl -u acb-agent-edge --no-pager -n 40 >&2 || true
fi
printf 'AROH-EDGE state=%s http=%s\n' "$edge_state" "${edge_code:-none}"
printf 'AROH-EDGE-CONF required=%s signing_key=%s\n' "$edge_required" "$edge_key"
if [ "$edge_state" != active ]; then
  [ "$edge_required" = off ] \
    || fail "acb-agent-edge did not come up (http=${edge_code:-none}). The edge fails closed. To go on without it, set aroh-edge-required=off."
  note "acb-agent-edge did not come up (http=${edge_code:-none}). aroh-edge-required is off, so the deploy goes on."
fi

if [ "$phase" = all ]; then
systemctl restart acb-workbench.service
wait_up acb-workbench http://127.0.0.1:3001/ 90
if [ "$(cat "$AROH_RUN/acb-workbench.code")" = 503 ]; then
  prefix="$(md instance/attributes/aroh-secret-prefix)"
  note "The app answers 503: it has no sign-in provider. Add the secrets"
  note "${prefix:-aroh-test}-auth-google-id and ${prefix:-aroh-test}-auth-google-secret (README.md §6), then redeploy."
fi
systemctl restart acb-operator-console.service
wait_ready acb-operator-console http://127.0.0.1:3002/ 90
fi  # phase all: the two surfaces that people use, after the edge.

# ── 7b. Retire a replaced Console key (task 5999) ───────────────────────────
# Only now: the services run on the env of step 5b, so no running process
# presents the key that a new key replaced. A failure never stops the deploy.
if [ "${cc_switch:-off}" = on ]; then
  bash "$GCP_DIR/cc_key.sh" retire || printf 'AROH-CC-KEY retire=failed\n'
fi

# ── 7c. The WhatsApp link service (AROH-WA, task 6398) ─────────────────────
# It runs in the phases all and after, so the gateway is up: step 7 restarted
# it, or the switch of release.sh did. wa_link.sh reads aroh-wa-link. `on`
# builds the service from the root clone when its source changed, installs
# it with its Aroh drop-in and enables it. It restarts the unit only when the
# binary, a unit file or the env file changed. `off` stops and disables a
# unit that runs. It prints the AROH-WA line, and a failure never stops the
# deploy, as on Metorite production (scripts/vps_apply.sh).
bash "$GCP_DIR/wa_link.sh" apply || printf 'AROH-WA state=failed reason=script rc=%s\n' "$?"

# ── 8. The demo seed, once ──────────────────────────────────────────────────
# scripts/demo_seed/seed_demo.py refuses a database that is not on 127.0.0.1,
# and that guard stays. So a loopback forward to the private address of Cloud
# SQL runs for the seed only, and stops by its PID after. TLS still goes end
# to end, through the forward.
say "8. The demo seed"
# The seed writes the Northwind project last, so it marks a whole seed.
# pm_projects forces RLS, and the owner has no BYPASSRLS on Cloud SQL, so the
# count binds app.tenant_id to the Northwind org first (organization has no
# RLS). With no Northwind org, nothing binds and the count is 0.
seeded_count() {
  # shellcheck disable=SC2016  # $1 and $POSTGRES_DB expand in the acb shell
  as_acb bash -c '. "$2"; export_names "$1/.env" "${DB_ENV_NAMES[@]}"; psql -X -tA -q -v ON_ERROR_STOP=1 -d "$POSTGRES_DB"' sh "$APP" "$GCP_DIR/envfile.sh" <<'SQL' | tr -d '\r' | tail -1
SELECT set_config('app.tenant_id', id::text, false) FROM organization WHERE slug = 'northwind-demo';
SELECT count(*) FROM pm_projects WHERE name = 'Northwind Warehouse Move';
SQL
}
if [ "$SEED" = none ]; then
  # Production (aroh-seed=none): no made-up tenant enters the real database.
  # A person makes the first organization in the operator console.
  note "no seed: aroh-seed=none. Step 8c sets up the ladder's org default, when the metadata names it."
else
# A failed read must stop the deploy, not read as "seeded".
count="$(seeded_count)" || fail "the seed check could not read the database"
[[ "$count" =~ ^[0-9]+$ ]] || fail "the seed check gave no count"
if [ "$count" != 0 ]; then
  note "seeded before, kept"
else
  fwd_port=15432
  socat "TCP-LISTEN:$fwd_port,bind=127.0.0.1,reuseaddr,fork" "TCP:$(sql_host):5432" &
  fwd_pid=$!
  trap 'kill "$fwd_pid" 2>/dev/null || true' EXIT
  sleep 1
  # Each value goes in with `export`, a shell builtin, so no password is on a
  # command line. The script text holds names only, never a value.
  # shellcheck disable=SC2016  # each $ expands in the acb shell
  as_acb bash -c '
    . "$4"; export_names "$1/.env" "${DB_ENV_NAMES[@]}"
    app_user=$(printf "%s" "$DATABASE_URL" | sed -E "s#^[^:]+://([^:]+):.*#\\1#")
    app_pw=$(printf "%s" "$DATABASE_URL" | sed -E "s#^[^:]+://[^:]+:([^@]+)@.*#\\1#")
    export PATH=/home/acb/.local/bin:/usr/local/bin:/usr/bin:/bin PYTHONUTF8=1 PYTHONIOENCODING=utf-8
    export DEMO_DATABASE_URL="postgresql://$PGUSER:$PGPASSWORD@127.0.0.1:$2/$POSTGRES_DB?sslmode=$PGSSLMODE"
    export DEMO_APP_DATABASE_URL="postgresql://$app_user:$app_pw@127.0.0.1:$2/$POSTGRES_DB?sslmode=$PGSSLMODE"
    export DEMO_GATEWAY_URL=http://127.0.0.1:8080 DEMO_GATEWAY_TOKEN="$GATEWAY_INTERNAL_TOKEN" DEMO_SIGNED_IN_EMAIL="$3"
    cd "$1" && exec /home/acb/.local/bin/uv run python scripts/demo_seed/seed_demo.py' \
    sh "$APP" "$fwd_port" "$DEMO_EMAIL" "$GCP_DIR/envfile.sh" \
    || { kill "$fwd_pid" 2>/dev/null || true; fail "the demo seed failed"; }
  kill "$fwd_pid" 2>/dev/null || true
  trap - EXIT
  note "seeded Kite & Co. and Northwind"
fi
fi

# ── 8e. The Kaveri demo playground (AROH-DEMO S7, task 6286) ────────────────
# scripts/demo_seed/aroh_mfg seeds the made-up company Kaveri Precision
# Industries (org id AROH_DEMO_ORG_ID of gcp.conf). Each run resets the rows
# that the seed owns and writes them again, so a redeploy is the reset. It
# comes before 8c and 8d, right after step 8, whose Kite and Northwind orgs
# its guard needs. It runs only when ALL of these hold, else state=skipped:
#   - the stack seeds the demo (SEED=demo: seed_mode allows it only in the
#     test project),
#   - the metadata key aroh-demo-playground is exactly `on`,
#   - this VM is the test VM of gcp.conf in the test project, and not prod.
#     A VM that fails this check with the key `on` stops the deploy.
# Production has its own path (S11, task 6309, DEMO_PLAYGROUND.md
# "Production"): seed mode none, its own key aroh-demo-playground-prod=on,
# the VM aroh-prod-1 in aroh-prod, and an OWNER address. Only that path gives
# the seed AROH_DEMO_PROD and AROH_DEMO_OWNER_EMAIL. Each path reads only its
# own key.
# The seed starts with a cleared environment. The acb shell reads the
# password and the token from the env file into plain shell variables, then
# unsets EVERY exported name (sudo's own too), then exports only the allowed
# names, and execs uv. So no PGHOST of Cloud SQL, no proxy and no production
# URL reaches the seed, and its own guard refuses each one (aroh_mfg/guard.py).
# Each value goes in with `export`, a builtin, so no secret is on a command
# line. The database is a loopback forward to Cloud SQL, as in step 8, with
# TLS end to end. A failure prints state=failed and stops the deploy, as a
# failed demo seed does in step 8. The log masks each database password.
say "8e. The Kaveri demo playground"
demo_state=skipped
demo_go=""
demo_stack=""
demo_prod=""
demo_owner=""
if [ "$SEED" != demo ]; then
  # The PRODUCTION path (AROH-DEMO S11, task 6309). It reads only its own
  # key, aroh-demo-playground-prod, and never the key of the test stack. It
  # runs only when ALL of these hold: the seed mode is none (no Kite and no
  # Northwind), the key is exactly `on`, the VM is aroh-prod-1 in the
  # project aroh-prod with ACB_ENV=prod, and the metadata key
  # aroh-demo-prod-owner (AROH_DEMO_PROD_OWNER of the production settings,
  # through infra.sh configure) names the OWNER of Kaveri.
  playground="$(md_key instance/attributes/aroh-demo-playground-prod && printf x)" || exit 1
  playground="${playground%x}"
  if [ "$playground" != on ]; then
    note "no playground: this stack does not seed the demo (aroh-seed=$SEED), and aroh-demo-playground-prod is not on"
  else
    vm_name="$(md_key instance/name)" || exit 1
    vm_project="$(md_key project/project-id)" || exit 1
    vm_env="$(acb_env)" || exit 1
    [ "$SEED" = none ] || fail "8e: the production demo needs aroh-seed=none, not '$SEED'. Refusing."
    [ "$vm_name" = aroh-prod-1 ] \
      || fail "8e: this VM is '${vm_name:-none}', not aroh-prod-1. Refusing the production demo."
    [ "$vm_project" = aroh-prod ] \
      || fail "8e: this VM is in '${vm_project:-none}', not aroh-prod. Refusing the production demo."
    [ "$vm_env" = prod ] || fail "8e: this stack is ACB_ENV=$vm_env, not prod. Refusing the production demo."
    demo_owner="$(md_key instance/attributes/aroh-demo-prod-owner)" || exit 1
    [ -n "$demo_owner" ] || fail "8e: AROH_DEMO_PROD_OWNER is not set"
    [[ "$demo_owner" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || fail "8e: aroh-demo-prod-owner is not an address"
    # The org id of world.py, from the test settings, in a subshell: no other
    # name of those settings reaches this shell.
    # shellcheck source=deploy/gcp/gcp.conf
    AROH_DEMO_ORG_ID="$(. "$GCP_DIR/gcp.conf"; printf '%s' "$AROH_DEMO_ORG_ID")"
    [[ "$AROH_DEMO_ORG_ID" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] \
      || fail "8e: AROH_DEMO_ORG_ID is not an org id"
    demo_stack=aroh-prod-1
    demo_prod=aroh-prod-1
    demo_go=1
  fi
else
  # The "x" keeps a trailing newline, so only the exact value `on` passes.
  playground="$(md_key instance/attributes/aroh-demo-playground && printf x)" || exit 1
  playground="${playground%x}"
  if [ "$playground" != on ]; then
    note "no playground: aroh-demo-playground is '${playground:-not set}', not on"
  else
    # The settings of the TEST stack.
    # shellcheck source=deploy/gcp/gcp.conf
    . "$GCP_DIR/gcp.conf"
    vm_name="$(md_key instance/name)" || exit 1
    vm_project="$(md_key project/project-id)" || exit 1
    vm_env="$(acb_env)" || exit 1
    { [ "$vm_name" = "$AROH_VM" ] && [ "$vm_name" = aroh-app-test ]; } \
      || fail "8e: this VM is '${vm_name:-none}', not the test VM aroh-app-test. Refusing the playground."
    { [ "$vm_project" = "$AROH_PROJECT" ] && [ "$vm_project" = "$AROH_DEMO_PROJECT" ]; } \
      || fail "8e: this VM is in '${vm_project:-none}', not $AROH_DEMO_PROJECT. Refusing the playground."
    [ "$vm_env" != prod ] || fail "8e: this stack is ACB_ENV=prod. Refusing the playground."
    case "$APP_URL $API_URL" in
      *aroh.si*|*metorite.com*) fail "8e: this stack serves a production host ($APP_URL). Refusing the playground." ;;
    esac
    demo_stack=aroh-app-test
    demo_go=1
  fi
fi
if [ -n "$demo_go" ]; then
    demo_port=15433
    socat "TCP-LISTEN:$demo_port,bind=127.0.0.1,reuseaddr,fork" "TCP:$(sql_host):5432" &
    demo_fwd=$!
    trap 'kill "$demo_fwd" 2>/dev/null || true' EXIT
    sleep 1
    demo_rc=0
    # $4 is the stack name. $5 and $6 are set only on the production path:
    # the second half of the guard's pair, and the OWNER's address.
    # shellcheck disable=SC2016  # $1 to $6 and each name expand in the acb shell
    as_acb bash -c '
      . "$3"; export_names "$1/.env" PGUSER PGPASSWORD POSTGRES_DB PGSSLMODE PGSSLROOTCERT GATEWAY_INTERNAL_TOKEN
      demo_db="postgresql://$PGUSER:$PGPASSWORD@127.0.0.1:$2/$POSTGRES_DB?sslmode=$PGSSLMODE&sslrootcert=$PGSSLROOTCERT"
      demo_token="$GATEWAY_INTERNAL_TOKEN"
      app_dir="$1"
      for v in $(compgen -e); do unset "$v" 2>/dev/null || true; done
      export PATH=/home/acb/.local/bin:/usr/local/bin:/usr/bin:/bin HOME=/home/acb LANG=C.UTF-8
      export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONUNBUFFERED=1 AROH_DEMO_STACK="$4"
      if [ -n "$5" ]; then export AROH_DEMO_PROD="$5" AROH_DEMO_OWNER_EMAIL="$6"; fi
      export DEMO_DATABASE_URL="$demo_db" DEMO_GATEWAY_URL=http://127.0.0.1:8080 DEMO_GATEWAY_TOKEN="$demo_token"
      unset demo_db demo_token
      cd "$app_dir" && exec timeout -k 30 1800 /home/acb/.local/bin/uv run python -m scripts.demo_seed.aroh_mfg.run' \
      sh "$APP" "$demo_port" "$GCP_DIR/envfile.sh" "$demo_stack" "$demo_prod" "$demo_owner" </dev/null 2>&1 \
      | sed -u -E 's#://[^@[:space:]]*@#://***@#g' || demo_rc=$?
    kill "$demo_fwd" 2>/dev/null || true
    trap - EXIT
    if [ "$demo_rc" = 0 ]; then
      demo_state=seeded
    else
      # Task 6336: never fatal. Once self-serve signups exist, the production
      # guard refuses a re-seed (it wants exactly one other org), and a stop
      # here skipped every later step. The seed that ran before stays.
      printf 'AROH-DEMO org=%s state=failed rc=%s\n' "$AROH_DEMO_ORG_ID" "$demo_rc"
      demo_state=failed
      note "8e: the Kaveri demo seed failed (exit $demo_rc). The deploy goes on. Read the lines above."
    fi
fi
printf 'AROH-DEMO org=%s state=%s\n' "${AROH_DEMO_ORG_ID:-none}" "$demo_state"

# ── 8c. The first organization (production, task 4927) ─────────────────────
# With aroh-seed=none, the ladder's org `default` (migration 130) is the one
# organization. Its owner is the first EXECUTIVE_EMAILS address: the gateway's
# own ensure_owner_bootstrap made it when the gateway started (step 7). At each
# boot this step does the FIRST setup only, and never undoes a person's later
# change in the app: it renames the org while it still has the ladder's name
# (Fracktal Works), sets its domain while it is still fracktal.in or blank, and
# makes an aroh-org-admins address an active admin only while that address has
# no member row, or still has the invited admin row of an earlier boot. A
# member who was removed, suspended or given another role stays so.
# To stop the step, clear AROH_ORG_* in the conf AND remove the keys
# aroh-org-name, aroh-org-domain and aroh-org-admins (README.md §12).
# Each member write goes through the gateway's own routes, as that owner, on
# 127.0.0.1. The one hand-written SQL
# is the domain, which no route sets: a guarded UPDATE of one row. No mail is
# sent: MEMBER_INVITE_EMAIL_ENABLED=false, and the routes send none.
org_name_v="$(org_name)"
org_domain_v="$(org_domain)"
org_admins_v="$(org_admins)"
if [ "$SEED" = none ] && [ -n "$org_name_v$org_domain_v$org_admins_v" ]; then
  say "8c. The first organization"
  # org_sql [psql -v args...]: SQL on stdin, as acb, rows split by "|".
  org_sql() {
    # shellcheck disable=SC2016  # $1, $2 and $POSTGRES_DB expand in the acb shell
    as_acb bash -c '. "$2"; export_names "$1/.env" "${DB_ENV_NAMES[@]}"; shift 2; psql -X -tA -q -F "|" -v ON_ERROR_STOP=1 -d "$POSTGRES_DB" "$@"' \
      sh "$APP" "$GCP_DIR/envfile.sh" "$@" | tr -d '\r'
  }
  # user_role and app_user force RLS, so each read binds the org first.
  bind_sql="SELECT set_config('app.tenant_id', id::text, false) FROM organization WHERE slug = 'default' \\gset"
  owner="$( { printf '%s\n' "$bind_sql"; cat <<'SQL'; } | org_sql | tail -1
SELECT lower(u.email) FROM user_role ur JOIN org_role r ON r.id = ur.role_id AND r.slug = 'owner'
  JOIN app_user u ON u.id = ur.user_id
 WHERE r.organization_id = (SELECT id FROM organization WHERE slug = 'default') AND u.status = 'active'
 ORDER BY u.created_at LIMIT 1;
SQL
)" || fail "8c: could not read the owner of the org default"
  if ! [[ "$owner" =~ ^[a-z0-9._%+-]+@[a-z0-9.-]+$ ]]; then
    note "8c: the org default has no active owner (EXECUTIVE_EMAILS blank, or the gateway's bootstrap failed: read its log for ownership_bootstrap). Nothing changed."
    no_owner=1
  else
    # gw METHOD PATH JSON: one gateway call as the owner. The token goes to
    # curl on stdin (-K -), never on a command line. It prints the HTTP code.
    gw() {
      local token code
      token="$(val GATEWAY_INTERNAL_TOKEN "$APP/.env")"
      code="$(printf 'header = "Authorization: Bearer %s"\nheader = "X-User-Email: %s"\nheader = "X-User-Role: executive"\nheader = "Content-Type: application/json"\n' "$token" "$owner" \
        | curl -sS -K - -o "$AROH_RUN/gw.json" -w '%{http_code}' -X "$1" --data "$3" "http://127.0.0.1:8080$2" || true)"
      printf '%s' "$code"
    }
    json() { python3 -I -c 'import json,sys; print(json.dumps(dict(zip(sys.argv[1::2], sys.argv[2::2]))))' "$@"; }
    current="$(printf 'SELECT display_name FROM organization WHERE slug = %s;\n' "'default'" | org_sql | tail -1)"
    # Only the ladder's own name (130_org_access_control.sql) is replaced.
    if [ -n "$org_name_v" ] && [ "$current" = "Fracktal Works" ]; then
      c="$(gw PATCH /admin/organization "$(json display_name "$org_name_v")")"
      [ "$c" = 200 ] || fail "8c: the rename answered HTTP $c: $(head -c 300 "$AROH_RUN/gw.json")"
      note "org default renamed from '$current' to '$org_name_v' by $owner"
    fi
    if [ -n "$org_domain_v" ]; then
      # The guard: the slug default, and only while it is the one organization.
      org_sql -v d="$org_domain_v" <<'SQL' >/dev/null || fail "8c: the domain update failed"
UPDATE organization SET domain = :'d', updated_at = now()
 WHERE slug = 'default' AND (domain IS NULL OR domain IN ('', 'fracktal.in')) AND domain IS DISTINCT FROM :'d'
   AND (SELECT count(*) FROM organization) = 1;
SQL
    fi
    for admin in $org_admins_v; do
      state="$( { printf '%s\n' "$bind_sql"; cat <<'SQL'; } | org_sql -v me="$admin" | tail -1
SELECT u.status || '|' || coalesce(string_agg(r.slug, ',' ORDER BY r.slug), '')
  FROM app_user u LEFT JOIN user_role ur ON ur.user_id = u.id LEFT JOIN org_role r ON r.id = ur.role_id
 WHERE lower(u.email) = lower(:'me') AND u.organization_id = (SELECT id FROM organization WHERE slug = 'default')
 GROUP BY u.status;
SQL
)" || fail "8c: could not read the member $admin"
      status="${state%%|*}"; roles="${state#*|}"
      if [ -z "$state" ]; then
        c="$(gw POST /admin/members "$(python3 -I -c 'import json,sys; print(json.dumps({"email": sys.argv[1], "roles": ["admin"]}))' "$admin")")"
        [[ "$c" =~ ^20[01]$ ]] || fail "8c: the invite of $admin answered HTTP $c: $(head -c 300 "$AROH_RUN/gw.json")"
        status="invited"; roles="admin"
        note "$admin: member row made, role admin (no mail)"
      fi
      if [ "$status" != "invited" ] || ! [[ ",$roles," =~ ,admin, ]]; then
        # removed, suspended, active, or invited with another role: a person's
        # choice, or a row that this step did not make. Left as it is.
        note "$admin: $status (${roles:-no role}), left as it is"
        continue
      fi
      if [ "$status" != active ]; then
        c="$(gw PATCH "/admin/members/$admin" '{"status": "active"}')"
        [ "$c" = 200 ] || fail "8c: activating $admin answered HTTP $c: $(head -c 300 "$AROH_RUN/gw.json")"
        note "$admin: active"
      fi
    done
  fi
  # The evidence, read-only: the org, its domain, the count of organizations,
  # and each active owner or admin.
  org_line="$( { printf '%s\n' "$bind_sql"; cat <<'SQL'; } | org_sql | tail -1
SELECT o.id, o.display_name, coalesce(o.domain, ''), (SELECT count(*) FROM organization),
       coalesce(string_agg(lower(u.email) || ':' || r.slug, ',' ORDER BY u.email), '')
  FROM organization o
  LEFT JOIN app_user u ON u.organization_id = o.id AND u.status = 'active'
  LEFT JOIN user_role ur ON ur.user_id = u.id
  LEFT JOIN org_role r ON r.id = ur.role_id AND r.slug IN ('owner', 'admin')
 WHERE o.slug = 'default'
 GROUP BY o.id, o.display_name, o.domain;
SQL
)" || fail "8c: could not read the org"
  IFS='|' read -r o_id o_name o_domain o_count o_admins <<<"$org_line"
  printf 'AROH-ORG slug=default id=%s name="%s" domain=%s orgs=%s admins=%s\n' "$o_id" "$o_name" "$o_domain" "$o_count" "$o_admins"
  # A name or domain that a person changed later is theirs, so only the
  # ladder's own values count as a failed setup.
  if [ -z "${no_owner:-}" ]; then
    [ "$o_name" != "Fracktal Works" ] || [ -z "$org_name_v" ] || fail "8c: the org still has the ladder's name, not '$org_name_v'"
    [ "$o_domain" != "fracktal.in" ] || [ -z "$org_domain_v" ] || fail "8c: the org domain is still fracktal.in, not '$org_domain_v'"
  fi
fi

# ── 8d. This box in the Console registry (task 6003) ────────────────────────
# "New customer" in the operator console places an organization on a box by its
# label, and it answers 404 while the Console has no row for that label. This
# step makes the row when it is missing, and changes nothing after that.
# ⚠️ It mints NO key. The one key that a step makes is the Router key of
# step 5b (cc_key.sh, task 5999, approved by Ishaan under D270).
# A failure prints state=failed and the deploy goes on: the app serves without
# the row. The error text goes to a root-only file. One line of it goes to the
# log, with any password of a database URL taken out: the last line that names
# an error, never a line of source code from a traceback.
say "8d. This box in the Console registry"
console_state=failed
console_rc=0
console_label=""
console_err="$AROH_RUN/console-register.err"
: > "$console_err"
if console_label="$(deployment_label 2>>"$console_err")"; then
  # shellcheck disable=SC2016  # $1 to $4 expand in the acb shell
  console_state="$(as_acb timeout 120 bash -c '. "$2"
    export_names "$1/apps/services/customer_console/.env" CUSTOMER_CONSOLE_DATABASE_URL PGSSLROOTCERT
    export PGCONNECT_TIMEOUT=10
    cd "$1" && exec /home/acb/.local/bin/uv run python -m customer_console.deployment_keys register \
      --deployment-label "$3" --base-url "$4"' \
    sh "$APP" "$GCP_DIR/envfile.sh" "$console_label" "$API_URL" 2>>"$console_err" </dev/null | tr -d '\r' | tail -1)" \
    || { console_rc=$?; console_state=failed; }
fi
case "$console_state" in
  created|present) ;;
  *) console_state=failed
     console_why="$(grep -a -E '^([A-Za-z_][A-Za-z0-9_.]*(Error|Exception|Expired)|refused|error):|^!!' "$console_err" | tail -n 1 || true)"
     console_why="${console_why:-no error text}"
     note "the Console row was not made (exit $console_rc): $(printf '%s' "$console_why" | sed -E 's#://[^@[:space:]]*@#://***@#g' | cut -c1-200)" ;;
esac
printf 'AROH-CONSOLE deployment=%s state=%s\n' "${console_label:-unknown}" "$console_state"


# ── 9. The evidence ─────────────────────────────────────────────────────────
# Each public host, through Caddy on this VM, so the line proves the TLS
# setup and the routes. --resolve keeps the check on this VM.
say "9. Evidence"
# The MCP host is not in stack.conf. It has the base host of the app host.
MCP_URL="https://mcp.${APP_URL#https://app.}"
codes=""
insecure=()
# A certificate that Caddy signed itself (aroh-tls=internal) is not in the
# trust store. Only then does the check skip the certificate test.
[ "$(tls_mode)" = internal ] && insecure=(-k)
for u in "$APP_URL/" "$OPERATOR_URL/" "$API_URL/health" "$MCP_URL/.well-known/oauth-authorization-server"; do
  h="${u#https://}"; h="${h%%/*}"
  c="$(curl -s "${insecure[@]}" -o /dev/null -w '%{http_code}' -m 20 --resolve "$h:443:127.0.0.1" "$u" || true)"
  codes="$codes $u=$c"
done
gw_version="$(curl -fsS -m 5 http://127.0.0.1:8080/version 2>/dev/null | tr -d '\n' | cut -c1-200 || true)"
printf '\nAROH-DEPLOYED sha=%s%s\n' "$sha" "$codes"

# AROH-PROBE: the database as the deploy left it, read as acb over the private
# address. ssl is this session's own TLS state (pg_stat_ssl). organization has
# no RLS, so the counts see every tenant. The migration ladder itself makes ONE
# organization, slug `default` (infra/postgres/130_org_access_control.sql), so
# a new database reads default_org=1. orgs counts every OTHER organization, and
# with aroh-seed=none, orgs=0 proves that no seed and no person made one yet.
probe_sql() {
  # shellcheck disable=SC2016  # $1 and $POSTGRES_DB expand in the acb shell
  as_acb bash -c '. "$2"; export_names "$1/.env" "${DB_ENV_NAMES[@]}"; psql -X -tA -q -F " " -v ON_ERROR_STOP=1 -d "$POSTGRES_DB"' sh "$APP" "$GCP_DIR/envfile.sh" <<'SQL' | tr -d '\r' | tail -1
SELECT (SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()), (SELECT count(*) FROM schema_migrations),
       (SELECT count(*) FROM organization WHERE slug <> 'default'), (SELECT count(*) FROM organization WHERE slug = 'default');
SQL
}
probe="sql=fail"
if read -r p_ssl p_mig p_org p_def < <(probe_sql) && [[ "$p_mig" =~ ^[0-9]+$ ]] && [[ "$p_org" =~ ^[0-9]+$ ]] \
   && [[ "$p_def" =~ ^[0-9]+$ ]]; then
  probe="sql=ok ssl=$p_ssl migrations=$p_mig orgs=$p_org default_org=$p_def"
fi
printf 'AROH-PROBE sha=%s %s sql_host=%s seed=%s brand=%s base=%s\n' \
  "$sha" "$probe" "$(sql_host)" "$SEED" "$BRAND" "${APP_URL#https://app.}"
[ "$probe" != "sql=fail" ] || fail "AROH-PROBE could not read the database"
[ "${p_ssl:-}" = t ] || fail "AROH-PROBE: the database session is not encrypted"
note "gateway /version: ${gw_version:-no answer}"
note "The app:              $APP_URL"
note "The operator console: $OPERATOR_URL"
