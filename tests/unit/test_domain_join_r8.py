"""SGN-4c (task 6946): a person joins a company by its mail domain, on the server.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.2 and §4.4. Code:
``gateway/routes/signin.py`` (``POST /signin/join``), ``gateway/routes/signin_join.py``,
``acb_auth/domain_join.py`` and ``acb_auth/landing.py``. Migration 886.

⚠️ **R8 on BOTH planes.** The Console is its REAL app on its real database. The
tenant plane is written as ``acb_app_h3rls``, a role that RLS binds. A skip is
not a pass. The checks that need no database are in
``test_domain_join_route.py`` and ``test_member_writers.py``.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_domain_join_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from collections import Counter
from typing import Any

import httpx
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

import acb_auth.access as access_mod
from acb_auth import EffectiveAccess, console_resolve
from acb_auth.domain_join import _untagged_sql
from acb_auth.roles import UserContext, UserRole
from acb_common.db import tenant_session
from acb_common.settings import get_settings
from fastapi import HTTPException
from gateway.package_host.store import _LOCK_SQL
from gateway.routes import signin as route
from gateway.routes import signin_join
from gateway.routes.admin import members
from gateway.routes.admin._common import find_member, provision_member
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

_CC_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
pytestmark = [_DB_GATE, pytest.mark.skipif(
    not _CC_URL,
    reason="CUSTOMER_CONSOLE_DATABASE_URL unset. R8 needs a real Postgres. A skip is not a pass.")]

PROVED = {"provider": "google", "email_verified": True}
DOOR = "/registry/members/domain-join"
RESOLVE = "/registry/resolve"
CHECK = "/registry/resolve/check"
NOW_ACTIVE = (200, {"outcome": "already", "status": "active"})


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_domain_join_r8.py" in r8_lists.must_run()


# ── The world: two planes, and the route as the BFF will call it ─────────────


@pytest.fixture(scope="module")
def console_db():
    from tests.unit._customer_console_ladder import apply_ladder

    eng = create_engine(_CC_URL, future=True)
    with eng.begin() as c:
        apply_ladder(c)
    yield eng
    eng.dispose()


class Company:
    """One company on both planes, with an owner and its own domain."""

    def __init__(self, slug: str, domain: str, org: str, console_org: str) -> None:
        self.slug, self.domain, self.org, self.console_org = slug, domain, org, console_org
        self.owner = f"owner@{domain}"

    def person(self, tag: str = "p") -> str:
        return f"{tag}{uuid.uuid4().hex[:8]}@{self.domain}"


class Box:
    """A box that is wired to a real Console app."""

    def __init__(self, ns: Any, db: Any, monkeypatch: Any) -> None:
        from customer_console import main, store
        from customer_console.auth import DOMAIN_JOIN_CAPABILITY, RESOLVE_CAPABILITY

        from tests.unit._customer_console_ladder import ensure_deployment, mint_deployment_key

        self.ns, self.db, self.store, self.patch = ns, db, store, monkeypatch
        self.dsn = ns.app_url.render_as_string(hide_password=False)
        with db.begin() as c:
            self.deployment = ensure_deployment(c, label=f"sgn4c-{uuid.uuid4().hex[:8]}")
            key = mint_deployment_key(c, deployment_id=str(self.deployment),
                                      capabilities=[RESOLVE_CAPABILITY, DOMAIN_JOIN_CAPABILITY])
        self.app = httpx.ASGITransport(app=main.app)
        self.asked: list[str] = []
        #: Scripted answers of one Console path, taken before the real app.
        self.script: dict[str, list[Any]] = {}
        monkeypatch.setattr(console_resolve, "_new_http_client", self.http)
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", key)

    def http(self, *_: Any) -> httpx.AsyncClient:
        async def handle(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            self.asked.append(path)
            if self.script.get(path):
                said = self.script[path].pop(0)
                if said is None:
                    raise httpx.ConnectError("the Console is unreachable")
                if said is not True:
                    return httpx.Response(said[0], json=said[1])
            return await self.app.handle_async_request(request)
        return httpx.AsyncClient(transport=httpx.MockTransport(handle), timeout=30.0)

    @property
    def doors(self) -> int:
        return self.asked.count(DOOR)

    # -- the tenant plane ---------------------------------------------------

    def sql(self, org: str, statement: str, **params: Any) -> list[tuple]:
        with self.ns.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            done = c.execute(text(statement), {**({"org": org} if ":org" in statement else {}),
                                               **params})
            return [tuple(r) for r in done.fetchall()] if done.returns_rows else []

    def company(self, *, domain: str | None = None, seats: int = 20, mirrored: bool = True,
                console_slug: str | None = None, on_console: bool = True) -> Company:
        slug = f"sgn4c-{uuid.uuid4().hex[:10]}"
        domain = domain or f"{slug}.example"
        with self.ns.admin_engine.begin() as c:
            org = str(c.execute(text(
                "INSERT INTO organization (slug, display_name, console_mirrored_at) VALUES "
                "(:s, :s, CASE WHEN :m THEN now() END) RETURNING id"),
                {"s": slug, "m": mirrored}).scalar_one())
        for role, rank in (("owner", 0), ("admin", 10), ("member", 50)):
            self.sql(org, "INSERT INTO org_role (organization_id, slug, display_name, rank) "
                          "VALUES (CAST(:org AS uuid), :r, :r, :k)", r=role, k=rank)
        self.sql(org, "INSERT INTO organization_domain (organization_id, domain, join_mode, proof)"
                      " VALUES (CAST(:org AS uuid), :d, 'on', 'founder_address')", d=domain)
        there = ""
        if on_console:
            with self.db.begin() as c:
                there = str(self.store.ensure_organization(c, slug=console_slug or slug, name=slug))
                c.execute(text("UPDATE organization SET status = 'active' "
                               "WHERE id = CAST(:o AS uuid)"), {"o": there})
                self.store.place_organization(c, org_id=there, deployment_id=self.deployment)
                if seats:
                    self.store.grant_seats(c, org_id=there, plan_slug="core", quantity=seats,
                                           reason="test")
        made = Company(slug, domain, org, there)
        made.owner = f"owner-{slug}@{domain}"
        self.member(made, made.owner, role="owner")
        if on_console:
            self.console_member(made, made.owner, "active")
        return made

    def member(self, co: Company, email: str, *, status: str = "active", role: str = "member",
               shadow: bool = True) -> str:
        self.sql(co.org, "INSERT INTO app_user (email, role, status, organization_id) "
                         "VALUES (:e, 'employee', :s, CAST(:org AS uuid))", e=email, s=status)
        self.sql(co.org, "INSERT INTO user_role (user_id, role_id, organization_id) "
                         "SELECT u.id, r.id, u.organization_id FROM app_user u JOIN org_role r "
                         "ON r.organization_id = u.organization_id AND r.slug = :r "
                         "WHERE lower(u.email) = lower(:e)", e=email, r=role)
        if shadow:
            self.sql(co.org, "INSERT INTO user_identity (email) VALUES (:e) "
                             "ON CONFLICT (lower(email)) DO NOTHING", e=email)
            self.sql(co.org, "INSERT INTO org_membership (organization_id, user_id, status) "
                             "SELECT CAST(:org AS uuid), id, :s FROM user_identity "
                             "WHERE lower(email) = lower(:e)", e=email, s=status)
        return email

    def request(self, org: str, email: str, status: str = "pending") -> None:
        self.sql(org, "INSERT INTO access_request (email, status, organization_id) "
                      "VALUES (:e, :s, CAST(:org AS uuid))", e=email, s=status)

    def requests(self, org: str) -> list[tuple]:
        return self.sql(org, "SELECT email, status, decided_by FROM access_request "
                             "WHERE organization_id = CAST(:org AS uuid) ORDER BY 1")

    def row(self, co: Company, email: str) -> tuple | None:
        """``(status, [roles], joined_by, shadow status)`` of a member, or None."""
        found = self.sql(co.org, "SELECT u.status, COALESCE((SELECT array_agg(r.slug::text ORDER BY "
                                 "r.slug) FROM user_role ur JOIN org_role r ON r.id = ur.role_id "
                                 "WHERE ur.user_id = u.id), '{}'), u.joined_by, "
                                 "(SELECT m.status FROM org_membership m JOIN user_identity i ON "
                                 "i.id = m.user_id WHERE lower(i.email) = lower(u.email) AND "
                                 "m.organization_id = u.organization_id) FROM app_user u WHERE "
                                 "lower(u.email) = lower(:e) AND u.organization_id = "
                                 "CAST(:org AS uuid)", e=email)
        return found[0] if found else None

    def joiners(self, co: Company) -> list[str]:
        return [r[0] for r in self.sql(
            co.org, "SELECT status FROM app_user WHERE organization_id = CAST(:org AS uuid) "
                    "AND joined_by = 'domain'")]

    def audits(self, co: Company, like: str = "org.%") -> list[tuple]:
        return [(a, b, p if isinstance(p, dict) else json.loads(p)) for a, b, p in self.sql(
            co.org, "SELECT actor, action, payload FROM audit_event WHERE action LIKE :l "
                    "AND organization_id = CAST(:org AS uuid) ORDER BY at", l=like)]

    # -- the Console plane --------------------------------------------------

    def console_member(self, co: Company, email: str, status: str, *, seated: bool = False) -> str:
        with self.db.begin() as c:
            who = self.store.ensure_identity(c, email=email)
            c.execute(text("INSERT INTO org_membership (organization_id, user_identity_id, status) "
                           "VALUES (CAST(:o AS uuid), CAST(:i AS uuid), :s)"),
                      {"o": co.console_org, "i": who, "s": status})
            if seated:
                assert self.store.try_assign_seat(
                    c, org_id=co.console_org, plan_slug="core", identity_id=who)
        return email

    def there(self, co: Company, email: str) -> tuple | None:
        """``(status, role, live seats)`` of the person on the Console, or None."""
        with self.db.connect() as c:
            found = c.execute(text(
                "SELECT m.status, m.role, (SELECT count(*) FROM seat_assignment s WHERE "
                "s.organization_id = m.organization_id AND s.user_identity_id = m.user_identity_id "
                "AND s.released_at IS NULL) FROM org_membership m JOIN user_identity u ON "
                "u.id = m.user_identity_id WHERE m.organization_id = CAST(:o AS uuid) AND "
                "u.email = :e"), {"o": co.console_org, "e": email}).first()
        return tuple(found) if found else None

    def seats(self, co: Company) -> tuple[int, int]:
        """``(live seats, seats granted)`` of the company on the Console."""
        with self.db.connect() as c:
            return tuple(c.execute(text(
                "SELECT (SELECT count(*) FROM seat_assignment WHERE released_at IS NULL AND "
                "organization_id = CAST(:o AS uuid)), (SELECT COALESCE(sum(quantity_purchased), 0) FROM "
                "seat_grant WHERE organization_id = CAST(:o AS uuid))"),
                {"o": co.console_org}).one())

    # -- the acts -----------------------------------------------------------

    async def press(self, email: str, co: Company | str, claims: dict | None = None) -> str:
        async with tenant_engine_scope(self.dsn):
            return await self._press(email, co, claims)

    async def _press(self, email: str, co: Company | str, claims: dict | None = None) -> str:
        out = await route.join_company(
            route.JoinRequest(company=co if isinstance(co, str) else co.org, display_name="Pat",
                              landing=claims or PROVED),
            UserContext(email=email, role=UserRole.EMPLOYEE))
        assert set(out) == {"join"}
        return out["join"]

    async def list(self, email: str, claims: dict | None = None) -> dict:
        """The list of the join screen, as the workbench asks for it (SGN-4d-1)."""
        async with tenant_engine_scope(self.dsn):
            return await route.companies_to_join(
                route.CompaniesRequest(landing=claims or PROVED),
                UserContext(email=email, role=UserRole.EMPLOYEE))

    async def presses(self, people: list[str], co: Company) -> list[str]:
        """Each person presses at the same moment, in one process."""
        async with tenant_engine_scope(self.dsn):
            return list(await asyncio.gather(*(self._press(e, co) for e in people)))

    async def sign_in(self, email: str) -> dict:
        async with tenant_engine_scope(self.dsn):
            return await route.resolve_sign_in(
                route.SignInResolveRequest(display_name="Pat", landing=PROVED),
                UserContext(email=email, role=UserRole.EMPLOYEE))


@pytest.fixture
def box(promoted, console_db, monkeypatch) -> Any:  # noqa: F811
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    monkeypatch.setenv("CUSTOMER_CONSOLE_DATABASE_URL", _CC_URL)
    for name, value in {"CUSTOMER_CONSOLE_URL": "https://console.invalid", "ACB_ENV": "prod",
                        "SIGNIN_LANDING_ENABLED": "true", "DOMAIN_JOIN_ORGS": "*",
                        "SELF_SERVE_SIGNUP_ENABLED": "true", "SEAT_WAITING_ORGS": ""}.items():
        monkeypatch.setenv(name, value)
    made = Box(promoted, console_db, monkeypatch)
    get_settings.cache_clear()
    console_resolve.invalidate()
    yield made
    console_resolve.invalidate()
    get_settings.cache_clear()


@pytest.fixture(params=["", "1"], ids=["cutover-off", "cutover-on"])
def cutover(request, monkeypatch):
    monkeypatch.setenv("IDENTITY_CUTOVER", request.param)


def _set(box: Box, **env: str) -> None:
    for name, value in env.items():
        box.patch.setenv(name, value)
    get_settings.cache_clear()


#: A person who is in: the role `member`, and one seat.
IN = ("active", ["member"], "domain", "active")
IN_THERE = ("active", "member", 1)
#: A person who holds a row and no seat.
WAITS = ("invited", ["member"], "domain", "invited")
WAITS_THERE = ("invited", "member", 0)


# ── A free seat, and no free seat ───────────────────────────────────────────


@pytest.mark.parametrize("claims", [
    PROVED, {"provider": "microsoft-entra-id", "xms_edov": True}, {"provider": "resend"}],
    ids=["google", "microsoft", "code"])
async def test_a_free_seat_makes_an_active_member_on_both_planes(box, cutover, claims) -> None:
    co = box.company()
    who = co.person()
    assert await box.press(who.upper(), co, claims) == "open"
    assert box.row(co, who) == IN
    assert box.there(co, who) == IN_THERE
    assert box.asked == [RESOLVE, DOOR, RESOLVE], "one door call, and one seat step"
    # One audit row, with the three facts and no token.
    assert box.audits(co) == [(f"user:{who}", "org.member_joined_by_domain", {
        "proof_mode": "verified_address", "provider": claims["provider"], "domain": co.domain})]
    # Nobody invited the person, and no stand-in did.
    assert box.sql(co.org, "SELECT u.invited_by, ur.assigned_by, ur.user_identity_id IS NOT NULL "
                           "FROM app_user u JOIN user_role ur ON ur.user_id = u.id "
                           "WHERE lower(u.email) = :e", e=who) == [(None, None, True)]


async def test_no_free_seat_leaves_invited_on_both_planes(box) -> None:
    co = box.company(seats=0)
    who = co.person()
    before = box.seats(co)
    assert await box.press(who, co) == "ask-admin"
    assert (box.row(co, who), box.there(co, who)) == (WAITS, WAITS_THERE)
    assert box.seats(co) == before == (0, 0), "no seat moves, and nobody buys one"


async def test_no_free_seat_gives_the_waiting_card_of_sgn_7(box) -> None:
    co = box.company(seats=1)
    _set(box, SEAT_WAITING_ORGS=co.org)
    first, second = co.person(), co.person()
    assert await box.press(first, co) == "open"
    assert await box.press(second, co) == "seat-waiting"
    assert (box.row(co, second), box.there(co, second)) == (WAITS, WAITS_THERE)
    waits = "SELECT count(*) FROM seat_waiting WHERE organization_id = CAST(:org AS uuid)"
    assert box.sql(co.org, waits) == [(1,)]
    # A second press is a "Check again", and an admin adds a seat.
    assert await box.press(second, co) == "seat-waiting"
    with box.db.begin() as c:
        box.store.grant_seats(c, org_id=co.console_org, plan_slug="core", quantity=1, reason="t")
    assert (await box.sign_in(second))["landing"] == "open"
    assert (box.row(co, second), box.there(co, second)) == (IN, IN_THERE)
    assert box.sql(co.org, waits) == [(0,)]
    assert len(box.audits(co)) == 2, "one row for each join, and none for a repeat"


# ── The limit, and the last seat ─────────────────────────────────────────────


async def test_eleven_presses_give_ten_members_and_one_request(box) -> None:
    co = box.company()
    people = [co.person() for _ in range(11)]
    words = await box.presses(people, co)
    assert Counter(words) == {"open": 10, "requested": 1}
    assert box.joiners(co) == ["active"] * 10
    assert box.seats(co)[0] == 10
    late = people[words.index("requested")]
    assert box.row(co, late) is None and box.there(co, late) is None
    assert box.requests(co.org) == [(late, "pending", "")]
    assert len(box.audits(co)) == 10
    # The next day there is room again.
    box.sql(co.org, "UPDATE app_user SET created_at = now() - interval '25 hours' "
                    "WHERE joined_by = 'domain'")
    assert await box.press(late, co) == "open"
    assert box.requests(co.org) == [(late, "approved", "system:domain-join")]


async def test_a_removed_joiner_still_counts_and_an_invite_does_not(box) -> None:
    co = box.company()
    for i in range(12):
        box.member(co, co.person(), status="invited" if i % 2 else "active")
    joined = [co.person() for _ in range(10)]
    assert set(await box.presses(joined, co)) == {"open"}, "an invite takes no place"
    box.sql(co.org, "UPDATE app_user SET status = 'removed' WHERE lower(email) = :e", e=joined[0])
    assert await box.press(co.person(), co) == "requested"


async def test_two_presses_for_the_last_seat_give_one_seat(box) -> None:
    co = box.company(seats=1)
    _set(box, SEAT_WAITING_ORGS="*")
    people = [co.person(), co.person()]
    words = await box.presses(people, co)
    assert sorted(words) == ["open", "seat-waiting"]
    winner, loser = sorted(people, key=lambda e: words[people.index(e)])
    assert (box.row(co, winner), box.there(co, winner)) == (IN, IN_THERE)
    assert (box.row(co, loser), box.there(co, loser)) == (WAITS, WAITS_THERE)
    assert box.seats(co) == (1, 1)


async def test_one_person_who_presses_twice_at_once_joins_once(box) -> None:
    co = box.company()
    who = co.person()
    words = await box.presses([who] * 4, co)
    assert "open" in words and set(words) <= {"open", "try-again"}
    assert (box.row(co, who), box.there(co, who)) == (IN, IN_THERE)
    assert len(box.audits(co)) == 1
    assert box.doors == 1, "only the press that wrote the row calls the door"


async def test_the_press_that_lost_never_calls_the_door(box) -> None:
    """The other press wrote the row and still waits for its own door call."""
    co = box.company()
    who = co.person()
    real = signin_join.joins_today

    async def then_held(db: Any, org: str) -> int:
        count = await real(db, org)
        box.member(co, who, status="invited")
        box.sql(co.org, "UPDATE app_user SET joined_by = 'domain' WHERE lower(email) = :e", e=who)
        return count

    box.patch.setattr(signin_join, "joins_today", then_held)
    assert await box.press(who, co) == "try-again"
    assert box.doors == 0 and box.audits(co) == []


@pytest.mark.parametrize("writer", ["press", "invite"])
async def test_the_person_of_the_tenth_place_never_becomes_a_request(box, writer) -> None:
    """The other press took the last place of the day. The count then holds the
    row of this same person, and a member must not get a request."""
    co = box.company()
    for _ in range(9 if writer == "press" else 10):
        box.member(co, co.person())
    box.sql(co.org, "UPDATE app_user SET joined_by = 'domain' WHERE lower(email) <> :o", o=co.owner)
    who = co.person()
    real = signin_join.barred_from_company

    async def then_held(db: Any, org: str, email: str) -> str | None:
        barred = await real(db, org, email)
        box.member(co, who, status="invited")
        if writer == "press":
            box.sql(co.org, "UPDATE app_user SET joined_by = 'domain' WHERE lower(email) = :e", e=who)
        return barred

    box.patch.setattr(signin_join, "barred_from_company", then_held)
    assert await box.press(who, co) == "try-again"
    assert box.requests(co.org) == [] and box.doors == 0


@pytest.mark.parametrize("sent", ["another-company", "approved-before", "fault"])
async def test_a_request_that_no_admin_sees_is_never_called_sent(box, sent) -> None:
    co, other = box.company(), box.company()
    box.patch.setattr(signin_join, "JOINS_A_DAY", 0)
    who = co.person()
    if sent == "another-company":
        box.request(other.org, who)
    elif sent == "approved-before":
        box.request(co.org, who, "approved")
    else:
        box.patch.setattr(access_mod, "_ACCESS_REQUEST_UPSERT_SQL", "SELECT * FROM no_such_table")
    assert await box.press(who, co) == "ask-admin"
    assert [r[1] for r in box.requests(co.org)] == (["approved"] if sent == "approved-before" else [])
    assert box.row(co, who) is None


# ── The Console door fails (§10 risk 9) ──────────────────────────────────────


@pytest.mark.parametrize("again", ["sign-in", "press"])
async def test_a_door_that_fails_once_does_not_lock_the_person_out(box, cutover, again) -> None:
    co = box.company()
    who = co.person()
    box.script[DOOR] = [None]
    assert await box.press(who, co) == "try-again"
    assert box.doors == 1, "no second call in one press"
    assert (box.row(co, who), box.there(co, who)) == (WAITS, None)
    if again == "press":
        assert await box.press(who, co) == "open"
    else:
        out = await box.sign_in(who)
        assert (out["admit"], out["landing"]) == (True, "open")
    assert (box.row(co, who), box.there(co, who)) == (IN, IN_THERE)
    assert box.doors == 2 and len(box.audits(co)) == 1


async def test_a_lasting_outage_calls_the_door_once_for_each_sign_in(box) -> None:
    co = box.company()
    who = co.person()
    box.script[DOOR] = [None, (503, {}), None]
    assert await box.press(who, co) == "try-again"
    for tries in (2, 3):
        out = await box.sign_in(who)
        assert (out["admit"], out["code"]) == (False, "ConsoleUnavailable")
        assert box.doors == tries
    assert box.row(co, who) == WAITS


@pytest.mark.parametrize("why", ["old", "switch-off", "flag-off", "removed-since", "by-an-admin"])
async def test_a_sign_in_finishes_only_a_join_that_could_still_start(box, why) -> None:
    co = box.company()
    who = co.person()
    box.script[DOOR] = [None]
    assert await box.press(who, co) == "try-again"
    if why == "old":
        box.sql(co.org, "UPDATE app_user SET created_at = now() - interval '8 days' "
                        "WHERE lower(email) = :e", e=who)
    elif why == "switch-off":
        box.sql(co.org, "UPDATE organization_domain SET join_mode = 'off' WHERE domain = :d",
                d=co.domain)
    elif why == "flag-off":
        _set(box, DOMAIN_JOIN_ORGS="")
    elif why == "removed-since":
        box.member(co, who.replace("@", "+x@"), status="removed")
    else:
        box.sql(co.org, "UPDATE app_user SET joined_by = NULL WHERE lower(email) = :e", e=who)
    out = await box.sign_in(who)
    assert (out["admit"], out["code"], out["signup_eligible"]) == (False, "AccessDenied", False)
    assert box.doors == 1, "the door is not called again"
    assert box.row(co, who)[0] == "invited"


# ── Who may not join ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["suspended", "removed", "denied"])
@pytest.mark.parametrize(("held", "joins"), [
    ("ada{u}@", "ADA{u}+1@"), ("Ada{u}+Old@", "ada{u}@"), ("ada{u}+a@", "ada{u}+b+c@")])
async def test_a_mailbox_that_an_admin_took_out_does_not_join(box, status, held, joins) -> None:
    co, u = box.company(), uuid.uuid4().hex[:6]
    held, joins = (a.format(u=u) + co.domain for a in (held, joins))
    if status == "denied":
        box.request(co.org, held, "denied")
    else:
        box.member(co, held, status=status)
    assert await box.press(joins, co) == "ask-admin"
    assert box.row(co, joins) is None and box.doors == 0 and box.audits(co) == []


async def test_the_exact_address_of_a_removed_or_denied_person_does_not_join(box) -> None:
    co = box.company()
    for status in ("suspended", "removed"):
        who = box.member(co, co.person(), status=status)
        assert await box.press(who, co) == "ask-admin"
        assert box.row(co, who)[0] == status
    denied = co.person()
    box.request(co.org, denied, "denied")
    assert await box.press(denied, co) == "ask-admin"
    assert box.requests(co.org) == [(denied, "denied", "")]
    assert box.doors == 0


async def test_an_address_that_starts_with_a_plus_matches_only_itself(box) -> None:
    co, u = box.company(), uuid.uuid4().hex[:6]
    box.member(co, f"+{u}@{co.domain}", status="removed")
    assert await box.press(f"+{u}b@{co.domain}", co) == "open"
    assert await box.press(f"+{u}@{co.domain}", co) == "ask-admin"


async def test_a_removal_in_another_company_does_not_block(box) -> None:
    co, other = box.company(), box.company()
    who = co.person()
    box.member(other, who.replace("@", "+1@"), status="removed")
    box.request(other.org, who.replace("@", "+2@"), "denied")
    assert await box.press(who, co) == "open"


@pytest.mark.parametrize("bad", ["a\u200db@{d}", "\u0430da@{d}", "a b@{d}", "ada@{d}.", "a@b@{d}",
                                 "a" * 250 + "@{d}"])
async def test_an_address_that_the_console_cannot_take_asks_an_admin(box, bad) -> None:
    """A second try never helps, so the word is never "try again"."""
    co = box.company()
    who = bad.format(d=co.domain)
    assert await box.press(who, co) == "ask-admin"
    assert box.joiners(co) == [] and box.doors == 0


async def test_a_422_of_the_door_asks_an_admin(box) -> None:
    co = box.company()
    box.script[DOOR] = [(422, {"detail": [{"msg": "String should match pattern"}]})]
    assert await box.press(co.person(), co) == "ask-admin"


@pytest.mark.parametrize("listed", [True, False], ids=["console-lists", "console-lists-nobody"])
@pytest.mark.parametrize("where", ["here", "elsewhere"])
async def test_an_invited_row_in_any_company_never_reaches_the_join(box, where, listed) -> None:
    co, other = box.company(), box.company()
    held = co if where == "here" else other
    who = box.member(held, co.person(), status="invited", role="admin")
    if listed:
        box.console_member(held, who, "invited")
    word = await box.press(who, co)
    assert word == ("open" if listed else "ask-admin"), "the invite decides"
    assert box.joiners(co) == [] and box.doors == 0 and box.audits(co) == []
    assert box.row(held, who)[1:3] == (["admin"], None)


async def test_a_row_elsewhere_with_no_mirror_stops_the_write(box) -> None:
    """The landing cannot see that row. The unique index of the table can."""
    co, other = box.company(), box.company()
    who = box.member(other, co.person(), status="active", shadow=False)
    assert await box.press(who, co) == "ask-admin"
    assert box.row(co, who) is None and box.doors == 0
    assert box.row(other, who) == ("active", ["member"], None, None)


# ── What the Console says about the person ──────────────────────────────────


@pytest.mark.parametrize("status", ["active", "removed", "suspended"])
async def test_a_person_whom_the_console_still_lists_here_is_no_yes(box, status) -> None:
    """An admin purged the person, and the Console did not hear."""
    co = box.company()
    who = box.console_member(co, co.person(), status, seated=status == "active")
    assert await box.press(who, co) == "ask-admin"
    assert box.row(co, who) is None and box.doors == 0
    assert box.row(co, who) is None and (await box.sign_in(who))["landing"] != "open"


async def test_a_person_whom_the_console_lists_elsewhere_does_not_join(box) -> None:
    co, other = box.company(), box.company()
    who = box.console_member(other, co.person(), "active")
    assert await box.press(who, co) == "ask-admin"
    assert box.row(co, who) is None and box.doors == 0


@pytest.mark.parametrize("said", [
    NOW_ACTIVE, (409, {"detail": {"reason": "member_removed"}}),
    (409, {"detail": {"reason": "member_suspended"}})], ids=["active", "removed", "suspended"])
async def test_a_door_that_knows_the_person_takes_the_row_back(box, said) -> None:
    """🔴 The row must not stay ``invited``: the next sign-in would open the company."""
    co = box.company()
    who = co.person()
    box.script[DOOR] = [said]
    assert await box.press(who, co) == "ask-admin"
    assert box.row(co, who) == ("removed", [], "domain", "removed")
    assert [a[1] for a in box.audits(co)] == [
        "org.member_joined_by_domain", "org.domain_join_taken_back"]
    box.console_member(co, who, "active")
    assert (await box.sign_in(who))["landing"] == "left"
    assert await box.press(who, co) == "ask-admin"
    assert box.doors == 1


@pytest.mark.parametrize("tab", ["finished", "console-only"])
async def test_a_sign_in_that_finished_the_join_first_keeps_the_person(box, tab) -> None:
    """🔴 The door says "already active" here too. The person is in, and the row
    must not go back."""
    co = box.company()
    who = co.person()
    real = signin_join.tell_console

    async def after_the_other_tab(org: str, email: str) -> Any:
        if tab == "console-only":
            box.console_member(co, who, "active", seated=True)
        else:
            out = await route.resolve_sign_in(
                route.SignInResolveRequest(display_name="Pat", landing=PROVED),
                UserContext(email=who, role=UserRole.EMPLOYEE))
            assert out["landing"] == "open"
        told = await real(org, email)
        assert (told.outcome, told.status) == ("already", "active")
        return told

    box.patch.setattr(signin_join, "tell_console", after_the_other_tab)
    assert await box.press(who, co) == "open"
    assert (box.row(co, who), box.there(co, who)) == (IN, IN_THERE)
    assert [a[1] for a in box.audits(co)] == ["org.member_joined_by_domain"]


async def test_an_outage_after_already_active_keeps_the_row(box) -> None:
    """The second landing knows nothing, so it takes nothing back."""
    co = box.company()
    who = co.person()
    box.script[DOOR] = [NOW_ACTIVE]
    box.script[RESOLVE] = [True, None]
    assert await box.press(who, co) == "try-again"
    assert box.row(co, who) == WAITS


async def test_a_take_back_waits_for_a_promotion_and_keeps_an_active_member(box) -> None:
    co = box.company()
    who = co.person()
    box.member(co, who, status="invited")
    async with tenant_engine_scope(box.dsn):
        with box.ns.admin_engine.connect() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": co.org})
            c.execute(text("UPDATE app_user SET status = 'active' WHERE lower(email) = :e"), {"e": who})
            back = asyncio.create_task(signin_join._take_back(co.org, who, "a test"))
            await asyncio.sleep(1)
            assert not back.done(), "it waits for the lock of the row"
            c.commit()
        await back
    assert box.row(co, who)[:2] == ("active", ["member"])
    assert box.audits(co) == []


async def test_a_take_back_takes_the_locks_in_the_order_of_an_admin_act(box) -> None:
    """An admin act holds the install lock and then writes the member row. The
    take-back must wait at the first lock, or Postgres ends one of the two."""
    co = box.company()
    who = co.person()
    box.member(co, who, status="invited")
    async with tenant_engine_scope(box.dsn):
        with box.ns.admin_engine.connect() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": co.org})
            c.execute(text(_LOCK_SQL), {"key": f"package_install:{co.org}"})
            back = asyncio.create_task(signin_join._take_back(co.org, who, "a test"))
            await asyncio.sleep(1)
            assert not back.done(), "it waits for the install lock"
            await asyncio.to_thread(
                c.execute, text("UPDATE app_user SET updated_at = now() WHERE lower(email) = :e"),
                {"e": who})
            c.commit()
        await back
    assert box.row(co, who)[0] == "removed"
    assert [a[1] for a in box.audits(co)] == ["org.domain_join_taken_back"]


async def test_a_plus_tag_of_a_person_whom_only_the_console_remembers(box) -> None:
    """The real door: the tenant row was purged, and the Console holds `removed`."""
    co = box.company()
    who = box.console_member(co, co.person(), "removed")
    tagged = who.replace("@", "+1@")
    assert await box.press(tagged, co) == "ask-admin"
    assert box.row(co, tagged)[0] == "removed" and box.there(co, tagged) is None


async def test_a_locked_company_takes_nobody(box) -> None:
    co = box.company()
    with box.db.begin() as c:
        c.execute(text("UPDATE organization SET status = 'suspended' WHERE id = CAST(:o AS uuid)"),
                  {"o": co.console_org})
    who = co.person()
    assert await box.press(who, co) == "ask-admin"
    assert box.row(co, who) == WAITS and box.there(co, who) is None


# ── Which company ────────────────────────────────────────────────────────────


async def test_a_company_that_the_console_does_not_know_is_not_ready(box) -> None:
    """``unknown_org`` is no fact about the person, and a later sign-in passes."""
    co = box.company()
    who = co.person()
    unknown = (404, {"detail": {"reason": "unknown_org"}})
    box.script[DOOR] = [unknown, unknown]
    assert await box.press(who, co) == "not-ready"
    assert (await box.sign_in(who))["code"] == "ConsoleUnavailable"
    assert (await box.sign_in(who))["landing"] == "open"


async def test_a_company_with_no_mirror_stamp_is_never_named_to_the_console(box) -> None:
    """The Console can hold ANOTHER company with that slug."""
    co = box.company(mirrored=False)
    who = co.person()
    assert await box.press(who, co) == "not-ready"
    assert box.row(co, who) is None and box.doors == 0
    box.sql(co.org, "UPDATE organization SET console_mirrored_at = now() "
                    "WHERE id = CAST(:org AS uuid)")
    assert await box.press(who, co) == "open"


async def test_an_alias_joins_the_console_company_of_another_slug(box) -> None:
    """Aroh: the tenant slug is not the Console slug, and no stamp exists."""
    slug = f"dewin-{uuid.uuid4().hex[:8]}"
    co = box.company(mirrored=False, console_slug=slug)
    box.patch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{slug}={co.org}")
    who = co.person()
    assert await box.press(who, co) == "open"
    assert (box.row(co, who), box.there(co, who)) == (IN, IN_THERE)


async def test_only_a_company_of_the_servers_list_is_a_choice(box) -> None:
    co, other = box.company(), box.company()
    who = co.person()
    for choice in (other.org, other.slug, co.slug, "%", str(uuid.uuid4())):
        assert await box.press(who, choice) == "not-open"
    _set(box, DOMAIN_JOIN_ORGS=other.org)
    assert await box.press(who, co) == "not-open"
    assert box.row(co, who) is None and box.row(other, who) is None and box.doors == 0


async def test_a_switch_that_goes_off_during_the_press_stops_it(box) -> None:
    co = box.company()
    who = co.person()
    real = signin_join.companies_open_to_domain

    async def then_off(email: str) -> Any:
        found = await real(email)
        box.sql(co.org, "UPDATE organization_domain SET join_mode = 'off' WHERE domain = :d",
                d=co.domain)
        return found

    box.patch.setattr(signin_join, "companies_open_to_domain", then_off)
    assert await box.press(who, co) == "not-open"
    assert box.row(co, who) is None


async def test_two_companies_of_one_domain_and_the_person_picks(box) -> None:
    first = box.company()
    second = box.company(domain=first.domain)
    who = first.person()
    assert await box.press(who, second) == "open"
    assert box.row(second, who) == IN and box.row(first, who) is None
    assert await box.press(who, first) == "open", "the answer of the row that exists"
    assert box.row(first, who) is None


# ── The proof, the flags and the wiring ──────────────────────────────────────


@pytest.mark.parametrize("claims", [
    {"provider": "google"}, {"provider": "google", "email_verified": "true"},
    {"provider": "microsoft-entra-id", "xms_edov": 1}, {"provider": "github"}])
async def test_no_proof_names_no_company_and_writes_nothing(box, claims) -> None:
    co = box.company()
    who = co.person()

    async def never(*_: Any) -> Any:
        raise AssertionError("the list names an owner, so it needs a proof")

    box.patch.setattr(signin_join, "companies_open_to_domain", never)
    assert await box.press(who, co, claims) == "sign-in-again"
    assert box.asked == [] and box.row(co, who) is None


@pytest.mark.parametrize("off", [{"DOMAIN_JOIN_ORGS": ""}, {"SIGNIN_LANDING_ENABLED": "false"},
                                 {"SIGNIN_LANDING_ENABLED": "1"}])
async def test_with_a_flag_off_the_door_is_not_there(box, off) -> None:
    co = box.company()
    who = co.person()
    _set(box, **off)
    with pytest.raises(HTTPException) as refused:
        await box.press(who, co)
    assert refused.value.status_code == 404
    assert box.asked == [] and box.row(co, who) is None


async def test_a_box_that_lost_its_console_key_writes_nothing(box) -> None:
    co = box.company()
    who = co.person()
    _set(box, CUSTOMER_CONSOLE_DEPLOYMENT_KEY="")
    assert await box.press(who, co) == "try-again"
    assert box.row(co, who) is None


async def test_a_dev_box_with_no_console_joins_on_the_tenant_plane(box) -> None:
    co = box.company(mirrored=False)
    who = co.person()
    _set(box, CUSTOMER_CONSOLE_DEPLOYMENT_KEY="", ACB_ENV="dev")
    assert await box.press(who, co) == "open"
    assert box.row(co, who) == IN and box.asked == []


async def test_a_console_outage_before_the_write_writes_nothing(box) -> None:
    co = box.company()
    who = co.person()
    box.script[RESOLVE] = [None]
    assert await box.press(who, co) == "try-again"
    assert box.row(co, who) is None


# ── The admin invite of the same moment, and the locks ──────────────────────


def _admin(co: Company) -> UserContext:
    return UserContext(
        email=co.owner, role=UserRole.EMPLOYEE, organization_id=co.org,
        access=EffectiveAccess(roles=frozenset({"owner"}), role_granted=frozenset({"*"})))


async def _invite(co: Company, email: str, hold: asyncio.Event | None = None,
                  written: asyncio.Event | None = None) -> None:
    async with tenant_session(co.org) as db:
        await provision_member(db, co.org, email=email, display_name="By Admin", roles=["admin"],
                               admin=_admin(co), status="invited")
        if written:
            written.set()
        if hold:
            await hold.wait()


async def test_an_admin_invite_inside_the_press_keeps_its_role(box) -> None:
    """The invite commits after the check of the join, and before its write."""
    co = box.company()
    who = co.person()
    real = signin_join.joins_today

    async def then_invited(db: Any, org: str) -> int:
        count = await real(db, org)
        await _invite(co, who)
        box.console_member(co, who, "invited")
        return count

    box.patch.setattr(signin_join, "joins_today", then_invited)
    assert await box.press(who, co) == "open"
    assert box.row(co, who) == ("active", ["admin"], None, "active")
    assert box.doors == 0 and box.audits(co) == []


async def test_an_open_invite_that_commits_during_the_write_keeps_its_role(box) -> None:
    """The INSERT of the join waits for the invite, and then writes nothing."""
    co = box.company()
    who = co.person()
    async with tenant_engine_scope(box.dsn):
        hold, written = asyncio.Event(), asyncio.Event()
        invite = asyncio.create_task(_invite(co, who, hold, written))
        await asyncio.wait_for(written.wait(), 20)
        press = asyncio.create_task(box._press(who, co))
        assert (await asyncio.wait({press}, timeout=3))[1] == {press}, "it waits for the invite"
        hold.set()
        await invite
        # The Console did not hear of the invite yet, so the word is "try again".
        assert await asyncio.wait_for(press, 30) == "try-again"
    assert box.row(co, who) == ("invited", ["admin"], None, "invited")
    assert box.doors == 0 and box.audits(co) == []


async def test_an_invite_after_the_join_sets_its_own_role(box) -> None:
    co = box.company()
    who = co.person()
    box.script[DOOR] = [None]
    assert await box.press(who, co) == "try-again"
    async with tenant_engine_scope(box.dsn):
        await _invite(co, who)
    assert box.row(co, who)[:2] == ("invited", ["admin"])
    assert (await box.sign_in(who))["landing"] == "open"
    assert box.row(co, who)[:2] == ("active", ["admin"])


async def test_the_company_row_is_the_first_lock(box) -> None:
    """A holder of the company row stops the join before it reads the count."""
    co = box.company()
    counted: list[int] = []
    real = signin_join.joins_today

    async def count(db: Any, org: str) -> int:
        counted.append(1)
        return await real(db, org)

    box.patch.setattr(signin_join, "joins_today", count)
    async with tenant_engine_scope(box.dsn):
        with box.ns.admin_engine.begin() as held:
            held.execute(text("SELECT 1 FROM organization WHERE id = CAST(:o AS uuid) "
                              "FOR NO KEY UPDATE"), {"o": co.org})
            press = asyncio.create_task(box._press(co.person(), co))
            assert (await asyncio.wait({press}, timeout=3))[1] == {press}
            assert counted == []
        assert await asyncio.wait_for(press, 30) == "open"


async def test_joins_invites_and_a_purge_together_do_not_deadlock(box) -> None:
    co = box.company()
    leavers = [box.member(co, co.person("gone")) for _ in range(3)]
    joiners, invited = [co.person() for _ in range(4)], [co.person() for _ in range(3)]

    async def purge(email: str) -> str:
        async with tenant_session(co.org) as db:
            member = await find_member(db, co.org, email)
            await members.purge_member_rows(db, co.org, member, actor_email=co.owner)
        return "purged"

    async with tenant_engine_scope(box.dsn):
        done = await asyncio.wait_for(asyncio.gather(
            *(box._press(e, co) for e in joiners), *(_invite(co, e) for e in invited),
            *(purge(e) for e in leavers), *(_invite(co, e) for e in joiners[:2])), 90)
    assert [d for d in done if d == "purged"] == ["purged"] * 3
    assert all(box.row(co, e) is None for e in leavers)
    assert all(box.row(co, e)[1] == ["admin"] for e in invited + joiners[:2])
    assert all(box.row(co, e) == IN for e in joiners[2:])


# ── Small rules on a real database ───────────────────────────────────────────


async def test_the_knock_of_the_person_leaves_the_queue(box) -> None:
    co = box.company()
    who, other = co.person(), co.person()
    box.request(co.org, who)
    box.request(co.org, other)
    assert await box.press(who, co) == "open"
    assert dict((e, s) for e, s, _ in box.requests(co.org)) == {who: "approved", other: "pending"}


async def test_a_lost_mirror_is_repaired_by_a_second_press(box) -> None:
    co = box.company()
    who = co.person()
    box.script[DOOR] = [None]
    assert await box.press(who, co) == "try-again"
    box.sql(co.org, "DELETE FROM user_identity WHERE lower(email) = :e", e=who)
    await box.press(who, co)
    assert (await box.sign_in(who))["landing"] == "open"
    assert (box.row(co, who), box.there(co, who)) == (IN, IN_THERE)


def test_the_two_planes_fold_an_address_in_one_way() -> None:
    from customer_console import store

    assert _untagged_sql("x") == store._untagged_sql("x")


def test_the_column_is_nullable_with_no_default(promoted) -> None:  # noqa: F811
    with promoted.admin_engine.connect() as c:
        assert tuple(c.execute(text(
            "SELECT is_nullable, column_default, data_type FROM information_schema.columns "
            "WHERE table_name = 'app_user' AND column_name = 'joined_by'")).one()) == (
                "YES", None, "text")
        assert c.execute(text("SELECT count(*) FROM app_user WHERE joined_by IS NOT NULL "
                              "AND joined_by <> 'domain'")).scalar_one() == 0


# ── The list of the join screen (SGN-4d-1, task 7269) ────────────────────────

NOBODY = {"answer": "none", "companies": []}


@pytest.fixture
def statements():
    """Each SQL statement of both planes. A list that only reads sends SELECTs."""
    sent: list[str] = []

    def note(_c: Any, _cur: Any, sql: str, *_: Any) -> None:
        sent.append(" ".join(sql.split()))

    event.listen(Engine, "before_cursor_execute", note)
    yield sent
    event.remove(Engine, "before_cursor_execute", note)


def _reads(sql: str) -> bool:
    if sql.upper().startswith("WITH "):  # a CTE can write too
        return not re.search(r"\b(INSERT|UPDATE|DELETE)\b", sql, re.I)
    return sql.upper().startswith(("SELECT", "SET LOCAL", "SHOW"))


def _only_reads(sent: list[str]) -> bool:
    return bool(sent) and all(map(_reads, sent))


@pytest.mark.parametrize("claims", [
    PROVED, {"provider": "microsoft-entra-id", "xms_edov": True}, {"provider": "resend"}],
    ids=["google", "microsoft", "code"])
async def test_the_list_names_the_company_and_writes_nothing(box, statements, claims) -> None:
    co = box.company()
    box.member(co, co.person())
    who = co.person()
    before = box.seats(co)
    statements.clear()
    assert await box.list(who.upper(), claims) == {"answer": "choose", "companies": [
        {"id": co.org, "name": co.slug, "owner": co.owner, "members": 2}]}
    assert _only_reads(statements), statements
    assert box.asked == [CHECK], "it never asks the resolve, which takes a seat"
    assert (box.row(co, who), box.there(co, who), box.seats(co)) == (None, None, before)
    # The id is the choice that the press takes.
    assert await box.press(who, co.org, claims) == "open"
    assert await box.list(who, claims) == NOBODY, "a member has nothing to join"


async def test_the_list_puts_the_largest_company_first_and_stops_at_five(box) -> None:
    domain = f"sgn4d-{uuid.uuid4().hex[:8]}.example"
    made = [box.company(domain=domain) for _ in range(6)]
    for _ in range(2):
        box.member(made[5], made[5].person())
    said = await box.list(f"p@{domain}")
    assert [c["id"] for c in said["companies"]] == [made[5].org, *(c.org for c in made[:4])]


@pytest.mark.parametrize("where", ["here", "elsewhere"])
@pytest.mark.parametrize("status", ["active", "invited", "suspended", "removed"])
async def test_a_member_row_of_any_status_gives_no_list(box, statements, status, where) -> None:
    co, other = box.company(), box.company()
    home = co if where == "here" else other
    who = box.member(home, co.person(), status=status)
    before = box.row(home, who)
    statements.clear()
    assert await box.list(who) == NOBODY
    assert _only_reads(statements), statements
    assert box.asked == [], "the row is the answer, so nothing asks the Console"
    assert box.row(home, who) == before, "an invited row becomes active at a sign-in only (D50.3)"


@pytest.mark.parametrize("status", ["active", "invited", "removed", "suspended"])
async def test_a_company_on_the_console_gives_no_list_and_takes_no_seat(
        box, statements, status) -> None:
    co, other = box.company(), box.company()
    who = box.console_member(other, co.person(), status)
    statements.clear()
    assert await box.list(who) == NOBODY
    assert _only_reads(statements), statements
    assert box.asked == [CHECK]
    # A resolve here would give `("active", "member", 1)` for the invited person.
    assert box.there(other, who) == (status, "member", 0)


async def test_a_company_that_the_console_locks_is_still_a_company(box) -> None:
    co, other = box.company(), box.company()
    who = box.console_member(other, co.person(), "active")
    with box.db.begin() as c:
        c.execute(text("UPDATE organization SET status = 'deleted' WHERE id = CAST(:o AS uuid)"),
                  {"o": other.console_org})
    assert await box.list(who) == NOBODY


@pytest.mark.parametrize("bad", ["\u0430da@{d}", "a b@{d}", "a@b@{d}", "a" * 250 + "@{d}"])
async def test_an_address_that_the_press_always_refuses_reads_no_name(box, statements, bad) -> None:
    co = box.company()
    who = bad.format(d=co.domain)
    assert await box.press(who, co) == "ask-admin"
    box.asked.clear()
    statements.clear()
    assert await box.list(who) == NOBODY
    assert statements == [] and box.asked == []


async def test_a_stranger_at_the_real_app_leaves_the_knock_and_nothing_else(box, statements) -> None:
    """The route writes nothing. The sign-in dependency of the app runs first, and
    it files the request of a stranger, as on each other route."""
    from gateway.main import app

    co = box.company()
    who = co.person()
    _set(box, GATEWAY_INTERNAL_TOKEN="sgn4d-internal-token")
    statements.clear()
    async with tenant_engine_scope(box.dsn), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gw") as http:
        said = await http.post("/signin/companies", json={"landing": PROVED}, headers={
            "Authorization": "Bearer sgn4d-internal-token", "X-User-Email": who})
    assert (said.status_code, said.json()["answer"]) == (200, "choose"), said.text
    writes = [s for s in statements if not _reads(s)]
    assert len(writes) == 1 and writes[0].startswith("INSERT INTO access_request"), writes
    assert box.requests(co.org) == [(who, "pending", "")]
    assert (box.row(co, who), box.there(co, who), box.asked) == (None, None, [CHECK])


async def test_no_open_company_asks_nobody(box) -> None:
    assert await box.list(f"p@sgn4d-{uuid.uuid4().hex[:8]}.example") == NOBODY
    assert await box.list("p@gmail.com") == NOBODY
    assert box.asked == []


@pytest.mark.parametrize("claims", [
    {"provider": "google"}, {"provider": "google", "email_verified": "true"},
    {"provider": "microsoft-entra-id", "email_verified": True}, {"provider": "github"}, {}])
async def test_a_list_with_no_proof_reads_nothing(box, statements, claims) -> None:
    who = box.company().person()
    statements.clear()
    async with tenant_engine_scope(box.dsn):
        said = await route.companies_to_join(
            route.CompaniesRequest(landing=claims), UserContext(email=who, role=UserRole.EMPLOYEE))
    assert said == {"answer": "sign-in-again", "companies": []}
    assert statements == [] and box.asked == []


@pytest.mark.parametrize("broken", ["_PERSON_ORGS_SQL", "_JOIN_ORGS_FOR_DOMAIN_SQL",
                                    "_ACTIVE_OWNER_SQL"])
async def test_a_database_fault_is_a_503_and_never_an_empty_list(box, broken) -> None:
    who = box.company().person()
    box.patch.setattr(access_mod, broken, "SELECT * FROM no_such_table")
    with pytest.raises(HTTPException) as fault:
        await box.list(who)
    assert fault.value.status_code == 503


@pytest.mark.parametrize("said", [
    None, (500, {}), (401, {}), (429, {}), (403, {"detail": "deployment key lacks the resolve"}),
    (404, {"detail": "Not Found"}), (200, {}), (200, {"listed": "no"}), (200, {"organizations": []})])
async def test_a_console_fault_is_a_503_and_never_an_empty_list(box, said) -> None:
    who = box.company().person()
    box.script[CHECK] = [said]
    with pytest.raises(HTTPException) as fault:
        await box.list(who)
    assert fault.value.status_code == 503
    assert box.asked == [CHECK], "an older Console is a fault, and no second door is tried"


async def test_the_list_of_a_box_with_no_console(box) -> None:
    co = box.company()
    who = co.person()
    _set(box, CUSTOMER_CONSOLE_DEPLOYMENT_KEY="")
    with pytest.raises(HTTPException) as fault:
        await box.list(who)
    assert fault.value.status_code == 503
    _set(box, ACB_ENV="dev")
    assert [c["id"] for c in (await box.list(who))["companies"]] == [co.org]


@pytest.mark.parametrize("off", [{"DOMAIN_JOIN_ORGS": ""}, {"SIGNIN_LANDING_ENABLED": "false"}])
async def test_with_a_flag_off_the_list_is_not_there(box, off) -> None:
    who = box.company().person()
    _set(box, **off)
    with pytest.raises(HTTPException) as refused:
        await box.list(who)
    assert refused.value.status_code == 404 and box.asked == []
