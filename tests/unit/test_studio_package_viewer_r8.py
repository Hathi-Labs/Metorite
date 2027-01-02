"""WS-STU J2a — a member reads an app that another member owns, on a real
database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 J2a and §19.7, and
``package_host.md`` §5.2 (who sees an install). Code:
``gateway/package_host/viewer.py``, ``resolve.visible_installs``,
``GET /studio/packages/{id}`` (``routes/studio/packages.py``) and the door
(``routes/studio/invoke.py``). The hermetic twin is
``tests/unit/test_studio_package_viewer.py``.

The real create, publish, install, package and door handlers run on a phase-4
promoted scratch database, as the non-privileged app role, so FORCE RLS binds
each statement. Each call binds its org as the auth layer does. Org A has
Owen (the owner, a holder of ``studio:publish``), Ana and Ben in ``ops``, and
Cat in ``eng``. Org B has Zed. Ana's address is in mixed case.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_package_viewer_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (J2a).**

a. Ana and Ben, in ``ops``, read Owen's app that he installed for ``ops``:
   200 with the INSTALLED version. A later draft save and a later publish do
   not reach them, because a group install stays at its version.
b. Cat (not in ``ops``), Zed (org B) and every caller while
   ``PACKAGE_HOST_ORGS`` is off get 404. The owner answer does not change,
   also with the switch off.
c. A viewer's object get and list give 200 on the declarations of the
   installed version, and each call writes one audit row that names the
   viewer and the version. A declaration of the draft only is 403.
d. A viewer's create, update and delete give 403 ``read_only``, and no
   record changes.
e. A draft-only install never reaches a non-owner, also the private one
   that names the non-owner, which the sidebar read shows to that member.
f. A paused, an archived and an expired install, and an archived app, give
   404 on the route and at the first check of the door. A pause during the
   body read gives 404 at the second check, and no record is read.
g. Past the cap of the reads of a viewer the door answers 503
   ``store_busy``. The owner read takes no slot.
h. Fix round 1 (P2). A newer version adds a field and a rule. A viewer of the
   older version sees neither, on the route or at the door: no field, no
   rule, no stored value and no filter or sort on it. A record that a viewer
   reads names no member who wrote it.

**R7: red first, then mutate.** Each mutation ran on 2026-11-11, on this
file and its hermetic twin together (60 tests).

* M1. ``viewer.installed``: drop the ``version is None`` check. Case e goes
  red (2 failed).
* M2. ``resolve.INSTALLS_SQL``: read ``apps.manifest`` (the draft) for each
  install. Case a goes red (1 failed).
* M3. ``invoke.refusal_for``: drop the ``read_only`` branch. Case d goes red
  (13 failed).
* M4. ``resolve.visible_installs``: pass ``groups=[]``. Cases a, c, d, f
  and g go red (6 failed).
* M5 (fix round 1). ``viewer.InstalledApp.project``: keep every field of the
  row. Case h goes red (5 failed of 67, with the hermetic twin).
* M6 (fix round 1). ``invoke._run_object_list``: drop the ``parse_query``
  of a viewer. Case h goes red, because a filter on ``cost`` runs (3 failed
  of 67).
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, direct_proof
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import MARK, Viewer
from fastapi import HTTPException, Response
from gateway.package_host import resolve, store
from gateway.package_host import store as host_store
from gateway.routes.studio import invoke, packages
from gateway.studio import objects_store
from sqlalchemy import text

from tests.unit._install_consent import with_consent
from tests.unit._studio_approval import approve_live
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@j2a.test"
#: Mixed case in ``app_user`` and in the session, so each read folds it.
ANA = f"Ana.{TAG}@j2a.test"
ANA_LOW = ANA.lower()
BEN = f"ben.{TAG}@j2a.test"
CAT = f"cat.{TAG}@j2a.test"
ZED = f"zed.{TAG}@j2a.test"
OPS = f"group:ops{TAG}"
ENG = f"group:eng{TAG}"
_EMAIL_LIKE = f"%.{TAG}@j2a.test"
_GROUP_LIKE = f"%{TAG}"
_SLUG_LIKE = f"j2a{TAG}-%"
_COUNTER = iter(range(10_000))
STUDIO = ("feature:studio",)
PUBLISHER = ("feature:studio", "studio:publish")
NOT_FOUND = "Not found"
_DATA = {"site": "Plant 4, Hosur"}


def _manifest(mid: str, name: str = "Site visits",
              extra: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": name, "purpose": "Track the visits to a site.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [
            {"id": "peek", "uses": "object:visit.get"},
            {"id": "find", "uses": "object:visit.list"},
            {"id": "add", "uses": "object:visit.create"},
            {"id": "change", "uses": "object:visit.update"},
            {"id": "remove", "uses": "object:visit.delete"},
            *(extra or []),
        ],
    }


def _mid() -> str:
    return f"j2a{TAG}-app{next(_COUNTER)}"


def _user(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


class _Request:
    """The parts of a request that the handlers read: the body stream, the
    method, the path, the headers and the query. *on_read* runs at the read."""

    def __init__(self, payload: Any = None,
                 on_read: Callable[[], Awaitable[None]] | None = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x/actions/y")
        self.query_params: dict[str, str] = {}
        self._on_read = on_read
        self.reads = 0

    async def stream(self) -> Any:
        self.reads += 1
        if self._on_read is not None:
            await self._on_read()
        yield self._raw


async def _call(route: str, org: str, email: str, pid: str | None = None,
                payload: Any = None, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    """Call the real package handler *route* with *org* bound."""
    handler = getattr(packages, route)
    if route == "install_package":
        # J6b-1: the hash of the live consent, as a client that read it sends.
        payload = await with_consent(org, email, pid, payload)
    kwargs: dict[str, Any] = {"user": _user(org, email, grants)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish", "install_package", "set_install_roles"):
        kwargs["request"] = _Request(payload)
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    if route == "install_package":
        kwargs["response"] = response
    token = bind_tenant(org)
    try:
        got = await handler(**kwargs)
        default = 201 if route == "install_package" else 200
        return response.status_code or default, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _door(org: str, email: str, pid: str, action: str, payload: Any = None,
                request: _Request | None = None) -> tuple[int, Any]:
    """Call the real door with *org* bound."""
    token = bind_tenant(org)
    try:
        got = await invoke.invoke_action(pid, action, request=request or _Request(payload),
                                         user=_user(org, email))
        return 200, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _live(org: str, mid: str, name: str = "Site visits") -> str:
    """A new package of Owen, published once."""
    status, got = await _call("create_package", org, OWEN, payload=_manifest(mid, name))
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await _call("publish", org, OWEN, pid, payload={})
    assert status == 200, got
    return pid


async def _record(org: str, pid: str) -> str:
    """One record of the object ``visit`` of *pid*, written by Owen."""
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, OWEN, obj.id, _DATA, package_id=pid,
                                                  viewer=Viewer(OWEN))
        assert rec is not None
    return rec.id


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, with Studio and the package host on for both. Owen
    publishes app Y with one record and installs it for ``ops`` at version 1.
    Then he saves a draft and publishes version 2, which the group install
    does not take."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{p.org_a},{p.org_b}")
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org in ((OWEN, p.org_a), (ANA, p.org_a), (BEN, p.org_a), (CAT, p.org_a),
                           (ZED, p.org_b)):
            users[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
                {"e": email, "org": org}).scalar_one())
        for group, org, members in ((OPS, p.org_a, (OWEN, ANA, BEN)), (ENG, p.org_a, (CAT,)),
                                    (f"group:ext{TAG}", p.org_b, (ZED,))):
            gid = str(c.execute(text(
                "INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (:org, :s, :s) RETURNING id"),
                {"org": org, "s": group.removeprefix("group:")}).scalar_one())
            for email in members:
                c.execute(text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "VALUES (:g, :u, :org)"), {"g": gid, "u": users[email], "org": org})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, mid=_mid())

    async def setup() -> None:
        w.pid = await _live(w.a, w.mid)
        w.rec = await _record(w.a, w.pid)
        status, got = await _call("install_package", w.a, OWEN, w.pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        w.install = str(got["install"]["id"])
        draft = _manifest(w.mid, "Draft name",
                          [{"id": "draft_only", "uses": "object:visit.list"}])
        status, got = await _call("save_draft", w.a, OWEN, w.pid, payload=draft)
        assert status == 200, got
        status, got = await _call("publish", w.a, OWEN, w.pid, payload={})
        assert status == 200, got
        # The draft moves again after version 2, so the draft is not version 2.
        status, got = await _call("save_draft", w.a, OWEN, w.pid,
                                  payload=_manifest(w.mid, "Newest draft"))
        assert status == 200, got

    _run(w, setup)
    yield w
    invoke._READS_IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": _GROUP_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def _admin(world: Any, sql: str, **params: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _audits(world: Any, pid: str, email: str) -> list[dict[str, Any]]:
    """The door rows of *email* for *pid*, oldest first, read as the superuser."""
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, detail FROM app_audit "
            "WHERE app_id = CAST(:p AS uuid) AND lower(user_email) = lower(:e) "
            "AND detail->>'action' IS NOT NULL "
            "ORDER BY id"), {"p": pid, "e": email}).all()
    return [{"org": r[0], **(r[1] if isinstance(r[1], dict) else json.loads(r[1]))}
            for r in rows]


def _record_data(world: Any, rid: str) -> Any:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text("SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)"),
                        {"r": rid}).first()
    return None if row is None else row[0]


def _records(world: Any, pid: str) -> int:
    with world.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid)"), {"p": pid}).scalar_one())


# ── a. A member of the group reads the installed version ───────────────────


def test_r8_a_member_of_the_group_reads_the_installed_version(world) -> None:
    async def go() -> list[tuple[int, Any]]:
        return [await _call("get_package", world.a, who, world.pid) for who in (ANA, BEN)]

    for status, got in _run(world, go):
        assert status == 200, got
        pkg = got["package"]
        assert (pkg["access"], pkg["version"], pkg["name"]) == ("viewer", 1, "Site visits")
        assert pkg["manifest"] == _manifest(world.mid)
        assert [o["name"] for o in got["objects"]] == ["visit"]
        seen = json.dumps(got, default=str)
        for secret in ("Draft name", "Newest draft", "draft_only", OWEN):
            assert secret not in seen, secret


def test_r8_the_owner_answer_does_not_change(world, monkeypatch) -> None:
    """The owner reads the draft and the live version, as before, also with
    the switch of the package host off."""
    for value in (f"{world.a},{world.b}", ""):
        monkeypatch.setattr(get_settings(), "package_host_orgs", value)
        status, got = _run(world, lambda: _call("get_package", world.a, OWEN, world.pid))
        assert status == 200, got
        pkg = got["package"]
        assert "access" not in pkg and pkg["live_version"] == 2
        assert pkg["manifest"]["name"] == "Newest draft"


# ── b. Everyone else gets 404 ──────────────────────────────────────────────


def test_r8_a_member_outside_the_group_and_org_b_get_404(world) -> None:
    async def go() -> list[tuple[int, Any]]:
        return [await _call("get_package", world.a, CAT, world.pid),
                await _call("get_package", world.b, ZED, world.pid),
                await _door(world.a, CAT, world.pid, "find", {}),
                await _door(world.b, ZED, world.pid, "find", {}),
                await _door(world.b, ZED, world.pid, "peek", {"id": world.rec})]

    for status, got in _run(world, go):
        assert (status, got) == (404, NOT_FOUND)
    assert _audits(world, world.pid, CAT) == [] and _audits(world, world.pid, ZED) == []


def test_r8_the_switch_off_gives_each_viewer_404(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "package_host_orgs", "")

    async def go() -> list[tuple[int, Any]]:
        return [await _call("get_package", world.a, ANA, world.pid),
                await _door(world.a, ANA, world.pid, "find", {}),
                await _door(world.a, ANA, world.pid, "peek", {"id": world.rec})]

    for status, got in _run(world, go):
        assert (status, got) == (404, NOT_FOUND)
    assert _audits(world, world.pid, ANA) == []


# ── c. The door reads on the installed declarations ────────────────────────


def test_r8_a_viewer_gets_and_lists_the_records(world) -> None:
    async def go() -> tuple[tuple[int, Any], tuple[int, Any]]:
        return (await _door(world.a, ANA, world.pid, "peek", {"id": world.rec}),
                await _door(world.a, ANA, world.pid, "find", {}))

    (s1, got), (s2, page) = _run(world, go)
    assert s1 == 200 and got["record"]["id"] == world.rec and got["record"]["data"] == _DATA
    assert s2 == 200 and [r["id"] for r in page["records"]] == [world.rec]
    rows = _audits(world, world.pid, ANA)
    assert [(r["action"], r["outcome"], r["viewer"], r["version"]) for r in rows] == [
        ("peek", "ran", True, 1), ("find", "ran", True, 1)]
    assert {r["org"] for r in rows} == {world.a}


def test_r8_a_declaration_of_the_draft_does_not_reach_a_viewer(world) -> None:
    """``draft_only`` is in version 2 and not in version 1, which the group
    install runs. The owner runs it, and a viewer gets 403."""
    async def go() -> tuple[tuple[int, Any], tuple[int, Any]]:
        return (await _door(world.a, ANA, world.pid, "draft_only", {}),
                await _door(world.a, OWEN, world.pid, "find", {}))

    (status, got), (owner, _) = _run(world, go)
    assert status == 403 and got["code"] == "not_declared", got
    assert owner == 200


# ── d. A viewer writes nothing ─────────────────────────────────────────────


def test_r8_each_write_of_a_viewer_is_403_read_only_and_changes_nothing(world) -> None:
    before = _records(world, world.pid)
    request = _Request({"id": world.rec, "data": {"site": "changed"}})

    async def go() -> list[tuple[int, Any]]:
        return [await _door(world.a, ANA, world.pid, "add", {"data": {"site": "new"}}),
                await _door(world.a, ANA, world.pid, "change", request=request),
                await _door(world.a, ANA, world.pid, "remove", {"id": world.rec})]

    for status, got in _run(world, go):
        assert status == 403 and got["code"] == "read_only", got
    assert request.reads == 0, "a refused write read the body"
    assert _records(world, world.pid) == before
    assert _record_data(world, world.rec) == _DATA
    assert [r["reason"] for r in _audits(world, world.pid, ANA)] == ["read_only"] * 3


# ── e. A draft-only install never reaches a non-owner ──────────────────────


def test_r8_a_draft_only_install_never_reaches_a_non_owner(world) -> None:
    """Owen's second app has no published version. A private install that
    names Ana, with no version, is the one draft install that the resolve
    shows to a member who is not the owner: the sidebar read shows it to the
    member it names, with the DRAFT manifest. The viewer read refuses it, so
    Ana gets 404 on the route and at the door. The store refuses an org or a
    group install of a draft (``draft_not_private``)."""
    async def go() -> tuple[list[Any], list[tuple[int, Any]]]:
        status, made = await _call("create_package", world.a, OWEN, payload=_manifest(_mid()))
        assert status == 200, made
        draft = str(made["package"]["id"])
        async with tenant_session(world.a) as db:
            await store.install(db, app_id=draft, version=None, scope_subject=ANA_LOW,
                                scope_kind="private", installed_by=ANA_LOW, ends_at=None,
                                contributions=[])
        async with tenant_session(world.a) as db:
            seen = [r for r in await resolve.visible_installs(db, viewer=ANA)
                    if r.app_id == draft]
        answers = [await _call("get_package", world.a, who, draft) for who in (ANA, BEN)]
        return seen, [*answers, await _door(world.a, ANA, draft, "find", {})]

    seen, answers = _run(world, go)
    # The guard of viewer.py is load-bearing: the sidebar read shows the draft.
    assert [(r.scope_kind, r.version) for r in seen] == [("private", None)]
    for status, got in answers:
        assert (status, got) == (404, NOT_FOUND)


# ── f. A dead install gives 404 at both door checks ────────────────────────


@pytest.mark.parametrize("dead", ["paused", "archived", "expired", "app_archived"])
def test_r8_a_dead_install_gives_404_on_the_route_and_at_the_door(world, dead: str) -> None:
    if dead == "app_archived":
        _admin(world, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)",
               p=world.pid)
    elif dead == "expired":
        _admin(world, "UPDATE package_install SET ends_at = now() - interval '1 minute' "
               "WHERE id = CAST(:i AS uuid)", i=world.install)
    elif dead == "archived":
        # The CHECK package_install_archived_at needs the date of an archive.
        _admin(world, "UPDATE package_install SET state = 'archived', archived_at = now() "
               "WHERE id = CAST(:i AS uuid)", i=world.install)
    else:
        _admin(world, "UPDATE package_install SET state = 'paused' WHERE id = CAST(:i AS uuid)",
               i=world.install)

    async def go() -> list[tuple[int, Any]]:
        return [await _call("get_package", world.a, ANA, world.pid),
                await _door(world.a, ANA, world.pid, "find", {}),
                await _door(world.a, ANA, world.pid, "peek", {"id": world.rec})]

    for status, got in _run(world, go):
        assert (status, got) == (404, NOT_FOUND), dead
    assert _audits(world, world.pid, ANA) == []


def test_r8_a_pause_during_the_read_gives_404_at_the_second_check(world) -> None:
    async def pause() -> None:
        async with tenant_session(world.a) as db:
            assert await store.pause_install(db, install_id=world.install) is True

    request = _Request({"id": world.rec}, on_read=pause)
    status, got = _run(world, lambda: _door(world.a, ANA, world.pid, "peek", request=request))
    assert (status, got) == (404, NOT_FOUND)
    assert request.reads == 1
    assert _audits(world, world.pid, ANA) == []


# ── h. A newer version adds a field that a pinned viewer never sees ────────

_COST = {"key": "cost", "type": "number", "hot": True}
_COST_RULE = {"name": "cost_ok", "kind": "range", "field": "cost", "min": 0}


def test_r8_a_field_of_a_newer_version_never_reaches_a_pinned_viewer(world) -> None:
    """Fix round 1 (P2). The group installs v1, with ``visit{site}``. Then the
    owner adds the hot field ``cost`` and a rule on it, and publishes v2. The
    sync adds ``cost`` to the object row, and the group install stays at v1.
    Ana reads v1: no ``cost`` in the fields, the rules, the records or a
    filter, and no address of the writer."""
    mid = _mid()

    async def go() -> dict[str, Any]:
        pid = await _live(world.a, mid)
        status, got = await _call("install_package", world.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        v2 = _manifest(mid)
        v2["objects"][0]["fields"].append(_COST)
        v2["objects"][0]["rules"] = [_COST_RULE]
        assert (await _call("save_draft", world.a, OWEN, pid, payload=v2))[0] == 200
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
            assert obj is not None
            rec = await objects_store.create_record(
                db, OWEN, obj.id, {"site": "Plant 4, Hosur", "cost": 42}, package_id=pid,
                viewer=Viewer(OWEN))
            assert rec is not None
        return {
            "rid": rec.id,
            "viewer": await _call("get_package", world.a, ANA, pid),
            "owner": await _call("get_package", world.a, OWEN, pid),
            "find": await _door(world.a, ANA, pid, "find", {}),
            "peek": await _door(world.a, ANA, pid, "peek", {"id": rec.id}),
            "filter": await _door(world.a, ANA, pid, "find", {
                "filter": [{"field": "cost", "op": "gt", "value": 1}]}),
            "sort": await _door(world.a, ANA, pid, "find", {"sort": {"field": "cost"}}),
            "owner_find": await _door(world.a, OWEN, pid, "find", {}),
        }

    got = _run(world, go)
    status, viewer = got["viewer"]
    assert status == 200 and viewer["package"]["version"] == 1, viewer
    [obj] = viewer["objects"]
    assert [f["key"] for f in obj["fields"]] == ["site"] and obj["rules"] == []
    status, owner = got["owner"]
    assert status == 200 and [f["key"] for f in owner["objects"][0]["fields"]] == ["site", "cost"]
    assert [r["name"] for r in owner["objects"][0]["rules"]] == ["cost_ok"]
    status, page = got["find"]
    assert status == 200, page
    [row] = page["records"]
    assert row["data"] == {"site": "Plant 4, Hosur"}
    assert (row["created_by"], row["updated_by"]) == ("", "")
    status, one = got["peek"]
    assert status == 200 and one["record"]["data"] == {"site": "Plant 4, Hosur"}, one
    assert (one["record"]["created_by"], one["record"]["updated_by"]) == ("", "")
    for case in ("filter", "sort"):
        status, refused = got[case]
        assert status == 422 and refused["code"] == "query_field_unknown", (case, refused)
    seen = json.dumps([got["viewer"], got["find"], got["peek"]], default=str)
    assert "cost" not in seen and OWEN not in seen
    # The owner reads the newest version, as before.
    status, mine = got["owner_find"]
    assert status == 200 and mine["records"][0]["data"]["cost"] == 42


_TRAIL = [{"id": "trail", "uses": "object:visit.history"}]


def test_r8_a_viewer_reads_the_history_of_the_installed_keys_with_no_writer(world) -> None:
    """C4a-2 fix round 1. The group installs v1 with ``visit{site}`` and the
    history action. v2 adds ``cost``. Owen writes a record, a change of
    ``cost`` only and a change of ``site``, two of them through a workflow
    run. Ana reads the history through the door: the change of ``cost`` is not
    in the page, no key ``cost`` shows, and no actor and no ``via`` shows. The
    owner reads each row with each key and the writer."""
    mid = _mid()

    async def go() -> dict[str, Any]:
        status, got = await _call("create_package", world.a, OWEN,
                                  payload=_manifest(mid, extra=_TRAIL))
        assert status == 200, got
        pid = str(got["package"]["id"])
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        status, got = await _call("install_package", world.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        v2 = _manifest(mid, extra=_TRAIL)
        v2["objects"][0]["fields"].append(_COST)
        assert (await _call("save_draft", world.a, OWEN, pid, payload=v2))[0] == 200
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
            assert obj is not None
            rec = await objects_store.create_record(
                db, OWEN, obj.id, {"site": "Plant 4, Hosur", "cost": 42}, package_id=pid,
                viewer=Viewer(OWEN))
            assert rec is not None
            for data in ({"cost": 43}, {"site": "Plant 9, Hosur"}):
                await objects_store.apply_writes(
                    db, OWEN, package_id=pid, viewer=Viewer(OWEN), via=("workflow_run", "run-j2a"),
                    writes=[objects_store.Write("update", obj.id, rec.id, data)])
        return {"ana": await _door(world.a, ANA, pid, "trail", {"id": rec.id}),
                "ana_one": await _door(world.a, ANA, pid, "trail", {"id": rec.id, "limit": 1}),
                "owen": await _door(world.a, OWEN, pid, "trail", {"id": rec.id})}

    got = _run(world, go)
    status, ana = got["ana"]
    assert status == 200, ana
    assert [h["op"] for h in ana["history"]] == ["create", "update"]
    assert [h["changes"] for h in ana["history"]] == [
        {"site": {"old": None, "new": "Plant 4, Hosur"}},
        {"site": {"old": "Plant 4, Hosur", "new": "Plant 9, Hosur"}}]
    for row in ana["history"]:
        assert (row["actor"], row["via_kind"], row["via_id"]) == (None, None, None)
    seen = json.dumps(got["ana"], default=str)
    assert "cost" not in seen and OWEN not in seen and "run-j2a" not in seen
    # A page of one: the next page starts after the visible create, never at the
    # change of ``cost``.
    status, one = got["ana_one"]
    assert status == 200 and one["next"] == ana["history"][0]["id"], one
    status, owen = got["owen"]
    assert status == 200, owen
    assert [h["op"] for h in owen["history"]] == ["create", "update", "update"]
    assert owen["history"][1]["changes"] == {"cost": {"old": 42, "new": 43}}
    assert (owen["history"][1]["actor"], owen["history"][1]["via_kind"]) == (
        OWEN, "workflow_run")


# ── g. The cap of the reads of a viewer ────────────────────────────────────


def test_r8_past_the_cap_a_viewer_gets_503_and_the_owner_reads(world) -> None:
    invoke._READS_IN_FLIGHT[world.a] = invoke.READERS_PER_ORG

    async def go() -> tuple[Any, tuple[int, Any]]:
        token = bind_tenant(world.a)
        try:
            with pytest.raises(HTTPException) as refused:
                await invoke.invoke_action(world.pid, "find", request=_Request({}),
                                           user=_user(world.a, ANA))
        finally:
            release_tenant(token)
        return refused.value, await _door(world.a, OWEN, world.pid, "find", {})

    refused, (owner, page) = _run(world, go)
    assert refused.status_code == 503
    assert refused.detail == {"code": "store_busy", "message": invoke.READ_BUSY_MESSAGE}
    assert (refused.headers or {}).get("Retry-After") == invoke.BUSY_RETRY_AFTER
    assert owner == 200 and [r["id"] for r in page["records"]] == [world.rec]
    assert {world.a: invoke.READERS_PER_ORG} == invoke._READS_IN_FLIGHT


# ── SHARE-1a: the roles of an install, through the real door ────────────────

DIRECT_KEY = "share-1a-direct-key-share-1a-direct-key"
_CLERK = {"role": "clerk", "read": "all", "write": "all", "hide": ["salary"]}
_READER = {"role": "reader", "read": "all"}
_WORKER = {"role": "worker", "read": {"where": "who = $me"}, "write": "all"}


def _all(role: str) -> dict[str, str]:
    return {"role": role, "read": "all", "write": "all"}


_VERBS = ("get", "list", "create", "update", "delete")


def _roles_manifest(mid: str) -> dict[str, Any]:
    """`note` is open, and the others have access. `task` is the lines object of
    `job`. A helper writes a task and only reads a job. A lead does the reverse."""
    return {
        "studio": 1, "id": mid, "name": "Shift slips", "purpose": "Track the shifts of a team.",
        "roles": ["clerk", "reader", "worker", "helper", "lead"],
        "objects": [
            {"name": "note", "fields": [{"key": "text", "type": "text"}]},
            {"name": "slip", "fields": [
                {"key": "who", "type": "person", "hot": True}, {"key": "salary", "type": "number"},
                {"key": "text", "type": "text"}], "access": [_CLERK, _READER, _WORKER]},
            {"name": "job", "fields": [
                {"key": "title", "type": "text"},
                {"key": "tasks", "type": "relation", "to": "task", "lines": "job"}],
             "access": [_all("clerk"), _all("lead"), _READER, {"role": "helper", "read": "all"}]},
            {"name": "task", "fields": [
                {"key": "job", "type": "relation", "to": "job", "hot": True},
                {"key": "text", "type": "text"}],
             "access": [_all("clerk"), _all("helper"), {"role": "lead", "read": "all"}]},
        ],
        "shell": {"search": ["slip"]},
        "actions": [*({"id": f"{o}_{v}", "uses": f"object:{o}.{v}"}
                      for o in ("note", "slip", "job", "task") for v in _VERBS),
                    {"id": "note_done", "uses": "object:note.create", "set": {"text": "done"}}],
    }


async def _write_door(org: str, email: str, pid: str, action: str, payload: Any, *,
                      query: dict[str, str] | None = None, direct: bool = True,
                      on_read: Any = None) -> tuple[int, Any]:
    """The door with the proof of the BFF for *email*, as a click of the app sends."""
    request = _Request(payload, on_read)
    path = f"/studio/apps/{pid}/actions/{action}"
    request.url = SimpleNamespace(path=path)
    if direct:
        request.headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", path)}
    request.query_params = query or {}
    return await _door(org, email, pid, action, request=request)


async def _map(world: Any, pid: str, role_map: Any, scope: str = OPS) -> None:
    async with tenant_session(world.a) as db:
        found = await host_store.install_at_scope(
            db, app_id=pid, scope_kind="group", scope_subject=scope)
        assert found is not None
        await host_store.set_role_map(db, install_id=found.id, role_map=role_map)


async def _own(world: Any, pid: str, name: str, data: dict[str, Any]) -> str:
    """One record that Owen writes in the store."""
    async with tenant_session(world.a) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, OWEN, obj.id, data, package_id=pid,
                                                viewer=Viewer(OWEN))
    assert rec is not None
    return rec.id


@pytest.fixture
def rworld(world, monkeypatch):
    """Owen installs the app of :func:`_roles_manifest` for ``ops``, and each
    record event of the door goes to ``events``."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    invoke._IN_FLIGHT.clear()
    world.events = []

    async def _event(kind: str, payload: dict[str, Any], **_kw: Any) -> None:
        world.events.append((kind, payload))

    monkeypatch.setattr(invoke, "emit_record_event", _event)
    world.rmid = _mid()

    async def setup() -> None:
        status, got = await _call("create_package", world.a, OWEN,
                                  payload=_roles_manifest(world.rmid))
        assert status == 200, got
        world.app = str(got["package"]["id"])
        status, got = await _call("publish", world.a, OWEN, world.app, payload={})
        assert status == 200, got
        status, got = await _call("install_package", world.a, OWEN, world.app,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        world.slip = await _own(world, world.app, "slip",
                                {"who": ANA_LOW, "salary": 10, "text": "a"})
        world.slip2 = await _own(world, world.app, "slip",
                                 {"who": BEN, "salary": 20, "text": "b"})
        world.job = await _own(world, world.app, "job", {"title": "Paint"})
        world.note = await _own(world, world.app, "note", {"text": "n"})

    _run(world, setup)
    yield world
    invoke._IN_FLIGHT.clear()


# ── SHARE-1c-1: the ask, the approval and the spend of a chat ───────────────


def _plain(got: tuple[int, Any]) -> tuple[int, Any]:
    """The answer of the door, with the body of a 202 read."""
    status, body = got
    return (body.status_code, json.loads(body.body)) if isinstance(body, Response) else (status, body)


def _cards(world: Any) -> int:
    """The Studio requests of Ana, Ben and Zed, in each state."""
    with world.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM pm_agent_runs WHERE app = 'studio' "
            "AND lower(member_email) LIKE :e"), {"e": _EMAIL_LIKE}).scalar_one())


