"""CRM · the price lists of a company (CRX 10k-1, task 7581).

Spec: ``project-docs/specs/crm_complete.md`` §16, "The slices of 10k".

    GET    /crm/price-lists                      the lists of the company
    POST   /crm/price-lists                      make a list (an admin)
    PATCH  /crm/price-lists/{list_id}            rename it (an admin)
    GET    /crm/price-lists/{list_id}/rules      the prices of a list, in pages
    POST   /crm/price-lists/{list_id}/rules      add a price (an admin)
    POST   /crm/price-lists/{list_id}/import     add each price of a file (an admin)
    PATCH  /crm/price-rules/{rule_id}            change a price, or set its last day (an admin)
    DELETE /crm/price-rules/{rule_id}            delete a price, on its start day or before (an admin)

**The gates.** The CRM router, then ``flags.require_crm_price_lists`` (404), then
``admin:access:manage`` for a write (403). In a Mirror CRM each write is 409
``mirror_mode_create``, and the reads work. Each CRM member reads a list, also its prices.

**The store.** A list and a price of a list are Studio records of the objects ``price_list``
and ``price_rule`` of the system package ``crm``, beside the standard price of ``prices.py``.
They wait for room in the hot budget of the org (409 ``catalog_no_room``), and only these
routes ask for them. The standard price never changes here.

**The past never changes.** A new price starts today or later. A price that started before
today keeps its amount, its quantity and its start day (409 ``rule_started``). An admin can
only set its last day, to today or later, while it has not ended (409 ``rule_ended``). So each
past day gives the same price for ever. A price can still change or go on its start day,
because a wrong price must not sell until midnight. A quote keeps its own copy of a price.

"Today" is a UTC day, as in ``prices.py``. ⚠️ Each write reads it AFTER it holds the lock of
the store (:func:`_turn`), so a write that waits over midnight changes no past day.

**One step.** ``slot`` keeps one price of a list, a product, a currency, a quantity and a
start day (409 ``rule_taken``). ``price_pick.py`` says which price a quantity gets.

**The import** reads the file with ``prices.plan_rows``, the one reader of a file of prices.
It is all or nothing. ⚠️ A heading that it does not know refuses the file: a quantity column
that drops out would sell one piece at the price of a hundred.

**Tenancy (R5).** The org is the bound session of the request, never a key of it, and RLS
binds each statement.

Fences: ``tests/unit/test_crm_price_lists_r8.py`` (R8), ``tests/unit/test_crm_price_pick.py``.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from acb_common.app_manifests import crm_objects
from acb_common.studio_access import Viewer
from acb_common.studio_query import MAX_OFFSET
from acb_common.studio_rules import ConstraintViolation
from fastapi import Depends, HTTPException, Query, Request
from gateway import table_file
from gateway.routes.crm import change_log, flags, prices, quote_money
from gateway.routes.crm import import_plan as ip
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, log_change, quoted
from gateway.routes.crm.core import (
    CATALOG_PRICE,
    _tenant_session,
    assert_writable,
    current_tenant,
    router,
)
from gateway.routes.crm.own_modules import _clean, _plain
from gateway.routes.crm.price_pick import Rule
from gateway.routes.crm.products import _REFUSALS, NO_ROOM_TEXT, _refused, _store_error, _viewer
from gateway.studio import objects_store, packages_store
from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictInt, StrictStr

_log = get_logger("gateway.crm.price_lists")

#: The area of the Change history.
AREA = "price_list"
NAME_MAX = 80
#: The most lists of one company.
MAX_LISTS = 50
#: The prices of one page of a list.
PAGE = 100

_GATES = [Depends(flags.require_crm_price_lists)]
_ADMIN = [*_GATES, require_permission(ADMIN_PERMISSION)]

NO_LIST_TEXT = "No price list of your organization has this id."
NO_RULE_TEXT = "No price of a list of your organization has this id."
NAME_TEXT = (f"A price list has a name of 1 to {NAME_MAX} characters, with at least one letter "
             "or digit.")
LIST_CHANGED_TEXT = "Somebody changed this price list a moment ago. Read it again."
RULE_CHANGED_TEXT = "Somebody changed this price a moment ago. Read it again."
TAKEN_TEXT = ("This list has a price of this product for this currency, quantity and start day "
              "already.")
STARTED_TEXT = ("This price started before today, so only its last day can change. Set the last "
                "day, and add a new price.")
KEPT_TEXT = "This price started before today, so it stays. Set its last day to today or later."
ENDED_TEXT = "This price has ended, so it stays as it is. Add a new price."
LAST_DAY_TEXT = "The last day is today or later. A day in the past keeps its price."
QTY_TEXT = "A quantity is a number of at most three decimals, as 100 or 2.5."
#: The cap that keeps the lists out of an org with no room.
_HOT = sum(1 for o in (crm_objects.PRICE_LIST_OBJECT, crm_objects.PRICE_RULE_OBJECT)
           for f in o["fields"] if f.get("hot"))
ROOM_TEXT = (f"Price lists take {_HOT} hot fields, and an organization holds at most "
             f"{objects_store.MAX_HOT_PER_ORG}. An admin turns a hot field cold first.")

#: The names of each column of a file, as files call it.
IMPORT_NAMES: dict[str, tuple[str, ...]] = {
    **prices.IMPORT_NAMES,
    "min_qty": ("from quantity", "from qty", "quantity from", "qty from", "min quantity",
                "minimum quantity", "min qty", "minimum qty", "min order qty",
                "minimum order quantity", "quantity", "qty", "moq"),
}
#: The headings that a file may have and that say nothing of a price.
IMPORT_IGNORES = frozenset(table_file.norm(x) for x in (
    "name", "product", "product name", "item name", "description", "unit", "uom", "hsn",
    "hsn code", "hsn sac"))


# ── The bodies ──────────────────────────────────────────────────────────────


class ListIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StrictStr


class ListPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    updated_at: AwareDatetime
    name: StrictStr


class RuleIn(BaseModel):
    """A new price of a list. With no ``min_qty`` it holds for each quantity, and with no
    ``valid_from`` it starts today."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    amount: StrictStr | StrictInt
    currency: str
    min_qty: StrictStr | StrictInt | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class RulePatch(BaseModel):
    """A change. ``valid_to`` with null takes the last day away."""

    model_config = ConfigDict(extra="forbid")

    updated_at: AwareDatetime
    amount: StrictStr | StrictInt | None = None
    currency: str | None = None
    min_qty: StrictStr | StrictInt | None = None
    valid_from: date | None = None
    valid_to: date | None = None


