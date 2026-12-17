"""WS-CAL CE-17 — one event across sources (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 3 · task 3771.

The unit tests need no database. The R8 tests run the REAL writer and the REAL
read on a phase-4 promoted scratch database, as the non-privileged app role, so
FORCE RLS binds. Two orgs. No test calls Google or Microsoft.

**Acceptance.** The same meeting from the mail and from Google shows once. The
synced copy keeps the link to the mail. A UID of org A never matches in org B.

**The mutations (R7).** Each turns the named test red.

* M1. ``entries.py``: drop ``_NOT_SHADOWED_INVITE``.
  ``test_r8_one_meeting_from_mail_and_sync_shows_once_with_the_mail``.
* M2. ``entries.py``: drop ``s.owner_email = :me`` from it.
  ``test_r8_a_copy_of_another_member_or_org_never_matches``.
* M3. ``writer.py``: drop ``_NEW_IDENTITY`` from the upsert guard.
  ``test_r8_a_copy_read_before_ce17_gets_its_uid_once``.
* M4. ``ical.py``: keep the date of a GlobalObjectId.
  ``test_the_occurrence_uid_of_exchange_is_the_series_uid``.
"""

# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import ical
from gateway.calendar_sync import flags, google, outlook_graph
from gateway.calendar_sync.provider import RemoteEvent, SyncResult
from gateway.calendar_sync.writer import apply_changes
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_sync_read import (  # noqa: F401
    ANA,
    BOB,
    ZED,
    _call,
    _connect,
    _dsn,
    _scope,
    cred,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_MIGRATION = next(p for p in _INFRA.glob("*.sql")
                  if "calendar_entries_ical_uid_idx" in p.read_text(encoding="utf-8"))

DAY = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
WEEK = (datetime(2026, 11, 16, tzinfo=UTC), datetime(2026, 11, 23, tzinfo=UTC))
UID = "meet-1@example.test"
HOST = "host@example.test"  # the organizer of each row
_GOID = "040000008200E00074C5B7101A82E008"
_TAIL = "B0A1C2D3E4F5A6B7000000000000000010000000AABBCCDD"
SERIES_UID = _GOID + "00000000" + _TAIL
OCCURRENCE_UID = _GOID + "07EA0B14" + _TAIL


# ── Unit: the normal form ──────────────────────────────────────────────────


def test_a_uid_is_unfolded_and_trimmed_and_keeps_its_case() -> None:
    assert ical.norm_uid("  AbC-1@x\r\n .test ") == "AbC-1@x.test"
    for bad in (None, 7, "", "   ", "a" * (ical.UID_MAX + 1)):
        assert ical.norm_uid(bad) is None
    assert ical.norm_uid("a\x00b") == "a�b"
    # The cap is in bytes: the match index holds the UID.
    assert ical.norm_uid("\u754c" * 1000) is None
    assert ical.norm_uid("\u754c" * 341) == "\u754c" * 341
    assert ical.norm_uid("\x00" * 400) is None  # 3 bytes each once replaced


def test_the_occurrence_uid_of_exchange_is_the_series_uid() -> None:
    assert ical.norm_uid(OCCURRENCE_UID.lower()) == SERIES_UID
    assert ical.norm_uid(SERIES_UID) == SERIES_UID
    other = "07EA0B14" * 12  # hex, with no Exchange prefix
    assert ical.norm_uid(other.lower()) == other.lower()


def _wrapped(uid: str) -> str:
    """The Graph ``iCalUId`` of a meeting that another system organized."""
    data = b"vCal-Uid\x01\x00\x00\x00" + uid.encode() + b"\x00"
    return (_GOID + "00000000" + "0" * 32
            + len(data).to_bytes(4, "little").hex() + data.hex())


def test_exchange_gives_back_the_uid_of_a_foreign_meeting() -> None:
    for uid in ("AbC-1@zoom.us", "x" * 600 + "@google.com"):
        assert ical.norm_uid(_wrapped(uid)) == uid
        assert ical.norm_uid(_wrapped(uid).upper()) == uid
    assert ical.norm_uid(_wrapped("u" * (ical.UID_MAX + 1))) is None
    broken = _GOID + "0" * 40 + "05000000" + "7643616C2D55696401000000" + "FFFE00"
    assert ical.norm_uid(broken) == broken.upper()


def test_one_instance_has_one_key_from_each_source() -> None:
    from_google = google.map_event({
        "id": "g1_20261120", "iCalUID": UID, "recurringEventId": "g1",
        "start": {"dateTime": "2026-11-21T15:00:00+05:30"},  # moved
        "end": {"dateTime": "2026-11-21T16:00:00+05:30"},
        "originalStartTime": {"dateTime": "2026-11-20T14:30:00+05:30"}})
    from_graph = outlook_graph.parse_event({
        "id": "o1", "iCalUId": UID, "seriesMasterId": "m", "type": "exception",
        "originalStart": "2026-11-20T09:00:00Z",
        "start": {"dateTime": "2026-11-21T09:30:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": "2026-11-21T10:30:00.0000000", "timeZone": "UTC"}})
    want = "20261120T090000Z"
    assert from_google.recurrence_id == from_graph.recurrence_id == want
    assert from_graph.original_start == DAY
    assert ical.recurrence_id_from_ical("20261120T090000Z") == want
    assert ical.recurrence_id_from_ical("20261120T143000", "India Standard Time") == want
    assert ical.recurrence_id_from_ical("20261120T143000", "Asia/Kolkata") == want


def test_an_all_day_instance_keeps_its_date() -> None:
    from_google = google.map_event({
        "id": "g2", "iCalUID": UID, "recurringEventId": "g",
        "start": {"date": "2026-11-20"}, "end": {"date": "2026-11-21"},
        "originalStartTime": {"date": "2026-11-20"}})
    from_graph = outlook_graph.parse_event({
        "id": "o2", "iCalUId": UID, "seriesMasterId": "m", "isAllDay": True,
        "originalStart": "2026-11-19T18:30:00Z",
        "originalStartTimeZone": "India Standard Time",
        "start": {"dateTime": "2026-11-19T18:30:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": "2026-11-20T18:30:00.0000000", "timeZone": "UTC"}})
    assert from_google.recurrence_id == ical.recurrence_id_from_ical("20261120") == "20261120"
    assert from_graph.recurrence_id == "20261120", from_graph


def test_a_value_that_cannot_be_known_is_none() -> None:
    assert ical.recurrence_id_from_ical("20261120T090000") is None  # floating
    assert ical.recurrence_id_from_ical("20261120T090000", "Mars/Base") is None
    assert ical.recurrence_id_from_ical("20261399") is None
    assert ical.recurrence_id_timed(datetime(2026, 11, 20, 9)) is None


def test_a_single_event_has_no_recurrence_id_and_google_is_asked_for_the_uid() -> None:
    assert "iCalUID" in google.EVENT_FIELDS
    single = google.map_event({
        "id": "s", "iCalUID": UID, "start": {"dateTime": "2026-11-20T09:00:00Z"},
        "end": {"dateTime": "2026-11-20T10:00:00Z"},
        "originalStartTime": {"dateTime": "2026-11-20T09:00:00Z"}})
    assert (single.ical_uid, single.recurrence_id) == (UID, None)


def _graph(**over: Any) -> RemoteEvent:
    base = {"id": "o", "iCalUId": OCCURRENCE_UID,
            "start": {"dateTime": "2026-11-20T09:00:00.0000000", "timeZone": "UTC"},
            "end": {"dateTime": "2026-11-20T10:00:00.0000000", "timeZone": "UTC"}}
    return outlook_graph.parse_event(base | over)


def test_graph_gives_the_series_uid_and_guesses_no_instance() -> None:
    occurrence = _graph(type="occurrence", seriesMasterId="m",
                        originalStart="2026-11-20T09:00:00Z")
    assert (occurrence.ical_uid, occurrence.recurrence_id) == (SERIES_UID, "20261120T090000Z")
    single = _graph(type="singleInstance")
    assert (single.recurrence_id, single.original_start) == (None, None)
    lost = _graph(type="occurrence")  # no series and no original start
    assert (lost.ical_uid, lost.recurrence_id) == (None, None)


# ── R8 ─────────────────────────────────────────────────────────────────────


def _insert(w: Any, member: str, *, org: str | None = None, kind: str = "invite",
            source: str = "email", uid: str | None = UID, rid: str | None = None,
            rule: str | None = None, mail: str | None = None, conn: str | None = None,
            ext: str | None = None, start: datetime = DAY, status: str = "confirmed",
            series: str | None = None, title: str = "Invite",
            host: str | None = HOST) -> str:
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, source, "
            "title, starts_at, ends_at, status, ical_uid, recurrence_id, recurrence, "
            "mail_message_id, connection_id, external_id, external_series_id, "
            "organizer_email) VALUES "
            "(CAST(:o AS uuid), :m, :k, :s, :t, :a, :b, :st, :u, :r, :rule, "
            "CAST(:mail AS uuid), CAST(:c AS uuid), :x, :series, :host) RETURNING id"), {
                "host": host,
                "o": org or w.org, "m": member, "k": kind, "s": source, "t": title,
                "a": start, "b": start + timedelta(hours=1), "st": status, "u": uid,
                "r": rid, "rule": rule, "mail": mail, "c": conn, "x": ext,
                "series": series}).scalar_one())


