"""CRM · the prices of the catalog products (CRX 10f-1, task 6199).

Spec: ``project-docs/specs/crm_complete.md`` 10f, ``building_blocks.md`` D205.7
(one source of price) and FO-30 of ``front_office_apps.md``.

    GET   /crm/prices?product=<id>   each price of one product, the newest start first
    POST  /crm/prices                one new price
    PATCH /crm/prices/{price_id}     change a price that has not started
    POST  /crm/prices/import         the bytes of an Excel or CSV price list

**The price is a Studio object** of the system package ``crm``
(``acb_common.app_manifests.crm_objects.PRICE_OBJECT``), as the product is. Each
handler calls ``packages_store.ensure_system_package`` and then the object store,
with a ``Viewer`` of the session. The object has no cost field and no
``access`` list, so each member who passes the gates reads each price. The cost
is 10f-2: it waits for the role map of C8b.

**The gates.** The routes are on the CRM router, so the kill switch (404),
``feature:crm`` (403) and the access rule of ``access.py`` (403) run first. Then
``flags.require_crm_products`` and ``flags.require_crm_prices`` run, and an org
outside ``CRM_PRODUCTS_ORGS`` or ``CRM_PRICES_ORGS`` gets 404. They run before
FastAPI checks a query value, and each body is read in the handler, so a dark
org gets 404 also for a bad request.

**The rule of the past (the start-day rule).** A price has started when its
start day is today or earlier, in UTC. A started price is never written:

* A new price starts today or later. A start day in the past is 422
  ``price_in_past``, because a price of a past day would change what that
  day cost.
* A change of a started price is 409 ``price_started``, with no write. The
  member adds a new price from today or a later day in its place. The new
  price wins from its start day, because the price of a day is the price with
  the latest start day on or before that day (:func:`current_ids`).
* A change of a price that has not started keeps each rule of a new price.

**Mirror mode.** Zoho owns the products of a Mirror org, and so their prices.
Each write calls ``core.assert_writable`` with ``core.CATALOG_PRICE`` and
``creating=True``, so a Mirror org gets 409 ``mirror_mode_create`` with no row,
for a new price, a change and an import. The read works in each mode.

**The import.** ``gateway.table_file`` reads the file, and the cell rules of
``import_plan`` read each number and each date, as the import of 6a does. So
the gateway keeps one reader of a table file. A price list is all or nothing:
one bad row refuses the whole file, with the row and the reason, and writes
nothing.

**Tenancy (R5).** The org is the bound session of the request, and the member
is ``user.email``. No body key, query or cell names either. Each statement runs
in the one ``tenant_session``, so RLS binds it.

Fences: ``tests/unit/test_crm_product_owner.py`` and
``tests/unit/test_crm_prices_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.app_manifests import crm_objects
from acb_common.studio_access import Viewer
from acb_common.studio_rules import ConstraintViolation
from fastapi import Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from gateway import table_file
from gateway.routes.crm import flags, imports
from gateway.routes.crm import import_plan as ip
from gateway.routes.crm.core import (
    CATALOG_PRICE,
    _tenant_session,
    assert_writable,
    current_tenant,
    router,
)
from gateway.routes.crm.products import (
    _REFUSALS,
    NO_ROOM_TEXT,
    _store_error,
    _viewer,
    read_products,
)
from gateway.studio import objects_store, packages_store
from pydantic import BaseModel, ConfigDict, ValidationError

_log = get_logger("gateway.crm.prices")

#: The gates of each route: the products, then the prices.
_GATES = [Depends(flags.require_crm_products), Depends(flags.require_crm_prices)]

#: The rule of the object that keeps one price of a product, a currency and a day.
ONE_START_RULE = "one_start"
#: The largest JSON body of a price, in bytes.
MAX_BODY_BYTES = 16 * 1024
#: The most prices of one product that a read gives.
MAX_PRICES_READ = 1_000
#: The time of the read of the products of a quote, in seconds.
PRODUCTS_SECONDS = 5.0
#: The most rows of one price list.
MAX_IMPORT_ROWS = 1_000
#: The most problems that a refused price list names.
LISTED = 50
#: The largest price, in whole units. Below the cap of a money value.
MAX_UNITS = 10**12

AMOUNT_TEXT = "A price is a number of at most two decimals, as 1250 or 1250.50."
CURRENCY_TEXT = "A currency is one of " + ", ".join(crm_objects.PRICE_CURRENCIES) + "."
PAST_TEXT = "A new price starts today or later. A day in the past keeps its price."
DAYS_TEXT = "A price ends on its start day or later."
STARTED_TEXT = ("This price has started, so it stays as it is. "
                "Add a new price from today or a later day in its place.")
DAY_TAKEN_TEXT = "This product has a price in this currency from this day already."
NO_PRODUCT_TEXT = "No product of your organization has this id."
NO_PRICE_TEXT = "No price of your organization has this id."
CHANGED_TEXT = "Somebody changed this price a moment ago. Read it again."
NOT_READY_TEXT = "The catalog is not ready. Try again in a moment."
#: The cap that keeps the price out of an org with no room (CRX 10f-1).
PRICE_ROOM_TEXT = (f"A price takes {sum(1 for f in crm_objects.PRICE_OBJECT['fields'] if f.get('hot'))} "
                   f"hot fields, and an organization holds at most {objects_store.MAX_HOT_PER_ORG}. "
                   "An admin turns a hot field cold first.")

#: The names of each column of a price list, as files call it.
IMPORT_NAMES: dict[str, tuple[str, ...]] = {
    "sku": ("product code", "item code", "code", "part number", "item"),
    "amount": ("price", "rate", "unit price", "list price", "selling price", "mrp"),
    "currency": ("currency code", "curr"),
    "valid_from": ("starts", "start", "start date", "from", "valid from", "effective from"),
    "valid_to": ("ends", "end", "end date", "to", "until", "valid to", "valid until"),
}
#: The columns that a price list must hold.
IMPORT_NEEDS: tuple[str, ...] = ("sku", "amount")


def _today() -> date:
    """The day of now, in UTC. A test sets it, so no test reads the clock."""
    return datetime.now(UTC).date()


# ── The bodies ──────────────────────────────────────────────────────────────


class PriceIn(BaseModel):
    """The body of a new price. ``amount`` is a decimal text, as ``1250.50``.
    With no ``valid_from``, the price starts today."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    amount: str | int
    currency: str
    valid_from: date | None = None
    valid_to: date | None = None


