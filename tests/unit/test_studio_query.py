"""WS-STU C2a — the object query, with no database.

Spec: ``project-docs/specs/ai_studio.md`` §3.1 and the §14 C2a row. Code:
``acb_common/studio_query.py`` (the grammar) and the query section of
``gateway/studio/objects_store.py`` (the SQL). ``test_studio_query_r8.py``
runs the SQL on a real Postgres.

**The mutation Q3 (R7).** In ``objects_store._q_hot``, write the key into
the SQL: ``row = _q_hot_row(i, rid).replace(f"CAST(:fk{i} AS text)", f"'{cond.field.key}'")``.
``test_no_fstring_in_the_query_sql_takes_a_value`` and
``test_a_hostile_key_or_value_never_reaches_the_sql`` go red.
"""

from __future__ import annotations

import ast
import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acb_common import studio_fields as sf
from acb_common import studio_query as sq
from acb_common.paging import page_line
from acb_common.studio_query import Condition, Query, QueryError
from gateway.studio import data_publish
from gateway.studio import objects_store as store

_ROOT = Path(__file__).resolve().parents[2]
_STORE = _ROOT / "apps/services/gateway/gateway/studio/objects_store.py"
_GRAMMAR = _ROOT / "packages/acb_common/acb_common/studio_query.py"

_SPECS: list[dict[str, Any]] = [
    {"key": "name", "type": "text", "hot": True},
    {"key": "mail", "type": "email", "hot": True},
    {"key": "status", "type": "select", "options": ["open", "done"], "hot": True},
    {"key": "hours", "type": "number", "hot": True},
    {"key": "fee", "type": "money", "hot": True},
    {"key": "day", "type": "date", "hot": True},
    {"key": "at", "type": "datetime", "hot": True},
    {"key": "paid", "type": "checkbox", "hot": True},
    {"key": "note", "type": "text"},
    {"key": "body", "type": "longText"},
    {"key": "tags", "type": "text", "many": True},
    {"key": "owner", "type": "person"},
]
FIELDS = [sf.parse_field_spec(s) for s in _SPECS]
BY_KEY = {f.key: f for f in FIELDS}


def _parse(filter: Any = None, sort: Any = None) -> Query:
    return sq.parse_query(FIELDS, filter, sort)


def _one(field: str, op: str, value: Any = None) -> Condition:
    item: dict[str, Any] = {"field": field, "op": op}
    if value is not None:
        item["value"] = value
    return _parse([item]).conditions[0]


def _refused(code: str, filter: Any = None, sort: Any = None) -> QueryError:
    with pytest.raises(QueryError) as refused:
        _parse(filter, sort)
    assert refused.value.code == code, (refused.value.code, refused.value.message)
    return refused.value


# ── The op table ────────────────────────────────────────────────────────────


def test_the_op_table_of_each_type() -> None:
    assert dict(sq.OPS_BY_TYPE) == {
        "text": {"eq", "ne", "in", "contains", "is_empty"},
        "email": {"eq", "ne", "in", "contains", "is_empty"},
        "select": {"eq", "ne", "in", "is_empty"},
        "number": {"eq", "ne", "lt", "lte", "gt", "gte", "in", "is_empty"},
        "money": {"eq", "ne", "lt", "lte", "gt", "gte", "in", "is_empty"},
        "date": {"eq", "lt", "lte", "gt", "gte", "is_empty"},
        "datetime": {"eq", "lt", "lte", "gt", "gte", "is_empty"},
        "checkbox": {"eq", "ne", "is_empty"},
        "relation": {"eq", "ne", "in", "is_empty"},
        # C8a: a person has the ops of a relation, and no order.
        "person": {"eq", "ne", "in", "is_empty"},
    }
    # The op table holds the hot types, so each op can use the side table.
    assert set(sq.OPS_BY_TYPE) == set(sf.HOT_TYPES)
    assert set().union(*sq.OPS_BY_TYPE.values()) == set(sq.OPS)


def test_the_caps() -> None:
    assert (sq.MAX_FILTERS, sq.MAX_IN_VALUES, sq.MAX_OFFSET, sq.TOTAL_CAP) == (8, 100, 10_000, 10_001)
    assert (sq.SMALL_OBJECT, sq.TIMEOUT_MS, sq.DEFAULT_LIMIT) == (5_000, 5_000, 25)


@pytest.mark.parametrize(("field", "op"), [
    ("name", "lt"), ("name", "gte"), ("mail", "gt"), ("status", "contains"),
    ("hours", "contains"), ("day", "ne"), ("day", "in"), ("paid", "in"),
    # C8a: a person takes eq, ne, in and is_empty, and no order op.
    ("paid", "lt"), ("body", "eq"), ("tags", "eq"), ("owner", "lt"),
])
def test_an_op_outside_the_table_is_refused(field: str, op: str) -> None:
    """A range op on text is refused, and so is any op on a type outside the
    table or on a field with `many`."""
    value = ["x"] if op == "in" else "x"
    err = _refused("query_op_not_allowed", [{"field": field, "op": op, "value": value}])
    assert err.field == field and f"`{field}`" in err.message


# ── The shape ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("filter", "code"), [
    ("name = 1", "query_value_invalid"),
    ({"field": "name", "op": "eq"}, "query_value_invalid"),
    ([["name", "eq", "x"]], "query_value_invalid"),
    ([{"field": "name"}], "query_value_invalid"),
    ([{"field": "name", "op": "eq", "value": "x", "extra": 1}], "query_value_invalid"),
    ([{"field": "name", "op": "like", "value": "x"}], "query_op_not_allowed"),
    ([{"field": "name", "op": "in", "value": "x"}], "query_value_invalid"),
    ([{"field": "name", "op": "in", "value": []}], "query_value_invalid"),
    ([{"field": "name", "op": "in", "value": ["x"] * 101}], "query_too_big"),
    ([{"field": "name", "op": "eq", "value": "x"}] * 9, "query_too_big"),
])
def test_a_bad_shape_is_refused(filter: Any, code: str) -> None:
    _refused(code, filter)
    with pytest.raises(QueryError):
        sq.check_shape(filter)


def test_the_caps_hold_exactly() -> None:
    assert len(_parse([{"field": "hours", "op": "gte", "value": 1}] * 8).conditions) == 8
    assert len(_one("name", "in", ["x"] * 100).value) == 100


@pytest.mark.parametrize("key", [
    "nope", "x'; DROP TABLE studio_records; --", "%", "\\", 'a"b', "Name", 7, None, ["name"],
])
def test_an_unknown_or_hostile_field_is_query_field_unknown(key: Any) -> None:
    err = _refused("query_field_unknown", [{"field": key, "op": "eq", "value": "x"}])
    if isinstance(key, str) and key != "nope":
        assert key not in err.message
    assert err.field in ("nope", "?")


# ── The values ──────────────────────────────────────────────────────────────