def _copy(w: Any, member: str, conn: str, *, source: str = "google", ext: str = "g-1",
          **kw: Any) -> str:
    return _insert(w, member, kind="external", source=source, conn=conn, ext=ext,
                   title=kw.pop("title", "Synced"), **kw)


async def _read(w: Any, me: str, *, org: str | None = None, invites: bool = True,
                window: tuple[datetime, datetime] = WEEK) -> list[dict[str, Any]]:
    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import read_my_entries

    async with _scope(w, org), tenant_session(org or w.org) as db:
        return await read_my_entries(db, me, *window, invites=invites)


async def _write(w: Any, cid: str, *changes: RemoteEvent, full: bool = False,
                 source: str = "google") -> Any:
    from acb_common.db import tenant_session
    from gateway.connections import store

    async with tenant_engine_scope(_dsn(w.p)), tenant_session(w.org) as db:
        conn = await store.lock_by_id(db, w.org, cid)
        return await apply_changes(
            db, w.org, conn, source, SyncResult(list(changes), "c", full))


def _event(**over: Any) -> RemoteEvent:
    return RemoteEvent(**({"external_id": "g-1", "title": "Synced", "etag": "e1",
                           "starts_at": DAY, "ends_at": DAY + timedelta(hours=1),
                           "ical_uid": UID, "organizer_email": HOST} | over))


