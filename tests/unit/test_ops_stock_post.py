"""The posting module ``ops_post_stock``, the hermetic half (WS-OPS OPM-1c).

Spec: ``project-docs/specs/operations_apps.md`` §5.6, §8.2 and the §13 row
OPM-1c (task 4610). Code: ``gateway/studio/logic/stock_math.py`` (the pure
math), ``gateway/studio/logic/ops_post_stock.py`` (the module), the contract
of ``gateway/studio/logic/__init__.py`` and ``apply.py``, and the lock, the
flag and the deadline of ``gateway/routes/studio/invoke.py``. The R8 half is
``test_ops_stock_post_r8.py``.

This file proves:

a. The check of §8.2: 10 at ₹100 and 10 at ₹110 give a rate of ₹105, and an
   issue of 5 then posts -₹525. Each value rounds half-up to one paisa.
b. An item at an on-hand of 0 with a value left gets one ``rounding`` entry at
   each balance row with a rest.
c. A transfer moves one value between two rows and leaves the item totals.
d. A reversal returns the qty and the value.
e. Over a long run of postings, each balance row equals the sum of its ledger
   entries, and each item total equals the sum over its rows.
f. The writes of each line kind, and a posting of 50 writes passes while one
   of 51 refuses with ``posting_too_large``.
g. The input refusals (``bad_input``), and ``unknown_item``,
   ``unknown_location`` and ``location_kind``.
h. ``ModuleRefused`` takes only a code of its closed list.
i. A module under the org lock that passes its 2 s deadline refuses with 503
   ``store_busy`` before any write, and a read with no time left does too.
j. The flag: an org off ``OPS_APPS_ORGS`` gets ``source_not_open`` in
   ``_run_logic``, and the catalog leaves the module out.
k. The key (OPM-1e-1): a key sets the ``posting_id``, and its first read is the
   ledger by that id. The same lines replay with no write, in any line order
   and in any spelling of the UUID. Other lines, another ``source``, a key on
   a reversal and a key in the ``<id>:rev`` form refuse ``bad_input``. A
   replay through ``_run_logic`` writes the one call-level audit row with
   ``writes: 0`` and ``replayed: true``, and no event.

**The mutations (R7), each run alone on 2026-12-01.** M1: in ``stock_math.rhu``
use ``ROUND_HALF_EVEN``. ``test_half_up_rounding`` goes red. M2: in
``ops_post_stock.run`` drop the cap check. ``test_51_writes_refuse`` goes red.
M3: in ``invoke._run_logic`` drop the deadline check after the run.
``test_a_run_past_the_deadline_is_store_busy_before_a_write`` goes red. M4: in
``invoke._run_logic`` drop the module flag check.
``test_an_org_off_the_flag_gets_source_not_open_in_run_logic`` goes red.
M5 (OPM-1e-1): in ``ops_post_stock._same_posting`` return True. The test
``test_a_key_with_other_lines_or_another_source_refuses`` goes red.
M6 (OPM-1e-3, run 2026-12-04): in ``apply.run_module`` raise ``bad_input``
with no fields. ``test_a_receipt_with_no_rate_names_the_rate_of_its_line`` and
each case of ``test_each_bad_input_of_the_form_names_its_input`` go red.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import random
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_access import Viewer
from acb_common.studio_manifest import parse_uses
from acb_common.studio_rules import MAX_WRITES_PER_BATCH
from gateway.routes.studio import actions, flags, invoke
from gateway.studio import logic, objects_store
from gateway.studio.logic import apply as logic_apply
from gateway.studio.logic import ops_post_stock as ops
from gateway.studio.logic import stock_math as sm
from pydantic import BaseModel, ConfigDict

D = Decimal
I1, I2 = "item-1", "item-2"
L1, L2 = "loc-1", "loc-2"


# --- a. The check of §8.2 -------------------------------------------------------


def test_ten_at_100_and_ten_at_110_give_105_and_an_issue_of_5_posts_minus_525() -> None:
    one = sm.post("receipt", [sm.Line(I1, L1, D(10), rate=10000)], {}, {})
    assert one.totals[I1] == sm.Totals(D(10), 100000, 10000)
    two = sm.post("receipt", [sm.Line(I1, L1, D(10), rate=11000)], one.totals, one.balances)
    assert two.totals[I1] == sm.Totals(D(20), 210000, 10500)  # ₹105
    issue = sm.post("issue", [sm.Line(I1, L1, D(5))], two.totals, two.balances)
    (entry,) = issue.entries
    assert (entry.kind, entry.qty, entry.value, entry.rate) == ("issue", D(-5), -52500, 10500)
    assert issue.totals[I1] == sm.Totals(D(15), 157500, 10500)
    assert issue.balances[(I1, L1)] == sm.Balance(D(15), 157500)


def test_half_up_rounding() -> None:
    assert [sm.rhu(D(x)) for x in ("0.5", "1.5", "2.5", "2.49", "-0.5")] == [1, 2, 3, 2, -1]
    # 3 at 1 paisa plus 1 at 2 paise: 5 / 4 = 1.25 → 1. One unit out: 1.25 → 1.
    got = sm.post("receipt", [sm.Line(I1, L1, D(3), rate=1), sm.Line(I1, L1, D(1), rate=2)],
                  {}, {})
    assert got.totals[I1] == sm.Totals(D(4), 5, 1)
    # 1 at 1 paisa and 1 at 2 paise: 3 / 2 = 1.5 → 2, half-up.
    got = sm.post("receipt", [sm.Line(I1, L1, D(1), rate=1), sm.Line(I1, L1, D(1), rate=2)],
                  {}, {})
    assert got.totals[I1].avg_rate == 2
    out = sm.post("issue", [sm.Line(I1, L1, D(1))], got.totals, got.balances)
    assert out.entries[0].value == -2  # 1 x 3 / 2 = 1.5 → 2
    # A fraction of a unit: 0.333 at 1000 paise is 333 paise.
    frac = sm.post("receipt", [sm.Line(I1, L1, D("0.333"), rate=1000)], {}, {})
    assert frac.entries[0].value == 333


# --- b. The rounding entry ------------------------------------------------------


def test_an_item_at_zero_with_a_rest_gets_a_rounding_entry_at_each_row() -> None:
    a = sm.post("receipt", [sm.Line(I1, L1, D(3), rate=10)], {}, {})
    b = sm.post("receipt", [sm.Line(I1, L2, D(3), rate=11)], a.totals, a.balances)
    assert b.totals[I1] == sm.Totals(D(6), 63, 11)
    c = sm.post("issue", [sm.Line(I1, L1, D(3))], b.totals, _merge(a, b).balances)
    assert c.entries[0].value == -32  # 3 x 63 / 6 = 31.5 → 32
    rows = _merge(a, b, c).balances
    assert rows[(I1, L1)] == sm.Balance(D(0), -2)
    d = sm.post("issue", [sm.Line(I1, L2, D(3))], c.totals, rows)
    kinds = [(e.kind, e.location, e.qty, e.value) for e in d.entries]
    assert kinds == [("issue", L2, D(-3), -31), ("rounding", L1, D(0), 2),
                     ("rounding", L2, D(0), -2)]
    end = _merge(a, b, c, d)
    assert end.balances[(I1, L1)] == sm.Balance(D(0), 0)
    assert end.balances[(I1, L2)] == sm.Balance(D(0), 0)
    assert end.totals[I1].on_hand == 0 and end.totals[I1].value == 0
    # The rate keeps its last value at an on-hand of 0.
    assert end.totals[I1].avg_rate == 10
    # Writes: 3 ledger entries, 2 balance rows, 1 total.
    assert d.writes == 6


def test_one_location_never_needs_a_rounding_entry() -> None:
    a = sm.post("receipt", [sm.Line(I1, L1, D(3), rate=10), sm.Line(I1, L1, D(1), rate=11)],
                {}, {})
    state = a
    for qty in (1, 1, 2):
        nxt = sm.post("issue", [sm.Line(I1, L1, D(qty))], state.totals, state.balances)
        assert all(e.kind == "issue" for e in nxt.entries)
        state = _merge(state, nxt)
    assert state.balances[(I1, L1)] == sm.Balance(D(0), 0)


# --- c. Transfer ----------------------------------------------------------------


def test_a_transfer_moves_one_value_and_leaves_the_totals() -> None:
    a = sm.post("receipt", [sm.Line(I1, L1, D(3), rate=10), sm.Line(I1, L1, D(1), rate=11)],
                {}, {})
    t = sm.post("transfer", [sm.Line(I1, L1, D(1), to_location=L2)], a.totals, a.balances)
    out, into = t.entries
    assert (out.kind, out.qty, into.kind, into.qty) == ("transfer_out", D(-1), "transfer_in", D(1))
    assert out.value == -into.value == -10  # 41 / 4 = 10.25 → 10
    assert t.totals == {} and t.writes == 4
    with pytest.raises(ValueError):
        sm.post("transfer", [sm.Line(I1, L1, D(1), to_location=L1)], a.totals, a.balances)


# --- d. Reversal ----------------------------------------------------------------


def test_a_reversal_returns_the_qty_and_the_value() -> None:
    a = sm.post("receipt", [sm.Line(I1, L1, D(10), rate=10000)], {}, {})
    b = sm.post("receipt", [sm.Line(I1, L1, D(10), rate=11000)], a.totals, a.balances)
    state = _merge(a, b)
    old = [sm.OldEntry(id="e2", item=e.item, location=e.location, qty=e.qty, value=e.value,
                       rate=e.rate, kind=e.kind) for e in b.entries]
    r = sm.reverse(old, state.totals, state.balances)
    (entry,) = r.entries
    assert (entry.kind, entry.qty, entry.value, entry.reverses) == ("reversal", D(-10), -110000,
                                                                     "e2")
    assert r.totals[I1] == sm.Totals(D(10), 100000, 10000)
    assert r.balances[(I1, L1)] == sm.Balance(D(10), 100000)


def test_a_reversal_of_a_transfer_leaves_the_totals_and_refuses_a_reversal() -> None:
    a = sm.post("receipt", [sm.Line(I1, L1, D(4), rate=10)], {}, {})
    t = sm.post("transfer", [sm.Line(I1, L1, D(1), to_location=L2)], a.totals, a.balances)
    state = _merge(a, t)
    old = [sm.OldEntry(id=f"t{i}", item=e.item, location=e.location, qty=e.qty, value=e.value,
                       kind=e.kind) for i, e in enumerate(t.entries)]
    r = sm.reverse(old, state.totals, state.balances)
    assert r.totals == {} and r.writes == 4
    end = _merge(state, r)
    assert end.balances[(I1, L1)] == sm.Balance(D(4), 40)
    assert end.balances[(I1, L2)] == sm.Balance(D(0), 0)
    with pytest.raises(ValueError):
        sm.reverse([dataclasses.replace(old[0], kind="reversal")], state.totals, state.balances)


# --- e. Each balance row equals the ledger sum ------------------------------------


def test_each_balance_row_equals_the_ledger_sum_over_a_long_run() -> None:
    rng = random.Random(4610)
    items, places = ["i1", "i2", "i3"], ["l1", "l2", "l3"]
    state = sm.Result()
    ledger: list[sm.Entry] = []
    for _ in range(400):
        kind = rng.choice(["receipt", "issue", "transfer", "adjustment", "reversal"])
        item, place = rng.choice(items), rng.choice(places)
        held = state.balances.get((item, place), sm.Balance())
        if kind == "reversal":
            if not ledger or ledger[-1].kind == "reversal":
                continue
            last = ledger[-1]
            res = sm.reverse([sm.OldEntry(id="x", item=last.item, location=last.location,
                                          qty=last.qty, value=last.value, kind=last.kind)],
                             state.totals, state.balances)
            if any(b.qty < 0 for b in res.balances.values()):
                continue
        elif kind == "receipt" or (kind == "adjustment" and held.qty == 0):
            res = sm.post("receipt", [sm.Line(item, place, D(rng.randint(1, 9)),
                                              rate=rng.randint(1, 99999))],
                          state.totals, state.balances)
        elif held.qty <= 0:
            continue
        else:
            qty = D(rng.randint(1, int(held.qty)))
            line = sm.Line(item, place, qty, to_location=rng.choice(
                [p for p in places if p != place]) if kind == "transfer" else None,
                direction="out" if kind == "adjustment" else None)
            res = sm.post(kind, [line], state.totals, state.balances)
        ledger.extend(res.entries)
        state = _merge(state, res)
    sums: dict[tuple[str, str], list[Any]] = {}
    for e in ledger:
        s = sums.setdefault((e.item, e.location), [D(0), 0])
        s[0] += e.qty
        s[1] += e.value
    assert len(ledger) > 300
    for key, b in state.balances.items():
        assert [b.qty, b.value] == sums[key], key
        assert b.qty >= 0, key
    for item, t in state.totals.items():
        rows = [b for (i, _), b in state.balances.items() if i == item]
        assert t.on_hand == sum(b.qty for b in rows)
        assert t.value == sum(b.value for b in rows)
        if t.on_hand == 0:
            assert t.value == 0 and all(b.value == 0 for b in rows)


def _merge(*parts: sm.Result) -> sm.Result:
    out = sm.Result()
    for p in parts:
        out.balances.update(p.balances)
        out.totals.update(p.totals)
    return out


# --- f. The writes and the cap through the module --------------------------------


class Mem:
    """The records of a package in memory, with the two reads of a reader."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, dict[str, Any]]] = {
            n: {} for n in ("item_stock", "location", "stock_ledger", "stock_balance",
                            "item_valuation", "batch")}
        self.reads = 0
        self.no = 0

    async def __call__(self, name: str, *, filter: Any = None, sort: Any = None,
                       limit: Any = None, offset: Any = None) -> list[dict[str, Any]]:
        self.reads += 1
        rows = list(self.rows[name].values())
        for c in filter or []:
            f, op, v = c["field"], c["op"], c["value"]
            rows = [r for r in rows if (r["data"].get(f) == v if op == "eq"
                                        else r["data"].get(f) in v)]
        if sort:
            rows.sort(key=lambda r: str(r["data"].get(sort["field"])))
        start = offset or 0
        return copy.deepcopy(rows[start:start + (limit or 25)])

    async def get(self, name: str, rid: str) -> dict[str, Any] | None:
        self.reads += 1
        found = self.rows[name].get(rid)
        return None if found is None else copy.deepcopy(found)

    def add(self, name: str, data: dict[str, Any]) -> str:
        rid = str(uuid.uuid4())
        if name == "stock_ledger":
            self.no += 1
            data = {**data, "entry_no": f"SL-{self.no:06d}"}
        self.rows[name][rid] = {"id": rid, "data": dict(data)}
        return rid

    def apply(self, writes: list[logic.ProposedWrite]) -> None:
        for w in writes:
            if w.op == "create":
                self.add(w.object, dict(w.data or {}))
            else:
                self.rows[w.object][str(w.id)]["data"].update(w.data or {})


