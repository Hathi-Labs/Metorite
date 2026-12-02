"""TLR-3: TallyPrime's error answers are refusals, never empty successes.

Recorded R11 (TallyPrime 7.1, 2026-12-02): an unknown voucher GUID gave HTTP
200, the header RESPSTATUS 0, and the body
``<ERRORMSG>Could not find Voucher:<guid>!</ERRORMSG>``. The parser read it as
an answer with no vouchers.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.reader import envelope  # noqa: E402
from tally_bridge.reader.client import TallyClient  # noqa: E402
from tally_bridge.reader.parse import (  # noqa: E402
    TallyNotFound,
    TallyRefused,
    parse_answer,
)

NOT_FOUND = (ROOT / "fixtures" / "recorded" / "RECORDED_SCRUBBED_R11_voucher_not_found.xml").read_bytes()
GOOD = b"<ENVELOPE><BODY><DATA><COLLECTION></COLLECTION></DATA></BODY></ENVELOPE>"


def test_a_root_errormsg_is_not_found_even_with_no_header():
    with pytest.raises(TallyNotFound) as caught:
        parse_answer(NOT_FOUND, "text/xml; charset=utf-8")
    assert caught.value.detail.startswith("Could not find Voucher:")


def test_respstatus_0_is_a_refusal_whatever_the_body_holds():
    with pytest.raises(TallyRefused):
        parse_answer(GOOD, "text/xml", "0")
    with pytest.raises(TallyRefused):
        parse_answer(b"not xml at all", "text/xml", "0")
    with pytest.raises(TallyNotFound):
        parse_answer(NOT_FOUND, "text/xml", " 0 ")


def test_respstatus_1_or_no_header_reads_the_answer():
    assert parse_answer(GOOD, "text/xml", "1").tag == "ENVELOPE"
    assert parse_answer(GOOD, "text/xml", None).tag == "ENVELOPE"


def test_another_errormsg_is_a_plain_refusal_not_a_not_found():
    with pytest.raises(TallyRefused) as caught:
        parse_answer(b"<ERRORMSG>Company not open</ERRORMSG>")
    assert not isinstance(caught.value, TallyNotFound)


def test_the_client_passes_the_respstatus_header_to_the_parser():
    def handler(_req):
        return httpx.Response(200, content=GOOD, headers={"RESPSTATUS": "0"})

    c = TallyClient("http://127.0.0.1:9000", 1, transport=httpx.MockTransport(handler))
    with pytest.raises(TallyRefused):
        asyncio.run(c.post(envelope.collection("BridgeCompanies", company=None)))


def test_the_client_reads_the_recorded_not_found_as_not_found():
    def handler(_req):
        return httpx.Response(
            200,
            content=NOT_FOUND,
            headers={"RESPSTATUS": "0", "content-type": "text/xml; charset=utf-8"},
        )

    c = TallyClient("http://127.0.0.1:9000", 1, transport=httpx.MockTransport(handler))
    with pytest.raises(TallyNotFound):
        asyncio.run(c.post(envelope.voucher("74ccd082-0000-0000-0000-000000000000-0000ad16", company="A")))
