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

⚠️ **The display search is a substring match with no index.** LIKE is not
leakproof, so under FORCE RLS no index could serve it as the app role
(``docs/rls_and_indexes.md``). It reads the rows of one list and tests each
one. The R8 suite measures it on 50,000 codes.

**The favourites (C23c, task 3349).** ``studio_code_favourites`` (619 at
build) holds the codes that one member marked in one list. Spec:
``project-docs/specs/ai_studio_rows/C23c.md``. Each function takes ``member``
as a keyword, and the caller gives it from the authenticated session, never
from a request body. RLS checks the org only, so each statement names the
member too. A search with a member shows the favourites that match first.
:func:`add_favourite` holds the cap :data:`MAX_FAVOURITES` under an advisory
lock of the org, the list and the member. A favourite whose code left the
list stays, and the search does not show it. The R8 suite is
``tests/unit/test_studio_code_favourites_r8.py``.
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
#: The most favourites of one member in one list. The store holds it under an
#: advisory lock, because a CHECK cannot count rows.
MAX_FAVOURITES = 200
#: The most characters of the address of a member. The CHECK
#: ``studio_code_favourites_email`` holds it too.
MAX_MEMBER = 320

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
#: The LIKE pattern of the substring match on the display text. ``:q`` is escaped.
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

# ── The favourites (C23c) ──────────────────────────────────────────────────

#: The lock of the favourites of one member in one list, until the
#: transaction ends. The first column is false when no tenant is bound. It
#: makes the count and the insert of :func:`add_favourite` one step, so two
#: concurrent adds cannot pass the cap.
_FAV_LOCK_SQL = (
    f"SELECT {_BOUND_ORG} IS NOT NULL, pg_advisory_xact_lock(hashtextextended("
    f"'studio_code_favourites:' || CAST({_BOUND_ORG} AS text) || ':' || :lid "
    "|| ':' || :member, 0))"
)

#: The rows of one member in one list. ``member_email`` is the address of the
#: session, because RLS checks the org only.
_FAV_OF_MEMBER = (
    f"organization_id = {_BOUND_ORG} AND list_id = CAST(:lid AS uuid) "
    "AND member_email = :member"
)

#: Does the list hold the code, is it a favourite already, and how many
#: favourites does the member hold in the list.
_FAV_STATE_SQL = (
    "SELECT EXISTS (SELECT 1 FROM studio_codes "
    f"WHERE organization_id = {_BOUND_ORG} AND list_id = CAST(:lid AS uuid) "
    "AND code = :code), "
    f"EXISTS (SELECT 1 FROM studio_code_favourites WHERE {_FAV_OF_MEMBER} "
    "AND code = :code), "
    f"(SELECT count(*) FROM studio_code_favourites WHERE {_FAV_OF_MEMBER})"
)

_FAV_INSERT_SQL = (
    "INSERT INTO studio_code_favourites (organization_id, list_id, member_email, code) "
    f"VALUES ({_BOUND_ORG}, CAST(:lid AS uuid), :member, :code) "
    "ON CONFLICT (organization_id, list_id, member_email, code) DO NOTHING"
)

_FAV_DELETE_SQL = (
    f"DELETE FROM studio_code_favourites WHERE {_FAV_OF_MEMBER} AND code = :code"
)

#: Each favourite of the member in the list. A favourite whose code left the
#: list has no display text (NULL).
_FAV_LIST_SQL = (
    "SELECT f.code, c.display, f.created_at FROM studio_code_favourites f "
    "LEFT JOIN studio_codes c ON c.organization_id = f.organization_id "
    "AND c.list_id = f.list_id AND c.code = f.code "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.list_id = CAST(:lid AS uuid) "
    "AND f.member_email = :member "
    'ORDER BY lower(f.code) COLLATE "C", f.code'
)

#: The favourites of the member that match the query: the code starts with
#: it, or the display text holds it. The inner join hides a favourite whose
#: code left the list. Each comparison on the keys is leakproof, so the app
#: role reads the favourites by ``studio_code_favourites_pkey`` and each code
#: by ``studio_codes_pkey`` under FORCE RLS. An empty query matches each
#: favourite.
_FAV_SEARCH_SQL = (
    "SELECT c.code, c.display FROM studio_code_favourites f "
    "JOIN studio_codes c ON c.organization_id = f.organization_id "
    "AND c.list_id = f.list_id AND c.code = f.code "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.list_id = CAST(:lid AS uuid) "
    "AND f.member_email = :member "
    f"AND c.organization_id = {_BOUND_ORG} AND c.list_id = CAST(:lid AS uuid) "
    f"AND ({_IN_PREFIX} OR lower(c.display) LIKE {_INSIDE} ESCAPE '\\') "
    "ORDER BY c.code_key, c.code LIMIT :n"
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
    """One code of a list and its display text. ``favourite`` is true when
    the code is a favourite of the member of the search (C23c)."""

    code: str
    display: str
    favourite: bool = False


@dataclass(frozen=True)
class Favourite:
    """One favourite of a member. ``display`` is None when the code left the
    list, so a search does not show it."""

    code: str
    display: str | None
    created_at: datetime | None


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


def _member(address: Any) -> str:
    clean = address.strip().lower() if isinstance(address, str) else ""
    if ("@" not in clean or len(clean) > MAX_MEMBER or not storable_text(clean)
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in clean)):
        raise CodeListError("The member is the address of the session.")
    return clean


