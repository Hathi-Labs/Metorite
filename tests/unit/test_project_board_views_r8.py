"""Task 6725: each project and folder has one Board view, so a drag holds (R8).

Spec: ``project-docs/specs/project_management_app.md`` §3.9.

The Projects page keeps the hand order of the cards on the board view of the
OPEN project. Before this task only a space got that view, so a drag in a child
project jumped back.

Three parts:

* **Hermetic.** Each function that inserts a ``pm_projects`` row reaches the
  helper that makes the board.
* **The routes**, as the non-privileged role, on the whole ladder.
* **The backfill**, on a private database: the ladder without this file, then
  the four ``generated/`` phases, then a bound owner runs the file.

Run on a PRIVATE database (``scripts/dev_db.sh``)::

    uv run pytest tests/unit/test_project_board_views_r8.py -v -rs

**Mutations (R7).**

| # | Mutation | Test that fails |
|---|---|---|
| M1 | one creator loses ``seed_order_board`` | ``test_each_creator_of_a_node_makes_its_board`` |
| M2 | ``create_node_in`` calls it for a root too | ``test_each_node_gets_one_board`` |
| M3 | the loop loses ``set_config`` | ``test_each_node_of_each_org_has_its_board`` |
| M4 | the predicate loses ``position < 300`` | the same |
| M5 | the new row takes ``now()`` | ``test_the_new_row_is_as_old_as_its_project`` |
"""

from __future__ import annotations

import ast
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import (
    _exec_file,
    create_scratch_db,
    exec_ladder_files,
    ladder,
    owner_parity,
)
from tests.unit.r8_roles import alter_role
from tests.unit.test_decisions import _principal
from tests.unit.test_h3_rls_promotion_rehearsal import (
    _DB_GATE,
    _URL,
    _apply_generated_phase,
    promoted,  # noqa: F401
)
from tests.unit.test_pm_templates_r8 import (
    _all,
    _count,
    _exec,
    _member,
    _project,
    _session,
    _space,
)

_REPO = Path(__file__).resolve().parents[2]
_PROJECTS = _REPO / "apps/services/gateway/gateway/routes/projects"
_MIGRATION = next((_REPO / "infra/postgres").glob("*_pm_project_board_views.sql"))

# ── Hermetic: the creators ──────────────────────────────────────────────────

#: Each function that inserts a node, and what gives that node its board.
CREATORS = {
    ("tree.py", "create_node_in"): {"seed_order_board", "_seed_root"},
    ("import_writer.py", "_write_nodes"): {"seed_order_board", "_seed_root"},
    ("personal.py", "ensure_personal_project"): {"seed_order_board"},
    ("personal.py", "mint_personal_child"): {"seed_order_board"},
    ("item_lens.py", "plan_apply"): {"seed_order_board"},
}


def _calls(node: ast.AST) -> list[ast.Call]:
    return [n for n in ast.walk(node) if isinstance(n, ast.Call)]


def _name(call: ast.Call) -> str:
    return getattr(call.func, "id", getattr(call.func, "attr", ""))


def _functions(path: Path) -> list[Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)]