def _world(items: int = 1, places: int = 2, kind: str = "own") -> tuple[Mem, list[str], list[str]]:
    mem = Mem()
    its = [mem.add("item_stock", {"name": f"Item {i}"}) for i in range(items)]
    locs = [mem.add("location", {"name": f"Place {i}", "kind": kind}) for i in range(places)]
    return mem, its, locs


def _result(body: dict[str, Any], mem: Mem) -> logic.ModuleResult:
    got = asyncio.run(ops.run(ops.PostInput.model_validate(body), mem))
    assert type(got) is logic.ModuleResult
    return got


def _run(body: dict[str, Any], mem: Mem) -> list[logic.ProposedWrite]:
    return _result(body, mem).writes


def _rate(minor: int) -> dict[str, Any]:
    return {"minor": minor, "currency": "INR"}


def test_the_module_posts_the_check_of_section_8_2_in_paise() -> None:
    mem, (item,), (loc, _) = _world()
    for rate in (10000, 11000):
        writes = _run({"kind": "receipt", "lines": [
            {"item": item, "location": loc, "qty": 10, "rate": _rate(rate)}]}, mem)
        assert [(w.object, w.op) for w in writes] == [
            ("stock_ledger", "create"), ("stock_balance", "create" if rate == 10000 else "update"),
            ("item_valuation", "create" if rate == 10000 else "update")]
        mem.apply(writes)
    (val,) = mem.rows["item_valuation"].values()
    assert val["data"]["avg_rate"] == _rate(10500) and val["data"]["on_hand_qty"] == 20
    writes = _run({"kind": "issue", "lines": [{"item": item, "location": loc, "qty": 5}]}, mem)
    entry = writes[0].data
    assert entry is not None
    assert (entry["kind"], entry["qty"], entry["value"]) == ("issue", -5, _rate(-52500))
    assert entry["item_key"] == item and entry["location_key"] == loc
    assert entry["item"] == {"id": item}
    mem.apply(writes)
    (bal,) = mem.rows["stock_balance"].values()
    assert bal["data"]["balance_key"] == f"{item}:{loc}"
    assert bal["data"]["qty"] == 15 and bal["data"]["value"] == _rate(157500)


