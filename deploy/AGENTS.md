# Deployment

## Purpose
Hostinger VPS deployment scripts, Caddy reverse proxy config, and CI/CD pipeline.

## Key Files
- hostinger/bootstrap.sh -- initial VPS setup (installs uv, validates tokens, writes systemd units)
- hostinger/deploy.sh -- application deployment (Docker, restart services)
- hostinger/README.md -- setup instructions
- hostinger/acb.service -- systemd unit: the docker compose stack, `--profile core` only (WS-49 BH-8)
- hostinger/acb-gateway.service -- systemd unit: FastAPI gateway on :8080
- hostinger/gateway-drain.sh -- the stop step of the gateway. RESUME-5 (`chat_run_continuity.md` §4.12.5) added its first call. It calls `POST /internal/drain/park` once. Then it polls `GET /internal/drain` for up to 60 s. Each call has its own bound. The park time is inside the 60 s. The script always exits 0. Fence: `tests/unit/test_gateway_drain.py`
- hostinger/acb-workbench.service -- systemd unit: Next.js workbench on :3001
- hostinger/acb-operator-console.service -- systemd unit: the staff Operator Console. It is the unit that ran on the box, byte for byte (WS-49 BH-2)
- hostinger/acb-agent-edge.service -- systemd unit: the MCP edge for outside agents on 127.0.0.1:8091 (WS-55 EA-10a). It runs as a systemd `DynamicUser`, never as `acb`, so file permissions close each 0600 file of `acb` to it. systemd loads its own env file as root. Its drop-in `50-hardening.conf` also hides the root `.env`, the workbench tree and the gateway data. The deploy restarts it only when the unit is enabled. Caddy serves it as `mcp.metorite.com`. Spec: `project-docs/specs/external_agent_access.md` §15.3. Fence: `tests/unit/test_agent_edge_deploy.py`
- hostinger/acb-sandbox-broker.service -- systemd unit: the sandbox broker of BH-3c (task 5068). It runs `orchestrator.sandbox_broker_server` as `acb-sandbox`, on `/run/acb-sandbox/broker.sock`. Only this unit holds the docker-remote key. The deploy installs the file and starts nothing. A start with no `/etc/acb/sandbox-broker.env` skips it. Spec: `project-docs/specs/box_hardening.md` §5 BH-3. Fence: `tests/unit/test_unit_hardening.py`
- hostinger/sysusers.d/acb-sandbox.conf -- the sysusers.d file of the `acb-sandbox` user: no shell, home `/var/lib/acb-sandbox`, in no supplementary group (owner decision 2026-12-05, task 5068). The deploy does not install it. The owner installs it in step 2 of the BH-3c runbook
- hostinger/staging/acb-staging-flag -- the root script that sets or clears an allowlisted feature flag in the STAGING `.env` only (HANDOFF H-358). The owner installs it to `/usr/local/sbin` with one sudoers line for `dev`. Root does no file work in it, because each read and write runs as `acb`. It names each key it sets in `/opt/acb/app/.staging-flags`, and `scripts/staging_refresh.sh` step 6 skips those keys. Fences: `tests/unit/test_acb_staging_flag.py` and `tests/unit/test_staging_box.py`
- caddy/ -- Caddy reverse proxy configuration
- gcp/ -- the Aroh test stack on Google Cloud (AROH-2, task 4239): the VM `aroh-app-test` on Cloud SQL. `gcp/README.md` is the runbook. Metorite production never reads this folder, and the folder edits no file of `hostinger/`. It installs the Hostinger units as they are, with `60-aroh-*.conf` drop-ins. Fence: `tests/unit/test_gcp_deploy.py`
- secrets/manifest.json -- the secrets-drop manifest that `scripts/secrets.sh` reads. It holds names, paths and modes, and never a value. Git tracks only this file in `secrets/`. Reference: `docs/secrets_drop.md`
- ../.github/workflows/deploy.yml -- CI/CD: push-to-deploy (lint → test → SSH → deploy → smoke)
- ../.github/workflows/pr-check.yml -- PR validation (lint + test only)

