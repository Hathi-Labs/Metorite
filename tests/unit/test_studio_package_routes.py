"""The package routes of AI Studio — the hermetic half (STU-A5).

Spec: ``project-docs/specs/ai_studio.md`` §14 A5. Code:
``gateway/routes/studio/packages.py`` over the package store (A3 and A4) and
the object store (C1 and the sync of A5). The R8 half, on a real Postgres, is
``test_studio_package_routes_r8.py``. It proves the walls of the member and
the org, the rows, and the locks.

Here the handlers run on a fake world. The fake session keeps the packages,
the versions and the objects in memory. It filters each read on the bound org
and the member, and it rolls the world back when a request fails, as
``tenant_session`` does. The store functions that the routes call are
replaced by small fakes, but the checks of the manifest and of the notes are
the real ones (``check_manifest`` and ``_check_publishable``).

This file proves:

- the switch: each of the six routes answers 404 for an org outside
  ``STUDIO_ORGS``, and reads no byte and opens no session;
- the org and the member come from the session, never from the body;
- the order of the checks: the switch, the id, the body cap, the owner, then
  the parse, and the catalog before the store session;
- the answers: 201, 409 ``package_exists`` and ``package_limit``, 413, 422,
  503 ``catalog_unavailable`` and ``store_busy``;
- a publish runs ``sync_objects`` after ``publish_version`` on the manifest
  of the new version, and a refusal of the sync leaves no version row;
- the audit rows of a create and of a sync that changed rows;
- the fences: the switch is the first line of each handler, ``packages.py``
  runs no SQL, a sync follows each publish or rollback, and ``define_object``
  has one caller.

**The mutations (R7).** Each was run on 2026-11-03. The list and the red tests
are in the build report, and the R8 half holds the ones that need a database.

* M1. Drop the switch check from ``list_packages``.
  ``test_a_org_outside_the_switch_is_404_on_each_route`` and
  ``test_each_handler_checks_the_switch_first`` go red.
* M2. Drop the ``sync_objects`` call from ``publish``.
  ``test_a_publish_syncs_the_objects_of_the_new_version`` and
  ``test_each_publish_or_rollback_is_followed_by_a_sync`` go red.
* M3. Call ``sync_objects`` before ``publish_version``.
  ``test_each_publish_or_rollback_is_followed_by_a_sync`` and
  ``test_a_publish_syncs_the_objects_of_the_new_version`` go red.
* M5. Swallow ``ObjectsOutOfSync`` in ``publish``.
  ``test_a_refused_sync_is_409_and_leaves_no_version`` goes red.
* M6. Pass an empty catalog to ``publish_version``.
  ``test_the_catalog_is_passed_to_the_publish`` goes red.
* M7. Use ``record_app_audit`` in place of ``record_app_audit_bound``.
  ``test_the_audit_rows_use_the_bound_writer`` goes red.
* M8. Read the body before the switch in ``create_package``.
  ``test_a_org_outside_the_switch_is_404_on_each_route`` goes red.
* M9. Take the owner from the body.
  ``test_a_body_cannot_name_the_owner_or_the_org`` goes red.
* M11. Drop the ``_BOUND_ORG`` bind from the subquery of ``_LIST_FIELDS_SQL``,
  from ``_LIST_OBJECTS_SQL`` or from ``_SUMMARY_SQL``.
  ``test_each_store_statement_of_a5_binds_the_org_in_each_select`` goes red.
  The R8 half stays green, because RLS hides the missing bind.
"""

from __future__ import annotations

import ast
import copy
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.studio import actions, packages
from gateway.studio import objects_store
from gateway.studio import packages_store as store

from tests.unit import _r8_lists as r8_lists

ORG = str(uuid.uuid4())
OTHER = str(uuid.uuid4())
ANA = "ana@example.test"
BEN = "ben@example.test"
NOT_FOUND = {"detail": "Not found"}
_ROOT = Path(__file__).resolve().parents[2]
_PACKAGES_PY = _ROOT / "apps/services/gateway/gateway/routes/studio/packages.py"


# ── The fake world ─────────────────────────────────────────────────────────


class _DB:
    def __init__(self, world: Any, org: str | None) -> None:
        assert org, "a store session opened with no bound org"
        self.world = world
        self.org = org

    async def execute(self, stmt: Any, _params: Any = None) -> None:
        assert str(stmt) == store._WRITE_BOUNDS_SQL, "a write reached the fake session"

    def mine(self, member: str, pid: str) -> dict[str, Any] | None:
        row = self.world.packages.get(pid)
        if row and row["org"] == self.org and row["owner"] == member.strip().lower():
            return row
        return None


def _package(row: dict[str, Any]) -> store.Package:
    return store.Package(
        id=row["id"], slug=row["slug"], name=row["manifest"]["name"],
        description=row["manifest"]["purpose"], owner_email=row["owner"],
        visibility="private", status=row["status"], manifest=copy.deepcopy(row["manifest"]),
        live_version=row["live_version"], created_at=row["created"], updated_at=row["updated"])


def _version(app: str, row: dict[str, Any], *, manifest: bool = True) -> store.PackageVersion:
    return store.PackageVersion(
        package_id=app, version=row["version"],
        manifest=copy.deepcopy(row["manifest"]) if manifest else None,
        bundle_sha256=row["sha"], release_notes=row["notes"], published_by=row["by"],
        published_at=row["at"], review_status="auto")