def _status(w: Any, entry: str) -> tuple[str, str | None]:
    with w.p.admin_engine.connect() as c:
        r = c.execute(text("SELECT status, ical_uid FROM calendar_entries "
                           "WHERE id = CAST(:i AS uuid)"), {"i": entry}).one()
    return r.status, r.ical_uid


def _titles(rows: list[dict[str, Any]]) -> list[str]:
    return sorted(r["title"] for r in rows)


MAIL = "5b0f3f4e-1111-4222-8333-944455556666"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_migration_applies_twice_and_widens_two_checks(world) -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")

    def values(name: str) -> set[str]:
        body = re.search(rf"CONSTRAINT {name}\s+CHECK \((.*?)\);", sql, re.S).group(1)
        return set(re.findall(r"'([a-z_]+)'", body))

    assert values("calendar_entries_kind") == {"event", "external", "invite"}
    assert values("calendar_entries_source") == {"metorite", "google", "outlook", "email"}
    raw = world.p.admin_engine.raw_connection()
    try:
        for _ in range(2):
            with raw.cursor() as cur:
                cur.execute(sql)
            raw.commit()
    finally:
        raw.close()
    _insert(world, ANA, mail=MAIL)
    _insert(world, ANA, kind="event", source="metorite", uid=None)
    with pytest.raises(IntegrityError):
        _insert(world, ANA, kind="rsvp")
    with pytest.raises(IntegrityError):
        _insert(world, ANA, source="yahoo")


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize("source", ["google", "outlook"])
async def test_r8_one_meeting_from_mail_and_sync_shows_once_with_the_mail(world, source) -> None:
    cid = await _connect(world, ANA)
    _insert(world, ANA, mail=MAIL)
    alone = await _read(world, ANA)
    assert [(r["kind"], r["mail_message_id"]) for r in alone] == [("invite", MAIL)]
    _copy(world, ANA, cid, source=source)
    rows = await _read(world, ANA)
    assert [(r["title"], r["mail_message_id"]) for r in rows] == [("Synced", MAIL)]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_one_instance_never_hides_another(world) -> None:
    cid = await _connect(world, ANA)
    first, second = "20261120T090000Z", "20261121T090000Z"
    _insert(world, ANA, rid=first, mail=MAIL, title="Invite 1")
    _insert(world, ANA, rid=second, title="Invite 2", start=DAY + timedelta(days=1))
    _insert(world, ANA, title="Invite single")
    _copy(world, ANA, cid, rid=first, series="g")
    assert _titles(await _read(world, ANA)) == ["Invite 2", "Invite single", "Synced"]
    # An instance with no known original start matches nothing.
    _copy(world, ANA, cid, ext="g-2", series="g", title="Unknown")
    assert "Invite single" in _titles(await _read(world, ANA))


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_series_invite_hides_when_its_instances_are_synced(world) -> None:
    cid = await _connect(world, ANA)
    _insert(world, ANA, rule="FREQ=DAILY", mail=MAIL)
    _copy(world, ANA, cid, rid="20261120T090000Z", series="g", ext="a")
    _copy(world, ANA, cid, rid="20261121T090000Z", series="g", ext="b",
          start=DAY + timedelta(days=1))
    rows = await _read(world, ANA)
    assert [(r["title"], r["mail_message_id"]) for r in rows] == [("Synced", MAIL)] * 2


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_cancelled_copy_hides_and_a_disconnect_brings_the_invite_back(world) -> None:
    cid = await _connect(world, ANA)
    invite = _insert(world, ANA, mail=MAIL)
    _copy(world, ANA, cid, status="cancelled")
    assert _titles(await _read(world, ANA)) == ["Synced"]
    async with _scope(world):
        resp = await _call(world, "DELETE", f"/tasks/calendar/connections/{cid}", ANA)
    assert resp.status_code == 200, resp.text
    assert _titles(await _read(world, ANA)) == ["Invite"]
    assert _status(world, invite)[0] == "confirmed"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_copy_outside_the_window_still_wins(world) -> None:
    cid = await _connect(world, ANA)
    _insert(world, ANA, mail=MAIL)
    later = DAY + timedelta(days=30)
    _copy(world, ANA, cid, start=later)
    assert await _read(world, ANA) == []
    there = await _read(world, ANA, window=(later - timedelta(days=1), later + timedelta(days=1)))
    assert [r["mail_message_id"] for r in there] == [MAIL]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_copy_of_another_member_or_org_never_matches(world) -> None:
    mine = await _connect(world, ANA)
    theirs = await _connect(world, BOB)
    foreign = await _connect(world, ZED, org=world.other)
    _insert(world, ANA, mail=MAIL)
    _copy(world, BOB, theirs)
    _copy(world, ZED, foreign, org=world.other)
    assert [(r["title"], r["mail_message_id"]) for r in await _read(world, ANA)] == [
        ("Invite", MAIL)]
    _copy(world, ANA, mine, ext="mine")
    # A seat for Bob on Ana's synced copy. The copy, and the link to her mail,
    # are not for him: CE-10g, a synced copy is its owner's alone.
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO calendar_entry_attendees (organization_id, entry_id, member_email, "
            "role, rsvp) SELECT organization_id, id, :b, 'attendee', 'accepted' "
            "FROM calendar_entries WHERE external_id = 'mine'"), {"b": BOB})
    shared = [r for r in await _read(world, BOB) if not r["is_mine"]]
    assert shared == []
    # Org B: the same UID there matches nothing of org A.
    _insert(world, ZED, org=world.other, uid="only-b", mail=MAIL)
    # The same address holds a copy with that UID in the other org.
    _copy(world, ZED, mine, uid="only-b", ext="x", title="Other org")
    assert _titles(await _read(world, ZED, org=world.other)) == ["Invite", "Synced"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_two_synced_copies_show_once(world) -> None:
    g = await _connect(world, ANA)
    o = await _connect(world, BOB)  # stands for a second account of Ana
    _copy(world, ANA, g, title="From Google")
    _copy(world, ANA, o, source="outlook", ext="o-1", title="From Outlook",
          status="cancelled")
    assert _titles(await _read(world, ANA)) == ["From Google"]
    assert _titles(await _read(world, ANA, invites=False)) == ["From Google"]
    # A planted copy of another organizer hides nothing: both show.
    _copy(world, ANA, g, uid="planted", ext="g-p", title="Real")
    planted = _copy(world, ANA, o, uid="planted", source="outlook", ext="o-p",
                    title="Planted", host="stranger@example.test")
    for flag in (False, True):
        assert _titles(await _read(world, ANA, invites=flag)) == [
            "From Google", "Planted", "Real"]
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM calendar_entries WHERE id = CAST(:i AS uuid) "
                       "OR external_id = 'g-p'"), {"i": planted})
    # A copy at another time hides nothing: both show.
    _copy(world, ANA, g, uid="moved", ext="g-2", title="A")
    _copy(world, ANA, o, uid="moved", source="outlook", ext="o-2", title="B",
          start=DAY + timedelta(hours=2))
    assert _titles(await _read(world, ANA)) == ["A", "B", "From Google"]