def test_the_keys_take_the_relation_key_form_of_the_id() -> None:
    mem, (item,), (loc, _) = _world()
    writes = _run({"kind": "receipt", "lines": [
        {"item": item.upper(), "location": loc.upper(), "qty": 1, "rate": _rate(5)}]}, mem)
    assert writes[0].data["item_key"] == item and writes[0].data["location_key"] == loc  # type: ignore[index]


def _receipts(mem: Mem, its: list[str], locs: list[str], n: int, extra: int = 0) -> dict:
    lines = [{"item": its[i], "location": locs[0], "qty": 1, "rate": _rate(100)}
             for i in range(n)]
    lines += [{"item": its[0], "location": locs[1], "qty": 1, "rate": _rate(100)}
              for _ in range(extra)]
    return {"kind": "receipt", "lines": lines}


def test_the_writes_of_each_line_kind() -> None:
    mem, its, locs = _world(items=2, places=2)
    assert len(_run(_receipts(mem, its, locs, 1), mem)) == 3
    mem.apply(_run(_receipts(mem, its, locs, 2), mem))
    assert len(_run({"kind": "issue", "lines": [
        {"item": its[0], "location": locs[0], "qty": 1}]}, mem)) == 3
    assert len(_run({"kind": "adjustment", "lines": [
        {"item": its[0], "location": locs[0], "qty": 1, "direction": "out"}]}, mem)) == 3
    assert len(_run({"kind": "transfer", "lines": [
        {"item": its[0], "location": locs[0], "qty": 1, "to_location": locs[1]}]}, mem)) == 4
    # Two lines on one row share one balance write and one total write.
    assert len(_run({"kind": "receipt", "lines": [
        {"item": its[0], "location": locs[0], "qty": 1, "rate": _rate(1)}] * 2}, mem)) == 4


def test_a_posting_of_50_writes_passes() -> None:
    mem, its, locs = _world(items=17, places=2)
    # 16 new items at one place (48 writes), and one more row of the first item (2).
    writes = _run(_receipts(mem, its, locs, 16, extra=1), mem)
    assert len(writes) == MAX_WRITES_PER_BATCH == 50


def test_51_writes_refuse() -> None:
    mem, its, locs = _world(items=17, places=2)

    async def go() -> Any:
        return await logic_apply.run_module(
            None, module=ops.MODULE, body=_receipts(mem, its, locs, 17), package_id="p",
            viewer=Viewer("ana@ops.test"), store=_MemStore(mem))

    with pytest.raises(logic_apply.LogicRefused) as err:
        asyncio.run(go())
    assert err.value.code == "posting_too_large"
    assert "50" in err.value.message