# ── The values ──────────────────────────────────────────────────────────────

_ZERO = re.compile(r"0+(?:\.0{1,3})?", re.ASCII)


def _min_qty(raw: object) -> int:
    """The thousandths of a quantity. None and 0 are each quantity."""
    if raw is None or (not isinstance(raw, bool) and _ZERO.fullmatch(str(raw).strip())):
        return 0
    parts = quote_money.qty_parts(raw.strip() if isinstance(raw, str) else raw)
    if parts is None:
        raise _refused(422, "min_qty_invalid", QTY_TEXT, "min_qty")
    return parts


def rule_data(list_id: str, product_id: str, minor: int, currency: str, min_qty: int,
              valid_from: date, valid_to: date | None, today: date) -> dict[str, Any]:
    """The record data of one price of a list. ``prices.price_data`` holds the rules of the
    two days and of the product."""
    data = prices.price_data(product_id, minor, currency, valid_from, valid_to, today)
    return {**data, "price_list": {"id": list_id}, "min_qty": min_qty,
            "slot": crm_objects.rule_slot(list_id, product_id, currency, min_qty,
                                          data["valid_from"])}


def _day(raw: object) -> date | None:
    return None if raw is None else date.fromisoformat(str(raw))


def _rule(rec: objects_store.Record) -> Rule:
    """The record as ``price_pick`` takes it. A record that it cannot read raises."""
    return Rule(rec.id, int(rec.data["min_qty"]), int(rec.data["amount"]["minor"]),
                date.fromisoformat(str(rec.data["valid_from"])), _day(rec.data.get("valid_to")))


