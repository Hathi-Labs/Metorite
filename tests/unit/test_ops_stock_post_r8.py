"""The posting module ``ops_post_stock`` on a real database (WS-OPS OPM-1c, R8).

Spec: ``project-docs/specs/operations_apps.md`` §5.6, §8.2 and the §13 row
OPM-1c (task 4610). Code: ``gateway/studio/logic/ops_post_stock.py`` and
``stock_math.py``, the reader and the apply step of ``logic/apply.py``, and the
lock, the flag and the deadline of ``gateway/routes/studio/invoke.py``. The
hermetic half is ``test_ops_stock_post.py``.

The real door runs on a phase-4 promoted scratch database, as the app role with
no BYPASSRLS, so FORCE RLS binds. The listing installs with the REAL module.
Without the database every test here SKIPS, and the run reads green. A skip is
not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_ops_stock_post_r8.py -v -rs

**Acceptance (the §13 row OPM-1c).**

a. A receipt of 10 at ₹100 and 10 at ₹110 gives a rate of ₹105. An issue of 5
   posts -₹525.
b. Two postings at once give the right sum.
c. Each balance row equals the ledger sum, after each posting kind.
d. A reversal returns the qty and the value, and a second one refuses.
e. A posting of 50 writes passes, and one of 51 refuses with
   ``posting_too_large``. The lock time of the 50 writes is printed.
f. A module past its 2 s deadline refuses with ``store_busy``.
g. An unknown item id refuses, and a location that is not own refuses.
h. An org off the flag gets ``source_not_open``, also on a copy of the listing
   under another id.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from decimal import Decimal
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common import studio_templates as reg
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.routes.studio import invoke
from gateway.studio import logic, objects_store, packages_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_ops_listings_r8 import (  # noqa: F401
    ANA,
    REAL,
    TAG,
    TID,
    WRITER,
    ZED,
    _route,
    world,
)
from tests.unit.test_studio_action_door_r8 import _headers, _run
from tests.unit.test_studio_action_door_r8 import _Request as _DoorRequest
from tests.unit.test_studio_action_door_r8 import _user as _door_user

pytestmark = _DB_GATE


def _rate(minor: int) -> dict[str, Any]:
    return {"minor": minor, "currency": "INR"}


async def _door(org: str, pid: str, action: str, payload: Any,
                email: str = ANA) -> tuple[int, Any]:
    """The real door, with a signed direct call of *email*."""
    path = f"/studio/apps/{pid}/actions/{action}"
    request = _DoorRequest(payload, headers=_headers(pid, action, email), path=path)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, action, request=request,
                                               user=_door_user(org, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
def ops(world, monkeypatch):  # noqa: F811
    """The listing, installed in org A with the real module. Two own locations,
    one location in transit, and two stock items."""
    w = world
    monkeypatch.setitem(logic.MODULES, WRITER, REAL)
    status, got = _run(w, lambda: _route("create_from_template", w.a, ANA, {"template": TID}))
    assert status == 200, got
    w.pid = str(got["package"]["id"])
    w.loc = [_create(w, "location_create", {"name": n, "kind": "own"}) for n in ("Main", "Bin")]
    w.transit = _create(w, "location_create", {"name": "Truck", "kind": "in_transit"})
    w.items = [_item(w, f"Part {i}") for i in range(2)]
    return w


def _create(w: Any, action: str, data: dict[str, Any]) -> str:
    status, got = _run(w, lambda: _door(w.a, w.pid, action, {"data": data}))
    assert status == 200, got
    return str(got["record"]["id"])


def _item(w: Any, name: str) -> str:
    return _create(w, "item_stock_create", {"name": name, "product": {"id": str(uuid.uuid4())},
                                            "kind": "raw"})


def _post(w: Any, body: dict[str, Any], org: str | None = None, pid: str | None = None,
          email: str = ANA) -> tuple[int, Any]:
    return _run(w, lambda: _door(org or w.a, pid or w.pid, "post_stock", body, email))


def _rows(w: Any, name: str) -> list[dict[str, Any]]:
    with w.p.admin_engine.connect() as c:
        return [dict(r[0]) for r in c.execute(text(
            "SELECT r.data FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) AND o.name = :n ORDER BY r.created_at, r.data->>'entry_no'"),
            {"p": w.pid, "n": name}).all()]


def _q(v: Any) -> Decimal:
    return Decimal(str(v or 0))


def _assert_cache_equals_ledger(w: Any) -> None:
    """Each balance row equals the sum of its ledger entries, and each item total
    equals the sum over its balance rows (§3.3 rule 3)."""
    sums: dict[tuple[str, str], list[Any]] = {}
    for e in _rows(w, "stock_ledger"):
        s = sums.setdefault((e["item_key"], e["location_key"]), [Decimal(0), 0])
        s[0] += _q(e["qty"])
        s[1] += e["value"]["minor"]
    balances = _rows(w, "stock_balance")
    assert {(b["item_key"], b["location_key"]) for b in balances} == set(sums)
    for b in balances:
        assert b["balance_key"] == f"{b['item_key']}:{b['location_key']}"
        assert [_q(b["qty"]), b["value"]["minor"]] == sums[(b["item_key"], b["location_key"])]
    for v in _rows(w, "item_valuation"):
        mine = [b for b in balances if b["item_key"] == v["item_key"]]
        assert _q(v["on_hand_qty"]) == sum(_q(b["qty"]) for b in mine)
        assert v["stock_value"]["minor"] == sum(b["value"]["minor"] for b in mine)


# ── a. The check of §8.2 ──────────────────────────────────────────────────


def test_r8_ten_at_100_and_ten_at_110_give_105_and_an_issue_of_5_posts_minus_525(ops) -> None:
    w = ops
    item, loc = w.items[0], w.loc[0]
    for rate in (10000, 11000):
        status, got = _post(w, {"kind": "receipt", "source": "grn:1", "lines": [
            {"item": item, "location": loc, "qty": 10, "rate": _rate(rate)}]})
        assert status == 200, got
    (val,) = _rows(w, "item_valuation")
    assert val["avg_rate"] == _rate(10500) and _q(val["on_hand_qty"]) == 20
    assert val["stock_value"] == _rate(210000) and val["item_key"] == item
    status, got = _post(w, {"kind": "issue", "lines": [{"item": item, "location": loc, "qty": 5}]})
    assert status == 200, got
    issue = _rows(w, "stock_ledger")[-1]
    assert (issue["kind"], _q(issue["qty"]), issue["value"]) == ("issue", -5, _rate(-52500))
    assert issue["item"] == {"id": item} and issue["location_key"] == loc
    assert issue["entry_no"] == "SL-000003"
    (bal,) = _rows(w, "stock_balance")
    assert _q(bal["qty"]) == 15 and bal["value"] == _rate(157500)
    _assert_cache_equals_ledger(w)


# ── b. Two postings at once ───────────────────────────────────────────────


def test_r8_two_postings_at_once_give_the_right_sum(ops) -> None:
    w = ops
    item, loc = w.items[0], w.loc[0]

    async def both() -> list[tuple[int, Any]]:
        return await asyncio.gather(*[
            _door(w.a, w.pid, "post_stock", {"kind": "receipt", "lines": [
                {"item": item, "location": loc, "qty": qty, "rate": _rate(rate)}]})
            for qty, rate in ((10, 10000), (7, 30000))])

    for status, got in _run(w, both):
        assert status == 200, got
    (bal,) = _rows(w, "stock_balance")
    assert _q(bal["qty"]) == 17 and bal["value"] == _rate(10 * 10000 + 7 * 30000)
    (val,) = _rows(w, "item_valuation")
    assert val["stock_value"] == _rate(310000) and val["avg_rate"] == _rate(18235)  # 18235.29
    assert len(_rows(w, "stock_ledger")) == 2
    _assert_cache_equals_ledger(w)


# ── c. Each balance row equals the ledger sum ─────────────────────────────


def test_r8_each_balance_row_equals_the_ledger_sum_after_each_kind(ops) -> None:
    w = ops
    (a, b), (l1, l2) = w.items, w.loc
    steps = [
        {"kind": "opening", "lines": [{"item": a, "location": l1, "qty": 3, "rate": _rate(10)}]},
        {"kind": "receipt", "lines": [{"item": a, "location": l2, "qty": 3, "rate": _rate(11)},
                                      {"item": b, "location": l1, "qty": "2.5",
                                       "rate": _rate(333)}]},
        {"kind": "production_receipt", "lines": [
            {"item": b, "location": l2, "qty": 1, "rate": _rate(500)}]},
        {"kind": "transfer", "lines": [{"item": b, "location": l1, "qty": 1,
                                        "to_location": l2}]},
        {"kind": "consumption", "lines": [{"item": b, "location": l2, "qty": "0.5"}]},
        {"kind": "adjustment", "lines": [{"item": b, "location": l1, "qty": 1,
                                          "direction": "in", "rate": _rate(400)}]},
        {"kind": "adjustment", "lines": [{"item": b, "location": l1, "qty": 1,
                                          "direction": "out"}]},
        # Item a: 3 at 10 and 3 at 11. An issue of 3 at l1 takes 32 (31.5 → 32).
        {"kind": "issue", "lines": [{"item": a, "location": l1, "qty": 3}]},
        # The rest of a: 31 out of l2, then one rounding entry at each row.
        {"kind": "issue", "lines": [{"item": a, "location": l2, "qty": 3}]},
    ]
    for body in steps:
        status, got = _post(w, body)
        assert status == 200, (body, got)
        _assert_cache_equals_ledger(w)
    rounding = [e for e in _rows(w, "stock_ledger") if e["kind"] == "rounding"]
    assert sorted(e["value"]["minor"] for e in rounding) == [-2, 2]
    assert all(_q(e["qty"]) == 0 for e in rounding)
    val_a = next(v for v in _rows(w, "item_valuation") if v["item_key"] == a)
    assert _q(val_a["on_hand_qty"]) == 0 and val_a["stock_value"] == _rate(0)
    # An issue past the balance fails at the rule, and writes nothing.
    before = len(_rows(w, "stock_ledger"))
    status, got = _post(w, {"kind": "issue", "lines": [{"item": a, "location": l1, "qty": 1}]})
    assert status == 422 and got["rule"] == "no_negative_stock", got
    assert len(_rows(w, "stock_ledger")) == before


# ── d. Reversal ───────────────────────────────────────────────────────────


def test_r8_a_reversal_returns_the_qty_and_the_value(ops) -> None:
    w = ops
    item, (l1, l2) = w.items[0], w.loc
    status, got = _post(w, {"kind": "receipt", "lines": [
        {"item": item, "location": l1, "qty": 8, "rate": _rate(1250)}]})
    assert status == 200, got
    status, got = _post(w, {"kind": "transfer", "lines": [
        {"item": item, "location": l1, "qty": 3, "to_location": l2}]})
    assert status == 200, got
    moved = _rows(w, "stock_ledger")[-1]["posting_id"]
    status, got = _post(w, {"kind": "reversal", "reverses": moved, "source": "fix:1"})
    assert status == 200, got
    rev = [e for e in _rows(w, "stock_ledger") if e["kind"] == "reversal"]
    assert len(rev) == 2 and {e["posting_id"] for e in rev} == {moved + ":rev"}
    assert all(e["reverses"]["id"] for e in rev)
    bal = {b["location_key"]: b for b in _rows(w, "stock_balance")}
    assert _q(bal[l1]["qty"]) == 8 and bal[l1]["value"] == _rate(10000)
    assert _q(bal[l2]["qty"]) == 0 and bal[l2]["value"] == _rate(0)
    first = _rows(w, "stock_ledger")[0]["posting_id"]
    status, got = _post(w, {"kind": "reversal", "reverses": first})
    assert status == 200, got
    (val,) = _rows(w, "item_valuation")
    assert _q(val["on_hand_qty"]) == 0 and val["stock_value"] == _rate(0)
    _assert_cache_equals_ledger(w)
    for again in (first, moved):
        status, got = _post(w, {"kind": "reversal", "reverses": again})
        assert status == 422 and got["code"] == "bad_input", got


def test_r8_a_reversal_that_leaves_a_negative_value_refuses(ops) -> None:
    """Repair round 1: 10 at ₹100, 10 at ₹1000, an issue of 5, then a reversal
    of the second receipt would leave 5 on hand at -₹1,750. It refuses with
    ``reversal_blocked`` and writes nothing."""
    w = ops
    item, loc = w.items[0], w.loc[0]
    for rate in (10000, 100000):
        status, got = _post(w, {"kind": "receipt", "lines": [
            {"item": item, "location": loc, "qty": 10, "rate": _rate(rate)}]})
        assert status == 200, got
    second = _rows(w, "stock_ledger")[1]["posting_id"]
    status, got = _post(w, {"kind": "issue", "lines": [{"item": item, "location": loc, "qty": 5}]})
    assert status == 200, got
    before = len(_rows(w, "stock_ledger"))
    status, got = _post(w, {"kind": "reversal", "reverses": second})
    assert status == 422 and got["code"] == "reversal_blocked", got
    assert len(_rows(w, "stock_ledger")) == before
    (val,) = _rows(w, "item_valuation")
    assert val["stock_value"]["minor"] > 0
    _assert_cache_equals_ledger(w)


def test_r8_a_batch_must_be_of_the_item_and_serials_refuse(ops) -> None:
    w = ops
    tracked = _create(w, "item_stock_create", {"name": "Resin", "product": {
        "id": str(uuid.uuid4())}, "kind": "raw", "tracking": "batch"})
    mine = _create(w, "batch_create", {"item": {"id": tracked}, "batch_no": "B1"})
    theirs = _create(w, "batch_create", {"item": {"id": w.items[0]}, "batch_no": "B2"})
    line = {"item": tracked, "location": w.loc[0], "qty": 1, "rate": _rate(5)}
    for extra in ({}, {"batch": theirs}, {"batch": str(uuid.uuid4())},
                  {"batch": mine, "serial": str(uuid.uuid4())}):
        status, got = _post(w, {"kind": "receipt", "lines": [{**line, **extra}]})
        assert status == 422 and got["code"] == "bad_input", (extra, got)
    status, got = _post(w, {"kind": "receipt", "lines": [{**line, "batch": mine}]})
    assert status == 200, got
    assert _rows(w, "stock_ledger")[-1]["batch"] == {"id": mine}


# ── e. 50 writes pass, 51 refuse, and the lock time ───────────────────────


def test_r8_a_posting_of_50_writes_passes_and_one_of_51_refuses(ops, monkeypatch) -> None:
    w = ops
    items = w.items + [_item(w, f"Bulk {i}") for i in range(15)]
    lines = [{"item": i, "location": w.loc[0], "qty": 1, "rate": _rate(100)} for i in items]
    more = {"item": items[0], "location": w.loc[1], "qty": 1, "rate": _rate(100)}
    status, got = _post(w, {"kind": "receipt", "lines": lines})
    assert status == 422 and got["code"] == "posting_too_large", got
    assert _rows(w, "stock_ledger") == []
    taken: list[float] = []
    real_lock = objects_store.lock_org

    async def timed_lock(db: Any) -> None:
        await real_lock(db)
        taken.append(time.perf_counter())

    monkeypatch.setattr(objects_store, "lock_org", timed_lock)
    status, got = _post(w, {"kind": "receipt", "lines": [*lines[:16], more]})
    done = time.perf_counter()
    assert status == 200, got
    assert len(got["writes"]) == 50
    held = done - taken[0]
    print(f"\nOPM-1c lock time of a posting of 50 writes: {held * 1000:.0f} ms")
    assert held < 2.0
    assert len(_rows(w, "stock_ledger")) == 17
    _assert_cache_equals_ledger(w)


# ── f. The deadline ───────────────────────────────────────────────────────


def test_r8_a_module_past_its_deadline_refuses_with_store_busy(ops, monkeypatch) -> None:
    w = ops
    monkeypatch.setattr(logic, "LOCK_DEADLINE_S", 0.0)
    status, got = _post(w, {"kind": "receipt", "lines": [
        {"item": w.items[0], "location": w.loc[0], "qty": 1, "rate": _rate(1)}]})
    assert status == 503 and got["code"] == "store_busy", got
    assert _rows(w, "stock_ledger") == [] and _rows(w, "stock_balance") == []
    monkeypatch.setattr(logic, "LOCK_DEADLINE_S", 2.0)
    status, got = _post(w, {"kind": "receipt", "lines": [
        {"item": w.items[0], "location": w.loc[0], "qty": 1, "rate": _rate(1)}]})
    assert status == 200, got


# ── g. The references ─────────────────────────────────────────────────────


def test_r8_an_unknown_item_or_a_location_that_is_not_own_refuses(ops) -> None:
    w = ops
    line = {"qty": 1, "rate": _rate(1)}
    for body, code in (
            ({"item": str(uuid.uuid4()), "location": w.loc[0]}, "unknown_item"),
            ({"item": w.loc[0], "location": w.loc[0]}, "unknown_item"),
            ({"item": w.items[0], "location": str(uuid.uuid4())}, "unknown_location"),
            ({"item": w.items[0], "location": w.transit}, "location_kind")):
        status, got = _post(w, {"kind": "receipt", "lines": [{**body, **line}]})
        assert status == 422 and got["code"] == code, (code, got)
    assert _rows(w, "stock_ledger") == []


# ── h. The flag ───────────────────────────────────────────────────────────


def test_r8_an_org_off_the_flag_gets_source_not_open_also_on_a_copy(ops, monkeypatch) -> None:
    w = ops
    body = {"kind": "receipt", "lines": [
        {"item": w.items[0], "location": w.loc[0], "qty": 1, "rate": _rate(1)}]}
    # Org B is off OPS_APPS_ORGS. Zed holds a draft of a copy of the listing under
    # another id. The owner of a draft runs its actions.
    copy = {**reg.get_template(TID), "id": f"opsother{TAG}"}

    async def draft() -> str:
        async with tenant_session(w.b) as db:
            made = await packages_store.create_package(db, ZED, copy, author=packages_store.NO_HISTORY)
        return made.id

    pid = _run(w, draft)
    status, got = _post(w, body, org=w.b, pid=pid, email=ZED)
    assert status == 403 and "source_not_open" in json.dumps(got), got
    # The flag is the cause: with org B on it, the same call gets past the gate
    # (the draft holds no object yet).
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", f"{w.a},{w.b}")
    status, got = _post(w, body, org=w.b, pid=pid, email=ZED)
    assert "source_not_open" not in json.dumps(got), got
    # Org A leaves the flag: its install refuses the same way.
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "")
    status, got = _post(w, body)
    assert status == 403 and "source_not_open" in json.dumps(got), got
    assert _rows(w, "stock_ledger") == []


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_ops_stock_post_r8.py" in r8_lists.must_run()
