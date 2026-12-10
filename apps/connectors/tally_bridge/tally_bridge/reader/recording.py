"""The requests to record on a real TallyPrime, before a tool builds on them.

Brief section 5.4: prove each envelope on the office Tally first. This module
writes each request to a file. A person sends each file to TallyPrime on the
office PC and saves the answer next to it:

    python -m tally_bridge record-requests <folder> --company "<exact company name>" \
        --ledger "<a busy ledger>" --year-from 2026-04-01 --as-of 2026-11-30 \
        --month-from 2026-11-01 --month-to 2026-11-30

The company name comes from the person at run time. The program holds no
company name of ours (brief test 17).

The committed copies in ``fixtures/requests/`` hold placeholders in place of
the inputs (``placeholder_requests``): COMPANY NAME, LEDGER NAME, and the date
tokens of ``DATE_TOKENS``. ``recorder/record.ps1`` fills them in on the Tally
PC and sends each file, so a recording needs no Python (TLR-9).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from tally_bridge.reader import envelope


@dataclass(frozen=True)
class Dates:
    """The dates of one recording: the books from, the as-of date, one month."""

    year_from: date
    as_of: date
    month_from: date
    month_to: date

    def check(self) -> None:
        if not (self.year_from <= self.month_from <= self.month_to <= self.as_of):
            raise ValueError("Give year-from <= month-from <= month-to <= as-of.")


@dataclass(frozen=True)
class Recording:
    file: str
    why: str
    build: Callable[[str, str, Dates], bytes]  # (company, ledger, dates) -> request


# Four dates that no real recording uses, and that differ from each other.
# placeholder_requests writes the requests with them, then puts the token in
# place of each date text. recorder/record.ps1 puts the real date back.
_SENTINEL = Dates(date(1901, 4, 1), date(1902, 3, 31), date(1902, 1, 1), date(1902, 1, 31))
DATE_TOKENS: dict[str, str] = {
    "19010401": "YEAR-FROM",
    "19020331": "AS-OF",
    "19020101": "MONTH-FROM",
    "19020131": "MONTH-TO",
    # The same dates as TDL date text, in the FILTER formula of a voucher
    # collection (TLR-11). recorder/record.ps1 writes them as 01-Nov-2026.
    "01-Apr-1901": "TDL-YEARSTART",
    "31-Mar-1902": "TDL-ASOF",
    "01-Jan-1902": "TDL-MONTHSTART",
    "31-Jan-1902": "TDL-MONTHEND",
}
SAMPLE_GUID = "00000000-0000-0000-0000-000000000000-00000000"

RECORDINGS: tuple[Recording, ...] = (
    Recording(
        "R02_companies.xml",
        "The open companies, for status and the allow-list",
        lambda c, led, d: envelope.collection("BridgeCompanies", company=None),
    ),
    Recording(
        "R14_voucher_types.xml",
        "list_vouchers with a type (CONN-7e): every voucher type with its parent. "
        "Check that a child type of Sales names Sales as its parent",
        lambda c, led, d: envelope.collection("BridgeVoucherTypes", company=c),
    ),
    # R03b (every ledger with its balance on a date) hung a real TallyPrime for
    # 300 s in run 5, and port 9000 stayed silent until a restart. It is gone,
    # and a fence keeps it out (tests/unit/test_tally_bridge_run5.py).
    Recording(
        "R03c_ledger_names.xml",
        "find_ledgers: every ledger with its name and group only, no balance "
        "(R03b, with balances, hung Tally). Note the size and the time",
        lambda c, led, d: envelope.ledger_names(company=c),
    ),
    Recording(
        "R04_trial_balance.xml",
        "Brief test 6: compare with the Tally screen, group by group",
        lambda c, led, d: envelope.report(
            "Trial Balance", company=c, from_date=d.year_from, to_date=d.as_of
        ),
    ),
    Recording(
        "R05_profit_and_loss.xml",
        "profit_and_loss over one financial year",
        lambda c, led, d: envelope.report(
            "Profit and Loss", company=c, from_date=d.year_from, to_date=d.as_of
        ),
    ),
    Recording(
        "R06_ledger_vouchers.xml",
        "Brief test 7, and the sign rule: use a ledger with a known Dr balance",
        lambda c, led, d: envelope.report(
            "Ledger Vouchers", company=c, from_date=d.month_from, to_date=d.month_to, ledger=led
        ),
    ),
    Recording(
        "R06c_ledger_vouchers_collection.xml",
        "ledger_statement rows: the vouchers of the month that touch LEDGER NAME, "
        "a Vouchers : Ledger collection (R06, the report, answered an empty ENVELOPE)",
        lambda c, led, d: envelope.ledger_vouchers(led, d.month_from, d.month_to, company=c),
    ),
    Recording(
        "R06d_one_ledger.xml",
        "ledger_statement balances: LEDGER NAME alone, with its closing balance on "
        "the last day of the month",
        lambda c, led, d: envelope.one_ledger(led, d.month_from, d.month_to, company=c),
    ),
    Recording(
        "R07_bills_receivable.xml",
        "Brief test 8: the total against the Bills Receivable screen",
        lambda c, led, d: envelope.report("Bills Receivable", company=c, to_date=d.as_of),
    ),
    Recording(
        "R08_bills_payable.xml",
        "outstanding with side payable",
        lambda c, led, d: envelope.report("Bills Payable", company=c, to_date=d.as_of),
    ),
    Recording(
        "R09b_vouchers_in_range.xml",
        "list_vouchers over one month: a voucher collection with named fields, "
        "and the month as a $Date FILTER formula (run 5: SVFROMDATE alone gave the whole year)",
        lambda c, led, d: envelope.vouchers_in_range(d.month_from, d.month_to, company=c),
    ),
    Recording(
        "R10_stock_summary.xml",
        "stock_summary on one date",
        lambda c, led, d: envelope.report("Stock Summary", company=c, to_date=d.as_of),
    ),
    Recording(
        "R11b_voucher_by_guid.xml",
        "get_voucher by GUID as a collection (R11, the object export, failed): "
        "put the GUID of one voucher from R09 in place of the zeros",
        lambda c, led, d: envelope.voucher(SAMPLE_GUID, company=c),
    ),
    Recording(
        "R12_voucher_by_number.xml",
        "get_voucher by type and number: put a voucher type and number from R09 in place of the placeholders",
        lambda c, led, d: envelope.voucher_by_number("VOUCHER TYPE", "NUMBER", company=c),
    ),
    Recording(
        "R13b_vouchers_since.xml",
        "TLY-4 local copy: the vouchers of the month changed after AlterID 0. The "
        "month is a $Date FILTER formula (run 5: the static variables gave the whole year)",
        lambda c, led, d: envelope.vouchers_since(0, d.month_from, d.month_to, company=c),
    ),
)


def write_requests(folder: Path, company: str, ledger: str, dates: Dates) -> list[Path]:
    """Each request of RECORDINGS, for one company, one ledger and the dates."""
    dates.check()
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for rec in RECORDINGS:
        path = folder / rec.file
        path.write_bytes(rec.build(company, ledger, dates))
        written.append(path)
    return written


def placeholder_requests() -> dict[str, bytes]:
    """The requests as committed in fixtures/requests/: placeholders, no real date."""
    out = {}
    for rec in RECORDINGS:
        text = rec.build("COMPANY NAME", "LEDGER NAME", _SENTINEL).decode("utf-8")
        for value, token in DATE_TOKENS.items():
            text = text.replace(value, token)
        out[rec.file] = text.encode("utf-8")
    return out