def _drop_cards(world: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' "
                       "AND lower(member_email) LIKE :e"), {"e": _EMAIL_LIKE})


async def _ask(w: Any, action: str, body: Any, *, email: str = ANA, pid: str | None = None,
               org: str | None = None) -> tuple[int, Any]:
    return _plain(await _write_door(org or w.a, email, pid or w.app, action, body,
                                    query={"ask": "1"}, direct=False))


async def _approve(w: Any, rid: str, email: str = ANA) -> None:
    from gateway import app_requests

    async with tenant_session(w.a) as db:
        await app_requests.decide(db, org=w.a, member=email, request_id=rid,
                                  decision="approve", idempotency_key=uuid.uuid4().hex)


async def _asked(w: Any, action: str, body: Any, **kw: Any) -> str:
    """The id of an approved request of *body*."""
    status, got = await _ask(w, action, body, **kw)
    assert status == 202 and got["state"] == "awaiting", got
    await _approve(w, got["request_id"], kw.get("email", ANA))
    return str(got["request_id"])


async def _spend(w: Any, action: str, rid: str, *, email: str = ANA, pid: str | None = None,
                 org: str | None = None) -> tuple[int, Any]:
    return _plain(await _write_door(org or w.a, email, pid or w.app, action, None,
                                    query={"request_id": rid}, direct=False))


async def _state(w: Any, rid: str, email: str = ANA) -> Any:
    from gateway import app_requests

    async with tenant_session(w.a) as db:
        found = await app_requests.read_request(db, org=w.a, member=email, request_id=rid)
    return None if found is None else found["state"]


@pytest.fixture
def aworld(rworld, monkeypatch):
    """:func:`rworld`, with the requests on for each org."""
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    yield rworld
    _drop_cards(rworld)


async def _publish_v2(world: Any, change: Callable[[dict[str, Any]], None]) -> None:
    doc = _roles_manifest(world.rmid)
    change(doc)
    status, got = await _call("save_draft", world.a, OWEN, world.app, payload=doc)
    assert status == 200, got
    status, got = await _call("publish", world.a, OWEN, world.app, payload={})
    assert status == 200, got


def _codes(got: list[tuple[int, Any]]) -> list[tuple[int, Any]]:
    return [(s, d.get("code") if isinstance(d, dict) else d) for s, d in got]


def test_r8_a_mapped_group_member_writes_and_the_audit_names_the_member(rworld) -> None:
    w = rworld

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"clerk": [OPS]})
        made = await _write_door(w.a, ANA, w.app, "slip_create",
                                 {"data": {"who": BEN, "text": "new"}})
        rid = made[1]["record"]["id"]
        return [made,
                await _write_door(w.a, ANA, w.app, "slip_update", {"id": rid, "data": {"text": "x"}}),
                await _write_door(w.a, ANA, w.app, "slip_delete", {"id": rid}),
                await _door(w.a, ANA, w.app, "slip_list", {})]

    made, changed, gone, page = _run(w, go)
    assert [r[0] for r in (made, changed, gone, page)] == [200] * 4, (made, changed, gone, page)
    assert made[1]["record"]["data"] == {"who": BEN, "text": "new"}
    for answer in (made, changed):
        rec = answer[1]["record"]
        assert (rec["created_by"], rec["updated_by"]) == ("", "")
    rid = made[1]["record"]["id"]
    assert gone[1] == {"deleted": True, "id": rid} and _record_data(w, rid) is None
    assert {r["id"] for r in page[1]["records"]} == {w.slip, w.slip2}
    assert "salary" not in json.dumps(page[1], default=str)
    rows = _audits(w, w.app, ANA)
    assert [(r["action"], r["outcome"], r["viewer"], r["version"], r.get("record_id"))
            for r in rows[:3]] == [(a, "ran", True, 1, rid) for a in (
                "slip_create", "slip_update", "slip_delete")]
    assert [(k, p["actor"], p["record_id"]) for k, p in w.events] == [
        (f"studio.record.{k}", ANA, rid) for k in ("created", "updated", "deleted")]


def test_r8_a_member_in_no_subject_reads_no_row_and_writes_nothing(rworld) -> None:
    """Ana is in `ops` and sees the install, and the map names Ben only."""
    w = rworld

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"clerk": [BEN]})
        return [await _door(w.a, ANA, w.app, "slip_list", {}),
                await _door(w.a, ANA, w.app, "slip_get", {"id": w.slip}),
                await _write_door(w.a, ANA, w.app, "slip_create", {"data": {"text": "x"}}),
                await _write_door(w.a, ANA, w.app, "slip_update",
                                  {"id": w.slip, "data": {"text": "x"}}),
                await _write_door(w.a, ANA, w.app, "slip_delete", {"id": w.slip}),
                await _write_door(w.a, CAT, w.app, "slip_delete", {"id": w.slip}),
                await _write_door(w.b, ZED, w.app, "slip_delete", {"id": w.slip})]

    page, *rest = _run(w, go)
    assert page[0] == 200 and page[1]["records"] == ()
    assert _codes(rest) == [(404, NOT_FOUND), *[(403, "read_only")] * 3, *[(404, NOT_FOUND)] * 2]
    assert rest[1][1]["message"] == invoke.REFUSALS["read_only"]
    assert _record_data(w, w.slip)["text"] == "a"


def test_r8_a_member_who_leaves_the_group_loses_the_role_at_the_next_call(rworld) -> None:
    """The map names `eng` as clerk. Ana joins it, writes, and leaves it. A leave
    during the body read stops the write at the second check."""
    w = rworld
    body = {"id": w.slip, "data": {"text": "x"}}

    def member(on: bool) -> None:
        if on:
            _admin(w, "INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT "
                   "g.id, u.id, g.organization_id FROM org_group g, app_user u "
                   "WHERE g.slug = :s AND u.email = :e", s=ENG.removeprefix("group:"), e=ANA)
        else:
            _admin(w, "DELETE FROM org_group_member m USING org_group g, app_user u WHERE "
                   "m.group_id = g.id AND m.user_id = u.id AND g.slug = :s AND u.email = :e",
                   s=ENG.removeprefix("group:"), e=ANA)

    async def leave() -> None:
        member(False)

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"clerk": [ENG]})
        out = [await _write_door(w.a, ANA, w.app, "slip_update", body)]
        member(True)
        out.append(await _write_door(w.a, ANA, w.app, "slip_update", body))
        out.append(await _write_door(w.a, ANA, w.app, "slip_delete", {"id": w.slip}, on_read=leave))
        out.append(await _door(w.a, ANA, w.app, "slip_get", {"id": w.slip}))
        return out

    got = _run(w, go)
    assert _codes(got) == [(403, "read_only"), (200, None), (403, "read_only"), (404, NOT_FOUND)]
    assert _record_data(w, w.slip)["text"] == "x"


def test_r8_no_role_and_no_actor_comes_from_a_body(rworld) -> None:
    w = rworld

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"reader": [OPS]})
        return [await _write_door(w.a, ANA, w.app, "slip_delete",
                                  {"id": w.slip, "roles": ["clerk"], "viewer": OWEN}),
                await _door(w.a, ANA, w.app, "slip_list", {"roles": ["clerk"]})]

    got = _run(w, go)
    assert got[0][0] == 403 and got[1][0] == 422


def test_r8_two_roles_together_do_not_widen_the_write(rworld) -> None:
    """Finding 1 at the door. The reader role shows `salary`, and the clerk role
    that writes hides it."""
    w = rworld

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"clerk": [ANA], "reader": [OPS]})
        return [await _door(w.a, ANA, w.app, "slip_get", {"id": w.slip}),
                await _write_door(w.a, ANA, w.app, "slip_update",
                                  {"id": w.slip, "data": {"salary": 99}}),
                await _write_door(w.a, ANA, w.app, "slip_create", {"data": {"salary": 99}}),
                await _write_door(w.a, ANA, w.app, "slip_update",
                                  {"id": w.slip, "data": {"text": "ok"}})]

    seen, *writes = _run(w, go)
    assert seen[1]["record"]["data"]["salary"] == 10
    assert _codes(writes) == [(422, "access_denied")] * 2 + [(200, None)]
    assert _record_data(w, w.slip) == {"who": ANA_LOW, "salary": 10, "text": "ok"}


def test_r8_a_row_rule_binds_the_write_of_a_worker(rworld) -> None:
    w = rworld

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"worker": [OPS]})
        return [await _write_door(w.a, ANA, w.app, "slip_update",
                                  {"id": rid, "data": {"text": "mine"}})
                for rid in (w.slip, w.slip2)]

    assert [s for s, _ in _run(w, go)] == [200, 404]
    assert _record_data(w, w.slip2)["text"] == "b"


def test_r8_an_open_object_takes_a_write_from_the_editor_only(rworld) -> None:
    """Finding 4. A declared `set` runs for the editor too (finding 5)."""
    w = rworld
    calls = [("note_create", {"data": {"text": "x"}}), ("note_done", {}),
             ("note_update", {"id": w.note, "data": {"text": "y"}})]

    async def go() -> list[list[tuple[int, Any]]]:
        out = []
        for role_map in ({"clerk": [OPS]}, {"+editor": [OPS]}):
            await _map(w, w.app, role_map)
            out.append([await _write_door(w.a, ANA, w.app, a, b) for a, b in calls])
        out.append([await _write_door(w.a, ANA, w.app, "slip_update",
                                      {"id": w.slip, "data": {"text": "y"}}),
                    await _door(w.a, ANA, w.app, "slip_get", {"id": w.slip})])
        return out

    plain, editor, slip = _run(w, go)
    assert _codes(plain) == [(403, "read_only")] * 3
    assert [s for s, _ in editor] == [200] * 3, editor
    assert editor[1][1]["record"]["data"] == {"text": "done"}
    # `slip` has access, so the editor adds nothing there.
    assert _codes(slip) == [(403, "read_only"), (404, NOT_FOUND)]


def test_r8_a_save_with_lines_and_a_line_on_a_parent_that_the_member_only_reads(rworld) -> None:
    """Finding 6 at the door. No roll-up reads the task. Ben writes tasks as a
    helper and only reads the job, so he cannot add, change or delete one."""
    w = rworld

    async def go() -> dict[str, tuple[int, Any]]:
        await _map(w, w.app, {"clerk": [ANA], "helper": [BEN], "+editor": [BEN]})
        saved = await _write_door(w.a, ANA, w.app, "job_create", {"data": {
            "title": "Roof", "tasks": [{"data": {"text": "one"}}, {"data": {"text": "two"}}]}})
        assert saved[0] == 200, saved
        job, (one, _two) = saved[1]["record"]["id"], saved[1]["lines"]["tasks"]
        return {
            "saved": saved,
            "add": await _write_door(w.a, BEN, w.app, "task_create",
                                     {"data": {"job": {"id": job}, "text": "x"}}),
            "change": await _write_door(w.a, BEN, w.app, "task_update",
                                        {"id": one, "data": {"text": "x"}}),
            "drop": await _write_door(w.a, BEN, w.app, "task_delete", {"id": one}),
            "clerk": await _write_door(w.a, ANA, w.app, "task_delete", {"id": one}),
        }

    got = _run(w, go)
    assert (got["saved"][1]["record"]["created_by"], got["saved"][1]["record"]["updated_by"]) == ("", "")
    for case in ("add", "change", "drop"):
        assert got[case][0] == 422 and got[case][1]["code"] == "field_invalid", (case, got[case])
    assert got["clerk"][0] == 200, got["clerk"]


def test_r8_a_line_object_that_the_role_does_not_write_refuses_the_whole_save(rworld) -> None:
    """Ana writes a job as a lead, and she only reads a task."""
    w = rworld

    async def go() -> tuple[int, Any]:
        await _map(w, w.app, {"lead": [ANA]})
        return await _write_door(w.a, ANA, w.app, "job_create", {"data": {
            "title": "Roof", "tasks": [{"data": {"text": "one"}}]}})

    before = _records(w, w.app)
    status, got = _run(w, go)
    assert status == 422 and got["code"] == "access_denied", got
    assert _records(w, w.app) == before


