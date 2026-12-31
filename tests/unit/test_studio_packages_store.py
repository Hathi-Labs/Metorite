"""WS-STU A3 — the package store, with no database (hermetic).

Spec: ``project-docs/specs/ai_studio.md`` §3.6 and the §14 A3 row. Code:
``gateway/studio/packages_store.py``. The R8 twin is
``tests/unit/test_studio_packages_r8.py``.

What this suite holds:

a. The store validates a manifest before each write. A manifest that A2's
   ``validate_manifest`` refuses raises one ``PackageStoreError`` that
   carries A2's paths, and no statement runs.
b. The store checks the JSON text itself: an object, no NUL, no key that is
   not text, no float that Postgres writes longer, no lone surrogate, and at
   most 256 KiB. A manifest of exactly the limit passes.
c. The slug is ``<manifest id>-<8 hex digits of the new id>``. A taken slug
   makes the store try a new id, and the last refusal names no slug.
d. Each statement filters on the bound org, the format and the member, and no
   INSERT names an org.
e. Each of the five App Workshop readers skips a package. An empty
   `workspace_path` never means the working directory.
f. ``update_manifest`` refuses a new manifest id, and only the store writes
   a package (a source scan of ``apps/`` and ``packages/``).
g. A read of a row with no folder (``_to_detail``, ``_effective_manifest``)
   answers from the stored manifest, never 409 (fix round 2).
h. Publish, versions and rollback (A4): the order of the statements, the
   catalog check, the row lock, and a source scan that finds no UPDATE of
   ``app_versions``, no review proposal and no ``record_app_audit``.
i. The files of a tool version (SBX-5a).
j. A stored tool (SBX-5b1, ``agent_sandbox.md`` §12.6 decisions 12 and
   13): a plain publish of a package whose live version has files refuses
   and writes nothing, and no code deletes a version row.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import hashlib
import inspect
import json
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit import _r8_lists as r8_lists

pytest.importorskip("sqlalchemy")

from acb_common import studio_manifest
from acb_skills import studio_checks, studio_child
from gateway.studio import packages_store as store

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "COMMENT ON COLUMN apps.format IS" in p.read_text(encoding="utf-8"))
#: STU-CAP-1. The file that raised the caps of the files and of the manifest. Found by content (R1).
_SIZE_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "$studio_app_size$" in p.read_text(encoding="utf-8"))

MANIFEST: dict[str, Any] = {
    "studio": 1,
    "id": "quotes",
    "name": "Quotes",
    "purpose": "Write quotes from the price list.",
    "objects": [{"name": "quote", "fields": [
        {"key": "customer", "type": "text"},
        {"key": "amount", "type": "money"},
    ]}],
    "actions": [{"id": "set_amount", "uses": "object:quote.update", "set": {"amount": 1}}],
    "views": [{"id": "list", "block": "table", "source": {"object": "quote"},
               "columns": ["customer", "amount"]}],
}


def _manifest(**patch: Any) -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d.update(patch)
    return d


def _size(doc: dict[str, Any]) -> int:
    return len(json.dumps(doc, ensure_ascii=False).encode("utf-8"))


def manifest_of_size(size: int, base: dict[str, Any] | None = None) -> dict[str, Any]:
    """A valid manifest whose JSON text holds exactly *size* bytes. The
    markdown views carry the bulk, at most 20,000 characters each (A2).
    *base* is the start, ``MANIFEST`` by default."""
    doc = copy.deepcopy(base) if base is not None else _manifest()
    i = 0
    while _size(doc) < size:
        view = {"id": f"note-{i}", "block": "markdown", "text": ""}
        doc["views"].append(view)
        i += 1
        view["text"] = "x" * max(0, min(size - _size(doc), studio_manifest.MAX_STRING_CHARS))
    over = _size(doc) - size
    if over > 0:
        prev = doc["views"][-2]
        prev["text"] = prev["text"][:-over]
    assert _size(doc) == size
    return doc


class _Result:
    def __init__(self, row: Any) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row

    def all(self) -> list[Any]:
        return [] if self._row is None else [self._row]


class _FakeDb:
    """Records each statement. Answers the queued rows in order, then None."""

    def __init__(self, *rows: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._rows = list(rows)

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        self.calls.append((str(stmt), dict(params or {})))
        return _Result(self._rows.pop(0) if self._rows else None)


def _row(params: dict[str, Any]) -> tuple[Any, ...]:
    now = datetime.now(UTC)
    return (params.get("id", str(uuid.uuid4())), params.get("slug", "quotes-00000000"),
            params["name"], params["desc"], params["m"], "private", "draft",
            params["manifest"], None, now, now, None, None)


class _EchoDb(_FakeDb):
    """Answers each INSERT with the row that it wrote, after *misses* Nones."""

    def __init__(self, misses: int = 0) -> None:
        super().__init__()
        self.misses = misses

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        self.calls.append((str(stmt), dict(params or {})))
        if self.misses:
            self.misses -= 1
            return _Result(None)
        return _Result(_row(dict(params or {})))


def _run(coro: Any) -> Any:
    import asyncio

    return asyncio.run(coro)


# ── a. Validate before write ────────────────────────────────────────────────


def test_the_example_manifest_is_valid() -> None:
    assert studio_manifest.validate_manifest(MANIFEST) == []
    assert json.loads(store.check_manifest(MANIFEST)) == MANIFEST


@pytest.mark.parametrize(("patch", "path"), [
    ({"views": [{"id": "list", "block": "spreadsheet"}]}, "$.views[0].block"),
    ({"views": [{"id": "list", "block": "table", "color": "#ff0000"}]}, "$.views[0].color"),
    ({"studio": 2}, "$.studio"),
    ({"id": "Bad Id"}, "$.id"),
    ({"rules": []}, "$.rules"),
])
def test_an_invalid_manifest_raises_a2s_paths_and_writes_nothing(
        patch: dict[str, Any], path: str) -> None:
    bad = _manifest(**patch)
    a2_paths = [e.path for e in studio_manifest.validate_manifest(bad)]
    assert path in a2_paths
    for call in (lambda db: store.create_package(db, "ana@x.test", bad, author=store.NO_HISTORY),
                 lambda db: store.update_manifest(db, "ana@x.test", str(uuid.uuid4()), bad, author=store.NO_HISTORY)):
        db = _FakeDb()
        with pytest.raises(store.PackageStoreError) as exc:
            _run(call(db))
        assert exc.value.paths == a2_paths
        assert all(e.message for e in exc.value.errors)
        assert db.calls == []


@pytest.mark.parametrize("doc", [[], "quotes", None, 1, ("studio", 1)])
def test_a_manifest_that_is_not_an_object_is_refused(doc: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.create_package(db, "ana@x.test", doc, author=store.NO_HISTORY))
    assert exc.value.paths == ["$"]
    assert db.calls == []


def test_a_missing_studio_key_is_refused() -> None:
    """The CHECK tests `studio` too. The store refuses it first, through A2."""
    doc = _manifest()
    del doc["studio"]
    with pytest.raises(store.PackageStoreError) as exc:
        store.check_manifest(doc)
    assert "$.studio" in exc.value.paths


# ── b. The JSON text ────────────────────────────────────────────────────────


def test_the_size_cap_is_the_number_of_a2_and_of_the_check() -> None:
    assert store.MAX_MANIFEST_BYTES == studio_manifest.MAX_DOC_BYTES == 1048576
    assert (f"octet_length(manifest::text) <= {store.MAX_MANIFEST_BYTES}"
            in _SIZE_MIGRATION.read_text(encoding="utf-8"))


def test_a_manifest_of_exactly_the_limit_passes_and_one_byte_more_is_refused(
        monkeypatch: pytest.MonkeyPatch) -> None:
    # The size is of the check here. ``test_studio_child.py`` holds the child (STU-ISO-1).
    monkeypatch.setattr(studio_child, "CHILD_AT", 1 << 40)
    at = manifest_of_size(store.MAX_MANIFEST_BYTES)
    assert len(store.check_manifest(at).encode("utf-8")) == store.MAX_MANIFEST_BYTES
    over = manifest_of_size(store.MAX_MANIFEST_BYTES + 1)
    # A2's estimate passes it, so only the store's own count refuses it.
    assert studio_manifest.validate_manifest(over) == []
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.create_package(db, "ana@x.test", over, author=store.NO_HISTORY))
    assert exc.value.paths == ["$"]
    assert "1 MiB" in exc.value.errors[0].message
    assert db.calls == []


def _with_set(value: Any) -> dict[str, Any]:
    return _manifest(actions=[{"id": "set_amount", "uses": "object:quote.update",
                               "set": {"amount": value}}])


@pytest.mark.parametrize(("doc", "path"), [
    (_manifest(name="Quo\x00tes"), "$.name"),
    (_with_set("a\x00b"), "$.actions[0].set.amount"),
    (_with_set({"k\x00": 1}), "$.actions[0].set.amount"),
    (_with_set({1: "x"}), "$.actions[0].set.amount"),
    (_with_set(1e308), "$.actions[0].set.amount"),
    (_with_set(1e-07), "$.actions[0].set.amount"),
    (_with_set(1e15), "$.actions[0].set.amount"),
    (_with_set(float("nan")), "$.actions[0].set.amount"),
    (_with_set(float("inf")), "$.actions[0].set.amount"),
    (_with_set("lone \ud800 surrogate"), "$"),
])
def test_the_store_refuses_text_that_jsonb_refuses_or_grows(doc: dict[str, Any], path: str) -> None:
    """A2 passes each of these. Postgres refuses the NUL and the surrogate,
    and writes a float in exponent form longer than the store counts it."""
    assert studio_manifest.validate_manifest(doc) == []
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.create_package(db, "ana@x.test", doc, author=store.NO_HISTORY))
    assert exc.value.paths == [path]
    assert db.calls == []


@pytest.mark.parametrize("value", [0.5, 1.0, -2.25, 123456789012345.0, 10, -3, True, None])
def test_the_store_takes_a_number_whose_text_does_not_grow(value: Any) -> None:
    doc = _with_set(value)
    assert json.loads(store.check_manifest(doc)) == doc


# ── c. The slug ─────────────────────────────────────────────────────────────


def test_the_slug_is_the_manifest_id_and_8_hex_digits_of_the_new_id() -> None:
    db = _EchoDb()
    pkg = _run(store.create_package(db, " Ana@X.test ", MANIFEST, author=store.NO_HISTORY))
    assert len(db.calls) == 1
    _sql, params = db.calls[0]
    new_id = uuid.UUID(params["id"])
    assert params["slug"] == f"quotes-{new_id.hex[:8]}"
    assert re.fullmatch(r"quotes-[0-9a-f]{8}", pkg.slug)
    assert pkg.id == str(new_id)
    assert params["m"] == "ana@x.test"
    assert (params["name"], params["desc"]) == (MANIFEST["name"], MANIFEST["purpose"])
    assert json.loads(params["manifest"]) == MANIFEST
    assert pkg.visibility == "private" and pkg.status == "draft"


def test_a_taken_slug_makes_the_store_try_a_new_id() -> None:
    db = _EchoDb(misses=1)
    pkg = _run(store.create_package(db, "ana@x.test", MANIFEST, author=store.NO_HISTORY))
    assert len(db.calls) == 2
    (_, first), (_, second) = db.calls
    assert first["id"] != second["id"] and first["slug"] != second["slug"]
    assert pkg.slug == second["slug"]


def test_when_every_try_is_taken_the_refusal_names_no_slug() -> None:
    db = _EchoDb(misses=store.SLUG_TRIES)
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.create_package(db, "ana@x.test", MANIFEST, author=store.NO_HISTORY))
    assert len(db.calls) == store.SLUG_TRIES
    assert exc.value.errors == []
    text = str(exc.value)
    for _, params in db.calls:
        assert params["slug"] not in text
    assert "quotes" not in text


# ── d. The statements ───────────────────────────────────────────────────────


def test_the_insert_writes_a_private_draft_package_and_names_no_org() -> None:
    sql = store._CREATE_SQL
    columns = sql.split("INSERT INTO apps", 1)[1].split(")", 1)[0]
    assert "organization_id" not in columns
    assert "format" in columns and "workspace_path" in columns
    assert "'private', 'draft'" in sql and "'', 'manifest')" in sql
    # A3b-1: the clause names no column, so it holds with both slug keys.
    assert "ON CONFLICT DO NOTHING" in sql


@pytest.mark.parametrize("name", ["_GET_SQL", "_LIST_SQL", "_UPDATE_SQL"])
def test_each_read_and_update_filters_on_org_format_and_member(name: str) -> None:
    sql = getattr(store, name)
    assert f"organization_id = {store._BOUND_ORG}" in sql
    assert "format = 'manifest'" in sql
    assert "owner_email = :m" in sql
    assert ":org" not in sql


def test_the_pin_lock_statement_binds_the_org_and_filters_no_status() -> None:
    """SBX-12d. The statement of a pin removal binds the org (RLS is a second
    layer), locks ``FOR KEY SHARE``, and names no status or pause column, so a
    pin of a paused or archived package can go."""
    sql = store._MEMBER_PIN_LOCK_SQL
    assert f"organization_id = {store._BOUND_ORG}" in sql
    assert "format = 'manifest'" in sql
    assert sql.rstrip().endswith("FOR KEY SHARE")
    assert ":org" not in sql
    for word in ("status", "paused", "archived"):
        assert word not in sql, word


def test_the_update_changes_no_slug_visibility_status_or_format() -> None:
    sets = store._UPDATE_SQL.split(" SET ", 1)[1].split(" WHERE ", 1)[0]
    for column in ("slug", "visibility", "status", "format", "owner_email"):
        assert f"{column} =" not in sets, column


def test_the_store_has_no_route_and_no_org_argument() -> None:
    src = inspect.getsource(store)
    assert "APIRouter" not in src and "gateway.routes" not in src
    for fn in (store.create_package, store.get_package, store.list_packages,
               store.update_manifest):
        params = inspect.signature(fn).parameters
        assert list(params)[:2] == ["db", "member"], fn.__name__
        assert not [p for p in params if "org" in p], fn.__name__


@pytest.mark.parametrize("member", ["", "   ", None, 7])
def test_a_bad_member_is_refused_before_the_db(member: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.list_packages(db, member))
    assert db.calls == []


@pytest.mark.parametrize("package_id", ["", "not-a-uuid", None, 12])
def test_a_bad_package_id_is_refused_before_the_db(package_id: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.get_package(db, "ana@x.test", package_id))
    assert db.calls == []


# ── e. The readers that skip a package ──────────────────────────────────────


def test_each_app_workshop_reader_skips_a_package() -> None:
    """Without the guard, a package shows in /apps, opens on a slug route,
    shows as a pin, or becomes an agent tool. The R8 twin runs each one."""
    from gateway.routes import workspace
    from gateway.routes.apps import _common, lifecycle, pins
    from orchestrator import app_tools

    guard = "format IS DISTINCT FROM 'manifest'"
    for fn in (_common.load_app, lifecycle.list_apps, pins.list_pinned_apps,
               app_tools._granted_live_apps, workspace._app_workspace_for):
        assert guard in inspect.getsource(fn), fn.__qualname__


def test_the_r8_twin_is_named_in_the_ci_skip_guard() -> None:
    """The `--must-run` list of pr-check.yml is kept by hand. Without the
    entry, the R8 twin skips in CI with no database and the job stays green.
    This suite has no database gate, so it always reads the list."""
    assert "tests/unit/test_studio_packages_r8.py" in r8_lists.must_run()


def test_an_empty_workspace_path_is_never_the_working_directory() -> None:
    """`Path('')` is `.`, the working directory of the process. A package
    stores `workspace_path = ''`, so the one rule answers None for it."""
    from fastapi import HTTPException
    from gateway.routes.apps import _common

    for value in ("", "   ", "\t", None):
        assert _common.workspace_dir(value) is None, repr(value)
        with pytest.raises(HTTPException) as exc:
            _common.app_workspace(SimpleNamespace(workspace_path=value))
        assert exc.value.status_code == 409
    assert _common.workspace_dir("/srv/apps/quotes") == Path("/srv/apps/quotes")
    assert _common.app_workspace({"workspace_path": "/srv/apps/quotes"}) == Path(
        "/srv/apps/quotes")


class _GraphSession:
    """The sync session of ``acb_graph.tenant_session``: the apps read
    answers *apps*, and each other read answers no row."""

    def __init__(self, apps: list[Any]) -> None:
        self.apps = apps

    def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Any:
        rows = self.apps if "FROM apps" in str(stmt) else []
        return SimpleNamespace(fetchall=lambda: list(rows))


def _graph_with(monkeypatch: pytest.MonkeyPatch, apps: list[Any]) -> None:
    import acb_graph

    @contextlib.contextmanager
    def _session(_org: Any) -> Iterator[_GraphSession]:
        yield _GraphSession(apps)

    monkeypatch.setattr(acb_graph, "tenant_session", _session)


def test_app_workspace_for_refuses_an_empty_workspace_path(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An app row with `workspace_path = ''` never binds a session. Without
    the guard, the path is the working directory, which holds every folder
    below it, and the owner may write there."""
    from gateway.routes.workspace import _app_workspace_for

    monkeypatch.chdir(tmp_path)
    (tmp_path / "ben-app").mkdir()
    inside_cwd = (tmp_path / "ben-app" / "index.html").resolve()
    for blank in ("", "   "):
        _graph_with(monkeypatch, [SimpleNamespace(
            id="a1", owner_email="ana@x.test", workspace_path=blank)])
        for write in (False, True):
            assert _app_workspace_for(
                inside_cwd, "ana@x.test", "org-a", write=write) is False, (blank, write)
    # A real folder still binds, so the test is not empty.
    real = tmp_path / "real-app"
    real.mkdir()
    _graph_with(monkeypatch, [SimpleNamespace(
        id="a2", owner_email="ana@x.test", workspace_path=str(real))])
    assert _app_workspace_for((real / "index.html").resolve(), "ana@x.test", "org-a",
                              write=True) is True


