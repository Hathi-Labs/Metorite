"""The dataset query, the hermetic half (WS-DATA DATA-2c, task 5410).

Spec: ``project-docs/specs/datasets.md`` §5.1, §5.3, §6.2, §6.3 and §11.2.
Modules: ``gateway/datasets/query.py`` (the compiler), ``acb_common/jsonb_casts.py``
(the shared casts), ``orchestrator/data_tools.py`` (the chat tool). The R8 half
is ``test_data_query_r8.py``.

1. The Studio casts did not change. ``_q_data`` gives the same text as before
   DATA-2c, byte for byte, through the shared module.
2. A hostile field name and a hostile value change no SQL text. Each key and
   each value goes to the parameters, never to the text.
3. Each shape of the one grammar compiles: a list, a sort, each op of each
   type, an aggregate with no group, and a group of each type.
4. An unknown op, an unknown measure, an unknown key and a bad limit are
   refused with the grammar's code. No second parser exists.
5. The statement reads only ``store.QUERY_SOURCE``, and never names a table.
6. The answer: the fold into ``other`` is exact, ``not_numbers`` counts the
   values that are not numbers, and the framed text has a byte cap.
7. The chat tool takes no org, member or run argument. Its caller comes from
   the run binding and the folded check of the run. With the flag off it
   refuses with ``off``, and the attach adds nothing.

Mutations, each red here: interpolate a key into ``_Binds.key`` (case 2).
Interpolate a value into ``_condition_sql`` (case 2). Drop the ``sort``
refusal of an aggregate (case 4). Drop the ``data_tools.attach`` step of
``_inject_api_connections`` (case 7). Read the flag nowhere in ``_caller``
(case 7).
"""

from __future__ import annotations

import ast
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings, jsonb_casts, studio_query
from acb_common.studio_fields import FieldSpec
from acb_common.studio_query import FIELD_UNKNOWN, OP_NOT_ALLOWED, VALUE_INVALID, QueryError

from gateway.datasets import query as dq
from gateway.datasets import store

_ROOT = Path(__file__).resolve().parents[2]
_CASTS = _ROOT / "packages" / "acb_common" / "acb_common" / "jsonb_casts.py"
_ORG = "00000000-0000-0000-0000-0000000000aa"
_HANDLE = "dset_" + "ab" * 16

COLUMNS = [
    {"name": "customer_name", "type": "text", "label": "Customer"},
    {"name": "branch_name", "type": "select"},
    {"name": "balance", "type": "money"},
    {"name": "total", "type": "number"},
    {"name": "due_date", "type": "date"},
    {"name": "updated_at", "type": "datetime"},
    {"name": "paid", "type": "checkbox"},
]

HOSTILE_KEY = "x'); DROP TABLE data_sets; --"
HOSTILE_VALUE = "'); DELETE FROM data_set_rows; -- ‮"


# ── 1. The Studio casts did not change ─────────────────────────────────────

#: ``_q_data(kind, 3)`` before DATA-2c, copied from the module at ``feebcc7eff``.
_STUDIO_GOLDEN = {
    "text": "(r.data ->> CAST(:fk3 AS text))",
    "email": "(r.data ->> CAST(:fk3 AS text))",
    "select": "(r.data ->> CAST(:fk3 AS text))",
    "person": "(r.data ->> CAST(:fk3 AS text))",
    "number": ("(CASE WHEN jsonb_typeof(r.data -> CAST(:fk3 AS text)) = 'number' "
               "THEN CAST(r.data ->> CAST(:fk3 AS text) AS numeric) END)"),
    "money": ("(CASE WHEN jsonb_typeof(r.data -> CAST(:fk3 AS text) -> 'minor') = 'number' "
              "THEN CAST(r.data -> CAST(:fk3 AS text) ->> 'minor' AS numeric) END)"),
    "date": ("(CASE WHEN jsonb_typeof(r.data -> CAST(:fk3 AS text)) = 'string' "
             "THEN CAST((r.data ->> CAST(:fk3 AS text)) || 'T00:00:00Z' AS timestamptz) END)"),
    "datetime": ("(CASE WHEN jsonb_typeof(r.data -> CAST(:fk3 AS text)) = 'string' "
                 "THEN CAST(r.data ->> CAST(:fk3 AS text) AS timestamptz) END)"),
    "checkbox": ("(CASE WHEN jsonb_typeof(r.data -> CAST(:fk3 AS text)) = 'boolean' "
                 "THEN CAST(r.data ->> CAST(:fk3 AS text) AS boolean) END)"),
}


@pytest.mark.parametrize("kind", sorted(_STUDIO_GOLDEN))
def test_1_the_studio_casts_are_the_same_text_byte_for_byte(kind: str) -> None:
    from gateway.studio.objects_store import _q_data

    assert _q_data(kind, 3) == _STUDIO_GOLDEN[kind]


