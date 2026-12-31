"""``listing.json`` is a named file of the draft, and it is not code (PUB-2a, hermetic).

Spec: ``project-docs/specs/app_store.md`` §4 items 3 to 6. Code:
``acb_common/studio_paths.py`` (``LISTING_FILE``, ``code_paths`` and the path
rule), ``gateway/studio/packages_store.py`` (each code-right gate and each
approve rule) and ``acb_common/studio_folder.py`` (``other_paths``). The R8
half, with the real gate and the real approve moves, is
``test_studio_listing_file_r8.py``.

**Acceptance (§4 items 5 and 6).**

1. The path rule takes the exact top-level ``listing.json`` and no other
   spelling. ``Listing.json`` and ``docs/listing.json`` keep the G8a sentence.
2. ``is_source_file`` and ``is_screen_source`` give False for it, so no
   viewer read and no compile map holds it.
3. ``code_paths`` drops it and nothing else. ``AGENTS.md`` stays code.
4. A draft of ``listing.json`` alone saves with the code right off, and the
   gate is not asked. It gets no ``SCREEN_REVIEW_WAITS`` and no
   ``FILES_NOT_READ``.
5. A draft with ``listing.json`` and one screen file still asks the gate and
   still waits.
6. The key-shape scan, the hidden-character scan and the size cap still read
   ``listing.json``.

**The mutations (R7).** Each one goes red here:

* drop ``LISTING_FILE`` from the extension rule of ``_check_one_path``
  -> ``test_the_path_rule_takes_the_exact_name_only``;
* compare with ``.lower()`` in the path rule or in ``code_paths``
  -> ``test_the_path_rule_takes_the_exact_name_only`` and
  ``test_code_paths_drops_the_exact_name_only``;
* drop ``LISTING_FILE`` from ``is_source_file``
  -> ``test_listing_json_is_never_a_source_or_a_screen``;
* ``holds_screen_files`` back to ``len(paths) > 0``
  -> ``test_a_version_of_listing_json_alone_needs_no_code_approval``;
* the save gate back to ``not files``
  -> ``test_a_draft_of_listing_json_alone_saves_with_the_code_right_off``;
* ``tree_code_refusal`` back to the whole map
  -> ``test_the_tree_check_asks_the_gate_only_for_a_change_of_code``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import studio_folder, studio_paths
from acb_common.studio_paths import (
    LISTING_FILE,
    MODULE_PATH_TEXT,
    StudioPathError,
    check_file_paths,
    code_paths,
    is_screen_source,
    is_source_file,
    only_code_files,
)
from acb_skills import studio_child
from gateway.studio import code_right
from gateway.studio import packages_store as store

ANA = "ana@pub2a.test"
PID = "0b1e9a52-3c1d-4d7e-9a43-6a3f8c2d1e02"
G8A = "Each file is a .ts or a .tsx file with a name."
SEGMENT = "Each part of a path uses only A to Z, a to z, 0 to 9, ., _ and -."

LISTING = {"listing.json": json.dumps({"version": "1.0.0", "publisher": "aroh"})}
#: The name with a Cyrillic i, and the name with a zero-width space.
LOOK_ALIKE = "l\u0456sting.json"
ZERO_WIDTH = "listing\u200b.json"
SCREEN = {"screens/App.tsx": "export default function App() { return null }\n"}


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _refusal(paths: list[str]) -> str | None:
    try:
        check_file_paths(dict.fromkeys(paths, ""))
    except StudioPathError as exc:
        return exc.message
    return None


# ── 1. The path rule ───────────────────────────────────────────────────────


def test_the_name_is_one_constant() -> None:
    assert LISTING_FILE == "listing.json"
    assert store.LISTING_FILE is studio_paths.LISTING_FILE


@pytest.mark.parametrize(("paths", "message"), [
    (["listing.json"], None),
    (["listing.json", "AGENTS.md", "screens/App.tsx", "modules/scan/main.py"], None),
    (["Listing.json"], G8A),
    (["LISTING.JSON"], G8A),
    (["listing.JSON"], G8A),
    (["docs/listing.json"], G8A),
    (["screens/listing.json"], G8A),
    (["modules/x/listing.json"], MODULE_PATH_TEXT),
    (["Modules/x/listing.json"], MODULE_PATH_TEXT),
    (["listing.json", "Listing.json"], G8A),
    (["release.json"], G8A),
    (["listing.json "], SEGMENT),
    ([LOOK_ALIKE], SEGMENT),  # a Cyrillic i
    ([ZERO_WIDTH], SEGMENT),  # a zero-width space
    (["listing.json/x.ts"], None),  # a folder of that name holds a source file
])
def test_the_path_rule_takes_the_exact_name_only(paths: list[str],
                                                 message: str | None) -> None:
    assert _refusal(paths) == message


# ── 2. Not a source file and not a screen ──────────────────────────────────


@pytest.mark.parametrize("path", ["listing.json", "Listing.json", "docs/listing.json",
                                  "screens/listing.json"])
def test_listing_json_is_never_a_source_or_a_screen(path: str) -> None:
    assert is_source_file(path) is False
    assert is_screen_source(path) is False


def test_a_ts_file_with_that_stem_is_still_a_source_file() -> None:
    assert is_source_file("listing.json.ts") is True
    assert code_paths(["listing.json.ts"]) == ["listing.json.ts"]


def test_the_viewer_read_never_serves_listing_json() -> None:
    files = {**LISTING, **SCREEN}

    class _DB:
        async def execute(self, stmt: Any, params: Any = None) -> Any:
            assert str(stmt) == store._APPROVED_SCREEN_SQL
            return type("R", (), {"first": lambda self: (json.dumps(files), _sha(files))})()

    got = asyncio.run(store.approved_screen_files(_DB(), PID, 1))
    assert got is not None and set(got.files) == set(SCREEN)
    assert got.files_sha256 == _sha(files)  # the hash still covers listing.json

    only = dict(LISTING)

    class _Only(_DB):
        async def execute(self, stmt: Any, params: Any = None) -> Any:
            return type("R", (), {"first": lambda self: (json.dumps(only), _sha(only))})()

    assert asyncio.run(store.approved_screen_files(_Only(), PID, 1)) is None


# ── 3. The one predicate ───────────────────────────────────────────────────


def test_code_paths_drops_the_exact_name_only() -> None:
    assert code_paths({"listing.json": "x"}) == []
    assert code_paths(["listing.json", "AGENTS.md"]) == ["AGENTS.md"]
    kept = ["Listing.json", "docs/listing.json", LOOK_ALIKE, "listing.json ", 7, None]
    assert code_paths(["listing.json", *kept]) == kept
    for nothing in (None, "", "listing.json", b"listing.json", 5):
        assert code_paths(nothing) == []


def test_agents_md_stays_code() -> None:
    assert store.holds_screen_files(["AGENTS.md"]) is True
    assert store.holds_screen_files(["AGENTS.md", "listing.json"]) is True
    assert store._review_waits(["AGENTS.md", "listing.json"], False) is True


def test_only_code_files_reads_the_code_paths() -> None:
    mods = ["modules/scan/main.py", "modules/scan/tool.json"]
    assert only_code_files([LISTING_FILE], screens=True) is False
    assert only_code_files([LISTING_FILE], screens=False) is False
    assert only_code_files([LISTING_FILE, *mods], screens=False) is True
    assert only_code_files([LISTING_FILE, "screens/App.tsx"], screens=True) is True
    assert only_code_files([LISTING_FILE, "screens/App.tsx"], screens=False) is False
    assert only_code_files(["Listing.json", "screens/App.tsx"], screens=True) is False


# ── 4 and 5. The approve rules ─────────────────────────────────────────────


def test_a_version_of_listing_json_alone_needs_no_code_approval() -> None:
    paths = [LISTING_FILE]
    assert store.holds_screen_files(paths) is False
    assert store._review_waits(paths, False) is False
    assert store._review_waits(paths, False, False) is False
    # No SCREEN_REVIEW_WAITS and no FILES_NOT_READ, with no hash sent.
    store._check_code_approve((paths, _sha(LISTING)), "pending", False, None)


def test_a_version_with_listing_json_and_a_screen_still_waits() -> None:
    paths = [LISTING_FILE, "screens/App.tsx"]
    assert store.holds_screen_files(paths) is True
    assert store._review_waits(paths, False) is True
    assert store._review_waits(paths, True, False) is True
    with pytest.raises(store.ApprovalConflict) as exc:
        store._check_code_approve((paths, "a" * 64), "pending", False, None)
    assert str(exc.value) == store.SCREEN_REVIEW_WAITS
    # Both flags on: the screen opens, and the hash still binds.
    assert store._review_waits(paths, True, True) is False
    with pytest.raises(store.ApprovalConflict) as exc:
        store._check_code_approve((paths, "a" * 64), "pending", True, None, True)
    assert str(exc.value) == store.FILES_NOT_READ
    store._check_code_approve((paths, "a" * 64), "pending", True, "a" * 64, True)


def test_the_account_refusal_reads_the_code_paths() -> None:
    assert (store._account_code_refusal([LISTING_FILE, "screens/App.tsx"], True)
            == store.ACCOUNT_CODE_SCREENS_OFF)
    assert (store._account_code_refusal([LISTING_FILE, "README.md"], True)
            == store.ACCOUNT_CODE_OUTSIDE)
    assert store._account_code_refusal([LISTING_FILE], False) == store.ACCOUNT_CODE_APPROVAL_OFF


def test_a_tool_version_stays_a_tool_version() -> None:
    paths = [LISTING_FILE, "tool.json", "main.py"]
    assert store.is_tool_version(paths) is True
    assert store.holds_screen_files(paths) is False


# ── The save gate ──────────────────────────────────────────────────────────


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def first(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class FakeDB:
    """One package row of the member. Each statement and each gate call land
    in :attr:`log`."""

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files = files
        self.sha = None if files is None else _sha(files)
        self.log: list[str] = []
        self.writes: list[dict[str, Any]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        p = params or {}
        if sql == store._DRAFT_FILES_LOCK_SQL:
            self.log.append("lock")
            doc = None if self.files is None else json.dumps(self.files)
            return _Result([(self.sha, "{}", doc)])
        if sql == store._DRAFT_FILES_UPDATE_SQL:
            self.log.append("write")
            self.writes.append(dict(p))
            self.files = None if p["files"] is None else json.loads(p["files"])
            self.sha = p["sha"]
            return _Result([(p["sha"],)])
        raise AssertionError(f"an unexpected statement: {sql}")


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The gate answers ``code_off``: the code right is off for the member."""
    state: dict[str, Any] = {"answer": code_right.CODE_OFF, "calls": 0}

    async def fake(db: Any, member: Any, *, studio_held: bool | None) -> Any:
        state["calls"] += 1
        if hasattr(db, "log"):
            db.log.append("gate")
        return state["answer"]

    monkeypatch.setattr(code_right, "code_refusal", fake)
    return state


