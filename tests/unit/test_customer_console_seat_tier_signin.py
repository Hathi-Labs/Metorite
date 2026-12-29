"""PLN-2 — counts and the hard cap per seat tier, and the tier of a sign-in (task 1281).

Spec: ``project-docs/specs/seat_plans.md`` §5 and §11.2 · migration
``043_membership_seat_tier.sql``.

⚠️ **R8.** The subjects are a foreign key, an advisory lock, a conflict arm and
real sign-ins over HTTP. This suite skips LOUDLY without a server.
``tests/fences.json`` names it in the must-run list of CI.
"""
from __future__ import annotations

import os
import threading
import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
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

_TOKEN = "test-operator-token"
_OP = {"Authorization": f"Bearer {_TOKEN}"}


@pytest.fixture(scope="module")
def eng():
    engine = create_engine(_URL, future=True)
    with engine.begin() as conn:
        apply_ladder(conn)
    yield engine
    engine.dispose()


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", _TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    from customer_console.main import app
    return TestClient(app)


class Org:
    """One org on its own box, with a key that signs people in."""

    def __init__(self, client, eng, *, core: int = 3, pro: int = 0) -> None:
        from customer_console import store

        self.client, self.eng, self.store = client, eng, store
        self.slug = f"pln2-{uuid.uuid4().hex[:8]}"
        with eng.begin() as conn:
            ensure_deployment(conn)
        r = client.post("/orgs/provision", headers=_OP, json={
            "slug": self.slug, "name": "N", "owner_email": f"owner@{self.slug}.example",
            "core_seats": core, "deployment_label": DEFAULT_DEPLOYMENT_LABEL})
        assert r.status_code == 200, r.text
        self.id = r.json()["organization_id"]
        with eng.begin() as conn:
            dep = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                               {"l": DEFAULT_DEPLOYMENT_LABEL}).scalar_one()
            self.key = mint_deployment_key(conn, deployment_id=str(dep))
            if pro:
                store.grant_seats(conn, org_id=self.id, plan_slug="pro", quantity=pro,
                                  reason="test")

    def invite(self, tier: str | None = None, *, email: str | None = None) -> str:
        email = email or f"m-{uuid.uuid4().hex[:8]}@{self.slug}.example"
        with self.eng.begin() as conn:
            who = self.store.ensure_identity(conn, email=email)
            self.store.add_invited_member(
                conn, org_id=self.id, identity_id=who, seat_tier=tier)
        return email

    def sign_in(self, email: str):
        return self.client.post(
            "/registry/resolve", headers={"Authorization": f"Bearer {self.key}"},
            json={"email": email})

    def seats(self, email: str) -> list[tuple[str, str]]:
        with self.eng.connect() as conn:
            return [tuple(r) for r in conn.execute(text(
                "SELECT s.plan_slug, s.source FROM seat_assignment s "
                "JOIN user_identity u ON u.id = s.user_identity_id "
                "WHERE s.organization_id = :o AND u.email = :e AND s.released_at IS NULL"),
                {"o": self.id, "e": email})]

    def membership(self, email: str) -> tuple[str, str | None]:
        with self.eng.connect() as conn:
            return tuple(conn.execute(text(
                "SELECT m.status, m.seat_tier FROM org_membership m "
                "JOIN user_identity u ON u.id = m.user_identity_id "
                "WHERE m.organization_id = :o AND u.email = :e"),
                {"o": self.id, "e": email}).one())

    def grid(self) -> dict[str, dict]:
        r = self.client.get(f"/billing/summary?org_slug={self.slug}", headers=_OP)
        assert r.status_code == 200, r.text
        return {p["plan_slug"]: p for p in r.json()["seats"]}


@pytest.fixture
def make_org(client, eng):
    return lambda **kw: Org(client, eng, **kw)


# ── The tier of a first sign-in ─────────────────────────────────────────────


def test_the_first_sign_in_takes_the_tier_that_the_invite_named(make_org):
    org = make_org(pro=1)
    email = org.invite("pro")
    r = org.sign_in(email)
    assert r.status_code == 200, r.text
    assert r.json()["organizations"][0]["seat"] == "allocated"
    assert org.seats(email) == [("pro", "plan")]


def test_no_named_tier_takes_core_even_when_a_higher_tier_is_free(make_org):
    org = make_org(pro=2)
    email = org.invite()
    assert org.sign_in(email).status_code == 200
    assert org.seats(email) == [("core", "core")]


