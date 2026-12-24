"""TLR-11 (task 5115): the repairs of recording run 5, 2026-12-04.

Run 5 recorded on a real TallyPrime 7.1 with 95 companies loaded. The three
``RECORDED_SCRUBBED_*`` fixtures below are trimmed pieces of its answers.
Names are pseudonyms and amounts are scaled. Tags, dates and AlterIDs are real.

1. A voucher collection with only SVFROMDATE and SVTODATE answered the whole
   year. So the range is a FILTER formula on ``$Date`` inside the collection.
2. R03b, every ledger with its balance on a date, hung Tally for 300 s. The
   bridge never sends it. The fence is in this file.
3. The copy of changes pages by AlterID (``test_tally_bridge_copy.py``).
4. A heavy request waits for Tally first, and has a total timeout.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from mcp import types as _t  # noqa: E402
from tally_bridge.reader import TallyDown, TallyTimeout, envelope, records  # noqa: E402
from tally_bridge.reader.heavy import heavy_post, wait_for_tally  # noqa: E402
from tally_bridge.reader.parse import parse_answer  # noqa: E402
from tally_bridge.reader.recording import RECORDINGS, Dates, placeholder_requests  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.tools import build_read_server  # noqa: E402

RECORDED = ROOT / "fixtures" / "recorded"
CO = "Alpha Co"
ONE = Settings(allowed_companies=(CO,))
NOV = (date(2026, 11, 1), date(2026, 11, 30))


def recorded(name: str):
    return parse_answer((RECORDED / name).read_bytes(), "text/xml; charset=utf-8")


def _formula(raw: bytes) -> str:
    return SafeET.fromstring(raw).find(".//TDLMESSAGE/SYSTEM").text


def _call(reader, tool: str, args: dict) -> dict:
    server = build_read_server(reader, ONE)
    req = _t.CallToolRequest(
        method="tools/call", params=_t.CallToolRequestParams(name=tool, arguments=args)
    )
    result = asyncio.run(server._mcp_server.request_handlers[_t.CallToolRequest](req)).root
    assert result.isError is not True, result.content[0].text
    return json.loads(result.content[0].text)


class Recorded:
    """A Tally that answers with the run-5 fixtures, and records each request."""

    def __init__(self, answers: dict[str, object]) -> None:
        self.answers = answers
        self.sent: list = []
        self.up = True

    async def is_up(self) -> bool:
        return self.up

    async def post(self, env: bytes):
        req = SafeET.fromstring(env)
        self.sent.append(req)
        name = req.findtext("HEADER/ID")
        answer = self.answers[name]
        return answer() if callable(answer) else answer


# --- 1. The date range is a FILTER formula ----------------------------------------


def test_the_recorded_month_request_answered_april():
    # The fixture is the answer to a request for November. Every voucher in it
    # is of 1 April: the static variables did not bound the collection.
    days = {
        v.on for v in records.vouchers(recorded("RECORDED_SCRUBBED_R09b_month_answered_april.xml"))
    }
    assert days == {date(2026, 4, 1)}


def test_each_voucher_collection_carries_its_range_as_a_date_formula():
    first, last = NOV
    expected = '$Date >= $$Date:"01-Nov-2026" AND $Date <= $$Date:"30-Nov-2026"'
    built = {
        "in_range": envelope.vouchers_in_range(first, last, company=CO),
        "since": envelope.vouchers_since(5, first, last, company=CO),
        "page": envelope.vouchers_since(5, first, last, company=CO, upto_alter_id=9),
        "ledger": envelope.ledger_vouchers("Cash", first, last, company=CO),
    }
    for name, raw in built.items():
        req = SafeET.fromstring(raw)
        coll = req.find(".//TDLMESSAGE/COLLECTION")
        assert coll.findtext("FILTER"), name
        assert _formula(raw).startswith(expected), name
        # No variable carries a date: R13 (Date variables) came back empty.
        assert req.find(".//VARIABLE[@NAME='BridgeFromDate']") is None, name


def test_every_recorded_voucher_collection_has_a_date_formula():
    dates = Dates(date(2026, 4, 1), date(2026, 11, 30), date(2026, 11, 1), date(2026, 11, 30))
    for rec in RECORDINGS:
        req = SafeET.fromstring(rec.build(CO, "Cash", dates))
        coll = req.find(".//TDLMESSAGE/COLLECTION")
        if coll is None or not coll.findtext("TYPE", "").startswith("Voucher"):
            continue
        if req.find("BODY/DESC/STATICVARIABLES/SVFROMDATE") is None:
            continue  # one voucher by GUID or by number: no range
        formula = req.find(".//TDLMESSAGE/SYSTEM").text
        assert "$Date >= $$Date:" in formula, rec.file


@pytest.mark.parametrize(
    ("d", "text"),
    [
        (date(2026, 11, 1), "01-Nov-2026"),
        (date(2027, 3, 31), "31-Mar-2027"),
        (date(2026, 4, 9), "09-Apr-2026"),
        (date(2026, 12, 31), "31-Dec-2026"),
    ],
)
def test_the_tdl_date_is_english_and_fixed(d, text):
    assert envelope.tdl_date(d) == text


def test_a_date_formula_refuses_a_range_that_ends_before_it_starts():
    with pytest.raises(ValueError):
        envelope.vouchers_in_range(date(2026, 11, 30), date(2026, 11, 1), company=CO)
    with pytest.raises(TypeError):
        envelope.tdl_date("2026-11-01")  # type: ignore[arg-type]


def test_list_vouchers_never_shows_a_voucher_outside_the_range():
    # A Tally that ignores the range again: the bridge keeps the range.
    reader = Recorded(
        {
            "BridgeCompanies": recorded("RECORDED_SCRUBBED_R02_companies.xml"),
            "BridgeVouchersInRange": recorded("RECORDED_SCRUBBED_R09b_month_answered_april.xml"),
        }
    )
    reader.answers["BridgeCompanies"] = parse_answer(
        b"<ENVELOPE><COLLECTION><COMPANY NAME='Alpha Co'><NAME>Alpha Co</NAME>"
        b"<BOOKSFROM>20260401</BOOKSFROM></COMPANY></COLLECTION></ENVELOPE>"
    )
    body = _call(reader, "list_vouchers", {"from_date": "2026-11-01", "to_date": "2026-11-30"})
    assert body["row_count"] == 0
    sent = [r for r in reader.sent if r.findtext("HEADER/ID") == "BridgeVouchersInRange"]
    assert len(sent) == 1
    formula = sent[0].find(".//TDLMESSAGE/SYSTEM").text
    assert '"01-Nov-2026"' in formula and '"30-Nov-2026"' in formula


def test_the_committed_requests_hold_no_sentinel_date():
    for name, body in placeholder_requests().items():
        text = body.decode("utf-8")
        assert not re.search(r"190[12]", text), name


# --- 2. R03b is never sent ---------------------------------------------------------


def test_no_code_path_builds_the_ledgers_to_date_request():
    # R03b hung a real TallyPrime for 300 s, and port 9000 then stayed silent
    # until a restart (run 5). This fence fails if it comes back.
    assert not hasattr(envelope, "ledgers_to_date")
    assert "BridgeLedgers" not in envelope.COLLECTIONS
    package = ROOT / "tally_bridge"
    for path in package.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "BridgeLedgersToDate" not in text, path
        assert "ledgers_to_date" not in text, path
    assert not (ROOT / "fixtures" / "requests" / "R03b_ledgers_to_date.xml").exists()
    assert not any("R03b" in rec.file for rec in RECORDINGS)


def test_the_ledger_list_asks_for_no_balance_and_no_period():
    req = SafeET.fromstring(envelope.ledger_names(company=CO))
    assert req.findtext(".//COLLECTION/TYPE") == "Ledger"
    assert req.findtext(".//COLLECTION/FETCH") == "Name, Parent, OpeningBalance"
    sv = req.find("BODY/DESC/STATICVARIABLES")
    assert sv.find("SVFROMDATE") is None and sv.find("SVTODATE") is None


def test_find_ledgers_gives_the_real_balance_of_one_ledger():
    # The names list, then one ledger alone (R06d gave a real balance in run 5).
    names = parse_answer(
        b"<ENVELOPE><BODY><DATA><COLLECTION>"
        b"<LEDGER NAME='N897574a8'><PARENT>N16b17039</PARENT></LEDGER>"
        b"<LEDGER NAME='N0000aaaa'><PARENT>N16b17039</PARENT></LEDGER>"
        b"</COLLECTION></DATA></BODY></ENVELOPE>"
    )
    reader = Recorded(
        {
            "BridgeLedgerNames": names,
            "BridgeOneLedger": recorded("RECORDED_SCRUBBED_R06d_one_ledger.xml"),
        }
    )
    body = _call(reader, "find_ledgers", {"query": "n8975"})
    assert body["row_count"] == 1
    row = body["ledgers"][0]
    assert row["name"] == "N897574a8" and row["group"] == "N16b17039"
    assert row["closing"] is not None
    assert row["closing"]["amount"] == "22811.46" and row["closing"]["side"] == "Dr"
    ids = [r.findtext("HEADER/ID") for r in reader.sent]
    assert ids == ["BridgeLedgerNames", "BridgeOneLedger"]


# --- 3. The copy of changes: the recorded AlterID page -----------------------------


def test_the_recorded_since_page_holds_only_vouchers_above_its_alter_id():
    found = records.vouchers(recorded("RECORDED_SCRUBBED_R13b_since_70547.xml"))
    assert len(found) == 3
    assert all(v.alter_id > 70547 for v in found)
    assert all(v.guid for v in found)


# --- 4. A heavy request waits for Tally, and has a timeout -------------------------


class Slow:
    def __init__(self, up: list[bool], delay_s: float = 0.0) -> None:
        self.up = up
        self.delay_s = delay_s
        self.checks = 0
        self.posts = 0

    async def is_up(self) -> bool:
        self.checks += 1
        return self.up.pop(0) if len(self.up) > 1 else self.up[0]

    async def post(self, env: bytes):
        self.posts += 1
        await asyncio.sleep(self.delay_s)
        return parse_answer(b"<ENVELOPE><BODY><DATA><COLLECTION/></DATA></BODY></ENVELOPE>")


def test_a_heavy_request_waits_until_tally_answers():
    reader = Slow([False, False, True])
    asyncio.run(heavy_post(reader, b"<ENVELOPE/>", timeout_s=1, wait_s=5, poll_s=0.01))
    assert reader.checks == 3 and reader.posts == 1


def test_a_heavy_request_never_reaches_a_tally_that_does_not_answer():
    reader = Slow([False])
    with pytest.raises(TallyDown):
        asyncio.run(heavy_post(reader, b"<ENVELOPE/>", timeout_s=1, wait_s=0.05, poll_s=0.01))
    assert reader.posts == 0


def test_a_chat_call_checks_tally_once_and_does_not_wait():
    reader = Slow([False])
    with pytest.raises(TallyDown):
        asyncio.run(wait_for_tally(reader, 0))
    assert reader.checks == 1


def test_a_heavy_request_has_a_total_timeout():
    reader = Slow([True], delay_s=5)
    with pytest.raises(TallyTimeout):
        asyncio.run(heavy_post(reader, b"<ENVELOPE/>", timeout_s=0.05))


def test_a_heavy_request_needs_a_timeout():
    with pytest.raises(ValueError):
        asyncio.run(heavy_post(Slow([True]), b"<ENVELOPE/>", timeout_s=0))


def test_list_vouchers_does_not_send_its_request_to_a_closed_tally():
    class Closed(Recorded):
        async def is_up(self) -> bool:
            return False

    reader = Closed(
        {
            "BridgeCompanies": parse_answer(
                b"<ENVELOPE><COLLECTION><COMPANY NAME='Alpha Co'><NAME>Alpha Co</NAME>"
                b"<BOOKSFROM>20260401</BOOKSFROM></COMPANY></COLLECTION></ENVELOPE>"
            )
        }
    )
    server = build_read_server(reader, ONE)
    req = _t.CallToolRequest(
        method="tools/call",
        params=_t.CallToolRequestParams(
            name="list_vouchers", arguments={"from_date": "2026-11-01", "to_date": "2026-11-30"}
        ),
    )
    result = asyncio.run(server._mcp_server.request_handlers[_t.CallToolRequest](req)).root
    assert result.isError is True
    assert [r.findtext("HEADER/ID") for r in reader.sent] == ["BridgeCompanies"]


# --- Verifier findings 1 and 2: the balance lookups --------------------------------


def _names_reader(cls):
    names = parse_answer(
        b"<ENVELOPE><BODY><DATA><COLLECTION>"
        b"<LEDGER NAME='N897574a8'><PARENT>N16b17039</PARENT></LEDGER>"
        b"</COLLECTION></DATA></BODY></ENVELOPE>"
    )
    return cls(
        {
            "BridgeLedgerNames": names,
            "BridgeOneLedger": recorded("RECORDED_SCRUBBED_R06d_one_ledger.xml"),
        }
    )


def test_a_tally_closed_after_the_names_still_answers_the_names():
    # The names are in the cache, and Tally closes: the call answers the names
    # with no balance, not a "Tally is down" refusal.
    reader = _names_reader(Recorded)
    server = build_read_server(reader, ONE)

    def call() -> dict:
        req = _t.CallToolRequest(
            method="tools/call",
            params=_t.CallToolRequestParams(name="find_ledgers", arguments={"query": "n8975"}),
        )
        result = asyncio.run(server._mcp_server.request_handlers[_t.CallToolRequest](req)).root
        assert result.isError is not True, result.content[0].text
        return json.loads(result.content[0].text)

    assert call()["ledgers"][0]["closing"] is not None
    reader.up = False
    body = call()
    assert body["row_count"] == 1 and body["ledgers"][0]["closing"] is None
    assert body["balances_note"]


def test_slow_balance_lookups_stop_inside_the_call_deadline():
    class SlowLedger(Recorded):
        async def post(self, env: bytes):
            if SafeET.fromstring(env).findtext("HEADER/ID") == "BridgeOneLedger":
                self.sent.append(SafeET.fromstring(env))
                await asyncio.sleep(5)
            return await super().post(env)

    reader = _names_reader(SlowLedger)
    fast = Settings(allowed_companies=(CO,), tally_timeout_s=0.2, call_deadline_s=0.5)
    server = build_read_server(reader, fast)
    req = _t.CallToolRequest(
        method="tools/call",
        params=_t.CallToolRequestParams(name="find_ledgers", arguments={"query": "n8975"}),
    )
    result = asyncio.run(server._mcp_server.request_handlers[_t.CallToolRequest](req)).root
    assert result.isError is not True, result.content[0].text
    body = json.loads(result.content[0].text)
    assert body["ledgers"][0]["closing"] is None and body["balances_note"]


def test_a_ledger_that_tally_refuses_keeps_not_given_and_the_call_answers():
    from tally_bridge.reader import TallyRefused

    class Refuses(Recorded):
        async def post(self, env: bytes):
            if SafeET.fromstring(env).findtext("HEADER/ID") == "BridgeOneLedger":
                raise TallyRefused("odd name")
            return await super().post(env)

    body = _call(_names_reader(Refuses), "find_ledgers", {"query": "n8975"})
    assert body["row_count"] == 1 and body["ledgers"][0]["closing"] is None
