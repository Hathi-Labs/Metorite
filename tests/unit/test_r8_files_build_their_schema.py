"""CIV-4e-2 (task 4499): an R8 file builds the schema that it reads.

pytest-xdist gives each worker its own pair of R8 databases, and each one
starts empty. A file that reads CUSTOMER_CONSOLE_DATABASE_URL or
TENANT_LADDER_DATABASE_URL and builds no schema passed only because another
file built it first in the same database. pr-check run 46475024647 (shard 8,
worker gw3) failed 7 tests and 7 errors of test_vendor_price_history.py and
test_customer_console_credit_draw.py with `relation "vendor_price_history" does
not exist`. The serial order hid it.

The rule, by text, over tests/unit:

* A file READS a DSN when its text, or the text of a tests.unit module that it
  imports (transitively), names one of the R8 variables.
* A file BUILDS a schema when its text, or the text of such a module, names
  ``apply_ladder`` (an import or a call), calls ``ladder()``, names
  ``INIT_SCHEMA``, or runs a migration runner script. The two ladder modules
  define the builders, so an import of them alone gives no credit.
* Each file that reads and does not build must be in ``NO_SCHEMA_NEEDED``,
  with its reason.
"""
from __future__ import annotations

import functools
import re
from pathlib import Path

_UNIT = Path(__file__).resolve().parent

_READS = ("CUSTOMER_CONSOLE_DATABASE_URL", "TENANT_LADDER_DATABASE_URL",
          "_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_BUILDS = re.compile(
    r"(?<!def )\bapply_ladder\b|(?<!def )\bladder\(\)|\bINIT_SCHEMA\b"
    r"|apply_migrations\.sh|apply_customer_console_migrations\.sh")
#: They define the builders. An import of a helper from them builds nothing.
_LADDERS = {"_tenant_ladder", "_customer_console_ladder"}

_FROM_MODULE = re.compile(r"^\s*from\s+tests\.unit\.(\w+)\s+import\b", re.M)
_IMPORT_MODULE = re.compile(r"^\s*import\s+tests\.unit\.(\w+)", re.M)
_FROM_PACKAGE = re.compile(r"^\s*from\s+tests\.unit\s+import\s+\(?([\w\s,]+)\)?", re.M)

#: The files that name an R8 variable and need no schema, each with its reason.
NO_SCHEMA_NEEDED: dict[str, str] = {
    "test_affected_tests.py": "reads the R8 file rule as text, opens no database",
    "test_brief_acted.py": "its docstring says it needs no tenant database",
    "test_ci_pc.py": "renders workflow steps that name the variables",
    "test_ci_unit_guard.py": "reads skip reasons that name the variables",
    "test_console_dependency_boundary.py": "a structural fence, its docstring names the gate",
    "test_customer_console_body_limit.py": "removes the variable, needs no schema",
    "test_db_engine_seam.py": "lists engine call sites, opens no database",
    "test_db_busy_closed_r8.py": "its cases read no table",
    "test_deploy_pipeline.py": "reads workflow text that names the variables",
    "test_green_pointer.py": "imports test_deploy_pipeline.py helpers, no database",
    "test_kept_fakes.py": "removes the variables from a nested pytest run, no database",
    "test_lane_release.py": "a fake process env holds a DSN as text, it opens no database",
    "test_no_db_tests.py": "writes small test files that name the variable, opens no database",
    "test_operator_role_matrix_source.py": "a source fence, its docstring names the gate",
    "test_r8_roles_nonsuper.py": "creates and alters roles only, it reads no table",
    "test_projects_bad_id_and_page.py": "its R8 case runs literal SELECTs only, it reads no table",
    "test_r8_roles_concurrent_r8.py": "creates and alters one scratch role only, it reads no table",
    "test_signin_resolve_route.py": "a structural fence, its docstring names the gate",
    "test_sql_interval_shape.py": "a source fence, its docstring names the gate",
    "test_tenant_engine_scope_joins.py": "imports tenant_engine_scope with a fake engine, no database",
    "test_xdist_worker_databases.py": "creates an empty database and checks it is empty",
}


def _imports(text: str) -> set[str]:
    names = set(_FROM_MODULE.findall(text)) | set(_IMPORT_MODULE.findall(text))
    for group in _FROM_PACKAGE.findall(text):
        names |= {part.split()[0] for part in group.split(",") if part.split()}
    return names


def _closed(flags: dict[str, bool], deps: dict[str, set[str]]) -> dict[str, bool]:
    """Spread each flag to every module that imports a flagged one."""
    out = dict(flags)
    changed = True
    while changed:
        changed = False
        for m, ds in deps.items():
            if not out[m] and any(out[d] for d in ds):
                out[m] = changed = True
    return out


@functools.cache
def _schema_debt() -> dict[str, str]:
    """Read the tree once for both tests: it is a scanner (fences.json safety)."""
    texts = {p.stem: p.read_text(encoding="utf-8", errors="replace")
             for p in _UNIT.glob("*.py")}
    deps = {m: _imports(t) & texts.keys() for m, t in texts.items()}
    direct = {m: any(v in t for v in _READS) for m, t in texts.items()}
    reads = _closed(direct, deps)
    builds = _closed(
        {m: m not in _LADDERS and bool(_BUILDS.search(t)) for m, t in texts.items()},
        {m: ds - _LADDERS for m, ds in deps.items()})
    return {f"{m}.py": "direct" if direct[m] else "by import"
            for m in sorted(texts)
            if m.startswith("test_") and reads[m] and not builds[m]}


def test_every_r8_file_builds_its_own_schema() -> None:
    debt = dict(_schema_debt())
    unlisted = sorted(set(debt) - set(NO_SCHEMA_NEEDED))
    assert not unlisted, (
        "These files read an R8 database and build no schema. Under pytest-xdist "
        "each worker starts with an empty database, so they pass only after "
        "another file. Call apply_ladder of tests/unit/_customer_console_ladder.py "
        "or tests/unit/_tenant_ladder.py, or list the file in NO_SCHEMA_NEEDED "
        f"with its reason: {unlisted}")


def test_the_allowlist_holds_no_stale_entry() -> None:
    stale = sorted(set(NO_SCHEMA_NEEDED) - set(_schema_debt()))
    assert not stale, f"Remove these from NO_SCHEMA_NEEDED, they build or read nothing now: {stale}"


def test_the_rule_sees_a_bare_engine_and_an_aliased_builder() -> None:
    bare = 'URL = os.environ["CUSTOMER_CONSOLE_DATABASE_URL"]\neng = create_engine(URL)\n'
    aliased = ("from tests.unit._customer_console_ladder import (\n"
               "    apply_ladder as apply_console_ladder,\n)\n")
    assert not _BUILDS.search(bare)
    assert _BUILDS.search(aliased)
    assert not _BUILDS.search("def apply_ladder(conn):\n    pass\n")
    assert _imports("from tests.unit import _r8_lists as r8_lists, _x\n") == {"_r8_lists", "_x"}