def test_a_full_tier_refuses_and_names_itself_while_core_has_free_seats(make_org):
    org = make_org(core=5, pro=1)
    assert org.sign_in(org.invite("pro")).status_code == 200
    late = org.invite("pro")
    r = org.sign_in(late)
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["reason"] == "seat_cap_exceeded"
    more = detail["buy_more"]
    assert (more["plan_slug"], more["plan_name"]) == ("pro", "Pro")
    assert (more["purchased"], more["assigned"]) == (1, 1)
    # Not sold yet, so it quotes no price.
    assert more["price_inr"] is None
    # Refused means refused: no seat of any tier, and still invited.
    assert org.seats(late) == []
    assert org.membership(late)[0] == "invited"


def test_a_full_core_pool_refuses_while_pro_has_free_seats(make_org):
    """A sign-in never takes a higher tier than the member's own."""
    org = make_org(core=1, pro=3)
    first, late = org.invite(), org.invite()
    # The owner may hold no seat yet, so fill the one Core seat first.
    org.sign_in(first)
    r = org.sign_in(late)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["buy_more"]["plan_name"] == "Standard"
    assert org.seats(late) == []


def test_five_sign_ins_of_a_pro_member_burn_one_seat(make_org):
    org = make_org(pro=2)
    email = org.invite("pro")
    said = [org.sign_in(email).json()["organizations"][0]["seat"] for _ in range(5)]
    assert said == ["allocated"] + ["already_held"] * 4
    assert org.grid()["pro"]["assigned"] == 1


def test_two_sign_ins_race_for_the_last_pro_seat(make_org):
    org = make_org(pro=1)
    people = [org.invite("pro"), org.invite("pro")]
    gate, codes = threading.Barrier(2), []

    def go(email: str) -> None:
        gate.wait(timeout=10)
        codes.append(org.sign_in(email).status_code)

    threads = [threading.Thread(target=go, args=(p,), daemon=True) for p in people]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(codes) == [200, 409]
    assert org.grid()["pro"]["assigned"] == 1
    assert org.grid()["pro"]["oversubscribed"] is False


def test_a_sign_in_waits_for_the_seat_that_another_one_takes(make_org, eng):
    """The race with a fixed order, so a missing lock always turns this red."""
    from customer_console import store

    org = make_org(pro=1)
    first, second = org.invite("pro"), org.invite("pro")
    codes: list[int] = []
    with eng.connect() as conn:
        trans = conn.begin()
        store.lock_seat_capacity(conn, org_id=org.id, plan_slug="pro")
        who = store.ensure_identity(conn, email=first)
        assert store.try_assign_seat(conn, org_id=org.id, plan_slug="pro", identity_id=who)
        t = threading.Thread(
            target=lambda: codes.append(org.sign_in(second).status_code), daemon=True)
        t.start()
        t.join(timeout=1.5)
        waited = t.is_alive()
        trans.commit()
    t.join(timeout=30)
    assert waited, "the sign-in did not wait for the lock of its tier"
    assert codes == [409]


def test_each_seat_door_names_the_full_tier(client, make_org, eng):
    from customer_console.auth import SEAT_ADMIN_CAPABILITY

    org = make_org(pro=1)
    org.sign_in(org.invite("pro"))
    late = org.invite()
    owner = f"owner@{org.slug}.example"
    with eng.begin() as conn:
        dep = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                           {"l": DEFAULT_DEPLOYMENT_LABEL}).scalar_one()
        key = mint_deployment_key(
            conn, deployment_id=str(dep), capabilities=[SEAT_ADMIN_CAPABILITY])
    operator = client.post("/billing/seats", headers=_OP, json={
        "org_slug": org.slug, "email": late, "plan_slug": "pro"})
    admin = client.post("/registry/seats", headers={"Authorization": f"Bearer {key}"}, json={
        "member_email": late, "plan_slug": "pro", "actor_email": owner})
    for r in (operator, admin):
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["buy_more"]["plan_name"] == "Pro"


def test_a_member_of_two_orgs_reads_a_pro_seat_as_held(make_org, eng):
    """Two orgs allocate nothing. The answer still says which seat is held."""
    from customer_console import store

    one, two = make_org(pro=1), make_org()
    email = one.invite("pro")
    assert one.sign_in(email).status_code == 200
    two.invite(email=email)
    # An invitation is no second organization (task 7052). So the person joins.
    with eng.begin() as conn:
        assert store.activate_invited_member(
            conn, org_id=two.id, identity_id=store.ensure_identity(conn, email=email))
    r = one.sign_in(email)
    assert r.status_code == 200, r.text
    said = {o["slug"]: o["seat"] for o in r.json()["organizations"]}
    assert said == {one.slug: "already_held", two.slug: "not_allocated"}


