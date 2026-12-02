"""TLR-1 and TLR-10: the readers meet real TallyPrime answers.

Each fixture under ``fixtures/recorded/`` is a trimmed piece of a real
TallyPrime 7.1 answer, recorded on 2026-12-02 and scrubbed: every name is a
pseudonym, and every amount is scaled by one hidden factor. Tags, structure,
dates, signs and counts are real.
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.reader import records  # noqa: E402
from tally_bridge.reader.parse import TallyAnswerError, clean, parse_answer  # noqa: E402

RECORDED = ROOT / "fixtures" / "recorded"


def answer(name: str):
    return parse_answer((RECORDED / name).read_bytes(), "text/xml; charset=utf-8")


def test_every_recorded_fixture_says_it_is_scrubbed_and_stays_small():
    files = sorted(RECORDED.iterdir())
    assert files
    for f in files:
        assert f.name.startswith("RECORDED_SCRUBBED_"), f.name
        assert f.read_text(encoding="utf-8").startswith("<!-- RECORDED_SCRUBBED:"), f.name
        # A few records each, never a whole recorded answer of 1 MB.
        assert f.stat().st_size < 100_000, f.name


# --- TLR-1: the parser --------------------------------------------------------------


def test_a_tag_with_an_undeclared_prefix_is_read_not_refused():
    # R12 holds <UDF:ICICIBANKTRANSID ...> from a bank plug-in, with no xmlns:UDF.
    text = (RECORDED / "RECORDED_SCRUBBED_R12_voucher_by_number.xml").read_text(encoding="utf-8")
    assert "<UDF:" in text and "xmlns:UDF" not in text
    found = records.vouchers(answer("RECORDED_SCRUBBED_R12_voucher_by_number.xml"))
    assert len(found) == 1
    v = found[0]
    assert v.guid == "74ccd082-0000-0000-0000-000000000000-0000ad16"
    assert v.on == date(2026, 11, 30)
    assert (v.voucher_type, v.number, v.party) == ("Payment", "1330", "N92eb288b")
    assert [(e.ledger, e.amount.text, e.amount.side) for e in v.entries] == [
        ("N92eb288b", "27545.60", "Dr"),
        ("N74596b80", "27545.60", "Cr"),
    ]


@pytest.mark.parametrize(
    "body",
    [
        "<ENVELOPE><A:X>1</A:X></ENVELOPE>",
        '<ENVELOPE><X A:y="1">1</X></ENVELOPE>',
        "<ENVELOPE><B xmlns:A='urn:a'><A:X>1</A:X></B><A:X>2</A:X></ENVELOPE>",
        "<A:ENVELOPE><A:X>1</A:X></A:ENVELOPE>",
        # A comment or an instruction before the root holds no declaration.
        "<!-- c <X> --><E><A:X/></E>",
        "<?pi <X> ?><E><A:X/></E>",
        '<E note="a > b"><A:X/></E>',
        "<E/>",
    ],
)
def test_each_undeclared_prefix_gets_a_declaration_on_the_root(body):
    parse_answer(body.encode())


@pytest.mark.parametrize("body", [b"<" + b"a" * 200_000, b"<E " + b'x="' * 100_000])
def test_a_long_unclosed_tag_fails_fast(body):
    # The root scan is linear: a truncated or hostile answer must not hang.
    import time

    start = time.monotonic()
    with pytest.raises(TallyAnswerError):
        parse_answer(body + b"<A:X/>")
    assert time.monotonic() - start < 2


def test_a_declared_prefix_is_not_declared_twice():
    body = '<ENVELOPE xmlns:UDF="urn:x"><UDF:X>1</UDF:X></ENVELOPE>'
    assert clean(body.encode()).count("xmlns:UDF") == 1
    parse_answer(body.encode())


def test_an_answer_with_no_prefix_is_unchanged():
    body = b"<ENVELOPE><X>a: b</X></ENVELOPE>"
    assert clean(body) == body.decode()


def test_a_whole_real_voucher_with_cost_centres_reads_its_entries_only():
    found = records.vouchers(answer("RECORDED_SCRUBBED_R09_day_book.xml"))
    assert len(found) == 2
    for v in found:
        assert v.guid and v.on == date(2026, 11, 30) and v.voucher_type
        assert v.alter_id > 0
        # The cost-centre lists hold AMOUNT too. The entries read only the
        # amount of each ledger entry, so debits equal credits. The scrub
        # scaled and rounded each amount, so allow 1 paisa for each entry.
        dr = sum(e.amount.value for e in v.entries if e.amount.side == "Dr")
        cr = sum(e.amount.value for e in v.entries if e.amount.side == "Cr")
        assert dr > 0 and abs(dr - cr) <= Decimal("0.01") * len(v.entries)
    text = (RECORDED / "RECORDED_SCRUBBED_R09_day_book.xml").read_text(encoding="utf-8")
    assert "COSTCENTREALLOCATIONS.LIST" in text


def test_the_counts_of_cmpinfo_are_never_records():
    # R13 came back empty. Its CMPINFO still says <VOUCHER>342</VOUCHER>.
    root = answer("RECORDED_SCRUBBED_R13_vouchers_since_empty.xml")
    assert root.find("BODY/DESC/CMPINFO/VOUCHER").text == "342"
    assert records.vouchers(root) == []
    assert records.ledgers(root) == []
    assert records.company_names(root) == []


def test_the_companies_answer_names_the_one_open_company():
    assert records.company_names(answer("RECORDED_SCRUBBED_R02_companies.xml")) == ["Nc8f269ef"]


def test_the_ledgers_answer_reads_name_group_and_balances():
    found = records.ledgers(answer("RECORDED_SCRUBBED_R03_ledgers.xml"))
    assert [(x.name, x.group) for x in found] == [
        ("N4d082198", "Purchase Accounts"),
        ("Nbe8f0934", "Sundry Creditors"),
        ("N894cce81", "Sales Accounts"),
    ]


# --- TLR-10: the report shapes ----------------------------------------------------------


def test_profit_and_loss_reads_dspaccname_and_plamt():
    lines = records.profit_and_loss(answer("RECORDED_SCRUBBED_R05_profit_and_loss.xml"))
    assert len(lines) == 9
    groups = [x for x in lines if not x.detail]
    assert [x.name for x in groups] == [
        "Sales Accounts",
        "Direct Incomes",
        "Cost of Sales :",
        "Indirect Incomes",
        "Indirect Expenses",
    ]
    # The detail rows of Cost of Sales add up to it: opening + purchases
    # - closing stock + direct expenses. Amounts are scaled, so allow 1 paisa.
    by = {x.name: x.amount for x in lines}
    signed = {k: (a.value if a.side == "Cr" else -a.value) for k, a in by.items()}
    parts = (
        signed["Opening Stock"]
        + signed["Add: Purchase Accounts"]
        - signed["Less: Closing Stock"]
        + signed["Direct Expenses"]
    )
    assert abs(parts - signed["Cost of Sales :"]) <= Decimal("0.01")


@pytest.mark.parametrize(
    "name",
    ["RECORDED_SCRUBBED_R07_bills_receivable.xml", "RECORDED_SCRUBBED_R08_bills_payable.xml"],
)
def test_a_bill_date_that_is_not_a_date_does_not_fail_the_report(name):
    found = records.bills(answer(name))
    assert len(found) == 3
    for b in found:
        assert b.ref and b.party and b.amount.side
        # The scrub replaced the date text. The bill still reads, with no date.
        assert b.on is None and b.due is None
        assert b.overdue_days is not None and b.overdue_days > 0


def test_the_receivable_bills_keep_their_sign_and_overdue_days():
    found = records.bills(answer("RECORDED_SCRUBBED_R07_bills_receivable.xml"))
    assert [(b.amount.text, b.amount.side, b.overdue_days) for b in found] == [
        ("1269.68", "Dr", 1384),
        ("3259.74", "Dr", 1364),
        ("7020.36", "Dr", 1232),
    ]
