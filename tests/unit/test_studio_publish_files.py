"""The publish and the rollback of the draft files, the hermetic half (WS-STU G8b).

Spec: ``project-docs/specs/ai_studio_rows/G8.md``, section G8b (task 4858).
Code: ``gateway/studio/packages_store.py`` (``publish_version``, ``rollback``,
``is_tool_version``, ``holds_screen_files``, ``runnable_tool_files`` and
``approve_version``) and ``_publish_draft`` of
``gateway/routes/studio/packages.py``. The R8 half, with the real gate, the
real trigger of 534 and two orgs under FORCE RLS, is
``test_studio_publish_files_r8.py``.

**What this file holds.**

* The order of a publish of draft files: the row lock, the read of the draft
  files, the hash, the gate, the checks, the tool rule, then the INSERT. A
  refusal writes nothing (acceptance 2, 4 and 7).
* A publish with no draft files never calls the gate (acceptance 3).
* The one predicate of a tool version (decision 3), and the read of a stored
  tool that ignores a version of TS files.
* The rollback of the draft files (acceptance 6).
* The approve of a version with TS files fails closed (decision 5), and so
  does the request of it (G8b review, P3).
* A publish of draft files that names no hash is refused (G8b review, P2).

**The mutations (R7).** The build report of task 4858 lists each mutation
and the test that went red.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from gateway.routes.studio import packages as routes
from gateway.studio import code_right
from gateway.studio import packages_store as store

ANA = "ana@g8b.test"
PID = "6f0c1d2e-3a4b-4c5d-8e9f-0a1b2c3d4e5f"

MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "quotes", "name": "Quotes", "purpose": "Write quotes from the price list.",
    "objects": [{"name": "quote", "fields": [{"key": "customer", "type": "text"}]}],
    "actions": [{"id": "set_customer", "uses": "object:quote.update",
                 "set": {"customer": "x"}}],
    "views": [{"id": "list", "block": "table", "source": {"object": "quote"},
               "columns": ["customer"]}],
}
SCREEN = {"screens/App.tsx": "export default function App() { return null }\n",
          "lib/util.ts": "export const one = 1\n"}
TOOL = {"SKILL.md": "# Count\n", "tool.json": "{}", "main.py": "print(1)\n",
        "requirements.lock": "", "smoke.json": "{}"}


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def first(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def all(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def scalar(self) -> Any:
        return self._rows[0][0] if self._rows else None


class FakeDB:
    """One package of the member, with its draft files and its versions. Each
    statement and each gate call land in :attr:`log`, so a test reads the
    order. :attr:`writes` holds each INSERT and UPDATE."""

    def __init__(self, *, draft: dict[str, str] | None = None, live: int | None = None,
                 versions: dict[int, dict[str, str] | None] | None = None,
                 review: str = "pending") -> None:
        self.draft = None if draft is None else dict(draft)
        self.draft_sha = None if draft is None else _sha(draft)
        self.live = live
        self.versions = dict(versions or {})
        self.review = review
        self.log: list[str] = []
        self.writes: list[tuple[str, dict[str, Any]]] = []

    def _paths(self, v: int) -> _Result:
        if v not in self.versions:
            return _Result([])
        files = self.versions[v]
        return _Result([(None if files is None else list(files),)])

    def _version_row(self, v: int, review: str = "auto") -> tuple[Any, ...]:
        return (PID, v, json.dumps(MANIFEST), "a" * 64, "", ANA, datetime.now(UTC), review)

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        p = dict(params or {})
        now = datetime.now(UTC)
        if sql == store._GET_SQL + " FOR UPDATE":
            self.log.append("lock")
            return _Result([(PID, "quotes-1", "Quotes", "", ANA, "private", "live",
                             json.dumps(MANIFEST), self.live, now, now, None, None)])
        if sql == store._DRAFT_FILES_SQL:
            self.log.append("draft")
            doc = None if self.draft is None else json.dumps(self.draft)
            return _Result([(doc, self.draft_sha)])
        if sql == store._VERSION_FILE_PATHS_SQL:
            self.log.append(f"paths:{p['v']}")
            return self._paths(p["v"])
        if sql == store._ROLLBACK_TARGET_FILES_SQL:
            self.log.append(f"target:{p['v']}")
            if p["v"] not in self.versions:
                return _Result([])
            files = self.versions[p["v"]]
            return _Result([(None, None) if files is None else (json.dumps(files), _sha(files))])
        if sql == store._VERSION_GET_SQL:
            self.log.append("get_version")
            return _Result([self._version_row(p["v"])] if p["v"] in self.versions else [])
        if sql in (store._VERSION_INSERT_SQL, store._VERSION_COPY_SQL):
            self.log.append("insert")
            self.writes.append((sql, p))
            n = 1 + max(self.versions, default=0)
            if sql == store._VERSION_COPY_SQL:
                self.versions[n] = self.versions[p["from_v"]]
            else:
                self.versions[n] = None if p["files"] is None else json.loads(p["files"])
            return _Result([self._version_row(n)])
        if sql == store._DRAFT_FILES_ROLLBACK_SQL:
            self.log.append("draft_rollback")
            self.writes.append((sql, p))
            files = self.versions[p["from_v"]]
            self.draft = None if files is None else dict(files)
            self.draft_sha = None if files is None else _sha(files)
            return _Result([])
        if sql == store._REVIEW_MOVE_SQL:
            self.log.append("review_move")
            self.writes.append((sql, p))
            return _Result([self._version_row(p["v"], p["to"])])
        if sql.lstrip().startswith(("UPDATE", "INSERT")):
            self.log.append(sql.split()[0].lower() + ":" + sql.split()[2 if sql.startswith(
                "INSERT") else 1])
            self.writes.append((sql, p))
            return _Result([])
        if sql == store._REVIEW_READ_SQL:
            self.log.append("review_read")
            return _Result([(p["v"], "pub@g8b.test", self.review, ANA)])
        if sql == store._REVIEW_FILE_PATHS_SQL:
            self.log.append("review_paths")
            return self._paths(p["v"])
        # STU-CF-1a: a reject locks the package row first. Its row is not read.
        if sql in (store._REVIEW_REQUESTER_SQL, store._REVIEW_APP_LOCK_SQL):
            return _Result([(ANA,)])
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


def _publish(db: FakeDB, **kw: Any) -> Any:
    kw.setdefault("studio_held", True)
    # The fake holds no draft revision (G17). test_studio_publish_files_r8.py
    # publishes with the default, and there a publish names its revision.
    kw.setdefault("name_revision", False)
    return asyncio.run(store.publish_version(db, ANA, PID, "Notes.", catalog={}, **kw))


def _rollback(db: FakeDB, version: int, held: bool | None = True) -> Any:
    return asyncio.run(store.rollback(db, ANA, PID, version, catalog={},
                                      author=store.NO_HISTORY, studio_held=held))


# ── Acceptance 1: the draft files reach the version ────────────────────────


def test_a_publish_copies_the_draft_files_into_the_version(gate: dict[str, Any]) -> None:
    db = FakeDB(draft=SCREEN)
    ver = _publish(db, files_expected_hash=_sha(SCREEN))
    assert ver is not None and ver.review_status == "auto"
    assert db.log == ["lock", "draft", "gate", "insert", "update:apps", "insert:app_audit"]
    sql, params = db.writes[0]
    assert sql == store._VERSION_INSERT_SQL and "'auto'" in sql
    assert json.loads(params["files"]) == SCREEN
    assert params["files_sha"] == _sha(SCREEN) == db.draft_sha
    assert gate["held"] == [True]


def test_the_draft_read_and_the_gate_run_under_the_row_lock(gate: dict[str, Any]) -> None:
    db = FakeDB(draft=SCREEN, live=1, versions={1: None})
    _publish(db, files_expected_hash=_sha(SCREEN))
    assert db.log[:5] == ["lock", "draft", "gate", "paths:1", "insert"]


# ── Acceptance 2: the gate refuses ─────────────────────────────────────────


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_a_gate_refusal_writes_no_version(gate: dict[str, Any], code: str) -> None:
    gate["answer"] = code
    db = FakeDB(draft=SCREEN, live=1, versions={1: None})
    with pytest.raises(store.CodeRefused) as exc:
        _publish(db, studio_held=False, files_expected_hash=_sha(SCREEN))
    assert exc.value.code == code
    assert db.writes == [] and db.log == ["lock", "draft", "gate"]
    assert gate["held"] == [False]


def test_a_missing_feature_answer_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real gate with ``studio_held=None``: never a pass, so a caller that
    forgets to ask the resolver cannot publish code. With ``True`` the same
    listed member publishes (the control)."""
    import contextlib

    async def setting(db: Any) -> Any:
        return code_right.CodeSetting(writers=(ANA,))

    class GateDB(FakeDB):
        async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
            if str(stmt) == code_right._BOUND_ORG_SQL:
                return _Result([(str(uuid.uuid4()),)])
            return await super().execute(stmt, params)

        def begin_nested(self) -> Any:
            @contextlib.asynccontextmanager
            async def nested() -> Any:
                yield self
            return nested()

    monkeypatch.setattr(code_right, "read_setting", setting)
    db = GateDB(draft=SCREEN)
    with pytest.raises(store.CodeRefused) as exc:
        asyncio.run(store.publish_version(db, ANA, PID, "", catalog={},
                                          files_expected_hash=_sha(SCREEN)))
    assert exc.value.code == "code_off" and db.writes == []
    ok = GateDB(draft=SCREEN)
    assert asyncio.run(store.publish_version(ok, ANA, PID, "", catalog={},
                                             files_expected_hash=_sha(SCREEN),
                                             studio_held=True,
                                             name_revision=False)) is not None


