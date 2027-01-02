"""The approval mark of a Needs Reply thread, on a real database (APR-2, R8).

Spec: ``email_app_master_plan.md`` §26.3 and §26.7 items 3 and 4 (task 6425).
The flag is ``EMAIL_APPROVAL_ASK_ORGS``. With the flag on and
``email.thread_status`` in ``on``, the ONE status request also asks the mark,
and a decided status write stores it in ``email_thread_status.approval_ask``.

Against a REAL Postgres, under FORCE RLS, as the non-privileged app role. With
no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is not a pass.
Only the transport is a fake (``console_resolve.decide_on_console``), so the
real ``acb_llm.decide`` and its parse run. The thread read, the owner's name,
the guard and the upsert are the real statements.

Mutations this file catches (R7):

* the migration leaves out the column -> ``test_the_column_is_a_nullable_boolean``;
* ``_upsert_thread_status`` drops the mark -> ``test_a_decided_needs_reply_with_the_mark_stores_true``;
* the writer names the column with the flag off ->
  ``test_a_write_with_the_flag_off_stores_null``;
* a partial answer writes a status (§26.2 item 7, amended) ->
  ``test_a_missing_or_unreadable_mark_writes_nothing``;
* ``_projection_of`` or ``_write_projection`` drops the mark ->
  ``test_the_resolver_projection_stores_the_mark``;
* another writer clears the column, or a plain rule match keeps an old TRUE
  -> ``test_a_writer_with_no_mark_keeps_the_column``;
* the fallback of ``_resolve_on`` keeps an old TRUE (§26.3 item 6) ->
  ``test_the_fallback_of_the_resolver_clears_an_old_mark``;
* the job path drops the mark of a decided status ->
  ``test_the_job_path_stores_the_decided_mark``;
* an automated write clears the mark of a held row ->
  ``test_a_held_row_keeps_its_mark``;
* an old TRUE stays when the owner's side sent last (§26.2 item 8) ->
  ``test_the_job_path_clears_an_old_mark_when_the_owners_side_sent_last``;
* the hold of Mark done keeps the mark of a row that is not held (§26.3
  item 6, the APR-2 review) -> ``test_a_row_that_is_not_held_loses_its_mark``;
* ``needs_reply_threads`` or the cut of ``needs._email`` drops a marked
  thread behind 15 older ones, or the card loses its why line (APR-3,
  §26.7 APR-3 items 1 and 2) ->
  ``test_a_marked_thread_newer_than_15_threads_reaches_the_feed``;
* the facet ``approval``, the list filter or the search filter reads a
  wrong row, or reads with the flag off (APR-4, §26.7 APR-4 items 1 and 2)
  -> ``test_the_facet_and_the_filter_read_the_marked_threads``;
* a mark on a thread with another status shows in My Day, the facet or a
  filter (§26.3 item 5, the APR-3 review) ->
  ``test_a_mark_on_a_closed_thread_shows_nowhere``;
* the facet counts threads, not mails (the APR-4 review, P3) ->
  ``test_the_facet_counts_the_mails_of_a_marked_thread``;
* the count or the filter takes the member's own sent reply, so the chip of
  "all" differs from its list, or the chip shows in Sent (APR-4 review 3) ->
  ``test_the_chip_counts_and_lists_only_received_mail``;
* a colleague ask asks no mark, or its request holds no recipients (APR-6,
  §26.7 APR-6 item 5) -> ``test_a_colleague_ask_stores_the_mark_and_reads_first``;
* the mark of a colleague ask stays after the owner's reply, or after a
  colleague's "approved" mail (APR-6 item 6) ->
  ``test_the_owners_reply_removes_the_mark_of_a_colleague_ask`` and
  ``test_a_colleague_mail_that_says_approved_removes_the_mark``;
* a colleague ask with the status AWAITING shows a mark (APR-6 item 7) ->
  ``test_an_awaiting_colleague_thread_shows_no_mark``;
* a forced AWAITING keeps the mark (APR-6 item 8, §26.3 item 6) ->
  ``test_the_owners_reply_removes_the_mark_of_a_colleague_ask``;
* a saved or a discarded draft hides the ask of a colleague, or voids the
  write after the owner's reply (tasks 7164 and 7253) ->
  ``test_a_draft_does_not_change_the_mark_of_a_colleague_ask``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_approval_ask_r8.py -v -rs
"""

# ruff: noqa: F811 -- `db` is a fixture that an import brings in.
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_email_draft_status_r8 import _save_draft, _trash
from tests.unit.test_email_keep_separate import _account, _address, _as_member, _mail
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
    monkeypatch.setenv("DECIDE_ENABLED", "true")
    monkeypatch.setenv("EMAIL_APPROVAL_ASK_ORGS", "")
    _clear()
    yield
    monkeypatch.undo()
    _clear()


def _flag(monkeypatch, value: str) -> None:
    monkeypatch.setenv("EMAIL_APPROVAL_ASK_ORGS", value)
    _clear()


#: The ``approval`` answer that :class:`_Console` sends with no number.
MISSING, NO_PROBABILITY = "missing", "no probability"


class _Console:
    """A fake ``console_resolve.decide_on_console``: the wire of the Console
    door. It answers 200 with the status choice, and with the approval
    boolean at ``p`` when the request asks it. ``p`` may be ``MISSING`` (no
    answer) or ``NO_PROBABILITY`` (a boolean with no probability). A
    ``status`` of None sends no status answer."""

    def __init__(self, status: str | None = "REPLY", p: Any = 0.9) -> None:
        self.status, self.p = status, p
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, payload, **kwargs):
        self.calls.append(payload)
        answers: dict[str, Any] = {}
        if self.status is not None:
            answers["status"] = {
                "type": "choice",
                "choice": self.status,
                "probabilities": {self.status: 0.9},
                "confidence": 0.9,
            }
        if "approval" in payload["questions"] and self.p != MISSING:
            answers["approval"] = {"type": "boolean"}
            if self.p != NO_PROBABILITY:
                answers["approval"]["probability"] = self.p
        return 200, {"answers": answers, "request_id": "r1"}


