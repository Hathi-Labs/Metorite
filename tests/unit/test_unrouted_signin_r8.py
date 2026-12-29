"""Task 711 (H-176): a sign-in that found no customer shows to the operator.

Spec: ``project-docs/specs/operator_console_redesign.md`` section 6.1 (OPC-6),
the points 1 to 11 · migration ``054_unrouted_signin.sql``.

⚠️ **R8.** Each subject is a join over the placement and the membership, a lock,
or a DELETE. A fake agrees with any of them.

Another suite can use the same database, so each assertion names its own address,
and a sweep with a small cap runs in a transaction that rolls back.
"""
from __future__ import annotations

import logging
import os
import time
import uuid

import pytest

pytest.importorskip("fastapi")

from customer_console.auth import RESOLVE_CAPABILITY
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}
FLAG = "CUSTOMER_CONSOLE_RECORD_UNROUTED_SIGNINS"
BOX, OTHER_BOX = "unrouted-suite-box", "unrouted-suite-other-box"


@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
        # The ladder has no ledger: each deploy replays each file.
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.setenv(FLAG, "1")
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def box(db):
    """Per TEST: a sibling suite empties `deployment`."""
    with db.begin() as c:
        ensure_deployment(c, label=OTHER_BOX)
        return ensure_deployment(c, label=BOX)


@pytest.fixture
def app_box(db):
    """The box that serves Aroh: the one that exists, else one of this suite."""
    with db.begin() as c:
        row = c.execute(text("SELECT id FROM deployment WHERE app = 'aroh'")).first()
        if row is not None:
            return str(row[0])
        dep = ensure_deployment(c, label="unrouted-suite-aroh-box")
        c.execute(text("UPDATE deployment SET app = 'aroh' WHERE id = :d"), {"d": dep})
        return dep


def _key(db, dep: str) -> dict[str, str]:
    with db.begin() as c:
        made = mint_deployment_key(c, deployment_id=dep, capabilities=[RESOLVE_CAPABILITY])
    return {"Authorization": f"Bearer {made}"}


@pytest.fixture
def key(db, box):
    return _key(db, box)


def _stranger() -> str:
    return f"stranger-{uuid.uuid4().hex[:10]}@nowhere.example"


def _resolve(client, key, email: str):
    return client.post("/registry/resolve", headers=key, json={"email": email})


def _row(db, email: str):
    with db.begin() as c:
        return c.execute(
            text("SELECT attempts, first_seen_at, last_seen_at, CAST(email AS text) AS email "
                 "FROM unrouted_signin WHERE email = CAST(:e AS citext)"),
            {"e": email},
        ).mappings().first()


def _listed(client, email: str) -> dict | None:
    r = client.get("/signins/unrouted", headers=OP)
    assert r.status_code == 200, r.text
    return next((s for s in r.json()["signins"] if s["email"] == email), None)


def _org(client, *, box: str = BOX) -> dict:
    slug = f"unr-{uuid.uuid4().hex[:8]}"
    owner = f"owner@{slug}.example"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": owner, "core_seats": 2,
        "deployment_label": box})
    assert r.status_code == 200, r.text
    return {"id": r.json()["organization_id"], "slug": slug, "owner": owner}


def _age(db, email: str, days: int) -> None:
    with db.begin() as c:
        c.execute(text("UPDATE unrouted_signin SET first_seen_at = now() - make_interval(days => :d) "
                       "WHERE email = :e"), {"d": days, "e": email})


def _sweep(db) -> None:
    from customer_console import store
    with db.begin() as c:
        store.unrouted_signin_sweep(c)


# ── Point 1: the record ──────────────────────────────────────────────────────

def test_a_sign_in_that_finds_no_customer_makes_one_row_and_counts(client, db, key):
    email = _stranger()
    r = _resolve(client, key, email)
    assert (r.status_code, r.json()) == (200, {"organizations": []})
    first = _row(db, email)
    assert first["attempts"] == 1

    assert _resolve(client, key, email.upper()).status_code == 200
    again = _row(db, email)
    assert (again["attempts"], again["first_seen_at"]) == (2, first["first_seen_at"])
    assert again["last_seen_at"] > first["last_seen_at"]

    seen = _listed(client, email)
    assert (seen["box"], seen["attempts"]) == (BOX, 2)
    assert set(seen) == {"email", "box", "first_seen_at", "last_seen_at", "attempts"}


