"""The posting module ``ops_post_stock`` (WS-OPS OPM-1c, ``operations_apps.md`` §5.6).

It is the only writer of ``stock_ledger``, ``stock_balance`` and
``item_valuation`` of the ``operations`` listing. It takes one posting::

    {kind, source?, lines: [{item, location, qty, rate?, to_location?,
                             direction?, batch?, serial?}], reverses?}

and proposes the ledger entries, the changed balance rows and the changed item
totals, in one batch. :mod:`gateway.studio.logic.stock_math` holds the
arithmetic, with no I/O.

**The steps.**

1. The input model checks the shape. Each refusal of it is ``bad_input``: a
   qty of 0 or less, a receipt with no rate, a currency other than INR, an
   adjustment with no ``direction``, a transfer with no ``to_location``.
2. ``reader.get`` reads each item and each location by id. A missing item is
   ``unknown_item`` and a missing location ``unknown_location``. A location
   whose kind is not ``own`` is ``location_kind``: v1 posts at own locations only.
   A batch must be of the item of its line, and an item that tracks batches
   needs one. Serial numbers refuse (``bad_input``) until a later slice.
3. The module reads the totals (``item_valuation``) and each balance row
   (``stock_balance``) of the items, by an equality filter on the hot
   ``item_key``.
4. ``stock_math`` computes the posting. A result of more than
   ``MAX_WRITES_PER_BATCH`` writes is ``posting_too_large``. A result that leaves
   an item with a value that its stock does not carry is ``reversal_blocked``.
5. The ids of the records, in their ``relation_key`` form, go to ``item_key``
   and ``location_key``, and ``<item>:<location>`` to ``balance_key``.

**A reversal** names the ``posting_id`` of another posting. The module reads its
entries by the hot ``posting_id`` and posts the negative of each, with
``reverses`` set. Its own posting id is ``<posting_id>:rev``, so a second
reversal of the same posting finds it and refuses with ``bad_input``. A
posting of reversals does not reverse.

The door takes the org lock before the run (``lock="org"``), so the reads and
the batch see one state. The rule ``group_sum_min`` of the ledger refuses
negative stock (422). The flag ``OPS_APPS_ORGS`` opens the module.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from acb_common.studio_rules import MAX_WRITES_PER_BATCH
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from gateway.studio.logic import (
    BAD_INPUT,
    LOCATION_KIND,
    LOCK_ORG,
    POSTING_TOO_LARGE,
    REVERSAL_BLOCKED,
    UNKNOWN_ITEM,
    UNKNOWN_LOCATION,
    LogicModule,
    ModuleRefused,
    ProposedWrite,
    Reader,
)
from gateway.studio.logic import stock_math as sm

__all__ = ["FLAG", "MODULE", "NAME", "PostInput", "run"]

NAME = "ops_post_stock"
#: The org setting that opens the module (``flags.ops_apps_allowed``).
FLAG = "OPS_APPS_ORGS"
LEDGER, BALANCE, VALUATION = "stock_ledger", "stock_balance", "item_valuation"
ITEM, LOCATION, BATCH = "item_stock", "location", "batch"
#: The kind of a location where v1 posts.
OWN = "own"
#: The suffix of the posting id of a reversal.
REV = ":rev"
#: The page of one read, and the values of one ``in`` filter.
_PAGE = 100


class Money(BaseModel):
    """A rate in paise, as the money field of the store holds it."""

    model_config = ConfigDict(extra="forbid")
    minor: StrictInt = Field(ge=0, lt=10**12)
    currency: Literal["INR"]


class PostLine(BaseModel):
    """One line of a posting. The ids are record ids."""

    model_config = ConfigDict(extra="forbid")
    item: uuid.UUID
    location: uuid.UUID
    qty: Decimal = Field(gt=0, lt=10**9, decimal_places=3)
    rate: Money | None = None
    to_location: uuid.UUID | None = None
    direction: Literal["in", "out"] | None = None
    batch: uuid.UUID | None = None
    serial: uuid.UUID | None = None


class PostInput(BaseModel):
    """One posting. ``reverses`` is the posting id that a reversal undoes."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["opening", "receipt", "production_receipt", "issue", "consumption",
                  "adjustment", "transfer", "reversal"]
    source: str | None = Field(default=None, max_length=200)
    lines: list[PostLine] = Field(default_factory=list, max_length=MAX_WRITES_PER_BATCH)
    reverses: uuid.UUID | None = None

    @model_validator(mode="after")
    def _fits(self) -> PostInput:
        if self.kind == "reversal":
            if self.reverses is None or self.lines:
                raise ValueError("A reversal takes reverses and no lines.")
            return self
        if self.reverses is not None or not self.lines:
            raise ValueError("A posting takes at least one line and no reverses.")
        for line in self.lines:
            adjustment = self.kind == "adjustment"
            inward = self.kind in sm.IN_KINDS or (adjustment and line.direction == "in")
            if adjustment != (line.direction is not None):
                raise ValueError("Only an adjustment takes a direction, and it needs one.")
            if inward != (line.rate is not None):
                raise ValueError("Each inward line takes a rate, and no other line does.")
            if (self.kind == "transfer") != (line.to_location is not None):
                raise ValueError("Only a transfer takes to_location, and it needs one.")
            if line.to_location == line.location:
                raise ValueError("A transfer goes to another location.")
            if line.serial is not None:
                raise ValueError("Serial numbers post from a later slice.")
        return self


