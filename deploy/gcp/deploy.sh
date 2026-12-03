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
#   5. the databases (db_init.sh), as acb,
#   6. the two Next.js builds, as acb, when the commit changed,
#   7. the services, in order, each waited for. The MCP edge comes last,
#      and it runs dark (AROH-7b, task 4927): its failure does not stop
#      the deploy. Its checks run at step 4, before anything changes,
#   8. the demo seed, once: two made-up organizations, as dev_up.sh seeds,
#      and nothing at all when the metadata says aroh-seed=none (production),
#   9. the evidence: the SHA and each public URL with its HTTP code
#      (AROH-DEPLOYED), then the database read (AROH-PROBE). Step 7 prints
#      the edge line (AROH-EDGE).
#
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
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
say "Deploying ${sha:0:12}"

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
systemctl restart acb.service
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
edge_deny="$(systemctl show -p IPAddressDeny --value acb-agent-edge.service)"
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

# ── 5. The databases ────────────────────────────────────────────────────────
say "5. The databases"
as_acb env APP_DIR="$APP" bash "$GCP_DIR/db_init.sh"

# ── 6. The Next.js builds ───────────────────────────────────────────────────
# A build runs only when the commit changed, so a plain reboot is quick. The
# heap is the one of scripts/vps_apply.sh (NEXT_BUILD_HEAP_MB). BRAND goes to
# the build, because next.config inlines it as NEXT_PUBLIC_BRAND. The stamp
# holds the brand too, so a change of brand builds again.
build_next() {  # DIR NAME
  local dir="$1" name="$2" stamp="$1/.aroh-build-sha"
  if [ -f "$dir/.next/BUILD_ID" ] && [ "$(cat "$stamp" 2>/dev/null || true)" = "$sha $BRAND" ]; then
    note "$name: built for ${sha:0:12} before, kept"
    return 0
  fi
  as_acb bash -c "cd '$dir' && PATH=/usr/local/bin:\$PATH npm ci --no-audit --no-fund --loglevel=error"
  as_acb bash -c "cd '$dir' && PATH=/usr/local/bin:\$PATH BRAND='$BRAND' NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=3072 timeout -k 60 1800 npm run build"
  [ -f "$dir/.next/BUILD_ID" ] || fail "$name: no .next/BUILD_ID after the build"
  as_acb sh -c "printf '%s\n' '$sha $BRAND' > '$stamp'"
  note "$name: built (BRAND=$BRAND)"
}
say "6. The Next.js builds"
build_next "$APP/workbench/control_plane" "the app"
build_next "$APP/workbench/operator_console" "the operator console"

# ── 7. The services ─────────────────────────────────────────────────────────
say "7. The services"
systemctl restart acb-customer-console.service
wait_ready acb-customer-console http://127.0.0.1:8090/health 90
systemctl restart acb-gateway.service
wait_ready acb-gateway http://127.0.0.1:8080/health 120
systemctl restart acb-workbench.service
wait_up acb-workbench http://127.0.0.1:3001/ 90
if [ "$(cat "$AROH_RUN/acb-workbench.code")" = 503 ]; then
  prefix="$(md instance/attributes/aroh-secret-prefix)"
  note "The app answers 503: it has no sign-in provider. Add the secrets"
  note "${prefix:-aroh-test}-auth-google-id and ${prefix:-aroh-test}-auth-google-secret (README.md §6), then redeploy."
fi
systemctl restart acb-operator-console.service
wait_ready acb-operator-console http://127.0.0.1:3002/ 90

# The MCP edge (AROH-7b, task 4927). Its env file sets no
# AGENT_ACCESS_ENABLED, so it is DARK: every route answers 404, and a 404
# counts as up. It restarts LAST, after the two surfaces that people use.
# While it is dark, an edge that does not come up does NOT stop the deploy:
# the step prints AROH-EDGE state=failed and the journal, and the later
# steps (the seed, the first org and the probes) still run.
# ⚠️ The day agent access turns on, this must change. The gateway checks
# the stamp that the edge signs, so the edge must restart right after the
# gateway again (as scripts/vps_apply.sh does), and its failure must stop
# the deploy again.
edge_url=http://127.0.0.1:8091/.well-known/oauth-authorization-server
edge_state=failed
edge_code=none
systemctl restart acb-agent-edge.service || true
for _ in $(seq 1 60); do
  edge_code="$(curl -s -o /dev/null -w '%{http_code}' -m 5 "$edge_url" 2>/dev/null || true)"
  [[ "$edge_code" =~ ^[234][0-9][0-9]$ ]] && break
  sleep 1
done
if [[ "$edge_code" =~ ^[234][0-9][0-9]$ ]] && systemctl is-active --quiet acb-agent-edge.service; then
  edge_state=active
  note "acb-agent-edge answers $edge_code on $edge_url"
else
  journalctl -u acb-agent-edge --no-pager -n 40 >&2 || true
  note "acb-agent-edge did not come up (http=${edge_code:-none}). The edge is dark, so the deploy goes on."
fi
printf 'AROH-EDGE state=%s http=%s\n' "$edge_state" "${edge_code:-none}"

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
  note "no seed: aroh-seed=none. The first organization is made in the operator console."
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