def test_an_app_box_records_too(client, db, app_box):
    email = _stranger()
    r = _resolve(client, _key(db, app_box), email)
    assert r.json() == {"organizations": [], "app": "aroh"}
    assert _row(db, email)["attempts"] == 1


# ── Points 2 and 3: the answer never changes ─────────────────────────────────

def test_the_answer_is_the_same_bytes_in_each_case(client, db, key, monkeypatch):
    email = _stranger()
    want = _resolve(client, key, email).content

    monkeypatch.delenv(FLAG)
    off = _stranger()
    assert _resolve(client, key, off).content == want
    assert _row(db, off) is None, "the flag is off, and a row came"

    # Another connection holds the row. The person waits less than a second.
    monkeypatch.setenv(FLAG, "1")
    with db.begin() as held:
        held.execute(text("SELECT 1 FROM unrouted_signin WHERE email = :e FOR UPDATE"),
                     {"e": email})
        at = time.monotonic()
        r = _resolve(client, key, email)
        assert (r.status_code, r.content) == (200, want)
        assert time.monotonic() - at < 1
    assert _row(db, email)["attempts"] == 1


def test_a_write_that_fails_changes_nothing_and_logs_no_address(client, key, monkeypatch, caplog):
    """The statement fails in Postgres, as it does with no table."""
    from customer_console import store

    def broken(conn, *, deployment_id, email):
        conn.execute(text("INSERT INTO no_such_table VALUES (:e)"), {"e": email})

    want = _resolve(client, key, _stranger()).content
    monkeypatch.setattr(store, "unrouted_signin_note", broken)
    email = _stranger()
    with caplog.at_level(logging.DEBUG, logger="customer_console"):
        r = _resolve(client, key, email)
    assert (r.status_code, r.content) == (200, want)
    assert "signin.unrouted_not_recorded error=ProgrammingError" in caplog.text
    assert email not in caplog.text


@pytest.mark.parametrize("email", ["", "no-at-sign", "a" * 320 + "@x.example"])
def test_a_text_that_is_no_address_makes_no_row(client, db, key, email):
    assert _resolve(client, key, email).json() == {"organizations": []}
    assert _row(db, email) is None


# ── Point 4: who is not in the list ──────────────────────────────────────────

def test_a_person_that_matched_a_customer_makes_no_row(client, db, key, app_box):
    org = _org(client)
    assert _resolve(client, key, org["owner"]).json()["organizations"]
    assert _row(db, org["owner"]) is None

    # A closed company answers 403.
    with db.begin() as c:
        c.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"),
                  {"o": org["id"]})
    assert _resolve(client, key, org["owner"]).status_code == 403
    assert _row(db, org["owner"]) is None

    # The staff arm resolves a named company. It is no sign-in.
    who = _stranger()
    client.post("/registry/resolve", headers=OP, json={"email": who, "org_slug": "no-such-org"})
    assert _row(db, who) is None


@pytest.mark.parametrize("why", ["removed", "suspended", "app off"])
def test_an_app_box_makes_no_row_for_a_member_that_it_hides(client, db, app_box, why):
    org = _org(client)
    r = client.post("/orgs/apps", headers=OP, json={
        "org_slug": org["slug"], "app": "aroh", "enabled": why != "app off",
        "seats": 1, "reason": "test"})
    assert r.status_code == 200, r.text
    if why != "app off":
        with db.begin() as c:
            c.execute(text("UPDATE org_membership SET status = :s WHERE organization_id = :o"),
                      {"s": why, "o": org["id"]})
    assert _resolve(client, _key(db, app_box), org["owner"]).json()["organizations"] == []
    assert _row(db, org["owner"]) is None


# ── Point 5: who leaves the list, and who stays ──────────────────────────────

def test_the_list_hides_a_person_who_got_a_company_on_that_box(client, db, key):
    org = _org(client, box=OTHER_BOX)
    owner = org["owner"]
    # The company is on another box. That is a true failed sign-in.
    assert _resolve(client, key, owner).json() == {"organizations": []}
    assert _listed(client, owner) is not None
    _sweep(db)
    assert _listed(client, owner) is not None

    with db.begin() as c:
        c.execute(text("DELETE FROM org_placement WHERE organization_id = :o"), {"o": org["id"]})
    assert _listed(client, owner) is not None, "no placement is a failed sign-in too"

    with db.begin() as c:
        c.execute(text("INSERT INTO org_placement (organization_id, deployment_id) "
                       "SELECT :o, id FROM deployment WHERE label = :b"),
                  {"o": org["id"], "b": BOX})
    assert _row(db, owner) is not None
    assert _listed(client, owner) is None
    _sweep(db)
    assert _row(db, owner) is None, "the sweep keeps the address of a customer"


