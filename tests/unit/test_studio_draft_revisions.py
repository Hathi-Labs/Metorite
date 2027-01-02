"""WS-STU G17 — the save history of a Studio draft, with no database (hermetic).

Spec: ``project-docs/specs/ai_studio_rows/G17.md`` (task 2390). Code:
``gateway/studio/packages_store.py`` (``update_manifest``, ``create_package``,
``rollback``, ``revert_to_revision``, ``list_revisions``, ``get_revision``
and ``publish_version`` with ``name_revision``). The R8 twin is
``tests/unit/test_studio_draft_revisions_r8.py``.

What this suite holds (the R7 fences of the rules that G17 adds):

a. A required author. Each writer of a draft takes ``author`` with no
   default. Each caller in the product names one, and only ``persist_tool``
   names ``NO_HISTORY``. ``NO_HISTORY`` writes the statements of before G17.
   A publish names a revision by default, and writes a ``system`` revision
   first when no revision holds the draft. A rollback writes a revision.
b. A save with an author appends its revision after the UPDATE, in the same
   session. A draft that no revision holds is kept first, as ``system``.
c. Each revision statement filters on the bound org. The INSERT names no org.
   List and get filter on the format and the member too.
d. Append-only. No statement of the store updates or deletes a revision.
e. The server sets the author. A bad kind, a false Mira and a bad message
   are refused before the database.
f. The caps of the store equal the CHECKs of the migration, and the migration
   is expand-only with FORCE RLS.
g. STU-CAP-3: the path of the marker is not legal, the flag is off by default,
   and the refusal of a damaged revision is plain words.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings, studio_flags
from acb_common.studio_manifest import manifest_hash
from acb_common.studio_paths import StudioPathError, check_file_paths
from gateway.studio import objects_store, revision_files
from gateway.studio import packages_store as store

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_studio_packages_store import MANIFEST

_ROOT = Path(__file__).resolve().parents[2]
#: Found by content, never by number (R1).
_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "CREATE TABLE IF NOT EXISTS studio_draft_revisions" in p.read_text(encoding="utf-8"))
#: STU-CAP-1. The file that raised the caps of the files and of the manifest. Found by content (R1).
_SIZE_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "$studio_app_size$" in p.read_text(encoding="utf-8"))
_STORE = _ROOT / "apps" / "services" / "gateway" / "gateway" / "studio" / "packages_store.py"

ANA = "ana@x.test"


def _manifest(**patch: Any) -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d.update(patch)
    return d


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


def _pkg_row(manifest: dict[str, Any], live: int | None = None) -> tuple[Any, ...]:
    now = datetime.now(UTC)
    return (str(uuid.uuid4()), "quotes-00000000", manifest["name"], manifest["purpose"],
            ANA, "private", "draft", json.dumps(manifest), live, now, now, None, None)


def _rev_row(seq: int, manifest: dict[str, Any], kind: str = "member",
             author: str = ANA) -> tuple[Any, ...]:
    return (str(uuid.uuid4()), seq, None, manifest_hash(manifest), None, "m", kind, author,
            ANA, None, datetime.now(UTC))


def _full_rev(seq: int, manifest: dict[str, Any],
              files: dict[str, str] | None) -> tuple[Any, ...]:
    """A revision of ``get_revision`` with its manifest. *files* of None is a
    revision from before G17b."""
    return (str(uuid.uuid4()), seq, json.dumps(manifest), manifest_hash(manifest), "", "m",
            "member", ANA, ANA, None, datetime.now(UTC),
            None if files is None else json.dumps(files),
            None if files is None else _fsha(files))


def _latest(seq: int, manifest: dict[str, Any],
            files: dict[str, str] | None = None) -> tuple[Any, ...]:
    """The newest revision (G17b: with its files). *files* of None is ``{}``."""
    doc = files or {}
    return (seq, json.dumps(manifest), manifest_hash(manifest), json.dumps(doc), _fsha(doc))


def _fsha(files: dict[str, str]) -> str:
    return hashlib.sha256(store.files_text(files).encode("utf-8")).hexdigest()


@pytest.fixture(autouse=True)
def _no_published_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    """The queued fake answers rows in order, so the read of the published
    parts of a revert (G17 routes, task 5293) answers none here. The rule has
    its own tests: ``test_studio_revision_routes.py`` and its R8 half."""
    async def none(*_a: Any, **_k: Any) -> list[Any]:
        return []

    monkeypatch.setattr(objects_store, "removed_parts", none)


def _run(coro: Any) -> Any:
    import asyncio

    return asyncio.run(coro)


def _verbs(db: _FakeDb) -> list[str]:
    return [" ".join(c[0].split()[:3]) for c in db.calls]


# ── a. A required author ───────────────────────────────────────────────────

_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
#: Each writer of a draft whose ``author`` is required (G17 finding 1).
_DRAFT_WRITERS = ("create_package", "update_manifest", "rollback", "save_draft_files")


@pytest.mark.parametrize("name", _DRAFT_WRITERS)
def test_each_draft_writer_takes_a_required_author_with_no_default(name: str) -> None:
    import inspect

    param = inspect.signature(getattr(store, name)).parameters["author"]
    assert param.kind is param.KEYWORD_ONLY
    assert param.default is param.empty


def test_none_is_not_an_author() -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.update_manifest(db, ANA, str(uuid.uuid4()), _manifest(), author=None))
    with pytest.raises(store.PackageStoreError):
        _run(store.create_package(db, ANA, _manifest(), author=None))
    assert db.calls == []


def _writer_calls() -> list[tuple[str, str, str]]:
    """Each call of a draft writer of the store in the product code, as
    (file, enclosing function, the source of its ``author`` keyword)."""
    found: list[tuple[str, str, str]] = []
    for path in sorted(_GATEWAY.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if not any(f"{n}(" in source for n in _DRAFT_WRITERS):
            continue
        tree = ast.parse(source)
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute | ast.Name)):
                    continue
                callee = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
                owner = node.func.value if isinstance(node.func, ast.Attribute) else None
                if callee not in _DRAFT_WRITERS:
                    continue
                if callee == "rollback" and not (
                        owner is None or (isinstance(owner, ast.Name) and owner.id == "store")):
                    continue  # a session rollback, not the store
                author = next((ast.unparse(k.value) for k in node.keywords if k.arg == "author"),
                              "<none>")
                found.append((path.relative_to(_ROOT).as_posix(), fn.name, author))
    return found


def test_each_product_caller_names_an_author_and_only_persist_tool_is_exempt() -> None:
    """G17 finding 1. The routes name the author through ``_draft_author``:
    the session member, or Mira on a ``chat:`` stamp, never a body field (R5). ``persist_tool`` is exempt, because a stored tool keeps no draft
    (D187). Mutation: drop ``author=`` at a route, or pass ``NO_HISTORY``
    from a route -> red."""
    calls = sorted(set(_writer_calls()))
    routes = "apps/services/gateway/gateway/routes/studio/packages.py"
    assert calls == sorted({
        # STU-LOGO (task 5588): the logo route keeps the stamp in the draft, as the session member.
        ("apps/services/gateway/gateway/routes/studio/logo.py", "_keep_made", "_draft_author(user)"),
        # STU-ART (task 6523): the graphics routes keep the map of names in the draft, as the member.
        ("apps/services/gateway/gateway/routes/studio/art.py", "_keep_made", "_draft_author(user)"),
        ("apps/services/gateway/gateway/routes/studio/art.py", "_taken_out", "_draft_author(user)"),
        # STU-MCP S3c (task 6509): the restore of a backup writes the old version to the draft.
        ("apps/services/gateway/gateway/routes/studio/backups.py", "_restore",
         "_draft_author(user)"),
        (routes, "_create_checked", "_draft_author(user)"),
        # Task 5554 (STU-CF-EX): the install of a reference app saves its files as the session member.
        (routes, "_create_template_draft", "_draft_author(user)"),
        (routes, "_put_draft", "_draft_author(user)"),
        (routes, "_put_files", "_draft_author(user)"),
        ("apps/services/gateway/gateway/studio/packages_store.py", "persist_tool", "NO_HISTORY"),
    }), calls


def test_no_history_writes_no_revision() -> None:
    db = _FakeDb(_pkg_row(MANIFEST), _pkg_row(_manifest(name="Two")))
    got = _run(store.update_manifest(db, ANA, str(uuid.uuid4()), _manifest(name="Two"),
                                     author=store.NO_HISTORY))
    assert got is not None
    assert [c[0].split()[0] for c in db.calls] == ["SELECT", "UPDATE"]
    assert not any("studio_draft_revisions" in c[0] for c in db.calls)
    made = _FakeDb(_pkg_row(MANIFEST))
    assert _run(store.create_package(made, ANA, _manifest(), author=store.NO_HISTORY))
    assert len(made.calls) == 1 and "studio_draft_revisions" not in made.calls[0][0]


#: G8b-1: a publish with no explicit files reads the draft files under the
#: row lock, and a rollback reads the file paths of its target. Both read
#: NULL here.
_NO_DRAFT, _NO_PATHS = (None, None), (None,)


def _ver(doc: dict[str, Any], rev: int | None) -> tuple[Any, ...]:
    return (str(uuid.uuid4()), 1, json.dumps(doc), "sha", "", ANA, datetime.now(UTC), "auto",
            rev)


def test_a_publish_names_the_newest_revision_when_it_holds_the_draft() -> None:
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), _NO_DRAFT, _latest(3, doc), _ver(doc, 3))
    got = _run(store.publish_version(db, ANA, str(uuid.uuid4()), "", catalog={}))
    assert got is not None and got.draft_revision == 3
    assert db.calls[1][0] == store._DRAFT_FILES_SQL
    assert db.calls[2][0] == store._REVISION_LATEST_SQL
    assert db.calls[3][1]["rev"] == 3
    assert not any(c[0].startswith("INSERT INTO studio_draft_revisions") for c in db.calls)
    assert json.loads(db.calls[-1][1]["detail"])["draft_revision"] == 3


@pytest.mark.parametrize("latest", [None, "older"])
def test_a_publish_of_a_draft_that_no_revision_holds_writes_a_system_revision_first(
        latest: str | None) -> None:
    """G17 finding 3. The draft from before G17 (no revision) and a draft
    that a NO_HISTORY write changed (an older revision) both get a
    ``system`` revision under the row lock, and the version names it."""
    doc = _manifest(name="Now")
    old = _manifest()
    rows: list[Any] = [_pkg_row(doc), _NO_DRAFT, None if latest is None else _latest(2, old)]
    seq = 1 if latest is None else 3
    rows += [_rev_row(seq, doc, "system", store.SYSTEM_AUTHOR), _ver(doc, seq)]
    db = _FakeDb(*rows)
    got = _run(store.publish_version(db, ANA, str(uuid.uuid4()), "", catalog={}))
    assert got is not None and got.draft_revision == seq
    assert _verbs(db)[:5] == ["SELECT id::text, slug,", "SELECT draft_files, draft_files_sha256",
                              "SELECT seq, manifest,", "INSERT INTO studio_draft_revisions",
                              "INSERT INTO app_versions"]
    kept = db.calls[3][1]
    assert (kept["kind"], kept["author"], kept["message"]) == (
        "system", store.SYSTEM_AUTHOR, store.OUTSIDE_TEXT)
    assert kept["hash"] == manifest_hash(doc)
    assert db.calls[4][1]["rev"] == seq


def test_a_publish_with_name_revision_false_reads_no_revision() -> None:
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), _NO_DRAFT, _ver(doc, None))
    got = _run(store.publish_version(db, ANA, str(uuid.uuid4()), "", catalog={},
                                     name_revision=False))
    assert got is not None and got.draft_revision is None
    assert not any("studio_draft_revisions" in c[0] for c in db.calls)
    assert db.calls[2][1]["rev"] is None


def test_a_rollback_writes_a_revision_and_its_version_names_it() -> None:
    """G17 finding 1. A rollback of A4 overwrites the draft. It now keeps the
    draft it overwrites and writes the copy as a new revision first."""
    now, older = _manifest(name="Now"), _manifest(name="Older")
    db = _FakeDb(_pkg_row(now, live=2), _ver(older, 1), _NO_PATHS, _NO_DRAFT, _NO_DRAFT,
                 _latest(5, now), _rev_row(6, older), _ver(older, 6))
    got = _run(store.rollback(db, ANA, str(uuid.uuid4()), 1, catalog={},
                              author=store.member_author(ANA)))
    assert got is not None and got.draft_revision == 6
    # The gate read of G8b-1 (the file paths of the target) runs before the
    # revision, and the draft files follow the target after the pointer.
    # G17b: an authored rollback reads the draft files and the files of its
    # target before the revision.
    assert _verbs(db) == ["SELECT id::text, slug,", "SELECT v.app_id::text, v.version,",
                          "SELECT CASE WHEN", "SELECT draft_files, draft_files_sha256",
                          "SELECT v.files, v.files_sha256", "SELECT seq, manifest,",
                          "INSERT INTO studio_draft_revisions", "INSERT INTO app_versions",
                          "UPDATE apps SET", "UPDATE apps SET", "INSERT INTO app_audit"]
    rev = db.calls[6][1]
    assert (rev["kind"], rev["author"], rev["message"]) == (
        "member", ANA, "Rolled back to version 1.")
    assert rev["hash"] == manifest_hash(older)
    assert (rev["files"], rev["files_sha"]) == ("{}", store.EMPTY_FILES_SHA)
    assert db.calls[7][0] == store._VERSION_COPY_SQL and db.calls[7][1]["rev"] == 6
    assert db.calls[9][0] == store._DRAFT_FILES_ROLLBACK_SQL
    assert json.loads(db.calls[10][1]["detail"])["draft_revision"] == 6


def test_a_version_row_from_before_g17_reads_no_revision() -> None:
    """A fake or an old caller can give the 8 columns of A4."""
    row = (str(uuid.uuid4()), 1, None, "sha", "", ANA, datetime.now(UTC), "auto")
    assert store._version(row).draft_revision is None


# ── b. A save with an author ───────────────────────────────────────────────


def test_a_save_with_an_author_appends_one_revision_after_the_update() -> None:
    old, new = _manifest(), _manifest(name="Two")
    db = _FakeDb(_pkg_row(old), _pkg_row(new), _NO_DRAFT, _latest(1, old), _rev_row(2, new))
    got = _run(store.update_manifest(db, "Ana@X.test", str(uuid.uuid4()), new,
                                     author=store.member_author("Ana@X.test"),
                                     message="Renamed."))
    assert got is not None
    assert _verbs(db) == ["SELECT id::text, slug,", "UPDATE apps SET",
                          "SELECT draft_files, draft_files_sha256",
                          "SELECT seq, manifest,", "INSERT INTO studio_draft_revisions"]
    assert db.calls[0][0].endswith(" FOR UPDATE")
    params = db.calls[4][1]
    assert (params["files"], params["files_sha"]) == ("{}", store.EMPTY_FILES_SHA)
    assert (params["kind"], params["author"], params["m"]) == ("member", ANA, ANA)
    assert params["message"] == "Renamed." and params["restores"] is None
    assert params["hash"] == manifest_hash(new)
    assert params["diff"].startswith("--- revision 1\n+++ revision 2")
    assert '"name": "Two"' in params["diff"]


def test_a_save_by_mira_names_mira_and_the_member() -> None:
    old, new = _manifest(), _manifest(name="Two")
    db = _FakeDb(_pkg_row(old), _pkg_row(new), _NO_DRAFT, _latest(1, old),
                 _rev_row(2, new, "mira", "mira"))
    _run(store.update_manifest(db, ANA, str(uuid.uuid4()), new, author=store.MIRA_AUTHOR))
    params = db.calls[4][1]
    assert (params["kind"], params["author"], params["m"]) == ("mira", "mira", ANA)
    assert params["message"] == store.SAVED_TEXT


def test_a_draft_that_no_revision_holds_is_kept_first_as_system() -> None:
    old, new = _manifest(), _manifest(name="Two")
    db = _FakeDb(_pkg_row(old), _pkg_row(new), _NO_DRAFT, None,
                 _rev_row(1, old, "system", "metorite"), _rev_row(2, new))
    _run(store.update_manifest(db, ANA, str(uuid.uuid4()), new,
                               author=store.member_author(ANA)))
    inserts = [c[1] for c in db.calls if c[0].startswith("INSERT INTO studio_draft_revisions")]
    assert [(p["kind"], p["author"]) for p in inserts] == [("system", "metorite"), ("member", ANA)]
    assert inserts[0]["hash"] == manifest_hash(old) and inserts[0]["diff"] == ""
    assert inserts[0]["message"] == store.OUTSIDE_TEXT
    assert inserts[1]["hash"] == manifest_hash(new)


def test_a_save_that_changes_nothing_appends_no_revision() -> None:
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), _pkg_row(doc), _NO_DRAFT, _latest(3, doc))
    _run(store.update_manifest(db, ANA, str(uuid.uuid4()), doc, author=store.member_author(ANA)))
    assert not any(c[0].startswith("INSERT") for c in db.calls)


def test_a_create_with_an_author_writes_revision_1() -> None:
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), _rev_row(1, doc))
    _run(store.create_package(db, ANA, doc, author=store.member_author(ANA)))
    assert _verbs(db)[1] == "INSERT INTO studio_draft_revisions"
    params = db.calls[1][1]
    assert params["message"] == store.CREATED_TEXT and params["diff"] == ""
    assert (params["files"], params["files_sha"]) == ("{}", store.EMPTY_FILES_SHA)


def test_a_revert_appends_a_new_revision_that_names_the_one_it_copied() -> None:
    one, now = _manifest(), _manifest(name="Two")
    full = _full_rev(1, one, {})
    db = _FakeDb(_pkg_row(now), full, _NO_DRAFT, _pkg_row(one), _latest(2, now),
                 _rev_row(3, one))
    got = _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                        author=store.member_author(ANA)))
    assert got is not None
    _pkg, revision = got
    assert revision.seq == 3
    assert _verbs(db) == ["SELECT id::text, slug,", "SELECT r.app_id::text, r.seq,",
                          "SELECT draft_files, draft_files_sha256",
                          "UPDATE apps SET", "SELECT seq, manifest,",
                          "INSERT INTO studio_draft_revisions"]
    params = db.calls[5][1]
    assert params["restores"] == 1 and params["message"] == "Reverted to revision 1."
    assert params["hash"] == manifest_hash(one)


def test_a_revert_to_the_draft_it_holds_writes_nothing() -> None:
    doc = _manifest()
    full = (str(uuid.uuid4()), 1, json.dumps(doc), manifest_hash(doc), "", "m", "member", ANA,
            ANA, None, datetime.now(UTC))
    db = _FakeDb(_pkg_row(doc), full)
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                      author=store.member_author(ANA)))
    assert str(exc.value) == store.REVERT_SAME
    assert not any(c[0].split()[0] in {"UPDATE", "INSERT"} for c in db.calls)


# ── g. G17b: a revision holds the files ────────────────────────────────────

APP = {"screens/App.tsx": "export default function App() { return null }\n"}
APP2 = {"screens/App.tsx": "export default function App() { return 1 }\n"}


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The answer of the code-right gate, and the count of its calls."""
    from gateway.studio import code_right

    state: dict[str, Any] = {"answer": None, "calls": 0}

    async def fake(db: Any, member: Any, *, studio_held: bool | None) -> Any:
        state["calls"] += 1
        return state["answer"]

    monkeypatch.setattr(code_right, "code_refusal", fake)
    return state


