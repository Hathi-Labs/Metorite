"""FastAPI entry point. Run with: uv run uvicorn gateway.main:app --reload"""
from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from acb_auth import (UserContext, UserRole, get_current_user,
                      identity_has_no_org, identity_read_failed,
                      require_authenticated,
                      require_role)
from acb_auth.secret_check import check_startup_secrets
from acb_common import configure_logging, get_logger, get_settings
from acb_common import db_busy
from acb_common.brand import branded
from acb_common.db import TenantUnbound, clear_tenant, release_tenant
from fastapi import BackgroundTasks, Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from gateway.build_info import applied_marker, build_sha
from gateway.membership import NO_MEMBERSHIP, caused_by_no_tenant
from pydantic import BaseModel, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

_log = get_logger("gateway")

# ── Pre-import heavy modules before event loop starts ──────────────────────
# SQLAlchemy / psycopg deadlocks when imported for the first time inside a
# running asyncio event loop.  Importing here (module level, before uvicorn
# starts the loop) avoids the deadlock entirely.
try:
    from orchestrator.agents import build_orchestrator_agent as _build_orchestrator_agent
    _HAS_MAF = True
except ImportError:
    _HAS_MAF = False
    _build_orchestrator_agent = None


# ── Launch-defang kill-switches (WS-29) ────────────────────────────────────
# Several always-on background loops are OUT of launch scope (Tasks, Calendar,
# Projects, User-management + agent chat) and not yet tenant-bound, so they
# would write UNBOUND and error under FORCE ROW LEVEL SECURITY after the RLS
# cutover. Rather than bind them now (deferred: H4 slices 6b/6c), each loop's
# STARTUP is gated behind a default-ON env flag so the cutover runbook can set
# it false and the loop simply never starts. Default ON = byte-identical to
# today (dark). The gate lives INSIDE each start function — never as an `if`
# here — so the flag has exactly one reader (two places that both have to agree
# about what the flag means is how a loop ends up running with the flag off).
# `EMAIL_SYNC_ENABLED` gates `email_ingestion.scheduler.start_background_sync`;
# `WORKFLOW_SCHEDULER_ENABLED` gates BOTH `start_workflow_scheduler` and its
# sibling `reconcile_orphaned_runs` (one scheduling subsystem). The lifespan
# below calls all three UNCONDITIONALLY, keeping each call's own error
# isolation. R7: tests/unit/test_launch_defang_kill_switches.py.


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Force UTF-8 for all child processes spawned by the gateway (scripts, git, etc.).
    # On Windows the default is cp1252 which breaks any script that prints emoji or
    # non-ASCII characters (e.g. zoho_crm.py's pipeline summary headers).
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

    # A stopping gateway must not ride through its OWN restart: its agents
    # call this process's port, and each wait holds the old process up
    # (acb_llm.ride_through, review of the 2026-10-08 fix). uvicorn holds its
    # signal handlers by now, so the hook chains them.
    try:
        from acb_llm.ride_through import install_stop_hook
        install_stop_hook()
    except Exception:  # noqa: BLE001 - a missing hook is a slower restart only
        pass

    # The release of each failure row of this process (TOF-2e,
    # tool_failure_log.md §6 "The release"): the SHA that build_sha() cached
    # at start. With no SHA, a row holds NULL.
    try:
        from acb_common import failure_log as _failure_log
        _failure_log.set_release(build_sha())
    except Exception:  # a row with no release only
        pass

    # Expose the gateway's venv to every child process (the Copilot CLI, agent
    # shells).  Point VIRTUAL_ENV at this venv and put its bin first on PATH, so
    # a child finds the venv's python and tools.  Agent dependency installs do
    # NOT land here: `install_dependency` and the loader install into agent-site
    # (WS-49 BH-7, acb_skills/agent_site.py).
    try:
        import sys as _sys
        from pathlib import Path as _Path
        # sys.prefix IS the venv root in a venv — do NOT derive it from
        # sys.executable, whose bin/python is often a symlink to the system
        # python (resolving it lands on /usr and misses the venv).
        _venv = _Path(_sys.prefix)
        if (_venv / "pyvenv.cfg").is_file():
            os.environ.setdefault("VIRTUAL_ENV", str(_venv))
            _bin = str(_venv / "bin")
            if _bin not in os.environ.get("PATH", "").split(os.pathsep):
                os.environ["PATH"] = _bin + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass

    settings = get_settings()
    configure_logging(settings.log_level)
    _log.info("gateway.startup", env=settings.acb_env)

    # Task 574 (WS-2d, BO-8): the secrets that the gateway needs. Shadow (the
    # default) logs each empty or public one by name and goes on. Enforce
    # refuses the start. ⚠️ Keep it OUTSIDE every `try`, and before the first
    # await: a swallow-all `except` would turn enforce into a log line.
    # Fence: tests/unit/test_secret_startup_check.py.
    check_startup_secrets("gateway", settings)

    # Task 6072: one read of two tiny files, in a thread. It only logs the error
    # ``attachment.reader_unavailable`` when no attachment can be read here.
    try:
        import threading

        from acb_skills.attachment_child import check as _check_reader
        threading.Thread(target=_check_reader, name="attachment-check", daemon=True).start()
    except Exception:  # a missing log line only
        pass

    # STU-MAPS MAPS-1a D6 (task 6249): one log line with the path, the size
    # and the sha256 of the street map file, in a daemon thread, so the start
    # never waits for the read. It is the deploy evidence of 11c. It runs with
    # no condition. The routes of `/maps` read their flags themselves.
    try:
        from gateway.maps import street_map as _street_map
        _street_map.start()
    except Exception:  # a missing log line only
        pass

    # A flag flip is a SIGHUP, not a restart (gateway/flag_reload.py). After
    # the logging set-up, so its lines are formatted. `/version` reports it.
    try:
        from gateway import flag_reload
        if flag_reload.install():
            _log.info("flags.reload_installed")
    except Exception as exc:  # noqa: BLE001 - without it, a flip restarts, as before
        _log.warning("flags.reload_not_installed", error=type(exc).__name__)

    # Ownership bootstrap: if NO member holds `owner`, provision the first
    # EXECUTIVE_EMAILS address (creating its app_user row). Startup is the
    # first place the database AND the environment are both readable —
    # migration 128's SQL bootstrap can only promote rows that already exist,
    # which is how the 2026-07-30 lockout happened (empty app_user → zero
    # members → an invite-only model with no inviter). No-op whenever any
    # owner exists; never blocks startup.
    try:
        from acb_auth import ensure_owner_bootstrap  # noqa: PLC0415

        await ensure_owner_bootstrap()
    except Exception as exc:  # noqa: BLE001
        _log.warning("gateway.owner_bootstrap_skipped", error=str(exc)[:200])

    if _HAS_MAF:
        _log.info("gateway.ag_ui_registered", path="/copilot/chat")

    # Tier 1.5 runtime self-check (M2.6). Surfaces a broken github-copilot
    # sandbox at startup instead of failing silently on the first agent run.
    try:
        checks = _runtime_checks()
        ok = all(c["ok"] for c in checks.values())
        _log.info("gateway.runtime_check", ok=ok, **{k: v["ok"] for k, v in checks.items()})
        for name, c in checks.items():
            if not c["ok"]:
                _log.warning("gateway.runtime_degraded", check=name, detail=c["detail"])
    except Exception as exc:  # pragma: no cover
        _log.warning("gateway.runtime_check_failed", error=str(exc))

    import asyncio as _asyncio

    # Sweep any `cc-copilot-*` sandbox containers (BO-7 phase 2 —
    # copilot_sandbox.py) left running by a prior crashed gateway process.
    # Cheap no-op when copilot_sandbox_scope has never been enabled (docker ps
    # finds nothing) or Docker itself isn't available (best-effort, never raises).
    async def _sweep_copilot_sandboxes() -> None:
        try:
            from orchestrator.copilot_sandbox import sweep_orphaned_sandboxes
            await sweep_orphaned_sandboxes()
        except Exception as _e:
            _log.warning("gateway.copilot_sandbox_sweep_failed", error=str(_e))

    _asyncio.ensure_future(_sweep_copilot_sandboxes())

    # WS-43c: the sandbox broker's startup sweep (orchestrator/sandbox_broker.py,
    # maf_coding_engine.md §7.1 rule 13). It ALWAYS runs, whatever
    # MAF_CODING_SCOPE holds: a restart ends every run, so every container
    # labelled metorite.sandbox=1 goes, also one an earlier scope left. With no
    # Docker it logs one line and the gateway starts. The task runs in the
    # background, and the broker's acquire() waits for it.
    try:
        from orchestrator.sandbox_broker import start_sandbox_broker

        start_sandbox_broker()
    except Exception as exc:
        _log.warning("gateway.sandbox_broker_start_failed", error=str(exc)[:200])

    # Warm-clone every live agent that has a source (GitHub repo or local path)
    # but no clone on disk yet.  Clones are created lazily on first run, so a
    # reboot/deploy that wiped the cache leaves registered agents invisible in
    # the Files/Artifacts viewers until they happen to run again.  This restores
    # them on startup so their workspace is browsable without a manual pull.
    async def _warm_clone_agents() -> None:
        # H-363: scrub every clone FIRST. An older loader wrote the token into
        # each clone's remote URL, and a clone keeps it until it loads again.
        # This takes it out of every clone before any run starts, and it logs
        # an error for a config that still holds one. It never logs a value.
        try:
            from acb_skills.loader import scrub_clone_credentials

            await _asyncio.to_thread(scrub_clone_credentials, settings)
        except Exception as exc:
            _log.warning("gateway.clone_scrub_failed", error=str(exc)[:200])
        try:
            from acb_skills.loader import load_agent, warm_install_agent_deps

            from gateway.routes.agent import _AGENT_REGISTRY, _load_dynamic_agents
            from gateway.routes.workspace import _agent_workspace_dir

            entries = list(_AGENT_REGISTRY)
            try:
                entries = _load_dynamic_agents() + entries
            except Exception:
                pass

            seen: set[str] = set()
            for entry in entries:
                name = entry.get("name")
                if not name or name in seen:
                    continue
                seen.add(name)
                if entry.get("status", "live") != "live":
                    continue
                repo_name = entry.get("repo_name")
                local_path = entry.get("local_path")
                # Only agents we know how to fetch; skip if already on disk.
                if not repo_name and not local_path:
                    continue
                try:
                    _ws = _agent_workspace_dir(name)
                except Exception:
                    continue
                if _ws is not None:
                    # H-363: pin the clone's repo from the registry, so a
                    # push or a credentialed read after this restart goes to
                    # the agent's own repo.
                    try:
                        from gateway.routes.agent import _pin_registry_clone

                        _pin_registry_clone(name, _ws)
                    except Exception:
                        pass
                    # Already cloned — ensure its declared deps are installed
                    # into agent-site (WS-49 BH-7; idempotent, a no-op when
                    # unchanged), so its tools work before the next run.
                    # Task 3850: through the first-party gate. Only a
                    # local_path inside apps/agents installs. A refusal logs
                    # the agent and skips it, and never stops startup.
                    try:
                        await _asyncio.to_thread(
                            warm_install_agent_deps, name, _ws, settings,
                            local_path=local_path,
                        )
                    except Exception:
                        pass
                    continue

                def _clone(n: str, r: str | None, lp: str | None) -> None:
                    with load_agent(n, repo_name=r, local_path=lp):
                        pass

                try:
                    await _asyncio.to_thread(_clone, name, repo_name, local_path)
                    _log.info("gateway.warm_clone_done", agent=name)
                except Exception as exc:
                    _log.warning(
                        "gateway.warm_clone_failed", agent=name, error=str(exc)
                    )
        except Exception as exc:
            _log.warning("gateway.warm_clone_skipped", error=str(exc))

    _asyncio.ensure_future(_warm_clone_agents())

    # TOF-1e: build the chat tools of the packs once, on a thread, so the
    # first catalog read after a restart never builds them on the event loop.
    # Only with the flag set for some org. A later flip warms on first read.
    try:
        if str(getattr(settings, "studio_chat_tools_orgs", "") or "").strip():
            from gateway.studio import chat_tool_actions

            chat_tool_actions.start_warm()
    except Exception as exc:
        _log.warning("gateway.chat_tools_warm_skipped", error=str(exc)[:200])

    # STL-2b (task 4906): measure the cost of each tool pack once, on a thread,
    # so the first seamless turn reads kept rows and never builds an owner on
    # the event loop. The thread reads SEAMLESS_TOOLS_ORGS on each round, so
    # the start reads no flag and a SIGHUP flip is followed within a minute.
    try:
        import threading as _threading

        from acb_skills import tool_packs as _tool_packs

        _threading.Thread(target=_tool_packs.warm_pack_costs_when_on,
                          name="pack-costs-warm", daemon=True).start()
    except Exception as exc:
        _log.warning("gateway.pack_costs_warm_skipped", error=str(exc)[:200])

    # Load the built-in integration credentials.
    #
    # Lifespan startup: there is no request, no session and no bound tenant.
    # D58.2 (task 625): NO provider key goes into a process global here. Each
    # direct model call takes its own organization's key per call
    # (`acb_llm.client.call_credentials`). Task 4382 (H-43b) removed the
    # first-boot seed that copied the env provider keys into the store of the
    # sole organization: a platform key lives in the env only, so a rotated
    # key reaches every call, and no organization looks as if it brought a
    # key it did not. `configure_integrations` still writes `os.environ` for
    # integration credentials. That is task 3176 (IN-3), not this site.
    try:
        from acb_llm.key_store import get_key_store
        store = get_key_store()
        await store.configure_integrations()
        _log.info("gateway.keys_loaded_from_store")
    except Exception as exc:
        _log.warning("gateway.key_store_skipped", error=str(exc))

    # Background email sync scheduler. First wire the gateway's post-sync
    # callbacks (rules / categorize / classify / digest / follow-up) into the
    # scheduler's hook registry, so the scheduler runs them without importing up
    # into the gateway (C2 layering inversion). The hooks register
    # UNCONDITIONALLY — manual sync and the Graph webhook share the same pipeline
    # — while the always-on loop itself carries a default-ON launch-defang
    # kill-switch (EMAIL_SYNC_ENABLED) INSIDE start_background_sync (WS-29).
    try:
        from gateway.routes.email.scheduler_hooks import (
            register_email_post_sync_hooks,
        )
        register_email_post_sync_hooks()
        from email_ingestion.scheduler import start_background_sync
        await start_background_sync()
    except Exception as exc:
        _log.warning("gateway.email_sync_skipped", error=str(exc))

    # Wire the WhatsApp post-sync callbacks (intent classification + Reply Zero
    # chat status) into the ingestion registry. WhatsApp triage is webhook-driven,
    # so the webhook receiver fires these hooks after each batch; this just makes
    # them non-no-ops.
    try:
        from gateway.routes.whatsapp.scheduler_hooks import (
            register_whatsapp_post_sync_hooks,
        )
        register_whatsapp_post_sync_hooks()
        _log.info("gateway.whatsapp_hooks_started")
    except Exception as exc:
        _log.warning("gateway.whatsapp_hooks_skipped", error=str(exc))

    # Nightly auto roll-over of incomplete calendar time-blocks: each user's
    # overdue blocks are packed into their local today once the day rolls over
    # (routes/tasks/calendar.py). Fixes the "fell behind → stale plan" failure.
    try:
        from gateway.routes.tasks.calendar import start_auto_rollover
        await start_auto_rollover()
        _log.info("gateway.tasks_rollover_started")
    except Exception as exc:
        _log.warning("gateway.tasks_rollover_skipped", error=str(exc))

    # WS-41 I-7: delete import uploads nobody finished, after 14 days (§7.2).
    try:
        from gateway.routes.projects.import_sweep import start_sweep
        await start_sweep()
    except Exception as exc:
        _log.warning("gateway.import_sweep_skipped", error=str(exc))

    # WS-47 WAC-3: the WhatsApp bot's sweep. It reads the kill switch on each
    # pass, so a dark channel runs nothing (whatsapp_assistant_channel.md §5.4).
    try:
        from gateway.routes.whatsapp_channel.bot_run import (
            start_sweep as start_whatsapp_bot_sweep,
        )
        await start_whatsapp_bot_sweep()
    except Exception as exc:
        _log.warning("gateway.whatsapp_bot_sweep_skipped", error=str(exc))

    # WS-WB WB-1a: the retention sweep of `wa_event`, the ledger of the org
    # numbers (whatsapp_bots.md §6.4). It binds each org in turn and deletes
    # rows older than 14 days. An empty ledger costs one DELETE for each org
    # an hour.
    try:
        from gateway.routes.whatsapp.org_events import (
            start_sweep as start_wa_event_sweep,
        )
        await start_wa_event_sweep()
    except Exception as exc:
        _log.warning("gateway.wa_event_sweep_skipped", error=str(exc))

    # TC-2b (task 6043): the sweep of the team chats. Each hour it deletes the
    # messages that are older than the period of their group (team_chats.md
    # §7.2). It reads no flag, so a group keeps its promise when the org
    # leaves TEAM_CHATS_ORGS.
    try:
        from gateway.routes.team_chats.sweep import start_sweep as start_team_chats_sweep
        await start_team_chats_sweep()
    except Exception as exc:
        _log.warning("gateway.team_chats_sweep_skipped", error=str(exc))

    # FO-71b part 4: Mira answers a tag in a linked WhatsApp group. It reads
    # TEAM_CHATS_REPLY_ORGS on each look, so a flip needs no restart.
    try:
        from gateway.routes.team_chats.tag_run import start_tags
        await start_tags()
    except Exception as exc:
        _log.warning("gateway.team_chats_tags_skipped", error=str(exc))

    # WS-WB WB-5b: the consumer of the WhatsApp hand-over (whatsapp_bots.md
    # §14.3). Every 5 s it binds each org of WHATSAPP_BOTS_ORGS in turn. With
    # the flag empty, a pass reads nothing.
    try:
        from gateway.routes.whatsapp.org_handover import (
            start_consumer as start_wa_handover_consumer,
        )
        await start_wa_handover_consumer()
    except Exception as exc:
        _log.warning("gateway.wa_handover_consumer_skipped", error=str(exc))

    # WS-WB WB-1d-1: the media fetch of the org numbers (whatsapp_bots.md
    # §14.3). Every 30 s it binds each org of WHATSAPP_BOTS_ORGS in turn. With
    # the flag empty, a pass reads nothing and calls no driver.
    try:
        from gateway.routes.whatsapp.org_media import (
            start_fetch as start_wa_media_fetch,
        )
        await start_wa_media_fetch()
    except Exception as exc:
        _log.warning("gateway.wa_media_fetch_skipped", error=str(exc))

    # Workflow scheduling subsystem — the orphan-run reconcile sweep and the
    # cron schedule scanner. Both carry a default-ON launch-defang kill-switch
    # (WORKFLOW_SCHEDULER_ENABLED) INSIDE their own functions (WS-29); one flag
    # gates the whole subsystem. Each half keeps its own error isolation.
    #
    # Workflow runs are in-process asyncio tasks (BO-20 pending): rows still
    # 'running' from a previous process can never finish — mark them failed
    # BEFORE the scheduler can start new runs. Paused runs survive restarts
    # (resume rebuilds from the pause snapshot) and are left alone.
    try:
        from gateway.routes.workflows import reconcile_orphaned_runs
        await reconcile_orphaned_runs()
    except Exception as exc:
        _log.warning("gateway.workflow_reconcile_skipped", error=str(exc))
    # Start the workflow schedule scanner — cron triggers for published
    # workflows (routes/workflows/scheduler.py; spec workflows_app.md F8).
    try:
        from gateway.routes.workflows import start_workflow_scheduler
        await start_workflow_scheduler()
        _log.info("gateway.workflow_scheduler_started")
    except Exception as exc:
        _log.warning("gateway.workflow_scheduler_skipped", error=str(exc))

    # Start the inbound Customer Console bootstrap — the sweep that provisions,
    # on THIS box's tenant plane, every organization the Console says is placed
    # here. It repairs the operator-onboarding path: `POST /orgs/provision`'s
    # operator arm writes the Console plane only, so a customer an operator
    # created had no tenant organization, and its owner signed in only to be
    # told "No organization is linked to this email".
    #
    # Gated by CONSOLE_BOOTSTRAP_ENABLED, read INSIDE the start function and
    # never as an `if` here (the kill-switch rule at the top of this file). Same
    # error isolation as its two siblings above.
    try:
        from acb_auth.console_resolve import start_console_bootstrap

        start_console_bootstrap()
    except Exception as exc:
        _log.warning("gateway.console_bootstrap_skipped", error=str(exc))

    # Task 5883: the window of each chat tier comes from the Router's live
    # chain, not from the stale tier map of this box. One warm read with a
    # short timeout, on a worker thread so the loop never waits on the
    # network, then the daemon refresh thread (every 5 minutes, and every 30
    # seconds until the first good read). Both do nothing with routing off.
    # TWO try blocks on purpose: a warm that times out must not stop the
    # thread, or the box would keep the old limits until the next restart.
    # Fence: tests/unit/test_router_tier_limits.py.
    try:
        from acb_llm import model_limits as _model_limits

        await _asyncio.wait_for(
            _asyncio.to_thread(_model_limits.warm_router_tiers),
            timeout=_model_limits.ROUTER_WARM_TIMEOUT_SECONDS + 2.0,
        )
    except Exception as exc:
        _log.warning("gateway.router_tiers_warm_skipped", error=type(exc).__name__)
    try:
        from acb_llm.model_limits import start_router_tier_refresh

        start_router_tier_refresh()
    except Exception as exc:
        _log.warning("gateway.router_tiers_skipped", error=type(exc).__name__)

    # Start the ingestion event-bus consumer — drains ingestion:{zoho,
    # gmail} through the same event-sink registry the receivers emit to
    # (FOUNDATION_BUILDOUT_CHECKLIST.md §BO-20, BO-20a; §BO-20.0 Option A: the
    # loop lives in the ingestion package, the gateway starts it). Gated OFF by
    # default on INGESTION_CONSUMER — flipping it on is an OWNER-GATE because it
    # also cuts the receivers over to enqueue-only (Q1).
    try:
        from ingestion.consumer import start_ingestion_consumer
        started = await start_ingestion_consumer()
        _log.info("gateway.ingestion_consumer", started=started)
    except Exception as exc:
        _log.warning("gateway.ingestion_consumer_skipped", error=str(exc))

    # Start the CRM ⟷ Zoho two-way sync loop (routes/crm/sync_zoho.py; spec
    # crm_app.md §7.1, D-CRM-7). Gated OFF by default on CRM_ZOHO_SYNC: with
    # the flag off this registers NO loop at all. Flipping it on is an
    # OWNER-GATE because the loop then WRITES the live Zoho tenant unattended.
    # POST /crm/sync/zoho runs one cycle on demand either way.
    try:
        from gateway.routes.crm.sync_zoho import start_crm_zoho_sync
        crm_sync_started = await start_crm_zoho_sync()
        _log.info("gateway.crm_zoho_sync", started=crm_sync_started)
    except Exception as exc:
        _log.warning("gateway.crm_zoho_sync_skipped", error=str(exc))

    # Start the CRM mirror sync loop (gateway/crm_sync/scheduler.py; spec
    # crm_platform.md §5.4, WS-53 CRM-Z5). It READS Zoho into the mirror and
    # writes nothing back. Dark by default: with CRM_MIRROR or CRM_ENABLED off
    # it starts no task and logs once. Each run binds one tenant_session(org)
    # for each step.
    try:
        from gateway.crm_sync.scheduler import start_crm_mirror_sync
        crm_mirror_started = await start_crm_mirror_sync()
        _log.info("gateway.crm_mirror_sync", started=crm_mirror_started)
    except Exception as exc:
        _log.warning("gateway.crm_mirror_sync_skipped", error=str(exc))

    # Start the Salesforce mirror loop (gateway/crm_sync/salesforce_scheduler.py;
    # spec crm_connectors.md §7.5, WS-MIR MIR-1c). It READS Salesforce into the
    # mirror and writes nothing back. It is its own loop, apart from the Zoho
    # loop. It always starts, and each tick reads SALESFORCE_MIRROR_ORGS, so a
    # reload applies. With the flag empty a tick makes no DB or HTTP call.
    try:
        from gateway.crm_sync.salesforce_scheduler import start_salesforce_mirror_sync
        sf_mirror_started = await start_salesforce_mirror_sync()
        _log.info("gateway.salesforce_mirror_sync", started=sf_mirror_started)
    except Exception as exc:
        _log.warning("gateway.salesforce_mirror_sync_skipped", error=str(exc))

    # Start the Knowledge sync loop (gateway/kb_sync/scheduler.py; spec
    # knowledge_curation.md §7.2 and §22, WS-61 KC-3). It READS the Drive
    # change feed of each ready source into kb_source_nodes, metadata only.
    # Dark by default: with KNOWLEDGE_SYNC empty it starts no task and logs
    # once. The gate lives inside the start function.
    try:
        from gateway.kb_sync.scheduler import start_kb_sync
        kb_sync_started = await start_kb_sync()
        _log.info("gateway.kb_sync", started=kb_sync_started)
    except Exception as exc:
        _log.warning("gateway.kb_sync_skipped", error=str(exc))

    # Start the calendar sync loop (gateway/calendar_sync/scheduler.py; spec
    # calendar_events_reminders.md §8.1, WS-CAL CE-10). It READS Google (and
    # later Outlook) events into calendar_entries. Dark by default: with
    # CALENDAR_SYNC_READ empty it starts no task and logs once. The gate lives
    # inside the start function.
    try:
        from gateway.calendar_sync.scheduler import start_calendar_sync
        calendar_sync_started = await start_calendar_sync()
        _log.info("gateway.calendar_sync", started=calendar_sync_started)
    except Exception as exc:
        _log.warning("gateway.calendar_sync_skipped", error=str(exc))

    # Start the My Day loop (gateway/my_day_loop.py; spec my_day_feed.md §8.4,
    # WS-58 MD-5b). It trims the active set of each org and sweeps old card
    # state once a day. Dark by default: with MY_DAY_LOOP_ENABLED off it
    # starts no task and logs once. The gate lives inside the start function.
    try:
        from gateway.my_day_loop import start_my_day_loop
        my_day_started = await start_my_day_loop()
        _log.info("gateway.my_day_loop", started=my_day_started)
    except Exception as exc:
        _log.warning("gateway.my_day_loop_skipped", error=str(exc))

    # Start the GitHub reconcile poll (gateway/github_reconcile_loop.py; spec
    # github_integration.md §11, WS-54 GH-5). It repairs what a missed webhook
    # left stale, every 10 minutes. Dark by default: with GITHUB_APP_ENABLED
    # off it starts no task and logs once. The gate lives inside the start
    # function.
    try:
        from gateway.github_reconcile_loop import start_github_reconcile_loop
        github_reconcile_started = await start_github_reconcile_loop()
        _log.info("gateway.github_reconcile_loop", started=github_reconcile_started)
    except Exception as exc:
        _log.warning("gateway.github_reconcile_loop_skipped", error=str(exc))

    # Start the Reach loop (gateway/reach/loop.py; spec proactive_reach.md,
    # WS-59 RE-1a). It messages an allowlisted member first on WhatsApp. Dark
    # by default: with REACH_ENABLED off it starts no task and logs once.
    try:
        from gateway.reach.loop import start_reach_loop
        reach_started = await start_reach_loop()
        _log.info("gateway.reach_loop", started=reach_started)
    except Exception as exc:
        _log.warning("gateway.reach_loop_skipped", error=str(exc))

    # KG-9 (task 786): the memory layer refuses to start while two or more
    # organizations exist, because the Mem0 and Graphiti stores have no org
    # scope. The gateway still starts. Only Mem0 and Graphiti stay down, and
    # each call asks the guard again. With MEM0_ENABLED and GRAPHITI_ENABLED
    # off this reads two settings and opens no session.
    # Fence: tests/unit/test_memory_tenant_guard.py.
    try:
        from acb_memory.tenant_guard import MemoryTenancyRefused, check_memory_tenancy
        try:
            await check_memory_tenancy()
        except MemoryTenancyRefused as exc:
            _log.error("gateway.memory_refused", error=str(exc)[:300])
    except Exception as exc:
        _log.warning("gateway.memory_tenancy_check_skipped", error=str(exc)[:200])

    # Start the mailbox purge loop (routes/email/memory_purge.py; spec
    # email_app_master_plan.md §12.3.13.9, WS-17 EM-G11f2). It finishes each
    # Mem0 purge that a disconnect owes. No flag: with Mem0 off a tick ends
    # before any database read. Fence: test_email_mailbox_purge_durable.py.
    try:
        from gateway.routes.email.memory_purge import start_purge_loop
        await start_purge_loop()
    except Exception as exc:
        _log.warning("gateway.email_purge_loop_skipped", error=str(exc))

    # Start the send-later job (routes/email/automation/send_later.py; spec
    # email_app_master_plan.md §19, H-375). Every 60 s it sends the drafts
    # that are due. Dark by default: with EMAIL_SEND_LATER off it starts no
    # task. Fence: test_email_send_later.py.
    try:
        from gateway.routes.email.automation.send_later import start_send_later_loop
        _log.info("gateway.email_send_later_loop", started=await start_send_later_loop())
    except Exception as exc:
        _log.warning("gateway.email_send_later_loop_skipped", error=str(exc))

    # Start the thank-you mail job of the web forms (routes/crm/form_mail_job.py;
    # spec crm_conversational.md "S13c build notes" N1). It starts with no
    # condition. Each tick checks CRM_FORMS_MAIL_ORGS first, so with the flag
    # empty it reads nothing and sends nothing. Fence: test_crm_thank_you_send.py.
    try:
        from gateway.routes.crm.form_mail_job import start_form_mail_loop
        _log.info("gateway.crm_form_mail_loop", started=await start_form_mail_loop())
    except Exception as exc:
        _log.warning("gateway.crm_form_mail_loop_skipped", error=str(exc))

    # Start the job of the CRM imports (routes/crm/import_job.py; spec
    # crm_complete.md section 12, 6a). It starts with no condition. It deletes the old
    # rows of each org once a day, and it goes on with a lost import of an org
    # on CRM_IMPORT_ORGS only. Fence: test_crm_imports_r8.py.
    try:
        from gateway.routes.crm.import_job import start_import_loop
        _log.info("gateway.crm_import_loop", started=await start_import_loop())
    except Exception as exc:
        _log.warning("gateway.crm_import_loop_skipped", error=str(exc))

    # Start the reminder loop (gateway/reminders/loop.py; spec
    # calendar_events_reminders.md §5.4, WS-66 RM-2). Every 60 s it fires the
    # reminders that are due, checks back, and reschedules. Dark by default:
    # with CALENDAR_REMINDERS off it starts no task. Fence:
    # test_reminder_loop.py.
    try:
        from gateway.reminders.loop import start_reminder_loop
        _log.info("gateway.reminder_loop", started=await start_reminder_loop())
    except Exception as exc:
        _log.warning("gateway.reminder_loop_skipped", error=str(exc))

    # Start the card push loop (gateway/reach/card_push.py; spec
    # proactive_reach.md §19.1, NDG-5). Every 60 s it sends the interrupt cards of
    # My Day by web push. Dark by default: with REACH_CARD_PUSH_ORGS empty, a tick
    # runs no statement. Fence: test_reach_card_push_r8.py.
    try:
        from gateway.reach.card_push import start_card_push_loop
        _log.info("gateway.card_push_loop", started=await start_card_push_loop())
    except Exception as exc:
        _log.warning("gateway.card_push_loop_skipped", error=str(exc))

    # Start the shared job worker (gateway/jobs/worker.py; reference
    # docs/job_queue.md, WS-BRIEF BR-1a). Every 15 s it claims and runs the
    # due jobs of each org. Dark by default: with JOB_QUEUE off it starts no
    # task. Fence: test_job_queue.py.
    try:
        # The brief's kinds and hooks register at import (WS-BRIEF BR-2a-1,
        # gateway/brief/run.py), so the worker holds them from its first tick.
        # Its own try: an import error loses the brief, never the queue.
        import gateway.brief.monitor  # noqa: F401  (BR-2d)
        import gateway.brief.run  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.brief_jobs_skipped", error=str(exc))
    try:
        # The chat summary kind and its seed hook register at import (WS-63
        # PZ-33b, gateway/chat_summary_job.py). Dark: the seed needs
        # ASSISTANT_CHAT_SUMMARY_ORGS and the Router on. Its own try, as above.
        from gateway import chat_summary_job  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.chat_summary_jobs_skipped", error=str(exc))
    try:
        # What happened in a team chat (TC-5a, gateway/team_chat_insights_job.py):
        # the kind and its seed hook register at import. Dark: the seed needs
        # TEAM_CHATS_ORGS and the Router on. Its own try, as above.
        from gateway import team_chat_insights_job as _team_chat_insights  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.team_chat_insights_jobs_skipped", error=type(exc).__name__)
    try:
        # The retention of the waiting chat cards registers its prune hook at
        # import (task 3435, orchestrator/pending_ask.py). A route imports the
        # module late, so the import here puts the hook in place before the
        # first tick. Its own try, as above.
        from orchestrator import pending_ask as _pending_ask  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.pending_ask_prune_skipped", error=type(exc).__name__)
    try:
        # The retention of the act record registers its prune hook at import
        # (WS-PZ MM-1, gateway/member_action_prune.py). Its own try, as above.
        from gateway import member_action_prune as _member_action_prune  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.member_action_prune_skipped", error=type(exc).__name__)
    try:
        # The year of the change log of projects registers its prune hook at import
        # (WS-39 LOG-8, gateway/change_log_prune.py). Its own try, as above.
        from gateway import change_log_prune as _change_log_prune  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.change_log_prune_skipped", error=type(exc).__name__)
    try:
        # The retention of the work log of agent sessions registers its prune
        # hook at import (SRV-5a, gateway/agent_log_prune.py). Its own try.
        from gateway import agent_log_prune as _agent_log_prune  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.agent_log_prune_skipped", error=type(exc).__name__)
    try:
        # The daily totals of module use, and their retention, register at import
        # (USG-2, gateway/usage_totals.py). Dark: the seed needs
        # USAGE_PRESENCE_ORGS. Its own try, as above.
        from gateway import usage_totals as _usage_totals  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.usage_totals_skipped", error=type(exc).__name__)
    try:
        # The push of those totals to the Console, and the forget of a purged
        # person, register at import (USG-3, gateway/usage_push.py). Dark: the
        # push needs USAGE_PUSH_ORGS. Its own try, as above.
        from gateway import usage_push as _usage_push  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.usage_push_skipped", error=type(exc).__name__)
    try:
        # The stub of `align.check` registers at import (WS-ALN ALN-1,
        # gateway/align/check.py). Its own try, for the reason above.
        from gateway.align import check as _align_check  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.align_jobs_skipped", error=str(exc))
    try:
        # The kind `crm.form_retry` registers at import (CRM-FORMS UX-1b,
        # gateway/routes/crm/form_retry.py). Dark: the door queues a job only
        # while JOB_QUEUE is on. Its own try, for the reason above.
        from gateway.routes.crm import form_retry as _crm_form_retry  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.crm_form_retry_jobs_skipped", error=type(exc).__name__)
    try:
        # The kind `email.attachment_text` registers at import (WS-MIQ MIQ-2,
        # gateway/routes/email/transport/attachment_texts.py). Dark: the hook
        # queues a job only for an org on EMAIL_ATTACHMENT_TEXT_ORGS. Its own
        # try, for the reason above.
        from gateway.routes.email.transport import (
            attachment_texts as _attachment_texts,  # noqa: F401
        )
    except Exception as exc:
        _log.warning("gateway.attachment_text_jobs_skipped", error=type(exc).__name__)
    try:
        # The kind `email.thread_counterparts` and its seed hook register at
        # import (WS-MIQ MIQ-9a,
        # gateway/routes/email/automation/thread_counterparts.py). Dark: both
        # need EMAIL_THREAD_COUNTERPARTS_ORGS. Its own try, for the reason above.
        from gateway.routes.email.automation import (
            thread_counterparts as _thread_counterparts,  # noqa: F401
        )
    except Exception as exc:
        _log.warning("gateway.thread_counterpart_jobs_skipped", error=type(exc).__name__)
    try:
        # The task vector kind and its prune hook register at import (WS-SF
        # SF-1, gateway/routes/projects/task_vectors.py). Dark: the enqueue and
        # the reconcile need TASK_VECTORS_ORGS. Its own try, for the reason above.
        from gateway.routes.projects import task_vectors as _task_vectors  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.task_vector_jobs_skipped", error=type(exc).__name__)
    try:
        # The stored triage verdict kind registers at import (WS-SF SF-3b,
        # gateway/align/triage.py). Dark: the enqueue needs TRIAGE_VERDICT_ORGS.
        # Its own try, for the reason above.
        from gateway.align import triage as _align_triage  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.align_triage_jobs_skipped", error=type(exc).__name__)
    try:
        # The headless turn (WS-AUTO AUTO-8a, gateway/jobs/headless_turn.py)
        # registers `auto.turn` at import, only with JOB_QUEUE on. Dark: no
        # code enqueues it, and HEADLESS_TURN_ORGS ships empty.
        from gateway.jobs import headless_turn as _headless_turn  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.headless_turn_jobs_skipped", error=str(exc))
    try:
        # The graph sweep kind and its seed hook register at import (WS-KG
        # KG-4, gateway/kb_entities/graph.py). Dark: the seed needs
        # GRAPH_SWEEP_ORGS. Its own try, for the reason above.
        from gateway.kb_entities import graph as _kg_graph  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.graph_jobs_skipped", error=str(exc))
    try:
        # The Books customer pass of the graph (WS-KG KG-20,
        # gateway/kb_entities/graph_connections.py) registers its detached kind
        # and seed hook at import. Dark: the seed needs GRAPH_CONNECTION_ORGS,
        # GRAPH_SWEEP_ORGS and API_CONNECTIONS_ORGS. Its own try, as above.
        from gateway.kb_entities import graph_connections as _kg_connections  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.graph_connection_jobs_skipped", error=type(exc).__name__)
    try:
        # The profile of a connection (WS-SEM SEM-13e-3,
        # gateway/connections/profile_job.py) registers its detached kind and
        # its weekly seed hook at import. Dark: each start needs
        # CONNECTION_MODEL_ORGS. Its own try, as above.
        from gateway.connections import profile_job as _profile_job  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.profile_jobs_skipped", error=type(exc).__name__)
    try:
        # The failure sync kind, its seed hook and its prune hook register at
        # import (WS-TOF TOF-2e, gateway/failures/sync.py). Dark: each needs
        # TOOL_FAILURE_TASKS and the three ids. Its own try, for the reason above.
        from gateway.failures import sync as _failure_sync  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.failure_jobs_skipped", error=type(exc).__name__)
    try:
        # The AI vendor alert kind and its seed hook register at import (AO-2,
        # gateway/provider_alerts.py). Dark: the seed needs PROVIDER_ALERT_ORGS.
        # Its own try, for the reason above.
        from gateway import provider_alerts as _provider_alerts  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.provider_alert_jobs_skipped", error=type(exc).__name__)
    try:
        # The mail health kind and its seed hook register at import (DIG-2,
        # gateway/mail_health.py, D254). Dark: the seed needs MAIL_HEALTH_ORGS
        # or CRM_HEALTH_ORGS (DIG-6a).
        # Its own try, for the reason above.
        from gateway import mail_health as _mail_health  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.mail_health_jobs_skipped", error=type(exc).__name__)
    try:
        # The write-back kind of GitHub issues registers at import (WS-SF
        # SF-8a, gateway/github_writeback.py). Dark: no hook enqueues it yet
        # (SF-8b), and GITHUB_WRITEBACK_ORGS ships empty. Its own try, as above.
        from gateway import github_writeback as _github_writeback  # noqa: F401
    except Exception as exc:
        _log.warning("gateway.github_writeback_jobs_skipped", error=type(exc).__name__)
    try:
        from gateway.jobs.worker import start_job_worker
        _log.info("gateway.job_worker", started=await start_job_worker())
    except Exception as exc:
        _log.warning("gateway.job_worker_skipped", error=str(exc))

    # Start the Knowledge embed sweep (gateway/kb_index/sweep.py; spec
    # knowledge_base.md §6.4, WS-61 KB-3c). Every 120 s it embeds the chunks
    # that have no vector, for each org on KNOWLEDGE_EMBED. The kill switch
    # KNOWLEDGE_EMBED_SWEEP (default on) lives inside the start function.
    # With no org on KNOWLEDGE_EMBED a tick reads nothing.
    try:
        from gateway.kb_index.sweep import start_kb_embed_sweep
        kb_sweep_started = await start_kb_embed_sweep()
        _log.info("gateway.kb_embed_sweep", started=kb_sweep_started)
    except Exception as exc:
        _log.warning("gateway.kb_embed_sweep_skipped", error=str(exc))

    # Start the Knowledge proposal expiry (spec knowledge_base.md §8.4, WS-61
    # KB-5c). Every hour it expires a proposal that waited 14 days. The kill
    # switch KNOWLEDGE_PROPOSAL_EXPIRY (default on) lives inside the start
    # function.
    try:
        from gateway.routes.knowledge.proposal_expiry import start_kb_proposal_expiry
        kb_expiry_started = await start_kb_proposal_expiry()
        _log.info("gateway.kb_proposal_expiry", started=kb_expiry_started)
    except Exception as exc:
        _log.warning("gateway.kb_proposal_expiry_skipped", error=str(exc))

    # Start the sweep of stranded agent runs (gateway/agent_run_sweep.py;
    # spec external_agent_access.md §12.6, WS-55 SW-10a). Every 5 minutes it
    # nudges the member of a stranded run once, and later opens one recovery
    # record. Dark by default: with AGENT_RUN_SWEEP_ENABLED off it starts no
    # task and logs once. The gate lives inside the start function.
    try:
        from gateway.agent_run_sweep import start_agent_run_sweep
        agent_run_sweep_started = await start_agent_run_sweep()
        _log.info("gateway.agent_run_sweep", started=agent_run_sweep_started)
    except Exception as exc:
        _log.warning("gateway.agent_run_sweep_skipped", error=str(exc))

    # Start the sweep of expired datasets (gateway/datasets/sweep.py; spec
    # datasets.md §5.4, WS-DATA DATA-2a). Every 15 minutes it deletes the
    # expired and failed sets of each org. It reads no flag, so a set never
    # outlives its life. With no set, a tick costs one indexed read an org.
    try:
        from gateway.datasets.sweep import start_dataset_sweep
        _log.info("gateway.dataset_sweep", started=await start_dataset_sweep())
    except Exception as exc:
        _log.warning("gateway.dataset_sweep_skipped", error=type(exc).__name__)

    # Start the daily end of old Studio data backups (gateway/studio/
    # backups_loop.py; spec ai_studio.md section 6.9). It has no flag, so a
    # copy of member data never outlives its 30 days.
    try:
        from gateway.studio.backups_loop import start_studio_backups
        _log.info("gateway.studio_backups", started=await start_studio_backups())
    except Exception as exc:
        _log.warning("gateway.studio_backups_skipped", error=type(exc).__name__)

    # Start the sweep of the vectors of the Studio records (gateway/studio/
    # record_vectors.py; spec ai_studio_rows/BRAIN-10.md, BRAIN-10b). Each tick
    # reads STUDIO_SEARCH_MEANING_ORGS itself. An org off the list sends no text
    # and loses its vectors, so the loop starts with the list empty too.
    try:
        from gateway.studio.record_vectors import start_record_vectors
        _log.info("gateway.studio_vector_sweep", started=await start_record_vectors())
    except Exception as exc:
        _log.warning("gateway.studio_vector_sweep_skipped", error=type(exc).__name__)

    # Start the daily expiry of the package host (gateway/package_host/
    # expiry_loop.py; spec package_host.md section 6.2, WS-PKG PKG-10b). Each
    # day it archives each due install, and it deletes each install that
    # stayed 30 days in the archive. Dark by default: with
    # PACKAGE_EXPIRY_ENABLED off it starts no task and logs once. The gate
    # lives inside the start function. A flip on production is the owner's.
    try:
        from gateway.package_host.expiry_loop import start_package_expiry
        package_expiry_started = await start_package_expiry()
        _log.info("gateway.package_expiry", started=package_expiry_started)
    except Exception as exc:
        _log.warning("gateway.package_expiry_skipped", error=str(exc))

    # Start the daily sweep of the files of Studio records (gateway/studio/
    # files_sweep.py; spec ai_studio_rows/STU-FILE.md Q9). Each day it deletes
    # the uploads that no record holds, and their objects in the store. Dark
    # by default: with STUDIO_FILE_SWEEP_ENABLED off it starts no task and
    # logs once. The gate lives inside the start function.
    try:
        from gateway.studio.files_sweep import start_files_sweep
        files_sweep_started = await start_files_sweep()
        _log.info("gateway.studio_files_sweep", started=files_sweep_started)
    except Exception as exc:
        _log.warning("gateway.studio_files_sweep_skipped", error=str(exc))

    # Chat-run liveness (incident 2026-10-09). This process beats a heartbeat
    # key, so a run it holds reads as alive and a run of a dead process reads
    # as dead. The loop also sweeps: each run a dead process left is closed,
    # and its partial reply is saved with an "interrupted by an update" marker
    # (gateway.chat_recovery). The first sweep runs in the loop, so startup
    # never waits on it. Fence: tests/unit/test_chat_deploy_recovery.py.
    try:
        from orchestrator.run_liveness import start_instance_heartbeat

        from gateway.chat_recovery import persist_interrupted

        start_instance_heartbeat(on_interrupted=persist_interrupted)
    except Exception as exc:  # noqa: BLE001
        _log.warning("gateway.run_liveness_skipped", error=str(exc)[:200])

    # Anthropic prompt-cache warming (specs/llm_caching_memory.md Phase 6).
    # Fire the orchestrator's stable prefix at any Anthropic-backed tier with
    # max_tokens=0 so the first real user request is a cache HIT, not a cold
    # miss. Fire-and-forget + gated on PROMPT_CACHE_PREWARM=1 (off by default:
    # our default tier is DeepSeek, where this is a no-op cost).
    _asyncio.ensure_future(_prewarm_prompt_cache())

    yield

    # First on the way out: delete this process's heartbeat key, so the next
    # process sees the chat runs this one held as dead at once, and closes
    # them, rather than after the key's TTL.
    try:
        from orchestrator.run_liveness import stop_instance_heartbeat
        await stop_instance_heartbeat()
    except Exception:
        pass

    # Stop background email sync scheduler
    try:
        from email_ingestion.scheduler import stop_background_sync
        await stop_background_sync()
    except Exception:
        pass

    # Stop the calendar auto roll-over loop
    try:
        from gateway.routes.tasks.calendar import stop_auto_rollover
        await stop_auto_rollover()
    except Exception:
        pass

    try:
        from gateway.routes.projects.import_sweep import stop_sweep
        await stop_sweep()
    except Exception:
        pass

    try:
        from gateway.routes.whatsapp_channel.bot_run import (
            stop_sweep as stop_whatsapp_bot_sweep,
        )
        await stop_whatsapp_bot_sweep()
    except Exception:
        pass

    try:
        from gateway.routes.whatsapp.org_events import (
            stop_sweep as stop_wa_event_sweep,
        )
        await stop_wa_event_sweep()
    except Exception:
        pass

    try:
        from gateway.routes.team_chats.sweep import stop_sweep as stop_team_chats_sweep
        await stop_team_chats_sweep()
    except Exception:
        pass

    try:
        from gateway.routes.team_chats.tag_run import stop_tags
        await stop_tags()
    except Exception:
        pass

    # WS-WB WB-5b: stop the hand-over consumer BEFORE the drain of the org
    # send writes below, so a write of a reply that the stop cancelled is in
    # that drain. Bounded to `CONSUMER_STOP_S` (0.5 s), and the restart gap
    # counts it (test_gateway_drain.py). A row that the stop cut stays
    # `running`, and the stale rule ends it `reply_unsure`. It never sends again.
    try:
        from gateway.routes.whatsapp.org_handover import (
            stop_consumer as stop_wa_handover_consumer,
        )
        await stop_wa_handover_consumer()
    except Exception:
        pass

    # WS-WB WB-1d-1: stop the media fetch of the org numbers. Bounded to
    # `FETCH_STOP_S` (0.2 s), and the restart gap counts it
    # (test_gateway_drain.py). A row that the stop cut stays open, and the
    # next start fetches it again.
    try:
        from gateway.routes.whatsapp.org_media import (
            stop_fetch as stop_wa_media_fetch,
        )
        await stop_wa_media_fetch()
    except Exception:
        pass

    # Stop the CRM ⟷ Zoho sync loop. Unconditional, like every other
    # supervised loop here: a flag-gated loop that never started is still
    # stopped, so the shutdown path never has to know why it is absent.
    try:
        from gateway.routes.crm.sync_zoho import stop_crm_zoho_sync
        await stop_crm_zoho_sync()
    except Exception:
        pass

    # Stop the CRM mirror sync loop and wait for a run in progress.
    try:
        from gateway.crm_sync.scheduler import stop_crm_mirror_sync
        await stop_crm_mirror_sync()
    except Exception:
        pass

    # Stop the Salesforce mirror loop and wait for a run that it started.
    try:
        from gateway.crm_sync.salesforce_scheduler import stop_salesforce_mirror_sync
        await stop_salesforce_mirror_sync()
    except Exception:
        pass

    # Stop the Knowledge sync loop. Unconditional, like the CRM mirror stop.
    try:
        from gateway.kb_sync.scheduler import stop_kb_sync
        await stop_kb_sync()
    except Exception:
        pass

    # Stop the calendar sync loop. Unconditional, like the Knowledge stop.
    try:
        from gateway.calendar_sync.scheduler import stop_calendar_sync
        await stop_calendar_sync()
    except Exception:
        pass

    # Stop the My Day loop. Unconditional, like the CRM mirror stop above.
    try:
        from gateway.my_day_loop import stop_my_day_loop
        await stop_my_day_loop()
    except Exception:
        pass

    # Stop the GitHub reconcile poll. Unconditional, like the My Day stop.
    try:
        from gateway.github_reconcile_loop import stop_github_reconcile_loop
        await stop_github_reconcile_loop()
    except Exception:
        pass

    # Stop the Reach loop. Unconditional, like the My Day stop above.
    try:
        from gateway.reach.loop import stop_reach_loop
        await stop_reach_loop()
    except Exception:
        pass

    # Stop the mailbox purge loop and wait for a tick in progress.
    try:
        from gateway.routes.email.memory_purge import stop_purge_loop
        await stop_purge_loop()
    except Exception:
        pass

    # Stop the send-later job and wait for a tick in progress.
    try:
        from gateway.routes.email.automation.send_later import stop_send_later_loop
        await stop_send_later_loop()
    except Exception:
        pass

    # Stop the job of the CRM imports.
    try:
        from gateway.routes.crm.import_job import stop_import_loop
        await stop_import_loop()
    except Exception:
        pass

    # Stop the thank-you mail job and wait for a tick in progress.
    try:
        from gateway.routes.crm.form_mail_job import stop_form_mail_loop
        await stop_form_mail_loop()
    except Exception:
        pass

    # Stop the reminder loop and wait for a tick in progress.
    try:
        from gateway.reminders.loop import stop_reminder_loop
        await stop_reminder_loop()
    except Exception:
        pass

    # Stop the card push loop and wait for a send in progress.
    try:
        from gateway.reach.card_push import stop_card_push_loop
        await stop_card_push_loop()
    except Exception:
        pass

    # Stop the shared job worker and wait for a tick in progress.
    try:
        from gateway.jobs.worker import stop_job_worker
        await stop_job_worker()
    except Exception:
        pass

    # Stop the drain of the failure log, and write the records that wait
    # (TOF-2e, acb_common/failure_log.py). It never raises.
    try:
        from acb_common import failure_log as _failure_log
        await _failure_log.stop_drain()
    except Exception:  # a lost record is a lower count only
        pass

    # Stop the Knowledge embed sweep and wait for a tick in progress.
    try:
        from gateway.kb_index.sweep import stop_kb_embed_sweep
        await stop_kb_embed_sweep()
    except Exception:
        pass

    # Stop the Knowledge proposal expiry and wait for a tick in progress.
    try:
        from gateway.routes.knowledge.proposal_expiry import stop_kb_proposal_expiry
        await stop_kb_proposal_expiry()
    except Exception:
        pass

    # Stop the sweep of stranded agent runs and wait for a tick in progress.
    try:
        from gateway.agent_run_sweep import stop_agent_run_sweep
        await stop_agent_run_sweep()
    except Exception:
        pass

    # Stop the sweep of expired datasets and wait for a tick in progress.
    try:
        from gateway.datasets.sweep import stop_dataset_sweep
        await stop_dataset_sweep()
    except Exception:
        pass

    # Stop the daily end of old Studio data backups.
    try:
        from gateway.studio.backups_loop import stop_studio_backups
        await stop_studio_backups()
    except Exception:
        pass

    # Stop the sweep of the vectors of the Studio records.
    try:
        from gateway.studio.record_vectors import stop_record_vectors
        await stop_record_vectors()
    except Exception:
        pass

    # Stop the daily expiry of the package host and wait for a tick in progress.
    try:
        from gateway.package_host.expiry_loop import stop_package_expiry
        await stop_package_expiry()
    except Exception:
        pass

    # Stop the sweep of the files of Studio records and wait for a tick in
    # progress.
    try:
        from gateway.studio.files_sweep import stop_files_sweep
        await stop_files_sweep()
    except Exception:
        pass

    # Stop the sandbox broker's reaper (WS-43c). The next startup sweeps every
    # labelled container, so shutdown removes none.
    try:
        from orchestrator.sandbox_broker import stop_sandbox_broker
        await stop_sandbox_broker()
    except Exception:
        pass

    # Stop the inbound Customer Console bootstrap. Unconditional, like every
    # other supervised loop here: a flag-gated loop that never started is still
    # stopped, so the shutdown path never has to know why it is absent.
    try:
        from acb_auth.console_resolve import stop_console_bootstrap
        await stop_console_bootstrap()
    except Exception:
        pass

    # Stop the tier window refresh thread (task 5883). It is a daemon thread,
    # so this only ends its wait sooner.
    try:
        from acb_llm.model_limits import stop_router_tier_refresh
        stop_router_tier_refresh()
    except Exception:
        pass

    # Stop the workflow schedule scanner
    try:
        from gateway.routes.workflows import stop_workflow_scheduler
        await stop_workflow_scheduler()
    except Exception:
        pass

    # Stop the ingestion event-bus consumer. Called UNCONDITIONALLY:
    # it is a no-op when the flag kept the loop
    # from ever starting, and a flag read at shutdown could differ from the one
    # at startup and leak the task.
    try:
        from ingestion.consumer import stop_ingestion_consumer
        await stop_ingestion_consumer()
    except Exception:
        pass

    # Cancel the Projects agent runs that are still going. Each one writes an
    # "interrupted by a restart" row first, so no task keeps a "started" row
    # that nothing closes. Before the audit drain, so their audit rows flush.
    try:
        from gateway.routes.projects.agent_dispatch import stop_runs
        await stop_runs()
    except Exception:
        pass

    # WS-47 WAC-3: cancel the WhatsApp bot's live runs. Each row stays
    # `running`, and the next process's sweep runs it again.
    try:
        from gateway.routes.whatsapp_channel.bot_run import (
            stop_runs as stop_whatsapp_bot_runs,
        )
        await stop_whatsapp_bot_runs()
    except Exception:
        pass

    # WS-WB WB-1c: wait for each org send write that outlived a cancel of its
    # caller. Meta already has those messages. Bounded to 2 s with the grace
    # for each cancel, and a write that does not end logs `record_failed`
    # (whatsapp_bots.md §14.3 WB-1c). The restart gap counts the 2 s
    # (test_gateway_drain.py).
    try:
        from gateway.routes.whatsapp.org_send import drain_pending_writes
        await drain_pending_writes()
    except Exception:
        pass

    # Flush audit writes that are still on worker threads. `acb_audit.record`
    # is non-blocking on the event loop (BO-10), which means an event recorded
    # moments before shutdown is in flight rather than committed; exiting here
    # would cancel it. Last, and after every loop above, so writes those loops
    # made on their way out are included. Bounded internally — a wedged audit
    # DB cannot hold the shutdown open.
    try:
        from acb_audit import drain as drain_audit
        await drain_audit()
    except Exception:
        pass

    _log.info("gateway.shutdown")