class PriceChange(BaseModel):
    """The body of a change. ``updated_at`` is the value that the member read,
    so a change of somebody else in between is 409."""

    model_config = ConfigDict(extra="forbid")

    updated_at: datetime
    amount: str | int | None = None
    currency: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None


#: The most errors that one 422 names, and the most characters of a key in one.
MAX_ERRORS = 100
MAX_LOC = 100


async def _read_body[Body: BaseModel](request: Request, model: type[Body], *,
                                      most: int = MAX_BODY_BYTES,
                                      check: Callable[[Any], None] | None = None) -> Body:
    """The body, read after the gates. More than *most* bytes is 413. Not JSON, or
    not the shape of *model*, is 422 in the shape of FastAPI, with no input.

    *check* sees the document before the model does. It refuses one that is too wide,
    because the model makes one error for each bad item. An answer names at most
    :data:`MAX_ERRORS` of them."""
    raw = await request.body()
    if len(raw) > most:
        raise HTTPException(status_code=413, detail="The body is too large.")
    try:
        doc = json.loads(raw or b"null")
    except (ValueError, RecursionError):
        raise RequestValidationError([{"type": "json_invalid", "loc": ("body",),
                                       "msg": "The body is not JSON."}]) from None
    if check is not None:
        check(doc)
    try:
        return model.model_validate(doc)
    except ValidationError as exc:
        found = exc.errors(include_input=False, include_url=False)[:MAX_ERRORS]
        # The place of an unknown key is the key itself, and it can be the whole body.
        raise RequestValidationError([{**e, "loc": tuple(
            x[:MAX_LOC] if isinstance(x, str) else x for x in e["loc"])} for e in found],
        ) from None