def test_1_the_studio_store_and_the_dataset_compiler_import_the_one_module() -> None:
    store_src = (_ROOT / "apps/services/gateway/gateway/studio/objects_store.py").read_text(
        encoding="utf-8")
    fn = next(n for n in ast.parse(store_src).body
              if isinstance(n, ast.FunctionDef) and n.name == "_q_data")
    body = ast.get_source_segment(store_src, fn) or ""
    # Only the Studio relation keeps its own read. Each other cast is shared.
    assert body.count("jsonb_typeof") == 1 and body.count("jsonb_casts.") == 6
    query_src = (_ROOT / "apps/services/gateway/gateway/datasets/query.py").read_text(
        encoding="utf-8")
    assert "jsonb_casts." in query_src
    assert "jsonb_typeof" not in query_src, "the dataset compiler holds a copy of a cast"


def test_1_the_casts_module_is_pure() -> None:
    src = _CASTS.read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert imported <= {"__future__"}, imported
    assert "SELECT" not in src


# ── 2. A hostile key or value changes no SQL text ──────────────────────────


def _fields(key: str = "k") -> list[FieldSpec]:
    """One field of each grammar type, the first one named *key*."""
    return [FieldSpec(key=key, type="text", hot=True),
            FieldSpec(key="n", type="number", hot=True),
            FieldSpec(key="d", type="date", hot=True),
            FieldSpec(key="t", type="datetime", hot=True),
            FieldSpec(key="c", type="checkbox", hot=True)]


@pytest.mark.parametrize("make", [
    lambda k: {"filter": [{"field": k, "op": "eq", "value": "a"}]},
    lambda k: {"filter": [{"field": k, "op": "contains", "value": "a"}]},
    lambda k: {"filter": [{"field": k, "op": "is_empty", "value": True}]},
    lambda k: {"sort": {"field": k, "dir": "desc"}},
    lambda k: {"group_by": {"field": k}, "measures": [{"op": "sum", "field": "n"}]},
])
def test_2_a_hostile_field_name_changes_no_sql_text(make: Any) -> None:
    plain = dq.build(_fields("k"), make("k"))
    hostile = dq.build(_fields(HOSTILE_KEY), make(HOSTILE_KEY))
    assert hostile.sql == plain.sql
    assert HOSTILE_KEY not in hostile.sql
    assert HOSTILE_KEY in hostile.params.values()
    assert {k: v for k, v in hostile.params.items() if v != HOSTILE_KEY} == \
        {k: v for k, v in plain.params.items() if v != "k"}


@pytest.mark.parametrize(("op", "value"), [
    ("eq", HOSTILE_VALUE), ("ne", HOSTILE_VALUE), ("in", [HOSTILE_VALUE, "b"]),
    ("contains", HOSTILE_VALUE),
])
def test_2_a_hostile_value_changes_no_sql_text(op: str, value: Any) -> None:
    plain_value = ["a", "b"] if op == "in" else "a"
    plain = dq.build(_fields(), {"filter": [{"field": "k", "op": op, "value": plain_value}]})
    hostile = dq.build(_fields(), {"filter": [{"field": "k", "op": op, "value": value}]})
    assert hostile.sql == plain.sql
    assert "DELETE" not in hostile.sql and "DROP" not in hostile.sql
    flat = json.dumps(hostile.params, default=str)
    assert "DELETE FROM data" in flat  # `contains` escapes the `_` of the pattern


def test_2_a_hostile_column_name_is_not_a_field_and_is_not_echoed() -> None:
    fields = dq.fields_of([{"name": HOSTILE_KEY, "type": "number"}, *COLUMNS,
                           {"name": "Balance", "type": "money"}, {"type": "text"}, "x"])
    assert [f.key for f in fields] == [c["name"] for c in COLUMNS]
    with pytest.raises(QueryError) as err:
        dq.compile_query([{"name": HOSTILE_KEY, "type": "number"}],
                         {"filter": [{"field": HOSTILE_KEY, "op": "eq", "value": 1}]})
    assert err.value.code == FIELD_UNKNOWN
    assert HOSTILE_KEY not in err.value.message and "DROP" not in err.value.message


def test_2_no_value_of_any_query_reaches_the_sql_text() -> None:
    sentinel = "ValueSentinel4471"
    queries = [
        {"filter": [{"field": "customer_name", "op": "eq", "value": sentinel}]},
        {"filter": [{"field": "branch_name", "op": "in", "value": [sentinel]}],
         "group_by": {"field": "customer_name"}, "measures": [{"op": "count"}]},
        {"filter": [{"field": "customer_name", "op": "contains", "value": sentinel}],
         "sort": {"field": "balance", "dir": "asc"}, "limit": 3},
    ]
    for one in queries:
        compiled = dq.compile_query(COLUMNS, one)
        assert sentinel not in compiled.sql
        for key in ("customer_name", "branch_name", "balance"):
            assert key not in compiled.sql


# ── 3. Each shape of the grammar compiles ──────────────────────────────────

