"""SGN-5 (task 6618): the claim of a new company, on a real database (R8).

Spec: ``project-docs/specs/signin_and_joining.md`` §3.1, §4.2 and §8 (SGN-5).
Code: ``gateway/routes/signup.py`` and ``gateway/routes/signup_domain.py``.

Each sign-up runs through the route handler as ``acb_app_h3rls``, a role that
row security binds. Only the Console is a stand-in. The gate is
``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_audit
import acb_auth.access as access
from acb_auth import UserContext, UserRole
from acb_auth.console_resolve import ConsoleProvisionUnavailable
from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.provisioning import provision_local_organization
from gateway.routes import signup as route
from gateway.routes import signup_domain as claim
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, promoted  # noqa: F401

pytestmark = _DB_GATE


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_signup_domain_r8.py" in r8_lists.must_run()


class _Body:
    def __init__(self, body: dict) -> None:
        self.body = body

    async def json(self) -> dict:
        return self.body


class World:
    def __init__(self, p: Any) -> None:
        self.p = p
        self.dsn = p.app_url.render_as_string(hide_password=False)
        self.domain = f"d{uuid.uuid4().hex[:12]}.example"
        self.audit: list[tuple] = []
        self.console: Any = None

    def slug(self) -> str:
        return f"sgn5-{uuid.uuid4().hex[:10]}"

    def email(self) -> str:
        return f"p{uuid.uuid4().hex[:10]}@{self.domain}"

    async def sign_up(self, slug: str, email: str, **extra: Any) -> dict:
        """One sign-up in its own engine scope, unless the caller holds one."""
        body = {"slug": slug, "display_name": "Acme Labs", "registered_state": "KA",
                "domain_join": True, **extra}
        return await route.provision_signup(
            _Body(body), UserContext(email=email, role=UserRole.EMPLOYEE))

    def sql(self, statement: str, **params: Any) -> list[tuple]:
        with self.p.admin_engine.begin() as c:
            res = c.execute(text(statement), params)
            return [tuple(r) for r in res] if res.returns_rows else []

    def claims(self) -> list[tuple]:
        """``(slug, join_mode, proof)`` of each claim of this world's domain."""
        return self.sql(
            "SELECT o.slug, d.join_mode, d.proof FROM organization_domain d "
            "JOIN organization o ON o.id = d.organization_id "
            "WHERE d.domain = :d ORDER BY d.set_at, o.slug", d=self.domain)

    def org(self, slug: str) -> str | None:
        rows = self.sql("SELECT id::text FROM organization WHERE slug = :s", s=slug)
        return rows[0][0] if rows else None


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    for name, value in {"SELF_SERVE_SIGNUP_ENABLED": "true", "SIGNIN_LANDING_ENABLED": "true",
                        "SIGNUP_DOMAIN_CLAIM_ENABLED": "true", "DOMAIN_JOIN_ORGS": "*"}.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    w = World(promoted)

    async def console(*_a, **_k):
        if w.console:
            await w.console()

    monkeypatch.setattr(route, "provision_org_on_console", console)
    monkeypatch.setattr(acb_audit, "record", lambda ev: w.audit.append(
        (ev.actor, ev.action, ev.target, ev.organization_id, ev.payload)))
    yield w
    get_settings.cache_clear()


async def test_a_new_company_is_open_to_the_domain_of_its_founder(world) -> None:
    slug, email = world.slug(), world.email()
    async with tenant_engine_scope(world.dsn):
        assert (await world.sign_up(slug, email.upper()))["admit"] is True
        # The reader of the join (SGN-4) lists it for a colleague.
        open_to = await access.companies_open_to_domain(f"arjun@{world.domain}")
    org = world.org(slug)
    assert world.claims() == [(slug, "on", "founder_address")]
    # SGN-4a adds the owner and the size to each entry. This test reads who it is.
    assert [(c["id"], c["name"]) for c in open_to] == [(org, "Acme Labs")]
    assert world.audit == [(f"user:{email.upper()}", "org.domain_join_on", f"org:{slug}", org,
                            {"domain": world.domain, "via": "signup"})]
    # The old column stays empty: no second record of the claim.
    assert world.sql("SELECT domain FROM organization WHERE slug = :s", s=slug) == [(None,)]


@pytest.mark.parametrize("extra", [{"domain_join": False}, {"domain_join": None}])
async def test_the_switch_off_makes_the_company_and_no_claim(world, extra) -> None:
    slug = world.slug()
    async with tenant_engine_scope(world.dsn):
        assert (await world.sign_up(slug, world.email(), **extra))["admit"] is True
    assert world.org(slug)
    assert world.claims() == [] == world.audit


async def test_a_public_address_makes_the_company_and_no_claim(world) -> None:
    slug = world.slug()
    async with tenant_engine_scope(world.dsn):
        out = await world.sign_up(slug, f"p{uuid.uuid4().hex[:10]}@gmail.com")
    assert out["admit"] is True
    org = world.org(slug)
    assert org
    assert world.sql("SELECT count(*) FROM organization_domain "
                     "WHERE organization_id = CAST(:o AS uuid)", o=org) == [(0,)]
    assert world.audit == []


