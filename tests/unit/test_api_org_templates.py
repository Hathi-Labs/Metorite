"""API-8a S3b (task 4833): the org template store, the loader and the connect
route, hermetic.

Spec: ``project-docs/specs/api_connections.md`` §2.14. The loader and the
pure connect plan are ``gateway/connections/api_org_templates.py``. The route
is ``POST /integrations/api/org/connect`` in
``gateway/routes/integrations_api_connect.py``. The call routes are
``gateway/routes/api_connections.py``.

Only the row stores, Redis and the wire are fakes (``_api_call_fakes``). So
``outbound_guard.request_https`` and ``check_mcp_url`` run for real, and no
socket opens. The R8 half (OT10, OT11, OT25, the real SQL) is
``test_api_org_templates_r8.py``.

Each test names the OT row of §2.14, or the criterion of the S3a review (C1
to C6), that it holds.

Mutation table. Each mutation was made by hand on 2026-12-02, and the named
test failed.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``load`` reads the store before the T1 check | ``test_ot2_a_t1_id_answers_the_t1_object_and_reads_no_row`` |
| M2 | ``load`` skips the flag check | ``test_ot24_the_flag_off_reads_no_org_row`` |
| M3 | ``from_stored`` skips the ``body_hash`` check | ``test_c1_a_stored_body_with_a_changed_header_does_not_load`` |
| M4 | ``template_from_body`` lets in any body key | ``test_ot23_a_body_key_outside_the_draft_shape_fails_the_load`` |
| M5 | the route skips ``check_mcp_url`` | ``test_ot8_a_private_address_writes_no_row_and_sends_nothing`` |
| M6 | the route spends the limiter after the test read | ``test_c6_the_limiter_spends_before_the_test_read`` |
| M7 | ``_key`` lets ``none`` take a key | ``test_ot29_a_none_connect_with_a_key_is_refused`` |
| M8 | ``_key`` lets a ``key_header`` reconnect go with no key | ``test_ot21_a_reconnect_with_no_key_sends_nothing`` |
| M9 | the route drops ``require_api_discovery`` | ``test_ot14_either_flag_off_is_404_before_the_permission`` |
| M10 | ``closed_list`` lists the org ids with the flag off | ``test_ot24_the_flag_off_reads_no_org_row`` |
| M17 | ``_source_url`` takes any scheme case or a space (review P2-1) | ``test_p2_1_a_source_url_off_the_check_is_refused_before_anything_goes`` |
| M18 | the connect or the disconnect skips the org lock, or takes it second (review P2-2) | ``test_p2_2_the_org_lock_comes_before_the_provider_lock`` |
| M19 | the size rule drops ``stored_size`` (review P2-1) | ``test_p2_1_the_size_rule_uses_the_stored_size`` |
| M20 | ``plain_https_url`` drops the test of ``\\?#@`` and the tests of the netloc, the query and the fragment (S3c, task 4876) | ``test_s3c_a_source_url_with_a_user_name_a_port_a_query_or_a_fragment_is_400`` |
| M21 | ``chat_connections`` reads the connection row or the template row of each name again (S3c, task 4876) | ``test_s3c_the_chat_list_reads_in_a_constant_number_of_queries`` |
| M22 | ``load_many`` reads an org row with the flag off, or keeps a row with a bad ``ops_hash`` | ``test_s3c_load_many_gives_the_none_of_load`` |
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import structlog

pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections import api_org_templates as aot
from gateway.connections import store
from gateway.connections.api import connect
from gateway.connections.api.template import TemplateError
from gateway.routes import api_connections as routes

from tests.unit import _api_call_fakes as f

TID = "jsonplaceholder"
READ = f"/connections/api/{TID}/read"


def _admin(org: str = f.ORG_A) -> Any:
    return f.user(org=org, perms=f.CONNECT_PERMS)


def _body(kind: str = "none", **sign_in: Any) -> dict[str, Any]:
    """The stored body of the default draft, with all its ops."""
    draft = f.org_draft(kind, **sign_in)
    return {"label": draft["label"], "summary": draft["summary"], "sign_in": draft["sign_in"],
            "operations": draft["operations"]}


def _connected(world: f.OrgWorld, kind: str = "none", key: str = "",
               org: str = f.ORG_A) -> None:
    """A template row and a connection row of org A, as the route writes them."""
    world.templates.put(org, TID, _body(kind))
    template = aot.template_from_body(TID, 1, f.ORG_HOST_BARE, _body(kind))
    cred = f.org_credential(key)
    cred.provider_meta.update({connect.META_OPS_HASH: connect.ops_hash(template),
                               connect.META_GRANT: connect.GRANT_ADMIN,
                               connect.META_TEMPLATE_VERSION: "1"})
    world.rows.put(org, cred, provider=f"api:{TID}")


def _no_value(response: Any, *values: str) -> None:
    for value in values:
        assert value not in response.text, value


# ── The loader ───────────────────────────────────────────────────────────────


async def test_ot2_a_t1_id_answers_the_t1_object_and_reads_no_row(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    # An org row of a T1 id (written before the T1 template existed).
    world.templates.put(f.ORG_A, "zoho_books", _body())
    loaded = await aot.load(object(), f.ORG_A, "zoho_books")
    assert loaded is api_templates.TEMPLATES["zoho_books"]
    assert api_templates.is_first_party(loaded)
    assert world.templates.reads == []
    assert "zoho_books" not in await aot.org_ids(object(), f.ORG_A)


async def test_the_loader_builds_the_template_from_the_columns(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    world.templates.put(f.ORG_A, TID, _body(), version=3)
    loaded = await aot.load(object(), f.ORG_A, TID)
    assert loaded is not None and loaded.id == TID and loaded.version == 3
    assert loaded.hosts == (("main", f.ORG_HOST),) and loaded.context == ()
    # OT23: the limits come from the code, never from the body.
    assert loaded.limits == aot.ORG_TEMPLATE_LIMITS
    assert loaded.limits.per_minute == 60 and loaded.limits.per_day is None
    # The ops are the presets of the code (C3), and the template is not T1.
    assert loaded.operations == f.org_template().operations
    assert not api_templates.is_first_party(loaded)
    assert connect.ops_hash(loaded) == connect.ops_hash(f.org_template())


@pytest.mark.parametrize("change", [
    {"label": "See https://evil.test for more"},
    {"summary": "x" * 201},
    {"label": "Posts​"},
    {"label": "Posts\x07"},
    {"sign_in": {"kind": "basic"}},
    {"sign_in": {"kind": "key_header", "header": "Host"}},
    {"sign_in": {"kind": "none", "header": "Authorization"}},
], ids=["url", "long", "hidden", "control", "basic", "host_header", "none_with_header"])
async def test_ot3_a_row_that_fails_a_rule_loads_as_none_and_logs_the_id_only(
        monkeypatch, change) -> None:
    world = f.org_world(monkeypatch)
    body = {**_body(), **change}
    world.templates.rows[(f.ORG_A, TID)] = aot.Stored(
        template_id=TID, version=1, body=body, ops_hash="sha256:x", body_hash="sha256:y",
        host=f.ORG_HOST_BARE)
    with structlog.testing.capture_logs() as events:
        assert await aot.load(object(), f.ORG_A, TID) is None
    (line,) = [e for e in events if e.get("event") == "api.template_invalid"]
    assert set(line) <= {"event", "template", "log_level"} and line["template"] == TID


@pytest.mark.parametrize("extra", [
    {"limits": {"per_minute": 6000}},
    {"version": 9},
    {"id": "zoho_books"},
    {"hosts": [["main", "https://evil.test"]]},
], ids=["limits", "version", "id", "hosts"])
async def test_ot23_a_body_key_outside_the_draft_shape_fails_the_load(monkeypatch, extra) -> None:
    world = f.org_world(monkeypatch)
    body = {**_body(), **extra}
    world.templates.rows[(f.ORG_A, TID)] = aot.Stored(
        template_id=TID, version=1, body=body, ops_hash=connect.ops_hash(f.org_template()),
        body_hash=aot.body_hash(TID, f.ORG_HOST_BARE, body), host=f.ORG_HOST_BARE)
    assert await aot.load(object(), f.ORG_A, TID) is None


@pytest.mark.parametrize("op_change", [
    {"answer_cap": 10},
    {"paging": {"page_key": "page", "size_key": "limit", "size": 10}},
    {"secret_fields": ["email"]},
    {"method": "POST"},
    {"query_keys": {"user_id": "[0-9]{1,9}"}},
    {"path_keys": {"post_id": "[A-Za-z]{1,9}"}},
], ids=["answer_cap", "paging", "secret_fields", "method", "query_pattern", "path_pattern"])
async def test_c3_an_op_with_a_pattern_or_an_extra_key_fails_the_load(monkeypatch, op_change) -> None:
    world = f.org_world(monkeypatch)
    body = _body()
    plain = dict(body["operations"][1 if "path_keys" in op_change else 0])
    # The hashes of the op with no change, so only the shape rule can refuse.
    clean = {**body, "operations": [plain]}
    ops_hash = connect.ops_hash(aot.template_from_body(TID, 1, f.ORG_HOST_BARE, clean))
    body["operations"] = [{**plain, **op_change}]
    world.templates.rows[(f.ORG_A, TID)] = aot.Stored(
        template_id=TID, version=1, body=body, ops_hash=ops_hash,
        body_hash=aot.body_hash(TID, f.ORG_HOST_BARE, body), host=f.ORG_HOST_BARE)
    assert await aot.load(object(), f.ORG_A, TID) is None
    # The same row with no change loads, so the change alone refuses it.
    world.templates.rows[(f.ORG_A, TID)] = aot.Stored(
        template_id=TID, version=1, body=clean, ops_hash=ops_hash,
        body_hash=aot.body_hash(TID, f.ORG_HOST_BARE, clean), host=f.ORG_HOST_BARE)
    assert await aot.load(object(), f.ORG_A, TID) is not None


async def test_ot24_an_ops_hash_that_differs_from_the_column_loads_as_none(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    world.templates.put(f.ORG_A, TID, _body(), ops_hash="sha256:" + "0" * 64)
    assert await aot.load(object(), f.ORG_A, TID) is None


async def test_c1_a_stored_body_with_a_changed_header_does_not_load(monkeypatch) -> None:
    """C1 and OT29: ``ops_hash`` does not cover the sign-in. A body whose
    header another writer changed keeps the ops hash, and still loads as
    nothing, because ``body_hash`` covers it."""
    world = f.org_world(monkeypatch)
    world.templates.put(f.ORG_A, TID, _body("key_header"))
    assert await aot.load(object(), f.ORG_A, TID) is not None
    stored = world.templates.rows[(f.ORG_A, TID)]
    changed = json.loads(json.dumps(stored.body))
    changed["sign_in"]["header"] = "X-API-Key"
    template = aot.template_from_body(TID, 1, f.ORG_HOST_BARE, changed)
    assert connect.ops_hash(template) == stored.ops_hash, "ops_hash cannot see the header"
    world.templates.rows[(f.ORG_A, TID)] = aot.Stored(
        template_id=TID, version=1, body=changed, ops_hash=stored.ops_hash,
        body_hash=stored.body_hash, host=f.ORG_HOST_BARE)
    assert await aot.load(object(), f.ORG_A, TID) is None
    # A changed host column fails the same way.
    world.templates.rows[(f.ORG_A, TID)] = aot.Stored(
        template_id=TID, version=1, body=stored.body, ops_hash=stored.ops_hash,
        body_hash=stored.body_hash, host="api.evil.test")
    assert await aot.load(object(), f.ORG_A, TID) is None


async def test_ot24_the_flag_off_reads_no_org_row(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    world.templates.put(f.ORG_A, TID, _body())
    assert await aot.load(object(), f.ORG_A, TID) is not None
    world.templates.reads.clear()
    for value in ("", f.ORG_B):
        f.discovery_flag(monkeypatch, value)
        assert await aot.load(object(), f.ORG_A, TID) is None
        assert await aot.org_ids(object(), f.ORG_A) == []
    assert world.templates.reads == []


async def test_ot4_closed_list_follows_the_flag(monkeypatch) -> None:
    from gateway.connections import store
    from gateway.routes.admin import integration_access

    world = f.org_world(monkeypatch)

    async def _no_mcp(db: Any, org: str, prefix: str, app: str) -> list[Any]:
        return []

    monkeypatch.setattr(store, "list_by_prefix", _no_mcp)
    world.templates.put(f.ORG_A, TID, _body())
    on = await integration_access.closed_list(object(), f.ORG_A)
    assert on == {"api-zoho_books": "api", "api-salesforce": "api", "api-jsonplaceholder": "api"}
    f.discovery_flag(monkeypatch, "")
    world.templates.reads.clear()
    off = await integration_access.closed_list(object(), f.ORG_A)
    assert off == {"api-zoho_books": "api", "api-salesforce": "api"}
    assert world.templates.reads == []


# ── The call sites (OT4, OT13) ───────────────────────────────────────────────


async def test_ot4_the_read_route_and_the_chat_list_read_the_loader(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    _connected(world)
    r = await f.call(f.user(), "POST", READ, body={"op": "list_posts", "args": {"limit": "1"}})
    assert r.status_code == 200, r.text
    (sent,) = world.wire.sent
    assert sent.host == f.ORG_HOST_BARE and sent.url == f"{f.ORG_HOST}/posts?limit=1"
    assert "Authorization" not in sent.headers
    listed = await routes.chat_connections(f.user())
    names = {c.name: c for c in listed}
    assert TID in names and names[TID].usable and not names[TID].first_party
    assert names[TID].ops == ("list_posts", "get_post")
    # The flag off: the same row is the one 404, and the chat lists it no more.
    f.discovery_flag(monkeypatch, "")
    off = await f.call(f.user(), "POST", READ, body={"op": "list_posts", "args": {}})
    assert off.status_code == 404 and off.json()["detail"] == routes.NOT_FOUND
    assert TID not in {c.name for c in await routes.chat_connections(f.user())}
    assert len(world.wire.sent) == 1


async def test_ot4_the_key_header_read_sends_the_sealed_key(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    _connected(world, "key_header", f.S_KEY)
    r = await f.call(f.user(), "POST", READ, body={"op": "list_posts", "args": {}})
    assert r.status_code == 200, r.text
    (sent,) = world.wire.sent
    assert sent.headers["Authorization"] == f"Bearer {f.S_KEY}"
    assert f.S_KEY not in r.text


# ── The connect route ────────────────────────────────────────────────────────


async def test_a_connect_writes_the_template_row_and_the_connection_row(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body())
    assert r.status_code == 200, r.text
    out = r.json()
    assert out == {"connected": True, "provider": f"api:{TID}", "template_id": TID,
                   "version": 1, "host": f.ORG_HOST_BARE, "sign_in": "none",
                   "grant": "admin", "operations": ["list_posts", "get_post"]}
    stored = world.templates.rows[(f.ORG_A, TID)]
    loaded = await aot.load(object(), f.ORG_A, TID)
    assert loaded is not None
    # OT9: the row and provider_meta hold the same ops_hash.
    (_, cred, status) = world.rows.rows[(f.ORG_A, f"api:{TID}")]
    assert status == "connected" and cred.access_token == ""
    assert cred.provider_meta == {
        "api_domain": f.ORG_HOST, "template_version": "1",
        "ops_hash": stored.ops_hash, "grant": "admin"}
    assert stored.ops_hash == connect.ops_hash(loaded)
    # The lock of the connect, then the save, in one session.
    assert any("pg_advisory_xact_lock" in s for s in world.statements)
    # The one test read went to the host, with no sign-in header.
    (sent,) = world.wire.sent
    assert sent.url == f"{f.ORG_HOST}/posts" and "Authorization" not in sent.headers
    # A reconnect gives version 2.
    again = await f.call_connect(_admin(), f.connect_body())
    assert again.json()["version"] == 2


async def test_ot9_only_the_approved_ops_reach_the_store(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(approved=["list_posts"]))
    assert r.status_code == 200, r.text
    stored = world.templates.rows[(f.ORG_A, TID)]
    assert [op["name"] for op in stored.body["operations"]] == ["list_posts"]
    assert "get_post" not in json.dumps(stored.body)
    (_, cred, _) = world.rows.rows[(f.ORG_A, f"api:{TID}")]
    assert cred.provider_meta["ops_hash"] == stored.ops_hash
    assert r.json()["operations"] == ["list_posts"]


@pytest.mark.parametrize(("service_id", "status", "code"), [
    ("Zoho Books", 409, "id_reserved"),
    ("salesforce", 409, "id_reserved"),
    ("123api", 400, "bad_id"),
    ("_api", 400, "bad_id"),
    ("", 400, "bad_id"),
])
async def test_ot7_a_t1_id_is_reserved_and_an_id_off_the_pattern_is_400(
        monkeypatch, service_id, status, code) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft(service_id=service_id)))
    assert r.status_code == status and r.json()["detail"]["code"] == code, r.text
    assert world.wire.sent == [] and world.templates.rows == {} and world.rows.rows == {}


def test_the_id_rule() -> None:
    assert aot.template_id_of("JSON Placeholder v2!") == "json_placeholder_v2_"
    assert aot.template_id_of("A" * 40) == "a" * 32
    assert aot.template_id_of("9lives") is None


@pytest.mark.parametrize(("host", "confirmed", "code"), [
    (f.ORG_HOST_BARE, "other.example.com", "host_not_confirmed"),
    (f.ORG_HOST_BARE, None, "host_not_confirmed"),
    ("93.184.216.34", "93.184.216.34", "bad_host"),
    ("api.example.com:8443", "api.example.com:8443", "bad_host"),
    ("http://api.example.com", "http://api.example.com", "bad_host"),
    ("api.corp", "api.corp", "bad_host"),
    ("xn--80ak6aa92e.com", "xn--80ak6aa92e.com", "bad_host"),
    ("API.EXAMPLE.COM", "API.EXAMPLE.COM", "bad_host"),
])
async def test_ot8_a_host_off_the_rule_writes_no_row(monkeypatch, host, confirmed, code) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft(host=host),
                                                      confirmed_host=confirmed))
    assert r.status_code == 400 and r.json()["detail"] == {"code": code}, r.text
    _no_value(r, "8443", "93.184", "corp")
    assert world.wire.sent == [] and world.templates.rows == {} and world.rows.rows == {}


async def test_ot8_a_private_address_writes_no_row_and_sends_nothing(monkeypatch) -> None:
    """C4: the route runs ``check_mcp_url`` at the save. A host whose name
    resolves to a private address gets 400, and the limiter does not spend."""
    world = f.org_world(monkeypatch)
    monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: ["10.0.0.7"])
    r = await f.call_connect(_admin(), f.connect_body())
    assert r.status_code == 400 and r.json()["detail"] == {"code": "untrusted_host"}, r.text
    assert world.wire.sent == [] and world.templates.rows == {} and world.rows.rows == {}
    assert world.redis.data == {}


async def test_c4_the_route_checks_the_origin_before_the_test_read(monkeypatch) -> None:
    from gateway.connections import api_egress

    world = f.org_world(monkeypatch)
    order: list[str] = []
    real_check, real_read = outbound_guard.check_mcp_url, api_egress.test_read

    async def _check(url: str) -> Any:
        order.append(f"check {url}")
        return await real_check(url)

    async def _read(*args: Any, **kw: Any) -> bool:
        order.append("test_read")
        return await real_read(*args, **kw)

    monkeypatch.setattr(outbound_guard, "check_mcp_url", _check)
    monkeypatch.setattr(api_egress, "test_read", _read)
    assert (await f.call_connect(_admin(), f.connect_body())).status_code == 200
    assert order[:2] == [f"check {f.ORG_HOST}", "test_read"]
    assert len(world.wire.sent) == 1


async def test_ot29_a_none_connect_with_a_key_is_refused(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    for key in (f.S_KEY, "", "x"):
        r = await f.call_connect(_admin(), f.connect_body(key=key))
        assert r.status_code == 400 and r.json()["detail"] == {"code": "key_not_allowed"}
        _no_value(r, f.S_KEY)
    assert world.wire.sent == [] and world.templates.rows == {} and world.redis.data == {}


@pytest.mark.parametrize(("key", "code"), [
    ("short", "bad_key"),
    ("has a space in it", "bad_key"),
    ("line\nbreak-key-0001", "bad_key"),
    ("k" * 513, "bad_key"),
    (12345678, "bad_key"),
])
async def test_c6_the_key_passes_client_text_ok_before_the_test_read(monkeypatch, key, code) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft("key_header"), key=key))
    assert r.status_code == 400 and r.json()["detail"] == {"code": code}, r.text
    assert world.wire.sent == [] and world.redis.data == {}


async def test_ot21_a_reconnect_with_no_key_sends_nothing(monkeypatch) -> None:
    """OT21 and C1: each ``key_header`` connect carries a new key, and runs
    the test read again. A new host never gets the old sealed key."""
    world = f.org_world(monkeypatch)
    first = await f.call_connect(_admin(), f.connect_body(f.org_draft("key_header"), key=f.S_KEY))
    assert first.status_code == 200, first.text
    world.wire.sent.clear()
    moved = f.org_draft("key_header", host="api.example.com")
    for body in (f.connect_body(f.org_draft("key_header")), f.connect_body(moved)):
        r = await f.call_connect(_admin(), body)
        assert r.status_code == 400 and r.json()["detail"] == {"code": "key_required"}, r.text
    assert world.wire.sent == []
    new_key = "SENTINEL-API8A-NEW-KEY-0b77"
    r = await f.call_connect(_admin(), f.connect_body(moved, key=new_key))
    assert r.status_code == 200, r.text
    (sent,) = world.wire.sent
    assert sent.host == "api.example.com" and sent.headers["Authorization"] == f"Bearer {new_key}"
    assert all(f.S_KEY not in json.dumps(s.headers) for s in world.wire.sent)
    (_, cred, _) = world.rows.rows[(f.ORG_A, f"api:{TID}")]
    assert cred.access_token == new_key and cred.provider_meta["api_domain"] == "https://api.example.com"


async def test_c6_the_limiter_spends_before_the_test_read(monkeypatch) -> None:
    from gateway.connections import mcp_tools

    world = f.org_world(monkeypatch)
    seen: list[int] = []
    real = world.wire.send

    async def _send(*args: Any, **kw: Any) -> Any:
        seen.append(len([k for k in world.redis.data if ":rate:" in k]))
        return await real(*args, **kw)

    monkeypatch.setattr(outbound_guard, "send", _send)
    assert (await f.call_connect(_admin(), f.connect_body())).status_code == 200
    assert seen and seen[0] >= 1, "the limiter spends before the request goes"

    async def _limited(org: str, member: str, *, namespace: str, member_cap: int,
                       org_cap: int) -> None:
        # API-10c-P: the API namespace passes its own limits (task 5428).
        assert namespace == "api-call" and (member_cap, org_cap) == (60, 300)
        raise mcp_tools.LiveLimited(30)

    monkeypatch.setattr(mcp_tools, "_spend", _limited)
    world.wire.sent.clear()
    r = await f.call_connect(_admin(), f.connect_body())
    assert r.status_code == 429 and r.headers["Retry-After"] == "30"
    assert world.wire.sent == []


async def test_c6_a_failed_test_read_answers_the_code_and_the_status_only(monkeypatch) -> None:
    secret = "SENTINEL-UPSTREAM-BODY-91aa"
    world = f.org_world(monkeypatch, wire=f.Wire(answer=outbound_guard.Answer(
        status_code=500, body=json.dumps({"message": f"bad {secret}"}).encode())))
    with structlog.testing.capture_logs() as events:
        r = await f.call_connect(_admin(), f.connect_body())
    assert r.status_code == 502 and r.json()["detail"] == {"code": "test_read_failed", "status": 500}
    assert world.templates.rows == {} and world.rows.rows == {}
    assert secret not in json.dumps(events, default=str)
    (line,) = [e for e in events if e.get("event") == "api.org_connect_test_read_failed"]
    assert set(line) <= {"event", "status", "log_level"}


async def test_ot22_each_cap_refuses_with_a_code_and_no_value(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    planted = "PLANTED-VALUE-77c1"
    big = f.connect_body(f.org_draft(summary=planted + "x" * (aot.MAX_BODY_BYTES)))
    cases: list[tuple[Any, int, str]] = [
        (big, 413, "body_too_large"),
        (f.connect_body(f.org_draft(operations=[
            {"name": f"op_{i}", "path": "/posts", "title": "List the posts."}
            for i in range(51)]), approved=["op_0"], test_op="op_0"), 400, "too_many_ops"),
        (f.connect_body(f.org_draft(operations=[
            {"name": "list_posts", "path": "/posts", "title": "List the posts.",
             "query_keys": {f"k{i}": "number" for i in range(11)}}]),
            approved=["list_posts"]), 400, "too_many_query_keys"),
        (f.connect_body(f.org_draft(label=planted + "x" * 200)), 400, "bad_text"),
        (f.connect_body(f.org_draft(label=planted + "​")), 400, "bad_text"),
        (f.connect_body(f.org_draft(label=planted + "\x00")), 400, "bad_text"),
        (f.connect_body(f.org_draft(source_url="http://" + planted)), 400, "bad_source_url"),
        (f.connect_body(f.org_draft(source_url="https://a.example/" + "x" * 500)), 400,
         "bad_source_url"),
    ]
    for body, status, code in cases:
        r = await f.call_connect(_admin(), body)
        assert r.status_code == status, (code, r.text[:200])
        assert r.json()["detail"]["code"] == code, r.text[:200]
        _no_value(r, planted)
    assert world.wire.sent == [] and world.templates.rows == {}


async def test_ot22_the_org_holds_at_most_25_templates(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    for i in range(aot.MAX_ORG_TEMPLATES):
        world.templates.put(f.ORG_A, f"api_{i}", _body())
    r = await f.call_connect(_admin(), f.connect_body())
    assert r.status_code == 409 and r.json()["detail"] == {"code": "too_many_templates"}
    assert world.wire.sent == [] and world.redis.data == {}
    # An id that the org holds already may connect again.
    world.templates.put(f.ORG_A, TID, _body())
    world.templates.rows.pop((f.ORG_A, "api_0"))
    assert (await f.call_connect(_admin(), f.connect_body())).status_code == 200


@pytest.mark.parametrize(("change", "code"), [
    ({"approved": []}, "bad_approved"),
    ({"approved": ["list_posts", "no_such_op"]}, "bad_approved"),
    ({"approved": ["list_posts", "list_posts"]}, "bad_approved"),
    ({"test_op": "get_post"}, "bad_test_op"),
    ({"test_op": "no_such_op"}, "bad_test_op"),
])
async def test_the_approved_list_and_the_test_op(monkeypatch, change, code) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), {**f.connect_body(), **change})
    assert r.status_code == 400 and r.json()["detail"] == {"code": code}, r.text
    assert world.wire.sent == []


@pytest.mark.parametrize("content", [b"", b"not json", b"[]", b'{"draft": {}}',
                                     json.dumps({**f.connect_body(), "org": f.ORG_B}).encode()])
async def test_a_bad_body_is_422_and_names_no_value(monkeypatch, content) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), content=content)
    assert r.status_code == 422 and r.json()["detail"]["code"] in ("bad_body", "bad_draft"), r.text
    _no_value(r, f.ORG_B)
    assert world.wire.sent == []


@pytest.mark.parametrize("draft_change", [
    {"limits": {"per_minute": 6000}},
    {"sign_in": {"kind": "none", "client": "zoho"}},
    {"operations": [{"name": "list_posts", "path": "/posts", "title": "List the posts.",
                     "method": "DELETE"}]},
], ids=["draft_limits", "client", "method"])
async def test_a_draft_key_outside_the_wire_shape_is_refused(monkeypatch, draft_change) -> None:
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft(**draft_change),
                                                      approved=["list_posts"]))
    assert r.status_code == 422 and r.json()["detail"] == {"code": "bad_draft"}, r.text
    assert world.wire.sent == []


async def test_a_pattern_in_place_of_a_preset_is_bad_template(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    ops = [{"name": "list_posts", "path": "/posts", "title": "List the posts.",
            "query_keys": {"user_id": "[0-9]{1,9}"}}]
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft(operations=ops),
                                                      approved=["list_posts"]))
    assert r.status_code == 400 and r.json()["detail"] == {"code": "bad_template", "rule": "preset"}
    assert world.wire.sent == []


async def test_ot14_either_flag_off_is_404_before_the_permission(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    member = f.user(org=f.ORG_A, perms=["feature:integrations", "integrations:use:*"])
    for connections, discovery in (("", "*"), ("*", ""), (f.ORG_B, f.ORG_A), (f.ORG_A, f.ORG_B)):
        f.flag(monkeypatch, connections)
        f.discovery_flag(monkeypatch, discovery)
        for who in (member, _admin()):
            for content in (b"not json", json.dumps(f.connect_body()).encode()):
                r = await f.call_connect(who, content=content)
                assert r.status_code == 404 and r.json()["detail"] == "Not Found", r.text
    f.flag(monkeypatch, "*")
    f.discovery_flag(monkeypatch, "*")
    refused = await f.call_connect(member, f.connect_body())
    assert refused.status_code == 403
    assert world.wire.sent == [] and world.templates.rows == {}


async def test_ot12_no_answer_or_log_holds_the_key(monkeypatch) -> None:
    world = f.org_world(monkeypatch)
    with structlog.testing.capture_logs() as events:
        r = await f.call_connect(_admin(), f.connect_body(f.org_draft("key_header"), key=f.S_KEY))
        read = await f.call(f.user(), "POST", READ, body={"op": "list_posts", "args": {}})
    assert r.status_code == 200 and read.status_code == 200, (r.text, read.text)
    for blob in (r.text, read.text, json.dumps(events, default=str)):
        assert f.S_KEY not in blob
    stored = world.templates.rows[(f.ORG_A, TID)]
    assert f.S_KEY not in json.dumps(stored.body) and f.S_KEY not in stored.host
    (_, cred, _) = world.rows.rows[(f.ORG_A, f"api:{TID}")]
    assert f.S_KEY not in json.dumps(cred.provider_meta)
    assert set(cred.provider_meta) <= set(connect.PUBLIC_META_KEYS)


async def test_the_disconnect_drops_the_template_row_and_the_key(monkeypatch) -> None:
    from gateway.routes import integrations_api_connect as connect_routes

    world = f.org_world(monkeypatch)
    assert (await f.call_connect(_admin(), f.connect_body(f.org_draft("key_header"),
                                                          key=f.S_KEY))).status_code == 200
    world.statements.clear()
    after = await connect_routes.disconnect_org_template(f.ORG_A, f"api:{TID}")
    assert after is not None and after.status == "disconnected"
    assert (f.ORG_A, TID) not in world.templates.rows
    assert world.templates.deleted == [(f.ORG_A, TID)]
    assert any("pg_advisory_xact_lock" in s for s in world.statements)
    r = await f.call(f.user(), "POST", READ, body={"op": "list_posts", "args": {}})
    assert r.status_code == 404
    assert len(world.wire.sent) == 1, "only the test read of the connect went"


async def test_the_console_sends_an_org_row_to_the_org_disconnect(monkeypatch) -> None:
    from gateway.connections import store
    from gateway.routes import integrations_api_connect as connect_routes
    from gateway.routes import integrations_connections

    world = f.org_world(monkeypatch)
    _connected(world, "key_header", f.S_KEY)
    row = await world.rows.get(object(), f.ORG_A, f"api:{TID}", "integrations")
    called: list[str] = []

    async def _by_id(db: Any, org: str, key: str) -> Any:
        return row if key == row.id else None

    async def _org(org: str, provider: str) -> Any:
        called.append(provider)
        return row

    monkeypatch.setattr(store, "get_by_id", _by_id)
    monkeypatch.setattr(integrations_connections, "tenant_session", world.rows.session)
    monkeypatch.setattr(connect_routes, "disconnect_org_template", _org)
    await integrations_connections._disconnect_registry(f.ORG_A, f"api:{TID}", row.id, _admin())
    assert called == [f"api:{TID}"]


def test_the_plan_and_the_loader_use_one_builder() -> None:
    plan = aot.plan_connect(json.dumps(f.connect_body(f.org_draft("key_header"),
                                                      key=f.S_KEY)).encode())
    rebuilt = aot.template_from_body(TID, 1, plan.host, json.loads(json.dumps(plan.body)))
    assert rebuilt == plan.template
    assert plan.body_hash == aot.body_hash(TID, plan.host, plan.body)
    assert f.S_KEY not in json.dumps(plan.body)
    with pytest.raises(TemplateError):
        aot.template_from_body(TID, 1, "localhost", plan.body)


# ── Review P2-1 and P2-2 (2026-12-02) ────────────────────────────────────────


@pytest.mark.parametrize("source_url", [
    "HTTPS://example.com/o.json",
    " https://example.com/o.json",
    "https://example.com/o.json ",
    "https://example.com/o\tjson",
    "https://exa mple.com/o.json",
    "https://example.com/\u00a0o.json",
    "https://example.com/\u2003o.json",
    "http://example.com/o.json",
    "https://" + "a" * 493,
    "https:///o.json",
    "",
])
async def test_p2_1_a_source_url_off_the_check_is_refused_before_anything_goes(
        monkeypatch, source_url) -> None:
    """P2-1: the CHECK of ``source_url`` is a LIKE ``'https://%'`` that sees
    case. A value that ``urlsplit`` alone takes (an upper-case scheme, a
    leading space) would pass the plan and raise in the save, after the test
    read. Now the plan refuses it, and nothing goes out."""
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft(source_url=source_url)))
    assert r.status_code == 400 and r.json()["detail"] == {"code": "bad_source_url"}, r.text
    assert world.wire.sent == [] and world.redis.data == {} and world.templates.rows == {}


def test_p2_1_the_plan_keeps_the_source_url_it_checked() -> None:
    url = "https://example.com/v2/openapi.json"
    plan = aot.plan_connect(json.dumps(f.connect_body(f.org_draft(source_url=url))).encode())
    assert plan.source_url == url
    longest = "https://a.example/" + "x" * (aot.MAX_SOURCE_URL - len("https://a.example/"))
    plan = aot.plan_connect(json.dumps(f.connect_body(f.org_draft(source_url=longest))).encode())
    assert plan.source_url == longest and len(longest) == aot.MAX_SOURCE_URL


def test_p2_1_the_stored_size_is_the_size_of_the_jsonb_text() -> None:
    """The size rule measures the body as Postgres writes ``body::text``:
    spaces after each separator, and UTF-8 with no ASCII escape. The R8 file
    compares it with ``octet_length(body::text)``."""
    body = {"label": "Caf\u00e9", "summary": "a \"b\"", "sign_in": {"kind": "none"},
            "operations": [{"name": "x", "path": "/x", "title": "T"}]}
    text_form = ('{"label": "Caf\u00e9", "summary": "a \\"b\\"", "sign_in": {"kind": "none"}, '
                 '"operations": [{"name": "x", "path": "/x", "title": "T"}]}')
    assert aot.stored_size(body) == len(text_form.encode("utf-8"))


async def test_p2_2_the_org_lock_comes_before_the_provider_lock(monkeypatch) -> None:
    """P2-2: the connect and the disconnect take the org lock first, then the
    provider lock, so the cap counts under one lock for the org and the two
    paths never wait on each other in a cycle."""
    from gateway.routes import integrations_api_connect as connect_routes

    world = f.org_world(monkeypatch)
    assert (await f.call_connect(_admin(), f.connect_body())).status_code == 200
    org_key, provider_key = f"key=api.org_templates:{f.ORG_A}", f"key=api.connect:{f.ORG_A}:api:{TID}"
    locks = [s for s in world.statements if "pg_advisory_xact_lock" in s]
    assert [s.split(" key=")[1] for s in locks] == [org_key[4:], provider_key[4:]], locks
    world.statements.clear()
    await connect_routes.disconnect_org_template(f.ORG_A, f"api:{TID}")
    locks = [s for s in world.statements if "pg_advisory_xact_lock" in s]
    assert [s.split(" key=")[1] for s in locks] == [org_key[4:], provider_key[4:]], locks


def test_p2_1_the_size_rule_uses_the_stored_size(monkeypatch) -> None:
    """The stored form has a space after each separator, so it is larger
    than the compact form. With the cap between the two, only the stored
    size refuses. Mutation: drop ``stored_size`` from the size rule, and this
    fails."""
    body = _body()
    compact = len(json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode())
    stored = aot.stored_size(body)
    assert compact < stored
    monkeypatch.setattr(aot, "MAX_BODY_BYTES", stored - 1)
    with pytest.raises(aot.BodyError) as caught:
        aot.template_from_body(TID, 1, f.ORG_HOST_BARE, body)
    assert caught.value.rule == "over_cap"
    monkeypatch.setattr(aot, "MAX_BODY_BYTES", stored)
    assert aot.template_from_body(TID, 1, f.ORG_HOST_BARE, body).id == TID


# ── S3c (task 4876): no user name, no port, no query, no fragment ────────────


@pytest.mark.parametrize("source_url", [
    "https://user@example.com/openapi.json",
    "https://user:SENTINEL-PW@example.com/openapi.json",
    "https://@example.com/openapi.json",
    "https://example.com:8443/openapi.json",
    "https://example.com:443/openapi.json",
    "https://example.com:/openapi.json",
    "https://example.com/openapi.json?key=SENTINEL-Q",
    "https://example.com/openapi.json?",
    "https://example.com/openapi.json#SENTINEL-F",
    "https://example.com/openapi.json#",
    "https://example.com\\@evil.example/openapi.json",
    "https://[::1]/openapi.json",
    "https://ex\u00e4mple.com/openapi.json",
    "https://example.com:99999/openapi.json",
    "https://example.com:0/openapi.json",
    "https://:443/openapi.json",
    "https://",
    "https:///openapi.json",
    "https://a.example/" + "x" * 483,
], ids=["user", "user_pw", "empty_user", "port_8443", "port_443", "empty_port", "query",
        "empty_query", "fragment", "empty_fragment", "backslash", "ipv6", "idn",
        "port_99999", "port_0", "empty_host_port", "no_host", "empty_host_path", "len_501"])
async def test_s3c_a_source_url_with_a_user_name_a_port_a_query_or_a_fragment_is_400(
        monkeypatch, source_url) -> None:
    """Acceptance 19 of the S4 audit (OT46): a key in an address hides in a
    user name, a query or a fragment, and a port names another service. The
    plan refuses each one with 400 ``bad_source_url``, and nothing goes out.
    Mutation M20: drop the test of the four characters and the tests of the
    netloc, the query and the fragment, and each case here fails."""
    world = f.org_world(monkeypatch)
    r = await f.call_connect(_admin(), f.connect_body(f.org_draft(source_url=source_url)))
    assert r.status_code == 400 and r.json()["detail"] == {"code": "bad_source_url"}, r.text
    assert "SENTINEL" not in r.text
    assert world.wire.sent == [] and world.redis.data == {} and world.templates.rows == {}
    assert aot.plain_https_url(source_url) is False


def test_s3c_the_plan_stores_exactly_the_value_it_checked() -> None:
    """The plan keeps the checked value unchanged: no case change, no
    trailing slash, no normal form."""
    for url in ("https://Example.COM/Docs/OpenAPI.json", "https://api.example.com",
                "https://api.example.com/", "https://a-b.example.com/x/y%20z.yaml",
                "https://H.EXAMPLE/x", "https://h.example./x", "https://a.example/" + "x" * 482):
        plan = aot.plan_connect(json.dumps(f.connect_body(f.org_draft(source_url=url))).encode())
        assert plan.source_url == url
        assert aot.plain_https_url(url) is True


# ── S3c (task 4876): the chat list reads in a constant number of queries ─────


def _many(world: f.OrgWorld, count: int) -> list[str]:
    """*count* org templates of org A, each with a connected row."""
    ids = [f"svc_{i:02d}" for i in range(count)]
    for tid in ids:
        world.templates.put(f.ORG_A, tid, _body())
        template = aot.template_from_body(tid, 1, f.ORG_HOST_BARE, _body())
        cred = f.org_credential("")
        cred.provider_meta.update({connect.META_OPS_HASH: connect.ops_hash(template),
                                   connect.META_GRANT: connect.GRANT_ADMIN,
                                   connect.META_TEMPLATE_VERSION: "1"})
        world.rows.put(f.ORG_A, cred, provider=f"api:{tid}")
    return ids


@pytest.mark.parametrize("count", [1, 5, 20])
async def test_s3c_the_chat_list_reads_in_a_constant_number_of_queries(
        monkeypatch, count) -> None:
    """Each count of org connections costs the same reads: one id read, one
    batched read of the connection rows and one batched read of the template
    rows. The one-by-one reads (``store.get``, ``aot._read``) never run.
    Mutation M21: read each name again, and the counts grow with *count*."""
    world = f.org_world(monkeypatch)
    ids = _many(world, count)

    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a one-by-one read ran")

    monkeypatch.setattr(aot, "_read", _never)
    monkeypatch.setattr(store, "get", _never)
    world.templates.reads.clear()
    listed = await routes.chat_connections(f.user())
    assert {c.name for c in listed} >= set(ids) and all(c.usable for c in listed if c.name in ids)
    assert world.rows.reads == []
    assert len(world.rows.many) == 1 and len(world.templates.many) == 1
    assert world.templates.reads == [(f.ORG_A, "*")]


async def test_s3c_load_many_gives_the_none_of_load(monkeypatch) -> None:
    """Each name answers as :func:`load` answers it, and with the flag off no
    org row is read. Mutation M22: skip the flag test, or the hash test."""
    world = f.org_world(monkeypatch)
    world.templates.put(f.ORG_A, TID, _body())
    world.templates.put(f.ORG_A, "bad_hash", _body(), ops_hash="sha256:other")
    names = [TID, "bad_hash", "no_such_id", "zoho_books", "Bad Name"]
    got = await aot.load_many(object(), f.ORG_A, names)
    assert {n: (await aot.load(object(), f.ORG_A, n)) is None for n in names} == {
        n: got[n] is None for n in names}
    assert got[TID] is not None and got["zoho_books"] is api_templates.TEMPLATES["zoho_books"]
    assert got["bad_hash"] is None and got["no_such_id"] is None and got["Bad Name"] is None
    f.discovery_flag(monkeypatch, "")
    world.templates.many.clear()
    off = await aot.load_many(object(), f.ORG_A, names)
    assert off[TID] is None and off["zoho_books"] is not None
    assert world.templates.many == []
