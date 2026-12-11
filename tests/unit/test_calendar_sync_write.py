"""MEET-1 (task 5915): a meeting from Metorite goes out once (R8, R7).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.5. Recorded
provider answers only (``tests/fixtures/calendar_sync/google_meeting_*.json``
and ``graph_*.json``). No test calls Google or Microsoft, and no invite leaves.

Mutations (R7). Each one turns a test below red:

* ``google._meeting_body``: drop ``body["id"]``. A retry makes a second event.
  ``test_r8_a_lost_answer_never_sends_a_second_invite``.
* ``meetings.send``: drop the ``find_meeting`` read on a retry.
  ``test_r8_a_lost_answer_never_sends_a_second_invite``.
* ``entries._meeting_account``: drop the member compare.
  ``test_r8_an_account_of_another_member_or_org_is_a_422``.
* ``entries.create_entry``: drop the ``send_invites_allowed`` check.
  ``test_r8_the_flag_off_takes_no_guest_and_sends_nothing``.
* ``google.GoogleCalendar.consent_url``: always add ``SCOPE_SEND``.
  ``test_r8_the_connect_asks_the_send_scope_only_for_a_named_org``.
* ``google.MEETING_CALENDAR`` or the Graph path: any calendar but the
  member's own. ``test_a_google_meeting_goes_to_primary_with_meet_and_all_updates``
  and ``test_an_outlook_meeting_goes_to_the_default_calendar_with_teams``.
* ``meetings._DROP_COPY_SQL``: removed. ``test_r8_a_sync_makes_no_second_copy``.
* ``writer._KEEP``: no ``COALESCE`` of ``conference_url``.
  ``test_r8_a_meet_link_that_comes_late_fills_in_at_the_next_sync``.
* ``connections._CLEAR_OWN_SQL``: no ``push_connection_id`` arm.
  ``test_r8_a_disconnect_clears_a_waiting_meeting``.
* ``meetings.send``: a tenant session around the provider call.
  ``test_r8_one_create_gives_one_event_and_one_row``.
"""

# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI, Request
from gateway.calendar_sync import flags, google, meetings, outlook
from gateway.calendar_sync.provider import Guest, OutMeeting, ProviderError
from gateway.crm_sources.base import SourceCredential
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_calendar_sync_read import (  # noqa: F401
    _DB_GATE,
    ANA,
    BOB,
    CLIENT,
    ZED,
    FakeHttp,
    _dsn,
    _scope,
    _sync,
    answer,
    promoted,
    world,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "calendar_sync"
REPO = Path(__file__).resolve().parents[2]
START = datetime(2026, 11, 20, 9, 30, tzinfo=UTC)
GUESTS = [{"email": "Guest.One@example.com"},
          {"email": "guest.two@example.com", "name": "Guest Two"}]


def recorded(name: str, event_id: str = "x") -> Any:
    raw = (FIX / name).read_text(encoding="utf-8").replace("__ID__", event_id)
    return json.loads(raw)


def gcred(*, send: bool = True) -> SourceCredential:
    scopes = (*google.SCOPES, google.SCOPE_SEND) if send else google.SCOPES
    return SourceCredential(access_token="ya29.fake", refresh_token="1//fake",
                            expires_at=datetime.now(UTC) + timedelta(hours=2), scopes=scopes)


def ocred() -> SourceCredential:
    return SourceCredential(access_token="EwB-fake", refresh_token="r",
                            expires_at=datetime.now(UTC) + timedelta(hours=2),
                            scopes=outlook.SCOPES)


def meeting(call: str | None = "meet", **kw: Any) -> OutMeeting:
    return OutMeeting(title="Plan review", client_id="cid0123", call=call,
                      guests=(Guest("guest.one@example.com"), Guest("guest.two@example.com", "Two")),
                      starts_at=START, ends_at=START + timedelta(minutes=30), **kw)


def posts(http: FakeHttp) -> list[tuple[str, Any]]:
    return [(url, body) for method, url, _, body in http.calls if method == "POST"]


# ── The providers: no database ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_google_meeting_goes_to_primary_with_meet_and_all_updates() -> None:
    http = FakeHttp().on("POST", "/calendars/primary/events",
                         answer(recorded("google_meeting_created.json", "cid0123")))
    out = await google.GoogleCalendar(CLIENT, http).create_meeting(gcred(), meeting())
    (url, body), = posts(http)
    assert url.startswith(f"{google.API}/calendars/primary/events?")
    assert "conferenceDataVersion=1" in url and "sendUpdates=all" in url
    assert body["id"] == "cid0123"
    assert body["conferenceData"]["createRequest"]["conferenceSolutionKey"] == {"type": "hangoutsMeet"}
    assert [a["email"] for a in body["attendees"]] == ["guest.one@example.com", "guest.two@example.com"]
    assert out.conference_url == "https://meet.google.com/abc-defg-hij"
    assert (out.external_id, out.call_pending) == ("cid0123", False)


@pytest.mark.asyncio
async def test_a_google_grant_without_the_send_scope_sends_nothing() -> None:
    http = FakeHttp()
    with pytest.raises(ProviderError) as info:
        await google.GoogleCalendar(CLIENT, http).create_meeting(gcred(send=False), meeting())
    assert info.value.code == "needs_permission" and http.calls == []


@pytest.mark.asyncio
async def test_a_google_409_adopts_the_event_and_a_cancelled_one_is_never_adopted() -> None:
    http = FakeHttp().on("POST", "/calendars/primary/events", answer({"error": {"code": 409}}, 409))
    http.on("GET", "/calendars/primary/events/cid0123",
            answer(recorded("google_meeting_created.json", "cid0123")))
    out = await google.GoogleCalendar(CLIENT, http).create_meeting(gcred(), meeting())
    assert out.external_id == "cid0123" and len(posts(http)) == 1
    gone = recorded("google_meeting_created.json", "cid0123") | {"status": "cancelled"}
    http.on("GET", "/calendars/primary/events/cid0123", answer(gone))
    with pytest.raises(ProviderError) as info:
        await google.GoogleCalendar(CLIENT, http).create_meeting(gcred(), meeting())
    assert info.value.code == "deleted_at_provider"


@pytest.mark.asyncio
async def test_a_pending_meet_link_is_marked_for_a_read_again() -> None:
    http = FakeHttp().on("POST", "/calendars/primary/events",
                         answer(recorded("google_meeting_pending.json", "cid0123")))
    out = await google.GoogleCalendar(CLIENT, http).create_meeting(gcred(), meeting())
    assert (out.conference_url, out.call_pending) == (None, True)


@pytest.mark.asyncio
async def test_an_outlook_meeting_goes_to_the_default_calendar_with_teams() -> None:
    http = FakeHttp()
    http.on("GET", "/me/calendar", answer(recorded("graph_calendar_teams.json")))
    http.on("POST", "/me/events", answer(recorded("graph_meeting_created.json", "cid0123"), 201))
    prov = outlook.OutlookProvider(http, client_id="c", client_secret="s",
                                   redirect_uri="https://app.test/cb")
    out = await prov.create_meeting(ocred(), meeting("teams"))
    (url, body), = posts(http)
    assert url == "https://graph.microsoft.com/v1.0/me/events"
    assert body["transactionId"] == "cid0123"
    assert (body["isOnlineMeeting"], body["onlineMeetingProvider"]) == (True, "teamsForBusiness")
    assert body["attendees"][1]["emailAddress"] == {"address": "guest.two@example.com", "name": "Two"}
    assert out.conference_url.startswith("https://teams.microsoft.com/")


@pytest.mark.asyncio
async def test_an_outlook_account_with_no_teams_sends_no_invite() -> None:
    http = FakeHttp().on("GET", "/me/calendar", answer(recorded("graph_calendar_no_teams.json")))
    prov = outlook.OutlookProvider(http, client_id="c", client_secret="s",
                                   redirect_uri="https://app.test/cb")
    with pytest.raises(ProviderError) as info:
        await prov.create_meeting(ocred(), meeting("teams"))
    assert info.value.code == "no_teams" and posts(http) == []


def test_the_client_id_is_stable_and_legal_for_both_providers() -> None:
    one = meetings.client_id("e1", "c1")
    assert one == meetings.client_id("e1", "c1") != meetings.client_id("e2", "c1")
    assert one != meetings.client_id("e1", "c2")
    assert len(one) == 32 and set(one) <= set("0123456789abcdefghijklmnopqrstuv")


def test_the_consent_asks_the_send_scope_only_when_told() -> None:
    prov = google.GoogleCalendar(CLIENT, FakeHttp())
    assert "calendar.events.owned" not in prov.consent_url(state="s")
    assert "calendar.events.owned" in prov.consent_url(state="s", send=True)


def test_the_flag_is_off_by_default_and_needs_the_read_flag(monkeypatch) -> None:
    from acb_common import get_settings

    settings = get_settings()
    assert type(settings).model_fields["calendar_send_invites_orgs"].default == ""
    monkeypatch.setattr(settings, "calendar_sync_read", "*", raising=False)
    monkeypatch.setattr(settings, "calendar_sync_members", "", raising=False)
    monkeypatch.setattr(settings, "calendar_send_invites_orgs", "", raising=False)
    assert not flags.send_invites_allowed("org1", "a@x.test")
    monkeypatch.setattr(settings, "calendar_send_invites_orgs", "org1", raising=False)
    assert flags.send_invites_allowed("org1", "a@x.test")
    assert not flags.send_invites_allowed("org2", "a@x.test")
    monkeypatch.setattr(settings, "calendar_sync_read", "", raising=False)
    assert not flags.send_invites_allowed("org1", "a@x.test")


def test_the_migration_adds_the_account_and_the_call_with_the_org_key() -> None:
    found = [p for p in (REPO / "infra" / "postgres").glob("*.sql")
             if "calendar_entries_push_connection_fk" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    sql = found[0].read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS push_connection_id UUID NULL" in sql
    assert "ADD COLUMN IF NOT EXISTS call_kind TEXT NULL" in sql
    assert "FOREIGN KEY (organization_id, push_connection_id)" in sql


# ── R8: the route, the real store and a scratch database ───────────────────


@pytest.fixture
def on(world, monkeypatch):
    """The send flag on for org B, the events on, and Ana's Google account
    with the send scope."""
    from acb_common import get_settings

    for name, value in {"calendar_events": True,
                        "calendar_send_invites_orgs": world.org}.items():
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    monkeypatch.setattr(meetings, "CALL_REREAD_SECONDS", 0)
    world.http.calls.clear()
    return world


async def _account(w: Any, member: str, *, org: str | None = None, send: bool = True) -> str:
    from acb_common.db import tenant_session
    from gateway.calendar_sync.provider import OWNING_APP
    from gateway.connections import store

    org = org or w.org
    scopes = (*google.SCOPES, google.SCOPE_SEND) if send else google.SCOPES
    cred = SourceCredential(access_token="ya29.fake", refresh_token="1//fake",
                            expires_at=datetime.now(UTC) + timedelta(hours=2), scopes=scopes,
                            provider_meta={"account_email": member, "account_id": member})
    async with tenant_engine_scope(_dsn(w.p)), tenant_session(org) as db:
        conn = await store.save_credential(
            db, org, "google_calendar", OWNING_APP, cred, connected_by=member,
            scope_kind=store.SCOPE_MEMBER, member_email=member, scopes=scopes)
    return conn.id


async def _request(w: Any, method: str, path: str, body: Any = None, *, member: str = ANA,
                   org: str | None = None, **ctx: Any) -> Any:
    from gateway.routes.tasks import router as tasks_router

    async def who(request: Request) -> Any:
        return UserContext(email=member, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:tasks"]),
                           organization_id=org or w.org, **ctx)

    app = FastAPI()
    app.include_router(tasks_router)
    app.dependency_overrides[get_current_user] = who
    async with _scope(w, org), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test") as client:
        return await client.request(method, path, json=body)


def body(cid: str, **over: Any) -> dict[str, Any]:
    return {"title": "Plan review", "starts_at": START.isoformat(),
            "ends_at": (START + timedelta(minutes=30)).isoformat(), "tz": "Asia/Kolkata",
            "guests": GUESTS, "connection_id": cid, "call": "meet"} | over


def rows(w: Any, member: str = ANA) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT id::text AS id, kind, source, connection_id::text AS cid, external_id, "
            "push_connection_id::text AS push, call_kind, provider_sync_state AS state, "
            "provider_sync_error AS error, conference_url FROM calendar_entries "
            "WHERE owner_email = :m ORDER BY created_at"), {"m": member}).fetchall()


