"""Read the records out of a parsed Tally answer.

Each reader here matches one request of ``reader.recording``. The shapes come
from SYNTHETIC answers until the README's recordings land. A recorded answer
that differs wins, and this module changes to match it.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date

from tally_bridge.reader.parse import TallyAnswerError
from tally_bridge.reader.values import Amount, from_tally_date, parse_amount


@dataclass(frozen=True)
class Ledger:
    name: str
    group: str
    opening: Amount
    closing: Amount
    # False when Tally sent CLOSINGBALANCE empty. R03 (2026-12-02, no period
    # in the request) sent it empty for 3,390 of 4,012 ledgers, so an empty
    # text is "not given", never a proven zero (TLR-6).
    closing_given: bool = True
    # False when Tally sent OPENINGBALANCE empty, or an old copy file holds no
    # opening. The copy then gives no closing for the ledger (TLY-4b).
    opening_given: bool = True


def _text(el: ET.Element, tag: str) -> str:
    child = el.find(tag)
    return (child.text or "").strip() if child is not None else ""


def _name(el: ET.Element) -> str:
    return _text(el, "NAME") or (el.get("NAME") or "").strip()


def object_count(root: ET.Element, tag: str) -> int | None:
    """The count of *tag* objects that ``CMPINFO`` gives, or None.

    Recorded R13 (2026-12-02) came back with an empty collection, while its
    ``CMPINFO`` said ``<VOUCHER>342</VOUCHER>``. The local copy reads this
    count to tell an empty book from a request that read nothing.
    """
    for info in root.iter("CMPINFO"):
        el = info.find(tag)
        if el is not None:
            try:
                return int((el.text or "").strip())
            except ValueError:
                return None
    return None


def _objects(root: ET.Element, tag: str) -> list[ET.Element]:
    """Every *tag* element, except the counts in ``CMPINFO``.

    A collection answer opens with ``DESC/CMPINFO``, which holds one count
    for each object kind: ``<COMPANY>61</COMPANY>``, ``<VOUCHER>342</VOUCHER>``.
    Those are numbers, not objects (recorded R02 and R13, 2026-12-02).
    """
    counts = {id(el) for info in root.iter("CMPINFO") for el in info.iter()}
    return [el for el in root.iter(tag) if id(el) not in counts]


@dataclass(frozen=True)
class Company:
    name: str
    books_from: date | None


def companies(root: ET.Element) -> list[Company]:
    """The open companies with BOOKSFROM, from ``BridgeCompanies`` (R02).

    Recorded R02 (2026-12-02): ``<BOOKSFROM TYPE="Date">20260401</BOOKSFROM>``.
    The ``CMPINFO`` count ``<COMPANY>61</COMPANY>`` is not a company.
    """
    counts = {id(el) for info in root.iter("CMPINFO") for el in info.iter()}
    out = []
    for el in root.iter("COMPANY"):
        if id(el) in counts:
            continue
        name = _name(el)
        if not name:
            continue
        try:
            start = from_tally_date(_text(el, "BOOKSFROM"))
        except ValueError:
            start = None
        out.append(Company(name, start))
    return out


def voucher_types(root: ET.Element) -> dict[str, str]:
    """``{voucher type name: parent name}``, from ``BridgeVoucherTypes``."""
    out: dict[str, str] = {}
    for el in _objects(root, "VOUCHERTYPE"):
        name = _name(el)
        if name:
            out[name] = _text(el, "PARENT")
    return out


def types_under(types: dict[str, str], asked: str) -> set[str]:
    """The casefolded names of *asked* and of every type under it, at any
    depth. A loop in the parents ends the walk."""
    want = asked.casefold()
    parents = {k.casefold(): v.casefold() for k, v in types.items()}
    found = {want}
    for name in parents:
        seen: set[str] = set()
        at = name
        while at and at not in seen:
            if at == want:
                found.add(name)
                break
            seen.add(at)
            at = parents.get(at, "")
    return found


def company_names(root: ET.Element) -> list[str]:
    """The open companies, from the answer to ``BridgeCompanies`` (R02)."""
    names = [_name(el) for el in _objects(root, "COMPANY")]
    return [n for n in names if n]


def ledgers(root: ET.Element) -> list[Ledger]:
    """The ledgers, from the answer to ``BridgeLedgers`` (R03)."""
    out = []
    for el in _objects(root, "LEDGER"):
        name = _name(el)
        if not name:
            continue
        try:
            opening = parse_amount(_text(el, "OPENINGBALANCE"))
            closing = parse_amount(_text(el, "CLOSINGBALANCE"))
        except ValueError as exc:
            raise TallyAnswerError(f"A balance of ledger {name!r} is not an amount.") from exc
        given = bool(_text(el, "CLOSINGBALANCE"))
        out.append(
            Ledger(
                name,
                _text(el, "PARENT"),
                opening,
                closing,
                given,
                bool(_text(el, "OPENINGBALANCE")),
            )
        )
    return out


# --- Reports (R04 to R11) ---------------------------------------------------------
#
# A report export is a flat run of sibling elements, not one element per row.
# For example the trial balance repeats DSPACCNAME, DSPACCINFO, DSPACCNAME,
# DSPACCINFO. The readers below walk the children in order and start a new row
# at each row's first tag. These shapes are the common Tally export shapes.
# They are SYNTHETIC until the README's recordings prove them.


def _amount(el: ET.Element | None, path: str) -> Amount:
    text = ""
    if el is not None:
        found = el.find(path)
        text = (found.text or "").strip() if found is not None else ""
    try:
        return parse_amount(text)
    except ValueError as exc:
        raise TallyAnswerError(f"{path} is not an amount.") from exc


def _date(text: str) -> date | None:
    if not text.strip():
        return None
    try:
        return from_tally_date(text)
    except ValueError as exc:
        raise TallyAnswerError(f"{text!r} is not a Tally date.") from exc


def _deep_text(el: ET.Element, path: str) -> str:
    found = el.find(path)
    return (found.text or "").strip() if found is not None else ""


@dataclass(frozen=True)
class GroupTotal:
    name: str
    debit: Amount
    credit: Amount


def trial_balance(root: ET.Element) -> list[GroupTotal]:
    """Pairs of DSPACCNAME and DSPACCINFO (R04)."""
    out: list[GroupTotal] = []
    name: str | None = None
    for el in root:
        if el.tag == "DSPACCNAME":
            name = _deep_text(el, "DSPDISPNAME")
        elif el.tag == "DSPACCINFO" and name:
            out.append(
                GroupTotal(
                    name,
                    _amount(el, "DSPCLDRAMT/DSPCLDRAMTA"),
                    _amount(el, "DSPCLCRAMT/DSPCLCRAMTA"),
                )
            )
            name = None
    return out


@dataclass(frozen=True)
class Line:
    name: str
    amount: Amount
    # A detail row is a part of the group row above it, such as "Opening
    # Stock" under "Cost of Sales". Its amount is already in that group, so
    # the net counts group rows only.
    detail: bool = False


# The name tag and the amount tag of one row, with the amount's sub-amount tag.
# Recorded R05 (2026-12-02): DSPACCNAME, then PLAMT with PLSUBAMT and BSMAINAMT.
# The balance sheet shape BSNAME, BSAMT with BSSUBAMT stays readable too.
_PL_ROWS = {"DSPACCNAME": ("PLAMT", "PLSUBAMT"), "BSNAME": ("BSAMT", "BSSUBAMT")}


def profit_and_loss(root: ET.Element) -> list[Line]:
    """Pairs of a name and an amount (R05).

    A row with a main amount, or with no amount, is a group row. A row with
    only a sub-amount is a detail row of the group row above it.
    """
    out: list[Line] = []
    name: str | None = None
    want: tuple[str, str] | None = None
    for el in root:
        if el.tag in _PL_ROWS:
            path = "DSPDISPNAME" if el.tag == "DSPACCNAME" else "DSPACCNAME/DSPDISPNAME"
            name, want = _deep_text(el, path), _PL_ROWS[el.tag]
        elif want and el.tag == want[0] and name:
            main_text = _deep_text(el, "BSMAINAMT")
            sub_text = _deep_text(el, want[1])
            if not main_text and sub_text:
                out.append(Line(name, _parse(sub_text, want[1]), detail=True))
            else:
                out.append(Line(name, _parse(main_text, "BSMAINAMT")))
            name = want = None
    return out


@dataclass(frozen=True)
class StatementRow:
    on: date | None
    voucher_type: str
    number: str
    ledger: str
    narration: str
    debit: Amount
    credit: Amount


_ROW_FIELDS = {
    "DSPVCHTYPE": "voucher_type",
    "DSPVCHNUMBER": "number",
    "DSPEXPLVCHNUMBER": "number",
    "DSPVCHLEDACCOUNT": "ledger",
    "DSPVCHNARR": "narration",
}


def ledger_statement(root: ET.Element) -> list[StatementRow]:
    """A run of DSPVCHDATE, DSPVCHLEDACCOUNT, DSPVCHTYPE, ... per row (R06)."""
    rows: list[dict] = []
    for el in root:
        text = (el.text or "").strip()
        if el.tag == "DSPVCHDATE":
            rows.append({"on": _date(text)})
        elif not rows:
            continue
        elif el.tag in _ROW_FIELDS:
            rows[-1].setdefault(_ROW_FIELDS[el.tag], text)
        elif el.tag in ("DSPVCHDRAMT", "DSPVCHCRAMT"):
            rows[-1][el.tag] = _parse(text, el.tag)
    return [
        StatementRow(
            r["on"],
            r.get("voucher_type", ""),
            r.get("number", ""),
            r.get("ledger", ""),
            r.get("narration", ""),
            r.get("DSPVCHDRAMT", parse_amount("")),
            r.get("DSPVCHCRAMT", parse_amount("")),
        )
        for r in rows
    ]


def _parse(text: str, what: str) -> Amount:
    try:
        return parse_amount(text)
    except ValueError as exc:
        raise TallyAnswerError(f"{what} is not an amount.") from exc


@dataclass(frozen=True)
class Bill:
    on: date | None
    ref: str
    party: str
    amount: Amount
    due: date | None
    # Days past the due date on the report date, as Tally counts them
    # (BILLOVERDUE). None when the answer does not carry it.
    overdue_days: int | None = None


def _soft_date(text: str) -> date | None:
    """A date, or None when the text is not a date form the bridge knows.

    One bill with an odd date must not fail the whole report. The recorded
    R07 and R08 (2026-12-02) hold a date text that the scrub replaced, so the
    real form of BILLDATE is still to prove (RERECORD.md).
    """
    try:
        return _date(text)
    except TallyAnswerError:
        return None


def _days(text: str) -> int | None:
    try:
        return int(text.strip())
    except ValueError:
        return None


def bills(root: ET.Element) -> list[Bill]:
    """A run of BILLFIXED, BILLCL, BILLDUE, BILLOVERDUE per bill (R07 and R08)."""
    out: list[dict] = []
    for el in root:
        if el.tag == "BILLFIXED":
            out.append(
                {
                    "on": _soft_date(_deep_text(el, "BILLDATE")),
                    "ref": _deep_text(el, "BILLREF"),
                    "party": _deep_text(el, "BILLPARTY"),
                }
            )
        elif out and el.tag == "BILLCL":
            out[-1]["amount"] = _parse((el.text or "").strip(), "BILLCL")
        elif out and el.tag == "BILLDUE":
            out[-1]["due"] = _soft_date(el.text or "")
        elif out and el.tag == "BILLOVERDUE":
            out[-1]["overdue"] = _days(el.text or "")
    return [
        Bill(
            b["on"],
            b["ref"],
            b["party"],
            b.get("amount", parse_amount("")),
            b.get("due"),
            b.get("overdue"),
        )
        for b in out
    ]


@dataclass(frozen=True)
class Entry:
    ledger: str
    amount: Amount


@dataclass(frozen=True)
class StockEntry:
    item: str
    quantity: str
    rate: str
    amount: Amount


@dataclass(frozen=True)
class Voucher:
    guid: str
    on: date | None
    voucher_type: str
    number: str
    party: str
    narration: str
    entries: list[Entry]
    stock: list[StockEntry]
    # Tally's change number of the voucher. The local copy (TLY-4) copies only
    # the vouchers whose AlterID is above the last one it holds. 0 when the
    # answer does not carry it.
    alter_id: int = 0
    # A cancelled or an optional voucher moves no balance in TallyPrime (TLY-4b).
    cancelled: bool = False
    optional: bool = False

    @property
    def amount(self) -> Amount:
        """The party's entry, or the largest entry when no party is named."""
        for e in self.entries:
            if self.party and e.ledger == self.party:
                return e.amount
        return max(
            (e.amount for e in self.entries), key=lambda a: a.value, default=parse_amount("")
        )


