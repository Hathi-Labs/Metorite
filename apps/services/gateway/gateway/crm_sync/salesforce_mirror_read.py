"""The chat reader of the Salesforce mirror (WS-MIR MIR-4, ``crm_connectors.md``
§4.7 and §7.4, MR4 to MR13).

``orchestrator/mirror_tools.py`` calls the three reads in process. Each read
is ONE transaction in the tenant session of the run:

1. ``SET LOCAL statement_timeout = '5s'`` (MR11). A timeout gives
   :data:`TOO_SLOW`, never a guess.
2. The ``api:salesforce`` row, read again, and THE grant of the routes:
   ``routes/api_connections.granted(has, "salesforce", row)`` (MR3, MR4). A
   missing row, a ``disconnected`` row and a refused grant each give
   :data:`NOT_FOUND`, and so do an unknown object and an object of another
   shape. A row in ``needs_reconnect`` gives :data:`NEEDS_RECONNECT`.
3. The source of the copy (MR5). A credential that does not open, or that
   names no host, is :data:`CREDENTIAL_UNREADABLE`. A credential with no
   Salesforce org id is :data:`ORG_ID_UNKNOWN` (``salesforce_mirror.source_problem``).
   Neither one deletes anything: a connect or a sync repairs it. Then the
   sealed host and org id (``salesforce_mirror.sealed_source``) must equal
   the ``source_host`` and the ``source_org_id`` of ``salesforce:run`` and of
   each object cursor (``salesforce_mirror.copy_problem``). Else
   :data:`SOURCE_CHANGED`, or :data:`COPY_ORG_UNKNOWN` for a copy on the same
   host that names no org id. A copy with no object cursor and no record is
   :data:`EMPTY`.
4. The read. Each statement names ``ext_source = 'salesforce'`` or
   ``source = 'salesforce'`` at its own query level, and the module comes
   from ``crm_field_defs`` (MR6). The fence is
   ``test_salesforce_mirror_fence.test_the_mir_4_reader_reads_only_salesforce_rows``.

**The caps (MR7, MR9).** A filter has at most :data:`MAX_TERMS` terms. Each
key is a field key of the object, and each key and value is a bound
parameter. A read gives at most :data:`MAX_LIMIT` records. A count can add
the sum or the average of one number field, never both in one call. A value
is a number by ``acb_common.jsonb_casts.number_of`` (DATA-3e), the rule of
the dataset store too. Postgres cuts each
value at :data:`CUT` characters, so a large value never leaves the database
whole, and the answer names its full length. ``crm_field_defs`` keeps no
field length, so the default fields leave out every ``textarea`` field, not
only the long ones.

**What it never does.** It calls no Salesforce API and writes nothing. It
takes no org, member or host from an argument. Each value it gives is
third-party text: the caller frames it and caps the answer. The copy can hold
a secret, because a name rule cannot be complete (§4.2).

Fences: ``tests/unit/test_mirror_chat_tools.py``,
``tests/unit/test_mirror_chat_r8.py`` (R8) and
``tests/unit/test_salesforce_mirror_fence.py``.
"""

from __future__ import annotations

import base64
import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from acb_common import exact_mean, jsonb_casts
from acb_common.db import tenant_session
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from gateway.connections import store
from gateway.crm_sync import runs, salesforce_mirror

#: The one source of this slice, and the name of its API connection.
SOURCE = "salesforce"

# ── The codes of a refusal ──────────────────────────────────────────────────

NOT_FOUND = "not_found"
NEEDS_RECONNECT = "needs_reconnect"
SOURCE_CHANGED = salesforce_mirror.SOURCE_CHANGED
CREDENTIAL_UNREADABLE = salesforce_mirror.CREDENTIAL_UNREADABLE
ORG_ID_UNKNOWN = salesforce_mirror.ORG_ID_UNKNOWN
COPY_ORG_UNKNOWN = salesforce_mirror.COPY_ORG_UNKNOWN
EMPTY = "empty"
BAD_ARGUMENT = "bad_argument"
TOO_SLOW = "too_slow"
#: CAPS-4 fix round 1: a sum of a percent field. A total of rates means
#: nothing, so the reader refuses it.
SUM_PERCENT = "sum_percent"
#: A plain sum of a currency field on an object with a currency code field.
#: Salesforce adds that field only to an org with more than one currency.
MIXED_CURRENCY = "mixed_currency"

# ── The caps (pinned by tests/unit/test_mirror_chat_tools.py) ───────────────

