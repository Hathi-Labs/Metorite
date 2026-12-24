"""PLN-3a — move a member to a higher seat tier in one transaction (task 1282).

Spec: ``project-docs/specs/seat_plans.md`` §5.4 and §11.2.

⚠️ **R8.** The subjects are row locks, advisory locks and what a second
connection can read during the switch. This suite skips LOUDLY without a server.
``tests/fences.json`` names it in the must-run list of CI.
"""
from __future__ import annotations

import os
import threading
import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text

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
_DOOR = "/registry/seats/tier"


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
    def __init__(self, client, eng, *, core: int = 3, pro: int = 0, top: int = 0) -> None:
        from customer_console import store
        from customer_console.auth import SEAT_ADMIN_CAPABILITY

        self.client, self.eng, self.store = client, eng, store
        self.slug = f"pln3-{uuid.uuid4().hex[:8]}"
        self.owner = f"owner@{self.slug}.example"
        with eng.begin() as conn:
            ensure_deployment(conn)
        r = client.post("/orgs/provision", headers=_OP, json={
            "slug": self.slug, "name": "N", "owner_email": self.owner,
            "core_seats": core, "deployment_label": DEFAULT_DEPLOYMENT_LABEL})
        assert r.status_code == 200, r.text
        self.id = r.json()["organization_id"]
        with eng.begin() as conn:
            dep = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                               {"l": DEFAULT_DEPLOYMENT_LABEL}).scalar_one()
            self.key = mint_deployment_key(
                conn, deployment_id=str(dep), capabilities=[SEAT_ADMIN_CAPABILITY])
            for plan, n in (("pro", pro), ("max", top)):
                if n:
                    store.grant_seats(conn, org_id=self.id, plan_slug=plan, quantity=n,
                                      reason="test")

    def member(self, tier: str | None = "core", *, status: str = "active") -> str:
        email = f"m-{uuid.uuid4().hex[:8]}@{self.slug}.example"
        with self.eng.begin() as conn:
            who = self.store.ensure_identity(conn, email=email)
            conn.execute(text(
                "INSERT INTO org_membership (organization_id, user_identity_id, status) "
                "VALUES (:o, :i, :s)"), {"o": self.id, "i": who, "s": status})
            if tier:
                assert self.store.try_assign_seat(
                    conn, org_id=self.id, plan_slug=tier, identity_id=who, source="core")
        return email

    def move(self, email: str, tier: str, *, actor: str | None = None):
        return self.client.post(_DOOR, headers={"Authorization": f"Bearer {self.key}"}, json={
            "member_email": email, "seat_tier": tier, "actor_email": actor or self.owner})

    def move_as_operator(self, email: str, tier: str):
        return self.client.post(_DOOR, headers=_OP, json={
            "org_slug": self.slug, "member_email": email, "seat_tier": tier})

    def tiers(self, email: str) -> list[str]:
        with self.eng.connect() as conn:
            return list(conn.execute(text(
                "SELECT s.plan_slug FROM seat_assignment s "
                "JOIN user_identity u ON u.id = s.user_identity_id "
                "WHERE s.organization_id = :o AND u.email = :e AND s.released_at IS NULL"),
                {"o": self.id, "e": email}).scalars())

    def audits(self) -> list[tuple[str, dict]]:
        with self.eng.connect() as conn:
            return [(r[0], r[1]) for r in conn.execute(text(
                "SELECT actor, detail FROM control_audit WHERE organization_id = :o "
                "AND action = 'seat.tier_change' ORDER BY id"), {"o": self.id})]


@pytest.fixture
def make_org(client, eng):
    return lambda **kw: Org(client, eng, **kw)


def _reason(r) -> str:
    assert r.status_code == 409, r.text
    return r.json()["detail"]["reason"]


# ── The change ──────────────────────────────────────────────────────────────


def test_an_admin_moves_a_member_up_and_the_counts_follow(client, make_org):
    org = make_org(pro=2)
    email = org.member()
    r = org.move(email, "pro")
    assert r.status_code == 200, r.text
    assert r.json() == {"changed": True, "from_tier": "core", "seat_tier": "pro"}
    assert org.tiers(email) == ["pro"]
    grid = {p["plan_slug"]: p["assigned"] for p in client.get(
        f"/billing/summary?org_slug={org.slug}", headers=_OP).json()["seats"]}
    assert grid["pro"] == 1
    assert org.audits() == [(org.owner, {"email": email, "from": "core", "to": "pro"})]