class _MemStore:
    """The two store reads that the reader of ``apply.py`` makes, over :class:`Mem`."""

    def __init__(self, mem: Mem) -> None:
        self.mem = mem
        self.budgets: list[float | None] = []

    async def get_object_by_name(self, db: Any, name: str, *, package_id: str) -> Any:
        return SimpleNamespace(id=name, name=name)

    async def query_records(self, db: Any, *, object_id: str, budget_s: float | None = None,
                            filter: Any = None, sort: Any = None, limit: Any = None,
                            offset: Any = None, **kw: Any) -> Any:
        self.budgets.append(budget_s)
        rows = await self.mem(object_id, filter=filter, sort=sort, limit=limit, offset=offset)
        return SimpleNamespace(records=[SimpleNamespace(id=r["id"], data=r["data"])
                                        for r in rows])

    async def get_record(self, db: Any, object_id: str, record_id: str, **kw: Any) -> Any:
        found = await self.mem.get(object_id, record_id)
        return None if found is None else SimpleNamespace(id=found["id"], data=found["data"])


# --- g. The input refusals and the references -------------------------------------


def _refusal(body: dict[str, Any], mem: Mem) -> str:
    async def go() -> Any:
        return await logic_apply.run_module(
            None, module=ops.MODULE, body=body, package_id="p", viewer=Viewer("a@ops.test"),
            store=_MemStore(mem))

    with pytest.raises(logic_apply.LogicRefused) as err:
        asyncio.run(go())
    return err.value.code


@pytest.mark.parametrize("line,kind", [
    ({"qty": 0, "rate": _rate(1)}, "receipt"),
    ({"qty": -1, "rate": _rate(1)}, "receipt"),
    ({"qty": 1}, "receipt"),
    ({"qty": 1, "rate": {"minor": 1, "currency": "USD"}}, "receipt"),
    ({"qty": 1, "rate": {"minor": 1.5, "currency": "INR"}}, "receipt"),
    ({"qty": "0.0001", "rate": _rate(1)}, "receipt"),
    ({"qty": 1, "rate": _rate(1)}, "issue"),
    ({"qty": 1}, "adjustment"),
    ({"qty": 1, "direction": "in"}, "adjustment"),
    ({"qty": 1}, "transfer"),
    ({"qty": 1, "direction": "out"}, "issue"),
    ({"qty": 1}, "nonsense"),
], ids=["zero", "negative", "no-rate", "usd", "half-paisa", "four-places", "rate-on-issue",
        "no-direction", "adjust-in-no-rate", "no-to", "direction-on-issue", "bad-kind"])
def test_a_bad_input_is_bad_input(line: dict[str, Any], kind: str) -> None:
    mem, (item,), (loc, _) = _world()
    body = {"kind": kind, "lines": [{"item": item, "location": loc, **line}]}
    assert _refusal(body, mem) == "bad_input"


def test_a_bad_shape_is_bad_input() -> None:
    mem, _, (loc, _) = _world()
    assert _refusal({"kind": "receipt", "lines": []}, mem) == "bad_input"
    assert _refusal({"kind": "reversal"}, mem) == "bad_input"
    assert _refusal({"kind": "issue", "lines": [{"item": "x", "location": loc, "qty": 1}]},
                    mem) == "bad_input"
    assert _refusal({"kind": "reversal", "reverses": str(uuid.uuid4())}, mem) == "bad_input"


def test_an_unknown_item_or_location_and_a_kind_that_is_not_own_refuse() -> None:
    mem, (item,), (loc, _) = _world()
    line = {"qty": 1, "rate": _rate(1)}
    assert _refusal({"kind": "receipt", "lines": [
        {"item": str(uuid.uuid4()), "location": loc, **line}]}, mem) == "unknown_item"
    assert _refusal({"kind": "receipt", "lines": [
        {"item": item, "location": str(uuid.uuid4()), **line}]}, mem) == "unknown_location"
    # An item id is not a location id.
    assert _refusal({"kind": "receipt", "lines": [
        {"item": item, "location": item, **line}]}, mem) == "unknown_location"
    for kind in ("in_transit", "job_worker", "quarantine", "scrap"):
        other, (it,), (lc, _) = _world(kind=kind)
        assert _refusal({"kind": "receipt", "lines": [
            {"item": it, "location": lc, **line}]}, other) == "location_kind"
    mem.add("location", {"name": "Transit", "kind": "in_transit"})
    transit = next(r["id"] for r in mem.rows["location"].values()
                   if r["data"]["kind"] == "in_transit")
    assert _refusal({"kind": "transfer", "lines": [
        {"item": item, "location": loc, "qty": 1, "to_location": transit}]},
        mem) == "location_kind"


def test_the_module_reversal_returns_the_posting_and_refuses_a_second() -> None:
    mem, (item,), (loc, _) = _world()
    mem.apply(_run({"kind": "receipt", "lines": [
        {"item": item, "location": loc, "qty": 4, "rate": _rate(250)}]}, mem))
    posting = next(iter(mem.rows["stock_ledger"].values()))["data"]["posting_id"]
    writes = _run({"kind": "reversal", "reverses": posting, "source": "test:1"}, mem)
    entry = writes[0].data
    assert entry is not None
    assert (entry["kind"], entry["qty"], entry["value"]) == ("reversal", -4, _rate(-1000))
    assert entry["posting_id"] == posting + ops.REV and entry["source"] == "test:1"
    first = next(iter(mem.rows["stock_ledger"]))
    assert entry["reverses"] == {"id": first}
    mem.apply(writes)
    (bal,) = mem.rows["stock_balance"].values()
    assert bal["data"]["qty"] == 0 and bal["data"]["value"] == _rate(0)
    assert _refusal({"kind": "reversal", "reverses": posting}, mem) == "bad_input"


# --- Repair round 1: a reversal that leaves a value with no stock (MAJOR) ----------


