"""SGN-1 (task 6614): the landing decision at sign-in, on a real database (R8).

Spec: ``project-docs/specs/signin_and_joining.md`` §3.0, §4.1 and §4.8.

🔴 The product connects as ``acb_app_h3rls``, a role that RLS binds. A superuser
would hide the main bug of this slice: an unbound read of ``app_user`` returns
zero rows, and each member then reads as "nobody"
(``test_the_role_of_this_suite_is_bound_by_rls`` proves the posture).

The Console is a real ``httpx`` client over a mock transport, so each test can
count the calls. A call of the resolve is a seat, so "no call" is a claim.

Mutations, and the test that goes red for each one. All 18 were run on
2026-12-24 at f6b4320d8b against a real database, and each one was killed:

| # | Mutation | Test that fails |
|---|---|---|
| M1 | read ``app_user`` unbound in ``read_person_row`` | ``test_an_active_member_opens_the_company`` |
| M2 | pass ``signup_eligible`` through on a refusal | ``test_no_console_org_never_opens_the_funnel_for_a_member`` |
| M3 | skip the second read after the resolve | ``test_a_lost_shadow_row_is_not_no_person`` |
| M4 | a failed read answers "no row" | ``test_a_failed_read_refuses`` |
| M5 | skip the org check of the Console answer | ``test_another_console_org_refuses_and_writes_nothing`` |
| M6 | report open without the read after the promotion | ``test_a_failed_promotion_does_not_open_the_company`` |
| M7 | run the seat step for a suspended or removed row | ``test_a_paused_or_removed_person_makes_no_seat_step`` |
| M8 | accept a truthy proof | ``test_no_proof_refuses_each_case`` |
| M9 | let an unwired box decide when it is not dev | ``test_an_unwired_box_refuses_unless_dev`` |
| M10 | the alias is not read by the cache write | ``test_an_alias_reaches_the_tenant_org`` |
| M11 | the sweep ignores the alias | ``test_the_sweep_treats_an_alias_as_local`` |
| M12 | the gateway ignores its flag | ``test_a_gateway_with_the_flag_off_asks_nothing`` |
| M13 | use a cached answer of another org | ``test_a_cached_answer_for_another_org_is_not_used`` |
| M14 | admit an answer with no seat | ``test_a_console_answer_with_no_seat_refuses`` |
| M15 | the first resolve asks for no seat | ``test_a_lost_shadow_row_does_not_cache_an_answer_with_no_seat`` |
| M16 | "no seat" keeps the older admission | ``test_no_seat_forgets_an_older_admission`` |
| M17 | open with no read of the request gate | ``test_an_active_member_with_an_invited_shadow_is_repaired`` |
| M18 | open when the repair failed | ``test_a_shut_gate_is_never_open`` |
"""
from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

import acb_auth.access as access_mod
import acb_auth.landing as landing_mod
from acb_auth import console_resolve
from acb_auth.landing import SignInClaims, proof_refusal
from acb_auth.roles import UserContext, UserRole
from acb_common.settings import get_settings
from gateway.routes import signin as route
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_deployment_resolve_cache import FakeConsole, _answer
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

ROOT = Path(__file__).resolve().parents[2]
PROVED = {"provider": "google", "email_verified": True}
SLUG_A, SLUG_B = "h3rls-a", "h3rls-b"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_signin_landing_r8.py" in r8_lists.must_run()


# ── The world ───────────────────────────────────────────────────────────────


class World:
    """Two tenant orgs, a scripted Console, and the route as the BFF calls it."""

    def __init__(self, ns, console: FakeConsole) -> None:
        self.ns, self.console = ns, console
        self.org_a, self.org_b = ns.org_a, ns.org_b
        self.made: list[str] = []
        self.dsn = ns.app_url.render_as_string(hide_password=False)

    def person(self, status: str | None, *, org: str | None = None,
               shadow: str | None = "same") -> str:
        """An address, with an ``app_user`` row of *status* and a shadow row."""
        email = f"sgn.{uuid.uuid4().hex[:10]}@sgn.test"
        self.made.append(email)
        org = org or self.org_a
        shadow = status if shadow == "same" else shadow
        with self.ns.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            if status:
                c.execute(text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid))"),
                    {"e": email, "s": status, "o": org})
            if shadow:
                uid = c.execute(text(
                    "INSERT INTO user_identity (email, display_name) VALUES (:e, '') RETURNING id"),
                    {"e": email}).scalar_one()
                c.execute(text(
                    "INSERT INTO org_membership (organization_id, user_id, status) "
                    "VALUES (CAST(:o AS uuid), :u, :s)"), {"o": org, "u": uid, "s": shadow})
        return email

    def status(self, email: str) -> str | None:
        with self.ns.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": self.org_a})
            return c.execute(text("SELECT status FROM app_user WHERE lower(email) = :e"),
                             {"e": email}).scalar()

    def shadow(self, email: str) -> list[tuple]:
        """``(org, status, resolved_at)`` of each shadow row of the address."""
        with self.ns.admin_engine.connect() as c:
            return [tuple(r) for r in c.execute(text(
                "SELECT m.organization_id::text, m.status, m.resolved_at FROM user_identity ui "
                "JOIN org_membership m ON m.user_id = ui.id WHERE lower(ui.email) = :e "
                "ORDER BY 1"), {"e": email})]

    def tenant_facts(self, email: str) -> tuple:
        """All that a landing may write in the tenant plane for this address."""
        with self.ns.admin_engine.connect() as c:
            orgs = [tuple(r) for r in c.execute(text(
                "SELECT id::text, registry_status, registry_capabilities::text, updated_at "
                "FROM organization ORDER BY 1"))]
        return self.status(email), self.shadow(email), orgs

    async def land(self, email: str, claims: dict | None = None) -> dict:
        """One landing call, as ``auth.ts`` makes it."""
        return await self.call(email, {"display_name": "P", "landing": claims or PROVED})

    async def call(self, email: str, body: dict) -> dict:
        async with tenant_engine_scope(self.dsn):
            return await route.resolve_sign_in(
                route.SignInResolveRequest(**body),
                UserContext(email=email, role=UserRole.EMPLOYEE))

    @property
    def asked(self) -> int:
        return len(self.console.requests)


