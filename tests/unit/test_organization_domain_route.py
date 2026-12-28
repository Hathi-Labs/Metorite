"""SGN-3 (task 6616): the doors of "Who can join", with no database.

Spec: ``project-docs/specs/signin_and_joining.md`` §4.2 and §7. The owner role
and the rows are proved on a real database in ``test_organization_domain_r8.py``.
This file holds the rules that need none: the flag, the gate, the body and who
is refused before the first read of a claim.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_auth.access import SERVICE_ACCESS
from acb_auth.roles import AgentScope
from acb_common import get_settings
from acb_common.domain_join_flag import domain_join_allowed
from acb_common.env_guard import is_platform_env
from acb_common.settings import Settings
from fastapi import HTTPException
from gateway.routes.admin import domain_join as route
from gateway.routes.admin import router
from pydantic import ValidationError

ORG = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"


def _user(**over) -> UserContext:
    base = UserContext(
        email="priya@acmelabs.com", role=UserRole.EXECUTIVE,
        access=build_access(["admin:members:read", "admin:settings:manage"], roles=["owner"]))
    return replace(base, **over)


class _Reached(Exception):
    """The route passed its first checks and asked for the owner row."""


@pytest.fixture
def world(monkeypatch):
    class _Db:
        async def execute(self, *_a, **_k):
            raise _Reached

    @asynccontextmanager
    async def session():
        yield _Db()

    async def org_of(_db, user):
        if user.email == "system:internal":
            raise HTTPException(status_code=403, detail="no organization")
        return ORG

    monkeypatch.setattr(route, "_tenant_session", session)
    monkeypatch.setattr(route, "get_org_id", org_of)
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def _flag(monkeypatch, value: str) -> None:
    monkeypatch.setenv("DOMAIN_JOIN_ORGS", value)
    get_settings.cache_clear()


async def _each(user) -> list[int]:
    codes = []
    for call in (route.read_domain_join(user),
                 route.set_domain_join(route.DomainJoinChange(join=True), user),
                 route.withdraw_domain_join(user)):
        with pytest.raises(HTTPException) as err:
            await call
        codes.append(err.value.status_code)
    return codes


def test_the_flag_is_off_by_default_and_only_the_operator_writes_it() -> None:
    assert Settings.model_fields["domain_join_orgs"].default == ""
    assert is_platform_env("DOMAIN_JOIN_ORGS")
    from acb_common.flag_registry import (
        NO_WILDCARD_FLAGS,
        OWNER_ONLY_FLAGS,
        WILDCARD_OFF_UNDER_SIGNUP,
    )
    assert "domain_join_orgs" in OWNER_ONLY_FLAGS
    # `*` is the value for a box where each new company gets the join (answer 1A).
    assert "domain_join_orgs" not in NO_WILDCARD_FLAGS | WILDCARD_OFF_UNDER_SIGNUP


@pytest.mark.parametrize(("value", "allowed"), [
    ("", False), ("*", True), (ORG, True), (f" {OTHER} , {ORG.upper()} ", True), (OTHER, False),
])
def test_the_reader_of_the_flag(world, value, allowed) -> None:
    _flag(world, value)
    assert domain_join_allowed(ORG) is allowed
    assert domain_join_allowed(None) is False


@pytest.mark.parametrize("value", ["", OTHER])
async def test_each_door_answers_404_with_the_flag_off(world, value) -> None:
    _flag(world, value)
    assert await _each(_user()) == [404, 404, 404]


@pytest.mark.parametrize("who", [
    {"agent": AgentScope(connection_id="c1")},
    {"sandbox": object()},
    {"run_agent": "agent-sales"},
])
async def test_an_agent_is_refused_although_its_member_is_an_owner(world, who) -> None:
    _flag(world, "*")
    assert await _each(_user(**who)) == [403, 403, 403]


async def test_the_service_principal_is_refused_although_it_holds_the_wildcard(world) -> None:
    _flag(world, "*")
    service = UserContext(email="system:internal", role=UserRole.AGENT, access=SERVICE_ACCESS)
    assert service.has_permission("admin:settings:manage")
    assert await _each(service) == [403, 403, 403]


async def test_a_person_reaches_the_owner_read(world) -> None:
    """The refusals above are real only when a person in the same place passes."""
    _flag(world, "*")
    with pytest.raises(_Reached):
        await route.read_domain_join(_user())


@pytest.mark.parametrize("extra", [
    {"domain": "rival.com"}, {"organization_id": OTHER}, {"email": "a@rival.com"},
])
def test_the_body_takes_one_word_and_never_a_domain(extra) -> None:
    with pytest.raises(ValidationError):
        route.DomainJoinChange(join=True, **extra)
    with pytest.raises(ValidationError):
        route.DomainJoinChange(join="yes")


async def test_each_route_carries_the_settings_gate() -> None:
    found = {}
    for r in router.routes:
        if getattr(r, "path", "").endswith("/organization/domain-join"):
            found.update(dict.fromkeys(r.methods, r))
    assert set(found) == {"GET", "PUT", "DELETE"}
    member = _user(access=build_access(["admin:members:read"], roles=["manager"]))
    for r in found.values():
        gate = r.dependencies[0].dependency
        await gate(_user())
        with pytest.raises(HTTPException) as err:
            await gate(member)
        assert err.value.status_code == 403


async def test_the_doors_over_http(world) -> None:
    """The real router: the prefix, the gate, the body rule and the flag, by HTTP."""
    import httpx
    from acb_auth import get_current_user
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _user()
    path = "/admin/organization/domain-join"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test") as http:
        _flag(world, "")
        assert (await http.get(path)).status_code == 404
        assert (await http.put(path, json={"join": True})).status_code == 404
        assert (await http.delete(path)).status_code == 404
        _flag(world, "*")
        assert (await http.put(path, json={"join": True, "domain": "rival.com"})).status_code == 422
        with pytest.raises(_Reached):
            await http.put(path, json={"join": True})
        with pytest.raises(_Reached):
            await http.delete(path)
        app.dependency_overrides[get_current_user] = lambda: _user(
            access=build_access(["admin:members:read"], roles=["manager"]))
        assert (await http.put(path, json={"join": True})).status_code == 403
        assert (await http.delete(path)).status_code == 403
