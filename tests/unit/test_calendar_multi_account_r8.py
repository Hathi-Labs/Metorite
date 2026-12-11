"""CE-10i-2 (task 5924): several calendar accounts for one member, the CONTRACT half (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1a point 5 and the
§10 row CE-10i-2. Decision: D267. Migration 707 drops
``integration_connections_one_live_idx``. The backend is dark behind
``CALENDAR_MULTI_ACCOUNT_ORGS``.

What this proves on a REAL Postgres, as the non-privileged app role (no
superuser, no BYPASSRLS), with two organizations:

* After the full ladder no ``one_live_idx`` exists, and the 681 index does.
* A consent for a new account adds a row. It changes no row, event, cursor or
  token of the account that exists. A consent for an account with a row keeps it.
* The token of each account is read by its row id, a refresh included.
* The disconnect and the purge take the rows of their own accounts only.
* Another app still keeps one row. Org B and a colleague are not touched.
* The cap, the offers, the 409 and the reconnect go by address.
* With the flag off, a second account replaces the first, as before.

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_calendar_multi_account_r8.py -q -rs

A skip is not a pass.

**Mutations (R7).** Each turns the named test red.

* M1. 707 keeps the old index ->
  ``test_r8_no_one_live_index_after_the_ladder``.
* M2. ``connections.fresh_credential`` drops ``connection_id`` ->
  ``test_r8_each_account_reads_its_own_token``.
* M3. ``purge_calendar_member`` deletes by key ->
  ``test_r8_the_purge_takes_every_account_of_the_leaver_only``.
* M4. ``finish_consent`` ignores the flag (``multi = False``) ->
  ``test_r8_a_consent_for_a_new_account_adds_a_row``.
* M5. ``finish_consent`` drops the cap ->
  ``test_r8_the_sixth_account_is_refused``.
* M6. ``finish_consent`` drops ``switch = False`` ->
  ``test_r8_task_blocks_go_to_the_first_account_only``.
* M7. ``shared_token`` drops the check of the row (provider, app, member) ->
  ``test_r8_an_id_alone_opens_no_token``.
* M8. ``finish_consent`` drops the lock of the member ->
  ``test_r8_the_consents_of_one_member_run_in_turn``.
"""

# ruff: noqa: F811  (the pytest fixtures are imported, as in the sibling suites)
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("sqlalchemy")

from gateway.calendar_sync import connections, flags
from gateway.calendar_sync.provider import OWNING_APP, AccountIdentity
from gateway.connections import store
from gateway.routes.tasks import calendar_connections as cal
from sqlalchemy import text

from tests.unit.test_calendar_push_tasks import _call
from tests.unit.test_calendar_sync_read import (  # noqa: F401
    _DB_GATE,
    ANA,
    BOB,
    ZED,
    _scope,
    _user,
    app_engine,
    cred,
    promoted,
    world,
)

A, B, C = "ana.a@acct.test", "ana.b@acct.test", "ana.c@acct.test"


# ══ Helpers ═════════════════════════════════════════════════════════════════


class Prov:
    """A provider whose consent answers the account that the test names. The
    access token of an account is ``tok-<address>``."""

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.hints: list[str | None] = []
        self.due = False

    def consent_url(self, *, state: str, login_hint: str | None = None,
                    send: bool = False) -> str:
        self.hints.append(login_hint)
        return f"https://consent.test/?state={state}"

    async def exchange_code(self, code: str) -> Any:
        return replace(cred(), access_token=f"tok-{code}", refresh_token=f"ref-{code}")

    async def account_identity(self, c: Any) -> AccountIdentity:
        address = c.access_token.removeprefix("tok-")
        return AccountIdentity(email=address, account_id=f"id-{address}")

    def needs_refresh(self, c: Any, now: datetime) -> bool:
        return self.due

    async def refresh(self, c: Any) -> Any:
        return replace(c, access_token=f"new-{c.refresh_token}",
                       expires_at=datetime.now(UTC) + timedelta(hours=1))