_SHAPES: list[dict[str, Any]] = [
    {},
    {"limit": 1},
    {"sort": {"field": "balance", "dir": "desc"}, "limit": 10},
    {"sort": {"field": "due_date"}},
    {"filter": [{"field": "customer_name", "op": "eq", "value": "Acme"}]},
    {"filter": [{"field": "customer_name", "op": "ne", "value": "Acme"}]},
    {"filter": [{"field": "customer_name", "op": "in", "value": ["A", "B"]}]},
    {"filter": [{"field": "customer_name", "op": "contains", "value": "50%_off"}]},
    {"filter": [{"field": "customer_name", "op": "is_empty", "value": False}]},
    {"filter": [{"field": "balance", "op": "gt", "value": 0}]},
    {"filter": [{"field": "balance", "op": "lte", "value": 1250.5}]},
    {"filter": [{"field": "total", "op": "in", "value": [1, 2.5]}]},
    {"filter": [{"field": "total", "op": "is_empty"}]},
    {"filter": [{"field": "due_date", "op": "eq", "value": "2026-09-30"}]},
    {"filter": [{"field": "due_date", "op": "lt", "value": "2026-09-30"}]},
    {"filter": [{"field": "updated_at", "op": "gte", "value": "2026-09-30T10:00:00Z"}]},
    {"filter": [{"field": "paid", "op": "eq", "value": True}]},
    {"filter": [{"field": "paid", "op": "ne", "value": True}]},
    {"measures": [{"op": "count"}]},
    {"measures": [{"op": "sum", "field": "balance"}, {"op": "average", "field": "total"}]},
    {"group_by": {"field": "customer_name"}, "measures": [{"op": "sum", "field": "balance"}]},
    {"group_by": {"field": "branch_name"}, "limit": 5},
    {"group_by": {"field": "total"}},
    {"group_by": {"field": "paid"}, "measures": [{"op": "count"}]},
    {"group_by": {"field": "due_date", "bucket": "month"}},
    {"group_by": {"field": "updated_at", "bucket": "day"}},
    {"filter": [{"field": "balance", "op": "gt", "value": 0}],
     "group_by": {"field": "customer_name"},
     "measures": [{"op": "average", "field": "balance"}, {"op": "count"}]},
]


@pytest.mark.parametrize("shape", _SHAPES, ids=lambda s: json.dumps(s)[:60])
def test_3_each_shape_of_the_grammar_compiles(shape: dict[str, Any]) -> None:
    compiled = dq.compile_query(COLUMNS, shape)
    aggregate = "group_by" in shape or "measures" in shape
    assert compiled.kind == ("aggregate" if aggregate else "list")
    assert f"FROM {store.QUERY_SOURCE} d" in compiled.sql
    assert compiled.limit == shape.get("limit", dq.MAX_GROUPS if aggregate else dq.MAX_LIST_ROWS)
    # Each bind of the text is a parameter, and each parameter is bound.
    assert set(re.findall(r"(?<![:\w]):(\w+)", compiled.sql)) == set(compiled.params)


def test_3_a_date_eq_is_the_whole_day_in_utc() -> None:
    compiled = dq.compile_query(COLUMNS, {"filter": [
        {"field": "due_date", "op": "eq", "value": "2026-09-30"}]})
    values = [v for v in compiled.params.values() if isinstance(v, datetime)]
    assert values == [datetime(2026, 9, 30, tzinfo=UTC), datetime(2026, 10, 1, tzinfo=UTC)]


def test_3_money_reads_as_a_plain_number_in_major_units() -> None:
    """§6.2: a dataset money cell is the source's plain number. A filter takes
    1250.5, not a whole number of minor units as a Studio money field does."""
    compiled = dq.compile_query(COLUMNS, {"filter": [{"field": "balance", "op": "gt",
                                                      "value": 1250.5}]})
    assert Decimal("1250.5") in compiled.params.values()
    assert "'minor'" not in compiled.sql


def test_3_the_source_casts_never_raise_on_a_bad_value() -> None:
    """Each cast of a source value sits in the THEN of a CASE whose WHEN
    checks the shape (R8 proves it on Postgres)."""
    for sql in (jsonb_casts.number_of("d.row", "K", source=True),
                jsonb_casts.date_of("d.row", "K", source=True),
                jsonb_casts.datetime_of("d.row", "K", source=True)):
        assert sql.startswith("(CASE WHEN jsonb_typeof(d.row -> K)")
        assert " ~ '" in sql


# ── 4. Refusals with the grammar's code ────────────────────────────────────


