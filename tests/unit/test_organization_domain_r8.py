"""SGN-3 and SGN-4a (tasks 6616, 6944): the claims of a company domain, on a real
database (R8).

Spec: ``project-docs/specs/signin_and_joining.md`` §4.2. Migration: found by
content. Code: ``acb_auth/access.py`` and ``gateway/routes/admin/domain_join.py``.

🔴 Each act runs as ``acb_app_h3rls``, a role that RLS binds: no superuser, no
owner of the table, no BYPASSRLS. ``test_the_role_is_bound_by_rls`` proves it.
The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterator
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


class Companies:
    """More companies, each with its own members. ``clean_up`` takes them away."""

    def __init__(self, admin_engine: Any) -> None:
        self.engine, self.ids = admin_engine, []

    def person(self, org: str, *, role: str | None = None, status: str = "active",
               age: int = 0, app_user: bool = True, mirror: bool = True) -> str:
        """One person on both planes: ``app_user``, and the ``org_membership`` mirror."""
        email = f"m{uuid.uuid4().hex[:10]}@sgn4a.example"
        with self.engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            if app_user:
                uid = c.execute(text(
                    "INSERT INTO app_user (email, role, status, organization_id, created_at) VALUES "
                    "(:e, 'employee', :s, CAST(:o AS uuid), now() - make_interval(days => :a)) "
                    "RETURNING id"), {"e": email, "s": status, "o": org, "a": age}).scalar_one()
                if role:
                    rid = c.execute(text(
                        "INSERT INTO org_role (organization_id, slug, display_name, rank) VALUES "
                        "(CAST(:o AS uuid), :r, :r, 10) ON CONFLICT (organization_id, slug) DO "
                        "UPDATE SET display_name = EXCLUDED.display_name RETURNING id"),
                        {"o": org, "r": role}).scalar_one()
                    c.execute(text("INSERT INTO user_role (user_id, role_id, organization_id) "
                                   "VALUES (:u, :r, CAST(:o AS uuid))"), {"u": uid, "r": rid, "o": org})
            if mirror:
                iid = c.execute(text("INSERT INTO user_identity (email) VALUES (:e) RETURNING id"),
                                {"e": email}).scalar_one()
                c.execute(text("INSERT INTO org_membership (organization_id, user_id, status) "
                               "VALUES (CAST(:o AS uuid), :u, :s)"), {"o": org, "u": iid, "s": status})
        return email

    def add(self, domain: str | None, members: int = 1, *, owner: str | None = "active",
            word: str | None = None, age: int = 0) -> tuple[str, str | None]:
        """``(org id, owner address)`` of a company with ``members`` active people in all."""
        with self.engine.begin() as c:
            org = str(c.execute(text(
                "INSERT INTO organization (slug, display_name, registry_status) VALUES (:s, :s, :w) "
                "RETURNING id"), {"s": f"sgn4a-{uuid.uuid4().hex[:8]}", "w": word}).scalar_one())
            self.ids.append(org)
            if domain:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                c.execute(text("INSERT INTO organization_domain VALUES (CAST(:o AS uuid), :d, 'on', "
                               "'founder_address', now() - make_interval(days => :a))"),
                          {"o": org, "d": domain, "a": age})
        email = self.person(org, role="owner", status=owner) if owner else None
        for _ in range(members - (owner == "active")):
            self.person(org, role="member")
        return org, email

    def clean_up(self) -> None:
        with self.engine.begin() as c:
            for org in self.ids:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                c.execute(text("DELETE FROM app_user WHERE organization_id = CAST(:o AS uuid)"), {"o": org})
                c.execute(text("DELETE FROM organization WHERE id = CAST(:o AS uuid)"), {"o": org})
            c.execute(text("DELETE FROM user_identity WHERE email LIKE '%@sgn4a.example'"))


@pytest.fixture
def companies(promoted) -> Iterator[Companies]:  # noqa: F811
    made = Companies(promoted.admin_engine)
    yield made
    made.clean_up()


async def _queue_org(p: Any, email: str) -> str | None:
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        return await access._organization_for_email(email)


async def _open_to(p: Any, email: str) -> list[access.OpenCompany]:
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


#: The statement of the queue as SGN-3 left it, and as it was before SGN-3.
_QUEUE_BEFORE_SGN4A = """
    SELECT organization_id AS id FROM organization_domain WHERE domain = :domain
    UNION SELECT id FROM organization WHERE domain IS NOT NULL AND lower(domain) = :domain LIMIT 2
"""
_QUEUE_BEFORE_SGN3 = """
    SELECT id FROM organization WHERE domain IS NOT NULL AND lower(domain) = :domain LIMIT 2
