"""BC-OP-3: the read tools of Business Central (§3.8.15.5), against the fake.

The tools run against the fake BC server, which serves SYNTHETIC answers. A
pass here is never a pass of a recorded case (``apps/connectors/AGENTS.md``
rule 5). The fences of BC-D8 are in ``test_tally_bridge_fences.py``.
"""

from __future__ import annotations

import asyncio
import json
import socket
import sys
import time
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from mcp import types

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from tally_bridge import __version__, calllog  # noqa: E402
from tally_bridge.bc.credentials import BcCredential  # noqa: E402
from tally_bridge.bc.reader import client as bc_client  # noqa: E402
from tally_bridge.bc.reader.errors import (  # noqa: E402
    BcAuth,
    BcBusy,
    BcDown,
    BcForbidden,
    BcNotFound,
    BcPageMissing,
    BcServiceOff,
    BcTimeout,
    BcTls,
    BcUnreadable,
)
from tally_bridge.bc.tools import build_bc_server  # noqa: E402
from tally_bridge.bc.tools import server as bc_server  # noqa: E402
from tally_bridge.bc.tools import values as bc_values  # noqa: E402
from tally_bridge.bc.tools.guard import bc_errors  # noqa: E402
from tally_bridge.bc.tools.values import money, quantity  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.tools.base import MAX_ANSWER_BYTES, NONE_ALLOWED, READ_ONLY  # noqa: E402

from tests.unit.bc_fake_server import INSTANCE, KEY, USER, FakeBc  # noqa: E402

TRADING = "SYNTHETIC Trading Ltd"
KAYS = "SYNTHETIC Kay's Stores & Co"
BOTH = (TRADING, KAYS)

#: Each tool, the inputs of one good call, and the keys of each row.
CALLS = {
    "bc_customers": (
        {"company": TRADING},
        {"number", "name", "balance_due", "credit_limit", "currency", "blocked"},
    ),
    "bc_vendors": ({"company": TRADING}, {"number", "name", "balance", "currency", "blocked"}),
    "bc_items": (
        {"company": TRADING},
        {"number", "name", "inventory", "unit_price", "unit_cost", "base_unit"},
    ),
    "bc_gl_entries": (
        {"company": TRADING, "from_date": "2026-04-01", "to_date": "2026-06-30"},
        {"entry", "date", "document_type", "document_no", "account", "description", "debit",
         "credit"},
    ),
    "bc_customer_ledger": (
        {"company": KAYS, "customer": "C00010", "from_date": "2026-04-01",
         "to_date": "2026-06-30"},
        {"entry", "date", "document_type", "document_no", "description", "amount", "remaining",
         "due_date", "open"},
    ),
    "bc_vendor_ledger": (
        {"company": KAYS, "vendor": "V00010", "from_date": "2026-04-01",
         "to_date": "2026-06-30"},
        {"entry", "date", "document_type", "document_no", "description", "amount", "remaining",
         "due_date", "open"},
    ),
    "bc_sales_documents": (
        {"company": TRADING, "type": "order", "from_date": "2026-04-01",
         "to_date": "2026-06-30"},
        {"number", "date", "customer_number", "customer_name", "status", "amount_excl_tax",
         "amount_incl_tax", "currency"},
    ),
    "bc_vendor_documents": (
        {"company": TRADING, "type": "invoice", "from_date": "2026-04-01",
         "to_date": "2026-06-30"},
        {"number", "date", "vendor_number", "vendor_name", "status", "amount_excl_tax",
         "amount_incl_tax", "currency"},
    ),
    "bc_balance_at_date": (
        {"company": TRADING, "date": "2026-06-30"},
        {"account", "name", "account_type", "balance_debit", "balance_credit"},
    ),
    "bc_document_lines": (
        {"company": TRADING, "type": "sales_order", "number": "SO-0001"},
        {"line", "line_type", "number", "description", "quantity", "unit", "unit_price",
         "discount", "invoice_discount", "amount_excl_tax", "tax_code", "tax_percent",
         "tax_amount", "amount_incl_tax", "net_excl_tax", "net_incl_tax"},
    ),
    "bc_totals": (
        {"company": TRADING, "type": "gl", "from_date": "2026-04-01", "to_date": "2026-06-30",
         "accounts": ["13100", "40100"]},
        {"account", "entries", "debit", "credit", "net"},
    ),
}
#: The amount fields of each tool, which must be decimal text or null.
AMOUNTS = {
    "balance_due", "credit_limit", "balance", "unit_price", "unit_cost", "debit", "credit",
    "amount", "remaining", "amount_excl_tax", "amount_incl_tax", "balance_debit",
    "balance_credit", "inventory", "net", "discount", "invoice_discount", "tax_percent",
    "tax_amount", "quantity", "net_excl_tax", "net_incl_tax",
}


@pytest.fixture
def fake():
    bc = FakeBc()
    bc.services.add("VendorLedgerEntries")
    bc.start()
    yield bc
    bc.stop()


async def _no_wait(seconds: float) -> None:
    return None


def _settings(url: str, allowed=BOTH, **kw) -> Settings:
    base = dict(
        bc_url=url, bc_instance=INSTANCE, bc_tls="plain", bc_auth="basic",
        allowed_companies=tuple(allowed),
    )
    base.update(kw)
    return Settings(**base).validate()  # type: ignore[arg-type]


def _server(url: str, allowed=BOTH, **kw):
    settings = _settings(url, allowed, **kw)
    client = bc_client.BcClient(
        settings, BcCredential(USER, KEY), sleep=_no_wait, jitter=lambda lo, hi: 1.0
    )
    return build_bc_server(client, settings)


