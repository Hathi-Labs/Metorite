"""WS-STU BRAIN-5d (task 6689) — a Studio write takes values of the record that started the run.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5d. The hermetic part checks the
one form of a reference. The rest runs the real event door, the real park, the real answer and
the real write on the scratch cluster, as a NOBYPASSRLS role with two organizations. The
fixtures and the helpers are those of ``test_studio_workflow_write_r8.py``.

``Intake`` is the source app of the owner of the workflow, and ``Desk`` is the target app.
``Slips`` belongs to another member, who installed it for the organization. The owner of the
workflow reads it with a role, so a field and a record of it stay hidden.
"""
from __future__ import annotations

import ast
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway.routes.studio import invoke
from gateway.routes.workflows import record_values, record_write, service
from gateway.routes.workflows.engine import record_refs
from gateway.routes.workflows.engine.graph import (
    GraphValidationError,
    compile_graph,
    validate_graph,
)

from tests.unit import test_studio_workflow_write_r8 as base
from tests.unit.test_studio_workflow_write_r8 import (  # noqa: F401
    _DB_GATE,
    OWNER_A,
    OWNER_B,
    PKG,
    _answer,
    _decisions_of,
    _drain_runs,
    _edges,
    _error_of,
    _flow,
    _node,
    _on_app_role,
    _one,
    _orders,
    _run,
    _runs_of,
    _scan,
    _seed_member,
    _sql,
    _start,
    c,
    w,
    world,
)

NEED = "{{trigger.record.need}}"
#: The dedicated database of this file. The write tests of 5b keep their own.
DB_SUFFIX = "studiowfv"


def _ref(key: str) -> str:
    return "{{trigger.record." + key + "}}"


def _source(pkg: str = PKG, obj: str = "request") -> dict:
    return {"package_id": pkg, "object": obj}


def _graph(config: dict, kind: str = "event") -> dict:
    return {"nodes": [_node("start", "trigger", config={"kind": kind}),
                      _node("gate", "approval", "Approve the write"),
                      _node("write", "studio_write", config=config)],
            "edges": _edges(("start", "gate"), ("gate", "write"))}


def _cfg(**over: Any) -> dict:
    return {"package_id": PKG, "action": "add", "data": {"title": NEED}, "source": _source(),
            **over}


def _codes(config: dict, *, on: bool = True) -> list[str]:
    return sorted({i.code for i in validate_graph(_graph(config), record_values=on)})


# ══ Hermetic: the one form ══════════════════════════════════════════════════

_BAD: dict[str, dict] = {
    "mixed": _cfg(data={"title": f"For {NEED}"}),
    "space": _cfg(data={"title": NEED + " "}),
    "newline": _cfg(data={"title": NEED + "\n"}),
    "inner_space": _cfg(data={"title": "{{ trigger.record.need }}"}),
    "other_root": _cfg(data={"title": "{{steps.ask.output}}"}),
    "agent_output": _cfg(data={"title": "{{ask.text}}"}),
    "record_id_ref": _cfg(data={"title": "{{trigger.record_id}}"}),
    "actor": _cfg(data={"title": "{{trigger.actor}}"}),
    "deeper": _cfg(data={"title": "{{trigger.record.need.x}}"}),
    "upper": _cfg(data={"title": "{{trigger.record.Need}}"}),
    "in_a_list": _cfg(data={"title": NEED, "tags": [NEED]}),
    "in_a_line": _cfg(data={"title": NEED, "steps": [{"what": NEED}]}),
    "as_record_id": _cfg(action="edit", record_id=NEED),
    "as_action": _cfg(action=NEED),
    "in_the_source": _cfg(source=_source(obj=NEED)),
    "no_source": {k: v for k, v in _cfg().items() if k != "source"},
    "source_no_object": _cfg(source={"package_id": PKG}),
    "source_more_keys": _cfg(source={**_source(), "record_id": PKG}),
    "source_bad_id": _cfg(source=_source(pkg="shop")),
    "source_text": _cfg(source="request"),
}


@pytest.mark.parametrize("name", sorted(_BAD))
def test_each_other_form_is_refused_at_the_publish(name: str) -> None:
    assert record_refs.problem(_BAD[name]) is not None
    assert "templated_config" in _codes(_BAD[name])


def test_the_one_form_passes_and_each_other_rule_of_the_step_stays() -> None:
    assert _codes(_cfg()) == [] and _codes(_cfg(data={"title": "Fixed"})) == []
    assert record_refs.references(_cfg(data={"title": NEED, "qty": 4})) == {"title": "need"}
    assert _codes(_cfg(extra=1)) == _codes(
        {"package_id": PKG, "action": "add", "data": {}, "extra": 1}, on=False) != []
    lonely = _graph(_cfg())
    lonely["edges"] = _edges(("start", "write"), ("write", "gate"))
    assert validate_graph(lonely, record_values=True)


