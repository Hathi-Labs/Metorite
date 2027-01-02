"""Centralised env-driven settings. One source of truth for every service."""
from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import SettingsConfigDict

from acb_common.flag_registry import FlagRegistry


class Settings(FlagRegistry):
    """Loaded from environment + .env at process start."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Runtime
    #
    # ⚠️ THE DEFAULT IS "prod" BECAUSE AN ABSENT VALUE MUST FAIL CLOSED.
    # It read "dev" until 2026-09-01, and that one word published the
    # whole API schema to the internet. `docs_enabled()` returns
    # `env == "dev"`, and FastAPI mounts Swagger/ReDoc as plain Starlette
    # routes that the app-level auth dependency cannot reach. So this
    # value is the ONLY guard those routes have. Nothing in the deploy
    # set it, so production ran on the default and served
    # `/openapi.json` (1121924 bytes) and `/docs` to anyone. See H-90.
    #
    # The fix is the DIRECTION, not the value. Forgetting the variable
    # used to mean EXPOSED. It now means SAFE, and a wrong guess costs a
    # developer their local Swagger instead of costing us the attack
    # surface.
    #
    # ⚠️ LOCAL DEV IS UNCHANGED: `.env.example` ships `ACB_ENV=dev`, so
    # anyone who copies the template still gets docs. Only the ABSENCE
    # of a value changed meaning.
    #
    # Fence: `test_acb_env_defaults_to_prod` in tests/unit/test_smoke.py.
    acb_env: Literal["dev", "staging", "prod"] = "prod"
    log_level: str = "INFO"

    # The brand (AROH-3, task 4240): `metorite` (the default) or `aroh`. An
    # empty or unknown value reads as Metorite. Read it through
    # `acb_common.brand.current_brand()`, never here. A change needs a
    # restart: the flag reload does not re-read it. Fence:
    # tests/unit/test_brand_layer.py.
    brand: str = "metorite"

    # Postgres
    database_url: str = Field(
        default="postgresql+psycopg://acb:acb_dev_change_me@localhost:5432/acb"
    )
    # Seconds libpq waits to ESTABLISH a connection before giving up. Bounds the
    # worst case for every DB caller so a slow/firewalled DB host (or a
    # best-effort audit write) can never hang an agent indefinitely — it fails
    # fast and the caller's error handling takes over. Only the CONNECT phase is
    # capped, not query duration; a healthy local DB connects in <100ms so this
    # never trips in normal operation.
    db_connect_timeout: int = 10

    # Size of the ONE shared async pool per process (acb_common.db, BO-10).
    # Ceiling = db_pool_size + db_max_overflow = 30 connections from a process.
    #
    # 🔴 **THIS WAS 10 + 20 = 30, AND THE POOLER IN FRONT ALLOWS 15.**
    #
    # The note here used to say to raise these once you "have raised
    # `max_connections` (or put PgBouncer in front)". A pooler WAS put in
    # front — Supabase's, in session mode — and its budget is SMALLER than the
    # stock Postgres 100 this arithmetic assumed. Nobody came back to lower the
    # number, so the gateway was configured to open twice what it is allowed.
    #
    # Measured on production 2026-09-20:
    #
    #     asyncpg.exceptions.InternalServerError: (EMAXCONNSESSION) max
    #     clients reached in session mode — max clients are limited to
    #     pool_size: 15
    #
    # `resolve_identity` swallowed that and returned "no organization", so a
    # signed-in owner was told they belong to no organization while looking at
    # their own board. Eleven refusals in six hours, in bursts, because one
    # page load fires ten parallel reads.
    #
    # ⚠️ **12, not 15.** The pooler's cap counts EVERY client of that database,
    # and the gateway is not the only one — a migration run, a `psql` and the
    # backup job each need a slot. Sitting exactly on the ceiling means the
    # next admin command is what breaks a member's page.
    #
    # ⚠️ **Exhaustion now WAITS instead of failing.** SQLAlchemy queues on a
    # full pool up to `db_pool_timeout`, so the visible cost of this ceiling is
    # latency, not an error — the right trade for a limit we sit near.
    #
    # ⚠️ **Do NOT "fix" this by moving to the transaction-mode port (6543).**
    # That raises the client cap and also requires `statement_cache_size=0`
    # (see `db_statement_cache_size` below), and `SET LOCAL` semantics want
    # re-verifying against it. Session mode is what this deployment is
    # verified against; changing ports is its own decision, not a knob turn.
    #
    # 🔴 **2026-10-06: the 12 above left out the SECOND engine.** The sync
    # engine of `acb_graph` (the chat paths: `routes/chat.py`, `rooms.py`,
    # `routes/agent.py`) had no pool settings, so it took SQLAlchemy's 5 + 10.
    # One gateway process could ask the pooler for 12 + 15 = 27 clients.
    # Production logged `EMAXCONNSESSION` 249 times in one hour on 2026-10-05,
    # and a member of the second organization got the failures.
    #
    # The budget now holds BOTH engines of the one process: async 7 + 2 = 9,
    # sync (`db_sync_*` below) 2 + 1 = 3, so 12 in all.
    #
    # 🔴 **2026-10-13: the MCP edge takes ONE more slot (WS-55 EA-10).** The
    # unit `acb-agent-edge` is a second process on the same pooler. Its env
    # file pins `DB_POOL_SIZE=1` and `DB_MAX_OVERFLOW=0`, and it never builds
    # the sync engine (external_agent_access.md §15.3). So the database sees
    # 12 + 1 = 13 of 15. The headroom is now 2: a migration and the backup job
    # can run together, and an ad-hoc `psql` waits while both run. These
    # defaults are the GATEWAY's. Do not raise them without taking a slot
    # from somewhere else. Fences: `TestThePoolCeilingFitsThePoolerInFront`
    # in `tests/unit/test_db_engine_seam.py` (one process, and the gateway
    # plus the edge).
    db_pool_size: int = 7
    db_max_overflow: int = 2

    # H-390: how many of the connections above BACKGROUND work may hold at one
    # time (acb_common.db.mark_background). Sync, rule, classify and embed jobs
    # share the ONE pool with member reads. On 2026-10-22 they filled it
    # ("QueuePool limit of size 7 overflow 2") and a member read answered 503.
    # The pooler budget is full, so a second pool is not possible. This cap
    # keeps (pool + overflow - cap) connections for members: 9 - 4 = 5.
    # The cap counts tasks that hold a slot, not connections: one task may
    # hold several sessions. Fence: tests/unit/test_db_background_lane.py.
    db_background_max: int = 4

    # H-249 (WS-29): what `tenant_session` does when its transaction is
    # aborted at the clean end of a block. That happens when a caller swallows
    # a failed statement. The commit then commits nothing. `log` (the default)
    # only logs `db.tenant_session_aborted`, and the commit runs as before.
    # `raise` logs, rolls back and raises `TenantTransactionAborted`. Any other value reads as
    # `log`. The one reader is `tenant_session_abort_mode` below. The flag
    # needs a restart (`docs/flag_reload.md`). A value on a box is the grant
    # `enforcement-flip`. Fence: tests/unit/test_tenant_session_aborted_r8.py.
    tenant_session_abort_mode: str = "log"

    # Task 574 (WS-2d, BO-8): what a service does at start when a secret that
    # it needs is empty or public (`docs/secrets_drop.md` §6). `shadow` (the
    # default) logs `secrets.unusable` with the setting NAME and starts.
    # `enforce` refuses to start. Any other value reads as `shadow`, and
    # `ACB_ENV=dev` checks nothing. The one reader is
    # `secret_startup_check_mode` below, and the one check is
    # `acb_auth.secret_check.check_startup_secrets`. It is read at start only,
    # so a change needs a restart of each unit (`docs/flag_reload.md`). A flip
    # to `enforce` on a box is the grant `enforcement-flip`, and only after
    # that unit's shadow line reads `unusable=0`.
    # Fence: tests/unit/test_secret_startup_check.py. In that file,
    # `test_the_mode_has_one_reader` fails when another module reads the mode.
    secret_startup_check: str = "shadow"

    # Task 691 (H-281, WS-49 BH-1): what the import gate of an agent's
    # `agents.py` does with a process spawn that is off the env allowlist
    # (`acb_skills.wrapper_env`). `shadow` (the default) leaves the function
    # as it is and logs `loader.wrapper_would_refuse` with the path, the
    # function, the line and the reason. `enforce` turns the function off,
    # and a module-level spawn fails the load. Both modes upgrade the old
    # auto-sync template shapes. Any other value reads as `shadow`, with a
    # warning. The one reader is `agent_env_gate_mode` below. A unit reads it
    # through the cached settings, so a change needs a restart
    # (`docs/flag_reload.md`). A flip to `enforce` is the grant
    # `enforcement-flip`, and only after the shadow lines have been read.
    # Fence: tests/unit/test_old_wrapper_upgrade.py.
    agent_env_gate: str = "shadow"

    # The pool of the sync `acb_graph` engine. It counts against the SAME
    # pooler budget as the async pool above (see the note there).
    db_sync_pool_size: int = 2
    db_sync_max_overflow: int = 1

    # How long a caller waits for a free connection before giving up.
    #
    # SQLAlchemy's default is 30s. With a ceiling this close to the pooler's,
    # queueing is ORDINARY rather than exceptional — and a request that hangs
    # for half a minute and then fails is worse for the person than one that
    # fails quickly, because they have already reloaded, which costs another
    # slot.
    db_pool_timeout: int = 10

    # asyncpg's prepared-statement cache size, passed through to the driver
    # when set (acb_common.db.engine_connect_args). Leave None for the driver
    # default. Set 0 when DATABASE_URL points at a TRANSACTION-mode pooler
    # (PgBouncer / Supabase :6543): server-side prepared statements outlive
    # the transaction there and collide across pooled clients. Session-mode
    # pooling and direct connections need no override.
    db_statement_cache_size: int | None = None

    # Redis (event bus)
    redis_url: str = "redis://localhost:6379/0"

    # LiteLLM SDK routing — gateway /v1/chat/completions endpoint.
    # All LLM calls use the litellm Python SDK directly (no separate proxy).
    litellm_base_url: str = "http://127.0.0.1:8080"
    litellm_master_key: str = "sk-local"
    # SERVICE IDENTITY token — proves a caller *is* the platform and grants
    # full authority (acb_auth.require_internal_auth / SERVICE_ACCESS). Reads
    # GATEWAY_INTERNAL_TOKEN. Distinct from litellm_master_key ON PURPOSE:
    # the LLM key is handed to every agent's BYOK client, so while the two
    # were one value any agent could authenticate as the platform (BO-2
    # residual #4). There is NO fallback to litellm_master_key (WS-24b,
    # 2026-11-06). Unset fails closed outside ACB_ENV=dev: no Bearer is
    # service identity, and require_internal_auth answers 401.
    #
    # Never hand this to a /v1 client — use `llm_api_key` below.
    gateway_internal_token: str = ""

    # Master encryption key for the provider key store (ADR-008).
    # Generate: python -c "import secrets; print(secrets.token_urlsafe(32))"
    # This is the ONLY secret that must be set — all provider keys are encrypted
    # in Postgres with this key.  Falls back to ACB_MASTER_KEY env var.
    acb_master_key: str = ""

    # LLM provider keys (DEPRECATED — use the key store via /settings/llm/key API).
    # Kept as fallback for bootstrap only; acb_llm prefers the key store.
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""     # console.anthropic.com — Claude models
    openrouter_api_key: str = ""    # openrouter.ai — 200+ models via one key
    deepseek_api_key: str = ""      # platform.deepseek.com — DeepSeek V3 / R1
    groq_api_key: str = ""          # console.groq.com — free tier, very fast inference
    mistral_api_key: str = ""       # console.mistral.ai
    together_api_key: str = ""      # api.together.ai — 100+ open-source models

    # Gateway
    gateway_host: str = "0.0.0.0"
    gateway_port: int = 8000
    gateway_session_secret: str = "change-me-dev-only"
    allowed_email_domain: str = "fracktal.in"
    #: Public origin of the gateway itself, e.g.
    #: "https://api.metorite.com". Set this when the platform
    #: hands an inbound URL to an external system (a workflow's webhook
    #: trigger): those callers must reach the gateway's own public route
    #: directly, NOT the control-plane proxy, which re-serializes bodies
    #: (breaking HMAC) and drops non-JSON payloads. Empty = the UI shows the
    #: path and says the origin is unconfigured rather than inventing one.
    public_api_base_url: str = ""
    #: CRM-M10 S5 (task 4938): the public origin of the hosted forms, e.g.
    #: "http://localhost:8400" on the local stack. Empty = the forms host of
    #: the brand. The one reader is ``acb_common.brand.forms_base_url``. It is
    #: not ``public_api_base_url``: the forms host is a host of its own.
    forms_public_base_url: str = ""

    #: STU-O1 (task 1506): the proxies that may set ``X-Real-IP`` for the
    #: public door, as a comma list of addresses or networks. A loopback peer
    #: may always set it. Empty by default: any other peer counts by its own
    #: address. The one reader is ``gateway.public_door.client_address``.
    public_door_trusted_proxies: str = ""

    # ⚠️ The three CLICKUP_* settings were REMOVED 2026-08-24 by D52 (board
    # WS-39 S1): ClickUp is retired outright and Metorite is the
    # project-management system of record. Do not re-add them — a settings
    # field is how a connector grows back.

    # Zoho CRM (Phase 0)
    zoho_client_id: str = ""
    zoho_client_secret: str = ""
    zoho_refresh_token: str = ""
    zoho_api_domain: str = "https://www.zohoapis.com"
    zoho_accounts_url: str = "https://accounts.zoho.com"
    zoho_region: str = "in"
    zoho_webhook_secret: str = ""        # HMAC secret for /webhooks/zoho (WBS 1.1)

    # CRM ⟷ Zoho two-way sync (spec crm_app.md §7.1, D-CRM-7). Gates ONLY the
    # scheduled loop the gateway lifespan registers (routes/crm/sync_zoho.py);
    # POST /crm/sync/zoho runs one cycle regardless, because a hand-run cycle
    # is an explicit admin act. Ships OFF: ON means the platform WRITES the
    # live Zoho tenant unattended — pushing native edits up and propagating
    # deletes both ways. Flipping it is an OWNER-GATE act (work_plan.md §6).
    crm_zoho_sync: bool = False

    # CRM auto-lead from inbound email (spec crm_app.md §9 WS-26d-autolead,
    # D-CRM-9). Gates ONLY the CRM step inside
    # `routes/email/scheduler_hooks.py::process_new_mail`, and the gate is read
    # BEFORE the step is entered, so with this off no CRM code runs and no CRM
    # query is issued on the mail path at all. Ships OFF: ON means unknown
    # inbound senders become `crm_leads` rows unattended — each born
    # `zoho_dirty`, i.e. queued for the LIVE Zoho tenant on the next sync cycle,
    # with no confirmation card anywhere on a scheduler hook and no delete tool.
    # Flipping it is an OWNER-GATE act (work_plan.md §6 (b)).
    crm_auto_lead: bool = False

    # ── The CRM kill switch (WS-53 CRM-0, 2026-10-11) ───────────────────────
    #
    # The `/crm` API serves an organization only when both settings allow it.
    # Spec: project-docs/specs/crm_platform.md, the CRM-0 row.
    #
    # `crm_enabled` is the kill switch, default OFF. `crm_orgs` lists the
    # organization ids that may reach `/crm`, with a comma between ids. `*`
    # allows each organization with a bound tenant. An empty list allows no
    # organization. An organization outside the list gets 404 on each `/crm`
    # route, so the CRM agent gets the same 404.
    #
    # The one reader of both is `gateway.routes.crm.flags`. It takes the
    # organization from the server-side `UserContext`, never from request
    # input. `env_guard` refuses each `CRM_*` name on each Integrations write,
    # so only the env file of the box sets them. Restart the gateway after a
    # change.
    #
    # 🔴 A flip on a box is gate `enforcement-flip`. The switch stays OFF for
    # each organization until CRM-T4 merges. Fence:
    # tests/unit/test_crm_kill_switch.py.
    crm_enabled: bool = False

    # ── The CRM mirror (WS-53 CRM-Z2, 2026-10-11) ───────────────────────────
    #
    # `crm_mirror` is the kill switch of the Zoho connection routes
    # (`/crm/connection*` and `/crm/oauth/zoho/callback`), default OFF. With it
    # off each of those routes answers 404, on top of the `CRM_ENABLED` check.
    # The one reader is `gateway.routes.crm.flags`.
    #
    # `crm_zoho_client_id` and `crm_zoho_client_secret` are Metorite's OWN Zoho
    # OAuth client (docs/ZOHO_OAUTH_SETUP.md). A customer never sets them. The
    # one reader is `gateway.routes.crm.connection`. With either unset, the
    # start route answers 503 `zoho_not_configured`. The secret never goes in a
    # log line or a response.
    #
    # 🔴 A flip of `CRM_MIRROR` on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_crm_kill_switch.py, tests/unit/test_crm_connection.py.
    crm_mirror: bool = False
    # `crm_answer_check` (WS-53 CRM-Q29, 2026-10-17) is the number check of
    # a chat answer that read a CRM tool (`crm_platform.md` §18.11.2):
    # `off` (the default), `shadow` (check at the end of the answer and log
    # the count of mismatches, no hold and no retry) or `on` (hold each
    # answer, check it, one retry, then a fallback). Any other value reads as
    # `off`. The one reader is `crm_answer_check_mode` below.
    # A value on a box is the grant `enforcement-flip`. Fence:
    # tests/unit/test_crm_answer_check.py.
    crm_answer_check: str = "off"
    # `find_claim_check` (WS-FIND FIND-7, `find_engine.md` §5.5 and §8) is the
    # "not found" check of a chat answer: `off` (the default), `shadow` (log
    # one line for an answer that says a record does not exist with no pass 2
    # of `search_company` in the turn, no hold and no retry) or `on` (hold the
    # answer and give the chat one more pass, the one retry of the run). Any
    # other value reads as `off`. The one reader is `find_claim_check_mode`
    # below. It is not a `*_ORGS` or `*_MODES` key, so a change needs a
    # restart. `shadow` is AGENT-SAFE. `on` is the grant `enforcement-flip`,
    # after 7 days of shadow (D-FIND-8). Fence: tests/unit/test_answer_not_found.py.
    find_claim_check: str = "off"

    # `tool_result_spill` (CTX-1, Metorite #825, `one_assistant_context.md`
    # §7.1) keeps a large tool result out of the prompt: the model reads a
    # preview and a handle, and `read_tool_result` pages the rest. `off` (the
    # default), `shadow` (log one `tool_result.size` line per result, change
    # nothing the model sees) or `on`. Any other value reads as `off`. The
    # one reader is `tool_result_spill_mode` below. A value on a box is the
    # grant `enforcement-flip`. Fence: tests/unit/test_tool_result_spill.py.
    tool_result_spill: str = "off"
    # A result longer than this many characters spills (mode `on`).
    tool_result_spill_chars: int = 60000
    # The preview keeps about this many characters of the head of a result.
    tool_result_preview_chars: int = 16000

    # ── The My Day loop (WS-58 MD-5b, 2026-10-14) ───────────────────────────
    #
    # `my_day_loop_enabled` is the switch of the `my_day` loop, default OFF
    # (`my_day_feed.md` §8.4 item 10). `CRM_MIRROR` is the default-off
    # precedent. With it off, the loop starts no task and the feed read writes
    # no active set (item 22). The one reader is
    # `gateway.my_day_loop.loop_enabled`, and main.py never reads it.
    # A flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_my_day_loop.py.
    my_day_loop_enabled: bool = False

    # ── Reach: Metorite messages a member first (WS-59 RE-1a, 2026-10-14) ───
    #
    # `reach_enabled` is the switch of the Reach loop and its two routes,
    # default OFF. `reach_orgs` lists the organization ids that may reach,
    # with a comma between ids. Empty allows none, and there is no `*`.
    # `reach_members` lists the member emails of the demo allowlist. Empty
    # allows nobody. `reach_daily_cap` is the most interrupts one member gets
    # in one local day. `reach_brief_template` is an approved Meta template
    # name for a brief outside the 24-hour window. Empty sends no template.
    # `reach_needs_you_template` (RE-2a) is an approved Meta template for an
    # interrupt outside the window. Empty holds the interrupt until the member
    # next writes to the bot. `reach_template_language` is the language code
    # of both templates.
    # The one reader is `gateway.reach.flags`. A flip on a box is gate
    # `enforcement-flip`. Spec: project-docs/specs/proactive_reach.md.
    # Fence: tests/unit/test_reach_loop.py.
    # ── The artifact registry (WS-60 AM-1, 2026-10-15) ──────────────────────
    #
    # `artifact_registry_enabled` turns on the one register hook in the blob
    # store and the two read routes under /artifacts, default OFF. With it
    # off, no row lands in `artifacts` and the routes answer 404. The one
    # reader is `acb_memory.artifacts.enabled`. A flip on a box is gate
    # `enforcement-flip`. Spec: project-docs/specs/artifact_management.md
    # §11 AM-1. Fence: tests/unit/test_artifact_registry.py.
    artifact_registry_enabled: bool = False

    # ── The object store (MT-1g-1, D108, 2026-10-20) ─────────────────────────
    #
    # `object_store_enabled` turns on the one seam to object storage,
    # `acb_common.object_store`, default OFF. Off, every caller keeps its old
    # place (a column or the box's disk). The store is Supabase Storage
    # through its S3 endpoint, one private bucket for each environment.
    #
    # Two ways to sign in, and the seam picks by what is set:
    #   * Supabase (production, staging): `object_store_supabase_url`,
    #     `object_store_auth_email` and `object_store_auth_password` name the
    #     files user. The seam asks Supabase Auth for a JWT and sends it as
    #     the S3 session token. `object_store_access_key_id` holds the project
    #     ref and `object_store_secret_access_key` the anon key, as BH-4 does.
    #   * A plain key pair (a local MinIO, the tests): only the two key
    #     fields. The seam refuses this on a `*.supabase.co` endpoint,
    #     because a Supabase S3 key opens every bucket, backups too (D108).
    # The password and the keys are secrets: `scripts/secrets.sh`, never chat.
    # Spec: project-docs/specs/saas_multitenancy.md MT-1g. Fence:
    # tests/unit/test_object_store.py.
    object_store_enabled: bool = False
    # `s3` (the default, the two ways above) or `gcs` (AROH-6, task 4243):
    # Google Cloud Storage with the VM's attached service account and no stored
    # key. With `gcs`, only the bucket is read. Another value turns the store
    # off. Fence: tests/unit/test_object_store_gcs.py.
    object_store_backend: str = "s3"
    object_store_endpoint: str = ""
    object_store_region: str = "us-east-1"
    object_store_bucket: str = ""
    object_store_access_key_id: str = ""
    object_store_secret_access_key: str = ""
    object_store_supabase_url: str = ""
    object_store_auth_email: str = ""
    object_store_auth_password: str = ""
    # The largest object one put accepts. A caller may set a lower cap.
    object_store_max_object_mb: int = 512

    # ── Calendar reminders (WS-66 RM-1, D114, 2026-10-25) ───────────────────
    #
    # `calendar_reminders` is the switch of the reminder store, default OFF.
    # With it off, each route under `/projects/my/reminders` answers 404 and
    # writes nothing. `/version` carries the value as `calendar_reminders`.
    # The one reader is `reminders_enabled()` in
    # gateway/routes/projects/reminders.py. The browser half is
    # `NEXT_PUBLIC_CALENDAR_REMINDERS` (RM-5). Spec
    # project-docs/specs/calendar_events_reminders.md §9. A flip on a box is
    # gate `enforcement-flip`. Fence: tests/unit/test_reminders_r8.py.
    calendar_reminders: bool = False

    # ── Calendar events (WS-CAL CE-4, D138, 2026-10-31) ─────────────────────
    #
    # `calendar_events` is the switch of the event store, default OFF. With
    # it off, each route under `/tasks/calendar/entries` answers 404 and
    # writes nothing, and `GET /projects/my/calendar` gives the body of today
    # with no `entries` key. `/version` carries the value as
    # `calendar_events`. The one reader is `events_enabled()` in
    # gateway/routes/tasks/entries.py. The browser half is
    # `NEXT_PUBLIC_CALENDAR_EVENTS` (CE-5). Spec
    # project-docs/specs/calendar_events_reminders.md §9. A flip on a box is
    # gate `enforcement-flip`. Fence: tests/unit/test_calendar_entries_r8.py.
    calendar_events: bool = False

    # ── Calendar sync with Google and Outlook (WS-CAL CE-10, CE-11, 2026-11-12)
    #
    # `calendar_sync_read` and `calendar_sync_write` are org lists, or `*`.
    # Empty is the default and means OFF: the sync loop starts no task, each
    # `/tasks/calendar/connections` route answers 404, and no request leaves
    # for Google or Microsoft. `calendar_sync_members` narrows both to listed
    # member addresses, for the test phase while the OAuth apps are in Testing.
    # The one reader is gateway/calendar_sync/flags.py. Spec
    # project-docs/specs/calendar_events_reminders.md §8 and §9. A flip on a
    # box is gate `enforcement-flip`, and the owner says "turn it on".
    # Fence: tests/unit/test_calendar_sync_read.py.
    calendar_sync_read: str = ""
    calendar_sync_write: str = ""
    calendar_sync_members: str = ""

    # ── The shared job queue (WS-BRIEF BR-1a, 2026-10-28) ───────────────────
    #
    # `job_queue` is the switch of the job worker in the gateway, default
    # OFF. With it off, `start_job_worker()` starts no task and a tick claims
    # nothing. BR-1a adds no producer, so the switch only stops an idle poll.
    # The one reader is `worker_enabled()` in gateway/jobs/worker.py.
    # Reference: docs/job_queue.md. A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_job_queue.py.
    job_queue: bool = False

    # ── The ledger of unattended runs (WS-BRIEF AUTO-2, 2026-10-28) ─────────
    #
    # `unattended_ledger` is the switch of the ledger, default OFF. With it
    # off, gateway/jobs/unattended.py writes no row and Reach behaves as
    # before. With it on, a Reach brief commits a ledger row before the send,
    # so a restart never sends it twice. The one reader is
    # `ledger_enabled()` in gateway/jobs/unattended.py. Reference:
    # docs/job_queue.md §9. A flip on a box is gate `enforcement-flip`.
    # Fence: tests/unit/test_unattended_ledger.py.
    unattended_ledger: bool = False

    # ── The Knowledge app (WS-61 KB-1, 2026-10-15) ──────────────────────────
    #
    # `/knowledge` serves an organization only when both settings allow it.
    # `knowledge_enabled` is the kill switch, default OFF. `knowledge_orgs`
    # lists the organization ids that may reach `/knowledge`, with a comma
    # between ids, in the grammar of `crm_orgs`. `*` allows each organization
    # with a bound tenant. An empty list allows no organization. Off, each
    # route answers 404, never 403.
    # The one reader of both is `gateway.routes.knowledge.flags`. It takes the
    # organization from the server-side `UserContext`, never from request
    # input. `env_guard` refuses each `KNOWLEDGE_*` name on each Integrations
    # write. A flip for an org is the owner's (knowledge_base.md §13), gate
    # `enforcement-flip`. Fence: tests/unit/test_kb_flags.py.
    knowledge_enabled: bool = False
    # WS-61 KB-3 (knowledge_base.md §6.4 and §13). The organizations whose
    # Knowledge chunks get a vector, in the grammar of `knowledge_orgs`. `*`
    # is each organization. Empty, the default, means no organization: the
    # index stays lexical, a search answers `degraded`, and the embed door is
    # never called. The one reader is `gateway.routes.knowledge.flags`. A flip
    # spends `tier-embed` credits, so a flip for an org is the owner's.
    # Fence: tests/unit/test_kb_flags.py.
    knowledge_embed: str = ""
    # WS-61 KB-3c (knowledge_base.md §6.4 and §13). The kill switch of the
    # embed sweep, `gateway/kb_index/sweep.py`. Default ON, because the sweep
    # does nothing unless `knowledge_embed` names an org. Off, the loop does
    # not start. The one reader is `gateway.routes.knowledge.flags`, and the
    # sweep reads it inside its start function. Fence:
    # tests/unit/test_kb_embed_sweep.py.
    knowledge_embed_sweep: bool = True
    # WS-61 KB-5c (knowledge_base.md §8.4 and §13). The kill switch of the
    # proposal expiry, `gateway/routes/knowledge/proposal_expiry.py`. Default
    # ON, because the loop does nothing for an org that Knowledge does not
    # serve. Off, the loop does not start. The one reader is
    # `gateway.routes.knowledge.flags`. Fence:
    # tests/unit/test_kb_proposal_expiry.py.
    knowledge_proposal_expiry: bool = True
    # WS-61 KB-5a (knowledge_base.md §8.1 and §13). The assistant's proposals,
    # default OFF. ON gives the orchestrator `propose_page`, `propose_edit` and
    # their persona line, and opens `POST /knowledge/proposals`. OFF keeps the
    # tools out and the POST answers 404. It stays off until KB-5b ships the
    # Review view, where a person accepts. The one reader is
    # `acb_skills.knowledge_tools.knowledge_propose_enabled`, and the gateway
    # calls it through `gateway.routes.knowledge.flags`. AGENT-SAFE: it spends
    # nothing. Fences: tests/unit/test_kb_flags.py, test_company_search_tool.py.
    knowledge_proposals: bool = False
    # PAR-3 (task 3105, chat_parity.md §5 wave P-5). The assistant's own
    # Knowledge writes, default OFF. ON gives the orchestrator `create_page`,
    # `edit_page`, `create_space`, `edit_space` and their persona line (with
    # COMPANY_SEARCH_ENABLED on too). Each one shows the full text on one card
    # before it saves. A new page is always a draft. No tool publishes. OFF
    # keeps the four tools out. The routes do not change, because the web
    # already uses them. The one reader is
    # `acb_skills.knowledge_tools.knowledge_chat_writes_enabled`. AGENT-SAFE:
    # it spends nothing. Fence: tests/unit/test_kb_chat_writes.py.
    knowledge_chat_writes: bool = False
    # WS-61 KB-9a (knowledge_base.md §8.4 door 3 and §13). The organization
    # ids whose `search_company` reads with no Knowledge hit write a
    # `kb_gaps` row, in the grammar of `knowledge_orgs`. `*` is each org.
    # Empty, the default, means no organization: nothing writes a gap, the
    # gap routes answer 404 and the `kb_gap` card stays dark. The one reader
    # is `gateway.routes.knowledge.flags`. It spends no credit. A flip for an
    # org is the owner's, gate `enforcement-flip`.
    # Fence: tests/unit/test_kb_gaps.py.
    knowledge_gaps: str = ""
    # WS-61 KC-1a (knowledge_curation.md §17). The organization ids that may
    # connect a company file source, in the grammar of `knowledge_orgs`. `*`
    # is each org. Empty, the default, means no organization: every
    # `/knowledge/sources` route answers 404. The one reader is
    # `gateway.routes.knowledge.flags`. A flip on production is the owner's.
    # Fence: tests/unit/test_kb_flags.py.
    knowledge_sources: str = ""
    # WS-61 KC-1a (knowledge_curation.md §17 and §21 Q1). The organization
    # ids that may connect Google Drive, in the same grammar. It needs
    # `knowledge_sources` too. Empty, the default, means no organization: the
    # Drive connect and callback answer 404. `drive.readonly` is a restricted
    # Google scope, so outside the test users a flip waits for the Google
    # verification. A flip is the owner's. Fence: tests/unit/test_kb_flags.py.
    knowledge_source_google: str = ""
    # WS-61 KC-3 (knowledge_curation.md §17). The organization ids whose ready
    # file sources the sync loop reads, in the grammar of `knowledge_orgs`.
    # `*` is each org. It needs `knowledge_sources` too. Empty, the default,
    # means no organization: `start_kb_sync()` starts no task. The one reader
    # is `gateway.routes.knowledge.flags`. A flip on production is the owner's.
    # Fence: tests/unit/test_kb_flags.py.
    knowledge_sync: str = ""
    # WS-61 KC-5a (knowledge_curation.md §17). The organization ids whose
    # included Drive folders the index pass reads, in the grammar of
    # `knowledge_orgs`. `*` is each org. It needs `knowledge_sync` and the
    # provider flag too. Empty, the default, means no organization: the loop
    # starts no index run, makes no provider call and opens no session for it.
    # The one reader is `gateway.routes.knowledge.flags`. A flip on production
    # is the owner's, and the two P1s of KC-5b (#463) block it.
    # Fence: tests/unit/test_kb_flags.py.
    knowledge_index: str = ""


    reach_enabled: bool = False
    reach_members: str = ""
    reach_daily_cap: int = 3
    reach_brief_template: str = ""
    reach_needs_you_template: str = ""
    reach_template_language: str = "en"

    # ── The core brief (WS-BRIEF BR-2a-1, 2026-10-29) ────────────────────────
    #
    # `brief_enabled` is the switch of the brief planner and its runs, default
    # OFF. `brief_orgs` lists the organization ids that get a brief, with a
    # comma between ids. Empty allows none, and there is no `*`. Both must
    # hold for an org. The one reader is `gateway.brief.flags`. A flip on a
    # box is gate `enforcement-flip`. Spec: project-docs/specs/core_brief.md
    # §10 row 2. Fence: tests/unit/test_brief_run.py.
    brief_enabled: bool = False
    # `brief_in_app` (WS-BRIEF BR-2c-1, 2026-10-29) is the switch of the
    # in-app delivery, default OFF. On, `GET /brief/today` serves the stored
    # run, and the chat's first turn shows its lines. Off, the route answers
    # 404, and the chat's first turn composes from the feed as before. It
    # holds for an org only when `BRIEF_ENABLED` and `BRIEF_ORGS` hold too.
    # The one reader is `gateway.brief.flags.in_app`. A flip on a box is gate
    # `enforcement-flip`. Spec: core_brief.md §5 and §10 row 5. Fence:
    # tests/unit/test_brief_today.py.
    brief_in_app: bool = False
    # `brief_exceptions` (WS-BRIEF BR-5, 2026-11-04) is the switch of the
    # exception engine, default OFF. On, only the four rules of
    # `core_brief.md` §6 let a card interrupt in Reach (WhatsApp and the
    # preview), and a card with no rule waits. Off, the class table of
    # `reach/classes.py` decides, as before. It holds for an org only when
    # `BRIEF_ENABLED` and `BRIEF_ORGS` hold too. The one reader is
    # `gateway.brief.flags.exceptions`. A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_reach_exceptions.py.
    brief_exceptions: bool = False
    # `brief_compose` (WS-BRIEF BR-2a-2, 2026-11-05) is the switch of the
    # phrase step, default OFF. On, a run with 4 claims or more makes ONE
    # `tier-fast` call through the Console Router, and the model writes the
    # lead. Off, or with the Router off, the lead is the template lead, as
    # before. It holds for an org only when `BRIEF_ENABLED` and `BRIEF_ORGS`
    # hold too. The one reader is `gateway.brief.flags.compose`. The call
    # spends credits, so a flip on production is OWNER-GATE (core_brief.md
    # §10 row 4). Fence: tests/unit/test_brief_phrase.py.
    brief_compose: bool = False
    # `brief_closeout` (WS-BRIEF BR-2b-1, 2026-11-06) is the planner's switch
    # for the 18:30 close-out kind, default OFF. Off, the planner plans no
    # close-out, and the 07:30 brief is as before. It needs `brief_enabled`
    # and the org on `brief_orgs` too. The close-out makes no model call. The
    # one reader is `gateway.brief.flags.closeout`. A flip on a box is gate
    # `enforcement-flip`. Spec: core_brief.md §10 row 7. Fence:
    # tests/unit/test_brief_closeout.py.
    brief_closeout: bool = False

    # ── Web push (WS-66 PN-1, 2026-10-25) ───────────────────────────────────
    #
    # `web_push_enabled` is the switch of the `/push` routes and the sender,
    # default OFF. Off, each `/push` route answers 404 and nothing sends.
    # `vapid_public_key` is the base64url of the uncompressed P-256 public
    # point (65 bytes), the `applicationServerKey` that a browser subscribes
    # with. `vapid_private_key` is the base64url of the raw 32-byte private
    # scalar. `vapid_subject` is the `mailto:` or `https:` contact that the
    # push services read from the VAPID claim. The private key is a secret:
    # `scripts/secrets.sh`, never chat, never the tree.
    # The one reader is `gateway.push.flags`. A flip on a box is gate
    # `enforcement-flip`, and a flip for a real member in production is the
    # owner's (calendar_events_reminders.md §9). Spec:
    # calendar_events_reminders.md §5.9 and §10.2. Fence:
    # tests/unit/test_push_subscriptions.py.
    web_push_enabled: bool = False
    # TOF-3b F4b: STUDIO_SKILL_TESTS_CAP_CREDITS is the most credits that ONE
    # run of a skill's tests may spend. It has NO default value: empty means
    # unset, and then the runner refuses every test run with `cap_unset`
    # before any model call. A value that is no finite number above 0 reads
    # as unset. A request may only lower it. Reader:
    # `gateway.routes.studio.flags.skill_tests_cap`. It is no `*_ORGS` key, so
    # a change needs a restart. The owner sets it. Spec: ai_studio_rows/F4.md.
    studio_skill_tests_cap_credits: str = ""
    # WS-PKG PKG-10b: PACKAGE_EXPIRY_ENABLED starts the daily expiry loop of
    # package_host.md section 6.2. Default OFF. While it is false, the gateway
    # starts no loop task, and a tick reads nothing. When it is on, the tick
    # archives each due install, and it DELETES each install that stayed 30
    # days in the archive. The delete is one-way. Reader:
    # `gateway.package_host.flags.package_expiry_enabled`.
    # 🔴 OWNER-GATE: a flip on production is the owner's act only (gate
    # `enforcement-flip`), because the tick deletes member data.
    package_expiry_enabled: bool = False
    # STU-FILE slice 5 (task 5773): STUDIO_FILE_SWEEP_ENABLED starts the daily
    # sweep of the files that members upload to Studio apps. Default OFF. While
    # it is false, the gateway starts no loop task, and a tick reads nothing.
    # When it is on, the tick DELETES each staged row that no record claimed in
    # 48 hours, each released row with its object, and each object under
    # `<org>/studio-files/` that no row names for 30 days. The delete is
    # one-way. 🔴 Do not turn it on before MT-1g-2 builds a copy of the bucket:
    # there is none today. Never start it on a box whose database and bucket are not a
    # pair: the sweep deletes each object that THIS database does not name.
    # Set it to false before a restore (backup_and_restore.md section 3b).
    # Reader: `gateway.studio.files_sweep.sweep_enabled`. Only a restart
    # changes it. A flip on a box is the gate `enforcement-flip`. Spec:
    # ai_studio_rows/STU-FILE.md Q9.
    studio_file_sweep_enabled: bool = False
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""
    crm_zoho_client_id: str = ""
    crm_zoho_client_secret: str = ""

    # ── Customer Console sign-in resolve (WS-31 CP-2b, spec customer_console.md
    # §6(f)) ────────────────────────────────────────────────────────────────
    #
    # `Settings` declares no `env_prefix`, so each field name maps directly to
    # its upper-cased environment variable.
    #
    # ⚠️ SHIPS DARK — **this half of it**. With `customer_console_url` OR
    # `customer_console_deployment_key` unset the GATEWAY's resolve path is
    # INERT: no HTTP call, no projection write, no refusal. Wiring a live
    # deployment (writing either value into its env) is 🔴 OWNER-GATE (§8 gate
    # 7); declaring the fields is not.
    #
    # ⚠️ It is NOT the whole ship-dark guarantee, and reading it as one was
    # finding F1 (2026-08-18). The BFF hop that CALLS this path lives in Next
    # and has its own switch, `CUSTOMER_CONSOLE_RESOLVE_ENABLED` (default unset
    # = OFF, read only by `workbench/control_plane/src/auth.ts`). These two
    # fields say nothing about whether the browser tier asks; that is the
    # flag's job, deliberately, because `CUSTOMER_CONSOLE_URL` is also the
    # billing surface's variable and gating the hop on it armed sign-in the
    # moment a Console address existed. See customer_console.md §6(f)/§6(g).
    #
    # `CUSTOMER_CONSOLE_URL` is deliberately the SAME name the workbench BFF
    # already reads (`app/api/billing/summary/route.ts`) — one Console, one
    # address, two readers. The KEY is a different name from the BFF's
    # `CUSTOMER_CONSOLE_ORG_KEY` because it is a different credential with a
    # different blast radius: `cc_live_` is org-scoped and read-only,
    # `cc_depl_` is deployment-scoped with capability `{resolve}`. Reusing one
    # name for two credentials is how a box presents the wrong one and gets a
    # 401 nobody can explain.
    customer_console_url: str = ""
    customer_console_deployment_key: str = ""
    # ── The THIRD credential, a third NAME on purpose (CP-11 s2) ──
    #
    # `cc_live_`, org-scoped. This box's key to the Console's AI ROUTER
    # (`POST /v1/chat/completions`), read only by
    # `acb_auth.console_resolve.chat_completion_on_console`.
    #
    # ⚠️ Read the paragraph above before adding a fourth. Three Console
    # credentials now sit on this box, and they are NOT interchangeable:
    #
    #   CUSTOMER_CONSOLE_DEPLOYMENT_KEY  cc_depl_  {resolve}   ask about PEOPLE
    #   CUSTOMER_CONSOLE_ORG_KEY         cc_live_  org-scoped  spend AI CREDITS
    #   (the Console's operator token never sits on a tenant box at all)
    #
    # The name deliberately MATCHES the workbench BFF's
    # `CUSTOMER_CONSOLE_ORG_KEY`: the same credential, one name, two
    # readers. That is the `CUSTOMER_CONSOLE_URL` precedent above, and the
    # opposite of the deployment key's argument. Same credential keeps the
    # name. A different credential takes a new one.
    #
    # ⚠️ **On a SHARED box this cannot be right for every tenant**,
    # which `seats.py` and `console_resolve.py:734` both already record. It is
    # correct on a single-org silo, and CP-11 slice 3 must resolve the key
    # per-organization before the flag can go on anywhere else.
    customer_console_org_key: str = ""

    # ── The SHARED-BOX arm of the Router (H-152, 2026-09-23) ────────────────
    #
    # 🔴 **`customer_console_org_key` above names ONE tenant.** A box serving
    # several therefore had one slot and N tenants: it served the first and was
    # dark for the rest, without ever failing. The DEPLOYMENT key is per-box,
    # so it works for every tenant placed here, and the Console derives the
    # organization from the acting member (the D-SEAT-4 move).
    #
    # ⚠️ **An explicit opt-in, and NOT "a deployment key is present".**
    # Every box already holds that key — resolve, provision and the seat doors
    # have needed it since CP-2b. Arming the Router on its mere presence would
    # break the property `test_the_deployment_key_alone_does_not_arm_the_router`
    # exists to hold: *a box wired for SIGN-IN is not thereby wired for AI*.
    # One predicate for both arms the Router the moment somebody configures the
    # thing that lets people log in.
    #
    # ⚠️ Meaningless while `customer_console_org_key` is set. One box has one
    # answer, and the org key wins that tie for compatibility — see
    # `console_resolve.router_credential`.
    customer_console_router_uses_deployment_key: bool = False

    # ── The sandbox meter (SBX-7b, agent_sandbox.md §12.9 decisions 1 and 9) ──
    #
    # `CUSTOMER_CONSOLE_SANDBOX_KEY` is a FOURTH Console credential: a
    # `cc_depl_` key that holds the capability `sandbox_meter` only. It opens
    # `POST /sandbox/steps/admit` and `/record`, and nothing else. A sandbox
    # must not spend tokens, so this key is never the Router key. The one
    # reader is `acb_auth.console_resolve.sandbox_meter_credential`.
    # 🔴 The key stays in the gateway process. It never reaches a sandbox
    # container or the broker: `child_env` passes no name by a pattern, and
    # `tests/unit/test_sandbox_metering.py` scans the broker for it.
    #
    # `SANDBOX_METER_MODE` is `off` (the default), `on` or `included`. Any
    # other value reads as `off`. On, each sandbox step (a build, a run of a
    # tool, a `compute_run` call) asks the Console first, and no answer, no
    # key or a 5xx refuses the step. Off in dev, nothing changes. Off outside
    # dev refuses each step. Included (task 5511, owner 2026-12-06: the
    # sandbox is part of each subscription) runs each step in any env, calls
    # no Console, needs no key, and logs `sandbox.meter.included`. The local
    # caps still bind. The one reader is `acb_skills.sandbox_meter.meter_mode`.
    # A flip is the gate `enforcement-flip`. Fence:
    # tests/unit/test_sandbox_metering.py.
    customer_console_sandbox_key: str = ""
    sandbox_meter_mode: str = "off"

    # ── The serving hop (CP-11 slice 3, D57) ────────────────────────────────
    #
    # OFF sends `/v1/chat/completions` to the local litellm SDK, exactly as
    # every release before this one did. ON sends it to the Console Router, so
    # the tier binding, the rate card and OUR provider account decide the call.
    #
    # ⚠️ **Flag-off is a SUPPORTED state, not a degraded one** (§6B.7). With
    # this unset the deployment behaves byte-identically to today, which is what
    # makes the hop safe to merge long before anybody flips it.
    #
    # ⚠️ **A routed call that fails FAILS. It does NOT fall back to litellm**
    # (D57.7). A silent fallback would serve traffic on tenant-local keys, at
    # tenant-local models, UNMETERED, and nobody would learn it happened.
    #
    # 🔴 Flipping this on a live box is OWNER-GATE (work_plan.md §6 (d)/(e)).
    router_serving_enabled: bool = False

    # ── The `decide` task (CP-13c, D75) ─────────────────────────────────────
    #
    # The master switch for `acb_llm.decide`. OFF means the facade raises
    # `DecideUnavailable("disabled")` and makes no network call, and every
    # caller keeps its current LLM path.
    #
    # 🔴 OWNER-ONLY. The §3a dev window does NOT open it. It is the one switch
    # between every tenant's content and a new third-party sub-processor
    # (TypeSafe), and D19.6 promises India-only residency that the vendor does
    # not state. Registry: work_plan.md §6.1 WS-31 (i). Spec:
    # customer_console.md §6A.14 CP-13c. Fence: tests/unit/test_acb_llm_decide.py.
    decide_enabled: bool = False

    # ── Company retrieval for the assistant (WS-61 KR-2, D105) ──────────────
    #
    # ON gives the orchestrator `search_company` in its core tools, takes out
    # `retrieve_entity_context` and `retrieve_sales_context`, and swaps rule 1
    # of its persona for the grounding paragraph of knowledge_base.md §8.2.
    # OFF leaves the tool list and the persona byte-identical. The one reader is
    # `acb_skills.company_search_tools.company_search_enabled`. The flip is the
    # agent's under the dev-phase `enforcement-flip` grant (knowledge_base.md
    # §13). Fence: tests/unit/test_company_search_tool.py.
    company_search_enabled: bool = False

    # ── The chat opens a page (WS-62 CF-3, chat_first_surface.md §4.4) ──────
    #
    # ON gives the orchestrator `show_in_app` in its core tools. OFF leaves
    # the tool list byte-identical. The client side is `NEXT_PUBLIC_CHAT_FIRST`
    # (`chatFlag.ts`), and both must be on for the page to move. The one
    # reader is `orchestrator.in_app_path.chat_first_tools_enabled`. Fence:
    # tests/unit/test_show_in_app.py.
    chat_first_tools: bool = False

    # ── The member's assistant profile in the chat (WS-63 PZ-2) ─────────────
    #
    # ON adds the member's own profile block to the orchestrator's per-turn
    # context, for a solo run with a verified member
    # (`personalization.md` §5.1). OFF leaves the context byte-identical.
    # `assistant_profile_orgs` (PZ-25, §14.2) is a list of organization ids,
    # separated by commas. Empty means each organization while the switch is
    # on. A list means only those organizations. The switch off wins.
    # The one reader of both is `acb_common.assistant_profile.enabled_for`,
    # and it takes the bound organization. Restart after a change. Fences:
    # tests/unit/test_executor_profile_block.py and
    # tests/unit/test_assistant_profile_org_rollout.py.
    assistant_profile_enabled: bool = False



    # ── Recency in company retrieval (WS-61 CX-1, D106) ─────────────────────
    #
    # ON makes `GET /search/company` rank newer records first inside each app,
    # put a `stamp` on each hit, apply the Knowledge review factor and take
    # `after`. It also gives `search_company` its `after` argument and its
    # header, and adds three grounding sentences to the persona that
    # `company_search_enabled` turns on. OFF gives today's output byte for
    # byte. The one reader is
    # `acb_skills.company_search_tools.context_recency_enabled`. AGENT-SAFE:
    # it spends nothing (company_context.md §11). Fence:
    # tests/unit/test_company_search_recency.py.
    context_recency: bool = False

    # ── OCR of a scanned file (WS-67 OA-3, D116) ────────────────────────────
    #
    # ON by default since 2026-12-11, by order of the owner (task 6040). The one
    # attachment reader reads a PDF with no text layer, and a .png, .jpg or
    # .jpeg image, by OCR in a confined child process. The chat tool
    # `read_attachment` and the email text route both get it, because both
    # call `acb_skills.attachment_tools.parse_bounded`.
    # To turn it off, write ATTACHMENT_OCR=false in the .env and restart the
    # gateway. A scan then answers "no text", and an image is refused. A box
    # that cannot confine the child reads no scan, and the member gets a plain
    # sentence (`one_assistant_context.md` §4.1.2). The one reader is
    # `acb_skills.attachment_ocr.ocr_enabled`. Fences:
    # tests/unit/test_attachment_ocr.py, test_attachment_ocr_texts.py.
    attachment_ocr: bool = True

    # ── The member's corrections and limits in a chat (WS-67 OA-4) ──────────
    #
    # ON gives the orchestrator `keep_correction` and `drop_correction` and
    # their persona line. Each turn of the member's own chat then lists the
    # corrections and limits that the member set in it, and each delegated
    # task carries them. OFF leaves the tool list, the persona and every
    # prompt byte-identical. The one reader is
    # `acb_skills.chat_constraints.chat_constraints_enabled`. AGENT-SAFE: it
    # spends nothing and sends nothing out (one_assistant_context.md §4).
    # Fence: tests/unit/test_chat_constraints.py.
    chat_constraints: bool = False

    # ── The tool packs of the one assistant (WS-67 OA-7a, D117) ─────────────
    #
    # `tool_packs` is a comma list of pack slugs (`email`, `email-setup`), or
    # `*` for each pack. `tool_packs_orgs` lists the organization ids that may
    # use packs, or `*` for each one. Empty means off, and an empty list
    # allows no organization. The one reader of both is
    # `acb_skills.tool_packs.packs_on`, and it fails closed. OA-7a ships no
    # caller, so neither value changes a run yet (one_assistant_context.md
    # §4.2.7).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4). The dev-phase window does not open it, because a pack moves the
    # egress guards and spends model tokens (one_assistant_context.md §4.5).
    # Fence: tests/unit/test_tool_packs_registry.py.
    tool_packs: str = ""

    # ── The tool gap record (agent_sandbox.md §6.1, SBX-1a) ─────────────────
    #
    # ON gives `find_tools` its no-match hook
    # (`orchestrator.tool_gap_path.make_gap_hook`). When the rank finds no
    # tool, the hook checks the Studio library and the action catalog, asks
    # one typed decide question and writes one `tool_gaps` row. OFF (the
    # default) passes no hook, so the no-match answer stays `FIND_NONE` byte
    # for byte. It acts only where `TOOL_SEARCH_ORGS` and `STUDIO_ORGS` name
    # the org. A change needs a restart. The flip on a box is the gate
    # `enforcement-flip` of rung 6a (agent_sandbox.md §0c).
    # Fences: tests/unit/test_tool_gap_detection.py,
    # tests/unit/test_user_tool_injection.py.
    user_tool_find_enabled: bool = False

    # ── The held writes of the sandbox door (agent_sandbox.md §12.5, SBX-3a) ─
    #
    # The longest time, in seconds, that a batch of the sandbox door waits for
    # the member to answer its cards. The wait of one batch is this value or
    # the time left on its capability less 30 seconds, whichever is less. At
    # the end of the wait each row that has no answer runs nothing. The one
    # reader is `gateway.sandbox_batch.batch_wait_s`. The door itself stays
    # off while `SANDBOX_DOOR_ORGS` is empty.
    # Fence: tests/unit/test_sandbox_door_writes.py.
    sandbox_approval_timeout_seconds: int = 300

    # ── The floor trim of the one assistant (WS-67 OA-8f) ──────────────────
    #
    # ON takes ten floor tools out of the orchestrator's request: the tools
    # that no member turn called in production (`tool_packs.FLOOR_TRIM_TOOLS`).
    # Evidence, 2026-10-29: over 8 days of the journal, a pattern that found
    # `search_company` 50 times and `email_assistant` 41 times found 0 calls
    # of `load_design_system`, `load_artifact_kit`, `decide` and
    # `manage_todo_list`. The other six had none in the first 7 days.
    # The room they free lets two packs fit under `MAX_REQUEST_TOOLS`. OFF
    # leaves the tool list and the persona byte-identical. The one reader is
    # `acb_skills.tool_packs.floor_trim_enabled`. It sends nothing out and
    # spends nothing, so it is AGENT-SAFE.
    # Fence: tests/unit/test_floor_trim.py.
    orchestrator_floor_trim: bool = False

    # ── The shape of a tool argument (HRD-3, task 2982) ─────────────────────
    #
    # ON gives a pack tool the argument shape that its schema declares: a JSON
    # string becomes the object or list of an object or list parameter, and a
    # native list becomes the JSON string of a `str` parameter that the tool
    # parses (`acb_skills.pack_tool_guard`). OFF changes nothing. The failure
    # text of a pack tool is not behind this flag. The one reader is
    # `pack_tool_guard.arg_shapes_enabled`. It sends nothing out and spends
    # nothing, so it is AGENT-SAFE. Fences:
    # tests/unit/test_tool_argument_shapes.py.
    tool_arg_shapes: bool = False

    # ── The tool failure log (WS-TOF TOF-2b, D225) ──────────────────────────
    #
    # `tool_failure_log_orgs` lists the organization ids whose tool failures
    # the capture sites record, or `*` for each one. Empty means off, and no
    # site writes a row. The one reader is
    # `acb_common.failure_log.failure_log_on`, and it fails closed. A SIGHUP
    # reload applies a change (docs/flag_reload.md).
    # `tool_failure_tasks` runs the sync job `failure.sync` and the prune of
    # the failure rows (TOF-2e). Off by default, and a change needs a restart.
    # Flip both together, or the event rows stay with no prune
    # (tool_failure_log.md §5.4).
    #
    # 🔴 OWNER-GATE on a box (`enforcement-flip`, tool_failure_log.md §12).
    # A customer org on the list waits for the owner's answer to TOF-Q2.
    # Fences: tests/unit/test_failure_log_queue.py,
    # tests/unit/test_failure_store_r8.py.
    #
    # TOF-2e (tool_failure_log.md §7 and §11). `tool_failure_org_id` is the
    # internal org that runs the sync job. `tool_failure_project_id` is the
    # project "Tool failures" in that org, and GH-6 skips its tasks.
    # `tool_failure_run_as` is the member that makes each task. With any of
    # the three empty, the job does nothing. `tool_failure_external_min` is
    # the day count of §7.2 for a code that we do not own.
    # `tool_failure_close_days` is the watch of §7.4. The one reader of the
    # five is `gateway.failures.sync.config`. A change needs a restart.
    # 🔴 OWNER-GATE on a box (`env-write`, tool_failure_log.md §12).
    # Fence: tests/unit/test_tool_failure_tasks_r8.py.
    tool_failure_close_days: int = 7
    tool_failure_external_min: int = 20
    tool_failure_org_id: str = ""
    tool_failure_project_id: str = ""
    tool_failure_run_as: str = ""
    tool_failure_tasks: bool = False

    # DIG-2 (task 5253, email_app_master_plan.md §24.3, D254). The operator org
    # and its project that take one triage task for each mail health finding.
    # With either one empty, or not a UUID, the job files no task and logs
    # `mail_health.no_target`. There is no fallback to another org. The one
    # reader of both is `gateway.mail_health.target`. A change needs a restart.
    # `env_guard` refuses the prefix `MAIL_` on each Integrations write.
    # 🔴 OWNER-GATE on a box (`env-write`), after DIG-Q1 (§24.10).
    # Fence: tests/unit/test_mail_health_r8.py.
    mail_health_org_id: str = ""
    mail_health_project_id: str = ""

    # `web_reader_remote` is `jina` or empty. With `jina`, an org of
    # `web_research_orgs` asks Jina Reader last, and only when the local text
    # is under 200 characters. Any other value means no remote reader.
    # 🔴 OWNER-ONLY on a box: `jina` sends each URL to a third party (WEB-Q3).
    web_reader_remote: str = ""
    # `searxng_url` is the base URL of the self-hosted SearXNG (WEB-4, §3.3),
    # for example `http://127.0.0.1:8888`. Empty means no SearXNG, and the
    # provider list skips it. The URL is not a member input: only the operator
    # writes it (`env_guard`, prefix `SEARXNG_`).
    # Fence: tests/unit/test_web_search_providers.py.
    searxng_url: str = ""
    # WEB-7 (§3.2, §5.1): the web worker that renders a page with Chromium.
    # `web_worker_url` is its base URL, for example `http://127.0.0.1:8096`.
    # `web_worker_token` is its bearer. With either one empty, `fetch_page`
    # renders nothing. Only the operator writes them (`env_guard`, prefix
    # `WEB_WORKER_`). 🔴 The token is a secret: no log line, no tool output
    # and no error text may carry it. The one reader is
    # `acb_skills.web_render_client`. Fence: tests/unit/test_web_render.py.
    web_worker_url: str = ""
    web_worker_token: str = ""



    my_day_decide_org_daily_calls: int = 0

    # ── AI tier routing (WS-45, D90) ────────────────────────────────────────
    #
    # The agents that the platform's tier policy covers. A comma list of agent
    # names, or `*` for every agent. Empty means OFF, and every agent behaves
    # as before. S1: a covered agent holds the System-1 `decide`, which runs
    # on OUR Router's `tier-fast`, in place of the `decide` task's vendor. The
    # one reader is `acb_skills.tier_policy.tier_routing_on`, and it fails
    # closed. Spec: ai_tier_routing.md §9.
    #
    # 🔴 OWNER-GATE on production: to add an agent changes what a live
    # organization pays (spec §13.1). Fence: tests/unit/test_tier_policy.py.
    ai_tier_routing: str = ""
    # The covered agents whose `auto` chat turns run with the model's thinking
    # OFF (`reasoning_effort: "none"`, chat speed 2026-10-25). A comma list of
    # agent names, or `*`. Empty means OFF. A Thinking or Max turn, and a
    # `plan`, `analysis` or `code` turn, keep thinking. The one reader is
    # `acb_skills.tier_policy.reasoning_off`, and it fails closed. Fence:
    # tests/unit/test_reasoning_off.py.
    ai_reasoning_off_agents: str = ""
    # Chat speed (2026-10-30): the covered agents whose web chat turn starts
    # its first model request before the turn-kind answer. A comma list of
    # agent names, or `*`. Empty means OFF, and the run waits for the answer
    # as before. An answer that moves the tier before any output cancels the
    # first request and starts the turn again, once. The one reader is
    # `acb_skills.tier_policy.turn_kind_parallel_on`, and it fails closed.
    # Spec: ai_tier_routing.md §4.3.
    #
    # 🔴 OWNER-GATE on production: a restart can bill a prompt twice (spec
    # §13.1). Fence: tests/unit/test_turn_kind_parallel.py.
    ai_turn_kind_parallel: str = ""

    # ── The data narrowing pipeline (WS-48, D93) ────────────────────────────
    #
    # The agents that hold the `narrow_and_read` tool. A comma list of agent
    # names, or `*` for every agent. Empty means OFF, so no agent holds the
    # tool and the pipeline ships dark. The one reader is
    # `acb_skills.narrowing.narrowing_on`, and it fails closed. Spec:
    # data_narrowing_pipeline.md §9 N1.
    #
    # 🔴 OWNER-GATE on production: to add an agent changes what a live
    # organization pays (spec §11). Fence: tests/unit/test_narrowing_pick.py.
    narrowing_agents: str = ""

    # ── The life of a dataset (WS-DATA DATA-2a, datasets.md §5.4 and §11.2) ─
    #
    # `DATASET_TTL_HOURS`, the hours that a dataset lives after its fetch.
    # The sweep deletes it after that. The one reader is
    # `gateway.datasets.bounds.set_life`, and a value below 1 reads as 1.
    # Fence: tests/unit/test_datasets_store.py.
    dataset_ttl_hours: int = 24

    # ── System 1 on the decision model (WS-48 N3, D93) ──────────────────────
    #
    # ON: the System-1 `decide` of a covered agent sends each typed item to
    # `tier-decide` through `acb_llm.decide`, 16 to a request. A failure falls
    # back to `tier-fast` and logs `decide_tool.system_one_fallback`. A
    # `no_egress` run and the turn-kind question stay on `tier-fast`. The
    # facade still needs `decide_enabled`, so with that switch off every item
    # falls back. OFF: every item goes to `tier-fast`, as before. The one
    # reader is `acb_skills.decide_tools._on_decide`, and it fails closed.
    # Spec: data_narrowing_pipeline.md §9 N3.
    #
    # 🔴 OWNER-GATE on production: it sends chat content to the
    # `tier-decide` vendor, a separate sub-processor (D75.8), and it moves
    # credit spend (spec §11). Fence: tests/unit/test_system_one_tool.py.
    system_one_on_decide: bool = False

    # ── A `no_egress` run may ask `tier-decide` (owner, 2026-10-09) ─────────
    #
    # ON (the default, by the owner's decision): a `no_egress` run may send a
    # TYPED question with short fields to `tier-decide`. That is the System-1
    # `decide` (while `SYSTEM_ONE_ON_DECIDE` is on) and the PICK step of
    # `narrow_and_read`. The decide vendor is already a sub-processor, for
    # email rule matching. A free-form request, the turn-kind question and a
    # long context stay on our chat tiers. OFF: a `no_egress` run sends no
    # decide request, as before 2026-10-09. This is the ONE switch that undoes
    # the amendment. The one reader is
    # `acb_skills.decide_tools.decide_in_no_egress`, and a broken read reads
    # as OFF. Spec: data_narrowing_pipeline.md Q4, ai_tier_routing.md §6.6.
    # Fence: tests/unit/test_decide_in_no_egress.py.
    decide_in_no_egress: bool = True

    # ── The cap and the budget of the email model calls (WS-17 EM-T4b) ─────
    #
    # They bind the model calls of the email automation only, the calls
    # inside `email_ingestion.llm_cap.automation_scope`. A call that a member
    # drives takes no permit and counts nothing.
    #
    # `email_llm_concurrency` is the count of model calls that may run at one
    # time in this process. 0 means no cap. 0 is the default, so the cap
    # ships dark.
    # `email_llm_daily_calls` is the count of model requests for each mailbox
    # for each UTC day. A value under 1 means no limit. 2000 is a guess
    # (spec R-6), and the owner sets the real limit at the flip to `enforce`.
    # `email_llm_budget_mode` is `off`, `log` or `enforce`. `log` counts and
    # logs, and it never refuses a call. An unknown value reads as `log`.
    #
    # 🔴 OWNER-GATE on a box: `EMAIL_LLM_BUDGET_MODE=enforce`. The dev-phase
    # window of CLAUDE.md §3a does NOT open it, because `enforce` holds back
    # triage and drafts from a paying mailbox (spec §10.4.6, "Gate").
    # The one reader is `apps/services/email_ingestion/email_ingestion/llm_cap.py`.
    # Fence: tests/unit/test_email_llm_cap.py.
    email_llm_concurrency: int = 0
    email_llm_daily_calls: int = 2000
    email_llm_budget_mode: str = "log"

    # ── One triage pass in each sync cycle (WS-17 EM-T16 PR-A, D-EM-62) ─────
    #
    # True does two things. (1) A sync cycle that ran the `on_new_mail` hook
    # does not run the `classify_threads` hook, so the Reply Zero backfill
    # runs once in each cycle. (2) In `on` of `email.thread_status`, an
    # undecided status ask of the backfill stores a back-off mark in tenant
    # Redis for 30 minutes, and the backfill skips a thread with a mark.
    # False is the default, and then both paths are the same as before.
    # The one reader is `email_ingestion.post_sync.triage_once_per_cycle`.
    #
    # A value of `true` on a box is gate `enforcement-flip`. Spec:
    # email_app_master_plan.md §10.4.17 PR-A. Fences:
    # tests/unit/test_email_triage_once.py and test_email_ai_cost.py.
    email_triage_once_per_cycle: bool = False

    # ── One Reply Zero classify of a mailbox at a time (WS-17 EM-T16 H-285)
    #
    # True: a second call of the classify for a mailbox skips while a first
    # call of the same mailbox runs. The webhook, the manual sync and the
    # scheduler hook all end in that call. A mailbox with no running call,
    # and any other mailbox, runs as before. False is the default, and then
    # two calls can run at once. The guard lives in one gateway process.
    # The one reader is `email_ingestion.post_sync.classify_one_at_a_time`.
    # A value of `true` on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_email_classify_one_at_a_time.py.
    email_classify_one_at_a_time: bool = False

    # ── No rule match when the conversation status decides (WS-17 EM-T16 PR-B)
    #
    # True: in `on` of `email.thread_status`, the rules job and the Reply
    # Zero backfill ask no rule match for a known conversation whose status
    # reaches the bar and has an enabled rule. That rule is then the one live
    # match, as it is today, and its APPLIED line is the History. No line
    # records the skip. False is the default, and then each
    # mode is the same as before PR-B. Its own flag, not the flag of PR-A.
    # The one reader is `email_ingestion.post_sync.status_skips_rule_match`.
    #
    # A value of `true` on a box is gate `enforcement-flip`. Spec:
    # email_app_master_plan.md §10.4.17 PR-B. Fence:
    # tests/unit/test_email_automation_tenancy.py (the EM-T16 PR-B section).
    email_status_skips_rule_match: bool = False

    # ── BYOK is OFF for the customer (owner directive, 2026-08-27) ──
    #
    # `customer_console.md` §5.1 already names the destination: the provider,
    # model and tier tabs leave the customer product, and `/settings/models`
    # becomes credits, burn and per-member caps. This flag is the SERVER half
    # of that move, taken early and on its own.
    #
    # OFF means nobody on a tenant box can install, replace or remove a
    # provider API key through the product. The gateway refuses both write
    # doors with 403. READING an installed key is untouched, because the
    # product runs on exactly those keys today while `ROUTER_SERVING_ENABLED`
    # is off. Turning this flag off must not stop a single AI call.
    #
    # ⚠️ This is NOT the D57.7 fallback arm, and it must never become one.
    # BYOK stays reachable by CONFIGURATION only — an operator sets this on
    # one deployment, deliberately. No failure path may set it, because a
    # Router outage that silently re-opened the key doors would reclassify a
    # paying customer as BYOK and stop metering them.
    #
    # The fence: `tests/unit/test_byok_disabled.py`.
    byok_enabled: bool = False
    # The freshness/staleness PAIR (§6(c)) — one number cannot express it.
    # Console REACHABLE  → a cached answer is re-consulted past the TTL.
    # Console UNREACHABLE → a cached person proceeds up to the ceiling, and
    #                       then sign-in fails closed even for them. A cache
    #                       with no ceiling is not a cache, it is a second
    #                       identity system that never expires.
    # A cached record already carrying `sign_in: false` overrides both and
    # refuses immediately, at any freshness (clause 6's dead-state rule).
    customer_console_resolve_ttl_seconds: int = 900          # 15 minutes
    customer_console_resolve_max_staleness_seconds: int = 86400  # 24 hours

    # ── Self-serve signup (WS-31 CP-2c, spec customer_console.md §6 CP-2c
    # item 7) ─────────────────────────────────────────────────────────────────
    #
    # The GATEWAY's own reader of the signup flag. Minted here; the exact
    # `=== "true"` idiom of `auth.ts:163` (a truthiness test would arm the route
    # for an operator who wrote `SELF_SERVE_SIGNUP_ENABLED=false` while
    # debugging). Default unset = OFF: `POST /signup/provision` answers
    # `SignupDisabled` and creates no organization.
    #
    # ⚠️ **Three readers, two containers, and this is ONLY the gateway's.** The
    # `/signup` Next page and the `signIn` limbo branch read `SELF_SERVE_SIGNUP_
    # ENABLED` from the *Next* env (`workbench/control_plane/.env.local`); this
    # field is the *gateway* env (`/opt/acb/app/.env`). Each fails closed
    # independently, and the deploy must set BOTH or the halves disagree.
    # `acb_auth/console_resolve.py` does NOT read this flag — the resolve path
    # is byte-identical under both positions. Flipping it live is 🔴 OWNER-GATE
    # (§8 gate 8).
    self_serve_signup_enabled: str = ""

    # ── The sign-up rules of a deployment (task 6341) ─────────────────────────
    #
    # Three settings, one per rule. The seats are one number on both products:
    # five (Q3 of `signin_and_joining.md` §6.2, which Vijay approved on
    # 2026-12-27, task 6610). Metorite keeps the other two defaults: D123.3 (a
    # cap of ten) and D33.4a (the registered state is required, and a GSTIN is
    # checked). Aroh sets those two in `deploy/gcp/env/app.env.template`: 250
    # and true. Its form asks only for the company name
    # (NEXT_PUBLIC_SIGNUP_ONE_FIELD).
    #
    # The upper bound on a team size that a signup may ask for. The `le` is the
    # signup route's TEAM_SIZE_CEILING (250), and
    # `tests/unit/test_signup_provision_route.py` pins the two together.
    signup_max_team_size: int = Field(default=10, ge=1, le=250)

    # The Core seats a signup gets when the body sends no team size: FIVE, on
    # both products (SGN-6, Q3). No env template sets it, so the two products
    # read this one number. It equals the default of the Console
    # (`ProvisionRequest.core_seats`) and the first value of both sign-up forms.
    # A 0, a negative or a value over the ceiling fails at start, never at a
    # customer's sign-up. `_signup_seats_fit` refuses a value over
    # `signup_max_team_size` at start too. So a box that sets
    # `SIGNUP_MAX_TEAM_SIZE` under 5 must set this one too, or it does not start.
    # Fence: `tests/unit/test_aroh_self_signup.py`.
    signup_default_core_seats: int = Field(default=5, ge=1, le=250)

    # True: a blank registered state provisions, as NULL. False (the default,
    # D33.4a): a blank state is a 400 `MissingState`. A GSTIN that is sent is
    # checked in both positions.
    signup_state_optional: bool = False

    # ── The landing decision at sign-in (SGN-1, task 6614) ────────────────────
    #
    # The GATEWAY's reader of `SIGNIN_LANDING_ENABLED`. The workbench reads the
    # same name from its own env (`src/auth.ts`). Only the exact "true" arms
    # each side. With one side off, sign-in is as before
    # (`signin_and_joining.md` §4.1, reading A1). A flip on a live box is
    # OWNER-GATE, after the report of §4.8 (`scripts/signin_landing_report.py`).
    signin_landing_enabled: str = ""

    # ── The founder's mail domain at sign-up (SGN-5, task 6618) ───────────────
    #
    # `SIGNUP_DOMAIN_CLAIM_ENABLED`. Only the exact "true" arms it. On, the new
    # company form shows "People with an @acmelabs.com address can join", with
    # the switch on, and the sign-up claims the domain of the session address
    # (`signin_and_joining.md` §3.1). Only the GATEWAY reads it, and the form
    # asks `GET /signup/domain-offer`, so the two sides cannot disagree.
    # A change needs a restart of the gateway.
    #
    # ⚠️ Turn it on LAST. The line promises a join. So `signin_landing_enabled`
    # is on, SGN-4 is live, and `DOMAIN_JOIN_ORGS` is `*`. The code checks the
    # two flags, because no list of ids can hold a company that does not exist
    # yet. It cannot check SGN-4, nor that a colleague finds a free seat or the
    # waiting card (SGN-6, SGN-7: §7 of the spec). A flip on a live box is OWNER-GATE
    # (`enforcement-flip`). The one reader is `gateway.routes.signup_domain`.
    signup_domain_claim_enabled: str = ""

    # ── A member who comes back (task 7084) ───────────────────────────────────
    #
    # With the exact "true", `PATCH /admin/members/{email}` also sends a person
    # who was removed or suspended, and is active or invited again, to the
    # Console, as an invitation does. Turn it on before
    # CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS of the Console. The flip is OWNER-GATE.
    member_return_mirror_enabled: str = ""

    # ── The INBOUND Console bootstrap (2026-09-15) ────────────────────────────
    #
    # Gates the periodic sweep that provisions, on the TENANT plane, every
    # organization the Customer Console says is PLACED on this deployment
    # (`acb_auth.console_resolve.bootstrap_placed_orgs`).
    #
    # ⚠️ **What it repairs.** `POST /orgs/provision`'s OPERATOR arm writes the
    # Console plane only, so a customer an operator created had no tenant
    # organization at all: its owner signed in, was admitted by the registry,
    # and landed on *"No organization is linked to this email"*. The sweep is
    # the tenant plane catching up to the registry that already placed them.
    #
    # Ships dark, the `=== "true"` idiom above, and the sweep ALSO no-ops when
    # the box is unwired — so an unset value and an unwired box are the same
    # nothing. The loop is started from the gateway lifespan and the gate lives
    # inside its start function, never as an `if` at the call site (the rule
    # `gateway/main.py`'s kill-switch note gives: two readers that must agree is
    # how a loop runs with its flag off).
    console_bootstrap_enabled: str = ""
    #: Seconds between passes. The interval IS the worst-case delay between an
    #: operator creating a customer and that customer being able to sign in, so
    #: it is deliberately short — the pass is one HTTP read plus one local
    #: `SELECT slug`, and does nothing at all in the steady state.
    console_bootstrap_interval_seconds: int = 60

    # Gmail push (Phase 1, WBS 1.3). The service-account settings
    # (`gmail_sa_json_path`, `gmail_workspace_domain`, `gmail_default_user`)
    # were REMOVED 2026-10-14 by WS-17 EM-G11b. A box that still holds a value
    # starts, because `extra="ignore"`.
    gmail_pubsub_token: str = ""         # bearer token expected on /webhooks/gmail

    # Email OAuth (Gmail + Microsoft). Metorite owns ONE app for each provider
    # (D-EM-1, D-EM-5 amended). An operator sets these on the box under gate
    # `env-write`. Since WS-17 EM-G7 the Integrations writes REFUSE them
    # (O-GM-5), because one organization must not set the mail app of all.
    gmail_oauth_client_id: str = ""
    gmail_oauth_client_secret: str = ""
    msft_oauth_client_id: str = ""
    msft_oauth_client_secret: str = ""

    # ── The Gmail connect, dark (WS-17 EM-G7, orchestrator, 2026-10-05) ──────
    #
    # On 2026-10-12 the production box holds both `GMAIL_OAUTH_*` names with
    # empty values, so the keys alone keep Gmail hidden today (spec §12.1).
    # After §12.4 step 9 writes the client, only this flag keeps Gmail
    # hidden. While this is false, `GET /email/oauth/
    # providers` answers `gmail: false`, and the authorize leg, the callback
    # leg and `GET /email/oauth/gmail/app` all refuse. Microsoft ignores it.
    # `email_gmail_connect_members` (below) narrows it to listed members.
    # The one reader is
    # `gateway.routes.email.transport.oauth.gmail_connect_enabled`.
    #
    # ⚠️ Only the env file of the box sets it (`/opt/acb/app/.env`).
    # `acb_common.env_guard` (layer B) refuses every `EMAIL_*` name on each
    # Integrations write, so no tenant route can flip it. systemd loads that
    # file into the environment at start, and `get_settings()` keeps one
    # value. A route that clears the settings cache makes the process read
    # the file again. That read can pick up a name that was absent at start,
    # but it never replaces a value that the environment loaded at start. So
    # restart the gateway after each change: the restart is the one moment at
    # which the flip surely applies (EM-G7 review round 1).
    #
    # 🔴 A flip on a box is gate `enforcement-flip`. It waits for EM-G10,
    # after EM-G2 to EM-G5 and EM-G9 merge (email_app_master_plan.md
    # §12.3.12). Fence: tests/unit/test_email_gmail_connect.py.
    email_gmail_connect: bool = False

    # ── The member list of the Gmail connect (WS-17 EM-G7b, 2026-10-05) ─────
    #
    # The flag above is one value for the whole box. While the Google app is
    # in Testing, Google refuses each user that is not a test user. So this
    # list narrows the flag to the members of the owner's test. It holds
    # member sign-in addresses, with a comma between addresses, and the match
    # ignores case and the space around each address. The flag stays the
    # master switch: off is nobody. On with an empty or blank list is every
    # member, which is for the time after Google verifies the app. On with a
    # list is the listed members only, and a value that holds only commas
    # names nobody. Microsoft ignores it. The one reader is
    # `gateway.routes.email.transport.oauth.gmail_connect_members`.
    #
    # ⚠️ An address, not a member id. The gateway checks `UserContext.email`
    # of the session, and the signed state binds the same address.
    # `UserContext.user_id` is an opaque token in two UUID spaces. Only the
    # env file of the box sets the list, because `env_guard` refuses each
    # `EMAIL_*` name on each Integrations write. Restart the gateway after
    # each change, as for the flag.
    #
    # 🔴 A change on a box is gate `enforcement-flip`, as for the flag
    # (email_app_master_plan.md §12.3.9b). Fence:
    # tests/unit/test_email_gmail_connect.py.
    email_gmail_connect_members: str = ""

    # ── Email Insights (WS-17 EM-T14a, 2026-10-07) ──────────────────────────
    #
    # `email_insights` is the switch of the whole feature. False is the
    # default, so the feature ships dark. `email_insights_orgs` lists the
    # organization ids that may run it, with a comma between ids, or `*` for
    # every organization. An empty list allows no organization, as
    # `decide_feature_orgs` does. The one reader of both is `insights_enabled()`
    # in `gateway/routes/email/automation/insights_store.py`. It reads the
    # organization from `current_tenant()`, never from request input.
    #
    # Each mailbox is ON by default (D-EM-76, owner 2026-12-08, amends
    # D-EM-39). Only a member who chose OFF keeps it off
    # (`email_assistant_settings.insights_chosen_at`, migration 682, read
    # through `insights_store.opt_in_sql`). The job sends mail text to a
    # model only with this switch on and the mailbox ON (D-EM-44).
    #
    # 🔴 OWNER ONLY. The §3a window does NOT open it. The job sends unread
    # mail to a model provider and costs money, so CLAUDE.md §3a rule 3
    # binds. Registry: work_plan.md §6, row D4. Spec:
    # email_app_master_plan.md §13.9, the Flip row. Fence:
    # tests/unit/test_email_insights_store.py.
    email_insights: bool = False

    # ── A reply draft reads the images of a mail (owner, 2026-10-20) ────────
    #
    # False is the default: the drafter names an image as not read, and never
    # writes that it could not open it. True sends the images of a mail to the
    # model with `task: "vision"`, but only when the AI Router serves the call,
    # because only the Router picks a model that reads images (D-AI-2). Turn it
    # on when a tier reads images. The one reader is `draft_files.images_on()`.
    # Fence: tests/unit/test_email_draft_files.py.
    email_draft_reads_images: bool = False

    # ── Send later (H-375, email_app_master_plan.md §19) ─────────────────────
    #
    # False is the default, so the feature ships dark: the schedule routes
    # answer 404 and the send-later job starts no task. True turns on both.
    # The one reader is `send_later_enabled()` in
    # gateway/routes/email/automation/send_later.py. Fence:
    # tests/unit/test_email_send_later.py.
    email_send_later: bool = False

    # ── Held chat: you confirm new people (email_app_master_plan.md §21) ─────
    #
    # False is the default, so the feature ships dark. Then a held chat holds
    # exactly the tools of H-374, and each `/email/held-card` route answers
    # 404. True lets a held chat send, schedule, forward and unsubscribe, and
    # change closed settings, each through one recorded card that classifies
    # each person. The flag moves mail to real people, so the owner flips it
    # (CLAUDE.md §3a rule 3). The one reader is `held_card_send_enabled()` in
    # packages/acb_skills/acb_skills/held_card.py. Fence:
    # tests/unit/test_egress_card_bound_pin.py.
    email_held_card_send: bool = False

    # Dynamic Agent Loader (v2 — ADR-013)
    # Repos are cloned ONCE into agents_clone_dir/repos/ and refreshed with
    # git pull on each event (no full re-clone per run).

    # -- Auth: PAT (simple, use for dev / small teams) --
    # H-363: no token is ever written into a clone URL. acb_common.git_credentials
    # gives a token to ONE git process at a time, through a credential helper.
    github_token: str = ""                    # PAT with `repo` scope; the PUSH credential (gated)
    # A read-only token for clone, fetch and ls-remote of private agent and
    # skill repos. Blank falls back to github_token. A public repo needs none.
    github_read_token: str = ""

    # -- OAuth App (used by Control Plane Device Flow UI only) --
    # Register at: github.com/settings/applications/new  (Callback URL: http://localhost)
    # The client_id is NOT sensitive — it is a public identifier.
    github_client_id: str = ""               # OAuth App Client ID; never the secret

    # -- Auth: GitHub App (recommended for production) --
    # When set, _get_auth_token() should exchange app credentials for a
    # short-lived installation token.  Leave blank to fall back to github_token.
    github_app_id: str = ""                   # e.g. "123456"
    github_app_private_key_path: str = ""     # path to .pem file; never commit the key itself
    github_installation_id: str = ""          # org installation ID (visible in GitHub App settings)

    # ── The Metorite GitHub App (WS-54 GH-1, github_integration.md §6, §14) ──
    #
    # Metorite owns one GitHub App for each environment. These are OPERATOR
    # settings (D56). They live in /opt/acb/app/.env and in a key file on the
    # box, and scripts/secrets.sh pushes them (entries `github-app` and
    # `github-app-staging`). No customer row holds any of them. The names start
    # with GITHUB_APP_, a platform prefix of `env_guard`, so no tenant write
    # can set one. `github_app_id` and `github_app_private_key_path` above are
    # the App's too.
    #
    # `github_app_enabled` is the switch of the whole feature, and it ships
    # OFF. With it off the connect routes and `/webhooks/github` answer 404,
    # and the reconcile poll starts no task. A flip on a box is the gate
    # `enforcement-flip`. `connections/github_app.py` reads the key file once
    # for each process. Fence: tests/unit/test_github_app_auth.py.
    github_app_enabled: bool = False
    github_app_slug: str = ""                 # the App's URL name, e.g. "metorite"
    github_app_client_id: str = ""            # the JWT `iss`, and the OAuth client id
    github_app_client_secret: str = ""        # the OAuth client secret of the App
    github_app_webhook_secret: str = ""       # the HMAC key of X-Hub-Signature-256
    # The origin of the workbench of this environment. The auto-link accepts
    # only a task URL on this host, so a staging URL never links in production.
    app_public_url: str = "https://app.metorite.com"

    # ── The release record (WS-MCP SW-72, agent_coordination.md row SW-72) ──
    #
    # OPERATOR settings in the pattern of GH-1. They live in /opt/acb/app/.env,
    # and the `app-env` entry of scripts/secrets.sh pushes them. In v1 each box
    # serves ONE org: `release_record_org` is the org of every record, and the
    # route never takes the org from the body. `release_record_secret` is the
    # HMAC key of X-Metorite-Signature on `POST /releases`. The deploy workflow
    # holds the same key as the secret METORITE_RELEASE_KEY. With either value
    # empty, the route answers 404 and checks nothing. The names start with
    # RELEASE_, a platform prefix of `env_guard`, so no tenant write can set
    # one. Fence: tests/unit/test_release_events_r8.py.
    release_record_secret: str = ""
    release_record_org: str = ""

    # ── The WhatsApp link service (D272, TC-WA-1, team_chats.md §7.12) ──────
    #
    # OPERATOR settings. They live in /opt/acb/app/.env. The service holds the
    # same secret in its own env file. `wa_group_trial_secret` is the key of
    # the wire, version 2: HKDF takes the seal key and the sign key from it.
    # Empty is the default, and then the door `/internal/team-chats/*`
    # answers 404 and the control client calls nothing.
    # `wa_group_trial_control` is the control address of the service. Only a
    # loopback address works, and the client refuses each other one. The
    # org list is TEAM_CHATS_CONNECT_ORGS (`flag_registry.py`). `env_guard`
    # lists both names, so no tenant write can set one. Fences:
    # tests/unit/test_wa_wire.py, tests/unit/test_wa_connect_r8.py.
    wa_group_trial_secret: str = ""
    wa_group_trial_control: str = "http://127.0.0.1:8096"

    github_org: str = "FracktalWorks"         # org that owns agent-* and skill-* repos
    # Persistent clone root for agent workspaces + generated artifacts.
    # MUST NOT live under /tmp: systemd-tmpfiles wipes /tmp on every reboot,
    # which destroys all agent clones AND their artifacts at once. Defaults to
    # a dir under $HOME so it survives reboots; override with AGENTS_CLONE_DIR.
    agents_clone_dir: str = Field(
        default_factory=lambda: str(Path.home() / ".acb" / "agents")
    )

    # Custom Apps (App Workshop) workspace root — one folder per app slug.
    # Empty (the default) resolves to {agents_clone_dir}/custom_apps so app
    # workspaces share the reboot-safe home the agent clones use; override with
    # CUSTOM_APPS_ROOT to relocate. Resolution lives in
    # gateway.routes.apps.apps_root() (mirrors how agents_clone_dir consumers
    # resolve their paths).
    custom_apps_root: str = ""

    # T2 (React) App Workshop build dependency cache — react/react-dom/esbuild,
    # installed once at deploy time, never per-app. Empty (the default)
    # resolves to {agents_clone_dir}/vendor/t2-react; override with
    # CUSTOM_APPS_T2_VENDOR_DIR. Resolution lives in
    # gateway.routes.apps.t2_vendor_dir().
    custom_apps_t2_vendor_dir: str = ""

    # STU-MAPS MAPS-1a D6 (task 6249): the path of our own street map, one
    # PMTiles v3 file (`docs/street_map.md`). On the box it is
    # `/opt/acb/data/maps/street_map.pmtiles`. Empty (the default) means no
    # file: each tile of `/maps/tiles` answers 503 `street_map_missing`. The
    # gateway opens the file once, read only, and a change needs a restart.
    # `gateway.maps.street_map` is the one reader.
    maps_pmtiles_path: str = ""

    # STU-MAPS MAPS-2 D2 (task 6250): the key of hosted openrouteservice
    # (HeiGIT), which answers a road route until our own router (MAPS-6). An
    # OPERATOR secret: the owner puts it in `app.env` of the drop folder, and
    # `scripts/secrets.sh push app-env` writes it to /opt/acb/app/.env.
    # Empty (the default) means no key: `POST /maps/route` answers 503
    # `maps_route_unavailable` and calls nothing. `env_guard` lists the name,
    # so no tenant write can set it. `gateway.maps.openrouteservice` is the
    # one reader, and no log line and no answer holds the value. Fence:
    # tests/unit/test_maps_route.py.
    maps_ors_api_key: str = ""

    # Task 2464: the HOST build route (`POST /apps/{slug}/build`, `files.py`)
    # runs build_t2.mjs on the gateway box, beside every org's app dir. It
    # ships dark. Off (the default), the route builds nothing and tells the
    # member to ask the builder, whose sandbox build sees only its own app.
    # Only the owner sets CUSTOM_APPS_HOST_BUILD: `env_guard` refuses every
    # `CUSTOM_APPS_` name on a tenant write. Fence:
    # tests/unit/test_app_builder_t2_containment.py.
    custom_apps_host_build: bool = False

    # -- Bot git identity (written into every local clone via git config) --
    # Commits and PRs opened by Self_Mutation_Node carry this identity.
    # Create a dedicated GitHub machine user (or use the GitHub App's identity).
    github_bot_name: str = "Metorite"
    github_bot_email: str = ""                # default: {github_bot_name}@users.noreply.github.com

    # OpenHands Self-Mutation Sandbox (v2 — ADR-021)
    openhands_api_url: str = ""   # e.g. http://openhands:3000; leave blank to disable mutation

    # Copilot SDK Self-Mutation Sandbox (acb-mutation-runner) — WBS 1.2/1.3
    # A gateway tier alias (resolved dynamically to the configured model), NOT a
    # concrete provider/model. "openai/tier-powerful" was malformed — litellm
    # read it as provider=openai, model="tier-powerful" and 400'd.
    mutation_model: str = "tier-powerful"              # model the sandbox agent uses
    mutation_sandbox_image: str = "acb-mutation-runner:latest"
    mutation_timeout_seconds: int = 600              # hard cap on a single mutation run
    mutation_auto_pr: bool = True                    # open a GitHub PR after a successful fix

    # Resource/capability limits on the `docker run` invocation (BO-7 cheap
    # win 3/3 — the mutation-runner was the concrete precedent BO-7 wants
    # generalized to the normal agent load path, but it shipped with none of
    # its own: no --cap-drop, no --memory/--cpus, unrestricted on a 4GB VPS).
    # Conservative defaults sized for that box — mutation is an occasional,
    # on-demand run, not a resident service, so it doesn't need to compete
    # with Postgres/Redis/gateway/workbench for the whole machine.
    mutation_memory_limit: str = "2g"                # docker --memory
    mutation_cpu_limit: str = "2"                    # docker --cpus
    mutation_pids_limit: int = 512                   # docker --pids-limit (fork-bomb backstop)

    # Native-MAF mutation → monorepo PR (Part 1).
    # A native MAF agent (local_path, no git remote) can't push its self-mutation
    # anywhere, so approving one opens a PR against the Metorite monorepo
    # that edits apps/agents/agent-<name>/ in place. These configure that flow.
    #
    # ⚠️ DEV-ONLY — REPLACE BEFORE PRODUCTION/MULTI-TENANCY. Keep
    # mutation_monorepo_repo pointed ONLY at our own first-party monorepo, and
    # only in first-party/dev environments: third-party/customer agents must
    # never push to the shared monorepo. See
    # docs/DESIGN_LIMITATION_native_maf_mutation.md.
    #
    # The monorepo "owner/name" the PR is opened against. Leave blank to disable
    # the monorepo-PR path (native-MAF approvals then fall back to keep-local).
    mutation_monorepo_repo: str = ""                 # e.g. "Hathi-Labs/Metorite"
    mutation_monorepo_base: str = "main"             # PR base branch
    # Dedicated token with push + pull-request scope on the monorepo. Kept
    # separate from github_token (which only needs clone/read on agent repos) so
    # the broader monorepo-write credential is explicit. Falls back to
    # github_token when blank — see mutation_pr_token property below.
    mutation_pr_token: str = ""

    # Copilot SDK session sandbox (BO-7 phase 2 — containerize Copilot-SDK-
    # shaped agent execution: code_task and the App Workshop app-builder).
    # Unlike the mutation-runner sandbox (ships the whole SDK + a task driver
    # into the container, parsed via stdout sentinels), this containerizes
    # ONLY the `copilot` CLI binary as a TCP JSON-RPC server (the SDK's own
    # `cli_url` transport — see copilot/client.py). All host-side
    # orchestration — MetoriteCopilotAgent, event streaming, permission
    # handling — is unchanged; it just talks to a socket instead of a local
    # subprocess. See orchestrator/copilot_sandbox.py.
    #
    # Comma-separated subset of {"code_task", "app_builder"} — which call
    # sites route through the sandbox. Empty (default) = fully off, in-process
    # everywhere, zero behavior change. Spawn/readiness failure always falls
    # back to the existing in-process path — never hard-fails a call because
    # the sandbox didn't come up.
    copilot_sandbox_scope: str = ""
    copilot_sandbox_image: str = "acb-copilot-sandbox:latest"
    copilot_sandbox_port: int = 41041           # container-internal CLI server port
    copilot_sandbox_memory_limit: str = "768m"  # docker --memory (one interactive session, not a full self-mutation+pytest run)
    copilot_sandbox_cpu_limit: str = "1"        # docker --cpus
    copilot_sandbox_pids_limit: int = 256       # docker --pids-limit (fork-bomb backstop)
    copilot_sandbox_ready_timeout_seconds: float = 8.0   # spawn+TCP-ready budget before falling back in-process
    copilot_sandbox_idle_ttl_seconds: int = 600          # app-builder sticky-container reap window
    copilot_sandbox_state_dir: str = ""         # "" resolves to {agents_clone_dir}/.copilot-sandbox-state

    # WS-43c — the sandbox broker (orchestrator/sandbox_broker.py, spec
    # project-docs/specs/maf_coding_engine.md §7.1, D83). It ships DARK.
    #
    # MAF_CODING_SCOPE is a comma list of `<target>:<org>` entries. A target is
    # `code_task` or `app_builder`. An org is one organization id, or `*` for
    # every organization. Empty (the default) turns every target off, and the
    # broker then starts no container. To set it on production is the owner
    # gate WS43-G3. The parser is sandbox_broker.parse_maf_coding_scope, and an
    # unknown target makes the whole value fail closed.
    maf_coding_scope: str = ""
    # The sandbox image, by an immutable reference only: `name@sha256:<digest>`
    # or a local image id `sha256:<id>`. The broker refuses a tag. Empty (the
    # default) means no image, so the broker starts nothing. WS-43b builds the
    # image, and to load it on the box is the owner gate WS43-G2.
    sandbox_image: str = ""
    # The container limits of §7.1 rule 6. `sandbox_memory` sets both
    # `--memory` and `--memory-swap`, so the container gets no swap.
    sandbox_cpus: str = "1"
    sandbox_memory: str = "1g"
    sandbox_pids_limit: int = 256
    sandbox_tmpfs_mb: int = 256                 # the /tmp tmpfs size
    # Exec limits of §7.1 rule 9: the longest timeout one exec may ask for, and
    # the output cap (the first half and the last half are kept).
    sandbox_exec_max_timeout_seconds: int = 300
    sandbox_output_cap_bytes: int = 12288
    # Caps of §7.1 rule 8: the per-organization fair share, and the box cap.
    # A start refuses when `sandbox_max_per_org` is above `sandbox_max_total`.
    sandbox_max_per_org: int = 2
    sandbox_max_total: int = 4
    compute_max_per_org: int = 1
    compute_max_total: int = 1
    # SBX-4b1 (agent_sandbox.md §5.6 and §12.4 decisions 1 and 8). The caps of
    # the `tools` target: one container for each org, and one on the box. A
    # `tools` container also counts against the two caps above. At a cap the
    # build gets "busy". The whole build of one user tool has
    # `user_tool_step_seconds_build` seconds: the session, the installs and
    # the smoke rounds. Fence: tests/unit/test_user_tool_build.py.
    user_tool_max_per_org: int = 1
    # SBX-12a (agent_sandbox.md §6.7 and §12.12 decision 2). The repairs of
    # one failed run of a user tool. 0 stops each repair. A value above 1
    # reads as 1 (D187.3), and a negative value reads as 0. A change needs a
    # restart. Fence: tests/unit/test_user_tool_repair.py.
    user_tool_repairs_per_run: int = 1
    # SBX-12b1 (agent_sandbox.md §12.12, SBX-12b1 D6; owner answer q4a,
    # 2026-12-10). A platform setting, default OFF. True lets the repair run
    # for a tool that writes: version N+1 keeps the write scopes of version
    # N, and its smoke rounds and first run are dry. It needs
    # user_tool_repairs_per_run above 0 too. A fault reads as off. A change
    # needs a restart. Fence: tests/unit/test_user_tool_repair.py.
    user_tool_repair_writes: bool = False
    # SBX-12c (agent_sandbox.md §12.12, SBX-12c D1; owner answer q3a,
    # 2026-12-10). A platform setting, default OFF. True lets a member who
    # runs a tool of another member (by an install or by a pin) get one
    # repair of it: version N+1 goes in the package of the owner, and a
    # private pin runs it for that member only. It needs
    # user_tool_repairs_per_run above 0 too, and it never covers a tool with a
    # write scope (q4a). A fault reads as off. A change needs a restart.
    # Fence: tests/unit/test_user_tool_repair.py.
    user_tool_repair_others: bool = False
    user_tool_max_total: int = 1
    user_tool_step_seconds_build: int = 600
    # SBX-4b2 (agent_sandbox.md §6.9 and §12.4 decision 13). The model of the
    # build session of `build_tool`. The default is the tier of `code_task`.
    # Fence: tests/unit/test_user_tool_build.py.
    user_tool_build_model: str = "tier-balanced"
    # Disk checks of §7.1 rule 10. The floor is the free space of the file
    # system that holds state_root(). The owner sizes it at WS43-G3.
    sandbox_min_free_disk_mb: int = 5120
    sandbox_workspace_quota_mb: int = 2048
    # The quota also bounds the count of entries (files, dirs and links) in
    # the working dir, so a flood of small files cannot use up the inodes of
    # the host file system. Review of PR #591.
    sandbox_workspace_max_files: int = 100_000
    # The reaper of §7.1 rule 12.
    sandbox_idle_ttl_seconds: int = 600
    sandbox_max_lifetime_seconds: int = 7200
    sandbox_reaper_interval_seconds: int = 60
    # Where the broker keeps its sandbox-dir list and the empty `.git` cover.
    # It must lie outside every mount root. "" resolves to
    # {agents_clone_dir}/sandbox-broker, a sibling of state/ and repos/.
    sandbox_state_dir: str = ""
    # SBX-8 (agent_sandbox.md §4.3). The container runtime: `runc` (the
    # default, Docker's own) or `runsc` (gVisor). Any other value refuses
    # each start. Plain `str`, so a bad value refuses a start and never
    # stops the boot. To install `runsc` on a box is the owner gate WS43-G5.
    sandbox_runtime: str = "runc"
    # SBX-15 (agent_sandbox.md §4.6, D187). `docker` (the default) runs the
    # containers on the local daemon. `docker-remote` runs them on the
    # daemon of the dedicated sandbox box, at `sandbox_docker_host`
    # (`ssh://user@10.x.x.x` or `tcp://`). Only the broker's own `docker`
    # child gets that value, as DOCKER_HOST. On `docker-remote` a start
    # outside dev (ACB_ENV) refuses `runc`, so production runs `runsc` only.
    # The remote backend runs `code_task` and `tools`, and only `tools` gets
    # egress there (agent_sandbox.md §12.10). To set it on
    # production is the owner gate SBX-G11.
    sandbox_backend: str = "docker"
    sandbox_docker_host: str = ""
    # Outside dev, `ssh://` and `tcp://` refuse a loopback host, and
    # `tcp://` needs TLS with a client certificate. This is the dir of that
    # certificate (ca.pem, cert.pem, key.pem). Only the broker's `docker`
    # child gets it, as DOCKER_CERT_PATH with DOCKER_TLS_VERIFY=1.
    sandbox_docker_cert_path: str = ""
    # The size of the `/workspace` tmpfs of a remote container. The broker
    # copies the working dir in before each command and copies it back
    # after, so a working dir above this size refuses. Keep it below
    # `sandbox_memory`, because a tmpfs uses the memory of the container.
    sandbox_remote_workspace_mb: int = 512
    # WS-43g1 (maf_coding_engine.md §7.3, task 4009) — egress. It ships DARK.
    # Off (the default), `grant_egress` refuses, and the broker makes no
    # proxy container and no egress network. To turn it on in production is
    # WS43-G1, and it needs the host firewall rule on the box first.
    sandbox_egress_enabled: bool = False
    # The hosts that a grant may name. An entry matches one host exactly, or
    # with a leading dot the subdomains at a dot boundary. The owner sets the
    # production list (WS43-G4).
    sandbox_egress_allow_hosts: str = "pypi.org,files.pythonhosted.org"
    # The door forward (done-when 9): `<ip>:<port>` of the gateway door. The
    # proxy sends `metorite-api.sandbox` there with no DNS lookup. Empty (the
    # default) refuses the door. A name refuses too.
    sandbox_egress_door_upstream: str = ""
    # The longest life of a grant. The run's end revokes it first.
    sandbox_egress_grant_ttl_seconds: int = 1800
    # BH-3a (box_hardening.md §5 BH-3) — the broker socket. It ships DARK.
    # Empty (the default) keeps the in-process broker. A path makes the
    # gateway a client of the broker unit (`python -m
    # orchestrator.sandbox_broker_server`): compute goes through the socket,
    # and the gateway starts no container and sweeps none. The server listens
    # on the same path. Fence: tests/unit/test_sandbox_broker_socket.py.
    sandbox_broker_socket: str = ""
    # The uids that the server takes a connection from, by SO_PEERCRED. A
    # comma or space list of numbers. Empty (the default) is the server's own
    # uid only. A value that does not parse refuses every connection.
    sandbox_broker_peer_uids: str = ""

    # Agent dependency installs (packages/acb_skills/acb_skills/loader.py
    # _install_agent_deps) — RCE guard (BO-7 fast pass). Agent repos'
    # requirements.txt/pyproject.toml install straight into the SHARED
    # gateway venv via pip/uv, ahead of any tool-call permission gate; an
    # sdist's setup.py / PEP 517 build backend can run arbitrary code during
    # that install. Default False forces --only-binary=:all: (wheels only —
    # a pure install has no code-execution step; the overwhelming majority of
    # PyPI ships wheels). Set True only for a specific, vetted environment
    # that genuinely needs a source-only package — this widens every agent's
    # install, not just one.
    agent_deps_allow_source_builds: bool = False

    # ── Native MAF session persistence (WS-43, maf_coding_engine.md §15.9) ──
    #
    # `MAF_NATIVE_SESSIONS`, default OFF. It covers every native MAF agent.
    # ON gives a native run its earlier turns as structured messages, and the
    # per-run context (system_context, memory_context, the persona) through a
    # MAF context provider attached to that run only (WS-43t1). WS-43t2 adds
    # the stored session behind the same flag. OFF means no change: the run
    # input is the string prompt, byte for byte. The one reader is
    # `orchestrator.executor._native_sessions_enabled`.
    #
    # 🔴 The production flip is OWNER-GATE (WS43-G13), and its one-week soak
    # gates the confirm-turn moves (§15.9.8). Fence:
    # tests/unit/test_native_session_persistence.py (WS43-F20).
    maf_native_sessions: bool = False
    # The byte backstop of a stored session (§15.9.6), `MAF_SESSION_MAX_BYTES`.
    # The compaction runs first. A `session_json` still larger than this
    # compacts again with a smaller budget (task 5883). If it is still too
    # large, it is not saved, the store logs `native_session.save_refused`,
    # and the next turn uses the text history. 8 MiB since task 5883, because
    # a history of 500,000 tokens passes 2 MiB. The reader is
    # `orchestrator.native_session_store.finish_turn`.
    maf_session_max_bytes: int = 8 * 1024 * 1024

    # ── MCP OAuth for an org connection (WS-54 IN-8a, D98) ──────────────────
    #
    # `MCP_OAUTH_ENABLED`, default OFF. OFF: the start route, the callback and
    # the client-metadata document answer 404, and a run leaves out each MCP
    # server whose row holds OAuth tokens (log `mcp.oauth_disabled`). ON: an
    # admin can connect an MCP server that needs a consent, and the connection
    # acts as that admin at the provider. The one reader is
    # `gateway.connections.mcp_oauth.oauth_enabled`. `env_guard` refuses each
    # `*_ENABLED` name on each Integrations write.
    #
    # 🔴 A flip on a box is gate `enforcement-flip`, and it waits for the
    # owner's real consent test (integrations_console.md §3.6.10, act 1).
    # Fence: tests/unit/test_mcp_oauth_flow.py.
    mcp_oauth_enabled: bool = False

    # ── A durable "needs input" (WS-51 S2, chat_run_continuity.md §4 S2) ────
    #
    # `CHAT_DURABLE_ASKS`, default OFF. OFF means no change: no row is written,
    # no run parks, and `/chat/active-sessions` reports every run as
    # `running`. ON writes one `chat_pending_ask` row for each card a run
    # waits on. After `CHAT_ASK_PARK_SECONDS` with no answer, the run saves its
    # reply and ends, and the row stays `parked`. A late answer then starts a
    # new run. The one reader is `orchestrator.pending_ask.durable_asks_enabled`.
    # Fence: tests/unit/test_pending_ask_flow.py.
    chat_durable_asks: bool = False
    # ── An unknown tool name loads its pack (chat_failure_modes.md §4.2 B1) ─
    #
    # `CHAT_TOOL_AUTOLOAD`, default OFF. D-HRD-1 (D217) allows the load, and
    # it ships dark. The answer to an unknown tool name is always on, and it
    # names the pack. ON: when the member may use that pack, the turn also
    # loads it through the loader's own guards. The one reader is
    # `acb_skills.unknown_tool.autoload_enabled`.
    # Fence: tests/unit/test_unknown_tool_answer.py.
    chat_tool_autoload: bool = False
    # How long a run waits on a card before it parks, in seconds. The spec
    # says "about ten minutes". With the flag OFF, `ASK_USER_TIMEOUT` (1 h)
    # still bounds the wait.
    chat_ask_park_seconds: int = 600
    # How long a parked question stays answerable, in hours.
    chat_ask_ttl_hours: int = 168


    # ── The run cap (WS-51 D-3, owner decision 2026-10-10) ──────────────────
    #
    # `CHAT_MAX_RUNS_PER_MEMBER`, default 5. A member may have at most this
    # many live assistant runs at one time. `/agent/run/stream` refuses the
    # next one with 429 `too_many_runs`. A steer into a live run is not a new
    # run, so it never counts. 0 means no cap. There is NO org cap, by the
    # owner's call: an org can have many people. A caller with no member
    # (automation, cron, a service) is not capped and never counts. The one
    # reader is `orchestrator.run_cap.run_cap_limit`.
    # Fence: tests/unit/test_run_cap.py.
    chat_max_runs_per_member: int = 5

    # ── The limits of one chat answer (task 6367, Aroh) ─────────────────────
    #
    # `CHAT_STEP_LIMIT`, default 20: the model requests of one answer, the
    # root run and each sub-run together. `CHAT_SPEND_LIMIT_USD`, default
    # 0.50: the USD of one answer. Each acts only for an org of its list in
    # flag_registry.py (`CHAT_STEP_LIMIT_ORGS`, `CHAT_SPEND_LIMIT_ORGS`). The
    # readers are `orchestrator.answer_limits.step_limit` and `spend_limit_usd`.
    # A restart applies a change. Fence: tests/unit/test_chat_runaway.py.
    chat_step_limit: int = 20
    chat_spend_limit_usd: float = 0.50

    # Copilot SDK chat (coworker sessions via /copilot/chat)
    # Auth order: LITELLM_MASTER_KEY → gateway /v1  |  GITHUB_TOKEN → api.githubcopilot.com
    # Model must be available in whichever provider is active.
    # Also controls the model injected into GitHubCopilotAgent Tier-1.5 runs.
    # Valid values (Copilot API): gpt-4o, gpt-4o-mini, claude-sonnet-4-5, o3-mini, o1
    # Default ALL agents/chats to LiteLLM's balanced tier (routed BYOK through the
    # gateway /v1 → DeepSeek), instead of GitHub Copilot's auto model selection.
    # Override per-deployment in .env (COPILOT_CHAT_MODEL) if needed.
    copilot_chat_model: str = "tier-balanced"

    # BYOK-by-default: route EVERY Copilot SDK agent through the LiteLLM gateway
    # (/v1 BYOK) instead of api.githubcopilot.com.  When on (the default), any
    # resolved model is BYOK-routed; a bare model name the gateway doesn't
    # expose (e.g. an .agent.md ``claude-sonnet-4-5``) is normalized to
    # ``copilot_chat_model`` (tier-balanced) so it always resolves.  Set
    # COPILOT_BYOK_DEFAULT=false to allow bare names to hit GitHub Copilot direct.
    copilot_byok_default: bool = True

    # ---------------------------------------------------------------------------
    # OAuth 2.0 authorization-code flow (M2.6) — Integration token exchange.
    # The Control Plane Integration page redirects to each provider's consent
    # screen; the callback exchanges the code for access + refresh tokens, which
    # are persisted to .env and injected into agents at run time.
    # ---------------------------------------------------------------------------
    # Public base URL the provider redirects back to (no trailing slash).
    oauth_redirect_base: str = "http://localhost:8000"

    # ⚠️ The ClickUp OAuth app fields were REMOVED 2026-08-24 by D52.

    # ⚠️ The Google OAuth app fields of the retired route (`google_client_id`,
    # `google_client_secret` and the three `google_*_token` names) were
    # REMOVED 2026-10-14 by WS-17 EM-G11b. `extra="ignore"` lets a box that
    # still holds a value start. `env_guard` keeps GOOGLE_CLIENT_ID and
    # GOOGLE_CLIENT_SECRET on the platform list.

    # Zoho access token cache (refresh_token already above)
    zoho_access_token: str = ""
    zoho_token_expiry: str = ""


    # Apollo.io (prospecting, contact enrichment)
    apollo_api_key: str = ""
    apollo_base_url: str = "https://api.apollo.io/v1"

    # Google Maps Platform (Places API — used by sales-prospector Step 1)
    google_maps_api_key: str = ""

    # Instantly.ai (email sequencing — used by sales-prospector Step 7)
    instantly_api_key: str = ""
    instantly_base_url: str = "https://api.instantly.ai/api/v1"

    # SMTP outbound (generic email send fallback)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True

    # SerpAPI (Google search results — used by research/prospecting agents)
    serpapi_api_key: str = ""

    # Apify (web scraping actors)
    apify_api_token: str = ""

    # AnyMailFinder (email discovery)
    anymailfinder_api_key: str = ""

    # Google Sheets (service-account key path, its own key only since EM-G11b)
    google_sheets_sa_json_path: str = ""

    # ---------------------------------------------------------------------------
    # Memory layer (WBS 2.5) — Mem0 episodic memory + Graphiti bi-temporal KG
    # ---------------------------------------------------------------------------

    # Mem0 — episodic memory per user (cross-session facts).
    # Backend: Postgres + pgvector (no new infra when mem0_enabled=true).
    # Set mem0_enabled=true once MEM0_ENABLED=true is in .env and the Postgres
    # schema migration (07_mem0_schema.sql) has run.
    mem0_enabled: bool = False

    # Graphiti — bi-temporal entity KG.
    # Requires Neo4j running (docker compose --profile memory up -d neo4j).
    graphiti_enabled: bool = False
    neo4j_url: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = ""   # required when graphiti_enabled=true

    # Email semantic search (Phase 2) — embed emails into email_embeddings
    # (pgvector) and blend cosine similarity with full-text rank on the
    # hybrid=true path of /email/search. OFF by default: lexical FTS (Phase 1)
    # is complete on its own, and embedding a mailbox costs tokens + a background
    # sweep. Turn on once migration 73 has run.
    email_semantic_search_enabled: bool = False
    # One model for all email embeddings. The vector column in migration 73 is
    # sized 1536 for this default; changing to a different-dimension model
    # (e.g. gemini text-embedding-004 = 768) requires recreating the column and
    # re-embedding — the model is stored per row so that migration is scriptable.
    email_embedding_model: str = "text-embedding-3-small"
    email_embedding_dim: int = 1536

    # ── The Graph delta of Outlook, in shadow (WS-17 EM-T4d) ────────────────
    #
    # `email_outlook_delta` is `off`, `shadow` or `on`. The default is `off`,
    # and an unknown value resolves to `off`. EM-T4d refuses `on`: it resolves
    # to `shadow` and logs `email.delta_mode_refused`. In `shadow` a poll runs
    # the full sweep AND the delta, and writes from the sweep only, so the
    # mode ADDS Graph calls. `email_outlook_delta_accounts` lists the account
    # ids that run the mode, with a comma between ids. An empty list runs no
    # delta. The one reader is `email_ingestion.scheduler.outlook_delta_mode`.
    #
    # 🔴 OWNER-GATE on a box (`enforcement-flip`, work_plan.md §6 row D4): any
    # value other than `off`, and any id in the list. Spec:
    # email_app_master_plan.md §10.4.6 EM-T4d. Fence:
    # tests/unit/test_outlook_delta_shadow.py.
    email_outlook_delta: str = "off"
    email_outlook_delta_accounts: str = ""

    # The storage limit of ONE mailbox, in MB (WS-17 EM-T6c, D-EM-14, owner
    # answer Q1). It is 2 GB since the owner's word of 2026-11-04. The meter
    # counts the copy that Metorite keeps, never the mailbox in Outlook.
    # ``email_ingestion.storage`` reads it, and the limit in bytes is this
    # value times 1,048,576. A mailbox that the old limit stopped goes on
    # with its import at its next loop cycle (EM-T6f). A change on a box is
    # gate ``env-write``. Fence: tests/unit/test_email_storage_limit.py.
    email_mailbox_storage_limit_mb: int = 2048

    # ── The HTML hot window (WS-17 EM-S1, D-EM-49) ──────────────────────────
    #
    # `email_html_from_provider` opens `GET /email/messages/{id}/html` and the
    # `html_remote` signal. With it false, the route answers 404 and the signal
    # stays false. `email_html_hot_only` stops each writer from storing the
    # `body_html` of a message older than the hot window. It acts only when the
    # first flag is true too, so a writer never drops HTML that the pane cannot
    # get again. The one reader of both is `email_ingestion.html_tier`.
    #
    # 🔴 The value `true` on a box is gate `enforcement-flip` (work_plan.md §6
    # row D4). Spec: email_app_master_plan.md §14.6.1. Fence:
    # tests/unit/test_email_html_tier.py.
    email_html_from_provider: bool = False
    email_html_hot_only: bool = False

    # ── The sync window of a mailbox (WS-17 HIST-1, D-EM-54, D-EM-56) ───────
    #
    # `email_sync_window_choice` lets a mailbox with a chosen window sync past
    # 180 days, up to 730 days, and opens
    # `GET /email/accounts/{id}/import/estimate`. With it false, each mailbox
    # keeps the floor of 180 days and the route answers 404. A window past
    # 180 days also needs `html_tier.hot_only()`. The one reader is
    # `email_ingestion.window_policy`.
    #
    # 🔴 The value `true` on a box is OWNER ONLY (Flip C, work_plan.md §6 row
    # D4), because a longer window costs AI compute. Spec:
    # email_app_master_plan.md §14.4.5 and §14.6.6. Fences:
    # tests/unit/test_email_import_floor.py,
    # tests/unit/test_email_import_estimate.py.
    email_sync_window_choice: bool = False

    # ── The mail history of a mailbox (WS-17 HIST-2, D-EM-74) ───────────────
    #
    # `email_history_extend` opens `POST /email/accounts/{id}/import/extend`
    # and `.../import/stop`, and lets the scheduler run the history phase.
    # With it false, both routes answer 404, the PATCH with `import_months`
    # restarts the first import as before, and no sync runs a history share.
    # The one reader is `email_ingestion.window_policy.history_on`. Spec:
    # email_app_master_plan.md §14.4.5b. Fences:
    # tests/unit/test_email_history_extend.py and its R8 file.
    email_history_extend: bool = False

    # ── The shared mailbox (WS-65 SM-2, 2026-10-23) ─────────────────────────
    #
    # `email_shared_mailbox` opens the shared arm of the one mailbox access
    # seam, `gateway.routes.email.mailbox_access`, which is its one reader.
    # With it false, each owner check reads the private arm only, with the
    # same SQL text as before WS-65, so a grant row gives no access to anyone.
    # With it true, a member reaches a shared mailbox through a grant of
    # `email_mailbox_grants` at the level that the act needs, and the
    # connector loses the access that `user_id` gave (D-SM-3).
    #
    # 🔴 The value `true` on a box is gate `enforcement-flip`, and in
    # production it waits for SM-10 and the owner's word (shared_mailbox.md
    # §10). Fence: tests/unit/test_email_shared_mailbox_r8.py.
    email_shared_mailbox: bool = False

    # Task-manager semantic capability matching (spec §5, Phase 2) — embed each
    # person's capability text (role · skills · résumé) into people
    # .capability_embedding and blend cosine similarity with the keyword match
    # when suggesting an assignee. OFF by default: keyword matching is complete on
    # its own and embedding the roster costs tokens. Turn on once migration 75 has
    # run. Reuses email_embedding_model (one embedder for the whole app).
    task_semantic_match_enabled: bool = False

    # WhatsApp semantic search (spec §W10) — embed each message (body +
    # voice-note transcript) into wa_message_embeddings (pgvector) and blend
    # cosine similarity with the full-text rank on the hybrid=true path of
    # /whatsapp/search. OFF by default: lexical FTS is complete on its own and
    # embedding history costs tokens. ⚠️ Leave it off: nothing writes embeddings since
    # task 6787 deleted the background job, so each search would pay for no gain. Reuses email_embedding_model/dim (one embedder for the app).
    whatsapp_semantic_search_enabled: bool = False

    # ── The WhatsApp assistant channel (WS-47 WAC-1, 2026-10-09) ────────────
    #
    # A member chats with Metorite from their own WhatsApp, through ONE bot
    # number that belongs to the platform (D-WAC-1). These three are platform
    # configuration on the box, never tenant data. Spec:
    # project-docs/specs/whatsapp_assistant_channel.md §5.1.
    #
    # `whatsapp_assistant_enabled` is the kill switch, default OFF.
    # `whatsapp_assistant_orgs` lists the organization ids that may link a
    # phone, with a comma between ids. An empty list allows no organization,
    # and there is no `*`. `whatsapp_assistant_display_number` is the bot's
    # phone number, digits only with the country code and no "+", for the
    # `wa.me` link. A value that is not 8 to 15 digits reads as unset.
    #
    # The one reader of all five is
    # `gateway.routes.whatsapp_channel.flags`. It takes the organization from
    # `current_tenant()`, never from request input. `env_guard` refuses each
    # `WHATSAPP_*` name on each Integrations write, so only the env file of
    # the box sets them. Restart the gateway after a change.
    #
    # 🔴 A flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_wac_link_code.py.
    whatsapp_assistant_enabled: bool = False
    whatsapp_assistant_display_number: str = ""
    # WAC-2: the webhook sends a batch for this Meta phone number id to the
    # bot path, and never to the WS-20 inbox. The bot replies with this
    # System User token. Both are platform configuration (§5.1). The one
    # reader is `whatsapp_channel.flags`. 🔴 The token is a secret: no log
    # line, no answer and no error text may carry it. Fence:
    # tests/unit/test_wac_bot_inbound.py.
    whatsapp_assistant_phone_number_id: str = ""
    whatsapp_assistant_access_token: str = ""
    # WAC-10a (spec §12): the WhatsApp run profile and its native UI. ON, a
    # bot run drops the web-only tools, gets `whatsapp_ui`, and shows the
    # typing indicator. OFF, the run is the WAC-3 run, and since WN-10b it
    # holds no web-only tool either. Default OFF. Fence:
    # tests/unit/test_wac_native_ui.py.
    whatsapp_assistant_native_ui: bool = False
    # WAC-10f (spec §13.8): WhatsApp charts drawn by the web app's chart
    # engine (`src/lib/charts/render.mjs`, run as a child process), in the
    # product's one chart language. OFF, the old SVG renderer draws the four
    # old kinds. Default OFF. `whatsapp_chart_node` names the Node binary.
    # Fence: tests/unit/test_wac_chart_engine.py.
    whatsapp_chart_engine: bool = False
    whatsapp_chart_node: str = "node"
    # WAC-12 (spec §15): the bot makes a deck or a report as a PDF, through
    # `gateway.pdf_render`, and sends it as a file. Default OFF. It works only
    # with the native UI above ON. Fence: tests/unit/test_wac_documents.py.
    whatsapp_documents: bool = False
    # WAC-4 (spec §14): a confirmed write from WhatsApp. ON, with the profile
    # above also ON, `create_task` parks its act in an org of
    # `whatsapp_assistant_writes_orgs`, and the member's Confirm runs it. OFF,
    # or an org off the list, every card stays refused. Default OFF, and an
    # empty list allows no org. Turning it on for an org is the owner's act
    # (WAC-9). Fence: tests/unit/test_wac_writes.py.
    whatsapp_assistant_writes: bool = False

    # ── External agent access (WS-55 EA-1, D97) ─────────────────────────────
    #
    # An outside agent reaches Metorite over MCP with an opaque token (spec
    # project-docs/specs/external_agent_access.md §5.5). `agent_access_enabled`
    # is the kill switch, default OFF. While it is false, every route of
    # EA-2a answers 404: the edge's metadata, `token` and `revoke`, and the
    # gateway's `/agent-access/*`. `acb_auth.agent_oauth.enabled` reads it.
    #
    # The lifetimes, in seconds. `acb_auth.agent_tokens` reads the first four.
    # An access token lives one hour, a refresh token 30 days and an
    # authorization code 60 seconds. A connection expires 90 days after it
    # last issued a token: each token issue and each refresh moves its
    # `expires_at` to now plus this value. An expired connection issues no
    # token, and the token lookup refuses every token of it. There is no
    # grace window on a refresh: two refreshes at once revoke the connection.
    #
    # `agent_client_unused_ttl_s` has NO reader yet. EA-2b (dynamic client
    # registration) is to read it, so an unused registered client expires
    # after one day.
    #
    # `env_guard` refuses each `AGENT_*` name on each Integrations write, so
    # only the env file of the box sets them. 🔴 A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_agent_connection_tokens.py.
    agent_access_enabled: bool = False
    # EA-6a (EA3-29, spec §6.1 and §9.2): the second switch, for the WRITE
    # tools. Default OFF. While it is false, branch 0 refuses every method
    # other than GET with 401, so the read tools work and no write lands.
    # `acb_auth.agent_oauth.writes_enabled` is the one reader. Only the
    # gateway reads it. 🔴 A flip on a box is gate `enforcement-flip`.
    agent_access_writes_enabled: bool = False
    # EA-12a (spec §12.1, EA12-3): agent runs on a task. Default OFF. While
    # it is false, each route of `gateway/routes/projects/agent_runs.py`
    # answers 404, and the task rows carry no `agent_state`. EA-12b: the
    # edge reads it too, and leaves the six agent-run tools out of
    # `tools/list` while it is false. So both units need the same value.
    # `acb_auth.agent_oauth.runs_enabled` is the one reader. 🔴 A flip on a
    # box is gate `enforcement-flip`.
    agent_runs_enabled: bool = False
    # SW-43 (spec agent_coordination.md §3.9): a member takes back an answer
    # to an agent's question, while no agent activity follows it. Default
    # OFF. While it is false, the withdraw route answers 404 and the run wire
    # has no `answer` field. `acb_auth.agent_oauth.answer_change_enabled` is
    # the one reader. 🔴 A flip on a box is gate `enforcement-flip`.
    agent_answer_change_enabled: bool = False
    # SW-23 (spec agent_coordination.md SW-23): a task carries a Check, a
    # read-only command that an agent runs. Default OFF. While it is false,
    # `POST /projects/tasks/{id}/check-result` answers 404, a task write that
    # sends `check_text` gets 422, the task rows carry no `check` key, and the
    # edge leaves `report_check` and the `check` input out of `tools/list`.
    # Both units read it, so both need the same value.
    # `acb_auth.agent_oauth.task_checks_enabled` is the one reader. 🔴 A flip
    # on a box is gate `enforcement-flip`.
    agent_task_checks_enabled: bool = False
    # SW-18a (spec agent_coordination.md SW-18a): a person accepts agent work
    # before it is done. Default OFF. While it is false, the approve route
    # (`POST /projects/tasks/{id}/agent-review`) answers 404, and an agent's
    # move to done goes to done as before, whatever the policy
    # `review_required` says. The setting is that key of the policy store,
    # behind `AGENT_POLICY_ORGS` (SW-94, owner 2026-11-26). The edge reads it
    # too, for the review sentences of two tool texts, so both units need the
    # same value. `acb_auth.agent_oauth.agent_review_enabled` is the one
    # reader. 🔴 A flip on a box is gate `enforcement-flip`.
    agent_review_enabled: bool = False
    # SW-7 (spec §12.5): MCP sessions at the edge. Default OFF. While it is
    # false, `initialize` answers no `Mcp-Session-Id`, an id that a client
    # still sends is read as no session (never a 404), and no
    # `X-Agent-Session` is signed, so every call behaves as before SW-7.
    # Only the edge reads it. `acb_auth.agent_oauth.mcp_sessions_enabled` is
    # the one reader. 🔴 A flip on a box is gate `enforcement-flip`.
    agent_mcp_sessions_enabled: bool = False
    # EA-3c-1 (external_agent_access.md §5.3a, §12.5a): the MCP revision
    # `2026-07-28` at the edge. Default OFF. While it is false, the edge
    # answers each byte as before: `server/discover` gets `-32601`, a
    # `2026-07-28` header gets 400 `-32600`, and `initialize` never answers
    # `2026-07-28`. Only the edge reads it.
    # `acb_auth.agent_oauth.mcp_2026_enabled` is the one reader. 🔴 A flip on
    # a box is gate `enforcement-flip`, after the two-terminal Claude Code test of EA-3c-5.
    agent_mcp_2026_enabled: bool = False
    # Task 2474 (external_agent_access.md §12.5b): the tool-list hint. Default
    # OFF. On, `initialize` puts the fingerprint of the tool list in the
    # `Mcp-Session-Id`, and `my_work` and `whoami` tell a session whose
    # fingerprint differs to reconnect. Off, the edge mints the id of before
    # and adds no hint. It needs `agent_mcp_sessions_enabled` too. Only the
    # edge reads it. `acb_auth.agent_oauth.mcp_tools_hint_enabled` is the one
    # reader. After the flip, a rollback to code before task 2474 gives each
    # live session a 404, and the client sends `initialize` again.
    # 🔴 A flip on a box is gate `enforcement-flip`.
    agent_mcp_tools_hint_enabled: bool = False
    # EA-19b (external_agent_access.md §10.9, D-EA-5): box tokens, the one
    # access token of a headless agent box, with no refresh token. Default
    # OFF. While it is false, the edge bearer check and the connection read
    # of branch 0 refuse a box connection, so a box token gets 401. It is a
    # pause and not a kill: `/oauth/revoke` and the revoke routes still work,
    # and a flip back to on revives each box token that no one revoked. Both
    # units read it, so both need the same value, and a change needs a
    # restart of each. `acb_auth.agent_oauth.box_tokens_enabled` is the one
    # reader. 🔴 A flip on a box is gate `enforcement-flip`.
    agent_box_tokens_enabled: bool = False
    # SW-10a (spec §12.6): the sweep of stranded agent runs. Default OFF.
    # While it is false, the gateway starts no sweep task, so no fingerprint
    # and no recovery record exist, and no member gets a nudge. Only the
    # gateway reads it. `gateway.agent_run_sweep.sweep_enabled`
    # is the one reader. 🔴 A flip on a box is gate `enforcement-flip`.
    agent_run_sweep_enabled: bool = False
    # MCP-P1a (external_agent_access.md §19, AD-15): the apps that the app
    # door serves to an outside agent, by app id with a comma between ids,
    # for example `knowledge`. Empty, the default, serves none: the edge then
    # lists none of the four door tools, and branch 0 refuses each door call
    # with the coded 403 `app_off`. An id with no door manifest serves
    # nothing. Both units read it, so both need the same value.
    # `acb_auth.agent_oauth.door_apps` is the one reader. 🔴 A change on a
    # box is gate `enforcement-flip`. `knowledge` on production needs a dated
    # grant. `crm` and `email` there stay OWNER-GATE until MCP-P3 (§19.13).
    agent_door_apps: str = ""
    # D-EA-11 (external_agent_access.md §10.7): the first-party agent
    # clients. Exact CIMD client id URLs, with a comma between them. For a
    # listed client, `check` skips the consent page when the member already
    # holds a live connection of that client whose scopes cover the request,
    # and an approval replaces the member's older connection of that client.
    # Empty, the default, trusts no client, so every client gets the consent
    # page as before. `*` and an entry that is not a CIMD client id URL are
    # dropped. The match is exact: no case fold and no other normalization.
    # `acb_auth.agent_oauth.is_first_party` is the one reader. Only the
    # gateway reads it. 🔴 A change on a box is gate `enforcement-flip`.
    agent_first_party_client_ids: str = ""
    # MCP-G20 (external_agent_access.md §9.2, EA3-30): the write cap of one
    # agent connection. A connection makes at most `agent_write_cap` writes
    # in `agent_write_window_s` seconds, counted from its first write of the
    # window. Each item of `update_tasks` is one write. The defaults are the
    # EA-6a values, 120 in 600 s, so nothing changes until the owner sets
    # them. A value below 1 reads as the default. The gateway counts
    # (branch 0) and the edge names the numbers in each write tool, so both
    # units need the same value. Neither key is a `*_ORGS` or `*_MODES` key,
    # so a SIGHUP reload does not apply it: restart `acb-gateway` and
    # `acb-agent-edge` (`docs/flag_reload.md`). `acb_auth.agent_oauth.write_cap`
    # and `write_window_s` are the one readers. 🔴 A change on a box is gate
    # `enforcement-flip`.
    # MCP-G28a (D209): the cap has two counters, per connection, both in the
    # window of `agent_write_window_s`. `agent_write_cap` counts CALLS: one
    # for each single write, and one for each call of `update_tasks` (one
    # more for each further 50 rows of one call). `agent_write_row_cap`
    # counts ROWS: one for each signed write. So a batch of 50 rows costs 1
    # call and 50 rows, and a single write costs 1 call and 1 row. The row
    # cap default is 5000. `acb_auth.agent_oauth.write_row_cap` is its one
    # reader. The same restart and the same gate apply.
    agent_write_cap: int = 120
    agent_write_row_cap: int = 5000
    agent_write_window_s: int = 600
    # MCP-G28e (task 4124): when on, branch 0 counts the rows of a bulk move
    # from its body. `POST /projects/tasks/move` costs one row for each
    # distinct id of `task_ids` (the carried subtasks are not counted), and one
    # call for each further `WRITE_ROWS_PER_CALL` rows. The preview
    # `POST /projects/tasks/move/preview` costs its call and no row. Off: each
    # costs one call and one row, as before. `acb_auth.agent_oauth.
    # move_rows_enabled` is the one reader. It is not a `*_ORGS` or `*_MODES`
    # key, so restart `acb-gateway` to apply it. 🔴 It tightens a live cap: a
    # flip on a box is gate `enforcement-flip`.
    agent_write_move_rows: bool = False
    # WS-55 EA-7a (external_agent_access.md §15, task 7198): the request counts
    # of `/oauth/token` and `/oauth/revoke` on the edge, by source address. Past
    # a limit the edge answers 429 with `Retry-After`. It also turns on the turn
    # of their database part (`agent_edge.oauth_turn`), which answers 503 when it
    # is busy. An empty or unknown value is no boolean, so the edge does not start.
    # `AGENT_OAUTH_LIMIT_ENABLED` turns it on. `acb_auth.agent_oauth.
    # oauth_limit_enabled` is the one reader, and the numbers are constants
    # beside it. It is not a `*_ORGS` or `*_MODES` key, so restart
    # `acb-agent-edge` to apply it (`docs/flag_reload.md`). 🔴 A flip on a box
    # is gate `enforcement-flip`.
    agent_oauth_limit_enabled: bool = False
    # WS-MCP EA-7b (external_agent_access.md §15, task 7290): the request counts
    # of `/mcp` and of the pairing poll on the edge, by source address. Past a
    # limit `/mcp` answers 429 with `Retry-After`, and the poll answers
    # `slow_down`. EA-7c (task 7560) adds the three routes of a machine, with
    # 429. EA-7d (task 7572) adds the connector routes, with 429, and 403 for a
    # revoke. A request with a live token does not stay in the count.
    # `AGENT_DOOR_LIMIT_ENABLED` turns it on. `acb_auth.agent_oauth.
    # door_limit_enabled` is the one reader, and the numbers are constants
    # beside it. Restart `acb-agent-edge` to apply it (`docs/flag_reload.md`).
    # 🔴 A flip on a box is gate `enforcement-flip`.
    agent_door_limit_enabled: bool = False
    agent_access_token_ttl_s: int = 3600
    agent_refresh_token_ttl_s: int = 30 * 24 * 3600
    # MCP-G17f (external_agent_access.md §5.5, task 4032, owner directive
    # 2026-11-26): the grace window of a refresh token, in seconds. A refresh
    # token that its own client spent less than this many seconds ago gets a
    # new pair of the same connection, and it does not revoke the connection.
    # Two sessions that share one login and refresh at once then both keep
    # the board. 0, the default, turns the window off: rule 5 of
    # `acb_auth.agent_tokens` holds as before, and each reuse revokes.
    # `acb_auth.agent_oauth.refresh_reuse_grace_s` is the one reader. It
    # reads a value below 0 as 0, and a value above
    # `agent_oauth.REFRESH_REUSE_GRACE_MAX_S` (60) as 60. The env key is
    # `AGENT_REFRESH_REUSE_GRACE_S`. It is not a `*_ORGS` or `*_MODES` key,
    # so a SIGHUP reload does not apply it: restart `acb-agent-edge`, which
    # runs the token endpoint (`docs/flag_reload.md`). 🔴 A change on a box
    # is gate `enforcement-flip`.
    agent_refresh_reuse_grace_s: int = 0
    agent_code_ttl_s: int = 60
    agent_connection_idle_ttl_s: int = 90 * 24 * 3600
    agent_client_unused_ttl_s: int = 24 * 3600
    # EA-2a, the authorization server (spec §5.5). The issuer, the canonical
    # resource and the consent page are fixed addresses. They are Settings
    # so a test can assert them. `acb_auth.agent_oauth` is their one reader.
    # The edge serves the metadata, `token` and `revoke` under the issuer.
    # EA-4 builds the consent page at `agent_authorize_url`.
    agent_issuer: str = "https://mcp.metorite.com"
    agent_resource: str = "https://mcp.metorite.com/mcp"
    agent_authorize_url: str = "https://app.metorite.com/connect/authorize"
    # A Client ID Metadata Document: the gateway fetches it through
    # `gateway.outbound_guard`, refuses a body over `agent_cimd_max_bytes`
    # and a fetch slower than `agent_cimd_timeout_s`, and caches it in
    # `agent_client` for `agent_cimd_cache_ttl_s`. The edge refuses a token
    # or revoke body over `agent_oauth_max_body_bytes` with a 413.
    agent_cimd_max_bytes: int = 5 * 1024
    agent_cimd_timeout_s: float = 5.0
    agent_cimd_cache_ttl_s: int = 3600
    agent_oauth_max_body_bytes: int = 8 * 1024
    # A spent code that comes again revokes its connection, but only within
    # this many seconds after the code expired. A code that leaked long ago
    # then cannot end a live connection. Reader: `acb_auth.agent_tokens`.
    agent_code_replay_window_s: int = 600
    # EA-3a, the signed request (spec §10.1). The edge signs each gateway
    # request with an HMAC, and branch 0 of `acb_auth.deps.get_current_user`
    # checks it. `acb_auth.agent_signing` is the one reader of the two keys.
    # A key under 32 bytes, or equal to GATEWAY_INTERNAL_TOKEN or to
    # LITELLM_MASTER_KEY, counts as unset. With no usable key, branch 0
    # refuses every request. The gateway accepts the current key and the
    # previous key, so a rotation needs no outage. The edge signs with the
    # current key only. It calls the gateway at `agent_edge_gateway_url`.
    # 🔴 Setting a key on a box is gate `env-write` (EA-10, HANDOFF H-303).
    agent_edge_signing_key: str = ""
    agent_edge_signing_key_previous: str = ""
    agent_edge_gateway_url: str = "http://127.0.0.1:8080"

    # WS-LNK LNK-5 (integrations_console.md §3.8.13): the download of the
    # program on the customer's machine. `link_download_on` is ONE plain on/off
    # flag, default OFF. While it is off, the three public routes of the agent
    # edge (`/connectors/download/*`) answer 404, and the console shows no
    # Download button. `connector_dist_dir` is the one folder that holds the
    # update file, its signature and the installer. It is empty by default, and
    # then each route answers 404. No request sets either one.
    # `acb_auth.connector_download` is the one reader of both. The edge reads
    # its own env file, so a box needs the same value in the gateway env and
    # the edge env. 🔴 A flip on a box is gate `enforcement-flip`, and the place
    # that serves the files is the owner's choice (LNK-Q4).
    # Fence: tests/unit/test_connector_download.py.
    # CONN-11f (task 6377): `link_download_macos_on` opens the macOS package
    # route too. It counts only while `link_download_on` is on. Default OFF.
    link_download_on: bool = False
    link_download_macos_on: bool = False
    connector_dist_dir: str = ""

    # APP-4b (metorite_forge.md §22.5, U7 to U11): the update files of the
    # Foreman. `foreman_update_on` is ONE plain on/off flag, default OFF. While
    # it is off, the four public routes of the agent edge (`/foreman/update*`)
    # answer 404, and the answer of a sync holds no `latest`.
    # `foreman_dist_dir` is the one folder of the files, empty by default. Only
    # the edge reads them, through `acb_auth.foreman_update`. 🔴 A flip on a box
    # is gate `enforcement-flip`. Fence: tests/unit/test_foreman_update_door.py.
    foreman_update_on: bool = False
    foreman_dist_dir: str = ""

    # STU-B2c-1, the direct proof of a Studio write (`ai_studio.md` §20.4).
    # The workbench BFF signs the direct-proof header under this key, and the action
    # door checks it. `acb_auth.direct_proof` is the one reader. The key is in
    # the gateway `.env` and in the workbench `.env.local` (`scripts/vps_apply.sh`
    # copies it). A key under 32 bytes, or equal to GATEWAY_INTERNAL_TOKEN or to
    # LITELLM_MASTER_KEY, counts as unset. With no usable key, no write is
    # direct. No skill and no orchestrator code reads it.
    # 🔴 Setting the key on a box is gate `env-write`.
    studio_direct_key: str = ""

    # ── My Day's read cache (WS-58 MD-5a, 2026-10-14) ───────────────────────
    #
    # `my_day_cache` gates the read cache of `GET /shell/feed`, the change
    # sink of the `pm.*` events and the member version bumps
    # (`project-docs/specs/my_day_feed.md` §8.4 item 7). Default OFF: with it
    # off, every feed read runs the providers, as before MD-5a, and the sink
    # and the bumps send nothing to Redis. The one reader is
    # `gateway.routes.shell.cache.enabled`. 🔴 A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_my_day_cache.py.
    my_day_cache: bool = False

    # ── My Day's new sources (WS-58 MD-3b, 2026-10-14) ──────────────────────
    #
    # `my_day_providers` lists the source ids of the gated feed-only
    # providers that may run, with a comma between ids
    # (`project-docs/specs/my_day_feed.md` §5.8 item 1). Default EMPTY: no
    # gated provider runs, and the feed answer is the same as before MD-3b.
    # The Calendar provider is not gated. The one reader is
    # `gateway.routes.shell.needs.listed_sources`, and the features hash of
    # the read cache covers the value. 🔴 A change on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_shell_feed.py.
    my_day_providers: str = ""

    # ── Checks across fields ──────────────────────────────────────────────

    @model_validator(mode="after")
    def _signup_seats_fit(self) -> Settings:
        """The default seats of a signup never pass the live max (task 6341).

        A box with ``SIGNUP_DEFAULT_CORE_SEATS=25`` and no
        ``SIGNUP_MAX_TEAM_SIZE`` grants more seats than a founder may ask for.
        So the service refuses to start, and no customer meets the error.
        """
        if self.signup_default_core_seats > self.signup_max_team_size:
            raise ValueError(
                "SIGNUP_DEFAULT_CORE_SEATS "
                f"({self.signup_default_core_seats}) is above SIGNUP_MAX_TEAM_SIZE "
                f"({self.signup_max_team_size})"
            )
        return self

    # ── Token accessors ────────────────────────────────────────────────────

    @property
    def llm_api_key(self) -> str:
        """The key a ``/v1`` client should present. **Never the identity token.**

        Use this for anything whose only job is routing LLM completions
        through the gateway — BYOK clients, the Copilot SDK provider config,
        the mutation container's env. Those all run (or execute) model-authored
        code, so handing them ``gateway_internal_token`` would let an agent
        authenticate as the platform.

        Callers that hit gateway *business* APIs (``/tasks``, ``/email``,
        ``/whatsapp``, workspace upload) still need
        ``gateway_internal_token`` — until they act on behalf of a member
        instead. See project-docs/specs/org_access_control.md §8b.
        """
        return (self.litellm_master_key or "").strip() or "sk-local"


#: The one instance that the next build of ``get_settings`` returns, set by
#: :func:`install_settings` and taken by that build.
_NEXT: list[Settings] = []


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached accessor; call from anywhere."""
    return _NEXT.pop() if _NEXT else Settings()  # type: ignore[call-arg]