async def _prewarm_prompt_cache() -> None:
    """Pre-warm the Anthropic KV cache for the orchestrator's stable prefix.

    Gated on ``PROMPT_CACHE_PREWARM=1``. For each configured tier that resolves
    to an Anthropic model, fire the stable prefix once with ``max_tokens`` tiny
    and ``cache_control`` on the system block so the first real user request is
    a cache read (0.10× cost) instead of a cold miss + write (1.25×). Purely a
    latency/first-hit optimisation — never blocks startup and swallows all
    errors. No-op for DeepSeek/OpenAI tiers (OpenAI warms automatically).
    """
    if os.environ.get("PROMPT_CACHE_PREWARM", "0") != "1":
        return
    try:
        from acb_llm.client import _TIER_MODEL, call_credentials, ensure_model_registered
        from acb_llm.prompt_cache import is_anthropic_model
        from litellm import acompletion
        from orchestrator.agents import build_orchestrator_agent

        agent = build_orchestrator_agent(with_history=False)
        opts = agent.default_options
        stable_prefix = (
            (opts.get("instructions") if isinstance(opts, dict) else None) or ""
        )
        if len(stable_prefix) < 400:  # nothing worth caching
            return

        # Build a system message with the cache_control breakpoint at the seam.
        # No sentinel needed — with no dynamic suffix the whole prefix is the
        # cached block; mark it explicitly here.
        system_msg = {
            "role": "system",
            "content": [
                {
                    "type": "text",
                    "text": stable_prefix,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        }
        warmed: set[str] = set()
        for tier_id, model in _TIER_MODEL.items():
            if model in warmed or not is_anthropic_model(model):
                continue
            warmed.add(model)
            ensure_model_registered(model)
            try:
                # D58.2: no tenant is bound at startup. With BYOK off
                # `call_credentials` answers the operator's platform key. With
                # BYOK on, the sole organization's stored key, and else the
                # platform key. Never a key that a process global holds.
                await acompletion(
                    model=model,
                    messages=[
                        system_msg,
                        {"role": "user", "content": "warm"},
                    ],
                    max_tokens=1,
                    temperature=0.0,
                    **(await call_credentials(model)),
                )
                _log.info(
                    "gateway.cache_prewarm_complete", tier=tier_id, model=model
                )
            except Exception as exc:
                _log.warning(
                    "gateway.cache_prewarm_failed",
                    model=model,
                    error=str(exc)[:150],
                )
    except Exception as exc:
        _log.debug("gateway.cache_prewarm_skipped", error=str(exc)[:150])


# ── Public routes (BO-2 residual #1) ────────────────────────────────────────
#
# Everything not listed here requires authentication — a valid internal bearer
# token, or a domain-verified X-User-Email that arrived with one. Default-deny
# is applied once at the app level so a route added tomorrow is covered without
# anyone remembering to add a guard. The failure mode of opt-in security is the
# route nobody opted in, and that is exactly what happened to
# /agent/workspace/{id}/history and /promote, which were reading and writing
# agent workspaces anonymously until this landed.
#
# Every entry below either authenticates itself by another means or is a
# liveness probe. Gating one would not restrict access — it would break
# ingestion, sign-in, or the health check. Matching is on the route TEMPLATE,
# so a path parameter cannot be crafted to spell a public path.
PUBLIC_ROUTES: frozenset[str] = frozenset({
    # Liveness. Deliberately says nothing beyond status + env name.
    "/health",

    # The OpenAI-compatible completion door. It is NOT anonymous: every route
    # here carries `require_llm_api_auth`, which accepts the LLM API key or
    # the service token and refuses anything else (and refuses an unconfigured
    # box outside dev). It is listed because the app-wide gate cannot see that
    # key. BO-2 residual #4 decided that agent code holds ONLY the LLM key,
    # never the identity token (`Settings.llm_api_key`), and the default-deny
    # gate of 57ec82d9 then refused that key before `/v1`'s own check could
    # accept it. Every in-process MAF agent (the main chat, CRM, email,
    # WhatsApp, Projects) got 401 from its model on any box with
    # GATEWAY_INTERNAL_TOKEN set. Found by the Projects chat's live trial,
    # 2026-09-23. Fence: tests/unit/test_v1_llm_key_gate.py.
    "/v1/chat/completions",
    "/chat/completions",

    # Build identity — the commit this box is running. Public for the same
    # reason /health is, and the reason is the use case rather than the payload:
    # the moment you need this answer is mid-deploy or mid-incident, often from
    # a laptop or a CI step holding no credential, and an endpoint you cannot
    # reach then does not do its job. CLAUDE.md §3.8 requires delivery to be
    # verified by "the deployed SHA"; a gated endpoint makes that verification
    # need a session, which is how it stops happening.
    #
    # What it discloses is a 40-character hash of a PRIVATE repository. It names
    # no path, dependency, version number or configuration, and there is no
    # public changelog to look it up against — so it does not support the
    # version-fingerprinting attack this kind of endpoint is usually gated to
    # prevent. Weighed and accepted 2026-08-25.
    "/version",

    # Provider webhook receivers — each verifies its own signature in
    # ingestion/sources/*/webhook.py.
    # NOTE: "/webhooks/clickup" was REMOVED 2026-08-24 (D52) with the receiver.
    # A PUBLIC_ROUTES entry with no router behind it is an unauthenticated 404
    # that reads like a live surface, which is exactly what this list must not
    # contain.
    "/webhooks/gmail",
    "/webhooks/zoho",
    # WS-54 GH-4 — the Metorite GitHub App. HMAC-SHA256 of the raw body
    # (X-Hub-Signature-256, hmac.compare_digest) after a 5 MiB stream cap,
    # and the org comes only from the SECURITY DEFINER installation lookup.
    # With GITHUB_APP_ENABLED off it answers 404. routes/github/webhook.py.
    "/webhooks/github",

    # WS-MCP SW-72 — the release record that the deploy workflow posts.
    # HMAC-SHA256 of the raw body (X-Metorite-Signature, through
    # github.webhook.signature_ok) after a 64 KiB stream cap. The org comes
    # only from the box setting RELEASE_RECORD_ORG, never from the body. With
    # no RELEASE_RECORD_SECRET or no org it answers 404. It only stores the
    # record. routes/releases.py.
    "/releases",
    # SW-72 — the signed read of the newest stored record, the base of the
    # next record. The same cap, 404, HMAC and org checks as /releases, and a
    # probe more than 5 minutes from now is 401. It reads in
    # tenant_session(box org) and never writes. routes/releases.py.
    "/releases/last",

    # D272 TC-WA-1 (task 4485) — the door of the WhatsApp link service
    # (team_chats.md §7.12.2). Each body is sealed and signed with the keys of
    # WA_GROUP_TRIAL_SECRET, and the door refuses a peer that is not loopback
    # or that a proxy forwarded. Caddy routes no `/internal/*` path. The org
    # comes from the signed header and the device row, never from the body.
    # With no secret it answers 404. routes/team_chats/wa_door.py.
    "/internal/team-chats/ingest",
    "/internal/team-chats/wa-event",
    "/internal/team-chats/voice",
    "/internal/team-chats/file",
    "/internal/team-chats/direct",

    # Agent dispatch — HMAC-SHA256 over the time and the raw body (X-CC-Signature), and it
    # fails closed when unconfigured. See routes/agent.verify_webhook_signature.
    "/agent/webhook/{source}",

    # OAuth callback of the integrations: a browser redirect from the provider
    # that carries no session. The authorize legs are user-initiated and stay
    # gated. ⚠️ The EMAIL callback is NOT here (EM-T1a). It runs behind the
    # session through the BFF route /api/email/oauth/{provider}/callback,
    # because its member must match the member in the signed state.
    "/integrations/oauth/callback/{service}",

    # Microsoft Graph change notification — validationToken echo, then the
    # signed `org` in the URL, then clientState inside that tenant.
    "/email/webhook/microsoft",

    # WS-17 SG-1 (D-EM-68) — a hosted signature image. Every reader of a mail
    # fetches it with no session. The 256-bit token in the URL IS the
    # credential: the route checks the org is a UUID, binds
    # tenant_session(org) and reads the one row whose token matches, under
    # RLS. Every miss is the same 404. It serves image bytes only, with
    # nosniff and `default-src 'none'`. routes/email/signature_images.py.
    "/email/signature-image/{org}/{token}.{ext}",

    # Meta webhook — verify-token on GET, signature on POST.
    "/whatsapp/webhook",

    # Meeting-bot worker callbacks — machine-authed by MEETING_BOT_TOKEN.
    "/notes/meetings/{meeting_id}/live/segment",
    "/notes/stt/bot-live-token",
    # Task 4126: the worker asks if it may stream. The route checks the bot
    # token first, then binds the tenant of the meeting through the SECURITY
    # DEFINER `notes_meeting_org`. The body is {wanted, reason} only.
    "/notes/meetings/{meeting_id}/live/wanted",

    # Workflow webhook trigger — the unguessable per-workflow hook token IS
    # the credential (+ optional HMAC); rate-limited and it only fires
    # published workflows with an enabled webhook trigger. See
    # routes/workflows/hooks.py.
    "/workflows/hooks/{hook_token}",

    # STU-O1 (task 1506, CRM-FORMS S1) — the one public door. The door token
    # IS the credential: gateway.public_door looks up its SHA-256 through the
    # SECURITY DEFINER `public_door_for_token` (migration 607), then binds
    # the org of the row with tenant_session. Every failure is the same flat
    # 404, and an org off PUBLIC_DOOR_ORGS gets it too. A 16 KiB body cap,
    # the Origin check and the shared limiter run before any handler. It
    # reads no cookie and sets none. routes/public_door.py.
    "/f/{token}",
    "/f/{token}/submit",
    # CRM-FORMS S6 (task 4939) — GET and HEAD /f/embed.js, the static embed
    # script of a web form (workbench/control_plane/public/embed/form.js). It
    # reads no database, no flag and no cookie, and it binds no tenant. It is
    # declared before /f/{token}. routes/public_door.py.
    "/f/embed.js",
})

def docs_enabled(env: str) -> bool:
    """Whether to serve Swagger/ReDoc/openapi.json.

    Swagger and ReDoc are the one surface the app-level auth dependency cannot
    reach: FastAPI mounts them as plain Starlette routes with no dependency
    chain. They publish the entire API surface, so outside dev the endpoints
    simply do not exist. Read the schema against a local instance instead.
    """
    return env == "dev"


_docs_enabled = docs_enabled(get_settings().acb_env)

from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES  # noqa: E402

app = FastAPI(
    title="AI Company Brain — Gateway",
    version="0.0.1",
    description="Pull queries, push notifications, approvals. See project-docs/system_architecture.md §3.",
    lifespan=lifespan,
    # H-444 gap 4: a dispatched run reaches only `RUN_ALLOWED_ROUTES`. The
    # gate is this one dependency, so each route of the app passes it.
    dependencies=[require_authenticated(
        public=PUBLIC_ROUTES, run_allowed=RUN_ALLOWED_ROUTES)],
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# ── TenantUnbound answers JSON, not a plain-text 500 ────────────────────────
#
# ⚠️ **1,120 of these in three days, and every one reached the browser as the
# five words `Internal Server Error`.** Starlette's default 500 body is plain
# text, so a client that does `res.json()` gets
# *"Unexpected token 'I', \"Internal S\"... is not valid JSON"* — a parser
# error standing in front of the real one. Owner report, 2026-09-17, on the
# Projects app; the same crash was also hitting `/apps/pins` and the chat
# message routes.
#
# ⚠️ **THE CAUSE RECORDED HERE ON 2026-09-17 WAS WRONG, and the correction is
# the reason this handler now answers two different ways.**
#
# It said: *"branch 1b answers a Bearer-matched call carrying no `X-User-Email`
# with a service context and never binds"*. Measured on the box 2026-09-18,
# that is not what happened once:
#
#   * The failing requests all carried `X-User-Email`. Branch **1a** ran, not
#     1b. `auth.identity_domain_mismatch` is logged three times immediately
#     before each 500, naming the address.
#   * They arrive at **:23 seconds past every minute**, 60 an hour for nine
#     hours overnight. That is one browser tab left open on a 60-second poll,
#     not "0.3% of requests spread across surfaces".
#   * The address was a real person whose organization did not exist yet.
#     `org_membership` for it was created 2026-09-17 17:55:57 UTC. The last
#     `TenantUnbound` in the log is 18:06, and there have been none since.
#
# **So the real defect is this:** a signed-in person who resolves to NO
# organization gets a 500 on every tenant-scoped route, with a body telling
# them it is our fault and to reload — which it is not, and which will not
# help. `resolve_identity` returns `(None, None)` for them, `_with_resolved_
# access` binds nothing, and every route raises here. It is the ordinary state
# of anyone between "signs in" and "an admin adds them", so the onboarding path
# walks straight through it.
#
# ⚠️ **Which is why the status now SPLITS, and why it is 403 and not 401.**
# A 401 would read as *"sign in again"*, and signing someone out changes
# nothing about a missing membership. 403 says: you are who you say you are,
# and there is nothing here for you yet. `access.ts` maps 401/403 to
# `unauthorized` for one local check and no code path signs anyone out on a
# status, so this cannot log a person out.
#
# A call with NO user header is the other case, and it keeps its 500: a job, a
# consumer or a service call that reached a tenant-scoped route is our defect,
# and 5xx is the honest class for it.
#
# ⚠️ **The 403 needs a POSITIVE fact (task 6025).** "No tenant is bound" does
# not say why. A bug of ours that forgets to bind the tenant of a real member
# looks the same here. So the 403 asks `identity_has_no_org`: this request read
# the identity of this person, and it names no organization. Without that fact
# the answer is a 503, and one error line names the route.
def _log_lost_tenant(request: Request) -> None:
    """A signed-in person's request reached a route with no tenant, and the
    directory did not say that they have none. It is our bug."""
    _log.error(
        "tenant.lost_for_a_member",
        extra={"tenant_path": request.url.path, "tenant_method": request.method},
    )


@app.exception_handler(TenantUnbound)
async def _tenant_unbound(request: Request, exc: TenantUnbound) -> JSONResponse:
    # Present/absent only, never the address itself.
    email = request.headers.get("x-user-email")
    identified = bool(email)
    # 🔴 Did the directory REFUSE the read, or did it answer "nobody"?
    # Until 2026-09-20 nothing here could tell, because `resolve_identity`
    # returned the same `(None, None)` for both — so a database that refused
    # came out of the 403 below as "This account is not a member of any
    # organization", to a signed-in owner looking at their own board.
    unreachable = identity_read_failed()
    _log.error(
        "tenant.unbound",
        extra={
            "tenant_path": request.url.path,
            "tenant_had_user_header": identified,
            "tenant_directory_unreachable": unreachable,
        },
    )
    if unreachable:
        # `/health` says "db busy" for a moment, so the shell's update notice
        # can explain this to the member (navigation_shell.md §7.3).
        db_busy.mark()
        # ⚠️ **503, and it is checked BEFORE `identified`.** This is our
        # fault, it is retryable, and saying so is the entire point: the
        # advice the 403 gives — ask an administrator — could not have fixed
        # the real cause, which was a connection-pool ceiling above what the
        # pooler in front allows. Measured in production the same day:
        # eleven refused reads in six hours, in bursts, because one page load
        # fires ten parallel requests.
        #
        # `Retry-After` is short — the pool frees in well under a second.
        #
        # ⚠️ The driver's own message is NOT echoed; it names the pooler host
        # and its limits, and this body reaches a browser.
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "2"},
            content={
                "detail": (
                    "We could not reach the directory that says which"
                    " organization you belong to. This is a fault on our side"
                    " and your account is fine. Try again in a moment."
                ),
                "code": "identity_unavailable",
            },
        )
    if identified and not identity_has_no_org(email):
        _log_lost_tenant(request)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "2"},
            content={
                "detail": (
                    "We lost track of your organization for this request."
                    " This is a fault on our side and your account is fine."
                    " Try again in a moment."
                ),
                "code": "tenant_unbound",
            },
        )
    if identified:
        return JSONResponse(
            status_code=403,
            content={
                "detail": (
                    "This account is not a member of any organization, so"
                    " there is no workspace to read. If an administrator"
                    " invited you, sign out and sign in again. If not, an"
                    " administrator has to add you to one."
                ),
                "code": NO_MEMBERSHIP,
            },
        )
    return JSONResponse(
        status_code=500,
        content={
            "detail": (
                "No organization is bound to this request, so the data it asks"
                " for cannot be scoped. This is a fault on our side, not a"
                " problem with your account. Reload the page — if it repeats,"
                " the request is reaching the server without its session."
            ),
            "code": "tenant_unbound",
        },
    )


