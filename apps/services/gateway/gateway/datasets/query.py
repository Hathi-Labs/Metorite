"""The query of a dataset: the compiler of the one grammar (WS-DATA DATA-2c,
task 5410).

Spec: ``project-docs/specs/datasets.md`` §5.3, §6.2, §6.3, §11.2 and §14.

**One grammar (D-SEM-3, Option A).** A query has the ``studio_query`` shape:
``filter``, ``group_by``, ``measures``, ``sort`` and ``limit``. The parser is
``studio_query.parse_query`` (a list) and ``studio_query.parse_aggregate`` (a
group or a measure), with the columns of the set as the fields. This module
keeps no second parser and no second validator. It is the compiler of the
dataset store: it turns a parsed query into ONE read-only statement over the
``row`` jsonb of :data:`store.QUERY_SOURCE`.

**No model text in the SQL.** Each field key and each value goes in as a
bound parameter (``q0``, ``q1``, and so on). The SQL text comes from
constants of this module and of ``acb_common.jsonb_casts`` only. So a hostile
key or value changes no SQL text. Fence: ``tests/unit/test_data_query_compile.py``.

**The columns (§6.1).** A column is ``{"name", "type", ...}``. Its name must
be a key of the grammar (``studio_fields.NAME_PATTERN``), or the column is
not a field. Each column type maps to one type of the grammar
(:data:`GRAMMAR_TYPES`):

* ``money`` reads as a number: the plain value of the source, in major
  units, as ``connections/api/call.Summarizer`` reads it. A money cell is not
  the Studio shape ``{"minor": n}``.
* ``select`` and ``email`` read as text, and so does a type that this module
  does not know.

**Source values (§6.2).** A row came from an outside system, and no write
check ran on it. So each cast is the ``source`` form of ``jsonb_casts``: a
value that does not have the shape of its type reads as NULL, never as an
error. A measure of a number column counts each value that is present but
not a number in ``not_numbers``, and leaves it out of the sum and the
average.

**The answer (§6.3).** An aggregate gives at most :data:`MAX_GROUPS` groups,
in the order of the first measure, the largest first. The groups past it
fold into ``other``. The totals cover every matched row. A list gives at most
:data:`MAX_LIST_ROWS` rows. Each answer names the set, its state and its
bound (``partial``, ``stopped_by``), the matched row count and the query as
it ran. The caller frames the values as untrusted text.

**The age of a date (DATA-2d, §6.2).** The dataset store takes the bucket
list :data:`BUCKETS`, which adds ``age`` to the shared ``day`` and
``month``. ``{"field": <date key>, "bucket": "age", "edges": [30, 60, 90]}``
groups the rows by their age in whole days: the day of the query less the
day of the row. The days are in the zone of the org that
``field_sql.crm_zone`` reads, or in UTC. The compiler binds the marker
``store.ORG_ZONE``, and ``store.query_set`` puts the zone in its place in the
same session. A ``date`` value is its own day. A ``datetime`` value takes its
day in the zone. The groups are ``not due`` (0 or less), ``1-30``,
``31-60``, ``61-90``, ``over 90`` and ``no date`` (no value, or a value that
is not a date). An edge is the last day of its group, so 90 is in ``61-90``.
The groups come in that order, ages rising and then ``no date``, and not in
the order of the first measure. A group with no row is not in the answer.
An ``age`` query shows every age group: its limit is at least the count of
edges plus 3, so no age group folds into ``other``. Each edge and each label is a bound parameter.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Context, Decimal
from typing import Any

from acb_common import exact_mean, get_logger, jsonb_casts, studio_query
from acb_common.studio_fields import NAME_PATTERN, FieldSpec
from acb_common.studio_query import (
    AGE_BUCKET,
    VALUE_INVALID,
    Aggregate,
    Condition,
    Measure,
    Query,
    QueryError,
)

from gateway.datasets import store
from gateway.datasets.bounds import (
    MAX_GROUPS,
    MAX_LIST_ROWS,
    QUERY_MEMBER_PER_MINUTE,
    QUERY_NAMESPACE,
    QUERY_ORG_PER_MINUTE,
    QUERY_SECONDS,
)

_log = get_logger("gateway.datasets.query")

# ── The caps of a query (§11.2) ─────────────────────────────────────────────
#
# ``bounds.py`` is the one home of each number. The names are imported, so a
# test and a caller still read ``query.QUERY_SECONDS`` and the like.

# ── The fixed texts ─────────────────────────────────────────────────────────

#: The text of a query that the time cap ended (§14).
TOO_SLOW_TEXT = "This query took too long. Narrow the filter."
#: The text of a query input that is not an object of the five keys.
BAD_QUERY_TEXT = ("A query is an object with filter, group_by, measures, sort and limit, "
                  "and no other key.")
#: The text of a query that failed for a reason that is not the query's.
FAILED_TEXT = "The query failed. Say so, and do not guess its data."
#: The text of a query over the limit of a minute (§12, task 5508).
#: ``{seconds}`` is the wait.
LIMITED_TEXT = ("Too many dataset queries this minute. Wait {seconds} seconds, then "
                "ask again.")
#: The text of a query when the limiter does not answer. The query fails
#: closed (§12: a Redis fault refuses the call).
LIMITER_DOWN_TEXT = "The query limit cannot be checked now. Try again soon."

#: The keys of a query (§6.2).
QUERY_KEYS: tuple[str, ...] = ("filter", "group_by", "measures", "sort", "limit")
#: The buckets of a date group of a dataset (DATA-2d): the shared pair and
#: ``age``. The Studio store and the CRM do not take ``age``.
BUCKETS: tuple[str, ...] = (*studio_query.BUCKETS, AGE_BUCKET)
#: The group of an age of 0 or less: a date of today or of the future.
NOT_DUE = "not due"
#: The group of a row with no date, or with a value that is not a date.
NO_DATE = "no date"
#: The refusal of a second group key (C2d-b is Studio only). The model reads it.
ONE_GROUP_TEXT = "A dataset query takes one group in `group_by`, not two."
#: The refusal of a ``sort`` on an aggregate. The model reads it.
AGGREGATE_SORT_TEXT = ("A query with group_by or measures takes no sort. The groups come "
                       "in the order of the first measure, or in age order for the bucket age.")

#: The type of the grammar of each column type of a set (§6.1). A type that
#: is not here reads as text.
GRAMMAR_TYPES: Mapping[str, str] = {
    "text": "text", "email": "text", "select": "text",
    "number": "number", "money": "number",
    "date": "date", "datetime": "datetime",
    "checkbox": "checkbox", "boolean": "checkbox",
}

#: The jsonb column of a row in :data:`store.QUERY_SOURCE`.
_DOC = "d.row"
#: The SQL type of a value of each grammar type.
_SQL_TYPE: Mapping[str, str] = {
    "text": "text", "number": "numeric", "date": "timestamptz",
    "datetime": "timestamptz", "checkbox": "boolean",
}
_CMP: Mapping[str, str] = {"eq": "=", "ne": "<>", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}
#: The text of the bucket of a date group, in UTC.
_BUCKET_FORMAT: Mapping[str, str] = {"day": "'YYYY-MM-DD'", "month": "'YYYY-MM'"}
_NAME_RE = re.compile(NAME_PATTERN, re.ASCII)


# ── The fields ──────────────────────────────────────────────────────────────


def fields_of(columns: Sequence[Any]) -> tuple[FieldSpec, ...]:
    """The fields of the grammar for the *columns* of a set (§6.1).

    A column whose name is not a key of the grammar is not a field, and the
    first column of a name wins. Each field is ``hot``, because a set has no
    index to ask for (§6.2)."""
    out: dict[str, FieldSpec] = {}
    for column in columns:
        if not isinstance(column, Mapping):
            continue
        name = column.get("name")
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name) or name in out:
            continue
        kind = column.get("type")
        grammar = GRAMMAR_TYPES.get(kind, "text") if isinstance(kind, str) else "text"
        label = column.get("label")
        out[name] = FieldSpec(key=name, type=grammar, hot=True,
                              label=label if isinstance(label, str) else None)
    return tuple(out.values())


# ── The compiled statement ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Compiled:
    """One statement over :data:`store.QUERY_SOURCE`, and what the answer
    needs to read its rows. ``kind`` is ``list`` or ``aggregate``."""

    sql: str
    params: dict[str, Any]
    kind: str
    limit: int
    measures: tuple[Measure, ...] = ()
    #: The slot ``i`` of each number field of a measure: ``s<i>``, ``c<i>``
    #: and ``x<i>`` in the result.
    slots: Mapping[str, int] = field(default_factory=dict)
    group: str | None = None
    columns: tuple[str, ...] = ()


class _Binds:
    """The bound parameters of one statement. Each key and each value gets a
    name ``q<n>``. A key that comes twice keeps its first name."""

    def __init__(self) -> None:
        self.params: dict[str, Any] = {}
        self._keys: dict[str, str] = {}

    def add(self, value: Any) -> str:
        name = f"q{len(self.params)}"
        self.params[name] = value
        return name

    def key(self, key: str) -> str:
        """The SQL of the bound field key *key*."""
        if key not in self._keys:
            self._keys[key] = self.add(key)
        name = self._keys[key]
        return f"CAST(:{name} AS text)"


def _value_sql(spec: FieldSpec, kref: str) -> str:
    """The typed value of the field *spec* in a row, by the source casts."""
    kind = spec.type
    if kind == "number":
        return jsonb_casts.number_of(_DOC, kref, source=True)
    if kind == "date":
        return jsonb_casts.date_of(_DOC, kref, source=True)
    if kind == "datetime":
        return jsonb_casts.datetime_of(_DOC, kref, source=True)
    if kind == "checkbox":
        return jsonb_casts.boolean_of(_DOC, kref)
    return jsonb_casts.text_of(_DOC, kref)


def _condition_sql(cond: Condition, binds: _Binds) -> str:
    """The test of one condition on a row. A row with no value matches only
    ``is_empty`` and a checkbox ``eq false``, as in the Studio store."""
    kref = binds.key(cond.field.key)
    if cond.op == "is_empty":
        present = jsonb_casts.present(_DOC, kref)
        return f"NOT {present}" if cond.value else present
    expr = _value_sql(cond.field, kref)
    kind = _SQL_TYPE[cond.field.type]
    if cond.op == "contains":
        name = binds.add(cond.value)
        return f"{expr} ILIKE CAST(:{name} AS text) ESCAPE '\\'"
    if cond.field.type == "checkbox" and not cond.value:
        return f"{expr} IS NOT TRUE"  # false, or no value
    if cond.op == "in":
        name = binds.add(list(cond.value))
        return f"{expr} = ANY(CAST(:{name} AS {kind}[]))"
    name = binds.add(cond.value)
    if cond.until is not None:  # eq on a day
        until = binds.add(cond.until)
        return f"({expr} >= CAST(:{name} AS {kind}) AND {expr} < CAST(:{until} AS {kind}))"
    cmp = _CMP[cond.op]
    return f"{expr} {cmp} CAST(:{name} AS {kind})"


def _where(conditions: Sequence[Condition], binds: _Binds) -> str:
    parts = [_condition_sql(cond, binds) for cond in conditions]
    return " AND ".join(parts) if parts else "TRUE"


def _limit(raw: Any, cap: int) -> int:
    """The limit of an answer: 1 to *cap*, and *cap* when the query gives none."""
    if raw is None:
        return cap
    if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= cap:
        raise QueryError(VALUE_INVALID, f"The limit is a whole number from 1 to {cap}.")
    return raw


def _compile_list(parsed: Query, limit: int, binds: _Binds) -> str:
    where = _where(parsed.conditions, binds)
    order = "d.ord"
    if parsed.sort is not None:
        expr = _value_sql(parsed.sort.field, binds.key(parsed.sort.field.key))
        dirn = "DESC" if parsed.sort.desc else "ASC"
        order = f"{expr} {dirn} NULLS LAST, d.ord"
    cap = binds.add(limit)
    return (f"SELECT d.ord AS ord, d.row AS row, count(*) OVER () AS matched "
            f"FROM {store.QUERY_SOURCE} d WHERE {where} "
            f"ORDER BY {order} LIMIT CAST(:{cap} AS integer)")


def age_labels(edges: Sequence[int]) -> tuple[str, ...]:
    """The labels of the groups of an age with *edges*, in their order:
    ``not due``, ``1-30``, ``31-60``, ``61-90``, ``over 90`` and ``no date``
    for ``[30, 60, 90]``."""
    labels = [NOT_DUE]
    low = 1
    for edge in edges:
        labels.append(f"{low}-{edge}")
        low = edge + 1
    return (*labels, f"over {edges[-1]}", NO_DATE)


def _age_sql(agg: Aggregate, binds: _Binds) -> tuple[str, str, str]:
    """The label and the order of the age group of a row (DATA-2d), and the
    join that computes the age ``ag.a`` once for each row.

    The age is the day of the query less the day of the row, both in the
    org zone. A ``date`` value is its own day, so it reads in UTC, as its
    cast does. A row with no date has no age."""
    assert agg.group is not None
    spec = agg.group.field
    expr = _value_sql(spec, binds.key(spec.key))
    zone = f"CAST(:{binds.add(store.ORG_ZONE)} AS text)"
    day_zone = zone if spec.type == "datetime" else "'UTC'"
    age = (f"(CAST(now() AT TIME ZONE {zone} AS date) "
           f"- CAST({expr} AT TIME ZONE {day_zone} AS date))")
    labels = age_labels(agg.group.edges)
    # Each test, with the index of its label. The first test that holds wins.
    tests = [("ag.a IS NULL", len(labels) - 1), ("ag.a <= 0", 0)]
    tests += [(f"ag.a <= CAST(:{binds.add(edge)} AS integer)", i)
              for i, edge in enumerate(agg.group.edges, start=1)]
    last = len(labels) - 2  # over the last edge
    names = [f"CAST(:{binds.add(label)} AS text)" for label in labels]
    label_sql = " ".join(f"WHEN {test} THEN {names[i]}" for test, i in tests)
    rank_sql = " ".join(f"WHEN {test} THEN {i}" for test, i in tests)
    return (f"(CASE {label_sql} ELSE {names[last]} END)",
            f"(CASE {rank_sql} ELSE {last} END)",
            f" CROSS JOIN LATERAL (SELECT {age} AS a) ag")


def _group_sql(agg: Aggregate, binds: _Binds) -> str:
    """The key of the group of a row: a value, or the bucket text of a date."""
    assert agg.group is not None
    spec = agg.group.field
    expr = _value_sql(spec, binds.key(spec.key))
    if agg.group.bucket is None:
        return expr
    fmt = _BUCKET_FORMAT[agg.group.bucket]
    return f"to_char({expr} AT TIME ZONE 'UTC', {fmt})"


def _compile_aggregate(agg: Aggregate, limit: int, binds: _Binds) -> tuple[str, dict[str, int]]:
    """ONE statement: a row for each group and one row of the totals, the
    totals first. ``GROUPING SETS`` gives both, so the totals cover every
    matched row and not only the groups shown."""
    slots: dict[str, int] = {}
    inner = []
    for spec in agg.measure_fields():
        i = slots[spec.key] = len(slots)
        kref = binds.key(spec.key)
        value = _value_sql(spec, kref)
        present = jsonb_casts.present(_DOC, kref)
        inner.append(f"{value} AS v{i}")
        inner.append(f"{present} AS e{i}")
    aged = agg.group is not None and agg.group.bucket == AGE_BUCKET
    rank_col = lateral = ""
    if aged:
        group, rank_expr, lateral = _age_sql(agg, binds)
        rank_col = f"{rank_expr} AS o"
    else:
        group = _group_sql(agg, binds) if agg.group is not None else "NULL"
    where = _where(agg.conditions, binds)
    cols = ", ".join([f"{group} AS g", *([rank_col] if aged else []), *inner])
    sums = "".join(
        f", sum(m.v{i}) AS s{i}, count(m.v{i}) AS c{i}, "
        f"count(*) FILTER (WHERE m.e{i} AND m.v{i} IS NULL) AS x{i}"
        for i in range(len(slots)))
    first = agg.measures[0]
    if first.op == "count":
        rank = "count(*)"
    else:
        j = slots[first.field.key]  # type: ignore[union-attr]
        rank = f"sum(m.v{j})" if first.op == "sum" else f"avg(m.v{j})"
    source = f"(SELECT {cols} FROM {store.QUERY_SOURCE} d{lateral} WHERE {where}) m"
    if agg.group is None:
        return f"SELECT 1 AS total, NULL AS g, count(*) AS n{sums} FROM {source}", slots
    # The totals row, the groups shown, and one more, which says that more exist.
    cap = binds.add(limit + 2)
    if aged:  # the age groups in their own order: ages rising, then no date
        return (f"SELECT GROUPING(m.g) AS total, m.g AS g, count(*) AS n{sums} FROM {source} "
                f"GROUP BY GROUPING SETS ((m.g, m.o), ()) "
                f"ORDER BY GROUPING(m.g) DESC, m.o "
                f"LIMIT CAST(:{cap} AS integer)"), slots
    return (f"SELECT GROUPING(m.g) AS total, m.g AS g, count(*) AS n{sums} FROM {source} "
            f"GROUP BY GROUPING SETS ((m.g), ()) "
            f"ORDER BY GROUPING(m.g) DESC, {rank} DESC NULLS LAST, m.g NULLS LAST "
            f"LIMIT CAST(:{cap} AS integer)"), slots


def _checked_query(query: Any) -> Mapping[str, Any]:
    if query is None:
        return {}
    if not isinstance(query, Mapping) or not set(query) <= set(QUERY_KEYS):
        raise QueryError(VALUE_INVALID, BAD_QUERY_TEXT)
    return query


def build(fields: Sequence[FieldSpec], query: Any, *, list_cap: int = MAX_LIST_ROWS) -> Compiled:
    """Parse *query* with the one grammar against *fields*, and compile it.

    *list_cap* is the most rows of a list, and the default is
    :data:`MAX_LIST_ROWS`. Only the bound table of ``documents.make_document``
    passes ``bounds.MAX_TABLE_ROWS`` (DATA-2g, §7a). The chat tool never
    passes it. An aggregate keeps :data:`MAX_GROUPS`.

    A query with ``group_by`` or ``measures`` is an aggregate
    (``parse_aggregate``, with the bucket list :data:`BUCKETS`). It takes no
    ``sort``, because its groups come in the order of its first measure, or
    in the order of the ages for ``age``. Each other query is a list
    (``parse_query``). Raises :class:`QueryError` with the grammar's code."""
    q = _checked_query(query)
    binds = _Binds()
    if q.get("group_by") is not None or q.get("measures") is not None:
        if q.get("sort") is not None:
            raise QueryError(VALUE_INVALID, AGGREGATE_SORT_TEXT)
        agg = studio_query.parse_aggregate(fields, q.get("filter"), q.get("group_by"),
                                           q.get("measures"), buckets=BUCKETS)
        if agg.group2 is not None:  # C2d-b: this store reads one key only
            raise QueryError(VALUE_INVALID, ONE_GROUP_TEXT)
        limit = _limit(q.get("limit"), MAX_GROUPS)
        if agg.group is not None and agg.group.bucket == AGE_BUCKET:
            # Every age group shows, and none folds into ``other``. A fold
            # would put overdue rows and rows with no date in one group.
            limit = max(limit, len(agg.group.edges) + 3)
        sql, slots = _compile_aggregate(agg, limit, binds)
        return Compiled(sql=sql, params=binds.params, kind="aggregate", limit=limit,
                        measures=agg.measures, slots=slots,
                        group=agg.group.field.key if agg.group is not None else None)
    parsed = studio_query.parse_query(fields, q.get("filter"), q.get("sort"))
    limit = _limit(q.get("limit"), list_cap)
    return Compiled(sql=_compile_list(parsed, limit, binds), params=binds.params, kind="list",
                    limit=limit, columns=tuple(f.key for f in fields))


