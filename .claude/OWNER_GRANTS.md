# Owner grants (D45)

Grant lines are written by the OWNER, by hand, in their own editor — never by
an agent. `plan-guard.mjs` refuses every agent write to this file, and that
refusal is itself **not grantable**: a grant can only originate here, from a
human. In-chat permission is NOT a grant; this file is.

Format — one line per grant, valid for the stated **local day** only:

    ALLOW YYYY-MM-DD <gate-id> — free-text reason

Gate ids (defined in `.claude/hooks/plan-guard.mjs`):

| id | unlocks |
|---|---|
| `deploy` | deploy scripts, migration runner, SSH to a host |
| `secrets` | reading `.env` files |
| `env-write` | writing `.env` files |
| `deploy-write` | writing under `deploy/` |
| `force-push` | force push |
| `history-rewrite` | filter-branch / hard reset to origin |
| `enforcement-flip` | flag flips registered in work_plan §6 |
| `permission-mode-flip` | AGENT_PERMISSION_MODE |

Example (expires at the end of that local day; stale lines are inert —
delete them when convenient):

    ALLOW 2026-01-01 deploy — example only, this date is long past

`work_plan.md` §6 remains the registry of what is gated and why; **D45**
records this protocol; `plan-guard.test.mjs` is the fence.

ALLOW 2026-08-19 deploy — new VPS bring-up

ALLOW 2026-08-21 deploy — apex landing-page go-live

ALLOW 2026-08-21 deploy-write — customer console deploy wiring

ALLOW 2026-08-21 secrets — read box .env for the tenant Supabase DSN + config

ALLOW 2026-08-21 env-write — write the console + gateway .env for setup

ALLOW 2026-08-21 enforcement-flip — mint+land cc_depl key, arm resolve, flip SELF_SERVE_SIGNUP for customer-#1 go-live

ALLOW 2026-08-22 deploy — merge/deploy PRs, onboard customer #1, verify on box
ALLOW 2026-08-22 deploy-write — deploy the CP-8 operator console unit
ALLOW 2026-08-22 env-write — CP-8 operator-console env on the box
ALLOW 2026-08-22 secrets — copy console operator token to wire the operator console
ALLOW 2026-08-23 deploy — go-live Phase 0 + H3 rehearsal on a prod-dump restore
ALLOW 2026-08-23 secrets — read tenant DATABASE_URL for the migration/rehearsal run
ALLOW 2026-08-23 enforcement-flip
ALLOW 2026-08-23 env-write — go-live Phase 1: repoint DATABASE_URL to acb_app + set IDENTITY_CUTOVER

ALLOW 2026-08-24 deploy — merge + deploy CP-2d email OTP to prod
ALLOW 2026-08-24 secrets — read box env to verify OTP wiring
ALLOW 2026-08-24 env-write — set EMAIL_OTP_ENABLED on the box
ALLOW 2026-08-24 enforcement-flip — arm email OTP sign-in

ALLOW 2026-08-24 deploy — rebuild operator console for H-17 (PR #71 banner + PR #72 button)

ALLOW 2026-08-25 deploy — CP-2h slice 

ALLOW 2026-08-25 deploy — go-live
ALLOW 2026-08-26 deploy-write — pull unit for WS-25

ALLOW 2026-08-28 deploy — autonomous deploy and operator console bring-up
ALLOW 2026-08-28 deploy-write — commit the console unit and Caddy block (H-75)
ALLOW 2026-08-28 secrets — read the box .env for the Console DSN
ALLOW 2026-08-28 env-write — set the OPERATOR_* values on the box

ALLOW 2026-08-29 deploy — diagnose the deploy convergence failure, verify the console
ALLOW 2026-08-29 deploy-write — commit the console unit + Caddy block (H-75)

ALLOW 2026-08-31 deploy — merge and deploy PR #198 (Projects UI/UX)
ALLOW 2026-08-31 deploy-write — commit the H-13 deploy.sh and health-watchdog.sh patches
ALLOW 2026-08-31 deploy — merge and deploy PR #198
ALLOW 2026-09-01 deploy — merge and deploy PRs #205-#210

ALLOW-UNTIL 2026-12-30 deploy — dev phase: autonomous ssh, deploy scripts, migration runner
ALLOW-UNTIL 2026-12-30 secrets — dev phase: read .env on the box
ALLOW-UNTIL 2026-12-30 env-write — dev phase: write .env on the box
ALLOW-UNTIL 2026-12-30 deploy-write — dev phase: write under deploy/
ALLOW-UNTIL 2026-12-30 enforcement-flip — dev phase: flip feature flags
ALLOW-UNTIL 2026-12-30 guard-write — dev phase: repair guard false positives
CADDY-AUTH-APPROVED 3c8217ffb4fa3fc9d049ee170ec057c7f65fee739ba9a167573a96aaba5dce21
CADDY-AUTH-APPROVED c660e124038d896ac654adee14cd45cacb90f282e736c4d5dc6b5643f1779c24
ALLOW-UNTIL 2026-12-15 deploy-write — Aroh production deploy config (AROH-7, task 4257)
CADDY-AUTH-APPROVED 5e15053d61e25c3e29e5b5bcd1b2c5c1cbf7c4f1a50ae40dbd3836bc0a151265