def test_r8_a_part_of_a_newer_version_never_takes_or_names_a_write(rworld) -> None:
    """Finding 3. Version 2 adds a field, a required rule on it and a rule on an old
    field. The install stays at version 1."""
    w = rworld

    def change(doc: dict[str, Any]) -> None:
        doc["objects"][0]["fields"].append({"key": "cost", "type": "number", "hot": True})
        doc["objects"][0]["rules"] = [
            {"name": "secret_rule", "kind": "unique", "fields": ["cost"]}]
        doc["objects"][3]["fields"].append({"key": "cost", "type": "number"})

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"+editor": [OPS], "clerk": [OPS]})
        await _publish_v2(w, change)
        rid = await _own(w, w.app, "note", {"text": "n", "cost": 42})
        return [
            await _write_door(w.a, ANA, w.app, "note_create", {"data": {"text": "x", "cost": 1}}),
            await _write_door(w.a, ANA, w.app, "note_create", {"data": {"text": "x", "ghost": 1}}),
            await _write_door(w.a, ANA, w.app, "job_create", {"data": {
                "title": "t", "tasks": [{"data": {"text": "a", "cost": 1}}]}}),
            await _write_door(w.a, ANA, w.app, "note_update", {"id": rid, "data": {"text": "y"}}),
            await _write_door(w.a, OWEN, w.app, "note_update", {"id": rid, "data": {"cost": 43}}),
        ]

    new, ghost, line, kept, owner = _run(w, go)
    assert new == ghost == line and new[0] == 422, (new, ghost, line)
    assert new[1]["message"] == invoke.NOT_INSTALLED_TEXT and new[1]["fieldErrors"] == []
    assert kept[0] == 200 and kept[1]["record"]["data"] == {"text": "y"}
    # The owner runs version 2, as before.
    assert owner[0] == 200 and owner[1]["record"]["data"] == {"text": "y", "cost": 43}


def test_r8_a_refusal_by_a_rule_of_a_newer_version_names_nothing_of_it(rworld) -> None:
    w = rworld
    old = {"name": "short", "kind": "unique", "fields": ["text"]}

    def one(doc: dict[str, Any]) -> None:
        doc["objects"][0]["fields"][0]["hot"] = True
        doc["objects"][0]["rules"] = [old]

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"+editor": [OPS]})
        await _publish_v2(w, one)
        twice = [await _write_door(w.a, ANA, w.app, "note_create", {"data": {"text": "n"}})]
        # Now the install takes version 2, which declares the rule.
        status, got = await _call("install_package", w.a, OWEN, w.app,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 200, got
        twice.append(await _write_door(w.a, ANA, w.app, "note_create", {"data": {"text": "n"}}))
        return twice

    hidden, shown = _run(w, go)
    assert hidden[0] == 422 and hidden[1]["message"] == invoke.NEWER_RULE_TEXT, hidden
    assert hidden[1]["rule"] is None and "short" not in json.dumps(hidden[1])
    assert shown[0] == 422 and shown[1]["rule"] == "short", shown


def test_r8_a_changed_access_answers_app_changed_until_the_install_moves(rworld) -> None:
    """Finding 2 at the door. Version 2 opens `slip`. A member of version 1 reads
    and writes nothing of it. The map stays when the install takes version 2."""
    w = rworld

    def change(doc: dict[str, Any]) -> None:
        del doc["objects"][1]["access"]

    async def calls() -> list[tuple[int, Any]]:
        return [await _door(w.a, ANA, w.app, "slip_list", {}),
                await _door(w.a, ANA, w.app, "slip_get", {"id": w.slip}),
                await _write_door(w.a, ANA, w.app, "slip_update",
                                  {"id": w.slip, "data": {"text": "x"}})]

    async def go() -> tuple[Any, Any, Any]:
        await _map(w, w.app, {"clerk": [OPS], "+editor": [OPS]})
        await _publish_v2(w, change)
        old = await calls()
        other = await _door(w.a, ANA, w.app, "note_list", {})
        status, got = await _call("install_package", w.a, OWEN, w.app, payload={
            "scope": OPS}, grants=PUBLISHER)
        assert status == 200, got
        return old, other, await calls()

    old, other, new = _run(w, go)
    assert _codes(old) == [(409, "app_changed")] * 3
    assert {d["message"] for _, d in old} == {invoke.ACCESS_CHANGED_TEXT}
    assert other[0] == 200
    assert [s for s, _ in new] == [200] * 3, new
    assert [(r["outcome"], r["reason"]) for r in _audits(w, w.app, ANA)[:3]] == [
        ("refused", "app_changed")] * 3


def test_r8_a_preview_and_a_workflow_write_of_a_viewer_stay_closed(aworld, monkeypatch) -> None:
    """Finding 5 of the audit, with a role that writes the object. SHARE-1c-1 changed this
    test on purpose: an ask opens a card now, a spend of an unknown request is 404, and a
    call with no proof says ``approval_required``. Each preview stays ``read_only``, and a
    workflow finds no app. Nothing is written."""
    w = aworld

    async def holds(*_a: Any) -> bool:
        return True

    monkeypatch.setattr(invoke, "_holds_studio", holds)
    body = {"id": w.slip, "data": {"text": "x"}}

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"clerk": [OPS], "+editor": [OPS]})
        door = [await _write_door(w.a, ANA, w.app, "slip_update", body, query=q, direct=d)
                for q, d in (({"preview": "1"}, True), ({"preview": "1"}, False),
                             ({"ask": "1"}, False), ({"request_id": str(uuid.uuid4())}, False),
                             ({}, False))]
        token = bind_tenant(w.a)
        try:
            flow = await invoke.run_workflow_write(
                organization_id=w.a, member=ANA, package_id=w.app, action="slip_update",
                data=body["data"], record_id=w.slip, run_id=str(uuid.uuid4()), node_id="n1",
                expected_digest=invoke.workflow_write_digest(
                    package_id=w.app, action="slip_update", uses="object:slip.update",
                    record_id=w.slip, data=body["data"]), decision_id=str(uuid.uuid4()))
        finally:
            release_tenant(token)
        return [*door, (0, flow)]

    *door, (_, flow) = _run(w, go)
    assert _codes([*door[:2], *door[3:]]) == [
        (403, "read_only"), (403, "read_only"), (404, "request_not_found"),
        (403, "approval_required")]
    assert door[4][1]["message"] == invoke.APPROVAL_ASK
    assert door[2][1].status_code == 202
    # A workflow runs an app of its owner only, so it finds no app of Owen.
    assert (flow["ok"], flow["code"]) == (False, "not_found"), flow
    assert _record_data(w, w.slip)["text"] == "a"


def test_r8_the_flag_off_gives_the_answers_of_before(rworld, monkeypatch) -> None:
    """The map stays in the row. With the flag off, or with another org on it, the
    member has no role: each write is `read_only`, and the open object reads."""
    w = rworld
    _run(w, lambda: _map(w, w.app, {"clerk": [OPS], "+editor": [OPS]}))
    for listed in ("", w.b):
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", listed)

        async def go() -> list[tuple[int, Any]]:
            return [await _write_door(w.a, ANA, w.app, "slip_update",
                                      {"id": w.slip, "data": {"text": "x"}}),
                    await _write_door(w.a, ANA, w.app, "note_create", {"data": {"text": "x"}}),
                    await _door(w.a, ANA, w.app, "slip_list", {}),
                    await _door(w.a, ANA, w.app, "note_list", {})]

        one, two, slips, notes = _run(w, go)
        for status, got in (one, two):
            assert status == 403 and got == {
                "code": "read_only", "message": invoke.REFUSALS["read_only"]}
        assert slips[0] == 200 and slips[1]["records"] == ()
        assert [r["id"] for r in notes[1]["records"]] == [w.note]


def test_r8_only_the_map_of_the_widest_install_counts(rworld) -> None:
    """Ana sees the app through `ops`, and through `eng` once she is in it. The
    older group install wins, so the map of the other install gives nothing."""
    w = rworld
    _admin(w, "INSERT INTO org_group_member (group_id, user_id, organization_id) SELECT g.id, "
           "u.id, g.organization_id FROM org_group g, app_user u WHERE g.slug = :s AND "
           "u.email = :e", s=ENG.removeprefix("group:"), e=ANA)

    async def go() -> tuple[int, Any]:
        status, got = await _call("install_package", w.a, OWEN, w.app, payload={
            "scope": ENG}, grants=PUBLISHER)
        assert status == 201, got
        await _map(w, w.app, {"clerk": [ANA]}, ENG)
        return await _write_door(w.a, ANA, w.app, "slip_update",
                                 {"id": w.slip, "data": {"text": "x"}})

    assert _codes([_run(w, go)]) == [(403, "read_only")]


# ── SHARE-1f: `can` is what the door allows ─────────────────────────────────

#: `chief` only reads, so its person field is guarded for a worker.
_CHIEF = {"role": "chief", "read": {"where": "boss = $me"}}
_CARD = {"role": "carder", "read": "all", "write": "all", "reveal": ["card"]}
_POSTER = "test_poster"


def _can_manifest(mid: str, *, core: bool = False, uses: str | None = None) -> dict[str, Any]:
    """Each kind of object of `can`. `log` is append-only, `ledger` and `books` are
    written by a logic module, and `part` declares two verbs only. `card` is
    sensitive with a grant that reveals it, and `phone` is sensitive on an open
    object. `site_total` adds the parts, so a write of a part reads its parent.

    The clerk cannot make a `ticket` (the required `code` is hidden), a `quote` (a
    formula reads the hidden `rate`, so `qty` is blocked) or a `bin` (its total reads
    crates that the clerk does not see). The initial state of a `job` is filled, so
    the hidden `state` stops nobody. A worker of `own` cannot name itself."""
    def cols(*more: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"key": "text", "type": "text"}, *more]

    objects = [
        {"name": "note", "fields": cols({"key": "phone", "type": "text", "sensitivity": "personal"})},
        {"name": "slip", "fields": cols(
            {"key": "who", "type": "person", "hot": True},
            {"key": "boss", "type": "person", "hot": True}, {"key": "salary", "type": "number"},
            {"key": "card", "type": "text", "sensitivity": "restricted"}),
         "access": [_CLERK, _READER, _WORKER, _CHIEF, _CARD]},
        {"name": "log", "append_only": True, "fields": cols()},
        {"name": "ledger", "writer": _POSTER, "fields": cols()},
        {"name": "books", "writer": _POSTER, "fields": cols(), "access": [_READER]},
        {"name": "site_total", "fields": cols({"key": "n", "type": "number"}), "rules": [
            {"name": "parts", "kind": "rollup", "target": "n", "source": "part", "via": "site",
             "agg": "count"}]},
        {"name": "part", "fields": cols(
            {"key": "site", "type": "relation", "to": "site_total", "hot": True})},
        {"name": "ticket", "fields": cols({"key": "code", "type": "text", "required": True}),
         "access": [{**_all("clerk"), "hide": ["code"]}, _all("carder"), _READER]},
        {"name": "own", "fields": cols({"key": "who", "type": "person", "hot": True}),
         "access": [{**_WORKER, "hide": ["who"]}, _all("carder")]},
        {"name": "job", "fields": cols(
            {"key": "state", "type": "select", "options": ["open", "shut"], "required": True}),
         "access": [{**_all("clerk"), "hide": ["state"]}, _all("carder")], "rules": [
             {"name": "flow", "kind": "state_machine", "field": "state", "initial": "open",
              "moves": [{"from": "open", "to": "shut"}]}]},
        {"name": "quote", "fields": cols(
            {"key": "qty", "type": "number", "required": True}, {"key": "rate", "type": "number"},
            {"key": "total", "type": "number"}),
         "access": [{**_all("clerk"), "hide": ["rate"]}, _all("carder")], "rules": [
             {"name": "total", "kind": "formula", "target": "total",
              "expr": {"fn": "mul", "args": [{"ref": "qty"}, {"ref": "rate"}]}, "rounding": "half_up"}]},
        {"name": "crate", "fields": cols(
            {"key": "bin", "type": "relation", "to": "bin", "hot": True}),
         "access": [_all("carder")]},
        {"name": "bin", "fields": cols(
            {"key": "size", "type": "number", "required": True}, {"key": "held", "type": "number"},
            {"key": "left", "type": "number"}),
         "access": [_all("clerk"), _all("carder")], "rules": [
             {"name": "held", "kind": "rollup", "target": "held", "source": "crate", "via": "bin",
              "agg": "count"},
             {"name": "left", "kind": "formula", "target": "left",
              "expr": {"fn": "sub", "args": [{"ref": "size"}, {"ref": "held"}]}, "rounding": "half_up"}]},
    ]
    # `wage` has a formula over a restricted key, so the level rises with it.
    objects.append({"name": "wage", "fields": cols(
        {"key": "base", "type": "number", "sensitivity": "restricted"},
        {"key": "twice", "type": "number", "sensitivity": "restricted"}),
        "access": [_all("clerk"), {**_all("carder"), "reveal": ["base", "twice"]}], "rules": [
            {"name": "twice", "kind": "formula", "target": "twice",
             "expr": {"fn": "add", "args": [{"ref": "base"}, {"ref": "base"}]}, "rounding": "half_up"}]})
    # `shelf` is an open `bin`: its total reads crates that `+editor` alone does not see.
    crate = next(o for o in objects if o["name"] == "crate")
    shelf = json.loads(json.dumps({k: v for k, v in next(
        o for o in objects if o["name"] == "bin").items() if k != "access"}))
    shelf["name"], shelf["rules"][0]["via"] = "shelf", "shelf"
    crate["fields"].append({"key": "shelf", "type": "relation", "to": "shelf", "hot": True})
    objects.append(shelf)
    verbs = {"part": ("list", "create")}
    return {"studio": 1, "id": mid, "name": "Slips", "purpose": "Track the slips of a team.",
            "roles": ["clerk", "reader", "worker", "chief", "carder"], "objects": objects,
            "actions": [*({"id": f"{o['name']}_{v}", "uses": f"object:{o['name']}.{v}"}
                          for o in objects for v in verbs.get(o["name"], _VERBS)),
                        {"id": "post", "uses": f"logic:{_POSTER}"},
                        *([{"id": "deals", "uses": "crm.list_deals"}] if core else []),
                        *([{"id": "stock", "uses": uses}] if uses else [])]}


