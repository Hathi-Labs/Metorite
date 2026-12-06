"""The profiler of a connection (WS-SEM SEM-13a, task 3835, and SEM-13b,
task 3836).

Spec: ``project-docs/specs/semantic_model.md`` §4.2, §10.5, §10.7, §10.9 and
§10.10. Dark behind ``CONNECTION_MODEL_ORGS``. No caller exists yet.

:func:`profile` does steps 1 to 4 of §4.2 for ONE MCP connection of an org.
Step 3, the decide step, lives in ``connections/profiler_decide.py``. It is
dark behind the mode of ``connection.map_model``, ``off`` by default, and
then the ``ai`` section of the draft is empty.

1. **Discover.** ONE live ``tools/list`` with the raw input schemas
   (``mcp_tools.live_tool_schemas``, through the run of
   ``mcp_tools.org_read_run``).
2. **Shape reads.** It calls a tool only when each of these holds. The admin
   approved the text of the tool (B1b-3), and the text has not changed. The
   one class rule puts it in class A. It does not say ``destructiveHint``
   true or ``idempotentHint`` false. Its input schema has no required
   argument, or one required ``string`` argument that a key of an earlier
   read fills. Never a value. The plan is cut to :data:`MAX_CALLS` calls in
   a fixed order. A result over :data:`RESULT_BYTES_MAX` bytes skips that
   tool. Both count in ``left_out``. The time cap of :data:`RUN_S` seconds,
   a cache that cannot count, a full org window and a call that raises a
   change of the server stop the run, and then the run writes nothing. The
   server identity is checked once, at the list read.
3. **Decide (SEM-13b).** Only when no saved row has the shape
   (``semantic_model.read_shape``, SEM-13e-1) and the code body passes the
   local checks (``shape_only`` and the size cap): one request for each
   entity, with closed lists only, paid by the ``connected_by`` member
   (``profiler_decide.decide``). It runs with no session open.

   **The compare (SEM-13e-1, §10.10).** A saved row of the hash, in any
   state, ends the run :data:`SAME` with no decide call and no row. The run
   asks again only when ``again`` is true (the admin's "Read it again"),
   the mode is ``on`` and the row is not made by ``admin``. A run that
   gets no new ``ai`` item writes no row and ends :data:`SAME`.

   **The reuse (SEM-13e-2, §10.10).** The run reads the body of the base
   row (``semantic_model.read_model_row``): the row of the same hash, else
   the highest version of the connection. An entity with the same field
   key:type pairs and an ``ai`` item in that row copies its closed words
   and asks nothing. An entity with the same shape and no ``ai`` item asks
   only under the rule of ``again``. A new or changed entity asks. The run
   never copies an ``admin`` item.
4. **Write the draft.** The body keeps keys, types, counts and the first and
   last date only, never a value. Each key and type is normalised to the
   grammar of §10.4 (:func:`normalise_key`, :func:`normalise_type`).
   ``semantic_model.save_draft`` writes it with ``untrusted_origin=False``.

**The sample figures (SEM-18, task 4184, §10.9).** ``_Shape`` counts the
distinct records of each entity from the results that ``_Reads.one``
passes, so each cap holds. A record with an ``id`` counts once over all
reads (task 4573). An entity that two or more reads fill gets no figure when
a record holds no ``id``. The body holds no ``records`` count. Each field gets ``fill``, ``distinct``, a length
range and the shares of the closed pattern words (:func:`pattern_word`),
only at ``catalogue.SAMPLE_FLOOR`` records. A field that names a secret gets
``fill`` only. The figures never hold a value, never go to a model and stay
out of ``shape_hash``. ``_write`` drops them first, then the new ``ai``
items, then the copied items.

**No member (§10.5 "The decision on approval").** The run reads with no
member, so it never takes a grant and never counts a member. It still obeys
what the admin approved, and a failed read of the approvals gives no call.

**The origin.** It profiles only an ``mcp:`` org row of the registry whose
transport is ``http-sse`` or ``http`` (the cloud MCP path). It refuses each
other row, so it refuses a local link. SEM-17 sets the untrusted mark for
a local link.

**Tenancy (R5).** *org* comes from the caller's job, never from request
input. Each database read and write runs in ``tenant_session(org)``, and no
session stays open over a network step.

Fences: ``tests/unit/test_connection_profiler.py``,
``tests/unit/test_connection_value_profile.py`` and cases of
``tests/unit/test_connection_semantic_model_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from acb_common import get_logger

from gateway.connections import mcp as mcp_registry
from gateway.connections import mcp_tools, profiler_decide, semantic_model, store
from gateway.crm_sync.catalogue import (
    _SECRET_WORDS,
    FIGURE_KEYS,
    LENGTH_WORDS,
    PART_ITEMS_MAX,
    PATTERN_WORDS,
    PATTERNS_MAX,
    SAMPLE_FLOOR,
    ai_description,
    connection_key_problem,
    has_money_mark,
    number_like,
    shape_only,
)
from gateway.studio import mcp_actions

_log = get_logger("connections.profiler")

__all__ = [
    "MAX_CALLS",
    "RESULT_BYTES_MAX",
    "RUN_S",
    "Profile",
    "normalise_key",
    "normalise_type",
    "pattern_word",
    "profile",
    "reduce_schema",
    "shape_hash",
]

#: The most ``tools/call`` steps of one run (§4.2 step 2).
MAX_CALLS = 20
#: The most seconds of one run, from its first network step.
RUN_S = 30.0
#: The most bytes of one cut, cleaned result (``mcp_tools.shape_result``).
RESULT_BYTES_MAX = 64 * 1024

#: The seven types of JSON Schema. A reduced schema keeps one of them or
#: :data:`UNKNOWN`.
JSON_TYPES = frozenset({"string", "number", "integer", "boolean", "array", "object", "null"})
UNKNOWN = "unknown"

#: The closed table from a source type to one plain word (§10.5 "The
#: normalisation"). A type that is not here becomes :data:`UNKNOWN`.
TYPE_WORDS: Mapping[str, str] = {
    **{w: "string" for w in ("string", "str", "text", "varchar", "char", "utf8")},
    **{w: "integer" for w in ("integer", "int", "int8", "int16", "int32", "int64", "uint8",
                              "uint16", "uint32", "uint64", "long", "bigint", "smallint")},
    **{w: "number" for w in ("number", "float", "float32", "float64", "double", "decimal",
                             "numeric", "real")},
    **{w: "boolean" for w in ("boolean", "bool")},
    "date": "date",
    **{w: "datetime" for w in ("datetime", "timestamp")},
    **{w: "array" for w in ("array", "list")},
    **{w: "object" for w in ("object", "map", "struct")},
    "null": "null",
}

#: The outcomes of :func:`profile`. Only :data:`SAVED` writes a row.
OFF = "off"
SAVED = "saved"
SAME = "same"
EMPTY = "empty"

_DIGITS = re.compile(r"(?<=\d)(?=\d)")
#: A figure in the raw text: 5 or more digits in a row, or 6 or more digits
#: that only ``-`` or ``_`` join (a date such as ``2024-01-15``, an account
#: or card number, an amount such as ``4_500_000``). Such a key or type is
#: left out, never normalised (F2 and G1, fail closed). The rule reads the
#: RAW text, before the dash rule. Any other key gets the ``_`` of the digit
#: rule. No digit rule can see a figure written as letters (§10.5 F3).
_LONG_DIGITS = re.compile(r"\d{5,}|\d(?:[-_]?\d){5,}")
_DATE_HEAD = re.compile(r"(\d{4}-\d{2}-\d{2})(?:$|[T ])")


def _clock() -> float:
    """The clock of the run caps, in seconds. A test replaces it."""
    return time.monotonic()


@dataclass(frozen=True)
class Profile:
    """What one run did. It holds no value, no url and no header.

    ``outcome`` is :data:`OFF`, :data:`SAVED`, :data:`SAME`, :data:`EMPTY`,
    ``refused:<code>``, ``stopped:<cap>`` or ``failed:<reason>``.

    SEM-13b: ``questions`` and ``requests`` count what the decide step asked
    and sent. ``decide`` is the reason that the step ended
    (``profiler_decide.Decided``), or None when the step did not run.

    SEM-13e-1: ``base`` is the state of the saved row of the same hash
    (``semantic_model.read_shape``), or None when no row has it. For a new
    hash, the run reuses the items of the highest version (SEM-13e-2), and
    ``base`` stays None.

    SEM-18: ``figures`` is the count of the field items of the saved body
    that hold a sample figure. It is 0 when the run saves no row."""

    outcome: str
    calls: int = 0
    left_out: int = 0
    version: int | None = None
    shape_hash: str | None = None
    questions: int = 0
    requests: int = 0
    decide: str | None = None
    base: str | None = None
    figures: int = 0


# ── The pure parts ──────────────────────────────────────────────────────────


def reduce_schema(schema: Any) -> dict[str, str] | None:
    """The required arguments of an ``inputSchema`` and the JSON type of
    each, or ``None`` when the schema is not an object (no call).

    It keeps no description, no default value and no enum value. A type
    outside :data:`JSON_TYPES`, a list of types and a missing type become
    :data:`UNKNOWN`."""
    if not isinstance(schema, Mapping) or schema.get("type") != "object":
        return None
    required = schema.get("required", [])
    props = schema.get("properties", {})
    if (not isinstance(required, list) or not isinstance(props, Mapping)
            or not all(isinstance(r, str) for r in required)):
        return None
    out: dict[str, str] = {}
    for name in required:
        prop = props.get(name)
        kind = prop.get("type") if isinstance(prop, Mapping) else None
        out[name] = kind if isinstance(kind, str) and kind in JSON_TYPES else UNKNOWN
    return out


def normalise_key(raw: Any) -> str | None:
    """*raw* as a key of §10.4, or ``None`` when it still fails the rule.

    A raw key that holds a figure is left out (:data:`_LONG_DIGITS`).
    Else a ``-`` becomes ``_``, and a run of digits gets an ``_``
    between each two digits. So ``list-invoices`` becomes ``list_invoices``
    and ``Custom_Field_10`` becomes ``Custom_Field_1_0``. A dot and a space
    stay refused. The one key rule is ``catalogue.connection_key_problem``,
    and this module keeps no copy."""
    if not isinstance(raw, str) or _LONG_DIGITS.search(raw):
        return None
    key = _DIGITS.sub("_", raw.replace("-", "_"))
    return key if connection_key_problem(key) is None else None


def normalise_type(raw: Any) -> str:
    """A source type as one plain word of :data:`TYPE_WORDS`, else
    :data:`UNKNOWN`. So ``int64`` becomes ``integer``. A word with a run of 5
    or more digits is :data:`UNKNOWN` too, and the column table leaves its
    column out."""
    if not isinstance(raw, str) or _LONG_DIGITS.search(raw):
        return UNKNOWN
    return TYPE_WORDS.get(raw.strip().lower(), UNKNOWN)


def _date_of(value: Any) -> str | None:
    """The ISO date at the head of a date or a date and time, else None."""
    if not isinstance(value, str):
        return None
    found = _DATE_HEAD.match(value)
    if found is None:
        return None
    try:
        return date.fromisoformat(found.group(1)).isoformat()
    except ValueError:
        return None


def _value_type(value: Any) -> str | None:
    """The plain type word of one value, or None for a null. The value
    itself is never kept."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "date" if _date_of(value) is not None else "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, Mapping):
        return "object"
    return UNKNOWN


