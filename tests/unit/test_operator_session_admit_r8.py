"""The door of a staff session admits a call at one write (WS-31, task 7109).

Spec: ``project-docs/specs/operator_identity_and_access.md`` §6.1. The write
``store.operator_session_touch`` takes the session row and judges the session and its
person. A call that it does not admit gets 401, and its route does not run. A route
that makes a credential or an elevation window for staff needs a live session too
(``main._live_caller``).

⚠️ **R8.** These cases read and write true rows, so they need a true Postgres.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_operator_session_admit_r8.py -v -rs
"""
# ruff: noqa: F811 - pytest gives a fixture by its name
from __future__ import annotations

import os
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import pairwise

import pytest

pytest.importorskip("fastapi")
from customer_console import app_hub, key_check, operator_sessions, router, store
from customer_console.auth import DOOR_REDEEM_CAPABILITY
from customer_console.db import get_engine
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import ensure_deployment, mint_deployment_key
from tests.unit.test_operator_code_signin_r8 import (  # noqa: F401 - five are fixtures
    KEY,
    NOT_ACCEPTED,
    _add,
    _admin,
    _give_passkey,
    _one,
    _records,
    _said,
    _scratch_db,
    client,
    clock,
    eng,
    mail,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

OVER = (401, {"detail": "Unauthorized"})
BOX = "session-admit-box"


# ── The short words of the cases ────────────────────────────────────────────


def _write(client, person):
    """An ordinary write of staff. It is not a write of the staff list."""
    return client.post("/discounts", headers=person.header,
                       json={"label": "admit", "kind": "percent", "percent_bp": 100})


#: The row of a session.
_SESSION = ("SELECT 1 FROM operator_session WHERE operator_id = CAST(:i AS UUID) "
            "FOR NO KEY UPDATE")


def _written(eng) -> int:
    return _one(eng, "SELECT count(*) FROM discount_code")


def _seen(eng, person) -> datetime:
    return _one(eng, "SELECT max(last_seen_at) FROM operator_session "
                     "WHERE operator_id = CAST(:i AS UUID)", i=person.id)


def _session(eng, person) -> dict[str, str]:
    """A new session of *person*."""
    issued = operator_sessions.issue(now=datetime.now(UTC))
    with eng.begin() as conn:
        store.operator_session_insert(
            conn, operator_id=person.id, prefix=issued.prefix, key_hash=issued.key_hash,
            expires_at=issued.expires_at, auth_method="passkey")
    return {"Authorization": f"Bearer {issued.token}"}


def _in_the_queue(eng, calls: int, last: Future) -> None:
    """Return when *calls* connections of this database wait for a lock, or when *last*
    has its answer. Each look is a new transaction, because Postgres keeps one picture
    of the connections for a whole transaction."""
    for _ in range(2000):
        if last.done() or _one(
            eng,
            "SELECT count(DISTINCT l.pid) FROM pg_locks l JOIN pg_stat_activity a "
            "ON a.pid = l.pid WHERE NOT l.granted AND a.datname = current_database()",
        ) >= calls:
            return
        time.sleep(0.005)
    raise AssertionError(f"{calls} calls did not wait for a lock")


#: Each act that ends the session of *who*, through its own route.
_ENDS = {
    "a sign-out": lambda client, admin, who: client.delete(
        "/operators/session", headers=who.header),
    "a deactivation": lambda client, admin, who: client.patch(
        f"/operators/{who.id}", headers=admin.header, json={"status": "deactivated"}),
    "a reset": lambda client, admin, who: client.post(
        f"/operators/{who.id}/passkeys/reset", headers=admin.header,
        json={"reason": "a lost phone"}),
}


def _end_then_write(client, eng, pool, end, admin, who) -> tuple[int, dict]:
    """Returns the answer to a call after *end*."""
    with eng.connect() as conn:
        act = conn.begin()
        conn.execute(text("LOCK TABLE control_audit IN SHARE MODE"))
        ending = pool.submit(end, client, admin, who)
        _in_the_queue(eng, 1, ending)
        who.seen = _seen(eng, who)
        call = pool.submit(_write, client, who)
        _in_the_queue(eng, 2, call)
        assert not ending.done(), ending.result().text
        act.commit()
    assert ending.result(30).status_code == 200, ending.result().text
    return _said(call.result(30))


# ── The door and each end of a session ──────────────────────────────────────


@pytest.mark.parametrize("name", _ENDS)
def test_the_door_and_each_end_of_a_session(client, eng, name) -> None:
    admin, who = _admin(eng), _admin(eng)
    before = _written(eng)
    with ThreadPoolExecutor(2) as pool:
        assert _end_then_write(client, eng, pool, _ENDS[name], admin, who) == OVER
    assert _written(eng) == before
    assert _records(eng, "discount.issue") == [] and _records(eng, "refused") == []
    assert _seen(eng, who) == who.seen, "only an admitted call moves the idle clock"


def test_the_door_refuses_after_each_deactivation(client, eng) -> None:
    admin, who = _admin(eng), _admin(eng)
    before = _written(eng)
    with ThreadPoolExecutor(2) as pool:
        for n in range(200):
            with eng.begin() as conn:
                store.operator_set_status(conn, operator_id=who.id, status="active")
            who.header = _session(eng, who)
            assert _end_then_write(
                client, eng, pool, _ENDS["a deactivation"], admin, who) == OVER, n
            assert _written(eng) == before, n


#: Each fact of the row that the door judges, as the write that changes it.
_CHANGES = {
    "revoked": "UPDATE operator_session SET revoked_at = now() WHERE operator_id = {i}",
    "expired": "UPDATE operator_session SET expires_at = now() WHERE operator_id = {i}",
    "idle": "UPDATE operator_session SET last_seen_at = now() - interval '61 minutes' "
            "WHERE operator_id = {i}",
    "suspended": "UPDATE operator SET status = 'suspended' WHERE id = {i}",
    "deactivated": "UPDATE operator SET status = 'deactivated' WHERE id = {i}",
}


@pytest.mark.parametrize("change", _CHANGES)
def test_the_write_of_the_door_judges_each_fact(client, eng, monkeypatch, change) -> None:
    """Each fact gives the one 401."""
    who = _admin(eng)
    before, seen = _written(eng), []
    good = operator_sessions.verify

    def verify(*args, **kw) -> None:
        good(*args, **kw)
        with eng.begin() as conn:
            conn.execute(text(_CHANGES[change].format(i="CAST(:i AS UUID)")), {"i": who.id})
        seen.append(_seen(eng, who))

    monkeypatch.setattr(operator_sessions, "verify", verify)
    assert _said(_write(client, who)) == OVER
    assert _written(eng) == before
    assert seen == [_seen(eng, who)], "only an admitted call moves the idle clock"


@pytest.mark.parametrize("status", ["suspended", "deactivated"])
def test_the_door_needs_an_active_person(client, eng, status) -> None:
    """Only the row of the person changes."""
    who = _admin(eng)
    before, seen = _written(eng), _seen(eng, who)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.operator_set_status(conn, operator_id=who.id, status=status)
        conn.execute(text(_SESSION), {"i": who.id})
        call = pool.submit(_write, client, who)
        _in_the_queue(eng, 1, call)
        act.commit()
        assert _said(call.result(30)) == OVER
    assert _written(eng) == before and _seen(eng, who) == seen


@pytest.mark.parametrize("change", [
    "expires_at = clock_timestamp() + interval '5 seconds'",
    "last_seen_at = clock_timestamp() - interval '59 minutes 55 seconds'",
], ids=["expires_at", "last_seen_at"])
def test_the_door_uses_the_real_time(client, eng, change) -> None:
    """The door reads the real time."""
    who = _admin(eng)
    before = _written(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        with eng.begin() as first:
            first.execute(text(f"UPDATE operator_session SET {change} "
                               "WHERE operator_id = CAST(:i AS UUID)"), {"i": who.id})
        act = conn.begin()
        conn.execute(text(_SESSION), {"i": who.id})
        call = pool.submit(_write, client, who)
        _in_the_queue(eng, 1, call)
        assert not call.done(), "the call did not wait for the session row"
        time.sleep(5.2)
        act.commit()
        assert _said(call.result(30)) == OVER
    assert _written(eng) == before


def test_the_idle_clock_takes_the_real_time(client, eng) -> None:
    who = _admin(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        conn.execute(text(_SESSION), {"i": who.id})
        call = pool.submit(_write, client, who)
        _in_the_queue(eng, 1, call)
        time.sleep(0.5)
        free = _one(eng, "SELECT clock_timestamp()")
        act.commit()
        assert call.result(30).status_code == 200
    assert _seen(eng, who) > free


# ── Ordinary calls at the door ──────────────────────────────────────────────


def test_300_calls_in_a_row_pass_and_move_the_idle_clock(client, eng) -> None:
    who = _admin(eng)
    seen = [_seen(eng, who)]
    for n in range(300):
        assert client.get("/orgs", headers=who.header).status_code == 200, n
        seen.append(_seen(eng, who))
    assert all(a < b for a, b in pairwise(seen))


def test_calls_of_one_session_at_the_same_time_all_pass(client, eng) -> None:
    who = _admin(eng)
    with ThreadPoolExecutor(8) as pool:
        said = [pool.submit(client.get, "/orgs", headers=who.header) for _ in range(80)]
        assert {f.result(30).status_code for f in said} == {200}


@pytest.mark.parametrize("change", _CHANGES)
def test_a_refused_call_does_not_move_the_idle_clock(client, eng, change) -> None:
    who = _admin(eng)
    with eng.begin() as conn:
        conn.execute(text(_CHANGES[change].format(i="CAST(:i AS UUID)")), {"i": who.id})
    seen = _seen(eng, who)
    for _ in range(3):
        assert _said(client.get("/orgs", headers=who.header)) == OVER
    assert _seen(eng, who) == seen


def test_a_wrong_secret_does_not_move_the_idle_clock(client, eng) -> None:
    who = _admin(eng)
    seen = _seen(eng, who)
    wrong = {"Authorization": who.header["Authorization"][:-4] + "aaaa"}
    assert _said(client.get("/orgs", headers=wrong)) == OVER
    assert _seen(eng, who) == seen


def test_the_idle_limit_of_the_door_is_the_setting(client, eng, monkeypatch) -> None:
    """A limit of 20 minutes refuses a call after 30 minutes. A limit of 120 minutes
    admits a call after 90 minutes, which is over the default."""
    who = _admin(eng)
    for limit, ago, status in ((20, 30, 401), (120, 90, 200)):
        monkeypatch.setenv("OPERATOR_IDLE_TIMEOUT_MINUTES", str(limit))
        with eng.begin() as conn:
            conn.execute(text(
                "UPDATE operator_session SET last_seen_at = now() - make_interval(mins => :ago) "
                "WHERE operator_id = CAST(:i AS UUID)"), {"i": who.id, "ago": ago})
        assert client.get("/orgs", headers=who.header).status_code == status, limit


def test_the_idle_limit_of_a_new_passkey_is_the_setting(client, eng, monkeypatch) -> None:
    """Route 3 with a limit over the default."""
    who = _admin(eng)
    _give_passkey(eng, who)
    for limit, status in (("80", 401), ("120", 200)):
        monkeypatch.setenv("OPERATOR_IDLE_TIMEOUT_MINUTES", limit)
        with eng.begin() as conn:
            conn.execute(text("UPDATE operator_session SET last_seen_at = "
                              "now() - interval '90 minutes'"))
        answer = client.post("/operators/signin/passkey/register/options", headers=who.header)
        assert answer.status_code == status, (limit, answer.text)


def test_the_removal_of_a_passkey_needs_an_admitted_session(client, eng, monkeypatch) -> None:
    """Route 8 calls the same write after its own lock, and refuses on 0 rows too."""
    who = _admin(eng)
    first, _ = _give_passkey(eng, who), _give_passkey(eng, who)
    touch, calls = store.operator_session_touch, []

    def touch_and_count(conn, session_id, **kw):
        calls.append(session_id)
        if len(calls) == 2:
            store.operator_session_revoke(conn, session_id)
        return touch(conn, session_id, **kw)

    monkeypatch.setattr(store, "operator_session_touch", touch_and_count)
    answer = client.delete(f"/operators/me/passkeys/{first}", headers=who.header)
    assert _said(answer) == NOT_ACCEPTED and len(calls) == 2
    assert _one(eng, "SELECT count(*) FROM operator_passkey WHERE removed_at IS NULL") == 2


# ── The ask of an act ticket ────────────────────────────────────────────────


@pytest.fixture
def org(client, eng):
    """A customer. The tickets go at the end, because a ticket keeps its person."""
    slug = f"admit-{os.urandom(4).hex()}"
    with eng.begin() as conn:
        ensure_deployment(conn, label=BOX)
    made = client.post("/orgs/provision", headers=KEY, json={
        "slug": slug, "name": "N", "owner_email": f"owner@{slug}.example",
        "core_seats": 3, "deployment_label": BOX})
    assert made.status_code == 200, made.text
    yield slug
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM operator_ticket"))


def _ask(client, header, org):
    return client.post("/orgs/tickets", headers=header, json={
        "org_slug": org, "act": "rename", "target": "", "value": "Acme Two"})


def _nothing(conn, who) -> None:
    """The session goes on."""


def _sign_out(conn, who) -> None:
    store.operator_sessions_revoke_all(conn, who.id)


def _deactivate(conn, who) -> None:
    store.operator_set_status(conn, operator_id=who.id, status="deactivated")


def _reset(conn, who) -> None:
    store.operator_window_open(conn, who.id)
    store.operator_passkey_stop_all(conn, who.id, address_hash=None, removed_by=None)


_CUSTOMER = "SELECT 1 FROM organization WHERE slug = :s FOR UPDATE"
_PERSON = "SELECT 1 FROM operator WHERE id = CAST(:i AS UUID) FOR NO KEY UPDATE"


@pytest.mark.parametrize(("lock", "end"), [
    (_CUSTOMER, _nothing), (_CUSTOMER, _sign_out),
    (_PERSON, _nothing), (_PERSON, _sign_out), (_PERSON, _deactivate), (_PERSON, _reset),
], ids=["customer, nothing", "customer, a sign-out", "person, nothing", "person, a sign-out",
        "person, a deactivation", "person, a reset"])
def test_the_ask_of_a_ticket_needs_a_live_session(
    client, eng, org, lock, end,
) -> None:
    """With a live session the ask makes one ticket."""
    who = _admin(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        conn.execute(text(lock), {"s": org, "i": who.id} if lock == _PERSON else {"s": org})
        call = pool.submit(_ask, client, who.header, org)
        _in_the_queue(eng, 1, call)
        assert not call.done(), "the ask did not wait"
        if lock == _CUSTOMER:  # the lock order: the person first
            assert _one(eng, "SELECT 1 FROM operator WHERE id = CAST(:i AS UUID) "
                             "FOR SHARE SKIP LOCKED", i=who.id) is None
        end(conn, who)
        act.commit()
        answer = call.result(30)
    made = 1 if end is _nothing else 0
    assert answer.status_code == (200 if made else 401), answer.text
    if not made:
        assert _said(answer) == OVER
    assert _one(eng, "SELECT count(*) FROM operator_ticket WHERE operator_id = CAST(:i AS UUID)",
                i=who.id) == made
    assert len([r for r in _records(eng) if r["detail"].get("ticket_id")]) == made


def test_the_shared_key_asks_for_a_ticket_with_no_session(client, eng, org) -> None:
    assert _ask(client, KEY, org).status_code == 200
    assert _one(eng, "SELECT count(*) FROM operator_ticket WHERE kind = 'breakglass'") == 1


@pytest.mark.parametrize("askers", [1, 5])
def test_a_ticket_redeems_only_for_a_live_session(client, eng, org, askers) -> None:
    """60 rounds. A redeem needs a live session."""
    with eng.begin() as conn:
        box = mint_deployment_key(conn, deployment_id=ensure_deployment(conn, label=BOX),
                                  capabilities=[DOOR_REDEEM_CAPABILITY])
    box_header, opened = {"Authorization": f"Bearer {box}"}, 0

    def redeem(ticket: str) -> int:
        return client.post("/registry/tickets/redeem", headers=box_header, json={
            "ticket": ticket, "org_slug": org, "act": "rename", "target": "",
            "value": "Acme Two"}).status_code

    live = _ask(client, _admin(eng).header, org).json()["ticket"]
    assert redeem(live) == 200, "a ticket of a live session opens its act"

    who = _admin(eng)
    with ThreadPoolExecutor(askers) as pool:
        for n in range(60):
            header, tickets = _session(eng, who), []

            def ask_until_the_end(header=header, tickets=tickets) -> int:
                while (answer := _ask(client, header, org)).status_code in (200, 503):
                    if answer.status_code == 200:
                        tickets.append(answer.json()["ticket"])
                return answer.status_code

            loops = [pool.submit(ask_until_the_end) for _ in range(askers)]
            while len(tickets) < askers and not any(f.done() for f in loops):
                time.sleep(0.001)
            reset = client.post(f"/operators/{who.id}/passkeys/reset", headers=KEY,
                                json={"reason": "a lost phone"})
            assert reset.status_code == 200, reset.text
            assert {f.result(30) for f in loops} == {401}, n
            opened += any([redeem(t) == 200 for t in tickets])
    assert opened == 0


def _reset_of(client, who):
    return client.post(f"/operators/{who.id}/passkeys/reset", headers=KEY,
                       json={"reason": "a lost phone"})


def _timed(call, *args, **kw) -> tuple[int, float]:
    """The status of one call, and its seconds."""
    start = time.monotonic()
    return call(*args, **kw).status_code, time.monotonic() - start


def test_a_reset_has_a_time_limit(client, eng, org, record_property) -> None:
    """20 rounds of the time limit of a reset."""
    who, times = _admin(eng), []
    with ThreadPoolExecutor(20) as pool:
        for n in range(20):
            asked: list[int] = []

            def ask_until_the_end(header, asked=asked) -> int:
                while (status := _ask(client, header, org).status_code) in (200, 503):
                    asked.append(status)
                return status

            loops = [pool.submit(ask_until_the_end, _session(eng, who)) for _ in range(20)]
            while len(asked) < 20 and not any(f.done() for f in loops):
                time.sleep(0.001)
            status, took = _timed(_reset_of, client, who)
            times.append(took)
            assert status == 200, n
            assert {f.result(30) for f in loops} == {401}, n
    record_property("slowest_reset_ms", round(max(times) * 1000))
    assert max(times) < 10, sorted(times)[-3:]


def test_the_ask_of_a_ticket_has_a_time_limit(client, eng, org, record_property) -> None:
    """A busy customer gives a 503."""
    admin, who, other = _admin(eng), _admin(eng), _admin(eng)
    with ThreadPoolExecutor(3) as pool, eng.connect() as conn:
        act = conn.begin()
        conn.execute(text(_CUSTOMER), {"s": org})
        call = pool.submit(_timed, _ask, client, who.header, org)
        _in_the_queue(eng, 1, call)
        time.sleep(0.5)
        reset = pool.submit(_timed, _reset_of, client, who)
        _in_the_queue(eng, 2, reset)
        ended = pool.submit(_timed, client.patch, f"/operators/{other.id}",
                            headers=admin.header, json={"status": "deactivated"})
        said = {name: f.result(10) for name, f in
                (("ask", call), ("reset", reset), ("deactivation", ended))}
        act.commit()
    for name, (_, took) in said.items():
        record_property(f"{name}_ms", round(took * 1000))
    assert {name: status for name, (status, _) in said.items()} == {
        "ask": 503, "reset": 200, "deactivation": 200}
    assert 1.5 < said["ask"][1] < 8
    assert said["reset"][1] < 8 and said["deactivation"][1] < 8
    assert _one(eng, "SELECT count(*) FROM operator_ticket") == 0


def test_the_time_limit_of_an_ask_ends_with_its_transaction(client, eng, org) -> None:
    """Each connection of the pool has no time limit after an ask, with a 200 and with
    a 503. A later ask waits 3 seconds at the door and gets its ticket."""
    who, engine = _admin(eng), get_engine()
    engine.dispose()

    def limits() -> list[str]:
        held = [engine.connect() for _ in range(engine.pool.checkedin())]
        try:
            return [conn.execute(text("SHOW lock_timeout")).scalar_one() for conn in held]
        finally:
            for conn in held:
                conn.close()

    try:
        with ThreadPoolExecutor(5) as pool:
            asks = [pool.submit(_ask, client, who.header, org) for _ in range(20)]
            assert {f.result(30).status_code for f in asks} == {200}
            assert set(limits()) == {"0"}
            with eng.connect() as conn:
                act = conn.begin()
                conn.execute(text(_CUSTOMER), {"s": org})
                assert _ask(client, who.header, org).status_code == 503
                act.rollback()
            assert set(limits()) == {"0"}
            with eng.connect() as conn:
                act = conn.begin()
                conn.execute(text(_SESSION), {"i": who.id})
                later = pool.submit(_ask, client, who.header, org)
                _in_the_queue(eng, 1, later)
                time.sleep(3)
                assert not later.done(), "the ask did not wait"
                act.rollback()
            assert later.result(30).status_code == 200
    finally:
        engine.dispose()


def test_only_a_busy_lock_answers_503(client, eng, org, monkeypatch) -> None:
    """Another fault of the database stays a fault."""
    who = _admin(eng)

    def fault(conn, *_args, **_kw):
        conn.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(store, "hold_organization", fault)
    with pytest.raises(DBAPIError):
        _ask(client, who.header, org)


# ── Each other credential that a route makes for staff ──────────────────────


@pytest.fixture
def vendor(monkeypatch):
    """A Console that can store a vendor key. No check leaves this machine."""
    monkeypatch.setenv("CUSTOMER_CONSOLE_ENCRYPTION_KEY", "test-encryption-key-not-a-real-one")
    good = key_check.KeyResult(ok=True, status=200, said="", live=None)
    monkeypatch.setattr(key_check, "check", lambda *_a, **_kw: good)
    monkeypatch.setattr(app_hub, "put_router_key", lambda *_a: app_hub.HubAnswer(200, {"ok": True}))


@pytest.fixture
def makers(client, eng, org, vendor):
    """Each route that makes a key: ``name: (lock, call)``."""
    fresh, whole = f"admit-{os.urandom(4).hex()}", f"admit-{os.urandom(4).hex()}"

    def provision(slug: str):
        return lambda header: client.post("/orgs/provision", headers=header, json={
            "slug": slug, "name": "N", "owner_email": f"owner@{slug}.example",
            "core_seats": 3, "deployment_label": BOX})

    assert provision(whole)(KEY).status_code == 200
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM llm_api_key WHERE organization_id = "
                          "(SELECT id FROM organization WHERE slug = :s)"), {"s": whole})
        org_id = str(conn.execute(text("SELECT id FROM organization WHERE slug = :s"),
                                  {"s": org}).scalar_one())
        for table in ("seat_assignment", "org_membership", "llm_api_key"):
            conn.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS UUID)"),
                         {"o": org_id})
        for provider in ("openai", "sarvam.ai"):
            store.provider_credential_insert(
                conn, provider=provider, secret_enc=router.encrypt_secret("a-vendor-key"))
        ensure_deployment(conn, label="aroh")
        store.save_app_connection_settings(
            conn, app="aroh", base_url="https://hub.invalid",
            operator_token_enc=router.encrypt_secret("a-hub-token"), operator_token_last4="oken",
            actor="a test")
    def vendor_row(provider: str):
        return lambda conn: conn.execute(text(
            "SELECT 1 FROM provider_credential WHERE provider = :p AND revoked_at IS NULL "
            "FOR NO KEY UPDATE"), {"p": provider})

    def customer(slug: str):
        return lambda conn: conn.execute(text(_CUSTOMER), {"s": slug})

    def same_provider(provider: str):
        def insert(conn) -> None:
            store.provider_credential_insert(
                conn, provider=provider, secret_enc=router.encrypt_secret("a-vendor-key"))
        return insert

    def post(path: str, body: dict):
        return lambda header: client.post(path, headers=header, json=body)

    yield {
        "a new customer": (
            lambda conn: store.lock_org_provision(conn, slug=fresh), provision(fresh)),
        "a customer with no key": (
            lambda conn: store.lock_org_provision(conn, slug=whole), provision(whole)),
        "the seat of an owner": (
            lambda conn: store.lock_seat_capacity(conn, org_id=org_id, plan_slug="core"),
            provision(org)),
        "a vendor key": (vendor_row("openai"), post(
            "/providers/credentials", {"provider": "openai", "secret": "a-newer-key-of-this-vendor"})),
        "a checked vendor key": (vendor_row("openai"), post(
            "/catalog/providers/openai/connect", {"secret": "a-newer-key-of-this-vendor"})),
        "a moved vendor key": (vendor_row("sarvam.ai"), post(
            "/catalog/health/fix-key", {"provider": "sarvam.ai"})),
        "the key of an app box": (lambda conn: conn.execute(text(
            "SELECT 1 FROM deployment WHERE label = 'aroh' FOR NO KEY UPDATE")), post(
            "/apps/connection/connect", {"app": "aroh", "confirm": "aroh"})),
        "a customer key": (customer(org), post("/keys", {"org_slug": org, "label": "admit"})),
        "a discount code of a customer": (customer(org), post("/discounts", {
            "label": "admit", "kind": "percent", "percent_bp": 100, "org_slug": org})),
        "the vendor key of a customer": (customer(org), post("/providers/credentials", {
            "provider": "openai", "secret": "a-newer-key-of-this-vendor", "org_slug": org})),
        "the first key of a vendor": (same_provider("groq"), post("/providers/credentials", {
            "provider": "groq", "secret": "a-newer-key-of-this-vendor"})),
        "a key moved to a free name": (same_provider("sarvam"), post(
            "/catalog/health/fix-key", {"provider": "sarvam.ai"})),
        "the missing key of a customer": (customer(whole), provision(whole)),
    }
    with eng.begin() as conn:
        for table in ("provider_credential", "app_connection"):
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("UPDATE deployment SET app = NULL WHERE label = 'aroh'"))


