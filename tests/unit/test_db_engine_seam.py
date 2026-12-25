"""BO-10 — one async engine and one pool per process.

The gateway once had twelve module-level ``create_async_engine`` call sites, one
per app package. Their pool ceilings summed to roughly 165 connections from a
single process, against a stock Postgres ``max_connections`` of 100 that
Langfuse, LiteLLM and the ingestion services also draw from — a budget that
could not be spent, only exceeded. They now all resolve through
``acb_common.db``.

This is the ratchet. It is a source-level check on purpose: the failure mode it
guards is a *new* engine being introduced by a new app package, which no runtime
assertion sees until that package is under load in production.

MT-1c — the sync half (``saas_multitenancy.md`` §0.1)
-----------------------------------------------------
The connection inventory in §0.1 found **eight** paths that open a database
connection, and named this file as the reason two of them went unnoticed for
months: *"the seam test only inspects ``create_async_engine``, so this file is
unguarded by it"* (path 4, ``acb_graph/db.py:32``, the **sync**
``create_engine``). Under the pooled tenant boundary (D15) an unguarded
connection path is not a pool-budget problem any more — it is a path that can
open a connection with no ``app.tenant_id`` bound, and RLS decides what a
tenant sees at the connection, not at the query.

So the ratchet now covers both constructors, each with its own allow-list.
§0.1's acceptance criterion 2 is exactly this test. Criterion 3 — raw
``psycopg.connect``, paths 5-7 — is the companion ratchet in
``test_psycopg_seam.py``; it is a separate file because it has a separate
allow-list with separate reasons, and merging them would blur which discipline
an entry was admitted under.

Path 8 (``acb_memory/mem0_client.py``) is caught by **neither** ratchet by
construction: it opens no connection itself, it hands a conninfo string to
Mem0's own pgvector client. §0.1 criterion 4 calls that out as the genuinely
awkward one and owns it separately. A source-level ratchet cannot see a
connection opened inside a third-party library.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from functools import cache
from pathlib import Path

import pytest

from tests.unit._word_check import may_hold

_REPO = Path(__file__).resolve().parents[2]

#: Every file allowed to call ``create_async_engine``, and why.
#:
#: To add an entry you must have a reason that survives the question "why can
#: this not use the shared pool?". The two accepted reasons so far:
#:
#:   * it IS the shared pool, or
#:   * it is a short-lived engine in a separate, non-gateway process that
#:     disposes it when the run ends — a background job's engine has a
#:     different lifetime from a request handler's and must not outlive it in
#:     the shared pool.
#:
#: ⚠️ ``email_ingestion/scheduler.py`` LEFT this list on 2026-10-01 (WS-17
#: EM-T1b-1). Its entry said "separate process", and that was false: the
#: gateway lifespan starts the scheduler (``gateway/main.py``), so its three
#: private engines ran in the gateway process and bound no tenant. Every
#: scheduler session now comes from ``acb_common.db``.
_ALLOWED: dict[str, str] = {
    "packages/acb_common/acb_common/db.py": "the shared seam itself",
    "apps/services/email_ingestion/email_ingestion/inbound.py":
        "separate process; per-call engine, disposed in a finally block",
}

#: Every file allowed to call the **sync** ``create_engine``, and why.
#:
#: Kept separate from ``_ALLOWED`` above rather than merged into it: the two
#: calls are admitted on different grounds. An entry above answers "why can this
#: not use the shared async pool?"; an entry here answers "why does this need a
#: synchronous engine at all?", and — since MT-1c — "which tenant does it bind?".
#: One list would let an entry inherit a reason it was never granted.
_ALLOWED_SYNC: dict[str, str] = {
    "packages/acb_graph/acb_graph/db.py":
        "the entity-graph sync engine — connection path 4 in "
        "saas_multitenancy.md §0.1; carries tenant data and MUST bind a tenant "
        "under MT-1c. It now HAS that seam: `tenant_session(organization_id)`, "
        "the sync twin of `acb_common.db.tenant_session`, runs the identical "
        "`set_config('app.tenant_id', :tenant, true)` and raises the shared "
        "`TenantUnbound` (WS-29, seam added dark — no call site converted yet; "
        "`get_session()` stays for RLS-exempt/discovery reads until later "
        "slices convert specific callers). Fence: "
        "tests/unit/test_acb_graph_tenant_seam.py",
    "apps/services/customer_console/customer_console/db.py":
        "WS-31 CP-1 — the CONTROL PLANE's own database, a DIFFERENT database on "
        "a different plane (saas_multitenancy.md §0.9.2), not the tenant one. "
        "It binds NO tenant, deliberately and by design: this plane is "
        "cross-tenant because it answers 'how many customers do we have and "
        "what do they owe us', which is the exact question RLS exists to make "
        "unanswerable. Routing it through acb_common's seam would either bind a "
        "tenant (returning one customer where the operator asked for all) or "
        "bind none (returning nothing). It holds NO tenant business data — no "
        "mail, no CRM rows, no documents — so isolation here is a network and "
        "credential boundary, not a row predicate. Its DSN is a separate "
        "variable (CUSTOMER_CONSOLE_DATABASE_URL) with no default, so it cannot "
        "silently fall back to the tenant database. See "
        "specs/customer_console.md §3 and the module docstring.",
}


def _python_files() -> list[Path]:
    roots = [_REPO / "apps", _REPO / "packages"]
    out: list[Path] = []
    for root in roots:
        out.extend(
            p for p in root.rglob("*.py")
            if "__pycache__" not in p.parts and ".venv" not in p.parts
        )
    return out


@cache
def _called_names(path: Path) -> frozenset[str]:
    """Every name the file CALLS, as bare identifiers.

    Parsed rather than grepped: several of these modules mention the engine
    constructors in prose explaining that they do not call them
    (``acb_skills/history_tools.py`` names the sync ``create_engine`` in its
    module docstring while calling nothing), and a substring match would read
    the documentation as a violation.

    Attribute calls collapse to their final segment, so ``sa.create_engine(...)``
    counts the same as an imported ``create_engine(...)`` — the ratchet is about
    a connection being opened, not about how the symbol was spelled.

    Cached because the tree is walked once per constructor and the file set is
    the same both times.
    """
    # utf-8-sig: at least one module in the tree carries a BOM, and a leading
    # ﻿ is a syntax error to ast.parse.
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            names.add(func.id)
        elif isinstance(func, ast.Attribute):
            names.add(func.attr)
    return frozenset(names)


@cache
def _called_engine_names(path: Path) -> frozenset[str]:
    """:func:`_called_names`, with no parse of a file that names no constructor."""
    text = path.read_text(encoding="utf-8-sig")
    if not may_hold(text, ("create_async_engine", "create_engine")):
        return frozenset()
    return _called_names(path)


def _calls_create_async_engine(path: Path) -> bool:
    return "create_async_engine" in _called_engine_names(path)


def _calls_create_engine(path: Path) -> bool:
    """True if the file CALLS the **sync** ``create_engine``.

    Exact-match on the identifier, so ``create_async_engine`` — a different
    name, checked by its own allow-list above — never lands here.
    """
    return "create_engine" in _called_engine_names(path)


def test_no_new_async_engines() -> None:
    offenders = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if _calls_create_async_engine(p)
    )
    unexpected = [p for p in offenders if p not in _ALLOWED]
    assert not unexpected, (
        "New create_async_engine() call site(s):\n  "
        + "\n  ".join(unexpected)
        + "\n\nUse acb_common.db (get_db / get_session_factory) — one engine and "
          "one pool per process. If this engine genuinely needs its own "
          "lifetime, add it to _ALLOWED in this test with the reason."
    )


def test_allowlist_has_no_stale_entries() -> None:
    """A file that stopped creating engines must leave the allowlist.

    Otherwise the list silently grows into permission for anything, and the
    next reader cannot tell which entries are still load-bearing.
    """
    offenders = {
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if _calls_create_async_engine(p)
    }
    stale = sorted(set(_ALLOWED) - offenders)
    assert not stale, f"Allowlist entries that no longer create an engine: {stale}"


def test_no_new_sync_engines() -> None:
    """MT-1c, ``saas_multitenancy.md`` §0.1 criterion 2.

    A sync ``create_engine`` is as much a connection path as an async one, and
    RLS binds ``app.tenant_id`` per connection. A new unlisted one is a path
    that reaches tenant rows with nothing bound.
    """
    offenders = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if _calls_create_engine(p)
    )
    unexpected = [p for p in offenders if p not in _ALLOWED_SYNC]
    assert not unexpected, (
        "New sync create_engine() call site(s):\n  "
        + "\n  ".join(unexpected)
        + "\n\nPrefer acb_common.db (get_db / get_session_factory) — one engine "
          "and one pool per process. If this engine genuinely must be "
          "synchronous, add it to _ALLOWED_SYNC in this test with the reason, "
          "and state how it binds a tenant (saas_multitenancy.md §0.1)."
    )


def test_sync_allowlist_has_no_stale_entries() -> None:
    """Same discipline as the async list: an entry that stopped calling leaves.

    Stated separately rather than folded into the async check so a stale sync
    entry names itself in the failure instead of arriving in a mixed list.
    """
    offenders = {
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if _calls_create_engine(p)
    }
    stale = sorted(set(_ALLOWED_SYNC) - offenders)
    assert not stale, (
        f"Sync allowlist entries that no longer create an engine: {stale}"
    )


def test_gateway_makes_no_engine_of_its_own() -> None:
    """The gateway process holds exactly one pool.

    Narrower than the repo-wide check above and worth stating separately: the
    gateway is where the twelve pools were, and it is the process where a second
    one is most expensive — it also runs ``acb_auth.access``, which resolves
    permissions from Postgres on the request path.

    Covers the sync constructor too since MT-1c: a synchronous engine in the
    gateway is a second pool AND a second connection path to bind, and it would
    block the event loop besides.
    """
    gateway = _REPO / "apps" / "services" / "gateway"
    offenders = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in gateway.rglob("*.py")
        if "__pycache__" not in p.parts
        and (_calls_create_async_engine(p) or _calls_create_engine(p))
    )
    assert offenders == []


@pytest.mark.parametrize(
    "module_path",
    [
        "gateway.db",
        "gateway.routes.admin._common",
        "gateway.routes.apps._common",
        "gateway.routes.crm.core",
        "gateway.routes.email.core",
        "gateway.routes.notes.core",
        "gateway.routes.people.core",
        "gateway.routes.projects.core",
        "gateway.routes.tasks.core",
        "gateway.routes.whatsapp.core",
        "gateway.routes.workflows.core",
    ],
)
def test_route_packages_resolve_to_the_shared_factory(module_path: str) -> None:
    """Each converted package's DB entry point IS the shared one.

    The source check above proves no package *builds* an engine; this proves
    each one *reaches* the shared pool. Both are needed — a package could stop
    calling ``create_async_engine`` and still point at some other factory.

    Packages expose the seam under whichever names they historically used
    (``get_db`` in ``admin``, ``_get_db`` elsewhere, some also re-exporting the
    factory), so every seam name the module has must resolve to the shared one
    and at least one must be present.
    """
    import importlib

    from acb_common import db as shared

    mod = importlib.import_module(module_path)
    expected = {
        "get_session_factory": shared.get_session_factory,
        "_get_session_factory": shared.get_session_factory,
        "get_db": shared.get_db,
        "_get_db": shared.get_db,
        # H2 (MT-1c): a converted package drops `_get_db` for the tenant-bound
        # context manager — which must still BE the shared seam, not a wrapper
        # with its own pool or its own GUC discipline.
        "tenant_session": shared.tenant_session,
        "_tenant_session": shared.tenant_session,
    }
    found = [n for n in expected if hasattr(mod, n)]
    assert found, f"{module_path} exposes no DB seam name at all"
    for name in found:
        # email.core keeps a thin wrapper to preserve its `request_id` param —
        # what matters is that nothing shadows the seam with another pool.
        if module_path == "gateway.routes.email.core" and name == "_get_db":
            continue
        assert getattr(mod, name) is expected[name], (
            f"{module_path}.{name} does not resolve to acb_common.db.{name.lstrip('_')}"
        )


def test_acb_auth_shares_the_pool() -> None:
    """Access resolution runs in the gateway process and must not add a pool."""
    from acb_auth import access
    from acb_common import db as shared

    assert access._get_session_factory is shared.get_session_factory


# ── H2 ratchet — get_db() call sites only go DOWN ───────────────────────────
#
# `saas_multitenancy_handover.md` H2: every `await get_db()` is a session that
# will read ZERO rows once the RLS phase-4 policies apply, so the workstream's
# done-when is "the grep returns 0". Converting 500+ sites takes many PRs;
# this pair of tests is what stops the number creeping back up in between.

_GET_DB_CALL = re.compile(r"await _?get_db\(\)")

#: Sites that are ALLOWED to stay on the unbound seam, each with the reason.
#: An entry here is a decision, not a grandfathering — H4 owns retiring them.
#:
#: ⚠️ `routes/projects/agent_dispatch.py` LEFT this list on 2026-08-10 (WS-27aa
#: done-when 5). It was not converted to the ambient `tenant_session()` — that
#: would have been the inheritance H4 forbids. `pm.task.assigned` now carries
#: the task's own `organization_id`, stamped by `set_assignees` inside the
#: request's bound session, and every session in the sink is
#: `tenant_session(that_org)`. The file needs no exemption because it has no
#: unbound site left, which is what `test_converted_packages_stay_converted`
#: now enforces for it.
#:
#: ⚠️ `routes/crm/auto_lead.py` and `routes/crm/broker_handlers.py` LEFT this
#: list on 2026-10-11 (WS-53 CRM-T3, `crm_platform.md` §4.3). The auto-lead
#: step opens `tenant_session(org)` with the tenant the email hook bound, and
#: the broker handler with the tenant the `approve` call bound. With none
#: bound, each opens no session. `test_crm_sync_tenancy.py` is the fence.
H2_EXEMPT_FILES: dict[str, str] = {
    "apps/services/gateway/gateway/routes/crm/sync_zoho.py":
        "unreachable until CRM-Z5: the sync loop starts no task and "
        "`POST /crm/sync/zoho` answers 409 (WS-53 CRM-T3). The old engine's "
        "one unbound session stays for CRM-Z5 to rebuild per tenant",
}

#: The route packages H2 has converted to ZERO unbound sites (modulo the
#: named H2_EXEMPT_FILES): every session in them is acquired through
#: `tenant_session`. Packages with a non-zero pinned remainder (whatsapp,
#: apps) have their own exact-count tests below instead.
H2_CONVERTED_PACKAGES: tuple[str, ...] = (
    "apps/services/gateway/gateway/routes/projects/",
    "apps/services/gateway/gateway/routes/crm/",
    "apps/services/gateway/gateway/routes/people/",
    "apps/services/gateway/gateway/routes/admin/",
)

#: routes/whatsapp's allowed remainder (H2 slice, 2026-08-10): file → site
#: count. This package is ingestion-heavy, so unlike projects it cannot pin at
#: zero — these are service-identity entry points (Meta webhook / the Go
#: bridge's shared-secret pushes: `system:internal` and signature-authed
#: callers bind NO tenant, so `tenant_session()` there would 500 every inbound
#: batch) and background consumers (post-sync hooks, the enrichment loop, the
#: Action Broker broadcast handler). H4/H6 owns threading an explicit tenant
#: through each; every site carries the matching `# H4`/`# H4/H6` marker.
#:
#: WS-20 WA-C1 (2026-10-06) took the two post-sync hooks off the list:
#: `intent.py` and `replyzero.py` open `_tenant_session()`, and the Meta
#: webhook POST binds the account's tenant before it fires them.
#: `webhook.py` keeps 2: the POST's tenant-DISCOVERY reads `_resolve_account`
#: and `_resolve_waba`, which read only through the SECURITY DEFINER resolvers
#: (H2_TENANT_DISCOVERY_SITES below). The GET verify fallback left (task 4637).
H2_WHATSAPP_EXEMPT_SITES: dict[str, int] = {
    # Task 4637: 2, after the GET verify fallback left. The two are the
    # tenant-discovery reads (H2_TENANT_DISCOVERY_SITES below).
    "apps/services/gateway/gateway/routes/whatsapp/transport/webhook.py": 2,
    "apps/services/gateway/gateway/routes/whatsapp/scheduler.py": 2,
    "apps/services/gateway/gateway/routes/whatsapp/automation/transcription.py": 1,
    "apps/services/gateway/gateway/routes/whatsapp/automation/groups.py": 1,
    # WS-WB WB-1a: the tenant-discovery read of the `wa_event` retention
    # sweep (H2_TENANT_DISCOVERY_SITES below).
    "apps/services/gateway/gateway/routes/whatsapp/org_events.py": 1,
}

#: The unconverted remainder OUTSIDE routes/projects at the time the Projects
#: slice landed (2026-08-10). Lower it as packages convert; never raise it.
#: 494 → 433: routes/notes converted (61 handler sites → `_tenant_session`;
#: 33 remain there — background pipeline/poller/copilot-task sites and the
#: meeting-bot worker's service-identity paths, each marked `# H4` in place).
#: 433 → 395: routes/whatsapp's 38 request-handler sites (2026-08-10; its
#: 14 B/C leftovers are pinned file-by-file by the whatsapp remainder test).
#: 395 → 297: routes/email's 98 request-handler sites (2026-08-10); its 27
#: leftovers are B/C-class (webhook, OAuth callback, scheduler hooks,
#: BackgroundTask jobs), each with a per-site H4/H6 marker naming its tenant.
#: 297 → 224: routes/tasks' 73 request-handler sites (2026-08-10); its 6
#: leftovers are background consumers (broker_handlers, scheduler, calendar's
#: rollover sweep), each with an H4 comment naming why ambient inheritance is
#: forbidden for them.
#: 224 → 198: routes/workflows' 26 member-facing sites (2026-08-10); its
#: 17 leftovers are the engine/scheduler/dual-use run lifecycle (C) and
#: the hook-token trigger route (B), each marked in place.
#: 198 → 166: routes/apps' 32 member-facing sites (2026-08-10); its 6
#: leftovers are pinned by H2_APPS_EXEMPT_SITES below.
#: 166 → 111: routes/crm (28) + routes/people (4) + routes/admin (23)
#: (2026-08-10); crm's 3 leaves are named in H2_EXEMPT_FILES and still
#: count here.
#: 111 → 108: WS-29 H4 tasks/calendar (2026-08-22) — the 5 scheduler + rollover
#: background sites moved from unbound `get_db()` to `tenant_session(org)`
#: (`_run_one_cycle`, `_read_interval`, `_rollover_one_user` bound single-org;
#: `start_background_sync`/`_enabled_accounts_by_org` + `_run_rollover_sweep`
#: became per-org sweeps that KEEP ONE unbound `get_db()` each for the
#: RLS-EXEMPT `organization` enumeration). routes/tasks' remaining 3 unbound
#: sites are those two exempt enumerations + broker_handlers.py (a separate PR,
#: dormant unless ACTION_BROKER_ENFORCE).
#: 108 → 106: S8 PR 1 (2026-09-23) deleted `scheduler.py` and
#: `broker_handlers.py`. routes/tasks keeps ONE unbound site: the rollover
#: sweep's exempt `organization` enumeration in `calendar.py`.
#: 106 → 103: WS-17 EM-T1a (2026-10-01). The email OAuth callback, the Graph
#: webhook and `_ensure_subscription` moved to `tenant_session(org)`, with the
#: org from the signed state, the signed `notificationUrl` and
#: `current_tenant()`. routes/email/transport has no unbound site left.
#: 103 → 102: WS-17 EM-T1b-1 (2026-10-01). `auto_run_rules_for_account` and
#: `learn_label_changes` in routes/email/scheduler_hooks.py moved to
#: `tenant_session()` (-2). `email_ingestion/scheduler.py` gained ONE unbound
#: `get_db()`, the RLS-EXEMPT `organization` enumeration of the startup sweep
#: (+1). Its private engines never counted here.
#: 102 → 92: WS-17 EM-T1b-2 (2026-10-01). The ten automation jobs that the
#: sync pipeline reaches moved to `tenant_session()` with the ambient tenant,
#: in phases with no `commit()`: `_run_rules_job`, `sweep_uncategorized`,
#: `_categorize_senders_job`, `_maybe_auto_archive`,
#: `_bulk_reconcile_provider`, `_maybe_classify_threads`,
#: `_mark_thread_replied`, `apply_thread_status_correction`,
#: `_maybe_send_digest` and `_maybe_send_follow_up_reminders` (-10).
#: `test_email_automation_tenancy.py` fences the ten by name.
#: 92 → 80: WS-17 EM-T4a-0 (2026-10-02). The ten jobs that a request starts
#: moved their 12 sites to `tenant_session()` with the ambient tenant of the
#: request, in phases with no `commit()`: `_cleanup_thread_drafts`,
#: `_learn_from_sent`, `_compose_assist_run`, `_backfill_and_clean_job` (2),
#: `_build_voice_profile_job`, `_reconcile_labels_bg`,
#: `_reclassify_reply_zero_job` (2), `_create_block_filter`,
#: `_remove_block_filter` and `_process_past_emails_job` (-12). routes/email
#: keeps only the discovery read of `mailbox_owner`, which
#: `test_email_request_jobs_tenancy.py` pins.
#: 80 → 77: WS-20 WA-C1 (2026-10-06). The two WhatsApp post-sync hooks
#: `classify_chats` and `process_new_messages` moved to `_tenant_session()`
#: (-2). The webhook's `_resolve_account` became a tenant-discovery entry
#: (-1). `test_whatsapp_webhook_under_rls.py` fences the path under FORCE RLS.
#: 77 → 75: WS-53 CRM-T3 (2026-10-11). `routes/crm/auto_lead.py` and
#: `routes/crm/broker_handlers.py` moved their one site each to
#: `tenant_session(org)` (-2). `sync_zoho.py` keeps its site until CRM-Z5.
#: 75 → 70: F13 agent tools (2026-10-15). In routes/workflows/service.py,
#: `list_published_workflows`, `run_published_workflow` and `run_summary`
#: moved to `_tenant_session(org)` with the org of the agent run (-3).
#: `start_run`, `_finish_run` and `_hold_at_gate` share one `_run_session`,
#: which keeps ONE unbound site for a run with no org (-2).
#: `test_workflows_tool_rls_r8.py` fences the path under FORCE RLS.
#: 70 → 69: the same PR, review round 1. `resume_run` moved to
#: `_run_session(org)`, and the approval handler passes the approver's org.
#: 69 → 67: H-328 part (a) (2026-11-02). In routes/workflows/service.py, the
#: module read and `_pm_task_updater` moved to `_run_session(org)` with the
#: run's org (-2). `_resolve_workflow_organization` stays counted until no
#: caller remains. `test_workflows_lifecycle_rls_r8.py` fences the path
#: under FORCE RLS.
#: 67 → 62: H-328 part (b) (2026-11-03). In routes/workflows, the two scans
#: in `scheduler.py` (-2), `record_skipped_run` (-1) and
#: `evaluate_automation_health` (-1) moved to `_tenant_session(org)` or
#: `_run_session(org)`, and `reconcile_orphaned_runs` no longer opens a
#: session of its own (-1). The one new unbound read is
#: `service._organization_ids`, a tenant-discovery site that is not counted
#: here (+1 in H2_TENANT_DISCOVERY_SITES). Measured drop: 5.
#: 62 → 58: H-328 part (c) (2026-11-12). The base measured 60 already: two
#: sites left in earlier work, and no PR banked them. In routes/workflows,
#: the hook door (`hooks.workflow_hook`) and the event door
#: (`triggers.dispatch_event`) moved their read to `_tenant_session(org)`
#: (-2). The hook door finds the org through `service._organization_ids`,
#: which is already a discovery site, so it adds no new one. Measured: 58.
#: `test_workflows_triggers_r8.py` fences both doors under FORCE RLS.
#: 58 → 55: H2 (task 566, 2026-11-22). `routes/agent_skills.py` held three
#: unbound sites (a helper and two request handlers). The handlers run in a
#: member's request, so they now open the ambient `tenant_session()`. The
#: file has no `get_db()` left. `test_agent_skills_per_org_r8.py` fences it
#: under FORCE RLS with two orgs.
#: 55 → 48: task 3966 (2026-11-27). In routes/notes, `meeting_bot` keeps one
#: unbound site in `_bot_session` for the poller, and the 5 inline sites of
#: `_refresh_bot` and `_ingest_recording` go through it (-5). `dispatch`
#: keeps one in `_dispatch_session` for `auto_dispatch`, and the sites of
#: `_dispatch_document`, `_mark` and the task write go through it (-2). A
#: member request passes `bound=True` and opens `tenant_session()`.
#: `test_notes_meeting_owner_r8.py` fences the request paths under FORCE RLS.
#: 48 → 33: task 4778 slice B1 (2026-12-01). The base measured 47 already. The
#: spawned notes jobs bind the tenant of the meeting at their entry through
#: `live.job_meeting_org`, and their sessions moved to `_tenant_session()`:
#: `pipeline` (-3), `summaries` (-5), `speaker_id` (-2), `live_speakers`
#: (-1), `live_session` (-1) and `meeting_bot` (-2). `dispatch` and
#: `settings` keep theirs for slice B2. `test_notes_jobs_bound_r8.py` fences
#: the jobs under FORCE RLS.
#: 33 → 32: task 4778 slice B2 (2026-12-02). `auto_dispatch` binds the tenant
#: of the meeting and opens `_tenant_session()` (-1). It passes `bound=True`,
#: so no production caller takes the unbound path of `_dispatch_session`.
#: `settings.load` keeps its site for `load_for_meeting`. Fence:
#: `test_notes_auto_dispatch_flag_r8.py`.
#: 32 → 31: task 4778 slice C (2026-12-02). `copilot._read_start` binds the
#: tenant of the meeting and reads in one `_tenant_session()`. The private
#: `copilot._deep_context` takes that session and lost its unbound site
#: (-1). `copilot_agenda.get_agenda`, `copilot_context._local_context` and
#: `settings.load_for_meeting` keep their branch for a call with no `db`.
#: Fence: `test_notes_copilot_bound_r8.py`.
#: 31 → 30: task 4778 slice D (task 4956, 2026-12-03). `copilot._persist`
#: binds the tenant of the meeting and writes in one `_tenant_session()`
#: (-1). `copilot.py` has no `get_db()` left.
#: Fence: `test_notes_copilot_persist_bound_r8.py`.
#: 30 → 27: task 3886 (2026-12-11). `settings.load` and
#: `settings.load_for_meeting` take a required bound `db` and lost their
#: unbound branch (-2). `copilot_agenda.instructions_for_meeting` had no
#: caller and is gone (-1). Fence: `test_notes_copilot_bound_r8.py`.
#: 27 → 16: task 566 S1 (2026-12-24). The four app action sites and the publish
#: approval in routes/apps moved to `tenant_session(<bound org>)` (-5). The count
#: was 21 and not 27, so six new sites could pass. This figure is exact.
#: 16 → 11: task 566 S0 (2026-12-24). Task 6760 moved the broadcast handler
#: (-1). Four reads of the tenant catalog are discovery sites (-4). The number
#: is gone: ``H2_OPEN_SITES`` names each site, so a new one cannot take the
#: place of an old one.
H2_OPEN_SITES: dict[tuple[str, str], str] = {
    ("apps/services/gateway/gateway/routes/notes/copilot_context.py", "_local_context"):
        "S5: the branch for a call with no `db`. No production caller takes it",
    ("apps/services/gateway/gateway/routes/notes/copilot_agenda.py", "get_agenda"):
        "S5: the branch for a call with no `db`. No production caller takes it",
    ("apps/services/gateway/gateway/routes/notes/dispatch.py", "_dispatch_session"):
        "S5: the `bound=False` path. No production caller takes it",
    ("apps/services/gateway/gateway/routes/notes/live.py", "live_wanted"):
        "S5: the branch for a call with no `db`. No route takes it",
    ("apps/services/gateway/gateway/routes/workflows/service.py", "_resolve_workflow_organization"):
        "S4: the tenant of a run that carries no organization. Each door "
        "passes one since H-328 part (c)",
    ("apps/services/gateway/gateway/routes/workflows/service.py", "_run_session"):
        "S4: the session of a run with no organization. No door reaches it "
        "since H-328 part (c)",
    ("apps/services/gateway/gateway/routes/whatsapp/scheduler.py", "_live_account_ids"):
        "S3: the enrichment loop, off while `WHATSAPP_ENRICHMENT` is off. It "
        "must go per organization before that flag goes on",
    ("apps/services/gateway/gateway/routes/whatsapp/scheduler.py", "_embed_account"):
        "S3: the enrichment loop, as `_live_account_ids`",
    ("apps/services/gateway/gateway/routes/whatsapp/automation/transcription.py", "transcribe_pending"):
        "S3: the enrichment loop, as `_live_account_ids`",
    ("apps/services/gateway/gateway/routes/whatsapp/automation/groups.py", "summarize_stale_groups"):
        "S3: the enrichment loop, as `_live_account_ids`",
    ("apps/services/gateway/gateway/routes/crm/sync_zoho.py", "_run_cycle_locked"):
        "the old Zoho engine. No loop and no route starts it. CRM-Z11 deletes it",
}
H2_BASELINE_ELSEWHERE = len(H2_OPEN_SITES)

#: routes/apps holds no unbound site since task 566 S1 (2026-12-24). The app
#: actions and the publish approval take the bound tenant. Fence:
#: ``test_app_actions_bound_r8.py``. Never add an entry here.
H2_APPS_EXEMPT_SITES: dict[str, int] = {}


def _get_db_sites() -> dict[str, int]:
    out: dict[str, int] = {}
    for base in ("apps", "packages"):
        for path in (_REPO / base).rglob("*.py"):
            n = len(_GET_DB_CALL.findall(path.read_text(encoding="utf-8")))
            if n:
                out[str(path.relative_to(_REPO)).replace("\\", "/")] = n
    return out


@pytest.mark.parametrize("package", H2_CONVERTED_PACKAGES)
def test_converted_packages_stay_converted(package: str) -> None:
    """A converted package acquires sessions ONLY through `tenant_session`.

    A new `get_db()` here is a handler whose queries will silently return
    nothing under RLS — the fail-closed symptom H2's runbook warns about.
    Only the named H2_EXEMPT_FILES may stay on the unbound seam.
    """
    sites = _get_db_sites()
    offenders = {
        f: n for f, n in sites.items()
        if f.startswith(package) and f not in H2_EXEMPT_FILES
    }
    assert offenders == {}, (
        f"unbound get_db() in converted package: {offenders} — use "
        f"`async with _tenant_session() as db:` (the package's central "
        f"module) instead"
    )


def test_routes_whatsapp_holds_at_its_named_remainder() -> None:
    """The WhatsApp package's unbound sites are EXACTLY the named exemptions.

    Two failure modes, both caught: a new `get_db()` handler (would silently
    read nothing under RLS — convert it to `_tenant_session`), and a site
    LEAVING the list (progress — bank it by shrinking the dict, so the
    remainder can only ratchet down).
    """
    sites = {
        f: n for f, n in _get_db_sites().items()
        if f.startswith("apps/services/gateway/gateway/routes/whatsapp/")
    }
    assert sites == H2_WHATSAPP_EXEMPT_SITES, (
        "routes/whatsapp unbound get_db() sites drifted from the named "
        f"remainder.\n  measured: {sites}\n  pinned:   "
        f"{H2_WHATSAPP_EXEMPT_SITES}\nA NEW site must use `async with "
        "_tenant_session() as db:` (core.py); a RETIRED site must leave "
        "H2_WHATSAPP_EXEMPT_SITES in this test."
    )


def test_routes_apps_is_converted_and_stays_converted() -> None:
    """The Custom Apps package acquires sessions through `tenant_session`,
    with no exception since task 566 S1 — pinned by EXACT count.

    A count above an entry (or a new file) is a handler whose queries will
    silently return nothing under RLS; a count below it is banked progress
    that must lower the entry, or the headroom becomes new-debt budget.
    """
    sites = {
        f: n for f, n in _get_db_sites().items()
        if f.startswith("apps/services/gateway/gateway/routes/apps/")
    }
    assert sites == H2_APPS_EXEMPT_SITES, (
        f"routes/apps unbound get_db() sites {sites} != the named exemptions "
        f"{H2_APPS_EXEMPT_SITES} — new sites must use "
        f"`async with _tenant_session() as db:` (_common.py); a retired "
        f"exemption must shrink H2_APPS_EXEMPT_SITES in this test"
    )


def test_h2_exempt_files_still_use_the_unbound_seam() -> None:
    """An exemption that stopped calling `get_db()` leaves the list.

    Same discipline as the engine allow-lists above: a stale entry is silent
    permission for a regression nobody decided on.
    """
    sites = _get_db_sites()
    stale = sorted(f for f in H2_EXEMPT_FILES if f not in sites)
    assert stale == [], f"H2 exemptions with no get_db() call left: {stale}"


#: Cross-file edges from an H4-exempt (background/service) file into a
#: converted function that opens `_tenant_session()`. ⚠️ **Every entry here is
#: a reviewed decision that the callee is safe WITHOUT an ambient request
#: binding** — because the caller binds an explicit tenant around the call, or
#: the callee takes one. An UNLISTED edge is the auto-lead defect class: the
#: exempt file runs with no tenant bound, the converted callee raises
#: `TenantUnbound` at runtime, and no file-scoped ratchet or hermetic fake can
#: see it (the fakes yield unconditionally). Found by the H2 adversarial
#: review — the exemption markers are file-scoped, but the call graph is not.
#:
#: The one entry, `auto_lead.py` → `create_record`, left on 2026-10-11 with
#: its file (WS-53 CRM-T3). The auto-lead step is no longer an exempt file,
#: so the edge is no longer an exempt edge.
H2_EXEMPT_CALL_EDGES: dict[tuple[str, str], str] = {}


def _h4_files() -> set[str]:
    return (
        set(H2_EXEMPT_FILES)
        | set(H2_WHATSAPP_EXEMPT_SITES)
        | set(H2_APPS_EXEMPT_SITES)
    )


def _tenant_session_functions(module_rel: str) -> frozenset[str]:
    """Names of functions in *module_rel* whose body CALLS `tenant_session`.

    AST calls, not source text — an H4 marker comment that merely *mentions*
    tenant_session must not read as an opener (first version's false positive:
    the old `record_app_audit`'s own exemption comment).
    """
    path = _REPO / module_rel
    if not path.exists():
        return frozenset()
    src = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(src, filename=str(path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call):
                fn = inner.func
                name = fn.id if isinstance(fn, ast.Name) else (
                    fn.attr if isinstance(fn, ast.Attribute) else ""
                )
                if name.endswith("tenant_session"):
                    out.add(node.name)
                    break
    return frozenset(out)


def test_exempt_files_do_not_reach_converted_sessions_unreviewed() -> None:
    """No H4-exempt file may CALL into a `_tenant_session`-opening function
    without a reviewed edge in H2_EXEMPT_CALL_EDGES.

    The failure this catches is invisible to everything else in this file: the
    exempt caller has no bound tenant, the converted callee raises
    `TenantUnbound` on the background path, and the hermetic fakes (which
    yield unconditionally) stay green. Auto-lead died exactly this way.
    """
    offenders: list[str] = []
    for rel in sorted(_h4_files()):
        path = _REPO / rel
        src = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(src, filename=str(path))
        # name -> defining module (repo-relative) for names imported from
        # gateway route packages
        imported: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and \
                    node.module.startswith("gateway.routes."):
                mod_rel = (
                    "apps/services/gateway/"
                    + node.module.replace(".", "/") + ".py"
                )
                for alias in node.names:
                    imported[alias.asname or alias.name] = mod_rel
        if not imported:
            continue
        called = _called_names(path)
        for name, mod_rel in sorted(imported.items()):
            if name not in called:
                continue
            if name in _tenant_session_functions(mod_rel) and \
                    (rel, name) not in H2_EXEMPT_CALL_EDGES:
                offenders.append(
                    f"{rel} calls {name}() from {mod_rel}, which opens a "
                    f"tenant session — the exempt caller has NO bound tenant"
                )
    assert offenders == [], (
        "unreviewed exempt→converted call edges (TenantUnbound at runtime "
        "on the background path):\n  " + "\n  ".join(offenders)
        + "\n\nEither bind an explicit tenant around the call (H4 shape) and "
          "add the reviewed edge to H2_EXEMPT_CALL_EDGES, or un-convert the "
          "callee."
    )


def test_exempt_call_edge_allowlist_has_no_stale_entries() -> None:
    for (rel, name), _reason in H2_EXEMPT_CALL_EDGES.items():
        assert rel in _h4_files(), f"{rel} is no longer an H4-exempt file"
        src = (_REPO / rel).read_text(encoding="utf-8-sig")
        assert name in _called_names(_REPO / rel), (
            f"{rel} no longer calls {name}() — remove the stale edge"
        )
        assert "bind_tenant(" in src, (
            f"{rel} holds a reviewed edge but no longer binds an explicit "
            f"tenant anywhere — the edge's justification is gone"
        )


#: TENANT-DISCOVERY reads: an unbound `get_db()` whose whole job is to decide
#: WHICH member, and so which organization, a background job acts for. It
#: cannot run inside `tenant_session(org)`, because the org is its answer.
#: Keyed on (file, function), and each function must hold EXACTLY ONE site,
#: so a second query cannot hide behind the entry. These sites are NOT
#: counted against H2_BASELINE_ELSEWHERE.
#:
#: ⚠️ **Each read returns ZERO rows once FORCE RLS covers its table**, the
#: same limit every H4 resolver has (`_workflow_organization`). Each
#: function fails CLOSED on that: it returns
#: `None`, the job runs memberless, and the deployment key's Router refuses
#: it with a 400. It never bills a guessed member. H-152 records the move to
#: an RLS-EXEMPT read before FORCE RLS lands on these tables.
H2_TENANT_DISCOVERY_SITES: dict[tuple[str, str], str] = {
    ("apps/services/email_ingestion/email_ingestion/scheduler.py",
     "_list_organizations"):
        "which organizations the mail scheduler sweeps. It lists the "
        "RLS-EXEMPT `organization` table, and each sweep binds one of them",
    ("apps/services/gateway/gateway/routes/tasks/calendar.py",
     "_run_rollover_sweep"):
        "which organizations the day rollover sweeps. It lists the RLS-EXEMPT "
        "`organization` table, and each later read binds one of them",
    ("packages/acb_auth/acb_auth/agent_operator.py", "read_first_party"):
        "is this organization the operator? It reads `first_party` of the "
        "RLS-EXEMPT `organization` table by id, and no tenant row",
    ("packages/acb_common/acb_common/placement.py", "resolve_placement"):
        "which database holds this organization? It reads the RLS-EXEMPT "
        "`tenant_placement`, so it runs before a tenant session can open",
    ("apps/services/gateway/gateway/routes/workflows/service.py",
     "_workflow_billing_member"):
        "H-152: who pays for a workflow's model calls — the workflow owner, "
        "or a verified clicker in the owner's organization. The member picks "
        "the organization the Router bills, so this read decides the tenant",
    ("apps/services/gateway/gateway/routes/email/scheduler_hooks.py",
     "mailbox_owner"):
        "H-152: who pays for a mailbox job's model calls — the "
        "email_accounts owner. The member picks the organization the Router "
        "bills, so this read decides the tenant. Since EM-T1b-1 the read runs "
        "in `tenant_session()` when a tenant is bound, and this one unbound "
        "site serves only the case with no tenant",
    ("apps/services/gateway/gateway/routes/whatsapp/transport/webhook.py",
     "_resolve_account"):
        "WS-20 WA-C1: which tenant owns the Meta number of a webhook batch. "
        "The org is the answer, so the read cannot run bound. Unlike the "
        "entries above it does NOT go blind under FORCE RLS: it reads only "
        "through the SECURITY DEFINER `wa_account_for_phone_number_id`, "
        "granted to `acb_app` alone, and the route binds the org it returns",
    ("apps/services/gateway/gateway/routes/whatsapp/transport/webhook.py",
     "_resolve_waba"):
        "WS-WB WB-1b: which tenant owns the WhatsApp Business Account of an "
        "account event, which names no number. The org is the answer, so the "
        "read cannot run bound. It reads only through the SECURITY DEFINER "
        "`wa_org_accounts_for_waba_id`, which returns verified org rows only, "
        "and the route binds the org only when the rows name exactly one",
    ("apps/services/gateway/gateway/routes/whatsapp_channel/inbound.py",
     "_active_links_for_phone"):
        "WS-47 WAC-2: is the sender of a bot-number message linked, and in "
        "which orgs. A message carries no org, so the read cannot run bound. "
        "It reads only through the SECURITY DEFINER "
        "`whatsapp_member_links_for_phone`, granted to `acb_app` alone, and "
        "it writes nothing",
    ("apps/services/gateway/gateway/routes/workflows/service.py",
     "_organization_ids"):
        "H-328 part (b): which organizations the workflow scans and sweeps "
        "look at. It lists the RLS-EXEMPT `organization` table, so it does "
        "not go blind. Each scan checks the `WORKFLOW_UNATTENDED_ORGS` list "
        "for an id before it reads anything, and every read after it binds "
        "one organization with `_tenant_session`",
    ("apps/services/gateway/gateway/crm_sync/scheduler.py",
     "_organization_ids"):
        "WS-53 CRM-Z5: which organizations the CRM mirror loop looks at. It "
        "lists the RLS-EXEMPT `organization` table, so it does not go blind. "
        "Every read after it binds one organization with `tenant_session`",
    ("apps/services/gateway/gateway/routes/whatsapp_channel/inbound.py",
     "_code_rows"):
        "WS-47 WAC-2: which org issued the link code that a phone sent. The "
        "org is the answer, so the read cannot run bound. It reads only "
        "through the SECURITY DEFINER `whatsapp_member_link_for_code`, "
        "granted to `acb_app` alone, and the redemption then writes inside "
        "`tenant_session` with the org it returns",
    ("apps/services/gateway/gateway/routes/whatsapp/org_events.py",
     "_organization_ids"):
        "WS-WB WB-1a: which organizations the `wa_event` retention sweep "
        "looks at. It lists the RLS-EXEMPT `organization` table, so it does "
        "not go blind, and it lists every org so a `*` flag value keeps no "
        "row for ever. Each delete after it binds one organization with "
        "`tenant_session`",
    ("apps/services/gateway/gateway/my_day_loop.py",
     "_organization_ids"):
        "WS-58 MD-5b: which organizations the `my_day` loop looks at. It "
        "lists the RLS-EXEMPT `organization` table, so it does not go blind. "
        "The sweep after it binds one organization with `tenant_session`, and "
        "the Redis work binds it with `organization_scope`",
    ("apps/services/gateway/gateway/github_reconcile_loop.py",
     "_organization_ids"):
        "WS-54 GH-5: which organizations the GitHub reconcile poll looks at. "
        "It lists the RLS-EXEMPT `organization` table, so it does not go "
        "blind. Every read and write after it binds one organization with "
        "`tenant_session`, and its tick guard binds it with "
        "`organization_scope`",
    ("apps/services/gateway/gateway/kb_index/sweep.py",
     "_organization_ids"):
        "WS-61 KB-3c: which organizations the Knowledge embed sweep looks "
        "at. It lists the RLS-EXEMPT `organization` table, so it does not go "
        "blind. It runs only when `KNOWLEDGE_EMBED` names an org, and every "
        "chunk read and write after it binds one organization with "
        "`tenant_session`",
    ("apps/services/gateway/gateway/calendar_sync/scheduler.py",
     "_organization_ids"):
        "WS-CAL CE-10: which organizations the calendar sync loop looks at. "
        "It lists the RLS-EXEMPT `organization` table, so it does not go "
        "blind. It keeps the orgs that `CALENDAR_SYNC_READ` names, and every "
        "connection read and write after it binds one organization with "
        "`tenant_session`",
    ("apps/services/gateway/gateway/kb_sync/scheduler.py",
     "_organization_ids"):
        "WS-61 KC-3: which organizations the Knowledge sync loop looks at. It "
        "lists the RLS-EXEMPT `organization` table, so it does not go blind. "
        "It keeps the orgs that `KNOWLEDGE_SYNC` names, and every source "
        "read and write after it binds one organization with `tenant_session`",
    ("apps/services/gateway/gateway/routes/knowledge/proposal_expiry.py",
     "_organization_ids"):
        "WS-61 KB-5c: which organizations the Knowledge proposal expiry looks "
        "at. It lists the RLS-EXEMPT `organization` table, so it does not go "
        "blind. It keeps the orgs that Knowledge serves, and every update "
        "after it binds one organization with `tenant_session`",
    ("apps/services/gateway/gateway/agent_run_sweep.py",
     "_organization_ids"):
        "WS-55 SW-10a: which organizations the sweep of stranded agent runs "
        "looks at. It lists the RLS-EXEMPT `organization` table, so it does "
        "not go blind. Every read and write after it binds one organization "
        "with `tenant_session`, and the sweep starts only while "
        "`agent_run_sweep_enabled` is on",
    ("apps/services/gateway/gateway/datasets/sweep.py",
     "_organization_ids"):
        "WS-DATA DATA-2a: which organizations the sweep of expired datasets "
        "looks at (datasets.md §5.4). It lists the RLS-EXEMPT `organization` "
        "table, so it does not go blind. Each delete after it runs in "
        "`datasets/store.sweep_org`, which binds one organization with "
        "`tenant_session`. It reads no flag, so a set never outlives its life",
    ("apps/services/gateway/gateway/package_host/expiry_loop.py",
     "_organization_ids"):
        "WS-PKG PKG-10b: which organizations the daily expiry of the package "
        "host looks at. It lists the RLS-EXEMPT `organization` table, so it "
        "does not go blind. It keeps the orgs that `PACKAGE_HOST_ORGS` names, "
        "and each call of `expire_due` after it binds one organization with "
        "`tenant_session`. The loop starts only while "
        "`PACKAGE_EXPIRY_ENABLED` is on",
    ("apps/services/gateway/gateway/studio/backups_loop.py",
     "_organization_ids"):
        "STU-MCP S3a (task 6507): which organizations the daily end of old "
        "Studio data backups looks at. It lists the RLS-EXEMPT `organization` "
        "table, so it does not go blind. Each delete after it runs in "
        "`data_backups.drop_expired`, which binds one organization with "
        "`tenant_session`. It reads no flag, so a backup never outlives its life",
    ("apps/services/gateway/gateway/studio/files_sweep.py",
     "_organization_ids"):
        "STU-FILE slice 5 (task 5773): which organizations the daily sweep of "
        "the files of Studio records looks at. It lists the RLS-EXEMPT "
        "`organization` table, so it does not go blind. Each read and delete "
        "after it binds one organization with `tenant_session`, and each call "
        "of the object store names that one organization. The loop starts "
        "only while `STUDIO_FILE_SWEEP_ENABLED` is on",
    ("apps/services/gateway/gateway/routes/notes/live.py",
     "_meeting_org"):
        "Task 4126: which org owns the meeting that the meeting-bot worker "
        "asks about on `/live/wanted`. The worker has no member, so the read "
        "cannot run bound. It reads only through the SECURITY DEFINER "
        "`notes_meeting_org`, granted to `acb_app` alone, AFTER the bot-token "
        "check. The route binds the org it returns with `tenant_session`, and "
        "the org never leaves the gateway",
    ("apps/services/gateway/gateway/routes/github/webhook.py",
     "_installation_org"):
        "WS-54 GH-4: which org owns the GitHub installation of a webhook. "
        "The org is the answer, so the read cannot run bound. It reads only "
        "through the SECURITY DEFINER `github_installation_org` of migration "
        "282, granted to `acb_app` alone, AFTER the HMAC check, and the route "
        "binds the org it returns",
    ("apps/services/gateway/gateway/public_door.py",
     "_door_for_token"):
        "STU-O1 (task 1506): which org owns the public door of a token. The "
        "org is the answer, so the read cannot run bound. It reads only "
        "through the SECURITY DEFINER `public_door_for_token` of migration "
        "607, granted to `acb_app` alone, with the SHA-256 of the token, and "
        "the door binds the org it returns with `tenant_session`",
    ("packages/acb_memory/acb_memory/tenant_guard.py",
     "_probe_organizations"):
        "WS-KG KG-9: the memory tenant guard asks which organizations exist, "
        "two at most. It reads at most two rows of the RLS-EXEMPT `organization` "
        "table and no other table, so it cannot run bound. A yes keeps Mem0 "
        "and Graphiti down, and it runs only while one of their flags is on",
    ("apps/services/gateway/gateway/routes/email/memory_purge.py",
     "_organization_ids"):
        "WS-17 EM-G11f2: which organizations the mailbox purge loop sweeps. "
        "It lists the RLS-EXEMPT `organization` table, so it does not go "
        "blind. Every purge-row read and write after it binds one "
        "organization with `tenant_session`",
    ("apps/services/gateway/gateway/routes/email/memory_purge.py",
     "_detached_session"):
        "WS-17 EM-G11f1c: the one session of the RLS-EXEMPT "
        "`email_detached_purges` (migration 276). The org purge writes each "
        "row in the transaction that deletes the tenant, so no session can "
        "bind that tenant. The app role has no grant on the table. The "
        "sweeper runs only the statements of `_DETACHED_STORE` here, and "
        "each one calls a SECURITY DEFINER function of migration 276. "
        "`test_email_mailbox_purge_durable.py` pins the one caller and "
        "each statement",
}


def _get_db_calls_in(rel: str, function: str) -> int:
    """The number of `await get_db()` calls inside one named function."""
    path = _REPO / rel
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == function:
            return len(_GET_DB_CALL.findall(ast.get_source_segment(
                path.read_text(encoding="utf-8-sig"), node) or ""))
    return 0


def test_tenant_discovery_sites_hold_exactly_one_read() -> None:
    """An entry holds ONE site: more is a second query hiding behind the
    exemption, and none is a stale entry that must leave the list."""
    wrong = {
        key: n for key in H2_TENANT_DISCOVERY_SITES
        if (n := _get_db_calls_in(*key)) != 1
    }
    assert wrong == {}, (
        f"tenant-discovery entries that do not hold exactly one get_db(): "
        f"{wrong}"
    )


def _site_functions(rel: str) -> list[tuple[str, str]]:
    """One (file, innermost function) for each `await get_db()` of a file."""
    source = (_REPO / rel).read_text(encoding="utf-8-sig")
    spans = [
        (node.lineno, node.end_lineno or node.lineno, node.name)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    out = []
    for call in _GET_DB_CALL.finditer(source):
        line = source.count("\n", 0, call.start()) + 1
        inside = [s for s in spans if s[0] <= line <= s[1]]
        out.append((rel, max(inside)[2] if inside else "<module>"))
    return out


def test_get_db_sites_elsewhere_only_ratchet_down() -> None:
    """Each unbound site outside routes/projects has a name and a reason.

    ⚠️ Keyed on (file, function), never on a count. Until task 566 S0 this was
    one number. It stood 6 above the real count, so new sites could pass."""
    found = Counter(
        site for rel in _get_db_sites()
        if not rel.startswith("apps/services/gateway/gateway/routes/projects/")
        for site in _site_functions(rel)
    )
    named = Counter([*H2_OPEN_SITES, *H2_TENANT_DISCOVERY_SITES])
    assert not found - named, (
        f"unbound get_db() with no name here: {dict(found - named)}. Use "
        f"tenant_session(); see saas_multitenancy_handover.md H2."
    )
    assert not named - found, (
        f"sites that left the code: {dict(named - found)}. Remove each entry"
    )


# ── H6 ratchet — direct `get_session_factory()` opens are reviewed ──────────
#
# The `get_db()` ratchet above matches only `await get_db()`. It is BLIND to a
# session opened straight off the factory — `get_session_factory()()` /
# `_get_session_factory()()`, or the two-statement `factory =
# _get_session_factory(); async with factory() as s:` — which is the EXACT class
# every unbound-RLS bug hid in: `acb_auth/access.py`'s resolve_access role leg
# (slice 3b P0), its RBAC bridge (slice 4 round 2), and now
# `resolve_session_access` + `ensure_owner_bootstrap` (this WS-29 H6 hardening),
# plus `acb_common/provisioning.py`'s new-org writes. Each such site opens a
# session with NO `app.tenant_id` bound, so it reads 0 rows / refuses writes once
# the phase-4 RLS policies apply. This ratchet pins EVERY direct factory open in
# `apps/`+`packages/` to a reviewed count, so a NEW unreviewed one goes RED —
# stopping the whole bug class from recurring silently. Modelled on `_ALLOWED`
# above, but pinned per-file by EXACT count (like the whatsapp/apps get_db
# remainders) so a new open INSIDE an already-listed file is caught too.

#: The AST names whose CALL opens (or IS) a pooled session.
_FACTORY_GETTERS = frozenset({"get_session_factory", "_get_session_factory"})

#: Every file that opens a session directly off the factory, file → (count,
#: reason). To add/raise an entry you must have a reason that survives "why is
#: this session unbound?" — it touches ONLY RLS-EXEMPT tables, it IS the seam, it
#: is the tenant-DISCOVERY read that CANNOT be bound, or it is a reviewed
#: conditional bind (the fix pattern: `tenant_session()` when a tenant is bound,
#: raw session otherwise). An entry is a decision, not a grandfathering.
_FACTORY_OPEN_ALLOW: dict[str, tuple[int, str]] = {
    "packages/acb_common/acb_common/db.py": (
        2,
        "THE seam — `get_db()` and `tenant_session()` open the pooled session "
        "here; this file IS the one place a session is created, and "
        "`tenant_session` is where the GUC bind happens.",
    ),
    "apps/services/gateway/gateway/routes/email/core.py": (
        1,
        "`email.core._get_db(request_id)` — the seam re-export wrapper that "
        "keeps its historical request_id parameter; it resolves to the shared "
        "pool (`test_route_packages_resolve_to_the_shared_factory`), not a "
        "second engine.",
    ),
    "packages/acb_auth/acb_auth/access.py": (
        12,
        "reviewed access-resolution sites: `mirror_identity_membership` / "
        "`mirror_membership_status` / `purge_identity_shadow` (write only the "
        "RLS-EXEMPT shadow tables user_identity/org_membership — unbound by "
        "design); ⚠️ `_record_signin_request` (INSERTs `access_request`, which "
        "IS FORCE-RLS'd and NOT exempt — a best-effort, tenant-less write that "
        "REFUSES under phase-4: an OWNER-DECISION brick, tracked in the §H6 "
        "pre-flip checklist item (b) — allow-listed as a known-open brick, not "
        "as benign); `resolve_access`'s role-leg unbound FALLBACK (bound via "
        "`tenant_session()` when the cutover is on + a tenant is bound — slice "
        "3b); `resolve_identity`'s tenant-DISCOVERY read (must be unbound — it "
        "resolves WHICH tenant); `org_owner_of` (the EXEMPT `organization` slug "
        "read; its owner read then runs in `tenant_session(org)`, task 4174) / "
        "`membership_of` (EXEMPT shadow, a UX-only read); and the two H6-hardened sites — "
        "`resolve_session_access` (reads via `tenant_session()` when a tenant is "
        "bound, raw+fail-closed otherwise) and `ensure_owner_bootstrap` "
        "(EXEMPT-`organization` probe, then `tenant_session(default_org)` for "
        "the has-owner read + bootstrap INSERT). Raised 10→11 for WS-30 "
        "D50.3's `promote_invited_member` (reads the EXEMPT `org_membership` "
        "shadow to find `invited` rows — unbound by design; its WRITES go "
        "through `tenant_session`); the entry was stale for a day because "
        "this fence was red on the drift, which is exactly the state it "
        "exists to prevent — measured by WS-36's verifier. Raised 11→12 for "
        "SGN-1's `read_person_row`: it reads the EXEMPT `org_membership` shadow "
        "to find WHICH org holds an address, so it cannot bind one. The "
        "`app_user` read then runs in `tenant_session(org)`.",
    ),
    "packages/acb_auth/acb_auth/offboard.py": (
        1,
        "CP-2g's tenant-discovery read: `purge_tenant_organization` resolves "
        "slug→org_id against the RLS-EXEMPT `organization` table — unbound by "
        "design, the `resolve_identity` argument (it resolves WHICH tenant). "
        "The destructive DELETE itself is bound via `tenant_session()`. "
        "Since 2026-10-15 the read is `organization_id_for_slug`, and the "
        "operator member door calls it too. It stays ONE open.",
    ),
    "packages/acb_auth/acb_auth/console_resolve.py": (
        7,
        "the control-plane sign-in resolver's reads — RLS-EXEMPT tables only "
        "(`user_identity` / `org_membership` / `organization`); the console "
        "plane is cross-tenant by design (see `_ALLOWED_SYNC`'s customer_console "
        "entry above for the same reasoning). ⚠️ Raised 5→6 on 2026-09-15 for "
        "the inbound bootstrap's `SELECT slug FROM organization` "
        "(`bootstrap_placed_orgs`) — the `resolve_identity` / `offboard` "
        "argument exactly: it reads the EXEMPT `organization` table to learn "
        "WHICH tenants this box already holds, so it cannot bind one. Binding "
        "is impossible by construction rather than merely inconvenient — the "
        "sweep exists to CREATE the missing tenants, so there is nothing to "
        "bind to until it has run. Its write is not here: it goes through "
        "`provision_local_organization`, i.e. migration 179's own statement. "
        "Raised 6→7 for SGN-1's `_is_tenant_org`: one read of the EXEMPT "
        "`organization` table that asks if a Console slug names the tenant org "
        "of the landing. It writes nothing.",
    ),
    "packages/acb_auth/acb_auth/email_otp.py": (
        1,
        "WS-31 CP-2d slice 2 — the email-OTP verification token store. ONE "
        "helper (`_session`) that all three acts open through, and it MUST be "
        "unbound: `auth_email_otp_token` is RLS-EXEMPT "
        "(`gen_tenant_migration.EXEMPT`, customer_console.md §CP-2d clause 7) "
        "because the row is minted PRE-SESSION for an address that may belong "
        "to no organization at all — the zero-org `console-empty` signup funnel "
        "— so `tenant_session()` could only ever raise `TenantUnbound`. Unlike "
        "the provisioning entry below this is NOT a known-open brick: proved "
        "readable AND writable unbound, as the non-privileged role on a "
        "phase-4-promoted catalog, by `test_h3_rls_promotion_rehearsal.py::"
        "TestTheEmailOtpTokenIsReachableUnbound`.",
    ),
    "packages/acb_auth/acb_auth/agent_tokens.py": (
        1,
        "WS-55 EA-1 — the outside-agent token store. ONE helper (`_session`) "
        "that only the token acts open, and it MUST start unbound: an outside "
        "agent sends only an opaque token, so the edge finds the token BEFORE "
        "it knows the tenant. The first read touches only `agent_token`, or "
        "`sandbox_capabilities` for the sandbox door (SBX-2), or "
        "`connector_pairing` and `connector_link_credential` for a local "
        "connector (LNK-2, through `agent_tokens._run`), which all "
        "are RLS-EXEMPT (`gen_tenant_migration.EXEMPT`, external_agent_access.md "
        "§10.3). Before it touches the tenant-scoped `agent_connection`, the "
        "act binds the tenant FROM THE TOKEN ROW inside the same transaction, "
        "with the seam's own `set_config(..., true)` statement (the "
        "`org_settings` pattern). Not a known-open brick: "
        "`test_agent_connection_tokens.py` proves the lookup, the code spend, "
        "the issue and the refresh rotation as the non-privileged role on a "
        "phase-4-promoted catalog.",
    ),
    "packages/acb_common/acb_common/provisioning.py": (
        3,
        "⚠️ OWNER-DECISION, deliberately NOT bound by the H6 RLS-bind hardening: "
        "`provision_local_organization` / `persist_org_billing_profile` / "
        "`mark_console_mirrored` write FORCE-RLS'd tables while CREATING an org "
        "— there is no tenant to bind yet (the GUC would be the org that does "
        "not exist). Un-bricking these needs a migration or a SECURITY DEFINER "
        "callable (an owner act); tracked in `saas_multitenancy_handover.md` §H6 "
        "PRE-FLIP RLS-BINDING CHECKLIST.",
    ),
}


@cache
def _factory_open_count(path: Path) -> int:
    """Number of CALLS to (``_``)``get_session_factory`` in *path*.

    Each such call fetches the factory that is then invoked to OPEN a session —
    the unbound-session pattern every unbound-RLS bug hid in. Counts the getter
    calls, not the trailing ``()``, because the one-liner ``get_session_factory()()``
    and the two-statement ``factory = _get_session_factory(); async with
    factory() as s:`` are the SAME open, and a regex for ``get_session_factory()(``
    would see only the first. AST, not text, so a module that merely NAMES the
    function in prose (as this one does) is never miscounted.
    """
    text = path.read_text(encoding="utf-8-sig")
    if not may_hold(text, _FACTORY_GETTERS):
        return 0
    tree = ast.parse(text, filename=str(path))
    n = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else ""
        )
        if name in _FACTORY_GETTERS:
            n += 1
    return n


def _factory_open_sites() -> dict[str, int]:
    out: dict[str, int] = {}
    for p in _python_files():
        n = _factory_open_count(p)
        if n:
            out[str(p.relative_to(_REPO)).replace("\\", "/")] = n
    return out


def test_no_new_unbound_factory_opens() -> None:
    """Every direct `get_session_factory()` open is a reviewed, pinned site.

    Two failure modes, both caught by exact per-file equality: a NEW open (a new
    file, or a new open inside an already-listed file) — the unbound-RLS bug
    class re-entering silently — and a RETIRED open, which must lower its entry so
    the headroom cannot become new-debt budget.
    """
    measured = _factory_open_sites()
    expected = {f: n for f, (n, _reason) in _FACTORY_OPEN_ALLOW.items()}
    assert measured == expected, (
        "direct get_session_factory() opens drifted from the reviewed set.\n"
        f"  measured: {measured}\n  pinned:   {expected}\n"
        "A NEW open reads 0 rows / refuses writes under phase-4 RLS unless it "
        "binds a tenant: route it through `tenant_session()` (bound), or — if it "
        "legitimately must be unbound (EXEMPT tables only, the tenant-discovery "
        "read, or the seam itself) — add/raise its entry in _FACTORY_OPEN_ALLOW "
        "with the reason. A retired open must LOWER its entry."
    )


def test_factory_open_allowlist_has_no_stale_entries() -> None:
    """A file that stopped opening sessions off the factory leaves the list."""
    measured = _factory_open_sites()
    stale = sorted(f for f in _FACTORY_OPEN_ALLOW if f not in measured)
    assert stale == [], (
        f"_FACTORY_OPEN_ALLOW entries that no longer open a factory session: "
        f"{stale}"
    )


def test_the_factory_open_detector_is_not_vacuous(tmp_path) -> None:
    """The ratchet's AST detector counts BOTH open spellings.

    A fence that cannot see the thing it guards is worse than none. This plants
    the two forms and asserts the detector sees both — so a new unbound-RLS site
    genuinely goes RED, not silently green.
    """
    planted = tmp_path / "planted.py"
    planted.write_text(
        "async def a():\n"
        "    return get_session_factory()()\n"
        "async def b():\n"
        "    factory = _get_session_factory()\n"
        "    async with factory() as s:\n"
        "        return s\n",
        encoding="utf-8",
    )
    assert _factory_open_count(planted) == 2, (
        "the AST detector missed a direct factory open — a new unbound-RLS "
        "site would slip past this ratchet"
    )


class TestThePoolCeilingFitsThePoolerInFront:
    """🔴 The gateway was configured to open TWICE what it is allowed.

    `db_pool_size + db_max_overflow` was 10 + 20 = 30. The deployment puts
    Supabase's pooler in front in SESSION mode, whose cap is 15 clients for
    the whole database. The setting's own note said to raise these once you
    "have raised `max_connections` (or put PgBouncer in front)" — a pooler
    was put in front, with a SMALLER budget than the stock Postgres 100 the
    arithmetic assumed, and nobody came back to lower the number.

    What it cost, measured 2026-09-20:

        asyncpg.exceptions.InternalServerError: (EMAXCONNSESSION) max clients
        reached in session mode - max clients are limited to pool_size: 15

    `resolve_identity` swallowed that and the member was told they belong to
    no organization.

    ⚠️ **This is a unit test over a CONSTANT, and that is the point.** No
    integration test would have caught it: the pool only overflows under
    concurrency, against a pooler, in production. The arithmetic is checkable
    for free and was never checked.
    """

    #: Supabase session-mode pooler, `aws-0-ap-south-1.pooler.supabase.com:5432`.
    #: Read off the refusal itself, not from a dashboard.
    POOLER_SESSION_CAP = 15

    #: Slots this process must NOT take: a migration run, an operator `psql`,
    #: the backup job. Sitting exactly on the cap means the next admin command
    #: is what breaks somebody's page.
    RESERVED_FOR_OPERATORS = 3

    def test_one_process_cannot_exceed_the_pooler_budget(self):
        from acb_common.settings import Settings

        s = Settings()
        # BOTH engines of the one process (2026-10-06). This sum used to count
        # the async pool only, while the sync `acb_graph` engine took
        # SQLAlchemy's 5 + 10 unseen: 12 + 15 = 27 against a cap of 15.
        ceiling = (s.db_pool_size + s.db_max_overflow
                   + s.db_sync_pool_size + s.db_sync_max_overflow)
        assert ceiling <= self.POOLER_SESSION_CAP - self.RESERVED_FOR_OPERATORS, (
            f"a single process may open {ceiling} connections, but the pooler "
            f"in front allows {self.POOLER_SESSION_CAP} for EVERY client and "
            f"{self.RESERVED_FOR_OPERATORS} must stay free for migrations and "
            "operator access. Exceeding it does not queue — the pooler REFUSES, "
            "`resolve_identity` cannot read, and the member is told they belong "
            "to no organization."
        )

    #: The headroom of the WHOLE database once the MCP edge runs beside the
    #: gateway (WS-55 EA-10, orchestrator decision 2026-10-13). It serves a
    #: migration run and the backup job at the same time. An ad-hoc `psql`
    #: waits while both run.
    HEADROOM_WITH_EDGE = 2

    #: The edge pins its pool in the env table of this spec section, and this
    #: test reads it from there, so the spec and the fence hold one value.
    EDGE_SPEC = (Path(__file__).resolve().parents[2]
                 / "project-docs/specs/external_agent_access.md")

    @classmethod
    def _edge_pin(cls, name: str) -> int:
        text = cls.EDGE_SPEC.read_text(encoding="utf-8")
        section = text[text.index("### 15.3 EA-10 pins"):text.index("## 16.")]
        found = re.findall(rf"^\| `{name}` \| `(\d+)`", section, re.MULTILINE)
        assert len(found) == 1, f"§15.3 must pin {name} exactly once: {found}"
        return int(found[0])

    def test_the_gateway_and_the_mcp_edge_fit_the_pooler_together(self):
        """WS-55 EA-10. The edge (`acb-agent-edge`) is a SECOND process on the
        same session pooler. Its env file pins its async pool, and it never
        builds the sync engine (tests/unit/test_agent_edge_deploy.py). So the
        database sees the gateway's two engines plus the edge's one pool."""
        from acb_common.settings import Settings

        s = Settings()
        gateway = (s.db_pool_size + s.db_max_overflow
                   + s.db_sync_pool_size + s.db_sync_max_overflow)
        edge = self._edge_pin("DB_POOL_SIZE") + self._edge_pin("DB_MAX_OVERFLOW")
        assert edge >= 1, "the edge needs a connection for the token lookup"
        assert gateway + edge <= self.POOLER_SESSION_CAP - self.HEADROOM_WITH_EDGE, (
            f"the gateway may open {gateway} and the MCP edge {edge}, so "
            f"{gateway + edge} of the pooler's {self.POOLER_SESSION_CAP}. "
            f"{self.HEADROOM_WITH_EDGE} must stay free for a migration and the "
            "backup job. Take the slot from somewhere else, or ask the owner."
        )

    def test_the_sync_engine_takes_its_bounded_pool(self):
        """The sync ``acb_graph`` engine must read the budget, not the defaults.

        A pool setting that nothing reads is a comment. This builds the real
        engine for a Postgres URL (no connection is opened) and reads its pool.
        """
        from types import SimpleNamespace

        from acb_graph.db import _engine_kwargs
        from sqlalchemy import create_engine

        s = SimpleNamespace(
            database_url="postgresql+psycopg://u:p@db.invalid:5432/x",
            db_connect_timeout=5, db_sync_pool_size=2, db_sync_max_overflow=1,
            db_pool_timeout=10,
        )
        engine = create_engine(s.database_url, **_engine_kwargs(s))
        try:
            assert engine.pool.size() == 2
            assert engine.pool._max_overflow == 1
            assert engine.pool._timeout == 10
        finally:
            engine.dispose()

    def test_exhaustion_waits_rather_than_hanging_for_thirty_seconds(self):
        """The ceiling is deliberately near the cap, so queueing is ordinary.

        SQLAlchemy's default `pool_timeout` is 30s. A page that hangs that
        long and then fails is worse than one that fails quickly: the person
        has already reloaded, which costs another slot.
        """
        from acb_common.settings import Settings

        s = Settings()
        assert 0 < s.db_pool_timeout <= 15

    def test_the_engine_actually_passes_the_timeout(self):
        """A setting nothing reads is a comment. `create_async_engine` must
        be handed it — the default applies otherwise and the knob lies."""
        import pathlib

        src = pathlib.Path(
            __file__
        ).resolve().parents[2].joinpath(
            "packages/acb_common/acb_common/db.py"
        ).read_text(encoding="utf-8")
        assert "pool_timeout=settings.db_pool_timeout" in src


# ── Task 4778: the email `_get_db` stays inside the email package ───────────
#
# The H2 ratchet above counts `await _?get_db()`. The notes dispatch imported
# the email `_get_db` as `_email_db`, and called `await _email_db()`. The regex
# did not see it. So a member's click read the mailbox with no tenant bound,
# and under FORCE RLS it failed (task 4778). This fence reads the imports, so
# an alias does not hide the site.
#
# ⚠️ Limit of the scan: it reads `apps/` and `packages/`. The operator scripts
# under `scripts/` are out of its reach. It sees an import of the name, and an
# attribute `_get_db` on a module name that imports the email package. It does
# not see a `getattr` with a string.

_EMAIL_PACKAGE = "apps/services/gateway/gateway/routes/email/"
_EMAIL_MODULES = frozenset({"gateway.routes.email", "gateway.routes.email.core"})


def _email_get_db_uses(source: str) -> list[int]:
    """The line of each use of the email `_get_db` in ``source``."""
    tree = ast.parse(source)
    module_names: set[str] = set()
    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if node.module in _EMAIL_MODULES and alias.name == "_get_db":
                    lines.append(node.lineno)
                if f"{node.module}.{alias.name}" in _EMAIL_MODULES:
                    module_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in _EMAIL_MODULES and alias.asname:
                    module_names.add(alias.asname)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and node.attr == "_get_db"
                and isinstance(node.value, ast.Name)
                and node.value.id in module_names):
            lines.append(node.lineno)
    return sorted(lines)


def test_no_module_outside_the_email_package_uses_its_get_db() -> None:
    """Outside ``routes/email``, a session comes from the seam of its own
    package. A member route opens ``tenant_session()``. The email `_get_db` is
    unbound, and under FORCE RLS it reads no rows or fails (task 4778)."""
    offenders: list[str] = []
    for base in ("apps", "packages"):
        for path in (_REPO / base).rglob("*.py"):
            rel = str(path.relative_to(_REPO)).replace("\\", "/")
            if rel.startswith(_EMAIL_PACKAGE) or "node_modules" in rel:
                continue
            src = path.read_text(encoding="utf-8-sig")
            if "_get_db" not in src:
                continue
            offenders += [f"{rel}:{n}" for n in _email_get_db_uses(src)]
    assert offenders == [], (
        "the unbound email `_get_db` is used outside the email package: "
        f"{offenders}. Open the session seam of the caller's own package, "
        "such as `_tenant_session()` for a member route."
    )


@pytest.mark.parametrize("source", [
    "from gateway.routes.email.core import _get_db as _email_db\n",
    "from gateway.routes.email.core import _get_db\n",
    "from gateway.routes.email import _get_db\n",
    "from gateway.routes.email import core as ec\nasync def f():\n"
    "    return await ec._get_db()\n",
    "import gateway.routes.email.core as ec\nasync def f():\n"
    "    return await ec._get_db()\n",
])
def test_the_email_get_db_scan_can_go_red(source: str) -> None:
    assert _email_get_db_uses(source) != []


def test_the_email_get_db_scan_passes_the_notes_seam() -> None:
    src = "from gateway.routes.notes.core import _get_db\n"
    assert _email_get_db_uses(src) == []
