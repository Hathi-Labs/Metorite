"""WS-STU D13b-2 and STU-FILE — the store checks each file id that a write sets, the hermetic half.

Spec: ``project-docs/specs/ai_studio.md`` §14, rows ``ai_studio_rows/D13b-2.md``
and ``ai_studio_rows/STU-FILE.md`` (slice 3, task 5771). Code:
``objects_store._apply_write``, ``_file_moves``, ``_claim_files`` and
``_check_files``, over ``files_store.held_files``, ``files_store.claim_staged``
and ``files_store.release_files``. The R8 halves are
``tests/unit/test_studio_file_field_check_r8.py`` and
``tests/unit/test_studio_file_upload_r8.py``.

**R7.** Each rule names the test that fails when the rule breaks:

* ``_apply_write`` claims on the create path, after the INSERT, and checks on
  the update path, after the access check and before the formulas:
  ``test_apply_write_claims_on_the_create_path_after_the_insert`` and
  ``test_apply_write_calls_the_check_on_the_update_path``.
* The SQL lives in ``files_store.py`` and binds the org, the package, the
  object, the record and the field key, with ONE statement for each read:
  ``test_the_sql_lives_in_files_store_and_binds_each_column`` and
  ``test_one_statement_reads_every_id_of_the_write``.
* A key that the update does not name, and an id that the field held before,
  run no statement: ``test_a_key_that_the_update_does_not_name_runs_no_statement``
  and ``test_an_id_that_the_field_held_before_is_not_checked_again``.
* STU-FILE Q3. An id that the record does not hold goes to ONE claim of the
  member, and an id that neither reads is refused:
  ``test_an_id_that_the_record_does_not_hold_is_claimed_once``. An upload that
  the update takes out of a field is released:
  ``test_an_update_releases_each_id_that_it_takes_out``.
* STU-FILE Q5. A ``many`` file field holds at most 20 files:
  ``test_a_many_field_refuses_a_21st_file``.
* ``studio_fields._file`` stays pure: ``test_the_field_check_stays_pure``.
* Each write path reaches the one batch: ``test_each_write_path_reaches_the_one_batch``.
"""

from __future__ import annotations

import ast
import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.studio_fields import FieldError, parse_field_spec
from gateway.studio import files_store
from gateway.studio import objects_store as store

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps/services/gateway/gateway"
_STORE = _GATEWAY / "studio/objects_store.py"
_FIELDS = _ROOT / "packages/acb_common/acb_common/studio_fields.py"

PID = "00000000-0000-0000-0000-0000000000bb"
OID = "00000000-0000-0000-0000-0000000000ee"
RID = "00000000-0000-0000-0000-0000000000cc"
F1 = "00000000-0000-0000-0000-000000000001"
F2 = "00000000-0000-0000-0000-000000000002"
F3 = "00000000-0000-0000-0000-000000000003"
F4 = "00000000-0000-0000-0000-000000000004"


def _held() -> Any:
    fields = [parse_field_spec(s) for s in (
        {"key": "title", "type": "text"}, {"key": "pdf", "type": "file"},
        {"key": "photos", "type": "file", "many": True})]
    return store._Held(name="invoice", fields=fields, rules=())


ANA = "ana@example.test"
#: The files that the record holds, and the staged uploads that a claim finds.
HELD = {("pdf", F1), ("photos", F1), ("photos", F2)}
STAGED = {("pdf", F4), ("photos", F4)}


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """Each call of the store, by name. A pair in ``HELD`` is a file of the
    record. A pair in ``STAGED`` is a staged upload that a claim takes."""
    calls: list[tuple[str, dict[str, Any]]] = []

    async def _held_files(db: Any, **kw: Any) -> set[tuple[str, str]]:
        calls.append(("held", kw))
        return HELD & set(kw["wanted"])

    async def _claim(db: Any, member: str, **kw: Any) -> set[tuple[str, str]]:
        calls.append(("claim", {"member": member, **kw}))
        return STAGED & set(kw["wanted"])

    async def _release(db: Any, **kw: Any) -> int:
        calls.append(("release", kw))
        return len(kw["released"])

    monkeypatch.setattr(store.files_store, "held_files", _held_files)
    monkeypatch.setattr(store.files_store, "claim_staged", _claim)
    monkeypatch.setattr(store.files_store, "release_files", _release)
    return calls