def test_the_operator_has_the_same_door(make_org):
    org = make_org(top=1)
    email = org.member()
    r = org.move_as_operator(email, "max")
    assert r.status_code == 200, r.text
    assert org.tiers(email) == ["max"]
    assert len(org.audits()) == 1


def test_a_second_press_changes_nothing_and_writes_no_audit_row(make_org):
    org = make_org(pro=1)
    email = org.member()
    org.move(email, "pro")
    r = org.move(email, "pro")
    assert r.status_code == 200, r.text
    assert r.json()["changed"] is False
    assert len(org.audits()) == 1


def test_a_full_tier_refuses_and_changes_nothing(make_org):
    org = make_org(pro=1)
    org.move(org.member(), "pro")
    late = org.member()
    r = org.move(late, "pro")
    assert _reason(r) == "seat_cap_exceeded"
    assert r.json()["detail"]["buy_more"]["plan_name"] == "Pro"
    assert org.tiers(late) == ["core"]
    assert len(org.audits()) == 1


def test_a_move_down_waits_for_the_schedule(make_org):
    org = make_org(pro=1)
    email = org.member("pro")
    assert _reason(org.move(email, "core")) == "downgrade_not_available"
    assert org.tiers(email) == ["pro"]


def test_the_move_spends_the_tier_of_the_invite(make_org, eng):
    """Else a later release and sign-in would bring the invited tier back."""
    org = make_org(pro=1, top=1)
    email = org.member()
    with eng.begin() as conn:
        conn.execute(text("UPDATE org_membership SET seat_tier = 'max' WHERE user_identity_id = "
                          "(SELECT id FROM user_identity WHERE email = :e)"), {"e": email})
    assert org.move(email, "pro").status_code == 200
    with eng.connect() as conn:
        assert conn.execute(text(
            "SELECT m.seat_tier FROM org_membership m JOIN user_identity u "
            "ON u.id = m.user_identity_id WHERE u.email = :e"), {"e": email}).scalar_one() is None


# ── Who, and which person ───────────────────────────────────────────────────


def test_a_plain_member_may_not_move_anybody(make_org):
    org = make_org(pro=1)
    email = org.member()
    assert org.move(email, "pro", actor=email).status_code == 403
    assert org.tiers(email) == ["core"]


def test_a_person_with_no_seat_is_refused(make_org):
    org = make_org(pro=1)
    email = org.member(None, status="invited")
    assert _reason(org.move(email, "pro")) == "no_seat"
    assert org.tiers(email) == []


@pytest.mark.parametrize("status", ["removed", "suspended"])
def test_an_inactive_member_is_refused(make_org, status):
    org = make_org(pro=1)
    email = org.member("core", status=status)
    assert _reason(org.move(email, "pro")) == "member_inactive"
    assert org.tiers(email) == ["core"]


def test_a_member_of_another_org_is_not_found(make_org):
    org, other = make_org(pro=1), make_org()
    stranger = other.member()
    assert org.move(stranger, "pro").status_code == 404
    assert other.tiers(stranger) == ["core"]


def test_a_locked_org_is_refused(make_org, eng):
    org = make_org(pro=1)
    email = org.member()
    with eng.begin() as conn:
        conn.execute(text("UPDATE organization SET status = 'suspended' WHERE id = :o"),
                     {"o": org.id})
    assert org.move(email, "pro").status_code == 403
    assert org.tiers(email) == ["core"]


@pytest.mark.parametrize("tier", ["aroh", "gold", ""])
def test_only_a_seat_tier_can_be_named(make_org, tier):
    org = make_org()
    assert org.move(org.member(), tier).status_code == 400


def test_an_app_box_has_no_tiers(make_org, eng):
    from customer_console.auth import SEAT_ADMIN_CAPABILITY

    org = make_org(pro=1)
    email = org.member()
    with eng.begin() as conn:
        # One box serves an app, so another suite may have made it already.
        dep = conn.execute(text("SELECT id FROM deployment WHERE app = 'aroh'")).scalar()
        if dep is None:
            dep = ensure_deployment(conn, label=f"app-{uuid.uuid4().hex[:8]}")
            conn.execute(text("UPDATE deployment SET app = 'aroh' WHERE id = :d"), {"d": dep})
        org.key = mint_deployment_key(
            conn, deployment_id=str(dep), capabilities=[SEAT_ADMIN_CAPABILITY])
    assert org.move(email, "pro").status_code == 400
    assert org.tiers(email) == ["core"]


# ── No moment with two tiers or none ────────────────────────────────────────


