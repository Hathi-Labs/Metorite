"""SGN-8 (task 6621): one create writes the Console org AND the company in the app.

Spec: ``project-docs/specs/signin_and_joining.md`` §4.6 and §8 (rung 3).

On 2026-12-23 an operator made a customer in the operator console. The Console
held the org, and the app had no company for it, so its owner could not get in
(task 6592). The gateway door ``POST /internal/operator/organizations/{slug}/
provision`` closes that gap, and this suite proves it.

⚠️ **R8 on BOTH planes, with a login that cannot bypass row security.** The
Console is its REAL app on its real database. The gateway is its REAL app too,
over ASGI. The tenant plane is the phase-4 promoted catalog of the RLS
rehearsal, read and written as ``acb_app_h3rls``: no superuser, no BYPASSRLS.
A superuser run hides the first fault that this suite found: under row security
the database never raises ``P1001`` for an owner of another company.

"Writes nothing" is a comparison of EVERY ROW of EVERY TABLE of both planes,
before and after. A count agrees with an update in place.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import httpx
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

_CONSOLE_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
_CC_GATE = pytest.mark.skipif(
    not _CONSOLE_URL,
    reason="CUSTOMER_CONSOLE_DATABASE_URL unset. R8 needs a real Postgres. A skip is not a pass.",
)

INTERNAL = "test-internal-token"
OPERATOR = "test-gateway-operator-token"
CONSOLE_OPERATOR = "test-console-operator-token"
ACT = "organization_provision"
ELSEWHERE = "This address already belongs to another company."


def test_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_provision_both_planes_r8.py" in r8_lists.must_run()


# ── The world ───────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def console_db():
    eng = create_engine(_CONSOLE_URL, future=True)
    with eng.begin() as c:
        apply_ladder(c)
    yield eng
    eng.dispose()


class _World:
    """Both planes, and the acts of the operator console on them."""

    def __init__(self, promoted, console_db, label, deployment_id):  # noqa: F811
        self.tenant = promoted.admin_engine
        self.dsn = promoted.app_url.render_as_string(hide_password=False)
        self.org_a = promoted.org_a
        self.console = console_db
        self.label = label
        self.deployment_id = deployment_id
        self.audit: list[tuple[tuple, dict]] = []

    # ── the Console plane ──

    def create_on_console(self, slug: str, owner: str, **extra: Any):
        from customer_console.main import app
        from fastapi.testclient import TestClient

        body = {"slug": slug, "name": "Example Foods", "owner_email": owner,
                "deployment_label": self.label, "core_seats": 3, **extra}
        return TestClient(app).post(
            "/orgs/provision", json=body,
            headers={"Authorization": f"Bearer {CONSOLE_OPERATOR}"})

    def console_sql(self, sql: str, **params: Any) -> list[tuple]:
        with self.console.begin() as c:
            res = c.execute(text(sql), params)
            return [tuple(r) for r in res] if res.returns_rows else []

    # ── the tenant plane ──

    async def door(self, slug: str, *, check: dict | None = None, acts: bool = True,
                   operator: str | None = OPERATOR, bearer: str = INTERNAL,
                   params: dict | None = None, json: Any = None) -> httpx.Response:
        from gateway.main import app

        headers = {"Authorization": f"Bearer {bearer}"}
        if operator is not None:
            headers["X-Operator-Token"] = operator
        if check is not None:
            params, json = {"check": "true"}, check
        async with (
            tenant_engine_scope(self.dsn),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://gateway.test") as client,
        ):
            return await client.post(
                f"/internal/operator/organizations/{slug}/provision",
                headers=headers, params=params, json=json)

    async def check(self, slug: str, owner: str) -> httpx.Response:
        return await self.door(slug, check={"name": "Example Foods", "owner_email": owner})

    async def sweep(self):
        from acb_auth.console_resolve import bootstrap_placed_orgs

        async with tenant_engine_scope(self.dsn):
            return await bootstrap_placed_orgs()

    async def tenant_org(self, slug: str, owner: str) -> str:
        """A company that a person made here by themselves, with no Console org."""
        from acb_common.provisioning import provision_local_organization

        async with tenant_engine_scope(self.dsn):
            return await provision_local_organization(slug, "Born Here", owner)

    def tenant_sql(self, sql: str, **params: Any) -> list[tuple]:
        with self.tenant.begin() as c:
            res = c.execute(text(sql), params)
            return [tuple(r) for r in res] if res.returns_rows else []

    def owners(self, slug: str) -> list[tuple[str, str]]:
        """``(email, status)`` of each person that holds ``owner`` in the app."""
        return sorted(self.tenant_sql(
            "SELECT u.email, u.status FROM user_role ur "
            "JOIN org_role r ON r.id = ur.role_id AND r.slug = 'owner' "
            "JOIN organization o ON o.id = r.organization_id "
            "JOIN app_user u ON u.id = ur.user_id AND u.organization_id = o.id "
            "WHERE o.slug = :s", s=slug))

    def tenant_orgs(self, slug: str) -> int:
        return self.tenant_sql("SELECT count(*) FROM organization WHERE slug = :s", s=slug)[0][0]

    # ── both ──

    def snapshot(self) -> dict[str, list[str]]:
        """Every row of every table of both planes, as text."""
        out: dict[str, list[str]] = {}
        for plane, eng in (("console", self.console), ("tenant", self.tenant)):
            with eng.connect() as c:
                tables = c.execute(text(
                    "SELECT quote_ident(tablename) FROM pg_tables "
                    "WHERE schemaname = 'public' ORDER BY 1")).scalars().all()
                for table in tables:
                    rows = c.execute(text(f"SELECT t::text FROM {table} t ORDER BY 1"))
                    out[f"{plane}.{table}"] = list(rows.scalars())
        return out


def _slug() -> str:
    return f"sgn8-{uuid.uuid4().hex[:8]}"


def _owner(tag: str = "owner") -> str:
    return f"{tag}.{uuid.uuid4().hex[:8]}@foods.example"


@pytest.fixture
def world(promoted, console_db, monkeypatch):  # noqa: F811
    from acb_common.settings import get_settings
    from customer_console import auth
    from customer_console.main import app as console_app
    from gateway.routes import operator as op

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", CONSOLE_OPERATOR)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    label = f"sgn8-{uuid.uuid4().hex[:8]}"
    with console_db.begin() as c:
        dep = ensure_deployment(c, label=label)
        key = mint_deployment_key(
            c, deployment_id=dep,
            capabilities=[auth.RESOLVE_CAPABILITY, auth.PROVISION_CAPABILITY])
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.invalid")
    monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", key)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", OPERATOR)
    monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", f"member_add,{ACT}")
    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    get_settings.cache_clear()
    monkeypatch.setattr(
        "acb_auth.console_resolve._new_http_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.ASGITransport(app=console_app)))
    w = _World(promoted, console_db, label, dep)
    monkeypatch.setattr(op, "record_admin_change",
                        lambda *a, **k: w.audit.append((a, k)))
    yield w
    get_settings.cache_clear()


pytestmark: list = []
_R8 = [_DB_GATE, _CC_GATE]


def r8(fn):
    for mark in _R8:
        fn = mark(fn)
    return fn


# ── One create writes both planes ───────────────────────────────────────────


@r8
async def test_the_login_of_this_suite_cannot_bypass_row_security(world) -> None:
    eng = create_engine(world.dsn, future=True)
    with eng.connect() as c:
        row = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                             "WHERE rolname = current_user")).one()
    eng.dispose()
    assert tuple(row) == (False, False)


@r8
async def test_one_create_writes_the_console_org_and_the_company(world) -> None:
    slug, owner = _slug(), _owner()
    assert (await world.check(slug, owner)).json() == {
        "slug": slug, "eligible": True, "exists": False}

    made = world.create_on_console(slug, owner, billing_state="KA")
    assert made.status_code == 200, made.text
    assert made.json()["created"] is True
    r = await world.door(slug)

    assert r.status_code == 200, r.text
    org_id = world.tenant_sql("SELECT id::text FROM organization WHERE slug = :s", s=slug)[0][0]
    assert r.json() == {"slug": slug, "organization_id": org_id, "created": True}
    # The owner is ACTIVE and holds the owner role, and nobody else is there.
    assert world.owners(slug) == [(owner, "active")]
    assert world.tenant_sql("SELECT count(*) FROM app_user WHERE organization_id = "
                            "CAST(:o AS uuid)", o=org_id) == [(1,)]
    # The name, the GST state and the mirror mark came from the Console.
    assert world.tenant_sql(
        "SELECT display_name, billing_state, console_mirrored_at IS NOT NULL "
        "FROM organization WHERE slug = :s", s=slug) == [("Example Foods", "KA", True)]
    # The owner holds one seat on the Console, and one audit row names the act.
    assert world.console_sql(
        "SELECT i.email FROM seat_assignment a JOIN organization o ON o.id = a.organization_id "
        "JOIN user_identity i ON i.id = a.user_identity_id "
        "WHERE o.slug = :s AND a.released_at IS NULL", s=slug) == [(owner,)]
    assert [(a[0][1], a[1]["organization_id"], a[1]["owner"]) for a in world.audit] == [
        ("org.provisioned", org_id, owner)]


@r8
async def test_a_second_create_changes_nothing_on_either_plane(world) -> None:
    slug, owner = _slug(), _owner()
    first = world.create_on_console(slug, owner)
    await world.door(slug)
    world.audit.clear()
    before = world.snapshot()
    assert any(before.values()), "an empty snapshot proves nothing"

    check = await world.check(slug, owner)
    again = world.create_on_console(slug, owner)
    door = await world.door(slug)

    assert check.json() == {"slug": slug, "eligible": True, "exists": True}
    assert again.status_code == 200
    assert again.json() == {
        "organization_id": first.json()["organization_id"], "slug": slug, "created": False}
    assert door.status_code == 200, door.text
    assert door.json()["created"] is False
    # The Console keeps one record of the act, and that record says "no change".
    after = world.snapshot()
    new = set(after.pop("console.control_audit")) - set(before.pop("console.control_audit"))
    assert after == before
    [record] = new
    assert "org.provision" in record and '""changed"": false' in record
    assert world.audit == []


@r8
async def test_it_makes_one_company_and_never_sweeps_the_others(world) -> None:
    slug, other = _slug(), _slug()
    world.create_on_console(slug, _owner())
    world.create_on_console(other, _owner())
    assert (await world.door(slug)).json()["created"] is True
    assert (world.tenant_orgs(slug), world.tenant_orgs(other)) == (1, 0)


@r8
async def test_a_refusal_that_the_owner_met_before_is_dropped(world) -> None:
    """OB-0b: a sign-in before the create caches a refusal for 60 seconds."""
    from acb_auth import EffectiveAccess, access

    slug, owner = _slug(), _owner()
    access._cache_put(owner, EffectiveAccess(is_active=False))
    world.create_on_console(slug, owner)
    await world.door(slug)
    assert access._cache_get(owner) is None


# ── The check mode writes nothing ───────────────────────────────────────────


@r8
async def test_the_check_writes_nothing_and_leaves_no_company(world) -> None:
    slug, owner = _slug(), _owner()
    before = world.snapshot()
    r = await world.check(slug, owner)
    assert r.status_code == 200, r.text
    assert world.snapshot() == before
    assert world.audit == []


@r8
async def test_the_check_takes_a_body_and_the_write_takes_none(world) -> None:
    slug = _slug()
    body = {"name": "Example Foods", "owner_email": _owner()}
    assert (await world.door(slug, params={"check": "true"})).status_code == 422
    assert (await world.door(slug, json=body)).status_code == 422
    for extra in ({"organization_id": "x"}, {"role": "owner"}):
        assert (await world.door(slug, check={**body, **extra})).status_code == 422
    bad = await world.door(slug, check={**body, "owner_email": "nobody"})
    assert bad.status_code == 400


# ── The owner of another company ────────────────────────────────────────────


@r8
async def test_the_database_hides_the_other_company_and_the_seam_names_the_case(world) -> None:
    """The trap. ``P1001`` never fires under row security: the upsert meets the
    hidden row and Postgres answers 42501 with "USING expression"."""
    from acb_common.provisioning import OwnerBelongsElsewhere, provision_local_organization

    owner, first, second = _owner(), _slug(), _slug()
    first_id = await world.tenant_org(first, owner)
    async with tenant_engine_scope(world.dsn):
        with pytest.raises(OwnerBelongsElsewhere) as err:
            await provision_local_organization(second, "Second", owner.upper())
    cause = err.value.__cause__
    assert cause.orig.sqlstate == "42501"
    assert "(USING expression)" in str(cause.orig)
    assert first_id not in str(err.value)
    assert owner not in str(err.value)
    assert world.tenant_orgs(second) == 0


@r8
async def test_an_owner_of_another_company_is_refused_before_any_write(world, capfd) -> None:
    owner, theirs, slug = _owner(), _slug(), _slug()
    their_id = await world.tenant_org(theirs, owner)
    before = world.snapshot()
    capfd.readouterr()

    r = await world.check(slug, owner)

    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"reason": "owner_belongs_elsewhere", "message": ELSEWHERE}
    said = r.text + "".join(capfd.readouterr())
    assert their_id not in said, "the refusal or the log named the other company"
    assert theirs not in said
    assert world.snapshot() == before

    # The write mode refuses it too, when the Console org exists already.
    world.create_on_console(slug, owner)
    capfd.readouterr()
    w = await world.door(slug)
    assert w.status_code == 409
    assert w.json()["detail"]["message"] == ELSEWHERE
    said = w.text + "".join(capfd.readouterr())
    assert their_id not in said and theirs not in said
    assert world.tenant_orgs(slug) == 0
    assert world.owners(theirs) == [(owner, "active")]


class _Log:
    """Keeps each line of a structlog logger, with every field."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, dict]] = []

    def __getattr__(self, _level):
        return lambda event, **kw: self.lines.append((event, kw))

    def of(self, event: str) -> list[dict]:
        return [kw for ev, kw in self.lines if ev == event]


