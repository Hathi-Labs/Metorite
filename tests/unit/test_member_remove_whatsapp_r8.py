"""Task 7415, R8: a removal unlinks the phone of the member, on a REAL Postgres with
two organizations (``whatsapp_assistant_channel.md`` §5.3).

The REAL admin routes run as the non-privileged app role, with RLS forced. The member
holds the same phone in both organizations.

Mutations, each red here:

* drop ``unlink_whatsapp`` from ``remove_member_rows`` or from ``update_member``:
  ``test_a_removal_unlinks_the_phone_in_this_org_only``;
* drop it from ``provision_member``:
  ``test_a_person_whom_an_older_version_removed_comes_back_with_no_phone``;
* drop ``'pending'`` from ``link._UNLINK_MEMBER_SQL``:
  ``test_a_removal_unlinks_the_phone_in_this_org_only``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import FastAPI, HTTPException, Response
from gateway.reach import consent
from gateway.routes.admin import members as admin
from gateway.routes.admin import router
from gateway.routes.whatsapp_channel import link as links
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_wac_bot_link_r8 import (  # noqa: F401  (fixtures used by name)
    _DB_GATE,
    app_engine,
    granted,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ADMIN, LEAVER, STAYS = (f"{n}-{TAG}@remove.test" for n in ("admin", "leaver", "stays"))
RIGHTS = ("admin:members:read", "admin:members:invite", "admin:members:manage")


def _wipe(c: Any) -> None:
    for table, column in (("whatsapp_member_links", "member_email"), ("app_user", "email")):
        c.execute(text(f"DELETE FROM {table} WHERE lower({column}) LIKE :m"),
                  {"m": f"%{TAG}@remove.test"})


def _link(c: Any, org: str, email: str, phone: str | None, *, current: bool = False) -> None:
    c.execute(text(
        "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
        "is_current, linked_at, opted_in_at, code_hash, code_expires_at) VALUES "
        "(CAST(:o AS uuid), :m, CAST(:p AS text), CASE WHEN CAST(:p AS text) IS NULL "
        "THEN 'pending' ELSE 'active' END, :c, now(), now(), :h, now() + interval '9 minutes')"),
        {"o": org, "m": email, "p": phone, "c": current, "h": uuid.uuid4().hex})


@pytest.fixture()
def world(granted: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:  # noqa: F811
    phone, other = ("93" + str(uuid.uuid4().int)[:10] for _ in range(2))
    a, b = str(granted.org_a), str(granted.org_b)

    async def _nothing(*_a: Any, **_kw: Any) -> None:
        return None

    # The last owner and the two mirrors to other databases are not the subject.
    monkeypatch.setattr(admin, "assert_owner_survives", _nothing)
    for name in ("mirror_membership_status", "mirror_identity_membership",
                 "_mirror_removal_to_console", "_mirror_return_to_console"):
        monkeypatch.setattr(admin, name, _nothing, raising=False)
    with granted.admin_engine.begin() as c:
        _wipe(c)
        for email in (ADMIN, LEAVER, STAYS):
            c.execute(text("INSERT INTO app_user (organization_id, email, display_name, status) "
                           "VALUES (CAST(:o AS uuid), :e, 'N', 'active')"), {"o": a, "e": email})
        c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "SELECT CAST(:o AS uuid), 'member', 'Member', true, 1000 WHERE NOT EXISTS ("
            "SELECT 1 FROM org_role WHERE organization_id = CAST(:o AS uuid) "
            "AND slug = 'member')"), {"o": a})
        _link(c, a, LEAVER.capitalize(), phone, current=True)
        _link(c, a, LEAVER, None)
        _link(c, b, LEAVER, phone)
        _link(c, a, STAYS, other, current=True)
    yield SimpleNamespace(p=granted, a=a, b=b, phone=phone)
    with granted.admin_engine.begin() as c:
        _wipe(c)


async def _call(w: Any, method: str, path: str, body: Any = None) -> httpx.Response:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ADMIN, role=UserRole.EMPLOYEE, organization_id=w.a,
        access=build_access(list(RIGHTS)))
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(w.a)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://t") as client:
                return await client.request(method, path, json=body)
        finally:
            release_tenant(token)


def _states(w: Any, org: str, email: str) -> list[str]:
    with w.p.admin_engine.connect() as c:
        return sorted(c.execute(text(
            "SELECT status FROM whatsapp_member_links WHERE lower(member_email) = :m "
            "AND organization_id = CAST(:o AS uuid)"), {"m": email, "o": org}).scalars())


@pytest.mark.parametrize("switch", [False, True])
@pytest.mark.parametrize("door", ["DELETE", "PATCH"])
async def test_a_removal_unlinks_the_phone_in_this_org_only(
    world: Any, monkeypatch: pytest.MonkeyPatch, door: str, switch: bool,
) -> None:
    monkeypatch.setattr(admin, "_return_mirror_on", lambda: switch)
    body = {"status": "removed"} if door == "PATCH" else None
    r = await _call(world, door, f"/admin/members/{LEAVER}", body)
    assert r.status_code == 200, r.text
    assert _states(world, world.a, LEAVER) == ["revoked", "revoked"]
    assert _states(world, world.b, LEAVER) == ["active"], "the other company lost the link"
    assert _states(world, world.a, STAYS) == ["active"], "a colleague lost the link"
    with world.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM whatsapp_member_links WHERE is_current "
                              "AND wa_id = :p"), {"p": world.phone}).scalar_one() == 0
        # Nobody said no, so the nudge report counts no stop.
        assert c.execute(text("SELECT count(*) FROM whatsapp_member_links WHERE "
                              "lower(member_email) = :m AND stopped_at IS NOT NULL"),
                         {"m": LEAVER}).scalar_one() == 0


async def test_a_suspension_keeps_the_phone(world: Any) -> None:
    for status in ("suspended", "active"):
        r = await _call(world, "PATCH", f"/admin/members/{LEAVER}", {"status": status})
        assert r.status_code == 200, r.text
        assert _states(world, world.a, LEAVER) == ["active", "pending"]


@pytest.mark.parametrize("way", ["invite", "activate", "invite_after_purge"])
async def test_a_person_whom_an_older_version_removed_comes_back_with_no_phone(
    world: Any, way: str,
) -> None:
    """The row says ``removed`` and the phone is still linked, as before this task."""
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'removed' WHERE email = :m"), {"m": LEAVER})
        if way == "invite_after_purge":
            c.execute(text("DELETE FROM app_user WHERE email = :m"), {"m": LEAVER})
    if way.startswith("invite"):
        r = await _call(world, "POST", "/admin/members", {"email": LEAVER, "roles": ["member"]})
    else:
        r = await _call(world, "PATCH", f"/admin/members/{LEAVER}", {"status": "active"})
    assert r.status_code in (200, 201), r.text
    assert _states(world, world.a, LEAVER) == ["revoked", "revoked"]
    assert _states(world, world.b, LEAVER) == ["active"]
    async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(world.a)
        try:
            async with tenant_session(world.a) as db:
                yes = (await db.execute(text(consent._CONSENTED_SQL), {
                    "org": world.a, "m": LEAVER, "wa": world.phone, "team": True})).first()
        finally:
            release_tenant(token)
    assert yes is None, "a nudge could go out before a new yes"


async def test_a_removal_that_fails_keeps_the_member_and_the_phone(
    world: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One transaction: the status and the link move together, or neither does."""
    async def _fail(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError("the next step failed")

    monkeypatch.setattr(admin, "forget_member_profile", _fail)
    with pytest.raises(RuntimeError):
        await _call(world, "DELETE", f"/admin/members/{LEAVER}")
    assert _states(world, world.a, LEAVER) == ["active", "pending"]
    with world.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT status FROM app_user WHERE email = :m"),
                         {"m": LEAVER}).scalar_one() == "active"
    assert links._UNLINK_MEMBER_SQL.count("organization_id") == 1


async def test_a_code_that_comes_after_the_removal_is_refused(
    world: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The request passed the sign-in check before the removal. The code would put
    the phone back. Mutation: drop ``_STILL_MEMBER_SQL`` from the route -> red."""
    async def _number(_org: str) -> str:
        return "919800000000"

    monkeypatch.setattr(links, "_open_org", lambda: world.a)
    monkeypatch.setattr(links, "number_of", _number)
    user = UserContext(email=LEAVER, role=UserRole.EMPLOYEE, organization_id=world.a,
                       access=build_access([]))
    assert (await _call(world, "DELETE", f"/admin/members/{LEAVER}")).status_code == 200
    async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(world.a)
        try:
            with pytest.raises(HTTPException) as no:
                await links.issue_whatsapp_link_code(Response(), user)
        finally:
            release_tenant(token)
    assert no.value.status_code == 403
    assert _states(world, world.a, LEAVER) == ["revoked", "revoked"]