def _wire(monkeypatch, *, wired: bool = True, env: str = "prod", flag: str = "true",
          signup: str = "true") -> None:
    if wired:
        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "https://console.invalid")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", "cc_depl_fixture_notarealsecret")
    else:
        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", "")
    monkeypatch.setenv("ACB_ENV", env)
    monkeypatch.setenv("SIGNIN_LANDING_ENABLED", flag)
    monkeypatch.setenv("SELF_SERVE_SIGNUP_ENABLED", signup)
    get_settings.cache_clear()


@pytest.fixture(params=["", "1"], ids=["cutover-off", "cutover-on"])
def cutover(request, monkeypatch):
    monkeypatch.setenv("IDENTITY_CUTOVER", request.param)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811 — a fixture
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    console = FakeConsole()
    monkeypatch.setattr(console_resolve, "_new_http_client", console.client)
    _wire(monkeypatch)
    console_resolve.invalidate()
    w = World(promoted, console)
    yield w
    console_resolve.invalidate()
    get_settings.cache_clear()
    for org in (w.org_a, w.org_b):
        with promoted.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            for e in w.made:
                c.execute(text("DELETE FROM app_user WHERE lower(email) = :e"), {"e": e})
                c.execute(text("DELETE FROM user_identity WHERE lower(email) = :e"), {"e": e})


# ── The posture ─────────────────────────────────────────────────────────────


@_DB_GATE
def test_the_role_of_this_suite_is_bound_by_rls(world) -> None:
    email = world.person("active")
    eng = create_engine(world.ns.app_url, future=True)
    try:
        with eng.connect() as c:
            assert c.execute(text("SELECT count(*) FROM app_user WHERE lower(email) = :e"),
                             {"e": email}).scalar() == 0
    finally:
        eng.dispose()


# ── Cases 1 and 2: the company opens ────────────────────────────────────────


@_DB_GATE
async def test_an_active_member_opens_the_company(world, cutover) -> None:
    email = world.person("active")
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert out == {"admit": True, "code": None, "source": "console",
                   "signup_eligible": False, "landing": "open"}
    assert world.asked == 1, "the seat step runs once"
    assert world.status(email) == "active"


@_DB_GATE
async def test_an_invited_member_becomes_active_and_the_company_opens(world, cutover) -> None:
    email = world.person("invited")
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")
    assert world.status(email) == "active"
    assert [(o, s) for o, s, _ in world.shadow(email)] == [(world.org_a, "active")]
    assert world.asked == 1


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_a_lost_shadow_row_is_not_no_person(world, cutover, status) -> None:
    """T3. The mirror is best effort. The resolve repairs the row, so the
    landing reads again before it says "no person"."""
    email = world.person(status, shadow=None)
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")
    assert world.status(email) == "active"


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
@pytest.mark.parametrize("alias", [None, "other-name"])
async def test_the_seat_step_names_the_org_of_the_person_row(
    world, monkeypatch, status, alias
) -> None:
    """Task 7079. The name comes from the person row, and never from the request."""
    if alias:
        monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{alias}={world.org_a}")
    email = world.person(status)
    world.console.answers(_answer(alias or SLUG_A))
    assert (await world.land(email))["admit"]
    [request] = world.console.requests
    assert request.headers["x-cc-session-org"] == (alias or SLUG_A)


@_DB_GATE
async def test_with_no_slug_the_seat_step_names_nobody(world, monkeypatch) -> None:
    async def down(org_id: str) -> str | None:
        raise RuntimeError("the directory is down")

    monkeypatch.setattr(access_mod, "org_slug_of", down)
    email = world.person("active")
    world.console.answers(_answer(SLUG_A))
    assert (await world.land(email))["admit"]
    assert "x-cc-session-org" not in world.console.requests[0].headers


# ── Case 3 and the lifecycle refusals ───────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_no_free_seat_refuses_and_the_row_does_not_change(world, status) -> None:
    email = world.person(status)
    world.console.is_at_cap()
    before = world.tenant_facts(email)
    out = await world.land(email)
    assert out == {"admit": False, "code": "AccessDenied", "source": "console-error",
                   "signup_eligible": False, "landing": "refused"}
    assert world.tenant_facts(email) == before


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited", None])
async def test_a_console_refusal_refuses(world, status) -> None:
    email = world.person(status)
    world.console.refuses("deleted")
    out = await world.land(email)
    assert (out["admit"], out["code"], out["signup_eligible"]) == (False, "AccessDenied", False)
    assert world.status(email) == status


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited", None])
async def test_a_console_outage_refuses(world, status) -> None:
    email = world.person(status)
    world.console.goes_dark()
    out = await world.land(email)
    assert (out["admit"], out["code"]) == (False, "ConsoleUnavailable")
    assert world.status(email) == status