def test_a_reversal_that_leaves_a_negative_value_is_unsound() -> None:
    """10 at ₹100 and 10 at ₹1,000, an issue of 5, then a reversal of the second
    receipt: 5 on hand at -175000 paise. ``group_sum_min`` sees the qty only."""
    a = sm.post("receipt", [sm.Line(I1, L1, D(10), rate=10000)], {}, {})
    b = sm.post("receipt", [sm.Line(I1, L1, D(10), rate=100000)], a.totals, a.balances)
    state = _merge(a, b)
    c = sm.post("issue", [sm.Line(I1, L1, D(5))], state.totals, state.balances)
    state = _merge(state, c)
    (entry,) = b.entries
    old = [sm.OldEntry(id="r2", item=I1, location=L1, qty=entry.qty, value=entry.value,
                       rate=entry.rate, kind=entry.kind)]
    r = sm.reverse(old, state.totals, state.balances)
    assert r.totals[I1] == sm.Totals(D(5), -175000, -35000)
    assert sm.unsound_items(r) == [I1]
    # A sound posting names no item.
    assert sm.unsound_items(a) == [] and sm.unsound_items(c) == []
    assert sm.unsound_items(sm.Result(totals={I1: sm.Totals(D(0), 3, 1)})) == [I1]


def test_the_module_refuses_that_reversal_with_reversal_blocked() -> None:
    mem, (item,), (loc, _) = _world()
    for rate in (10000, 100000):
        mem.apply(_run({"kind": "receipt", "lines": [
            {"item": item, "location": loc, "qty": 10, "rate": _rate(rate)}]}, mem))
    second = list(mem.rows["stock_ledger"].values())[1]["data"]["posting_id"]
    mem.apply(_run({"kind": "issue", "lines": [{"item": item, "location": loc, "qty": 5}]}, mem))
    assert _refusal({"kind": "reversal", "reverses": second}, mem) == "reversal_blocked"


# --- Repair round 1: batch and serial -------------------------------------------


def _tracked(tracking: str) -> tuple[Mem, str, str]:
    mem = Mem()
    item = mem.add("item_stock", {"name": "Resin", "tracking": tracking})
    loc = mem.add("location", {"name": "Main", "kind": "own"})
    return mem, item, loc


def test_a_batch_must_exist_and_belong_to_the_item() -> None:
    mem, item, loc = _tracked("batch")
    other = mem.add("item_stock", {"name": "Other", "tracking": "batch"})
    mine = mem.add("batch", {"item": {"id": item}, "batch_no": "B1"})
    theirs = mem.add("batch", {"item": {"id": other}, "batch_no": "B2"})
    line = {"item": item, "location": loc, "qty": 1, "rate": _rate(5)}
    assert _refusal({"kind": "receipt", "lines": [line]}, mem) == "bad_input"
    for bad in (str(uuid.uuid4()), theirs):
        assert _refusal({"kind": "receipt", "lines": [{**line, "batch": bad}]},
                        mem) == "bad_input"
    writes = _run({"kind": "receipt", "lines": [{**line, "batch": mine.upper()}]}, mem)
    assert writes[0].data["batch"] == {"id": mine}  # type: ignore[index]


def test_a_serial_refuses_for_now() -> None:
    mem, item, loc = _tracked("serial")
    line = {"item": item, "location": loc, "qty": 1, "rate": _rate(5)}
    assert _refusal({"kind": "receipt", "lines": [line]}, mem) == "bad_input"
    mem2, item2, loc2 = _tracked("none")
    assert _refusal({"kind": "receipt", "lines": [
        {"item": item2, "location": loc2, "qty": 1, "rate": _rate(5),
         "serial": str(uuid.uuid4())}]}, mem2) == "bad_input"


# --- h. ModuleRefused -----------------------------------------------------------


def test_module_refused_takes_only_a_code_of_its_closed_list() -> None:
    assert frozenset({"posting_too_large", "bad_input", "unknown_item", "unknown_location",
                      "location_kind", "reversal_blocked"}) == logic.MODULE_CODES
    with pytest.raises(ValueError):
        logic.ModuleRefused("store_busy")

    async def forged(inp: Any, reader: Any) -> Any:
        err = logic.ModuleRefused("bad_input")
        err.code = "SECRET"
        raise err

    module = dataclasses.replace(ops.MODULE, run=forged, name="t")
    with pytest.raises(logic_apply.LogicRefused) as caught:
        asyncio.run(logic_apply.run_module(None, module=module, body={"kind": "reversal",
                                           "reverses": str(uuid.uuid4())}, package_id="p",
                                           viewer=Viewer("a@ops.test"), store=_MemStore(Mem())))
    assert caught.value.code == "logic_failed"


def test_each_module_code_is_a_422_with_its_code_and_a_fixed_text() -> None:
    for code in logic.MODULE_CODES:
        out = invoke._Outcome(action="post_stock")
        invoke._logic_refused(out, logic_apply.LogicRefused(code))
        assert out.fail is not None and out.fail.error.status_code == 422
        assert out.fail.error.detail["code"] == code
        assert out.fail.error.detail["message"] == logic_apply._TEXTS[code]


def _refusal_detail(body: dict[str, Any], mem: Mem) -> dict[str, Any]:
    """The 422 body that the door sends for a refused *body* (OPM-1e-3)."""
    async def go() -> Any:
        return await logic_apply.run_module(
            None, module=ops.MODULE, body=body, package_id="p", viewer=Viewer("a@ops.test"),
            store=_MemStore(mem))

    with pytest.raises(logic_apply.LogicRefused) as err:
        asyncio.run(go())
    out = invoke._Outcome(action="post_stock")
    invoke._logic_refused(out, err.value)
    assert out.fail is not None and out.fail.error.status_code == 422
    detail = out.fail.error.detail
    assert detail["code"] == "bad_input"
    return detail


def test_a_receipt_with_no_rate_names_the_rate_of_its_line() -> None:
    """OPM-1e-3. Mutation M6: raise a plain ValueError in ``PostInput._fits`` for
    the rate. The field list goes empty, and this test goes red."""
    mem, (item,), (loc, _) = _world()
    good = {"item": item, "location": loc, "qty": 1, "rate": _rate(100)}
    detail = _refusal_detail({"kind": "receipt", "lines": [
        good, {"item": item, "location": loc, "qty": 2}]}, mem)
    text = "This line brings stock in, so it needs a rate. Enter the rate."
    assert detail["fieldErrors"] == [{"field": "lines.1.rate", "message": text}]
    assert detail["message"] == f"Line 2: {text}"
    assert detail["message"] != logic_apply._TEXTS["bad_input"]