## Conventions
- Bootstrap installs uv, validates GITHUB_TOKEN, and installs `hostinger/acb.service` from the repo. It writes no unit from a heredoc
- Deploy pulls latest, rebuilds Docker images, syncs Python deps, restarts gateway + workbench systemd services
- After its pull, `scripts/vps_apply.sh` runs the pulled commit's own copy of itself one time. It does this when the running copy differs or came from stdin. Every step AFTER the pull runs from the target's own copy. The pull block itself (ownership repair, agents.json backup, fetch, reset) runs from the copy that started. A change to the pull block takes effect on the next apply. It records a sha as applied only when that sha's own copy ran the steps. A step after the pull gets only the env that the `exec` passes. Put a value that the pull step sets into that `exec`. Fence: `tests/unit/test_deploy_reexec.py`
- `scripts/vps_apply.sh` installs every `hostinger/*.service` and `*.timer` file when it changes (BO-23). A unit that is not a repo file is drift
- `scripts/vps_apply.sh` installs every `hostinger/<unit>.service.d/*.conf` drop-in before the first service restart, then runs `daemon-reload` (WS-49 BH-7). It deletes nothing. It never writes a `90-*` name, because `90-*` is a rollback on the box (`scripts/bh2_rollback.sh`). A unit with a changed drop-in gets one restart. Fences: `tests/unit/test_unit_hardening.py` and `tests/unit/test_agent_deps_target.py`
- `hostinger/acb-gateway.service.d/40-agent-site.conf` gives the gateway `/var/lib/acb-gateway` and `/var/cache/acb-gateway`. Agent installs go there, never to the shared venv. Do not set `PYTHONPATH` in any unit
- `hostinger/acb-gateway.service.d/50-hardening.conf` is the gateway sandbox (WS-49 BH-2): NoNewPrivileges, `ProtectSystem=strict`, no Docker socket, no `/run/user`. Its `ReadWritePaths` is the write allowlist of the gateway. A new write path is a reviewed change to the conf AND to `RW_ALLOWLIST` in `tests/unit/test_unit_hardening.py`. Never add `.venv`, `/opt/acb/t2-vendor`, `scripts/` or `deploy/`
- A writer of `/opt/acb/app/.env` must keep its inode, because the gateway sandbox binds that inode at start. Never `sed -i` it and never `mv` a file onto it. In `vps_apply.sh`, use `env_edit_in_place`. An append (`>>`) is fine. Fence: `tests/unit/test_env_inode.py`
- `scripts/vps_apply.sh` runs the BH-2 strict check after its last restart and before the marker. A gateway that is not active, or not sandboxed with no valid rollback, fails the deploy. Fence: `tests/unit/test_bh2_strict_check.py`
- `scripts/bh2_rollback.sh on|off` turns the gateway sandbox off for 72 hours, and on again. Both take the deploy lock. `status` takes none, and `health-watchdog.sh` logs `WARN BH-2 rolled back` on each tick while a rollback is on
- The T2 vendor cache is the constant `/opt/acb/t2-vendor`. The deploy installs it with `--ignore-scripts` and reads no path from `.env`. It removes a `CUSTOM_APPS_T2_VENDOR_DIR` line from `.env`, with a warning
- Docker Compose boots with `--profile core` only (Postgres, Redis). The memory profile (Neo4j) is OFF. WS-49 BH-8 took it out after Neo4j answered on the public internet
- Every published port in `infra/docker-compose.yml` binds to the literal `127.0.0.1`. Docker port rules go around ufw. Fence: `tests/unit/test_compose_ports_local.py`
- Every published port in every tracked compose file binds to the literal `127.0.0.1`. That includes `apps/services/meeting_bot/docker-compose.yml`, which also needs `MEETING_BOT_TOKEN` to start
- Neo4j has no default password in compose. Its guard reads only the env. An existing data volume keeps its stored password, so read `hostinger/README.md` (Memory system) before you turn Neo4j on again. `NEO4J_PASSWORD` goes to the box through `scripts/secrets.sh`
- Neo4j is required for Graphiti bi-temporal knowledge graph (GRAPHITI_ENABLED=true)
- A root unit runs only root-owned files (WS-49 BH-6). `acb-backup`, `acb-health-watchdog` and `acb.service` run the root copy at `/usr/local/lib/acb`, never the checkout. `hostinger/root_lib_files.txt` lists each file of the copy. `scripts/vps_apply.sh` writes the copy from `git archive "$DEPLOY_TARGET_SHA"`, and only while no BH-2 rollback is on. To give a root unit a new script, add its line to that list. Fence: `tests/unit/test_root_units_root_owned.py`
- A root unit loads `/etc/acb/root.env` (root:root 0600), never a `.env` under `/opt/acb`. `scripts/root_env.sh` builds it from the names of `hostinger/root_env_names.txt` only. Add a name there only when the backup or the compose file reads it. Every compose call of the deploy goes through `acb_compose` in `vps_apply.sh`. It names `/usr/local/lib/acb/infra` as the project dir and root.env as the env file
- The values in root.env still come from the acb-writable `.env`. So `scripts/backup_db.sh` trusts no value it takes (WS-49 BH-6a). A root run starts again under `env -i` with an allow list. Add a name to that list only with a class in the script header. Off-box names, and the pins of the database server (`BACKUP_PG_HOST` and the rest), come from `/etc/acb/backup-offbox.env` only. An `Environment=` line cannot pin a name, because an `EnvironmentFile=` value wins over it. `acb-backup.service` keeps the `UnsetEnvironment=` block as a second layer. `acb.service` starts docker under `env -i`, with `-p acb`. Fence: `tests/unit/test_backup_env_values.py`
- **LLM routing: gateway /v1/chat/completions reads keys from encrypted Postgres — no separate proxy**
- Provider keys live in the encrypted `provider_keys` table; seeded from `.env` on first boot
- Next.js workbench is rebuilt (`npm ci && npm run build`) and restarted on every deploy
- Caddy handles SSL termination and routing
- The `reverse_proxy` of `api.metorite.com` strips `X-User-Email`, `X-User-Role`, `X-Actor-Via` and the three `X-Agent-*` headers (WS-55 EA-10b). Every internal caller reaches the gateway on loopback. A change to these lines is gate (a), fenced by `tests/unit/test_caddy_auth_gate.py`
- CI/CD deploys to production ONCE A DAY, at 21:30 UTC, and on a manual run of `deploy.yml`. A push to main moves the `staging` ref only (WS-38, `project-docs/specs/staging_and_daily_release.md`). PRs run lint and tests only
- The home box starts the daily release (D178, CIV-13). Its user timer dispatches `deploy.yml` with `nightly=true` (`scripts/home_server/nightly_release.sh`). A nightly dispatch obeys `RELEASE_HOLD` and the window, and cannot skip the tests. A night ships once. A plain dispatch behaves as before. GitHub's cron is the backup. Fences: `tests/unit/test_daily_release.py` and `tests/unit/test_nightly_release_box.py`
- SSH key for CI/CD must be a dedicated key (not a developer personal key)
