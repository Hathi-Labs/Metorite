"""WS-CAL CE-19b — my answer to a mailed invite, as one iTIP ``REPLY``.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 7 · Q13 ·
task 4997.

⚠️ A reply reaches a real person, so no test calls a mail server: the provider
is a fake that records each send. The R8 tests run the REAL route and writer on
a phase-4 promoted scratch database, as the non-privileged app role.

**The mutations (R7).** M1: ``reply_target``: drop the sender test.
``test_r8_a_mail_that_names_another_organizer_gets_no_reply``. M2:
``_ANSWERABLE_SQL``: drop ``_ON_THE_GRID``.
``test_r8_only_my_invite_on_my_grid_is_answered``. M3: ``_require_mail_rsvp``:
drop a flag. ``test_with_a_flag_off_or_in_a_run_the_route_is_404``. M4:
``_reply``: store before the send.
``test_r8_a_send_with_no_known_result_stores_nothing``. M5: ``itip.build_reply``:
drop the control check of the UID. ``test_a_hostile_value_makes_no_reply``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.invite import parse_invite
from acb_common.itip import build_reply
from fastapi import HTTPException
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_mail_invites import (  # noqa: F401
    ANA,
    BOB,
    HOST,
    STRANGER,
    UID,
    _apply,
    _connect,
    _stored,
    ics,
    mail,
)
from tests.unit.test_calendar_sync_read import _dsn, world  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def reply(**over: Any) -> str | None:
    return build_reply(**{"uid": UID, "organizer": HOST, "attendee": ANA,
                          "answer": "accepted", "now": NOW} | over)


# ── The reply text: no database ────────────────────────────────────────────


@pytest.mark.parametrize(("mine", "partstat"), [
    ("accepted", "ACCEPTED"), ("tentative", "TENTATIVE"), ("declined", "DECLINED")])
def test_a_reply_names_one_attendee_and_my_answer(mine: str, partstat: str) -> None:
    got = reply(answer=mine, sequence=3, title="Review",
                starts_at=NOW, ends_at=NOW + timedelta(hours=1))
    lines = got.split("\r\n")
    assert "METHOD:REPLY" in lines and f"UID:{UID}" in lines and "SEQUENCE:3" in lines
    assert [x for x in lines if x.startswith("ATTENDEE")] == [
        f"ATTENDEE;PARTSTAT={partstat}:mailto:{ANA}"]
    assert f"ORGANIZER:mailto:{HOST}" in lines and "DTSTART:20261204T100000Z" in lines
    assert not [x for x in lines if x.startswith("RECURRENCE-ID")]


def test_one_date_of_a_series_and_an_all_day_invite() -> None:
    assert "RECURRENCE-ID:20261204T100000Z\r\n" in reply(recurrence_id="20261204T100000Z")
    got = reply(recurrence_id="20261204", start_date=date(2026, 12, 4),
                end_date=date(2026, 12, 5))
    assert "RECURRENCE-ID;VALUE=DATE:20261204\r\n" in got
    assert "DTSTART;VALUE=DATE:20261204\r\n" in got


def test_a_strangers_title_adds_no_property_and_a_long_line_folds() -> None:
    got = reply(title="a;b,c\r\nATTENDEE:mailto:x@evil.test " + "é" * 200)
    assert got.count("\r\nATTENDEE") == 1
    assert all(len(x.encode()) <= 75 for x in got.split("\r\n"))
    unfolded = got.replace("\r\n ", "")
    assert "SUMMARY:a\\;b\\,c\\nATTENDEE:mailto:x@evil.test " + "é" * 200 in unfolded


@pytest.mark.parametrize("over", [
    {"uid": "a\r\nMETHOD:CANCEL"}, {"uid": ""}, {"organizer": "a@x.test\r\nBCC:b@y.test"},
    {"organizer": "a@x.test;X=1"}, {"attendee": "nobody"}, {"answer": "cancel"},
    {"recurrence_id": "20261204\r\nX:1"},
])
def test_a_hostile_value_makes_no_reply(over: dict[str, Any]) -> None:
    assert reply(**over) is None


def test_our_own_reply_is_never_read_as_an_invite() -> None:
    assert parse_invite(reply()) is None


def test_each_mail_server_that_builds_the_part_names_the_method() -> None:
    from email_ingestion.providers import gmail

    part = gmail._attachment_part({
        "filename": "reply.ics", "mime_type": "text/calendar",
        "content": reply().encode(), "calendar_method": "REPLY"})
    assert part.get_content_type() == "text/calendar"
    assert part.get_param("method") == "REPLY"
    plain = gmail._attachment_part({
        "filename": "x.ics", "mime_type": "text/calendar", "content": b"x"})
    assert plain.get_param("method") is None


@pytest.mark.parametrize(("organizer", "sender", "want"), [
    (HOST, HOST, HOST), (HOST, STRANGER, None), (HOST, None, None), (None, None, None),
    (ANA, ANA, None), ("h\u043est@example.test", "h\u043est@example.test", None),
    ("a\u202e@x.test", "a\u202e@x.test", None),
])
def test_the_only_recipient_is_an_organizer_who_mailed_it(organizer, sender, want) -> None:
    from gateway.routes.tasks.invite_reply import reply_target

    assert reply_target(organizer, sender, ANA) == want


@pytest.mark.asyncio
async def test_with_a_flag_off_or_in_a_run_the_route_is_404(monkeypatch) -> None:
    from gateway.routes.tasks import entries, invite_reply

    monkeypatch.setattr(entries, "events_enabled", lambda: True)
    user = SimpleNamespace(email=ANA, organization_id="o", run_agent=None)
    for rsvp, invites, run_agent in (("", "*", None), ("*", "", None), ("*", "*", "agent")):
        monkeypatch.setattr(get_settings(), "calendar_rsvp_orgs", rsvp, raising=False)
        monkeypatch.setattr(get_settings(), "calendar_invites_orgs", invites, raising=False)
        user.run_agent = run_agent
        with pytest.raises(HTTPException) as refused:
            await invite_reply._require_mail_rsvp(user=user)
        assert refused.value.status_code == 404


def test_the_route_carries_its_flag_gate_and_the_week_read_passes_the_flag() -> None:
    from pathlib import Path

    from gateway.routes.tasks import invite_reply
    from gateway.routes.tasks.core import router

    [route] = [r for r in router.routes
               if getattr(r, "path", "").endswith("/calendar/invites/{entry_id}/reply")]
    assert invite_reply._require_mail_rsvp in [d.call for d in route.dependant.dependencies]
    week = (Path(__file__).resolve().parents[2]
            / "apps/services/gateway/gateway/routes/projects/personal.py")
    assert "mail_rsvp=mail_rsvp_allowed(org, email)" in week.read_text(encoding="utf-8")


def test_the_imap_part_names_the_type_and_the_method(monkeypatch) -> None:
    import asyncio

    from email_ingestion.providers import imap

    sent: list[Any] = []

    class Server:
        def __init__(self, *a: Any, **kw: Any) -> None: ...
        def starttls(self) -> None: ...
        def login(self, *a: Any) -> None: ...
        def send_message(self, msg: Any, **kw: Any) -> dict:
            sent.append(msg)
            return {}
        def quit(self) -> None: ...

    monkeypatch.setattr(imap, "pinned_public_address", lambda h, p: "203.0.113.9")
    monkeypatch.setattr(imap, "_PinnedSMTP", Server)
    provider = imap.IMAPProvider.__new__(imap.IMAPProvider)
    provider.credentials = {"smtp_host": "smtp.example.test", "smtp_username": ANA}
    asyncio.run(provider.send_message(
        to=[HOST], subject="s", body_text="s", attachments=[{
            "filename": "reply.ics", "mime_type": "text/calendar",
            "content": b"BEGIN:VCALENDAR", "calendar_method": "REPLY"}]))
    part = sent[0].get_payload()[1]
    assert part.get_content_type() == "text/calendar" and part.get_param("method") == "REPLY"


# ── R8: the route ──────────────────────────────────────────────────────────


class _Mailbox:
    """The provider of the mailbox. It records each send and sends nothing."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.fail: Exception | None = None
        self.last_refused: frozenset[str] = frozenset()

    async def send_message(self, **kw: Any) -> str:
        self.sent.append(kw)
        if self.fail:
            raise self.fail
        return "m1"


