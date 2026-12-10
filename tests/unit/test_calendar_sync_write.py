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
from gateway.kb_sources.http import HttpAnswer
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


# ── MEET-3 (task 5917): change or cancel a sent meeting ────────────────────
#
# Mutations (R7). Each one turns a test below red:
#
# * ``meetings._UPDATED_SQL``: drop the ``updated_at`` compare.
#   ``test_r8_two_fast_changes_end_on_the_last_one_in_order``.
# * ``meetings._update``: drop the read of a Try again.
#   ``test_r8_a_lost_answer_then_try_again_sends_no_second_update``.
# * ``meetings.decide``: drop the hash arm.
#   ``test_r8_a_412_with_only_an_answer_changed_sends_once_more``.
# * ``meetings.decide``: make the hash arm always true.
#   ``test_r8_a_change_at_the_provider_wins_and_says_so``.
# * ``meetings._DROP_SQL``: removed. ``test_r8_a_cancel_removes_the_row_and_sends_one_cancel``.
# * ``entries._sends_change``: drop the flag check.
#   ``test_r8_the_flag_off_changes_nothing_and_sends_nothing``.
# * ``writer._UPSERT_SQL``: drop ``NOT _SENDING``.
#   ``test_r8_a_sync_during_a_pending_send_leaves_the_row_alone``.
# * ``writer._PRUNE_SENT_SQL``: not run.
#   ``test_r8_a_full_read_that_lost_the_meeting_cancels_it_and_keeps_it``.
# * ``outlook._graph``: drop the ``ErrorIrresolvableConflict`` arm.
#   ``test_graph_409_irresolvable_conflict_is_a_412``.


class FakeGoogle:
    """The calendar ``primary`` of one Google account, in memory. Each event
    starts as ``google_meeting_created.json``. A PATCH or a DELETE with a
    stale ``If-Match`` answers 412, as Google does. No request leaves."""

    def __init__(self, w: Any) -> None:
        self.events: dict[str, dict[str, Any]] = {}
        self.tag = 3500
        self.lose_next = False
        self.during_patch: Any = None
        self.during_post: Any = None
        self.cancel_status = 204
        self.w = w
        self._real_send = w.http.send_json
        self._real_get = w.http.get
        w.http.send_json = self.send_json  # type: ignore[method-assign]
        w.http.get = self.get  # type: ignore[method-assign]

    def _etag(self) -> str:
        self.tag += 1
        return f'"{self.tag}"'

    def requests(self, method: str) -> list[tuple[str, Any, Any]]:
        return [(u, b, h) for m, u, h, b in self.w.http.calls if m == method]

    def _apply(self, event: dict[str, Any], body: dict[str, Any]) -> None:
        for key in ("summary", "description", "location", "start", "end",
                    "extendedProperties", "transparency"):
            if key in body:
                event[key] = body[key]
        if "attendees" in body:
            old = {a["email"]: a for a in event.get("attendees") or ()}
            event["attendees"] = [
                {**a, "responseStatus": old.get(a["email"], {}).get("responseStatus",
                                                                    "needsAction")}
                for a in body["attendees"]]
        event["etag"] = self._etag()

    async def send_json(self, method: str, url: str, *, body: Any = None,
                        headers: Any = None) -> Any:
        path = url.split("?")[0]
        if "/calendars/primary/events" not in path:
            return await self._real_send(method, url, body=body, headers=headers)
        self.w.http.calls.append((method, url, dict(headers or {}), body))
        if method == "POST":
            event = recorded("google_meeting_created.json", body["id"])
            self._apply(event, body)
            self.events[body["id"]] = event
            if self.during_post is not None:
                hook, self.during_post = self.during_post, None
                hook()
                return answer({"error": {"code": 503}}, 503)  # it landed, the answer did not
            return answer(event)
        event_id = path.rsplit("/", 1)[1]
        event = self.events.get(event_id)
        if event is None:
            return answer({"error": {"code": 404}}, 404)
        match = (headers or {}).get("If-Match")
        if match and match != event["etag"]:
            return answer(recorded("google_precondition_412.json"), 412)
        if method == "DELETE":
            if self.cancel_status >= 400:
                return answer({"error": {"code": self.cancel_status}}, self.cancel_status)
            del self.events[event_id]
            return HttpAnswer(status_code=204, body=b"")
        if self.during_patch is not None:
            hook, self.during_patch = self.during_patch, None
            hook()
        self._apply(event, body)
        if self.lose_next:
            self.lose_next = False
            return answer({"error": {"code": 503}}, 503)  # it landed, the answer did not
        return answer(event)

    async def get(self, url: str, *, params: Any = None, headers: Any = None) -> Any:
        path = url.split("?")[0]
        if "/calendars/primary/events/" not in path:
            return await self._real_get(url, params=params, headers=headers)
        self.w.http.calls.append(("GET", url, dict(params or {}), None))
        event = self.events.get(path.rsplit("/", 1)[1])
        return answer(event) if event else answer({"error": {"code": 404}}, 404)

    def answer_as(self, event_id: str, email: str) -> None:
        """A guest says yes. The etag moves, and the fields do not."""
        event = self.events[event_id]
        for who in event["attendees"]:
            if who["email"] == email:
                who["responseStatus"] = "accepted"
        event["etag"] = self._etag()

    def edit(self, event_id: str, **fields: Any) -> None:
        """The member changes the event in Google Calendar."""
        self.events[event_id].update(fields)
        self.events[event_id]["etag"] = self._etag()