def test_a_value_runs_through_the_one_check_of_a_value() -> None:
    assert _one("mail", "eq", "Ana@X.Test").value == "ana@x.test"
    assert _one("status", "in", ["open", "done"]).value == ("open", "done")
    assert _one("hours", "lt", 2.5).value == Decimal("2.5")
    assert _one("hours", "eq", 7).value == Decimal(7)
    assert _one("fee", "gte", 125000).value == Decimal(125000)
    for field, op, value in (("status", "eq", "Open"), ("hours", "eq", "7"),
                             ("hours", "eq", 1e20), ("fee", "eq", 1.5),
                             ("fee", "eq", {"minor": 1, "currency": "INR"}), ("fee", "eq", True),
                             ("paid", "eq", "true"), ("mail", "eq", "not an address"),
                             ("name", "eq", "x" * 2001), ("name", "eq", "a\x00b"),
                             ("day", "eq", "2026-02-30"), ("day", "eq", "2026-01-01T00:00:00Z"),
                             ("at", "eq", "yesterday"), ("name", "contains", ""),
                             ("name", "is_empty", "yes")):
        err = _refused("query_value_invalid", [{"field": field, "op": op, "value": value}])
        assert err.field == field and f"`{field}`" in err.message
        if value in ("not an address", "x" * 2001, "2026-02-30", "yesterday"):
            assert value not in err.message


def test_a_checkbox_has_two_states() -> None:
    """Ticked, or not ticked. The parse turns each op into one of the two, and
    `is_empty` stays the test of no value alone."""
    states = [(c.op, c.value) for c in (_one("paid", "eq", True), _one("paid", "ne", False),
                                        _one("paid", "eq", False), _one("paid", "ne", True))]
    assert states == [("eq", True), ("eq", True), ("eq", False), ("eq", False)]
    assert (_one("paid", "is_empty").op, _one("paid", "is_empty").value) == ("is_empty", True)


def test_a_missing_value_says_that_it_is_missing() -> None:
    for field, op in (("name", "eq"), ("hours", "lt"), ("paid", "eq"), ("day", "gte"),
                      ("name", "contains")):
        for item in ({"field": field, "op": op}, {"field": field, "op": op, "value": None}):
            err = _refused("query_value_invalid", [item])
            assert err.message == f"Field `{field}` has no value for `{op}`. Give a value."


def test_a_day_is_the_whole_day_in_utc() -> None:
    start = datetime(2026, 1, 5, tzinfo=UTC)
    end = datetime(2026, 1, 6, tzinfo=UTC)
    for field in ("day", "at"):
        eq = _one(field, "eq", "2026-01-05")
        assert (eq.op, eq.value, eq.until) == ("eq", start, end)
        assert [(c.op, c.value) for c in (_one(field, op, "2026-01-05")
                                         for op in ("lt", "lte", "gt", "gte"))] == [
            ("lt", start), ("lt", end), ("gte", end), ("gte", start)]


def test_a_datetime_is_an_instant_in_utc() -> None:
    cond = _one("at", "lte", "2026-01-05T05:30:00+05:30")
    assert (cond.op, cond.value, cond.until) == ("lte", datetime(2026, 1, 5, tzinfo=UTC), None)


def test_contains_escapes_the_like_signs() -> None:
    assert _one("name", "contains", "50%_a\\b").value == "%50\\%\\_a\\\\b%"


def test_is_empty_takes_true_false_or_nothing() -> None:
    assert _one("name", "is_empty").value is True
    assert _parse([{"field": "name", "op": "is_empty", "value": None}]).conditions[0].value is True
    assert _one("name", "is_empty", False).value is False


# ── The sort and the page ───────────────────────────────────────────────────


def test_the_sort_rules() -> None:
    assert _parse(sort={"field": "hours"}).sort == sq.Sort(BY_KEY["hours"], desc=False)
    assert _parse(sort={"field": "at", "dir": "desc"}).sort == sq.Sort(BY_KEY["at"], desc=True)
    err = _refused("query_not_indexed", sort={"field": "note"})
    assert "`note`" in err.message and "Turn it hot" in err.message
    _refused("query_op_not_allowed", sort={"field": "paid"})
    _refused("query_op_not_allowed", sort={"field": "body"})
    _refused("query_field_unknown", sort={"field": "created_at"})
    _refused("query_value_invalid", sort={"field": "hours", "dir": "up"})
    _refused("query_value_invalid", sort="hours")


def test_page_bounds() -> None:
    assert sq.page_bounds(None, None) == (0, 25)
    assert sq.page_bounds(10_000, 500) == (10_000, 100)
    with pytest.raises(QueryError) as past:
        sq.page_bounds(10_001, 10)
    assert past.value.code == "query_too_big"


def test_page_line_names_no_offset_past_the_reach() -> None:
    assert page_line(None, 9_950, 100, more=True, noun="records", reach=10_000) == (
        "Showing 9951-10050. More records exist. A page starts at offset=10000 or before. "
        "Narrow the filter to see the rest.")
    assert page_line(20_000, 9_900, 100, noun="records", reach=10_000) == (
        "Showing 9901-10000 of 20000. Call again with offset=10000 for the rest.")
    # With no reach, the line is as before.
    assert page_line(None, 9_950, 100, more=True, noun="records") == (
        "Showing 9951-10050. More records exist. Call again with offset=10050 for the rest.")


# ── The errors ──────────────────────────────────────────────────────────────


def test_the_six_error_codes() -> None:
    assert sq.QUERY_ERROR_CODES == (
        "query_field_unknown", "query_op_not_allowed", "query_value_invalid",
        "query_not_indexed", "query_too_big", "query_timeout")
    with pytest.raises(ValueError, match="unknown query error code"):
        QueryError("query_other", "x")


def test_the_list_input_schema_holds_the_caps() -> None:
    schema = sq.list_input_schema()
    props = schema["properties"]
    assert props["filter"]["maxItems"] == sq.MAX_FILTERS
    assert props["filter"]["items"]["properties"]["op"]["enum"] == list(sq.OPS)
    assert props["limit"]["maximum"] == 100 and props["offset"]["maximum"] == sq.MAX_OFFSET
    schema["properties"].clear()
    assert sq.list_input_schema()["properties"], "each call gives a new copy"


# ── The SQL ─────────────────────────────────────────────────────────────────

_ORG = "organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"


def _sql(filter: Any = None, sort: Any = None) -> tuple[str, dict[str, Any]]:
    return store.build_query(_parse(filter, sort), object_id="o", package_id="p", limit=25, offset=0)


_MIX = [
    {"field": "name", "op": "eq", "value": "Alpha"},
    {"field": "hours", "op": "gte", "value": 2},
    {"field": "day", "op": "eq", "value": "2026-01-05"},
    {"field": "paid", "op": "ne", "value": True},
    {"field": "note", "op": "contains", "value": "kit"},
    {"field": "mail", "op": "is_empty"},
]


_HOT_MIX = [c for c in _MIX if c["field"] != "note"]

