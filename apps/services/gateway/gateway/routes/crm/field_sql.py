"""CRM · field SQL — the one builder of SQL over a jsonb field (WS-53 CRM-Q25).

Spec: ``project-docs/specs/crm_platform.md`` §18.11, CRM-Q25 done-when 2 to 5.

The typed aggregate (``aggregate.py``) measures, groups and filters by one
field of a record. A core record keeps its custom fields in ``custom``, and a
generic module record keeps each Zoho field in ``fields``. Both are jsonb, and
the values are Zoho's, unchanged: a currency is a JSON number, a date is
``"YYYY-MM-DD"``, a datetime is ISO with an offset, a boolean is a JSON bool,
a lookup is ``{id, name}``, and some numbers arrive as strings.

**The field SQL lives here and nowhere else.** ``aggregate.py`` holds no jsonb
operator, and ``tests/unit/test_crm_aggregate.py`` fails when it does. The
core list filters stay in ``records.list_query``.

**A name never reaches the SQL text.** :class:`FieldScope` holds the field
definitions of the org (core) or of the module. Each name from the caller is
looked up there first, and an unknown name is a 422. The builders then bind
the key, every value and the module name as parameters. The jsonb column is a
literal of this module, and a bucket picks its unit and format from
:data:`BUCKETS`. The same test file sends a hostile name through each builder.

**The types** (``crm_field_defs.type``). A measure takes ``number``,
``decimal``, ``currency`` or ``percent``. A group takes ``select`` (a picklist),
``boolean`` and ``lookup`` by value, and ``date`` and ``datetime`` by a bucket.
Any other type is a 422.

**The key words of a module** (CRM-Q31-2, ``crm_platform.md`` §18.13.4). A
module scope also takes ``@amount``, ``@date``, ``@status`` and ``@parent``.
Each is an alias of the real field that the catalogue names for the module
(``routes/crm/catalogue.entry_of``), and only when its type fits. A Zoho API
name cannot start with ``@``, so a key word never hides a real field. The
SQL binds the real key, so a key word never reaches the SQL text. A key word
with no key field is a 422 ``no_key_field``. On a module, ``sum_amount`` is
the ``sum`` of ``@amount`` (:func:`module_measure`). This module and the
catalogue hold every alias rule, and ``aggregate.py`` holds none.

**The overlay of an empty core slot** (CRM-Q20-3a, §18.13.5). With an
approved ``role``, a total over a core entity reads the records of the
module. :func:`overlay_where` builds its WHERE clause, and the ``overlay_*``
functions pick the field of each word of the core entity, or give the 422
that the projection table of §18.13.5 names. The SQL stays here, so
``aggregate.py`` still holds no jsonb operator.

**Each module record is read ONCE** (task 3127). Postgres decompresses a
TOASTed jsonb value again for each ``fields -> :key`` on the stored row, and
an aggregate of a module reads up to 17 of them a row. So every expression
over a module record reads the one detoasted copy of :data:`DETOAST_JOIN`
(:func:`_reads`), and each builder gives that join as its FROM text. A core
entity keeps its ``custom`` column, which is small, and its SQL of before.

**One zone for each month** (CRM-Q25b). :func:`crm_zone` gives the CRM zone,
the zone of the Zoho org, or UTC. A ``datetime`` field and the fixed month
groups of ``aggregate.py`` take their month on that clock, through
:func:`zoned` and the bound :data:`ZONE_PARAM`. A ``date`` keeps its day.
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException
from gateway.routes.crm.fields import custom_defs
from gateway.routes.crm.flags import module_find_allowed
from gateway.routes.crm.modules import KNOWN_TARGETS, _field_defs
from sqlalchemy import text

#: The query-string prefix of a module field filter: ``field.<key>=<value>``,
#: and ``field.<key>.from`` / ``field.<key>.to`` for a date or a number range.
FIELD_PREFIX = "field."

#: The two ends of a range filter. Each end is inclusive.
RANGE_ENDS: dict[str, str] = {".from": ">=", ".to": "<="}

#: The operator of each end that :func:`_filter` takes: the two ends of
#: :data:`RANGE_ENDS`, and the two strict ends of a query leaf (``gt`` and
#: ``lt``, SEM-1b-1). No old parameter takes a strict end: only
#: :data:`RANGE_ENDS` splits a ``field.<key>`` name.
_OPERATORS: dict[str, str] = {**RANGE_ENDS, ".gt": ">", ".lt": "<"}

#: CRM-Q34-5: the filter words of a module filter, for an org on
#: ``CRM_MODULE_FIND_ORGS``, each with the op of the query leaf that it
#: lowers to (:func:`lower_pair`). :func:`filter_end` is the ONE parser of a
#: word, and :func:`_word_filter` the ONE builder of its clause. ``starts``
#: is no op of ``acb_common.studio_query``: only a lowered leaf carries it.
FILTER_WORDS: dict[str, str] = {
    ".has": "contains", ".starts": "starts", ".not": "ne", ".in": "in", ".empty": "is_empty",
}
#: CRM-Q34-5: the most values of one ``.in`` filter. More is a 422.
IN_VALUES_MAX = 50
#: CRM-Q34-5: the words that a number field, a date field and a boolean
#: field take. A text, a picklist, a lookup and each other type take every
#: word, and a range only when they hold numbers (CRM-Q34-11).
NUMBER_WORDS: tuple[str, ...] = ("", ".from", ".to", ".not", ".in", ".empty")
DATE_WORDS: tuple[str, ...] = NUMBER_WORDS
BOOLEAN_WORDS: tuple[str, ...] = ("", ".not", ".empty")

#: The types a field measure takes.
MEASURE_TYPES: tuple[str, ...] = ("number", "decimal", "currency", "percent")

#: The types that group by value. ``select`` is the stored word of a picklist.
VALUE_GROUP_TYPES: tuple[str, ...] = ("select", "boolean", "lookup")

#: The types that group by a bucket.
DATE_TYPES: tuple[str, ...] = ("date", "datetime")

#: ``measure`` → its aggregate over the guarded number ``{n}``. ``sum`` gives 0
#: for a group with no value. The others give NULL there.
FIELD_MEASURES: dict[str, str] = {
    "sum": "COALESCE(SUM({n}), 0)",
    "avg": "AVG({n})",
    "min": "MIN({n})",
    "max": "MAX({n})",
}

#: ``bucket`` → the unit of ``date_trunc`` and the format of the group key.
BUCKETS: dict[str, tuple[str, str]] = {
    "month": ("month", "YYYY-MM"),
    "quarter": ("quarter", 'YYYY-"Q"Q'),
    "year": ("year", "YYYY"),
}

#: The jsonb column of each kind of record. The only two columns a scope takes.
CORE_COLUMN = "custom"
MODULE_COLUMN = "fields"
#: The prefix of the ``owner`` of the scope of a module (``module:<api_name>``).
MODULE_OWNER = "module:"
_COLUMNS = (CORE_COLUMN, MODULE_COLUMN)

#: A number that arrives as a string. Bound into no statement: it is a literal.
#: The digits are bounded, so no string can overflow ``numeric``.
_NUMBER_TEXT = r"'^\s*-?[0-9]{1,30}(\.[0-9]{1,30})?\s*$'"

#: CRM-Q34-11: the strict shape of a number in a TEXT field. Strict, never a
#: guess: a value is a number only when its whole shape is clearly one.
#:
#: * ASCII digits only, ``[0-9]``. Never ``\d``: it can take a digit of
#:   another script, and then the cast would fail the whole read.
#: * An optional minus, only as the first character, before any currency
#:   mark: ``-₹500`` and ``-Rs 500`` are -500. A minus after a mark
#:   (``Rs-5``, ``RS-485``, ``₹-500``) or before a space (``- 5``) is no
#:   number, because a code such as ``RS-232`` has that shape.
#: * No leading zero: ``0`` and ``0.5`` are numbers, and ``007`` is a code.
#: * Commas only in a Western (``1,234,567``) or an Indian (``12,34,567``)
#:   grouping. ``1,5``, ``12,34`` and ``1,2,3`` are not numbers.
#: * An optional ``.`` and 1 to 30 digits. At most 30 digits before it.
#: * One currency mark (``₹``, ``Rs``, ``Rs.``, ``INR``, in any case) before
#:   OR after the number, never both. Or a ``%`` after it.
#: * Spaces and tabs only between a mark and the number, never ``\s``.
#:
#: ``NaN`` and ``Infinity`` never match: the cast of ``numeric`` takes them.
#: The two capture groups are the minus and the number with its commas.
#: ``regexp_match`` gives both, and ``array_to_string`` joins them, so the
#: cast gets the sign and the digits, or NULL. The pattern is a BOUND value
#: (:data:`TEXT_NUMBER_PARAM`): its ``(?:`` would read as a bind name in the
#: SQL text.
_MONEY_MARK = r"(?:₹|rs\.?|inr)"
_TEXT_NUMBER_DIGITS = (
    r"(?:0|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,9}"
    r"|[1-9][0-9]?(?:,[0-9]{2}){0,12},[0-9]{3}"
    r"|[1-9][0-9]{0,29})(?:\.[0-9]{1,30})?"
)
TEXT_NUMBER_PATTERN = (
    r"(?i)^(-)?(?!" + _MONEY_MARK + r".*[^0-9]$)"
    r"(?:" + _MONEY_MARK + r"[ \t]*)?"
    r"(" + _TEXT_NUMBER_DIGITS + r")"
    r"(?:[ \t]*(?:" + _MONEY_MARK + r"|%))?$"
)
#: The bound name of :data:`TEXT_NUMBER_PATTERN`. One value in each statement.
TEXT_NUMBER_PARAM = "agf_tn_re"
#: The longest trimmed value that the pattern reads. A longer one is no
#: number, and the regex never runs on it.
TEXT_NUMBER_MAX_CHARS = 32
#: The characters that a text value trims: white space, and the no-break
#: space U+00A0 (``chr(160)``).
_TEXT_TRIM = "E' \\t\\r\\n\\f\\x0b' || chr(160)"

#: A value that starts with the shape of a calendar date. A datetime starts
#: with one too. The year starts at 1000, so ``make_date`` takes every year
#: that passes. The day is checked against its month in :func:`_date`.
_DATE_TEXT = r"'^[1-9][0-9]{3}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])'"

#: A whole datetime with its offset, as Zoho writes it:
#: ``2026-11-01T00:30:00+05:30``. Each part is in range, so the cast in
#: :func:`_instant` cannot fail on a value that passes. The day is checked
#: against its month by :func:`_date`. Offsets stop at 14 hours.
_DATETIME_TEXT = (
    r"'^[1-9][0-9]{3}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
    r"[T ]([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,9})?)?"
    r"(Z|[+-](0[0-9]|1[0-4])(:?[0-5][0-9])?)$'"
)

#: The CRM zone when no profile names a real one (CRM-Q25b).
DEFAULT_ZONE = "UTC"

#: The bound name of the CRM zone. Every month of one answer reads it, and
#: so does each date range of ``core.extra_filters``. It is the one name of
#: the zone in a statement, so a list filter and a bucket bind one value.
ZONE_PARAM = "agf_zone"

#: The bounds of a number in a filter. ``1e1000000`` is finite, and Postgres
#: still refuses it, so a larger number is a 422 before any statement.
MAX_DIGITS = 60
MAX_EXPONENT = 100

#: The most field keys that one 422 names. A model reads the list and picks
#: one, and a module can hold a few hundred fields.
CHOICES_MAX = 20

#: Task 3690: the most close fields, and the most other modules, that one
#: ``unknown_field`` 422 names. The cutoff is the ``difflib`` ratio.
CLOSE_MAX = 3
CLOSE_CUTOFF = 0.5
#: The longest asked name that the close match reads. A longer one gets no
#: close fields, so a long name costs no ``difflib`` work.
CLOSE_PROBE = 100
#: The longest field key, label or module name that a hint quotes. Each is
#: org text, so the hint cuts it and puts it between quotes.
HINT_CHARS = 60

#: CRM-Q31-2: each key word of a module scope → its key part of the
#: catalogue (``crm_sync.catalogue.KEY_PARTS``).
KEY_WORDS: dict[str, str] = {
    "@amount": "amount", "@date": "date", "@status": "status", "@parent": "parent",
}
AMOUNT_WORD = "@amount"

#: CRM-Q31-2 item 4: a measure of a module that reads a key word, and the
#: field measure that it is.
MODULE_MEASURES: dict[str, tuple[str, str]] = {"sum_amount": ("sum", AMOUNT_WORD)}

#: The parameter names of this module. A list filter uses no name with the
#: prefix, except :data:`ZONE_PARAM`, which holds the same zone.
_MEASURE_KEY = "agf_m"
_GROUP_KEY = "agf_g"
#: CRM-Q34-10: the bound key of the second field of a two-field group.
GROUP2_KEY = "agf_g2"
_MODULE = "agf_module"


def fold_label(text: Any) -> str:
    """A field label or key in one form: lower case, with no space, ``_``
    or ``-`` (task 3864). "Rent Basic Amount" and "rent_basic-amount" match."""
    return "".join(ch for ch in str(text or "").lower() if ch not in " _-\t")


@dataclass(frozen=True)
class FieldRef:
    """One checked field: its key, its stored type, its label, and the label
    of each picklist value.

    CRM-Q32-9: ``@amount`` can be the sum of 2 to 5 currency fields. Its
    ``parts`` hold each field, its key is the keys joined with ``+``, its
    label the labels joined with " + ", and its type ``currency``. Only
    :func:`_amount` reads the parts, and a sum takes no group
    (:func:`check_group`)."""

    key: str
    type: str
    label: str
    options: dict[str, str] = field(default_factory=dict)
    parts: tuple[FieldRef, ...] = ()
    #: Task 3128: the module that a ``lookup`` field points at, from
    #: ``crm_field_defs.options.lookup_module``. None for every other type.
    lookup_module: str | None = None
    #: CRM-Q34-11: True for a text field of a module that holds numbers
    #: (:func:`admit_text_numbers`). Its type stays ``text``, so a text
    #: filter on it stays a text filter. Only a measure and a range read it
    #: as a number, through :data:`TEXT_NUMBER_PATTERN`.
    text_number: bool = False
    #: Task 3864: the label that the caller wrote as the key, when
    #: :meth:`FieldScope.ref` resolved it by label. None otherwise.
    via: str | None = None
    #: SEM-2b: False for a field that the org hides (``crm_field_defs.visible``).
    #: Its exact key still reads, and no word links to it.
    visible: bool = True


def label_resolved(*refs: FieldRef | None) -> dict[str, str]:
    """Task 3864: asked label → the real key, for each of *refs* that the
    scope resolved by label. Empty when every key was a real key."""
    return {r.via: r.key for r in refs if r is not None and r.via}


@dataclass(frozen=True)
class FieldScope:
    """The fields that one aggregate may name, and the jsonb column they
    live in. ``owner`` is what a 422 names: ``deals`` or ``module:Products``."""

    column: str
    owner: str
    fields: dict[str, FieldRef]
    #: True when the catalogue serves the org (``CRM_CATALOGUE_ORGS``). An
    #: org outside the list keeps the refusals of before the key words, and
    #: no message points it at key fields it cannot see (fix round, item 9).
    catalogue: bool = True
    #: CRM-Q32-6: the key parts of the module that are an open question
    #: (``questions.open_parts``). Empty outside ``CRM_QUESTIONS_ORGS``.
    questions: frozenset[str] = frozenset()
    #: SEM-2b: True for an org on ``SEMANTIC_MODEL_ORGS``. A word that is no
    #: key links to one visible field before the 422 (:func:`link_names`), and
    #: the suggestions of a 422 come from :meth:`near_words`.
    linking: bool = False

    def __post_init__(self) -> None:
        if self.column not in _COLUMNS:
            raise ValueError(f"field_sql: {self.column!r} is not a field column")

    def choices(self, types: tuple[str, ...] | None = None) -> str:
        """The keys of the fields of *types* (every field when None), sorted,
        at most :data:`CHOICES_MAX` of them, as one phrase for a 422. A key
        word (``@amount``) is an alias of a real field, so it is left out."""
        keys = sorted(
            k for k, ref in self.fields.items()
            if k not in KEY_WORDS and (types is None or ref.type in types)
        )
        if not keys:
            return "none"
        more = len(keys) - CHOICES_MAX
        shown = ", ".join(keys[:CHOICES_MAX])
        return f"{shown}, and {more} more" if more > 0 else shown

    def filter_word(self, key: str) -> str:
        """The query word that filters on *key*: ``custom.<key>`` for a core
        entity (the list filters of ``records.ListParams``) and
        ``field.<key>`` for a module (:func:`module_where`)."""
        return f"custom.{key}" if self.column == CORE_COLUMN else f"{FIELD_PREFIX}{key}"

    def ref(self, key: str | None, *, by_label: bool = False) -> FieldRef:
        """The field named *key*, or a 422 that names the legal keys.

        Task 3864: with *by_label*, a module key that is no key but ONE field
        label (:meth:`_by_label`) resolves to that field. Only a measure and
        a group ask for it. A filter name does not, because the readers of
        the filter probe (``text_matches``, ``lookup_targets``) read the
        asked name, so a label there would count fewer records than its key.

        CRM-Q33: a module also takes the keys of 2 to 5 currency fields
        joined with ``+`` (``IP+Rent+EB_Total_Amount``), as ONE sum of the
        parts, the shape of a summed ``@amount`` (CRM-Q32-9). So the chat
        reads the total of an assumption that is a sum in one aggregate."""
        found = self.fields.get(key or "")
        if found is None and key and self.column == MODULE_COLUMN:
            found = self._sum_of(key)
        if found is None and key == AMOUNT_WORD and not self.catalogue:
            # The refusal of before CRM-Q31-2: `sum_amount` on a module.
            raise HTTPException(status_code=422,
                                detail="'sum_amount' needs deals. A module has no amount.")
        if found is None and (key or "") in KEY_WORDS and self.catalogue:
            raise HTTPException(status_code=422, detail=self._no_key_field(str(key)))
        if found is None and key and by_label and self.column == MODULE_COLUMN:
            found = self._by_label(key)
        if found is None:
            close = (self.near_words if self.linking else self.closest)(key or "")
            near = f"The closest fields of {self.owner} are: {close}. " if close else ""
            raise HTTPException(status_code=422, detail={
                "code": "unknown_field",
                "message": f"'{key}' is not a field of {self.owner}. {near}"
                           f"Its fields are: {self.choices()}. "
                           "crm_list_fields gives the type of each.",
                # Task 3690: the asked name, so a caller with a session can
                # name the other modules that hold it (:func:`field_hint`).
                "key": key or "",
            })
        return found

    def _by_label(self, key: str) -> FieldRef | None:
        """Task 3864: the ONE field whose LABEL is *key* after :func:`fold_label`
        (lower case, no space, ``_`` or ``-``), or None. A model that read
        "Rent Basic Amount" in a field list writes the label as the key. Two
        labels that fold alike are not guessed, so the 422 lists the fields.
        A key word and a sum are never a label match. The tool says which
        key was used (``crm_tools._resolved_note``)."""
        wanted = fold_label(key)
        if not wanted:
            return None
        # SEM-2b: with linking, a hidden field is the target of no word.
        hits = [r for k, r in self.fields.items()
                if k not in KEY_WORDS and not r.parts and fold_label(r.label) == wanted
                and (r.visible or not self.linking)]
        return replace(hits[0], via=key) if len(hits) == 1 else None

    def near_words(self, key: str) -> str:
        """SEM-2b: the suggestions of a 422 for an org on
        ``SEMANTIC_MODEL_ORGS``: the fields that ``terms.link_field`` finds
        for *key* (its near step too), over the visible fields, as one phrase,
        or ``""``. It replaces :meth:`closest` for such an org."""
        from gateway.crm_sync.terms import link_field

        found = link_field(linkable(self), key)
        return ", ".join(_named(k, self.fields[k].label) for k in found.keys)

    def closest(self, key: str) -> str:
        """At most :data:`CLOSE_MAX` keys of this scope whose key or label is
        near *key*, as one phrase for a 422, or ``""`` (task 3690). The match
        is ``difflib`` over the case-folded keys and labels, with the cutoff
        :data:`CLOSE_CUTOFF`. A key word is left out, and so is a name longer
        than :data:`CLOSE_PROBE`, so the work stays small."""
        probe = key.strip().casefold()
        if not probe or len(probe) > CLOSE_PROBE:
            return ""
        names: dict[str, str] = {}
        for k, ref in sorted(self.fields.items()):
            if k in KEY_WORDS or ref.parts:
                continue
            names.setdefault(k.casefold(), k)
            names.setdefault(ref.label.casefold(), k)
        keys: list[str] = []
        for name in difflib.get_close_matches(probe, list(names), n=len(names) or 1,
                                              cutoff=CLOSE_CUTOFF):
            if names[name] not in keys:
                keys.append(names[name])
            if len(keys) == CLOSE_MAX:
                break
        return ", ".join(_named(k, self.fields[k].label) for k in keys)

    def _sum_of(self, key: str) -> FieldRef | None:
        """The one ``FieldRef`` of a sum named by its joined keys, or None.
        Each part must be a real currency field of the scope, never a key
        word, and the parts are 2 to 5 distinct keys. A key never reaches the
        SQL text: :func:`_numbers` binds each part."""
        from gateway.crm_sync.catalogue import (
            SUM_KEY_JOIN,
            SUM_LABEL_JOIN,
            SUM_TYPES,
            sum_shape_problem,
        )

        if SUM_KEY_JOIN not in key:
            return None
        keys = key.split(SUM_KEY_JOIN)
        if sum_shape_problem(keys) or any(k in KEY_WORDS for k in keys):
            return None
        refs = [self.fields.get(k) for k in keys]
        if any(r is None or r.type not in SUM_TYPES or r.parts for r in refs):
            return None
        found = [r for r in refs if r is not None]
        return FieldRef(key=key, type=SUM_TYPES[0],
                        label=SUM_LABEL_JOIN.join(r.label for r in found), parts=tuple(found))

    def _no_key_field(self, key: str) -> dict[str, Any]:
        """The detail of the 422 ``no_key_field``. When the part is an open
        question (CRM-Q32-6), it names where an admin answers it, and
        ``href`` links there (``sources.crm_settings_href``)."""
        detail: dict[str, Any] = {
            "code": "no_key_field",
            "message": f"{self.owner} has no key field for {key}. "
                       "crm_list_modules names the key fields of each module.",
        }
        part = KEY_WORDS.get(key)
        if part in self.questions:
            from gateway.crm_sync.questions import key_id
            from gateway.retrieval.sources import crm_settings_href

            detail["message"] += " A CRM admin can answer this in CRM settings, Open questions."
            detail["href"] = crm_settings_href("questions")
            # CRM-Q32-8: the id of the open question, so the chat can ask it.
            if self.owner.startswith(MODULE_OWNER):
                detail["question"] = key_id(self.owner[len(MODULE_OWNER):], str(part))
        return detail


@dataclass(frozen=True)
class MeasureSql:
    """The aggregate of a field measure. ``sum`` and ``count`` give the
    total of an ``avg`` across groups."""

    value: str
    sum: str
    count: str
    params: dict[str, Any]
    #: CRM-Q32-9a fix round: the FROM text that the statement adds after the
    #: table (:data:`DETOAST_JOIN`), or empty. Only a sum of fields has one.
    source: str = ""


@dataclass(frozen=True)
class GroupSql:
    """The group key, and an aggregate that names it (a lookup's name)."""

    key: str
    label: str
    params: dict[str, Any]
    #: Task 3127: the FROM text of a module group (:data:`DETOAST_JOIN`).
    source: str = ""


@dataclass(frozen=True)
class WhereSql:
    sql: str
    params: dict[str, Any]
    #: The FROM text of a filter on a sum of fields (:data:`DETOAST_JOIN`).
    source: str = ""


#: CRM-Q32-9a fix round: the detoasted jsonb of a module record. Each
#: ``fields -> :key`` on the stored row reads the whole TOASTed value again,
#: and a sum of 5 parts reads it 40 times a row (7.1 s over 30,000 rows of
#: 2.5 KB, measured). The LATERAL reads it ONCE for each row of the module,
#: and ``OFFSET 0`` stops the planner from folding it back in. Task 3127:
#: every field expression of a module statement (a measure, a group key, a
#: date bucket and each filter) reads this copy, through :func:`_reads`.
#: Production, 2026-11-13: a six-month total over 31,590 invoices of 3 KB
#: took 7.7 s as built and 3.7 s with one detoast.
#: MIR-1b (``crm_connectors.md`` §4.7): each statement of this module on
#: ``crm_module_records`` holds it, so no total, filter or find returns a row
#: of the Salesforce mirror, also when a Zoho module takes a name
#: ``SF_<Object>`` after the mirror wrote it. Fence:
#: ``tests/unit/test_salesforce_mirror_r8.py``.
NOT_SALESFORCE = "ext_source IS DISTINCT FROM 'salesforce'"

DETOAST_ALIAS = "agf_d"
DETOAST_COLUMN = f"{DETOAST_ALIAS}.agf_fields"
DETOAST_JOIN = (
    f" CROSS JOIN LATERAL (SELECT {MODULE_COLUMN} || CAST('{{}}' AS jsonb) "
    f"AS agf_fields OFFSET 0) {DETOAST_ALIAS}"
)


def from_source(*sources: str) -> str:
    """The FROM text that a statement adds after its table: the one
    :data:`DETOAST_JOIN` when any part of the statement reads a field of a
    module, else empty. A statement never joins it twice."""
    return DETOAST_JOIN if any(sources) else ""


def _reads(column: str) -> str:
    """The jsonb that an expression over *column* reads (task 3127). A module
    record reads its one detoasted copy, :data:`DETOAST_COLUMN`. A core
    record reads its ``custom`` column, as before."""
    return DETOAST_COLUMN if column == MODULE_COLUMN else column


def _source_of(column: str) -> str:
    """The FROM text of an expression over *column*: :data:`DETOAST_JOIN`
    for a module record, else empty."""
    return DETOAST_JOIN if column == MODULE_COLUMN else ""


def _options(raw: Any) -> dict[str, str]:
    """Each picklist value → its label, from a ``crm_field_defs.options`` list."""
    if not isinstance(raw, list):
        return {}
    return {
        str(o.get("value")): str(o.get("label"))
        for o in raw
        if isinstance(o, dict) and o.get("value") is not None and o.get("label")
    }


def _ref(defn: Any) -> FieldRef:
    target = getattr(defn, "lookup_module", None)
    return FieldRef(
        key=str(defn.key), type=str(defn.type), label=str(defn.label or defn.key),
        options=_options(getattr(defn, "options", None)),
        lookup_module=target if isinstance(target, str) and target else None,
        visible=bool(getattr(defn, "visible", True)),
    )


async def core_scope(db: Any, slug: str) -> FieldScope:
    """The custom fields of a core entity that an aggregate may name.

    A system overlay is not a custom key (``fields.custom_defs`` leaves it
    out), and a retired field is left out here, as ``core.extra_filters``
    refuses it.
    """
    return core_scope_of(slug, await custom_defs(db, slug))


def core_scope_of(slug: str, defs: Sequence[Any]) -> FieldScope:
    """:func:`core_scope` from the definitions of ``fields.custom_defs`` that
    the caller read already. A saved view reads them once for the known keys
    and the scope of its words (CRM-UI-1g). Pure."""
    return FieldScope(
        column=CORE_COLUMN, owner=slug,
        fields={d.key: _ref(d) for d in defs if not d.retired and not d.is_system},
    )


async def module_scope(db: Any, module: str) -> FieldScope:
    """The fields of a mirrored module, and its key words (CRM-Q31-2). The
    caller has checked the module against the mirrored set of the profile
    (``modules._require_module``).

    The catalogue entry comes from ``catalogue.entry_of``, the ONE reader of
    one entry, for the bound tenant. Outside ``CRM_CATALOGUE_ORGS`` it gives
    no entry, and the scope has no key word.
    """
    from gateway.crm_sync.catalogue import MONEY_PURPOSES
    from gateway.routes.crm.catalogue import entry_of
    from gateway.routes.crm.core import current_tenant
    from gateway.routes.crm.flags import catalogue_allowed, semantic_model_allowed
    from gateway.routes.crm.questions import open_parts

    org = current_tenant()
    defs = await _field_defs(db, module)
    fields = {d.key: _ref(d) for d in defs}
    entry = await entry_of(db, org, module)
    fields.update(key_words(fields, entry))
    # CRM-Q32-6: the open questions of a money module, read only when a key
    # word has no field, and only for an org on CRM_QUESTIONS_ORGS. Only a
    # money entry has key parts, so no other module asks.
    missing = (getattr(entry, "purpose", None) in MONEY_PURPOSES
               and any(word not in fields for word in KEY_WORDS))
    questions = await open_parts(db, org, module) if missing else frozenset()
    return FieldScope(column=MODULE_COLUMN, owner=f"module:{module}", fields=fields,
                      catalogue=catalogue_allowed(org), questions=questions,
                      linking=semantic_model_allowed(org))


def key_words(fields: dict[str, FieldRef], entry: Any) -> dict[str, FieldRef]:
    """Each key word of *entry* (a ``crm_sync.catalogue.Entry``, or ``None``)
    → the real field it names. A key word joins only when its field is in
    *fields* and its type fits the part (``catalogue.PART_TYPES``): a measure
    type for ``@amount``, a date type for ``@date``, a select for
    ``@status`` and a lookup for ``@parent``."""
    from gateway.crm_sync.catalogue import PART_TYPES

    parts = getattr(entry, "fields", None) or {}
    out: dict[str, FieldRef] = {}
    for word, part in KEY_WORDS.items():
        named = parts.get(part)
        if named is not None and getattr(named, "parts", ()):
            summed = _sum_ref(fields, named)
            if summed is not None and word == AMOUNT_WORD:
                out[word] = summed
            continue
        ref = fields.get(named.key) if named is not None else None
        if ref is not None and ref.type in PART_TYPES[part]:
            out[word] = ref
    return out


def _sum_ref(fields: dict[str, FieldRef], named: Any) -> FieldRef | None:
    """The one ``FieldRef`` of a sum (CRM-Q32-9), or ``None`` when a part is
    not a currency field of *fields*. The catalogue checked each key, and
    this checks them again against the fields of the scope."""
    from gateway.crm_sync.catalogue import SUM_LABEL_JOIN, SUM_TYPES

    refs = [fields.get(getattr(p, "key", "")) for p in named.parts]
    if not refs or any(r is None or r.type not in SUM_TYPES for r in refs):
        return None
    found = [r for r in refs if r is not None]
    return FieldRef(key=str(named.key), type=SUM_TYPES[0],
                    label=SUM_LABEL_JOIN.join(r.label for r in found), parts=tuple(found))


def module_measure(measure: str, field: str | None) -> tuple[str, str | None]:
    """The field measure and the field of a module aggregate (CRM-Q31-2
    item 4). ``sum_amount`` is the ``sum`` of ``@amount``. Each other measure
    stays as the call gives it."""
    return MODULE_MEASURES.get(measure, (measure, field))


def used_keys(scope: FieldScope, names: list[str | None]) -> dict[str, str | list[str]]:
    """Each key word that *names* use, with the real key it read (CRM-Q31-2
    item 5). A filter name may end in ``.from``, ``.to`` or a word of
    :data:`FILTER_WORDS` (CRM-Q34-5). A sum
    (CRM-Q32-9) gives the list of its keys."""
    out: dict[str, str | list[str]] = {}
    for name in names:
        word = name or ""
        # CRM-Q34-5: a word of FILTER_WORDS ends a name as a range end does.
        for end in (*RANGE_ENDS, *FILTER_WORDS):
            if word.endswith(end) and word[: -len(end)] in KEY_WORDS:
                word = word[: -len(end)]
        if word in KEY_WORDS and word in scope.fields:
            ref = scope.fields[word]
            out[word] = [p.key for p in ref.parts] if ref.parts else ref.key
    return out


def _refuse(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={
        "code": "unfit_field", "message": message,
    })


#: CRM-Q34-8: the codes of "a field's refusal" (``crm_platform.md`` §18.17.3):
#: a 422 on a field that resolved to a real key. ``unknown_field`` is none.
FIELD_REFUSALS = frozenset({"unfit_field", "ambiguous_value"})
_REFUSED_ATTR = "refused_fields"


@contextmanager
def naming(scope: FieldScope, *refs: FieldRef) -> Iterator[None]:
    """CRM-Q34-8: mark a field's refusal that is raised inside with the entity
    and the real keys of *refs*, so the route can show the rules of that field
    (:func:`refused_fields`). The mark is on the exception object, never in
    its detail, so the answer stays the same to the byte."""
    try:
        yield
    except HTTPException as exc:
        detail = exc.detail
        if (isinstance(detail, dict) and detail.get("code") in FIELD_REFUSALS
                and refused_fields(exc) is None):
            keys = tuple(p.key for ref in refs for p in (ref.parts or (ref,)))
            setattr(exc, _REFUSED_ATTR, (scope.owner, keys))
        raise


def refused_fields(exc: BaseException) -> tuple[str, tuple[str, ...]] | None:
    """The entity and the real keys that :func:`naming` marked on *exc*, or
    None for each other refusal."""
    found: tuple[str, tuple[str, ...]] | None = getattr(exc, _REFUSED_ATTR, None)
    return found


def _quoted(name: Any) -> str:
    """Org text for a 422 (task 3690): one line, at most :data:`HINT_CHARS`
    characters, between quotes. A quote inside it is dropped, so the text
    cannot close the quotes early."""
    flat = " ".join(str(name).split()).replace("'", "")
    return f"'{flat[:HINT_CHARS]}'"


def _named(key: str, label: str) -> str:
    """A field key for a 422, with its label when the label differs."""
    if not label or label == key:
        return _quoted(key)
    return f"{_quoted(key)} (label {_quoted(label)})"


#: Task 3690: the other mirrored modules of the bound org that hold a field
#: with the asked key or label. The org, the name and the modules are bound,
#: and RLS holds the session too.
_ELSEWHERE_SQL = (
    "SELECT DISTINCT entity FROM crm_field_defs "
    "WHERE organization_id = CAST(:agf_org AS uuid) "
    "AND entity = ANY(CAST(:agf_entities AS text[])) "
    "AND (lower(key) = :agf_name OR lower(label) = :agf_name) "
    # MIR-12a: no field of the Salesforce mirror (crm_connectors.md §4.7).
    "AND source IS DISTINCT FROM 'salesforce' "
    f"ORDER BY entity LIMIT {CLOSE_MAX}"
)


#: SEM-4: the most filled fields that an ``unknown_field`` 422 names.
FILLED_MAX = 8
#: The most characters of a 422 that the chat tool reads
#: (``crm_tools.CRM_DETAIL_MAX``). A test holds the two equal.
DETAIL_READ_MAX = 800


async def filled_hint(db: Any, org: str, module: str, finding: bool,
                      room: int = DETAIL_READ_MAX) -> str:
    """SEM-4: the filter operators that *module* takes, then its most filled
    fields that the org does not hide, at most :data:`FILLED_MAX` and only as
    many as fit in *room* characters. With no fill count, only the operators.
    *finding* is the flag of the filter words (CRM-Q34-5)."""
    from gateway.routes.crm.fill_rank import annotate, read_fill
    from gateway.routes.crm.modules import _mapping

    entity = _mapping().module_entity(module)
    defs = annotate(await _field_defs(db, module), await read_fill(db, org, entity),
                    module=True)
    filled = sorted((d for d in defs if d.visible and d.fill), key=lambda d: (-d.fill, d.key))
    ops = ("To filter, give field.<key>=<value>, or field.<key>.from and .to for a "
           "number or date field")
    if finding:
        ops += ", or a word " + ", ".join(w for w in FILTER_WORDS)
    ops += ". "
    head, tail = "The most filled fields are: ", ". "
    shown: list[str] = []
    for d in filled[:FILLED_MAX]:
        # A long label drops first, then the field itself: the key is the name
        # that the next call needs.
        for name in (_named(d.key, d.label), _quoted(d.key)):
            if len(ops) + len(head) + len(", ".join([*shown, name])) + len(tail) <= room:
                shown.append(name)
                break
        else:
            break
    return f"{ops}{head}{', '.join(shown)}{tail}" if shown else ops


async def field_hint(db: Any, module: str, exc: HTTPException) -> HTTPException:
    """*exc* with more words when it is the 422 ``unknown_field``: the other
    mirrored modules that hold a field with the asked key or label (task
    3690), and the most filled fields and the filter operators of this module
    (SEM-4). Each other 422 comes back as it was. Bounded reads in the
    caller's tenant session, for the bound org. A module name is an API name,
    never record data. With no such module, the 422 names none."""
    detail = exc.detail
    asked = detail.get("key") if isinstance(detail, dict) else None
    if (exc.status_code != 422 or not isinstance(detail, dict)
            or detail.get("code") != "unknown_field" or not asked
            or len(str(asked)) > CLOSE_PROBE):
        return exc
    from gateway.routes.crm.core import current_tenant
    from gateway.routes.crm.modules import mirrored_modules

    mirrored = await mirrored_modules(db)
    others = [f"{MODULE_OWNER}{m}" for m in sorted(mirrored) if m != module]
    org = current_tenant()
    if not org:
        return exc
    message = str(detail.get("message", ""))
    rows = (await db.execute(text(_ELSEWHERE_SQL), {
        "agf_org": str(org), "agf_entities": others,
        "agf_name": str(asked).strip().lower(),
    })).fetchall() if others else []
    elsewhere = ""
    if rows:
        names = ", ".join(_quoted(r[0]) for r in rows)
        # The hint goes FIRST: the tool cuts the message at 800 characters, and
        # the list of keys that follows can be long (verifier F2 of task 3693).
        elsewhere = (f"A field {_quoted(asked)} is on: {names}. Give that module as the "
                     "entity. ")
    # SEM-4: before the long list of keys, which the tool may cut, and in the
    # room that the words before it leave.
    first, mark, rest = message.partition("Its fields are:")
    first = first if mark else f"{message} "
    legal = await filled_hint(db, str(org), module, module_find_allowed(org),
                              DETAIL_READ_MAX - len(elsewhere) - len(first))
    message = f"{elsewhere}{first}{legal}{mark}{rest}".strip()
    return HTTPException(status_code=422, detail={**detail, "message": message})


def _type_words(types: tuple[str, ...]) -> str:
    return ", ".join(types)


#: CRM-Q34-2: the stored types of a text field, for the 422 of ``q``.
TEXT_TYPES: tuple[str, ...] = ("text", "textarea", "email", "phone", "url")
#: The most lookup fields that the 422 of ``q`` names, each with its target.
Q_LOOKUPS_MAX = 10
STATUS_WORD = "@status"


def q_refusal(scope: FieldScope) -> HTTPException:
    """The 422 of ``q`` on a module total (CRM-Q34-2). It names the step
    that works first, then the lookup fields of the module, each with its
    target module, then its text fields. The tool cuts a refusal at 800
    characters, so the step comes first."""
    lookups = sorted(
        (k, ref) for k, ref in scope.fields.items()
        if k not in KEY_WORDS and ref.type == "lookup"
    )
    named = ", ".join(
        f"{_quoted(k)} (to {_quoted(ref.lookup_module)})" if ref.lookup_module else _quoted(k)
        for k, ref in lookups[:Q_LOOKUPS_MAX]
    ) or "none"
    more = len(lookups) - Q_LOOKUPS_MAX
    if more > 0:
        named += f", and {more} more"
    return _refuse(
        "A module total takes no q. To count the records of one name, give "
        "field.<lookup>=<the exact name>. A lookup matches the exact stored name "
        "or the record id. A text field takes field.<key>=<value> in any case. "
        f"The lookup fields of {scope.owner} are: {named}. "
        f"The text fields of {scope.owner} are: {scope.choices(TEXT_TYPES)}.",
    )


def status_field(scope: FieldScope) -> str:
    """``group_by=status`` on a module (CRM-Q34-2): the key word
    :data:`STATUS_WORD` when the catalogue names a status field of the
    module, else a 422 that names the select fields of the module. With an
    open question for the status, the 422 keeps its ``no_key_field`` detail,
    so the chat can ask it (CRM-Q32-8)."""
    if STATUS_WORD in scope.fields:
        return STATUS_WORD
    detail: dict[str, Any] = (
        scope._no_key_field(STATUS_WORD) if scope.catalogue
        else {"code": "unfit_field", "message": ""}
    )
    detail["message"] = (
        f"{scope.owner} names no status field, so group_by=status cannot group it. "
        "Give group_field=<key> with one of its select fields: "
        f"{scope.choices(('select',))}. {detail['message']}"
    ).strip()
    raise HTTPException(status_code=422, detail=detail)


def check_measure(scope: FieldScope, key: str | None) -> FieldRef:
    """The field of a ``sum``, ``avg``, ``min`` or ``max``, or a 422."""
    ref = scope.ref(key, by_label=True)
    # CRM-Q34-11: a text field that holds numbers (`admit_text_numbers`).
    if ref.type not in MEASURE_TYPES and not ref.text_number:
        with naming(scope, ref):
            raise _refuse(
                f"'{ref.key}' is a {ref.type} field. A measure takes a field of "
                f"type {_type_words(MEASURE_TYPES)}. The number fields of "
                f"{scope.owner} are: {scope.choices(MEASURE_TYPES)}.",
            )
    return ref


def check_group(scope: FieldScope, key: str | None, bucket: str | None) -> FieldRef:
    """The field of ``group_field``, or a 422. A date needs a bucket, and a
    value group takes none."""
    ref = scope.ref(key, by_label=True)
    with naming(scope, ref):
        return _fit_group(scope, ref, key, bucket)


def _fit_group(scope: FieldScope, ref: FieldRef, key: str | None,
               bucket: str | None) -> FieldRef:
    """*ref* when it can group, or the 422 of :func:`check_group`."""
    if ref.parts:
        # CRM-Q32-9: a sum has no single value to group by.
        raise HTTPException(status_code=422, detail={
            "code": "composite_group",
            "message": f"'{key}' is the sum of {len(ref.parts)} fields, so it has no "
                       "single value to group by. Group by another field, or filter on it.",
        })
    if ref.type in DATE_TYPES:
        if bucket not in BUCKETS:
            raise _refuse(
                f"'{ref.key}' is a {ref.type} field. Give bucket as one of: "
                f"{', '.join(BUCKETS)}.",
            )
        return ref
    if ref.type not in VALUE_GROUP_TYPES:
        raise _refuse(
            f"'{ref.key}' is a {ref.type} field. A group takes a field of type "
            f"{_type_words(VALUE_GROUP_TYPES)}, or a date with a bucket. The "
            f"fields of {scope.owner} that can group are: "
            f"{scope.choices(VALUE_GROUP_TYPES + DATE_TYPES)}. To count the "
            f"records where '{ref.key}' has one value, give no group and the "
            f"filter {scope.filter_word(ref.key)}=<value>.",
        )
    if bucket is not None:
        raise _refuse(f"A bucket goes with a date field, not with '{ref.key}'.")
    return ref


def check_groups(scope: FieldScope, key: str | None, key2: str | None,
                 bucket: str | None) -> tuple[FieldRef, FieldRef]:
    """CRM-Q34-10: the two fields of a two-field group, or a 422. The two
    are different fields, and at most one is a date. *bucket* goes to the
    date field. With no date, it goes to the first field, which refuses it."""
    first, second = scope.ref(key, by_label=True), scope.ref(key2, by_label=True)
    if first.key == second.key:
        raise _refuse("Give two different fields as group_field and group_field2.")
    dated = (first.type in DATE_TYPES, second.type in DATE_TYPES)
    if all(dated):
        with naming(scope, first, second):
            raise _refuse(
                f"'{first.key}' and '{second.key}' are both dates. Give one date field, "
                "and one picklist, boolean or lookup field.",
            )
    to_first = dated[0] or not dated[1]
    return (check_group(scope, key, bucket if to_first else None),
            check_group(scope, key2, None if to_first else bucket))


#: CRM-Q34-10: the bound options of :func:`group_label_sql`.
_OPTIONS_KEY = "agf_opts"
#: The label of a group with no value, as ``aggregate._compute`` names it.
NO_VALUE_LABEL = "(none)"


def one_group_order(ref: FieldRef) -> tuple[str, dict[str, Any]]:
    """CRM-Q34-10: the ORDER BY of a later page of ONE group field, over the
    columns ``value``, ``label`` and ``key`` of the grouped rows.

    It is the order in which ``aggregate._compute`` keeps its 50 largest
    groups, so page 2 starts where the answer of one page stops: the value
    rounded to 2 places, largest first, then the label as Python names it.
    The label is the lookup name, else the option label, else the key, else
    "(none)". An empty text falls through, as Python's ``or`` does.
    ``COLLATE "C"`` orders it by code point, as Python sorts a ``str``. The
    key ends the order by code point, a NULL key last, as Python breaks a tie
    of value and label. So the order is total. The options are one bound
    value."""
    label = (
        f"COALESCE(NULLIF(label, ''), NULLIF(CAST(:{_OPTIONS_KEY} AS jsonb) ->> key, ''), "
        f"NULLIF(key, ''), '{NO_VALUE_LABEL}') COLLATE \"C\""
    )
    order = (f"round(CAST(value AS numeric), 2) DESC NULLS LAST, {label} ASC, "
             'key COLLATE "C" ASC NULLS LAST')
    return order, {_OPTIONS_KEY: json.dumps(ref.options or {})}


# ── The expressions. Every key and value is a bound parameter. ──────────────


def _trimmed(column: str, p: str) -> str:
    """The text of the field, with its outer white space and no-break
    spaces trimmed (CRM-Q34-11)."""
    return f"btrim({column} ->> :{p}, {_TEXT_TRIM})"


def _number(column: str, p: str, text_number: bool = False) -> str:
    """The field as a number, or NULL. A JSON number casts. A string casts
    only when it is a plain decimal, so no cast error can reach the route.

    CRM-Q34-11: with *text_number*, a string is a number only in the strict
    shape of :data:`TEXT_NUMBER_PATTERN`. ``regexp_match`` gives the minus
    and the number, or NULL, and ``array_to_string`` joins them. So the
    regex runs once and the cast only ever gets a captured number. The
    length bound runs first, and the cast stays inside the CASE. Without
    *text_number* the SQL text is the text of before."""
    if text_number:
        t = _trimmed(column, p)
        return (
            f"(CASE WHEN jsonb_typeof({column} -> :{p}) = 'number' "
            f"THEN CAST({column} ->> :{p} AS numeric) "
            f"WHEN jsonb_typeof({column} -> :{p}) = 'string' "
            f"AND length({t}) <= {TEXT_NUMBER_MAX_CHARS} "
            f"THEN CAST(replace(array_to_string(regexp_match({t}, "
            f":{TEXT_NUMBER_PARAM}), ''), ',', '') AS numeric) END)"
        )
    return (
        f"(CASE WHEN jsonb_typeof({column} -> :{p}) = 'number' "
        f"THEN CAST({column} ->> :{p} AS numeric) "
        f"WHEN jsonb_typeof({column} -> :{p}) = 'string' "
        f"AND {column} ->> :{p} ~ " + _NUMBER_TEXT + " "
        f"THEN CAST({column} ->> :{p} AS numeric) END)"
    )


def _numbers(column: str, ref: FieldRef, prefix: str) -> list[tuple[str, dict[str, Any]]]:
    """Each part of *ref* as a guarded number, with its bound key. A plain
    field is one part. Each bound name is ``{prefix}_{i}``: a separator, so
    ``agf_k1`` and part ``0`` never give ``agf_k10``, the key of filter 10
    (CRM-Q32-9). No key reaches the SQL text. A text number (CRM-Q34-11)
    binds its pattern too, under :data:`TEXT_NUMBER_PARAM`."""
    parts = ref.parts or (ref,)
    out = []
    for i, part in enumerate(parts):
        p = f"{prefix}_{i}"
        bound: dict[str, Any] = {p: part.key}
        if part.text_number:
            bound[TEXT_NUMBER_PARAM] = TEXT_NUMBER_PATTERN
        out.append((_number(column, p, part.text_number), bound))
    return out


def _amount(column: str, ref: FieldRef, prefix: str) -> tuple[str, dict[str, Any], str]:
    """THE builder of the number of a measure field, ``@amount`` with it
    (CRM-Q32-9). :func:`measure_sql`, the number filter of
    :func:`module_where` and :func:`overlay_weighted` call it, so
    ``sum_amount``, the overlay and the digest read a sum with no change of
    their own.

    A plain field is its guarded number. A sum of fields is NULL when no
    part is set, so ``COUNT`` does not count the record. Else it is the sum
    of the parts that are set, each NULL part taken as 0.

    Returns the SQL, the bound keys and the FROM text. A field of a module
    reads :data:`DETOAST_COLUMN`, so its FROM text is :data:`DETOAST_JOIN`
    (task 3127). A field of a core record has no FROM text."""
    numbers = _numbers(_reads(column), ref, prefix)
    source = _source_of(column)
    params: dict[str, Any] = {}
    for _sql, bound in numbers:
        params.update(bound)
    if len(numbers) == 1:
        return numbers[0][0], params, source
    unset = " AND ".join(f"{n} IS NULL" for n, _b in numbers)
    total = " + ".join(f"COALESCE({n}, 0)" for n, _b in numbers)
    return f"(CASE WHEN {unset} THEN NULL ELSE {total} END)", params, source


def _date(column: str, p: str) -> str:
    """The calendar date at the start of the field value, or NULL.

    A value that is no real date (``2026-02-30``) is NULL, never an error,
    so one bad row cannot break the read of every row. The check runs on
    every Postgres version: ``pg_input_is_valid`` needs 16. Nested CASEs keep
    the order, because Postgres may evaluate the arms of an AND in any order.
    The inner CASE compares the day with the last day of its month.
    """
    v = f"({column} ->> :{p})"
    year = f"CAST(substr({v}, 1, 4) AS int)"
    month = f"CAST(substr({v}, 6, 2) AS int)"
    day = f"CAST(substr({v}, 9, 2) AS int)"
    last = (
        f"CAST(extract(day FROM make_date({year}, {month}, 1) "
        "+ interval '1 month' - interval '1 day') AS int)"
    )
    return (
        f"(CASE WHEN {v} ~ " + _DATE_TEXT + " "
        f"THEN (CASE WHEN {day} <= {last} "
        f"THEN make_date({year}, {month}, {day}) END) END)"
    )


def _instant(column: str, p: str) -> str:
    """The field value as a ``timestamptz`` with its own offset, or NULL
    (CRM-Q25b). A value that is not a whole datetime with an offset, or not
    a real day, is NULL, never an error. Nested CASEs keep the order."""
    v = f"({column} ->> :{p})"
    return (
        f"(CASE WHEN {v} ~ " + _DATETIME_TEXT + " "
        f"THEN (CASE WHEN {_date(column, p)} IS NOT NULL "
        f"THEN CAST({v} AS timestamptz) END) END)"
    )


def zoned(instant_sql: str) -> str:
    """*instant_sql*, a ``timestamptz``, as the time on the clock of the CRM
    zone (CRM-Q25b). The zone is the bound :data:`ZONE_PARAM`, never text."""
    return f"({instant_sql} AT TIME ZONE CAST(:{ZONE_PARAM} AS text))"


def day_start(day_sql: str) -> str:
    """The first instant of the day *day_sql* on the clock of the CRM zone,
    as a ``timestamptz``. The zone is the bound :data:`ZONE_PARAM`.

    ``core.extra_filters`` compares a ``timestamptz`` column with it, so a
    day that a member picks in the CRM is a day in the CRM zone, as each
    month bucket is (CRM-Q25b fix round). The column stays bare, so an
    index on it still serves.
    """
    return f"(CAST({day_sql} AS timestamp) AT TIME ZONE CAST(:{ZONE_PARAM} AS text))"


def _calendar_day(column: str, ref: FieldRef, p: str) -> str:
    """The calendar day of a date or a datetime field. A ``date`` keeps the
    day that Zoho wrote, because a date has no time. A ``datetime`` takes
    its day in the CRM zone (CRM-Q25b)."""
    if ref.type == "datetime":
        return f"CAST({zoned(_instant(column, p))} AS date)"
    return _date(column, p)


async def crm_zone(db: Any, org: Any) -> str:
    """The CRM zone of *org*: the IANA zone of its Zoho org (WS-53 CRM-Q25b).

    Metorite keeps no zone for an org. The newest source profile keeps the
    zone of the Zoho org at ``profile -> 'org' ->> 'time_zone'``
    (``mapping._org_summary``). A Native CRM, an org with no profile, a
    profile with no zone and a name that is not an IANA zone give
    :data:`DEFAULT_ZONE`. ``personal.zone_name`` is the one rule of a zone
    name. Each bucket and each datetime range of one answer uses this zone.
    """
    from gateway.crm_sync import profiles
    from gateway.routes.crm.core import is_mirror_mode
    from gateway.routes.projects.personal import zone_name

    if not org or not await is_mirror_mode(db, str(org)):
        return DEFAULT_ZONE
    latest = await profiles.latest(db, str(org))
    summary = latest.profile.get("org") if latest is not None else None
    zone = zone_name(summary.get("time_zone") if isinstance(summary, dict) else None)
    # Python's zone database and the one of Postgres can differ. A name that
    # only Python knows made `AT TIME ZONE` fail, and the route answered 500.
    return zone if await _postgres_knows(db, zone) else DEFAULT_ZONE


#: Each zone name that this process has asked Postgres about, and the
#: answer. The names come from ``personal.zone_name``, so only real IANA
#: names reach it, and the map stays at a few hundred entries at most. It
#: holds no tenant data.
_PG_ZONES: dict[str, bool] = {}

_PG_ZONE_SQL = "SELECT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = :zone)"


async def _postgres_knows(db: Any, zone: str) -> bool:
    """True when Postgres takes *zone* in ``AT TIME ZONE`` (CRM-Q25b fix
    round). The answer is cached, because ``pg_timezone_names`` reads the
    zone files of the server on each call."""
    if zone == DEFAULT_ZONE:
        return True
    known = _PG_ZONES.get(zone)
    if known is None:
        known = bool((await db.execute(text(_PG_ZONE_SQL), {"zone": zone})).scalar())
        _PG_ZONES[zone] = known
    return known


def _lookup_id(column: str, p: str) -> str:
    """A lookup's id when the value is ``{id, name}``, else the text."""
    return (
        f"(CASE WHEN jsonb_typeof({column} -> :{p}) = 'object' "
        f"THEN {column} -> :{p} ->> 'id' ELSE {column} ->> :{p} END)"
    )


def measure_sql(scope: FieldScope, ref: FieldRef, measure: str, *,
                prefix: str = _MEASURE_KEY) -> MeasureSql:
    """``measure`` of the field *ref*, with its sum and count of values. A
    sum of fields (CRM-Q32-9) reads through :func:`_amount`. *prefix* names
    the bound keys. Only :func:`split_sql` gives another one."""
    number, params, source = _amount(scope.column, ref, prefix)
    return MeasureSql(
        value=FIELD_MEASURES[measure].format(n=number),
        sum=f"SUM({number})",
        count=f"COUNT({number})",
        params=params,
        source=source,
    )


# ── A split: several fields in one statement (CRM-Q25e part 2) ─────────────

#: The fewest and the most fields of one split total.
SPLIT_MIN = 2
SPLIT_MAX = 5
#: The separator of the keys of a split in ``fields=``. A Zoho API name
#: holds no comma.
SPLIT_JOIN = ","


def check_split(scope: FieldScope, names: str | None) -> list[FieldRef]:
    """The fields of ``fields=a,b,c``, in order, or a 422. Each is a field
    of a measure (:func:`check_measure`), and the keys are 2 to 5 distinct
    ones. A key may be a sum of fields (CRM-Q33), as ``field`` takes."""
    keys = [k.strip() for k in str(names or "").split(SPLIT_JOIN)]
    if (any(not k for k in keys) or not SPLIT_MIN <= len(keys) <= SPLIT_MAX
            or len({_real_key(scope, k) for k in keys}) != len(keys)):
        raise _refuse(
            f"'fields' names {SPLIT_MIN} to {SPLIT_MAX} distinct number fields, with a "
            "comma between them. For one field, give field=<key>.",
        )
    return [check_measure(scope, key) for key in keys]


def split_sql(scope: FieldScope, refs: Sequence[FieldRef], measure: str) -> list[MeasureSql]:
    """The measure of each field of a split AFTER the first one, which the
    statement reads as its ``field`` (:func:`measure_sql`). Each field binds
    its keys under its own prefix (``agf_m1``, ``agf_m2`` ...), so ONE
    statement reads every field of each row once."""
    return [measure_sql(scope, ref, measure, prefix=f"{_MEASURE_KEY}{i}")
            for i, ref in enumerate(refs, start=1)]


# ── A text field that holds numbers (CRM-Q34-11) ────────────────────────────

#: The stored type that may hold numbers. Only this one, and only on a module.
TEXT_NUMBER_TYPE = "text"
#: A measure or a range reads a text field as numbers only when at least
#: this percent of its filled values are numbers. A value with no value
#: (:data:`NO_VALUE_WORDS`) is not filled. Below it, the field is a code or
#: free text, and the read is a 422.
TEXT_NUMBER_MIN_SHARE_PCT = 50
#: The trimmed values, in lower case, that hold no value. A blank value
#: and a JSON null or a missing key hold no value too. Zero is a number.
NO_VALUE_WORDS: tuple[str, ...] = ("", "-", "—", "na", "n/a", "nil", "none", "null")
#: The most shapes of the values that are not numbers that one answer names.
SHAPES_MAX = 2
#: The longest shape. A shape is the structure of a value, never its text.
SHAPE_CHARS = 24
#: The prefix of the bound keys of the one read, and the bound names.
_TEXT_KEY = "agf_n"
_NO_VALUE = "agf_nv"
#: The longest value that a shape reads, so a long value costs little.
_SHAPE_READ = 64


@dataclass(frozen=True)
class TextNumbers:
    """The values of one text field over the whole module (CRM-Q34-11):
    the count of numbers, of values with no value, and of the values that
    are not numbers. ``shapes`` holds the most common shapes of the values
    that are not numbers, each with its count."""

    numbers: int
    no_value: int
    not_numbers: int
    shapes: tuple[tuple[str, int], ...] = ()

    def wire(self) -> dict[str, Any]:
        """The entry of ``text_numbers`` in the answer of the route."""
        return {
            "numbers": self.numbers, "no_value": self.no_value,
            "not_numbers": self.not_numbers,
            "shapes": [{"shape": shape, "words": shape_words(shape), "count": count}
                       for shape, count in self.shapes],
        }


def text_number_keys(measure: str, field_key: str | None, fields: str | None,
                     pairs: Sequence[tuple[str, str]]) -> list[str]:
    """The keys that a module aggregate reads as a number: the field of a
    ``sum``, ``avg``, ``min`` or ``max``, each key of a split, and the key of
    each range filter (``.from`` or ``.to``). Each key comes once, in order.
    An equality filter is never here: it stays a text filter. Pure, so the
    hermetic tests call it."""
    keys: list[str] = []
    if field_key and measure in FIELD_MEASURES:
        keys.append(field_key)
    if fields:
        keys.extend(k.strip() for k in str(fields).split(SPLIT_JOIN) if k.strip())
    for name, _value in pairs:
        for end in RANGE_ENDS:
            if name.endswith(end) and name[: -len(end)]:
                keys.append(name[: -len(end)])
    return list(dict.fromkeys(keys))


def _no_value(column: str, p: str, nv: str = _NO_VALUE) -> str:
    """True when the field holds no value: a missing key, a JSON null, or a
    string that trims to one of the words bound as *nv* in any case: the
    words of :data:`NO_VALUE_WORDS` by default. CRM-Q34-5 (:func:`_blank`)
    binds its own words."""
    return (
        f"(jsonb_typeof({column} -> :{p}) IS NULL "
        f"OR jsonb_typeof({column} -> :{p}) = 'null' "
        f"OR (jsonb_typeof({column} -> :{p}) = 'string' "
        f"AND lower({_trimmed(column, p)}) = ANY(CAST(:{nv} AS text[]))))"
    )


def _shape(column: str, p: str) -> str:
    """The shape of a value that is not a number: each run of digits is
    ``9``, each run of letters is ``a``, and each other character that is
    not plain punctuation is ``?``. So the shape never carries the text or
    the digits of the value. A JSON list, object or boolean gives its type
    in brackets. At most :data:`SHAPE_CHARS` characters. Each colon of the
    class ``[:alpha:]`` has a backslash, or ``text()`` reads ``:alph`` as a
    bind name. ``text()`` takes the backslash off."""
    digits = f"regexp_replace(left({_trimmed(column, p)}, {_SHAPE_READ}), '[0-9]+', '9', 'g')"
    letters = f"regexp_replace({digits}, '[[\\:alpha\\:]]+', 'a', 'g')"
    other = f"regexp_replace({letters}, '[^9a ./,%()_+#&₹-]+', '?', 'g')"
    return (
        f"(CASE WHEN jsonb_typeof({column} -> :{p}) = 'string' "
        f"THEN left({other}, {SHAPE_CHARS}) "
        f"ELSE '(' || jsonb_typeof({column} -> :{p}) || ')' END)"
    )


def _text_part(key: str, prefix: str) -> tuple[str, str, dict[str, Any]]:
    """The guarded number of the text field *key* (through :func:`_amount`,
    the one builder), its bound key name and its bound values."""
    ref = FieldRef(key=key, type=TEXT_NUMBER_TYPE, label=key, text_number=True)
    number, bound, _source = _amount(MODULE_COLUMN, ref, prefix)
    (p,) = (name for name in bound if name != TEXT_NUMBER_PARAM)
    return number, p, bound


def text_numbers_sql(keys: Sequence[str]) -> tuple[str, dict[str, Any]]:
    """ONE statement and ONE scan of the whole module for every key: the
    count of numbers, of values with no value and of values that are not
    numbers, and the :data:`SHAPES_MAX` most common shapes of the last.

    The scan reads each record once (:data:`DETOAST_JOIN`). A LATERAL
    VALUES list gives one row for each record and key, with the guarded
    number test and the no-value test. The shape runs only on a value that
    is not a number. The rows are MATERIALIZED, so the counts and the
    shapes read them and not the table. Each key, the pattern, the words,
    the org and the module are bound. Only the shape leaves the database.

    A row for each key and shape, in the order of the key and the rank:
    ``(k, numbers, no_value, not_numbers, shape, count)``. A key with no
    shape has one row with a NULL shape. An empty module gives no row."""
    params: dict[str, Any] = {_NO_VALUE: list(NO_VALUE_WORDS)}
    rows, shapes = [], []
    for i, key in enumerate(keys):
        number, p, bound = _text_part(key, f"{_TEXT_KEY}{i}")
        params.update(bound)
        rows.append(f"({i}, {number} IS NOT NULL, "
                    f"coalesce({_no_value(DETOAST_COLUMN, p)}, false))")
        shapes.append(f"WHEN {i} THEN {_shape(DETOAST_COLUMN, p)}")
    sql = (
        "WITH agf_tv AS MATERIALIZED (SELECT agf_x.k, agf_x.num, agf_x.nv, "
        f"CASE WHEN NOT agf_x.num AND NOT agf_x.nv THEN CASE agf_x.k {' '.join(shapes)} "
        "END END AS shape "
        f"FROM crm_module_records{DETOAST_JOIN} "
        f"CROSS JOIN LATERAL (VALUES {', '.join(rows)}) AS agf_x(k, num, nv) "
        f"WHERE organization_id = CAST(:agf_org AS uuid) AND module = :{_MODULE} "
        f"AND {NOT_SALESFORCE}), "
        "agf_tc AS (SELECT k, count(*) FILTER (WHERE num) AS numbers, "
        "count(*) FILTER (WHERE nv) AS no_value, "
        "count(*) FILTER (WHERE NOT num AND NOT nv) AS not_numbers "
        "FROM agf_tv GROUP BY k), "
        "agf_ts AS (SELECT k, shape, count(*) AS n, row_number() OVER "
        "(PARTITION BY k ORDER BY count(*) DESC, shape) AS agf_r "
        "FROM agf_tv WHERE shape IS NOT NULL GROUP BY k, shape) "
        "SELECT agf_tc.k, agf_tc.numbers, agf_tc.no_value, agf_tc.not_numbers, "
        "agf_ts.shape, agf_ts.n FROM agf_tc LEFT JOIN agf_ts "
        f"ON agf_ts.k = agf_tc.k AND agf_ts.agf_r <= {SHAPES_MAX} "
        "ORDER BY agf_tc.k, agf_ts.agf_r"
    )
    return sql, params


def text_number_fits(found: TextNumbers) -> bool:
    """True when at least one value is a number, and the numbers are at
    least :data:`TEXT_NUMBER_MIN_SHARE_PCT` percent of the filled values (the
    numbers and the values that are not numbers). Integers only."""
    filled = found.numbers + found.not_numbers
    return found.numbers >= 1 and found.numbers * 100 >= filled * TEXT_NUMBER_MIN_SHARE_PCT


#: Each shape of a value that is not a number → its words, for the answer
#: and the 422. The first match wins. Any other shape is quoted as it is.
_SHAPE_WORDS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), words) for pattern, words in (
        (r"^\(array\)$", "a JSON list"),
        (r"^\(object\)$", "a JSON object"),
        (r"^\(boolean\)$", "true or false"),
        (r"^-?9([.,]9)*( ?a)+\.?$", "a number with a unit word"),
        (r"^a( a)*\.?$", "words only"),
        (r"^9 ?- ?9$", "a range"),
        (r"^9[-/.]9[-/.]9$", "a date or a code"),
        (r"^-?9 9$", "two numbers"),
        (r"^-?9(\.9)?$", "digits with a leading zero, or too many digits"),
        (r"^-?9(,9)+(\.9)?$", "a comma that is no thousands group"),
        (r"^\(.*9.*\)$", "a number in brackets"),
        (r"^-?9a9$", "an exponent or a code"),
        (r"^a.*9", "a code"),
    )
)