async def _sent(w: Any) -> tuple[str, str, str, FakeGoogle]:
    """Ana's account, one sent Meet meeting, and the fake calendar."""
    cid = await _account(w, ANA)
    fake = FakeGoogle(w)
    done = await _request(w, "POST", "/tasks/calendar/entries", body(cid))
    assert done.status_code == 201 and done.json()["invite_state"] == "sent", done.text
    entry = done.json()["id"]
    w.http.calls.clear()
    return cid, entry, meetings.client_id(entry, cid), fake


def row_of(w: Any, entry: str) -> Any:
    with w.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT title, status, starts_at, etag, updated_at, provider_sync_state AS state, "
            "provider_sync_error AS error FROM calendar_entries WHERE id = CAST(:e AS uuid)"),
            {"e": entry}).one_or_none()


def _patch(w: Any, entry: str, change: dict[str, Any], **kw: Any) -> Any:
    return _request(w, "PATCH", f"/tasks/calendar/entries/{entry}", change, **kw)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_one_change_sends_one_update(on, monkeypatch) -> None:
    _cid, entry, event_id, fake = await _sent(on)
    before = row_of(on, entry)
    open_sessions = {"n": 0, "at_patch": []}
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
    fake.during_patch = lambda: open_sessions["at_patch"].append(open_sessions["n"])
    later = START + timedelta(hours=2)
    done = await _patch(on, entry, {
        "title": "Plan review, moved", "starts_at": later.isoformat(),
        "ends_at": (later + timedelta(minutes=30)).isoformat(),
        "guests": [{"email": "guest.one@example.com"}, {"email": "guest.three@example.com"}]})
    assert done.status_code == 200, done.text
    assert (done.json()["invite_state"], done.json()["title"]) == ("sent", "Plan review, moved")
    # The window of a change reads the guests and the account of MY meeting.
    assert done.json()["guests"] == ["guest.one@example.com", "guest.three@example.com"]
    assert done.json()["send_from"] == ANA
    (url, sent, headers), = fake.requests("PATCH")
    assert url.startswith(f"{google.API}/calendars/primary/events/{event_id}?")
    assert "sendUpdates=all" in url and headers["If-Match"] == before.etag
    assert [a["email"] for a in sent["attendees"]] == ["guest.one@example.com",
                                                       "guest.three@example.com"]
    assert sent["extendedProperties"]["private"]["metoriteFields"]
    assert "conferenceData" not in sent  # the Meet link stays
    assert open_sessions["at_patch"] == [0]  # no session open during the call
    assert fake.requests("POST") == [] and fake.requests("DELETE") == []
    after = row_of(on, entry)
    assert (after.state, after.etag) == ("sent", fake.events[event_id]["etag"])
    assert guests(on, entry) == [("organizer", ANA), ("attendee", "guest.one@example.com"),
                                 ("attendee", "guest.three@example.com")]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_two_fast_changes_end_on_the_last_one_in_order(on) -> None:
    _cid, entry, event_id, fake = await _sent(on)

    def second_change() -> None:
        # The route of a second change: the row is pending, so it saves and
        # starts no send (rule 14).
        with on.p.admin_engine.begin() as c:
            c.execute(text("UPDATE calendar_entries SET title = 'Second', updated_at = now() "
                           "WHERE id = CAST(:e AS uuid)"), {"e": entry})

    fake.during_patch = second_change
    done = await _patch(on, entry, {"title": "First"})
    assert done.status_code == 200 and done.json()["invite_state"] == "sent"
    assert [b["summary"] for _, b, _ in fake.requests("PATCH")] == ["First", "Second"]
    assert fake.events[event_id]["summary"] == "Second"
    assert (row_of(on, entry).title, row_of(on, entry).state) == ("Second", "sent")
    # A change while a send holds the row starts no second send.
    with on.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET provider_sync_state = 'pending' "
                       "WHERE id = CAST(:e AS uuid)"), {"e": entry})
    on.http.calls.clear()
    assert (await _patch(on, entry, {"title": "Third"})).json()["invite_state"] == "pending"
    assert on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_lost_answer_then_try_again_sends_no_second_update(on) -> None:
    _cid, entry, event_id, fake = await _sent(on)
    fake.lose_next = True
    done = await _patch(on, entry, {"title": "New title"})
    assert (done.json()["invite_state"], done.json()["invite_error"]) == ("failed", "server_error")
    assert fake.events[event_id]["summary"] == "New title"  # it landed
    again = await _request(on, "POST", f"/tasks/calendar/entries/{entry}/send")
    assert again.status_code == 200 and again.json()["invite_state"] == "sent"
    assert len(fake.requests("PATCH")) == 1  # the first update only
    assert row_of(on, entry).etag == fake.events[event_id]["etag"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_412_with_only_an_answer_changed_sends_once_more(on) -> None:
    _cid, entry, event_id, fake = await _sent(on)
    fake.answer_as(event_id, "guest.one@example.com")
    answered = fake.events[event_id]["etag"]
    done = await _patch(on, entry, {"title": "After the answer"})
    assert done.json()["invite_state"] == "sent", done.text
    (_, _, first), (_, _, second) = fake.requests("PATCH")
    assert first["If-Match"] != answered and second["If-Match"] == answered
    assert fake.events[event_id]["summary"] == "After the answer"
    answers = {a["email"]: a["responseStatus"] for a in fake.events[event_id]["attendees"]}
    assert answers["guest.one@example.com"] == "accepted"  # the answer is kept


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_change_at_the_provider_wins_and_says_so(on) -> None:
    _cid, entry, event_id, fake = await _sent(on)
    moved = START + timedelta(days=1)
    fake.edit(event_id, summary="Moved in Google",
              start={"dateTime": moved.isoformat().replace("+00:00", "Z")},
              end={"dateTime": (moved + timedelta(hours=1)).isoformat().replace("+00:00", "Z")})
    done = await _patch(on, entry, {"title": "Mine"})
    assert (done.json()["invite_state"], done.json()["invite_error"]) == (
        "failed", "changed_at_provider")
    assert len(fake.requests("PATCH")) == 1  # the one that got 412
    assert fake.events[event_id]["summary"] == "Moved in Google"  # never overwritten
    row = row_of(on, entry)
    assert (row.title, row.starts_at) == ("Moved in Google", moved)
    assert row.etag == fake.events[event_id]["etag"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_cancel_removes_the_row_and_sends_one_cancel(on) -> None:
    _cid, entry, event_id, fake = await _sent(on)
    fake.cancel_status = 503
    held = await _request(on, "DELETE", f"/tasks/calendar/entries/{entry}")
    assert held.status_code == 200
    assert (held.json()["status"], held.json()["invite_state"]) == ("cancelled", "failed")
    # A cancelled meeting takes no change. Try again sends the cancel.
    assert (await _patch(on, entry, {"title": "x"})).status_code == 409
    fake.cancel_status = 204
    again = await _request(on, "POST", f"/tasks/calendar/entries/{entry}/send")
    assert again.status_code == 404  # the cancel went, and the row is gone
    deletes = fake.requests("DELETE")
    assert len(deletes) == 2 and event_id not in fake.events
    for url, _, headers in deletes:
        assert url.startswith(f"{google.API}/calendars/primary/events/{event_id}?")
        assert "sendUpdates=all" in url and "If-Match" not in headers
    assert rows(on) == []
    # A cancel that goes at once answers 204.
    _cid2, entry2, event2, fake2 = await _sent(on)
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry2}")).status_code == 204
    assert rows(on) == [] and event2 not in fake2.events


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_only_the_owner_changes_a_meeting(on) -> None:
    cid, entry, _event_id, _fake = await _sent(on)
    assert (await _patch(on, entry, {"title": "Bob's"}, member=BOB)).status_code == 404
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry}",
                           member=BOB)).status_code == 404
    assert (await _patch(on, entry, {"title": "Agent"}, run_agent="worker")).status_code == 403
    for change in ({"status": "tentative"}, {"recurrence": "RRULE:FREQ=DAILY"},
                   {"connection_id": cid}, {"call": "teams"}):
        assert (await _patch(on, entry, change)).status_code == 422, change
    assert on.http.calls == [] and row_of(on, entry).title == "Plan review"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_flag_off_changes_nothing_and_sends_nothing(on, monkeypatch) -> None:
    from acb_common import get_settings

    _cid, entry, _event_id, _fake = await _sent(on)
    before = row_of(on, entry)
    monkeypatch.setattr(get_settings(), "calendar_send_invites_orgs", "", raising=False)
    assert (await _patch(on, entry, {"title": "New"})).status_code == 409
    assert (await _patch(on, entry, {"guests": []})).status_code == 409
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry}")).status_code == 409
    assert on.http.calls == [] and row_of(on, entry) == before
    # A plain event takes no guests.
    plain = {"title": "Focus", "starts_at": START.isoformat(),
             "ends_at": (START + timedelta(hours=1)).isoformat()}
    own = (await _request(on, "POST", "/tasks/calendar/entries", plain)).json()["id"]
    assert (await _patch(on, own, {"guests": GUESTS})).status_code == 422


