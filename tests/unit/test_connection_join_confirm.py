"""The joins that the sample confirms (WS-SEM SEM-19, task 4185).

Spec: ``project-docs/specs/semantic_model.md`` §10.12 and the SEM-19 fences
of §14. Code: ``gateway/connections/profiler.py`` (``key_value``, the keyed
hash of a run, the signals, the cap and the verdict rules) and
``gateway/crm_sync/catalogue.py`` (the join words, ``JOIN_FIGURE_KEYS`` and
``model_joins``). The new rows of ``shape_only`` are in
``test_semantic_shape_only.py``, and the R8 case is in
``test_connection_semantic_model_r8.py``.

Hermetic. The fake seams of ``test_connection_profiler.py`` take the place
of the lister, the caller, the database and ``acb_llm.decide``. No test
makes a network call or a model call.

**The mutations (R7).** Each case names the mutation that turns it red, in
its docstring. Each ran on 2026-12-06 and was restored.
"""

from __future__ import annotations

import ast
import asyncio
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.connections import profiler, semantic_model
from gateway.crm_sync import catalogue as cat
from gateway.crm_sync.catalogue import model_joins, shape_only

from tests.unit.test_connection_profiler import (  # noqa: F401 (the fixtures)
    CID,
    ORG,
    PAYER,
    _big_code_body,
    _letters,
    _sized_writer,
    _tool,
    dw,
    pw,
)
from tests.unit.test_connection_value_profile import logs  # noqa: F401 (a fixture)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"


def _result(records: Any) -> dict[str, Any]:
    """A result of *records*, as a text item of JSON."""
    return {"content": [{"type": "text", "text": json.dumps(records)}]}


def _run(w: SimpleNamespace) -> profiler.Profile:
    return asyncio.run(profiler.profile(ORG, CID, lister=w.lister, caller=w.caller))


def _shape(**reads: list[dict[str, Any]]) -> profiler._Shape:
    """A ``_Shape`` that took one read of records for each entity."""
    shape = profiler._Shape()
    for tool, records in reads.items():
        shape.add(tool, {"content": [{"type": "json", "data": records}]})
    return shape