def _state(rule: Rule, today: date) -> str:
    if rule.valid_from > today:
        return "later"
    return "ended" if rule.valid_to is not None and rule.valid_to < today else "started"


def _list_out(rec: objects_store.Record) -> dict[str, Any]:
    return {"id": rec.id, "name": rec.data["name"], "updated_at": rec.updated_at}


def _rule_out(rec: objects_store.Record, today: date) -> dict[str, Any]:
    """One price as the routes answer it. ``min_qty`` is null for each quantity."""
    rule = _rule(rec)
    return {
        "id": rec.id,
        "price_list_id": rec.data["price_list"]["id"],
        "product_id": rec.data["product"]["id"],
        "amount": prices.amount_text(rule.minor),
        "currency": rec.data["currency"],
        "min_qty": quote_money.qty_text(rule.min_qty) if rule.min_qty else None,
        "valid_from": rec.data["valid_from"],
        "valid_to": rec.data.get("valid_to"),
        "state": _state(rule, today),
        "updated_at": rec.updated_at,
    }


def _step(product: str, data: dict[str, Any]) -> str:
    """The words of one price for the Change history."""
    qty = int(data["min_qty"])
    return (f"{quoted(product)}: {data['currency']} {prices.amount_text(data['amount']['minor'])}"
            + (f" from {quote_money.qty_text(qty)}" if qty else ""))


def _seen(data: dict[str, Any]) -> dict[str, Any]:
    """The values of a price for the Change history."""
    return {"product_id": data["product"]["id"], "currency": data["currency"],
            "amount": prices.amount_text(data["amount"]["minor"]),
            "min_qty": quote_money.qty_text(int(data["min_qty"])),
            "valid_from": data["valid_from"], "valid_to": data.get("valid_to")}


# ── The store ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Lists:
    package_id: str
    product: objects_store.StudioObject
    price_list: objects_store.StudioObject
    rule: objects_store.StudioObject


async def _store(db: Any) -> _Lists:
    """The objects of the price lists, in the bound org. The first call makes them."""
    names = (crm_objects.PRODUCT, crm_objects.PRICE_LIST, crm_objects.PRICE_RULE)
    package = await packages_store.ensure_system_package(
        db, crm_objects.PACKAGE, want=frozenset(crm_objects.WAIT_FOR_ROOM))
    found = [await objects_store.get_object_by_name(db, n, package_id=package.id) for n in names]
    product, price_list, rule = found
    if product is None:
        raise HTTPException(status_code=503, detail={
            "code": "catalog_not_ready", "message": prices.NOT_READY_TEXT})
    if price_list is None or rule is None:
        _log.warning("crm.price_lists.no_room")
        raise _refused(409, "catalog_no_room", NO_ROOM_TEXT.format(cap=ROOM_TEXT))
    return _Lists(package.id, product, price_list, rule)


def _error(exc: Exception, *, of_list: bool = False) -> HTTPException:
    """The answer to a refusal of the store."""
    if isinstance(exc, ConstraintViolation) and exc.rule == "one_step":
        return _refused(409, "rule_taken", TAKEN_TEXT, "valid_from")
    if isinstance(exc, ConstraintViolation) and exc.rule == "one_name":
        return _refused(409, "price_list_name_taken",
                        "You have a price list with this name already.", "name")
    if isinstance(exc, objects_store.RecordChanged):
        return (_refused(409, "price_list_changed", LIST_CHANGED_TEXT) if of_list
                else _refused(409, "rule_changed", RULE_CHANGED_TEXT))
    return _store_error(exc)


def _id(raw: str, code: str, message: str) -> str:
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        raise _refused(404, code, message) from None


async def _list(db: Any, store: _Lists, raw: str, viewer: Viewer) -> objects_store.Record:
    """The list of the path. 404 when the bound org has none with this id."""
    found = await objects_store.get_record(
        db, store.price_list.id, _id(raw, "price_list_not_found", NO_LIST_TEXT),
        package_id=store.package_id, viewer=viewer)
    if found is None:
        raise _refused(404, "price_list_not_found", NO_LIST_TEXT)
    return found


