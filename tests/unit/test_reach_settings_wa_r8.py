"""WN-2 (task 7153), R8: the settings and the removal of a phone link, on WhatsApp.

Spec: ``project-docs/specs/proactive_reach.md`` §20.4. The world is the one of
``test_reach_consent_r8.py``: a real Postgres, FORCE RLS, two orgs, the real loop,
adapter and router, and a provider that records.

Mutations (R7), each red here: drop ``member_email`` or ``status`` from
``link._REMOVE_SQL``, keep ``is_current``, or drop ``settings.of`` from
``loop.member_pass``. A drop of ``organization_id`` alone stays green, because FORCE
RLS still holds the row. So the clause is the second lock, and RLS is the first.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI
from gateway.reach import loop, settings
from sqlalchemy import text

from tests.unit._reach_members import add_members
from tests.unit.test_reach_consent_r8 import (  # noqa: F401
    _DB_GATE,
    A,
    B,
    _begin,
    _card,
    _count,
    _db,
    _link,
    _open_window,
    _phone,
    app_engine,
    granted,
    promoted,
    sent,
    world,
)

pytestmark = _DB_GATE


@pytest.fixture(autouse=True)
def _clean(world: Any) -> Any:  # noqa: F811
    yield
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM user_settings WHERE lower(user_id) IN (:a, :b)"),
                  {"a": A, "b": B})


def _ready(p: Any, org: str, member: str) -> tuple[str, str]:
    """A linked phone with a yes and an open window."""
    phone = _phone()
    link = _link(p, org, member, phone, yes="10 minutes")
    _open_window(p, org, member, phone)
    return link, phone


async def _delete(org: str, member: str, link_id: str) -> httpx.Response:
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp_channel import link

    app = FastAPI()
    app.include_router(link.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=member, role=UserRole.EMPLOYEE, access=build_access(["feature:chat"]))
    token = bind_tenant(org)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://gateway.test") as client:
            return await client.delete(f"/me/whatsapp-link/{link_id}")
    finally:
        release_tenant(token)


def _row(p: Any, link_id: str) -> tuple[str, bool, bool]:
    with p.admin_engine.connect() as c:
        r = c.execute(text("SELECT status, is_current, revoked_at IS NOT NULL FROM "
                           "whatsapp_member_links WHERE id = CAST(:i AS uuid)"),
                      {"i": link_id}).one()
    return r[0], r[1], r[2]


async def test_a_member_removes_only_their_own_link_in_this_org(world: Any) -> None:  # noqa: F811
    p = world.p
    mine, _ = _ready(p, p.org_a, A)
    elsewhere, _ = _ready(p, p.org_b, A)
    colleague, _ = _ready(p, p.org_a, B)
    waiting = _link(p, p.org_a, A, _phone(), status="revoked", current=False)
    async with _db(p):
        for other in (elsewhere, colleague, waiting, str(uuid.uuid4())):
            res = await _delete(p.org_a, A, other)
            assert res.status_code == 404
            assert res.json()["detail"] == "This phone is not linked to you here."
        assert (await _delete(p.org_a, A, "not-an-id")).status_code == 422
        assert (await _delete(p.org_a, A.upper(), mine)).status_code == 204
        assert (await _delete(p.org_a, A, mine)).status_code == 404
    assert _row(p, mine) == ("revoked", False, True)
    assert _row(p, elsewhere)[:2] == ("active", True)
    assert _row(p, colleague)[:2] == ("active", True)


async def test_a_removed_link_gets_no_nudge(world: Any) -> None:  # noqa: F811
    p = world.p
    mine, phone = _ready(p, p.org_a, A)
    world.cards = [_card(1)]
    async with _db(p):
        await _begin(world, p.org_a, A)
        assert (await _delete(p.org_a, A, mine)).status_code == 204
        await loop.member_pass(p.org_a, A)
    assert [s for s in world.sent if s[0] == phone] == []


async def test_the_pass_reads_the_settings_of_this_org(world: Any) -> None:  # noqa: F811
    """The member turned the approvals off in org A only. Org B still sends."""
    p = world.p
    _ready(p, p.org_a, A)
    _, phone_b = _ready(p, p.org_b, A)
    world.cards = [_card(1)]
    async with _db(p):
        for org in (p.org_a, p.org_b):
            add_members(p, {A: org})  # the address moves to the other company
            await _begin(world, org, A)
        await settings.change(p.org_a, A, {"channels": {"approvals": "app"}})
        add_members(p, {A: p.org_a})
        await loop.member_pass(p.org_a, A)
        assert world.sent == [] and _count(p, "reach_outbox", "state = 'sent'") == 0
        add_members(p, {A: p.org_b})
        await loop.member_pass(p.org_b, A)
    assert [s[0] for s in world.sent] == [phone_b]


async def test_hidden_details_never_reach_the_provider(world: Any) -> None:  # noqa: F811
    p = world.p
    _ready(p, p.org_a, A)
    world.cards = [{**_card(1), "title": "Salary of Meera"}]
    async with _db(p):
        await _begin(world, p.org_a, A)
        await settings.change(p.org_a, A, {"hide": True})
        await loop.member_pass(p.org_a, A)
    (_, body), = world.sent
    assert "thing" in body and "Salary" not in body
    assert _count(p, "reach_outbox", "body LIKE '%Salary%'") == 0


async def test_a_yes_is_still_needed_with_each_group_on_whatsapp(world: Any) -> None:  # noqa: F811
    p = world.p
    phone = _phone()
    _link(p, p.org_a, A, phone)
    _open_window(p, p.org_a, A, phone)
    world.cards = [_card(1)]
    async with _db(p):
        await _begin(world, p.org_a, A)
        await settings.change(p.org_a, A, {
            "channels": {g: "whatsapp" for g in settings.GROUPS}})
        assert await loop.member_pass(p.org_a, A) == "no_consent"
    assert world.sent == []
