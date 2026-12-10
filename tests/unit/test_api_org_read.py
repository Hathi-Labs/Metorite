"""API-10b: the background org read with no member, hermetic (task 4275, D228).

Spec: ``project-docs/specs/api_connections.md`` §4.0, row API-10b. The entry is
``gateway/connections/api_org_read.py``. ``outbound_guard.request_https`` runs
for real. Only ``send``, the DNS lookup, the store, the credential and Redis
are fakes (``tests/unit/_api_call_fakes.py``), so no socket opens. The tokens
are sentinels.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| O1 | ``org_read`` drops the class check | ``test_a_class_b_op_is_refused_and_nothing_goes`` |
| O2 | ``org_read`` drops the flag check | ``test_the_flag_off_refuses_before_any_read`` |
| O3 | ``org_read`` trusts the *org* argument over the session | ``test_an_org_that_is_not_the_session_tenant_is_refused`` |
| O4 | ``org_read`` drops the ``ops_hash`` check | ``test_a_changed_template_is_refused`` |
| O5 | ``_spend`` skips the share counter | ``test_the_share_stops_the_org_read_and_the_members_keep_the_budget`` |
| O6 | ``_spend`` counts the connection budget before the share | ``test_the_share_stops_the_org_read_and_the_members_keep_the_budget`` |
| O7 | the log line takes the args or the error text | ``test_no_credential_reaches_the_log_or_the_error`` |
| O8 | a Redis fault lets the read go | ``test_redis_down_fails_closed`` |
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from typing import Any

import pytest

pytest.importorskip("gateway.connections.api_org_read", reason="gateway not installed")

import structlog
from gateway import outbound_guard
from gateway.connections import api_egress, api_org_read
from gateway.connections.api import call
from gateway.connections.api.template import Operation
from gateway.connections.api.zoho_books import ZOHO_BOOKS

from tests.unit import _api_call_fakes as f

READ = "/connections/api/zoho_books/read"


def _world(monkeypatch: Any, *, session_org: str = f.ORG_A) -> tuple[f.Rows, f.Wire, f.FakeRedis]:
    """The hermetic world of the route, plus the seams of the org read."""
    from acb_common.tenant_redis import TenantRedis

    rows, wire, raw = f.hermetic(monkeypatch)
    monkeypatch.setattr(api_org_read, "_redis", lambda: TenantRedis(raw))

    async def _tenant(db: Any) -> str:
        return session_org

    monkeypatch.setattr(api_org_read, "_session_org", _tenant)
    return rows, wire, raw


def _no_sentinel(*texts: str) -> None:
    for blob in texts:
        for s in f.SENTINELS:
            assert s not in blob, s


def _budget_keys(raw: f.FakeRedis, namespace: str) -> list[str]:
    return [k for k in raw.data if f":{namespace}:" in k]


# ── The read ─────────────────────────────────────────────────────────────────


async def test_a_class_a_read_goes_through_the_one_egress_seam(monkeypatch) -> None:
    _, wire, raw = _world(monkeypatch)
    with structlog.testing.capture_logs() as events:
        out = await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts",
                                          {"page": "1", "per_page": "19"})
    assert out["connection"] == "zoho_books" and out["op"] == "list_contacts"
    assert out["status"] == 200
    (sent,) = wire.sent
    assert sent.host == "www.zohoapis.in" and sent.url.startswith(f.API_HOST + "/")
    assert sent.headers["Authorization"] == f"Zoho-oauthtoken {f.S_ACCESS}"
    (line,) = [e for e in events if e.get("event") == "api.org_read"]
    assert line["org"] == f.ORG_A and line["template"] == "zoho_books"
    assert line["op"] == "list_contacts" and line["outcome"] == "ok" and line["connection"]
    assert "args" not in line and "url" not in line and "headers" not in line
    # One call of the org window, the share and the connection budget.
    assert not [k for k in raw.data if ":rate:m:" in k]
    assert len(_budget_keys(raw, api_org_read.SHARE_NAMESPACE)) == 1
    assert len(_budget_keys(raw, api_egress.BUDGET_NAMESPACE)) == 1


async def test_a_class_b_op_is_refused_and_nothing_goes(monkeypatch) -> None:
    rows, wire, raw = _world(monkeypatch)
    variant = f.with_op(ZOHO_BOOKS, Operation(
        name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
        title="Make one invoice.", always_confirm=True))
    f.use_template(monkeypatch, variant)
    rows.put(f.ORG_A, f.credential(template=variant))
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "create_invoice", {})
    assert caught.value.code == "wrong_class"
    with pytest.raises(api_egress.Refused) as unknown:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "no_such_op", {})
    assert unknown.value.code == "operation_not_found"
    assert wire.sent == [] and raw.data == {}


async def test_the_flag_off_refuses_before_any_read(monkeypatch) -> None:
    rows, wire, raw = _world(monkeypatch)
    for value in ("", f.ORG_B):
        f.flag(monkeypatch, value)
        with pytest.raises(api_egress.Refused) as caught:
            await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
        assert caught.value.code == "flag_off"
    assert rows.reads == [] and wire.sent == [] and raw.data == {}


@pytest.mark.parametrize("session_org", [f.ORG_B, ""])
async def test_an_org_that_is_not_the_session_tenant_is_refused(monkeypatch, session_org) -> None:
    rows, wire, raw = _world(monkeypatch, session_org=session_org)
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert caught.value.code == "tenant_mismatch"
    assert rows.reads == [] and wire.sent == [] and raw.data == {}


async def test_a_name_that_the_org_does_not_hold_is_not_found(monkeypatch) -> None:
    rows, wire, _ = _world(monkeypatch)
    for name in ("no_such_api", "Bad Name!"):
        with pytest.raises(api_egress.Refused) as caught:
            await api_org_read.org_read(object(), f.ORG_A, name, "list_contacts", {})
        assert caught.value.code == api_egress.NOT_FOUND
    rows.rows.clear()
    with pytest.raises(api_egress.Refused) as missing:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert missing.value.code == api_egress.NOT_FOUND
    assert wire.sent == []


async def test_a_changed_template_is_refused(monkeypatch) -> None:
    rows, wire, raw = _world(monkeypatch)
    # API-10c (D-API-10): only a change of a write asks again for Zoho Books.
    older = f.with_op(ZOHO_BOOKS, Operation(
        name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
        title="Make an invoice.", always_confirm=True))
    rows.put(f.ORG_A, f.credential(template=older))
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert caught.value.code == "operations_changed"
    assert wire.sent == [] and raw.data == {}


async def test_an_argument_outside_the_row_is_refused_and_nothing_goes(monkeypatch) -> None:
    _, wire, raw = _world(monkeypatch)
    for args in ({"evil": "1"}, {"organization_id": f.BOOKS_ORG_B}, {"per_page": "0"}):
        with pytest.raises(api_egress.Refused) as caught:
            await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", args)
        assert caught.value.code == "bad_argument"
    assert wire.sent == [] and raw.data == {}


# ── The budget share ─────────────────────────────────────────────────────────


async def test_an_org_template_stays_out_of_the_org_read(monkeypatch) -> None:
    """API-8a S3b (§2.14, OT4): ``org_read`` stays T1 only. An org template
    with a served row and the discovery flag on is still "not found", and
    the store of org templates is not read."""
    from gateway.connections import api_org_templates as aot

    rows, wire, _raw = _world(monkeypatch)
    f.discovery_flag(monkeypatch)
    templates = f.use_org_templates(monkeypatch, f.OrgTemplates())
    body = {"label": "JSONPlaceholder", "summary": "Fake posts and users for a demo.",
            "sign_in": {"kind": "none"},
            "operations": [{"name": "list_posts", "path": "/posts", "title": "List the posts."}]}
    templates.put(f.ORG_A, "jsonplaceholder", body)
    template = aot.template_from_body("jsonplaceholder", 1, f.ORG_HOST_BARE, body)
    cred = f.org_credential()
    cred.provider_meta.update({"ops_hash": f.connect.ops_hash(template), "grant": "admin"})
    rows.put(f.ORG_A, cred, provider="api:jsonplaceholder")
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "jsonplaceholder", "list_posts", {})
    assert caught.value.code == api_egress.NOT_FOUND
    assert templates.reads == [] and wire.sent == []


def test_the_share_is_a_quarter_of_the_daily_budget() -> None:
    assert api_org_read.ORG_READ_SHARE_DIVISOR == 4
    assert api_org_read.org_read_share(call.daily_budget(ZOHO_BOOKS)) == 125
    assert api_org_read.org_read_share(1) == 1
    assert api_org_read.SHARE_NAMESPACE != api_egress.BUDGET_NAMESPACE


async def test_the_share_stops_the_org_read_and_the_members_keep_the_budget(monkeypatch) -> None:
    rows, wire, raw = _world(monkeypatch)
    # per_day 8 gives a budget of 4 and a share of 1.
    small = replace(ZOHO_BOOKS, limits=replace(ZOHO_BOOKS.limits, per_day=8))
    f.use_template(monkeypatch, small)
    rows.put(f.ORG_A, f.credential(template=small))
    await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert caught.value.code == "org_read_share" and caught.value.status == 429
    assert caught.value.retry_after and caught.value.retry_after > 0
    assert len(wire.sent) == 1
    (budget,) = _budget_keys(raw, api_egress.BUDGET_NAMESPACE)
    assert int(raw.data[budget]) == 1  # the refused read spent no budget call
    # A member's chat read still has its share of the budget. API-10c-P: the
    # members never pass the budget less the reserve of the org read (3, and
    # the org read took 1), and one member spends at most half the day (2).
    # The connection counter counts first, and a refused call gives its count
    # back, so the counter stays at 3.
    for _ in range(2):
        r = await f.call(f.user(), "POST", READ, body=f.read())
        assert r.status_code == 200, r.text
    for who in (f.user(), f.user(email="admin2@api3.test")):
        r = await f.call(who, "POST", READ, body=f.read())
        assert (r.status_code, r.json()["detail"]["code"]) == (429, "daily_budget")
    assert int(raw.data[budget]) == 3
    assert len(wire.sent) == 3


@pytest.mark.parametrize("where", ["limiter", "budget"])
async def test_redis_down_fails_closed(monkeypatch, where) -> None:
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import mcp_tools

    _, wire, _ = _world(monkeypatch)
    down = f.FakeRedis(down=True)
    target = mcp_tools if where == "limiter" else api_org_read
    monkeypatch.setattr(target, "_redis", lambda: TenantRedis(down))
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert caught.value.code == {"limiter": "limiter_unavailable",
                                 "budget": "budget_unavailable"}[where]
    assert wire.sent == []


# ── The credential ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("fault", ["status", "transport", "refused", "echo"])
async def test_no_credential_reaches_the_log_or_the_error(
        monkeypatch, fault, caplog: pytest.LogCaptureFixture) -> None:
    import httpx

    _, wire, _ = _world(monkeypatch)
    wire.answer = {
        "status": outbound_guard.Answer(status_code=401, body=json.dumps({
            "code": 57, "message": f"bad token Zoho-oauthtoken {f.S_ACCESS}"}).encode()),
        "transport": httpx.ConnectError(f"failed with {f.S_ACCESS} and {f.S_REFRESH}"),
        "refused": outbound_guard.OutboundRefused("www.zohoapis.in", f"odd {f.S_ACCESS}"),
        "echo": outbound_guard.Answer(status_code=200, body=json.dumps({
            "code": 0, "contacts": [{"note": f"token {f.S_ACCESS}",
                                     "other": f.S_REFRESH}]}).encode()),
    }[fault]
    caplog.set_level(logging.DEBUG)
    shown = ""
    with structlog.testing.capture_logs() as events:
        try:
            out = await api_org_read.org_read(object(), f.ORG_A, "zoho_books",
                                              "list_contacts", {})
            shown = json.dumps(out)
        except api_egress.Refused as exc:
            shown = json.dumps({"code": exc.code, **exc.extra}) + str(exc) + repr(exc.args)
    if fault == "echo":
        assert "[removed]" in shown
    _no_sentinel(shown, json.dumps(events, default=str),
                 "\n".join(rec.getMessage() for rec in caplog.records))
    (line,) = [e for e in events if e.get("event") == "api.org_read"]
    assert line["outcome"] == {"status": "upstream_error", "transport": "transport_error",
                               "refused": "refused", "echo": "ok"}[fault]


#: The ONE caller of ``org_read`` under ``apps/`` (KG-20). A new caller is a
#: new background read of an outside API, and it needs its own review.
ORG_READ_CALLERS = ["apps/services/gateway/gateway/kb_entities/graph_connections.py"]


def _org_read_users(source: str) -> bool:
    """True when *source* reaches ``org_read`` in any form: a call, a bare
    reference (``f = api_org_read.org_read``), a name ``org_read``, or an
    import of the module or of the name. Pure."""
    import ast

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr == "org_read":
            return True
        if isinstance(node, ast.Name) and node.id == "org_read":
            return True
        if isinstance(node, ast.ImportFrom):
            if (node.module or "").endswith("api_org_read"):
                return True
            if any(a.name in ("api_org_read", "org_read") for a in node.names):
                return True
        if isinstance(node, ast.Import) and any(
                a.name.endswith("api_org_read") for a in node.names):
            return True
    return False


def test_the_caller_fence_sees_every_form() -> None:
    """The planted cases: each form of a use is seen, and a near name is not."""
    for planted in ("x = api_org_read.org_read(db, o, n, op)\n",
                    "f = api_org_read.org_read\n",
                    "from gateway.connections.api_org_read import org_read\n",
                    "from gateway.connections import api_org_read\n",
                    "import gateway.connections.api_org_read\n",
                    "g = org_read\n"):
        assert _org_read_users(planted), planted
    assert not _org_read_users("mcp_tools.org_read_run(x)\n")


def test_nothing_calls_org_read_yet() -> None:
    """API-10b shipped no caller. KG-20 adds the first and only one: the
    Books customer pass of the graph. Every other path stays free of it."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "apps"
    callers = []
    for path in root.rglob("*.py"):
        if path.name == "api_org_read.py":
            continue
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "org_read" in source and _org_read_users(source):
            callers.append(path.relative_to(root.parent).as_posix())
    assert sorted(set(callers)) == ORG_READ_CALLERS


