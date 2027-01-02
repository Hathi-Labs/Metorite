"""CRM · one quote as the source of its PDF (CRX 10g-3, task 7296). Pure: no session.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. ``quotes.py`` calls it, and the
page itself is the format ``quote`` of ``gateway/pdf_render.py``.

**It works out no money.** Each price and each sum is a text of ``quotes.quote_out``, so
of ``quote_money.py``. :func:`_grouped` only puts the commas in that text.

**The tax.** With a sum in ``quote["tax"]`` (10g-6c), the page prints each tax and the total,
each one a text of ``quotes.quote_out``. Else it says :data:`TAX_LINE` and no reason, because a
customer reads it. With GST on (OI-6b-4), it prints the address and the GSTIN that sell, and
the place of supply. ⚠️ Never read the ``gst_rate`` of a product here.

**The optional lines** (10j-1). They go in ``options``, a second table after the totals, with
:data:`OPTIONS_TITLE` and :data:`OPTIONS_NOTE` over it. Their numbers go on from the first
table, so a customer can name one. With none, the source has no such key.

**The columns.** ``details["format"]`` turns HSN/SAC, the unit and the discount off
(OI-6b-1). A column that is off has no head and no value in the source. ⚠️ The discount
prints while one line has a discount, because the amounts would not add up without it.

**The pictures.** *pictures* holds the bytes of the picture of a product, by its id
(OI-6b-5b). ``quotes.py`` reads them only while the column is on. With none, the page has
no such column.

**The layout.** ``details["format"]["layout"]`` is one of three (OI-6b-2). It changes sizes
and room only, so each one prints the same words.

**The seller.** *details* is ``document_details.printable_details``. The text has the
bank account of the company, so no log line and no JSON answer holds it.

Fence: ``tests/unit/test_crm_quote_document.py`` and ``test_crm_quote_pdf_r8.py`` (R8).
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from acb_skills.hidden_text import strip_hidden
from gateway import pdf_render
from gateway.document_details import CHARGE_GST, HIDE
from gateway.places_data import STATE_NAME
from gateway.routes.crm import quote_tax

TAX_LINE = "Tax as applicable"
OPTIONS_TITLE = "Optional items"
OPTIONS_NOTE = "These items are not in the sum above. Their amounts are before tax."
#: The most characters of the buyer or the deal in the name of the file.
_NAME_CHARS = 60
#: What Windows refuses in a file name. ``pdf_filename`` removes the rest.
_NAME_BAD = re.compile(r"[<>:*?|\s\x80-\x9f]+")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _day(raw: str | None) -> str:
    """``2027-03-10`` as ``10 Mar 2027``, as the screen shows it."""
    if not raw:
        return ""
    day = date.fromisoformat(raw)
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def _grouped(amount: str) -> str:
    """A decimal text with commas: ``12,34,567.50``. Each currency gets the groups of
    ``en-IN``, as ``money`` of the screen does. Fence: ``crm_quote_money_cases.json``."""
    whole, dot, rest = amount.partition(".")
    head, tail = whole[:-3], whole[-3:]
    parts = [head[max(0, end - 2):end] for end in range(len(head), 0, -2)]
    return ",".join([*reversed(parts), tail]) + dot + rest


def _percent(bp: int) -> str:
    """750 as ``7.5%``. No discount is a dash."""
    if not bp:
        return "-"
    whole, rest = divmod(bp, 100)
    return (f"{whole}.{rest:02d}".rstrip("0") if rest else str(whole)) + "%"


def _lines(*parts: tuple[str, str]) -> str:
    """``label value`` on its own line for each value that is there."""
    return "\n".join(f"{label}{value}" for label, value in parts if value)


def _party(title: str, party: Mapping[str, str]) -> dict[str, str] | None:
    """An address of the quote, or None when each field is empty."""
    if not any(party.values()):
        return None
    place = " ".join(x for x in (STATE_NAME.get(party["state_code"], ""), party["pin"]) if x)
    return {"title": title, "name": party["name"], "text": _lines(
        ("", party["address"]), ("", place), ("GSTIN ", party["gstin"]))}


def _selling(details: Mapping[str, Any]) -> tuple[str, str]:
    """The address and the GSTIN that sell. Two places of one state share a GSTIN. Then it
    is the first one with an address: the company, or the premises in the order of the
    form. ⚠️ ``sellersOf`` of ``documentDetails.ts`` names the same place to the admin.
    ``printable_details`` refuses a seller with no such place."""
    company, tax = details["company"], details["tax"]
    places = [(company["registered_address"], company["gstin"])]
    if tax["mode"] != CHARGE_GST:
        return places[0]
    for one in details["premises"]:
        state = STATE_NAME.get(one["state"], "")
        said = state.casefold() in one["address"].casefold()
        places.append((one["address"] if said or not one["address"]
                       else f"{one['address']}\n{state}", one["gstin"]))
    return next(x for x in places if x[0] and x[1] == tax["seller_gstin"])


def _supply(quote: Mapping[str, Any], details: Mapping[str, Any]) -> str:
    """The name of the state of supply (``quote_tax.place_of_supply``), or "" when the
    quote does not settle it. Beside a tax sum it is the place of that sum."""
    if (tax := _tax(quote)) is not None:
        return STATE_NAME[tax["place_state"]]
    if details["tax"]["mode"] != CHARGE_GST:
        return ""
    codes = [x["hsn_sac"] for x in quote["lines"] if x["kind"] == "item" and not x["optional"]]
    place = quote_tax.place_of_supply(quote["bill_to"], quote["ship_to"], codes)
    return STATE_NAME.get(place or "", "")


def _tax(quote: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The tax of a quote that has a sum."""
    tax = quote.get("tax")
    return tax if tax and tax["reason"] is None else None