def _lock_row(manifest: dict[str, Any], files: dict[str, str] | None) -> tuple[Any, ...]:
    return (None if files is None else _fsha(files), json.dumps(manifest),
            None if files is None else json.dumps(files))


def _inserts(db: _FakeDb) -> list[dict[str, Any]]:
    return [c[1] for c in db.calls if c[0].startswith("INSERT INTO studio_draft_revisions")]


def test_a_files_only_save_writes_a_revision_with_the_files(gate: dict[str, Any]) -> None:
    doc = _manifest()
    db = _FakeDb(_lock_row(doc, None), (_fsha(APP),), _latest(1, doc), _rev_row(2, doc))
    got = _run(store.save_draft_files(db, ANA, str(uuid.uuid4()), APP,
                                      author=store.member_author(ANA), expected_hash=None,
                                      studio_held=True))
    assert got is not None and got.sha256 == _fsha(APP)
    assert _verbs(db) == ["SELECT draft_files_sha256, manifest,", "UPDATE apps SET",
                          "SELECT seq, manifest,", "INSERT INTO studio_draft_revisions"]
    (params,) = _inserts(db)
    assert json.loads(params["files"]) == APP and params["files_sha"] == _fsha(APP)
    assert params["hash"] == manifest_hash(doc) and params["message"] == store.FILES_SAVED_TEXT
    assert "+++ revision 2/screens/App.tsx" in params["diff"]
    assert "--- /dev/null" in params["diff"]


