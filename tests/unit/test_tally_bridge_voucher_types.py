"""CONN-7e (task 5693): list_vouchers with a type finds its child types.

On the FINANCE PC (8 Dec), ``list_vouchers`` type Sales over 30 days gave 0
rows, while Sales Accounts held a balance. The books use custom child voucher
types (run 5 shows "Journal New" under Journal). The tool kept a voucher only
when its type name equalled the asked name. Every answer here is SYNTHETIC.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import mcp.types as types
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.localcopy.store import Snapshot  # noqa: E402
from tally_bridge.reader import TallyDown, records  # noqa: E402
from tally_bridge.reader.parse import TallyRefused, parse_answer  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.tools import build_read_server, reports  # noqa: E402

SYNTHETIC = ROOT / "fixtures" / "synthetic"
ONE = Settings(allowed_companies=("Alpha Co",))
TYPES = SYNTHETIC / "SYNTHETIC_voucher_types.xml"


def _companies():
    return parse_answer(
        b"<ENVELOPE><BODY><DESC><CMPINFO><COMPANY>1</COMPANY></CMPINFO></DESC><DATA><COLLECTION>"
        b'<COMPANY NAME="Alpha Co"><STARTINGFROM TYPE="Date">20250401</STARTINGFROM>'
        b'<BOOKSFROM TYPE="Date">20250401</BOOKSFROM><NAME TYPE="String">Alpha Co</NAME>'
        b"</COMPANY></COLLECTION></DATA></BODY></ENVELOPE>"
    )


class Reader:
    """The day book, with its Sales voucher under the grandchild type Tax Invoice."""

    def __init__(self) -> None:
        self.ids: list[str] = []

    async def is_up(self) -> bool:
        return True

    async def post(self, envelope: bytes):
        kind = SafeET.fromstring(envelope).find("HEADER/ID").text
        self.ids.append(kind)
        if kind == "BridgeCompanies":
            return _companies()
        if kind == "BridgeVoucherTypes":
            return parse_answer(TYPES.read_bytes())
        text = (SYNTHETIC / "SYNTHETIC_day_book.xml").read_text(encoding="utf-8")
        return parse_answer(
            text.replace("<VOUCHERTYPENAME>Sales<", "<VOUCHERTYPENAME>Tax Invoice<").encode()
        )


class CopyOfDayBook:
    """A local copy that holds the vouchers of the day book."""

    def load(self, company: str):
        text = (SYNTHETIC / "SYNTHETIC_day_book.xml").read_text(encoding="utf-8")
        root = parse_answer(
            text.replace("<VOUCHERTYPENAME>Sales<", "<VOUCHERTYPENAME>Tax Invoice<").encode()
        )
        found = {v.guid or str(i): v for i, v in enumerate(records.vouchers(root))}
        return Snapshot(company, datetime.now(UTC), vouchers=found)


def _call(reader: Reader, copy, **args):
    server = build_read_server(reader, ONE, copy)
    req = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(
            name="list_vouchers",
            arguments={"from_date": "2026-01-01", "to_date": "2026-01-31", **args},
        ),
    )
    return asyncio.run(server._mcp_server.request_handlers[types.CallToolRequest](req)).root


def _list(reader: Reader, **args):
    server = build_read_server(reader, ONE)
    req = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(
            name="list_vouchers",
            arguments={"from_date": "2026-01-01", "to_date": "2026-01-31", **args},
        ),
    )
    result = asyncio.run(server._mcp_server.request_handlers[types.CallToolRequest](req)).root
    assert result.isError is not True, result.content[0].text
    return json.loads(result.content[0].text)


def test_sales_finds_a_voucher_of_a_grandchild_type():
    reader = Reader()
    body = _list(reader, voucher_type="sales")
    assert [v["type"] for v in body["vouchers"]] == ["Tax Invoice"]
    assert body["types"] == ["Tax Invoice"]
    assert "BridgeVoucherTypes" in reader.ids


def test_the_child_type_by_its_own_name_finds_only_itself():
    body = _list(Reader(), voucher_type="Tax Invoice")
    assert [v["type"] for v in body["vouchers"]] == ["Tax Invoice"]
    assert _list(Reader(), voucher_type="Sales GST")["types"] == ["Tax Invoice"]
    assert _list(Reader(), voucher_type="Payment")["types"] == ["Payment"]


def test_no_type_asks_no_masters():
    reader = Reader()
    _list(reader)
    assert "BridgeVoucherTypes" not in reader.ids


def test_types_under_walks_every_depth_and_stops_at_a_loop():
    masters = records.voucher_types(parse_answer(TYPES.read_bytes()))
    assert masters["Tax Invoice"] == "Sales GST"
    assert "7" not in masters  # the CMPINFO count is not a type
    assert records.types_under(masters, "SALES") == {"sales", "sales gst", "tax invoice"}
    assert records.types_under(masters, "Journal") == {"journal", "journal new"}
    loop = {"A": "B", "B": "A", "C": "A"}
    assert records.types_under(loop, "A") == {"a", "b", "c"}
    assert records.types_under({}, "Sales") == {"sales"}


class SlowTypes(Reader):
    """A Tally whose type list does not come in time (Opus review P1)."""

    async def post(self, envelope: bytes):
        if SafeET.fromstring(envelope).find("HEADER/ID").text == "BridgeVoucherTypes":
            self.ids.append("BridgeVoucherTypes")
            await asyncio.sleep(60)
        return await super().post(envelope)


class RefusedTypes(Reader):
    async def post(self, envelope: bytes):
        if SafeET.fromstring(envelope).find("HEADER/ID").text == "BridgeVoucherTypes":
            raise TallyRefused("synthetic refusal")
        return await super().post(envelope)


def test_a_slow_type_list_with_no_copy_is_a_timeout_and_sends_no_heavy_read(monkeypatch):
    monkeypatch.setattr(reports, "TYPES_TIMEOUT_S", 0.2)
    reader = SlowTypes()
    result = _call(reader, None, voucher_type="Sales")
    assert result.isError is True
    # A slow Tally is not a closed one: the member gets the timeout sentence.
    assert "did not answer" in result.content[0].text
    # Opus review: a second wait on a closed port would pass the call deadline
    # before the local copy could answer.
    assert "BridgeVouchersInRange" not in reader.ids


def test_a_slow_type_list_answers_from_the_copy_at_once(monkeypatch):
    monkeypatch.setattr(reports, "TYPES_TIMEOUT_S", 0.2)
    reader = SlowTypes()
    body = json.loads(_call(reader, CopyOfDayBook(), voucher_type="Tax Invoice").content[0].text)
    assert [v["type"] for v in body["vouchers"]] == ["Tax Invoice"]
    assert body["source"]["from"] == "local_copy"
    assert body["types_note"] == reports.COPY_TYPES_NOTE
    assert "BridgeVouchersInRange" not in reader.ids


def test_a_refused_type_list_falls_back_to_the_exact_name():
    body = _list(RefusedTypes(), voucher_type="Sales")
    assert body["vouchers"] == []
    assert body["types_note"] == reports.TYPES_NOTE


def test_a_full_type_list_adds_no_note():
    assert "types_note" not in _list(Reader(), voucher_type="Sales")


def test_an_answer_from_the_local_copy_says_that_only_the_exact_name_matched():
    body: dict = {}
    reports._type_fields(body, {"sales"}, [], "", from_copy=True)
    assert body == {"types": [], "types_note": reports.COPY_TYPES_NOTE}
    live: dict = {}
    reports._type_fields(live, {"sales"}, [], "", from_copy=False)
    assert live == {"types": []}
    untyped: dict = {}
    reports._type_fields(untyped, None, [], "", from_copy=True)
    assert untyped == {}


class ClosedTally(Reader):
    async def post(self, envelope: bytes):
        if SafeET.fromstring(envelope).find("HEADER/ID").text == "BridgeVoucherTypes":
            self.ids.append("BridgeVoucherTypes")
            raise TallyDown
        return await super().post(envelope)


def test_a_closed_tally_on_the_type_read_says_not_running_with_no_copy():
    reader = ClosedTally()
    result = _call(reader, None, voucher_type="Sales")
    assert result.isError is True and "not running" in result.content[0].text
    assert "BridgeVouchersInRange" not in reader.ids


class OldCopy(CopyOfDayBook):
    """A copy past copy_max_age_days."""

    def load(self, company: str):
        snap = super().load(company)
        snap.copied_at = datetime.now(UTC) - timedelta(days=30)
        return snap


def test_a_slow_type_list_with_a_copy_too_old_is_a_timeout_not_not_running(monkeypatch):
    monkeypatch.setattr(reports, "TYPES_TIMEOUT_S", 0.2)
    reader = SlowTypes()
    result = _call(reader, OldCopy(), voucher_type="Sales")
    assert result.isError is True
    assert "did not answer" in result.content[0].text
    assert "not running" not in result.content[0].text
    assert "BridgeVouchersInRange" not in reader.ids
