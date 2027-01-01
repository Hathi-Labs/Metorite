"""The action door of AI Studio, the hermetic half (STU-B2a, B2b-1, B2b-2b, B2c-1, B2c-2a and D4b).

Spec: ``project-docs/specs/ai_studio.md`` §3.2, and §14 B2a, B2b-1, B2b-2, B2c-1 and B2c-2a.
The door op of B2b-2b is in ``TestTheDoorOp`` at the end of this file. Code:
``gateway/routes/studio/invoke.py``. The R8 half, on a real Postgres, is
``test_studio_action_door_r8.py``. It proves the walls of the org, of the
member and of the package, and the audit row.

Here the real stores run on a fake session. The fake answers the four
statements that the door runs (``packages_store._GET_SQL``,
``objects_store._OBJECT_BY_NAME_SQL``, ``_FIELDS_SQL`` and
``_GET_RECORD_SQL``), and each one filters on the bound org, as RLS does. It
is patched at ``invoke._tenant_session``. The catalog read and the audit
writer are patched too. So is ``objects_store.query_records``, because its SQL
needs Postgres. The fake runs the real ``page_bounds`` and ``check_shape``, and
the R8 half runs the real store.

This file proves:

- the switch: a not-listed org gets 404 for each body, and opens no session;
- the order of the checks: the switch, the shape of the action, the
  package, the declaration, the class, then the executor;
- the org, the member and the package come from the session and the path,
  never from the body;
- each refusal code, and that a refused call reads no record;
- the get parses the body and reads with the package id;
- the list takes only the keys of the one input schema, refuses a bad page
  value before any read, and passes its input to the store with the package
  id of the path;
- each ``QueryError`` code maps to its answer, and the audit row holds the
  code and no value;
- the body read: it runs after the checks, with no session open, and it stops
  near the cap;
- a catalog that fails is 503, and an object that the package lacks is 404
  ``object_missing``;
- one audit row for each call that reaches a package, with no record data
  and each text capped;
- the object verb table holds the six verbs of the A2 grammar;
- the aggregate (D4b) takes only the keys of the C2b schema, refuses a bad key,
  a bad op and too many measures before any read of the object, passes its
  input to the one reader with the package of the path, and answers the one
  row of ``parseAggregate``.

**The mutations (R7).** The R8 suite holds the full list and each result.
These turn a test of this file red:

* M1. Drop the switch check. ``test_a_not_listed_org_gets_404_and_opens_no_session``.
* M3. ``_declared`` answers the first entry. ``test_an_undeclared_action_is_403_not_declared``.
* M4. Drop the class X refusal. ``test_a_class_x_row_is_403_class_x``.
* M5. Drop the class B and C refusal. ``test_each_write_verb_is_403_approval_required``.
* M6a. Take the org from the body. ``test_the_session_takes_no_org_from_the_request``.
* M7b. Take the package id from the body. ``test_a_get_reads_with_the_package_id``.
* M8. 403 for a package of another member. ``test_a_package_of_another_member_or_org_is_404``.
* M10. Parse the body before the switch.
  ``test_a_malformed_body_from_an_org_outside_the_switch_is_404``.
* M11. Drop the ``try`` around the catalog read.
  ``test_a_catalog_that_fails_is_503_and_audited``.
* L1 to L4, and L6 to L12 and L14, of B2b-1 turn a test of this file red. L5
  and L13 need the real store, so only the R8 suite sees them.
* F1 to F11 of the fix round each turn a test of this file red.
* A1 to A6 of D4b are in the docstring of ``TestTheAggregate``.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings, studio_query
from acb_common.app_manifests.base import CLASSES
from acb_common.studio_access import Viewer
from acb_common.studio_fields import FieldSpec
from acb_common.studio_manifest import (
    OBJECT_OP_CLASSES,
    OBJECT_OPS,
    RECORD_OPS,
    parse_uses,
    validate_manifest,
)
from acb_common.studio_query import QueryError, aggregate_input_schema, list_input_schema
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.routes.studio import actions, invoke
from gateway.studio import objects_store, packages_store

from tests.unit import _r8_lists as r8_lists

ORG = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
ANA = "ana@example.test"
BEN = "ben@example.test"
NOT_FOUND = {"detail": "Not found"}
WORKFLOW = str(uuid.uuid4())
GONE_WORKFLOW = str(uuid.uuid4())
NOW = datetime(2026, 11, 1, tzinfo=UTC)

MANIFEST: dict[str, Any] = {
    "studio": 1,
    "id": "visits",
    "name": "Visits",
    "purpose": "Track install visits.",
    "objects": [{"name": "visit", "fields": [
        {"key": "site", "type": "text"},
        {"key": "notes", "type": "text"},
    ]}],
    "actions": [
        {"id": "peek", "uses": "object:visit.get"},
        {"id": "find", "uses": "object:visit.list"},
        {"id": "tally", "uses": "object:visit.aggregate"},
        {"id": "add", "uses": "object:visit.create"},
        {"id": "change", "uses": "object:visit.update"},
        {"id": "remove", "uses": "object:visit.delete"},
        {"id": "flow", "uses": f"workflow:{WORKFLOW}"},
        {"id": "gone_flow", "uses": f"workflow:{GONE_WORKFLOW}"},
        {"id": "pages", "uses": "knowledge.list_pages"},
        {"id": "propose", "uses": "knowledge.propose"},
        {"id": "sync", "uses": "integration:zoho.push"},
        {"id": "forbidden", "uses": "knowledge.wipe"},
    ],
}

#: The catalog that the fake ``catalog_rows`` serves. ``knowledge.wipe`` is a
#: class X row that no real catalog holds, so the door's X check has a case.
CATALOG: list[dict[str, Any]] = [
    {"id": f"workflow:{WORKFLOW}", "class": "B", "source": "workflow"},
    {"id": "knowledge.list_pages", "class": "A", "source": "manifest"},
    {"id": "knowledge.propose", "class": "B", "source": "manifest"},
    {"id": "integration:zoho.push", "class": "C", "source": "integration"},
    {"id": "knowledge.wipe", "class": "X", "source": "manifest"},
]

RECORD_DATA = {"site": "Plant 4, Hosur", "notes": "Bring the nozzle kit"}


#: The reads of one check of the door for the owner: the package, then its
#: published version (STU-RUN-2).
_CHECK_SQL = [packages_store._GET_SQL, invoke._resolve.LIVE_SQL]


# ── The fake session ───────────────────────────────────────────────────────


class _Result:
    def __init__(self, rows: list[Any] | None = None) -> None:
        self._rows = list(rows or [])

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return list(self._rows)


class _FakeDB:
    """One session bound to *org*. It runs the four statements of the door,
    and each one filters on the bound org, as RLS does."""

    def __init__(self, world: Any, org: str | None) -> None:
        assert org, "a door session opened with no bound org"
        self.w = world
        self.org = org

    def begin_nested(self) -> Any:
        """A SAVEPOINT that logs its end (B2c-2a): a release, or a rollback
        when the block raises."""
        log = self.w.log

        @asynccontextmanager
        async def _savepoint() -> Any:
            log.append("savepoint")
            try:
                yield None
            except BaseException:
                log.append("rollback_savepoint")
                raise
            log.append("release_savepoint")

        return _savepoint()

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql, p, w = str(stmt), dict(params or {}), self.w
        w.statements.append((sql, p))
        if sql == packages_store._GET_SQL:
            pkg = w.packages.get(p["id"])
            if pkg and pkg["org"] == self.org and pkg["owner"] == p["m"]:
                return _Result([(pkg["id"], f"visits-{pkg['id'][:8]}", "Visits", "",
                                 pkg["owner"], "private", "draft",
                                 json.dumps(pkg["manifest"]), None, NOW, NOW,
                                 pkg.get("paused_at"), None)])
            return _Result()
        if sql == invoke._resolve.LIVE_SQL:
            # STU-RUN-2: the published version. A test package is live with its own
            # manifest, unless it names another one, or None for "not published".
            pkg = w.packages.get(p["app"])
            live = None if pkg is None or pkg["org"] != self.org else pkg.get(
                "live_manifest", pkg["manifest"])
            return _Result([] if live is None else [(1, NOW, json.dumps(live))])
        if sql == objects_store._OBJECT_BY_NAME_SQL:
            for o in w.objects:
                if (o["org"], o["package"], o["name"]) == (self.org, p["pid"], p["name"]):
                    # OPM-1a: the two object options close the row.
                    return _Result([(o["id"], o["package"], o["name"], None, ANA, NOW, NOW, [],
                                     None, o.get("append_only", False), o.get("writer"))])
            return _Result()
        if sql == objects_store._VIEW_SQL:
            # C8a: the rules, the grants (an open object) and the owner of the package.
            for o in w.objects:
                if (o["org"], o["package"], o["id"]) == (self.org, p["pid"], p["oid"]):
                    return _Result([([], None, w.packages[o["package"]]["owner"].lower(), o["name"],
                                     None)])
            return _Result()
        if sql == objects_store._FIELDS_SQL:
            return _Result([("site", "text", {}, False), ("notes", "text", {}, False)])
        if sql == objects_store._GET_RECORD_SQL:
            for r in w.records:
                o = next(x for x in w.objects if x["id"] == r["object"])
                if (o["org"], o["package"], r["object"], r["id"]) == (
                        self.org, p["pid"], p["oid"], p["rid"]):
                    return _Result([(r["id"], r["object"], json.dumps(r["data"]), ANA, ANA,
                                     NOW, NOW)])
            return _Result()
        raise AssertionError(f"an unexpected statement: {sql[:80]}")


def _package(w: Any, org: str = ORG, owner: str = ANA,
             manifest: dict[str, Any] | None = None) -> str:
    pid = str(uuid.uuid4())
    w.packages[pid] = {"id": pid, "org": org, "owner": owner,
                       "manifest": manifest or MANIFEST}
    return pid


def _object(w: Any, package: str, org: str = ORG, name: str = "visit") -> str:
    oid = str(uuid.uuid4())
    w.objects.append({"id": oid, "org": org, "package": package, "name": name})
    return oid


def _record(w: Any, obj: str, data: dict[str, Any] | None = None) -> str:
    rid = str(uuid.uuid4())
    w.records.append({"id": rid, "object": obj, "data": data or RECORD_DATA})
    return rid


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(org=None, packages={}, objects=[], records=[], statements=[],
                        log=[], session_args=[], audits=[], catalog=list(CATALOG),
                        catalog_fails=False, queries=[], query_raises=None,
                        store_says_none=False, viewers=[], vias=[], aggregates=[])

    @asynccontextmanager
    async def _session(*args: Any):
        w.session_args.append(args)
        w.log.append("open")
        try:
            yield _FakeDB(w, w.org)
        finally:
            w.log.append("close")

    async def _catalog_rows(**_k: Any) -> list[dict[str, Any]]:
        w.log.append("catalog")
        if w.catalog_fails:
            raise RuntimeError("the catalog session failed")
        return list(w.catalog)

    async def _audit(**kw: Any) -> None:
        w.log.append("audit")
        w.audits.append(kw)

    async def _query(db: Any, *, package_id: str, object_id: str, viewer: Any,
                     filter: Any = None, sort: Any = None, limit: Any = None,
                     offset: Any = None) -> Any:
        """The store's list on the fake session, under the real page bounds and
        the real shape check. It filters on the bound org, as RLS does. C8a:
        it keeps the viewer that the door passed."""
        w.viewers.append(viewer)
        w.queries.append({"package_id": package_id, "object_id": object_id, "filter": filter,
                          "sort": sort, "limit": limit, "offset": offset})
        start, size = studio_query.page_bounds(offset, limit)
        studio_query.check_shape(filter, sort)
        if w.query_raises is not None:
            raise w.query_raises
        held = [o for o in w.objects
                if (o["id"], o["package"], o["org"]) == (object_id, package_id, db.org)]
        if w.store_says_none or not held:
            return None
        rows = [objects_store.Record(r["id"], r["object"], r["data"], ANA, ANA, NOW, NOW)
                for r in w.records if r["object"] == object_id]
        return objects_store.RecordPage(tuple(rows[start:start + size]), len(rows), None,
                                        start, size, "")

    async def _aggregate(db: Any, *, package_id: str, object_id: str, viewer: Any,
                         filter: Any = None, group_by: Any = None, measures: Any = None) -> Any:
        """The store's aggregate on the fake session (D4b), under the real
        shape check. It filters on the bound org, as RLS does, and answers a
        count and a sum of money of the records of the object."""
        w.viewers.append(viewer)
        w.aggregates.append({"package_id": package_id, "object_id": object_id,
                             "filter": filter, "group_by": group_by, "measures": measures})
        studio_query.check_aggregate_shape(filter, group_by, measures)
        if w.query_raises is not None:
            raise w.query_raises
        held = [o for o in w.objects
                if (o["id"], o["package"], o["org"]) == (object_id, package_id, db.org)]
        if w.store_says_none or not held:
            return None
        n = sum(1 for r in w.records if r["object"] == object_id)
        site = FieldSpec(key="site", type="text")
        fee = FieldSpec(key="fee", type="money")
        ms = (studio_query.Measure("count"), studio_query.Measure("sum", fee),
              studio_query.Measure("average", site))
        return objects_store.AggregateResult(
            ms, (None, "INR", None),
            (objects_store.AggregateGroup("Plant 4", n, (n, 12550, Decimal("2.5"))),
             objects_store.AggregateGroup(None, 0, (0, 0, None))),
            objects_store.AggregateGroup(None, 3, (3, 7, Decimal("1E+2"))), 4,
            objects_store.AggregateGroup(None, n + 3, (n + 3, 12557, Decimal("0.1"))))

    monkeypatch.setattr(invoke, "_tenant_session", _session)
    monkeypatch.setattr(objects_store, "query_records", _query)
    monkeypatch.setattr(objects_store, "aggregate_records", _aggregate)
    monkeypatch.setattr(actions, "catalog_rows", _catalog_rows)
    monkeypatch.setattr(invoke, "record_app_audit_bound", _audit)
    _open(monkeypatch, "*")
    return w


def _open(monkeypatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", value)


def _client(world: Any, org: str | None = ORG, email: str = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        # The auth layer binds the session's org. The fake session reads it.
        world.org = org
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=org)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


def _call(c: TestClient, pid: str, action: str, body: Any = None) -> Any:
    if body is None:
        return c.post(f"/studio/apps/{pid}/actions/{action}")
    return c.post(f"/studio/apps/{pid}/actions/{action}", json=body)


def _raw(c: TestClient, pid: str, action: str, content: str | bytes) -> Any:
    return c.post(f"/studio/apps/{pid}/actions/{action}", content=content,
                  headers={"content-type": "application/json"})


def _setup(world: Any) -> tuple[str, str, str]:
    pid = _package(world)
    oid = _object(world, pid)
    return pid, oid, _record(world, oid)


def _code(r: Any) -> str:
    return r.json()["detail"]["code"]


def _record_reads(world: Any) -> list[dict[str, Any]]:
    return [p for sql, p in world.statements if sql == objects_store._GET_RECORD_SQL]


# ── The switch ─────────────────────────────────────────────────────────────


class TestTheSwitch:
    def test_a_not_listed_org_gets_404_and_opens_no_session(self, monkeypatch, world):
        pid, _, rid = _setup(world)
        _open(monkeypatch, OTHER)
        r = _call(_client(world), pid, "peek", {"id": rid})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.log == [] and world.statements == [] and world.audits == []

    @pytest.mark.parametrize("content", ["{not json", "[" * 20000, "\x00\xff", ""],
                             ids=["not_json", "deep", "bytes", "empty"])
    def test_a_malformed_body_from_an_org_outside_the_switch_is_404(
            self, monkeypatch, world, content):
        """FastAPI parses no body before the switch: the route takes the raw
        request. So a body that is not JSON gets 404, never 422."""
        pid, _, _ = _setup(world)
        _open(monkeypatch, OTHER)
        for action in ("peek", "add", "no_such_action"):
            r = _client(world).post(f"/studio/apps/{pid}/actions/{action}", content=content,
                                    headers={"content-type": "application/json"})
            assert (r.status_code, r.json()) == (404, NOT_FOUND), (action, r.text)
        assert world.log == [] and world.statements == [] and world.audits == []

    def test_empty_opens_no_org(self, monkeypatch, world):
        pid, _, rid = _setup(world)
        _open(monkeypatch, "")
        assert _call(_client(world), pid, "peek", {"id": rid}).status_code == 404

    def test_no_org_gets_404_even_with_star(self, world):
        pid, _, rid = _setup(world)
        r = _call(_client(world, org=None), pid, "peek", {"id": rid})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.log == []

    @pytest.mark.parametrize("listed", ["*", f"{OTHER}, {ORG.upper()}"], ids=["star", "two-orgs"])
    def test_a_listed_org_and_star_get_200(self, monkeypatch, world, listed):
        pid, _, rid = _setup(world)
        _open(monkeypatch, listed)
        assert _call(_client(world), pid, "peek", {"id": rid}).status_code == 200

    def test_the_route_joins_the_one_studio_router(self):
        paths = {(m, r.path) for r in actions.router.routes for m in r.methods}
        assert ("POST", "/studio/apps/{app_id}/actions/{action}") in paths
        assert invoke.router is actions.router


# ── The package ────────────────────────────────────────────────────────────


class TestThePackage:
    @pytest.mark.parametrize("org,email", [(ORG, BEN), (OTHER, ANA)],
                             ids=["same-org-other-member", "other-org"])
    def test_a_package_of_another_member_or_org_is_404(self, world, org, email):
        pid = _package(world, org=org, owner=email)
        rid = _record(world, _object(world, pid, org=org))
        for action in ("peek", "add", "remove", "flow", "no_such_action"):
            r = _call(_client(world), pid, action, {"id": rid})
            assert (r.status_code, r.json()) == (404, NOT_FOUND), action
        assert _record_reads(world) == [] and world.audits == []
        assert "catalog" not in world.log

    def test_an_id_that_names_nothing_is_404(self, world):
        r = _call(_client(world), str(uuid.uuid4()), "peek", {"id": str(uuid.uuid4())})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.audits == []

    def test_a_bad_app_id_is_422_and_opens_no_session(self, world):
        r = _call(_client(world), "not-a-uuid", "peek", {"id": str(uuid.uuid4())})
        assert r.status_code == 422
        assert world.log == []

    def test_the_session_takes_no_org_from_the_request(self, world):
        pid, _, rid = _setup(world)
        body = {"id": rid, "organization_id": OTHER, "owner_email": BEN, "member": BEN}
        r = _client(world).post(f"/studio/apps/{pid}/actions/peek", json=body,
                                params={"organization_id": OTHER, "owner_email": BEN})
        assert r.status_code == 200, r.text
        assert world.session_args == [(), ()]
        reads = [p for sql, p in world.statements if sql == packages_store._GET_SQL]
        assert reads == [{"m": ANA, "id": pid}] * 2
        assert world.audits[0]["user_email"] == ANA


# ── The declaration and the class ──────────────────────────────────────────


class TestTheChecks:
    @pytest.mark.parametrize("action", ["object:visit.get", "visit.get", "Peek", "9peek",
                                        "a" * 49, "a" * 20000],
                             ids=["uses", "dotted", "upper", "digit", "49", "20000"])
    def test_an_action_that_is_not_an_id_is_404_before_any_read(self, world, action):
        """An action that is not an A2 action id names nothing. It gets 404
        before the session opens, so no audit row holds it."""
        pid, _, rid = _setup(world)
        r = _call(_client(world), pid, action, {"id": rid})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.log == [] and world.audits == []

    def test_an_undeclared_action_is_403_not_declared(self, world):
        pid, _, rid = _setup(world)
        for action in ("peek_all", "peek2", "a" * 48):
            r = _call(_client(world), pid, action, {"id": rid})
            assert r.status_code == 403, action
            assert r.json()["detail"] == {"code": "not_declared",
                                          "message": invoke.REFUSALS["not_declared"]}
        assert _record_reads(world) == []
        assert "catalog" not in world.log

    @pytest.mark.parametrize("action,cls", [("add", "B"), ("change", "B"), ("remove", "C")])
    def test_each_write_verb_is_403_approval_required(self, world, action, cls):
        pid, _, rid = _setup(world)
        r = _call(_client(world), pid, action, {"id": rid, "site": "x"})
        assert (r.status_code, _code(r)) == (403, "approval_required")
        # Nothing runs: no object read, no record read, no catalog read.
        assert [sql for sql, _ in world.statements] == _CHECK_SQL
        assert "catalog" not in world.log
        assert world.audits[0]["detail"]["class"] == cls

    def test_a_list_is_class_a_and_it_runs(self, world):
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "find", {})
        assert r.status_code == 200, r.text
        assert world.audits[0]["detail"] == {
            "action": "find", "uses": "object:visit.list", "class": "A", "outcome": "ran"}

    @pytest.mark.parametrize("action,uses", [
        ("flow", f"workflow:{WORKFLOW}"),
        ("sync", "integration:zoho.push"),
        ("pages", "knowledge.list_pages"),
    ], ids=["workflow", "integration", "door_op"])
    def test_a_class_a_source_that_is_not_an_object_is_source_not_open(
            self, world, action, uses):
        """The list opens one verb of one source. A class A row of each other
        source still stops, and it reads no object."""
        pid, _, rid = _setup(world)
        world.catalog = [{"id": uses, "class": "A", "source": "x"}]
        r = _call(_client(world), pid, action, {"id": rid})
        assert (r.status_code, _code(r)) == (403, "source_not_open")
        assert r.json()["detail"]["message"] == invoke.REFUSALS["source_not_open"]
        assert [sql for sql, _ in world.statements] == _CHECK_SQL
        assert world.queries == []

    @pytest.mark.parametrize("action,code,cls", [
        ("flow", "approval_required", "B"),
        ("propose", "approval_required", "B"),
        ("sync", "approval_required", "C"),
        ("pages", "source_not_open", "A"),
        ("gone_flow", "not_in_catalog", None),
    ])
    def test_a_source_that_is_not_an_object_never_runs(self, world, action, code, cls):
        pid, _, rid = _setup(world)
        r = _call(_client(world), pid, action, {"id": rid})
        assert (r.status_code, _code(r)) == (403, code)
        assert [sql for sql, _ in world.statements] == _CHECK_SQL
        assert world.audits[0]["detail"]["class"] == cls

    def test_a_catalog_that_fails_is_503_and_audited(self, world):
        pid, _, rid = _setup(world)
        world.catalog_fails = True
        r = _call(_client(world), pid, "flow", {"id": rid})
        assert r.status_code == 503, r.text
        assert r.json()["detail"] == {"code": "catalog_unavailable",
                                      "message": invoke.CATALOG_DOWN}
        assert world.audits[0]["detail"] == {
            "action": "flow", "uses": f"workflow:{WORKFLOW}", "class": None,
            "outcome": "failed", "reason": "catalog_unavailable"}
        assert world.log == ["open", "close", "catalog", "audit"]

    def test_a_class_x_row_is_403_class_x(self, world):
        pid, _, rid = _setup(world)
        r = _call(_client(world), pid, "forbidden", {"id": rid})
        assert (r.status_code, _code(r)) == (403, "class_x")
        assert world.audits[0]["detail"]["class"] == "X"

    def test_the_catalog_read_runs_after_the_session_closes(self, world):
        pid, _, rid = _setup(world)
        _call(_client(world), pid, "flow", {"id": rid})
        assert world.log == ["open", "close", "catalog", "audit"]

    def test_the_order_is_package_then_declaration_then_class(self, world):
        """An undeclared action of a package of another member is 404, not
        403. A class B action of the caller's package is 403 before any body
        check, so a bad body does not change the answer."""
        theirs = _package(world, owner=BEN)
        assert _call(_client(world), theirs, "no_such_action").status_code == 404
        mine = _package(world)
        r = _call(_client(world), mine, "add", ["not", "an", "object"])
        assert (r.status_code, _code(r)) == (403, "approval_required")


# ── The one executor ───────────────────────────────────────────────────────


class TestTheGet:
    def test_a_get_answers_the_record_as_the_store_returns_it(self, world):
        pid, oid, rid = _setup(world)
        r = _call(_client(world), pid, "peek", {"id": rid})
        assert r.status_code == 200, r.text
        got = r.json()["record"]
        assert (got["id"], got["object_id"], got["data"]) == (rid, oid, RECORD_DATA)
        assert set(got) == {"id", "object_id", "data", "created_by", "updated_by",
                            "created_at", "updated_at"}

    def test_a_get_reads_with_the_package_id(self, world):
        pid, oid, rid = _setup(world)
        other = _package(world)
        _call(_client(world), pid, "peek", {"id": rid, "package_id": other})
        by_name = [p for sql, p in world.statements
                   if sql == objects_store._OBJECT_BY_NAME_SQL]
        assert by_name == [{"pid": pid, "name": "visit"}]
        assert _record_reads(world) == [{"oid": oid, "rid": rid, "pid": pid}]

    def test_a_record_of_another_package_is_404(self, world):
        mine = _package(world)
        _object(world, mine)
        other = _package(world)
        theirs = _record(world, _object(world, other))
        for body in ({"id": theirs}, {"id": theirs, "package_id": other}):
            r = _call(_client(world), mine, "peek", body)
            assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert [a["detail"]["outcome"] for a in world.audits] == ["not_found"] * 2
        assert all("reason" not in a["detail"] for a in world.audits)

    def test_an_object_that_the_registry_lacks_is_404_object_missing(self, world):
        """The caller owns the package, so the code leaks nothing."""
        pid = _package(world)
        r = _call(_client(world), pid, "peek", {"id": str(uuid.uuid4())})
        assert r.status_code == 404
        assert r.json()["detail"] == {"code": "object_missing", "message": invoke.NO_OBJECT}
        assert _record_reads(world) == []
        assert world.audits[0]["detail"] == {
            "action": "peek", "uses": "object:visit.get", "class": "A",
            "outcome": "not_found", "reason": "object_missing"}

    def test_a_record_that_names_nothing_is_404_not_found(self, world):
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "peek", {"id": str(uuid.uuid4())})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.audits[0]["detail"] == {
            "action": "peek", "uses": "object:visit.get", "class": "A",
            "outcome": "not_found"}

    @pytest.mark.parametrize("body", [None, {}, {"id": 7}, {"id": "not-a-uuid"},
                                      ["a", "list"], "text"])
    def test_a_bad_record_id_is_422(self, world, body):
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "peek", body)
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == invoke.BAD_RECORD_ID
        assert _record_reads(world) == []
        assert world.audits[0]["detail"] == {
            "action": "peek", "uses": "object:visit.get", "class": "A",
            "outcome": "refused", "reason": "bad_input"}

    @pytest.mark.parametrize("content", ["[" * 20000 + "]" * 20000, "{not json",
                                         "\x00\xff"], ids=["deep", "not_json", "bytes"])
    def test_a_body_that_does_not_parse_is_422_never_500(self, world, content):
        pid, _, _ = _setup(world)
        r = _client(world).post(f"/studio/apps/{pid}/actions/peek", content=content,
                                headers={"content-type": "application/json"})
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == invoke.BAD_RECORD_ID
        assert world.audits[0]["detail"]["reason"] == "bad_input"

    def test_a_write_action_never_parses_the_body(self, world):
        pid, _, _ = _setup(world)
        r = _client(world).post(f"/studio/apps/{pid}/actions/add", content="{not json",
                                headers={"content-type": "application/json"})
        assert (r.status_code, _code(r)) == (403, "approval_required")


# ── The list ───────────────────────────────────────────────────────────────


#: One input with each key of the schema.
LIST_BODY: dict[str, Any] = {
    "filter": [{"field": "site", "op": "contains", "value": "Plant"}],
    "sort": {"field": "site", "dir": "desc"},
    "limit": 5,
    "offset": 2,
}

#: The four keys, each None: what the store gets for an empty input.
NO_INPUT: dict[str, Any] = {"filter": None, "sort": None, "limit": None, "offset": None}


def _read_nothing(world: Any) -> None:
    """The door read the package, and no object and no record."""
    assert {sql for sql, _ in world.statements} == set(_CHECK_SQL)
    assert world.queries == []


class TestTheList:
    def test_a_list_answers_the_shape_of_a_record_page(self, world):
        pid, _, rid = _setup(world)
        c = _client(world)
        r = _call(c, pid, "find")
        assert r.status_code == 200, r.text
        got = r.json()
        assert set(got) == {f.name for f in dataclasses.fields(objects_store.RecordPage)}
        assert set(got) == {"records", "total", "total_at_least", "offset", "limit", "line"}
        assert (got["total"], got["total_at_least"], got["offset"], got["limit"], got["line"]) \
            == (1, None, 0, 25, "")
        # A record of a page is the record of a get, key for key.
        assert got["records"] == [_call(c, pid, "peek", {"id": rid}).json()["record"]]

    @pytest.mark.parametrize("content", ["", "{}"], ids=["empty", "object"])
    def test_an_empty_body_means_no_input(self, world, content):
        pid, oid, _ = _setup(world)
        r = _raw(_client(world), pid, "find", content)
        assert r.status_code == 200, r.text
        assert world.queries == [{"package_id": pid, "object_id": oid, **NO_INPUT}]

    def test_the_door_passes_the_owner_of_the_session_as_the_viewer(self, world):
        """C8a: the door reaches the store for the owner only, and it names the
        session's member as the viewer, with no role. So the owner reads as
        before, and no body names the viewer."""
        pid, _oid, rid = _setup(world)
        c = _client(world)
        assert _call(c, pid, "find", {**LIST_BODY, "viewer": "ben@x.test"}).status_code == 422
        assert _call(c, pid, "find", LIST_BODY).status_code == 200
        assert _call(c, pid, "peek", {"id": rid}).status_code == 200
        assert [(v.email, v.roles) for v in world.viewers] == [(ANA.lower(), frozenset())]
        views = [p for sql, p in world.statements if sql == objects_store._VIEW_SQL]
        assert len(views) == 1 and views[0]["pid"] == pid

    def test_a_list_passes_its_input_to_the_store_with_the_package_of_the_path(self, world):
        pid, oid, _ = _setup(world)
        r = _call(_client(world), pid, "find", LIST_BODY)
        assert r.status_code == 200, r.text
        assert world.queries == [{"package_id": pid, "object_id": oid, **LIST_BODY}]
        by_name = [p for sql, p in world.statements
                   if sql == objects_store._OBJECT_BY_NAME_SQL]
        assert by_name == [{"pid": pid, "name": "visit"}]

    @pytest.mark.parametrize("body,offset,limit", [
        ({"limit": 1000}, 0, 100),
        ({"limit": 0}, 0, 25),
        ({"limit": -3}, 0, 25),
        ({"offset": -5}, 0, 25),
    ], ids=["over", "zero", "negative", "offset"])
    def test_an_int_out_of_range_takes_the_bounds_and_the_page_says_so(
            self, world, body, offset, limit):
        """The door checks the type. ``paging.bounds`` is the one rule of the
        range, and the answer holds the values that it used."""
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "find", body)
        assert r.status_code == 200, r.text
        assert (r.json()["offset"], r.json()["limit"]) == (offset, limit)

    @pytest.mark.parametrize("key", ["package_id", "organization_id", "owner_email", "member",
                                     "id", "Filter", "page", ""])
    def test_a_key_outside_the_schema_is_422_and_reads_nothing(self, world, key):
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "find", {"limit": 1, key: "x"})
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == {"code": "query_value_invalid",
                                      "message": invoke.BAD_LIST_INPUT, "field": None}
        _read_nothing(world)
        assert world.audits[0]["detail"] == {
            "action": "find", "uses": "object:visit.list", "class": "A",
            "outcome": "refused", "reason": "query_value_invalid"}

    @pytest.mark.parametrize("content", [
        '{"limit": true}', '{"offset": false}', '{"limit": Infinity}', '{"offset": Infinity}',
        '{"offset": -Infinity}', '{"limit": NaN}', '{"limit": 1e400}', '{"limit": "7"}',
        '{"limit": 1.5}', '{"limit": null}', '{"offset": null}', '{"offset": [1]}',
    ])
    def test_a_limit_or_offset_that_is_not_an_int_is_422_and_reads_nothing(self, world, content):
        """``json.loads`` takes ``Infinity``, and ``paging.bounds`` raises
        ``OverflowError`` on it. So the check runs before the store."""
        pid, _, _ = _setup(world)
        r = _raw(_client(world), pid, "find", content)
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["message"] == invoke.BAD_LIST_INPUT
        _read_nothing(world)

    def test_a_number_too_long_to_parse_is_422_never_500(self, world):
        """``json.loads`` raises ``ValueError`` past 4,300 digits."""
        pid, _, _ = _setup(world)
        r = _raw(_client(world), pid, "find", '{"offset": ' + "9" * 5000 + "}")
        assert r.status_code == 422, r.text
        _read_nothing(world)

    @pytest.mark.parametrize("content", ["[]", '"text"', "7", "null", "{not json", "   ",
                                         "[" * 20000 + "]" * 20000, b'{"limit": \xff}'],
                             ids=["list", "text", "number", "null", "not_json", "blank",
                                  "deep", "bytes"])
    def test_a_body_that_is_not_a_json_object_is_422_never_500(self, world, content):
        pid, _, _ = _setup(world)
        r = _raw(_client(world), pid, "find", content)
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["message"] == invoke.BAD_LIST_INPUT
        _read_nothing(world)

    @pytest.mark.parametrize("code", [c for c in studio_query.QUERY_ERROR_CODES
                                      if c != studio_query.TIMEOUT])
    def test_each_refused_query_is_422_with_its_code(self, world, code):
        pid, _, _ = _setup(world)
        world.query_raises = QueryError(code, "One sentence.", "site")
        r = _call(_client(world), pid, "find", {})
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == {"code": code, "message": "One sentence.", "field": "site"}
        assert world.audits[0]["detail"] == {
            "action": "find", "uses": "object:visit.list", "class": "A",
            "outcome": "refused", "reason": code}

    def test_a_query_timeout_is_503_with_retry_after(self, world):
        pid, _, _ = _setup(world)
        world.query_raises = QueryError(studio_query.TIMEOUT, "Try again.")
        r = _call(_client(world), pid, "find", {})
        assert r.status_code == 503, r.text
        assert r.json()["detail"] == {"code": "query_timeout", "message": "Try again."}
        assert r.headers["retry-after"] == "2"
        assert world.audits[0]["detail"] == {
            "action": "find", "uses": "object:visit.list", "class": "A",
            "outcome": "failed", "reason": "query_timeout"}

    @pytest.mark.parametrize("body,code,field", [
        ({"offset": 10_001}, "query_too_big", None),
        ({"filter": "text"}, "query_value_invalid", None),
        ({"filter": [{"field": "site", "op": "matches"}]}, "query_op_not_allowed", "site"),
        ({"sort": {"field": "site", "dir": "up"}}, "query_value_invalid", "site"),
    ], ids=["offset", "filter", "op", "dir"])
    def test_a_refusal_of_the_real_grammar_reaches_the_answer(self, world, body, code, field):
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "find", body)
        assert r.status_code == 422, r.text
        detail = r.json()["detail"]
        assert (detail["code"], detail["field"]) == (code, field)

    def test_a_refusal_echoes_no_key_and_no_value_of_the_body(self, world):
        pid, _, _ = _setup(world)
        c = _client(world)
        r = _call(c, pid, "find", {"leaky_key": "leaky_value"})
        assert r.status_code == 422
        assert "leaky" not in r.text and "leaky" not in json.dumps(world.audits)
        world.query_raises = QueryError(studio_query.VALUE_INVALID, "One sentence.", "site")
        body = {"filter": [{"field": "site", "op": "eq", "value": "leaky_value"}]}
        assert _call(c, pid, "find", body).status_code == 422
        assert "leaky" not in json.dumps(world.audits)

    def test_an_object_that_the_registry_lacks_is_404_object_missing(self, world):
        pid = _package(world)
        r = _call(_client(world), pid, "find", {})
        assert r.status_code == 404
        assert r.json()["detail"] == {"code": "object_missing", "message": invoke.NO_OBJECT}
        assert world.queries == []
        assert world.audits[0]["detail"] == {
            "action": "find", "uses": "object:visit.list", "class": "A",
            "outcome": "not_found", "reason": "object_missing"}

    def test_none_from_the_store_is_404_object_missing(self, world):
        """The store reads the object again. A delete between the two reads,
        or an object of another package, gives None."""
        pid, _, _ = _setup(world)
        world.store_says_none = True
        r = _call(_client(world), pid, "find", {})
        assert r.status_code == 404
        assert r.json()["detail"] == {"code": "object_missing", "message": invoke.NO_OBJECT}
        assert world.audits[0]["detail"]["reason"] == "object_missing"

    def test_an_id_that_the_store_refuses_is_404_object_missing(self, world, monkeypatch):
        """The body names no id, so the store refused a stored value. The
        caller can change nothing, so the answer is not a 422."""
        pid, _, _ = _setup(world)
        logged: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(invoke, "_log", SimpleNamespace(
            warning=lambda event, **kw: logged.append((event, kw))))
        world.query_raises = objects_store.ObjectStoreError("object_id must be a UUID")
        r = _call(_client(world), pid, "find", {})
        assert r.status_code == 404
        assert r.json()["detail"]["code"] == "object_missing"
        # It cannot fire today, so a future fault shows in the log. No value.
        assert logged == [("studio.invoke.stored_value_refused", {"error": "ObjectStoreError"})]

    def test_the_session_takes_no_org_or_package_from_the_request(self, world):
        pid, oid, _ = _setup(world)
        other = _package(world)
        c = _client(world)
        query = {"organization_id": OTHER, "owner_email": BEN, "package_id": other}
        r = c.post(f"/studio/apps/{pid}/actions/find", json=query, params=query)
        assert r.status_code == 422, r.text
        r = c.post(f"/studio/apps/{pid}/actions/find", json={}, params=query)
        assert r.status_code == 200, r.text
        assert world.session_args == [()] * 4
        assert world.queries == [{"package_id": pid, "object_id": oid, **NO_INPUT}]
        assert {a["user_email"] for a in world.audits} == {ANA}

    def test_a_package_of_another_member_or_org_is_404_for_a_list(self, world):
        for org, email in ((ORG, BEN), (OTHER, ANA)):
            pid = _package(world, org=org, owner=email)
            _object(world, pid, org=org)
            r = _call(_client(world), pid, "find", {})
            assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.queries == [] and world.audits == []

    def test_the_row_of_a_list_holds_no_record_data(self, world):
        pid, _, _ = _setup(world)
        _call(_client(world), pid, "find", {})
        text = json.dumps(world.audits)
        for value in RECORD_DATA.values():
            assert value not in text

    def test_the_audit_of_a_list_runs_after_the_session_closes(self, world):
        pid, _, _ = _setup(world)
        world.query_raises = QueryError(studio_query.TIMEOUT, "Try again.")
        _call(_client(world), pid, "find", {})
        assert world.log == ["open", "close", "open", "close", "audit"]


# ── The aggregate (STU-D4b) ────────────────────────────────────────────────


#: One input with each key of the C2b schema.
AGG_BODY: dict[str, Any] = {
    "filter": [{"field": "site", "op": "contains", "value": "Plant"}],
    "group_by": {"field": "site"},
    "measures": [{"op": "count"}, {"op": "sum", "field": "fee"}],
}

#: The three keys, each None: what the store gets for an empty input.
NO_AGG_INPUT: dict[str, Any] = {"filter": None, "group_by": None, "measures": None}

_AGG_OUTCOME = {"action": "tally", "uses": "object:visit.aggregate", "class": "A"}


def _agg_read_nothing(world: Any) -> None:
    """The door read the package, and no object, no record and no aggregate."""
    assert {sql for sql, _ in world.statements} == set(_CHECK_SQL)
    assert world.aggregates == [] and world.queries == []


class TestTheAggregate:
    """``object:<name>.aggregate`` (D4b), one more class A read of the door.

    **The mutations (R7).** Each was run on 2026-11-11, and each turned the
    named tests red. The R8 suite lists A6 and F1.

    * A1. ``_aggregate_input``: accept any key. Nine cases of
      ``test_a_key_outside_the_schema_is_422_and_reads_nothing`` go red.
    * A2. ``_aggregate_input``: drop the shape check, so the store refuses
      after the object read. The cases of
      ``test_a_bad_op_or_too_many_measures_is_422_and_reads_nothing`` go red.
    * A3. ``OPEN_EXECUTORS``: drop the aggregate.
      ``test_an_aggregate_is_class_a_and_it_runs`` goes red.
    * A5. ``_wire``: send a ``Decimal`` as a float.
      ``test_an_aggregate_answers_the_one_row_of_parse_aggregate`` goes red.
    """

    def test_an_aggregate_is_class_a_and_it_runs(self, world):
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "tally", {})
        assert r.status_code == 200, r.text
        assert world.audits[0]["detail"] == {**_AGG_OUTCOME, "outcome": "ran"}

    def test_an_aggregate_answers_the_one_row_of_parse_aggregate(self, world):
        """The shape of ``aggregateModel.parseAggregate``. A measure names its
        field by the key, a money sum is an int of minor units with its
        currency, and a Decimal is exact text with no exponent."""
        pid, _, _ = _setup(world)
        got = _call(_client(world), pid, "tally", AGG_BODY).json()
        assert set(got) == {"measures", "currencies", "groups", "other", "folded", "total"}
        assert got["measures"] == [{"op": "count", "field": None},
                                   {"op": "sum", "field": "fee"},
                                   {"op": "average", "field": "site"}]
        assert got["currencies"] == [None, "INR", None]
        assert got["groups"] == [{"key": "Plant 4", "count": 1, "values": [1, 12550, "2.5"]},
                                 {"key": None, "count": 0, "values": [0, 0, None]}]
        assert got["other"] == {"key": None, "count": 3, "values": [3, 7, "100"]}
        assert got["folded"] == 4
        assert got["total"] == {"key": None, "count": 4, "values": [4, 12557, "0.1"]}

    @pytest.mark.parametrize("content", ["", "{}"], ids=["empty", "object"])
    def test_an_empty_body_means_one_count(self, world, content):
        pid, oid, _ = _setup(world)
        r = _raw(_client(world), pid, "tally", content)
        assert r.status_code == 200, r.text
        assert world.aggregates == [{"package_id": pid, "object_id": oid, **NO_AGG_INPUT}]

    def test_an_aggregate_passes_its_input_to_the_store_with_the_package_of_the_path(
            self, world):
        pid, oid, _ = _setup(world)
        other = _package(world)
        body = {**AGG_BODY}
        r = _client(world).post(f"/studio/apps/{pid}/actions/tally", json=body,
                                params={"package_id": other, "organization_id": OTHER})
        assert r.status_code == 200, r.text
        assert world.aggregates == [{"package_id": pid, "object_id": oid, **AGG_BODY}]
        by_name = [p for sql, p in world.statements if sql == objects_store._OBJECT_BY_NAME_SQL]
        assert by_name == [{"pid": pid, "name": "visit"}]
        assert world.queries == []

    @pytest.mark.parametrize("key", ["package_id", "organization_id", "owner_email", "sort",
                                     "limit", "offset", "id", "Measures", ""])
    def test_a_key_outside_the_schema_is_422_and_reads_nothing(self, world, key):
        """The list keys ``sort``, ``limit`` and ``offset`` are not keys of an
        aggregate, so they are refused too."""
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "tally", {"measures": [{"op": "count"}], key: "x"})
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == {"code": "query_value_invalid",
                                      "message": invoke.BAD_AGGREGATE_INPUT, "field": None}
        _agg_read_nothing(world)
        assert world.audits[0]["detail"] == {
            **_AGG_OUTCOME, "outcome": "refused", "reason": "query_value_invalid"}

    @pytest.mark.parametrize("body,code", [
        ({"measures": [{"op": "median", "field": "site"}]}, "query_op_not_allowed"),
        ({"measures": [{"op": "count"}] * 5}, "query_too_big"),
        ({"measures": []}, "query_value_invalid"),
        ({"measures": "count"}, "query_value_invalid"),
        ({"measures": [{"op": "count", "field": "site"}]}, "query_value_invalid"),
        ({"measures": [{"op": "sum"}]}, "query_value_invalid"),
        ({"measures": [{"op": "sum", "field": "fee", "x": 1}]}, "query_value_invalid"),
        ({"group_by": "site"}, "query_value_invalid"),
        ({"group_by": {"field": "site", "bucket": "year"}}, "query_value_invalid"),
        ({"group_by": {"field": "site", "by": "x"}}, "query_value_invalid"),
        ({"filter": [{"field": "site", "op": "matches"}]}, "query_op_not_allowed"),
        ({"filter": [{"field": "site", "op": "eq", "value": 1}] * 9}, "query_too_big"),
        ({"filter": "text"}, "query_value_invalid"),
    ], ids=["op", "five", "none", "text", "count_field", "sum_no_field", "measure_key",
            "group_text", "bucket", "group_key", "filter_op", "filters", "filter_text"])
    def test_a_bad_op_or_too_many_measures_is_422_and_reads_nothing(self, world, body, code):
        """The shape check of C2b runs in the door, before the object read. So
        the door reads no object, no record and no aggregate for these."""
        pid, _, _ = _setup(world)
        r = _call(_client(world), pid, "tally", body)
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["code"] == code
        _agg_read_nothing(world)
        assert world.audits[0]["detail"] == {**_AGG_OUTCOME, "outcome": "refused", "reason": code}

    @pytest.mark.parametrize("content", ["[]", '"text"', "7", "null", "{not json", "   ",
                                         "[" * 20000 + "]" * 20000, b'{"measures": \xff}',
                                         '{"measures": [{"op": "count"}], "x": Infinity}'],
                             ids=["list", "text", "number", "null", "not_json", "blank",
                                  "deep", "bytes", "infinity"])
    def test_a_body_that_is_not_a_json_object_is_422_never_500(self, world, content):
        pid, _, _ = _setup(world)
        r = _raw(_client(world), pid, "tally", content)
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["message"] == invoke.BAD_AGGREGATE_INPUT
        _agg_read_nothing(world)

    @pytest.mark.parametrize("code", [c for c in studio_query.QUERY_ERROR_CODES
                                      if c != studio_query.TIMEOUT])
    def test_each_refusal_of_the_store_is_422_with_its_code(self, world, code):
        pid, _, _ = _setup(world)
        world.query_raises = QueryError(code, "One sentence.", "fee")
        r = _call(_client(world), pid, "tally", {})
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == {"code": code, "message": "One sentence.", "field": "fee"}
        assert world.audits[0]["detail"] == {**_AGG_OUTCOME, "outcome": "refused", "reason": code}

    def test_a_timeout_is_503_with_retry_after(self, world):
        pid, _, _ = _setup(world)
        world.query_raises = QueryError(studio_query.TIMEOUT, "Try again.")
        r = _call(_client(world), pid, "tally", {})
        assert (r.status_code, r.headers["retry-after"]) == (503, "2")
        assert world.audits[0]["detail"] == {
            **_AGG_OUTCOME, "outcome": "failed", "reason": "query_timeout"}

    def test_an_object_that_the_package_lacks_is_404_object_missing(self, world):
        pid = _package(world)
        r = _call(_client(world), pid, "tally", {})
        assert r.status_code == 404
        assert r.json()["detail"] == {"code": "object_missing", "message": invoke.NO_OBJECT}
        assert world.aggregates == []
        assert world.audits[0]["detail"] == {
            **_AGG_OUTCOME, "outcome": "not_found", "reason": "object_missing"}

    def test_none_from_the_store_is_404_object_missing(self, world):
        pid, _, _ = _setup(world)
        world.store_says_none = True
        r = _call(_client(world), pid, "tally", {})
        assert (r.status_code, _code(r)) == (404, "object_missing")

    def test_a_package_of_another_member_or_org_is_404_for_an_aggregate(self, world):
        for org, email in ((ORG, BEN), (OTHER, ANA)):
            pid = _package(world, org=org, owner=email)
            _object(world, pid, org=org)
            r = _call(_client(world), pid, "tally", {})
            assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert world.aggregates == [] and world.audits == []

    def test_an_org_outside_the_switch_is_404_and_reads_no_byte(self, monkeypatch, world):
        pid, _, _ = _setup(world)
        _open(monkeypatch, OTHER)
        body = _Body(world, fails=True)
        assert _direct(world, pid, "tally", body) == (404, "Not found")
        assert body.reads == 0 and world.log == []

    def test_no_session_is_open_during_the_read_and_the_check_runs_twice(self, world):
        pid, _, _ = _setup(world)
        status, _ = _direct(world, pid, "tally", _Body(world))
        assert status == 200
        assert world.log == ["open", "close", "body", "open", "close", "audit"]
        reads = [sql for sql, _ in world.statements if sql == packages_store._GET_SQL]
        assert len(reads) == 2

    def test_a_body_past_the_cap_is_413_and_reads_nothing(self, world):
        pid, _, _ = _setup(world)
        body = _Body(world, b"x" * 65_536, repeat=4096)
        status, detail = _direct(world, pid, "tally", body)
        assert (status, detail["code"]) == (413, "body_too_large")
        _agg_read_nothing(world)

    def test_an_ask_marker_changes_nothing_for_a_read(self, world, monkeypatch):
        """A read never asks for a card. With the org flag on, ``ask=1`` still
        runs the aggregate, and no request opens."""
        monkeypatch.setattr(invoke.app_requests, "requests_allowed", lambda org: True)
        pid, _, _ = _setup(world)
        r = _client(world).post(f"/studio/apps/{pid}/actions/tally", json={},
                                params={"ask": "1"})
        assert r.status_code == 200, r.text
        assert world.audits[0]["detail"] == {**_AGG_OUTCOME, "outcome": "ran"}

    def test_the_row_of_an_aggregate_holds_no_input_and_no_data(self, world):
        pid, _, _ = _setup(world)
        _call(_client(world), pid, "tally", {"filter": [
            {"field": "site", "op": "eq", "value": "leaky_value"}], "leaky_key": 1})
        _call(_client(world), pid, "tally", AGG_BODY)
        text = json.dumps(world.audits)
        assert "leaky" not in text and "Plant" not in text
        for value in RECORD_DATA.values():
            assert value not in text


# ── The body read ──────────────────────────────────────────────────────────


class _Body:
    """A request that counts the bytes that the door reads. Each read logs, so
    a test sees what is open during it. A test client reads a whole body before
    the app runs, so these tests call the handler with this request."""

    def __init__(self, world: Any, chunk: bytes = b"{}", repeat: int = 1,
                 fails: bool = False) -> None:
        self.world, self.chunk, self.repeat, self.fails = world, chunk, repeat, fails
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x/actions/y")
        # The door reads the query of each call: the preview marker (G4).
        self.query_params: dict[str, str] = {}
        self.reads = 0
        self.sent = 0

    async def stream(self) -> Any:
        self.reads += 1
        self.world.log.append("body")
        if self.fails:
            raise OSError("the read of the body failed")
        for _ in range(self.repeat):
            self.sent += len(self.chunk)
            yield self.chunk

    async def body(self) -> bytes:
        raise AssertionError("request.body() has no cap, so the door must not call it")


def _direct(world: Any, pid: str, action: str, request: Any, org: str = ORG,
            email: str = ANA) -> tuple[int, Any]:
    """Call the handler with *request*. Answers the status and the answer, or
    the detail of a refusal."""
    world.org = org
    user = UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)

    async def go() -> tuple[int, Any]:
        try:
            return 200, await invoke.invoke_action(pid, action, request=request, user=user)
        except HTTPException as exc:
            return exc.status_code, exc.detail

    return asyncio.run(go())


class TestTheBodyRead:
    def test_the_cap_is_one_mib(self):
        assert invoke.MAX_BODY_BYTES == 1024 * 1024

    @pytest.mark.parametrize("action,uses", [("find", "object:visit.list"),
                                             ("peek", "object:visit.get")])
    def test_a_body_past_the_cap_is_413_and_the_read_stops_near_the_cap(
            self, world, action, uses):
        """A stream of 256 MiB. The door stops at the first chunk past the cap,
        so it reads the package, reads no object, and writes the audit row."""
        pid, _, _ = _setup(world)
        body = _Body(world, b"x" * 65_536, repeat=4096)
        status, detail = _direct(world, pid, action, body)
        assert (status, detail) == (413, {"code": "body_too_large",
                                          "message": invoke.BODY_OVER_CAP})
        assert invoke.MAX_BODY_BYTES < body.sent <= invoke.MAX_BODY_BYTES + len(body.chunk)
        assert body.sent < 2 * invoke.MAX_BODY_BYTES
        _read_nothing(world)
        assert world.audits[0]["detail"] == {
            "action": action, "uses": uses, "class": "A",
            "outcome": "refused", "reason": "body_too_large"}

    def test_a_body_at_the_cap_runs_and_one_byte_more_is_413(self, world):
        pid, _, _ = _setup(world)
        c = _client(world)
        at_cap = b"{}" + b" " * (invoke.MAX_BODY_BYTES - 2)
        assert _raw(c, pid, "find", at_cap).status_code == 200
        r = _raw(c, pid, "find", at_cap + b" ")
        assert (r.status_code, _code(r)) == (413, "body_too_large")

    def test_a_read_that_fails_with_the_switch_off_is_404_and_never_runs(
            self, monkeypatch, world):
        pid, _, _ = _setup(world)
        _open(monkeypatch, OTHER)
        body = _Body(world, fails=True)
        assert _direct(world, pid, "find", body) == (404, "Not found")
        assert body.reads == 0 and world.log == []

    @pytest.mark.parametrize("org,email", [(ORG, BEN), (OTHER, ANA)],
                             ids=["same-org-other-member", "other-org"])
    def test_a_non_owner_gets_404_for_no_byte_read(self, world, org, email):
        pid = _package(world, org=org, owner=email)
        _object(world, pid, org=org)
        body = _Body(world, fails=True)
        assert _direct(world, pid, "find", body) == (404, "Not found")
        assert body.reads == 0 and world.audits == []

    def test_a_bad_action_or_a_bad_app_id_reads_no_byte(self, world):
        pid, _, _ = _setup(world)
        body = _Body(world, fails=True)
        assert _direct(world, pid, "a" * 49, body) == (404, "Not found")
        with pytest.raises(HTTPException):
            asyncio.run(invoke.invoke_action("not-a-uuid", "find", request=body, user=UserContext(
                email=ANA, role=UserRole.EMPLOYEE, access=build_access(["feature:studio"]),
                organization_id=ORG)))
        assert body.reads == 0

    @pytest.mark.parametrize("action,code", [
        ("add", "approval_required"), ("change", "approval_required"),
        ("remove", "approval_required"), ("flow", "approval_required"),
        ("pages", "source_not_open"), ("no_such_action", "not_declared"),
    ])
    def test_a_refused_action_reads_no_byte(self, world, action, code):
        pid, _, _ = _setup(world)
        body = _Body(world, fails=True)
        status, detail = _direct(world, pid, action, body)
        assert (status, detail["code"]) == (403, code)
        assert body.reads == 0

    @pytest.mark.parametrize("action", ["find", "peek"])
    def test_no_session_is_open_during_the_read(self, world, action):
        """A wait on a slow client must not hold a pool connection."""
        pid, _, rid = _setup(world)
        body = _Body(world, json.dumps({"id": rid} if action == "peek" else {}).encode())
        status, _ = _direct(world, pid, action, body)
        assert status == 200
        assert world.log == ["open", "close", "body", "open", "close", "audit"]
        assert body.reads == 1
        # The check runs again after the read, in the session of the executor.
        reads = [sql for sql, _ in world.statements if sql == packages_store._GET_SQL]
        assert len(reads) == 2

    def test_a_raw_fault_writes_no_audit_row(self, world):
        """The door serves or refuses each other call. A raw fault is neither,
        and the session is not safe to write on."""
        pid, _, _ = _setup(world)
        world.query_raises = RuntimeError("the statement failed")
        with pytest.raises(RuntimeError):
            _direct(world, pid, "find", _Body(world))
        assert world.audits == []


# ── The audit ──────────────────────────────────────────────────────────────


class TestTheAudit:
    def test_each_call_that_reaches_a_package_writes_one_row(self, world):
        pid, _, rid = _setup(world)
        c = _client(world)
        for action in ("peek", "add", "flow", "nope"):
            _call(c, pid, action, {"id": rid})
        assert [a["detail"]["action"] for a in world.audits] == ["peek", "add", "flow", "nope"]
        assert all(a["app_id"] == pid and a["kind"] == "action" for a in world.audits)
        details = [a["detail"] for a in world.audits]
        assert details[0] == {"action": "peek", "uses": "object:visit.get", "class": "A",
                              "outcome": "ran"}
        assert details[1] == {"action": "add", "uses": "object:visit.create", "class": "B",
                              "outcome": "refused", "reason": "approval_required"}
        assert details[3] == {"action": "nope", "uses": None, "class": None,
                              "outcome": "refused", "reason": "not_declared"}

    def test_the_row_holds_no_record_data(self, world):
        pid, _, rid = _setup(world)
        _call(_client(world), pid, "peek", {"id": rid})
        text = json.dumps(world.audits)
        for value in RECORD_DATA.values():
            assert value not in text

    def test_each_audit_text_is_capped(self):
        long = "a" * 20000
        out = invoke._Outcome(action=long, uses=long, cls=long, refusal="not_declared")
        detail = invoke._audit_detail(out)
        for key in ("action", "uses", "class"):
            assert len(detail[key]) == invoke.MAX_AUDIT_TEXT, key
        assert len(json.dumps(detail)) < 1000

    def test_the_audit_runs_after_the_session_closes(self, world):
        pid, _, rid = _setup(world)
        _call(_client(world), pid, "peek", {"id": rid})
        assert world.log == ["open", "close", "open", "close", "audit"]


# ── The tables ─────────────────────────────────────────────────────────────


class TestTheTables:
    def test_the_object_verb_table_holds_the_six_verbs_of_the_grammar(self):
        """The class table and the A2 ``uses`` grammar list the same verbs, in
        the same order. A verb in one and not the other fails here. The
        aggregate (D4b) is the sixth, after the five record verbs, the tree
        (D18-2a) the seventh, the history (C4a-2) the eighth, the render
        (D13c) the ninth and the runs (D22c-1) the tenth. The name of the test stays."""
        assert tuple(OBJECT_OP_CLASSES) == OBJECT_OPS
        assert (*RECORD_OPS, "aggregate", "tree", "history", "render", "runs") == OBJECT_OPS
        assert len(RECORD_OPS) == 5
        for verb in OBJECT_OPS:
            ref = parse_uses(f"object:visit.{verb}")
            assert ref is not None and (ref.source, ref.object, ref.op) == (
                "object", "visit", verb)
        for not_a_verb in ("count", "patch", "remove", "read"):
            assert parse_uses(f"object:visit.{not_a_verb}") is None

    def test_each_object_class_is_a_d136_class_and_none_is_x(self):
        assert set(OBJECT_OP_CLASSES.values()) <= set(CLASSES) - {"X"}
        assert OBJECT_OP_CLASSES == {"list": "A", "get": "A", "create": "B",
                                     "update": "B", "delete": "C", "aggregate": "A",
                                     "tree": "A", "history": "A", "render": "B",
                                     "runs": "A"}

    def test_parse_uses_names_the_source_of_each_form(self):
        assert parse_uses(f"workflow:{WORKFLOW}").source == "workflow"
        assert parse_uses("integration:zoho.push").source == "integration"
        assert parse_uses("knowledge.list_pages").source == "manifest"
        for bad in ("", "object:visit.get\n", "workflow:not-a-uuid", None, 7):
            assert parse_uses(bad) is None

    def test_the_door_opens_the_object_get_list_aggregate_and_the_door_op(self):
        """B2b-2b adds the door op: each class A ``<app>.<op>`` action, while
        ``STUDIO_DOOR_OPS_ORGS`` holds the org."""
        assert invoke.DOOR_OP == ("manifest", None)
        assert set(invoke.OPEN_EXECUTORS) == {("object", "get"), ("object", "list"),
                                              ("object", "aggregate"), ("object", "tree"),
                                              ("object", "history"), ("object", "runs"),
                                              ("app_export", "list"), ("app_export", "get"),
                                              invoke.DOOR_OP}
        # Each open object read has one executor, and no other verb has one.
        assert set(invoke._READS) == {str(op) for src, op in invoke.OPEN_EXECUTORS
                                      if src == "object"}

    def test_the_accepted_keys_are_the_properties_of_the_input_schema(self):
        assert set(list_input_schema()["properties"]) == invoke.LIST_INPUT_KEYS
        assert {"filter", "sort", "limit", "offset"} == invoke.LIST_INPUT_KEYS
        assert set(aggregate_input_schema()["properties"]) == invoke.AGGREGATE_INPUT_KEYS
        assert {"filter", "group_by", "measures"} == invoke.AGGREGATE_INPUT_KEYS

    def test_the_refusal_text_names_each_open_verb(self):
        text = invoke.REFUSALS["source_not_open"]
        for source, verb in invoke.OPEN_EXECUTORS:
            if (source, verb) == invoke.DOOR_OP:
                # B2b-2b: the door op has no verb of its own.
                assert "a read of another app" in text
            else:
                assert str(verb) in text

    def test_the_refusal_text_names_each_direct_verb(self):
        """B2c-1 fix round 1: the door runs the direct writes too, so a text
        that names only get and list is false."""
        text = invoke.REFUSALS["source_not_open"]
        for _, verb in invoke.DIRECT_EXECUTORS:
            assert str(verb) in text
        assert "only the get and list" not in text

    def test_one_check_runs_twice(self):
        """One check before the body read and the same check after it. A
        second read of a package in this module is a second copy of the rule.
        B2c-2d adds two calls: the plan of a parked write
        (``plan_workflow_write``) and the write of a workflow node
        (``run_workflow_write``) each run the same check once. I11a adds one:
        ``_run_live`` runs the same second check after the body read of a
        live preview read. D13c adds two: ``_render_steps`` runs the same check
        in session A, after the body read, and in session B, after the render.
        BRAIN-8c adds one: ``_check_core_write`` is the second check of the ask
        and of the spend of a core write.
        BRAIN-3 adds three: ``_run_render_ask`` once, and
        ``_render_spend_steps`` in its session A and in its session B."""
        from pathlib import Path

        src = Path(invoke.__file__).read_text(encoding="utf-8")
        assert src.count("packages_store.get_package(") == 1
        # CONN-1: the second check of a connection read is the twelfth.
        assert src.count("await _check(") == 12
        assert src.count("_declared(package") == 1

    def test_each_refusal_is_one_short_sentence(self):
        # J2a adds read_only, the write of a viewer. B2b-2b adds outside_agent.
        assert set(invoke.REFUSALS) == {"not_declared", "class_x", "not_in_catalog",
                                        "approval_required", "source_not_open",
                                        "no_person_present", "read_only", "outside_agent",
                                        "connection_not_open"}
        messages = {**invoke.REFUSALS, "catalog_unavailable": invoke.CATALOG_DOWN,
                    "object_missing": invoke.NO_OBJECT, "bad_input": invoke.BAD_RECORD_ID,
                    "bad_list": invoke.BAD_LIST_INPUT, "body_too_large": invoke.BODY_OVER_CAP,
                    "bad_aggregate": invoke.BAD_AGGREGATE_INPUT,
                    "bad_history": invoke.BAD_HISTORY_INPUT,
                    "bad_runs": invoke.BAD_RUNS_INPUT,
                    "request_refused": invoke.ASK_AGAIN,
                    "approval_ask": invoke.APPROVAL_ASK,
                    "read_busy": invoke.READ_BUSY_MESSAGE,
                    "bad_args": invoke.BAD_ARGS_TEXT, "app_unavailable": invoke.APP_DOWN,
                    "repeated_headers": invoke.REPEATED_HEADERS}
        # B2c-2a: each refused spend has its own code and one sentence.
        messages.update({code: text for _, code, text in invoke.SPEND_REFUSALS.values()})
        for code, message in messages.items():
            assert re.fullmatch(r"[a-z_]+", code)
            assert message.endswith(".") and message.count(". ") == 0, code
            assert len(message.split()) <= 25, code

    def test_a_missing_object_names_publish_as_the_next_step(self):
        """After A5, a member makes an object row only by a publish of the
        package. No route defines an object by hand."""
        assert invoke.NO_OBJECT.endswith("so publish the package."), invoke.NO_OBJECT
        assert "define" not in invoke.NO_OBJECT

    def test_the_test_manifest_is_valid(self):
        assert validate_manifest(MANIFEST) == []

    def test_the_r8_suite_is_named_in_the_ci_skip_guard(self):
        """A fence that never runs is no fence. The `--must-run` list names the
        pytest ARGUMENT, so a mention in a comment does not count."""

        must_run = r8_lists.must_run()
        assert "tests/unit/test_studio_action_door_r8.py" in must_run


# ── The direct writes (STU-B2c-1) ──────────────────────────────────────────

import time  # noqa: E402

from acb_auth import AgentScope, direct_proof  # noqa: E402
from acb_common.studio_fields import FieldError, RecordError  # noqa: E402
from acb_common.studio_rules import (  # noqa: E402
    COMPUTED_FIELD,
    ConstraintViolation,
    FormulaError,
    MoveViolation,
    RuleViolation,
)

DIRECT_KEY = "d" * 40


@pytest.fixture
def dw(world, monkeypatch):
    """The world, with a usable direct key, and a fake ``apply_writes`` and
    audit writer that log into ``world.log`` in the order they run."""
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    world.writes, world.audits_in, world.write_raises = [], [], None
    world.audit_in_raises, world.write_gate = None, None

    async def _apply(db, actor, *, package_id, writes, viewer, via=None):
        world.viewers.append(viewer)
        world.vias.append(via)
        world.log.append("write")
        world.writes.append((db, actor, package_id, list(writes)))
        if world.write_gate is not None:
            await world.write_gate.wait()
        if world.write_raises is not None:
            raise world.write_raises
        step = writes[0]
        if step.op == "delete":
            return [True]
        return [objects_store.Record(str(step.record_id or uuid.uuid4()), step.object_id,
                                     dict(step.data or {}), actor, actor, NOW, NOW)]

    async def _audit_in(db, **kw):
        world.log.append("audit_in")
        world.audits_in.append((db, kw))
        if world.audit_in_raises is not None:
            raise world.audit_in_raises

    monkeypatch.setattr(objects_store, "apply_writes", _apply)
    monkeypatch.setattr(invoke, "record_app_audit_in", _audit_in)
    invoke._IN_FLIGHT.clear()
    yield world
    invoke._IN_FLIGHT.clear()


def _proof(pid: str, action: str, email: str = ANA, *, method: str = "POST",
           path: str | None = None, now: float | None = None, key: str = DIRECT_KEY) -> dict:
    where = path or f"/studio/apps/{pid}/actions/{action}"
    return {direct_proof.HEADER: direct_proof.sign(key, email, method, where, now=now)}


def _post(c: TestClient, pid: str, action: str, body: Any, headers: dict | None = None) -> Any:
    return c.post(f"/studio/apps/{pid}/actions/{action}", json=body, headers=headers or {})


def _signed_post(dw: Any, pid: str, action: str, body: Any, **over: Any) -> Any:
    return _post(_client(dw), pid, action, body, _proof(pid, action, **over))


BODIES = {
    "add": {"data": {"site": "Plant 9"}},
    "change": {"id": str(uuid.uuid4()), "data": {"notes": "Moved"}},
    "remove": {"id": str(uuid.uuid4())},
}


def _client_as(world: Any, user: UserContext, **kw: Any) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        world.org = ORG
        return user

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app, **kw)


class TestTheDirectWrites:
    @pytest.mark.parametrize("action", ["add", "change", "remove"])
    def test_a_direct_write_runs_and_audits_in_the_same_session(self, dw, action):
        pid, _, _ = _setup(dw)
        r = _signed_post(dw, pid, action, BODIES[action])
        assert r.status_code == 200, r.text
        assert dw.log == ["open", "close", "open", "write", "audit_in", "close"]
        (wdb, actor, package_id, writes), (adb, kw) = dw.writes[0], dw.audits_in[0]
        assert wdb is adb
        assert (actor, package_id, len(writes)) == (ANA, pid, 1)
        assert kw["detail"]["outcome"] == "ran" and kw["kind"] == "action"
        assert dw.audits == []  # the best-effort writer never ran
        assert "Plant 9" not in json.dumps(kw["detail"])
        # C8a: the viewer of the write is the session's member, the owner, with no role.
        assert [(v.email, v.roles) for v in dw.viewers] == [(ANA.lower(), frozenset())]

    def test_the_audit_row_names_the_record_of_each_direct_write(self, dw):
        """Fix round 1: the new id for a create, and the id of the body for
        an update and a delete."""
        pid, _, _ = _setup(dw)
        made = _signed_post(dw, pid, "add", BODIES["add"])
        _signed_post(dw, pid, "change", BODIES["change"])
        _signed_post(dw, pid, "remove", BODIES["remove"])
        ids = [kw["detail"].get("record_id") for _, kw in dw.audits_in]
        assert ids == [made.json()["record"]["id"], BODIES["change"]["id"],
                       BODIES["remove"]["id"]]

    def test_a_refused_update_names_its_record_and_an_id_that_is_no_uuid_is_not_echoed(
            self, dw):
        pid, _, _ = _setup(dw)
        dw.write_raises = _batch(FieldError("notes", "Field `notes` is too long."))
        _signed_post(dw, pid, "change", BODIES["change"])
        _signed_post(dw, pid, "add", BODIES["add"])
        dw.write_raises = objects_store.ObjectStoreError("record_id must be a UUID")
        _signed_post(dw, pid, "remove", {"id": "not-a-uuid <b>"})
        details = [kw["detail"] for _, kw in dw.audits_in]
        assert [d["outcome"] for d in details] == ["refused"] * 3
        assert details[0]["record_id"] == BODIES["change"]["id"]
        assert "record_id" not in details[1]  # a refused create has no id
        assert "record_id" not in details[2] and "<b>" not in json.dumps(details[2])

    def test_the_direct_write_and_its_audit_share_one_session(self, dw):
        pid, _, _ = _setup(dw)
        _signed_post(dw, pid, "add", BODIES["add"])
        assert dw.log.count("open") == 2  # the first check and the write session

    def test_create_update_and_delete_send_one_write_each(self, dw):
        pid, oid, _ = _setup(dw)
        rid = BODIES["change"]["id"]
        r1 = _signed_post(dw, pid, "add", BODIES["add"])
        r2 = _signed_post(dw, pid, "change", BODIES["change"])
        r3 = _signed_post(dw, pid, "remove", BODIES["remove"])
        assert [x.status_code for x in (r1, r2, r3)] == [200, 200, 200]
        ops = [w[3][0] for w in dw.writes]
        assert [(o.op, o.object_id) for o in ops] == [("create", oid), ("update", oid),
                                                      ("delete", oid)]
        assert ops[1].record_id == rid and ops[1].data == {"notes": "Moved"}
        assert r1.json()["record"]["data"] == {"site": "Plant 9"}
        assert r3.json() == {"deleted": True, "id": BODIES["remove"]["id"]}

    @pytest.mark.parametrize("action", ["add", "change", "remove"])
    @pytest.mark.parametrize("case", ["none", "bad", "old", "email", "path", "method"])
    def test_a_missing_or_wrong_proof_is_403_and_writes_nothing(self, dw, action, case):
        pid, _, _ = _setup(dw)
        headers = {
            "none": {},
            "bad": {direct_proof.HEADER: "v1.1790000000." + "a" * 64},
            "old": _proof(pid, action, now=time.time() - 120),
            "email": _proof(pid, action, email=BEN),
            "path": _proof(pid, action, path=f"/studio/apps/{pid}/actions/other"),
            "method": _proof(pid, action, method="GET"),
        }[case]
        r = _post(_client(dw), pid, action, BODIES[action], headers)
        assert (r.status_code, _code(r)) == (403, "approval_required")
        assert dw.writes == [] and dw.audits_in == []
        assert [a["detail"]["reason"] for a in dw.audits] == ["approval_required"]

    def test_a_proof_for_a_future_time_is_403(self, dw):
        pid, _, _ = _setup(dw)
        r = _signed_post(dw, pid, "add", BODIES["add"], now=time.time() + 60)
        assert (r.status_code, _code(r)) == (403, "approval_required")
        assert dw.writes == []

    def test_a_valid_proof_with_an_agent_scope_is_403(self, dw):
        pid, _, _ = _setup(dw)
        user = UserContext(email=ANA, role=UserRole.EMPLOYEE, organization_id=ORG,
                           access=build_access(["feature:studio"]),
                           agent=AgentScope(connection_id="c1"))
        r = _post(_client_as(dw, user), pid, "add", BODIES["add"], _proof(pid, "add"))
        assert (r.status_code, _code(r)) == (403, "approval_required")
        assert dw.writes == []

    @pytest.mark.parametrize("email,role", [
        ("system:internal", UserRole.EMPLOYEE), ("ana@example.test", UserRole.AGENT),
        ("no-at-sign", UserRole.EMPLOYEE)])
    def test_a_system_or_agent_user_with_a_valid_proof_is_403(self, dw, email, role):
        pid = _package(dw, owner=email)  # the package is theirs, so only the proof rule stops them
        _object(dw, pid)
        user = UserContext(email=email, role=role, organization_id=ORG,
                           access=build_access(["feature:studio"]))
        r = _post(_client_as(dw, user), pid, "add", BODIES["add"],
                  _proof(pid, "add", email=email))
        assert (r.status_code, _code(r)) == (403, "approval_required")
        assert dw.writes == []

    def test_an_unset_key_means_no_write_is_direct(self, dw, monkeypatch):
        pid, _, _ = _setup(dw)
        headers = _proof(pid, "add")
        for value in ("", "short", get_settings().gateway_internal_token):
            monkeypatch.setattr(get_settings(), "studio_direct_key", value)
            r = _post(_client(dw), pid, "add", BODIES["add"], headers)
            assert (r.status_code, _code(r)) == (403, "approval_required")
        assert dw.writes == []

    def test_another_member_and_org_b_get_404(self, dw):
        pid, _, _ = _setup(dw)
        r = _post(_client(dw, email=BEN), pid, "add", BODIES["add"],
                  _proof(pid, "add", email=BEN))
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        r = _post(_client(dw, org=OTHER), pid, "add", BODIES["add"], _proof(pid, "add"))
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert dw.writes == [] and dw.audits_in == []

    def test_the_switch_off_is_404_and_writes_nothing(self, dw, monkeypatch):
        pid, _, _ = _setup(dw)
        _open(monkeypatch, "")
        r = _signed_post(dw, pid, "add", BODIES["add"])
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert dw.writes == []

    def test_a_get_with_the_read_marker_still_reads(self, dw):
        """STU-D2b fix round 1: `{id, read: true}` is the body of the real door. The get ignores the key."""
        pid, _, rid = _setup(dw)
        r = _call(_client(dw), pid, "peek", {"id": rid, "read": True})
        assert r.status_code == 200 and r.json()["record"]["id"] == rid

    def test_a_get_and_a_list_stay_open_without_a_proof(self, dw):
        pid, _, rid = _setup(dw)
        c = _client(dw)
        assert _call(c, pid, "peek", {"id": rid}).status_code == 200
        assert _call(c, pid, "find").status_code == 200

    @pytest.mark.parametrize("action,body", [
        ("add", {}), ("add", {"data": {}, "id": "x"}), ("add", {"data": []}),
        ("add", {"data": {}, "organization_id": ORG}), ("add", {"id": str(uuid.uuid4())}),
        ("change", {"data": {}}), ("change", {"id": str(uuid.uuid4())}),
        ("change", {"id": 7, "data": {}}),
        ("change", {"id": str(uuid.uuid4()), "data": {}, "package_id": "x"}),
        ("remove", {}), ("remove", {"id": str(uuid.uuid4()), "data": {}}),
        ("remove", {"id": ["x"]}),
        # STU-D2b fix round 1: the read marker of a `.get` body. A delete, an update and a
        # create refuse a body that carries it, so a read id re-pointed at a write acts on nothing.
        ("remove", {"id": str(uuid.uuid4()), "read": True}),
        ("change", {"id": str(uuid.uuid4()), "data": {}, "read": True}),
        ("add", {"data": {}, "read": True}),
    ])
    def test_a_body_with_other_keys_is_422_and_writes_nothing(self, dw, action, body):
        pid, _, _ = _setup(dw)
        r = _signed_post(dw, pid, action, body)
        assert r.status_code == 422
        assert r.json()["detail"] == {"code": "bad_input", "message": invoke.BAD_WRITE_INPUT,
                                      "rule": None, "fieldErrors": []}
        assert dw.writes == []
        assert dw.audits_in[0][1]["detail"]["reason"] == "bad_input"

    def test_a_body_that_is_not_json_is_422(self, dw):
        pid, _, _ = _setup(dw)
        r = _client(dw).post(f"/studio/apps/{pid}/actions/add", content="[1",
                             headers={**_proof(pid, "add"), "content-type": "application/json"})
        assert r.status_code == 422 and dw.writes == []

    def test_an_object_that_the_package_lacks_is_object_missing(self, dw):
        pid = _package(dw)
        r = _signed_post(dw, pid, "add", BODIES["add"])
        assert (r.status_code, _code(r)) == (404, "object_missing")
        assert dw.writes == []

    def test_a_body_past_the_cap_is_413_and_writes_nothing(self, dw):
        pid, _, _ = _setup(dw)
        big = {"data": {"notes": "x" * invoke.MAX_BODY_BYTES}}
        r = _signed_post(dw, pid, "add", big)
        assert (r.status_code, _code(r)) == (413, "body_too_large")
        assert dw.writes == []


def _batch(cause: Exception) -> objects_store.BatchError:
    return objects_store.BatchError(0, cause)


_CAUSES: list[tuple[Exception, int, str]] = [
    (FieldError("site", "Field `site` is too long."), 422, "field_invalid"),
    (ConstraintViolation("range", "visit", "Rule `range`: out of range."), 422, "rule_refused"),
    (MoveViolation("flow", "visit", "a", "b", "Rule `flow`: no such move."), 422, "rule_refused"),
    (FormulaError("sum", "visit", "div_zero", "Rule `sum` failed."), 422, "rule_refused"),
    (FormulaError("sum", "visit", COMPUTED_FIELD, "Field `total` is computed.", field="total"),
     422, COMPUTED_FIELD),
    (RuleViolation("any", "Rule `any` refused."), 422, "rule_refused"),
    (RecordError("The record is too large."), 422, "record_invalid"),
    (objects_store.BudgetExceeded("too many"), 422, "record_invalid"),
    (objects_store.ObjectStoreError("a bad id"), 422, "record_invalid"),
]


class TestTheDirectRefusals:
    @pytest.mark.parametrize("cause,status,code", _CAUSES,
                             ids=[f"{c[2]}-{i}" for i, c in enumerate(_CAUSES)])
    def test_each_refusal_maps_to_the_422_shape(self, dw, cause, status, code):
        pid, _, _ = _setup(dw)
        dw.write_raises = _batch(cause)
        r = _signed_post(dw, pid, "add", BODIES["add"])
        assert r.status_code == status
        detail = r.json()["detail"]
        assert set(detail) == {"code", "message", "rule", "fieldErrors"}
        assert detail["code"] == code and isinstance(detail["message"], str)
        if isinstance(cause, RuleViolation):
            assert detail["rule"] == cause.rule
        if isinstance(cause, FieldError):
            assert detail["fieldErrors"] == [{"field": "site", "message": cause.message}]
        if code == COMPUTED_FIELD:
            assert detail["fieldErrors"][0]["field"] == "total"
        # The session leaves cleanly, and the audit row is written first.
        assert dw.log[-3:] == ["write", "audit_in", "close"]
        assert dw.audits_in[0][1]["detail"] == {
            "action": "add", "uses": "object:visit.create", "class": "B",
            "outcome": "refused", "reason": code}

    def test_a_refusal_raised_before_a_batch_maps_too(self, dw):
        pid, _, _ = _setup(dw)
        dw.write_raises = objects_store.ObjectStoreError("record_id must be a UUID")
        r = _signed_post(dw, pid, "change", BODIES["change"])
        assert (r.status_code, _code(r)) == (422, "record_invalid")

    def test_store_busy_is_503_before_object_store_error(self, dw):
        pid, _, _ = _setup(dw)
        assert issubclass(objects_store.StoreBusy, objects_store.ObjectStoreError)
        dw.write_raises = _batch(objects_store.StoreBusy("busy"))
        r = _signed_post(dw, pid, "add", BODIES["add"])
        assert r.status_code == 503 and r.headers["Retry-After"] == "1"
        assert _code(r) == "store_busy"
        assert dw.audits_in[0][1]["detail"]["outcome"] == "failed"

    def test_a_record_that_is_not_there_is_404(self, dw):
        pid, _, _ = _setup(dw)
        dw.write_raises = _batch(objects_store.RecordNotFound("none"))
        r = _signed_post(dw, pid, "remove", BODIES["remove"])
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert dw.audits_in[0][1]["detail"]["outcome"] == "not_found"

    def test_a_rule_check_timeout_is_503_with_retry_after_2(self, dw):
        pid, _, _ = _setup(dw)
        dw.write_raises = _batch(QueryError(studio_query.TIMEOUT, "took too long"))
        r = _signed_post(dw, pid, "change", BODIES["change"])
        assert r.status_code == 503 and r.headers["Retry-After"] == "2"

    def test_a_raw_fault_is_500_and_writes_no_audit_row(self, dw):
        pid, _, _ = _setup(dw)
        dw.write_raises = _batch(RuntimeError("the statement failed"))
        c = TestClient(_client(dw).app, raise_server_exceptions=False)
        r = _post(c, pid, "add", BODIES["add"], _proof(pid, "add"))
        assert r.status_code == 500
        assert dw.audits_in == [] and dw.audits == []

    def test_a_failed_audit_fails_the_call(self, dw):
        pid, _, _ = _setup(dw)
        dw.audit_in_raises = RuntimeError("the audit insert failed")
        c = TestClient(_client(dw).app, raise_server_exceptions=False)
        r = _post(c, pid, "add", BODIES["add"], _proof(pid, "add"))
        assert r.status_code == 500
        assert dw.log[-3:] == ["write", "audit_in", "close"]
        assert dw.audits == []

    def test_the_refusal_is_raised_after_the_session_closes(self, dw, monkeypatch):
        """An HTTPException inside the block would roll back the audit row."""
        pid, _, _ = _setup(dw)
        dw.write_raises = _batch(FieldError("site", "Field `site` is too long."))
        seen: list[str] = []
        real = invoke._answer

        def spy(out):
            seen.append(dw.log[-1])
            return real(out)

        monkeypatch.setattr(invoke, "_answer", spy)
        _signed_post(dw, pid, "add", BODIES["add"])
        assert seen == ["close"]


def _handler_call(dw: Any, pid: str, action: str, body: Any) -> Any:
    """The handler with a signed request, for the tests that run many calls
    in one event loop. Answers the status, the answer and the headers."""
    raw = json.dumps(body).encode()
    path = f"/studio/apps/{pid}/actions/{action}"
    headers = _proof(pid, action)

    class _Req:
        method = "POST"
        url = SimpleNamespace(path=path)
        # The door reads the query of each call: the preview marker (G4).
        query_params: dict[str, str] = {}  # noqa: RUF012

        async def stream(self):
            yield raw

    _Req.headers = headers  # type: ignore[attr-defined]
    user = UserContext(email=ANA, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:studio"]))

    async def go() -> tuple[int, Any, Any]:
        try:
            return 200, await invoke.invoke_action(pid, action, request=_Req(), user=user), None
        except HTTPException as exc:
            return exc.status_code, exc.detail, exc.headers

    return go()


class TestTheWriterCap:
    def test_the_fourth_writer_of_an_org_is_503_and_holds_no_session(self, dw):
        pid, _, _ = _setup(dw)
        dw.org = ORG

        async def run() -> list[Any]:
            dw.write_gate = asyncio.Event()
            tasks = [asyncio.ensure_future(_handler_call(dw, pid, "add", BODIES["add"]))
                     for _ in range(3)]
            for _ in range(50):
                await asyncio.sleep(0)
            assert invoke._IN_FLIGHT == {ORG: 3}
            opened = dw.log.count("open")
            # A door with no cap would wait on the gate for ever, so the wait is bounded.
            fourth = await asyncio.wait_for(_handler_call(dw, pid, "add", BODIES["add"]), 5)
            assert dw.log.count("open") == opened + 1  # only its first check
            dw.write_gate.set()
            return [fourth, *await asyncio.gather(*tasks)]

        fourth, *rest = asyncio.run(run())
        assert fourth[0] == 503 and fourth[1]["code"] == "store_busy"
        assert fourth[2] == {"Retry-After": "1"}
        assert [r[0] for r in rest] == [200, 200, 200]
        assert invoke._IN_FLIGHT == {}
        assert len(dw.audits_in) == 3  # the busy call wrote no row

    def test_the_slot_goes_back_after_a_fault_and_an_empty_org_has_no_entry(self):
        invoke._IN_FLIGHT.clear()
        with pytest.raises(RuntimeError), invoke._writer_slot("o", True) as held:
            assert held and invoke._IN_FLIGHT == {"o": 1}
            raise RuntimeError("fault")
        assert invoke._IN_FLIGHT == {}

    def test_two_full_orgs_leave_a_third_org_its_first_writer_and_a_read_takes_no_slot(self):
        """Fix round 1: the total cap binds only the second and later writers
        of an org, so two busy orgs cannot shut out every other org."""
        invoke._IN_FLIGHT.clear()
        with contextlib.ExitStack() as stack:
            held = [stack.enter_context(invoke._writer_slot(f"o{i // 3}", True))
                    for i in range(6)]
            assert held == [True] * 6 and invoke._IN_FLIGHT == {"o0": 3, "o1": 3}
            with invoke._writer_slot("o9", True) as first:
                assert first is True and invoke._IN_FLIGHT["o9"] == 1
                with invoke._writer_slot("o9", True) as second:
                    assert second is False
            with invoke._writer_slot("o0", True) as fourth:
                assert fourth is False
            with invoke._writer_slot("o0", False) as read:
                assert read is False
            assert invoke._IN_FLIGHT == {"o0": 3, "o1": 3}
        assert invoke._IN_FLIGHT == {}

    def test_many_first_writers_pass_the_total_and_then_no_second_writer_does(self):
        invoke._IN_FLIGHT.clear()
        with contextlib.ExitStack() as stack:
            firsts = [stack.enter_context(invoke._writer_slot(f"o{i}", True))
                      for i in range(invoke.WRITERS_TOTAL + 2)]
            assert firsts == [True] * (invoke.WRITERS_TOTAL + 2)
            with invoke._writer_slot("o0", True) as second:
                assert second is False
        assert invoke._IN_FLIGHT == {}

    def test_a_second_writer_counts_against_the_total(self):
        invoke._IN_FLIGHT.clear()
        with contextlib.ExitStack() as stack:
            held = [stack.enter_context(invoke._writer_slot(org, True))
                    for org in ("o0", "o1", "o2", "o0", "o1", "o2")]
            assert held == [True] * 6
            with invoke._writer_slot("o0", True) as third:
                assert third is False  # 6 in flight, and o0 has one already
        assert invoke._IN_FLIGHT == {}

    def test_two_full_orgs_leave_the_first_write_of_a_third_org_a_slot(self, dw):
        """Through the handler: the first write of the org runs, and a second
        write of the same org at that time gets 503 at once."""
        pid, _, _ = _setup(dw)
        dw.org = ORG
        busy = {"org-x": invoke.WRITERS_PER_ORG, "org-y": invoke.WRITERS_PER_ORG}
        invoke._IN_FLIGHT.update(busy)

        async def run() -> tuple[Any, Any, dict[str, int]]:
            dw.write_gate = asyncio.Event()
            first = asyncio.ensure_future(_handler_call(dw, pid, "add", BODIES["add"]))
            for _ in range(50):
                await asyncio.sleep(0)
            during = dict(invoke._IN_FLIGHT)
            second = await asyncio.wait_for(_handler_call(dw, pid, "add", BODIES["add"]), 5)
            dw.write_gate.set()
            return await first, second, during

        first, second, during = asyncio.run(run())
        assert during == {**busy, ORG: 1}
        assert first[0] == 200
        assert (second[0], second[1]["code"], second[2]) == (
            503, "store_busy", {"Retry-After": "1"})
        assert busy == invoke._IN_FLIGHT


# ── The delegated writes (STU-B2c-2a) ──────────────────────────────────────
#
# Here the store of MCP-P1b-1 is a fake that logs each call, so a test sees the
# order and the session of each step. The R8 suite runs the real store.

from acb_auth import app_requests as request_store  # noqa: E402
from acb_common.no_person import no_person_scope  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from gateway import app_requests  # noqa: E402

RID = str(uuid.uuid4())


@pytest.fixture
def rw(dw, monkeypatch):
    """The direct world with the request store on for each org, and a fake
    store that logs ``open_request``, ``read_request``, ``spend`` and
    ``classify_refusal`` into ``world.log``."""
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    dw.opened, dw.spends, dw.stored_body, dw.spend_ok = [], [], None, True
    # The answers of ``open_request``, oldest first: (request id, state,
    # created). The last one repeats.
    dw.open_answers = [(RID, "awaiting", True)]
    # Fix round 2: the open request of the change that the one read finds,
    # or None. Each call of the read is in ``dw.found_reads``.
    dw.open_found, dw.found_reads = None, []

    async def _open(db: Any, **kw: Any) -> Any:
        dw.log.append("open_request")
        dw.opened.append((db, kw))
        rid, state, created = dw.open_answers[min(len(dw.opened), len(dw.open_answers)) - 1]
        return app_requests.Opened(request_id=rid, run_id=str(uuid.uuid4()), state=state,
                                   expires_at="2026-11-07T00:00:00+00:00", created=created)

    async def _open_of_change(db: Any, **kw: Any) -> Any:
        dw.log.append("open_of_change")
        dw.found_reads.append((db, kw))
        return dw.open_found

    monkeypatch.setattr(app_requests, "open_studio_request", _open_of_change, raising=False)

    async def _read(db: Any, **kw: Any) -> Any:
        dw.log.append("read_request")
        return {"call": {"body": dw.stored_body}}

    async def _spend(db: Any, **kw: Any) -> Any:
        dw.log.append("spend")
        dw.spends.append((db, kw))
        if not dw.spend_ok:
            return None
        return request_store.Spent(
            request_id=kw["request_id"], run_id="run", app="studio", op="op", cls="B",
            source="studio", subject="", call={"body": dw.stored_body}, digest=kw["digest"])

    async def _classify(db: Any, **kw: Any) -> str:
        dw.log.append("classify")
        return "declined"

    monkeypatch.setattr(app_requests, "open_request", _open)
    monkeypatch.setattr(app_requests, "read_request", _read)
    async def _close(db: Any, **kw: Any) -> bool:
        dw.log.append("close_unrun")
        return True

    monkeypatch.setattr(request_store, "spend", _spend)
    monkeypatch.setattr(request_store, "classify_refusal", _classify)
    monkeypatch.setattr(app_requests, "close_unrun", _close)
    return dw


def _request(world: Any, payload: Any = None, request_id: str | None = None,
             fails: bool = False, ask: bool = True) -> Any:
    """A request of the handler with *payload* as its body and *request_id* in
    its query. With no *request_id*, the query holds the ask marker ``ask=1``
    unless *ask* is False. With *fails*, a read of the body raises."""
    raw = b"" if payload is None else json.dumps(payload).encode()
    body = _Body(world, raw, fails=fails)
    if request_id is not None:
        body.query_params = {"request_id": request_id}
    else:
        body.query_params = {"ask": "1"} if ask else {}
    return body


def _delegated(world: Any, pid: str, action: str, request: Any) -> tuple[int, Any]:
    """The handler with no proof. A 202 answers its status and its JSON."""
    status, found = _direct(world, pid, action, request)
    if isinstance(found, JSONResponse):
        return found.status_code, json.loads(found.body)
    return status, found


_VERBS = {"add": "create", "change": "update", "remove": "delete"}


class TestTheDelegatedWrites:
    def test_the_delegated_set_is_the_three_object_writes(self):
        assert set(invoke.DELEGATED_EXECUTORS) == {
            ("object", "create"), ("object", "update"), ("object", "delete")}
        assert not invoke.DELEGATED_EXECUTORS & invoke.OPEN_EXECUTORS

    def test_with_the_org_flag_off_a_write_reads_no_byte_and_asks_nothing(self, rw, monkeypatch):
        monkeypatch.setattr(get_settings(), "app_requests_orgs", "")
        pid, _, _ = _setup(rw)
        for request_id in (None, RID):
            status, detail = _delegated(rw, pid, "add", _request(rw, request_id=request_id,
                                                                 fails=True))
            assert (status, detail["code"]) == (403, "approval_required")
        assert not {"body", "open_request", "read_request", "spend"} & set(rw.log)

    @pytest.mark.parametrize("action", ["add", "change", "remove"])
    def test_an_ask_opens_one_card_in_the_session_of_the_check(self, rw, action):
        pid, _, _ = _setup(rw)
        status, got = _delegated(rw, pid, action, _request(rw, BODIES[action]))
        assert (status, got) == (202, {"state": "awaiting", "request_id": RID,
                                       "expires_at": "2026-11-07T00:00:00+00:00"})
        assert rw.log == ["open", "close", "body", "open", "open_of_change", "open_request",
                          "audit_in", "close"]
        (db, kw), (adb, akw) = rw.opened[0], rw.audits_in[0]
        assert db is adb and rw.writes == []
        verb = _VERBS[action]
        assert (kw["org"], kw["member"], kw["source"], kw["app"], kw["subject"], kw["op"]) == (
            ORG, ANA, "studio", "studio", pid, action)
        assert kw["cls"] == OBJECT_OP_CLASSES[verb]
        assert (kw["connection_id"], kw["via"]) == (None, "studio:door")
        assert kw["call"] == {
            "method": "POST", "template": "/studio/apps/{app_id}/actions/{action}",
            "path": f"/studio/apps/{pid}/actions/{action}",
            "query": [["uses", f"object:visit.{verb}"]], "body": BODIES[action],
            "if_match": None}
        binding = request_store.studio_binding(ANA, "studio", pid)
        assert kw["idempotency_key"].startswith(
            request_store.call_digest(kw["call"], binding) + ":")
        assert akw["detail"]["outcome"] == "asked" and akw["detail"]["request_id"] == RID

    def test_the_class_and_the_org_never_come_from_the_body(self, rw):
        pid, _, _ = _setup(rw)
        body = {"data": {"site": "x"}, "cls": "A", "organization_id": OTHER}
        status, detail = _delegated(rw, pid, "add", _request(rw, body))
        assert (status, detail["code"]) == (422, "bad_input")
        assert "open_request" not in rw.log

    @pytest.mark.parametrize("action", ["add", "change", "remove"])
    def test_a_resend_reads_no_byte_and_spends_writes_and_audits_in_one_session(
            self, rw, action):
        pid, _, _ = _setup(rw)
        rw.stored_body = BODIES[action]
        status, _got = _delegated(rw, pid, action, _request(rw, request_id=RID, fails=True))
        assert status == 200, _got
        assert rw.log == ["open", "close", "open", "read_request", "savepoint", "spend",
                          "write", "release_savepoint", "audit_in", "close"]
        (sdb, kw), (wdb, _, _, writes), (adb, akw) = (
            rw.spends[0], rw.writes[0], rw.audits_in[0])
        assert sdb is wdb is adb
        binding = request_store.studio_binding(ANA, "studio", pid)
        assert (kw["org"], kw["member"], kw["app"], kw["binding"], kw["request_id"]) == (
            ORG, ANA, "studio", binding, RID)
        call = invoke._door_call(pid, action, f"object:visit.{_VERBS[action]}", BODIES[action])
        assert kw["digest"] == request_store.call_digest(call, binding)
        step = writes[0]
        assert step.op == _VERBS[action]
        assert (step.record_id, step.data) == (BODIES[action].get("id"),
                                               BODIES[action].get("data"))
        assert akw["detail"]["outcome"] == "ran" and akw["detail"]["request_id"] == RID
        # C4a-1: the history of a delegated write names an agent and its request.
        assert rw.vias == [("agent", RID)]

    def test_a_refused_spend_writes_nothing_and_answers_its_reason(self, rw):
        pid, _, _ = _setup(rw)
        rw.stored_body, rw.spend_ok = BODIES["add"], False
        status, detail = _delegated(rw, pid, "add", _request(rw, request_id=RID, fails=True))
        assert (status, detail["code"]) == (403, "request_declined")
        assert "write" not in rw.log and rw.writes == []
        assert rw.audits_in[0][1]["detail"]["reason"] == "request_declined"

    def test_a_write_that_does_not_run_rolls_the_spend_back(self, rw):
        pid, _, _ = _setup(rw)
        rw.stored_body = BODIES["add"]
        rw.write_raises = _batch(FieldError("site", "Field `site` is too long."))
        status, detail = _delegated(rw, pid, "add", _request(rw, request_id=RID, fails=True))
        assert (status, detail["code"]) == (422, "field_invalid")
        # Task 5937. A 422 closes the request after the rollback, before the audit row.
        assert rw.log[-5:] == ["write", "rollback_savepoint", "close_unrun", "audit_in", "close"]

    def test_a_busy_store_leaves_the_request_approved(self, rw):
        """Task 5937. A 503 is a fault that a second try can mend, so the request stays open."""
        pid, _, _ = _setup(rw)
        rw.stored_body = BODIES["add"]
        rw.write_raises = _batch(objects_store.StoreBusy("busy"))
        status, detail = _delegated(rw, pid, "add", _request(rw, request_id=RID, fails=True))
        assert (status, detail["code"]) == (503, "store_busy")
        assert "close_unrun" not in rw.log

    @pytest.mark.parametrize("request_id", [None, RID], ids=["no-request", "a-request"])
    def test_a_run_with_no_person_present_reads_no_byte_and_asks_nothing(self, rw, request_id):
        pid, _, _ = _setup(rw)
        with no_person_scope():
            status, detail = _delegated(rw, pid, "add", _request(
                rw, {"data": {"site": "x"}}, request_id=request_id, fails=True))
        assert (status, detail["code"]) == (403, "no_person_present")
        assert not {"body", "open_request", "read_request", "spend"} & set(rw.log)
        assert rw.audits[0]["detail"]["reason"] == "no_person_present"

    def test_a_direct_call_with_a_request_id_stays_direct(self, rw):
        pid, _, _ = _setup(rw)
        r = _client(rw).post(f"/studio/apps/{pid}/actions/add?request_id={RID}",
                             json=BODIES["add"], headers=_proof(pid, "add"))
        assert r.status_code == 200, r.text
        assert not {"open_request", "read_request", "spend"} & set(rw.log)
        assert rw.writes[0][3][0].data == BODIES["add"]["data"]

    # ── Fix round 1 ─────────────────────────────────────────────────────────

    @pytest.mark.parametrize("action", ["add", "change", "remove"])
    @pytest.mark.parametrize("ask", [None, "0", "true", ""])
    def test_a_write_with_no_ask_marker_is_403_and_reads_no_byte(self, rw, action, ask):
        """The flag is on. A call with no proof opens a card only when its
        query holds ``ask=1``, or names a request. Each other value is today's
        403, so an unsigned Save of the member's screen never reads as saved."""
        pid, _, _ = _setup(rw)
        request = _request(rw, BODIES[action], fails=True, ask=False)
        if ask is not None:
            request.query_params = {"ask": ask}
        status, detail = _delegated(rw, pid, action, request)
        assert (status, detail["code"]) == (403, "approval_required")
        assert not {"body", "open_request", "read_request", "spend"} & set(rw.log)

    def test_the_ask_marker_is_in_no_digest_and_no_binding(self, rw):
        pid, _, _ = _setup(rw)
        status, _got = _delegated(rw, pid, "add", _request(rw, BODIES["add"]))
        assert status == 202
        kw = rw.opened[0][1]
        assert "ask" not in json.dumps(kw["call"]["query"])
        binding = request_store.studio_binding(ANA, "studio", pid)
        digest = request_store.call_digest(kw["call"], binding)
        assert kw["idempotency_key"].startswith(f"{digest}:")
        assert rw.found_reads[0][1]["digest"] == digest

    # ── Fix round 2 ─────────────────────────────────────────────────────────

    def test_an_ask_reads_the_open_request_once_then_opens_one(self, rw):
        """No open request of the change: ONE read, then ONE ``open_request``
        with a fresh key. The cost does not grow with the closed requests."""
        pid, _, _ = _setup(rw)
        status, got = _delegated(rw, pid, "add", _request(rw, BODIES["add"]))
        assert (status, got["request_id"]) == (202, RID)
        assert rw.log.count("open_of_change") == 1 and rw.log.count("open_request") == 1
        assert rw.log.index("open_of_change") < rw.log.index("open_request")
        (db, kw), (odb, okw) = rw.found_reads[0], rw.opened[0]
        assert db is odb
        binding = request_store.studio_binding(ANA, "studio", pid)
        assert (kw["org"], kw["member"], kw["app"], kw["binding"]) == (
            ORG, ANA, "studio", binding)
        assert kw["digest"] == request_store.call_digest(okw["call"], binding)

    def test_two_asks_get_two_fresh_keys(self, rw):
        """Each new request has a key of its own. The lock and the one read,
        not the key, make a retry of an open request give that request."""
        pid, _, _ = _setup(rw)
        _delegated(rw, pid, "add", _request(rw, BODIES["add"]))
        _delegated(rw, pid, "add", _request(rw, BODIES["add"]))
        first, second = (kw["idempotency_key"] for _, kw in rw.opened)
        assert first != second

    @pytest.mark.parametrize("state", ["awaiting", "approved"])
    def test_an_open_request_of_the_change_is_the_answer(self, rw, state):
        pid, _, _ = _setup(rw)
        rw.open_found = app_requests.Opened(request_id=RID, run_id="run", state=state,
                                            expires_at="later", created=False)
        status, got = _delegated(rw, pid, "add", _request(rw, BODIES["add"]))
        assert (status, got) == (202, {"state": state, "request_id": RID, "expires_at": "later"})
        assert rw.opened == []

    def test_the_door_holds_no_cap_of_generations(self):
        for name in ("MAX_ASK_GENERATIONS", "ASK_LIMIT", "ASK_LIMIT_MESSAGE"):
            assert not hasattr(invoke, name), name

    def test_each_spend_refusal_names_a_step_that_works(self):
        """A closed request opens a new one on an ask, so each refusal of a
        closed request says to ask with ``ask=1``. An open request says to
        wait and send the ``request_id``. A mismatch never says ``ask=1``: an
        ask finds the same approved request, so the caller would loop."""
        for why, (_, code, text) in invoke.SPEND_REFUSALS.items():
            if why == "mismatch":
                continue
            step = "request_id" if why == "awaiting" else "ask=1"
            assert step in text, code

    def test_a_mismatch_names_the_known_limit_and_no_ask(self):
        _, code, text = invoke.SPEND_REFUSALS["mismatch"]
        assert code == "request_mismatch"
        assert "ask=1" not in text and "1e16" in text
        assert "change the input" in text

    @pytest.mark.parametrize("allowed,action,text", [
        ("*", "add", "ask"), ("*", "change", "ask"), ("*", "remove", "ask"),
        ("", "add", "plain"), ("*", "flow", "plain")])
    def test_the_approval_text_names_ask_only_where_an_ask_works(
            self, rw, monkeypatch, allowed, action, text):
        """While the org flag holds, a write of an object with no marker says
        to send it again with ``ask=1``. A dark org, and a source that is not
        an object, keep the plain text: an ask cannot help there."""
        monkeypatch.setattr(get_settings(), "app_requests_orgs", allowed)
        pid, _, _ = _setup(rw)
        body = BODIES.get(action, {"id": "x"})
        status, detail = _delegated(rw, pid, action, _request(rw, body, ask=False))
        assert (status, detail["code"]) == (403, "approval_required")
        if text == "ask":
            assert detail["message"] == invoke.APPROVAL_ASK and "ask=1" in detail["message"]
        else:
            assert detail["message"] == invoke.REFUSALS["approval_required"]
            assert "ask=1" not in detail["message"]


