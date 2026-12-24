"""R8 for WS-17 HIST-2b (task 5363): each consumer of the history predicate.

HIST-2 built the one predicate, ``import_window.history_sql``. This file
proves each later consumer of it on a real Postgres, under FORCE RLS, as the
role ``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS). Spec:
``email_app_master_plan.md`` §14.4.5b, D-EM-74. The rig is the one of
``test_email_history_extend_r8.py``.

Each test uses one mailbox with three rows from one sender:

* ``kept``: Metorite held it before the first extend. It is older than
  ``history_before``, and ``created_at`` is before ``history_set_at``. It
  keeps its treatment, so an automatic path still acts on it.
* ``hist``: the history run stored it after the extend, below the mark.
* ``new``: new mail.

An automatic path acts on ``kept`` and ``new`` only. A path that the member
starts reaches ``hist`` too.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=<n>
    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_history_consumers_r8.py -v -rs
"""
from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_common.settings import get_settings
from gateway.routes.crm import auto_lead
from gateway.routes.email import core
from gateway.routes.email.automation import cleanup, senders
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import _ago, _box, _drop, _extend
from tests.unit.test_email_import_floor import _window_flags
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv
from tests.unit.test_gmail_send_and_drafts import _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "email_semantic_search_enabled", False, raising=False)
    monkeypatch.setattr(s, "email_history_extend", True, raising=False)
    _window_flags(monkeypatch, choice=True, hot=True)

    async def _refresh(account_id, *, organization_id=None):
        return None

    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)


def _mail(m: SimpleNamespace, pid: str, at: datetime, *, sender: str,
          categories: list[str] | None = None) -> None:
    """One inbox mail from ``sender``. ``created_at`` is the time of the
    insert, so a row stored after the extend is history when it is old."""
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, subject, from_address, to_addresses, "
            "categories, received_at, organization_id) VALUES "
            "(CAST(:a AS uuid), :p, :t, 'inbox', 'S', CAST(:f AS jsonb), "
            "'[]'::jsonb, :cats, :at, CAST(:o AS uuid))"),
            {"a": m.aid, "p": pid, "t": f"t-{pid}", "at": at, "o": m.org,
             "f": json.dumps({"name": "S", "email": sender}),
             "cats": categories or []})


async def _three(m: SimpleNamespace, sender: str, *, prefix: str = "",
                 categories: list[str] | None = None) -> None:
    """``kept`` before the extend, then the extend, then ``hist`` and
    ``new``."""
    _mail(m, f"{prefix}kept", _ago(60), sender=sender, categories=categories)
    await _extend(m, months=3)
    _mail(m, f"{prefix}hist", _ago(50), sender=sender, categories=categories)
    _mail(m, f"{prefix}new", _ago(0.01), sender=sender, categories=categories)


def _folders(m: SimpleNamespace) -> dict[str, str]:
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT provider_message_id, folder FROM email_messages "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": m.aid}).all()
    return {r.provider_message_id: r.folder for r in rows}


# ── 1. The automatic cleanup ────────────────────────────────────────────────


async def test_cleanup_skips_history_unless_member_starts(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """The sweep of a sync cycle (``obey_auto_run`` True, as
    ``scheduler_hooks.process_new_mail`` passes it) reads no history. A sweep
    that the member starts, and "Clean older mail", pass False and reach it.
    """
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    seen: list[set[str]] = []
    real_page = cleanup._uncategorized_inbox

    async def _page(*a: Any, **kw: Any) -> list[Any]:
        rows = await real_page(*a, **kw)
        seen[-1] |= {r.provider_message_id for r in rows}
        return rows

    monkeypatch.setattr(cleanup, "_uncategorized_inbox", _page)
    try:
        await _three(m, "offers@shop-hist.test")
        for automatic, want in ((True, {"kept", "new"}),
                                (False, {"kept", "hist", "new"})):
            seen.append(set())
            async with _as_member(m):
                summary = await cleanup.sweep_uncategorized(
                    m.aid, 100, dry_run=True, owner="t",
                    obey_auto_run=automatic)
            assert "error" not in summary, summary
            assert seen[-1] == want, (automatic, seen[-1])
            assert summary["scanned"] == len(want)
    finally:
        _drop(m)


# ── 2. Auto-archive ─────────────────────────────────────────────────────────


async def test_auto_archive_skips_history(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    sender = "digest@auto-hist.test"
    reconciled: list[list[str]] = []

    async def _reconcile(_aid, pmids, action, **_kw):
        reconciled.append(sorted(pmids))

    monkeypatch.setattr(senders, "_bulk_reconcile_provider", _reconcile)
    try:
        await _three(m, sender)
        with m.admin.begin() as c:
            c.execute(text(
                "INSERT INTO email_newsletters (account_id, email, status, "
                "organization_id) VALUES (CAST(:a AS uuid), :e, "
                "'AUTO_ARCHIVED', CAST(:o AS uuid))"),
                {"a": m.aid, "e": sender, "o": m.org})
        async with _as_member(m):
            await senders._maybe_auto_archive(m.aid)
        assert _folders(m) == {"kept": "archive", "hist": "inbox",
                               "new": "archive"}
        assert reconciled == [["kept", "new"]]
    finally:
        _drop(m)


# ── 3. The automatic sender categories ──────────────────────────────────────


def _categories(m: SimpleNamespace) -> dict[str, str]:
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT email, category FROM email_senders "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": m.aid}).all()
    return {r.email: r.category for r in rows}