# ── Acceptance 3: no draft files, no gate ──────────────────────────────────


@pytest.mark.parametrize("held", [None, False, True])
def test_a_publish_with_no_draft_files_never_calls_the_gate(
        gate: dict[str, Any], held: bool | None) -> None:
    gate["answer"] = "code_off"
    db = FakeDB()
    ver = _publish(db, studio_held=held)
    assert ver is not None
    assert "gate" not in db.log and gate["held"] == []
    assert db.writes[0][1]["files"] is None and db.writes[0][1]["files_sha"] is None


def test_an_explicit_files_argument_reads_no_draft_and_no_gate(gate: dict[str, Any]) -> None:
    gate["answer"] = "code_off"
    db = FakeDB(draft=SCREEN)
    _publish(db, files=TOOL)
    assert "draft" not in db.log and "gate" not in db.log
    assert json.loads(db.writes[0][1]["files"]) == TOOL


# ── Acceptance 4 and 5: the tool rule ──────────────────────────────────────


def test_a_draft_with_files_onto_a_stored_tool_is_refused(gate: dict[str, Any]) -> None:
    db = FakeDB(draft=SCREEN, live=1, versions={1: TOOL})
    with pytest.raises(store.ToolPublishRefused):
        _publish(db, files_expected_hash=_sha(SCREEN))
    assert db.writes == [] and db.log == ["lock", "draft", "gate", "paths:1"]


