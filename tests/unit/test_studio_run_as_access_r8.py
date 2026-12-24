"""SHARE-4 — the run-as consent ends with the access, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-4.md`` (task 6555, the decision
of task 5036). Code: ``routes/admin/_run_as.py``, the admin routes that call it,
and ``package_host/store.consented_runs``. The fence of the writers is
``test_studio_run_as_access.py``.

The world is the world of ``test_studio_run_as_r8.py``: the real handlers, as
the non-privileged app role, so FORCE RLS binds each statement. Mia of org A
consents on the install of ``ops`` and on the org install. Each case then calls
the REAL admin route.

Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS. A skip is not a
pass.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from gateway.db import tenant_session
from gateway.routes.admin import _run_as, groups, members, roles
from gateway.routes.studio import packages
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


#: SHARE-1d. One transaction updates one ``package_install`` row at most once.
#: Postgres checks the foreign key to ``apps`` again when the row version is of
#: the same transaction. That check takes ``FOR KEY SHARE`` on the ``apps`` row
#: after the org lock, and a publish takes the two in the other order.
_ONCE_SQL = """
CREATE FUNCTION share1d_once() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF CAST(OLD.xmin AS text) = CAST(CAST(pg_current_xact_id() AS xid) AS text) THEN
        RAISE EXCEPTION 'package_install row updated twice in one transaction';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER share1d_once BEFORE UPDATE ON package_install
    FOR EACH ROW EXECUTE FUNCTION share1d_once();
