"""A module in the draft of a Studio package, the hermetic half (WS-STU CE-3a).

Spec: ``project-docs/specs/ai_studio_rows/CE-3.md``, section CE-3a (task 4957).
Code: ``acb_common/studio_paths.py`` (``is_module_path``, ``check_file_paths``,
PUB-2a), ``gateway/studio/packages_store.py`` (``merge_module_files``,
``save_draft_files``) and the
file route of ``gateway/routes/studio/packages.py``. The R8 half, with the
real gate, the real revisions and two orgs under FORCE RLS, is
``test_studio_module_merge_r8.py``. The shared path cases are
``tests/fixtures/studio_file_path_cases.json``.

**What this file holds.**

* ``MODULE_FILES`` of ``studio_paths`` equals ``PACKAGE_FILES`` of the build (R7).
* The merge: the order of its steps, a fresh and a stale ``based_on``, a bad
  name, a sixth file, a missing file, the size cap, a stored tool and a
  package of another member. Each refusal writes nothing.
* A member save: a change, an add or a drop of a module file is refused, and
  so is an empty map on a draft that holds a module. A save that keeps each
  module file byte-equal passes.
* The route answers 409 ``module_read_only``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_skills import studio_child
from fastapi import HTTPException
from gateway.routes.studio import packages as routes
from gateway.studio import code_right
from gateway.studio import packages_store as store

ANA = "ana@ce3a.test"
PID = "0b1e9a52-3c1d-4d7e-9a43-6a3f8c2d1e01"

UI = {"screens/App.tsx": "export default function App() { return null }\n",
      "lib/util.ts": "export const one = 1\n"}
MODULE = {"SKILL.md": "# Count\n", "tool.json": "{\"name\": \"count\"}",
          "main.py": "print(1)\n", "requirements.lock": "", "smoke.json": "{}"}


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _under(name: str, files: dict[str, str]) -> dict[str, str]:
    return {f"modules/{name}/{k}": v for k, v in files.items()}


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def first(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class FakeDB:
    """One package row of the member, or none. Each statement and the gate
    call land in :attr:`log`. *live* is the paths of the live version, or
    None for no live version."""

    def __init__(self, *, owned: bool = True, files: dict[str, str] | None = None,
                 live: list[str] | None = None) -> None:
        self.owned = owned
        self.files = files
        self.sha = None if files is None else _sha(files)
        self.live = live
        self.log: list[str] = []
        self.writes: list[dict[str, Any]] = []

    def _doc(self) -> str | None:
        return None if self.files is None else json.dumps(self.files)

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        p = params or {}
        if sql == store._GET_SQL + " FOR UPDATE":
            self.log.append("package")
            row = (PID, "s", "n", "", ANA, "private", "draft", "{}",
                   None if self.live is None else 1, None, None, None, None)
            return _Result([row] if self.owned else [])
        if sql == store._VERSION_FILE_PATHS_SQL:
            self.log.append("live")
            return _Result([(self.live,)])
        if sql == store._DRAFT_FILES_LOCK_SQL:
            self.log.append("lock")
            return _Result([(self.sha, "{}", self._doc())] if self.owned else [])
        if sql == store._DRAFT_FILES_SQL:
            self.log.append("read")
            return _Result([(self._doc(), self.sha)] if self.owned else [])
        if sql == store._DRAFT_FILES_UPDATE_SQL:
            self.log.append("write")
            self.writes.append(dict(p))
            self.files = None if p["files"] is None else json.loads(p["files"])
            self.sha = p["sha"]
            return _Result([(p["sha"],)])
        raise AssertionError(f"an unexpected statement: {sql}")


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The answer of the code-right gate. The revision of a save is recorded,
    not written: ``test_studio_draft_revisions.py`` and the R8 half hold it."""
    state: dict[str, Any] = {"answer": None, "revisions": []}

    async def fake(db: Any, member: Any, *, studio_held: bool | None) -> Any:
        db.log.append("gate")
        return state["answer"]

    async def record(db: Any, m: str, pid: str, *args: Any, **kwargs: Any) -> None:
        db.log.append("revision")
        state["revisions"].append((args[3], kwargs["files"].doc))

    monkeypatch.setattr(code_right, "code_refusal", fake)
    monkeypatch.setattr(store, "_record_save", record)
    return state


def _merge(db: FakeDB, name: Any = "count", files: Any = None, *,
           based_on: str | None = None) -> Any:
    return asyncio.run(store.merge_module_files(
        db, ANA, PID, name, MODULE if files is None else files, based_on=based_on,
        studio_held=True))