@r8
@pytest.mark.parametrize("name", ["OwnerBelongsElsewhere", "SlugOwnedByAnother"])
async def test_no_log_line_holds_the_text_of_a_refusal(world, monkeypatch, name) -> None:
    """The text of ``P1001`` holds the other company's id. A test through the
    database cannot see a leak here, because row security hides that text. So
    this one raises each refusal with a secret in it."""
    from acb_auth import console_resolve
    from acb_common import provisioning
    from gateway.routes import operator as op

    secret = f"org {uuid.uuid4()}"

    async def refuse(*_a, **_k):
        raise getattr(provisioning, name)(f"already belongs to {secret}")

    door, sweep = _Log(), _Log()
    monkeypatch.setattr(op, "_log", door)
    monkeypatch.setattr(console_resolve, "_log", sweep)
    monkeypatch.setattr(op, "provision_local_organization", refuse)
    monkeypatch.setattr(provisioning, "provision_local_organization", refuse)
    owner, slug = _owner(), _slug()
    checked = await world.check(slug, owner)
    world.create_on_console(slug, owner)
    written = await world.door(slug)
    summary = await world.sweep()

    assert (checked.status_code, written.status_code, summary.refused) == (409, 409, 1)
    assert [kw["error"] for kw in door.of("operator_provision_refused")] == [name, name]
    assert [kw["error"] for kw in sweep.of("console_resolve.bootstrap_refused")] == [name]
    said = f"{checked.text}{written.text}{door.lines}{sweep.lines}"
    assert secret not in said