# ── "No organization" stays the final 403 inside a caught error (task 6025) ─
# Many routes read inside `try` and answer `503 unavailable` for every fault.
# For a person in no organization that fault is `TenantUnbound`, so the 503
# said "this passes", and it never passes. This handler looks at what caused
# the 5xx and gives the one answer above, with the same positive fact. Every
# other answer is FastAPI's own, a member's 503 included.
# Fence: tests/unit/test_no_membership.py.
@app.exception_handler(StarletteHTTPException)
async def _http_refusal(request: Request, exc: StarletteHTTPException):
    email = request.headers.get("x-user-email")
    if exc.status_code >= 500 and email and caused_by_no_tenant(exc):
        if identity_read_failed() or identity_has_no_org(email):
            return await _tenant_unbound(request, TenantUnbound("no tenant bound"))
        _log_lost_tenant(request)
    return await http_exception_handler(request, exc)


# ── A refused database connection is a 503, not a 500 (2026-10-06) ─────────
# Measured on the box: about 590 EMAXCONNSESSION refusals from Supabase's
# pooler in two days, during deploys and at busy moments. Each one reached a
# member as "The server had an error (500). Nothing was saved." A connection
# that could not be had is not a defect in the route. It is the service being
# briefly unavailable, so the answer is 503 with a short Retry-After. The
# workbench then says "Metorite is busy or updating" (`lib/apiError.ts`), and
# the shell's notice shows "Metorite is busy" (navigation_shell.md §7.3).
#
# ⚠️ Every OTHER exception keeps exactly the old answer: a bare 500, and
# Starlette's ServerErrorMiddleware still logs the traceback, because it
# raises the exception again after this handler answers.
# ⚠️ The driver's message is NOT echoed. It names the pooler host and limits.
# Fence: tests/unit/test_db_busy.py.
# ⚠️ A write whose connection closed between two calls keeps the 500 (task 6737).
# The mail can be gone already, and "try again" would send it twice. The clients
# read a bare 500 as "check Sent first" (task 6029). A drop during a call still
# answers 503 on a write. The member's send routes answer "sent" by themselves once
# the provider has the message (`sent_anyway.py`, task 6754).
def _answers_busy(method: Any, exc: BaseException) -> bool:
    if method not in ("GET", "HEAD") and db_busy.is_connection_closed(exc):
        return False
    return db_busy.is_db_unavailable(exc)