@pytest.mark.parametrize("body,field", [
    ({"kind": "transfer", "lines": [{"qty": 1, "to_location": "SAME"}]}, "lines.0.to_location"),
    ({"kind": "receipt", "lines": [{"qty": "1.2345", "rate": _rate(1)}]}, "lines.0.qty"),
    ({"kind": "receipt", "source": "s" * 201, "lines": [{"qty": 1, "rate": _rate(1)}]},
     "source"),
    ({"kind": "receipt", "lines": [{"qty": 1, "rate": {"minor": 1, "currency": "USD"}}]},
     "lines.0.rate"),
    ({"kind": "adjustment", "lines": [{"qty": 1, "direction": "out", "rate": _rate(1)}]},
     "lines.0.rate"),
    ({"kind": "adjustment", "lines": [{"qty": 1}]}, "lines.0.direction"),
    ({"kind": "transfer", "lines": [{"qty": 1}]}, "lines.0.to_location"),
    ({"kind": "issue", "lines": [{"qty": 1, "rate": _rate(1)}]}, "lines.0.rate"),
    ({"kind": "receipt", "lines": []}, "lines"),
    ({"kind": "reversal"}, "reverses"),
], ids=["same-location", "four-places", "long-source", "usd", "rate-on-adjust-out",
        "no-direction", "no-to", "rate-on-issue", "no-lines", "no-reverses"])
def test_each_bad_input_of_the_form_names_its_input(body: dict[str, Any], field: str) -> None:
    """OPM-1e-3. Each case that sent the one fixed sentence now names its input. The
    text is fixed and never holds a value of the body."""
    mem, (item,), (loc, _) = _world()
    lines = [{"item": item, "location": loc, **{k: (loc if v == "SAME" else v)
                                                for k, v in ln.items()}}
             for ln in body.get("lines", [])]
    detail = _refusal_detail({**body, **({"lines": lines} if "lines" in body else {})}, mem)
    assert [e["field"] for e in detail["fieldErrors"]] == [field]
    for value in (item, loc, "1.2345", "s" * 201, "USD"):
        assert value not in str(detail)


def test_the_module_is_registered_with_its_lock_and_flag() -> None:
    assert logic.MODULES == {"ops_post_stock": ops.MODULE}
    assert (ops.MODULE.lock, ops.MODULE.flag) == ("org", "OPS_APPS_ORGS")
    assert ops.MODULE.writes == {("stock_ledger", "create"), ("stock_balance", "create"),
                                 ("stock_balance", "update"), ("item_valuation", "create"),
                                 ("item_valuation", "update")}
    with pytest.raises(ValueError):
        dataclasses.replace(ops.MODULE, lock="table")


def test_the_math_module_is_pure() -> None:
    from pathlib import Path

    text = Path(sm.__file__).read_text(encoding="utf-8")
    for word in ("import gateway", "from gateway", "sqlalchemy", "httpx", "import datetime",
                 "from datetime", "import time", "asyncio", "import random", "import os",
                 "open("):
        assert word not in text, word


# --- i. The deadline ------------------------------------------------------------


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _slow(clock: _Clock, step: float, reads: int = 0) -> logic.LogicModule:
    async def run(inp: Any, reader: Any) -> list[logic.ProposedWrite]:
        for _ in range(reads):
            clock.now += step
            await reader("visit")
        clock.now += step
        return [logic.ProposedWrite(object="visit", op="create", data={"site": "x"})]

    return logic.LogicModule(
        name="test_slow", input_model=Empty, reads=frozenset({"visit"}),
        writes=frozenset({("visit", "create")}), run=run, lock="org")


@pytest.fixture
def door(monkeypatch):
    """``_run_logic`` with a fake lock, a fake clock, a fake audit and a recording
    apply step."""
    clock = _Clock()
    seen: dict[str, Any] = {"locks": 0, "applied": 0, "audit": []}

    async def lock(db: Any) -> None:
        seen["locks"] += 1

    async def apply(*a: Any, **kw: Any) -> list[Any]:
        seen["applied"] += 1
        return []

    async def audit(db: Any, **kw: Any) -> None:
        seen["audit"].append(kw["detail"])

    monkeypatch.setattr(objects_store, "lock_org", lock)
    monkeypatch.setattr(invoke, "_clock", clock)
    monkeypatch.setattr(logic_apply, "apply_proposed_writes", apply)
    monkeypatch.setattr(invoke, "record_app_audit_in", audit)
    return SimpleNamespace(clock=clock, seen=seen, monkeypatch=monkeypatch)


def _call_run_logic(module: logic.LogicModule, monkeypatch, *, org: str = "acme",
                    store: Any = None) -> Any:
    monkeypatch.setitem(logic.MODULES, module.name, module)
    if store is not None:
        real = logic_apply.run_module

        async def run_module(*a: Any, **kw: Any) -> Any:
            return await real(*a, **{**kw, "store": store})

        monkeypatch.setattr(logic_apply, "run_module", run_module)
    out = invoke._Outcome(action="slow")
    pkg = SimpleNamespace(id="pkg-1")

    async def go() -> None:
        token = bind_tenant(org)
        try:
            await invoke._run_logic(None, "ana@ops.test", pkg, parse_uses(f"logic:{module.name}"),
                                    b"", out, preview=False)
        finally:
            release_tenant(token)

    asyncio.run(go())
    return out


def test_a_run_past_the_deadline_is_store_busy_before_a_write(door) -> None:
    out = _call_run_logic(_slow(door.clock, 2.01), door.monkeypatch)
    assert door.seen["locks"] == 1 and door.seen["applied"] == 0
    assert out.fail is not None and out.fail.reason == "store_busy"
    assert out.fail.error.status_code == 503
    assert out.fail.error.headers == {"Retry-After": invoke.BUSY_RETRY_AFTER}


def test_a_run_inside_the_deadline_applies(door) -> None:
    out = _call_run_logic(_slow(door.clock, 1.99), door.monkeypatch)
    assert door.seen["locks"] == 1 and door.seen["applied"] == 1 and out.fail is None


def test_a_read_with_no_time_left_is_store_busy(door) -> None:
    class Store:
        budgets: ClassVar[list[Any]] = []

        async def get_object_by_name(self, db: Any, name: str, *, package_id: str) -> Any:
            return SimpleNamespace(id="oid", name=name)

        async def query_records(self, db: Any, **kw: Any) -> Any:
            Store.budgets.append(kw.get("budget_s"))
            return SimpleNamespace(records=[])

    out = _call_run_logic(_slow(door.clock, 0.9, reads=3), door.monkeypatch, store=Store())
    # Reads at 0.9 s and 1.8 s left 1.1 s and 0.2 s. The third read, at 2.7 s, has none.
    assert [round(b, 2) for b in Store.budgets] == [1.1, 0.2]
    assert out.fail is not None and out.fail.reason == "store_busy"
    assert door.seen["applied"] == 0


