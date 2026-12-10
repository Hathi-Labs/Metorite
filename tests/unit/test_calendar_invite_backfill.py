"""WS-CAL CE-16h — the one-time read of the invites that came while the flag
was off (R8). It also pins the read order of CE-16i item 3.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 · task 5781.

The R8 tests run the REAL sync cycle, the REAL Gmail and Graph parse and read,
the registered hook and the REAL writer, on a promoted scratch database as the
app role. The provider replies are recorded and answered by a mock transport.
No test calls Google or Microsoft.

A mail "from before the flip" is stored by a cycle with the flag off. Then the
test moves the time of the mail and of the mailbox into the past, and moves
``BACKFILL_BEFORE`` to one hour ago, so the test does not age.

**The mutations (R7).** Each turns the named test red.

* M1. ``mail_invites.py``: drop the ``_BACKFILL`` call.
  ``test_r8_a_gmail_mail_from_before_the_flip_makes_one_entry``.
* M2. ``mail_invites.py``: drop ``_BACKFILL_DONE``.
  ``test_r8_a_second_run_marks_nothing``.
* M3. ``mail_invites.py``: drop ``a.created_at < :before``.
  ``test_r8_a_mailbox_made_after_the_flip_is_not_read_again``.
* M4. ``mail_invites.py``: order ``_PENDING`` by ``received_at`` only, oldest
  first. ``test_r8_fresh_mail_is_read_before_the_marks_of_an_import``.
* M5. ``mail_invites.py``: drop ``m.invite_tries IS NULL`` from ``_BACKFILL``.
  ``test_r8_a_second_run_marks_nothing``.
* M6. ``mail_invites.py``: clear the mark on ``unmatched``.
  ``test_r8_a_fresh_cancel_with_no_time_still_strikes_an_old_request``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from email_ingestion import mail_invites
from sqlalchemy import text

from tests.unit import test_calendar_mail_invites_gmail as g
from tests.unit import test_calendar_mail_invites_outlook as o
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_mail_invites import mail  # noqa: F401
from tests.unit.test_calendar_mail_invites_gmail import gmail  # noqa: F401
from tests.unit.test_calendar_mail_invites_outlook import outlook  # noqa: F401
from tests.unit.test_calendar_sync_read import ANA, _dsn, world  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"
STRANGER = "someone@far-away.test"


def test_the_migration_is_expand_only() -> None:
    sql = next(p.read_text(encoding="utf-8") for p in _INFRA.glob("*.sql")
               if "invite_backfill_at" in p.read_text(encoding="utf-8"))
    body = sql.split("BEGIN;")[1]
    assert "ADD COLUMN IF NOT EXISTS invite_backfill_at TIMESTAMPTZ NULL" in body
    assert "lock_timeout" in body and "DEFAULT" not in body and "UPDATE" not in body


def _off(monkeypatch: Any) -> None:
    from acb_common import get_settings
    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "", raising=False)


def _on(monkeypatch: Any) -> None:
    from acb_common import get_settings
    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "*", raising=False)


def _age(w: Any, monkeypatch: Any, *, days: dict[str, int] | None = None) -> None:
    """Put the stored mail and the mailbox before the flip, which was 1 hour ago."""
    monkeypatch.setattr(mail_invites, "BACKFILL_BEFORE",
                        datetime.now(UTC) - timedelta(hours=1))
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET created_at = now() - interval '200 days' "
                       "WHERE id = ANY(CAST(:i AS uuid[]))"), {"i": list(w.boxes.values())})
        c.execute(text("UPDATE email_messages SET received_at = now() - interval '2 days' "
                       "WHERE account_id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(w.boxes.values())})
        for pid, n in (days or {}).items():
            c.execute(text("UPDATE email_messages SET received_at = now() - make_interval("
                           "days => :n) WHERE provider_message_id = :p"), {"n": n, "p": pid})


def _stamp(w: Any, box: str = "ana") -> Any:
    (row,) = g._rows(w, "SELECT invite_backfill_at FROM email_accounts "
                        "WHERE id = CAST(:i AS uuid)", i=w.boxes[box])
    return row.invite_backfill_at


def _from(reply: dict, who: str) -> dict:
    for h in reply["payload"]["headers"]:
        if h["name"] == "From":
            h["value"] = f"Someone <{who}>"
    return reply


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_gmail_mail_from_before_the_flip_makes_one_entry(gmail, monkeypatch) -> None:
    w = gmail
    up, gone, past = (g.invite(uid="up@x.test"), g.invite(uid="str@x.test"),
                      g.invite(days=-20, uid="past@x.test"))
    replies: dict[str, Any] = {}
    for mid, data in (("known", up), ("stranger", gone), ("past", past), ("old", up)):
        replies[mid] = g.message(mid, g.attached(f"a-{mid}", len(data)))
        replies[f"{mid}/attachments/a-{mid}"] = {"data": g._b64(data)}
    _from(replies["stranger"], STRANGER)
    replies["plain"] = g.message("plain", None)
    w.gmail.replies = replies
    _off(monkeypatch)
    assert "error" not in await g._cycle(w, "known", "stranger", "past", "old", "plain")
    assert set(g._marks(w).values()) == {None} and g._entries(w) == []
    _age(w, monkeypatch, days={"old": 90})  # "old" is past the 60 days
    _on(monkeypatch)
    w.gmail.requests.clear()
    assert "error" not in await g._cycle(w)
    lists = {r.ical_uid: r.invite_list for r in g._rows(
        w, "SELECT ical_uid, invite_list FROM calendar_entries WHERE owner_email = :e", e=ANA)}
    # The known sender goes to the grid, the stranger to "New invites" (rule 8),
    # and the meeting that is over makes no row.
    assert lists == {"up@x.test": "grid", "str@x.test": "new"}
    assert set(g._marks(w).values()) == {None}
    assert {r.split("/")[0] for r in w.gmail.requests} == {"known", "past", "stranger"}
    assert _stamp(w) is not None


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_an_outlook_mail_from_before_the_flip_makes_one_entry(outlook, monkeypatch) -> None:
    w = outlook
    w.outlook.replies = {"m1": o.mime(o.invite(), as_file=True),
                         "m2": o.mime(o.invite(uid="late@x.test"), as_file=True)}
    _off(monkeypatch)
    assert "error" not in await o._cycle(w, "m1", "m2")
    assert o._marks(w) == {"m1": None, "m2": None}
    # The detail read of Graph stores the file of "m1" only.
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_attachments (message_id, filename, mime_type, "
            "provider_attachment_id, organization_id) SELECT id, 'invite.ics', "
            "'text/calendar', 'f1', organization_id FROM email_messages "
            "WHERE provider_message_id = 'm1'"))
    _age(w, monkeypatch)
    _on(monkeypatch)
    w.outlook.requests.clear()
    assert "error" not in await o._cycle(w)
    (row,) = o._entries(w)
    assert (row.kind, row.status, row.invite_list) == ("invite", "confirmed", "grid")
    assert "m1/$value" in w.outlook.requests and "m2/$value" not in w.outlook.requests
    assert o._marks(w) == {"m1": None, "m2": None}


async def _backfill(w: Any, box: str = "ana") -> None:
    async with tenant_engine_scope(_dsn(w.p)), tenant_session(w.org) as db:
        await mail_invites._backfill(db, w.org, w.boxes[box])


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_second_run_marks_nothing(gmail, monkeypatch) -> None:
    w = gmail
    data = g.invite()
    w.gmail.replies = {"m1": g.message("m1", g.attached("a1", len(data))),
                       "m1/attachments/a1": {"data": g._b64(data)},
                       "m2": g.message("m2", g.attached("a2", len(data)))}
    _off(monkeypatch)
    await g._cycle(w, "m1", "m2")
    _age(w, monkeypatch)
    _on(monkeypatch)
    with w.p.admin_engine.begin() as c:  # "m2" already waits, with 7 failed reads
        c.execute(text("UPDATE email_messages SET invite_tries = 7 "
                       "WHERE provider_message_id = 'm2'"))
    await _backfill(w)
    assert g._marks(w) == {"m1": 0, "m2": 7}
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE provider_message_id = 'm2'"))
    first = _stamp(w)
    with w.p.admin_engine.begin() as c:  # a failed read counted one try
        c.execute(text("UPDATE email_messages SET invite_tries = 3 "
                       "WHERE provider_message_id = 'm1'"))
    await _backfill(w)
    assert g._marks(w) == {"m1": 3} and _stamp(w) == first
    await g._cycle(w)  # the read clears the mark
    assert g._marks(w) == {"m1": None} and len(g._entries(w)) == 1
    w.gmail.requests.clear()
    await _backfill(w)
    await g._cycle(w)
    assert g._marks(w) == {"m1": None} and w.gmail.requests == []
    assert len(g._entries(w)) == 1 and _stamp(w) == first


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_mailbox_made_after_the_flip_is_not_read_again(gmail, monkeypatch) -> None:
    w = gmail
    data = g.invite()
    w.gmail.replies = {"m1": g.message("m1", g.attached("a1", len(data))),
                       "m1/attachments/a1": {"data": g._b64(data)}}
    _off(monkeypatch)
    await g._cycle(w, "m1")
    _on(monkeypatch)
    # The flip was one hour ago, and the mailbox and the mail are newer. Its
    # first import marked its mail, so the one-time read takes nothing.
    monkeypatch.setattr(mail_invites, "BACKFILL_BEFORE",
                        datetime.now(UTC) - timedelta(hours=1))
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET received_at = now() - interval '2 days'"
                       " WHERE provider_message_id = 'm1'"))
    await _backfill(w)
    assert g._marks(w) == {"m1": None} and _stamp(w) is not None


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_shared_mailbox_is_never_marked(gmail, monkeypatch) -> None:
    w = gmail
    data = g.invite(to="team@cal-sync.test")
    w.gmail.replies = {"s1": g.message("s1", g.attached("a1", len(data)))}
    _off(monkeypatch)
    await g._cycle(w, "s1", box="team")
    _age(w, monkeypatch)
    _on(monkeypatch)
    await _backfill(w, "team")
    assert g._marks(w) == {"s1": None}


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_fresh_mail_is_read_before_the_marks_of_an_import(gmail, monkeypatch) -> None:
    w = gmail
    monkeypatch.setattr(mail_invites, "BATCH", 3)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET invite_backfill_at = now() "
                       "WHERE id = CAST(:i AS uuid)"), {"i": w.boxes["ana"]})
        # 5 import marks from 10 to 14 days ago, one fresh mail that failed
        # once, and one fresh mail that was not tried.
        rows = [(f"imp{n}", 0, f"{10 + n} days") for n in range(5)]
        rows += [("retry", 1, "1 hour"), ("fresh", 0, "2 hours")]
        for pid, tries, age in rows:
            c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, folder, "
                "from_address, to_addresses, received_at, invite_tries, organization_id) VALUES ("
                "CAST(:a AS uuid), :p, 'INBOX', '{}'::jsonb, '[]'::jsonb, "
                "now() - CAST(:age AS interval), :t, CAST(:o AS uuid))"),
                {"a": w.boxes["ana"], "p": pid, "age": age, "t": tries, "o": w.org})
    reads: list[str] = []

    async def failing_read(pid: str) -> str:
        reads.append(pid)
        raise RuntimeError("down")  # each read fails, so each try counts

    monkeypatch.setattr(w.gmail, "get_calendar_invite", failing_read)
    await g._cycle(w)
    assert reads == ["fresh", "imp0", "imp1"]
    reads.clear()
    await g._cycle(w)
    # Now each mark failed once or not at all: the untried imports go first,
    # the newest first.
    assert reads == ["imp2", "imp3", "imp4"]


@_DB_GATE
@pytest.mark.asyncio
async def test_r8_a_fresh_cancel_with_no_time_still_strikes_an_old_request(gmail, monkeypatch) -> None:
    """Review P1: the fresh cancel is read first. It finds no row, so it waits
    one try, and it strikes the request that the backfill then writes."""
    w = gmail
    data = g.invite(uid="meet@x.test")
    w.gmail.replies = {"req": g.message("req", g.attached("a1", len(data))),
                       "req/attachments/a1": {"data": g._b64(data)}}
    _off(monkeypatch)
    await g._cycle(w, "req")
    _age(w, monkeypatch)
    _on(monkeypatch)
    bare = g.ics(uid="meet@x.test", method="CANCEL", seq=1, start="", end="")
    w.gmail.replies["can"] = g.message("can", g.inline(bare))
    monkeypatch.setattr(mail_invites, "BATCH", 1)
    monkeypatch.setattr(mail_invites, "FRESH_HOURS", 24)
    await g._cycle(w, "can")  # the fresh cancel goes first, and it waits
    assert g._marks(w) == {"req": 0, "can": 1} and g._entries(w) == []
    await g._cycle(w)  # the old request
    await g._cycle(w)  # the cancel again
    assert g._marks(w) == {"req": None, "can": None}
    assert [r.status for r in g._entries(w)] == ["cancelled"]