def _save(db: FakeDB, files: Any, expected: str | None = None) -> Any:
    return asyncio.run(store.save_draft_files(db, ANA, PID, files, author=store.NO_HISTORY,
                                              expected_hash=expected, studio_held=True))


def test_a_draft_of_listing_json_alone_saves_with_the_code_right_off(
        gate: dict[str, Any]) -> None:
    db = FakeDB()
    got = _save(db, LISTING)
    assert gate["calls"] == 0 and "gate" not in db.log
    assert got.files == LISTING and got.sha256 == _sha(LISTING)
    assert db.files == LISTING and db.sha == _sha(LISTING)


def test_a_draft_with_listing_json_and_a_screen_asks_the_gate(gate: dict[str, Any]) -> None:
    db = FakeDB()
    with pytest.raises(store.CodeRefused):
        _save(db, {**LISTING, **SCREEN})
    assert gate["calls"] == 1 and db.writes == []


def test_a_look_alike_name_is_code_and_asks_the_gate(gate: dict[str, Any]) -> None:
    for name in ("Listing.json", LOOK_ALIKE, "docs/listing.json"):
        db = FakeDB()
        with pytest.raises(store.CodeRefused):
            _save(db, {name: "{}"})
        assert db.writes == []
    assert gate["calls"] == 3


