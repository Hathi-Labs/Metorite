"""WS-CAL CE-10e: the sync reads every calendar the member owns or may edit (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1a point 6, task 5839.

The provider answers from RECORDED replies. No test calls Google or Microsoft.
The R8 tests run the REAL engine, the REAL writer and the REAL ``/tasks``
router on a promoted scratch database, as the app role, so FORCE RLS binds.

**The mutations (R7).** Each turns the named test red.

* M1. ``engine.py``: one cursor for all calendars (save the last one only).
  ``test_r8_each_calendar_keeps_its_own_cursor``.
* M2. ``engine.py``: a 410 on one calendar empties the whole map.
  ``test_r8_a_410_on_one_calendar_keeps_the_other_cursor``.
* M3. ``engine.py``: drop ``DROP_CALENDARS_SQL``. An unticked calendar kept its rows.
  ``test_r8_an_unticked_calendar_loses_its_rows_and_the_primary_keeps_its``.
* M4. ``connections.readable_calendars``: drop the Metorite check. The calendar
  "Metorite" was read back as external rows.
  ``test_readable_calendars_skip_metorite_special_and_read_only``.
* M5. ``writer.py``: drop ``_OF_CALENDAR`` from ``_PRUNE_SQL``. A full read of one
  calendar pruned the rows of the other.
  ``test_r8_a_full_read_of_one_calendar_never_prunes_another``.
* M6. ``entries.py``: drop the calendar clause of ``_NOT_SECOND_COPY``. One
  meeting in two calendars of one account showed twice.
  ``test_r8_one_meeting_in_two_calendars_of_one_account_shows_once``.
"""

# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from fastapi import FastAPI, Request
from gateway.calendar_sync import connections
from gateway.calendar_sync.provider import CalendarInfo, RemoteEvent, SyncResult
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_sync_read import (  # noqa: F401
    ANA,
    FakeHttp,
    _connect,
    _dsn,
    _meta,
    _scope,
    _sync,
    answer,
    fixture,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_MIGRATION = next(p for p in _INFRA.glob("*.sql")
                  if "ADD COLUMN IF NOT EXISTS external_calendar_id" in p.read_text(encoding="utf-8"))

PRIMARY = "ana@example.test"
TEAM = "team1"
LIST = {"kind": "calendar#calendarList", "items": [
    {"id": PRIMARY, "summary": "Ana", "primary": True, "accessRole": "owner"},
    {"id": TEAM, "summary": "Team", "accessRole": "writer"},
    {"id": "shared-ro", "summary": "Boss (read only)", "accessRole": "reader"},
    {"id": "met-cal", "summary": "Metorite", "accessRole": "owner"},
    {"id": "en.indian#holiday@group.v.calendar.google.com", "summary": "Holidays",
     "accessRole": "owner"},
]}
DAY = "2026-11-18T10:00:00Z"


def _ev(eid: str, title: str, etag: str = "1", start: str = DAY) -> dict[str, Any]:
    return {"kind": "calendar#event", "id": eid, "etag": f'"{etag}"', "status": "confirmed",
            "summary": title, "start": {"dateTime": start}, "end": {"dateTime": start[:11] + "11:00:00Z"}}


def _page(token: str, *items: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "calendar#events", "items": list(items), "nextSyncToken": token}


def _routes(w: Any, *, primary: list[Any], team: list[Any], calendars: dict | None = None) -> None:
    """Fresh recorded replies: the list, then the pages of each calendar."""
    w.http.routes = {}
    w.http.calls.clear()
    w.http.on("GET", "/users/me/calendarList", answer(calendars or LIST))
    w.http.on("GET", "/calendars/primary/events", *primary)
    w.http.on("GET", f"/calendars/{TEAM}/events", *team)


def _rows(w: Any) -> dict[str, Any]:
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT external_id, title, external_calendar_id FROM calendar_entries "
            "WHERE owner_email = :m AND kind = 'external'"), {"m": ANA}).fetchall()
    return {r.external_id: r for r in rows}