def guests(w: Any, entry: str) -> list[tuple[str, str]]:
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT role, COALESCE(member_email, email) FROM calendar_entry_attendees "
            "WHERE entry_id = CAST(:e AS uuid) ORDER BY role DESC, email"), {"e": entry})]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_one_create_gives_one_event_and_one_row(on, monkeypatch) -> None:
    cid = await _account(on, ANA)
    open_sessions = {"n": 0}
    real = meetings.tenant_session

    @asynccontextmanager
    async def counted(org: str):
        open_sessions["n"] += 1
        try:
            async with real(org) as db:
                yield db
        finally:
            open_sessions["n"] -= 1

    monkeypatch.setattr(meetings, "tenant_session", counted)
    seen: list[int] = []
    created = recorded("google_meeting_created.json", "__LATER__")

    async def create(method: str, url: str, *, body: Any = None, headers: Any = None) -> Any:
        seen.append(open_sessions["n"])
        return answer(created | {"id": body["id"]})

    monkeypatch.setattr(on.http, "send_json", create)
    done = await _request(on, "POST", "/tasks/calendar/entries", body(cid))
    assert done.status_code == 201, done.text
    out = done.json()
    assert (out["invite_state"], out["call"], out["invite_error"]) == ("sent", "meet", None)
    assert out["conference_url"] == "https://meet.google.com/abc-defg-hij"
    assert seen == [0]  # one provider create, and no session open during it
    (row,) = rows(on)
    assert (row.kind, row.source, row.cid, row.push, row.state) == (
        "event", "metorite", cid, cid, "sent")
    assert row.external_id == meetings.client_id(row.id, cid)
    assert guests(on, row.id) == [("organizer", ANA), ("attendee", "guest.one@example.com"),
                                  ("attendee", "guest.two@example.com")]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_lost_answer_never_sends_a_second_invite(on) -> None:
    cid = await _account(on, ANA)
    on.http.on("POST", "/calendars/primary/events", answer({"error": {"code": 500}}, 503))
    first = await _request(on, "POST", "/tasks/calendar/entries", body(cid))
    assert first.status_code == 201
    assert (first.json()["invite_state"], first.json()["invite_error"]) == ("failed", "server_error")
    (row,) = rows(on)
    # The create did land at Google: Try again finds it by its client id.
    event_id = meetings.client_id(row.id, cid)
    on.http.on("GET", f"/calendars/primary/events/{event_id}",
               answer(recorded("google_meeting_created.json", event_id)))
    again = await _request(on, "POST", f"/tasks/calendar/entries/{row.id}/send")
    assert again.status_code == 200 and again.json()["invite_state"] == "sent"
    assert len(posts(on.http)) == 1  # the first create only
    # A sent meeting is never sent again.
    assert (await _request(on, "POST", f"/tasks/calendar/entries/{row.id}/send")).status_code == 409
    assert len(posts(on.http)) == 1


