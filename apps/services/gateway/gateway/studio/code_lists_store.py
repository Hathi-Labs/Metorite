"""The one store of the code lists of an org (WS-STU C23b-1, task 3348).

Spec: ``project-docs/specs/ai_studio_rows/C23b.md``. Migration: the file that
adds ``studio_code_lists`` and ``studio_codes`` (616 at build).
``tests/unit/test_studio_code_lists_r8.py`` runs this SQL on a real Postgres.

**Dark.** No route, no screen and no chat tool calls this module yet. The
route slice decides who may import a list (``studio:publish`` is the
suggestion of the row).

**One module names the tables.** This is the one module that runs SQL on
``studio_code_lists`` and ``studio_codes``. Fence:
``test_studio_code_lists.py::test_one_module_runs_sql_on_the_tables``.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement. No function takes an org,
and each statement names the bound org (:data:`_BOUND_ORG`). An INSERT writes
``organization_id`` from the bound tenant, never from an argument. The caller
gives ``imported_by`` from the authenticated session, never from a request
body.

**The import.** :func:`import_list` takes parsed rows, checks each code by the
rule of C23a (:func:`acb_common.studio_fields.is_code`), then replaces the
codes of the list in the transaction of the session. A list holds at most
:data:`MAX_CODES` codes. A refusal names the row number, never the value.

**The search.** :func:`search` finds the codes that start with the query
first (a range on the stored key ``code_key``, which the app role reads by
index under FORCE RLS), then the codes whose display text holds the query.
The LIKE wildcards of the query are escaped. Each answer carries the
``licence_note`` of the list.

⚠️ **The trigram index does not serve the app role.** LIKE is not leakproof,
so under FORCE RLS the display search reads the rows of one list and tests
each one (``docs/rls_and_indexes.md``). The R8 suite measures it on 50,000
codes. A role that bypasses RLS gets ``studio_codes_display_trgm``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from acb_common.studio_fields import MAX_CODED_CHARS, is_code, is_code_system, storable_text
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

#: The most codes in one list. The CHECK ``studio_code_lists_count`` holds it too.
MAX_CODES = 200_000
#: The most characters of the name of a list.
MAX_NAME = 120
#: The most characters of a licence note.
MAX_LICENCE = 2000
#: The most characters of the display text of a code.
MAX_DISPLAY = 500
#: The most answers of one search.
MAX_LIMIT = 50
#: The most characters of a search query.
MAX_QUERY = 100
#: The codes of one INSERT statement.
_CHUNK = 5000

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_LIST_COLUMNS = (
    "id::text, system, name, licence_note, imported_by, code_count, created_at"
)

#: The lock of one list of the org, until the transaction ends. The first
#: column is false when no tenant is bound. The idiom of ``views_store``.
_LOCK_SQL = (
    f"SELECT {_BOUND_ORG} IS NOT NULL, pg_advisory_xact_lock(hashtextextended("
    f"'studio_code_lists:' || CAST({_BOUND_ORG} AS text) || ':' || :system, 0))"
)

_GET_SQL = (
    f"SELECT {_LIST_COLUMNS} FROM studio_code_lists "
    f"WHERE organization_id = {_BOUND_ORG} AND system = :system"
)

#: A new list, or the new head of a list that the org holds. The org is the
#: bound tenant.
_UPSERT_SQL = (
    "INSERT INTO studio_code_lists "
    "(organization_id, system, name, licence_note, imported_by, code_count) "
    f"VALUES ({_BOUND_ORG}, :system, :name, :licence, :importer, :n) "
    "ON CONFLICT (organization_id, system) DO UPDATE SET "
    "name = EXCLUDED.name, licence_note = EXCLUDED.licence_note, "
    "imported_by = EXCLUDED.imported_by, code_count = EXCLUDED.code_count "
    f"WHERE studio_code_lists.organization_id = {_BOUND_ORG} "
    f"RETURNING {_LIST_COLUMNS}"
)

_DELETE_CODES_SQL = (
    "DELETE FROM studio_codes "
    f"WHERE organization_id = {_BOUND_ORG} AND list_id = CAST(:lid AS uuid)"
)

_INSERT_CODES_SQL = (
    "INSERT INTO studio_codes (organization_id, list_id, code, code_key, display) "
    f"SELECT {_BOUND_ORG}, CAST(:lid AS uuid), t.c, lower(t.c), t.d "
    "FROM unnest(CAST(:codes AS text[]), CAST(:displays AS text[])) AS t(c, d)"
)

#: The codes that start with the query, case folded. ``code_key`` is
#: lower(code) in the "C" collation, so the range holds each key that starts
#: with lower(:p). Only leakproof comparisons touch the column, so the app
#: role gets ``studio_codes_prefix_idx`` under FORCE RLS
#: (docs/rls_and_indexes.md). U+10FFFF is the last code point.
_IN_PREFIX = "(code_key >= lower(:p) AND code_key < lower(:p) || chr(1114111))"
#: The LIKE pattern of a search inside the display text. ``:q`` is escaped.
_INSIDE = "'%' || lower(:q) || '%'"
_STARTS = "lower(:q) || '%'"

_PREFIX_SQL = (
    "SELECT code, display FROM studio_codes "
    f"WHERE organization_id = {_BOUND_ORG} AND list_id = CAST(:lid AS uuid) "
    f"AND {_IN_PREFIX} "
    "ORDER BY code_key, code LIMIT :n"
)

_DISPLAY_SQL = (
    "SELECT code, display FROM studio_codes "
    f"WHERE organization_id = {_BOUND_ORG} AND list_id = CAST(:lid AS uuid) "
    f"AND lower(display) LIKE {_INSIDE} ESCAPE '\\' "
    f"AND NOT {_IN_PREFIX} "
    f"ORDER BY (lower(display) LIKE {_STARTS} ESCAPE '\\') DESC, "
    "char_length(display), code LIMIT :n"
)

#: SQLSTATE of a CHECK and of a unique key.
_CHECK = "23514"
_UNIQUE = "23505"


class CodeListError(ValueError):
    """A refused import or search. The text never echoes a value."""


@dataclass(frozen=True)
class CodeList:
    """The head of one code list."""

    id: str
    system: str
    name: str
    licence_note: str | None
    imported_by: str
    code_count: int
    created_at: datetime | None


@dataclass(frozen=True)
class Code:
    """One code of a list and its display text."""

    code: str
    display: str


@dataclass(frozen=True)
class SearchResult:
    """The answer of one search. ``licence_note`` is the note of the list."""

    system: str
    name: str
    licence_note: str | None
    codes: tuple[Code, ...]


def _list(row: Any) -> CodeList:
    return CodeList(id=str(row[0]), system=str(row[1]), name=str(row[2]),
                    licence_note=None if row[3] is None else str(row[3]),
                    imported_by=str(row[4]), code_count=int(row[5]), created_at=row[6])


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = getattr(exc, "orig", None)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return None if code is None else str(code)


def _system(system: Any) -> str:
    if not is_code_system(system):
        raise CodeListError("A code system is 1 to 32 characters from A-Z a-z 0-9 . _ -.")
    return str(system)


def _text(value: Any, *, most: int, what: str) -> str:
    clean = value.strip() if isinstance(value, str) else ""
    if (not 1 <= len(clean) <= most or not storable_text(clean)
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in clean)):
        raise CodeListError(f"{what} is text of 1 to {most} characters, "
                            "with no control character.")
    return clean


def _licence(note: Any) -> str | None:
    if note is None or (isinstance(note, str) and not note.strip()):
        return None
    if not isinstance(note, str):
        raise CodeListError(f"A licence note is text of at most {MAX_LICENCE} characters.")
    clean = note.strip()
    if len(clean) > MAX_LICENCE or not storable_text(clean):
        raise CodeListError(f"A licence note is text of at most {MAX_LICENCE} characters.")
    return clean


def _importer(address: Any) -> str:
    clean = address.strip().lower() if isinstance(address, str) else ""
    if "@" not in clean or not storable_text(clean):
        raise CodeListError("The importer is the address of the session.")
    return clean


def check_rows(rows: Iterable[Sequence[Any]]) -> tuple[list[str], list[str]]:
    """The codes and the display texts of *rows*, checked. Pure, so a caller
    runs it before it opens a session. Each row is ``(code, display)``. It
    raises :class:`CodeListError` with the number of the first bad row (1 is
    the first row), for a bad code, a bad display text, a code that repeats,
    and more than :data:`MAX_CODES` rows."""
    codes: list[str] = []
    displays: list[str] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, start=1):
        if number > MAX_CODES:
            raise CodeListError(f"A code list holds at most {MAX_CODES} codes.")
        if isinstance(row, str | bytes) or not isinstance(row, Sequence) or len(row) != 2:
            raise CodeListError(f"Row {number} is not a pair of a code and its display text.")
        code, display = row[0], row[1]
        if not is_code(code):
            raise CodeListError(
                f"Row {number}: a code is 1 to {MAX_CODED_CHARS} characters, with no "
                "control character and no space at either end.")
        if code in seen:
            raise CodeListError(f"Row {number}: the code is in an earlier row too.")
        seen.add(code)
        displays.append(_text(display, most=MAX_DISPLAY, what=f"Row {number}: a display"))
        codes.append(code)
    if not codes:
        raise CodeListError("A code list holds at least one code.")
    return codes, displays


def escape_like(query: str) -> str:
    """*query* with the LIKE wildcards ``%`` and ``_`` and the escape ``\\``
    escaped, so each one matches itself."""
    return query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _lock(db: Any, system: str) -> None:
    row = (await db.execute(text(_LOCK_SQL), {"system": system})).first()
    if row is None or not row[0]:
        raise CodeListError("No tenant is bound.")


async def get_list(db: Any, system: str) -> CodeList | None:
    """The list of the code system *system* in the bound org, or None."""
    row = (await db.execute(text(_GET_SQL), {"system": _system(system)})).first()
    return None if row is None else _list(row)


async def import_list(db: Any, *, system: str, name: str, licence_note: str | None,
                      rows: Iterable[Sequence[Any]], imported_by: str) -> CodeList:
    """Write the list of *system* in the bound org, and replace its codes with
    *rows*. All writes run in the transaction of *db*, so a failure keeps the
    old list whole. *imported_by* is the address of the session, never a
    value of a request body. Raises :class:`CodeListError`."""
    sys_name = _system(system)
    clean_name = _text(name, most=MAX_NAME, what="A list name")
    licence = _licence(licence_note)
    importer = _importer(imported_by)
    codes, displays = check_rows(rows)
    await _lock(db, sys_name)
    try:
        row = (await db.execute(text(_UPSERT_SQL), {
            "system": sys_name, "name": clean_name, "licence": licence,
            "importer": importer, "n": len(codes)})).first()
        if row is None:
            raise CodeListError("No tenant is bound.")
        head = _list(row)
        await db.execute(text(_DELETE_CODES_SQL), {"lid": head.id})
        for start in range(0, len(codes), _CHUNK):
            await db.execute(text(_INSERT_CODES_SQL), {
                "lid": head.id, "codes": codes[start:start + _CHUNK],
                "displays": displays[start:start + _CHUNK]})
    except DBAPIError as exc:
        if _sqlstate(exc) in (_CHECK, _UNIQUE):
            raise CodeListError("The list does not fit the rules of the store.") from None
        raise
    return head


async def search(db: Any, *, system: str, q: str, limit: int = 20) -> SearchResult | None:
    """The codes of the list of *system* that match *q*: the codes that start
    with *q* first, then the codes whose display text holds *q*. Case does
    not count. At most *limit* codes, and *limit* is 1 to :data:`MAX_LIMIT`.
    None when the bound org holds no list of *system*."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise CodeListError(f"A search returns 1 to {MAX_LIMIT} codes.")
    clean = q.strip() if isinstance(q, str) else ""
    if (len(clean) > MAX_QUERY or not storable_text(clean)
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in clean)):
        raise CodeListError(f"A search query is text of at most {MAX_QUERY} characters.")
    head = await get_list(db, system)
    if head is None:
        return None
    found: list[Code] = []
    if clean:
        binds = {"lid": head.id, "p": clean, "q": escape_like(clean), "n": limit}
        found = [Code(str(r[0]), str(r[1]))
                 for r in (await db.execute(text(_PREFIX_SQL), binds)).all()]
        if len(found) < limit:
            binds["n"] = limit - len(found)
            found += [Code(str(r[0]), str(r[1]))
                      for r in (await db.execute(text(_DISPLAY_SQL), binds)).all()]
    return SearchResult(system=head.system, name=head.name,
                        licence_note=head.licence_note, codes=tuple(found))
