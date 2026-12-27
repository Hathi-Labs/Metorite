"""SGN-7 (task 6620): a person with no free seat waits, on a real database (R8).

Spec: ``project-docs/specs/signin_and_joining.md`` §3.2, §4.5 and §4.7.

🔴 The product connects as ``acb_app_h3rls``, a role that RLS binds. The Console
is the real ``customer_console.main.app`` over ASGI, with a minted deployment key
on a real Console database. So the 409, the tier and the seat rows are real. A
scripted Console answers only where a test needs a shape that the app never sends.

How to run:

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_seat_waiting_r8.py -v -rs

Without the databases each R8 test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

import acb_auth.landing as landing_mod
import httpx
from acb_auth import build_access, console_resolve, seat_waiting
from acb_auth.console_resolve import _is_seat_cap
from acb_auth.roles import UserContext, UserRole
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.settings import get_settings
from fastapi import HTTPException
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_deployment_resolve_cache import _answer
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_signin_landing_r8 import (  # noqa: F401
    PROVED,
    SLUG_A,
    World,
    _wire,
    world,
)

_CC_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
_CC_GATE = pytest.mark.skipif(
    not _CC_URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset. R8 needs a real Console. A skip is not a pass.")

CARD = {"admit": False, "code": "seat-waiting", "source": "console-seat-cap",
        "signup_eligible": False, "landing": "refused"}
PLAIN = {"admit": False, "code": "AccessDenied", "source": "console-error",
         "signup_eligible": False, "landing": "refused"}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_seat_waiting_r8.py" in r8_lists.must_run()


# ── The flag and the shape, with no database ────────────────────────────────


@pytest.mark.parametrize(("raw", "org", "on"), [
    ("", "a-1", False), ("*", "a-1", True), (" A-1 , b-2", "a-1", True),
    ("b-2", "a-1", False), ("*", "", False), ("*", None, False)])
def test_the_flag_reads_a_comma_list(monkeypatch, raw, org, on) -> None:
    monkeypatch.setenv("SEAT_WAITING_ORGS", raw)
    get_settings.cache_clear()
    try:
        assert seat_waiting.seat_waiting_allowed(org) is on
    finally:
        get_settings.cache_clear()


def test_a_flag_that_cannot_be_read_is_off(monkeypatch) -> None:
    def broken():
        raise RuntimeError("no settings")

    monkeypatch.setattr(seat_waiting, "get_settings", broken)
    assert seat_waiting.seat_waiting_allowed("a-1") is False


@pytest.mark.parametrize(("status", "body", "cap"), [
    (409, {"detail": {"reason": "seat_cap_exceeded"}}, True),
    (409, {"detail": {"reason": "another_tier"}}, False),
    (409, {"detail": "seat_cap_exceeded"}, False),
    (409, {"reason": "seat_cap_exceeded"}, False),
    (409, {}, False), (403, {"detail": {"reason": "seat_cap_exceeded"}}, False)])
def test_only_the_nested_reason_of_a_409_is_the_cap(status, body, cap) -> None:
    assert _is_seat_cap(status, body) is cap


class _Statements:
    """A session that counts the statements that it gets."""

    def __init__(self) -> None:
        self.ran: list[str] = []

    async def execute(self, statement, params=None):
        self.ran.append(str(statement))


@pytest.mark.parametrize(("raw", "ran"), [("", 0), ("b-2", 0), ("a-1", 1), ("*", 1)])
async def test_the_drop_runs_no_statement_with_the_flag_off(monkeypatch, raw, ran) -> None:
    monkeypatch.setenv("SEAT_WAITING_ORGS", raw)
    get_settings.cache_clear()
    db = _Statements()
    try:
        await seat_waiting.drop_waiting(db, org_id="a-1", user_id="u-1")
    finally:
        get_settings.cache_clear()
    assert len(db.ran) == ran


# ── The world ───────────────────────────────────────────────────────────────


@pytest.fixture
def seats(world, monkeypatch):  # noqa: F811 — a fixture
    """The world of SGN-1, with the card on for each org."""
    monkeypatch.setenv("SEAT_WAITING_ORGS", "*")
    get_settings.cache_clear()
    return world


def _rows(w: World, email: str | None = None) -> list[dict]:
    """The waiting rows, past RLS."""
    sql = ("SELECT w.organization_id::text AS org, u.email, w.waiting_since, w.last_seen_at "
           "FROM seat_waiting w JOIN app_user u ON u.id = w.user_id")
    if email:
        sql += " WHERE lower(u.email) = :e"
    out: list[dict] = []
    for org in (w.org_a, w.org_b):
        with w.ns.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            out += [dict(r) for r in c.execute(text(sql), {"e": email} if email else {}).mappings()]
    return list({(r["org"], r["email"]): r for r in out}.values())


def _set_status(w: World, email: str, status: str) -> None:
    with w.ns.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_a})
        c.execute(text("UPDATE app_user SET status = :s WHERE lower(email) = :e"),
                  {"s": status, "e": email})


def _admin(w: World, org: str | None = None, *grants: str) -> UserContext:
    grants = grants or ("admin:members:read", "admin:members:manage")
    return UserContext(email=w.ns.owner_email, role=UserRole.EXECUTIVE,
                       organization_id=org or w.org_a,
                       access=build_access(list(grants), roles=["owner"]))


async def _in_org(w: World, call, org: str | None = None):
    async with tenant_engine_scope(w.dsn):
        token = bind_tenant(org or w.org_a)
        try:
            return await call()
        finally:
            release_tenant(token)


async def _who_waits(w: World) -> list[str]:
    from gateway.routes.admin import members

    out = await _in_org(w, lambda: members.list_waiting_members(admin=_admin(w)))
    assert out.count == len(out.people)
    return [p.email for p in out.people]


# ── The four flag combinations (§3.2) ───────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_both_flags_on_gives_the_card_and_one_row(seats, status) -> None:
    email = seats.person(status)
    seats.console.is_at_cap()
    before = seats.tenant_facts(email)
    assert await seats.land(email) == CARD
    assert seats.tenant_facts(email) == before, "an invited row stays invited"
    assert [(r["org"], r["email"]) for r in _rows(seats, email)] == [(seats.org_a, email)]
    assert seats.asked == 1


@_DB_GATE
@pytest.mark.parametrize("value", ["", "other"])
async def test_the_card_off_changes_nothing(world, monkeypatch, value) -> None:  # noqa: F811
    monkeypatch.setenv("SEAT_WAITING_ORGS", world.org_b if value else "")
    get_settings.cache_clear()
    email = world.person("invited")
    world.console.is_at_cap()
    assert await world.land(email) == PLAIN
    assert _rows(world, email) == []


@_DB_GATE
@pytest.mark.parametrize("value", ["", "*"])
async def test_the_landing_off_gives_no_card(world, monkeypatch, value) -> None:  # noqa: F811
    """The old path names no org, so it never answers with the card."""
    _wire(monkeypatch, flag="false")
    monkeypatch.setenv("SEAT_WAITING_ORGS", value)
    get_settings.cache_clear()
    email = world.person("invited")
    world.console.is_at_cap()
    # A workbench with its flag on asks nothing. With its flag off it sends no marker.
    assert (await world.land(email))["code"] != "seat-waiting"
    old = await world.call(email, {"display_name": "P"})
    assert (old["admit"], old["code"]) == (False, "AccessDenied")
    assert _rows(world, email) == []


@_DB_GATE
async def test_only_a_listed_org_gives_the_card(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setenv("SEAT_WAITING_ORGS", world.org_a)
    get_settings.cache_clear()
    here, there = world.person("active"), world.person("active", org=world.org_b)
    world.console.is_at_cap()
    assert (await world.land(here))["code"] == "seat-waiting"
    assert (await world.land(there))["code"] == "AccessDenied"
    assert [r["email"] for r in _rows(world)] == [here]


# ── Only the seat limit ─────────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize(("status", "body"), [
    (400, {"detail": "bad"}), (404, {"detail": "unknown"}), (422, {"detail": []}),
    (403, {"detail": "organization is suspended"}),
    (409, {"detail": {"reason": "another_tier"}}), (409, {"detail": "seat_cap_exceeded"}),
    (409, {"reason": "seat_cap_exceeded"}), (409, {})])
async def test_each_other_refusal_stays_access_denied(seats, status, body) -> None:
    email = seats.person("invited")
    seats.console.answers_status(status, **body)
    out = await seats.land(email)
    assert (out["admit"], out["code"]) == (False, "AccessDenied")
    assert _rows(seats, email) == []


@_DB_GATE
@pytest.mark.parametrize("status", [500, 502, 401, 429])
async def test_an_outage_stays_an_outage(seats, status) -> None:
    email = seats.person("invited")
    seats.console.answers_status(status)
    assert (await seats.land(email))["code"] == "ConsoleUnavailable"
    assert _rows(seats, email) == []


@_DB_GATE
async def test_a_person_with_no_row_here_gets_no_card(seats) -> None:
    """The Console may know an address that this box does not. No admin of this
    box can see that person, so the card would not be true."""
    email = seats.person(None)
    seats.console.is_at_cap()
    assert (await seats.land(email))["code"] == "AccessDenied"
    assert _rows(seats) == []


@_DB_GATE
@pytest.mark.parametrize("status", ["suspended", "removed"])
async def test_a_paused_or_removed_person_gets_no_card(seats, status) -> None:
    email = seats.person(status)
    seats.console.is_at_cap()
    assert (await seats.land(email))["code"] is None
    assert (seats.asked, _rows(seats, email)) == (0, [])


# ── The write comes before the answer ───────────────────────────────────────


@_DB_GATE
async def test_a_second_refusal_keeps_the_first_time(seats) -> None:
    email = seats.person("invited")
    seats.console.is_at_cap()
    await seats.land(email)
    first = _rows(seats, email)[0]
    await seats.land(email)
    (again,) = _rows(seats, email)
    assert again["waiting_since"] == first["waiting_since"]
    assert again["last_seen_at"] > first["last_seen_at"]


@_DB_GATE
async def test_a_failed_write_is_an_outage_and_never_the_card(seats, monkeypatch) -> None:
    """The card says that the admin can see the person."""
    email = seats.person("invited")
    seats.console.is_at_cap()
    monkeypatch.setattr(seat_waiting, "_RECORD_SQL", "INSERT INTO no_such_table VALUES (1)")
    out = await seats.land(email)
    assert (out["code"], out["source"]) == ("ConsoleUnavailable", "waiting-write-failed")
    assert _rows(seats, email) == []


@_DB_GATE
async def test_a_member_suspended_during_the_refusal_writes_no_row(seats) -> None:
    email = seats.person("invited")
    _set_status(seats, email, "suspended")
    async with tenant_engine_scope(seats.dsn):
        assert await seat_waiting.record_waiting(email=email, org_id=seats.org_a) is False
    assert _rows(seats, email) == []


# ── The clears ──────────────────────────────────────────────────────────────


@_DB_GATE
async def test_an_admission_clears_the_row(seats) -> None:
    email = seats.person("invited")
    seats.console.is_at_cap()
    await seats.land(email)
    seats.console.answers(_answer(SLUG_A))
    out = await seats.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")
    assert (seats.status(email), _rows(seats, email)) == ("active", [])


@_DB_GATE
async def test_a_failed_clear_never_refuses(seats, monkeypatch) -> None:
    email = seats.person("invited")
    seats.console.is_at_cap()
    await seats.land(email)
    seats.console.answers(_answer(SLUG_A))
    monkeypatch.setattr(seat_waiting, "_CLEAR_SQL", "DELETE FROM no_such_table")
    assert (await seats.land(email))["landing"] == "open"


@_DB_GATE
async def test_a_failed_promotion_keeps_the_row(seats, monkeypatch) -> None:
    """The person got a seat and is still not in, so the clear must not run."""
    email = seats.person("invited")
    seats.console.is_at_cap()
    await seats.land(email)
    seats.console.answers(_answer(SLUG_A))

    async def promotes_nobody(**_kw) -> None:
        return None

    with monkeypatch.context() as m:
        m.setattr(landing_mod, "promote_invited_member", promotes_nobody)
        out = await seats.land(email)
    assert (out["admit"], out["source"]) == (False, "promotion-failed")
    assert (seats.status(email), len(_rows(seats, email))) == ("invited", 1)
    assert (await seats.land(email))["landing"] == "open"
    assert _rows(seats, email) == []


@pytest.fixture
def quiet(monkeypatch):
    """The hops of a status change that leave Postgres, and the rule that keeps
    an owner. The world has no owner role, and that rule has its own tests."""
    from gateway.routes.admin import members

    async def _none(*_a, **_kw) -> None:
        return None

    monkeypatch.setattr(members, "assert_owner_survives", _none)
    monkeypatch.setattr(members, "mirror_membership_status", _none)
    monkeypatch.setattr(members, "invalidate_for", lambda *_e: None)
    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)


@_DB_GATE
@pytest.mark.parametrize("status", ["suspended", "removed"])
async def test_a_status_change_clears_the_row(seats, quiet, status) -> None:
    from gateway.routes.admin import members

    email, other = seats.person("active"), seats.person("active")
    seats.console.is_at_cap()
    await seats.land(email)
    await seats.land(other)
    await _in_org(seats, lambda: members.update_member(
        email, patch=members.MemberPatch(status=status), admin=_admin(seats)))
    assert seats.status(email) == status
    assert [r["email"] for r in _rows(seats)] == [other]


@_DB_GATE
async def test_the_removal_body_clears_the_row(seats, quiet) -> None:
    """The DELETE door and the operator door share this body."""
    from gateway.routes.admin._common import get_member
    from gateway.routes.admin.members import remove_member_rows

    email = seats.person("active")
    seats.console.is_at_cap()
    await seats.land(email)

    async def remove():
        async with tenant_session() as db:
            await remove_member_rows(db, seats.org_a, await get_member(db, seats.org_a, email),
                                     actor_email="admin@example.test")
    await _in_org(seats, remove)
    assert _rows(seats, email) == []


# ── What the admin reads ────────────────────────────────────────────────────


@_DB_GATE
async def test_the_admin_reads_who_waits_longest_first(seats) -> None:
    first, second = seats.person("invited"), seats.person("active")
    seats.console.is_at_cap()
    await seats.land(first)
    await seats.land(second)
    assert await _who_waits(seats) == [first, second]
    # A missed clear never shows: the count takes active and invited members.
    _set_status(seats, first, "suspended")
    assert await _who_waits(seats) == [second]


@_DB_GATE
async def test_the_read_with_the_flag_off_is_zero(seats, monkeypatch) -> None:
    email = seats.person("invited")
    seats.console.is_at_cap()
    await seats.land(email)
    monkeypatch.setenv("SEAT_WAITING_ORGS", "")
    get_settings.cache_clear()
    assert await _who_waits(seats) == []


def test_the_read_has_the_floor_of_the_roster() -> None:
    from gateway.routes.admin import members
    from gateway.routes.admin._common import require_admin_user

    (route,) = [r for r in members.router.routes
                if getattr(r, "path", "").endswith("/members/waiting")]
    assert [d.call for d in route.dependant.dependencies] == [require_admin_user]
    assert [p.name for p in route.dependant.query_params + route.dependant.path_params] == []


@pytest.mark.parametrize("grants", [("tasks:read",), ("admin:roles:read",)])
async def test_a_member_with_no_roster_right_reads_nothing(grants) -> None:
    from gateway.routes.admin._common import require_admin_user

    who = UserContext(email="m@sgn.test", role=UserRole.EMPLOYEE,
                      access=build_access(list(grants), roles=["member"]))
    with pytest.raises(HTTPException) as refused:
        await require_admin_user(user=who)
    assert refused.value.status_code == 403


# ── Two companies (R5) ──────────────────────────────────────────────────────


@_DB_GATE
async def test_one_company_never_sees_who_waits_in_another(seats) -> None:
    here = seats.person("invited")
    there = seats.person("invited", org=seats.org_b)
    seats.console.is_at_cap()
    await seats.land(here)
    await seats.land(there)
    assert sorted((r["org"], r["email"]) for r in _rows(seats)) == sorted(
        [(seats.org_a, here), (seats.org_b, there)])
    assert await _who_waits(seats) == [here]

    # RLS alone, with no org predicate, and the write door of the policy.
    eng = create_engine(seats.ns.app_url, future=True)
    try:
        with eng.begin() as c:
            who, bypass = c.execute(text(
                "SELECT rolname, rolbypassrls OR rolsuper FROM pg_roles "
                "WHERE rolname = current_user")).one()
            assert bypass is False, who
            assert c.execute(text("SELECT count(*) FROM seat_waiting")).scalar() == 0
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": seats.org_a})
            assert c.execute(text("SELECT count(*) FROM seat_waiting")).scalar() == 1
        with eng.connect() as c, pytest.raises(Exception, match="row-level security"):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": seats.org_a})
            c.execute(text("INSERT INTO seat_waiting (organization_id, user_id) "
                           "SELECT CAST(:b AS uuid), id FROM app_user LIMIT 1"),
                      {"b": seats.org_b})
    finally:
        eng.dispose()


@_DB_GATE
def test_the_table_has_rls_enabled_and_forced(seats) -> None:
    """The live catalog, after the ladder and the generated policies."""
    with seats.ns.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'seat_waiting'::regclass")).one() == (True, True)


@_DB_GATE
async def test_each_statement_names_the_org_itself(seats) -> None:
    """Defense in depth: as the admin role, past RLS, each statement still stays
    inside the org that it is given."""
    there = seats.person("invited", org=seats.org_b)
    seats.console.is_at_cap()
    await seats.land(there)
    p = {"email": there, "org": seats.org_a}
    with seats.ns.admin_engine.begin() as c:
        c.execute(text("SET LOCAL row_security = off"))
        uid = c.execute(text("SELECT id FROM app_user WHERE lower(email) = :e"),
                        {"e": there}).scalar_one()
        assert c.execute(text(seat_waiting._RECORD_SQL), p).first() is None
        assert c.execute(text(seat_waiting._CLEAR_SQL), p).rowcount == 0
        assert c.execute(text(seat_waiting._DROP_SQL),
                         {"org": seats.org_a, "uid": uid}).rowcount == 0
        assert there not in [r.email for r in c.execute(text(seat_waiting._WAITING_SQL), p)]
    assert len(_rows(seats, there)) == 1


# ── The older admission (D-SEAT-3) ──────────────────────────────────────────


@_DB_GATE
async def test_an_outage_after_the_card_does_not_admit(seats) -> None:
    """An admission, then a released seat, then the card, then an outage."""
    email = seats.person("active")
    seats.console.answers(_answer(SLUG_A))
    assert (await seats.land(email))["admit"]
    _expire(seats, email)
    seats.console.is_at_cap()
    assert (await seats.land(email))["code"] == "seat-waiting"
    seats.console.goes_dark()
    out = await seats.land(email)
    assert (out["admit"], out["code"]) == (False, "ConsoleUnavailable")


def _expire(w: World, email: str) -> None:
    """The cache time of the resolve is over, in the row and in the process."""
    with w.ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE org_membership SET resolved_at = now() - interval '2 hours' WHERE user_id = "
            "(SELECT id FROM user_identity WHERE lower(email) = :e)"), {"e": email})
    console_resolve.invalidate()


# ── The real Console ────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def console_db():
    from tests.unit._customer_console_ladder import apply_ladder

    eng = create_engine(_CC_URL, future=True)
    with eng.begin() as c:
        apply_ladder(c)
    yield eng
    eng.dispose()


class RealConsole:
    """The Console app itself, and one placed org for tenant org A."""

    def __init__(self, w: World, db, monkeypatch) -> None:
        from customer_console import main, store
        from customer_console.auth import RESOLVE_CAPABILITY, SEAT_ADMIN_CAPABILITY

        from tests.unit._customer_console_ladder import ensure_deployment, mint_deployment_key

        self.w, self.db, self.store = w, db, store
        self.slug = f"sgn7-{uuid.uuid4().hex[:10]}"
        self.actor = f"owner@{self.slug}.example"
        with db.begin() as c:
            dep = ensure_deployment(c, label=self.slug)
            self.key = mint_deployment_key(
                c, deployment_id=str(dep),
                capabilities=[RESOLVE_CAPABILITY, SEAT_ADMIN_CAPABILITY])
            self.org = store.ensure_organization(c, slug=self.slug, name=self.slug)
            c.execute(text("UPDATE organization SET status = 'active' WHERE id = CAST(:o AS uuid)"),
                      {"o": self.org})
            store.place_organization(c, org_id=self.org, deployment_id=dep)
        self.member(self.actor, status="active", role="owner")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", self.key)
        monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{self.slug}={w.org_a}")
        self.transport = httpx.ASGITransport(app=main.app)
        monkeypatch.setattr(console_resolve, "_new_http_client", self.http)
        get_settings.cache_clear()

    def http(self):
        return httpx.AsyncClient(transport=self.transport, timeout=30.0)

    def buy(self, n: int = 1, tier: str = "core") -> None:
        with self.db.begin() as c:
            self.store.grant_seats(c, org_id=self.org, plan_slug=tier, quantity=n, reason="test")

    def member(self, email: str, *, status: str = "invited", role: str = "member",
               tier: str | None = None, seated: str | None = None) -> str:
        with self.db.begin() as c:
            who = self.store.ensure_identity(c, email=email)
            c.execute(text(
                "INSERT INTO org_membership (organization_id, user_identity_id, role, status, "
                "seat_tier) VALUES (CAST(:o AS uuid), CAST(:i AS uuid), :r, :s, :t)"),
                {"o": self.org, "i": who, "r": role, "s": status, "t": tier})
            if seated:
                assert self.store.try_assign_seat(
                    c, org_id=self.org, plan_slug=seated, identity_id=who)
        return email

    def set_status(self, status: str) -> None:
        with self.db.begin() as c:
            c.execute(text("UPDATE organization SET status = :s WHERE id = CAST(:o AS uuid)"),
                      {"s": status, "o": self.org})

    def release(self, email: str, tier: str = "core") -> None:
        with self.db.begin() as c:
            who = self.store.ensure_identity(c, email=email)
            assert self.store.release_seat(
                c, org_id=self.org, plan_slug=tier, identity_id=who)

    def seats(self, email: str) -> list[str]:
        with self.db.connect() as c:
            return list(c.execute(text(
                "SELECT s.plan_slug FROM seat_assignment s JOIN user_identity u "
                "ON u.id = s.user_identity_id WHERE s.organization_id = CAST(:o AS uuid) "
                "AND u.email = :e AND s.released_at IS NULL"),
                {"o": self.org, "e": email}).scalars())

    def grants(self) -> list[tuple]:
        """Every grant row of the Console, so a new one anywhere shows (D19.3)."""
        with self.db.connect() as c:
            return [tuple(r) for r in c.execute(text(
                "SELECT to_jsonb(g)::text FROM seat_grant g "
                "ORDER BY 1"))]

    async def assign(self, email: str, tier: str):
        async with self.http() as h:
            return await h.post(
                "https://console.invalid/registry/seats",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"member_email": email, "plan_slug": tier, "actor_email": self.actor})


@pytest.fixture
def real(seats, console_db, monkeypatch) -> RealConsole:
    monkeypatch.setenv("CUSTOMER_CONSOLE_DATABASE_URL", _CC_URL)
    return RealConsole(seats, console_db, monkeypatch)


@_DB_GATE
@_CC_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_the_real_console_refuses_then_admits(real, status) -> None:
    """The whole path: full, the card, one seat more, Check again."""
    w = real.w
    email = real.member(w.person(status), status=status)
    real.buy()
    holder = real.member(f"holder@{real.slug}.example", status="active", seated="core")
    grants = real.grants()
    assert await w.land(email) == CARD
    assert (w.status(email), real.seats(email)) == (status, [])
    assert await _who_waits(w) == [email]
    assert real.grants() == grants, "a sign-in writes no grant (D19.3)"
    real.release(holder)
    out = await w.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")
    assert (w.status(email), real.seats(email)) == ("active", ["core"])
    assert await _who_waits(w) == []
    assert real.grants() == grants


@_DB_GATE
@_CC_GATE
async def test_the_scripted_409_has_the_shape_of_the_real_one(real) -> None:
    email = real.member(real.w.person("invited"))
    real.w.console.is_at_cap()
    async with real.http() as h:
        said = await h.post("https://console.invalid/registry/resolve",
                            headers={"Authorization": f"Bearer {real.key}"},
                            json={"email": email})
    async with real.w.console.client() as h:
        fake = await h.post("https://console.invalid/registry/resolve", json={"email": email})
    assert (said.status_code, fake.status_code) == (409, 409)
    assert said.json()["detail"]["reason"] == fake.json()["detail"]["reason"]
    assert set(said.json()["detail"]) == set(fake.json()["detail"])
    assert set(said.json()["detail"]["buy_more"]) == set(fake.json()["detail"]["buy_more"])


@_DB_GATE
@_CC_GATE
@pytest.mark.parametrize(("state", "admit", "code"), [
    ("active", False, "seat-waiting"), ("suspended", True, None), ("deleted", False, "AccessDenied")])
async def test_a_company_that_is_not_live_gives_no_card(real, state, admit, code) -> None:
    """No seat is free in each case. A suspended company still opens, read only,
    and a deleted one refuses. Neither says that a seat is the reason."""
    w = real.w
    email = real.member(w.person("active"), status="active")
    real.set_status(state)
    out = await w.land(email)
    assert (out["admit"], out["code"]) == (admit, code)
    assert len(_rows(w, email)) == (1 if code == "seat-waiting" else 0)


@_DB_GATE
@_CC_GATE
async def test_a_full_pro_pool_gives_the_card_with_core_seats_free(real) -> None:
    w = real.w
    real.buy(5)
    real.buy(1, "pro")
    real.member(f"holder@{real.slug}.example", status="active", seated="pro")
    email = real.member(w.person("invited"), tier="pro")
    assert await w.land(email) == CARD
    assert real.seats(email) == []
    assert await _who_waits(w) == [email]


@_DB_GATE
@_CC_GATE
async def test_assign_gives_the_seat_to_a_person_who_waits(real) -> None:
    """The Assign of the Seats tab. It works for a tier above Core only."""
    w = real.w
    real.buy(1, "pro")
    holder = real.member(f"holder@{real.slug}.example", status="active", seated="pro")
    email = real.member(w.person("invited"), tier="pro")
    assert (await w.land(email))["code"] == "seat-waiting"
    grants = real.grants()

    refused = await real.assign(email, "core")
    assert refused.status_code == 400, refused.text
    assert (await real.assign(email, "pro")).status_code == 409
    real.release(holder, "pro")
    done = await real.assign(email, "pro")
    assert done.status_code == 200, done.text
    assert real.seats(email) == ["pro"]

    # The person still waits until the next sign-in, and that one clears it.
    assert await _who_waits(w) == [email]
    assert w.status(email) == "invited"
    assert (await w.land(email))["landing"] == "open"
    assert (w.status(email), real.seats(email)) == ("active", ["pro"])
    assert await _who_waits(w) == []
    assert real.grants() == grants


@_DB_GATE
@_CC_GATE
async def test_a_released_member_gets_the_card_after_the_cache_time(real) -> None:
    """D-SEAT-3. Inside the cache time the older answer stays."""
    w = real.w
    real.buy()
    email = real.member(w.person("active"), status="active")
    assert (await w.land(email))["landing"] == "open"
    real.release(email)
    real.member(f"next@{real.slug}.example", status="active", seated="core")
    assert (await w.land(email))["landing"] == "open", "the cache time is not over"
    _expire(w, email)
    assert await w.land(email) == CARD
    assert await _who_waits(w) == [email]
    # An outage now finds no older admission.
    monkey = console_resolve._new_http_client
    try:
        w.console.goes_dark()
        console_resolve._new_http_client = w.console.client
        assert (await w.land(email))["code"] == "ConsoleUnavailable"
    finally:
        console_resolve._new_http_client = monkey


@_DB_GATE
@_CC_GATE
async def test_two_wait_and_one_free_seat_admits_one(real) -> None:
    w = real.w
    real.buy()
    holder = real.member(f"holder@{real.slug}.example", status="active", seated="core")
    first, second = (real.member(w.person("invited")) for _ in range(2))
    for email in (first, second):
        assert (await w.land(email))["code"] == "seat-waiting"
    assert await _who_waits(w) == [first, second]
    real.release(holder)
    async with tenant_engine_scope(w.dsn):
        out = await asyncio.gather(*(
            landing_mod.resolve_landing(e, "P", claims=landing_mod.SignInClaims(**PROVED))
            for e in (first, second)))
    assert sorted(x.admit for x in out) == [False, True]
    (left,) = [e for e, x in zip((first, second), out, strict=True) if not x.admit]
    assert await _who_waits(w) == [left]
    assert w.status(left) == "invited"