def shape_words(shape: str) -> str:
    """The words of one shape (:data:`_SHAPE_WORDS`), or the shape in
    quotes. A shape holds no text of the value, so it can be quoted."""
    for pattern, words in _SHAPE_WORDS:
        if pattern.search(shape):
            return words
    return f"the shape '{shape}'"


def text_counts_words(found: TextNumbers) -> str:
    """The three counts of one field, and its most common shapes, in words.
    The tool writes the same words from ``text_numbers`` of the answer."""
    out = (f"In this module: {found.numbers:,} "
           f"{'number' if found.numbers == 1 else 'numbers'}, "
           f"{found.no_value:,} with no value, {found.not_numbers:,} not "
           f"{'a number' if found.not_numbers == 1 else 'numbers'}.")
    if found.shapes:
        shown = ", ".join(f"{shape_words(shape)} ({count:,})" for shape, count in found.shapes)
        out += f" Most common of these: {shown}."
    return out


def _text_refusal(scope: FieldScope, key: str, found: TextNumbers,
                  measured: bool, native: bool = False) -> HTTPException:
    """The 422 of a text field that does not hold numbers, with its counts.
    A measure names the number fields. A range keeps the words of the range
    422 of before (CRM-Q34-2 item 4): the date and number fields, and the
    equality filter."""
    why = ("no value of it is a number" if found.numbers == 0 else
           "fewer than half of its filled values are numbers, so it looks like a "
           "code or free text")
    head = f"'{key}' is a text field, and {why}. {text_counts_words(found)}"
    if measured:
        return _refuse(
            f"{head} A measure takes a field of type {_type_words(MEASURE_TYPES)}, or a "
            "text field that holds numbers. The number fields of "
            f"{scope.owner} are: {scope.choices(MEASURE_TYPES)}.",
        )
    return _refuse(
        f"{head} A range takes a date or a number field. The date and number fields of "
        f"{scope.owner} are: {scope.choices(DATE_TYPES + MEASURE_TYPES)}. "
        f"{_one_value_words(scope, key, native)}",
    )


