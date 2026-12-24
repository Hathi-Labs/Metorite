"""WS-STU REL-R1: the title rule and the shape of ``record_titles``, with no database.

The real database half is ``test_studio_relation_names_r8.py``. The rule is
``studio_fields.title_key_of`` and ``record_title``. Its client twin is
``packagePreview.ts``. Both read ``tests/fixtures/studio_title_rule.json``.

The second half tests the door helper ``invoke._relation_names`` with a stub
store: the declared read of the target, a failed read, the cap of the page and
a run with no viewer.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import studio_fields as sf
from acb_common.studio_access import Viewer
from gateway.package_host import viewer as package_viewer
from gateway.routes.studio import invoke
from gateway.studio import objects_store as store
from sqlalchemy.exc import DataError, DBAPIError, ProgrammingError

_ROOT = Path(__file__).resolve().parents[2]
_CASES = json.loads((_ROOT / "tests/fixtures/studio_title_rule.json").read_text(encoding="utf-8"))["cases"]
OID = "00000000-0000-0000-0000-00000000000a"
PID = "00000000-0000-0000-0000-00000000000b"


def _fields(raw: list[dict[str, Any]]) -> list[sf.FieldSpec]:
    return [sf.parse_field_spec(f) for f in raw]


@pytest.mark.parametrize("case", _CASES, ids=[c["name"] for c in _CASES])
def test_the_title_rule_gives_the_key_and_the_title_of_the_shared_table(case: dict[str, Any]) -> None:
    fields = _fields(case["fields"])
    assert sf.title_key_of(fields) == case["key"]
    assert sf.record_title(fields, case["data"]) == case["title"]


def test_a_long_title_is_cut_at_160_characters_after_the_trim() -> None:
    fields = _fields([{"key": "name", "type": "text"}])
    got = sf.record_title(fields, {"name": "  " + "é" * 300 + "  "})
    assert got == "é" * sf.MAX_TITLE_CHARS and sf.MAX_TITLE_CHARS == 160


def test_record_titles_takes_viewer_as_a_required_keyword_and_the_cap_is_200() -> None:
    param = inspect.signature(store.record_titles).parameters["viewer"]
    assert param.kind is inspect.Parameter.KEYWORD_ONLY and param.default is inspect.Parameter.empty
    assert store.RELATION_NAMES_CAP == 200


def test_a_page_of_non_uuid_ids_runs_no_statement_and_gives_none_for_each() -> None:
    class Db:
        ran = 0

        async def execute(self, *a: Any, **k: Any) -> Any:
            Db.ran += 1
            raise AssertionError("no statement may run")

    ids = ["x", "1", "", "not-a-uuid", "x"]
    got = asyncio.run(store.record_titles(Db(), OID, ids, package_id=PID, viewer=Viewer("a@x.test")))
    assert got == {"x": None, "1": None, "": None, "not-a-uuid": None} and Db.ran == 0


def test_a_bad_viewer_is_refused_before_any_statement() -> None:
    with pytest.raises(store.ObjectStoreError):
        asyncio.run(store.record_titles(SimpleNamespace(), OID, [], package_id=PID,
                                        viewer="a@x.test"))  # type: ignore[arg-type]


def test_the_titles_statement_names_the_org_the_package_and_the_row_rule() -> None:
    # The bind of the records themselves, and not only the one of the `_IN_PACKAGE` subquery.
    assert f"FROM studio_records WHERE organization_id = {store._BOUND_ORG} AND" in store._GET_RECORDS_SQL
    assert "o.package_id = CAST(:pid AS uuid)" in store._GET_RECORDS_SQL
    assert f"{store._GET_RECORDS_SQL} AND {store._ACCESS_ROW_SQL}" == store._GET_RECORDS_SCOPED_SQL
    assert "ANY(CAST(:rids AS uuid[]))" in store._GET_RECORDS_SQL


# ── The door helper ``invoke._relation_names``, with the store stubbed ──────
#
# Fix round 1 of REL-R1. P1-1: a name needs a declared read of the target.
# P2-1: a database error gives None in a rolled-back SAVEPOINT. P3-1: one cap
# for the whole page. P3-2: a run with no viewer runs no names read.

T1 = "00000000-0000-0000-0000-0000000000c1"
T2 = "00000000-0000-0000-0000-0000000000c2"
_TASK_FIELDS = [{"key": "title", "type": "text"},
                {"key": "team", "type": "relation", "to": "team"},
                {"key": "site", "type": "relation", "to": "site"}]
_READS_TEAM = {"actions": [{"id": "see", "uses": "object:team.get"}]}


class _Db:
    """A session with only a SAVEPOINT. It counts each SAVEPOINT that rolls back."""

    def __init__(self) -> None:
        self.nested = 0
        self.rolled_back = 0

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        self.nested += 1
        try:
            yield self
        except BaseException:
            self.rolled_back += 1
            raise


def _obj(name: str, raw: list[dict[str, Any]]) -> Any:
    return store.StudioObject(id=OID, package_id=PID, name=name, label=None, created_by="",
                              created_at=None, updated_at=None,  # type: ignore[arg-type]
                              fields=tuple(_fields(raw)))


def _rec(data: dict[str, Any]) -> Any:
    return store.Record(id=OID, object_id=OID, data=data, created_by="", updated_by="",
                        created_at=None, updated_at=None)  # type: ignore[arg-type]


def _stub_store(monkeypatch: pytest.MonkeyPatch, titles: Any) -> list[tuple[str, list[str]]]:
    """Stub the two store reads. *titles* answers the ids, or raises. The list
    holds each ``record_titles`` call as ``(object name, ids)``."""
    calls: list[tuple[str, list[str]]] = []

    async def by_name(db: Any, name: str, *, package_id: str) -> Any:
        # The id of the stub object is its name, so a call names its target.
        return dataclasses.replace(_obj(name, [{"key": "name", "type": "text"}]), id=name)

    async def read(db: Any, object_id: str, ids: Any, **kw: Any) -> dict[str, str | None]:
        assert kw["budget_s"] > 0 and kw["package_id"] == PID
        calls.append((object_id, list(ids)))
        return titles(list(ids))

    monkeypatch.setattr(store, "get_object_by_name", by_name)
    monkeypatch.setattr(store, "record_titles", read)
    return calls


def _names(package: Any, records: list[Any], db: Any = None) -> Any:
    return asyncio.run(invoke._relation_names(db or _Db(), package, _obj("task", _TASK_FIELDS),
                                              records, Viewer("a@x.test")))


def test_the_owner_gets_no_name_for_a_target_that_the_manifest_does_not_read(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch, lambda ids: dict.fromkeys(ids, "Plant 4"))
    rec = _rec({"team": {"id": T1}, "site": {"id": T2}})
    # The manifest reads `team` and not `site`: only the declared read is missing.
    got = _names(SimpleNamespace(id=PID, manifest=_READS_TEAM), [rec])
    assert got == {T1: "Plant 4", T2: None}
    assert calls == [("team", [T1])]  # no read of `site` at all
    # A write action is no read: the door refuses a get of the target.
    calls.clear()
    writes = {"actions": [{"id": "add", "uses": "object:team.create"}]}
    assert _names(SimpleNamespace(id=PID, manifest=writes), [rec]) == {T1: None, T2: None}
    assert calls == []


def test_a_viewer_of_an_install_needs_the_object_and_a_read_in_the_installed_version(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch, lambda ids: dict.fromkeys(ids, "Plant 4"))
    rec = _rec({"team": {"id": T1}})
    task = {"name": "task", "fields": _TASK_FIELDS}
    team = {"name": "team", "fields": [{"key": "name", "type": "text"}]}

    def app(objects: list[Any], actions: list[Any]) -> Any:
        return package_viewer.InstalledApp(id=PID, version=1,
                                           manifest={"objects": objects, "actions": actions})

    see = [{"id": "see", "uses": "object:team.list"}]
    assert _names(app([task], see), [rec]) == {T1: None}  # no object `team`
    assert _names(app([task, team], []), [rec]) == {T1: None}  # no read of `team`
    assert calls == []
    assert _names(app([task, team], see), [rec]) == {T1: "Plant 4"}


@pytest.mark.parametrize("failure", [
    DBAPIError("SELECT", {}, Exception("connection lost")),
    DataError("SELECT", {}, Exception("division by zero")),
    store.QueryError("query_timeout", "The read took too long."),
    store.StoreBusy("busy"),
], ids=["dbapi", "data", "timeout", "busy"])
def test_a_failed_names_read_gives_none_in_a_rolled_back_savepoint(
        monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    def fail(ids: list[str]) -> Any:
        raise failure

    _stub_store(monkeypatch, fail)
    db = _Db()
    got = _names(SimpleNamespace(id=PID, manifest=_READS_TEAM), [_rec({"team": {"id": T1}})], db)
    assert got == {T1: None}
    assert (db.nested, db.rolled_back) == (1, 1)


@pytest.mark.parametrize("failure", [
    ProgrammingError("SELECT", {}, Exception("syntax error")),
    TypeError("a fault of the code"),
    asyncio.CancelledError(),
], ids=["programming", "type", "cancel"])
def test_a_cancel_and_a_programming_error_are_not_swallowed(
        monkeypatch: pytest.MonkeyPatch, failure: BaseException) -> None:
    def fail(ids: list[str]) -> Any:
        raise failure

    _stub_store(monkeypatch, fail)
    with pytest.raises(type(failure)):
        _names(SimpleNamespace(id=PID, manifest=_READS_TEAM), [_rec({"team": {"id": T1}})])


def test_the_cap_of_200_ids_is_one_for_the_whole_page_in_a_stable_order(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_store(monkeypatch, lambda ids: dict.fromkeys(ids, "named"))
    both = {"actions": [{"id": "a", "uses": "object:team.get"},
                        {"id": "b", "uses": "object:site.list"}]}
    teams = [f"00000000-0000-0000-0000-{i:012d}" for i in range(150)]
    sites = [f"00000000-0000-0000-0001-{i:012d}" for i in range(150)]
    # Record by record, then field by field: team 0, site 0, team 1, site 1, ...
    records = [_rec({"team": {"id": t}, "site": {"id": s}}) for t, s in zip(teams, sites, strict=True)]
    got = _names(SimpleNamespace(id=PID, manifest=both), records)
    assert len(got) == 300
    assert calls == [("team", teams[:100]), ("site", sites[:100])]
    assert sum(1 for v in got.values() if v == "named") == store.RELATION_NAMES_CAP
    assert all(got[i] is None for i in [*teams[100:], *sites[100:]])
    # The same page gives the same names each time.
    assert _names(SimpleNamespace(id=PID, manifest=both), records) == got


def test_the_page_order_is_record_by_record_then_field_by_field() -> None:
    fields = _fields(_TASK_FIELDS)
    records = [_rec({"team": {"id": "t1"}, "site": {"id": "s1"}}),
               _rec({"team": {"id": "t1"}, "site": {"id": "s2"}})]
    assert invoke._relation_ids(fields, records) == [("team", "t1"), ("site", "s1"),
                                                     ("site", "s2")]


def test_a_run_with_no_viewer_runs_no_names_read(monkeypatch: pytest.MonkeyPatch) -> None:
    async def by_name(db: Any, name: str, *, package_id: str) -> Any:
        return _obj(name, _TASK_FIELDS)

    async def get_record(db: Any, oid: str, rid: str, **kw: Any) -> Any:
        return _rec({"team": {"id": T1}})

    async def no_names(*a: Any, **k: Any) -> Any:
        raise AssertionError("a run with no viewer reads no names")

    monkeypatch.setattr(store, "get_object_by_name", by_name)
    monkeypatch.setattr(store, "get_record", get_record)
    monkeypatch.setattr(invoke, "_relation_names", no_names)
    out = invoke._Outcome(action="peek")
    ref = invoke.parse_uses("object:task.get")
    raw = json.dumps({"id": T1}).encode("utf-8")
    asyncio.run(invoke._run_object_get(_Db(), SimpleNamespace(id=PID, manifest=_READS_TEAM),
                                       ref, raw, out, Viewer("a@x.test"), names=False))
    assert out.record is not None and out.names is None
    # ``test_studio_run_as.py`` checks that the run with no viewer passes
    # names=False to each read.