#: Each alias of the two record tables in a statement.
_ALIAS = re.compile(r"(?:FROM|JOIN) studio_record(?:s|_hot) (\w+)")


@pytest.mark.parametrize(("filter", "sort", "parts"), [
    (None, None, 2), (_HOT_MIX, None, 2), (None, {"field": "hours"}, 4),
    (_HOT_MIX, {"field": "hours", "dir": "desc"}, 4), (_MIX, None, 2),
    (_MIX, {"field": "hours", "dir": "desc"}, 2),
])
def test_each_statement_holds_the_org_the_object_and_the_package(filter: Any, sort: Any,
                                                                 parts: int) -> None:
    """Each alias of `studio_records` and `studio_record_hot` names the bound
    org and the object, and each part that reads candidates checks the package."""
    page, _ = _sql(filter, sort)
    count, _ = store.build_count(_parse(filter).hot_only(), object_id="o", package_id="p", cap=9)
    for sql in (page, count):
        aliases = set(_ALIAS.findall(sql))
        assert aliases
        for alias in aliases:
            assert f"{alias}.{_ORG}" in sql, alias
            assert f"{alias}.object_id = CAST(:oid AS uuid)" in sql, alias
    assert page.count("o.package_id = CAST(:pid AS uuid)") == parts
    assert count.count("o.package_id = CAST(:pid AS uuid)") == 1


def test_one_statement_reads_the_page_and_its_total() -> None:
    for filter, sort in ((None, None), (_HOT_MIX, {"field": "hours"}), (_MIX, {"field": "at"})):
        sql, _ = _sql(filter, sort)
        assert sql.startswith("WITH ") and sql.count("SELECT t.n, ") == 1
        assert "t AS (SELECT count(*) AS n FROM " in sql


def test_a_hot_sort_reads_the_head_then_the_tail_in_one_statement() -> None:
    """The head reads the hot rows of the sort field in index order, then the
    id. `hc` counts the head, so the tail reads only what the page needs."""
    sql, params = _sql(sort={"field": "hours", "dir": "desc"})
    assert "FROM studio_record_hot s WHERE s." in sql
    assert "ORDER BY s.v_num DESC, s.record_id DESC LIMIT :lim OFFSET :off" in sql
    assert "WITH hc AS MATERIALIZED (SELECT count(*) AS n FROM (SELECT 1 FROM studio_record_hot s" in sql
    assert "ORDER BY c.id LIMIT (SELECT greatest(0, CAST(:lim AS bigint) - least(" in sql
    assert sql.endswith(
        "ORDER BY p.part, p.k DESC, (CASE WHEN p.part = 0 THEN p.id END) DESC, p.id")
    assert params["sk"] == "hours"
    sql, _ = _sql()
    assert "ORDER BY c.id LIMIT :lim OFFSET :off" in sql and "hc" not in sql


def test_a_cold_filter_reads_data_only_after_the_hot_filters() -> None:
    """The candidates come from the hot rows, then each record by its key, and
    only then the test of `data`. The CTE holds them once."""
    sql, _ = _sql([{"field": "hours", "op": "gte", "value": 2},
                   {"field": "note", "op": "contains", "value": "kit"}], {"field": "at"})
    m = sql[sql.index("m AS MATERIALIZED"):sql.index("), v AS (")]
    assert m.startswith("m AS MATERIALIZED (SELECT c.id AS id FROM (SELECT d.record_id AS id "
                        "FROM studio_record_hot d WHERE ")
    lookup = m.index("CROSS JOIN LATERAL (SELECT r.id")
    assert m.index("OFFSET 0) r WHERE") > lookup
    assert m.index("(r.data ->> CAST(:fk1 AS text)) ILIKE") > m.index("OFFSET 0) r WHERE")
    assert "LEFT JOIN LATERAL (SELECT s.v_ts AS k FROM studio_record_hot s" in sql


def test_a_checkbox_that_is_not_ticked_also_matches_no_value() -> None:
    hot, params = _sql([{"field": "paid", "op": "eq", "value": False}])
    assert "NOT EXISTS (SELECT 1 FROM studio_record_hot h0 " in hot
    assert "AND h0.v_bool = CAST(:v0 AS boolean))" in hot and params["v0"] is True
    assert "FROM studio_record_hot d " not in hot, "it cannot give the candidates"
    ticked, _ = _sql([{"field": "paid", "op": "ne", "value": False}])
    assert "AND d.v_bool = CAST(:v0 AS boolean)" in ticked
    fields = [sf.parse_field_spec({"key": "paid", "type": "checkbox"})]
    cold, _ = store.build_query(sq.parse_query(fields, [{"field": "paid", "op": "ne", "value": True}]),
                                object_id="o", package_id="p", limit=5, offset=0)
    assert "END) IS NOT TRUE" in cold


def test_the_guard_and_the_hot_check_are_in_the_page_statement() -> None:
    """`g` gates `m` in one snapshot, and `v` counts the fields that are still
    hot. Hot conditions keep their bind names in `g`, beside the cold ones."""
    sql, params = _sql([{"field": "note", "op": "eq", "value": "kit"},
                        {"field": "hours", "op": "gte", "value": 2}], {"field": "at"})
    assert sql.startswith("WITH g AS (SELECT count(*) AS n FROM (SELECT 1 FROM ")
    g, m = sql[:sql.index(", m AS MATERIALIZED")], sql[sql.index(", m AS MATERIALIZED"):sql.index("), v AS (")]
    assert "LIMIT CAST(:small AS bigint) + 1) x)" in g and "r.data" not in g
    assert "WHERE (SELECT g.n FROM g) <= CAST(:small AS bigint) AND " in m
    assert "SELECT t.n, (SELECT g.n FROM g), v.n, " in sql
    assert params["small"] == 5_000 and params["fk0"] == "note" and params["fk1"] == "hours"
    assert params["hk"] == ["at", "hours"]
    assert "FROM studio_object_fields f WHERE f." in sql and "AND f.hot AND f.key = ANY(" in sql
    plain, params = _sql()
    assert "SELECT t.n, CAST(NULL AS bigint), v.n, " in plain and "WITH g AS" not in plain
    assert params["hk"] == []


def test_the_candidates_come_from_an_index_condition_first() -> None:
    """A time or a text match drives the candidates. A number range has no
    index condition for the app role, so it comes later."""
    sql, _ = _sql([{"field": "hours", "op": "gte", "value": 2},
                   {"field": "day", "op": "eq", "value": "2026-01-05"}])
    assert "AND d.field_key = CAST(:fk1 AS text) AND d.v_ts >= CAST(:v1 AS timestamptz)" in sql
    assert "EXISTS (SELECT 1 FROM studio_record_hot h0 " in sql
    sql, _ = _sql([{"field": "note", "op": "eq", "value": "kit"}, {"field": "mail", "op": "is_empty"}])
    assert "(SELECT r0.id FROM studio_records r0 WHERE r0." in sql