def _one_value_words(scope: FieldScope, key: str, native: bool = False) -> str:
    """The step of a range 422 that matches one value. A native query leaf
    (SEM-1b-2) gets the ``eq`` leaf. An old parameter keeps its words."""
    if native:
        return f'To match one value, give {{"field": "{key}", "op": "eq", "value": <value>}}.'
    return f"To match one value, give {scope.filter_word(key)}=<value>."


def _real_key(scope: FieldScope, key: str) -> str:
    """Task 3864: the key of the field that *key* names, by key or by ONE
    label. A key word, a sum and an unknown name come back as they are."""
    if key in scope.fields or key in KEY_WORDS:
        return key
    # The order of :meth:`FieldScope.ref`: a sum of fields comes before a label.
    if scope.column == MODULE_COLUMN and scope._sum_of(key) is not None:
        return key
    found = scope._by_label(key) if scope.column == MODULE_COLUMN else None
    return found.key if found is not None else key


async def admit_text_numbers(
    db: Any, scope: FieldScope, keys: Sequence[str],
    measured: Collection[str] | None = None,
    queried: Collection[str] = (),
) -> tuple[FieldScope, dict[str, TextNumbers]]:
    """*scope* with each text field of *keys* that holds numbers marked
    ``text_number``, and the counts of each such field (CRM-Q34-11).

    Only a module scope, and only a field of type :data:`TEXT_NUMBER_TYPE`,
    never a key word or a sum. An unknown key and every other type come back
    unchanged, so the checks after this give their 422 of before. With no
    text key, no statement runs.

    ONE statement and ONE scan (:func:`text_numbers_sql`) read the counts of
    every key over the whole module and the most common shapes of its
    values that are not numbers. It runs in the caller's tenant session,
    with the org in the predicate and RLS under it. An empty module counts
    0 for each key. A field that fits (:func:`text_number_fits`) keeps
    its type ``text`` and gets ``text_number``, so a measure and a range
    read it as a number, and a text filter stays a text filter. A field that
    does not fit is a 422 with its counts and its shapes. *measured* holds
    the keys of a measure or a split, and None means every key. The 422 of
    any other key, a range, keeps the words of a range. *queried* holds the
    keys that only a native query leaf names (SEM-1b-2): their 422 names
    the ``eq`` leaf, not ``field.<key>``."""
    if scope.column != MODULE_COLUMN:
        return scope, {}
    # Task 3864: a measure written as a LABEL reads the field of that label,
    # so the text-number pass sees the real key before `check_measure` does.
    real = {k: _real_key(scope, k) for k in keys}
    keys = list(dict.fromkeys(real.values()))
    if measured is not None:
        measured = {real.get(k, _real_key(scope, k)) for k in measured}
    queried = {real.get(k, _real_key(scope, k)) for k in queried}
    texts = [
        k for k in keys
        if k not in KEY_WORDS and (ref := scope.fields.get(k)) is not None
        and ref.type == TEXT_NUMBER_TYPE and not ref.parts
    ]
    if not texts:
        return scope, {}
    from gateway.routes.crm.core import current_tenant

    where = {"agf_org": str(current_tenant()), _MODULE: scope.owner[len(MODULE_OWNER):]}
    sql, params = text_numbers_sql(texts)
    rows = (await db.execute(text(sql), {**params, **where})).fetchall()
    counts: dict[str, TextNumbers] = {}
    for i, key in enumerate(texts):
        mine = [r for r in rows if int(r[0]) == i]
        head = mine[0] if mine else (i, 0, 0, 0, None, None)
        counts[key] = TextNumbers(
            numbers=int(head[1] or 0), no_value=int(head[2] or 0),
            not_numbers=int(head[3] or 0),
            shapes=tuple((str(r[4]), int(r[5])) for r in mine if r[4] is not None))
    for key in texts:
        if not text_number_fits(counts[key]):
            with naming(scope, scope.fields[key]):
                raise _text_refusal(scope, key, counts[key],
                                    measured is None or key in measured, key in queried)
    fields = {**scope.fields, **{
        k: replace(scope.fields[k], text_number=True) for k in texts}}
    return replace(scope, fields=fields), counts