def _totals(quote: Mapping[str, Any]) -> list[dict[str, str]]:
    """The rows under the table. ``strong`` marks the one that the customer pays."""
    currency, tax = quote["currency"], _tax(quote)
    first = {"label": f"Subtotal ({currency})", "value": _grouped(quote["subtotal"])}
    if tax is None:
        return [{**first, "strong": "yes"}, {"label": TAX_LINE, "value": "", "strong": ""}]
    return [{**first, "strong": ""},
            *({"label": f"{x['name']} {x['rate']}% on {_grouped(x['value'])}",
               "value": _grouped(x["amount"]), "strong": ""} for x in tax["rows"]),
            {"label": f"Total ({currency})", "value": _grouped(tax["total"]), "strong": "yes"}]


def _seller(details: Mapping[str, Any]) -> dict[str, str]:
    company, (address, gstin) = details["company"], _selling(details)
    trade = company["trade_name"]
    return {"name": company["legal_name"], "text": _lines(
        ("", trade if trade != company["legal_name"] else ""),
        ("", address),
        ("GSTIN ", gstin), ("PAN ", company["pan"]),
        ("Phone ", company["phone"]), ("Email ", company["email"]), ("", company["website"]))}


def _blocks(quote: Mapping[str, Any], details: Mapping[str, Any]) -> list[dict[str, str]]:
    """The words under the sums. The own words of the quote come before those of the company
    (10j-3). The bank is of the company only."""
    pay, usual, own = details["payment"], details["defaults"], quote["terms"]
    said = (
        ("Payment terms", own["payment_terms"] or pay["payment_terms"]),
        ("Delivery terms", own["delivery_terms"] or usual["delivery_terms"]),
        ("Warranty", own["warranty"] or usual["warranty"]),
        ("Bank details", _lines(
            ("Bank: ", pay["bank_name"]), ("Account number: ", pay["account_number"]),
            ("IFSC: ", pay["ifsc"]), ("UPI ID: ", pay["upi"]))),
    )
    return [{"title": title, "text": text} for title, text in said if text]


def _hidden(quote: Mapping[str, Any], details: Mapping[str, Any],
            pictures: Mapping[str, bytes]) -> frozenset[str]:
    """The columns that the page leaves out."""
    off = {key for key, said in details["format"].items() if said == HIDE}
    if not pictures:
        off.add("picture")
    if any(x["kind"] == "item" and x["discount_bp"] for x in quote["lines"]):
        off.discard("discount")
    return frozenset(off)