def _feed(w: Any, items: list[dict[str, Any]], token: str) -> None:
    w.http.on("GET", "/calendars/primary/events", answer({
        "kind": "calendar#events", "nextSyncToken": token, "items": items}))


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_sync_during_a_pending_send_leaves_the_row_alone(on) -> None:
    cid, entry, event_id, fake = await _sent(on)
    fake.edit(event_id, summary="Changed in Google", location="Room 4")
    changed = fake.events[event_id] | {"attendees": [
        {"email": "guest.one@example.com", "responseStatus": "accepted"},
        {"email": "new.guest@example.com", "responseStatus": "needsAction"}]}
    with on.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET provider_sync_state = 'pending' "
                       "WHERE id = CAST(:e AS uuid)"), {"e": entry})
    before = row_of(on, entry)
    _feed(on, [changed], "S10")
    assert (await _sync(on, cid)).status == "ok"
    assert row_of(on, entry) == before  # the fields, the etag and updated_at
    # Rule 20: a sent row with another etag takes the provider fields and guests.
    with on.p.admin_engine.begin() as c:
        # Rule 20 takes a read that began after the last write of the row.
        c.execute(text("UPDATE calendar_entries SET provider_sync_state = 'sent', "
                       "updated_at = now() - interval '1 hour' "
                       "WHERE id = CAST(:e AS uuid)"), {"e": entry})
    _feed(on, [changed], "S11")
    assert (await _sync(on, cid)).status == "ok"
    row = row_of(on, entry)
    assert (row.title, row.etag, row.state) == ("Changed in Google", changed["etag"], "sent")
    assert guests(on, entry) == [("organizer", ANA), ("attendee", "guest.one@example.com"),
                                 ("attendee", "new.guest@example.com")]
    assert [r.kind for r in rows(on)] == ["event"]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_full_read_that_lost_the_meeting_cancels_it_and_keeps_it(on) -> None:
    cid = await _account(on, ANA)
    FakeGoogle(on)
    soon = datetime.now(UTC).replace(microsecond=0) + timedelta(days=2)
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(
        cid, starts_at=soon.isoformat(),
        ends_at=(soon + timedelta(minutes=30)).isoformat()))).json()["id"]
    _feed(on, [], "S20")
    # A create that landed after the read began is not in the list: kept.
    assert (await _sync(on, cid, force_full=True)).status == "ok"
    assert row_of(on, entry).status == "confirmed"
    with on.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET updated_at = now() - interval '1 hour' "
                       "WHERE id = CAST(:e AS uuid)"), {"e": entry})
    assert (await _sync(on, cid, force_full=True)).status == "ok"
    assert row_of(on, entry).status == "cancelled"  # cancelled, never deleted


