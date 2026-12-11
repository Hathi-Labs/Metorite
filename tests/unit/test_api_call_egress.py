"""API-3: the egress fence of one API call, hermetic (task 3789, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.1, §2.3 (steps 5 and 7),
§2.3a (decision g) and §2.7. The routes are ``gateway/routes/api_connections.py``.
``outbound_guard.request_https`` runs for real. Only ``send`` and the DNS
lookup are fakes (``tests/unit/_api_call_fakes.py``), so no socket opens.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| E1 | the route skips ``_check_args`` | ``test_an_argument_outside_the_row_is_refused_and_nothing_goes`` |
| E2 | ``template.build`` drops the check of ``reserved_keys`` | ``test_a_context_key_as_an_argument_is_refused`` |
| E3 | ``call.check_host`` accepts any host | ``test_a_host_outside_the_template_is_refused`` |
| E4 | ``call.check_host`` skips the client list | ``test_a_host_off_the_client_list_is_refused`` |
| E5 | ``_https`` calls ``outbound_guard.request`` and not ``request_https`` | ``test_each_call_goes_through_request_https`` |
| E6 | ``send`` follows a redirect | ``test_a_redirect_is_refused_and_its_target_gets_nothing`` |
| E7 | ``call.token_is_plain`` passes a CR or an LF | ``test_a_token_with_cr_or_lf_never_reaches_a_header`` |
| E8 | ``CallIn`` takes an extra key | ``test_the_body_names_no_org_and_no_host`` |
| E9 | ``scrub`` matches only the literal form (no percent-encoded byte) | ``test_the_remover_takes_each_echo_form`` |
| E10 | ``scrub`` matches on the text with the format characters kept | ``test_the_remover_takes_each_echo_form`` |
| E11 | ``secret_forms`` takes a value shorter than ``MIN_SECRET`` | ``test_the_remover_leaves_a_short_value_and_plain_text_alone`` |
| E12 | ``_ready`` checks the access token only | ``test_a_short_or_odd_secret_in_the_row_is_refused`` |
| E13 | the read route takes ``CallIn`` as a body parameter again | ``test_the_flag_off_is_404_for_any_body`` |
| E14 | ``read`` or ``write`` uses ``template.op`` and not ``_visible_op`` | ``test_a_hidden_op_is_the_same_404_as_an_unknown_op`` |
| E15 | ``write`` does not spend the limiter | ``test_a_hidden_op_is_the_same_404_as_an_unknown_op`` |
| E16 | ``clean`` compares the raw key only | ``test_a_secret_field_goes_also_behind_a_hidden_character`` |
| E17 | ``template._check_size`` takes ``0`` | ``test_a_page_size_outside_1_to_the_page_size_is_refused`` |
| E18 | the route or ``org_read`` keeps its own copy of steps 6 to 9 | ``test_the_route_and_org_read_share_one_egress_seam`` |
| E19 | the route sends past ``api_egress.fetch`` | ``test_the_route_and_org_read_send_through_the_same_fetch`` |

API-8a S3a (task 4738), measured on 2026-12-01. Each row broke its tests.

| # | Mutation | Test that fails |
|---|---|---|
| E20 | ``auth_headers`` drops the branch of ``none`` | ``test_sign_in_none_calls_with_no_sign_in_header_and_no_refresh`` |
| E21 | ``ready`` passes ``auth.needs_refresh`` for every kind | the ``none`` test and ``test_key_header_sends_the_sealed_key_and_never_refreshes`` |
| E22 | ``refresher`` raises for ``none`` and ``key_header`` | ``test_the_refresher_of_a_static_sign_in_does_not_raise`` |
| E23 | ``ready`` skips ``token_is_plain`` for ``key_header`` too | ``test_a_short_or_odd_sealed_key_is_credential_unusable`` |
| E24 | ``ready`` compares the sealed host for client credentials only | ``test_a_plain_host_that_differs_from_the_sealed_host_gets_no_request`` |
| E25 | ``ready`` keeps the blob token for ``none`` | ``test_sign_in_none_never_sends_a_token_that_the_blob_holds`` |
| E26 | ``test_read`` skips ``validate_org`` | ``test_the_test_read_sends_nothing_for_a_template_off_the_org_rules`` |
| E27 | ``test_read`` takes a key for ``none``, any origin, or a short key | ``test_the_test_read_sends_nothing_for_a_bad_input`` |
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections.api import call
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.crm_sources.base import UntrustedHost
from gateway.crm_sources.zoho.auth import API_HOSTS
from gateway.routes import api_connections as routes

from tests.unit import _api_call_fakes as f

READ = "/connections/api/zoho_books/read"


def _query(url: str) -> list[tuple[str, str]]:
    return parse_qsl(urlsplit(url).query)


# ── Step 5: the arguments ────────────────────────────────────────────────────


@pytest.mark.parametrize("args", [
    {"evil": "1"},
    {"path": "/admin"},
    {"url": "https://evil.example.com"},
])
async def test_an_argument_outside_the_row_is_refused_and_nothing_goes(monkeypatch, args) -> None:
    from gateway.connections import shared_token

    _, wire, _ = f.hermetic(monkeypatch)

    async def _never(*a, **k):
        pytest.fail("step 5 runs before the credential is read (step 6)")

    monkeypatch.setattr(shared_token, "fresh_credential", _never)
    r = await f.call(f.user(), "POST", READ, body={"op": "list_invoices", "args": args})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "bad_argument"
    assert wire.sent == []


async def test_a_context_key_as_an_argument_is_refused(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ,
                     body=f.read(organization_id=f.BOOKS_ORG_B))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == {"code": "bad_argument", "argument": "organization_id",
                                  "why": "context"}
    assert wire.sent == []


@pytest.mark.parametrize("value", [
    "paid\r\nX-Evil: 1", "paid\nX", "paid&organization_id=60002", "paid#x", "../paid",
])
async def test_a_query_value_outside_its_shape_is_refused(monkeypatch, value) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read(status=value))
    assert r.status_code == 422, r.text
    assert wire.sent == []


@pytest.mark.parametrize("value", ["../1", "1/2", "1%2f2", "1?x", "..", "abc"])
async def test_a_path_value_cannot_leave_its_place(monkeypatch, value) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read("get_invoice", invoice_id=value))
    assert r.status_code == 422, r.text
    assert wire.sent == []


async def test_the_gateway_sets_the_context_after_the_arguments(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read(status="paid", per_page="5"))
    assert r.status_code == 200, r.text
    (sent,) = wire.sent
    query = _query(sent.url)
    assert [v for k, v in query if k == "organization_id"] == [f.BOOKS_ORG]
    assert ("status", "paid") in query and ("per_page", "5") in query
    assert urlsplit(sent.url).path == "/books/v3/invoices"


async def test_the_body_names_no_org_and_no_host(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    for extra in ({"organization_id": f.ORG_B}, {"host": "https://evil.example.com"},
                  {"path": "/x"}, {"method": "DELETE"}):
        r = await f.call(f.user(), "POST", READ, body={**f.read(), **extra})
        assert r.status_code == 422, (extra, r.text)
    assert wire.sent == []


# ── Step 7: the host ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("host", [
    "https://evil.example.com", "http://www.zohoapis.in", "https://www.zohoapis.in:8443",
    "https://www.zohoapis.in.evil.com", "", "https://127.0.0.1",
])
async def test_a_host_outside_the_template_is_refused(monkeypatch, host) -> None:
    rows, wire, _ = f.hermetic(monkeypatch)
    rows.put(f.ORG_A, f.credential(api_domain=host))
    # The client list holds the host too, so only the template check refuses it.
    monkeypatch.setattr(api_templates, "CLIENT_HOSTS", {
        "zoho": frozenset({*api_templates.CLIENT_HOSTS["zoho"], host})})
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 502, r.text
    assert r.json()["detail"]["code"] == "untrusted_host"
    assert wire.sent == []


async def test_a_host_off_the_client_list_is_refused(monkeypatch) -> None:
    real = api_templates.CLIENT_HOSTS
    _, wire, _ = f.hermetic(monkeypatch)
    monkeypatch.setattr(api_templates, "CLIENT_HOSTS",
                        {"zoho": frozenset({"https://www.zohoapis.eu"})})
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 502, r.text
    assert wire.sent == []
    with pytest.raises(UntrustedHost):
        call.check_host(ZOHO_BOOKS, f.API_HOST, {"zoho": frozenset()})
    assert call.check_host(ZOHO_BOOKS, f.API_HOST, real) == f.API_HOST


async def test_request_https_refuses_another_port_and_http(monkeypatch) -> None:
    wire = f.use_wire(monkeypatch, f.Wire())
    for url in ("https://www.zohoapis.in:8443/books/v3/invoices",
                "http://www.zohoapis.in/books/v3/invoices"):
        with pytest.raises(outbound_guard.OutboundRefused):
            await outbound_guard.request_https("GET", url, headers={})
    assert wire.sent == []


async def test_each_call_goes_through_request_https(monkeypatch) -> None:
    from gateway.routes import api_connections as routes

    seen: list[str] = []
    real = outbound_guard.request_https

    async def _spy(method, url, **kw):
        seen.append(url)
        return await real(method, url, **kw)

    f.hermetic(monkeypatch)
    monkeypatch.setattr(outbound_guard, "request_https", _spy)
    monkeypatch.setattr(outbound_guard, "request",
                        lambda *a, **k: pytest.fail("the plain request is never used"))
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 200, r.text
    assert len(seen) == 1 and seen[0].startswith(f.API_HOST + "/")
    from gateway.connections import api_egress

    assert api_egress._https.__module__ == api_egress.__name__
    assert not hasattr(routes, "_https")


async def test_a_redirect_is_refused_and_its_target_gets_nothing(monkeypatch) -> None:
    f.hermetic(monkeypatch)
    seen = f.mock_wire(monkeypatch, lambda req: httpx.Response(
        302, headers={"Location": "https://evil.example.com/steal"}))
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 502, r.text
    assert r.json()["detail"]["code"] == "refused"
    assert "redirect" in r.json()["detail"]["reason"]
    assert len(seen) == 1 and seen[0].headers["host"] == "www.zohoapis.in"


# ── The headers and the credential ───────────────────────────────────────────


async def test_the_headers_are_the_template_ones_only(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 200, r.text
    (sent,) = wire.sent
    assert sent.headers == {"Authorization": f"Zoho-oauthtoken {f.S_ACCESS}",
                            "Accept": "application/json", "Accept-Encoding": "identity"}
    assert sent.ip == f.PUBLIC_IP


@pytest.mark.parametrize("token", [f"{f.S_ACCESS}\r\nX-Evil: 1", f"{f.S_ACCESS}\n", "a b", "",
                                   "abcdefg", "a"])
async def test_a_token_with_cr_or_lf_never_reaches_a_header(monkeypatch, token) -> None:
    rows, wire, _ = f.hermetic(monkeypatch)
    rows.put(f.ORG_A, f.credential(access=token))
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 503, r.text
    assert r.json()["detail"]["code"] == "credential_unusable"
    assert wire.sent == []
    assert f.S_ACCESS not in r.text


async def test_the_credential_never_leaves_the_client_hosts(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    for body in (f.read(), f.read("get_invoice", invoice_id="1001"),
                 f.read(total=True)):
        await f.call(f.user(), "POST", READ, body=body)
    assert wire.sent
    for sent in wire.sent:
        assert sent.host in API_HOSTS
        assert sent.url.startswith("https://")


def test_the_credential_forms_cover_the_encoded_and_scheme_shapes() -> None:
    token = "ab/c+d=e f"
    forms = call.secret_forms([token], scheme="Zoho-oauthtoken")
    for text in (token, "ab%2Fc%2Bd%3De%20f", "ab%2fc%2bd%3de%20f", "ab%2Fc%2Bd%3De+f",
                 f"Zoho-oauthtoken {token}"):
        assert token not in call.scrub(f"x {text} y", forms)
        assert call.scrub(f"x {text} y", forms) == f"x {call.REMOVED} y"


# ── The credential remover (fix round 1) ─────────────────────────────────────


def _encode_all(text: str, *, lower: bool = False) -> str:
    out = "".join(f"%{b:02X}" for b in text.encode())
    return out.lower() if lower else out


@pytest.mark.parametrize("shown", [
    f.S_REFRESH.replace("-", "%2D"),
    f.S_REFRESH.replace("-", "%2d"),
    _encode_all(f.S_REFRESH),
    _encode_all(f.S_REFRESH, lower=True),
    f.S_REFRESH[:9] + "\u200d" + f.S_REFRESH[9:],
    f.S_REFRESH[:5] + "\u200c\u00ad\ufe0f" + f.S_REFRESH[5:],
    f.S_REFRESH[:16],
    f.S_REFRESH[:20],
    f.S_REFRESH[-16:],
    f"Zoho-oauthtoken+{f.S_REFRESH}",
])
def test_the_remover_takes_each_echo_form(shown) -> None:
    forms = call.secret_forms([f.S_ACCESS, f.S_REFRESH], scheme="Zoho-oauthtoken")
    out = call.scrub(f"before {shown} after", forms)
    assert out.startswith("before ") and out.endswith(" after")
    assert call.REMOVED in out
    for part in (f.S_REFRESH[:16], f.S_REFRESH[-16:], "SENTINEL"):
        assert part not in out.replace("\u200d", "").replace("\u200c", ""), out


def test_the_remover_leaves_a_short_value_and_plain_text_alone() -> None:
    assert call.secret_forms(["a", "abcdefg", None, ""]) == ()
    assert call.scrub("a banana", call.secret_forms(["a"])) == "a banana"
    forms = call.secret_forms([f.S_ACCESS])
    assert call.scrub("an invoice of 2026", forms) == "an invoice of 2026"


@pytest.mark.parametrize("field", ["refresh", "secret"])
async def test_a_short_or_odd_secret_in_the_row_is_refused(monkeypatch, field) -> None:
    from dataclasses import replace as _replace

    rows, wire, _ = f.hermetic(monkeypatch)
    cred = f.credential()
    cred = _replace(cred, refresh_token="short") if field == "refresh" else _replace(
        cred, client_secret="sec ret\n")
    rows.put(f.ORG_A, cred)
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert (r.status_code, r.json()["detail"]["code"]) == (503, "credential_unusable")
    assert wire.sent == []


def test_a_secret_field_goes_also_behind_a_hidden_character() -> None:
    from acb_skills.hidden_text import strip_hidden

    data = {"pass\u200bword": "x", "password": "y", "keep": "z"}
    out = call.clean(data, secret_fields=("password",), forms=(), strip=strip_hidden)
    assert out == {"keep": "z"}


# ── The flag off is 404 for any body (fix round 1) ───────────────────────────


@pytest.mark.parametrize("content", [b"{", b"", b"not json", b"[]", b'{"op": 1}', b"\xff\xfe"])
async def test_the_flag_off_is_404_for_any_body(monkeypatch, content) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    f.flag(monkeypatch, "")
    for kind in ("application/json", "text/plain"):
        for method, path in (("POST", READ), ("POST", "/connections/api/zoho_books/write"),
                             ("GET", "/connections/api/zoho_books/ops"),
                             ("GET", "/connections/api/zoho_books/ops/list_invoices")):
            r = await f.call(f.user(perms=["*"]), method, path, content=content,
                             params={"q": "x" * 500}, headers={"content-type": kind})
            assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), (kind, path, r.text)
    assert wire.sent == []


async def test_a_bad_body_with_the_flag_on_is_422_and_names_no_input(monkeypatch) -> None:
    f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, content=b'{"op": "' + f.S_ACCESS.encode() + b'", "x": 1}')
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_body"
    assert f.S_ACCESS not in r.text


# ── Hidden ops and the grant, with no database (fix round 1) ─────────────────


def _with_writer(monkeypatch):
    from gateway.connections.api.template import Operation

    variant = f.with_op(ZOHO_BOOKS, Operation(
        name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
        title="Make one invoice.", always_confirm=True))
    f.use_template(monkeypatch, variant)
    return variant


async def test_a_hidden_op_is_the_same_404_as_an_unknown_op(monkeypatch) -> None:
    rows, wire, raw = f.hermetic(monkeypatch)
    rows.put(f.ORG_A, f.credential(template=_with_writer(monkeypatch)))
    write = "/connections/api/zoho_books/write"
    unknown_read = await f.call(f.user(), "POST", READ, body=f.read("no_such_op"))
    unknown_write = await f.call(f.user(), "POST", write, body=f.read("no_such_op"))
    hidden_read = await f.call(f.user(), "POST", READ, body=f.read("create_invoice"))
    hidden_write = await f.call(f.user(), "POST", write, body=f.read("create_invoice"))
    assert unknown_read.status_code == 404
    for r in (unknown_write, hidden_read, hidden_write):
        assert (r.status_code, r.text) == (404, unknown_read.text)
    a_write = await f.call(f.user(), "POST", write, body=f.read("list_invoices"))
    assert (a_write.status_code, a_write.json()["detail"]["code"]) == (403, "wrong_class")
    member = [k for k in raw.data if f":{routes.API_NAMESPACE}:rate:m:" in k]
    # A read checks the op before it spends. Each of the three writes spent
    # one call of the limiter before its answer.
    assert int(raw.data[member[0]]) == 3
    assert wire.sent == []


async def test_a_denied_grant_is_the_same_404_as_an_unknown_name(monkeypatch) -> None:
    rows, wire, _ = f.hermetic(monkeypatch)
    unknown = await f.call(f.user(), "POST", "/connections/api/no_such_api/read", body=f.read())
    denied = [
        await f.call(f.user(f.MEMBER, perms=f.MEMBER_PERMS), "POST", READ, body=f.read()),
        await f.call(f.user(perms=["integrations:manage"]), "POST", READ, body=f.read()),
        await f.call(f.user(perms=["integrations:use:api-other", "integrations:manage"]),
                     "GET", "/connections/api/zoho_books/ops"),
    ]
    assert unknown.status_code == 404
    for r in denied:
        assert (r.status_code, r.text) == (404, unknown.text)
    assert rows.reads == [(f.ORG_A, "api:no_such_api")] + [(f.ORG_A, "api:zoho_books")] * 3
    assert wire.sent == []


@pytest.mark.parametrize("size", ["0", "00", "201", "999", "0200", "1000"])
async def test_a_page_size_outside_1_to_the_page_size_is_refused(monkeypatch, size) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read(per_page=size))
    assert r.status_code == 422, r.text
    assert wire.sent == []


# ── API-10b: one egress seam (task 4275) ─────────────────────────────────────

#: The names of steps 6 to 9 that only ``api_egress`` may call.
_EGRESS_STEPS = {
    ("outbound_guard", "request_https"), ("outbound_guard", "request"),
    ("call", "check_host"), ("call", "secret_forms"), ("call", "scrub"),
    ("call", "clean"), ("call", "clean_text"), ("call", "error_message"),
    ("call", "token_is_plain"), ("shared_token", "fresh_credential"),
    ("connect", "auth_headers"), ("connect", "call_url"),
}


def _calls_and_imports(module: object) -> tuple[set[tuple[str, str]], set[str]]:
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(module))  # type: ignore[arg-type]
    calls: set[tuple[str, str]] = set()
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            calls.add((node.value.id, node.attr))
        if isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported.update(f"{node.module}.{a.name}" for a in node.names)
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
    return calls, imported


def test_the_route_and_org_read_share_one_egress_seam() -> None:
    from gateway.connections import api_egress, api_org_read

    egress_calls, _ = _calls_and_imports(api_egress)
    assert {("outbound_guard", "request_https"), ("call", "check_host"),
            ("call", "secret_forms"), ("call", "clean"),
            ("shared_token", "fresh_credential")} <= egress_calls
    for entry in (routes, api_org_read):
        calls, imported = _calls_and_imports(entry)
        assert not calls & _EGRESS_STEPS, (entry.__name__, calls & _EGRESS_STEPS)
        assert {("api_egress", "ready"), ("api_egress", "fetch")} <= calls, entry.__name__
        assert "httpx" not in imported and "gateway.outbound_guard" not in imported
        assert "gateway.connections.shared_token" not in imported
        assert not any(name.startswith("acb_skills") for name in imported), entry.__name__
        assert not hasattr(entry, "_https") and not hasattr(entry, "_Ready")


def test_the_org_template_store_calls_no_egress_step() -> None:
    """API-8a S3b (§2.14, E7): ``api_org_templates`` loads and plans, and it
    sends nothing. The route sends the test read through ``api_egress``.
    Mutation: add a call of ``api_egress.fetch`` or of
    ``outbound_guard.request_https`` to the module, and this fails."""
    from gateway.connections import api_org_templates

    calls, imported = _calls_and_imports(api_org_templates)
    assert not calls & _EGRESS_STEPS, calls & _EGRESS_STEPS
    assert not {c for c in calls if c[0] in ("api_egress", "outbound_guard", "shared_token")}
    assert "httpx" not in imported and "gateway.outbound_guard" not in imported
    assert "gateway.connections.shared_token" not in imported
    assert not any(name.startswith("gateway.connections.api_egress") for name in imported)
    assert not any(name.startswith("acb_skills.integrations") for name in imported)


def test_the_owning_app_is_the_one_of_the_connect_flow() -> None:
    from gateway.connections import api_egress
    from gateway.routes import integrations_api_connect

    assert api_egress.OWNING_APP == integrations_api_connect.OWNING_APP
    assert routes.API_NAMESPACE == api_egress.API_NAMESPACE
    assert routes.BUDGET_NAMESPACE == api_egress.BUDGET_NAMESPACE


async def test_the_route_and_org_read_send_through_the_same_fetch(monkeypatch) -> None:
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import api_egress, api_org_read

    _, wire, raw = f.hermetic(monkeypatch)
    monkeypatch.setattr(api_org_read, "_redis", lambda: TenantRedis(raw))

    async def _tenant(db):
        return f.ORG_A

    monkeypatch.setattr(api_org_read, "_session_org", _tenant)
    seen: list[str] = []
    real = api_egress.fetch

    async def _spy(ready, args, record, **kw):
        seen.append(ready.op.name)
        return await real(ready, args, record, **kw)

    monkeypatch.setattr(api_egress, "fetch", _spy)
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 200, r.text
    await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert seen == ["list_invoices", "list_contacts"]
    assert len(wire.sent) == 2


# ── API-8a S3a: sign-in none and a key in a header (task 4738) ──────────────


class _Store:
    """The store under the REAL ``shared_token.fresh_credential``: one row,
    one sealed blob, and a record of each refresh write and each mark."""

    def __init__(self, row, cred) -> None:
        self.row, self.cred = row, cred
        self.updates: list[object] = []
        self.marks: list[str] = []


def _org_row(template, *, plain_host: str = f.ORG_HOST):
    from gateway.connections import store
    from gateway.connections.api import connect

    meta = {connect.META_API_DOMAIN: plain_host, connect.META_TEMPLATE_VERSION: "1",
            connect.META_OPS_HASH: connect.ops_hash(template), connect.META_GRANT: "admin"}
    return store.Connection(
        id="0b0e8c1e-0000-4000-8000-0000000a8a01", organization_id=f.ORG_A,
        provider=template.provider, owning_app="integrations", scope_kind="org",
        member_email=None, status="connected", provider_meta=meta, scopes=(),
        connected_by=f.ADMIN, last_sync_at=None, last_error=None,
        created_at=None, updated_at=None)


def _real_fresh(monkeypatch, template, cred, *, plain_host: str = f.ORG_HOST) -> _Store:
    """The real ``fresh_credential`` over a fake row, so the needs-refresh and
    the refresh that ``ready`` passes really run."""
    from contextlib import asynccontextmanager

    from gateway.connections import shared_token, store

    held = _Store(_org_row(template, plain_host=plain_host), cred)

    @asynccontextmanager
    async def _session(org):
        yield object()

    async def _get(db, org, provider, owning_app, **kw):
        return held.row if provider == template.provider else None

    async def _load(db, org, row_id):
        return held.cred

    async def _update(db, org, row_id, fresh):
        held.updates.append(fresh)

    async def _mark(db, org, row_id, code):
        held.marks.append(code)

    monkeypatch.setattr(shared_token, "tenant_session", _session)
    monkeypatch.setattr(store, "get", _get)
    monkeypatch.setattr(store, "load_credential_locked", _load)
    monkeypatch.setattr(store, "update_tokens", _update)
    monkeypatch.setattr(store, "mark_needs_reconnect", _mark)
    return held


async def _ready_and_fetch(monkeypatch, template, cred, *, plain_host: str = f.ORG_HOST):
    from gateway.connections import api_egress

    held = _real_fresh(monkeypatch, template, cred, plain_host=plain_host)
    wire = f.use_wire(monkeypatch, f.Wire(answer=outbound_guard.Answer(
        status_code=200, body=b'[{"id": 1, "title": "a post"}]')))
    ready = await api_egress.ready(f.ORG_A, template, held.row, template.op("list_posts"))
    data = await api_egress.fetch(ready, {"limit": "2"}, api_egress.Record())
    return held, wire, ready, data


async def test_sign_in_none_calls_with_no_sign_in_header_and_no_refresh(monkeypatch) -> None:
    template = f.org_template("none")
    held, wire, ready, data = await _ready_and_fetch(monkeypatch, template, f.org_credential(""))
    assert data == [{"id": 1, "title": "a post"}]
    (sent,) = wire.sent
    assert sent.headers == {"Accept": "application/json", "Accept-Encoding": "identity"}
    assert sent.url == f"{f.ORG_HOST}/posts?limit=2"
    assert ready.token == ""
    assert held.updates == [] and held.marks == []


async def test_sign_in_none_never_sends_a_token_that_the_blob_holds(monkeypatch) -> None:
    template = f.org_template("none")
    _, wire, ready, _ = await _ready_and_fetch(monkeypatch, template, f.org_credential(f.S_KEY))
    (sent,) = wire.sent
    assert ready.token == ""
    assert f.S_KEY not in repr(sent.headers) and f.S_KEY not in sent.url


@pytest.mark.parametrize(("header", "scheme", "value"), [
    ("Authorization", "Bearer", f"Bearer {f.S_KEY}"),
    ("Authorization", "Token", f"Token {f.S_KEY}"),
    ("X-API-Key", "", f.S_KEY),
    ("Api-Key", "", f.S_KEY),
])
async def test_key_header_sends_the_sealed_key_and_never_refreshes(monkeypatch, header, scheme,
                                                                   value) -> None:
    template = f.org_template("key_header", header=header, scheme=scheme)
    held, wire, ready, _ = await _ready_and_fetch(monkeypatch, template, f.org_credential(f.S_KEY))
    (sent,) = wire.sent
    assert sent.headers == {header: value, "Accept": "application/json",
                            "Accept-Encoding": "identity"}
    assert held.updates == [] and held.marks == []
    assert f.S_KEY in ready.forms


@pytest.mark.parametrize("kind", ["none", "key_header"])
def test_the_refresher_of_a_static_sign_in_does_not_raise(kind) -> None:
    from gateway.connections import api_egress

    refresh = api_egress.refresher(f.org_template(kind))
    assert callable(refresh)


@pytest.mark.parametrize("kind", ["none", "key_header"])
async def test_the_refresh_of_a_static_sign_in_fails_if_a_caller_runs_it(kind) -> None:
    from gateway.connections import api_egress
    from gateway.crm_sources.base import NeedsReconnect, SourceError

    with pytest.raises(SourceError) as caught:
        await api_egress.refresher(f.org_template(kind))(f.org_credential(f.S_KEY))
    assert not isinstance(caught.value, NeedsReconnect)


@pytest.mark.parametrize("key", ["", "abcdefg", "a", "abc defgh", f"{f.S_KEY}\r\nX-Evil: 1"])
async def test_a_short_or_odd_sealed_key_is_credential_unusable(monkeypatch, key) -> None:
    from gateway.connections import api_egress

    template = f.org_template("key_header")
    held = _real_fresh(monkeypatch, template, f.org_credential(key))
    wire = f.use_wire(monkeypatch, f.Wire())
    with pytest.raises(api_egress.Refused) as caught:
        await api_egress.ready(f.ORG_A, template, held.row, template.op("list_posts"))
    assert (caught.value.status, caught.value.code) == (503, "credential_unusable")
    assert wire.sent == [] and held.updates == [] and held.marks == []


@pytest.mark.parametrize("kind", ["none", "key_header"])
@pytest.mark.parametrize(("sealed", "plain"), [
    (f.ORG_HOST, "https://evil.example.com"),
    ("https://evil.example.com", f.ORG_HOST),
    (f.ORG_HOST, ""),
])
async def test_a_plain_host_that_differs_from_the_sealed_host_gets_no_request(
        monkeypatch, kind, sealed, plain) -> None:
    from gateway.connections import api_egress

    template = f.org_template(kind)
    key = f.S_KEY if kind == "key_header" else ""
    held = _real_fresh(monkeypatch, template, f.org_credential(key, sealed_host=sealed),
                       plain_host=plain)
    wire = f.use_wire(monkeypatch, f.Wire())
    with pytest.raises(api_egress.Refused) as caught:
        await api_egress.ready(f.ORG_A, template, held.row, template.op("list_posts"))
    assert (caught.value.status, caught.value.code) == (502, "untrusted_host")
    assert wire.sent == []


@pytest.mark.parametrize("kind", ["none", "key_header"])
async def test_a_sealed_host_off_the_template_gets_no_request(monkeypatch, kind) -> None:
    from gateway.connections import api_egress

    template = f.org_template(kind)
    key = f.S_KEY if kind == "key_header" else ""
    other = "https://evil.example.com"
    held = _real_fresh(monkeypatch, template, f.org_credential(key, sealed_host=other),
                       plain_host=other)
    wire = f.use_wire(monkeypatch, f.Wire())
    with pytest.raises(api_egress.Refused) as caught:
        await api_egress.ready(f.ORG_A, template, held.row, template.op("list_posts"))
    assert (caught.value.status, caught.value.code) == (502, "untrusted_host")
    assert wire.sent == []


# ── API-8a S3a: the test read of an org template (task 4738) ────────────────


@pytest.mark.parametrize(("kind", "key", "header"), [
    ("none", None, None),
    ("none", "", None),
    ("key_header", f.S_KEY, f"Bearer {f.S_KEY}"),
])
async def test_the_test_read_sends_one_request_through_fetch(monkeypatch, kind, key,
                                                              header) -> None:
    from gateway.connections import api_egress

    wire = f.use_wire(monkeypatch, f.Wire(answer=outbound_guard.Answer(
        status_code=200, body=b'[{"id": 1}]')))
    seen: list[str] = []
    real = api_egress.fetch

    async def _spy(ready, args, record, **kw):
        seen.append(ready.op.name)
        return await real(ready, args, record, **kw)

    monkeypatch.setattr(api_egress, "fetch", _spy)
    record = api_egress.Record()
    ok = await api_egress.test_read(f.org_template(kind), f.ORG_HOST, key, "list_posts",
                                    record=record)
    assert ok is True
    assert seen == ["list_posts"]
    (sent,) = wire.sent
    assert sent.url == f"{f.ORG_HOST}/posts"
    assert sent.headers.get("Authorization") == header
    if kind == "none":
        # API-8a S3b review: the exact headers. No sign-in header of any name.
        assert sent.headers == {"Accept": "application/json", "Accept-Encoding": "identity"}
    assert record.upstream == 200


async def test_the_test_read_gives_the_status_and_never_the_body(monkeypatch) -> None:
    from gateway.connections import api_egress

    body = b'{"message": "' + f.S_KEY.encode() + b' is wrong", "secret": "x"}'
    wire = f.use_wire(monkeypatch, f.Wire(answer=outbound_guard.Answer(status_code=401,
                                                                       body=body)))
    record = api_egress.Record()
    ok = await api_egress.test_read(f.org_template("key_header"), f.ORG_HOST, f.S_KEY,
                                    "list_posts", record=record)
    assert ok is False
    assert len(wire.sent) == 1
    assert record.upstream == 401
    # Task 6024 adds ``second_try``, and the test read never takes one.
    assert set(vars(record)) == {"status", "upstream", "size", "second_try"}
    assert record.second_try is False


@pytest.mark.parametrize(("kind", "key", "origin", "op"), [
    ("none", f.S_KEY, f.ORG_HOST, "list_posts"),
    ("key_header", "", f.ORG_HOST, "list_posts"),
    ("key_header", None, f.ORG_HOST, "list_posts"),
    ("key_header", "abcdefg", f.ORG_HOST, "list_posts"),
    ("key_header", f"{f.S_KEY}\r\nX-Evil: 1", f.ORG_HOST, "list_posts"),
    ("key_header", f.S_KEY, "https://evil.example.com", "list_posts"),
    ("key_header", f.S_KEY, "http://jsonplaceholder.typicode.com", "list_posts"),
    ("key_header", f.S_KEY, f"{f.ORG_HOST}:8443", "list_posts"),
    ("none", None, f.ORG_HOST, "get_post"),
    ("none", None, f.ORG_HOST, "no_such_op"),
])
async def test_the_test_read_sends_nothing_for_a_bad_input(monkeypatch, kind, key, origin,
                                                           op) -> None:
    from gateway.connections import api_egress

    wire = f.use_wire(monkeypatch, f.Wire())
    assert await api_egress.test_read(f.org_template(kind), origin, key, op) is False
    assert wire.sent == []


@pytest.mark.parametrize("template", [
    ZOHO_BOOKS,
    f.org_template("key_header", header="Host", scheme=""),
    f.org_template("none", hosts=(("main", f.ORG_HOST), ("eu", "https://eu.example.com"))),
], ids=["t1", "host_header", "two_hosts"])
async def test_the_test_read_sends_nothing_for_a_template_off_the_org_rules(
        monkeypatch, template) -> None:
    from gateway.connections import api_egress

    wire = f.use_wire(monkeypatch, f.Wire())
    origin = template.hosts[0][1]
    key = f.S_KEY if template.sign_in.kind != "none" else None
    op = template.operations[0].name
    assert await api_egress.test_read(template, origin, key, op) is False
    assert wire.sent == []


def test_pytest_does_not_take_the_test_read_for_a_test() -> None:
    from gateway.connections import api_egress

    assert api_egress.test_read.__test__ is False