async def _call(server, tool: str, args: dict | None = None):
    req = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=tool, arguments=args or {}),
    )
    result = await server._mcp_server.request_handlers[types.CallToolRequest](req)
    return result.root


def _ok(result) -> dict:
    assert result.isError is not True, result.content[0].text
    return json.loads(result.content[0].text)


def _err(result) -> str:
    assert result.isError is True, result.content[0].text
    return result.content[0].text


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# -- the list of tools ----------------------------------------------------------


async def test_the_server_has_the_twelve_bc_tools_each_read_only(fake):
    tools = await _server(fake.url).list_tools()
    assert sorted(t.name for t in tools) == sorted(["bc_companies", *CALLS])
    for t in tools:
        assert t.annotations == READ_ONLY, t.name


async def test_metorite_shows_the_tools_directly(fake):
    """§3.8.15.5, "The budget of tools/list". Metorite hides the tools of a
    server behind loaders above ``SERVER_SCHEMA_TOKENS`` or 12 tools, and the
    model then reads 80 characters of each description. The count is the one
    of the orchestrator. It puts the connector name before each tool name, so
    the test uses the longest name that Metorite accepts."""
    pytest.importorskip("agent_framework", reason=NO_MAF)
    from agent_framework import FunctionTool
    from orchestrator._maf_mcp import (
        DIRECT_TOOLS_MAX,
        INDEX_LINE_CHARS,
        SERVER_SCHEMA_TOKENS,
        schema_tokens,
    )

    tools = await _server(fake.url).list_tools()
    longest = "bc-" + "desktop-" * 5 + "office7"
    assert len(longest) == 50
    cost = schema_tokens([
        FunctionTool(
            name=f"{longest}_{t.name}", description=t.description, input_model=t.inputSchema
        )
        for t in tools
    ])
    assert 700 < cost <= SERVER_SCHEMA_TOKENS, cost
    assert len(tools) <= DIRECT_TOOLS_MAX
    # Many servers in one run can still bring the loaders. Then only the first
    # characters show, so each short description is whole there.
    for t in tools:
        assert len(t.description) <= INDEX_LINE_CHARS or t.name == "bc_totals", t.name


#: The Windows job installs the connector alone. The Metorite half of a check
#: then skips there, and the connector half still runs.
NO_MAF = "agent_framework is part of Metorite, not of the connector"

WRONG_NAMES = [
    ("bc_totals", {"customer": "C00010"}), ("bc_gl_entries", {"account_no": "20100"}),
    ("bc_sales_documents", {"party": "C00010"}),
]


def _wrong_call(tool: str, wrong: dict) -> dict:
    args = {"company": TRADING, "from_date": "2026-04-01", "to_date": "2026-06-30", **wrong}
    if tool != "bc_gl_entries":
        args["type"] = "sales_order" if tool == "bc_totals" else "order"
    return args


async def _metorite_refuses(server, tool: str, args: dict) -> None:
    """The check that the agent framework of Metorite makes before a call."""
    pytest.importorskip("agent_framework", reason=NO_MAF)
    from agent_framework._tools import _validate_arguments_against_schema

    schema = {t.name: t.inputSchema for t in await server.list_tools()}[tool]
    with pytest.raises(TypeError, match="Unexpected argument"):
        _validate_arguments_against_schema(arguments=args, schema=schema, tool_name=tool)


@pytest.mark.parametrize("tool,wrong", WRONG_NAMES)
async def test_a_wrong_input_name_is_refused_and_never_widens_a_read(fake, tool, wrong):
    """The bridge dropped an unknown input before. A total of one customer
    would be the total of all."""
    text = _err(await _call(_server(fake.url), tool, _wrong_call(tool, wrong)))
    assert text.startswith("An input name is wrong. The inputs are: ") and "from_date" in text
    assert fake.seen == []


@pytest.mark.parametrize("tool,wrong", [*WRONG_NAMES, ("bc_gl_entries", {"account": "13100"})])
async def test_metorite_refuses_a_name_that_the_schema_does_not_have(fake, tool, wrong):
    """Metorite drops an unknown input in silence when the schema allows it."""
    await _metorite_refuses(_server(fake.url), tool, _wrong_call(tool, wrong))


async def test_the_old_account_input_still_filters(fake):
    """A call saved against version 0.1 sends ``account``. A run that holds
    the old schema forwards it. It must filter, and never widen the read."""
    server = _server(fake.url)
    args = {"company": TRADING, "from_date": "2026-04-01", "to_date": "2026-06-30"}
    old = _ok(await _call(server, "bc_gl_entries", {**args, "account": "13100"}))
    assert "(accountNumber eq '13100')" in fake.seen[-1].query["$filter"]
    assert old == _ok(await _call(server, "bc_gl_entries", {**args, "accounts": ["13100"]}))
    both = {**args, "account": "13100", "accounts": ["20100"]}
    _ok(await _call(server, "bc_gl_entries", both))
    asked = fake.seen[-1].query["$filter"]
    assert "'13100'" in asked and "'20100'" in asked
    seen = len(fake.seen)
    assert _err(await _call(server, "bc_gl_entries", {**args, "account": ""})) == bc_server.BLANK
    assert "is wrong" in _err(await _call(server, "bc_totals", {**args, "type": "gl", "account": "1"}))
    assert len(fake.seen) == seen
    # A new run sees the new schema, which does not name it.
    schema = {t.name: t.inputSchema for t in await server.list_tools()}["bc_gl_entries"]
    assert "account" not in schema["properties"]


