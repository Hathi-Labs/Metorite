"""The draft files of a Studio package, the hermetic half (WS-STU G8a).

Spec: ``project-docs/specs/ai_studio_rows/G8.md``, section G8a (task 4857).
Code: ``gateway/studio/packages_store.py`` (``check_file_paths``,
``get_draft_files``, ``save_draft_files``) and the two routes of
``gateway/routes/studio/packages.py``. The R8 half, with the real gate, the
real CHECK and two orgs under FORCE RLS, is ``test_studio_draft_files_r8.py``.

**What this file holds.**

* The path rules (acceptance 3): ``test_a_bad_file_path_is_refused``.
* The limits (acceptance 4): ``test_a_draft_over_100_files_is_refused`` and
  ``test_a_draft_over_256_kib_is_refused``. The jsonb text is the binding
  unit, and the refusal code is ``limit_exceeded``.
* The secret shapes (acceptance 5): ``test_a_file_with_a_key_shape_is_refused``.
* The order of a save: the row lock and the hash first, then the gate, then
  the checks, then the write. A refusal writes nothing.
* The reads of a package do not select the files (acceptance 8), and each
  statement of the files names the bound org and the owner (R5).
* The answers of the route: 403 with the code and its sentence, and 422
  ``limit_exceeded``.

**The mutations (R7).** The build report of task 4857 lists each mutation
and the test that went red.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.studio_limits import ERROR_CODES, LIMITS
from fastapi import HTTPException
from gateway.routes.studio import packages as routes
from gateway.studio import code_right
from gateway.studio import packages_store as store

ANA = "ana@g8a.test"
PID = "0b1e9a52-3c1d-4d7e-9a43-6a3f8c2d1e01"


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def first(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class FakeDB:
    """One package row of the member, or none. Each statement and the gate
    call land in :attr:`log`, so a test reads the order."""

    def __init__(self, *, owned: bool = True, files: dict[str, str] | None = None) -> None:
        self.owned = owned
        self.files = files
        self.sha = None if files is None else _sha(files)
        self.log: list[str] = []
        self.writes: list[dict[str, Any]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        p = params or {}
        if sql == store._DRAFT_FILES_LOCK_SQL:
            self.log.append("lock")
            return _Result([(self.sha,)] if self.owned else [])
        if sql == store._DRAFT_FILES_SQL:
            self.log.append("read")
            doc = None if self.files is None else json.dumps(self.files)
            return _Result([(doc, self.sha)] if self.owned else [])
        if sql == store._DRAFT_FILES_UPDATE_SQL:
            self.log.append("write")
            self.writes.append(dict(p))
            self.files = None if p["files"] is None else json.loads(p["files"])
            self.sha = p["sha"]
            return _Result([(p["sha"],)])
        raise AssertionError(f"an unexpected statement: {sql}")


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The answer of the code-right gate, and each ``studio_held`` it got."""
    state: dict[str, Any] = {"answer": None, "held": []}

    async def fake(db: Any, member: Any, *, studio_held: bool | None) -> Any:
        db.log.append("gate")
        state["held"].append(studio_held)
        return state["answer"]

    monkeypatch.setattr(code_right, "code_refusal", fake)
    return state


def _save(db: FakeDB, files: Any, *, expected: str | None = None,
          held: bool | None = True) -> Any:
    return asyncio.run(store.save_draft_files(db, ANA, PID, files, expected_hash=expected,
                                              studio_held=held))


# ── The path rules (acceptance 3) ──────────────────────────────────────────

BAD_PATHS = [
    "", "/screens/App.tsx", "screens//App.tsx", "screens/./App.tsx", "screens/../App.tsx",
    "../App.tsx", "./App.tsx", "screens/App.tsx/", "screens\\App.tsx", "C:App.tsx",
    "c:/App.tsx", "screens/Ap\x00p.tsx", "screens/Ap\tp.tsx", "screens/Ap\x7fp.tsx",
    "screens/App.js", "screens/App.TS", "screens/App", "screens/.ts", ".tsx",
    "screens/Ap p.tsx", "screens/Äpp.tsx", "screens/App\u200b.tsx", "screens/App.tsx\n",
    "a/" * 8 + "App.tsx", "a" * 198 + ".ts",
]


@pytest.mark.parametrize("path", BAD_PATHS)
def test_a_bad_file_path_is_refused(gate: dict[str, Any], path: str) -> None:
    db = FakeDB()
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {path: "export const x = 1\n"})
    assert exc.value.paths == ["$.files"]
    assert path not in str(exc.value) or not path
    assert db.writes == []


def test_two_paths_that_differ_only_in_case_are_refused(gate: dict[str, Any]) -> None:
    db = FakeDB()
    with pytest.raises(store.PackageStoreError):
        _save(db, {"screens/App.tsx": "a", "screens/app.tsx": "b"})
    assert db.writes == []


