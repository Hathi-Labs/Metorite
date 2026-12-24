"""R8: the document draft of API-8a S4a against a real Postgres (task 4739).

Spec: ``project-docs/specs/api_connections.md`` §2.14 "Discovery (S4)". The
hermetic twin is ``test_api_discovery_draft.py``. This file runs the draft
route and the connect route through the real routers, with the real SQL of
``api_org_templates`` under FORCE ROW LEVEL SECURITY, as the NON-privileged
role of the phase-4 rehearsal (no superuser, no BYPASSRLS). Only the fetch
seam (``outbound_guard.request_https``) and Redis are fakes. No request
leaves the box.

What it proves, with the database:

- OT15: the draft route writes no row. The counts of ``api_org_templates``
  and ``integration_connections`` stay the same, for every org;
- OT42: ``replaces_existing`` is True for a template that this org holds,
  and False when only org B holds the id. The draft of the route connects
  through ``plan_connect`` and the real store;
- OT30: with the flag off the route answers 404, and with no
  ``integrations:manage`` it answers 403. Neither sends a request.

Mutation table. On 2026-12-02 a script applied each mutation, ran the named
test and restored the file. The named test failed each time.

| # | Mutation | Test that fails |
|---|---|---|
| R1 | ``holds`` answers False | ``test_ot42_replaces_existing_is_true_for_this_org_only`` |
| R2 | the route writes a template row after the draft | ``test_ot15_the_draft_route_writes_no_row`` |
| R3 | the route drops ``require_api_discovery`` | ``test_ot30_the_flag_and_the_permission_with_the_database`` |
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

from acb_common.tenant_redis import TenantRedis
from gateway import outbound_guard
from sqlalchemy import text

from tests.unit import _api_call_fakes as f
from tests.unit._tenant_ladder import tenant_engine_scope

# Task 4900: off Linux, or with no Landlock, the real draft child fails
# closed. This autouse fixture skips each route test here with a stated
# reason at the start of the child, as in the hermetic twin.
from tests.unit.test_api_discovery_draft import (  # noqa: F401
    _skip_where_the_child_cannot_confine,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TID = "jsonplaceholder"
DOC_URL = "https://docs.example.com/openapi.json"
ADMIN_A = "admin-a@api8a-s4a-r8.test"
ADMIN_B = "admin-b@api8a-s4a-r8.test"

DOC = {
    "openapi": "3.0.3",
    "info": {"title": "JSONPlaceholder", "version": "1"},
    "servers": [{"url": f"https://{f.ORG_HOST_BARE}"}],
    "paths": {
        "/posts": {"get": {"operationId": "listPosts", "summary": "List the posts.",
                           "parameters": [{"name": "limit", "in": "query",
                                           "schema": {"type": "integer"}}]}},
        "/posts/{postId}": {"get": {"operationId": "getPost", "parameters": [
            {"name": "postId", "in": "path", "required": True, "schema": {"type": "integer"}}]}},
    },
}


class Fetch:
    """``outbound_guard.request_https``: the document for its address, and
    a list of posts for the test read of the connect route."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def __call__(self, method: str, url: str, **kw: Any) -> outbound_guard.Answer:
        self.calls.append(url)
        if url == DOC_URL:
            return outbound_guard.Answer(status_code=200, body=json.dumps(DOC).encode())
        return outbound_guard.Answer(status_code=200, body=b'[{"id": 1, "title": "one"}]')


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _admin(email: str, org: str) -> Any:
    return f.user(email=email, org=org, perms=f.CONNECT_PERMS)


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 - a fixture
    """The promoted catalog, both flags on, the master key set, the fake
    fetch and a fake Redis. The rows go after each test."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings
    from gateway.routes import integrations_api_connect as connect_routes

    monkeypatch.setattr(get_settings(), "acb_master_key", "api8a-s4a-r8-master-key-for-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    f.flag(monkeypatch)
    f.discovery_flag(monkeypatch)
    raw = f.FakeRedis()
    f.use_redis(monkeypatch, raw)
    monkeypatch.setattr(connect_routes, "_redis", lambda: TenantRedis(raw))
    monkeypatch.setattr(connect_routes, "audit_integration_api", lambda *a, **k: None)
    promoted.fetch = Fetch()
    monkeypatch.setattr(outbound_guard, "request_https", promoted.fetch)
    monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: [f.PUBLIC_IP])
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in ("api_org_templates", "integration_connections"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


async def _draft(ns: Any, org: str, email: str, who: Any = None) -> Any:
    async with tenant_engine_scope(_app_dsn(ns)):
        return await f.call_draft(who if who is not None else _admin(email, org),
                                  {"document_url": DOC_URL})


async def _connect(ns: Any, org: str, email: str, body: dict[str, Any]) -> Any:
    async with tenant_engine_scope(_app_dsn(ns)):
        return await f.call_connect(_admin(email, org), body)


def _counts(ns: Any) -> tuple[int, int]:
    with ns.admin_engine.connect() as c:
        return (int(c.execute(text("SELECT count(*) FROM api_org_templates")).scalar()),
                int(c.execute(text("SELECT count(*) FROM integration_connections")).scalar()))


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1]


async def test_ot15_the_draft_route_writes_no_row(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    before = _counts(ns)
    r = await _draft(ns, ns.org_a, ADMIN_A)
    assert r.status_code == 200, r.text
    assert r.json()["draft"]["service_id"] == TID
    assert _counts(ns) == before
    assert ns.fetch.calls == [DOC_URL]


async def test_ot42_replaces_existing_is_true_for_this_org_only(ns) -> None:
    first = await _draft(ns, ns.org_a, ADMIN_A)
    assert first.status_code == 200 and first.json()["replaces_existing"] is False
    answer = first.json()
    body = {"draft": answer["draft"],
            "approved": [op["name"] for op in answer["draft"]["operations"]],
            "test_op": answer["test_op_candidates"][0],
            "confirmed_host": answer["draft"]["host"]}
    connected = await _connect(ns, ns.org_a, ADMIN_A, body)
    assert connected.status_code == 200, connected.text
    with ns.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT source, source_url FROM api_org_templates "
            "WHERE organization_id = CAST(:o AS uuid) AND template_id = :t"),
            {"o": ns.org_a, "t": TID}).first()
    assert row is not None and (row.source, row.source_url) == ("openapi", DOC_URL)
    again_a = await _draft(ns, ns.org_a, ADMIN_A)
    assert again_a.status_code == 200 and again_a.json()["replaces_existing"] is True
    only_a = await _draft(ns, ns.org_b, ADMIN_B)
    assert only_a.status_code == 200 and only_a.json()["replaces_existing"] is False


async def test_ot30_the_flag_and_the_permission_with_the_database(ns, monkeypatch) -> None:
    before = _counts(ns)
    f.discovery_flag(monkeypatch, ns.org_b)
    off = await _draft(ns, ns.org_a, ADMIN_A)
    assert off.status_code == 404 and off.json()["detail"] == "Not Found"
    f.discovery_flag(monkeypatch, "*")
    member = f.user(email=ADMIN_A, org=ns.org_a,
                    perms=["feature:integrations", "integrations:use:*"])
    refused = await _draft(ns, ns.org_a, ADMIN_A, who=member)
    assert refused.status_code == 403
    assert ns.fetch.calls == [] and _counts(ns) == before