async def test_each_schema_names_all_its_inputs(fake):
    for t in await _server(fake.url).list_tools():
        if t.name != "bc_companies":  # it has no input that could narrow a read
            assert t.inputSchema["additionalProperties"] is False, t.name


async def test_no_tool_takes_a_url_a_path_or_a_filter(fake):
    tools = await _server(fake.url).list_tools()
    names = {p for t in tools for p in t.inputSchema.get("properties", {})}
    assert not names & {"url", "path", "filter", "$filter", "select", "orderby"}, names


# -- each tool answers its shape --------------------------------------------------


@pytest.mark.parametrize("tool", sorted(CALLS))
async def test_each_tool_answers_its_shape(fake, tool):
    args, keys = CALLS[tool]
    body = _ok(await _call(_server(fake.url), tool, args))
    assert body["company"] == args["company"]
    assert {"company", "rows", "count", "more"} <= set(body)
    assert body["count"] == len(body["rows"]) > 0
    assert body["more"] is False
    for row in body["rows"]:
        want = set(keys)
        if tool == "bc_sales_documents" and args["type"] == "invoice":
            want |= {"due_date", "remaining"}
        assert set(row) == want, row
        for k in AMOUNTS & set(row):
            assert row[k] is None or isinstance(row[k], str), (k, row[k])


async def test_bc_companies_names_only_allowed_companies(fake):
    server = _server(fake.url, allowed=(TRADING, "SYNTHETIC Gone Ltd"))
    body = _ok(await _call(server, "bc_companies"))
    assert body["mode"] == "api"
    assert body["bc_version"] == "23.0.12034.0"
    assert body["program_version"] == __version__
    assert body["rows"] == [
        {"name": TRADING, "display_name": TRADING, "open": True},
        {"name": "SYNTHETIC Gone Ltd", "display_name": None, "open": False},
    ]
    assert body["count"] == 2 and body["more"] is False
    # The other company of the server stays unnamed.
    assert KAYS not in json.dumps(body)


async def test_customers_answer_amounts_as_decimal_text(fake):
    body = _ok(await _call(_server(fake.url), "bc_customers", {"company": TRADING, "query": "C00010"}))
    assert body["rows"] == [
        {
            "number": "C00010",
            "name": "O'Brien & Co",
            "balance_due": "1250.50",
            "credit_limit": "5000.00",
            "currency": "INR",
            "blocked": None,
        }
    ]


async def test_a_customer_query_with_a_quote_reaches_bc_quoted_and_encoded(fake):
    body = _ok(
        await _call(_server(fake.url), "bc_customers", {"company": TRADING, "query": "O'Brien & Co"})
    )
    assert [r["number"] for r in body["rows"]] == ["C00010"]
    by_number, by_name = fake.seen[-2:]
    assert "O%27%27Brien%20%26%20Co" in by_name.raw_query
    assert by_number.query["$filter"] == "startswith(number,'O''Brien & Co')"
    assert by_name.query["$filter"] == "contains(displayName,'O''Brien & Co')"
    assert set(by_name.query) == {"$filter", "$select", "$top"}  # a list tool has no cursor


def _three(fake, entity: str) -> None:
    """Rows where "AX10" is in a number, in a name, and in both."""
    held = fake._customers if entity == "customers" else fake.api_rows[entity]
    held["value"] = [
        {**held["value"][0], "number": n, "displayName": d}
        for n, d in [("B1", "SYNTHETIC axle AX10"), ("AX10", "SYNTHETIC AX10"), ("AX101", "SYNTHETIC Rim"),
                     ("C1", "SYNTHETIC Hub")]
    ]


@pytest.mark.parametrize("tool,entity", [
    ("bc_customers", "customers"), ("bc_vendors", "vendors"), ("bc_items", "items")])
async def test_a_query_finds_a_number_and_a_name_with_no_or_over_two_fields(fake, tool, entity):
    """Task 7240. BC refuses an ``or`` over two fields, and the fake does too. So a query
    is two reads. A row that both find comes one time, and the limit holds for the sum."""
    assert fake.strict_or
    _three(fake, entity)

    async def ask(**more) -> dict:
        return _ok(await _call(_server(fake.url), tool, {"company": TRADING, "query": "AX10", **more}))

    body = await ask()
    assert [r["number"] for r in body["rows"]] == ["AX10", "AX101", "B1"]
    assert body["count"] == 3 and body["more"] is False
    assert [r["number"] for r in (await ask(limit=3))["rows"]] == ["AX10", "AX101", "B1"]
    for limit in (1, 2):  # with 2, no single read is cut, and the sum is
        cut = await ask(limit=limit)
        assert [r["number"] for r in cut["rows"]] == ["AX10", "AX101"][:limit]
        assert cut["more"] is True and cut["cut_by"] == "limit" and cut["kept"] == limit
    # No number starts with this word, so only the read of the names is cut.
    cut = await ask(query="SYNTHETIC", limit=2)
    assert cut["count"] == 2 and cut["more"] is True and cut["cut_by"] == "limit"

    async def reads(**args) -> list:
        before = len(fake.seen)
        _ok(await _call(_server(fake.url), tool, {"company": TRADING, **args}))
        return [s.query.get("$filter") for s in fake.seen[before:] if s.path.endswith(f"/{entity}")]

    assert await reads() == [None]
    assert len(await reads(query="A" * 20)) == 2
    # A number has 20 characters at most, and BC can refuse a longer text there.
    assert await reads(query="A" * 21) == [f"contains(displayName,'{'A' * 21}')"]