def group_sql(
    scope: FieldScope, ref: FieldRef, bucket: str | None, *, zone: str,
    prefix: str = _GROUP_KEY,
) -> GroupSql:
    """The group key of the field *ref*. A date groups by its bucket.

    A ``date`` keeps the day that Zoho wrote. A ``datetime`` reads the whole
    value with its offset, and takes its bucket on the clock of *zone*, the
    CRM zone (CRM-Q25b). So it agrees with ``created_month``. A module
    group reads the detoasted copy (task 3127). *prefix* names the bound
    key. Only the second field of a two-field group (CRM-Q34-10) gives
    another one, :data:`GROUP2_KEY`.
    """
    column, p = _reads(scope.column), prefix
    source = _source_of(scope.column)
    if ref.type in DATE_TYPES:
        unit, fmt = BUCKETS[bucket or ""]
        key = f"to_char(date_trunc('{unit}', {_when(column, ref, p)}), '{fmt}')"
        return GroupSql(key=key, label="NULL", params={p: ref.key, ZONE_PARAM: zone},
                        source=source)
    if ref.type == "lookup":
        return GroupSql(
            key=_lookup_id(column, p),
            label=(
                f"max(CASE WHEN jsonb_typeof({column} -> :{p}) = 'object' "
                f"THEN {column} -> :{p} ->> 'name' END)"
            ),
            params={p: ref.key},
            source=source,
        )
    return GroupSql(key=f"{column} ->> :{p}", label="NULL", params={p: ref.key},
                    source=source)


# ── The day of each record, for the check of one day (CRM-Q25e part 4) ─────

#: The bound key of the day field of :func:`day_sql`.
_DAY_KEY = "agf_dd"
#: The key word of the catalogue date of a module (CRM-Q31-2).
DATE_WORD = "@date"


def day_field(scope: FieldScope | None, grouped: FieldRef | None,
              pairs: Sequence[tuple[str, str]]) -> FieldRef | None:
    """The date field whose days the check of one day reads (task 3129):
    the date field of the group, else the field of the first date range
    filter, else the catalogue date (``@date``). None for a core entity, and
    when the answer names no date."""
    if scope is None or scope.column != MODULE_COLUMN:
        return None
    if grouped is not None and grouped.type in DATE_TYPES and not grouped.parts:
        return grouped
    for name, _value in pairs:
        for end in RANGE_ENDS:
            ref = scope.fields.get(name[: -len(end)]) if name.endswith(end) else None
            if ref is not None and ref.type in DATE_TYPES:
                return ref
    ref = scope.fields.get(DATE_WORD)
    return ref if ref is not None and ref.type in DATE_TYPES else None


def day_sql(scope: FieldScope, ref: FieldRef, *, zone: str) -> GroupSql:
    """The calendar day of *ref* as a group key (task 3129): the day that
    Zoho wrote for a ``date``, and the day in the CRM zone for a
    ``datetime`` (:func:`_calendar_day`). It reads the detoasted copy."""
    return GroupSql(key=_calendar_day(_reads(scope.column), ref, _DAY_KEY), label="NULL",
                    params={_DAY_KEY: ref.key, ZONE_PARAM: zone},
                    source=_source_of(scope.column))


# ── The baseline of a date range (NUM-2, number_sense.md §4.2) ──────────────

#: The most periods before the asked range that a baseline reads.
BASELINE_PERIODS = 6
#: The longest asked range, in whole months, that gets a baseline. A longer
#: range would read 6 periods of its own length back, years of records.
BASELINE_MAX_MONTHS = 3
#: The most records of a module that a baseline reads (NUM-2). The wider
#: window costs about 3 times the time of the asked quarter alone: 0.52 s
#: against 0.19 s over 30,000 rows of 3 KB. So 100,000 records stay near
#: 2 s, far under the 10 s statement timeout. A larger module, or one with
#: no size in ``crm_field_fill``, gets no baseline.
BASELINE_MAX_RECORDS = 100_000
#: The bound names of :func:`period_sql`.
_BASE_START = "agf_bs"
_BASE_MONTHS = "agf_bk"


@dataclass(frozen=True)
class Baseline:
    """The asked date range of an answer, in whole months, and the start of
    the wider window that the one statement reads (NUM-2).

    *bound* is the bound name of the ``.from`` value: ``agf_v<i>`` of an
    old pair, or ``agf_qv<n>_0`` of a ``gte`` leaf of ``query``. So
    :func:`widen` binds *wide* in place of *start*. Period 0 is the asked
    range, and periods -1 to -6 are the ones before it, each *months* long."""

    start: date
    end: date
    months: int
    bound: str
    wide: date

    def label(self, period: int) -> str:
        """The name of one period: ``2026-10``, or ``2026-08 to 2026-10``."""
        first = _month_add(self.start, period * self.months)
        last = _month_add(first, self.months - 1)
        head = f"{first.year:04d}-{first.month:02d}"
        return head if self.months == 1 else f"{head} to {last.year:04d}-{last.month:02d}"


def _month_add(day: date, months: int) -> date:
    """The first day of the month *months* after the month of *day*."""
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _plain_date(value: str) -> date | None:
    """An ISO date, or None. :func:`module_where` gives the 422 of a bad one."""
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def _other_date(ref: FieldRef | None, day: FieldRef) -> bool:
    """True when *ref* is a date or datetime field other than *day* (NUM-2)."""
    return ref is not None and ref.key != day.key and ref.type in DATE_TYPES


def _day_ends(scope: FieldScope, day: FieldRef, pairs: Sequence[tuple[str, str]],
              nodes: Sequence[Any], words: bool) -> list[tuple[str, str, str]] | None:
    """``(end, value, bound name)`` of each filter on the field *day*, or
    None when the filters would bound the wider window in time (NUM-2).

    The pairs parse through :func:`filter_end`, the one parser, and resolve
    through :meth:`FieldScope.ref`, as :func:`module_where` does. A query
    leaf resolves as :func:`query_sql` does. A leaf on *day* counts only
    alone in its node and with the op ``gte`` or ``lte``.

    None for each of these, because the periods before would read a time
    bound that the asked range does not have, and their figures would be
    false: a leaf on *day* in an ``any`` group, an ``eq``, a ``gt`` or a
    ``lt`` on it, a filter word on it, and ANY filter on another date or
    datetime field. A filter on a field of another type (a text, a select,
    a number range) holds each period in the same way, so it stays."""
    out: list[tuple[str, str, str]] = []
    for index, (name, value) in enumerate(pairs):
        key, end = filter_end(name, scope.fields, words)
        ref = _leaf_ref(scope, key)
        if _other_date(ref, day):
            return None
        if ref is None or ref.key != day.key:
            continue
        if end not in RANGE_ENDS:
            return None
        out.append((end, value, f"agf_v{index}"))
    for n, node in enumerate(nodes):
        for leaf in node:
            ref = _leaf_ref(scope, leaf.key)
            if _other_date(ref, day):
                return None
            if ref is None or ref.key != day.key:
                continue
            if len(node) != 1 or leaf.op not in ("gte", "lte") or isinstance(leaf.value, bool):
                return None
            end = ".from" if leaf.op == "gte" else ".to"
            out.append((end, str(leaf.value), f"{_QUERY_VALUE}{n}_0"))
    return out


def baseline_range(scope: FieldScope | None, day: FieldRef | None,
                   pairs: Sequence[tuple[str, str]], nodes: Sequence[Any] = (),
                   *, words: bool = False) -> Baseline | None:
    """The baseline of an answer, or None (NUM-2).

    An answer gets one when its filters hold exactly one ``.from`` and one
    ``.to`` on the date field *day*, and no other filter on it. Each may be
    an old pair ``field.<key>.from`` or a ``gte`` or ``lte`` leaf of
    ``query`` (SEM-1b, *nodes*). *words* is the flag of the filter words
    (CRM-Q34-5), as :func:`module_where` takes it. The range is 1 to
    :data:`BASELINE_MAX_MONTHS` whole months: it starts on the first day of
    a month and ends on the last day of a month. No date range gives no
    baseline. Pure, so the hermetic tests call it."""
    if scope is None or day is None or day.parts:
        return None
    ends = _day_ends(scope, day, pairs, nodes, words)
    starts = [e for e in ends or () if e[0] == ".from"]
    stops = [e for e in ends or () if e[0] == ".to"]
    if ends is None or len(starts) != 1 or len(stops) != 1:
        return None
    _end, raw_start, bound = starts[0]
    start, end = _plain_date(raw_start), _plain_date(stops[0][1])
    if start is None or end is None or start.day != 1 or end < start:
        return None
    months = (end.year * 12 + end.month) - (start.year * 12 + start.month) + 1
    if not 1 <= months <= BASELINE_MAX_MONTHS:
        return None
    try:
        if end.toordinal() + 1 != _month_add(end, 1).toordinal():
            return None  # the range does not end on the last day of a month
        wide = _month_add(start, -BASELINE_PERIODS * months)
    except ValueError:
        return None  # past the year 9999, or before the year 1
    return Baseline(start=start, end=end, months=months, bound=bound, wide=wide)


def widen(params: dict[str, Any], base: Baseline) -> bool:
    """Bind the start of the wider window in place of the asked start, in
    the params of :func:`module_where` or :func:`query_sql`. The WHERE text
    stays the same. False when *params* binds no such name: then nothing
    changes, and the caller gives no baseline."""
    if params.get(base.bound) != base.start:
        return False
    params[base.bound] = base.wide
    return True


def period_sql(day_key: str, base: Baseline) -> tuple[str, dict[str, Any]]:
    """The period of each record: 0 for the asked range, and -1 to -6 for
    the periods before it. *day_key* is the calendar day of :func:`day_sql`.
    Both bounds of the window are in the WHERE clause, so the day is never
    NULL and the period is never past the range."""
    sql = (
        f"CAST(floor((CAST(extract(year FROM {day_key}) AS int) * 12 "
        f"+ CAST(extract(month FROM {day_key}) AS int) - CAST(:{_BASE_START} AS int)) "
        f"/ CAST(:{_BASE_MONTHS} AS numeric)) AS int)"
    )
    return sql, {_BASE_START: base.start.year * 12 + base.start.month,
                 _BASE_MONTHS: base.months}


# ── The count of each status, for the coverage check (NUM-2) ────────────────

#: The bound names of :func:`status_sql`. The status is the key word
#: :data:`STATUS_WORD` (CRM-Q31-2).
_STATUS_KEY = "agf_st"


def status_sql(scope: FieldScope | None, statuses: Sequence[str]) -> tuple[list[str], dict[str, Any]]:
    """One ``count(*) FILTER`` for each of *statuses*, over the catalogue
    status (``@status``) of a module, and its bound names. Empty when the
    scope has no such field. The value matches in any case, with no white
    space at its ends. It reads the detoasted copy."""
    ref = scope.fields.get(STATUS_WORD) if scope is not None else None
    if scope is None or ref is None or ref.parts or scope.column != MODULE_COLUMN:
        return [], {}
    column = _reads(scope.column)
    params: dict[str, Any] = {_STATUS_KEY: ref.key}
    out = []
    for i, status in enumerate(statuses):
        p = f"{_STATUS_KEY}{i}"
        params[p] = str(status).strip().lower()
        out.append(f"count(*) FILTER (WHERE lower(btrim({column} ->> :{_STATUS_KEY})) = :{p})")
    return out, params


def _when(column: str, ref: FieldRef, p: str) -> str:
    """The value of a date or a datetime field as a ``timestamp``. A
    ``date`` keeps the day that Zoho wrote. A ``datetime`` takes its time on
    the clock of the CRM zone (CRM-Q25b)."""
    if ref.type == "datetime":
        return zoned(_instant(column, p))
    return f"CAST({_date(column, p)} AS timestamp)"


def field_pairs(query_params: Any) -> list[tuple[str, str]]:
    """Every ``field.<name>=<value>`` pair of a query string, in order."""
    if query_params is None:
        return []
    return [
        (key[len(FIELD_PREFIX):], value)
        for key, value in query_params.multi_items()
        if key.startswith(FIELD_PREFIX) and key != FIELD_PREFIX
    ]


def _iso_date(name: str, value: str, said: str | None = None) -> date:
    """The day of a date filter value, or a 422. *said* names the value in
    the 422: ``'field.<name>'`` by default, a query leaf (SEM-1b-2)."""
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        raise _refuse(f"{said or _said(name)} must be an ISO date (YYYY-MM-DD).") from None


def _said(name: str) -> str:
    """The name of an old parameter in a 422 of its value: ``'field.<name>'``."""
    return f"'{FIELD_PREFIX}{name}'"


def filter_end(name: str, keys: Collection[str], words: bool = False,
               ) -> tuple[str, str | None]:
    """THE parser of one filter name: its key, and its end or word, or None.

    A key of *keys* wins over an end: a field whose key is ``Notes.has``
    stays that field. Else a name that ends in ``.from`` or ``.to`` is a
    range. With *words* (CRM-Q34-5, an org on ``CRM_MODULE_FIND_ORGS``), a
    name that ends in a word of :data:`FILTER_WORDS` is that word. Without
    *words*, ``Notes.has`` is a key, so it stays the 422 ``unknown_field``
    of before. A word with no key before it (``.has``) is no word, so its
    422 names the same key with the flag on or off. Pure."""
    if name not in keys:
        for end in RANGE_ENDS:
            if name.endswith(end):
                return name[: -len(end)], end
        for end in FILTER_WORDS if words else ():
            if name.endswith(end) and name[: -len(end)]:
                return name[: -len(end)], end
    return name, None


def _split(scope: FieldScope, name: str, words: bool = False) -> tuple[FieldRef, str | None]:
    """The field and the end of one filter name (:func:`filter_end`).
    A key word with no key field is the 422 ``no_key_field``. Task 3690: an
    unknown base is the 422 ``unknown_field`` of the base, so its hint names
    the field, not ``<key>.from``."""
    key, end = filter_end(name, scope.fields, words)
    return scope.ref(key), end


def _filter(scope: FieldScope, ref: FieldRef, end: str | None, k: str, v: str,
            value: str, also: Sequence[str] = (),
            ext: tuple[str, Any] | None = None,
            said: str | None = None) -> tuple[str, Any, dict[str, Any], str]:
    """One filter clause, its bound value, its bound keys and its FROM text.
    *also* holds the stored values that a text filter counts too
    (§18.16 part 6, :func:`text_matches`). *ext* is ``(bound name, Zoho
    id)`` of a lookup filter whose value is a Metorite id (task 3128,
    :func:`lookup_ids`). *said* names the value in a 422 of the value. None
    names the old parameter ``'field.<key>'`` (SEM-1b-2: a query leaf names
    itself). A word of :data:`FILTER_WORDS` builds in :func:`_word_filter`."""
    if end in FILTER_WORDS:
        return _word_filter(scope, ref, end, k, v, value, also, ext, said)
    x = ext[0] if ext is not None and ref.type == "lookup" and end is None else None
    clause, bound = _filter_value(scope, ref, end, k, v, value, also, x, said)
    named: dict[str, Any] = {}
    if ref.type == "lookup" and end is None and also:
        # SEM-3: the stored names that the value of the filter stands for.
        clause = f"({clause} OR {_by_names(_reads(scope.column), k, v, also, named)})"
    # CRM-Q34-11: a range on a text field that holds numbers reads the same
    # guarded number. Its `=` stays a text filter, as before.
    if ref.type in MEASURE_TYPES or (ref.text_number and end is not None):
        # Task 3690: a range compares the same guarded number as `=`. A value
        # that is no number is NULL, so no end of a range takes it.
        number, keys, source = _amount(scope.column, ref, k)
        operator = "=" if end is None else _OPERATORS[end]
        return f"{number} {operator} {clause}", bound, keys, source
    keys = {k: ref.key, **named}
    if x is not None and ext is not None:
        keys[x] = ext[1]
    return clause, bound, keys, _source_of(scope.column)


def _by_names(column: str, k: str, v: str, also: Sequence[str],
              keys: dict[str, Any]) -> str:
    """The arm of a lookup filter that counts the stored names of *also*
    (SEM-3, :func:`lookup_names`), with its bound list in *keys*. Each name
    is bound and compared as the read gave it, with no change of letter case.
    So the arm counts exactly the names that the answer states."""
    n = f"{v}_sn"
    keys[n] = sorted({str(x) for x in also if str(x)})
    return (f"btrim({_lookup_name(column, k)}, {_TEXT_TRIM}) "
            f"= ANY(CAST(:{n} AS text[]))")


def _decimal(name: str, value: str, said: str | None = None) -> str:
    """The bound text of a number filter value, or a 422 (``field.<name>``).
    The one guard of the value of ``=``, ``.from`` and ``.to``: a finite
    number of at most :data:`MAX_DIGITS` digits, below 10^:data:`MAX_EXPONENT`.
    *said* names the value in the 422 (SEM-1b-2: a query leaf names itself)."""
    said = said or _said(name)
    try:
        number = Decimal(value.strip())
    except InvalidOperation:
        raise _refuse(f"{said} must be a number.") from None
    if (not number.is_finite()
            or len(number.as_tuple().digits) > MAX_DIGITS
            or abs(number.adjusted()) > MAX_EXPONENT):
        raise _refuse(
            f"{said} must be a number of at most {MAX_DIGITS} "
            f"digits, below 10^{MAX_EXPONENT}.",
        )
    return str(number)


def _filter_value(scope: FieldScope, ref: FieldRef, end: str | None, k: str, v: str,
                  value: str, also: Sequence[str] = (),
                  x: str | None = None, said: str | None = None) -> tuple[str, Any]:
    """One filter clause and its bound value. A number gives only the right
    side of its clause: :func:`_filter` puts the number of :func:`_amount`
    on the left. A module filter reads the detoasted copy (task 3127)."""
    column = _reads(scope.column)
    if end is not None and (ref.type in MEASURE_TYPES or ref.text_number):
        # Task 3690: a number range. :func:`_filter` puts the number on the left.
        return f"CAST(:{v} AS numeric)", _decimal(ref.key + end, value, said)
    if end is not None:
        if ref.type not in DATE_TYPES:
            raise _refuse(
                f"'{ref.key}' is a {ref.type} field. A range takes a date or a number "
                f"field. The date and number fields of {scope.owner} are: "
                f"{scope.choices(DATE_TYPES + MEASURE_TYPES)}. "
                f"{_one_value_words(scope, ref.key, said is not None)}",
            )
        # CRM-Q25b: a datetime takes its day in the CRM zone, as its bucket.
        return (
            f"{_calendar_day(column, ref, k)} {_OPERATORS[end]} CAST(:{v} AS date)",
            _iso_date(ref.key + end, value, said),
        )
    if ref.type in DATE_TYPES:
        return (f"left({column} ->> :{k}, 10) = :{v}",
                _iso_date(ref.key, value, said).isoformat())
    if ref.type in MEASURE_TYPES:
        return f"CAST(:{v} AS numeric)", _decimal(ref.key, value, said)
    if ref.type == "boolean":
        word = value.strip().lower()
        if word not in ("true", "false"):
            raise _refuse(f"{said or _said(ref.key)} must be true or false.")
        return f"{column} ->> :{k} = :{v}", word
    if ref.type == "lookup":
        # Task 3128: a Metorite id of the target record also matches the
        # Zoho id that the lookup stores, bound as :x.
        by_id = f" OR {_lookup_id(column, k)} = :{x}" if x else ""
        return (
            f"({_lookup_id(column, k)} = :{v} OR {column} -> :{k} ->> 'name' = :{v}{by_id})",
            value,
        )
    # A picklist, a text and each other type match the text. A multiselect
    # holds a JSON array, and the array arm matches one of its options.
    # WS-53 §18.16 part 6: in any case, and each stored variant in *also*.
    # The CASE keeps the array read off a value that is no array.
    # Task 4377: Postgres lowers and trims both sides. Each value is bound as
    # it is, so a value that the answer states is counted. It is bound in its
    # Python form too (`_folded`), because Python lowers the dotted capital I
    # and a last capital sigma in another way and trims more spaces, and a
    # field with no stated values matched by that form before.
    wanted = sorted({form for x in (value, *also) if _folded(x)
                     for form in (str(x), _folded(x))})
    # `IN (SELECT ...)`, so Postgres hashes the values once for each statement.
    side = (f"(SELECT lower(btrim(agf_w, {_TEXT_TRIM})) "
            f"FROM unnest(CAST(:{v} AS text[])) AS agf_w)")
    return (
        f"(lower(btrim({column} ->> :{k}, {_TEXT_TRIM})) IN {side} OR "
        f"CASE WHEN jsonb_typeof({column} -> :{k}) = 'array' THEN EXISTS (SELECT 1 FROM "
        f"jsonb_array_elements_text({column} -> :{k}) agf_e "
        f"WHERE lower(btrim(agf_e, {_TEXT_TRIM})) IN {side}) ELSE false END)",
        wanted or [""],
    )


def _folded(text_value: Any) -> str:
    """A filter value as the text clause compares it: trimmed, lower case."""
    return str(text_value or "").strip().lower()


# ── The filter words (CRM-Q34-5, crm_platform.md §18.17) ────────────────────
#
# For an org on CRM_MODULE_FIND_ORGS, a module filter also takes
# ``field.<key>.has``, ``.starts``, ``.not``, ``.in`` and ``.empty``.
# :func:`filter_end` parses each word, and :func:`_word_filter` builds it.
# The module total and the module list both reach it through
# :func:`module_where`, so they count the same records.
#
# * ``.has`` and ``.starts``: part of the text, in any case (``ILIKE``).
#   :func:`like_pattern` escapes ``%``, ``_`` and ``\``. A lookup reads the
#   name of its target, never the id. A JSON object of a text field reads
#   its name, as ``q`` does, so the JSON text never matches.
# * ``.not``: the exact negation of ``=``, so a record with no value matches.
# * ``.in=a,b``: one of the values (``core.in_parts``), each as ``=`` takes it.
# * ``.empty=true|false``: no value, or a value (:func:`_blank`). A number
#   field reads each value that is no plain number as empty.
# * Every key and every value is bound.


def _word_refusal(scope: FieldScope, ref: FieldRef, end: str, allowed: Sequence[str],
                  said: str | None) -> HTTPException:
    """The 422 of a word that the type of *ref* does not take. It names
    each word that the field takes, so the next call can pick one."""
    word = scope.filter_word(ref.key)
    kinds = ", ".join(f"{word}{w}" if w else f"{word}=<value>" for w in allowed[:-1])
    return _refuse(
        f"{said or _said(ref.key + end)} does not work: '{ref.key}' is a {ref.type} "
        f"field. It takes {kinds} and {word}{allowed[-1]}.")