def _current_row(manifest: dict[str, Any]) -> tuple[Any, ...]:
    now = datetime.now(UTC)
    return (str(uuid.uuid4()), "quotes-00000000", manifest["name"], manifest["purpose"],
            "ana@x.test", "private", "draft", json.dumps(manifest), None, now, now, None, None)


def test_update_manifest_refuses_a_new_manifest_id() -> None:
    """The slug holds the manifest id, so the id never changes. The store
    reads the row with a lock, refuses, and runs no UPDATE."""
    db = _FakeDb(_current_row(MANIFEST))
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.update_manifest(db, "ana@x.test", str(uuid.uuid4()),
                                   _manifest(id="other-id"), author=store.NO_HISTORY))
    assert str(exc.value) == store.ID_FIXED
    assert str(exc.value) == "The manifest id cannot change. Create a new package."
    assert exc.value.paths == ["$.id"]
    assert len(db.calls) == 1 and db.calls[0][0].endswith(" FOR UPDATE")
    # The same id updates.
    same = _FakeDb(_current_row(MANIFEST), _current_row(_manifest(name="Price quotes")))
    got = _run(store.update_manifest(same, "ana@x.test", str(uuid.uuid4()),
                                     _manifest(name="Price quotes"), author=store.NO_HISTORY))
    assert got is not None and got.name == "Price quotes"
    assert [c[0].split()[0] for c in same.calls] == ["SELECT", "UPDATE"]


_APPS_WRITE = re.compile(r"^\s*(?:INSERT\s+INTO|UPDATE)\s+apps\b", re.IGNORECASE)
_NAMES_PACKAGE = re.compile(r"(?<![A-Za-z0-9_])format(?![A-Za-z0-9_])|'manifest'", re.IGNORECASE)
#: A SET-list fragment that a caller joins into an UPDATE, as `sets` in
#: routes/apps/publish.py: `format = ...` at the start or after a comma.
_SETS_FORMAT = re.compile(r"(?:^|,)\s*format\s*=", re.IGNORECASE)