async def _account(w: Any, provider: str, name: str) -> str:
    """One more calendar account of Ana (CE-10i-2)."""
    from acb_common.db import tenant_session
    from gateway.calendar_sync.provider import OWNING_APP
    from gateway.connections import store

    async with tenant_engine_scope(_dsn(w.p)), tenant_session(w.org) as db:
        conn = await store.save_credential(
            db, w.org, provider, OWNING_APP,
            cred(provider_meta={"account_email": f"{name}@acct.test", "account_id": name}),
            connected_by=ANA, scope_kind=store.SCOPE_MEMBER, member_email=ANA,
            scopes=())
    return conn.id


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize("invites", [False, True])
async def test_r8_one_meeting_in_three_accounts_shows_once(world, invites) -> None:
    """CE-10i-4. Each time the copy that shows goes, the next copy shows."""
    for n, (provider, source) in enumerate((
            ("outlook_calendar", "outlook"), ("outlook_calendar", "outlook"),
            ("google_calendar", "google"))):
        cid = await _account(world, provider, f"acct{n}")
        _copy(world, ANA, cid, source=source, ext=f"x-{n}", title=f"Copy {n}")
        # The same meeting of a colleague is not a copy of mine.
        assert len(await _read(world, ANA, invites=invites)) == 1
    _copy(world, BOB, cid, ext="bob", title="Of Bob")
    seen = []
    for left in (3, 2, 1):
        [shown] = await _read(world, ANA, invites=invites)
        seen.append(shown["source"])
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM calendar_entries WHERE id = CAST(:i AS uuid)"),
                      {"i": shown["id"]})
        assert len(await _read(world, ANA, invites=invites)) == (1 if left > 1 else 0)
    # Metorite can answer an Outlook copy, so the Outlook copies come first.
    assert seen == ["outlook", "outlook", "google"]
    assert len(await _read(world, BOB, invites=invites)) == 1


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_with_the_flag_off_no_invite_shows_and_no_key_is_added(world) -> None:
    cid = await _connect(world, ANA)
    _insert(world, ANA, mail=MAIL)
    _copy(world, ANA, cid, uid="other")
    rows = await _read(world, ANA, invites=False)
    assert _titles(rows) == ["Synced"] and "mail_message_id" not in rows[0]