@app.exception_handler(Exception)
async def _db_unavailable(request: Request, exc: Exception):
    if _answers_busy(request.method, exc):
        db_busy.mark()
        _log.warning(
            "db.unavailable",
            extra={"db_path": request.url.path, "db_error": type(exc).__name__},
        )
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "3"},
            content={
                "detail": (
                    branded("Metorite is busy for a moment, often during an update."
                    " Try again in a moment.")
                ),
                "code": "db_busy",
            },
        )
    return PlainTextResponse("Internal Server Error", status_code=500)


# ── A mail provider that did not answer a write is a 503, not a 500 ──────────
# HRD-20 (task 3224). Graph answered 502 to a reply and a draft, and the
# route answered 500 with a traceback. The provider raises one typed error, and
# this handler answers 503 with its words. The words never say "nothing was
# sent", because a 502 can hide a write that landed. The error holds no URL.
# Fence: tests/unit/test_outlook_gateway_faults.py.
from email_ingestion.providers.base import ProviderDidNotAnswer  # noqa: E402


@app.exception_handler(ProviderDidNotAnswer)
async def _provider_did_not_answer(request: Request, exc: ProviderDidNotAnswer):
    _log.warning(
        "email.provider_did_not_answer",
        extra={"mail_path": request.url.path, "mail_kind": exc.kind},
    )
    return JSONResponse(
        status_code=503, headers={"Retry-After": "60"},
        content={"detail": exc.detail, "code": "provider_did_not_answer"},
    )


