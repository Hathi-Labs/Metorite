"""A saved draft never decides the status of its thread (task 7164, R8).

A member starts a reply, saves it and stops. The draft lands in
``email_messages`` with the time of the save, so it is the newest row of the
thread. The mail still waits for the answer. So the draft is no news for the
Reply Zero backfill, and it is no message for the status question.

Against a REAL Postgres, under FORCE RLS, as the non-privileged app role. With
no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is not a pass.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_status_r8.py -v -rs
"""
# ruff: noqa: F811 -- `db` is a fixture that an import brings in.
from __future__ import annotations

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_email_keep_separate import _account, _as_member
from tests.unit.test_email_mark_done_r8 import (  # noqa: F401
    _DB_GATE,
    ME,
    _mail,
    _pin_now,
    _row,
    _status_row,
    app_engine,
    db,
    promoted,
)

pytestmark = _DB_GATE


async def _save_draft(box: str, thread: str) -> str:
    """The real mirror of a saved reply (``drafting._upsert_local_draft``)."""
    from gateway.routes.email.automation import drafting, replyzero

    async with replyzero._tenant_session() as s:
        return await drafting._upsert_local_draft(
            s, box, f"draft-{uuid.uuid4().hex[:8]}", kind="reply",
            thread_id=thread, owner_email="me@example.in", to_email="them@example.com",
            subject="Re: s", body="Yes, I approve")


async def test_a_saved_draft_keeps_the_thread_in_needs_reply(db) -> None:
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    ask = _mail(db, box, thread, days_ago=0.1)
    _status_row(db, box, thread, "NEEDS_REPLY", ask, reason="Asks to approve", days_ago=0.1)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_thread_status SET approval_ask = true "
                       "WHERE thread_id = :t"), {"t": thread})
    async with _as_member(db, db.org_b):
        await _save_draft(box, thread)
        await replyzero._maybe_classify_threads(box)
    row = _row(db, box, thread)
    assert (row.status, row.reason, row.mid) == ("NEEDS_REPLY", "Asks to approve", ask)


async def _selected(box: str) -> set[str]:
    """The threads that the backfill selects. The count must agree with it."""
    from gateway.routes.email.automation import replyzero

    async with replyzero._tenant_session() as s:
        rows = (await s.execute(text(replyzero._backfill_candidates_sql()),
                                {"aid": box})).fetchall()
        assert await replyzero._count_reply_zero_backlog(s, box) == len(rows)
    return {r.thread_id for r in rows}


async def test_only_a_new_mail_selects_a_thread_with_a_draft(db) -> None:
    """A draft selects nothing, so it costs no model call. A mail that comes
    after the draft does. The row can name the mail, or a draft: Fix and Mark
    done store the newest row of the thread."""
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    names_mail, names_draft, only_draft = (
        f"{k}-{uuid.uuid4().hex[:8]}" for k in ("mail", "draft", "only"))
    ask = _mail(db, box, names_mail, days_ago=3)
    _mail(db, box, names_mail, days_ago=2, folder="Drafts")
    _status_row(db, box, names_mail, "NEEDS_REPLY", ask, reason="Asks", days_ago=3)
    _mail(db, box, names_draft, days_ago=3)
    draft = _mail(db, box, names_draft, days_ago=2, folder="drafts")
    _status_row(db, box, names_draft, "NEEDS_REPLY", draft, reason="Set by you",
                days_ago=2)
    _mail(db, box, only_draft, days_ago=2, folder="drafts")
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_rules (account_id, name, enabled, created_at, "
            "organization_id) VALUES (CAST(:a AS uuid), 'r', true, "
            "now() - interval '9 days', CAST(:o AS uuid))"), {"a": box, "o": db.org_b})
    async with _as_member(db, db.org_b):
        assert await _selected(box) == set()
        _mail(db, box, names_mail, days_ago=1)
        _mail(db, box, names_draft, days_ago=1)
        assert await _selected(box) == {names_mail, names_draft}


@pytest.mark.parametrize("leftover", [True, False])
async def test_an_archived_thread_still_becomes_fyi(db, leftover) -> None:
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    first = _mail(db, box, thread, days_ago=3, folder="archive")
    last = _mail(db, box, thread, days_ago=2, folder="archive")
    _status_row(db, box, thread, "NEEDS_REPLY", first, reason="Asks", days_ago=3)
    async with _as_member(db, db.org_b):
        if leftover:
            await _save_draft(box, thread)
        await replyzero._maybe_classify_threads(box)
    row = _row(db, box, thread)
    assert (row.status, row.mid) == ("FYI", last)


async def test_the_status_question_does_not_read_a_draft(db) -> None:
    """With the draft in it, the thread reads as answered by the owner."""
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    ask = _mail(db, box, thread, days_ago=1)
    async with _as_member(db, db.org_b):
        await _save_draft(box, thread)
        async with replyzero._tenant_session() as s:
            ctx = await replyzero.build_thread_context(s, box, thread, "me@example.in")
    assert ctx is not None
    assert str(ctx.last_message_id) == ask
    assert ctx.our_side_last is False
    assert "Yes, I approve" not in ctx.thread_text