def install_settings(new: Settings) -> None:
    """Make *new* the cached settings (``gateway/flag_reload.py``).

    The flag reload builds *new* from the running settings and the reloaded
    flags only. A plain ``cache_clear()`` would build from the environment
    and the env file again, so a key added to the file after the start would
    go live with no restart."""
    _NEXT[:] = [new]
    get_settings.cache_clear()
    get_settings()


# ── The internal service token (WS-24c slice 2) ──────────────────────────────


def internal_service_token() -> str:
    """The ONE caller-side reader of the service-identity token.

    A caller that sends a request to a gateway business route (``/tasks``,
    ``/crm``, ``/email``) reads its bearer here. It reads
    ``GATEWAY_INTERNAL_TOKEN``, then the ``gateway_internal_token`` field. That
    is the order of ``acb_auth.deps._get_internal_token``, so a caller sends
    the value that the gateway checks. There is NO fallback to the LLM key
    (WS-24b). ``""`` means unprovisioned. A settings load that fails also
    gives ``""``.

    Never give this value to a ``/v1`` client. Use ``Settings.llm_api_key``.
    Fences: ``tests/unit/test_service_identity_and_webhook_auth.py``
    (``test_no_copy_of_the_internal_token_reader``).
    """
    tok = os.getenv("GATEWAY_INTERNAL_TOKEN", "").strip()
    if tok:
        return tok
    try:
        return (getattr(get_settings(), "gateway_internal_token", "") or "").strip()
    except Exception:  # a broken settings load is an unset token
        return ""