@pytest.fixture
def box(mail, monkeypatch):
    from gateway.routes.email import core
    from gateway.routes.tasks import entries

    monkeypatch.setattr(entries, "events_enabled", lambda: True)
    fake = _Mailbox()
    fake.opened: list[tuple[str, str]] = []

    @asynccontextmanager
    async def session(db: Any, user_email: str, *, account_id: str):
        fake.opened.append((user_email, account_id))
        yield SimpleNamespace(provider=fake)

    monkeypatch.setattr(core, "provider_session", session)
    mail.provider = fake
    return mail


async def _answer(w: Any, entry_id: Any, answer: str = "accepted", *,
                  to: str = HOST, me: str = ANA, org: str | None = None) -> dict[str, str]:
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.tasks import invite_reply

    org = org or w.org
    user = SimpleNamespace(email=me, organization_id=org, run_agent=None)
    async with tenant_engine_scope(_dsn(w.p)):
        token = bind_tenant(org)
        try:
            return await invite_reply.reply_to_invite(
                entry_id, invite_reply.ReplyIn(answer=answer, to=to), user=user)
        finally:
            release_tenant(token)


def _mine(w: Any) -> list[str]:
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT rsvp FROM calendar_entry_attendees WHERE member_email = :m "
            "ORDER BY rsvp"), {"m": ANA}).scalars())


