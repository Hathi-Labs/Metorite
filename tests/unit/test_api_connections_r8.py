"""R8: the API-3 call routes against a real Postgres (task 3789, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.3, §2.3a, §2.8 and §5.
The routes are ``gateway/routes/api_connections.py``. The rows sit in
``integration_connections`` under FORCE RLS, and the suite connects as the
NON-privileged role of the phase-4 rehearsal (no superuser, no BYPASSRLS). The
store, the tenant session and ``shared_token.fresh_credential`` are real. Only
the wire (``outbound_guard.send`` and the DNS lookup) and Redis are fakes. The
tokens are sentinels, and no request leaves the box.

What it proves:

- a member of org A reads with org A's row and token, and a member of org B
  with org B's. A name that only org B holds is "Not Found" for org A;
- the org comes from the session only: a body key or a header that names
  another org changes nothing, and a caller with no org is "Not Found";
- a grant-refused name answers the same 404 as an unknown name, and both
  read the row;
- ``read`` runs class A only, and ``write`` refuses every call;
- the flag off is 404 for each route, before any read of the row;
- no answer, error text or log line holds a credential, also when the API
  echoes it, when the API fails with it, and when the transport fails;
- API-10b: ``org_read`` (no member) in org B's session cannot read org A's
  connection, cannot run a write op, and cannot spend past its share.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| R1 | ``_resolve`` reads the row in a session of another org | ``test_org_a_cannot_call_a_connection_of_org_b`` |
| R2 | ``_granted`` skips the manage check of ``grant = admin`` | ``test_a_refused_grant_is_the_same_404_as_an_unknown_name`` |
| R3 | ``read`` takes the op with ``template.op`` and not ``_visible_op`` | ``test_read_runs_class_a_only_and_write_refuses_every_call`` |
| R4 | ``write`` answers ``writes_off`` for a hidden op, not the 404 | ``test_read_runs_class_a_only_and_write_refuses_every_call`` |
| R5 | the router drops the flag dependency | ``test_the_flag_off_is_404_for_each_route`` |
| R6 | ``_fetch`` drops ``call.clean`` | ``test_an_echoed_credential_never_reaches_the_answer_or_the_log`` |
| R7 | a transport fault passes ``str(exc)`` | ``test_a_failed_call_never_shows_the_credential`` |
| R8 | ``org_read`` trusts its *org* argument over the session tenant | ``test_org_read_in_org_b_cannot_read_the_connection_of_org_a`` |
| R9 | ``org_read`` drops the class check | ``test_org_read_cannot_write`` |
| R10 | ``org_read`` skips its share of the daily budget | ``test_org_read_cannot_spend_past_its_share`` |
| R11 | ``chat_connections`` or ``_resolve`` reads the row in a session of another org (API-4) | ``test_a_chat_tool_of_org_a_never_reaches_a_connection_of_org_b`` |
| R12 | FLOW-1: ``_with_attention`` skips the ``api:`` rows | ``test_flow1_each_org_reads_the_state_of_its_own_row`` |
| R13 | FLOW-1: the Books status route never reads ``_finishing`` | ``test_flow1_a_pending_pick_is_finishing_for_its_admin_in_its_org_only`` |
"""

from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

import structlog
from sqlalchemy import text

from tests.unit import _api_call_fakes as f
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set.
pytestmark = _DB_GATE

READ = "/connections/api/zoho_books/read"
WRITE = "/connections/api/zoho_books/write"
FIND = "/connections/api/zoho_books/ops"
DESCRIBE = "/connections/api/zoho_books/ops/list_invoices"


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1]


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog, the flag on, the master key set, a fake wire and
    a fake Redis. The rows go after each test."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "acb_master_key", "api3-r8-master-key-for-the-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    f.flag(monkeypatch)
    f.use_redis(monkeypatch, f.FakeRedis())
    promoted.wire = f.use_wire(monkeypatch, f.Wire())
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text(
                "DELETE FROM integration_connections "
                "WHERE organization_id = CAST(:o AS uuid)"), {"o": org})