# ── MEET-3, the providers: no database ─────────────────────────────────────


def _graph(http: FakeHttp) -> outlook.OutlookProvider:
    return outlook.OutlookProvider(http, client_id="c", client_secret="s",
                                   redirect_uri="https://app.test/cb")


@pytest.mark.asyncio
async def test_graph_409_irresolvable_conflict_is_a_412() -> None:
    for reply in (answer(recorded("graph_conflict_409.json"), 409),
                  answer({"error": {"code": "PreconditionFailed"}}, 412)):
        http = FakeHttp().on("PATCH", "/me/events/AAMk", reply)
        with pytest.raises(ProviderError) as info:
            await _graph(http).update_meeting(ocred(), "AAMk", meeting("teams"), 'W/"old"')
        assert info.value.code == "conflict"
        ((_method, url, _headers, sent),) = [c for c in http.calls]
        assert url == "https://graph.microsoft.com/v1.0/me/events/AAMk"
        assert "transactionId" not in sent and "isOnlineMeeting" not in sent
    http = FakeHttp().on("PATCH", "/me/events/AAMk", answer({"error": {"code": "x"}}, 404))
    with pytest.raises(ProviderError) as info:
        await _graph(http).update_meeting(ocred(), "AAMk", meeting("teams"), 'W/"old"')
    assert info.value.code == "gone"


