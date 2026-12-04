"""WS-STU C23b-1 — the code list store, the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/C23b.md``. Code:
``gateway/studio/code_lists_store.py`` (the one module that names the two
tables) and the migration that adds ``studio_code_lists`` (616 at build),
found by its CONTENT, never by number (R1). The R8 half is
``tests/unit/test_studio_code_lists_r8.py``.

**Acceptance (hermetic).**

a. A code follows the rule of C23a: 1 to 64 characters, no control
   character, no space at either end. A bad code, a repeated code, a bad
   display text and more than ``MAX_CODES`` rows are refused, and the text
   names the row number and never the value.
b. A search escapes the LIKE wildcards, and takes a limit of 1 to 50.
c. The migration is expand-only and tenant-scoped with FORCE RLS and the
   NULLIF policy. The caps of the store match the checks of the tables.
d. One module runs SQL on the tables. Each statement names the bound org.
   No function takes an org.
e. The store is dark: no route, no chat tool and no screen imports it.
f. The R8 half is in the ``must_run`` list. No row of a real code system
   ships in a test or in the migration.
"""

from __future__ import annotations

import asyncio
import inspect
import re
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.studio_fields import MAX_CODED_CHARS, is_code, is_code_system
from gateway.studio import code_lists_store as store
from gateway.studio.code_lists_store import CodeListError, check_rows, escape_like

_ROOT = Path(__file__).resolve().parents[2]
_STORE = _ROOT / "apps/services/gateway/gateway/studio/code_lists_store.py"
_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "CREATE TABLE IF NOT EXISTS studio_code_lists" in p.read_text(encoding="utf-8"))
_R8 = _ROOT / "tests/unit/test_studio_code_lists_r8.py"


# ── a. The rows ──────────────────────────────────────────────────────────


def test_good_rows_pass_and_the_display_is_trimmed() -> None:
    codes, displays = check_rows([("X-0001", " Made-up finding one "), ("X.2", "Two")])
    assert codes == ["X-0001", "X.2"]
    assert displays == ["Made-up finding one", "Two"]


@pytest.mark.parametrize("code", [
    "", " X-1", "X-1 ", "X\t1", "X\x7f1", "X\x001", "X" * (MAX_CODED_CHARS + 1), 42, None])
def test_a_bad_code_is_refused_with_its_row_number(code: object) -> None:
    secret = "SECRET-VALUE"
    with pytest.raises(CodeListError) as err:
        check_rows([("X-1", secret), (code, secret)])
    assert str(err.value).startswith("Row 2:")
    assert secret not in str(err.value)
    if isinstance(code, str) and code:
        assert code not in str(err.value)


def test_the_store_and_the_field_check_share_one_code_rule() -> None:
    assert is_code("X" * MAX_CODED_CHARS)
    assert not is_code("X" * (MAX_CODED_CHARS + 1))
    src = _STORE.read_text(encoding="utf-8")
    assert "is_code(code)" in src
    assert is_code_system("X-sys.1") and not is_code_system("a b")


#: The control characters that ``is_code`` refuses, and the CHECK
#: ``studio_codes_code`` names by code point: U+0001 to U+001F and U+007F.
_CHECK_CONTROL = re.compile("[\x01-\x1f\x7f]")


@pytest.mark.parametrize("point", range(0x01, 0xA0))
def test_is_code_and_the_check_agree_on_each_control_point(point: int) -> None:
    """The CHECK of the migration and ``is_code`` refuse the same set of
    characters inside a code. The C1 set (U+0080 to U+009F) passes both.
    The R8 suite inserts U+0001, U+007F and U+0085 on a real Postgres."""
    code = f"X{chr(point)}1"
    assert is_code(code) is (_CHECK_CONTROL.search(code) is None), hex(point)
    assert "[\\x01-\\x1f\\x7f]" in _body()


def test_a_repeated_code_is_refused() -> None:
    with pytest.raises(CodeListError, match="Row 3: the code is in an earlier row too"):
        check_rows([("X-1", "a"), ("X-2", "b"), ("X-1", "c")])


@pytest.mark.parametrize("display", ["", "   ", "a\nb", "x" * 501, None])
def test_a_bad_display_is_refused(display: object) -> None:
    with pytest.raises(CodeListError, match=r"^Row 1: a display"):
        check_rows([("X-1", display)])


@pytest.mark.parametrize("row", ["X-1", ("X-1",), ("X-1", "a", "b"), b"ab", 7])
def test_a_row_that_is_not_a_pair_is_refused(row: object) -> None:
    with pytest.raises(CodeListError, match="not a pair"):
        check_rows([row])