async def _seed(ns: Any, org: str, cred: Any) -> None:
    """One ``api:zoho_books`` row, written by the real store in the org's session."""
    from acb_common.db import tenant_session
    from gateway.connections import store

    async with tenant_engine_scope(_app_dsn(ns)), tenant_session(org) as db:
        await store.save_credential(db, org, "api:zoho_books", "integrations", cred,
                                    connected_by=f.ADMIN, scopes=cred.scopes)


async def _call(ns: Any, who: Any, method: str, path: str, **kw: Any) -> httpx.Response:
    async with tenant_engine_scope(_app_dsn(ns)):
        return await f.call(who, method, path, **kw)


def _sent_org(sent: Any) -> list[str]:
    return [v for k, v in parse_qsl(urlsplit(sent.url).query) if k == "organization_id"]


# ── Two orgs ─────────────────────────────────────────────────────────────────


async def test_each_org_reads_with_its_own_row_and_token(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, f.credential())
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    a = await _call(ns, f.user(org=ns.org_a), "POST", READ, body=f.read())
    b = await _call(ns, f.user("admin-b@api3.test", org=ns.org_b), "POST", READ, body=f.read())
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    sent_a, sent_b = ns.wire.sent
    assert _sent_org(sent_a) == [f.BOOKS_ORG] and _sent_org(sent_b) == [f.BOOKS_ORG_B]
    assert sent_a.headers["Authorization"].endswith(f.S_ACCESS)
    assert sent_b.headers["Authorization"].endswith(f.S_ACCESS_B)


async def test_org_a_cannot_call_a_connection_of_org_b(ns) -> None:
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    for method, path, body in (("POST", READ, f.read()), ("POST", WRITE, f.read()),
                               ("GET", FIND, None), ("GET", DESCRIBE, None)):
        r = await _call(ns, f.user(org=ns.org_a), method, path, body=body)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), (path, r.text)
    assert ns.wire.sent == []


async def test_the_org_comes_from_the_session_only(ns) -> None:
    await _seed(ns, ns.org_a, f.credential())
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    # A body key that names org B is refused, and a header changes nothing.
    r = await _call(ns, f.user(org=ns.org_a), "POST", READ,
                    body={**f.read(), "organization_id": ns.org_b})
    assert r.status_code == 422
    r = await _call(ns, f.user(org=ns.org_a), "POST", READ, body=f.read(),
                    headers={"X-Organization-Id": ns.org_b, "X-Tenant-Id": ns.org_b})
    assert r.status_code == 200, r.text
    (sent,) = ns.wire.sent
    assert _sent_org(sent) == [f.BOOKS_ORG] and sent.headers["Authorization"].endswith(f.S_ACCESS)
    # A member of org B reaches org B's row only, never org A's.
    other = await _call(ns, f.user(f.MEMBER, org=ns.org_b, perms=f.MEMBER_PERMS), "GET", FIND)
    assert other.status_code == 404  # a member: no integrations:manage
    # A caller with no org, or no member, is the same 404.
    for who in (f.user(org=None), f.user(email="", org=ns.org_a)):
        r = await _call(ns, who, "POST", READ, body=f.read())
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"})
    assert len(ns.wire.sent) == 1


# ── The grant ────────────────────────────────────────────────────────────────