@pytest.fixture
def cworld(world, monkeypatch):
    """Owen installs the app of :func:`_can_manifest` for ``ops``, with one record of
    each object. The field level flag is on for org A."""
    from gateway.studio import logic

    from tests.unit.test_studio_append_only_r8 import _poster

    for name, value in (("studio_app_roles_orgs", world.a), ("studio_direct_key", DIRECT_KEY),
                        ("studio_field_sensitivity_orgs", world.a), ("studio_logic_orgs", world.a),
                        ("studio_core_reads_orgs", world.a)):
        monkeypatch.setattr(get_settings(), name, value)
    monkeypatch.setitem(logic.MODULES, _POSTER, _poster())
    invoke._IN_FLIGHT.clear()

    async def _event(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(invoke, "emit_record_event", _event)

    async def app(**kind: Any) -> str:
        world.cmid = _mid()
        status, got = await _call("create_package", world.a, OWEN,
                                  payload=_can_manifest(world.cmid, **kind))
        assert status == 200, got
        pid = str(got["package"]["id"])
        status, got = await _call("publish", world.a, OWEN, pid, payload={})
        assert status == 200, got
        status, got = await _call("install_package", world.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        return pid

    world.new_app = app
    yield world
    invoke._IN_FLIGHT.clear()


#: The other keys of a record of each object that needs more than ``text``.
_MORE: dict[str, dict[str, Any]] = {
    "slip": {"who": ANA_LOW}, "own": {"who": ANA_LOW}, "ticket": {"code": "c1"},
    "quote": {"qty": 2}, "bin": {"size": 9}, "shelf": {"size": 9}}


async def _seed(w: Any, pid: str, name: str) -> str:
    """One new record of *name* that each role with a row rule reads."""
    data: dict[str, Any] = {"text": "a", **_MORE.get(name, {})}
    if name == "slip":
        data["boss"] = ANA_LOW
    async with tenant_session(w.a) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        [rec] = await objects_store.apply_writes(
            db, OWEN, package_id=pid, viewer=Viewer(OWEN), logic_module=obj.writer,
            writes=[objects_store.Write("create", obj.id, data=data)])
    return rec.id


def _creates(name: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """The bodies of a create: with the other keys of the object, and with none of
    them. The roles of the member decide which of the two the store takes."""
    more = _MORE.get(name)
    return [{"data": data}] if more is None else [{"data": {**more, **data}}, {"data": data}]


async def _verbs_of_the_door(w: Any, pid: str, email: str, name: str) -> list[str]:
    """The verbs of *name* that the REAL door runs for *email*, on a record that the
    owner just made. It copies no rule: it only calls the door."""
    out = []
    for verb in ("list", "get", "create", "update", "delete"):
        rid = await _seed(w, pid, name)
        bodies = {"list": [{}], "get": [{"id": rid}], "delete": [{"id": rid}],
                  "create": _creates(name, {"text": "x"}),
                  "update": [{"id": rid, "data": {"text": "y"}}]}[verb]
        answers = [await _write_door(w.a, email, pid, f"{name}_{verb}", b) for b in bodies]
        # A list of a member with no role is an empty page, and it is no read.
        if any(s == 200 and (verb != "list" or got["records"]) for s, got in answers):
            out.append(verb)
    return out


async def _closed_of_the_door(w: Any, pid: str, email: str) -> list[str]:
    """The keys of ``slip`` that the real door takes in no create and no update. A
    person key also tries the member, because a row rule can allow no other name."""
    values = {"text": "z", "who": BEN, "boss": BEN, "salary": 7, "card": "4111"}
    out = []
    for key, value in values.items():
        rid = await _seed(w, pid, "slip")
        status, _ = await _write_door(w.a, email, pid, "slip_update", {
            "id": rid, "data": {key: value}})
        made = [(await _write_door(w.a, email, pid, "slip_create", b))[0]
                for v in ((value, ANA_LOW) if value == BEN else (value,))
                for b in _creates("slip", {key: v})]
        if status != 200 and 200 not in made:
            out.append(key)
    return sorted(out)


async def _can(w: Any, pid: str, email: str = ANA) -> Any:
    status, got = await _call("get_package", w.a, email, pid)
    assert status == 200, got
    return got["package"].get("can")


@pytest.mark.parametrize("roles", [
    (), ("+editor",), ("clerk",), ("reader",), ("worker",), ("chief",), ("carder",),
    ("clerk", "reader"), ("worker", "chief"), ("clerk", "worker", "+editor")],
    ids=lambda r: "+".join(r) or "no role")
def test_r8_can_equals_what_the_door_allows(cworld, roles: tuple[str, ...]) -> None:
    """SHARE-1f, the key test. Each cell drives the real door, for each object, each
    verb and each role. Mutations: drop the writer check, the append-only check or
    the read check of ``viewer.can_do``, and this goes red."""
    w = cworld

    async def go() -> tuple[Any, dict[str, list[str]], list[str]]:
        pid = await w.new_app()
        await _map(w, pid, {r: [ANA] for r in roles})
        names = [o["name"] for o in _can_manifest("x")["objects"]]
        for name in names:
            await _seed(w, pid, name)
        can = await _can(w, pid)
        door = {n: await _verbs_of_the_door(w, pid, ANA, n) for n in names}
        return can, door, await _closed_of_the_door(w, pid, ANA)

    can, door, closed = _run(w, go)
    assert {n: c["verbs"] for n, c in can.items()} == door
    if set(door["slip"]) & {"create", "update"}:
        assert can["slip"]["closed"] == closed
    else:
        assert can["slip"]["closed"] == []
    # A create that can never save is out, and the other two write verbs stay.
    if roles == ("clerk",):
        gone = {n for n, v in door.items() if "update" in v and "create" not in v}
        assert gone == {"ticket", "quote", "bin"} and "create" in door["job"]
    if roles == ("+editor",):
        assert door["shelf"] == ["list", "get", "update", "delete"] and "create" in door["note"]
    if roles == ("worker",):
        assert door["own"] == ["list", "get", "update", "delete"]
    if roles == ("carder",):
        assert all("create" in door[n] for n in ("ticket", "own", "job", "quote", "bin"))
    # The world is not empty of a difference: the reads and the writes both move.
    assert door["note"][:2] == ["list", "get"] and ("create" in door["note"]) == ("+editor" in roles)
    assert "@" not in json.dumps(can) and "group:" not in json.dumps(can)
    for role in roles:
        assert f'"{role}"' not in json.dumps(can)


#: The full data of a record of each object, so that no key is empty for the owner.
_FULL: dict[str, list[dict[str, Any]]] = {
    "note": [{"phone": "123"}],
    "slip": [{"who": a, "boss": b, "salary": 7, "card": "41"}
             for a, b in ((ANA_LOW, BEN), (BEN, ANA_LOW), (ANA_LOW, ANA_LOW))],
    "own": [{"who": ANA_LOW}], "ticket": [{"code": "c1"}], "job": [{}], "log": [{}],
    "ledger": [{}], "books": [{}], "site_total": [{}], "quote": [{"qty": 2, "rate": 3}],
    "bin": [{"size": 9}], "shelf": [{"size": 9}], "wage": [{"base": 5}]}


async def _hidden_of_the_door(w: Any, pid: str, email: str) -> dict[str, list[str]]:
    """The keys of each object that some record hides from *email* in the answer of the
    REAL door, or each key when *email* reads no record. It copies no rule."""
    out: dict[str, list[str]] = {}
    for obj in _can_manifest("x")["objects"]:
        name, keys = obj["name"], {f["key"] for f in obj["fields"]}
        if name == "part":
            continue
        status, mine = await _write_door(w.a, email, pid, f"{name}_list", {})
        assert status == 200, mine
        status, full = await _write_door(w.a, OWEN, pid, f"{name}_list", {})
        assert status == 200 and full["records"], (name, full)
        for rec in full["records"]:
            empty = {k for k in keys if rec["data"].get(k) is None}
            assert not empty, (name, empty)
        out[name] = sorted(keys if not mine["records"] else {
            k for r in mine["records"] for k in keys if r["data"].get(k) is None})
    return out


@pytest.mark.parametrize("roles", [
    (), ("+editor",), ("clerk",), ("reader",), ("worker",), ("chief",), ("carder",),
    ("clerk", "reader"), ("worker", "chief"), ("clerk", "carder")],
    ids=lambda r: "+".join(r) or "no role")
def test_r8_the_unread_keys_equal_what_the_door_hides(cworld, roles: tuple[str, ...]) -> None:
    """SHARE-1f-2. Both ways, for each role and each object: a key of ``unread`` is
    absent from the answer on some record, and each other key shows on each record.
    ``wage`` has levels and a formula over one, and ``quote`` a formula of a hidden key.
    Mutations: answer ``scope.maybe_hidden()`` (no formula and no roll-up), or drop the
    branch of a member who reads no record, and this goes red."""
    w = cworld

    async def go() -> tuple[Any, dict[str, list[str]]]:
        pid = await w.new_app()
        await _map(w, pid, {r: [ANA] for r in roles})
        ids: dict[str, str] = {}
        async with tenant_session(w.a) as db:
            for name, all_data in _FULL.items():
                obj = await objects_store.get_object_by_name(db, name, package_id=pid)
                for data in all_data:
                    [rec] = await objects_store.apply_writes(
                        db, OWEN, package_id=pid, viewer=Viewer(OWEN), logic_module=obj.writer,
                        writes=[objects_store.Write("create", obj.id, data={"text": "a", **data})])
                    ids[name] = rec.id
        for name, data in (("crate", {"bin": {"id": ids["bin"]}, "shelf": {"id": ids["shelf"]}}),
                           ("part", {"site": {"id": ids["site_total"]}})):
            await _own(w, pid, name, {"text": "a", **data})
        return await _can(w, pid), await _hidden_of_the_door(w, pid, ANA)

    can, door = _run(w, go)
    assert {n: can[n]["unread"] for n in door} == door
    if roles == ("clerk",):
        assert door["wage"] == ["base", "twice"] and door["quote"] == ["rate", "total"]
        assert door["bin"] == ["held", "left"] and door["slip"] == ["card", "salary"]
    if roles == ("carder",):
        assert door["wage"] == [] and "card" not in door["slip"]
    if not roles:
        assert door["note"] == [] and door["slip"] == ["boss", "card", "salary", "text", "who"]


def test_r8_a_lines_key_is_closed_when_the_member_writes_no_line(rworld) -> None:
    """SHARE-1f-2, C13. The clerk writes a job and its tasks. The lead writes the job
    only, and the door refuses the whole save (``access_denied``). Mutation: drop
    ``_saves_lines`` from ``viewer.can_do``, and this goes red."""
    w = rworld

    async def go() -> list[Any]:
        out = []
        for role in ("clerk", "lead", "helper"):
            await _map(w, w.app, {role: [ANA]})
            saved = await _write_door(w.a, ANA, w.app, "job_create", {"data": {
                "title": "Roof", "tasks": [{"data": {"text": "one"}}]}})
            out.append((saved[0], (await _can(w, w.app))["job"]["closed"]))
        return out

    assert _run(w, go) == [(200, []), (422, ["tasks"]), (403, [])]


def test_r8_the_door_takes_no_line_under_a_closed_lines_key(rworld) -> None:
    """SHARE-1f-2 round 5. The lead writes the job only. The door refuses a line that is
    there, also when its value did not change, and it takes an empty list. So the bridge
    of a code screen stops such a line (``ccBridge.shutKey``)."""
    w = rworld

    async def go() -> list[Any]:
        await _map(w, w.app, {"clerk": [ANA]})
        status, made = await _write_door(w.a, ANA, w.app, "job_create", {"data": {
            "title": "Roof", "tasks": [{"data": {"text": "one"}}]}})
        assert status == 200, made
        job, line = made["record"]["id"], made["lines"]["tasks"][0]
        out = []
        for role in ("clerk", "lead"):
            await _map(w, w.app, {role: [ANA]})
            for lines in ([{"id": line, "data": {"text": "one"}}], []):
                got = await _write_door(w.a, ANA, w.app, "job_update", {
                    "id": job, "data": {"title": "Roof", "tasks": lines}})
                out.append((got[0], got[1].get("code")))
        return out

    assert _run(w, go) == [(200, None), (200, None), (422, "access_denied"), (200, None)]


def _lines_manifest(mid: str) -> dict[str, Any]:
    """`part` and `kid` declare a list only, so no role has a write verb of them. The
    clerk writes both through `job`. `code` is required and hidden from the clerk, so
    no new `part` of the clerk saves. The mate hides the lines key `parts` and `memo`."""
    def link(more: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"key": "job", "type": "relation", "to": "job", "hot": True},
                {"key": "text", "type": "text"}, *more]

    return {
        "studio": 1, "id": mid, "name": "Job parts", "purpose": "Track the parts of a job.",
        "roles": ["clerk", "chief", "mate", "eye"],
        "objects": [
            {"name": "job", "fields": [
                {"key": "title", "type": "text"}, {"key": "memo", "type": "text"},
                {"key": "parts", "type": "relation", "to": "part", "lines": "job"},
                {"key": "kids", "type": "relation", "to": "kid", "lines": "job"}],
             "access": [_all("clerk"), _all("chief"), {**_all("mate"), "hide": ["memo", "parts"]},
                        {"role": "eye", "read": "all"}]},
            {"name": "part", "fields": link([
                {"key": "code", "type": "text", "required": True}, {"key": "price", "type": "number"}]),
             "access": [{**_all("clerk"), "hide": ["code", "price"]}, _all("chief"), _all("mate")]},
            {"name": "kid", "fields": link([]), "access": [_all("clerk"), _all("chief"), _all("mate")]}],
        "actions": [*({"id": f"job_{v}", "uses": f"object:job.{v}"} for v in _VERBS),
                    {"id": "part_list", "uses": "object:part.list"},
                    {"id": "kid_list", "uses": "object:kid.list"}]}


@pytest.fixture
def lworld(world, monkeypatch):
    """Owen installs the app of :func:`_lines_manifest` for ``ops``, with one job, one
    part and one kid."""
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    invoke._IN_FLIGHT.clear()

    async def _event(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(invoke, "emit_record_event", _event)

    async def setup() -> None:
        status, got = await _call("create_package", world.a, OWEN, payload=_lines_manifest(_mid()))
        assert status == 200, got
        world.app = str(got["package"]["id"])
        assert (await _call("publish", world.a, OWEN, world.app, payload={}))[0] == 200
        status, got = await _call("install_package", world.a, OWEN, world.app,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        world.job = await _own(world, world.app, "job", {"title": "Roof", "memo": "m"})
        link = {"job": {"id": world.job}, "text": "a"}
        world.part = await _own(world, world.app, "part", {**link, "code": "c1", "price": 5})
        world.kid = await _own(world, world.app, "kid", link)

    _run(world, setup)
    yield world
    invoke._IN_FLIGHT.clear()


#: A value for each key of a line.
_LINE = {"text": "x", "code": "c2", "price": 9}


def test_r8_can_says_which_lines_take_a_new_line_and_which_keys_they_close(lworld) -> None:
    """SHARE-1f-2 round 2. For each role and each lines key, the REAL door tries each
    new line (each subset of the keys) and each key of the line that is there.
    ``no_new`` equals the lines keys that take no new line, and ``closed`` of the child
    equals the keys that no line takes, although the child has no write verb.
    Mutations: answer an empty ``no_new``, or drop the ``lined`` loop of ``can_do``."""
    w = lworld

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        for role in ("clerk", "chief", "mate"):
            await _map(w, w.app, {role: [ANA]})
            can = await _can(w, w.app)
            door: dict[str, Any] = {"no_new": [], "refused": {}}
            for key, child, rid in (("parts", "part", w.part), ("kids", "kid", w.kid)):
                values = {k: v for k, v in _LINE.items() if child == "part" or k == "text"}

                async def save(line: dict[str, Any], key: str = key) -> int:
                    return (await _write_door(w.a, ANA, w.app, "job_update", {
                        "id": w.job, "data": {key: [line]}}))[0]

                bodies = [{k: v for i, (k, v) in enumerate(values.items()) if n & (1 << i)}
                          for n in range(1 << len(values))]
                if 200 not in [await save({"data": b}) for b in bodies]:
                    door["no_new"].append(key)
                door["refused"][child] = [
                    k for k, v in sorted(values.items()) if await save({"id": rid, "data": {k: v}}) != 200]
            out[role] = (can, door)
        return out

    got = _run(w, go)
    for role, (can, door) in got.items():
        assert can["part"]["verbs"] == ["list"] == can["kid"]["verbs"], role
        shut = set(can["job"]["closed"])
        assert sorted({*can["job"]["no_new"], *(shut & {"parts", "kids"})}) == sorted(door["no_new"]), role
        for key, child in (("parts", "part"), ("kids", "kid")):
            if key not in shut:
                assert can[child]["closed"] == door["refused"][child], (role, child)
    assert got["clerk"][0]["job"]["no_new"] == ["parts"]
    assert got["clerk"][0]["part"]["closed"] == ["code", "price"]
    # SHARE-1c-3b: ``inside`` says what a save of the job writes of each line.
    both, old = ({"object": "job", "verbs": v} for v in (["create", "update"], ["update"]))
    assert {(r, c): got[r][0][c].get("inside") for r in got for c in ("part", "kid", "job")} == {
        ("clerk", "part"): old, ("clerk", "kid"): both, ("clerk", "job"): None,
        ("chief", "part"): both, ("chief", "kid"): both, ("chief", "job"): None,
        ("mate", "part"): None, ("mate", "kid"): both, ("mate", "job"): None}
    assert got["chief"][1] == {"no_new": [], "refused": {"part": [], "kid": []}}


def test_r8_the_changed_mark_of_a_line_is_the_answer_of_the_door(lworld) -> None:
    """SHARE-1g-2, round 2. ``part`` declares a list only, and a save of its job writes it.
    Version 2 closes ``tally``, which adds up the parts, so each such save stops. ``write``
    is the mark for each role that saves a job, also for the ``mate``, whose ``parts`` are
    closed: the door says ``app_changed`` first. The ``eye`` and the ``packer`` save no
    job, so their part has no mark. Mutation: ask only the declared verbs, or answer ``write`` for each one."""
    w = lworld

    async def go() -> dict[str, Any]:
        doc = _lines_manifest(_mid())
        part = next(o for o in doc["objects"] if o["name"] == "part")
        part["fields"].append({"key": "tally", "type": "relation", "to": "tally", "hot": True})
        # The packer writes parts, and only reads jobs. So no act of the packer writes a part.
        doc["roles"].append("packer")
        doc["objects"][0]["access"].append({"role": "packer", "read": "all"})
        part["access"].append(_all("packer"))
        doc["objects"].append({
            "name": "tally", "fields": [{"key": "text", "type": "text"}, {"key": "n", "type": "number"}],
            "rules": [{"name": "n", "kind": "rollup", "target": "n", "source": "part",
                       "via": "tally", "agg": "count"}]})
        doc["actions"].append({"id": "tally_list", "uses": "object:tally.list"})
        status, got = await _call("create_package", w.a, OWEN, payload=doc)
        assert status == 200, got
        pid = str(got["package"]["id"])
        assert (await _call("publish", w.a, OWEN, pid, payload={}))[0] == 200
        status, got = await _call("install_package", w.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        job = await _own(w, pid, "job", {"title": "Roof", "memo": "m"})
        line = {"data": {"text": "x", "code": "c3"}}

        async def door() -> set[Any]:
            tries = (("job_update", {"id": job, "data": {"parts": [line]}}),
                     ("job_create", {"data": {"title": "t", "parts": [line]}}))
            return {b.get("code") if s != 200 else 200
                    for s, b in [await _write_door(w.a, ANA, pid, *t) for t in tries]}

        out: dict[str, Any] = {}
        roles = ("clerk", "chief", "mate", "eye", "packer")
        for when in ("before", "after"):
            for role in roles:
                await _map(w, pid, {role: [ANA]})
                out[when, role] = (await _can(w, pid), await door())
            if when == "before":
                doc["objects"][-1]["access"] = [_all("chief")]
                assert (await _call("save_draft", w.a, OWEN, pid, payload=doc))[0] == 200
                status, got = await _call("publish", w.a, OWEN, pid, payload={})
                assert status == 200, got
        return out

    got = _run(w, go)
    for (when, role), (can, door) in got.items():
        real = "write" if "app_changed" in door else None
        assert can["part"]["changed"] == real, (when, role, door)
        assert can["job"]["changed"] is None and can["part"]["verbs"] in (["list"], [])
        assert can["tally"]["changed"] == ("read" if when == "after" else None)
    assert {r: got["after", r][0]["part"]["changed"] for r in ("clerk", "chief", "mate", "eye", "packer")} == {
        "clerk": "write", "chief": "write", "mate": "write", "eye": None, "packer": None}
    assert got["before", "chief"][1] == {200}


def test_r8_the_door_refuses_a_lines_key_that_the_role_hides(lworld) -> None:
    """SHARE-1f-2 round 2. The mate hides ``memo`` and ``parts``. The door refuses each
    of the two with one answer, on a create, on an update, with a line and with no
    line, and it writes nothing. The chief and the owner write both. Mutation: drop
    ``lines=`` from the ``Write`` of ``_do_object_write``, or ``set(step.lines)`` from a
    ``_check_write``."""
    w = lworld
    line = [{"data": {"text": "x", "code": "c3"}}]
    bodies = {"memo": "new", "parts": line}

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        for who, email in (("mate", ANA), ("chief", ANA), ("owner", OWEN)):
            if who != "owner":
                await _map(w, w.app, {who: [ANA]})
            before = _records(w, w.app)
            got = {}
            for key, value in {**bodies, "none": None}.items():
                data = {"parts": []} if key == "none" else {key: value}
                got[key] = [
                    await _write_door(w.a, email, w.app, "job_update", {"id": w.job, "data": data}),
                    await _write_door(w.a, email, w.app, "job_create", {"data": {"title": "t", **data}})]
            out[who] = (got, _records(w, w.app) - before)
        # With `eye` the member reads both keys, and the one write grant still hides them.
        await _map(w, w.app, {"mate": [ANA], "eye": [ANA]})
        can = (await _can(w, w.app))["job"]
        assert not {"memo", "parts"} & set(can["unread"]) and {"memo", "parts"} <= set(can["closed"])
        for op, extra in (("job_update", {"id": w.job}), ("job_create", {})):
            both = [await _write_door(w.a, ANA, w.app, op, {**extra, "data": {key: value}})
                    for key, value in (("memo", "x"), ("parts", line), ("parts", []))]
            assert {(s, b["code"]) for s, b in both} == {(both[0][0], both[0][1]["code"])}, both
            assert both[0][0] in (403, 422), both
        return out

    got = _run(w, go)
    mate, made = got["mate"]
    for key, field in (("memo", "memo"), ("parts", "parts"), ("none", "parts")):
        for status, body in mate[key]:
            assert status == 422 and body["code"] == "field_invalid", (key, body)
            assert body["message"] == f"Field `{field}` is hidden from you, so a write cannot set it."
    assert made == 0 and _record_data(w, w.job)["memo"] == "new"
    for who in ("chief", "owner"):
        assert {s for answers in got[who][0].values() for s, _ in answers} == {200}, got[who]
        assert got[who][1] == 5, who


def test_r8_the_closed_keys_and_a_sensitive_key_of_an_open_object(cworld) -> None:
    """The literal answer, for the renderer. ``phone`` of the open ``note`` is
    sensitive, and the door takes a write of it. So it is not closed. The call has the
    proof of the app, so its answer shows the value (SHARE-2c)."""
    w = cworld

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app()
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA], "worker": [BEN]})
        made = await _write_door(w.a, ANA, pid, "note_create", {"data": {"phone": "123"}})
        return await _can(w, pid), await _can(w, pid, BEN), made

    can, ben, made = _run(w, go)
    assert can["slip"] == {"verbs": ["list", "get", "create", "update", "delete"],
                           "closed": ["card", "salary"], "unread": ["card", "salary"],
                           "no_new": [], "changed": None}
    assert can["note"]["unread"] == [] == can["log"]["unread"]
    assert ben["slip"]["closed"] == ["boss", "card"]
    assert can["note"]["closed"] == [] and made[0] == 200
    assert made[1]["record"]["data"]["phone"] == "123" and "123" not in json.dumps(can)
    assert _record_data(w, made[1]["record"]["id"])["phone"] == "123"
    assert can["part"]["verbs"] == ["list", "create"]
    assert can["ledger"] == {"verbs": ["list", "get"], "closed": [], "unread": [], "no_new": [],
                             "changed": None}


def test_r8_an_edit_sends_a_sensitive_value_back_and_a_chat_never_stores_the_mark(
        cworld, monkeypatch) -> None:
    """SHARE-1f with SHARE-2c. A carder reads `card` in the app, and the form sends the
    whole record back. The door takes it, and the value stays. A chat of the same member
    reads the mark. SHARE-1c-1 changed the second half on purpose: an ask with a new value
    opens a card, because the role writes the key. An ask with the mark still gets 422 and
    opens none. No ask writes the record."""
    w = cworld
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")

    async def holds(*_a: Any) -> bool:
        return True

    monkeypatch.setattr(invoke, "_holds_studio", holds)

    async def go() -> dict[str, Any]:
        pid = await w.new_app()
        await _map(w, pid, {"carder": [ANA], "+editor": [ANA]})
        out: dict[str, Any] = {"can": await _can(w, pid)}
        for name, key, value in (("slip", "card", "4111"), ("note", "phone", "123")):
            rid = await _own(w, pid, name, {"text": "a", key: value})

            async def call(verb: str, body: Any, at: str = name, **kw: Any) -> tuple[int, Any]:
                return await _write_door(w.a, ANA, pid, f"{at}_{verb}", body, **kw)

            seen = (await call("get", {"id": rid}))[1]["record"]["data"]
            back = await call("update", {"id": rid, "data": {**seen, "text": "b"}})
            chat = (await call("get", {"id": rid}, direct=False))[1]["record"]["data"]
            asked = [await call("update", {"id": rid, "data": {key: v}}, query=q, direct=False)
                     for v in (MARK, "9") for q in (None, {"ask": "1"})]
            out[name] = (seen[key], back[0], back[1]["record"]["data"][key], chat.get(key),
                         [_plain(a)[0] if a[0] == 200 else (a[0], a[1]["code"]) for a in asked],
                         _record_data(w, rid))
        return out

    try:
        got = _run(w, go)
        cards = _cards(w)
    finally:
        _drop_cards(w)
    assert got["can"]["slip"]["closed"] == [] == got["can"]["note"]["closed"]
    said = [(403, "approval_required"), (422, "field_invalid"), (403, "approval_required"), 202]
    assert got["slip"] == ("4111", 200, "4111", MARK, said, {"text": "b", "card": "4111"})
    assert got["note"] == ("123", 200, "123", None, said, {"text": "b", "phone": "123"})
    assert cards == 2, "a mark opened a card"


@pytest.mark.parametrize("roles", [(), ("+editor",), ("clerk",), ("clerk", "+editor")],
                         ids=lambda r: "+".join(r) or "no role")
def test_r8_the_changed_mark_is_the_app_changed_of_the_door(cworld, roles: tuple[str, ...]) -> None:
    """SHARE-1g-2. Version 2 closes ``note`` and ``site_total``, and the install stays at
    version 1. ``changed`` says ``read`` when the door answers ``app_changed`` for a read,
    ``write`` when it does so for a write only, and None when it does so for no act. A
    member with no role gets the answer of the role. Mutation: answer None in ``can_do``,
    or ``read`` for each object with no verb."""
    w = cworld

    async def go() -> tuple[Any, Any, Any, Any]:
        pid = await w.new_app()
        await _map(w, pid, {r: [ANA] for r in roles})
        doc = _can_manifest(w.cmid)
        names = [o["name"] for o in doc["objects"]]
        rids = {n: await _seed(w, pid, n) for n in names}
        before = await _can(w, pid)
        for name in ("note", "site_total"):
            next(o for o in doc["objects"] if o["name"] == name)["access"] = [
                {**_all("clerk"), **({"reveal": ["phone"]} if name == "note" else {})}]
        assert (await _call("save_draft", w.a, OWEN, pid, payload=doc))[0] == 200
        status, got = await _call("publish", w.a, OWEN, pid, payload={})
        assert status == 200, got

        async def codes(name: str, verbs: tuple[str, ...]) -> set[str]:
            bodies = {"list": {}, "get": {"id": rids[name]},
                      "create": _creates(name, {"text": "x"})[0],
                      "update": {"id": rids[name], "data": {"text": "y"}}}
            answers = [await _write_door(w.a, ANA, pid, f"{name}_{v}", bodies[v]) for v in verbs]
            return {got["code"] for s, got in answers if s != 200 and isinstance(got, dict)}

        # `part` declares a list and a create only.
        door = {n: (await codes(n, ("list",)), await codes(n, ("create",))) for n in names}
        old = await _can(w, pid)
        status, got = await _call("install_package", w.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 200, got
        return before, old, door, await _can(w, pid)

    before, old, door, new = _run(w, go)
    said = {n: one["changed"] for n, one in old.items()}
    real = {n: "read" if "app_changed" in reads else "write" if "app_changed" in writes else None
            for n, (reads, writes) in door.items()}
    assert said == real, door
    assert said["note"] == said["site_total"] == "read" and said["slip"] is None
    assert said["part"] == ("write" if "+editor" in roles else None)
    assert {one["changed"] for one in (*before.values(), *new.values())} == {None}


def test_r8_a_changed_access_gives_no_verb_and_a_newer_part_is_not_named(cworld) -> None:
    """Version 2 closes ``note`` and ``site_total``, and it adds an object, a field
    and a sensitive field. The install stays at version 1. A write of a part stops too, because the
    store builds the scope of its roll-up parent. Mutation: drop ``app.field_keys``
    from ``viewer.can_do``, and `novel` shows."""
    w = cworld

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app()
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        for name in ("note", "part", "slip"):
            await _seed(w, pid, name)
        doc = _can_manifest(w.cmid)
        grant = {**_all("clerk"), "reveal": ["phone"]}
        doc["objects"][0]["access"] = [grant]
        doc["objects"][5]["access"] = [_all("clerk")]
        doc["objects"].append({"name": "newer", "fields": [{"key": "text", "type": "text"}]})
        doc["objects"][2]["fields"].append({"key": "fresh", "type": "text"})
        # A sensitive field of version 2 on an object with access. Each role of the
        # scope hides it, and `closed` still names no field of a newer version.
        doc["objects"][1]["fields"].append(
            {"key": "novel", "type": "text", "sensitivity": "restricted"})
        assert (await _call("save_draft", w.a, OWEN, pid, payload=doc))[0] == 200
        status, got = await _call("publish", w.a, OWEN, pid, payload={})
        assert status == 200, got
        door = {n: await _verbs_of_the_door(w, pid, ANA, n) for n in ("note", "part", "slip", "log")}
        return await _can(w, pid), door

    can, door = _run(w, go)
    stopped = {"verbs": [], "closed": [], "no_new": [], "changed": "read"}
    assert can["note"] == {**stopped, "unread": ["phone", "text"]}
    assert can["site_total"] == {**stopped, "unread": ["n", "text"]}
    assert {n: can[n]["verbs"] for n in door} == door
    assert can["part"]["verbs"] == ["list"] and len(can["slip"]["verbs"]) == 5
    assert "newer" not in can and "fresh" not in json.dumps(can)
    assert can["slip"]["closed"] == ["card", "salary"] and "novel" not in json.dumps(can)


def test_r8_a_required_field_of_a_newer_version_takes_create_out(cworld) -> None:
    """Version 2 adds a required field to an empty object, and the install stays at
    version 1. The door refuses a create with the key and with no key. A required field
    that the store fills stops nobody. Mutation: drop *known* from
    ``objects_store.create_never_saves``."""
    w = cworld

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app()
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        before = await _can(w, pid)
        doc = _can_manifest(w.cmid)
        by_name = {o["name"]: o for o in doc["objects"]}
        by_name["slip"]["fields"].append({"key": "must", "type": "text", "required": True})
        by_name["note"]["fields"].append(
            {"key": "step", "type": "select", "options": ["a", "b"], "required": True})
        by_name["note"]["rules"] = [{"name": "steps", "kind": "state_machine", "field": "step",
                                     "initial": "a", "moves": [{"from": "a", "to": "b"}]}]
        assert (await _call("save_draft", w.a, OWEN, pid, payload=doc))[0] == 200
        status, got = await _call("publish", w.a, OWEN, pid, payload={})
        assert status == 200, got
        made = [(await _write_door(w.a, ANA, pid, f"{name}_create", {"data": {"text": "x", **more}}))[0]
                for name, more in (("slip", {}), ("slip", {"must": "m"}), ("note", {}))]
        return before, await _can(w, pid), made

    before, can, made = _run(w, go)
    assert "create" in before["slip"]["verbs"] and "create" in before["note"]["verbs"]
    assert made[0] != 200 and made[1] != 200 and made[2] == 200, made
    assert can["slip"]["verbs"] == ["list", "get", "update", "delete"]
    assert "create" in can["note"]["verbs"] and "must" not in json.dumps(can)


def test_r8_an_app_that_reads_core_records_gives_no_write_verb(cworld) -> None:
    """BRAIN-8a at the door, and in ``can``. Mutation: drop *core* from
    ``viewer.may_save``, and this goes red."""
    w = cworld

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app(core=True)
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        return await _can(w, pid), {n: await _verbs_of_the_door(w, pid, ANA, n)
                                    for n in ("note", "slip")}

    can, door = _run(w, go)
    assert {n: can[n]["verbs"] for n in door} == door == {
        "note": ["list", "get"], "slip": ["list", "get"]}


def test_r8_an_app_that_reads_an_export_gives_no_write_verb(cworld, monkeypatch) -> None:
    """BRAIN-9b: the twin of the case above, for a read of another app. Mutation:
    ``studio_manifest.outside_reads`` gives no exports, and ``can`` and the door both give the writes -> red."""
    w = cworld
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", w.a)

    async def go() -> tuple[Any, ...]:
        status, got = await _call("create_package", w.a, OWEN, payload={
            "studio": 1, "id": _mid(), "name": "Stock", "purpose": "Count the items.",
            "objects": [{"name": "item", "fields": [{"key": "title", "type": "text"}]}],
            "actions": [{"id": "find", "uses": "object:item.list"}],
            "exports": [{"object": "item", "fields": ["title"]}]})
        assert status == 200, got
        stock = str(got["package"]["id"])
        status, got = await _call("publish", w.a, OWEN, stock, payload={})
        assert status == 200, got
        pid = await w.new_app(uses=f"app:{stock}.item.list")
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        return await _can(w, pid), {n: await _verbs_of_the_door(w, pid, ANA, n)
                                    for n in ("note", "slip")}

    can, door = _run(w, go)
    assert {n: can[n]["verbs"] for n in door} == door == {
        "note": ["list", "get"], "slip": ["list", "get"]}


def test_r8_an_app_with_core_reads_says_so_to_a_viewer_with_no_role(cworld, monkeypatch) -> None:
    """SHARE-3a-2b. No role changes a record of such an app, so the page must not send the
    viewer to the owner for a role. The fact comes from the manifest in hand, with no read of a
    version. Mutation: ``core`` is false for a viewer who writes no object."""
    from gateway.package_host import viewer

    w = cworld
    asked: list[Any] = []
    real = viewer.core_app

    async def spy(db: Any, app: Any, member: str, rule: Any = None) -> bool:
        asked.append(member)
        return await real(db, app, member, rule)

    monkeypatch.setattr(viewer, "core_app", spy)

    async def go() -> list[Any]:
        out = []
        for core in (True, False):
            pid = await w.new_app(core=core)
            status, got = await _call("get_package", w.a, ANA, pid)
            assert status == 200, got
            out.append(got["package"]["core"])
        return out

    assert _run(w, go) == [True, False] and asked == []


@pytest.mark.parametrize("cores", [(True, False), (False, True)], ids=["old", "newer"])
def test_r8_can_and_the_door_count_each_version_that_reads_core_records(cworld, cores) -> None:
    """BRAIN-8b. The installed version reads no core record, and another version does: an
    older one, or a newer one that the member does not have. Mutation: ``reads_outside``
    without ``ever_reads``."""
    w = cworld
    first, second = cores

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app(core=first)
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        before = (await _can(w, pid))["note"]["verbs"]
        for name, body in (("save_draft", _can_manifest(w.cmid, core=second)), ("publish", {})):
            status, got = await _call(name, w.a, OWEN, pid, payload=body)
            assert status == 200, got
        if first:
            # The upgrade takes the core read out. The other case stays on version 1.
            status, got = await _call("install_package", w.a, OWEN, pid,
                                      payload={"scope": OPS}, grants=PUBLISHER)
            assert status in (200, 201), got
            await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        can = await _can(w, pid)
        return before, can, {n: await _verbs_of_the_door(w, pid, ANA, n) for n in ("note", "slip")}

    before, can, door = _run(w, go)
    assert ("create" in before) is not first
    assert {n: can[n]["verbs"] for n in door} == door == {
        "note": ["list", "get"], "slip": ["list", "get"]}


def test_r8_a_version_that_waits_for_the_owner_closes_no_write_of_a_member(cworld) -> None:
    """STU-MCP S3d. A prepared version that reads core records and raises a level is not
    live, so the member still saves and no level moves. The press makes it count.
    Mutations: drop ``_VERSION_WAS_LIVE`` from ``_VERSION_USES_SQL`` or from
    ``_LEVEL_PARTS_SQL``, or drop its ``EXISTS``."""
    from gateway.studio import packages_store

    w = cworld

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app()
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        body = _can_manifest(w.cmid, core=True)
        note = next(o for o in body["objects"] if o["name"] == "note")
        note["fields"][0]["sensitivity"] = "personal"
        status, got = await _call("save_draft", w.a, OWEN, pid, payload=body)
        assert status == 200, got
        token = bind_tenant(w.a)
        try:
            known = await packages._catalog(_user(w.a, OWEN, STUDIO))
        finally:
            release_tenant(token)

        async def seen() -> tuple[Any, ...]:
            async with tenant_session(w.a) as db:
                levels = await packages_store.declared_levels(db, OWEN, pid, 9)
            return ((await _can(w, pid))["note"]["verbs"],
                    await _verbs_of_the_door(w, pid, ANA, "note"), levels["note"].get("text"))

        before = await seen()
        async with tenant_session(w.a) as db:
            version = await packages_store.publish_version(
                db, OWEN, pid, "", catalog=known, live=False, studio_held=True)
        waiting = await seen()
        async with tenant_session(w.a) as db:
            assert await packages_store.make_live(
                db, OWEN, pid, version.version, catalog=known, studio_held=True)
        return before, waiting, await seen()

    before, waiting, live = _run(w, go)
    assert "create" in before[0] and before[0] == before[1] and before[2] == "normal"
    assert waiting == before
    assert live == (["list", "get"], ["list", "get"], "personal")


def test_r8_can_is_no_part_of_an_answer_with_the_flag_off_or_of_the_owner(
        cworld, monkeypatch) -> None:
    """Flag off, or another org on it: the answer of before, key for key. The owner
    never gets ``can``. A member of org B still gets 404."""
    w = cworld
    keys = {"id", "name", "description", "access", "version", "manifest", "manifest_hash"}

    async def go() -> tuple[Any, ...]:
        pid = await w.new_app()
        await _map(w, pid, {"+editor": [OPS]})
        on = await _call("get_package", w.a, ANA, pid)
        owner = await _call("get_package", w.a, OWEN, pid)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.b)
        other = await _call("get_package", w.a, ANA, pid)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "")
        off = await _call("get_package", w.a, ANA, pid)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "*")
        return on, owner, other, off, await _call("get_package", w.b, ZED, pid)

    on, owner, other, off, zed = _run(w, go)
    assert set(on[1]["package"]) == keys | {"can", "core"}
    assert on[1]["package"]["core"] is False
    assert set(off[1]["package"]) == keys and off == other
    assert {k: v for k, v in on[1]["package"].items() if k not in ("can", "core")} == off[1]["package"]
    assert on[1]["objects"] == off[1]["objects"]
    assert owner[0] == 200 and not {"can", "core"} & set(owner[1]["package"])
    assert zed == (404, NOT_FOUND)


