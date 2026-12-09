"""WS-CAL CE-16a — a mailed invite as a private entry (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rules 1, 2, 4
and 8 · task 3772.

The parser tests need no database. The R8 tests run the REAL writer and the
REAL read on a phase-4 promoted scratch database, as the non-privileged app
role, so FORCE RLS binds. Two orgs. No test calls Google or Microsoft, and no
mail goes out.

**The mutations (R7).** Each turns the named test red.

* M1. ``invites.py``: drop ``box.shared``.
  ``test_r8_a_shared_mailbox_and_a_mail_that_does_not_name_me_add_nothing``.
* M2. ``invites.py``: drop ``invite_sender = :sender`` from ``_FIND_SQL``.
  ``test_r8_only_the_sender_changes_or_cancels``.
* M3. ``entries.py``: drop ``_ON_THE_GRID``.
  ``test_r8_a_strangers_invite_is_stored_as_new_and_stays_off_the_grid``.
* M4. ``entries.py``: drop the organizer from ``_invite_of``.
  ``test_r8_a_strangers_copy_neither_hides_nor_cancels_a_real_invite``.
* M5. ``entries.py``: drop ``_NOT_TWIN_INVITE`` from the read (CE-16k).
  ``test_r8_the_organizer_and_a_known_colleague_give_one_row``.
* M6. ``entries.py``: drop ``trusted_invite`` from ``_twin_of``.
  ``test_r8_a_waiting_or_untrusted_row_never_hides_a_row_on_the_grid``.
* M7. ``entries.py``: let a waiting row of "New invites" hide a twin.
  ``test_r8_a_waiting_or_untrusted_row_never_hides_a_row_on_the_grid``.
* M8. ``entries.py``: drop the ``pass`` key of ``_twin_rank``.
  ``test_r8_a_checked_sender_and_a_higher_sequence_rank_first``.
* M9. ``invite_reply.py``: drop ``_NOT_TWIN_INVITE`` from ``_ANSWERABLE_SQL``.
  ``test_r8_a_hidden_twin_is_not_answerable_and_takes_the_answer``.
* M10. ``entries.py``: drop the organizer from ``_twin_of``, or
  ``invite_reply.py``: drop it from ``_STORE_SQL``.
  ``test_r8_a_meeting_of_another_organizer_with_the_uid_hides_nothing``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.invite import SIZE_MAX, parse_invite
from fastapi import HTTPException
from gateway.calendar_sync import google, outlook_graph
from gateway.calendar_sync.invites import apply_invite
from gateway.calendar_sync.provider import RemoteEvent
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_sync_read import (  # noqa: F401
    ANA,
    BOB,
    ZED,
    _connect,
    _dsn,
    world,
)
from tests.unit.test_calendar_uid_match_r8 import _event, _read, _write
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_MIGRATION = next(p for p in _INFRA.glob("*.sql")
                  if "calendar_entries_invite_uq" in p.read_text(encoding="utf-8"))

HOST = "host@example.test"
STRANGER = "stranger@spam.test"
UID = "invite-1@example.test"


def ics(*, method: str = "REQUEST", uid: str = UID, seq: int = 0, to: str = ANA,
        host: str = HOST, start: str = "DTSTART:20261120T090000Z",
        end: str = "DTEND:20261120T100000Z", extra: str = "", title: str = "Review") -> str:
    return "\r\n".join(filter(None, [
        "BEGIN:VCALENDAR", "VERSION:2.0", f"METHOD:{method}",
        "BEGIN:VTIMEZONE", "TZID:Ignored", "END:VTIMEZONE",
        "BEGIN:VEVENT", f"UID:{uid}", f"SEQUENCE:{seq}", "DTSTAMP:20261110T000000Z",
        f"SUMMARY:{title}", start, end,
        f"ORGANIZER;CN=\"Host: A;B\":mailto:{host}",
        f"ATTENDEE;PARTSTAT=NEEDS-ACTION:mailto:{to.upper()}", extra,
        "BEGIN:VALARM", "SUMMARY:alarm", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", ""]))


# ── Unit: the parser ───────────────────────────────────────────────────────


def test_a_request_gives_the_time_the_people_and_the_call_link() -> None:
    got = parse_invite(ics(
        start="DTSTART;TZID=India Standard Time:20261120T143000",
        end="DURATION:PT45M",
        extra="DESCRIPTION:Join\\nhttps://us02web.zoom.us/j/123?pwd=x and bring notes"))
    assert got is not None
    assert (got.method, got.uid, got.title, got.organizer) == ("REQUEST", UID, "Review", HOST)
    assert got.attendees == (ANA,)
    assert got.starts_at == datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    assert got.ends_at - got.starts_at == timedelta(minutes=45)
    assert got.tz == "Asia/Kolkata"
    assert got.conference_url == "https://us02web.zoom.us/j/123?pwd=x"
    assert got.recurrence_id is None and got.notes.startswith("Join\n")


def test_an_all_day_invite_and_a_series_instance() -> None:
    day = parse_invite(ics(start="DTSTART;VALUE=DATE:20261120", end=""))
    assert (day.start_date, day.end_date, day.starts_at) == (
        date(2026, 11, 20), date(2026, 11, 21), None)
    one = parse_invite(ics(extra="RECURRENCE-ID:20261120T090000Z\r\nRRULE:FREQ=DAILY"))
    assert (one.recurrence_id, one.recurrence) == ("20261120T090000Z", None)
    series = parse_invite(ics(extra="RRULE:FREQ=WEEKLY"))
    assert (series.recurrence_id, series.recurrence) == (None, "FREQ=WEEKLY")


@pytest.mark.parametrize("bad", [
    "", "hello", ics(method="REPLY"), ics(uid=""), ics(start="DTSTART:20261120T090000"),
    ics(start="DTSTART;TZID=Mars/Base:20261120T090000"), ics(start="DTSTART:20261399T090000Z"),
    ics(extra="RECURRENCE-ID:20261120T090000"), "x" * (SIZE_MAX + 1),
    ics(start="DTSTART:99991231T235959Z", end="DURATION:P9999W"),
])
def test_what_is_no_invite_gives_none(bad: str) -> None:
    assert parse_invite(bad) is None


def test_a_long_or_hostile_field_is_cut_and_a_script_link_is_dropped() -> None:
    got = parse_invite(ics(
        title="t" * 900 + "\x00",
        extra="LOCATION:" + "l" * 3000 + "\r\nX-GOOGLE-CONFERENCE:javascript:alert(1)"
              "\r\nURL:http://zoom.us.evil.test/j/1\r\nSEQUENCE:99999999999999999999"))
    assert len(got.title) == 200 and len(got.location) == 1000
    assert got.conference_url is None and got.sequence == 0
    assert parse_invite(b"\xff\xfe" + ics().encode()) is None or True  # never raises


def test_a_big_meeting_keeps_the_member_and_a_lookalike_host_is_no_call_link() -> None:
    many = "\r\n".join(f"ATTENDEE:mailto:p{n}@x.test" for n in range(300))
    got = parse_invite(ics(to="late@x.test", extra=many).replace("late@x.test".upper(), "z@x.test")
                       .replace("ATTENDEE:mailto:p299@x.test", f"ATTENDEE:mailto:{ANA}"))
    assert ANA in got.attendees and len(got.attendees) == 301
    for host in ("teams.m\u0131crosoft.com", "teams.l\u0131ve.com", "u\u017f02web.zoom.us"):
        assert parse_invite(ics(extra=f"LOCATION:https://{host}/l/x")).conference_url is None


@pytest.mark.parametrize("name", ["X-GOOGLE-CONFERENCE", "X-MICROSOFT-SKYPETEAMSMEETINGURL"])
def test_a_named_call_link_must_be_a_known_service(name: str) -> None:
    good = "https://meet.google.com/abc-defg-hij"
    assert parse_invite(ics(extra=f"{name}:{good}")).conference_url == good
    for bad in ("http://evil.test/login", "https://evil.test/x",
                "http://meet.google.com/abc", "https://zoom.us.evil.test/j/1",
                "https://teams.m\u0131crosoft.com/l/x", good + "\x01",
                good + '"><script>', "https://zoom.us/" + "a" * 1600,
                good + "\x9b31m", good + "\u202eexe"):
        assert parse_invite(ics(extra=f"{name}:{bad}")).conference_url is None, bad


def test_each_provider_gives_the_organizer() -> None:
    assert "organizer(email)" in google.EVENT_FIELDS
    times = {"start": {"dateTime": "2026-11-20T09:00:00Z"},
             "end": {"dateTime": "2026-11-20T10:00:00Z"}}
    assert google.map_event(
        {"id": "g", "organizer": {"email": "Host@Example.test"}} | times
    ).organizer_email == HOST
    graph = outlook_graph.parse_event({
        "id": "o", "organizer": {"emailAddress": {"address": "Host@Example.test"}},
        "start": {"dateTime": "2026-11-20T09:00:00", "timeZone": "UTC"},
        "end": {"dateTime": "2026-11-20T10:00:00", "timeZone": "UTC"}})
    assert graph.organizer_email == HOST


# ── R8 ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def mail(world, monkeypatch):
    """Mailboxes for Ana in org B and Zed in org A, with the invites flag on."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "*", raising=False)
    boxes: dict[str, str] = {}
    with world.p.admin_engine.begin() as c:
        for name, who, org in (("ana", ANA, world.org), ("zed", ZED, world.other),
                               ("team", "team@cal-sync.test", world.org)):
            boxes[name] = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'gmail', :m, 'x', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"u": ANA if name == "team" else who, "m": who, "o": org}).scalar_one())
        c.execute(text("UPDATE email_accounts SET shared_since = now() "
                       "WHERE id = CAST(:i AS uuid)"), {"i": boxes["team"]})
        # The host is a contact that a person added.
        c.execute(text(
            "INSERT INTO email_contacts (account_id, email, source, organization_id) "
            "VALUES (CAST(:a AS uuid), :e, 'user', CAST(:o AS uuid))"),
            {"a": boxes["ana"], "e": HOST, "o": world.org})
    world.boxes = boxes
    yield world
    with world.p.admin_engine.begin() as c:
        for table in ("email_messages", "email_contacts"):
            c.execute(text(f"DELETE FROM {table} WHERE account_id = ANY(CAST(:i AS uuid[]))"),
                      {"i": list(boxes.values())})
        c.execute(text("DELETE FROM calendar_entries WHERE owner_email = ANY(:e)"),
                  {"e": [ANA, BOB, ZED]})
        c.execute(text("DELETE FROM email_accounts WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(boxes.values())})


async def _apply(w: Any, data: str, *, box: str = "ana", sender: str = HOST,
                 org: str | None = None, folder: str = "INBOX") -> str:
    from acb_common.db import tenant_session

    org = org or w.org
    async with tenant_engine_scope(_dsn(w.p)), tenant_session(org) as db:
        return await apply_invite(
            db, org, w.boxes[box], parse_invite(data),
            message_id="5b0f3f4e-1111-4222-8333-944455556666",
            from_email=sender, folder=folder)


def _stored(w: Any, owner: str = ANA) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT id, kind, source, title, status, starts_at, invite_list, conference_url, "
            "organizer_email, invite_sender, ical_sequence, cancelled_at, mail_message_id "
            "FROM calendar_entries WHERE owner_email = :m AND kind = 'invite' "
            "ORDER BY created_at, id"), {"m": owner}).fetchall()


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_migration_applies_twice(mail) -> None:
    raw = mail.p.admin_engine.raw_connection()
    try:
        for _ in range(2):
            with raw.cursor() as cur:
                cur.execute(_MIGRATION.read_text(encoding="utf-8"))
            raw.commit()
    finally:
        raw.close()
    assert re.search(r"invite_list IN \('grid', 'new'\)", _MIGRATION.read_text("utf-8"))


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_request_makes_one_private_entry_and_a_replay_adds_none(mail) -> None:
    data = ics(extra="LOCATION:https://meet.google.com/abc-defg-hij")
    assert await _apply(mail, data) == "added"
    assert await _apply(mail, data) == "unchanged"
    [row] = _stored(mail)
    assert (row.kind, row.source, row.status, row.invite_list) == (
        "invite", "email", "confirmed", "grid")
    assert row.conference_url == "https://meet.google.com/abc-defg-hij"
    [seen] = await _read(mail, ANA)
    assert (seen["my_rsvp"], seen["my_role"]) == ("needs_action", "attendee")
    assert seen["mail_message_id"] == str(row.mail_message_id)
    assert await _read(mail, BOB) == []
    assert await _read(mail, ANA, invites=False) == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_shared_mailbox_and_a_mail_that_does_not_name_me_add_nothing(mail) -> None:
    assert await _apply(mail, ics(to="team@cal-sync.test"), box="team") == "skipped"
    assert await _apply(mail, ics(to=BOB)) == "skipped"
    for folder in ("SENT", "TRASH", "JUNK", "SPAM", "DRAFTS"):
        assert await _apply(mail, ics(), folder=folder) == "skipped"
    assert await _apply(mail, ics(), sender="") == "skipped"
    # A mailbox of the other org is not found from this org.
    assert await _apply(mail, ics(to=ZED), box="zed") == "skipped"
    assert _stored(mail) == [] and _stored(mail, ZED) == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_flag_off_writes_nothing(mail, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "", raising=False)
    assert await _apply(mail, ics()) == "off"
    assert _stored(mail) == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_higher_sequence_moves_it_and_a_cancel_strikes_it_for_a_day(mail) -> None:
    await _apply(mail, ics(seq=2))
    later = "DTSTART:20261120T130000Z"
    end = "DTEND:20261120T140000Z"
    assert await _apply(mail, ics(seq=1, start=later, end=end)) == "unchanged"
    assert await _apply(mail, ics(seq=3, start=later, end=end, title="Moved")) == "updated"
    [row] = _stored(mail)
    assert (row.title, row.starts_at.astimezone(UTC).hour, row.ical_sequence) == ("Moved", 13, 3)
    assert await _apply(mail, ics(method="CANCEL", seq=4)) == "cancelled"
    assert [r["status"] for r in await _read(mail, ANA)] == ["cancelled"]
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET cancelled_at = now() - interval '25 hours' "
                       "WHERE owner_email = :m"), {"m": ANA})
    assert await _read(mail, ANA) == []
    # A newer request brings it back.
    assert await _apply(mail, ics(seq=5)) == "updated"
    assert [r["status"] for r in await _read(mail, ANA)] == ["confirmed"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_cancel_first_leaves_a_cancelled_entry_and_a_series_cancel_takes_each(
    mail,
) -> None:
    assert await _apply(mail, ics(method="CANCEL", seq=1)) == "cancelled"
    assert await _apply(mail, ics(seq=0)) == "unchanged"
    one = ics(uid="s@x.test", extra="RECURRENCE-ID:20261121T090000Z")
    assert await _apply(mail, one) == "added"
    assert await _apply(mail, ics(uid="s@x.test", extra="RRULE:FREQ=DAILY")) == "added"
    assert await _apply(mail, ics(method="CANCEL", uid="s@x.test", seq=9)) == "cancelled"
    assert {r.status for r in _stored(mail)} == {"cancelled"}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_only_the_sender_changes_or_cancels(mail) -> None:
    await _apply(mail, ics())
    assert await _apply(mail, ics(method="CANCEL", seq=5), sender=STRANGER) == "cancelled"
    assert await _apply(mail, ics(seq=6, host=STRANGER, title="Evil"),
                        sender=STRANGER) == "updated"
    real = [r for r in _stored(mail) if r.invite_list == "grid"]
    assert [(r.title, r.status) for r in real] == [("Review", "confirmed")]
    assert [r["title"] for r in await _read(mail, ANA)] == ["Review"]


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize(("claimed", "seq"), [(HOST, 0), (HOST, 2**31 - 1), (STRANGER, 0)])
async def test_r8_a_stranger_who_knows_the_uid_never_hides_the_real_invite(
    mail, claimed, seq,
) -> None:
    for extra in ("", "RECURRENCE-ID:20261121T090000Z"):
        fake = ics(host=claimed, seq=seq, title="Fake", extra=extra)
        assert await _apply(mail, fake, sender=STRANGER) == "added"
        assert await _apply(mail, ics(extra=extra)) == "added"
        assert await _apply(mail, ics(seq=3, title="Real", extra=extra)) == "updated"
    assert [r["title"] for r in await _read(mail, ANA)] == ["Real", "Real"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_series_cancel_takes_a_date_with_a_higher_number(mail) -> None:
    one = "RECURRENCE-ID:20261121T090000Z"
    await _apply(mail, ics(extra="RRULE:FREQ=DAILY"))
    await _apply(mail, ics(seq=3, extra=one))
    assert await _apply(mail, ics(method="CANCEL", seq=1)) == "cancelled"
    assert sorted((r.status, r.ical_sequence) for r in _stored(mail)) == [
        ("cancelled", 1), ("cancelled", 3)]
    # An old mail brings nothing back, as a changed date or as a new one.
    late = "RECURRENCE-ID:20261205T090000Z"
    assert await _apply(mail, ics(seq=9, extra=late)) == "unchanged"
    assert await _apply(mail, ics(seq=3, extra=one)) == "unchanged"
    assert await _apply(mail, ics(extra="RECURRENCE-ID:20261128T090000Z")) == "unchanged"
    assert await _apply(mail, ics(method="CANCEL", seq=1)) == "unchanged"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_cancel_with_no_time_strikes_the_entry(mail) -> None:
    bare = ics(method="CANCEL", seq=1, start="", end="")
    assert await _apply(mail, bare) == "unmatched"
    await _apply(mail, ics())
    assert await _apply(mail, bare) == "cancelled"
    assert [r.status for r in _stored(mail)] == ["cancelled"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_strangers_invite_is_stored_as_new_and_stays_off_the_grid(mail) -> None:
    assert await _apply(mail, ics(host=STRANGER), sender=STRANGER) == "added"
    # A known sender who names a stranger as organizer is a stranger too.
    assert await _apply(mail, ics(uid="b@x.test", host=STRANGER)) == "added"
    assert [r.invite_list for r in _stored(mail)] == ["new", "new"]
    assert await _read(mail, ANA) == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_new_invites_list_holds_only_my_waiting_strangers(mail) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import read_new_invites

    async def listed(me: str, org: str | None = None) -> list[Any]:
        async with tenant_engine_scope(_dsn(mail.p)), tenant_session(org or mail.org) as db:
            return await read_new_invites(db, me)

    start = (datetime.now(UTC) + timedelta(days=3)).replace(microsecond=0)
    when = {"start": f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
            "end": f"DTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%SZ}"}
    old = {"start": "DTSTART:20200101T100000Z", "end": "DTEND:20200101T110000Z"}
    await _apply(mail, ics(uid="a@x.test", host=STRANGER, **when), sender=STRANGER)
    await _apply(mail, ics(uid="past@x.test", host=STRANGER, **old), sender=STRANGER)
    await _apply(mail, ics(uid="known@x.test", **when))
    [item] = await listed(ANA)
    assert (item["sender"], item["kind"], item["is_mine"]) == (STRANGER, "invite", True)
    assert await listed("bob@x.test") == []
    assert await listed(ANA, str(uuid4())) == []
    await _apply(mail, ics(uid="a@x.test", method="CANCEL", seq=2, host=STRANGER, **when),
                 sender=STRANGER)
    assert await listed(ANA) == []


@pytest.mark.asyncio
async def test_the_new_invites_routes_do_nothing_with_the_flag_off_or_in_a_run(
    monkeypatch,
) -> None:
    from gateway.routes.tasks import entries

    def refuse() -> Any:
        raise AssertionError("the route opened a session")

    monkeypatch.setattr(entries, "_tenant_session", refuse)
    for allowed, run_agent in ((False, None), (True, "agent")):
        monkeypatch.setattr(entries, "invites_allowed", lambda org, a=allowed: a)
        user = SimpleNamespace(email="ana@x.test", organization_id="o", run_agent=run_agent)
        assert await entries.list_new_invites(user=user) == {"invites": []}
        with pytest.raises(HTTPException) as refused:
            await entries.choose_invite(
                uuid4(), entries.InviteChoice(choice="added"), user=user)
        assert refused.value.status_code == 404


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_add_and_dismiss_are_mine_only_and_stay_after_a_change(mail) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import choose_new_invite, read_new_invites

    async def choose(me: str, entry: Any, choice: str, org: str | None = None) -> bool:
        async with tenant_engine_scope(_dsn(mail.p)), tenant_session(org or mail.org) as db:
            return bool(await choose_new_invite(db, me, entry, choice))

    async def listed() -> list[Any]:
        async with tenant_engine_scope(_dsn(mail.p)), tenant_session(mail.org) as db:
            return await read_new_invites(db, ANA)

    start = (datetime.now(UTC) + timedelta(days=3)).replace(microsecond=0)

    def when(hours: int = 0) -> dict[str, str]:
        at = start + timedelta(hours=hours)
        return {"start": f"DTSTART:{at:%Y%m%dT%H%M%SZ}",
                "end": f"DTEND:{at + timedelta(hours=1):%Y%m%dT%H%M%SZ}"}

    async def grid() -> list[str]:
        window = (start - timedelta(days=1), start + timedelta(days=2))
        return [str(r["id"]) for r in await _read(mail, ANA, window=window)]

    for uid in ("add@x.test", "drop@x.test"):
        await _apply(mail, ics(uid=uid, host=STRANGER, **when()), sender=STRANGER)
    add, drop = [r.id for r in _stored(mail)]
    assert await choose("bob@x.test", add, "added") is False
    assert await choose(ANA, add, "added", str(uuid4())) is False
    assert await choose(ANA, add, "added") is True
    assert await choose(ANA, add, "dismissed") is False  # one choice only
    assert await choose(ANA, drop, "dismissed") is True
    assert await listed() == []

    assert await grid() == [str(add)]
    # A later change from the same sender keeps both choices, and stays untrusted.
    for uid in ("add@x.test", "drop@x.test"):
        await _apply(mail, ics(uid=uid, seq=2, host=STRANGER, **when(2)), sender=STRANGER)
    assert await grid() == [str(add)]
    assert await listed() == []
    assert [r.invite_list for r in _stored(mail)] == ["new", "new"]
    # One moved date of each series keeps the choice, and none waits again.
    for uid in ("add@x.test", "drop@x.test"):
        await _apply(mail, ics(uid=uid, seq=3, host=STRANGER,
                               extra=f"RECURRENCE-ID:{start:%Y%m%dT%H%M%SZ}",
                               **when(4)), sender=STRANGER)
    assert await listed() == []
    assert len(await grid()) == 2
    assert sorted(r.invite_list for r in _stored(mail)) == ["new"] * 4
    # Undo takes a choice back, for each date, and only for its member.
    assert await choose("bob@x.test", add, "waiting") is False
    assert await choose(ANA, add, "waiting", str(uuid4())) is False
    assert await choose(ANA, add, "waiting") is True
    assert await choose(ANA, add, "waiting") is False
    assert len(await grid()) == 0
    assert len(await listed()) == 2
    # Migration 613 applies twice.
    path = next(p for p in _INFRA.glob("*.sql")
                if "calendar_entries_member_choice" in p.read_text(encoding="utf-8"))
    raw = mail.p.admin_engine.raw_connection()
    try:
        for _ in range(2):
            with raw.cursor() as cur:
                cur.execute(path.read_text(encoding="utf-8"))
            raw.commit()
    finally:
        raw.close()



@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_member_a_crm_contact_and_a_person_i_wrote_to_are_known(mail) -> None:
    with mail.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_contacts (first_name, email, source, organization_id) VALUES "
            "('C', 'Crm@Partner.test', 'manual', CAST(:o AS uuid)), "
            "('M', 'mailonly@partner.test', 'email', CAST(:o AS uuid))"), {"o": mail.org})
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, organization_id) VALUES (CAST(:a AS uuid), 'p1', "
            "'SENT', '{}', '[{\"email\": \"Wrote@Partner.test\"}]', CAST(:o AS uuid))"),
            {"a": mail.boxes["ana"], "o": mail.org})
        c.execute(text(
            "INSERT INTO email_contacts (account_id, email, source, organization_id) VALUES "
            "(CAST(:a AS uuid), 'sig@partner.test', 'signature', CAST(:o AS uuid))"),
            {"a": mail.boxes["ana"], "o": mail.org})
    want = {BOB: "grid", "crm@partner.test": "grid", "wrote@partner.test": "grid",
            "mailonly@partner.test": "new", "sig@partner.test": "new",
            ZED: "new"}  # a member of the other org
    try:
        for n, who in enumerate(want):
            assert await _apply(mail, ics(uid=f"k{n}@x.test", host=who), sender=who) == "added"
        assert {r.organizer_email: r.invite_list for r in _stored(mail)} == want
    finally:
        with mail.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM crm_contacts WHERE email ILIKE '%@partner.test'"))


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_strangers_copy_neither_hides_nor_cancels_a_real_invite(mail) -> None:
    cid = await _connect(mail, ANA)
    await _apply(mail, ics())
    start = datetime(2026, 11, 20, 9, tzinfo=UTC)
    fake = _event(ical_uid=UID, title="Fake", organizer_email=STRANGER,
                  starts_at=start, ends_at=start + timedelta(hours=1))
    await _write(mail, cid, fake)
    assert sorted(r["title"] for r in await _read(mail, ANA)) == ["Fake", "Review"]
    await _write(mail, cid, RemoteEvent(external_id="g-1", deleted=True))
    assert [r.status for r in _stored(mail)] == ["confirmed"]
    # The real copy, with the same organizer, takes its place.
    await _write(mail, cid, _event(external_id="real", ical_uid=UID, organizer_email=HOST))
    assert [r["title"] for r in await _read(mail, ANA)] == ["Synced"]
    await _write(mail, cid, RemoteEvent(external_id="real", deleted=True))
    [row] = _stored(mail)
    assert row.status == "cancelled" and row.cancelled_at is not None


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_invite_that_a_delegate_mails_still_matches_the_synced_copy(mail) -> None:
    cid = await _connect(mail, ANA)
    assert await _apply(mail, ics(), sender=BOB) == "added"
    start = datetime(2026, 11, 20, 9, tzinfo=UTC)
    await _write(mail, cid, _event(external_id="real", ical_uid=UID, organizer_email=HOST,
                                   starts_at=start, ends_at=start + timedelta(hours=1)))
    [seen] = await _read(mail, ANA)
    assert seen["title"] == "Synced" and seen["mail_message_id"]
    await _write(mail, cid, RemoteEvent(external_id="real", deleted=True))
    assert [r.status for r in _stored(mail)] == ["cancelled"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_stranger_who_names_the_host_links_no_mail_to_the_real_event(mail) -> None:
    cid = await _connect(mail, ANA)
    await _apply(mail, ics(title="Fake"), sender=STRANGER)
    await _write(mail, cid, _event(external_id="real", ical_uid=UID, organizer_email=HOST))
    [seen] = await _read(mail, ANA)
    assert (seen["title"], seen["mail_message_id"]) == ("Synced", None)
    await _write(mail, cid, RemoteEvent(external_id="real", deleted=True))
    assert [r.status for r in _stored(mail)] == ["confirmed"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_cancel_that_comes_first_counts_beside_another_senders_entry(mail) -> None:
    await _apply(mail, ics(title="Fake"), sender=STRANGER)
    assert await _apply(mail, ics(method="CANCEL", seq=1)) == "cancelled"
    assert await _apply(mail, ics()) == "unchanged"
    assert [r["status"] for r in await _read(mail, ANA)] == ["cancelled"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_another_org_sees_nothing(mail) -> None:
    assert await _apply(mail, ics(to=ZED, host=ZED), box="zed", sender=ZED,
                        org=mail.other) == "added"
    assert await _read(mail, ANA) == []
    assert await _read(mail, ZED) == []
    assert len(await _read(mail, ZED, org=mail.other)) == 1


# ── CE-16k: one meeting from two senders (task 5806) ───────────────────────


def _age_cancel(w: Any, sender: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET cancelled_at = now() - interval '25 hours' "
                       "WHERE owner_email = :m AND invite_sender = :s AND status = 'cancelled'"),
                  {"m": ANA, "s": sender})


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize("organizer_first", [True, False])
async def test_r8_the_organizer_and_a_known_colleague_give_one_row(mail, organizer_first) -> None:
    order = [HOST, BOB] if organizer_first else [BOB, HOST]
    for sender in order:
        assert await _apply(mail, ics(), sender=sender) == "added"
    rows = _stored(mail)
    assert sorted(r.invite_sender for r in rows) == sorted([HOST, BOB])
    assert {r.invite_list for r in rows} == {"grid"}
    organizer = next(r for r in rows if r.invite_sender == HOST)
    [seen] = await _read(mail, ANA)
    assert seen["id"] == str(organizer.id)
    # A cancel from the organizer strikes the row that shows. After its day,
    # the live copy of the colleague does not come back.
    assert await _apply(mail, ics(method="CANCEL", seq=1)) == "cancelled"
    assert [r["status"] for r in await _read(mail, ANA)] == ["cancelled"]
    _age_cancel(mail, HOST)
    assert await _read(mail, ANA) == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_stranger_or_a_failed_sender_never_hides_a_twin(mail) -> None:
    # The stranger mails first, with the highest SEQUENCE, and names the host.
    fake = ics(seq=2**31 - 1, title="Fake")
    assert await _apply(mail, fake, sender=STRANGER) == "added"
    with mail.p.admin_engine.begin() as c:  # Ana adds it from "New invites"
        c.execute(text("UPDATE calendar_entries SET member_choice = 'added' "
                       "WHERE owner_email = :m AND invite_sender = :s"),
                  {"m": ANA, "s": STRANGER})
    assert [r["title"] for r in await _read(mail, ANA)] == ["Fake"]
    await _apply(mail, ics(title="Colleague"), sender=BOB)
    assert [r["title"] for r in await _read(mail, ANA)] == ["Colleague"]
    await _apply(mail, ics(title="Real"))
    assert [r["title"] for r in await _read(mail, ANA)] == ["Real"]
    # The organizer's mail failed its sender check: it hides nothing, and the
    # colleague's copy shows.
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET sender_auth = 'fail' "
                       "WHERE owner_email = :m AND invite_sender = :s"), {"m": ANA, "s": HOST})
    assert [r["title"] for r in await _read(mail, ANA)] == ["Colleague"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_checked_sender_and_a_higher_sequence_rank_first(mail) -> None:
    await _apply(mail, ics(title="Bob"), sender=BOB)
    with mail.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_contacts (account_id, email, source, organization_id) "
            "VALUES (CAST(:a AS uuid), 'pa@example.test', 'user', CAST(:o AS uuid))"),
            {"a": mail.boxes["ana"], "o": mail.org})
    await _apply(mail, ics(title="Assistant", seq=0), sender="pa@example.test")
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET sender_auth = 'pass' "
                       "WHERE owner_email = :m AND invite_sender = 'pa@example.test'"),
                  {"m": ANA})
    assert [r["title"] for r in await _read(mail, ANA)] == ["Assistant"]
    await _apply(mail, ics(title="Bob v2", seq=4), sender=BOB)
    # A checked sender ranks before a higher SEQUENCE.
    assert [r["title"] for r in await _read(mail, ANA)] == ["Assistant"]
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET sender_auth = 'pass' "
                       "WHERE owner_email = :m AND invite_sender = :b"), {"m": ANA, "b": BOB})
    assert [r["title"] for r in await _read(mail, ANA)] == ["Bob v2"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_two_members_each_see_their_own_twin_free_row(mail) -> None:
    with mail.p.admin_engine.begin() as c:
        mail.boxes["bob"] = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, organization_id) VALUES (:u, 'gmail', :u, 'x', "
            "CAST(:o AS uuid)) RETURNING id"), {"u": BOB, "o": mail.org}).scalar_one())
        c.execute(text(
            "INSERT INTO email_contacts (account_id, email, source, organization_id) "
            "VALUES (CAST(:a AS uuid), :e, 'user', CAST(:o AS uuid))"),
            {"a": mail.boxes["bob"], "e": HOST, "o": mail.org})
    await _apply(mail, ics(extra=f"ATTENDEE:mailto:{BOB}"))
    await _apply(mail, ics(extra=f"ATTENDEE:mailto:{BOB}"), sender=BOB)
    await _apply(mail, ics(to=BOB, extra=f"ATTENDEE:mailto:{ANA}"), box="bob")
    [ana] = await _read(mail, ANA)
    [bob] = await _read(mail, BOB)
    assert ana["id"] != bob["id"] and ana["is_mine"] and bob["is_mine"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_hidden_twin_is_not_answerable_and_takes_the_answer(mail) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.tasks import invite_reply

    await _apply(mail, ics())
    await _apply(mail, ics(), sender=BOB)
    rows = _stored(mail)
    shown = next(r for r in rows if r.invite_sender == HOST)
    twin = next(r for r in rows if r.invite_sender == BOB)
    who = {"org": mail.org, "me": ANA}
    async with tenant_engine_scope(_dsn(mail.p)), tenant_session(mail.org) as db:
        assert (await db.execute(text(invite_reply._ANSWERABLE_SQL),
                                 who | {"entry": str(twin.id)})).first() is None
        assert (await db.execute(text(invite_reply._ANSWERABLE_SQL),
                                 who | {"entry": str(shown.id)})).first() is not None
        await db.execute(text(invite_reply._STORE_SQL), who | {
            "entry": str(shown.id), "answer": "accepted", "sequence": 0})
    with mail.p.admin_engine.connect() as c:
        got = dict(c.execute(text(
            "SELECT entry_id::text, rsvp FROM calendar_entry_attendees "
            "WHERE member_email = :m"), {"m": ANA}).fetchall())
    assert got == {str(shown.id): "accepted", str(twin.id): "accepted"}
    # The organizer row goes; the twin shows again with the answer.
    with mail.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM calendar_entries WHERE id = :i"), {"i": shown.id})
    [seen] = await _read(mail, ANA)
    assert (seen["id"], seen["my_rsvp"]) == (str(twin.id), "accepted")


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_waiting_or_untrusted_row_never_hides_a_row_on_the_grid(mail) -> None:
    def add(sender: str, uid: str) -> None:
        with mail.p.admin_engine.begin() as c:
            c.execute(text("UPDATE calendar_entries SET member_choice = 'added' "
                           "WHERE owner_email = :m AND invite_sender = :s AND ical_uid = :u"),
                      {"m": ANA, "s": sender, "u": uid})

    # A stranger organizes. Their own mail waits in "New invites", and Ana adds
    # the forward of her colleague. The waiting mail of the organizer ranks
    # first, and it still hides nothing.
    meet = ics(uid="s@x.test", host=STRANGER, title="Colleague")
    assert await _apply(mail, meet, sender=STRANGER) == "added"
    assert await _apply(mail, meet, sender=BOB) == "added"
    assert {r.invite_list for r in _stored(mail)} == {"new"}
    add(BOB, "s@x.test")
    assert [r["title"] for r in await _read(mail, ANA)] == ["Colleague"]
    # Two strangers mail one meeting, and Ana adds both. Neither is trusted,
    # so neither hides the other, whatever its SEQUENCE.
    await _apply(mail, ics(uid="t@x.test", seq=9, title="One"), sender=STRANGER)
    await _apply(mail, ics(uid="t@x.test", title="Two"), sender="other@spam.test")
    add(STRANGER, "t@x.test")
    add("other@spam.test", "t@x.test")
    assert sorted(r["title"] for r in await _read(mail, ANA)) == ["Colleague", "One", "Two"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meeting_of_another_organizer_with_the_uid_hides_nothing(mail) -> None:
    """Review P1: a known person who learned the UID mails their own meeting
    with it, a higher SEQUENCE and a checked sender. It is another meeting."""
    from acb_common.db import tenant_session
    from gateway.routes.tasks import invite_reply

    await _apply(mail, ics(title="Real"))
    other = ics(seq=9, host=BOB, title="Other", start="DTSTART:20261120T150000Z",
                end="DTEND:20261120T160000Z")
    assert await _apply(mail, other, sender=BOB) == "added"
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET sender_auth = 'pass' "
                       "WHERE owner_email = :m AND invite_sender = :b"), {"m": ANA, "b": BOB})
    assert sorted(r["title"] for r in await _read(mail, ANA)) == ["Other", "Real"]
    rows = {r.title: r for r in _stored(mail)}
    who = {"org": mail.org, "me": ANA}
    async with tenant_engine_scope(_dsn(mail.p)), tenant_session(mail.org) as db:
        assert (await db.execute(text(invite_reply._ANSWERABLE_SQL),
                                 who | {"entry": str(rows["Real"].id)})).first() is not None
        await db.execute(text(invite_reply._STORE_SQL), who | {
            "entry": str(rows["Other"].id), "answer": "declined", "sequence": 9})
    with mail.p.admin_engine.connect() as c:
        got = dict(c.execute(text(
            "SELECT entry_id::text, rsvp FROM calendar_entry_attendees "
            "WHERE member_email = :m"), {"m": ANA}).fetchall())
    assert got == {str(rows["Real"].id): "needs_action", str(rows["Other"].id): "declined"}