def _fake(monkeypatch, **kw) -> _Console:
    from acb_auth import console_resolve

    fake = _Console(**kw)
    monkeypatch.setattr(console_resolve, "decide_on_console", fake)
    return fake


# ── seeding and reading ──────────────────────────────────────────────────────


def _owner(db) -> None:
    """The member who owns the mailbox, with a display name."""
    with db.admin_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid)) "
                "ON CONFLICT DO NOTHING"
            ),
            {"e": ME, "n": OWNER_NAME, "o": db.org_b},
        )


def _thread(db, box: str, *, cc_only: bool = False) -> tuple[str, str]:
    """One inbound mail that asks the owner to approve a payment. Returns
    ``(thread, message id)``."""
    thread = f"apr-{uuid.uuid4().hex[:8]}"
    me = _address(db.admin_engine, box)
    to = [{"email": "accounts@sunrise-steel.example"}] if cc_only else [{"email": me}]
    cc = [{"email": me}] if cc_only else []
    with db.admin_engine.begin() as c:
        mid = str(
            c.execute(
                text(
                    "INSERT INTO email_messages (account_id, provider_message_id, "
                    "thread_id, folder, from_address, to_addresses, cc_addresses, "
                    "subject, body_text, received_at, organization_id) VALUES "
                    "(CAST(:a AS uuid), :p, :t, 'inbox', CAST(:frm AS jsonb), "
                    "CAST(:to AS jsonb), CAST(:cc AS jsonb), :s, :b, now() - interval '1 hour', "
                    "CAST(:o AS uuid)) RETURNING id"
                ),
                {
                    "a": box,
                    "p": f"apr-{uuid.uuid4().hex[:10]}",
                    "t": thread,
                    "frm": json.dumps({"email": THEM, "name": "Sunrise Steel Accounts"}),
                    "to": json.dumps(to),
                    "cc": json.dumps(cc),
                    "s": "Payment approval for invoice 4471",
                    "b": f"{OWNER_NAME}, please approve the payment of Rs 4.2 lakh "
                    "for invoice 4471 so we can release the order.",
                    "o": db.org_b,
                },
            ).scalar_one()
        )
    return thread, mid


def _reply(db, box: str, thread: str) -> str:
    """The owner's answer in ``thread``, newer than the ask, so the owner's
    side sent last. Returns the message id."""
    me = _address(db.admin_engine, box)
    with db.admin_engine.begin() as c:
        return str(
            c.execute(
                text(
                    "INSERT INTO email_messages (account_id, provider_message_id, "
                    "thread_id, folder, from_address, to_addresses, cc_addresses, "
                    "subject, body_text, received_at, organization_id) VALUES "
                    "(CAST(:a AS uuid), :p, :t, 'sent', CAST(:frm AS jsonb), "
                    "CAST(:to AS jsonb), '[]'::jsonb, :s, :b, now() - interval '10 minutes', "
                    "CAST(:o AS uuid)) RETURNING id"
                ),
                {
                    "a": box,
                    "p": f"apr-{uuid.uuid4().hex[:10]}",
                    "t": thread,
                    "frm": json.dumps({"email": me, "name": OWNER_NAME}),
                    "to": json.dumps([{"email": THEM}]),
                    "s": "Re: Payment approval for invoice 4471",
                    "b": "I will check it with finance today and come back to you.",
                    "o": db.org_b,
                },
            ).scalar_one()
        )


def _message(db, mid: str) -> Any:
    with db.admin_engine.connect() as c:
        return c.execute(
            text("SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid}
        ).one()


def _reply_rule(db, box: str, name: str = "Needs Reply", key: str = "REPLY") -> dict[str, Any]:
    """One enabled conversation rule of the mailbox: Needs Reply by default.
    Returns its plain rule match, as the per-message pick gives it."""
    with db.admin_engine.begin() as c:
        rid = str(
            c.execute(
                text(
                    "INSERT INTO email_rules (account_id, name, instructions, enabled, "
                    "system_type, organization_id) VALUES (CAST(:a AS uuid), :n, "
                    "'Mail that needs my answer', true, :k, CAST(:o AS uuid)) RETURNING id"
                ),
                {"a": box, "n": name, "k": key, "o": db.org_b},
            ).scalar_one()
        )
        c.execute(
            text(
                "INSERT INTO email_actions (rule_id, type, label, organization_id) "
                "VALUES (CAST(:r AS uuid), 'LABEL', :n, CAST(:o AS uuid))"
            ),
            {"r": rid, "n": name, "o": db.org_b},
        )
    return {
        "rule": {"id": rid, "name": name, "system_type": key},
        "reason": "rule match",
    }


def _status_row(db, box: str, thread: str, mid: str) -> None:
    """A stored status from an earlier ask, with no mark."""
    with db.admin_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO email_thread_status (account_id, thread_id, status, "
                "last_message_id, last_message_at, reason, organization_id) VALUES "
                "(CAST(:a AS uuid), :t, 'AWAITING', CAST(:m AS uuid), now() - interval '2 hours', "
                "'Earlier — AWAITING_REPLY', CAST(:o AS uuid))"
            ),
            {"a": box, "t": thread, "m": mid, "o": db.org_b},
        )


def _row(db, box: str, thread: str) -> Any:
    with db.admin_engine.connect() as c:
        return c.execute(
            text(
                "SELECT status, reason, approval_ask FROM email_thread_status "
                "WHERE account_id = CAST(:a AS uuid) AND thread_id = :t"
            ),
            {"a": box, "t": thread},
        ).one_or_none()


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
            s, box, thread, trigger="inbound", acc_email=_address(db.admin_engine, box)
        )