async def test_a_refused_claim_leaves_the_company_and_its_owner(world, monkeypatch) -> None:
    """The database refuses the write itself: the company stands on both planes."""
    lines = []
    monkeypatch.setattr(claim._log, "error", lambda event, **k: lines.append(event))
    monkeypatch.setattr(access, "_OPEN_DOMAIN_SQL",
                        access._OPEN_DOMAIN_SQL.replace("'founder_address'", "'not_a_proof'"))
    slug, email = world.slug(), world.email()
    async with tenant_engine_scope(world.dsn):
        assert (await world.sign_up(slug, email))["admit"] is True
        monkeypatch.undo()
        assert await access.membership_of(email) == (slug, "Acme Labs")
        # The owner turns it on later, as Settings does, with the same writer.
        async with tenant_session(world.org(slug)) as db:
            assert await access.open_company_to_domain(db, world.org(slug), email) == [world.domain]
    assert lines == ["signup.domain_claim_failed"]
    assert world.audit == []
    assert world.claims() == [(slug, "on", "founder_address")]


async def test_a_retry_after_a_console_refusal_makes_one_claim(world) -> None:
    async def down() -> None:
        # The company stands here, half made, and nothing is claimed yet.
        assert world.claims() == []
        raise ConsoleProvisionUnavailable("503")

    slug, email = world.slug(), world.email()
    async with tenant_engine_scope(world.dsn):
        world.console = down
        assert (await world.sign_up(slug, email))["code"] == "ConsoleUnavailable"
        assert world.org(slug) is None
        assert world.claims() == [] == world.audit
        world.console = None
        assert (await world.sign_up(slug, email))["admit"] is True
    assert world.claims() == [(slug, "on", "founder_address")]
    assert len(world.audit) == 1


async def test_a_retry_on_a_company_that_stayed_claims_nothing(world, monkeypatch) -> None:
    """The process died after step 1, so a company stands with no claim."""
    slug, email = world.slug(), world.email()
    async with tenant_engine_scope(world.dsn):
        await provision_local_organization(slug, "Acme Labs", email)
        assert (await world.sign_up(slug, email))["code"] == "AlreadyMember"
        # An org with no owner: a customer that a person made by hand.
        bare = world.slug()
        await provision_local_organization(bare, "Bare Co")
        assert (await world.sign_up(bare, world.email()))["admit"] is True
    assert world.claims() == [] == world.audit


async def test_a_slow_second_request_never_turns_the_join_on_again(world, monkeypatch) -> None:
    """Two requests of one founder. The slower one read "free" on each check, and
    then the owner turned the join off. The create under the lock is the proof."""
    slug, email = world.slug(), world.email()
    async with tenant_engine_scope(world.dsn):
        assert (await world.sign_up(slug, email))["admit"] is True
        org = world.org(slug)
        async with tenant_session(org) as db:
            assert await access.close_company_to_domains(db, org) == [world.domain]

        async def nothing(*_a, **_k):
            return None

        for name in ("membership_of", "org_owner_of", "organization_id_for_slug"):
            monkeypatch.setattr(route, name, nothing)
        assert (await world.sign_up(slug, email))["admit"] is True
    assert world.claims() == [(slug, "off", "founder_address")]
    assert len(world.audit) == 1


async def test_two_requests_at_once_make_one_claim(world, monkeypatch) -> None:
    async def nothing(*_a, **_k):
        return None

    for name in ("membership_of", "org_owner_of", "organization_id_for_slug"):
        monkeypatch.setattr(route, name, nothing)
    slug, email = world.slug(), world.email()
    async with tenant_engine_scope(world.dsn):
        both = await asyncio.gather(world.sign_up(slug, email), world.sign_up(slug, email))
    assert [b["admit"] for b in both] == [True, True]
    assert world.claims() == [(slug, "on", "founder_address")]
    assert len(world.audit) == 1


async def test_the_claim_changes_no_company_that_existed(world) -> None:
    """Another company of the domain, with the join off, keeps each of its rows."""
    first, second = world.slug(), world.slug()
    async with tenant_engine_scope(world.dsn):
        await world.sign_up(first, world.email(), domain_join=True)
        async with tenant_session(world.org(first)) as db:
            await access.close_company_to_domains(db, world.org(first))
        await world.sign_up(second, world.email())
    assert sorted(world.claims()) == sorted([(first, "off", "founder_address"),
                                             (second, "on", "founder_address")])


async def test_a_box_whose_join_covers_no_new_company_writes_no_claim(world, monkeypatch) -> None:
    """§10 risk 10: a claim counts in the live request queue, whatever the flag.
    So a claim that no person can join, and no owner can turn off, is not written."""
    first, second = world.slug(), world.slug()
    async with tenant_engine_scope(world.dsn):
        await world.sign_up(first, world.email())
        monkeypatch.setenv("DOMAIN_JOIN_ORGS", str(world.org(first)))
        get_settings.cache_clear()
        assert (await world.sign_up(second, world.email()))["admit"] is True
        assert await access._organization_for_email(f"new@{world.domain}") == world.org(first)
    assert world.claims() == [(first, "on", "founder_address")]
