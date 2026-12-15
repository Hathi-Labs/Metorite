"""The operator seat door, ``POST /billing/seats`` (task 6348), on R8.

**The cause, pinned.** Ishaan seated ``akram@`` on an Aroh company on
2026-12-15. The door answered 200 and wrote a Core ``seat_assignment`` for a
freshly minted identity, and NO membership: no ``org_membership`` on the
Console, and nothing on the tenant plane. "25 seats, 2 in use" with one
member listed is that seat. The app reads the tenant plane, so the person
still saw the no-company screen. The operator console now adds the
membership itself (``api/operator/seats/route.ts``). This suite pins what the
Console door does and does not do, so that the console's order holds:

* the door writes a seat and never a membership (the cause, kept on purpose);
* its answer says whether this call took the seat (``seat``), so the console
  gives back only a seat that it took;
* a repeat consumes nothing and writes no second audit row;
* at the cap it answers 409 with the buy-more payload, and writes nothing.

Run::

    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5433/cc_platform
    uv run pytest tests/unit/test_customer_console_operator_seat_6348.py
"""
from __future__ import annotations

import os
import uuid

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=("CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
            "A skip here is not a pass; CI must set it."),
)


@pytest.fixture(scope="module", autouse=True)
def _schema():
    if not _URL:
        return
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    from customer_console.main import app
    return TestClient(app)


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def org(client, db):
    """A company with 2 Core seats. The founder takes one at provision."""
    with db.begin() as c:
        ensure_deployment(c)
    slug = f"seat6348-{uuid.uuid4().hex[:8]}"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "Shaurrya", "owner_email": f"mahesh@{slug}.test",
        "core_seats": 2, "deployment_label": DEFAULT_DEPLOYMENT_LABEL})
    assert r.status_code == 200, r.text
    return slug


def _seat(client, slug, email):
    return client.post("/billing/seats", headers=OP, json={
        "org_slug": slug, "plan_slug": "core", "email": email})


def _count(db, sql: str, slug: str, email: str | None = None) -> int:
    with db.connect() as c:
        return int(c.execute(text(sql), {"s": slug, "e": email}).scalar_one())


_LIVE_SEATS = (
    "SELECT count(*) FROM seat_assignment sa JOIN organization o ON o.id = sa.organization_id "
    "WHERE o.slug = :s AND sa.plan_slug = 'core' AND sa.released_at IS NULL")
_MEMBERSHIP = (
    "SELECT count(*) FROM org_membership m JOIN organization o ON o.id = m.organization_id "
    "JOIN user_identity ui ON ui.id = m.user_identity_id WHERE o.slug = :s AND ui.email = :e")
_AUDIT = (
    "SELECT count(*) FROM control_audit a JOIN organization o ON o.id = a.organization_id "
    "WHERE o.slug = :s AND a.action = 'seat.assign'")


def test_the_cause_a_seat_is_not_a_membership(client, db, org):
    """The 2026-12-15 report, reproduced: 200, a seat, and no membership."""
    akram = f"akram@{org}.test"
    before = _count(db, _LIVE_SEATS, org)
    r = _seat(client, org, akram)
    assert r.status_code == 200, r.text
    assert _count(db, _LIVE_SEATS, org) == before + 1
    assert _count(db, _MEMBERSHIP, org, akram) == 0, (
        "the seat door now writes a membership: the operator console's "
        "registry step (api/operator/seats/route.ts) is then a second writer"
    )


def test_the_answer_says_whether_this_call_took_the_seat(client, db, org):
    akram = f"akram@{org}.test"
    first = _seat(client, org, akram)
    assert first.json()["seat"] == "allocated"
    audits = _count(db, _AUDIT, org)
    seats = _count(db, _LIVE_SEATS, org)

    again = _seat(client, org, akram)
    assert again.status_code == 200, again.text
    assert again.json()["seat"] == "already_held"
    assert _count(db, _LIVE_SEATS, org) == seats, "a repeat consumed a seat"
    assert _count(db, _AUDIT, org) == audits, "a repeat wrote a second audit row"


def test_at_the_cap_it_refuses_and_writes_nothing(client, db, org):
    # Fill every seat that the founder left free.
    while _count(db, _LIVE_SEATS, org) < 2:
        n = _count(db, _LIVE_SEATS, org)
        assert _seat(client, org, f"p{n}@{org}.test").status_code == 200
    seats = _count(db, _LIVE_SEATS, org)

    r = _seat(client, org, f"c@{org}.test")
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["reason"] == "seat_cap_exceeded"
    assert detail["buy_more"]["purchased"] == 2
    assert _count(db, _LIVE_SEATS, org) == seats
    # A person who already holds a seat is still a 200 at the cap.
    assert _seat(client, org, f"p{seats - 1}@{org}.test").json()["seat"] == "already_held"


def test_the_registry_door_adds_the_operator_named_member(client, db, org):
    """Step 3 of the console route: the operator arm of ``/registry/members``
    writes an ``invited`` membership and no seat, and a repeat is a 200."""
    akram = f"akram@{org}.test"
    seats = _count(db, _LIVE_SEATS, org)
    r = client.post("/registry/members", headers=OP,
                    json={"org_slug": org, "member_email": akram})
    assert r.status_code == 200, r.text
    assert r.json() == {"created": True, "status": "invited"}
    assert _count(db, _MEMBERSHIP, org, akram) == 1
    assert _count(db, _LIVE_SEATS, org) == seats
    again = client.post("/registry/members", headers=OP,
                        json={"org_slug": org, "member_email": akram})
    assert again.json()["created"] is False