def _strings(tree: ast.AST) -> Iterator[str]:
    """Each string of a module. An f-string joins its text parts."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)


def package_writers(root: Path = _ROOT) -> set[str]:
    """Each module under apps/ and packages/ with a statement that writes a
    package: an INSERT or UPDATE of `apps` that names `format` or
    `'manifest'`, or a SET fragment of `format`."""
    found: set[str] = set()
    for top in ("apps", "packages"):
        for path in (root / top).rglob("*.py"):
            if ".venv" in path.parts or "__pycache__" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for s in _strings(tree):
                if (_APPS_WRITE.match(s) and _NAMES_PACKAGE.search(s)) or _SETS_FORMAT.search(s):
                    found.add(path.relative_to(root).as_posix())
                    break
    return found


def test_only_the_package_store_writes_a_package() -> None:
    """R7 for "only packages_store.py writes a package". The App Workshop
    writers name no `format`, so each of their rows is `code`. The migration
    and the tests are outside apps/ and packages/."""
    assert package_writers() == {"apps/services/gateway/gateway/studio/packages_store.py"}


def _detail_row(**patch: Any) -> SimpleNamespace:
    """An `apps` row with every field that `lifecycle._to_detail` reads."""
    fields: dict[str, Any] = {
        "id": str(uuid.uuid4()), "slug": "old-app", "name": "Old app", "icon": "",
        "description": "", "status": "draft", "visibility": "private",
        "live_version": None, "owner_email": "ana@x.test", "updated_at": None,
        "created_at": None, "is_template": False, "builder_session_id": None,
        "manifest": {"name": "From the row", "entry": "index.html"},
        "workspace_path": "",
    }
    fields.update(patch)
    return SimpleNamespace(**fields)


def test_a_read_of_a_row_with_no_folder_answers_from_the_stored_manifest(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix round 2. The detail of an app and the effective manifest of a run
    are READS. A row with an empty or no `workspace_path` answers from the
    stored manifest, never 409. The working directory holds an `app.json`,
    and no read takes it."""
    from acb_auth import UserContext, UserRole
    from gateway.routes.apps import lifecycle, runtime

    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.json").write_text(
        json.dumps({"name": "From the working directory"}), encoding="utf-8")
    ana = UserContext(email="ana@x.test", role=UserRole.EMPLOYEE)
    stored = {"name": "From the row", "entry": "index.html"}
    for blank in ("", "   ", None):
        row = _detail_row(workspace_path=blank)
        detail = lifecycle._to_detail(row, ana, [])
        assert detail.manifest == stored, blank
        assert detail.workspace_path is None, blank
        assert runtime._effective_manifest(row) == stored, blank
    # A row that has no `workspace_path` attribute at all, as a run's fake row.
    assert runtime._effective_manifest(SimpleNamespace(manifest=stored)) == stored
    # A real folder still reads its own app.json.
    real = tmp_path / "real-app"
    real.mkdir()
    (real / "app.json").write_text(json.dumps({"name": "From the folder"}), encoding="utf-8")
    row = _detail_row(workspace_path=str(real))
    assert lifecycle._to_detail(row, ana, []).manifest == {"name": "From the folder"}
    assert lifecycle._to_detail(row, ana, []).workspace_path == str(real)
    assert runtime._effective_manifest(row) == {"name": "From the folder"}


# ── h. Publish, versions and rollback (A4) ──────────────────────────────────

_CAT_MANIFEST_ACTION = {"id": "make_lead", "uses": "crm.create_lead", "set": {}}


def _pkg_row(manifest: dict[str, Any], live: int | None = None) -> tuple[Any, ...]:
    now = datetime.now(UTC)
    return (str(uuid.uuid4()), "quotes-00000000", manifest["name"], manifest["purpose"],
            "ana@x.test", "private", "draft", json.dumps(manifest), live, now, now, None, None)


def _ver_row(manifest: dict[str, Any], n: int = 1) -> tuple[Any, ...]:
    return (str(uuid.uuid4()), n, json.dumps(manifest), "sha", "notes", "ana@x.test",
            datetime.now(UTC), "auto")


def _verbs(db: _FakeDb) -> list[str]:
    return [" ".join(c[0].split()[:3]) for c in db.calls]


#: G8b: the read of the draft files that a publish with no explicit files
#: makes under the row lock. A draft with no files reads NULL in both.
_NO_DRAFT = (None, None)
_LOCK, _DRAFT, _PATHS = "SELECT id::text, slug,", "SELECT draft_files, draft_files_sha256", \
    "SELECT CASE WHEN"


def test_publish_writes_the_version_the_pointer_and_the_audit_in_order() -> None:
    doc = _manifest()
    # The newest draft revision (G17) holds the draft, so the version names it.
    # G17b: the revision holds no files ({} and its hash), as the draft.
    latest = (4, json.dumps(doc), studio_manifest.manifest_hash(doc), "{}",
              store.EMPTY_FILES_SHA)
    db = _FakeDb(_pkg_row(doc), _NO_DRAFT, latest, _ver_row(doc, 1))
    ver = _run(store.publish_version(db, "Ana@X.test", str(uuid.uuid4()), "First.", catalog={}))
    assert ver is not None and ver.version == 1
    assert _verbs(db) == [_LOCK, _DRAFT, "SELECT seq, manifest,", "INSERT INTO app_versions",
                          "UPDATE apps SET", "INSERT INTO app_audit"]
    assert db.calls[0][0].rstrip().endswith("FOR UPDATE")
    assert db.calls[1][0] == store._DRAFT_FILES_SQL
    encoded = store.check_manifest(doc)
    assert db.calls[3][1]["sha"] == hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    assert db.calls[3][1]["manifest"] == encoded
    assert db.calls[3][1]["m"] == "ana@x.test"
    assert db.calls[3][1]["rev"] == 4
    sql = db.calls[3][0]
    assert "bundle_html" in sql and "'', :sha" in sql and "'auto'" in sql
    # The pointer and the status move. The draft stays as it is.
    assert "manifest" not in db.calls[4][0].split("WHERE")[0]
    assert "live_version = :v" in db.calls[4][0] and "status = 'live'" in db.calls[4][0]
    assert json.loads(db.calls[5][1]["detail"])["version"] == 1
    assert json.loads(db.calls[5][1]["detail"])["draft_revision"] == 4
    assert db.calls[5][1]["kind"] == "publish"


def test_publish_refuses_an_action_the_catalog_does_not_serve() -> None:
    doc = _manifest(actions=[*MANIFEST["actions"], _CAT_MANIFEST_ACTION])
    assert studio_manifest.validate_manifest(doc) == []
    db = _FakeDb(_pkg_row(doc))
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.publish_version(db, "ana@x.test", str(uuid.uuid4()), "", catalog={}))
    assert any("catalog" in e.message for e in exc.value.errors)
    assert _verbs(db) == [_LOCK, _DRAFT]
    # With the action in the catalog, the same draft publishes.
    ok = _FakeDb(_pkg_row(doc), _NO_DRAFT, _ver_row(doc))
    assert _run(store.publish_version(
        ok, "ana@x.test", str(uuid.uuid4()), "", catalog={"crm.create_lead": "B"},
        name_revision=False)) is not None
    # Class X never publishes.
    nope = _FakeDb(_pkg_row(doc))
    with pytest.raises(store.PackageStoreError):
        _run(store.publish_version(
            nope, "ana@x.test", str(uuid.uuid4()), "", catalog={"crm.create_lead": "X"}))


def test_publish_refuses_a_draft_that_fails_a2_and_writes_nothing() -> None:
    bad = _manifest(views=[{"id": "list", "block": "table", "color": "#ff0000"}])
    db = _FakeDb(_pkg_row(bad))
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.publish_version(db, "ana@x.test", str(uuid.uuid4()), "", catalog={}))
    assert "$.views[0].color" in exc.value.paths
    assert _verbs(db) == [_LOCK, _DRAFT]


def test_publish_of_a_missing_package_answers_none_and_writes_nothing() -> None:
    db = _FakeDb()
    assert _run(store.publish_version(db, "ana@x.test", str(uuid.uuid4()), "", catalog={})) is None
    assert len(db.calls) == 1


@pytest.mark.parametrize("notes", [
    None, 5, "a\x00b", "x" * (store.MAX_NOTES_CHARS + 1), "ok " + chr(0xD800) + " notes",
    "token sk-ant-api03-" + "a" * 40])
def test_bad_release_notes_are_refused_before_the_db(notes: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.publish_version(db, "ana@x.test", str(uuid.uuid4()), notes, catalog={}))
    assert db.calls == []


def test_rollback_copies_the_old_manifest_into_a_new_version_and_the_draft() -> None:
    old = _manifest(name="Old name")
    cur = _manifest(name="New name")
    db = _FakeDb(_pkg_row(cur, live=2), _ver_row(old, 1), (None,), (None, None), _ver_row(old, 3))
    new = _run(store.rollback(db, "ana@x.test", str(uuid.uuid4()), 1, catalog={},
                              author=store.NO_HISTORY))
    assert new is not None and new.version == 3
    # CE-3c: the rollback reads the files of its target before any write,
    # on the path with no history too.
    assert _verbs(db) == [_LOCK, "SELECT v.app_id::text, v.version,", _PATHS,
                          "SELECT v.files, v.files_sha256",
                          "INSERT INTO app_versions", "UPDATE apps SET", "UPDATE apps SET",
                          "INSERT INTO app_audit"]
    encoded = store.check_manifest(old)
    assert db.calls[4][1]["manifest"] == encoded
    point = db.calls[5]
    assert point[1]["manifest"] == encoded and point[1]["name"] == "Old name"
    assert "manifest = CAST" in point[0] and "live_version = :v" in point[0]
    # G8b: the draft files follow the target, in SQL. No files clears both.
    assert db.calls[6] == (store._DRAFT_FILES_ROLLBACK_SQL,
                           {"m": "ana@x.test", "id": db.calls[0][1]["id"], "from_v": 1})
    audit = json.loads(db.calls[7][1]["detail"])
    assert (audit["to_version"], audit["new_version"], audit["from_version"]) == (1, 3, 2)
    assert audit["draft_overwritten"] is True and db.calls[7][1]["kind"] == "rollback"