@pytest.fixture
def world(monkeypatch):  # noqa: C901 - one fake world, many small fakes
    w = SimpleNamespace(
        packages={}, versions=[], objects={}, org=None, log=[], sessions=0, audits=[],
        sync_calls=[], sync_error=None, catalog_fail=False, catalog_ids=["x"],
        publish_catalogs=[], version_reads=[], expected=[], authors=[], held=[],
        held_asks=[],
        clock=datetime(2026, 11, 3, tzinfo=UTC))

    def tick() -> datetime:
        w.clock += timedelta(seconds=1)
        return w.clock

    @asynccontextmanager
    async def _session(*args: Any):
        w.sessions += 1
        w.log.append("store-open")
        snapshot = copy.deepcopy((w.packages, w.versions, w.objects))
        try:
            yield _DB(w, w.org)
        except BaseException:
            w.packages, w.versions, w.objects = snapshot
            raise
        finally:
            w.log.append("store-close")

    async def get_package(db, member, pid, *, for_update=False):
        row = db.mine(member, pid)
        return None if row is None else _package(row)

    async def list_summaries(db, member):
        rows = [r for r in w.packages.values()
                if r["org"] == db.org and r["owner"] == member.strip().lower()]
        return [store.PackageSummary(
            id=r["id"], slug=r["slug"], name=r["manifest"]["name"],
            description=r["manifest"]["purpose"], status=r["status"],
            live_version=r["live_version"], created_at=r["created"], updated_at=r["updated"],
            manifest_id=r["manifest"]["id"]) for r in rows]

    async def create_package(db, member, manifest, *, author, open_keys=None):
        # STU-LAND (task 5554): the route passes the flags of the session org (``_dark_keys_open``).
        store.dark_key_errors(manifest, None, open_keys)
        # G17: the author is the session member, or Mira on a chat stamp. Never a body field.
        assert author in (store.member_author(member), store.MIRA_AUTHOR)
        w.authors.append(("create", author))
        store.check_manifest(manifest)
        pid = str(uuid.uuid4())
        now = tick()
        w.packages[pid] = {
            "id": pid, "org": db.org, "owner": member.strip().lower(), "status": "draft",
            "slug": f"{manifest['id']}-{pid[:8]}", "manifest": copy.deepcopy(manifest),
            "live_version": None, "created": now, "updated": now}
        return _package(w.packages[pid])

    async def update_manifest(db, member, pid, manifest, *, author, expected_hash=None, open_keys=None):
        # G17: the author is the session member, or Mira on a chat stamp. Never a body field.
        assert author in (store.member_author(member), store.MIRA_AUTHOR)
        w.authors.append(("save", author))
        row = db.mine(member, pid)
        store.check_manifest(manifest)
        if row is None:
            return None
        store._expect(row["manifest"], expected_hash)  # the real compare of the store
        if row["manifest"]["id"] != manifest["id"]:
            raise store.PackageStoreError(store.ID_FIXED, [
                store.ManifestError(path="$.id", message=store.ID_FIXED)])
        row["manifest"] = copy.deepcopy(manifest)
        row["updated"] = tick()
        return _package(row)

    async def publish_version(db, member, pid, notes, *, catalog, expected_hash=None,
                              files_expected_hash=None, studio_held=None, via=""):
        w.log.append("publish")
        w.publish_catalogs.append(dict(catalog))
        w.expected.append(expected_hash)
        w.held.append((files_expected_hash, studio_held))
        row = db.mine(member, pid)
        if row is None:
            return None
        note = store._notes(notes)
        store._expect(row["manifest"], expected_hash)
        if row.get("files") and files_expected_hash is None:  # G8b review, P2
            raise store.DraftFilesUnnamed(store.DRAFT_FILES_UNNAMED_TEXT)
        encoded = store._check_publishable(row["manifest"], catalog, str(row["id"]))
        number = 1 + max((v["version"] for v in w.versions if v["app"] == pid), default=0)
        entry = {"app": pid, "version": number, "manifest": copy.deepcopy(row["manifest"]),
                 "sha": store._sha256(encoded), "notes": note, "by": member, "at": tick()}
        w.versions.append(entry)
        row["status"], row["live_version"] = "live", number
        return _version(pid, entry)

    async def list_versions(db, member, pid, *, limit=100, before=None):
        w.version_reads.append((limit, before))
        if db.mine(member, pid) is None:
            return []
        rows = sorted((v for v in w.versions if v["app"] == pid
                       and (before is None or v["version"] < before)),
                      key=lambda v: -v["version"])
        return [_version(pid, v, manifest=False) for v in rows[:limit]]

    async def get_version(db, member, pid, version):
        if db.mine(member, pid) is None:
            return None
        found = [v for v in w.versions if v["app"] == pid and v["version"] == version]
        return _version(pid, found[0]) if found else None

    async def sync_objects(db, actor, *, package_id, objects, reads, held, exports=None, edits):
        assert edits is False  # STU-MCP S3h: STUDIO_DATA_MIGRATE_ORGS is off by default.
        w.log.append("sync")
        w.sync_calls.append({"actor": actor, "package_id": package_id,
                             "objects": copy.deepcopy(objects)})
        if w.sync_error is not None:
            raise w.sync_error
        have = w.objects.setdefault(package_id, {})
        made = tuple(o["name"] for o in objects if o["name"] not in have)
        for o in objects:
            have[o["name"]] = o
        return objects_store.SyncResult(objects_created=made)

    async def list_objects(db, package_id):
        now = w.clock
        return [objects_store.StudioObject(
            id=str(uuid.uuid4()), package_id=package_id, name=o["name"], label=o.get("label"),
            created_by=ANA, created_at=now, updated_at=now,
            fields=tuple(objects_store.parse_field_spec(f) for f in o.get("fields", [])))
            for o in w.objects.get(package_id, {}).values()]

    async def catalog_rows(**_k):
        w.log.append("catalog")
        if w.catalog_fail:
            raise RuntimeError("the catalog is down")
        return [{"id": i, "class": "A"} for i in w.catalog_ids]

    async def version_files_sha256(db: Any, member: str, pid: str, version: int) -> Any:
        return None  # a version with no files

    async def audit(**kw: Any) -> None:
        w.audits.append(kw)

    async def holding(members: Any, org: str) -> dict[str, bool]:
        # G8b: the publish asks the resolver before its session (J7a).
        w.log.append("held")
        asked = [str(m).strip().lower() for m in members]
        w.held_asks.append((asked, org, w.sessions))
        return {who: True for who in asked}

    monkeypatch.setattr(packages, "_tenant_session", _session)
    monkeypatch.setattr(packages, "record_app_audit_bound", audit)
    monkeypatch.setattr(packages, "members_holding_studio", holding)
    monkeypatch.setattr(actions, "catalog_rows", catalog_rows)
    for name, fn in (("get_package", get_package), ("list_summaries", list_summaries),
                     ("create_package", create_package), ("update_manifest", update_manifest),
                     ("publish_version", publish_version), ("list_versions", list_versions),
                     ("get_version", get_version),
                     ("version_files_sha256", version_files_sha256)):
        monkeypatch.setattr(store, name, fn)
    monkeypatch.setattr(objects_store, "sync_objects", sync_objects)
    monkeypatch.setattr(objects_store, "list_objects", list_objects)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    return w


def _client(world: Any, org: str | None = ORG, email: str = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        world.org = org
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=org)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


_FIELDS = [
    {"key": "site", "type": "text"},
    {"key": "status", "type": "select", "options": ["planned", "done"], "hot": True},
]


def _manifest(mid: str = "visits", **extra: Any) -> dict[str, Any]:
    return {"studio": 1, "id": mid, "name": "Visits", "purpose": "Track install visits.",
            "objects": [{"name": "visit", "fields": _FIELDS}],
            "actions": [{"id": "peek", "uses": "object:visit.get"}], **extra}


def _create(c: TestClient, manifest: dict[str, Any] | None = None) -> str:
    r = c.post("/studio/packages", json=manifest or _manifest())
    assert r.status_code == 201, r.text
    return str(r.json()["package"]["id"])


def _done(manifest: dict[str, Any]) -> dict[str, Any]:
    """What a draft save stores: the manifest with the record actions of its objects (STU-G3c)."""
    from acb_skills.studio_tools import complete_record_actions

    return complete_record_actions(manifest)[0]


_JSON = {"content-type": "application/json"}
_BAD = b"{not json"


def _six(c: TestClient, pid: str, body: bytes = _BAD) -> list[Any]:
    """One call of each route, with *body* where a route reads one."""
    return [
        c.post("/studio/packages", content=body, headers=_JSON),
        c.get("/studio/packages"),
        c.get(f"/studio/packages/{pid}"),
        c.put(f"/studio/packages/{pid}/draft", content=body, headers=_JSON),
        c.post(f"/studio/packages/{pid}/versions", content=body, headers=_JSON),
        c.get(f"/studio/packages/{pid}/versions"),
    ]


# ── The switch ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", ["", "other-org-id", f"{OTHER}"],
                         ids=["empty", "a-word", "other-org-id"])
def test_a_org_outside_the_switch_is_404_on_each_route(world, monkeypatch, value):
    pid = _create(_client(world))
    monkeypatch.setattr(get_settings(), "studio_orgs", value)
    opened = world.sessions
    answers = _six(_client(world), pid)
    assert [r.status_code for r in answers] == [404] * 6
    assert all(r.json() == NOT_FOUND for r in answers)
    # A body that is not JSON would be 422 if a route read it first.
    assert world.sessions == opened
    assert world.audits == world.audits[:1]


def test_a_listed_org_and_star_are_served(world, monkeypatch):
    for value in (ORG, f"x, {ORG.upper()} ,y", "*"):
        monkeypatch.setattr(get_settings(), "studio_orgs", value)
        assert _client(world).get("/studio/packages").status_code == 200