def _id(value: uuid.UUID | str) -> str:
    """The ``relation_key`` form of a record id: the lower-case UUID."""
    return str(uuid.UUID(str(value)))


def _key(value: Any) -> str | None:
    """The ``relation_key`` form of a stored id, or None for a value that is no id."""
    try:
        return _id(str(value))
    except ValueError:
        return None


def _qty(value: Any) -> Decimal:
    if value is None or isinstance(value, bool):
        return Decimal(0)
    return Decimal(str(value))


def _minor(value: Any) -> int | None:
    if isinstance(value, dict) and isinstance(value.get("minor"), int):
        return int(value["minor"])
    return None


def _number(q: Decimal) -> int | float:
    """A qty as the number field of the store takes it."""
    return int(q) if q == q.to_integral_value() else float(q)


def _money(minor: int) -> dict[str, Any]:
    return {"minor": int(minor), "currency": "INR"}


async def _all(reader: Reader, name: str, key: str, values: Iterable[str],
               order: str) -> list[dict[str, Any]]:
    """Each record of *name* whose hot *key* is one of *values*, page by page,
    sorted by the hot unique key *order*, so no record shows on two pages."""
    wanted = sorted(set(values))
    out: list[dict[str, Any]] = []
    for at in range(0, len(wanted), _PAGE):
        chunk = wanted[at:at + _PAGE]
        offset = 0
        while True:
            page = await reader(name, filter=[{"field": key, "op": "in", "value": chunk}],
                                sort={"field": order, "dir": "asc"}, limit=_PAGE, offset=offset)
            out.extend(page)
            if len(page) < _PAGE:
                break
            offset += _PAGE
    return out


class _State:
    """The stored totals and balance rows of the items of a posting, with the
    record id of each row."""

    def __init__(self) -> None:
        self.totals: dict[str, sm.Totals] = {}
        self.total_ids: dict[str, str] = {}
        self.balances: dict[tuple[str, str], sm.Balance] = {}
        self.balance_ids: dict[tuple[str, str], str] = {}


async def _state(reader: Reader, items: Iterable[str]) -> _State:
    keys = sorted(set(items))
    state = _State()
    for row in await _all(reader, VALUATION, "item_key", keys, "item_key"):
        d = row["data"]
        item = str(d.get("item_key"))
        state.totals[item] = sm.Totals(on_hand=_qty(d.get("on_hand_qty")),
                                       value=_minor(d.get("stock_value")) or 0,
                                       avg_rate=_minor(d.get("avg_rate")))
        state.total_ids[item] = str(row["id"])
    for row in await _all(reader, BALANCE, "item_key", keys, "balance_key"):
        d = row["data"]
        at = (str(d.get("item_key")), str(d.get("location_key")))
        state.balances[at] = sm.Balance(qty=_qty(d.get("qty")), value=_minor(d.get("value")) or 0)
        state.balance_ids[at] = str(row["id"])
    return state


async def _check_refs(reader: Reader, lines: list[sm.Line]) -> None:
    """Each item and each location must exist, and each location is own.
    Repair round 1: an item that tracks batches needs a batch of that item on
    each line, and a batch must be of the item of its line. An item that tracks
    serial numbers refuses, because no path makes a serial record yet (§5.5)."""
    tracking: dict[str, Any] = {}
    for item in dict.fromkeys(line.item for line in lines):
        found = await reader.get(ITEM, item)
        if found is None:
            raise ModuleRefused(UNKNOWN_ITEM)
        tracking[item] = found["data"].get("tracking")
        if tracking[item] == "serial":
            raise ModuleRefused(BAD_INPUT)
    for line in lines:
        if line.batch is None:
            if tracking[line.item] == "batch":
                raise ModuleRefused(BAD_INPUT)
            continue
        batch = await reader.get(BATCH, line.batch)
        owner = None if batch is None else batch["data"].get("item")
        if not isinstance(owner, dict) or _key(owner.get("id")) != line.item:
            raise ModuleRefused(BAD_INPUT)
    places = [p for line in lines for p in (line.location, line.to_location) if p is not None]
    for place in dict.fromkeys(places):
        found = await reader.get(LOCATION, place)
        if found is None:
            raise ModuleRefused(UNKNOWN_LOCATION)
        if found["data"].get("kind") != OWN:
            raise ModuleRefused(LOCATION_KIND)