def test_a_manifest_publish_after_a_ts_version_stores_null_files(gate: dict[str, Any]) -> None:
    db = FakeDB(live=1, versions={1: SCREEN})
    assert _publish(db) is not None
    assert (db.writes[0][1]["files"], db.writes[0][1]["files_sha"]) == (None, None)
    tool = FakeDB(live=1, versions={1: TOOL})
    with pytest.raises(store.ToolPublishRefused):
        _publish(tool)
    assert tool.writes == []


def test_is_tool_version_is_the_one_predicate() -> None:
    assert store.TOOL_MARKER == "tool.json"
    assert store.is_tool_version(TOOL) and store.is_tool_version(list(TOOL))
    for not_tool in (None, {}, [], SCREEN, list(SCREEN), "tool.json", b"tool.json",
                     {"a/tool.json": "x"}, 5):
        assert not store.is_tool_version(not_tool), not_tool
    assert store.holds_screen_files(SCREEN) and store.holds_screen_files(list(SCREEN))
    for no_screen in (None, {}, [], TOOL, list(TOOL), "screens/App.tsx", 5):
        assert not store.holds_screen_files(no_screen), no_screen
    # A draft path can never be the marker, so a TS version is never a tool.
    with pytest.raises(store.PackageStoreError):
        store.check_draft_files({"tool.json": "{}"})


