"""A saved draft never decides the status of its thread (task 7164, R8).

A member starts a reply, saves it and stops. The draft lands in
``email_messages`` with the time of the save, so it is the newest row of the
thread. The mail still waits for the answer. So the draft is no news for the
Reply Zero backfill, and it is no message for the status question. The same is true after
a discard, which moves the row to the trash on Outlook and IMAP.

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


def _trash(db, message_id: str) -> None:
    """The local write of a discard (``transport.messages.delete_message``)."""
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET folder = 'trash' "
                       "WHERE id = CAST(:m AS uuid)"), {"m": message_id})


@pytest.mark.parametrize("discard", [False, True])
async def test_a_saved_draft_keeps_the_thread_in_needs_reply(db, discard) -> None:
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    ask = _mail(db, box, thread, days_ago=0.1)
    _status_row(db, box, thread, "NEEDS_REPLY", ask, reason="Asks to approve", days_ago=0.1)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_thread_status SET approval_ask = true "
                       "WHERE thread_id = :t"), {"t": thread})
    async with _as_member(db, db.org_b):
        draft = await _save_draft(box, thread)
        if discard:
            _trash(db, draft)
        await replyzero._maybe_classify_threads(box)
    row = _row(db, box, thread)
    assert (row.status, row.reason, row.mid) == ("NEEDS_REPLY", "Asks to approve", ask)
    with db.admin_engine.connect() as c:
        assert c.execute(text("SELECT approval_ask FROM email_thread_status "
                              "WHERE thread_id = :t"), {"t": thread}).scalar() is True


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
    # An old row can name an undated draft, with no date of its own.
    undated = f"undated-{uuid.uuid4().hex[:8]}"
    _mail(db, box, undated, days_ago=3)
    bare = _mail(db, box, undated, days_ago=None, folder="drafts")
    _status_row(db, box, undated, "NEEDS_REPLY", bare, reason="Asks", days_ago=3)
    # The send wrote the row with its own time. The sent copy came later, with
    # an earlier date, and it must be read.
    sent = f"sent-{uuid.uuid4().hex[:8]}"
    answered = _mail(db, box, sent, days_ago=3)
    _status_row(db, box, sent, "AWAITING", answered, reason="Sent", days_ago=1)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_rules (account_id, name, enabled, created_at, "
            "organization_id) VALUES (CAST(:a AS uuid), 'r', true, "
            "now() - interval '9 days', CAST(:o AS uuid))"), {"a": box, "o": db.org_b})
    async with _as_member(db, db.org_b):
        assert await _selected(box) == set()
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET last_message_at = NULL "
                           "WHERE thread_id = :t"), {"t": undated})
        _mail(db, box, names_mail, days_ago=1)
        _mail(db, box, names_draft, days_ago=1)
        _mail(db, box, undated, days_ago=1)
        _mail(db, box, sent, days_ago=1.1, folder="sent")
        assert await _selected(box) == {names_mail, names_draft, undated, sent}


@pytest.mark.parametrize("folder", ["archive", "trash"])
@pytest.mark.parametrize("leftover", [True, False])
async def test_an_archived_thread_still_becomes_fyi(db, leftover, folder) -> None:
    """A mail came and was archived or trashed before the backfill read it. A
    leftover draft changes nothing, and a trashed mail is no draft."""
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    first = _mail(db, box, thread, days_ago=3, folder=folder)
    last = _mail(db, box, thread, days_ago=2, folder=folder)
    _status_row(db, box, thread, "NEEDS_REPLY", first, reason="Asks", days_ago=3)
    async with _as_member(db, db.org_b):
        if leftover:
            await _save_draft(box, thread)
        await replyzero._maybe_classify_threads(box)
    row = _row(db, box, thread)
    assert (row.status, row.mid) == ("FYI", last)


@pytest.mark.parametrize("discard", [False, True])
async def test_the_status_question_does_not_read_a_draft(db, discard) -> None:
    """With the draft in it, the thread reads as answered by the owner."""
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    ask = _mail(db, box, thread, days_ago=1)
    async with _as_member(db, db.org_b):
        draft = await _save_draft(box, thread)
        if discard:
            _trash(db, draft)
        async with replyzero._tenant_session() as s:
            ctx = await replyzero.build_thread_context(s, box, thread, "me@example.in")
    assert ctx is not None
    assert str(ctx.last_message_id) == ask
    assert ctx.our_side_last is False
    assert "Yes, I approve" not in ctx.thread_text


@pytest.mark.parametrize("newer", [None, "saved", "discarded", "mail", "trashed mail"])
async def test_a_draft_does_not_void_the_status_of_a_sent_reply(
    db, monkeypatch, newer,
) -> None:
    """The member saves a draft, discards it and sends a reply. The sync has
    not stored the reply yet. The draft is newer than the ask, and it is no
    news, so the status of the reply is written. A real new mail still voids
    the write, also when a rule trashed it at once."""
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    ask = _mail(db, box, thread, days_ago=1)
    _status_row(db, box, thread, "NEEDS_REPLY", ask, reason="Asks", days_ago=1)

    async def _says_awaiting(*_a, **_kw):
        if newer in ("mail", "trashed mail"):
            _mail(db, box, thread, days_ago=0.01,
                  folder="inbox" if newer == "mail" else "trash")
        return "AWAITING_REPLY", True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _says_awaiting)
    async with _as_member(db, db.org_b):
        if newer in ("saved", "discarded"):
            draft = await _save_draft(box, thread)
            if newer == "discarded":
                _trash(db, draft)
        await replyzero._mark_thread_replied(
            box, thread, "My reply", "Re: s", labels=False)
    want = "NEEDS_REPLY" if newer in ("mail", "trashed mail") else "AWAITING"
    assert _row(db, box, thread).status == want


async def test_a_discarded_draft_costs_one_ask_after_a_sent_mail(db, monkeypatch) -> None:
    """The sent copy is the newest mail, and a draft of later was discarded.
    The backfill asks once and writes. A void write would leave the thread
    selected, and each cycle would pay for the ask again."""
    from gateway.routes.email.automation import replyzero

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"t-{uuid.uuid4().hex[:8]}"
    ask = _mail(db, box, thread, days_ago=2)
    _status_row(db, box, thread, "NEEDS_REPLY", ask, reason="Asks", days_ago=2)
    sent = _mail(db, box, thread, days_ago=1, folder="sent")
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_rules (account_id, name, enabled, created_at, "
            "organization_id) VALUES (CAST(:a AS uuid), 'r', true, "
            "now() - interval '9 days', CAST(:o AS uuid))"), {"a": box, "o": db.org_b})
    asks: list[int] = []

    async def _says_awaiting(*_a, **_kw):
        asks.append(1)
        return "AWAITING_REPLY", True

    async def _no_labels(*_a, **_kw):
        return False

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _says_awaiting)
    monkeypatch.setattr("gateway.routes.email.automation.rules.auto_run_on", _no_labels)
    async with _as_member(db, db.org_b):
        _trash(db, await _save_draft(box, thread))
        for _ in range(3):
            await replyzero._maybe_classify_threads(box)
    row = _row(db, box, thread)
    assert (row.status, row.mid, len(asks)) == ("AWAITING", sent, 1)