# ── Points 6 and 7: the storage time ─────────────────────────────────────────

def test_a_row_lives_fourteen_days(client, db, key, monkeypatch):
    old, fresh = _stranger(), _stranger()
    for email in (old, fresh):
        _resolve(client, key, email)
    _age(db, old, 14)
    _age(db, fresh, 13)
    assert _listed(client, old) is None, "the list shows a row that is too old"

    # The sweep of the process, with the flag off.
    monkeypatch.delenv(FLAG)
    from customer_console import main
    main._sweep_unrouted_once()
    assert _row(db, old) is None
    assert _row(db, fresh) is not None


def test_a_person_who_keeps_trying_does_not_stay(client, db, key):
    """The storage time counts from the first try, and not from the last one."""
    email = _stranger()
    _resolve(client, key, email)
    _age(db, email, 13)
    _resolve(client, key, email)
    assert _row(db, email)["attempts"] == 2
    _age(db, email, 14)
    assert _listed(client, email) is None
    # The sweep is an hour behind: a new try starts a new row, with a new time.
    _resolve(client, key, email)
    assert _listed(client, email)["attempts"] == 1
    _age(db, email, 14)
    _sweep(db)
    assert _row(db, email) is None


def test_the_purge_of_a_company_takes_the_address_of_each_member(client, db, key):
    org = _org(client, box=OTHER_BOX)
    _resolve(client, key, org["owner"])
    other = _stranger()
    _resolve(client, key, other)
    with db.begin() as c:
        c.execute(text("UPDATE organization SET status = 'deleted' WHERE id = :o"),
                  {"o": org["id"]})
    r = client.post("/orgs/purge", headers=OP, json={
        "org_slug": org["slug"], "confirm": org["slug"], "reason": "test"})
    assert r.status_code == 200, r.text
    assert r.json()["deleted"]["unrouted_signin"] == 1
    assert _row(db, org["owner"]) is None and _row(db, other) is not None


def test_a_company_placed_on_an_app_box_with_no_app_makes_a_row(client, db, app_box):
    """The app box never reads the placement, so this person cannot sign in."""
    with db.begin() as c:
        label = c.execute(text("SELECT label FROM deployment WHERE id = :d"), {"d": app_box}).scalar_one()
    org = _org(client, box=label)
    assert _resolve(client, _key(db, app_box), org["owner"]).json()["organizations"] == []
    assert _listed(client, org["owner"])["box"] == label


@pytest.mark.parametrize("wrong", ["box", "app"])
def test_an_app_on_another_box_or_another_app_makes_a_row(client, db, app_box, wrong):
    """The app box reads `org_app` by its own id AND its own app."""
    org = _org(client, box=OTHER_BOX)
    with db.begin() as c:
        c.execute(
            text("INSERT INTO org_app (organization_id, app, deployment_id) VALUES (:o, :a, "
                 "CASE WHEN :other THEN (SELECT id FROM deployment WHERE label = :l) "
                 "ELSE CAST(:d AS uuid) END)"),
            {"o": org["id"], "a": "aroh" if wrong == "box" else "core",
             "other": wrong == "box", "l": OTHER_BOX, "d": app_box})
    assert _resolve(client, _key(db, app_box), org["owner"]).json()["organizations"] == []
    assert _listed(client, org["owner"]) is not None


def test_the_cap_is_for_each_box(client, db, key):
    from customer_console import store

    mine, noise = _stranger(), [_stranger(), _stranger()]
    _resolve(client, key, mine)
    with db.connect() as conn:
        conn.execute(text("INSERT INTO unrouted_signin (deployment_id, email, last_seen_at) "
                          "SELECT id, e, now() + interval '1 day' FROM deployment, "
                          "unnest(CAST(:e AS text[])) e WHERE label = :b"),
                     {"e": noise, "b": OTHER_BOX})
        conn.execute(text("UPDATE unrouted_signin SET last_seen_at = now() + interval '1 hour' "
                          "WHERE email = :e"), {"e": mine})
        store.unrouted_signin_sweep(conn, max_rows=1)
        left = set(conn.execute(text("SELECT CAST(email AS text) FROM unrouted_signin")).scalars())
        conn.rollback()
    assert mine in left and len(left & set(noise)) == 1


