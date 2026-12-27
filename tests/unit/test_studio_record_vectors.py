"""BRAIN-10a (task 6771): the opt-in to the search by meaning, and the vector writer (hermetic).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``. The R8 half is
``test_studio_record_vectors_r8.py``. The browser twin reads the same table of cases in
``draftProblems.test.ts``.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import env_guard, get_settings
from acb_common.studio_fields import FieldSpec
from acb_common.studio_manifest import validate_manifest
from gateway.studio import objects_store as store

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "tests/fixtures/studio_search_meaning_cases.json").read_text(
    encoding="utf-8"))["cases"]
HEAD = {"studio": 1, "id": "note_app", "name": "Notes", "purpose": "Notes.", "roles": ["hr"]}
ORG = "11111111-1111-4111-8111-111111111111"
OID = "22222222-2222-4222-8222-222222222222"
FLAGS = ("STUDIO_SEARCH_MEANING_ORGS", "STUDIO_ORGS", "STUDIO_SEARCH_ORGS",
         "STUDIO_FIELD_SENSITIVITY_ORGS")


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_a2_refuses_each_case_of_the_shared_table(case: dict[str, Any]) -> None:
    """Done when 1. Mutation: drop the ``_check_search`` call, or the ``search_problems`` line of
    ``_check_levels`` -> red."""
    found = validate_manifest({**HEAD, **{k: case[k] for k in ("objects", "shell") if k in case}})
    assert sorted({e.path for e in found}) == case["at"], [e.message for e in found]
    assert all(len(e.message.split()) <= 25 and not e.message.endswith("...") for e in found)


@pytest.fixture()
def flags(monkeypatch):
    def put(**values: str) -> None:
        for name in FLAGS:
            monkeypatch.setenv(name, values.get(name, ORG))
        get_settings.cache_clear()
    yield put
    get_settings.cache_clear()


class _Bound:
    """A session that knows its org and nothing else."""

    async def execute(self, sql: Any, binds: Any = None) -> Any:
        assert str(sql) == store._BOUND_ORG_SQL
        return SimpleNamespace(scalar_one=lambda: ORG)


def _plan(search: Any) -> list[Any]:
    entry = {"name": "note", "fields": [{"key": "title", "type": "text"}],
             **({} if search is None else {"search": search})}
    return asyncio.run(store._plan_sync(_Bound(), [], [entry]))[1]


OPT_IN = {"fields": ["title"], "semantic": True}


def test_a_publish_with_the_key_needs_each_of_the_four_flags(flags) -> None:
    """Done when 1, the flag. Mutation: drop one name of the tuple in ``search_meaning_on``, or the
    ``search_meaning_on`` test of ``_plan_levels`` -> red."""
    flags()
    assert _plan(OPT_IN) == []
    for name in FLAGS:
        flags(**{name: ""})
        [problem] = _plan(OPT_IN)
        assert (problem.kind, problem.object) == (store.SENSITIVITY_REFUSED, "note"), name
        assert "cannot use `search`" in problem.message
        assert _plan(None) == []
    flags(**{name: "*" for name in FLAGS})
    assert _plan(OPT_IN) == []


def test_only_the_operator_writes_the_flag() -> None:
    assert env_guard.is_platform_env("STUDIO_SEARCH_MEANING_ORGS")


class _NoSql:
    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("a bad vector reached the database")


@pytest.mark.parametrize("vec", [[], [0.1] * 1535, [0.0] * 1536, [float("nan")] * 1536,
                                 [float("inf")] * 1536])
def test_a_bad_vector_never_reaches_the_database(vec: list[float]) -> None:
    """Mutation: drop the check of the numbers in ``write_record_vector`` -> red."""
    with pytest.raises(store.ObjectStoreError):
        asyncio.run(store.write_record_vector(
            _NoSql(), object_id=OID, record_id=OID, key="title", content_md5="0" * 32, embedding=vec))


def _row(**levels: str | None) -> Any:
    return store.StudioObject(
        id=OID, package_id=OID, name="note", label=None, created_by="o@x.test", created_at=None,
        updated_at=None, fields=tuple(FieldSpec(key=k, type="text", sensitivity=v)
                                      for k, v in levels.items()), constraints=(), access=None)


def _fit(rows: list[Any], *, listed: tuple[str, ...] = ("note",)) -> Any:
    fields = [{"key": k, "type": "text"} for k in ("title", "body")]
    manifest = {**HEAD, "shell": {"search": list(listed)}, "objects": [
        {"name": "note", "fields": fields, "search": {"fields": ["title", "body"], "semantic": True}}]}
    return store.fit_to_rows(manifest, [], rows, rows, ())


def test_a_restore_keeps_the_open_fields_of_a_search_and_no_flag_stops_it() -> None:
    """A restore puts an old version back, and a level can be higher now. Mutation: drop the
    ``_fit_search`` call of ``fit_to_rows`` -> red. Mutation: leave ``search`` in ``synced`` -> red."""
    [was] = _fit([_row(title=None, body=None)]).manifest["objects"]
    assert was["search"] == {"fields": ["title", "body"], "semantic": True}
    raised = _fit([_row(title=None, body="personal")])
    assert raised.manifest["objects"][0]["search"] == {"fields": ["title"], "semantic": True}
    assert validate_manifest(raised.manifest) == []
    assert "search" not in _fit([_row(title="personal", body="personal")]).manifest["objects"][0]
    assert "search" not in _fit([_row(title=None, body=None)], listed=()).manifest["objects"][0]
    assert all("search" not in o for o in raised.objects)


def test_each_statement_that_writes_a_field_row_is_known() -> None:
    """A raise of a level deletes the vectors in ``set_field_level`` only. So each other writer of a
    field row must make a field with no record, keep the level, or take the records out first. The R8
    file runs the last kind. Mutation: add a statement that updates the spec of a field -> red."""
    writes = {name for name, sql in vars(store).items() if isinstance(sql, str) and any(
        f"{verb} studio_object_fields" in sql for verb in ("INSERT INTO", "UPDATE", "DELETE FROM"))}
    assert writes == {
        "_DEFINE_SQL", "_ADD_FIELD_SQL",  # a new field has no vector
        "_SET_HOT_SQL", "_ORDER_FIELDS_SQL",  # no level
        "_SET_SPEC_SQL",  # set_field_level, and set_field_options, which keeps the level
        "_CHANGE_FIELD_SQL", "_REMOVE_FIELD_SQL",  # a migration, after lift_records
        "_CLEAR_FIELDS_SQL", "_BACK_FIELDS_SQL",  # a restore, after _LIFT_SQL
    }
    source = Path(store.__file__).read_text(encoding="utf-8")
    assert source.count("_SET_SPEC_SQL") == 3
    gateway = Path(store.__file__).parents[1]
    named = [p.name for p in gateway.rglob("*.py")
             if "studio_record_vectors" in p.read_text(encoding="utf-8")]
    assert named == ["objects_store.py"]