@_DB_GATE
async def test_an_outage_admits_a_member_that_the_console_admitted_before(world) -> None:
    email = world.person("active")
    world.console.answers(_answer(SLUG_A))
    assert (await world.land(email))["admit"]
    console_resolve.invalidate()
    world.console.goes_dark()
    assert (await world.land(email))["source"] == "cache-fresh"


def _seatless(*, write_seats: bool = True) -> dict:
    return {**_answer(SLUG_A, write_seats=write_seats), "seat": "not_allocated"}


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_a_console_answer_with_no_seat_refuses(world, status) -> None:
    """The Console answers 200 for a person whose Console membership is removed
    or suspended, and it gives no seat. That is case 3."""
    email = world.person(status)
    world.console.answers(_seatless())
    before = world.tenant_facts(email)
    out = await world.land(email)
    assert out == {"admit": False, "code": "AccessDenied", "source": "console-no-seat",
                   "signup_eligible": False, "landing": "refused"}
    assert world.tenant_facts(email) == before
    # Nothing was cached, so an outage does not admit the person either.
    world.console.goes_dark()
    assert (await world.land(email))["admit"] is False


@_DB_GATE
async def test_no_seat_forgets_an_older_admission(world) -> None:
    """An admission older than the TTL, then a "no seat", then an outage."""
    email = world.person("active")
    world.console.answers(_answer(SLUG_A))
    assert (await world.land(email))["admit"]
    with world.ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE org_membership SET resolved_at = now() - interval '2 hours' WHERE user_id = "
            "(SELECT id FROM user_identity WHERE lower(email) = :e)"), {"e": email})
    console_resolve.invalidate()
    world.console.answers(_seatless())
    assert (await world.land(email))["source"] == "console-no-seat"
    world.console.goes_dark()
    assert (await world.land(email))["code"] == "ConsoleUnavailable"


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_a_lost_shadow_row_does_not_cache_an_answer_with_no_seat(world, status) -> None:
    """The first resolve of this path knows no tenant org. It must not cache an
    admission that the second one then reads as fresh."""
    email = world.person(status, shadow=None)
    world.console.answers(_seatless())
    out = await world.land(email)
    assert (out["admit"], out["source"]) == (False, "console-no-seat")
    assert world.status(email) == status


@_DB_GATE
async def test_a_company_that_locks_seats_still_admits_its_member(world) -> None:
    email = world.person("active")
    world.console.answers(_seatless(write_seats=False))
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")


@_DB_GATE
async def test_the_old_path_still_admits_an_answer_with_no_seat(world) -> None:
    """The rule belongs to the landing. A call with no marker does not change."""
    email = world.person("active")
    world.console.answers(_seatless())
    assert (await world.call(email, {"display_name": "P"}))["admit"] is True


# ── Cases 4 and 5 ───────────────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize(("status", "case"), [("suspended", "paused"), ("removed", "left")])
async def test_a_paused_or_removed_person_makes_no_seat_step(world, cutover, status, case) -> None:
    """The Console would admit them (G6). The landing reads the row first, and
    starts a session with no company (reading A2)."""
    email = world.person(status)
    world.console.answers(_answer(SLUG_A))
    before = world.tenant_facts(email)
    out = await world.land(email)
    assert out == {"admit": True, "code": None, "source": "tenant-row",
                   "signup_eligible": False, "landing": case}
    assert world.asked == 0, "a resolve takes a seat"
    assert world.tenant_facts(email) == before


@_DB_GATE
async def test_the_app_user_row_wins_over_a_stale_shadow(world) -> None:
    """The shadow says active, and the authoritative row says removed."""
    email = world.person("removed", shadow="active")
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert out["landing"] == "left"
    assert world.asked == 0


# ── Cases 7 and 8, and the funnel ───────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize(("signup", "case"), [("true", "new-company"), ("", "no-company")])
async def test_a_person_with_no_row_gets_no_company(world, monkeypatch, signup, case) -> None:
    _wire(monkeypatch, signup=signup)
    email = world.person(None)
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, case)
    assert out["signup_eligible"] is (case == "new-company")
    assert world.asked == 1
    assert world.shadow(email) == []


@_DB_GATE
async def test_a_listed_person_with_no_tenant_row_is_not_offered_a_new_company(world) -> None:
    email = world.person(None)
    world.console.answers(_answer("not-on-this-box"))
    out = await world.land(email)
    assert (out["admit"], out["landing"], out["signup_eligible"]) == (True, "no-company", False)


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
async def test_no_console_org_never_opens_the_funnel_for_a_member(world, cutover, status) -> None:
    """🔴 T1. The Console lists no org, and the tenant plane holds the person.
    An org-less session would open the company with no seat, because the
    gateway gates on the tenant row only."""
    email = world.person(status)
    world.console.answers_empty()
    out = await world.land(email)
    assert out["admit"] is False
    assert out["signup_eligible"] is False
    assert out["landing"] == "refused"
    assert world.status(email) == status