def _joins(**reads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ``code`` join items of a ``_Shape`` that took *reads*."""
    return _shape(**reads).body()["code"].get("joins", [])


def _four(item: dict[str, Any]) -> tuple[str, str, str, str]:
    return (item["module"], item["field"], item["target"], item["target_field"])


def _only(items: list[dict[str, Any]], pair: tuple[str, str, str, str]) -> dict[str, Any]:
    [found] = [i for i in items if _four(i) == pair]
    return {k: v for k, v in found.items()
            if k not in ("kind", "module", "field", "target", "target_field")}


def _col(field: str, values: list[Any]) -> list[dict[str, Any]]:
    """One record for each value, with a distinct ``name`` so each record
    is distinct."""
    return [{field: v, "name": f"Rec {_letters(i)}"} for i, v in enumerate(values)]


# ── The pinned fixture of §10.12.6 ──────────────────────────────────────────

CUSTOMERS = [f"CUST-{i:02d}" for i in range(1, 13)]
PAYMENTS = [*CUSTOMERS[:6], "CUST-40", "CUST-41"]
REGION_CODES = ["n1", "n1", "n2", "s1", "e1", "w1"]
REGION_NAMES = ["North", "Delta", "Hills", "South", "East", "West"]
INVOICE_REGIONS = ["n1", "n2", "s1", "e1", "w1"] * 2


def _fixture() -> dict[str, list[dict[str, Any]]]:
    return {
        "customers": [{"id": c} for c in CUSTOMERS],
        "invoices": [{"customer_id": CUSTOMERS[i], "region_code": INVOICE_REGIONS[i]}
                     for i in range(10)],
        "payments": [{"customer_id": p} for p in PAYMENTS],
        "regions": [{"code": c, "name": n} for c, n in zip(REGION_CODES, REGION_NAMES,
                                                         strict=True)],
    }


def _world(w: SimpleNamespace, reads: dict[str, list[dict[str, Any]]]) -> None:
    w.tools = [_tool(name) for name in reads]
    for name, records in reads.items():
        w.answers[name] = _result(records)


INVOICE_PAIR = ("invoices", "customer_id", "customers", "id")
PAYMENT_PAIR = ("payments", "customer_id", "customers", "id")


def test_a_join_that_the_sample_proves_is_confirmed(pw) -> None:  # noqa: F811
    """Each row of the table of §10.12.6. Mutation: set ``JOIN_SHARE`` above
    1, or drop the write of ``code.joins``, and this fails."""
    _world(pw, _fixture())
    out = _run(pw)
    assert out.outcome == profiler.SAVED and out.joins == 2
    body = pw.saved[0]["body"]
    assert shape_only(body) is None
    items = body["code"]["joins"]
    assert [_four(i) for i in items] == [INVOICE_PAIR, PAYMENT_PAIR]
    assert items[0] == {"kind": "join", "module": "invoices", "field": "customer_id",
                        "target": "customers", "target_field": "id",
                        "verdict": "confirmed", "matched": 1.0, "checked": 10}
    assert _only(items, PAYMENT_PAIR) == {"verdict": "question", "matched": 0.75,
                                          "checked": 8}
    # invoices.region_code to regions.code: refuted by rule 1, no item.
    assert not [i for i in items if i["target"] == "regions"]


def test_sibling_child_fields_make_no_signal_b_pair() -> None:
    """The fixture gives no pair between ``invoices.customer_id`` and
    ``payments.customer_id``. Mutation: drop the sibling rule, and one more
    item appears (``payments`` to ``invoices``), so this fails."""
    items = _joins(**_fixture())
    assert [_four(i) for i in items] == [INVOICE_PAIR, PAYMENT_PAIR]


# ── The verdict rules of §10.12.2 ───────────────────────────────────────────


def test_two_unrelated_columns_are_refuted_and_dropped() -> None:
    """A child of ``code`` values and a parent of ``number`` values give no
    item. Mutation: drop rule 2, and the pair stays as a ``question``, so
    this fails."""
    items = _joins(orders=_col("customer_id", [f"AB{i}X" for i in range(10)]),
                   customers=_col("id", list(range(1, 11))))
    assert items == []
    # The same kinds with no match stay a question (rule 5).
    items = _joins(orders=_col("customer_id", [f"AB{i}X" for i in range(10)]),
                   customers=_col("id", [f"CD{i}Y" for i in range(10)]))
    assert [i["verdict"] for i in items] == ["question"]


def test_a_parent_key_that_repeats_refutes_the_join() -> None:
    """``regions.code`` holds ``r1`` in two distinct records, so ``n`` is 7
    and ``p`` is 6. Mutation: drop rule 1, and the pair reads
    ``confirmed``, so this fails."""
    codes = ["r1", "r2", "r3", "r4", "r5", "r6"]
    items = _joins(invoices=_col("region_code", codes),
                   regions=_col("code", [*codes, "r1"]))
    assert items == []
    items = _joins(invoices=_col("region_code", codes), regions=_col("code", codes))
    assert [i["verdict"] for i in items] == ["confirmed"]


def test_an_unknown_record_count_gives_a_question_and_no_refute() -> None:
    """``regions`` holds no ``id``, and two reads give its 6 records in two
    forms, so ``n`` is 12, ``p`` is 6 and ``sample`` is 0 (task 4573). The
    pair is a question with no figure, never a refute. Mutation: drop the
    ``sample == 0`` branch of ``_join_item``, and rule 1 refutes the pair,
    so this fails."""
    codes = ["r1", "r2", "r3", "r4", "r5", "r6"]
    shape = profiler._Shape()
    shape.add("invoices", {"content": [{"type": "json",
                                        "data": _col("region_code", codes)}]})
    regions = [{"code": c, "name": f"Region {_letters(i)}"} for i, c in enumerate(codes)]
    shape.add("regions", {"content": [{"type": "json", "data": regions}]})
    shape.add("regions", {"content": [{"type": "json", "data": [
        {**r, "label": r["name"]} for r in regions]}]})
    ent = shape.entities["regions"]
    assert ent.sample == 0 and ent.keyed_count["code"] == 12 and len(ent.keyed["code"]) == 6
    items = shape.body()["code"].get("joins", [])
    assert [_only(items, ("invoices", "region_code", "regions", "code"))] == [
        {"verdict": "question"}]


def test_no_match_of_one_kind_is_a_question() -> None:
    """Ten child values of the same word, and none in the parent sample,
    give a ``question`` with ``matched`` 0.0 and ``checked`` 10. Mutation:
    refute a pair with ``m`` of 0, and this fails."""
    items = _joins(invoices=_col("customer_id", [f"CUST-{i}" for i in range(50, 60)]),
                   customers=_col("id", CUSTOMERS))
    assert [_only(items, INVOICE_PAIR)] == [{"verdict": "question", "matched": 0.0,
                                             "checked": 10}]


def test_a_low_share_is_a_question() -> None:
    """6 of 10 values match. Mutation: set ``JOIN_SHARE`` to 0.5, and this
    fails."""
    child = [*CUSTOMERS[:6], "CUST-50", "CUST-51", "CUST-52", "CUST-53"]
    items = _joins(invoices=_col("customer_id", child), customers=_col("id", CUSTOMERS))
    assert _only(items, INVOICE_PAIR) == {"verdict": "question", "matched": 0.6,
                                          "checked": 10}


def test_under_the_floor_is_a_question_with_no_figure() -> None:
    """4 child values give a ``question`` with no figure. 10 child values
    and a parent with ``p`` of 4 give the same. Mutation: set the floor to
    4, or write the figures under it, and this fails. Drop the ``p`` check
    of rule 3, and the second row fails."""
    items = _joins(invoices=_col("customer_id", CUSTOMERS[:4]),
                   customers=_col("id", CUSTOMERS))
    assert _only(items, INVOICE_PAIR) == {"verdict": "question"}
    items = _joins(invoices=_col("customer_id", CUSTOMERS[:10]),
                   customers=_col("id", CUSTOMERS[:4]))
    assert _only(items, INVOICE_PAIR) == {"verdict": "question"}


def test_number_keys_need_the_name_of_the_parent() -> None:
    """Ids 1 to 10 on both sides give ``question`` by signal B and
    ``confirmed`` by signal A. Mutation: drop the signal B exclusion of
    rule 4, and the row of signal B fails."""
    ids = list(range(1, 11))
    items = _joins(shipments=_col("item_no", ids), parcels=_col("item_no", ids),
                   lines=_col("order_id", ids), orders=_col("id", ids))
    assert _only(items, ("lines", "order_id", "orders", "id"))["verdict"] == "confirmed"
    assert _only(items, ("shipments", "item_no", "parcels", "item_no")) == {
        "verdict": "question", "matched": 1.0, "checked": 10}


# ── The signals of §10.12.1 ─────────────────────────────────────────────────


def test_signal_b_keeps_one_direction_as_a_question() -> None:
    """A 1:1 sample of two fields of the same form, neither named after the
    other entity, gives one item, ``question``, whose parent is the first
    entity key. Mutation: keep both directions, or let the kept direction
    read ``confirmed``, and this fails."""
    values = [f"ORD-{i}" for i in range(10)]
    items = _joins(shipments=_col("order_no", values), deliveries=_col("order_no", values))
    assert items == [{"kind": "join", "module": "shipments", "field": "order_no",
                      "target": "deliveries", "target_field": "order_no",
                      "verdict": "question", "matched": 1.0, "checked": 10}]


def test_a_pair_of_both_signals_counts_once_as_signal_a() -> None:
    """``shipments.order_no`` to ``orders.order_no`` uses one place of the
    cap: 10 pairs of signal A and 10 of signal B make 20. Mutation: count
    it as two pairs, and the cap keeps 18 other pairs in place of 19, so
    this fails."""
    sides = {("shipments", "order_no"): "orderno", ("orders", "order_no"): "orderno"}
    words = [f"q{_letters(i)}w" for i in range(9)]
    for word in words:
        sides[(f"{word}s", "id")] = "id"
        sides[("lines", f"{word}_id")] = f"{word}id"
    for word in [f"z{_letters(i)}v" for i in range(10)]:
        sides[("boxes", f"{word}_ref")] = f"{word}ref"
        sides[("crates", f"{word}_ref")] = f"{word}ref"
    out = profiler._proposals(sides)
    pairs = [pair for pair, _a in out]
    assert len(out) == 20 and len(set(pairs)) == 20
    assert [a for pair, a in out if pair == ("shipments", "order_no", "orders", "order_no")] == [
        True]
    assert sum(1 for _p, a in out if a) == 10


@pytest.mark.parametrize(("reads", "pairs"), [
    pytest.param({"invoices": ["customer_id"], "customers": ["id"]},
                 {("invoices", "customer_id", "customers", "id")}, id="stem_s"),
    pytest.param({"lines": ["box_id"], "boxes": ["id"]},
                 {("lines", "box_id", "boxes", "id")}, id="stem_es"),
    pytest.param({"people": ["company_id"], "companies": ["id"]},
                 {("people", "company_id", "companies", "id")}, id="stem_ies"),
    pytest.param({"people": ["staff_id"], "staff": ["id"]},
                 {("people", "staff_id", "staff", "id")}, id="stem_plain"),
    pytest.param({"invoices": ["customer_id"], "list_customers": ["id"]},
                 {("invoices", "customer_id", "list_customers", "id")}, id="head_list"),
    pytest.param({"invoices": ["customer_id"], "get_customers": ["id"]},
                 {("invoices", "customer_id", "get_customers", "id")}, id="head_get"),
    pytest.param({"invoices": ["customer_id"], "all_customers": ["id"]},
                 {("invoices", "customer_id", "all_customers", "id")}, id="head_all"),
    pytest.param({"invoices": ["customer_id"], "search_customers": ["id"]},
                 {("invoices", "customer_id", "search_customers", "id")}, id="head_search"),
    pytest.param({"invoices": ["customerId"], "customers": ["customer_id"]},
                 {("invoices", "customerId", "customers", "customer_id")}, id="form_camel"),
    pytest.param({"invoices": ["customer_key"], "customers": ["key"]},
                 {("invoices", "customer_key", "customers", "key")}, id="suffix_key"),
    pytest.param({"invoices": ["region_code"], "regions": ["code"]},
                 {("invoices", "region_code", "regions", "code")}, id="suffix_code"),
    pytest.param({"invoices": ["order_ref"], "orders": ["order_ref"]},
                 {("invoices", "order_ref", "orders", "order_ref")}, id="suffix_ref"),
    pytest.param({"invoices": ["order_no"], "orders": ["no"]},
                 {("invoices", "order_no", "orders", "no")}, id="suffix_no"),
    pytest.param({"shipments": ["track_ref"], "parcels": ["track_ref"]},
                 {("shipments", "track_ref", "parcels", "track_ref")}, id="signal_b"),
    pytest.param({"customers": ["customer_id", "id"]}, set(), id="self_join"),
    pytest.param({"invoices": ["customer_name"], "customers": ["id"]}, set(),
                 id="no_suffix"),
    pytest.param({"invoices": ["cu_id"], "cus": ["id"]}, set(), id="short_stem"),
])
def test_each_name_signal_gives_its_pairs(reads: dict[str, list[str]],
                                          pairs: set[tuple[str, ...]]) -> None:
    """One row for each stem rule, each suffix and signal B in its one kept
    direction. A self-join gives no pair. Mutation: drop the ``ies`` stem,
    or allow E1 to equal E2, and its row fails."""
    records = {entity: [{f: f"V{i}" for f in fields} for i in range(3)]
               for entity, fields in reads.items()}
    items = _joins(**records)
    assert {_four(i) for i in items} == pairs


def test_a_boolean_field_is_no_side() -> None:
    """The final type of a side is ``string``, ``integer``, ``number`` or
    ``unknown``. Mutation: drop the type filter of ``_Shape._joins``, and
    this fails."""
    items = _joins(invoices=_col("customer_id", [True, False, True]),
                   customers=_col("id", ["A1", "A2", "A3"]))
    assert items == []


def test_values_compare_after_normalisation() -> None:
    """``42`` matches ``"42"`` and ``42.0``, ``INV-7`` matches ``inv-7 ``, a
    full-width text matches its NFKC form, and ``007`` does not match
    ``7``. Mutation: drop the casefold, the strip, the NFKC step or the
    integer rule, and its row fails."""
    kv = profiler.key_value
    assert kv(42) == kv("42") == kv(42.0) == "42"
    assert kv("INV-7") == kv("inv-7 ") == kv("\uff29\uff2e\uff36\uff0d\uff17") == "inv-7"
    assert kv("007") != kv("7")
    for none in (None, True, False, [1], {"a": 1}, 1.5, "", "   ", float("nan"), 2.0 ** 53):
        assert kv(none) is None, none
    # Through the run: an integer child matches a text parent.
    items = _joins(invoices=_col("customer_id", list(range(1, 11))),
                   customers=_col("id", [str(i) for i in range(1, 11)]))
    assert _only(items, INVOICE_PAIR)["matched"] == 1.0


def test_a_secret_field_is_never_compared() -> None:
    """A field ``api_token_id`` gets no pair and no set. Mutation: drop the
    check of ``_SECRET_WORDS`` on a side, and this fails."""
    shape = _shape(calls=_col("api_token_id", [f"T{i}" for i in range(10)]),
                   api_tokens=_col("id", [f"T{i}" for i in range(10)]))
    assert "api_token_id" not in shape.entities["calls"].keyed
    assert shape.entities["api_tokens"].keyed["id"]
    assert shape.body()["code"].get("joins", []) == []


def test_the_pair_cap_holds_in_a_fixed_order() -> None:
    """25 pairs give 20 tested pairs, signal A first, each group in the
    order of ``module``, ``field``, ``target`` and ``target_field``.
    Mutation: drop the cap, or sort in another order, and this fails."""
    sides: dict[tuple[str, str], str] = {}
    a_pairs, b_pairs = [], []
    for i in range(15):
        word = f"q{_letters(14 - i)}w"
        sides[(f"{word}s", "id")] = "id"
        sides[("lines", f"{word}_id")] = f"{word}id"
        a_pairs.append(("lines", f"{word}_id", f"{word}s", "id"))
    for i in range(10):
        word = f"z{_letters(9 - i)}v"
        sides[("boxes", f"{word}_ref")] = f"{word}ref"
        sides[("crates", f"{word}_ref")] = f"{word}ref"
        b_pairs.append(("crates", f"{word}_ref", "boxes", f"{word}_ref"))
    out = profiler._proposals(sides)
    assert cat.JOIN_PAIRS_MAX == 20
    assert out == ([(p, True) for p in sorted(a_pairs)]
                   + [(p, False) for p in sorted(b_pairs)[:5]])


# ── No value goes anywhere (§10.12.3) ───────────────────────────────────────


def test_no_key_value_reaches_the_body_the_profile_or_a_log(dw, logs) -> None:  # noqa: F811
    """A distinct key value in each record. The JSON of the body, the
    ``Profile``, each log line, each decide state and each key of the fake
    Redis hold no planted value and no SHA-256 of one. Mutation: add a
    matched value to the item, or log one, and this fails."""
    planted = [f"KEYVAL{_letters(i + 30).upper()}Q" for i in range(12)]
    reads = {"customers": [{"id": v} for v in planted],
             "invoices": [{"customer_id": v} for v in planted[:10]]}
    _world(dw, reads)
    out = _run(dw)
    assert out.outcome == profiler.SAVED and out.joins == 1
    body = dw.saved[0]["body"]
    assert body["code"]["joins"][0]["verdict"] == "confirmed"
    seen = json.dumps([body, repr(out), logs.lines, [d["state"] for d in dw.decides],
                       sorted(dw.raw.data), sorted(dw.day.store)],
                      ensure_ascii=False, default=str)
    for value in planted:
        for text in (value, value.casefold(), profiler.key_value(value) or ""):
            assert text not in seen, text
            assert hashlib.sha256(text.encode()).hexdigest() not in seen, text


def test_the_run_key_is_new_each_run_and_forgotten() -> None:
    """Two runs give different hashes for one value. After ``_Shape.body``
    each key set is empty, and the run key is None. No set holds the
    unkeyed SHA-256 of a planted value. Mutation: use a module constant as
    the key, reuse ``_Figures.values``, or keep the sets after the body,
    and this fails."""
    reads = {"invoices": [{"customer_id": "CUST-77"}], "customers": [{"id": "CUST-77"}]}
    first, second = _shape(**reads), _shape(**reads)
    sets = [*first.entities["invoices"].keyed.values(),
            *first.entities["customers"].keyed.values()]
    [one] = first.entities["invoices"].keyed["customer_id"]
    [two] = second.entities["invoices"].keyed["customer_id"]
    assert isinstance(one, bytes) and one != two
    assert first.run_key is not None and first.run_key != second.run_key
    plain = {hashlib.sha256(b"cust-77").digest(), hashlib.sha256(b"CUST-77").digest(),
             hashlib.sha256(b"cust-77").hexdigest(), profiler._digest("CUST-77")}
    assert all(not (s & plain) for s in sets) and len(sets) == 2
    first.body()
    assert first.run_key is None and all(not s for s in sets)
    for ent in first.entities.values():
        assert ent.run_key is None and not ent.keyed and not ent.keyed_count


def _forgotten(shape: profiler._Shape) -> bool:
    return shape.run_key is None and all(
        ent.run_key is None and not ent.keyed and not ent.keyed_count
        for ent in shape.entities.values())


@pytest.mark.parametrize("error", [RuntimeError("read broke"), asyncio.CancelledError()])
def test_a_read_that_raises_still_forgets_the_hashes(pw, monkeypatch, error) -> None:  # noqa: F811
    """The second read raises after the first read kept key hashes. After
    ``_run`` raises, the run key is None and each key set is empty.
    Mutation: drop the outer ``finally: reads.shape.forget()`` of ``_run``,
    and the hashes of ``customers`` stay, so this fails."""
    shapes: list[profiler._Shape] = []

    class _Kept(profiler._Shape):
        def __init__(self) -> None:
            super().__init__()
            shapes.append(self)

    monkeypatch.setattr(profiler, "_Shape", _Kept)
    reads = _fixture()
    _world(pw, {"customers": reads["customers"], "invoices": reads["invoices"]})
    real = profiler.mcp_tools.OrgReadRun.call

    async def _call(self, tool: str, args: dict[str, Any], **kw: Any) -> Any:
        if tool == "invoices":
            raise error
        return await real(self, tool, args, **kw)

    monkeypatch.setattr(profiler.mcp_tools.OrgReadRun, "call", _call)
    with pytest.raises(type(error)):
        _run(pw)
    [shape] = shapes
    assert "customers" in shape.entities and _forgotten(shape)


def test_an_error_in_the_joins_still_forgets_the_hashes(monkeypatch) -> None:
    """``_joins`` raises inside ``_Shape.body``. The run key is None and each
    key set is empty after the error. Mutation: call ``self.forget()`` after
    ``self._joins()`` with no ``finally`` in ``_Shape.body``, and the sets
    stay, so this fails."""
    shape = _shape(**_fixture())
    assert shape.entities["customers"].keyed

    def _broken(self: profiler._Shape) -> list[dict[str, Any]]:
        raise RuntimeError("joins broke")

    monkeypatch.setattr(profiler._Shape, "_joins", _broken)
    with pytest.raises(RuntimeError):
        shape.body()
    assert _forgotten(shape)


def test_a_join_makes_no_new_read(pw, monkeypatch) -> None:  # noqa: F811
    """The fake caller counts the same calls with and without the joins.
    Each argument of each call is an entity key. Mutation: add a keyed
    read by a child value, and this fails."""
    reads = _fixture()
    pw.tools = [_tool("modules"),
                _tool("records", schema={"type": "object", "required": ["module"],
                                         "properties": {"module": {"type": "string"}}})]
    pw.answers["modules"] = {"structuredContent": {"customers": reads["customers"],
                                                   "invoices": reads["invoices"]}}
    pw.answers["records"] = lambda args: _result(reads[args["module"]])
    out = _run(pw)
    assert out.outcome == profiler.SAVED and out.joins == 1
    with_joins = list(pw.calls)
    pw.calls.clear()
    pw.rows.clear()
    monkeypatch.setattr(profiler._Shape, "_joins", lambda self: [])
    assert _run(pw).joins == 0
    assert pw.calls == with_joins
    entities = {e["key"] for e in pw.saved[0]["body"]["code"]["entities"]}
    for _tool_name, args in with_joins:
        assert all(v in entities for v in args.values()), args


def test_joins_stay_out_of_the_hash_and_the_decide_state(dw) -> None:  # noqa: F811
    """Two runs with the same shape and other values give the same
    ``shape_hash``. No decide state holds a join key. Mutation: put the
    joins into ``_Shape.reduced``, or into ``state_of``, and this fails."""
    _world(dw, _fixture())
    first = _run(dw)
    assert first.outcome == profiler.SAVED and first.joins == 2
    other = _fixture()
    other["payments"] = [{"customer_id": c} for c in CUSTOMERS[:8]]
    _world(dw, other)
    second = _run(dw)
    assert second.shape_hash == first.shape_hash and second.outcome == profiler.SAME
    text = json.dumps([d["state"] for d in dw.decides])
    assert dw.decides
    for word in ("joins", "target_field", "verdict", "matched", "checked", "target"):
        assert word not in text, word


# ── The model and the size (§10.12.4, §10.12.5) ─────────────────────────────


def test_model_joins_gives_no_question() -> None:
    """A body with a ``confirmed``, a ``question`` and an ``admin`` join of
    the same four keys as the ``confirmed`` one gives the ``admin`` join
    only. Mutation: return each ``code`` join, or let ``code`` win over
    ``admin``, and this fails."""
    confirmed = {"kind": "join", "module": "invoices", "field": "customer_id",
                 "target": "customers", "target_field": "id", "verdict": "confirmed",
                 "matched": 1.0, "checked": 10}
    question = {**confirmed, "module": "payments", "verdict": "question", "matched": 0.75,
                "checked": 8}
    admin = {"kind": "join", "module": "invoices", "field": "customer_id",
             "target": "customers", "target_field": "id"}
    body = {"v": 1, "code": {"joins": [confirmed, question]}, "ai": {},
            "admin": {"joins": [admin]}}
    assert model_joins(body) == [admin]
    body["admin"] = {}
    assert model_joins(body) == [confirmed]
    assert model_joins({"v": 1, "code": {}, "ai": {}, "admin": {}}) == []
    assert model_joins(None) == []


def test_a_drop_of_the_figures_drops_the_joins(pw, monkeypatch, logs) -> None:  # noqa: F811
    """``_without_figures`` removes ``code.joins``, and ``Profile.joins`` is
    0. No field held a figure, so no ``figures_dropped`` event logs
    ``fields=0``. Mutation: keep the joins in ``_without_figures``, and
    ``code.joins`` stays, so this fails. Mutation: drop ``had and`` from the
    log condition of ``_write``, and the event logs, so this fails."""
    _sized_writer(pw, monkeypatch)
    cap = semantic_model.BODY_BYTES_MAX
    body = _big_code_body(cap - 3000)
    keys = [e["key"] for e in body["code"]["entities"]]
    body["code"]["joins"] = [
        {"kind": "join", "module": keys[i], "field": "amount_due", "target": keys[i + 1],
         "target_field": "amount_due", "verdict": "question"} for i in range(40)]
    assert shape_only(body) is None and semantic_model.body_bytes(body) > cap
    assert "joins" not in profiler._without_figures(copy.deepcopy(body))["code"]
    reads = SimpleNamespace(calls=1, left_out=0)
    out = asyncio.run(profiler._write(ORG, CID, body, "ab" * 32, reads, PAYER))
    assert out.outcome == profiler.SAVED and out.joins == 0
    assert "joins" not in pw.saved[0]["body"]["code"]
    assert logs.named("connections.profiler.figures_dropped") == []


def test_profile_joins_is_zero_with_no_saved_row(pw) -> None:  # noqa: F811
    """A run that saves no row gives ``joins`` 0. Mutation: count the joins
    of the body before the write, and this fails."""
    _world(pw, _fixture())
    assert _run(pw).joins == 2
    assert _run(pw).outcome == profiler.SAME
    assert _run(pw).joins == 0


# ── One copy of the join words ──────────────────────────────────────────────


def _defined(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                elts = target.elts if isinstance(target, ast.Tuple) else [target]
                names.update(t.id for t in elts if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


_WORDS = {"JOIN_SUFFIXES", "JOIN_VERDICTS", "JOIN_FIGURE_KEYS", "JOIN_PAIRS_MAX",
          "JOIN_SHARE", "model_joins"}


def test_the_gateway_defines_the_join_words_once() -> None:
    """A source scan finds each join word defined in
    ``crm_sync/catalogue.py`` only. Mutation: copy one into ``profiler.py``,
    and this fails. ``FIGURE_KEYS`` stays the six keys of §10.9."""
    found: dict[str, list[str]] = {}
    for path in _GATEWAY.rglob("*.py"):
        for name in _defined(path) & _WORDS:
            found.setdefault(name, []).append(str(path.relative_to(_GATEWAY)))
    assert found == {name: ["crm_sync/catalogue.py"] for name in _WORDS}
    assert {"matched", "checked"} == cat.JOIN_FIGURE_KEYS
    assert {"sample", "fill", "distinct", "len_min", "len_max", "patterns"} == cat.FIGURE_KEYS
    assert cat.JOIN_VERDICTS == ("confirmed", "question")
    assert cat.JOIN_SUFFIXES == ("id", "key", "code", "ref", "no")
    assert (cat.JOIN_SHARE, cat.SAMPLE_FLOOR) == (0.9, 5)