def test_each_creator_of_a_node_makes_its_board() -> None:
    found = {}
    for path in (_REPO / "apps/services").rglob("*.py"):
        if ".venv" in path.parts or "pm_projects" not in (src := path.read_text(encoding="utf-8")):
            continue
        assert "INSERT INTO pm_projects " not in src, f"{path}: use core.insert_row"
        for fn in _functions(path):
            if any(_name(c) == "insert_row" and any(
                isinstance(a, ast.Constant) and a.value == "pm_projects" for a in c.args)
                for c in _calls(fn)
            ):
                found[(path.name, fn.name)] = {
                    _name(c) for c in _calls(fn)} & {"seed_order_board", "_seed_root"}
    assert found == CREATORS
    # The import and the route seed a root through `_seed_root`, and each other
    # node here. A wrong test leaves a folder with no board, or a root with two.
    guards = {}
    for name, function in (("import_writer.py", "_write_nodes"), ("tree.py", "create_node_in")):
        fn = next(f for f in _functions(_PROJECTS / name) if f.name == function)
        for node in ast.walk(fn):
            for branch, body in (("then", getattr(node, "body", [])),
                                 ("else", getattr(node, "orelse", []))):
                if isinstance(node, ast.If) and any(
                    isinstance(s, ast.Expr) and isinstance(s.value, ast.Await)
                    and _name(s.value.value) in {"seed_order_board", "_seed_root"} for s in body
                ):
                    call = next(_name(s.value.value) for s in body if isinstance(s, ast.Expr)
                                and isinstance(s.value, ast.Await))
                    guards[(function, call)] = (ast.unparse(node.test), branch)
    assert guards == {
        ("_write_nodes", "seed_order_board"): ("spec.kind != 'space'", "then"),
        ("_write_nodes", "_seed_root"): ("spec.kind == 'space'", "then"),
        ("create_node_in", "_seed_root"): ("parent_id is None", "then"),
        ("create_node_in", "seed_order_board"): ("parent_id is None", "else"),
    }
    root = next(f for f in _functions(_PROJECTS / "tree.py") if f.name == "_seed_root")
    assert [_name(c) for c in _calls(root)].count("seed_order_board") == 1


# ── R8: the routes ──────────────────────────────────────────────────────────

_BOARDS = (
    "SELECT id, position, config, created_by FROM pm_views "
    "WHERE project_id = CAST(:node AS uuid) AND view_type = 'board'")


@pytest.fixture
def world(promoted):  # noqa: F811
    tag = uuid.uuid4().hex[:8]
    who = f"board-{tag}@kite.test"
    _member(promoted, promoted.org_a, who)
    return SimpleNamespace(p=promoted, tag=tag, who=who, user=_principal(who, promoted.org_a))


def _one_board(p: Any, project: str) -> Any:
    rows = _all(p, _BOARDS, node=project)
    assert [r.position for r in rows] == [200.0], rows
    assert rows[0].config == {
        "column_by": "status", "sort_by": "manual", "filters": {"include_subtree": True}}
    return rows[0]


@_DB_GATE
async def test_each_node_gets_one_board(world) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.projects import item_lens, personal

    w = world
    async with _session(w.p) as call:
        space = await _space(call, w.user, f"Space {w.tag}")
        child = await _project(call, w.user, space, f"Child {w.tag}")
        sub = await _project(call, w.user, child, f"Sub {w.tag}")
        made = await call(w.user, "POST", "/projects/nodes", {
            "name": f"Folder {w.tag}", "parent_project_id": space, "kind": "folder"})
        assert made.status_code == 201, made.text
        folder = made.json()["id"]
        async with tenant_session(w.p.org_a) as db:
            root = await personal.ensure_personal_project(db, w.who)
            area = await personal.mint_personal_child(db, w.who, root, f"Area {w.tag}")
            await item_lens._PmLens("test").plan_apply(
                db, w.who, SimpleNamespace(name=f"Plan {w.tag}", description=None), [],
                source="manual")
        plan = str(_all(w.p, "SELECT id FROM pm_projects WHERE name = :n",
                        n=f"Plan {w.tag}")[0].id)
        for node in (space, child, sub, folder, str(root.id), str(area.id), plan):
            _one_board(w.p, node)
        # Only a space gets the list view.
        assert _count(w.p, "SELECT count(*) FROM pm_views WHERE project_id = "
                      "CAST(:node AS uuid) AND view_type = 'list'", node=child) == 0
        # V8: a folder keeps its board when it becomes a project. The lead converts it.
        _exec(w.p, "UPDATE pm_projects SET lead = :e WHERE id = CAST(:node AS uuid)",
              e=w.who, node=folder)
        done = await call(w.user, "POST", f"/projects/nodes/{folder}/convert", {"to": "project"})
        assert done.status_code == 200, done.text
        _one_board(w.p, folder)


