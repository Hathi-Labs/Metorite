"""Each new lead and deal writes its entry row (CRX rung 4a, task 6058).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4a. H1, the journey log".

``pipeline.record_entry`` writes the birth of a lead or a deal in the stage
log. A create path that forgets it makes records that no funnel can date, and
nothing else goes red. So this fence reads the source:

1. **Each INSERT of a lead or a deal has its own ``record_entry`` call.** The
   call is awaited, in the same function, after the INSERT, with no ``return``
   between the two. An INSERT is an ``insert_row`` call on a lead or deal
   table, or a SQL text. In the CRM folders a table that the reader cannot
   name counts too (``insert_row(db, entity.table, ...)``,
   ``f"INSERT INTO {table}"``). So does a use of ``insert_row`` that is no
   call (``partial(insert_row, ...)``), because its table is elsewhere.
2. **The import and the mirror sync never name ``record_entry``.** Their
   records did not come in today. H1b dates them (a job, an owner act).
3. **``pipeline.py`` is the one writer of ``crm_status_changes``.**

:data:`ALLOWED` holds the INSERTs that need no entry, each with its reason.

**What it cannot see.** A call that a branch skips (``if``, ``except``), the
name ``insert_row`` built at run time, and a table name that a file outside
the CRM folders builds at run time. It reads no ``evals/`` file: the seed of a
test fills a scratch database. The R8 suite ``test_crm_journey_log_r8.py``
runs each create path that exists.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps" / "services" / "gateway" / "gateway"
CRM = GATEWAY / "routes" / "crm"
SYNC = GATEWAY / "crm_sync"

#: The trees that may make a lead or a deal.
SCAN_ROOTS = (ROOT / "apps", ROOT / "packages", ROOT / "skills", ROOT / "scripts")
#: Where a table that the reader cannot name counts as a lead or deal table.
CRM_FOLDERS = (CRM, SYNC)

RECORD_TABLES = frozenset({"crm_leads", "crm_deals"})
#: ``core.Entity`` names with a stage, and the ones with none.
RECORD_ENTITIES = frozenset({"LEADS", "DEALS"})
OTHER_ENTITIES = frozenset({"CONTACTS", "ORGANIZATIONS"})

INSERT = "insert_row"
ENTRY = "record_entry"

_STATUS = "a settings table (stages, pipelines or lost reasons), never a record"
_SOURCE = "the import or the mirror sync: H1b dates those records"

#: ``(file, function or constant)`` of an INSERT that writes no entry row, and
#: why.
ALLOWED: dict[tuple[str, str], str] = {
    ("routes/crm/core.py", "insert_row"): "the helper itself: its callers are the sites",
    ("routes/crm/core.py", "upsert_by_zoho_id"): _SOURCE,
    ("routes/crm/core.py", "upsert_from_source"): _SOURCE,
    ("routes/crm/import_zoho.py", "ensure_status"): _STATUS,
    ("routes/crm/admin.py", "create_status_in"): _STATUS,
    ("routes/crm/pipelines.py", "create_pipeline_in"): _STATUS,
    ("routes/crm/recycle.py", "_put_record"): (
        "CRX 6d: the record was here before, and its entry row stayed at its delete"),
    ("crm_sync/engine.py", "_STATUS_INSERT_SQL"): _STATUS,
    ("crm_sync/engine.py", "_PICKLIST_INSERT_SQL"): _STATUS,
}

_TABLE = r'(?:ONLY\s+)?(?:"?public"?\s*\.\s*)?"?'
#: A SQL write that makes rows of a lead or deal table.
_RECORD_SQL = re.compile(
    rf"\b(?:INSERT\s+INTO|MERGE\s+INTO|COPY)\s+{_TABLE}(?:crm_leads|crm_deals)\b", re.I)
#: The same, with a table that the text does not name.
_ANY_SQL = re.compile(rf"\b(?:INSERT\s+INTO|MERGE\s+INTO|COPY)\s+{_TABLE}[{{%]", re.I)


@dataclass
class _Scope:
    name: str
    #: ``(line, what)`` of each INSERT.
    inserts: list[tuple[int, str]] = field(default_factory=list)
    #: The line of each awaited ``record_entry`` call.
    entries: list[int] = field(default_factory=list)
    #: The first and the last line of each ``return``.
    returns: list[tuple[int, int]] = field(default_factory=list)

    def uncovered(self) -> list[tuple[int, str]]:
        """The INSERTs with no entry call of their own after them, or with a
        ``return`` on the way to it."""
        calls = sorted(self.entries)
        out = []
        for line, what in sorted(self.inserts):
            own = next((c for c in calls if c >= line), None)
            if own is None:
                out.append((line, what))
                continue
            calls.remove(own)
            if any(last >= line and first < own for first, last in self.returns):
                out.append((line, f"{what}, a return before its entry"))
        return out


def _flat(node: ast.AST) -> str | None:
    """The text of a string expression, with ``{...}`` for each part that
    is not a literal. None when *node* is not a string expression."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(
            p.value if isinstance(p, ast.Constant) else "{x}" for p in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _flat(node.left), _flat(node.right)
        if left is None and right is None:
            return None
        return (left if left is not None else "{x}") + (right if right is not None else "{x}")
    return None