def test_runnable_tool_files_ignores_a_version_that_is_not_a_tool() -> None:
    class LiveDB:
        def __init__(self, files: Any) -> None:
            self.files = files

        async def execute(self, stmt: Any, params: Any = None) -> _Result:
            assert str(stmt) == store._LIVE_FILES_SQL
            doc = None if self.files is None else json.dumps(self.files)
            sha = None if self.files is None else _sha(self.files)
            return _Result([(PID, "live", False, 2, doc, sha)])

    screen = asyncio.run(store.runnable_tool_files(LiveDB(SCREEN), ANA, PID))
    assert screen is not None and screen.version == 2
    assert (screen.files, screen.files_sha256) == (None, None)
    tool = asyncio.run(store.runnable_tool_files(LiveDB(TOOL), ANA, PID))
    assert tool is not None and tool.files == TOOL and tool.files_sha256 == _sha(TOOL)


# ── The checks run again at publish ────────────────────────────────────────


@pytest.mark.parametrize("draft", [
    {"../App.tsx": "x"},
    {"lib/conf.ts": "export const k = 'sk-" + "A1b2C3d4E5f6G7h8J9k0" + "'\n"},
    {f"f{i}.ts": "x" for i in range(2001)},
])
def test_a_stored_draft_that_fails_a_check_is_refused_at_publish(
        gate: dict[str, Any], draft: dict[str, str]) -> None:
    """A draft that reached the column some other way (a direct write) still
    meets the path rules, the key shapes and the limits at publish."""
    db = FakeDB(draft=draft)
    with pytest.raises((store.PackageStoreError, store.FilesLimitExceeded)) as exc:
        _publish(db, files_expected_hash=_sha(draft))
    assert db.writes == []
    assert "A1b2C3" not in str(exc.value)


# ── Acceptance 7: the hash of the draft files ──────────────────────────────


def test_a_stale_files_based_on_is_refused_before_the_gate(gate: dict[str, Any]) -> None:
    db = FakeDB(draft=SCREEN)
    for stale in ("0" * 64, _sha({"a.ts": "x"})):
        with pytest.raises(store.DraftChanged):
            _publish(db, files_expected_hash=stale)
    empty = FakeDB()
    with pytest.raises(store.DraftChanged):
        _publish(empty, files_expected_hash=_sha(SCREEN))
    assert "gate" not in db.log + empty.log and db.writes == empty.writes == []
    assert _publish(db, files_expected_hash=_sha(SCREEN)) is not None
    assert _publish(FakeDB(), files_expected_hash=None) is not None


@pytest.mark.parametrize("held", [None, False, True])
def test_a_publish_of_draft_files_that_names_no_hash_is_refused(
        gate: dict[str, Any], held: bool | None) -> None:
    """The strict rule of the save, at the publish (G8b review, P2). A
    publish with no ``files_based_on`` never copies the draft files: 409
    ``draft_changed`` with its own sentence, before the gate, and nothing
    is written. The chat publish sends no hash, so it fails closed."""
    db = FakeDB(draft=SCREEN, live=1, versions={1: None})
    with pytest.raises(store.DraftFilesUnnamed) as exc:
        _publish(db, studio_held=held)
    assert str(exc.value) == store.DRAFT_FILES_UNNAMED_TEXT
    assert db.log == ["lock", "draft"] and db.writes == [] and gate["held"] == []
    with pytest.raises(HTTPException) as answer, routes._store_errors():
        raise exc.value
    assert answer.value.status_code == 409
    # G16a, task 4887: the reason tells this 409 from a race.
    assert answer.value.detail == {"code": "draft_changed", "reason": "files_unnamed",
                                   "message": store.DRAFT_FILES_UNNAMED_TEXT}
    # The control: the same draft with its hash publishes the files.
    ok = FakeDB(draft=SCREEN, live=1, versions={1: None})
    assert _publish(ok, files_expected_hash=_sha(SCREEN)) is not None
    assert json.loads(ok.writes[0][1]["files"]) == SCREEN