@_DB_GATE
async def test_a_drag_in_a_child_project_holds(world) -> None:
    w = world
    async with _session(w.p) as call:
        space = await _space(call, w.user, f"Space {w.tag}")
        child = await _project(call, w.user, space, f"Child {w.tag}")
        tasks = []
        for name in ("one", "two"):
            made = await call(w.user, "POST", "/projects/tasks",
                              {"project_id": child, "title": name})
            assert made.status_code == 201, made.text
            tasks.append(made.json()["id"])
        # A view of the member's own, saved first, does not take the order.
        own = await call(w.user, "POST", f"/projects/nodes/{child}/views",
                         {"name": "Mine", "view_type": "board", "position": 300})
        assert own.status_code == 201, own.text
        views = (await call(w.user, "GET", f"/projects/nodes/{child}/views")).json()["rows"]
        board = next(v for v in views if v["view_type"] == "board")
        assert board["name"] == "Board"
        put = await call(w.user, "PUT", f"/projects/views/{board['id']}/positions", {
            "positions": [{"task_id": tasks[1], "position": 100},
                          {"task_id": tasks[0], "position": 200}]})
        assert put.status_code == 200, put.text

        async def order(project: str, view: str) -> dict[str, float | None]:
            got = await call(w.user, "GET", f"/projects/tasks?project_id={project}"
                             f"&include_subtree=true&view_id={view}")
            assert got.status_code == 200, got.text
            return {r["id"]: r["view_position"] for r in got.json()["rows"]}

        assert await order(child, board["id"]) == {tasks[1]: 100, tasks[0]: 200}
        # The parent keeps its own order.
        above = str(_one_board(w.p, space).id)
        assert await order(space, above) == {tasks[0]: None, tasks[1]: None}


# ── R8: the backfill ────────────────────────────────────────────────────────

#: Suite-private: a role is cluster-wide.
_OWNER_ROLE = "acb_t6725_fill_owner"
_OWNER_PW = "t6725_fill_scratch_pw"
ME = "maker@board-views.test"
MADE = datetime(2026, 11, 1, 12, tzinfo=UTC)
#: name -> (parent, the positions of the board views it has before the file)
NODES: dict[str, tuple[str | None, tuple[float | None, ...]]] = {
    "space": (None, (200.0,)),
    "personal": (None, ()),
    "child": ("space", ()),
    "folder": ("space", ()),
    "archived": ("space", ()),
    "saved": ("space", (300.0,)),
    "chat_saved": ("space", (None,)),
}


def _drop(admin_url: Any, name: str) -> None:
    with create_engine(admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))


def _seed(c: Any, org: str) -> dict[str, str]:
    ids = {name: str(uuid.uuid4()) for name in NODES}
    for name, (parent, boards) in NODES.items():
        c.execute(text(
            "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses, "
            "parent_project_id, kind, created_at, updated_at, archived_at) VALUES (:id, :o, :n, "
            ":e, :root, CAST(:up AS uuid), :k, :at, :at, CAST(:arch AS timestamptz))"), {
            "id": ids[name], "o": org, "n": name, "e": ME, "root": parent is None,
            "up": ids[parent] if parent else None, "k": "folder" if name == "folder" else "project",
            "at": MADE, "arch": MADE if name == "archived" else None})
        for position in boards:
            c.execute(text(
                "INSERT INTO pm_views (organization_id, project_id, name, view_type, position, "
                "created_by) VALUES (:o, :p, 'before', 'board', :pos, :e)"),
                {"o": org, "p": ids[name], "pos": position, "e": ME})
    return ids