@pytest.mark.parametrize(("query", "code"), [
    ({"filter": [{"field": "customer_name", "op": "like", "value": "a"}]}, OP_NOT_ALLOWED),
    ({"filter": [{"field": "customer_name", "op": "regex", "value": "a"}]}, OP_NOT_ALLOWED),
    ({"filter": [{"field": "balance", "op": "contains", "value": "1"}]}, OP_NOT_ALLOWED),
    ({"filter": [{"field": "due_date", "op": "ne", "value": "2026-01-01"}]}, OP_NOT_ALLOWED),
    ({"measures": [{"op": "min", "field": "balance"}]}, OP_NOT_ALLOWED),
    ({"measures": [{"op": "max", "field": "balance"}]}, OP_NOT_ALLOWED),
    ({"measures": [{"op": "sum", "field": "customer_name"}]}, OP_NOT_ALLOWED),
    ({"filter": [{"field": "nope", "op": "eq", "value": "a"}]}, FIELD_UNKNOWN),
    ({"group_by": {"field": "nope"}}, FIELD_UNKNOWN),
    ({"sql": "SELECT 1"}, VALUE_INVALID),
    ({"group_by": {"field": "customer_name"}, "sort": {"field": "balance"}}, VALUE_INVALID),
    ({"limit": 0}, VALUE_INVALID),
    ({"limit": dq.MAX_LIST_ROWS + 1}, VALUE_INVALID),
    ({"measures": [{"op": "count"}], "limit": dq.MAX_GROUPS + 1}, VALUE_INVALID),
    ({"limit": True}, VALUE_INVALID),
    ({"filter": [{"field": "balance", "op": "gt", "value": "1 OR 1=1"}]}, VALUE_INVALID),
    ("SELECT * FROM data_set_rows", VALUE_INVALID),
])
def test_4_a_bad_query_is_refused_with_the_grammar_code(query: Any, code: str) -> None:
    with pytest.raises(QueryError) as err:
        dq.compile_query(COLUMNS, query)
    assert err.value.code == code


def test_4_the_compiler_keeps_no_second_parser() -> None:
    src = (_ROOT / "apps/services/gateway/gateway/datasets/query.py").read_text(encoding="utf-8")
    assert "studio_query.parse_query(" in src and "studio_query.parse_aggregate(" in src
    assert "OPS_BY_TYPE" not in src and "MEASURE_OPS" not in src


# ── 5. The statement reads the source of the store only ────────────────────


@pytest.mark.parametrize("shape", _SHAPES[:6] + _SHAPES[18:], ids=lambda s: json.dumps(s)[:60])
def test_5_the_statement_reads_the_source_only(shape: dict[str, Any]) -> None:
    compiled = dq.compile_query(COLUMNS, shape)
    assert "data_set" not in compiled.sql
    assert store.QUERY_SOURCE_PARAM not in compiled.params
    assert not compiled.sql.lstrip().upper().startswith("WITH")
    for word in ("INSERT", "UPDATE", "DELETE", "DROP", ";"):
        assert word not in compiled.sql.upper()


# ── 6. The answer ──────────────────────────────────────────────────────────


def _set(state: str = "ready", stopped_by: str | None = None) -> store.DataSet:
    return store.DataSet(handle=_HANDLE, source_kind="api", connection_id="c", op="list",
                         args={}, columns=COLUMNS, row_count=1000, bytes=1, state=state,
                         stopped_by=stopped_by, created_at=None, expires_at=None)


def test_6_the_fold_into_other_is_exact_and_not_numbers_counts() -> None:
    query = {"group_by": {"field": "customer_name"},
             "measures": [{"op": "sum", "field": "balance"}, {"op": "average", "field": "balance"}],
             "limit": 2}
    compiled = dq.compile_query(COLUMNS, query)
    rows = [
        {"total": 1, "g": None, "n": 10, "s0": Decimal("100.50"), "c0": 8, "x0": 2},
        {"total": 0, "g": "A", "n": 4, "s0": Decimal("60.25"), "c0": 4, "x0": 0},
        {"total": 0, "g": "B", "n": 3, "s0": Decimal("30.00"), "c0": 2, "x0": 1},
        {"total": 0, "g": "C", "n": 3, "s0": Decimal("10.25"), "c0": 2, "x0": 1},
    ]
    body = dq.answer(_set("partial", "rows"), compiled, rows, query)
    assert body["matched"] == 10
    assert body["totals"] == {"rows": 10, "sum(balance)": "100.50", "average(balance)": "12.5625"}
    assert [g["key"] for g in body["groups"]] == ["A", "B"]
    assert body["other"] == {"rows": 3, "sum(balance)": "10.25", "average(balance)": "5.125"}
    assert body["not_numbers"] == {"balance": 2}
    assert (body["state"], body["partial"], body["stopped_by"]) == ("partial", True, "rows")
    assert body["query"]["limit"] == 2


def test_6_a_list_keeps_the_columns_of_the_set() -> None:
    compiled = dq.compile_query(COLUMNS, {"limit": 2})
    rows = [{"ord": 0, "row": json.dumps({"customer_name": "A", "secret_x": 1}), "matched": 5},
            {"ord": 1, "row": {"customer_name": "B"}, "matched": 5}]
    body = dq.answer(_set(), compiled, rows, {"limit": 2})
    assert body["rows"] == [{"customer_name": "A"}, {"customer_name": "B"}]
    assert (body["matched"], body["more"], body["state"]) == (5, True, "complete")