def _credentials(eng) -> int:
    return _one(eng, "SELECT (SELECT count(*) FROM llm_api_key) + "
                     "(SELECT count(*) FROM provider_credential) + "
                     "(SELECT count(*) FROM deployment_key) + "
                     "(SELECT count(*) FROM discount_code)")


@pytest.mark.parametrize("live", [True, False], ids=["live", "over"])
@pytest.mark.parametrize("name", ["a new customer", "a customer with no key",
                                  "the seat of an owner", "a vendor key",
                                  "a checked vendor key", "a moved vendor key",
                                  "the key of an app box", "a customer key",
                                  "a discount code of a customer",
                                  "the vendor key of a customer",
                                  "the first key of a vendor", "a key moved to a free name",
                                  "the missing key of a customer"])
def test_a_credential_for_staff_needs_a_live_session(client, eng, makers, name, live) -> None:
    lock, make = makers[name]
    who = _admin(eng)
    before = _credentials(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        lock(conn)
        call = pool.submit(make, who.header)
        _in_the_queue(eng, 1, call)
        assert not call.done(), call.result().text
        if not live:
            with eng.begin() as other:
                _sign_out(other, who)
        act.rollback()
        answer = call.result(30)
    assert answer.status_code == (200 if live else 401), answer.text
    assert live or _said(answer) == OVER
    assert _credentials(eng) == before + live


@pytest.mark.parametrize("live", [True, False], ids=["live", "over"])
def test_the_settings_of_an_app_need_a_live_session(client, eng, makers, live) -> None:
    def row():
        with eng.begin() as conn:
            return dict(conn.execute(text(
                "SELECT * FROM app_connection WHERE app = 'aroh'")).mappings().one())

    who, before = _admin(eng), row()
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        conn.execute(text("SELECT 1 FROM app_connection WHERE app = 'aroh' FOR NO KEY UPDATE"))
        call = pool.submit(client.post, "/apps/connection/settings", headers=who.header, json={
            "app": "aroh", "base_url": "https://hub-two.invalid",
            "operator_token": "a-newer-hub-token"})
        _in_the_queue(eng, 1, call)
        assert not call.done(), call.result().text
        if not live:
            with eng.begin() as other:
                _sign_out(other, who)
        act.rollback()
        answer = call.result(30)
    if live:
        assert answer.status_code == 200, answer.text
        assert row()["base_url"] == "https://hub-two.invalid"
        assert row()["operator_token_enc"] != before["operator_token_enc"]
    else:
        assert _said(answer) == OVER and row() == before
    assert len(_records(eng, "app.connection.settings")) == live


# ── The elevation window ────────────────────────────────────────────────────


@pytest.mark.parametrize("end", [_nothing, _sign_out, _deactivate, _reset],
                         ids=["nothing", "a sign-out", "a deactivation", "a reset"])
def test_an_elevation_window_needs_a_live_session(client, eng, monkeypatch, end) -> None:
    """With a live session the call opens one window, and writes one record."""
    monkeypatch.setenv("OPERATOR_ELEVATION_REQUIRED", "true")
    who = _admin(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        # The new row names its person, so its write waits for this lock.
        conn.execute(text("SELECT 1 FROM operator WHERE id = CAST(:i AS UUID) FOR UPDATE"),
                     {"i": who.id})
        call = pool.submit(client.post, "/operators/elevate", headers=who.header,
                           json={"reason": "a planned change of one customer"})
        _in_the_queue(eng, 1, call)
        assert not call.done(), call.result().text
        end(conn, who)
        act.commit()
        answer = call.result(30)
    made = 1 if end is _nothing else 0
    assert answer.status_code == (200 if made else 401), answer.text
    assert made or _said(answer) == OVER
    assert _one(eng, "SELECT count(*) FROM operator_elevation "
                     "WHERE operator_id = CAST(:i AS UUID)", i=who.id) == made
    assert len(_records(eng, "operator.elevate")) == made
    # A refusal of a route writes one record, and a refusal of the door writes none.
    assert len(_records(eng, "refused")) == 1 - made
    if made:
        window = client.get("/operators/elevate", headers=who.header).json()
        assert window["required"] is True and window["elevated"] is True


def test_ci_runs_this_suite() -> None:
    assert "tests/unit/test_operator_session_admit_r8.py" in r8_lists.must_run()