@pytest.fixture
def w(world, monkeypatch):
    from acb_common import get_settings
    from gateway.calendar_sync import scheduler

    settings = get_settings()
    monkeypatch.setattr(settings, "calendar_multi_account_orgs", world.org, raising=False)
    monkeypatch.setattr(settings, "calendar_send_invites_orgs", "", raising=False)
    world.google, world.outlook = Prov("google_calendar"), Prov("outlook_calendar")
    monkeypatch.setitem(scheduler.PROVIDERS, "google_calendar", lambda: world.google)
    monkeypatch.setitem(scheduler.PROVIDERS, "outlook_calendar", lambda: world.outlook)

    def flag(value: str) -> None:
        monkeypatch.setattr(settings, "calendar_multi_account_orgs", value, raising=False)

    world.flag = flag
    yield world
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE 'r8-ce10i2-%'"))
        c.execute(text("DELETE FROM email_accounts WHERE email_address LIKE '%@acct.test'"))


async def consent(w: Any, address: str, *, word: str = "google", member: str = ANA,
                  org: str | None = None) -> str:
    """Run the REAL callback for a consent of *address*. Returns the Location."""
    org = org or w.org
    async with _scope(w, org):
        state = cal.sign_state(purpose=cal.STATE_PURPOSE[word], org=org, member=member)
        user = _user(SimpleNamespace(org=org), member)
        done = await cal.finish_consent(user, word, address, state, None,
                                        base="https://app.test")
    assert done.status_code == 302
    return done.headers["location"]


def rows(w: Any, member: str = ANA, word: str | None = None) -> dict[str, Any]:
    """The calendar rows of *member*, by the address of the account."""
    with w.p.admin_engine.connect() as c:
        found = c.execute(text(
            "SELECT id::text AS id, status, provider_meta, account_key, "
            "credentials_encrypted AS blob, organization_id::text AS org, updated_at "
            "FROM integration_connections WHERE member_email = :m AND owning_app = 'calendar' "
            "AND provider LIKE :p ORDER BY created_at"),
            {"m": member, "p": f"{word or ''}%"}).fetchall()
    return {r.provider_meta["account_email"]: r for r in found}


def seed_event(w: Any, cid: str, ext: str, member: str = ANA) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, title, starts_at, "
            "ends_at, source, connection_id, external_id) VALUES (CAST(:o AS uuid), :m, "
            "'external', :x, now(), now() + interval '1 hour', 'google', CAST(:c AS uuid), :x)"),
            {"o": w.org, "m": member, "c": cid, "x": ext})


def events(w: Any, member: str = ANA) -> set[str]:
    with w.p.admin_engine.connect() as c:
        return {r.external_id for r in c.execute(text(
            "SELECT external_id FROM calendar_entries WHERE owner_email = :m"), {"m": member})}


def set_row(w: Any, cid: str, sql: str, **params: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE integration_connections SET {sql} WHERE id = CAST(:i AS uuid)"),
                  {"i": cid, **params})


async def token(w: Any, cid: str, prov: Any) -> Any:
    from acb_common.db import tenant_session

    async with _scope(w):
        async with tenant_session(w.org) as db:
            conn = await connections.get_connection(db, w.org, cid)
        assert conn is not None
        got = await connections.fresh_credential(w.org, conn, prov)
    return got.access_token if got else None


async def listing(w: Any, member: str = ANA) -> dict[str, Any]:
    async with _scope(w):
        resp = await _call(w, "GET", "/tasks/calendar/connections", member)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def press(w: Any, hint: str | None, word: str = "google", member: str = ANA) -> Any:
    async with _scope(w):
        return await _call(w, "POST", f"/tasks/calendar/connections/{word}/connect", member,
                           {"login_hint": hint} if hint else None)


def mailbox(w: Any, address: str, provider: str = "gmail", member: str = ANA) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_accounts (organization_id, user_id, provider, email_address, "
            "credentials_encrypted) VALUES (CAST(:o AS uuid), :u, :p, :a, 'x')"),
            {"o": w.org, "u": member, "p": provider, "a": address})


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_flag_is_off_by_default_and_needs_the_read_sync(monkeypatch) -> None:
    from acb_common import get_settings

    settings = get_settings()
    assert type(settings).model_fields["calendar_multi_account_orgs"].default == ""
    monkeypatch.setattr(settings, "calendar_sync_read", "org1", raising=False)
    monkeypatch.setattr(settings, "calendar_sync_members", "", raising=False)
    monkeypatch.setattr(settings, "calendar_multi_account_orgs", "", raising=False)
    assert flags.multi_account_allowed("org1", ANA) is False
    monkeypatch.setattr(settings, "calendar_multi_account_orgs", "org1", raising=False)
    assert flags.multi_account_allowed("org1", ANA) is True
    assert flags.multi_account_allowed("org2", ANA) is False
    assert flags.multi_account_allowed(None, ANA) is False
    monkeypatch.setattr(settings, "calendar_sync_read", "", raising=False)
    assert flags.multi_account_allowed("org1", ANA) is False