# ── The stored tier ─────────────────────────────────────────────────────────


def test_a_reinvite_after_a_removal_drops_the_old_tier(make_org, eng):
    from customer_console import store

    org = make_org(pro=1)
    email = org.invite("pro")
    with eng.begin() as conn:
        conn.execute(text(
            "UPDATE org_membership m SET status = 'removed' FROM user_identity u "
            "WHERE u.id = m.user_identity_id AND u.email = :e"), {"e": email})
        who = store.ensure_identity(conn, email=email)
        assert store.add_invited_member(conn, org_id=org.id, identity_id=who) == (
            False, "invited")
    assert org.membership(email) == ("invited", None)
    assert org.sign_in(email).status_code == 200
    assert org.seats(email) == [("core", "core")]


def test_a_second_invite_does_not_change_the_tier_of_a_member(make_org):
    org = make_org(pro=1)
    email = org.invite("pro")
    org.sign_in(email)
    org.invite("max", email=email)
    # The first sign-in spent the named tier, and an invite of a member writes none.
    assert org.membership(email) == ("active", None)
    assert org.seats(email) == [("pro", "plan")]


def test_a_released_seat_does_not_come_back_at_the_next_sign_in(make_org, eng):
    """The admin takes the Pro seat away, and another person takes it. The first
    person must still get in, on Standard."""
    from customer_console import store

    org = make_org(pro=1)
    email = org.invite("pro")
    org.sign_in(email)
    with eng.begin() as conn:
        who = store.ensure_identity(conn, email=email)
        assert store.release_seat(conn, org_id=org.id, plan_slug="pro", identity_id=who)
    assert org.sign_in(org.invite("pro")).status_code == 200
    r = org.sign_in(email)
    assert r.status_code == 200, r.text
    assert org.seats(email) == [("core", "core")]


def test_a_refused_sign_in_keeps_the_named_tier(make_org, eng):
    """The person tries again when a Pro seat is free, and gets that one."""
    from customer_console import store

    org = make_org(pro=1)
    org.sign_in(org.invite("pro"))
    late = org.invite("pro")
    assert org.sign_in(late).status_code == 409
    assert org.membership(late) == ("invited", "pro")
    with eng.begin() as conn:
        store.grant_seats(conn, org_id=org.id, plan_slug="pro", quantity=1, reason="test")
    assert org.sign_in(late).status_code == 200
    assert org.seats(late) == [("pro", "plan")]


def test_only_a_seat_tier_can_be_named(make_org):
    """`aroh` is a real plan and no seat tier."""
    org = make_org()
    with pytest.raises(IntegrityError):
        org.invite("aroh")


# ── The counts ──────────────────────────────────────────────────────────────


def test_the_grids_show_a_tier_that_is_not_on_sale(client, make_org):
    org = make_org(core=3, pro=2)
    org.sign_in(org.invite("pro"))
    pro = org.grid()["pro"]
    assert (pro["purchased"], pro["assigned"], pro["available"]) == (2, 1, 1)

    # The customer's own read gives the same rows.
    with org.eng.begin() as conn:
        from customer_console.main import _seat_grid
        own = {p.plan_slug: p.model_dump() for p in _seat_grid(conn, org.id)}
    assert own == org.grid()

    # So does the operator list, and the tier adds no revenue.
    rows = client.get("/orgs", headers=_OP).json()["organizations"]
    row = next(o for o in rows if o["slug"] == org.slug)
    assert {p["plan_slug"]: p for p in row["seats"]} == org.grid()
    assert row["mrr_paise"] == 0


def test_an_inactive_plan_that_is_no_seat_tier_stays_hidden(make_org, eng):
    from customer_console import store

    org = make_org()
    with eng.begin() as conn:
        assert conn.execute(text(
            "SELECT active FROM plan_catalog WHERE slug = 'aroh'")).scalar_one() is False
        store.grant_seats(conn, org_id=org.id, plan_slug="aroh", quantity=2, reason="test")
    assert set(org.grid()) == {"core"}


def test_a_tier_that_is_not_on_sale_stays_out_of_the_sales_catalog(eng):
    from customer_console import store

    with eng.connect() as conn:
        sold = {p["slug"] for p in store.active_plans(conn)}
        shown = {p["slug"] for p in store.seat_grid_plans(conn)}
    assert not sold & {"pro", "max"}
    assert {"core", "pro", "max"} <= shown