# ── The door op (B2b-2b) ───────────────────────────────────────────────────
#
# The executor of ``<app>.<op>`` (``routes/studio/door_op.py``). The test app
# holds the Studio router and a fake Knowledge router at the paths of the
# real Knowledge manifest. The door calls ``request.app``, so the call reaches
# the fake, which records what it got. The R8 half is
# ``test_studio_door_op_r8.py``: the real gateway app and the real Knowledge.
#
# The mutations (R7). Each ran on 2026-11-11, and each turned a named test red:
#
# * DO1. ``door_op.run``: await ``_send`` in the task of the door, not in a new
#   task. ``test_no_context_var_of_the_app_returns_to_the_door``.
# * DO2. ``_run_executor``: run the call inside the session of the second
#   check. ``test_no_session_is_open_during_the_call``.
# * DO3. ``door_op.forwarded``: forward a header that comes twice.
#   ``test_a_header_sent_twice_is_not_forwarded``.
# * DO3b. ``door_op.forwarded``: forward every inbound header.
#   ``test_the_call_carries_exactly_the_four_identity_headers`` and two more.
# * DO4. ``refusal_for``: drop the switch of the door op.
#   ``test_with_the_switch_off_a_door_op_is_source_not_open_and_calls_nothing``.
# * DO5. ``_door_op_of``: drop the ``/studio`` check.
#   ``test_a_route_under_studio_is_refused_and_never_called``.
# * DO6. ``_door_op_of``: drop the agent check.
#   ``test_an_outside_agent_is_refused_and_nothing_is_called``.
# * DO7. ``door_op._answer_of``: answer a 4xx as 503.
#   ``test_a_4xx_of_the_app_passes_unchanged``.