def echo_create(w: Any, name: str) -> None:
    """Google answers each create with the recorded event, under the id that
    the create gave (the client id)."""
    real = w.http.send_json

    async def create(method: str, url: str, *, body: Any = None, headers: Any = None) -> Any:
        if method != "POST" or not url.split("?")[0].endswith("/calendars/primary/events"):
            return await real(method, url, body=body, headers=headers)
        w.http.calls.append((method, url, None, body))
        return answer(recorded(name, body["id"]))

    w.http.send_json = create  # type: ignore[method-assign]
    real_get = w.http.get

    async def read(url: str, *, params: Any = None, headers: Any = None) -> Any:
        path = url.split("?")[0]
        if "/calendars/primary/events/" in path:
            w.http.calls.append(("GET", url, dict(params or {}), None))
            return answer(recorded(name, path.rsplit("/", 1)[1]))
        return await real_get(url, params=params, headers=headers)

    w.http.get = read  # type: ignore[method-assign]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_sync_makes_no_second_copy(on) -> None:
    cid = await _account(on, ANA)
    echo_create(on, "google_meeting_created.json")
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(cid))).json()["id"]
    event_id = meetings.client_id(entry, cid)
    on.http.on("GET", "/calendars/primary/events", answer({
        "kind": "calendar#events", "nextSyncToken": "S1",
        "items": [recorded("google_meeting_created.json", event_id) | {"etag": '"3501"'}]}))
    assert (await _sync(on, cid)).status == "ok"
    assert (await _sync(on, cid)).status == "ok"
    assert [(r.kind, r.state, r.external_id) for r in rows(on)] == [
        ("event", "sent", event_id)]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meet_link_that_comes_late_fills_in_at_the_next_sync(on) -> None:
    cid = await _account(on, ANA)
    echo_create(on, "google_meeting_pending.json")
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(cid))).json()
    event_id = meetings.client_id(entry["id"], cid)
    assert (entry["invite_state"], entry["conference_url"]) == ("sent", None)
    # The send read the event again, as often as the rule allows, and no more.
    assert [m for m, *_ in on.http.calls].count("GET") == meetings.CALL_REREADS
    on.http.on("GET", "/calendars/primary/events", answer({
        "kind": "calendar#events", "nextSyncToken": "S2",
        "items": [recorded("google_meeting_created.json", event_id)]}))
    assert (await _sync(on, cid)).status == "ok"
    (row,) = rows(on)
    assert (row.kind, row.conference_url) == ("event", "https://meet.google.com/abc-defg-hij")


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_account_of_another_member_or_org_is_a_422(on) -> None:
    bobs = await _account(on, BOB)
    zeds = await _account(on, ZED, org=on.other)
    for cid in (bobs, zeds, "00000000-0000-0000-0000-000000000000"):
        done = await _request(on, "POST", "/tasks/calendar/entries", body(cid))
        assert (done.status_code, done.json()["detail"]) == (422, "connection_id names no "
                                                             "calendar account of yours.")
    assert rows(on) == [] and on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_flag_off_takes_no_guest_and_sends_nothing(on, monkeypatch) -> None:
    from acb_common import get_settings

    cid = await _account(on, ANA)
    for value in ("", on.other):
        monkeypatch.setattr(get_settings(), "calendar_send_invites_orgs", value, raising=False)
        for extra in ({}, {"call": None, "connection_id": None},
                      {"guests": None, "call": None}):
            sent = body(cid, **extra)
            sent = {k: v for k, v in sent.items() if v is not None}
            assert (await _request(on, "POST", "/tasks/calendar/entries", sent)).status_code == 422
        assert (await _request(on, "GET",
                               f"/tasks/calendar/connections/{cid}/send-options")).status_code == 404
    # A plain event still saves, as before.
    plain = {"title": "Focus", "starts_at": START.isoformat(),
             "ends_at": (START + timedelta(hours=1)).isoformat()}
    assert (await _request(on, "POST", "/tasks/calendar/entries", plain)).status_code == 201
    assert [r.push for r in rows(on)] == [None] and on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_agent_or_a_dispatched_run_sends_nothing(on) -> None:
    cid = await _account(on, ANA)
    done = await _request(on, "POST", "/tasks/calendar/entries", body(cid), run_agent="worker")
    assert done.status_code == 403
    assert rows(on) == [] and on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_grant_without_the_send_scope_fails_with_no_request(on) -> None:
    cid = await _account(on, ANA, send=False)
    opts = await _request(on, "GET", f"/tasks/calendar/connections/{cid}/send-options")
    assert opts.json() | {} == {"provider": "google", "status": "connected", "calls": [],
                                "needs_permission": True, "no_teams": False}
    done = await _request(on, "POST", "/tasks/calendar/entries", body(cid))
    assert (done.json()["invite_state"], done.json()["invite_error"]) == (
        "failed", "needs_permission")
    assert on.http.calls == []
    assert [r.state for r in rows(on)] == ["failed"]  # the event is kept


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_call_that_the_account_cannot_make_is_a_422(on) -> None:
    cid = await _account(on, ANA)
    assert (await _request(on, "POST", "/tasks/calendar/entries",
                           body(cid, call="teams"))).status_code == 422
    assert (await _request(on, "POST", "/tasks/calendar/entries",
                           body(cid, call="link"))).status_code == 422
    assert rows(on) == [] and on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_daily_limit_stops_the_51st_meeting(on) -> None:
    cid = await _account(on, ANA)
    with on.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, title, starts_at, "
            "ends_at, source, push_to_provider, provider_sync_state, push_connection_id) "
            "SELECT CAST(:o AS uuid), :m, 'event', 'Old', now(), now(), 'metorite', 'google', "
            "'failed', CAST(:c AS uuid) FROM generate_series(1, :n)"),
            {"o": on.org, "m": ANA, "c": cid, "n": meetings.DAILY_LIMIT})
    done = await _request(on, "POST", "/tasks/calendar/entries", body(cid))
    assert done.status_code == 429 and on.http.calls == []
    assert len(rows(on)) == meetings.DAILY_LIMIT


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_sent_meeting_is_not_changed_or_deleted_before_meet_3(on) -> None:
    cid = await _account(on, ANA)
    on.http.on("POST", "/calendars/primary/events", answer({"error": {}}, 503))
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(cid))).json()["id"]
    assert (await _request(on, "PATCH", f"/tasks/calendar/entries/{entry}",
                           {"title": "New"})).status_code == 409
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry}")).status_code == 409
    assert len(rows(on)) == 1


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_disconnect_clears_a_waiting_meeting(on) -> None:
    cid = await _account(on, ANA)
    on.http.on("POST", "/calendars/primary/events", answer({"error": {}}, 503))
    await _request(on, "POST", "/tasks/calendar/entries", body(cid))
    gone = await _request(on, "DELETE", f"/tasks/calendar/connections/{cid}")
    assert gone.status_code in (200, 204), gone.text
    (row,) = rows(on)
    assert (row.push, row.call_kind, row.state) == (None, None, None)
    with on.p.admin_engine.begin() as c:  # the delete of the account no longer fails
        c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:c AS uuid)"), {"c": cid})


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_connect_asks_the_send_scope_only_for_a_named_org(on, monkeypatch) -> None:
    from acb_common import get_settings

    url = (await _request(on, "POST", "/tasks/calendar/connections/google/connect")).json()["url"]
    assert "calendar.events.owned" in url
    monkeypatch.setattr(get_settings(), "calendar_send_invites_orgs", on.other, raising=False)
    url = (await _request(on, "POST", "/tasks/calendar/connections/google/connect")).json()["url"]
    assert "calendar.events.owned" not in url


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meeting_cancelled_at_google_is_cancelled_here_and_may_go(on) -> None:
    """Review P1. The 409 says "cancel it in Google". After that cancel, the
    next sync marks the row cancelled, and the member may delete it.
    Mutation: drop ``writer._CANCEL_SENT_SQL`` or the status arm of ``_KEEP``."""
    cid = await _account(on, ANA)
    echo_create(on, "google_meeting_created.json")
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(cid))).json()["id"]
    event_id = meetings.client_id(entry, cid)
    on.http.on("GET", "/calendars/primary/events", answer({
        "kind": "calendar#events", "nextSyncToken": "S3",
        "items": [{"kind": "calendar#event", "id": event_id, "status": "cancelled",
                   "etag": '"3600"'}]}))
    assert (await _sync(on, cid)).status == "ok"
    with on.p.admin_engine.connect() as c:
        status = c.execute(text("SELECT status FROM calendar_entries WHERE id = CAST(:e AS uuid)"),
                           {"e": entry}).scalar_one()
    assert status == "cancelled"
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry}")).status_code == 204
    assert rows(on) == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_send_that_never_left_may_be_deleted(on) -> None:
    """Review P2. A send that failed before any request leaves nothing at the
    provider, so the 409 does not hold it."""
    cid = await _account(on, ANA, send=False)
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(cid))).json()
    assert entry["invite_error"] == "needs_permission"
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry['id']}")).status_code == 204
    assert rows(on) == [] and on.http.calls == []
