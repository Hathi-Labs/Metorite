"""WS-STU D13c — the render of one record into one PDF, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/D13c.md``. Code:
``routes/studio/invoke.py`` (``_run_render`` and its steps),
``studio/objects_store.lock_record``, ``studio/files_store.put_file`` and
``studio/record_document.py``. The hermetic twin is
``tests/unit/test_studio_document_render.py``.

The door runs on a phase-4 promoted scratch database, as the app role with
NOBYPASSRLS, so FORCE RLS binds each statement. Org A has Owen, who owns one
package. Org B has Zed, who owns another of the same shape. The object
``invoice`` holds ``title``, ``amount`` (money) and the file fields ``pdf``
and ``other``. The renderer is the real one: a child process makes the PDF.
The logo read is stubbed to "no logo", because ``test_org_settings_tenancy_r8.py``
owns that read and the hermetic twin owns the logo rules.

**Acceptance.**

a. A direct call renders one record into one PDF. A ``studio_record_files``
   row holds the bytes, the field names it, and GET ``.../files/{fid}``
   serves the same bytes. The audit row holds ``file_id`` and
   ``size_bytes``, and no value. Org B gets 404 for the package and the file.
b. The flag off writes nothing.
c. A refusal after the render leaves no file row: a record that changed
   between the two sessions (409), and an object that turned append-only
   between them (422 ``access_denied`` from the store, after the file).
d. A render write and a publish of the same package never deadlock. One test
   holds the ``apps`` row as a publish does and takes the org lock while the
   render waits. Another runs renders and publishes at once.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    ~/lanes/r8run uv run pytest tests/unit/test_studio_document_render_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**R7: mutate.** Run by the builder (2026-12-01), each restored after the run:

* M6. ``objects_store.lock_record``: drop the first ``_lock_org(db,
  share_package=...)`` call, so the org lock comes first. Red:
  ``test_r8_a_holder_of_the_apps_row_takes_the_org_lock_while_a_render_waits``.
* M3. ``objects_store.lock_record``: skip the compare of ``updated_at``. Red:
  ``test_r8_a_refusal_after_the_render_leaves_no_file_row[changed]``.
* M4. ``invoke._render_store``: drop ``raise _Undo``. Red:
  ``test_r8_a_refusal_after_the_render_leaves_no_file_row[append_only]``.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, direct_proof
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway import pdf_render
from gateway.routes.studio import files, invoke, packages
from gateway.studio import objects_store, packages_store, record_document
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@d13c.test"
ZED = f"zed.{TAG}@d13c.test"
_EMAIL_LIKE = f"%.{TAG}@d13c.test"
_SLUG_LIKE = f"d13c{TAG}-%"
STUDIO = ("feature:studio",)
DIRECT_KEY = "r8-direct-key-" + "d" * 30


def _manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Invoices", "purpose": "Bill the work.",
        "objects": [{"name": "invoice", "fields": [
            {"key": "title", "type": "text"}, {"key": "amount", "type": "money"},
            {"key": "pdf", "type": "file"}, {"key": "other", "type": "file"}]}],
        "actions": [{"id": "slip", "uses": "object:invoice.render"},
                    {"id": "peek", "uses": "object:invoice.get"}],
    }


def _user(org: str, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(STUDIO)), organization_id=org)


class _Request:
    def __init__(self, payload: Any = None, headers: dict[str, str] | None = None,
                 path: str = "/") -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", dict(headers or {})
        self.url = SimpleNamespace(path=path)
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


async def _route(route: str, org: str, email: str, pid: str | None = None,
                 payload: Any = None) -> tuple[int, Any]:
    handler = getattr(packages, route)
    kwargs: dict[str, Any] = {"user": _user(org, email)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "publish"):
        kwargs["request"] = _Request(payload)
    token = bind_tenant(org)
    try:
        return 200, await handler(**kwargs)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _render(org: str, email: str, pid: str, rid: str, field: str = "pdf"
                  ) -> tuple[int, Any]:
    """One direct render through the real door, with *org* bound."""
    where = f"/studio/apps/{pid}/actions/slip"
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", where)}
    request = _Request({"id": rid, "field": field}, headers=headers, path=where)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, "slip", request=request,
                                               user=_user(org, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _get(org: str, email: str, pid: str, rid: str, fid: str) -> tuple[int, Any]:
    token = bind_tenant(org)
    try:
        got = await files.get_record_file(pid, "invoice", rid, fid, user=_user(org, email))
        return 200, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _admin(world: Any, sql: str, **params: Any) -> Any:
    with world.p.admin_engine.begin() as c:
        res = c.execute(text(sql), params)
        return res.all() if res.returns_rows else []


async def _package(org: str, member: str, mid: str) -> str:
    status, got = await _route("create_package", org, member, payload=_manifest(mid))
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await _route("publish", org, member, pid, payload={})
    assert status == 200, got
    return pid


async def _record(org: str, member: str, pid: str, data: dict[str, Any]) -> str:
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, "invoice", package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, member, obj.id, data, package_id=pid,
                                                viewer=Viewer(member))
        assert rec is not None
        return str(rec.id)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_documents_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(record_document, "load_org_setting", lambda key: None)
    with p.admin_engine.begin() as c:
        for email, org in ((OWEN, p.org_a), (ZED, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": email, "org": org})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, between=None, rendered=None)
    real = pdf_render.render_pdf

    async def _hooked(*args: Any, **kwargs: Any) -> bytes:
        pdf = await real(*args, **kwargs)
        if w.rendered is not None:
            w.rendered.set()
        if w.between is not None:
            # Between session A and session B: no session of the door is open.
            await asyncio.to_thread(w.between)
        return pdf

    monkeypatch.setattr(pdf_render, "render_pdf", _hooked)

    async def setup() -> None:
        w.pid = await _package(w.a, OWEN, f"d13c{TAG}-one")
        w.pid_b = await _package(w.b, ZED, f"d13c{TAG}-zed")
        w.r1 = await _record(w.a, OWEN, w.pid, {
            "title": "INV 7", "amount": {"minor": 1234550, "currency": "INR"}})
        w.z1 = await _record(w.b, ZED, w.pid_b, {"title": "Org B"})

    _run(w, setup)
    invoke._IN_FLIGHT.clear()
    yield w
    invoke._IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("studio_record_files", "package_id"), ("app_audit", "app_id"),
                           ("studio_objects", "package_id"), ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def _files(world: Any, rid: str) -> list[Any]:
    return _admin(world, "SELECT id::text, field_key, name, mime, size_bytes, content "
                         "FROM studio_record_files WHERE record_id = CAST(:r AS uuid)", r=rid)


def _data(world: Any, rid: str) -> dict[str, Any]:
    return _admin(world, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)",
                  r=rid)[0][0]


def _audits(world: Any, pid: str) -> list[dict[str, Any]]:
    rows = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                         "AND kind = 'action' ORDER BY id", p=pid)
    return [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]


# ── a. A render writes, and the route serves it ────────────────────────────


def test_r8_a_render_writes_the_file_and_the_field_and_the_route_serves_it(world) -> None:
    async def go() -> Any:
        status, got = await _render(world.a, OWEN, world.pid, world.r1)
        assert status == 200, got
        fid = got["file"]["id"]
        served = await _get(world.a, OWEN, world.pid, world.r1, fid)
        other_org = await _get(world.b, ZED, world.pid, world.r1, fid)
        door_b = await _render(world.b, ZED, world.pid, world.r1)
        return got, served, other_org, door_b

    got, (s_status, served), (b_status, _), (d_status, _) = _run(world, go)
    (row,) = _files(world, world.r1)
    assert (row[0], row[1], row[3]) == (got["file"]["id"], "pdf", "application/pdf")
    assert row[2] == got["file"]["name"] == "invoice — INV 7.pdf"
    assert bytes(row[5]).startswith(b"%PDF") and row[4] == got["file"]["size_bytes"]
    assert _data(world, world.r1)["pdf"] == {"id": got["file"]["id"]}
    assert got["record"] == {"id": world.r1}
    assert s_status == 200 and served.body == bytes(row[5])
    # Another org: 404 for the file and for the package, and no file row.
    assert b_status == 404 and d_status == 404
    detail = _audits(world, world.pid)[-1]
    assert detail["outcome"] == "ran" and detail["file_id"] == got["file"]["id"]
    assert detail["size_bytes"] == row[4] and detail["record_id"] == world.r1
    assert "INV 7" not in json.dumps(detail) and "12345" not in json.dumps(detail)


def test_r8_a_second_render_adds_a_row_and_moves_the_field(world) -> None:
    async def go() -> Any:
        first = await _render(world.a, OWEN, world.pid, world.r1)
        second = await _render(world.a, OWEN, world.pid, world.r1, field="other")
        third = await _render(world.a, OWEN, world.pid, world.r1)
        return first, second, third

    (s1, g1), (s2, g2), (s3, g3) = _run(world, go)
    assert (s1, s2, s3) == (200, 200, 200)
    assert len(_files(world, world.r1)) == 3
    data = _data(world, world.r1)
    assert data["pdf"] == {"id": g3["file"]["id"]} and data["other"] == {"id": g2["file"]["id"]}
    assert g1["file"]["id"] != g3["file"]["id"]


# ── b. The flag off ────────────────────────────────────────────────────────


def test_r8_the_flag_off_writes_nothing(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_documents_orgs", "")
    status, detail = _run(world, lambda: _render(world.a, OWEN, world.pid, world.r1))
    assert (status, detail["code"]) == (403, "source_not_open")
    assert _files(world, world.r1) == [] and "pdf" not in _data(world, world.r1)


# ── c. A refusal after the render leaves no file row ───────────────────────


@pytest.mark.parametrize("case", ["changed", "append_only"])
def test_r8_a_refusal_after_the_render_leaves_no_file_row(world, case) -> None:
    def between() -> None:
        if case == "changed":
            # Another writer changes the record while its PDF is made.
            _admin(world, "UPDATE studio_records SET data = data || '{\"title\": \"Edited\"}', "
                          "updated_at = now() WHERE id = CAST(:r AS uuid)", r=world.r1)
        else:
            # The object turns append-only while its PDF is made. Session B
            # passes the door, so the store refuses the update after the file.
            _admin(world, "UPDATE studio_objects SET append_only = true "
                          "WHERE package_id = CAST(:p AS uuid)", p=world.pid)

    world.between = between
    status, detail = _run(world, lambda: _render(world.a, OWEN, world.pid, world.r1))
    if case == "changed":
        assert (status, detail["code"]) == (409, "record_changed")
    else:
        assert (status, detail["code"]) == (422, "access_denied")
        assert "append-only" in detail["message"]
    assert _files(world, world.r1) == []
    assert "pdf" not in _data(world, world.r1)
    last = _audits(world, world.pid)[-1]
    assert last["outcome"] == "refused" and "file_id" not in last


# ── d. A render and a publish never deadlock ───────────────────────────────

_WAITING_SQL = ("SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND cardinality(pg_blocking_pids(pid)) > 0")


def test_r8_a_holder_of_the_apps_row_takes_the_org_lock_while_a_render_waits(world) -> None:
    """A publish holds the ``apps`` row ``FOR UPDATE`` and then takes the org
    lock. The holder plays that publish. The render reaches session B while
    the holder keeps the row. In the one order the render waits at the
    ``apps`` row and holds no org lock, so the holder gets the org lock at
    once. With the org lock first, the render would hold it and wait for the
    row at the INSERT of its file: a deadlock."""
    async def go() -> tuple[Any, float]:
        world.rendered = asyncio.Event()
        async with tenant_session(world.a) as hold:
            assert await packages_store.get_package(hold, OWEN, world.pid, for_update=True)
            task = asyncio.create_task(_render(world.a, OWEN, world.pid, world.r1))
            await asyncio.wait_for(world.rendered.wait(), 60)
            # Wait until session B of the render waits on a lock of the holder.
            for _ in range(200):
                waiting = await asyncio.to_thread(lambda: _admin(world, _WAITING_SQL)[0][0])
                if waiting:
                    break
                await asyncio.sleep(0.02)
            assert waiting, "the render never waited on the holder"
            # A deadlock never returns, so a 30 s guard fails it. No tight bound.
            await asyncio.wait_for(objects_store.lock_org(hold), 30)
        return await task

    status, detail = _run(world, go)
    # The render waited at most 1 s at the apps row: it ran, or it was busy.
    assert status == 200 or (status, detail["code"]) == (503, "store_busy"), (status, detail)


def test_r8_renders_and_publishes_of_one_package_never_deadlock(world) -> None:
    """Six rounds. Two renders of two records and a publish of the same
    package, at once, on real connections. A racer may get 503
    ``store_busy``, and none raises 40P01 or answers 500."""
    async def go() -> list[list[Any]]:
        r2 = await _record(world.a, OWEN, world.pid, {"title": "INV 8"})
        rounds = []
        for i in range(6):
            calls = [_render(world.a, OWEN, world.pid, world.r1),
                     _route("publish", world.a, OWEN, world.pid, payload={}),
                     _render(world.a, OWEN, world.pid, r2)]
            if i % 2:
                calls.reverse()
            rounds.append(list(await asyncio.gather(*calls, return_exceptions=True)))
        return rounds

    rounds = _run(world, go)
    ran = 0
    for got in rounds:
        for answer in got:
            assert not isinstance(answer, BaseException), repr(answer)
            status, detail = answer
            # 429: one member makes one PDF at a time (render_pdf). 503: a
            # bounded lock wait, or no free slot of the renderer.
            assert status in (200, 429, 503), (status, detail)
            if status == 503:
                assert detail["code"] in ("store_busy", "render_failed"), detail
            ran += status == 200 and isinstance(detail, dict) and "file" in detail
    # Each render that answered 200 left one file row, and no other render did.
    rows = _admin(world, "SELECT count(*) FROM studio_record_files "
                         "WHERE package_id = CAST(:p AS uuid)", p=world.pid)[0][0]
    assert rows == ran