from contextvars import ContextVar  # noqa: E402
from pathlib import Path  # noqa: E402

from acb_common import app_manifests  # noqa: E402
from acb_common.app_manifests import KNOWLEDGE, App, Route, door_ops  # noqa: E402
from acb_common.db import bind_tenant, current_tenant  # noqa: E402
from fastapi import APIRouter  # noqa: E402
from fastapi import Request as _Request  # noqa: E402
from fastapi.responses import JSONResponse as _JSONResponse  # noqa: E402
from gateway.package_host import viewer as _viewer  # noqa: E402
from gateway.routes.projects.core import ACTOR_VIA  # noqa: E402
from gateway.routes.studio import door_op, flags  # noqa: E402
from starlette.datastructures import Headers  # noqa: E402

PAGE = str(uuid.uuid4())

DOOR_MANIFEST: dict[str, Any] = {**MANIFEST, "actions": [
    *MANIFEST["actions"],
    {"id": "page", "uses": "knowledge.get_page"},
    {"id": "maint", "uses": "knowledge.list_maintenance"},
    {"id": "recent", "uses": "knowledge.list_recent"},
    {"id": "search", "uses": "knowledge.search"},
    {"id": "loop", "uses": "probe.loop"},
]}

#: The rows of the real door ops of Knowledge, as ``actions._manifest_rows``
#: gives them. ``knowledge.search`` is ``off_door``, so no row names it.
DOOR_CATALOG: list[dict[str, Any]] = [
    {"id": f"knowledge.{name}", "class": op.route.cls, "source": "manifest"}
    for name, op in door_ops(KNOWLEDGE).items()]