async def test_a_list_tool_says_more_past_its_limit(fake):
    body = _ok(await _call(_server(fake.url), "bc_customers", {"company": TRADING, "limit": 2}))
    assert body["count"] == 2 and body["more"] is True
    assert fake.seen[-1].query["$top"] == "3"


@pytest.mark.parametrize("limit", [0, 51, -1])
async def test_a_list_tool_refuses_a_bad_limit_in_one_sentence(fake, limit):
    text = _err(await _call(_server(fake.url), "bc_customers", {"company": TRADING, "limit": limit}))
    assert text == f"The limit is {limit}. Ask for 1 to 50 rows."
    assert all("customers" not in s.path for s in fake.seen)


async def test_a_long_query_is_refused(fake):
    text = _err(await _call(_server(fake.url), "bc_items", {"company": TRADING, "query": "x" * 101}))
    assert "100 characters" in text
    assert fake.seen == []


async def test_items_keep_the_cost_decimals_and_the_stock_as_text(fake):
    body = _ok(await _call(_server(fake.url), "bc_items", {"company": TRADING, "query": "1000"}))
    assert body["rows"] == [
        {
            "number": "1000",
            "name": "SYNTHETIC Desk",
            "inventory": "12",
            "unit_price": "649.50",
            "unit_cost": "410.12345",
            "base_unit": "PCS",
        }
    ]


async def test_gl_entries_filter_the_range_and_the_account(fake):
    args = {"company": TRADING, "from_date": "2026-04-01", "to_date": "2026-06-30",
            "accounts": ["13100"]}
    body = _ok(await _call(_server(fake.url), "bc_gl_entries", args))
    assert [r["entry"] for r in body["rows"]] == [2, 3]
    assert body["rows"][1]["credit"] == "750.25" and body["rows"][1]["debit"] == "0.00"
    assert fake.seen[-1].query["$filter"] == (
        "(postingDate ge 2026-04-01) and (postingDate le 2026-06-30) and "
        "(accountNumber eq '13100')"
    )


async def test_a_range_over_92_days_is_refused_before_any_read(fake):
    args = {"company": TRADING, "from_date": "2026-01-01", "to_date": "2026-06-30"}
    assert "Ask for 92 days or less" in _err(await _call(_server(fake.url), "bc_gl_entries", args))
    args = {"company": TRADING, "from_date": "01-04-2026", "to_date": "2026-06-30"}
    assert _err(await _call(_server(fake.url), "bc_gl_entries", args)) == (
        "Write from_date as YYYY-MM-DD."
    )
    assert fake.seen == []


async def test_the_customer_ledger_reads_page_25_and_open_only(fake):
    args = {"company": KAYS, "customer": "C00010", "from_date": "2026-04-01",
            "to_date": "2026-06-30", "open_only": True}
    body = _ok(await _call(_server(fake.url), "bc_customer_ledger", args))
    assert body["rows"] == [
        {
            "entry": 101,
            "date": "2026-04-02",
            "document_type": "Invoice",
            "document_no": "SI-0001",
            "description": "SYNTHETIC invoice",
            "amount": "1000.00",
            "remaining": "250.00",
            "due_date": "2026-05-02",
            "open": True,
        }
    ]
    seen = fake.seen[-1]
    assert seen.path.endswith("/CustomerLedgerEntries")
    assert "(Open eq true)" in seen.query["$filter"]
    assert "(Customer_No eq 'C00010')" in seen.query["$filter"]


async def test_the_vendor_ledger_reads_page_29(fake):
    args = {"company": KAYS, "vendor": "V00010", "from_date": "2026-04-01",
            "to_date": "2026-06-30"}
    body = _ok(await _call(_server(fake.url), "bc_vendor_ledger", args))
    assert [r["entry"] for r in body["rows"]] == [301, 302]
    assert body["rows"][0]["amount"] == "-590.00"
    assert fake.seen[-1].path.endswith("/VendorLedgerEntries")


async def test_a_ledger_page_that_is_not_published_names_its_number(fake):
    fake.services.discard("VendorLedgerEntries")
    args = {"company": KAYS, "vendor": "V00010", "from_date": "2026-04-01",
            "to_date": "2026-06-30"}
    assert _err(await _call(_server(fake.url), "bc_vendor_ledger", args)) == (
        "The page 29 is not published as a web service in Business Central. "
        "Its admin publishes it."
    )


async def test_a_sales_invoice_adds_the_due_date_and_the_remaining_amount(fake):
    args = {"company": TRADING, "type": "invoice", "from_date": "2026-04-01",
            "to_date": "2026-06-30", "customer": "C00010"}
    body = _ok(await _call(_server(fake.url), "bc_sales_documents", args))
    assert body["rows"] == [
        {
            "number": "SI-0001",
            "date": "2026-04-03",
            "customer_number": "C00010",
            "customer_name": "O'Brien & Co",
            "status": "Open",
            "amount_excl_tax": "100.00",
            "amount_incl_tax": "118.00",
            "currency": None,
            "due_date": "2026-06-01",
            "remaining": "18.00",
        }
    ]
    assert fake.seen[-1].path.endswith("/salesInvoices")
    assert "invoiceDate ge 2026-04-01" in fake.seen[-1].query["$filter"]