@_DB_GATE
async def test_a_failed_read_refuses(world, monkeypatch) -> None:
    """A failed read is not "no row": case 7 would open the funnel."""
    email = world.person("active")
    world.console.answers_empty()

    def _broken(*_a, **_k):
        raise RuntimeError("database down")

    monkeypatch.setattr(access_mod, "tenant_session", _broken)
    out = await world.land(email)
    assert (out["admit"], out["code"], out["signup_eligible"]) == (
        False, "ConsoleUnavailable", False)
    assert world.asked == 0


# ── Reading A4: the two planes name two orgs ────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited"])
@pytest.mark.parametrize("slug", [SLUG_B, "not-on-this-box"])
async def test_another_console_org_refuses_and_writes_nothing(world, status, slug) -> None:
    email = world.person(status)
    world.console.answers(_answer(slug))
    before = world.tenant_facts(email)
    out = await world.land(email)
    assert (out["admit"], out["code"], out["source"]) == (
        False, "ConsoleUnavailable", "org-mismatch")
    assert world.tenant_facts(email) == before


@_DB_GATE
async def test_a_cached_answer_for_another_org_is_not_used(world) -> None:
    """The cache holds org B. The person's row is in org A, so the box asks."""
    email = world.person("active")
    with world.ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_id, status, resolved_at) "
            "SELECT CAST(:o AS uuid), id, 'active', now() FROM user_identity "
            "WHERE lower(email) = :e"), {"o": world.org_b, "e": email})
    world.console.goes_dark()
    out = await world.land(email)
    assert (out["admit"], out["code"]) == (False, "ConsoleUnavailable")


# ── The promotion ───────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_failed_promotion_does_not_open_the_company(world, monkeypatch) -> None:
    async def _silent(**_k):
        return None

    monkeypatch.setattr(landing_mod, "promote_invited_member", _silent)
    email = world.person("invited")
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert (out["admit"], out["source"]) == (False, "promotion-failed")
    assert world.status(email) == "invited"


@_DB_GATE
async def test_an_active_member_with_an_invited_shadow_is_repaired(world, cutover) -> None:
    """One failed mirror at an older promotion. With the cutover on, the gate of
    each request reads the shadow, so an "open" with no repair is a lock-out."""
    email = world.person("active", shadow="invited")
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")
    if access_mod.identity_cutover_enabled():
        assert [(o, s) for o, s, _ in world.shadow(email)] == [(world.org_a, "active")]
        async with tenant_engine_scope(world.dsn):
            assert (await access_mod.resolve_identity(email))[1] == world.org_a


@_DB_GATE
async def test_a_shut_gate_is_never_open(world, monkeypatch) -> None:
    """The repair fails, so the next request would find no company."""
    async def _silent(**_k):
        return None

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setattr(landing_mod, "promote_invited_member", _silent)
    email = world.person("active", shadow="invited")
    world.console.answers(_answer(SLUG_A))
    out = await world.land(email)
    assert (out["admit"], out["source"]) == (False, "promotion-failed")


# ── The proof (case 0) ──────────────────────────────────────────────────────

NOT_PROVED = [
    ({"provider": "google"}, "EmailUnverified"),
    ({"provider": "google", "email_verified": False}, "EmailUnverified"),
    ({"provider": "google", "email_verified": "true"}, "EmailUnverified"),
    ({"provider": "google", "email_verified": 1}, "EmailUnverified"),
    ({"provider": "google", "xms_edov": True}, "EmailUnverified"),
    ({"provider": "microsoft-entra-id"}, "EntraDomainUnverified"),
    ({"provider": "microsoft-entra-id", "xms_edov": "true"}, "EntraDomainUnverified"),
    ({"provider": "microsoft-entra-id", "xms_edov": 1}, "EntraDomainUnverified"),
    ({"provider": "microsoft-entra-id", "email_verified": True}, "EntraDomainUnverified"),
    ({"provider": "github", "email_verified": True, "xms_edov": True}, "ConsoleUnavailable"),
    ({"email_verified": True, "xms_edov": True}, "ConsoleUnavailable"),
    ({"provider": ["google"], "email_verified": True}, "ConsoleUnavailable"),
]


@_DB_GATE
@pytest.mark.parametrize("status", ["active", "invited", "suspended", "removed", None])
async def test_no_proof_refuses_each_case(world, status) -> None:
    email = world.person(status)
    world.console.answers(_answer(SLUG_A))
    before = world.tenant_facts(email)
    for claims, code in NOT_PROVED:
        out = await world.land(email, claims)
        assert (out["admit"], out["code"], out["landing"], out["signup_eligible"]) == (
            False, code, "unproved", False), claims
    # A claims object with nothing in it is still a landing call.
    empty = await world.call(email, {"landing": {}})
    assert (empty["admit"], empty["landing"]) == (False, "unproved")
    assert world.asked == 0
    assert world.tenant_facts(email) == before


def test_the_three_proofs() -> None:
    assert proof_refusal(SignInClaims("google", True)) is None
    assert proof_refusal(SignInClaims("microsoft-entra-id", None, True)) is None
    assert proof_refusal(SignInClaims("resend")) is None


@pytest.mark.parametrize(("claims", "code"), NOT_PROVED)
def test_everything_else_is_not_a_proof(claims, code) -> None:
    assert proof_refusal(SignInClaims(**claims)) == code