def compile_query(columns: Sequence[Any], query: Any, *,
                  list_cap: int = MAX_LIST_ROWS) -> Compiled:
    """:func:`build` against the columns of a set."""
    return build(fields_of(columns), query, list_cap=list_cap)


# ── The answer ──────────────────────────────────────────────────────────────


#: The context of every difference of an answer (the rest of the groups).
#: ``acb_common.exact_mean`` holds the same context for a mean. The default
#: context has 28 digits, so a mean of 1e22 or more raises on ``quantize``.
#: A Postgres numeric is exact, and so is this. A number past 1,000 digits
#: raises, and :func:`run_query` turns that into the failed text.
_EXACT = Context(prec=1000)


def _figure(value: Any) -> str | None:
    """A number as exact decimal text, with no exponent, or None."""
    if value is None:
        return None
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    return format(number, "f")


def _average(total: Any, count: Any) -> str | None:
    """The mean of a measure. DATA-3e: the one mean of
    ``acb_common.exact_mean``, which the Salesforce mirror reader calls too."""
    return exact_mean.mean_text(total, count)


def _key(value: Any) -> Any:
    """The key of a group, as JSON: a number as decimal text."""
    if isinstance(value, Decimal):
        return _figure(value)
    return value


def _label(measure: Measure) -> str:
    return "count" if measure.field is None else f"{measure.op}({measure.field.key})"