@r8
async def test_a_second_owner_of_the_customer_is_refused_by_the_check(world) -> None:
    """The write takes the owner of the roster, and the form names the typed one.
    So a typed second owner stops before any write (SGN-8 review)."""
    first, second, slug = _owner("first"), _owner("second"), _slug()
    world.create_on_console(slug, first)
    world.console_sql(
        "WITH p AS (INSERT INTO user_identity (email) VALUES (:e) RETURNING id) "
        "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
        "SELECT o.id, p.id, 'owner', 'active' FROM organization o, p WHERE o.slug = :s",
        e=second, s=slug)
    before = world.snapshot()

    r = await world.check(slug, second)

    assert r.status_code == 409, r.text
    assert r.json()["detail"]["reason"] == "owner_is_another"
    assert first not in r.text, "the refusal named the other owner"
    assert world.snapshot() == before
    # The owner of the roster passes, in any case, and the write is for them.
    assert (await world.check(slug, first.upper())).status_code == 200
    assert (await world.door(slug)).json()["created"] is True
    assert world.owners(slug) == [(first, "active")]


class _Orig(Exception):
    def __init__(self, message: str, sqlstate: str) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


@pytest.mark.parametrize(("message", "sqlstate", "hidden"), [
    ('new row violates row-level security policy (USING expression) for table "app_user"',
     "42501", True),
    # A WITH CHECK refusal: a session bound to the wrong tenant. A defect.
    ('new row violates row-level security policy for table "app_user"', "42501", False),
    # The same words about another table are not about the owner.
    ('new row violates row-level security policy (USING expression) for table "org_role"',
     "42501", False),
    ("permission denied for table app_user", "42501", False),
    ('(USING expression) for table "app_user"', "23505", False),
])
def test_only_the_hidden_owner_row_is_translated(message, sqlstate, hidden) -> None:
    from acb_common.provisioning import OwnerBelongsElsewhere, _translate_refusal
    from sqlalchemy.exc import DBAPIError

    out = _translate_refusal(DBAPIError("SELECT provision_organization(...)", {},
                                        _Orig(message, sqlstate)))
    assert isinstance(out, OwnerBelongsElsewhere) if hidden else out is None


