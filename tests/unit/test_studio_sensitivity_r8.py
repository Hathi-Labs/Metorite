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
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import EDITOR, AccessError, Viewer, parse_access
from acb_common.studio_fields import FieldError
from acb_common.studio_query import QueryError
from acb_common.studio_rules import ConstraintError
from acb_common.studio_sensitivity import field_reads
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
#: The right is under test here, so the viewers read on `app`. `test_studio_surfaces_r8.py` has the rest.
AS_OWNER = Viewer(OWNER, surface="app")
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


def _sync(w: Any, *objects: dict[str, Any], org: Any = None, views: Any = (), actions: Any = (),
          exports: Any = None) -> Any:
    org = org or w.a

    async def go() -> Any:
        async with tenant_session(org) as db:
            return await store.sync_objects(db, OWNER, package_id=w.pkg[org], objects=objects,
                                            reads=field_reads(views, actions), exports=exports)
    return _run(w.p, go)


def _refused(w: Any, *objects: dict[str, Any], org: Any = None, **doc: Any) -> list[tuple[str, str, Any]]:
    before = _specs(w, org)
    with pytest.raises(store.ObjectsOutOfSync) as bad:
        _sync(w, *objects, org=org, **doc)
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


def test_r8_a_view_reads_no_field_that_only_the_stored_level_restricts(w) -> None:
    """SHARE-2c-2. The manifest names no level, so A2 passes it. The formula raises ``total`` too."""
    views = [{"id": "big", "block": "table", "object": "pay",
              "source": {"args": {"filter": [{"field": "total", "op": "gte", "value": 771177}]}}}]
    # An older app may hold the view. The publish that raises the level is refused, with the path and no value.
    _sync(w, _pay(access=HR, rules=SUM), views=views)
    with pytest.raises(store.ObjectsOutOfSync) as bad:
        _sync(w, _pay("restricted", access=HR, rules=SUM), views=views)
    [problem] = bad.value.problems
    assert (problem.kind, problem.object, problem.field) == (KIND, "pay", "total")
    assert "$.views[0].source.args.filter[0].field" in problem.message and "771177" not in problem.message
    _sync(w, _pay("restricted", access=HR, rules=SUM))
    assert _refused(w, _pay(access=HR, rules=SUM), views=views) == [(KIND, "pay", "total")]
    # A column and a personal field stay.
    _sync(w, _pay(access=HR, rules=SUM), views=[{"id": "all", "object": "pay", "columns": ["total"]}])


def test_r8_the_sync_names_each_new_reveal_and_each_lower_level(w) -> None:
    def shown(*keys: str) -> list[dict[str, Any]]:
        return [{**HR[0], "reveal": list(keys)}]
    first = _sync(w, _pay("restricted", access=shown("a")))
    assert first.revealed == (("pay", "hr", "a"),) and first.lowered == ()
    assert _sync(w, _pay("restricted", access=shown("a"))).revealed == ()
    more = _sync(w, _pay("personal", access=shown("a", "b")))
    assert more.revealed == ()  # `b` is a normal field
    assert more.lowered == (("pay", "a", "restricted", "personal"),)
    raised = _sync(w, _pay("restricted", access=shown("a", "b")))
    assert raised.revealed == raised.lowered == () and raised.levels_set == (("pay", "a", "restricted"),)


