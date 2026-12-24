"""The posting module ``ops_post_stock`` (WS-OPS OPM-1c, ``operations_apps.md`` §5.6).

It is the only writer of ``stock_ledger``, ``stock_balance`` and
``item_valuation`` of the ``operations`` listing. It takes one posting::

    {kind, source?, key?, lines: [{item, location, qty, rate?, to_location?,
                                   direction?, batch?, serial?}], reverses?}

and proposes the ledger entries, the changed balance rows and the changed item
totals, in one batch. :mod:`gateway.studio.logic.stock_math` holds the
arithmetic, with no I/O.

**The steps.**

1. The input model checks the shape. Each refusal of it is ``bad_input``: a
   qty of 0 or less, a receipt with no rate, a currency other than INR, an
   adjustment with no ``direction``, a transfer with no ``to_location``.
   OPM-1e-3: ``PostInput._fits`` raises ``InputProblem``, so the refusal names
   the input of the line and gives the next step.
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

**The key (OPM-1e-1).** A posting may take a ``key``, a UUID. It becomes the
``posting_id``, in its lower-case form, so each spelling of one UUID gives one
id. The FIRST read, before the reference checks, reads the ledger by that
``posting_id``. No entry: the module posts as without a key. Entries found:
the module compares the signature of the input with that of the stored
entries (:func:`_signature`, :func:`_stored_signature`). Equal: a replay, with
no write. Other: ``bad_input``. A reversal takes no key (``bad_input``).

**The reply.** Each run that passes returns a ``ModuleResult`` with the reply
``{posting_id, replayed}``: ids and a flag, never a value.

The door takes the org lock before the run (``lock="org"``), so the reads and
the batch see one state. So two posts with one key at once give one posting:
the second reads the entries of the first. The rule ``group_sum_min`` of the ledger refuses
negative stock (422). The flag ``OPS_APPS_ORGS`` opens the module.
"""

from __future__ import annotations