#: A test app whose one door op is a route of Studio itself.
PROBE = App(id="probe", name="Probe", reach="A test app.", pane="/probe", feature="probe",
            router="gateway.routes.studio.actions",
            routes=(Route("GET", "/studio/actions", "", "A", planned="a test",
                          op="loop", title="Read the Studio catalog."),))

#: The headers that httpx adds to each request by itself. None names a person.
HTTPX_DEFAULTS = frozenset({"host", "accept", "accept-encoding", "connection", "user-agent"})

#: The inbound headers of the door call. Only the first four may pass.
INBOUND: dict[str, str] = {
    "Authorization": "Bearer the-inbound-bearer", "X-User-Email": ANA,
    "X-User-Role": "employee", "X-Actor-Via": "chat:mira",
    "Cookie": "session=abc", "X-Other": "kept out", direct_proof.HEADER: "v1.1.abc",
}

_PROBE: ContextVar[str | None] = ContextVar("studio_door_op_probe", default=None)


def _inner(w: Any) -> APIRouter:
    """The fake Knowledge router. Each route records the call, sets three
    ContextVars, and answers ``w.reply``."""
    r = APIRouter()

    async def _serve(request: _Request) -> _JSONResponse:
        w.calls.append({
            "method": request.method, "path": request.url.path,
            "query": dict(request.query_params),
            "headers": {k.lower(): v for k, v in request.headers.items()},
            "body": await request.body(),
            "open_sessions": w.log.count("open") - w.log.count("close")})
        w.log.append("call")
        ACTOR_VIA.set("chat:inner")
        bind_tenant(OTHER)
        _PROBE.set("inner")
        status, content, headers = w.reply
        return _JSONResponse(status_code=status, content=content, headers=headers)

    r.add_api_route("/knowledge/pages/{page_id}", _serve, methods=["GET"])
    r.add_api_route("/knowledge/maintenance", _serve, methods=["GET"])
    # A paged op (``Page`` of ``list_recent``): its limit key is ``limit``.
    r.add_api_route("/knowledge/recent", _serve, methods=["GET"])
    return r


