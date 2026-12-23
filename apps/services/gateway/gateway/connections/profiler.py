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
3. **Decide (SEM-13b), then map (SEM-20b).** Only when no saved row has the shape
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

   **The map (SEM-20b, §10.13.8).** After the decide step, the map step of
   ``connections/profiler_types.py`` asks which type of the closed list fits
   each entity that asks. It reuses an ``ai.types`` item by the same rule,
   when the item has the pack of the run and a type still in the list.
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

**The origin.** It profiles an ``mcp:`` org row of the registry whose
transport is ``http-sse`` or ``http`` (the cloud MCP path). SEM-18b-1
(§10.15) adds an ``api:`` org row, in ``connections/profiler_api.py``: its
draft comes from the template alone, with no request out. It refuses each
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
import hmac
import json
import math
import re
import secrets
import time
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from acb_common import get_logger

from gateway.connections import mcp as mcp_registry
from gateway.connections import mcp_tools, profiler_decide, profiler_types, semantic_model, store
from gateway.crm_sync.catalogue import (
    _SECRET_WORDS,
    FIGURE_KEYS,
    JOIN_PAIRS_MAX,
    JOIN_SHARE,
    JOIN_SUFFIXES,
    JOIN_VERDICTS,
    KIND_JOIN,
    LENGTH_WORDS,
    PART_ITEMS_MAX,
    PATTERN_WORDS,
    PATTERNS_MAX,
    SAMPLE_FLOOR,
    UNMAPPED,
    _join_four,
    ai_description,
    connection_key_problem,
    has_money_mark,
    map_gaps,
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
    "key_value",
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
    that hold a sample figure. It is 0 when the run saves no row.

    SEM-19: ``joins`` is the count of the ``code`` join items of the saved
    body. It is 0 when the run saves no row, and after a drop of the
    figures (§10.12.5).

    SEM-20b (§10.13.4): ``map`` is the reason that the map step ended
    (``profiler_types.Mapped``), or None when it did not run. ``mapped`` and
    ``unmapped`` count the ``ai.types`` items of the saved body with a type
    id and with ``unmapped``. ``map_requests`` counts the map requests that
    went out, and ``map_left`` the entities over the cap. Each is 0 or None
    when the run saves no row."""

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
    joins: int = 0
    map: str | None = None
    mapped: int = 0
    unmapped: int = 0
    map_requests: int = 0
    map_left: int = 0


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

    def top(self) -> list[tuple[str, int]]:
        """The first :data:`catalogue.PATTERNS_MAX` pattern words and their
        counts, the most common first, then in the order of the words."""
        order = {w: i for i, w in enumerate(PATTERN_WORDS)}
        ranked = sorted(self.words.items(),
                        key=lambda kv: (-kv[1], order.get(kv[0], len(order))))
        return ranked[:PATTERNS_MAX]

    def items(self, sample: int, *, secret: bool) -> dict[str, Any]:
        """The figure keys of the field, under the floor rules of §10.9.
        *sample* is the count of the distinct records of its entity, at
        ``catalogue.SAMPLE_FLOOR`` or more."""
        out: dict[str, Any] = {"fill": round(self.filled / sample, 2)}
        if secret or self.filled < SAMPLE_FLOOR:
            return out
        out["patterns"] = [{"word": w, "share": round(n / self.filled, 2)}
                           for w, n in self.top()]
        if len(self.values) >= SAMPLE_FLOOR:
            out["distinct"] = len(self.values)
        if len(self.long) >= SAMPLE_FLOOR:
            out["len_min"], out["len_max"] = self.len_min, self.len_max
        return out


# ── The joins that the sample confirms (SEM-19, §10.12) ─────────────────────

#: The leading words that a stem of an entity drops, one at most.
_STEM_HEADS: tuple[str, ...] = ("list_", "get_", "all_", "search_")
#: The shortest stem of an entity.
_STEM_MIN = 3
#: The final types of a field that can be a side of a join (§10.12.1).
_JOIN_TYPES = frozenset({"string", "integer", "number", UNKNOWN})
#: The largest number with no fraction that compares as an integer.
_EXACT_MAX = 2 ** 53
#: The verdicts of a pair. The run drops a ``refuted`` pair, and the draft
#: holds the two words of ``catalogue.JOIN_VERDICTS`` only.
_CONFIRMED, _QUESTION = JOIN_VERDICTS
_REFUTED = "refuted"


def key_value(value: Any) -> str | None:
    """The text of a key value (§10.12.3), or None for no key value.

    A JSON integer gives its decimal text. A number with no fraction under
    2^53 gives the text of the integer, so ``42.0`` gives ``42``. A text
    gives its NFKC form after ``str.strip()``, then ``str.casefold()``, and
    zeros at the head stay. An empty text, a boolean, a list, an object, a
    number with a fraction and a null give None. The text lives in memory
    for one run only."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer() and abs(value) < _EXACT_MAX:
            return str(int(value))
        return None
    if isinstance(value, str):
        text = value.strip()
        return unicodedata.normalize("NFKC", text).casefold() if text else None
    return None


def _name_form(key: str) -> str:
    """The name form of a key: its lower case, with each ``_`` removed."""
    return key.lower().replace("_", "")


def _may_join(key: str) -> bool:
    """True when the field *key* can be a side of a join: its name form ends
    in a word of ``catalogue.JOIN_SUFFIXES``, and it names no secret."""
    return _name_form(key).endswith(JOIN_SUFFIXES) and not _names_secret(key)


def _stems(entity: str) -> frozenset[str]:
    """The stems of an entity key (§10.12.1): the key with one leading
    ``list_``, ``get_``, ``all_`` or ``search_`` dropped, as a name form,
    and that form with a final ``s`` or ``es`` removed. A final ``ies`` also
    gives a stem that ends in ``y``. A stem under 3 letters is no stem."""
    low = entity.lower()
    head = next((h for h in _STEM_HEADS if low.startswith(h)), "")
    form = _name_form(entity[len(head):])
    stems = {form}
    if form.endswith("s"):
        stems.add(form[:-1])
    if form.endswith("es"):
        stems.add(form[:-2])
    if form.endswith("ies"):
        stems.add(form[:-3] + "y")
    return frozenset(stem for stem in stems if len(stem) >= _STEM_MIN)


#: A side of a join: an entity key and a field key.
_Side = tuple[str, str]
#: A proposed pair: the child entity and field, then the parent entity and
#: field. Its sort order is the order of ``module``, ``field``, ``target``
#: and ``target_field``.
_Pair = tuple[str, str, str, str]


def _signal_a(sides: Mapping[_Side, str]) -> set[_Pair]:
    """The pairs of signal A: the form of C is a stem of E2 and then a
    suffix, and the form of P is that suffix or the form of C."""
    by_stem: dict[str, set[str]] = {}
    for entity in {e for e, _f in sides}:
        for stem in _stems(entity):
            by_stem.setdefault(stem, set()).add(entity)
    by_entity: dict[str, list[tuple[str, str]]] = {}
    for (entity, field), form in sides.items():
        by_entity.setdefault(entity, []).append((field, form))
    pairs: set[_Pair] = set()
    for (e1, c), form in sides.items():
        for suffix in JOIN_SUFFIXES:
            if not form.endswith(suffix):
                continue
            for e2 in by_stem.get(form[:-len(suffix)], ()):
                if e2 == e1:
                    continue
                pairs.update((e1, c, e2, p) for p, other in by_entity[e2]
                             if other in (suffix, form))
    return pairs


def _proposals(sides: Mapping[_Side, str]) -> list[tuple[_Pair, bool]]:
    """The pairs that one run tests, each with True for signal A, under the
    cap (§10.12.1). Signal A comes first, then signal B, each group in its
    sort order. Signal B keeps one direction of each pair: the one whose
    parent entity sorts first. A pair of both signals counts once, as
    signal A. Two siblings of one parent of signal A make no pair."""
    a = _signal_a(sides)
    parents: dict[_Side, set[str]] = {}
    for e1, c, e2, _p in a:
        parents.setdefault((e1, c), set()).add(e2)
    by_form: dict[str, list[_Side]] = {}
    for side, form in sides.items():
        if any(form.endswith(s) and len(form) > len(s) for s in JOIN_SUFFIXES):
            by_form.setdefault(form, []).append(side)
    b: set[_Pair] = set()
    for group in by_form.values():
        for i, x in enumerate(group):
            for y in group[i + 1:]:
                if x[0] == y[0]:
                    continue
                xy, yx = (*x, *y), (*y, *x)
                # The kept direction: the parent is the first entity key.
                kept = yx if x[0] < y[0] else xy
                if xy in a and yx in a:
                    # Each field names the other entity: one direction, and
                    # it is a question.
                    a.difference_update((xy, yx))
                elif xy in a or yx in a or parents.get(x, set()) & parents.get(y, set()):
                    # The pair of signal A counts once, or the two are
                    # siblings of one parent.
                    continue
                b.add(kept)
    ordered = [(pair, True) for pair in sorted(a)] + [(pair, False) for pair in sorted(b)]
    return ordered[:JOIN_PAIRS_MAX]


# ── The shape of the reads of one run ───────────────────────────────────────


class _Entity:
    def __init__(self, key: str, run_key: bytes | None) -> None:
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
        #: SEM-19 (§10.12.3): the run key, the keyed hash of each key value
        #: of each field that can join, and the count of those key values
        #: over the distinct records (``n``). Never written or logged.
        self.run_key = run_key
        self.keyed: dict[str, set[bytes]] = {}
        self.keyed_count: dict[str, int] = {}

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
                self._key(key, value)

    def _key(self, key: str, value: Any) -> None:
        """Keep the keyed hash of the key value of *value* for the field
        *key*, when the field can join (§10.12.3). The type of the field is
        final only after all reads, so ``_Shape.body`` filters by it."""
        if self.run_key is None or not _may_join(key):
            return
        text = key_value(value)
        if text is None:
            return
        mac = hmac.new(self.run_key, text.encode("utf-8", "surrogatepass"), "sha256")
        self.keyed.setdefault(key, set()).add(mac.digest())
        self.keyed_count[key] = self.keyed_count.get(key, 0) + 1

    def words(self, key: str) -> set[str] | None:
        """The pattern words that the field *key* writes, or None when it
        writes no ``patterns`` (§10.9): under the floor of the entity or of
        the field."""
        fig = self.figures.get(key)
        if fig is None or self.sample < SAMPLE_FLOOR or fig.filled < SAMPLE_FLOOR:
            return None
        return {word for word, _n in fig.top()}

    def forget(self) -> None:
        """Empty each set of keyed hashes, and drop the run key."""
        for one in self.keyed.values():
            one.clear()
        self.keyed.clear()
        self.keyed_count.clear()
        self.run_key = None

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
        #: SEM-19: a new key for each run, never written, logged or
        #: returned. :meth:`body` sets it to None (§10.12.3).
        self.run_key: bytes | None = secrets.token_bytes(32)

    @property
    def left_out(self) -> int:
        return len(self.dropped)

    def _entity(self, raw: str) -> _Entity | None:
        key = normalise_key(raw)
        if key is None or (len(self.entities) >= PART_ITEMS_MAX and key not in self.entities):
            self.dropped.add(("", raw))
            return None
        return self.entities.setdefault(key, _Entity(key, self.run_key))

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
        code: dict[str, Any] = {"entities": entities, "fields": fields}
        # SEM-19: the joins that the sample tests, then no key hash is left,
        # also when ``_joins`` raises.
        try:
            joins = self._joins()
        finally:
            self.forget()
        if joins:
            code["joins"] = joins
        return {"v": 1, "code": code, "ai": {}, "admin": {}}

    def forget(self) -> None:
        """Empty each set of keyed hashes, and drop the run key (§10.12.3)."""
        for ent in self.entities.values():
            ent.forget()
        self.run_key = None

    def _joins(self) -> list[dict[str, Any]]:
        """The ``code`` join items of the run (§10.12). Each side has a
        final type that can join. A ``refuted`` pair gives no item."""
        sides = {(ent.key, k): _name_form(k) for ent in self.entities.values()
                 for k, t in ent.fields.items()
                 if (t or UNKNOWN) in _JOIN_TYPES and _may_join(k)}
        items: list[dict[str, Any]] = []
        for (e1, c, e2, p), signal_a in _proposals(sides):
            item = _join_item(self.entities[e1], c, self.entities[e2], p, signal_a=signal_a)
            if item is not None:
                items.append(item)
        return items

    def reduced(self) -> list[dict[str, Any]]:
        """The entities with the key and type of each field: no count, no date."""
        return sorted(({"key": e.key, "fields": {k: t or UNKNOWN for k, t in e.fields.items()}}
                       for e in self.entities.values()), key=lambda e: e["key"])


def _join_item(child: _Entity, c: str, parent: _Entity, p: str, *,
               signal_a: bool) -> dict[str, Any] | None:
    """The ``code`` join item of one pair, or None when the sample refutes
    it (§10.12.2). The first rule that applies gives the verdict:

    1. ``n`` is more than ``p``: a repeat in the parent. Refuted.
    2. Both fields write ``patterns``, their words share no word, and ``m``
       is 0. Refuted.
    3. ``k`` or ``p`` is under the floor: a question with no figure.
    4. A pair of signal A with ``m`` at the floor and ``m / k`` at
       ``catalogue.JOIN_SHARE`` or more: confirmed.
    5. Each other case, ``m`` of 0 included: a question.

    A side whose record count is unknown (``sample`` 0, task 4573) gives a
    question with no figure before rule 1, because a record in two forms
    looks like a repeat.

    The item holds the share ``matched`` and the count ``checked`` only,
    never a value or a hash."""
    child_set = child.keyed.get(c, set())
    parent_set = parent.keyed.get(p, set())
    k, distinct = len(child_set), len(parent_set)
    m = len(child_set & parent_set)
    item: dict[str, Any] = {"kind": KIND_JOIN, "module": child.key, "field": c,
                            "target": parent.key, "target_field": p}
    if child.sample == 0 or parent.sample == 0:
        # The run cannot count the records of a side (task 4573), so a
        # record in two forms can look like a repeat. No refute rests on it.
        return {**item, "verdict": _QUESTION}
    if parent.keyed_count.get(p, 0) > distinct:
        return None
    words_c, words_p = child.words(c), parent.words(p)
    if words_c is not None and words_p is not None and not words_c & words_p and m == 0:
        return None
    if k < SAMPLE_FLOOR or distinct < SAMPLE_FLOOR:
        return {**item, "verdict": _QUESTION}
    share = m / k
    verdict = _CONFIRMED if signal_a and m >= SAMPLE_FLOOR and share >= JOIN_SHARE else _QUESTION
    return {**item, "verdict": verdict, "matched": round(share, 2), "checked": k}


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
    # SEM-19 (§10.12.3): each exit of the reads and of the body empties the
    # key hashes and drops the run key: a stop, an empty run, an error and a
    # cancel.
    try:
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
    finally:
        reads.shape.forget()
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
    entity and field items of its ``code`` section (§10.9), and with no
    ``joins`` part in that section (SEM-19, §10.12.5). A confirmed join
    with no figure would fail ``shape_only``, so the whole part goes. The
    other sections stay as they are."""
    code = body.get("code")
    if not isinstance(code, Mapping):
        return body
    plain: dict[str, Any] = {k: v for k, v in code.items() if k != "joins"}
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
    """The identity of each entity and field of the ``code`` section of
    *body*: an entity by its key, a field by its entity and key. No figure
    is part of it (SEM-16a). A join is not, because a restore never brings
    back a join (:func:`_restore_joins`)."""
    code = body.get("code")
    found: set[tuple[Any, ...]] = set()
    found.update(("entities", e.get("key")) for e in _items(code, "entities"))
    found.update(("fields", f.get("entity"), f.get("key")) for f in _items(code, "fields"))
    return found


def _restore_joins(body: dict[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    """*body* with only the ``code`` joins that *base* holds, by the four
    keys (SEM-16a, §10.14). The admin's "No" removed a join, and the reject
    of an entity or a field removed the joins that name it. A restore brings
    back neither. A join of *base* keeps the verdict and the figures of
    this run."""
    code = body.get("code")
    joins = _items(code, "joins")
    if not joins:
        return body
    known = {_join_four(j) for j in _items(base.get("code"), "joins")}
    kept = [j for j in joins if _join_four(j) in known]
    plain = {k: v for k, v in code.items() if k != "joins"}
    return {**body, "code": {**plain, "joins": kept} if kept else plain}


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

    SEM-16a (§10.14): a *restore* copies the ``ai`` items of an entity even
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


def _reuse_types(body: Mapping[str, Any], base: Any, types: profiler_types.TypeList | None,
                 *, ask_kept: bool, restore: bool = False,
                 ) -> tuple[list[dict[str, Any]], set[str]]:
    """The copied ``ai.types`` items of *body*, and the entities that ask
    the map nothing (SEM-20b, §10.13.8 "Once").

    An entity with the same field key:type pairs in *base* copies its item
    when the item has the pack of this run and a type still in the list
    (``profiler_types.copy_types``). An entity with the same shape and no
    item to copy asks only when *ask_kept* is true (the admin's press in
    ``on``) and ``catalogue.map_gaps`` of *base* gives it. A new or changed
    entity asks. An entity copies or asks, never both.

    SEM-16a (§10.14): a *restore* copies the item of an entity even when its
    field shape differs from *base*, as ``_reuse`` does, because the admin
    rejected a part of it."""
    base = base if isinstance(base, Mapping) else {}
    gaps = set(map_gaps(base)) if ask_kept else set()
    copied: list[dict[str, Any]] = []
    skip: set[str] = set()
    for entity in _entity_keys(body):
        if not isinstance(entity, str):
            continue
        shape = _field_shape(base, entity)
        if not restore and (shape is None or shape != _field_shape(body, entity)):
            continue
        item = profiler_types.copy_types(base, entity, types)
        if item is not None:
            copied.append(item)
            skip.add(entity)
        elif entity not in gaps:
            skip.add(entity)
    return copied, skip


def _with_types(body: Mapping[str, Any], ai: dict[str, list[dict[str, Any]]],
                items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """*ai* with the part ``types`` of *items*, in the order of the entities
    of the ``code`` section. With no item, *ai* has no part ``types``."""
    if not items:
        return ai
    order = {k: i for i, k in enumerate(_entity_keys(body))}
    return {**ai, "types": sorted(items, key=lambda t: order.get(t.get("entity"), len(order)))}


async def _map_step(org: str, connected_by: Any, body: Mapping[str, Any],
                    types: profiler_types.TypeList | None, skip: set[str],
                    mapped: dict[str, Any]) -> list[dict[str, Any]]:
    """The map step of SEM-20b (§10.13.8), after the decide step, with no
    session open, and only when an entity asks. *body* holds the ai items
    of this run, for the state. It sets the reason and the counts of the
    step in *mapped*, and returns the new ``ai.types`` items."""
    if all(key in skip for key in _entity_keys(body)):
        return []
    done = await profiler_types.map_types(org, connected_by, body, types, skip=skip)
    mapped.update(map=done.reason, map_requests=done.requests, map_left=done.left)
    return done.items


def _mark_dropped(done: dict[str, Any], mapped: dict[str, Any]) -> None:
    """Set the reason of each step that ran to ``ai_dropped`` (§10.10 D8,
    §10.13.8 "The order with the drops")."""
    if "decide" in done:
        done["decide"] = AI_DROPPED
    if "map" in mapped:
        mapped["map"] = AI_DROPPED


def _map_counts(body: Mapping[str, Any]) -> dict[str, int]:
    """The ``mapped`` and ``unmapped`` counts of the ``ai.types`` items of
    *body*."""
    types = _items(body.get("ai"), "types")
    unmapped = sum(1 for t in types if t.get("type") == UNMAPPED)
    return {"mapped": len(types) - unmapped, "unmapped": unmapped}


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
    ``admin`` never asks again (§10.10 "The compare", D7). SEM-16a (§10.14):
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
    item fits, it saves the code body of step 1 with its figures.

    SEM-20b (§10.13.8): the map step (``profiler_types.map_types``) runs
    after the decide step, under the same rules: no session open, a code
    body that fits, and an entity that asks. Its new ``ai.types`` items are
    new ``ai`` items for D8, so a drop takes them with the new items of the
    decide step, and sets both reasons to ``ai_dropped``."""
    from gateway.db import tenant_session

    done: dict[str, Any] = {"calls": reads.calls, "left_out": reads.left_out,
                            "shape_hash": digest}
    # Only an admin's press, in the mode ``on``, asks about an entity that
    # kept its shape and has no ``ai`` item. The mode read binds the tenant
    # and opens no session.
    ask_kept = again and profiler_decide.mode_of(org) == "on"
    # SEM-20b (§10.13.8): the same rule for the map, on the mode of its own
    # feature ``connection.map_types``.
    map_kept = again and profiler_types.mode_of(org) == "on"
    found = await _base_of(org, connection_id, body, digest, done, again=again,
                           ask_kept=ask_kept or map_kept)
    if isinstance(found, Profile):
        return found
    same, base, asks, restore = found
    if restore:
        body = _restore_joins(body, base.body)
    base_body = None if base is None else base.body
    copied_entities, copied_fields, skip = _reuse(
        body, base_body, ask_kept=ask_kept, restore=restore)
    # SEM-20b: the closed list of this run, read with no session open. The
    # production source of SEM-20b gives none, so the map asks nothing.
    types = profiler_types.list_of(org)
    copied_types, type_skip = _reuse_types(body, base_body, types, ask_kept=map_kept,
                                           restore=restore)
    if same is not None and not asks:
        # SEM-16a: a restore alone asks neither step (D7 for an admin row).
        skip = set(_entity_keys(body))
        type_skip = set(_entity_keys(body))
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
    fresh_types: list[dict[str, Any]] = []
    mapped: dict[str, Any] = {}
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
        ai = _ai_of(body, [*copied_entities, *fresh.get("entities", [])],
                    [*copied_fields, *fresh.get("fields", [])])
        fresh_types = await _map_step(org, connected_by, {**body, "ai": ai}, types,
                                      type_skip, mapped)
        full = {**body, "ai": _with_types(body, ai, [*copied_types, *fresh_types])}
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
            # SEM-20b: the new ai.types items go with the new items of the
            # decide step, and the copied ones stay.
            fresh, fresh_types = {}, []
            if figures:
                dropped = _cause(full)
            full = {**plain, "ai": _with_types(
                body, _ai_of(body, copied_entities, copied_fields), copied_types)}
            if not _fits(full):
                full = {**body, "ai": {}}
            _mark_dropped(done, mapped)
        body = full
    if same is not None and not fresh and not fresh_types and not restore:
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
    if computed and had and dropped is not None and _without_figures(body) == body:
        # The event holds a closed cause and one count, never a figure.
        _log.info("connections.profiler.figures_dropped", cause=dropped, fields=had)
    return Profile(SAVED, version=version, figures=saved,
                   joins=len(_items(body.get("code"), "joins")), **done, **mapped,
                   **_map_counts(body))


async def profile(org: str, connection_id: Any, *, lister: mcp_tools.Lister | None = None,
                  caller: mcp_tools.Caller | None = None, again: bool = False) -> Profile:
    """Profile the connection *connection_id* of *org*, and write a draft
    of its model (§4.2 steps 1, 2 and 4, §10.5).

    *org* comes from the caller's job, never from request input (R5).
    *lister* and *caller* replace the network in a test. The order:

    1. ``connection_model_allowed(org)``, else :data:`OFF`: no list, no
       call and no write.
    2. The row: a ``connected`` ``mcp:`` org row with an HTTP transport.
       Else the API branch of SEM-18b-1 (``profiler_api.profile_api``,
       §10.15): an ``api:`` org row gets a draft from its template, with no
       request out. Each other row is ``refused:connection``.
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
        # SEM-18b-1 (§10.15): an ``api:`` row gets its draft from its
        # template, with no request out. Each other row is refused there.
        from gateway.connections import profiler_api

        return await profiler_api.profile_api(org, connection_id, again=again)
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