async def _old_entries(reader: Reader, posting_id: str) -> list[sm.OldEntry]:
    rows = await reader(LEDGER, filter=[{"field": "posting_id", "op": "eq", "value": posting_id}],
                        limit=_PAGE)
    if len(rows) >= _PAGE:
        raise ModuleRefused(POSTING_TOO_LARGE)
    old = []
    for row in sorted(rows, key=lambda r: str(r["data"].get("entry_no") or "")):
        d = row["data"]
        old.append(sm.OldEntry(id=str(row["id"]), item=str(d.get("item_key")),
                               location=str(d.get("location_key")), qty=_qty(d.get("qty")),
                               value=_minor(d.get("value")) or 0, rate=_minor(d.get("rate")),
                               kind=str(d.get("kind") or "")))
    return old


def _writes(result: sm.Result, state: _State, *, posting_id: str, source: str | None,
            now: str) -> list[ProposedWrite]:
    out: list[ProposedWrite] = []
    for e in result.entries:
        data: dict[str, Any] = {
            "posted_at": now, "item": {"id": e.item}, "location": {"id": e.location},
            "item_key": e.item, "location_key": e.location, "qty": _number(e.qty),
            "value": _money(e.value), "kind": e.kind, "posting_id": posting_id}
        if e.rate is not None:
            data["rate"] = _money(e.rate)
        if source:
            data["source"] = source
        for key in ("batch", "serial", "reverses"):
            if getattr(e, key) is not None:
                data[key] = {"id": getattr(e, key)}
        out.append(ProposedWrite(object=LEDGER, op="create", data=data))
    for (item, place), b in result.balances.items():
        values = {"qty": _number(b.qty), "value": _money(b.value)}
        rid = state.balance_ids.get((item, place))
        if rid is not None:
            out.append(ProposedWrite(object=BALANCE, op="update", id=rid, data=values))
        else:
            out.append(ProposedWrite(object=BALANCE, op="create", data={
                "item": {"id": item}, "location": {"id": place}, "item_key": item,
                "location_key": place, "balance_key": f"{item}:{place}", **values}))
    for item, t in result.totals.items():
        values = {"on_hand_qty": _number(t.on_hand), "stock_value": _money(t.value)}
        if t.avg_rate is not None:
            values["avg_rate"] = _money(t.avg_rate)
        rid = state.total_ids.get(item)
        if rid is not None:
            out.append(ProposedWrite(object=VALUATION, op="update", id=rid, data=values))
        else:
            out.append(ProposedWrite(object=VALUATION, op="create", data={
                "item": {"id": item}, "item_key": item, **values}))
    return out


def _now() -> str:
    return datetime.now(UTC).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


async def run(inp: PostInput, reader: Reader) -> list[ProposedWrite]:
    """Propose the writes of the posting *inp*. See the module text."""
    if inp.kind == "reversal":
        target = _id(inp.reverses)  # type: ignore[arg-type]
        posting_id = target + REV
        old = await _old_entries(reader, target)
        if not old or any(e.kind == "reversal" for e in old):
            raise ModuleRefused(BAD_INPUT)
        done = await reader(LEDGER, filter=[{"field": "posting_id", "op": "eq",
                                             "value": posting_id}], limit=1)
        if done:
            raise ModuleRefused(BAD_INPUT)
        state = await _state(reader, (e.item for e in old))
        result = sm.reverse(old, state.totals, state.balances)
    else:
        posting_id = str(uuid.uuid4())
        lines = [sm.Line(item=_id(x.item), location=_id(x.location), qty=x.qty,
                         rate=None if x.rate is None else x.rate.minor,
                         to_location=None if x.to_location is None else _id(x.to_location),
                         direction=x.direction,
                         batch=None if x.batch is None else _id(x.batch),
                         serial=None if x.serial is None else _id(x.serial))
                 for x in inp.lines]
        await _check_refs(reader, lines)
        state = await _state(reader, (x.item for x in lines))
        result = sm.post(inp.kind, lines, state.totals, state.balances)
    if result.writes > MAX_WRITES_PER_BATCH:
        raise ModuleRefused(POSTING_TOO_LARGE)
    if sm.unsound_items(result):
        # Repair round 1: the rule of the ledger sees the qty only. A value
        # that no stock carries refuses in v1 (§8.2).
        raise ModuleRefused(REVERSAL_BLOCKED)
    return _writes(result, state, posting_id=posting_id, source=inp.source, now=_now())


MODULE = LogicModule(
    name=NAME,
    input_model=PostInput,
    reads=frozenset({ITEM, LOCATION, BATCH, LEDGER, BALANCE, VALUATION}),
    writes=frozenset({(LEDGER, "create"), (BALANCE, "create"), (BALANCE, "update"),
                      (VALUATION, "create"), (VALUATION, "update")}),
    run=run,
    title="Post stock",
    lock=LOCK_ORG,
    flag=FLAG,
)
