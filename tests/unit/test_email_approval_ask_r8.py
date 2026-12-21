"""The approval mark of a Needs Reply thread, on a real database (APR-2, R8).

Spec: ``email_app_master_plan.md`` §26.3 and §26.7 items 3 and 4 (task 6425).
The flag is ``EMAIL_APPROVAL_ASK_ORGS``. With the flag on and
``email.thread_status`` in ``on``, the ONE status request also asks the mark,
and a decided status write stores it in ``email_thread_status.approval_ask``.

Against a REAL Postgres, under FORCE RLS, as the non-privileged app role. With
no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is not a pass.
Only ``acb_llm.decide`` is a fake. The thread read, the owner's name, the
guard and the upsert are the real statements.

Mutations this file catches (R7):

* the migration leaves out the column -> ``test_the_column_is_a_nullable_boolean``;
* ``_upsert_thread_status`` drops the mark -> ``test_a_decided_needs_reply_with_the_mark_stores_true``;
* the writer names the column with the flag off ->
  ``test_a_write_with_the_flag_off_stores_null``;
* ``_read_status`` raises on a missing mark ->
  ``test_a_missing_answer_stores_null_and_the_status_still_writes``;
* ``_projection_of`` or ``_write_projection`` drops the mark ->
  ``test_the_resolver_projection_stores_the_mark``;
* another writer clears the column -> ``test_a_writer_with_no_mark_keeps_the_column``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_approval_ask_r8.py -v -rs
"""
# ruff: noqa: F811 -- `db` is a fixture that an import brings in.
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_llm as decide_mod
from sqlalchemy import text

from tests.unit.test_email_keep_separate import _account, _address, _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_read_tool_paging_r8 import ME, db  # noqa: F401

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
THEM = "buyer@sunrise-steel.example"
OWNER_NAME = "Meera Iyer"


# ── the switches ─────────────────────────────────────────────────────────────

def _clear() -> None:
    from acb_common import get_settings
    from gateway import decide_features as df

    get_settings.cache_clear()
    df._parse_modes.cache_clear()
    df._parse_orgs.cache_clear()
    df._cooldown_until.clear()


@pytest.fixture(autouse=True)
def _switches(monkeypatch):
    """The status runs on `decide` (`on`) for every org. Each test sets the
    approval flag itself."""
    monkeypatch.setenv("DECIDE_FEATURE_MODES", "email.thread_status=on")
    monkeypatch.setenv("DECIDE_FEATURE_ORGS", "*")
    monkeypatch.setenv("EMAIL_APPROVAL_ASK_ORGS", "")
    _clear()
    yield
    monkeypatch.undo()
    _clear()


def _flag(monkeypatch, value: str) -> None:
    monkeypatch.setenv("EMAIL_APPROVAL_ASK_ORGS", value)
    _clear()


class _Decide:
    """A fake ``acb_llm.decide``. It answers the status choice, and the
    approval boolean with ``p`` (or no answer when ``p`` is None)."""

    def __init__(self, status: str = "REPLY", p: float | None = 0.9) -> None:
        self.status, self.p = status, p
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, state, questions, **kwargs):
        self.calls.append({"state": state, "questions": questions})
        answers: dict[str, Any] = {"status": decide_mod.ChoiceAnswer(
            choice=self.status, probabilities=MappingProxyType({self.status: 0.9}),
            confidence=0.9)}
        if "approval" in questions and self.p is not None:
            answers["approval"] = decide_mod.BooleanAnswer(probability=self.p)
        return decide_mod.Decision(answers=MappingProxyType(answers), request_id="r1")


def _fake(monkeypatch, **kw) -> _Decide:
    fake = _Decide(**kw)
    monkeypatch.setattr(decide_mod, "decide", fake)
    return fake


# ── seeding and reading ──────────────────────────────────────────────────────

def _owner(db) -> None:
    """The member who owns the mailbox, with a display name."""
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid)) "
            "ON CONFLICT DO NOTHING"),
            {"e": ME, "n": OWNER_NAME, "o": db.org_b})


def _thread(db, box: str, *, cc_only: bool = False) -> tuple[str, str]:
    """One inbound mail that asks the owner to approve a payment. Returns
    ``(thread, message id)``."""
    thread = f"apr-{uuid.uuid4().hex[:8]}"
    me = _address(db.admin_engine, box)
    to = [{"email": "accounts@sunrise-steel.example"}] if cc_only else [{"email": me}]
    cc = [{"email": me}] if cc_only else []
    with db.admin_engine.begin() as c:
        mid = str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, from_address, to_addresses, cc_addresses, "
            "subject, body_text, received_at, organization_id) VALUES "
            "(CAST(:a AS uuid), :p, :t, 'inbox', CAST(:frm AS jsonb), "
            "CAST(:to AS jsonb), CAST(:cc AS jsonb), :s, :b, now() - interval '1 hour', "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": box, "p": f"apr-{uuid.uuid4().hex[:10]}", "t": thread,
             "frm": json.dumps({"email": THEM, "name": "Sunrise Steel Accounts"}),
             "to": json.dumps(to), "cc": json.dumps(cc),
             "s": "Payment approval for invoice 4471",
             "b": f"{OWNER_NAME}, please approve the payment of Rs 4.2 lakh "
                  "for invoice 4471 so we can release the order.",
             "o": db.org_b}).scalar_one())
    return thread, mid


def _row(db, box: str, thread: str) -> Any:
    with db.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT status, reason, approval_ask FROM email_thread_status "
            "WHERE account_id = CAST(:a AS uuid) AND thread_id = :t"),
            {"a": box, "t": thread}).one_or_none()