def test_the_list_says_when_more_rows_exist(client, db, key, monkeypatch):
    from customer_console import main

    for _ in range(3):
        _resolve(client, key, _stranger())
    monkeypatch.setattr(main, "_UNROUTED_LIST_MAX", 2)
    body = client.get("/signins/unrouted", headers=OP).json()
    assert (body["truncated"], len(body["signins"])) == (True, 2)
    # The slot of another run can hold many rows, so the limit is far above them.
    monkeypatch.setattr(main, "_UNROUTED_LIST_MAX", 100_000)
    assert client.get("/signins/unrouted", headers=OP).json()["truncated"] is False


def test_the_sweep_keeps_the_newest_rows_up_to_the_cap(client, db, key):
    from customer_console import store

    old, new = _stranger(), _stranger()
    _resolve(client, key, old)
    _resolve(client, key, new)
    conn = db.connect()
    try:
        # Newer than each other row, so a cap of 1 keeps this one only.
        conn.execute(text("UPDATE unrouted_signin SET last_seen_at = now() + interval '1 day' "
                          "WHERE email = :e"), {"e": new})
        store.unrouted_signin_sweep(conn, max_rows=1)
        left = conn.execute(text("SELECT CAST(email AS text) FROM unrouted_signin")).scalars().all()
        assert new in left and old not in left
    finally:
        conn.rollback()
        conn.close()


def test_the_process_starts_the_sweeper_with_the_flag_off(monkeypatch):
    import asyncio

    from customer_console import main

    monkeypatch.delenv(FLAG, raising=False)
    ran = asyncio.Event()

    async def seen():
        ran.set()
        await asyncio.sleep(60)

    async def quiet(*_):
        await asyncio.sleep(60)

    monkeypatch.setattr(main, "_unrouted_sweeper", seen)
    for other in ("_hold_sweeper", "_tier_change_sweeper", "_provider_watch", "_feed_autosync"):
        monkeypatch.setattr(main, other, quiet)

    async def walk():
        async with main._lifespan(main.app):
            await asyncio.wait_for(ran.wait(), 5)

    asyncio.run(walk())


def test_the_sweeper_sweeps_each_hour_and_outlives_an_error(client, db, key, monkeypatch):
    """The 14 days hold only while this loop runs."""
    import asyncio

    from customer_console import main, store

    assert (store.UNROUTED_SIGNIN_DAYS, store.UNROUTED_SIGNIN_MAX_ROWS,
            main.UNROUTED_SWEEP_EVERY_SECONDS) == (14, 10_000, 3600)
    email = _stranger()
    _resolve(client, key, email)
    _age(db, email, 14)
    real, calls = main._sweep_unrouted_once, []

    def once():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the database is away")
        return real()

    monkeypatch.setattr(main, "_sweep_unrouted_once", once)
    monkeypatch.setattr(main, "UNROUTED_SWEEP_EVERY_SECONDS", 0.01)

    async def walk():
        loop = asyncio.create_task(main._unrouted_sweeper())
        for _ in range(500):
            if len(calls) > 2:
                break
            await asyncio.sleep(0.01)
        loop.cancel()

    asyncio.run(walk())
    assert len(calls) > 2 and _row(db, email) is None


# ── Point 8: the route ───────────────────────────────────────────────────────

def test_the_list_is_newest_first_and_says_if_it_records(client, db, key, monkeypatch):
    first, second = _stranger(), _stranger()
    _resolve(client, key, first)
    _resolve(client, key, second)
    body = client.get("/signins/unrouted", headers=OP).json()
    assert body["recording"] is True and len(body["signins"]) <= 200
    mails = [s["email"] for s in body["signins"]]
    assert mails.index(second) < mails.index(first)

    monkeypatch.delenv(FLAG)
    assert client.get("/signins/unrouted", headers=OP).json()["recording"] is False


def test_a_box_or_a_caller_with_no_key_reads_nothing(client, key):
    assert client.get("/signins/unrouted", headers=key).status_code in (401, 403)
    assert client.get("/signins/unrouted").status_code == 401


def test_each_staff_role_reads_it():
    from customer_console import operator_roles

    assert operator_roles.rule_for("GET", "/signins/unrouted").min_role == operator_roles.VIEWER


def test_this_suite_is_on_the_must_run_list():
    """A run with no database SKIPS this suite, and it reads green."""
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_unrouted_signin_r8.py" in r8_lists.must_run()
