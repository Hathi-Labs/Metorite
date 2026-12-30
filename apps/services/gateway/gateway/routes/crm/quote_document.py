"""CRM · one quote as the source of its PDF (CRX 10g-3, task 7296). Pure: no session.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. ``quotes.py`` calls it, and the
page itself is the format ``quote`` of ``gateway/pdf_render.py``.

**It works out no money.** Each price and each sum is a text of ``quotes.quote_out``, so
of ``quote_money.py``. :func:`_grouped` only puts the commas in that text.

**The tax.** No tax settings exist (OI-6b), so the page says :data:`TAX_LINE` and shows
no tax sum. ⚠️ Never read the ``gst_rate`` of a product here.

**The seller.** *details* is ``document_details.printable_details``. The text has the
bank account of the company, so no log line and no JSON answer holds it.

Fence: ``tests/unit/test_crm_quote_document.py`` and ``test_crm_quote_pdf_r8.py`` (R8).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from acb_skills.hidden_text import strip_hidden
from gateway import pdf_render
from gateway.places_data import STATE_NAME

TAX_LINE = "Tax as applicable"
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


def _grouped(amount: str, currency: str) -> str:
    """A decimal text with commas: ``12,34,567.50`` in rupees, else ``1,234,567.50``."""
    whole, dot, rest = amount.partition(".")
    size = 2 if currency == "INR" else 3
    head, tail = whole[:-3], whole[-3:]
    parts = [head[max(0, end - size):end] for end in range(len(head), 0, -size)]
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


def _seller(company: Mapping[str, str]) -> dict[str, str]:
    trade = company["trade_name"]
    return {"name": company["legal_name"], "text": _lines(
        ("", trade if trade != company["legal_name"] else ""),
        ("", company["registered_address"]),
        ("GSTIN ", company["gstin"]), ("PAN ", company["pan"]),
        ("Phone ", company["phone"]), ("Email ", company["email"]), ("", company["website"]))}


def _blocks(details: Mapping[str, Any]) -> list[dict[str, str]]:
    pay, usual = details["payment"], details["defaults"]
    said = (
        ("Payment terms", pay["payment_terms"]),
        ("Delivery terms", usual["delivery_terms"]),
        ("Warranty", usual["warranty"]),
        ("Bank details", _lines(
            ("Bank: ", pay["bank_name"]), ("Account number: ", pay["account_number"]),
            ("IFSC: ", pay["ifsc"]), ("UPI ID: ", pay["upi"]))),
    )
    return [{"title": title, "text": text} for title, text in said if text]


def quote_layout(quote: Mapping[str, Any], details: Mapping[str, Any],
                 logo: bytes | None) -> dict[str, Any]:
    """The layout of *quote*, an answer of ``quotes.quote_out`` whose state is ``priced``."""
    currency = quote["currency"]
    lines: list[dict[str, str]] = []
    number = 0
    for x in quote["lines"]:
        if x["kind"] != "item":
            lines.append({"kind": x["kind"], "text": x["text"]})
            continue
        number += 1
        lines.append({
            "kind": "item", "no": str(number), "name": x["name"] or "",
            "hsn_sac": x["hsn_sac"] or "", "qty": _grouped(x["qty"], currency),
            "unit": x["unit"] or "", "price": _grouped(x["price"], currency),
            "discount": _percent(x["discount_bp"]), "amount": _grouped(x["amount"], currency)})
    parties = (_party("Invoice address", quote["bill_to"]),
               _party("Delivery address", quote["ship_to"]))
    facts = (("Date", _day(quote["quote_date"])), ("Valid until", _day(quote["valid_until"])),
             ("Version", str(quote["version"])))
    return {
        "title": "Quotation",
        "running": f"Quotation, version {quote['version']}",
        "logo": logo,
        "seller": _seller(details["company"]),
        "facts": [{"label": k, "value": v} for k, v in facts if v],
        "parties": [p for p in parties if p],
        "heads": {"no": "No.", "name": "Product", "hsn_sac": "HSN/SAC", "qty": "Quantity",
                  "unit": "Unit", "price": f"Price ({currency})", "discount": "Discount",
                  "amount": f"Amount ({currency})"},
        "lines": lines,
        "totals": [{"label": f"Subtotal ({currency})",
                    "value": _grouped(quote["subtotal"], currency)},
                   {"label": TAX_LINE, "value": ""}],
        "blocks": _blocks(details),
    }


def file_name(quote: Mapping[str, Any], deal_name: str | None) -> str:
    """``Quote Asha Traders version 2 DRAFT.pdf``: the buyer, or the deal with no buyer."""
    who = strip_hidden(str(quote["bill_to"]["name"] or deal_name or ""))
    who = _NAME_BAD.sub(" ", who).strip()[:_NAME_CHARS].strip()
    said = " ".join(x for x in ("Quote", who, f"version {quote['version']} DRAFT") if x)
    return pdf_render.pdf_filename(f"{said}.pdf")


__all__ = ["TAX_LINE", "file_name", "quote_layout"]