def _save(db: FakeDB, files: Any, *, expected: str | None) -> Any:
    return asyncio.run(store.save_draft_files(db, ANA, PID, files, author=store.NO_HISTORY,
                                              expected_hash=expected, studio_held=True))


# ── The one list of the five files ─────────────────────────────────────────


def test_the_module_files_are_the_package_files() -> None:
    """R7 fence of CE-3a decision 1. ``acb_common.studio_paths`` keeps a copy
    of the five names, because ``acb_common`` does not import ``acb_skills``
    (PUB-2a). The store reads that one copy."""
    from acb_common import studio_paths
    from acb_skills.user_tool_build import PACKAGE_FILES

    assert studio_paths.MODULE_FILES == PACKAGE_FILES
    assert store.MODULE_FILES is studio_paths.MODULE_FILES


def test_a_member_save_of_a_ts_file_under_modules_is_refused(gate: dict[str, Any]) -> None:
    """Only module files live under ``modules/``: a TS file there is refused,
    with the module sentence, beside a module or alone."""
    for files in ({**WITH_MODULE, "modules/count/helper.ts": "export const a = 1\n"},
                  {**WITH_MODULE, "modules/util.ts": "export const a = 1\n"}):
        db = FakeDB(files=WITH_MODULE)
        with pytest.raises(store.PackageStoreError) as exc:
            _save(db, files, expected=_sha(WITH_MODULE))
        assert exc.value.errors[0].message == store.MODULE_PATH_TEXT
        assert db.writes == []


def test_is_module_path() -> None:
    from acb_common import studio_paths

    assert store.is_module_path is studio_paths.is_module_path
    for good in ("modules/count/main.py", "modules/a/SKILL.md", "modules/a_1/smoke.json",
                 "modules/" + "a" * 40 + "/tool.json"):
        assert store.is_module_path(good), good
    for bad in ("tool.json", "modules/main.py", "modules/count/src/main.py",
                "modules/Count/main.py", "modules/1a/main.py", "modules/count/extra.py",
                "modules/count/skill.md", "Modules/count/main.py",
                "modules/" + "a" * 41 + "/tool.json", "modules/count/App.tsx",
                "modules/con/main.py", "modules/com1/main.py", "modules/nul/smoke.json",
                None, 5):
        assert not store.is_module_path(bad), bad


# ── The merge ──────────────────────────────────────────────────────────────


def test_a_merge_writes_the_module_and_keeps_every_other_file(gate: dict[str, Any]) -> None:
    other = _under("other", {**MODULE, "main.py": "print(2)\n"})
    old = _under("count", {**MODULE, "main.py": "print(0)\n"})
    stored = {**UI, **other, **old}
    db = FakeDB(files=stored)
    got = _merge(db, based_on=_sha(stored))
    want = {**UI, **other, **_under("count", MODULE)}
    assert got.files == want and db.files == want
    assert got.sha256 == _sha(want)
    assert db.log == ["package", "read", "lock", "gate", "write", "revision"]
    assert gate["revisions"] == [(store.MIRA_AUTHOR, want)]


def test_a_merge_into_a_draft_with_no_files_takes_none(gate: dict[str, Any]) -> None:
    db = FakeDB()
    got = _merge(db, based_on=None)
    assert got.files == _under("count", MODULE)


def test_a_stale_based_on_writes_nothing(gate: dict[str, Any]) -> None:
    db = FakeDB(files=UI)
    for stale in (None, _sha({}), "0" * 64):
        with pytest.raises(store.DraftChanged):
            _merge(db, based_on=stale)
    assert db.writes == [] and gate["revisions"] == []
    assert "gate" not in db.log


@pytest.mark.parametrize("name", ["Count", "1count", "count-x", "a" * 41, "", None, 5,
                                  "count/x", "con.x", "con", "nul", "com1", "lpt9", "aux"])
def test_a_bad_module_name_is_refused_before_any_statement(gate: dict[str, Any],
                                                           name: Any) -> None:
    db = FakeDB(files=UI)
    with pytest.raises(store.PackageStoreError) as exc:
        _merge(db, name, based_on=_sha(UI))
    assert exc.value.errors[0].message == store.MODULE_PATH_TEXT
    assert db.log == []


@pytest.mark.parametrize("files", [
    {**MODULE, "extra.py": "x"}, {k: v for k, v in MODULE.items() if k != "smoke.json"},
    {**MODULE, "main.py": 5}, [], "main.py", None, {}])
def test_a_bad_module_map_is_refused_before_any_statement(gate: dict[str, Any],
                                                          files: Any) -> None:
    db = FakeDB(files=UI)
    with pytest.raises(store.PackageStoreError):
        asyncio.run(store.merge_module_files(db, ANA, PID, "count", files,
                                             based_on=_sha(UI), studio_held=True))
    assert db.log == []