def test_rollback_keeps_the_logo_stamp_of_the_draft() -> None:
    """STU-LOGO (PR 4187 review P2-1). The store holds only the logo of now, and no version keeps an
    old one. So the copy takes the stamp of the draft, in the new version and in the draft. Mutation:
    copy ``old.manifest`` as it is -> the stamp is gone -> red."""
    stamp = "0123456789ab"
    old = _manifest(name="Old name")
    cur = {**_manifest(name="New name"), "logo": stamp}
    db = _FakeDb(_pkg_row(cur, live=2), _ver_row(old, 1), (None,), (None, None), _ver_row(old, 3))
    new = _run(store.rollback(db, "ana@x.test", str(uuid.uuid4()), 1, catalog={},
                              author=store.NO_HISTORY))
    assert new is not None
    encoded = store.check_manifest({**old, "logo": stamp})
    assert db.calls[4][1]["manifest"] == encoded
    assert db.calls[5][1]["manifest"] == encoded and db.calls[5][1]["name"] == "Old name"

def test_rollback_refuses_the_live_version_and_a_missing_one() -> None:
    doc = _manifest()
    live = _FakeDb(_pkg_row(doc, live=2), _ver_row(doc, 2))
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.rollback(live, "ana@x.test", str(uuid.uuid4()), 2, catalog={}, author=store.NO_HISTORY))
    assert str(exc.value) == store.ROLLBACK_LIVE
    assert len(live.calls) == 2
    missing = _FakeDb(_pkg_row(doc, live=2))
    assert _run(store.rollback(missing, "ana@x.test", str(uuid.uuid4()), 9, catalog={}, author=store.NO_HISTORY)) is None
    assert len(missing.calls) == 2
    none = _FakeDb()
    assert _run(store.rollback(none, "ana@x.test", str(uuid.uuid4()), 1, catalog={}, author=store.NO_HISTORY)) is None
    assert len(none.calls) == 1


@pytest.mark.parametrize("version", [0, -1, True, "1", None, 1.5, 2**31, 2**63])
def test_rollback_refuses_a_bad_version_number_before_the_db(version: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.rollback(db, "ana@x.test", str(uuid.uuid4()), version, catalog={}, author=store.NO_HISTORY))
    assert db.calls == []


@pytest.mark.parametrize("name", [
    "_VERSION_LIST_SQL", "_VERSION_GET_SQL", "_PUBLISH_POINT_SQL", "_ROLLBACK_POINT_SQL",
    "_LIVE_FILES_SQL"])
def test_each_version_statement_filters_on_org_format_and_member(name: str) -> None:
    sql = getattr(store, name)
    assert "current_setting('app.tenant_id', true)" in sql
    assert "format = 'manifest'" in sql and "owner_email = :m" in sql


def test_the_version_insert_and_the_audit_name_no_org_and_publish_locks_the_row() -> None:
    for sql in (store._VERSION_INSERT_SQL, store._AUDIT_SQL):
        assert "organization_id" not in sql
    assert "for_update=True" in inspect.getsource(store.publish_version)
    assert "for_update=True" in inspect.getsource(store.rollback)


def test_a_version_row_is_never_updated_or_deleted_and_no_review_is_proposed() -> None:
    """A4 appends to `app_versions`. The review step of the App Workshop
    (`app.publish_review`) never runs for a package, and `record_app_audit`
    (it opens its own session) is not used. The store imports no route.

    One exception, which the owner decided on 2026-11-07 (task 2174, J2):
    `_REVIEW_MOVE_SQL` is the ONE UPDATE of `app_versions`. It sets
    `review_status` and no other column, and it names the bound org and the
    expected state. A second UPDATE, or a wider SET, fails here."""
    source = (_ROOT / "apps" / "services" / "gateway" / "gateway" / "studio"
              / "packages_store.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    scopes = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, scopes) and n.body and isinstance(n.body[0], ast.Expr)
                  and isinstance(n.body[0].value, ast.Constant)}
    code = [n for n in ast.walk(tree) if id(n) not in docstrings]
    literals = [n.value for n in code if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    names = {n.id for n in code if isinstance(n, ast.Name)} | {
        n.attr for n in code if isinstance(n, ast.Attribute)}
    joined = "\n".join(literals)
    assert not re.search(r"DELETE\s+FROM\s+app_versions", joined, re.I)
    updates = [s for s in literals if re.search(r"UPDATE\s+app_versions", s, re.I)]
    assert len(updates) == 1 and store._REVIEW_MOVE_SQL.startswith(updates[0]), updates
    move = store._REVIEW_MOVE_SQL
    assert len(re.findall(r"\bUPDATE\b", move, re.I)) == 1
    [set_clause] = re.findall(r"\bSET\s+(.*?)\s+WHERE\b", move, re.I | re.S)
    assert set_clause == "review_status = :to", set_clause
    assert f"WHERE organization_id = {store._BOUND_ORG} AND " in move
    assert "AND review_status = :expected" in move and "version = :v" in move
    users = sorted(fn.name for fn in ast.walk(tree)
                   if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef)
                   and any(isinstance(n, ast.Name) and n.id == "_REVIEW_MOVE_SQL"
                           for n in ast.walk(fn)))
    assert users == ["_move_review"]
    assert "publish_review" not in joined and "propose" not in names
    assert "record_app_audit" not in names
    modules = {n.module or "" for n in code if isinstance(n, ast.ImportFrom)}
    assert not any(m.startswith("gateway.routes") for m in modules)


def test_the_a4_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_studio_packages_versions_r8.py" in r8_lists.must_run()