def test_text_eq_reads_data_only_from_256_characters() -> None:
    short, params = _sql([{"field": "name", "op": "eq", "value": "x" * 255}])
    assert "r.data ->>" not in short and "p0" not in params
    long, params = _sql([{"field": "name", "op": "eq", "value": "x" * 256}])
    assert "h0.v_text = CAST(:p0 AS text) AND r.data ->> CAST(:fk0 AS text) = CAST(:v0 AS text)" in long
    assert params["p0"] == "x" * 256
    contains, _ = _sql([{"field": "name", "op": "contains", "value": "x"}])
    assert "char_length(h0.v_text) = 256 AND r.data ->> CAST(:fk0 AS text) ILIKE" in contains


def test_a_cold_condition_reads_data_with_a_bound_key() -> None:
    sql, params = _sql([{"field": "note", "op": "ne", "value": "kit"}])
    assert "(r.data ->> CAST(:fk0 AS text)) <> CAST(:v0 AS text)" in sql
    assert params["fk0"] == "note" and "studio_record_hot h0" not in sql


_HOSTILE = ["x'; DROP TABLE studio_records; --", "%", "\\", "'", '"', "a' OR '1'='1", ":oid",
            "$$; SELECT 1; $$", "*/ --", "' || pg_sleep(9) || '"]


def _key_sql(key: str, kind: str, hot: bool) -> tuple[str, str, dict[str, Any]]:
    field = sf.FieldSpec(key=key, type=kind, hot=hot)
    conds = (Condition(field, "is_empty", True), Condition(field, "is_empty", False))
    query = Query(conds, sq.Sort(field) if hot and kind != "checkbox" else None)
    page, params = store.build_query(query, object_id="o", package_id="p", limit=1, offset=0)
    count, _ = store.build_count(conds, object_id="o", package_id="p", cap=1)
    return page, count, params


def test_a_hostile_key_or_value_never_reaches_the_sql() -> None:
    """The SQL text of a hostile value or key equals the SQL text of a plain
    one, so the text never depends on input. A value goes through the parse.
    A key goes in by hand, as if a key of another shape got past the stored
    CHECK. Each is a bind."""
    for bad in _HOSTILE:
        for field in ("name", "note"):
            for op in ("eq", "ne", "contains", "in"):
                plain, _ = _sql([{"field": field, "op": op, "value": ["zz"] if op == "in" else "zz"}])
                value = [bad] if op == "in" else bad
                sql, params = _sql([{"field": field, "op": op, "value": value}])
                assert sql == plain, (field, op, bad)
                if op != "contains":  # the pattern holds the value with its signs escaped
                    assert any(bad in str(v) for v in params.values())
        for kind in ("text", "number", "datetime", "checkbox"):
            for hot in (True, False):
                plain_page, plain_count, _ = _key_sql("k", kind, hot)
                page, count, params = _key_sql(bad, kind, hot)
                assert (page, count) == (plain_page, plain_count), (kind, hot, bad)
                assert params["fk0"] == bad
                if hot and kind != "checkbox":
                    assert params["sk"] == bad


#: The names that an f-string of the query SQL may take: the index, a module
#: constant, or a local that holds SQL built in these functions.
_SQL_NAMES = frozenset({
    "i", "j", "_BOUND_ORG", "_IN_PACKAGE", "_OF_ORG", "_OF_OBJECT", "_QUERY_COLUMNS",
    "_RECORD_ROW", "HOT_TEXT_CHARS", "kref", "kind", "expr", "cmp", "col", "hcol", "h",
    "rid", "frag", "row", "where", "dirn", "what", "source", "lookup", "head", "tail",
    "found", "total", "ids", "page", "counted", "count_head", "with_sql", "gate", "cap",
    "guard", "count_hot", "_STILL_HOT_SQL",
    # C7b: the constant regex of a UUID id, for a relation that is not hot.
    "_UUID_FORM",
    # C7b: the constant column of the written children that a money roll-up counts.
    "_ROLLUP_MINE",
    # C2b: the order of the records (a constant or ""), the constant join of the hot
    # row of a group, a key from a constant map, and the SQL that `build_aggregate`
    # builds from these and from the index `j`.
    "order", "_GROUP_ROW", "key", "cands", "joins", "cols", "sums", "totals", "keep",
    "rest", "cur", "ranks", "kept", "folded",
    # C2d-b: the second key of the cells statement.
    "key2", "_GROUP_ROW_2",
})


def _query_functions() -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    tree = ast.parse(_STORE.read_text(encoding="utf-8"))
    return [n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
            and (n.name.startswith("_q_") or n.name.startswith("build_"))]


def test_no_fstring_in_the_query_sql_takes_a_value() -> None:
    """A field key or a value in the SQL text is an injection. So an f-string
    of a query function takes a name of `_SQL_NAMES` only, and no attribute,
    call or subscript. A local of `_SQL_NAMES` is set from a constant map or
    from SQL built here, and a review checks a new one."""
    funcs = _query_functions()
    assert {f.name for f in funcs} >= {"_q_hot_row", "_q_data", "_q_compare", "_q_text_eq",
                                      "_q_text_in", "_q_contains", "_q_frag", "_q_hot",
                                      "_q_cold", "_q_lookup", "_q_where", "_q_source",
                                      "_q_filtered", "_q_count", "_q_head", "_q_sorted_ids",
                                      "_q_small_ids", "build_query", "build_count",
                                      "build_group_sum", "_q_agg_key", "_q_agg_value",
                                      "_q_agg_currency", "build_aggregate", "build_lookup"}
    bad: list[str] = []
    for func in funcs:
        for node in ast.walk(func):
            if isinstance(node, ast.FormattedValue):
                value = node.value
                if isinstance(value, ast.Call) and getattr(value.func, "id", "").startswith("_q_"):
                    continue
                if not (isinstance(value, ast.Name) and value.id in _SQL_NAMES):
                    bad.append(f"{func.name}:{node.lineno}: {ast.unparse(value)}")
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod | ast.Add):
                for side in (node.left, node.right):
                    if isinstance(side, ast.Name) and side.id not in _SQL_NAMES:
                        bad.append(f"{func.name}:{node.lineno}: {ast.unparse(node)}")
            elif isinstance(node, ast.Attribute) and node.attr == "format":
                bad.append(f"{func.name}:{node.lineno}: .format")
    assert bad == [], bad


def test_the_grammar_holds_no_sql_and_no_gateway_import() -> None:
    """The store is the one module with SQL of the four tables. The grammar is
    pure, so B2b and the chat tool can import it."""
    src = _GRAMMAR.read_text(encoding="utf-8")
    assert "studio_record" not in src and "SELECT" not in src
    tree = ast.parse(src)
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(str(m).startswith(("gateway", "sqlalchemy")) for m in imported), imported


# ── A hot relation (C7b) ────────────────────────────────────────────────────

_REL = sf.parse_field_spec({"key": "account", "type": "relation", "to": "account", "hot": True})
_PARENT = "0b9f5c1e-6f3a-4a52-9d57-8d3d3b0c8a11"


