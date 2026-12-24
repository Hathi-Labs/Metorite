"""R8 for WS-17 HIST-2c (task 5400): two gaps that the review of HIST-2b found.

Spec: ``email_app_master_plan.md`` §14.4.5b, D-EM-74. Each test runs on a
real Postgres, under FORCE RLS, as the role ``acb_app_h3rls`` (NOSUPERUSER,
NOBYPASSRLS). The rig is the one of ``test_email_history_extend_r8.py``.

1. The follow-up scan of the sync loop
   (``followups._maybe_send_follow_up_reminders``) skips a thread whose
   latest message is history. It acts on ``kept`` and ``new`` only.
2. A second extend of a mailbox with no start, after a Stop before the first
   batch, keeps the first mark. Mail that the sweep stored between the two
   extends stays new mail.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=<n>
    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_history_followups_r8.py -v -rs
"""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_common.settings import get_settings
from email_ingestion import import_window
from gateway.routes.email.automation import followups
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import (
    _ago,
    _box,
    _drop,
    _extend,
    _ids,
    _now,
    _row,
    _seed,
    _stop,
)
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
    monkeypatch.setattr(s, "email_mark_done_orgs", "", raising=False)
    _window_flags(monkeypatch, choice=True, hot=True)

    async def _refresh(account_id, *, organization_id=None):
        return None

    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)


# ── 1. The follow-up scan ───────────────────────────────────────────────────


class _Provider:
    def __init__(self) -> None:
        self.labelled: list[str] = []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    def export_credentials(self) -> dict:
        return {}

    async def set_labels(self, pid: str, *, add: list[str], remove: list[str]) -> None:
        self.labelled.append(pid)


def _thread(m: SimpleNamespace, pid: str, at: datetime, *,
            created: datetime | None = None) -> None:
    """One mail and its NEEDS_REPLY thread row. ``created`` sets
    ``created_at``, so a row can be older than the history mark."""
    with m.admin.begin() as c:
        mid = c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, subject, from_address, to_addresses, "
            "received_at, created_at, organization_id) VALUES "
            "(CAST(:a AS uuid), :p, :t, 'inbox', 'S', '{}'::jsonb, "
            "'[]'::jsonb, :at, COALESCE(:cr, now()), CAST(:o AS uuid)) "
            "RETURNING id"),
            {"a": m.aid, "p": pid, "t": f"t-{pid}", "at": at, "cr": created,
             "o": m.org}).scalar_one()
        c.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            "last_message_id, last_message_at, organization_id) VALUES "
            "(CAST(:a AS uuid), :t, 'NEEDS_REPLY', :mid, :at, "
            "CAST(:o AS uuid))"),
            {"a": m.aid, "t": f"t-{pid}", "mid": mid, "at": at, "o": m.org})


def _reminded(m: SimpleNamespace) -> set[str]:
    with m.admin.connect() as c:
        rows = c.execute(text(
            "SELECT thread_id FROM email_thread_status WHERE account_id = "
            "CAST(:a AS uuid) AND follow_up_reminded_at IS NOT NULL"),
            {"a": m.aid}).scalars()
    return {t.removeprefix("t-") for t in rows}


async def test_follow_up_scan_skips_history_threads(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    provider = _Provider()
    monkeypatch.setattr(followups, "_instantiate_provider",
                        lambda *a, **kw: provider)

    class _Store:
        def decrypt(self, _value: Any) -> str:
            return "{}"

    import acb_llm.key_store as key_store
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    try:
        with m.admin.begin() as c:
            c.execute(text(
                "INSERT INTO email_assistant_settings (account_id, "
                "follow_up_needs_reply_days, organization_id) VALUES "
                "(CAST(:a AS uuid), 1, CAST(:o AS uuid))"),
                {"a": m.aid, "o": m.org})
            # The history mark, as an extend writes it.
            c.execute(text(
                "UPDATE email_accounts SET history_before = :hb, "
                "history_set_at = :hs WHERE id = CAST(:a AS uuid)"),
                {"hb": _ago(4), "hs": _ago(1), "a": m.aid})
        _thread(m, "kept", _ago(6), created=_ago(9))  # held before the extend
        _thread(m, "hist", _ago(6))  # stored by the history run
        _thread(m, "new", _ago(3.5))
        assert await _ids(m, "AND " + import_window.history_sql("em")) == {"hist"}

        async with _as_member(m):
            result = await followups._maybe_send_follow_up_reminders(m.aid)
        assert result["configured"] is True
        assert sorted(provider.labelled) == ["kept", "new"]
        assert _reminded(m) == {"kept", "new"}
        assert result["labeled"] == 2
    finally:
        with m.admin.begin() as c:
            for table in ("email_thread_status", "email_assistant_settings"):
                c.execute(text(f"DELETE FROM {table} WHERE account_id = "
                               "CAST(:a AS uuid)"), {"a": m.aid})
        _drop(m)


# ── 2. A second extend after a Stop with no point reached ───────────────────


async def test_second_extend_of_a_row_with_no_start_keeps_the_first_mark(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b, since_days=None,
             synced=_now() - timedelta(hours=2))
    try:
        await _extend(m, months=12)
        first = _row(m)
        assert first.history_before is not None
        # Stop before the first batch: the row has no start again.
        assert (await _stop(m)).import_since is None
        # Days pass. The sweep stores new mail and moves its watermark.
        _seed(m, "between", first.history_before + timedelta(hours=1))
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET last_synced_at = now() "
                           "WHERE id = CAST(:a AS uuid)"), {"a": m.aid})
        await _extend(m, months=12)
        second = _row(m)
        assert second.history_before == first.history_before
        assert second.history_set_at == first.history_set_at
        assert await _ids(m, "AND " + import_window.history_sql("em")) == set()
        # Mail below the first mark that the run stores now is history.
        _seed(m, "older", first.history_before - timedelta(days=30))
        assert await _ids(m, "AND " + import_window.history_sql("em")) == {"older"}
    finally:
        _drop(m)