def _sent_tokens(w: Any, cal: str) -> list[str | None]:
    return [c[2].get("syncToken") for c in w.http.calls
            if c[0] == "GET" and c[1].split("?")[0].endswith(f"/calendars/{cal}/events")]


async def _two_syncs(w: Any, cid: str) -> None:
    """The first sync reads the primary calendar, the next one the rest."""
    first = await _sync(w, cid)
    assert first.status == "ok", first
    second = await _sync(w, cid)
    assert second.status == "ok", second


async def _patch(w: Any, cid: str, body: dict[str, Any]) -> httpx.Response:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from gateway.routes.tasks import router as tasks_router

    me = UserContext(email=ANA, role=UserRole.EMPLOYEE,
                     access=build_access(["feature:tasks"]), organization_id=w.org)

    async def who(request: Request) -> Any:
        return me

    app = FastAPI()
    app.include_router(tasks_router)
    app.dependency_overrides[get_current_user] = who
    async with _scope(w), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                            base_url="http://gateway.test") as client:
        return await client.patch(f"/tasks/calendar/connections/{cid}", json=body)


# ── Unit ────────────────────────────────────────────────────────────────────


def test_readable_calendars_skip_metorite_special_and_read_only() -> None:
    listed = [
        CalendarInfo("b", "Team", False, True),
        CalendarInfo("ro", "Boss", False, False),
        CalendarInfo("met", "Other name", False, True),
        CalendarInfo("named", "Metorite", False, True),
        CalendarInfo("h", "Holidays", False, True, special=True),
        CalendarInfo("p", "Ana", True, True),
        CalendarInfo("b", "Team again", False, True),
    ]
    out = connections.readable_calendars(listed, "met")
    assert out == [{"id": "p", "name": "Ana", "primary": True},
                   {"id": "b", "name": "Team", "primary": False}]


def test_the_provider_marks_holiday_and_birthday_calendars() -> None:
    from gateway.calendar_sync import google

    assert google._special_calendar("en.indian#holiday@group.v.calendar.google.com")
    assert google._special_calendar("addressbook#contacts@group.v.calendar.google.com")
    assert not google._special_calendar("team1@group.calendar.google.com")