@pytest.fixture
def opw(world, monkeypatch):
    """The door op world: the switch on, the real Knowledge rows in the
    catalog, a fake app and an audit fake that reads the ContextVars."""
    monkeypatch.setattr(get_settings(), "studio_door_ops_orgs", "*")
    world.catalog = [*CATALOG, *DOOR_CATALOG,
                     {"id": "probe.loop", "class": "A", "source": "manifest"}]
    world.calls, world.seen = [], []
    world.reply = (200, {"id": PAGE, "title": "Team plan", "body_md": "# Plan"}, None)

    async def _audit(**kw: Any) -> None:
        world.log.append("audit")
        world.seen.append((ACTOR_VIA.get(""), current_tenant(), _PROBE.get()))
        world.audits.append(kw)

    monkeypatch.setattr(invoke, "record_app_audit_bound", _audit)
    return world


def _door_client(w: Any, email: str = ANA, agent: AgentScope | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)
    app.include_router(_inner(w))

    def _user() -> UserContext:
        w.org = ORG
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=ORG,
                           agent=agent)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


def _door(w: Any, pid: str, action: str, body: Any = None, *, query: str = "",
          headers: dict[str, str] | None = None, **kw: Any) -> Any:
    sent = INBOUND if headers is None else headers
    url = f"/studio/apps/{pid}/actions/{action}{query}"
    if body is None:
        return _door_client(w, **kw).post(url, headers=sent)
    return _door_client(w, **kw).post(url, json=body, headers=sent)


