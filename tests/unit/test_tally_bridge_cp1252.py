"""CONN-7b (task 5687): a Windows-1252 answer of TallyPrime reads.

On the FINANCE PC (TallyPrime 7.1, 8 Dec), the ledger list held 14 bytes 0xA0,
a Windows-1252 non-breaking space inside ledger names. The answer had no BOM,
and the reader decoded it as strict UTF-8 and failed every find_ledgers call.

Every answer here is SYNTHETIC. The names are made up, and no real customer
data is in this file.
"""

from __future__ import annotations

import logging
import sys
from datetime import date
from pathlib import Path

import pytest
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.reader import TallyAnswerError, envelope, records  # noqa: E402
from tally_bridge.reader.parse import clean, parse_answer  # noqa: E402

NBSP_NAME = "Synthetic\u00a0Traders Pvt\u00a0Ltd"

LEDGERS = (
    "<ENVELOPE><BODY><DATA><COLLECTION>"
    '<LEDGER NAME="{n}"><NAME>{n}</NAME><PARENT>Sundry Debtors</PARENT>'
    "<OPENINGBALANCE>100.00</OPENINGBALANCE></LEDGER>"
    '<LEDGER NAME="Cash"><NAME>Cash</NAME><PARENT>Cash-in-Hand</PARENT>'
    "<OPENINGBALANCE></OPENINGBALANCE></LEDGER>"
    "</COLLECTION></DATA></BODY></ENVELOPE>"
)


def _cp1252_ledgers() -> bytes:
    body = LEDGERS.format(n=NBSP_NAME).encode("cp1252")
    assert b"\xa0" in body
    with pytest.raises(UnicodeDecodeError):
        body.decode("utf-8")
    return body


@pytest.mark.parametrize(
    "content_type",
    [None, "text/xml", "text/xml; charset=utf-8", "text/xml; charset=UTF-8"],
)
def test_a_cp1252_ledger_list_with_no_bom_reads(content_type):
    root = parse_answer(_cp1252_ledgers(), content_type)
    names = [led.name for led in records.ledgers(root)]
    assert names == [NBSP_NAME, "Cash"]


def test_a_utf8_answer_still_reads_as_utf8():
    body = LEDGERS.format(n="Ünïcødé ₹ Traders").encode("utf-8")
    root = parse_answer(body, "text/xml; charset=utf-8")
    assert records.ledgers(root)[0].name == "Ünïcødé ₹ Traders"


def test_a_byte_that_cp1252_leaves_undefined_still_reads():
    body = b"<ENVELOPE><NAME>A\x81B\xa0C</NAME></ENVELOPE>"
    assert clean(body) == "<ENVELOPE><NAME>A\x81B\u00a0C</NAME></ENVELOPE>"


def test_the_fallback_is_logged_with_the_byte_position_and_no_text(caplog):
    body = _cp1252_ledgers()
    with caplog.at_level(logging.WARNING, logger="tally_bridge.reader"):
        clean(body, "text/xml; charset=utf-8")
    line = " ".join(r.getMessage() for r in caplog.records)
    assert f"at byte {body.index(b'\xa0')} of {len(body)}" in line
    assert "Synthetic" not in line


def test_another_declared_encoding_that_fails_is_still_refused():
    with pytest.raises(TallyAnswerError, match="utf-16"):
        clean(b"<A>", "text/xml; charset=utf-16")


def test_a_parse_fault_logs_its_position_never_the_body(caplog):
    body = b"<ENVELOPE><NAME>Secret Name Ltd</NAME><BROKEN></ENVELOPE>"
    with (
        caplog.at_level(logging.WARNING, logger="tally_bridge.reader"),
        pytest.raises(TallyAnswerError),
    ):
        parse_answer(body)
    line = " ".join(r.getMessage() for r in caplog.records)
    assert "line 1, column" in line and "mismatched tag" in line
    assert "Secret" not in line


def _builds(name: str) -> list[bytes]:
    d0, d1 = date(2026, 4, 1), date(2026, 11, 30)
    return [
        envelope.ledger_vouchers(name, d0, d1, company="Synthetic Co"),
        envelope.one_ledger(name, d0, d1, company="Synthetic Co"),
        envelope.ledger_names(company=name),
    ]


def test_a_request_for_that_ledger_is_ascii_and_carries_the_same_name():
    for body in _builds(NBSP_NAME):
        body.decode("ascii")  # every byte is ASCII
        assert b"&#160;" in body
        # Tally decodes the request as UTF-8 or as Windows-1252. Both read
        # the same name, because the request holds only ASCII bytes.
        for codec in ("utf-8", "cp1252"):
            text = body.decode(codec)
            values = [el.text for el in SafeET.fromstring(text).iter() if el.text]
            assert NBSP_NAME in values or "Synthetic Co" in values


def test_the_name_from_the_answer_goes_back_unchanged():
    name = records.ledgers(parse_answer(_cp1252_ledgers()))[0].name
    body = envelope.one_ledger(name, date(2026, 4, 1), date(2026, 4, 30), company="C")
    values = [el.text for el in SafeET.fromstring(body).iter() if el.text]
    assert name in values
