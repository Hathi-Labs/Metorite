"""WS-17 HIST-3 (task 5264): the gate of the UI is the extend route with ``{}``.

Spec: ``project-docs/specs/email_app_master_plan.md`` §14.4.5b, "HIST-3 as
built". The UI sends ``POST /email/accounts/{id}/import/extend`` with the body
``{}`` to learn whether the extend act is on. This file pins what that request
does, so the UI cannot start to write by accident:

* the route answers 422 with the text that ``mailHistory.ts`` compares,
* no statement writes ``import_since`` or a ``history_*`` column,
* a member who does not manage the mailbox gets 404, and still no write.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import UserContext, UserRole
from acb_common.settings import get_settings
from fastapi import HTTPException
from gateway.routes.email.transport import import_history

ME = UserContext(email="m@hist-3.test", role=UserRole.EMPLOYEE,
                 organization_id="00000000-0000-0000-0000-0000000000a1")
AID = "a0000000-0000-4000-8000-000000000003"
UI_TEXT = "Send months or since, and not both."


def _db(monkeypatch, owner_row) -> list[str]:
    """A session that records each statement and answers the owner read."""
    sql: list[str] = []

    class _Db:
        async def execute(self, stmt, *_a, **_k):
            sql.append(str(stmt))
            return SimpleNamespace(fetchone=lambda: owner_row)

    @asynccontextmanager
    async def _session(*_a, **_k):
        yield _Db()

    async def _resolve(*_a, **_k):
        return AID

    monkeypatch.setattr(import_history, "_tenant_session", _session)
    monkeypatch.setattr(import_history, "resolve_account_filter", _resolve)
    monkeypatch.setattr(get_settings(), "email_history_extend", True, raising=False)
    return sql


def _writes(sql: list[str]) -> list[str]:
    return [s for s in sql if s.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))]


async def test_the_empty_body_answers_422_with_the_text_of_the_ui_and_writes_nothing(
        monkeypatch) -> None:
    row = SimpleNamespace(
        import_since=datetime.now(UTC) - timedelta(days=30), initial_sync_done=True,
        import_phase="done", stored_bytes=0, window_chosen_at=None)
    sql = _db(monkeypatch, row)
    with pytest.raises(HTTPException) as caught:
        await import_history.extend_import(AID, import_history.ExtendRequest(), user=ME)
    assert caught.value.status_code == 422
    assert caught.value.detail == UI_TEXT == import_history.ONE_START_DETAIL
    assert sql, "the owner read ran first"
    assert _writes(sql) == [], "the gate request never writes"
    for column in ("import_since", "history_before", "history_set_at"):
        assert not any(s.lstrip().upper().startswith("UPDATE") and column in s for s in sql)


async def test_a_member_who_does_not_manage_the_mailbox_gets_404_for_the_empty_body(
        monkeypatch) -> None:
    sql = _db(monkeypatch, None)
    with pytest.raises(HTTPException) as caught:
        await import_history.extend_import(AID, import_history.ExtendRequest(), user=ME)
    assert caught.value.status_code == 404
    assert _writes(sql) == []