MAX_TERMS = 5
MAX_VALUE = 200
OPERATORS = ("eq", "contains", "gte", "lte")
#: CAPS-4 raised it from 50 (the owner table of task 5428). The tool keeps
#: its answer to its own byte cap, so a large page holds fewer records.
MAX_LIMIT = 1_000
DEFAULT_LIMIT = 20
#: The cut of each value, in characters.
CUT = 2000
#: The most fields of a record besides ``Id`` and the name.
MAX_FIELDS = 20
MAX_GROUPS = 50
#: The objects of a find with words, and the fields of each.
MAX_FIND = 10
MAX_FIND_FIELDS = 60
#: The objects of a find with no words.
MAX_LIST = 50
MAX_WORDS = 10
#: Each statement of a read runs under it (MR11).
TIMEOUT_SQL = "SET LOCAL statement_timeout = '5s'"

#: The field types that the default fields leave out (MR9).
LEFT_OUT_TYPES = frozenset({"textarea", "html", "base64", "encryptedstring"})
#: The field types whose ``gte`` and ``lte`` compare as numbers.
NUMBER_TYPES = frozenset({"double", "currency", "percent", "int", "long"})
#: DATA-3c: the field types that take an average. A mean of rates has a
#: meaning, so ``percent`` takes an average, though it takes no sum.
AVERAGE_TYPES = NUMBER_TYPES
#: The key of the currency code field of a multi-currency Salesforce org.
CURRENCY_FIELD = "CurrencyIsoCode"
#: The notes of a sum of a currency field (``Counted.sum_note``).
NO_CURRENCY_FIELD = "no_currency_field"
BY_CURRENCY = "by_currency"

_OBJECT = re.compile(r"[A-Za-z0-9_]{1,80}")
_KEY = re.compile(r"[A-Za-z0-9_]{1,80}")
_NUMBER = r"^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$"
_NUMBER_RE = re.compile(_NUMBER)
_WORD = re.compile(r"[a-z0-9]{2,40}")
_QUERY_CANCELED = "57014"
_NO_TIME = "-infinity"