# ── A box with no Console ───────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("env", ["prod", "staging"])
@pytest.mark.parametrize("status", ["active", "invited", "suspended", "removed", None])
async def test_an_unwired_box_refuses_unless_dev(world, monkeypatch, env, status) -> None:
    _wire(monkeypatch, wired=False, env=env)
    email = world.person(status)
    out = await world.land(email)
    assert (out["admit"], out["code"], out["source"]) == (False, "ConsoleUnavailable", "unwired")
    assert world.status(email) == status


@_DB_GATE
@pytest.mark.parametrize(("status", "case", "after"), [
    ("active", "open", "active"), ("invited", "open", "active"),
    ("suspended", "paused", "suspended"), ("removed", "left", "removed"),
    (None, "new-company", None)])
async def test_a_dev_box_lets_the_tenant_step_decide(world, monkeypatch, status, case, after) -> None:
    _wire(monkeypatch, wired=False, env="dev")
    email = world.person(status)
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, case)
    assert world.status(email) == after
    assert world.asked == 0


# ── The flag, on each side ──────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("flag", ["", "false", "1", "TRUE"])
async def test_a_gateway_with_the_flag_off_asks_nothing(world, monkeypatch, flag) -> None:
    """Control plane on, gateway off (reading A1)."""
    _wire(monkeypatch, flag=flag)
    email = world.person("invited")
    world.console.answers(_answer(SLUG_A))
    before = world.tenant_facts(email)
    out = await world.land(email)
    assert out == {"admit": False, "code": "ConsoleUnavailable", "source": "landing-off",
                   "signup_eligible": False, "landing": "off"}
    assert world.asked == 0
    assert world.tenant_facts(email) == before


@_DB_GATE
@pytest.mark.parametrize("flag", ["", "true"])
async def test_a_call_with_no_marker_gets_the_old_answer(world, monkeypatch, flag) -> None:
    """Control plane off. The flag of the gateway changes nothing: the old
    answer has its four keys, asks for no proof and reads no tenant row."""
    _wire(monkeypatch, flag=flag)
    paused = world.person("suspended")
    world.console.answers(_answer(SLUG_A))
    assert await world.call(paused, {"display_name": "P"}) == {
        "admit": True, "code": None, "source": "console", "signup_eligible": False}
    nobody = world.person("active")
    world.console.answers_empty()
    assert await world.call(nobody, {"display_name": "P"}) == {
        "admit": False, "code": "AccessDenied", "source": "console-empty", "signup_eligible": True}


@_DB_GATE
async def test_the_body_names_no_address_and_no_org(world) -> None:
    email, victim = world.person("active"), world.person("active", org=None)
    world.console.answers(_answer(SLUG_A))
    await world.call(email, {"email": victim, "org_slug": SLUG_B, "landing": {
        **PROVED, "email": victim, "organization_id": world.org_b}})
    sent = world.console.requests[-1].content.decode()
    assert email in sent and victim not in sent


# ── The alias ───────────────────────────────────────────────────────────────


@_DB_GATE
async def test_an_alias_reaches_the_tenant_org(world, monkeypatch) -> None:
    """The Dewin case. The Console slug is not the tenant slug."""
    slug = f"dewin-{uuid.uuid4().hex[:6]}"
    email = world.person("invited")
    world.console.answers(_answer(slug))
    assert (await world.land(email))["source"] == "org-mismatch"

    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{slug}={world.org_a}")
    out = await world.land(email)
    assert (out["admit"], out["landing"]) == (True, "open")
    assert world.status(email) == "active"
    # The cache write found the aliased org too, so the next sign-in is cached.
    assert world.shadow(email)[0][2] is not None
    asked = world.asked
    console_resolve.invalidate()
    assert (await world.land(email))["source"] == "cache-fresh"
    assert world.asked == asked


@_DB_GATE
async def test_an_alias_to_a_missing_org_refuses(world, monkeypatch) -> None:
    """Never a fall back to the slug, which here is a real tenant org."""
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{SLUG_A}={uuid.uuid4()}")
    email = world.person("active")
    world.console.answers(_answer(SLUG_A))
    assert (await world.land(email))["source"] == "org-mismatch"


@_DB_GATE
async def test_the_sweep_treats_an_alias_as_local(world, monkeypatch) -> None:
    good, bad = f"dewin-{uuid.uuid4().hex[:6]}", f"ghost-{uuid.uuid4().hex[:6]}"
    made: list[str] = []

    async def _placed():
        return [{"slug": s, "provisionable": True, "owner_email": "o@sgn.test"} for s in (good, bad)]

    async def _provision(slug, *_a, **_k):
        made.append(slug)

    monkeypatch.setattr(console_resolve, "_post_placed_orgs", _placed)
    monkeypatch.setattr("acb_common.provisioning.provision_local_organization", _provision)
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{good}={world.org_a};{bad}={uuid.uuid4()}")
    async with tenant_engine_scope(world.dsn):
        summary = await console_resolve.bootstrap_placed_orgs()
    assert made == [], "the sweep must never make a second org for an aliased slug"
    assert (summary.placed, summary.already_local, summary.skipped_bad_alias) == (2, 1, 1)


# ── The report of §4.8 ──────────────────────────────────────────────────────

_CC_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
_CC_GATE = pytest.mark.skipif(
    not _CC_URL, reason="R8: CUSTOMER_CONSOLE_DATABASE_URL unset. A skip here is not a pass.")


