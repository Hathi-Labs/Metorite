"""R8 — the Test of a service key uses the key of the caller's organization (task 6668).

Spec ``project-docs/specs/integrations_console.md`` §2.2 (IN-D8) and §7.2
(IN-14). Through the real ``/integrations`` router, on a real Postgres:

- organizations A and B save different keys, and each Test sends its own;
- an organization with no key gets "no key is saved", and nothing is sent, also
  while the deployment holds a key of its own;
- a member with no ``integrations:manage`` gets 403, and nothing is sent;
- a saved key that does not decrypt says so, and nothing is sent (task 6805).

Mutations, each red when run: read the key from ``settings``, ask the store
with ``organization_id=None``, and drop ``_REQUIRE_MANAGE`` from the route.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# ⚠️ Without this gate the suite ERRORS where no ladder URL is set (the deploy
# run), and the deploy stops.
pytestmark = _DB_GATE

REAL_CLIENT = httpx.AsyncClient  # the test's own client, taken before any patch
OPERATOR = "operator-SENTINEL-must-never-leave-the-box"
KEYED = ("apollo", "google-maps", "instantly")
ENV = {"apollo": "APOLLO_API_KEY", "google-maps": "GOOGLE_MAPS_API_KEY",
       "instantly": "INSTANTLY_API_KEY"}


def _user(org: str, *rights: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email="admin@t6668-r8.test", role=UserRole.EXECUTIVE,
        access=build_access(["feature:integrations", *rights]), organization_id=org,
    )


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    settings = get_settings()
    values = {
        "acb_master_key": "r8-master-key-t6668",
        "database_url": promoted.admin_engine.url.render_as_string(hide_password=False),
        "apollo_api_key": OPERATOR, "google_maps_api_key": OPERATOR,
        "instantly_api_key": OPERATOR,
    }
    for name, value in values.items():
        monkeypatch.setattr(settings, name, value, raising=False)
    for name in ENV.values():
        monkeypatch.setenv(name, OPERATOR)
    monkeypatch.setattr(key_store, "_store", None)

    sent: list[str] = []

    def _handle(request: httpx.Request) -> httpx.Response:
        sent.append(f"{request.url} {dict(request.headers)}")
        return httpx.Response(200, json={"is_logged_in": True, "places": []})

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return REAL_CLIENT(*args, transport=httpx.MockTransport(_handle), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _client)
    promoted.sent = sent
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text("DELETE FROM provider_keys WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


async def _call(p: Any, user: Any, method: str, path: str, **kwargs: Any) -> Any:
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import integrations

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(integrations.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            async with REAL_CLIENT(
                transport=httpx.ASGITransport(app=app), base_url="http://integrations.test",
            ) as client:
                return await client.request(method, path, **kwargs)
    finally:
        release_tenant(scope)


async def _save(p: Any, org: str, service: str, key: str) -> None:
    res = await _call(p, _user(org, "integrations:manage"), "POST", "/integrations/configure",
                      json={"vars": [{"key": ENV[service], "value": key}]})
    assert res.status_code == 200, res.text


async def _test(p: Any, user: Any, service: str) -> Any:
    return await _call(p, user, "GET", "/integrations/test", params={"service": service})


@pytest.mark.parametrize("service", KEYED)
async def test_each_organization_tests_its_own_key(ns, app_engine, service: str) -> None:  # noqa: F811
    keys = {ns.org_a: "KEY-OF-ORG-A-0123456789", ns.org_b: "KEY-OF-ORG-B-0123456789"}
    for org, key in keys.items():
        await _save(ns, org, service, key)
    assert ns.sent == [], "a save must ask no provider"
    for org, key in keys.items():
        ns.sent.clear()
        res = await _test(ns, _user(org, "integrations:manage"), service)
        assert res.status_code == 200 and res.json()["ok"] is True, res.text
        assert key not in res.text
        (sent,) = ns.sent
        assert key in sent
        assert OPERATOR not in sent
        assert all(other not in sent for o, other in keys.items() if o != org)


@pytest.mark.parametrize("service", KEYED)
async def test_an_organization_with_no_key_sends_nothing(ns, app_engine, service: str) -> None:  # noqa: F811
    await _save(ns, ns.org_a, service, "KEY-OF-ORG-A-0123456789")
    res = await _test(ns, _user(ns.org_b, "integrations:manage"), service)
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is False
    assert "key is saved for your organization" in res.json()["detail"]
    assert ns.sent == []


async def test_a_member_who_does_not_manage_gets_403(ns, app_engine) -> None:  # noqa: F811
    await _save(ns, ns.org_a, "apollo", "KEY-OF-ORG-A-0123456789")
    for service in (*KEYED, "gmail-oauth", "smtp"):
        res = await _test(ns, _user(ns.org_a), service)
        assert res.status_code == 403, (service, res.text)
    assert ns.sent == []


#: A row that another master key wrote, and a row that is not even base64.
_OTHER_SECRET = base64.urlsafe_b64encode(
    Fernet(Fernet.generate_key()).encrypt(b"KEY-OF-ORG-A-0123456789")).decode()


@pytest.mark.parametrize("stored", [_OTHER_SECRET, "x", ""], ids=["other-secret", "broken", "empty"])
@pytest.mark.parametrize("service", KEYED)
async def test_a_saved_key_that_does_not_decrypt_says_so(
    ns, app_engine, monkeypatch, capsys, service: str, stored: str,  # noqa: F811
) -> None:
    from acb_llm import key_store

    await _save(ns, ns.org_a, service, "KEY-OF-ORG-A-0123456789")
    await _save(ns, ns.org_b, service, "KEY-OF-ORG-B-0123456789")
    with ns.admin_engine.begin() as c:
        changed = c.execute(
            text("UPDATE provider_keys SET encrypted = :e WHERE provider = :p"
                 " AND organization_id = CAST(:o AS uuid)"),
            {"e": stored, "p": f"{service}:api_key", "o": ns.org_a})
        assert changed.rowcount == 1
    # A new process has an empty cache. The save above filled this one.
    monkeypatch.setattr(key_store, "_store", None)
    capsys.readouterr()

    res = await _test(ns, _user(ns.org_a, "integrations:manage"), service)
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is False
    detail = res.json()["detail"]
    assert "cannot be read" in detail and "Save the key again" in detail
    assert "No " not in detail
    assert ns.sent == [], "neither key may leave"
    out = res.text + "".join(capsys.readouterr())
    assert "KEY-OF-ORG" not in out and OPERATOR not in out
    if len(stored) > 1:
        assert stored not in out

    # The broken row of A changes nothing for B.
    assert (await _test(ns, _user(ns.org_b, "integrations:manage"), service)).json()["ok"] is True