@pytest.mark.parametrize(
    "tool,doc_type,entity,date_field",
    [
        ("bc_sales_documents", "order", "salesOrders", "orderDate"),
        ("bc_sales_documents", "credit_memo", "salesCreditMemos", "creditMemoDate"),
        ("bc_vendor_documents", "order", "purchaseOrders", "orderDate"),
        ("bc_vendor_documents", "invoice", "purchaseInvoices", "invoiceDate"),
        ("bc_vendor_documents", "credit_memo", "purchaseCreditMemos", "creditMemoDate"),
    ],
)
async def test_each_document_type_reads_its_entity_and_its_date(fake, tool, doc_type, entity, date_field):
    args = {"company": TRADING, "type": doc_type, "from_date": "2026-04-01",
            "to_date": "2026-06-30"}
    body = _ok(await _call(_server(fake.url), tool, args))
    assert body["type"] == doc_type and body["count"] >= 1
    assert fake.seen[-1].path.endswith("/" + entity)
    assert f"{date_field} ge 2026-04-01" in fake.seen[-1].query["$filter"]


async def test_a_bad_document_type_is_one_plain_sentence(fake):
    args = {"company": TRADING, "type": "quote", "from_date": "2026-04-01",
            "to_date": "2026-06-30"}
    result = await _call(_server(fake.url), "bc_sales_documents", args)
    assert result.isError is True
    assert "type" in result.content[0].text


async def test_the_balance_at_a_date_parses_the_text_amounts(fake):
    body = _ok(await _call(_server(fake.url), "bc_balance_at_date",
                           {"company": TRADING, "date": "2026-06-30"}))
    assert body["date"] == "2026-06-30"
    rows = {r["account"]: r for r in body["rows"]}
    assert rows["99999"]["balance_debit"] == "72893.84"
    assert rows["99999"]["balance_credit"] == "0.00"
    assert rows["40100"]["balance_debit"] is None  # blank is not given, never a zero
    assert rows["40100"]["balance_credit"] == "1000.00"
    assert fake.seen[-1].query["$filter"] == "(dateFilter le 2026-06-30)"


async def test_the_balance_of_one_account_at_a_date(fake):
    body = _ok(await _call(_server(fake.url), "bc_balance_at_date",
                           {"company": TRADING, "date": "2026-05-31", "account": "13100"}))
    assert body["rows"] == [
        {
            "account": "13100",
            "name": "SYNTHETIC Customers Domestic",
            "account_type": "Posting",
            "balance_debit": "1000.00",
            "balance_credit": None,
        }
    ]


@pytest.mark.parametrize("bad", ["72.893,84", "1,234", "1.234", "12 345,00", "abc", "1e5"])
async def test_an_amount_text_that_can_read_two_ways_is_bc_unreadable(fake, bad):
    held = fake.api_rows["trialBalances"]["by_date"]["2026-06-30"]
    held[0] = {**held[0], "balanceAtDateDebit": bad}
    result = await _call(_server(fake.url), "bc_balance_at_date",
                         {"company": TRADING, "date": "2026-06-30"})
    assert _err(result) == "Business Central sent an answer that the program cannot read."


# -- the allow-list -----------------------------------------------------------------


@pytest.mark.parametrize("tool", sorted(CALLS))
@pytest.mark.parametrize("name", ["SYNTHETIC Hidden Ltd", TRADING.lower(), TRADING + " "])
async def test_each_tool_refuses_a_company_off_the_allow_list_and_never_reads(fake, tool, name):
    args = {**CALLS[tool][0], "company": name}
    text = _err(await _call(_server(fake.url), tool, args))
    assert text.startswith(f"The company '{name}' is not allowed.")
    assert fake.seen == []


@pytest.mark.parametrize("tool", sorted(CALLS))
async def test_no_allowed_company_refuses_each_tool(fake, tool):
    args = {k: v for k, v in CALLS[tool][0].items() if k != "company"}
    text = _err(await _call(_server(fake.url, allowed=()), tool, args))
    assert text == NONE_ALLOWED
    assert "Tally" not in text
    assert fake.seen == []


async def test_one_allowed_company_needs_no_company_input(fake):
    body = _ok(await _call(_server(fake.url, allowed=(TRADING,)), "bc_vendors"))
    assert body["company"] == TRADING and body["count"] == 3


async def test_two_allowed_companies_need_a_name(fake):
    assert "Name the company" in _err(await _call(_server(fake.url), "bc_vendors"))


async def test_an_allowed_company_that_bc_does_not_hold_is_refused(fake):
    server = _server(fake.url, allowed=("SYNTHETIC Gone Ltd",))
    text = _err(await _call(server, "bc_vendors"))
    assert text == (
        "Business Central has no company 'SYNTHETIC Gone Ltd'. "
        "An admin checks the companies in the program setup."
    )


# -- read only ----------------------------------------------------------------------


async def test_no_tool_sends_anything_but_get(fake):
    server = _server(fake.url)
    for tool, (args, _) in CALLS.items():
        _ok(await _call(server, tool, args))
    _ok(await _call(server, "bc_companies"))
    assert fake.seen and {s.method for s in fake.seen} == {"GET"}


# -- the mode ------------------------------------------------------------------------


async def test_an_api_tool_on_an_odata_server_needs_bc_17(fake):
    fake.api = False
    server = _server(fake.url)
    assert _err(await _call(server, "bc_customers", {"company": TRADING})) == (
        "This tool needs Business Central 17 or later."
    )
    body = _ok(await _call(server, "bc_companies"))
    assert body["mode"] == "odata" and body["bc_version"] is None
    # A ledger tool reads an OData V4 page, so it still works.
    args = {"company": KAYS, "customer": "C00010", "from_date": "2026-04-01",
            "to_date": "2026-06-30"}
    assert _ok(await _call(server, "bc_customer_ledger", args))["count"] == 2


# -- the errors of §3.8.15.2 ----------------------------------------------------------


