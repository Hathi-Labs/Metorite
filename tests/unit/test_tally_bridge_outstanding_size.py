"""CONN-7d (task 5692): outstanding for all parties never answers "too large".

On the FINANCE PC (8 Dec), ``outstanding`` receivable with no party answered
"The answer is too large". The tool cut the bills at MAX_ROWS (200), and 200
bills passed the 20 000-byte limit of one answer. Every bill here is
SYNTHETIC.
"""

from __future__ import annotations

import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

import mcp.types as types
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.reader.parse import parse_answer  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.tools import build_read_server  # noqa: E402
from tally_bridge.tools.common import MAX_ANSWER_BYTES, fit_rows  # noqa: E402

ONE = Settings(allowed_companies=("Alpha Co",))
PARTIES = 60
BILLS = 1000


def _bills_answer() -> bytes:
    rows = []
    for i in range(BILLS):
        party = f"Synthetic Party {i % PARTIES:02d} Private Limited"
        rows.append(
            f"<BILLFIXED><BILLDATE>1-Jan-26</BILLDATE><BILLREF>SYN-{i:05d}</BILLREF>"
            f"<BILLPARTY>{party}</BILLPARTY></BILLFIXED>"
            f"<BILLCL>-{100 + i}.50</BILLCL><BILLDUE>31-Jan-26</BILLDUE>"
            f"<BILLOVERDUE>59</BILLOVERDUE>"
        )
    return ("<ENVELOPE>" + "".join(rows) + "</ENVELOPE>").encode()


def _companies():
    return parse_answer(
        b"<ENVELOPE><BODY><DESC><CMPINFO><COMPANY>1</COMPANY></CMPINFO></DESC><DATA><COLLECTION>"
        b'<COMPANY NAME="Alpha Co"><STARTINGFROM TYPE="Date">20250401</STARTINGFROM>'
        b'<BOOKSFROM TYPE="Date">20250401</BOOKSFROM><NAME TYPE="String">Alpha Co</NAME>'
        b"</COMPANY></COLLECTION></DATA></BODY></ENVELOPE>"
    )


class BigReader:
    async def is_up(self) -> bool:
        return True

    async def post(self, envelope: bytes):
        if SafeET.fromstring(envelope).find("HEADER/ID").text == "BridgeCompanies":
            return _companies()
        return parse_answer(_bills_answer())


def _call(args: dict):
    server = build_read_server(BigReader(), ONE)
    req = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name="outstanding", arguments=args),
    )
    return asyncio.run(server._mcp_server.request_handlers[types.CallToolRequest](req)).root


def test_all_parties_with_a_thousand_bills_answers_under_the_limit():
    result = _call({"side": "receivable", "as_of": "2026-03-31"})
    text = result.content[0].text
    assert result.isError is not True, text
    assert len(text.encode("utf-8")) <= MAX_ANSWER_BYTES
    body = json.loads(text)
    assert body["truncated"] is True
    assert 0 < body["row_count"] == len(body["bills"]) < 200
    # The total covers every bill, not only the bills shown.
    every = sum(Decimal(100 + i) + Decimal("0.50") for i in range(BILLS))
    assert body["total"] == {"amount": f"{every:.2f}", "side": "Dr"}
    assert body["party_count"] == PARTIES
    assert len(body["parties"]) == 25
    totals = [Decimal(p["amount"]) for p in body["parties"]]
    assert totals == sorted(totals, reverse=True)
    assert sum(p["bill_count"] for p in body["parties"]) <= BILLS


def test_one_party_has_no_party_list():
    result = _call(
        {"side": "receivable", "as_of": "2026-03-31", "party": "Synthetic Party 07 Private Limited"}
    )
    body = json.loads(result.content[0].text)
    assert "parties" not in body and "party_count" not in body
    assert body["row_count"] == len(body["bills"]) > 0


def test_fit_rows_keeps_every_row_that_fits_and_marks_the_cut():
    rows = [{"n": i, "pad": "x" * 100} for i in range(400)]
    body = fit_rows({"k": 1}, "rows", rows)
    size = len(json.dumps(body, separators=(",", ":")).encode())
    assert size <= MAX_ANSWER_BYTES and body["truncated"] is True
    n = body["row_count"]
    bigger = dict(body, rows=rows[: n + 1], row_count=n + 1)
    assert len(json.dumps(bigger, separators=(",", ":")).encode()) > MAX_ANSWER_BYTES
    small = fit_rows({}, "rows", rows[:3])
    assert small["row_count"] == 3 and small["truncated"] is False
    assert fit_rows({}, "rows", rows[:3], cut=True)["truncated"] is True