def test_a_draft_changed_and_a_code_refusal_map_to_their_answers() -> None:
    with pytest.raises(HTTPException) as exc, routes._store_errors():
        raise store.DraftChanged(store.DRAFT_CHANGED_TEXT)
    assert exc.value.status_code == 409 and exc.value.detail == {
        "code": "draft_changed", "message": store.DRAFT_CHANGED_TEXT}, "a race has no reason"
    with pytest.raises(HTTPException) as refused, routes._store_errors():
        raise store.CodeRefused("code_paused")
    assert refused.value.status_code == 403 and refused.value.detail["code"] == "code_paused"


# ── Acceptance 6: the rollback ─────────────────────────────────────────────


def test_a_rollback_to_a_ts_version_writes_the_files_back(gate: dict[str, Any]) -> None:
    db = FakeDB(live=2, versions={1: SCREEN, 2: None})
    new = _rollback(db, 1)
    assert new is not None and new.version == 3
    assert db.log == ["lock", "get_version", "paths:1", "gate", "target:1", "insert",
                      "update:apps", "draft_rollback", "insert:app_audit"]
    params = next(w[1] for w in db.writes if w[0] == store._DRAFT_FILES_ROLLBACK_SQL)
    assert params == {"m": ANA, "id": PID, "from_v": 1}, "no file or hash from a caller"
    assert (db.draft, db.draft_sha) == (SCREEN, _sha(SCREEN))


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_a_rollback_to_a_ts_version_is_refused_by_the_gate(
        gate: dict[str, Any], code: str) -> None:
    gate["answer"] = code
    db = FakeDB(draft={"a.ts": "keep"}, live=2, versions={1: SCREEN, 2: None})
    with pytest.raises(store.CodeRefused):
        _rollback(db, 1, held=False)
    assert db.writes == [] and db.draft == {"a.ts": "keep"}
    assert db.log == ["lock", "get_version", "paths:1", "gate"]


def test_a_rollback_to_a_version_with_no_files_clears_the_draft(gate: dict[str, Any]) -> None:
    gate["answer"] = "code_off"
    db = FakeDB(draft=SCREEN, live=2, versions={1: None, 2: SCREEN})
    assert _rollback(db, 1, held=False) is not None
    assert "gate" not in db.log and "draft_rollback" in db.log
    assert (db.draft, db.draft_sha) == (None, None)


def test_a_rollback_to_a_tool_version_leaves_the_draft_files(gate: dict[str, Any]) -> None:
    gate["answer"] = "code_off"
    db = FakeDB(draft=SCREEN, live=2, versions={1: TOOL, 2: None})
    assert _rollback(db, 1, held=False) is not None
    assert "gate" not in db.log and "draft_rollback" not in db.log
    assert db.draft == SCREEN


def test_the_rollback_statement_takes_the_files_from_the_version_in_sql() -> None:
    sql = store._DRAFT_FILES_ROLLBACK_SQL
    assert "draft_files = (SELECT s.files FROM app_versions s" in sql
    assert "draft_files_sha256 = (SELECT s.files_sha256 FROM app_versions s" in sql
    assert sql.count("s.version = :from_v") == 2
    assert sql.count(f"s.organization_id = {store._BOUND_ORG}") == 2
    assert ":files" not in sql and ":sha" not in sql


# ── Decision 5: no approval of a TS version yet ────────────────────────────


def _approve(db: FakeDB) -> Any:
    return asyncio.run(store.approve_version(db, "boss@g8b.test", PID, 1, can_publish=True))


def test_an_approve_of_a_ts_version_fails_closed() -> None:
    db = FakeDB(versions={1: SCREEN})
    with pytest.raises(store.ApprovalConflict) as exc:
        _approve(db)
    assert str(exc.value) == store.SCREEN_REVIEW_WAITS and exc.value.current == "pending"
    assert db.writes == [] and db.log == ["review_read", "review_paths"]
    with pytest.raises(HTTPException) as answer, routes._review_errors():
        raise exc.value
    assert answer.value.status_code == 409
    assert answer.value.detail == {"code": "review_conflict",
                                   "message": store.SCREEN_REVIEW_WAITS,
                                   "review_status": "pending"}