# ── A sign-in check that got no answer is a 503, not a 500 ───────────────────
# Task 4211. `authenticate()` gives False only for a refusal. A timeout, a 5xx
# or a 429 of the check raises `ProviderSignInUnchecked`, so a route that
# calls it with no handler of its own answers 503 with the words of
# `provider_errors.sign_in_unchecked`, and not a 500.
# Fence: tests/unit/test_email_sign_in_check.py.
from email_ingestion.providers.base import ProviderSignInUnchecked  # noqa: E402


@app.exception_handler(ProviderSignInUnchecked)
async def _provider_sign_in_unchecked(request: Request, exc: ProviderSignInUnchecked):
    from gateway.routes.email.provider_errors import (
        SIGN_IN_RETRY_AFTER_SECS,
        SIGN_IN_UNCHECKED_DETAIL,
    )
    _log.warning(
        "email.sign_in_unchecked",
        extra={"mail_path": request.url.path, "mail_step": exc.step},
    )
    return JSONResponse(
        status_code=503, headers={"Retry-After": str(SIGN_IN_RETRY_AFTER_SECS)},
        content={"detail": SIGN_IN_UNCHECKED_DETAIL, "code": "sign_in_unchecked"},
    )


# ── Tenant scope (MT-1c / H2) ── every HTTP request runs inside its own tenant
# scope: opened empty here, filled in by `_with_resolved_access` when the auth
# dependency resolves the caller's organization, released after the response.
# Pure ASGI (no BaseHTTPMiddleware) so the downstream app runs in THIS task and
# the contextvar token round-trips — which is what makes "one request can never
# inherit another's binding" true on any server task model, not just uvicorn's
# task-per-request. Jobs and consumers get no scope from this; they bind
# explicitly or fail closed with TenantUnbound (H4).
#
# TOF-2d: the door sites of the failure log (tool_failure_log.md §4.2, D225).
# * D1: a route that raises writes one `unhandled_500`. The tenant of the
#   request is still bound here. `_db_unavailable` runs after the release.
#   An exception that `_answers_busy` names writes none (a 503 is an answer).
# * D2: a route that ANSWERS 500 writes `route_500`, and 502 or 504 writes
#   `route_upstream`. A request that a capture site already recorded writes
#   none (the request mark), so one failure has one writer.
# The record is a queue put that never raises. The door reads the status of
# the answer and the matched route template only: never the concrete path,
# the query or the body. The org comes from the tenant seam only (R5).
# Fence: tests/unit/test_failure_capture_sites.py.
import weakref  # noqa: E402
from contextlib import suppress  # noqa: E402

from acb_common import failure_log  # noqa: E402

#: D2: the status that a route answers on purpose, and its failure code.
_DOOR_CODES = {500: "route_500", 502: "route_upstream", 504: "route_upstream"}
_ROUTE_PATHS: weakref.WeakKeyDictionary[Any, frozenset[str]] = weakref.WeakKeyDictionary()


#: The deepest level of included routers that the walk reads.
_ROUTE_WALK_DEPTH = 32


def _node_paths(node: Any) -> list[str]:
    """The template of one route node. A plain route has `.path`. A route of
    an included router is an effective context of FastAPI, whose `.path`
    holds the whole template with each prefix. Its other routes keep the
    template on `.starlette_route`. Never raises."""
    out = []
    for holder in (node, getattr(node, "starlette_route", None)):
        try:
            path = getattr(holder, "path", None)
        except Exception:  # a node that cannot say its path names none
            continue
        if isinstance(path, str) and path.startswith("/"):
            out.append(path)
    return out


def _walk_routes(nodes: Any, out: set[str], depth: int = 0) -> None:
    """Add the template of each route under *nodes* to *out*.

    FastAPI keeps an included router as ONE node with no `.path`
    (`fastapi.routing._IncludedRouter`). Its `effective_candidates()` gives
    the routes and the nested routers, and `effective_low_priority_routes()`
    gives the rest. A node of an unknown kind is left out, and the walk goes
    on. Never raises."""
    if depth > _ROUTE_WALK_DEPTH:
        return
    try:
        items = list(nodes or ())
    except Exception:  # nodes that cannot be read add nothing
        return
    for node in items:
        out.update(_node_paths(node))
        for reader in ("effective_candidates", "effective_low_priority_routes"):
            try:
                read = getattr(node, reader, None)
                children = read() if callable(read) else None
            except Exception:  # an unknown node: keep going
                continue
            if children:
                _walk_routes(children, out, depth + 1)


def _route_paths(app_obj: Any) -> frozenset[str]:
    """The template of each route of the app, read once and kept for each
    app (§3.2 rule 1). It walks each included router. Only a template in
    this set names a route. Any other gives `route:other`. Never raises."""
    try:
        found = _ROUTE_PATHS.get(app_obj)
    except TypeError:  # an app that takes no weak reference: no cache
        found = None
    if found is not None:
        return found
    paths: set[str] = set()
    with suppress(Exception):  # the walk never fails the door
        _walk_routes(getattr(app_obj, "routes", None), paths)
    found = frozenset(paths)
    with suppress(TypeError):  # an app that takes no weak reference: no cache
        _ROUTE_PATHS[app_obj] = found
    return found


def _route_template(scope: Any) -> str | None:
    """The template of the route that answered. FastAPI puts the effective
    context of a route of an included router in `scope["fastapi"]`, and its
    `.path` holds the whole template. `scope["route"].path` holds only the
    part of the router, so it is the second choice. Never the concrete
    path."""
    fastapi_scope = scope.get("fastapi")
    context = fastapi_scope.get("effective_route_context") if isinstance(fastapi_scope, dict) else None
    paths = _node_paths(context) if context is not None else []
    if paths:
        return paths[0]
    path = getattr(scope.get("route"), "path", None)
    return path if isinstance(path, str) else None


def _door_record(scope: Any, app_obj: Any, exc: BaseException | None, code: str) -> None:
    """Record one door failure (D1 or D2). Never raises. An exception that
    `_answers_busy` names writes none: its 503 is an answer (§4.1)."""
    try:
        if exc is not None and _answers_busy(scope.get("method"), exc):
            return
        template = _route_template(scope)
        method = scope.get("method")
        tool = f"{method} {template}" if isinstance(template, str) and isinstance(method, str) else ""
        actor = next((v for k, v in scope.get("headers") or () if k == b"x-actor-via"), b"")
        failure_log.record_tool_failure(
            exc, source="door_5xx", error_code=code, tool=tool, kind="route",
            route_paths=_route_paths(app_obj),
            surface=failure_log.door_surface(actor[:64].decode("latin-1")))
    except Exception as err:  # the class only: the answer never changes
        _log.debug("failure_log.door_failed", extra={"door_error": type(err).__name__})


class TenantScopeMiddleware:
    def __init__(self, asgi_app):  # noqa: ANN001 — ASGI protocol shape
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] != "http":
            await self.asgi_app(scope, receive, send)
            return
        token = clear_tenant()
        # FastAPI sets `scope["app"]` before its middleware. A mounted app
        # can write over it lower down, so the door reads it here.
        app_obj = scope.get("app")
        mark, mark_token = failure_log.open_request_mark()
        status = 0

        async def send_status(message: Any) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message.get("status", 0)
            await send(message)

        try:
            await self.asgi_app(scope, receive, send_status)
        except Exception as exc:
            # D1. It records, then raises again, so every handler runs as before.
            _door_record(scope, app_obj, exc, "unhandled_500")
            raise
        else:
            code = _DOOR_CODES.get(status)
            if code is not None and not mark.recorded:
                _door_record(scope, app_obj, None, code)  # D2
        finally:
            failure_log.close_request_mark(mark_token)
            release_tenant(token)


# SBX-2 (agent_sandbox.md §12.2 decision 9): the 4 MB cap and the log line of
# each call that the sandbox sibling of branch 0 admitted. Pure ASGI, and
# inside TenantScopeMiddleware, so the record of the call and the route run
# in one task. Every other request passes through byte for byte.
from gateway.sandbox_door import SandboxDoorLimits  # noqa: E402

app.add_middleware(SandboxDoorLimits)
app.add_middleware(TenantScopeMiddleware)

# WS-41 I-7: cap an import upload BEFORE it is read. FastAPI spools a whole
# multipart body to disk ahead of every dependency, sign-in included, so the
# route's own checks come too late to protect the disk.
from gateway.routes.projects.import_body_limit import ImportBodyLimit  # noqa: E402

app.add_middleware(ImportBodyLimit)

# CIV-14b: keep a copy of the body of a SIGNED agent upload while FastAPI
# parses the form, so branch 0 can check the signature over those bytes.
from gateway.routes.projects.agent_upload_body import AgentUploadBody  # noqa: E402

app.add_middleware(AgentUploadBody)

# ── CORS ── allow workbench dev server (port 3001) and production origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3001",
        "http://localhost:3000",
        os.environ.get("WORKBENCH_PUBLIC_URL", ""),
        os.environ.get("GATEWAY_PUBLIC_URL", ""),
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Wire AG-UI endpoint — custom per-request endpoint with memory injection ──
# Replaced the singleton _add_ag_ui_endpoint pattern (which pre-built one agent
# at module level, making per-request memory enrichment impossible) with a
# custom FastAPI POST handler that:
#   1. Builds a fresh MAF Agent per-request (cheap — just wires tools, no I/O)
#   2. Enriches its instructions with Mem0 + Graphiti context for this user
#   3. Streams AG-UI SSE events via AgentFrameworkAgent + EventEncoder
#   4. Fires background memory extraction after the run

def _apply_thinking_mode(opts: dict, think_mode: str) -> None:
    """Apply thinking/reasoning mode to agent options.

    Thin delegate to the single implementation in
    ``orchestrator._model_resolution`` — the named-agent path
    (``/agent/run/stream``) needs the same mapping, and two copies is how the
    two run paths' memory injection silently diverged
    (agent_architecture.md §11.1.2).  Kept as a module-level name so existing
    callers and tests here are unaffected; it disappears with ``/copilot/chat``.
    """
    from orchestrator._model_resolution import (
        _apply_thinking_mode as _shared,
    )

    _shared(opts, think_mode)

