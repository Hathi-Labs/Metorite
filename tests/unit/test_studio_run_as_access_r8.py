"""SHARE-4 — the run-as consent ends with the access, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-4.md`` (task 6555, the decision
of task 5036). Code: ``routes/admin/_run_as.py``, the admin routes that call it,
and ``package_host/store.consented_runs``. The fence of the writers is
``test_studio_run_as_access.py``.

The world is the world of ``test_studio_run_as_r8.py``: the real handlers, as
the non-privileged app role, so FORCE RLS binds each statement. Mia of org A
consents on the install of ``ops`` and on the org install. Each case then calls
the REAL admin route.

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from gateway.db import tenant_session
from gateway.routes.admin import _run_as, groups, members, roles
from sqlalchemy import text

from tests.unit.test_studio_run_as_r8 import (  # noqa: F401
    MIA,
    MIA_LOW,
    NED,
    OPS,
    OWEN,
    TAG,
    _admin,
    _audits,
    _call,
    _consent,
    _owner,
    _run,
    _run_as_of,
    _set,
    _stamp,
    _user,
    app_engine,
    promoted,
    world,
)
from tests.unit.test_studio_run_as_r8 import pytestmark as _DB

pytestmark = _DB

ADMIN = ("*",)
ROLE = f"studio-{TAG}"
PLAIN = f"plain-{TAG}"


@pytest.fixture
def both(world, monkeypatch):  # noqa: F811
    """Mia consents on both installs. The hops off Postgres are stubbed."""
    async def nothing(*a: Any, **k: Any) -> None:
        return None

    for module in (members, groups, roles):
        monkeypatch.setattr(module, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(members, "mirror_membership_status", nothing)
    monkeypatch.setattr(members, "_mirror_removal_to_console", nothing)
    _owner(world, OWEN)

    async def go() -> None:
        assert (await _set(world, OPS, MIA))[0] == 200
        assert (await _set(world, "org", MIA))[0] == 200
    _run(world, go)
    assert _stamp(world, world.ops) and _stamp(world, world.org_install)
    # The same address holds a consent in org B, written as the superuser.
    _admin(world, "UPDATE package_install SET run_as = :m, run_as_set_by = :m, "
           "run_as_set_at = now(), run_as_consented_at = now() WHERE id = CAST(:i AS uuid)",
           m=MIA_LOW, i=world.q_install)
    yield world
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM user_role WHERE role_id IN "
                       "(SELECT id FROM org_role WHERE slug = ANY(:s))"), {"s": [ROLE, PLAIN]})
        c.execute(text("DELETE FROM org_role WHERE slug = ANY(:s)"), {"s": [ROLE, PLAIN]})


async def _act(w: Any, fn: Any, *args: Any) -> Any:
    """Call the admin route *fn* as Owen, an owner of org A."""
    token = bind_tenant(w.a)
    try:
        return await fn(*args, _user(w.a, OWEN, ADMIN))
    finally:
        release_tenant(token)


def _left(w: Any) -> tuple[bool, bool, bool]:
    """Which consents stand: ``ops``, the org install, and org B."""
    return (_stamp(w, w.ops) is not None, _stamp(w, w.org_install) is not None,
            _stamp(w, w.q_install) is not None)


def _ended(w: Any) -> list[dict[str, Any]]:
    return [r for r in _audits(w, w.pid, OWEN) if r.get("reason") == _run_as.ACCESS_ENDED]


def test_a_suspend_ends_each_consent_and_the_way_back_gives_none(both) -> None:
    """The member keeps the name, and must consent again. Org B stays."""
    _run(both, lambda: _act(both, members.update_member, MIA,
                            members.MemberPatch(status="suspended")))
    assert _left(both) == (False, False, True)
    assert _run_as_of(both, both.ops)[0] == MIA_LOW
    rows = _ended(both)
    assert len(rows) == 2 and all(
        r["consent"] is False and r["run_as"] == MIA_LOW and r["org"] == str(both.a)
        for r in rows)
    _run(both, lambda: _act(both, members.update_member, MIA,
                            members.MemberPatch(status="active")))
    assert _left(both) == (False, False, True)
    assert _run(both, lambda: _consent(both, OPS, MIA))[0] == 200
    assert _left(both) == (True, False, True)


def test_a_removal_ends_each_consent(both) -> None:
    _run(both, lambda: _act(both, members.remove_member, MIA))
    assert _left(both) == (False, False, True)


def test_an_override_deny_ends_each_consent(both) -> None:
    deny = members.OverrideRequest(overrides=[
        members.OverrideEntry(permission="feature:studio", effect="deny")])
    _run(both, lambda: _act(both, members.set_member_overrides, MIA, deny))
    assert _left(both) == (False, False, True)


def test_a_group_leave_ends_only_the_consent_of_that_group(both) -> None:
    _run(both, lambda: _act(both, groups.remove_group_member,
                            OPS.removeprefix("group:"), MIA))
    assert _left(both) == (False, True, True)
    assert [r["scope"] for r in _ended(both)] == [OPS]


def test_a_write_that_keeps_the_access_ends_nothing(both) -> None:
    """The control: an allow of another feature, and an act on another member."""
    keep = members.OverrideRequest(overrides=[
        members.OverrideEntry(permission="feature:studio", effect="allow"),
        members.OverrideEntry(permission="feature:chat", effect="allow")])
    _run(both, lambda: _act(both, members.set_member_overrides, MIA, keep))
    _run(both, lambda: _act(both, members.remove_member, NED))
    assert _left(both) == (True, True, True) and _ended(both) == []


def _hold_by_role(w: Any) -> None:
    """Mia holds the feature through a custom role, and through no override."""
    with w.p.admin_engine.begin() as c:
        rid = c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), :s, 'Studio', false, 50) RETURNING id"),
            {"o": w.a, "s": ROLE}).scalar_one()
        c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), :s, 'Plain', false, 50)"), {"o": w.a, "s": PLAIN})
        c.execute(text("INSERT INTO org_role_permission (role_id, permission, organization_id) "
                       "VALUES (:r, 'feature:studio', CAST(:o AS uuid))"), {"r": rid, "o": w.a})
        c.execute(text("INSERT INTO user_role (user_id, role_id, organization_id) "
                       "VALUES (CAST(:u AS uuid), :r, CAST(:o AS uuid))"),
                  {"u": w.users[MIA], "r": rid, "o": w.a})
        c.execute(text("DELETE FROM user_permission_override WHERE user_id = CAST(:u AS uuid)"),
                  {"u": w.users[MIA]})


def test_an_edit_of_a_role_ends_the_consent_of_each_holder(both) -> None:
    _hold_by_role(both)
    same = roles.RolePatch(permissions=["feature:studio", "feature:chat"])
    _run(both, lambda: _act(both, roles.update_role, ROLE, same))
    assert _left(both) == (True, True, True)
    less = roles.RolePatch(permissions=["feature:chat"])
    _run(both, lambda: _act(both, roles.update_role, ROLE, less))
    assert _left(both) == (False, False, True)


def test_a_role_change_that_drops_the_feature_ends_the_consent(both) -> None:
    _hold_by_role(both)
    _run(both, lambda: _act(both, members.set_member_roles, MIA,
                            members.RoleAssignment(roles=[PLAIN])))
    assert _left(both) == (False, False, True)


def test_a_paused_install_keeps_its_consent_and_loses_it_with_the_access(both) -> None:
    """The state of the install does not count, in either direction."""
    _admin(both, "UPDATE package_install SET state = 'paused' WHERE id = CAST(:i AS uuid)",
           i=both.ops)
    allow = members.OverrideRequest(overrides=[
        members.OverrideEntry(permission="feature:studio", effect="allow")])
    _run(both, lambda: _act(both, members.set_member_overrides, MIA, allow))
    assert _left(both) == (True, True, True)
    _run(both, lambda: _act(both, members.remove_member, MIA))
    assert _left(both) == (False, False, True)


def test_a_rollback_keeps_the_consent(both) -> None:
    """The end commits with the write of the admin, or neither does."""
    class _Stop(Exception):
        pass

    async def go() -> None:
        with pytest.raises(_Stop):
            async with tenant_session(both.a) as db:
                await db.execute(text("UPDATE app_user SET status = 'suspended' "
                                      "WHERE lower(email) = :e"), {"e": MIA_LOW})
                assert await _run_as.end_lost_run_as(db, member=MIA, actor_email=OWEN) == 2
                raise _Stop
    _run(both, go)
    assert _left(both) == (True, True, True) and _ended(both) == []


def test_a_consent_after_the_right_went_is_refused_under_the_lock(both, monkeypatch) -> None:
    """The access check of the consent route runs before its session. The right
    goes after that check, so only the check under the lock refuses."""
    from gateway.routes.studio import invoke

    _run(both, lambda: _consent(both, OPS, MIA, withdraw=True))
    _admin(both, "UPDATE user_permission_override SET effect = 'deny' "
           "WHERE permission = 'feature:studio' AND user_id = CAST(:u AS uuid)",
           u=both.users[MIA])

    async def stale(member: str, org: str) -> bool:
        return True

    monkeypatch.setattr(invoke, "may_run_as", stale)
    assert _run(both, lambda: _consent(both, OPS, MIA))[0] == 422
    assert _stamp(both, both.ops) is None