@asynccontextmanager
async def _session(db):
    from gateway.routes.email.core import _tenant_session

    async with _as_member(db, db.org_b), _tenant_session() as s:
        yield s


async def _recompute(db, box: str, thread: str) -> Any:
    """The status ask of a thread, read, ask and write, as the backfill runs it."""
    from gateway.routes.email.automation import replyzero

    async with _session(db) as s:
        return await replyzero.recompute_thread_status(
            s, box, thread, trigger="inbound", acc_email=_address(db.admin_engine, box))


# ── R8 ───────────────────────────────────────────────────────────────────────

def test_the_column_is_a_nullable_boolean(db) -> None:
    """§26.3 item 1: nullable, no default, no index. The migration is found by
    its content, never by its number (R1)."""
    found = [p for p in (ROOT / "infra" / "postgres").glob("*.sql")
             if "ADD COLUMN IF NOT EXISTS approval_ask BOOLEAN" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    with db.admin_engine.connect() as c:
        col = c.execute(text(
            "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = 'email_thread_status' AND column_name = 'approval_ask'")).one()
        indexed = c.execute(text(
            "SELECT count(*) FROM pg_indexes WHERE tablename = 'email_thread_status' "
            "AND indexdef ILIKE '%approval_ask%'")).scalar_one()
    assert (col.data_type, col.is_nullable, col.column_default) == ("boolean", "YES", None)
    assert indexed == 0


async def test_a_decided_needs_reply_with_the_mark_stores_true(db, monkeypatch) -> None:
    """§26.7 items 1 and 3: one request with both questions, the owner's
    name in the state, and `true` in the row."""
    _flag(monkeypatch, db.org_b)
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    _owner(db)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box)

    assert await _recompute(db, box, thread) == ("NEEDS_REPLY", "Needs Reply")

    (call,) = fake.calls
    assert set(call["questions"]) == {"status", "approval"}
    assert call["state"]["mailbox_owner"]["name"] == OWNER_NAME
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", True)


async def test_a_mark_under_the_bar_stores_false(db, monkeypatch) -> None:
    _flag(monkeypatch, "*")
    _fake(monkeypatch, status="REPLY", p=0.4)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box, cc_only=True)
    await _recompute(db, box, thread)
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", False)


async def test_a_write_with_the_flag_off_stores_null(db, monkeypatch) -> None:
    """§26.7 items 2 and 3: the old request, and NULL in the row."""
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    _owner(db)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box)

    await _recompute(db, box, thread)

    (call,) = fake.calls
    assert set(call["questions"]) == {"status"}
    assert "name" not in call["state"]["mailbox_owner"]
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", None)


async def test_a_flag_for_another_org_stores_null(db, monkeypatch) -> None:
    _flag(monkeypatch, db.org_a)
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box)
    await _recompute(db, box, thread)
    assert set(fake.calls[0]["questions"]) == {"status"}
    assert _row(db, box, thread).approval_ask is None


async def test_a_missing_answer_stores_null_and_the_status_still_writes(
    db, monkeypatch,
) -> None:
    """§26.7 item 4: the mark is NULL, and the status row still writes."""
    _flag(monkeypatch, db.org_b)
    fake = _fake(monkeypatch, status="REPLY", p=None)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box)

    assert await _recompute(db, box, thread) == ("NEEDS_REPLY", "Needs Reply")

    assert set(fake.calls[0]["questions"]) == {"status", "approval"}
    row = _row(db, box, thread)
    assert (row.status, row.reason, row.approval_ask) == (
        "NEEDS_REPLY", "Inbound — REPLY", None)


async def test_a_later_decided_write_replaces_the_mark(db, monkeypatch) -> None:
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box)
    _fake(monkeypatch, status="REPLY", p=0.9)
    await _recompute(db, box, thread)
    _fake(monkeypatch, status="REPLY", p=None)
    await _recompute(db, box, thread)
    assert _row(db, box, thread).approval_ask is None


async def test_a_writer_with_no_mark_keeps_the_column(db, monkeypatch) -> None:
    """§26.3 item 4: a writer with no mark (here a projection of a plain
    rule match) does not name the column, so the stored mark stays."""
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    await _recompute(db, box, thread)
    with db.admin_engine.connect() as c:
        message = c.execute(text(
            "SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid}).one()
    match = {"rule": {"system_type": "AWAITING_REPLY", "name": "Awaiting Reply"},
             "reason": "ai"}
    async with _session(db) as s:
        await replyzero.project_reply_status_from_matches(s, box, message, [match])
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("AWAITING", True)


async def test_the_resolver_projection_stores_the_mark(db, monkeypatch) -> None:
    """§26.3 item 3: the path of the rules runner. `_determined_matches`
    holds the mark, and `_projection_of` and `_write_projection` take it to
    the writer."""
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    with db.admin_engine.connect() as c:
        message = c.execute(text(
            "SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid}).one()
    target = {"id": None, "name": "Needs Reply", "system_type": "REPLY"}
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread, "REPLY", target, [], approval=True)
        await replyzero.project_reply_status_from_matches(s, box, message, matches)
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", True)

    # The same write with the flag off stores no mark.
    thread2, mid2 = _thread(db, box)
    _flag(monkeypatch, "")
    with db.admin_engine.connect() as c:
        message2 = c.execute(text(
            "SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid2}).one()
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread2, "REPLY", target, [], approval=True)
        await replyzero.project_reply_status_from_matches(s, box, message2, matches)
    row = _row(db, box, thread2)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", None)