#: H-444 gap 5 (D-PM-9, ``project_management_app.md`` §6.4). The agent of a
#: dispatched run, or ``""``. ONE binder: ``agent_dispatch._run_and_record``
#: binds it with :func:`run_agent_scope` around its ``run_agent`` call. While
#: it is bound, :func:`internal_auth_headers` adds :data:`RUN_AGENT_HEADER`,
#: so each gateway call of the run names the agent. Gap 4 reuses this name.
RUN_AGENT: ContextVar[str] = ContextVar("acb_run_agent", default="")

#: The header of :data:`RUN_AGENT`. ⚠️ It must NOT start with ``X-Agent-``:
#: ``acb_auth.deps`` routes each such header to branch 0, the signed request
#: of an outside agent. Only branch 1a reads this header, and only when the
#: internal bearer checks (``UserContext.run_agent``).
RUN_AGENT_HEADER = "X-Run-Agent"

#: A valid agent name of the signal: lower case, with no ``:`` and no space,
#: and 64 characters at most. That is the registry rule
#: (``acb_skills.agent_registry_tools.AGENT_NAME_PATTERN``), so each name that
#: the registry takes works. The dispatch sink lowers the name of each
#: ``agent:`` assignee. ``acb_auth.actor_via.DISPATCH_VIA_PATTERN``
#: holds ``dispatch:<name>`` for this length. A name outside it is no signal,
#: and :func:`run_agent_scope` logs a WARNING for it.
RUN_AGENT_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def run_agent_name(value: object) -> str:
    """*value* when it is a valid agent name (:data:`RUN_AGENT_PATTERN`), else ``""``.

    The sender and the gateway both check with this one rule. It does not
    change case or strip a space: a value that is not exact is no signal.
    """
    if not isinstance(value, str):
        return ""
    return value if RUN_AGENT_PATTERN.fullmatch(value) else ""