class Refused(Exception):
    """A read that gives a fixed text. *code* is one of the codes above."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str


@dataclass(frozen=True)
class ObjectInfo:
    name: str
    records: int
    read_at: str | None
    fields: tuple[Field, ...] = ()


@dataclass(frozen=True)
class Found:
    """The answer of :func:`find_objects`."""

    as_of: str | None
    objects: tuple[ObjectInfo, ...]
    more: int


@dataclass(frozen=True)
class Page:
    """The answer of :func:`read_records`. ``afters[i]`` is the cursor that
    reads on after ``records[i]``. ``more`` says that a record follows the
    last one."""

    object: str
    as_of: str | None
    fields: tuple[Field, ...]
    records: tuple[dict[str, Any], ...]
    afters: tuple[str, ...]
    more: bool


@dataclass(frozen=True)
class Counted:
    """The answer of :func:`count_records`."""

    object: str
    as_of: str | None
    total: int
    group_by: str | None = None
    groups: tuple[tuple[Any, int], ...] = ()
    rest: int = 0
    #: CAPS-4: the number field of the sum, or None for no sum.
    sum_field: str | None = None
    #: The sum of all matching records, as exact text, or None when no value
    #: was a number. None for :data:`BY_CURRENCY` too: that sum would add
    #: more than one currency.
    sum: str | None = None
    #: The values that the sum added.
    summed: int = 0
    #: The sum of each group, in the order of ``groups``.
    group_sums: tuple[str | None, ...] = ()
    #: For a sum of a currency field: :data:`NO_CURRENCY_FIELD` or
    #: :data:`BY_CURRENCY`. Empty for each other sum.
    sum_note: str = ""
    #: DATA-3c: the number field of the average, or None for no average.
    average_field: str | None = None
    #: The mean of the plain numbers of all matching records, as exact text
    #: with at most 6 places, or None when no value was a number. None for
    #: :data:`BY_CURRENCY` too: that mean would mix currencies.
    average: str | None = None
    #: The values that the mean used.
    averaged: int = 0
    #: The mean and the count of used values of each group, in the order of
    #: ``groups``.
    group_averages: tuple[str | None, ...] = ()
    group_averaged: tuple[int, ...] = ()
    #: For an average of a currency field: :data:`NO_CURRENCY_FIELD` or
    #: :data:`BY_CURRENCY`. Empty for each other average.
    average_note: str = ""


@dataclass(frozen=True)
class _Copy:
    as_of: str | None
    read_at: dict[str, str | None] = field(default_factory=dict)


# ── The SQL (each statement names the Salesforce source, MR6) ───────────────

_ANY_RECORD_SQL = (
    "SELECT r.id FROM crm_module_records r WHERE r.organization_id = CAST(:org AS uuid) "
    "AND r.ext_source = 'salesforce' LIMIT 1"
)
_DEFS_SQL = (
    "SELECT f.key, f.label, f.type FROM crm_field_defs f "
    "WHERE f.organization_id = CAST(:org AS uuid) AND f.source = 'salesforce' "
    "AND f.entity = :entity ORDER BY f.position, f.key"
)
_ENTITIES_SQL = (
    "SELECT DISTINCT f.entity FROM crm_field_defs f "
    "WHERE f.organization_id = CAST(:org AS uuid) AND f.source = 'salesforce'"
)
_COUNTS_SQL = (
    "SELECT r.module, count(*) AS n FROM crm_module_records r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = 'salesforce' "
    "GROUP BY r.module"
)
_MATCHED_SQL = (
    "SELECT f.entity, count(*) AS n FROM crm_field_defs f "
    "WHERE f.organization_id = CAST(:org AS uuid) AND f.source = 'salesforce' "
    "AND lower(f.key || ' ' || f.label) LIKE ANY (CAST(:patterns AS text[])) "
    "GROUP BY f.entity"
)
_FIELDS_OF_SQL = (
    "SELECT f.entity, f.key, f.label, f.type FROM crm_field_defs f "
    "WHERE f.organization_id = CAST(:org AS uuid) AND f.source = 'salesforce' "
    "AND f.entity = ANY (CAST(:entities AS text[])) "
    # A field that matches a word comes first (MIR-4b), so the cap of
    # MAX_FIND_FIELDS never hides it. The rest keep the describe order.
    "ORDER BY f.entity, "
    "(lower(f.key || ' ' || f.label) LIKE ANY (CAST(:patterns AS text[]))) DESC, "
    "f.position, f.key"
)
#: One page, newest first, by the keyset ``(ext_modified_at, id)`` (MR10).
#: Postgres cuts each value (MR9). ``{where}`` holds the bound terms of
#: :func:`_terms`, and ``{after}`` the bound keyset.
_READ_SQL = (
    "SELECT r.id, r.ext_id, r.ext_modified_at, left(r.name, :cut) AS name, "
    "length(r.name) AS name_length, "
    "(SELECT coalesce(jsonb_object_agg(e.key, CASE WHEN length(e.value #>> '{{}}') > :cut "
    "THEN to_jsonb(left(e.value #>> '{{}}', :cut)) ELSE e.value END), '{{}}'::jsonb) "
    "FROM jsonb_each(r.fields) e WHERE e.key = ANY (CAST(:keys AS text[]))) AS picked, "
    "(SELECT coalesce(jsonb_object_agg(e.key, length(e.value #>> '{{}}')), '{{}}'::jsonb) "
    "FROM jsonb_each(r.fields) e WHERE e.key = ANY (CAST(:keys AS text[])) "
    "AND length(e.value #>> '{{}}') > :cut) AS cut_lengths "
    "FROM crm_module_records r WHERE r.organization_id = CAST(:org AS uuid) "
    "AND r.ext_source = 'salesforce' AND r.module = :module{where}{after} "
    "ORDER BY coalesce(r.ext_modified_at, '-infinity'::timestamptz) DESC, r.id DESC "
    "LIMIT :n"
)
_AFTER_SQL = (
    " AND (coalesce(r.ext_modified_at, '-infinity'::timestamptz), r.id) < "
    "(CAST(CAST(:after_at AS text) AS timestamptz), CAST(CAST(:after_id AS text) AS uuid))"
)
_COUNT_SQL = (
    "SELECT count(*) AS n FROM crm_module_records r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = 'salesforce' "
    "AND r.module = :module{where}"
)
#: CAPS-4: the number of one field, over the same WHERE as the count. The key
#: is a bound parameter. DATA-3e (task 6340): the value is a number by the
#: one rule of the dataset store, ``jsonb_casts.number_of`` with
#: ``source=True``. A JSON number is a number. A JSON string is a number when
#: it has the shape ``jsonb_casts.NUMBER_TEXT``. Each other value is NULL, so
#: the sum leaves it out, and ``summed`` gives the count that the sum added.
_MEASURE = jsonb_casts.number_of("r.fields", "CAST(:sum_key AS text)", source=True)
#: :data:`_MEASURE` in a template of ``str.format``: each brace of the
#: pattern doubled.
_SUM_PART = _MEASURE.replace("{", "{{").replace("}", "}}")
_SUM_SQL = (
    f"SELECT count(*) AS n, sum({_SUM_PART}) AS s, count({_SUM_PART}) AS summed "
    "FROM crm_module_records r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = 'salesforce' "
    "AND r.module = :module{where}"
)
#: The largest groups first (MR11). The cut of a value happens after the
#: count, so two long values never fold into one group.
_GROUPS_SQL = (
    "SELECT left(g.value, :cut) AS value, length(g.value) AS value_length, g.n FROM "
    "(SELECT r.fields ->> :group_key AS value, count(*) AS n FROM crm_module_records r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = 'salesforce' "
    "AND r.module = :module{where} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT :most) g "
    "ORDER BY g.n DESC, g.value"
)
#: CAPS-4: the groups of :data:`_GROUPS_SQL`, each with its sum.
_GROUPS_SUM_SQL = (
    "SELECT left(g.value, :cut) AS value, length(g.value) AS value_length, g.n, g.s FROM "
    "(SELECT r.fields ->> :group_key AS value, count(*) AS n, "
    f"sum({_SUM_PART}) AS s FROM crm_module_records r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = 'salesforce' "
    "AND r.module = :module{where} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT :most) g "
    "ORDER BY g.n DESC, g.value"
)
#: DATA-3c: the groups of :data:`_GROUPS_SQL`, each with the sum and the
#: count of its plain numbers. The mean is the one divided by the other.
_GROUPS_AVERAGE_SQL = (
    "SELECT left(g.value, :cut) AS value, length(g.value) AS value_length, g.n, g.s, "
    "g.used FROM (SELECT r.fields ->> :group_key AS value, count(*) AS n, "
    f"sum({_SUM_PART}) AS s, count({_SUM_PART}) AS used FROM crm_module_records r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = 'salesforce' "
    "AND r.module = :module{where} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT :most) g "
    "ORDER BY g.n DESC, g.value"
)
_CURSOR_EXISTS_SQL = (
    "SELECT 1 FROM crm_sync_cursors WHERE organization_id = CAST(:org AS uuid) "
    "AND module LIKE 'salesforce:obj:%' LIMIT 1"
)


# ── The access step (MR3 to MR5) ────────────────────────────────────────────


async def _granted_row(db: Any, caller: Any) -> store.Connection:
    """The ``api:salesforce`` row of the caller's org, read again, after THE
    grant of the routes. Else :data:`NOT_FOUND` or :data:`NEEDS_RECONNECT`."""
    from gateway.routes import api_connections as routes

    org = str(caller.organization_id or "")
    row = await routes.read_row(db, org, SOURCE)
    if not routes.served(row) or not routes.granted(caller.has_permission, SOURCE, row):
        raise Refused(NOT_FOUND)
    if row.status != store.STATUS_CONNECTED:
        raise Refused(NEEDS_RECONNECT)
    return row


async def _open(db: Any, caller: Any) -> _Copy:
    """Steps 1 to 3 of the module doc, in the transaction of *db*."""
    org = str(caller.organization_id or "")
    await db.execute(text(TIMEOUT_SQL))
    await _granted_row(db, caller)
    credential = await store.load_credential(
        db, org, salesforce_mirror.PROVIDER, salesforce_mirror.OWNING_APP)
    sealed = salesforce_mirror.sealed_source(credential)
    problem = salesforce_mirror.source_problem(*sealed)
    if problem is not None:
        raise Refused(problem)
    cursors = await runs.read_cursors(db, org, salesforce_mirror.KEY_PREFIX)
    objects = {k[len(salesforce_mirror.OBJECT_KEY_PREFIX):]: c for k, c in cursors.items()
               if k.startswith(salesforce_mirror.OBJECT_KEY_PREFIX)}
    last = cursors.get(salesforce_mirror.RUN_KEY)
    if not objects:
        found = (await db.execute(text(_ANY_RECORD_SQL), {"org": org})).first()
        raise Refused(SOURCE_CHANGED if found is not None else EMPTY)
    stored = [salesforce_mirror.stored_source(c.state) for c in objects.values()]
    if last is not None and salesforce_mirror.stored_source(last.state)[0] is not None:
        stored.append(salesforce_mirror.stored_source(last.state))
    changed = salesforce_mirror.copy_problem(sealed, stored)
    if changed is not None:
        raise Refused(changed)
    return _Copy(
        as_of=_stamp((last.state or {}).get("finished_at")) if last is not None else None,
        read_at={name: _stamp((c.state or {}).get("read_at")) for name, c in objects.items()})


def _stamp(value: Any) -> str | None:
    """*value* when it is an ISO time with a zone, as the runner writes it."""
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return None
    return found.isoformat() if found.tzinfo is not None else None


def _object_as_of(copy: _Copy, sobject: str) -> str | None:
    """MR12: the ``read_at`` of the object, or the ``finished_at`` of the run."""
    return copy.read_at.get(sobject) or copy.as_of


async def attachable(caller: Any) -> bool:
    """True when the caller may read the copy and the copy holds an object:
    the row, THE grant and one object cursor. The attach step asks it."""
    org = str(caller.organization_id or "")
    if not org:
        return False
    async with tenant_session(org) as db:
        try:
            await _granted_row(db, caller)
        except Refused as refused:
            if refused.code == NOT_FOUND:
                return False
        found = (await db.execute(text(_CURSOR_EXISTS_SQL), {"org": org})).first()
    return found is not None


# ── The arguments (MR7) ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class Term:
    key: str
    op: str
    value: str


def check_object(sobject: Any) -> str:
    """The object name, or :data:`NOT_FOUND` for another shape."""
    if not isinstance(sobject, str) or not _OBJECT.fullmatch(sobject):
        raise Refused(NOT_FOUND)
    return sobject


def check_filters(filters: Any, defs: Sequence[Field]) -> list[Term]:
    """The terms of *filters*: at most :data:`MAX_TERMS`, each with a field
    key of *defs*, an operator of :data:`OPERATORS` and a value of at most
    :data:`MAX_VALUE` characters. A number field takes a number for ``gte``
    and ``lte``. Each other shape is :data:`BAD_ARGUMENT`."""
    if filters is None:
        return []
    if not isinstance(filters, list) or len(filters) > MAX_TERMS:
        raise Refused(BAD_ARGUMENT)
    types = {d.key: d.type for d in defs}
    terms: list[Term] = []
    for item in filters:
        if not isinstance(item, Mapping) or set(item) - {"field", "op", "value"}:
            raise Refused(BAD_ARGUMENT)
        key, op, value = item.get("field"), item.get("op", "eq"), item.get("value")
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, int | float):
            value = str(value)
        if (not isinstance(key, str) or key not in types or op not in OPERATORS
                or not isinstance(value, str) or not value or len(value) > MAX_VALUE):
            raise Refused(BAD_ARGUMENT)
        if op in ("gte", "lte") and types[key] in NUMBER_TYPES and not _NUMBER_RE.match(value):
            raise Refused(BAD_ARGUMENT)
        terms.append(Term(key, op, value))
    return terms


def _terms(terms: Sequence[Term], types: Mapping[str, str]) -> tuple[str, dict[str, Any]]:
    """The SQL of *terms*, with a bound key and a bound value for each. No
    text of a term goes into the SQL."""
    parts: list[str] = []
    params: dict[str, Any] = {}
    for i, term in enumerate(terms):
        k, v = f"fk{i}", f"fv{i}"
        params[k], params[v] = term.key, term.value
        if term.op == "eq":
            parts.append(f" AND lower(r.fields ->> :{k}) = lower(:{v})")
        elif term.op == "contains":
            parts.append(f" AND strpos(lower(r.fields ->> :{k}), lower(:{v})) > 0")
        elif types.get(term.key) in NUMBER_TYPES:
            sign = ">=" if term.op == "gte" else "<="
            params["number_shape"] = _NUMBER
            parts.append(f" AND (CASE WHEN r.fields ->> :{k} ~ :number_shape THEN "
                         f"CAST(r.fields ->> :{k} AS numeric) END) {sign} CAST(CAST(:{v} AS text) AS numeric)")
        else:
            sign = ">=" if term.op == "gte" else "<="
            parts.append(f" AND r.fields ->> :{k} {sign} :{v}")
    return "".join(parts), params


def _after_of(at: datetime | None, row_id: Any) -> str:
    raw = json.dumps([at.isoformat() if at is not None else _NO_TIME, str(row_id)])
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def check_after(after: Any) -> tuple[str, str] | None:
    """The keyset of an ``after`` cursor, or None for no cursor. Each other
    shape is :data:`BAD_ARGUMENT`."""
    if after is None or after == "":
        return None
    if not isinstance(after, str) or len(after) > 200:
        raise Refused(BAD_ARGUMENT)
    try:
        raw = base64.urlsafe_b64decode(after + "=" * (-len(after) % 4)).decode("utf-8")
        at, row_id = json.loads(raw)
        uuid.UUID(str(row_id))
        if at != _NO_TIME and datetime.fromisoformat(str(at)).tzinfo is None:
            raise ValueError("no zone")
    except (ValueError, TypeError, UnicodeDecodeError, RecursionError):
        raise Refused(BAD_ARGUMENT) from None
    return str(at), str(row_id)


def check_limit(limit: Any) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise Refused(BAD_ARGUMENT)
    return min(limit, MAX_LIMIT)


def pick_fields(fields: Any, defs: Sequence[Field]) -> list[Field]:
    """The fields of each record besides ``Id`` and the name (MR9). With no
    *fields*: the first :data:`MAX_FIELDS` fields that are not of
    :data:`LEFT_OUT_TYPES`. Else each key of *fields*, which must be a key of
    *defs*."""
    by_key = {d.key: d for d in defs}
    if fields is None or fields == []:
        return [d for d in defs if d.type not in LEFT_OUT_TYPES
                and d.key not in ("Id", "Name")][:MAX_FIELDS]
    if not isinstance(fields, list) or len(fields) > MAX_FIELDS:
        raise Refused(BAD_ARGUMENT)
    if any(not isinstance(k, str) or k not in by_key for k in fields):
        raise Refused(BAD_ARGUMENT)
    return [by_key[k] for k in dict.fromkeys(fields)]


def mark_cut(value: str, length: int | None) -> str:
    """*value* with the marker of MR9 when Postgres cut it."""
    if length is None or length <= len(value):
        return value
    return f"{value}… [cut: {length} characters in all]"


# ── The three reads ─────────────────────────────────────────────────────────


async def _defs(db: Any, org: str, sobject: str) -> list[Field]:
    rows = (await db.execute(text(_DEFS_SQL), {
        "org": org, "entity": f"module:{salesforce_mirror.module_of(sobject)}"})).fetchall()
    return [Field(str(r.key), str(r.label or r.key), str(r.type or "")) for r in rows]


def _timeout(exc: DBAPIError) -> bool:
    orig = getattr(exc, "orig", None)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return str(code) == _QUERY_CANCELED


async def find_objects(caller: Any, words: Any) -> Found:
    """The objects of the copy. With *words*: at most :data:`MAX_FIND`
    objects whose name or field matches a word, each with its fields. With
    none: the objects that hold records, the largest first."""
    org = str(caller.organization_id or "")
    found_words = list(dict.fromkeys(_WORD.findall(str(words or "").lower()[:400])))[:MAX_WORDS]
    try:
        async with tenant_session(org) as db:
            copy = await _open(db, caller)
            prefix = f"module:{salesforce_mirror.MODULE_PREFIX}"
            entities = {str(r.entity) for r in
                        (await db.execute(text(_ENTITIES_SQL), {"org": org})).fetchall()}
            names = sorted(e[len(prefix):] for e in entities if e.startswith(prefix))
            counts = {str(r.module): int(r.n) for r in
                      (await db.execute(text(_COUNTS_SQL), {"org": org})).fetchall()}

            def _records(name: str) -> int:
                return counts.get(salesforce_mirror.module_of(name), 0)

            if not found_words:
                held = sorted((n for n in names if _records(n) > 0),
                              key=lambda n: (-_records(n), n))
                listed = tuple(ObjectInfo(n, _records(n), _object_as_of(copy, n))
                               for n in held[:MAX_LIST])
                return Found(as_of=copy.as_of, objects=listed, more=max(len(held) - MAX_LIST, 0))
            matched = {str(r.entity)[len(prefix):]: int(r.n) for r in (await db.execute(
                text(_MATCHED_SQL), {"org": org, "patterns": [f"%{w}%" for w in found_words]},
            )).fetchall() if str(r.entity).startswith(prefix)}

            def _score(name: str) -> int:
                return 100 * sum(w in name.lower() for w in found_words) + matched.get(name, 0)

            ranked = sorted((n for n in names if _score(n) > 0),
                            key=lambda n: (-_score(n), -_records(n), n))
            picked = ranked[:MAX_FIND]
            fields: dict[str, list[Field]] = {n: [] for n in picked}
            if picked:
                for r in (await db.execute(text(_FIELDS_OF_SQL), {
                        "org": org, "patterns": [f"%{w}%" for w in found_words],
                        "entities": [f"{prefix}{n}" for n in picked]})).fetchall():
                    name = str(r.entity)[len(prefix):]
                    if name in fields and len(fields[name]) < MAX_FIND_FIELDS:
                        fields[name].append(Field(str(r.key), str(r.label or r.key),
                                                  str(r.type or "")))
    except DBAPIError as exc:
        if _timeout(exc):
            raise Refused(TOO_SLOW) from None
        raise
    return Found(as_of=copy.as_of, objects=tuple(
        ObjectInfo(n, _records(n), _object_as_of(copy, n), tuple(fields[n])) for n in picked),
        more=max(len(ranked) - MAX_FIND, 0))


async def read_records(caller: Any, sobject: Any, filters: Any = None, fields: Any = None,
                       limit: Any = None, after: Any = None) -> Page:
    """One page of the records of *sobject*, newest first (MR7, MR9, MR10)."""
    org = str(caller.organization_id or "")
    name = check_object(sobject)
    try:
        async with tenant_session(org) as db:
            copy = await _open(db, caller)
            defs = await _defs(db, org, name)
            if not defs:
                raise Refused(NOT_FOUND)
            terms = check_filters(filters, defs)
            shown = pick_fields(fields, defs)
            most = check_limit(limit)
            keyset = check_after(after)
            where, params = _terms(terms, {d.key: d.type for d in defs})
            params.update(org=org, module=salesforce_mirror.module_of(name), cut=CUT,
                          keys=[d.key for d in shown], n=most + 1)
            if keyset is not None:
                params.update(after_at=keyset[0], after_id=keyset[1])
            sql = _READ_SQL.format(where=where, after=_AFTER_SQL if keyset is not None else "")
            rows = (await db.execute(text(sql), params)).fetchall()
    except DBAPIError as exc:
        if _timeout(exc):
            raise Refused(TOO_SLOW) from None
        raise
    records: list[dict[str, Any]] = []
    afters: list[str] = []
    for row in rows[:most]:
        picked = dict(row.picked or {})
        lengths = dict(row.cut_lengths or {})
        record: dict[str, Any] = {"Id": str(row.ext_id)}
        if row.name is not None:
            record["Name"] = mark_cut(str(row.name), row.name_length)
        for d in shown:
            if d.key in picked:
                value = picked[d.key]
                record[d.key] = mark_cut(value, lengths.get(d.key)) if isinstance(
                    value, str) else value
        records.append(record)
        afters.append(_after_of(row.ext_modified_at, row.id))
    return Page(object=name, as_of=_object_as_of(copy, name), fields=tuple(shown),
                records=tuple(records), afters=tuple(afters), more=len(rows) > most)


def _exact(value: Any) -> str | None:
    """A sum of Postgres as exact text with no exponent, or None for no sum."""
    return None if value is None else format(Decimal(str(value)), "f")


def _mean(total: Any, used: Any) -> str | None:
    """DATA-3c: *total* divided by *used*, as exact text with no exponent.
    None when no value was a number. DATA-3e: the one mean of
    ``acb_common.exact_mean``, which the dataset answer calls too."""
    return exact_mean.mean_text(total, used)


def _currency_note(kind: str, types: Mapping[str, str], group_by: Any) -> str:
    """The note of a measure of a field of type *kind*. A ``currency`` field
    on an object with :data:`CURRENCY_FIELD` gives :data:`MIXED_CURRENCY`,
    unless *group_by* is that field."""
    if kind != "currency":
        return ""
    if CURRENCY_FIELD not in types:
        return NO_CURRENCY_FIELD
    if group_by != CURRENCY_FIELD:
        raise Refused(MIXED_CURRENCY)
    return BY_CURRENCY


def check_sum_field(sum_field: Any, defs: Sequence[Field],
                    group_by: Any = None) -> tuple[str | None, str]:
    """The key of the sum and its note, or ``(None, "")`` for no sum.

    The key must name a field of a type of :data:`NUMBER_TYPES`, else
    :data:`BAD_ARGUMENT`. A ``percent`` field gives :data:`SUM_PERCENT`. A
    ``currency`` field on an object with :data:`CURRENCY_FIELD` gives
    :data:`MIXED_CURRENCY`, unless *group_by* is that field. With no such
    field, the note says that the amounts are added as numbers."""
    if sum_field is None or sum_field == "":
        return None, ""
    types = {d.key: d.type for d in defs}
    kind = types.get(sum_field) if isinstance(sum_field, str) else None
    if kind not in NUMBER_TYPES:
        raise Refused(BAD_ARGUMENT)
    if kind == "percent":
        raise Refused(SUM_PERCENT)
    return sum_field, _currency_note(kind, types, group_by)


def check_average_field(average_field: Any, defs: Sequence[Field],
                        group_by: Any = None) -> tuple[str | None, str]:
    """DATA-3c: the key of the average and its note, or ``(None, "")`` for
    no average. The key must name a field of a type of
    :data:`AVERAGE_TYPES`, else :data:`BAD_ARGUMENT`. The currency rule is
    the rule of :func:`check_sum_field`."""
    if average_field is None or average_field == "":
        return None, ""
    types = {d.key: d.type for d in defs}
    kind = types.get(average_field) if isinstance(average_field, str) else None
    if kind not in AVERAGE_TYPES:
        raise Refused(BAD_ARGUMENT)
    return average_field, _currency_note(kind, types, group_by)


async def count_records(caller: Any, sobject: Any, filters: Any = None,
                        group_by: Any = None, sum_field: Any = None,
                        average_field: Any = None) -> Counted:
    """The exact count of the records of *sobject* that match *filters*, and
    with *group_by* the :data:`MAX_GROUPS` largest groups and the rest
    (MR11). With *sum_field* (CAPS-4), the sum of that number field too, over
    all matching records and in each group. Postgres adds the values, so no
    record leaves the database for the sum.

    DATA-3c: with *average_field*, the mean of that number field, over all
    matching records and in each group. Postgres gives the sum and the count
    of the plain numbers, and Python divides them. One call takes one
    measure: *sum_field* and *average_field* together give
    :data:`BAD_ARGUMENT`."""
    org = str(caller.organization_id or "")
    name = check_object(sobject)
    try:
        async with tenant_session(org) as db:
            copy = await _open(db, caller)
            defs = await _defs(db, org, name)
            if not defs:
                raise Refused(NOT_FOUND)
            terms = check_filters(filters, defs)
            if group_by is not None and group_by != "" and (
                    not isinstance(group_by, str) or group_by not in {d.key for d in defs}):
                raise Refused(BAD_ARGUMENT)
            summing, note = check_sum_field(sum_field, defs, group_by)
            averaging, average_note = check_average_field(average_field, defs, group_by)
            if summing and averaging:
                raise Refused(BAD_ARGUMENT)
            measured = summing or averaging
            where, params = _terms(terms, {d.key: d.type for d in defs})
            params.update(org=org, module=salesforce_mirror.module_of(name))
            whole: str | None = None
            summed = 0
            mean: str | None = None
            if measured:
                params.update(sum_key=measured)
                row = (await db.execute(text(_SUM_SQL.format(where=where)), params)).one()
                total, summed = int(row.n or 0), int(row.summed or 0)
                if summing:
                    whole = _exact(row.s)
                else:
                    mean = _mean(row.s, summed)
            else:
                total = int((await db.execute(
                    text(_COUNT_SQL.format(where=where)), params)).scalar() or 0)
            groups: list[tuple[Any, int]] = []
            sums: list[str | None] = []
            means: list[str | None] = []
            used: list[int] = []
            if group_by:
                sql = (_GROUPS_SUM_SQL if summing else _GROUPS_AVERAGE_SQL if averaging
                       else _GROUPS_SQL)
                grouped = await db.execute(text(sql.format(where=where)), {
                    **params, "group_key": group_by, "cut": CUT, "most": MAX_GROUPS})
                for r in grouped.fetchall():
                    value = mark_cut(str(r.value), r.value_length) if r.value is not None else None
                    groups.append((value, int(r.n)))
                    if summing:
                        sums.append(_exact(r.s))
                    elif averaging:
                        used.append(int(r.used or 0))
                        means.append(_mean(r.s, r.used))
    except DBAPIError as exc:
        if _timeout(exc):
            raise Refused(TOO_SLOW) from None
        raise
    return Counted(object=name, as_of=_object_as_of(copy, name), total=total,
                   group_by=group_by or None, groups=tuple(groups),
                   rest=total - sum(n for _v, n in groups) if group_by else 0,
                   sum_field=summing, sum=None if note == BY_CURRENCY else whole,
                   summed=summed if summing else 0, group_sums=tuple(sums),
                   sum_note=note, average_field=averaging,
                   average=None if average_note == BY_CURRENCY else mean,
                   averaged=summed if averaging else 0, group_averages=tuple(means),
                   group_averaged=tuple(used), average_note=average_note)


__all__ = [
    "BAD_ARGUMENT",
    "BY_CURRENCY",
    "COPY_ORG_UNKNOWN",
    "CREDENTIAL_UNREADABLE",
    "CURRENCY_FIELD",
    "EMPTY",
    "MIXED_CURRENCY",
    "NEEDS_RECONNECT",
    "NOT_FOUND",
    "NO_CURRENCY_FIELD",
    "ORG_ID_UNKNOWN",
    "SOURCE",
    "SOURCE_CHANGED",
    "SUM_PERCENT",
    "TOO_SLOW",
    "Counted",
    "Field",
    "Found",
    "ObjectInfo",
    "Page",
    "Refused",
    "attachable",
    "count_records",
    "find_objects",
    "read_records",
]