@pytest.mark.parametrize("files", [None, TOOL])
def test_an_approve_of_a_tool_or_a_manifest_version_moves(files: Any) -> None:
    db = FakeDB(versions={1: files})
    moved = _approve(db)
    assert moved is not None and moved.review_status == "approved"
    assert "review_move" in db.log


def test_a_reject_of_a_ts_version_still_moves() -> None:
    db = FakeDB(versions={1: SCREEN})
    moved = asyncio.run(store.reject_version(db, "boss@g8b.test", PID, 1, can_publish=True))
    assert moved is not None and moved.review_status == "rejected"
    assert "review_paths" not in db.log


def test_an_approve_of_a_version_that_is_not_pending_keeps_its_answer() -> None:
    """An ``auto`` version keeps the 404 of the route (review P3): the file
    read runs only for a ``pending`` version."""
    db = FakeDB(versions={1: SCREEN}, review="auto")
    with pytest.raises(store.ApprovalConflict) as exc:
        _approve(db)
    assert exc.value.current == "auto" and "review_paths" not in db.log


def _request(db: FakeDB) -> Any:
    return asyncio.run(store.request_org_approval(db, ANA, PID, 1))


@pytest.mark.parametrize("review", ["auto", "pending"])
def test_a_request_of_a_ts_version_is_refused_and_writes_nothing(review: str) -> None:
    """G8b review, P3. The approve refuses a TS version, so the request does
    too. Else the row waits in ``GET /approvals`` and buries newer requests.
    The answer is 409 ``review_conflict``, never the 404 of an ``auto`` state."""
    db = FakeDB(versions={1: SCREEN}, review=review)
    with pytest.raises(store.ApprovalConflict) as exc:
        _request(db)
    assert str(exc.value) == store.SCREEN_REVIEW_WAITS and exc.value.current is None
    assert db.writes == [] and db.log == ["review_read", "review_paths"]
    with pytest.raises(HTTPException) as answer, routes._review_errors():
        raise exc.value
    assert answer.value.status_code == 409
    assert answer.value.detail == {"code": "review_conflict",
                                   "message": store.SCREEN_REVIEW_WAITS,
                                   "review_status": None}


@pytest.mark.parametrize("files", [None, TOOL])
def test_a_request_of_a_tool_or_a_manifest_version_moves(files: Any) -> None:
    db = FakeDB(versions={1: files}, review="auto")
    moved = _request(db)
    assert moved is not None and moved.review_status == "pending"
    assert db.log == ["review_read", "review_paths", "review_move", "insert:app_audit"]


def test_the_review_file_read_names_the_bound_org_and_not_the_member() -> None:
    sql = store._REVIEW_FILE_PATHS_SQL
    assert f"a.organization_id = {store._BOUND_ORG}" in sql
    assert f"v.organization_id = {store._BOUND_ORG}" in sql
    assert "owner_email" not in sql and "jsonb_object_keys(v.files)" in sql


def test_the_version_file_read_names_the_bound_org_and_the_member() -> None:
    sql = store._VERSION_FILE_PATHS_SQL
    assert f"a.organization_id = {store._BOUND_ORG}" in sql
    assert f"v.organization_id = {store._BOUND_ORG}" in sql
    assert "a.owner_email = :m" in sql and "a.format = 'manifest'" in sql
    assert "jsonb_object_keys(v.files)" in sql and "v.version = :v" in sql


def test_the_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_studio_publish_files_r8.py" in r8_lists.must_run()



async def test_one_version_gives_its_own_files() -> None:
    """``version_files``: the files of that version, or an empty map for none. The R8 half holds the owner
    and the org (``test_studio_publish_files_r8.py``)."""
    db = FakeDB(draft=SCREEN, live=2, versions={1: None, 2: {"screens/Old.tsx": "x\n"}})
    assert await store.version_files(db, ANA, PID, 2) == {"screens/Old.tsx": "x\n"}
    assert await store.version_files(db, ANA, PID, 1) == {}
    assert await store.version_files(db, ANA, PID, 9) == {}
    assert db.writes == []
    with pytest.raises(store.PackageStoreError):
        await store.version_files(db, ANA, PID, 0)