import uuid
from collections import Counter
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
    InputProblem,
    LogicModule,
    ModuleRefused,
    ModuleResult,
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
#: The two keys of the reply (OPM-1e-1).
POSTING_ID, REPLAYED = "posting_id", "replayed"
#: The entry kind that a posting adds by itself, and a signature leaves out.
ROUNDING = "rounding"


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
    """One posting. ``reverses`` is the posting id that a reversal undoes.
    ``key`` (OPM-1e-1) is the posting id that the client chose, so a resend
    posts once. A reversal takes no key."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["opening", "receipt", "production_receipt", "issue", "consumption",
                  "adjustment", "transfer", "reversal"]
    source: str | None = Field(default=None, max_length=200)
    lines: list[PostLine] = Field(default_factory=list, max_length=MAX_WRITES_PER_BATCH)
    reverses: uuid.UUID | None = None
    key: uuid.UUID | None = None

    @model_validator(mode="after")
    def _fits(self) -> PostInput:
        """OPM-1e-3: each refusal names its input and gives the next step."""
        if self.kind == "reversal":
            if self.reverses is None:
                raise InputProblem(("reverses",), "A reversal needs the posting that it reverses.")
            if self.lines:
                raise InputProblem(("lines",), "A reversal takes no lines. Remove the lines.")
            if self.key is not None:
                raise InputProblem(("key",), "A reversal takes no key. Send it with no key.")
            return self
        if self.reverses is not None:
            raise InputProblem(("reverses",), "Only a reversal names a posting to reverse. "
                                              "Remove it.")
        if not self.lines:
            raise InputProblem(("lines",), "A posting needs at least one line. Add a line.")
        for i, line in enumerate(self.lines):
            _check_line(self.kind, i, line)
        return self


def _check_line(kind: str, i: int, line: PostLine) -> None:
    """OPM-1e-3: raise ``InputProblem`` for the first input of line *i* that does
    not fit the posting *kind*. The path names the input of the line."""
    adjustment = kind == "adjustment"
    inward = kind in sm.IN_KINDS or (adjustment and line.direction == "in")
    if adjustment and line.direction is None:
        raise InputProblem(("lines", i, "direction"),
                           "An adjustment line needs a direction. Choose in or out.")
    if not adjustment and line.direction is not None:
        raise InputProblem(("lines", i, "direction"),
                           "Only an adjustment line takes a direction. Clear it.")
    if inward and line.rate is None:
        raise InputProblem(("lines", i, "rate"),
                           "This line brings stock in, so it needs a rate. Enter the rate.")
    if not inward and line.rate is not None:
        raise InputProblem(("lines", i, "rate"),
                           "This line takes stock out, so it takes no rate. Clear the rate.")
    if kind == "transfer" and line.to_location is None:
        raise InputProblem(("lines", i, "to_location"),
                           "A transfer line needs a location to move the stock to.")
    if kind != "transfer" and line.to_location is not None:
        raise InputProblem(("lines", i, "to_location"),
                           "Only a transfer line takes a location to move to. Clear it.")
    if line.to_location == line.location:
        raise InputProblem(("lines", i, "to_location"),
                           "A transfer moves stock to another location. "
                           "Choose a different location.")
    if line.serial is not None:
        raise InputProblem(("lines", i, "serial"),
                           "Serial numbers do not post yet. Clear the serial number.")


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


async def _posting_rows(reader: Reader, posting_id: str) -> list[dict[str, Any]]:
    """The ledger entries of *posting_id*, by the hot ``posting_id``. A posting
    of a page or more of entries refuses with ``posting_too_large``."""
    rows = await reader(LEDGER, filter=[{"field": "posting_id", "op": "eq", "value": posting_id}],
                        limit=_PAGE)
    if len(rows) >= _PAGE:
        raise ModuleRefused(POSTING_TOO_LARGE)
    return rows


#: One entry of a signature: the entry kind, the item, the location, the
#: signed qty, the rate in paise of an inward entry (else None), the batch.
Sig = tuple[str, str | None, str | None, Decimal, int | None, str | None]


def _norm(q: Decimal) -> Decimal:
    return Decimal(str(q)).normalize()


def _inward(kind: str, direction: str | None) -> bool:
    return kind in sm.IN_KINDS or (kind == "adjustment" and direction == "in")


def _signature(inp: PostInput) -> Counter[Sig]:
    """The entries that the lines of *inp* give, as a multiset (OPM-1e-1). It
    follows the rules of ``stock_math.post`` with no state and no computed
    rate: a transfer gives two entries, and only an inward entry has a rate."""
    out: Counter[Sig] = Counter()
    for x in inp.lines:
        item, place = _id(x.item), _id(x.location)
        batch = None if x.batch is None else _id(x.batch)
        if inp.kind == "transfer":
            out[("transfer_out", item, place, _norm(-x.qty), None, batch)] += 1
            out[("transfer_in", item, _id(x.to_location),  # type: ignore[arg-type]
                 _norm(x.qty), None, batch)] += 1
        elif _inward(inp.kind, x.direction):
            out[(inp.kind, item, place, _norm(x.qty),
                 None if x.rate is None else x.rate.minor, batch)] += 1
        else:
            out[(inp.kind, item, place, _norm(-x.qty), None, batch)] += 1
    return out


def _stored_signature(rows: list[dict[str, Any]]) -> Counter[Sig]:
    """The signature of the stored entries of one posting. A ``rounding``
    entry comes from the state, not from a line, so it is left out."""
    out: Counter[Sig] = Counter()
    for row in rows:
        d = row["data"]
        kind = str(d.get("kind") or "")
        if kind == ROUNDING:
            continue
        qty = _norm(_qty(d.get("qty")))
        inward = kind in sm.IN_KINDS or (kind == "adjustment" and qty > 0)
        batch = d.get("batch")
        out[(kind, _key(d.get("item_key")), _key(d.get("location_key")), qty,
             _minor(d.get("rate")) if inward else None,
             _key(batch.get("id")) if isinstance(batch, dict) else None)] += 1
    return out


def _same_posting(inp: PostInput, rows: list[dict[str, Any]]) -> bool:
    """True when the stored *rows* are the posting of *inp*: the same
    multiset of entries, and the same ``source`` (an empty one is none)."""
    sources = {row["data"].get("source") or None for row in rows}
    return sources == {inp.source or None} and _signature(inp) == _stored_signature(rows)


async def _old_entries(reader: Reader, posting_id: str) -> list[sm.OldEntry]:
    rows = await _posting_rows(reader, posting_id)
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


async def run(inp: PostInput, reader: Reader) -> ModuleResult:
    """Propose the writes of the posting *inp*, with the reply
    ``{posting_id, replayed}``. See the module text."""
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
        if inp.key is None:
            posting_id = str(uuid.uuid4())
        else:
            # OPM-1e-1: the first read. A key that names a posting replays it,
            # or refuses when the posting differs.
            posting_id = _id(inp.key)
            stored = await _posting_rows(reader, posting_id)
            if stored:
                if not _same_posting(inp, stored):
                    raise ModuleRefused(BAD_INPUT)
                return ModuleResult([], {POSTING_ID: posting_id, REPLAYED: True})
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
    writes = _writes(result, state, posting_id=posting_id, source=inp.source, now=_now())
    return ModuleResult(writes, {POSTING_ID: posting_id, REPLAYED: False})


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
    reply_keys=frozenset({POSTING_ID, REPLAYED}),
)