def test_publish_and_rollback_run_check_manifest_on_the_stored_manifest(
        monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    real = store.check_manifest

    def spy(doc: object, **kw: Any) -> str:
        seen.append(str(doc.get("name") if isinstance(doc, dict) else doc))
        return real(doc, **kw)

    monkeypatch.setattr(studio_checks, "check_manifest", spy)
    doc = _manifest(name="Stored")
    _run(store.publish_version(
        _FakeDb(_pkg_row(doc), _NO_DRAFT, _ver_row(doc)), "ana@x.test", str(uuid.uuid4()), "",
        catalog={}, name_revision=False))
    assert seen == ["Stored"]
    old = _manifest(name="Older")
    _run(store.rollback(
        _FakeDb(_pkg_row(doc, live=2), _ver_row(old, 1), (None,), (None, None), _ver_row(old, 3)),
        "ana@x.test", str(uuid.uuid4()), 1, catalog={}, author=store.NO_HISTORY))
    assert seen == ["Stored", "Older"]


def test_a_refusal_of_notes_or_version_echoes_no_value() -> None:
    sur = "ok " + chr(0xD800) + " notes"
    secret = "sk-ant-api03-" + "a" * 40
    for call in (
        lambda db: store.publish_version(db, "ana@x.test", str(uuid.uuid4()), sur, catalog={}),
        lambda db: store.publish_version(db, "ana@x.test", str(uuid.uuid4()), secret, catalog={}),
        lambda db: store.rollback(db, "ana@x.test", str(uuid.uuid4()), 2**31, catalog={}, author=store.NO_HISTORY),
        lambda db: store.get_version(db, "ana@x.test", str(uuid.uuid4()), 2**31),
    ):
        db = _FakeDb()
        with pytest.raises(store.PackageStoreError) as exc:
            _run(call(db))
        shown = str(exc.value) + " ".join(e.message for e in exc.value.errors)
        assert "sk-ant" not in shown and "2147483648" not in shown and "notes" not in shown.replace(
            "release notes", "")
        assert db.calls == []


def test_a_missing_catalog_is_refused_before_any_statement() -> None:
    for call in (
        lambda db: store.publish_version(
            db, "ana@x.test", str(uuid.uuid4()), "", catalog=None),  # type: ignore[arg-type]
        lambda db: store.rollback(
            db, "ana@x.test", str(uuid.uuid4()), 1, catalog=None, author=store.NO_HISTORY),  # type: ignore[arg-type]
    ):
        db = _FakeDb()
        with pytest.raises(store.PackageStoreError):
            _run(call(db))
        assert db.calls == []


def test_a_rollback_to_a_version_the_catalog_no_longer_serves_writes_nothing() -> None:
    old = _manifest(actions=[*MANIFEST["actions"], _CAT_MANIFEST_ACTION])
    db = _FakeDb(_pkg_row(_manifest(), live=2), _ver_row(old, 1))
    with pytest.raises(store.PackageStoreError):
        _run(store.rollback(db, "ana@x.test", str(uuid.uuid4()), 1, catalog={}, author=store.NO_HISTORY))
    assert _verbs(db) == ["SELECT id::text, slug,", "SELECT v.app_id::text, v.version,"]


# ── i. The files of a tool version (SBX-5a) ─────────────────────────────────

_TOOL_FILES = {"tool.json": '{"name": "count"}', "main.py": "print('é')\n"}


def test_publish_writes_the_files() -> None:
    """SBX-5a done when 6 (``agent_sandbox.md`` §12.6). ``publish_version``
    writes ``files`` and ``files_sha256``, and the SQL names both. The store
    computes the hash of the canonical JSON (sorted keys, no whitespace). A
    publish with no files binds NULL to both. A rollback copies both from
    the old version in its INSERT."""
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), _ver_row(doc, 1))
    ver = _run(store.publish_version(
        db, "ana@x.test", str(uuid.uuid4()), "", catalog={}, files=_TOOL_FILES,
        name_revision=False))
    assert ver is not None
    sql, params = db.calls[1]
    assert sql.startswith("INSERT INTO app_versions")
    columns = sql.split("(", 1)[1].split(")", 1)[0]
    assert [c.strip() for c in columns.split(",")][-3:] == [
        "files", "files_sha256", "draft_revision"]
    assert "CAST(:files AS jsonb), :files_sha, CAST(:rev AS integer)" in sql
    assert json.loads(params["files"]) == _TOOL_FILES
    canon = json.dumps(_TOOL_FILES, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert canon == store.files_text(_TOOL_FILES)
    assert params["files_sha"] == hashlib.sha256(canon.encode("utf-8")).hexdigest()
    # The key order of the caller does not change the hash.
    flipped = dict(reversed(list(_TOOL_FILES.items())))
    assert store.check_files(flipped)[1] == params["files_sha"]
    # No files: both NULL, the same statement.
    bare = _FakeDb(_pkg_row(doc), _NO_DRAFT, _ver_row(doc, 1))
    _run(store.publish_version(bare, "ana@x.test", str(uuid.uuid4()), "", catalog={},
                               name_revision=False))
    assert bare.calls[2][0] == sql
    assert (bare.calls[2][1]["files"], bare.calls[2][1]["files_sha"]) == (None, None)
    # The rollback copies both columns of :from_v, and binds no files of its own.
    old = _manifest(name="Old name")
    back = _FakeDb(_pkg_row(doc, live=2), _ver_row(old, 1), (None,), (None, None), _ver_row(old, 3))
    _run(store.rollback(back, "ana@x.test", str(uuid.uuid4()), 1, catalog={},
                        author=store.NO_HISTORY))
    copy_sql, copy_params = back.calls[4]
    assert copy_sql == store._VERSION_COPY_SQL and copy_params["from_v"] == 1
    assert "files" not in copy_params and "files_sha" not in copy_params
    assert "SELECT s.files FROM app_versions s" in copy_sql
    assert "SELECT s.files_sha256 FROM app_versions s" in copy_sql
    assert copy_sql.count("s.version = :from_v") == 2
    assert "organization_id" not in copy_sql


@pytest.mark.parametrize("files", [
    ["main.py"], "main.py", {"": "x"}, {"main.py": 5}, {"main.py": {"a": 1}}, {5: "x"},
    {"main.py": "a\x00b"}, {"ma\x00in.py": "x"}, {"main.py": "ok " + chr(0xD800)},
    {"main.py": "x" * store.MAX_FILES_BYTES}])
def test_bad_files_are_refused_before_the_db(files: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # The size is of the check here. ``test_studio_child.py`` holds the child (STU-ISO-1).
    monkeypatch.setattr(studio_child, "CHILD_AT", 1 << 40)
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.publish_version(
            db, "ana@x.test", str(uuid.uuid4()), "", catalog={}, files=files))
    assert db.calls == []
    assert exc.value.paths == ["$.files"]
    # A refusal names no content of a file.
    assert "xxxx" not in str(exc.value) + " ".join(e.message for e in exc.value.errors)


def test_the_files_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_app_versions_files_r8.py" in r8_lists.must_run()


# ── j. A stored tool and its version rows (SBX-5b1) ─────────────────────────


def test_a_plain_publish_of_a_stored_tool_refuses() -> None:
    """SBX-5b done-when 21 (``agent_sandbox.md`` §12.6 decision 12). When the
    live version holds files, a publish with no files raises
    ``ToolPublishRefused`` under the row lock, and no INSERT runs. The read
    of the live version filters on the bound org, the format and the member.
    A live version with no files, and a publish WITH files, go on. The route
    answers 409 ``sandbox_tool_publish_refused``. Mutation: drop the check,
    or run it only when files are given -> red."""
    from fastapi import HTTPException
    from gateway.routes.studio import packages as routes

    doc = _manifest()
    pid = str(uuid.uuid4())
    db = _FakeDb(_pkg_row(doc, live=2), _NO_DRAFT, (list(_TOOL_FILES),))
    with pytest.raises(store.ToolPublishRefused) as exc:
        _run(store.publish_version(db, "Ana@X.test", pid, "Edit.", catalog={}))
    assert str(exc.value) == store.TOOL_PUBLISH_REFUSED_TEXT
    assert _verbs(db) == [_LOCK, _DRAFT, _PATHS]
    assert db.calls[0][0].rstrip().endswith("FOR UPDATE"), "the check runs under the lock"
    sql, params = db.calls[2]
    assert sql == store._VERSION_FILE_PATHS_SQL
    assert params == {"m": "ana@x.test", "id": pid, "v": 2}
    assert f"a.organization_id = {store._BOUND_ORG}" in sql
    assert f"v.organization_id = {store._BOUND_ORG}" in sql
    assert "a.format = 'manifest'" in sql and "a.owner_email = :m" in sql
    assert not any(c[0].startswith(("INSERT", "UPDATE")) for c in db.calls)

    # A live version with no files: the publish goes on.
    plain = _FakeDb(_pkg_row(doc, live=2), _NO_DRAFT, (None,), _ver_row(doc, 3))
    ver = _run(store.publish_version(plain, "ana@x.test", pid, "", catalog={},
                                     name_revision=False))
    assert ver is not None and ver.version == 3
    assert _verbs(plain)[:4] == [_LOCK, _DRAFT, _PATHS, "INSERT INTO app_versions"]
    # G8b decision 3: a live version of TS files is not a tool version, so a
    # manifest-only publish goes on and stores NULL files.
    screen = _FakeDb(_pkg_row(doc, live=2), _NO_DRAFT, (["screens/App.tsx"],), _ver_row(doc, 3))
    assert _run(store.publish_version(screen, "ana@x.test", pid, "", catalog={},
                                      name_revision=False)) is not None
    assert (screen.calls[3][1]["files"], screen.calls[3][1]["files_sha"]) == (None, None)

    # A publish with files (the build) does not read the live files.
    built = _FakeDb(_pkg_row(doc, live=2), _ver_row(doc, 3))
    assert _run(store.publish_version(
        built, "ana@x.test", pid, "", catalog={}, files=_TOOL_FILES,
        name_revision=False)) is not None
    assert _PATHS not in _verbs(built) and _DRAFT not in _verbs(built)

    # The route maps the refusal to 409 with its code, and the session rolls back.
    with pytest.raises(HTTPException) as answer, routes._store_errors():
        raise store.ToolPublishRefused(store.TOOL_PUBLISH_REFUSED_TEXT)
    assert answer.value.status_code == 409
    assert answer.value.detail == {"code": "sandbox_tool_publish_refused",
                                   "message": store.TOOL_PUBLISH_REFUSED_TEXT}
    assert routes.SANDBOX_TOOL_PUBLISH_REFUSED == "sandbox_tool_publish_refused"


def _table(name: str) -> str:
    """*name* as SQL can write it: bare or quoted, with or without the schema
    ``public`` (quoted or bare). A longer name, such as ``apps_store``, does
    not match (SBX-5b3, the hardened G7 fence)."""
    return rf'(?:"?public"?\s*\.\s*)?"?{name}"?(?![\w$])'


_DROP_ROWS = r"\b(?:DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?)\s+(?:ONLY\s+)?"
_DELETE_VERSIONS = re.compile(_DROP_ROWS + _table("app_versions"), re.I)
#: A TRUNCATE of ``apps`` with CASCADE takes the versions too, so it counts.
_DELETE_APPS = re.compile(_DROP_ROWS + _table("apps"), re.I)
#: The ``.sql`` files under ``infra/postgres`` that may hold such a
#: statement. No file holds one today. A new file that deletes a version
#: row, or the rows of ``apps``, fails the fence. Add a file here only with
#: a review of decision 13 of ``agent_sandbox.md`` §12.6.
_SQL_ALLOWED: frozenset[str] = frozenset()


def _sql_sites(pattern: re.Pattern[str]) -> dict[str, int]:
    """Each Python file of apps/ and packages/ with a string constant that
    matches *pattern*, and the count of such constants."""
    found: dict[str, int] = {}
    for top in ("apps", "packages"):
        for path in (_ROOT / top).rglob("*.py"):
            parts = set(path.relative_to(_ROOT).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if not pattern.search(source):
                continue
            hits = sum(1 for node in ast.walk(ast.parse(source))
                       if isinstance(node, ast.Constant) and isinstance(node.value, str)
                       and pattern.search(node.value))
            if hits:
                found[path.relative_to(_ROOT).as_posix()] = hits
    return found


def _sql_file_sites(pattern: re.Pattern[str]) -> dict[str, int]:
    """Each ``.sql`` file under ``infra/postgres`` (the migrations and the
    generated files) with a statement that matches *pattern*, outside a
    ``--`` comment, and the count of such statements."""
    found: dict[str, int] = {}
    for path in sorted((_ROOT / "infra" / "postgres").rglob("*.sql")):
        body = re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8", errors="replace"))
        hits = len(pattern.findall(body))
        if hits:
            found[path.relative_to(_ROOT).as_posix()] = hits
    return found


@pytest.mark.parametrize("sql", [
    'DELETE FROM "app_versions" WHERE true', "delete from public.app_versions",
    'DELETE FROM "public"."app_versions"', 'TRUNCATE TABLE ONLY public."app_versions"',
    "TRUNCATE app_versions",
])
def test_the_g7_fence_sees_each_form_of_the_name(sql: str) -> None:
    """The hardened G7 fence (SBX-5b3): a quoted name and the schema
    ``public`` match, and a longer name does not. Mutation: drop the quote
    or the schema from ``_table`` -> red."""
    assert _DELETE_VERSIONS.search(sql)
    apps = sql.replace("app_versions", "apps")
    assert _DELETE_APPS.search(apps)
    assert not _DELETE_VERSIONS.search(sql.replace("app_versions", "app_versions_old"))
    assert not _DELETE_APPS.search(apps.replace("apps", "apps_store"))


def test_no_code_deletes_a_version_row() -> None:
    """SBX-5b done-when 22 (``agent_sandbox.md`` §12.6 decision 13, the gap
    G7). No code deletes or truncates an ``app_versions`` row. The one way a
    version row goes is the cascade of ``DELETE FROM apps``, which only the
    store and the App Workshop lifecycle hold. ``create_package`` takes the
    package id from ``_new_id()`` only, so a deleted package id, and its
    versions with other files, never come back.

    Mutation: add a ``DELETE FROM app_versions`` string to any module, a
    third ``DELETE FROM apps`` site, or a ``create_package`` that takes an id
    from the manifest -> red. SBX-5b3 hardens it: a quoted name,
    ``public.apps`` and a ``TRUNCATE`` count, and a ``.sql`` file under
    ``infra/postgres`` that deletes either is red too."""
    assert _sql_sites(_DELETE_VERSIONS) == {}
    assert set(_sql_sites(_DELETE_APPS)) == {
        "apps/services/gateway/gateway/studio/packages_store.py",
        "apps/services/gateway/gateway/routes/apps/lifecycle.py"}
    # SBX-5b3: the SQL files too, the migrations of a later slice included.
    for pattern in (_DELETE_VERSIONS, _DELETE_APPS):
        assert set(_sql_file_sites(pattern)) <= _SQL_ALLOWED, _sql_file_sites(pattern)
    ddl = (_ROOT / "infra" / "postgres" / "114_custom_apps.sql").read_text(encoding="utf-8")
    versions = ddl.split("CREATE TABLE IF NOT EXISTS app_versions", 1)[1].split(");", 1)[0]
    assert "app_id UUID NOT NULL REFERENCES apps(id) ON DELETE CASCADE" in versions

    # create_package: the id is `str(new_id)`, and `new_id` is `_new_id()` only.
    fn = next(n for n in ast.walk(ast.parse(inspect.getsource(store)))
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "create_package")
    assigned = [n for n in ast.walk(fn) if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "new_id" for t in n.targets)]
    assert [ast.unparse(n.value) for n in assigned] == ["_new_id()"]
    ids = [ast.unparse(v) for d in ast.walk(fn) if isinstance(d, ast.Dict)
           for k, v in zip(d.keys, d.values, strict=True)
           if isinstance(k, ast.Constant) and k.value == "id"]
    assert ids == ["str(new_id)"], ids
    assert not any(isinstance(n, ast.DictComp) for n in ast.walk(fn))
    [new_id] = [n for n in ast.walk(ast.parse(inspect.getsource(store)))
                if isinstance(n, ast.FunctionDef) and n.name == "_new_id"]
    assert ast.unparse(new_id.body[-1]) == "return uuid.uuid4()"
    users = sorted(n.name for n in ast.walk(ast.parse(inspect.getsource(store)))
                   if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)
                   and any(isinstance(x, ast.Name) and x.id == "_CREATE_SQL"
                           for x in ast.walk(n)))
    assert users == ["create_package"]