async def test_a_refused_grant_is_the_same_404_as_an_unknown_name(ns, monkeypatch) -> None:
    from gateway.connections import store

    await _seed(ns, ns.org_a, f.credential())
    reads: list[str] = []
    real_get = store.get

    async def _counted(db, org, provider, owning_app, **kw):
        reads.append(provider)
        return await real_get(db, org, provider, owning_app, **kw)

    monkeypatch.setattr(store, "get", _counted)
    refused = [
        await _call(ns, f.user(f.MEMBER, org=ns.org_a, perms=f.MEMBER_PERMS), "POST", READ,
                    body=f.read()),
        await _call(ns, f.user(org=ns.org_a, perms=["integrations:manage"]), "POST", READ,
                    body=f.read()),
        await _call(ns, f.user(org=ns.org_a, perms=["integrations:use:api-other",
                                                    "integrations:manage"]), "POST", READ,
                    body=f.read()),
    ]
    unknown = await _call(ns, f.user(org=ns.org_a), "POST",
                          "/connections/api/no_such_api/read", body=f.read())
    for r in (*refused, unknown):
        assert (r.status_code, r.text) == (404, unknown.text)
    assert reads == ["api:zoho_books"] * 3 + ["api:no_such_api"]
    assert ns.wire.sent == []
    # The two grants that open it: the named one, and the wildcard.
    for perms in (["integrations:use:api-zoho_books", "integrations:manage"], f.ADMIN_PERMS):
        ok = await _call(ns, f.user(org=ns.org_a, perms=perms), "POST", READ, body=f.read())
        assert ok.status_code == 200, ok.text


# ── The class and the write switch ───────────────────────────────────────────


async def test_read_runs_class_a_only_and_write_refuses_every_call(ns, monkeypatch) -> None:
    from gateway.connections import api as api_templates
    from gateway.connections.api.template import Operation, validate
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    writer = Operation(name="create_invoice", method="POST", path="/books/v3/invoices",
                       cls="B", title="Make one invoice.", always_confirm=True)
    variant = f.with_op(ZOHO_BOOKS, writer)
    validate(variant, api_templates.CLIENT_HOSTS)
    monkeypatch.setattr(api_templates, "template",
                        lambda name: variant if name == "zoho_books" else None)
    await _seed(ns, ns.org_a, f.credential(template=variant))
    admin = f.user(org=ns.org_a, perms=["*"])

    hidden = {"detail": {"code": "operation_not_found"}}
    r = await _call(ns, admin, "POST", READ, body=f.read("create_invoice"))
    assert (r.status_code, r.json()) == (404, hidden)
    for op in ("create_invoice", "no_such_op"):
        r = await _call(ns, admin, "POST", WRITE, body=f.read(op))
        assert (r.status_code, r.json()) == (404, hidden), r.text
    r = await _call(ns, admin, "POST", WRITE, body=f.read("list_invoices"))
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "wrong_class")
    found = await _call(ns, admin, "GET", FIND)
    # The class A reads of the catalog, and never the class B writer. Derived
    # from the template, so a new read in the catalog does not turn this red
    # (task 5234, after PR 3791 added three reads).
    class_a = sorted(o.name for o in ZOHO_BOOKS.operations if o.cls == "A")
    assert {"get_invoice", "list_contacts", "list_invoices"} <= set(class_a)
    assert [o["op"] for o in found.json()["operations"]] == class_a
    described = await _call(ns, admin, "GET", "/connections/api/zoho_books/ops/create_invoice")
    assert described.status_code == 404
    assert ns.wire.sent == []
    ok = await _call(ns, admin, "POST", READ, body=f.read())
    assert ok.status_code == 200 and len(ns.wire.sent) == 1


async def test_a_changed_template_asks_the_admin_again(ns) -> None:
    from gateway.connections.api.template import Operation
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    # API-10c (D-API-10): only a change of a write asks again for Zoho Books.
    older = f.with_op(ZOHO_BOOKS, Operation(
        name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
        title="Make an invoice.", always_confirm=True))
    await _seed(ns, ns.org_a, f.credential(template=older))
    r = await _call(ns, f.user(org=ns.org_a), "POST", READ, body=f.read())
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "operations_changed")
    assert ns.wire.sent == []