def test_reader_get_passes_the_time_left_and_refuses_with_none_left(door) -> None:
    """Repair round 1 (P3). ``reader.get`` gives ``get_record`` the time that is
    left, as a query does, and refuses with ``store_busy`` when none is left."""
    clock = door.clock

    class Store:
        budgets: ClassVar[list[Any]] = []

        async def get_object_by_name(self, db: Any, name: str, *, package_id: str) -> Any:
            return SimpleNamespace(id="oid", name=name)

        async def get_record(self, db: Any, object_id: str, record_id: str, **kw: Any) -> Any:
            Store.budgets.append(kw.get("budget_s"))
            return None

    async def run(inp: Any, reader: Any) -> list[logic.ProposedWrite]:
        for _ in range(3):
            clock.now += 0.9
            await reader.get("visit", str(uuid.uuid4()))
        return []

    module = dataclasses.replace(_slow(clock, 0.0), run=run)
    out = _call_run_logic(module, door.monkeypatch, store=Store())
    assert [round(b, 2) for b in Store.budgets] == [1.1, 0.2]
    assert out.fail is not None and out.fail.reason == "store_busy"
    assert door.seen["applied"] == 0


def test_a_module_with_no_lock_takes_no_lock_and_has_no_deadline(door) -> None:
    module = dataclasses.replace(_slow(door.clock, 60.0), lock=None)
    out = _call_run_logic(module, door.monkeypatch)
    assert door.seen["locks"] == 0 and door.seen["applied"] == 1 and out.fail is None


def test_a_busy_lock_is_503_store_busy(door) -> None:
    async def busy(db: Any) -> None:
        raise objects_store.StoreBusy("busy")

    door.monkeypatch.setattr(objects_store, "lock_org", busy)
    out = _call_run_logic(_slow(door.clock, 0.1), door.monkeypatch)
    assert out.fail is not None and out.fail.reason == "store_busy"
    assert out.fail.error.status_code == 503 and door.seen["applied"] == 0


# --- j. The flag ----------------------------------------------------------------


def test_an_org_off_the_flag_gets_source_not_open_in_run_logic(door) -> None:
    door.monkeypatch.setattr(get_settings(), "ops_apps_orgs", "globex")
    module = dataclasses.replace(_slow(door.clock, 0.1), flag="OPS_APPS_ORGS")
    out = _call_run_logic(module, door.monkeypatch, org="acme")
    assert out.refusal == "source_not_open" and door.seen["locks"] == 0
    assert door.seen["applied"] == 0
    out = _call_run_logic(module, door.monkeypatch, org="globex")
    assert out.refusal is None and door.seen["applied"] == 1


def test_the_module_flag_reader_fails_closed() -> None:
    assert flags.module_flag_allowed(None, "acme") is True
    assert flags.module_flag_allowed("NO_SUCH_ORGS", "acme") is False


def test_the_catalog_leaves_the_module_out_for_an_org_off_the_flag(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "*")
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "acme")
    for org, want in (("acme", ["logic:ops_post_stock"]), ("globex", [])):
        token = bind_tenant(org)
        try:
            assert [r["id"] for r in actions._logic_rows()] == want, org
        finally:
            release_tenant(token)


# --- k. The key (OPM-1e-1) ------------------------------------------------------


class _Seen(Mem):
    """A :class:`Mem` that records the object and the filter of each read."""

    def __init__(self) -> None:
        super().__init__()
        self.log: list[tuple[str, Any]] = []

    async def __call__(self, name: str, **kw: Any) -> list[dict[str, Any]]:
        self.log.append((name, kw.get("filter")))
        return await super().__call__(name, **kw)

    async def get(self, name: str, rid: str) -> dict[str, Any] | None:
        self.log.append((name, rid))
        return await super().get(name, rid)


def _keyed_world() -> tuple[_Seen, list[str], list[str]]:
    mem = _Seen()
    its = [mem.add("item_stock", {"name": f"Item {i}"}) for i in range(2)]
    locs = [mem.add("location", {"name": f"Place {i}", "kind": "own"}) for i in range(2)]
    return mem, its, locs


def _lines(its: list[str], locs: list[str]) -> list[dict[str, Any]]:
    return [{"item": its[0], "location": locs[0], "qty": "2.5", "rate": _rate(1000)},
            {"item": its[1], "location": locs[0], "qty": 3, "rate": _rate(70)}]


def test_a_key_sets_the_posting_id_and_its_first_read_is_the_ledger() -> None:
    mem, its, locs = _keyed_world()
    key = str(uuid.uuid4())
    got = _result({"kind": "receipt", "key": key, "lines": _lines(its, locs)}, mem)
    assert got.reply == {"posting_id": key, "replayed": False}
    assert {w.data["posting_id"] for w in got.writes  # type: ignore[index]
            if w.object == "stock_ledger"} == {key}
    assert mem.log[0] == ("stock_ledger", [{"field": "posting_id", "op": "eq", "value": key}])
    assert ops.MODULE.reply_keys == {"posting_id", "replayed"}


def test_a_post_with_no_key_makes_an_id_and_says_not_replayed() -> None:
    mem, its, locs = _keyed_world()
    got = _result({"kind": "receipt", "lines": _lines(its, locs)}, mem)
    made = str(got.reply["posting_id"])
    assert got.reply["replayed"] is False and str(uuid.UUID(made)) == made
    assert mem.log[0][0] == "item_stock"


@pytest.mark.parametrize("spell", [str.upper, lambda k: k.replace("-", ""),
                                   lambda k: "{" + k + "}"], ids=["upper", "bare", "braces"])
def test_the_same_lines_replay_in_any_order_and_any_spelling_of_the_key(spell: Any) -> None:
    mem, its, locs = _keyed_world()
    key = str(uuid.uuid4())
    body = {"kind": "receipt", "source": "grn:7", "key": key, "lines": _lines(its, locs)}
    mem.apply(_run(body, mem))
    ledger = len(mem.rows["stock_ledger"])
    again = {**body, "key": spell(key), "lines": list(reversed(body["lines"]))}
    got = _result(again, mem)
    assert got.writes == [] and got.reply == {"posting_id": key, "replayed": True}
    assert len(mem.rows["stock_ledger"]) == ledger


