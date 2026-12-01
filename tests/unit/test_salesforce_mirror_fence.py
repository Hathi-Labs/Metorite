"""R7 fence: no read of the generic store returns a Salesforce row or field,
outside the mirror and its one reader (WS-MIR MIR-1b review F2, MIR-12a MS5,
``crm_connectors.md`` §4.7 and §7.3).

A Zoho module can take the name ``SF_<Object>`` after the Salesforce mirror
wrote rows under it. So each statement that reads or changes a store of the
mirror names a filter that leaves out Salesforce:

* ``crm_module_records``: ``NOT_SALESFORCE``, ``ext_source IS DISTINCT FROM
  'salesforce'``, ``ext_source <> 'salesforce'``, ``ext_source = 'zoho'``,
  ``ext_source = :src`` or ``ext_source = :ext_source``.
* ``crm_field_defs``: ``NOT_SALESFORCE_FIELD``, ``source IS DISTINCT FROM
  'salesforce'``, ``source <> 'salesforce'``, ``source`` of Zoho or Metorite,
  ``source = :src``, or an explicit native entity (``entity = 'deal'``).

A statement that names ``ext_source = 'salesforce'`` or ``source =
'salesforce'`` reads the copy. It fails unless :data:`SALESFORCE_READS` names
it. A bare ``'salesforce'`` is no filter.

**Which files (MS5).** The scan reads every ``.py`` file under ``apps/`` and
``packages/`` that names ``crm_module_records`` or ``crm_field_defs``. It has
no closed list. The two named exceptions are :data:`EXCEPTIONS`: the runner
of the mirror and the reader of MIR-4. Each other statement that the rule
cannot prove is in :data:`CALLER_WHERE`, :data:`ID_JOIN`,
:data:`SALESFORCE_READS` or :data:`FIELD_NATIVE`, with its reason. Each entry
matches exactly one statement.

**How it reads a statement (review F2).** ``ast.unparse`` gives the text of
each simple statement, so adjacent string literals are one literal. The scan
folds case and white space. For each ``FROM``, ``JOIN`` or ``UPDATE`` of a
table, the filter must be in the same query level: a filter inside a
subquery ``(SELECT ...)`` does not count for the outer query, and a filter of
the outer query does not count for a subquery.

**The limit of the scan.** A statement that builds the table name at run
time (``FROM {table}``) is out of its sight. The R8 suite
``test_salesforce_mirror_r8.py`` proves the behaviour of each path of §4.8.
This file needs no database.

The mutation that breaks each test:

- ``test_each_read_of_the_generic_store_leaves_out_salesforce``: drop the
  Salesforce filter from a statement of any discovered file.
- ``test_a_planted_file_fails_the_scan`` and the planted forms: go back to
  the closed list of 11 files, drop ``join`` from :data:`_REF`, match the
  exact text again, count a filter of a subquery, or count a bare
  ``'salesforce'`` as a filter (the planted ``name = 'salesforce'`` line).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps" / "services" / "gateway" / "gateway"

#: The trees that the scan reads (MS5).
SCAN_ROOTS = (ROOT / "apps", ROOT / "packages")

#: A file that names one of these joins the scan.
TABLES = ("crm_module_records", "crm_field_defs")

#: The two named exceptions (MS5): the runner, the claim and the delete of
#: the mirror, and the reader of MIR-4 (``crm_connectors.md`` §7.4, not
#: built yet). Each reads the copy on purpose.
EXCEPTIONS: frozenset[Path] = frozenset({
    GATEWAY / "crm_sync" / "salesforce_mirror.py",
    GATEWAY / "crm_sync" / "salesforce_mirror_read.py",
})

#: A path segment that is never source.
_NOT_SOURCE = frozenset({".venv", "node_modules", "__pycache__", ".git"})

#: ``table: (filters, the read of the copy)``, on the folded text.
RULES: dict[str, tuple[tuple[str, ...], str]] = {
    "crm_module_records": ((
        r"\bnot_salesforce\b",
        r"ext_source\s+is\s+distinct\s+from\s+'salesforce'",
        r"ext_source\s*<>\s*'salesforce'",
        r"ext_source\s*=\s*'zoho'",
        r"ext_source\s*=\s*:(?:src|ext_source)\b",
    ), r"ext_source\s*=\s*'salesforce'"),
    "crm_field_defs": ((
        r"\bnot_salesforce_field\b",
        r"\bsource\s+is\s+distinct\s+from\s+'salesforce'",
        r"\bsource\s*<>\s*'salesforce'",
        r"\bsource\s*=\s*'(?:zoho|metorite)'",
        r"\bsource\s+in\s*\(\s*'(?:zoho|metorite)'(?:\s*,\s*'(?:zoho|metorite)')*\s*\)",
        r"\bsource\s*=\s*:src\b",
        r"\bentity\s*=\s*'(?!module:)[a-z_]+'",
    ), r"\bsource\s*=\s*'salesforce'"),
}

#: A reference to a table: ``FROM``, ``JOIN`` or ``UPDATE``, then the name.
_REF = r"\b(?:from|join|update)\s+{table}\b"

#: ``(path under the gateway package, text in the statement)``: a statement
#: whose WHERE a caller builds, and where that WHERE gets its filter.
CALLER_WHERE: dict[tuple[str, str], str] = {
    ("routes/crm/modules.py", "select count(*) from crm_module_records{source}{query.where}"):
        "list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "select {_columns} from crm_module_records{source}{query.where}"):
        "list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "select count(*) from crm_module_records{source}{where_sql}"):
        "_find_rows: list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "select {_columns} from crm_module_records{source}{where_sql}"):
        "_find_rows: list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/field_sql.py",
     "from crm_module_records{detoast_join} cross join lateral unnest("):
        "the caller passes module_where (NOT_SALESFORCE) or the list contract",
}

#: ``(path, text)``: a join that reaches a record by the id that another
#: table holds. The other table holds no id of a Salesforce row.
ID_JOIN: dict[tuple[str, str], str] = {
    ("routes/crm/note_search.py", "left join crm_module_records m on m.id = a.module_record_id"):
        "the id comes from crm_activities, and the mirror writes no crm_activities row",
}

#: ``(path, text)``: a statement outside the exceptions that reads the copy.
SALESFORCE_READS: dict[tuple[str, str], str] = {
    ("routes/crm/core.py", "_salesforce_count_sql = "):
        "the CRM start over counts the Salesforce rows that it deletes (§4.8). "
        "A count, no row value",
}

#: ``(path, text)``: a read of ``crm_field_defs`` whose entity the code binds
#: to a native entity (``lead``, ``contact``, ``company`` or ``deal``), or
#: whose rows a native key picks. A Salesforce field has the entity
#: ``module:SF_<Object>`` and no section, so none of these reach one.
FIELD_NATIVE: dict[tuple[str, str], str] = {
    ("routes/crm/convert_mapping.py", "_fields_sql = "):
        "_fields is called with 'lead' and TARGET_ENTITIES (contact, company, deal) only",
    ("routes/crm/core.py",
     "{'entity': field_entity_by_slug[entity.slug]}"):
        "the entity is FIELD_ENTITY_BY_SLUG of a core slug",
    ("routes/crm/export.py", "_custom_columns_sql = "):
        "custom_columns binds FIELD_ENTITY_BY_SLUG[entity.slug]",
    ("routes/crm/field_studio.py", "_lookup_defs_sql = "):
        "the caller binds ENTITY_BY_SLUG[slug]",
    ("routes/crm/field_studio.py", "_field_row_sql = "):
        "_field_row binds ENTITY_BY_SLUG[slug], and the edit binds checked_slug",
    ("routes/crm/field_studio.py", "_layout_rows_sql = "):
        "the order binds checked_slug(entity), a core entity or a 422",
    ("routes/crm/field_studio.py", "select max(position) from crm_field_defs"):
        "the entity is ENTITY_BY_SLUG[slug]",
    ("routes/crm/field_studio.py", "update crm_field_defs set {sets}"):
        "the edit binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set position = :p"):
        "the order binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set retired_at = now()"):
        "the retire binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set retired_at = null"):
        "the restore binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set section_id = null"):
        "by the id of a section that the statement before reads for checked_slug(entity). "
        "A Salesforce field has no section",
    ("routes/crm/field_studio.py", "select key from crm_field_defs where entity = :entity"):
        "the add binds checked_slug(entity)",
    ("routes/crm/fields.py",
     "from crm_field_defs where entity = :entity and not is_system order by position, key"):
        "the list binds ENTITY_BY_SLUG[slug]",
    ("routes/crm/fields.py", "_layout_fields_sql = "):
        "read_layout binds ENTITY_BY_SLUG[slug]",
    ("routes/crm/questions.py", "_identifier_fields_sql = "):
        "identifier_fields binds FIELD_ENTITY_BY_SLUG[COMPANY_ENTITY]",
}

_SKIP = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.If, ast.For, ast.While,
         ast.With, ast.AsyncWith, ast.Try, ast.AsyncFor)

_SUBQUERY = re.compile(r"\s*select\b")


def _key(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def reader_files(roots: tuple[Path, ...] = SCAN_ROOTS,
                 exceptions: frozenset[Path] = EXCEPTIONS) -> list[Path]:
    """Each ``.py`` file under *roots* that names a table of :data:`TABLES`,
    but the files of *exceptions*."""
    found: list[Path] = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            if _NOT_SOURCE.intersection(path.parts) or path in exceptions:
                continue
            text = path.read_text(encoding="utf-8")
            if any(table in text for table in TABLES):
                found.append(path)
    return found


def fold(text: str) -> str:
    """*text* in lower case, with one space for each run of white space."""
    return re.sub(r"\s+", " ", text).lower()


def statement_text(node: ast.stmt) -> str:
    """The folded text of one statement. ``ast.unparse`` joins adjacent
    string literals, and the escapes of a literal become plain text."""
    raw = ast.unparse(node)
    for escaped, plain in (("\\n", " "), ("\\t", " "), ("\\r", " "), ("\\'", "'"), ('\\"', '"')):
        raw = raw.replace(escaped, plain)
    return fold(raw)


def _subqueries(text: str) -> list[tuple[int, int]]:
    """The spans of each ``( SELECT ... )`` group of *text*, inside the parens."""
    opened: list[int] = []
    spans: list[tuple[int, int]] = []
    for i, ch in enumerate(text):
        if ch == "(":
            opened.append(i)
        elif ch == ")" and opened:
            start = opened.pop()
            if _SUBQUERY.match(text, start + 1):
                spans.append((start + 1, i))
    return spans


def query_level(text: str, at: int) -> str:
    """The text of the query level that holds the position *at*: the
    smallest subquery around it, or the whole text, with each subquery
    inside that level blanked out."""
    spans = _subqueries(text)
    around = [s for s in spans if s[0] <= at < s[1]]
    low, high = min(around, key=lambda s: s[1] - s[0]) if around else (0, len(text))
    chars = list(text[low:high])
    for start, end in spans:
        if low <= start and end <= high and (start, end) != (low, high):
            chars[start - low:end - low] = " " * (end - start)
    return "".join(chars)


def _listed(table: dict[tuple[str, str], str], key: str, text: str) -> bool:
    return any(name == key and fold(want) in text for (name, want) in table)


def statements(path: Path) -> list[tuple[int, str]]:
    """``(line, folded text)`` of each simple statement of *path*."""
    out: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.stmt) or isinstance(node, _SKIP):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # a docstring
        out.append((node.lineno, statement_text(node)))
    return out


def _bad(key: str, text: str, table: str, filters: tuple[str, ...], reads: str) -> bool:
    """True when one reference to *table* in *text* has no filter."""
    for found in re.finditer(_REF.format(table=table), text):
        level = query_level(text, found.start())
        if re.search(reads, level):
            if not _listed(SALESFORCE_READS, key, text):
                return True
            continue
        if any(re.search(f, level) for f in filters):
            continue
        if table == "crm_module_records" and (
                _listed(CALLER_WHERE, key, text) or _listed(ID_JOIN, key, text)):
            continue
        if table == "crm_field_defs" and _listed(FIELD_NATIVE, key, text):
            continue
        return True
    return False


def unfiltered(path: Path, base: Path = GATEWAY) -> list[str]:
    """Each statement of *path* with a reference to a store of the mirror
    that names no filter at its level, or that reads the copy with no entry
    of :data:`SALESFORCE_READS`."""
    key = _key(path, base)
    found: list[str] = []
    for line, text in statements(path):
        if any(_bad(key, text, table, filters, reads)
               for table, (filters, reads) in RULES.items()):
            found.append(f"{key}:{line}")
    return found


FILES = reader_files()


@pytest.mark.parametrize("path", FILES, ids=lambda p: _key(p, ROOT))
def test_each_read_of_the_generic_store_leaves_out_salesforce(path: Path) -> None:
    assert unfiltered(path) == [], (
        "add NOT_SALESFORCE (records) or source IS DISTINCT FROM 'salesforce' (fields) "
        "to the statement (crm_connectors.md §4.7)")


def test_the_scan_reads_more_than_the_old_closed_list() -> None:
    """The 11 files of the closed list of MIR-1b are still in the scan, and
    so is each other reader, such as the Zoho engine and the CRM core."""
    names = {_key(p, GATEWAY) for p in FILES}
    old = {f"routes/crm/{n}" for n in (
        "modules.py", "field_sql.py", "catalogue.py", "aggregate.py", "fields.py",
        "questions.py", "suggestions.py", "mapping_plans.py", "sync.py", "export.py")}
    assert old | {"crm_sync/fill.py"} <= names
    assert {"crm_sync/engine.py", "routes/crm/core.py", "routes/crm/note_search.py",
            "routes/crm/cutover.py", "routes/crm/settings.py", "routes/crm/field_studio.py",
            "routes/crm/views.py", "routes/crm/convert_mapping.py"} <= names
    for path in EXCEPTIONS:
        assert path not in FILES


def test_the_exceptions_are_the_runner_and_the_reader_of_mir_4() -> None:
    assert {_key(p, GATEWAY) for p in EXCEPTIONS} == {
        "crm_sync/salesforce_mirror.py", "crm_sync/salesforce_mirror_read.py"}
    assert (GATEWAY / "crm_sync" / "salesforce_mirror.py").is_file()


def _plant(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "apps" / "services" / "new_reader" / "plant.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def test_a_planted_file_fails_the_scan(tmp_path: Path) -> None:
    """MS5: a new file anywhere under ``apps/`` or ``packages/`` joins the
    scan, and each form of an unfiltered read fails it. A file that names
    only ``crm_field_defs`` fails too."""
    plant = _plant(tmp_path,
        '_SQL = "SELECT id FROM crm_module_records WHERE module = :module"\n'
        '_OK = f"SELECT id FROM crm_module_records WHERE {NOT_SALESFORCE}"\n'
        '_JOIN = "SELECT a.id FROM crm_activities a JOIN crm_module_records m ON m.id = a.x"\n'
        '_SF = "SELECT id FROM crm_module_records WHERE ext_source = \'salesforce\'"\n'
        '_ZOHO = "UPDATE crm_module_records SET name = :n WHERE ext_source = \'zoho\'"\n'
        '_BARE = "SELECT id FROM crm_module_records WHERE name = \'salesforce\'"\n')
    fields_only = tmp_path / "packages" / "pkg" / "defs.py"
    fields_only.parent.mkdir(parents=True)
    fields_only.write_text(
        '_SQL = "SELECT key FROM crm_field_defs"\n'
        '_OK = "SELECT key FROM crm_field_defs WHERE source IS DISTINCT FROM \'salesforce\'"\n'
        '_NATIVE = "SELECT key FROM crm_field_defs WHERE entity = \'deal\'"\n',
        encoding="utf-8")
    quiet = tmp_path / "apps" / "other.py"
    quiet.write_text('_SQL = "SELECT 1"\n', encoding="utf-8")
    skipped = tmp_path / "apps" / "allowed.py"
    skipped.write_text('_SQL = "SELECT id FROM crm_module_records"\n', encoding="utf-8")

    found = reader_files((tmp_path / "apps", tmp_path / "packages"), frozenset({skipped}))
    assert found == [plant, fields_only]
    lines = [int(f.rsplit(":", 1)[1]) for f in unfiltered(plant, tmp_path)]
    # The bare 'salesforce' of line 6 is no filter (review F4).
    assert sorted(lines) == [1, 3, 4, 6]
    assert unfiltered(fields_only, tmp_path) == ["packages/pkg/defs.py:1"]


PLANTED_FORMS = {
    "lower_case": '_SQL = "select id from crm_module_records where module = :m"\n',
    "split_literal": '_SQL = ("SELECT id FROM " "crm_module_records WHERE module = :m")\n',
    "double_space": '_SQL = "SELECT id FROM  crm_module_records WHERE module = :m"\n',
    "new_line": '_SQL = """SELECT id FROM\n    crm_module_records WHERE module = :m"""\n',
    "filter_only_in_a_subquery": (
        '_SQL = ("SELECT id FROM crm_module_records WHERE module = :m AND id NOT IN "\n'
        '        "(SELECT id FROM crm_module_records WHERE ext_source <> \'salesforce\')")\n'),
    "filter_only_outside_a_subquery": (
        '_SQL = ("SELECT count(*) FROM crm_activities WHERE ext_source <> \'salesforce\' "\n'
        '        "AND x IN (SELECT id FROM crm_module_records WHERE module = :m)")\n'),
    "fields_of_each_module": (
        '_SQL = "SELECT key, label FROM crm_field_defs WHERE entity LIKE \'module:%\'"\n'),
    "fields_of_a_bound_entity": '_SQL = "SELECT key FROM crm_field_defs WHERE entity = :e"\n',
    "fields_of_a_module_literal": (
        '_SQL = "SELECT key FROM crm_field_defs WHERE entity = \'module:SF_Account\'"\n'),
    "fields_of_salesforce": (
        '_SQL = "SELECT key FROM crm_field_defs WHERE source = \'salesforce\'"\n'),
}


@pytest.mark.parametrize("form", sorted(PLANTED_FORMS))
def test_each_planted_form_fails_the_scan(tmp_path: Path, form: str) -> None:
    """Review F2: each of these forms escaped the scan of the exact text."""
    plant = _plant(tmp_path, PLANTED_FORMS[form])
    assert unfiltered(plant, tmp_path) == ["apps/services/new_reader/plant.py:1"], form


def test_a_filter_at_the_level_of_its_read_passes(tmp_path: Path) -> None:
    plant = _plant(tmp_path,
        '_SQL = ("SELECT id FROM crm_module_records WHERE ext_source <> \'salesforce\' AND id IN "\n'
        '        "(SELECT id FROM crm_module_records WHERE ext_source = \'zoho\')")\n'
        '_F = "SELECT key FROM crm_field_defs WHERE source IN (\'zoho\', \'metorite\')"\n')
    assert unfiltered(plant, tmp_path) == []


def test_each_listed_statement_names_exactly_one_statement() -> None:
    """Each entry of a list still names its statement, and only that one."""
    for table in (CALLER_WHERE, ID_JOIN, SALESFORCE_READS, FIELD_NATIVE):
        for (name, want) in table:
            path = GATEWAY / name
            assert path in FILES, name
            hits = [line for line, text in statements(path) if fold(want) in text]
            assert len(hits) == 1, (name, want, hits)
