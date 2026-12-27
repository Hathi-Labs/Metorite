"""SGN-3 (task 6616): the claims of a company domain, on a real database (R8).

Spec: ``project-docs/specs/signin_and_joining.md`` §4.2. Migration: found by
content. Code: ``acb_auth/access.py`` and ``gateway/routes/admin/domain_join.py``.

🔴 Each act runs as ``acb_app_h3rls``, a role that RLS binds: no superuser, no
owner of the table, no BYPASSRLS. ``test_the_role_is_bound_by_rls`` proves it.
The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_audit
import acb_auth.access as access
from acb_auth import UserContext, UserRole, build_access
from acb_auth.offboard import purge_tenant_organization
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.routes.admin import domain_join as route
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

INSERT = ("INSERT INTO organization_domain (organization_id, domain, join_mode, proof) "
          "VALUES (CAST(:o AS uuid), :d, 'on', :p)")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_organization_domain_r8.py" in r8_lists.must_run()


def _domain() -> str:
    return f"d{uuid.uuid4().hex[:12]}.example"


@pytest.fixture(autouse=True)
def clean(promoted):  # noqa: F811
    yield
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM organization_domain"))


@pytest.fixture
def act(app_engine):  # noqa: F811
    """One statement in its own transaction, as the app role, bound to an org or not."""
    def run(org: str | None, sql: str, **params: Any) -> Any:
        with app_engine.begin() as c:
            if org is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            result = c.execute(text(sql), params)
            return result.fetchall() if result.returns_rows else result.rowcount
    return run


def _refused(call: Any, *args: Any, **kw: Any) -> str:
    with pytest.raises(DBAPIError) as err:
        call(*args, **kw)
    return str(getattr(err.value.orig, "sqlstate", None))


# ── The table: any session reads, the bound tenant writes ───────────────────


def test_the_role_is_bound_by_rls(act) -> None:
    [(name, su, bypass)] = act(None, "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles "
                                     "WHERE rolname = current_user")
    assert (name, su, bypass) == ("acb_app_h3rls", False, False)
    [(owner,)] = act(None, "SELECT tableowner FROM pg_tables WHERE tablename = 'organization_domain'")
    assert owner != name


def test_the_catalog_holds_two_policies_and_force(promoted) -> None:  # noqa: F811
    with promoted.admin_engine.connect() as c:
        assert tuple(c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'organization_domain'::regclass")).one()) == (True, True)
        assert [tuple(r) for r in c.execute(text(
            "SELECT policyname, cmd FROM pg_policies WHERE tablename = 'organization_domain' "
            "AND policyname <> 'r8_owner_parity' "
            "ORDER BY 1"))] == [("organization_domain_open_read", "SELECT"),
                                ("organization_domain_tenant_isolation", "ALL")]


def test_the_migration_wrote_no_claim(promoted) -> None:  # noqa: F811
    """The template holds the seeded org of 130, and no row for it."""
    with promoted.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM organization")).scalar_one() >= 1
        assert c.execute(text("SELECT count(*) FROM organization_domain")).scalar_one() == 0


def test_a_session_of_one_org_cannot_insert_for_another(promoted, act) -> None:  # noqa: F811
    code = _refused(act, promoted.org_a, INSERT, o=promoted.org_b, d=_domain(), p="founder_address")
    assert code == "42501"


def test_an_update_and_a_delete_of_another_org_touch_no_row(promoted, act) -> None:  # noqa: F811
    d = _domain()
    assert act(promoted.org_b, INSERT, o=promoted.org_b, d=d, p="founder_address") == 1
    one = "WHERE domain = :d"
    assert act(promoted.org_a, f"UPDATE organization_domain SET join_mode = 'off' {one}", d=d) == 0
    assert act(promoted.org_a, f"DELETE FROM organization_domain {one}", d=d) == 0
    # A row lock is a write right too: it could stop the owner of the row.
    assert act(promoted.org_a, f"SELECT 1 FROM organization_domain {one} FOR UPDATE", d=d) == []
    assert act(None, f"SELECT join_mode FROM organization_domain {one}", d=d) == [("on",)]
    # The same statements do touch it in its own org, so the zeros mean RLS.
    assert act(promoted.org_b, f"UPDATE organization_domain SET join_mode = 'off' {one}", d=d) == 1
    assert act(promoted.org_b, f"DELETE FROM organization_domain {one}", d=d) == 1


def test_a_bound_org_cannot_give_its_row_to_another(promoted, act) -> None:  # noqa: F811
    d = _domain()
    act(promoted.org_a, INSERT, o=promoted.org_a, d=d, p="founder_address")
    code = _refused(act, promoted.org_a, "UPDATE organization_domain SET organization_id = "
                    "CAST(:b AS uuid) WHERE domain = :d", b=promoted.org_b, d=d)
    assert code == "42501"


@pytest.mark.parametrize("bound", [None, ""])
def test_a_write_with_no_tenant_fails(promoted, act, bound) -> None:  # noqa: F811
    d = _domain()
    assert _refused(act, bound, INSERT, o=promoted.org_a, d=d, p="founder_address") == "42501"
    act(promoted.org_a, INSERT, o=promoted.org_a, d=d, p="founder_address")
    assert act(bound, "UPDATE organization_domain SET join_mode = 'off'") == 0
    assert act(bound, "DELETE FROM organization_domain") == 0


def test_any_session_reads_each_claim(promoted, act) -> None:  # noqa: F811
    d = _domain()
    act(promoted.org_b, INSERT, o=promoted.org_b, d=d, p="founder_address")
    for bound in (None, "", promoted.org_a, promoted.org_b):
        assert act(bound, "SELECT organization_id::text FROM organization_domain "
                          "WHERE domain = :d", d=d) == [(promoted.org_b,)]


def test_two_orgs_hold_one_domain_by_address_and_one_only_by_dns(promoted, act) -> None:  # noqa: F811
    d = _domain()
    for org in (promoted.org_a, promoted.org_b):
        assert act(org, INSERT, o=org, d=d, p="founder_address") == 1
    code = _refused(act, promoted.org_a, INSERT, o=promoted.org_a, d=d, p="founder_address")
    assert code == "23505", "one claim for each org and domain"
    proved = _domain()
    assert act(promoted.org_a, INSERT, o=promoted.org_a, d=proved, p="dns") == 1
    assert _refused(act, promoted.org_b, INSERT, o=promoted.org_b, d=proved, p="dns") == "23505"


@pytest.mark.parametrize("bad", ["Acme.com", "acme", "acme.com.", "a cme.com", "@acme.com", "-a.com"])
def test_the_table_refuses_a_domain_that_is_not_folded(promoted, act, bad) -> None:  # noqa: F811
    code = _refused(act, promoted.org_a, INSERT, o=promoted.org_a, d=bad, p="founder_address")
    assert code == "23514"


async def test_the_purge_of_an_org_takes_its_claims(promoted) -> None:  # noqa: F811
    slug, d = f"sgn3-{uuid.uuid4().hex[:8]}", _domain()
    with promoted.admin_engine.begin() as c:
        org = str(c.execute(text("INSERT INTO organization (slug, display_name) VALUES (:s, :s) "
                                 "RETURNING id"), {"s": slug}).scalar_one())
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        c.execute(text(INSERT), {"o": org, "d": d, "p": "founder_address"})
    async with tenant_engine_scope(promoted.app_url.render_as_string(hide_password=False)):
        await purge_tenant_organization(slug=slug)
    with promoted.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM organization_domain WHERE domain = :d"),
                         {"d": d}).scalar_one() == 0


# ── The two readers ─────────────────────────────────────────────────────────


@pytest.fixture
def flag(monkeypatch):
    def put(value: str) -> None:
        monkeypatch.setenv("DOMAIN_JOIN_ORGS", value)
        get_settings.cache_clear()
    put("*")
    yield put
    get_settings.cache_clear()


@pytest.fixture
def legacy(promoted):  # noqa: F811
    """Set ``organization.domain``, the old column, and clear it after."""
    def put(org: str, domain: str) -> None:
        with promoted.admin_engine.begin() as c:
            c.execute(text("UPDATE organization SET domain = :d WHERE id = CAST(:o AS uuid)"),
                      {"d": domain, "o": org})
    yield put
    with promoted.admin_engine.begin() as c:
        c.execute(text("UPDATE organization SET domain = NULL WHERE slug LIKE 'h3rls-%'"))


async def _queue_org(p: Any, email: str) -> str | None:
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        return await access._organization_for_email(email)


async def _open_to(p: Any, email: str) -> list[dict[str, str]]:
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        return await access.companies_open_to_domain(email)


@pytest.mark.parametrize("mode", ["on", "off"])
async def test_the_queue_reads_a_claim_of_any_mode(promoted, act, flag, mode) -> None:  # noqa: F811
    """A company that turns the join off keeps its queue of requests."""
    d = _domain()
    act(promoted.org_b, INSERT, o=promoted.org_b, d=d, p="founder_address")
    act(promoted.org_b, "UPDATE organization_domain SET join_mode = :m", m=mode)
    assert await _queue_org(promoted, f"New@{d.upper()}") == promoted.org_b


async def test_the_queue_still_reads_the_old_column(promoted, act, legacy) -> None:  # noqa: F811
    d = _domain()
    legacy(promoted.org_a, d.upper())
    assert await _queue_org(promoted, f"new@{d}") == promoted.org_a
    # The same company in both places is ONE company.
    act(promoted.org_a, INSERT, o=promoted.org_a, d=d, p="founder_address")
    assert await _queue_org(promoted, f"new@{d}") == promoted.org_a


async def test_the_queue_never_guesses_between_two_companies(promoted, act, legacy) -> None:  # noqa: F811
    d, e = _domain(), _domain()
    for org in (promoted.org_a, promoted.org_b):
        act(org, INSERT, o=org, d=d, p="founder_address")
    assert await _queue_org(promoted, f"new@{d}") is None
    legacy(promoted.org_a, e)
    act(promoted.org_b, INSERT, o=promoted.org_b, d=e, p="founder_address")
    assert await _queue_org(promoted, f"new@{e}") is None, "one claim, and one old column"


async def test_a_subdomain_and_a_public_domain_match_nobody(promoted, act, flag, legacy) -> None:  # noqa: F811
    d = _domain()
    act(promoted.org_a, INSERT, o=promoted.org_a, d=d, p="founder_address")
    act(promoted.org_a, INSERT, o=promoted.org_a, d="gmail.com", p="founder_address")
    legacy(promoted.org_b, "outlook.com")
    for email in (f"new@eu.{d}", "new@gmail.com", "new@outlook.com", "nobody"):
        assert await _queue_org(promoted, email) is None
        assert await _open_to(promoted, email) == []
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == [promoted.org_a]


async def test_a_join_lists_the_companies_that_are_on(promoted, act, flag, legacy) -> None:  # noqa: F811
    d = _domain()
    for org in (promoted.org_a, promoted.org_b):
        act(org, INSERT, o=org, d=d, p="founder_address")
    act(promoted.org_a, "UPDATE organization_domain SET join_mode = 'off'")
    assert await _open_to(promoted, f"new@{d}") == [{"id": promoted.org_b, "name": "h3rls-b"}]
    # The old column alone opens nothing: nobody turned the join on there.
    e = _domain()
    legacy(promoted.org_a, e)
    assert await _open_to(promoted, f"new@{e}") == []


async def test_the_flag_filters_the_companies_before_the_limit(promoted, flag) -> None:  # noqa: F811
    d, orgs = _domain(), []
    with promoted.admin_engine.begin() as c:
        for i in range(7):
            org = str(c.execute(text(
                "INSERT INTO organization (slug, display_name) VALUES (:s, :s) RETURNING id"),
                {"s": f"sgn3-many-{i}-{uuid.uuid4().hex[:6]}"}).scalar_one())
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("INSERT INTO organization_domain VALUES (CAST(:o AS uuid), :d, 'on', "
                           "'founder_address', now() + make_interval(secs => :i))"),
                      {"o": org, "d": d, "i": i})
            orgs.append(org)
    try:
        assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == orgs[:5]
        flag(f"{orgs[6].upper()},{orgs[5]}")
        assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == orgs[5:]
        flag("")
        assert await _open_to(promoted, f"new@{d}") == []
    finally:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM organization WHERE slug LIKE 'sgn3-many-%'"))


async def test_a_database_that_fails_is_not_no_company(flag) -> None:
    """The landing must not open the form of a new company on an outage."""
    async with tenant_engine_scope("postgresql://nobody:x@127.0.0.1:1/none"):
        with pytest.raises(Exception):  # noqa: B017 — the driver picks the type
            await access.companies_open_to_domain("new@acme.example")


# ── The doors, with the real owner read ─────────────────────────────────────


class World:
    def __init__(self, p: Any) -> None:
        self.p, self.domain, self.audit = p, _domain(), []

    def person(self, role: str, *, org: str | None = None, status: str = "active",
               domain: str | None = None, permissions: tuple[str, ...] = ("*",)) -> UserContext:
        """A person who holds the org role *role*. The context holds ``*`` on purpose:
        the doors must read the ROLE, and a wildcard must open nothing."""
        email = f"p{uuid.uuid4().hex[:10]}@{domain or self.domain}"
        org = org or self.p.org_a
        with self.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) VALUES "
                "(:e, :e, 'employee', :s, CAST(:o AS uuid)) RETURNING id"),
                {"e": email, "s": status, "o": org}).scalar_one()
            rid = c.execute(text(
                "INSERT INTO org_role (organization_id, slug, display_name, rank) VALUES "
                "(CAST(:o AS uuid), :r, :r, 10) ON CONFLICT (organization_id, slug) "
                "DO UPDATE SET display_name = EXCLUDED.display_name RETURNING id"), {"o": org, "r": role}).scalar_one()
            c.execute(text("INSERT INTO user_role (user_id, role_id, organization_id) "
                           "VALUES (:u, :r, CAST(:o AS uuid))"), {"u": uid, "r": rid, "o": org})
        return UserContext(email=email, role=UserRole.EXECUTIVE, organization_id=org,
                           access=build_access(list(permissions), roles=[role]))

    async def _call(self, user: UserContext, fn: Any) -> dict[str, Any]:
        async with tenant_engine_scope(self.p.app_url.render_as_string(hide_password=False)):
            token = bind_tenant(user.organization_id)
            try:
                return (await fn()).model_dump()
            finally:
                release_tenant(token)

    async def read(self, user: UserContext) -> dict[str, Any]:
        return await self._call(user, lambda: route.read_domain_join(user))

    async def put(self, user: UserContext, join: bool) -> dict[str, Any]:
        return await self._call(
            user, lambda: route.set_domain_join(route.DomainJoinChange(join=join), user))

    def rows(self) -> list[tuple]:
        with self.p.admin_engine.connect() as c:
            return [tuple(r) for r in c.execute(text(
                "SELECT organization_id::text, domain, join_mode, proof FROM organization_domain "
                "ORDER BY 2, 1"))]


@pytest.fixture
def world(promoted, flag, monkeypatch):  # noqa: F811
    w = World(promoted)
    monkeypatch.setattr(acb_audit, "record", lambda ev: w.audit.append(
        (ev.actor, ev.action, ev.target, ev.organization_id, ev.payload)))
    yield w
    for org in (promoted.org_a, promoted.org_b):
        with promoted.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM app_user WHERE email LIKE 'p%.example' OR email LIKE 'p%@gmail.com'"))


async def test_an_owner_turns_the_join_on_and_off(world) -> None:
    priya, org = world.person("owner"), world.p.org_a
    off = {"domain": world.domain, "public": False, "join": False, "domains": []}
    on = {**off, "join": True, "domains": [world.domain]}
    assert await world.read(priya) == off
    assert world.rows() == [], "a read writes no claim"
    assert await world.put(priya, True) == on
    assert await world.read(priya) == on
    assert world.rows() == [(org, world.domain, "on", "founder_address")]
    assert await world.put(priya, True) == on
    assert await world.put(priya, False) == off
    assert world.rows() == [(org, world.domain, "off", "founder_address")]
    actor = f"user:{priya.email}"
    assert world.audit == [
        (actor, "org.domain_join_on", "org:h3rls-a", org, {"domain": world.domain}),
        (actor, "org.domain_join_off", "org:h3rls-a", org, {"domain": world.domain}),
    ], "one row for each change, and none for the second press"


@pytest.mark.parametrize(("role", "status"), [
    ("admin", "active"), ("member", "active"), ("agent_service", "active"),
    ("owner", "suspended"), ("owner", "removed"),
])
async def test_nobody_else_reads_or_changes_it(world, role, status) -> None:
    """Each caller here holds ``*``. Only the active owner role opens the doors."""
    user = world.person(role, status=status)
    for call in (world.read(user), world.put(user, True), world.put(user, False)):
        with pytest.raises(HTTPException) as err:
            await call
        assert err.value.status_code == 403
    assert world.rows() == [] and world.audit == []


async def test_an_owner_of_another_org_changes_only_that_org(world) -> None:
    ana, ben = world.person("owner"), world.person("owner", org=world.p.org_b)
    await world.put(ana, True)
    # Two companies of one domain. The read of B never shows the claim of A.
    assert (await world.read(ben))["join"] is False
    await world.put(ben, True)
    await world.put(ben, False)
    assert sorted(r[:3] for r in world.rows()) == sorted([
        (world.p.org_a, world.domain, "on"), (world.p.org_b, world.domain, "off")])


async def test_a_public_address_claims_nothing_and_can_still_turn_it_off(world) -> None:
    priya = world.person("owner")
    guest = world.person("owner", domain="gmail.com")
    with pytest.raises(HTTPException) as err:
        await world.put(guest, True)
    assert (err.value.status_code, err.value.detail) == (422, route.NOT_CLAIMABLE)
    assert world.rows() == []
    await world.put(priya, True)
    assert await world.read(guest) == {"domain": "gmail.com", "public": True, "join": True,
                                       "domains": [world.domain]}
    # The owner who turned it on can leave. The next owner still closes the company.
    assert (await world.put(guest, False))["join"] is False


async def test_a_change_never_lowers_the_proof_of_a_dns_claim(world, act) -> None:
    priya, org = world.person("owner"), world.p.org_a
    act(org, INSERT, o=org, d=world.domain, p="dns")
    await world.put(priya, False)
    await world.put(priya, True)
    assert world.rows() == [(org, world.domain, "on", "dns")]


async def test_the_writer_refuses_a_session_of_another_tenant(world) -> None:
    """The guard behind the doors: a wrong org id cannot write."""
    p = world.p
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        with pytest.raises(DBAPIError):
            async with tenant_session(p.org_a) as db:
                await access.open_company_to_domain(db, p.org_b, f"x@{world.domain}")
    assert world.rows() == []