def test_a_clear_writes_a_revision_of_no_files(gate: dict[str, Any]) -> None:
    doc = _manifest()
    db = _FakeDb(_lock_row(doc, APP), (None,), _latest(2, doc, APP), _rev_row(3, doc))
    _run(store.save_draft_files(db, ANA, str(uuid.uuid4()), {},
                                author=store.member_author(ANA), expected_hash=_fsha(APP),
                                studio_held=True))
    (params,) = _inserts(db)
    assert (params["files"], params["files_sha"]) == ("{}", store.EMPTY_FILES_SHA)
    assert params["message"] == store.FILES_CLEARED_TEXT
    assert "+++ /dev/null" in params["diff"]
    assert gate["calls"] == 0


def test_a_file_save_with_no_history_writes_no_revision(gate: dict[str, Any]) -> None:
    db = _FakeDb(_lock_row(_manifest(), None), (_fsha(APP),))
    _run(store.save_draft_files(db, ANA, str(uuid.uuid4()), APP, author=store.NO_HISTORY,
                                expected_hash=None, studio_held=True))
    assert not any("studio_draft_revisions" in c[0] for c in db.calls)


def test_a_file_save_whose_draft_no_revision_holds_keeps_it_first(gate: dict[str, Any]) -> None:
    """The newest revision holds the manifest but not the stored files (a
    revision from before G17b), so the save keeps the stored pair first."""
    doc = _manifest()
    old_style = (1, json.dumps(doc), manifest_hash(doc), None, None)
    db = _FakeDb(_lock_row(doc, APP), (_fsha(APP2),), old_style,
                 _rev_row(2, doc, "system", store.SYSTEM_AUTHOR), _rev_row(3, doc))
    _run(store.save_draft_files(db, ANA, str(uuid.uuid4()), APP2,
                                author=store.member_author(ANA), expected_hash=_fsha(APP),
                                studio_held=True))
    kept, saved = _inserts(db)
    assert (kept["kind"], kept["files_sha"]) == ("system", _fsha(APP))
    assert (saved["kind"], saved["files_sha"]) == ("member", _fsha(APP2))