@r8
async def test_a_with_check_refusal_stays_an_error(world) -> None:
    """The bind inside the SQL is what makes the write legal. Without it the
    database refuses the NEW row, and that must never read as a clear reason."""
    from acb_common.provisioning import ProvisioningRefused, _translate_refusal
    from sqlalchemy.exc import DBAPIError

    eng = create_engine(world.dsn, future=True)
    try:
        with eng.connect() as c, c.begin(), pytest.raises(DBAPIError) as err:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": str(uuid.uuid4())})
            c.execute(text("INSERT INTO app_user (email, display_name, role, status, "
                           "organization_id) VALUES (:e, :e, 'employee', 'active', "
                           "CAST(:o AS uuid))"), {"e": _owner(), "o": world.org_a})
    finally:
        eng.dispose()
    assert err.value.orig.sqlstate == "42501"
    assert not isinstance(_translate_refusal(err.value), ProvisioningRefused)


# ── A company that exists ───────────────────────────────────────────────────


@r8
async def test_a_slug_of_another_companys_own_signup_is_refused(world) -> None:
    """The short ID joins the two planes. A company of another person can hold
    it, and a Console customer must never be tied to that company."""
    slug, stranger, owner = _slug(), _owner("stranger"), _owner()
    await world.tenant_org(slug, stranger)
    before = world.snapshot()
    check = await world.check(slug, owner)
    assert check.status_code == 409
    assert check.json()["detail"]["reason"] == "slug_owned_by_another"
    assert stranger not in check.text
    assert world.snapshot() == before

    world.create_on_console(slug, owner)
    r = await world.door(slug)
    assert r.status_code == 409
    assert r.json()["detail"]["reason"] == "slug_owned_by_another"
    assert stranger not in r.text
    assert world.owners(slug) == [(stranger, "active")]