# ══ R8: the schema ══════════════════════════════════════════════════════════


@_DB_GATE
def test_r8_no_one_live_index_after_the_ladder(promoted) -> None:
    """M1, the ladder fence. No unique index of the table stops at the member
    without the account, whatever its name is."""
    with promoted.admin_engine.connect() as c:
        found = {r.indexname: r.indexdef for r in c.execute(text(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE tablename = 'integration_connections'"))}
    assert not [n for n in found if "one_live" in n], found
    assert "integration_connections_account_live_idx" in found
    bad = [n for n, d in found.items() if "UNIQUE" in d and "owning_app" in d
           and "account_key" not in d and " WHERE " not in d]
    assert not bad, {n: found[n] for n in bad}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_another_app_still_keeps_one_row(w) -> None:
    from acb_common.db import tenant_session
    from sqlalchemy.exc import IntegrityError

    async with _scope(w):
        for n in (1, 2):
            async with tenant_session(w.org) as db:
                await store.save_credential(
                    db, w.org, "r8-ce10i2-crm", "r8app",
                    cred(provider_meta={"account_id": f"acct-{n}"}), connected_by=ANA)
        with pytest.raises(IntegrityError):
            async with tenant_session(w.org) as db:
                await db.execute(text(
                    "INSERT INTO integration_connections (organization_id, provider, owning_app) "
                    "VALUES (CAST(:o AS uuid), 'r8-ce10i2-crm', 'r8app')"), {"o": w.org})
        async with tenant_session(w.org) as db:
            row = await store.get(db, w.org, "r8-ce10i2-crm", "r8app")
    assert row is not None and row.provider_meta["account_id"] == "acct-2"


# ══ R8: connect ═════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_consent_for_a_new_account_adds_a_row(w) -> None:
    """M4. B leaves the row, the events, the cursors and the token of A."""
    assert "calendar_connected=google" in await consent(w, A)
    a = rows(w)[A]
    seed_event(w, a.id, "ev-a")
    set_row(w, a.id, "provider_meta = provider_meta || '{\"sync_cursors\": \"CUR\"}'::jsonb")
    before = rows(w)[A]
    assert "calendar_connected=google" in await consent(w, B)
    now = rows(w)
    assert set(now) == {A, B}
    assert tuple(now[A]) == tuple(before)  # id, status, meta, key, blob, updated_at
    assert events(w) == {"ev-a"}
    assert now[B].id != a.id and now[B].status == "connected"
    assert "sync_cursors" not in now[B].provider_meta


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_two_outlook_accounts_of_one_member(w) -> None:
    await consent(w, A, word="outlook")
    await consent(w, B, word="outlook")
    got = rows(w, word="outlook")
    assert set(got) == {A, B}
    assert {r.account_key for r in got.values()} == {f"id-{A}", f"id-{B}"}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_consent_for_an_account_with_a_row_refreshes_that_row(w) -> None:
    await consent(w, A)
    await consent(w, B)
    first = rows(w)
    set_row(w, first[B].id, "status = 'needs_reconnect', provider_meta = provider_meta || "
            "'{\"calendars_off\": \"[\\\"x\\\"]\", \"push_tasks\": true}'::jsonb")
    assert "calendar_reconnect" not in await consent(w, B)
    now = rows(w)
    assert {k: r.id for k, r in now.items()} == {k: r.id for k, r in first.items()}
    assert now[B].status == "connected"
    # The choices of the member stay across the reconnect of the same account.
    assert now[B].provider_meta["calendars_off"] == '["x"]'
    assert now[B].provider_meta["push_tasks"] is True
    assert tuple(now[A]) == tuple(first[A])


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_return_names_the_account_that_still_needs_a_reconnect(w) -> None:
    await consent(w, A)
    set_row(w, rows(w)[A].id, "status = 'needs_reconnect'")
    place = await consent(w, B)
    query = parse_qs(urlsplit(place).query)
    assert query["calendar_connected"] == ["google"] and query["calendar_reconnect"] == [A]
    assert rows(w)[A].status == "needs_reconnect"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_sixth_account_is_refused(w) -> None:
    """M5. A disconnected row does not count, and a reconnect is not a new one."""
    many = [f"n{i}@acct.test" for i in range(5)]
    for a in many:
        assert "calendar_connected" in await consent(w, a)
    assert "calendar_error=too_many_accounts" in await consent(w, A)
    assert set(rows(w)) == set(many)
    set_row(w, rows(w)[many[0]].id, "status = 'needs_reconnect'")  # it counts
    assert "calendar_error=too_many_accounts" in await consent(w, A)
    assert "calendar_connected" in await consent(w, many[0])
    # The cap is for each provider.
    assert "calendar_connected=outlook" in await consent(w, A, word="outlook")
    set_row(w, rows(w)[many[1]].id, "status = 'disconnected', credentials_encrypted = NULL")
    assert "calendar_connected=google" in await consent(w, B)
    # The disconnected row may not come back past the cap.
    assert "calendar_error=too_many_accounts" in await consent(w, many[1])


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_task_blocks_go_to_the_first_account_only(w) -> None:
    """M6. Over both providers. A row that exists keeps its value."""
    await consent(w, A)
    await consent(w, B)
    await consent(w, C, word="outlook")
    meta = {k: r.provider_meta.get("push_tasks", "absent") for k, r in rows(w).items()}
    assert meta == {A: "absent", B: False, C: False}
    await consent(w, A)
    assert "push_tasks" not in rows(w)[A].provider_meta
    # The sealed blob never holds the switch (a refresh would bring it back).
    from acb_common.db import tenant_session

    async with _scope(w), tenant_session(w.org) as db:
        sealed = await store.load_credential_locked(db, w.org, rows(w)[B].id)
    assert sealed is not None and "push_tasks" not in sealed.provider_meta


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_consents_of_one_member_run_in_turn(w) -> None:
    """M8. A Google and an Outlook consent at the same time must not both read
    "no account yet", so each waits for the lock of the member."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                  {"k": f"calendar.connect:{w.org}:{ANA}"})
        task = asyncio.create_task(consent(w, A, word="outlook"))
        done, _ = await asyncio.wait({task}, timeout=2)
        assert not done and rows(w) == {}
    await asyncio.wait_for(task, timeout=30)
    assert set(rows(w)) == {A}


# ══ R8: the flag off ════════════════════════════════════════════════════════


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_flag_off_keeps_the_switch_of_one_account(w) -> None:
    w.flag(w.other)  # the OTHER org is on
    await consent(w, A)
    a = rows(w)[A]
    seed_event(w, a.id, "ev-a")
    await consent(w, B)
    now = rows(w)
    assert set(now) == {B} and now[B].id == a.id and events(w) == set()
    body = await listing(w)
    assert (body["multi_account"], body["account_limit"]) == (False, 1)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_flip_off_keeps_the_accounts_and_breaks_no_key(w) -> None:
    """Two accounts, then the flag goes off. A reconnect touches its own row. A
    third account takes the place of the FIRST, and a consent for an account
    that has a disconnected row never hits the unique key (23505)."""
    await consent(w, A)
    await consent(w, B)
    a, b = rows(w)[A], rows(w)[B]
    seed_event(w, a.id, "ev-a")
    seed_event(w, b.id, "ev-b")
    w.flag("")
    await consent(w, B)
    assert {r.status for r in rows(w).values()} == {"connected"}
    assert events(w) == {"ev-a", "ev-b"}
    await consent(w, C)
    now = rows(w)
    assert set(now) == {B, C} and now[C].id == a.id and events(w) == {"ev-b"}
    set_row(w, now[C].id, "status = 'disconnected', credentials_encrypted = NULL")
    await consent(w, C)  # its row is disconnected, and B is live: C replaces B
    now = rows(w)
    assert (now[C].status, now[B].status) == ("connected", "disconnected")
    assert events(w) == set() and now[B].blob is None


# ══ R8: the token, the disconnect, the purge ════════════════════════════════


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_each_account_reads_its_own_token(w) -> None:
    """M2. And a refresh writes into its own row only."""
    await consent(w, A)
    await consent(w, B)
    got = rows(w)
    assert await token(w, got[A].id, w.google) == f"tok-{A}"
    assert await token(w, got[B].id, w.google) == f"tok-{B}"
    w.google.due = True
    assert await token(w, got[B].id, w.google) == f"new-ref-{B}"
    w.google.due = False
    assert await token(w, got[B].id, w.google) == f"new-ref-{B}"
    assert await token(w, got[A].id, w.google) == f"tok-{A}"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_meeting_is_sent_from_its_own_account(w) -> None:
    from acb_common.db import tenant_session
    from gateway.calendar_sync import meetings

    await consent(w, A)
    await consent(w, B)
    async with _scope(w):
        for address in (A, B):
            async with tenant_session(w.org) as db:
                conn = await connections.get_connection(db, w.org, rows(w)[address].id)
            got = await meetings._credential_of(w.org, conn, w.google)
            assert got.access_token == f"tok-{address}"


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_an_id_alone_opens_no_token(w) -> None:
    """M7. The id of a row of another member, app or org gives no token."""
    from gateway.connections import shared_token

    await consent(w, A)
    await consent(w, B, member=BOB)
    await consent(w, C, member=ZED, org=w.other)
    kw: dict[str, Any] = {
        "provider": "google_calendar", "owning_app": OWNING_APP, "refresh": w.google.refresh,
        "needs_refresh": w.google.needs_refresh, "now": lambda: datetime.now(UTC),
        "scope_kind": "member", "member_email": ANA}
    async with _scope(w):
        ok = await shared_token.fresh_credential(w.org, connection_id=rows(w)[A].id, **kw)
        assert ok is not None
        for cid in (rows(w, BOB)[B].id, rows(w, ZED)[C].id, "not-an-id"):
            assert await shared_token.fresh_credential(w.org, connection_id=cid, **kw) is None
        assert await shared_token.fresh_credential(
            w.org, connection_id=rows(w)[A].id, **{**kw, "provider": "outlook_calendar"}) is None


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_disconnect_takes_its_own_account_only(w) -> None:
    await consent(w, A)
    await consent(w, B)
    got = rows(w)
    seed_event(w, got[A].id, "ev-a")
    seed_event(w, got[B].id, "ev-b")
    async with _scope(w):
        # A colleague cannot disconnect it.
        no = await _call(w, "DELETE", f"/tasks/calendar/connections/{got[B].id}", BOB)
        assert no.status_code == 404
        done = await _call(w, "DELETE", f"/tasks/calendar/connections/{got[B].id}", ANA)
    assert done.json() == {"disconnected": True, "removed_entries": 1}
    now = rows(w)
    assert events(w) == {"ev-a"}
    assert now[B].status == "disconnected" and now[B].blob is None
    assert tuple(now[A]) == tuple(got[A])


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_purge_takes_every_account_of_the_leaver_only(w) -> None:
    """M3."""
    from acb_common.db import tenant_session

    await consent(w, A)
    await consent(w, B)
    await consent(w, C, word="outlook")
    await consent(w, A, member=BOB)  # a colleague with the same account
    await consent(w, A, member=ZED, org=w.other)
    async with _scope(w), tenant_session(w.org) as db:
        assert await connections.purge_calendar_member(db, w.org, ANA) == 3
    assert rows(w) == {}
    assert set(rows(w, BOB)) == {A} and set(rows(w, ZED)) == {A}


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_member_lists_only_the_own_accounts(w) -> None:
    await consent(w, A)
    await consent(w, B)
    await consent(w, C, member=BOB)
    await consent(w, A, member=ZED, org=w.other)
    body = await listing(w)
    assert {c["account_email"] for c in body["connections"]} == {A, B}
    assert (body["multi_account"], body["account_limit"]) == (True, 5)
    assert {c["account_email"] for c in (await listing(w, BOB))["connections"]} == {C}


# ══ R8: the offers, the 409 and the reconnect go by address ════════════════


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_offers_and_the_409_go_by_address(w) -> None:
    mailbox(w, A)
    mailbox(w, B)
    await consent(w, A.upper())
    assert [o["address"] for o in (await listing(w))["mailbox_offers"]] == [B]
    # The connected address is refused, and another own mailbox is not.
    no = await press(w, A)
    assert (no.status_code, no.json()["detail"]) == (409, "already_connected")
    assert (await press(w, B)).status_code == 200 and w.google.hints == [B]
    # An address that is not mine is refused.
    bad = await press(w, "eve@acct.test")
    assert (bad.status_code, bad.json()["detail"]) == (422, "unknown_mailbox")


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_reconnect_takes_the_own_address_of_the_row(w) -> None:
    """The account C has no mailbox in Metorite. Its own row names it."""
    await consent(w, C)
    assert (await press(w, C)).status_code == 409
    set_row(w, rows(w)[C].id, "status = 'needs_reconnect'")
    assert (await press(w, C)).status_code == 200 and w.google.hints == [C]
    # A personal and a work account of one address: the broken one is meant.
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, scope_kind, "
            "member_email, status, provider_meta, created_at) SELECT organization_id, provider, "
            "owning_app, scope_kind, member_email, 'connected', provider_meta || "
            "'{\"account_id\": \"other\"}'::jsonb, created_at - interval '1 day' "
            "FROM integration_connections WHERE id = CAST(:i AS uuid)"), {"i": rows(w)[C].id})
    assert (await press(w, C)).status_code == 200
    w.google.hints.pop()
    # The row of a colleague names nothing for me.
    bad = await press(w, C, member=BOB)
    assert bad.status_code == 422 and w.google.hints == [C]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_grant_with_no_send_scope_may_connect_again(w, monkeypatch) -> None:
    """MEET-1: the Google grant before the send flag lacks the send scope."""
    from acb_common import get_settings

    await consent(w, A)
    set_row(w, rows(w)[A].id, "scopes = '{calendar.readonly}'")
    monkeypatch.setattr(get_settings(), "calendar_send_invites_orgs", w.org, raising=False)
    assert (await press(w, A)).status_code == 200


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_at_the_cap_no_offer_shows_and_a_new_address_is_refused(w) -> None:
    mailbox(w, A)
    mailbox(w, B, "microsoft")
    for i in range(5):
        await consent(w, f"n{i}@acct.test")
    assert [o["address"] for o in (await listing(w))["mailbox_offers"]] == [B]
    no = await press(w, A)
    assert (no.status_code, no.json()["detail"]) == (409, "too_many_accounts")


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_add_another_asks_which_account(w, monkeypatch) -> None:
    """CE-10i-3. The first connect names my own address. With an account of this
    provider here, no hint goes out, so the provider asks which account. Mutation:
    keep ``hint = me`` -> the provider opens the account that is already here."""
    assert (await press(w, None)).status_code == 200
    await consent(w, A)
    assert (await press(w, None)).status_code == 200
    assert (await press(w, None, word="outlook")).status_code == 200
    assert w.google.hints == [ANA, None] and w.outlook.hints == [ANA]
    # A colleague with no account keeps the own hint. So does a member with the flag off.
    assert (await press(w, None, member=BOB)).status_code == 200
    assert w.google.hints[-1] == BOB
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_multi_account_orgs", "", raising=False)
    assert (await press(w, None)).status_code == 200
    assert w.google.hints[-1] == ANA


def test_google_lets_me_choose_when_there_is_no_hint() -> None:
    from gateway.calendar_sync.google import GoogleCalendar

    from tests.unit.test_calendar_sync_read import CLIENT, FakeHttp

    prov = GoogleCalendar(CLIENT, FakeHttp())  # type: ignore[arg-type]
    assert "prompt=consent&" in prov.consent_url(state="S", login_hint=ANA) + "&"
    url = prov.consent_url(state="S")
    assert "prompt=consent+select_account" in url and "login_hint" not in url


def test_the_row_of_an_account_goes_by_id_then_by_address() -> None:
    def row(**meta: Any) -> Any:
        return SimpleNamespace(provider_meta=meta)

    who = AccountIdentity(email="X@a.test", account_id="id-x")
    by_id = row(account_id="id-x", account_email="old@a.test")
    other = row(account_id="id-y", account_email="x@a.test")
    legacy = row(account_email="x@a.test")
    assert cal._row_of_account([other, legacy, by_id], who) is by_id
    assert cal._row_of_account([other, legacy], who) is legacy
    assert cal._row_of_account([other], who) is None
    assert cal._row_of_account([row()], who) is not None