def _rel(filter: Any = None, sort: Any = None) -> Query:
    return sq.parse_query([_REL, *FIELDS], filter, sort)


def test_a_relation_takes_eq_ne_in_and_is_empty_and_no_sort() -> None:
    for op in ("eq", "ne"):
        cond = _rel([{"field": "account", "op": op, "value": _PARENT}]).conditions[0]
        assert cond.op == op and cond.value == _PARENT
    assert _rel([{"field": "account", "op": "in", "value": [_PARENT, "x1"]}]).conditions[0].value == (
        _PARENT, "x1")
    assert _rel([{"field": "account", "op": "is_empty"}]).conditions[0].value is True
    for op in ("lt", "lte", "gt", "gte", "contains"):
        with pytest.raises(QueryError) as refused:
            _rel([{"field": "account", "op": op, "value": _PARENT}])
        assert refused.value.code == "query_op_not_allowed"
    with pytest.raises(QueryError) as sorted_by:
        _rel(None, {"field": "account"})
    assert sorted_by.value.code == "query_op_not_allowed"
    assert "relation" not in sq.SORT_TYPES


def test_a_relation_value_is_an_id_in_the_plain_or_the_record_form() -> None:
    plain = _rel([{"field": "account", "op": "eq", "value": _PARENT}]).conditions[0].value
    record = _rel([{"field": "account", "op": "eq", "value": {"id": _PARENT}}]).conditions[0].value
    assert plain == record == _PARENT


def test_a_relation_id_in_capitals_reads_as_the_record_id() -> None:
    upper = _rel([{"field": "account", "op": "eq", "value": _PARENT.upper()}]).conditions[0].value
    assert upper == _PARENT
    assert sf.relation_key("not-a-uuid") == "not-a-uuid"


@pytest.mark.parametrize("bad", [7, "", "a b", {"id": 3}, {"x": "y"}, ["a"], "x" * 65])
def test_a_bad_relation_value_is_refused(bad: Any) -> None:
    with pytest.raises(QueryError) as refused:
        _rel([{"field": "account", "op": "eq", "value": bad}])
    assert refused.value.code == "query_value_invalid"


def test_a_relation_filter_builds_a_hot_text_match_and_binds_the_id() -> None:
    query = _rel([{"field": "account", "op": "eq", "value": _PARENT}])
    sql, params = store.build_count(
        query.conditions, object_id=_PARENT, package_id=_PARENT, cap=2)
    assert "v_text" in sql and _PARENT not in sql
    assert _PARENT in params.values()


# ── The aggregate (C2b) ─────────────────────────────────────────────────────
#
# `test_studio_query_r8.py` lists the mutations A1 to A6 (R7). A5 turns
# `test_a_money_sum_needs_one_currency` red here too. The mutation A7 is
# hermetic: in `objects_store.build_aggregate`, pass `ordered=True` to
# `_q_filtered`. `test_an_aggregate_reads_the_records_in_no_order_and_a_page_in_id_order`
# goes red.

_QTY = sf.parse_field_spec({"key": "qty", "type": "number"})
AGG_FIELDS = [*FIELDS, _REL, _QTY]
_SUMS = [{"op": "count"}, {"op": "sum", "field": "hours"}, {"op": "average", "field": "hours"}]


def _agg(filter: Any = None, group_by: Any = None, measures: Any = None) -> sq.Aggregate:
    return sq.parse_aggregate(AGG_FIELDS, filter, group_by, measures)


def _agg_refused(code: str, filter: Any = None, group_by: Any = None,
                 measures: Any = None) -> QueryError:
    with pytest.raises(QueryError) as refused:
        _agg(filter, group_by, measures)
    assert refused.value.code == code, (refused.value.code, refused.value.message)
    return refused.value


def test_the_aggregate_caps_and_tables() -> None:
    assert (sq.MAX_GROUPS, sq.MAX_MEASURES) == (50, 4)
    assert sq.MEASURE_OPS == ("count", "sum", "average") and sq.BUCKETS == ("day", "month")
    # C8a: a person is no group key, since a count for each member would show a row rule.
    assert set(sq.OPS_BY_TYPE) - {"money", "person"} == sq.GROUP_TYPES
    assert dict(sq.MEASURE_TYPES) == {"sum": {"number", "money"}, "average": {"number"}}


def test_an_aggregate_parses_its_filter_group_and_measures() -> None:
    plain = _agg()
    assert (plain.conditions, plain.group, plain.measures) == ((), None, (sq.Measure("count"),))
    agg = _agg([{"field": "status", "op": "eq", "value": "open"}], {"field": "day"}, _SUMS)
    assert agg.group == sq.GroupBy(BY_KEY["day"], "day"), "a date takes `day` when it names none"
    assert [m.op for m in agg.measures] == ["count", "sum", "average"]
    assert agg.measure_fields() == (BY_KEY["hours"],), "one read of a field for two measures"
    assert agg.hot_keys() == ("day", "hours", "status")
    month = _agg(group_by={"field": "at", "bucket": "month"})
    assert month.group == sq.GroupBy(BY_KEY["at"], "month")
    assert _agg(group_by={"field": "account"}).group == sq.GroupBy(_REL)
    assert _agg(measures=[{"op": "sum", "field": "fee"}]).measures == (
        sq.Measure("sum", BY_KEY["fee"]),)


@pytest.mark.parametrize(("group_by", "measures", "code", "field"), [
    ({"field": "note"}, None, "query_not_indexed", "note"),
    ({"field": "fee"}, None, "query_op_not_allowed", "fee"),
    ({"field": "body"}, None, "query_op_not_allowed", "body"),
    ({"field": "tags"}, None, "query_op_not_allowed", "tags"),
    ({"field": "owner"}, None, "query_op_not_allowed", "owner"),
    ({"field": "nope"}, None, "query_field_unknown", "nope"),
    ({"field": "name", "bucket": "day"}, None, "query_value_invalid", "name"),
    ({"field": "day", "bucket": "week"}, None, "query_value_invalid", "day"),
    ("status", None, "query_value_invalid", None),
    ({"field": "status", "dir": "asc"}, None, "query_value_invalid", None),
    ({}, None, "query_value_invalid", None),
    (None, [{"op": "sum", "field": "name"}], "query_op_not_allowed", "name"),
    (None, [{"op": "sum", "field": "paid"}], "query_op_not_allowed", "paid"),
    (None, [{"op": "average", "field": "fee"}], "query_op_not_allowed", "fee"),
    (None, [{"op": "sum", "field": "qty"}], "query_not_indexed", "qty"),
    (None, [{"op": "average", "field": "qty"}], "query_not_indexed", "qty"),
    (None, [{"op": "sum", "field": "nope"}], "query_field_unknown", "nope"),
    (None, [{"op": "median", "field": "hours"}], "query_op_not_allowed", None),
    (None, [{"op": "count", "field": "hours"}], "query_value_invalid", None),
    (None, [{"op": "sum"}], "query_value_invalid", None),
    (None, [], "query_value_invalid", None),
    (None, "count", "query_value_invalid", None),
    (None, [["count"]], "query_value_invalid", None),
    (None, [{"op": "sum", "field": "hours", "x": 1}], "query_value_invalid", None),
    (None, [{"op": "sum", "field": "hours"}] * 2, "query_value_invalid", None),
    (None, [{"op": "count"}] * 5, "query_too_big", None),
])
def test_a_bad_group_or_measure_is_refused(group_by: Any, measures: Any, code: str,
                                           field: str | None) -> None:
    err = _agg_refused(code, None, group_by, measures)
    assert err.field == field
    if field is not None:
        assert f"`{field}`" in err.message


