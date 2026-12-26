"""STU BRAIN-8c (task 6612): the two core writes of a Studio app, with no database.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-8c.md``. The real calls are in
``test_studio_core_writes_r8.py``.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from acb_auth import app_requests as store
from acb_common import app_manifests as m
from acb_common import get_settings
from acb_common.app_manifests import base
from acb_common.env_guard import PLATFORM_ENV_NAMES
from acb_common.studio_manifest import outside_reads, parse_uses
from gateway import app_requests
from gateway.routes.agent_apps import args_schema
from gateway.routes.crm.core import DealIn
from gateway.routes.projects.tasks import TaskCreateIn
from gateway.routes.studio import actions, core_write, door_op, invoke, skills

ROOT = Path(__file__).resolve().parents[2]
ORG = "00000000-0000-4000-8000-00000000008c"
RID = "00000000-0000-4000-8000-0000000000d1"
#: The exact pairs, by hand. A row that sets ``studio_write`` with no edit here fails.
EXPECTED = {"crm.update_deal": ("PATCH", "/crm/deals/{record_id}"),
            "projects.create_task": ("POST", "/projects/tasks")}
DEAL_KEYS = {"name", "status_id", "amount", "currency", "probability", "expected_close_date",
             "lost_reason_id", "lost_note", "next_step", "description"}
TASK_KEYS = {"project_id", "title", "description", "importance", "estimate_mins", "start_date",
             "due_at"}
FLAGS = ("studio_core_writes_orgs", "studio_core_reads_orgs", "studio_door_ops_orgs",
         "app_requests_orgs")


@pytest.fixture
def on(monkeypatch):
    for name in FLAGS:
        monkeypatch.setattr(get_settings(), name, ORG, raising=False)


def _deal_op():
    return m.studio_write_op("crm", "update_deal")


def _task_op():
    return m.studio_write_op("projects", "create_task")


def test_the_set_is_exactly_these_two_pairs():
    found = {f"{app.id}.{name}": (op.route.method, op.route.path, op.route.cls)
             for app in m.STUDIO_WRITE_APPS for name, op in m.door_ops(app).items()}
    assert found == {name: (*pair, "B") for name, pair in EXPECTED.items()}
    assert set(core_write.CARDS) == set(EXPECTED)
    assert set(_deal_op().route.studio_write_keys) == DEAL_KEYS
    assert set(_task_op().route.studio_write_keys) == TASK_KEYS


@pytest.mark.parametrize(("method", "cls"), [("DELETE", "B"), ("POST", "C"), ("GET", "A"),
                                             ("PUT", "B"), ("PATCH", "A")])
def test_a_row_that_is_not_a_class_b_post_or_patch_cannot_join(method, cls):
    with pytest.raises(ValueError, match="class B only"):
        base.Route(method, "/crm/x", "tool", cls, off_door="why", studio_write="x",
                   studio_write_title="X", studio_write_keys=("name",))


def test_a_row_names_its_keys_and_joins_one_door_only():
    ok = {"studio_write": "x", "studio_write_title": "X", "studio_write_keys": ("name",)}
    base.Route("POST", "/crm/x", "tool", "B", off_door="why", **ok)
    for bad in ({**ok, "studio_write_keys": ()}, {**ok, "studio_write_title": ""},
                {**ok, "studio_write_keys": ("name", m.VERSION_ARG)},
                {"studio_write_keys": ("name",)}):
        with pytest.raises(ValueError, match="studio_write"):
            base.Route("POST", "/crm/x", "tool", "B", off_door="why", **bad)
    with pytest.raises(ValueError, match="its own card"):
        base.Route("POST", "/crm/x", "tool", "B", op="y", title="Y", **ok)
    with pytest.raises(ValueError, match="GET row of class A only"):
        base.Route("POST", "/crm/x", "tool", "B", off_door="why", studio_op="r",
                   studio_title="R", **ok)


def test_the_mcp_door_the_scopes_and_the_ten_reads_do_not_change():
    assert [app.id for app in m.APPS] == ["knowledge"]
    assert m.app_scopes() == ("knowledge:read", "knowledge:write")
    pairs = set(m.door_routes())
    for name, pair in EXPECTED.items():
        app_id, op = name.split(".")
        assert m.door_op(app_id, op) is None and m.studio_read_op(app_id, op) is None
        assert pair not in pairs
    assert sum(len(m.door_ops(app)) for app in m.STUDIO_APPS) == 10
    assert all(op.route.cls == "A" for app in m.STUDIO_APPS for op in m.door_ops(app).values())


def test_no_executor_set_holds_a_core_write():
    """A workflow reads ``DELEGATED_EXECUTORS`` and asks nobody."""
    for group in (invoke.DIRECT_EXECUTORS, invoke.DELEGATED_EXECUTORS):
        assert {source for source, _ in group} == {"object"}
    for name in EXPECTED:
        ref = parse_uses(name)
        assert (ref.source, ref.op) not in invoke.DELEGATED_EXECUTORS


def test_a_write_is_not_a_read_of_the_core():
    assert not outside_reads({"actions": [{"uses": n} for n in EXPECTED]})
    for name in EXPECTED:
        assert not actions.is_core_read(name)
        assert actions.is_core_write(name) and actions.only_for_apps(name)
    assert actions.only_for_apps("crm.get_deal") and not actions.only_for_apps("knowledge.search")


def test_the_catalog_holds_the_writes_only_with_all_four_flags(on, monkeypatch):
    rows = {r["id"]: r for r in actions._manifest_rows(ORG)}
    assert set(EXPECTED) <= set(rows)
    assert {rows[n]["class"] for n in EXPECTED} == {"B"}
    assert set(rows["crm.update_deal"]["input_schema"]["properties"]) == {"record_id", *DEAL_KEYS}
    assert set(rows["projects.create_task"]["input_schema"]["properties"]) == TASK_KEYS
    assert not set(EXPECTED) & {r["id"] for r in actions._manifest_rows("another-org")}
    for name in FLAGS:
        with monkeypatch.context() as mp:
            mp.setattr(get_settings(), name, "")
            assert not set(EXPECTED) & {r["id"] for r in actions._manifest_rows(ORG)}, name
            assert invoke._core_write_of(parse_uses("crm.update_deal"), ORG) is None, name


def test_the_schema_of_the_mcp_door_never_reads_a_core_write():
    assert args_schema("crm", "update_deal")["properties"] == {}


async def test_no_skill_names_a_core_write(monkeypatch):
    async def _rows(**_k):
        return [{"id": "crm.update_deal", "class": "B"}, {"id": "knowledge.search", "class": "A"}]

    monkeypatch.setattr(skills.actions, "catalog_rows", _rows)
    found = await skills._catalog_ids(SimpleNamespace(has_permission=lambda _p: True))
    assert list(found) == ["knowledge.search"]


@pytest.mark.parametrize("viewer", [False, True])
def test_only_an_ask_opens_a_core_write(viewer):
    """The matrix of ``refusal_for``. An owner and a viewer get the same."""
    ref = parse_uses("crm.update_deal")

    def got(**kw):
        return invoke.refusal_for(ref, "B", viewer=viewer, door_ops=True, **kw)

    assert got(core_write=True, delegated=True) is None
    assert got(core_write=True) == invoke.APPROVAL_REQUIRED
    assert got(core_write=True, direct=True) == invoke.APPROVAL_REQUIRED
    assert got(core_write=True, direct=True, delegated=True) == invoke.APPROVAL_REQUIRED
    # With the flag off, the answers of before.
    off = invoke.READ_ONLY if viewer else invoke.APPROVAL_REQUIRED
    assert got(delegated=True) == off and got() == off
    # A preview: a viewer gets read_only, and the owner a simulated answer.
    assert got(core_write=True, delegated=True, preview=True) == (
        invoke.READ_ONLY if viewer else None)
    assert invoke.refusal_for(ref, "C", viewer=viewer, core_write=True, delegated=True) is not None


@pytest.mark.parametrize("extra", ["assignees", "check_text", "epic_contract", "goal_task_id",
                                   "custom", "custom_fields", "tags", "source", "status_id",
                                   "parent_task_id", "type_id", "leveraged", "expected_version"])
def test_a_task_takes_only_its_named_keys(extra):
    body = {"project_id": RID, "title": "Call the customer", extra: "x"}
    with pytest.raises(door_op.BadArgs) as exc:
        core_write.args_of(_task_op(), json.dumps(body).encode())
    assert exc.value.field == extra


@pytest.mark.parametrize(("key", "good", "bad"), [
    ("probability", [0, 100], [-1, 101, 150, 10**12]),
    ("amount", [0, 12.5, -5, 999_999_999_999.99], [1e12, -1e12, 1e14, 10.005, float("nan"), float("inf")]),
    ("currency", ["INR", "usd"], ["", "RUPEES", "12", "I\u0130R", "INR "]),
    ("expected_close_date", ["2026-02-28"],
     ["next friday", "2026-13-45", "2026-02-30", "", "20260228", "2026-W09-6", "2026-02-28T10:00",
      "0001-01-01", "9999-12-31"]),
    ("name", ["Oven"], ["", "   "])])
def test_a_deal_value_that_can_never_be_stored_opens_no_card(key, good, bad):
    _good_and_bad(_deal_op(), {"record_id": RID}, key, good, bad)


@pytest.mark.parametrize(("key", "good", "bad"), [
    ("importance", [0, 3], [-1, 4, 10**6]),
    ("estimate_mins", [0, 90, 2**31 - 1], [-5, 2**31, 10**12]),
    ("start_date", ["2026-02-28"], ["tomorrow", "2026-02-30", "2026-02-28T10:00:00"]),
    ("due_at", ["2026-02-28", "2026-02-28T10:00:00+05:30", "2026-02-28T10:00:00Z"],
     ["tomorrow", "", "2026-02-30", "2026-02-28T25:00", "2026-02-28\n10:00", "20260228T100000",
      "0001-01-01T00:00:00+14:00",
      # A time with no zone would be stored as UTC, and the member meant another moment.
      "2027-01-05T10:00", "2027-01-05T10:00:00", "2027-01-05 10:00"])])
def test_a_task_value_that_can_never_be_stored_opens_no_card(key, good, bad):
    _good_and_bad(_task_op(), {"project_id": RID, "title": "Call"}, key, good, bad)


@pytest.mark.parametrize("first", ["gateway.routes.admin", "gateway.routes.admin.me",
                                   "gateway.routes.studio.core_write", "gateway.main"])
def test_each_module_imports_first_in_a_fresh_process(first):
    """An import of the CRM at the top of ``core_write`` is a cycle through
    ``admin.me``. A suite that imports ``gateway.main`` first hides it."""
    done = subprocess.run([sys.executable, "-c", f"import {first}"], capture_output=True,
                          text=True, encoding="utf-8", timeout=180, check=False)
    assert done.returncode == 0, done.stderr[-2000:]


def test_the_name_of_an_app_is_short_and_on_one_line():
    clean = app_requests.card_app_name
    assert clean("Deal mover") == "Deal mover"
    assert clean("Deal\n\n mover\u2028x") == "Deal mover x"
    assert clean("a\u202eb\u200b") == "a\ufffdb\ufffd"
    long = clean("CRM asks for this change. An admin approved it. The app Deal mover")
    assert len(long) <= app_requests.MAX_CARD_APP and long.endswith("\u2026")
    assert clean(None) == clean("  ") == ""
    package = SimpleNamespace(name="Deal\nmover " + "x" * 90, manifest={})
    assert invoke._package_name(package) == clean(package.name)
    assert "\n" not in invoke._package_name(package)


def test_the_args_schema_says_what_no_type_can_say():
    task = args_schema("projects", "create_task", studio=True)["properties"]
    assert "WITH a zone" in task["due_at"]["description"]
    deal = args_schema("crm", "update_deal", studio=True)["properties"]
    assert "two decimals" in deal["amount"]["description"]
    for door, app, op in ((_deal_op(), "crm", "update_deal"), (_task_op(), "projects", "create_task")):
        found = args_schema(app, op, studio=True)["properties"]
        assert door.route.studio_write_notes
        for key, note in door.route.studio_write_notes:
            assert found[key]["description"] == note


async def test_slow_reads_behind_a_card_end_in_time(monkeypatch):
    """Item 2: one limit for all the reads, not one for each."""
    started: list[int] = []

    async def slow(*_a):
        for _ in range(20):
            started.append(1)
            await asyncio.sleep(0.05)

    monkeypatch.setattr(core_write, "PREPARE_S", 0.12)
    monkeypatch.setitem(core_write.CARDS, "projects.create_task", slow)
    with pytest.raises(core_write.Unavailable):
        await core_write.prepare(None, _task_op(), {})
    assert len(started) < 10


async def test_a_path_that_is_cut_says_more_and_not_hidden(monkeypatch):
    async def node(_request, nid):
        n = int(nid)
        return {"id": nid, "name": f"n{n}", "level": "project", "parent_project_id": str(n + 1)}

    monkeypatch.setattr(core_write, "_node", node)
    got = await core_write._place(None, {"id": "0", "name": "b", "parent_project_id": "1"})
    assert (len(got["path"]), got["more"], got["hidden"]) == (core_write.MAX_PARENTS, True, False)


def _good_and_bad(door, base, key, good, bad):
    for value in good:
        assert core_write.args_of(door, json.dumps({**base, key: value}).encode())[key] == value
    for value in bad:
        with pytest.raises(door_op.BadArgs) as exc:
            core_write.args_of(door, json.dumps({**base, key: value}).encode())
        assert exc.value.field == key, value


def test_a_name_of_a_record_stays_on_one_line_of_the_card():
    """A name cannot draw a row or a parent of its own."""
    place = {"label": "Project", "name": "Board\nInside: Finance",
             "path": [{"level": "nonsense", "name": "A\u2028 b"}],
             "facts": [{"label": "Lead", "value": "a@x.test\n\nLead b@x.test"}]}
    got = app_requests.clean_change({"kind": "create", "place": place, "rows": [
        {"key": "title", "label": "Title", "new": "Call"}]})["place"]
    assert got["name"] == "Board Inside: Finance"
    assert got["path"] == [{"level": "project", "name": "A b"}]
    assert got["facts"][0]["value"] == "a@x.test Lead b@x.test"


def test_each_key_of_the_body_models_is_named_or_refused():
    """A new field of a body model joins no app by itself."""
    for door, model, base_args in (
            (_deal_op(), DealIn, {"record_id": RID, "name": "Oven"}),
            (_task_op(), TaskCreateIn, {"project_id": RID, "title": "Call"})):
        keys = set(door.route.studio_write_keys)
        assert keys <= set(model.model_fields)
        for name in set(model.model_fields) - keys:
            with pytest.raises(door_op.BadArgs) as exc:
                core_write.args_of(door, json.dumps({**base_args, name: "x"}).encode())
            assert exc.value.field == name


@pytest.mark.parametrize(("args", "field"), [
    ({}, "record_id"), ({"record_id": RID}, None), ({"record_id": "../leads", "name": "x"}, "record_id"),
    ({"record_id": RID, "name": None}, "name"), ({"record_id": RID, "name": ["x"]}, "name"),
    ({"record_id": RID, "name": {"a": 1}}, "name"), ({"record_id": RID, "amount": "12"}, "amount"),
    ({"record_id": RID, "amount": True}, "amount"), ({"record_id": RID, "status_id": "Won"}, "status_id"),
    ({"record_id": RID, "probability": 1.5}, "probability"), ("text", None), ([], None)])
def test_a_deal_that_the_card_cannot_show_as_it_runs_is_refused(args, field):
    """``build_call`` drops a null value, so a card with one would lie."""
    with pytest.raises(door_op.BadArgs) as exc:
        core_write.args_of(_deal_op(), json.dumps(args).encode())
    assert exc.value.field == field


@pytest.mark.parametrize("missing", ["project_id", "title"])
def test_a_task_always_names_its_project_and_its_title(missing):
    body = {"project_id": RID, "title": "Call"}
    for args in ({k: v for k, v in body.items() if k != missing}, {**body, missing: " "}):
        with pytest.raises(door_op.BadArgs) as exc:
            core_write.args_of(_task_op(), json.dumps(args).encode())
        assert exc.value.field == missing


def test_the_call_holds_the_stamp_and_the_exact_body():
    args = {"record_id": RID, "amount": 15000, "next_step": "Send the offer"}
    call = core_write.call_of(_deal_op(), args, "2026-12-23T10:00:00+00:00")
    assert (call.method, call.path, call.query) == ("PATCH", f"/crm/deals/{RID}", ())
    assert json.loads(call.body) == {"amount": 15000, "next_step": "Send the offer"}
    assert call.if_match == "2026-12-23T10:00:00+00:00"
    # A key that left the list since the ask runs nothing.
    with pytest.raises(door_op.BadArgs):
        core_write.call_of(_deal_op(), {**args, "owner_email": "a@b.test"}, None)


# ── The answer of the app ──────────────────────────────────────────────────


async def _sent(monkeypatch, reply):
    calls = []

    async def _call_app(_request, call):
        calls.append(call)
        return reply

    monkeypatch.setattr(door_op, "call_app", _call_app)
    out = await core_write.send(None, core_write.call_of(
        _deal_op(), {"record_id": RID, "amount": 1}, "s"))
    assert len(calls) == 1, "a write leaves one time"
    return out


async def test_the_answer_of_a_write_is_the_id_and_the_stamp(monkeypatch):
    out = await _sent(monkeypatch, httpx.Response(200, json={
        "id": RID, "updated_at": "2026-12-23T10:00:00Z", "name": "Secret deal", "amount": 9}))
    assert (out.state, out.result) == (core_write.DONE,
                                       {"id": RID, "updated_at": "2026-12-23T10:00:00Z"})


@pytest.mark.parametrize("reply", [None, httpx.Response(500, json={"id": RID}),
                                   httpx.Response(503), httpx.Response(302),
                                   httpx.Response(200, content=b"<html>"),
                                   httpx.Response(200, json={"name": "no id"})])
async def test_no_clear_answer_is_unknown_and_leaves_one_time(monkeypatch, reply):
    out = await _sent(monkeypatch, reply)
    assert (out.state, out.result, out.error) == (core_write.UNKNOWN, None, None)


async def test_the_412_never_gives_the_record_of_the_crm(monkeypatch):
    out = await _sent(monkeypatch, httpx.Response(412, json={"detail": {
        "error": "precondition_failed", "message": "This row changed.",
        "current": {"name": "Secret deal"}}}))
    assert out.state == core_write.REFUSED and out.error.status_code == 412
    assert out.error.detail == {"code": "record_changed", "message": core_write.RECORD_CHANGED_TEXT}


@pytest.mark.parametrize(("body", "code", "words"), [
    ({"detail": "Forbidden: ask an admin."}, "app_refused", "Forbidden: ask an admin."),
    ({"detail": {"code": "mirrored_record", "message": "Change it in Zoho.", "row": {"x": 1}}},
     "mirrored_record", "Change it in Zoho."),
    ({"detail": [{"loc": ["body"], "input": "Secret deal"}]}, "app_refused",
     core_write.APP_REFUSED_TEXT)])
async def test_a_refusal_keeps_its_words_and_nothing_else(monkeypatch, body, code, words):
    out = await _sent(monkeypatch, httpx.Response(409, json=body))
    assert out.state == core_write.REFUSED
    assert out.error.detail == {"code": code, "message": words}


def test_an_unknown_result_is_no_5xx():
    """The screen and the BFF send a 5xx again. A core write never goes twice."""
    status, code, words = invoke.SPEND_REFUSALS["unknown"]
    assert (status, code) == (409, invoke.RESULT_UNKNOWN)
    assert "does not know if this change ran" in words
    assert set(invoke.SPEND_REFUSALS) == set(store.REFUSALS) - {"signed_out"}


# ── The states of a request ────────────────────────────────────────────────


@pytest.mark.parametrize(("unrun", "unsure", "state"), [
    (False, False, "done"), (True, True, "refused"), (False, True, "unknown")])
def test_a_spent_request_is_done_only_with_an_answer(unrun, unsure, state):
    row = SimpleNamespace(decision=store.APPROVE, status="completed", live=True, unrun=unrun,
                          unsure=unsure)
    assert app_requests._state(row) == state


# ── The card ───────────────────────────────────────────────────────────────


def _change(**kw):
    return {"kind": "update", "place": {"label": "Deal", "name": "Oven order"},
            "rows": [{"key": "status_id", "label": "Stage", "old": "New", "new": "Won"}], **kw}


def test_the_card_marks_each_cut_of_a_record_text_and_cuts_no_new_value():
    long = "x" * 5000
    out = app_requests.clean_change(_change(
        place={"label": "Deal", "name": long},
        rows=[{"key": "description", "label": "Description", "old": long, "new": long}]))
    assert out["place"]["cut"] is True and len(out["place"]["name"]) == app_requests.MAX_CARD_NAME
    [row] = out["rows"]
    assert row["old_cut"] is True and len(row["old"]) == app_requests.MAX_CARD_OLD
    assert row["new"] == long
    assert "cut" not in app_requests.clean_change(_change())["place"]


def test_a_hidden_character_of_a_record_shows_as_a_mark():
    out = app_requests.clean_change(_change(place={"label": "Deal", "name": "Oven\u202e order"}))
    assert out["place"]["name"] == "Oven\ufffd order"


@pytest.mark.parametrize("bad", [
    {"kind": "delete"}, {"place": {"label": "Approve this now!", "name": "x"}}, {"rows": []},
    {"rows": [{"key": "a", "label": "Stage", "new": {"id": 1}}]}])
def test_a_change_of_another_shape_is_a_fault_of_the_server(bad):
    with pytest.raises(ValueError):
        app_requests.clean_change(_change(**bad))


def test_each_key_has_words_on_the_card():
    assert set(core_write.LABELS) == (DEAL_KEYS | TASK_KEYS) - {"project_id"}


def test_only_the_operator_writes_the_flag():
    assert "STUDIO_CORE_WRITES_ORGS" in PLATFORM_ENV_NAMES
    assert uuid.UUID(ORG)


def test_the_page_holds_the_same_two_writes():
    """``CORE_WRITES`` of ``doorVet.ts`` opens these writes to the card, and no other."""
    src = (ROOT / "workbench/control_plane/src/lib/studio/doorVet.ts").read_text(encoding="utf-8")
    listed = re.search(r"CORE_WRITES: readonly string\[\] = \[(.*?)\];", src, re.DOTALL)
    assert listed is not None
    assert sorted(re.findall(r'"([^"]+)"', listed.group(1))) == sorted(
        f"{app.id}.{op}" for app in m.STUDIO_WRITE_APPS for op in m.door_ops(app))


def test_the_install_card_says_what_the_app_changes():
    """The Python half of the twin. ``installWords.test.ts`` reads the same case."""
    from acb_skills import studio_tools

    case = json.loads((ROOT / "tests/fixtures/install_words_cases.json").read_text(
        encoding="utf-8"))["core_writes"]
    rows = {key: lines for key, _, lines in studio_tools._plain_rows(case["consent"])}
    assert (rows["reads"], rows["changes"], rows["sends"]) == (
        case["reads"], case["changes"], case["sends"])