async def test_sender_categories_skip_history(
        promoted, app_engine):  # noqa: F811
    """The automatic run leaves history out of both counts. The volume count
    picks the busiest senders, and the label count picks the category.

    * ``hist@`` has only history mail, and the most of it. In the automatic
      run it takes no place in the top three, so ``new@`` and ``kept@`` keep
      theirs.
    * ``mix@`` has one new Newsletter and four history Marketing mails. The
      automatic run counts one label, which is under the bar, so it gets no
      category. The member run counts the four, and gets Marketing.
    """
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        for n in range(3):
            _mail(m, f"kept-{n}", _ago(60 + n), sender="kept@pre-hist.test",
                  categories=["Receipt"])
        await _extend(m, months=3)
        for n in range(6):
            _mail(m, f"hist-{n}", _ago(40 + n), sender="hist@old-hist.test",
                  categories=["Newsletter"])
        for n in range(4):
            _mail(m, f"mix-h-{n}", _ago(40 + n), sender="mix@both-hist.test",
                  categories=["Marketing"])
        _mail(m, "mix-new", _ago(0.02), sender="mix@both-hist.test",
              categories=["Newsletter"])
        for n in range(3):
            _mail(m, f"new-{n}", _ago(0.01 + n / 100), sender="new@fresh-hist.test",
                  categories=["Newsletter"])

        async with _as_member(m):
            await senders._categorize_senders_job(m.aid, 3, automatic=True)
        assert _categories(m) == {"kept@pre-hist.test": "Receipt",
                                  "new@fresh-hist.test": "Newsletter"}

        async with _as_member(m):
            await senders._categorize_senders_job(m.aid, 25)
        assert _categories(m) == {"kept@pre-hist.test": "Receipt",
                                  "new@fresh-hist.test": "Newsletter",
                                  "hist@old-hist.test": "Newsletter",
                                  "mix@both-hist.test": "Marketing"}
    finally:
        _drop(m)


# ── 4. The CRM auto-lead ────────────────────────────────────────────────────


async def test_auto_lead_skips_history(promoted, app_engine):  # noqa: F811
    """A member act (such as "Process past emails") sets
    ``rules_processed_at`` on a history row. The auto-lead candidates still
    leave it out, also when ``activated_at`` is older than the history."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        await _three(m, "asha@lead-hist.test")
        with m.admin.begin() as c:
            c.execute(text(
                "UPDATE email_messages SET rules_processed_at = now() "
                "WHERE account_id = CAST(:a AS uuid)"), {"a": m.aid})
        params = {"account_id": m.aid, "folder": auto_lead.INBOX_FOLDER,
                  "activated_at": _ago(400), "watermark": _ago(400),
                  "limit": 200}
        async with _as_member(m), core._tenant_session() as db:
            rows = (await db.execute(text(auto_lead._CANDIDATE_SQL),
                                     params)).fetchall()
            count = (await db.execute(text(auto_lead._CANDIDATE_COUNT_SQL),
                                      params)).scalar_one()
            pids = (await db.execute(text(
                "SELECT provider_message_id FROM email_messages "
                "WHERE id = ANY(:ids)"),
                {"ids": [r.id for r in rows]})).scalars()
            assert set(pids) == {"kept", "new"}
        assert count == 2
    finally:
        _drop(m)


# ── 5. Process past emails ──────────────────────────────────────────────────


async def test_process_past_reaches_history(
        promoted, app_engine):  # noqa: F811
    """The member starts "Process past emails", so its selection
    (``core._date_range_clause``, which the job reads) reaches history."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        await _three(m, "anyone@past-hist.test")
        clause, params = core._date_range_clause(
            m.aid, None, None, False, True)
        async with _as_member(m), core._tenant_session() as db:
            pids = set((await db.execute(text(
                "SELECT em.provider_message_id FROM email_messages em "
                f"WHERE {clause}"), params)).scalars())
        assert pids == {"kept", "hist", "new"}
    finally:
        _drop(m)