# ── R8 ───────────────────────────────────────────────────────────────────────


def test_the_column_is_a_nullable_boolean(db) -> None:
    """§26.3 item 1: nullable, no default, no index. The migration is found by
    its content, never by its number (R1)."""
    found = [
        p
        for p in (ROOT / "infra" / "postgres").glob("*.sql")
        if "ADD COLUMN IF NOT EXISTS approval_ask BOOLEAN" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, found
    with db.admin_engine.connect() as c:
        col = c.execute(
            text(
                "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = 'email_thread_status' AND column_name = 'approval_ask'"
            )
        ).one()
        indexed = c.execute(
            text(
                "SELECT count(*) FROM pg_indexes WHERE tablename = 'email_thread_status' "
                "AND indexdef ILIKE '%approval_ask%'"
            )
        ).scalar_one()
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


@pytest.mark.parametrize("answer", [MISSING, NO_PROBABILITY])
async def test_a_missing_or_unreadable_mark_writes_nothing(db, monkeypatch, answer) -> None:
    """§26.2 item 7 and §26.7 item 4 (amended 2026-12-21): the real parse
    refuses the whole answer, so the ask is no decision (D-EM-8). The stored
    row does not change, and a later cycle asks again."""
    _flag(monkeypatch, db.org_b)
    fake = _fake(monkeypatch, status="REPLY", p=answer)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    _status_row(db, box, thread, mid)
    before = _row(db, box, thread)

    assert await _recompute(db, box, thread) is None

    assert set(fake.calls[0]["questions"]) == {"status", "approval"}
    assert _row(db, box, thread) == before
    assert (before.status, before.approval_ask) == ("AWAITING", None)


async def test_a_later_decided_write_replaces_the_mark(db, monkeypatch) -> None:
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _mid = _thread(db, box)
    _fake(monkeypatch, status="REPLY", p=0.9)
    await _recompute(db, box, thread)
    assert _row(db, box, thread).approval_ask is True
    _fake(monkeypatch, status="REPLY", p=0.2)
    await _recompute(db, box, thread)
    assert _row(db, box, thread).approval_ask is False


async def test_a_writer_with_no_mark_keeps_the_column(db, monkeypatch) -> None:
    """§26.3 item 4: a writer with no mark (Mark done, Fix and the others
    call the writer so) does not name the column, so the stored mark stays.
    §26.3 item 6: a projection of a plain rule match names it, and writes
    NULL."""
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    await _recompute(db, box, thread)
    with db.admin_engine.connect() as c:
        message = c.execute(
            text("SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid}
        ).one()
    async with _session(db) as s:
        assert await replyzero._upsert_thread_status(
            s, box, thread, "AWAITING", message.id, message.received_at, "Fix correction"
        )
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("AWAITING", True)

    match = {"rule": {"system_type": "AWAITING_REPLY", "name": "Awaiting Reply"}, "reason": "ai"}
    async with _session(db) as s:
        await replyzero.project_reply_status_from_matches(s, box, message, [match])
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("AWAITING", None)


async def test_the_resolver_projection_stores_the_mark(db, monkeypatch) -> None:
    """§26.3 item 3: the path of the rules runner. `_determined_matches`
    holds the mark, and `_projection_of` and `_write_projection` take it to
    the writer."""
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    with db.admin_engine.connect() as c:
        message = c.execute(
            text("SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid}
        ).one()
    target = {"id": None, "name": "Needs Reply", "system_type": "REPLY"}
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread, "REPLY", target, [], approval=True
        )
        await replyzero.project_reply_status_from_matches(s, box, message, matches)
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", True)

    # The same write with the flag off stores no mark.
    thread2, mid2 = _thread(db, box)
    _flag(monkeypatch, "")
    with db.admin_engine.connect() as c:
        message2 = c.execute(
            text("SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mid2}
        ).one()
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread2, "REPLY", target, [], approval=True
        )
        await replyzero.project_reply_status_from_matches(s, box, message2, matches)
    row = _row(db, box, thread2)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", None)


async def test_the_job_path_clears_an_old_mark_when_the_owners_side_sent_last(
    db,
    monkeypatch,
) -> None:
    """APR-2 fix round 2 (§26.2 item 8). A row holds ``approval_ask = true``.
    The owner answers, so the owner's side sent last. The job path (read,
    ask, ``_determined_matches``, projection) gets REPLY and writes
    NEEDS_REPLY. The request asks no mark, and the column is NULL after."""
    from gateway.routes.email.automation import approval_ask as apr
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    target = {"id": None, "name": "Needs Reply", "system_type": "REPLY"}
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread, "REPLY", target, [], approval=True
        )
        await replyzero.project_reply_status_from_matches(s, box, _message(db, mid), matches)
    assert _row(db, box, thread).approval_ask is True

    reply = _reply(db, box, thread)
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    async with _session(db) as s:
        read = await replyzero.read_job_status(s, box, _message(db, reply))
    assert read is not None and read.ctx.our_side_last is True
    # The ask takes no session, but it runs for the member's org, as the job does.
    async with _as_member(db, db.org_b):
        verdict = await replyzero.ask_thread_status(read)
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread, verdict[0], target, [], **apr.carry(verdict)
        )
        await replyzero.project_reply_status_from_matches(s, box, _message(db, reply), matches)

    (call,) = fake.calls
    assert set(call["questions"]) == {"status"}
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", None)