def test_an_empty_switch_is_the_default_off(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert _client(world).post("/studio/packages", json=_manifest()).status_code == 404
    assert world.packages == {}


# ── Create ─────────────────────────────────────────────────────────────────


def test_a_create_makes_a_private_draft_of_the_caller(world):
    r = _client(world).post("/studio/packages", json=_manifest())
    assert r.status_code == 201, r.text
    got = r.json()["package"]
    assert (got["name"], got["status"], got["visibility"], got["live_version"]) == (
        "Visits", "draft", "private", None)
    assert got["manifest"] == _manifest()
    row = world.packages[got["id"]]
    assert (row["org"], row["owner"]) == (ORG, ANA)


def test_a_body_cannot_name_the_owner_or_the_org(world):
    c = _client(world, email=BEN)
    # A manifest has no such key, so A2 refuses it, and nothing is written.
    r = c.post("/studio/packages", json=_manifest(owner_email=ANA, organization_id=OTHER))
    assert r.status_code == 422
    assert world.packages == {}
    pid = _create(c)
    r = c.post(f"/studio/packages/{pid}/versions",
               json={"notes": "n", "owner_email": ANA, "organization_id": OTHER})
    assert r.status_code == 201, r.text
    assert world.versions[0]["by"] == BEN
    assert world.packages[pid]["owner"] == BEN and world.packages[pid]["org"] == ORG
    assert world.sync_calls[0]["actor"] == BEN


def test_a_create_audits_the_op_a_hash_and_a_size_and_no_manifest(world):
    pid = _create(_client(world))
    assert len(world.audits) == 1
    audit = world.audits[0]
    assert (audit["app_id"], audit["user_email"], audit["kind"]) == (pid, ANA, "action")
    detail = audit["detail"]
    assert detail["op"] == "package.create"
    assert re.fullmatch(r"[0-9a-f]{64}", detail["sha256"]) and detail["bytes"] > 100
    assert "Track install visits" not in str(detail)
    assert "via" not in detail, "a person made it"


async def test_a_create_by_an_outside_agent_names_it_in_the_audit_row(world):
    """USG-2: ``app_made`` of the usage totals leaves out an app with ``via``."""
    user = SimpleNamespace(email=ANA, agent=SimpleNamespace(actor_via="mcp:assistant.example"),
                           run_agent=None)
    await packages._audit_create(user, SimpleNamespace(id="p"), "{}")
    assert world.audits[0]["detail"]["via"] == "mcp:assistant.example"


async def test_a_create_by_a_dispatched_run_names_its_agent_in_the_audit_row(world):
    """USG-3: the agent of a Projects run is not a person, so ``app_made`` leaves it out."""
    user = SimpleNamespace(email=ANA, agent=None, run_agent="builder")
    await packages._audit_create(user, SimpleNamespace(id="p"), "{}")
    assert world.audits[0]["detail"]["via"] == "dispatch:builder"


def test_the_same_manifest_id_twice_is_409_with_the_first_id(world):
    c = _client(world)
    first = _create(c)
    r = c.post("/studio/packages", json=_manifest())
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "package_exists"
    assert r.json()["detail"]["package_id"] == first
    assert len(world.packages) == 1


def test_another_member_can_use_the_same_manifest_id(world):
    _create(_client(world))
    assert _client(world, email=BEN).post("/studio/packages", json=_manifest()).status_code == 201
    assert _client(world, org=OTHER).post("/studio/packages", json=_manifest()).status_code == 201


def test_a_member_holds_at_most_100_packages(world):
    c = _client(world)
    for i in range(packages.MAX_PACKAGES_PER_MEMBER):
        _create(c, _manifest(f"app-{i}"))
    r = c.post("/studio/packages", json=_manifest("one-more"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "package_limit"
    assert len(world.packages) == 100
    # Another member is not counted.
    assert _client(world, email=BEN).post("/studio/packages", json=_manifest()).status_code == 201


def test_a_manifest_that_a2_refuses_is_422_with_paths(world):
    bad = _manifest()
    bad["objects"][0]["fields"] = [{"key": "Bad Key", "type": "nope"}]
    r = _client(world).post("/studio/packages", json=bad)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["message"] and detail["errors"]
    assert all({"path", "message"} == set(e) for e in detail["errors"])
    assert world.packages == {}
    assert world.audits == []


def test_the_errors_of_a_422_are_at_most_25(world):
    bad = _manifest()
    bad["objects"] = [{"name": f"o{i}", "fields": [{"key": "Bad", "type": "nope"}]}
                      for i in range(40)]
    r = _client(world).post("/studio/packages", json=bad)
    assert r.status_code == 422
    assert 0 < len(r.json()["detail"]["errors"]) <= packages.MAX_PROBLEMS


@pytest.mark.parametrize("body", [b"", b"{not json", b"[]", b"null", b'"text"', b"12"])
def test_a_body_that_is_not_a_json_object_is_422(world, body):
    r = _client(world).post("/studio/packages", content=body, headers=_JSON)
    assert r.status_code == 422, r.text
    assert world.packages == {}


def test_a_body_past_the_cap_is_413_and_opens_no_session(world):
    r = _client(world).post("/studio/packages", content=b"x" * (packages.MAX_BODY_BYTES + 1),
                            headers=_JSON)
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "body_too_large"
    assert world.sessions == 0


def test_a_body_at_the_cap_is_read(world):
    r = _client(world).post("/studio/packages", content=b" " * packages.MAX_BODY_BYTES,
                            headers=_JSON)
    assert r.status_code == 422  # read in full, and it is not a JSON object


@pytest.mark.parametrize("depth", [1500, 150_000])
def test_a_body_nested_too_deep_is_422_never_500(world, depth):
    body = ('{"studio": 1, "id": "deep", "name": "D", "purpose": "p", "objects": '
            + "[" * depth + "]" * depth + "}")
    r = _client(world).post("/studio/packages", content=body, headers=_JSON)
    assert r.status_code == 422, r.text[:200]
    assert world.packages == {}


# ── List and get ───────────────────────────────────────────────────────────


def test_the_list_holds_the_caller_only_and_no_manifest(world):
    a1, a2 = _create(_client(world), _manifest("one")), _create(_client(world), _manifest("two"))
    _create(_client(world, email=BEN), _manifest("bens"))
    _create(_client(world, org=OTHER), _manifest("theirs"))
    got = _client(world).get("/studio/packages").json()["packages"]
    assert sorted(p["id"] for p in got) == sorted([a1, a2])
    assert all("manifest" not in p for p in got)
    assert {p["manifest_id"] for p in got} == {"one", "two"}


def test_a_get_returns_the_manifest_and_the_object_rows(world):
    c = _client(world)
    pid = _create(c)
    c.post(f"/studio/packages/{pid}/versions", json={})
    got = c.get(f"/studio/packages/{pid}").json()
    assert got["package"]["manifest"] == _manifest()
    assert [o["name"] for o in got["objects"]] == ["visit"]
    assert [f["key"] for f in got["objects"][0]["fields"]] == ["site", "status"]
    assert got["objects"][0]["rules"] == []


def test_a_get_returns_the_parts_of_the_new_field_types(world):
    """STU-C14 P0: `_object_out` dropped `min`, `max`, `units` and `format`, so an installed
    app drew an empty unit picker and refused a rating above 5.

    Mutation: drop the four keys from `_object_out`. This test turns red.
    """
    fields = [
        {"key": "load", "type": "quantity", "units": ["kg", "t"]},
        {"key": "score", "type": "rating", "min": 0, "max": 10},
        {"key": "serial", "type": "barcode", "format": "ean13"},
        {"key": "site", "type": "text"},
    ]
    manifest = _manifest()
    manifest["objects"] = [{"name": "visit", "fields": fields}]
    c = _client(world)
    pid = _create(c, manifest)
    assert c.post(f"/studio/packages/{pid}/versions", json={}).status_code == 201
    out = {f["key"]: f for f in c.get(f"/studio/packages/{pid}").json()["objects"][0]["fields"]}
    assert out["load"]["units"] == ["kg", "t"]
    assert (out["score"]["min"], out["score"]["max"]) == (0, 10)
    assert out["serial"]["format"] == "ean13"
    assert out["site"]["units"] is None and out["site"]["format"] is None


def test_a_get_gives_the_hash_of_the_draft_that_a_save_needs(world):
    """STU-G3a fix 1 (the IDE puts ``based_on`` in the page facts). The GET answer holds
    ``manifest_hash``: the one hash of the stored draft. A save changes it, and the list holds none.

    Mutation 1: drop ``manifest_hash`` from ``_package_out``. This test turns red.
    Mutation 2: hash the request body and not the stored draft. The second assert turns red.
    """
    from acb_common.studio_manifest import manifest_hash

    c = _client(world)
    pid = _create(c)
    first = c.get(f"/studio/packages/{pid}").json()["package"]
    assert first["manifest_hash"] == manifest_hash(first["manifest"])
    changed = _manifest()
    changed["name"] = "Renamed"
    assert c.put(f"/studio/packages/{pid}/draft?based_on={first['manifest_hash']}", json=changed).status_code == 200
    second = c.get(f"/studio/packages/{pid}").json()["package"]
    assert second["manifest_hash"] == manifest_hash(_done(changed)) != first["manifest_hash"]
    assert all("manifest_hash" not in p for p in c.get("/studio/packages").json()["packages"])


@pytest.mark.parametrize("org,email", [(ORG, BEN), (OTHER, ANA)],
                         ids=["same-org-other-member", "other-org"])
def test_a_package_of_another_member_or_org_is_404_on_each_route(world, org, email):
    theirs = _create(_client(world, org=org, email=email))
    before = copy.deepcopy(world.packages[theirs])
    c = _client(world)
    # A body that is not JSON: a 422 here would tell a stranger that the package exists.
    answers = _six(c, theirs)[2:]
    assert [r.status_code for r in answers] == [404] * 4
    assert all(r.json() == NOT_FOUND for r in answers)
    assert c.get("/studio/packages").json()["packages"] == []
    assert world.packages[theirs] == before
    assert world.versions == [] and world.sync_calls == []


@pytest.mark.parametrize("bad", ["not-a-uuid", "123", "00000000-0000-0000-0000-00000000000", "%20"])
def test_a_bad_id_is_404_not_422(world, bad):
    c = _client(world)
    assert c.get(f"/studio/packages/{bad}").status_code == 404
    assert c.get(f"/studio/packages/{bad}/versions").status_code == 404
    assert c.put(f"/studio/packages/{bad}/draft", json=_manifest()).status_code == 404
    assert c.post(f"/studio/packages/{bad}/versions", json={}).status_code == 404


def test_an_answer_names_no_owner(world):
    c = _client(world)
    pid = _create(c)
    c.post(f"/studio/packages/{pid}/versions", json={})
    for r in (c.get("/studio/packages"), c.get(f"/studio/packages/{pid}"),
              c.get(f"/studio/packages/{pid}/versions")):
        assert "owner_email" not in r.text and "organization_id" not in r.text


# ── The draft ──────────────────────────────────────────────────────────────


def test_a_draft_save_replaces_the_manifest_and_writes_no_object(world):
    c = _client(world)
    pid = _create(c)
    changed = _manifest(actions=[{"id": "peek", "uses": "object:visit.get"},
                                 {"id": "find", "uses": "object:visit.list"}])
    r = c.put(f"/studio/packages/{pid}/draft", json=changed)
    assert r.status_code == 200, r.text
    assert world.packages[pid]["manifest"] == _done(changed)
    assert world.sync_calls == [] and world.objects == {} and world.versions == []
    # A draft save writes no audit row.
    assert len(world.audits) == 1


@pytest.mark.parametrize(("stamp", "mira"), [
    (None, False), ("chat:studio", True), (" Chat:Studio ", True), ("chat studio!", False),
    ("web", False), ("x" * 80, False)])
def test_the_author_of_a_draft_write_follows_the_bound_stamp(world, stamp, mira):
    """G17 review P1. ``capture_actor_via`` binds ``X-Actor-Via``. A ``chat:``
    stamp makes Mira the author of the create and the save. No stamp, or a
    malformed one, keeps the session member. The member argument is the
    session member in each case. Mutation: drop the dependency on a route,
    or read the raw header -> red."""
    c = _client(world)
    headers = {} if stamp is None else {"X-Actor-Via": stamp}
    r = c.post("/studio/packages", json=_manifest(), headers=headers)
    assert r.status_code == 201, r.text
    pid = str(r.json()["package"]["id"])
    assert c.put(f"/studio/packages/{pid}/draft", json=_manifest(name="Two"),
                 headers=headers).status_code == 200
    want = store.MIRA_AUTHOR if mira else store.member_author(ANA)
    assert world.authors == [("create", want), ("save", want)]


def test_a_draft_with_a_new_manifest_id_is_422(world):
    c = _client(world)
    pid = _create(c)
    r = c.put(f"/studio/packages/{pid}/draft", json=_manifest("renamed"))
    assert r.status_code == 422
    assert r.json()["detail"]["errors"][0]["path"] == "$.id"
    assert world.packages[pid]["manifest"]["id"] == "visits"


def test_a_bad_draft_keeps_the_old_one(world):
    c = _client(world)
    pid = _create(c)
    bad = _manifest()
    bad["objects"][0]["fields"] = [{"key": "x", "type": "nope"}]
    assert c.put(f"/studio/packages/{pid}/draft", json=bad).status_code == 422
    assert world.packages[pid]["manifest"] == _manifest()


def test_a_non_owner_is_404_before_the_body_is_parsed(world):
    pid = _create(_client(world))
    stranger = _client(world, email=BEN)
    # An invalid body would be 422 if the parse came before the owner read.
    r = stranger.put(f"/studio/packages/{pid}/draft", content=_BAD, headers=_JSON)
    assert r.status_code == 404
    assert _client(world).put(f"/studio/packages/{pid}/draft", content=_BAD,
                              headers=_JSON).status_code == 422


def test_a_file_body_past_the_cap_is_413_with_its_own_sentence(world):
    """G8a. ``PUT .../files`` keeps the code ``body_too_large`` and gives a
    sentence about files, not the manifest sentence. No session opens."""
    pid = _create(_client(world))
    opened = world.sessions
    r = _client(world).put(f"/studio/packages/{pid}/files",
                           content=b"x" * (packages.MAX_FILES_BODY_BYTES + 1), headers=_JSON)
    assert r.status_code == 413, r.text
    assert r.json()["detail"] == {"code": "body_too_large",
                                  "message": packages.FILES_BODY_OVER_CAP}
    assert "manifest" not in packages.FILES_BODY_OVER_CAP
    assert world.sessions == opened
    big = _client(world).put(f"/studio/packages/{pid}/draft",
                             content=b"x" * (packages.MAX_BODY_BYTES + 1), headers=_JSON)
    assert big.json()["detail"]["message"] == packages.BODY_OVER_CAP


def _body_route(c: TestClient, route: str, pid: str, body: bytes) -> Any:
    if route == "draft":
        return c.put(f"/studio/packages/{pid}/draft", content=body, headers=_JSON)
    return c.post(f"/studio/packages/{pid}/versions", content=body, headers=_JSON)


@pytest.mark.parametrize("route", ["draft", "versions"])
@pytest.mark.parametrize("email", [ANA, BEN])
def test_a_body_past_the_cap_on_a_package_is_413_and_opens_no_session(world, route, email):
    """The cap comes before the owner read, so a big body costs no read of the
    database. A 413 says nothing about the package, so a stranger gets it too."""
    pid = _create(_client(world))
    opened = world.sessions
    r = _body_route(_client(world, email=email), route, pid,
                    b"x" * (packages.MAX_BODY_BYTES + 1))
    assert r.status_code == 413, r.text
    assert r.json()["detail"]["code"] == "body_too_large"
    assert world.sessions == opened
    assert world.versions == [] and world.sync_calls == []


# ── Publish ────────────────────────────────────────────────────────────────


def test_a_publish_syncs_the_objects_of_the_new_version(world):
    c = _client(world)
    pid = _create(c)
    # A later draft edit must not reach the sync of the published version.
    r = c.post(f"/studio/packages/{pid}/versions", json={"notes": "first"})
    assert r.status_code == 201, r.text
    assert world.log.index("publish") < world.log.index("sync")
    call = world.sync_calls[0]
    assert call["package_id"] == pid
    assert call["objects"] == _manifest()["objects"]
    got = r.json()
    assert got["version"]["version"] == 1 and got["version"]["notes"] == "first"
    assert got["sync"]["objects_created"] == ["visit"]
    assert [o["name"] for o in got["objects"]] == ["visit"]
    assert world.packages[pid]["status"] == "live"


def test_a_publish_runs_the_publish_and_the_sync_in_one_session(world):
    c = _client(world)
    pid = _create(c)
    world.log.clear()
    assert c.post(f"/studio/packages/{pid}/versions", json={}).status_code == 201
    # owner read, catalog read, the resolver of J7a outside any session (G8b),
    # then ONE store session with both calls in it.
    assert world.log == ["store-open", "store-close", "catalog", "held",
                         "store-open", "publish", "sync", "store-close"]


def test_a_publish_passes_studio_held_and_files_based_on_to_the_store(world):
    """G8b: ``_publish_draft`` asks the resolver for the caller BEFORE it opens
    its session, and passes the answer as ``studio_held``. The body key
    ``files_based_on`` reaches the store as ``files_expected_hash``. A value
    that is not 64 hex digits is 422 at ``$.files_based_on``, before any
    session. Mutation: drop either keyword in the call -> red."""
    c = _client(world)
    pid = _create(c)
    sha = "c" * 64
    assert c.post(f"/studio/packages/{pid}/versions",
                  json={"files_based_on": sha.upper()}).status_code == 201
    assert world.held[-1] == (sha, True)
    assert world.held_asks[-1][:2] == ([ANA.lower()], ORG)
    # The ask comes after the owner read closed and before the store session.
    tail = world.log[world.log.index("held") - 1:world.log.index("held") + 2]
    assert tail == ["catalog", "held", "store-open"]
    assert c.post(f"/studio/packages/{pid}/versions", json={}).status_code == 201
    assert world.held[-1] == (None, True)
    before = list(world.log)
    bad = c.post(f"/studio/packages/{pid}/versions", json={"files_based_on": "nope"})
    assert bad.status_code == 422
    assert bad.json()["detail"]["errors"][0]["path"] == "$.files_based_on"
    assert "publish" not in world.log[len(before):]


def test_the_catalog_is_passed_to_the_publish(world):
    world.catalog_ids = ["knowledge.list_pages", "knowledge.propose"]
    c = _client(world)
    pid = _create(c)
    assert c.post(f"/studio/packages/{pid}/versions", json={}).status_code == 201
    assert world.publish_catalogs == [{"knowledge.list_pages": "A", "knowledge.propose": "A"}]


def test_two_publishes_give_n_and_n_plus_1(world):
    c = _client(world)
    pid = _create(c)
    a = c.post(f"/studio/packages/{pid}/versions", json={}).json()
    b = c.post(f"/studio/packages/{pid}/versions", json={}).json()
    assert (a["version"]["version"], b["version"]["version"]) == (1, 2)
    assert b["sync"]["objects_created"] == []


def test_a_refused_sync_is_409_and_leaves_no_version(world):
    c = _client(world)
    pid = _create(c)
    world.sync_error = objects_store.ObjectsOutOfSync([
        objects_store.SyncProblem("field_removed", "visit", field="site", message="Gone."),
        objects_store.SyncProblem("rules_refused", "visit", rule="cap", message="No.")])
    r = c.post(f"/studio/packages/{pid}/versions", json={})
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "objects_out_of_sync"
    assert [(p["kind"], p["object"], p["field"], p["rule"]) for p in detail["problems"]] == [
        ("field_removed", "visit", "site", None), ("rules_refused", "visit", None, "cap")]
    assert world.versions == []
    assert (world.packages[pid]["status"], world.packages[pid]["live_version"]) == ("draft", None)
    assert len(world.audits) == 1  # the create only


def test_the_problems_of_a_409_are_at_most_25(world):
    c = _client(world)
    pid = _create(c)
    world.sync_error = objects_store.ObjectsOutOfSync([
        objects_store.SyncProblem("field_removed", "visit", field=f"f{i}", message="x")
        for i in range(60)])
    r = c.post(f"/studio/packages/{pid}/versions", json={})
    assert len(r.json()["detail"]["problems"]) == packages.MAX_PROBLEMS


def test_a_busy_org_lock_is_503_with_retry_after_and_no_version(world):
    c = _client(world)
    pid = _create(c)
    world.sync_error = objects_store.StoreBusy("This app is busy. Try again in a moment.")
    r = c.post(f"/studio/packages/{pid}/versions", json={})
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "store_busy"
    assert r.headers["retry-after"] == "2"
    assert world.versions == []


def test_a_catalog_that_fails_is_503_and_nothing_is_written(world):
    c = _client(world)
    pid = _create(c)
    world.catalog_fail = True
    world.log.clear()
    r = c.post(f"/studio/packages/{pid}/versions", json={})
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "catalog_unavailable"
    assert "publish" not in world.log and world.versions == [] and world.sync_calls == []


def test_a_manifest_that_a2_refuses_with_the_catalog_is_422_and_no_version(world):
    c = _client(world)
    manifest = _manifest(actions=[{"id": "flow", "uses": "knowledge.nope"}])
    pid = _create(c, manifest)
    r = c.post(f"/studio/packages/{pid}/versions", json={})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["errors"]
    assert world.versions == [] and world.sync_calls == []


@pytest.mark.parametrize("notes", [5, None, ["a"], {"a": 1}])
def test_notes_that_are_not_text_are_422(world, notes):
    c = _client(world)
    pid = _create(c)
    r = c.post(f"/studio/packages/{pid}/versions", json={"notes": notes})
    assert r.status_code == 422
    assert world.versions == []


def test_notes_past_2000_characters_are_422(world):
    c = _client(world)
    pid = _create(c)
    assert c.post(f"/studio/packages/{pid}/versions",
                  json={"notes": "n" * 2001}).status_code == 422
    assert c.post(f"/studio/packages/{pid}/versions",
                  json={"notes": "n" * 2000}).status_code == 201


def test_a_non_owner_publish_is_404_and_reads_no_catalog(world):
    pid = _create(_client(world))
    world.log.clear()
    r = _client(world, email=BEN).post(f"/studio/packages/{pid}/versions", json={})
    assert r.status_code == 404
    assert "catalog" not in world.log and "publish" not in world.log
    assert world.versions == [] and world.sync_calls == []


def test_an_empty_body_publishes_with_empty_notes(world):
    c = _client(world)
    pid = _create(c)
    r = c.post(f"/studio/packages/{pid}/versions")
    assert r.status_code == 201
    assert r.json()["version"]["notes"] == ""


def test_a_sync_that_changed_rows_writes_one_audit_row(world):
    c = _client(world)
    pid = _create(c)
    world.audits.clear()
    c.post(f"/studio/packages/{pid}/versions", json={})
    assert len(world.audits) == 1
    audit = world.audits[0]
    assert (audit["app_id"], audit["user_email"], audit["kind"], audit["app_version"]) == (
        pid, ANA, "action", 1)
    assert audit["detail"]["op"] == "package.objects_sync"
    assert audit["detail"]["objects"] == ["visit"]
    # A publish with no change writes no sync row.
    world.audits.clear()
    c.post(f"/studio/packages/{pid}/versions", json={})
    assert world.audits == []


def test_a_404_and_a_refusal_write_no_audit_row(world):
    c = _client(world)
    pid = _create(c)
    world.audits.clear()
    _client(world, email=BEN).post(f"/studio/packages/{pid}/versions", json={})
    world.sync_error = objects_store.ObjectsOutOfSync([])
    c.post(f"/studio/packages/{pid}/versions", json={})
    assert world.audits == []


def test_the_audit_rows_use_the_bound_writer():
    names = {n.id for n in ast.walk(_tree()) if isinstance(n, ast.Name)}
    names |= {a.name for n in ast.walk(_tree()) if isinstance(n, ast.ImportFrom)
              for a in n.names}
    assert "record_app_audit_bound" in names
    assert "record_app_audit" not in names


# ── The versions ───────────────────────────────────────────────────────────


def test_the_versions_list_newest_first_with_no_manifest(world):
    c = _client(world)
    pid = _create(c)
    assert c.get(f"/studio/packages/{pid}/versions").json() == {
        "versions": [], "next_before": None}
    for n in ("a", "b"):
        c.post(f"/studio/packages/{pid}/versions", json={"notes": n})
    got = c.get(f"/studio/packages/{pid}/versions").json()["versions"]
    assert [v["version"] for v in got] == [2, 1]
    assert [v["notes"] for v in got] == ["b", "a"]
    assert all("manifest" not in v for v in got)


def _many_versions(world: Any, pid: str, count: int) -> None:
    for n in range(1, count + 1):
        world.versions.append({"app": pid, "version": n, "manifest": _manifest(), "sha": "0" * 64,
                               "notes": "", "by": ANA, "at": world.clock})


def test_the_versions_list_holds_at_most_100_and_a_cursor_reads_the_rest(world):
    c = _client(world)
    pid = _create(c)
    _many_versions(world, pid, 105)
    first = c.get(f"/studio/packages/{pid}/versions").json()
    assert [v["version"] for v in first["versions"]] == list(range(105, 5, -1))
    assert first["next_before"] == 6
    rest = c.get(f"/studio/packages/{pid}/versions", params={"before": 6}).json()
    assert [v["version"] for v in rest["versions"]] == [5, 4, 3, 2, 1]
    assert rest["next_before"] is None
    assert world.version_reads == [(packages.VERSIONS_PAGE, None), (packages.VERSIONS_PAGE, 6)]
    assert packages.VERSIONS_PAGE == 100


def test_a_full_page_that_ends_at_version_1_has_no_next(world):
    c = _client(world)
    pid = _create(c)
    _many_versions(world, pid, packages.VERSIONS_PAGE)
    got = c.get(f"/studio/packages/{pid}/versions").json()
    assert len(got["versions"]) == packages.VERSIONS_PAGE and got["next_before"] is None


@pytest.mark.parametrize("bad", ["", "0", "-1", "x", "1.5", "²", str(2**31), "9" * 40])
def test_a_bad_cursor_is_422_and_reads_nothing(world, bad):
    c = _client(world)
    pid = _create(c)
    opened = world.sessions
    r = c.get(f"/studio/packages/{pid}/versions", params={"before": bad})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["errors"][0]["path"] == "before"
    assert world.sessions == opened


def test_a_cursor_does_not_open_the_versions_of_a_stranger(world, monkeypatch):
    pid = _create(_client(world))
    _many_versions(world, pid, 3)
    for c in (_client(world, email=BEN), _client(world, org=OTHER)):
        r = c.get(f"/studio/packages/{pid}/versions", params={"before": 3})
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    r = _client(world).get(f"/studio/packages/{pid}/versions", params={"before": "x"})
    assert (r.status_code, r.json()) == (404, NOT_FOUND)


def test_one_version_reads_with_its_manifest_and_hash(world):
    from acb_common.studio_manifest import manifest_hash

    c = _client(world)
    pid = _create(c)
    c.post(f"/studio/packages/{pid}/versions", json={"notes": "first"})
    r = c.get(f"/studio/packages/{pid}/versions/1")
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["version"]["version"] == 1 and got["version"]["notes"] == "first"
    assert got["version"]["manifest"]["id"] == "visits"
    assert got["manifest_hash"] == manifest_hash(got["version"]["manifest"])
    # STU-RUN-2: the IDE compares it with the hash of the draft files. NULL is "no files".
    assert got["files_sha256"] is None
    assert world.log.count("publish") == 1  # the read published and synced nothing


def test_a_missing_version_and_a_stranger_get_404(world, monkeypatch):
    pid = _create(_client(world))
    _client(world).post(f"/studio/packages/{pid}/versions", json={})
    assert _client(world).get(f"/studio/packages/{pid}/versions/2").status_code == 404
    for c in (_client(world, email=BEN), _client(world, org=OTHER)):
        r = c.get(f"/studio/packages/{pid}/versions/1")
        assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert _client(world).get(f"/studio/packages/{uuid.uuid4()}/versions/1").status_code == 404
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    r = _client(world).get(f"/studio/packages/{pid}/versions/1")
    assert (r.status_code, r.json()) == (404, NOT_FOUND)


@pytest.mark.parametrize("bad", ["0", "x", "1.5", "-1", str(2**31), "9" * 40])
def test_a_bad_version_is_422_and_reads_nothing(world, bad):
    c = _client(world)
    pid = _create(c)
    opened = world.sessions
    r = c.get(f"/studio/packages/{pid}/versions/{bad}")
    assert r.status_code in (404, 422), r.text
    if r.status_code == 422:
        assert r.json()["detail"]["errors"][0]["path"] == "version"
        assert world.sessions == opened


# ── The fences (R7) ────────────────────────────────────────────────────────


def _tree() -> ast.Module:
    return ast.parse(_PACKAGES_PY.read_text(encoding="utf-8"))


def _handlers(tree: ast.Module) -> list[ast.AsyncFunctionDef]:
    out = []
    for node in tree.body:
        if isinstance(node, ast.AsyncFunctionDef) and any(
                isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                and isinstance(d.func.value, ast.Name) and d.func.value.id == "router"
                for d in node.decorator_list):
            out.append(node)
    return out


def test_there_are_thirty_three_handlers():
    """A5 holds six, A5c-1 adds the delete preview and the delete, WS-PKG PKG-8b
    adds the org and group install, and G5 adds one version read. STU-K1a adds the
    template list and the one-step create from a template. WS-PKG PKG-10d adds Keep
    and Restore. WS-PKG PKG-10e-1 adds the lifetime read. WS-PKG PKG-8e adds the org
    and group uninstall. WS-STU J2b-1 adds the ask, the list, the approve and the
    reject of the approval for the org. WS-STU J2b-2 adds the share with people.
    WS-STU B6a adds the member of a run with no viewer. WS-STU J2b-5 adds the
    per-person unshare. WS-STU J6b-1 adds the consent read of an install. WS-STU
    G8a adds the read and the save of the draft files. SBX-6c adds the
    approver's read of one pending version. WS-STU B6c-2 adds the consent of
    the member of a run with no viewer, and its withdraw. STU-B6c-3b adds the
    list of the installs that name the session member. WS-STU I9b-2 adds the
    approval of the org account. WS-STU G16c-1 adds the save and the read of
    the compile results of the draft screens. STU-L1b adds the viewer read of
    the screen files (``get_screen_files``). WS-STU LOOK-4c-1 adds the save
    and the read of the layout report. WS-STU ONE-3 adds the read and the save
    of the draft as a folder. The G17 routes (task 5293) add the revisions
    list, the read of one revision and the revert. STU-ONE-5 (task 5277) adds
    the two checks of a folder and the new draft from a folder. SHARE-1a (task
    6550) adds the read and the write of the role map of an install. SHARE-3a-1
    (task 6699) adds the read of who can use an app. SHARE-3a-3a (task 6701) adds
    the check of a share. SHARE-1c-3a (task 6698) adds the check of a role change."""
    names = sorted(h.name for h in _handlers(_tree()))
    assert names == ["approve_account_approval", "approve_approval", "check_draft_tree", "check_folder",
                     "check_install_roles", "check_share", "consent_run_as", "create_from_template",
                     "create_package", "create_package_from_folder",
                     "delete_package", "delete_preview", "get_draft_files", "get_draft_revision",
                     "get_draft_tree",
                     "get_layout_report", "get_package",
                     "get_screen_checks", "get_screen_files", "get_version",
                     "install_consent", "install_package", "keep_package",
                     "list_app_templates",
                     "list_approvals", "list_draft_revisions", "list_packages",
                     "list_run_as_consent", "list_versions",
                     "package_audience",
                     "package_lifetime", "publish", "read_approval", "read_install_roles",
                     "reject_approval",
                     "remove_my_pin", "request_approval",
                     "restore_package", "revert_draft_revision",
                     "save_draft", "save_draft_files", "save_draft_tree",
                     "save_layout_report",
                     "save_screen_check",
                     "set_install_roles", "set_install_run_as",
                     "share_package", "uninstall_package", "unshare_package",
                     "withdraw_run_as_consent"]


def test_each_handler_checks_the_switch_first():
    """The first statement of a handler, after its docstring, is the switch
    check that raises 404. No body read, no id parse and no session comes first."""
    for handler in _handlers(_tree()):
        body = list(handler.body)
        if (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body = body[1:]
        first = body[0]
        assert isinstance(first, ast.If), handler.name
        test = ast.unparse(first.test)
        assert test == "not flags.studio_allowed(user.organization_id)", handler.name
        assert isinstance(first.body[0], ast.Raise), handler.name
        assert "404" in ast.unparse(first.body[0]), handler.name


def _pin_world(world, monkeypatch, outcome=7):
    """The pin route over the fake world: the store call is a fake that
    records the member and the id, and answers *outcome* or raises it."""
    calls: list[tuple[Any, str, str]] = []

    async def remove_member_pin(db, member, package_id):
        calls.append((db.org, member, package_id))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(store, "remove_member_pin", remove_member_pin)
    monkeypatch.setattr(packages, "package_host_allowed", lambda org: True)
    return calls


def test_the_pin_removal_route_takes_the_member_from_the_session(world, monkeypatch):
    """SBX-12d D8 (``agent_sandbox.md`` §12.12). The route reads no body and no
    query. A key such as ``organization_id`` or ``email`` changes nothing. The
    route never reads ``user_tool_repair_others`` (answer q2b), so the answer
    is 200 while that setting is off.

    Mutation: read ``user_tool_repair_others`` in the route, or take the
    member from the body -> red."""
    calls = _pin_world(world, monkeypatch)
    pid = str(uuid.uuid4())
    assert not get_settings().user_tool_repair_others
    c = _client(world, email=BEN)
    r = c.request("DELETE", f"/studio/packages/{pid}/pin?organization_id={OTHER}&email={ANA}",
                  json={"organization_id": OTHER, "email": ANA})
    assert r.status_code == 200, r.text
    assert r.json() == {"package_id": pid, "removed": True, "version": 7}
    assert calls == [(ORG, BEN, pid)]
    handler = next(h for h in _handlers(_tree()) if h.name == "remove_my_pin")
    code = "\n".join(ast.unparse(stmt) for stmt in handler.body[1:])  # no docstring
    assert "user_tool_repair_others" not in code
    assert [arg.arg for arg in handler.args.args] == ["package_id", "user"]


def test_the_pin_removal_route_refusals(world, monkeypatch):
    """A package that the caller cannot see, and a caller with no pin, give
    404 ``Not found``. The owner gives 409 ``owner_path``. A bad id is 404 with
    no session. A switch that is off is 404 with no session."""
    pid = str(uuid.uuid4())
    _pin_world(world, monkeypatch, store.ToolPersistRefused("not_found"))
    r = _client(world).delete(f"/studio/packages/{pid}/pin")
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    _pin_world(world, monkeypatch, store.ToolPersistRefused("owner_path"))
    r = _client(world).delete(f"/studio/packages/{pid}/pin")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "owner_path"
    calls = _pin_world(world, monkeypatch)
    opened = world.sessions
    assert _client(world).delete("/studio/packages/not-an-id/pin").status_code == 404
    monkeypatch.setattr(packages, "package_host_allowed", lambda org: False)
    assert _client(world).delete(f"/studio/packages/{pid}/pin").status_code == 404
    monkeypatch.setattr(packages, "package_host_allowed", lambda org: True)
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert _client(world).delete(f"/studio/packages/{pid}/pin").status_code == 404
    assert world.sessions == opened and calls == []


def test_packages_module_runs_no_sql():
    """The route module holds no SQL: no import of the driver layer, no
    ``execute`` call and no statement text. The stores own all of it."""
    tree = _tree()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
            assert not any(n.startswith("sqlalchemy") or n in ("text", "psycopg", "asyncpg")
                           for n in names), ast.unparse(node)
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("execute", "executemany", "scalars"), ast.unparse(node)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not re.search(
                r"\b(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b",
                node.value, re.S | re.I), node.value[:60]


def _calls(node: ast.AST, name: str) -> list[ast.Call]:
    out = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            f = sub.func
            called = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if called == name:
                out.append(sub)
    return out


def test_each_publish_or_rollback_is_followed_by_a_sync():
    """A call of ``publish_version`` or ``rollback`` changes the live version.
    The rows must follow it, in the same function and so the same session,
    and the sync must come AFTER it (the one lock order).

    STU-MCP S3d: ``_land`` holds the sync of a publish and of a press, so a call of
    it counts. ``publish_version(live=False)`` moves no live version. Only
    ``_store_prepared`` may send it.

    BRAIN-9f: ``_restore`` of ``backups.py`` is the one route of ``rollback``. Its sync sends
    no ``reads``, on purpose (SHARE-2c-2)."""
    tree = _tree()
    backups = ast.parse((_PACKAGES_PY.parent / "backups.py").read_text(encoding="utf-8"))
    seen: list[tuple[str, str]] = []
    land = next(f for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef) and f.name == "_land")
    assert len(_calls(land, "sync_objects")) == 1
    dark: list[str] = []
    for fn in (*ast.walk(tree), *ast.walk(backups)):
        if not isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
            continue
        for name in ("publish_version", "rollback", "make_live"):
            for call in _calls(fn, name):
                if any(k.arg == "live" for k in call.keywords):
                    dark.append(fn.name)
                    continue
                seen.append((fn.name, name))
                syncs = _calls(fn, "sync_objects") + _calls(fn, "_land")
                assert syncs, f"{fn.name}: {name} with no sync_objects"
                assert any((s.lineno, s.col_offset) > (call.lineno, call.col_offset)
                           for s in syncs), f"{fn.name}: sync_objects before {name}"
                # SHARE-2c-2: the sync checks the views and names what the version opens.
                if fn.name == "_restore":
                    continue
                real = _calls(fn, "sync_objects") + _calls(land, "sync_objects")
                assert all("reads" in {k.arg for k in s.keywords} for s in real), f"{fn.name}: no reads="
    assert ("_restore", "rollback") in seen and dark == ["_store_prepared"]
    assert any(name == "publish_version" for _, name in seen)


def test_define_object_has_one_caller():
    """``define_object`` takes the org lock, then a KEY SHARE on the ``apps``
    row. A publish takes them the other way round, so a caller outside the
    sync can deadlock with a publish. The one caller is ``_sync_new_objects``,
    and only ``_apply_sync`` calls that, and only ``sync_objects`` calls
    ``_apply_sync``."""
    found: list[tuple[str, str]] = []
    callers: dict[str, set[str]] = {"_sync_new_objects": set(), "_apply_sync": set()}
    for base in ("apps", "packages"):
        for path in (_ROOT / base).rglob("*.py"):
            parts = path.relative_to(_ROOT).parts
            if "tests" in parts or "node_modules" in parts or ".venv" in parts:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "define_object" not in text and "_sync_new_objects" not in text:
                continue
            tree = ast.parse(text)
            for fn in ast.walk(tree):
                if not isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
                    continue
                for call in _calls(fn, "define_object"):
                    if call.lineno >= fn.lineno:
                        found.append((path.name, fn.name))
                for name in callers:
                    if _calls(fn, name):
                        callers[name].add(fn.name)
    assert sorted(set(found)) == [("objects_store.py", "_sync_new_objects")], found
    assert callers == {"_sync_new_objects": {"_apply_sync"}, "_apply_sync": {"sync_objects"}}


# The store statements of A5. RLS is the backstop, and it hides a missing org
# filter from each test on a real database, so a source fence holds it.
_A5_SQL = [(objects_store, "_LIST_OBJECTS_SQL"), (objects_store, "_LIST_FIELDS_SQL"),
           (objects_store, "_LIST_OBJECTS_OF_SQL"), (objects_store, "_LIST_FIELDS_OF_SQL"),
           (store, "_SUMMARY_SQL"), (store, "_VERSION_LIST_SQL")]


def test_the_versions_statement_reads_one_page_newest_first():
    sql = store._VERSION_LIST_SQL
    assert sql.endswith("ORDER BY v.version DESC LIMIT :limit"), sql
    assert "v.version < CAST(:before AS bigint)" in sql
    assert store.MAX_VERSIONS_PAGE == 100


@pytest.mark.parametrize("module,name", _A5_SQL, ids=[n for _, n in _A5_SQL])
def test_each_store_statement_of_a5_binds_the_org_in_each_select(module, name):
    """Each SELECT of the statement, and each subquery, filters on the bound
    org. No statement names an org as a value."""
    sql = getattr(module, name)
    bound = re.escape(f"organization_id = {module._BOUND_ORG}")
    binds = re.findall(r"(?<![\w])(?:\w+\.)?" + bound, sql)
    selects = re.findall(r"\bSELECT\b", sql)
    assert selects and len(binds) >= len(selects), (name, sql)
    assert ":org" not in sql, name


def test_each_hot_cap_refusal_is_one_sentence_with_a_next_step():
    """A sync problem is one sentence, and a cap refusal tells the member what
    to do: turn a hot field cold first."""
    hot = [{"key": f"h{i}", "type": "text", "hot": True}
           for i in range(objects_store.MAX_HOT_PER_OBJECT + 1)]
    refusals = []
    for call in (lambda: objects_store._check_hot_room(objects_store.MAX_HOT_PER_OBJECT, 0),
                 lambda: objects_store._check_hot_room(0, objects_store.MAX_HOT_PER_ORG),
                 lambda: objects_store._check_fields(hot)):
        with pytest.raises(objects_store.BudgetExceeded) as exc:
            call()
        refusals.append(str(exc.value))
    for message in refusals:
        assert message.endswith(", so turn a hot field cold first."), message
        assert message.count(". ") == 0 and message.count(".") == 1, message


def test_sync_objects_has_one_route_caller():
    tree = _tree()
    assert len(_calls(tree, "sync_objects")) == 1
    assert not _calls(tree, "define_object") and not _calls(tree, "set_constraints")
    assert not _calls(tree, "add_field") and not _calls(tree, "set_field_hot")


def test_the_r8_suite_is_named_in_the_ci_skip_guard():
    """A fence that never runs is no fence. The ``--must-run`` list names the
    pytest ARGUMENT, so a mention in a comment does not count."""
    must_run = r8_lists.must_run()
    assert "tests/unit/test_studio_package_routes_r8.py" in must_run


# ── The expected hash of a draft (G1c review round 1, P1) ─────────────────


def _h(manifest: dict[str, Any]) -> str:
    from acb_common.studio_manifest import manifest_hash

    return manifest_hash(manifest)


def _two_fields() -> dict[str, Any]:
    return _manifest(objects=[{"name": "visit", "fields": [*_FIELDS, {"key": "n", "type": "text"}]}])


def test_a_publish_passes_its_based_on_to_the_store(world):
    """Mutation: drop ``expected_hash`` from the call of ``publish_version`` -> red."""
    c = _client(world)
    pid = _create(c)
    r = c.post(f"/studio/packages/{pid}/versions", json={"based_on": _h(_manifest()).upper()})
    assert r.status_code == 201, r.text
    assert world.expected == [_h(_manifest())]
    assert c.post(f"/studio/packages/{pid}/versions", json={}).status_code == 201
    assert world.expected[-1] is None


def test_a_publish_with_a_stale_based_on_is_409_draft_changed_and_writes_nothing(world):
    c = _client(world)
    pid = _create(c)
    assert c.put(f"/studio/packages/{pid}/draft", json=_two_fields()).status_code == 200
    r = c.post(f"/studio/packages/{pid}/versions", json={"based_on": _h(_manifest())})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": packages.DRAFT_CHANGED,
                                  "message": store.DRAFT_CHANGED_TEXT}
    assert world.versions == [] and world.sync_calls == [] and world.audits[1:] == []


def test_a_publish_of_draft_files_with_no_hash_is_409_with_its_reason(world):
    """G16a, task 4887. The 409 ``draft_changed`` of a draft with files and no
    ``files_based_on`` names the reason ``files_unnamed``, so a chat tool can
    tell it from a race. Mutation: drop the ``isinstance`` branch of
    ``_store_errors`` -> no reason -> red."""
    c = _client(world)
    pid = _create(c)
    world.packages[pid]["files"] = True
    r = c.post(f"/studio/packages/{pid}/versions", json={})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": packages.DRAFT_CHANGED,
                                  "reason": packages.FILES_UNNAMED,
                                  "message": store.DRAFT_FILES_UNNAMED_TEXT}
    assert world.versions == [] and world.sync_calls == []


def test_a_draft_save_with_a_stale_based_on_is_409_and_keeps_the_draft(world):
    """Mutation: drop ``expected_hash`` from the call of ``update_manifest`` -> red."""
    c = _client(world)
    pid = _create(c)
    first = _h(_manifest())
    assert c.put(f"/studio/packages/{pid}/draft?based_on={first}",
                 json=_two_fields()).status_code == 200
    r = c.put(f"/studio/packages/{pid}/draft?based_on={first}", json=_manifest())
    assert r.status_code == 409 and r.json()["detail"]["code"] == packages.DRAFT_CHANGED, r.text
    assert world.packages[pid]["manifest"] == _done(_two_fields())


@pytest.mark.parametrize("bad", ["", "abc", "g" * 64, "a" * 65])
def test_a_based_on_that_is_not_a_hash_is_422_on_both_routes(world, bad):
    c = _client(world)
    pid = _create(c)
    put = c.put(f"/studio/packages/{pid}/draft", params={"based_on": bad}, json=_two_fields())
    pub = c.post(f"/studio/packages/{pid}/versions", json={"based_on": bad})
    assert put.status_code == 422 and pub.status_code == 422, (put.text, pub.text)
    # The draft save takes it as a query parameter, and the publish in its body.
    assert put.json()["detail"]["errors"] == [{"path": "?based_on", "message": packages.BAD_HASH}]
    assert pub.json()["detail"]["errors"] == [{"path": "$.based_on", "message": packages.BAD_HASH}]
    assert world.versions == [] and world.packages[pid]["manifest"] == _manifest()


def test_the_store_compares_the_hash_under_its_row_lock() -> None:
    """The compare comes after the locked read in both writers, so no write
    lands between the compare and the write."""
    import inspect

    for fn in (store.publish_version, store.update_manifest):
        src = inspect.getsource(fn)
        assert src.index("for_update=True") < src.index("_expect(current.manifest, expected_hash)")


# ── Record actions on a draft save (STU-G3c) ───────────────────────────────


def test_a_draft_save_gives_a_new_object_its_record_actions(world):
    """The IDE saves a manifest with a new object and no action. The server adds the five.

    Mutation 1: drop the ``complete_record_actions`` call from ``save_draft``. This test goes red.
    """
    c = _client(world)
    pid = _create(c)
    grown = _manifest(objects=[{"name": "visit", "fields": _FIELDS},
                               {"name": "site", "fields": [{"key": "city", "type": "text"}]}])
    r = c.put(f"/studio/packages/{pid}/draft", json=grown)
    assert r.status_code == 200, r.text
    uses = {a["uses"] for a in world.packages[pid]["manifest"]["actions"]}
    assert {f"object:site.{v}" for v in ("list", "get", "create", "update", "delete")} <= uses
    added = r.json()["record_actions"]["added"]
    assert added and r.json()["record_actions"]["skipped"] == []
    # The answer holds the hash of what was stored, so the next save can name it.
    assert r.json()["package"]["manifest_hash"] == _h(world.packages[pid]["manifest"])


def test_a_second_draft_save_of_the_same_manifest_adds_nothing(world):
    """Mira's save and the IDE's save meet: a complete manifest passes unchanged (idempotent)."""
    c = _client(world)
    pid = _create(c)
    first = c.put(f"/studio/packages/{pid}/draft", json=_manifest()).json()
    again = c.put(f"/studio/packages/{pid}/draft", json=first["package"]["manifest"]).json()
    assert again["record_actions"] == {"added": [], "skipped": []}
    assert again["package"]["manifest_hash"] == first["package"]["manifest_hash"]


def test_a_stale_hash_is_checked_against_the_stored_draft_not_the_completed_one(world):
    """The addition happens to the body. The hash compare reads the stored draft only."""
    c = _client(world)
    pid = _create(c)
    h0 = _h(world.packages[pid]["manifest"])
    assert c.put(f"/studio/packages/{pid}/draft?based_on={h0}", json=_two_fields()).status_code == 200
    r = c.put(f"/studio/packages/{pid}/draft?based_on={h0}", json=_two_fields())
    assert r.status_code == 409 and r.json()["detail"]["code"] == packages.DRAFT_CHANGED