@pytest.mark.asyncio
async def test_graph_sends_if_match_and_cancels_with_no_if_match(monkeypatch) -> None:
    http = FakeHttp()
    seen: list[Any] = []
    real = http.send_json

    async def spy(method: str, url: str, *, body: Any = None, headers: Any = None) -> Any:
        seen.append((method, dict(headers or {})))
        return await real(method, url, body=body, headers=headers)

    monkeypatch.setattr(http, "send_json", spy)
    http.on("PATCH", "/me/events/AAMk", answer(recorded("graph_meeting_created.json", "c")))
    http.on("DELETE", "/me/events/AAMk", answer({"error": {"code": "ErrorItemNotFound"}}, 404))
    out = await _graph(http).update_meeting(
        ocred(), "AAMk", meeting("teams", fields_hash="h1"), 'W/"old"')
    assert out.etag == 'W/"DwAAABYAAAB"' and out.event is not None
    await _graph(http).cancel_meeting(ocred(), "AAMk")  # 404: already gone
    assert seen[0][1]["If-Match"] == 'W/"old"' and "If-Match" not in seen[1][1]
    body = http.calls[0][3]
    assert body["singleValueExtendedProperties"][0]["value"] == "h1"


@pytest.mark.asyncio
async def test_a_graph_read_gives_the_guests_and_the_hash() -> None:
    want = meetings.meeting_fields(
        title="Plan review", starts_at=START, ends_at=START + timedelta(minutes=30),
        start_date=None, end_date=None, place=None,
        guests=["guest.one@example.com", "guest.two@example.com"], sender=ANA, call="teams")
    raw = json.dumps(recorded("graph_meeting_read.json")).replace(
        "__HASH__", meetings.fields_hash(want))
    http = FakeHttp().on("GET", "/me/events/AAMk", answer(json.loads(raw)))
    remote = await _graph(http).read_meeting(ocred(), "AAMk")
    assert remote is not None
    assert remote.guests == ("guest.one@example.com", "guest.two@example.com")
    assert "singleValueExtendedProperties" in http.calls[0][1]
    # The Teams place of Graph is no change, and a guest's answer is none.
    assert meetings.decide(remote, want, ANA, "teams") == "same"
    other = (*want[:1], "2026-11-20T10:30:00+00:00", *want[2:])
    assert meetings.decide(remote, other, ANA, "teams") == "resend"
    assert meetings.decide(None, want, ANA, "teams") == "gone"