def test_each_writer_of_files_takes_a_required_author() -> None:
    db = _FakeDb()
    with pytest.raises(TypeError):
        _run(store.save_draft_files(db, ANA, str(uuid.uuid4()), APP, expected_hash=None,
                                    studio_held=True))
    with pytest.raises(store.PackageStoreError):
        _run(store.save_draft_files(db, ANA, str(uuid.uuid4()), APP, author=None,
                                    expected_hash=None, studio_held=True))
    assert db.calls == []


def test_a_publish_after_a_files_only_save_writes_a_system_revision(gate: dict[str, Any]) -> None:
    """The pair decides. The newest revision holds the manifest, but the draft
    files changed with no history, so the publish keeps the draft first."""
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), (json.dumps(APP), _fsha(APP)), _latest(4, doc),
                 _rev_row(5, doc, "system", store.SYSTEM_AUTHOR), _ver(doc, 5))
    got = _run(store.publish_version(db, ANA, str(uuid.uuid4()), "", catalog={},
                                     files_expected_hash=_fsha(APP), studio_held=True))
    assert got is not None and got.draft_revision == 5
    (kept,) = _inserts(db)
    assert kept["files_sha"] == _fsha(APP) and json.loads(kept["files"]) == APP


def test_a_revert_restores_the_files_of_the_revision(gate: dict[str, Any]) -> None:
    one, now = _manifest(), _manifest(name="Two")
    db = _FakeDb(_pkg_row(now), _full_rev(1, one, APP), (json.dumps(APP2), _fsha(APP2)),
                 _pkg_row(one), None, _latest(2, now, APP2), _rev_row(3, one))
    got = _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                        author=store.member_author(ANA), studio_held=True))
    assert got is not None and gate["calls"] == 1
    write = next(c for c in db.calls if c[0] == store._DRAFT_FILES_UPDATE_SQL)
    assert json.loads(write[1]["files"]) == APP and write[1]["sha"] == _fsha(APP)
    (params,) = _inserts(db)
    assert params["files_sha"] == _fsha(APP) and params["restores"] == 1


