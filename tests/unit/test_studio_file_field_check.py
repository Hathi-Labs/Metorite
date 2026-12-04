"""WS-STU D13b-2 — the store checks each file id that a write sets, the hermetic half.

Spec: ``project-docs/specs/ai_studio.md`` §14, row ``ai_studio_rows/D13b-2.md``.
Code: ``objects_store._apply_write``, ``_refuse_files_on_create`` and
``_check_files``, over ``files_store.held_files``. The R8 half is
``tests/unit/test_studio_file_field_check_r8.py``.

**R7.** Each rule names the test that fails when the rule breaks:

* ``_apply_write`` calls the check on the create path and on the update path,
  after the access check and before the formulas:
  ``test_apply_write_calls_the_check_on_the_create_path`` and
  ``test_apply_write_calls_the_check_on_the_update_path``.
* The SQL lives in ``files_store.py`` and binds the org, the package, the
  object, the record and the field key, with ONE statement for each write:
  ``test_the_sql_lives_in_files_store_and_binds_each_column`` and
  ``test_one_statement_reads_every_id_of_the_write``.
* A key that the update does not name, and an id that the field held before,
  run no statement: ``test_a_key_that_the_update_does_not_name_runs_no_statement``
  and ``test_an_id_that_the_field_held_before_is_not_checked_again``.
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


def _held() -> Any:
    fields = [parse_field_spec(s) for s in (
        {"key": "title", "type": "text"}, {"key": "pdf", "type": "file"},
        {"key": "photos", "type": "file", "many": True})]
    return store._Held(name="invoice", fields=fields, rules=())


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each call of ``held_files``. A pair in ``found`` is a file of the record."""
    calls: list[dict[str, Any]] = []

    async def _held_files(db: Any, **kw: Any) -> set[tuple[str, str]]:
        calls.append(kw)
        return {("pdf", F1), ("photos", F1), ("photos", F2)} & set(kw["wanted"])

    monkeypatch.setattr(store.files_store, "held_files", _held_files)
    return calls


def _check(changes: dict[str, Any], before: dict[str, Any] | None = None) -> Any:
    held = _held()
    checked = store.validate_record(held.fields, {**(before or {}), **changes})
    try:
        asyncio.run(store._check_files(object(), SimpleNamespace(pid=PID), OID, RID, held,
                                       changes, before, checked))
    except FieldError as exc:
        return exc
    return None


# ── The behaviour, with a stand-in read ────────────────────────────────────


def test_one_statement_reads_every_id_of_the_write(reads) -> None:
    assert _check({"pdf": {"id": F1}, "photos": [{"id": F1}, {"id": F2}]}) is None
    assert reads == [{"package_id": PID, "object_id": OID, "record_id": RID,
                      "wanted": [("pdf", F1), ("photos", F1), ("photos", F2)]}]


def test_an_id_that_names_no_file_of_the_field_is_refused_on_its_key(reads) -> None:
    got = _check({"pdf": {"id": F2}})
    assert isinstance(got, FieldError) and got.field == "pdf"
    assert got.message == store._FILE_NOT_HELD.format(key="pdf")
    # One bad id in a `many` list refuses the list.
    got = _check({"photos": [{"id": F1}, {"id": F3}]})
    assert isinstance(got, FieldError) and got.field == "photos"


def test_a_key_that_the_update_does_not_name_runs_no_statement(reads) -> None:
    assert _check({"title": "x"}, before={"pdf": {"id": F3}}) is None
    # A cleared file names no id.
    assert _check({"pdf": None}, before={"pdf": {"id": F3}}) is None
    assert reads == []


def test_an_id_that_the_field_held_before_is_not_checked_again(reads) -> None:
    assert _check({"pdf": {"id": F3}}, before={"pdf": {"id": F3}}) is None
    assert reads == []
    got = _check({"photos": [{"id": F3}, {"id": F1}]}, before={"photos": [{"id": F3}]})
    assert got is None
    assert [r["wanted"] for r in reads] == [[("photos", F1)]]
    # An id that another field held is checked.
    assert isinstance(_check({"photos": [{"id": F3}]}, before={"pdf": {"id": F3}}),
                      FieldError)


def test_a_create_that_names_a_file_id_is_refused_with_no_statement() -> None:
    held = _held()
    for data in ({"pdf": {"id": F1}}, {"photos": [{"id": F1}]}):
        with pytest.raises(FieldError) as err:
            store._refuse_files_on_create(held, store.validate_record(held.fields, data))
        key = next(iter(data))
        assert (err.value.field, err.value.message) == (
            key, store._FILE_ON_CREATE.format(key=key))
    store._refuse_files_on_create(held, store.validate_record(held.fields, {"title": "x"}))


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


def test_apply_write_calls_the_check_on_the_create_path() -> None:
    create, _ = _apply_write_parts()
    assert "_refuse_files_on_create(held, checked)" in create
    assert create.index("_check_write(held, None, checked") < create.index(
        "_refuse_files_on_create(") < create.index("_CREATE_RECORD_SQL")


def test_apply_write_calls_the_check_on_the_update_path() -> None:
    _, change = _apply_write_parts()
    call = "await _check_files(db, batch, oid, str(step.record_id), held, changes, mark.after"
    assert call in change
    assert change.index("_check_write(held, mark.after, checked)") < change.index(
        call) < change.index("_formulas(") < change.index("_UPDATE_RECORD_SQL")
    calls = ast.unparse(_function(_STORE, "_check_files"))
    assert "files_store.held_files(" in calls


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
