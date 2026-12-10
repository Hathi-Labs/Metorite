"""The XML envelopes that the bridge sends to TallyPrime (brief section 5.4).

Two rules shape this module.

**Rule 3 of section 6.5: no raw XML, ever.** A caller never passes XML or
TDL. It names a report or a collection from the fixed tables below, and it
gives typed values: a company name, dates and a ledger name. Those values go
only into ``STATICVARIABLES``, as element text. ElementTree escapes ``&``,
``<`` and ``>`` in element text, so a value cannot close its element and
open another. A value with a character that XML 1.0 cannot hold is refused.

**Rule 7: the read path never sends an import.** ``TALLYREQUEST`` is always
the constant of ``_REQUEST_KIND``, and no input reaches it. The fence is
``tests/unit/test_tally_bridge_reader.py``.

Each report name and collection is a guess until it is proven on a real
TallyPrime. The README of the bridge lists the requests to record.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date

from tally_bridge.reader.values import to_tally_date

# The one kind of request the reader sends. Never an input.
_REQUEST_KIND = "Export"

# The reports that the read tools use. A report name is never an input.
REPORTS = frozenset(
    {
        "Trial Balance",
        "Profit and Loss",
        "Ledger Vouchers",
        "Bills Receivable",
        "Bills Payable",
        "Day Book",
        "Stock Summary",
    }
)


@dataclass(frozen=True)
class Collection:
    tally_type: str
    fetch: tuple[str, ...]


# The inline TDL collections. The TDL text comes from this table only.
COLLECTIONS: dict[str, Collection] = {
    "BridgeCompanies": Collection("Company", ("Name", "StartingFrom", "BooksFrom")),
    # CONN-7e: the voucher type masters, so "Sales" also finds the vouchers of
    # a child type such as "Sales GST". A master list, like R03c: Tally works
    # nothing out.
    "BridgeVoucherTypes": Collection("VoucherType", ("Name", "Parent")),
}

# XML 1.0 allows tab, newline and carriage return, and no other control character.
_NOT_XML = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ud800-\\udfff\\ufffe\\uffff]")
_MAX_INPUT = 200


def _value(text: str) -> str:
    """A typed input, checked before it goes into the envelope."""
    if not isinstance(text, str):
        raise TypeError("An envelope input must be text.")
    if _NOT_XML.search(text):
        raise ValueError("The input holds a character that XML cannot carry.")
    if len(text) > _MAX_INPUT:
        raise ValueError(f"The input is longer than {_MAX_INPUT} characters.")
    return text


def _envelope(kind: str, request_id: str) -> tuple[ET.Element, ET.Element]:
    env = ET.Element("ENVELOPE")
    header = ET.SubElement(env, "HEADER")
    ET.SubElement(header, "VERSION").text = "1"
    ET.SubElement(header, "TALLYREQUEST").text = _REQUEST_KIND
    ET.SubElement(header, "TYPE").text = kind
    ET.SubElement(header, "ID").text = request_id
    desc = ET.SubElement(ET.SubElement(env, "BODY"), "DESC")
    return env, desc


def _statics(
    desc: ET.Element,
    company: str | None,
    from_date: date | None = None,
    to_date: date | None = None,
    ledger: str | None = None,
) -> None:
    sv = ET.SubElement(desc, "STATICVARIABLES")
    if company is not None:
        ET.SubElement(sv, "SVCURRENTCOMPANY").text = _value(company)
    if from_date is not None:
        ET.SubElement(sv, "SVFROMDATE").text = to_tally_date(from_date)
    if to_date is not None:
        ET.SubElement(sv, "SVTODATE").text = to_tally_date(to_date)
    if ledger is not None:
        ET.SubElement(sv, "LEDGERNAME").text = _value(ledger)
    ET.SubElement(sv, "SVEXPORTFORMAT").text = "$$SysName:XML"


def _bytes(env: ET.Element) -> bytes:
    # Rule 7, a second lock: every builder ends here, and the request it built
    # must hold exactly one TALLYREQUEST, and that one must be the export kind.
    kinds = [el.text for el in env.iter("TALLYREQUEST")]
    if kinds != [_REQUEST_KIND]:
        raise RuntimeError("The reader builds export requests only.")
    # CONN-7b: ASCII only. A character past ASCII, such as the non-breaking
    # space in a ledger name, goes as a character reference (&#160;), so
    # TallyPrime reads the same name whether it decodes the request as UTF-8
    # or as Windows-1252.
    return ET.tostring(env, encoding="us-ascii", xml_declaration=False)


def report(
    name: str,
    *,
    company: str | None,
    from_date: date | None = None,
    to_date: date | None = None,
    ledger: str | None = None,
) -> bytes:
    """A report export, such as the trial balance on one date."""
    if name not in REPORTS:
        raise ValueError(f"Unknown report {name!r}.")
    env, desc = _envelope("Data", name)
    _statics(desc, company, from_date, to_date, ledger)
    return _bytes(env)


# A Tally GUID: hex groups joined by dashes, such as
# "a1b2c3d4-0000-1111-2222-333344445555-0000001a". Only this shape may go into
# the header, so no input text ever reaches the request kind or the TDL.
GUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4,12}){3,6}")


def is_guid(text: str) -> bool:
    """The whole text is a GUID. fullmatch, so a trailing newline fails too."""
    return GUID.fullmatch(text) is not None


# One voucher by its GUID. The object export (TYPE Object, ID TYPE="GUID")
# failed on a real TallyPrime 7.1: "Could not find Voucher:<guid>" with
# RESPSTATUS 0 (recorded R11, 2026-12-02), for a GUID taken from the day book.
# The collection by type and number (R12) worked, so this request takes the
# same shape: a fixed formula, and the GUID only as a variable value. The GUID
# must also match the GUID pattern, so no other text reaches Tally.
_BY_GUID = "BridgeVoucherByGuid"
_VAR_GUID = "BridgeVchGuid"
_BY_GUID_FILTER = f"$Guid = ##{_VAR_GUID}"


def voucher(guid: str, *, company: str) -> bytes:
    """One voucher by its GUID, as a collection export (RERECORD R11b)."""
    if not is_guid(guid):
        raise ValueError("Not a Tally voucher GUID.")
    env, desc = _envelope("Collection", _BY_GUID)
    _statics(desc, company)
    ET.SubElement(desc.find("STATICVARIABLES"), _VAR_GUID).text = guid
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": _BY_GUID, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = "Voucher"
    ET.SubElement(coll, "FETCH").text = ", ".join((*VOUCHER_FETCH, "Guid"))
    ET.SubElement(coll, "FILTER").text = "BridgeVchGuidMatch"
    ET.SubElement(
        message, "SYSTEM", {"TYPE": "Formulae", "NAME": "BridgeVchGuidMatch"}
    ).text = _BY_GUID_FILTER
    ET.SubElement(ET.SubElement(message, "VARIABLE", {"NAME": _VAR_GUID}), "TYPE").text = "String"
    return _bytes(env)


# The TDL of one voucher by its type and number. The formula is fixed text.
# The member's type and number reach Tally only as the values of the two
# variables, in STATICVARIABLES, as escaped element text. So no input text can
# become part of a formula (brief section 6.5 rule 3).
_BY_NUMBER = "BridgeVoucherByNumber"
_VAR_TYPE = "BridgeVchType"
_VAR_NUMBER = "BridgeVchNumber"
_BY_NUMBER_FILTER = f"$VoucherTypeName = ##{_VAR_TYPE} AND $VoucherNumber = ##{_VAR_NUMBER}"


def voucher_by_number(voucher_type: str, number: str, *, company: str) -> bytes:
    """The vouchers of one type with one number, as a collection export."""
    env, desc = _envelope("Collection", _BY_NUMBER)
    _statics(desc, company)
    sv = desc.find("STATICVARIABLES")
    ET.SubElement(sv, _VAR_TYPE).text = _value(voucher_type)
    ET.SubElement(sv, _VAR_NUMBER).text = _value(number)
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": _BY_NUMBER, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = "Voucher"
    ET.SubElement(coll, "FETCH").text = ", ".join((*VOUCHER_FETCH, "Guid"))
    ET.SubElement(coll, "FILTER").text = "BridgeVchMatch"
    ET.SubElement(
        message, "SYSTEM", {"TYPE": "Formulae", "NAME": "BridgeVchMatch"}
    ).text = _BY_NUMBER_FILTER
    for var in (_VAR_TYPE, _VAR_NUMBER):
        ET.SubElement(ET.SubElement(message, "VARIABLE", {"NAME": var}), "TYPE").text = "String"
    return _bytes(env)


# The vouchers of one date range (TLR-2) and the vouchers changed after one
# AlterID (TLR-4, the local copy).
# - R09, the Day Book report, ignored SVFROMDATE and SVTODATE (2026-12-02).
# - R13, a collection with TDL Date variables in its filter, came back empty.
# - Run 5 (2026-12-04): R09b, a voucher collection with only SVFROMDATE and
#   SVTODATE, answered the whole year. A month gave 2937 vouchers (8.76 MB).
#   R13b with "$AlterID > 70547" in a FILTER answered only the vouchers above
#   it. So Tally honours a FILTER formula inside the COLLECTION, and the
#   static variables do not bound a collection.
# So each voucher collection carries its range as a FILTER formula on $Date
# (TLR-11). The formula is fixed text. The bridge writes the two dates into it
# from checked ``date`` values, in the form 01-Nov-2026, which Tally reads the
# same under every company date setting. No member text reaches a formula.
# SVFROMDATE and SVTODATE stay, because they set the period of the balances.
# The fetch names fields, so a voucher is a few hundred bytes.
_IN_RANGE = "BridgeVouchersInRange"
_SINCE = "BridgeVouchersSince"
LIST_FETCH = (
    "Date",
    "VoucherTypeName",
    "VoucherNumber",
    "PartyLedgerName",
    "Guid",
    "AlterID",
    "AllLedgerEntries.LedgerName",
    "AllLedgerEntries.Amount",
)
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def tdl_date(d: date) -> str:
    """A checked date as TDL date text, such as 01-Nov-2026. Never locale text."""
    if not isinstance(d, date):
        raise TypeError("A TDL date must be a date.")
    return f"{d.day:02d}-{_MONTHS[d.month - 1]}-{d.year:04d}"


def date_filter(first: date, last: date) -> str:
    """The fixed formula of a date range, for two checked dates."""
    if last < first:
        raise ValueError("The range ends before it starts.")
    return f'$Date >= $$Date:"{tdl_date(first)}" AND $Date <= $$Date:"{tdl_date(last)}"'


def _filtered(message: ET.Element, coll: ET.Element, name: str, formula: str) -> None:
    ET.SubElement(coll, "FILTER").text = f"{name}Filter"
    ET.SubElement(message, "SYSTEM", {"TYPE": "Formulae", "NAME": f"{name}Filter"}).text = formula


def _voucher_collection(
    name: str, first: date, last: date, company: str, fetch: tuple[str, ...], formula: str | None
) -> bytes:
    ranged = date_filter(first, last)
    env, desc = _envelope("Collection", name)
    _statics(desc, company, first, last)
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": name, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = "Voucher"
    ET.SubElement(coll, "FETCH").text = ", ".join(fetch)
    _filtered(message, coll, name, ranged if formula is None else f"{ranged} AND {formula}")
    return _bytes(env)


def vouchers_in_range(from_date: date, to_date: date, *, company: str) -> bytes:
    """The vouchers of [from_date, to_date], named fields only (RERECORD R09b)."""
    return _voucher_collection(_IN_RANGE, from_date, to_date, company, LIST_FETCH, None)


def _whole(n: object, what: str) -> int:
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError(f"{what} is a whole number, 0 or more.")
    return n


def since_filter(after_alter_id: int, upto_alter_id: int | None = None) -> str:
    """The fixed AlterID formula of the copy of changes, for checked whole numbers.

    With *upto_alter_id*, one page: the AlterIDs in (after, upto]. Run 5 asked
    for every AlterID above 0 and got 65 MB in 56 s, so the copy of changes
    always asks one page at a time (TLR-11)."""
    after = _whole(after_alter_id, "after_alter_id")
    if upto_alter_id is None:
        return f"$AlterID > {after}"
    upto = _whole(upto_alter_id, "upto_alter_id")
    if upto <= after:
        raise ValueError("upto_alter_id must be above after_alter_id.")
    return f"$AlterID > {after} AND $AlterID <= {upto}"


def vouchers_since(
    after_alter_id: int,
    from_date: date,
    to_date: date,
    *,
    company: str,
    upto_alter_id: int | None = None,
) -> bytes:
    """The vouchers of one date range whose AlterID is above *after_alter_id*,
    and not above *upto_alter_id* when it is given (R13b)."""
    formula = since_filter(after_alter_id, upto_alter_id)
    fetch = (*VOUCHER_FETCH, *COPY_VOUCHER_EXTRA, "Guid", "AlterID")
    return _voucher_collection(_SINCE, from_date, to_date, company, fetch, formula)


# The ledger names (TLR-11). R03, every ledger with its balances and no
# period, sent 4,012 ledgers (1.79 MB). R03b, the same with SVFROMDATE and
# SVTODATE, hung a TallyPrime with 95 companies for 300 s, and port 9000 then
# stayed silent until a restart (run 5, 2026-12-04). The bridge never sends
# R03b again (fence: tests/unit/test_tally_bridge_run5.py). The ledger list
# now asks for the name and the group only, so Tally works out no balance.
# A balance comes from ``one_ledger``, one ledger at a time (R06d answered a
# real CLOSINGBALANCE in run 5).
_LEDGER_NAMES = "BridgeLedgerNames"
LEDGER_FETCH = ("Name", "Parent", "OpeningBalance", "ClosingBalance")


def ledger_names(*, company: str) -> bytes:
    """Every ledger of *company*, with its name, group and opening balance
    (RERECORD R03c). The opening is a stored master field, so Tally works
    nothing out. Never ask ClosingBalance or a period here: R03b hung a real
    TallyPrime (TLR-11). The local copy works the closing out (TLY-4b)."""
    env, desc = _envelope("Collection", _LEDGER_NAMES)
    _statics(desc, company)
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": _LEDGER_NAMES, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = "Ledger"
    ET.SubElement(coll, "FETCH").text = "Name, Parent, OpeningBalance"
    return _bytes(env)


# One ledger's statement (TLR-5). R06, the Ledger Vouchers report, answered
# <ENVELOPE></ENVELOPE> for a real ledger (2026-12-02). Two requests replace it,
# both in the shapes that the bridge controls:
# - the vouchers of the period that touch the ledger: a collection of type
#   "Vouchers : Ledger", child of the ledger, whose name is a variable value;
# - that one ledger, filtered by its exact name, with its balance on the
#   to-date. The opening of the range is the closing less the movement.
_VAR_LEDGER = "BridgeLedgerName"
_LEDGER_VOUCHERS = "BridgeLedgerVouchers"
_ONE_LEDGER = "BridgeOneLedger"
_ONE_LEDGER_FILTER = f"$Name = ##{_VAR_LEDGER}"


def _ledger_var(desc: ET.Element, message: ET.Element, ledger: str) -> None:
    ET.SubElement(desc.find("STATICVARIABLES"), _VAR_LEDGER).text = _value(ledger)
    var = ET.SubElement(message, "VARIABLE", {"NAME": _VAR_LEDGER})
    ET.SubElement(var, "TYPE").text = "String"


def ledger_vouchers(ledger: str, from_date: date, to_date: date, *, company: str) -> bytes:
    """The vouchers of [from_date, to_date] that touch *ledger* (RERECORD R06c)."""
    if to_date < from_date:
        raise ValueError("The range ends before it starts.")
    env, desc = _envelope("Collection", _LEDGER_VOUCHERS)
    _statics(desc, company, from_date, to_date)
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": _LEDGER_VOUCHERS, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = "Vouchers : Ledger"
    ET.SubElement(coll, "CHILDOF").text = f"##{_VAR_LEDGER}"
    ET.SubElement(coll, "FETCH").text = ", ".join((*LIST_FETCH, "Narration"))
    _filtered(message, coll, _LEDGER_VOUCHERS, date_filter(from_date, to_date))
    _ledger_var(desc, message, ledger)
    return _bytes(env)


def one_ledger(ledger: str, from_date: date, to_date: date, *, company: str) -> bytes:
    """One ledger by its exact name, with its balance on *to_date* (RERECORD R06d)."""
    if to_date < from_date:
        raise ValueError("The range ends before it starts.")
    env, desc = _envelope("Collection", _ONE_LEDGER)
    _statics(desc, company, from_date, to_date)
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": _ONE_LEDGER, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = "Ledger"
    ET.SubElement(coll, "FETCH").text = ", ".join(LEDGER_FETCH)
    ET.SubElement(coll, "FILTER").text = "BridgeOneLedgerMatch"
    ET.SubElement(
        message, "SYSTEM", {"TYPE": "Formulae", "NAME": "BridgeOneLedgerMatch"}
    ).text = _ONE_LEDGER_FILTER
    _ledger_var(desc, message, ledger)
    return _bytes(env)


VOUCHER_FETCH = (
    "Date",
    "VoucherTypeName",
    "VoucherNumber",
    "PartyLedgerName",
    "Narration",
    "AllLedgerEntries",
    "AllInventoryEntries",
)

# TLY-4b: the copy also asks for the ledger rows of an item invoice, and the two
# flags that make a voucher move no balance. Only the copy request sends them.
# The live reads keep VOUCHER_FETCH, the shape that a real TallyPrime proved.
# RERECORD.md holds the check of this shape on a real Tally. Until then, a
# voucher whose rows do not sum to zero stops every balance of the copy.
COPY_VOUCHER_EXTRA = (
    "AllInventoryEntries.AccountingAllocations",
    "IsCancelled",
    "IsOptional",
)


def collection(name: str, *, company: str | None) -> bytes:
    """A collection export with its inline TDL definition."""
    spec = COLLECTIONS.get(name)
    if spec is None:
        raise ValueError(f"Unknown collection {name!r}.")
    env, desc = _envelope("Collection", name)
    _statics(desc, company)
    message = ET.SubElement(ET.SubElement(desc, "TDL"), "TDLMESSAGE")
    coll = ET.SubElement(message, "COLLECTION", {"NAME": name, "ISMODIFY": "No"})
    ET.SubElement(coll, "TYPE").text = spec.tally_type
    ET.SubElement(coll, "FETCH").text = ", ".join(spec.fetch)
    return _bytes(env)