#: H-444 gap 4 (``project_management_app.md`` §6.4). The task of a
#: dispatched run, or ``""``. The same binder as :data:`RUN_AGENT`:
#: :func:`run_agent_scope`, with its *task_id*. The gateway limits the reads
#: of the run to this task and to the project tree of this task.
RUN_TASK: ContextVar[str] = ContextVar("acb_run_task", default="")

#: The header of :data:`RUN_TASK`. :func:`internal_auth_headers` sends it
#: only beside :data:`RUN_AGENT_HEADER`, so only with the bearer. Only branch
#: 1a reads it (``UserContext.run_task``), and only with a valid agent name.
RUN_TASK_HEADER = "X-Run-Task"


def run_task_id(value: object) -> str:
    """*value* as a UUID in lower case when it is a valid UUID, else ``""``.

    The sender and the gateway both check with this one rule. A value with a
    space, braces or another form is no signal.
    """
    if not isinstance(value, str) or len(value) != 36:
        return ""
    try:
        parsed = str(uuid.UUID(value))
    except ValueError:
        return ""
    return parsed if parsed == value.lower() else ""


@contextmanager
def run_agent_scope(agent: str, task_id: str | None = None) -> Iterator[None]:
    """Bind :data:`RUN_AGENT` to *agent* for the block, then restore it.

    A name that is not valid binds ``""``, so the block sends no header. That
    is never silent: it logs ``run_agent.name_refused`` at WARNING, because
    the run's writes then show the member and not the agent.

    H-444 gap 4: *task_id* binds :data:`RUN_TASK` for the block too. ``None``
    keeps the task that is bound, so a child of a run reads what its parent
    reads. A value that is not a valid UUID binds ``""`` and logs
    ``run_agent.task_refused`` at WARNING. The gateway then shows the run
    nothing.
    """
    # Imported here: the package imports this module first.
    from acb_common import get_logger

    name = run_agent_name(agent)
    if not name:
        get_logger("acb_common.run_agent").warning(
            "run_agent.name_refused", agent=str(agent)[:80],
            rule=RUN_AGENT_PATTERN.pattern,
        )
    task = RUN_TASK.get() if task_id is None else run_task_id(task_id)
    if task_id is not None and not task:
        get_logger("acb_common.run_agent").warning(
            "run_agent.task_refused", task_id=str(task_id)[:80],
        )
    token = RUN_AGENT.set(name)
    task_token = RUN_TASK.set(task)
    try:
        yield
    finally:
        RUN_TASK.reset(task_token)
        RUN_AGENT.reset(token)