def _allowed_words(ref: FieldRef) -> tuple[str, ...] | None:
    """The words that *ref* takes, or None for every word."""
    if ref.type in MEASURE_TYPES or ref.parts:
        return NUMBER_WORDS
    if ref.type in DATE_TYPES:
        return DATE_WORDS
    if ref.type == "boolean":
        return BOOLEAN_WORDS
    return None


def _words_value(name: str, value: str, said: str | None, end: str) -> list[str]:
    """The values of ``.in`` (:func:`core.in_parts`), or a 422: none, or
    more than :data:`IN_VALUES_MAX`."""
    from gateway.routes.crm.core import MAX_Q_CHARS, in_parts

    parts = in_parts(value)
    if not parts:
        raise _refuse(f"{said or _said(name + end)} needs at least one value, as a,b.")
    if len(parts) > IN_VALUES_MAX:
        raise _refuse(f"{said or _said(name + end)} takes at most {IN_VALUES_MAX} values.")
    if any(len(part) > MAX_Q_CHARS for part in parts):
        raise _refuse(
            f"{said or _said(name + end)} takes values of at most {MAX_Q_CHARS} characters.")
    return parts


def _blank(column: str, p: str, nv: str) -> str:
    """True when the field holds no value: a missing key, a JSON null, a
    string that trims to one of the bound words *nv*, or an empty JSON list.
    ``.empty`` on a text field always binds ``[""]``, also for a text field
    that holds numbers. Never NULL. The CASE keeps the length off a value that
    is no list."""
    return (
        f"({_no_value(column, p, nv)} OR CASE WHEN jsonb_typeof({column} -> :{p}) = "
        f"'array' THEN jsonb_array_length({column} -> :{p}) = 0 ELSE false END)"
    )


def _word_filter(scope: FieldScope, ref: FieldRef, end: str, k: str, v: str, value: str,
                 also: Sequence[str], ext: tuple[str, Any] | None,
                 said: str | None) -> tuple[str, Any, dict[str, Any], str]:
    """One filter clause of a word of :data:`FILTER_WORDS` (CRM-Q34-5), with
    the return of :func:`_filter`. *also* and *ext* are those of ``=``: the
    stored variants of a text value, and the Zoho id of a lookup (a list of
    them for ``.in``)."""
    from gateway.routes.crm.core import MAX_Q_CHARS

    allowed = _allowed_words(ref)
    if allowed is not None and end not in allowed:
        raise _word_refusal(scope, ref, end, allowed, said)
    column = _reads(scope.column)
    source = _source_of(scope.column)
    keys: dict[str, Any] = {k: ref.key}
    number = ref.type in MEASURE_TYPES or bool(ref.parts)
    if end == ".not":
        # The exact negation of `=`: a record where `=` is NULL matches too.
        # A 422 of the value names `field.<key>.not`, not `field.<key>`.
        clause, bound, keys, source = _filter(scope, ref, None, k, v, value, also, ext,
                                              said or _said(ref.key + end))
        return f"NOT coalesce(({clause}), false)", bound, keys, source
    if end == ".empty":
        word = value.strip().lower()
        if word not in ("true", "false"):
            raise _refuse(f"{said or _said(ref.key + end)} must be true or false.")
        if number:
            amount, keys, source = _amount(scope.column, ref, k)
            return f"(({amount}) IS NULL) = CAST(:{v} AS boolean)", word == "true", keys, source
        # ONE meaning on a text field, whatever else the call reads: only a
        # blank text is empty. NA and `-` are no value only for the number
        # read of CRM-Q34-11 (`_amount` above), never for `.empty`.
        keys[f"{v}_nv"] = [""]
        return (f"({_blank(column, k, f'{v}_nv')}) = CAST(:{v} AS boolean)",
                word == "true", keys, source)
    if end == ".in":
        parts = _words_value(ref.key, value, said, end)
        if number:
            amount, keys, source = _amount(scope.column, ref, k)
            wanted = list(dict.fromkeys(_decimal(ref.key + end, p, said) for p in parts))
            return f"{amount} = ANY(CAST(:{v} AS numeric[]))", wanted, keys, source
        if ref.type in DATE_TYPES:
            days = list(dict.fromkeys(_iso_date(ref.key + end, p, said).isoformat()
                                      for p in parts))
            return f"left({column} ->> :{k}, 10) = ANY(CAST(:{v} AS text[]))", days, keys, source
        if ref.type == "lookup":
            ids = list(ext[1]) if ext is not None and isinstance(ext[1], list) else []
            by_id = f" OR {_lookup_id(column, k)} = ANY(CAST(:{ext[0]} AS text[]))" if (
                ext is not None and ids) else ""
            if by_id and ext is not None:
                keys[ext[0]] = ids
            by_name = f" OR {_by_names(column, k, v, also, keys)}" if also else ""
            return (f"({_lookup_id(column, k)} = ANY(CAST(:{v} AS text[])) OR "
                    f"{column} -> :{k} ->> 'name' = ANY(CAST(:{v} AS text[]))"
                    f"{by_id}{by_name})",
                    parts, keys, source)
        # A picklist, a text and each other type: the clause of `=`, with
        # each value and its stored variants.
        return _filter(scope, ref, None, k, v, parts[0], (*parts[1:], *also), None,
                       said or _said(ref.key + end))
    # `.has` and `.starts`: part of the text, in any case. The escape of
    # like_pattern makes each `%`, `_` and `\` literal.
    text_value = value.strip()
    if not text_value:
        raise _refuse(f"{said or _said(ref.key + end)} needs some text.")
    if len(text_value) > MAX_Q_CHARS:
        raise _refuse(f"{said or _said(ref.key + end)} takes at most {MAX_Q_CHARS} characters.")
    pattern = like_pattern(text_value, starts=end == ".starts")
    if ref.type == "lookup":
        return (f"(CASE WHEN jsonb_typeof({column} -> :{k}) = 'object' THEN "
                f"btrim({_name_text(f'{column} -> :{k}')}) ILIKE :{v} ELSE false END)",
                pattern, keys, source)
    return (
        f"(btrim({_text_value(column, k)}) ILIKE :{v} OR "
        f"CASE WHEN jsonb_typeof({column} -> :{k}) = 'array' THEN EXISTS (SELECT 1 FROM "
        f"jsonb_array_elements({column} -> :{k}) agf_e WHERE btrim(CASE jsonb_typeof(agf_e) "
        "WHEN 'string' THEN agf_e #>> '{}' WHEN 'number' THEN agf_e #>> '{}' "
        f"WHEN 'object' THEN {_name_text('agf_e')} END) ILIKE :{v}) ELSE false END)",
        pattern, keys, source)


# ── The filter words of a core list (CRM-UI-1g, crm_platform.md §21) ───────
#
# For an org on CRM_CORE_FILTER_WORDS_ORGS, the custom field filter of the
# lists of leads, deals, contacts and organizations also takes
# ``custom.<key>.has``, ``.starts``, ``.not``, ``.empty``, ``.from`` and
# ``.to``. ``core.extra_filters`` parses each name with :func:`filter_end`,
# and :func:`core_word_filter` builds its clause. ``=`` and ``.in`` keep the
# clauses of ``core.custom_value_clauses``, byte for byte.
#
# * ``.has``, ``.starts``, ``.empty``, ``.from`` and ``.to`` build through
#   :func:`_filter`, over the ``custom`` column. No detoast join, no stored
#   variants and no lookup ids.
# * ``.not`` is the negation of the exact ``=`` clause of the core list, so a
#   record with no value matches.
# * Every key and every value is bound.

#: The words of a core custom filter: the words of CRM-Q34-5 with no ``.in``.
#: ``.in`` stays the clause of ``core.custom_value_clauses``.
CORE_WORDS: tuple[str, ...] = (".has", ".starts", ".from", ".to", ".not", ".empty")
#: The words of a text, a select, a lookup, a multiselect and each other type
#: that is no number, date or boolean. The core list never reads a text
#: field as numbers, so a text field takes no range.
CORE_TEXT_WORDS: tuple[str, ...] = (".has", ".starts", ".not", ".empty")
#: The prefix of each bound name of a core word: ``cwk<n>`` and ``cwv<n>``.
#: No ``ck``, ``cv``, ``q<n>``, ``r<n>``, ``n<n>`` or ``agf_`` name of a
#: list statement starts with it.
CORE_WORD_PREFIX = "cw"
#: The order of the words in a 422, with ``.in``, which each core field takes.
_CORE_SAID_ORDER: tuple[str, ...] = (".has", ".starts", ".from", ".to", ".not", ".in",
                                     ".empty")


def core_words(ref: FieldRef) -> tuple[str, ...]:
    """The words of :data:`CORE_WORDS` that *ref* takes. The types are those
    of :func:`_allowed_words`: a number and a date take ``.from``, ``.to``,
    ``.not`` and ``.empty``, and a boolean takes ``.not`` and ``.empty``.
    Each other type takes :data:`CORE_TEXT_WORDS`."""
    allowed = _allowed_words(ref)
    if allowed is None:
        return CORE_TEXT_WORDS
    return tuple(w for w in allowed if w in CORE_WORDS)


def core_word_name(name: str, known: Collection[str]) -> tuple[str, str] | None:
    """The key and the word of a core filter name ``<key><word>``, or None
    when *name* is no word of :data:`CORE_WORDS` (CRM-UI-1g).

    THE parse of a word, for the list (``core._parse_custom``) and for a
    saved view (``views``). *known* holds each custom key of the entity, a
    retired one too. A known key wins over a word, so a key ``Notes.has``
    stays a key. A word with no key before it is no word. ``.in`` is no
    word here, so it keeps the clause of ``core.custom_value_clauses``. Pure."""
    key, end = filter_end(name, known, words=True)
    if end in CORE_WORDS and key:
        return key, end
    return None


def core_word_clause(scope: FieldScope, key: str, end: str, value: str,
                     index: int) -> tuple[str, dict[str, Any]]:
    """THE check and clause of one core word ``custom.<key><end>=<value>``
    (CRM-UI-1g). The list builds its clause with it, and a saved view checks
    each stored word with it. A key that is not in *scope* (gone or retired)
    is a 422. :func:`core_word_filter` refuses a word that the type does not
    take and a value that does not fit the type. Pure."""
    ref = scope.fields.get(key)
    if ref is None:
        raise HTTPException(
            status_code=422,
            detail=f"'{key}{end}' is not a custom field of {scope.owner}.",
        )
    with naming(scope, ref):
        return core_word_filter(scope, ref, end, value, index)


def core_word_zone(ref: FieldRef, end: str) -> bool:
    """True when the clause of *end* on *ref* reads :data:`ZONE_PARAM`: a
    range on a datetime field. The caller binds the zone of
    :func:`crm_zone`."""
    return ref.type == "datetime" and end in RANGE_ENDS


def core_word_filter(scope: FieldScope, ref: FieldRef, end: str, value: str,
                     index: int) -> tuple[str, dict[str, Any]]:
    """The clause of ``custom.<key><end>=<value>`` on a core list, and its
    bound values (CRM-UI-1g). *index* numbers the bound names
    (:data:`CORE_WORD_PREFIX`). A word that the type does not take is a 422
    that names each word the field takes, as ``custom.<key>``. A 422 of the
    value names ``custom.<key><end>``. Pure."""
    if scope.column != CORE_COLUMN:
        raise ValueError("field_sql: core_word_filter reads the custom column only")
    said = f"'{scope.filter_word(ref.key)}{end}'"
    taken = core_words(ref)
    if end not in taken:
        words = ("", *(w for w in _CORE_SAID_ORDER if w == ".in" or w in taken))
        raise _word_refusal(scope, ref, end, words, said)
    k, v = f"{CORE_WORD_PREFIX}k{index}", f"{CORE_WORD_PREFIX}v{index}"
    if end == ".not":
        from gateway.routes.crm.core import custom_exact_clause

        return (f"NOT coalesce({custom_exact_clause(scope.column, k, v)}, false)",
                {k: ref.key, v: value})
    clause, bound, keys, source = _filter(scope, ref, end, k, v, value, said=said)
    if source:
        raise ValueError("field_sql: a core word reads no detoast join")
    return clause, {**keys, v: bound}


#: §18.16 part 6: the types whose filter value counts its stored variants.
ALIAS_TYPES: tuple[str, ...] = ("text", "select")
#: The most distinct values that one alias read takes. It is a guard of
#: memory, far above the largest field that a read has met (32,098 values,
#: task 4339). A read that passes it counts no short form.
ALIAS_VALUES = 100_000


async def text_matches(db: Any, org: str, scope: FieldScope, module: str,
                       pairs: Sequence[tuple[str, str]]) -> dict[int, list[str]]:
    """The stored values that each text filter of *pairs* counts, by the
    index of the pair (WS-53 §18.16 part 6): the value in each case, and its
    short forms, from the distinct values of the field
    (``crm_sync.terms.value_matches``). One grouped statement for each text
    filter, in the caller's tenant session. A range and each other type
    take none.

    CRM-Q34-5: ONE read for each key. The values of an ``.in`` are each a
    pair of the probe (:func:`filter_probe`), and they share the read.

    Task 4339: the read takes EVERY distinct value, because a short form is
    sure only when each stored value was seen. The values are folded once for
    each key, in a thread, off the event loop."""
    import asyncio

    from gateway.crm_sync.terms import value_index, value_matches

    out: dict[int, list[str]] = {}
    read: dict[str, Any] = {}
    for index, (name, value) in enumerate(pairs):
        ref = scope.fields.get(name)
        if ref is None or ref.type not in ALIAS_TYPES or ref.parts or not str(value).strip():
            continue
        if ref.key not in read:
            found = await value_counts(db, org, module, ref.key, ALIAS_VALUES + 1)
            read[ref.key] = await asyncio.to_thread(
                value_index, found[:ALIAS_VALUES], complete=len(found) <= ALIAS_VALUES)
        out[index] = await asyncio.to_thread(value_matches, str(value), read[ref.key])
    return out


# ── A lookup filter by a Metorite id (task 3128) ────────────────────────────

#: The shape of a Metorite record id. A Zoho id is digits, so it never has it.
_UUID_TEXT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

#: The Zoho id of ONE record of a mirrored module, by its Metorite id. The
#: org, the module and the id are bound, and RLS holds the session too.
_LOOKUP_ID_SQL = (
    "SELECT ext_id FROM crm_module_records WHERE organization_id = CAST(:agf_org AS uuid) "
    f"AND module = :{_MODULE} AND {NOT_SALESFORCE} AND id = CAST(:agf_id AS uuid)"
)

#: CRM-Q34-1: the Zoho id of ONE core record, by its Metorite id, for a
#: lookup whose target is a core entity (``Contacts``, ``Accounts``,
#: ``Leads``, ``Deals``). Each table name comes from
#: ``modules.KNOWN_TARGETS``, the one map that ``resolve_links`` reads, and
#: never from the caller. The org and the id are bound, and RLS holds the
#: session too. A Native record has no Zoho id, so it finds nothing.
_CORE_LOOKUP_ID_SQL: dict[str, str] = {
    module: (
        f"SELECT ext_id FROM {entity.table} WHERE organization_id = "
        "CAST(:agf_org AS uuid) AND id = CAST(:agf_id AS uuid)"
    )
    for module, entity in KNOWN_TARGETS.items()
}


def lookup_targets(scope: FieldScope, pairs: Sequence[tuple[str, str]],
                   ) -> dict[int, tuple[str, str]]:
    """``index → (lookup module, Metorite id)`` for each filter of *pairs* on
    a ``lookup`` field whose value has the shape of a Metorite id. The
    module comes from the field definition (``lookup_module``), never from
    the caller. Pure, so the hermetic tests call it."""
    out: dict[int, tuple[str, str]] = {}
    for index, (name, value) in enumerate(pairs):
        ref = scope.fields.get(name)
        ident = str(value or "").strip()
        if (ref is None or ref.type != "lookup" or not ref.lookup_module
                or not _UUID_TEXT.match(ident)):
            continue
        out[index] = (ref.lookup_module, ident.lower())
    return out


async def lookup_ids(db: Any, org: str, scope: FieldScope,
                     pairs: Sequence[tuple[str, str]]) -> dict[int, str]:
    """The Zoho id of each lookup filter whose value is a Metorite id of a
    record of the lookup's module (task 3128). The chat finds a record with
    ``crm_list_module_records`` and sends its Metorite id, while the stored
    lookup holds the Zoho id. One read by primary key for each such filter,
    in the caller's tenant session. An id of another module or another org
    finds nothing, and the filter then matches as before.

    CRM-Q34-1: a lookup whose target is a core entity reads the core table
    of :data:`_CORE_LOOKUP_ID_SQL`. Before, it read the module records, found
    nothing, and the total was a silent zero."""
    out: dict[int, str] = {}
    for index, (module, ident) in lookup_targets(scope, pairs).items():
        core = _CORE_LOOKUP_ID_SQL.get(module)
        ext = (await db.execute(text(core or _LOOKUP_ID_SQL), {
            "agf_org": str(org), "agf_id": ident,
            **({} if core else {_MODULE: module}),
        })).scalar()
        if ext:
            out[index] = str(ext)
    return out


def filter_probe(scope: FieldScope, pairs: Sequence[tuple[str, str]], words: bool = False,
                 ) -> tuple[list[tuple[str, str]], list[tuple[int, ...]]]:
    """The pairs that :func:`text_matches` and :func:`lookup_ids` read, and
    the probe indices of each pair (CRM-Q34-5). Pure.

    Without *words* the probe IS *pairs*, and pair ``i`` owns probe ``i``,
    so each call of before reads the same. With *words*, ``.not`` reads its
    key and value, as ``=`` does, and ``.in`` reads its key once for each
    value, so both count the same variants and ids as ``=``. Each other
    word and each range reads nothing (an empty key)."""
    if not words:
        return list(pairs), [(i,) for i in range(len(pairs))]
    probe: list[tuple[str, str]] = []
    owners: list[tuple[int, ...]] = []
    for name, value in pairs:
        key, end = filter_end(name, scope.fields, True)
        if end is None:
            parts = [(name, value)]
        elif end == ".not":
            parts = [(key, value)]
        elif end == ".in":
            # The limits of `.in` refuse here, before any read of the values.
            parts = [(key, part) for part in _words_value(key, value, None, end)]
        else:
            parts = [("", value)]
        owners.append(tuple(range(len(probe), len(probe) + len(parts))))
        probe.extend(parts)
    return probe, owners


def word_names(scope: FieldScope, pairs: Sequence[tuple[str, str]],
               words: bool = False) -> list[str]:
    """Each filter name of *pairs* that :func:`filter_end` reads as a word
    of :data:`FILTER_WORDS` (CRM-Q34-5), in order. The answer names them,
    so the tool words a filter only when the route read it as a word. A key
    of the scope wins, so ``Notes.has`` of a real field is never here."""
    return [name for name, _value in pairs
            if filter_end(name, scope.fields, words)[1] in FILTER_WORDS]


def matched_values(pairs: Sequence[tuple[str, str]], owners: Sequence[tuple[int, ...]],
                   matches: Mapping[int, Sequence[str]]) -> dict[str, list[str]]:
    """Each filter name of *pairs* → the stored values that it counted (the
    ``matched`` of the answer, §18.16 part 6). An ``.in`` joins the values
    of its parts, each once (CRM-Q34-5). Without words, it is the map of
    before: one entry for each pair with matches, in order."""
    out: dict[str, list[str]] = {}
    for index, (name, _value) in enumerate(pairs):
        mine = [j for j in owners[index] if j in matches]
        if not mine:
            continue
        found = [m for j in mine for m in matches[j]]
        out[name] = list(dict.fromkeys(found)) if len(owners[index]) > 1 else list(found)
    return out


def module_where(
    scope: FieldScope, module: str, pairs: list[tuple[str, str]], *, zone: str,
    matches: Mapping[int, Sequence[str]] | None = None,
    ids: Mapping[int, str] | None = None,
    words: bool = False,
) -> WhereSql:
    """The WHERE clause of one module: the module, and each field filter.

    Each name is checked against *scope* first, so an unknown name is a 422
    before any statement runs. A range on a datetime field reads *zone*,
    the CRM zone (CRM-Q25b). *ids* holds the Zoho id of each lookup filter
    whose value is a Metorite id (task 3128, :func:`lookup_ids`).

    CRM-Q34-5: with *words* (``CRM_MODULE_FIND_ORGS``), a name may end in a
    word of :data:`FILTER_WORDS`. *matches* and *ids* are keyed by the probe
    of :func:`filter_probe`. Without words, the probe is *pairs*, so the SQL
    is the SQL of before, to the byte.
    """
    clauses = [f"module = :{_MODULE}", NOT_SALESFORCE]
    params: dict[str, Any] = {_MODULE: module, ZONE_PARAM: zone}
    sources: list[str] = []
    _probe, owners = filter_probe(scope, pairs, words)
    for index, (name, value) in enumerate(pairs):
        ref, end = _split(scope, name, words)
        k, v = f"agf_k{index}", f"agf_v{index}"
        mine = owners[index]
        found = [ids[j] for j in mine if ids and j in ids]
        ext = (f"agf_x{index}", found if end == ".in" else found[0]) if found else None
        also = [m for j in mine for m in (matches or {}).get(j, ())]
        with naming(scope, ref):
            clause, bound, keys, source = _filter(scope, ref, end, k, v, value, also, ext)
        clauses.append(clause)
        params.update(keys)
        params[v] = bound
        sources.append(source)
    return WhereSql(sql=" WHERE " + " AND ".join(clauses), params=params,
                    source=from_source(*sources))


# ── A word for a field links before the 422 (SEM-2b) ───────────────────────
#
# Spec: ``project-docs/specs/semantic_model.md`` §5 step 3 and §10.2 row
# SEM-2b. A model writes the label, or the org's term, where a key belongs.
# The server links it to one stored key, once, before any reader of a name
# runs. So the spelling counts, the date checks and the answer read the key,
# and no reader sees the word. A word that two fields share is a refusal that
# names their keys. The pure ladder is ``crm_sync.terms.link_field``.


@dataclass(frozen=True)
class LinkedWord:
    """One word that the server linked: the word of the caller, the stored
    key that it reads, and the step of ``terms.link_field`` that decided."""

    word: str
    key: str
    step: str


@dataclass(frozen=True)
class LinkedNames:
    """The names of one module read after :func:`link_names`. With nothing to
    link, each one is the object that the caller gave."""

    field: str | None
    fields: str | None
    group_field: str | None
    group_field2: str | None
    pairs: list[tuple[str, str]]
    nodes: tuple[QueryNode, ...] | None
    linked: tuple[LinkedWord, ...] = ()


def linkable(scope: FieldScope) -> list[FieldRef]:
    """The fields of *scope* that a word may link to: each stored field that
    the org does not hide. A key word and a sum are aliases, so they are left
    out."""
    return [r for k, r in scope.fields.items()
            if k not in KEY_WORDS and not r.parts and r.visible]


def _ambiguous(scope: FieldScope, word: str, found: Any) -> HTTPException:
    """The 422 of a word that two or more fields share: their keys, at most
    ``terms.MAX_CANDIDATES``. The server never picks one."""
    named = ", ".join(_named(k, scope.fields[k].label) for k in found.keys)
    if found.more > 0:
        named += f", and {found.more} more"
    return HTTPException(status_code=422, detail={
        "code": "ambiguous_field",
        "message": f"{_quoted(word)} names more than one field of {scope.owner}: {named}. "
                   "Give one of these keys.",
        "key": word, "keys": list(found.keys),
    })