def test_r8_the_saved_views_read_with_the_roles(rworld, monkeypatch) -> None:
    """A clerk sees the slips, and `salary` is no key of a saved view."""
    from gateway.package_host import viewer as host_viewer
    from gateway.routes.studio import views

    w = rworld

    async def keys() -> frozenset[str]:
        token = bind_tenant(w.a)
        try:
            async with tenant_session(w.a) as db:
                app = await host_viewer.installed_app(db, viewer=ANA, app_id=w.app)
                assert app is not None
                return await views._readable(db, app, _user(w.a, ANA), w.app, "slip")
        finally:
            release_tenant(token)

    async def go() -> list[frozenset[str]]:
        out = [await keys()]
        await _map(w, w.app, {"clerk": [OPS]})
        out.append(await keys())
        await _publish_v2(w, lambda doc: doc["objects"][1].pop("access"))
        out.append(await keys())
        return out

    none, clerk, changed = _run(w, go)
    assert (none, clerk, changed) == (frozenset(), {"who", "text"}, frozenset())


def test_r8_the_search_reads_with_the_roles_of_the_install(rworld, monkeypatch) -> None:
    """No role finds nothing, and a clerk finds the slip. After a newer publish
    opens the object, the old install finds nothing (audit finding 1)."""
    from gateway.studio import search

    w = rworld
    monkeypatch.setattr(get_settings(), "studio_search_orgs", "*")
    monkeypatch.setattr(search, "BUDGET_S", 30.0)

    async def found(org: str, email: str) -> set[str]:
        token = bind_tenant(org)
        try:
            return {f.record_id for f in await search.search_records(_user(org, email), "a", 20)}
        finally:
            release_tenant(token)

    async def go() -> list[set[str]]:
        out = [await found(w.a, ANA)]
        await _map(w, w.app, {"clerk": [ANA]})
        out += [await found(w.a, ANA), await found(w.a, BEN), await found(w.b, ZED)]
        await _publish_v2(w, lambda doc: doc["objects"][1].pop("access"))
        out.append(await found(w.a, ANA))
        return out

    none, clerk, other, stranger, changed = _run(w, go)
    assert w.slip in clerk
    assert (none, other, stranger, changed) == (set(), set(), set(), set())


def test_r8_an_org_map_on_an_org_install_opens_each_member_of_that_org(rworld, monkeypatch) -> None:
    """The subject `org` on an org install, through the real route. Cat is in no
    group of the app. Org B gets 404, and the change moves the My Day cache."""
    from gateway.routes.studio import packages

    w, bumped = rworld, []

    async def bump(user: Any) -> None:
        bumped.append(user.email)

    monkeypatch.setattr(packages, "_bump_my_day", bump)

    async def go() -> list[tuple[int, Any]]:
        await approve_live(w.a, OWEN, w.app, BEN)
        status, got = await _call("install_package", w.a, OWEN, w.app,
                                  payload={"scope": "org"}, grants=PUBLISHER)
        assert status == 201, got
        status, got = await _call("set_install_roles", w.a, OWEN, w.app, payload={
            "scope": "org", "role_map": {"+editor": ["org"]}}, grants=PUBLISHER)
        assert status == 200, got
        return [await _write_door(org, who, w.app, "note_update",
                                  {"id": w.note, "data": {"text": who}})
                for org, who in ((w.a, ANA), (w.a, CAT), (w.b, ZED))]

    ana, cat, zed = _run(w, go)
    assert (ana[0], cat[0], zed[0]) == (200, 200, 404)
    assert bumped == [OWEN]


def test_r8_a_click_write_of_a_custom_screen_is_the_same_direct_write(rworld, monkeypatch) -> None:
    """STU-L1e and SHARE-1a: a role opens a click create once for each key. With no
    write role the click is `read_only`, and it takes no key."""
    from acb_common import tenant_redis
    from acb_common.tenant_redis import TenantRedis

    from tests.unit.test_studio_click_write import _Raw

    w, raw = rworld, _Raw()
    monkeypatch.setattr(get_settings(), "studio_screen_click_writes_orgs", "*")
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(raw))
    key, body = {"click": str(uuid.uuid4())}, {"data": {"who": ANA_LOW, "text": "c"}}

    async def go() -> list[tuple[int, Any]]:
        out = []
        for role_map in ({"reader": [OPS]}, {"clerk": [OPS]}):
            await _map(w, w.app, role_map)
            out.append(await _write_door(w.a, ANA, w.app, "slip_create", body, query=key))
        out.append(await _write_door(w.a, ANA, w.app, "slip_create", body, query=key))
        out.append(await _write_door(w.a, ANA, w.app, "slip_delete", {"id": w.slip},
                                     query={"click": str(uuid.uuid4())}))
        return out

    refused, ran, again, drop = _run(w, go)
    assert _codes([refused]) == [(403, "read_only")]
    assert ran[0] == 200 and ran[1]["record"]["created_by"] == ""
    assert again[0] == 409 and _codes([drop]) == [(403, "approval_required")]
    assert _record_data(w, w.slip) is not None


def test_r8_a_run_as_read_takes_the_map_of_its_own_install(rworld, monkeypatch) -> None:
    """The row of SHARE-1a: a run with no viewer reads with the roles that THIS
    install gives its member. With the flag off it has no role, as before."""
    w = rworld

    async def may(*_a: Any) -> bool:
        return True

    monkeypatch.setattr(invoke, "may_run_as", may)

    async def read() -> dict[str, Any]:
        return await invoke.run_as_read(organization_id=w.a, install_id=w.iid,
                                        action="slip_list", body={}, run_id="r1")

    async def go() -> list[dict[str, Any]]:
        async with tenant_session(w.a) as db:
            found = await host_store.install_at_scope(
                db, app_id=w.app, scope_kind="group", scope_subject=OPS)
            assert found is not None
            w.iid = found.id
            await host_store.set_run_as(db, install_id=w.iid, run_as=ANA_LOW, set_by=ANA_LOW)
        out = [await read()]
        await _map(w, w.app, {"worker": [ANA]})
        out.append(await read())
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "")
        out.append(await read())
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.a)
        await _publish_v2(w, lambda doc: doc["objects"][1].pop("access"))
        out.append(await read())
        return out

    none, mapped, off, changed = _run(w, go)
    assert none["ok"] and none["result"]["records"] == ()
    assert [r["id"] for r in mapped["result"]["records"]] == [w.slip]
    assert off["ok"] and off["result"]["records"] == ()
    assert (changed["ok"], changed["code"]) == (False, "app_changed")


def test_r8_the_bell_reads_each_app_with_the_roles_of_its_own_install(world, monkeypatch) -> None:
    """The timer bell takes one viewer for each app. A worker hears the own shift,
    and a member with no role hears nothing. A changed access is left out."""
    from datetime import UTC, datetime, timedelta

    # `resolve` imports the CRM late. The gateway has it at the start, and
    # here a cold import of 3 s would spend the 1 s deadline of the bell.
    import gateway.routes.crm.access  # noqa: F401
    from gateway.studio import timer_bell

    w, mid = world, _mid()
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.a)
    doc = {"studio": 1, "id": mid, "name": "Shifts", "purpose": "Track the shifts of a team.",
           "roles": ["worker"], "objects": [{
               "name": "shift", "fields": [
                   {"key": "who", "type": "person", "hot": True},
                   {"key": "due", "type": "datetime", "hot": True}, {"key": "text", "type": "text"}],
               "rules": [{"name": "late", "kind": "timer", "field": "due", "person": "who",
                          "warn_before": 3600}],
               "access": [_WORKER]}],
           "actions": [{"id": "shift_get", "uses": "object:shift.get"}]}

    async def bell() -> list[str]:
        token = bind_tenant(w.a)
        try:
            got = await timer_bell.bell_rows(_user(w.a, ANA), limit=5)
        finally:
            release_tenant(token)
        return [r.record_id for r in got.rows if r.package_id == w.shifts]

    async def go() -> tuple[str, list[list[str]]]:
        status, got = await _call("create_package", w.a, OWEN, payload=doc)
        assert status == 200, got
        w.shifts = str(got["package"]["id"])
        assert (await _call("publish", w.a, OWEN, w.shifts, payload={}))[0] == 200
        assert (await _call("install_package", w.a, OWEN, w.shifts, payload={"scope": OPS},
                            grants=PUBLISHER))[0] == 201
        soon = (datetime.now(UTC) + timedelta(minutes=10)).isoformat()
        rid = await _own(w, w.shifts, "shift", {"who": ANA_LOW, "due": soon, "text": "late"})
        out = [await bell()]
        await _map(w, w.shifts, {"worker": [OPS]})
        out.append(await bell())
        open_ = {**doc, "objects": [{k: v for k, v in doc["objects"][0].items()  # type: ignore[union-attr]
                                     if k != "access"}]}
        assert (await _call("save_draft", w.a, OWEN, w.shifts, payload=open_))[0] == 200
        assert (await _call("publish", w.a, OWEN, w.shifts, payload={}))[0] == 200
        out.append(await bell())
        return rid, out

    rid, (none, mapped, changed) = _run(w, go)
    assert (none, mapped, changed) == ([], [rid], [])