def test_listing_json_beside_code_never_skips_the_gate(gate: dict[str, Any]) -> None:
    """Today's answer for a draft that holds code: each save of a map with a
    code file asks the gate, an edit of listing.json alone too."""
    db = FakeDB({**LISTING, **SCREEN})
    with pytest.raises(store.CodeRefused):
        _save(db, {"listing.json": "{}", **SCREEN}, expected=db.sha)
    assert gate["calls"] == 1 and db.writes == []


def test_a_draft_of_code_becomes_listing_json_alone_as_a_clear_does(
        gate: dict[str, Any]) -> None:
    """Today's answer: a member without the code right may clear the draft
    (G8b decision 4). A map of listing.json alone removes the code the same
    way, and adds no code."""
    db = FakeDB(dict(SCREEN))
    _save(db, LISTING, expected=db.sha)
    assert gate["calls"] == 0 and db.files == LISTING


def test_the_scans_and_the_cap_still_read_listing_json(gate: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch) -> None:
    # The size is of the check here. ``test_studio_child.py`` holds the child (STU-ISO-1).
    monkeypatch.setattr(studio_child, "CHILD_AT", 1 << 40)
    key = "sk-" + "A1b2C3d4E5f6G7h8J9k0"
    with pytest.raises(store.PackageStoreError) as exc:
        _save(FakeDB(), {"listing.json": json.dumps({"support": key})})
    assert exc.value.errors[0].message == store.FILE_SECRET_TEXT
    with pytest.raises(store.PackageStoreError) as exc:
        _save(FakeDB(), {"listing.json": '{"description": "ok \u202e"}'})
    assert exc.value.errors[0].message == store.FILE_HIDDEN_TEXT
    with pytest.raises(store.FilesLimitExceeded):
        _save(FakeDB(), {"listing.json": "x" * (studio_paths.MAX_FILES_BYTES + 1)})
    assert gate["calls"] == 0