@pytest.mark.parametrize(("group_by", "measures", "code"), [
    ("status", None, "query_value_invalid"),
    ({"field": "status", "dir": "asc"}, None, "query_value_invalid"),
    ({"field": "day", "bucket": "week"}, None, "query_value_invalid"),
    (None, [{"op": "median", "field": "hours"}], "query_op_not_allowed"),
    (None, [{"op": "count", "field": "hours"}], "query_value_invalid"),
    (None, [], "query_value_invalid"),
    (None, [{"op": "sum", "field": "hours"}] * 2, "query_value_invalid"),
    (None, [{"op": "count"}] * 5, "query_too_big"),
])
def test_the_shape_check_of_an_aggregate_needs_no_fields(group_by: Any, measures: Any,
                                                         code: str) -> None:
    """A route can run it before it opens a session."""
    with pytest.raises(QueryError) as refused:
        sq.check_aggregate_shape(None, group_by, measures)
    assert refused.value.code == code


def test_four_measures_pass_and_the_filter_keeps_its_grammar() -> None:
    four = [{"op": "count"}, {"op": "sum", "field": "hours"}, {"op": "average", "field": "hours"},
            {"op": "sum", "field": "fee"}]
    assert len(_agg(measures=four).measures) == 4
    _agg_refused("query_op_not_allowed", [{"field": "name", "op": "lt", "value": "x"}])
    _agg_refused("query_too_big", [{"field": "hours", "op": "eq", "value": 1}] * 9)


@pytest.mark.parametrize("key", ["x'; DROP TABLE studio_records; --", "%", "Name", 7, None])
def test_a_hostile_group_or_measure_key_is_unknown_and_never_echoed(key: Any) -> None:
    for group_by, measures in (({"field": key}, None), (None, [{"op": "sum", "field": key}])):
        err = _agg_refused("query_field_unknown", None, group_by, measures)
        if isinstance(key, str):
            assert key not in err.message
        assert err.field == "?"


def test_the_aggregate_input_schema_holds_the_caps() -> None:
    schema = sq.aggregate_input_schema()
    props = schema["properties"]
    assert set(props) == {"filter", "group_by", "measures"}
    assert props["filter"] == sq.list_input_schema()["properties"]["filter"]
    assert props["measures"]["maxItems"] == sq.MAX_MEASURES
    assert props["measures"]["items"]["properties"]["op"]["enum"] == list(sq.MEASURE_OPS)
    assert props["group_by"]["anyOf"][0]["properties"]["bucket"]["enum"] == list(sq.BUCKETS)
    schema["properties"].clear()
    assert sq.aggregate_input_schema()["properties"], "each call gives a new copy"


def test_the_list_door_takes_no_aggregate_key() -> None:
    """No door reads the aggregate yet (C2b is dark), so the list input is
    unchanged."""
    assert set(sq.list_input_schema()["properties"]) == {"filter", "sort", "limit", "offset"}


def _agg_sql(filter: Any = None, group_by: Any = None, measures: Any = None) -> tuple[str, dict[str, Any]]:
    return store.build_aggregate(_agg(filter, group_by, measures), object_id="o", package_id="p")


_FEE = [{"op": "count"}, {"op": "sum", "field": "fee"}, {"op": "sum", "field": "hours"}]


@pytest.mark.parametrize(("filter", "group_by", "measures"), [
    (None, None, None),
    (_HOT_MIX, {"field": "status"}, _SUMS),
    (_MIX, {"field": "name"}, _FEE),
    (None, {"field": "at", "bucket": "month"}, _FEE),
])
def test_each_alias_of_an_aggregate_names_the_org_the_object_and_the_package(
        filter: Any, group_by: Any, measures: Any) -> None:
    sql, _ = _agg_sql(filter, group_by, measures)
    aliases = set(_ALIAS.findall(sql))
    assert aliases
    for alias in aliases:
        assert f"{alias}.{_ORG}" in sql, alias
        assert f"{alias}.object_id = CAST(:oid AS uuid)" in sql, alias
    assert "o.package_id = CAST(:pid AS uuid)" in sql


def test_one_statement_reads_the_groups_the_total_and_the_currency() -> None:
    sql, params = _agg_sql(None, {"field": "status"}, _FEE)
    assert sql.startswith("WITH v AS (") and sql.count("SELECT v.n, ") == 1
    assert "data -> CAST(:mk0 AS text) ->> 'currency'" in sql
    assert "min(x.q0) AS lo0, max(x.q0) AS hi0" in sql and "q1" not in sql
    assert "r.rk <= :groups" in sql and "r.rk > :groups HAVING count(*) > 0" in sql
    assert "ORDER BY a.n DESC, a.k ASC NULLS LAST" in sql
    assert params["groups"] == 50 and (params["gk"], params["mk0"], params["mk1"]) == (
        "status", "fee", "hours")
    assert params["hk"] == ["fee", "hours", "status"]
    plain, params = _agg_sql()
    assert "gk" not in params and "CAST(NULL AS text) AS k" in plain and " p AS " not in plain


def test_an_aggregate_reads_the_records_in_no_order_and_a_page_in_id_order() -> None:
    """With no LIMIT, the order of the id made the planner sort the object."""
    agg, _ = _agg_sql()
    assert "WHERE r0." in agg and "ORDER BY r0.id" not in agg
    page, _ = _sql()
    assert "ORDER BY r0.id" in page


def test_a_day_and_a_month_are_buckets_in_utc() -> None:
    day, _ = _agg_sql(None, {"field": "day"})
    assert "date_trunc('day', gk.v_ts AT TIME ZONE 'UTC') AS k" in day
    month, _ = _agg_sql(None, {"field": "at", "bucket": "month"})
    assert "date_trunc('month', gk.v_ts AT TIME ZONE 'UTC') AS k" in month


def test_a_long_text_key_reads_data_and_a_checkbox_key_has_two_states() -> None:
    text_sql, _ = _agg_sql(None, {"field": "name"})
    assert ("CASE WHEN gk.v_text IS NULL OR char_length(gk.v_text) < 256 THEN gk.v_text "
            "ELSE (SELECT gr.data ->> CAST(:gk AS text) FROM studio_records gr") in text_sql
    box, _ = _agg_sql(None, {"field": "paid"})
    assert "coalesce(gk.v_bool, false) AS k" in box