def _code(code: Any) -> str:
    if not is_code(code):
        raise CodeListError(
            f"A code is 1 to {MAX_CODED_CHARS} characters, with no control character "
            "and no space at either end.")
    return str(code)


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


async def search(db: Any, *, system: str, q: str, limit: int = 20,
                 member: str | None = None) -> SearchResult | None:
    """The codes of the list of *system* that match *q*: the codes that start
    with *q* first, then the codes whose display text holds *q*. Case does
    not count. At most *limit* codes, and *limit* is 1 to :data:`MAX_LIMIT`.
    None when the bound org holds no list of *system*.

    With *member* (the address of the session, never a value of a request
    body), the favourites of the member that match *q* come first, in the
    order of the code key, with ``favourite`` true. A code shows once. An
    empty *q* with a member answers the favourites of the member."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise CodeListError(f"A search returns 1 to {MAX_LIMIT} codes.")
    clean = q.strip() if isinstance(q, str) else ""
    if (len(clean) > MAX_QUERY or not storable_text(clean)
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in clean)):
        raise CodeListError(f"A search query is text of at most {MAX_QUERY} characters.")
    who = None if member is None else _member(member)
    head = await get_list(db, system)
    if head is None:
        return None
    binds: dict[str, Any] = {"lid": head.id, "p": clean, "q": escape_like(clean), "n": limit}
    found: list[Code] = []
    if who is not None:
        found = [Code(str(r[0]), str(r[1]), favourite=True)
                 for r in (await db.execute(
                     text(_FAV_SEARCH_SQL), {**binds, "member": who})).all()]
    seen = {c.code for c in found}
    # A favourite can come back from the two statements below. Each one asks
    # for len(seen) more rows, and the loop drops the ones in ``seen``.
    if clean:
        for sql in (_PREFIX_SQL, _DISPLAY_SQL):
            want = limit - len(found)
            if want <= 0:
                break
            binds["n"] = want + len(seen)
            rows = (await db.execute(text(sql), binds)).all()
            found += [Code(str(r[0]), str(r[1])) for r in rows
                      if str(r[0]) not in seen][:want]
    return SearchResult(system=head.system, name=head.name,
                        licence_note=head.licence_note, codes=tuple(found))


async def add_favourite(db: Any, *, system: str, code: str, member: str) -> bool:
    """Mark *code* of the list of *system* as a favourite of *member*. True
    when the mark is new, false when it was there already. *member* is the
    address of the session, never a value of a request body. Refuses a code
    that the list does not hold, and a favourite past :data:`MAX_FAVOURITES`
    for the member in the list. Raises :class:`CodeListError`."""
    sys_name = _system(system)
    clean = _code(code)
    who = _member(member)
    head = await get_list(db, sys_name)
    if head is None:
        raise CodeListError("The org holds no list of this code system.")
    binds = {"lid": head.id, "member": who, "code": clean}
    lock = (await db.execute(text(_FAV_LOCK_SQL), binds)).first()
    if lock is None or not lock[0]:
        raise CodeListError("No tenant is bound.")
    in_list, marked, count = (await db.execute(text(_FAV_STATE_SQL), binds)).one()
    if not in_list:
        raise CodeListError("The list does not hold this code.")
    if marked:
        return False
    if int(count) >= MAX_FAVOURITES:
        raise CodeListError(
            f"A member holds at most {MAX_FAVOURITES} favourites in one list.")
    try:
        await db.execute(text(_FAV_INSERT_SQL), binds)
    except DBAPIError as exc:
        if _sqlstate(exc) in (_CHECK, _UNIQUE):
            raise CodeListError("The favourite does not fit the rules of the store.") from None
        raise
    return True


async def remove_favourite(db: Any, *, system: str, code: str, member: str) -> bool:
    """Remove *code* from the favourites of *member* in the list of
    *system*. True when a row went. The code need not be in the list now."""
    sys_name = _system(system)
    clean = _code(code)
    who = _member(member)
    head = await get_list(db, sys_name)
    if head is None:
        return False
    result = await db.execute(text(_FAV_DELETE_SQL),
                              {"lid": head.id, "member": who, "code": clean})
    return bool(result.rowcount)


async def list_favourites(db: Any, *, system: str,
                          member: str) -> tuple[Favourite, ...] | None:
    """Each favourite of *member* in the list of *system*, in the order of
    the code key. A favourite whose code left the list has ``display`` None.
    None when the bound org holds no list of *system*."""
    sys_name = _system(system)
    who = _member(member)
    head = await get_list(db, sys_name)
    if head is None:
        return None
    rows = (await db.execute(text(_FAV_LIST_SQL), {"lid": head.id, "member": who})).all()
    return tuple(Favourite(code=str(r[0]), display=None if r[1] is None else str(r[1]),
                           created_at=r[2]) for r in rows)