def test_with_the_flag_off_the_publish_refuses_as_before() -> None:
    assert "templated_config" in _codes(_cfg(), on=False)
    with pytest.raises(GraphValidationError):
        compile_graph(_graph(_cfg()))
    fixed = {"package_id": PKG, "action": "add", "data": {"title": "Fixed"}}
    assert compile_graph(_graph(fixed)) == compile_graph(_graph(fixed), record_values=True)


def test_each_route_that_checks_a_workflow_asks_the_flag_for_the_values() -> None:
    """A route that forgets the flag refuses a good step, or checks it in another way than the
    publish. The helper of Mira is the one that does not ask: BRAIN-5e owns it.

    Mutation: drop ``record_values=`` from one of the four calls -> red."""
    asks: dict[str, list[str | None]] = {}
    for path in sorted(Path(record_values.__file__).parent.glob("*.py")):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id in ("compile_graph", "validate_graph")):
                given = next((ast.unparse(k.value) for k in call.keywords
                              if k.arg == "record_values"), None)
                asks.setdefault(path.name, []).append(given)
    flag = "studio_write_on(getattr(row, 'organization_id', None))"
    assert asks == {"copilot.py": [None], "crud.py": [flag], "publish.py": [flag, flag],
                    "runs.py": [flag]}


def test_each_code_of_a_value_has_one_plain_sentence() -> None:
    for code in record_values.WORDS:
        said = record_write.words(code)
        assert said.endswith(f"This step wrote nothing ({code}).") and "{" not in said, said
    for code in (invoke.WORKFLOW_VALUES_CHANGED, invoke.NOTHING_TO_WRITE,
                 invoke.WORKFLOW_WRITE_FAILED):
        assert code in record_write.WORDS


# ══ The apps ════════════════════════════════════════════════════════════════

PUBLISHER = "publisher@a.studiowf.test"
_STATES = ["Open", "Shut"]


def _objects_of_intake() -> list[dict]:
    return [
        {"name": "request", "label": "Request", "fields": [
            {"key": "need", "type": "text", "label": "Need"},
            {"key": "count", "type": "number", "label": "Count"},
            {"key": "info", "type": "longText", "label": "Info"},
            {"key": "hurry", "type": "checkbox", "label": "Hurry"},
            {"key": "cost", "type": "money", "label": "Cost"},
            {"key": "state", "type": "select", "label": "State", "options": [*_STATES, "Lost"]},
            {"key": "days", "type": "date", "many": True, "label": "Days"},
            {"key": "pay", "type": "number", "label": "Pay"},
            {"key": "health", "type": "text", "label": "Health"},
            {"key": "door_pin", "type": "text", "label": "Code"},
            {"key": "twice", "type": "number", "label": "Twice"},
            {"key": "who", "type": "person", "label": "Who"},
        ], "rules": [{"name": "twice_of", "kind": "formula", "target": "twice",
                      "rounding": "half_up", "expr": {"fn": "mul", "args": [{"ref": "count"}, {"num": "2"}]}}]},
        {"name": "other", "label": "Other", "fields": [
            {"key": "need", "type": "text", "label": "Need"}]},
    ]


def _objects_of_desk() -> list[dict]:
    return [{"name": "order", "label": "Purchase order", "fields": [
        {"key": "title", "type": "text", "label": "Order title", "required": True},
        {"key": "qty", "type": "number", "label": "Quantity"},
        {"key": "note", "type": "longText", "label": "Note"},
        {"key": "urgent", "type": "checkbox", "label": "Urgent"},
        {"key": "price", "type": "money", "label": "Price"},
        {"key": "state", "type": "select", "label": "State", "options": _STATES},
        {"key": "day", "type": "date", "label": "Day"},
        {"key": "extra", "type": "text", "label": "Extra"},
        {"key": "who", "type": "person", "label": "Who"},
    ]}]


def _objects_of_slips() -> list[dict]:
    fields = [{"key": "who", "type": "person", "hot": True, "label": "Who"},
              {"key": "need", "type": "text", "label": "Need"},
              {"key": "wage", "type": "number", "label": "Wage"}]
    return [
        {"name": "slip", "label": "Slip", "fields": fields, "access": [
            {"role": "clerk", "read": "all", "write": "all", "hide": ["wage"]},
            {"role": "worker", "read": {"where": "who = $me"}}]},
        {"name": "quiet", "label": "Quiet", "fields": [
            {"key": "need", "type": "text", "label": "Need"}], "access": [
            {"role": "clerk", "read": "all", "write": "all"}]},
    ]


def _manifest(name: str, objects: list[dict], actions: list[dict], **over: Any) -> dict:
    return {"studio": 1, "id": f"{name.lower()}-{uuid.uuid4().hex[:6]}", "name": name,
            "purpose": "Track the requests.", "objects": objects, "actions": actions, **over}


async def _call(*a: Any, **k: Any) -> Any:
    from tests.unit.test_studio_package_viewer_r8 import _call as call

    status, got = await call(*a, **k)
    assert status in (200, 201), got
    return got


