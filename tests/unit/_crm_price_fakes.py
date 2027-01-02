"""CRX 10f-1 (task 6199): the product and price routes that the four price
tools of the CRM agent send, for the hermetic CRM agent tests.

The shapes are the shapes of ``routes/crm/products.py`` (``product_out`` and
the list page) and ``routes/crm/prices.py`` (``price_out`` and the list of one
product). :func:`price_answer` answers each of these calls and
:data:`NOT_MINE` for every other call, so a test responder can put it in its
chain of shared fakes.

One product, ``PRN-1``, holds two prices: one of the past that is the price of
today, and one that starts later.
"""

from __future__ import annotations

import copy
from typing import Any

#: What :func:`price_answer` gives for a call that is not one of these.
NOT_MINE = object()

PRODUCT_ID = "7a0c1d2e-3f40-4152-8a63-b4c5d6e7f809"
STARTED_ID = "8b1d2e3f-4051-4263-9b74-c5d6e7f8091a"
LATER_ID = "9c2e3f40-5162-4374-ac85-d6e7f8091a2b"
TODAY = "2027-03-10"

PRODUCT: dict[str, Any] = {"id": PRODUCT_ID, "sku": "PRN-1", "name": "3D printer",
                           "hsn_sac": None, "gst_rate": "18", "unit": "NOS",
                           "updated_at": "2027-03-01T10:00:00+00:00"}

PRICES: list[dict[str, Any]] = [
    {"id": LATER_ID, "product_id": PRODUCT_ID, "amount": "1300.00", "currency": "INR",
     "valid_from": "2027-04-01", "valid_to": None, "started": False, "current": False,
     "updated_at": "2027-03-01T10:00:00+00:00"},
    {"id": STARTED_ID, "product_id": PRODUCT_ID, "amount": "1250.50", "currency": "INR",
     "valid_from": "2027-03-01", "valid_to": None, "started": True, "current": True,
     "updated_at": "2027-02-20T10:00:00+00:00"},
]


def price_answer(call: dict) -> Any:
    """The answer of one of these routes, or :data:`NOT_MINE`."""
    path, method = call["path"], call["method"]
    body = call.get("json") or {}
    params = call.get("params") or {}
    if method == "GET" and path == "/crm/products":
        q = str(params.get("q") or "").casefold()
        rows = [copy.deepcopy(PRODUCT)] if q in PRODUCT["sku"].casefold() else []
        return {"products": rows, "total": len(rows), "total_at_least": None,
                "offset": int(params.get("offset") or 0), "limit": int(params.get("limit") or 50)}
    if method == "PATCH" and path == f"/crm/products/{PRODUCT_ID}":
        return {**copy.deepcopy(PRODUCT), **body, "updated_at": "2027-03-10T10:00:00+00:00"}
    if method == "GET" and path == "/crm/prices":
        return {"prices": copy.deepcopy(PRICES), "today": TODAY}
    if method == "POST" and path == "/crm/prices":
        return {"id": "0d3f4051-6273-4485-bd96-e7f8091a2b3c", "product_id": PRODUCT_ID,
                "amount": body.get("amount"), "currency": body.get("currency"),
                "valid_from": body.get("valid_from") or TODAY, "valid_to": body.get("valid_to"),
                "started": not body.get("valid_from"), "current": not body.get("valid_from"),
                "updated_at": "2027-03-10T10:00:00+00:00"}
    if method == "PATCH" and path == f"/crm/prices/{LATER_ID}":
        return {**copy.deepcopy(PRICES[0]), **{k: v for k, v in body.items() if k != "updated_at"},
                "updated_at": "2027-03-10T10:00:00+00:00"}
    return NOT_MINE
