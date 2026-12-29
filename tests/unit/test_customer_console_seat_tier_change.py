"""PLN-3 — move a member to another seat tier (tasks 1282 and 6788).

Up applies now, in one transaction. Down waits for the end of the paid period.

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

    def audits(self, action: str = "seat.tier_change") -> list[tuple[str, dict]]:
        with self.eng.connect() as conn:
            return [(r[0], r[1]) for r in conn.execute(text(
                "SELECT actor, detail FROM control_audit WHERE organization_id = :o "
                "AND action = :a ORDER BY id"), {"o": self.id, "a": action})]

    def cancel(self, email: str):
        return self.client.post(
            _DOOR + "/cancel", headers={"Authorization": f"Bearer {self.key}"},
            json={"member_email": email, "actor_email": self.owner})

    def paid_until(self, days: int | None) -> None:
        """Set the end of the paid period, ``days`` from today. None is a trial."""
        with self.eng.begin() as conn:
            conn.execute(text(
                "INSERT INTO org_subscription (organization_id, current_period_end) VALUES (:o, "
                "(now() AT TIME ZONE 'UTC')::date + CAST(:d AS int)) ON CONFLICT "
                "(organization_id) DO UPDATE SET current_period_end = "
                "EXCLUDED.current_period_end"), {"o": self.id, "d": days})

    def waiting(self, email: str) -> str | None:
        with self.eng.connect() as conn:
            return conn.execute(text(
                "SELECT c.to_tier FROM seat_tier_change c JOIN user_identity u "
                "ON u.id = c.user_identity_id WHERE c.organization_id = :o AND u.email = :e"),
                {"o": self.id, "e": email}).scalar_one_or_none()

    def make_due(self) -> None:
        with self.eng.begin() as conn:
            conn.execute(text("UPDATE seat_tier_change SET effective_at = now() - interval "
                              "'1 minute' WHERE organization_id = :o"), {"o": self.id})

    def sweep(self) -> list[str]:
        from customer_console import main
        return [what for org, what in main._sweep_tier_changes_once() if org == self.id]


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
    assert r.json() == {"changed": True, "from_tier": "core", "seat_tier": "pro",
                        "effective_at": None, "blocked": False}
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


# ── The operator arm (PLN-5b) ───────────────────────────────────────────────


def _operator(eng, role: str) -> tuple[str, dict[str, str]]:
    """``(email, headers)`` of a person of our staff with a live session."""
    from datetime import UTC, datetime, timedelta

    from customer_console import operator_sessions, store

    email = f"{role}-{uuid.uuid4().hex[:8]}@staff.example"
    now = datetime.now(UTC)
    issued = operator_sessions.issue(now=now)
    with eng.begin() as conn:
        who = conn.execute(text(
            "INSERT INTO operator (email, role) VALUES (:e, :r) RETURNING id"),
            {"e": email, "r": role}).scalar_one()
        store.operator_session_insert(
            conn, operator_id=str(who), prefix=issued.prefix, key_hash=issued.key_hash,
            expires_at=now + timedelta(hours=1))
    return email, {"Authorization": f"Bearer {issued.token}"}


def test_the_audit_rows_name_the_operator_who_signed_in(paid, eng):
    """Schedule, cancel and move: each row names the person, not ``operator``."""
    org, email = paid
    who, headers = _operator(eng, "editor")
    ask = {"org_slug": org.slug, "member_email": email}

    r = org.client.post(_DOOR, headers=headers, json={**ask, "seat_tier": "core"})
    assert r.status_code == 200, r.text
    assert org.waiting(email) == "core"
    r = org.client.post(_DOOR + "/cancel", headers=headers, json=ask)
    assert r.json() == {"cancelled": True}
    assert org.waiting(email) is None
    org.paid_until(None)
    r = org.client.post(_DOOR, headers=headers, json={**ask, "seat_tier": "core"})
    assert r.json()["changed"] is True

    for action in ("seat.tier_schedule", "seat.tier_cancel", "seat.tier_change"):
        assert [actor for actor, _ in org.audits(action)][-1] == who, action


@pytest.mark.parametrize("path", [_DOOR, _DOOR + "/cancel"])
def test_who_may_not_use_the_operator_arm(paid, eng, path):
    """A viewer, no token, and each credential of the customer. Nothing changes."""
    org, email = paid
    assert org.move(email, "core").status_code == 200  # a change waits
    ask = {"org_slug": org.slug, "member_email": email}
    if path == _DOOR:
        ask["seat_tier"] = "pro"

    def answer(headers: dict[str, str]) -> int:
        return org.client.post(path, headers=headers, json=ask).status_code

    _, viewer = _operator(eng, "viewer")
    live = org.client.post(
        "/keys", headers=_OP, json={"org_slug": org.slug, "label": "t"}).json()["token"]
    assert answer(viewer) == 403
    assert answer({}) == 401
    # The key of the organization, and the key of its box with a named org.
    assert answer({"Authorization": f"Bearer {live}"}) == 401
    assert answer({"Authorization": f"Bearer {org.key}"}) == 400
    # The operator names no actor: the row names the session.
    _, editor = _operator(eng, "editor")
    ask["actor_email"] = org.owner
    assert answer(editor) == 400

    assert org.waiting(email) == "core"
    assert org.tiers(email) == ["pro"]
    assert org.audits("seat.tier_cancel") == []


def test_the_operator_never_touches_org_a_through_org_b(make_org, eng):
    """One person is in both orgs. A write that names B leaves A as it was."""
    a, b = make_org(pro=1), make_org(pro=1)
    a.paid_until(30)
    both = a.member("pro")
    alone = a.member("core")
    with eng.begin() as conn:
        who = a.store.identity_id_for_email(conn, email=both)
        conn.execute(text(
            "INSERT INTO org_membership (organization_id, user_identity_id, status) "
            "VALUES (:o, :i, 'active')"), {"o": b.id, "i": who})
        assert a.store.try_assign_seat(
            conn, org_id=b.id, plan_slug="pro", identity_id=who, source="plan")
    assert a.move_as_operator(both, "core").status_code == 200
    assert a.waiting(both) == "core"

    r = b.client.post(_DOOR + "/cancel", headers=_OP, json={
        "org_slug": b.slug, "member_email": both})
    assert r.json() == {"cancelled": False}
    assert b.move_as_operator(both, "core").json()["changed"] is True
    assert b.move_as_operator(alone, "pro").status_code == 404

    assert a.waiting(both) == "core"
    assert (a.tiers(both), a.tiers(alone)) == (["pro"], ["core"])
    assert b.tiers(both) == ["core"]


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


# ── A lower tier waits for the end of the paid period (PLN-3b) ──────────────


@pytest.fixture
def paid(make_org):
    """An org with 20 paid days left, and one member on Pro."""
    org = make_org(pro=2, top=2)
    org.paid_until(20)
    return org, org.member("pro")


def test_a_lower_tier_waits_and_then_applies_once(paid):
    from datetime import UTC, datetime, time, timedelta

    org, email = paid
    r = org.move(email, "core")
    assert r.status_code == 200, r.text
    due = datetime.combine(datetime.now(UTC).date() + timedelta(days=20), time(), UTC)
    said = r.json()
    assert (said["changed"], said["from_tier"], said["seat_tier"]) == (False, "pro", "core")
    assert datetime.fromisoformat(said["effective_at"]) == due
    assert org.tiers(email) == ["pro"]
    assert org.sweep() == [], "the change ran before its time"

    org.make_due()
    assert org.sweep() == ["applied"]
    assert org.tiers(email) == ["core"]
    assert org.waiting(email) is None
    assert org.sweep() == []
    assert org.audits() == [("system", {
        "email": email, "from": "pro", "to": "core", "asked_by": org.owner})]
    ((actor, detail),) = org.audits("seat.tier_schedule")
    assert actor == org.owner and detail["effective_at"].startswith(due.date().isoformat())


@pytest.mark.parametrize("days", [None, 0, -3])
def test_with_no_paid_time_left_a_lower_tier_applies_now(make_org, days):
    org = make_org(pro=1)
    org.paid_until(days)
    email = org.member("pro")
    r = org.move(email, "core")
    assert r.json()["changed"] is True and r.json()["effective_at"] is None
    assert org.tiers(email) == ["core"]


def test_an_org_with_no_subscription_applies_now(make_org):
    org = make_org(pro=1)
    email = org.member("pro")
    assert org.move(email, "core").json()["changed"] is True


def test_the_due_time_is_frozen(paid, eng):
    """A renewal moves the period. The change still applies at the first end."""
    org, email = paid
    first = org.move(email, "core").json()["effective_at"]
    org.paid_until(50)
    assert org.move(email, "core").json()["effective_at"] == first
    assert len(org.audits("seat.tier_schedule")) == 1


def test_a_second_lower_tier_replaces_the_first(make_org):
    org = make_org(pro=1, top=1)
    org.paid_until(20)
    email = org.member("max")
    org.move(email, "pro")
    org.move(email, "core")
    assert org.waiting(email) == "core"
    org.make_due()
    assert org.sweep() == ["applied"]
    assert org.tiers(email) == ["core"]


def test_an_admin_cancels_the_change(paid):
    org, email = paid
    org.move(email, "core")
    assert org.cancel(email).json() == {"cancelled": True}
    assert org.cancel(email).json() == {"cancelled": False}
    assert org.waiting(email) is None
    assert org.audits("seat.tier_cancel") == [(org.owner, {
        "email": email, "to": "core", "present": "pro",
        "old": {"waiting_tier": "core"}, "new": {"waiting_tier": None}})]
    assert org.tiers(email) == ["pro"]


def test_the_present_tier_means_keep_it(paid):
    """An admin who picks Pro again takes the lower tier back."""
    org, email = paid
    org.move(email, "core")
    r = org.move(email, "pro")
    assert (r.status_code, r.json()["changed"], r.json()["effective_at"]) == (200, False, None)
    assert org.waiting(email) is None
    assert org.audits("seat.tier_cancel") == [(org.owner, {
        "email": email, "to": "core", "present": "pro",
        "old": {"waiting_tier": "core"}, "new": {"waiting_tier": None}})]
    assert org.tiers(email) == ["pro"]


def test_an_admin_of_a_locked_org_may_cancel(paid, eng):
    org, email = paid
    org.move(email, "core")
    with eng.begin() as conn:
        conn.execute(text("UPDATE organization SET status = 'suspended' WHERE id = :o"),
                     {"o": org.id})
    assert org.cancel(email).json() == {"cancelled": True}


def test_a_new_request_replaces_a_change_that_outlived_its_seat(paid, eng):
    """The change outlived its seat, and the member got Pro again after that."""
    org, email = paid
    org.move(email, "core")
    with eng.begin() as conn:
        conn.execute(text("UPDATE seat_tier_change SET created_at = now() - interval '1 day' "
                          "WHERE organization_id = :o"), {"o": org.id})
    # A new request writes a fresh change, and that one applies.
    org.move(email, "core")
    org.make_due()
    assert org.sweep() == ["applied"]
    assert len(org.audits("seat.tier_schedule")) == 2


def test_the_sweep_drops_a_change_that_outlived_its_seat(paid, eng):
    org, email = paid
    org.move(email, "core")
    with eng.begin() as conn:
        conn.execute(text("UPDATE seat_tier_change SET created_at = now() - interval '1 day' "
                          "WHERE organization_id = :o"), {"o": org.id})
    org.make_due()
    assert org.sweep() == ["stale"]
    assert org.audits("seat.tier_dropped") == [
        ("system", {"email": email, "from": "pro", "to": "core"})], "the admin can read why"
    assert org.tiers(email) == ["pro"]
    assert org.waiting(email) is None


def test_a_higher_tier_drops_the_change(paid):
    org, email = paid
    org.move(email, "core")
    assert org.move(email, "max").status_code == 200
    assert org.waiting(email) is None
    assert org.tiers(email) == ["max"]


def test_a_removed_member_drops_the_change(paid, eng):
    org, email = paid
    org.move(email, "core")
    with eng.begin() as conn:
        who = org.store.ensure_identity(conn, email=email)
        org.store.remove_member(conn, org_id=org.id, identity_id=who)
    assert org.waiting(email) is None


def test_a_released_seat_drops_the_change_and_another_plan_does_not(paid, eng):
    org, email = paid
    org.move(email, "core")
    with eng.begin() as conn:
        who = org.store.ensure_identity(conn, email=email)
        org.store.release_seat(conn, org_id=org.id, plan_slug="center-ops", identity_id=who)
    assert org.waiting(email) == "core"
    with eng.begin() as conn:
        org.store.release_seat(conn, org_id=org.id, plan_slug="pro", identity_id=who)
    assert org.waiting(email) is None


def test_a_full_lower_tier_keeps_the_seat_and_tries_again(make_org, eng):
    org = make_org(core=2, pro=1)  # the owner holds one Standard seat
    org.paid_until(20)
    blocker, email = org.member("core"), org.member("pro")
    org.move(email, "core")
    org.make_due()
    assert org.sweep() == ["waits"]
    assert org.sweep() == ["waits"]
    assert org.tiers(email) == ["pro"]
    assert len(org.audits("seat.tier_blocked")) == 1, "one audit row, and not one per pass"
    org.paid_until(20)
    assert org.move(email, "core").json()["blocked"] is True
    with eng.begin() as conn:
        who = org.store.ensure_identity(conn, email=blocker)
        org.store.release_seat(conn, org_id=org.id, plan_slug="core", identity_id=who)
    assert org.sweep() == ["applied"]
    assert org.tiers(email) == ["core"]


def test_one_pass_frees_the_lower_tier_first(make_org):
    """The changes of one org share one period end. The member who leaves Pro
    must go before the member who waits for that Pro seat, in the same pass."""
    org = make_org(pro=1, top=1)
    org.paid_until(20)
    waits_for_pro, leaves_pro = org.member("max"), org.member("pro")
    org.move(waits_for_pro, "pro")
    org.move(leaves_pro, "core")
    org.make_due()
    assert org.sweep() == ["applied", "applied"]
    assert (org.tiers(waits_for_pro), org.tiers(leaves_pro)) == (["pro"], ["core"])
    assert org.audits("seat.tier_blocked") == []


def test_a_locked_org_waits(paid, eng):
    org, email = paid
    org.move(email, "core")
    org.make_due()
    lock = "UPDATE organization SET status = :s WHERE id = :o"
    with eng.begin() as conn:
        was = conn.execute(text("SELECT status FROM organization WHERE id = :o"),
                           {"o": org.id}).scalar_one()
        conn.execute(text(lock), {"s": "suspended", "o": org.id})
    assert org.sweep() == ["waits"]
    assert org.move(email, "core").status_code == 403
    assert org.tiers(email) == ["pro"]
    with eng.begin() as conn:
        conn.execute(text(lock), {"s": was, "o": org.id})
    assert org.sweep() == ["applied"]


def test_two_sweeps_at_once_apply_the_change_once(paid, eng):
    from customer_console import main

    org, email = paid
    org.move(email, "core")
    org.make_due()
    said: list[str] = []

    def second() -> None:
        with main.get_engine().begin() as conn:
            said.append(main._apply_due_tier_change(
                conn, org_id=org.id, identity_id=who, email=email))

    with eng.connect() as conn:
        trans = conn.begin()
        who = org.store.ensure_identity(conn, email=email)
        assert main._apply_due_tier_change(
            conn, org_id=org.id, identity_id=who, email=email) == "applied"
        t = threading.Thread(target=second, daemon=True)
        t.start()
        t.join(timeout=1.5)
        waited = t.is_alive()
        trans.commit()
    t.join(timeout=30)
    assert waited, "the second sweep did not wait for the first"
    assert said == ["gone"]
    assert org.tiers(email) == ["core"]
    assert len(org.audits()) == 1


def test_a_cancel_waits_for_a_sweep_that_is_open(paid, eng):
    """The admin learns the truth: the sweep won, so nothing was cancelled."""
    from customer_console import main

    org, email = paid
    org.move(email, "core")
    org.make_due()
    said: list[dict] = []
    t = threading.Thread(target=lambda: said.append(org.cancel(email).json()), daemon=True)
    with eng.connect() as conn:
        trans = conn.begin()
        who = org.store.ensure_identity(conn, email=email)
        assert main._apply_due_tier_change(
            conn, org_id=org.id, identity_id=who, email=email) == "applied"
        t.start()
        t.join(timeout=1.5)
        waited = t.is_alive()
        trans.commit()
    t.join(timeout=30)
    assert waited, "the cancel did not wait for the sweep"
    assert said and said[0]["cancelled"] is False
    assert org.tiers(email) == ["core"]


def test_a_purge_takes_a_waiting_change_with_it(paid):
    org, email = paid
    org.move(email, "core")
    for target in ("cancelled", "deleted"):
        r = org.client.post("/orgs/lifecycle", headers=_OP,
                            json={"org_slug": org.slug, "target": target, "reason": "test"})
        assert r.status_code == 200, r.text
    assert org.waiting(email) == "core", "the purge must find a row, or this proves nothing"
    r = org.client.post("/orgs/purge", headers=_OP,
                        json={"org_slug": org.slug, "confirm": org.slug})
    assert r.status_code == 200, r.text
    assert r.json()["deleted"]["seat_tier_change"] == 1
    assert org.waiting(email) is None


def test_the_loop_applies_a_due_change_after_a_pass_that_failed(paid, monkeypatch):
    import asyncio

    from customer_console import main

    org, email = paid
    org.move(email, "core")
    org.make_due()
    real, passes, naps = main._sweep_tier_changes_once, [], []

    def sweep():
        passes.append(1)
        if len(passes) == 1:
            raise RuntimeError("no database")
        return real()

    async def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(main, "_sweep_tier_changes_once", sweep)
    monkeypatch.setattr(main.asyncio, "sleep", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._tier_change_sweeper())
    assert naps == [main.TIER_CHANGE_SWEEP_EVERY_SECONDS] * 2
    assert org.tiers(email) == ["core"]


def test_one_bad_change_does_not_stop_the_next(make_org, monkeypatch):
    from customer_console import main

    org = make_org(pro=2)
    org.paid_until(20)
    first, second = org.member("pro"), org.member("pro")
    org.move(first, "core")
    org.move(second, "core")
    org.make_due()
    real = main._apply_due_tier_change

    def bad(conn, *, email, **kw):
        if email == first:
            raise RuntimeError("bad row")
        return real(conn, email=email, **kw)

    monkeypatch.setattr(main, "_apply_due_tier_change", bad)
    assert sorted(org.sweep()) == ["applied", "failed"]
    assert (org.tiers(first), org.tiers(second)) == (["pro"], ["core"])


def test_the_console_runs_the_sweep():
    import inspect

    from customer_console import main

    assert "_tier_change_sweeper()" in inspect.getsource(main._lifespan)


def test_a_sign_in_never_reads_no_seat_during_a_switch():
    """Two reads could fall on both sides of the commit. One statement cannot."""
    import inspect

    from customer_console import main

    body = inspect.getsource(main._holds_seat_tier)
    assert body.count("store.") == 1