def _voucher(el: ET.Element) -> Voucher:
    entries = [
        Entry(_deep_text(e, "LEDGERNAME"), _parse(_deep_text(e, "AMOUNT"), "AMOUNT"))
        for tag in ("ALLLEDGERENTRIES.LIST", "LEDGERENTRIES.LIST")
        for e in el.findall(tag)
    ]
    # An item invoice keeps its sales or purchase ledger rows inside the
    # inventory rows (ACCOUNTINGALLOCATIONS.LIST). Without them the voucher
    # does not sum to zero (TLY-4b).
    entries += [
        Entry(name, _parse(_deep_text(a, "AMOUNT"), "AMOUNT"))
        for tag in ("ALLINVENTORYENTRIES.LIST", "INVENTORYENTRIES.LIST")
        for inv in el.findall(tag)
        for a in inv.findall("ACCOUNTINGALLOCATIONS.LIST")
        if (name := _deep_text(a, "LEDGERNAME"))
    ]
    stock = [
        StockEntry(
            _deep_text(e, "STOCKITEMNAME"),
            _deep_text(e, "BILLEDQTY") or _deep_text(e, "ACTUALQTY"),
            _deep_text(e, "RATE"),
            _parse(_deep_text(e, "AMOUNT"), "AMOUNT"),
        )
        for tag in ("ALLINVENTORYENTRIES.LIST", "INVENTORYENTRIES.LIST")
        for e in el.findall(tag)
    ]
    return Voucher(
        _deep_text(el, "GUID"),
        _date(_deep_text(el, "DATE")),
        _deep_text(el, "VOUCHERTYPENAME") or (el.get("VCHTYPE") or ""),
        _deep_text(el, "VOUCHERNUMBER"),
        _deep_text(el, "PARTYLEDGERNAME"),
        _deep_text(el, "NARRATION"),
        entries,
        stock,
        _alter_id(_deep_text(el, "ALTERID")),
        _deep_text(el, "ISCANCELLED").lower() == "yes",
        _deep_text(el, "ISOPTIONAL").lower() == "yes",
    )