def test_r8_an_editor_never_saves_in_an_app_that_reads_the_core(rworld, monkeypatch) -> None:
    """BRAIN-8a and BRAIN-8b: the owner decided on 2026-12-23 that an app that reads
    CRM records or tasks saves nothing for another member. An upgrade that takes the
    read out opens no write, because an old tab can hold what the old version read.
    The same app with no such read in any version saves."""
    w = rworld
    core = {"id": "deals", "uses": "crm.list_deals"}
    # BRAIN-8b-2: the read comes with a table view of it, and an upgrade drops the two.
    table = {"id": "deals", "block": "table", "source": {"action": "deals"}, "columns": ["name"]}
    for flag in ("studio_door_ops_orgs", "studio_core_reads_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*")

    async def saves() -> tuple[list[tuple[int, Any]], int]:
        got = [await _write_door(w.a, ANA, w.app, action, body) for action, body in (
            ("note_create", {"data": {"text": "copy"}}),
            ("note_update", {"id": w.note, "data": {"text": "copy"}}))]
        async with tenant_session(w.a) as db:
            obj = await objects_store.get_object_by_name(db, "note", package_id=w.app)
            assert obj is not None
            n = (await db.execute(text(
                "SELECT count(*) FROM studio_records WHERE object_id = CAST(:o AS uuid)"),
                {"o": obj.id})).scalar_one()
        return _codes(got), int(n)

    async def go() -> list[tuple[list[tuple[int, Any]], int]]:
        await _map(w, w.app, {"+editor": [ANA]})
        out = [await saves()]
        await _publish_v2(w, lambda doc: (doc["actions"].append(core), doc.setdefault("views", []).append(table)))
        out.append(await saves())
        await _publish_v2(w, lambda doc: None)
        out.append(await saves())
        owner = await _write_door(w.a, OWEN, w.app, "note_create", {"data": {"text": "own"}})
        assert owner[0] == 200, owner
        return out

    plain, with_core, after = _run(w, go)
    assert [s for s, _ in plain[0]] == [200, 200]
    refused = [(403, invoke.READ_ONLY)] * 2
    assert with_core == (refused, plain[1])
    assert after == (refused, plain[1])


# ── BRAIN-3: the render of the chat, for a viewer with a role that writes ──


@pytest.fixture
def docworld(request, monkeypatch):
    """:func:`rworld`, with a file field on ``slip`` and its render, and each flag of
    the chat render on."""
    plain = _roles_manifest

    def with_render(mid: str) -> dict[str, Any]:
        doc = plain(mid)
        slip = next(o for o in doc["objects"] if o["name"] == "slip")
        slip["fields"].append({"key": "doc", "type": "file"})
        doc["actions"].append({"id": "slip_pdf", "uses": "object:slip.render"})
        return doc

    monkeypatch.setattr(sys.modules[__name__], "_roles_manifest", with_render)
    for flag in ("app_requests_orgs", "studio_chat_render_orgs", "studio_documents_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*")
    w = request.getfixturevalue("rworld")
    yield w
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email = :e"),
                  {"e": OWEN})


def test_r8_a_viewer_with_a_writing_role_makes_no_pdf_from_the_chat(
        docworld, monkeypatch) -> None:
    """BRAIN-3 beside SHARE-1a. Ana's role ``clerk`` writes ``slip``, and a render stays
    ``read_only`` on the ask, on the spend and on a direct call. SHARE-1c-1 opened the
    object writes only, so a render of a member with a role stays closed. Two guards hold it. Mutation: read ``viewer and not writes`` in the render branch of
    ``refusal_for``, and drop the type guard of ``_held_render`` -> red."""
    from gateway import app_requests, pdf_render
    from gateway.routes.studio import invoke as door

    w = docworld
    renders: list[int] = []

    async def fake(*_a: Any, **_k: Any) -> bytes:
        renders.append(1)
        return b"%PDF-1.7\n%%EOF"

    monkeypatch.setattr(pdf_render, "render_pdf", fake)
    body = {"id": w.slip, "field": "doc"}

    async def go() -> Any:
        await _map(w, w.app, {"clerk": [OPS]})
        wrote = await _write_door(w.a, ANA, w.app, "slip_update",
                                  {"id": w.slip, "data": {"text": "by Ana"}})
        _status, got = await _write_door(w.a, OWEN, w.app, "slip_pdf", body,
                                         query={"ask": "1"}, direct=False)
        rid = json.loads(got.body)["request_id"]
        async with tenant_session(w.a) as db:
            await app_requests.decide(db, org=w.a, member=OWEN, request_id=rid,
                                      decision="approve", idempotency_key=uuid.uuid4().hex)
        ana = [await _write_door(w.a, ANA, w.app, "slip_pdf", body, query={"ask": "1"}, direct=False),
               await _write_door(w.a, ANA, w.app, "slip_pdf", None, query={"request_id": rid},
                                 direct=False),
               await _write_door(w.a, ANA, w.app, "slip_pdf", body)]
        made = len(renders)
        owen = await _write_door(w.a, OWEN, w.app, "slip_pdf", None, query={"request_id": rid},
                                 direct=False)
        return wrote, ana, made, owen

    wrote, ana, made, owen = _run(w, go)
    assert wrote[0] == 200, wrote
    assert _codes(ana) == [(403, door.READ_ONLY)] * 3 and made == 0
    assert owen[0] == 200, owen


# ── SHARE-1c-1: a member with a role asks, approves and spends ──────────────
#
# Red first: the door before this slice answers ``read_only`` to each ask below.


async def _upgrade(w: Any, change: Callable[[dict[str, Any]], None]) -> None:
    """Publish version 2 with *change*, and move the install of ``ops`` to it."""
    await _publish_v2(w, change)
    status, got = await _call("install_package", w.a, OWEN, w.app, payload={"scope": OPS},
                              grants=PUBLISHER)
    assert status == 200, got


def _member(w: Any, group: str, email: str, on: bool) -> None:
    where = ("FROM org_group g, app_user u WHERE g.slug = :s AND u.email = :e "
             "AND g.organization_id = u.organization_id")
    if on:
        _admin(w, "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                  f"SELECT g.id, u.id, g.organization_id {where}",
               s=group.removeprefix("group:"), e=email)
    else:
        _admin(w, "DELETE FROM org_group_member WHERE (group_id, user_id) IN "
                  f"(SELECT g.id, u.id {where})", s=group.removeprefix("group:"), e=email)


#: The answer of each refusal of the roles for a chat.
_NO_ACCESS = (422, {"code": "access_denied", "message": invoke.NO_ACCESS_TEXT, "rule": None,
                    "fieldErrors": []})
_SLIP = {"data": {"text": "x"}}


def _denied(w: Any, answers: list[tuple[int, Any]]) -> None:
    """Each of *answers* is the one refusal, it opened no card, and its audit row names
    no more than the code."""
    assert answers and all(a == _NO_ACCESS for a in answers), answers
    rows = _audits(w, w.app, ANA)[-len(answers):]
    for row in rows:
        assert (row["outcome"], row["reason"]) == ("refused", "access_denied"), row
        assert set(row) <= {"org", "action", "uses", "class", "outcome", "reason", "viewer",
                            "version"}, row


def test_r8_a_writer_asks_approves_and_spends_each_verb(aworld) -> None:
    """The happy path. Nothing is written before the spend, and each spend commits. The
    history names Ana, the agent and the request. Mutation: drop ``org`` of the write in
    ``_run_spend`` -> red."""
    w = aworld

    async def go() -> list[Any]:
        await _map(w, w.app, {"clerk": [OPS]})
        out = []
        rid = None
        for verb in ("create", "update", "delete"):
            body = {"create": {"data": {"who": BEN, "text": "new"}},
                    "update": {"id": rid, "data": {"text": "x"}}, "delete": {"id": rid}}[verb]
            before = (_records(w, w.app), rid and _record_data(w, rid))
            asked = await _ask(w, f"slip_{verb}", body)
            early = await _spend(w, f"slip_{verb}", asked[1]["request_id"])
            await _approve(w, asked[1]["request_id"])
            assert before == (_records(w, w.app), rid and _record_data(w, rid)), verb
            ran = await _spend(w, f"slip_{verb}", asked[1]["request_id"])
            assert ran[0] == 200, ran
            rid = rid or ran[1]["record"]["id"]
            again = await _spend(w, f"slip_{verb}", asked[1]["request_id"])
            out.append((asked, early, ran, again, rid and _record_data(w, rid),
                        await _state(w, asked[1]["request_id"])))
        # Lines too: one save of a record and its two lines.
        saved = await _asked(w, "job_create", {"data": {
            "title": "Roof", "tasks": [{"data": {"text": "one"}}, {"data": {"text": "two"}}]}})
        out.append(await _spend(w, "job_create", saved))
        return out

    *verbs, job = _run(w, go)
    for asked, early, _, again, _, state in verbs:
        assert asked[0] == 202 and early == (409, {
            "code": "request_awaiting", "message": invoke.SPEND_REFUSALS["awaiting"][2]})
        assert again[1]["code"] == "request_spent" and state == "done"
    made, changed, gone = (v[2][1] for v in verbs)
    rid = made["record"]["id"]
    assert made["record"]["data"] == {"who": BEN, "text": "new"}
    assert (made["record"]["created_by"], made["record"]["updated_by"]) == ("", "")
    assert changed["record"]["data"]["text"] == "x" and gone == {"deleted": True, "id": rid}
    assert [v[4] for v in verbs] == [{"who": BEN, "text": "new"}, {"who": BEN, "text": "x"}, None]
    assert job[0] == 200 and len(job[1]["lines"]["tasks"]) == 2, job
    with w.p.admin_engine.connect() as c:
        history = c.execute(text(
            "SELECT actor, via_kind, via_id, op FROM studio_record_changes "
            "WHERE record_id = CAST(:r AS uuid) ORDER BY id"), {"r": rid}).all()
    assert [tuple(h) for h in history] == [
        (ANA_LOW, "agent", v[0][1]["request_id"], op)
        for v, op in zip(verbs, ("create", "update", "delete"), strict=True)]
    rows = [r for r in _audits(w, w.app, ANA) if r["action"].startswith("slip_")]
    assert [(r["outcome"], r["viewer"], r["request_id"]) for r in rows if r["outcome"] != "refused"
            ] == [(o, True, v[0][1]["request_id"]) for v in verbs for o in ("asked", "ran")]
    assert [k for k, _p in w.events] == [
        f"studio.record.{k}" for k in ("created", "updated", "deleted", "created")]


@pytest.mark.parametrize("gone", [
    "role", "group_role", "leaves", "paused", "archived", "app_archived"])
def test_r8_no_right_at_the_spend_writes_nothing(aworld, gone: str) -> None:
    """The role, the group, the install or the app goes between Approve and the resend.
    While Ana sees the app, the first resend is ``read_only`` and it closes the request, so
    a role that comes back runs nothing. When she does not see the app, the answer is the
    one 404, and the request stays approved. Mutation: drop a ``_close_lost`` call -> red."""
    w = aworld
    body = {"id": w.slip, "data": {"text": "x"}}

    async def install() -> str:
        async with tenant_session(w.a) as db:
            found = await host_store.install_at_scope(
                db, app_id=w.app, scope_kind="group", scope_subject=OPS)
        assert found is not None
        return str(found.id)

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [ENG] if gone == "group_role" else [OPS]})
        if gone == "group_role":
            _member(w, ENG, ANA, True)
        rid = await _asked(w, "slip_update", body)
        iid = await install()
        if gone == "role":
            await _map(w, w.app, {"reader": [OPS]})
        elif gone == "group_role":
            _member(w, ENG, ANA, False)
        elif gone == "leaves":
            _member(w, OPS, ANA, False)
        elif gone == "app_archived":
            _admin(w, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)", p=w.app)
        else:
            _admin(w, "UPDATE package_install SET state = :s, archived_at = CASE WHEN :s = "
                      "'archived' THEN now() END WHERE id = CAST(:i AS uuid)", s=gone, i=iid)
        first = await _spend(w, "slip_update", rid)
        state = await _state(w, rid)
        second = await _spend(w, "slip_update", rid)
        await _map(w, w.app, {"clerk": [ANA]}) if gone in ("role", "group_role") else None
        back = await _spend(w, "slip_update", rid) if gone in ("role", "group_role") else None
        return first, state, second, back, rid

    first, state, second, back, rid = _run(w, go)
    if gone in ("role", "group_role"):
        assert _codes([first, second, back]) == [
            (403, "read_only"), (403, "read_only"), (409, "request_closed")]
        assert state == "refused"
        rows = [r for r in _audits(w, w.app, ANA) if r["outcome"] == "refused"]
        # The row of the close names the request, and the next one does not match.
        assert [(r["reason"], r.get("request_id")) for r in rows[:2]] == [
            ("read_only", rid), ("read_only", None)]
    else:
        assert first == second == (404, NOT_FOUND) and state == "approved"
    assert _record_data(w, w.slip)["text"] == "a"


@pytest.mark.parametrize("how", ["uninstall", "remove", "purge"])
def test_r8_an_app_or_a_member_that_goes_leaves_the_request_and_writes_nothing(
        aworld, monkeypatch, how: str) -> None:
    """Between Approve and the resend, the owner uninstalls the app, or an admin removes or
    purges Ana. Each runs the real function. Ana does not see the app then, so the answer
    is the one 404, nothing is written, and the request stays approved until it expires.
    The role comes from the group ``ops``, so no change of the map ends it."""
    from acb_common import member_habits
    from gateway.routes.admin import members
    from gateway.routes.admin._common import get_member
    from gateway.routes.crm import questions

    w = aworld

    async def nothing(*_a: Any, **_k: Any) -> int:
        return 0

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        body = {"id": w.slip, "data": {"text": "x"}}
        rids = {"slip_update": await _asked(w, "slip_update", body),
                "slip_create": await _asked(w, "slip_create", {"data": {"text": "new"}}),
                "slip_delete": await _asked(w, "slip_delete", {"id": w.slip})}
        count, rows = _records(w, w.app), len(_audits(w, w.app, ANA))
        if how == "uninstall":
            token = bind_tenant(w.a)
            try:
                got = await packages.uninstall_package(
                    w.app, _Request({"scope": OPS}), user=_user(w.a, OWEN, PUBLISHER))
            finally:
                release_tenant(token)
            assert got["removed"] is True
        elif how == "remove":
            token = bind_tenant(w.a)
            try:
                gone = await members.remove_member(ANA, _user(w.a, OWEN, ("*",)))
            finally:
                release_tenant(token)
            assert gone["status"] == "removed"
        else:
            async with tenant_session(w.a) as db:
                await members.purge_member_rows(
                    db, w.a, await get_member(db, w.a, ANA), actor_email=OWEN)
        said = [await _spend(w, action, rid) for action, rid in rids.items()]
        said.append(await _ask(w, "slip_update", body))
        return (said, [await _state(w, rid) for rid in rids.values()],
                _records(w, w.app) - count, _audits(w, w.app, ANA)[rows:])

    # The hops off this database: Redis, the audit log and the Console.
    monkeypatch.setattr(questions, "forget_member_keys", nothing)
    monkeypatch.setattr(member_habits, "forget_member", nothing)
    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(members, "mirror_membership_status", nothing)
    monkeypatch.setattr(members, "_mirror_removal_to_console", nothing)
    # An org keeps one owner, so a removal needs Owen in the role `owner`.
    _admin(w, "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
              "VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) ON CONFLICT DO NOTHING", o=w.a)
    _admin(w, "INSERT INTO user_role (user_id, role_id, organization_id) "
              "SELECT u.id, r.id, u.organization_id FROM app_user u JOIN org_role r "
              "ON r.organization_id = u.organization_id AND r.slug = 'owner' "
              "WHERE u.email = :e", e=OWEN)
    said, states, made, audits = _run(w, go)
    assert said == [(404, NOT_FOUND)] * 4, said
    assert states == ["approved"] * 3, states
    assert made == 0 and audits == [], audits
    assert _record_data(w, w.slip) == {"who": ANA_LOW, "salary": 10, "text": "a"}


def test_r8_a_role_that_goes_at_the_second_check_closes_the_request(aworld, monkeypatch) -> None:
    """The first check of the resend passes, and the role goes before the second one. The
    locks come before the second check, so a publish after them waits for the write.
    Mutation: drop the ``lock_package`` of ``_hold_package`` -> red."""
    w = aworld
    real = invoke._hold_package
    body = {"id": w.slip, "data": {"text": "x"}}
    late: list[Any] = []

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        lost, kept = await _asked(w, "slip_update", body), await _asked(
            w, "slip_update", {"id": w.slip, "data": {"text": "y"}})

        async def before(*a: Any) -> bool:
            await _map(w, w.app, {"reader": [OPS]})
            return await real(*a)

        async def after(*a: Any) -> bool:
            held = await real(*a)
            late.append(asyncio.create_task(
                _publish_v2(w, lambda doc: doc["objects"][1].pop("access"))))
            await asyncio.sleep(0.4)
            late.append(late[0].done())
            return held

        monkeypatch.setattr(invoke, "_hold_package", before)
        one = await _spend(w, "slip_update", lost), await _state(w, lost)
        await _map(w, w.app, {"clerk": [OPS]})
        monkeypatch.setattr(invoke, "_hold_package", after)
        two = await _spend(w, "slip_update", kept)
        await late[0]
        return one, two, await _state(w, kept)

    (first, state), second, done = _run(w, go)
    assert _codes([first]) == [(403, "read_only")] and state == "refused"
    assert late[1] is False, "the publish did not wait for the write"
    assert second[0] == 200 and done == "done"
    assert _record_data(w, w.slip)["text"] == "y"


def test_r8_a_lost_role_closes_only_the_request_of_this_action(aworld) -> None:
    """The binding and the digest match first. Ana has no role now, and she resends the
    ids of other requests on ``slip_update``: of another app, of another action, of a core
    write with the same binding, and one that still waits. Each stays as it was. Mutation:
    drop the test of ``approved`` in ``_close_lost`` -> red."""
    from gateway import app_requests

    w = aworld
    call = invoke._door_call(w.app, "deal", "crm.update_deal", {"record_id": w.slip, "amount": 1})

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        await _map(w, w.pid, {"+editor": [OPS]})
        other = await _asked(w, "add", {"data": {"site": "x"}}, pid=w.pid)
        action = await _asked(w, "slip_delete", {"id": w.slip})
        binding = invoke.store.studio_binding(ANA, invoke.REQUEST_APP, w.app)
        async with tenant_session(w.a) as db:
            opened = await app_requests.open_request(
                db, org=w.a, member=ANA, source="studio", app=invoke.REQUEST_APP, subject=w.app,
                op="deal", cls="B", call=call, connection_id=None, via=invoke.REQUEST_VIA,
                idempotency_key=invoke._ask_key(invoke.store.call_digest(call, binding)))
        core = str(opened.request_id)
        await _approve(w, core)
        waits = str((await _ask(w, "slip_update", {"id": w.slip, **_SLIP}))[1]["request_id"])
        await _map(w, w.app, {"reader": [OPS]})
        rids = [other, action, core, waits, str(uuid.uuid4()), "no id"]
        said = [await _spend(w, "slip_update", r) for r in rids]
        return said, [await _state(w, r) for r in rids]

    said, states = _run(w, go)
    assert _codes(said) == [(403, "read_only")] * 6
    assert states == ["approved", "approved", "approved", "awaiting", None, None]
    assert _record_data(w, w.slip)["text"] == "a"


def test_r8_a_request_of_org_a_is_nothing_in_org_b(aworld) -> None:
    w = aworld

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        rid = await _asked(w, "slip_update", {"id": w.slip, **_SLIP})
        zed = [await _ask(w, "slip_update", {"id": w.slip, **_SLIP}, email=ZED, org=w.b),
               await _spend(w, "slip_update", rid, email=ZED, org=w.b)]
        # Ben has the role too, and the request is of Ana.
        ben = await _spend(w, "slip_update", rid, email=BEN)
        return zed, ben, await _state(w, rid)

    zed, ben, state = _run(w, go)
    assert zed == [(404, NOT_FOUND)] * 2 and _codes([ben]) == [(404, "request_not_found")]
    assert state == "approved" and _record_data(w, w.slip)["text"] == "a"
    assert _audits(w, w.app, ZED) == [] and _cards(w) == 1