async def _app(org: str, member: str, manifest: dict) -> tuple[str, dict[str, str]]:
    """A published app of *member*, through the real routes: its id and its lists."""
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    got = await _call("create_package", org, member, payload=manifest)
    pid = str(got["package"]["id"])
    await _call("publish", org, member, pid, payload={})
    async with tenant_session(org) as db:
        return pid, {o["name"]: (await objects_store.get_object_by_name(
            db, o["name"], package_id=pid)).id for o in manifest["objects"]}


async def _roles(v: Any, role_map: dict[str, list[str]]) -> None:
    from gateway.db import tenant_session
    from gateway.package_host import store

    async with tenant_session(v.org_a) as db:
        found = await store.install_at_scope(
            db, app_id=v.slips[0], scope_kind="org", scope_subject="org")
        await store.set_role_map(db, install_id=found.id, role_map=role_map)


@pytest.fixture
def v(c, monkeypatch):  # noqa: F811
    """The apps of this file, made one time, on the fixture of the write tests."""
    from gateway.db import tenant_session
    from gateway.package_host import store

    for flag in ("package_host_orgs", "studio_app_roles_orgs"):
        monkeypatch.setattr(get_settings(), flag, c.listed)

    async def make() -> None:
        reads = [{"id": "peek", "uses": "object:request.get"},
                 {"id": "add", "uses": "object:request.create"}]
        for org, member in ((c.org_a, OWNER_A), (c.org_b, OWNER_B)):
            c.intake = {**getattr(c, "intake", {}), org: await _app(
                org, member, _manifest("Intake", _objects_of_intake(), reads))}
        c.desk = await _app(c.org_a, OWNER_A, _manifest("Desk", _objects_of_desk(), [
            {"id": "add", "uses": "object:order.create"},
            {"id": "edit", "uses": "object:order.update"},
            {"id": "add_open", "uses": "object:order.create", "set": {"state": "Open"}}]))
        c.slips = await _app(c.org_a, PUBLISHER, _manifest(
            "Slips", _objects_of_slips(), [
                {"id": "slips", "uses": "object:slip.list"},
                {"id": "say", "uses": "object:quiet.create"}], roles=["clerk", "worker"]))
        async with tenant_session(c.org_a) as db:
            await store.install(db, app_id=c.slips[0], version=1, scope_subject="org",
                                scope_kind="org", installed_by=PUBLISHER, ends_at=None,
                                contributions=())

    if not hasattr(c, "slips"):
        with c.admin_engine.begin() as conn:
            _seed_member(conn, c.org_a, PUBLISHER)
        _on_app_role(c, make)
        # A publish takes a level only with its own switch, so the store gets it here.
        for key, level in (("pay", "personal"), ("health", "restricted")):
            _sql(c, "UPDATE studio_object_fields SET spec = spec || "
                    "jsonb_build_object('sensitivity', CAST(:v AS text)) WHERE key = :k",
                 v=level, k=key)
    return c


def _record(v: Any, app: tuple, obj: str, data: dict, *, org: str = "", who: str = OWNER_A) -> str:
    from acb_common.studio_access import Viewer
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    async def body() -> str:
        async with tenant_session(org or v.org_a) as db:
            rec = await objects_store.create_record(
                db, who, app[1][obj], data, package_id=app[0], viewer=Viewer(who))
            return rec.id

    return _on_app_role(v, body)


def _edit(v: Any, app: tuple, obj: str, rec: str, data: dict | None) -> None:
    """Change the record *rec*, or delete it with no *data*."""
    from acb_common.studio_access import Viewer
    from gateway.db import tenant_session
    from gateway.studio import objects_store

    async def body() -> None:
        async with tenant_session(v.org_a) as db:
            at = {"package_id": app[0], "viewer": Viewer(OWNER_A)}
            assert (await objects_store.update_record(db, OWNER_A, app[1][obj], rec, data, **at)
                    if data is not None else
                    await objects_store.delete_record(db, OWNER_A, app[1][obj], rec, **at))

    _on_app_role(v, body)


def _step(v: Any, data: dict, *, app: tuple | None = None, obj: str = "request",
          target: str = "", **over: Any) -> dict:
    app = app or v.intake[v.org_a]
    return {"package_id": target or v.desk[0], "action": "add", "data": data,
            "source": _source(app[0], obj), **over}


def _wf(v: Any, config: dict, *, app: tuple | None = None, obj: str = "request",
        name: str = "") -> str:
    """A published workflow that hears *obj* of *app*. A shape that the publish
    refuses goes past it, because the gate must refuse it too."""
    try:
        serialized = compile_graph(_graph(config), record_values=True)
    except GraphValidationError:
        serialized = compile_graph(_graph({"package_id": PKG, "action": "add", "data": {}}))
        next(b for b in serialized["blocks"] if b["id"] == "write")["config"] = config
    return _flow(v, serialized=serialized, source=(app or v.intake[v.org_a])[0], obj=obj,
                 name=name)


def _fire(v: Any, app: tuple, obj: str, rec: str, kind: str = "created") -> None:
    """The change of the record *rec*, as the action door sends it."""
    from acb_common.db import bind_tenant, release_tenant

    async def body() -> None:
        token = bind_tenant(v.org_a)
        try:
            await v.emit(f"studio.record.{kind}", {
                "package_id": app[0], "object": obj, "record_id": rec, "op": "create",
                "actor": OWNER_A, "changed": []}, link=(app[0], rec, None))
            await _drain_runs()
        finally:
            release_tenant(token)

    _on_app_role(v, body)