@pytest.mark.parametrize(
    "status,code,sentence",
    [
        (401, "bc_auth", "Business Central refused the sign-in. An admin checks the user and "
                         "the key in the program setup."),
        (403, "bc_forbidden", "The Business Central user of the program has no permission to "
                              "read this."),
        (405, "bc_service_off", "The API or the OData services are off on the Business Central "
                                "server. Its admin turns them on."),
        (404, "bc_not_found", "Business Central has no such page. Check the server instance "
                              "name in the program setup."),
        (503, "bc_busy", "Business Central is busy. Try again in a minute."),
        (400, "bc_unreadable", "Business Central sent an answer that the program cannot read."),
    ],
)
async def test_each_status_is_one_plain_sentence_and_its_code(fake, monkeypatch, status, code, sentence):
    logged = []
    monkeypatch.setattr(calllog, "record", lambda *a: logged.append(a))
    server = _server(fake.url, allowed=(TRADING,))
    await _call(server, "bc_companies")  # the company list is now held
    fake.forced.extend([(status, {})] * 3)
    assert _err(await _call(server, "bc_vendors")) == sentence
    assert logged[-1][2] == code


async def test_a_closed_port_is_bc_down_and_names_the_server(monkeypatch):
    logged = []
    monkeypatch.setattr(calllog, "record", lambda *a: logged.append(a))
    server = _server(f"http://127.0.0.1:{_free_port()}", allowed=(TRADING,))
    assert _err(await _call(server, "bc_companies")) == (
        "Business Central does not answer at 127.0.0.1. "
        "Check that the Business Central server runs."
    )
    assert logged[-1][2] == "bc_down"


async def test_a_slow_server_is_bc_timeout_at_the_deadline(fake):
    fake.delay_s = 2.0
    server = _server(fake.url, allowed=(TRADING,), call_deadline_s=0.5, tally_timeout_s=0.5)
    assert _err(await _call(server, "bc_vendors")) == (
        "Business Central did not answer in 0.5 seconds. Try again in a minute."
    )


async def test_an_answer_that_does_not_parse_is_bc_unreadable(fake):
    server = _server(fake.url, allowed=(TRADING,))
    await _call(server, "bc_companies")
    fake.bad_body = True
    assert _err(await _call(server, "bc_vendors")) == (
        "Business Central sent an answer that the program cannot read."
    )


@pytest.mark.parametrize(
    "exc,code,sentence",
    [
        (BcDown("x", server="bc01.office.lan"), "bc_down",
         "Business Central does not answer at bc01.office.lan. Check that the Business Central "
         "server runs."),
        (BcTimeout("x"), "bc_timeout",
         "Business Central did not answer in 25 seconds. Try again in a minute."),
        (TimeoutError(), "bc_timeout",
         "Business Central did not answer in 25 seconds. Try again in a minute."),
        (BcBusy("x"), "bc_busy", "Business Central is busy. Try again in a minute."),
        (BcAuth("x"), "bc_auth", "Business Central refused the sign-in. An admin checks the "
                                 "user and the key in the program setup."),
        (BcForbidden("x"), "bc_forbidden", "The Business Central user of the program has no "
                                           "permission to read this."),
        (BcServiceOff("x"), "bc_service_off", "The API or the OData services are off on the "
                                              "Business Central server. Its admin turns them on."),
        (BcNotFound("x"), "bc_not_found", "Business Central has no such page. Check the server "
                                          "instance name in the program setup."),
        (BcPageMissing("x", service="CustomerLedgerEntries"), "bc_page_missing",
         "The page 25 is not published as a web service in Business Central. Its admin "
         "publishes it."),
        (BcTls("x"), "bc_tls", "The certificate of the Business Central server is not trusted. "
                               "An admin checks it in the program setup."),
        (BcUnreadable("x"), "bc_unreadable",
         "Business Central sent an answer that the program cannot read."),
    ],
)
def test_the_map_gives_each_code_of_the_spec_its_sentence(exc, code, sentence):
    settings = Settings(bc_url="https://bc01.office.lan:7048", bc_instance=INSTANCE)
    for kinds, say in bc_errors(settings, "bc_test").items():
        if isinstance(exc, kinds):
            assert say(exc) == (code, sentence)
            return
    raise AssertionError(f"no entry for {exc!r}")


async def test_no_answer_holds_the_key(fake):
    server = _server(fake.url)
    texts = [(await _call(server, tool, args)).content[0].text for tool, (args, _) in CALLS.items()]
    fake.forced.append((401, {}))
    texts.append((await _call(server, "bc_companies")).content[0].text)
    assert not any(KEY in t or USER in t for t in texts)


# -- the values -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,want",
    [
        (1250.5, "1250.50"),
        (0, "0.00"),
        (0.1, "0.10"),
        (-590.0, "-590.00"),
        (410.12345, "410.12345"),
        ("72,893.84", "72893.84"),
        ("1,234,567.00", "1234567.00"),
        ("249.75", "249.75"),
        ("-12", "-12.00"),
        ("", None),
        (None, None),
    ],
)
def test_money_is_decimal_text(value, want):
    assert money(value) == want


@pytest.mark.parametrize(
    "value,want",
    [
        ("1,00,000.00", "100000.00"),
        ("12,34,567.89", "1234567.89"),
        ("-12,34,567.89", "-1234567.89"),
        ("1,23,45,67,890.12", "1234567890.12"),
        ("999.00", "999.00"),
        ("1,000.00", "1000.00"),
    ],
)
def test_money_reads_the_indian_lakh_form(value, want):
    assert money(value) == want