async def test_the_flag_off_is_404_for_each_route(ns, monkeypatch) -> None:
    from gateway.connections import store

    await _seed(ns, ns.org_a, f.credential())
    f.flag(monkeypatch, "")
    monkeypatch.setattr(store, "get", lambda *a, **k: pytest.fail("the row is never read"))
    for method, path, body in (("POST", READ, f.read()), ("POST", WRITE, f.read()),
                               ("GET", FIND, None), ("GET", DESCRIBE, None)):
        r = await _call(ns, f.user(org=ns.org_a, perms=["*"]), method, path, body=body)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), path
    f.flag(monkeypatch, ns.org_b)
    r = await _call(ns, f.user(org=ns.org_a, perms=["*"]), "POST", READ, body=f.read())
    assert r.status_code == 404
    assert ns.wire.sent == []


# ── The sentinel ─────────────────────────────────────────────────────────────


def _no_sentinel(*texts: str) -> None:
    for blob in texts:
        for s in f.SENTINELS:
            assert s not in blob, s
            assert quote(s, safe="") not in blob


def _echo_row() -> dict[str, Any]:
    """A row that echoes the credential in each form, in kept fields of the
    invoice projection and in fields that it drops."""
    return {
        "total": 1, "customer_name": f"token {f.S_ACCESS}",
        "salesperson_name": f"https://x.test/?authtoken={quote(f.S_ACCESS, safe='')}",
        "invoice_number": f"Zoho-oauthtoken {f.S_ACCESS}", "branch_name": f.S_REFRESH,
        "note": f"token {f.S_ACCESS}", "hid\u200bden": f"{f.S_REFRESH}", f.S_ACCESS: "a key"}


async def _echo_call(ns: Any, caplog: pytest.LogCaptureFixture, body: bytes,
                     read: dict[str, Any], op: str) -> Any:
    from gateway import outbound_guard

    ns.wire.answer = outbound_guard.Answer(status_code=200, body=body)
    caplog.set_level(logging.DEBUG)
    with structlog.testing.capture_logs() as events:
        r = await _call(ns, f.user(org=ns.org_a), "POST", READ, body=read)
    assert r.status_code == 200, r.text
    _no_sentinel(r.text, json.dumps(events, default=str),
                 "\n".join(rec.getMessage() for rec in caplog.records))
    (line,) = [e for e in events if e.get("event") == "api.call"]
    assert set(line) >= {"connection", "op", "status", "ms", "bytes"}
    assert line["op"] == op and line["status"] == 200
    assert "args" not in line and "url" not in line and "headers" not in line
    return r


async def test_an_echoed_credential_never_reaches_the_answer_or_the_log(
        ns, caplog: pytest.LogCaptureFixture) -> None:
    """A get op keeps the full record (API-10c-P), so each echo form stays
    in the answer, scrubbed."""
    await _seed(ns, ns.org_a, f.credential())
    echo = json.dumps({"code": 0, "invoice": _echo_row()}).encode()
    r = await _echo_call(ns, caplog, echo, f.read("get_invoice", invoice_id="7"), "get_invoice")
    item = r.json()["data"]["invoice"]
    assert item["hidden"] == "[removed]" and "[removed]" in item["note"]
    assert "[removed]" in item["customer_name"] and "[removed]" in item["salesperson_name"]


async def test_an_echoed_credential_never_reaches_a_projected_list_read(
        ns, caplog: pytest.LogCaptureFixture) -> None:
    """API-10c-P: a list read keeps the projected fields only. A kept field
    that echoes the credential is scrubbed, and the dropped fields and the
    credential key never reach the answer."""
    await _seed(ns, ns.org_a, f.credential())
    echo = json.dumps({"code": 0, "invoices": [_echo_row()],
                       "debug": f"token {f.S_ACCESS}"}).encode()
    r = await _echo_call(ns, caplog, echo, f.read(), "list_invoices")
    table = r.json()["data"]["invoices"]
    row = dict(zip(table["columns"], table["rows"][0], strict=True))
    assert "[removed]" in row["customer_name"] and "[removed]" in row["salesperson_name"]
    assert "[removed]" in row["invoice_number"] and row["branch_name"] == "[removed]"
    assert "note" not in row and "hidden" not in row and "debug" not in r.json()["data"]