def _aliases(tree: ast.AST, name: str) -> set[str]:
    """Each local name of *name*, with the ``as`` names of its imports."""
    out = {name}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom | ast.Import):
            out |= {a.asname for a in node.names
                    if a.asname and a.name.split(".")[-1] == name}
    return out


def _called(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    return func.attr if isinstance(func, ast.Attribute) else ""


class _Reader(ast.NodeVisitor):
    """The INSERTs and the entry calls of one file, by innermost function."""

    def __init__(self, tree: ast.Module, *, crm: bool) -> None:
        self.crm = crm
        self.insert_names = _aliases(tree, INSERT)
        self.entry_names = _aliases(tree, ENTRY)
        self.constants = {
            t.id: n.value.value
            for n in tree.body if isinstance(n, ast.Assign)
            and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
            for t in n.targets if isinstance(t, ast.Name)
        }
        self.entities: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.entities |= {a.asname or a.name: a.name for a in node.names}
        #: The function half of each call that the visit passed.
        self._called_names: set[int] = set()
        self.scopes = [_Scope("<module>")]
        self._stack = [self.scopes[0]]
        self.visit(tree)

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        scope = _Scope(node.name)
        self.scopes.append(scope)
        self._stack.append(scope)
        self.generic_visit(node)
        self._stack.pop()

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def visit_Assign(self, node: ast.Assign) -> None:
        """A SQL constant of the file is a scope of its own name, so ALLOWED
        never waives a whole file."""
        target = node.targets[0]
        if len(self._stack) > 1 or not isinstance(target, ast.Name):
            return self.generic_visit(node)
        scope = _Scope(target.id)
        self.scopes.append(scope)
        self._stack.append(scope)
        self.generic_visit(node)
        self._stack.pop()
        return None

    def visit_Expr(self, node: ast.Expr) -> None:
        if isinstance(node.value, ast.Constant):
            return  # a docstring
        self.generic_visit(node)

    def visit_Await(self, node: ast.Await) -> None:
        if isinstance(node.value, ast.Call) and _called(node.value) in self.entry_names:
            self._stack[-1].entries.append(node.lineno)
        self.generic_visit(node)

    def visit_Return(self, node: ast.Return) -> None:
        self._stack[-1].returns.append((node.lineno, node.end_lineno or node.lineno))
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        self._reference(node, node.id)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self._reference(node, node.attr)
        self.generic_visit(node)

    def _reference(self, node: ast.expr, name: str) -> None:
        """A use of ``insert_row`` that is no call. Its table is elsewhere."""
        if self.crm and name in self.insert_names and id(node) not in self._called_names:
            self._stack[-1].inserts.append((node.lineno, f"{INSERT} with no call"))

    def visit_Call(self, node: ast.Call) -> None:
        self._called_names.add(id(node.func))
        if _called(node) in self.insert_names:
            table = next((k.value for k in node.keywords if k.arg == "table"), None)
            if table is None and len(node.args) > 1:
                table = node.args[1]
            kind = self._table(table)
            if kind == "record" or (kind == "unknown" and self.crm):
                what = ast.unparse(table) if table is not None else "?"
                self._stack[-1].inserts.append((node.lineno, f"{INSERT}({what})"))
        self.generic_visit(node)

    def _table(self, node: ast.AST | None) -> str:
        """``record``, ``other`` or ``unknown``."""
        if isinstance(node, ast.Name) and node.id in self.constants:
            return "record" if self.constants[node.id] in RECORD_TABLES else "other"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return "record" if node.value in RECORD_TABLES else "other"
        if (isinstance(node, ast.Attribute) and node.attr == "table"
                and isinstance(node.value, ast.Name | ast.Attribute)):
            owner = (node.value.id if isinstance(node.value, ast.Name) else node.value.attr)
            owner = self.entities.get(owner, owner)
            if owner in RECORD_ENTITIES:
                return "record"
            if owner in OTHER_ENTITIES:
                return "other"
        return "unknown"

    def _sql(self, node: ast.AST) -> bool:
        told = _flat(node)
        if told is None:
            return False
        if _RECORD_SQL.search(told) or (self.crm and _ANY_SQL.search(told)):
            self._stack[-1].inserts.append((getattr(node, "lineno", 0), "SQL"))
        return True

    def visit_Constant(self, node: ast.Constant) -> None:
        self._sql(node)

    def visit_JoinedStr(self, node: ast.JoinedStr) -> None:
        if not self._sql(node):
            self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if not self._sql(node):
            self.generic_visit(node)


def _files(roots: tuple[Path, ...]) -> list[Path]:
    out = []
    for root in roots:
        for path in sorted(root.rglob("*.py")) if root.exists() else ():
            if not {".venv", "node_modules"} & set(path.parts):
                out.append(path)
    return out


def _read(path: Path, crm_folders: tuple[Path, ...]) -> _Reader | None:
    """The reader of *path*, or None when the file cannot hold a site."""
    source = path.read_text(encoding="utf-8-sig")
    crm = any(path.is_relative_to(folder) for folder in crm_folders)
    if not crm and not any(table in source for table in (*RECORD_TABLES, *RECORD_ENTITIES)):
        return None
    return _Reader(ast.parse(source, filename=str(path)), crm=crm)


def _key(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()


def violations(
    roots: tuple[Path, ...], *, crm_folders: tuple[Path, ...] = CRM_FOLDERS,
    allowed: dict[tuple[str, str], str] | None = None, base: Path = GATEWAY,
) -> list[str]:
    """``file:line function what`` of each INSERT with no entry of its own."""
    allowed = ALLOWED if allowed is None else allowed
    found = []
    for path in _files(roots):
        reader = _read(path, crm_folders)
        for scope in reader.scopes if reader else ():
            if (_key(path, base), scope.name) in allowed:
                continue
            found += [f"{_key(path, base)}:{line} {scope.name} {what}"
                      for line, what in scope.uncovered()]
    return found


def covered(roots: tuple[Path, ...]) -> set[tuple[str, str]]:
    """``(file, function)`` of each INSERT that has its entry call."""
    out = set()
    for path in _files(roots):
        reader = _read(path, CRM_FOLDERS)
        for scope in reader.scopes if reader else ():
            if scope.inserts and not scope.uncovered():
                out.add((_key(path, GATEWAY), scope.name))
    return out


# ── The fence ───────────────────────────────────────────────────────────────


def test_every_insert_of_a_lead_or_a_deal_writes_its_entry_row() -> None:
    assert violations(SCAN_ROOTS) == [], (
        "a lead or a deal comes into being with no `await record_entry(...)` "
        "after its INSERT, so no funnel can date it (crm_complete.md §7, 4a)"
    )


def test_the_scan_finds_the_five_create_paths() -> None:
    """A scan that reads nothing passes. These are the four create paths
    of 4a, and the import of a file (CRX 6a, `test_crm_imports_r8.py`). A sixth one
    shows here, and its test goes in the R8 suite."""
    assert covered(SCAN_ROOTS) == {
        ("routes/crm/records.py", "create_record"),
        ("routes/crm/pipeline.py", "_create_deal"),
        ("routes/crm/form_lead.py", "_insert_lead"),
        ("routes/crm/form_deal.py", "_new_deal"),
        ("routes/crm/imports.py", "_make"),
    }


def test_each_allowed_insert_is_still_there() -> None:
    """An entry of ALLOWED with no INSERT behind it hides the next one."""
    bare = {tuple(v.split(" ")[:2]) for v in violations((CRM, SYNC), allowed={})}
    found = {(where.rsplit(":", 1)[0], name) for where, name in bare}
    assert set(ALLOWED) == found & set(ALLOWED), set(ALLOWED) - found


_CRM_IMPORT = "from gateway.routes.crm.core import DEALS, LEADS, CONTACTS, insert_row\n"
_PLANTED = {
    "a literal table": _CRM_IMPORT + "async def make(db):\n"
        "    return await insert_row(db, 'crm_leads', {})\n",
    "a keyword table": _CRM_IMPORT + "async def make(db):\n"
        "    return await insert_row(db, values={}, table='crm_deals')\n",
    "the entity": _CRM_IMPORT + "async def make(db):\n"
        "    return await insert_row(db, DEALS.table, {})\n",
    "the entity by another name": "from gateway.routes.crm.core import LEADS as L, insert_row\n"
        "async def make(db):\n    return await insert_row(db, L.table, {})\n",
    "the module": "from gateway.routes.crm import core\nasync def make(db):\n"
        "    return await core.insert_row(db, core.LEADS.table, {})\n",
    "an alias": "from gateway.routes.crm.core import insert_row as put\nasync def make(db):\n"
        "    return await put(db, 'crm_leads', {})\n",
    "a constant": _CRM_IMPORT + "TABLE = 'crm_leads'\nasync def make(db):\n"
        "    return await insert_row(db, TABLE, {})\n",
    "a table it cannot name": _CRM_IMPORT + "async def make(db, entity):\n"
        "    return await insert_row(db, entity.table, {})\n",
    "SQL": "async def make(db):\n    await db.execute('INSERT INTO crm_leads (id) VALUES (:i)')\n",
    "SQL in a constant": "SQL = 'insert into \"crm_deals\" (id) values (:i)'\n",
    "SQL with a schema": "async def make(db):\n    await db.execute('INSERT INTO public.crm_deals DEFAULT VALUES')\n",
    "SQL with a built table": "async def make(db, t):\n    await db.execute(f'INSERT INTO {t} (id) VALUES (:i)')\n",
    "SQL added up": "async def make(db, t):\n    await db.execute('INSERT INTO ' + t + ' (id) VALUES (:i)')\n",
    "an entry call before the insert": _CRM_IMPORT + "async def make(db, row):\n"
        "    await record_entry(db, LEADS, row, actor='a', origin='live')\n"
        "    return await insert_row(db, 'crm_leads', {})\n",
    "an entry call that nothing awaits": _CRM_IMPORT + "async def make(db):\n"
        "    row = await insert_row(db, 'crm_leads', {})\n"
        "    record_entry(db, LEADS, row, actor='a', origin='live')\n",
    "two inserts and one entry": _CRM_IMPORT + "async def make(db):\n"
        "    lead = await insert_row(db, 'crm_leads', {})\n"
        "    deal = await insert_row(db, 'crm_deals', {})\n"
        "    await record_entry(db, DEALS, deal, actor='a', origin='live')\n",
    "a return before the entry": _CRM_IMPORT + "async def make(db, quick):\n"
        "    row = await insert_row(db, 'crm_leads', {})\n"
        "    if quick:\n        return row\n"
        "    await record_entry(db, LEADS, row, actor='a', origin='live')\n    return row\n",
    "a return of the insert": _CRM_IMPORT + "async def make(db):\n"
        "    return await insert_row(\n        db, 'crm_leads', {})\n"
        "    await record_entry(db, LEADS, None, actor='a', origin='live')\n",
    "a partial": "from functools import partial\n" + _CRM_IMPORT
        + "put = partial(insert_row, table='crm_leads')\n",
    "the helper by another name": "from gateway.routes.crm import core\nput = core.insert_row\n",
    "an entry in another function": _CRM_IMPORT + "async def make(db):\n"
        "    return await insert_row(db, 'crm_leads', {})\n"
        "async def other(db, row):\n"
        "    await record_entry(db, LEADS, row, actor='a', origin='live')\n",
}


@pytest.mark.parametrize("case", sorted(_PLANTED))
def test_a_new_insert_with_no_entry_row_goes_red(tmp_path: Path, case: str) -> None:
    folder = tmp_path / "routes" / "crm"
    folder.mkdir(parents=True)
    (folder / "planted.py").write_text(_PLANTED[case], encoding="utf-8")
    assert violations((tmp_path,), crm_folders=(folder,), base=tmp_path), case


def test_a_literal_table_goes_red_outside_the_crm_folders_too(tmp_path: Path) -> None:
    """A script or an agent that writes the table itself."""
    assert ROOT / "scripts" in SCAN_ROOTS and all(r.is_dir() for r in SCAN_ROOTS)
    (tmp_path / "agent.py").write_text(_PLANTED["SQL"], encoding="utf-8")
    assert violations((tmp_path,), crm_folders=(), base=tmp_path)


_CLEAN = {
    "its entry row": _CRM_IMPORT + "async def make(db):\n"
        "    row = await insert_row(db, 'crm_leads', {})\n"
        "    await record_entry(db, LEADS, row, actor='a', origin='live')\n",
    "its entry row by the module": "from gateway.routes.crm import core, pipeline\n"
        "async def make(db):\n"
        "    row = await core.insert_row(db, core.DEALS.table, {})\n"
        "    if row:\n"
        "        await pipeline.record_entry(db, core.DEALS, row, actor='a', origin='live')\n",
    "a return before the insert and after the entry": _CRM_IMPORT
        + "async def make(db, twin):\n    if twin:\n        return None\n"
        "    row = await insert_row(db, 'crm_leads', {})\n"
        "    await record_entry(db, LEADS, row, actor='a', origin='live')\n    return row\n",
    "a contact": _CRM_IMPORT + "async def make(db):\n"
        "    return await insert_row(db, CONTACTS.table, {})\n",
    # WF-2c: a form can also make a record of a module of the company. It has
    # no stage, so it has no entry row.
    "a module record": "MODULE_TABLE = 'crm_module_records'\n" + _CRM_IMPORT
        + "async def make(db):\n    await insert_row(db, MODULE_TABLE, {})\n"
        "    await insert_row(db, 'crm_module_records', {})\n",
    "a read": "SQL = 'SELECT id FROM crm_leads WHERE id = :i'\n",
    "a docstring": "def make():\n    \"\"\"It never runs INSERT INTO crm_leads.\"\"\"\n",
    "the stage log": "SQL = 'INSERT INTO crm_status_changes (entity_id) VALUES (:i)'\n",
}


@pytest.mark.parametrize("case", sorted(_CLEAN))
def test_the_fence_passes_what_needs_no_entry_row(tmp_path: Path, case: str) -> None:
    folder = tmp_path / "routes" / "crm"
    folder.mkdir(parents=True)
    (folder / "clean.py").write_text(_CLEAN[case], encoding="utf-8")
    assert violations((tmp_path,), crm_folders=(folder,), base=tmp_path) == [], case


# ── The import and the sync ─────────────────────────────────────────────────


def _names(path: Path, name: str) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    return any(
        (isinstance(n, ast.Name) and n.id == name)
        or (isinstance(n, ast.Attribute) and n.attr == name)
        or (isinstance(n, ast.alias) and n.name.split(".")[-1] == name)
        or (isinstance(n, ast.Constant) and n.value == name)
        for n in ast.walk(tree)
    )


def test_the_import_and_the_mirror_sync_write_no_entry_row() -> None:
    """Their records came in long ago, so "today" would be a false date."""
    sources = [*sorted(SYNC.rglob("*.py")),
               *(CRM / f"{n}.py" for n in ("import_zoho", "sync_zoho", "cutover", "stage_metadata"))]
    assert len(sources) > 4 and all(p.is_file() for p in sources)
    assert [p.name for p in sources if _names(p, ENTRY)] == []


def test_the_name_reader_sees_a_planted_call(tmp_path: Path) -> None:
    plant = tmp_path / "engine.py"
    plant.write_text("from gateway.routes.crm.pipeline import record_entry as r\n", encoding="utf-8")
    assert _names(plant, ENTRY)


# ── One writer of the stage log ─────────────────────────────────────────────

_LOG_SQL = re.compile(
    r"\b(?:INSERT\s+INTO|MERGE\s+INTO|COPY|UPDATE)\s+(?:public\.)?crm_status_changes\b", re.I)


def _log_writers(roots: tuple[Path, ...]) -> set[str]:
    out = set()
    for path in _files(roots):
        source = path.read_text(encoding="utf-8-sig")
        if "crm_status_changes" not in source:
            continue
        for node in ast.walk(ast.parse(source, filename=str(path))):
            told = _flat(node)
            if told is not None and _LOG_SQL.search(told):
                out.add(path.name)
            if (isinstance(node, ast.Call) and _called(node) == INSERT
                    and any(isinstance(a, ast.Constant) and a.value == "crm_status_changes"
                            for a in node.args)):
                out.add(path.name)
    return out


def test_the_pipeline_is_the_one_writer_of_the_stage_log() -> None:
    assert _log_writers(SCAN_ROOTS) == {"pipeline.py"}


def test_the_writer_scan_sees_a_second_writer(tmp_path: Path) -> None:
    (tmp_path / "other.py").write_text(
        "SQL = 'INSERT INTO crm_status_changes (id) VALUES (:i)'\n", encoding="utf-8")
    assert _log_writers((tmp_path,)) == {"other.py"}