@pytest.mark.parametrize("ask", ["no_rule_for_the_status", "ask_error", "process_past"])
async def test_the_fallback_of_the_resolver_clears_an_old_mark(db, monkeypatch, ask) -> None:
    """APR-2 fix round 3 (§26.3 item 6), the verifier's case. A row holds
    NEEDS_REPLY with ``approval_ask = true``, and the owner answers. The only
    rule is REPLY. The decided status has no enabled rule (AWAITING_REPLY),
    the ask fails, or the ask is undecided. Then the plain rule match
    writes NEEDS_REPLY, and the column must be NULL."""
    from gateway.routes.email.automation import approval_ask as apr
    from gateway.routes.email.automation import replyzero
    from gateway.routes.email.automation.engine import DecisionUnavailable

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule_match = _reply_rule(db, box)
    thread, mid = _thread(db, box)
    target = {"id": None, "name": "Needs Reply", "system_type": "REPLY"}
    async with _session(db) as s:
        matches = await replyzero._determined_matches(
            s, None, box, thread, "REPLY", target, [], approval=True
        )
        await replyzero.project_reply_status_from_matches(s, box, _message(db, mid), matches)
    assert _row(db, box, thread).approval_ask is True

    message = _message(db, _reply(db, box, thread))
    fake = _fake(monkeypatch, status=None if ask == "process_past" else "AWAITING_REPLY")
    if ask == "ask_error":

        async def _fail(*_a, **_kw):
            raise RuntimeError("the ask failed")

        monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _fail)
    async with _session(db) as s:
        first = await replyzero.read_status_first(s, box, message)
    assert first is not None and first.conversation and set(first.rules) == {"REPLY"}
    assert first.seen.approval is apr.CLEAR
    async with _as_member(db, db.org_b):
        if ask == "process_past":
            # The Console answers no `status`, so the real parse voids it.
            with pytest.raises(DecisionUnavailable):
                await replyzero.ask_status_first(first)
            status = None
        else:
            status = await replyzero.ask_status_first(first)
    async with _session(db) as s:
        if status is None:
            # The runner skips the row (D-EM-8). A re-run, such as Process
            # past, projects the raw per-message match.
            resolved = [rule_match]
        else:
            resolved = await replyzero._resolve_on(
                s, box, message, [rule_match], provider=None, first=first, status=status
            )
            assert resolved == [rule_match]
        await replyzero.project_reply_status_from_matches(s, box, message, resolved)

    if ask != "ask_error":
        (call,) = fake.calls
        assert set(call["questions"]) == {"status"}
    row = _row(db, box, thread)
    assert (row.status, row.reason, row.approval_ask) == ("NEEDS_REPLY", "rule match", None)


@pytest.mark.parametrize(("p", "mark"), [(0.9, True), (0.2, False)])
async def test_the_job_path_stores_the_decided_mark(db, monkeypatch, p, mark) -> None:
    """Fix round 4: the ONE production path that writes TRUE. The other party
    sent last, and the thread is a conversation. ``read_status_first``, then
    ``ask_status_first`` (a JobStatus), then ``_resolve_on`` with the only
    rule REPLY, then the projection. The row stores the decided mark."""
    from gateway.routes.email.automation import approval_ask as apr
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule_match = _reply_rule(db, box)
    thread, mid = _thread(db, box)
    _status_row(db, box, thread, mid)
    message = _message(db, mid)
    fake = _fake(monkeypatch, status="REPLY", p=p)
    async with _session(db) as s:
        first = await replyzero.read_status_first(s, box, message)
    assert first is not None and first.conversation and set(first.rules) == {"REPLY"}
    assert isinstance(first.seen.approval, apr.ApprovalAsk)
    async with _as_member(db, db.org_b):
        status = await replyzero.ask_status_first(first)
    assert status.verdict == ("REPLY", True) and status.verdict.approval is mark
    async with _session(db) as s:
        resolved = await replyzero._resolve_on(
            s, box, message, [rule_match], provider=None, first=first, status=status
        )
        await replyzero.project_reply_status_from_matches(s, box, message, resolved)

    (call,) = fake.calls
    assert set(call["questions"]) == {"status", "approval"}
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", mark)


async def test_a_held_row_keeps_its_mark(db, monkeypatch) -> None:
    """Fix round 4 (task 3995 with APR-2): the member marked the thread done,
    and the row holds a fresh TRUE. An automated projection runs on the held
    row. The row keeps DONE, and the column stays TRUE."""
    from gateway.routes.email.automation import mark_done, replyzero

    _flag(monkeypatch, db.org_b)
    monkeypatch.setenv("EMAIL_MARK_DONE_ORGS", db.org_b)
    _clear()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    with db.admin_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO email_thread_status (account_id, thread_id, status, "
                "last_message_id, last_message_at, reason, approval_ask, organization_id) "
                "VALUES (CAST(:a AS uuid), :t, 'DONE', CAST(:m AS uuid), now(), :r, true, "
                "CAST(:o AS uuid))"
            ),
            {"a": box, "t": thread, "m": mid, "r": mark_done.MANUAL_DONE_REASON, "o": db.org_b},
        )
    match = {"rule": {"system_type": "REPLY", "name": "Needs Reply"}, "reason": "rule match"}
    async with _session(db) as s:
        await replyzero.project_reply_status_from_matches(s, box, _message(db, mid), [match])
    row = _row(db, box, thread)
    assert (row.status, row.reason, row.approval_ask) == (
        "DONE",
        mark_done.MANUAL_DONE_REASON,
        True,
    )