# ── API-10c-P fix round 2: the org window of the API namespace ──────────────


async def test_the_org_read_takes_the_org_window_of_300(monkeypatch) -> None:
    """Fix round 2 (verify N17): the org read spends from the org key of the
    namespace ``api-call``, whose cap is 300 (owner task 5428). With 60 calls
    of the minute gone, the cap of the Studio (60) would refuse it."""
    from acb_common import tenant_redis
    from gateway.connections import mcp_tools

    _, wire, raw = _world(monkeypatch)
    with tenant_redis.organization_scope(f.ORG_A):
        for _ in range(mcp_tools.ORG_CALLS_PER_WINDOW):
            await mcp_tools._spend_org(f.ORG_A, namespace=api_egress.API_NAMESPACE,
                                       org_cap=api_egress.API_ORG_CALLS_PER_MINUTE)
    await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert len(wire.sent) == 1
    (org_key,) = [k for k in raw.data if f":{api_egress.API_NAMESPACE}:rate:org:" in k]
    assert int(raw.data[org_key]) == mcp_tools.ORG_CALLS_PER_WINDOW + 1
    assert api_egress.API_ORG_CALLS_PER_MINUTE == 300


async def test_refused_member_calls_never_shrink_the_reserve_of_the_org_read(
        monkeypatch) -> None:
    """Fix round 2 (P2): a refused call gives its count back. Members who
    hit the cap many times leave the connection counter at the cap of the
    members, so the org read keeps its quarter of the day."""
    rows, wire, raw = _world(monkeypatch)
    small = replace(ZOHO_BOOKS, limits=replace(ZOHO_BOOKS.limits, per_day=16))
    f.use_template(monkeypatch, small)
    rows.put(f.ORG_A, f.credential(template=small))
    # A budget of 8: the members take 6, one member 4, the org read keeps 2.
    assert (api_egress.members_budget(small), api_egress.member_budget(small)) == (6, 4)
    for member in ("one@api3.test", "two@api3.test"):
        for _ in range(9):  # 4 or 2 go, the rest are refused
            await f.call(f.user(email=member), "POST", READ, body=f.read())
    (budget,) = _budget_keys(raw, api_egress.BUDGET_NAMESPACE)
    assert int(raw.data[budget]) == 6 == len(wire.sent)
    members = [int(v) for k, v in raw.data.items()
               if f":{api_egress.MEMBER_BUDGET_NAMESPACE}:" in k]
    assert sorted(members) == [2, 4]  # the refused calls gave their counts back
    for _ in range(2):  # the reserve of the org read is whole
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert int(raw.data[budget]) == 8 and len(wire.sent) == 8
