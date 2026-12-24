"""The jsonb value casts of the query compilers (WS-DATA DATA-2c, task 5410).

Spec: ``project-docs/specs/datasets.md`` §5.1 ("The jsonb casts") and §6.2.

**One home.** The Studio compiler (``gateway/studio/objects_store._q_data``)
and the dataset compiler (``gateway/datasets/query.py``) read a typed value
out of a jsonb document with these functions. Neither one keeps a copy.

**Pure.** No I/O, no gateway import and no value. Each function takes two SQL
fragments that its caller builds from constants:

* *doc* is the jsonb column, such as ``r.data`` or ``d.row``.
* *key* is the bound key, such as ``CAST(:fk0 AS text)``.

So a field key and a value never reach the SQL text. The caller binds them.

**Two kinds of input.**

* A **checked** value passed a write check (``studio_fields.check_value``),
  so its shape is known. The Studio store reads checked values only. Its
  forms are the forms of ``_q_data`` before DATA-2c, byte for byte. Fence:
  ``tests/unit/test_data_query_compile.py`` (the Studio golden case) and
  ``tests/unit/test_studio_query_r8.py``.
* A **source** value came from an outside system with no write check, as a
  dataset row does. Its forms (``source=True``) never raise. A value that
  does not have the shape of its type reads as NULL. So one bad row cannot
  break the read of every row. The patterns follow the CRM guards of
  ``gateway/routes/crm/field_sql.py`` (``_DATE_TEXT``, ``_DATETIME_TEXT``) and
  the plain number of ``connections/api/call.PLAIN_NUMBER``.

Postgres may evaluate the arms of an AND in any order. So each cast of a
source value sits in the THEN of a CASE, and a nested CASE keeps the order.

**One number rule and one mean (DATA-3e, task 6340).** The Salesforce mirror
reader (``gateway/crm_sync/salesforce_mirror_read.py``) reads a number with
:func:`number_of` and ``source=True`` too, so a value is a number in each
store or in none. ``acb_common/exact_mean.py`` holds the one mean of both
stores, because this module imports nothing. Fence:
``tests/unit/test_data3e_one_number_rule.py``.
"""

from __future__ import annotations

#: A plain number in text, as ``connections/api/call.PLAIN_NUMBER``: an
#: optional minus, at most 30 digits, and at most 30 digits after the point.
#: ASCII digits only, so the cast cannot fail on a value that passes.
NUMBER_TEXT = r"'^-?(0|[1-9][0-9]{0,29})(\.[0-9]{1,30})?$'"

#: A date as ``YYYY-MM-DD``, with each part in range. The day is checked
#: against its month too (:func:`date_of`). The year starts at 1000, because
#: ``make_date`` refuses the year 0.
DATE_TEXT = r"'^[1-9][0-9]{3}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$'"

#: A whole datetime with its offset, as ``2026-11-01T00:30:00+05:30``. Each
#: part is in range, so the cast cannot fail on a value that passes. A value
#: with no offset is NULL, because its instant is not known.
DATETIME_TEXT = (
    r"'^[1-9][0-9]{3}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
    r"[T ]([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,9})?)?"
    r"(Z|[+-](0[0-9]|1[0-4])(:?[0-5][0-9])?)$'"
)


def text_of(doc: str, key: str) -> str:
    """The value as text. A number or an object reads as its JSON text."""
    return f"({doc} ->> {key})"


def number_of(doc: str, key: str, *, source: bool = False) -> str:
    """The value as ``numeric``, or NULL.

    A JSON number is a number. With *source*, a text of the whole shape
    :data:`NUMBER_TEXT` is a number too, because an API can send a number as
    text. Each other value is NULL."""
    plain = (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'number' "
             f"THEN CAST({doc} ->> {key} AS numeric) END)")
    if not source:
        return plain
    return (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'number' "
            f"THEN CAST({doc} ->> {key} AS numeric) "
            f"WHEN jsonb_typeof({doc} -> {key}) = 'string' "
            f"THEN (CASE WHEN ({doc} ->> {key}) ~ {NUMBER_TEXT} "
            f"THEN CAST({doc} ->> {key} AS numeric) END) END)")


def minor_of(doc: str, key: str) -> str:
    """The minor units of a Studio money value ``{"minor": n, ...}``, as
    ``numeric``, or NULL. Only a checked value has this shape."""
    return (f"(CASE WHEN jsonb_typeof({doc} -> {key} -> 'minor') = 'number' "
            f"THEN CAST({doc} -> {key} ->> 'minor' AS numeric) END)")


def _day_fits(text: str) -> str:
    """True when the day of the date text *text* is in its month. Call it only
    on a text that passed :data:`DATE_TEXT` or :data:`DATETIME_TEXT`."""
    year = f"CAST(substr({text}, 1, 4) AS int)"
    month = f"CAST(substr({text}, 6, 2) AS int)"
    day = f"CAST(substr({text}, 9, 2) AS int)"
    last = (f"CAST(extract(day FROM make_date({year}, {month}, 1) "
            "+ interval '1 month' - interval '1 day') AS int)")
    return f"{day} <= {last}"


def date_of(doc: str, key: str, *, source: bool = False) -> str:
    """The value, a date ``YYYY-MM-DD``, as the ``timestamptz`` of the start
    of its day in UTC, or NULL. With *source*, a text that is no real date
    (``2026-02-30``, ``n/a``) is NULL, never an error."""
    if not source:
        return (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'string' "
                f"THEN CAST(({doc} ->> {key}) || 'T00:00:00Z' AS timestamptz) END)")
    value = f"({doc} ->> {key})"
    return (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'string' "
            f"THEN (CASE WHEN {value} ~ {DATE_TEXT} "
            f"THEN (CASE WHEN {_day_fits(value)} "
            f"THEN CAST({value} || 'T00:00:00Z' AS timestamptz) END) END) END)")


def datetime_of(doc: str, key: str, *, source: bool = False) -> str:
    """The value, a datetime with its offset, as ``timestamptz``, or NULL.
    With *source*, a text that is not a whole datetime with an offset, or
    not a real day, is NULL, never an error."""
    if not source:
        return (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'string' "
                f"THEN CAST({doc} ->> {key} AS timestamptz) END)")
    value = f"({doc} ->> {key})"
    return (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'string' "
            f"THEN (CASE WHEN {value} ~ {DATETIME_TEXT} "
            f"THEN (CASE WHEN {_day_fits(value)} "
            f"THEN CAST({value} AS timestamptz) END) END) END)")


def boolean_of(doc: str, key: str) -> str:
    """The value as ``boolean`` when it is a JSON boolean, else NULL."""
    return (f"(CASE WHEN jsonb_typeof({doc} -> {key}) = 'boolean' "
            f"THEN CAST({doc} ->> {key} AS boolean) END)")


def present(doc: str, key: str) -> str:
    """True when the document holds the key with a value that is not JSON
    null. It never reads the type of the value."""
    return f"(COALESCE(jsonb_typeof({doc} -> {key}), 'null') <> 'null')"


__all__ = [
    "DATETIME_TEXT",
    "DATE_TEXT",
    "NUMBER_TEXT",
    "boolean_of",
    "date_of",
    "datetime_of",
    "minor_of",
    "number_of",
    "present",
    "text_of",
]