def test_r8_the_sync_names_each_right_that_no_new_reveal_gives(w) -> None:
    """Fix round, P1: the rights before and after. Mutation: compare the ``reveal`` pairs alone -> red."""
    def grant(*reveal: str, hide: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        return [{**HR[0], "reveal": list(reveal), "hide": list(hide)}]
    # A ``reveal`` that ``hide`` takes back gives nothing, and one of a normal field is not sensitive.
    assert _sync(w, _pay("personal", access=grant("a", "b", hide=("a",)))).revealed == ()
    assert _sync(w, _pay("personal", access=grant("a", "b"))).revealed == (("pay", "hr", "a"),)
    assert _sync(w, _pay("personal", access=HR)).revealed == ()
    # The object opens, and the manifest names no level: the stored one counts.
    opened = _sync(w, _pay(rules=SUM))
    assert opened.revealed == (("pay", "*", "a"), ("pay", "*", "total")) and opened.access_set == ("pay",)
    # Each member read it before, so the role gets nothing new.
    assert _sync(w, _pay("personal", rules=SUM, access=grant("a"))).revealed == ()


def test_r8_a_first_publish_of_an_open_object_names_each_member(w) -> None:
    assert _sync(w, _pay("personal")).revealed == (("pay", "*", "a"),)


def test_r8_a_derived_level_is_stored_and_stays_after_its_rule_goes(w) -> None:
    _sync(w, _pay("personal", rules=SUM, access=HR))
    assert _levels(w) == {"pay.a": "personal", "pay.total": "personal"}
    _record(w)
    assert _sync(w, _pay("personal", access=HR)).rules_set == ("pay",)
    assert _levels(w) == {"pay.a": "personal", "pay.total": "personal"}
    assert _refused(w, _pay("personal", access=HR, total="normal")) == [(KIND, "pay", "total")]


def _plan(w: Any, *objects: dict[str, Any]) -> list[Any]:
    """The problems of a publish, with nothing written."""
    async def act(db: Any, _obj: Any, pid: str) -> list[Any]:
        return (await store._plan_sync(db, await store.list_objects(db, pid), objects))[1]
    return _in(w, act)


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

    async def fill(db: Any, _obj: Any, pid: str) -> None:
        obj = await store.get_object_by_name(db, "team", package_id=pid)
        await store.create_record(db, OWNER, obj.id, {}, package_id=pid, viewer=AS_OWNER)
    if dropped:  # `team` holds no value of the dropped rule yet, so nothing refuses
        assert _plan(w, after, pay("restricted", rules=[], access=HR)) == []
    _in(w, fill)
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
    kinds = {k for k, _, _ in _refused(w, *case["objects"], views=case.get("views", ()),
                                         actions=case.get("actions", ()), exports=case.get("exports"))}
    assert kinds <= {KIND, store.FIELD_REFUSED, store.ACCESS_REFUSED}
    assert _specs(w) == {}


def test_r8_a_stored_level_that_the_manifest_leaves_out_refuses_its_export(w) -> None:
    """BRAIN-9a. Version 2 declares no level and exports ``a`` and the formula over it. The
    stored level of ``a`` binds both. Mutation: drop ``export_problems`` of ``_plan_levels``."""
    _sync(w, _pay("personal"))
    gives = [{"object": "pay", "fields": ["a", "b", "total"]}]
    assert _refused(w, _pay(rules=SUM), exports=gives) == [(KIND, "pay", "a"), (KIND, "pay", "total")]
    _sync(w, _pay(rules=SUM), exports=[{"object": "pay", "fields": ["b"]}])


def test_r8_one_publish_that_lowers_a_level_and_exports_the_field_names_the_lower_level(w) -> None:
    """BRAIN-9a. The sync takes the export only because the level goes down, and the answer says so.
    With a record, the level stays and so does the refusal. Mutation: drop ``exports`` of ``_plan_sync``."""
    gives = [{"object": "pay", "fields": ["a"]}]
    _sync(w, _pay("personal"))
    assert _refused(w, _pay("personal"), exports=gives) == [(KIND, "pay", "a")]
    done = _sync(w, _pay("normal"), exports=gives)
    assert done.lowered == (("pay", "a", "personal", "normal"),) and _levels(w) == {}
    _sync(w, _pay("personal"))
    _record(w)
    assert (KIND, "pay", "a") in _refused(w, _pay("normal"), exports=gives)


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


# ── SHARE-2b (task 6586): the right ─────────────────────────────────────────
#
# One app, the same in each org. ``pay`` has ``access``: ``hr`` reveals each sensitive field, and
# ``clerk`` reads and writes all and reveals none. ``audit`` reveals them and does not write. ``mine``
# reads the own record. ``contact`` and ``rate`` are open. ``run`` adds ``pay``, ``club`` adds
# ``contact``, and ``pay.price`` picks a row of ``rate``.
#
# The mutations of the store, each run on 2026-12-23 in a scratch copy, are in the PR of SHARE-2b.

ME, REVEAL = f"me.{TAG}@share2a.test", ["mail", "amount", "iban", "price", "total"]
HRV, CLERK, AUDIT, BOTH, MINE = (
    Viewer(ME, frozenset(r), surface="app") for r in (
        {"hr"}, {"clerk"}, {"audit"}, {"clerk", "audit"}, {"mine"}))
#: A member with no role, on no surface.
NOBODY = Viewer(ME)
#: Each secret value is unique in the app, so one of them in an answer is a leak.
SECRETS = ("zq1@secret.test", "987654987654", "ZQIBAN77", "432143214321", "987654987655", "zqname", "555123555123",
           "770037700377", "770037700378")


def _f(key: str, kind: str = "number", level: str | None = None, **more: Any) -> dict[str, Any]:
    return {"key": key, "type": kind, **({"sensitivity": level} if level else {}), **more}


def _roll(source: str, field: str, via: str) -> dict[str, Any]:
    return {"name": "cost", "kind": "rollup", "target": "cost", "source": source, "via": via,
            "agg": "sum", "field": field}


def _plus_one(target: str, ref: str, plus: str) -> dict[str, Any]:
    return {"name": f"f_{target}", "kind": "formula", "target": target, "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": ref}, {"ref": plus}]}}