def test_a_reader_sees_exactly_one_tier_during_the_switch(make_org, eng, monkeypatch):
    """Stop the switch between the release and the new seat, and read from outside."""
    from customer_console import store

    org = make_org(pro=1)
    email = org.member()
    seen: list[list[str]] = []
    real = store.try_assign_seat

    def slow(conn, **kw):
        seen.append(org.tiers(email))
        took = real(conn, **kw)
        seen.append(org.tiers(email))
        return took

    monkeypatch.setattr(store, "try_assign_seat", slow)
    assert org.move(email, "pro").status_code == 200
    assert seen == [["core"], ["core"]]
    assert org.tiers(email) == ["pro"]


def test_a_failed_second_half_puts_the_old_seat_back(make_org, monkeypatch):
    from customer_console import store

    org = make_org(pro=1)
    email = org.member()
    monkeypatch.setattr(store, "try_assign_seat", lambda conn, **kw: False)
    assert _reason(org.move(email, "pro")) == "seat_changed"
    assert org.tiers(email) == ["core"]
    assert org.audits() == []


def test_the_last_seat_goes_to_one_of_two_moves(make_org, eng):
    """The first move holds the tier lock, so the second one must wait for it."""
    from customer_console import store

    org = make_org(pro=1)
    first, second = org.member(), org.member()
    said: list = []
    with eng.connect() as conn:
        trans = conn.begin()
        who = store.ensure_identity(conn, email=first)
        store.lock_seat_capacity(conn, org_id=org.id, plan_slug="pro")
        store.release_seat(conn, org_id=org.id, plan_slug="core", identity_id=who)
        assert store.try_assign_seat(conn, org_id=org.id, plan_slug="pro", identity_id=who)
        t = threading.Thread(target=lambda: said.append(org.move(second, "pro")), daemon=True)
        t.start()
        t.join(timeout=1.5)
        waited = t.is_alive()
        trans.commit()
    t.join(timeout=30)
    assert waited, "the move did not wait for the lock of the tier"
    assert _reason(said[0]) == "seat_cap_exceeded"
    assert org.tiers(second) == ["core"]


def test_moves_and_sign_ins_at_once_leave_one_tier_each(make_org, eng):
    org = make_org(core=8, pro=2, top=2)
    people = [org.member() for _ in range(3)]
    with eng.begin() as conn:
        dep = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                           {"l": DEFAULT_DEPLOYMENT_LABEL}).scalar_one()
        resolve_key = mint_deployment_key(conn, deployment_id=str(dep))
    codes: list[int] = []

    def sign_in(email: str) -> None:
        codes.append(org.client.post(
            "/registry/resolve", headers={"Authorization": f"Bearer {resolve_key}"},
            json={"email": email}).status_code)

    def move(email: str, tier: str) -> None:
        codes.append(org.move(email, tier).status_code)

    jobs = [threading.Thread(target=f, args=a, daemon=True) for e in people for f, a in (
        (sign_in, (e,)), (move, (e, "pro")), (move, (e, "max")), (sign_in, (e,)))]
    for t in jobs:
        t.start()
    for t in jobs:
        t.join(timeout=60)
    assert len(codes) == len(jobs), "a call did not end: a deadlock or a crash"
    assert set(codes) <= {200, 409}
    assert all(len(org.tiers(e)) == 1 for e in people)
    with eng.connect() as conn:
        for plan in ("pro", "max"):
            grants, assigned = org.store.seat_rows(conn, org_id=org.id, plan_slug=plan)
            assert assigned <= sum(grants)


def test_an_operator_seat_and_a_first_sign_in_do_not_deadlock(client, make_org, eng):
    """A sign-in locks the identity and then the tier. The operator door must too."""
    from customer_console import store

    org = make_org()
    email = org.member(None, status="invited")
    said: list[int] = []
    with eng.connect() as conn:
        trans = conn.begin()
        store.ensure_identity(conn, email=email)
        t = threading.Thread(target=lambda: said.append(client.post(
            "/billing/seats", headers=_OP, json={
                "org_slug": org.slug, "email": email, "plan_slug": "core", "source": "core",
            }).status_code), daemon=True)
        t.start()
        t.join(timeout=1.5)
        assert t.is_alive(), "the operator door did not wait for the identity row"
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        store.lock_seat_capacity(conn, org_id=org.id, plan_slug="core")
        trans.commit()
    t.join(timeout=30)
    assert said == [200]
    assert org.tiers(email) == ["core"]