def _batch() -> Any:
    return SimpleNamespace(pid=PID, who=ANA, files_claimed=0, files_released=0)


def _check(changes: dict[str, Any], before: dict[str, Any] | None = None,
           batch: Any = None) -> Any:
    held = _held()
    checked = store.validate_record(held.fields, {**(before or {}), **changes})
    try:
        asyncio.run(store._check_files(object(), batch or _batch(), OID, RID, held,
                                       changes, before, checked))
    except FieldError as exc:
        return exc
    return None


def _held_reads(reads: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    return [kw for name, kw in reads if name == "held"]


# ── The behaviour, with a stand-in read ────────────────────────────────────


def test_one_statement_reads_every_id_of_the_write(reads) -> None:
    assert _check({"pdf": {"id": F1}, "photos": [{"id": F1}, {"id": F2}]}) is None
    assert reads == [("held", {"package_id": PID, "object_id": OID, "record_id": RID,
                               "wanted": [("pdf", F1), ("photos", F1), ("photos", F2)]})]


def test_an_id_that_names_no_file_of_the_field_is_refused_on_its_key(reads) -> None:
    got = _check({"pdf": {"id": F2}})
    assert isinstance(got, FieldError) and got.field == "pdf"
    assert got.message == store._FILE_NOT_CLAIMED.format(key="pdf")
    assert got.message == ("Field `pdf` takes a file that you uploaded to this field. "
                           "Upload it again.")
    # One bad id in a `many` list refuses the list.
    got = _check({"photos": [{"id": F1}, {"id": F3}]})
    assert isinstance(got, FieldError) and got.field == "photos"


def test_an_id_that_the_record_does_not_hold_is_claimed_once(reads) -> None:
    """STU-FILE Q3. The held read runs first. Each other id goes to ONE claim,
    bound to the member of the batch and the record. The batch counts the
    claim. Mutation: claim before the held read, or claim each id alone, and
    this goes red."""
    batch = _batch()
    assert _check({"pdf": {"id": F4}, "photos": [{"id": F1}, {"id": F4}]}, batch=batch) is None
    assert [name for name, _ in reads] == ["held", "claim"]
    assert reads[1][1] == {"member": ANA, "package_id": PID, "object_id": OID,
                           "record_id": RID, "wanted": [("pdf", F4), ("photos", F4)]}
    assert (batch.files_claimed, batch.files_released) == (2, 0)


def test_a_key_that_the_update_does_not_name_runs_no_statement(reads) -> None:
    assert _check({"title": "x"}, before={"pdf": {"id": F3}}) is None
    assert reads == []


def test_an_update_releases_each_id_that_it_takes_out(reads) -> None:
    """STU-FILE Q3. A clear and a replace release the old id of the field. An
    id that stays is not released. A key that the update does not name
    releases nothing. Mutation: drop the release, and this goes red."""
    batch = _batch()
    assert _check({"pdf": None}, before={"pdf": {"id": F3}}, batch=batch) is None
    assert reads == [("release", {"package_id": PID, "object_id": OID, "record_id": RID,
                                  "released": [("pdf", F3)]})]
    assert batch.files_released == 1
    reads.clear()
    assert _check({"photos": [{"id": F1}, {"id": F4}]},
                  before={"photos": [{"id": F1}, {"id": F2}, {"id": F3}]}) is None
    assert [name for name, _ in reads] == ["held", "claim", "release"]
    assert reads[2][1]["released"] == [("photos", F2), ("photos", F3)]
    reads.clear()
    assert _check({"title": "y"}, before={"pdf": {"id": F3}, "title": "x"}) is None
    assert reads == []


def test_an_id_that_the_field_held_before_is_not_checked_again(reads) -> None:
    assert _check({"pdf": {"id": F3}}, before={"pdf": {"id": F3}}) is None
    assert reads == []
    got = _check({"photos": [{"id": F3}, {"id": F1}]}, before={"photos": [{"id": F3}]})
    assert got is None
    assert [r["wanted"] for r in _held_reads(reads)] == [[("photos", F1)]]
    # An id that another field held is checked.
    reads.clear()
    assert isinstance(_check({"photos": [{"id": F3}]}, before={"pdf": {"id": F3}}),
                      FieldError)


def test_a_create_adds_each_id_and_runs_no_statement_before_the_insert() -> None:
    """STU-FILE Q3. A create names no old value, so each id of each file field
    is added. The claim itself runs after the INSERT (the source fence)."""
    held = _held()
    checked = store.validate_record(held.fields, {"pdf": {"id": F1}, "title": "x",
                                                  "photos": [{"id": F2}, {"id": F3}]})
    moves = store._file_moves(held, None, None, checked)
    assert moves.added == [("pdf", F1), ("photos", F2), ("photos", F3)]
    assert moves.removed == []


def test_a_many_field_refuses_a_21st_file(reads) -> None:
    """STU-FILE Q5. A ``many`` file field holds at most 20 files, on a create
    and on an update, before any statement. Mutation: raise the cap, and this
    goes red."""
    assert store.MAX_FILES_PER_FIELD == 20
    held = _held()
    ids = [str(uuid.UUID(int=i + 100)) for i in range(21)]
    got = _check({"photos": [{"id": f} for f in ids]})
    assert isinstance(got, FieldError) and got.field == "photos"
    assert got.message == "Field `photos` holds at most 20 files."
    assert reads == []
    with pytest.raises(FieldError):
        store._file_moves(held, None, None,
                          store.validate_record(held.fields, {"photos": [{"id": f} for f in ids]}))
    twenty = store._file_moves(held, None, None, store.validate_record(
        held.fields, {"photos": [{"id": f} for f in ids[:20]]}))
    assert len(twenty.added) == 20


def test_a_list_keeps_each_file_once_and_a_stored_double_stays() -> None:
    """Task 6735. The first place of a file counts. A value equal to the stored one is no change."""
    fields = _held().fields
    a, b = {"id": F2}, {"id": F3}
    checked = store.validate_record(fields, {"title": "x", "pdf": {"id": F1},
                                             "photos": [b, a, {"id": F3.upper()}]})
    assert store.one_of_each_file(fields, checked, None) == {**checked, "photos": [b, a]}
    assert checked["photos"] == [b, a, b]
    assert store.one_of_each_file(fields, {"photos": [a, a]}, {"photos": [a, a]}) == {"photos": [a, a]}
    assert store.one_of_each_file(fields, {"photos": [a, a, b]}, {"photos": [a, a]}) == {"photos": [a, b]}
    assert store.one_of_each_file(fields, {"photos": []}, {"photos": [a]}) == {"photos": []}
    assert store.one_of_each_file(fields, {}, None) == {}


def test_each_check_of_a_whole_record_drops_the_doubles() -> None:
    """Task 6735. A create, an update, the check of a migration and its publish. A derived write takes no file."""
    path = _GATEWAY / "studio/objects_store.py"
    assert ast.unparse(_function(path, "_apply_write")).count("one_of_each_file(") == 2
    assert "one_of_each_file(" in ast.unparse(_function(path, "_compute"))
    assert "one_of_each_file(" in (_GATEWAY / "studio/data_migrate.py").read_text(encoding="utf-8")


def test_held_files_refuses_a_bad_id_before_a_statement_and_skips_an_empty_list() -> None:
    class _Db:
        async def execute(self, *a: Any, **k: Any) -> Any:  # pragma: no cover
            raise AssertionError("no statement")

    base = {"package_id": PID, "object_id": OID, "record_id": RID}
    assert asyncio.run(files_store.held_files(_Db(), **base, wanted=[])) == set()
    for wanted in ([("pdf", "x")], [("Bad", F1)]):
        with pytest.raises(files_store.FileStoreError):
            asyncio.run(files_store.held_files(_Db(), **base, wanted=wanted))
    with pytest.raises(files_store.FileStoreError):
        asyncio.run(files_store.held_files(_Db(), **{**base, "record_id": "x"},
                                           wanted=[("pdf", F1)]))


# ── The source fences ──────────────────────────────────────────────────────


def _function(path: Path, name: str) -> ast.AsyncFunctionDef | ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree)
                if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef) and n.name == name)