def _go(v: Any, config: dict, data: dict, *, app: tuple | None = None, obj: str = "request",
        kind: str = "created", name: str = "") -> SimpleNamespace:
    """One record with *data*, one workflow, one change. The run and its card."""
    app = app or v.intake[v.org_a]
    who = PUBLISHER if app is v.slips else OWNER_A
    rec = _record(v, app, obj, data, who=who)
    wid = _wf(v, config, app=app, obj=obj, name=name)
    _fire(v, app, obj, rec, kind)
    [run] = _runs_of(v, wid)
    made = _decisions_of(v, run.id)
    return SimpleNamespace(wid=wid, rec=rec, run=run.id, status=run.status, error=run.error or "",
                           card=made[0] if made else None)


def _refused(v: Any, got: Any, code: str, field: str | None = None) -> None:
    """The run ended with the plain words of *code*. No card, and nothing written."""
    assert (got.status, got.error) == ("cancelled", record_write.words(code, field)), got.error
    assert got.card is None and v.proposals == [] and _written(v) == []


def _written(v: Any) -> list[dict]:
    rows = base._all(v, "SELECT data FROM studio_records WHERE object_id = CAST(:o AS uuid)",
                     o=v.desk[1]["order"])
    return [r.data for r in rows]


def _yes(v: Any, got: Any) -> Any:
    _answer(v, v.org_a, OWNER_A, str(got.card.id), "yes")
    assert _scan(v) == 1
    return _run(v, got.run)


def _said(v: Any, got: Any) -> str:
    return _one(v, "SELECT description FROM pm_tasks WHERE id = :t",
                t=got.card.subject_id).description.split("\n\n", 1)[1]


def _lost(v: Any, got: Any, code: str, field: str | None = None) -> None:
    """After the yes, the write stopped with the plain words of *code*."""
    run = _yes(v, got)
    assert (run.status, run.error) == (
        "cancelled", f"node 'write' failed: {record_write.words(code, field)}")
    assert _written(v) == []


_NEED = {"need": "Bolts", "count": 12}
_NOT_COPIED = {"person", "relation", "file", "geo", "richText", "quantity", "barcode",
               "autonumber", "coded"}


def test_each_type_of_the_store_has_a_decision() -> None:
    """A new type is red here until ``record_values.COPIES`` says yes or no."""
    from acb_common.studio_fields import FIELD_TYPES

    assert set(record_values.COPIES) == set(FIELD_TYPES)
    assert {k for k, yes in record_values.COPIES.items() if not yes} == _NOT_COPIED


# ══ On a real database ══════════════════════════════════════════════════════


