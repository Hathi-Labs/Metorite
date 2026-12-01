"""R7 fence: no read of the generic store returns a Salesforce row, outside
the mirror and its one reader (WS-MIR MIR-1b review F2, MIR-12a MS5,
``crm_connectors.md`` §4.7 and §7.3).

A Zoho module can take the name ``SF_<Object>`` after the Salesforce mirror
wrote rows under it. So each statement that reads or changes
``crm_module_records`` names a filter that leaves out Salesforce: the
constant ``NOT_SALESFORCE``, ``IS DISTINCT FROM 'salesforce'``,
``<> 'salesforce'``, or a Zoho source (``ext_source = 'zoho'``, ``:src``,
``:ext_source``). A statement that names ``ext_source = 'salesforce'`` reads
the copy, and it fails the scan unless :data:`SALESFORCE_READS` names it.

**Which files (MS5).** The scan reads every ``.py`` file under ``apps/`` and
``packages/`` that names ``crm_module_records`` or ``crm_field_defs``. It has
no closed list, so a new file joins the scan when it names a table. The two
named exceptions are :data:`EXCEPTIONS`: the runner of the mirror and the
reader of MIR-4. Each other statement that the rule cannot see is in
:data:`CALLER_WHERE`, :data:`ID_JOIN` or :data:`SALESFORCE_READS`, with its
reason.

**The limit of the scan.** It reads a statement as the AST gives it, and it
matches ``FROM``, ``UPDATE`` or ``JOIN`` and the table name as one text. A
statement that builds the table name at run time (``FROM {table}``) is out of
its sight. The R8 suite ``test_salesforce_mirror_r8.py`` proves the
behaviour of each path of §4.8. This file needs no database.

The mutation that breaks each test:

- ``test_each_read_of_the_generic_store_leaves_out_salesforce``: drop
  ``NOT_SALESFORCE`` from a statement of any discovered file.
- ``test_a_planted_file_fails_the_scan``: go back to the closed list of 11
  files, or drop ``JOIN`` from :data:`_VERBS`, or count ``'salesforce'`` as
  a filter.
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

FILTERS = ("NOT_SALESFORCE", "IS DISTINCT FROM 'salesforce'", "<> 'salesforce'",
           "ext_source = 'zoho'", "ext_source = :src", "ext_source = :ext_source")

#: A statement that reads the Salesforce copy.
_READS_SALESFORCE = re.compile(r"ext_source\s*=\s*'salesforce'")

_VERBS = ("FROM", "UPDATE", "JOIN")

#: ``(path under the gateway package, text in the statement)``: a statement
#: whose WHERE a caller builds, and where that WHERE gets its filter.
CALLER_WHERE: dict[tuple[str, str], str] = {
    ("routes/crm/modules.py", "FROM crm_module_records{source}{query.where}"):
        "list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "FROM crm_module_records{source}{where_sql}"):
        "_find_rows: list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/field_sql.py",
     "FROM crm_module_records{DETOAST_JOIN} \"\n        f\"CROSS JOIN LATERAL unnest"):
        "the caller passes module_where (NOT_SALESFORCE) or the list contract",
}

#: ``(path, text)``: a join that reaches a record by the id that another
#: table holds. The other table holds no id of a Salesforce row.
ID_JOIN: dict[tuple[str, str], str] = {
    ("routes/crm/note_search.py", "LEFT JOIN crm_module_records m ON m.id = a.module_record_id"):
        "the id comes from crm_activities, and the mirror writes no crm_activities row",
}

#: ``(path, text)``: a statement outside the exceptions that reads the copy.
SALESFORCE_READS: dict[tuple[str, str], str] = {
    ("routes/crm/core.py", "_SALESFORCE_COUNT_SQL = ("):
        "the CRM start over counts the Salesforce rows that it deletes (§4.8). "
        "A count, no row value",
}

_SKIP = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.If, ast.For, ast.While,
         ast.With, ast.AsyncWith, ast.Try, ast.AsyncFor)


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


def _listed(table: dict[tuple[str, str], str], key: str, seg: str) -> bool:
    return any(name == key and text in seg for (name, text) in table)


def unfiltered(path: Path, base: Path = GATEWAY) -> list[str]:
    """Each statement of *path* on the generic store that names no filter,
    or that reads the copy with no entry of :data:`SALESFORCE_READS`."""
    src = path.read_text(encoding="utf-8")
    key = _key(path, base)
    found: list[str] = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.stmt) or isinstance(node, _SKIP):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # a docstring
        seg = ast.get_source_segment(src, node) or ""
        if not any(f"{verb} crm_module_records" in seg for verb in _VERBS):
            continue
        if _READS_SALESFORCE.search(seg):
            if not _listed(SALESFORCE_READS, key, seg):
                found.append(f"{key}:{node.lineno}")
            continue
        if any(f in seg for f in FILTERS):
            continue
        if _listed(CALLER_WHERE, key, seg) or _listed(ID_JOIN, key, seg):
            continue
        found.append(f"{key}:{node.lineno}")
    return found


FILES = reader_files()


@pytest.mark.parametrize("path", FILES, ids=lambda p: _key(p, ROOT))
def test_each_read_of_the_generic_store_leaves_out_salesforce(path: Path) -> None:
    assert unfiltered(path) == [], "add NOT_SALESFORCE to the statement (crm_connectors.md §4.7)"


def test_the_scan_reads_more_than_the_old_closed_list() -> None:
    """The 11 files of the closed list of MIR-1b are still in the scan, and
    so is each other reader, such as the Zoho engine and the CRM core."""
    names = {_key(p, GATEWAY) for p in FILES}
    old = {f"routes/crm/{n}" for n in (
        "modules.py", "field_sql.py", "catalogue.py", "aggregate.py", "fields.py",
        "questions.py", "suggestions.py", "mapping_plans.py", "sync.py", "export.py")}
    assert old | {"crm_sync/fill.py"} <= names
    assert {"crm_sync/engine.py", "routes/crm/core.py", "routes/crm/note_search.py",
            "routes/crm/cutover.py", "routes/crm/settings.py"} <= names
    for path in EXCEPTIONS:
        assert path not in FILES


def test_the_exceptions_are_the_runner_and_the_reader_of_mir_4() -> None:
    assert {_key(p, GATEWAY) for p in EXCEPTIONS} == {
        "crm_sync/salesforce_mirror.py", "crm_sync/salesforce_mirror_read.py"}
    assert (GATEWAY / "crm_sync" / "salesforce_mirror.py").is_file()


def test_a_planted_file_fails_the_scan(tmp_path: Path) -> None:
    """MS5: a new file anywhere under ``apps/`` or ``packages/`` joins the
    scan, and each form of an unfiltered read fails it."""
    apps = tmp_path / "apps" / "services" / "new_reader"
    apps.mkdir(parents=True)
    plant = apps / "plant.py"
    plant.write_text(
        '_SQL = "SELECT id FROM crm_module_records WHERE module = :module"\n'
        '_OK = f"SELECT id FROM crm_module_records WHERE {NOT_SALESFORCE}"\n'
        '_JOIN = "SELECT a.id FROM crm_activities a JOIN crm_module_records m ON m.id = a.x"\n'
        '_SF = "SELECT id FROM crm_module_records WHERE ext_source = \'salesforce\'"\n'
        '_ZOHO = "UPDATE crm_module_records SET name = :n WHERE ext_source = \'zoho\'"\n',
        encoding="utf-8")
    fields_only = tmp_path / "packages" / "pkg" / "defs.py"
    fields_only.parent.mkdir(parents=True)
    fields_only.write_text('_SQL = "SELECT key FROM crm_field_defs"\n', encoding="utf-8")
    quiet = tmp_path / "apps" / "other.py"
    quiet.write_text('_SQL = "SELECT 1"\n', encoding="utf-8")
    skipped = tmp_path / "apps" / "allowed.py"
    skipped.write_text('_SQL = "SELECT id FROM crm_module_records"\n', encoding="utf-8")

    found = reader_files((tmp_path / "apps", tmp_path / "packages"), frozenset({skipped}))
    assert found == [plant, fields_only]
    assert unfiltered(plant, tmp_path) == [
        "apps/services/new_reader/plant.py:1",
        "apps/services/new_reader/plant.py:3",
        "apps/services/new_reader/plant.py:4",
    ]


def test_each_listed_statement_still_names_its_text() -> None:
    for table in (CALLER_WHERE, ID_JOIN, SALESFORCE_READS):
        for (name, text) in table:
            path = GATEWAY / name
            assert path in FILES, name
            assert text in path.read_text(encoding="utf-8"), (name, text)
