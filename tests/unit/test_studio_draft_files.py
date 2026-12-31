"""The draft files of a Studio package, the hermetic half (WS-STU G8a).

Spec: ``project-docs/specs/ai_studio_rows/G8.md``, section G8a (task 4857).
Code: ``acb_common/studio_paths.py`` (``check_file_paths``, PUB-2a) and
``gateway/studio/packages_store.py`` (``check_draft_files``,
``get_draft_files``, ``save_draft_files``) and the two routes of
``gateway/routes/studio/packages.py``. The R8 half, with the real gate, the
real CHECK and two orgs under FORCE RLS, is ``test_studio_draft_files_r8.py``.

**What this file holds.**

* The path rules (acceptance 3): ``test_a_bad_file_path_is_refused``.
* The limits (acceptance 4): ``test_a_draft_over_100_files_is_refused`` and
  ``test_a_draft_over_256_kib_is_refused``. The jsonb text is the binding
  unit, and the refusal code is ``limit_exceeded``.
* The key shapes (acceptance 5): ``test_a_file_with_a_key_shape_is_refused``,
  ``test_each_real_key_shape_is_refused_with_no_leak`` and
  ``test_a_key_in_a_path_is_refused_with_no_leak``. Ordinary code with a word
  such as ``token`` saves: ``test_ordinary_code_with_a_secret_word_is_saved``.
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
from acb_skills import studio_child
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
            # G17b: the lock reads the manifest and the files too.
            doc = None if self.files is None else json.dumps(self.files)
            return _Result([(self.sha, "{}", doc)] if self.owned else [])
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
    # Not a test of the history: test_studio_draft_revisions.py holds the
    # revision of a file save (G17b).
    return asyncio.run(store.save_draft_files(db, ANA, PID, files, author=store.NO_HISTORY,
                                              expected_hash=expected, studio_held=held))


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


#: The rules of a disk that folds case, or of a Windows disk (G8a fix round).
BAD_DISK_PATHS = [
    "CON.ts", "con.tsx", "Con.d.ts", "PRN.ts", "aux/x.ts", "lib/NUL/x.ts", "nul.ts",
    "COM1.ts", "com9/x.ts", "LPT1.tsx", "lpt9.d.ts", "screens/Com5.tsx",
    "-x.ts", "lib/-a/x.ts", "a./x.ts", "lib/b../x.ts",
]


@pytest.mark.parametrize("path", BAD_DISK_PATHS)
def test_a_path_that_a_disk_cannot_hold_is_refused(gate: dict[str, Any], path: str) -> None:
    db = FakeDB()
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {path: "export {}\n"})
    assert exc.value.paths == ["$.files"]
    assert path not in json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert db.writes == []


#: Two paths that one disk cannot hold side by side.
COLLIDING_PATHS = [
    ("a.ts", "a.ts/b.ts"),
    ("lib/a.ts", "lib/a.ts/b.ts"),
    ("A.ts", "a.ts/b.ts"),
    ("A/x.ts", "a/y.ts"),
    ("lib/Ui/x.ts", "lib/ui/y.ts"),
    ("Lib/ui/x.ts", "lib/ui/y.ts"),
]


@pytest.mark.parametrize("pair", COLLIDING_PATHS)
def test_a_file_and_a_folder_or_two_folders_of_one_name_are_refused(
        gate: dict[str, Any], pair: tuple[str, str]) -> None:
    for files in ({pair[0]: "a", pair[1]: "b"}, {pair[1]: "b", pair[0]: "a"}):
        db = FakeDB()
        with pytest.raises(store.PackageStoreError) as exc:
            _save(db, files)
        assert exc.value.paths == ["$.files"]
        assert db.writes == []


def test_names_near_a_reserved_name_pass(gate: dict[str, Any]) -> None:
    files = {p: "export {}\n" for p in ("CONSOLE.ts", "com10.ts", "lpt0.ts", "auxiliary/x.ts",
                                       "con-x.ts", "a-b/c.ts", "lib/ui/x.ts", "lib/ui/y.ts",
                                       "lib/x.ts")}
    assert _save(FakeDB(), files).files == files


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
    # PUB-2a: the rule lives in ``acb_common.studio_paths``, and the store puts
    # its sentence in a PackageStoreError. Check the answer that the store gives.
    with pytest.raises(store.PackageStoreError) as exc:
        store.check_draft_files({"secret-name/../x.tsx": "body"})
    text = json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert "secret-name" not in text and "body" not in text


# ── The limits (acceptance 4) ──────────────────────────────────────────────


def test_a_draft_over_2000_files_is_refused(gate: dict[str, Any]) -> None:
    most = LIMITS["browser"]["source_files"]
    assert most == 2000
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


def test_a_draft_over_5_mib_is_refused(gate: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    # The size is of the check here. ``test_studio_child.py`` holds the child (STU-ISO-1).
    monkeypatch.setattr(studio_child, "CHILD_AT", 1 << 40)
    limit = store.MAX_FILES_BYTES
    assert limit == LIMITS["browser"]["source_bytes"] == 5242880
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


#: R2 of the G16a review: the characters that no person sees ("Trojan
#: Source"). The ONE rule is ``acb_skills.hidden_text``.
HIDDEN_SAMPLES = {
    "rlo": "\u202e", "lri": "\u2066", "pdi": "\u2069", "zwsp": "\u200b",
    "word_joiner": "\u2060", "bom_inside": "\ufeff", "tag": "\U000e0041",
}


@pytest.mark.parametrize("name", sorted(HIDDEN_SAMPLES))
def test_a_file_with_a_hidden_character_is_refused_with_no_leak(
        gate: dict[str, Any], name: str) -> None:
    """R2 of the G16a review. Mutation: drop the ``hidden_problem`` check of
    ``check_draft_files`` -> red."""
    db = FakeDB()
    body = f"const ok = 1 {HIDDEN_SAMPLES[name]}// admin\n"
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {"lib/conf.ts": body})
    text = json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert "conf" not in text and "admin" not in text and "const" not in text
    assert exc.value.paths == ["$.files"]
    assert exc.value.errors[0].message == store.FILE_HIDDEN_TEXT
    assert db.writes == []


@pytest.mark.parametrize("body", ["const a\u200db = 1\n", "export const x = 'ok\u200c'\n"])
def test_a_draft_file_with_a_joiner_beside_ascii_is_refused(gate: dict[str, Any],
                                                            body: str) -> None:
    """G16b decision F (task 4901): the store reads code with the strict mode
    of the one rule. A ZWJ or a ZWNJ next to an ASCII character is refused,
    and nothing is written. The skill store keeps the plain rule, which takes
    ``a`` + ZWJ + ``b``. Mutation: drop ``strict=True`` in
    ``check_draft_files`` -> red."""
    from acb_skills.hidden_text import hidden_problem

    db = FakeDB()
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {"lib/conf.ts": body})
    assert exc.value.errors[0].message == store.FILE_HIDDEN_TEXT and db.writes == []
    assert hidden_problem("a\u200db", "x") is None, "the skill store keeps the plain rule"


def test_a_bom_at_the_start_follows_the_one_rule(gate: dict[str, Any]) -> None:
    """The ONE rule refuses U+FEFF at any place, the start too, and the store
    follows it. Legal joiners (Hindi) and an emoji selector still save."""
    from acb_skills.hidden_text import hidden_problem

    assert hidden_problem("\ufeffexport {}", "x") is not None
    with pytest.raises(store.PackageStoreError):
        _save(FakeDB(), {"App.tsx": "\ufeffexport {}\n"})
    legal = {"App.tsx": "export const hi = 'नमस्ते क्षत्रिय'\nexport const ok = '✔️'\n"}
    assert hidden_problem(legal["App.tsx"], "x") is None
    db = FakeDB()
    assert _save(db, legal) is not None and db.writes


#: Real key shapes, from the samples of ``test_secret_shapes_one_list.py``.
KEY_SAMPLES = {
    "sk": "sk-" + "a" * 20,
    "stripe": "sk_live_" + "A1b2C3d4E5",
    "aws": "AKIA" + "A" * 16,
    "github": "ghp_" + "a" * 24,
    "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9P",
    "pem": "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----",
}


@pytest.mark.parametrize("name", sorted(KEY_SAMPLES))
def test_each_real_key_shape_is_refused_with_no_leak(gate: dict[str, Any], name: str) -> None:
    key = KEY_SAMPLES[name]
    db = FakeDB()
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {"lib/conf.ts": f"export const k = `{key}`\n"})
    text = json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert key[:12] not in text and "conf" not in text
    assert exc.value.paths == ["$.files"]
    assert exc.value.errors[0].message == store.FILE_SECRET_TEXT
    assert db.writes == []


#: Ordinary TypeScript that the bearer rule and the ``password=`` rule of
#: ``looks_like_secret`` match. The file scan saves it.
ORDINARY_CODE = [
    "type Props = { password: string }\n",
    "interface Session { token: string }\n",
    "const token = useToken();\n",
    "const apiKey = props.apiKey;\n",
    "export function f(secret: SecretRef) { return secret }\n",
    "const passwd = form.values.passwd;\n",
]


@pytest.mark.parametrize("body", ORDINARY_CODE)
def test_ordinary_code_with_a_secret_word_is_saved(gate: dict[str, Any], body: str) -> None:
    from acb_common.secret_shapes import looks_like_secret

    db = FakeDB()
    found = _save(db, {"screens/Login.tsx": body})
    assert found.files == {"screens/Login.tsx": body} and len(db.writes) == 1
    assert store.holds_key_shape(body) is False
    # The full list matches most of these, which is why the file scan does not use it.
    assert any(looks_like_secret(b) for b in ORDINARY_CODE)


def test_the_file_scan_uses_the_key_shapes_of_the_one_list() -> None:
    from acb_common import secret_shapes

    expected = (*secret_shapes.KEY_SHAPES, secret_shapes.JWT_SHAPE,
                secret_shapes.PRIVATE_KEY_SHAPE)
    assert expected == store._CODE_KEY_SHAPES


@pytest.mark.parametrize("name", ["sk", "aws", "jwt"])
def test_a_key_in_a_path_is_refused_with_no_leak(gate: dict[str, Any], name: str) -> None:
    key = KEY_SAMPLES[name]
    path = f"lib/{key}.ts"
    store.check_file_paths({path: "x"})  # the path rules alone take it
    db = FakeDB()
    with pytest.raises(store.PackageStoreError) as exc:
        _save(db, {path: "export {}\n"})
    text = json.dumps([str(exc.value), [e.message for e in exc.value.errors]])
    assert key[:12] not in text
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


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_an_empty_map_clears_without_the_code_right(gate: dict[str, Any], code: str) -> None:
    """G8b decision 4. A clear writes no code, so the gate is not called. A
    member who lost the right clears the draft. A map that is not empty is
    still refused, and a stale hash still refuses a clear. Mutation: call
    the gate for the empty map too -> red."""
    gate["answer"] = code
    old = {"App.tsx": "old"}
    db = FakeDB(files=old)
    with pytest.raises(store.CodeRefused):
        _save(db, {"App.tsx": "new"}, expected=_sha(old), held=False)
    with pytest.raises(store.DraftChanged):
        _save(db, {}, expected="0" * 64, held=False)
    assert db.writes == [] and db.files == old
    cleared = _save(db, {}, expected=_sha(old), held=False)
    assert cleared.files == {} and cleared.sha256 is None and cleared.writable
    assert db.writes == [{"m": ANA, "id": PID, "files": None, "sha": None}]
    assert db.log.count("gate") == 1, "only the map that is not empty asks the gate"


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
    # G8b: the rollback write of the draft files is the one more statement.
    # ONE-3: the read and the row lock of the draft as a folder are two more.
    assert readers == ["_DRAFT_FILES_LOCK_SQL", "_DRAFT_FILES_ROLLBACK_SQL", "_DRAFT_FILES_SQL",
                       "_DRAFT_FILES_UPDATE_SQL", "_DRAFT_TREE_LOCK_SQL", "_DRAFT_TREE_SQL"]


def test_each_draft_files_statement_names_the_bound_org_and_the_owner() -> None:
    for name in ("_DRAFT_FILES_SQL", "_DRAFT_FILES_LOCK_SQL", "_DRAFT_FILES_UPDATE_SQL",
                 "_DRAFT_FILES_ROLLBACK_SQL", "_DRAFT_TREE_SQL", "_DRAFT_TREE_LOCK_SQL"):
        sql = getattr(store, name)
        assert f"organization_id = {store._BOUND_ORG}" in sql, name
        assert "owner_email = :m" in sql and "format = 'manifest'" in sql, name
    assert store._DRAFT_FILES_LOCK_SQL.endswith("FOR UPDATE")
    assert store._DRAFT_TREE_LOCK_SQL.endswith("FOR UPDATE")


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