def _tool():
    spec = importlib.util.spec_from_file_location(
        "signin_landing_report", ROOT / "scripts" / "signin_landing_report.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def console_db():
    from tests.unit._customer_console_ladder import apply_ladder

    eng = create_engine(_CC_URL, future=True)
    with eng.begin() as c:
        apply_ladder(c)
    yield eng
    eng.dispose()


@pytest.fixture
def box(world, console_db, monkeypatch):
    """A Console deployment, with ``org(...)`` to make a placed Console org."""
    from customer_console import store

    from tests.unit._customer_console_ladder import ensure_deployment

    label = f"sgn-{uuid.uuid4().hex[:8]}"
    with console_db.begin() as c:
        dep = ensure_deployment(c, label=label)
    aliases: list[str] = []

    def org(tenant_org: str | None, *, seats: int, members: dict[str, str], seated=(),
            status: str = "active") -> str:
        slug = f"sgn-{uuid.uuid4().hex[:10]}"
        with console_db.begin() as c:
            oid = store.ensure_organization(c, slug=slug, name=slug)
            c.execute(text("UPDATE organization SET status = :s WHERE id = CAST(:o AS uuid)"),
                      {"s": status, "o": oid})
            store.place_organization(c, org_id=oid, deployment_id=dep)
            store.grant_seats(c, org_id=oid, plan_slug="core", quantity=seats)
            for email, state in members.items():
                who = store.ensure_identity(c, email=email)
                c.execute(text(
                    "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
                    "VALUES (CAST(:o AS uuid), CAST(:i AS uuid), 'member', :s)"),
                    {"o": oid, "i": who, "s": state})
                if email in seated:
                    store.try_assign_seat(c, org_id=oid, plan_slug="core", identity_id=who)
        if tenant_org:
            aliases.append(f"{slug}={tenant_org}")
            monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", ";".join(aliases))
        return slug

    def run(counts: bool = False) -> list[str]:
        out = io.StringIO()
        app = create_engine(world.ns.app_url, future=True)
        try:
            tool = _tool()
            (tool.report_counts if counts else tool.report)(
                console_db, app, deployment_label=label, out=out)
        finally:
            app.dispose()
        return out.getvalue().splitlines()

    return SimpleNamespace(org=org, run=run, dep=dep, label=label, db=console_db)


@_DB_GATE
@_CC_GATE
def test_the_report_counts_the_free_seats_of_the_tier_that_a_sign_in_takes(world, box) -> None:
    """A Pro member is seated. A person invited to a full Pro pool waits, also
    when Core has free seats (PLN-2)."""
    from customer_console import store

    held, late = world.person("active"), world.person("invited")
    slug = box.org(world.org_a, seats=5, members={held: "active", late: "invited"})
    with box.db.begin() as c:
        oid = c.execute(text("SELECT id FROM organization WHERE slug = :s"),
                        {"s": slug}).scalar_one()
        store.grant_seats(c, org_id=oid, plan_slug="pro", quantity=1)
        store.try_assign_seat(c, org_id=oid, plan_slug="pro",
                              identity_id=store.ensure_identity(c, email=held))
        c.execute(text("UPDATE org_membership SET seat_tier = 'pro' WHERE user_identity_id = :i"),
                  {"i": store.ensure_identity(c, email=late)})
    waits = [x for x in box.run() if x.startswith("WAITS") and (held in x or late in x)]
    assert waits == [f"WAITS org={SLUG_A} member={late} tier=pro unseated=1 free_seats=0"]


def _counts(engine, tables: tuple[str, ...]) -> list[tuple]:
    """A digest of each table, so a changed value counts as a write too."""
    with engine.connect() as c:
        return [tuple(c.execute(text(
            f"SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) "
            f"FROM {t} t")).one()) for t in tables]


@_DB_GATE
@_CC_GATE
def test_the_report_lists_each_kind_and_writes_nothing(world, box) -> None:
    seated, w1, w2 = (world.person("active") for _ in range(3))
    invited = world.person("invited")
    unlisted = world.person("active")
    gone = world.person("removed")
    b_member = world.person("active", org=world.org_b)
    box.org(world.org_a, seats=2, seated=(seated,), members={
        seated: "active", w1: "active", w2: "active", invited: "invited", gone: "removed"})
    box.org(world.org_b, seats=5, members={b_member: "active"}, status="deleted")

    cc_tables = ("organization", "org_membership", "seat_assignment", "seat_grant", "user_identity")
    t_tables = ("app_user", "org_membership", "user_identity", "organization")
    before = _counts(box.db, cc_tables), _counts(world.ns.admin_engine, t_tables)
    lines = box.run()
    assert (_counts(box.db, cc_tables), _counts(world.ns.admin_engine, t_tables)) == before

    # Three people have no seat and one seat is free, so each one is listed.
    for who in (w1, w2, invited):
        assert f"WAITS org={SLUG_A} member={who} tier=core unseated=3 free_seats=1" in lines
    assert not any(seated in line or gone in line for line in lines)
    assert f"NOT-LISTED org={SLUG_A} member={unlisted}" in lines
    assert any(line.startswith(f"ORG-REFUSED org={SLUG_B}") and "state=deleted" in line
               for line in lines)
    assert f"MEMBER-REFUSED org={SLUG_B} member={b_member} state=deleted" in lines
    assert f"INVITED org={SLUG_A} count=1" in lines
    assert any(x.startswith(f"ORG org={SLUG_A} ") and "state=active" in x for x in lines)
    assert any(x.startswith(f"ORG org={SLUG_B} ") and "state=deleted" in x for x in lines)
    assert lines[-1].startswith("FINDINGS ")


@_DB_GATE
@_CC_GATE
def test_the_counts_name_no_person_and_agree_with_the_report(world, box) -> None:
    """Task 6733: project viewers read this form, so no address, no slug and no
    company name may be in it. Each count is the count of the full report."""
    seated, w1, w2 = (world.person("active") for _ in range(3))
    invited, gone = world.person("invited"), world.person("removed")
    b_member = world.person("active", org=world.org_b)
    slug = box.org(world.org_a, seats=2, seated=(seated,), members={
        seated: "active", w1: "active", w2: "active", invited: "invited", gone: "removed"})
    box.org(world.org_b, seats=5, members={b_member: "active"}, status="deleted")

    cc_tables = ("organization", "org_membership", "seat_assignment", "seat_grant", "user_identity")
    t_tables = ("app_user", "org_membership", "user_identity", "organization")
    before = _counts(box.db, cc_tables), _counts(world.ns.admin_engine, t_tables)
    full, short = box.run(), box.run(counts=True)
    assert (_counts(box.db, cc_tables), _counts(world.ns.admin_engine, t_tables)) == before

    text_out = "\n".join(short)
    for word in ("@", SLUG_A, SLUG_B, slug, seated, gone):
        assert word not in text_out, word
    for org, name in ((world.org_a, SLUG_A), (world.org_b, SLUG_B)):
        for kind in ("WAITS", "NOT-LISTED", "MEMBER-REFUSED", "ORG-REFUSED"):
            n = sum(x.startswith(f"{kind} org={name}") for x in full)
            line = f"COUNT id={org} type={kind} n={n}"
            assert (line in short) is (n > 0), line
    assert f"SEATS id={world.org_a} tier=core unseated=3 free=1" in short
    assert f"ORG id={world.org_b} state=deleted trial_ends_on=none" in short
    left = [x for x in short if x.startswith(f"MEMBERS id={world.org_a} status=removed ")]
    assert len(left) == 1 and int(left[0].rsplit("rows=", 1)[1]) >= 1
    assert short[-1] == full[-1]

    # The filter of the ops channel keeps each line but the first. The label of
    # this fixture is not aroh-*, and the box of Aroh is.
    kept = subprocess.run(
        ["bash", str(ROOT / "deploy/gcp/ops_report.sh"), "signin_landing", "--filter"],
        input=text_out + "\n", capture_output=True, text=True, timeout=30).stdout.splitlines()
    assert kept == short[1:]


@_DB_GATE
@_CC_GATE
@pytest.mark.parametrize("name", ["CUSTOMER_CONSOLE_URL", "CUSTOMER_CONSOLE_DEPLOYMENT_KEY"])
def test_an_unwired_box_is_never_clean(world, box, monkeypatch, name) -> None:
    """The landing refuses everybody there (F5), and the report reads the
    Console database directly, so it would not see that by itself."""
    member = world.person("active")
    box.org(world.org_a, seats=5, seated=(member,), members={member: "active"})
    assert not [x for x in box.run() if x.startswith("UNWIRED")]
    monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    assert [x for x in box.run() if x.startswith("UNWIRED")]
    short = box.run(counts=True)
    assert "UNWIRED" in short and "CLEAN" not in short
    assert short[-2] == "NOT-CHECKED microsoft-proof open-sessions"


@_DB_GATE
@_CC_GATE
def test_the_report_is_quiet_when_the_seats_cover_everybody(world, box) -> None:
    a, b = world.person("active"), world.person("invited")
    box.org(world.org_a, seats=2, members={a: "active", b: "invited"})
    assert not any(a in line or b in line for line in box.run())


@_DB_GATE
@_CC_GATE
def test_the_report_names_a_member_of_another_or_of_two_console_orgs(world, box) -> None:
    other, both = world.person("active"), world.person("active")
    home = box.org(world.org_a, seats=5, members={both: "active"})
    away = box.org(None, seats=5, members={other: "active", both: "active"})
    lines = box.run()
    assert f"OTHER-ORG org={SLUG_A} member={other} console_org={away}" in lines
    many = [x for x in lines if x.startswith("MANY-ORGS") and both in x]
    assert len(many) == 1 and home in many[0] and away in many[0]


@_DB_GATE
@_CC_GATE
@pytest.mark.parametrize("flag", ["", "1"])
def test_the_report_asks_with_the_org_of_the_person_row(world, box, monkeypatch, flag) -> None:
    """Task 7084. The person left another organization, and works in this one."""
    from customer_console import store

    monkeypatch.setenv(store.REMOVED_ROW_YIELDS_FLAG, flag)
    who = world.person("active")
    home = box.org(world.org_a, seats=5, seated=(who,), members={who: "active"})
    left = box.org(None, seats=5, members={who: "removed"})
    with box.db.begin() as c:
        c.execute(text(
            "UPDATE org_membership m SET joined_at = now() FROM user_identity u "
            "WHERE u.id = m.user_identity_id AND u.email = :e"), {"e": who})
    named = [x for x in box.run() if who in x]
    assert [x.split()[0] for x in named] == ([] if flag else ["MANY-ORGS"])
    assert flag or (home in named[0] and left in named[0])


@_DB_GATE
@_CC_GATE
@pytest.mark.parametrize("state", ["removed", "suspended"])
def test_the_report_lists_a_member_that_the_console_holds_inactive(world, box, state) -> None:
    """The real Console answers this person 200 with no seat, and the landing
    refuses that answer. A member who still holds a seat is not listed."""
    from customer_console import auth
    from customer_console.main import ResolveRequest, _resolve_for_deployment

    a, b = world.person("active"), world.person("active")
    box.org(world.org_a, seats=5, seated=(b,), members={a: state, b: state})
    lines = box.run()
    assert f"CONSOLE-INACTIVE org={SLUG_A} member={a} console_membership={state}" in lines
    assert not any(b in x for x in lines)

    caller = auth.DeploymentCaller(
        deployment_id=box.dep, key_prefix="t", capabilities=frozenset({"resolve"}))
    for email, refused in ((a, True), (b, False)):
        org = _resolve_for_deployment(ResolveRequest(email=email), caller)["organizations"][0]
        assert console_resolve._has_no_seat(org) is refused


@_DB_GATE
@_CC_GATE
def test_the_report_agrees_with_the_real_resolve(world, box, monkeypatch) -> None:
    """The report predicts, and the real Console door decides. They must agree:
    one free seat and two unseated people gives one seat and one 409."""
    from customer_console import auth
    from customer_console.main import ResolveRequest, _resolve_for_deployment
    from fastapi import HTTPException

    a, b = world.person("active"), world.person("active")
    box.org(world.org_a, seats=1, members={a: "active", b: "active"})
    assert sum(x.startswith("WAITS") for x in box.run()) == 2

    caller = auth.DeploymentCaller(
        deployment_id=box.dep, key_prefix="t", capabilities=frozenset({"resolve"}))
    assert _resolve_for_deployment(ResolveRequest(email=a), caller)["organizations"][0]["seat"] == "allocated"
    with pytest.raises(HTTPException) as err:
        _resolve_for_deployment(ResolveRequest(email=b), caller)
    assert err.value.status_code == 409
    after = box.run()
    assert [x for x in after if x.startswith("WAITS")] == [
        f"WAITS org={SLUG_A} member={b} tier=core unseated=1 free_seats=0"]


@_DB_GATE
@_CC_GATE
def test_the_report_stops_on_an_app_box_and_on_an_unknown_box(
    world, box, console_db, monkeypatch
) -> None:
    from customer_console import store

    # One box for each database can serve an app (deployment_app_uniq), and the
    # Aroh suite keeps that designation. So stub the read, and commit nothing.
    monkeypatch.setattr(store, "deployment_app", lambda _c, **_k: "aroh")
    lines = box.run()
    assert "app=aroh" in lines[0]
    assert lines[-1].startswith("STOPPED") and len(lines) == 2
    out = io.StringIO()
    assert _tool().report(console_db, world.ns.admin_engine,
                          deployment_label="no-such-box", out=out) == -1


# ── SGN-2: ``GET /auth/me`` says why no company opens (task 6615) ────────────


async def _who_am_i(world, email: str) -> dict:
    """``GET /auth/me`` behind the real auth dependency, in its own scope."""
    from acb_auth import deps
    from acb_common.db import clear_tenant
    from gateway.routes.admin import me

    access_mod.invalidate(email)
    async with tenant_engine_scope(world.dsn):
        try:
            user = await deps._with_resolved_access(
                UserContext(email=email, role=UserRole.EMPLOYEE))
            return await me.get_me(user)
        finally:
            clear_tenant()


@_DB_GATE
@pytest.mark.parametrize("status", ["invited", "suspended", "removed"])
async def test_who_am_i_names_the_state_and_the_company(world, cutover, status) -> None:
    email = world.person(status)
    before = world.tenant_facts(email)
    with world.ns.admin_engine.connect() as c:
        name = c.execute(text("SELECT display_name FROM organization WHERE id = CAST(:o AS uuid)"),
                         {"o": world.org_a}).scalar()
    out = await _who_am_i(world, email)
    assert (out["membership_state"], out["membership_company"]) == (status, name)
    assert name and out["is_active"] is False
    assert world.asked == 0, "a read of your own access asks the Console nothing"
    assert world.tenant_facts(email) == before


@_DB_GATE
async def test_who_am_i_for_an_active_member_and_for_a_stranger(world, cutover) -> None:
    member = await _who_am_i(world, world.person("active"))
    # An active row never names a state, on both legs.
    assert (member["membership_state"], member["membership_company"]) == (None, None)
    # This database has FORCE RLS on `app_user`. With the cutover off, the
    # identity leg reads it with no tenant and sees no row (`resolve_identity`),
    # so each member is `no_membership`. That is the lockout the cutover repairs, and not
    # an answer of this slice. `test_no_membership.py` holds the cutover-off answer.
    assert member["no_membership"] is not access_mod.identity_cutover_enabled()
    stranger = await _who_am_i(world, world.person(None))
    assert (stranger["no_membership"], stranger["membership_state"],
            stranger["membership_company"]) == (True, "none", None)


@_DB_GATE
async def test_who_am_i_with_the_flag_off_names_no_state(world, cutover, monkeypatch) -> None:
    _wire(monkeypatch, flag="")
    out = await _who_am_i(world, world.person("suspended"))
    assert (out["membership_state"], out["membership_company"]) == (None, None)