def test_r8_an_ask_that_the_roles_refuse_opens_no_card_and_names_nothing(aworld) -> None:
    """A closed key, on an update, with its stored value, with no value, in a declared
    ``set`` and on a create. A record that Ana cannot read is the plain 404. Mutation: drop
    ``_ask_access`` of ``_run_ask`` -> red."""
    w = aworld

    def pins(doc: dict[str, Any]) -> None:
        doc["actions"].append({"id": "slip_pay", "uses": "object:slip.update",
                               "set": {"salary": 5}})

    async def go() -> tuple[Any, ...]:
        await _upgrade(w, pins)
        await _map(w, w.app, {"clerk": [ANA], "reader": [ANA]})
        denied = [await _ask(w, "slip_update", {"id": w.slip, "data": {"salary": v}})
                  for v in (10, 11, None, MARK)]
        denied += [await _ask(w, "slip_pay", {"id": w.slip, **_SLIP}),
                   await _ask(w, "slip_create", {"data": {"salary": 1, "text": "x"}})]
        _denied(w, denied)
        # The row rule: a worker reads and writes its own slips only.
        await _map(w, w.app, {"worker": [ANA], "+editor": [ANA]})
        far = [await _ask(w, "slip_update", {"id": w.slip2, **_SLIP}),
               await _ask(w, "slip_delete", {"id": w.slip2}),
               await _ask(w, "slip_delete", {"id": str(uuid.uuid4())})]
        _denied(w, [await _ask(w, "slip_create", {"data": {"who": BEN, "text": "x"}}),
                    await _ask(w, "slip_create", _SLIP)])
        bad = await _ask(w, "slip_delete", {"id": "no id"})
        assert _cards(w) == 0
        mine = await _asked(w, "slip_create", {"data": {"who": ANA_LOW, "text": "mine"}})
        # The ask compares nothing with a stored value, so the spend finds a write that
        # leaves the record to another member. The request closes.
        away = await _asked(w, "slip_update", {"id": w.slip, "data": {"who": BEN}})
        return far, bad, await _spend(w, "slip_create", mine), await _spend(
            w, "slip_update", away), await _state(w, away)

    far, bad, mine, away, state = _run(w, go)
    assert far == [(404, NOT_FOUND)] * 3
    assert bad[0] == 422 and bad[1]["code"] == "record_invalid"
    assert mine[0] == 200 and mine[1]["record"]["data"]["who"] == ANA_LOW
    assert away == _NO_ACCESS and state == "refused"
    assert _record_data(w, w.slip) == {"who": ANA_LOW, "salary": 10, "text": "a"}


def test_r8_an_ask_with_a_key_of_a_newer_version_opens_no_card(aworld) -> None:
    w = aworld

    def change(doc: dict[str, Any]) -> None:
        for at in (0, 3):
            doc["objects"][at]["fields"].append({"key": "cost", "type": "number"})

    async def go() -> list[tuple[int, Any]]:
        await _map(w, w.app, {"+editor": [OPS], "clerk": [OPS]})
        await _publish_v2(w, change)
        return [await _ask(w, "note_update", {"id": w.note, "data": {"cost": 1}}),
                await _ask(w, "note_update", {"id": w.note, "data": {"ghost": 1}}),
                await _ask(w, "job_create", {"data": {"tasks": [{"data": {"cost": 1}}]}})]

    got = _run(w, go)
    assert {(s, d["code"], d["message"]) for s, d in got} == {
        (422, "field_invalid", invoke.NOT_INSTALLED_TEXT)}
    assert "cost" not in json.dumps([got, _audits(w, w.app, ANA)]) and _cards(w) == 0


def test_r8_an_ask_answers_the_same_for_each_value_of_a_rule_over_unread_data(
        cworld, monkeypatch) -> None:
    """A clerk does not see ``rate``, and a formula reads it with ``qty``. ``base`` of
    ``wage`` is sensitive. The stored value and another value give one answer. A carder has
    the right to ``base``, so that ask opens. Mutation: drop the test of ``held.blocked`` in
    ``_check_step_access`` -> red."""
    w = cworld
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")

    async def go() -> tuple[Any, ...]:
        w.app = pid = await w.new_app()
        await _map(w, pid, {"clerk": [ANA]})
        quote = await _own(w, pid, "quote", {"text": "a", "qty": 2, "rate": 3})
        wage = await _own(w, pid, "wage", {"text": "a", "base": 5})
        _denied(w, [await _ask(w, action, {"id": rid, "data": {key: v}})
                    for action, rid, key, own in (("quote_update", quote, "qty", 2),
                                                  ("wage_update", wage, "base", 5))
                    for v in (own, 99)])
        _denied(w, [await _ask(w, "quote_create", {"data": {"qty": v}}) for v in (1, 2)])
        none = _cards(w)
        free = await _ask(w, "quote_update", {"id": quote, "data": {"text": "b"}})
        await _map(w, pid, {"carder": [ANA]})
        rid = await _asked(w, "wage_update", {"id": wage, "data": {"base": 7}})
        return none, free, await _spend(w, "wage_update", rid), _record_data(w, wage)

    try:
        none, free, ran, data = _run(w, go)
    finally:
        _drop_cards(w)
    assert none == 0 and free[0] == 202, free
    assert ran[0] == 200 and (data["base"], data["twice"]) == (7, 14)
    # The answer goes to a chat, so it holds the mark and not the value.
    assert ran[1]["record"]["data"]["base"] == MARK, ran


def test_r8_a_rule_over_a_value_that_only_the_chat_withholds_blocks_no_ask(
        aworld, monkeypatch) -> None:
    """The clerk has the right to the restricted ``fee``, and the chat reads its mark. A
    range rule reads the key. The right decides a write, and never the surface. The rule
    itself still refuses a bad value at the spend. Mutation: add the keys with a level to
    ``hidden`` in ``_held_for_access``, as ``maybe_hidden`` of a read does -> red."""
    w = aworld
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", w.a)

    def change(doc: dict[str, Any]) -> None:
        job = doc["objects"][2]
        job["fields"].append({"key": "fee", "type": "number", "sensitivity": "restricted"})
        job["rules"] = [{"name": "fee_ok", "kind": "range", "field": "fee", "min": 0}]
        job["access"][0] = {**job["access"][0], "reveal": ["fee"]}

    async def go() -> tuple[Any, ...]:
        await _upgrade(w, change)
        await _map(w, w.app, {"clerk": [ANA]})
        good, bad = [await _asked(w, "job_update", {"id": w.job, "data": {"fee": v}})
                     for v in (5, -5)]
        ran = await _spend(w, "job_update", good), await _spend(w, "job_update", bad)
        # A lead writes the job and has no right to the fee.
        await _map(w, w.app, {"lead": [ANA]})
        _denied(w, [await _ask(w, "job_update", {"id": w.job, "data": {"fee": v}})
                    for v in (5, 9)])
        return *ran, await _state(w, bad)

    good, bad, state = _run(w, go)
    assert good[0] == 200 and good[1]["record"]["data"]["fee"] == MARK, good
    assert bad[0] == 422 and bad[1]["code"] != "access_denied" and state == "refused", bad
    assert _record_data(w, w.job)["fee"] == 5


#: Ana holds each of the three roles of :func:`_three_roles`.
_THREE = {"holder": [ANA], "manager": [ANA], "auditor": [ANA]}


def _three_roles(doc: dict[str, Any]) -> None:
    """Three roles on each of ``slip``, ``job`` and ``task``. The owner of a record writes it
    and never sets the pay. Its manager writes it and hides nothing. An auditor only reads."""
    doc["roles"] += ["holder", "manager", "auditor"]
    for obj in doc["objects"][1:]:
        have = {f["key"] for f in obj["fields"]}
        obj["fields"] += [f for f in (
            {"key": "who", "type": "person", "hot": True}, {"key": "salary", "type": "number"},
            {"key": "boss", "type": "person", "hot": True}) if f["key"] not in have]
        obj["access"] += [
            {"role": "holder", "read": {"where": "who = $me"}, "write": "all", "hide": ["salary"]},
            {"role": "manager", "read": {"where": "boss = $me"}, "write": "all"},
            {"role": "auditor", "read": "all"}]


def test_r8_a_key_that_the_role_of_this_record_hides_opens_no_card(aworld) -> None:
    """Ana has three roles. The owner of a slip writes it and never sets the pay. Its
    manager writes it and hides nothing. An auditor reads each slip and writes none. No
    role closes ``salary`` on each record, so the record decides: a slip that Ana owns
    takes no pay, with the stored value too, and a slip that she manages takes one. A
    change of the manager in the same write counts too. Mutation: drop ``hides`` in
    ``_check_step_access`` -> red."""
    w = aworld

    async def go() -> tuple[Any, ...]:
        await _upgrade(w, _three_roles)
        await _map(w, w.app, _THREE)
        led = await _own(w, w.app, "slip", {"who": BEN, "boss": ANA_LOW, "salary": 1})
        both = await _own(w, w.app, "slip", {"who": ANA_LOW, "boss": ANA_LOW, "salary": 1})
        _denied(w, [
            *[await _ask(w, "slip_update", {"id": w.slip, "data": {"salary": v}}) for v in (10, 11)],
            await _ask(w, "slip_update", {"id": both, "data": {"boss": BEN, "salary": 5}}),
            await _ask(w, "slip_create", {"data": {"who": ANA_LOW, "salary": 5}})])
        assert _cards(w) == 0
        out = []
        for action, body in (
                ("slip_update", {"id": w.slip, "data": {"text": "x"}}),
                ("slip_update", {"id": led, "data": {"salary": 5}}),
                ("slip_update", {"id": both, "data": {"salary": 5}}),
                ("slip_create", {"data": {"boss": ANA_LOW, "who": BEN, "salary": 5}})):
            out.append(await _spend(w, action, await _asked(w, action, body)))
        return out, _record_data(w, w.slip), _record_data(w, led), _record_data(w, both)

    ran, own, led, both = _run(w, go)
    assert [s for s, _ in ran] == [200] * 4, ran
    assert (own["salary"], own["text"], led["salary"], both["salary"]) == (10, "x", 5, 5)


def _left(w: Any, got: tuple[int, Any]) -> Any:
    """What one write left: its status and its code, or for each record of the save the
    stored data and the last history row, with no id. So two saves of one body compare."""
    status, said = got
    if status != 200:
        return status, said["code"]
    out = []
    for rid in (said["record"]["id"], *said.get("lines", {}).get("tasks", [])):
        with w.p.admin_engine.connect() as c:
            op, changes = c.execute(text(
                "SELECT op, changes FROM studio_record_changes WHERE record_id = CAST(:r AS uuid) "
                "ORDER BY id DESC LIMIT 1"), {"r": rid}).one()
        data = {k: v for k, v in _record_data(w, rid).items() if k != "job"}
        out.append((data, op, sorted(changes)))
    return out


async def _two_ways(w: Any, action: str, body: Callable[[], Awaitable[Any]]) -> tuple[Any, Any]:
    """What the click of the app leaves, and what the ask, the approval and the spend of
    the chat leave. *body* makes new records for each way. A refused ask opens no card, and a
    card that the store then refuses reads ``late``, so it equals no refusal of the app."""
    direct = _plain(await _write_door(w.a, ANA, w.app, action, await body()))
    cards = _cards(w)
    asked = await _ask(w, action, await body())
    if asked[0] != 202:
        assert asked[0] >= 400 and _cards(w) == cards, asked  # an ask never writes with no card
        return _left(w, direct), _left(w, asked)
    await _approve(w, asked[1]["request_id"])
    ran = await _spend(w, action, asked[1]["request_id"])
    return _left(w, direct), _left(w, ran) if ran[0] == 200 else ("late", *_left(w, ran))


_REFUSED = (422, "access_denied")
_BOTH = {"who": ANA_LOW, "boss": ANA_LOW, "salary": 1, "text": "a"}


def test_r8_an_update_with_an_empty_person_asks_as_the_app_writes(aworld) -> None:
    """Task 7267. Ana owns and manages the slip, so she sets its pay. The store reads an
    empty manager as no change, and the ask must judge that same record. A manager that the
    write clears (None) or gives away counts, and both ways refuse the pay. An empty owner
    changes no answer here, because the manager hides nothing. An empty text for a key that
    the role closes, or that the role of the record hides, stays a named key, so the chat
    refuses it. Mutation: read the raw data for ``mark.after`` in ``_check_step_access``, or
    drop the blanks for ``named`` or for the closed keys -> red."""
    w = aworld

    async def go() -> list[Any]:
        await _upgrade(w, _three_roles)
        await _map(w, w.app, _THREE)

        def slip(data: dict[str, Any], **held: Any) -> Callable[[], Awaitable[Any]]:
            async def body() -> Any:
                return {"id": await _own(w, w.app, "slip", {**_BOTH, **held}), "data": data}
            return body

        return [await _two_ways(w, "slip_update", b) for b in (
            slip({"boss": "", "salary": 5}), slip({"boss": "  ", "salary": 5}),
            slip({"who": "", "salary": 5}), slip({"boss": "", "salary": 5}, who=BEN),
            slip({"boss": None, "salary": 5}), slip({"boss": BEN, "salary": 5}),
            slip({"boss": "", "salary": 5}, boss=BEN), slip({"boss": "", "salary": 5}, boss=None))]

    async def closed() -> None:
        both = await _own(w, w.app, "slip", _BOTH)
        _denied(w, [await _ask(w, "slip_update", {"id": w.slip, "data": {"salary": ""}})])
        # A manager alone never sets the owner, on any record.
        await _map(w, w.app, {"manager": [ANA]})
        _denied(w, [await _ask(w, "slip_update", {"id": both, "data": {"who": ""}})])

    got = _run(w, go)
    _run(w, closed)
    saved = [({**_BOTH, "salary": 5}, "update", ["salary"])]
    led = [({**_BOTH, "who": BEN, "salary": 5}, "update", ["salary"])]
    assert [direct for direct, _ in got] == [saved, saved, saved, led, *[_REFUSED] * 4]
    assert [chat for _, chat in got] == [direct for direct, _ in got]


def test_r8_a_create_with_an_empty_person_asks_as_the_app_writes(aworld) -> None:
    """Task 7267. A create with an empty person field is judged as the store makes it, on
    each way. Mutation: drop ``hides`` of the create in ``_check_step_access`` -> red."""
    w = aworld

    async def go() -> list[Any]:
        await _upgrade(w, _three_roles)
        await _map(w, w.app, _THREE)

        def new(data: dict[str, Any]) -> Callable[[], Awaitable[Any]]:
            async def body() -> Any:
                return {"data": data}
            return body

        return [await _two_ways(w, "slip_create", new(d)) for d in (
            {"who": ANA_LOW, "boss": "", "text": "n"}, {"who": "", "boss": ANA_LOW, "salary": 5},
            {"who": ANA_LOW, "boss": "", "salary": 5}, {"who": "", "boss": "", "text": "n"})]

    got = _run(w, go)
    assert [direct for direct, _ in got] == [
        [({"who": ANA_LOW, "text": "n"}, "create", ["text", "who"])],
        [({"boss": ANA_LOW, "salary": 5}, "create", ["boss", "salary"])], _REFUSED, _REFUSED]
    assert [chat for _, chat in got] == [direct for direct, _ in got]


def test_r8_a_save_with_lines_and_an_empty_person_asks_as_the_app_writes(aworld) -> None:
    """Task 7267. The parent, a changed line and a new line each hold the three roles. An
    empty manager on the parent or on the line opens the ask, as the app writes it. A line
    that loses its manager is refused on each way, and the whole save with it. Mutation:
    read the raw data for ``mark.after`` in ``_check_step_access`` -> red."""
    w = aworld
    job = {"who": ANA_LOW, "boss": ANA_LOW, "salary": 1}

    async def go() -> list[Any]:
        await _upgrade(w, _three_roles)
        await _map(w, w.app, _THREE)

        def save(data: dict[str, Any], *lines: dict[str, Any]) -> Callable[[], Awaitable[Any]]:
            async def body() -> Any:
                rid = await _own(w, w.app, "job", job)
                old = await _own(w, w.app, "task", {**_BOTH, "job": {"id": rid}})
                first, *more = lines
                return {"id": rid, "data": {**data, "tasks": [
                    {"id": old, "data": first}, *({"data": d} for d in more)]}}
            return body

        empty = {"boss": "", "salary": 5}
        return [await _two_ways(w, "job_update", b) for b in (
            save(empty, {"text": "x"}, {"who": ANA_LOW, "boss": "", "text": "n"}),
            save({"title": "t"}, empty),
            save(empty, {"boss": None, "salary": 5}),
            save(empty, {"text": "x"}, {"who": ANA_LOW, **empty}))]

    got = _run(w, go)
    assert [direct for direct, _ in got] == [
        [({**job, "salary": 5}, "update", ["salary"]), ({**_BOTH, "text": "x"}, "update", ["text"]),
         ({"who": ANA_LOW, "text": "n"}, "create", ["job", "text", "who"])],
        [({**job, "title": "t"}, "update", ["title"]),
         ({**_BOTH, "salary": 5}, "update", ["salary"])], _REFUSED, _REFUSED]
    assert [chat for _, chat in got] == [direct for direct, _ in got]


@pytest.mark.parametrize("option", ["append_only", "writer"])
def test_r8_an_option_of_the_object_opens_no_card_and_blames_no_access(
        aworld, monkeypatch, option: str) -> None:
    """OPM-1a. No role changes a record of an append-only object, and only the module
    writes a record of its object. The ask says so after the scope check, and names no
    module, also for a line. A create of an append-only record opens. A member with
    no write role hears ``read_only`` as before. The option comes on between Approve and
    the resend too. Mutation: drop the ``option_refusal`` loop of ``check_write_access``
    -> red, and take ``AppendOnly`` out of ``_chat_write_error`` -> red."""
    w = aworld
    column = {"append_only": "append_only = true", "writer": "writer = 'post_task'"}[option]
    text_ = {"append_only": invoke.APPEND_ONLY_TEXT, "writer": invoke.WRITER_ONLY_TEXT}[option]

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [ANA]})
        task = await _own(w, w.app, "task", {"job": {"id": w.job}, "text": "t"})
        late = await _asked(w, "task_update", {"id": task, "data": {"text": "x"}})
        _admin(w, f"UPDATE studio_objects SET {column} WHERE name = 'task' "
                  "AND package_id = CAST(:p AS uuid)", p=w.app)
        cards = _cards(w)
        no = [await _ask(w, "task_update", {"id": task, "data": {"text": "x"}}),
              await _ask(w, "task_delete", {"id": task}),
              await _ask(w, "job_update", {"id": w.job, "data": {
                  "tasks": [{"id": task, "data": {"text": "x"}}]}})]
        no.append(await _spend(w, "task_update", late))
        assert _cards(w) == cards
        new = await _ask(w, "task_create", {"data": {"job": {"id": w.job}, "text": "n"}})
        await _map(w, w.app, {"lead": [ANA]})
        return no, new, await _ask(w, "task_delete", {"id": task}), await _state(
            w, late), _record_data(w, task)

    no, new, reads, state, data = _run(w, go)
    assert [(s, d["code"]) for s, d in no] == [(422, "access_denied")] * 4, no
    assert {d["message"] for _, d in no} == {text_} and "post_task" not in str(no)
    assert (new[0] == 202) if option == "append_only" else (new[1]["message"] == text_), new
    assert _codes([reads]) == [(403, "read_only")]
    assert state == "refused" and data["text"] == "t"


def _bossed(doc: dict[str, Any]) -> None:
    """A helper writes each task, and it writes a job only as its boss."""
    job = doc["objects"][2]
    job["fields"].append({"key": "boss", "type": "person", "hot": True})
    job["access"] = [_all("clerk"), _all("lead"), {"role": "helper", "read": "all"},
                     {"role": "worker", "read": {"where": "boss = $me"}, "write": "all"}]


def test_r8_a_line_on_a_parent_that_the_member_cannot_change_opens_no_card(aworld) -> None:
    """Ana writes tasks, and only the job ``mine``. A create, a change and a delete of a
    task of the other job are refused, and so is a move out of it or into it. A parent that
    is not there gets the same answer, and so does a line id of another record. Mutation:
    drop the ``_check_line_rights`` call of ``check_write_access`` -> red."""
    w = aworld

    async def go() -> tuple[Any, ...]:
        await _upgrade(w, _bossed)
        await _map(w, w.app, {"helper": [ANA], "worker": [ANA]})
        mine = await _own(w, w.app, "job", {"title": "m", "boss": ANA_LOW})
        far, near = [await _own(w, w.app, "task", {"job": {"id": j}, "text": "t"})
                     for j in (w.job, mine)]
        _denied(w, [
            await _ask(w, "task_create", {"data": {"job": {"id": w.job}, "text": "x"}}),
            await _ask(w, "task_create", {"data": {"job": {"id": str(uuid.uuid4())}}}),
            await _ask(w, "task_update", {"id": far, "data": {"text": "x"}}),
            await _ask(w, "task_delete", {"id": far}),
            await _ask(w, "task_update", {"id": far, "data": {"job": {"id": mine}}}),
            await _ask(w, "task_update", {"id": near, "data": {"job": {"id": w.job}}}),
            await _ask(w, "job_update", {"id": mine, "data": {
                "tasks": [{"id": far, "data": {"text": "x"}}]}}),
            await _ask(w, "job_update", {"id": mine, "data": {
                "tasks": [{"id": str(uuid.uuid4()), "data": {"text": "x"}}]}})])
        assert _cards(w) == 0
        rid = await _asked(w, "job_update", {"id": mine, "data": {
            "tasks": [{"id": near, "data": {"text": "ok"}}, {"data": {"text": "new"}}]}})
        ran = await _spend(w, "job_update", rid)
        # The parent goes to another boss between Approve and the resend.
        late = await _asked(w, "task_update", {"id": near, "data": {"text": "late"}})
        async with tenant_session(w.a) as db:
            job = await objects_store.get_object_by_name(db, "job", package_id=w.app)
            assert job is not None
            await objects_store.update_record(db, OWEN, job.id, mine, {"boss": BEN},
                                              package_id=w.app, viewer=Viewer(OWEN))
        return ran, await _spend(w, "task_update", late), await _state(w, late), _record_data(w, near)

    ran, late, state, near = _run(w, go)
    assert ran[0] == 200 and len(ran[1]["lines"]["tasks"]) == 2, ran
    assert late == _NO_ACCESS and state == "refused" and near["text"] == "ok"