async def _products(db: Any, store: _Lists, ids: list[str],
                    viewer: Viewer) -> dict[str, objects_store.Record]:
    wanted = list(dict.fromkeys(ids))
    return {} if not wanted else {r.id: r for r in await objects_store.read_records_by_id(
        db, store.product.id, wanted, package_id=store.package_id, viewer=viewer,
        budget_s=prices.PRODUCTS_SECONDS)}


async def _product_name(db: Any, store: _Lists, product_id: str, viewer: Viewer) -> str | None:
    found = (await _products(db, store, [product_id], viewer)).get(product_id)
    return None if found is None else str(found.data.get("name") or found.data.get("sku") or "")


async def _turn(db: Any, store: _Lists) -> date:
    """Hold the lock of the store to the end of the transaction, and then read the day. The
    lock order is the one of ``objects_store.lock_record``: the package, then the org."""
    if not await objects_store.lock_package(db, store.package_id):
        raise _refused(503, "catalog_not_ready", prices.NOT_READY_TEXT)
    return prices._today()


async def _writable(db: Any) -> None:
    """The mode first, ``FOR SHARE``, so a switch to Mirror waits for this write."""
    await assert_writable(db, current_tenant(), CATALOG_PRICE, None, creating=True)


async def _note(db: Any, user: UserContext, action: str, said: str, list_id: str,
                **more: Any) -> None:
    """The row of the Change history. No Undo reverses it."""
    await log_change(db, user, Change(AREA, action, said, change_log.TEAM, list_id,
                                      reversible=False, **more))


change_log.gated(AREA, flags.price_lists_allowed)


def _checked_name(raw: str) -> str:
    name = _clean(raw)
    if not _plain(name, NAME_MAX):
        raise _refused(422, "price_list_name", NAME_TEXT, "name")
    return name


async def _all_lists(db: Any, store: _Lists, viewer: Viewer) -> list[objects_store.Record]:
    page = await objects_store.query_records(
        db, package_id=store.package_id, object_id=store.price_list.id, viewer=viewer,
        sort={"field": "fold", "dir": "asc"}, limit=MAX_LISTS)
    return [] if page is None else list(page.records)


# ── The routes of a list ────────────────────────────────────────────────────