def test_6_the_framed_answer_is_capped_and_cleaned() -> None:
    from orchestrator import data_tools

    rows = [{"customer_name": "x​" + "y" * 5000} for _ in range(20)]
    body = {"dataset": _HANDLE, "matched": 20, "rows": rows, "more": False}
    text = data_tools.answer_text(body)
    assert len(text.encode("utf-8")) <= data_tools.MAX_ANSWER_BYTES
    assert "TOOL DATA" in text and "​" not in text and "y" * 2100 not in text
    assert "[cut: 5001 characters in all]" in text  # "x" and 5000 "y", the hidden one gone


@pytest.mark.parametrize("value", ["y" * 2500, "é" * 2500, "日" * 2500])
def test_6_one_huge_row_keeps_its_row_with_the_values_cut(value: str) -> None:
    from orchestrator import data_tools

    # One row of about 40 KiB or more, with a long text in each of 100 keys.
    # ``ensure_ascii`` makes each non-ASCII character 6 bytes of JSON.
    row = {f"c{i:03d}": value for i in range(100)}
    body = {"dataset": _HANDLE, "matched": 7, "rows": [row], "more": False}
    text = data_tools.answer_text(body)
    assert len(text.encode("utf-8")) <= data_tools.MAX_ANSWER_BYTES
    assert '"rows": []' not in text and '"c000"' in text and "[cut:" in text
    assert '"more": false' in text  # no row was dropped, so none is reported as dropped


def test_6_rows_are_dropped_only_after_the_values_are_cut() -> None:
    from orchestrator import data_tools

    rows = [{f"c{i:03d}": "日" * 400 for i in range(100)} for _ in range(20)]
    body = {"dataset": _HANDLE, "matched": 20, "rows": rows, "more": False}
    text = data_tools.answer_text(body)
    assert len(text.encode("utf-8")) <= data_tools.MAX_ANSWER_BYTES
    assert '"rows": []' not in text


def test_6_an_average_and_a_fold_stay_exact_past_28_digits() -> None:
    query = {"group_by": {"field": "customer_name"},
             "measures": [{"op": "sum", "field": "balance"}, {"op": "average", "field": "balance"}],
             "limit": 1}
    compiled = dq.compile_query(COLUMNS, query)
    e30 = 10**30  # a Decimal made of an int is exact, and a sum of ints is too
    big = Decimal(e30)
    rows = [
        {"total": 1, "g": None, "n": 3, "s0": Decimal(e30 * 3 + 1), "c0": 3, "x0": 0},
        {"total": 0, "g": "A", "n": 1, "s0": big, "c0": 1, "x0": 0},
        {"total": 0, "g": "B", "n": 2, "s0": Decimal(e30 * 2 + 1), "c0": 2, "x0": 0},
    ]
    body = dq.answer(_set(), compiled, rows, query)
    assert body["totals"]["sum(balance)"] == str(e30 * 3 + 1)
    assert body["totals"]["average(balance)"] == "1000000000000000000000000000000.333333"
    assert body["groups"][0]["average(balance)"] == str(e30)
    assert body["other"]["sum(balance)"] == str(e30 * 2 + 1)
    assert body["other"]["average(balance)"] == "1000000000000000000000000000000.5"


# ── 7. The chat tool ───────────────────────────────────────────────────────


@pytest.fixture
def flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.unit import _api_call_fakes as fakes

    monkeypatch.setattr(get_settings(), "datasets_orgs", _ORG, raising=False)
    fakes.use_redis(monkeypatch, fakes.FakeRedis())  # the query limiter (task 5508)


def _bind(monkeypatch: pytest.MonkeyPatch, org: str = _ORG, member: str = "alice@data.test") -> None:
    from orchestrator import api_tools

    monkeypatch.setattr(api_tools, "_bound_org", lambda: org)
    monkeypatch.setattr(api_tools, "_bound_member", lambda: member)


def _tool(has: Any = None) -> Any:
    from orchestrator import data_tools

    binding = data_tools.Binding(org=_ORG, member="alice@data.test",
                                 has=has or (lambda _p: True))
    (tool,) = data_tools.build_tools(binding)
    return tool


def test_7_the_tool_takes_no_org_member_or_run_argument() -> None:
    from orchestrator import data_tools

    tool = _tool()
    schema = data_tools._input_schema()
    assert tool.name == "data_query"
    assert set(schema["properties"]) == {"dataset", "query"}
    assert schema["required"] == ["dataset"] and schema["additionalProperties"] is False
    assert set(schema["properties"]["query"]["properties"]) == set(dq.QUERY_KEYS)
    assert tool.func.__tool_risk__ == {"read_only": True, "destructive": False,
                                       "idempotent": True, "open_world": False}