def test_no_rows_is_refused() -> None:
    with pytest.raises(CodeListError, match="at least one code"):
        check_rows([])


def test_the_cap_of_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "MAX_CODES", 3)
    check_rows([(f"X-{i}", "d") for i in range(3)])
    with pytest.raises(CodeListError, match="at most 3 codes"):
        check_rows([(f"X-{i}", "d") for i in range(4)])


@pytest.mark.parametrize(("kwargs", "match"), [
    ({"system": "a b"}, "code system"),
    ({"system": "X" * 33}, "code system"),
    ({"name": ""}, "list name"),
    ({"name": "x" * 121}, "list name"),
    ({"licence_note": "x" * 2001}, "licence note"),
    ({"imported_by": "nobody"}, "address of the session"),
    ({"rows": [("bad code ", "d")]}, "Row 1"),
])
def test_import_refuses_before_any_sql(kwargs: dict, match: str) -> None:
    class _NoDB:
        async def execute(self, *_a: object, **_k: object) -> None:
            raise AssertionError("no SQL may run before the checks pass")

    args = {"system": "X-SYS", "name": "Made-up list", "licence_note": None,
            "rows": [("X-1", "d")], "imported_by": "ana@example.test", **kwargs}
    with pytest.raises(CodeListError, match=match):
        asyncio.run(store.import_list(_NoDB(), **args))


def test_import_takes_no_org() -> None:
    params = inspect.signature(store.import_list).parameters
    assert "organization_id" not in params and "org" not in params
    assert list(params)[1:] == ["system", "name", "licence_note", "rows", "imported_by"]
    for fn in (store.search, store.get_list):
        assert not any("org" in p for p in inspect.signature(fn).parameters)


# ── b. The search ────────────────────────────────────────────────────────


def test_escape_like_escapes_each_wildcard() -> None:
    assert escape_like("a%b_c\\d") == "a\\%b\\_c\\\\d"
    assert escape_like("X-01") == "X-01"


@pytest.mark.parametrize("limit", [0, 51, -1, True, 2.5])
def test_a_search_limit_out_of_range_is_refused(limit: object) -> None:
    with pytest.raises(CodeListError, match="1 to 50"):
        asyncio.run(store.search(object(), system="X-SYS", q="a", limit=limit))


def test_the_display_search_escapes_and_the_prefix_search_takes_no_pattern() -> None:
    """The display search is a LIKE on the escaped query. The prefix search is
    a range of leakproof text comparisons on ``code_key``, so it takes the
    plain query ``:p`` and holds no LIKE (docs/rls_and_indexes.md)."""
    display = store._DISPLAY_SQL
    assert display.count("ESCAPE '\\'") == 2
    assert "lower(display) LIKE '%' || lower(:q) || '%' ESCAPE" in display
    prefix = store._PREFIX_SQL
    assert "LIKE" not in prefix.upper() and ":q" not in prefix
    assert "code_key >= lower(:p) AND code_key < lower(:p) || chr(1114111)" in prefix
    assert "ORDER BY code_key, code" in prefix
    assert "lower(code)" not in prefix and "lower(code)" not in display


# ── c. The migration ─────────────────────────────────────────────────────


def _body() -> str:
    sql = _MIGRATION.read_text(encoding="utf-8")
    return "\n".join(re.sub(r"--.*$", "", line) for line in sql.splitlines())


def test_the_migration_is_tenant_scoped_and_expand_only() -> None:
    body = _body()
    assert len(re.findall(r"REFERENCES organization \(id\) ON DELETE CASCADE\s+"
                          r"DEFAULT current_setting\('app.tenant_id', true\)::uuid", body)) == 2
    for table in ("studio_code_lists", "studio_codes"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in body
        assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY" in body
        assert f"CREATE POLICY {table}_tenant_isolation ON {table}" in body
    nullif = "(organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    assert body.count(f"USING      {nullif}") == 2
    assert body.count(f"WITH CHECK {nullif}") == 2
    assert "AND relforcerowsecurity" in body
    assert ("FOREIGN KEY (organization_id, list_id)\n"
            "        REFERENCES studio_code_lists (organization_id, id) ON DELETE CASCADE") in body
    assert "UNIQUE (organization_id, system)" in body
    assert "PRIMARY KEY (organization_id, list_id, code)" in body
    # No trigram index: the app role could never use it (the row says why).
    assert "gin" not in body.lower().split() and "trgm" not in body.lower()
    assert "code !~ '[\\x01-\\x1f\\x7f]'" in body and "[[:cntrl:]]" not in body
    assert 'code_key         TEXT COLLATE "C" NOT NULL' in body
    assert "CHECK (code_key = lower(code))" in body
    assert "ON studio_codes (organization_id, list_id, code_key)" in body
    assert "lower(t.c)" in store._INSERT_CODES_SQL
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "ALTER COLUMN", "DROP INDEX",
                 "INSERT INTO", "COPY "):
        assert word not in body.upper(), word
    assert "studio_code_maps" not in body
    assert "CREATE TABLE IF NOT EXISTS" in body and "CREATE INDEX IF NOT EXISTS" in body