def test_the_migration_is_expand_only() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS external_calendar_id TEXT NULL" in sql
    assert "DROP" not in sql.upper().replace("-- ", "") or "DROP" not in sql
    assert "NOT NULL" not in sql


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_migration_applies_twice(world) -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    with world.p.admin_engine.begin() as c:
        c.exec_driver_sql(sql)
        c.exec_driver_sql(sql)
        kind = c.execute(text(
            "SELECT is_nullable FROM information_schema.columns WHERE table_name = "
            "'calendar_entries' AND column_name = 'external_calendar_id'")).scalar()
    assert kind == "YES"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_each_calendar_keeps_its_own_cursor(world) -> None:
    _routes(world,
            primary=[answer(_page("P-1", _ev("p1", "Mine"))),
                     answer(_page("P-2", _ev("p2", "Mine too")))],
            team=[answer(_page("T-1", _ev("t1", "Team sync"))),
                  answer(_page("T-2"))])
    cid = await _connect(world, ANA)
    first = await _sync(world, cid)
    # The first sync reads the primary calendar only, so its events show at once.
    assert first.status == "ok" and _sent_tokens(world, TEAM) == []
    assert set(_rows(world)) == {"p1"}
    await _sync(world, cid)
    rows = _rows(world)
    assert set(rows) == {"p1", "p2", "t1"}
    assert rows["p1"].external_calendar_id == PRIMARY
    assert rows["t1"].external_calendar_id == TEAM
    meta = _meta(world, cid).provider_meta
    assert json.loads(meta["sync_cursors"]) == {PRIMARY: "P-2", TEAM: "T-1"}
    # The list holds the primary and the team calendar only. Never the
    # read-only, the "Metorite" or the holiday calendar.
    assert [c["id"] for c in json.loads(meta["calendars"])] == [PRIMARY, TEAM]
    await _sync(world, cid)
    assert _sent_tokens(world, TEAM)[-1] == "T-1"
    assert _sent_tokens(world, "primary")[-1] == "P-2"
    assert json.loads(_meta(world, cid).provider_meta["sync_cursors"])[TEAM] == "T-2"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_410_on_one_calendar_keeps_the_other_cursor(world) -> None:
    gone = answer(fixture("google_events_gone.json"), status=410)
    _routes(world,
            primary=[answer(_page("P-1", _ev("p1", "Mine"))), answer(_page("P-2"))],
            team=[answer(_page("T-1", _ev("t1", "Team"), _ev("t-old", "Old"))), gone,
                  answer(_page("T-9", _ev("t1", "Team", etag="2")))])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    assert set(_rows(world)) == {"p1", "t1", "t-old"}
    out = await _sync(world, cid)
    assert out.status == "ok", out
    # The team calendar was read again in full: its gone event is pruned. The
    # primary rows stay, and the primary cursor moved on, not back to a list.
    assert set(_rows(world)) == {"p1", "t1"}
    cursors = json.loads(_meta(world, cid).provider_meta["sync_cursors"])
    assert cursors == {PRIMARY: "P-2", TEAM: "T-9"}
    assert _sent_tokens(world, "primary")[-1] == "P-2"
    assert _sent_tokens(world, TEAM)[-1] is None  # the full read after the 410


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_full_read_of_one_calendar_never_prunes_another(world) -> None:
    _routes(world,
            primary=[answer(_page("P-1", _ev("p1", "Mine")))],
            team=[answer(_page("T-1", _ev("t1", "Team")))])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    # A forced full read: each calendar lists only its own events.
    out = await _sync(world, cid, force_full=True)
    assert out.status == "ok" and set(_rows(world)) == {"p1", "t1"}, out


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_unticked_calendar_loses_its_rows_and_the_primary_keeps_its(world) -> None:
    _routes(world,
            primary=[answer(_page("P-1", _ev("p1", "Mine")))],
            team=[answer(_page("T-1", _ev("t1", "Team")))])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    resp = await _patch(world, cid, {"calendars": [{"id": TEAM, "on": False}]})
    assert resp.status_code == 200, resp.text
    ticks = {c["id"]: c["on"] for c in resp.json()["calendars"]}
    assert ticks == {PRIMARY: True, TEAM: False}
    before = len(world.http.calls)
    await _sync(world, cid)
    assert set(_rows(world)) == {"p1"}
    # No read of the unticked calendar.
    assert not [c for c in world.http.calls[before:] if f"/calendars/{TEAM}/" in c[1]]
    # An id that is not on the list is refused, and plants nothing.
    bad = await _patch(world, cid, {"calendars": [{"id": "evil", "on": False}]})
    assert bad.status_code == 422
    assert (await _patch(world, cid, {})).status_code == 422
    # Tick it again: the calendar reads in full, and its rows come back.
    assert (await _patch(world, cid, {"calendars": [{"id": TEAM, "on": True}]})).status_code == 200
    await _sync(world, cid)
    assert set(_rows(world)) == {"p1", "t1"}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_unticked_primary_drops_the_rows_from_before_ce10e(world) -> None:
    _routes(world, primary=[answer(_page("P-1", _ev("p1", "Mine")))],
            team=[answer(_page("T-1", _ev("t1", "Team")))])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    with world.p.admin_engine.begin() as c:  # a row of the old code: no calendar
        c.execute(text("UPDATE calendar_entries SET external_calendar_id = NULL "
                       "WHERE external_id = 'p1' AND owner_email = :m"), {"m": ANA})
    assert (await _patch(world, cid, {"calendars": [{"id": PRIMARY, "on": False}]})).status_code == 200
    await _sync(world, cid)
    assert set(_rows(world)) == {"t1"}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_calendar_that_went_away_is_skipped_and_listed_again(world) -> None:
    _routes(world, primary=[answer(_page("P-1", _ev("p1", "Mine"))), answer(_page("P-2"))],
            team=[answer(_page("T-1", _ev("t1", "Team"))), answer({"error": {}}, status=404)])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    out = await _sync(world, cid)
    assert out.status == "ok", out
    meta = _meta(world, cid).provider_meta
    # The failed calendar stays on the list, so the member can still untick it.
    assert [c["id"] for c in json.loads(meta["calendars"])] == [PRIMARY, TEAM]
    assert "p1" in _rows(world)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_one_google_event_in_two_calendars_is_one_row(world) -> None:
    _routes(world, primary=[answer(_page("P-1", _ev("both", "Shared")))],
            team=[answer(_page("T-1", _ev("both", "Shared")))])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    rows = _rows(world)
    assert set(rows) == {"both"} and rows["both"].external_calendar_id == PRIMARY


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_event_moved_into_an_earlier_calendar_keeps_its_row(world) -> None:
    """Google keeps the id on "Move to". The primary reads first, then the team
    calendar reports the event gone. The row must stay, now in the primary."""
    gone = {"kind": "calendar#event", "id": "mv", "status": "cancelled"}
    _routes(world,
            primary=[answer(_page("P-1")), answer(_page("P-1b")),
                     answer(_page("P-2", _ev("mv", "Moved", etag="2")))],
            team=[answer(_page("T-1", _ev("mv", "Moved"))), answer(_page("T-2", gone))])
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    assert _rows(world)["mv"].external_calendar_id == TEAM
    out = await _sync(world, cid)
    assert out.status == "ok", out
    rows = _rows(world)
    assert "mv" in rows and rows["mv"].external_calendar_id == PRIMARY
    # Later, a delete from the primary calendar removes it.
    world.http.on("GET", "/calendars/primary/events", answer(_page("P-3", dict(gone))))
    world.http.on("GET", f"/calendars/{TEAM}/events", answer(_page("T-3")))
    await _sync(world, cid)
    assert "mv" not in _rows(world)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_no_provider_call_runs_with_a_session_open(world, monkeypatch) -> None:
    from gateway.calendar_sync import engine

    _routes(world, primary=[answer(_page("P-1", _ev("p1", "Mine")))],
            team=[answer(_page("T-1", _ev("t1", "Team")))])
    open_sessions = 0
    real_session = engine.tenant_session

    @asynccontextmanager
    async def counted(*a: Any, **kw: Any) -> Any:
        nonlocal open_sessions
        open_sessions += 1
        try:
            async with real_session(*a, **kw) as db:
                yield db
        finally:
            open_sessions -= 1

    monkeypatch.setattr(engine, "tenant_session", counted)
    seen: list[int] = []
    for name in ("sync", "list_calendars"):
        real = getattr(world.prov, name)

        async def spy(*a: Any, _real: Any = real, **kw: Any) -> Any:
            seen.append(open_sessions)
            return await _real(*a, **kw)

        monkeypatch.setattr(world.prov, name, spy)
    cid = await _connect(world, ANA)
    await _two_syncs(world, cid)
    assert seen and set(seen) == {0}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_one_meeting_in_two_calendars_of_one_account_shows_once(world) -> None:
    """Outlook gives one meeting in two calendars two ids. One copy shows."""
    from acb_common.db import tenant_session
    from gateway.calendar_sync.writer import apply_changes
    from gateway.connections import store
    from gateway.routes.tasks.entries import read_my_entries

    cid = await _connect(world, ANA)
    start = datetime(2026, 11, 18, 10, tzinfo=UTC)

    def ev(eid: str, uid: str) -> RemoteEvent:
        return RemoteEvent(external_id=eid, title="Review", etag="e", starts_at=start,
                           ends_at=start + timedelta(hours=1), ical_uid=uid)

    async with tenant_engine_scope(_dsn(world.p)), tenant_session(world.org) as db:
        conn = await store.lock_by_id(db, world.org, cid)
        await apply_changes(db, world.org, conn, "google", SyncResult(
            [ev("A1", "meet@x"), ev("A2", "solo@x")], "c", False), calendar_id="cal-a", primary=True)
        await apply_changes(db, world.org, conn, "google", SyncResult(
            [ev("B1", "meet@x")], "c", False), calendar_id="cal-b", primary=False)
    async with _scope(world), tenant_session(world.org) as db:
        rows = await read_my_entries(db, ANA, start - timedelta(days=1), start + timedelta(days=1),
                                     invites=True)
    ext = [r for r in rows if r.get("kind") == "external"]
    assert len(ext) == 2, ext  # "meet@x" once, "solo@x" once


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_copy_of_my_own_calendar_wins_over_a_shared_one(world) -> None:
    """A delegate sees one meeting in the manager's calendar (no seat) and in
    their own (needs an answer). The own copy shows, with its answer prompt."""
    from acb_common.db import tenant_session
    from gateway.calendar_sync.writer import apply_changes
    from gateway.connections import store
    from gateway.routes.tasks.entries import read_my_entries

    cid = await _connect(world, ANA)
    start = datetime(2026, 11, 18, 10, tzinfo=UTC)

    def ev(eid: str, **kw: Any) -> RemoteEvent:
        return RemoteEvent(external_id=eid, title=eid, etag="e", starts_at=start,
                           ends_at=start + timedelta(hours=1), ical_uid="meet@x", **kw)

    async with tenant_engine_scope(_dsn(world.p)), tenant_session(world.org) as db:
        conn = await store.lock_by_id(db, world.org, cid)
        # The shared calendar sorts first and is read first: its copy has no seat.
        await apply_changes(db, world.org, conn, "google", SyncResult(
            [ev("A-shared")], "c", False), calendar_id="aaa-boss", primary=False)
        await apply_changes(db, world.org, conn, "google", SyncResult(
            [ev("Z-mine", my_rsvp="needs_action")], "c", False), calendar_id="zzz-me", primary=True)
    async with _scope(world), tenant_session(world.org) as db:
        rows = await read_my_entries(db, ANA, start - timedelta(days=1), start + timedelta(days=1),
                                     invites=True)
    assert [r["title"] for r in rows if r.get("kind") == "external"] == ["Z-mine"]