def internal_auth_headers() -> dict[str, str]:
    """The ``Authorization`` header of an internal call, or ``{}``.

    An empty token gives NO header. ``Bearer `` with no token is an illegal
    header value, and httpx raises ``LocalProtocolError`` before the request
    leaves. With no header the gateway answers a clean 401. A caller spreads
    this into its headers: ``{**internal_auth_headers(), ...}``.

    H-444 gap 5: inside :func:`run_agent_scope`, the headers also carry
    :data:`RUN_AGENT_HEADER`. The gateway reads it only with the bearer, so
    it goes only with the bearer. Gap 4 adds :data:`RUN_TASK_HEADER` beside
    it, when a task is bound.
    """
    tok = internal_service_token()
    if not tok:
        return {}
    headers = {"Authorization": f"Bearer {tok}"}
    agent = RUN_AGENT.get()
    if agent:
        headers[RUN_AGENT_HEADER] = agent
        task = RUN_TASK.get()
        if task:
            headers[RUN_TASK_HEADER] = task
    return headers


#: The modes of ``CRM_ANSWER_CHECK`` (WS-53 CRM-Q29).
CRM_ANSWER_CHECK_MODES: tuple[str, ...] = ("off", "shadow", "on")


def crm_answer_check_mode() -> str:
    """The ONE reader of ``CRM_ANSWER_CHECK``: ``off``, ``shadow`` or ``on``.

    Any other value, and a settings load that fails, read as ``off``. It
    lives here, not in ``acb_skills``, so that the orchestrator reads the
    mode before it imports the check (``crm_platform.md`` §18.11.2).
    """
    try:
        raw = str(getattr(get_settings(), "crm_answer_check", "off") or "off")
    except Exception:  # a broken settings load never turns the check on
        return "off"
    mode = raw.strip().lower()
    return mode if mode in CRM_ANSWER_CHECK_MODES else "off"