def _measures(compiled: Compiled, row: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"rows": int(row["n"] or 0)}
    for measure in compiled.measures:
        if measure.field is None:
            out["count"] = int(row["n"] or 0)
            continue
        i = compiled.slots[measure.field.key]
        if measure.op == "sum":
            out[_label(measure)] = _figure(row[f"s{i}"] or 0)
        else:
            out[_label(measure)] = _average(row[f"s{i}"], row[f"c{i}"])
    return out


def _other(compiled: Compiled, total: Mapping[str, Any],
           shown: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The groups past the cap, folded into one: the totals less the groups
    shown. A sum and an average stay exact."""
    rest: dict[str, Any] = {"n": int(total["n"] or 0) - sum(int(r["n"] or 0) for r in shown)}
    for i in range(len(compiled.slots)):
        taken = Decimal(0)
        for r in shown:
            taken = _EXACT.add(taken, Decimal(r[f"s{i}"] or 0))
        rest[f"s{i}"] = _EXACT.subtract(Decimal(total[f"s{i}"] or 0), taken)
        rest[f"c{i}"] = int(total[f"c{i}"] or 0) - sum(int(r[f"c{i}"] or 0) for r in shown)
    return _measures(compiled, rest)


def _row_json(value: Any) -> dict[str, Any]:
    """A ``row`` jsonb value as a dict. A driver may give the JSON text."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return dict(value) if isinstance(value, Mapping) else {}


def _zero(compiled: Compiled) -> dict[str, Any]:
    zero: dict[str, Any] = {"n": 0}
    for i in range(len(compiled.slots)):
        zero.update({f"s{i}": None, f"c{i}": 0, f"x{i}": 0})
    return zero


def answer(found: store.DataSet, compiled: Compiled, rows: Sequence[Mapping[str, Any]],
           query: Mapping[str, Any]) -> dict[str, Any]:
    """The answer of one query (§6.3). It holds no SQL and no parameter."""
    body: dict[str, Any] = {
        "dataset": found.handle,
        "state": "partial" if found.state == "partial" else "complete",
        "partial": found.state == "partial",
        "stopped_by": found.stopped_by,
        "rows_in_set": found.row_count,
        "query": {**{k: v for k, v in query.items() if k in QUERY_KEYS}, "limit": compiled.limit},
    }
    if compiled.kind == "list":
        matched = int(rows[0]["matched"]) if rows else 0
        keep = set(compiled.columns)
        listed = [{k: v for k, v in _row_json(r["row"]).items() if not keep or k in keep}
                  for r in rows]
        body.update({"matched": matched, "rows": listed, "more": matched > len(listed)})
        return body
    # ``GROUPING SETS`` and a plain aggregate each give the totals row, also
    # when no row matched.
    total = next((r for r in rows if int(r["total"]) == 1), None) or _zero(compiled)
    groups = [r for r in rows if int(r["total"]) == 0]
    body.update({"matched": int(total["n"] or 0), "totals": _measures(compiled, total)})
    not_numbers = {key: int(total[f"x{i}"] or 0) for key, i in compiled.slots.items()
                   if int(total[f"x{i}"] or 0)}
    if not_numbers:
        body["not_numbers"] = not_numbers
        body["note"] = ("Each value in not_numbers is present but is not a number. "
                        "The sums and the averages leave it out.")
    if compiled.group is None:
        return body
    shown = groups[:compiled.limit]
    body["group_by"] = compiled.group
    body["groups"] = [{"key": _key(r["g"]), **_measures(compiled, r)} for r in shown]
    body["other"] = _other(compiled, total, shown) if len(groups) > compiled.limit else None
    return body


# ── The run of one query ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Outcome:
    """The end of one query: an answer, or a fixed refusal text. ``code`` is
    a short word for the log line: ``ok``, ``off``, ``not_found``,
    ``too_slow``, ``failed`` or a grammar code."""

    body: dict[str, Any] | None
    refusal: str | None
    code: str
    #: The fields of the set, as ``(key, label)``, for the headers of a
    #: bound table (DATA-2g, §7a). The chat tool does not read them, so its
    #: answer does not change.
    fields: tuple[tuple[str, str], ...] = ()


async def _spend(caller: store.Caller) -> Outcome | None:
    """One count of the query limiter of the caller (§12, task 5508), or the
    refusal. It runs after the cheap checks and before any database session.

    The counters are the one limiter of ``mcp_tools._spend``: a fixed window
    of a minute in ``tenant_redis``, in the namespace
    :data:`bounds.QUERY_NAMESPACE`, with one counter for the member and one for
    the org. The org and the member come from *caller*, which the chat builds
    from the run binding only. A limiter that does not answer refuses the
    query (fail closed). Fence: ``tests/unit/test_data_query_limit.py``."""
    from gateway.connections import mcp_tools

    org = str(getattr(caller, "organization_id", "") or "")
    member = str(getattr(caller, "email", "") or "").strip().lower()
    if not org or not member:  # no member to count: the one "not found"
        return Outcome(None, store.NOT_FOUND, "not_found")
    try:
        await mcp_tools._spend(org, member, namespace=QUERY_NAMESPACE,
                               member_cap=QUERY_MEMBER_PER_MINUTE,
                               org_cap=QUERY_ORG_PER_MINUTE)
    except mcp_tools.LiveLimited as exc:
        wait = max(1, int(exc.retry_after or 1))
        return Outcome(None, LIMITED_TEXT.format(seconds=wait), "rate_limit")
    except Exception as exc:  # ListFailed, or any fault: fail closed
        _log.warning("datasets.query_limiter_unavailable", error=type(exc).__name__)
        return Outcome(None, LIMITER_DOWN_TEXT, "limiter_unavailable")
    return None


async def run_query(caller: store.Caller, handle: Any, query: Any, *,
                    list_cap: int = MAX_LIST_ROWS) -> Outcome:
    """Run *query* over the set *handle* of the caller (§6.2).

    *list_cap* is the most rows of a list (:func:`build`). Its default is
    :data:`MAX_LIST_ROWS`, and only the bound table of DATA-2g passes more.

    The org, the member and the permission check come from *caller*, which
    the chat builds from the run binding only. With ``DATASETS_ORGS`` off, it
    refuses with ``off`` and opens no session. Each check of §5.3 that fails
    gives the one "not found". A grammar refusal gives the grammar's
    sentence, which names a key and never a value. It never raises."""
    org = str(getattr(caller, "organization_id", "") or "")
    if not store.datasets_allowed(org):
        return Outcome(None, store.OFF_TEXT, "off")
    if not store.is_handle(handle):
        return Outcome(None, store.NOT_FOUND, "not_found")
    try:
        q = _checked_query(query)
    except QueryError as exc:
        return Outcome(None, exc.message, exc.code)
    refused = await _spend(caller)
    if refused is not None:
        return refused
    try:
        got = await store.query_set(
            caller, handle, lambda found: compile_query(found.columns, q, list_cap=list_cap),
            timeout_ms=QUERY_SECONDS * 1000)
    except QueryError as exc:
        return Outcome(None, exc.message, exc.code)
    except store.DataSetQueryTimeout:
        return Outcome(None, TOO_SLOW_TEXT, "too_slow")
    except Exception as exc:  # the class only: a DB text can echo a value
        _log.warning("datasets.query_failed", error=type(exc).__name__)
        return Outcome(None, FAILED_TEXT, "failed")
    if got is None:
        return Outcome(None, store.NOT_FOUND, "not_found")
    found, compiled, rows = got
    try:
        body = answer(found, compiled, rows, q)  # type: ignore[arg-type]
    except Exception as exc:  # the class only: a row can echo a value
        _log.warning("datasets.query_answer_failed", error=type(exc).__name__)
        return Outcome(None, FAILED_TEXT, "failed")
    fields = tuple((f.key, f.label or f.key) for f in fields_of(found.columns))
    return Outcome(body, None, "ok", fields=fields)


__all__ = [
    "AGGREGATE_SORT_TEXT",
    "BAD_QUERY_TEXT",
    "BUCKETS",
    "FAILED_TEXT",
    "GRAMMAR_TYPES",
    "LIMITED_TEXT",
    "LIMITER_DOWN_TEXT",
    "MAX_GROUPS",
    "MAX_LIST_ROWS",
    "NOT_DUE",
    "NO_DATE",
    "QUERY_KEYS",
    "QUERY_SECONDS",
    "TOO_SLOW_TEXT",
    "Compiled",
    "Outcome",
    "age_labels",
    "answer",
    "build",
    "compile_query",
    "fields_of",
    "run_query",
]