@r8
@pytest.mark.parametrize("held", ["suspended", "removed", "invited"])
async def test_an_owner_that_is_not_active_stays_as_they_are(world, held) -> None:
    """The create SQL would set them back to ``active``. It must not run."""
    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    await world.door(slug)
    world.tenant_sql("UPDATE app_user SET status = :st WHERE email = :e", st=held, e=owner)
    before = world.snapshot()
    for r in (await world.check(slug, owner), await world.door(slug)):
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["reason"] == f"owner_{held}"
    assert world.snapshot() == before


@r8
async def test_a_member_who_is_not_an_owner_is_not_enough(world) -> None:
    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    await world.door(slug)
    world.tenant_sql("DELETE FROM user_role WHERE user_id = "
                     "(SELECT id FROM app_user WHERE email = :e)", e=owner)
    r = await world.door(slug)
    assert r.status_code == 409
    assert world.owners(slug) == []


# ── What the Console says ───────────────────────────────────────────────────


@r8
async def test_a_slug_that_the_console_does_not_place_here_is_404(world) -> None:
    r = await world.door(_slug())
    assert r.status_code == 404
    # An org on ANOTHER box is not here either.
    slug = _slug()
    with world.console.begin() as c:
        ensure_deployment(c, label="sgn8-other-box")
    assert world.create_on_console(
        slug, _owner(), deployment_label="sgn8-other-box").status_code == 200
    assert (await world.door(slug)).status_code == 404
    assert world.tenant_orgs(slug) == 0