def _term_not_ready(word: str) -> HTTPException:
    """The 422 of a word that an admin set as a term, while the check of its
    fields is not ready. A link without that check could read another field
    than the term route, so the total would depend on a cache. Nothing is
    picked."""
    return HTTPException(status_code=422, detail={
        "code": "term_not_ready",
        "message": f"A CRM admin set the field for {_quoted(word)}, and the check of "
                   f"its fields is not ready. Give term={_quoted(word)} for this "
                   "figure, or give the field key.",
        "key": word,
    })


def _term_hidden(word: str) -> HTTPException:
    """The 422 of a word that an admin set to a field that the org hides. The
    word never falls to another field with that label, because the term route
    reads the admin's field. The refusal names no hidden field."""
    return HTTPException(status_code=422, detail={
        "code": "term_field_hidden",
        "message": f"A CRM admin set {_quoted(word)} to a field that is hidden here. "
                   "Give the key of the field that the member means.",
        "key": word,
    })


def _term_shared(word: str) -> HTTPException:
    """The 422 of a word that shares the term id of an admin's answer, while
    the link cannot take that answer for it. The term route would read the
    answer, so no other field is picked."""
    return HTTPException(status_code=422, detail={
        "code": "term_shared_name",
        "message": f"A CRM admin set a figure with a name like {_quoted(word)}. "
                   "Give the key of the field that the member means.",
        "key": word,
    })


async def _term_inputs(
    db: Any, org: str, scope: FieldScope, module: str, words: Sequence[str],
) -> tuple[Mapping[str, str] | None, Mapping[str, float] | None,
           Mapping[str, Sequence[str]] | None]:
    """The admin's term answers, the fills and the cached GST evidence of
    *module*, for ``terms.link_field``, or three ``None``. Only an org on
    ``CRM_QUESTIONS_ORGS``. A word whose term id has an answer must be the
    word that the admin was asked about (``terms.same_term``) and a word that
    ``link_field`` reads as a term, else it is the 422 :func:`_term_shared`.
    An answer that names a hidden field of *scope* is the 422
    :func:`_term_hidden`. The fills and the evidence are read only when one of
    *words* has an answer that names a field of *scope*. The evidence comes
    from its cache only, because a fresh check is a long read. With no
    evidence there, such a word is the 422 :func:`_term_not_ready`."""
    from gateway.crm_sync import runs
    from gateway.crm_sync.questions import QUESTIONS_ROW
    from gateway.crm_sync.terms import same_term, term_answer, term_id, term_state
    from gateway.routes.crm.flags import questions_allowed

    if not org or not questions_allowed(org):
        return None, None, None
    cursors = await runs.read_cursors(db, org, QUESTIONS_ROW)
    state = term_state(getattr(cursors.get(QUESTIONS_ROW), "state", None))
    answers = state.answers
    shown = {r.key for r in linkable(scope)}
    answered: list[str] = []
    for word in words:
        qid = term_id(module, word.strip())
        key = answers.get(qid)
        if key not in scope.fields:
            continue
        if not same_term(state.asked.get(qid, {}).get("word"), word):
            raise _term_shared(word)
        if key not in shown:
            raise _term_hidden(word)
        if term_answer(answers, module, word) is None:
            raise _term_shared(word)
        answered.append(word)
    if not answered:
        return None, None, None
    from gateway.routes.crm.catalogue import _load
    from gateway.routes.crm.questions import cached_evidence

    evidence = await cached_evidence(org, module)
    if evidence is None:
        raise _term_not_ready(answered[0])
    _mode, sources, _roles, _others = await _load(db, org, only=module, core_counts=False)
    src = next((s for s in sources if s.module == module), None)
    if src is None:
        raise _term_not_ready(answered[0])
    return answers, src.fills, evidence


def _duplicate_filter(first: str, second: str, key: str) -> HTTPException:
    """The 422 of two filter names that read one field. The answer keys its
    counted values by the field, so it could show one filter and hide the
    other."""
    return HTTPException(status_code=422, detail={
        "code": "duplicate_filter",
        "message": f"{_quoted(first)} and {_quoted(second)} both read the filter "
                   f"{_quoted(key)}. Give one filter for it.",
        "key": key,
    })


async def link_names(
    db: Any, org: str, scope: FieldScope, module: str, *, field: str | None,
    fields: str | None, group_field: str | None, group_field2: str | None,
    pairs: list[tuple[str, str]], nodes: tuple[QueryNode, ...] | None,
    words: bool = False,
) -> LinkedNames:
    """Each name of one module read that is no key of *scope*, linked to one
    stored key: *field*, each key of *fields*, the two group fields, the base
    of each filter name of *pairs* (:func:`filter_end`) and each leaf key of
    *nodes*. Without ``scope.linking``, or with every name a key, nothing
    changes and no statement runs. A word that two fields share is the 422
    ``ambiguous_field``. A word that links to none stays, so the checks after
    this give its 422 ``unknown_field``."""
    unchanged = LinkedNames(field, fields, group_field, group_field2, pairs, nodes)
    if not scope.linking:
        return unchanged
    from gateway.crm_sync.terms import link_field

    split = [k.strip() for k in str(fields).split(SPLIT_JOIN)] if fields else []
    ends = [filter_end(name, scope.fields, words) for name, _value in pairs]
    names = [field, *split, group_field, group_field2, *(base for base, _end in ends),
             *(leaf.key for node in nodes or () for leaf in node)]
    # A key word (``@x``) and a sum of keys (``a+b``) are no word.
    wanted = list(dict.fromkeys(
        n for n in names if n and n not in scope.fields and not n.startswith("@")
        and "+" not in n))
    if not wanted:
        return unchanged
    answers, fills, evidence = await _term_inputs(db, org, scope, module, wanted)
    pool = linkable(scope)
    found: dict[str, str] = {}
    linked: list[LinkedWord] = []
    for word in wanted:
        link = link_field(pool, word, module=module, answers=answers, fills=fills,
                          evidence=evidence)
        if link.linked:
            found[word] = link.keys[0]
            linked.append(LinkedWord(word.strip(), link.keys[0], link.step))
        elif link.step == "ambiguous":
            raise _ambiguous(scope, word, link)
    if not found:
        return unchanged

    def swap(name: str | None) -> str | None:
        return found.get(name, name) if name else name

    renamed = [found[base] + (end or "") if base in found else name
               for (name, _value), (base, end) in zip(pairs, ends, strict=True)]
    for (name, _value), new in zip(pairs, renamed, strict=True):
        twins = [n for (n, _v), r in zip(pairs, renamed, strict=True) if r == new and n != name]
        if new != name and twins:
            raise _duplicate_filter(name, twins[0], new)
    return LinkedNames(
        field=swap(field),
        fields=SPLIT_JOIN.join(swap(k) or "" for k in split) if fields else fields,
        group_field=swap(group_field), group_field2=swap(group_field2),
        pairs=[(new, value) for new, (_name, value) in zip(renamed, pairs, strict=True)],
        nodes=tuple(tuple(replace(leaf, key=found[leaf.key]) if leaf.key in found else leaf
                          for leaf in node) for node in nodes) if nodes else nodes,
        linked=tuple(linked),
    )


def field_filter_refusal() -> HTTPException:
    """The 422 of ``field.<key>`` on a module list for an org that is not on
    ``CRM_MODULE_FIND_ORGS`` (CRM-Q34-4). The list never drops a filter in
    silence: a dropped filter reads as a list of the right records."""
    return _refuse(
        "This module list takes no field.<key> filter. For a total, use "
        "crm_aggregate with field_filters. For a list, filter by owner or q.")


async def module_field_where(
    db: Any, module: str, pairs: list[tuple[str, str]],
) -> WhereSql:
    """The WHERE of the ``field.<key>`` filters of a module LIST (CRM-Q34-4).

    The same three calls as the module total (``aggregate._read``): the text
    matches, the lookup ids and :func:`module_where`, so a list and a total
    with the same filters hold the same records. Fence:
    ``tests/unit/test_crm_module_records_r8.py``. The caller names the module
    from the mirrored set, and RLS holds the session (R5)."""
    from gateway.routes.crm.core import current_tenant
    from gateway.routes.crm.flags import module_find_allowed

    org = str(current_tenant())
    scope = await module_scope(db, module)
    zone = await crm_zone(db, current_tenant())
    # CRM-Q34-5: the filter words, read by the same probe as the total.
    words = module_find_allowed(current_tenant())
    probe, _owners = filter_probe(scope, pairs, words)
    matches = await text_matches(db, org, scope, module, probe)
    ids = await lookup_ids(db, org, scope, probe)
    matches.update(await lookup_names(db, org, scope, module, probe, ids))
    return module_where(scope, module, pairs, zone=zone, matches=matches, ids=ids,
                        words=words)


# ── One query (WS-SEM SEM-1b-1, semantic_model.md §5.1) ─────────────────────
#
# For an org on SEMANTIC_MODEL_ORGS, a module total takes ``query``: a JSON
# list of nodes joined by AND. A node is a leaf ``{"field", "op", "value"}``
# or a group ``{"any": [leaf, ...]}`` of 2 to 8 leaves (OR), one level deep.
# The shape check is the shared one of ``acb_common.studio_query``
# (:func:`check_store_shape`). The CRM keeps its own value rules, and this is
# its compiler. Fences: ``tests/unit/test_crm_query_grammar.py`` and its
# ``_r8`` file.
#
# * **One builder.** Each leaf is ONE call of :func:`_filter`, the builder of
#   each old ``field.<key>`` filter. So a leaf of ``eq``, ``gte`` or ``lte``
#   builds the clause of ``field.<key>``, ``.from`` or ``.to`` (:data:`LOWERED`),
#   and the lowering changes no total.
# * **ZONE.** A range on a datetime compares its day in the CRM zone
#   (:func:`_calendar_day`), as the old range does.
# * **MONEY.** A number type compares the guarded :func:`_amount` with the
#   value of :func:`_decimal`. A JSON number and a numeric string give the
#   same bound text. A bool is refused. A stored "NA" is no value.
# * **SPELLING.** ``eq`` on a text or a select counts each stored variant
#   (:func:`text_matches`), and a lookup by a Metorite id also matches its
#   Zoho id (:func:`lookup_ids`), as the old filter does.
# * **KEY SPELLING.** A key resolves through :meth:`FieldScope.ref`, with the
#   key words and the near-field hint. No Studio key pattern applies.
# * Every key and every value is a bound parameter.

#: The ops of a CRM query in this slice. ``in`` expands to an ``any`` group
#: of ``eq`` leaves. The order is the order that a refusal names them in.
QUERY_OPS: tuple[str, ...] = ("eq", "in", "gte", "lte", "gt", "lt")
#: The ops of the grammar that wait for SEM-1b-2. Each is a 422
#: ``query_op_not_allowed`` that names :data:`QUERY_OPS`.
DEFERRED_OPS: tuple[str, ...] = ("ne", "is_empty", "contains", "matches")
#: The most characters of the ``query`` text.
QUERY_CHARS_MAX = 4000
#: The most leaves of one query, after each ``in`` expands. The lowered
#: ``field.<key>`` pairs do not count, so an old request never fails.
QUERY_LEAVES_MAX = 8
#: The lowering of the old pair forms: the range end of ``field.<key>`` →
#: the op of a leaf.
LOWERED: dict[str | None, str] = {None: "eq", ".from": "gte", ".to": "lte"}
#: The op of a leaf → the range end that :func:`_filter` takes. ``gt`` and
#: ``lt`` have ends of their own, which no old parameter takes.
_QUERY_ENDS: dict[str, str | None] = {
    **{op: end for end, op in LOWERED.items()}, "gt": ".gt", "lt": ".lt",
    # CRM-Q34-5: the op of a lowered word → its word. No native leaf takes
    # one of these ops yet (:data:`QUERY_OPS`), so only a lowered leaf does.
    **{op: end for end, op in FILTER_WORDS.items()}}
#: The bound names of a query leaf: node ``n``, leaf ``j``.
_QUERY_KEY = "agf_qk"
_QUERY_VALUE = "agf_qv"
_QUERY_EXT = "agf_qx"


#: SEM-1b-2: THE switch of ``eq <day>`` on a datetime field in a native
#: query leaf (owner decision pending, recommended ``native_zone``).
#:
#: * ``native_zone``: the day in the CRM zone (:func:`_calendar_day`), so the
#:   leaf is exactly ``gte <day>`` AND ``lte <day>``.
#: * ``stored_prefix``: the clause of the old ``field.<key>=<day>``, the
#:   first 10 characters of the stored UTC text.
#:
#: A lowered leaf (:func:`lower_pair`) always keeps the old clause, so no
#: old total changes. :func:`_leaf_ends` is the one reader.
DATETIME_EQ = "native_zone"
DATETIME_EQ_RULES: tuple[str, ...] = ("native_zone", "stored_prefix")


@dataclass(frozen=True)
class QueryLeaf:
    """One leaf of a checked query: the key as the caller wrote it, the op
    (never ``in`` in a native leaf, which expands), and the JSON value. A
    lowered word (CRM-Q34-5) keeps its op, ``in`` too. *lowered* is True
    for a leaf of an old ``field.<key>`` parameter (:func:`lower_pair`): it
    keeps the clause and the 422 words of the old parameter."""

    key: str
    op: str
    value: Any
    lowered: bool = False


def lower_pair(name: str, value: str, keys: Collection[str] = (),
               words: bool = False) -> QueryLeaf:
    """The leaf of one old pair ``field.<name>=<value>`` (:data:`LOWERED`):
    ``.from`` is ``gte``, ``.to`` is ``lte``, and each other name is ``eq``.
    The leaf is marked ``lowered``, so it builds the clause of the old
    parameter. Pure.

    CRM-Q34-5: the name goes through :func:`filter_end`, the one parser. A
    key of *keys* wins over an end. With *words*, a word of
    :data:`FILTER_WORDS` lowers to its op (``.has`` is ``contains``), and
    the leaf builds the clause of the word."""
    key, end = filter_end(name, keys, words)
    if end is not None and key:
        return QueryLeaf(key, LOWERED.get(end) or FILTER_WORDS[end], value, lowered=True)
    return QueryLeaf(name, LOWERED[None], value, lowered=True)


#: A node of a checked query: its leaves, joined by OR. The nodes of a
#: query join by AND.
QueryNode = tuple[QueryLeaf, ...]


def query_refusal(code: str, message: str) -> HTTPException:
    """A 422 of the query grammar, with a code of ``studio_query``."""
    return HTTPException(status_code=422, detail={"code": code, "message": message})


def query_off_refusal() -> HTTPException:
    """The 422 of ``query`` from an org off ``SEMANTIC_MODEL_ORGS``. The
    route never drops a query in silence: a dropped filter reads as a total
    of the right records."""
    return query_refusal(
        "query_off",
        "This CRM takes no query yet. Give the filters as field_filters of "
        "crm_aggregate: field.<key>=<value>, field.<key>.from and field.<key>.to.")


def query_core_refusal() -> HTTPException:
    """The 422 of ``query`` on a core entity (SEM-1b-2 adds ``custom.<key>``)."""
    return query_refusal(
        "query_needs_module",
        "A query takes a module entity. For leads, deals, contacts or organizations, "
        "give the filters of crm_list_records.")


def _no_constant(name: str) -> Any:
    """``NaN``, ``Infinity`` and ``-Infinity`` are no JSON value here."""
    raise ValueError(name)


def _leaf_text_guard(name: str, value: str) -> None:
    """A NUL in a query leaf is refused by the ONE guard (``records.refuse_nul``,
    CRM-Q25c: a second copy is a defect, fence ``test_crm_nul_guard_r8.py``).
    The 422 keeps the query code ``query_value_invalid``."""
    from acb_common.studio_query import VALUE_INVALID
    from gateway.routes.crm.records import NUL_DETAIL, refuse_nul

    try:
        refuse_nul([(name, value)])
    except HTTPException:
        raise query_refusal(VALUE_INVALID, NUL_DETAIL) from None


def _leaf_of(item: Mapping[str, Any]) -> list[QueryLeaf]:
    """The leaves of one checked leaf: one, or one ``eq`` for each value of
    an ``in``. Each value is a JSON string or number, or a bool. A value
    with a NUL is refused here (the one guard of records.py), before it
    reaches Postgres."""
    from acb_common.studio_query import VALUE_INVALID

    key, op = str(item["field"]), str(item["op"])
    _leaf_text_guard(key, "")
    if "value" not in item:
        raise query_refusal(VALUE_INVALID, f"Field `{_shown(key)}`: give a value.")
    values = list(item["value"]) if op == "in" else [item["value"]]
    out = []
    for value in values:
        if isinstance(value, bool | int | float):
            pass
        elif isinstance(value, str):
            _leaf_text_guard("", value)
        else:
            raise query_refusal(
                VALUE_INVALID,
                f"Field `{_shown(key)}`: a value is text, a number, true or false.")
        out.append(QueryLeaf(key, "eq" if op == "in" else op, value))
    return out


def _shown(key: str) -> str:
    """The key that a refusal of this module names."""
    from acb_common.studio_query import store_named

    return store_named(key)