@pytest.mark.parametrize("bad", ["1,00,00.00", "72.893,84", "1,234", "1,00,000", "1,00,000.0"])
def test_money_refuses_a_lakh_form_that_is_not_exact(bad):
    with pytest.raises(BcUnreadable):
        money(bad)


def _german(n: Decimal) -> str:
    return f"{n:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _french(n: Decimal, space: str) -> str:
    return f"{n:,.2f}".replace(",", space).replace(".", ",")


def test_no_text_form_matches_a_german_or_a_french_amount():
    """Each form ends with a . and two decimals, or has no separator. A
    German or a French amount ends with a , and two decimals, so it never
    matches, and with no decimals it holds a . or a space."""
    forms = [bc_values._GROUPED, bc_values._LAKH, bc_values._PLAIN]
    numbers = [Decimal(n) / 100 for n in (1, 99, 100_000, 123_456, 7_289_384, 10**12 + 7)]
    numbers += [-n for n in numbers]
    for n in numbers:
        for text in (
            _german(n), _french(n, " "), _french(n, "\u202f"), _french(n, "\u00a0"),
            _german(n).rsplit(",", 1)[0] if "." in _german(n) else "1.234",
        ):
            assert not any(f.fullmatch(text) for f in forms), text
    assert bc_values._LAKH.pattern == r"-?[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}\.[0-9]{2}"


@pytest.mark.parametrize("bad", [True, float("nan"), float("inf"), "1,234", "1.5", [1], {}])
def test_money_refuses_a_value_that_can_be_wrong(bad):
    with pytest.raises(BcUnreadable):
        money(bad)


def test_a_quantity_keeps_its_decimals():
    assert quantity(37.5) == "37.5" and quantity(12) == "12"


def test_the_balance_operator_is_one_of_the_two_that_the_recorder_proves():
    assert bc_server.BALANCE_DATE_OPERATOR in ("le", "eq")


def test_money_keeps_a_decimal_of_17_digits():
    assert money(Decimal("12345678901234.567")) == "12345678901234.567"
    with pytest.raises(BcUnreadable):
        money(Decimal("NaN"))


async def test_a_17_digit_amount_reaches_the_answer_with_every_digit():
    """The reader parses a JSON fraction as a Decimal, so no digit is lost on
    the way from BC to the answer. A float would give 12345678901234.566."""
    company = json.dumps(
        {"id": "1b2c3d4e-0001-4a5b-8c6d-000000000001", "name": TRADING, "displayName": "x",
         "systemVersion": "23.0"}
    )
    vendor = '{"number":"V1","displayName":"SYNTHETIC V","balance":12345678901234.567,' \
             '"currencyCode":"","blocked":" "}'

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        row = company if path.endswith("/companies") else vendor
        return httpx.Response(200, content=('{"value":[' + row + "]}").encode())

    settings = _settings("http://127.0.0.1:7048", allowed=(TRADING,))
    client = bc_client.BcClient(
        settings, BcCredential(USER, KEY), transport=httpx.MockTransport(handler),
        sleep=_no_wait,
    )
    body = _ok(await _call(build_bc_server(client, settings), "bc_vendors"))
    assert body["rows"][0]["balance"] == "12345678901234.567"
    page = await client.api_rows("1b2c3d4e-0001-4a5b-8c6d-000000000001", "vendors")
    assert isinstance(page.rows[0]["balance"], Decimal)


# -- the size of an answer -----------------------------------------------------------


@pytest.mark.parametrize("tool", ["bc_gl_entries", "bc_customer_ledger"])
async def test_200_long_rows_drop_from_the_end_to_fit_and_say_more(fake, tool):
    long = "SYNTHETIC " + "x" * 190
    if tool == "bc_gl_entries":
        fake.api_rows["generalLedgerEntries"]["value"] = [
            {"entryNumber": n, "postingDate": "2026-05-01", "documentType": "Invoice",
             "documentNumber": f"SI-{n}", "accountNumber": "13100", "description": long,
             "debitAmount": 1, "creditAmount": 0}
            for n in range(1, 201)
        ]
        args = {"company": TRADING, "from_date": "2026-04-01", "to_date": "2026-06-30"}
        key = "entry"
    else:
        fake.extra_ledger = {}
        fake._ledger["by_company"][KAYS] = [
            {"Entry_No": n, "Customer_No": "C00010", "Posting_Date": "2026-05-01",
             "Document_Type": "Invoice", "Document_No": f"SI-{n}", "Description": long,
             "Amount": 1, "Remaining_Amount": 1, "Due_Date": "2026-06-01", "Open": True}
            for n in range(1, 201)
        ]
        args = {"company": KAYS, "customer": "C00010", "from_date": "2026-04-01",
                "to_date": "2026-06-30"}
        key = "entry"
    result = await _call(_server(fake.url), tool, args)
    body = _ok(result)
    assert len(result.content[0].text.encode("utf-8")) <= MAX_ANSWER_BYTES
    assert body["more"] is True
    assert 0 < body["count"] == len(body["rows"]) < 200
    assert [r[key] for r in body["rows"]] == list(range(1, body["count"] + 1))
    # One more row would not fit, so the answer is as full as it can be.
    assert len(result.content[0].text.encode("utf-8")) > MAX_ANSWER_BYTES - 400


async def test_an_answer_that_fits_keeps_every_row(fake):
    body = _ok(await _call(_server(fake.url), "bc_gl_entries",
                           {"company": TRADING, "from_date": "2026-04-01",
                            "to_date": "2026-06-30"}))
    assert body["count"] == 4 and body["more"] is False