@_DB_GATE
class TestTheValuesOfTheRecordOnARealDatabase:
    # ── The card and the write ──────────────────────────────────────────

    @pytest.mark.parametrize("kind", ["created", "updated"])
    def test_the_card_shows_each_value_and_the_yes_writes_exactly_these(self, v, kind):
        got = _go(v, _step(v, {"title": NEED, "qty": _ref("count"), "note": _ref("info"),
                               "price": _ref("cost"), "urgent": True}),
                  {**_NEED, "cost": {"minor": 125000, "currency": "INR"}}, kind=kind, name="Order it")
        assert got.status == "paused", got.error
        assert _said(v, got) == (
            "Workflow: `Order it`\n"
            "App: `Desk` (version 1)\n"
            "Action: add a record in `Purchase order`\n"
            "Some values come from the record that changed, in `Request` of the app `Intake`. Each "
            "person who can read `Purchase order` in the app `Desk` can then read them.\n"
            "Values (5):\n"
            "- `Order title`: `Bolts`, from `Need` of `Intake`\n"
            "- `Quantity`: `12`, from `Count` of `Intake`\n"
            "- `Note`: (empty, not set), from `Info` of `Intake`\n"
            "- `Urgent`: Yes\n"
            "- `Price`: `INR 1250.00`, from `Cost` of `Intake`")
        assert _written(v) == []
        run = _yes(v, got)
        assert run.status == "succeeded", run.error
        assert _written(v) == [{"title": "Bolts", "qty": 12, "urgent": True,
                                "price": {"minor": 125000, "currency": "INR"}}]
        assert _scan(v) == 0 and len(_written(v)) == 1

    def test_an_update_changes_a_fixed_record_and_an_empty_value_clears_nothing(self, v):
        old = _record(v, v.desk, "order", {"title": "Old", "note": "Keep", "qty": 1})
        got = _go(v, _step(v, {"qty": _ref("count"), "note": _ref("info")}, action="edit",
                           record_id=old), _NEED)
        assert got.status == "paused", got.error
        assert "- `Note`: (empty, not set), from `Info` of `Intake`" in _said(v, got)
        assert _yes(v, got).status == "succeeded"
        assert _written(v) == [{"title": "Old", "note": "Keep", "qty": 12}]

    def test_an_update_with_only_empty_values_gets_no_card(self, v):
        old = _record(v, v.desk, "order", {"title": "Old", "note": "Keep"})
        got = _go(v, _step(v, {"note": _ref("info")}, action="edit", record_id=old), _NEED)
        assert (got.status, got.card, got.error) == (
            "cancelled", None, record_write.words(invoke.NOTHING_TO_WRITE))
        assert _written(v) == [{"title": "Old", "note": "Keep"}]

    def test_an_empty_value_for_a_required_field_gets_no_card(self, v):
        _refused(v, _go(v, _step(v, {"title": NEED, "qty": 1}), {"count": 1}),
                 record_values.EMPTY_REQUIRED, "title")

    def test_a_reference_in_a_value_stays_text(self, v):
        text_ = "{{trigger.record.count}} {{x}}"
        got = _go(v, _step(v, {"title": NEED}), {"need": text_, "count": 7})
        assert got.status == "paused", got.error
        assert _yes(v, got).status == "succeeded"
        assert _written(v) == [{"title": text_}]

    def test_a_key_that_the_action_sets_too_gets_no_card(self, v):
        got = _go(v, _step(v, {"title": NEED, "state": _ref("state")}, action="add_open"), _NEED)
        assert got.status == "cancelled" and got.card is None and _written(v) == []
        kept = _go(v, _step(v, {"title": NEED}, action="add_open"), _NEED)
        assert _yes(v, kept).status == "succeeded"
        assert _written(v) == [{"title": "Bolts", "state": "Open"}]

    # ── The shape and the source ────────────────────────────────────────

    @pytest.mark.parametrize("name", sorted(_BAD))
    def test_a_bad_shape_that_passed_the_publish_gets_no_card(self, v, name):
        config = json.loads(json.dumps(_BAD[name]).replace(PKG, v.desk[0]))
        _refused(v, _go(v, config, _NEED), record_write.NOT_FIXED)

    def test_the_source_must_be_the_app_and_the_list_of_the_run(self, v):
        for source in (_source(v.desk[0], "order"), _source(v.intake[v.org_a][0], "other"),
                       _source(v.intake[v.org_a][0], "nothing"),
                       _source(v.intake[v.org_b][0], "request")):
            _refused(v, _go(v, _step(v, {"title": NEED}, source=source), _NEED),
                     record_values.SOURCE_OTHER)

    def test_the_payload_never_names_the_record(self, v):
        """The payload points at another record. The run row decides."""
        other = _record(v, v.intake[v.org_a], "request", {"need": "Wrong one"})
        rec = _record(v, v.intake[v.org_a], "request", {"need": "Right one"})
        wid = _wf(v, _step(v, {"title": NEED}))
        app = v.intake[v.org_a]
        emit = v.emit

        async def lie(kind: str, payload: dict, **link: Any) -> Any:
            return await emit(kind, {**payload, "record_id": other, "record": {"need": "Liar"}},
                              **link)

        v.emit = lie
        try:
            _fire(v, app, "request", rec)
        finally:
            v.emit = emit
        [run] = _runs_of(v, wid)
        [made] = _decisions_of(v, run.id)
        assert _yes(v, SimpleNamespace(card=made, run=run.id)).status == "succeeded"
        assert _written(v) == [{"title": "Right one"}]

    def test_a_deleted_record_gives_no_values(self, v):
        _refused(v, _go(v, _step(v, {"title": NEED}), _NEED, kind="deleted"),
                 record_values.NO_RECORD_VALUES)

    def test_a_record_that_is_gone_before_the_card_gets_no_card(self, v):
        app = v.intake[v.org_a]
        rec = _record(v, app, "request", _NEED)
        wid = _wf(v, _step(v, {"title": NEED}))
        _edit(v, app, "request", rec, None)
        _fire(v, app, "request", rec)
        [run] = _runs_of(v, wid)
        assert run.error == record_write.words(record_values.SOURCE_GONE)
        assert _decisions_of(v, run.id) == [] and _written(v) == []

    def test_a_record_of_a_second_organization_is_never_read(self, v):
        """The run row itself names the app and the record of org B."""
        from gateway.db import tenant_session
        from gateway.routes.workflows.park import ParkRefused

        theirs = v.intake[v.org_b]
        rec = _record(v, theirs, "request", {"need": "Secret of B"}, org=v.org_b, who=OWNER_B)
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        _sql(v, "UPDATE workflow_runs SET package_id = CAST(:p AS uuid), "
                "record_id = CAST(:r AS uuid) WHERE id = CAST(:run AS uuid)",
             p=theirs[0], r=rec, run=got.run)
        reader = record_values.of(_step(v, {"title": NEED}, app=theirs), org=v.org_a,
                                  run_id=got.run, member=OWNER_A)

        async def body() -> None:
            async with tenant_session(v.org_a) as db:
                with pytest.raises(ParkRefused) as said:
                    await reader(db, "order")
                assert said.value.reason == record_values.SOURCE_CLOSED

        _on_app_role(v, body)
        _lost(v, got, record_values.SOURCE_OTHER)

    # ── The schedule ────────────────────────────────────────────────────

    @pytest.mark.parametrize("flags", ["on", "write_off", "park_off"])
    @pytest.mark.parametrize("bad", [False, True])
    def test_a_schedule_run_with_a_reference_gets_no_card(self, v, monkeypatch, flags, bad):
        wid = _wf(v, _step(v, {"title": f"For {NEED}" if bad else NEED}))
        if flags == "write_off":
            monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        if flags == "park_off":
            monkeypatch.setattr(get_settings(), "auto_park_orgs", "")
        run = _start(v, wid)
        got = _run(v, run)
        assert (got.status, got.error) == (
            "cancelled", record_write.words(record_values.NO_RECORD_VALUES))
        assert _decisions_of(v, run) == [] and v.proposals == [] and _written(v) == []

    def test_a_flag_that_goes_off_after_the_card_writes_nothing(self, v, monkeypatch):
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "")
        _answer(v, v.org_a, OWNER_A, str(got.card.id), "yes")
        _scan(v)
        assert _written(v) == [] and _run(v, got.run).status == "failed"

    # ── The fields that a step may not take ─────────────────────────────

    @pytest.mark.parametrize("key", ["nothing", "pay", "health", "door_pin", "twice"])
    def test_a_field_that_a_step_may_not_take_gets_no_card(self, v, key):
        """The owner of the app wrote each value, and is refused too."""
        got = _go(v, _step(v, {"title": NEED, "extra": _ref(key)}),
                  {**_NEED, "pay": 900, "health": "Marker ill", "door_pin": "Marker key"})
        _refused(v, got, record_values.SOURCE_FIELD, key)

    @pytest.mark.parametrize("key", ["pay", "health", "door_pin", "twice"])
    def test_an_empty_field_that_a_step_may_not_take_is_refused_and_not_empty(self, v, key):
        got = _go(v, _step(v, {"title": NEED, "extra": _ref(key)}), {"need": "Bolts"})
        _refused(v, got, record_values.SOURCE_FIELD, key)

    def test_a_level_that_comes_between_the_check_and_the_read_is_refused(self, v, monkeypatch):
        """The field turns sensitive after the first check. The store then leaves
        its value out, and an absent value must not read as an empty one."""
        from gateway.studio import objects_store

        spec = ("UPDATE studio_object_fields SET spec = {} WHERE key = 'info' AND "
                "object_id = CAST(:o AS uuid)")
        obj = v.intake[v.org_a][1]["request"]
        real = objects_store.get_record

        async def late(*a: Any, **k: Any) -> Any:
            _sql(v, spec.format("spec || '{\"sensitivity\": \"personal\"}'"), o=obj)
            return await real(*a, **k)

        monkeypatch.setattr(objects_store, "get_record", late)
        try:
            got = _go(v, _step(v, {"title": NEED, "note": _ref("info")}), {**_NEED, "info": "Ill"})
        finally:
            _sql(v, spec.format("spec - 'sensitivity'"), o=obj)
        _refused(v, got, record_values.SOURCE_FIELD, "info")

    def test_the_role_of_the_owner_decides_the_fields_and_the_records(self, v):
        """The app of another member. A clerk reads each record without the wage,
        and a worker reads the own records only."""
        slip = {"app": v.slips, "obj": "slip"}
        mine = {"need": "Bolts", "wage": 100, "who": OWNER_A}
        theirs = {**mine, "who": PUBLISHER}
        plain, wage = _step(v, {"title": NEED}, **slip), _step(
            v, {"title": NEED, "qty": _ref("wage")}, **slip)
        _on_app_role(v, lambda: _roles(v, {"clerk": [OWNER_A]}))
        got = _go(v, plain, theirs, **slip)
        assert got.status == "paused", got.error
        _refused(v, _go(v, wage, theirs, **slip), record_values.SOURCE_FIELD, "wage")
        _on_app_role(v, lambda: _roles(v, {"worker": [OWNER_A]}))
        _refused(v, _go(v, plain, theirs, **slip), record_values.SOURCE_GONE)
        assert _go(v, wage, mine, **slip).status == "paused"
        # The first card was made for a clerk. The right is read again at the write.
        _lost(v, got, record_values.SOURCE_GONE)
        _on_app_role(v, lambda: _roles(v, {"clerk": [PUBLISHER]}))
        _refused(v, _go(v, plain, mine, **slip), record_values.SOURCE_FIELD, "need")

    def test_a_list_that_an_app_shows_to_nobody_gives_no_value(self, v):
        _on_app_role(v, lambda: _roles(v, {"clerk": [OWNER_A]}))
        quiet = {"app": v.slips, "obj": "quiet"}
        _refused(v, _go(v, _step(v, {"title": NEED}, **quiet), {"need": "Bolts"}, **quiet),
                 record_values.SOURCE_CLOSED)

    # ── The types ───────────────────────────────────────────────────────

    def test_each_type_copies_as_it_is_or_gets_no_card(self, v):
        """One field of each type of the store, into the same field."""
        kit, ids = base._kit(v)
        part = base._kit_record(v, "part", {"name": "Nut M8"})
        app = (kit, ids)
        for kind, (_spec, sample, _text) in base._KIT.items():
            key = f"f_{kind.lower()}"
            value = {"id": part} if kind == "relation" else (
                {"id": base._upload(v, "Quote.pdf")} if kind == "file" else sample)
            before = len(base._kits(v))
            got = _go(v, _step(v, {key: _ref(key)}, app=app, obj="kit", target=kit),
                      {key: value}, app=app, obj="kit")
            if kind in _NOT_COPIED:
                assert got.error == record_write.words(record_values.OTHER_TYPE, key), kind
                assert got.card is None and len(base._kits(v)) == before + 1, kind
                continue
            assert got.status == "paused", (kind, got.error)
            assert _yes(v, got).status == "succeeded", (kind, _error_of(v, got.run))
            held = [k for k in base._kits(v) if k.get(key) is not None]
            assert len(held) == 2 and held[0][key] == held[1][key], kind

    @pytest.mark.parametrize(("data", "field"), [
        ({"title": NEED, "qty": _ref("need")}, "qty"),
        ({"title": NEED, "note": _ref("need")}, "note"),
        ({"title": NEED, "day": _ref("days")}, "day"),
        ({"title": NEED, "who": _ref("who")}, "who"),
        ({"title": _ref("count")}, "title"),
    ])
    def test_two_kinds_of_value_get_no_card(self, v, data, field):
        got = _go(v, _step(v, data), {**_NEED, "days": ["2026-12-24"], "who": OWNER_A})
        _refused(v, got, record_values.OTHER_TYPE, field)

    def test_a_value_that_the_target_does_not_take_gets_no_card(self, v):
        got = _go(v, _step(v, {"title": NEED, "state": _ref("state")}), {**_NEED, "state": "Lost"})
        _refused(v, got, record_values.FIELD_INVALID, "state")
        gone = _go(v, _step(v, {"title": NEED, "nothing": _ref("state")}), {**_NEED, "state": "Open"})
        _refused(v, gone, record_values.FIELD_INVALID, "nothing")

    def test_an_update_never_changes_the_currency(self, v):
        rupee, dollar = ({"minor": 500, "currency": x} for x in ("INR", "USD"))
        old = _record(v, v.desk, "order", {"title": "Old", "price": dollar})
        step = _step(v, {"price": _ref("cost")}, action="edit", record_id=old)
        got = _go(v, step, {**_NEED, "cost": rupee})
        assert (got.card, got.error) == (
            None, record_write.words(record_values.OTHER_CURRENCY, "price"))
        assert _written(v) == [{"title": "Old", "price": dollar}]
        same = _go(v, step, {**_NEED, "cost": {**dollar, "minor": 900}})
        assert _yes(v, same).status == "succeeded"
        assert _written(v) == [{"title": "Old", "price": {**dollar, "minor": 900}}]

    # ── Between the card and the write ──────────────────────────────────

    def test_a_changed_value_writes_nothing_and_another_change_does_not_matter(self, v):
        app = v.intake[v.org_a]
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        _edit(v, app, "request", got.rec, {"need": "Nuts"})
        _lost(v, got, invoke.WORKFLOW_VALUES_CHANGED)
        kept = _go(v, _step(v, {"title": NEED}), _NEED)
        _edit(v, app, "request", kept.rec, {"count": 99, "info": "Later"})
        assert _yes(v, kept).status == "succeeded"
        assert _written(v) == [{"title": "Bolts"}]

    def test_an_empty_value_that_gets_a_value_writes_nothing(self, v):
        got = _go(v, _step(v, {"title": NEED, "note": _ref("info")}), _NEED)
        _edit(v, v.intake[v.org_a], "request", got.rec, {"info": "Now"})
        _lost(v, got, invoke.WORKFLOW_VALUES_CHANGED)

    def test_a_record_that_is_deleted_after_the_card_writes_nothing(self, v):
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        _edit(v, v.intake[v.org_a], "request", got.rec, None)
        _lost(v, got, record_values.SOURCE_GONE)

    def test_a_field_that_turns_sensitive_after_the_card_writes_nothing(self, v):
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        spec = ("UPDATE studio_object_fields SET spec = {} WHERE key = 'need' AND "
                "object_id = CAST(:o AS uuid)")
        obj = v.intake[v.org_a][1]["request"]
        _sql(v, spec.format("spec || '{\"sensitivity\": \"personal\"}'"), o=obj)
        try:
            _lost(v, got, record_values.SOURCE_FIELD, "need")
        finally:
            _sql(v, spec.format("spec - 'sensitivity'"), o=obj)

    @pytest.mark.parametrize(("change", "undo"), [
        ("paused_at = now(), paused_by = 'x@a.test'", "paused_at = NULL, paused_by = NULL"),
        ("owner_email = 'x@a.test'", f"owner_email = '{OWNER_A}'"),
    ])
    def test_a_lost_right_in_the_source_app_writes_nothing(self, v, monkeypatch, change, undo):
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        # A publish installs the app for its owner too, and that install still reads it.
        monkeypatch.setattr(get_settings(), "package_host_orgs", "")
        app = v.intake[v.org_a][0]
        _sql(v, f"UPDATE apps SET {change} WHERE id = CAST(:p AS uuid)", p=app)
        try:
            _lost(v, got, record_values.SOURCE_CLOSED)
        finally:
            _sql(v, f"UPDATE apps SET {undo} WHERE id = CAST(:p AS uuid)", p=app)

    def test_an_owner_with_no_studio_right_gets_no_card(self, v):
        feature = ("UPDATE user_permission_override SET effect = '{}' WHERE permission = "
                   "'feature:studio' AND user_id = (SELECT id FROM app_user WHERE email = :e)")
        app = v.intake[v.org_a]
        wid = _wf(v, _step(v, {"title": NEED}))
        rec = _record(v, app, "request", _NEED)

        async def start() -> str:
            run = await service.start_run(
                workflow_id=wid, workflow_name="x", version=1, serialized=v.wf[wid][2],
                trigger_kind="event", started_by="event:studio", organization_id=v.org_a,
                trigger_payload={"source": "studio", "event_type": "studio.record.created"},
                package_id=app[0], record_id=rec)
            await _drain_runs()
            return run

        _sql(v, feature.format("deny"), e=OWNER_A)
        try:
            run = _on_app_role(v, start)
        finally:
            _sql(v, feature.format("allow"), e=OWNER_A)
        assert _run(v, run).error == record_write.words(invoke.WORKFLOW_NO_FEATURE)
        assert _decisions_of(v, run) == [] and _written(v) == []

    # ── No value outside the card ───────────────────────────────────────

    def _holds(self, v: Any, marker: str) -> dict[str, int]:
        """The count of the rows of each table that hold *marker*."""
        found = {}
        for t in base._all(v, "SELECT table_name AS name FROM information_schema.tables "
                              "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"):
            n = _one(v, f'SELECT count(*) AS n FROM "{t.name}" x WHERE x::text LIKE :m',
                     m=f"%{marker}%").n
            if n:
                found[t.name] = int(n)
        return found

    def test_a_value_is_in_the_card_and_in_no_other_row_or_log(self, v, capfd, caplog):
        marker = f"zq{uuid.uuid4().hex[:10]}"
        app = v.intake[v.org_a]
        rec = _record(v, app, "request", {"need": marker})
        wid = _wf(v, _step(v, {"title": NEED}))
        before = self._holds(v, marker)
        assert before and all(t.startswith("studio_") for t in before), before
        _fire(v, app, "request", rec)
        [run] = _runs_of(v, wid)
        [made] = _decisions_of(v, run.id)
        carded = self._holds(v, marker)
        assert carded == {**before, "pm_tasks": 1}
        got = SimpleNamespace(card=made, run=run.id)
        assert _yes(v, got).status == "succeeded"
        after = self._holds(v, marker)
        assert after.pop("pm_tasks") == 1 and set(after) == set(before), after
        said = "".join(capfd.readouterr()) + caplog.text
        assert marker not in said
        assert marker not in json.dumps([payload for _t, payload in v.events], default=str)

    @pytest.mark.parametrize("at", ["card", "write"])
    def test_a_fault_names_no_value(self, v, monkeypatch, at, capfd, caplog):
        marker = f"zq{uuid.uuid4().hex[:10]}"

        async def broken(*_a: Any, **_k: Any) -> Any:
            raise RuntimeError(f"bad row: {marker}")

        if at == "card":
            monkeypatch.setattr(record_values.RecordValues, "_fit", broken)
        got = _go(v, _step(v, {"title": NEED}), _NEED)
        code = record_write.CARD_FAILED
        if at == "write":
            monkeypatch.setattr(invoke, "_do_object_write", broken)
            _yes(v, got)
            code = record_write.WRITE_FAILED
        run = _run(v, got.run)
        assert run.status == "failed"
        assert run.error.removeprefix("node 'write' failed: ") == record_write.words(code)
        assert self._holds(v, marker) == {} and _written(v) == []
        assert marker not in "".join(capfd.readouterr()) + caplog.text

    def test_the_audit_and_the_question_name_no_value(self, v):
        got = _go(v, _step(v, {"title": NEED}), {"need": "Zebra42"})
        assert "Zebra42" not in got.card.question
        assert "Zebra42" not in json.dumps(got.card.payload, default=str)
        assert _yes(v, got).status == "succeeded"
        assert not re.search("Zebra42", json.dumps(base._audit(v), default=str))

    def test_a_card_that_is_too_long_is_refused_whole(self, v):
        long = "x" * (record_write.CARD_MAX + 10)
        got = _go(v, _step(v, {"title": NEED, "note": _ref("info")}), {**_NEED, "info": long})
        assert got.status == "cancelled" and got.card is None and "xxx" not in got.error
        assert _written(v) == [] and _orders(v) == 0
