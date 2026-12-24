"""The object options ``append_only`` and ``writer``, the hermetic half (OPM-1a).

Spec: ``project-docs/specs/operations_apps.md`` §3.2 (the first two rows) and
the §13 row OPM-1a (task 4608). Code: ``gateway/studio/objects_store.py``,
``gateway/studio/logic/apply.py``, ``acb_common/studio_manifest.py`` and the
migration ``studio_append_only`` (562 at build). The R8 half, on a real
database as the app role, is ``test_studio_append_only_r8.py``.

The fences here:

* ``logic_module`` of ``apply_writes`` is passed by ``logic/apply.py`` only.
  Any other production file that names it fails
  (``test_only_the_apply_step_passes_logic_module``).
* The migration holds the column, the CHECK, the trigger and its two ways
  through. The test finds the file by CONTENT, never by number (R1).
* ``purge_records`` marks each chunk for the trigger, and sets the mark back.
* The sync refuses to turn ``append_only`` off, and checks both options.
* The door maps both refusals to a 422 with their text.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common.studio_access import Viewer
from acb_common.studio_manifest import LOGIC_NAME, ObjectDef, validate_manifest
from gateway.routes.studio import invoke
from gateway.studio import objects_store as store
from gateway.studio.logic import apply as logic_apply

from tests.unit.test_studio_logic import ANA, FakeStore, _apply, _module, _w

ROOT = Path(__file__).resolve().parents[2]
APPLY = ROOT / "apps/services/gateway/gateway/studio/logic/apply.py"
STORE = ROOT / "apps/services/gateway/gateway/studio/objects_store.py"
KEYWORD = "logic_module"


# ── the fence: one caller passes logic_module ──────────────────────────────


def _production_files() -> list[Path]:
    out: list[Path] = []
    for base in (ROOT / "apps", ROOT / "packages"):
        for path in base.rglob("*.py"):
            parts = set(path.parts)
            if parts & {"tests", "node_modules", ".venv", "__pycache__"}:
                continue
            out.append(path)
    return out


def _uses(path: Path) -> list[tuple[int, str]]:
    """Each place in *path* that passes or builds the keyword ``logic_module``:
    a keyword argument of a call, and a string constant (a dict key, a splat
    or a ``getattr``). A parameter of a function is no use."""
    source = path.read_text(encoding="utf-8-sig")
    if KEYWORD not in source:
        # No AST form of the keyword can skip its text: a keyword, a string
        # and a dict key each hold the name whole.
        return []
    tree = ast.parse(source, filename=str(path))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == KEYWORD:
            found.append((node.value.lineno, "keyword"))
        elif isinstance(node, ast.Constant) and node.value == KEYWORD:
            found.append((node.lineno, "string"))
    return found


def test_only_the_apply_step_passes_logic_module() -> None:
    """A form, the chat, the MCP, a workflow, a bulk batch and a CSV import
    pass no ``logic_module``, so the store refuses their write of an object
    with a ``writer``. Only the apply step of a module passes it."""
    files = _production_files()
    assert len(files) > 500, "non-vacuity: the scan reads the production tree"
    allowed = {APPLY.resolve(), STORE.resolve()}
    others = {str(p.relative_to(ROOT)): _uses(p) for p in files if p.resolve() not in allowed}
    assert {k: v for k, v in others.items() if v} == {}


def test_the_apply_step_passes_the_name_of_the_module_that_ran() -> None:
    """Non-vacuity of the fence, and the value: both calls of ``apply_writes``
    in ``apply.py`` pass ``module.name``, never a value of the proposal."""
    tree = ast.parse(APPLY.read_text(encoding="utf-8"))
    values = [ast.unparse(k.value) for k in ast.walk(tree)
              if isinstance(k, ast.keyword) and k.arg == KEYWORD]
    assert values == ["module.name", "module.name"]
    # The store uses the name only in its own signature and its check.
    assert [kind for _, kind in _uses(STORE)] == ["string"]


def test_the_apply_step_hands_the_module_name_to_the_store() -> None:
    _, fake, _ = _apply([_w()])
    _, fake2, _ = _apply([_w()], preview=True)
    assert fake.modules == ["test_echo"] and fake2.modules == ["test_echo"]


# ── the migration (found by content, R1) ──────────────────────────────────


def _migration() -> str:
    hits = [p for p in (ROOT / "infra/postgres").glob("*.sql")
            if "CREATE TRIGGER studio_records_append_only" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0].read_text(encoding="utf-8")


def test_the_migration_adds_the_columns_expand_only() -> None:
    sql = _migration()
    assert "SET LOCAL lock_timeout" in sql and sql.count("BEGIN;") == 1 and "COMMIT;" in sql
    assert ("ALTER TABLE studio_objects ADD COLUMN IF NOT EXISTS append_only BOOLEAN "
            "NOT NULL DEFAULT false;") in sql
    assert "ALTER TABLE studio_objects ADD COLUMN IF NOT EXISTS writer TEXT;" in sql
    for word in ("DROP COLUMN", "RENAME", "DROP TABLE"):
        assert word not in sql.upper(), word


def test_the_writer_check_holds_the_logic_name_of_the_manifest() -> None:
    sql = _migration()
    m = re.search(r"writer ~ '\^(.+?)\$'", sql)
    assert m is not None and m.group(1) == LOGIC_NAME


def test_the_trigger_refuses_update_and_delete_with_two_ways_through() -> None:
    sql = _migration()
    assert "BEFORE UPDATE OR DELETE ON studio_records" in sql
    assert "FOR EACH ROW EXECUTE FUNCTION studio_records_append_only()" in sql
    assert "DROP TRIGGER IF EXISTS studio_records_append_only ON studio_records;" in sql
    body = sql.split("CREATE OR REPLACE FUNCTION studio_records_append_only()", 1)[1]
    body = body.split("$fn$;", 1)[0]
    # The two ways through apply to a DELETE only.
    assert ("IF TG_OP = 'DELETE' AND (pg_trigger_depth() > 1\n"
            "                             OR current_setting('studio.purge', true) = 'on')"
            in body)
    assert "o.append_only" in body and "restrict_violation" in body
    assert "SECURITY DEFINER" not in body
    # Repair round 1: a TEMP table named studio_objects cannot hide the real one.
    assert "SET search_path = pg_catalog, public, pg_temp" in body
    assert "FROM public.studio_objects o" in body


# ── the purge marks each chunk ─────────────────────────────────────────────


def test_the_purge_marks_each_chunk_and_sets_the_mark_back() -> None:
    src = inspect.getsource(store.purge_records)
    on, run, off = (src.index("execute(text(_PURGE_ON_SQL))"), src.index("text(_PURGE_SQL)"),
                    src.index("execute(text(_PURGE_OFF_SQL))"))
    assert on < run < off
    assert store._PURGE_ON_SQL == "SELECT set_config('studio.purge', 'on', true)"
    assert store._PURGE_OFF_SQL == "SELECT set_config('studio.purge', 'off', true)"


class _Db:
    """A session that records each statement and answers each read empty."""

    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        self.sql.append(str(stmt))

        class _R:
            rowcount = 1

            def scalar_one(self) -> str:
                return "0"

            def all(self) -> list[Any]:
                return [("11111111-1111-1111-1111-111111111111",)]

            def one(self) -> tuple[str]:
                return ("0",)

        return _R()

    def begin_nested(self) -> Any:
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def cm() -> Any:
            yield

        return cm()


def test_the_purge_runs_on_then_delete_then_off_for_each_chunk() -> None:
    db = _Db()
    asyncio.run(store.purge_records(db, "22222222-2222-2222-2222-222222222222", limit=5))
    marks = [s for s in db.sql if "studio.purge" in s or s == store._PURGE_SQL]
    assert marks == [store._PURGE_ON_SQL, store._PURGE_SQL, store._PURGE_OFF_SQL]


# ── the sync: the options and one-way ──────────────────────────────────────


def _row(append_only: bool = False, writer: str | None = None) -> store.StudioObject:
    return store.StudioObject("oid", "pid", "ledger", None, ANA, None, None, (),  # type: ignore[arg-type]
                              append_only=append_only, writer=writer)


def _item(**options: Any) -> store._Item:
    problems: list[store.SyncProblem] = []
    item = store._read_entry({"name": "ledger", "fields": [], **options}, problems)
    assert item is not None and problems == []
    return item


@pytest.mark.parametrize("options", [
    {"append_only": "yes"}, {"append_only": 1}, {"writer": "Bad-Name"}, {"writer": ""},
    {"writer": 7}, {"writer": "x" * 49},
], ids=["str", "int", "dash", "empty", "number", "long"])
def test_a_bad_option_is_a_store_refusal(options: dict[str, Any]) -> None:
    problems: list[store.SyncProblem] = []
    assert store._read_entry({"name": "ledger", "fields": [], **options}, problems) is None
    [problem] = problems
    assert problem.kind == store.STORE_REFUSED and problem.object == "ledger"


def test_the_options_of_the_manifest_reach_the_item() -> None:
    item = _item(append_only=True, writer="ops_post_stock")
    assert (item.append_only, item.writer) == (True, "ops_post_stock")
    plain = _item()
    assert (plain.append_only, plain.writer) == (False, None)


def test_append_only_cannot_turn_off() -> None:
    problems: list[store.SyncProblem] = []
    item = _item(append_only=False)
    store._plan_options(item, _row(append_only=True), problems)
    [problem] = problems
    assert problem.kind == store.OPTION_CHANGED == "option_changed"
    assert "append-only" in problem.message and not item.set_options


@pytest.mark.parametrize(("stored", "wanted", "changes"), [
    ((False, None), {"append_only": True}, True),
    ((True, None), {"append_only": True}, False),
    ((False, None), {"writer": "poster"}, True),
    ((False, "poster"), {}, True),
    ((False, "poster"), {"writer": "other"}, True),
    ((True, "poster"), {"append_only": True, "writer": "poster"}, False),
    ((False, None), {}, False),
])
def test_the_options_plan(stored: tuple[bool, str | None], wanted: dict[str, Any],
                          changes: bool) -> None:
    problems: list[store.SyncProblem] = []
    item = _item(**wanted)
    store._plan_options(item, _row(*stored), problems)
    assert problems == [] and item.set_options is changes


def test_the_options_statement_never_turns_append_only_off() -> None:
    assert "append_only = (append_only OR CAST(:append_only AS boolean))" in store._SET_OPTIONS_SQL


def test_the_sync_writes_the_options_after_the_new_objects() -> None:
    src = inspect.getsource(store._apply_sync)
    assert src.index("_sync_new_objects(") < src.index("_sync_options(") < src.index(
        "_sync_new_fields(")


# ── the batch: refusals before any statement ───────────────────────────────


class _NoDb:
    async def execute(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("no statement may run")


@pytest.mark.parametrize("bad", ["Ops-Post", "", 7, "x" * 49, "ops post"])
def test_a_bad_logic_module_is_refused_before_any_statement(bad: Any) -> None:
    with pytest.raises(store.ObjectStoreError, match="logic_module"):
        asyncio.run(store.apply_writes(
            _NoDb(), ANA, package_id="22222222-2222-2222-2222-222222222222", writes=[],
            viewer=Viewer(ANA), logic_module=bad))


def _batch(module: str | None) -> store._Batch:
    return store._Batch(ANA, "pid", [], Viewer(ANA), None, module)


def test_the_writer_check() -> None:
    store._check_writer(_batch(None), "note", None)
    store._check_writer(_batch("poster"), "note", None)
    store._check_writer(_batch("poster"), "entry", "poster")
    for module in (None, "other"):
        with pytest.raises(store.WriterOnly) as caught:
            store._check_writer(_batch(module), "entry", "poster")
        assert "`poster`" in str(caught.value) and "`entry`" in str(caught.value)


def test_a_one_write_call_never_names_a_module() -> None:
    """``create_record``, ``update_record`` and ``delete_record`` are batches of
    one through ``_one_write``, which passes no module."""
    src = inspect.getsource(store._one_write)
    assert "logic_module" not in src and "_apply_batch(db, who, pid, _clean_writes([write]), seen)" in src


def test_both_refusals_are_access_refusals_that_name_no_record() -> None:
    assert issubclass(store.AppendOnly, store.AccessDenied)
    assert issubclass(store.WriterOnly, store.AccessDenied)
    assert (store.AppendOnly.code, store.WriterOnly.code) == ("append_only", "writer_only")


@pytest.mark.parametrize("exc", [
    store.AppendOnly(store._append_only_text("ledger")),
    store.WriterOnly("Only the logic module `poster` writes records of `entry`, so use its action."),
])
def test_the_door_answers_422_with_the_text(exc: Exception) -> None:
    out = invoke._Outcome(action="add")
    assert invoke._set_write_error(out, exc) is True
    assert out.fail is not None
    detail = out.fail.error.detail
    assert out.fail.error.status_code == 422
    assert detail["code"] == invoke.ACCESS_DENIED and detail["message"] == str(exc)


# ── the manifest keys ─────────────────────────────────────────────────────


def _manifest(**options: Any) -> dict[str, Any]:
    return {"studio": 1, "id": "stock", "name": "Stock", "purpose": "Track stock.",
            "objects": [{"name": "ledger", "fields": [{"key": "item", "type": "text"}],
                         **options}],
            "actions": [{"id": "find", "uses": "object:ledger.list"},
                        {"id": "post", "uses": "logic:ops_post_stock"}]}


def test_the_manifest_takes_both_options() -> None:
    assert validate_manifest(_manifest(append_only=True, writer="ops_post_stock")) == []
    assert set(ObjectDef.model_fields) >= {"append_only", "writer"}


@pytest.mark.parametrize("options", [
    {"append_only": "yes"}, {"writer": "Ops-Post"}, {"writer": 3}, {"writer": "x" * 49},
])
def test_the_manifest_refuses_a_bad_option(options: dict[str, Any]) -> None:
    errs = validate_manifest(_manifest(**options))
    assert errs and all(e.path.startswith("objects[0]") or "objects" in e.path for e in errs), errs


def test_the_logic_name_is_the_name_of_a_logic_ref() -> None:
    """``writer`` and ``logic:<name>`` take one grammar, so a writer can always
    be a module that an action runs."""
    from acb_common.studio_manifest import parse_uses

    ref = parse_uses("logic:ops_post_stock")
    assert ref is not None and ref.logic == "ops_post_stock"
    assert logic_apply.objects_store is store
    assert _module().name == "test_echo" and FakeStore().modules == []


# ── Repair round 1 ─────────────────────────────────────────────────────────


def test_a_writer_must_name_a_logic_action_of_the_manifest() -> None:
    doc = _manifest(writer="ops_post_stock")
    assert validate_manifest(doc) == []
    doc["actions"] = [{"id": "find", "uses": "object:ledger.list"}]
    [err] = validate_manifest(doc)
    assert err.path == "$.objects[0].writer" and "logic:ops_post_stock" in err.message
    other = _manifest(writer="another_module")
    [err] = validate_manifest(other)
    assert err.path == "$.objects[0].writer"


_ROLL = {"name": "how_many", "kind": "rollup", "target": "entries", "source": "entry",
         "via": "account", "agg": "count"}


def _plan(**options: Any) -> list[store.SyncProblem]:
    account = {"name": "account", "fields": [{"key": "entries", "type": "number"}],
               "rules": [_ROLL], **options}
    entry = {"name": "entry", "fields": [
        {"key": "account", "type": "relation", "to": "account", "hot": True}]}
    _, problems = asyncio.run(store._plan_sync(None, [], [account, entry]))
    return problems


@pytest.mark.parametrize("options", [{"append_only": True}, {"writer": "ops_post_stock"}])
def test_a_rollup_onto_an_append_only_or_written_parent_is_a_problem(
        options: dict[str, Any]) -> None:
    [problem] = _plan(**options)
    assert (problem.kind, problem.object, problem.rule) == (
        store.RULES_REFUSED, "account", "how_many")


def test_a_rollup_onto_a_plain_parent_plans_clean() -> None:
    assert _plan() == []


def test_a_stored_append_only_parent_refuses_a_rollup_too() -> None:
    item = _item(append_only=True)
    item.rules = store.parse_rules([_ROLL])
    problems: list[store.SyncProblem] = []
    store._plan_rollup_parent(item, problems)
    assert [p.rule for p in problems] == ["how_many"]