# -- the local currency ----------------------------------------------------------------


@pytest.mark.parametrize("tool", ["bc_gl_entries", "bc_balance_at_date"])
async def test_the_range_and_balance_tools_name_the_local_currency(fake, tool):
    body = _ok(await _call(_server(fake.url), tool, CALLS[tool][0]))
    assert body["currency"] == "INR"
    assert any(s.path.endswith("/companyInformation") for s in fake.seen)


@pytest.mark.parametrize("tool", ["bc_customer_ledger", "bc_vendor_ledger"])
async def test_a_ledger_tool_names_the_currency_or_null(fake, tool):
    # The fake holds companyInformation for the first company only.
    body = _ok(await _call(_server(fake.url), tool, CALLS[tool][0]))
    assert "currency" in body and body["currency"] is None


async def test_the_currency_is_null_when_bc_has_no_company_information(fake):
    del fake.api_rows["companyInformation"]
    body = _ok(await _call(_server(fake.url), "bc_gl_entries", CALLS["bc_gl_entries"][0]))
    assert body["currency"] is None and body["count"] == 4


async def test_the_currency_is_read_once_for_the_company_list(fake):
    server = _server(fake.url)
    for _ in range(3):
        _ok(await _call(server, "bc_gl_entries", CALLS["bc_gl_entries"][0]))
    assert sum(s.path.endswith("/companyInformation") for s in fake.seen) == 1


async def test_the_currency_cache_keeps_each_company_apart(fake):
    # Only TRADING has a company information row (INR). KAYS has none.
    server = _server(fake.url)
    args = dict(CALLS["bc_gl_entries"][0])
    trading = _ok(await _call(server, "bc_gl_entries", {**args, "company": TRADING}))
    kays = _ok(await _call(server, "bc_gl_entries", {**args, "company": KAYS}))
    again = _ok(await _call(server, "bc_gl_entries", {**args, "company": TRADING}))
    assert (trading["currency"], kays["currency"], again["currency"]) == ("INR", None, "INR")
    assert sum(s.path.endswith("/companyInformation") for s in fake.seen) == 2


async def test_a_403_on_the_company_list_gives_no_currency_and_the_ledger_still_reads(fake):
    fake.forced.append((403, {}))
    body = _ok(await _call(_server(fake.url), "bc_customer_ledger", CALLS["bc_customer_ledger"][0]))
    assert body["currency"] is None and body["count"] == 2
    assert fake.seen[0].path.endswith("/companies")


async def test_a_hung_company_information_costs_at_most_3_seconds_once(fake, caplog):
    caplog.set_level("INFO", logger="tally_bridge.bc.tools")
    # 4.5 s is past the 3 s budget, and short enough that the fake stops at once.
    fake.delay_paths = {"/companyInformation": 4.5}
    server = _server(fake.url)
    start = time.monotonic()
    async with asyncio.timeout(30):  # a hang guard only (clock-flake fence, rule B)
        body = _ok(await _call(server, "bc_gl_entries", CALLS["bc_gl_entries"][0]))
    took = time.monotonic() - start
    assert body["currency"] is None and body["count"] == 4
    assert took > 2.5, took  # it waited for the budget
    reads = sum(s.path.endswith("/companyInformation") for s in fake.seen)
    assert reads == 1  # no retry
    # Within 60 s, a second call makes no new currency read.
    start = time.monotonic()
    body = _ok(await _call(server, "bc_gl_entries", CALLS["bc_gl_entries"][0]))
    assert body["currency"] is None and time.monotonic() - start < 2.0
    assert sum(s.path.endswith("/companyInformation") for s in fake.seen) == reads
    # The log line holds the code only.
    lines = [r.getMessage() for r in caplog.records if "no local currency" in r.getMessage()]
    assert lines == ["bc tools: no local currency, bc_timeout"]


async def test_a_failed_currency_read_is_kept_60_seconds_and_a_code_300(fake):
    from tally_bridge.bc.tools.server import Companies

    now = [1000.0]
    settings = _settings(fake.url)
    client = bc_client.BcClient(settings, BcCredential(USER, KEY), sleep=_no_wait)
    held = Companies(client, clock=lambda: now[0])
    fake.forced.append((500, {}))
    assert await held.local_currency(TRADING) is None  # the company list failed
    now[0] += 59
    assert await held.local_currency(TRADING) is None
    assert len(fake.seen) == 1
    now[0] += 2
    assert await held.local_currency(TRADING) == "INR"
    reads = len(fake.seen)
    now[0] += 299
    assert await held.local_currency(TRADING) == "INR" and len(fake.seen) == reads


async def test_in_odata_mode_the_currency_makes_no_request(fake):
    fake.api = False
    server = _server(fake.url, bc_mode="odata")
    body = _ok(await _call(server, "bc_customer_ledger", CALLS["bc_customer_ledger"][0]))
    assert body["currency"] is None and body["count"] == 2
    assert [s.path.rsplit("/", 1)[-1] for s in fake.seen] == ["CustomerLedgerEntries"]


@pytest.mark.parametrize("value,want", [(101.0, 101), ("A-7", "A-7"), (7, 7), (101.5, "101.5")])
async def test_an_entry_number_is_an_int_when_whole_and_text_else(fake, value, want):
    rows = fake._ledger["by_company"][KAYS]
    rows[0] = {**rows[0], "Entry_No": value}
    body = _ok(await _call(_server(fake.url), "bc_customer_ledger", CALLS["bc_customer_ledger"][0]))
    assert body["rows"][0]["entry"] == want
    assert type(body["rows"][0]["entry"]) is type(want)