def test_the_caps_of_the_store_match_the_checks_of_the_tables() -> None:
    body = _body()
    assert f"code_count BETWEEN 0 AND {store.MAX_CODES})" in body
    assert f"char_length(name) BETWEEN 1 AND {store.MAX_NAME})" in body
    assert f"char_length(licence_note) BETWEEN 1 AND {store.MAX_LICENCE})" in body
    assert f"char_length(display) BETWEEN 1 AND {store.MAX_DISPLAY})" in body
    assert f"char_length(code) BETWEEN 1 AND {MAX_CODED_CHARS}" in body
    assert "system ~ '^[A-Za-z0-9._-]{1,32}$'" in body
    assert store.MAX_CODES == 200_000 and store.MAX_LIMIT == 50


# ── d. One module, the bound org ─────────────────────────────────────────

_TABLE_SQL = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+studio_code(?:_lists|s)\b",
                        re.IGNORECASE)


def test_one_module_runs_sql_on_the_tables() -> None:
    hits = sorted(
        p.relative_to(_ROOT).as_posix()
        for top in ("apps", "packages") for p in (_ROOT / top).rglob("*.py")
        if "node_modules" not in p.parts and ".venv" not in p.parts
        and _TABLE_SQL.search(p.read_text(encoding="utf-8", errors="replace")))
    assert hits == ["apps/services/gateway/gateway/studio/code_lists_store.py"], hits


def test_each_statement_of_the_store_names_the_bound_org() -> None:
    names = [n for n in dir(store) if n.endswith("_SQL") and n.startswith("_")]
    assert sorted(names) == sorted([
        "_LOCK_SQL", "_GET_SQL", "_UPSERT_SQL", "_DELETE_CODES_SQL", "_INSERT_CODES_SQL",
        "_PREFIX_SQL", "_DISPLAY_SQL"])
    for name in names:
        assert store._BOUND_ORG in getattr(store, name), name
    for name in ("_GET_SQL", "_DELETE_CODES_SQL", "_PREFIX_SQL", "_DISPLAY_SQL"):
        assert f"organization_id = {store._BOUND_ORG}" in getattr(store, name), name
    assert f"VALUES ({store._BOUND_ORG}," in store._UPSERT_SQL
    assert f"SELECT {store._BOUND_ORG}, CAST(:lid AS uuid)" in store._INSERT_CODES_SQL
    assert ":org" not in "".join(getattr(store, n) for n in names)


# ── e. Dark ──────────────────────────────────────────────────────────────


def test_the_store_is_dark() -> None:
    """No module imports the store yet. The route slice adds the first."""
    word = re.compile(r"\bcode_lists_store\b")
    hits = sorted(
        p.relative_to(_ROOT).as_posix()
        for top in ("apps", "packages") for p in (_ROOT / top).rglob("*.py")
        if "node_modules" not in p.parts and ".venv" not in p.parts and p != _STORE
        and word.search(p.read_text(encoding="utf-8", errors="replace")))
    assert hits == [], hits


# ── f. The R8 half, and no licensed data ─────────────────────────────────


def test_the_r8_suite_is_in_the_must_run_list() -> None:
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_studio_code_lists_r8.py" in r8_lists.must_run()


def test_no_real_code_system_data_ships() -> None:
    """The tests and the migration use made-up codes such as ``X-00001``. A
    code in the shape of a real system (a letter, two digits, a dot and more
    digits, or digits, a dash and one check digit) is never in them."""
    real = re.compile(r"\b(?:[A-TV-Z][0-9]{2}\.[0-9]{1,4}|[0-9]{3,5}-[0-9])\b")
    for path in (_STORE, _MIGRATION, Path(__file__), _R8):
        src = path.read_text(encoding="utf-8")
        assert real.search(src) is None, (path.name, real.search(src))