#: The number of positional parameters of ``publish_version`` before its
#: keyword-only ones (``db, member, package_id, notes``).
_PUBLISH_POSITIONAL = 4

#: An SQL statement that writes ``files`` or ``files_sha256`` of
#: ``app_versions``: an INSERT or an UPDATE of the table that names a column.
_WRITES_FILES = re.compile(
    r"(?is)\b(?:insert\s+into|update)\s+(?:\"?public\"?\s*\.\s*)?\"?app_versions\"?\b"
    r"[^;]*?\bfiles(?:_sha256)?\b")

#: The named SQL of ``packages_store`` that may write those columns. The
#: shared column list, the INSERT of ``_append_version`` (only
#: ``publish_version`` and ``rollback`` call it, see the scan of the calls),
#: and the copy of a rollback.
_FILES_SQL_ALLOWED = {
    ("apps/services/gateway/gateway/studio/packages_store.py", "_VERSION_INSERT_COLUMNS"),
    ("apps/services/gateway/gateway/studio/packages_store.py", "_VERSION_INSERT_SQL"),
    ("apps/services/gateway/gateway/studio/packages_store.py", "_VERSION_COPY_SQL"),
}


def _calls_with_files(tree: ast.AST) -> list[tuple[str, str]]:
    """Each call of ``publish_version`` or ``_append_version`` that passes
    ``files``, as (enclosing function, callee). A ``files=`` keyword counts
    when its value is not ``None``. A positional argument after the fourth
    of ``publish_version`` counts too, and so does a ``*args`` or a
    ``**kwargs``, because either one can carry ``files``."""
    found: list[tuple[str, str]] = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
            continue
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            callee = node.func.attr if isinstance(node.func, ast.Attribute) else (
                node.func.id if isinstance(node.func, ast.Name) else "")
            if callee not in ("publish_version", "_append_version"):
                continue
            hit = any(kw.arg is None or (kw.arg == "files" and not (
                isinstance(kw.value, ast.Constant) and kw.value.value is None))
                for kw in node.keywords)
            hit = hit or any(isinstance(a, ast.Starred) for a in node.args)
            if callee == "publish_version" and len(node.args) > _PUBLISH_POSITIONAL:
                hit = True
            if hit:
                found.append((fn.name, callee))
    return found


