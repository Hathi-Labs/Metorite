"""STU-CF-R3 A2, the hermetic half: the direct writes of a custom screen (task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-A2. Code:
``gateway/routes/studio/screen_writes.py``. The R8 half, on a real Postgres, is
``test_studio_screen_writes_r8.py``. The click guard of the page is in
``ccBridge.test.ts`` (``the screen writes (STU-CF-R3 A2)``).

The real route runs on the fake session of ``test_studio_action_door.py``,
with a fake ``apply_writes`` that keeps each call. This file proves:

- with ``STUDIO_SCREEN_SDK_ORGS`` off, the route is 404 and writes nothing;
- with no proof of the BFF, the route is 403 and reads no body byte;
- a batch of 20 updates is ONE ``apply_writes`` call, and 20 audit rows with
  ``surface: screen``, in the same session;
- 51 ops are 422 ``too_many_writes`` with the fixed text, and nothing runs;
- a refusal at op 7 names index 7, writes nothing, and its one audit row is
  ``refused``;
- each op is checked for its declaration and its class before any write: an
  undeclared op or a read op stops the batch before ``apply_writes``;
- a viewer of an install gets 403 ``read_only`` and reads no body byte;
- a body that names an org, a member or a package changes nothing.

**The mutations (R7).** Each one ran alone on 2026-12-08, on this file,
``test_studio_direct_proof.py`` and ``test_studio_screen_writes_r8.py``:

* W1. ``_ops``: drop the 50 cap. ``test_51_ops_are_refused_with_the_fixed_text``
  and ``test_r8_51_ops_are_refused_and_nothing_is_written`` go red.
* W2. ``_apply``: one ``apply_writes`` call for each op. Three tests of
  ``TestTheBatch`` and ``test_r8_a_record_of_org_b_in_a_batch_writes_nothing``
  go red: the first five updates commit.
* W3. ``screen_writes``: drop the viewer check before the body.
  ``test_an_install_viewer_is_read_only_and_reads_no_body`` goes red. Also with
  the viewer check of ``_second_check`` gone, the R8 viewer test stays green,
  because ``_second_check`` still refuses a package that is not a ``Package``.
* W4. ``screen_writes``: drop the flag check. Two ``TestTheGate`` tests, the
  order fence of each file and ``test_r8_the_flag_off_and_no_proof_write_nothing``
  go red.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, direct_proof, get_current_user
from acb_common import get_settings
from acb_common.studio_fields import FieldError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.package_host import viewer as _viewer
from gateway.routes.studio import actions, invoke, screen_writes
from gateway.studio import objects_store

from tests.unit.test_studio_action_door import (  # noqa: F401
    ANA,
    MANIFEST,
    NOW,
    ORG,
    OTHER,
    _object,
    _package,
    world,
)

DIRECT_KEY = "screen-writes-direct-key-" + "k" * 30

BATCH_MANIFEST: dict[str, Any] = {
    **MANIFEST,
    "actions": [*MANIFEST["actions"],
                {"id": "approve", "uses": "object:visit.update", "set": {"notes": "Approved"}}],
}


@pytest.fixture
def sw(world, monkeypatch):  # noqa: F811
    """The world, with the screen SDK on, a usable direct key, a fake
    ``apply_writes`` that keeps each call, and the audit writers."""
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    w = world
    w.calls, w.rows_in, w.rows_bound, w.events, w.write_raises = [], [], [], [], None

    async def _apply(db, actor, *, package_id, writes, viewer, via=None):
        w.log.append("write")
        w.calls.append({"db": db, "actor": actor, "package_id": package_id,
                        "writes": list(writes), "viewer": viewer, "via": via})
        if w.write_raises is not None:
            raise w.write_raises
        return [True if s.op == "delete" else objects_store.Record(
            str(s.record_id or uuid.uuid4()), s.object_id, dict(s.data or {}), actor, actor, NOW,
            NOW) for s in writes]

    async def _audit_in(db, **kw):
        w.log.append("audit_in")
        w.rows_in.append((db, kw))

    async def _audit_bound(**kw):
        w.log.append("audit_bound")
        w.rows_bound.append(kw)

    async def _emit(event_type, payload, link=None):
        w.events.append((event_type, payload))

    monkeypatch.setattr(objects_store, "apply_writes", _apply)
    monkeypatch.setattr(screen_writes, "_tenant_session", invoke._tenant_session)
    monkeypatch.setattr(screen_writes, "record_app_audit_in", _audit_in)
    monkeypatch.setattr(screen_writes, "record_app_audit_bound", _audit_bound)
    monkeypatch.setattr(screen_writes, "emit_record_event", _emit)
    invoke._IN_FLIGHT.clear()
    yield w
    invoke._IN_FLIGHT.clear()


def _client(w: Any, org: str = ORG, email: str = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        w.org = org
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=org)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


def _path(pid: str) -> str:
    return f"/studio/apps/{pid}/screen/writes"


def _post(w: Any, pid: str, body: Any, *, signed: bool = True, email: str = ANA,
          org: str = ORG) -> Any:
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", _path(pid))
               } if signed else {}
    return _client(w, org, email).post(_path(pid), json=body, headers=headers)


def _updates(n: int, action: str = "change") -> list[dict[str, Any]]:
    return [{"action": action, "id": str(uuid.uuid4()), "data": {"notes": f"Approved {i}"}}
            for i in range(n)]


def _setup(w: Any, manifest: dict[str, Any] | None = None) -> str:
    pid = _package(w, manifest=manifest or BATCH_MANIFEST)
    _object(w, pid)
    return pid


class TestTheGate:
    def test_the_flag_off_is_404_and_writes_nothing(self, sw, monkeypatch):
        pid = _setup(sw)
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
        r = _post(sw, pid, {"ops": _updates(1)})
        assert (r.status_code, r.json()) == (404, {"detail": "Not found"})
        assert sw.calls == [] and sw.rows_in == [] and sw.rows_bound == []
        assert "open" not in sw.log

    def test_the_flag_of_another_org_is_404(self, sw, monkeypatch):
        pid = _setup(sw)
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", OTHER)
        assert _post(sw, pid, {"ops": _updates(1)}).status_code == 404
        assert sw.calls == []

    def test_no_proof_is_403_and_reads_no_body(self, sw):
        pid = _setup(sw)
        r = _post(sw, pid, {"ops": _updates(1)}, signed=False)
        assert r.status_code == 403
        assert r.json()["detail"]["code"] == "approval_required"
        assert sw.calls == [] and "open" not in sw.log

    def test_a_proof_of_the_action_route_does_not_open_this_route(self, sw):
        pid = _setup(sw)
        other = f"/studio/apps/{pid}/actions/change"
        headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, ANA, "POST", other)}
        r = _client(sw).post(_path(pid), json={"ops": _updates(1)}, headers=headers)
        assert r.status_code == 403 and sw.calls == []

    def test_a_package_of_another_org_is_404(self, sw):
        pid = _setup(sw)
        r = _post(sw, pid, {"ops": _updates(1)}, org=OTHER)
        assert r.status_code == 404 and sw.calls == []


class TestTheBatch:
    def test_a_batch_of_20_is_one_apply_writes_and_20_audit_rows(self, sw):
        """The demo of R3-A2: an approvals screen updates 20 rows in one batch."""
        pid = _setup(sw)
        ops = _updates(20)
        r = _post(sw, pid, {"ops": ops})
        assert r.status_code == 200, r.text
        assert len(sw.calls) == 1
        call = sw.calls[0]
        assert [s.record_id for s in call["writes"]] == [o["id"] for o in ops]
        assert {s.op for s in call["writes"]} == {"update"}
        assert call["actor"] == ANA and call["viewer"].email == ANA and call["via"] is None
        assert call["package_id"] == pid
        # The write and its 20 rows share ONE session, and the row is never bound.
        assert len(sw.rows_in) == 20 and sw.rows_bound == []
        assert {id(db) for db, _ in sw.rows_in} == {id(call["db"])}
        assert sw.log[-23:] == ["open", "write", *["audit_in"] * 20, "close"]
        for i, (_, kw) in enumerate(sw.rows_in):
            d = kw["detail"]
            assert (kw["app_id"], kw["user_email"], kw["kind"]) == (pid, ANA, "action")
            assert d == {"surface": "screen", "outcome": "ran", "writes": 20, "action": "change",
                         "uses": "object:visit.update", "class": "B", "index": i,
                         "record_id": ops[i]["id"]}
        assert r.json()["writes"] == [{"object": "visit", "op": "update", "id": o["id"]}
                                      for o in ops]
        assert [e[0] for e in sw.events] == ["studio.record.updated"] * 20

    def test_51_ops_are_refused_with_the_fixed_text(self, sw):
        pid = _setup(sw)
        r = _post(sw, pid, {"ops": _updates(51)})
        assert r.status_code == 422
        assert r.json()["detail"]["code"] == "too_many_writes"
        assert r.json()["detail"]["message"] == screen_writes.TOO_MANY_TEXT
        assert sw.calls == []
        assert [kw["detail"]["reason"] for kw in sw.rows_bound] == ["too_many_writes"]
        assert screen_writes.MAX_SCREEN_WRITES == 50
        assert _post(sw, pid, {"ops": _updates(50)}).status_code == 200

    def test_a_refusal_at_op_7_names_index_7_and_writes_nothing(self, sw):
        pid = _setup(sw)
        sw.write_raises = objects_store.BatchError(
            7, FieldError("notes", "Field `notes` is too long."))
        r = _post(sw, pid, {"ops": _updates(20)})
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert (detail["code"], detail["index"]) == ("field_invalid", 7)
        assert len(sw.calls) == 1 and sw.events == []
        assert len(sw.rows_in) == 1
        row = sw.rows_in[0][1]["detail"]
        assert (row["outcome"], row["reason"], row["index"], row["surface"]) == (
            "refused", "field_invalid", 7, "screen")

    def test_a_missing_record_is_404_with_its_index(self, sw):
        pid = _setup(sw)
        sw.write_raises = objects_store.BatchError(3, objects_store.RecordNotFound("gone"))
        r = _post(sw, pid, {"ops": _updates(5)})
        assert r.status_code == 404 and r.json()["detail"]["index"] == 3
        assert sw.rows_in[0][1]["detail"]["outcome"] == "not_found"

    @pytest.mark.parametrize("bad,code", [
        ({"action": "nope", "id": "x", "data": {}}, "not_declared"),
        ({"action": "find"}, "source_not_open"),
        ({"action": "peek", "id": "x"}, "source_not_open"),
        ({"action": "propose", "data": {}}, "source_not_open"),
    ])
    def test_each_op_is_checked_before_any_write(self, sw, bad, code):
        pid = _setup(sw)
        ops = [*_updates(4), bad, *_updates(3)]
        r = _post(sw, pid, {"ops": ops})
        assert r.status_code == 403
        assert (r.json()["detail"]["code"], r.json()["detail"]["index"]) == (code, 4)
        assert sw.calls == [] and sw.events == []

    def test_a_declared_set_joins_the_data(self, sw):
        pid = _setup(sw)
        rid = str(uuid.uuid4())
        r = _post(sw, pid, {"ops": [{"action": "approve", "id": rid}]})
        assert r.status_code == 200, r.text
        assert dict(sw.calls[0]["writes"][0].data) == {"notes": "Approved"}

    @pytest.mark.parametrize("body", [
        {"ops": []}, {"ops": "x"}, {"ops": [{"action": "change"}], "extra": 1},
        {"ops": [{"action": "change", "id": "x", "data": {}, "org": "x"}]},
        {"ops": [{"action": "Change"}]}, [1],
    ])
    def test_a_bad_body_is_422_and_writes_nothing(self, sw, body):
        pid = _setup(sw)
        r = _post(sw, pid, body)
        assert r.status_code == 422 and sw.calls == []

    def test_a_body_that_names_an_org_or_a_member_changes_nothing(self, sw):
        pid = _setup(sw)
        r = _post(sw, pid, {"ops": [{"action": "change", "id": str(uuid.uuid4()),
                                     "data": {"organization_id": OTHER}}]})
        # The store sees the key as a field of the record, and the session stays the member's.
        assert r.status_code == 200
        assert sw.calls[0]["actor"] == ANA and sw.calls[0]["package_id"] == pid


class TestTheViewer:
    def test_an_install_viewer_is_read_only_and_reads_no_body(self, sw, monkeypatch):
        pid = _setup(sw)
        monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
        reads: list[int] = []

        async def _installed(db, *, viewer, app_id):
            return _viewer.InstalledApp(id=app_id, version=3, manifest=BATCH_MANIFEST)

        async def _no_body(request):
            reads.append(1)
            return b""

        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        monkeypatch.setattr(invoke, "_read_body", _no_body)
        r = _post(sw, pid, {"ops": _updates(2)}, email="ben@example.test")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "read_only"
        assert sw.calls == [] and reads == []
        row = sw.rows_bound[0]["detail"]
        assert (row["reason"], row["viewer"], row["version"]) == ("read_only", True, 3)


def test_the_route_is_one_apply_writes_after_the_checks() -> None:
    """The fence of the one write of this route (R7)."""
    import inspect
    from pathlib import Path

    whole = Path(screen_writes.__file__).read_text(encoding="utf-8")
    assert whole.count("apply_writes(") == 1
    assert "apply_writes(" in inspect.getsource(screen_writes._apply)
    route = inspect.getsource(screen_writes.screen_writes)
    flag = route.index("screen_sdk_allowed(")
    assert flag < route.index("_is_direct(") < route.index("_read_body(") < route.index(
        "_second_check(") < route.index("_apply(") < route.index("_audit(")
    assert route.count("_tenant_session()") == 2
    assert "record_app_audit_in(db," in inspect.getsource(screen_writes._audit)
    for name in ("organization_id\"]", "X-User-Email", "json()"):
        assert name not in route


def test_the_identity_is_the_session_only() -> None:
    import inspect

    src = inspect.getsource(screen_writes)
    assert "user.email" in src and "user.organization_id" in src
    for bad in ("body.get(\"org", "body[\"org", "query_params", "headers.get(\"X-User"):
        assert bad not in src


class TestTheFixRound:
    """The fix round of R3-A2 (task 5549, 2026-12-08). Mutations, each one turns a case red:

    * F1. ``NO_LINES_TEXT``: drop ``cc.door.run``. ``test_a_record_with_lines_names_cc_door_run``.
    * F3. ``_row``: count ``len(batch.held)`` for ``writes``. The three refusal tests here.
    """

    def test_a_record_with_lines_names_cc_door_run(self, sw, monkeypatch):
        pid = _setup(sw)

        def _lines(verb, obj, body):
            return dict(body.get("data") or {}), [{"line": 1}]

        monkeypatch.setattr(invoke, "_split_lines", _lines)
        r = _post(sw, pid, {"ops": _updates(3)})
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert (detail["code"], detail["index"]) == ("no_lines", 0)
        assert "cc.door.run(" in detail["message"] and "card" in detail["message"]
        assert sw.calls == []
        row = sw.rows_in[0][1]["detail"]
        assert (row["reason"], row["action"], row["writes"], row["index"]) == (
            "no_lines", "change", 3, 0)

    def test_a_second_check_refusal_counts_every_op(self, sw):
        pid = _setup(sw)
        ops = [*_updates(3), {"action": "nope", "id": "x", "data": {}}, *_updates(1)]
        assert _post(sw, pid, {"ops": ops}).status_code == 403
        row = sw.rows_in[0][1]["detail"]
        assert (row["writes"], row["index"], row["action"]) == (5, 3, "nope")

    def test_a_store_refusal_counts_every_op(self, sw):
        pid = _setup(sw)
        sw.write_raises = objects_store.BatchError(3, objects_store.RecordNotFound("gone"))
        assert _post(sw, pid, {"ops": _updates(5)}).status_code == 404
        row = sw.rows_in[0][1]["detail"]
        assert (row["writes"], row["index"], row["action"]) == (5, 3, "change")

    def test_a_refusal_before_any_held_op_counts_the_body(self, sw):
        pid = _setup(sw)
        assert _post(sw, pid, {"ops": _updates(51)}).status_code == 422
        assert _post(sw, pid, {"ops": "x"}).status_code == 422
        assert [kw["detail"]["writes"] for kw in sw.rows_bound] == [51, 0]


def test_the_mock_of_the_kit_says_the_same_lines_text() -> None:
    """The mock of the outside kit refuses a lines field with the text of the door (fix round)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    mock = (root / "workbench/control_plane/src/lib/studio/outsideKit/mockDoor.ts").read_text(
        encoding="utf-8")
    assert f'"{screen_writes.NO_LINES_TEXT}"' in mock
