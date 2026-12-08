"""STU-CF-R3 B2, the hermetic half: the core writes of a custom screen (task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-B2 and choice 3.
Code: ``gateway/routes/studio/invoke.py`` (``_core_write_refusal``,
``_core_op_of``, ``_run_door_op``), ``gateway/routes/studio/door_op.py``
(``screen_write_args`` and the send of the body) and
``acb_common/app_manifests`` (``SCREEN_WRITE_OPS``). The R8 half, on a real
Postgres, is ``test_studio_screen_core_writes_r8.py``. The click guard of the
page is in ``ccBridge.test.ts`` (``the core writes (STU-CF-R3 B2)``).

The real door runs on the fake session of ``test_studio_action_door.py``, and
the loopback reaches a fake CRM and Projects router in the same app. This file
proves:

- only the writes of ``SCREEN_WRITE_OPS`` run. A deal create, a delete and a
  calendar create get ``not_in_catalog``, also when a catalog row names them;
- a call with no proof of the BFF (no click in the page) gets 403
  ``approval_required``, and the door builds no card;
- with ``STUDIO_SCREEN_SDK_ORGS`` off, nothing is sent to the app;
- an install viewer (J2a) gets 403 ``read_only``, and nothing is sent;
- each key of the values must be on the allowlist of its row
  (``SCREEN_WRITE_FIELDS``). Each other key is 422 ``bad_args``, and a task
  create must name its project;
- a core write that timed out or got a 5xx answers ``write_unknown``, and its
  audit row holds ``maybe_saved``;
- a core write takes a writer slot of the org, and a busy org is 503;
- a ``core:`` action with a ``set`` is refused by the manifest check and by
  the door;
- the loopback carries the inbound identity headers and never the proof;
- a 4xx of the app keeps its status, and its body becomes one fixed sentence;
- each call writes one audit row with ``surface: screen``.

**The mutations (R7).** Each one ran alone, with this file and the R8 half.
The results are in the report of task 5549.

* B2-M1. ``ccBridge.ts`` ``coreWrite``: drop the click check. The click tests
  of ``ccBridge.test.ts`` go red.
* B2-M2. ``invoke._core_op_of``: look a class B write up in ``screen_op`` and
  ``screen_write_op`` both, or take any ``sandbox_write`` row.
  ``test_a_write_off_the_list_is_not_in_catalog`` goes red.
* B2-M3. ``door_op.forwarded``: send the email of another member.
  ``test_the_loopback_carries_the_inbound_identity`` and the org B test of the
  R8 half go red.
* B2-M4. ``invoke._core_write_refusal``: drop the viewer check.
  ``test_the_rule_of_a_core_write`` goes red.
* B2-M5. ``invoke._core_write_refusal``: drop the flag check.
  ``test_the_rule_of_a_core_write`` and ``test_the_flag_off_sends_nothing``
  go red. The R8 flag test stays green: the catalog lists no core write with
  the flag off, so the door says ``not_in_catalog``.
* B2-M6. ``door_op.screen_write_args``: check the old denylist in place of
  the allowlist. The left-out key tests here and in the R8 half go red.
* B2-M7. ``invoke._run_door_op``: drop the branch of a core write with no
  answer. ``test_a_write_with_no_answer_may_have_saved`` goes red.
* B2-M8. ``invoke._run_executor``: take no writer slot for a core write.
  ``test_a_busy_org_is_503_and_sends_nothing`` goes red.
* B2-M9. ``invoke._check``: drop the ``set`` check of a core action.
  ``test_a_core_action_with_a_set_is_refused_and_sends_nothing`` goes red.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, direct_proof, get_current_user
from acb_common import app_manifests, get_settings
from acb_common.studio_manifest import parse_uses, validate_manifest
from fastapi import APIRouter, FastAPI
from fastapi import Request as _Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from gateway.package_host import viewer as _viewer
from gateway.routes.studio import actions, door_op, invoke

from tests.unit.test_studio_action_door import (  # noqa: F401
    ANA,
    CATALOG,
    MANIFEST,
    ORG,
    _package,
    world,
)

DIRECT_KEY = "screen-core-writes-key-" + "k" * 30
DEAL = str(uuid.uuid4())
TASK = str(uuid.uuid4())
PROJECT = str(uuid.uuid4())

CORE_MANIFEST: dict[str, Any] = {**MANIFEST, "actions": [
    *MANIFEST["actions"],
    {"id": "deal_edit", "uses": "core:crm.deals.update"},
    {"id": "company_edit", "uses": "core:crm.companies.update"},
    {"id": "contact_edit", "uses": "core:crm.contacts.update"},
    {"id": "task_add", "uses": "core:projects.tasks.create"},
    {"id": "task_edit", "uses": "core:projects.tasks.update"},
    {"id": "deal_add", "uses": "core:crm.deals.create"},
    {"id": "deal_drop", "uses": "core:crm.deals.delete"},
    {"id": "cal_add", "uses": "core:projects.calendar.create"},
]}

#: The inbound headers of the door call. The first four may pass.
INBOUND: dict[str, str] = {
    "Authorization": "Bearer the-inbound-bearer", "X-User-Email": ANA,
    "X-User-Role": "employee", "X-Actor-Via": "studio:screen",
    "Cookie": "session=abc", "X-Other": "kept out",
}

#: The B2 review, P1. Each key that no core write of a screen takes: the
#: never-allow set, and the keys that the review and the probe P5 sent.
LEFT_OUT = sorted(app_manifests.SCREEN_WRITE_REFUSED_KEYS | {
    "Organization_ID", "updated_by", "owner", "unknown_key", "record_id", "task_id", "id"})

_TASK = {"title", "description", "importance", "leveraged", "estimate_mins", "start_date",
         "due_at", "tags", "status_id"}
#: The allowlist of each core write, as the report of the fix round lists it.
ALLOWLISTS = {
    ("crm", "deals", "update"): frozenset({
        "name", "amount", "currency", "probability", "expected_close_date", "next_step",
        "description"}),
    ("crm", "companies", "update"): frozenset({
        "name", "website", "industry", "no_of_employees", "annual_revenue", "phone", "email",
        "address", "description", "linkedin_url"}),
    ("crm", "contacts", "update"): frozenset({
        "first_name", "last_name", "email", "phone", "mobile", "title", "description",
        "linkedin_url"}),
    ("projects", "tasks", "create"): frozenset({"project_id", *_TASK}),
    ("projects", "tasks", "update"): frozenset({"expected_version", *_TASK}),
}

#: A secret value that an app refusal holds, which must never pass.
SECRET = "Alpha turbine order, 9 900 000"


def _core_catalog(*extra: dict[str, Any]) -> list[dict[str, Any]]:
    """The real core rows of the catalog, as ``actions._core_rows`` gives them
    for an org on the switch, and *extra*."""
    reads = [{"id": u, "class": "A", "source": "core"} for u in app_manifests.screen_ids()]
    writes = [{"id": u, "class": "B", "source": "core"} for u in app_manifests.screen_write_ids()]
    return [*CATALOG, *reads, *writes, *extra]


def _inner(w: Any) -> APIRouter:
    """A fake CRM and Projects router. Each route keeps the call and answers
    ``w.reply``."""
    r = APIRouter()

    async def _serve(request: _Request) -> JSONResponse:
        w.calls.append({
            "method": request.method, "path": request.url.path,
            "query": dict(request.query_params),
            "headers": {k.lower(): v for k, v in request.headers.items()},
            "body": await request.body()})
        status, content = w.reply
        return JSONResponse(status_code=status, content=content)

    for method, path in (*app_manifests.SCREEN_WRITE_OPS.values(),
                         ("DELETE", "/crm/deals/{record_id}"), ("POST", "/crm/deals"),
                         ("POST", "/tasks/calendar/entries")):
        r.add_api_route(path, _serve, methods=[method])
    return r


@pytest.fixture
def cw(world, monkeypatch):  # noqa: F811
    """The world, with the screen SDK on, a usable direct key, the real core
    rows in the catalog, and the fake apps."""
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    world.catalog = _core_catalog()
    world.calls = []
    world.reply = (200, {"id": DEAL, "name": "Alpha", "next_step": "Call"})
    return world


def _client(w: Any, email: str = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)
    app.include_router(_inner(w))

    def _user() -> UserContext:
        w.org = ORG
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=ORG)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


def _call(w: Any, pid: str, action: str, body: Any, *, signed: bool = True,
          email: str = ANA, query: str = "") -> Any:
    """One door call, with the proof of the BFF when *signed*: a click."""
    path = f"/studio/apps/{pid}/actions/{action}"
    headers = dict(INBOUND, **{"X-User-Email": email})
    if signed:
        headers[direct_proof.HEADER] = direct_proof.sign(DIRECT_KEY, email, "POST", path)
    return _client(w, email).post(path + query, json=body, headers=headers)


def _row(w: Any) -> dict[str, Any]:
    [row] = w.audits
    return dict(row["detail"])


class TestTheTable:
    def test_each_write_maps_to_its_sandbox_write_row(self):
        class _User:
            agent = None

        for (app, kind, verb), pair in app_manifests.SCREEN_WRITE_OPS.items():
            refusal, door = invoke._core_op_of(
                parse_uses(f"core:{app}.{kind}.{verb}"), _User(), "B")
            assert refusal is None and door is not None
            assert (door.route.method, door.route.path) == pair
            assert door.route.sandbox_write and door.route.cls == "B" and not door.name
            assert door_op.is_screen_write(door)

    @pytest.mark.parametrize("uses", [
        "core:crm.deals.create", "core:crm.deals.delete", "core:crm.companies.create",
        "core:crm.contacts.delete", "core:projects.tasks.delete",
        "core:projects.calendar.create", "core:crm.leads.update"])
    def test_a_write_off_the_list_is_not_in_catalog(self, uses):
        class _User:
            agent = None

        assert invoke._core_op_of(parse_uses(uses), _User(), "B") == (
            invoke.NOT_IN_CATALOG, None)

    def test_a_read_and_a_write_do_not_cross(self):
        class _User:
            agent = None

        # A class A call of a write and a class B call of a read find no row.
        assert invoke._core_op_of(parse_uses("core:crm.deals.update"), _User(), "A") == (
            invoke.NOT_IN_CATALOG, None)
        assert invoke._core_op_of(parse_uses("core:crm.deals.list"), _User(), "B") == (
            invoke.NOT_IN_CATALOG, None)
        assert invoke._core_op_of(parse_uses("core:crm.deals.update"), _User(), "C") == (
            invoke.NOT_IN_CATALOG, None)

    def test_an_outside_agent_gets_no_core_write(self):
        class _Agent:
            agent = object()

        assert invoke._core_op_of(parse_uses("core:crm.deals.update"), _Agent(), "B") == (
            invoke.OUTSIDE_AGENT, None)


def test_the_rule_of_a_core_write():
    ref = parse_uses("core:crm.deals.update")
    assert invoke._key(ref) == invoke.CORE_OP
    on = {"screen_sdk": True}
    # Only a direct call runs it. The door builds no card for a core write.
    assert invoke.refusal_for(ref, "B", direct=True, **on) is None
    assert invoke.refusal_for(ref, "B", **on) == invoke.APPROVAL_REQUIRED
    assert invoke.refusal_for(ref, "B", delegated=True, **on) == invoke.APPROVAL_REQUIRED
    assert invoke.refusal_for(ref, "C", direct=True, **on) == invoke.APPROVAL_REQUIRED
    # A preview passes, and the door simulates it.
    assert invoke.refusal_for(ref, "B", preview=True, **on) is None
    # The flag off: no core write, with a proof too.
    assert invoke.refusal_for(ref, "B", direct=True) == invoke.SOURCE_NOT_OPEN
    assert invoke.refusal_for(ref, "B", preview=True) == invoke.SOURCE_NOT_OPEN
    # A viewer of an install is read only, with the flag on or off.
    for sdk in (True, False):
        assert invoke.refusal_for(ref, "B", direct=True, viewer=True,
                                  screen_sdk=sdk) == invoke.READ_ONLY
        assert invoke.refusal_for(ref, "B", preview=True, viewer=True,
                                  screen_sdk=sdk) == invoke.READ_ONLY


class TestTheArgs:
    def _door(self, key: tuple[str, str, str]) -> Any:
        door = app_manifests.screen_write_op(*key)
        assert door is not None
        return door

    def test_an_update_puts_the_id_in_the_path_and_the_values_in_the_body(self):
        call, lowered = door_op.call_of(self._door(("crm", "deals", "update")), json.dumps(
            {"id": DEAL, "values": {"next_step": "Call", "amount": 10}}).encode())
        assert (call.method, call.path, call.query, lowered) == (
            "PATCH", f"/crm/deals/{DEAL}", (), False)
        assert json.loads(call.body) == {"next_step": "Call", "amount": 10}

    def test_a_create_has_no_id(self):
        door = self._door(("projects", "tasks", "create"))
        call, _ = door_op.call_of(door, json.dumps(
            {"values": {"project_id": PROJECT, "title": "Ring the buyer"}}).encode())
        assert (call.method, call.path) == ("POST", "/projects/tasks")
        assert json.loads(call.body) == {"project_id": PROJECT, "title": "Ring the buyer"}
        with pytest.raises(door_op.BadArgs) as caught:
            door_op.call_of(door, json.dumps({"id": TASK, "values": {}}).encode())
        assert caught.value.field == "id"

    @pytest.mark.parametrize("op", sorted(app_manifests.SCREEN_WRITE_OPS))
    @pytest.mark.parametrize("key", LEFT_OUT)
    def test_each_key_off_the_allowlist_is_refused_on_each_op(self, op, key):
        """The B2 review, P1: the door takes only the keys of the allowlist of
        the row. Each key that it leaves out is refused alone, by its name."""
        allowed, _ = app_manifests.screen_write_fields(self._door(op))
        if key in allowed:
            pytest.skip("allowed on this op")  # pragma: no cover - LEFT_OUT has none
        door = self._door(op)
        values: dict[str, Any] = {key: "agent:x" if key == "assignees" else "x"}
        if op[2] == "create":
            values = {"project_id": PROJECT, **values}
        body: dict[str, Any] = {"values": values}
        if op[2] == "update":
            body["id"] = DEAL
        with pytest.raises(door_op.BadArgs) as caught:
            door_op.call_of(door, json.dumps(body).encode())
        assert caught.value.field == key

    @pytest.mark.parametrize("op", [("projects", "tasks", "create"), ("projects", "tasks", "update")])
    @pytest.mark.parametrize("text", ["Ask @ceo@acme.example", "@a.b@x.io first", "cc @PEER@Acme.Example."])
    def test_a_task_description_with_a_mention_is_refused(self, op, text):
        """The B2 fix review, P1: Projects notifies each @mention of a task
        description and makes the person a watcher. A screen writes with no
        card, so the door refuses the mention on both task rows."""
        values: dict[str, Any] = {"description": text}
        if op[2] == "create":
            values = {"project_id": PROJECT, **values}
        body: dict[str, Any] = {"values": values}
        if op[2] == "update":
            body["id"] = TASK
        with pytest.raises(door_op.BadArgs) as caught:
            door_op.call_of(self._door(op), json.dumps(body).encode())
        assert caught.value.field == "description"

    @pytest.mark.parametrize("op,text", [
        (("projects", "tasks", "update"), "Mail ceo at acme dot example, or @ceo"),
        (("crm", "deals", "update"), "Ask @ceo@acme.example"),
    ])
    def test_a_description_with_no_mention_or_off_projects_passes(self, op, text):
        call, _ = door_op.call_of(self._door(op), json.dumps(
            {"id": TASK if op[0] == "projects" else DEAL, "values": {"description": text}}).encode())
        assert json.loads(call.body) == {"description": text}

    def test_each_allowed_key_passes_on_its_op(self):
        for op in app_manifests.SCREEN_WRITE_OPS:
            door = self._door(op)
            allowed, _required = app_manifests.screen_write_fields(door)
            values = {k: "x" for k in sorted(allowed)}
            body: dict[str, Any] = {"values": values}
            if op[2] == "update":
                body["id"] = TASK
            call, _ = door_op.call_of(door, json.dumps(body).encode())
            sent = json.loads(call.body)
            assert set(sent) | ({"expected_version"} if call.if_match else set()) == set(allowed)

    def test_the_allowlists(self):
        f = app_manifests.SCREEN_WRITE_FIELDS
        assert f == ALLOWLISTS
        want = {("projects", "tasks", "create"): frozenset({"project_id"})}
        assert want == app_manifests.SCREEN_WRITE_REQUIRED
        for allowed in f.values():
            assert not allowed & app_manifests.SCREEN_WRITE_REFUSED_KEYS

    def test_a_task_update_sends_its_version_as_if_match(self):
        call, _ = door_op.call_of(self._door(("projects", "tasks", "update")), json.dumps(
            {"id": TASK, "values": {"title": "x", "expected_version": "v7"}}).encode())
        assert call.if_match == "v7" and json.loads(call.body) == {"title": "x"}

    @pytest.mark.parametrize("values", [{"title": "x"}, {"project_id": None, "title": "x"},
                                        {"project_id": "", "title": "x"}])
    def test_a_task_create_names_its_project(self, values):
        with pytest.raises(door_op.BadArgs) as caught:
            door_op.call_of(self._door(("projects", "tasks", "create")),
                            json.dumps({"values": values}).encode())
        assert caught.value.field == "project_id"

    @pytest.mark.parametrize("body,field", [
        ({"values": {"name": "x"}}, "id"),
        ({"id": DEAL}, "values"),
        ({"id": DEAL, "values": {"name": "x"}, "extra": 1}, "extra"),
        ({"id": DEAL, "values": [1]}, "values"),
        ({"id": 5, "values": {}}, "id"),
        ({"id": "", "values": {}}, "id"),
        ({"id": DEAL, "values": {"record_id": str(uuid.uuid4())}}, "record_id"),
    ])
    def test_a_body_of_another_shape_is_refused(self, body, field):
        with pytest.raises(door_op.BadArgs) as caught:
            door_op.call_of(self._door(("crm", "deals", "update")), json.dumps(body).encode())
        assert caught.value.field == field


class TestTheFlow:
    def test_the_owner_updates_a_deal_after_a_click(self, cw):
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "Call"}})
        assert r.status_code == 200, r.text
        assert r.json() == {"result": cw.reply[1], "truncated": False}
        [call] = cw.calls
        assert (call["method"], call["path"]) == ("PATCH", f"/crm/deals/{DEAL}")
        assert json.loads(call["body"]) == {"next_step": "Call"}
        assert _row(cw) == {"action": "deal_edit", "uses": "core:crm.deals.update",
                            "class": "B", "outcome": "ran", "surface": "screen",
                            "status": 200, "record_id": DEAL}

    def test_a_task_create_goes_to_the_projects_route(self, cw):
        pid = _package(cw, manifest=CORE_MANIFEST)
        cw.reply = (201, {"id": TASK, "title": "Ring the buyer"})
        r = _call(cw, pid, "task_add", {"values": {"project_id": PROJECT,
                                                    "title": "Ring the buyer"}})
        assert r.status_code == 200, r.text
        [call] = cw.calls
        assert (call["method"], call["path"]) == ("POST", "/projects/tasks")
        assert json.loads(call["body"]) == {"project_id": PROJECT, "title": "Ring the buyer"}
        assert (_row(cw)["outcome"], _row(cw)["record_id"]) == ("ran", TASK)

    def test_the_loopback_carries_the_inbound_identity(self, cw):
        """The four inbound identity headers pass unchanged. No proof, no
        cookie and no other header reaches the app."""
        pid = _package(cw, manifest=CORE_MANIFEST)
        assert _call(cw, pid, "task_edit", {"id": TASK, "values": {"title": "x"}}
                     ).status_code == 200
        got = cw.calls[0]["headers"]
        assert {k: got[k] for k in door_op.FORWARDED} == {
            "authorization": INBOUND["Authorization"], "x-user-email": ANA,
            "x-user-role": "employee", "x-actor-via": "studio:screen"}
        assert direct_proof.HEADER.lower() not in got
        assert "cookie" not in got and "x-other" not in got

    def test_no_click_is_approval_required_and_sends_nothing(self, cw):
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}},
                  signed=False)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "approval_required"
        assert cw.calls == []
        row = _row(cw)
        assert (row["outcome"], row["reason"], row["surface"]) == (
            "refused", "approval_required", "screen")

    def test_a_card_is_never_opened_for_a_core_write(self, cw, monkeypatch):
        pid = _package(cw, manifest=CORE_MANIFEST)
        monkeypatch.setattr(invoke.app_requests, "requests_allowed", lambda org: True)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}},
                  signed=False, query="?ask=1")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "approval_required"
        assert cw.calls == []

    def test_the_flag_off_sends_nothing(self, cw, monkeypatch):
        pid = _package(cw, manifest=CORE_MANIFEST)
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "source_not_open"
        assert cw.calls == []

    @pytest.mark.parametrize("action", ["deal_add", "deal_drop", "cal_add"])
    def test_a_write_that_the_catalog_does_not_list_sends_nothing(self, cw, action):
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, action, {"values": {"name": "x"}})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "not_in_catalog"
        assert cw.calls == []

    def test_a_catalog_row_of_a_write_off_the_list_still_sends_nothing(self, cw):
        """A catalog that names a deal create, by a later change or a bug,
        still opens no row: the table of the door decides."""
        cw.catalog = _core_catalog({"id": "core:crm.deals.create", "class": "B",
                                    "source": "core"},
                                   {"id": "core:crm.deals.delete", "class": "B",
                                    "source": "core"})
        pid = _package(cw, manifest=CORE_MANIFEST)
        for action in ("deal_add", "deal_drop"):
            r = _call(cw, pid, action, {"values": {"name": "x"}})
            assert r.status_code == 403 and r.json()["detail"]["code"] == "not_in_catalog"
        assert cw.calls == []

    def test_an_install_viewer_is_read_only_and_sends_nothing(self, cw, monkeypatch):
        pid = _package(cw, manifest=CORE_MANIFEST)
        monkeypatch.setattr(get_settings(), "package_host_orgs", "*")

        async def _installed(db, *, viewer, app_id):
            return _viewer.InstalledApp(id=app_id, version=4, manifest=CORE_MANIFEST)

        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}},
                  email="ben@example.test")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "read_only"
        assert cw.calls == []
        row = _row(cw)
        assert (row["reason"], row["viewer"], row["surface"]) == ("read_only", True, "screen")

    def test_a_viewer_found_at_the_second_check_is_read_only(self):
        out = invoke._Outcome(action="deal_edit")
        out.uses, out.viewer = "core:crm.deals.update", True
        door = app_manifests.screen_write_op("crm", "deals", "update")
        held = invoke._held_door_op(parse_uses(out.uses), out, out.uses, "B", door)
        assert held is None and out.refusal == invoke.READ_ONLY

    @pytest.mark.parametrize("key", ["organization_id", "owner_email", "created_by", "owner",
                                     "Organization_ID", "company_id", "custom", "source"])
    def test_an_identity_key_is_422_and_sends_nothing(self, cw, key):
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {key: "x@else.test"}})
        assert r.status_code == 422
        assert (r.json()["detail"]["code"], r.json()["detail"]["field"]) == ("bad_args", key)
        assert cw.calls == []
        assert _row(cw)["outcome"] == "refused"

    @pytest.mark.parametrize("values,key", [
        ({"assignees": ["agent:x"]}, "assignees"),
        ({"assignees": ["ben@example.test"]}, "assignees"),
        ({"check_text": "rm -rf /"}, "check_text"),
        ({"epic_contract": {}}, "epic_contract"),
        ({"goal_task_id": TASK}, "goal_task_id"),
        ({"parent_task_id": TASK}, "parent_task_id"),
        ({"custom_fields": {}}, "custom_fields"),
    ])
    def test_a_task_create_with_a_dangerous_key_is_422_and_sends_nothing(self, cw, values, key):
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, "task_add", {"values": {"project_id": PROJECT, "title": "x",
                                                   **values}})
        assert r.status_code == 422
        assert (r.json()["detail"]["code"], r.json()["detail"]["field"]) == ("bad_args", key)
        assert cw.calls == []

    @pytest.mark.parametrize("fault", ["timeout", "500", "502"])
    def test_a_write_with_no_answer_may_have_saved(self, cw, monkeypatch, fault):
        """The B2 review, P3: a core write that timed out or got a 5xx may
        have committed. The frame hears that, and the audit row says so."""
        pid = _package(cw, manifest=CORE_MANIFEST)
        if fault == "timeout":
            async def _slow(app, call, headers):
                cw.calls.append({"sent": True})
                raise TimeoutError

            monkeypatch.setattr(door_op, "_send", _slow)
        else:
            cw.reply = (int(fault), {"detail": SECRET})
        r = _call(cw, pid, "task_add", {"values": {"project_id": PROJECT, "title": "x"}})
        assert r.status_code == 503
        assert r.json()["detail"] == {"code": invoke.CORE_WRITE_UNKNOWN,
                                      "message": invoke.CORE_WRITE_UNKNOWN_TEXT}
        assert "retry-after" not in {k.lower() for k in r.headers}
        assert SECRET not in r.text
        row = _row(cw)
        assert (row["outcome"], row["reason"], row["maybe_saved"], row["surface"]) == (
            "failed", invoke.CORE_WRITE_UNKNOWN, True, "screen")
        assert len(cw.calls) == 1

    def test_a_core_read_that_fails_keeps_the_old_answer(self, cw, monkeypatch):
        async def _slow(app, call, headers):
            raise TimeoutError

        monkeypatch.setattr(door_op, "_send", _slow)
        pid = _package(cw, manifest={**CORE_MANIFEST, "actions": [
            *CORE_MANIFEST["actions"], {"id": "deal", "uses": "core:crm.deals.get"}]})
        r = _call(cw, pid, "deal", {"record_id": DEAL}, signed=False)
        assert r.status_code == 503 and r.json()["detail"]["code"] == "app_unavailable"
        assert "maybe_saved" not in _row(cw)

    def test_a_busy_org_is_503_and_sends_nothing(self, cw, monkeypatch):
        """The B2 review: a core write takes a writer slot of the org."""
        monkeypatch.setattr(invoke, "WRITERS_PER_ORG", 0)
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}})
        assert r.status_code == 503 and r.json()["detail"]["code"] == invoke.STORE_BUSY
        assert cw.calls == []

    def test_a_core_read_takes_no_writer_slot(self, cw, monkeypatch):
        monkeypatch.setattr(invoke, "WRITERS_PER_ORG", 0)
        pid = _package(cw, manifest={**CORE_MANIFEST, "actions": [
            *CORE_MANIFEST["actions"], {"id": "deal", "uses": "core:crm.deals.get"}]})
        app = _client(cw)
        app.app.add_api_route("/crm/deals/{record_id}", lambda record_id: {"id": record_id},
                              methods=["GET"])
        r = app.post(f"/studio/apps/{pid}/actions/deal", json={"record_id": DEAL},
                     headers=INBOUND)
        assert r.status_code == 200, r.text

    def test_a_core_action_with_a_set_is_refused_and_sends_nothing(self, cw):
        """The verifier, LOW: the door would drop a ``set`` of a core action,
        so it refuses the action."""
        pid = _package(cw, manifest={**CORE_MANIFEST, "actions": [
            *CORE_MANIFEST["actions"],
            {"id": "deal_won", "uses": "core:crm.deals.update", "set": {"name": "Won"}}]})
        r = _call(cw, pid, "deal_won", {"id": DEAL, "values": {"next_step": "x"}})
        assert r.status_code in (403, 422), r.text
        assert r.json()["detail"]["code"] == invoke.BAD_SET
        assert cw.calls == []

    def test_the_manifest_check_refuses_a_set_on_a_core_action(self):
        manifest = {"studio": 1, "id": "pulse", "name": "Pulse", "purpose": "Edit deals.",
                    "objects": [], "actions": [
                        {"id": "won", "uses": "core:crm.deals.update", "set": {"name": "Won"}}]}
        errors = validate_manifest(manifest, catalog={"core:crm.deals.update": "B"})
        assert [e.path for e in errors] == ["$.actions[0].set"]
        manifest["actions"][0]["set"] = None
        assert validate_manifest(manifest, catalog={"core:crm.deals.update": "B"}) == []

    @pytest.mark.parametrize("status", [403, 404, 409, 412, 422])
    def test_a_refusal_of_the_app_passes_with_no_data(self, cw, status):
        pid = _package(cw, manifest=CORE_MANIFEST)
        cw.reply = (status, {"detail": {"code": "x", "current": {"name": SECRET}}})
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}})
        assert r.status_code == status
        assert r.json() == {"detail": {"code": "app_refused",
                                       "message": invoke.CORE_WRITE_REFUSED}}
        assert SECRET not in r.text
        row = _row(cw)
        assert (row["outcome"], row["reason"], row["status"], row["surface"]) == (
            "refused", "app_refused", status, "screen")
        assert SECRET not in json.dumps(row) and "record_id" not in row

    def test_a_preview_is_simulated_and_sends_nothing(self, cw):
        pid = _package(cw, manifest=CORE_MANIFEST)
        r = _call(cw, pid, "deal_edit", {"id": DEAL, "values": {"next_step": "x"}},
                  query="?preview=1")
        assert r.status_code == 200, r.text
        assert r.json()["simulated"]["uses"] == "core:crm.deals.update"
        assert cw.calls == []
        assert _row(cw)["outcome"] == "simulated"

    def test_a_core_read_keeps_its_answer_and_its_row(self, cw):
        """B1 does not change: a read sends no body, and its row has no surface."""
        pid = _package(cw, manifest={**CORE_MANIFEST, "actions": [
            *CORE_MANIFEST["actions"], {"id": "deal", "uses": "core:crm.deals.get"}]})
        app = _client(cw)
        app.app.add_api_route("/crm/deals/{record_id}", lambda record_id: {"id": record_id},
                              methods=["GET"])
        r = app.post(f"/studio/apps/{pid}/actions/deal", json={"record_id": DEAL},
                     headers=INBOUND)
        assert r.status_code == 200, r.text
        row = _row(cw)
        assert "surface" not in row and row["class"] == "A"


def test_the_mock_of_the_kit_takes_the_same_fields():
    """``MOCK_CORE_FIELDS`` of the outside kit equals the allowlist of the door,
    so a screen that runs on the mock runs on Metorite too."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2]
    src = (root / "workbench/control_plane/src/lib/studio/outsideKit/mockDoor.ts").read_text(
        encoding="utf-8")
    task = re.findall(r'"([a-z_]+)"', re.search(r"const TASK_FIELDS = \[(.*?)\];", src).group(1))
    body = re.search(r"MOCK_CORE_FIELDS[^=]*= \{(.*?)\n\};", src, re.S).group(1)
    got = {}
    for name, items in re.findall(r'"([a-z]+\.[a-z]+)": \[(.*?)\]', body):
        keys = set(re.findall(r'"([a-z_]+)"', items))
        if "...TASK_FIELDS" in items:
            keys |= set(task)
        got[name] = frozenset(keys)
    want = {f"{k}.{v}": fields for (_, k, v), fields in app_manifests.SCREEN_WRITE_FIELDS.items()}
    assert got == want