async def _status(w: Any, entry_id: Any, **kw: Any) -> tuple[int, str]:
    with pytest.raises(HTTPException) as refused:
        await _answer(w, entry_id, **kw)
    return refused.value.status_code, str(refused.value.detail)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_one_reply_goes_to_the_organizer_and_the_answer_is_stored(box) -> None:
    await _apply(box, ics(seq=1))
    entry = _stored(box)[0].id
    assert await _answer(box, entry) == {"status": "sent", "answer": "accepted"}
    [sent] = box.provider.sent
    assert sent["to"] == [HOST] and "cc" not in sent and "bcc" not in sent
    assert sent["subject"] == "Accepted: Review"
    [part] = sent["attachments"]
    assert part["calendar_method"] == "REPLY"
    assert f"ATTENDEE;PARTSTAT=ACCEPTED:mailto:{ANA}" in part["content"].decode()
    assert box.provider.opened == [(ANA, box.boxes["ana"])]
    assert _mine(box) == ["accepted"]
    # The same answer again sends nothing. A new one sends one more.
    assert (await _answer(box, entry))["status"] == "unchanged"
    await _answer(box, entry, "declined")
    assert len(box.provider.sent) == 2 and _mine(box) == ["declined"]
    # A moved meeting asks again.
    await _apply(box, ics(seq=2, start="DTSTART:20261121T090000Z",
                          end="DTEND:20261121T100000Z"))
    assert _mine(box) == ["needs_action"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_mail_that_names_another_organizer_gets_no_reply(box) -> None:
    # A known sender names a third person as organizer.
    await _apply(box, ics(host="victim@example.test"), sender=HOST)
    entry = _stored(box)[0].id
    with box.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET invite_list = 'grid' "
                       "WHERE id = :i"), {"i": entry})
    assert await _status(box, entry, to="victim@example.test") == (409, "no_reply_address")
    assert box.provider.sent == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_only_my_invite_on_my_grid_is_answered(box) -> None:
    await _apply(box, ics())
    mine = _stored(box)[0].id
    await _apply(box, ics(uid="s@x.test", host=STRANGER), sender=STRANGER)
    waiting = next(r.id for r in _stored(box) if r.invite_list == "new")
    assert await _status(box, waiting, to=STRANGER) == (404, "Invite not found")
    assert (await _status(box, mine, me=BOB))[0] == 404
    assert (await _status(box, mine, org=box.other))[0] == 404
    assert await _status(box, mine, to="other@example.test") == (409, "changed")
    await _apply(box, ics(method="CANCEL", seq=2))
    assert (await _status(box, mine))[0] == 404
    assert box.provider.sent == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_send_with_no_known_result_stores_nothing(box) -> None:
    await _apply(box, ics())
    entry = _stored(box)[0].id
    box.provider.fail = TimeoutError()
    assert await _status(box, entry) == (502, "unknown")
    assert len(box.provider.sent) == 1 and _mine(box) == ["needs_action"]
    box.provider.fail = None
    box.provider.last_refused = frozenset({HOST})
    assert await _status(box, entry) == (502, "refused")
    assert _mine(box) == ["needs_action"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_read_offers_the_answer_only_with_the_flag(box) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import read_my_entries

    await _apply(box, ics())

    async def read(**kw: Any) -> list[dict[str, Any]]:
        async with tenant_engine_scope(_dsn(box.p)), tenant_session(box.org) as db:
            return await read_my_entries(
                db, ANA, datetime(2026, 11, 19, tzinfo=UTC),
                datetime(2026, 11, 22, tzinfo=UTC), invites=True, **kw)

    [off] = await read()
    assert off["answer"] is None and off["reply_to"] is None
    [on] = await read(mail_rsvp=True)
    assert (on["answer"], on["reply_to"]) == ("mail", HOST)


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize("change", [
    "UPDATE email_accounts SET shared_since = now() WHERE id = CAST(:box AS uuid)",
    "UPDATE email_accounts SET user_id = 'bob@cal-sync.test' WHERE id = CAST(:box AS uuid)",
    "UPDATE calendar_entries SET owner_email = 'bob@cal-sync.test' WHERE id = :entry",
])
async def test_r8_a_mailbox_or_a_row_that_is_not_mine_sends_nothing(box, change: str) -> None:
    await _apply(box, ics())
    entry = _stored(box)[0].id
    with box.p.admin_engine.begin() as c:
        c.execute(text(change), {"box": box.boxes["ana"], "entry": entry})
    try:
        assert (await _status(box, entry))[0] == 404
        assert box.provider.sent == []
    finally:
        with box.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM calendar_entries WHERE id = :i"), {"i": entry})
            c.execute(text("UPDATE email_accounts SET user_id = :u, shared_since = NULL "
                           "WHERE id = CAST(:box AS uuid)"), {"u": ANA, "box": box.boxes["ana"]})


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_invite_with_a_synced_copy_is_not_answered_by_mail(box) -> None:
    from tests.unit.test_calendar_uid_match_r8 import _event, _write

    await _apply(box, ics())
    entry = _stored(box)[0].id
    conn = await _connect(box, ANA)
    await _write(box, conn, _event(
        ical_uid=UID, organizer_email=HOST,
        starts_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
        ends_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC)))
    assert (await _status(box, entry))[0] == 404
    assert box.provider.sent == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meeting_that_changed_during_the_send_stays_open(box) -> None:
    await _apply(box, ics(seq=1))
    entry = _stored(box)[0].id

    async def send_message(**kw: Any) -> str:
        with box.p.admin_engine.begin() as c:
            c.execute(text("UPDATE calendar_entries SET ical_sequence = 2 WHERE id = :i"),
                      {"i": entry})
        return "m1"

    box.provider.send_message = send_message
    assert (await _answer(box, entry))["status"] == "sent"
    assert _mine(box) == ["needs_action"]