def test_a_revert_of_files_only_is_not_revert_same(gate: dict[str, Any]) -> None:
    """REVERT_SAME compares the pair: the same manifest with other files reverts."""
    doc = _manifest()
    db = _FakeDb(_pkg_row(doc), _full_rev(1, doc, APP), (json.dumps(APP2), _fsha(APP2)),
                 _pkg_row(doc), None, _latest(2, doc, APP2), _rev_row(3, doc))
    got = _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                        author=store.member_author(ANA), studio_held=True))
    assert got is not None and _inserts(db)[0]["files_sha"] == _fsha(APP)


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_a_revert_to_files_that_the_gate_refuses_writes_nothing(
        gate: dict[str, Any], code: str) -> None:
    gate["answer"] = code
    db = _FakeDb(_pkg_row(_manifest(name="Two")), _full_rev(1, _manifest(), APP), _NO_DRAFT)
    with pytest.raises(store.CodeRefused) as exc:
        _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                      author=store.member_author(ANA), studio_held=True))
    assert exc.value.code == code
    assert not any(c[0].split()[0] in {"UPDATE", "INSERT"} for c in db.calls)


def test_a_revert_to_files_over_the_limit_writes_nothing(gate: dict[str, Any]) -> None:
    many = {f"f{i}.ts": "x" for i in range(2001)}
    db = _FakeDb(_pkg_row(_manifest(name="Two")), _full_rev(1, _manifest(), many), _NO_DRAFT)
    with pytest.raises(store.FilesLimitExceeded):
        _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                      author=store.member_author(ANA), studio_held=True))
    assert not any(c[0].split()[0] in {"UPDATE", "INSERT"} for c in db.calls)


