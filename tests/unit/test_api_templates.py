"""API-1: the template grammar, its validator, the one builder and the flag.

Spec: ``project-docs/specs/api_connections.md`` §2.1, §2.7, §2.10 and §5
(the first row). Decision D228. Task 3787.

The fence holds these rules:

* Each template is valid: https hosts, a class on each op, no free path, a
  shape on each query key.
* A path shape refuses ``/ ? # %`` and ``..``, and the builder refuses and
  percent-encodes a path value.
* The Zoho Books template takes each host from ``ZOHO_DATA_CENTRES``, reads
  only, and marks the invoice amount for the gateway total.
* A template with each defect fails, and the error names the rule.
* ``API_CONNECTIONS_ORGS`` is declared, empty by default, and has one reader.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from pathlib import Path
from urllib.parse import quote

import pytest
from acb_common.api_connections_flag import api_connections_allowed
from acb_common.app_manifests.base import (
    UUID_PATTERN,
    App,
    BadCall,
    Route,
    build_route_call,
    percent_encode,
)
from acb_common.settings import Settings, get_settings
from gateway import outbound_guard
from gateway.connections.api import CLIENT_HOSTS, TEMPLATES, template
from gateway.connections.api.template import (
    MAX_ANSWER_CAP,
    MAX_PAGE_SIZE,
    MAX_PER_DAY,
    MAX_PER_MINUTE,
    PATH_PROBES,
    WALK_MAX_ROWS,
    Limits,
    Operation,
    Paging,
    SignIn,
    TemplateError,
    Total,
    build,
    path_shape_is_closed,
    query_shape_is_closed,
    validate,
)
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.crm_sources.zoho.auth import ZOHO_DATA_CENTRES

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "apps" / "services" / "gateway" / "gateway" / "connections" / "api"


def _with(**changes) -> object:
    return dataclasses.replace(ZOHO_BOOKS, **changes)


def _op(**changes) -> Operation:
    base = Operation(name="read_thing", method="GET", path="/v1/things", cls="A",
                     title="Read the things.")
    return dataclasses.replace(base, **changes)


def _with_op(op: Operation) -> object:
    return _with(operations=(*ZOHO_BOOKS.operations, op))


def _rule(tpl: object) -> str:
    with pytest.raises(TemplateError) as caught:
        validate(tpl, CLIENT_HOSTS)
    return caught.value.rule


# ── Each template is valid ──────────────────────────────────────────────────


def test_each_template_passes_the_validator():
    assert TEMPLATES, "the registry holds the Zoho Books template"
    for one in TEMPLATES.values():
        validate(one, CLIENT_HOSTS)
    assert template("zoho_books") is ZOHO_BOOKS
    assert template("nope") is None
    assert template(None) is None
    assert ZOHO_BOOKS.provider == "api:zoho_books"


def test_each_host_is_a_bare_https_origin():
    for one in TEMPLATES.values():
        for _, origin in one.hosts:
            assert origin.startswith("https://")
            assert origin.count("/") == 2 and ":" not in origin[len("https://"):]


def test_each_op_has_a_class_and_each_query_key_has_a_shape():
    for one in TEMPLATES.values():
        for op in one.operations:
            assert op.cls in ("A", "B", "C"), op.name
            for key, shape in op.query:
                assert shape, f"{op.name}.{key}"


def test_no_op_has_a_free_path():
    for one in TEMPLATES.values():
        for op in one.operations:
            shapes = dict(op.path_shapes)
            for name in op.route.path.split("{")[1:]:
                key = name.split("}")[0]
                assert key in shapes, f"{op.name}.{key}"
                assert path_shape_is_closed(shapes[key]), f"{op.name}.{key}"


def test_the_answer_cap_is_the_cap_of_the_guard():
    """API-10c-P (owner task 5428): the answer cap of an op is 1 MiB raw. The
    guard keeps its 64 KiB default for each other caller, and the one egress
    seam passes the op's cap as ``max_bytes``, under the guard's ceiling."""
    assert MAX_ANSWER_CAP == 1024 * 1024
    assert outbound_guard.MAX_ANSWER_BYTES == 64 * 1024
    assert MAX_ANSWER_CAP <= outbound_guard.MAX_ANSWER_CEILING


# ── Zoho Books ──────────────────────────────────────────────────────────────


def test_zoho_books_takes_each_host_from_the_one_zoho_list():
    hosts = {origin.removeprefix("https://") for _, origin in ZOHO_BOOKS.hosts}
    assert hosts == {dc.api_host for dc in ZOHO_DATA_CENTRES.values()}
    assert dict(ZOHO_BOOKS.hosts) == {
        region: f"https://{dc.api_host}" for region, dc in ZOHO_DATA_CENTRES.items()}
    assert {o for _, o in ZOHO_BOOKS.hosts} <= CLIENT_HOSTS["zoho"]


def test_zoho_books_names_no_zoho_host_of_its_own():
    text = (API_DIR / "zoho_books.py").read_text(encoding="utf-8")
    assert "zohoapis" not in text
    assert "accounts.zoho" not in text


def test_zoho_books_reads_only():
    assert ZOHO_BOOKS.operations
    for op in ZOHO_BOOKS.operations:
        assert op.cls == "A", op.name
        assert op.method == "GET", op.name


def test_zoho_books_signs_in_with_the_crm_client_and_sets_the_org():
    assert ZOHO_BOOKS.sign_in == SignIn(kind="oauth_code", header="Authorization",
                                        scheme="Zoho-oauthtoken", client="zoho")
    assert ZOHO_BOOKS.context == ("organization_id",)


def test_zoho_books_marks_the_invoice_amount_for_the_total():
    op = ZOHO_BOOKS.op("list_invoices")
    assert op is not None and op.total == Total(items="invoices", field="total",
                                           currency="currency_code")
    assert op.paging is not None and op.paging.size <= MAX_PAGE_SIZE
    assert op.total.max_rows == WALK_MAX_ROWS


def test_an_argument_that_names_a_context_key_is_refused():
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"organization_id": "123"})
    assert caught.value.why == "context"
    with pytest.raises(BadCall) as caught:
        build_route_call(ZOHO_BOOKS.op("list_invoices").route, {"organization_id": "1"})
    assert caught.value.why == "unknown"


def test_the_query_keys_of_an_op_are_a_closed_list():
    call = build(ZOHO_BOOKS, "list_invoices", {"status": "unpaid", "page": 2, "per_page": 40})
    assert call.path == "/books/v3/invoices"
    assert call.query == (("page", "2"), ("per_page", "40"), ("status", "unpaid"))
    # API-10c-2 takes ``search_text`` on the invoices. ``item_name`` is a key
    # of invoices.yml that the template does not take (a change on purpose).
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"item_name": "acme"})
    assert (caught.value.name, caught.value.why) == ("item_name", "unknown")
    # API-10c-P: ``filter_by`` is a choice key now. The chat sends a word,
    # and a value with a dot never passes the closed shape.
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"filter_by": "Status.All"})
    assert (caught.value.name, caught.value.why) == ("filter_by", "shape")
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"status": "unpaid&x=1"})
    assert caught.value.why == "shape"
    with pytest.raises(BadCall):
        build(ZOHO_BOOKS, "delete_invoice", {})


@pytest.mark.parametrize("value", [
    "..", "%2e%2e", "1/2", "1?x", "1#x", "1%", "\uff0f", "\u2215", "1\x00", "", "12 3",
])
def test_the_template_path_shape_refuses_a_value_that_leaves_its_place(value):
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "get_invoice", {"invoice_id": value})
    assert caught.value.why in ("shape", "missing")


# ── API-10a: the contacts read ──────────────────────────────────────────────


def test_list_contacts_is_a_paged_class_a_read_with_no_total():
    op = ZOHO_BOOKS.op("list_contacts")
    assert op is not None
    assert (op.cls, op.method, op.path) == ("A", "GET", "/books/v3/contacts")
    assert op.path_shapes == ()
    assert op.total is None and op.always_confirm is False
    assert op.paging == Paging(page_key="page", size_key="per_page", size=op.paging.size)
    assert 1 <= op.paging.size <= MAX_PAGE_SIZE
    validate(ZOHO_BOOKS, CLIENT_HOSTS)


def test_list_contacts_takes_the_page_keys_and_the_closed_filters():
    """API-10c-2 (task 5219): the contacts take the name filters of
    ``contacts.yml``. A ``filter_by`` value holds a dot, and an email holds
    ``@`` and a dot, so the closed grammar keeps both out."""
    op = ZOHO_BOOKS.op("list_contacts")
    assert [k for k, _ in op.query] == [
        "page", "per_page", "contact_type", "contact_name", "contact_name_startswith",
        "contact_name_contains", "company_name", "company_name_startswith",
        "company_name_contains", "search_text", "sort_column"]
    call = build(ZOHO_BOOKS, "list_contacts", {"page": 3, "per_page": op.paging.size})
    assert call.method == "GET" and call.path == "/books/v3/contacts"
    assert call.query == (("page", "3"), ("per_page", str(op.paging.size)))
    assert build(ZOHO_BOOKS, "list_contacts", {}).query == ()
    for key in ("filter_by", "email", "contact_id", "phone"):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, "list_contacts", {key: "x"})
        assert (caught.value.name, caught.value.why) == (key, "unknown")
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_contacts", {"organization_id": "60001"})
    assert caught.value.why == "context"


def test_list_contacts_refuses_a_page_size_over_its_cap():
    size = ZOHO_BOOKS.op("list_contacts").paging.size
    for value in (0, size + 1, "99", 200, "0"):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, "list_contacts", {"per_page": value})
        assert caught.value.name == "per_page"
        assert caught.value.why in ("shape", "size"), value


@pytest.mark.parametrize("value", [
    "..", "%2e%2e", "1/2", "1?x", "1#x", "1%", "1&x=2", "1=2", "\uff0f", "1\x00", "1\n",
])
def test_list_contacts_refuses_a_value_that_leaves_its_place(value):
    for key in ("page", "per_page"):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, "list_contacts", {key: value})
        assert caught.value.why == "shape", (key, value)


def test_each_query_shape_of_list_contacts_is_closed_for_the_path_and_the_query():
    for key, pattern in ZOHO_BOOKS.op("list_contacts").query:
        assert query_shape_is_closed(pattern), key
        assert path_shape_is_closed(pattern), key


# ── Path shapes ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("pattern", [
    UUID_PATTERN, r"[0-9]{1,20}", r"[A-Za-z0-9_\-]{1,64}", r"[a-z]{2}-[0-9]{4}",
])
def test_a_closed_path_shape_passes(pattern):
    assert path_shape_is_closed(pattern)


@pytest.mark.parametrize("pattern", [
    r".+", r".{1,9}", r"[^/]+", r"[^/]{1,9}", r"\w{1,9}", r"\S{1,9}", r"(?i)[a-z]{1,9}",
    r"[a-z/]{1,9}", r"[a-z?]{1,9}", r"[a-z#]{1,9}", r"[a-z%]{1,9}", r"[a-z.]{1,9}",
    r"[a-z]{0,9}", r"[a-z]+", r"(a|b)", r"[\x00-\x7f]{1,9}", r"[a-z\u2215]{1,9}", "",
])
def test_an_open_path_shape_fails(pattern):
    assert not path_shape_is_closed(pattern)


def test_the_probes_name_each_breaker():
    for text in ("/", "?", "#", "%", "..", "%2e%2e", "\x00", "\uff0f", "\u2215", ""):
        assert text in PATH_PROBES


# ── The one builder ─────────────────────────────────────────────────────────


def _loose_route(shape: str) -> Route:
    """An API row with a loose shape, made by hand. The validator would refuse
    it. It shows that the builder still holds the path."""
    return Route("GET", "/v1/files/{name}", tool="", cls="A", op="read_file",
                 title="Read a file.", path_shapes=(("name", shape),), api=True)


@pytest.mark.parametrize("value", [
    "..", "a/../b", "%2e%2e", "a%2fb", "/", "a/b", "?", "a?b", "#", "a#b", "%", "a\x00b", "a\\b",
])
def test_the_builder_refuses_a_breaker_in_a_path_value(value):
    with pytest.raises(BadCall) as caught:
        build_route_call(_loose_route(r".+"), {"name": value})
    assert (caught.value.name, caught.value.why) == ("name", "shape")


@pytest.mark.parametrize("value", [".", "...", "...."])
def test_the_builder_refuses_a_dot_segment(value):
    with pytest.raises(BadCall) as caught:
        build_route_call(_loose_route(r".+"), {"name": value})
    assert (caught.value.name, caught.value.why) == ("name", "shape")


def test_no_door_shape_takes_a_dot():
    from acb_common.app_manifests import APPS

    for app in APPS:
        for row in app.routes:
            for name in row.path.split("{")[1:]:
                key = name.split("}")[0]
                shape = dict(row.path_shapes).get(key, UUID_PATTERN)
                assert not re.fullmatch(shape, "."), (app.id, row.path, key)


@pytest.mark.parametrize("pattern", ["[a-z]{\u0661}", "[0-9]{1,\u0669}"])
def test_a_shape_with_a_unicode_digit_count_fails(pattern):
    assert not path_shape_is_closed(pattern)
    assert not query_shape_is_closed(pattern)


@pytest.mark.parametrize(("value", "encoded"), [
    ("a b", "a%20b"),
    ("\uff0f", "%EF%BC%8F"),
    ("\u2215x", "%E2%88%95x"),
    ("a+b", "a%2Bb"),
    ("a&b=c", "a%26b%3Dc"),
    ("abc-1_2", "abc-1_2"),
])
def test_the_builder_percent_encodes_a_path_value(value, encoded):
    call = build_route_call(_loose_route(r".+"), {"name": value})
    assert call.path == f"/v1/files/{encoded}"
    assert call.template == "/v1/files/{name}"


@pytest.mark.parametrize("value", [
    "abc", "a b", "\uff0f", "\u2215", "a+b&c=d", "~._-", "été", "\U0001f600", "'\"<>",
])
def test_the_encoder_agrees_with_urllib(value):
    assert percent_encode(value) == quote(value, safe="")


def test_the_builder_closes_the_query_of_an_api_row_and_the_door_stays_open():
    route = Route("GET", "/v1/files", tool="", cls="A", op="list_files", title="List.",
                  query_shapes=(("q", r"[a-z]{1,9}"),), api=True)
    assert build_route_call(route, {"q": "abc"}).query == (("q", "abc"),)
    with pytest.raises(BadCall):
        build_route_call(route, {"other": "x"})
    # The door passes open_query, so a key with no shape is a query key.
    assert build_route_call(route, {"other": "x"}, open_query=True).query == (("other", "x"),)


def test_an_app_refuses_an_api_row():
    row = Route("GET", "/v1/files", tool="", cls="A", op="list_files", title="List.", api=True)
    with pytest.raises(ValueError, match="API op"):
        App(id="files", name="Files", reach="x", pane="/files", feature="feature:files",
            router="x", routes=(row,))


def test_an_api_row_names_no_chat_tool():
    with pytest.raises(ValueError, match="no chat tool"):
        Route("GET", "/v1/files", tool="find", cls="A", op="list_files", title="List.", api=True)


# ── Mutation: each defect fails by name ────────────────────────────────────


@pytest.mark.parametrize(("hosts", "rule"), [
    ((("us", "http://www.zohoapis.com"),), "http_host"),
    ((("us", "www.zohoapis.com"),), "http_host"),
    ((("us", "https://www.zohoapis.com:8443"),), "http_host"),
    ((("us", "https://www.zohoapis.com/books"),), "http_host"),
    ((("us", "https://127.0.0.1"),), "http_host"),
    ((("us", "https://localhost"),), "http_host"),
    ((("us", "https://www.zohoapis.com"), ("us", "https://www.zohoapis.eu")), "http_host"),
    ((), "http_host"),
    ((("us", "https://books.example.com"),), "foreign_host"),
    ((("xx", "https://www.zohoapis.com.evil.example"),), "foreign_host"),
])
def test_a_bad_host_fails_by_name(hosts, rule):
    assert _rule(_with(hosts=hosts)) == rule


def test_an_unknown_client_fails_by_name():
    sign_in = dataclasses.replace(ZOHO_BOOKS.sign_in, client="hubspot")
    assert _rule(_with(sign_in=sign_in)) == "foreign_host"


@pytest.mark.parametrize("cls", ["", "X", "a", "D"])
def test_an_op_with_no_class_fails_by_name(cls):
    assert _rule(_with_op(_op(cls=cls))) == "no_class"


@pytest.mark.parametrize("query", [(("status", ""),), (("status", None),),
                                   (("status", "x"), ("status", "y"))])
def test_a_query_key_with_no_shape_fails_by_name(query):
    assert _rule(_with_op(_op(query=query))) == "query_no_shape"


@pytest.mark.parametrize("path", [
    "/v1/{rest}", "v1/things", "/v1/things?x=1", "/v1/things#x", "/v1/%2e%2e", "/v1/../x",
    "/v1//x", "/v1/things/", "/v1/a{id}", "/v1/{id}/{id}", "/v1/x.y",
])
def test_a_free_path_fails_by_name(path):
    op = _op(path=path, path_shapes=(("id", r"[0-9]{1,9}"),) if "{id}" in path else ())
    assert _rule(_with_op(op)) == "free_path"


@pytest.mark.parametrize("shape", [
    r".+", r"[^/]{1,9}", r"[a-z/]{1,9}", r"[a-z?]{1,9}", r"[a-z#]{1,9}", r"[a-z%]{1,9}",
    r"[a-z.]{1,9}", r"\w{1,9}", r"[a-z]{0,9}",
])
def test_an_open_path_shape_fails_by_name(shape):
    op = _op(path="/v1/things/{id}", path_shapes=(("id", shape),))
    assert _rule(_with_op(op)) == "open_path_shape"


def test_a_duplicate_op_fails_by_name():
    first = ZOHO_BOOKS.operations[0]
    assert _rule(_with_op(dataclasses.replace(first, title="Again."))) == "duplicate_op"


@pytest.mark.parametrize("cls", ["B", "C"])
def test_a_write_with_no_confirm_fails_by_name(cls):
    assert _rule(_with_op(_op(cls=cls, method="POST"))) == "write_no_confirm"
    validate(_with_op(_op(cls=cls, method="POST", always_confirm=True)), CLIENT_HOSTS)


def test_a_read_that_is_not_a_get_fails_by_name():
    assert _rule(_with_op(_op(method="POST"))) == "method"
    assert _rule(_with_op(_op(method="TRACE"))) == "method"


@pytest.mark.parametrize("changes", [
    {"answer_cap": MAX_ANSWER_CAP + 1},
    {"answer_cap": 0},
    {"query": (("page", r"[0-9]{1,4}"), ("per_page", r"[0-9]{1,3}")),
     "paging": Paging("page", "per_page", MAX_PAGE_SIZE + 1)},
    {"query": (("page", r"[0-9]{1,4}"), ("per_page", r"[1-4]{0,1}[0-9]{1}")),
     "paging": Paging("page", "per_page", 50),
     "total": Total("items", "amount", max_rows=WALK_MAX_ROWS + 1)},
])
def test_an_op_over_a_cap_fails_by_name(changes):
    assert _rule(_with_op(_op(**changes))) == "over_cap"


@pytest.mark.parametrize("limits", [
    Limits(per_minute=0), Limits(per_minute=10, per_day=0), Limits(per_minute=True),
    Limits(per_minute=MAX_PER_MINUTE + 1), Limits(per_minute=100, per_day=MAX_PER_DAY + 1),
])
def test_a_limit_out_of_range_fails_by_name(limits):
    assert _rule(_with(limits=limits)) == "over_cap"


def test_a_limit_at_its_cap_passes():
    validate(_with(limits=Limits(per_minute=MAX_PER_MINUTE, per_day=MAX_PER_DAY)), CLIENT_HOSTS)
    assert ZOHO_BOOKS.limits.per_minute == 100


# ── Query shapes (review P2) ────────────────────────────────────────────────


@pytest.mark.parametrize("shape", [
    r".*", r"[^x]+", "[a-z&=#\n]+", r"(?s).+", r"\d+", r"\d{1,9}", r"\w{1,9}", r"[a-z]+",
    r"[a-z]*", r"(a|b)", r"a|b", r"[a-z.]{1,9}", r"[a-z,]{1,9}", r"[a-z:]{1,9}",
    r"[a-z+]{1,9}", r"[a-z@]{1,9}", r"[a-z ]{1,9}", r"[a-z]{0,9}", r"(?i)[a-z]{1,9}",
    "[a-z]{\u0661}", "[a-z]{1,\u0669}",
])
def test_an_open_query_shape_fails_by_name(shape):
    assert not query_shape_is_closed(shape)
    assert _rule(_with_op(_op(query=(("q", shape),)))) == "query_open_shape"


@pytest.mark.parametrize("shape", [
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}", r"[a-z_]{1,24}", r"[AD]{1}", r"[0-9]{1,20}",
    r"[1-4]{0,1}[0-9]{1}",
])
def test_a_closed_query_shape_passes(shape):
    assert query_shape_is_closed(shape)


def test_each_zoho_query_shape_is_closed_and_takes_its_real_values():
    op = ZOHO_BOOKS.op("list_invoices")
    shapes = dict(op.query)
    for shape in shapes.values():
        assert query_shape_is_closed(shape)
    for key, value in (("date_start", "2026-01-31"), ("status", "partially_paid"),
                       ("sort_column", "due_date"), ("sort_order", "D"),
                       ("customer_id", "4600000000012345"), ("page", "12"), ("per_page", "49")):
        assert build(ZOHO_BOOKS, "list_invoices", {key: value}).query == ((key, value),)


@pytest.mark.parametrize("value", ["a&b=c", "x\n", "a#b", "a b", "\uff06", "a.b", "a,b"])
def test_a_query_value_with_a_breaker_is_refused(value):
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"status": value})
    assert caught.value.why == "shape"


def test_a_door_row_with_an_open_query_shape_cannot_load():
    with pytest.raises(ValueError, match="not closed"):
        Route("GET", "/v1/files", tool="", cls="A", op="list_files", title="List.",
              query_shapes=(("q", r".*"),), api=True)


# ── The page size (review P3) ───────────────────────────────────────────────


@pytest.mark.parametrize("shape", [r"[0-9]{1,2}", r"[0-9]{1,3}", r"[1-5]{0,1}[0-9]{1}",
                                   r"[0-9]{3}"])
def test_a_size_shape_above_the_page_size_fails_by_name(shape):
    op = _op(query=(("page", r"[0-9]{1,4}"), ("per_page", shape)),
             paging=Paging("page", "per_page", 50))
    assert _rule(_with_op(op)) == "page"


def test_build_refuses_a_size_above_the_page_size():
    loose = _op(name="list_loose", query=(("page", r"[0-9]{1,4}"), ("per_page", r"[0-9]{1,3}")),
                paging=Paging("page", "per_page", 50))
    tpl = dataclasses.replace(ZOHO_BOOKS, operations=(loose,))
    for value in (51, "51", "999"):
        with pytest.raises(BadCall) as caught:
            build(tpl, "list_loose", {"per_page": value})
        assert (caught.value.name, caught.value.why) == ("per_page", "size")
    assert build(tpl, "list_loose", {"per_page": 50}).query == (("per_page", "50"),)
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"per_page": 201})
    assert caught.value.why == "size"


@pytest.mark.parametrize(("field", "value"), [
    ("summary", "Reads https://books.example.com for the invoices."),
    ("summary", "Reads www.zohoapis.com for the invoices."),
    ("summary", "Reads books.example.com for the invoices."),
    ("summary", "Reads 10.0.0.8 for the invoices."),
    ("label", "Authorization: Zoho-oauthtoken"),
    ("summary", "Send the Bearer value."),
    ("summary", "The api_key goes here."),
    ("summary", "Uses 1000.0123456789abcdef0123456789abcdef as the key."),
    ("label", "a" * 40),
])
def test_a_secret_url_host_or_header_in_a_stored_field_fails_by_name(field, value):
    assert _rule(_with(**{field: value})) == "secret_in_field"


@pytest.mark.parametrize("sign_in", [
    SignIn(kind="oauth_code", header="Authorization", scheme="Zoho-oauthtoken 1000.abc",
           client="zoho"),
    SignIn(kind="oauth_code", header="Authorization: x", scheme="Zoho-oauthtoken",
           client="zoho"),
])
def test_a_value_in_a_sign_in_name_fails_by_name(sign_in):
    assert _rule(_with(sign_in=sign_in)) == "secret_in_field"


@pytest.mark.parametrize("sign_in", [
    SignIn(kind="oauth_code", header="Authorization", scheme="A" * 32, client="zoho"),
    SignIn(kind="oauth_code", header="X" * 44, scheme="Zoho-oauthtoken", client="zoho"),
    SignIn(kind="key_header", header="X-Refresh-Token-Abcdef0123456789abcdef0123456789"),
    SignIn(kind="oauth_code", header="Authorization", scheme="Oauthtoken", client="zoho"),
])
def test_a_secret_in_the_scheme_or_the_header_fails_by_name(sign_in):
    assert _rule(_with(sign_in=sign_in)) == "secret_in_field"


def test_the_real_zoho_scheme_and_header_pass():
    assert ZOHO_BOOKS.sign_in.scheme == "Zoho-oauthtoken"
    assert ZOHO_BOOKS.sign_in.header == "Authorization"
    validate(ZOHO_BOOKS, CLIENT_HOSTS)
    for header in ("X-API-Key", "Api-Key", "X-Key"):
        tpl = _with(sign_in=SignIn(kind="key_header", header=header),
                    hosts=(("us", "https://api.example.com"),))
        validate(tpl, CLIENT_HOSTS)


# ── Private hosts (review P3, advisory) ─────────────────────────────────────


@pytest.mark.parametrize("host", [
    "https://books.local", "https://api.internal", "https://a.localhost", "https://nas.lan",
    "https://router.home", "https://erp.corp", "https://xn--bcher-kva.example",
    "https://api.xn--p1ai",
])
def test_a_private_or_idn_host_with_no_client_fails_by_name(host):
    tpl = _with(sign_in=SignIn(kind="key_header", header="X-Key"), hosts=(("us", host),))
    assert _rule(tpl) == "private_host"


def test_a_client_host_list_still_rules_a_client_template():
    tpl = _with(hosts=(("us", "https://books.local"),))
    assert _rule(tpl) == "foreign_host"


def test_a_title_with_a_url_fails_by_name():
    assert _rule(_with_op(_op(title="Read https://x.example.com/v1."))) == "secret_in_field"


@pytest.mark.parametrize("sign_in", [
    SignIn(kind="cookie"),
    SignIn(kind="key_header"),
    SignIn(kind="key_query"),
    SignIn(kind="key_header", header="X-Key", query_key="key"),
    SignIn(kind="key_header", header="X-Key", client="zoho"),
])
def test_a_bad_sign_in_fails_by_name(sign_in):
    assert _rule(_with(sign_in=sign_in)) == "sign_in"


def test_an_op_that_names_a_context_key_fails_by_name():
    op = _op(query=(("organization_id", r"[0-9]{1,20}"),))
    assert _rule(_with_op(op)) == "context_arg"
    op = _op(path="/v1/{organization_id}", path_shapes=(("organization_id", r"[0-9]{1,20}"),))
    assert _rule(_with_op(op)) == "context_arg"


def test_a_shape_read_with_a_required_argument_fails_by_name():
    get = ZOHO_BOOKS.op("get_invoice")
    others = tuple(o for o in ZOHO_BOOKS.operations if o is not get)
    tpl = _with(operations=(*others, dataclasses.replace(get, shape_read=True)))
    assert _rule(tpl) == "shape_read"


def test_a_total_on_an_op_with_no_paging_fails_by_name():
    assert _rule(_with_op(_op(total=Total("items", "amount")))) == "total"


def test_paging_on_a_key_the_op_does_not_name_fails_by_name():
    assert _rule(_with_op(_op(paging=Paging("page", "per_page", 10)))) == "page"


@pytest.mark.parametrize(("changes", "rule"), [
    ({"id": "Zoho-Books"}, "id"),
    ({"label": ""}, "text"),
    ({"context": ("organization_id", "organization_id")}, "context"),
    ({"operations": ()}, "op_name"),
])
def test_a_bad_header_fails_by_name(changes, rule):
    assert _rule(_with(**changes)) == rule


def test_a_bad_op_name_fails_by_name():
    assert _rule(_with_op(_op(name="Read-Thing"))) == "op_name"


# ── Purity ──────────────────────────────────────────────────────────────────


def test_the_api_package_reads_no_environment_and_no_integration_resolver():
    for path in sorted(API_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert not (node.attr == "environ" and getattr(node.value, "id", "") == "os"), path
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names]
                module = getattr(node, "module", None) or ""
                for name in [module, *names]:
                    assert not name.startswith("acb_skills"), path
                    assert name not in ("os", "httpx", "requests"), path
                    assert "settings" not in name, path


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_is_declared_and_empty_by_default():
    assert Settings.model_fields["api_connections_orgs"].default == ""


def test_the_flag_is_off_by_default_and_reads_each_call(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "api_connections_orgs", "", raising=False)
    assert not api_connections_allowed("acme")
    monkeypatch.setattr(settings, "api_connections_orgs", "acme", raising=False)
    assert api_connections_allowed(" ACME")
    assert not api_connections_allowed("globex")
    assert not api_connections_allowed(None)
    assert not api_connections_allowed("")
    monkeypatch.setattr(settings, "api_connections_orgs", "*", raising=False)
    assert api_connections_allowed("globex")
    assert not api_connections_allowed(None)


def test_the_flag_has_one_reader():
    readers = []
    for base in (ROOT / "apps", ROOT / "packages"):
        for path in base.rglob("*.py"):
            if "api_connections_orgs" in path.read_text(encoding="utf-8", errors="ignore"):
                readers.append(path.relative_to(ROOT).as_posix())
    assert sorted(readers) == [
        "packages/acb_common/acb_common/api_connections_flag.py",
        "packages/acb_common/acb_common/flag_registry.py",
    ]


# ── API-11: Salesforce, a host for each customer (§2.13, SF1) ──────────────


def _sf(**changes) -> object:
    from gateway.connections.api.salesforce import SALESFORCE

    return dataclasses.replace(SALESFORCE, **changes)


def test_salesforce_names_a_suffix_of_the_code_and_no_host():
    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.connections.api.template import HOST_SUFFIXES

    assert template("salesforce") is SALESFORCE
    assert SALESFORCE.hosts == () and SALESFORCE.host_suffix in HOST_SUFFIXES
    assert HOST_SUFFIXES == (".my.salesforce.com",)
    assert SALESFORCE.sign_in.kind == "client_credentials" and not SALESFORCE.sign_in.client
    assert all(op.cls == "A" and op.paging is None for op in SALESFORCE.operations)
    assert {op.name for op in SALESFORCE.operations} == {
        "list_recent", "search_records", "get_record", "list_views", "view_results"}
    assert all("/v62.0/" in op.path for op in SALESFORCE.operations)


@pytest.mark.parametrize("suffix", [".salesforce.com", ".evil.com", "my.salesforce.com",
                                    ".force.com", ".my.salesforce.com.evil.com"])
def test_a_suffix_off_the_list_fails_by_name(suffix):
    assert _rule(_sf(host_suffix=suffix)) == "foreign_host"


def test_hosts_and_a_suffix_together_fail_by_name():
    assert _rule(_sf(hosts=(("us", "https://acme.my.salesforce.com"),))) == "http_host"


def test_client_credentials_with_a_host_list_fails_by_name():
    from gateway.connections.api.salesforce import SALESFORCE

    assert _rule(_with(sign_in=SALESFORCE.sign_in)) == "sign_in"


@pytest.mark.parametrize("path", [
    "/services/data/v62.x/recent", "/services/data/62.0/recent", "/services/data/v62.00/recent",
    "/services/data/v62..0/recent", "/services/data/a.b/recent", "/services/data/v6200.0/recent",
    "/services/data/.v62/recent", "/services/data/v62.0.1/recent",
])
def test_a_dot_other_than_the_version_form_fails_by_name(path):
    assert _rule(_with_op(_op(path=path))) == "free_path"


def test_the_version_form_passes():
    validate(_with_op(_op(path="/services/data/v62.0/recent")), CLIENT_HOSTS)


def test_a_count_of_salesforce_is_1_to_49():
    from gateway.connections.api.salesforce import SALESFORCE

    for value in ("1", "49", 7):
        build(SALESFORCE, "list_recent", {"limit": value})
    for value in ("0", "00", 0):
        with pytest.raises(BadCall) as caught:
            build(SALESFORCE, "list_recent", {"limit": value})
        assert caught.value.why == "size"
    with pytest.raises(BadCall):
        build(SALESFORCE, "list_recent", {"limit": "50"})
    with pytest.raises(BadCall):
        build(SALESFORCE, "search_records", {"q": "acme", "overallLimit": "0"})


def test_a_bound_that_the_shape_can_pass_fails_by_name():
    op = _op(query=(("limit", r"[0-9]{1,3}"),), bounds=(("limit", 49),))
    assert _rule(_with_op(op)) == "page"


@pytest.mark.parametrize("args", [
    {"q": "two words"}, {"q": "a"}, {"q": "acme&x=1"}, {"q": "acme.com"},
    {"sobject": "Account/x"}, {"soql": "SELECT Id FROM Account"},
])
def test_search_records_takes_one_word_and_no_free_query(args):
    from gateway.connections.api.salesforce import SALESFORCE

    with pytest.raises(BadCall):
        build(SALESFORCE, "search_records", args)


@pytest.mark.parametrize("value", ["../x", "Account/x", "Acc.ount", "", "a" * 81, "%2e"])
def test_get_record_keeps_the_object_in_its_place(value):
    from gateway.connections.api.salesforce import SALESFORCE

    with pytest.raises(BadCall):
        build(SALESFORCE, "get_record", {"object": value, "record_id": "001000000000001AAA"})


@pytest.mark.parametrize("token_path", ["", "/services/{x}/token", "services/oauth2/token",
                                        "/services/oauth2/token/", "/a/../token"])
def test_client_credentials_names_a_plain_token_path(token_path):
    from gateway.connections.api.salesforce import SALESFORCE

    assert _rule(_sf(sign_in=dataclasses.replace(SALESFORCE.sign_in, token_path=token_path))) == "sign_in"


def test_only_client_credentials_names_a_token_path():
    assert _rule(_with(sign_in=dataclasses.replace(ZOHO_BOOKS.sign_in, token_path="/oauth/token"))) == "sign_in"


# ── API-8a S3a: the sign-in none, the presets and the org rules (task 4738) ──
#
# Mutations, measured on 2026-12-01. Each one broke the tests named:
# - ``_check_sign_in`` lets ``none`` name a header: the ``none`` test.
# - ``validate_org`` skips the header list: the header and scheme tests.
# - it skips the preset check of the path or the query: the preset test.
# - ``preset_operation`` drops the bound of ``page_size``: the 0 and 50 test.
# - it skips GET only, one host, or the kinds of an org: their tests.

import sys  # noqa: E402

from gateway.connections.api.template import (  # noqa: E402
    ORG_KEY_HEADERS,
    ORG_KEY_SCHEMES,
    PATH_PRESETS,
    SHAPE_PRESETS,
    SIGN_INS,
    preset_operation,
    validate_org,
)

from tests.unit import _api_call_fakes as _fakes  # noqa: E402

#: The module, not the function ``template`` that the package exports.
_tpl = sys.modules["gateway.connections.api.template"]


def _org(kind: str = "none", **changes) -> object:
    return _fakes.org_template(kind, **changes)


def _org_rule(tpl: object) -> str:
    with pytest.raises(TemplateError) as caught:
        validate_org(tpl, CLIENT_HOSTS)
    return caught.value.rule


def _org_op(**changes) -> Operation:
    base = preset_operation("read_thing", "/v1/things", "Read the things.", {}, {})
    return dataclasses.replace(base, **changes)


def test_none_is_a_sign_in_of_the_closed_list():
    assert SIGN_INS == ("oauth_code", "key_header", "key_query", "basic",
                        "client_credentials", "none")


@pytest.mark.parametrize("kind", ["none", "key_header"])
def test_an_org_template_of_each_kind_passes_the_org_rules(kind):
    validate_org(_org(kind), CLIENT_HOSTS)
    validate(_org(kind), CLIENT_HOSTS)


@pytest.mark.parametrize("sign_in", [
    SignIn(kind="none", header="Authorization"),
    SignIn(kind="none", scheme="Bearer"),
    SignIn(kind="none", query_key="api_key"),
    SignIn(kind="none", client="zoho"),
    SignIn(kind="none", token_path="/oauth/token"),
])
def test_sign_in_none_names_no_header_scheme_client_or_key(sign_in):
    assert _rule(_org("none", sign_in=sign_in)) == "sign_in"


def test_the_t1_templates_pass_validate_and_fail_the_org_rules():
    for one in TEMPLATES.values():
        validate(one, CLIENT_HOSTS)
        assert _org_rule(one) in ("sign_in", "http_host")


# The header list (§2.14, E4)


def test_the_closed_header_and_scheme_lists_are_pinned():
    assert ORG_KEY_HEADERS == ("Authorization", "X-API-Key", "Api-Key")
    assert ORG_KEY_SCHEMES == ("", "Bearer", "Token")


@pytest.mark.parametrize("header", ORG_KEY_HEADERS)
@pytest.mark.parametrize("scheme", ORG_KEY_SCHEMES)
def test_each_header_and_scheme_of_the_lists_passes(header, scheme):
    validate_org(_org("key_header", header=header, scheme=scheme), CLIENT_HOSTS)


@pytest.mark.parametrize("header", ["Host", "Transfer-Encoding", "Content-Length",
                                    "X-Forwarded-For", "X-Custom", "Origin"])
def test_a_header_outside_the_list_fails_the_org_rules(header):
    tpl = _org("key_header", header=header, scheme="")
    validate(tpl, CLIENT_HOSTS)  # the grammar of a T1 header lets it in
    assert _org_rule(tpl) == "sign_in"


@pytest.mark.parametrize("header", ["Cookie", "authorization", "x-api-key", "X-Api-Key-2"])
def test_a_header_word_outside_the_list_fails_too(header):
    assert _org_rule(_org("key_header", header=header, scheme="")) in ("sign_in", "secret_in_field")


@pytest.mark.parametrize("scheme", ["Basic", "Zoho-oauthtoken", "Digest", "Key"])
def test_a_scheme_off_the_list_fails_the_org_rules(scheme):
    tpl = _org("key_header", header="Authorization", scheme=scheme)
    validate(tpl, CLIENT_HOSTS)
    assert _org_rule(tpl) == "sign_in"


@pytest.mark.parametrize("kind", ["oauth_code", "key_query", "basic", "client_credentials"])
def test_an_org_template_signs_in_with_none_or_key_header_only(kind):
    sign_in = {
        "oauth_code": SignIn(kind="oauth_code", header="Authorization", scheme="Bearer"),
        "key_query": SignIn(kind="key_query", query_key="api_key"),
        "basic": SignIn(kind="basic"),
        "client_credentials": SignIn(kind="client_credentials", header="Authorization",
                                     scheme="Bearer", token_path="/oauth/token"),
    }[kind]
    assert _org_rule(_org(kind, sign_in=sign_in)) in ("sign_in", "http_host")


# The presets (§2.14, E1)


def test_the_presets_are_the_patterns_of_the_spec():
    assert dict(SHAPE_PRESETS) == {
        "id": r"[A-Za-z0-9_\-]{1,64}",
        "number": r"[0-9]{1,9}",
        "page_size": r"[1-4]{0,1}[0-9]{1}",
        "word": r"[a-z_]{1,32}",
        "search_word": r"[A-Za-z0-9_\-]{2,64}",
        "date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    }
    assert frozenset({"id", "number"}) == PATH_PRESETS
    assert len(set(SHAPE_PRESETS.values())) == len(SHAPE_PRESETS)


@pytest.mark.parametrize("name", sorted(SHAPE_PRESETS))
def test_each_preset_passes_the_closed_grammar_of_its_place(name):
    pattern = SHAPE_PRESETS[name]
    assert query_shape_is_closed(pattern), name
    if name in PATH_PRESETS:
        assert path_shape_is_closed(pattern), name


def test_the_page_size_preset_is_the_salesforce_count():
    from gateway.connections.api import salesforce

    assert SHAPE_PRESETS["page_size"] == salesforce._COUNT
    assert _tpl.PAGE_SIZE_MOST == salesforce._MOST == 49


@pytest.mark.parametrize("size", ["0", "00", "50", "99", "100"])
def test_a_page_size_key_refuses_0_and_50(size):
    with pytest.raises(BadCall):
        build(_org(), "list_posts", {"limit": size})


@pytest.mark.parametrize("size", ["1", "9", "49"])
def test_a_page_size_key_takes_1_to_49(size):
    assert build(_org(), "list_posts", {"limit": size}).query == (("limit", size),)


def test_a_preset_operation_is_a_get_of_class_a_with_the_bound_of_each_page_size_key():
    op = preset_operation("list_posts", "/posts", "List the posts.", {},
                          {"limit": "page_size", "after": "page_size", "q": "search_word"})
    assert (op.method, op.cls) == ("GET", "A")
    assert op.query == (("after", SHAPE_PRESETS["page_size"]), ("limit", SHAPE_PRESETS["page_size"]),
                        ("q", SHAPE_PRESETS["search_word"]))
    assert op.bounds == (("after", 49), ("limit", 49))


@pytest.mark.parametrize(("path_keys", "query_keys"), [
    ({"post_id": "word"}, {}),
    ({"post_id": "date"}, {}),
    ({"post_id": "page_size"}, {}),
    ({"post_id": "SENTINEL-PATTERN-[a-z]{1,9}"}, {}),
    ({}, {"q": "free_text"}),
    ({}, {"q": r"[a-z]{1,9}"}),
    ({}, {"q": None}),
    ([], {}),
])
def test_a_name_that_is_not_a_preset_of_its_place_fails_by_name(path_keys, query_keys):
    with pytest.raises(TemplateError) as caught:
        preset_operation("get_post", "/posts/{post_id}", "Read one post.", path_keys, query_keys)
    assert caught.value.rule == "preset"
    assert "SENTINEL" not in str(caught.value) and "post_id" not in str(caught.value)


# The org rules (§2.14, OT6)


@pytest.mark.parametrize("op", [
    _org_op(path="/v1/things/{thing}", path_shapes=(("thing", r"[a-z]{1,9}"),)),
    _org_op(path="/v1/things/{thing}", path_shapes=(("thing", SHAPE_PRESETS["word"]),)),
    _org_op(query=(("q", r"[a-z]{1,9}"),)),
    _org_op(query=(("q", r"[A-Za-z0-9]{1,64}"),)),
    _org_op(query=(("limit", SHAPE_PRESETS["page_size"]),)),
], ids=["path_pattern", "query_preset_in_path", "query_pattern", "near_preset",
        "page_size_with_no_bound"])
def test_a_pattern_in_place_of_a_preset_fails_the_org_rules(op):
    tpl = _org(operations=(op,))
    validate(tpl, CLIENT_HOSTS)
    assert _org_rule(tpl) == "preset"


def test_a_client_fails_the_org_rules():
    from gateway.crm_sources.zoho.auth import API_HOSTS

    host = f"https://{sorted(API_HOSTS)[0]}"
    tpl = _org(hosts=(("in", host),), sign_in=SignIn(
        kind="oauth_code", header="Authorization", scheme="Bearer", client="zoho"))
    validate(tpl, CLIENT_HOSTS)
    assert _org_rule(tpl) == "sign_in"
    with pytest.raises(TemplateError) as caught:
        _tpl._check_org_sign_in(_org("key_header", sign_in=SignIn(
            kind="key_header", header="Authorization", scheme="Bearer", client="zoho")))
    assert caught.value.rule == "foreign_host"


@pytest.mark.parametrize("op", [
    _org_op(method="POST", cls="B", always_confirm=True),
    _org_op(method="DELETE", cls="C", always_confirm=True),
    _org_op(cls="B", always_confirm=True),
], ids=["post", "delete", "get_of_class_b"])
def test_a_method_other_than_get_or_a_write_fails_the_org_rules(op):
    tpl = _org(operations=(op,))
    validate(tpl, CLIENT_HOSTS)
    assert _org_rule(tpl) == "method"


@pytest.mark.parametrize(("changes", "rule"), [
    ({"hosts": (("main", _fakes.ORG_HOST), ("eu", "https://eu.example.com"))}, "http_host"),
    ({"hosts": (), "host_suffix": ".my.salesforce.com"}, "http_host"),
    ({"context": ("account_id",)}, "context"),
], ids=["two_hosts", "host_suffix", "context"])
def test_two_hosts_a_suffix_or_a_context_key_fail_the_org_rules(changes, rule):
    tpl = _org("key_header", **changes)
    validate(tpl, CLIENT_HOSTS)
    assert _org_rule(tpl) == rule


@pytest.mark.parametrize("changes", [
    {"shape_read": True},
    {"secret_fields": ("token",)},
    {"query": (("page", SHAPE_PRESETS["number"]), ("limit", SHAPE_PRESETS["page_size"])),
     "bounds": (("limit", 49),), "paging": Paging(page_key="page", size_key="limit", size=49)},
], ids=["shape_read", "secret_fields", "paging"])
def test_an_op_with_a_mark_that_s3_does_not_take_fails_the_org_rules(changes):
    tpl = _org(operations=(_org_op(**changes),))
    validate(tpl, CLIENT_HOSTS)
    assert _org_rule(tpl) == "org_op"


def test_too_many_ops_or_query_keys_fail_the_org_rules():
    ops = tuple(_org_op(name=f"read_{i}") for i in range(_tpl.MAX_ORG_OPS + 1))
    assert _org_rule(_org(operations=ops)) == "over_cap"
    validate_org(_org(operations=ops[:-1]), CLIENT_HOSTS)
    keys = {f"k{i}": "number" for i in range(_tpl.MAX_ORG_QUERY_KEYS + 1)}
    wide = preset_operation("read_wide", "/v1/things", "Read the things.", {}, keys)
    assert _org_rule(_org(operations=(wide,))) == "over_cap"
    keys.pop("k0")
    narrow = preset_operation("read_wide", "/v1/things", "Read the things.", {}, keys)
    validate_org(_org(operations=(narrow,)), CLIENT_HOSTS)


@pytest.mark.parametrize("host", ["https://printer.local", "https://xn--80ak6aa92e.com",
                                  "https://10.0.0.1", "http://api.example.com",
                                  "https://api.example.com:8443"])
def test_a_private_ip_port_or_http_host_fails_validate_for_an_org_template(host):
    assert _org_rule(_org(host=host)) in ("http_host", "private_host")