def _refused(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": code, "message": message, "field": field})


# ── The values ──────────────────────────────────────────────────────────────

_AMOUNT_RE = re.compile(r"[0-9]{1,13}(?:\.[0-9]{1,2})?", re.ASCII)
_UNIT = 10**crm_objects.MINOR_DIGITS


def to_minor(raw: object) -> int:
    """The minor units of the price *raw*: a whole number, or a decimal text
    of at most two decimals. A negative price, an exponent or a float is
    refused (422 ``amount_invalid``)."""
    if isinstance(raw, bool):
        raise _refused(422, "amount_invalid", AMOUNT_TEXT, "amount")
    text = str(raw).strip() if isinstance(raw, str | int) else ""
    if not _AMOUNT_RE.fullmatch(text) or Decimal(text) >= MAX_UNITS:
        raise _refused(422, "amount_invalid", AMOUNT_TEXT, "amount")
    return int(Decimal(text) * _UNIT)


def amount_text(minor: int) -> str:
    """The minor units *minor* as a decimal text with two decimals."""
    return f"{minor // _UNIT}.{minor % _UNIT:0{crm_objects.MINOR_DIGITS}d}"


def _currency(raw: object) -> str:
    if not isinstance(raw, str) or raw not in crm_objects.PRICE_CURRENCIES:
        raise _refused(422, "currency_invalid", CURRENCY_TEXT, "currency")
    return raw


def _product_id(raw: object) -> str:
    """The id of a product, as the store writes it. Each other text is 422."""
    try:
        return str(uuid.UUID(str(raw)))
    except ValueError:
        raise _refused(422, "product_invalid", NO_PRODUCT_TEXT, "product_id") from None


def price_data(product_id: str, minor: int, currency: str, valid_from: date,
               valid_to: date | None, today: date) -> dict[str, Any]:
    """The record data of one price, after the start-day rule. A start day
    before *today* is 422 ``price_in_past``, and an end before the start is 422
    ``price_days``."""
    if valid_from < today:
        raise _refused(422, "price_in_past", PAST_TEXT, "valid_from")
    if valid_to is not None and valid_to < valid_from:
        raise _refused(422, "price_days", DAYS_TEXT, "valid_to")
    start = valid_from.isoformat()
    data: dict[str, Any] = {
        "product": {"id": product_id},
        "amount": {"minor": minor, "currency": currency},
        "currency": currency,
        "valid_from": start,
        "slot": crm_objects.price_slot(product_id, currency, start),
    }
    if valid_to is not None:
        data["valid_to"] = valid_to.isoformat()
    return data


def started(data: dict[str, Any], today: date) -> bool:
    """True when the price *data* starts on *today* or earlier. A start day
    that the code cannot read counts as started, so it is never written."""
    try:
        return date.fromisoformat(str(data.get("valid_from"))) <= today
    except ValueError:
        return True


def current_ids(records: Sequence[objects_store.Record], today: date) -> set[str]:
    """The id of the price of *today* in each currency: the price with the
    latest start day on or before *today*, when it has not ended."""
    best: dict[str, tuple[str, str]] = {}
    for rec in records:
        start, end = str(rec.data.get("valid_from") or ""), rec.data.get("valid_to")
        if not start or start > today.isoformat():
            continue
        if end is not None and str(end) < today.isoformat():
            continue
        cur = str(rec.data.get("currency") or "")
        if cur not in best or start > best[cur][0]:
            best[cur] = (start, rec.id)
    return {rid for _, rid in best.values()}


def price_out(record: objects_store.Record, today: date, current: set[str]) -> dict[str, Any]:
    """One price as the routes answer it. ``amount`` is a decimal text."""
    data = record.data
    money = data.get("amount")
    minor = money.get("minor") if isinstance(money, dict) else None
    product = data.get("product")
    return {
        "id": record.id,
        "product_id": product.get("id") if isinstance(product, dict) else None,
        "amount": amount_text(minor) if isinstance(minor, int) else None,
        "currency": data.get("currency"),
        "valid_from": data.get("valid_from"),
        "valid_to": data.get("valid_to"),
        "started": started(data, today),
        "current": record.id in current,
        "created_by": record.created_by,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


# ── The store ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Catalog:
    package_id: str
    product: objects_store.StudioObject
    price: objects_store.StudioObject


async def _catalog(db: Any) -> _Catalog:
    """The anchor row of the system package ``crm`` and its two objects, in the
    bound org. The first call of an org makes them."""
    # The price joins the org only here, behind CRM_PRICES_ORGS (`want`), and
    # only when the hot budget of the org holds it (SYSTEM_WAIT_FOR_ROOM).
    package = await packages_store.ensure_system_package(
        db, crm_objects.PACKAGE, want=frozenset({crm_objects.PRICE}))
    product = await objects_store.get_object_by_name(db, crm_objects.PRODUCT, package_id=package.id)
    price = await objects_store.get_object_by_name(db, crm_objects.PRICE, package_id=package.id)
    if product is None:
        raise HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    if price is None:
        # The price waits for room in the hot budget of the org
        # (packages_store.SYSTEM_WAIT_FOR_ROOM). A retry cannot help until an
        # admin turns a hot field cold, so the answer is 409, as for products.
        _log.warning("crm.prices.no_room")
        raise _refused(409, "catalog_no_room", NO_ROOM_TEXT.format(cap=PRICE_ROOM_TEXT))
    return _Catalog(package.id, product, price)


async def _check_product(db: Any, cat: _Catalog, product_id: str, viewer: Viewer) -> None:
    found = await objects_store.get_record(db, cat.product.id, product_id,
                                           package_id=cat.package_id, viewer=viewer)
    if found is None:
        raise _refused(404, "product_not_found", NO_PRODUCT_TEXT, "product_id")


async def _prices_of(db: Any, cat: _Catalog, product_id: str,
                     viewer: Viewer) -> list[objects_store.Record]:
    """Each price of one product, the newest start day first."""
    out: list[objects_store.Record] = []
    while len(out) < MAX_PRICES_READ:
        page = await objects_store.query_records(
            db, package_id=cat.package_id, object_id=cat.price.id, viewer=viewer,
            filter=[{"field": "product", "op": "eq", "value": {"id": product_id}}],
            sort={"field": "valid_from", "dir": "desc"}, limit=100, offset=len(out))
        if page is None:
            raise HTTPException(status_code=503, detail={
                "code": "catalog_not_ready", "message": NOT_READY_TEXT})
        out.extend(page.records)
        if len(page.records) < 100:
            break
    return out


@dataclass(frozen=True)
class Priced:
    """One product, and its price of the day in one currency, or None."""

    product: objects_store.Record
    price: objects_store.Record | None


async def priced_products(db: Any, viewer: Viewer, product_ids: Sequence[str], currency: str,
                          today: date) -> dict[str, Priced]:
    """The products *product_ids* of the bound org, each with its price of *today* in
    *currency*, for the lines of a quote (CRX 10g-1). At most 100 ids. A product that
    is not there is left out. :func:`current_ids` is the one rule of the price of a
    day, and this read has no rule of its own. It raises the refusals of
    :func:`_price_error`."""
    wanted = list(dict.fromkeys(product_ids))
    if not wanted:
        return {}
    cat = await _catalog(db)
    out = {r.id: Priced(r, None) for r in await objects_store.read_records_by_id(
        db, cat.product.id, wanted, package_id=cat.package_id, viewer=viewer,
        budget_s=PRODUCTS_SECONDS)}
    if not out:
        return out
    found = [{"field": "product", "op": "in", "value": [{"id": i} for i in out]},
             {"field": "valid_from", "op": "lte", "value": today.isoformat()}]
    seen: dict[str, list[objects_store.Record]] = {i: [] for i in out}
    waiting, offset = set(out), 0
    # The newest start first, so the first price that `current_ids` gives is the
    # last word. A product with no price in the currency reads to the end.
    while waiting:
        page = await objects_store.query_records(
            db, package_id=cat.package_id, object_id=cat.price.id, viewer=viewer, filter=found,
            sort={"field": "valid_from", "dir": "desc"}, limit=100, offset=offset)
        if page is None:
            raise HTTPException(status_code=503, detail={
                "code": "catalog_not_ready", "message": NOT_READY_TEXT})
        for rec in page.records:
            seen[str(rec.data["product"]["id"])].append(rec)
        for pid in list(waiting):
            current = current_ids(seen[pid], today)
            price = next((r for r in seen[pid]
                          if r.id in current and r.data.get("currency") == currency), None)
            if price is not None:
                out[pid] = Priced(out[pid].product, price)
                waiting.discard(pid)
        offset += len(page.records)
        if len(page.records) < 100:
            break
    return out


def _price_error(exc: Exception) -> HTTPException:
    """The answer to a refusal of the store, with the rule of the prices first."""
    if isinstance(exc, ConstraintViolation) and exc.rule == ONE_START_RULE:
        return _refused(409, "price_day_taken", DAY_TAKEN_TEXT, "valid_from")
    if isinstance(exc, objects_store.RecordChanged):
        return _refused(409, "price_changed", CHANGED_TEXT)
    return _store_error(exc)


async def add_price(db: Any, viewer: Viewer, data: dict[str, Any]) -> objects_store.Record:
    """Add one price, in the open session *db* (bound to the org). *data* comes
    from :func:`price_data`. It raises the refusals of :func:`_price_error`."""
    # The mode first, FOR SHARE, so a switch to Native waits for this write.
    await assert_writable(db, current_tenant(), CATALOG_PRICE, data, creating=True)
    cat = await _catalog(db)
    await _check_product(db, cat, data["product"]["id"], viewer)
    record = await objects_store.create_record(
        db, viewer.email, cat.price.id, data, package_id=cat.package_id, viewer=viewer)
    if record is None:
        raise HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": NOT_READY_TEXT})
    _log.info("crm.prices.created", record_id=record.id)
    return record


# ── The routes ──────────────────────────────────────────────────────────────


@router.get("/prices", dependencies=_GATES)
async def list_prices(
    product: str = Query(..., max_length=64),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Each price of one product of the caller's org, the newest start first.
    ``current`` marks the price of today in each currency."""
    viewer = _viewer(user)
    product_id = _product_id(product)
    today = _today()
    try:
        async with _tenant_session() as db:
            cat = await _catalog(db)
            await _check_product(db, cat, product_id, viewer)
            records = await _prices_of(db, cat, product_id, viewer)
    except _REFUSALS as exc:
        raise _price_error(exc) from None
    current = current_ids(records, today)
    return {"prices": [price_out(r, today, current) for r in records],
            "today": today.isoformat()}


@router.post("/prices", status_code=201, dependencies=_GATES)
async def create_price(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add one price to a product of the caller's org. It starts today or later."""
    viewer = _viewer(user)
    body = await _read_body(request, PriceIn)
    today = _today()
    data = price_data(_product_id(body.product_id), to_minor(body.amount),
                      _currency(body.currency), body.valid_from or today, body.valid_to, today)
    try:
        async with _tenant_session() as db:
            record = await add_price(db, viewer, data)
    except _REFUSALS as exc:
        raise _price_error(exc) from None
    # A new price that starts today is the price of today: no other price of its
    # currency can start later and on or before today, and none starts the same day.
    return price_out(record, today, {record.id} if data["valid_from"] == today.isoformat() else set())


@router.patch("/prices/{price_id}", dependencies=_GATES)
async def change_price(
    price_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Change a price that has not started. A started price is 409
    ``price_started``, and nothing changes."""
    viewer = _viewer(user)
    body = await _read_body(request, PriceChange)
    try:
        rid = str(uuid.UUID(price_id))
    except ValueError:
        raise _refused(404, "price_not_found", NO_PRICE_TEXT) from None
    today = _today()
    try:
        async with _tenant_session() as db:
            await assert_writable(db, current_tenant(), CATALOG_PRICE, None, creating=True)
            cat = await _catalog(db)
            rec = await objects_store.lock_record(
                db, cat.price.id, rid, package_id=cat.package_id, viewer=viewer,
                updated_at=body.updated_at)
            if rec is None:
                raise _refused(404, "price_not_found", NO_PRICE_TEXT)
            if started(rec.data, today):
                raise _refused(409, "price_started", STARTED_TEXT)
            old = rec.data
            data = price_data(
                str(old["product"]["id"]),
                to_minor(body.amount) if body.amount is not None else int(old["amount"]["minor"]),
                _currency(body.currency) if body.currency is not None else str(old["currency"]),
                body.valid_from or date.fromisoformat(str(old["valid_from"])),
                body.valid_to if "valid_to" in body.model_fields_set else (
                    date.fromisoformat(str(old["valid_to"])) if old.get("valid_to") else None),
                today)
            changes: dict[str, Any] = {k: v for k, v in data.items() if old.get(k) != v}
            if "valid_to" in old and "valid_to" not in data:
                changes["valid_to"] = None
            done = rec
            if changes:
                got = await objects_store.update_record(
                    db, viewer.email, cat.price.id, rid, changes,
                    package_id=cat.package_id, viewer=viewer)
                if got is None:
                    raise _refused(404, "price_not_found", NO_PRICE_TEXT)
                done = got
    except _REFUSALS as exc:
        raise _price_error(exc) from None
    _log.info("crm.prices.changed", record_id=rid, keys=sorted(changes))
    return price_out(done, today, set())


# ── The import of a price list ──────────────────────────────────────────────


@dataclass(frozen=True)
class Problem:
    """One row of a price list that the import refuses, in words for a person."""

    row: int
    reason: str


def _cell(cells: Sequence[Any], col: int | None) -> str:
    if col is None or col >= len(cells):
        return ""
    return ip.cell_text(cells[col]).strip()


def _cell_minor(text: str) -> int:
    style = ip.number_style_of(text)
    if style == "?":
        raise ValueError(text)
    value = Decimal(str(ip.parse_number(text, style)))
    if value < 0 or value != value.quantize(Decimal("0.01")) or value >= MAX_UNITS:
        raise ValueError(text)
    return int(value * _UNIT)


def _cell_day(text: str) -> date:
    return ip.parse_date(text, None).date()


#: What a file row gives: the product, the minor units, the currency, the two days, and a
#: reader of each other cell. It answers the record data, or raises a refusal.
_Build = Callable[[str, int, str, date, date | None, Callable[[str], str]], dict[str, Any]]


def plan_prices(table: table_file.Table, skus: dict[str, str],
                today: date) -> tuple[list[tuple[int, dict[str, Any]]], list[Problem], list[str]]:
    """The prices of a price list: ``(row, data)`` for each row, the problems,
    and the columns that the file lacks. *skus* maps each SKU of the org to the
    id of its product. Pure: no statement."""
    return plan_rows(table, skus, today, names=IMPORT_NAMES, twin="product, currency and day",
                     build=lambda pid, minor, currency, start, end, _cell_of: price_data(
                         pid, minor, currency, start, end, today))


def plan_rows(table: table_file.Table, skus: dict[str, str], today: date, *,
              names: dict[str, tuple[str, ...]], build: _Build, twin: str,
              ) -> tuple[list[tuple[int, dict[str, Any]]], list[Problem], list[str]]:
    """The one reader of a file of prices. The price lists use it too (CRX 10k-1). *names*
    holds the columns, *build* makes the data of a row, and *twin* names what two rows may
    not share. Pure: no statement."""
    found = table_file.match_headers(table.headers, names)
    col = {key: table.headers.index(head) for head, key in found.items()}
    missing = [k for k in IMPORT_NEEDS if k not in col]
    if missing:
        return [], [], missing
    out: list[tuple[int, dict[str, Any]]] = []
    problems: list[Problem] = []
    seen: dict[str, int] = {}
    numbers = table.numbers or tuple(range(2, len(table.rows) + 2))
    for n, cells in zip(numbers, table.rows, strict=True):
        sku = _cell(cells, col["sku"])
        price = _cell(cells, col["amount"])
        if not sku and not price:
            continue
        pid = skus.get(sku)
        if pid is None:
            problems.append(Problem(n, f"No product has the SKU {ip.short(sku)}."))
            continue
        try:
            minor = _cell_minor(price)
        except ValueError:
            problems.append(Problem(n, f"The price {ip.short(price)} is not a number of at most "
                                       "two decimals, as 1250 or 1250.50."))
            continue
        currency = (_cell(cells, col.get("currency")) or "INR").upper()
        if currency not in crm_objects.PRICE_CURRENCIES:
            problems.append(Problem(n, f"The currency {ip.short(currency)} is not one of "
                                       + ", ".join(crm_objects.PRICE_CURRENCIES) + "."))
            continue
        try:
            start_text, end_text = _cell(cells, col.get("valid_from")), _cell(cells, col.get("valid_to"))
            start = _cell_day(start_text) if start_text else today
            end = _cell_day(end_text) if end_text else None
        except ValueError:
            problems.append(Problem(n, "A day reads two ways or is not a day. "
                                       "Write it as 2027-01-31."))
            continue
        try:
            data = build(pid, minor, currency, start, end,
                         lambda key, cells=cells: _cell(cells, col.get(key)))
        except HTTPException as exc:
            problems.append(Problem(n, str(exc.detail["message"])))
            continue
        slot = data["slot"]
        if slot in seen:
            problems.append(Problem(n, f"Row {seen[slot]} has a price of this {twin} "
                                       "already."))
            continue
        seen[slot] = n
        out.append((n, data))
    return out, problems, []


async def read_file(request: Request, sheet: str | None) -> table_file.Table:
    """The table of the file in the body of *request*, before any session opens."""
    try:
        async with imports._READERS:
            async with asyncio.timeout(imports.READ_SECONDS):
                raw = await imports._bytes(request)
            if not raw:
                raise _refused(422, "file", "This file is empty.")
            table = await asyncio.to_thread(table_file.read_table, raw, sheet=sheet)
    except table_file.TableFileError as exc:
        raise _refused(422, "file", str(exc)) from exc
    except TimeoutError:
        raise _refused(408, "slow", "The file took too long to arrive. Try again.") from None
    if len(table.rows) > MAX_IMPORT_ROWS:
        raise _refused(422, "file", f"A price list holds at most {MAX_IMPORT_ROWS} rows. "
                                    "Split it, and import each part.")
    return table


def check_rows(problems: Sequence[Problem], missing: Sequence[str]) -> None:
    """Refuse the whole file for one bad row or one missing column."""
    if missing:
        raise _refused(422, "columns_missing",
                       "The file needs a column of each: " + ", ".join(missing) + ".")
    if problems:
        raise HTTPException(status_code=422, detail={
            "code": "rows_refused", "field": None,
            "message": f"{len(problems)} rows have a problem, so no price was added.",
            "problems": [{"row": p.row, "reason": p.reason} for p in problems[:LISTED]],
        })


async def write_rows(db: Any, viewer: Viewer, package_id: str, object_id: str,
                     rows: Sequence[tuple[int, dict[str, Any]]]) -> None:
    """Add each row of a file, in the open session *db*. It raises ``BatchError``."""
    size = objects_store.MAX_WRITES_PER_BATCH
    for start in range(0, len(rows), size):
        await objects_store.apply_writes(
            db, viewer.email, package_id=package_id, viewer=viewer,
            writes=[objects_store.Write("create", object_id, data=d)
                    for _, d in rows[start:start + size]])


async def sku_ids(db: Any, viewer: Viewer) -> dict[str, str]:
    """Each SKU of the bound org, with the id of its product."""
    return {str(r.data.get("sku")): r.id for r in await read_products(db, viewer)}


@router.post("/prices/import", status_code=201, dependencies=_GATES)
async def import_prices(
    request: Request,
    sheet: str | None = Query(None, max_length=200),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Read a price list, and add each of its prices, all or none. A row with a
    problem refuses the file (422 ``rows_refused``), and writes nothing."""
    viewer = _viewer(user)
    table = await read_file(request, sheet)
    today = _today()
    try:
        async with _tenant_session() as db:
            await assert_writable(db, current_tenant(), CATALOG_PRICE, None, creating=True)
            cat = await _catalog(db)
            rows, problems, missing = plan_prices(table, await sku_ids(db, viewer), today)
            check_rows(problems, missing)
            try:
                await write_rows(db, viewer, cat.package_id, cat.price.id, rows)
            except objects_store.BatchError as exc:
                if isinstance(exc.cause, ConstraintViolation) and exc.cause.rule == ONE_START_RULE:
                    raise _refused(409, "price_day_taken",
                                   DAY_TAKEN_TEXT + " Look at the rows of the file.") from None
                raise _price_error(exc.cause) from None
    except _REFUSALS as exc:
        raise _price_error(exc) from None
    _log.info("crm.prices.imported", count=len(rows))
    return {"added": len(rows), "rows": len(table.rows)}


__all__ = [
    "IMPORT_NAMES",
    "MAX_IMPORT_ROWS",
    "Priced",
    "add_price",
    "amount_text",
    "current_ids",
    "plan_prices",
    "price_data",
    "priced_products",
    "started",
    "to_minor",
]