def _flow(reads: str) -> dict[str, Any]:
    return {"name": "flow", "kind": "state_machine", "field": "status", "initial": "open",
            "moves": [{"from": "open", "to": "done", "guard": [
                {"field": reads, "op": "gt", "value": 500_000}]}]}


STATUS = _f("status", "select", options=["open", "done"], hot=True)
APP: list[dict[str, Any]] = [
    {"name": "run", "fields": [_f("name", "text"), _f("cost")], "rules": [_roll("pay", "amount", "run")],
     "access": [{"role": r, "read": "all", "write": "all", **({"reveal": ["cost"]} if r != "clerk" else {})}
                for r in ("hr", "clerk", "audit", "lead")]},
    {"name": "rate", "fields": [_f("grade", "text", hot=True), _f("price", level="personal")]},
    {"name": "pay", "fields": [
        _f("who", "person", hot=True), _f("note", "text"), _f("mail", "email", "personal", hot=True),
        _f("amount", level="personal", hot=True), _f("iban", "text", "restricted"),
        _f("grade", "text"), _f("price"), _f("plus"), _f("total"),
        _f("run", "relation", to="run", hot=True), STATUS],
     "rules": [_plus_one("total", "amount", "plus"), _flow("amount"),
               {"name": "one_mail", "kind": "unique", "fields": ["mail"]},
               {"name": "p", "kind": "lookup", "target": "price", "source": "rate", "field": "price",
                "match": [{"field": "grade", "ref": "grade"}]}],
     "access": [{"role": "hr", "read": "all", "write": "all", "reveal": REVEAL},
                {"role": "clerk", "read": "all", "write": "all"}, {"role": "lead", "read": "all"},
                {"role": "audit", "read": "all", "reveal": REVEAL},
                {"role": "mine", "read": {"where": "who = $me"}, "write": "all", "reveal": ["mail"]}]},
    {"name": "club", "fields": [_f("name", "text"), _f("cost")], "rules": [_roll("contact", "fee", "club")],
     "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["cost"]}]},
    {"name": "contact", "fields": [
        _f("name", "text", "personal"), _f("fee", level="personal", hot=True), _f("note", "text"),
        _f("up", "relation", to="contact", hot=True), _f("club", "relation", to="club", hot=True),
        _f("plus"), _f("total"), STATUS],
     "rules": [{"name": "tree", "kind": "hierarchy", "field": "up"}, _plus_one("total", "fee", "plus"),
               _flow("fee"), {"name": "one_name", "kind": "unique", "fields": ["fee"]}]},
]
#: The keys that a viewer with no right gets, and the ones that each level hides.
PAY_SECRET, CONTACT_SECRET = set(REVEAL), {"name", "fee", "total"}


@pytest.fixture()
def right(w):
    """The app in each org, with one record of each object and one deleted ``pay``."""
    w.flag(f"{w.a},{w.b}")
    w.ids = {}

    async def build(org: Any) -> dict[str, str]:
        async with tenant_session(org) as db:
            done = await store.sync_objects(db, OWNER, package_id=w.pkg[org], objects=APP)
            oid = {o.name: o.id for o in await store.list_objects(db, w.pkg[org])}
            assert done.changed

            async def add(name: str, /, **data: Any) -> str:
                [made] = await store.apply_writes(db, OWNER, package_id=w.pkg[org], viewer=AS_OWNER,
                                                  writes=[Write("create", oid[name], data=data)])
                return made.id
            ids = {"run": await add("run", name="June"), "club": await add("club", name="Chess")}
            await add("rate", grade="A", price=432143214321)
            ids["pay"] = await add("pay", who=ME, note="hello", mail=SECRETS[0], amount=987654987654, plus=1,
                                   iban="ZQIBAN77", grade="A", run={"id": ids["run"]})
            ids["contact"] = await add("contact", name="zqname", fee=770037700377, plus=1, note="hi",
                                       club={"id": ids["club"]})
            return {**{f"o_{k}": v for k, v in oid.items()}, **ids}
    for org in (w.a, w.b):
        w.ids[org] = _run(w.p, lambda org=org: build(org))
    # An amount that no other answer holds, in the history of the record only.
    _change(w, AS_OWNER, "pay", {"amount": 555123555123})
    _change(w, AS_OWNER, "pay", {"amount": 987654987654})
    return w


def _with(w: Any, act: Any, org: Any = None) -> Any:
    """Run ``act(db, package id, ids)`` in one session."""
    org = org or w.a

    async def go() -> Any:
        async with tenant_session(org) as db:
            return await act(db, w.pkg[org], w.ids[org])
    return _run(w.p, go)


def _change(w: Any, viewer: Viewer, name: str, data: dict[str, Any], *, new: bool = False) -> Any:
    write = (lambda i: Write("create", i[f"o_{name}"], data=data)) if new else (
        lambda i: Write("update", i[f"o_{name}"], i[name], data))
    return _with(w, lambda db, pid, i: store.apply_writes(
        db, viewer.email, package_id=pid, viewer=viewer, writes=[write(i)]))[0]


def _why(w: Any, viewer: Viewer, name: str, data: dict[str, Any], *, new: bool = False) -> str:
    with pytest.raises(store.BatchError) as bad:
        _change(w, viewer, name, data, new=new)
    return f"{type(bad.value.cause).__name__}: {bad.value.cause}"


#: Each reader of a value in the store: ``read(db, package, ids, object, viewer)``.
READERS: dict[str, Any] = {
    "get": lambda db, p, i, n, v: store.get_record(db, i[f"o_{n}"], i[n], package_id=p, viewer=v),
    "list": lambda db, p, i, n, v: store.query_records(db, package_id=p, object_id=i[f"o_{n}"], viewer=v),
    "find": lambda db, p, i, n, v: store.query_records(
        db, package_id=p, object_id=i[f"o_{n}"], viewer=v,
        filter=[{"field": "note", "op": "contains", "value": "h"}]),
    "history": lambda db, p, i, n, v: store.list_record_changes(
        db, i[f"o_{n}"], i[n], package_id=p, viewer=v),
    "echo": lambda db, p, i, n, v: store.apply_writes(db, v.email, package_id=p, viewer=v, writes=[
        Write("update", i[f"o_{n}"], i[n], {"note": "ho"})]),
}


def _data(answer: Any) -> dict[str, Any]:
    """The values of the one record that *answer* holds, or of its history."""
    if isinstance(answer, store.ChangePage):
        return {k: v for c in answer.changes for k, v in c.changes.items()}
    if isinstance(answer, store.RecordPage):
        [rec] = answer.records
        return rec.data
    return (answer[0] if isinstance(answer, list) else answer).data


def _no_trace(answer: Any) -> None:
    said = repr(answer)
    assert not [s for s in SECRETS if s in said], said


@pytest.mark.parametrize("reader", READERS)
def test_r8_a_reader_gives_a_sensitive_value_with_the_right_only(right, reader) -> None:
    """Fence of ``scope_for(sensitive=)``. An ``access`` object: the owner and a role that reveals."""
    for org in (right.a, right.b):
        for viewer in (AS_OWNER, HRV):
            data = _data(_with(right, lambda d, p, i, v=viewer: READERS[reader](d, p, i, "pay", v), org))
            assert set(data) & PAY_SECRET == PAY_SECRET, (reader, viewer.roles)
        answer = _with(right, lambda d, p, i: READERS[reader](d, p, i, "pay", CLERK), org)
        assert not set(_data(answer)) & PAY_SECRET and "note" in _data(answer)
        _no_trace(answer)
    # A record that a row rule reads, with one field revealed.
    data = _data(_with(right, lambda d, p, i: READERS[reader](d, p, i, "pay", MINE)))
    assert set(data) & PAY_SECRET == {"mail"}


@pytest.mark.parametrize("reader", [*READERS, "tree"])
@pytest.mark.parametrize("viewer", ["no install", "+editor", "installed reader"])
def test_r8_an_open_object_gives_a_personal_value_on_the_app_only(right, reader, viewer) -> None:
    """Fence of ``withheld_keys``. ``scope.open`` is True here, so ``_View.hidden`` must not stop at it."""
    held = {o["name"]: parse_access(o.get("access")) for o in APP}
    who = {"no install": NOBODY, "+editor": Viewer(ME, frozenset({EDITOR}), installed=held),
           "installed reader": Viewer(ME, installed=held)}[viewer]
    if reader == "echo" and viewer == "installed reader":
        assert _why(right, who, "contact", {"note": "x"}).startswith("AccessDenied")
        return
    read = READERS.get(reader) or (lambda db, p, i, n, v: store.read_tree(
        db, package_id=p, object_id=i[f"o_{n}"], viewer=v))
    for org in (right.a, right.b):
        full = _with(right, lambda d, p, i: read(d, p, i, "contact", AS_OWNER), org)
        assert "zqname" in repr(full) and "770037700377" in repr(full)
        on_app = _with(right, lambda d, p, i: read(d, p, i, "contact", replace(who, surface="app")), org)
        assert "zqname" in repr(on_app) and "770037700378" in repr(on_app)
        answer = _with(right, lambda d, p, i: read(d, p, i, "contact", who), org)
        _no_trace(answer)
        assert "'note'" in repr(answer) and "'name'" not in repr(answer) and "'total'" not in repr(answer)


def test_r8_a_roll_up_a_lookup_and_a_formula_need_the_right_to_each_input(right) -> None:
    def cost(name: str, viewer: Viewer) -> Any:
        return _data(_with(right, lambda d, p, i: READERS["get"](d, p, i, name, viewer))).get("cost")
    # `run.cost` adds `pay.amount`. `clerk` has the right to neither.
    assert cost("run", AS_OWNER) == cost("run", HRV) == 987654987654 and cost("run", CLERK) is None
    # `lead` reveals the target and not its input, so the target stays hidden.
    assert cost("run", Viewer(ME, frozenset({"lead"}), surface="app")) is None
    # `club.cost` adds `contact.fee` of an OPEN object. The app shows it to a role that reveals it.
    assert cost("club", AS_OWNER) == cost("club", HRV) == 770037700377
    # A chat gets no value of an open object, so no roll-up of one, and the owner gets none too.
    for viewer in (AS_OWNER, HRV):
        assert cost("club", replace(viewer, surface="chat")) is None
        seen = _with(right, lambda d, p, i, v=viewer: READERS["get"](d, p, i, "pay", replace(v, surface="chat")))
        assert "price" not in seen.data and seen.data["total"] == 987654987655


def _query(w: Any, viewer: Viewer, name: str, org: Any = None, **q: Any) -> str:
    """The text of a query, or ``ok``. With *group* or *sum* it is an aggregate."""
    async def act(db: Any, pid: str, ids: Any) -> str:
        at = {"package_id": pid, "object_id": ids[f"o_{name}"], "viewer": viewer}
        try:
            if "group" in q or "sum" in q:
                await store.aggregate_records(
                    db, **at, group_by={"field": q["group"]} if "group" in q else None,
                    measures=[{"op": "sum", "field": q["sum"]}] if "sum" in q else None)
            else:
                await store.query_records(db, **at, **q)
        except QueryError as exc:
            return f"{exc.code}: {exc}"
        return "ok"
    return _with(w, act, org)


def _asks(key: str, value: Any) -> list[dict[str, Any]]:
    return [{"filter": [{"field": key, "op": "eq", "value": value}]}, {"sort": {"field": key}},
            {"group": key}, {"sum": key}]


def test_r8_a_query_on_a_key_with_no_right_is_refused_with_one_text(right) -> None:
    """No row, no count and no group follows the value, also on an open object."""
    for viewer, name, key, hit, miss in ((CLERK, "pay", "amount", 987654987654, 1), (CLERK, "pay", "mail", SECRETS[0], "x@y.test"),
                                         (NOBODY, "contact", "fee", 770037700377, 1), (CLERK, "pay", "iban", "ZQIBAN77", "x")):
        for org in (right.a, right.b):
            said = [{_query(right, viewer, name, org, **a), _query(right, viewer, name, org, **b)}
                    for a, b in zip(_asks(key, hit), _asks(key, miss), strict=True)]
            why = "sensitive" if viewer is NOBODY else "hidden from you"
            assert all(len(t) == 1 and f"`{key}` is {why}" in next(iter(t)) for t in said), said
    assert _query(right, HRV, "pay", **_asks("mail", SECRETS[0])[0]) == "ok"
    assert _query(right, HRV, "pay", sum="amount") == _query(right, AS_OWNER, "contact", sum="fee") == "ok"


def test_r8_a_query_on_a_restricted_key_is_refused_to_the_owner_too(right) -> None:
    for viewer in (AS_OWNER, HRV):
        said = [_query(right, viewer, "pay", **a) for a in _asks("iban", "ZQIBAN77")]
        assert all("`iban` is restricted" in t for t in said), said


def test_r8_a_write_needs_the_right_and_gets_one_text_for_each_value(right) -> None:
    for new in (False, True):
        for key, values in (("mail", (SECRETS[0], "new@x.test", None)), ("amount", (987654987654, 1)),
                            ("iban", ("ZQIBAN77", ""))):
            said = {_why(right, CLERK, "pay", {key: v}, new=new) for v in values if v is not None or not new}
            assert len(said) == 1 and f"`{key}`" in next(iter(said)), said
    # A role that only reveals gives no write, and a role that writes and does not reveal gains none.
    assert _why(right, AUDIT, "pay", {"note": "x"}).startswith("AccessDenied")
    assert {_why(right, BOTH, "pay", {"amount": n}) for n in (1, 2, 500_001)} == {
        "AccessDenied: Your roles cannot set `amount` of `pay`. The role that changes this record hides it."}
    assert "amount" in _data(_with(right, lambda d, p, i: READERS["get"](d, p, i, "pay", BOTH)))
    # With the right, the write passes. The answer holds the value, and the clerk still writes the rest.
    assert _change(right, HRV, "pay", {"amount": 700_000}).data["amount"] == 700_000
    _no_trace(_change(right, CLERK, "pay", {"note": "x", "who": ME}, new=True))


@pytest.mark.parametrize("key", ["status", "plus"])
def test_r8_no_rule_over_a_sensitive_value_answers_a_viewer_with_no_right(right, key) -> None:
    """A guard and a formula read `amount`. The bisection moves the STORED value under one write."""
    said = set()
    for amount in (1, 499_999, 500_001, 999_999_999_999_999):
        with right.p.admin_engine.begin() as c:
            c.execute(text("UPDATE studio_records SET data = data || jsonb_build_object('amount', CAST(:n AS bigint)) "
                           "WHERE id = CAST(:r AS uuid)"), {"n": amount, "r": right.ids[right.a]["pay"]})
        said.add(_why(right, CLERK, "pay", {key: "done" if key == "status" else 5}))
    assert len(said) == 1 and next(iter(said)).startswith("AccessDenied"), said


def test_r8_a_create_of_a_viewer_with_no_right_is_refused_for_a_required_sensitive_field(right) -> None:
    need = {"name": "need", "fields": [_f("note", "text"), _f("pin", "text", "restricted", required=True)],
            "access": [{"role": "hr", "read": "all", "write": "all", "reveal": ["pin"]},
                       {"role": "clerk", "read": "all", "write": "all"}]}

    async def act(db: Any, pid: str, _ids: Any) -> list[str]:
        await store.sync_objects(db, OWNER, package_id=pid, objects=[*APP, need])
        obj, said = await store.get_object_by_name(db, "need", package_id=pid), []
        for data in ({"note": "x"}, {"note": "x", "pin": None}, {"pin": "1"}, {"pin": "2"}):
            with pytest.raises(store.BatchError) as bad:
                await store.apply_writes(db, ME, package_id=pid, viewer=CLERK,
                                         writes=[Write("create", obj.id, data=data)])
            said.append(str(bad.value.cause))
        assert await store.create_record(db, ME, obj.id, {"pin": "1"}, package_id=pid, viewer=HRV)
        return said
    none, null, one, two = _with(right, act)
    assert none == null and one == two and "`pin`" in none and "`pin`" in one


def test_r8_an_editor_writes_a_personal_field_of_an_open_object_and_no_answer_holds_it(right) -> None:
    held = {o["name"]: parse_access(o.get("access")) for o in APP}
    editor = Viewer(ME, frozenset({EDITOR}), installed=held)
    done = _change(right, editor, "contact", {"fee": 600_001, "name": "zqname"}, new=True)
    assert set(done.data) == {"status"}
    owner = _with(right, lambda d, p, i: store.get_record(
        d, i["o_contact"], done.id, package_id=p, viewer=AS_OWNER))
    assert owner.data["fee"] == 600_001
    # The refusal of a rule names no field and no value. The owner gets the words of the rule.
    other = [_why(right, v, "contact", {"fee": 600_001}, new=True) for v in (editor, NOBODY, AS_OWNER)]
    assert other[0] == other[1] == ("ConstraintViolation: Rule `one_name` of object `contact` refuses this "
                                    "write. Ask the owner of the app why.") != other[2]
    # A reader of an install writes nothing.
    assert _why(right, Viewer(ME, installed=held), "contact", {"fee": 5}).startswith("AccessDenied")


TEAM: list[dict[str, Any]] = [
    {"name": "team", "fields": [_f("note", "text"), _f("bio", "longText", "personal"), _f("cost")],
     "rules": [_roll("line", "amount", "team")]},
    {"name": "line", "fields": [_f("amount", hot=True), _f("team", "relation", to="team", hot=True)]},
]
#: `total` holds a personal value of the open object `part`. Its group rule reads other records.
STOCK: list[dict[str, Any]] = [
    {"name": "part", "fields": [_f("fee", level="personal", hot=True),
                                _f("stock", "relation", to="stock", hot=True)]},
    {"name": "stock", "fields": [_f("who", "person", hot=True), _f("kind", "text", hot=True), _f("cost"),
                                 _f("plus"), _f("total", hot=True)],
     "rules": [_roll("part", "fee", "stock"), _plus_one("total", "cost", "plus"),
               {"name": "floor", "kind": "group_sum_min", "field": "total", "group_by": ["kind"], "min": 0}],
     "access": [{"role": "hr", "read": {"where": "who = $me"}, "write": "all",
                 "reveal": ["cost", "total"]}]},
]


def _extra(w: Any, objects: list[dict[str, Any]], act: Any) -> Any:
    """Run ``act(write, ids)`` over APP with *objects*. ``write(viewer, op, name, id, data)`` is one batch."""
    async def go(db: Any, pid: str, _ids: Any) -> Any:
        await store.sync_objects(db, OWNER, package_id=pid, objects=[*APP, *objects])
        oid = {o.name: o.id for o in await store.list_objects(db, pid)}

        async def write(viewer: Viewer, op: str, name: str, rid: str | None = None,
                        data: dict[str, Any] | None = None) -> Any:
            return (await store.apply_writes(db, viewer.email, package_id=pid, viewer=viewer, writes=[
                Write(op, oid[name], rid, data)]))[0]

        async def read(name: str, rid: str) -> dict[str, Any]:
            return (await store.get_record(db, oid[name], rid, package_id=pid, viewer=AS_OWNER)).data
        return await act(write, read)
    return _with(w, go)


@pytest.mark.parametrize("save", ["the record", "a child"])
@pytest.mark.parametrize("who", ["an editor", "a member with no install"])
def test_r8_a_value_that_only_the_surface_withholds_blocks_no_write(right, who, save) -> None:
    """The right decides a write, and the surface does not. The largest size of `bio` is over
    the cap of a record, so a save that counts it at that size refuses each longer value."""
    held = {o["name"]: parse_access(o.get("access")) for o in [*APP, *TEAM]}
    viewer = Viewer(ME, frozenset({EDITOR}), installed=held) if who == "an editor" else NOBODY

    async def act(write: Any, read: Any) -> None:
        team = (await write(AS_OWNER, "create", "team", data={"note": "hi", "bio": "zqbio"})).id
        if save == "the record":
            done = await write(viewer, "update", "team", team, {"note": "hi" * 40})
            assert done.data["note"] == "hi" * 40 and "bio" not in done.data
            return
        line = (await write(viewer, "create", "line", data={"amount": 7, "team": {"id": team}})).id
        await write(viewer, "update", "line", line, {"amount": 1_234_567})
        assert (await read("team", team))["cost"] == 1_234_567
        await write(viewer, "delete", "line", line)
        await write(viewer, "delete", "team", team)
    _extra(right, TEAM, act)


def test_r8_a_delete_reads_the_right_and_not_the_surface(right) -> None:
    """The viewer has the right to `total`, and an open object withholds its source. The
    delete lowers no group, so the group rule reads no record of another member."""
    async def act(write: Any, read: Any) -> None:
        rows = [(await write(AS_OWNER, "create", "stock", data={"who": ME, "kind": "a", "plus": n})).id
                for n in (100, -9)]
        await write(replace(HRV, surface=None), "delete", "stock", rows[1])
        assert (await read("stock", rows[0]))["plus"] == 100
    _extra(right, STOCK, act)


def test_r8_a_title_is_the_record_id_when_its_field_is_sensitive(right) -> None:
    async def act(db: Any, pid: str, i: Any) -> list[Any]:
        return [(await store.record_titles(db, i["o_contact"], [i["contact"]], package_id=pid, viewer=v))
                for v in (AS_OWNER, NOBODY, HRV, store.ANY_READER)]
    for org in (right.a, right.b):
        rid = right.ids[org]["contact"]
        assert _with(right, act, org) == [{rid: rid}] * 4


def test_r8_a_saved_view_a_pdf_and_the_runs_of_a_record_read_the_same_keys(right) -> None:
    async def act(db: Any, pid: str, i: Any) -> list[Any]:
        at = {"package_id": pid, "object_id": i["o_pay"]}
        gate = await store.record_gate(db, i["o_pay"], i["pay"], package_id=pid, viewer=CLERK)
        open_gate = await store.record_gate(db, i["o_contact"], i["contact"], package_id=pid, viewer=NOBODY)
        return [await store.query_hidden_keys(db, **at, viewer=CLERK), await store.query_hidden_keys(
            db, package_id=pid, object_id=i["o_contact"], viewer=NOBODY),
            await store.query_hidden_keys(db, **at, viewer=AS_OWNER), await store.reader_hidden_keys(
                db, package_id=pid, object_id=i["o_contact"]), gate.shown, open_gate.shown]
    clerk, member, owner, pdf, runs, open_runs = _with(right, act)
    # The keys that a view may NAME: the right decides, so each member may name an open field. The
    # VALUE of a condition follows the surface, and `test_studio_surfaces_r8.py` pins that half.
    assert clerk == PAY_SECRET and pdf == CONTACT_SECRET and member == owner == frozenset()
    assert not runs & PAY_SECRET and not open_runs & CONTACT_SECRET and "note" in runs & open_runs


def test_r8_a_deleted_record_gives_its_history_to_the_owner_only(right) -> None:
    async def act(db: Any, pid: str, i: Any) -> list[Any]:
        await store.apply_writes(db, OWNER, package_id=pid, viewer=AS_OWNER,
                                 writes=[Write("delete", i["o_pay"], i["pay"])])
        return [await READERS["history"](db, pid, i, "pay", v) for v in (AS_OWNER, HRV, CLERK)]
    owner, hr, clerk = _with(right, act)
    assert "ZQIBAN77" in repr(owner) and hr is None and clerk is None


def test_r8_the_right_binds_with_the_flag_off(right) -> None:
    right.flag("")
    for name, viewer in (("pay", CLERK), ("contact", NOBODY)):
        for reader in ("get", "list", "history"):
            _no_trace(_with(right, lambda d, p, i, r=reader, n=name, v=viewer: READERS[r](d, p, i, n, v)))


def test_r8_a_read_costs_no_statement_more(right) -> None:
    """The levels are a part of the view statement, with and without a sensitive field."""
    class Count:
        def __init__(self, db: Any) -> None:
            self.db, self.n = db, 0

        async def execute(self, *a: Any) -> Any:
            self.n += 1
            return await self.db.execute(*a)

    async def act(db: Any, pid: str, i: Any) -> list[int]:
        plain = await store.define_object(db, OWNER, package_id=pid, name="plain", fields=[_f("note", "text")])
        made = await store.create_record(db, OWNER, plain.id, {"note": "x"}, package_id=pid, viewer=AS_OWNER)
        out = []
        for oid, rid, viewer in ((plain.id, made.id, NOBODY), (i["o_contact"], i["contact"], NOBODY),
                                 (i["o_pay"], i["pay"], AS_OWNER)):
            count = Count(db)
            assert await store.get_record(count, oid, rid, package_id=pid, viewer=viewer)
            out.append(count.n)
        return out
    assert _with(right, act) == [2, 2, 2]