def _alter_id(text: str) -> int:
    try:
        return max(0, int(text.strip()))
    except ValueError:
        return 0


def vouchers(root: ET.Element) -> list[Voucher]:
    """Every VOUCHER element (R09 and R11)."""
    return [_voucher(el) for el in _objects(root, "VOUCHER")]


@dataclass(frozen=True)
class StockLine:
    item: str
    quantity: str
    unit: str
    rate: str
    value: Amount


def _qty(text: str) -> tuple[str, str]:
    parts = text.strip().split(None, 1)
    if not parts:
        return "", ""
    return parts[0], parts[1] if len(parts) > 1 else ""


def stock_summary(root: ET.Element) -> list[StockLine]:
    """Pairs of DSPACCNAME and DSPSTKINFO (R10)."""
    out: list[StockLine] = []
    name: str | None = None
    for el in root:
        if el.tag == "DSPACCNAME":
            name = _deep_text(el, "DSPDISPNAME")
        elif el.tag == "DSPSTKINFO" and name:
            qty, unit = _qty(_deep_text(el, "DSPSTKCL/DSPCLQTY"))
            rate = _deep_text(el, "DSPSTKCL/DSPCLRATE").split("/", 1)[0].strip()
            out.append(StockLine(name, qty, unit, rate, _amount(el, "DSPSTKCL/DSPCLAMTA")))
            name = None
    return out