@pytest.mark.parametrize("held_before", ["needs_reply", "hold_ended"])
async def test_a_row_that_is_not_held_loses_its_mark(db, monkeypatch, held_before) -> None:
    """The twin of ``test_a_held_row_keeps_its_mark`` (APR-2 review P3). Mark
    done is on, and the row holds TRUE, but the row is not held: a plain
    NEEDS_REPLY, or a Mark done whose hold a newer mail ended. A plain rule
    match then writes NEEDS_REPLY, and the column is NULL."""
    from gateway.routes.email.automation import mark_done, replyzero

    _flag(monkeypatch, db.org_b)
    monkeypatch.setenv("EMAIL_MARK_DONE_ORGS", db.org_b)
    _clear()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _thread(db, box)
    status, reason = (
        ("NEEDS_REPLY", "Earlier — REPLY")
        if held_before == "needs_reply"
        else ("DONE", mark_done.MANUAL_DONE_REASON)
    )
    with db.admin_engine.begin() as c:
        # The anchor is older than the mail of the other party, so a DONE row
        # is no longer held (`mark_done.held_sql`).
        c.execute(
            text(
                "INSERT INTO email_thread_status (account_id, thread_id, status, "
                "last_message_id, last_message_at, reason, approval_ask, organization_id) "
                "VALUES (CAST(:a AS uuid), :t, :s, CAST(:m AS uuid), now() - interval '2 hours', "
                ":r, true, CAST(:o AS uuid))"
            ),
            {"a": box, "t": thread, "s": status, "m": mid, "r": reason, "o": db.org_b},
        )
    match = {"rule": {"system_type": "REPLY", "name": "Needs Reply"}, "reason": "rule match"}
    async with _session(db) as s:
        await replyzero.project_reply_status_from_matches(s, box, _message(db, mid), [match])
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", None)


# ── APR-3: the read order of My Day (§26.4 items 1 to 3) ─────────────────────


def _waiting(
    db, box: str, subject: str, at: datetime, *, mark: bool | None, status: str = "NEEDS_REPLY"
) -> str:
    """One inbound mail and its *status* row (NEEDS_REPLY by default) with the
    mark *mark*. Returns the thread id."""
    thread = f"apr3-{uuid.uuid4().hex[:10]}"
    me = _address(db.admin_engine, box)
    with db.admin_engine.begin() as c:
        mid = c.execute(
            text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "folder, from_address, to_addresses, subject, body_text, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :p, :t, 'inbox', "
                "CAST(:frm AS jsonb), CAST(:to AS jsonb), :s, 'b', :r, CAST(:o AS uuid)) "
                "RETURNING id"
            ),
            {
                "a": box,
                "p": f"apr3-{uuid.uuid4().hex[:10]}",
                "t": thread,
                "frm": json.dumps({"email": THEM, "name": "Sunrise Steel Accounts"}),
                "to": json.dumps([{"email": me}]),
                "s": subject,
                "r": at,
                "o": db.org_b,
            },
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO email_thread_status (account_id, thread_id, status, "
                "last_message_id, last_message_at, reason, approval_ask, organization_id) "
                "VALUES (CAST(:a AS uuid), :t, :st, :m, :r, 'Auto-classified', "
                ":mark, CAST(:o AS uuid))"
            ),
            {"a": box, "t": thread, "st": status, "m": mid, "r": at, "mark": mark, "o": db.org_b},
        )
    return thread


async def test_a_marked_thread_newer_than_15_threads_reaches_the_feed(db, monkeypatch) -> None:
    """§26.7 APR-3 items 1 and 2, with the real ``needs_reply_threads``, the
    real ``needs._email`` and the real card builder. BOX holds 16 older
    threads with no mark, one newer thread with the mark FALSE, and the
    newest thread with the mark. TWO holds 15 older threads with no mark, so
    the cut of the provider must choose too."""
    from acb_auth.permissions import EffectiveAccess
    from acb_auth.roles import UserContext, UserRole
    from gateway.routes.email import digest
    from gateway.routes.shell import feed, feed_rank
    from gateway.routes.shell import needs as shell

    monkeypatch.setattr(shell, "MAILBOX_TIMEOUT_S", 30.0)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    two = _account(db.admin_engine, org=db.org_b, owner=ME)
    now = datetime.now(UTC)
    for n in range(16):
        _waiting(db, box, f"Old {n}", now - timedelta(days=20 - n), mark=None)
    for n in range(15):
        _waiting(db, two, f"Older {n}", now - timedelta(days=40 - n), mark=None)
    _waiting(db, box, "Not an ask", now - timedelta(hours=3), mark=False)
    ask = _waiting(db, box, "Approve PO 7781", now - timedelta(hours=2), mark=True)
    user = UserContext(
        email=ME,
        role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset({"feature:email"})),
    )
    ask_id = f"email:{box}:{ask}"

    async def run() -> tuple[list[dict[str, Any]], Any]:
        async with _as_member(db, db.org_b):
            threads = await digest.needs_reply_threads(user, box, shell.PER_APP)
            found = await shell._email(user)
            return threads, found

    # The flag off: the read of before, the oldest first, so the mark is cut.
    threads, found = await run()
    assert ask not in [t["thread_id"] for t in threads]
    assert not any("approval_ask" in t for t in threads)
    assert ask_id not in [r["id"] for r in found.rows]

    _flag(monkeypatch, db.org_b)
    threads, found = await run()
    assert threads[0]["thread_id"] == ask and threads[0]["approval_ask"] is True
    assert [t["approval_ask"] for t in threads[1:]] == [False] * (shell.PER_APP - 1)
    rows = [r["id"] for r in found.rows]
    assert len(rows) == shell.PER_APP and ask_id in rows
    # The needs view keeps its order: the oldest first, so the newest is last.
    assert rows[-1] == ask_id
    signal = next(s for s in found.signals() if s.signal_id == ask_id)
    assert signal.facts["approval_ask"] is True
    utc = ZoneInfo("UTC")
    [made] = feed.build_cards([signal], now, utc, now.astimezone(utc).date())
    at = datetime.fromisoformat(str(signal.at)).astimezone(utc)
    when = "today" if at.date() == now.date() else "yesterday"
    assert made["why_key"] == "approval_asked"
    assert made["why"] == f"Asks for your approval. Asked {when} at {at:%H:%M}."
    assert made["score"] == feed_rank.BASE["needs_reply"] + feed_rank.APPROVAL_WEIGHT == 53


# ── APR-4: the facet and the filter of Email (§26.4 item 5) ─────────────────


