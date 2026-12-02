"""The opening-stock loader of the ``operations`` listing (WS-OPS OPM-1d, task 4611).

Spec: ``project-docs/specs/operations_apps.md`` §5.8 and the §13 row OPM-1d.
The CLI is ``scripts/ops_opening_load.py``. This module is the library that
the CLI and the R8 fence (``tests/unit/test_ops_opening_load_r8.py``) call.

It reads a CSV with one row for each item and location::

    sku, name, hsn_sac, gst_rate, unit, location, qty, rate[, batch]

and loads it for ONE org and ONE member, through the seams of the app. It
adds no table, no SQL and no module.

1. **The product.** :func:`gateway.routes.crm.products.add_product`, the write
   path of ``POST /crm/products``: the SKU is unique, the HSN or SAC code has
   4, 6 or 8 digits, and the GST rate and the unit come from the pinned lists.
2. **The facet and the location.** ``objects_store.create_record`` of
   ``item_stock`` and ``location``, as the member, with the viewer of the
   member. The facet gets the id of a product that the catalog lists. Before
   each facet, :func:`check_listed` reads the product again through the same
   catalog read as ``GET /crm/products``, and a product id that it does not
   list refuses (``unknown_product``).
3. **The opening.** ``ops_post_stock`` with kind ``opening``, through
   ``invoke._run_logic``: its flag, its org lock, its deadline, its write cap
   and its refusals all apply. A location with more lines than one posting
   holds (:data:`LINES_PER_POSTING`, each line is 3 writes) gets several
   postings, each labelled ``opening:<location id>:<n>``.

**Idempotent.** A second run finds each product by SKU, each facet by its
product, each location by its name, and each opening by the ledger: an
``opening`` entry for the item at the location. It writes nothing new.
The module chooses the ``posting_id`` of a posting (a UUID), so the loader
cannot set it. The check of the ledger stands in for it, and the ``source``
text holds the label. Each step commits on its own, so a run that stops half
way leaves whole products, facets, locations and postings. A second run
finds them and does only the rest.

**A dry run** reads only. It lists each product, facet, location and opening
entry, with the value in paise, and writes nothing.

**Money.** The ``rate`` column is rupees as decimal text with at most 2
places, or paise as a whole number with ``rate_in="paise"``. The module
stores paise.

The org and the member come from the caller (the CLI arguments), never from a
request. The org must be on ``OPS_APPS_ORGS`` and ``CRM_PRODUCTS_ORGS``.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Awaitable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from acb_common import get_logger, studio_query
from acb_common.app_manifests import crm_objects
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_fields import FieldError, RecordError
from acb_common.studio_manifest import parse_uses
from acb_common.studio_rules import MAX_WRITES_PER_BATCH, RuleViolation
from fastapi import HTTPException

from gateway.routes.crm import flags as crm_flags
from gateway.routes.crm import products as crm_products
from gateway.routes.studio import flags as studio_flags
from gateway.routes.studio import invoke
from gateway.studio import objects_store, packages_store
from gateway.studio.logic import ops_post_stock

_log = get_logger("gateway.studio.ops_opening_load")

LISTING = "operations"
ACTION = "post_stock"
ITEM, LOCATION, LEDGER = "item_stock", "location", "stock_ledger"
#: The writes of one line of an opening: the entry, the balance and the item total.
WRITES_PER_LINE = 3
#: The lines of one posting, so that it stays inside the write cap of a batch.
LINES_PER_POSTING = MAX_WRITES_PER_BATCH // WRITES_PER_LINE
#: The largest file, in bytes and in data rows.
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
_PAGE = 100
REQUIRED = ("sku", "name", "hsn_sac", "gst_rate", "unit", "location", "qty", "rate")
OPTIONAL = ("batch",)
_QTY_RE = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,3})?", re.ASCII)
_RUPEES_RE = re.compile(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", re.ASCII)
_PAISE_RE = re.compile(r"[0-9]{1,12}", re.ASCII)


class LoadRefused(Exception):
    """The loader refuses, and writes nothing more. *code* is a short word,
    *row* the data row (from 1) when one row is the cause. The text never
    echoes a cell."""

    def __init__(self, code: str, message: str, row: int | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.row = code, message, row

    def __str__(self) -> str:
        at = f" (row {self.row})" if self.row else ""
        return f"{self.code}{at}: {self.message}"


@dataclass(frozen=True)
class Row:
    """One data row of the file, checked."""

    line: int
    sku: str
    name: str
    hsn_sac: str
    gst_rate: str
    unit: str
    location: str
    qty: Decimal
    rate_minor: int
    batch: str | None


@dataclass
class Plan:
    """What a run did, or what a dry run would do. Each list holds one string
    for each step, with its state: ``create`` (new) or ``exists`` (found)."""

    products: list[dict[str, Any]] = field(default_factory=list)
    facets: list[dict[str, Any]] = field(default_factory=list)
    locations: list[dict[str, Any]] = field(default_factory=list)
    openings: list[dict[str, Any]] = field(default_factory=list)
    postings: list[dict[str, Any]] = field(default_factory=list)
    dry: bool = True

    def written(self) -> dict[str, int]:
        """The count of NEW records, by kind: products, facets, locations and postings."""
        new = {"products": self.products, "facets": self.facets,
               "locations": self.locations, "openings": self.openings}
        out = {k: sum(1 for x in v if x["state"] == "create") for k, v in new.items()}
        out["postings"] = len(self.postings)
        return out


# ── The file ──────────────────────────────────────────────────────────────


def parse(text: str, *, rate_in: str = "rupees") -> list[Row]:
    """The rows of the CSV *text*. Raises :class:`LoadRefused` for the first
    fault of the file or of a row. Nothing here touches a database."""
    if rate_in not in ("rupees", "paise"):
        raise LoadRefused("bad_option", "rate_in is rupees or paise.")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise LoadRefused("file_too_large", "The file is too large.")
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    try:
        header = [h.strip().lower() for h in next(reader)]
    except StopIteration:
        raise LoadRefused("empty_file", "The file has no header.") from None
    missing = [c for c in REQUIRED if c not in header]
    unknown = [c for c in header if c not in REQUIRED + OPTIONAL]
    if missing or unknown or len(set(header)) != len(header):
        raise LoadRefused("bad_header", "The header must hold: " + ", ".join(REQUIRED)
                          + " and may hold batch. Missing: " + (", ".join(missing) or "none")
                          + ". Unknown or repeated: " + (", ".join(unknown) or "none") + ".")
    rows: list[Row] = []
    for n, cells in enumerate((c for c in reader if any(x.strip() for x in c)), start=1):
        if n > MAX_ROWS:
            raise LoadRefused("too_many_rows", f"The file has more than {MAX_ROWS} rows.")
        if len(cells) != len(header):
            raise LoadRefused("bad_row", "The row has the wrong number of cells.", n)
        rows.append(_row(n, dict(zip(header, (c.strip() for c in cells), strict=True)), rate_in))
    if not rows:
        raise LoadRefused("empty_file", "The file has no data row.")
    _consistent(rows)
    return rows


def _row(n: int, c: dict[str, str], rate_in: str) -> Row:
    for key in ("sku", "name", "location"):
        if not c[key]:
            raise LoadRefused("bad_row", f"Column {key} is empty.", n)
    if not crm_objects.hsn_sac_ok(c["hsn_sac"]):
        raise LoadRefused("hsn_sac_invalid", crm_products.HSN_SAC_TEXT, n)
    if c["gst_rate"] not in crm_objects.GST_RATES:
        raise LoadRefused("gst_rate_invalid", "The GST rate is not on the pinned list.", n)
    if c["unit"] not in crm_objects.UQC_CODES:
        raise LoadRefused("unit_invalid", "The unit is not a GST unit code (UQC).", n)
    if not _QTY_RE.fullmatch(c["qty"]) or Decimal(c["qty"]) <= 0:
        raise LoadRefused("qty_invalid", "The qty is a number above 0 with at most 3 places.", n)
    if rate_in == "paise":
        if not _PAISE_RE.fullmatch(c["rate"]):
            raise LoadRefused("rate_invalid", "The rate is a whole number of paise.", n)
        minor = int(c["rate"])
    else:
        if not _RUPEES_RE.fullmatch(c["rate"]):
            raise LoadRefused("rate_invalid", "The rate is rupees with at most 2 places.", n)
        try:
            minor = int((Decimal(c["rate"]) * 100).to_integral_exact())
        except InvalidOperation:  # pragma: no cover - the pattern holds it
            raise LoadRefused("rate_invalid", "The rate is not a number.", n) from None
    if minor >= 10**12:
        raise LoadRefused("rate_invalid", "The rate is too large.", n)
    if c.get("batch"):
        # The batch record has no creating path in this slice, and an item that
        # tracks batches refuses in the module. A later slice loads batches.
        raise LoadRefused("batch_unsupported",
                          "Batch rows load from a later slice. Leave the batch cell empty.", n)
    return Row(n, c["sku"], c["name"], c["hsn_sac"], c["gst_rate"], c["unit"], c["location"],
               Decimal(c["qty"]), minor, None)


def _consistent(rows: list[Row]) -> None:
    """One SKU has one set of product facts. One SKU at one location is one row."""
    facts: dict[str, Row] = {}
    seen: set[tuple[str, str]] = set()
    for r in rows:
        first = facts.setdefault(r.sku, r)
        if (first.name, first.hsn_sac, first.gst_rate, first.unit) != (
                r.name, r.hsn_sac, r.gst_rate, r.unit):
            raise LoadRefused("sku_conflict", "One SKU has two sets of product facts.", r.line)
        if (r.sku, r.location) in seen:
            raise LoadRefused("duplicate_line", "One SKU twice at one location.", r.line)
        seen.add((r.sku, r.location))


# ── The seams ─────────────────────────────────────────────────────────────

_STORE_ERRORS = (objects_store.ObjectStoreError, packages_store.PackageStoreError, FieldError,
                 RuleViolation, RecordError, studio_query.QueryError)


async def _guard(call: Awaitable[Any], what: str, row: int | None = None) -> Any:
    """Await *call*. A refusal of a store, or of the product path, is a
    :class:`LoadRefused` that names *what* and the code, and no cell."""
    try:
        return await call
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        raise LoadRefused(str(detail.get("code") or f"http_{exc.status_code}"),
                          f"{what}: {detail.get('message') or 'refused'}", row) from None
    except _STORE_ERRORS as exc:
        raise LoadRefused(type(exc).__name__, f"{what}: the store refused it.", row) from None


def check_flags(org: str) -> None:
    """The org must be on ``OPS_APPS_ORGS`` and ``CRM_PRODUCTS_ORGS``. The
    module and the catalog are dark for any other org."""
    if not studio_flags.ops_apps_allowed(org):
        raise LoadRefused("org_not_open", "OPS_APPS_ORGS does not list this org.")
    if not crm_flags.products_allowed(org):
        raise LoadRefused("org_not_open", "CRM_PRODUCTS_ORGS does not list this org.")


@dataclass
class _World:
    """The reads of a run: the package, the products by SKU, the facets by
    product id, the locations by name."""

    package: packages_store.Package
    objects: dict[str, str]
    products: dict[str, objects_store.Record]
    facets: dict[str, objects_store.Record]
    locations: dict[str, objects_store.Record]


async def _all_records(db: Any, package_id: str, object_id: str, viewer: Viewer
                       ) -> list[objects_store.Record]:
    """Each record of the object, page by page, each id once."""
    out: dict[str, objects_store.Record] = {}
    offset = 0
    while True:
        page = await objects_store.query_records(
            db, package_id=package_id, object_id=object_id, viewer=viewer,
            limit=_PAGE, offset=offset)
        if page is None:
            raise LoadRefused("not_ready", "The listing has no such object.")
        out.update({r.id: r for r in page.records})
        if len(page.records) < _PAGE:
            return list(out.values())
        offset += _PAGE


class _Undo(Exception):
    """Roll a SAVEPOINT back."""


async def _products(db: Any, viewer: Viewer, dry: bool) -> dict[str, objects_store.Record]:
    """The products by SKU. The first read of an org makes the anchor of the
    system package ``crm``, as ``GET /crm/products`` does. A dry run reads in a
    SAVEPOINT that rolls back, so it writes nothing, not even that."""
    found: dict[str, objects_store.Record] = {}
    try:
        async with db.begin_nested():
            for r in await _guard(crm_products.read_products(db, viewer), "read the products"):
                found[str(r.data.get("sku"))] = r
            if dry:
                raise _Undo
    except _Undo:
        pass
    return found


def _product_id(record: objects_store.Record) -> str | None:
    value = record.data.get("product")
    return str(value["id"]) if isinstance(value, dict) and "id" in value else None


async def _read(db: Any, member: str, dry: bool) -> _World:
    viewer = Viewer(member)
    owned = [p for p in await packages_store.list_packages(db, member)
             if p.manifest.get("id") == LISTING]
    if len(owned) != 1:
        raise LoadRefused("no_listing", "The member must own exactly one operations app.")
    package = owned[0]
    objects: dict[str, str] = {}
    for name in (ITEM, LOCATION):
        found = await objects_store.get_object_by_name(db, name, package_id=package.id)
        if found is None:
            raise LoadRefused("no_listing", f"The operations app has no {name} object.")
        objects[name] = found.id
    products = await _products(db, viewer, dry)
    facets: dict[str, objects_store.Record] = {}
    for r in await _all_records(db, package.id, objects[ITEM], viewer):
        pid = _product_id(r)
        if pid is not None:
            facets[pid] = r
    locations = {str(r.data.get("name")): r
                 for r in await _all_records(db, package.id, objects[LOCATION], viewer)}
    return _World(package, objects, products, facets, locations)


async def check_listed(db: Any, member: str, product_id: str) -> None:
    """Refuse a product id that the catalog read of ``GET /crm/products`` does
    not list. The loader calls it before it writes a facet."""
    listed = {r.id for r in await _guard(
        crm_products.read_products(db, Viewer(member)), "read the products")}
    if product_id not in listed:
        raise LoadRefused("unknown_product", "The catalog does not list this product id.")


async def _opened(db: Any, world: _World, member: str, place_ids: list[str]
                  ) -> set[tuple[str, str]]:
    """The pairs ``(item id, location id)`` that the ledger holds an
    ``opening`` entry for. The ledger is read through its hot ``location_key``."""
    viewer = Viewer(member)
    found = await objects_store.get_object_by_name(db, LEDGER, package_id=world.package.id)
    if found is None:
        raise LoadRefused("no_listing", "The operations app has no stock_ledger object.")
    done: set[tuple[str, str]] = set()
    for place in place_ids:
        offset = 0
        while True:
            page = await objects_store.query_records(
                db, package_id=world.package.id, object_id=found.id, viewer=viewer,
                filter=[{"field": "location_key", "op": "eq", "value": place}],
                limit=_PAGE, offset=offset)
            if page is None:
                raise LoadRefused("not_ready", "The ledger is not readable.")
            for r in page.records:
                if r.data.get("kind") == "opening":
                    done.add((str(r.data.get("item_key")), place))
            if len(page.records) < _PAGE:
                break
            offset += _PAGE
    return done


# ── The run ───────────────────────────────────────────────────────────────


def _value(row: Row) -> int:
    """The value of an opening line in paise, as the module rounds it
    (half up on qty times rate)."""
    return int((row.qty * row.rate_minor).to_integral_value(rounding="ROUND_HALF_UP"))


async def load(org: str, member: str, rows: list[Row], *, dry_run: bool = True,
               checked: bool = True) -> Plan:
    """Load *rows* for the org *org* as *member*. A dry run reads only. A real
    run writes the missing products, facets and locations, then the missing
    openings. See the module text for the rules. *checked* False skips the
    flag check, for a test that sets the flags itself."""
    if checked:
        check_flags(org)
    token = bind_tenant(org)
    try:
        return await _load(org, member, rows, dry_run)
    finally:
        release_tenant(token)


async def _load(org: str, member: str, rows: list[Row], dry_run: bool) -> Plan:
    viewer = Viewer(member)
    plan = Plan(dry=dry_run)
    async with tenant_session(org) as db:
        world = await _read(db, member, dry_run)
    by_sku: dict[str, Row] = {}
    for r in rows:
        by_sku.setdefault(r.sku, r)
    # 1. The products, one transaction each.
    for sku, r in by_sku.items():
        found = world.products.get(sku)
        new = found is None
        if found is None:
            data = crm_products.product_data(crm_products.ProductIn(
                sku=sku, name=r.name, hsn_sac=r.hsn_sac, gst_rate=r.gst_rate, unit=r.unit))
            if not dry_run:
                async with tenant_session(org) as db:
                    found = await _guard(crm_products.add_product(db, viewer, data),
                                         "write a product", r.line)
                world.products[sku] = found
        plan.products.append({"sku": sku, "state": "create" if new else "exists",
                              "id": found.id if found else None, "name": r.name,
                              "hsn_sac": r.hsn_sac, "gst_rate": r.gst_rate, "unit": r.unit})
    # 2. The locations.
    for name in dict.fromkeys(r.location for r in rows):
        found = world.locations.get(name)
        new = found is None
        if found is None and not dry_run:
            found = await _create(org, member, world, LOCATION, {"name": name, "kind": "own"})
            world.locations[name] = found
        plan.locations.append({"name": name, "state": "create" if new else "exists",
                               "id": found.id if found else None})
    # 3. The facets.
    for sku, r in by_sku.items():
        product = world.products.get(sku)
        facet = world.facets.get(product.id) if product else None
        new = facet is None
        if facet is None and product is not None and not dry_run:
            async with tenant_session(org) as db:
                await check_listed(db, member, product.id)
            facet = await _create(org, member, world, ITEM, {
                "name": r.name, "product": {"id": product.id}, "kind": "raw",
                "base_unit": r.unit, "uqc": r.unit, "tracking": "none",
                "valuation": "moving_average"}, r.line)
            world.facets[product.id] = facet
        plan.facets.append({"sku": sku, "state": "create" if new else "exists",
                            "id": facet.id if facet else None, "product_id":
                            product.id if product else None})
    # 4. The openings, by location, chunks of LINES_PER_POSTING.
    place_ids = [x.id for x in world.locations.values()]
    async with tenant_session(org) as db:
        done = await _opened(db, world, member, place_ids) if place_ids else set()
    by_place: dict[str, list[tuple[Row, str | None, str | None]]] = {}
    for r in rows:
        product, place = world.products.get(r.sku), world.locations.get(r.location)
        facet = world.facets.get(product.id) if product else None
        item_id, place_id = (facet.id if facet else None), (place.id if place else None)
        state = "exists" if (item_id, place_id) in done else "create"
        plan.openings.append({
            "sku": r.sku, "location": r.location, "qty": str(r.qty), "rate_paise": r.rate_minor,
            "value_paise": _value(r), "state": state})
        if state == "create":
            by_place.setdefault(r.location, []).append((r, item_id, place_id))
    for name, lines in by_place.items():
        for n, at in enumerate(range(0, len(lines), LINES_PER_POSTING), start=1):
            chunk = lines[at:at + LINES_PER_POSTING]
            label = f"opening:{chunk[0][2] or name}:{n}"
            plan.postings.append({"label": label, "location": name, "lines": len(chunk)})
            if dry_run:
                continue
            await _post(org, member, world, label, [
                {"item": item, "location": place, "qty": str(r.qty),
                 "rate": {"minor": r.rate_minor, "currency": "INR"}}
                for r, item, place in chunk])
    _log.info("ops.opening_load", dry=dry_run, written=plan.written())
    return plan


async def _create(org: str, member: str, world: _World, name: str, data: dict[str, Any],
                  row: int | None = None) -> objects_store.Record:
    async with tenant_session(org) as db:
        made = await _guard(objects_store.create_record(
            db, member, world.objects[name], data, package_id=world.package.id,
            viewer=Viewer(member)), f"write a {name}", row)
    if made is None:
        raise LoadRefused("not_ready", f"The listing has no {name} object.", row)
    return made


async def _post(org: str, member: str, world: _World, label: str,
                lines: list[dict[str, Any]]) -> None:
    """One ``opening`` posting through ``ops_post_stock``, by the run path of
    the action door. The posting and the events of its records commit
    together or not at all."""
    ref = parse_uses(f"logic:{ops_post_stock.NAME}")
    out = invoke._Outcome(action=ACTION, uses=f"logic:{ops_post_stock.NAME}")
    body = json.dumps({"kind": "opening", "source": label, "lines": lines}).encode("utf-8")
    async with tenant_session(org) as db:
        await invoke._run_logic(db, member, world.package, ref, body, out, preview=False)
        _raise_if_refused(out, label)
    await invoke._emit_logic_events(out, org)


def _raise_if_refused(out: Any, label: str) -> None:
    """Map the outcome of ``_run_logic`` to a refusal. The session rolls back."""
    if out.refusal is not None:
        raise LoadRefused(str(out.refusal), f"The posting {label} was refused.")
    if out.object_missing:
        raise LoadRefused("object_missing", f"The posting {label} found no object.")
    if out.fail is not None:
        detail = out.fail.error.detail
        code = detail.get("code") if isinstance(detail, dict) else out.fail.reason
        raise LoadRefused(str(code or "refused"), f"The posting {label} was refused.")
    if not out.logic_writes:
        raise LoadRefused("no_writes", f"The posting {label} wrote nothing.")

