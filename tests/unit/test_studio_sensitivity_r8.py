"""SHARE-2a (task 6585): the sensitivity level in the store, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-2.md`` and ``SHARE-2a.md``. Code:
``gateway/studio/objects_store.py`` (``_plan_levels`` and ``set_field_level``). The pure half
is ``test_studio_sensitivity.py``. Two organizations on a promoted scratch database, as the
app role with no BYPASSRLS. Run one R8 suite at a time (see ``test_studio_row_rules_r8.py``).
Without the database every test here SKIPS, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import AccessError, Viewer
from acb_common.studio_fields import FieldError
from acb_common.studio_rules import ConstraintError
from gateway.studio import objects_store as store
from gateway.studio import packages_store
from gateway.studio.objects_store import Write
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_row_rules_r8 import _PACKAGE_INSERT, _PACKAGE_MANIFEST, _run

pytestmark = _DB_GATE

FLAG = "STUDIO_FIELD_SENSITIVITY_ORGS"
TAG = uuid.uuid4().hex[:8]
OWNER = f"owner.{TAG}@share2a.test"
AS_OWNER = Viewer(OWNER)
CASES = [c for c in json.loads((Path(__file__).resolve().parents[1] /
         "fixtures/studio_sensitivity_cases.json").read_text(encoding="utf-8"))["cases"] if c["at"]]
HR = [{"role": "hr", "read": "all", "write": "all"}]
ADD = {"fn": "add", "args": [{"ref": "a"}, {"ref": "b"}]}
SUM = [{"name": "sum", "kind": "formula", "target": "total", "expr": ADD, "rounding": "half_up"}]


def _pay(level: Any = None, *, rules: Any = (), access: Any = None, total: Any = None,
         **a: Any) -> dict[str, Any]:
    """The object ``pay`` with ``total = a + b``. *level* is the level of ``a``."""
    def field(key: str, sensitivity: Any, **more: Any) -> dict[str, Any]:
        level = {} if sensitivity is None else {"sensitivity": sensitivity}
        return {"key": key, "type": "number", **level, **more}

    out = {"name": "pay", "rules": list(rules),
           "fields": [field("a", level, **a), field("b", None), field("total", total)]}
    return out if access is None else {**out, "access": access}


@pytest.fixture()
def w(promoted, monkeypatch):  # noqa: F811
    """One new package in each org. The flag lists org A only."""
    p, made = promoted, {}
    monkeypatch.setenv(FLAG, str(p.org_a))
    get_settings.cache_clear()
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            made[org] = str(c.execute(text(_PACKAGE_INSERT), {
                "s": f"share2a-{TAG}-{uuid.uuid4().hex[:8]}", "oe": OWNER, "org": org,
                "manifest": _PACKAGE_MANIFEST}).scalar_one())

    def flag(value: str) -> None:
        monkeypatch.setenv(FLAG, value)
        get_settings.cache_clear()

    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b, pkg=made, flag=flag)
    get_settings.cache_clear()
    with p.admin_engine.begin() as c:
        ids = {"ids": list(made.values())}
        c.execute(text("DELETE FROM studio_objects WHERE package_id = ANY(CAST(:ids AS uuid[]))"), ids)
        c.execute(text("DELETE FROM apps WHERE id = ANY(CAST(:ids AS uuid[]))"), ids)


def _sync(w: Any, *objects: dict[str, Any], org: Any = None, exports: Any = None) -> Any:
    org = org or w.a

    async def go() -> Any:
        async with tenant_session(org) as db:
            return await store.sync_objects(db, OWNER, package_id=w.pkg[org], objects=objects,
                                            exports=exports)
    return _run(w.p, go)


def _refused(w: Any, *objects: dict[str, Any], org: Any = None,
             exports: Any = None) -> list[tuple[str, str, Any]]:
    before = _specs(w, org)
    with pytest.raises(store.ObjectsOutOfSync) as bad:
        _sync(w, *objects, org=org, exports=exports)
    assert _specs(w, org) == before, "a refused publish wrote a row"
    return [(p.kind, p.object, p.field) for p in bad.value.problems]


def _specs(w: Any, org: Any = None) -> dict[str, Any]:
    """The raw spec of each field, and the raw access of each object."""
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT o.name, o.access, f.key, f.spec, f.hot FROM studio_objects o "
            "JOIN studio_object_fields f ON f.object_id = o.id "
            "WHERE o.package_id = CAST(:p AS uuid)"), {"p": w.pkg[org or w.a]}).all()
    return {f"{r[0]}.{r[2]}": (r[3], r[4], r[1]) for r in rows}


def _levels(w: Any, org: Any = None) -> dict[str, str]:
    return {k: v[0]["sensitivity"] for k, v in _specs(w, org).items() if "sensitivity" in v[0]}


def _in(w: Any, act: Any, org: Any = None) -> Any:
    """Run ``act(db, object pay, package id)`` in one session."""
    org = org or w.a

    async def go() -> Any:
        async with tenant_session(org) as db:
            obj = await store.get_object_by_name(db, "pay", package_id=w.pkg[org])
            return await act(db, obj, w.pkg[org])
    return _run(w.p, go)


def _record(w: Any, *, gone: bool = False) -> None:
    async def act(db: Any, obj: Any, pid: str) -> None:
        [made] = await store.apply_writes(db, OWNER, package_id=pid, viewer=AS_OWNER, writes=[
            Write("create", obj.id, data={"a": 1, "b": 2})])
        if gone:
            await store.apply_writes(db, OWNER, package_id=pid, viewer=AS_OWNER, writes=[
                Write("delete", obj.id, made.id)])
    _in(w, act)


KIND = store.SENSITIVITY_REFUSED


def test_r8_with_the_flag_off_a_new_level_and_a_new_reveal_are_refused(w) -> None:
    reveal = [{**HR[0], "reveal": ["b"]}]
    assert _refused(w, _pay("personal"), org=w.b) == [(KIND, "pay", "a")]
    assert _refused(w, _pay(access=reveal), org=w.b) == [(KIND, "pay", "b")]
    # An app with neither writes the rows of before, in each org.
    for org in (w.a, w.b):
        assert _sync(w, _pay(access=HR), org=org).levels_set == ()
    plain = {"many": False, "required": False}
    assert _specs(w, w.a) == _specs(w, w.b) == {
        f"pay.{k}": (plain, False, HR) for k in ("a", "b", "total")}
    assert _refused(w, _pay("personal", access=reveal), org=w.b) == [(KIND, "pay", "a"), (KIND, "pay", "b")]
    assert _sync(w, _pay("personal", access=reveal)).access_set == ("pay",)


def test_r8_a_stored_level_binds_with_the_flag_off(w) -> None:
    _sync(w, _pay("personal", access=HR))
    w.flag("")
    assert not _sync(w, _pay("personal", access=HR)).changed
    assert _refused(w, _pay("restricted", access=HR)) == [(KIND, "pay", "a")]
    assert _refused(w, _pay("normal", access=HR)) == [(KIND, "pay", "a")]
    # The taint of a stored level needs no flag.
    assert _sync(w, _pay("personal", rules=SUM, access=HR)).levels_set == (("pay", "total", "personal"),)


def test_r8_a_raise_is_stored_also_over_records(w) -> None:
    _sync(w, _pay(access=HR))
    _record(w)
    assert _sync(w, _pay("personal", access=HR)).levels_set == (("pay", "a", "personal"),)
    assert _sync(w, _pay("restricted", access=HR)).levels_set == (("pay", "a", "restricted"),)
    assert _levels(w) == {"pay.a": "restricted"}


@pytest.mark.parametrize("gone", [False, True], ids=["a record", "history only"])
def test_r8_a_lower_level_is_refused_over_a_record_or_over_history(w, gone) -> None:
    _sync(w, _pay("restricted", access=HR))
    _record(w, gone=gone)
    for level in ("personal", "normal"):
        assert _refused(w, _pay(level, access=HR)) == [(KIND, "pay", "a")]

    async def direct(db: Any, obj: Any, _pid: str) -> None:
        with pytest.raises(store.ObjectStoreError, match="cannot go down"):
            await store.set_field_level(db, obj.id, "a", "personal")
    _in(w, direct)


def test_r8_a_lower_level_passes_with_no_record_and_no_history(w) -> None:
    _sync(w, _pay("restricted", access=HR))
    assert _sync(w, _pay("normal", access=HR)).levels_set == (("pay", "a", "normal"),)
    assert _levels(w) == {}


def test_r8_a_manifest_with_no_level_keeps_the_stored_one(w) -> None:
    """An older version, or a rollback to one, holds no level. The publish passes, and the
    stored level stays and still binds."""
    _sync(w, _pay("restricted", access=HR))
    _record(w)
    assert not _sync(w, _pay(access=HR)).changed
    assert _levels(w) == {"pay.a": "restricted"}
    assert _refused(w, _pay(access=HR, hot=True)) == [(KIND, "pay", "a")]
    assert _refused(w, _pay()) == [(KIND, "pay", "a")]


def test_r8_a_derived_level_is_stored_and_stays_after_its_rule_goes(w) -> None:
    _sync(w, _pay("personal", rules=SUM, access=HR))
    assert _levels(w) == {"pay.a": "personal", "pay.total": "personal"}
    _record(w)
    assert _sync(w, _pay("personal", access=HR)).rules_set == ("pay",)
    assert _levels(w) == {"pay.a": "personal", "pay.total": "personal"}
    assert _refused(w, _pay("personal", access=HR, total="normal")) == [(KIND, "pay", "total")]


def _raises(w: Any, *objects: dict[str, Any]) -> list[str]:
    with pytest.raises(store.ObjectsOutOfSync) as bad:
        _sync(w, *objects)
    assert {p.kind for p in bad.value.problems} == {KIND}
    return [p.message for p in bad.value.problems]


def test_r8_a_raise_that_drops_the_formula_in_one_publish_raises_the_target(w) -> None:
    _sync(w, _pay(rules=SUM, access=HR))
    _record(w)
    done = _sync(w, _pay("restricted", access=HR))
    assert done.levels_set == (("pay", "a", "restricted"), ("pay", "total", "restricted"))
    assert _levels(w) == {"pay.a": "restricted", "pay.total": "restricted"}


def test_r8_a_dropped_formula_refuses_a_raise_that_its_target_cannot_take(w) -> None:
    hot = _pay(rules=SUM, access=HR)
    hot["fields"][2]["hot"] = True
    _sync(w, hot)
    _record(w)
    before = _specs(w)
    raised = _pay("restricted", access=HR)
    raised["fields"][2]["hot"] = True
    [text_] = _raises(w, raised)
    assert "`total`" in text_ and "`pay.a`" in text_ and "hot" in text_
    assert _specs(w) == before


def test_r8_a_rollback_changes_no_stored_level_and_the_publish_after_it_refuses(w) -> None:
    """``packages_store.rollback`` calls no sync. The publish of the old draft is an ordinary one.
    Its text gives the way out: with no ``sensitivity``, the publish passes and the level stays."""
    async def save(level: str) -> None:
        async with tenant_session(w.a) as db:
            pkg = await packages_store.get_package(db, OWNER, w.pkg[w.a])
            manifest = {**pkg.manifest, "roles": ["hr"], "objects": [_pay(level, access=HR)]}
            assert await packages_store.update_manifest(
                db, OWNER, w.pkg[w.a], manifest, author=packages_store.NO_HISTORY)
            done = await packages_store.publish_version(db, OWNER, w.pkg[w.a], "", catalog={})
            await store.sync_objects(db, OWNER, package_id=w.pkg[w.a],
                                     objects=done.manifest["objects"])

    async def back() -> Any:
        async with tenant_session(w.a) as db:
            return await packages_store.rollback(db, OWNER, w.pkg[w.a], 1, catalog={},
                                                 author=packages_store.NO_HISTORY)

    _run(w.p, lambda: save("normal"))
    _record(w)
    _run(w.p, lambda: save("restricted"))
    before = _specs(w)
    old = _run(w.p, back).manifest["objects"]
    assert old[0]["fields"][0]["sensitivity"] == "normal"
    assert _specs(w) == before and _levels(w) == {"pay.a": "restricted"}
    [text_] = _raises(w, *old)
    assert "cannot go down" in text_ and "Remove `sensitivity` to keep it" in text_
    del old[0]["fields"][0]["sensitivity"]
    assert not _sync(w, *old).changed
    assert _levels(w) == {"pay.a": "restricted"}


@pytest.mark.parametrize("dropped", [False, True], ids=["the rule stays", "the rule goes"])
def test_r8_a_raise_of_a_source_raises_a_roll_up_of_another_object(w, dropped) -> None:
    team = {"name": "team", "fields": [{"key": "cost", "type": "number"}], "rules": [
        {"name": "cost", "kind": "rollup", "target": "cost", "source": "pay", "via": "team",
         "agg": "sum", "field": "a"}]}
    after = {**team, "rules": []} if dropped else team

    def pay(level: Any, **more: Any) -> dict[str, Any]:
        out = {**_pay(level, hot=level != "restricted"), **more}
        out["fields"].append({"key": "team", "type": "relation", "to": "team", "hot": True})
        return out

    _sync(w, team, pay(None))
    _record(w)
    if dropped:  # `team` is open, so `cost` cannot take the level.
        before = _specs(w)
        [text_] = _raises(w, after, pay("restricted", rules=[], access=HR))
        assert "`cost`" in text_ and "`pay.a`" in text_ and "`team` needs `access`" in text_
        assert _specs(w) == before
    assert _sync(w, after, pay("personal")).levels_set == (
        ("team", "cost", "personal"), ("pay", "a", "personal"))


def test_r8_a_target_below_its_source_is_refused(w) -> None:
    for source, target in (("restricted", "normal"), ("restricted", "personal")):
        assert _refused(w, _pay(source, rules=SUM, access=HR, total=target)) == [(KIND, "pay", "total")]
    _sync(w, _pay("restricted", rules=SUM, access=HR))
    assert _levels(w) == {"pay.a": "restricted", "pay.total": "restricted"}


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_r8_the_publish_refuses_each_case_of_the_shared_table(w, case) -> None:
    kinds = {k for k, _, _ in _refused(w, *case["objects"], exports=case.get("exports"))}
    assert kinds <= {KIND, store.FIELD_REFUSED, store.ACCESS_REFUSED}
    assert _specs(w) == {}


def test_r8_a_stored_level_that_the_manifest_leaves_out_refuses_its_export(w) -> None:
    """BRAIN-9a. Version 2 declares no level and exports ``a`` and the formula over it. The
    stored level of ``a`` binds both. Mutation: drop ``export_problems`` of ``_plan_levels``."""
    _sync(w, _pay("personal"))
    gives = [{"object": "pay", "fields": ["a", "b", "total"]}]
    assert _refused(w, _pay(rules=SUM), exports=gives) == [(KIND, "pay", "a"), (KIND, "pay", "total")]
    _sync(w, _pay(rules=SUM), exports=[{"object": "pay", "fields": ["b"]}])


def test_r8_the_direct_calls_of_the_store_refuse_too(w) -> None:
    _sync(w, _pay("restricted", access=HR))

    async def act(db: Any, obj: Any, pid: str) -> None:
        with pytest.raises(AccessError, match="needs `access`"):
            await store.set_access(db, obj.id, None, package_id=pid)
        with pytest.raises(AccessError, match="not a field"):
            await store.set_access(db, obj.id, [{**HR[0], "reveal": ["gone"]}], package_id=pid)
        with pytest.raises(FieldError, match="cannot be hot"):
            await store.set_field_hot(db, obj.id, "a", True)
        with pytest.raises(ConstraintError, match="reads a restricted field"):
            await store.set_constraints(db, obj.id, SUM, package_id=pid)
    _in(w, act)


def test_r8_a_where_on_a_stored_personal_field_is_refused_in_set_access(w) -> None:
    who = {"key": "who", "type": "person", "hot": True, "sensitivity": "personal"}
    _sync(w, {"name": "pay", "fields": [who]})

    async def act(db: Any, obj: Any, pid: str) -> None:
        with pytest.raises(AccessError, match="where"):
            await store.set_access(db, obj.id, [{"role": "hr", "read": {"where": "who = $me"}}],
                                   package_id=pid)
    _in(w, act)


def test_r8_another_org_changes_no_level(w) -> None:
    _sync(w, _pay("personal"))
    pay = _in(w, lambda db, obj, pid: _same(obj))

    async def go() -> bool:
        async with tenant_session(w.b) as db:
            return await store.set_field_level(db, pay.id, "a", "restricted")
    assert _run(w.p, go) is False
    assert _levels(w) == {"pay.a": "personal"}


async def _same(value: Any) -> Any:
    return value


def test_r8_a_reveal_shows_no_hidden_key_yet(w) -> None:
    """A stored level and a stored ``reveal`` make no value more visible. SHARE-2b narrows it."""
    _sync(w, _pay("personal", access=[{**HR[0], "hide": ["a"], "reveal": ["a"]}]))
    _record(w)

    async def act(db: Any, obj: Any, pid: str) -> Any:
        return await store.query_records(db, package_id=pid, object_id=obj.id, limit=5,
                                         viewer=Viewer("m@share2a.test", frozenset({"hr"})))
    [row] = _in(w, act).records
    assert set(row.data) == {"b"}