def test_a_merge_past_the_cap_writes_nothing(gate: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """A module under the cap of one package still fails when the draft holds
    UI files, because the cap binds the whole draft (CE-3a decision 3)."""
    # The size is of the check here. ``test_studio_child.py`` holds the child (STU-ISO-1).
    monkeypatch.setattr(studio_child, "CHILD_AT", 1 << 40)
    big = {"screens/App.tsx": "x" * (store.MAX_FILES_BYTES - 1000)}
    db = FakeDB(files=big)
    with pytest.raises((store.PackageStoreError, store.FilesLimitExceeded)):
        _merge(db, files={**MODULE, "main.py": "y" * 2000}, based_on=_sha(big))
    assert db.writes == [] and gate["revisions"] == []


def test_a_merge_into_a_stored_tool_is_refused(gate: dict[str, Any]) -> None:
    db = FakeDB(files=None, live=list(MODULE))
    with pytest.raises(store.ToolPublishRefused) as exc:
        _merge(db, based_on=None)
    assert str(exc.value) == store.TOOL_MODULE_REFUSED_TEXT
    assert db.writes == []


def test_a_merge_after_a_screen_version_goes_on(gate: dict[str, Any]) -> None:
    db = FakeDB(files=UI, live=list(UI))
    assert _merge(db, based_on=_sha(UI)) is not None


def test_a_merge_into_a_package_of_another_member_answers_none(gate: dict[str, Any]) -> None:
    db = FakeDB(owned=False, files=UI)
    assert _merge(db, based_on=_sha(UI)) is None
    assert db.writes == []


def test_the_gate_refuses_a_merge(gate: dict[str, Any]) -> None:
    gate["answer"] = "code_off"
    db = FakeDB(files=UI)
    with pytest.raises(store.CodeRefused):
        _merge(db, based_on=_sha(UI))
    assert db.writes == []


# ── A member save keeps each module ────────────────────────────────────────

WITH_MODULE = {**UI, **_under("count", MODULE)}


@pytest.mark.parametrize("files", [
    {**WITH_MODULE, "modules/count/main.py": "print(9)\n"},
    {**WITH_MODULE, **_under("new", MODULE)},
    {k: v for k, v in WITH_MODULE.items() if k != "modules/count/smoke.json"},
    UI,
    {},
], ids=["change", "add", "drop one", "drop all", "empty map"])
def test_a_member_save_that_touches_a_module_is_refused(gate: dict[str, Any],
                                                        files: dict[str, str]) -> None:
    db = FakeDB(files=WITH_MODULE)
    with pytest.raises(store.ModuleReadOnly) as exc:
        _save(db, files, expected=_sha(WITH_MODULE))
    assert exc.value.code == store.MODULE_READ_ONLY == "module_read_only"
    assert db.writes == [] and "gate" not in db.log


def test_a_member_cannot_add_a_module_to_a_draft_with_none(gate: dict[str, Any]) -> None:
    db = FakeDB(files=UI)
    with pytest.raises(store.ModuleReadOnly):
        _save(db, {**UI, **_under("count", MODULE)}, expected=_sha(UI))
    db = FakeDB()
    with pytest.raises(store.ModuleReadOnly):
        _save(db, _under("count", MODULE), expected=None)
    assert db.writes == []


def test_a_member_save_that_keeps_each_module_passes(gate: dict[str, Any]) -> None:
    db = FakeDB(files=WITH_MODULE)
    after = {**WITH_MODULE, "screens/App.tsx": "export default function App() { return 1 }\n",
             "lib/more.ts": "export const a = 1\n"}
    got = _save(db, after, expected=_sha(WITH_MODULE))
    assert got.files == after and db.files == after


def test_the_route_answers_409_module_read_only() -> None:
    with pytest.raises(HTTPException) as exc, routes._store_errors():
        raise store.ModuleReadOnly(store.MODULE_READ_ONLY_TEXT)
    assert exc.value.status_code == 409
    assert exc.value.detail == {"code": "module_read_only",
                                "message": store.MODULE_READ_ONLY_TEXT}


# ── Publish keeps a module as inert source ─────────────────────────────────


def test_a_module_is_a_screen_file_and_never_a_tool() -> None:
    paths = list(WITH_MODULE)
    assert not store.is_tool_version(paths) and store.holds_screen_files(paths)
    only = _under("count", MODULE)
    assert not store.is_tool_version(only) and store.holds_screen_files(only)
    assert store._tool_files(json.dumps(only), "x") == (None, None)