@pytest.fixture(scope="module")
def migrated():
    """The seeded catalog, with the migration run ONCE by the bound owner."""
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_t6725"
    _drop(admin_url, dedicated)
    with create_engine(admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        create_scratch_db(c, dedicated)
    ded_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_url, future=True)
    with eng.begin() as conn:
        exec_ladder_files(conn, [p for p in ladder() if Path(p).name != _MIGRATION.name],
                          init_schema=True)
    for phase in ("01_add_columns.sql", "02_backfill.sql",
                  "03_constraints.sql", "04_policies.sql"):
        with eng.begin() as conn:
            _apply_generated_phase(conn, phase)
    with eng.begin() as conn:
        owner_parity(conn)
    with create_engine(ded_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_OWNER_ROLE}') THEN CREATE ROLE {_OWNER_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_OWNER_ROLE} WITH LOGIN PASSWORD '{_OWNER_PW}' "
                   f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT "{_OWNER_ROLE}" TO CURRENT_USER WITH SET TRUE'))
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_OWNER_ROLE}'))
        c.execute(text(f"GRANT USAGE, CREATE ON SCHEMA public TO {_OWNER_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_OWNER_ROLE}"))
        for table in ("pm_projects", "pm_views"):
            c.execute(text(f'ALTER TABLE {table} OWNER TO "{_OWNER_ROLE}"'))

    ns = SimpleNamespace(eng=eng, orgs={})
    with eng.begin() as c:
        for slug in ("t6725-a", "t6725-b"):
            org = str(uuid.uuid4())
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :slug, :slug)"), {"id": org, "slug": slug})
            ns.orgs[org] = _seed(c, org)
    ns.owner = create_engine(
        admin_url.set(database=dedicated, username=_OWNER_ROLE, password=_OWNER_PW), future=True)
    with ns.owner.connect() as c:
        # The trap, checked: the unbound owner sees no project.
        assert c.execute(text("SELECT count(*) FROM pm_projects")).scalar() == 0
    with ns.owner.begin() as conn:
        _exec_file(conn, str(_MIGRATION))
    yield ns
    ns.owner.dispose()
    eng.dispose()
    _drop(admin_url, dedicated)


def _new(ns: Any) -> list[Any]:
    with ns.eng.connect() as c:
        return c.execute(text(
            "SELECT id, organization_id::text AS org, project_id::text AS project, name, position, "
            "config, created_by, created_at, updated_at FROM pm_views "
            "WHERE view_type = 'board' AND name = 'Board' ORDER BY id")).all()


def _want(ns: Any) -> set[tuple[str, str]]:
    return {(org, pid) for org, ids in ns.orgs.items() for name, pid in ids.items()
            if name != "space"}


@_DB_GATE
def test_each_node_of_each_org_has_its_board(migrated) -> None:
    rows = _new(migrated)
    assert len(rows) == len(_want(migrated))
    assert {(r.org, r.project) for r in rows} == _want(migrated)
    for r in rows:
        assert (r.position, r.created_by) == (200.0, ME)
        assert r.config == {
            "column_by": "status", "sort_by": "manual", "filters": {"include_subtree": True}}


@_DB_GATE
def test_the_new_row_is_as_old_as_its_project(migrated) -> None:
    """And so an import that ended before the file can still be discarded."""
    from gateway.routes.projects.import_discard import NODE_WORK_SQL

    assert {(r.created_at, r.updated_at) for r in _new(migrated)} == {(MADE, MADE)}
    org, ids = next(iter(migrated.orgs.items()))
    with migrated.eng.connect() as c:
        def work(node: str) -> list[Any]:
            return c.execute(text(NODE_WORK_SQL), {
                "org": org, "run": str(uuid.uuid4()), "n": 5, "nodes": [ids[node]],
                "finished": MADE + timedelta(minutes=5)}).all()

        assert work("child") == []
        # The member's own view is still work that a discard must not delete.
        assert len(work("saved")) == 1


@_DB_GATE
def test_a_second_run_adds_nothing(migrated) -> None:
    before = _new(migrated)
    with migrated.owner.begin() as conn:
        _exec_file(conn, str(_MIGRATION))
    assert _new(migrated) == before


@_DB_GATE
def test_a_superuser_gives_the_same_rows(migrated) -> None:
    before = [tuple(r)[1:] for r in _new(migrated)]
    with migrated.eng.begin() as c:
        c.execute(text("DELETE FROM pm_views WHERE name = 'Board'"))
    assert _new(migrated) == []
    with migrated.eng.begin() as conn:
        _exec_file(conn, str(_MIGRATION))
    assert sorted(map(repr, (tuple(r)[1:] for r in _new(migrated)))) == sorted(map(repr, before))