if _HAS_MAF:
    try:
        from ag_ui.core.events import RunErrorEvent as _RunErrorEvent
        from ag_ui.encoder import EventEncoder as _EventEncoder
        from agent_framework.ag_ui import AgentFrameworkAgent as _AgentFrameworkAgent
        from agent_framework_ag_ui import AGUIRequest as _AGUIRequest

        @app.post("/copilot/chat", tags=["AG-UI"], response_model=None)
        async def copilot_chat(
            request_body: _AGUIRequest,
            background_tasks: BackgroundTasks,
            model: str | None = None,
            assistant_message_id: str | None = None,
            user: UserContext = Depends(get_current_user),
        ) -> StreamingResponse:
            """MAF orchestrator: per-request agent with Mem0+Graphiti memory injection.

            *model* (query param) is the LiteLLM tier the chat UI selected. The
            orchestrator is a native MAF agent, so it reads its model from
            ``default_options["model"]``; we set the resolved tier there and also
            expose it via ``_active_run_model`` so delegated specialists inherit it.

            *assistant_message_id* (query param — the AG-UI ``_AGUIRequest``
            body model drops unknown keys, so it can't ride in the body) is the
            frontend's row id for this turn; the run-end fold-and-persist
            (core_loop_unification Phase 1) upserts that same row.
            """
            from orchestrator.agents import (
                build_orchestrator_agent,
                enrich_instructions_with_memory,
            )

            user_id: str = getattr(user, "email", "") or "anonymous"
            input_data = request_body.model_dump(exclude_none=True)

            # ── Tenant for this run's writes (WS-29 acb_graph slice 6a — DARK) ──
            # Stamp the org SERVER-SIDE from the authenticated identity
            # (``user.organization_id``, filled by ``get_current_user`` /
            # ``_with_resolved_access`` — the SAME provenance ``routes/agent.py``
            # uses for the ``/agent/run/stream`` chat path in slice 2) and hand it
            # to ``run_detached`` below. This chat runs the MAF orchestrator
            # DIRECTLY (``protocol_runner.run``, not ``run_agent_stream``), so
            # ``run_detached``'s tenant bind is what its async ``acb_graph`` reads,
            # the ``on_complete`` persist hook, and any delegated sub-agent (which
            # inherits the bound tenant) resolve when the flag is ON. It MUST NEVER
            # come from ``input_data`` / ``request_body`` / the message list —
            # those are client/agent-visible, so sourcing the tenant from them is a
            # tenant-spoofing hole (R11, user_management_contract.md §0.9.3). DARK:
            # consumed only when ``ACB_GRAPH_TENANT_BIND`` is ON.
            _organization_id = getattr(user, "organization_id", None)

            # WB-45 (task 4733): a web door asks before it builds an agent. For
            # an org of WHATSAPP_FORWARD_GUARD_ORGS, a thread that holds a
            # forwarded WhatsApp turn gets 409 ``forwarded_thread``. The org is
            # the session's (R5). With the flag off, it reads no row. Fence:
            # tests/unit/test_wa_forward_path.py.
            from gateway import chat_deleted
            from gateway.routes.agent import _refuse_forward_thread

            # Task 6075: no run on a chat that the member deleted.
            await chat_deleted.refuse_if_deleted(
                None, input_data.get("thread_id") or input_data.get("threadId"),
                _organization_id)
            await _refuse_forward_thread(
                input_data.get("thread_id") or input_data.get("threadId"),
                _organization_id)
            # Task 6173: the room rules of the other run doors. A caller who may
            # not send in the chat gets no run in it. In a chat that others
            # read, the memory tools get the memory of the room, and the run
            # reads nothing of the member's own. Fence: tests/unit/test_private_memory_in_rooms_r8.py.
            import asyncio

            from acb_auth import assert_can_run_agent_in_session
            from acb_memory import resolve_clearance

            from gateway.rooms import room_reads_as_shared
            from gateway.routes.agent import _guard_run_thread, _resolve_room

            _room_thread = input_data.get("thread_id") or input_data.get("threadId")
            await assert_can_run_agent_in_session(user, "orchestrator", _room_thread)
            await _guard_run_thread(user, _room_thread, "orchestrator")
            _shared_room = bool(_room_thread) and room_reads_as_shared(
                await asyncio.to_thread(
                    _resolve_room, _room_thread, user_id, _organization_id))
            _memory_id = user_id if not _shared_room else resolve_clearance(
                actor=user_id, agent_name="orchestrator", thread_id=_room_thread,
                shared=True, organization_id=_organization_id).write

            # ── Set user context for memory tools (remember / save_memory / etc.) ──
            try:
                from acb_skills.memory_tools import _set_memory_user_id
                _set_memory_user_id(_memory_id)
            except ImportError:
                pass

            # Extract the last user message so memory search is query-focused
            messages = input_data.get("messages", [])
            last_user_msg: str = next(
                (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"),
                "",
            )

            # Build per-request agent (cheap — tools are closures, no network I/O).
            # PZ-25: the org of the server-side UserContext decides the
            # profile tools, because this build comes before run_detached binds.
            agent = build_orchestrator_agent(
                with_history=False, organization_id=_organization_id)

            # thread_id (also derived below for the Redis relay) — pass it into
            # memory enrichment so the memory block is session-cached and stays
            # byte-stable across turns (specs/llm_caching_memory.md Phase 4).
            _thread_id_for_mem: str = (
                input_data.get("thread_id") or input_data.get("threadId") or ""
            ) or None  # type: ignore[assignment]

            # Inject Mem0 + Graphiti context into default_options (no-op if disabled)
            if last_user_msg and not _shared_room:
                enriched = await enrich_instructions_with_memory(
                    agent, user_id, last_user_msg,
                    thread_id=_thread_id_for_mem,
                    organization_id=_organization_id,
                )
                opts = agent.default_options
                if isinstance(opts, dict) and enriched:
                    opts["instructions"] = enriched

            # Apply thinking mode to agent options. The orchestrator is a
            # native MAF agent, so it may get ``reasoning_effort`` only:
            # ``_apply_thinking_mode`` writes ``model_params``/``thinking``,
            # which ``AsyncCompletions.create()`` refuses (PR #585 review).
            think_mode = input_data.get("think_mode", "auto")
            if think_mode and think_mode != "auto":
                from orchestrator._model_resolution import (
                    _apply_thinking_mode_for_agent,
                )

                _apply_thinking_mode_for_agent(agent, think_mode)

            # ── Resolve the selected LiteLLM tier and pin it on the agent ──
            # Native MAF agents read their model from default_options["model"]; if
            # unset they keep the build-time client default (tier-balanced) and the
            # chat UI's tier picker has no effect. Resolve via the BYOK-default
            # policy (empty/bare → tier-balanced or copilot_chat_model).
            _resolved_model = ""
            try:
                from orchestrator.executor import _apply_model_for_maf_agent
                _resolved_model = _apply_model_for_maf_agent(
                    agent, (model or "").strip(), get_settings())
            except Exception:
                pass

            # The thread of this run. The control plane always sends it.
            _thread_id: str = (
                input_data.get("thread_id") or input_data.get("threadId") or ""
            )

            # Task 5516 (WB-45): this route builds the agent itself, so the
            # executor's tool gate never sees it. Mail can enter the run
            # through a delegated agent, and a forward can sit in the thread.
            # So no tool of this run writes a memory store or a note, with no
            # condition. The generator below binds the hold, so a delegated
            # run is refused too. No surface of the product calls this route.
            from orchestrator._tool_injection import (
                bind_store_write_hold,
                withhold_store_writes,
            )

            withhold_store_writes(agent)

            protocol_runner = _AgentFrameworkAgent(agent=agent)

            async def event_generator():
                # Task 5516: each run that this one starts copies the hold.
                # It binds before the runner starts the agent.
                bind_store_write_hold()
                encoder = _EventEncoder()
                # Expose the run's tier so delegated specialists inherit it. Set
                # HERE (inside the streaming generator) so the tools' ContextVar
                # lookup sees it — the handler body runs in a different context.
                try:
                    from orchestrator.executor import _active_run_model
                    if _resolved_model:
                        _active_run_model.set(_resolved_model)
                except Exception:
                    pass
                try:
                    async for event in protocol_runner.run(input_data):
                        yield encoder.encode(event)
                except Exception as exc:
                    _log.exception("copilot_chat.stream_error")
                    try:
                        # A code from the run-error vocabulary, which the
                        # chat maps to words (acb_llm.run_errors). It was the
                        # class name until 2026-10-08.
                        from acb_llm.run_errors import classify_run_error
                        yield encoder.encode(_RunErrorEvent(
                            message="Internal error during agent run",
                            code=classify_run_error(exc),
                        ))
                    except Exception:
                        pass

            # ── Detached execution + Redis relay (spec_stream_reconnection) ──
            # The orchestrator run executes in a background task that tees every
            # AG-UI frame to the per-thread Redis stream.  This response is a
            # Redis subscriber: client disconnects don't kill the run, and the
            # reconnect endpoint can replay missed events.  thread_id comes from
            # the AG-UI request body (the control plane always sends it).
            # ``_thread_id`` is read above, before the agent's tools are set.

            # Authoritative persistence at run end (core_loop_unification
            # Phase 1/2): fold the run's Redis event log into the same row
            # the Next translator checkpoints. Only when the frontend sent
            # its row id — a minted fallback here would duplicate rows
            # against the translator's own time-based fallback id.
            _persist_cb = None
            if _thread_id and assistant_message_id:
                from gateway.chat_fold import persist_final_assistant_message

                async def _persist_cb() -> None:  # type: ignore[misc]
                    # WS-17 EM-G11f3 (W3): ONE answer of the mail predicate,
                    # asked before the fold, with the run's session and member.
                    # run_detached bound the run's tenant. A fault reads as mail.
                    try:
                        from acb_skills.egress import run_holds_mail
                        _holds_mail = await run_holds_mail(
                            "orchestrator",
                            {"session_id": _thread_id, "member": user_id},
                        )
                    except Exception:  # fail closed: the run holds mail
                        _holds_mail = True
                    await persist_final_assistant_message(
                        _thread_id, assistant_message_id,
                        user_id=user_id, agent_name="orchestrator",
                        run_id=assistant_message_id,  # run-unique per turn
                        model=(_resolved_model or model),
                        # S15 (§21): the fold binds the server-side tenant.
                        organization_id=_organization_id,
                        holds_mail=_holds_mail,
                    )
                    # Task 5519 (WB-45): the run end writes no Mem0 memory and
                    # no Graphiti episode, with no condition. A delegated mail
                    # agent marks its own session, not this thread, so the mail
                    # check above can read clear while the answer quotes mail.
                    # The store-write hold of 5516 covers the tools only. No
                    # surface of the product calls this route. Fence:
                    # tests/unit/test_forward_store_write_guard.py.
                    _log.info(
                        "copilot_chat.run_end_memory_skipped_store_hold",
                        thread_id=(_thread_id or "")[:12],
                        holds_mail=_holds_mail,
                    )

            # ── Observability (E2): orchestrator lifecycle ───────────────────
            # The default chat runs the MAF agent directly (protocol_runner.run),
            # NOT run_agent_stream — so the executor's start/end activity events
            # don't fire here. Emit them explicitly, otherwise the orchestrator
            # (the primary agent) never appears working in the live office/feed.
            # End fires from run_detached's shielded on_complete (every terminal
            # outcome); a missed end self-heals via the presence-key TTL.
            import time as _obs_time
            _obs_run_id = assistant_message_id or _thread_id or None
            _obs_started = _obs_time.monotonic()
            # H-201c: the feed is keyed for each tenant. Capture the org of
            # the request NOW, because the end event fires from the detached
            # on_complete, which may run after the middleware released it.
            try:
                from acb_common.db import current_tenant as _obs_tenant
                _obs_org = _obs_tenant()
            except Exception:
                _obs_org = None
            try:
                from acb_common import publish_activity
                publish_activity(
                    organization_id=_obs_org,
                    kind="agent", phase="start", agent="orchestrator",
                    run_id=_obs_run_id, thread_id=_thread_id or None,
                    user=user_id or None, model=(_resolved_model or model or None),
                    source="chat",
                )
            except Exception:
                pass

            _prior_cb = _persist_cb

            async def _obs_on_complete() -> None:
                try:
                    if _prior_cb is not None:
                        await _prior_cb()
                finally:
                    try:
                        from acb_common import publish_activity
                        publish_activity(
                            organization_id=_obs_org,
                            kind="agent", phase="end", agent="orchestrator",
                            run_id=_obs_run_id, thread_id=_thread_id or None,
                            status="completed",
                            duration_ms=int((_obs_time.monotonic() - _obs_started) * 1000),
                            source="chat",
                        )
                    except Exception:
                        pass

            async def relayed_generator():
                import json as _json

                from orchestrator.stream_relay import (
                    get_detached_task,
                    run_detached,
                )
                from orchestrator.stream_relay import (
                    RunHolderFault,
                    RunOrgMissing,
                    SupersedeRefused,
                )
                try:
                    # `actor` is not decoration: run_detached's reset DELETES the
                    # thread's event log, and without a recorded owner this
                    # endpoint was the one door left open on the §5.2 fix — a
                    # second person on /copilot/chat could still erase a
                    # transcript they did not own. Stamping the actor is what
                    # makes the guard able to refuse.
                    async for evt in run_detached(
                        _thread_id, event_generator(), tee=True,
                        on_complete=_obs_on_complete,
                        actor=(user_id if user_id != "anonymous" else None),
                        source="chat",
                        # Server-side tenant only (see ``_organization_id`` above)
                        # — never input_data/request_body. Binds the detached
                        # drain task so the whole run + on_complete see the right
                        # tenant (R11). WS-29 acb_graph slice 6a — DARK.
                        organization_id=_organization_id,
                    ):
                        yield f"data: {_json.dumps(evt)}\n\n"
                except RunOrgMissing:
                    # Task 4348 slice 2b-1: the session has no org. The start
                    # refused before any state changed, and the generator
                    # never ran. A refusal, never the direct stream below.
                    _log.warning("copilot_chat.run_org_missing")
                    yield "data: " + _json.dumps({
                        "type": "RUN_ERROR",
                        "code": "run_org_missing",
                        "message": (
                            "This session has no organization, so the "
                            "assistant cannot run here."
                        ),
                    }) + "\n\n"
                    return
                except RunHolderFault:
                    # Task 4348 slice 2b-2a (review F3): the run holder could
                    # not be read or written. A refusal that blames nobody,
                    # never the direct stream below. Before SupersedeRefused,
                    # its parent class.
                    _log.warning("copilot_chat.run_state_unavailable")
                    yield "data: " + _json.dumps({
                        "type": "RUN_ERROR",
                        "code": "run_state_unavailable",
                        "message": (
                            "The run state cannot be read now. Try again in "
                            "a moment."
                        ),
                    }) + "\n\n"
                    return
                except SupersedeRefused:
                    _log.warning("copilot_chat.supersede_refused")
                    yield "data: " + _json.dumps({
                        "type": "RUN_ERROR",
                        "code": "run_in_progress",
                        "message": (
                            "Another participant has a run in progress on this "
                            "conversation. Nothing was discarded."
                        ),
                    }) + "\n\n"
                    return
                except Exception:
                    if get_detached_task(_thread_id) is not None:
                        _log.warning("copilot_chat.stream_subscribe_lost")
                        return
                    # Redis unavailable — degrade to direct streaming.
                    _log.warning("copilot_chat.stream_relay_unavailable")
                    async for line in event_generator():
                        yield line

            # The degraded case with no thread_id or no message id has no run
            # boundary and no session, so it cannot read a mail mark. It writes
            # no memory (WS-17 EM-G11f3, section 12.3.13.9.1 item 3, W4).

            return StreamingResponse(
                relayed_generator() if _thread_id else event_generator(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                },
            )
    except Exception as _exc:
        _log.warning("gateway.ag_ui_failed", error=str(_exc))

# Webhook routers (Phase 1 ingestion entry points)
# ⚠️ The ClickUp receiver was DELETED 2026-08-24 (D52, board WS-39 S1) — Metorite
# is the project-management system of record, so there is no inbound PM webhook.
try:
    from ingestion.sources.zoho.webhook import router as _zoho_router

    app.include_router(_zoho_router)
except Exception:  # pragma: no cover
    pass

try:
    from ingestion.sources.gmail.webhook import router as _gmail_router

    app.include_router(_gmail_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.agent import router as _agent_router

    app.include_router(_agent_router)
except Exception:  # pragma: no cover - keep gateway bootable if orchestrator not installed
    pass

try:
    from gateway.routes.integrations import router as _integrations_router

    app.include_router(_integrations_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-54 IN-1 — the Integrations console read model and its writes.
    from gateway.routes.integrations_connections import router as _connections_router

    app.include_router(_connections_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-LNK LNK-2 — the approve form of a local connector
    # (integrations_console.md §3.8.4). Dark: while LINK_CONNECTOR_ORGS does
    # not hold the org, each route answers 404. Behind the member session, so
    # it is NOT in PUBLIC_ROUTES. The two public routes of the pairing live
    # on the agent edge.
    from gateway.routes.integrations_connectors import router as _connectors_router

    app.include_router(_connectors_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-54 IN-8a — MCP OAuth for an org connection. Dark: with
    # MCP_OAUTH_ENABLED off, each of its routes answers 404.
    from gateway.routes.integrations_mcp_oauth import router as _mcp_oauth_router

    app.include_router(_mcp_oauth_router)
except Exception:  # pragma: no cover
    pass

try:
    # API-2 — the connect flow of an API template (Zoho Books). Dark: while
    # API_CONNECTIONS_ORGS does not hold the org, each route answers 404. The
    # callback runs behind the member session through the BFF, so it is NOT
    # in PUBLIC_ROUTES.
    from gateway.routes.integrations_api_connect import router as _api_connect_router

    app.include_router(_api_connect_router)
except Exception:  # pragma: no cover
    pass

try:
    # MIR-1b — the three routes of the Salesforce mirror. Dark: while
    # API_CONNECTIONS_ORGS and SALESFORCE_MIRROR_ORGS do not both hold the
    # org, each route answers 404.
    from gateway.routes.integrations_salesforce_mirror import router as _sf_mirror_router

    app.include_router(_sf_mirror_router)
except Exception:  # pragma: no cover
    pass

try:
    # API-3 — the four call routes of an API connection (find, describe,
    # read, write). Dark: while API_CONNECTIONS_ORGS does not hold the org,
    # each route answers 404. The write route refuses every call (D-API-4).
    from gateway.routes.api_connections import router as _api_connections_router

    app.include_router(_api_connections_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-54 GH-3 — the connect flow of the Metorite GitHub App
    # (github_integration.md §7). Dark: with GITHUB_APP_ENABLED off, each of
    # its routes answers 404. The callback runs behind the member session
    # through the BFF, so it is NOT in PUBLIC_ROUTES.
    from gateway.routes.github.connect import router as _github_connect_router
    from gateway.routes.github.connect import token_router as _github_token_router

    app.include_router(_github_connect_router)
    # WS-54 GH-7 — PUT /integrations/github/token, the Advanced token. NOT
    # behind the App flag: it is the path for an org with no App install.
    app.include_router(_github_token_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-54 GH-4 — POST /webhooks/github, in PUBLIC_ROUTES above. It
    # authenticates itself with the HMAC of github_integration.md §8.2.
    from gateway.routes.github.webhook import router as _github_webhook_router

    app.include_router(_github_webhook_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-MCP SW-72 — POST /releases, in PUBLIC_ROUTES above. It
    # authenticates itself with the HMAC of agent_coordination.md row SW-72.
    from gateway.routes.releases import router as _releases_router

    app.include_router(_releases_router)
except Exception:  # pragma: no cover
    pass

try:
    # STU-O1 (task 1506) — GET /f/{token} and POST /f/{token}/submit, in
    # PUBLIC_ROUTES above, and GET /f/embed.js (CRM-FORMS S6). The door token authenticates each request, and
    # PUBLIC_DOOR_ORGS keeps the door dark: an org off the list gets 404.
    from gateway.routes.public_door import router as _public_door_router

    app.include_router(_public_door_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-55 EA-4b — every agent connection of the org, for an admin of the
    # Integrations app (external_agent_access.md §5.4). Gated on
    # feature:integrations AND integrations:manage at the router. With
    # `agent_access_enabled` off, each route answers 404.
    from gateway.routes.integrations_agents import router as _integrations_agents_router

    app.include_router(_integrations_agents_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-23 S1 — read-only skills catalog (skill families + token costs).
    from gateway.routes.integrations_skills import router as _skills_router

    app.include_router(_skills_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-23 S2 — per-agent skill toggles (GET/PUT /agent/{name}/skills).
    from gateway.routes.agent_skills import router as _agent_skills_router

    app.include_router(_agent_skills_router)
except Exception:  # pragma: no cover
    pass

try:
    # E2 Phase 3 — run diagnostics API over the agent_run trace store.
    from gateway.routes.debug import router as _debug_router

    app.include_router(_debug_router)
except Exception:  # pragma: no cover
    pass

try:
    # E2 live — real-time agent/model activity feed (activity bus).
    from gateway.routes.observability import router as _observability_router

    app.include_router(_observability_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.oauth import router as _oauth_router

    app.include_router(_oauth_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.tasks import router as _tasks_router

    app.include_router(_tasks_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.notes import router as _notes_router

    app.include_router(_notes_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-26 — native CRM (spec: project-docs/specs/crm_app.md). Leads,
    # deals, contacts, organizations, the pipeline and one activity timeline.
    from gateway.routes.crm import router as _crm_router

    app.include_router(_crm_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-53 CRM-Q32-5 — the org-facts read seam, `GET /org/facts`
    # (crm_platform.md §18.14.4). Each app registers one provider in
    # `gateway/org_facts.py`, and each provider applies its own access rule.
    from gateway.routes.org_facts import router as _org_facts_router

    app.include_router(_org_facts_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-61 — the Knowledge app (spec: project-docs/specs/knowledge_base.md).
    # Spaces and pages, dark behind KNOWLEDGE_ENABLED and KNOWLEDGE_ORGS.
    from gateway.routes.knowledge import router as _knowledge_router

    app.include_router(_knowledge_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-27 — native project management (spec:
    # project-docs/specs/project_management_app.md). Departments, projects,
    # subprojects, tasks and subtasks, grant-scoped into every Center.
    from gateway.routes.projects import router as _projects_router

    app.include_router(_projects_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-28 — the People Center's directory (spec:
    # project-docs/specs/people_center_app.md). Its own feature gate, but
    # the HR projection is imported from routes/tasks, never re-implemented.
    #
    # ⚠️ TWO routers, and the ORDER IS LOAD-BEARING (WS-28g-2 / D-PC-15).
    # `self_router` serves `/people/me` with **no feature gate** — the
    # directory is gated, your own row is not — while `_people_router` serves
    # everything id-bearing behind `feature:people`. FastAPI matches in
    # registration order, and the gated router's `/people/{person_id}` pattern
    # matches the literal path `/people/me`. Included the other way round, a
    # member without the grant is refused at their own profile by the
    # directory's gate: exactly the defect this ticket fixed, reintroduced by
    # an include order. Fenced by `tests/unit/test_people_profile.py`.
    from gateway.routes.people import router as _people_router
    from gateway.routes.people import self_router as _people_self_router

    app.include_router(_people_self_router)
    app.include_router(_people_router)
except Exception:  # pragma: no cover
    pass

try:
    # NS-4a — the command bar's "Find" (navigation_shell.md §6.3). One route
    # that calls each app's OWN search on the member, behind that app's own
    # feature check. No router-level feature gate: the member's apps decide
    # which groups come back, and an app they lack is left out, not refused.
    from gateway.routes.shell import router as _shell_router

    app.include_router(_shell_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-61 KR-1 — company retrieval, `GET /search/company`
    # (knowledge_base.md §20.4). It asks each source of
    # `gateway.retrieval.sources.REGISTRY`, and each source checks its own
    # app's feature, as the command bar does. No router-level feature gate.
    from gateway.retrieval.company import router as _company_search_router

    app.include_router(_company_search_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-FIND FIND-5 — `GET /search/names`, the route of `resolve_name`
    # (find_engine.md §5.2). `FIND_ORGS` answers 404 first, and each source
    # checks its own app's gates, as for `/search/company`.
    from gateway.retrieval.names import router as _names_router

    app.include_router(_names_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-59 RE-1a — Reach: `/reach/preview` and `/reach/brief`
    # (proactive_reach.md). Gated on `feature:chat`, as the WhatsApp channel
    # is. With REACH_ENABLED off, or the member off the allowlist, both 404.
    from gateway.reach.routes import router as _reach_router

    app.include_router(_reach_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-66 PN-1 — web push: `/push/public-key`, `/push/subscriptions` and
    # `/push/test` (calendar_events_reminders.md §10.2). Gated on
    # `feature:chat`, as `/reach` is. With WEB_PUSH_ENABLED off, each 404.
    from gateway.push.routes import router as _push_router

    app.include_router(_push_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.settings import router as _settings_router

    app.include_router(_settings_router)
except Exception:  # pragma: no cover
    pass

try:
    # OI-6a — the company details that a quote prints, for an admin. Each route
    # answers 404 while ORG_DOCUMENT_DETAILS_ORGS does not hold the org. A failed
    # import gives the same 404, so test_org_document_details.py reads the mount.
    from gateway.routes.document_details import router as _document_details_router

    app.include_router(_document_details_router)
except Exception as exc:  # pragma: no cover
    _log.warning("gateway.document_details.mount_failed", error=type(exc).__name__)

try:
    # CP-2g — the operator door: tenant-plane organization purge, called only
    # by the operator console's BFF. Ship-dark (503) until the owner sets
    # GATEWAY_OPERATOR_TOKEN on the box.
    from gateway.routes.operator import router as _operator_router

    app.include_router(_operator_router)
except Exception:  # pragma: no cover
    pass

# The restart drain (routes/drain.py). The unit's ExecStop= reads it before
# the stop signal. Not in a try: a gateway without it restarts with no wait.
from gateway.routes.drain import AfterResponseCounter  # noqa: E402
from gateway.routes.drain import router as _drain_router  # noqa: E402

app.include_router(_drain_router)
app.add_middleware(AfterResponseCounter)

try:
    # BO-1 / A2 — Action Broker approval inbox over the pending_actions queue.
    from gateway.routes.actions import router as _actions_router

    app.include_router(_actions_router)
except Exception:  # pragma: no cover
    pass

try:
    # D-CRM-8 — every Zoho sync push routes through the Action-Broker gate, so
    # the three `crm.zoho_*` actions need handlers that really execute when a
    # queued push is approved. ALL THREE gated CRM actions are registered here
    # (the retired ClickUp set was the counter-example: six gated, four
    # registered — see BO-1a).
    from gateway.routes.crm.broker_handlers import register_crm_broker_handlers

    register_crm_broker_handlers()
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.v1_compat import routers as _v1_routers

    for _r in _v1_routers:
        app.include_router(_r)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.chat import router as _chat_router

    app.include_router(_chat_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-62 CF-5 — the day's brief as the first turn of a fresh chat on a
    # phone (`chat_first_surface.md` §4.6). Shares /chat's prefix, in its own
    # module, as the rooms do.
    from gateway.routes.chat_brief import router as _chat_brief_router

    app.include_router(_chat_brief_router)
except Exception:  # pragma: no cover
    pass

try:
    # projects_ai_chat.md §31 VOX-1 — the chat's voice input, a clip to the
    # Console's metered transcribe door. Shares /chat's prefix, in its own
    # module, as the brief does. Dark behind CHAT_VOICE_ORGS.
    from gateway.routes.chat_transcribe import router as _chat_transcribe_router

    app.include_router(_chat_transcribe_router)
except Exception:  # pragma: no cover
    pass

try:
    # Task 6408 — the model call of the chat suggestions and the compaction,
    # and of the direct chat mode (task 6800), as the signed-in member, so a
    # deployment-key box can bill it. Shares /chat's prefix, in its own module.
    # The web app calls it only while a server flag is on:
    # CHAT_HELPER_VIA_GATEWAY for the first two, CHAT_DIRECT_VIA_GATEWAY for
    # the direct mode.
    from gateway.routes.chat_helper import router as _chat_helper_router

    app.include_router(_chat_helper_router)
except Exception:  # pragma: no cover
    pass

try:
    # chat_organization.md §6 CO-2a — the topics of the chat list. Shares
    # /chat's prefix, in its own module, as the brief does. Dark behind
    # CHAT_TOPICS_ORGS. Fence: test_chat_topic.py checks that this app
    # serves the routes, because a failed import here answers 404 too.
    from gateway.routes.chat_topics import router as _chat_topics_router

    app.include_router(_chat_topics_router)
except Exception:  # pragma: no cover
    pass

# Task 2432 (F1 of STU-L0) — the rate limit of the React artifact compile.
# The workbench takes one slot here before it starts esbuild. The counter
# lives in the tenant Redis wrapper. No `try`: the module needs only
# acb_auth, acb_common and fastapi, and a router that silently failed to
# import would answer 404, which the workbench reads as an outage.
# Fence: `test_artifact_compile_slot.py::test_the_real_gateway_app_serves_both_routes`.
from gateway.routes.artifact_compile import router as _artifact_compile_router  # noqa: E402

app.include_router(_artifact_compile_router)

try:
    # WS-66 RM-4 — a tap on a reminder link opens the chat with a first
    # message that code built (`calendar_events_reminders.md` §5.7). Shares
    # /chat's prefix, in its own module, as the brief does.
    from gateway.routes.chat_reminder import router as _chat_reminder_router

    app.include_router(_chat_reminder_router)

    # WS-BRIEF BR-2c-1 — `GET /brief/today`, the member's stored brief
    # (`core_brief.md` §5 item 3). Dark: `BRIEF_IN_APP` off answers 404.
    from gateway.routes.brief_today import router as _brief_today_router

    app.include_router(_brief_today_router)

    # WS-BRIEF BR-2d — `GET /admin/brief/health`, the delivery stats of the org
    # (`core_brief.md` §7). Dark: the brief off for the org answers 404.
    from gateway.routes.admin_brief_health import router as _brief_health_router

    app.include_router(_brief_health_router)
except Exception:  # pragma: no cover
    pass

try:
    # Rooms share /chat's prefix — a room IS a chat session — but live in their
    # own module because membership, presence, and the live room stream are a
    # different concern from history CRUD.
    from gateway.routes.rooms import router as _rooms_router

    app.include_router(_rooms_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.workspace import router as _workspace_router

    app.include_router(_workspace_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-60 AM-1 — the artifact registry reads. Dark behind
    # ARTIFACT_REGISTRY_ENABLED (both routes answer 404 with it off).
    from gateway.routes.artifacts import router as _artifacts_router

    app.include_router(_artifacts_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-27bm S8 — POST /documents/pdf, formatted HTML as a PDF download.
    from gateway.routes.documents import router as _documents_router

    app.include_router(_documents_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.memory import router as _memory_router

    app.include_router(_memory_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.email import router as _email_router

    app.include_router(_email_router)
except Exception:  # pragma: no cover
    pass

try:
    from gateway.routes.whatsapp import router as _whatsapp_router

    app.include_router(_whatsapp_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-47 WAC-1 — Chat on WhatsApp, the member's link code
    # (whatsapp_assistant_channel.md §5.2). A router of its own, gated on
    # `feature:chat`, and NOT on the `/whatsapp` router above, whose
    # `feature:whatsapp` gate belongs to the inbox app. Ships dark behind
    # WHATSAPP_ASSISTANT_ENABLED + WHATSAPP_ASSISTANT_ORGS: off ⇒ 404, nothing
    # written. `test_wac_link_code.py` fails if this mount is lost.
    from gateway.routes.whatsapp_channel import router as _whatsapp_channel_router

    app.include_router(_whatsapp_channel_router)
except Exception:  # pragma: no cover
    pass

try:
    # TC-WA-3 (task 6218): Connect WhatsApp, the routes of the page
    # (team_chats.md §7.12.6). Before the router of /team-chats, so no
    # `/{chat_id}` route meets its paths. Dark behind TEAM_CHATS_CONNECT_ORGS.
    # `test_wa_connect_routes_r8.py` fails if this mount is lost.
    from gateway.routes.team_chats.whatsapp import router as _team_chats_whatsapp_router

    app.include_router(_team_chats_whatsapp_router)
except Exception:  # pragma: no cover
    pass

try:
    # FO-77 (task 5110): the people of the linked groups, for an admin. Before
    # the router of /team-chats too. Dark behind TEAM_CHATS_REPLY_ORGS.
    # `test_team_channel_unmatched_r8.py` fails if this mount is lost.
    from gateway.routes.team_chats.people import router as _team_chats_people_router

    app.include_router(_team_chats_people_router)
except Exception:  # pragma: no cover
    pass

try:
    # FO-71b part 5 (task 6753): what Mira answers in a linked group, for an
    # admin. Dark behind TEAM_CHATS_REPLY_ORGS.
    # `test_team_chats_reply_settings_r8.py` fails if this mount is lost.
    from gateway.routes.team_chats.answers import router as _team_chats_answers_router

    app.include_router(_team_chats_answers_router)
except Exception:  # pragma: no cover
    pass

try:
    # TC-2b (task 6043): Team chats, the history of a company's groups
    # (team_chats.md §7.2). Dark behind TEAM_CHATS_ORGS: off gives 404 on each
    # route. `test_team_chats_routes_r8.py` fails if this mount is lost,
    # because a failed import here answers 404 too.
    from gateway.routes.team_chats import router as _team_chats_router

    app.include_router(_team_chats_router)
except Exception:  # pragma: no cover
    pass

try:
    # D272 TC-WA-1 (task 4485): the door of the WhatsApp link service, in
    # PUBLIC_ROUTES above (team_chats.md §7.12.2). `test_wa_trial_ingest_r8.py`
    # fails if this mount is lost.
    from gateway.routes.team_chats.wa_door import check_schemas as _check_wa_schemas
    from gateway.routes.team_chats.wa_door import door_router as _team_chats_door_router

    app.include_router(_team_chats_door_router)
    _check_wa_schemas()
except Exception:  # pragma: no cover
    pass

try:
    # Custom Apps / App Workshop (docs/app-workshop/README.md) — app CRUD,
    # workspace files, publish/versions, and the App Runtime API (prefix /apps).
    from gateway.routes.apps import router as _apps_router

    app.include_router(_apps_router)
except Exception:  # pragma: no cover
    pass

try:
    # Workflows app (project-docs/specs/workflows_app.md) — visual
    # automation builder: workflow CRUD/publish/runs, Module Studio, the node
    # catalog, and the inbound webhook trigger (prefix /workflows).
    from gateway.routes.workflows import router as _workflows_router

    app.include_router(_workflows_router)

    # Approval-node resume handler (workflow.resume_run) into the Action
    # Broker registry, and the workflow event dispatcher into the ingestion
    # event-hook registry — so provider webhooks can fire event triggers
    # without ingestion importing upward.
    from gateway.routes.workflows.broker_handlers import register_handlers

    register_handlers()
    try:
        from gateway.routes.workflows.triggers import dispatch_event as _wf_dispatch
        from ingestion.event_hooks import register_event_sink

        register_event_sink(_wf_dispatch)
        # WS-27f: assignment IS dispatch. A SECOND sink beside the workflows
        # dispatcher rather than a call inside `PUT /tasks/{id}/assignees` —
        # a slow or broken agent must not be able to fail the act of assigning
        # somebody a task.
        from gateway.routes.projects.agent_dispatch import on_event as _pm_agent_dispatch

        register_event_sink(_pm_agent_dispatch)
    except Exception:  # pragma: no cover - ingestion optional in some deploys
        pass
except Exception:  # pragma: no cover
    pass

try:
    # Task 6287 (AROH-DEMO S4b): `approval.record`, the plain human approval.
    # It records the decision and calls nothing outside. Its OWN try, so a
    # failed workflows import does not drop it.
    from gateway.routes.approval_record import register_handlers as _register_approval_record

    _register_approval_record()
except Exception:  # pragma: no cover
    pass

try:
    # AI Studio (project-docs/specs/ai_studio.md): STU-B1, the read-only
    # action catalog (prefix /studio). Dark behind STUDIO_ORGS.
    from gateway.routes.studio import router as _studio_router

    app.include_router(_studio_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-58 MD-5a — the My Day change sink (my_day_feed.md §8.2, §8.4 items 1
    # and 20). A `pm.*` event bumps the org's feed version with one Redis
    # increment, and runs no SQL. Its OWN try, apart from the workflows block,
    # so a failed workflows import does not drop it. MY_DAY_CACHE gates it
    # inside the sink, never here.
    from ingestion.event_hooks import register_event_sink as _register_my_day_sink

    from gateway.routes.shell.cache import on_event as _my_day_sink

    _register_my_day_sink(_my_day_sink)
except Exception:  # pragma: no cover - ingestion optional in some deploys
    pass

try:
    # Org access control (project-docs/specs/org_access_control.md) —
    # member roster + lifecycle, roles, per-user overrides (prefix /admin),
    # plus /auth/me, which every signed-in member calls to resolve their own
    # feature and agent access.
    from gateway.routes.admin import me_router as _me_router
    from gateway.routes.admin import router as _admin_router

    app.include_router(_admin_router)
    app.include_router(_me_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-31 CP-2b — the ONE site that asks the Customer Console whether a
    # sign-in may proceed (customer_console.md §6 clause 11). Authenticated by
    # the app-wide `require_authenticated` above and deliberately NOT in
    # PUBLIC_ROUTES.
    #
    # ⚠️ Mounted always, and it is NOT inert when the Console settings are
    # missing: it REFUSES (`ConsoleUnavailable`). Reaching it means the BFF's
    # own flag was flipped, i.e. somebody declared this box wired, and a
    # half-provisioned box that admitted would be the fail-open posture CP-0
    # removed — finding F5, 2026-08-18. Ship-dark lives in the BFF's
    # CUSTOMER_CONSOLE_RESOLVE_ENABLED, which decides whether the route is
    # called at all.
    from gateway.routes.signin import router as _signin_router

    app.include_router(_signin_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-31 CP-2c slice 2 — the self-serve signup flow's server half
    # (customer_console.md §6 CP-2c). Authenticated by the app-wide
    # `require_authenticated` above and deliberately NOT in PUBLIC_ROUTES; the
    # caller is an ORGLESS session and the route is IDENTITY-ONLY (it creates a
    # tenant, it never binds or assumes one). Ships dark behind the gateway's
    # own `SELF_SERVE_SIGNUP_ENABLED` — off ⇒ `SignupDisabled`, nothing created.
    from gateway.routes.signup import router as _signup_router

    app.include_router(_signup_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-31 CP-2d slice 2 — the email-OTP adapter's server half
    # (customer_console.md §CP-2d clauses 6/11/12). Authenticated by the app-wide
    # `require_authenticated` above and deliberately NOT in PUBLIC_ROUTES; the
    # address being verified is the authenticated context's `X-User-Email`, never
    # a body field (R11), exactly as `signin.py` takes the signing-in address.
    #
    # ⚠️ Mounted always, and with no flag of its own. The feature's switch is in
    # the browser tier (`EMAIL_OTP_ENABLED` + `RESEND_API_KEY`, through
    # `isEmailOtpProviderReady`): with it off no provider is registered, no
    # adapter is passed, and nothing ever calls these routes. A second flag here
    # would be a second thing to get out of step — CP-2b's finding F1 in
    # miniature.
    from gateway.routes.email_otp import router as _email_otp_router

    app.include_router(_email_otp_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-30 SC-2a — the customer seat-admin WRITE proxy (subscription_console.md
    # SC-2a / customer_console.md §6 item (h)). Authenticated by the app-wide
    # `require_authenticated` above and deliberately NOT in PUBLIC_ROUTES; it
    # forwards a session-authenticated seat write to the Console's deployment-key
    # `seat_admin` door. Ships dark — `is_wired()` false ⇒ 503, nothing written.
    from gateway.routes.seats import router as _seats_router

    app.include_router(_seats_router)
except Exception:  # pragma: no cover
    pass

try:
    # H-152, the billing half — the customer billing READS under the per-box
    # deployment key, so a shared box serves every tenant's billing page with
    # that tenant's own figures. Authenticated by the app-wide
    # `require_authenticated` above and deliberately NOT in PUBLIC_ROUTES.
    # The checkout (`/billing/orders*`) is here too, gated on the tenant's
    # `billing:purchase` before any hop. Ships dark — `is_wired()` false, or
    # a key without `billing_read` / `billing_purchase`, ⇒ 503.
    from gateway.routes.billing import router as _billing_router

    app.include_router(_billing_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-55 EA-2a — the authenticated half of the outside-agent authorization
    # server (external_agent_access.md §15). Authenticated by the app-wide
    # `require_authenticated` above and deliberately NOT in PUBLIC_ROUTES; the
    # consent page reaches it through a BFF. The public half (metadata, token,
    # revoke) is the separate edge unit `apps/services/agent_edge`. Ships dark
    # — `agent_access_enabled` off ⇒ every route 404.
    from gateway.routes.agent_access import router as _agent_access_router

    app.include_router(_agent_access_router)
except Exception:  # pragma: no cover
    pass

try:
    # CLD-3a (metorite_forge.md §19.5) — the cloud places of a member: one
    # add and one delete. Authenticated by the app-wide `require_authenticated`
    # above and deliberately NOT in PUBLIC_ROUTES. Ships dark behind
    # `FORGE_PLACES_ORGS`: off, both routes answer 404.
    from gateway.routes.agent_cloud_places import router as _agent_cloud_places_router

    app.include_router(_agent_cloud_places_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-MCP MCP-P1a — the two list routes of the app door
    # (external_agent_access.md §19.4): `GET /agent-access/apps` and
    # `GET /agent-access/apps/{app}`. A signed agent of branch 0 reads them,
    # and nobody else. Ships dark: 404 while `agent_door_apps` names no app.
    from gateway.routes.agent_apps import router as _agent_apps_router

    app.include_router(_agent_apps_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-MCP MCP-P1b-1 — the routes of an app request
    # (external_agent_access.md §19.5): the ask of an agent, the member's list,
    # one read and the member's decision. The store is
    # `gateway/app_requests.py`. Ships dark: 404 while `agent_access_enabled`
    # is off. No pair is in `MCP_ROUTES` yet (MCP-P1b-2).
    from gateway.routes.agent_requests import router as _agent_requests_router

    app.include_router(_agent_requests_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-MCP SW-31a — the org's written rules for agents
    # (agent_coordination.md SW-31): the save, the history, the blocks that
    # apply to a task, and the refs for `my_work`. Ships dark: 404 while
    # `AGENT_GUIDANCE_ORGS` does not hold the caller's org.
    from gateway.routes.agent_guidance import router as _agent_guidance_router

    app.include_router(_agent_guidance_router)
except Exception:  # pragma: no cover
    pass

# KIT-4a — the download of the agent kit (orchestration_playbook.md §6a).
# Dark: 404 while `PLAYBOOK_ORGS` does not hold the caller's org. A plain
# import, so a real import error stops the start and does not hide.
from gateway.routes.agent_kit import router as _agent_kit_router  # noqa: E402
from gateway.routes.agent_kit import studio_router as _studio_kit_router  # noqa: E402

app.include_router(_agent_kit_router)
# ONE-6: the outside kit of a Studio app, behind the gate of Studio.
app.include_router(_studio_kit_router)

# SBX-3a (agent_sandbox.md §12.5 decision 4): the one write route of the
# sandbox door, `POST /sandbox/v1/batch`. Only a sandbox call reaches it, and
# the door stays off while `SANDBOX_DOOR_ORGS` is empty. A plain import, so a
# real import error stops the start and does not hide.
from gateway.sandbox_batch import router as _sandbox_batch_router  # noqa: E402

app.include_router(_sandbox_batch_router)

# WS-MCP SW-77a — the heartbeat of an agent box (agent_coordination.md
# SW-77a): the write of `report_box_health`, for a box token with
# `box:runner` only. Dark: 404 while `AGENT_BOX_HEALTH_ORGS` does not hold the
# caller's org. A plain import, so a real import error stops the start.
from gateway.routes.box_health import machines_router as _box_machines_router  # noqa: E402
from gateway.routes.box_health import router as _box_health_router  # noqa: E402

app.include_router(_box_health_router)
# WS-MCP SW-77b: the read `GET /agent-machines` (`list_agent_machines`), in
# the same module, behind the same flag.
app.include_router(_box_machines_router)

# FORGE-4a (metorite_forge.md §4.2): the call of the Foreman, for a box token
# with `box:runner` only. Dark: 404 while `AGENT_BOX_HEALTH_ORGS` does not hold
# the caller's org, and no start order while `FORGE_ORGS` does not.
from gateway.routes.foreman_sync import router as _foreman_sync_router  # noqa: E402

app.include_router(_foreman_sync_router)

# FORGE-W12a (metorite_forge.md §4.2): the read of the Foreman screen, for a
# box token with `box:runner` only. It calls the map read and the machines
# read. Dark: 404 while `AGENT_BOX_HEALTH_ORGS`, `AGENTS_VIEW_ORGS` or
# `AGENT_MAP_ORGS` leaves the caller's org out.
from gateway.routes.foreman_map import router as _foreman_map_router  # noqa: E402

app.include_router(_foreman_map_router)

# SRV-5a (metorite_forge.md §23.5): the work log of an agent session. The door
# is for a box token with `box:runner` only, and the read is for a person who
# can open the task. Dark: 404 while `FORGE_LOG_ORGS` leaves the caller's org
# out. The switch of the org is `/admin/agent-work-log`.
from gateway.routes.foreman_log import read_router as _foreman_log_read_router  # noqa: E402
from gateway.routes.foreman_log import router as _foreman_log_router  # noqa: E402

app.include_router(_foreman_log_router)
app.include_router(_foreman_log_read_router)

try:
    # WS-MCP SW-94 — one policy store for agent work (agent_coordination.md
    # §3.11.5 and SW-94): the save of a policy row. Ships dark: 404 while
    # `AGENT_POLICY_ORGS` does not hold the caller's org.
    from gateway.routes.agent_policies import router as _agent_policies_router

    app.include_router(_agent_policies_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-ALN ALN-5a — the rules of a project (project_alignment.md §4.2), on
    # the one guidance store: create, accept, edit, retire, the level, the
    # list and the history. Ships dark: 404 while `PROJECT_RULES_ORGS` does
    # not hold the caller's org.
    from gateway.routes.project_rules import router as _project_rules_router

    app.include_router(_project_rules_router)
except Exception:  # pragma: no cover
    pass

try:
    # WS-ALN ALN-5b — Mira proposes the rules of one pinned page
    # (project_alignment.md §4.2): one model call with no tools, each quote
    # checked, at most 12 proposals for each page version. Ships dark behind
    # the same `PROJECT_RULES_ORGS` (404 while the org is not listed).
    from gateway.routes.project_rules_propose import router as _project_rules_propose_router

    app.include_router(_project_rules_propose_router)
except Exception:  # pragma: no cover
    pass

# STU-MAPS MAPS-1a D6 (task 6249): the tiles of our own street map and the
# boundary files. Dark: the one 404 while neither `MAPS_ORGS` nor
# `CRM_MAP_ORGS` holds the caller's org. The BFF `/api/maps` is the one caller.
from gateway.routes.maps import router as _maps_router  # noqa: E402

app.include_router(_maps_router)

# USG-2 (task 7035): POST /usage/presence, the module that a member has on the
# screen. Dark: `{"on": false}` while USAGE_PRESENCE_ORGS does not hold the
# caller's org. The BFF `/api/usage/presence` is the one caller.
from gateway.usage_presence import router as _usage_presence_router  # noqa: E402

app.include_router(_usage_presence_router)

# ---------- Health ----------

class Health(BaseModel):
    status: str
    env: str
    #: "busy" when the database refused a connection in the last few
    #: seconds, from memory: this route never opens a connection, so a probe
    #: adds no load at the moment there is none to spare (db_busy.py).
    db: str = "ok"


class Version(BaseModel):
    """The build identity of the running process.

    `sha` is nullable on purpose — see the `/version` route's docstring. It is
    the commit of the checkout the services were started from, and it speaks
    for the workbench as well as the gateway because the deploy builds both
    from that one checkout.
    """

    sha: str | None
    env: str
    #: Always true since S8 PR 1 (`my_tasks_cutover.md` §5 S8): the flags are
    #: retired and the one task store (D53) is the only store. The key stays
    #: for ONE release, so the monitoring that reads it does not break. S9
    #: may drop it.
    tasks_lens: bool = True
    #: H-142. The box's deploy marker: the last apply that reached its FINAL
    #: line, after the workbench build and restart. `sha` above is only the
    #: checkout the gateway started from, and the gateway restarts BEFORE the
    #: workbench builds. So this, not `sha`, is what speaks for the web app.
    #: Null when the box holds no readable marker.
    applied_sha: str | None = None
    applied_at: str | None = None
    #: WS-66 PN-1. The gateway's `WEB_PUSH_ENABLED`, the ONE switch of web
    #: push, so `curl` shows whether a box serves it. The browser has no
    #: build-time flag: My Profile asks `/push/public-key`, which answers 404
    #: with the switch off. It names the switch only, never a key
    #: (calendar_events_reminders.md §10.2 item 2).
    web_push: bool = False
    #: WS-66 RM-1 (`calendar_events_reminders.md` §9). The gateway's
    #: `CALENDAR_REMINDERS` flag, the ONE switch of reminders, so `curl`
    #: shows whether a box serves them. With it off, every reminder route
    #: answers 404. Off by default.
    calendar_reminders: bool = False
    #: WS-CAL CE-4 (`calendar_events_reminders.md` §9). The gateway's
    #: `CALENDAR_EVENTS` flag, the ONE switch of the event store, so `curl`
    #: shows whether a box serves it. With it off, every entry route
    #: answers 404 and the calendar read has no `entries` key. Off by default.
    calendar_events: bool = False
    #: True when a SIGHUP reloads the flags of this process with no restart
    #: (`gateway/flag_reload.py`). Check it BEFORE a SIGHUP: a gateway
    #: without the handler ends on that signal. `flags_reloaded_at` is the
    #: last reload that applied its keys, or null.
    flag_reload: bool = False
    flags_reloaded_at: str | None = None


def _runtime_checks() -> dict[str, dict]:
    """Report the Tier 1.5 sandbox prerequisites that remain, plus the Router.

    WS-43o: no check imports the Copilot SDK. ``pwsh`` and ``github_token``
    stay until WS-43q removes the executor Copilot path.

    Returns ``{check_name: {"ok": bool, "detail": str}}``. Never raises.
    """
    import shutil

    settings = get_settings()
    checks: dict[str, dict] = {}

    # The Router (Console) is how the model list and chat are served.
    try:
        from acb_llm.routed import router_wired

        wired = router_wired()
        # With Router serving on, chat needs the wiring (D57.7), so an unwired
        # Router is a failed check. With serving off, the tier slate still lists.
        serving = bool(getattr(settings, "router_serving_enabled", False))
        checks["router"] = {
            "ok": bool(wired) or not serving,
            "detail": "wired" if wired else (
                "NOT wired, and Router serving is on: chat fails" if serving
                else "not wired (the tier slate still lists)"),
        }
    except Exception as exc:
        checks["router"] = {"ok": False, "detail": f"router check failed: {exc}"}

    # pwsh on PATH
    pwsh = shutil.which("pwsh") or shutil.which("powershell")
    checks["pwsh"] = (
        {"ok": True, "detail": pwsh}
        if pwsh
        else {"ok": False, "detail": "pwsh not found on PATH — shell tool will fail on Linux"}
    )

    # GITHUB_TOKEN configured
    token = getattr(settings, "github_token", "") or os.environ.get("GITHUB_TOKEN", "")
    checks["github_token"] = (
        {"ok": True, "detail": "configured"}
        if token
        else {"ok": False, "detail": "GITHUB_TOKEN not set — github-copilot agents will fail"}
    )

    return checks


@app.get("/health", response_model=Health, tags=["meta"])
async def health() -> Health:
    return Health(
        status="ok",
        env=get_settings().acb_env,
        db="busy" if db_busy.recently_busy() else "ok",
    )


@app.get("/version", response_model=Version, tags=["meta"])
async def version() -> Version:
    """What code is this box running?

    CLAUDE.md §3.8 requires delivery to be verified by evidence, and names "the
    deployed SHA" as one of the three. Until this route existed that evidence
    was **not obtainable from outside the box**: `/health` reports only status
    and env, and no other route carried a build identity. On 2026-08-25 the
    question "is production on the latest code?" had to be answered by
    recognising a known CSS bug in a screenshot.

    Unauthenticated, matching `/health`, and that is a deliberate call rather
    than an oversight. A commit SHA is not a secret — the repository is private,
    so the hash reveals nothing a reader cannot already see, and it names no
    path, dependency or configuration. Weighed against that: the one moment you
    need this answer is mid-incident, from a machine that may hold no
    credentials, and an endpoint you cannot reach then is an endpoint that does
    not do its job. `/health` made the same trade for the same reason.

    ⚠️ `sha` is **null**, never a placeholder, when it cannot be determined.
    "This box cannot report its version" and "this box is running a commit
    called unknown" are different facts and a caller must be able to tell them
    apart — which a string like "unknown" quietly prevents.

    ⚠️ **`sha` speaks for the GATEWAY only** (corrected for H-142). This
    docstring used to say it covers the workbench too, because one checkout
    builds both. It does not: the apply restarts the gateway BEFORE it builds
    the workbench, and a failed build keeps the old web app serving. In that
    state `sha` reports the new commit while stale pages are served.
    `applied_sha` is the answer for the web app: the box's deploy marker,
    which `vps_apply.sh` writes only at its last line. `deploy.yml` requires
    both when it accepts a delivery by the pull path.

    ⚠️ **`tasks_lens` is a constant `true` since S8 PR 1.** It used to report
    the gateway's `TASKS_LENS` flag, so a mismatch with the browser's flag was
    visible with `curl`. Both flags are retired, and the one task store is the
    only store. The key stays for one release so the monitoring that reads it
    does not break. S9 may drop it.

    `web_push` is the gateway's `WEB_PUSH_ENABLED` (WS-66 PN-1), through
    its one reader, `gateway.push.flags`.
    """
    from gateway import flag_reload
    from gateway.push import flags as push_flags
    from gateway.routes.projects.reminders import reminders_enabled
    from gateway.routes.tasks.entries import events_enabled

    applied_sha, applied_at = applied_marker()
    return Version(
        sha=build_sha(),
        env=get_settings().acb_env,
        tasks_lens=True,
        applied_sha=applied_sha,
        applied_at=applied_at,
        web_push=push_flags.enabled(),
        calendar_reminders=reminders_enabled(),
        calendar_events=events_enabled(),
        flag_reload=flag_reload.installed(),
        flags_reloaded_at=flag_reload.last_reload(),
    )


@app.get("/health/runtime", tags=["meta"])
async def health_runtime() -> dict:
    """Report runtime readiness (Router, pwsh, GITHUB_TOKEN). No Copilot SDK check."""
    checks = _runtime_checks()
    return {"ok": all(c["ok"] for c in checks.values()), "checks": checks}


# NOTE: /v1/chat/completions is served by routes/v1_compat.py (the full
# implementation: streaming, tools, provider message-sanitization, prompt-cache
# breakpoints, AND observability emission). It is registered before this module
# body runs, so a duplicate handler here would be permanently shadowed — it was
# removed (2026-07-09). Mem0 + every other OpenAI client already resolve to
# v1_compat. Only /v1/embeddings remains below (v1_compat doesn't serve it).


class EmbeddingRequest(BaseModel):
    """The OpenAI-shaped body of ``POST /v1/embeddings``.

    🔴 **Only ``input`` travels.** ``model`` is read and then dropped: the
    door always names ``tier-embed``, and the Router picks the model (D32.7).
    A field this model does not declare is ignored, so ``dimensions``,
    ``encoding_format``, ``user`` and any tenant or member claim never reach
    the Console (R11). The OpenAI SDK sends ``encoding_format`` by default,
    so a refusal of extra fields would break Mem0 and Graphiti.
    """

    model: str = "tier-embed"
    input: str | list[str]

    @field_validator("input")
    @classmethod
    def _bounded(cls, value: str | list[str]) -> str | list[str]:
        """At most :data:`RELAY_MAX_INPUTS` texts, so a large batch costs no hop."""
        from gateway.kb_index.embed import RELAY_MAX_INPUTS

        texts = [value] if isinstance(value, str) else value
        if not texts:
            raise ValueError("input holds no text")
        if len(texts) > RELAY_MAX_INPUTS:
            raise ValueError(f"input holds more than {RELAY_MAX_INPUTS} texts")
        return value


def _embedding_attribution(user: UserContext, build_id: str | None = None) -> dict[str, Any]:
    """Who the call is for: the SESSION's member, and whether it proved it.

    🔴 **The member is ``user.email``, never a body field or a header** (R11).
    It is PROVEN only when ``get_current_user`` bound it as verified in this
    request's run context. That is branch 1a: the internal bearer and the
    address that the proxy verified. A service call (``system:internal``)
    names nobody. On a deployment-key box the Console client then refuses
    locally, and the route answers 502.
    """
    from acb_llm.routed import run_attribution

    found = run_attribution()
    email = (user.email or "").strip()
    member = email if "@" in email else None
    proven = bool(member) and found.get("member") == member and bool(
        found.get("member_proven")
    )
    out: dict[str, Any] = {
        "member": member,
        "member_proven": proven,
        "agent": found.get("agent"),
        "module_slug": found.get("module_slug"),
        "run_id": found.get("run_id"),
    }
    # STU-J3b-2b: ``X-CC-Build`` EXACTLY as sent (as v1_compat `_build_id`
    # does). The Console parses it. Added only with a value.
    if build_id:
        out["build_id"] = build_id
    return out


@app.post("/v1/embeddings", tags=["openai"], response_model=None)
async def embeddings(
    req: EmbeddingRequest,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> Any:
    """OpenAI-compatible embeddings, served by OUR Router (task 3553, 2449 S2).

    The route calls :func:`gateway.kb_index.embed.relay`, which makes the one
    ``embeddings_on_console`` call on ``tier-embed``. The Console meters the
    call. This file builds no vendor client and reads no vendor key.

    * A 200 answers the Console's body: ``data[].embedding``, ``usage`` and
      ``model`` (the tier name).
    * Any other status from the Console is a VERDICT, and it is relayed with
      its status and its body. A 402 stays a 402.
    * No answer (unwired box, a 5xx, 401, 408 or 429, a timeout) is a 502.
      🔴 **There is NO fallback** (D57.7, owner directive 2026-11-16). The
      zero vector that this route used to answer is gone too, because a
      stored zero vector ranks every row the same.

    The app-wide gate (``require_authenticated``) refuses a caller with no
    identity, so the route never runs for an anonymous call.
    """
    from gateway.kb_index.embed import EmbedUnavailable, relay

    texts = [req.input] if isinstance(req.input, str) else list(req.input)
    started = time.monotonic()
    try:
        status, body = await relay(
            texts,
            **_embedding_attribution(user, request.headers.get("x-cc-build")),
        )
    except EmbedUnavailable as exc:
        _log.error(
            "gateway.embeddings_router_unavailable",
            error=str(exc), count=len(texts),
            elapsed_ms=round((time.monotonic() - started) * 1000),
        )
        return JSONResponse(
            status_code=502,
            content={"error": {
                "message": "the AI Router is unavailable",
                "type": "ConsoleRouterUnavailable",
                "code": 502,
            }},
        )
    _log.info(
        "gateway.embeddings_served", status=status, count=len(texts),
        elapsed_ms=round((time.monotonic() - started) * 1000),
    )
    if status != 200:
        # A VERDICT, with its own status. A 402 flattened into a 502 tells a
        # customer the AI is down when they are out of credits.
        return JSONResponse(status_code=status, content=body)
    return body



# ---------- Model list (WS-43o, D84) ----------
# The Copilot SDK model list is gone. The model picker reads the Router tier
# slate through the Control Plane at /api/models/all. This route stays so an
# old caller gets a clear answer and not a 404.

@app.get("/copilot/models", tags=["copilot"])
async def copilot_models() -> dict:
    """Retired (WS-43o). Answers the Router tier slate, never the Copilot SDK."""
    from acb_llm.routed import PICKER_WIRE_IDS

    return {
        "models": [
            {"id": wire, "label": slate, "model_picker_enabled": True}
            for wire, slate in PICKER_WIRE_IDS.items()
        ],
        "source": "router",
        "retired": "Use /api/models/all. The Copilot SDK list is removed.",
    }


# ---------- Pull mode (Phase 0 stub) ----------

class PullRequest(BaseModel):
    query: str
    user_email: str | None = None


class PullResponse(BaseModel):
    answer: str
    citations: list[str] = []
    trace_id: str | None = None


@app.post("/pull", response_model=PullResponse, tags=["pull"])
async def pull(req: PullRequest, _user: UserContext = Depends(get_current_user)) -> PullResponse:
    """Phase-0 pull Q&A: routes through the MAF orchestrator agent."""
    import uuid

    from acb_llm.guardrails import CITATION_RE  # local import to avoid cold-start cost

    trace_id = uuid.uuid4().hex
    # H-438 (task 1127): the session names the member, never the body. The
    # member keys the Mem0 read below. The run doors' own helper drops a
    # signed-in member's claim of another person, and keeps an own claim in
    # any case as the session's address. A service caller keeps its claim.
    # Lazy import, as the router mount does. Fence:
    # tests/unit/test_chat_payload_identity_claims.py.
    from gateway.routes.agent import _drop_identity_claims

    claims: dict[str, str | None] = {"user_email": req.user_email} if req.user_email else {}
    _drop_identity_claims(claims, _user, keep_own=True)
    user_id: str = claims.get("user_email") or getattr(_user, "email", "") or "anonymous"
    _log.info("pull.received", query=req.query, user=user_id, trace_id=trace_id)
    try:
        from orchestrator.agents import build_orchestrator_agent, enrich_instructions_with_memory
        # PZ-25: the org of the server-side UserContext, never of the body.
        agent = build_orchestrator_agent(
            with_history=False,
            organization_id=getattr(_user, "organization_id", None))
        # Inject Mem0 + Graphiti context for this user + query (no-op if disabled)
        enriched = await enrich_instructions_with_memory(agent, user_id, req.query)
        opts = agent.default_options
        if isinstance(opts, dict) and enriched:
            opts["instructions"] = enriched
        async with agent:
            response = await agent.run(req.query)
        text = response.text or ""
    except Exception as exc:
        _log.exception("pull.failed", trace_id=trace_id)
        return PullResponse(
            answer=f"[agent error] {type(exc).__name__}: {exc}", citations=[], trace_id=trace_id
        )
    citations = sorted({m.group(0) for m in CITATION_RE.finditer(text)})
    # No memory write: a pull has no session, so it cannot read a mail mark,
    # and its answer can quote mail (WS-17 EM-G11f3, section 12.3.13.9.1, W5).
    return PullResponse(answer=text, citations=citations, trace_id=trace_id)


# ---------- Sales Pull (WBS 1.5) ----------

@app.post("/pull/sales", response_model=PullResponse, tags=["pull"],
          dependencies=[require_role(UserRole.EXECUTIVE)])
async def pull_sales(req: PullRequest) -> PullResponse:
    """Sales-flavoured pull Q&A: uses customer-360 / quiet-deal context blocks."""
    import uuid

    from acb_llm.guardrails import CITATION_RE

    trace_id = uuid.uuid4().hex
    _log.info("pull.sales.received", query=req.query, user=req.user_email, trace_id=trace_id)
    try:
        from orchestrator.agents import build_orchestrator_agent
        agent = build_orchestrator_agent(with_history=False)
        async with agent:
            response = await agent.run(req.query)
        text = response.text or ""
    except Exception as exc:
        _log.exception("pull.sales.failed", trace_id=trace_id)
        return PullResponse(
            answer=f"[agent error] {type(exc).__name__}: {exc}", citations=[], trace_id=trace_id
        )
    citations = sorted({m.group(0) for m in CITATION_RE.finditer(text)})
    return PullResponse(answer=text, citations=citations, trace_id=trace_id)
