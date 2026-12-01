"""R7 fence: no CRM read of the generic store returns a Salesforce row
(WS-MIR MIR-1b, review F2, ``crm_connectors.md`` §4.7).

A Zoho module can take the name ``SF_<Object>`` after the Salesforce mirror
wrote rows under it. So each statement of the CRM routes that reads or
changes ``crm_module_records`` names a filter of its source: the constant
``NOT_SALESFORCE``, the literal ``'salesforce'``, or a Zoho source
(``ext_source = 'zoho'``, ``:src``, ``:ext_source``).

The scan reads each statement of the files below, as the AST gives it. A
statement whose WHERE comes from a caller is in :data:`CALLER_WHERE`, with
the place that adds the filter. The R8 suite ``test_salesforce_mirror_r8.py``
proves the behaviour. This file needs no database.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CRM = ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "crm"
SYNC = ROOT / "apps" / "services" / "gateway" / "gateway" / "crm_sync"

FILES = (
    CRM / "modules.py", CRM / "field_sql.py", CRM / "catalogue.py", CRM / "aggregate.py",
    CRM / "fields.py", CRM / "questions.py", CRM / "suggestions.py",
    CRM / "mapping_plans.py", CRM / "sync.py", CRM / "export.py", SYNC / "fill.py",
)

FILTERS = ("NOT_SALESFORCE", "'salesforce'", "ext_source = 'zoho'", "ext_source = :src",
           "ext_source = :ext_source")

#: ``(file, text in the statement)``: a statement whose WHERE a caller
#: builds, and where that WHERE gets its filter.
CALLER_WHERE: dict[tuple[str, str], str] = {
    ("modules.py", "FROM crm_module_records{source}{query.where}"):
        "list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("modules.py", "FROM crm_module_records{source}{where_sql}"):
        "_find_rows: list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("field_sql.py", "FROM crm_module_records{DETOAST_JOIN} \"\n        f\"CROSS JOIN LATERAL unnest"):
        "the caller passes module_where (NOT_SALESFORCE) or the list contract",
}

_SKIP = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.If, ast.For, ast.While,
         ast.With, ast.AsyncWith, ast.Try, ast.AsyncFor)


def unfiltered(path: Path) -> list[str]:
    """Each statement of *path* on the generic store that names no filter."""
    src = path.read_text(encoding="utf-8")
    found: list[str] = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.stmt) or isinstance(node, _SKIP):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # a docstring
        seg = ast.get_source_segment(src, node) or ""
        if "FROM crm_module_records" not in seg and "UPDATE crm_module_records" not in seg:
            continue
        if any(f in seg for f in FILTERS):
            continue
        if any(name == path.name and text in seg for (name, text) in CALLER_WHERE):
            continue
        found.append(f"{path.name}:{node.lineno}")
    return found


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_each_read_of_the_generic_store_leaves_out_salesforce(path: Path) -> None:
    assert unfiltered(path) == [], "add NOT_SALESFORCE to the statement (crm_connectors.md §4.7)"


def test_the_scan_finds_a_read_with_no_filter(tmp_path: Path) -> None:
    plant = tmp_path / "modules.py"
    plant.write_text(
        '_SQL = "SELECT id FROM crm_module_records WHERE module = :module"\n'
        '_OK = f"SELECT id FROM crm_module_records WHERE {NOT_SALESFORCE}"\n',
        encoding="utf-8")
    assert unfiltered(plant) == ["modules.py:1"]


def test_each_caller_where_still_names_its_statement() -> None:
    for (name, text) in CALLER_WHERE:
        path = next(p for p in FILES if p.name == name)
        assert text in path.read_text(encoding="utf-8"), (name, text)