def _two_tables(lines: Sequence[Mapping[str, Any]]) -> tuple[list[Any], list[Any]]:
    """The lines that count, and the optional ones. A section whose products are all optional
    goes with them, and its notes too: a heading over nothing says nothing. It stands after
    the optional lines of the other sections, so no product reads as part of it. The screen has
    the same rule (``printed`` in ``lib/quotes.ts``)."""
    groups: list[list[Any]] = [[]]
    for x in lines:
        if x["kind"] == "section":
            groups.append([])
        groups[-1].append(x)
    counted: list[Any] = []
    loose: list[Any] = []
    whole: list[Any] = []
    for group in groups:
        items = [x for x in group if x["kind"] == "item"]
        if group and group[0]["kind"] == "section" and items and all(x["optional"] for x in items):
            whole += group
            continue
        for x in group:
            (loose if x["kind"] == "item" and x["optional"] else counted).append(x)
    return counted, loose + whole


def quote_layout(quote: Mapping[str, Any], details: Mapping[str, Any],
                 logo: bytes | None, pictures: Mapping[str, bytes] | None = None) -> dict[str, Any]:
    """The layout of *quote*, an answer of ``quotes.quote_out`` whose state is ``priced``, with a
    price on each line: an optional line with no price does not change the state."""
    products = {x["product_id"] for x in quote["lines"] if x["kind"] == "item"}
    pictures = {key: data for key, data in (pictures or {}).items() if key in products}
    currency, off = quote["currency"], _hidden(quote, details, pictures)
    if "picture" in off:
        pictures = {}

    def shown(row: dict[str, str]) -> dict[str, str]:
        return {key: text for key, text in row.items() if key not in off}

    # The numbers go on from the first table to the second one.
    numbers = itertools.count(1)

    def line(x: Mapping[str, Any]) -> dict[str, str]:
        if x["kind"] != "item":
            return {"kind": x["kind"], "text": x["text"]}
        return shown({
            "kind": "item", "no": str(next(numbers)),
            "picture": x["product_id"] if x["product_id"] in pictures else "", "name": x["name"] or "",
            "hsn_sac": x["hsn_sac"] or "", "qty": _grouped(x["qty"]),
            "unit": x["unit"] or "", "price": _grouped(x["price"]),
            "discount": _percent(x["discount_bp"]), "amount": _grouped(x["amount"])})

    counted, optional = _two_tables(quote["lines"])
    lines = [line(x) for x in counted]
    options = [line(x) for x in optional]
    parties = (_party("Invoice address", quote["bill_to"]),
               _party("Delivery address", quote["ship_to"]))
    number = f" {quote['number']}" if quote["number"] else ""
    facts = (("Quote number", quote["number"] or ""), ("Date", _day(quote["quote_date"])), ("Valid until", _day(quote["valid_until"])),
             ("Version", str(quote["version"])),
             ("Place of supply", _supply(quote, details)))
    return {
        "look": details["format"]["layout"],
        "title": "Quotation",
        "running": f"Quotation{number}, version {quote['version']}",
        "logo": logo,
        "pictures": pictures,
        "seller": _seller(details),
        "facts": [{"label": k, "value": v} for k, v in facts if v],
        "parties": [p for p in parties if p],
        "heads": shown({"no": "No.", "picture": "Picture", "name": "Product", "hsn_sac": "HSN/SAC", "qty": "Quantity",
                  "unit": "Unit", "price": f"Price ({currency})", "discount": "Discount",
                  "amount": f"Amount ({currency})"}),
        "lines": lines,
        "totals": _totals(quote),
        "blocks": _blocks(quote, details),
        **({"options": {"title": OPTIONS_TITLE, "note": OPTIONS_NOTE, "lines": options}}
           if options else {}),
    }


def file_name(quote: Mapping[str, Any], deal_name: str | None) -> str:
    """``Quote KM-0142 Asha Traders version 2 DRAFT.pdf``: the number, and the buyer or the
    deal with no buyer. A "/" of the number is a "-", because no file name holds one."""
    who = strip_hidden(str(quote["bill_to"]["name"] or deal_name or ""))
    who = _NAME_BAD.sub(" ", who).strip()[:_NAME_CHARS].strip()
    said = " ".join(x for x in ("Quote", (quote["number"] or "").replace("/", "-"), who, f"version {quote['version']} DRAFT") if x)
    return pdf_render.pdf_filename(f"{said}.pdf")


__all__ = ["OPTIONS_NOTE", "OPTIONS_TITLE", "TAX_LINE", "file_name", "quote_layout"]