@pytest.mark.parametrize("fault", ["status", "transport", "refused"])
async def test_a_failed_call_never_shows_the_credential(
        ns, fault, caplog: pytest.LogCaptureFixture) -> None:
    from gateway import outbound_guard

    await _seed(ns, ns.org_a, f.credential())
    ns.wire.answer = {
        "status": outbound_guard.Answer(status_code=401, body=json.dumps({
            "code": 57, "message": f"bad token Zoho-oauthtoken {f.S_ACCESS}"}).encode()),
        "transport": httpx.ConnectError(f"failed with {f.S_ACCESS} and {f.S_REFRESH}"),
        "refused": outbound_guard.OutboundRefused("www.zohoapis.in", f"odd {f.S_ACCESS}"),
    }[fault]
    caplog.set_level(logging.DEBUG)
    with structlog.testing.capture_logs() as events:
        r = await _call(ns, f.user(org=ns.org_a), "POST", READ, body=f.read())
    assert r.status_code == 502, r.text
    _no_sentinel(r.text, json.dumps(events, default=str),
                 "\n".join(rec.getMessage() for rec in caplog.records))
    detail = r.json()["detail"]
    assert detail["code"] == {"status": "upstream_error", "transport": "transport_error",
                              "refused": "refused"}[fault]


# ── API-10b: the org read with no member (task 4275) ─────────────────────────


@pytest.fixture
def org_reads(ns, monkeypatch):
    """The seams of ``org_read``: the fake Redis of the budget. The session
    tenant, the store and the credential are real."""
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import api_org_read

    raw = f.FakeRedis()
    f.use_redis(monkeypatch, raw)
    monkeypatch.setattr(api_org_read, "_redis", lambda: TenantRedis(raw))
    return raw


async def _org_read(ns: Any, session_org: str, org: str, op: str = "list_contacts",
                    args: dict[str, Any] | None = None) -> Any:
    from acb_common.db import tenant_session
    from gateway.connections import api_org_read

    async with tenant_engine_scope(_app_dsn(ns)), tenant_session(session_org) as db:
        return await api_org_read.org_read(db, org, "zoho_books", op, args or {})


async def test_org_read_in_org_b_cannot_read_the_connection_of_org_a(
        ns, org_reads, app_engine) -> None:  # noqa: F811
    from gateway.connections import api_egress

    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, f.credential())
    # RLS hides org A's row from org B's session.
    with pytest.raises(api_egress.Refused) as hidden:
        await _org_read(ns, ns.org_b, ns.org_b)
    assert hidden.value.code == api_egress.NOT_FOUND
    # An org argument that is not the session tenant is refused, both ways.
    for session_org, org in ((ns.org_b, ns.org_a), (ns.org_a, ns.org_b)):
        with pytest.raises(api_egress.Refused) as caught:
            await _org_read(ns, session_org, org)
        assert caught.value.code == "tenant_mismatch"
    assert ns.wire.sent == []
    # Org A's own session reads with org A's row and token.
    out = await _org_read(ns, ns.org_a, ns.org_a)
    assert out["op"] == "list_contacts"
    (sent,) = ns.wire.sent
    assert _sent_org(sent) == [f.BOOKS_ORG] and sent.headers["Authorization"].endswith(f.S_ACCESS)