def _sql_text(node: ast.AST, known: dict[str, str]) -> str | None:
    """The text of a string expression: a constant, an f-string (its
    constant parts), a sum of such parts, or a name of the same module."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value for v in node.values
                       if isinstance(v, ast.Constant) and isinstance(v.value, str))
    if isinstance(node, ast.Name):
        return known.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _sql_text(node.left, known), _sql_text(node.right, known)
        if left is not None or right is not None:
            return (left or "") + (right or "")
    return None


def _files_sql_sites(root: Path = _ROOT) -> set[tuple[str, str]]:
    """Each SQL text in apps/ and packages/ that writes ``files`` or
    ``files_sha256`` of ``app_versions``, as (file, name). A named string
    gives its name, and a bare alias of a name adds nothing. Any other
    string gives ``<inline>``."""
    found: set[tuple[str, str]] = set()
    for top in ("apps", "packages"):
        for path in (root / top).rglob("*.py"):
            parts = set(path.relative_to(root).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "app_versions" not in source:
                continue
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(source)
            known: dict[str, str] = {}
            named: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                        and isinstance(node.targets[0], ast.Name):
                    text = _sql_text(node.value, known)
                    if text is None:
                        continue
                    name = node.targets[0].id
                    known[name] = text
                    named.update(id(n) for n in ast.walk(node.value))
                    # A bare alias (``sql = _VERSION_COPY_SQL``) adds no new
                    # SQL: the scan counts the name that it copies.
                    if not isinstance(node.value, ast.Name) and _WRITES_FILES.search(text):
                        found.add((rel, name))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and id(node) not in named and _WRITES_FILES.search(node.value)):
                    found.add((rel, "<inline>"))
    return found


def test_only_persist_tool_writes_files() -> None:
    """SBX-5c1 done-when 39 (``agent_sandbox.md`` §12.6 decisions 3 and 18).
    Only ``packages_store.persist_tool`` passes ``files`` to
    ``publish_version``, and only ``publish_version`` passes them on to the
    INSERT. In ``user_tool_build.py``, only ``_persist`` calls
    ``persist_tool``, and no path of ``run_tool`` reaches ``_persist``.

    SBX-12a done-when 14 (§12.12 decision 7) amends it. ``persist_repair``
    passes ``files`` to ``_append_version`` too. In ``user_tool_build.py``,
    only ``_repair_persist`` calls ``persist_repair``, and only ``_repair``
    calls ``_repair_persist``. So a run of a stored tool stores a version
    only through the one repair of :func:`_repair`, after its card.

    SBX-12c done-when 10 (task 4889) amends it again. ``persist_member_repair``
    passes ``files`` to ``_append_version`` too. Its one caller is
    ``_repair_persist``
    (``test_only_repair_persist_calls_the_member_store``).

    Fix round (review P3): a positional ``files``, a ``*args`` or a
    ``**kwargs`` counts, and so does raw SQL that writes ``files`` or
    ``files_sha256`` of ``app_versions``. Only the named statements of the
    store may (``_FILES_SQL_ALLOWED``, the rollback copy included).

    Mutation: call ``publish_version(files=...)`` or
    ``publish_version(db, m, pid, notes, files)`` from another module, write
    the columns in raw SQL, or call ``_persist`` from the run path -> red."""
    sites: dict[str, list[tuple[str, str]]] = {}
    for top in ("apps", "packages"):
        for path in (_ROOT / top).rglob("*.py"):
            parts = set(path.relative_to(_ROOT).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "publish_version" not in source and "_append_version" not in source:
                continue
            found = _calls_with_files(ast.parse(source))
            if found:
                sites[path.relative_to(_ROOT).as_posix()] = sorted(set(found))
    assert sites == {"apps/services/gateway/gateway/studio/packages_store.py": [
        ("persist_member_repair", "_append_version"), ("persist_repair", "_append_version"),
        ("persist_tool", "publish_version"), ("publish_version", "_append_version")]}, sites
    # ``files`` of publish_version is keyword-only, so a fifth positional
    # argument is never ``files`` today. The scan counts one anyway.
    params = list(inspect.signature(store.publish_version).parameters.values())
    assert params[_PUBLISH_POSITIONAL - 1].name == "notes"
    assert all(p.kind is p.KEYWORD_ONLY for p in params[_PUBLISH_POSITIONAL:])
    # Raw SQL: only the named statements of the store write the columns.
    assert _files_sql_sites() == _FILES_SQL_ALLOWED, _files_sql_sites()

    build = _ROOT / "packages" / "acb_skills" / "acb_skills" / "user_tool_build.py"
    tree = ast.parse(build.read_text(encoding="utf-8"))
    uses: dict[str, set[str]] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
            names = uses.setdefault(fn.name, set())
            for node in ast.walk(fn):
                if isinstance(node, ast.Name):
                    names.add(node.id)
                elif isinstance(node, ast.Attribute):
                    names.add(node.attr)
    assert sorted(n for n, used in uses.items() if "persist_tool" in used) == ["_persist"]
    # SBX-12a: the one writer of a repair version, and its one caller.
    assert sorted(n for n, used in uses.items() if "persist_repair" in used) == [
        "_repair_persist"]
    assert sorted(n for n, used in uses.items() if "_repair_persist" in used) == ["_repair"]
    reached, todo = set(), ["run_tool"]
    while todo:
        name = todo.pop()
        if name in reached:
            continue
        reached.add(name)
        todo.extend(n for n in uses.get(name, ()) if n in uses)
    assert {"start_run", "stored_run", "_run_step", "_watch"} <= reached, reached
    assert "_persist" not in reached and "persist_tool" not in reached


def test_only_repair_persist_calls_the_member_store() -> None:
    """SBX-12c done-when 10 (``agent_sandbox.md`` §12.12, task 4889).
    ``persist_member_repair`` is the one function that lets a member who is
    not the owner write a version into the package of the owner, and it
    pins that version to the member. Only ``_repair_persist`` of
    ``user_tool_build.py`` calls it, and only ``_repair`` calls that. No other
    module of apps/ or packages/ names it.

    Inside the store it never runs the statement that moves the live
    version, and it never calls the publish, the rollback or the repair of
    the owner. So ``apps.live_version`` of the owner cannot move through it.

    Mutation: call ``persist_member_repair`` from another function or module,
    or name ``_PUBLISH_POINT_SQL`` or ``publish_version`` in its body -> red."""
    users: dict[str, set[str]] = {}
    for top in ("apps", "packages"):
        for path in (_ROOT / top).rglob("*.py"):
            parts = set(path.relative_to(_ROOT).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "persist_member_repair" not in source:
                continue
            rel = path.relative_to(_ROOT).as_posix()
            for fn in ast.walk(ast.parse(source)):
                if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
                    for node in ast.walk(fn):
                        seen = (node.id if isinstance(node, ast.Name) else
                                node.attr if isinstance(node, ast.Attribute) else "")
                        if seen == "persist_member_repair":
                            users.setdefault(rel, set()).add(fn.name)
    build = "packages/acb_skills/acb_skills/user_tool_build.py"
    assert users == {build: {"_repair_persist"}}, users
    tree = ast.parse((_ROOT / build).read_text(encoding="utf-8"))
    callers: set[str] = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
            for node in ast.walk(fn):
                seen = (node.id if isinstance(node, ast.Name) else
                        node.attr if isinstance(node, ast.Attribute) else "")
                if seen == "_repair_persist":
                    callers.add(fn.name)
    assert callers == {"_repair"}, callers
    store_tree = ast.parse((_ROOT / _STORE_PATH).read_text(encoding="utf-8"))
    (member_fn,) = [n for n in ast.walk(store_tree)
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "persist_member_repair"]
    used = {node.id if isinstance(node, ast.Name) else node.attr
            for node in ast.walk(member_fn) if isinstance(node, ast.Name | ast.Attribute)}
    assert not used & {"_PUBLISH_POINT_SQL", "_ROLLBACK_POINT_SQL", "publish_version",
                       "rollback", "persist_repair", "persist_tool", "_REPAIR_BASE_SQL"}, used
    assert {"_MEMBER_REPAIR_BASE_SQL", "_append_version", "install_at_scope"} <= used


def test_only_the_pin_route_calls_remove_member_pin() -> None:
    """SBX-12d (``agent_sandbox.md`` §12.12, task 6010). ``remove_member_pin``
    deletes an install row of a member who is not the owner. Only the handler
    ``remove_my_pin`` of ``routes/studio/packages.py`` calls it. No other
    function of apps/ or packages/ names it, and the store function itself
    never calls the publish, the repair or the persist of a version.

    Mutation: call ``remove_member_pin`` from another function or module,
    or name ``persist_member_repair`` in its body -> red."""
    users: dict[str, set[str]] = {}
    for top in ("apps", "packages"):
        for path in (_ROOT / top).rglob("*.py"):
            parts = set(path.relative_to(_ROOT).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "remove_member_pin" not in source:
                continue
            rel = path.relative_to(_ROOT).as_posix()
            for fn in ast.walk(ast.parse(source)):
                if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
                    for node in ast.walk(fn):
                        seen = (node.id if isinstance(node, ast.Name) else
                                node.attr if isinstance(node, ast.Attribute) else "")
                        if seen == "remove_member_pin" and fn.name != "remove_member_pin":
                            users.setdefault(rel, set()).add(fn.name)
    route = "apps/services/gateway/gateway/routes/studio/packages.py"
    assert users == {route: {"remove_my_pin"}}, users
    store_tree = ast.parse((_ROOT / _STORE_PATH).read_text(encoding="utf-8"))
    (fn,) = [n for n in ast.walk(store_tree)
             if isinstance(n, ast.AsyncFunctionDef) and n.name == "remove_member_pin"]
    used = {node.id if isinstance(node, ast.Name) else node.attr
            for node in ast.walk(fn) if isinstance(node, ast.Name | ast.Attribute)}
    assert not used & {"persist_member_repair", "persist_repair", "publish_version",
                       "rollback", "_append_version", "_PUBLISH_POINT_SQL"}, used
    assert {"_MEMBER_PIN_LOCK_SQL", "install_at_scope", "remove_install", "_audit"} <= used
    # The lock order: the ``apps`` row first, then the org lock of the install
    # store (a publish, a pause and a delete take the same order).
    body = ast.get_source_segment((_ROOT / _STORE_PATH).read_text(encoding="utf-8"), fn) or ""
    order = [body.index(n) for n in ("text(_MEMBER_PIN_LOCK_SQL)", "install_store.install_at_scope(",
                                      "install_store.remove_install(", "await _audit(")]
    assert order == sorted(order), order


_STORE_PATH = "apps/services/gateway/gateway/studio/packages_store.py"
#: The statements of the store that write ``files`` and ``files_sha256``,
#: and the one function that may use each one.
_FILES_SQL_USERS = {"_VERSION_INSERT_SQL": {"_append_version"},
                    "_VERSION_COPY_SQL": {"_append_version"}}
#: The callers of ``_append_version``, and the callers that pass ``copy_from``.
_APPEND_CALLERS = {"persist_member_repair", "persist_repair", "publish_version", "rollback"}
_COPY_FROM_CALLERS = {"rollback"}


def _loose_references(tree: ast.AST) -> list[str]:
    """Each reference to ``_append_version`` that is not the callee of a
    call (a ``functools.partial``, an alias, a callback), each reference to
    a statement of ``_FILES_SQL_USERS`` at module level that is not its own
    definition (a module-level alias), and each import of one of them."""
    parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom | ast.Import):
            names = {a.name.split(".")[-1] for a in node.names}
            if names & {*_FILES_SQL_USERS, "_append_version"}:
                found.append(f"import of {sorted(names)}")
            continue
        seen = (node.id if isinstance(node, ast.Name) else
                node.attr if isinstance(node, ast.Attribute) else "")
        if seen == "_append_version":
            up = parent.get(node)
            if not (isinstance(up, ast.Call) and up.func is node):
                found.append("a reference to _append_version that is not a call")
        elif seen in _FILES_SQL_USERS and getattr(node, "ctx", None) is not None:
            if isinstance(node.ctx, ast.Store):
                continue
            up = node
            while up in parent and not isinstance(
                    up, ast.FunctionDef | ast.AsyncFunctionDef):
                up = parent[up]
            if not isinstance(up, ast.FunctionDef | ast.AsyncFunctionDef):
                found.append(f"a module-level use of {seen}")
    return found


def test_only_the_named_callers_reach_the_files_sql() -> None:
    """SBX-5c2b (P3 of the review of SBX-5c1, §12.6 decision 9, done-when 39).
    ``_FILES_SQL_ALLOWED`` lets the named statements of the store write
    ``files``. That check matches the SQL by name, so it does not see who
    uses a name. This test scans the callers of the allowed names, in
    apps/ and packages/:

    1. No module but the store names a statement of ``_FILES_SQL_USERS``,
       and inside the store only ``_append_version`` uses each of them.
    2. Only ``publish_version``, ``rollback``, ``persist_repair`` and
       ``persist_member_repair`` call ``_append_version``, and none of them
       passes ``*args`` or ``**kwargs``.
    3. Only ``rollback`` passes ``copy_from``, the copy of the files of an
       older version. No other call, from any module, passes it.

    4. No reference to ``_append_version`` is anything but the callee of a
       call, no module-level code uses a statement of ``_FILES_SQL_USERS``,
       and no import names one of them (``_loose_references``). So a
       ``functools.partial`` of ``_append_version`` and a module-level alias
       of ``_VERSION_COPY_SQL`` turn it red.

    The scan is still ADVISORY against a deliberate evasion. It reads direct
    calls, function bodies and the references above. It does not follow a
    value through a data structure, ``getattr``, ``globals()`` or a second
    alias in a function that it did not flag. The review of a change to the
    store stays the fence for that.

    Mutation: use ``_VERSION_COPY_SQL`` in a new function, call
    ``_append_version(..., copy_from=1)`` from ``persist_tool``, call it
    with ``**kw`` from the run path, or alias either name at module level or
    with ``functools.partial`` -> red."""
    users: dict[str, set[str]] = {name: set() for name in _FILES_SQL_USERS}
    callers: set[str] = set()
    copy_from: set[str] = set()
    spread: list[str] = []
    loose: list[str] = []
    for top in ("apps", "packages"):
        for path in (_ROOT / top).rglob("*.py"):
            parts = set(path.relative_to(_ROOT).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            rel = path.relative_to(_ROOT).as_posix()
            if not any(name in source for name in (*_FILES_SQL_USERS, "_append_version")):
                continue
            tree = ast.parse(source)
            loose.extend(f"{rel}: {why}" for why in _loose_references(tree))
            for fn in ast.walk(tree):
                if not isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
                    continue
                for node in ast.walk(fn):
                    seen = (node.id if isinstance(node, ast.Name) else
                            node.attr if isinstance(node, ast.Attribute) else "")
                    if seen in users:
                        users[seen].add(f"{rel}:{fn.name}")
                    if not isinstance(node, ast.Call):
                        continue
                    callee = (node.func.attr if isinstance(node.func, ast.Attribute) else
                              node.func.id if isinstance(node.func, ast.Name) else "")
                    if callee != "_append_version":
                        continue
                    callers.add(f"{rel}:{fn.name}")
                    if any(kw.arg == "copy_from" for kw in node.keywords):
                        copy_from.add(f"{rel}:{fn.name}")
                    if any(kw.arg is None for kw in node.keywords) or any(
                            isinstance(a, ast.Starred) for a in node.args):
                        spread.append(f"{rel}:{fn.name}")
    assert users == {name: {f"{_STORE_PATH}:{fn}" for fn in allowed}
                     for name, allowed in _FILES_SQL_USERS.items()}, users
    assert callers == {f"{_STORE_PATH}:{fn}" for fn in _APPEND_CALLERS}, callers
    assert copy_from == {f"{_STORE_PATH}:{fn}" for fn in _COPY_FROM_CALLERS}, copy_from
    assert spread == [], spread
    assert loose == [], loose
    # The scan sees the two evasions of its docstring.
    for evasion in ("import functools\nx = functools.partial(_append_version, 1)\n",
                    "y = _VERSION_COPY_SQL\n",
                    "from m import _VERSION_INSERT_SQL as z\n"):
        assert _loose_references(ast.parse(evasion)), evasion
    assert _loose_references(ast.parse("_VERSION_COPY_SQL = 'x'\nasync def f():\n"
                                       "    await _append_version(1)\n")) == []


# ── L1b D3 and L1b-2 D9. The screen path and the review rule ──────────────
#
# L1b-2 D9 (task 5543): a screen file is each ``.ts`` or ``.tsx`` file outside
# ``modules/``. Mutation: put back the ``screens/<name>/`` rule of L1b D3 in
# ``is_screen_source`` -> the Mira shape ``screens/App.tsx`` and its helper
# file fail the first case.


@pytest.mark.parametrize("path", [
    "screens/App.tsx", "lib/helpers.ts", "screens/App/parts/Tile.tsx", "Main.tsx",
    "screens/kiosk/index.tsx", "screens/kiosk/parts/Tile.tsx", "screens/k_1-a/util.ts",
    "screens/" + "k" * 48 + "/index.tsx", "screens/Kiosk/index.tsx", "Screens/kiosk/index.tsx",
    "a/" * 7 + "x.tsx",
])
def test_l1b_is_screen_source_takes_each_ts_file_outside_modules(path: str) -> None:
    assert store.is_screen_source(path)


@pytest.mark.parametrize("path", [
    "screens/kiosk/.tsx", "screens/kiosk/index.js", "screens/kiosk/kit.css", "AGENTS.md",
    "screens/kiosk/../x.tsx", "screens/kiosk//x.tsx", "screens/kiosk/a:b.tsx",
    "screens/kiosk/a\\b.tsx", "screens/kiosk/con.tsx", "/screens/kiosk/index.tsx",
    "modules/count/main.py", "modules/count/x.ts", "Modules/count/x.ts", "MODULES/x.tsx",
    "a/" * 8 + "x.tsx", "screens/kiosk/" + "a" * 200 + ".tsx", "screens/-a.tsx",
    "screens/a\x01.tsx", "", None, 7,
])
def test_l1b_is_screen_source_refuses_each_other_path(path: Any) -> None:
    assert not store.is_screen_source(path)


_MOD = ["modules/count/SKILL.md", "modules/count/main.py"]
_SCR = ["screens/kiosk/index.tsx"]
#: The Mira shape (G16 B): one screen file and a helper file beside it.
_MIRA = ["screens/App.tsx", "lib/helpers.ts"]


@pytest.mark.parametrize("paths,approval,screens,waits", [
    (_SCR, True, True, False),
    (_SCR + _MOD, True, True, False),
    (_SCR + _MOD, True, False, True),
    (_SCR + _MOD, False, True, True),
    (_SCR, 1, True, True),
    (_SCR, True, 1, True),
    (_MOD, True, False, False),
    (_MIRA, True, True, False),
    ([*_MIRA, *_MOD, "AGENTS.md"], True, True, False),
    ([*_SCR, *_MIRA], True, True, False),
    (_MIRA, True, False, True),
    (_MIRA, False, True, True),
    ([*_MOD, "AGENTS.md"], True, False, True),
    ([*_MIRA, "screens/App.js"], True, True, True),
    ([*_MIRA, "docs/AGENTS.md"], True, True, True),
    ([*_MIRA, "modules/count/x.ts"], True, True, True),
])
def test_l1b_review_waits_opens_a_screen_version_only_with_both_flags(
        paths: list[str], approval: Any, screens: Any, waits: bool) -> None:
    assert store._review_waits(paths, approval, screens) is waits


def test_l1b_check_code_approve_needs_the_stored_hash_for_a_screen_version() -> None:
    found = (_SCR, "a" * 64)
    store._check_code_approve(found, "pending", True, "a" * 64, True)
    for sent in (None, "b" * 64):
        with pytest.raises(store.ApprovalConflict) as err:
            store._check_code_approve(found, "pending", True, sent, True)
        assert str(err.value) == store.FILES_NOT_READ
    with pytest.raises(store.ApprovalConflict) as err:
        store._check_code_approve(found, "pending", True, "a" * 64, False)
    assert str(err.value) == store.SCREEN_REVIEW_WAITS


# ── STU-LAND (task 5554), item 7 of the verifier: an org off the flags may not ADD logo or samples ──

_DARK_BASE: dict[str, Any] = {
    "studio": 1, "id": "visits", "name": "Visits", "purpose": "Track visits.",
    "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
}


def _main_unknown_key(path: str, key: str) -> str:
    """The text that ``validate_manifest`` gives for a key that v1 does not know, the words of main's
    ``extra_forbidden`` branch. It reads a key that the tip does not know either, so it is main's text."""
    [err] = studio_manifest.validate_manifest({**_DARK_BASE, "zzz": 1})
    assert err.path == "$.zzz"
    return err.message.replace("`zzz`", f"`{key}`")