def _merge_type(old: str | None, new: str | None) -> str | None:
    if old is None or old == new:
        return new if old is None else old
    if new is None:
        return old
    if {old, new} == {"integer", "number"}:
        return "number"
    if {old, new} <= {"date", "datetime", "string"}:
        return "string"
    return UNKNOWN


def shape_hash(shape: Mapping[str, Any]) -> str:
    """The SHA-256 hex of the canonical JSON of the reduced shape: sorted keys
    and the separators ``,`` and ``:``. The shape holds no value, no count
    and no date (§10.5 "The ``shape_hash``")."""
    text = json.dumps(shape, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


# ── The sample figures of a field (SEM-18, §10.9) ───────────────────────────

_SPACE = re.compile(r"\s")
_WEB_LINK = re.compile(r"https?://\S+", re.IGNORECASE)
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./-]*")
_ASCII_LETTER = re.compile(r"[A-Za-z]")
_ASCII_DIGIT = re.compile(r"[0-9]")
_WORD = re.compile(r"[^\W\d_]+")
#: The words whose text gives a length even with a digit in it.
_LINK_WORDS = frozenset({"email", "web_link"})


def _is_email(text: str) -> bool:
    """True when *text* fully matches ``[^@\\s]+@[^@\\s]+\\.[^@\\s]+``.
    The regex backtracks on a long domain of dots, so this test reads the
    same language in linear time: one ``@``, no space, a local part, and a
    dot in the domain with a character on each side of it."""
    if text.count("@") != 1 or _SPACE.search(text) is not None:
        return False
    local, domain = text.split("@")
    return bool(local) and "." in domain[1:-1]