def _member(db) -> Any:
    from acb_auth.permissions import EffectiveAccess
    from acb_auth.roles import UserContext, UserRole

    return UserContext(
        email=ME,
        role=UserRole.EMPLOYEE,
        organization_id=db.org_b,
        access=EffectiveAccess(role_granted=frozenset({"feature:email"})),
    )


async def _email_reads(db, user: Any, box: str, folder: str = "INBOX") -> dict[str, Any]:
    """The facets of the mailbox, its list and its search with and without
    ``approval=true``, in *folder*, as the member, with the real statements."""
    from gateway.routes.email.transport import messages, search

    from tests.unit.test_email_approval_filter import _list_args, _search_args

    list_args = _list_args(account_id=box, folder=folder, collapse=False, user=user)
    search_args = _search_args(account_id=box, folder=folder.lower(), user=user)
    async with _as_member(db, db.org_b):
        return {
            "facets": await messages.message_facets(account_id=box, folder=folder, user=user),
            "list": await messages.list_messages(**list_args),
            "list_approval": await messages.list_messages(**list_args, approval=True),
            "search": await search.search_messages(**search_args),
            "search_approval": await search.search_messages(**search_args, approval=True),
        }


def _threads(page: dict[str, Any]) -> set[str]:
    return {e["thread_id"] for e in page["emails"]}


async def test_the_facet_and_the_filter_read_the_marked_threads(db, monkeypatch) -> None:
    """§26.7 APR-4 items 1 and 2, on the real statements under FORCE RLS.
    Two marked Needs Reply threads, one Needs Reply thread with the mark
    FALSE and one with no mark. The flag off: no facet, and the filter is
    empty. The flag on: the count is 2, and the filter keeps the two."""
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    now = datetime.now(UTC)
    asks = {
        _waiting(db, box, "Approve PO 7781", now - timedelta(hours=2), mark=True),
        _waiting(db, box, "Sign off the leave plan", now - timedelta(hours=3), mark=True),
    }
    rest = {
        _waiting(db, box, "Not an ask", now - timedelta(hours=4), mark=False),
        _waiting(db, box, "Old status", now - timedelta(hours=5), mark=None),
    }
    user = _member(db)

    off = await _email_reads(db, user, box)
    assert "approval_mark" not in off["facets"]
    assert _threads(off["list"]) == _threads(off["search"]) == asks | rest
    # The rule of an org that is not listed: empty, never wider.
    assert off["list_approval"]["emails"] == [] and off["list_approval"]["total"] == 0
    assert off["search_approval"]["emails"] == [] and off["search_approval"]["total"] == 0

    _flag(monkeypatch, db.org_b)
    on = await _email_reads(db, user, box)
    assert on["facets"]["approval_mark"] == 2
    assert {k: v for k, v in on["facets"].items() if k != "approval_mark"} == off["facets"]
    assert _threads(on["list_approval"]) == asks and on["list_approval"]["total"] == 2
    assert _threads(on["search_approval"]) == asks and on["search_approval"]["total"] == 2
    # Without the parameter, the flag changes no row of the list.
    assert on["list"] == off["list"]
    assert _threads(on["search"]) == asks | rest


async def test_a_mark_on_a_closed_thread_shows_nowhere(db, monkeypatch) -> None:
    """§26.3 item 5 (APR-3 review, note b): a row with the mark TRUE and the
    status AWAITING or DONE shows in no answer, with the flag on. Not in My
    Day (``needs_reply_threads`` and ``needs._email``), not in the facet,
    and not in the list or the search filter. One marked Needs Reply thread
    is the control, so each read is not empty by chance."""
    from gateway.routes.email import digest
    from gateway.routes.shell import needs as shell

    monkeypatch.setattr(shell, "MAILBOX_TIMEOUT_S", 30.0)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    now = datetime.now(UTC)
    closed = {
        _waiting(db, box, "Approved, thanks", now - timedelta(hours=1), mark=True, status="AWAITING"),
        _waiting(db, box, "Paid", now - timedelta(minutes=30), mark=True, status="DONE"),
    }
    ask = _waiting(db, box, "Approve PO 7781", now - timedelta(hours=2), mark=True)
    user = _member(db)
    _flag(monkeypatch, db.org_b)

    reads = await _email_reads(db, user, box)
    async with _as_member(db, db.org_b):
        threads = await digest.needs_reply_threads(user, box, shell.PER_APP)
        found = await shell._email(user)

    # The control: the marked Needs Reply thread is in each answer.
    assert [t["thread_id"] for t in threads] == [ask]
    assert threads[0]["approval_ask"] is True
    rows = [r["id"] for r in found.rows]
    assert f"email:{box}:{ask}" in rows
    assert reads["facets"]["approval_mark"] == 1
    assert _threads(reads["list_approval"]) == {ask}
    assert _threads(reads["search_approval"]) == {ask}
    # The closed threads are in the plain list, and in no other answer.
    assert closed <= _threads(reads["list"])
    assert not [r for r in rows if r.rsplit(":", 1)[-1] in closed]


def _more_mail(db, box: str, thread: str, n: int, at: datetime) -> None:
    """*n* more inbound mails in the Inbox, in *thread*."""
    me = _address(db.admin_engine, box)
    with db.admin_engine.begin() as c:
        for k in range(n):
            c.execute(
                text(
                    "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                    "folder, from_address, to_addresses, subject, body_text, received_at, "
                    "organization_id) VALUES (CAST(:a AS uuid), :p, :t, 'inbox', "
                    "CAST(:frm AS jsonb), CAST(:to AS jsonb), :s, 'b', :r, CAST(:o AS uuid))"
                ),
                {
                    "a": box,
                    "p": f"apr4-{uuid.uuid4().hex[:10]}",
                    "t": thread,
                    "frm": json.dumps({"email": THEM, "name": "Sunrise Steel Accounts"}),
                    "to": json.dumps([{"email": me}]),
                    "s": f"Re: Approve PO 7781 ({k + 2})",
                    "r": at + timedelta(minutes=k + 1),
                    "o": db.org_b,
                },
            )


