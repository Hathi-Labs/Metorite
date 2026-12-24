"""WS-CAL CE-19 — Accept, Maybe and Decline of an Outlook meeting.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 7 ·
task 3774.

⚠️ A reply reaches a real person, so no test calls Microsoft: ``FakeHttp``
records each request. The R8 tests run the REAL route, engine and writer on a
phase-4 promoted scratch database, as the non-privileged app role.

**The mutations (R7).** M1: ``outlook.py`` ``respond``: drop the
``isOrganizer`` check. ``test_a_meeting_that_takes_no_answer_gets_no_reply``.
M2: ``calendar_connections.py`` ``_require_rsvp``: drop the flag.
``test_r8_with_a_flag_off_or_for_another_member_nothing_is_sent``. M3:
``_ANSWERABLE_SQL``: drop ``owner_email``. The same test. M4: ``_answer``:
store before the Graph call. ``test_r8_a_failed_or_unknown_reply_stores_no_answer``.
M5 (CE-10i-4): ``_ANSWERABLE_SQL``: match ``e.id = s.id`` only.
``test_r8_the_answer_goes_through_the_account_with_the_seat``. M6: drop the
match of the organizer (``entries.same_meeting``). ``test_r8_a_meeting_of_another_organizer_takes_no_answer``.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI, Request
from gateway.calendar_sync import outlook
from gateway.calendar_sync.provider import NeedsReconnect, ProviderError
from sqlalchemy import text

from tests.unit.test_calendar_sync_read import (  # noqa: F401
    _DB_GATE,
    ANA,
    BOB,
    ZED,
    FakeHttp,
    _scope,
    answer,
    app_engine,
    promoted,
)
from tests.unit.test_calendar_sync_read_outlook import (  # noqa: F401
    _connect,
    _sync,
    incremental,
    world,
)

EVENT = "/me/events/EV1"


def live(**over: Any) -> Any:
    return answer({"isOrganizer": False, "isCancelled": False, "responseRequested": True,
                   "type": "occurrence", "responseStatus": {"response": "notResponded"}} | over)


def graph(event: Any = None, reply: Any = None) -> FakeHttp:
    http = FakeHttp()
    http.on("GET", EVENT, event or live())
    for action in ("accept", "tentativelyAccept", "decline"):
        http.on("POST", f"{EVENT}/{action}", reply or answer(None, 202))
    return http


def prov(http: Any) -> outlook.OutlookProvider:
    return outlook.OutlookProvider(
        http, client_id="c", client_secret="s", redirect_uri="https://app.test/cb")


def cred() -> Any:
    from datetime import UTC, datetime, timedelta

    from gateway.crm_sources.base import SourceCredential

    return SourceCredential(access_token="EwB-fake", refresh_token="r",
                            expires_at=datetime.now(UTC) + timedelta(hours=1),
                            scopes=outlook.SCOPES)


def posts(http: FakeHttp) -> list[tuple[str, Any]]:
    return [(url, body) for method, url, _, body in http.calls if method == "POST"]


# ── The Graph call: no database ────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(("mine", "action"), [
    ("accepted", "accept"), ("tentative", "tentativelyAccept"), ("declined", "decline")])
async def test_each_answer_sends_one_read_and_one_reply(mine: str, action: str) -> None:
    http = graph()
    assert await prov(http).respond(cred(), "EV1", mine) == "sent"
    assert [c[0] for c in http.calls] == ["GET", "POST"]
    assert posts(http) == [(f"https://graph.microsoft.com/v1.0{EVENT}/{action}",
                            {"sendResponse": True})]


@pytest.mark.asyncio
async def test_no_reply_goes_when_the_organizer_asked_for_none() -> None:
    http = graph(live(responseRequested=False))
    await prov(http).respond(cred(), "EV1", "accepted")
    assert posts(http)[0][1] == {"sendResponse": False}


@pytest.mark.asyncio
async def test_the_same_answer_again_sends_nothing() -> None:
    http = graph(live(responseStatus={"response": "tentativelyAccepted"}))
    assert await prov(http).respond(cred(), "EV1", "tentative") == "same"
    assert posts(http) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("over", "code"), [
    ({"isOrganizer": True}, "organizer"),
    ({"isOrganizer": None}, "organizer"),
    ({"responseStatus": {"response": "organizer"}}, "organizer"),
    ({"isCancelled": True}, "cancelled"),
    ({"type": "seriesMaster"}, "series"),
])
async def test_a_meeting_that_takes_no_answer_gets_no_reply(over: dict, code: str) -> None:
    http = graph(live(**over))
    with pytest.raises(outlook.RsvpRefused) as refused:
        await prov(http).respond(cred(), "EV1", "accepted")
    assert refused.value.code == code and posts(http) == []


class _Dead(FakeHttp):
    def __init__(self, code: str = "transport") -> None:
        super().__init__()
        self.code = code

    async def send_json(self, method: str, url: str, **kw: Any) -> Any:
        self.calls.append((method, url, None, kw.get("body")))
        raise ProviderError(self.code)


@pytest.mark.asyncio
async def test_a_reply_with_no_known_result_is_unknown_and_goes_once() -> None:
    # "guard_refused" is also the guard's word for a timeout AFTER the send.
    for code in ("transport", "guard_refused"):
        dead = _Dead(code).on("GET", EVENT, live())
        with pytest.raises(outlook.RsvpUnknown):
            await prov(dead).respond(cred(), "EV1", "accepted")
        assert len(posts(dead)) == 1
    for status in (500, 503, 504):
        http = graph(reply=answer({}, status))
        with pytest.raises(outlook.RsvpUnknown):
            await prov(http).respond(cred(), "EV1", "accepted")
        assert len(posts(http)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "kind"), [
    (401, NeedsReconnect), (403, ProviderError), (404, ProviderError), (429, ProviderError)])
async def test_a_refused_reply_says_so(status: int, kind: type) -> None:
    with pytest.raises(kind) as err:
        await prov(graph(reply=answer({}, status))).respond(cred(), "EV1", "declined")
    assert not isinstance(err.value, outlook.RsvpUnknown)


@pytest.mark.asyncio
async def test_a_hostile_event_id_stays_one_path_part() -> None:
    http = FakeHttp().on("GET", "/me/events/a%2F..%2Fb%3Fc", live()).on(
        "POST", "/me/events/a%2F..%2Fb%3Fc/accept", answer(None, 202))
    assert await prov(http).respond(cred(), "a/../b?c", "accepted") == "sent"


@pytest.mark.asyncio
async def test_a_slow_reply_through_the_real_guard_is_unknown(monkeypatch) -> None:
    """The real door: ``CalendarHttp`` and ``outbound_guard``, with the send
    stubbed to refuse as its total timeout does."""
    from gateway import outbound_guard
    from gateway.calendar_sync.http import CalendarHttp

    sent: list[str] = []

    async def guard(method: str, url: str, **kw: Any) -> Any:
        sent.append(method)
        if method == "GET":
            return live()
        raise outbound_guard.OutboundRefused("graph.microsoft.com", "timeout")

    monkeypatch.setattr(outbound_guard, "request_https", guard)
    door = CalendarHttp(outlook.OUTLOOK_HOSTS)
    with pytest.raises(outlook.RsvpUnknown):
        await prov(door).respond(cred(), "EV1", "accepted")
    assert sent == ["GET", "POST"]


@pytest.mark.asyncio
async def test_a_meeting_that_is_gone_gets_no_reply() -> None:
    http = graph(answer({}, 410))
    with pytest.raises(ProviderError) as err:
        await prov(http).respond(cred(), "EV1", "accepted")
    assert err.value.code == "not_found" and posts(http) == []


# ── R8: the route ──────────────────────────────────────────────────────────


@pytest.fixture
def on(world, monkeypatch):
    from acb_common import get_settings

    for name, value in {"calendar_events": True, "calendar_rsvp_orgs": "*"}.items():
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    http = world.http
    http.on("GET", EVENT, live())
    for action in ("accept", "tentativelyAccept", "decline"):
        http.on("POST", f"{EVENT}/{action}", answer(None, 202))
    return world


async def _seeded(w: Any, rsvp: str | None = "needs_action") -> str:
    """Ana's Outlook connection, synced from recorded replies, with her open
    answer on EV1. Returns the entry id."""
    cid = await _connect(w, ANA)
    assert (await _sync(w, cid)).status == "ok"
    with w.p.admin_engine.begin() as c:
        entry = c.execute(text(
            "SELECT id::text FROM calendar_entries WHERE owner_email = :m "
            "AND external_id = 'EV1'"), {"m": ANA}).scalar_one()
        c.execute(text("DELETE FROM calendar_entry_attendees WHERE entry_id = CAST(:e AS uuid)"),
                  {"e": entry})
        if rsvp:
            c.execute(text(
                "INSERT INTO calendar_entry_attendees (organization_id, entry_id, "
                "member_email, role, rsvp) VALUES (CAST(:o AS uuid), CAST(:e AS uuid), "
                ":m, 'attendee', :r)"), {"o": w.org, "e": entry, "m": ANA, "r": rsvp})
    w.http.calls.clear()
    # The read after an answer: Outlook then holds the accept.
    seen = incremental()
    seen["value"][0]["responseStatus"] = {"response": "accepted"}
    w.http.on("GET", "/calendarView/delta", answer(seen))
    return entry


def _rsvp(w: Any, entry: str) -> str | None:
    with w.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT rsvp FROM calendar_entry_attendees WHERE entry_id = CAST(:e AS uuid) "
            "AND member_email = :m"), {"e": entry, "m": ANA}).scalar_one_or_none()


async def _post(w: Any, entry: str, body: Any = None, *, member: str = ANA,
                org: str | None = None) -> Any:
    from gateway.routes.tasks import router as tasks_router

    async def who(request: Request) -> Any:
        return UserContext(email=member, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:tasks"]),
                           organization_id=org or w.org)

    app = FastAPI()
    app.include_router(tasks_router)
    app.dependency_overrides[get_current_user] = who
    async with _scope(w, org), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test") as client:
        return await client.post(f"/tasks/calendar/entries/{entry}/rsvp",
                                 json=body or {"answer": "accepted"})


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_accept_reaches_outlook_once_and_stores_my_answer(on) -> None:
    entry = await _seeded(on)
    done = await _post(on, entry)
    assert (done.status_code, done.json()) == (200, {"status": "sent", "answer": "accepted"})
    assert [url for url, _ in posts(on.http)] == [
        f"https://graph.microsoft.com/v1.0{EVENT}/accept"]
    assert _rsvp(on, entry) == "accepted"
    # The provider holds the live state, so the route reads it again at once.
    assert any("/calendarView/delta" in url for method, url, _, _ in on.http.calls)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_with_a_flag_off_or_for_another_member_nothing_is_sent(on, monkeypatch) -> None:
    from acb_common import get_settings

    entry = await _seeded(on)
    settings = get_settings()
    for name, value in {"calendar_rsvp_orgs": "", "calendar_sync_read": "",
                        "calendar_sync_members": BOB, "calendar_events": False}.items():
        with monkeypatch.context() as m:
            m.setattr(settings, name, value, raising=False)
            assert (await _post(on, entry)).status_code == 404, name
            # The body is not even read while the flag is off.
            assert (await _post(on, entry, {"nope": 1})).status_code == 404, name
    with monkeypatch.context() as m:
        m.setattr(settings, "calendar_rsvp_orgs", on.other, raising=False)
        assert (await _post(on, entry)).status_code == 404
    assert (await _post(on, entry, member=BOB)).status_code == 404
    assert (await _post(on, entry, member=ZED, org=on.other)).status_code == 404
    assert (await _post(on, "not-an-id")).status_code == 404
    assert (await _post(on, entry, {"answer": "accepted", "comment": "hi"})).status_code == 422
    assert on.http.calls == [] and _rsvp(on, entry) == "needs_action"


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize("change", [
    "source = 'google'", "status = 'cancelled'", "kind = 'event'"])
async def test_r8_only_a_live_outlook_meeting_takes_an_answer(on, change: str) -> None:
    entry = await _seeded(on)
    with on.p.admin_engine.begin() as c:
        if change.startswith("kind"):
            change = "kind = 'event', source = 'metorite'"
        c.execute(text(f"UPDATE calendar_entries SET {change} WHERE id = CAST(:e AS uuid)"),
                  {"e": entry})
    assert (await _post(on, entry)).status_code == 404
    assert on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meeting_that_asks_me_nothing_takes_no_answer(on) -> None:
    entry = await _seeded(on, None)
    assert (await _post(on, entry)).status_code == 404
    assert on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_read_only_grant_asks_for_a_new_connection(on) -> None:
    entry = await _seeded(on)
    with on.p.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET scopes = ARRAY['Calendars.Read'] "
                       "WHERE member_email = :m"), {"m": ANA})
    got = await _post(on, entry)
    assert (got.status_code, got.json()["detail"]) == (409, "needs_reconnect")
    assert on.http.calls == []


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize(("status", "want", "word"), [
    (401, 409, "needs_reconnect"), (403, 502, "refused"), (404, 409, "gone"),
    (429, 429, "busy"), (500, 502, "unknown")])
async def test_r8_a_failed_or_unknown_reply_stores_no_answer(
        on, status: int, want: int, word: str) -> None:
    entry = await _seeded(on)
    on.http.on("POST", f"{EVENT}/accept", answer({}, status))
    got = await _post(on, entry)
    assert (got.status_code, got.json()["detail"]) == (want, word)
    assert _rsvp(on, entry) == "needs_action" and len(posts(on.http)) == 1


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_disconnect_during_the_call_stores_nothing(on) -> None:
    entry = await _seeded(on)

    real = on.http.send_json

    async def cut(method: str, url: str, **kw: Any) -> Any:
        with on.p.admin_engine.begin() as c:
            c.execute(text("UPDATE integration_connections SET status = 'disconnected' "
                           "WHERE member_email = :m"), {"m": ANA})
        return await real(method, url, **kw)

    on.http.send_json = cut
    assert (await _post(on, entry)).status_code == 200
    assert _rsvp(on, entry) == "needs_action"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_read_names_where_i_answer_only_with_the_flag(on) -> None:
    from datetime import UTC, datetime

    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import read_my_entries

    entry = await _seeded(on)
    window = (datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC))
    for flag, want in ((False, None), (True, "here")):
        async with _scope(on), tenant_session(on.org) as db:
            rows = await read_my_entries(db, ANA, *window, rsvp=flag)
        mine = {r["id"]: r["answer"] for r in rows}
        assert mine[entry] == want
        assert [v for k, v in mine.items() if k != entry] == [None] * (len(mine) - 1)


# ── CE-10i-4: one meeting in two accounts ──────────────────────────────────


async def _screen_copy(w: Any, seat: str, *, host: str = "host@example.test") -> str:
    """A second Outlook account of Ana that holds the meeting *seat* too, with
    no seat of Ana. Returns the entry id of that copy."""
    from acb_common.db import tenant_session
    from gateway.calendar_sync.provider import OWNING_APP
    from gateway.connections import store

    async with _scope(w), tenant_session(w.org) as db:
        conn = await store.save_credential(
            db, w.org, "outlook_calendar", OWNING_APP,
            replace(cred(), provider_meta={"account_email": "ana@other.test",
                                           "account_id": "a2"}),
            connected_by=ANA, scope_kind=store.SCOPE_MEMBER, member_email=ANA,
            scopes=outlook.SCOPES)
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE calendar_entries SET ical_uid = 'meet@example.test', "
            "recurrence_id = '20261120T090000Z', organizer_email = 'host@example.test' "
            "WHERE id = CAST(:e AS uuid)"), {"e": seat})
        return str(c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, source, title, "
            "starts_at, ends_at, status, ical_uid, recurrence_id, connection_id, external_id, "
            "organizer_email) SELECT organization_id, owner_email, kind, source, title, "
            "starts_at, ends_at, status, ical_uid, recurrence_id, CAST(:c AS uuid), 'COPY2', "
            ":host FROM calendar_entries WHERE id = CAST(:e AS uuid) RETURNING id"),
            {"c": conn.id, "e": seat, "host": host}).scalar_one())


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_answer_goes_through_the_account_with_the_seat(on) -> None:
    seat = await _seeded(on)
    screen = await _screen_copy(on, seat)
    # On screen, the copy with my seat shows, and it has the buttons.
    from datetime import UTC, datetime

    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import read_my_entries

    window = (datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC))
    for rsvp in ("accepted", "needs_action"):
        with on.p.admin_engine.begin() as c:
            c.execute(text("UPDATE calendar_entry_attendees SET rsvp = :r "
                           "WHERE entry_id = CAST(:e AS uuid)"), {"r": rsvp, "e": seat})
        async with _scope(on), tenant_session(on.org) as db:
            rows = await read_my_entries(db, ANA, *window, rsvp=True)
        assert [r["answer"] for r in rows if r["id"] in (seat, screen)] == ["here"]
    done = await _post(on, screen)
    assert (done.status_code, done.json()) == (200, {"status": "sent", "answer": "accepted"})
    assert [url for url, _ in posts(on.http)] == [
        f"https://graph.microsoft.com/v1.0{EVENT}/accept"]
    assert (_rsvp(on, seat), _rsvp(on, screen)) == ("accepted", None)
    # A colleague who knows the id of either copy still answers nothing.
    for entry in (seat, screen):
        assert (await _post(on, entry, member=BOB)).status_code == 404


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meeting_of_another_organizer_takes_no_answer(on) -> None:
    """A stranger who knows the UID never takes the answer of my meeting."""
    seat = await _seeded(on)
    screen = await _screen_copy(on, seat, host="stranger@example.test")
    assert (await _post(on, screen)).status_code == 404
    assert posts(on.http) == [] and _rsvp(on, seat) == "needs_action"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_answer_never_goes_from_an_account_that_i_did_not_see(on) -> None:
    """Both copies hold my seat. The account of the copy on screen needs a
    reconnect, so the member hears that, and the other account sends nothing."""
    seat = await _seeded(on)
    screen = await _screen_copy(on, seat)
    with on.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO calendar_entry_attendees (organization_id, entry_id, member_email, "
            "role, rsvp) VALUES (CAST(:o AS uuid), CAST(:e AS uuid), :m, 'attendee', "
            "'needs_action')"), {"o": on.org, "e": screen, "m": ANA})
        c.execute(text(
            "UPDATE integration_connections SET status = 'needs_reconnect' "
            "WHERE provider_meta->>'account_id' = 'a2' AND member_email = :m"), {"m": ANA})
    got = await _post(on, screen)
    assert (got.status_code, got.json()["detail"]) == (409, "needs_reconnect")
    assert posts(on.http) == [] and _rsvp(on, seat) == "needs_action"