#: The modes of ``FIND_CLAIM_CHECK`` (WS-FIND FIND-7).
FIND_CLAIM_CHECK_MODES: tuple[str, ...] = ("off", "shadow", "on")


def find_claim_check_mode() -> str:
    """The ONE reader of ``FIND_CLAIM_CHECK``: ``off``, ``shadow`` or ``on``.

    Any other value, and a settings load that fails, read as ``off``. It
    lives here, beside :func:`crm_answer_check_mode`, so that the
    orchestrator reads the mode before it imports the check
    (``find_engine.md`` §5.5).
    """
    try:
        raw = str(getattr(get_settings(), "find_claim_check", "off") or "off")
    except Exception:  # a broken settings load never turns the check on
        return "off"
    mode = raw.strip().lower()
    return mode if mode in FIND_CLAIM_CHECK_MODES else "off"


#: The modes of ``TENANT_SESSION_ABORT_MODE`` (H-249).
TENANT_SESSION_ABORT_MODES: tuple[str, ...] = ("log", "raise")


def tenant_session_abort_mode() -> str:
    """The ONE reader of ``TENANT_SESSION_ABORT_MODE``: ``log`` or ``raise``.

    Any other value, and a settings load that fails, read as ``log``.
    ``acb_common.db.tenant_session`` reads it only when a transaction is
    aborted, so a clean block never pays for the read.
    """
    try:
        raw = str(getattr(get_settings(), "tenant_session_abort_mode", "log") or "log")
    except Exception:  # a broken settings load never turns the raise on
        return "log"
    mode = raw.strip().lower()
    return mode if mode in TENANT_SESSION_ABORT_MODES else "log"