def parse_query(raw: str) -> tuple[QueryNode, ...]:
    """The nodes of the ``query`` text of a module total, or a 422. Pure.

    The text holds at most :data:`QUERY_CHARS_MAX` characters of JSON. The
    shared shape check (:func:`acb_common.studio_query.check_store_shape`)
    takes the ops of :data:`QUERY_OPS`. Each ``in`` then expands to its
    ``eq`` leaves, inside the node, and the query holds at most
    :data:`QUERY_LEAVES_MAX` leaves. No key is checked here: the compiler
    checks each key against the scope (:func:`query_sql`)."""
    import json

    from acb_common.studio_query import TOO_BIG, VALUE_INVALID, QueryError, check_store_shape

    if len(raw) > QUERY_CHARS_MAX:
        raise query_refusal(TOO_BIG, f"A query holds at most {QUERY_CHARS_MAX} characters.")
    try:
        data = json.loads(raw, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise query_refusal(
            VALUE_INVALID,
            'The query is not valid JSON. Give a list of conditions {"field": <key>, '
            '"op": <op>, "value": <value>} and groups {"any": [condition, ...]}.') from None
    try:
        checked = check_store_shape(data, QUERY_OPS, max_leaves=QUERY_LEAVES_MAX,
                                    max_in=QUERY_LEAVES_MAX)
    except QueryError as exc:
        raise query_refusal(exc.code, exc.message) from None
    nodes = tuple(tuple(leaf for item in node for leaf in _leaf_of(item)) for node in checked)
    if sum(len(node) for node in nodes) > QUERY_LEAVES_MAX:
        raise query_refusal(
            TOO_BIG, f"A query holds at most {QUERY_LEAVES_MAX} conditions, and each "
                     "value of an `in` is one condition.")
    return nodes


def _leaf_text(ref: FieldRef, leaf: QueryLeaf) -> str:
    """The value of *leaf* as the text that :func:`_filter` takes. A JSON
    number is its decimal text, so ``100`` and ``"100"`` bind the same
    value. A bool is ``true`` or ``false`` on a boolean field, and a 422 on
    each other field, so a bool never reads as the number 1."""
    from acb_common.studio_query import VALUE_INVALID

    value = leaf.value
    if isinstance(value, bool):
        if ref.type != "boolean":
            raise query_refusal(
                VALUE_INVALID, f"Field `{_shown(leaf.key)}`: true or false takes a boolean "
                               f"field, and '{ref.key}' is a {ref.type} field.")
        return "true" if value else "false"
    return str(value)


def _leaf_ends(ref: FieldRef | None, leaf: QueryLeaf) -> tuple[str | None, ...]:
    """The range ends that *leaf* builds, each one call of :func:`_filter`:
    one end, or ``None`` for ``eq``. A native ``eq`` on a datetime field
    under the rule ``native_zone`` of :data:`DATETIME_EQ` is the two ends
    ``.from`` and ``.to`` of the same day, the day in the CRM zone. A
    lowered leaf keeps the one end of its old parameter. *ref* None is a
    key that is not resolved yet: it gives the plain end."""
    if (leaf.op == "eq" and not leaf.lowered and ref is not None
            and ref.type == "datetime" and DATETIME_EQ == "native_zone"):
        return (".from", ".to")
    return (_QUERY_ENDS[leaf.op],)


def _leaf_said(leaf: QueryLeaf) -> str | None:
    """The name of the value of *leaf* in a 422 of its value. A native leaf
    names its field and its op. A lowered leaf names the old parameter, so
    its words do not change (None)."""
    return None if leaf.lowered else f"The value of `{_shown(leaf.key)}` {leaf.op}"


def _query_leaves(scope: FieldScope, nodes: Sequence[QueryNode],
                  ) -> list[list[tuple[QueryLeaf, FieldRef, str | None, str]]]:
    """Each leaf of *nodes* with its field, its first range end and its
    value text. An unknown key is the 422 of :meth:`FieldScope.ref`, which
    names the legal fields and the near ones."""
    return [
        [(leaf, ref, _leaf_ends(ref, leaf)[0], _leaf_text(ref, leaf))
         for leaf in node for ref in (scope.ref(leaf.key),)]
        for node in nodes
    ]


def _leaf_ref(scope: FieldScope | None, key: str) -> FieldRef | None:
    """The field of a leaf key through :meth:`FieldScope.ref`, the SAME
    call as :func:`_query_leaves`, so the ranges, the day field and the
    text numbers see each field that the SQL builds. A key that ``ref``
    refuses gives None here: :func:`query_sql` raises its 422 later."""
    if scope is None:
        return None
    try:
        return scope.ref(key)
    except HTTPException:
        return None


def query_ranges(scope: FieldScope | None,
                 nodes: Sequence[QueryNode] | None) -> list[tuple[str, str]]:
    """Each range of *nodes* in the pair form ``(<key>.from or <key>.to,
    value)`` that the pair readers take: :func:`text_number_keys`,
    :func:`day_field` and the day check of the aggregate (SEM-1b-2). So a
    range in ``query`` admits a text field that holds numbers, and picks
    the day field, as ``field.<key>.from`` and ``.to`` do. ``gt`` reads as
    ``.from``, ``lt`` as ``.to``, and a native datetime ``eq`` as both
    (:func:`_leaf_ends`). An ``eq`` gives nothing. Pure."""
    out: list[tuple[str, str]] = []
    for node in nodes or ():
        for leaf in node:
            ref = _leaf_ref(scope, leaf.key)
            for end in _leaf_ends(ref, leaf):
                if end in _OPERATORS:
                    side = ".from" if end in (".from", ".gt") else ".to"
                    out.append((leaf.key + side, str(leaf.value)))
    return out


def _probe(resolved: list[list[tuple[QueryLeaf, FieldRef, str | None, str]]],
           ) -> list[tuple[str, str]]:
    """``(key, value)`` of each leaf, in order, in the pair form that
    :func:`text_matches` and :func:`lookup_ids` read. A range leaf gives an
    empty key, so neither reads it, as neither reads an old range."""
    return [(leaf.key if end is None else "", value)
            for node in resolved for leaf, _ref, end, value in node]


def query_sql(
    scope: FieldScope, nodes: Sequence[QueryNode], *, zone: str,
    matches: Mapping[int, Sequence[str]] | None = None,
    ids: Mapping[int, str] | None = None,
) -> WhereSql:
    """The clause of *nodes*, with no ``WHERE``: each node in parentheses
    when it holds two or more leaves, joined by AND. Pure.

    Each leaf is ONE call of :func:`_filter`, the builder of each old
    filter. *matches* and *ids* are keyed by the index of the leaf in the
    whole query, as :func:`_probe` lists them. Each bound name is
    ``agf_qk<n>_<j>``, ``agf_qv<n>_<j>`` and ``agf_qx<n>_<j>``, so no name
    meets a name of :func:`module_where`."""
    clauses: list[str] = []
    params: dict[str, Any] = {ZONE_PARAM: zone}
    sources: list[str] = []
    index = 0
    for n, node in enumerate(_query_leaves(scope, nodes)):
        ors: list[str] = []
        for j, (leaf, ref, _end, value) in enumerate(node):
            k, v = f"{_QUERY_KEY}{n}_{j}", f"{_QUERY_VALUE}{n}_{j}"
            ext = (f"{_QUERY_EXT}{n}_{j}", ids[index]) if ids and index in ids else None
            # SEM-1b-2: a native datetime `eq` is two ends of one day
            # (:data:`DATETIME_EQ`). The second end binds its own value.
            ands: list[str] = []
            for e, end in enumerate(_leaf_ends(ref, leaf)):
                ve = v if e == 0 else f"{v}_{e}"
                with naming(scope, ref):
                    clause, bound, keys, source = _filter(
                        scope, ref, end, k, ve, value, (matches or {}).get(index, ()), ext,
                        _leaf_said(leaf))
                ands.append(clause)
                params.update(keys)
                params[ve] = bound
                sources.append(source)
            ors.append(ands[0] if len(ands) == 1 else "(" + " AND ".join(ands) + ")")
            index += 1
        clauses.append(ors[0] if len(ors) == 1 else
                       "(" + " OR ".join(f"({clause})" for clause in ors) + ")")
    return WhereSql(sql=" AND ".join(clauses), params=params, source=from_source(*sources))


def query_probe(scope: FieldScope,
                nodes: Sequence[QueryNode] | None) -> list[tuple[str, str]]:
    """The ``(key, value)`` pairs of the leaves of *nodes*, as the readers of
    the filter values take them (:func:`_probe`). Empty with no query."""
    return _probe(_query_leaves(scope, nodes)) if nodes else []


@dataclass(frozen=True)
class QueryWhere:
    """The answer of :func:`query_where`: the clause, the stored values that
    each text leaf counts by key (the ``matched`` of the answer), and the
    pair form of the leaves with the matches by index, which the alias seed
    of the aggregate reads as it reads the old pairs (SEM-1b-2)."""

    where: WhereSql
    matched: dict[str, list[str]]
    pairs: list[tuple[str, str]]
    matches: dict[int, list[str]]


async def query_where(
    db: Any, org: str, scope: FieldScope, module: str, nodes: Sequence[QueryNode], *,
    zone: str,
) -> QueryWhere:
    """The clause of *nodes* on a module total, with its matched values.

    The same calls as the old filters (``aggregate._read`` and
    :func:`module_field_where`): the text matches, the lookup ids, then
    :func:`query_sql`. Each read runs in the caller's tenant session, so RLS
    holds it (R5). The caller names the module from the mirrored set."""
    resolved = _query_leaves(scope, nodes)
    probe = _probe(resolved)
    matches = await text_matches(db, org, scope, module, probe)
    ids = await lookup_ids(db, org, scope, probe)
    names = await lookup_names(db, org, scope, module, probe, ids)
    every = {**matches, **names}
    matched: dict[str, list[str]] = {}
    for i, found in every.items():
        # Two leaves of one key (an `in`) join their values, each once
        # (task 4377: a text leaf replaced the values of the one before).
        matched[probe[i][0]] = list(dict.fromkeys([*matched.get(probe[i][0], []), *found]))
    # The alias seed takes the text matches only: a record name is data, and
    # it is never kept as a fact of the org (semantic model §4).
    return QueryWhere(query_sql(scope, nodes, zone=zone, matches=every, ids=ids),
                      matched, probe, matches)


# ── q across a module (CRM-Q34-7, crm_platform.md §18.17) ───────────────────
#
# For an org on CRM_MODULE_FIND_ORGS, ``q`` on the module list AND on a module
# total is ONE predicate, :func:`find_where`. Both routes call it, so a total
# counts exactly the rows that the list shows for the same ``q``. Fence:
# ``tests/unit/test_crm_module_find.py``.
#
# * **Where it looks.** The record name, the name of each lookup value and
#   each text value, in ONE ``concat_ws`` of each row over the detoasted copy
#   (:data:`DETOAST_JOIN`). The fields are the ones of :data:`FIND_TYPES` in
#   the field definitions of the module, by position, at most
#   :data:`FIND_KEYS_MAX`. A field past the cap is not searched.
# * **Word by word.** Each word of ``q`` must be in the row, in any case:
#   ``ILIKE ALL`` over one pattern for each word, so the row text is built
#   once. The words are the ones of ``core.search_words``, the splitter of
#   the core lists. ``%``, ``_`` and ``\`` in ``q`` are literal:
#   :func:`like_pattern` escapes them (the core lists do not,
#   ``core.search_where``).
# * **The near pass.** Only when the exact pass counts no row. ONE bounded
#   read takes the stored names (the record name and each lookup name) under
#   the same filters, and ``acb_common.name_match`` judges them in Python.
#   A word then also matches a row that holds a near name. With no row, the
#   answer names at most :data:`NEAREST_MAX` stored names nearest to ``q``.
# * Every key and word is bound. The column ``name`` is the one constant.

#: The stored types whose value ``q`` reads. A lookup reads its name.
FIND_TYPES: tuple[str, ...] = (*TEXT_TYPES, "lookup")
#: The most field keys that ``q`` reads. ``concat_ws`` takes the separator,
#: the name and each key, and Postgres takes at most 100 arguments.
FIND_KEYS_MAX = 40
#: The most distinct stored names that one near read takes, the most
#: frequent first, then by name.
NEAR_NAMES_SCAN = 2000
#: The most near names that one word of ``q`` adds to the near pass.
NEAR_NAMES_MAX = 10
#: The most stored names that a zero answer names.
NEAREST_MAX = 3
#: The longest stored name that an answer gives. Each is org text.
FIND_NAME_CHARS = HINT_CHARS

_FIND_KEY = "agf_fk"
_FIND_WORDS = "agf_fw"
_FIND_NEAR = "agf_fn"
_FIND_SCAN = "agf_fs"


def find_words(q: str | None) -> list[str]:
    """The words of ``q`` for :func:`find_where`, or ``[]`` for no ``q``.

    The words are the ones of ``core.search_words``, the ONE splitter of the
    core lists: a word holds a letter or a digit, so ``&``, ``/`` and ``-``
    alone are no word. A ``q`` of more than ``core.MAX_SEARCH_WORDS`` words
    is one phrase. A ``q`` of more than ``core.MAX_Q_CHARS`` characters is
    the 422 of ``search_words``, and a NUL is the 422 of
    ``records.refuse_nul``. A ``q`` with no letter and no digit is no ``q``."""
    from gateway.routes.crm.core import search_words
    from gateway.routes.crm.records import refuse_nul

    phrase = (q or "").strip()
    if not phrase:
        return []
    refuse_nul([("q", phrase)])
    words = search_words(phrase)
    if not any(ch.isalnum() for ch in phrase):
        return []
    return words


def like_pattern(word: str, *, starts: bool = False) -> str:
    """*word* as an ``ILIKE`` pattern that finds it anywhere, or only at the
    start with *starts* (CRM-Q34-5, ``.starts``). ``\\``, ``%`` and ``_``
    are escaped with ``\\``, the default escape of ``LIKE``, so each is a
    literal character."""
    escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%" if starts else f"%{escaped}%"


def find_keys(scope: FieldScope) -> tuple[FieldRef, ...]:
    """The fields that ``q`` reads: each field of :data:`FIND_TYPES` of the
    module, in the order of the field definitions (their position), at most
    :data:`FIND_KEYS_MAX`. A key word and a sum are no stored field."""
    refs = [ref for key, ref in scope.fields.items()
            if key not in KEY_WORDS and not ref.parts and ref.type in FIND_TYPES]
    return tuple(refs[:FIND_KEYS_MAX])


def _name_text(obj: str) -> str:
    """The ``name`` of the JSON object *obj* as text, only when that name is
    a JSON string or number. A name that is an object, a list, a boolean or
    null gives NULL, so its JSON text never matches (CRM-Q34-5 round 3).
    *obj* is SQL of this module."""
    return (f"(CASE WHEN jsonb_typeof({obj} -> 'name') IN ('string', 'number') "
            f"THEN {obj} ->> 'name' END)")


def _lookup_name(column: str, p: str) -> str:
    """The name of a lookup value ``{id, name}``, or the text of a string.
    An array, a number and each other value give NULL, so the JSON text of
    a value never reaches the row text (fix round, F4). A name that is no
    string or number gives NULL too (:func:`_name_text`)."""
    return (
        f"(CASE jsonb_typeof({column} -> :{p}) "
        f"WHEN 'object' THEN {_name_text(f'{column} -> :{p}')} "
        f"WHEN 'string' THEN {column} ->> :{p} END)"
    )


def _text_value(column: str, p: str) -> str:
    """The text of a text field: a string or a number as it is, the name of
    an object (a Zoho type that the mapping keeps as ``text``), and NULL for
    an array or any other value. So ``q="id"`` never matches the JSON text
    of an object (fix round, P2-2). A name that is no string or number
    gives NULL too (:func:`_name_text`, CRM-Q34-5 round 3)."""
    return (
        f"(CASE jsonb_typeof({column} -> :{p}) "
        f"WHEN 'string' THEN {column} ->> :{p} "
        f"WHEN 'number' THEN {column} ->> :{p} "
        f"WHEN 'object' THEN {_name_text(f'{column} -> :{p}')} END)"
    )


def _find_parts(scope: FieldScope) -> tuple[str, str, dict[str, Any]]:
    """The text of a row (``concat_ws`` of the name and each value), the
    array of its stored names (the name and each lookup name), and the
    bound keys. Each expression reads the detoasted copy."""
    column = _reads(scope.column)
    values, names = ["name"], ["name"]
    params: dict[str, Any] = {}
    for i, ref in enumerate(find_keys(scope)):
        p = f"{_FIND_KEY}{i}"
        params[p] = ref.key
        if ref.type == "lookup":
            values.append(_lookup_name(column, p))
            names.append(_lookup_name(column, p))
        else:
            values.append(_text_value(column, p))
    return (f"concat_ws(' ', {', '.join(values)})",
            f"ARRAY[{', '.join(names)}]", params)


def find_where(scope: FieldScope, words: Sequence[str],
               near: Mapping[int, Sequence[str]] | None = None) -> WhereSql:
    """THE predicate of ``q`` across a module (CRM-Q34-7). The aggregate
    (``aggregate._read``) and the module list (``modules.list_module_records``)
    both call it, so they count the same rows.

    With no *near*: every word is in the text of the row, in any case
    (``ILIKE ALL``, one text of each row). With *near* (word index → stored
    names of :func:`find_near`): a word with near names also matches a row
    whose name or lookup name is one of them. The FROM text is
    :data:`DETOAST_JOIN`."""
    doc, names, params = _find_parts(scope)
    patterns = [like_pattern(w) for w in words]
    if not near:
        params[_FIND_WORDS] = patterns
        return WhereSql(sql=f"{doc} ILIKE ALL (CAST(:{_FIND_WORDS} AS text[]))",
                        params=params, source=_source_of(scope.column))
    arms = []
    for i, pattern in enumerate(patterns):
        w = f"{_FIND_WORDS}{i}"
        params[w] = pattern
        arm = f"{doc} ILIKE :{w}"
        if near.get(i):
            n = f"{_FIND_NEAR}{i}"
            params[n] = list(near[i])
            arm = f"({arm} OR {names} && CAST(:{n} AS text[]))"
        arms.append(arm)
    return WhereSql(sql=f"({' AND '.join(arms)})", params=params,
                    source=_source_of(scope.column))


def stored_name(name: Any) -> str:
    """A stored name for an answer: one line, at most :data:`FIND_NAME_CHARS`
    characters. It is org text, and a tool quotes it."""
    return " ".join(str(name).split())[:FIND_NAME_CHARS]


@dataclass(frozen=True)
class FindNear:
    """What the near pass of :func:`find_near` found. ``near`` maps a word
    index to its near stored names. ``nearest`` holds at most
    :data:`NEAREST_MAX` stored names nearest to the whole ``q``, for an
    answer with no row."""

    near: dict[int, tuple[str, ...]]
    nearest: tuple[str, ...]

    def names(self) -> list[str]:
        """Each near name once, in word order, for the answer. Each is org
        text, so :func:`stored_name` cuts it."""
        out: list[str] = []
        for i in sorted(self.near):
            for name in self.near[i]:
                shown = stored_name(name)
                if shown not in out:
                    out.append(shown)
        return out


def _near_names_sql(names: str, where: str) -> str:
    """The ONE bounded read of the stored names under *where*, the most
    frequent first. *names* comes from :func:`_find_parts`, and *where* is
    the WHERE text of the caller (``module_where`` or the list contract)."""
    base = where if where.strip() else " WHERE true"
    return (
        f"SELECT agf_u.agf_n AS n, count(*) AS c FROM crm_module_records{DETOAST_JOIN} "
        f"CROSS JOIN LATERAL unnest({names}) AS agf_u(agf_n){base} "
        "AND agf_u.agf_n IS NOT NULL AND btrim(agf_u.agf_n) <> '' "
        f"GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT :{_FIND_SCAN}"
    )


def _holds_word(word: str, name: str) -> bool:
    """True when *name* holds *word* itself, or its plural
    (``name_match.spelt_alike``). Such a name is no near spelling. «Łukasz»
    does not hold "Lukasz": the raw SQL of ``q`` never finds one by the other,
    so it stays a near name (task 5427)."""
    from acb_common import name_match

    asked = name_match.bare_words(word)
    parts = name_match.bare_words(name)
    return bool(asked) and all(
        any(name_match.same_word(a, part) for part in parts) for a in asked)


def rank_near(words: Sequence[str], names: Sequence[str], *,
              deadline: float | None = None) -> FindNear:
    """Pure: the near names of each word, and the nearest names of ``q``.

    The near words are ``core.near_words`` of ``q``: at most
    ``name_match.NEAR_MAX_WORDS`` (3) words, and each word with 4 letters or
    more. A ``q`` that ``search_words`` read as one phrase has more words,
    so it gets none. A name is near at ``name_match.NEAR_SCORE``, and a name
    that holds the word itself is left out (:func:`_holds_word`). At most
    :data:`NEAR_NAMES_MAX` for each word, the nearest first. ``nearest``
    takes the names whose ``name_score`` against the whole ``q`` reaches
    ``NEAR_CANDIDATE_SIMILARITY``, at most :data:`NEAREST_MAX`, each cut by
    :func:`stored_name`. Past *deadline* (``time.monotonic()``), the scoring
    stops and gives what it found, as HRD-18b does."""
    import time

    from acb_common import name_match
    from gateway.routes.crm.core import near_words

    def late(i: int) -> bool:
        return deadline is not None and i % 256 == 0 and time.monotonic() > deadline

    near: dict[int, tuple[str, ...]] = {}
    for i, word in near_words(" ".join(words)):
        scored: list[tuple[float, str]] = []
        for k, n in enumerate(names):
            if late(k):
                break
            score = name_match.name_score(word, n)
            if score >= name_match.NEAR_SCORE and not _holds_word(word, n):
                scored.append((score, n))
        scored.sort(key=lambda item: (-item[0], item[1]))
        if scored:
            near[i] = tuple(n for _s, n in scored[:NEAR_NAMES_MAX])
    phrase = " ".join(words)
    ranked: list[tuple[float, str]] = []
    for k, n in enumerate(names):
        if late(k):
            break
        ranked.append((name_match.name_score(phrase, n), n))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    nearest: list[str] = []
    for score, name in ranked:
        if score < name_match.NEAR_CANDIDATE_SIMILARITY or len(nearest) == NEAREST_MAX:
            break
        shown = stored_name(name)
        if shown and shown not in nearest:
            nearest.append(shown)
    return FindNear(near=near, nearest=tuple(nearest))


async def find_near(db: Any, scope: FieldScope, words: Sequence[str], where: str,
                    params: Mapping[str, Any]) -> FindNear:
    """The near pass of ``q`` (CRM-Q34-7): ONE bounded read of the stored
    names of the rows under *where* and *params* (the filters of the call,
    with no ``q``), in the caller's tenant session, so RLS keeps it in the
    org. Then :func:`rank_near` judges them in a thread, off the event loop,
    with ``name_match.scoring_deadline()``, the pattern of
    ``records.near_names`` (HRD-18b). The caller runs it only when the exact
    pass counted no row."""
    import asyncio

    from acb_common import name_match

    _doc, names, keys = _find_parts(scope)
    rows = (await db.execute(text(_near_names_sql(names, where)), {
        **params, **keys, _FIND_SCAN: NEAR_NAMES_SCAN,
    })).fetchall()
    return await asyncio.to_thread(rank_near, list(words), [str(r.n) for r in rows],
                                   deadline=name_match.scoring_deadline())


#: The record names that the company search reads for the near lookup
#: (FIND-11): the newest records of the mirrored modules. ``:cap`` is
#: ``name_match.NEAR_VOCABULARY``. The modules are bound, never in the text.
_RECORD_NAMES_SQL = (
    "SELECT name FROM crm_module_records "
    "WHERE module = ANY(CAST(:modules AS text[])) AND name IS NOT NULL "
    f"AND {NOT_SALESFORCE} "
    "ORDER BY ext_modified_at DESC NULLS LAST, id LIMIT :cap"
)


async def near_record_names(db: Any, modules: Sequence[str], words: Sequence[str],
                            k: int) -> dict[str, list[Any]]:
    """The names near each of *words* among the record names of *modules*, in
    the caller's tenant session (FIND-11). One bounded read, then
    ``name_match.near_lookup`` scores them in a thread, off the event loop,
    with ``name_match.scoring_deadline()``, as ``records.near_names`` does."""
    import asyncio

    from acb_common import name_match

    rows = (await db.execute(text(_RECORD_NAMES_SQL), {
        "modules": list(modules), "cap": name_match.NEAR_VOCABULARY,
    })).fetchall()
    return await asyncio.to_thread(
        name_match.near_lookup, list(words), [str(r.name) for r in rows], k,
        deadline=name_match.scoring_deadline())


def row_near_name(scope: FieldScope, name: Any, fields: Mapping[str, Any],
                  hit: FindNear) -> str | None:
    """The stored name of one row that the near pass matched: the record
    name, else the first lookup name of :func:`find_keys` that is near."""
    wanted = {n for found in hit.near.values() for n in found}
    candidates = [name] + [
        (fields.get(ref.key) or {}).get("name") if isinstance(fields.get(ref.key), dict)
        else fields.get(ref.key)
        for ref in find_keys(scope) if ref.type == "lookup"
    ]
    for value in candidates:
        if value is not None and str(value) in wanted:
            return stored_name(value)
    return None


# ── A record name in part (WS-SEM SEM-3, semantic_model.md §5 step 4) ──────
#
# For an org on SEMANTIC_MODEL_ORGS, a lookup filter by name counts the one
# stored name that the words mean (``terms.name_binding``). Each read runs in
# the caller's tenant session, so RLS keeps it in the org (R5). A hidden field
# is never read, so no name of it reaches an answer. Nothing is cached, and no
# name is kept. Fence: ``tests/unit/test_crm_value_resolve_r8.py``.

#: The most stored names that one resolve read takes. A read that reaches it
#: is cut, and a cut read binds no part of a name.
NAME_SCAN = 5000
#: The longest stored name that the refusal of two names gives.
FIT_NAME_CHARS = 160
#: A value of this shape is a Zoho record id, so it is no name.
_ZOHO_ID = re.compile(r"^[0-9]{10,}$")
_NAME_KEY = "agf_nk"
_NAME_LIKE = "agf_nl"


def _entity_names_sql(narrow: int) -> str:
    """The distinct stored names of one lookup field of a module: the names
    that a caller said first, then the most frequent. *narrow* is the count of
    bound pattern lists, and a name must hold each pattern of one list. With
    none, each name is read."""
    name = f"btrim({_lookup_name(DETOAST_COLUMN, _NAME_KEY)}, {_TEXT_TRIM})"
    # The patterns are NFC, so the stored name is read in NFC too: some
    # letters of an Indian script have a second, single spelling.
    like = " OR ".join(
        f"normalize({name}, NFC) ILIKE ALL (CAST(:{_NAME_LIKE}{i} AS text[]))"
        for i in range(narrow))
    like = f"AND ({like}) " if like else ""
    return (
        f"SELECT agf_t.n AS n FROM (SELECT {name} AS n, count(*) AS c "
        f"FROM crm_module_records{DETOAST_JOIN} "
        "WHERE organization_id = CAST(:agf_org AS uuid) "
        f"AND module = :{_MODULE} AND {NOT_SALESFORCE} AND coalesce({name}, '') <> '' {like}"
        "GROUP BY 1) agf_t "
        "ORDER BY lower(agf_t.n) = ANY(CAST(:agf_said AS text[])) DESC, "
        "agf_t.c DESC, agf_t.n LIMIT :agf_limit"
    )


def name_patterns(words: Sequence[str]) -> list[list[str]]:
    """The ``ILIKE`` patterns of one asked name: each letter of a word in
    order, so a name with dots or spaces in a word is read too, and so are the
    initials of a name. A stored name must hold each pattern of the list, in
    NFC. Pure."""
    import unicodedata

    # A sigma has two small forms, so it matches any one character.
    found = ["%" + "%".join("_" if ch == "\u03c3" else like_pattern(ch)[1:-1]
                            for ch in unicodedata.normalize("NFC", word)) + "%"
             for word in words]
    return [found] if found else []


async def _stored_names(db: Any, org: str, module: str, key: str,
                        patterns: Sequence[list[str]], said: Sequence[str],
                        limit: int) -> list[str]:
    """One bounded read of the stored names of one lookup field, in the
    caller's tenant session."""
    bound = {f"{_NAME_LIKE}{i}": found for i, found in enumerate(patterns)}
    rows = (await db.execute(text(_entity_names_sql(len(bound))), {
        "agf_org": str(org), _MODULE: module, _NAME_KEY: key, **bound,
        "agf_said": [_folded(x) for x in said], "agf_limit": limit,
    })).fetchall()
    return [str(r.n) for r in rows]


def _name_filters(scope: FieldScope, probe: Sequence[tuple[str, str]],
                  types: tuple[str, ...]) -> list[tuple[int, FieldRef, str]]:
    """``(index, field, value)`` of each filter of *probe* on a visible field
    of *types* whose value is a name and no record id."""
    out = []
    for index, (key, value) in enumerate(probe):
        ref = scope.fields.get(key)
        said = str(value or "").strip()
        if (ref is None or ref.type not in types or ref.parts or not ref.visible
                or not said or _UUID_TEXT.match(said) or _ZOHO_ID.match(said)):
            continue
        out.append((index, ref, said))
    return out


def _ambiguous_value(ref: FieldRef, said: str, fit: Sequence[str],
                     complete: bool) -> HTTPException:
    # The member sends one of these back as the full name, so a long name is
    # cut late: two names must not read alike.
    shown = [" ".join(str(n).split())[:FIT_NAME_CHARS] for n in fit[:NEAREST_MAX]]
    listed = ", ".join("'" + n.replace("'", "\u2019") + "'" for n in shown)
    if len(fit) == 1 and complete:
        why = (f"{_quoted(said)} is no full stored name of '{ref.key}'. One stored name "
               f"holds it: {listed}. Ask the member if they mean it.")
    else:
        count = len(fit) if complete else f"{len(fit)} or more"
        many = f"{count} stored names of '{ref.key}' fit {_quoted(said)}"
        why = f"{many}: {listed}. Ask the member which one." if listed else (
            f"Too many stored names of '{ref.key}' hold {_quoted(said)}. "
            "Ask the member for the full name.")
    return HTTPException(status_code=422, detail={
        "code": "ambiguous_value", "filter": ref.key, "names": shown,
        "message": f"Not counted: {why} Then send that full name.",
    })


async def lookup_names(db: Any, org: str, scope: FieldScope, module: str,
                       probe: Sequence[tuple[str, str]],
                       ids: Mapping[int, str]) -> dict[int, list[str]]:
    """The stored names that each lookup filter of *probe* counts, by index
    (SEM-3). A name that fits two or more stored names is the 422
    ``ambiguous_value``, with at most :data:`NEAREST_MAX` of them. A name
    that fits none takes no entry, so its total is an honest zero. Off
    SEMANTIC_MODEL_ORGS it reads nothing."""
    import asyncio

    from gateway.crm_sync.terms import name_binding, name_words
    from gateway.routes.crm.flags import semantic_model_allowed

    if not semantic_model_allowed(org):
        return {}
    # ONE read for each key: each read of a module scans it.
    asked: dict[str, list[tuple[int, FieldRef, str, list[str]]]] = {}
    for index, ref, said in _name_filters(scope, probe, ("lookup",)):
        words = name_words(said)
        if index not in ids and words:
            asked.setdefault(ref.key, []).append((index, ref, said, words))
    out: dict[int, list[str]] = {}
    for key, wanted in asked.items():
        patterns: list[list[str]] = []
        for _index, _ref, _said, words in wanted:
            patterns.extend(p for p in name_patterns(words) if p not in patterns)
        names = await _stored_names(db, org, module, key, patterns,
                                    [said for _i, _r, said, _w in wanted], NAME_SCAN + 1)
        complete = len(names) <= NAME_SCAN
        for index, ref, said, _words in wanted:
            found = await asyncio.to_thread(
                name_binding, said, names[:NAME_SCAN], complete=complete)
            if found.bound:
                out[index] = list(found.bound)
            elif found.fit or not found.complete:
                with naming(scope, ref):
                    raise _ambiguous_value(ref, said, found.fit, found.complete)
    return out


def rank_stored(said: str, names: Sequence[str], *,
                deadline: float | None = None) -> list[str]:
    """At most :data:`NEAREST_MAX` stored names nearest to *said*, at the
    floor ``name_match.NEAR_CANDIDATE_SIMILARITY``. Pure."""
    return list(rank_near([said], names, deadline=deadline).nearest)


async def near_values(db: Any, org: str, scope: FieldScope, module: str,
                      probe: Sequence[tuple[str, str]],
                      counted: Mapping[str, Any]) -> dict[str, list[str]] | None:
    """For a total that counted no record: each name filter whose value no
    record stores, with the stored names nearest to it. A lookup key of
    *counted* bound a stored name, so it is not asked again. An empty map says
    that the org reads names this way and none is near. Off
    SEMANTIC_MODEL_ORGS it reads nothing and gives None."""
    import asyncio

    from acb_common import name_match
    from gateway.crm_sync.terms import name_binding
    from gateway.routes.crm.flags import semantic_model_allowed

    if not semantic_model_allowed(org):
        return None
    out: dict[str, list[str]] = {}
    read: dict[str, list[str]] = {}
    for _index, ref, said in _name_filters(scope, probe, ("lookup", *ALIAS_TYPES)):
        if ref.type == "lookup" and ref.key in counted:
            continue
        if ref.key not in read:
            read[ref.key] = (
                await _stored_names(db, org, module, ref.key, [], [said], NEAR_NAMES_SCAN)
                if ref.type == "lookup" else
                [v for v, _n in await value_counts(db, org, module, ref.key, NEAR_NAMES_SCAN)])
        names = read[ref.key]
        if (await asyncio.to_thread(name_binding, said, names)).bound:
            continue
        found = await asyncio.to_thread(rank_stored, said, names,
                                        deadline=name_match.scoring_deadline())
        if found:
            out[ref.key] = list(dict.fromkeys([*out.get(ref.key, []), *found]))[:NEAREST_MAX]
    return out


# ── The overlay of an empty core slot (CRM-Q20-3a, §18.13.5) ────────────────

#: The list filters of a core entity that an overlay does not take. Each
#: gives 422 ``overlay_filter``, never a silent answer of the whole module.
OVERLAY_REFUSED: tuple[str, ...] = (
    "status_id", "custom", "pipeline_id", "company_id", "contact_id", "source",
    "created_from", "created_to", "include_converted",
    # AH-4: a stage type and a close time are core columns of a deal.
    "state", "closed_from", "closed_to",
)

#: The bound names of the overlay clauses.
_OWNER = "agf_owner"
_Q = "agf_q"
_UPDATED_FROM = "agf_uf"
_UPDATED_TO = "agf_ut"


def overlay_refusal(code: str, message: str) -> HTTPException:
    """A 422 of the projection table: ``overlay_no_amount``,
    ``overlay_no_probability``, ``overlay_no_stage``, ``overlay_no_date``,
    ``overlay_unfit`` or ``overlay_filter``."""
    return HTTPException(status_code=422, detail={"code": code, "message": message})


def _target_ref(scope: FieldScope, overlay: Any, target: str,
                types: tuple[str, ...]) -> FieldRef | None:
    """The field of the ``target`` item *target*, when the module has it with
    a type of *types*."""
    keys = (getattr(overlay, "targets", None) or {}).get(target) or []
    ref = scope.fields.get(keys[0]) if keys else None
    return ref if ref is not None and ref.type in types else None


def _from(overlay: Any) -> str:
    return f"This slot comes from the module {getattr(overlay, 'module', '')}."


def overlay_amount(scope: FieldScope, overlay: Any) -> FieldRef:
    """``sum_amount``: the ``amount`` target, else the catalogue amount."""
    ref = _target_ref(scope, overlay, "amount", MEASURE_TYPES) or scope.fields.get(AMOUNT_WORD)
    if ref is None:
        raise overlay_refusal("overlay_no_amount", f"{_from(overlay)} It has no amount. "
                              "crm_list_modules names its key fields.")
    return ref


def overlay_probability(scope: FieldScope, overlay: Any) -> FieldRef:
    """``weighted``: the ``probability`` target."""
    ref = _target_ref(scope, overlay, "probability", MEASURE_TYPES)
    if ref is None:
        raise overlay_refusal("overlay_no_probability",
                              f"{_from(overlay)} It has no probability, so no weighted total.")
    return ref


def overlay_stage(scope: FieldScope, overlay: Any) -> FieldRef:
    """``group_by=status`` and ``weighted``: the field of the ``stage`` item."""
    ref = scope.fields.get(getattr(overlay, "stage", None) or "")
    if ref is None:
        raise overlay_refusal("overlay_no_stage",
                              f"{_from(overlay)} No stage field is approved for it.")
    return ref


def overlay_close(scope: FieldScope, overlay: Any) -> FieldRef:
    """``close_month`` and the ``close_*`` filters: the
    ``expected_close_date`` target, else the catalogue date."""
    ref = (_target_ref(scope, overlay, "expected_close_date", DATE_TYPES)
           or scope.fields.get("@date"))
    if ref is None or ref.type not in DATE_TYPES:
        raise overlay_refusal("overlay_no_date", f"{_from(overlay)} It has no close date.")
    return ref


def overlay_filters(label: str, overlay: Any, params: Any) -> None:
    """A 422 ``overlay_filter`` for each list filter of *params* (a
    ``records.ListParams``) that the overlay does not take: one sentence that
    names the module and the call to use."""
    given = [name for name in OVERLAY_REFUSED if getattr(params, name, None)]
    if given:
        module = getattr(overlay, "module", "")
        raise overlay_refusal(
            "overlay_filter",
            f"{label}s come from the module {module}, and a total of them takes no "
            f"{', '.join(given)} filter. Call crm_aggregate with entity "
            f"'module:{module}' and field_filters, or group by status.",
        )


def overlay_where(
    scope: FieldScope, overlay: Any, pairs: list[tuple[str, str]], *, zone: str,
    owner: str | None, params: Any, ids: Mapping[int, str] | None = None,
) -> WhereSql:
    """The WHERE clause of an overlaid core entity (§18.13.5): the module,
    each ``field.<key>`` filter, the owner (``owner_email``), ``q`` on the
    name, the updated range on ``coalesce(ext_modified_at, updated_at)`` in
    the CRM zone, and the close range on the close date of
    :func:`overlay_close`. *params* is the ``records.ListParams`` of the
    call, and *owner* its resolved owner. Each value is bound."""
    q = getattr(params, "q", None)
    updated_from = getattr(params, "updated_from", None)
    updated_to = getattr(params, "updated_to", None)
    close_from = getattr(params, "close_from", None)
    close_to = getattr(params, "close_to", None)
    pairs = list(pairs)
    if close_from or close_to:
        close = overlay_close(scope, overlay)
        if close_from:
            pairs.append((f"{close.key}.from", close_from))
        if close_to:
            pairs.append((f"{close.key}.to", close_to))
    where = module_where(scope, str(overlay.module), pairs, zone=zone, ids=ids)
    clauses = [where.sql]
    params = dict(where.params)
    if owner:
        clauses.append(f"lower(owner_email) = :{_OWNER}")
        params[_OWNER] = owner.strip().lower()
    if q and q.strip():
        clauses.append(f"name ILIKE :{_Q}")
        params[_Q] = f"%{q.strip()}%"
    if updated_from:
        clauses.append("coalesce(ext_modified_at, updated_at) >= "
                       + day_start(f"CAST(:{_UPDATED_FROM} AS date)"))
        params[_UPDATED_FROM] = _iso_date("updated_from", updated_from)
    if updated_to:
        clauses.append("coalesce(ext_modified_at, updated_at) < "
                       + day_start(f"CAST(:{_UPDATED_TO} AS date) + 1"))
        params[_UPDATED_TO] = _iso_date("updated_to", updated_to)
    return WhereSql(sql=" AND ".join(clauses), params=params, source=where.source)


def overlay_weighted(
    scope: FieldScope, amount: FieldRef, probability: FieldRef, stage: FieldRef,
    open_values: list[str],
) -> MeasureSql:
    """``weighted`` on an overlay: the amount times the probability over
    100, for the records whose stage value maps to ``open``. Each key and
    each value is bound. The amount reads through :func:`_amount`, so a sum
    of fields (CRM-Q32-9) weighs too."""
    column = scope.column
    a, a_keys, a_source = _amount(column, amount, "agf_wa")
    w, w_keys, w_source = _amount(column, probability, "agf_wp")
    weight = (f"(CASE WHEN {_reads(column)} ->> :agf_ws = ANY(CAST(:agf_open AS text[])) "
              f"THEN {a} * {w} / 100.0 END)")
    return MeasureSql(
        value=f"COALESCE(SUM({weight}), 0)", sum=f"SUM({weight})", count=f"COUNT({weight})",
        params={**a_keys, **w_keys, "agf_ws": stage.key, "agf_open": list(open_values)},
        source=from_source(a_source, w_source, _source_of(column)),
    )


# ── The values of a stage field (CRM-Q32-1, §18.14.3) ───────────────────────

#: The distinct values of one field of a mirrored module, each with its
#: count of records, the most first. The org, the module and the key are
#: bound, so no name reaches the SQL text.
#: Fix round: each value is trimmed as ``mapping.text_value`` trims it, the
#: rule of the executor, so " Won " counts as "Won" and never shows as a value
#: with no entry. An object or a list is no value, as there. Task 3127: the
#: three reads of the field read the detoasted copy, so a row is read once.
_TRIMMED = f"btrim({DETOAST_COLUMN} ->> :{_GROUP_KEY}, E' \\t\\r\\n\\f\\x0b')"
_VALUE_COUNTS_SQL = (
    f"SELECT {_TRIMMED} AS v, count(*) AS n "
    f"FROM crm_module_records{DETOAST_JOIN} "
    "WHERE organization_id = CAST(:agf_org AS uuid) "
    f"AND module = :{_MODULE} AND ext_source = 'zoho' "
    f"AND jsonb_typeof({DETOAST_COLUMN} -> :{_GROUP_KEY}) IN ('string', 'number') "
    f"AND coalesce({_TRIMMED}, '') <> '' "
    "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT :agf_limit"
)


async def value_counts(
    db: Any, org: str, module: str, key: str, limit: int,
) -> list[tuple[str, int]]:
    """The distinct values of the field *key* of *module*, each with its
    count of records, the most first, at most *limit* (CRM-Q32-1, the
    ``stage_value`` read). ONE grouped statement, in the caller's tenant
    session, with the org in the predicate and RLS under it."""
    rows = (await db.execute(text(_VALUE_COUNTS_SQL), {
        "agf_org": str(org), _MODULE: module, _GROUP_KEY: key,
        "agf_limit": max(1, int(limit)),
    })).fetchall()
    return [(str(r.v), int(r.n)) for r in rows if r.v is not None]


# ── The check of a sum (CRM-Q32-9, §18.14.10) ───────────────────────────────

#: The sum check reads at most this many records of a module, by id.
SUM_CHECK_ROWS = 10_000

#: The prefix of the bound keys of the sum check.
_SUM_KEY = "agf_s"


@dataclass(frozen=True)
class SumCheck:
    """What ONE statement of the sum check counted, over the first
    :data:`SUM_CHECK_ROWS` records of a module. ``covered`` holds the
    records with any part set, ``overlap`` the records with 2 or more parts
    set. ``pairs`` gives ``(i, j, both, equal)`` for each pair of parts:
    the records that set both, and the records where both are equal."""

    records: int
    covered: int
    overlap: int
    pairs: tuple[tuple[int, int, int, int], ...]


def sum_check_sql(refs: tuple[FieldRef, ...]) -> tuple[str, dict[str, Any]]:
    """The ONE statement of the sum check, and its bound keys. Each part is
    the guarded number of :func:`_numbers`, so a part is set when its value
    is a number or a numeric string. The org, the module and the limit are
    bound by the caller. Each alias comes from an index, never from text.

    The innermost select reads each row once, detoasted, under its LIMIT, so
    the parts read a copy in memory (the rule of :data:`DETOAST_JOIN`). A
    pair of parts that are both 0 is no "same value": a TDS and a bank
    charge of 0 hold no money twice (fix round)."""
    numbers = _numbers("agf_fields", FieldRef(key="", type="currency", label="",
                                              parts=tuple(refs)), _SUM_KEY)
    params: dict[str, Any] = {}
    inner = []
    for i, (sql, bound) in enumerate(numbers):
        inner.append(f"{sql} AS n_{i}")
        params.update(bound)
    count = len(numbers)
    set_flags = " + ".join(f"(CASE WHEN n_{i} IS NOT NULL THEN 1 ELSE 0 END)"
                           for i in range(count))
    outer = [
        "count(*) AS records",
        f"count(*) FILTER (WHERE {set_flags} >= 1) AS covered",
        f"count(*) FILTER (WHERE {set_flags} >= 2) AS overlap",
    ]
    for i in range(count):
        for j in range(i + 1, count):
            outer.append(f"count(*) FILTER (WHERE n_{i} IS NOT NULL AND n_{j} IS NOT NULL) "
                         f"AS both_{i}_{j}")
            outer.append(f"count(*) FILTER (WHERE n_{i} = n_{j} AND n_{i} <> 0) "
                         f"AS equal_{i}_{j}")
    sql = (
        f"SELECT {', '.join(outer)} FROM (SELECT {', '.join(inner)} "
        f"FROM (SELECT {MODULE_COLUMN} || CAST('{{}}' AS jsonb) AS agf_fields "
        "FROM crm_module_records WHERE organization_id = CAST(:agf_org AS uuid) "
        f"AND module = :{_MODULE} AND {NOT_SALESFORCE} ORDER BY id LIMIT :agf_limit) d) r"
    )
    return sql, params


async def sum_check(db: Any, org: str, module: str, refs: tuple[FieldRef, ...]) -> SumCheck:
    """The counts of a ticked set of parts (CRM-Q32-9): ONE bounded
    statement in the caller's tenant session, with the org in its
    predicate and RLS under it. The caller checked each part first."""
    sql, params = sum_check_sql(refs)
    row = (await db.execute(text(sql), {
        **params, "agf_org": str(org), _MODULE: module, "agf_limit": SUM_CHECK_ROWS,
    })).first()
    count = len(refs)
    pairs = tuple(
        (i, j, int(getattr(row, f"both_{i}_{j}", 0) or 0),
         int(getattr(row, f"equal_{i}_{j}", 0) or 0))
        for i in range(count) for j in range(i + 1, count)
    )
    return SumCheck(records=int(getattr(row, "records", 0) or 0),
                    covered=int(getattr(row, "covered", 0) or 0),
                    overlap=int(getattr(row, "overlap", 0) or 0), pairs=pairs)


# ── The evidence of GST and TDS (CRM-Q33 part 5, §18.15) ────────────────────

#: The prefix of the bound keys of the check of GST.
_GST_KEY = "agf_t"


def gst_check_sql(keys: list[str], rels: list[Any]) -> tuple[str, dict[str, Any]]:
    """The ONE statement of the check of GST, and its bound keys. *keys* are
    the distinct fields that the relations name, and each relation of *rels*
    (``crm_sync.questions.Relation``) names them by key. Each field is the
    guarded number of :func:`_numbers`, and each alias comes from an index,
    never from text. The org, the module and the limit are bound by the
    caller, so one statement reads the first records of the module once.

    A ``ratio`` holds where the field is its basic times 1.18, within 1% and
    1 rupee. A ``sum`` holds where the field is its basic plus the GST field,
    less the TDS field when it is set, within 1 rupee."""
    from gateway.crm_sync.questions import GST_RATE

    numbers = _numbers("agf_fields", FieldRef(key="", type="currency", label="",
                                              parts=tuple(FieldRef(key=k, type="currency",
                                                                   label=k) for k in keys)),
                       _GST_KEY)
    index = {k: i for i, k in enumerate(keys)}
    params: dict[str, Any] = {"agf_rate": GST_RATE}
    inner = []
    for i, (sql, bound) in enumerate(numbers):
        inner.append(f"{sql} AS n_{i}")
        params.update(bound)
    outer = ["count(*) AS records"]
    for r, rel in enumerate(rels):
        f, b = f"n_{index[rel.field]}", f"n_{index[rel.basic]}"
        if rel.kind == "ratio":
            can = f"{f} IS NOT NULL AND {b} IS NOT NULL AND {b} > 0"
            held = f"abs({f} - {b} * CAST(:agf_rate AS numeric)) <= {b} * 0.01 + 1"
            outer.append(f"count(*) FILTER (WHERE {can}) AS den_{r}")
            outer.append(f"count(*) FILTER (WHERE {can} AND {held}) AS ok_{r}")
            continue
        g = f"n_{index[rel.gst]}"
        can = f"{f} IS NOT NULL AND {b} IS NOT NULL AND {g} IS NOT NULL AND {g} <> 0"
        if rel.tds is None:
            held = f"abs({f} - ({b} + {g})) <= 1"
            outer.append(f"count(*) FILTER (WHERE {can}) AS den_{r}")
            outer.append(f"count(*) FILTER (WHERE {can} AND {held}) AS ok_{r}")
            continue
        t = f"n_{index[rel.tds]}"
        held = f"abs({f} - ({b} + {g} - COALESCE({t}, 0))) <= 1"
        outer.append(f"count(*) FILTER (WHERE {can}) AS den_{r}")
        outer.append(f"count(*) FILTER (WHERE {can} AND {held}) AS ok_{r}")
        outer.append(f"count(*) FILTER (WHERE {can} AND {held} AND {t} IS NOT NULL "
                     f"AND {t} <> 0) AS tds_{r}")
    sql = (
        f"SELECT {', '.join(outer)} FROM (SELECT {', '.join(inner)} "
        f"FROM (SELECT {MODULE_COLUMN} || CAST('{{}}' AS jsonb) AS agf_fields "
        "FROM crm_module_records WHERE organization_id = CAST(:agf_org AS uuid) "
        f"AND module = :{_MODULE} AND {NOT_SALESFORCE} ORDER BY id LIMIT :agf_limit) d) r"
    )
    return sql, params


async def gst_check(db: Any, org: str, module: str, keys: list[str],
                    rels: list[Any]) -> list[tuple[int, int, int]]:
    """``(rows, held, tds_rows)`` of each relation of *rels*: ONE bounded
    statement over the first :data:`SUM_CHECK_ROWS` records of *module*, in
    the caller's tenant session, with the org in its predicate and RLS under
    it. The caller took each key from the field definitions of the module."""
    if not rels:
        return []
    sql, params = gst_check_sql(keys, rels)
    row = (await db.execute(text(sql), {
        **params, "agf_org": str(org), _MODULE: module, "agf_limit": SUM_CHECK_ROWS,
    })).first()
    return [(int(getattr(row, f"den_{r}", 0) or 0), int(getattr(row, f"ok_{r}", 0) or 0),
             int(getattr(row, f"tds_{r}", 0) or 0)) for r in range(len(rels))]


__all__ = [
    "AMOUNT_WORD",
    "BUCKETS",
    "CHOICES_MAX",
    "DATETIME_EQ",
    "DATETIME_EQ_RULES",
    "DATE_TYPES",
    "DATE_WORD",
    "DEFAULT_ZONE",
    "DEFERRED_OPS",
    "DETOAST_COLUMN",
    "DETOAST_JOIN",
    "FIELD_MEASURES",
    "FIELD_PREFIX",
    "KEY_WORDS",
    "LOWERED",
    "MEASURE_TYPES",
    "MODULE_MEASURES",
    "NO_VALUE_WORDS",
    "OVERLAY_REFUSED",
    "QUERY_CHARS_MAX",
    "QUERY_LEAVES_MAX",
    "QUERY_OPS",
    "SPLIT_JOIN",
    "SPLIT_MAX",
    "SPLIT_MIN",
    "SUM_CHECK_ROWS",
    "TEXT_NUMBER_MAX_CHARS",
    "TEXT_NUMBER_MIN_SHARE_PCT",
    "TEXT_NUMBER_PARAM",
    "TEXT_NUMBER_PATTERN",
    "VALUE_GROUP_TYPES",
    "ZONE_PARAM",
    "FieldRef",
    "FieldScope",
    "GroupSql",
    "LinkedNames",
    "LinkedWord",
    "MeasureSql",
    "QueryLeaf",
    "QueryNode",
    "QueryWhere",
    "SumCheck",
    "TextNumbers",
    "WhereSql",
    "admit_text_numbers",
    "check_group",
    "check_measure",
    "check_split",
    "core_scope",
    "crm_zone",
    "day_field",
    "day_sql",
    "day_start",
    "field_filter_refusal",
    "field_pairs",
    "find_keys",
    "find_near",
    "find_where",
    "find_words",
    "from_source",
    "group_sql",
    "gst_check",
    "gst_check_sql",
    "key_words",
    "link_names",
    "linkable",
    "lookup_ids",
    "lookup_names",
    "lookup_targets",
    "lower_pair",
    "measure_sql",
    "module_field_where",
    "module_measure",
    "module_scope",
    "module_where",
    "near_values",
    "overlay_amount",
    "overlay_close",
    "overlay_filters",
    "overlay_probability",
    "overlay_refusal",
    "overlay_stage",
    "overlay_weighted",
    "overlay_where",
    "parse_query",
    "query_core_refusal",
    "query_off_refusal",
    "query_probe",
    "query_ranges",
    "query_refusal",
    "query_sql",
    "query_where",
    "shape_words",
    "split_sql",
    "sum_check",
    "sum_check_sql",
    "text_counts_words",
    "text_matches",
    "text_number_fits",
    "text_number_keys",
    "text_numbers_sql",
    "used_keys",
    "value_counts",
    "word_names",
    "zoned",
]