def test_a_cold_filter_keeps_its_guard_in_the_aggregate() -> None:
    sql, params = _agg_sql([{"field": "note", "op": "eq", "value": "kit"}], {"field": "status"})
    assert sql.startswith("WITH g AS (SELECT count(*) AS n FROM (SELECT 1 FROM ")
    assert "WHERE (SELECT g.n FROM g) <= CAST(:small AS bigint) AND " in sql
    assert "FROM m c LEFT JOIN LATERAL" in sql and "SELECT v.n, (SELECT g.n FROM g), " in sql
    assert params["small"] == 5_000


def _keyed_agg(key: str, kind: str) -> tuple[str, dict[str, Any]]:
    """An aggregate that groups by the field *key* of type *kind*, or sums it.
    The key goes in by hand, as if a key of another shape got past the CHECK."""
    field = sf.FieldSpec(key=key, type=kind, hot=True)
    group = None if kind == "money" else sq.GroupBy(field, "day" if kind == "date" else None)
    measures = (sq.Measure("sum", field),) if kind in ("number", "money") else (sq.Measure("count"),)
    return store.build_aggregate(sq.Aggregate((), group, measures), object_id="o", package_id="p")


def test_a_hostile_key_never_reaches_the_aggregate_sql() -> None:
    """The SQL of a hostile group or measure key equals the SQL of a plain
    one. Each key is a bind."""
    for bad in _HOSTILE:
        for kind in ("text", "number", "date", "checkbox", "money"):
            plain, _ = _keyed_agg("k", kind)
            sql, params = _keyed_agg(bad, kind)
            assert sql == plain, (kind, bad)
            assert bad in params.values()


def test_a_money_sum_needs_one_currency() -> None:
    fee = BY_KEY["fee"]
    assert store._one_currency(fee, None, None) is None
    assert store._one_currency(fee, "INR", "INR") == "INR"
    for low, high in (("INR", "USD"), ("", "INR"), ("", "")):
        with pytest.raises(QueryError) as refused:
            store._one_currency(fee, low, high)
        err = refused.value
        assert (err.code, err.field) == ("query_op_not_allowed", "fee")
        assert "`fee`" in err.message and "INR" not in err.message and "USD" not in err.message


def _row(*cells: Any) -> tuple[Any, ...]:
    return cells


def test_the_result_keeps_the_option_order_and_folds_the_rest() -> None:
    """The rows of a group by `status`, with a count and a sum and an average of
    `hours`. `w` names 53 groups, so 3 fold into `other`."""
    agg = _agg(None, {"field": "status"}, _SUMS)
    head = (2, None, 53, 10, Decimal(30), 6)
    rows = [
        _row(*head, 0, 1, "done", 4, Decimal(8), 2),
        _row(*head, 0, 2, None, 3, None, 0),
        _row(*head, 0, 3, "open", 2, Decimal(12), 2),
        _row(*head, 1, None, None, 1, Decimal(10), 2),
    ]
    result = store._aggregate_result(agg, rows)
    assert [(g.key, g.count, g.values) for g in result.groups] == [
        ("open", 2, (2, Decimal(12), Decimal(6))),
        ("done", 4, (4, Decimal(8), Decimal(4))),
        (None, 3, (3, Decimal(0), None)),
    ]
    assert result.other == store.AggregateGroup(None, 1, (1, Decimal(10), Decimal(5)))
    assert result.folded == 3
    assert result.total == store.AggregateGroup(None, 10, (10, Decimal(30), Decimal(5)))
    assert result.currencies == (None, None, None)


def test_the_result_of_no_record_is_one_empty_total() -> None:
    agg = _agg(None, {"field": "day", "bucket": "month"}, _SUMS)
    result = store._aggregate_result(agg, [(1, None, 0, 0, None, 0, None, None, None, None, None,
                                            None)])
    assert (result.groups, result.other, result.folded) == ((), None, 0)
    assert result.total == store.AggregateGroup(None, 0, (0, Decimal(0), None))


def test_a_key_comes_back_in_one_form() -> None:
    day = sq.GroupBy(BY_KEY["day"], "day")
    month = sq.GroupBy(BY_KEY["at"], "month")
    stamp = datetime(2026, 1, 31, 0, 0)
    assert store._group_key(day, stamp) == "2026-01-31"
    assert store._group_key(month, stamp) == "2026-01"
    hours = sq.GroupBy(BY_KEY["hours"])
    assert str(store._group_key(hours, Decimal("5.0"))) == "5"
    assert str(store._group_key(hours, Decimal("5.50"))) == "5.5"
    assert str(store._group_key(hours, Decimal("100"))) == "100"
    assert store._group_key(sq.GroupBy(BY_KEY["paid"]), True) is True
    assert store._group_key(hours, None) is None


# ── The bucket list of each store and the `age` edges (DATA-2d) ─────────────
#
# Spec: ``datasets.md`` §6.2 and ``semantic_model.md`` §5.1. The shared
# ``BUCKETS`` stays ``day`` and ``month``. Each store passes its own list, and
# only the dataset store adds ``age``. Mutations, each red here: add ``age``
# to the shared ``BUCKETS`` (the Studio refusal and the schema bytes). Drop
# the rising check of ``_check_edges`` (the edge refusals). Let a text field
# take ``age`` (the date-only refusal).

_AGE = (*sq.BUCKETS, sq.AGE_BUCKET)
_AGE_GROUP = {"field": "day", "bucket": "age", "edges": [30, 60, 90]}


def test_the_shared_bucket_list_stays_day_and_month() -> None:
    assert sq.BUCKETS == ("day", "month") and sq.AGE_BUCKET not in sq.BUCKETS
    assert (sq.MAX_AGE_EDGES, sq.MAX_AGE_DAYS) == (8, 36_500)


@pytest.mark.parametrize("group_by", [
    _AGE_GROUP, {"field": "day", "bucket": "age"}, {"field": "at", "bucket": "age", "edges": [30]},
])
def test_the_studio_list_refuses_age_as_any_unknown_bucket(group_by: dict[str, Any]) -> None:
    """The Studio store calls ``parse_aggregate`` with the default list."""
    week = _agg_refused("query_value_invalid", None, {"field": group_by["field"], "bucket": "week"})
    err = _agg_refused("query_value_invalid", None, group_by)
    assert err.message == week.message and err.field == week.field == group_by["field"]
    with pytest.raises(QueryError) as shape:
        sq.check_aggregate_shape(None, group_by)
    assert shape.value.message == week.message


def test_the_studio_callers_pass_no_bucket_list() -> None:
    """The Studio store and the Studio door keep the default, so they refuse
    ``age``. Only the dataset compiler passes ``buckets``."""
    root = Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway" / "gateway"
    for path in (root / "studio" / "objects_store.py", root / "routes" / "studio" / "invoke.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in {
                    "parse_aggregate", "check_aggregate_shape", "aggregate_input_schema"}:
                if node.func.attr == "aggregate_input_schema":
                    assert not node.args, path.name  # the list is its one argument
                assert not [k for k in node.keywords if k.arg == "buckets"], path.name
    dataset = (root / "datasets" / "query.py").read_text(encoding="utf-8")
    assert "buckets=BUCKETS" in dataset