async def test_the_facet_counts_the_mails_of_a_marked_thread(db, monkeypatch) -> None:
    """The APR-4 review, P3: the facet counts MAILS, as each other count of
    the facets does, so the count of the chip equals the total of the list
    that it opens. One marked thread with 3 inbound mails in the Inbox gives
    the facet 3 and a search total of 3. A Needs Reply thread with the mark
    FALSE is the control: its 2 mails count in neither."""
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    now = datetime.now(UTC)
    ask = _waiting(db, box, "Approve PO 7781", now - timedelta(hours=2), mark=True)
    _more_mail(db, box, ask, 2, now - timedelta(hours=2))
    other = _waiting(db, box, "Not an ask", now - timedelta(hours=4), mark=False)
    _more_mail(db, box, other, 1, now - timedelta(hours=4))
    _flag(monkeypatch, db.org_b)

    reads = await _email_reads(db, _member(db), box)
    assert reads["facets"]["approval_mark"] == 3
    assert reads["search_approval"]["total"] == 3
    assert _threads(reads["search_approval"]) == {ask}
    assert reads["list_approval"]["total"] == 3
    assert reads["facets"]["total"] == 5


async def test_the_chip_counts_and_lists_only_received_mail(db, monkeypatch) -> None:
    """APR-4 review 3: the facets of "all" leave out sent mail, and the search
    of "all" keeps it (``folder_scope(include_sent=True)``). So the mark reads
    received mail only, with the guard of ``core.UNCATEGORIZED_SQL``. A
    marked thread with 2 inbox mails and 1 sent reply gives 2 in "all" for
    the facet, the search and the list, and 0 in Sent. The control: the
    plain search of "all" has the sent reply."""
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    now = datetime.now(UTC)
    ask = _waiting(db, box, "Approve PO 7781", now - timedelta(hours=2), mark=True)
    _more_mail(db, box, ask, 1, now - timedelta(hours=2))
    sent = _reply(db, box, ask)
    _flag(monkeypatch, db.org_b)
    user = _member(db)

    every = await _email_reads(db, user, box, folder="all")
    assert every["facets"]["approval_mark"] == 2
    assert every["search_approval"]["total"] == 2
    assert every["list_approval"]["total"] == 2
    assert sent not in {str(e["id"]) for e in every["search_approval"]["emails"]}
    assert sent in {str(e["id"]) for e in every["search"]["emails"]}

    in_sent = await _email_reads(db, user, box, folder="Sent")
    assert in_sent["facets"].get("approval_mark") == 0
    assert in_sent["search_approval"]["total"] == 0
    assert in_sent["list_approval"]["total"] == 0


# ── APR-6 (task 6430): an approval ask that a colleague sent last ────────────


#: A colleague: the mail domain of the mailbox (`_account`), not the owner.
COLLEAGUE = "rohit.menon@t8g1.test"


def _colleague_mail(db, box: str, thread: str, body: str, minutes_ago: int) -> str:
    """One inbound mail of the colleague to the owner. Returns its id."""
    return _mail(
        db.admin_engine, org=db.org_b, account_id=box, sender=COLLEAGUE, thread=thread,
        subject="Release of the payment for invoice 4471", body=body,
        to=[_address(db.admin_engine, box)], minutes_ago=minutes_ago,
    )


def _colleague_ask(db, box: str) -> tuple[str, str]:
    """A thread that holds one approval ask of a colleague, with a status of
    an earlier ask, so it is a conversation. Returns ``(thread, message id)``."""
    thread = f"apr6-{uuid.uuid4().hex[:8]}"
    mid = _colleague_mail(
        db, box, thread, "Meera, please approve the release of Rs 4.2 lakh today.", 60
    )
    _status_row(db, box, thread, mid)
    return thread, mid


async def _job(db, box: str, mid: str, rule_match: dict[str, Any]) -> Any:
    """The job path of one mail: ``read_status_first``, ``ask_status_first``
    with no block open, ``_resolve_on``, then the projection. Returns the read."""
    from gateway.routes.email.automation import replyzero

    message = _message(db, mid)
    async with _session(db) as s:
        first = await replyzero.read_status_first(s, box, message)
    assert first is not None and first.conversation
    async with _as_member(db, db.org_b):
        status = await replyzero.ask_status_first(first)
    async with _session(db) as s:
        resolved = await replyzero._resolve_on(
            s, box, message, [rule_match], provider=None, first=first, status=status
        )
        await replyzero.project_reply_status_from_matches(s, box, message, resolved)
    return first.seen


async def test_a_colleague_ask_stores_the_mark_and_reads_first(db, monkeypatch) -> None:
    """§26.7 APR-6 item 5. A colleague asks for an approval, and the answer is
    REPLY with the mark at 0.9. The job path stores NEEDS_REPLY and TRUE. My
    Day reads that thread before an older one with no mark, and the filter of
    Email finds its mail. The one request holds the recipients of the ask."""
    from gateway.routes.email import digest

    _flag(monkeypatch, db.org_b)
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule_match = _reply_rule(db, box)
    older = _waiting(db, box, "Not an ask", datetime.now(UTC) - timedelta(days=2), mark=False)
    thread, mid = _colleague_ask(db, box)
    seen = await _job(db, box, mid, rule_match)

    assert seen.ctx.our_side_last is True and seen.ctx.colleague_last is True
    (call,) = fake.calls
    assert set(call["questions"]) == {"status", "approval"}
    (fact,) = call["state"]["thread"]
    assert fact["side"] == "owner_organisation"
    assert fact["to"] == _address(db.admin_engine, box) and fact["owner_cc_only"] is False
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", True)
    user = _member(db)
    async with _as_member(db, db.org_b):
        threads = await digest.needs_reply_threads(user, box, 15)
    assert [(t["thread_id"], t["approval_ask"]) for t in threads] == [(thread, True), (older, False)]
    reads = await _email_reads(db, user, box)
    assert _threads(reads["list_approval"]) == _threads(reads["search_approval"]) == {thread}
    assert reads["facets"]["approval_mark"] == 1