async def test_org_read_cannot_write(ns, org_reads, monkeypatch) -> None:
    from gateway.connections import api as api_templates
    from gateway.connections import api_egress
    from gateway.connections.api.template import Operation, validate
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    variant = f.with_op(ZOHO_BOOKS, Operation(
        name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
        title="Make one invoice.", always_confirm=True))
    validate(variant, api_templates.CLIENT_HOSTS)
    monkeypatch.setattr(api_templates, "template",
                        lambda name: variant if name == "zoho_books" else None)
    await _seed(ns, ns.org_a, f.credential(template=variant))
    with ns.admin_engine.connect() as c:
        before = c.execute(text(
            "SELECT updated_at, status FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": ns.org_a}).all()
    with pytest.raises(api_egress.Refused) as caught:
        await _org_read(ns, ns.org_a, ns.org_a, "create_invoice")
    assert caught.value.code == "wrong_class"
    assert ns.wire.sent == [] and org_reads.data == {}
    with ns.admin_engine.connect() as c:
        after = c.execute(text(
            "SELECT updated_at, status FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": ns.org_a}).all()
    assert after == before


async def test_org_read_cannot_spend_past_its_share(ns, org_reads, monkeypatch) -> None:
    from dataclasses import replace

    from gateway.connections import api_egress, api_org_read
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    # per_day 8: the budget is 4 and the share of the org read is 1.
    small = replace(ZOHO_BOOKS, limits=replace(ZOHO_BOOKS.limits, per_day=8))
    f.use_template(monkeypatch, small)
    await _seed(ns, ns.org_a, f.credential(template=small))
    await _org_read(ns, ns.org_a, ns.org_a)
    for _ in range(2):
        with pytest.raises(api_egress.Refused) as caught:
            await _org_read(ns, ns.org_a, ns.org_a)
        assert caught.value.code == "org_read_share"
    assert len(ns.wire.sent) == 1
    budget = [k for k in org_reads.data if f":{api_egress.BUDGET_NAMESPACE}:" in k]
    assert [int(org_reads.data[k]) for k in budget] == [1]
    share = [k for k in org_reads.data if f":{api_org_read.SHARE_NAMESPACE}:" in k]
    assert len(share) == 1
    # The members keep the rest of the budget.
    r = await _call(ns, f.user(org=ns.org_a), "POST", READ, body=f.read())
    assert r.status_code == 200, r.text


# ── API-4: the chat tools of org A never reach org B (acceptance 17) ─────────