GOOD_PATHS = ["App.tsx", "screens/Scan.tsx", "lib/door.ts", "a-b_c.d.ts",
              "/".join(["a"] * 7) + "/App.tsx", "a" * 197 + ".ts"]


def test_good_paths_pass(gate: dict[str, Any]) -> None:
    files = {p: "export {}\n" for p in GOOD_PATHS}
    assert max(p.count("/") + 1 for p in GOOD_PATHS) == store.MAX_FILE_PATH_DEPTH
    assert max(len(p) for p in GOOD_PATHS) == store.MAX_FILE_PATH_CHARS
    db = FakeDB()
    found = _save(db, files)
    assert found.files == files and found.sha256 == _sha(files)
    assert db.log == ["lock", "gate", "write"]


def test_the_path_rule_names_no_path_and_no_text() -> None:
    with pytest.raises(store.PackageStoreError) as exc:
        store.check_file_paths({"secret-name/../x.tsx": "body"})
    text = json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert "secret-name" not in text and "body" not in text


# ── The limits (acceptance 4) ──────────────────────────────────────────────


def test_a_draft_over_100_files_is_refused(gate: dict[str, Any]) -> None:
    most = LIMITS["browser"]["source_files"]
    assert most == 100
    db = FakeDB()
    with pytest.raises(store.FilesLimitExceeded) as exc:
        _save(db, {f"f{i}.ts": "x" for i in range(most + 1)})
    assert exc.value.code == "limit_exceeded"
    assert db.writes == []
    assert _save(FakeDB(), {f"f{i}.ts": "x" for i in range(most)}).sha256


def _files_of_size(size: int) -> dict[str, str]:
    """One file whose jsonb text is *size* bytes: ``{"a.ts": "x..x"}``."""
    files = {"a.ts": ""}
    files["a.ts"] = "x" * (size - len(json.dumps(files, ensure_ascii=False)))
    assert len(json.dumps(files, ensure_ascii=False).encode("utf-8")) == size
    return files