def test_a_revert_to_a_revision_from_before_g17b_keeps_the_draft_files(
        gate: dict[str, Any]) -> None:
    one, now = _manifest(), _manifest(name="Two")
    db = _FakeDb(_pkg_row(now), _full_rev(1, one, None), (json.dumps(APP), _fsha(APP)),
                 _pkg_row(one), _latest(2, now, APP), _rev_row(3, one))
    got = _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), 1,
                                        author=store.member_author(ANA), studio_held=True))
    assert got is not None
    assert not any(c[0] == store._DRAFT_FILES_UPDATE_SQL for c in db.calls)
    (params,) = _inserts(db)
    assert params["files_sha"] == _fsha(APP)


def test_an_authored_rollback_revision_holds_the_files_of_its_target(
        gate: dict[str, Any]) -> None:
    now, older = _manifest(name="Now"), _manifest(name="Older")
    db = _FakeDb(_pkg_row(now, live=2), _ver(older, 1), (list(APP),), _NO_DRAFT,
                 (json.dumps(APP), _fsha(APP)), _latest(5, now), _rev_row(6, older),
                 _ver(older, 6))
    got = _run(store.rollback(db, ANA, str(uuid.uuid4()), 1, catalog={},
                              author=store.member_author(ANA), studio_held=True))
    assert got is not None and got.draft_revision == 6 and gate["calls"] == 1
    (params,) = _inserts(db)
    assert json.loads(params["files"]) == APP and params["files_sha"] == _fsha(APP)


def test_a_rollback_to_a_tool_version_keeps_the_draft_files_in_its_revision(
        gate: dict[str, Any]) -> None:
    now, older = _manifest(name="Now"), _manifest(name="Older")
    db = _FakeDb(_pkg_row(now, live=2), _ver(older, 1), (["tool.json", "main.py"],),
                 (json.dumps(APP), _fsha(APP)), _latest(5, now, APP), _rev_row(6, older),
                 _ver(older, 6))
    _run(store.rollback(db, ANA, str(uuid.uuid4()), 1, catalog={},
                        author=store.member_author(ANA), studio_held=True))
    assert not any(c[0] == store._ROLLBACK_TARGET_FILES_SQL for c in db.calls)
    (params,) = _inserts(db)
    assert params["files_sha"] == _fsha(APP)