def _has_numeral(text: str) -> bool:
    """The digit rule (§10.9): True when *text* holds any numeric character,
    such as ``5``, ``٣``, ``①``, ``⁹``, ``Ⅻ`` or ``五``."""
    return any(ch.isnumeric() for ch in text)


def pattern_word(value: Any) -> str:
    """The one closed word of ``catalogue.PATTERN_WORDS`` for a value that
    is not null (§10.9 "The closed pattern words"). A text is read after
    ``str.strip()``. The first test that passes wins. The value itself is
    never kept."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, list):
        return "list"
    if isinstance(value, Mapping):
        return "object"
    if not isinstance(value, str):
        return "text"
    text = value.strip()
    if _date_of(text) is not None:
        return "date"
    if number_like(text) or has_money_mark(text):
        return "number"
    if _is_email(text):
        return "email"
    if _WEB_LINK.fullmatch(text):
        return "web_link"
    if _CODE.fullmatch(text) and _ASCII_LETTER.search(text) and _ASCII_DIGIT.search(text):
        return "code"
    if _WORD.fullmatch(text):
        return "word"
    return "text"


def _is_null(value: Any) -> bool:
    """JSON null, or a text that is empty after ``str.strip()``. An absent
    key is null too, and its caller never passes it."""
    return value is None or (isinstance(value, str) and not value.strip())


def _digest(value: Any) -> str:
    """The SHA-256 hex of the canonical JSON of *value*: sorted keys and the
    separators ``,`` and ``:``. It lives in memory for one run only."""
    try:
        text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                          default=str)
    except (TypeError, ValueError):
        text = repr(value)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _record_id(obj: Mapping[str, Any]) -> str | None:
    """The ``id`` of one record as canonical text, else ``None``.

    Only the exact raw name ``id`` counts. The value must be a text, an
    integer or a finite number that is not null (task 4573, §10.9). So
    ``1``, ``"1"`` and ``1.0`` give the same text ``1``. A text counts
    after ``str.strip()``. Another finite number gives ``repr``, so ``1.5``
    and ``"1.5"`` match. NaN and infinity give no id. The text lives in
    memory for one run only."""
    value = obj.get("id")
    if value is None or isinstance(value, bool) or _is_null(value):
        return None
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return str(int(value)) if value.is_integer() else repr(value)
    return None


def _names_secret(key: str) -> bool:
    """True when the field key holds a word of ``catalogue._SECRET_WORDS``,
    in any case, as ``_key_problem`` reads a key name."""
    low = key.lower()
    return any(word in low for word in _SECRET_WORDS)


class _Figures:
    """The counts of one field over the distinct records of one run. It
    keeps hashes and counts in memory, and never a value."""

    def __init__(self) -> None:
        self.filled = 0
        self.values: set[str] = set()
        self.words: dict[str, int] = {}
        #: The hashes of the text values that give a length.
        self.long: set[str] = set()
        self.len_min = 0
        self.len_max = 0

    def add(self, value: Any) -> None:
        if _is_null(value):
            return
        if isinstance(value, str):
            value = value.strip()
        self.filled += 1
        digest = _digest(value)
        self.values.add(digest)
        word = pattern_word(value)
        self.words[word] = self.words.get(word, 0) + 1
        if (isinstance(value, str) and word in LENGTH_WORDS
                and (word in _LINK_WORDS or not _has_numeral(value))):
            size = len(value)
            self.len_min = size if not self.long else min(self.len_min, size)
            self.len_max = size if not self.long else max(self.len_max, size)
            self.long.add(digest)

    def items(self, sample: int, *, secret: bool) -> dict[str, Any]:
        """The figure keys of the field, under the floor rules of §10.9.
        *sample* is the count of the distinct records of its entity, at
        ``catalogue.SAMPLE_FLOOR`` or more."""
        out: dict[str, Any] = {"fill": round(self.filled / sample, 2)}
        if secret or self.filled < SAMPLE_FLOOR:
            return out
        order = {w: i for i, w in enumerate(PATTERN_WORDS)}
        ranked = sorted(self.words.items(),
                        key=lambda kv: (-kv[1], order.get(kv[0], len(order))))
        out["patterns"] = [{"word": w, "share": round(n / self.filled, 2)}
                           for w, n in ranked[:PATTERNS_MAX]]
        if len(self.values) >= SAMPLE_FLOOR:
            out["distinct"] = len(self.values)
        if len(self.long) >= SAMPLE_FLOOR:
            out["len_min"], out["len_max"] = self.len_min, self.len_max
        return out


# ── The shape of the reads of one run ───────────────────────────────────────


class _Entity:
    def __init__(self, key: str) -> None:
        self.key = key
        self.fields: dict[str, str | None] = {}
        self.sources: dict[str, str] = {}
        #: The raw name of each field key of :attr:`sources`, the other way.
        self.raw: dict[str, str] = {}
        self.first: str | None = None
        self.last: str | None = None
        #: SEM-18: the hashes of the distinct records of the run, and the
        #: counts of each field over them (§10.9). Never written or logged.
        self.seen: set[str] = set()
        self.figures: dict[str, _Figures] = {}
        #: Task 4573: the reads that gave the entity a record, and whether a
        #: record held no ``id``. Never written or logged.
        self.reads: set[int] = set()
        self.unkeyed = False

    @property
    def sample(self) -> int:
        """The count of the distinct records of the entity that the run
        read. It is 0 when two or more reads gave records and a record held
        no ``id``: the run cannot tell one record in two forms (§10.9)."""
        if len(self.reads) > 1 and self.unkeyed:
            return 0
        return len(self.seen)

    def record(self, cells: Iterable[tuple[Any, Any]], read: int) -> None:
        """Count one record of the read *read* for the figures (§10.9 "One
        entity over several reads"). The record is the object from each
        ``str`` name to its value. Its identity is its ``id`` when it holds
        one, else the whole object. A record whose identity the run already
        read adds nothing, so the first form wins. A field reads only the
        raw name that :attr:`sources` keeps for its key."""
        obj = {name: value for name, value in cells if isinstance(name, str)}
        self.reads.add(read)
        ident = _record_id(obj)
        if ident is None:
            self.unkeyed = True
        digest = _digest(obj if ident is None else ["id", ident])
        if digest in self.seen:
            return
        self.seen.add(digest)
        for name, value in obj.items():
            key = self.raw.get(name)
            if key is not None:
                self.figures.setdefault(key, _Figures()).add(value)

    def date(self, value: str) -> None:
        self.first = value if self.first is None else min(self.first, value)
        self.last = value if self.last is None else max(self.last, value)


class _Shape:
    """Keys, types, counts and dates of the results of one run. It keeps no
    value. A key that fails the rule after its normalisation, or that is the
    same as a key already in the entity, is left out and counted."""

    def __init__(self) -> None:
        self.entities: dict[str, _Entity] = {}
        self.dropped: set[tuple[str, str]] = set()
        #: The source keys of the entities that the reads found, in order:
        #: the only words that may fill a required argument.
        self.keys: list[str] = []
        self.fields = 0
        #: The number of the current read: one call of :meth:`add`.
        self.read = 0

    @property
    def left_out(self) -> int:
        return len(self.dropped)

    def _entity(self, raw: str) -> _Entity | None:
        key = normalise_key(raw)
        if key is None or (len(self.entities) >= PART_ITEMS_MAX and key not in self.entities):
            self.dropped.add(("", raw))
            return None
        return self.entities.setdefault(key, _Entity(key))

    def _field(self, ent: _Entity, raw: Any, kind: str | None) -> None:
        name = str(raw)
        key = normalise_key(raw)
        if key is None or ent.sources.get(key, name) != name:
            self.dropped.add((ent.key, name))
            return
        if key not in ent.fields:
            if self.fields >= PART_ITEMS_MAX:
                self.dropped.add((ent.key, name))
                return
            self.fields += 1
            ent.sources[key] = name
            ent.raw[name] = key
            ent.fields[key] = kind
            return
        ent.fields[key] = _merge_type(ent.fields[key], kind)

    def _records(self, ent: _Entity, records: list[Mapping[str, Any]]) -> None:
        for record in records:
            for raw, value in record.items():
                kind = _value_type(value)
                self._field(ent, raw, kind)
                found = _date_of(value)
                if found is not None:
                    ent.date(found)
            ent.record(record.items(), self.read)

    def _table(self, ent: _Entity, columns: list[Any], rows: Any) -> None:
        """A table of named, typed columns and rows. A column name is a key
        and its declared type is a type, so neither is a value."""
        rows = rows if isinstance(rows, list) else []
        names: list[Any] = []
        for col in columns:
            name = col.get("name") if isinstance(col, Mapping) else None
            names.append(name)
            if isinstance(name, str):
                declared = col.get("type")
                if isinstance(declared, str) and _LONG_DIGITS.search(declared):
                    self.dropped.add((ent.key, name))
                    continue
                self._field(ent, name, normalise_type(declared) if declared is not None
                            else None)
        for row in rows:
            cells = list(zip(names, row, strict=False) if isinstance(row, list)
                         else row.items() if isinstance(row, Mapping) else ())
            for name, value in cells:
                found = _date_of(value)
                if isinstance(name, str) and found is not None:
                    ent.date(found)
            if isinstance(row, list | Mapping):
                ent.record(cells, self.read)

    def add(self, tool: str, result: Mapping[str, Any], named: str | None = None) -> None:
        """Add the shape of one cut, cleaned result of *tool*. *named* is the
        key that filled the argument of the call, when one did. Each call
        is one read of §10.9."""
        self.read += 1
        datas: list[Any] = []
        if isinstance(result.get("structured"), Mapping):
            datas.append(result["structured"])
        for item in result.get("content") or []:
            if isinstance(item, Mapping) and item.get("type") == "json":
                datas.append(item.get("data"))
        for data in datas:
            self._data(named or tool, data)

    def _data(self, own: str, data: Any) -> None:
        if isinstance(data, list):
            records = [r for r in data if isinstance(r, Mapping)]
            if records and (ent := self._entity(own)) is not None:
                self._records(ent, records)
            return
        if not isinstance(data, Mapping):
            return
        if isinstance(data.get("columns"), list) and "rows" in data:
            if (ent := self._entity(own)) is not None:
                self._table(ent, data["columns"], data["rows"])
            return
        lists = {k: [r for r in v if isinstance(r, Mapping)] for k, v in data.items()
                 if isinstance(v, list)}
        lists = {k: v for k, v in lists.items() if v}
        if len(lists) <= 1:
            # No list, or one list in a wrapper such as {"data": [...]}: the
            # records are of the tool (or of the key that filled the call).
            # A wrapper word is no entity and never fills an argument.
            if (ent := self._entity(own)) is not None:
                self._records(ent, next(iter(lists.values())) if lists else [data])
            return
        for raw, records in lists.items():
            if (ent := self._entity(raw)) is None:
                continue
            # Only a raw key that passes the key rule AS IT IS may fill an
            # argument, because the call sends the raw key (F1).
            if connection_key_problem(raw) is None and raw not in self.keys:
                self.keys.append(raw)
            self._records(ent, records)

    def body(self) -> dict[str, Any]:
        entities: list[dict[str, Any]] = []
        fields: list[dict[str, Any]] = []
        for ent in self.entities.values():
            item: dict[str, Any] = {"key": ent.key}
            if ent.first is not None and ent.last is not None:
                item["first_date"], item["last_date"] = ent.first, ent.last
            # SEM-18: the figures, only at the record floor (§10.9).
            sample = ent.sample if ent.sample >= SAMPLE_FLOOR else 0
            if sample:
                item["sample"] = sample
            entities.append(item)
            for k, t in ent.fields.items():
                field: dict[str, Any] = {"entity": ent.key, "key": k, "type": t or UNKNOWN}
                if sample:
                    field.update(ent.figures.get(k, _Figures()).items(
                        sample, secret=_names_secret(k)))
                fields.append(field)
        return {"v": 1, "code": {"entities": entities, "fields": fields}, "ai": {}, "admin": {}}

    def reduced(self) -> list[dict[str, Any]]:
        """The entities with the key and type of each field: no count, no date."""
        return sorted(({"key": e.key, "fields": {k: t or UNKNOWN for k, t in e.fields.items()}}
                       for e in self.entities.values()), key=lambda e: e["key"])


# ── The run ─────────────────────────────────────────────────────────────────


class _Stop(Exception):
    def __init__(self, cap: str) -> None:
        super().__init__(cap)
        self.cap = cap


def _result_bytes(result: Mapping[str, Any]) -> int:
    return len(json.dumps(result, ensure_ascii=False, separators=(",", ":"))
               .encode("utf-8", "surrogatepass"))


async def _server_of(org: str, connection_id: Any) -> tuple[str, Any] | None:
    """The server name and the ``connected_by`` of the connection
    *connection_id* of *org*, or None.

    Only a ``connected`` ``mcp:`` org row of ``integrations`` with an HTTP
    transport passes (the cloud MCP path, §10.5 "The origin"). The
    ``connected_by`` is a stored fact, never request input: the decide step
    reads its payer from it (§10.7)."""
    from gateway.db import tenant_session

    try:
        async with tenant_session(org) as db:
            conn = await store.get_by_id(db, org, str(connection_id))
    except ValueError:
        return None
    if (conn is None or not conn.provider.startswith(mcp_registry.PREFIX)
            or conn.owning_app != mcp_registry.OWNING_APP
            or conn.scope_kind != store.SCOPE_ORG
            or conn.status != store.STATUS_CONNECTED):
        return None
    transport = (conn.provider_meta or {}).get("transport")
    if transport not in mcp_registry._HTTP_TRANSPORTS:
        return None
    name = conn.provider[len(mcp_registry.PREFIX):]
    if not mcp_registry.NAME_RE.match(name):
        return None
    return name, getattr(conn, "connected_by", None)


def _may_call(run: mcp_tools.OrgReadRun, tool: Mapping[str, Any],
              hints: Mapping[str, bool] | None, cls: str) -> bool:
    """The approval, the class and the two hints of §4.2. The run checks the
    approval and the class again before the call (``_class_a_item``)."""
    hints = hints or {}
    return (not mcp_actions.tool_changed(run.approved, run.meta.name, tool)
            and cls == "A"
            and hints.get("destructiveHint") is not True
            and hints.get("idempotentHint") is not False)


#: The refusals of one call that mean the server is not the server of the
#: list: the run stops and writes nothing (F5). The entry checks the identity
#: only at the list read, so today no call raises them. This is the reaction
#: for when one does (``semantic_model.md`` §10.5 "The plan and the caps").
_CHANGED = frozenset({mcp_tools.LIVE_CHANGED, mcp_tools.LIVE_NO_SERVER})


class _Reads:
    """The calls of one run, under the caps.

    The plan of the run is cut to :data:`MAX_CALLS` before the calls, so the
    call cap never stops a run. :meth:`one` still refuses a 21st call (a hard
    guard). A result over :data:`RESULT_BYTES_MAX`, or over the byte budget
    of the client, skips that tool only. The time cap, a cache that cannot
    count, a full org window and a call that raises a change stop the run."""

    def __init__(self, run: mcp_tools.OrgReadRun, start: float) -> None:
        self.run = run
        self.start = start
        self.calls = 0
        #: Planned calls that the cut removed, and results that were too big.
        self.skipped = 0
        self.shape = _Shape()

    @property
    def left_out(self) -> int:
        return self.shape.left_out + self.skipped

    def cut(self, plan: list[Any]) -> list[Any]:
        """*plan* cut to the calls that are left, the rest counted."""
        room = max(0, MAX_CALLS - self.calls)
        self.skipped += max(0, len(plan) - room)
        return plan[:room]

    async def one(self, tool: str, args: dict[str, Any], named: str | None) -> None:
        if self.calls >= MAX_CALLS:
            raise _Stop("calls")
        spent = _clock() - self.start
        if spent >= RUN_S:
            raise _Stop("time")
        self.calls += 1
        try:
            result, _cut = await self.run.call(tool, args, timeout_s=RUN_S - spent)
        except mcp_tools.LiveLimited:
            raise _Stop("limited") from None
        except mcp_tools.ListFailed as failed:
            if failed.reason == mcp_tools.REASON_CACHE:
                # The org window cannot count, so no step may go on.
                raise _Stop("cache") from None
            if _clock() - self.start > RUN_S:
                raise _Stop("time") from None
            if failed.reason == mcp_tools.REASON_TOO_LARGE:
                self.skipped += 1
            return
        except mcp_tools.LiveRefused as no:
            if no.reason in _CHANGED:
                raise _Stop("changed") from None
            # A refused tool gives no shape. The run goes on.
            if _clock() - self.start > RUN_S:
                raise _Stop("time") from None
            return
        if _clock() - self.start > RUN_S:
            raise _Stop("time")
        if _result_bytes(result) > RESULT_BYTES_MAX:
            # Too big to shape: this tool gives no shape, and the run goes on.
            self.skipped += 1
            return
        self.shape.add(tool, result, named)


async def _run(run: mcp_tools.OrgReadRun) -> Profile | tuple[dict[str, Any], str, _Reads]:
    """Steps 1 and 2 under the slot of the run. It gives a final
    :class:`Profile`, or the body, the hash and the reads to write after the
    slot is free."""
    meta = run.meta
    if meta.always_confirm is not False:
        return Profile("refused:always_confirm")
    # A second guard: ``mcp_tools.org_read_run`` already refuses a server that
    # is not HTTP (rule c, task 5195), so this branch does not run today.
    if meta.transport not in mcp_registry._HTTP_TRANSPORTS:
        return Profile("refused:transport")
    if not any(server == meta.name for server, _tool in run.approved):
        # A new connect profiles nothing until an admin approves a tool.
        return Profile("refused:no_approval")
    start = _clock()
    listed, schemas = await run.tool_list()
    tools: list[dict[str, Any]] = []
    plain: list[str] = []
    keyed: list[tuple[str, str]] = []
    for tool in sorted(listed.tools, key=lambda t: t["name"]):
        name = tool["name"]
        hints = mcp_actions.tool_hints(tool.get("annotations"))
        cls = mcp_actions.mcp_tool_class(hints, always_confirm=meta.always_confirm)
        required = reduce_schema(schemas[name]) if name in schemas else None
        tools.append({"name": name, "class": cls, "required": required})
        if required is None or not _may_call(run, tool, hints, cls):
            continue
        if not required:
            plain.append(name)
        elif len(required) == 1 and next(iter(required.values())) == "string":
            keyed.append((name, next(iter(required))))
    reads = _Reads(run, start)
    try:
        # The plan, in one fixed order: the reads with no argument by tool
        # name, then the keyed reads by tool name and key. Each part is cut
        # to the calls that are left, so the hash of a run does not depend
        # on where a cap would fall.
        for name in reads.cut(plain):
            await reads.one(name, {}, None)
        found = sorted(reads.shape.keys)
        for name, arg, key in reads.cut([(n, a, k) for n, a in keyed for k in found]):
            await reads.one(name, {arg: key}, key)
    except _Stop as stop:
        _log.info("connections.profiler.stopped", cap=stop.cap, calls=reads.calls)
        return Profile(f"stopped:{stop.cap}", calls=reads.calls, left_out=reads.left_out)
    if not reads.shape.entities:
        return Profile(EMPTY, calls=reads.calls, left_out=reads.left_out)
    body = reads.shape.body()
    digest = shape_hash({"tools": tools, "entities": reads.shape.reduced()})
    return body, digest, reads


#: The ``made_by`` of a row of the same hash that an admin's "Read it again"
#: never asks again (§10.10 D7). SEM-21 owns the carry-over of ``admin``.
_ADMIN = "admin"

#: The closed words of an ``ai`` field item (§10.10 D5).
_FIELD_WORDS: tuple[str, ...] = ("meaning", "unit", "tax")

#: The reason of the decide step when its ai items would make the body
#: fail ``shape_only`` or the size cap: the run saves the code draft.
AI_DROPPED = "ai_dropped"


def _fits(body: Mapping[str, Any]) -> bool:
    """True when the writer would take *body*: it passes ``shape_only`` and
    it is within ``semantic_model.BODY_BYTES_MAX`` (SEM-13b, §10.7)."""
    return (shape_only(body) is None
            and semantic_model.body_bytes(body) <= semantic_model.BODY_BYTES_MAX)


#: The causes of the event ``connections.profiler.figures_dropped``: the
#: check that refused the body with its figures (§10.9).
CAUSE_SHAPE = "shape"
CAUSE_SIZE = "size"


def _cause(body: Mapping[str, Any]) -> str:
    """``shape`` when ``shape_only`` refuses *body*, else ``size``."""
    return CAUSE_SHAPE if shape_only(body) is not None else CAUSE_SIZE


def _without_figures(body: dict[str, Any]) -> dict[str, Any]:
    """*body* with each key of ``catalogue.FIGURE_KEYS`` dropped from the
    entity and field items of its ``code`` section (§10.9). The other
    sections stay as they are."""
    code = body.get("code")
    if not isinstance(code, Mapping):
        return body
    plain: dict[str, Any] = dict(code)
    for part in ("entities", "fields"):
        items = code.get(part)
        if isinstance(items, list):
            plain[part] = [{k: v for k, v in i.items() if k not in FIGURE_KEYS}
                           if isinstance(i, Mapping) else i for i in items]
    return {**body, "code": plain}


def _figure_count(body: Mapping[str, Any]) -> int:
    """The count of the field items of the ``code`` section of *body* that
    hold a key of ``catalogue.FIGURE_KEYS``."""
    return sum(1 for f in _items(body.get("code"), "fields") if FIGURE_KEYS & set(f))


def _items(section: Any, part: str) -> list[Mapping[str, Any]]:
    """The items of *part* of *section* that are objects. Anything else is
    no item."""
    items = section.get(part) if isinstance(section, Mapping) else None
    return [i for i in items if isinstance(i, Mapping)] if isinstance(items, list) else []


def _code_ids(body: Mapping[str, Any]) -> set[tuple[Any, ...]]:
    """The identity of each item of the ``code`` section of *body*: an
    entity by its key, a field by its entity and key, a join by its keys.
    No figure is part of it (SEM-16a)."""
    code = body.get("code")
    found: set[tuple[Any, ...]] = set()
    found.update(("entities", e.get("key")) for e in _items(code, "entities"))
    found.update(("fields", f.get("entity"), f.get("key")) for f in _items(code, "fields"))
    found.update(("joins", j.get("module"), j.get("field"), j.get("target"),
                  j.get("target_field")) for j in _items(code, "joins"))
    return found


def _entity_keys(body: Mapping[str, Any]) -> list[Any]:
    """The key of each entity of the ``code`` section of *body*, in order."""
    return [e.get("key") for e in _items(body.get("code"), "entities")]


def _field_shape(body: Mapping[str, Any], entity: Any) -> dict[Any, Any] | None:
    """The field key:type pairs of *entity* in the ``code`` section of
    *body*, as a mapping, or None when the section does not list the entity
    (§10.10 D2). Each field counts, not only the fields of the decide step."""
    code = body.get("code")
    if entity not in _entity_keys(body):
        return None
    return {f.get("key"): f.get("type") for f in _items(code, "fields")
            if f.get("entity") == entity}


def _has_ai(body: Mapping[str, Any], entity: Any) -> bool:
    """True when the ``ai`` section of *body* holds an item of *entity*: an
    entity item with its key, or a field item with its entity (§10.10 D1)."""
    ai = body.get("ai")
    return (any(e.get("key") == entity for e in _items(ai, "entities"))
            or any(f.get("entity") == entity for f in _items(ai, "fields")))


def _copy(body: Mapping[str, Any], entity: str) -> tuple[list[dict[str, Any]],
                                                         list[dict[str, Any]]]:
    """The ``ai`` items of *entity* in *body*, made again from their closed
    words only (§10.10 D5). ``catalogue.ai_description`` builds each text
    again, so a stored text never reaches the new draft. An item with a word
    outside its closed set, and a field item with no word, are dropped."""
    ai = body.get("ai")
    entities: list[dict[str, Any]] = []
    for item in _items(ai, "entities"):
        purpose = item.get("purpose")
        if item.get("key") != entity or not isinstance(purpose, str):
            continue
        closed: dict[str, Any] = {"key": entity, "purpose": purpose}
        text = ai_description("entities", closed)
        if text is not None:
            entities.append({**closed, "text": text})
    fields: list[dict[str, Any]] = []
    for item in _items(ai, "fields"):
        key = item.get("key")
        if item.get("entity") != entity or not isinstance(key, str):
            continue
        words = {w: item[w] for w in _FIELD_WORDS if w in item}
        if not words or not all(isinstance(v, str) for v in words.values()):
            continue
        closed = {"entity": entity, "key": key, **words}
        text = ai_description("fields", closed)
        if text is not None:
            fields.append({**closed, "text": text})
    return entities, fields


def _reuse(body: Mapping[str, Any], base: Any, *, ask_kept: bool, restore: bool = False,
           ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    """The copied ``ai`` items of each entity of *body*, and the entities
    that ask nothing (§10.10 "The reuse").

    *base* is the body of the base row, or None. An entity with the same
    field key:type pairs in *base* and an ``ai`` item there copies its
    items and asks nothing. An entity with the same shape and no ``ai``
    item asks only when *ask_kept* is true. So does an entity whose copy
    gives no item (a closed word left the catalogue). A new or changed
    entity asks. An entity copies or asks, never both.

    SEM-16a (§10.13): a *restore* copies the ``ai`` items of an entity even
    when its field shape differs from *base*, because the admin rejected a
    part of it. A field item copies only when its ``code`` field is in
    *body*. A copied entity asks nothing."""
    base = base if isinstance(base, Mapping) else {}
    entities: list[dict[str, Any]] = []
    fields: list[dict[str, Any]] = []
    skip: set[str] = set()
    for entity in _entity_keys(body):
        if not isinstance(entity, str):
            continue
        shape = _field_shape(base, entity)
        if not restore and (shape is None or shape != _field_shape(body, entity)):
            continue
        more_entities, more_fields = (_copy(base, entity) if _has_ai(base, entity)
                                      else ([], []))
        if restore:
            known = _field_shape(body, entity) or {}
            more_fields = [f for f in more_fields if f.get("key") in known]
        if more_entities or more_fields:
            entities.extend(more_entities)
            fields.extend(more_fields)
            skip.add(entity)
        elif not ask_kept:
            # No item, or a copy that gave no item because a closed word left
            # the catalogue: the entity asks only under the rule of again.
            skip.add(entity)
    return entities, fields, skip


def _ai_of(body: Mapping[str, Any], entities: list[dict[str, Any]],
           fields: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The ``ai`` section of *entities* and *fields*, in the order of the
    entities of the ``code`` section. A part with no item is left out."""
    order = {k: i for i, k in enumerate(_entity_keys(body))}
    out: dict[str, list[dict[str, Any]]] = {}
    if entities:
        out["entities"] = sorted(entities, key=lambda e: order.get(e.get("key"), len(order)))
    if fields:
        out["fields"] = sorted(fields, key=lambda f: order.get(f.get("entity"), len(order)))
    return out


async def _base_of(org: str, connection_id: Any, body: Mapping[str, Any], digest: str,
                   done: dict[str, Any], *, again: bool, ask_kept: bool,
                   ) -> Profile | tuple[Any, Any, bool, bool]:
    """The compare of step 3 in one short session: the row of the same hash,
    the base row, whether the run may ask, and whether it restores. A
    :class:`Profile` ends the run :data:`SAME` with no row.

    A saved row of the shape asks nothing and spends nothing. A row made by
    ``admin`` never asks again (§10.10 "The compare", D7). SEM-16a (§10.13):
    the admin's press also reads that body. It restores a ``code`` item that
    the source still shows and the row lacks, such as an item that the admin
    rejected. The restore alone asks nothing new."""
    from gateway.db import tenant_session

    asks = True
    async with tenant_session(org) as db:
        same = await semantic_model.read_shape(db, connection_id, digest)
        if same is not None:
            done["base"] = same.state
            asks = ask_kept and same.made_by != _ADMIN
            if not asks and not again:
                return Profile(SAME, **done)
        # The base row: the row of the same hash, else the highest version.
        base = await semantic_model.read_model_row(
            db, connection_id, None if same is None else same.version)
        if same is not None and base is None:
            # The row went between the two reads. Fail closed: no request.
            return Profile(SAME, **done)
    restore = (again and same is not None and base is not None
               and bool(_code_ids(body) - _code_ids(base.body)))
    if same is not None and not asks and not restore:
        return Profile(SAME, **done)
    return same, base, asks, restore


async def _write(org: str, connection_id: Any, body: dict[str, Any], digest: str,
                 reads: _Reads, connected_by: Any = None, *, again: bool = False) -> Profile:
    """Steps 3 and 4: no draft when a saved row has the same hash, except
    under the rule of *again*. Else the reuse, the decide step for the
    entities that ask, then one draft through ``semantic_model.save_draft``.

    Two short sessions, and the decide step between them with no session
    open (R5, §10.7 decision 9, §10.10 D6). The first reads ``read_shape``,
    then the body of the base row with ``read_model_row``. The second saves
    the draft. The decide step runs only when an entity asks (§10.10 D4) and
    the code body passes the local checks (``shape_only`` and the size cap).
    When the items would make the body fail, the run keeps the copied items
    only, and then no item (§10.10 D8).

    SEM-18 (§10.9 "The size of the body"): the run drops the sample figures
    first, then the new ``ai`` items, then the copied items. When no ``ai``
    item fits, it saves the code body of step 1 with its figures."""
    from gateway.db import tenant_session

    done: dict[str, Any] = {"calls": reads.calls, "left_out": reads.left_out,
                            "shape_hash": digest}
    # Only an admin's press, in the mode ``on``, asks about an entity that
    # kept its shape and has no ``ai`` item. The mode read binds the tenant
    # and opens no session.
    ask_kept = again and profiler_decide.mode_of(org) == "on"
    found = await _base_of(org, connection_id, body, digest, done, again=again,
                           ask_kept=ask_kept)
    if isinstance(found, Profile):
        return found
    same, base, asks, restore = found
    copied_entities, copied_fields, skip = _reuse(
        body, None if base is None else base.body, ask_kept=ask_kept,
        restore=restore)
    if same is not None and not asks:
        skip = set(_entity_keys(body))
    # SEM-18 step 1: a code body that fails with its figures and passes
    # without them goes on without them. The figures never decide whether
    # the decide step runs.
    had = _figure_count(body)
    plain = _without_figures(body)
    figures = computed = plain != body
    dropped: str | None = None
    if figures and not _fits(body) and _fits(plain):
        dropped, body, figures = _cause(body), plain, False
    fresh: dict[str, Any] = {}
    if _fits(body):
        # The decide spends credits, so it runs only for a code body that
        # the writer can save (§10.7 decision 9), and only when an entity
        # asks (§10.10 D4). A code body that fails a local check asks
        # nothing, and the writer refuses it below.
        if any(key not in skip for key in _entity_keys(body)):
            decided = await profiler_decide.decide(org, connected_by, body, skip=skip)
            fresh = decided.ai
            done.update(questions=decided.questions, requests=decided.requests,
                        decide=decided.reason)
        full = {**body, "ai": _ai_of(
            body, [*copied_entities, *fresh.get("entities", [])],
            [*copied_fields, *fresh.get("fields", [])])}
        if not _fits(full) and figures and _fits({**plain, "ai": full["ai"]}):
            # SEM-18 step 3: the figures go first, and the ai items stay.
            dropped, full = _cause(full), {**plain, "ai": full["ai"]}
        elif not _fits(full):
            # The items would make the body fail (§10.10 D8). Keep the copied
            # items only, else no item, so the requests that went out still
            # leave a draft. No new item is left. SEM-18 step 4: the body
            # with the copied items holds no figure. The code body of step
            # 1 with no ai item keeps its figures.
            _log.info("connections.profiler.ai_dropped", requests=done.get("requests", 0))
            fresh = {}
            if figures:
                dropped = _cause(full)
            full = {**plain, "ai": _ai_of(body, copied_entities, copied_fields)}
            if not _fits(full):
                full = {**body, "ai": {}}
            if "decide" in done:
                done["decide"] = AI_DROPPED
        body = full
    if same is not None and not fresh and not restore:
        # An ask again that got no new ai item writes no row. A copied item
        # is never new (§10.10 D3). A restore writes its row (SEM-16a).
        return Profile(SAME, **done)
    try:
        async with tenant_session(org) as db:
            version = await semantic_model.save_draft(db, connection_id, body, digest,
                                                      untrusted_origin=False)
    except semantic_model.ModelRefused as no:
        return Profile(f"refused:model:{no.code}", **done)
    saved = _figure_count(body)
    if computed and dropped is not None and _without_figures(body) == body:
        # The event holds a closed cause and one count, never a figure.
        _log.info("connections.profiler.figures_dropped", cause=dropped, fields=had)
    return Profile(SAVED, version=version, figures=saved, **done)


async def profile(org: str, connection_id: Any, *, lister: mcp_tools.Lister | None = None,
                  caller: mcp_tools.Caller | None = None, again: bool = False) -> Profile:
    """Profile the MCP connection *connection_id* of *org*, and write a draft
    of its model (§4.2 steps 1, 2 and 4, §10.5).

    *org* comes from the caller's job, never from request input (R5).
    *lister* and *caller* replace the network in a test. The order:

    1. ``connection_model_allowed(org)``, else :data:`OFF`: no list, no
       call and no write.
    2. The row: a ``connected`` ``mcp:`` org row with an HTTP transport,
       else ``refused:connection``.
    3. The no-member entry (``mcp_tools.org_read_run``): a connected server
       of *org* whose ``agent_scope`` holds ``*``, and a read of the
       approvals that did not fail. A server with ``always_confirm``, or
       with no approved tool, gets no profile.
    4. One live list, then the shape reads under the caps.
    5. With the slot free, the draft, unless a saved row has the same
       ``shape_hash`` (SEM-13e-1). Before the draft, the decide step of
       SEM-13b (``profiler_decide.decide``), with no session open.

    *again* is true only for the admin's "Read it again" (§10.10). It asks
    again about a shape with a saved row only in the mode ``on``, and only
    when that row is not made by ``admin``. Then each entity with no ``ai``
    item asks, and each entity with an ``ai`` item keeps it."""
    if not semantic_model.connection_model_allowed(org):
        return Profile(OFF)
    found = await _server_of(org, connection_id)
    if found is None:
        return Profile("refused:connection")
    server, connected_by = found
    try:
        async with mcp_tools.org_read_run(org, server, lister=lister, caller=caller) as run:
            done = await _run(run)
    except mcp_tools.LiveRefused as no:
        return Profile(f"refused:{no.reason}")
    except mcp_tools.LiveLimited:
        return Profile("stopped:limited")
    except mcp_tools.ListFailed as failed:
        return Profile(f"failed:{failed.reason}")
    if isinstance(done, Profile):
        return done
    # The block above freed the slot of the run, so the write holds none.
    return await _write(org, connection_id, *done, connected_by, again=again)