def test_the_dataset_list_takes_age_with_rising_edges() -> None:
    agg = sq.parse_aggregate(AGG_FIELDS, None, _AGE_GROUP, None, buckets=_AGE)
    assert agg.group == sq.GroupBy(BY_KEY["day"], "age", (30, 60, 90))
    at = sq.parse_aggregate(AGG_FIELDS, None, {"field": "at", "bucket": "age", "edges": [1]},
                            None, buckets=_AGE)
    assert at.group == sq.GroupBy(BY_KEY["at"], "age", (1,))
    eight = list(range(10, 90, 10))
    assert sq.parse_aggregate(AGG_FIELDS, None, {**_AGE_GROUP, "edges": eight}, None,
                              buckets=_AGE).group.edges == tuple(eight)
    # The list with age still takes day and month, with no edges.
    assert sq.parse_aggregate(AGG_FIELDS, None, {"field": "day", "bucket": "month"}, None,
                              buckets=_AGE).group == sq.GroupBy(BY_KEY["day"], "month")


@pytest.mark.parametrize(("edges", "code"), [
    (None, "query_value_invalid"),
    ([], "query_value_invalid"),
    ("30,60", "query_value_invalid"),
    ([30, 30], "query_value_invalid"),
    ([60, 30], "query_value_invalid"),
    ([0, 30], "query_value_invalid"),
    ([-5], "query_value_invalid"),
    ([30.5], "query_value_invalid"),
    ([30.0], "query_value_invalid"),
    (["30"], "query_value_invalid"),
    ([True], "query_value_invalid"),
    ([sq.MAX_AGE_DAYS + 1], "query_value_invalid"),
    (list(range(1, sq.MAX_AGE_EDGES + 2)), "query_too_big"),
])
def test_bad_age_edges_are_refused(edges: Any, code: str) -> None:
    group = {"field": "day", "bucket": "age"} if edges is None else {**_AGE_GROUP, "edges": edges}
    with pytest.raises(QueryError) as refused:
        sq.check_aggregate_shape(None, group, buckets=_AGE)
    assert (refused.value.code, refused.value.field) == (code, "day")
    with pytest.raises(QueryError):
        sq.parse_aggregate(AGG_FIELDS, None, group, None, buckets=_AGE)


@pytest.mark.parametrize("group_by", [
    {"field": "day", "bucket": "month", "edges": [30]},
    {"field": "day", "edges": [30]},
])
def test_only_the_age_bucket_takes_edges(group_by: dict[str, Any]) -> None:
    for buckets in (_AGE, sq.BUCKETS):
        with pytest.raises(QueryError) as refused:
            sq.parse_aggregate(AGG_FIELDS, None, group_by, None, buckets=buckets)
        assert refused.value.code == "query_value_invalid"


@pytest.mark.parametrize("field", ["name", "hours", "status", "paid"])
def test_age_is_legal_on_a_date_or_a_datetime_only(field: str) -> None:
    with pytest.raises(QueryError) as refused:
        sq.parse_aggregate(AGG_FIELDS, None, {"field": field, "bucket": "age", "edges": [30]},
                           None, buckets=_AGE)
    assert (refused.value.code, refused.value.field) == ("query_value_invalid", field)
    assert "Only a date or a datetime field takes a bucket" in refused.value.message


def test_the_input_schema_of_a_bucket_list() -> None:
    assert sq.aggregate_input_schema() == sq.aggregate_input_schema(sq.BUCKETS)
    plain = sq.aggregate_input_schema()["properties"]["group_by"]["anyOf"][0]["properties"]
    assert set(plain) == {"field", "bucket"} and plain["bucket"]["enum"] == ["day", "month"]
    aged = sq.aggregate_input_schema(_AGE)["properties"]["group_by"]["anyOf"][0]["properties"]
    assert aged["bucket"]["enum"] == ["day", "month", "age"]
    assert aged["edges"]["maxItems"] == sq.MAX_AGE_EDGES
    assert aged["edges"]["items"] == {"type": "integer", "minimum": 1, "maximum": sq.MAX_AGE_DAYS}
    assert "edges" not in sq.aggregate_input_schema()["properties"]["group_by"]["anyOf"][0][
        "properties"], "the age schema changed the shared copy"


def test_edges_with_no_age_get_the_plain_group_text_in_a_store_with_no_age() -> None:
    """Fix round P3: a Studio or door caller cannot use ``age``, so its
    refusal of ``edges`` does not name ``age``. Mutation: give the age text
    for each list -> red."""
    group = {"field": "day", "edges": [30]}
    with pytest.raises(QueryError) as plain:
        sq.check_aggregate_shape(None, group)
    assert plain.value.code == "query_value_invalid"
    assert plain.value.message.startswith("A group is an object")
    assert "age" not in plain.value.message
    with pytest.raises(QueryError) as aged:
        sq.check_aggregate_shape(None, group, buckets=_AGE)
    assert aged.value.message == "Field `day`: only the bucket `age` takes edges."


# ── The floor of the limit of one statement (task 6880) ─────────────────────


class _Limits:
    """A session that keeps each ``statement_timeout`` that the store sets."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def execute(self, stmt: Any, params: dict[str, Any]) -> None:
        if "set_config('statement_timeout'" in str(stmt):
            self.sent.append(params["ms"])


async def test_the_limit_of_one_statement_never_goes_below_the_floor(monkeypatch) -> None:
    """With almost no time left, the store gives a statement the floor. A limit
    as short as the prepare of a statement closes the asyncpg connection. With
    more time left, the statement gets that time. With none left, the store
    refuses and sends nothing. Mutation: drop the floor in ``acb_common.db.statement_ms``."""
    monkeypatch.setattr(store, "_clock", lambda: 100.0)
    db = _Limits()
    for deadline in (100.0005, 102.0):
        timed = store._Timed(db, deadline, "slow")
        await timed.execute("SELECT 1", {})
        await timed.arm()
    assert db.sent == ["50", "50", "2000", "2000"]
    with pytest.raises(QueryError) as spent:
        await store._Timed(db, 100.0, "slow").execute("SELECT 1", {})
    assert spent.value.code == "query_timeout" and len(db.sent) == 4


async def test_the_limit_of_a_publish_job_has_the_same_floor() -> None:
    """``data_publish.limit_time`` sets the limit of each statement of a
    migration or a restore. A deadline that passed gives the floor."""
    db = _Limits()
    await data_publish.limit_time(db, time.monotonic() - 1)
    await data_publish.limit_time(db, time.monotonic() + 3_600)
    assert db.sent[0] == "50"
    assert 3_500_000 < int(db.sent[1]) <= 3_600_000