"""


@pytest.fixture(autouse=True)
def once(both, request):
    """The fence of :data:`_ONCE_SQL`, on each case of this file: a second update
    of a row raises. The publish case runs without it, and shows the deadlock."""
    if "never_deadlock" in request.node.name:
        yield both
        return
    with both.p.admin_engine.begin() as c:
        c.exec_driver_sql(_ONCE_SQL)
    yield both
    with both.p.admin_engine.begin() as c:
        c.exec_driver_sql("DROP FUNCTION share1d_once() CASCADE")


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
    # The audit row of each consent that ended (``_run_as._record_consent_end``).
    rows = _ended(both)
    assert sorted(r["scope"] for r in rows) == sorted([OPS, "org"])
    assert all((r["op"], r["consent"], r["run_as"], r["org"]) == (
        "package.run_as_consent", False, MIA_LOW, str(both.a)) for r in rows)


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


def test_a_named_member_whose_right_went_is_refused_under_the_lock(both, monkeypatch) -> None:
    """The PUT of the run-as member asks the right again under the lock."""
    from gateway.routes.studio import invoke

    _admin(both, "UPDATE user_permission_override SET effect = 'deny' "
           "WHERE permission = 'feature:studio' AND user_id = CAST(:u AS uuid)",
           u=both.users[MIA])

    async def stale(member: str, org: str) -> bool:
        return True

    monkeypatch.setattr(invoke, "may_run_as", stale)
    before = _run_as_of(both, both.ops)
    assert _run(both, lambda: _set(both, OPS, MIA, consent=False))[0] == 422
    assert _run_as_of(both, both.ops) == before


@pytest.mark.parametrize("lost", ["suspended", "denied", "left"])
def test_a_way_back_never_revives_a_consent_from_before(both, lost: str) -> None:
    """The access went with no end of the consent, as before SHARE-4. The write
    that gives the access back ends the old consent first."""
    uid = both.users[MIA]
    if lost == "suspended":
        _admin(both, "UPDATE app_user SET status = 'suspended' WHERE id = CAST(:u AS uuid)",
               u=uid)
        back = (members.update_member, MIA, members.MemberPatch(status="active"))
    elif lost == "denied":
        _admin(both, "UPDATE user_permission_override SET effect = 'deny' "
               "WHERE permission = 'feature:studio' AND user_id = CAST(:u AS uuid)", u=uid)
        back = (members.set_member_overrides, MIA, members.OverrideRequest(overrides=[
            members.OverrideEntry(permission="feature:studio", effect="allow")]))
    else:
        _admin(both, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)", u=uid)
        back = (groups.add_group_member, OPS.removeprefix("group:"),
                groups.GroupMemberAdd(email=MIA))
    assert _left(both) == (True, True, True)
    _run(both, lambda: _act(both, *back))
    assert _left(both) == (False, lost == "left", True)


def test_an_invitation_that_drops_the_role_ends_the_consent(both) -> None:
    """An invitation of an active member replaces the roles."""
    from gateway.routes.admin._common import provision_member

    _hold_by_role(both)

    async def go() -> None:
        async with tenant_session(both.a) as db:
            await provision_member(db, org_id=both.a, email=MIA, display_name="",
                                   roles=[PLAIN], admin=_user(both.a, OWEN, ADMIN),
                                   status="invited")
    _run(both, go)
    assert _left(both) == (False, False, True)


def test_a_suspend_and_a_purge_of_one_member_never_deadlock(both, monkeypatch) -> None:
    """The purge holds the org lock and then deletes the member. The suspend
    waits for that lock BEFORE it writes the member row, so no cycle forms."""
    from gateway.routes.admin._common import get_member
    from gateway.routes.crm import questions

    async def no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(questions, "forget_member_keys", no_keys)

    async def go() -> list[Any]:
        locked, waits = asyncio.Event(), asyncio.Event()
        ended = _run_as.end_lost_run_as

        async def tell(db: Any, **kw: Any) -> int:
            waits.set()
            return await ended(db, **kw)

        monkeypatch.setattr(_run_as, "end_lost_run_as", tell)

        async def purge() -> None:
            async with tenant_session(both.a) as db:
                member = await get_member(db, both.a, MIA)
                await members.purge_package_run_as(db, MIA, OWEN)
                locked.set()
                await waits.wait()
                await asyncio.sleep(0.5)
                await members.purge_member_rows(db, both.a, member, actor_email=OWEN)

        async def suspend() -> None:
            await locked.wait()
            await _act(both, members.update_member, MIA, members.MemberPatch(status="suspended"))

        return await asyncio.wait_for(
            asyncio.gather(purge(), suspend(), return_exceptions=True), 30)

    purged, suspended = _run(both, go)
    assert purged is None, purged
    # The member is gone, so the suspend writes no row. It never ends as a
    # database error.
    assert suspended is None or getattr(suspended, "status_code", 0) == 404, suspended


@pytest.mark.parametrize("door", ["delete", "purge", "group"])
@pytest.mark.parametrize("first", ["put", "removal"])
def test_a_removal_and_a_save_of_the_roles_leave_no_leaver(
        both, monkeypatch, first: str, door: str) -> None:
    """SHARE-1d. One holds the org lock with its change not committed, and the
    other waits. No deadlock, and no leaver in the map after both. A group
    delete takes the lock only in ``store.clear_role_subject``."""
    from acb_common import get_settings
    from gateway.routes.admin._common import get_member
    from gateway.routes.crm import questions

    from tests.unit.test_studio_run_as_r8 import ENG, PUBLISHER, _Request

    async def no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(questions, "forget_member_keys", no_keys)
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", both.a)
    # An org deletes only an empty group.
    _admin(both, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)",
           u=both.users[NED])
    leaver, code = (ENG, "unknown_group") if door == "group" else (MIA_LOW, "not_a_member")
    body = {"scope": OPS, "role_map": {"+editor": [OPS, leaver]}}

    async def go() -> list[Any]:
        holds = asyncio.Event()

        def hold(real: Any) -> Any:
            """Hold the open transaction until the other side waits for its lock."""
            async def held(*a: Any, **k: Any) -> Any:
                got = await real(*a, **k)
                holds.set()
                for _ in range(100):
                    async with tenant_session(both.a) as db:
                        if (await db.execute(text(
                                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                                "AND NOT granted AND database = (SELECT oid FROM pg_database "
                                "WHERE datname = current_database())"))).scalar_one():
                            return got
                    await asyncio.sleep(0.05)
                raise AssertionError("the other side never waited for the org lock")
            return held

        if first == "put":
            monkeypatch.setattr(packages, "record_app_audit_in",
                                hold(packages.record_app_audit_in))
        else:
            monkeypatch.setattr(_run_as, "drop_app_roles", hold(_run_as.drop_app_roles))
            monkeypatch.setattr(_run_as, "end_removed_member", hold(_run_as.end_removed_member))
            monkeypatch.setattr(members, "purge_package_run_as",
                                hold(members.purge_package_run_as))

        async def put() -> Any:
            if first != "put":
                await holds.wait()
            token = bind_tenant(both.a)
            try:
                return await packages.set_install_roles(
                    package_id=both.pid, request=_Request(body),
                    user=_user(both.a, OWEN, PUBLISHER))
            finally:
                release_tenant(token)

        async def remove() -> Any:
            if first == "put":
                await holds.wait()
            if door == "delete":
                return await _act(both, members.remove_member, MIA)
            if door == "group":
                return await _act(both, groups.delete_group, ENG.removeprefix("group:"))
            async with tenant_session(both.a) as db:
                return await members.purge_member_rows(
                    db, both.a, await get_member(db, both.a, MIA), actor_email=OWEN)

        return await asyncio.wait_for(asyncio.gather(put(), remove(), return_exceptions=True), 30)

    saved, removed = _run(both, go)
    assert not isinstance(removed, BaseException), removed
    if first == "put":
        assert saved["role_map"] == {"+editor": sorted([OPS, leaver])}, saved
    else:
        assert getattr(saved, "status_code", 0) == 422, saved
        assert saved.detail["code"] == code
    with both.p.admin_engine.connect() as c:
        left = c.execute(text("SELECT role_map FROM package_install WHERE id = CAST(:i AS uuid)"),
                         {"i": both.ops}).scalar_one()
    assert left == ({"+editor": [OPS]} if first == "put" else None)


async def _leave(w: Any, door: str) -> Any:
    """One writer that takes a subject away, through its real handler."""
    from gateway.routes.admin._common import get_member

    from tests.unit.test_studio_run_as_r8 import ENG, PUBLISHER

    if door == "delete":
        return await _act(w, members.remove_member, MIA)
    if door == "removed":
        return await _act(w, members.update_member, MIA, members.MemberPatch(status="removed"))
    if door == "group":
        return await _act(w, groups.delete_group, ENG.removeprefix("group:"))
    if door == "unshare":
        token = bind_tenant(w.a)
        try:
            return await packages.unshare_package(
                package_id=w.pid, email=MIA, user=_user(w.a, OWEN, PUBLISHER))
        finally:
            release_tenant(token)
    async with tenant_session(w.a) as db:
        return await members.purge_member_rows(
            db, w.a, await get_member(db, w.a, MIA), actor_email=OWEN)


def _map_all(w: Any, monkeypatch: Any) -> None:
    """Each install of app P names Mia and the empty group ``eng`` in its map."""
    from gateway.routes.crm import questions

    from tests.unit.test_studio_run_as_r8 import ENG

    async def no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(questions, "forget_member_keys", no_keys)
    _admin(w, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)", u=w.users[NED])
    _admin(w, "UPDATE package_install SET role_map = jsonb_build_object('+editor', "
           "jsonb_build_array(CAST(:m AS text), CAST(:g AS text))) "
           "WHERE app_id = CAST(:p AS uuid)", m=MIA_LOW, g=ENG, p=w.pid)


DOORS = ["delete", "removed", "purge", "group", "unshare"]


@pytest.mark.parametrize("door", DOORS)
def test_each_door_updates_an_install_row_once(once, monkeypatch, door: str) -> None:
    """Mia consented on two installs, and each map names her. Mutation: write
    the map in a statement of its own, and the trigger raises."""
    _map_all(once, monkeypatch)
    _run(once, lambda: _leave(once, door))
    assert _left(once)[2] is True
    if door in ("delete", "removed", "purge"):
        assert _left(once) == (False, False, True)


@pytest.mark.parametrize("mapped", [True, False])
@pytest.mark.parametrize("door", DOORS)
def test_a_publish_and_each_door_never_deadlock(both, monkeypatch, door: str,
                                                mapped: bool) -> None:
    """The door holds the org lock. The real publish then holds the ``apps`` row
    and waits for that lock, or it waits for the row (an unshare holds it). The
    door must not ask for the ``apps`` row after the org lock."""
    from gateway.package_host import store

    from tests.unit.test_studio_run_as_r8 import _call as call

    _map_all(both, monkeypatch)
    if not mapped:
        _admin(both, "UPDATE package_install SET role_map = NULL WHERE app_id = CAST(:p AS uuid)",
               p=both.pid)

    async def go() -> list[Any]:
        holds = asyncio.Event()
        real = store._lock_org

        async def lock(db: Any, act: str) -> None:
            await real(db, act)
            if holds.is_set():
                return
            holds.set()
            for _ in range(100):
                with both.p.admin_engine.connect() as c:
                    if c.execute(text("SELECT count(*) FROM pg_stat_activity WHERE "
                                      "wait_event_type = 'Lock' AND datname = current_database()"
                                      )).scalar_one():
                        return
                await asyncio.sleep(0.05)
            raise AssertionError("the publish never waited")

        monkeypatch.setattr(store, "_lock_org", lock)

        async def publish() -> Any:
            await holds.wait()
            return await call("publish", both.a, OWEN, both.pid, payload={})

        return await asyncio.wait_for(
            asyncio.gather(_leave(both, door), publish(), return_exceptions=True), 60)

    left, published = _run(both, go)
    assert not isinstance(left, BaseException), left
    assert not isinstance(published, BaseException) and published[0] == 200, published