async def test_a_chat_tool_of_org_a_never_reaches_a_connection_of_org_b(ns, monkeypatch) -> None:
    """API-4 (``api_connections.md`` §4.2, acceptance 17). The chat tools of a
    member of org A call the bodies of the routes in process, in the real
    tenant session, under FORCE RLS. A name that only org B holds gives the
    one "not found" text, and no request leaves. The attach lists nothing
    for org A, and the same tools read org B's row for a member of org B."""
    from types import SimpleNamespace

    from acb_auth import build_access
    from acb_common import bind_run_context, clear_run_context, get_settings
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import server_brief
    from orchestrator import _maf_mcp, api_tools
    from orchestrator._tool_injection import _inject_api_connections

    from tests.unit._maf_mcp_fakes import native_agent

    monkeypatch.setattr(get_settings(), "api_chat_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "connected_systems_orgs", "*", raising=False)
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    has = build_access(f.ADMIN_PERMS).has

    def _authz(service: str) -> bool:
        return has(f"integrations:use:{service}")

    _authz.has_permission = has  # type: ignore[attr-defined]

    async def _as(org: str, member: str) -> tuple[list[str], list[Any], str]:
        token = bind_tenant(org)
        bind_run_context(user=member, member_verified=True)
        try:
            async with tenant_engine_scope(_app_dsn(ns)):
                agent = native_agent()
                await _inject_api_connections(agent, "orchestrator", organization_id=org,
                                              is_authorized=_authz)
                find, describe, read = api_tools.build_tools(
                    api_tools.Binding(org=org, member=member, has=has))
                answers = [await find.func(connection="zoho_books"),
                           await describe.func(connection="zoho_books", op="list_invoices")]
                gate = _maf_mcp.McpPermissionGate(tools=[], member_present=True, api_tools=[
                    _maf_mcp.ApiTool(function=read, hints=dict(api_tools.READ_HINTS),
                                     ops={"zoho_books": frozenset({"list_invoices"})})])
                ctx = SimpleNamespace(function=read, result=None, arguments={
                    "connection": "zoho_books", "op": "list_invoices", "args": {}})

                async def _run() -> None:
                    ctx.result = await read.func(**ctx.arguments)

                await gate.process(ctx, _run)
                answers.append(str(ctx.result))
                names = [getattr(t, "name", "") for t in agent.default_options.get("tools") or []]
                return names, answers, server_brief.attached_block()
        finally:
            clear_run_context()
            release_tenant(token)

    names, answers, brief = await _as(ns.org_a, f.ADMIN)
    assert answers == [api_tools.NOT_FOUND_TEXT] * 3, answers
    assert not set(api_tools.TOOL_NAMES) & set(names) and "zoho_books" not in brief
    assert ns.wire.sent == []
    # The control: a member of org B reads org B's row with org B's token.
    names, answers, brief = await _as(ns.org_b, "admin-b@api3.test")
    assert set(api_tools.TOOL_NAMES) <= set(names) and "zoho_books" in brief
    assert "invoice_id" in answers[2] and api_tools.NOT_FOUND_TEXT not in answers
    (sent,) = ns.wire.sent
    assert sent.headers["Authorization"].endswith(f.S_ACCESS_B)
    assert _sent_org(sent) == [f.BOOKS_ORG_B]


# ── FLOW-1 (task 5240): the state of a connection, two orgs ────────────────
#
# ``integrations_console.md`` §3.11.3. The list and the status route read
# the rows of the real store under FORCE RLS, as the non-privileged role.

_FLOW1_PERMS = ["feature:integrations", "admin:members:read", "integrations:manage",
                "integrations:use:*"]

#: Two of the 15 Books scopes. API-10c-3 (task 5391) gave the bills scope its
#: ops, so the second scope became the banking scope. API-10c-4 (task 5392)
#: gave the banking scope its ops too, so each of the two is a scope of an op
#: now, and neither is missing (a change on purpose).
_TWO_OF_FIFTEEN = ("ZohoBooks.estimates.READ", "ZohoBooks.banking.READ")


async def _flow1_call(ns: Any, who: Any, path: str) -> httpx.Response:
    """One GET through the real list and status routers, as *who*."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import integrations_api_connect, integrations_connections

    async def _caller() -> Any:
        bind_tenant(who.organization_id)
        return who

    app = FastAPI()
    app.include_router(integrations_api_connect.router)
    app.include_router(integrations_connections.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(ns)), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
        ) as client:
            return await client.get(path)
    finally:
        release_tenant(scope)


def _api_rows(res: httpx.Response) -> list[dict[str, Any]]:
    assert res.status_code == 200, res.text
    return [r for r in res.json()["connections"] if r["provider"].startswith("api:")]


async def test_flow1_each_org_reads_the_state_of_its_own_row(ns, app_engine) -> None:  # noqa: F811
    """Org A holds 2 of the 15 scopes: ``more_access``, with each missing
    scope of an op of the template. Org B is disconnected. Neither org sees
    the row or the state of the other."""
    import dataclasses

    from acb_common.db import tenant_session
    from gateway.connections import store
    from gateway.connections.api import connect
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, dataclasses.replace(f.credential(), scopes=_TWO_OF_FIFTEEN))
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    async with tenant_engine_scope(_app_dsn(ns)), tenant_session(ns.org_b) as db:
        row_b = await store.get(db, ns.org_b, "api:zoho_books", "integrations")
        assert row_b is not None
        await store.disconnect(db, ns.org_b, row_b.id)

    admin_a = f.user(org=ns.org_a, perms=_FLOW1_PERMS)
    admin_b = f.user("admin-b@api3.test", org=ns.org_b, perms=_FLOW1_PERMS)
    (a,) = _api_rows(await _flow1_call(ns, admin_a, "/integrations/connections"))
    (b,) = _api_rows(await _flow1_call(ns, admin_b, "/integrations/connections"))
    assert a["id"] != b["id"]
    assert (a["attention"], a["reasons"]) == ("more_access", ["missing_scope"])
    assert a["status"] == "needs_reconnect", "status stays as it was (R6)"
    # API-10c-2 (task 5219) added ops of more scopes, so the count derives
    # from the template, and the estimates ops are not missing (a change on
    # purpose: FLOW-1 pinned 3 scopes and each op).
    need = connect.missing_scopes(ZOHO_BOOKS, _TWO_OF_FIFTEEN)
    assert [s["id"] for s in a["missing"]["scopes"]] == list(need)
    # API-10c-4 (task 5392): the banking ops need the banking scope, so both
    # granted scopes are scopes of an op, and 13 are missing (a change on
    # purpose: the count was the op scopes less 1).
    assert len(need) == len({connect.op_scope(ZOHO_BOOKS, op) for op in ZOHO_BOOKS.operations}) - 2
    assert [o["id"] for o in a["missing"]["operations"]] == sorted(
        op.name for op in ZOHO_BOOKS.operations
        if connect.op_scope(ZOHO_BOOKS, op) not in _TWO_OF_FIFTEEN)
    assert (b["attention"], b["reasons"]) == ("disconnected", ["disconnected"])
    assert b["missing"] == {"scopes": [], "operations": []}
    # The status route of each org reads its own row too.
    sa = (await _flow1_call(ns, admin_a, "/integrations/api/zoho_books")).json()
    sb = (await _flow1_call(ns, admin_b, "/integrations/api/zoho_books")).json()
    assert (sa["attention"], sa["missing"]) == (a["attention"], a["missing"])
    assert sb["attention"] == "disconnected"
    _no_sentinel(json.dumps([a, b, sa, sb]))


async def test_flow1_a_pending_pick_is_finishing_for_its_admin_in_its_org_only(
    ns, monkeypatch,
) -> None:
    """The pending pick of ADMIN in org A reads ``finishing`` for ADMIN in
    org A only. The same address in org B and another admin of org A read
    the state of their row. The list never reads ``finishing``."""
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections.api import connect
    from gateway.routes import integrations_api_connect as routes

    from tests.unit._mcp_oauth_fakes import FakeRawRedis

    raw = FakeRawRedis()
    monkeypatch.setattr(routes, "_redis", lambda: TenantRedis(raw))
    await _seed(ns, ns.org_a, f.credential())
    nonce = "flow1PendingNonce0001"
    record = connect.pending_record(f.ADMIN, "sealed-not-opened", [("60001", "A"), ("60002", "B")])
    await routes._keep_pending(ns.org_a, f.ADMIN, nonce, record)

    mine = (await _flow1_call(ns, f.user(org=ns.org_a, perms=_FLOW1_PERMS),
                              "/integrations/api/zoho_books")).json()
    assert (mine["attention"], mine["reasons"]) == ("finishing", ["pick_organization"])
    assert mine["connected"] is True and mine["choices"] == []
    other = (await _flow1_call(ns, f.user(f.MEMBER, org=ns.org_a, perms=_FLOW1_PERMS),
                               "/integrations/api/zoho_books")).json()
    assert other["attention"] == "none"
    same_address_b = (await _flow1_call(ns, f.user(org=ns.org_b, perms=_FLOW1_PERMS),
                                        "/integrations/api/zoho_books")).json()
    assert (same_address_b["attention"], same_address_b["connected"]) == ("none", False)
    listed = _api_rows(await _flow1_call(ns, f.user(org=ns.org_a, perms=_FLOW1_PERMS),
                                         "/integrations/connections"))
    assert [r["attention"] for r in listed] == ["none"]
    assert "finishing" not in json.dumps(listed) and "60002" not in json.dumps(listed)