@pytest.mark.asyncio
async def test_outlook_lists_the_editable_calendars_and_marks_birthdays() -> None:
    from gateway.calendar_sync import outlook
    from gateway.crm_sources.base import SourceCredential

    http = FakeHttp().on("GET", "/me/calendars", answer({"value": [
        {"id": "AAA", "name": "Calendar", "isDefaultCalendar": True, "canEdit": True,
         "isRemovable": False},
        {"id": "BBB", "name": "Team", "canEdit": True, "isRemovable": True},
        {"id": "BDY", "name": "Birthdays", "canEdit": True, "isRemovable": False},
        {"id": "RO", "name": "Boss", "canEdit": False, "isRemovable": True},
        {"id": "CCC", "name": "Metorite", "canEdit": True, "isRemovable": True},
    ]}))
    prov = outlook.OutlookProvider(
        http, client_id="cid", client_secret="sec",  # type: ignore[arg-type]
        redirect_uri="https://app.test/cb", clock=lambda: datetime(2026, 11, 12, tzinfo=UTC))
    cred = SourceCredential(access_token="EwB-fake", refresh_token="M.R3-fake",
                            expires_at=datetime.now(UTC) + timedelta(hours=2),
                            scopes=outlook.SCOPES)
    listed = await prov.list_calendars(cred)
    out = connections.readable_calendars(listed, None)
    assert [c["id"] for c in out] == ["AAA", "BBB"]