def _apply_write_parts() -> tuple[str, str]:
    body = ast.unparse(_function(_STORE, "_apply_write"))
    create, change = body.split("mark = _live_mark(batch, step)", 1)
    return create, change


def test_apply_write_claims_on_the_create_path_after_the_insert() -> None:
    """STU-FILE Q3. A create reads its file ids after the access check, and
    claims them after the INSERT gives the record its id, in the same
    SAVEPOINT, before the history row. The refusal of D13b-2 is gone."""
    create, _ = _apply_write_parts()
    assert "_refuse_files_on_create" not in create
    moves = "file_moves = _file_moves(held, None, None, checked)"
    claim = "await _claim_files(db, batch, oid, made.id, file_moves.added, held_first=False)"
    assert create.index("_check_write(held, None, checked") < create.index(moves) < \
        create.index("_CREATE_RECORD_SQL") < create.index(claim) < create.index(
            "_record_change(db, batch, 'create'")


def test_apply_write_calls_the_check_on_the_update_path() -> None:
    _, change = _apply_write_parts()
    call = "await _check_files(db, batch, oid, str(step.record_id), held, changes, mark.after"
    assert call in change
    assert change.index("_check_write(held, mark.after, checked") < change.index(
        call) < change.index("_formulas(") < change.index("_UPDATE_RECORD_SQL")
    calls = ast.unparse(_function(_STORE, "_check_files"))
    assert "_claim_files(db, batch, oid, rid, moves.added, held_first=True)" in calls
    assert "files_store.release_files(" in calls
    claim = ast.unparse(_function(_STORE, "_claim_files"))
    assert claim.index("files_store.held_files(") < claim.index("files_store.claim_staged(")
    assert "batch.who" in claim