# ── The tree save and its check ────────────────────────────────────────────


def test_the_tree_check_asks_the_gate_only_for_a_change_of_code(
        gate: dict[str, Any]) -> None:
    def ask(files: dict[str, str], stored: dict[str, str]) -> Any:
        return asyncio.run(store.tree_code_refusal(object(), ANA, files, stored,
                                                   studio_held=True))

    assert ask(LISTING, {}) is None
    assert ask({"listing.json": "{}", **SCREEN}, {**LISTING, **SCREEN}) is None
    assert ask(LISTING, dict(SCREEN)) is None  # code removed, none written
    assert gate["calls"] == 0
    assert ask({**LISTING, **SCREEN}, dict(LISTING)) == code_right.CODE_OFF
    assert ask({**LISTING, "screens/App.tsx": "changed"}, {**LISTING, **SCREEN}) \
        == code_right.CODE_OFF
    assert ask({"Listing.json": "{}"}, {}) == code_right.CODE_OFF
    assert gate["calls"] == 3


# ── The folder ─────────────────────────────────────────────────────────────


def test_the_folder_names_listing_json_and_does_not_call_it_code() -> None:
    folder = {"app.json": "{}", "listing.json": "{}", "AGENTS.md": "x",
              "Listing.json": "{}", "docs/listing.json": "{}"}
    assert studio_folder.other_paths(folder) == ["Listing.json", "docs/listing.json"]
    assert studio_folder._named_code("listing.json") is False
    assert studio_folder.folder_path("listing.json") == "listing.json"
    assert studio_folder.stored_path("listing.json") == "listing.json"


# ── The problem of a check route (fix round 1, P3) ─────────────────────────


def test_the_check_problem_names_a_code_file_and_not_listing_json() -> None:
    from gateway.routes.studio import packages as routes

    stored = {"screens/App.tsx": "old"}
    files = {"listing.json": "{}", "screens/App.tsx": "new"}
    got = routes._code_problems(code_right.CODE_OFF, files, stored)
    assert [p["file"] for p in got] == ["pages/App.tsx"]
    assert got[0]["code"] == code_right.CODE_OFF
    assert routes._code_problems(None, files, stored) == []
    # A look-alike name is code, so the problem may name it.
    odd = routes._code_problems(code_right.CODE_OFF, {"Listing.json": "{}"}, {})
    assert [p["file"] for p in odd] == ["Listing.json"]


@pytest.mark.parametrize(("paths", "holds"), [
    (None, False), ([], True), (["listing.json"], False),
    (["listing.json", "screens/App.tsx"], True), (["screens/App.tsx"], True),
    (["AGENTS.md"], True), (["Listing.json"], True), (["tool.json", "main.py"], True),
])
def test_the_install_lock_reads_the_code_paths(paths: Any, holds: bool) -> None:
    """Fix round 1, P1. Each version without listing.json keeps today's
    answer, an empty file map too."""

    class _DB:
        async def execute(self, stmt: Any, params: Any = None) -> _Result:
            sql = str(stmt)
            if sql == store._INSTALL_LOCK_SQL:
                return _Result([(3, False)])
            assert sql == store._LIVE_STATE_SQL
            return _Result([("auto", paths)])

    got = asyncio.run(store.lock_for_install(_DB(), ANA, PID))
    assert got is not None and got.live_holds_code is holds
    assert got.approval_required is holds
