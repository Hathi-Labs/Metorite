"""TLY-1 PR 3: the read tools ``status`` and ``find_ledgers``, and the
company allow-list (brief sections 6.4 and 6.5 rule 4).

The tools run against a fake reader that serves SYNTHETIC answers. A pass
here is never a pass of brief tests 6, 7 or 8.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.reader import TallyDown, TallyRefused, TallyTimeout  # noqa: E402
from tally_bridge.reader.parse import parse_answer  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.tools import build_read_server  # noqa: E402

SYNTHETIC = ROOT / "fixtures" / "synthetic"
COMPANIES = b"<ENVELOPE><COLLECTION><COMPANY NAME='Alpha Co'><NAME>Alpha Co</NAME></COMPANY><COMPANY NAME='Hidden Co'><NAME>Hidden Co</NAME></COMPANY></COLLECTION></ENVELOPE>"


class FakeReader:
    """Serves SYNTHETIC answers, and records each request."""

    def __init__(self, up: bool = True, fail: Exception | None = None) -> None:
        self.up = up
        self.fail = fail
        self.sent: list[bytes] = []

    async def is_up(self) -> bool:
        return self.up

    async def post(self, envelope: bytes):
        self.sent.append(envelope)
        if self.fail is not None:
            raise self.fail
        req = SafeET.fromstring(envelope)
        if req.find("HEADER/ID").text == "BridgeCompanies":
            return parse_answer(COMPANIES)
        return parse_answer((SYNTHETIC / "SYNTHETIC_ledgers.xml").read_bytes())


def _call(reader, settings: Settings, tool: str, args: dict | None = None):
    server = build_read_server(reader, settings)
    result = asyncio.run(
        server._mcp_server.request_handlers[_CallToolRequest](_req(tool, args or {}))
    )
    return result.root


from mcp import types as _t  # noqa: E402

_CallToolRequest = _t.CallToolRequest


def _req(tool: str, args: dict):
    return _t.CallToolRequest(
        method="tools/call", params=_t.CallToolRequestParams(name=tool, arguments=args)
    )


def _ok(result) -> dict:
    assert result.isError is not True, result.content[0].text
    return json.loads(result.content[0].text)


def _err(result) -> str:
    assert result.isError is True
    return result.content[0].text


ONE = Settings(allowed_companies=("Alpha Co",))
TWO = Settings(allowed_companies=("Alpha Co", "Beta Co"))


# --- The allow-list (rule 4) -------------------------------------------------------


def test_no_allowed_company_refuses_every_book_read():
    reader = FakeReader()
    text = _err(_call(reader, Settings(), "find_ledgers", {"query": "a"}))
    assert "No company is allowed yet" in text
    assert reader.sent == []


def test_one_allowed_company_needs_no_company_input():
    reader = FakeReader()
    body = _ok(_call(reader, ONE, "find_ledgers", {"query": "a"}))
    assert body["company"] == "Alpha Co"
    assert b"<SVCURRENTCOMPANY>Alpha Co</SVCURRENTCOMPANY>" in reader.sent[0]


def test_two_allowed_companies_need_a_name():
    reader = FakeReader()
    assert "Name the company" in _err(_call(reader, TWO, "find_ledgers", {"query": "a"}))
    body = _ok(_call(reader, TWO, "find_ledgers", {"query": "a", "company": "Beta Co"}))
    assert body["company"] == "Beta Co"


@pytest.mark.parametrize("name", ["Hidden Co", "alpha co", "Alpha Co ", "Alpha"])
def test_a_company_off_the_allow_list_is_refused_and_never_sent(name):
    reader = FakeReader()
    text = _err(_call(reader, ONE, "find_ledgers", {"query": "a", "company": name}))
    assert "is not allowed" in text
    assert reader.sent == []


# --- status ------------------------------------------------------------------------


def test_status_names_only_allowed_companies():
    body = _ok(_call(FakeReader(), TWO, "status"))
    assert body["tally"] == "up"
    assert body["companies"] == [
        {"name": "Alpha Co", "open": True},
        {"name": "Beta Co", "open": False},
    ]
    assert "Hidden Co" not in json.dumps(body)


def test_status_with_tally_down():
    assert _err(_call(FakeReader(up=False), ONE, "status")).startswith("TallyPrime is not running")


def test_status_when_the_company_list_is_refused_says_unknown():
    body = _ok(_call(FakeReader(fail=TallyRefused("x")), ONE, "status"))
    assert body["companies"] == [{"name": "Alpha Co", "open": None}]


# --- find_ledgers ---------------------------------------------------------------------


def test_find_ledgers_answers_amounts_with_a_side():
    body = _ok(_call(FakeReader(), ONE, "find_ledgers", {"query": "alpha"}))
    assert body == {
        "company": "Alpha Co",
        "balance_on": date.today().isoformat(),
        "row_count": 1,
        "truncated": False,
        "ledgers": [
            {
                "name": "Alpha Traders",
                "group": "Sundry Debtors",
                "closing": {"amount": "12500.50", "side": "Dr"},
            }
        ],
    }


def test_find_ledgers_by_group_and_limit():
    body = _ok(_call(FakeReader(), ONE, "find_ledgers", {"query": "", "limit": 1}))
    assert body["row_count"] == 1 and body["truncated"] is True
    body = _ok(_call(FakeReader(), ONE, "find_ledgers", {"query": "", "group": "cash-in-hand"}))
    assert [r["name"] for r in body["ledgers"]] == ["Cash"]
    assert body["ledgers"][0]["closing"] == {"amount": "1250.75", "side": "Dr"}


@pytest.mark.parametrize("query", ["<", '"', "'", "</NAME><x>", "]]>", "a<b&c\"d'e"])
def test_brief_test_10_special_characters_find_nothing_and_never_reach_tally(query):
    plain, reader = FakeReader(), FakeReader()
    _ok(_call(plain, ONE, "find_ledgers", {"query": "x"}))
    body = _ok(_call(reader, ONE, "find_ledgers", {"query": query}))
    assert body["row_count"] == 0
    # The request does not depend on the query at all.
    assert reader.sent == plain.sent


def test_an_ampersand_matches_a_real_ampersand_in_a_name():
    body = _ok(_call(FakeReader(), ONE, "find_ledgers", {"query": "&"}))
    assert [r["name"] for r in body["ledgers"]] == ["Beta & Sons"]


@pytest.mark.parametrize("limit", [0, 51, -1])
def test_find_ledgers_refuses_a_bad_limit_in_one_sentence(limit):
    reader = FakeReader()
    text = _err(_call(reader, ONE, "find_ledgers", {"query": "a", "limit": limit}))
    assert text == f"The limit is {limit}. Ask for 1 to 50 rows."
    assert reader.sent == []


def test_find_ledgers_refuses_a_long_query_in_one_sentence():
    text = _err(_call(FakeReader(), ONE, "find_ledgers", {"query": "x" * 101}))
    assert text == "Keep the query and the group to 100 characters."


@pytest.mark.parametrize(
    "fail,sentence",
    [
        (TallyDown(), "TallyPrime is not running on the office machine."),
        (TallyTimeout(), "TallyPrime did not answer in 25 seconds. Try again in a minute."),
        (
            TallyRefused("Could not find Company"),
            "TallyPrime refused the request. Check that the company 'Alpha Co' is open in TallyPrime.",
        ),
    ],
)
def test_each_reader_error_is_one_plain_sentence(fail, sentence):
    result = _call(
        FakeReader(fail=fail), ONE, "find_ledgers", {"query": "a", "company": "Alpha Co"}
    )
    assert _err(result) == sentence


def test_a_hung_reader_stops_at_the_deadline():
    class Hung(FakeReader):
        async def post(self, envelope):
            await asyncio.sleep(3600)

    fast = Settings(allowed_companies=("Alpha Co",), tally_timeout_s=0.2, call_deadline_s=0.2)
    assert "did not answer in 0.2 seconds" in _err(
        _call(Hung(), fast, "find_ledgers", {"query": "a"})
    )


def test_the_tools_list_stays_small():
    server = build_read_server(FakeReader(), ONE)
    tools = asyncio.run(server.list_tools())
    # The compact JSON, as on the wire.
    size = len(
        json.dumps(
            [t.model_dump(exclude_none=True, by_alias=True) for t in tools], separators=(",", ":")
        )
    )
    assert size < 5000, size  # brief rule 8: about 6 KB for all 9 tools


#: The one tool with no input. A wrong name there can lose no filter.
NO_INPUT = {"status"}
NO_MAF = "agent_framework is part of Metorite, not of the connector"


def _tools() -> list:
    return asyncio.run(build_read_server(FakeReader(), ONE).list_tools())


@pytest.mark.parametrize("tool", sorted(t.name for t in _tools() if t.name not in NO_INPUT))
def test_a_wrong_input_name_is_refused_before_any_read(tool):
    """Task 7279. The bridge dropped an unknown name, so a read with a filter became a read of all."""
    schema = next(t.inputSchema for t in _tools() if t.name == tool)
    right = {n: 5 if p["type"] == "integer" else "2026-04-01" for n, p in schema["properties"].items()
             if n in schema.get("required", [])}
    reader = FakeReader()
    text = _err(_call(reader, ONE, tool, {**right, "customer": "Alpha"}))
    assert text == f"An input name is wrong. The inputs are: {', '.join(schema['properties'])}."
    assert reader.sent == []
    # Metorite refuses it too, before the program sees the call.
    pytest.importorskip("agent_framework", reason=NO_MAF)
    from agent_framework._tools import _validate_arguments_against_schema

    with pytest.raises(TypeError, match="Unexpected argument"):
        _validate_arguments_against_schema(
            arguments={**right, "customer": "Alpha"}, schema=schema, tool_name=tool)


def test_only_status_has_no_input():
    assert {t.name for t in _tools() if not t.inputSchema.get("properties")} == NO_INPUT


def test_metorite_shows_the_tools_directly():
    """Metorite hides the tools of a server behind loaders above ``SERVER_SCHEMA_TOKENS``. It puts
    the connector name before each tool name, so the test uses the longest name that it accepts."""
    pytest.importorskip("agent_framework", reason=NO_MAF)
    from agent_framework import FunctionTool
    from orchestrator._maf_mcp import DIRECT_TOOLS_MAX, SERVER_SCHEMA_TOKENS, schema_tokens

    tools = _tools()
    cost = schema_tokens([
        FunctionTool(name=f"{'t' * 50}_{t.name}", description=t.description, input_model=t.inputSchema)
        for t in tools
    ])
    assert 300 < cost <= SERVER_SCHEMA_TOKENS, cost
    assert len(tools) <= DIRECT_TOOLS_MAX


# --- TLR-6: the ledger list -------------------------------------------------------------


def test_find_ledgers_reads_the_names_once_and_each_balance_alone():
    reader = FakeReader()
    server = build_read_server(reader, ONE)
    for query in ("alpha", "cash", "beta"):
        result = asyncio.run(
            server._mcp_server.request_handlers[_CallToolRequest](
                _req("find_ledgers", {"query": query})
            )
        ).root
        assert result.isError is not True
    reqs = [SafeET.fromstring(x) for x in reader.sent]
    ids = [r.findtext("HEADER/ID") for r in reqs]
    # R03 sent 1.79 MB on each call, and R03b hung a real Tally (run 5). The
    # names-only list is read once, and serves the calls that follow (TLR-11).
    assert ids[0] == "BridgeLedgerNames" and ids.count("BridgeLedgerNames") == 1
    assert "BridgeLedgersToDate" not in ids
    names = reqs[0]
    assert names.findtext(".//COLLECTION/FETCH") == "Name, Parent, OpeningBalance"
    assert names.find("BODY/DESC/STATICVARIABLES/SVFROMDATE") is None
    # Each balance is one ledger by its exact name, on the period of this year.
    one = [r for r in reqs if r.findtext("HEADER/ID") == "BridgeOneLedger"]
    assert one and set(ids) == {"BridgeLedgerNames", "BridgeOneLedger"}
    sv = one[0].find("BODY/DESC/STATICVARIABLES")
    today = date.today()
    start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    assert sv.findtext("SVFROMDATE") == start.strftime("%Y%m%d")
    assert sv.findtext("SVTODATE") == today.strftime("%Y%m%d")


def test_find_ledgers_asks_at_most_balance_lookups_balances():
    from tally_bridge.tools.server import BALANCE_LOOKUPS

    reader = FakeReader()
    body = _ok(_call(reader, ONE, "find_ledgers", {"query": "", "limit": 50}))
    asked = [SafeET.fromstring(x).findtext("HEADER/ID") for x in reader.sent]
    assert asked.count("BridgeOneLedger") == min(BALANCE_LOOKUPS, body["row_count"])
    if body["row_count"] > BALANCE_LOOKUPS:
        assert body["balances_for_first"] == BALANCE_LOOKUPS
        assert all(r["closing"] is None for r in body["ledgers"][BALANCE_LOOKUPS:])


def test_an_empty_closing_balance_is_not_given_not_zero():
    class EmptyClosing(FakeReader):
        async def post(self, envelope: bytes):
            self.sent.append(envelope)
            return parse_answer(
                b"<ENVELOPE><COLLECTION><LEDGER NAME='Alpha Traders'><NAME>Alpha Traders</NAME>"
                b"<PARENT>Sundry Debtors</PARENT><CLOSINGBALANCE></CLOSINGBALANCE></LEDGER>"
                b"</COLLECTION></ENVELOPE>"
            )

    body = _ok(_call(EmptyClosing(), ONE, "find_ledgers", {"query": "alpha"}))
    assert body["ledgers"][0]["closing"] is None