def test_the_flag_is_off_by_default_and_names_its_orgs(monkeypatch) -> None:
    from acb_common import get_settings

    settings = get_settings()
    assert type(settings).model_fields["calendar_invites_orgs"].default == ""
    monkeypatch.setattr(settings, "calendar_invites_orgs", "", raising=False)
    assert not flags.invites_allowed("acme") and not flags.invites_allowed(None)
    monkeypatch.setattr(settings, "calendar_invites_orgs", "acme", raising=False)
    assert flags.invites_allowed("acme") and not flags.invites_allowed("other")
    monkeypatch.setattr(settings, "calendar_invites_orgs", "*", raising=False)
    assert flags.invites_allowed("other") and not flags.invites_allowed(None)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_copy_read_before_ce17_gets_its_uid_once(world) -> None:
    cid = await _connect(world, ANA)
    old = _copy(world, ANA, cid, uid=None)
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET etag = 'e1' WHERE id = CAST(:i AS uuid)"),
                  {"i": old})
    assert (await _write(world, cid, _event())).updated == 1
    assert _status(world, old)[1] == UID
    assert (await _write(world, cid, _event())).updated == 0
    # A read with no UID never clears the stored one.
    await _write(world, cid, _event(etag="e2", ical_uid=None))
    assert _status(world, old)[1] == UID


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_bad_uid_never_fails_the_batch(world) -> None:
    cid = await _connect(world, ANA)
    out = await _write(world, cid,
                       _event(external_id="big", ical_uid=ical.norm_uid("u" * 5000)),
                       _event(external_id="nul", ical_uid=ical.norm_uid("a\x00b")),
                       _event(external_id="wide", ical_uid=ical.norm_uid("\u754c" * 1000)),
                       _event(external_id="most", ical_uid=ical.norm_uid("\U0001f600" * 256)))
    assert out.added == 4


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize(("flag", "want"), [("*", "cancelled"), ("", "confirmed")])
async def test_r8_a_delete_at_the_provider_cancels_the_invite(
    world, monkeypatch, flag, want,
) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", flag, raising=False)
    cid = await _connect(world, ANA)
    invite = _insert(world, ANA, mail=MAIL)
    other = _insert(world, ANA, rid="20261127T090000Z")
    await _write(world, cid, _event(), _event(external_id="g-twin"))
    # One copy is left, so the invite stays as it is.
    await _write(world, cid, RemoteEvent(external_id="g-twin", deleted=True))
    assert _status(world, invite)[0] == "confirmed"
    out = await _write(world, cid, RemoteEvent(external_id="g-1", deleted=True))
    assert out.removed == 1
    assert (_status(world, invite)[0], _status(world, other)[0]) == (want, "confirmed")


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_prune_of_a_full_read_cancels_nothing(world, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "*", raising=False)
    cid = await _connect(world, ANA)
    invite = _insert(world, ANA, mail=MAIL)
    await _write(world, cid, _event())
    assert (await _write(world, cid, full=True)).removed == 1
    assert _status(world, invite)[0] == "confirmed"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_series_invite_ends_with_the_last_copy_of_its_uid(world, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_invites_orgs", "*", raising=False)
    cid = await _connect(world, ANA)
    series = _insert(world, ANA, rule="FREQ=DAILY", mail=MAIL)
    first = _event(external_id="a", external_series_id="g", recurrence_id="20261120T090000Z")
    second = _event(external_id="b", external_series_id="g", recurrence_id="20261121T090000Z")
    await _write(world, cid, first, second)
    await _write(world, cid, RemoteEvent(external_id="a", deleted=True))
    assert _status(world, series)[0] == "confirmed"
    # The series is written again in ONE read: the invite stays.
    third = _event(external_id="c", external_series_id="g2", recurrence_id="20261121T100000Z")
    await _write(world, cid, RemoteEvent(external_id="b", deleted=True), third)
    assert _status(world, series)[0] == "confirmed"
    await _write(world, cid, RemoteEvent(external_id="c", deleted=True))
    assert _status(world, series)[0] == "cancelled"
    assert [r["status"] for r in await _read(world, ANA)] == ["cancelled"]