@router.get("/price-lists", dependencies=_GATES)
async def list_price_lists(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The price lists of the company, by name."""
    viewer = _viewer(user)
    try:
        async with _tenant_session() as db:
            found = await _all_lists(db, await _store(db), viewer)
    except _REFUSALS as exc:
        raise _error(exc) from None
    return {"price_lists": [_list_out(r) for r in found],
            "can_edit": bool(user.has_permission(ADMIN_PERMISSION))}


@router.post("/price-lists", status_code=201, dependencies=_ADMIN)
async def make_price_list(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make a list with no price in it."""
    viewer = _viewer(user)
    name = _checked_name((await prices._read_body(request, ListIn)).name)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            store = await _store(db)
            # One admin of a company at a time, so the limit holds.
            await _turn(db, store)
            if len(await _all_lists(db, store, viewer)) >= MAX_LISTS:
                raise _refused(409, "too_many_price_lists",
                               f"Your company has {MAX_LISTS} price lists, which is the most.")
            rec = await objects_store.create_record(
                db, viewer.email, store.price_list.id, {"name": name, "fold": ip.fold(name)},
                package_id=store.package_id, viewer=viewer)
            if rec is None:
                raise _refused(503, "catalog_not_ready", prices.NOT_READY_TEXT)
            await _note(db, user, change_log.CREATE, f"Made the price list {quoted(name)}",
                        rec.id, after={"name": name})
    except _REFUSALS as exc:
        raise _error(exc, of_list=True) from None
    _log.info("crm.price_lists.created", list_id=rec.id)
    return _list_out(rec)


@router.patch("/price-lists/{list_id}", dependencies=_ADMIN)
async def rename_price_list(
    list_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Rename a list. No price of it changes."""
    viewer = _viewer(user)
    body = await prices._read_body(request, ListPatch)
    name = _checked_name(body.name)
    found = _id(list_id, "price_list_not_found", NO_LIST_TEXT)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            store = await _store(db)
            old = await objects_store.lock_record(
                db, store.price_list.id, found, package_id=store.package_id, viewer=viewer,
                updated_at=body.updated_at)
            if old is None:
                raise _refused(404, "price_list_not_found", NO_LIST_TEXT)
            if old.data["name"] == name:
                return _list_out(old)
            rec = await objects_store.update_record(
                db, viewer.email, store.price_list.id, found,
                {"name": name, "fold": ip.fold(name)},
                package_id=store.package_id, viewer=viewer)
            if rec is None:
                raise _refused(404, "price_list_not_found", NO_LIST_TEXT)
            await _note(db, user, change_log.CHANGE,
                        f"Renamed the price list {quoted(old.data['name'])} to {quoted(name)}",
                        found, before={"name": old.data["name"]}, after={"name": name})
    except _REFUSALS as exc:
        raise _error(exc, of_list=True) from None
    return _list_out(rec)


# ── The routes of a price of a list ─────────────────────────────────────────


@router.get("/price-lists/{list_id}/rules", dependencies=_GATES)
async def list_rules(
    list_id: str,
    product: str | None = Query(None, max_length=64),
    offset: int = Query(0, ge=0, le=MAX_OFFSET),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One page of the prices of a list: each product together, by currency, by quantity and
    by start day. ``products`` names each product of the page. ``state`` is ``later``,
    ``started`` or ``ended``. ``more`` with a null ``next_offset`` says that the list is too
    long to read on, so the reader asks for one ``product``."""
    viewer = _viewer(user)
    today = prices._today()
    wanted = None if product is None else prices._product_id(product)
    try:
        async with _tenant_session() as db:
            store = await _store(db)
            one = await _list(db, store, list_id, viewer)
            filters: list[dict[str, Any]] = [
                {"field": "price_list", "op": "eq", "value": {"id": one.id}}]
            if wanted is not None:
                filters.append({"field": "product", "op": "eq", "value": {"id": wanted}})
            page = await objects_store.query_records(
                db, package_id=store.package_id, object_id=store.rule.id, viewer=viewer,
                filter=filters, sort={"field": "slot", "dir": "asc"}, limit=PAGE, offset=offset)
            found = [] if page is None else list(page.records)
            named = await _products(db, store, [r.data["product"]["id"] for r in found], viewer)
    except _REFUSALS as exc:
        raise _error(exc) from None
    return {
        "price_list": _list_out(one),
        "rules": [_rule_out(r, today) for r in found],
        "products": {i: {"sku": r.data.get("sku"), "name": r.data.get("name")}
                     for i, r in named.items()},
        "more": len(found) == PAGE,
        "next_offset": (offset + PAGE if len(found) == PAGE and offset + PAGE <= MAX_OFFSET
                        else None),
        "today": today.isoformat(),
        "can_edit": bool(user.has_permission(ADMIN_PERMISSION)),
    }


@router.post("/price-lists/{list_id}/rules", status_code=201, dependencies=_ADMIN)
async def add_rule(
    list_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add one price to a list. It starts today or later."""
    viewer = _viewer(user)
    body = await prices._read_body(request, RuleIn)
    product_id = prices._product_id(body.product_id)
    minor, currency = prices.to_minor(body.amount), prices._currency(body.currency)
    min_qty = _min_qty(body.min_qty)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            store = await _store(db)
            one = await _list(db, store, list_id, viewer)
            name = await _product_name(db, store, product_id, viewer)
            if name is None:
                raise _refused(404, "product_not_found", prices.NO_PRODUCT_TEXT, "product_id")
            today = await _turn(db, store)
            data = rule_data(one.id, product_id, minor, currency, min_qty,
                             body.valid_from or today, body.valid_to, today)
            rec = await objects_store.create_record(
                db, viewer.email, store.rule.id, data, package_id=store.package_id, viewer=viewer)
            if rec is None:
                raise _refused(503, "catalog_not_ready", prices.NOT_READY_TEXT)
            await _note(db, user, change_log.CREATE,
                        f"Added a price to {quoted(one.data['name'])}. {_step(name, data)}",
                        one.id, after=_seen(data))
    except _REFUSALS as exc:
        raise _error(exc) from None
    _log.info("crm.price_lists.rule_added", list_id=one.id, rule_id=rec.id)
    return _rule_out(rec, today)


def _changed(old: dict[str, Any], body: RulePatch, today: date) -> dict[str, Any]:
    """The new data of a price, or a refusal. ⚠️ A price that started before today changes only
    its last day."""
    was = date.fromisoformat(str(old["valid_from"]))
    ends = _day(old.get("valid_to"))
    said = body.model_fields_set - {"updated_at"}
    last = body.valid_to if "valid_to" in said else ends
    if was >= today:
        return rule_data(
            old["price_list"]["id"], old["product"]["id"],
            prices.to_minor(body.amount) if body.amount is not None else old["amount"]["minor"],
            prices._currency(body.currency) if body.currency is not None else old["currency"],
            _min_qty(body.min_qty) if "min_qty" in said else int(old["min_qty"]),
            body.valid_from or was, last, today)
    if ends is not None and ends < today:
        raise _refused(409, "rule_ended", ENDED_TEXT)
    if said - {"valid_to"}:
        raise _refused(409, "rule_started", STARTED_TEXT)
    if last is not None and last < today:
        raise _refused(422, "price_in_past", LAST_DAY_TEXT, "valid_to")
    data = {k: v for k, v in old.items() if k != "valid_to"}
    return data if last is None else {**data, "valid_to": last.isoformat()}


async def _held(db: Any, store: _Lists, raw: str, viewer: Viewer,
                seen: datetime | None) -> objects_store.Record:
    """The price of the path, held to the end of the transaction. *seen* is the
    ``updated_at`` that the admin read. None takes the one of now."""
    rid = _id(raw, "rule_not_found", NO_RULE_TEXT)
    if seen is None:
        now = await objects_store.get_record(db, store.rule.id, rid,
                                             package_id=store.package_id, viewer=viewer)
        seen = None if now is None else now.updated_at
    rec = None if seen is None else await objects_store.lock_record(
        db, store.rule.id, rid, package_id=store.package_id, viewer=viewer, updated_at=seen)
    if rec is None:
        raise _refused(404, "rule_not_found", NO_RULE_TEXT)
    return rec


@router.patch("/price-rules/{rule_id}", dependencies=_ADMIN)
async def change_rule(
    rule_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Change a price on its start day or before, or set the last day of an older one."""
    viewer = _viewer(user)
    body = await prices._read_body(request, RulePatch)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            store = await _store(db)
            old = await _held(db, store, rule_id, viewer, body.updated_at)
            today = prices._today()
            data = _changed(old.data, body, today)
            changes: dict[str, Any] = {k: v for k, v in data.items() if old.data.get(k) != v}
            if old.data.get("valid_to") is not None and "valid_to" not in data:
                changes["valid_to"] = None
            if not changes:
                return _rule_out(old, today)
            rec = await objects_store.update_record(
                db, viewer.email, store.rule.id, old.id, changes,
                package_id=store.package_id, viewer=viewer)
            if rec is None:
                raise _refused(404, "rule_not_found", NO_RULE_TEXT)
            one = await _list(db, store, data["price_list"]["id"], viewer)
            name = await _product_name(db, store, data["product"]["id"], viewer) or "a product"
            await _note(db, user, change_log.CHANGE,
                        f"Changed a price of {quoted(one.data['name'])}. {_step(name, data)}",
                        one.id, before=_seen(old.data), after=_seen(data))
    except _REFUSALS as exc:
        raise _error(exc) from None
    _log.info("crm.price_lists.rule_changed", rule_id=old.id, keys=sorted(changes))
    return _rule_out(rec, today)


@router.delete("/price-rules/{rule_id}", status_code=204, dependencies=_ADMIN)
async def delete_rule(rule_id: str, user: UserContext = Depends(get_current_user)) -> None:
    """Delete a price on its start day or before. A later one is 409 ``rule_started``."""
    viewer = _viewer(user)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            store = await _store(db)
            old = await _held(db, store, rule_id, viewer, None)
            if _rule(old).valid_from < prices._today():
                raise _refused(409, "rule_started", KEPT_TEXT)
            one = await _list(db, store, old.data["price_list"]["id"], viewer)
            name = await _product_name(db, store, old.data["product"]["id"], viewer) or "a product"
            await objects_store.delete_record(
                db, viewer.email, store.rule.id, old.id,
                package_id=store.package_id, viewer=viewer)
            await _note(db, user, change_log.DELETE,
                        f"Deleted a price of {quoted(one.data['name'])}. {_step(name, old.data)}",
                        one.id, before=_seen(old.data))
    except _REFUSALS as exc:
        raise _error(exc) from None


# ── The import ──────────────────────────────────────────────────────────────


def _cell_qty(raw: str) -> int:
    """The thousandths of a quantity cell. An empty cell is each quantity."""
    if not raw:
        return 0
    style = ip.number_style_of(raw)
    try:
        if style == "?" or "%" in raw:
            raise ValueError(raw)
        value = Decimal(str(ip.parse_number(raw, style)))
    except ValueError:
        value = Decimal(-1)
    parts = value * quote_money.QTY_PARTS
    if value < 0 or parts != parts.to_integral_value() or value >= 10**9:
        raise _refused(422, "min_qty_invalid", (
            f"The quantity {ip.short(raw)} is not clear. Write it as 1000 or 2.5."), "min_qty")
    return int(parts)


def _check_headings(headers: Sequence[str]) -> None:
    """Refuse a file with a heading that no column of a price takes: one that the import does
    not know, and a second one of a column. A column with values and no heading has the name
    "Column C" here, so it refuses too."""
    used = table_file.match_headers(headers, IMPORT_NAMES)
    left = [ip.short(h) for h in headers
            if h not in used and table_file.norm(h) not in IMPORT_IGNORES]
    if left:
        raise _refused(422, "columns_unknown", (
            "These columns say nothing that a price list knows, or they repeat another one: "
            + ", ".join(left[:10]) + ". Rename or remove them. The columns are SKU, Price, "
            "Currency, Min quantity, Starts and Ends."))


@router.post("/price-lists/{list_id}/import", status_code=201, dependencies=_ADMIN)
async def import_rules(
    list_id: str, request: Request,
    sheet: str | None = Query(None, max_length=200),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add each price of a file to a list, all or none."""
    viewer = _viewer(user)
    table = await prices.read_file(request, sheet)
    _check_headings(table.headers)
    try:
        async with _tenant_session() as db:
            await _writable(db)
            store = await _store(db)
            one = await _list(db, store, list_id, viewer)
            skus = await prices.sku_ids(db, viewer)
            today = await _turn(db, store)
            rows, problems, missing = prices.plan_rows(
                table, skus, today, names=IMPORT_NAMES,
                twin="product, currency, quantity and day",
                build=lambda pid, minor, currency, start, end, cell: rule_data(
                    one.id, pid, minor, currency, _cell_qty(cell("min_qty")), start, end, today))
            prices.check_rows(problems, missing)
            try:
                await prices.write_rows(db, viewer, store.package_id, store.rule.id, rows)
            except objects_store.BatchError as exc:
                raise _error(exc.cause) from None
            if rows:
                await _note(db, user, change_log.CREATE,
                            f"Added {len(rows)} prices of a file to {quoted(one.data['name'])}",
                            one.id, after={"prices": len(rows)})
    except _REFUSALS as exc:
        raise _error(exc) from None
    _log.info("crm.price_lists.imported", list_id=one.id, count=len(rows))
    return {"added": len(rows), "rows": len(table.rows)}


__all__ = ["AREA", "IMPORT_NAMES", "MAX_LISTS", "rule_data"]