@r8
@pytest.mark.parametrize("state", ["cancelled", "deleted"])
async def test_a_customer_that_left_is_refused_on_each_door(world, state) -> None:
    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    world.console_sql("UPDATE organization SET status = :st WHERE slug = :s", st=state, s=slug)
    before = world.snapshot()

    console = world.create_on_console(slug, owner)
    check = await world.check(slug, owner)
    door = await world.door(slug)

    assert console.status_code == 409
    assert state in console.json()["detail"]
    for r in (check, door):
        assert r.status_code == 409
        assert r.json()["detail"]["reason"] == "not_provisionable"
        assert state not in r.text, "the gateway read a lifecycle word"
    # The Console records each refused staff act (CP-12c), and that one row is
    # the whole difference.
    after = world.snapshot()
    new = set(after.pop("console.control_audit")) - set(before.pop("console.control_audit"))
    assert len(new) == 1 and "refused" in new.pop()
    assert after == before
    assert world.tenant_orgs(slug) == 0


@r8
async def test_an_org_with_no_owner_is_409(world) -> None:
    slug = _slug()
    world.create_on_console(slug, _owner())
    world.console_sql("DELETE FROM org_membership WHERE organization_id = "
                      "(SELECT id FROM organization WHERE slug = :s)", s=slug)
    r = await world.door(slug)
    assert r.status_code == 409
    assert r.json()["detail"]["reason"] == "no_owner"
    assert world.tenant_orgs(slug) == 0


@r8
async def test_an_aliased_slug_is_409_and_asks_the_console_nothing(world, monkeypatch) -> None:
    from gateway.routes import operator as op

    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{slug}={world.org_a}")

    async def _never(_slug):  # pragma: no cover
        raise AssertionError("an aliased slug reached the Console")

    monkeypatch.setattr(op, "placed_org", _never)
    for r in (await world.check(slug, owner), await world.door(slug)):
        assert r.status_code == 409
        assert r.json()["detail"]["reason"] == "slug_has_an_alias"
    assert world.tenant_orgs(slug) == 0


# ── It fails closed ─────────────────────────────────────────────────────────


@r8
@pytest.mark.parametrize("fault", ["unwired", "no_capability", "console_down"])
async def test_a_console_that_does_not_answer_is_503_and_never_eligible(
    world, monkeypatch, fault
) -> None:
    from acb_common.settings import get_settings
    from customer_console import auth

    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    if fault == "unwired":
        monkeypatch.delenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", "")
    elif fault == "no_capability":
        with world.console.begin() as c:
            narrow = mint_deployment_key(c, deployment_id=world.deployment_id,
                                         capabilities=[auth.RESOLVE_CAPABILITY])
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", narrow)
    else:
        def _down(*_a, **_k):
            raise httpx.ConnectError("refused")

        monkeypatch.setattr("acb_auth.console_resolve._new_http_client", _down)
    get_settings.cache_clear()
    # A slug that the Console does not know: the BFF asks before the create.
    for r in (await world.check(_slug(), _owner()), await world.check(slug, owner),
              await world.door(slug)):
        assert r.status_code == 503, r.text
        assert "eligible" not in r.text
    assert world.tenant_orgs(slug) == 0


@r8
@pytest.mark.parametrize("where", ["organization_id_for_slug", "provision"])
async def test_a_tenant_fault_is_503_and_never_eligible(world, monkeypatch, capfd, where) -> None:
    import acb_auth.offboard as offboard
    from gateway.routes import operator as op

    async def _boom(*_a, **_k):
        raise RuntimeError("secret-detail-of-the-fault")

    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    if where == "provision":
        monkeypatch.setattr(op, "provision_local_organization", _boom)
        monkeypatch.setattr(op, "create_placed_org", _boom)
    else:
        monkeypatch.setattr(offboard, where, _boom)
    capfd.readouterr()
    for r in (await world.check(slug, owner), await world.door(slug)):
        assert r.status_code == 503, r.text
        assert "eligible" not in r.text
        assert "secret-detail" not in r.text
    assert "secret-detail" not in "".join(capfd.readouterr())


@r8
async def test_the_tokens_come_before_everything(world, monkeypatch) -> None:
    from gateway.routes import operator as op

    async def _never(_slug):  # pragma: no cover
        raise AssertionError("a refused caller reached the Console")

    monkeypatch.setattr(op, "placed_org", _never)
    slug = _slug()
    body = {"name": "Example Foods", "owner_email": _owner()}
    for check in (None, body):
        assert (await world.door(slug, check=check, bearer="no")).status_code == 401
        assert (await world.door(slug, check=check, operator=None)).status_code == 401
        assert (await world.door(slug, check=check, operator="no")).status_code == 401
        for acts in (None, "", "member_add,member_make_owner"):
            if acts is None:
                monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
            else:
                monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", acts)
            assert (await world.door(slug, check=check)).status_code == 403, acts
            # A wrong token is 401 first: the act list is not a hint.
            assert (await world.door(slug, check=check, operator="no")).status_code == 401
        monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", ACT)
    monkeypatch.delenv("GATEWAY_OPERATOR_TOKEN")
    assert (await world.door(slug)).status_code == 503