async def test_flag_off_a_colleague_ask_stores_no_mark(db, monkeypatch) -> None:
    """§26.7 APR-6 item 1: with the flag off, the job path of a colleague ask
    stores NEEDS_REPLY with NULL, and it asks the status only, as on main."""
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, mid = _colleague_ask(db, box)
    await _job(db, box, mid, _reply_rule(db, box))
    (call,) = fake.calls
    assert set(call["questions"]) == {"status"}
    assert [m["to"] for m in call["state"]["thread"]] == [""]
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", None)


@pytest.mark.parametrize("path", ["job", "recompute"])
async def test_the_owners_reply_removes_the_mark_of_a_colleague_ask(
    db, monkeypatch, path
) -> None:
    """§26.7 APR-6 items 3, 6 and 8. The row holds TRUE, and the owner
    answers the colleague. The next request asks no mark, and the column is
    NULL: in the job path, and in ``write_thread_status``, which also forces
    AWAITING. The same force on the ask of the colleague writes NULL too."""
    _flag(monkeypatch, db.org_b)
    _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule_match = _reply_rule(db, box)
    thread, mid = _colleague_ask(db, box)
    if path == "recompute":
        # The colleague is last, the answer is REPLY at 0.9, and the write is
        # forced: no TRUE on an AWAITING row.
        assert await _recompute(db, box, thread) == ("AWAITING", "Awaiting Reply")
        row = _row(db, box, thread)
        assert (row.status, row.approval_ask) == ("AWAITING", None)
    await _job(db, box, mid, rule_match)
    assert _row(db, box, thread).approval_ask is True

    reply = _reply(db, box, thread)
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    if path == "job":
        await _job(db, box, reply, rule_match)
    else:
        await _recompute(db, box, thread)
    (call,) = fake.calls
    assert set(call["questions"]) == {"status"}
    row = _row(db, box, thread)
    assert row.status == ("NEEDS_REPLY" if path == "job" else "AWAITING")
    assert row.approval_ask is None


@pytest.mark.parametrize("discard", [False, True])
async def test_a_draft_does_not_change_the_mark_of_a_colleague_ask(
    db, monkeypatch, discard
) -> None:
    """The owner saves a reply to the colleague, and can discard it. The draft
    is the newest row of the thread, and it is no message. So the request
    still reads the ask and its recipients, and TRUE lands. The owner then
    answers, with a date before the draft, and the mark goes."""
    _flag(monkeypatch, db.org_b)
    fake = _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule_match = _reply_rule(db, box)
    thread, mid = _colleague_ask(db, box)
    async with _as_member(db, db.org_b):
        draft = await _save_draft(box, thread)
    if discard:
        _trash(db, draft)
    seen = await _job(db, box, mid, rule_match)
    assert seen.ctx.colleague_last is True
    (call,) = fake.calls
    assert set(call["questions"]) == {"status", "approval"}
    assert [m["to"] for m in call["state"]["thread"]] == [_address(db.admin_engine, box)]
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", True)

    _reply(db, box, thread)
    fake = _fake(monkeypatch, status="AWAITING_REPLY", p=0.9)
    await _recompute(db, box, thread)
    (call,) = fake.calls
    assert set(call["questions"]) == {"status"}
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("AWAITING", None)


async def test_a_colleague_mail_that_says_approved_removes_the_mark(db, monkeypatch) -> None:
    """§26.7 APR-6 item 6. A second colleague mail says that the approval
    happened. Its request asks the mark again, and 0.2 stores FALSE. No
    reader of Email finds the thread, although it stays NEEDS_REPLY."""
    _flag(monkeypatch, db.org_b)
    _fake(monkeypatch, status="REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule_match = _reply_rule(db, box)
    thread, mid = _colleague_ask(db, box)
    await _job(db, box, mid, rule_match)
    assert _row(db, box, thread).approval_ask is True

    fake = _fake(monkeypatch, status="REPLY", p=0.2)
    done = _colleague_mail(db, box, thread, "The director approved it, so the bank has it now.", 5)
    await _job(db, box, done, rule_match)
    (call,) = fake.calls
    assert set(call["questions"]) == {"status", "approval"}
    row = _row(db, box, thread)
    assert (row.status, row.approval_ask) == ("NEEDS_REPLY", False)
    reads = await _email_reads(db, _member(db), box)
    assert reads["facets"]["approval_mark"] == 0 and _threads(reads["list_approval"]) == set()


async def test_an_awaiting_colleague_thread_shows_no_mark(db, monkeypatch) -> None:
    """§26.7 APR-6 item 7. The answer is AWAITING_REPLY with the mark at 0.9.
    The job path stores AWAITING. The mark is on the row, and each reader
    needs NEEDS_REPLY too, so My Day and Email show nothing."""
    from gateway.routes.email import digest

    _flag(monkeypatch, db.org_b)
    _fake(monkeypatch, status="AWAITING_REPLY", p=0.9)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _reply_rule(db, box, "Awaiting Reply", "AWAITING_REPLY")
    thread, mid = _colleague_ask(db, box)
    await _job(db, box, mid, _reply_rule(db, box))
    row = _row(db, box, thread)
    assert (row.status, row.reason) == ("AWAITING", "Thread status: AWAITING_REPLY")
    assert row.approval_ask is True
    user = _member(db)
    async with _as_member(db, db.org_b):
        assert await digest.needs_reply_threads(user, box, 15) == []
    reads = await _email_reads(db, user, box)
    assert thread in _threads(reads["list"])
    assert reads["facets"]["approval_mark"] == 0
    assert _threads(reads["list_approval"]) == _threads(reads["search_approval"]) == set()
