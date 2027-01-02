"""MT-1k: every write route of the gateway reaches the check of the page.

Spec: ``project-docs/specs/saas_multitenancy.md`` §11 MT-1k. A save names the
organization that its page was opened for. The check is in the app gate, so a
new route has it with no line of its own. This fence walks the real app and
sends one save to EACH write route, with another organization in the header.
Each one answers 409 ``other_organization``, before its body runs.

A write route that answers in another way goes on :data:`EXEMPT` with a reason.
An item that names no methods (a mount, a class endpoint, a WebSocket) goes on
:data:`NO_METHODS` with a reason. Both lists are empty.

Mutations. Each one turns this file red:

* ``require_authenticated`` returns for a public template before the check;
* the call of ``page_org_check.check`` goes away;
* a router with a write route joins the app past the app gate;
* the app mounts another app, or serves a class endpoint, and no list names it;
* an entry of :data:`EXEMPT` names no route, or a route that answers 409.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

import pytest

pytest.importorskip("fastapi")

from tests.unit._routes import served_routes

INTERNAL = "page-org-route-internal-token"
ORG, MEMBER, OTHER = (str(uuid.uuid4()) for _ in range(3))
WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: ``(METHOD, template)`` -> why it answers in another way. One line each.
EXEMPT: dict[tuple[str, str], str] = {}
#: The path of an item that names no methods -> how its writes are held.
NO_METHODS: dict[str, str] = {}


@pytest.fixture(scope="module")
def app() -> Any:
    from gateway.main import app as gateway_app

    return gateway_app


@pytest.fixture
def client(app, monkeypatch):
    """The real app, with the switch on and the access read replaced."""
    from acb_auth import UserContext, build_access, deps
    from acb_common import get_settings
    from fastapi.testclient import TestClient

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", "page-org.test")
    monkeypatch.setattr(get_settings(), "page_org_check_modes", "*=refuse", raising=False)

    async def resolved(user: UserContext) -> UserContext:
        return UserContext(email=user.email, role=user.role, user_id=MEMBER,
                           organization_id=ORG, access=build_access(["*"]))

    monkeypatch.setattr(deps, "_resolve_and_bind", resolved)
    return TestClient(app, raise_server_exceptions=False)


def _writes(app: Any) -> list[tuple[str, str]]:
    return sorted({
        (method, route.path) for route in served_routes(app.routes)
        for method in WRITES & set(getattr(route, "methods", None) or ())})


def _no_methods(app: Any) -> list[str]:
    """The served items that :func:`_writes` cannot read."""
    return sorted(str(route.path) for route in served_routes(app.routes)
                  if not getattr(route, "methods", None))


def test_each_served_item_names_its_methods(app) -> None:
    found = _no_methods(app)
    assert found == sorted(NO_METHODS), "name each one, with a reason"
    assert all(len(why.strip()) >= 20 for why in NO_METHODS.values())


def test_a_mount_and_a_class_endpoint_do_not_pass_in_silence() -> None:
    """The reader of the test above finds both kinds."""
    from fastapi import APIRouter, FastAPI
    from starlette.endpoints import HTTPEndpoint
    from starlette.routing import Route

    small = FastAPI(openapi_url=None)
    small.mount("/inner", FastAPI())
    small.router.routes.append(Route("/class", HTTPEndpoint))
    router = APIRouter()

    @router.post("/named")
    async def named() -> None: ...

    small.include_router(router)
    assert _no_methods(small) == ["/class", "/inner"]
    assert _writes(small) == [("POST", "/named")]


def test_each_write_route_reaches_the_check(app, client) -> None:
    writes = _writes(app)
    assert len(writes) > 500, len(writes)
    for route in (("POST", "/crm/forms"), ("POST", "/knowledge/pages"),
                  ("POST", "/agent-guidance"), ("POST", "/chat/sessions")):
        assert route in writes, route
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": "a@page-org.test",
               "X-Page-Call": "1", "X-Expected-Organization": OTHER,
               "X-Expected-Member": MEMBER}
    passed: list[str] = []
    stale: list[str] = []
    for method, template in writes:
        path = re.sub(r"\{[^}]+\}", OTHER, template)
        answer = client.request(method, path, headers=headers, json={})
        reached = (answer.status_code == 409
                   and answer.json()["detail"]["code"] == "other_organization")
        if (method, template) in EXEMPT:
            if reached:
                stale.append(f"{method} {template}")
        elif not reached:
            passed.append(f"{method} {template} -> {answer.status_code}")
            if len(passed) >= 10:  # enough to name the defect
                break
    assert not passed, "write routes that do not reach the check:\n  " + "\n  ".join(passed)
    assert not stale, f"exempt routes that reach the check: {stale}"


def test_the_exemptions_are_routes_with_a_reason(app) -> None:
    writes = set(_writes(app))
    assert not [r for r in EXEMPT if r not in writes], "an exemption names no route"
    assert all(len(why.strip()) >= 20 for why in EXEMPT.values())