def test_a_draft_over_256_kib_is_refused(gate: dict[str, Any]) -> None:
    limit = store.MAX_FILES_BYTES
    assert limit == LIMITS["browser"]["source_bytes"] == 262144
    db = FakeDB()
    with pytest.raises(store.FilesLimitExceeded):
        _save(db, _files_of_size(limit + 1))
    assert db.writes == []
    # Text that is not ASCII counts in UTF-8 bytes, as the CHECK counts it.
    wide = {"a.ts": "é" * (limit // 2)}
    with pytest.raises(store.FilesLimitExceeded):
        _save(FakeDB(), wide)
    assert _save(FakeDB(), _files_of_size(limit)).sha256


# ── The secret shapes (acceptance 5) ───────────────────────────────────────


def test_a_file_with_a_key_shape_is_refused(gate: dict[str, Any]) -> None:
    key = "sk-" + "A1b2C3d4E5f6G7h8J9k0"
    db = FakeDB()
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {"lib/door.ts": f"const k = '{key}'\n", "App.tsx": "export {}\n"})
    text = json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert key not in text and "const k" not in text and "door" not in text
    assert exc.value.errors[0].message == store.FILE_SECRET_TEXT
    assert db.writes == []


# ── The order of a save ────────────────────────────────────────────────────


def test_the_gate_runs_under_the_lock_before_the_checks_and_the_write(
        gate: dict[str, Any]) -> None:
    gate["answer"] = "code_off"
    db = FakeDB()
    with pytest.raises(store.CodeRefused) as exc:
        _save(db, {"../bad.tsx": "x"}, held=False)
    assert exc.value.code == "code_off"
    assert db.log == ["lock", "gate"] and db.writes == []
    assert gate["held"] == [False]


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_a_gate_refusal_writes_nothing(gate: dict[str, Any], code: str) -> None:
    gate["answer"] = code
    db = FakeDB(files={"App.tsx": "old"})
    with pytest.raises(store.CodeRefused):
        _save(db, {"App.tsx": "new"}, expected=_sha({"App.tsx": "old"}))
    assert db.files == {"App.tsx": "old"} and db.writes == []


def test_a_gate_fault_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real gate on a session whose read fails: ``code_off``, never None."""

    class Broken(FakeDB):
        async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
            if "org_settings" in str(stmt):
                raise RuntimeError("the database went away")
            return await super().execute(stmt, params)

        def begin_nested(self) -> Any:
            import contextlib

            @contextlib.asynccontextmanager
            async def nested() -> Any:
                yield self
            return nested()

    db = Broken()
    with pytest.raises(store.CodeRefused) as exc:
        _save(db, {"App.tsx": "x"})
    assert exc.value.code == "code_off" and db.writes == []
    found = asyncio.run(store.get_draft_files(Broken(), ANA, PID, studio_held=True))
    assert found is not None and found.writable is False and found.refusal == "code_off"


def test_a_stale_hash_is_refused_before_the_gate(gate: dict[str, Any]) -> None:
    db = FakeDB(files={"App.tsx": "old"})
    for stale in (None, "0" * 64):
        with pytest.raises(store.DraftChanged):
            _save(db, {"App.tsx": "new"}, expected=stale)
    assert db.log == ["lock", "lock"] and db.writes == []
    # A draft with no files takes no based_on, and refuses a hash.
    empty = FakeDB()
    with pytest.raises(store.DraftChanged):
        _save(empty, {"App.tsx": "new"}, expected=_sha({"App.tsx": "x"}))


def test_the_store_computes_the_hash_and_an_empty_map_clears(gate: dict[str, Any]) -> None:
    db = FakeDB()
    first = _save(db, {"App.tsx": "x"})
    assert db.writes[-1]["sha"] == first.sha256 == _sha({"App.tsx": "x"})
    cleared = _save(db, {}, expected=first.sha256)
    assert cleared.files == {} and cleared.sha256 is None
    assert db.writes[-1]["files"] is None and db.writes[-1]["sha"] is None


def test_a_package_of_another_member_answers_none(gate: dict[str, Any]) -> None:
    db = FakeDB(owned=False)
    assert _save(db, {"App.tsx": "x"}) is None
    assert asyncio.run(store.get_draft_files(db, ANA, PID, studio_held=True)) is None
    assert "gate" not in db.log and db.writes == []


def test_get_answers_writable_false_and_the_code(gate: dict[str, Any]) -> None:
    files = {"screens/Scan.tsx": "export {}\n"}
    gate["answer"] = "code_paused"
    found = asyncio.run(store.get_draft_files(FakeDB(files=files), ANA, PID, studio_held=True))
    assert (found.files, found.sha256, found.writable, found.refusal) == (
        files, _sha(files), False, "code_paused")
    gate["answer"] = None
    found = asyncio.run(store.get_draft_files(FakeDB(files=files), ANA, PID, studio_held=True))
    assert found.writable is True and found.refusal is None


# ── Acceptance 8 and R5: the statements ────────────────────────────────────


def test_the_package_reads_do_not_select_the_draft_files() -> None:
    for name in ("_PACKAGE_COLUMNS", "_GET_SQL", "_LIST_SQL", "_SUMMARY_SQL", "_UPDATE_SQL",
                 "_CREATE_SQL", "_ADMIN_GET_SQL"):
        assert "draft_files" not in getattr(store, name), name
    readers = sorted(n for n in vars(store) if n.endswith("_SQL")
                     and isinstance(getattr(store, n), str) and "draft_files" in getattr(store, n))
    assert readers == ["_DRAFT_FILES_LOCK_SQL", "_DRAFT_FILES_SQL", "_DRAFT_FILES_UPDATE_SQL"]


def test_each_draft_files_statement_names_the_bound_org_and_the_owner() -> None:
    for name in ("_DRAFT_FILES_SQL", "_DRAFT_FILES_LOCK_SQL", "_DRAFT_FILES_UPDATE_SQL"):
        sql = getattr(store, name)
        assert f"organization_id = {store._BOUND_ORG}" in sql, name
        assert "owner_email = :m" in sql and "format = 'manifest'" in sql, name
    assert store._DRAFT_FILES_LOCK_SQL.endswith("FOR UPDATE")


# ── The answers of the route ───────────────────────────────────────────────


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_a_gate_refusal_is_403_with_the_code_and_its_sentence(code: str) -> None:
    with pytest.raises(HTTPException) as exc, routes._store_errors():
        raise store.CodeRefused(code)
    assert exc.value.status_code == 403
    assert exc.value.detail == {"code": code, "message": ERROR_CODES[code]}


def test_a_draft_over_the_limits_is_422_limit_exceeded() -> None:
    with pytest.raises(HTTPException) as exc, routes._store_errors():
        raise store.FilesLimitExceeded("limit_exceeded")
    assert exc.value.status_code == 422
    assert exc.value.detail["code"] == "limit_exceeded"
    assert exc.value.detail["message"] == ERROR_CODES["limit_exceeded"]


def test_the_file_routes_sit_beside_the_draft_save_and_not_in_files_py() -> None:
    paths = {(sorted(r.methods)[0], r.path) for r in routes.router.routes
             if getattr(r, "endpoint", None) in (routes.get_draft_files, routes.save_draft_files)}
    assert paths == {("GET", "/studio/packages/{package_id}/files"),
                     ("PUT", "/studio/packages/{package_id}/files")}