# ── Races ───────────────────────────────────────────────────────────────────


@r8
async def test_two_creates_at_once_make_one_customer(world) -> None:
    """Both forms are pressed in the same moment, on the Console and then in
    the app. One org, one owner, one grant, one key. One audit row says that it
    changed something, and the late press says that it did not."""
    for _ in range(4):
        slug, owner = _slug(), _owner()
        gate = Barrier(2)

        def press(slug=slug, owner=owner, gate=gate):
            gate.wait(timeout=20)
            return world.create_on_console(slug, owner)

        with ThreadPoolExecutor(2) as pool:
            answers = [f.result(timeout=60) for f in [pool.submit(press) for _ in range(2)]]
        assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
        assert sorted(a.json()["created"] for a in answers) == [False, True]
        assert sum("key" in a.json() for a in answers) == 1

        world.audit.clear()
        doors = await asyncio.gather(world.door(slug), world.door(slug))
        assert [d.status_code for d in doors] == [200, 200], [d.text for d in doors]
        assert sorted(d.json()["created"] for d in doors) == [False, True]
        assert len(world.audit) == 1

        org = "(SELECT id FROM organization WHERE slug = :s)"
        counts = world.console_sql(
            f"SELECT (SELECT count(*) FROM org_membership WHERE organization_id = {org}),"
            f" (SELECT count(*) FROM seat_grant WHERE organization_id = {org}),"
            f" (SELECT count(*) FROM seat_assignment WHERE organization_id = {org}),"
            f" (SELECT count(*) FROM llm_api_key WHERE organization_id = {org}),"
            f" (SELECT count(*) FROM org_subscription WHERE organization_id = {org}),"
            f" (SELECT count(*) FROM control_audit WHERE organization_id = {org}"
            "   AND action = 'org.provision' AND detail->>'changed' = 'true'),"
            f" (SELECT count(*) FROM control_audit WHERE organization_id = {org}"
            "   AND action = 'org.provision')", s=slug)
        assert counts == [(1, 1, 1, 1, 1, 1, 2)]
        assert world.owners(slug) == [(owner, "active")]


@r8
async def test_a_create_against_the_sweep_makes_one_company(world) -> None:
    """The sweep can win. Then the door answers ``created: false``, and the
    operator console reads that as a success."""
    seen: set[bool] = set()
    for turn in range(6):
        slug, owner = _slug(), _owner()
        world.create_on_console(slug, owner)
        world.audit.clear()
        acts = [world.door(slug), world.sweep()]
        results = await asyncio.gather(*(acts if turn % 2 else acts[::-1]))
        door = next(r for r in results if isinstance(r, httpx.Response))
        sweep = next(r for r in results if not isinstance(r, httpx.Response))
        assert door.status_code == 200, door.text
        assert (sweep.refused, sweep.failed) == (0, 0)
        created = door.json()["created"]
        seen.add(created)
        assert sweep.provisioned == (0 if created else 1)
        assert len(world.audit) == (1 if created else 0)
        assert world.tenant_orgs(slug) == 1
        assert world.owners(slug) == [(owner, "active")]
    assert seen, "no turn ran"


@r8
async def test_the_loser_of_the_race_writes_nothing(world, monkeypatch) -> None:
    """The exact turn, with no luck in it: the sweep commits between the
    door's read and the door's create."""
    from gateway.routes import operator as op

    slug, owner = _slug(), _owner()
    world.create_on_console(slug, owner)
    real = op.create_placed_org
    snaps: list[dict] = []

    async def _late(org):
        await world.sweep()
        snaps.append(world.snapshot())
        return await real(org)

    monkeypatch.setattr(op, "create_placed_org", _late)
    r = await world.door(slug)
    assert r.status_code == 200, r.text
    assert r.json()["created"] is False
    assert world.snapshot() == snaps[0]
    assert world.audit == []
