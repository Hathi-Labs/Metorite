"""R8: "Connect your work" reads the real connection rows (OB-15a, §12.4).

Against a real Postgres with the whole ladder: each surface reads its state from
its real table, through the read model of the console. A row of a colleague or
of another org never counts. The step ``connect_surfaces`` ticks for the member
who connected something, and for no other member.
"""
from __future__ import annotations

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_setup_status_r8 import (
    _addr,
    _admin_dsn,
    _app_dsn,
    _new_org,
    _seed_member,
    _w_email,
)

pytestmark = _DB_GATE

FEATURES = [f"feature:{f}" for f in (
    "email", "tasks", "crm", "knowledge", "projects")]
STEP = "connect_surfaces"


@pytest.fixture
def db_ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    from gateway import connect_surfaces as cs

    monkeypatch.setattr(get_settings(), "connect_surfaces_orgs", "*", raising=False)
    monkeypatch.setattr(cs, "_live", lambda sid, *_a: sid != "import")
    return promoted


def _user(org: str, email: str, *perms: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access([*FEATURES, *perms], roles=["member"]))


def _connect(db, org: str, provider: str, app: str, email: str | None,
             status: str = "connected", by: str | None = None) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status, connected_by) VALUES (CAST(:o AS uuid), :p, "
            ":a, :k, :m, :s, :b)"),
            {"o": org, "p": provider, "a": app, "k": "member" if email else "org",
             "m": email, "s": status, "b": by or email})


def _zoho(db, org, email):
    _connect(db, org, "zoho", "crm", None, by=email)


WRITERS = {
    "mail": _w_email,
    "calendar": lambda db, o, e: _connect(db, o, "google_calendar", "calendar", e),
    "crm": _zoho,
    "documents": lambda db, o, e: _connect(db, o, "google_drive", "knowledge", e),
}


def _crm_rule(db, org: str, access: str, groups: tuple[str, ...] = ()) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_settings (organization_id, access, access_groups) "
            "VALUES (CAST(:o AS uuid), :a, :g) ON CONFLICT (organization_id) "
            "DO UPDATE SET access = :a, access_groups = :g"),
            {"o": org, "a": access, "g": list(groups)})


async def _read(org: str, email: str) -> tuple[dict[str, str], str]:
    from gateway.connect_surfaces import connect_surfaces
    from gateway.setup_status import setup_status

    token = bind_tenant(org)
    try:
        rows = await connect_surfaces(org, _user(org, email))
        steps = await setup_status(org, email)
    finally:
        release_tenant(token)
    return ({r["id"]: r["state"] for r in rows},
            next(s["status"] for s in steps if s["id"] == STEP))


@pytest.mark.parametrize("surface", list(WRITERS))
async def test_a_real_row_moves_its_surface_only_for_who_connected_it(db_ns, surface) -> None:
    db = db_ns
    org, email, colleague = _new_org(db), _addr(), _addr()
    _seed_member(db, org, email)
    _seed_member(db, org, colleague)
    _crm_rule(db, org, "everyone")
    async with tenant_engine_scope(_app_dsn(db)):
        before, step_before = await _read(org, email)
        WRITERS[surface](db, org, email)
        after, step_after = await _read(org, email)
        theirs, step_theirs = await _read(org, colleague)
    assert before == dict.fromkeys(WRITERS, "not_connected") and step_before == "open"
    assert after == {**before, surface: "connected"}
    assert step_after == ("open" if surface == "mail" else "done")
    # The CRM is the org's, so each member reads its state. The rest is personal.
    assert theirs == ({**before, "crm": "connected"} if surface == "crm" else before)
    assert step_theirs == "open"


@pytest.mark.parametrize("role", ["app", "owner"])
async def test_a_row_of_another_org_never_counts(db_ns, role) -> None:
    """``owner`` bypasses RLS, so the step's own tenant predicate is the fence there."""
    db = db_ns
    org_a, org_b, email = _new_org(db), _new_org(db), _addr()
    _crm_rule(db, org_a, "everyone")
    for write in WRITERS.values():
        write(db, org_b, email)
    async with tenant_engine_scope(_app_dsn(db) if role == "app" else _admin_dsn(db)):
        states, step = await _read(org_a, email)
        _, step_b = await _read(org_b, email)
    assert step == "open" and step_b == "done"
    if role == "app":
        assert states == dict.fromkeys(WRITERS, "not_connected")


async def test_a_dead_token_needs_a_fix_and_a_disconnect_opens_the_step(db_ns) -> None:
    db = db_ns
    org, email = _new_org(db), _addr()
    _connect(db, org, "google_calendar", "calendar", email, "needs_reconnect")
    _connect(db, org, "google_drive", "knowledge", email, "disconnected")
    async with tenant_engine_scope(_app_dsn(db)):
        states, step = await _read(org, email)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE integration_connections SET status = 'disconnected' "
                           "WHERE organization_id = CAST(:o AS uuid)"), {"o": org})
        _, later = await _read(org, email)
    assert states["calendar"] == "attention" and states["documents"] == "not_connected"
    assert step == "done" and later == "open"


async def test_an_org_in_its_own_crm_reads_no_crm_row(db_ns) -> None:
    db = db_ns
    org, email = _new_org(db), _addr()
    _crm_rule(db, org, "everyone")
    async with tenant_engine_scope(_app_dsn(db)):
        assert "crm" in (await _read(org, email))[0]
        with db.admin_engine.begin() as c:
            c.execute(text("INSERT INTO crm_settings (organization_id, mode) "
                           "VALUES (CAST(:o AS uuid), 'native') ON CONFLICT (organization_id) "
                           "DO UPDATE SET mode = 'native'"), {"o": org})
        assert "crm" not in (await _read(org, email))[0]


async def test_the_crm_row_follows_the_access_rule_of_the_crm(db_ns) -> None:
    """No settings row means admins only. ``groups`` admits its members only."""
    from gateway.connect_surfaces import connect_surfaces

    db = db_ns
    org, email, colleague = _new_org(db), _addr(), _addr()
    _seed_member(db, org, email)
    _seed_member(db, org, colleague)
    slug = f"sales-{org[:8]}"
    with db.admin_engine.begin() as c:
        c.execute(text(
            "WITH g AS (INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (CAST(:o AS uuid), :s, 'Sales') RETURNING id) "
            "INSERT INTO org_group_member (organization_id, group_id, user_id) "
            "SELECT CAST(:o AS uuid), g.id, u.id FROM g, app_user u "
            "WHERE lower(u.email) = lower(:m)"), {"o": org, "s": slug, "m": email})
    _zoho(db, org, "boss@ob15.test")

    async def shown(who: str, *perms: str) -> bool:
        token = bind_tenant(org)
        try:
            rows = await connect_surfaces(org, _user(org, who, *perms))
        finally:
            release_tenant(token)
        return any(r["id"] == "crm" for r in rows)

    async with tenant_engine_scope(_app_dsn(db)):
        assert not await shown(email)
        assert await shown(email, "admin:access:manage")
        _crm_rule(db, org, "everyone")
        assert await shown(email) and await shown(colleague)
        _crm_rule(db, org, "groups", (f"group:{slug}",))
        assert await shown(email) and not await shown(colleague)