#: The modes of ``SECRET_STARTUP_CHECK`` (task 574).
SECRET_STARTUP_CHECK_MODES: tuple[str, ...] = ("shadow", "enforce")


def secret_startup_check_mode(settings: Settings | None = None) -> str:
    """The ONE reader of ``SECRET_STARTUP_CHECK``: ``shadow`` or ``enforce``.

    Any other value, and a settings load that fails, read as ``shadow``, so a
    typo never takes a unit down. ``acb_auth.secret_check`` reads it at start.
    """
    try:
        source = settings if settings is not None else get_settings()
        raw = str(getattr(source, "secret_startup_check", "shadow") or "shadow")
    except Exception:  # a broken settings load never turns the refusal on
        return "shadow"
    mode = raw.strip().lower()
    return mode if mode in SECRET_STARTUP_CHECK_MODES else "shadow"


#: The modes of ``AGENT_ENV_GATE`` (task 691).
AGENT_ENV_GATE_MODES: tuple[str, ...] = ("shadow", "enforce")
_agent_env_gate_warned: set[str] = set()


def agent_env_gate_mode(settings: Settings | None = None) -> str:
    """The ONE reader of ``AGENT_ENV_GATE``: ``shadow`` or ``enforce``.

    Any other value, and a settings load that fails, read as ``shadow``, so a
    typo never turns a tool off. An unknown value logs one warning.
    """
    try:
        source = settings if settings is not None else get_settings()
        raw = str(getattr(source, "agent_env_gate", "shadow") or "shadow")
    except Exception:  # a broken settings load never turns the refusal on
        return "shadow"
    mode = raw.strip().lower()
    if mode in AGENT_ENV_GATE_MODES:
        return mode
    if raw not in _agent_env_gate_warned:
        _agent_env_gate_warned.add(raw)
        from acb_common import get_logger  # a late import: no cycle at import time

        get_logger(__name__).warning(
            "settings.agent_env_gate_unknown", value=raw[:40], used="shadow",
            hint="AGENT_ENV_GATE takes shadow or enforce.",
        )
    return "shadow"


#: The modes of ``TOOL_RESULT_SPILL`` (CTX-1).
TOOL_RESULT_SPILL_MODES: tuple[str, ...] = ("off", "shadow", "on")


def tool_result_spill_mode() -> str:
    """The ONE reader of ``TOOL_RESULT_SPILL``: ``off``, ``shadow`` or ``on``.

    Any other value, and a settings load that fails, read as ``off``.
    """
    try:
        raw = str(getattr(get_settings(), "tool_result_spill", "off") or "off")
    except Exception:  # a broken settings load never turns the spill on
        return "off"
    mode = raw.strip().lower()
    return mode if mode in TOOL_RESULT_SPILL_MODES else "off"


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(getattr(get_settings(), name, default))
    except Exception:
        return default
    return value if value > 0 else default


def tool_result_spill_chars() -> int:
    """``TOOL_RESULT_SPILL_CHARS``: the size above which a result spills."""
    return _positive_int("tool_result_spill_chars", 60000)


def tool_result_preview_chars() -> int:
    """``TOOL_RESULT_PREVIEW_CHARS``: the head of a result that stays in the prompt."""
    return _positive_int("tool_result_preview_chars", 16000)