def test_the_diff_names_each_changed_file_under_the_one_cap() -> None:
    doc = _manifest()
    out = store.revision_diff(doc, doc, 3, before_files={"a.ts": "1\n", "b.ts": "same"},
                              after_files={"a.ts": "2\n", "b.ts": "same", "c.ts": "new"})
    assert "--- revision 3/a.ts" in out and "+++ revision 4/a.ts" in out
    assert "+++ revision 4/c.ts" in out and "b.ts" not in out
    assert not out.startswith("--- revision 3\n")  # the manifest did not change
    big = {"a.ts": "x\n" * (store.MAX_DIFF_BYTES // 2 + 10)}
    assert store.revision_diff(doc, doc, 1, before_files={}, after_files=big) == \
        store.DIFF_TOO_LARGE
    ends = store.revision_diff(doc, doc, 1, before_files={"a.ts": "x"},
                               after_files={"a.ts": "x\n"})
    assert "a.ts" in ends


# ── c. Tenancy and the member ──────────────────────────────────────────────


def test_the_revision_insert_names_no_org_and_filters_on_the_bound_org() -> None:
    sql = store._REVISION_INSERT_SQL
    columns = sql.split("INSERT INTO studio_draft_revisions", 1)[1].split(")", 1)[0]
    assert "organization_id" not in columns
    assert f"organization_id = {store._BOUND_ORG}" in sql
    assert f"organization_id = {store._BOUND_ORG}" in store._REVISION_LATEST_SQL


@pytest.mark.parametrize("name", ["_REVISION_LIST_SQL", "_REVISION_GET_SQL"])
def test_each_revision_read_filters_on_org_format_and_member(name: str) -> None:
    sql = getattr(store, name)
    assert f"a.organization_id = {store._BOUND_ORG}" in sql
    assert "a.organization_id = r.organization_id" in sql
    assert "format = 'manifest'" in sql and "owner_email = :m" in sql
    assert ":org" not in sql


def test_the_revision_functions_take_no_org_argument() -> None:
    import inspect

    for fn in (store.list_revisions, store.get_revision, store.revert_to_revision):
        params = inspect.signature(fn).parameters
        assert list(params)[:2] == ["db", "member"], fn.__name__
        assert not [p for p in params if "org" in p], fn.__name__


# ── d. Append-only ─────────────────────────────────────────────────────────


def test_no_statement_updates_or_deletes_a_revision() -> None:
    source = _STORE.read_text(encoding="utf-8")
    assert not re.search(
        r"UPDATE\s+studio_draft_revisions|DELETE\s+FROM\s+studio_draft_revisions", source, re.I)


# ── e. The author and the message ──────────────────────────────────────────


@pytest.mark.parametrize("author", [
    "ana@x.test", store.Author("admin", "ana@x.test"), store.Author("mira", "ana@x.test"),
    store.Author("system", "mira"), store.Author("member", "")])
def test_a_bad_author_is_refused_before_the_db(author: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.update_manifest(db, ANA, str(uuid.uuid4()), _manifest(), author=author))
    assert db.calls == []


@pytest.mark.parametrize("message", [
    "x" * (store.MAX_MESSAGE_CHARS + 1), "a\x00b", 7, "\ud800",
    pytest.param("token ghp_" + "A" * 36, id="text-with-github-token")])
def test_a_bad_message_is_refused_before_the_db(message: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError) as exc:
        _run(store.update_manifest(db, ANA, str(uuid.uuid4()), _manifest(),
                                   author=store.member_author(ANA), message=message))
    assert db.calls == []
    assert exc.value.paths == ["$.message"]


@pytest.mark.parametrize("seq", [0, -1, True, "1", 2**31])
def test_a_bad_revision_number_is_refused_before_the_db(seq: Any) -> None:
    db = _FakeDb()
    with pytest.raises(store.PackageStoreError):
        _run(store.get_revision(db, ANA, str(uuid.uuid4()), seq))
    with pytest.raises(store.PackageStoreError):
        _run(store.revert_to_revision(db, ANA, str(uuid.uuid4()), seq,
                                      author=store.member_author(ANA)))
    assert db.calls == []


def test_a_diff_over_the_cap_is_replaced_by_a_note() -> None:
    big = _manifest(purpose="p" * (store.MAX_DIFF_BYTES + 10))
    assert store.revision_diff(_manifest(), big, 1) == store.DIFF_TOO_LARGE
    assert store.revision_diff(None, big, None) == ""


# ── f. The migration ───────────────────────────────────────────────────────


def test_the_caps_of_the_store_are_the_checks_of_the_migration() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert f"char_length(message) <= {store.MAX_MESSAGE_CHARS}" in sql
    assert f"octet_length(diff) <= {store.MAX_DIFF_BYTES}" in sql
    assert (f"octet_length(manifest::text) <= {store.MAX_MANIFEST_BYTES}"
            in _SIZE_MIGRATION.read_text(encoding="utf-8"))
    kinds = re.search(r"author_kind IN \(([^)]*)\)", sql)
    assert kinds is not None
    assert {k.strip(" '") for k in kinds.group(1).split(",")} == store.AUTHOR_KINDS


def test_the_migration_is_expand_only_with_force_rls() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "FORCE  ROW LEVEL SECURITY" in body or "FORCE ROW LEVEL SECURITY" in body
    assert "WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid)" in body
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b|\bRENAME\b|\bUPDATE\s+\w", body, re.I)
    assert "ADD COLUMN IF NOT EXISTS draft_revision INTEGER NULL" in body


def test_the_r8_twin_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_studio_draft_revisions_r8.py" in r8_lists.must_run()
    assert "tests/unit/test_studio_draft_revisions_files_r8.py" in r8_lists.must_run()


#: G17b. Found by content, never by number (R1).
_FILES_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "COMMENT ON COLUMN studio_draft_revisions.files IS" in p.read_text(encoding="utf-8"))


def test_the_files_migration_is_expand_only_with_the_cap_of_the_store() -> None:
    sql = _FILES_MIGRATION.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "ADD COLUMN IF NOT EXISTS files JSONB NULL" in body
    assert "ADD COLUMN IF NOT EXISTS files_sha256 TEXT NULL" in body
    assert (f"octet_length(files::text) <= {store.MAX_FILES_BYTES}"
            in _SIZE_MIGRATION.read_text(encoding="utf-8"))
    assert "(files IS NULL) = (files_sha256 IS NULL)" in body
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b|\bRENAME\b|\bUPDATE\s+\w|TRIGGER",
                         body, re.I)
    assert _fsha({}) == store.EMPTY_FILES_SHA


def test_the_store_binds_each_module_constant_once():
    """G17b fence. Two branches once each added ``_VERSION_FILES_SQL`` to the
    store, and git merged them with no conflict. The second binding replaced
    the first when the module loaded, and the rollback ran the wrong query.
    Ruff does not report a rebound module name, so this test does. A function
    and a class count too."""
    from pathlib import Path

    src = Path(store.__file__).read_text(encoding="utf-8")
    seen: dict[str, int] = {}
    twice: list[str] = []
    for node in ast.parse(src).body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target.id]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            targets = [node.name]  # STU-CAP-3: a second ``_loaded`` replaced the first
        for name in targets:
            if name.isupper() or not isinstance(node, ast.Assign | ast.AnnAssign):
                if name in seen:
                    twice.append(f"{name} at lines {seen[name]} and {node.lineno}")
                seen.setdefault(name, node.lineno)
    assert not twice, "a module name is bound twice: " + "; ".join(twice)


# ── g. STU-CAP-3: each file text one time ──────────────────────────────────

_BLOBS_MIGRATION = next(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if "CREATE TABLE IF NOT EXISTS studio_draft_blobs" in p.read_text(encoding="utf-8"))


