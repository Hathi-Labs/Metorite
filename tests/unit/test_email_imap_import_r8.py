"""R8 for task 5225: the SQL of the IMAP import range and of "Load older".

The hermetic half is ``test_email_imap_import.py``. This half runs the real
SQL against the phase-4-promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, under FORCE RLS, as the role
``acb_app_h3rls`` (NOSUPERUSER, NOBYPASSRLS).

1. ``folders._first_page_token`` reads the date of the row with the lowest UID
   as a number, in one folder, and never a row of another organization.
2. ``update_account(import_months=...)`` writes the new range. A mailbox with
   no range closes its setup. A stranger changes nothing.
3. ``create_account`` writes the range columns of a new IMAP mailbox.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_imap_import_r8.py -v -rs
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import email_ingestion.scheduler as sched
from acb_auth.roles import UserContext, UserRole
from email_ingestion.providers.imap import IMAPProvider
from gateway.routes.email import core
from gateway.routes.email.transport import accounts, folders
from sqlalchemy import text

from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _purge, _Store
from tests.unit.test_gmail_send_and_drafts import _account, _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


def _mailbox(p: Any, org: str) -> SimpleNamespace:
    owner = f"imap-{uuid.uuid4().hex[:8]}@t5225.test"
    aid = _account(p.admin_engine, org=org, owner=owner, provider="imap")
    return SimpleNamespace(
        p=p, admin=p.admin_engine, org=org, aid=aid, owner=owner,
        me=UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=org))


def _seed(m: SimpleNamespace, pmid: str, days: int, folder: str = "inbox") -> datetime:
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(days=days)
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id,"
            " folder, subject, from_address, to_addresses, received_at,"
            " organization_id) VALUES (CAST(:a AS uuid), :p, :f, 'S',"
            " '{}'::jsonb, '[]'::jsonb, :at, CAST(:o AS uuid))"),
            {"a": m.aid, "p": pmid, "f": folder, "at": at, "o": m.org})
    return at


def _drop(*boxes: SimpleNamespace) -> None:
    for m in boxes:
        with m.admin.begin() as c:
            c.execute(text("DELETE FROM email_messages WHERE account_id ="
                           " CAST(:a AS uuid)"), {"a": m.aid})
        _purge(m.admin, [m.aid])


def _row(m: SimpleNamespace, account_id: str | None = None) -> Any:
    with m.admin.connect() as c:
        return c.execute(text(
            "SELECT import_since, initial_sync_done, import_phase,"
            " import_reached_at, import_count, onboarding_done_at,"
            " organization_id::text AS org FROM email_accounts"
            " WHERE id = CAST(:a AS uuid)"),
            {"a": account_id or m.aid}).one()


async def test_the_older_pages_start_at_the_lowest_uid_of_the_folder(
        promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _mailbox(promoted, promoted.org_b)
    other = _mailbox(promoted, promoted.org_a)
    try:
        _seed(m, "12", 1)
        lowest = _seed(m, "3", 10, folder="INBOX")  # "12" sorts before "3" as text
        _seed(m, "40", 90)  # an old mail that a client moved in later
        sent = _seed(m, "Sent:2", 20, folder="sent")
        _seed(m, "Sent:9", 5, folder="sent")
        _seed(other, "1", 150)
        imap = IMAPProvider({})

        async def _token(aid: str, canon: str) -> str | None:
            async with core._tenant_session() as db:
                return await folders._first_page_token(
                    db, aid, canon, "imap", imap, None)

        async with _as_member(m):
            assert await _token(m.aid, "inbox") == imap.older_than_token(lowest)
            assert await _token(m.aid, "sent") == imap.older_than_token(sent)
            assert await _token(m.aid, "archive") is None
            assert await _token(other.aid, "inbox") is None
    finally:
        _drop(m, other)


async def test_a_new_range_writes_the_columns_and_a_stranger_changes_nothing(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    m = _mailbox(promoted, promoted.org_b)
    stranger = _mailbox(promoted, promoted.org_a)
    started: list[str] = []

    async def _refresh(account_id, *, organization_id=None):
        started.append(account_id)

    monkeypatch.setattr(sched, "refresh_account_sync", _refresh)
    try:
        with m.admin.begin() as c:
            # A mailbox from before EM-T6: no range, and its import ended.
            c.execute(text(
                "UPDATE email_accounts SET initial_sync_done = true,"
                " import_phase = 'done', import_count = 100,"
                " import_reached_at = now() WHERE id = CAST(:a AS uuid)"),
                {"a": m.aid})
        body = accounts.AccountUpdateModel(import_months=3)
        with pytest.raises(Exception) as caught:
            async with _as_member(stranger):
                await accounts.update_account(m.aid, body, user=stranger.me)
        assert getattr(caught.value, "status_code", None) == 404
        assert _row(m).initial_sync_done is True

        async with _as_member(m):
            model = await accounts.update_account(m.aid, body, user=m.me)
        row = _row(m)
        span = datetime.now(UTC) - row.import_since
        assert timedelta(days=89) < span < timedelta(days=91)
        assert (row.initial_sync_done, row.import_phase, row.import_reached_at,
                row.import_count) == (False, None, None, None)
        assert row.onboarding_done_at is not None, "no setup for an old mailbox"
        assert model.import_since and started == [m.aid]

        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET onboarding_done_at = NULL"
                           " WHERE id = CAST(:a AS uuid)"), {"a": m.aid})
        async with _as_member(m):
            await accounts.update_account(m.aid, body, user=m.me)
        assert _row(m).onboarding_done_at is None, "a setup that is open stays"
    finally:
        _drop(m, stranger)


@pytest.mark.parametrize(("months", "done", "phase"), [
    (0, True, "done"), (3, False, None)])
async def test_a_new_imap_mailbox_writes_its_range(
        promoted, app_engine, monkeypatch, months, done, phase):  # noqa: F811
    _assert_non_priv(app_engine)
    from acb_llm import key_store

    owner = f"new-{uuid.uuid4().hex[:8]}@t5225.test"
    m = SimpleNamespace(
        p=promoted, admin=promoted.admin_engine, org=promoted.org_b,
        me=UserContext(email=owner, role=UserRole.EMPLOYEE,
                       organization_id=promoted.org_b))

    async def _ok(*_a, **_k):
        return None

    monkeypatch.setattr(accounts, "_verify_imap_login", _ok)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    monkeypatch.setattr(sched, "refresh_account_sync", _ok)
    req = accounts.CreateAccountRequest(
        provider="imap", email_address=owner, import_months=months,
        credentials={k: "x" for k in (
            "imap_host", "imap_port", "imap_username", "imap_password",
            "smtp_host", "smtp_port")})
    created = None
    try:
        async with _as_member(m):
            created = await accounts.create_account(req, user=m.me)
        row = _row(m, created.id)
        assert (row.initial_sync_done, row.import_phase, row.org) == (
            done, phase, m.org)
        span = datetime.now(UTC) - row.import_since
        assert abs(span - timedelta(days=30 * months)) < timedelta(minutes=5)
    finally:
        if created is not None:
            _purge(m.admin, [created.id])
