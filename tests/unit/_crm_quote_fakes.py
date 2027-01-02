"""CRX 10g-4 (task 7297): the deal, product and quote routes that the two quote tools of
the CRM agent send, for the hermetic CRM agent tests.

The shapes are the shapes of ``routes/crm/quotes.py``. ``test_crm_quote_tools.py`` holds
the draft of a real ``dry_run`` to the keys of :func:`draft_of` (R8). :func:`quote_answer`
answers each of these calls and :data:`NOT_MINE` for every other call.
"""

from __future__ import annotations

import copy
from typing import Any

from tests.unit._crm_price_fakes import PRODUCT, PRODUCT_ID

NOT_MINE = object()

DEAL_ID = "1d2e3f40-7297-4152-8a63-0a1b2c3d4e5f"
QUOTE_ID = "2e3f4051-7297-4263-9b74-1b2c3d4e5f60"
DEAL: dict[str, Any] = {"id": DEAL_ID, "name": "Asha printers", "currency": "INR",
                        "organization_name": "Asha Traders"}
SEEN = "f" * 64
NO_PARTY = dict.fromkeys(("name", "address", "state_code", "pin", "gstin"), "")


def quote_row(version: int = 1, **more: Any) -> dict[str, Any]:
    return {"id": QUOTE_ID, "deal_id": DEAL_ID, "version": version, "currency": "INR",
            "quote_date": "2027-03-10", "valid_until": None, "state": "priced",
            "subtotal": "3751.50", "item_count": 1, "optional_count": 0,
            "issued_at": None, "replaced_by": None, **more}


def draft_of(body: dict[str, Any], price: str | None = "1250.50",
             amount: str | None = "3751.50") -> dict[str, Any]:
    lines = [{"kind": "item", "product_id": x["product_id"], "sku": PRODUCT["sku"],
              "name": PRODUCT["name"], "hsn_sac": None, "gst_bp": None, "unit": PRODUCT["unit"],
              "qty": x["qty"], "price": price, "discount_bp": 0, "amount": amount,
              "needs_price": price is None, "optional": False} for x in body["lines"]]
    return {"deal": {"id": DEAL_ID, "name": DEAL["name"], "company": "Asha Traders"},
            "currency": body["currency"], "quote_date": body["quote_date"], "valid_until": None,
            "bill_to": dict(NO_PARTY), "ship_to": dict(NO_PARTY),
            "terms": {"payment_terms": "", "delivery_terms": "", "warranty": ""},
            "state": "priced" if price else "needs_price", "subtotal": amount, "lines": lines,
            "seen": SEEN}


def quote_answer(call: dict) -> Any:
    """The answer of one of these routes, or :data:`NOT_MINE`."""
    path, method = call["path"], call["method"]
    body = call.get("json") or {}
    if method == "GET" and path == f"/crm/deals/{DEAL_ID}":
        return copy.deepcopy(DEAL)
    if path == f"/crm/deals/{DEAL_ID}/quotes":
        if method == "GET":
            return {"quotes": [quote_row()]}
        if body.get("dry_run") is True:
            return {"made": None, "draft": draft_of(body)}
        return quote_row(2)
    return NOT_MINE


__all__ = ["DEAL", "DEAL_ID", "NOT_MINE", "PRODUCT_ID", "QUOTE_ID", "SEEN", "draft_of",
           "quote_answer", "quote_row"]