@pytest.mark.asyncio
async def test_a_second_press_sends_nothing_and_a_dead_sign_in_asks_to_reconnect(
    monkeypatch,
) -> None:
    from uuid import uuid4

    from gateway.routes.email import core
    from gateway.routes.tasks import invite_reply

    user = SimpleNamespace(email=ANA, organization_id="o", run_agent=None)
    entry = uuid4()
    monkeypatch.setattr(invite_reply, "_answering", {("o", ANA, str(entry))})
    with pytest.raises(HTTPException) as second:
        await invite_reply.reply_to_invite(
            entry, invite_reply.ReplyIn(answer="accepted", to=HOST), user=user)
    assert (second.value.status_code, second.value.detail) == (409, "in_progress")

    @asynccontextmanager
    async def dead(*a: Any, **kw: Any):
        raise HTTPException(status_code=401, detail="auth")
        yield

    @asynccontextmanager
    async def no_db():
        yield None

    monkeypatch.setattr(core, "provider_session", dead)
    monkeypatch.setattr(invite_reply, "_tenant_session", no_db)
    with pytest.raises(HTTPException) as refused:
        await invite_reply._send(user, ANA, str(uuid4()), HOST, "s", "c")
    assert (refused.value.status_code, refused.value.detail) == (409, "needs_reconnect")