def _samples_draft() -> dict[str, Any]:
    with_samples = copy.deepcopy(_DARK_BASE)
    with_samples["objects"][0]["samples"] = [{"site": "North gate"}]
    return with_samples


def test_off_code_first_new_samples_get_mains_refusal() -> None:
    got = store.dark_key_errors(_samples_draft(), None, {"samples": False})
    assert [(e.path, e.message) for e in got] == [
        ("$.objects[0].samples", _main_unknown_key("$.objects[0].samples", "samples"))]
    # On the flag the samples pass, as STU-CF-R3 built them. A key that no flag names is open.
    assert store.dark_key_errors(_samples_draft(), None, {"samples": True}) == []
    assert store.dark_key_errors(_samples_draft(), None, None) == []


def test_off_code_first_a_save_that_keeps_the_stored_samples_passes() -> None:
    """A draft saved while the flag was on keeps working after a flip to off: samples that the stored draft
    holds as they are add nothing. A changed row is new, and it gets the refusal."""
    stored = _samples_draft()
    assert store.dark_key_errors(copy.deepcopy(stored), stored, {"samples": False}) == []
    moved = copy.deepcopy(stored)
    moved["objects"][0]["samples"] = [{"site": "South gate"}]
    assert [e.path for e in store.dark_key_errors(moved, stored, {"samples": False})] == ["$.objects[0].samples"]


def test_off_the_logo_flag_a_new_logo_gets_mains_refusal() -> None:
    with_logo = {**_DARK_BASE, "logo": "abcdefabcdef"}
    got = store.dark_key_errors(with_logo, None, {"logo": False})
    assert [(e.path, e.message) for e in got] == [("$.logo", _main_unknown_key("$.logo", "logo"))]
    assert store.dark_key_errors(with_logo, None, {"logo": True}) == []
    stored = {**_DARK_BASE, "logo": "abcdefabcdef"}
    assert store.dark_key_errors(dict(stored), stored, {"logo": False}) == []
    assert [e.path for e in store.dark_key_errors({**stored, "logo": "000000000000"}, stored, {"logo": False})] == [
        "$.logo"]


def _folder_save(open_keys: dict[str, bool]) -> tuple[Any, _FakeDb]:
    """One folder save (``save_draft_tree``) of :func:`_samples_draft` over a stored draft with no samples, on
    the fake database. Answers the refusal or None, and the database."""
    stored = copy.deepcopy(_DARK_BASE)
    base = store._draft_tree(stored, {}, None, split=False).tree_sha
    db = _FakeDb((*_pkg_row(stored), None, None))
    try:
        _run(store.save_draft_tree(db, "ana@x.test", str(uuid.uuid4()), _samples_draft(), {}, base=base,
                                   author=store.NO_HISTORY, studio_held=True, open_keys=open_keys))
    except store.PackageStoreError as exc:
        return exc, db
    return None, db


def test_off_code_first_a_folder_save_may_not_add_samples() -> None:
    """STU-LAND review P1 (task 5554). The folder save of the IDE and of an MCP push (``save_draft_tree``)
    runs the key gate of a manifest save. Off STUDIO_CODE_FIRST_ORGS a folder that adds ``samples`` gets
    main's refusal of an unknown key under the row lock, and nothing is written. On the flag it saves.
    Mutation: drop the ``_refuse_new_dark_keys`` call from ``save_draft_tree`` -> red."""
    refused, db = _folder_save({"samples": False})
    assert refused is not None and [(e.path, e.message) for e in refused.errors] == [
        ("$.objects[0].samples", _main_unknown_key("$.objects[0].samples", "samples"))]
    assert [c[0] for c in db.calls] == [store._DRAFT_TREE_LOCK_SQL]
    passed, db = _folder_save({"samples": True})
    assert passed is None and [c[0] for c in db.calls] == [store._DRAFT_TREE_LOCK_SQL, store._UPDATE_SQL]


@pytest.mark.parametrize("on", [True, False])
def test_each_route_that_takes_a_manifest_passes_the_flags_of_the_session_org(monkeypatch, on: bool) -> None:
    """The create, the save of a draft and the folder save pass the flags of the session org to the store.
    Mutation: drop ``**_dark_keys_open(user)`` from any of the three calls, or pass True -> red."""
    from acb_auth import UserContext, UserRole, build_access
    from acb_common import get_settings
    from gateway.routes.studio import packages as route

    org = "22222222-2222-4222-8222-222222222222"
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", org if on else "")
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", org if on else "")
    user = UserContext(email="ana@land.test", role=UserRole.EMPLOYEE, access=build_access(["feature:studio"]),
                       organization_id=org)
    keys = route._dark_keys_open(user)["open_keys"]
    assert keys["samples"] is on
    assert keys["logo"] is on
    src = inspect.getsource(route)
    assert src.count("**_dark_keys_open(user)") == 3
    assert "store.create_package(db, user.email, manifest, author=_draft_author(user),\n" in src
    assert "author=_draft_author(user), **_dark_keys_open(user), studio_held=held)" in src