"""


async def test_the_live_queue_of_the_old_column_does_not_change(promoted, act, legacy) -> None:  # noqa: F811
    """⚠️ The queue is LIVE, and no flag covers it. No box has a claim row, because
    the flag is off. So each case here has the old column alone, and the answer
    must be that of the two older statements, also for a domain of the wide list
    and for two companies of one domain."""
    alone, twice, listed = _domain(), _domain(), "samsung.co.in"
    assert listed in access.PUBLIC_MAIL_DOMAINS and listed not in access._PUBLIC_MAIL_DOMAINS
    assert act(None, "SELECT count(*) FROM organization_domain") == [(0,)]
    both = (promoted.org_a, promoted.org_b)
    for held, domain, want in (
        ({promoted.org_a: alone.upper()}, alone, promoted.org_a),
        ({promoted.org_b: listed}, listed, promoted.org_b),
        (dict.fromkeys(both, twice), twice, None),
        ({}, _domain(), None),
        ({promoted.org_a: "gmail.com"}, "gmail.com", None),
    ):
        for org in both:
            legacy(org, held.get(org))
        assert await _queue_org(promoted, f"new@{domain}") == want
        for claims in (True, False):
            now = {str(i) for (i,) in act(None, access._ORG_FOR_DOMAIN_SQL, domain=domain, claims=claims)}
            assert now == set(held), "the statement finds the companies of the column"
            for old in (_QUEUE_BEFORE_SGN4A, _QUEUE_BEFORE_SGN3):
                assert now == {str(i) for (i,) in act(None, old, domain=domain)}


async def test_a_claim_that_is_off_never_stops_another_company(promoted, act, legacy) -> None:  # noqa: F811
    """SGN-4a, risk 10. A rival with the join off takes nothing from the first company."""
    a, b, d = promoted.org_a, promoted.org_b, _domain()
    for org in (a, b):
        act(org, INSERT, o=org, d=d, p="founder_address")
    off = "UPDATE organization_domain SET join_mode = 'off'"
    assert await _queue_org(promoted, f"new@{d}") is None, "two claims that are on"
    act(b, off)
    assert await _queue_org(promoted, f"new@{d}") == a
    act(a, off)
    assert await _queue_org(promoted, f"new@{d}") is None, "two claims that are off"
    act(b, "DELETE FROM organization_domain")
    assert await _queue_org(promoted, f"new@{d}") == a, "a sole claim that is off"
    # The old column is firm, as a claim that is on. So a rival that is off loses to it.
    e = _domain()
    act(b, INSERT, o=b, d=e, p="founder_address")
    act(b, off)
    legacy(a, e)
    assert await _queue_org(promoted, f"new@{e}") == a
    # One company in both places is firm by its column, with its claim off.
    act(a, INSERT, o=a, d=e, p="founder_address")
    act(a, off)
    act(b, "UPDATE organization_domain SET join_mode = 'on'")
    assert await _queue_org(promoted, f"new@{e}") is None, "one column, and one claim that is on"


async def test_the_claim_arm_of_the_queue_reads_the_wide_list(promoted, act, legacy) -> None:  # noqa: F811
    """A claim row can hold a domain that came on the list later. No route makes one."""
    a, b, listed = promoted.org_a, promoted.org_b, "samsung.co.in"
    act(a, INSERT, o=a, d=listed, p="founder_address")
    assert await _queue_org(promoted, f"new@{listed}") is None
    legacy(b, listed)
    assert await _queue_org(promoted, f"new@{listed}") == b, "the old column has its own list"


async def test_a_subdomain_and_a_public_domain_match_nobody(promoted, act, flag, legacy, companies) -> None:  # noqa: F811
    d = _domain()
    org, _ = companies.add(d)
    act(promoted.org_a, INSERT, o=promoted.org_a, d=d, p="founder_address")
    act(promoted.org_a, INSERT, o=promoted.org_a, d="gmail.com", p="founder_address")
    legacy(promoted.org_b, "outlook.com")
    for email in (f"new@eu.{d}", "new@gmail.com", "new@outlook.com", "nobody"):
        assert await _queue_org(promoted, email) is None
        assert await _open_to(promoted, email) == []
    # The org of the fixture has no owner row, so only the other one is on the list.
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == [org]


async def test_a_join_lists_the_companies_that_are_on(promoted, act, flag, legacy, companies) -> None:  # noqa: F811
    d, e = _domain(), _domain()
    (on, owner), (off, _) = companies.add(d, 3), companies.add(d, 4)
    act(off, "UPDATE organization_domain SET join_mode = 'off'")
    [found] = await _open_to(promoted, f"New@{d.upper()}")
    assert found == {"id": on, "name": found["name"], "owner": owner, "members": 3}
    assert found["name"].startswith("sgn4a-")
    # The old column alone opens nothing: nobody turned the join on there.
    bare, _ = companies.add(None)
    legacy(bare, e)
    assert await _open_to(promoted, f"new@{e}") == []


async def test_the_five_companies_with_the_most_members_come_first(promoted, flag, companies) -> None:  # noqa: F811
    """Six real companies. The smallest claimed FIRST, so the date alone would keep it."""
    d = _domain()
    made = {n: companies.add(d, n, age=age) for n, age in
            ((1, 9), (4, 1), (2, 8), (6, 2), (3, 3), (5, 7))}
    found = await _open_to(promoted, f"new@{d}")
    assert [(c["id"], c["owner"], c["members"]) for c in found] == [
        (*made[n], n) for n in (6, 5, 4, 3, 2)]
    # An invited, a suspended and a removed person are not members.
    for status in ("invited", "suspended", "removed"):
        for _ in range(3):
            companies.person(made[1][0], status=status)
    assert await _open_to(promoted, f"new@{d}") == found
    # The older claim comes first when the counts are equal.
    companies.person(made[1][0])
    companies.person(made[1][0])
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == [
        made[n][0] for n in (6, 5, 4, 1, 3)]


async def test_a_dead_company_takes_no_place(promoted, act, flag, companies) -> None:  # noqa: F811
    d, small = _domain(), []
    for word in ("suspended", "cancelled", "deleted"):
        companies.add(d, 6, word=word)
    for word in (None, "active", "trial", "past_due"):
        small.append(companies.add(d, 2, word=word, age=10 - len(small))[0])
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == small


@pytest.mark.parametrize("owner", [None, "suspended", "removed", "invited"])
async def test_a_company_with_no_active_owner_takes_no_place(promoted, flag, companies, owner) -> None:  # noqa: F811
    """Six real companies, and two big ones that nobody owns now."""
    d = _domain()
    for _ in range(2):
        companies.add(d, 4, owner=owner)
    real = [companies.add(d, 2, age=10 - i)[0] for i in range(6)]
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == real[:5]


async def test_the_owner_on_the_list_is_active_and_always_the_same(promoted, act, flag, companies) -> None:  # noqa: F811
    d = _domain()
    org, founder = companies.add(d, 1)
    left = companies.person(org, role="owner", status="removed", age=30)
    older = companies.person(org, role="owner", age=20)
    companies.person(org, role="admin", age=40)
    [found] = await _open_to(promoted, f"new@{d}")
    assert (found["owner"], found["members"]) == (older, 3)
    assert older not in (founder, left)
    # Two owners of one age: the address decides.
    act(org, "UPDATE app_user SET created_at = now()")
    for _ in range(2):
        [found] = await _open_to(promoted, f"new@{d}")
        assert found["owner"] == min(founder, older)


async def test_an_owner_that_the_mirror_missed_is_one_member(promoted, act, flag, companies) -> None:  # noqa: F811
    d = _domain()
    org, owner = companies.add(d, 1)
    act(None, "DELETE FROM org_membership WHERE organization_id = CAST(:o AS uuid)", o=org)
    [found] = await _open_to(promoted, f"new@{d}")
    assert (found["owner"], found["members"]) == (owner, 1)


async def test_the_flag_filters_the_companies_before_the_limit(promoted, flag, companies) -> None:  # noqa: F811
    d = _domain()
    orgs = [companies.add(d, age=10 - i)[0] for i in range(7)]
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == orgs[:5]
    flag(f"{orgs[6].upper()},{orgs[5]}")
    assert [c["id"] for c in await _open_to(promoted, f"new@{d}")] == orgs[5:]
    flag("")
    assert await _open_to(promoted, f"new@{d}") == []


async def test_a_fault_of_the_owner_read_is_not_no_owner(promoted, flag, companies, monkeypatch) -> None:  # noqa: F811
    d = _domain()
    companies.add(d)
    monkeypatch.setattr(access, "_ACTIVE_OWNER_SQL", "SELECT 1/0")
    with pytest.raises(DBAPIError):
        await _open_to(promoted, f"new@{d}")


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

    async def withdraw(self, user: UserContext) -> dict[str, Any]:
        return await self._call(user, lambda: route.withdraw_domain_join(user))

    def trail(self) -> list[tuple]:
        """The audit rows that a withdraw wrote, with the tenant of each one."""
        with self.p.admin_engine.connect() as c:
            found: list[tuple] = []
            for org in (self.p.org_a, self.p.org_b):
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                found += [tuple(r) for r in c.execute(text(
                    "SELECT actor, target, organization_id::text, payload FROM audit_event WHERE "
                    "action = 'org.domain_join_withdrawn' AND organization_id = CAST(:o AS uuid) "
                    "ORDER BY payload->>'domain'"), {"o": org})]
            return found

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
            c.execute(text("DELETE FROM audit_event WHERE action = 'org.domain_join_withdrawn'"))


async def test_an_owner_turns_the_join_on_and_off(world) -> None:
    priya, org = world.person("owner"), world.p.org_a
    off = {"domain": world.domain, "public": False, "join": False, "domains": [], "claimed": []}
    on = {**off, "join": True, "domains": [world.domain], "claimed": [world.domain]}
    assert await world.read(priya) == off
    assert world.rows() == [], "a read writes no claim"
    assert await world.put(priya, True) == on
    assert await world.read(priya) == on
    assert world.rows() == [(org, world.domain, "on", "founder_address")]
    assert await world.put(priya, True) == on
    assert await world.put(priya, False) == {**off, "claimed": [world.domain]}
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
    ana = world.person("owner")
    await world.put(ana, True)
    held, trail = world.rows(), list(world.audit)
    for call in (world.read(user), world.put(user, True), world.put(user, False),
                 world.withdraw(user)):
        with pytest.raises(HTTPException) as err:
            await call
        assert err.value.status_code == 403
    assert world.rows() == held and len(held) == 1
    assert world.audit == trail and world.trail() == []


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
                                       "domains": [world.domain], "claimed": [world.domain]}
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


# ── The withdraw (SGN-4a) ───────────────────────────────────────────────────


async def test_an_owner_withdraws_each_claim_with_one_audit_row_for_each(world, act) -> None:
    priya, org, other = world.person("owner"), world.p.org_a, _domain()
    act(org, INSERT, o=org, d=other, p="founder_address")
    act(org, "UPDATE organization_domain SET join_mode = 'off'")
    await world.put(priya, True)
    ben = world.person("owner", org=world.p.org_b)
    await world.put(ben, True)
    gone = {"domain": world.domain, "public": False, "join": False, "domains": [], "claimed": []}
    before = await world.read(priya)
    assert before["claimed"] == sorted([world.domain, other]) and before["domains"] == [world.domain]
    assert await world.withdraw(priya) == gone
    # The claim of the other company on the SAME domain stays.
    assert world.rows() == [(world.p.org_b, world.domain, "on", "founder_address")]
    want = [(f"user:{priya.email}", "org:h3rls-a", org, {"domain": d})
            for d in sorted([world.domain, other])]
    assert world.trail() == want
    # A second withdraw is a quiet success, and a claim can come back.
    assert await world.withdraw(priya) == gone
    assert world.trail() == want
    assert (await world.put(priya, True))["claimed"] == [world.domain]


async def test_the_queue_goes_back_to_the_other_company_after_a_withdraw(world) -> None:
    """Risk 10: one owner of two rivals withdraws, and the queue of the other works."""
    ana, ben = world.person("owner"), world.person("owner", org=world.p.org_b)
    await world.put(ana, True)
    await world.put(ben, True)
    assert await _queue_org(world.p, f"new@{world.domain}") is None
    await world.withdraw(ben)
    assert await _queue_org(world.p, f"new@{world.domain}") == world.p.org_a
    await world.withdraw(ana)
    assert await _queue_org(world.p, f"new@{world.domain}") is None


async def test_the_audit_and_the_delete_land_together_or_not_at_all(world, monkeypatch) -> None:
    priya = world.person("owner")
    await world.put(priya, True)
    held = world.rows()
    real = route.write_admin_change

    async def then_fail(*args: Any, **kw: Any) -> None:
        await real(*args, **kw)
        raise RuntimeError("the audit failed")

    monkeypatch.setattr(route, "write_admin_change", then_fail)
    with pytest.raises(RuntimeError):
        await world.withdraw(priya)
    assert world.rows() == held and world.trail() == []


async def test_a_withdraw_in_a_session_of_another_tenant_takes_nothing(world) -> None:
    """The guard behind the door: RLS keeps the claim, although the org id is right."""
    p, priya = world.p, world.person("owner")
    await world.put(priya, True)
    url = p.app_url.render_as_string(hide_password=False)
    async with tenant_engine_scope(url), tenant_session(p.org_b) as db:
        assert await access.withdraw_company_domains(db, p.org_a) == []
        assert await access.withdraw_company_domains(db, p.org_b) == []
    assert len(world.rows()) == 1
    # The other layer, alone: a wrong org id takes nothing from the bound company.
    async with tenant_engine_scope(url), tenant_session(p.org_a) as db:
        assert await access.withdraw_company_domains(db, p.org_b) == []
    assert len(world.rows()) == 1


async def test_the_flag_off_keeps_the_claims_from_a_withdraw(world, flag) -> None:
    priya = world.person("owner")
    await world.put(priya, True)
    flag(world.p.org_b)
    with pytest.raises(HTTPException) as err:
        await world.withdraw(priya)
    assert err.value.status_code == 404 and len(world.rows()) == 1