class TestTheDoorOp:
    def test_parse_uses_names_the_app_and_the_op_of_a_door_op(self):
        ref = parse_uses("knowledge.get_page")
        assert ref is not None
        assert (ref.source, ref.app, ref.op, ref.object) == (
            "manifest", "knowledge", "get_page", None)
        obj = parse_uses("object:visit.get")
        assert obj is not None and obj.app is None

    def test_the_switch_has_one_reader_and_is_off_by_default(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "studio_door_ops_orgs", "")
        assert not flags.door_ops_allowed(ORG)
        monkeypatch.setattr(get_settings(), "studio_door_ops_orgs", f"{OTHER}, {ORG.upper()}")
        assert flags.door_ops_allowed(ORG) and not flags.door_ops_allowed(str(uuid.uuid4()))
        monkeypatch.setattr(get_settings(), "studio_door_ops_orgs", "*")
        assert flags.door_ops_allowed(ORG) and not flags.door_ops_allowed(None)

    def test_the_owner_reads_a_page_through_the_app(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert r.status_code == 200, r.text
        assert r.json() == {"result": opw.reply[1], "truncated": False}
        [call] = opw.calls
        assert (call["method"], call["path"], call["query"], call["body"]) == (
            "GET", f"/knowledge/pages/{PAGE}", {}, b"")
        # One audit row, with the status of the app and no data of its answer.
        [row] = opw.audits
        assert row["app_id"] == pid and row["user_email"] == ANA
        assert row["detail"] == {"action": "page", "uses": "knowledge.get_page", "class": "A",
                                 "outcome": "ran", "status": 200}
        assert "Team plan" not in json.dumps(row)

    def test_the_args_of_a_get_become_its_query(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "maint", {"reason": "stale", "limit": 5})
        assert r.status_code == 200, r.text
        assert opw.calls[0]["query"] == {"limit": "5", "reason": "stale"}

    def test_the_call_carries_exactly_the_four_identity_headers(self, opw):
        """Forward the inbound Authorization, X-User-Email, X-User-Role and
        X-Actor-Via, and nothing else: no cookie, no proof, no other header,
        and no body."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        assert _door(opw, pid, "page", {"page_id": PAGE}).status_code == 200
        got = opw.calls[0]["headers"]
        assert set(got) == HTTPX_DEFAULTS | set(door_op.FORWARDED)
        assert {k: got[k] for k in door_op.FORWARDED} == {
            "authorization": INBOUND["Authorization"], "x-user-email": ANA,
            "x-user-role": "employee", "x-actor-via": "chat:mira"}
        assert door_op.FORWARDED == ("authorization", "x-user-email", "x-user-role",
                                     "x-actor-via")

    def test_the_door_mints_no_header_from_the_session(self, opw):
        """With no inbound identity header, the call carries none. The door
        never builds one from the ``UserContext``."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        assert _door(opw, pid, "page", {"page_id": PAGE}, headers={}).status_code == 200
        assert set(opw.calls[0]["headers"]) == HTTPX_DEFAULTS

    def test_a_header_sent_twice_is_not_forwarded(self):
        raw = [(b"authorization", b"Bearer a"), (b"authorization", b"Bearer b"),
               (b"x-user-email", ANA.encode()), (b"cookie", b"s=1")]
        assert door_op.forwarded(Headers(raw=raw)) == {"x-user-email": ANA}
        assert door_op.repeated(Headers(raw=raw))
        assert not door_op.repeated(Headers(raw=[(b"cookie", b"a"), (b"cookie", b"b")]))

    @pytest.mark.parametrize("name", ["Authorization", "X-User-Email", "X-User-Role",
                                      "X-Actor-Via"])
    def test_an_identity_header_sent_twice_is_refused_before_the_call(self, opw, name):
        """Review P3: two values of one identity header name no single caller,
        so the door refuses the call. It does not send one of the two."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        sent = [(k, v) for k, v in INBOUND.items() if k != name]
        sent += [(name, "first"), (name, "second")]
        r = _door_client(opw).post(f"/studio/apps/{pid}/actions/page",
                                   json={"page_id": PAGE}, headers=sent)
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == {"code": "bad_input", "message": invoke.REPEATED_HEADERS}
        assert opw.calls == []
        [row] = opw.audits
        assert (row["detail"]["outcome"], row["detail"]["reason"]) == ("refused", "bad_input")

    def test_an_error_of_the_send_is_503_with_an_audit_row(self, opw):
        """Review P3: a header value that is not ASCII fails the send of httpx
        (UnicodeEncodeError). The door answers 503, never a 500."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        sent = [(k.encode(), v.encode()) for k, v in INBOUND.items() if k != "X-User-Role"]
        sent.append((b"X-User-Role", "employé".encode("latin-1")))
        r = _door_client(opw).post(f"/studio/apps/{pid}/actions/page",
                                   json={"page_id": PAGE}, headers=sent)
        assert r.status_code == 503, r.text
        assert r.json()["detail"] == {"code": "app_unavailable", "message": invoke.APP_DOWN}
        assert opw.calls == []
        [row] = opw.audits
        assert (row["detail"]["outcome"], row["detail"]["reason"]) == (
            "failed", "app_unavailable")
        assert "status" not in row["detail"]

    @pytest.mark.parametrize("action,args,sent,lowered", [
        ("maint", {"limit": 100}, "50", True),
        ("maint", {"limit": "120"}, "50", True),
        ("maint", {"limit": 50}, "50", False),
        ("maint", {"limit": 5}, "5", False),
        ("recent", {"limit": 100}, "50", True),
        ("recent", {}, "50", False),
        ("recent", {"limit": 7}, "7", False),
    ])
    def test_the_row_limit_is_at_most_50_before_the_call(self, opw, action, args, sent,
                                                          lowered):
        """Review P2: the app reads at most 50 rows, so its cursor never skips
        a row that the door cut. A paged op with no limit gets 50. When the
        door lowered the limit and a list came back full, ``truncated`` holds."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        opw.reply = (200, {"pages": [{"id": i} for i in range(50)],
                           "next_cursor": "after-50"}, None)
        got = _door(opw, pid, action, args).json()
        assert opw.calls[0]["query"]["limit"] == sent
        assert got["result"]["next_cursor"] == "after-50"
        assert got["truncated"] is lowered

    def test_a_limit_of_another_type_goes_to_the_app(self, opw):
        """The door lowers only a whole number. The app refuses each other
        value with its own 422, which passes unchanged."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        _door(opw, pid, "maint", {"limit": True})
        assert opw.calls[0]["query"]["limit"] == "true"

    def test_no_session_is_open_during_the_call(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        assert _door(opw, pid, "page", {"page_id": PAGE}).status_code == 200
        assert opw.calls[0]["open_sessions"] == 0
        # The first check, the catalog, the second check, the call, the audit.
        assert opw.log == ["open", "close", "catalog", "open", "close", "call", "audit"]

    def test_no_context_var_of_the_app_returns_to_the_door(self, opw):
        """The app sets ACTOR_VIA, the tenant and a probe. The door runs the
        call in a new task, so none of them is set when the audit row runs."""
        pid = _package(opw, manifest=DOOR_MANIFEST)
        assert _door(opw, pid, "page", {"page_id": PAGE}).status_code == 200
        assert opw.seen == [("", None, None)]

    def test_a_4xx_of_the_app_passes_unchanged(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        opw.reply = (404, {"detail": "Knowledge has no such page."}, None)
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert (r.status_code, r.json()) == (404, {"detail": "Knowledge has no such page."})
        opw.reply = (429, {"detail": "Slow down."}, {"Retry-After": "7"})
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert (r.status_code, r.headers.get("retry-after")) == (429, "7")
        assert [a["detail"]["outcome"] for a in opw.audits] == ["refused", "refused"]
        assert [a["detail"]["reason"] for a in opw.audits] == ["app_refused"] * 2
        assert [a["detail"]["status"] for a in opw.audits] == [404, 429]

    @pytest.mark.parametrize("status", [500, 502, 503])
    def test_a_5xx_of_the_app_is_503_and_retry_after_passes(self, opw, status):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        opw.reply = (status, {"detail": "secret stack text"}, {"Retry-After": "3"})
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert r.status_code == 503
        assert r.json()["detail"] == {"code": "app_unavailable", "message": invoke.APP_DOWN}
        assert r.headers.get("retry-after") == "3"
        assert opw.audits[0]["detail"]["outcome"] == "failed"
        assert opw.audits[0]["detail"]["status"] == status

    @pytest.mark.parametrize("body,field", [
        ({"page_id": "not-a-uuid"}, "page_id"), ({}, "page_id"),
        ({"page_id": PAGE, "bad key": 1}, "bad key"), ([1], None), ("text", None)])
    def test_args_that_build_call_refuses_are_422_with_the_key(self, opw, body, field):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "page", body)
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == {"code": "bad_args", "message": invoke.BAD_ARGS_TEXT,
                                      "field": field}
        assert opw.calls == []
        assert opw.audits[0]["detail"]["reason"] == "bad_args"

    def test_a_class_b_door_op_is_approval_required(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "propose", {"kind": "page"})
        assert (r.status_code, _code(r)) == (403, "approval_required")
        assert opw.calls == []

    def test_an_off_door_row_is_not_in_the_catalog(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "search", {})
        assert (r.status_code, _code(r)) == (403, "not_in_catalog")
        assert opw.calls == [] and opw.audits[0]["detail"]["class"] is None

    def test_with_the_switch_off_a_door_op_is_source_not_open_and_calls_nothing(
            self, opw, monkeypatch):
        """With ``STUDIO_DOOR_OPS_ORGS`` empty, the door does as before B2b-2b."""
        monkeypatch.setattr(get_settings(), "studio_door_ops_orgs", "")
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert (r.status_code, _code(r)) == (403, "source_not_open")
        r = _door(opw, pid, "search", {})
        assert (r.status_code, _code(r)) == (403, "not_in_catalog")
        assert opw.calls == []

    def test_a_route_under_studio_is_refused_and_never_called(self, opw, monkeypatch):
        monkeypatch.setattr(app_manifests, "APPS", (KNOWLEDGE, PROBE))
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "loop", {})
        assert (r.status_code, _code(r)) == (403, "source_not_open")
        assert opw.log.count("catalog") == 1 and opw.calls == []

    def test_an_outside_agent_is_refused_and_nothing_is_called(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        agent = AgentScope(connection_id=str(uuid.uuid4()), scopes=("knowledge:read",))
        r = _door(opw, pid, "page", {"page_id": PAGE}, agent=agent)
        assert (r.status_code, _code(r)) == (403, "outside_agent")
        assert r.json()["detail"]["message"] == invoke.REFUSALS["outside_agent"]
        assert opw.calls == []

    def test_a_paused_package_is_423_first(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        opw.packages[pid]["paused_at"] = NOW
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert (r.status_code, _code(r)) == (423, "package_paused")
        assert opw.calls == [] and "catalog" not in opw.log

    def test_a_package_of_another_member_is_404_and_calls_nothing(self, opw):
        pid = _package(opw, owner=BEN, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
        assert opw.calls == [] and opw.audits == []

    def test_a_change_during_the_read_is_seen_and_calls_nothing(self, opw, monkeypatch):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        changed = {**DOOR_MANIFEST, "actions": [
            {"id": "page", "uses": "knowledge.list_pages"}, *MANIFEST["actions"]]}

        async def _read(request: Any) -> bytes:
            opw.packages[pid]["manifest"] = changed
            return json.dumps({"page_id": PAGE}).encode()

        monkeypatch.setattr(invoke, "_read_body", _read)
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert (r.status_code, _code(r)) == (403, "source_not_open")
        assert opw.calls == []

    def test_a_preview_of_a_door_read_is_a_real_read(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        r = _door(opw, pid, "page", {"page_id": PAGE}, query="?preview=1")
        assert r.status_code == 200, r.text
        assert len(opw.calls) == 1
        assert opw.audits[0]["detail"]["outcome"] == "ran"
        assert "preview" not in opw.audits[0]["detail"]

    def test_a_viewer_reads_as_the_viewer_and_runs_no_write(self, opw, monkeypatch):
        """J2a: a viewer's door op is a read run AS the viewer. The headers of
        the viewer pass, and the app's own gates decide."""
        pid = _package(opw, owner=BEN, manifest=DOOR_MANIFEST)

        async def _installed(db: Any, *, viewer: str, app_id: str) -> Any:
            return _viewer.InstalledApp(id=app_id, version=3, manifest=DOOR_MANIFEST)

        monkeypatch.setattr(invoke, "package_host_allowed", lambda org: True)
        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        r = _door(opw, pid, "page", {"page_id": PAGE})
        assert r.status_code == 200, r.text
        assert opw.calls[0]["headers"]["x-user-email"] == ANA
        assert opw.audits[0]["detail"]["viewer"] is True
        assert opw.audits[0]["detail"]["version"] == 3
        r = _door(opw, pid, "propose", {"kind": "page"})
        assert (r.status_code, _code(r)) == (403, "read_only")
        assert len(opw.calls) == 1

    def test_a_viewer_of_an_install_reaches_the_store_with_its_viewer(self, monkeypatch):
        """C2d-a with D4b and J2a: a viewer aggregates. The one grammar runs on
        the installed fields first, and the store gets the viewer of the call.
        A field of a newer version is refused before the store."""
        from datetime import UTC, datetime
        now = datetime(2026, 1, 1, tzinfo=UTC)
        obj = objects_store.StudioObject(
            "o1", "p1", "visit", None, "ben@x.test", now, now,
            (FieldSpec(key="site", type="text", hot=True),
             FieldSpec(key="newer", type="number", hot=True)))
        seen: list[Any] = []

        async def _by_name(*_a: Any, **_k: Any) -> Any:
            return obj

        async def _store(db: Any, **kw: Any) -> Any:
            seen.append(kw)
            return None

        monkeypatch.setattr(objects_store, "get_object_by_name", _by_name)
        monkeypatch.setattr(objects_store, "aggregate_records", _store)
        manifest = {**DOOR_MANIFEST, "objects": [
            {"name": "visit", "fields": [{"key": "site", "type": "text", "hot": True}]}]}
        app = _viewer.InstalledApp(id="p1", version=3, manifest=manifest)
        me = Viewer("ana@x.test")
        ref = parse_uses("object:visit.aggregate")
        out = invoke._Outcome("visit_stats")
        body = b'{"group_by": {"field": "site"}}'
        asyncio.run(invoke._run_object_aggregate(SimpleNamespace(), app, ref, body, out, me))
        assert out.refusal is None and out.query_error is None
        assert len(seen) == 1 and seen[0]["viewer"] is me
        newer = invoke._Outcome("visit_stats")
        asyncio.run(invoke._run_object_aggregate(
            SimpleNamespace(), app, ref,
            b'{"measures": [{"op": "sum", "field": "newer"}]}', newer, me))
        assert newer.query_error is not None and len(seen) == 1
        gone = invoke._Outcome("visit_stats")
        other = _viewer.InstalledApp(id="p1", version=3, manifest={**manifest, "objects": []})
        asyncio.run(invoke._run_object_aggregate(SimpleNamespace(), other, ref, b"{}", gone, me))
        assert gone.object_missing and len(seen) == 1

    def test_the_answer_holds_at_most_50_rows_and_256_kib(self, opw):
        pid = _package(opw, manifest=DOOR_MANIFEST)
        opw.reply = (200, {"pages": [{"id": i} for i in range(60)], "more": True}, None)
        got = _door(opw, pid, "maint", {}).json()
        assert len(got["result"]["pages"]) == 50 and got["truncated"] is True
        assert got["result"]["more"] is True
        opw.reply = (200, {"pages": [{"body": "x" * 20_000} for _ in range(40)]}, None)
        got = _door(opw, pid, "maint", {}).json()
        size = len(json.dumps(got["result"], separators=(",", ":")).encode())
        assert got["truncated"] is True and 0 < len(got["result"]["pages"]) < 40
        assert size <= door_op.MAX_ANSWER_BYTES

    def test_the_cut_of_one_value_too_large_is_none(self):
        assert door_op.cut({"body_md": "x" * (door_op.MAX_ANSWER_BYTES + 1)}) == (None, True)
        assert door_op.cut([1, 2]) == ([1, 2], False)
        assert door_op.MAX_ROWS == 50 and door_op.MAX_ANSWER_BYTES == 256 * 1024


class TestTheDoorOpFences:
    _STUDIO = Path(invoke.__file__).parent

    def test_the_executor_reads_no_identity_of_the_session(self):
        """``door_op.py`` takes the headers of the inbound request only. It
        reads no field of a ``UserContext``, so it cannot mint an identity."""
        import ast

        tree = ast.parse((self._STUDIO / "door_op.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert node.attr not in ("email", "organization_id", "role", "access",
                                         "agent", "user_id"), ast.unparse(node)
            if isinstance(node, ast.ImportFrom):
                assert node.module not in ("acb_auth", "acb_auth.roles", "acb_auth.deps")

    def test_the_executor_calls_the_one_builder_and_holds_no_session(self):
        import ast

        src = (self._STUDIO / "door_op.py").read_text(encoding="utf-8")
        assert src.count("build_call(") == 1
        assert "asyncio.create_task(" in src and "ASGITransport(" in src
        for name in ("_tenant_session", "get_db", "tenant_session", "text("):
            assert name not in src, name
        run = ast.get_source_segment(src, next(
            n for n in ast.walk(ast.parse(src))
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "call_app"))
        assert run is not None and run.index("asyncio.create_task(") < run.index("wait_for(")



# ── WS-STU I1a: a connection that the caller does not have ──────────────────


#: The manifest of the door, with one connection of the registry.
NEEDS_TALLY: dict[str, Any] = {
    **MANIFEST, "connections": [{"name": "mcp:tally", "as": "member"}]}
#: I9a: the same connection as an ORG need (the default of an MCP server).
NEEDS_TALLY_ORG: dict[str, Any] = {**MANIFEST, "connections": ["mcp:tally"]}


def _org_row(scopes: frozenset[str] = frozenset()) -> dict[str, Any]:
    """WS-STU I9b-2: one connected org row of ``mcp:tally`` with an id and a
    consent id. :data:`_TALLY_PIN` approves it."""
    from gateway.connections.store import OrgAccount

    return {"mcp:tally": (OrgAccount(id="row-t", consent_id="consent-t", scopes=scopes),)}


_ORG_ROW = _org_row()
_TALLY_PIN = {"mcp:tally": invoke._resolve.AccountPin("row-t", "consent-t")}


@pytest.fixture
def cw(world, monkeypatch):
    """The world of the door, with the gate on for every org and the one read
    of the connections patched. ``met`` is the set that the read answers, and
    ``met_reads`` holds the viewer of each read."""
    world.met = invoke._resolve.Met()
    world.met_reads = []
    #: WS-STU I9b-2: the approved org accounts of the installed version.
    world.pins = {}
    world.pin_reads = []

    async def _met(db: Any, *, viewer: str) -> invoke._resolve.Met:
        assert db.org == ORG, "the read runs in the session of the check"
        world.met_reads.append(viewer)
        return world.met

    async def _pins(db: Any, *, app_id: str, version: int | None) -> dict[str, Any]:
        assert db.org == ORG, "the read runs in the session of the check"
        world.pin_reads.append((app_id, version))
        return dict(world.pins)

    monkeypatch.setattr(invoke._resolve, "met_connections", _met)
    monkeypatch.setattr(invoke._resolve, "account_pins", _pins)
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
    return world


class TestTheConnections:
    """WS-STU I1a, ``ai_studio.md`` §14 I1a. The R8 half is in
    ``test_studio_action_door_r8.py`` (section "I1a").

    R7. Mutations, run on 2026-11-14 on this class:

    * C1. ``_check``: drop the call of ``_needs_connection``. Each refusal
      test of this class goes red.
    * C2. ``_needs_connection``: read the met set for a manifest with no
      connection. ``test_an_app_with_no_connection_reads_no_connection`` goes
      red.
    * C3. ``_needs_connection``: drop the preview exception.
      ``test_a_preview_of_an_object_action_stays_open`` goes red.
    * C4. ``_needs_connection``: drop the check of ``connection_gate_on``.
      Both cases of ``test_the_gate_off_changes_nothing_off`` go red.
    """

    @pytest.mark.parametrize("listed", ["", OTHER], ids=["empty", "other-org"])
    def test_the_gate_off_changes_nothing_off(self, cw, monkeypatch, listed):
        """``STUDIO_CONNECTION_GATE_ORGS`` empty, or naming another org: the
        door is as before I1a. Each action of an app with a missing connection
        runs as it did, and nothing reads the registry."""
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", listed)
        pid = _package(cw, manifest=NEEDS_TALLY)
        rid = _record(cw, _object(cw, pid))
        r = _call(_client(cw), pid, "peek", {"id": rid})
        assert r.status_code == 200, r.text
        r = _call(_client(cw), pid, "add", {"data": {"site": "x"}})
        assert (r.status_code, _code(r)) == (403, "approval_required")
        r = _call(_client(cw), pid, "no_such_action", {})
        assert (r.status_code, _code(r)) == (403, "not_declared")
        assert cw.met_reads == []
        assert invoke.NEEDS_CONNECTION not in {a["detail"].get("reason") for a in cw.audits}

    def test_an_app_with_no_connection_reads_no_connection(self, cw):
        pid, _, rid = _setup(cw)
        assert _call(_client(cw), pid, "peek", {"id": rid}).status_code == 200
        assert cw.met_reads == []

    def test_each_action_of_an_app_with_a_missing_connection_is_409(self, cw):
        pid = _package(cw, manifest=NEEDS_TALLY)
        rid = _record(cw, _object(cw, pid))
        actions_of = [a["id"] for a in MANIFEST["actions"]] + ["no_such_action"]
        for action in actions_of:
            r = _call(_client(cw), pid, action, {"id": rid, "data": {"site": "x"}})
            assert r.status_code == invoke.CONNECTION_STATUS == 409, (action, r.text)
            # I9a: the detail adds the provider and the account kind, as data.
            assert r.json()["detail"] == {"code": invoke.NEEDS_CONNECTION,
                                          "message": invoke.CONNECTION_TEXT,
                                          "provider": "mcp:tally", "as": "member",
                                          "reason": "missing"}, action
        assert _record_reads(cw) == [] and cw.queries == [] and cw.aggregates == []
        assert "catalog" not in cw.log
        assert cw.met_reads == [ANA] * len(actions_of)
        assert [a["detail"]["reason"] for a in cw.audits] == [invoke.NEEDS_CONNECTION] * len(
            actions_of)
        assert {a["detail"]["outcome"] for a in cw.audits} == {"refused"}
        assert {a["detail"]["uses"] for a in cw.audits} == {None}

    def test_a_connection_that_the_caller_has_runs_the_action(self, cw):
        pid = _package(cw, manifest=NEEDS_TALLY)
        rid = _record(cw, _object(cw, pid))
        cw.met = invoke._resolve.Met(member=frozenset({"mcp:tally", "zoho"}))
        r = _call(_client(cw), pid, "peek", {"id": rid})
        assert r.status_code == 200, r.text
        # The check runs twice, so the door reads the set twice.
        assert cw.met_reads == [ANA, ANA]

    def test_each_name_must_be_met(self, cw):
        pid = _package(cw, manifest={**MANIFEST, "connections": [
            {"name": "mcp:tally", "as": "member"}, {"name": "zoho", "as": "member"}]})
        rid = _record(cw, _object(cw, pid))
        cw.met = invoke._resolve.Met(member=frozenset({"mcp:tally"}))
        r = _call(_client(cw), pid, "peek", {"id": rid})
        assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION)

    @pytest.mark.parametrize("names", ["mcp:tally", [3], None, {"mcp:tally": True}])
    def test_a_connections_value_that_is_not_a_list_of_text_fails_closed(self, cw, names):
        pid = _package(cw, manifest={**MANIFEST, "connections": names})
        rid = _record(cw, _object(cw, pid))
        cw.met = invoke._resolve.Met(member=frozenset({"mcp:tally"}))
        r = _call(_client(cw), pid, "peek", {"id": rid})
        assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION)
        assert "provider" not in r.json()["detail"]
        assert cw.met_reads == [], "a malformed value refuses with no read"

    def test_a_preview_of_an_object_action_stays_open(self, cw):
        """The IDE previews the object actions while the member connects. A
        preview of another source stays refused."""
        pid = _package(cw, manifest=NEEDS_TALLY)
        rid = _record(cw, _object(cw, pid))
        c = _client(cw)
        r = c.post(f"/studio/apps/{pid}/actions/peek?preview=1", json={"id": rid})
        assert r.status_code == 200, r.text
        r = c.post(f"/studio/apps/{pid}/actions/flow?preview=1", json={})
        assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION)
        r = c.post(f"/studio/apps/{pid}/actions/peek", json={"id": rid})
        assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION)

    def test_the_code_is_not_a_403(self):
        assert invoke.NEEDS_CONNECTION not in invoke.REFUSALS
        assert invoke.CONNECTION_STATUS == 409
        assert {"NEEDS_CONNECTION", "CONNECTION_STATUS", "CONNECTION_TEXT"} <= set(invoke.__all__)

    def test_a_viewer_is_checked_on_the_installed_version_with_its_own_set(
            self, cw, monkeypatch):
        """J2a: the manifest of a viewer is the installed version. The set is
        read for the viewer, never for the owner of the app."""
        pid = _package(cw, owner=BEN, manifest=MANIFEST)
        installed = {"manifest": NEEDS_TALLY}

        async def _installed(db: Any, *, viewer: str, app_id: str) -> Any:
            return _viewer.InstalledApp(id=app_id, version=2, manifest=installed["manifest"])

        monkeypatch.setattr(invoke, "package_host_allowed", lambda org: True)
        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        r = _call(_client(cw), pid, "find", {})
        assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION)
        assert cw.met_reads == [ANA]
        assert cw.audits[-1]["detail"]["viewer"] is True
        # A draft of the owner that names a connection does not bind a viewer.
        cw.packages[pid]["manifest"] = NEEDS_TALLY
        installed["manifest"] = MANIFEST
        cw.met_reads.clear()
        r = _call(_client(cw), pid, "find", {})
        assert r.status_code != 409 or _code(r) != invoke.NEEDS_CONNECTION
        assert cw.met_reads == []

    def test_a_viewer_org_need_needs_an_approved_org_install(self, cw, monkeypatch):
        """I9a: the installed version meets an `org` need only when the install
        is an org install and the version is `approved`."""
        pid = _package(cw, owner=BEN, manifest=MANIFEST)
        cw.met = invoke._resolve.Met(org=_ORG_ROW)
        cw.pins = _TALLY_PIN
        state: dict[str, Any] = {}

        async def _installed(db: Any, *, viewer: str, app_id: str) -> Any:
            return _viewer.InstalledApp(id=app_id, version=2, manifest=NEEDS_TALLY_ORG,
                                        **state)

        monkeypatch.setattr(invoke, "package_host_allowed", lambda org: True)
        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        for state in ({}, {"scope_kind": "org"}, {"scope_kind": "org", "review_status": "pending"},
                      {"scope_kind": "group", "review_status": "approved"},
                      {"scope_kind": "private", "review_status": "approved"}):
            r = _call(_client(cw), pid, "find", {})
            assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION), state
            assert r.json()["detail"]["provider"] == "mcp:tally", state
            assert r.json()["detail"]["as"] == "org", state
        state = {"scope_kind": "org", "review_status": "approved"}
        r = _call(_client(cw), pid, "find", {})
        assert r.status_code != 409, r.text
        # I9b-2: the pins of the installed version, read once for the approved install.
        assert cw.pin_reads[-1] == (pid, 2)
        # I9b-2: an approved install with no approval of the account, or a pin of
        # another row or another consent, says org_approval.
        for pins in ({}, {"mcp:tally": invoke._resolve.AccountPin("row-other", "consent-t")},
                     {"mcp:tally": invoke._resolve.AccountPin("row-t", "consent-old")}):
            cw.pins = pins
            r = _call(_client(cw), pid, "find", {})
            assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION), pins
            assert r.json()["detail"]["reason"] == "org_approval", pins

    def test_the_owners_draft_never_meets_an_org_need(self, cw):
        """I9a, the known limit until I9b: the draft of the owner is no install."""
        pid = _package(cw, manifest=NEEDS_TALLY_ORG)
        rid = _record(cw, _object(cw, pid))
        cw.met = invoke._resolve.Met(org=frozenset({"mcp:tally"}),
                                     member=frozenset({"mcp:tally"}))
        r = _call(_client(cw), pid, "peek", {"id": rid})
        assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION)
        assert r.json()["detail"]["as"] == "org"

    def test_i9b1_the_409_says_one_sentence_for_each_reason(self, cw, monkeypatch):
        """I9b-1: ``provider``, ``as``, ``reason`` and one sentence for each reason.
        The detail names no other member and no scope."""
        pid = _package(cw, owner=BEN, manifest=MANIFEST)
        state: dict[str, Any] = {"manifest": NEEDS_TALLY}

        async def _installed(db: Any, *, viewer: str, app_id: str) -> Any:
            return _viewer.InstalledApp(id=app_id, version=2, manifest=state["manifest"],
                                        scope_kind="org", review_status=state["review"])

        monkeypatch.setattr(invoke, "package_host_allowed", lambda org: True)
        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        scoped = {**MANIFEST, "connections": [
            {"name": "mcp:tally", "as": "member", "scopes": ["Mail.Read", "Mail.Send"]}]}
        org_scoped = {**MANIFEST, "connections": [
            {"name": "mcp:tally", "as": "org", "scopes": ["Mail.Read"]}]}
        cases = [
            (scoped, "approved", invoke._resolve.Met(), "missing", invoke.CONNECTION_TEXT),
            (scoped, "approved", invoke._resolve.Met(member={"mcp:tally": (frozenset({"Mail.Read"}),)}),
             "reconnect", "Reconnect tally: your connection does not grant what this app needs."),
            (org_scoped, "pending", invoke._resolve.Met(org={"mcp:tally": (frozenset({"Mail.Read"}),)}),
             "org_approval", "An admin must approve this app before it can use the org account."),
            # An unapproved org need hides the org rows: org_approval, even with a row that lacks scopes.
            (org_scoped, "pending", invoke._resolve.Met(org={"mcp:tally": (frozenset({"x"}),)}),
             "org_approval", "An admin must approve this app before it can use the org account."),
            (org_scoped, "pending", invoke._resolve.Met(),
             "org_approval", "An admin must approve this app before it can use the org account."),
            # An approved install whose approved org row lacks scopes: the viewer asks an admin.
            (org_scoped, "approved", invoke._resolve.Met(org=_org_row(frozenset({"x"}))),
             "reconnect", "Ask an admin to reconnect tally with the scopes this app needs."),
        ]
        cw.pins = _TALLY_PIN
        for manifest, review, met, reason, text in cases:
            state.update(manifest=manifest, review=review)
            cw.met = met
            r = _call(_client(cw), pid, "find", {})
            assert (r.status_code, _code(r)) == (409, invoke.NEEDS_CONNECTION), reason
            detail = r.json()["detail"]
            assert detail["reason"] == reason and detail["message"] == text
            assert detail["provider"] == "mcp:tally"
            assert detail["as"] == ("org" if "org" in str(manifest) else "member")
            assert "Mail" not in str(detail) and BEN not in str(detail) and ANA not in str(detail)
        state.update(manifest=scoped, review="approved")
        cw.met = invoke._resolve.Met(member={"mcp:tally": (frozenset({"Mail.Read", "Mail.Send", "x"}),)})
        assert _call(_client(cw), pid, "find", {}).status_code != 409

    def test_the_reconnect_text_of_each_account_uses_the_label(self):
        """I9b-1 review. A member reconnects its own row. An org row is an admin's."""
        assert invoke.connection_text("reconnect", "google_drive", "member") == (
            "Reconnect Google Drive: your connection does not grant what this app needs.")
        assert invoke.connection_text("reconnect", "google_drive", "org") == (
            "Ask an admin to reconnect Google Drive with the scopes this app needs.")
        assert "your connection" not in invoke.connection_text("reconnect", "zoho", "org")
        assert invoke.connection_text("reconnect", "unknown_id", "member").startswith(
            "Reconnect unknown_id:")

    def test_the_gate_off_answers_the_same_with_or_without_connections(self, monkeypatch, cw):
        """I9a: with the org off the list, `connections` (any form, any `as`)
        change nothing, so the status and the record data equal those of an app with none."""
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
        plain = _package(cw, manifest=MANIFEST)
        named = _package(cw, manifest={**MANIFEST, "connections": [
            {"name": "mcp:tally", "as": "member"}, "zoho", {"name": "github", "as": "org"}]})
        rid = _record(cw, _object(cw, plain))
        rid2 = _record(cw, _object(cw, named))
        a = _call(_client(cw), plain, "peek", {"id": rid})
        b = _call(_client(cw), named, "peek", {"id": rid2})
        assert (a.status_code, b.status_code) == (200, 200)
        assert a.json()["record"]["data"] == b.json()["record"]["data"]
        assert cw.met_reads == []

    def test_the_door_and_the_resolve_share_one_rule(self):
        """``_needs_connection`` asks ``resolve.first_unmet_need`` and
        ``resolve.met_connections``, and keeps no copy of either."""
        import ast
        import inspect

        src = inspect.getsource(invoke._needs_connection).replace("\r\n", "\n")
        named = {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
        assert {"connection_names", "first_unmet_need", "met_connections"} <= named
        assert "integration_connections" not in inspect.getsource(invoke)


def _fail_of(status: int) -> invoke._Fail:
    from fastapi import HTTPException
    return invoke._Fail("refused", "x", HTTPException(status_code=status, detail={"code": "x"}))


@pytest.mark.parametrize(("status", "closes"), [
    (503, False), (500, False), (429, False), (422, True), (409, True), (404, True)])
def test_a_spend_that_failed_closes_the_request_only_for_a_refusal_that_stays(status, closes) -> None:
    """Task 5937. A busy store (503) leaves the request approved for "Try
    again". A rule refusal (422) closes it, so the next try opens a new card."""
    out = invoke._Outcome(action="add", fail=_fail_of(status))
    assert invoke._closes_request(out) is closes


def test_a_missing_record_closes_the_request_and_no_failure_does_not() -> None:
    assert invoke._closes_request(invoke._Outcome(action="add", missing=True)) is True
    assert invoke._closes_request(invoke._Outcome(action="add")) is False


def test_a_closed_unrun_request_reads_refused_and_never_done() -> None:
    """Task 5937. Approved and completed is ``done`` only when the write ran.
    A request that closed on a refused write is ``refused``, so no card shows
    a green Done and no resend answers that the change was saved."""
    row = SimpleNamespace(decision="approve", status="completed", live=True, unrun=True)
    assert app_requests._state(row) == "refused"
    assert app_requests._state(SimpleNamespace(decision="approve", status="completed",
                                               live=True, unrun=False)) == "done"
    assert "refused" in request_store.REFUSALS
    code = invoke.SPEND_REFUSALS["refused"][1]
    assert code != "request_spent"
    from acb_skills import studio_tools
    assert code in studio_tools.WRITE_REFUSALS
    assert "saved the change" not in studio_tools.WRITE_REFUSALS[code]


# ── SHARE-1a: the write of a viewer ────────────────────────────────────────


def _refusal(uses: str, cls: str, **over: Any) -> str | None:
    base = {"direct": True, "viewer": True, "writes": True, "documents": True, "logic": True}
    ref = parse_uses(uses)
    assert ref is not None
    return invoke.refusal_for(ref, cls, **{**base, **over})


def test_only_an_object_write_of_a_role_opens_for_a_viewer():
    """SHARE-1a opened the direct write. SHARE-1c-1 changed this test on purpose: an ask
    and a spend (``delegated``) of such a write open too, and a call that is neither says
    ``approval_required``, because the role does write. Mutation: drop ``writes``,
    ``preview`` or the executor test of ``refusal_for``, and a case below goes red."""
    for verb in ("create", "update", "delete"):
        uses = f"object:visit.{verb}"
        for proof in ({"direct": True}, {"direct": False, "delegated": True}):
            assert _refusal(uses, "B", **proof) is None, (verb, proof)
            for closed in ({"writes": False}, {"preview": True}):
                assert _refusal(uses, "B", **proof, **closed) == "read_only", (verb, proof, closed)
        assert _refusal(uses, "B", direct=False) == "approval_required"
        assert _refusal(uses, "B", direct=False, writes=False) == "read_only"
        # Task 7267: a preview with no proof and no ask, with a role and without one.
        for writes in (True, False):
            assert _refusal(uses, "B", direct=False, preview=True, writes=writes) == "read_only"
        assert _refusal(uses, "X") == "class_x"
    # No other class B or C action opens, whatever the role writes.
    for uses in ("object:visit.render", "logic:post_entry", "knowledge.propose"):
        for proof in ({"direct": True}, {"direct": False, "delegated": True}, {"direct": False}):
            assert _refusal(uses, "B", **proof) == "read_only", (uses, proof)


def test_the_text_of_no_access_names_nothing_and_fits_the_chat():
    """SHARE-1c-1. The chat tools cut a message of the door at 160 characters. An
    append-only object and an object of a logic module left the one text on purpose
    (review): no role opens them, so the text blames no access. Each still names no
    module, no object and no parent."""
    for text in (invoke.NO_ACCESS_TEXT, invoke.APPEND_ONLY_TEXT, invoke.WRITER_ONLY_TEXT):
        assert len(text) <= 160 and "`" not in text and "role" not in text.lower()
    line = invoke._Line("t" * 48, "task", 200, None, {})
    for exc, want in (
            (objects_store.AppendOnly("Records of `job` are append-only."), invoke.APPEND_ONLY_TEXT),
            (objects_store.WriterOnly("Only the logic module `x` writes records of `slip`."),
             invoke.WRITER_ONLY_TEXT)):
        assert "access" not in want.lower()
        for at in (None, line):
            out = invoke._Outcome(action="add")
            assert invoke._chat_write_error(out, exc, at) and out.fail is not None
            said = out.fail.error.detail
            assert (out.fail.reason, said["message"]) == ("access_denied", invoke._at(at, want))
            assert len(said["message"]) <= 160 and "`x`" not in str(said) and "job" not in str(said)
    seen = set()
    for exc in (objects_store.AccessDenied("Your roles cannot set `salary` of `slip`."),
                objects_store.ParentDenied("job", "Field `job` names no `job` record.")):
        for line in (None, invoke._Line("tasks", "task", 2, None, {})):
            out = invoke._Outcome(action="add")
            assert invoke._chat_write_error(out, exc, line) and out.fail is not None
            seen.add((out.fail.reason, json.dumps(out.fail.error.detail, sort_keys=True)))
    assert len(seen) == 1 and "slip" not in str(seen) and "job" not in str(seen)


def test_the_flag_reaches_the_first_check_and_the_role_picks_the_verb(monkeypatch):
    """The door asks ``package_host.viewer.may_write`` with the viewer of the one
    helper. With the flag off, that viewer has no installed access."""
    app = _viewer.InstalledApp(
        id="p1", version=1, roles=frozenset({"+editor"}),
        manifest={"objects": [{"name": "visit", "fields": []}]})
    for listed, want in (("", False), ("o2", False), ("o1", True), ("*", True)):
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", listed)
        got = invoke._row_viewer("ana@x.test", app, "o1")
        assert _viewer.may_write(got, "visit") is want
        # The owner and a call with no package never get a role.
        assert invoke._row_viewer("ana@x.test") == Viewer("ana@x.test")


def test_a_save_of_a_viewer_names_installed_keys_only():
    from datetime import UTC, datetime

    now = datetime(2026, 1, 1, tzinfo=UTC)
    obj = objects_store.StudioObject(
        "o1", "p1", "job", None, "ben@x.test", now, now,
        (FieldSpec(key="title", type="text"), FieldSpec(key="cost", type="number"),
         FieldSpec(key="tasks", type="relation", to="task", lines="job"),
         FieldSpec(key="newer", type="relation", to="part", lines="job")))
    app = _viewer.InstalledApp(id="p1", version=1, manifest={"objects": [
        {"name": "job", "fields": [{"key": "title"}, {"key": "tasks"}]},
        {"name": "task", "fields": [{"key": "text"}]}]})
    line = {"data": {"text": "a"}}
    good = invoke._installed_save(app, "create", obj, {"data": {"title": "t", "tasks": [line]}})
    assert not isinstance(good, invoke._Fail) and len(good[1]) == 1
    said = set()
    for data in ({"cost": 1}, {"ghost": 1}, {"newer": [line]}, {"newer": "x"},
                 {"tasks": [{"data": {"cost": 1}}]}):
        bad = invoke._installed_save(app, "create", obj, {"data": data})
        assert isinstance(bad, invoke._Fail), data
        said.add(json.dumps(bad.error.detail, sort_keys=True))
    assert len(said) == 1 and invoke.NOT_INSTALLED_TEXT in said.pop()
    assert invoke._installed_save(app, "delete", obj, {"id": "r1"}) == (None, [])


def test_a_form_submit_of_a_viewer_that_wrote_emits_and_a_read_does_not():
    """SHARE-1a: a submit that a role gave starts the same workflows as one of the
    owner. The class comes from the check, and a read has the class A."""
    rec = SimpleNamespace(id="r1")
    for cls, want in (("B", True), ("C", True), ("A", False), (None, False)):
        out = invoke._Outcome(action="add", form_view="new", viewer=True, cls=cls,
                              record=rec)  # type: ignore[arg-type]
        assert invoke._submitted(out) is want, cls