@pytest.mark.asyncio
async def test_a_google_update_goes_to_primary_with_all_updates_and_the_hash() -> None:
    http = FakeHttp().on("PATCH", "/calendars/primary/events/cid0123",
                         answer(recorded("google_precondition_412.json"), 412))
    prov = google.GoogleCalendar(CLIENT, http)
    with pytest.raises(ProviderError) as info:
        await prov.update_meeting(gcred(), "cid0123", meeting(fields_hash="h2"), '"1"')
    assert info.value.code == "conflict"
    ((_method, url, _, sent),) = http.calls
    assert url.startswith(f"{google.API}/calendars/primary/events/cid0123?")
    assert "sendUpdates=all" in url and "Metorite" not in url
    assert sent["extendedProperties"] == {"private": {"metoriteFields": "h2"}}
    with pytest.raises(ProviderError) as info:
        await prov.update_meeting(gcred(send=False), "cid0123", meeting(), '"1"')
    assert info.value.code == "needs_permission" and len(http.calls) == 1



# ── MEET-3 fix round: each test failed before its fix ──────────────────────


def _age(w: Any, entry: str) -> None:
    """The last write of the row was an hour ago, before any read below."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET updated_at = now() - interval '1 hour' "
                       "WHERE id = CAST(:e AS uuid)"), {"e": entry})


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_after_the_provider_won_the_next_change_sends_once(on) -> None:
    """P1-A. The row holds the provider's etag, so the next change goes with
    If-Match and no read, and the old hash at Google does not win again."""
    _cid, entry, event_id, fake = await _sent(on)
    fake.edit(event_id, summary="Moved in Google")
    assert (await _patch(on, entry, {"title": "Mine"})).json()["invite_error"] == "changed_at_provider"
    on.http.calls.clear()
    done = await _patch(on, entry, {"title": "Mine again"})
    assert done.json()["invite_state"] == "sent", done.text
    ((_, sent, headers),) = fake.requests("PATCH")
    assert sent["summary"] == "Mine again" and headers["If-Match"]
    assert fake.events[event_id]["summary"] == "Mine again"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_notes_only_change_after_an_answer_still_goes(on) -> None:
    """P1-B. The fields of rule 16 leave out the notes, so the full hash
    decides: the notes go in a second update after the 412."""
    _cid, entry, event_id, fake = await _sent(on)
    fake.answer_as(event_id, "guest.one@example.com")
    done = await _patch(on, entry, {"notes": "Bring the numbers"})
    assert done.json()["invite_state"] == "sent", done.text
    patches = fake.requests("PATCH")
    assert len(patches) == 2  # the 412, then the update with the notes
    assert fake.events[event_id]["description"] == "Bring the numbers"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_guest_change_behind_a_cut_list_is_never_overwritten(on) -> None:
    """P1-C. Google's sync read cuts the guests. The row keeps its old etag,
    so the next update gets 412, reads the whole event, and Google wins."""
    cid, entry, event_id, fake = await _sent(on)
    _age(on, entry)
    old_etag = row_of(on, entry).etag
    fake.edit(event_id, attendees=[
        {"email": "guest.one@example.com", "responseStatus": "needsAction"},
        {"email": "guest.new@example.com", "responseStatus": "needsAction"}])
    cut = {k: v for k, v in fake.events[event_id].items() if k != "attendees"} | {
        "attendeesOmitted": True,
        "attendees": [{"email": ANA, "self": True, "organizer": True,
                       "responseStatus": "accepted"}]}
    _feed(on, [cut], "S30")
    assert (await _sync(on, cid)).status == "ok"
    assert row_of(on, entry).etag == old_etag
    later = START + timedelta(hours=3)
    done = await _patch(on, entry, {"starts_at": later.isoformat(),
                                    "ends_at": (later + timedelta(minutes=30)).isoformat()})
    assert done.json()["invite_error"] == "changed_at_provider", done.text
    ((_, _, headers),) = fake.requests("PATCH")
    assert headers["If-Match"] == old_etag  # the one PATCH got 412
    assert {a["email"] for a in fake.events[event_id]["attendees"]} == {
        "guest.one@example.com", "guest.new@example.com"}
    assert guests(on, entry) == [("organizer", ANA), ("attendee", "guest.new@example.com"),
                                 ("attendee", "guest.one@example.com")]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_read_older_than_the_last_write_changes_nothing(on) -> None:
    """P2-1. The sync read began before the last write of the row."""
    cid, entry, event_id, fake = await _sent(on)
    with on.p.admin_engine.begin() as c:  # the last write came after the read began
        c.execute(text("UPDATE calendar_entries SET updated_at = now() + interval '1 minute' "
                       "WHERE id = CAST(:e AS uuid)"), {"e": entry})
    before = row_of(on, entry)
    stale = fake.events[event_id] | {"summary": "Older read", "etag": '"1"'}
    _feed(on, [stale], "S40")
    assert (await _sync(on, cid)).status == "ok"
    assert row_of(on, entry) == before


class _NoFind:
    """The provider of an account with no read by client id, as Graph."""

    def __init__(self, real: Any) -> None:
        self._real = real
        self.cancels: list[str] = []
        self.refresh = real.refresh
        self.needs_refresh = real.needs_refresh

    async def cancel_meeting(self, cred: Any, event_id: str) -> None:
        self.cancels.append(event_id)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_cancel_during_a_lost_create_finds_the_event_and_cancels_it(on) -> None:
    """P2-2. A create landed and lost its answer while a delete moved the
    row. The next round finds the event by its client id and cancels it."""
    cid = await _account(on, ANA)
    fake = FakeGoogle(on)
    holder: dict[str, str] = {}

    def member_cancels() -> None:
        with on.p.admin_engine.begin() as c:
            c.execute(text("UPDATE calendar_entries SET status = 'cancelled', "
                           "updated_at = now() WHERE owner_email = :m"), {"m": ANA})
        holder["done"] = "yes"

    fake.during_post = member_cancels
    done = await _request(on, "POST", "/tasks/calendar/entries", body(cid))
    # The row is gone when the create answers, so the route reads nothing.
    assert done.status_code in (201, 404) and holder == {"done": "yes"}
    assert rows(on) == [] and fake.events == {}  # found and cancelled
    assert len(fake.requests("DELETE")) == 1


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_outlook_cancel_with_no_provider_id_keeps_the_row_and_says_so(on) -> None:
    """P2-2. With no read by client id, the row stays cancelled and failed
    with cancel_at_provider. The member may then remove it."""
    cid = await _account(on, ANA)
    on.http.on("POST", "/calendars/primary/events", answer({"error": {}}, 503))
    entry = (await _request(on, "POST", "/tasks/calendar/entries", body(cid))).json()["id"]
    with on.p.admin_engine.begin() as c:
        c.execute(text("UPDATE calendar_entries SET status = 'cancelled', "
                       "provider_sync_state = 'pending' WHERE id = CAST(:e AS uuid)"), {"e": entry})
    no_find = _NoFind(on.prov)
    async with tenant_engine_scope(_dsn(on.p)):
        out = await meetings.send(on.org, entry, ANA, retry=True, provider_for=lambda _p: no_find)
    assert (out.state, out.error) == ("failed", meetings.CANCEL_AT_PROVIDER)
    row = row_of(on, entry)
    assert (row.status, row.state, row.error) == ("cancelled", "failed", "cancel_at_provider")
    assert no_find.cancels == []
    assert (await _request(on, "DELETE", f"/tasks/calendar/entries/{entry}")).status_code == 204
    assert rows(on) == []



# ── MEET-3 fix round 2 ─────────────────────────────────────────────────────


def _cut(event: dict[str, Any]) -> dict[str, Any]:
    """The event as the Google sync reads it: ``maxAttendees=1`` cuts the guests."""
    return {k: v for k, v in event.items() if k != "attendees"} | {
        "attendeesOmitted": True,
        "attendees": [{"email": ANA, "self": True, "organizer": True,
                       "responseStatus": "accepted"}]}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_move_in_google_behind_a_cut_list_shows_and_keeps_the_old_etag(on) -> None:
    """Round 2 P1. The row takes the new time from a read with a cut guest
    list, but keeps its old etag. The next drag gets 412 and reads all."""
    cid, entry, event_id, fake = await _sent(on)
    _age(on, entry)
    old_etag = row_of(on, entry).etag
    moved = START + timedelta(hours=1)
    fake.edit(event_id, start={"dateTime": moved.isoformat()},
              end={"dateTime": (moved + timedelta(minutes=30)).isoformat()},
              attendees=[{"email": "guest.one@example.com", "responseStatus": "needsAction"},
                         {"email": "guest.new@example.com", "responseStatus": "needsAction"}])
    _feed(on, [_cut(fake.events[event_id])], "S50")
    assert (await _sync(on, cid)).status == "ok"
    row = row_of(on, entry)
    assert (row.starts_at, row.etag, row.state) == (moved, old_etag, "sent")
    _feed(on, [_cut(fake.events[event_id])], "S51")
    assert (await _sync(on, cid)).status == "ok"
    assert row_of(on, entry).updated_at == row.updated_at  # no second write
    later = START + timedelta(hours=4)
    done = await _patch(on, entry, {"starts_at": later.isoformat(),
                                    "ends_at": (later + timedelta(minutes=30)).isoformat()})
    assert done.json()["invite_error"] == "changed_at_provider", done.text
    ((_, _, headers),) = fake.requests("PATCH")
    assert headers["If-Match"] == old_etag
    assert {a["email"] for a in fake.events[event_id]["attendees"]} == {
        "guest.one@example.com", "guest.new@example.com"}
    assert row_of(on, entry).starts_at == moved


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_read_soon_after_a_send_still_takes_a_real_change(on) -> None:
    """Round 2 P2. A read that began after the send, within one minute of
    it, takes the change at Google and its etag."""
    cid, entry, event_id, fake = await _sent(on)
    fake.edit(event_id, summary="Renamed in Google")
    _feed(on, [fake.events[event_id]], "S60")
    assert (await _sync(on, cid)).status == "ok"
    row = row_of(on, entry)
    assert (row.title, row.etag) == ("Renamed in Google", fake.events[event_id]["etag"])