def test_r8_a_role_on_one_object_writes_no_line_in_an_open_object(aworld) -> None:
    """``job`` is open here, so only ``+editor`` writes it, and a clerk writes ``task``. A
    save of a job with a task needs both rights, and so does a task of a job. The ask of a
    member with one right opens no card, and a spend after a right went writes nothing. (A
    manifest cannot declare the reverse: open lines of a parent with ``access``.) The last
    save, with both rights, must run: mutation: drop ``org`` in ``_run_spend`` -> red."""
    w = aworld
    body = {"data": {"title": "Roof", "tasks": [{"data": {"text": "one"}}]}}
    both = {"clerk": [ANA], "+editor": [ANA]}

    async def go() -> tuple[Any, ...]:
        await _upgrade(w, lambda doc: doc["objects"][2].pop("access"))
        line = {"data": {"job": {"id": w.job}, "text": "one"}}
        await _map(w, w.app, {"clerk": [ANA]})
        _denied(w, [await _ask(w, "task_create", line)])
        await _map(w, w.app, {"+editor": [ANA]})
        _denied(w, [await _ask(w, "job_create", body)])
        await _map(w, w.app, both)
        rid, rid2 = await _asked(w, "job_create", body), await _asked(w, "task_create", line)
        count = _records(w, w.app)
        await _map(w, w.app, {"+editor": [ANA]})
        lost = [await _spend(w, "job_create", rid)]
        await _map(w, w.app, {"clerk": [ANA]})
        lost.append(await _spend(w, "task_create", rid2))
        same = _records(w, w.app) == count
        await _map(w, w.app, both)
        return lost, [await _state(w, r) for r in (rid, rid2)], same, await _spend(
            w, "job_create", await _asked(w, "job_create", body))

    lost, state, same, ran = _run(w, go)
    assert lost == [_NO_ACCESS] * 2 and state == ["refused"] * 2 and same
    assert ran[0] == 200, ran


@pytest.mark.parametrize("field", ["text", "doc"])
def test_r8_a_changed_access_is_app_changed_at_the_ask_and_at_the_spend(
        docworld, monkeypatch, field: str) -> None:
    """Version 2 changes the grants of ``slip``, and the install stays at version 1. With a
    file field, the lock of the stamp finds it first. The last ask turns the test of the
    roles off, so the read of the card meets the change. The error of the store never
    reaches the member as a 500. Mutation: drop an ``except AccessChanged`` -> red."""
    w = docworld
    body = {"id": w.slip, "data": {field: None}}

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        rid = await _asked(w, "slip_update", body)
        await _publish_v2(w, lambda doc: doc["objects"][1].pop("access"))
        out = [await _ask(w, "slip_update", body), await _spend(w, "slip_update", rid)]
        if field == "doc":
            async def passes(*_a: Any, **_k: Any) -> None:
                return None

            monkeypatch.setattr(objects_store, "check_write_access", passes)
            out.append(await _ask(w, "slip_update", body))
        return out, await _state(w, rid)

    try:
        got, state = _run(w, go)
        cards = _cards(w)
    finally:
        _drop_cards(w)
    assert _codes(got) == [(409, "app_changed")] * len(got)
    assert {d["message"] for _, d in got} == {invoke.ACCESS_CHANGED_TEXT}
    assert state == "refused" and cards == 1 and _record_data(w, w.slip)["text"] == "a"


def test_r8_the_card_of_a_viewer_names_an_upload_and_no_made_pdf(docworld) -> None:
    """The name of a PDF that the app made can hold a hidden title. The card of Ana says
    that a file goes, with no name. The card of the owner names it, and each card names an
    upload. Mutation: call ``held_names`` for a viewer -> red."""
    from gateway.studio import files_store

    w = docworld

    async def put(name: str) -> None:
        async with tenant_session(w.a) as db:
            obj = await objects_store.get_object_by_name(db, "slip", package_id=w.app)
            assert obj is not None
            w.slip_obj = obj.id
            fid = await files_store.put_file(
                db, OWEN, package_id=w.app, object_id=obj.id, record_id=w.slip, field_key="doc",
                name=name, mime="application/pdf", content=b"%PDF-1.7", app_version=1)
            await objects_store.update_record(db, OWEN, obj.id, w.slip, {"doc": {"id": fid}},
                                              package_id=w.app, viewer=Viewer(OWEN))
        w.file = fid

    async def entries(email: str) -> Any:
        from gateway import app_requests

        status, got = await _ask(w, "slip_update", {"id": w.slip, "data": {"doc": None}},
                                 email=email)
        assert status == 202, got
        async with tenant_session(w.a) as db:
            found = await app_requests.read_request(db, org=w.a, member=email,
                                                    request_id=got["request_id"])
        assert found is not None
        return found["card"]["files"]

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        await put("Secret title.pdf")
        made = await entries(ANA), await entries(OWEN)
        _drop_cards(w)
        _admin(w, "UPDATE studio_record_files SET source = 'upload', content = NULL, "
                  "app_version = NULL, object_key = organization_id::text || "
                  "'/studio-files/' || repeat('a', 32), sha256 = repeat('a', 64) "
                  "WHERE id = CAST(:f AS uuid)", f=w.file)
        return *made, await entries(ANA)

    try:
        ana, owen, upload = _run(w, go)
    finally:
        _drop_cards(w)
        _admin(w, "UPDATE studio_records SET data = data - 'doc' WHERE id = CAST(:r AS uuid)",
               r=w.slip)
    assert ana == [{"field": "doc", "change": "remove"}]
    assert owen == upload == [{"field": "doc", "change": "remove", "name": "Secret title.pdf"}]


def test_r8_a_writer_asks_approves_and_spends_a_file_change(docworld) -> None:
    """Task 7267. Ana does not own the app, and her role writes the slip. The card names
    her upload, and nothing is claimed before the spend. The spend puts the file on the
    record. A second one takes it out and releases it. A record that moves after the ask
    writes nothing. Mutation: drop ``org`` of ``_record_before`` or the ``_record_unmoved``
    call of ``_run_spend`` -> red."""
    from gateway import app_requests
    from gateway.studio import files_store

    w = docworld

    def held(fid: str) -> tuple[Any, ...]:
        with w.p.admin_engine.connect() as c:
            return tuple(c.execute(text(
                "SELECT record_id::text, released_at IS NOT NULL FROM studio_record_files "
                "WHERE id = CAST(:f AS uuid)"), {"f": fid}).one())

    async def change(value: Any) -> tuple[Any, str]:
        """The files of the card, and the approved request."""
        rid = await _asked(w, "slip_update", {"id": w.slip, "data": {"doc": value}})
        async with tenant_session(w.a) as db:
            found = await app_requests.read_request(db, org=w.a, member=ANA, request_id=rid)
        assert found is not None
        return found["card"].get("files"), rid

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        async with tenant_session(w.a) as db:
            obj = await objects_store.get_object_by_name(db, "slip", package_id=w.app)
            assert obj is not None
            fid = await files_store.stage_file(
                db, ANA, package_id=w.app, object_id=obj.id, field_key="doc", name="Receipt.pdf",
                mime="application/pdf", size_bytes=8, sha256="a" * 64,
                object_key=f"{w.a}/{files_store.UPLOAD_SLUG}/{uuid.uuid4().hex}")
        files, rid = await change({"id": fid})
        out = [(files, held(fid))]
        put = await _spend(w, "slip_update", rid)
        out.append((_codes([put]), held(fid), _record_data(w, w.slip).get("doc")))
        late = (await change(None))[1]
        assert (await _write_door(w.a, OWEN, w.app, "slip_update",
                                  {"id": w.slip, "data": {"text": "moved"}}))[0] == 200
        out.append((_codes([await _spend(w, "slip_update", late)]), held(fid),
                    _record_data(w, w.slip).get("doc")))
        files, rid = await change(None)
        out.append((files, _codes([await _spend(w, "slip_update", rid)]), held(fid),
                    _record_data(w, w.slip).get("doc")))
        return fid, *out

    try:
        fid, asked, put, moved, gone = _run(w, go)
    finally:
        _drop_cards(w)
        _admin(w, "UPDATE studio_records SET data = data - 'doc' WHERE id = CAST(:r AS uuid)",
               r=w.slip)
    assert asked == ([{"field": "doc", "change": "add", "name": "Receipt.pdf"}], (None, False))
    assert put == ([(200, None)], (w.slip, False), {"id": fid})
    assert moved == ([(409, "record_changed")], (w.slip, False), {"id": fid})
    assert gone[0][0]["change"] == "remove" and gone[1:] == ([(200, None)], (w.slip, True), None)


def test_r8_two_resends_write_one_record_and_close_one_time(aworld) -> None:
    w = aworld

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        rid = await _asked(w, "slip_create", {"data": {"text": "once"}})
        count = _records(w, w.app)
        both = await asyncio.gather(*(_spend(w, "slip_create", rid) for _ in range(2)))
        made = _records(w, w.app) - count
        lost = await _asked(w, "slip_create", {"data": {"text": "never"}})
        await _map(w, w.app, {"reader": [OPS]})
        closed = await asyncio.gather(*(_spend(w, "slip_create", lost) for _ in range(2)))
        return both, made, closed, await _state(w, lost), lost

    both, made, closed, state, lost = _run(w, go)
    assert sorted(_codes(list(both)), key=str) == [(200, None), (409, "request_spent")]
    assert made == 1 and _codes(list(closed)) == [(403, "read_only")] * 2 and state == "refused"
    rows = [r for r in _audits(w, w.app, ANA) if r.get("reason") == "read_only"]
    assert sorted(str(r.get("request_id")) for r in rows) == sorted([lost, "None"])


def test_r8_a_busy_store_keeps_the_approval_and_an_ask_takes_a_reader_slot(
        aworld, monkeypatch) -> None:
    w = aworld

    async def busy(*_a: Any) -> bool:
        raise objects_store.StoreBusy("busy")

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        rid = await _asked(w, "slip_update", {"id": w.slip, **_SLIP})
        with monkeypatch.context() as m:
            m.setattr(objects_store, "lock_package", busy)
            spend = await _spend(w, "slip_update", rid)
        state = await _state(w, rid)
        monkeypatch.setitem(invoke._READS_IN_FLIGHT, w.a, invoke.READERS_PER_ORG)
        ask = await _ask(w, "slip_delete", {"id": w.slip})
        owner = await _ask(w, "slip_delete", {"id": w.slip}, email=OWEN)
        return spend, state, ask, owner

    spend, state, ask, owner = _run(w, go)
    assert _codes([spend, ask]) == [(503, "store_busy")] * 2 and state == "approved"
    assert ask[1]["message"] == invoke.READ_BUSY_MESSAGE and owner[0] == 202
    assert _record_data(w, w.slip)["text"] == "a"


def test_r8_an_outside_agent_and_a_run_with_no_person_write_and_close_nothing(
        aworld, monkeypatch) -> None:
    """Both fail with the role, and without it neither closes the approved request."""
    import dataclasses

    from acb_auth.roles import AgentScope
    from acb_common.no_person import no_person_scope

    w = aworld
    plain = _user
    body = {"id": w.slip, **_SLIP}

    async def calls(rid: str) -> list[tuple[int, Any]]:
        return [await _ask(w, "slip_update", body), await _spend(w, "slip_update", rid),
                _plain(await _write_door(w.a, ANA, w.app, "slip_update", body, direct=False))]

    async def both(rid: str) -> list[list[tuple[int, Any]]]:
        with no_person_scope():
            alone = await calls(rid)
        with monkeypatch.context() as m:
            m.setattr(sys.modules[__name__], "_user", lambda *a, **k: dataclasses.replace(
                plain(*a, **k), agent=AgentScope(connection_id="c1")))
            return [alone, await calls(rid)]

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        rid = await _asked(w, "slip_update", body)
        have = await both(rid)
        await _map(w, w.app, {"reader": [OPS]})
        return have, await both(rid), await _state(w, rid)

    (alone, agent), lost, state = _run(w, go)
    assert _codes(alone) == [(403, "no_person_present")] * 2 + [(403, "approval_required")]
    assert "ask=1" not in alone[2][1]["message"]
    assert _codes(agent) == [(403, "read_only")] * 3
    assert [_codes(one) for one in lost] == [[(403, "read_only")] * 3] * 2
    assert state == "approved" and _cards(w) == 1 and _record_data(w, w.slip)["text"] == "a"


def test_r8_with_the_flag_off_no_ask_opens_and_an_approval_stays(aworld, monkeypatch) -> None:
    """The flag goes off between Approve and the resend. Each answer is the one of before,
    and no new step runs. Mutation: drop ``app_roles_on`` of ``_close_lost`` -> red."""
    w = aworld
    body = {"id": w.slip, **_SLIP}

    async def never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a new step ran with the flag off")

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"clerk": [OPS]})
        rid = await _asked(w, "slip_update", body)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.b)
        with monkeypatch.context() as m:
            m.setattr(invoke, "_test_spend", never)
            m.setattr(objects_store, "check_write_access", never)
            m.setattr(objects_store, "lock_package", never)
            off = [await _ask(w, "slip_update", body), await _spend(w, "slip_update", rid),
                   _plain(await _write_door(w.a, ANA, w.app, "slip_update", body, direct=False))]
        state = await _state(w, rid)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.a)
        return off, state, await _spend(w, "slip_update", rid)

    off, state, on = _run(w, go)
    assert off == [(403, {"code": "read_only", "message": invoke.REFUSALS["read_only"]})] * 3
    assert state == "approved" and on[0] == 200


def test_r8_an_app_that_reads_the_core_opens_no_ask(aworld, monkeypatch) -> None:
    """BRAIN-8a. The app starts to read a deal, so it saves nothing for a member. The ask
    is ``read_only``, and a resend of an older approval closes it."""
    w = aworld
    for flag in ("studio_door_ops_orgs", "studio_core_reads_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*")

    async def go() -> tuple[Any, ...]:
        await _map(w, w.app, {"+editor": [ANA]})
        body = {"id": w.note, **_SLIP}
        rid = await _asked(w, "note_update", body)
        await _publish_v2(w, lambda doc: doc["actions"].append(
            {"id": "deal", "uses": "crm.get_deal"}))
        return [await _ask(w, "note_update", body), await _spend(w, "note_update", rid)], \
            await _state(w, rid)

    got, state = _run(w, go)
    assert _codes(got) == [(403, "read_only")] * 2 and state == "refused"
    assert _record_data(w, w.note)["text"] == "n"


# ── SHARE-1c-2a: what Mira reads of the rights ─────────────────────────────


def _tools(w: Any, monkeypatch: Any, email: str = ANA, org: str = "") -> Any:
    """The chat tools of *email*, wired to the real Studio router with *org* bound. The one
    fake is the network."""
    import httpx
    from acb_auth import get_current_user
    from acb_skills import studio_tools as st
    from fastapi import FastAPI
    from gateway.routes import agent_requests
    from gateway.routes.studio import router

    org = org or w.a
    app = FastAPI()
    app.include_router(router)
    app.include_router(agent_requests.router)
    app.dependency_overrides[get_current_user] = lambda: _user(org, email)
    # A second call must not wrap the client of the first one, which holds the other member.
    w.real_client = getattr(w, "real_client", httpx.AsyncClient)
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: w.real_client(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: email)
    monkeypatch.setattr(st, "_run_org", lambda: org)
    return st


async def _bound(org: str, fn: Callable[[], Awaitable[Any]]) -> Any:
    token = bind_tenant(org)
    try:
        return await fn()
    finally:
        release_tenant(token)


def test_r8_the_chat_read_says_what_the_member_may_do(aworld, monkeypatch) -> None:
    """SHARE-1c-2a, two orgs. A clerk reads the verbs, the closed key and the write actions, and
    each named write opens a card. A member with no role, the owner and an org off the flag
    read the answer of before, byte for byte. Zed of org B reads nothing of the app."""
    w = aworld
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True)

    async def read(email: str = ANA, org: str = "") -> Any:
        st = _tools(w, monkeypatch, email, org)
        return await _bound(org or w.a, lambda: st.studio_package_get(w.app))

    async def go() -> dict[str, Any]:
        got: dict[str, Any] = {}
        await _map(w, w.app, {"reader": [OPS]})
        got["looks"] = await read()
        await _map(w, w.app, {})
        got["none"], got["owner"] = await read(), await read(OWEN)
        await _map(w, w.app, {"clerk": [OPS]})
        got["clerk"], got["owner_on"] = await read(), await read(OWEN)
        got["zed"] = await read(ZED, w.b)
        st = _tools(w, monkeypatch)
        got["asked"] = await _bound(w.a, lambda: st.studio_record_create(
            w.app, "slip", data={"who": BEN, "text": "new"}))
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.b)
        got["off"], got["owner_off"] = await read(), await read(OWEN)
        return got

    got = _run(w, go)
    clerk, off = got["clerk"], got["off"]
    assert {o["name"]: o["can"] for o in clerk["objects"]} == {
        "note": {"verbs": ["list", "get"], "closed": [], "no_new": [], "changed": None},
        "slip": {"verbs": ["list", "get", "create", "update", "delete"], "closed": ["salary"],
                 "no_new": [], "changed": None},
        "job": {"verbs": ["list", "get", "create", "update", "delete"], "closed": [],
                "no_new": [], "changed": None},
        "task": {"verbs": ["list", "get", "create", "update", "delete"], "closed": [],
                 "no_new": [], "changed": None}}
    writes = {a["id"] for a in clerk["actions"]} - {a["id"] for a in off["actions"]}
    assert writes == {f"{o}_{v}" for o in ("slip", "job", "task")
                      for v in ("create", "update", "delete")}
    assert "slip (create, update, delete)" in clerk["note"] and "note (" not in clerk["note"]
    assert got["asked"]["state"] == "awaiting", got["asked"]
    # No role, no person and no group is in the answer.
    whole = json.dumps(clerk)
    assert not any(x in whole for x in ("@", "group:", '"clerk"', "unread")), whole
    # The answers of before.
    before = json.dumps(off)
    assert "can" not in off["objects"][0] and off["note"].endswith("only its owner can change them.")
    assert json.dumps(got["none"]) == json.dumps(got["looks"]) == before
    assert json.dumps(got["owner"]) == json.dumps(got["owner_on"]) == json.dumps(got["owner_off"])
    assert got["zed"]["ok"] is False and got["zed"]["status"] == 404
    assert "slip" not in json.dumps(got["zed"])


def test_r8_an_app_that_reads_the_core_saves_nothing_in_the_words_too(cworld, monkeypatch) -> None:
    """SHARE-1c-2a. The real ``core`` of the route. A clerk of a core app reads no write action
    and the sentence, and the door then refuses the ask that a caller sends anyway."""
    w = cworld

    async def go() -> tuple[Any, Any]:
        pid = await w.new_app(core=True)
        await _map(w, pid, {"clerk": [ANA], "+editor": [ANA]})
        st = _tools(w, monkeypatch)
        read = await _bound(w.a, lambda: st.studio_package_get(pid))
        return read, await _bound(w.a, lambda: st.studio_record_create(
            pid, "note", data={"text": "x"}))

    read, asked = _run(w, go)
    assert "This app saves nothing for the member" in read["note"]
    assert {a["uses"].rsplit(".", 1)[1] for a in read["actions"]} <= {"list", "get"}
    assert asked["saved"] is False and asked["code"] == "read_only"
    assert "in Studio" not in json.dumps(asked)


def test_r8_a_member_runs_a_named_action_with_a_set_from_the_chat(aworld, monkeypatch) -> None:
    """SHARE-1c-2a, review. The only update of ``slip`` has a ``set``. The note names it, the plain
    call asks nothing, and the real door opens and runs the named one for a clerk."""
    w = aworld
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True)

    def change(doc: dict[str, Any]) -> None:
        doc["actions"] = [a for a in doc["actions"] if a["id"] != "slip_update"] + [
            {"id": "slip_sign", "uses": "object:slip.update", "set": {"text": "signed"}}]

    async def go() -> list[Any]:
        await _upgrade(w, change)
        await _map(w, w.app, {"clerk": [OPS]})
        st = _tools(w, monkeypatch)
        read = await _bound(w.a, lambda: st.studio_package_get(w.app))
        plain = await _bound(w.a, lambda: st.studio_record_update(
            w.app, "slip", w.slip, data={"text": "x"}))
        asked = await _bound(w.a, lambda: st.studio_record_update(
            w.app, "slip", w.slip, action="slip_sign"))
        assert asked.get("state") == "awaiting", asked
        await _approve(w, asked["request_id"])
        ran = await _bound(w.a, lambda: st.studio_record_update(request_id=asked["request_id"]))
        return [read["note"], plain, ran]

    note, plain, ran = _run(w, go)
    assert "with a named action only: slip (update: slip_sign)." in note, note
    assert "slip (create, delete)" in note
    assert plain["saved"] is False and "no plain action" in plain["errors"][0]["message"]
    assert ran["saved"] is True, ran
    assert _record_data(w, w.slip)["text"] == "signed"