def test_the_sql_lives_in_files_store_and_binds_each_column() -> None:
    # The one-module fence of the table (`test_one_module_runs_sql_on_the_table`)
    # reads each module, and this test reads the store: no statement names it.
    assert not any("studio_record_files" in v for k, v in vars(store).items()
                   if k.endswith("_SQL") and isinstance(v, str))
    sql = files_store._HELD_SQL
    for part in (f"organization_id = {files_store._BOUND_ORG}",
                 "package_id = CAST(:pid AS uuid)", "object_id = CAST(:oid AS uuid)",
                 "record_id = CAST(:rid AS uuid)", "id = ANY(CAST(:fids AS uuid[]))",
                 "(field_key, id) IN (SELECT k, f FROM unnest(CAST(:keys AS text[])"):
        assert part in sql, part


def test_the_field_check_stays_pure() -> None:
    src = ast.unparse(_function(_FIELDS, "_file"))
    for word in ("execute", "text(", "studio_record_files", "await"):
        assert word not in src, word
    assert "<attachment" not in src


def test_each_write_path_reaches_the_one_batch() -> None:
    """The door (and so the preview and the workflow write), the batch (and so
    CSV import) and logic each call ``apply_writes``. Only ``_apply_write``
    runs the write statements (``test_every_record_write_path_runs_the_checks``)."""
    invoke = _GATEWAY / "routes/studio/invoke.py"
    assert "objects_store.apply_writes(" in ast.unparse(_function(invoke, "_do_object_write"))
    assert "_do_object_write(" in ast.unparse(_function(invoke, "run_workflow_write"))
    assert "preview_scope(" in invoke.read_text(encoding="utf-8")
    batch = (_GATEWAY / "studio/batch_store.py").read_text(encoding="utf-8")
    assert "objects_store.apply_writes(" in batch
    assert "batch_store.run_chunk(" in (
        _GATEWAY / "routes/studio/csv_import.py").read_text(encoding="utf-8")
    assert "store.apply_writes(" in (
        _GATEWAY / "studio/logic/apply.py").read_text(encoding="utf-8")


def test_a_uuid_value_is_kept_in_one_form() -> None:
    """The check compares the ids as ``validate_record`` keeps them, and
    ``held_files`` answers ``id::text``. Both are the lower-case form."""
    held = _held()
    checked = store.validate_record(held.fields, {"pdf": {"id": F1.upper()}})
    assert store._file_ids(checked["pdf"]) == [str(uuid.UUID(F1))] == [F1]