def test_each_posting_kind_replays_its_own_lines() -> None:
    """The signature follows ``stock_math.post``: a transfer gives two entries,
    an outward entry keeps no rate, and a ``rounding`` entry is left out."""
    mem, (a, b), (l1, l2) = _keyed_world()
    bodies = [
        {"kind": "opening", "lines": [{"item": a, "location": l1, "qty": 3, "rate": _rate(10)},
                                      {"item": a, "location": l2, "qty": 3, "rate": _rate(11)},
                                      {"item": b, "location": l1, "qty": 2, "rate": _rate(3)}]},
        {"kind": "transfer", "lines": [{"item": b, "location": l1, "qty": 1, "to_location": l2}]},
        {"kind": "adjustment", "lines": [{"item": b, "location": l1, "qty": "0.5",
                                          "direction": "in", "rate": _rate(9)}]},
        {"kind": "adjustment", "lines": [{"item": b, "location": l1, "qty": 1,
                                          "direction": "out"}]},
        {"kind": "consumption", "lines": [{"item": b, "location": l2, "qty": 1}]},
        # Item a: an issue of 3 at l1 takes 32 (31.5 rounds up). The rest of a
        # then leaves l2, so that posting adds one rounding entry at each row.
        {"kind": "issue", "lines": [{"item": a, "location": l1, "qty": 3}]},
        {"kind": "issue", "lines": [{"item": a, "location": l2, "qty": 3}]},
    ]
    for body in bodies:
        keyed = {**body, "key": str(uuid.uuid4())}
        mem.apply(_run(keyed, mem))
        got = _result(keyed, mem)
        assert got.writes == [] and got.reply["replayed"] is True, body["kind"]
    rounding = [r for r in mem.rows["stock_ledger"].values() if r["data"]["kind"] == "rounding"]
    assert sorted(r["data"]["value"]["minor"] for r in rounding) == [-2, 2]


def test_a_key_with_other_lines_or_another_source_refuses() -> None:
    mem, its, locs = _keyed_world()
    key = str(uuid.uuid4())
    body = {"kind": "receipt", "source": "grn:7", "key": key, "lines": _lines(its, locs)}
    mem.apply(_run(body, mem))
    one, two = _lines(its, locs)
    for other in (
            {**body, "lines": [one]},
            {**body, "lines": [one, two, one]},
            {**body, "lines": [{**one, "qty": "2.6"}, two]},
            {**body, "lines": [{**one, "rate": _rate(1001)}, two]},
            {**body, "lines": [{**one, "location": locs[1]}, two]},
            {**body, "kind": "opening"},
            {**body, "source": "grn:8"},
            {key: v for key, v in body.items() if key != "source"}):
        assert _refusal(other, mem) == "bad_input", other
    ledger = len(mem.rows["stock_ledger"])
    assert _refusal({**body, "kind": "adjustment", "lines": [
        {**one, "direction": "in"}, {**two, "direction": "in"}]}, mem) == "bad_input"
    assert len(mem.rows["stock_ledger"]) == ledger
    # Verifier gap 2: a keyed transfer, sent again to another to_location.
    third = mem.add("location", {"name": "Place 2", "kind": "own"})
    move = {"kind": "transfer", "key": str(uuid.uuid4()), "lines": [
        {"item": its[0], "location": locs[0], "qty": 1, "to_location": locs[1]}]}
    mem.apply(_run(move, mem))
    assert _result(move, mem).reply["replayed"] is True
    ledger = len(mem.rows["stock_ledger"])
    assert _refusal({**move, "lines": [{**move["lines"][0], "to_location": third}]},
                    mem) == "bad_input"
    assert len(mem.rows["stock_ledger"]) == ledger


def test_a_key_with_another_batch_refuses() -> None:
    """Verifier gap 1: the batch is part of the signature."""
    mem, its, locs = _keyed_world()
    first, other = (mem.add("batch", {"item": {"id": its[0]}, "batch_no": n})
                    for n in ("B1", "B2"))
    one = {"item": its[0], "location": locs[0], "qty": 2, "rate": _rate(40), "batch": first}
    body = {"kind": "receipt", "key": str(uuid.uuid4()), "lines": [one]}
    mem.apply(_run(body, mem))
    assert _result(body, mem).reply["replayed"] is True
    ledger = len(mem.rows["stock_ledger"])
    for line in ({**one, "batch": other}, {k: v for k, v in one.items() if k != "batch"}):
        assert _refusal({**body, "lines": [line]}, mem) == "bad_input", line
    assert len(mem.rows["stock_ledger"]) == ledger


def test_a_key_on_a_reversal_or_in_the_rev_form_refuses() -> None:
    mem, its, locs = _keyed_world()
    key = str(uuid.uuid4())
    mem.apply(_run({"kind": "receipt", "key": key, "lines": _lines(its, locs)}, mem))
    reads = len(mem.log)
    assert _refusal({"kind": "receipt", "key": key + ops.REV, "lines": _lines(its, locs)},
                    mem) == "bad_input"
    assert _refusal({"kind": "reversal", "reverses": key, "key": str(uuid.uuid4())},
                    mem) == "bad_input"
    assert _refusal({"kind": "receipt", "key": "not-a-uuid", "lines": _lines(its, locs)},
                    mem) == "bad_input"
    # The input model refuses them, so the module read nothing.
    assert len(mem.log) == reads


def test_a_reversal_replies_its_posting_id() -> None:
    mem, its, locs = _keyed_world()
    key = str(uuid.uuid4())
    mem.apply(_run({"kind": "receipt", "key": key, "lines": _lines(its, locs)}, mem))
    got = _result({"kind": "reversal", "reverses": key}, mem)
    assert got.reply == {"posting_id": key + ops.REV, "replayed": False} and got.writes


def test_a_replay_through_run_logic_writes_one_audit_row_and_no_event(door) -> None:
    key = str(uuid.uuid4())

    async def replay(inp: Any, reader: Any) -> logic.ModuleResult:
        return logic.ModuleResult([], {"posting_id": key, "replayed": True})

    module = dataclasses.replace(_slow(door.clock, 0.0), run=replay,
                                 reply_keys=frozenset({"posting_id", "replayed"}))
    out = _call_run_logic(module, door.monkeypatch)
    assert out.fail is None and out.logic_writes == [] and out.logic_events == []
    assert door.seen["audit"] == [{"action": "slow", "uses": None, "class": None,
                                   "outcome": "ran", "writes": 0, "replayed": True}]
    assert invoke._logic_answer(out) == {"writes": [], "posting_id": key, "replayed": True}
    out.preview = True
    answer = invoke._logic_answer(out)
    assert answer["preview"] is True and answer["writes"] == []
    assert (answer["posting_id"], answer["replayed"]) == (key, True)


def test_a_reply_with_an_undeclared_key_is_logic_bad_output_at_the_door(door) -> None:
    async def leaky(inp: Any, reader: Any) -> logic.ModuleResult:
        return logic.ModuleResult([], {"value": "1000"})

    module = dataclasses.replace(_slow(door.clock, 0.0), run=leaky,
                                 reply_keys=frozenset({"posting_id"}))
    out = _call_run_logic(module, door.monkeypatch)
    assert out.fail is not None and out.fail.reason == "logic_bad_output"
    assert out.logic_reply == {} and door.seen["applied"] == 0