def test_the_path_of_the_marker_is_never_a_legal_file_path() -> None:
    """⚠️ R6 safety. Old code takes the marker for a file, and only this rule stops its undo.
    Mutation: let ``check_file_paths`` take ``#stored-apart`` -> red."""
    assert revision_files.MARKER == {"#stored-apart": "1"}
    with pytest.raises(StudioPathError):
        check_file_paths(revision_files.MARKER)
    # The rule refuses it for more than one reason, beside legal files too.
    with pytest.raises(StudioPathError):
        check_file_paths({"#stored-apart.ts": "1"})
    with pytest.raises(StudioPathError):
        check_file_paths({**APP, **revision_files.MARKER})


def test_the_blobs_migration_is_expand_only_and_holds_the_marker() -> None:
    sql = _BLOBS_MIGRATION.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "ADD COLUMN IF NOT EXISTS files_map JSONB NULL;" in body
    assert f"files IS NOT DISTINCT FROM '{revision_files.MARKER_JSON}'::jsonb" in body
    assert f"octet_length(body) <= {store.MAX_FILES_BYTES}" in body
    assert body.count("organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid") == 2
    assert "ALTER TABLE studio_draft_blobs FORCE  ROW LEVEL SECURITY" in body
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN|CONSTRAINT)\b|\bRENAME\b|\bUPDATE\s+\w|TRIGGER",
                         body, re.I)
    assert body.index("COMMIT;") < body.index("VALIDATE CONSTRAINT")


def test_one_module_writes_the_texts_and_nothing_deletes_one() -> None:
    """Slice A prunes nothing. A prune (slice B) needs the package row lock first."""
    writers = [p.name for p in sorted(_GATEWAY.rglob("*.py"))
               if re.search(r"(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+studio_draft_blobs",
                            p.read_text(encoding="utf-8"), re.I)]
    assert writers == ["revision_files.py"]
    source = Path(revision_files.__file__).read_text(encoding="utf-8")
    assert not re.search(r"(UPDATE|DELETE\s+FROM)\s+studio_draft_blobs", source, re.I)
    for sql in (revision_files._HELD_SQL, revision_files._READ_SQL):
        assert f"organization_id = {store._BOUND_ORG}" in sql
    columns = revision_files._KEEP_SQL.split("(", 1)[1].split(")", 1)[0]
    assert "organization_id" not in columns


def test_the_flag_is_off_by_default_and_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    org = str(uuid.uuid4())
    assert type(get_settings()).model_fields["studio_draft_blobs_orgs"].default == ""
    for value, on in (("", False), ("*", True), (f"x, {org.upper()}", True),
                      (str(uuid.uuid4()), False)):
        monkeypatch.setattr(get_settings(), "studio_draft_blobs_orgs", value)
        assert studio_flags.draft_blobs_on(org) is on
        assert studio_flags.draft_blobs_on(None) is False
        assert studio_flags.draft_blobs_now() is False, "no tenant is bound"

    def broken() -> Any:
        raise RuntimeError("no settings")

    monkeypatch.setattr(studio_flags, "get_settings", broken)
    assert studio_flags.draft_blobs_on(org) is False


def test_a_marker_with_no_map_is_no_file_of_the_app() -> None:
    doc = _manifest()
    row = _full_rev(1, doc, dict(revision_files.MARKER))
    with pytest.raises(revision_files.RevisionFilesDamaged):
        _run(store.get_revision(_FakeDb(row), ANA, str(uuid.uuid4()), 1))
    latest = _latest(1, doc, dict(revision_files.MARKER))
    # The newest revision does not raise: a save must pass it. It has no files to give.
    got = _run(store._latest_revision(_FakeDb(latest), str(uuid.uuid4())))
    assert got.files is None and got.file_map == {}
    assert _run(store._with_files(_FakeDb(), str(uuid.uuid4()), got)).unreadable is True


def test_the_diff_after_a_damaged_revision_says_so_and_holds_the_cap(
        monkeypatch: pytest.MonkeyPatch) -> None:
    before = store._Latest(seq=4, manifest=_manifest(), manifest_hash="h", files=None,
                           files_sha="s", file_map={}, unreadable=True)
    said = revision_files.NO_FILE_DIFF_TEXT.format(seq=4)
    files = store._Files(APP, "", "x")
    assert _run(store._diff_from(before, _manifest(), files)) == said
    named = {**_manifest(), "name": "Other name"}
    got = _run(store._diff_from(before, named, files))
    assert got.startswith(said + "\n") and "Other name" in got and "App.tsx" not in got

    async def long(*_a: Any, **_kw: Any) -> str:
        return "y" * store.MAX_DIFF_BYTES

    monkeypatch.setattr(store.studio_child, "diff", long)
    got = _run(store._diff_from(before, named, files))
    assert got == f"{said}\n{store.DIFF_TOO_LARGE}"


def test_the_refusal_of_a_damaged_revision_is_plain_words() -> None:
    said = str(revision_files.RevisionFilesDamaged())
    assert said == revision_files.DAMAGED_TEXT
    assert not re.search(r"[0-9{}#_]|sha|hash|blob|marker", said, re.I), said
    assert "draft did not change" in said


def test_the_blobs_r8_file_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_studio_draft_blobs_r8.py" in r8_lists.must_run()