async def test_7_the_caller_is_the_run_binding_and_its_folded_check(
        flag_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _bind(monkeypatch)
    seen: list[Any] = []

    async def _run(caller: Any, handle: Any, query: Any) -> Any:
        seen.append(caller)
        return dq.Outcome(None, store.NOT_FOUND, "not_found")

    monkeypatch.setattr(dq, "run_query", _run)

    def folded(_perm: str) -> bool:
        return False

    out = await _tool(folded).func(dataset=_HANDLE, query={})
    assert out == store.NOT_FOUND
    assert (seen[0].organization_id, seen[0].email) == (_ORG, "alice@data.test")
    assert seen[0].has_permission is folded


async def test_7_with_the_flag_off_the_tool_refuses_off_with_no_session(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)
    _bind(monkeypatch)

    def _no_session(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a session opened with the flag off")

    monkeypatch.setattr(store, "tenant_session", _no_session)
    assert await _tool().func(dataset=_HANDLE, query={}) == store.OFF_TEXT
    assert (await dq.run_query(SimpleNamespace(organization_id=_ORG, email="a@x.test",
                                               has_permission=lambda _p: True),
                               _HANDLE, {})).refusal == store.OFF_TEXT
    assert await store.query_set(SimpleNamespace(organization_id=_ORG, email="a@x.test",
                                                 has_permission=lambda _p: True),
                                 _HANDLE, lambda _s: None, timeout_ms=1) is None


async def test_7_another_org_or_member_on_the_frame_is_not_found(
        flag_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    async def _never(*_a: Any) -> Any:
        raise AssertionError("the query ran for another binding")

    monkeypatch.setattr(dq, "run_query", _never)
    _bind(monkeypatch, org="00000000-0000-0000-0000-0000000000bb")
    assert await _tool().func(dataset=_HANDLE) == store.NOT_FOUND
    _bind(monkeypatch, member="mallory@data.test")
    assert await _tool().func(dataset=_HANDLE) == store.NOT_FOUND


async def test_7_a_bad_handle_is_not_found_with_no_session(
        flag_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _bind(monkeypatch)
    monkeypatch.setattr(store, "tenant_session", lambda *_a, **_k: (_ for _ in ()).throw(
        AssertionError("a session opened for a bad handle")))
    for bad in ("ds_" + "ab" * 16, "dset_x", "", None, 7):
        assert await _tool().func(dataset=bad) == store.NOT_FOUND


async def test_7_the_injection_attaches_the_tool_with_the_run_gate(
        flag_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from orchestrator import _tool_injection, api_tools, data_tools, mirror_tools

    from tests.unit._maf_mcp_fakes import native_agent

    def has(_p: str) -> bool:
        return True

    monkeypatch.setattr(_tool_injection, "_api_run_gate", lambda *a, **k: (_ORG, "alice@data.test", has))

    async def _none(*_a: Any, **_k: Any) -> list[str]:
        return []

    monkeypatch.setattr(api_tools, "attach", _none)
    monkeypatch.setattr(mirror_tools, "attach", _none)
    agent = native_agent()
    names = await _tool_injection._inject_api_connections(
        agent, "orchestrator", organization_id=_ORG, is_authorized=object())
    held = [t for t in agent.default_options.get("tools") or [] if t.name == "data_query"]
    assert len(held) == 1 and names == frozenset()

    off = native_agent()
    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)
    await _tool_injection._inject_api_connections(
        off, "orchestrator", organization_id=_ORG, is_authorized=object())
    assert not [t for t in off.default_options.get("tools") or []
                if t.name in data_tools.TOOL_NAMES]


async def test_7_a_grammar_refusal_and_a_timeout_give_fixed_texts(
        flag_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    caller = SimpleNamespace(organization_id=_ORG, email="a@x.test", has_permission=lambda _p: True)

    async def _slow(*_a: Any, **_k: Any) -> Any:
        raise store.DataSetQueryTimeout()

    monkeypatch.setattr(store, "query_set", _slow)
    assert (await dq.run_query(caller, _HANDLE, {})).refusal == dq.TOO_SLOW_TEXT
    assert dq.TOO_SLOW_TEXT == "This query took too long. Narrow the filter."

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(store, "query_set", _boom)
    got = await dq.run_query(caller, _HANDLE, {})
    assert got.refusal == dq.FAILED_TEXT and "hunter2" not in got.refusal
    got = await dq.run_query(caller, _HANDLE, ["not", "a", "query"])
    assert got.code == VALUE_INVALID


async def test_7_an_answer_that_raises_gives_the_failed_text(
        flag_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    caller = SimpleNamespace(organization_id=_ORG, email="a@x.test", has_permission=lambda _p: True)

    async def _got(_caller: Any, _handle: Any, make: Any, **_k: Any) -> Any:
        return _set(), make(_set()), []

    def _raise(*_a: Any, **_k: Any) -> Any:
        raise ArithmeticError("secret-value-42")

    monkeypatch.setattr(store, "query_set", _got)
    monkeypatch.setattr(dq, "answer", _raise)
    got = await dq.run_query(caller, _HANDLE, {})
    assert (got.body, got.refusal, got.code) == (None, dq.FAILED_TEXT, "failed")


def test_7_the_limit_schema_says_the_two_caps() -> None:
    from orchestrator import data_tools

    limit = data_tools._input_schema()["properties"]["query"]["properties"]["limit"]
    assert limit["maximum"] == dq.MAX_GROUPS == 50 and dq.MAX_LIST_ROWS == 20
    assert "20" in limit["description"] and "50" in limit["description"]


def test_7_the_query_numbers_live_in_bounds() -> None:
    from gateway.datasets import bounds

    assert (dq.QUERY_SECONDS, dq.MAX_LIST_ROWS, dq.MAX_GROUPS) == (
        bounds.QUERY_SECONDS, bounds.MAX_LIST_ROWS, bounds.MAX_GROUPS)
    assert "QUERY_SECONDS =" not in Path(dq.__file__).read_text(encoding="utf-8")


# ── 8. The `age` bucket of a dataset (DATA-2d, task 5411) ──────────────────
#
# Spec: ``datasets.md`` §6.2. The dataset list adds ``age`` to the shared
# ``day`` and ``month``. ``test_data_query_r8.py`` test 9 proves the groups
# on Postgres. Mutations, each red here: pass no ``buckets`` in ``build``
# (the dataset takes age). Interpolate an edge or a label into the SQL text
# (the bound values). Read a ``date`` value in the org zone (the zone of a
# day). Order the age groups by the first measure (the order).

_AGE = {"field": "due_date", "bucket": "age", "edges": [30, 60, 90]}
_AGE_LABELS = ("not due", "1-30", "31-60", "61-90", "over 90", "no date")


def test_8_the_dataset_list_takes_age_and_keeps_day_and_month() -> None:
    assert dq.BUCKETS == ("day", "month", "age")
    compiled = dq.compile_query(COLUMNS, {"group_by": _AGE, "measures": [{"op": "count"}]})
    assert compiled.kind == "aggregate" and compiled.group == "due_date"
    for bucket in ("day", "month"):
        dq.compile_query(COLUMNS, {"group_by": {"field": "due_date", "bucket": bucket}})


def test_8_the_labels_follow_the_edges() -> None:
    assert dq.age_labels([30, 60, 90]) == _AGE_LABELS
    assert dq.age_labels([1]) == ("not due", "1-1", "over 1", "no date")
    assert dq.age_labels([7, 14]) == ("not due", "1-7", "8-14", "over 14", "no date")


@pytest.mark.parametrize(("group_by", "code"), [
    ({"field": "customer_name", "bucket": "age", "edges": [30]}, VALUE_INVALID),
    ({"field": "balance", "bucket": "age", "edges": [30]}, VALUE_INVALID),
    ({"field": "due_date", "bucket": "age"}, VALUE_INVALID),
    ({"field": "due_date", "bucket": "age", "edges": [60, 30]}, VALUE_INVALID),
    ({"field": "due_date", "bucket": "month", "edges": [30]}, VALUE_INVALID),
    ({"field": "due_date", "bucket": "week"}, VALUE_INVALID),
])
def test_8_a_bad_age_group_is_refused_with_the_grammar_code(group_by: Any, code: str) -> None:
    with pytest.raises(QueryError) as err:
        dq.compile_query(COLUMNS, {"group_by": group_by})
    assert err.value.code == code


def test_8_each_edge_label_and_the_zone_are_bound() -> None:
    compiled = dq.compile_query(COLUMNS, {"group_by": _AGE,
                                          "measures": [{"op": "sum", "field": "balance"}]})
    values = list(compiled.params.values())
    assert [v for v in values if v is store.ORG_ZONE] == [store.ORG_ZONE]
    assert [v for v in values if isinstance(v, int) and v in (30, 60, 90)] == [30, 60, 90]
    assert set(_AGE_LABELS) <= {v for v in values if isinstance(v, str)}
    for text in ("not due", "over", "no date", " 30", " 60", " 90", "UTC'", "due_date"):
        assert text not in compiled.sql.replace("AT TIME ZONE 'UTC'", "")
    assert set(re.findall(r"(?<![:\w]):(\w+)", compiled.sql)) == set(compiled.params)
    assert f"FROM {store.QUERY_SOURCE} d CROSS JOIN LATERAL" in compiled.sql
    assert "data_set" not in compiled.sql


def test_8_a_date_is_its_own_day_and_a_datetime_reads_the_org_zone() -> None:
    date_sql = dq.compile_query(COLUMNS, {"group_by": _AGE}).sql
    zone = next(k for k, v in dq.compile_query(COLUMNS, {"group_by": _AGE}).params.items()
                if v is store.ORG_ZONE)
    assert date_sql.count(f"AT TIME ZONE CAST(:{zone} AS text)") == 1  # the query day only
    assert "AS timestamptz) END) END) END) AT TIME ZONE 'UTC' AS date)" in date_sql
    at = dq.compile_query(COLUMNS, {"group_by": {**_AGE, "field": "updated_at"}})
    at_zone = next(k for k, v in at.params.items() if v is store.ORG_ZONE)
    assert at.sql.count(f"AT TIME ZONE CAST(:{at_zone} AS text)") == 2  # today and the row


def test_8_the_age_groups_come_in_age_order_and_no_date_last() -> None:
    compiled = dq.compile_query(COLUMNS, {"group_by": _AGE,
                                          "measures": [{"op": "sum", "field": "balance"}]})
    assert "GROUP BY GROUPING SETS ((m.g, m.o), ())" in compiled.sql
    assert compiled.sql.endswith(
        f"ORDER BY GROUPING(m.g) DESC, m.o LIMIT CAST(:{next(reversed(compiled.params))} "
        "AS integer)")
    assert "DESC NULLS LAST" not in compiled.sql
    # The rank of each label: no date is last, over 90 is before it.
    assert "WHEN ag.a IS NULL THEN 5 WHEN ag.a <= 0 THEN 0" in compiled.sql
    assert "ELSE 4 END) AS o" in compiled.sql


def test_8_an_age_answer_keeps_the_order_and_never_folds_an_age_group() -> None:
    """Fix round P3: a limit under the count of age groups folds nothing into
    ``other``, so overdue rows and rows with no date never mix. Mutation:
    drop the ``max`` of the age limit in ``build`` -> red."""
    query = {"group_by": _AGE, "measures": [{"op": "count"}], "limit": 3}
    compiled = dq.compile_query(COLUMNS, query)
    assert compiled.limit == len(_AGE_LABELS) == 6
    rows = [{"total": 1, "g": None, "n": 10}] + [
        {"total": 0, "g": label, "n": n} for label, n in
        (("not due", 1), ("1-30", 4), ("61-90", 2), ("over 90", 2), ("no date", 1))]
    body = dq.answer(_set(), compiled, rows, query)
    assert [g["key"] for g in body["groups"]] == [
        "not due", "1-30", "61-90", "over 90", "no date"]
    assert body["other"] is None
    assert body["query"]["group_by"] == _AGE and body["query"]["limit"] == 6
    # A limit over the count of the groups stays, and a value group keeps its limit.
    assert dq.compile_query(COLUMNS, {"group_by": _AGE, "limit": 9}).limit == 9
    assert dq.compile_query(COLUMNS, {"group_by": {"field": "customer_name"},
                                      "limit": 3}).limit == 3


def test_8_the_sort_refusal_names_the_age_order_too() -> None:
    """Fix round P3: the model reads this text, so it is true for an age group.
    Mutation: the old text with the first measure only -> red."""
    for group in (_AGE, {"field": "customer_name"}):
        with pytest.raises(QueryError) as err:
            dq.compile_query(COLUMNS, {"group_by": group, "sort": {"field": "balance"}})
        assert err.value.message == dq.AGGREGATE_SORT_TEXT
    assert "first measure" in dq.AGGREGATE_SORT_TEXT and "age order" in dq.AGGREGATE_SORT_TEXT


def test_8_age_takes_a_filter_and_an_average() -> None:
    compiled = dq.compile_query(COLUMNS, {
        "filter": [{"field": "branch_name", "op": "eq", "value": "Pune"}],
        "group_by": _AGE, "measures": [{"op": "average", "field": "balance"}]})
    assert "avg(" not in compiled.sql.split("ORDER BY")[1], "the age order, not the mean"
    assert "Pune" in compiled.params.values() and "Pune" not in compiled.sql
    assert set(re.findall(r"(?<![:\w]):(\w+)", compiled.sql)) == set(compiled.params)


def test_8_a_hostile_key_with_age_changes_no_sql_text() -> None:
    fields = _fields("k")
    plain = dq.build(fields, {"group_by": {"field": "d", "bucket": "age", "edges": [30]}})
    hostile_fields = [*fields[:2], FieldSpec(key=HOSTILE_KEY, type="date", hot=True), *fields[3:]]
    hostile = dq.build(hostile_fields,
                       {"group_by": {"field": HOSTILE_KEY, "bucket": "age", "edges": [30]}})
    assert hostile.sql == plain.sql and HOSTILE_KEY not in hostile.sql


def test_8_the_tool_schema_offers_age_with_its_edges() -> None:
    from acb_common.studio_query import MAX_AGE_DAYS, MAX_AGE_EDGES
    from orchestrator import data_tools

    query = data_tools._input_schema()["properties"]["query"]
    group = query["properties"]["group_by"]["anyOf"][0]["properties"]
    assert group["bucket"]["enum"] == ["day", "month", "age"]
    assert group["edges"]["maxItems"] == MAX_AGE_EDGES
    assert group["edges"]["items"]["maximum"] == MAX_AGE_DAYS
    assert "age" in query["description"] and "[30, 60, 90]" in query["description"]


def test_a_dataset_query_refuses_a_second_group_key() -> None:
    """C2d-b gave the one grammar a second key. This store reads one, so it
    must refuse two. Mutation: drop the check, and the second key is lost."""
    fields = _fields("k")
    with pytest.raises(QueryError) as err:
        dq.build(fields, {"group_by": [{"field": "k"}, {"field": "n"}]})
    assert err.value.code == VALUE_INVALID and err.value.message == dq.ONE_GROUP_TEXT
    forms = studio_query.aggregate_input_schema(dq.BUCKETS)["properties"]["group_by"]["anyOf"]
    assert [f.get("type") for f in forms] == ["object", "null"]
