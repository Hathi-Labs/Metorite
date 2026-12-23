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
c2. D13c-3. A second render of a field replaces the row of that field, and
   the old file is 404 for the owner too. The row of another field stays. A
   refused second render (``record_changed``, ``app_changed``, append-only)
   keeps the old row and adds none. Org B deletes no row of org A. No live
   version, and a live version without the object, give 409
   ``not_published`` with no render.
d. A render write and a publish of the same package never deadlock. One test
   holds the ``apps`` row as a publish does and takes the org lock while the
   render waits. Another runs renders and publishes at once.

e. Round 2 (P0). An employee viewer opens the PDF of the owner's render, and
   its text, its title and its file name hold no value that the employee
   grant hides and no title of a relation target that the employee may not
   read. A later publish that adds a hide closes an older file, and a viewer
   of an older version reads no file. The row rule of the record binds the
   serve route. Before round 2 the first three of these were red (run
   2026-12-01 with the round 2 code stashed: MARKNAME, MARKBANK and MARKDEPT
   in the text, and two 200 answers where 404 is due).
f. D13c-3, slice 4771b. The file row holds the live version of the render.
   A file of version N stays 404 for a viewer when N+1 is live, also when
   its ``created_at`` is later than the publish of N+1 (the race of a late
   commit). A row with no version is 404 for a viewer and 200 for the owner.
g. D13c-2 (``ai_studio_rows/D13c-2.md``). The PDF prints the lines of its
   parent only, and no line of org B. 500 lines render, and 501 give 413 with
   no child process and no file row. A line that changes between the two
   sessions gives 409, and a line object with ``access`` gives 422
   ``lines_restricted``. The cases and their mutations are at the end.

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
* Mm1. ``objects_store.reader_hidden_keys``: add nothing to the union. Red:
  the employee test, the later-publish test and
  ``test_r8_reader_hidden_keys_is_the_union_of_each_role``.
* Mm2. ``invoke._render_read``: read the relation titles as the owner. Red:
  ``test_r8_an_employee_viewer_reads_no_hidden_value_of_the_pdf``.
* Mm3. ``files._read``: drop the check of the file time. Red:
  ``test_r8_a_later_publish_that_adds_a_hide_closes_an_older_file``. Slice
  4771b replaced that check with the check of the version.
* Mm4. ``files._read``: drop the check of the live version. Red:
  ``test_r8_a_viewer_of_an_older_version_reads_no_file``.
* D13c-3, run 2026-12-01. Drop the call of ``drop_replaced``, or the field
  filter of ``_DROP_SQL``: red
  ``test_r8_a_second_render_replaces_the_row_of_its_field``. Drop ``id <>``:
  red that test and eight more, because each render deletes its own row.
  Drop ``_BOUND_ORG`` from ``_DROP_SQL``: this suite stays green, because RLS
  binds the org too. The hermetic
  ``test_studio_record_files.py::test_the_drop_sql_names_the_bound_org_and_the_field``
  is red. Give ``object_missing`` again for each of the two ``not_published``
  cases: red the R8 test of that case.
* D13c-3 slice 4771b, run 2026-12-01. Put the time compare
  ``found.created_at < live.published_at`` back in ``files._read``: red
  ``test_r8_a_file_of_an_older_version_stays_closed_after_a_late_publish`` and
  ``test_r8_a_file_with_no_version_is_closed_to_a_viewer``. Let a NULL version
  through: red the second. Pass ``app_version=None`` from
  ``_render_store``: red five tests, the two above and the three viewer tests
  of round 2. The hermetic twins go red too.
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
from fastapi import HTTPException, Response
from gateway import pdf_render
from gateway.routes.studio import files, invoke, packages
from gateway.studio import files_store, objects_store, packages_store, record_document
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
    if route in ("create_package", "publish", "save_draft"):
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
            # An async step (a publish) runs in this loop, on the same engine.
            if asyncio.iscoroutinefunction(w.between):
                await w.between()
            else:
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


def test_r8_a_second_render_replaces_the_row_of_its_field(world) -> None:
    """D13c-3. The third render replaces the row of ``pdf`` and keeps the row
    of ``other``. The first file is 404 for the owner too. Mutations: drop the
    call of ``drop_replaced`` (3 rows), drop the field filter (the row of
    ``other`` goes), drop ``id <>`` (the new row goes): each turns this red."""
    async def go() -> Any:
        first = await _render(world.a, OWEN, world.pid, world.r1)
        second = await _render(world.a, OWEN, world.pid, world.r1, field="other")
        third = await _render(world.a, OWEN, world.pid, world.r1)
        gone = await _get(world.a, OWEN, world.pid, world.r1, first[1]["file"]["id"])
        kept = await _get(world.a, OWEN, world.pid, world.r1, second[1]["file"]["id"])
        new = await _get(world.a, OWEN, world.pid, world.r1, third[1]["file"]["id"])
        return first, second, third, gone, kept, new

    (s1, g1), (s2, g2), (s3, g3), gone, kept, new = _run(world, go)
    assert (s1, s2, s3) == (200, 200, 200)
    rows = {(r[1], r[0]) for r in _files(world, world.r1)}
    assert rows == {("pdf", g3["file"]["id"]), ("other", g2["file"]["id"])}
    data = _data(world, world.r1)
    assert data["pdf"] == {"id": g3["file"]["id"]} and data["other"] == {"id": g2["file"]["id"]}
    assert g1["file"]["id"] != g3["file"]["id"]
    assert gone[0] == 404 and kept[0] == 200 and new[0] == 200
    # The audit row of each render counts the rows that it deleted.
    assert [a.get("replaced") for a in _audits(world, world.pid)[-3:]] == [0, 0, 1]


def test_r8_org_b_cannot_delete_a_file_row_of_org_a(world) -> None:
    """The sweep runs as the app role with org B bound, and names each id of
    a row of org A. RLS and the bound org leave the row, and the count is 0."""
    async def go() -> Any:
        status, got = await _render(world.a, OWEN, world.pid, world.r1)
        assert status == 200, got
        (oid,) = _admin(world, "SELECT object_id::text FROM studio_records "
                               "WHERE id = CAST(:r AS uuid)", r=world.r1)[0]
        async with tenant_session(world.b) as db:
            dropped = await files_store.drop_replaced(
                db, package_id=world.pid, object_id=oid, record_id=world.r1,
                field_key="pdf", keep_id=str(uuid.uuid4()))
        return got, dropped

    got, dropped = _run(world, go)
    assert dropped == 0
    assert [r[0] for r in _files(world, world.r1)] == [got["file"]["id"]]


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


@pytest.mark.parametrize("case", ["changed", "app_changed", "append_only"])
def test_r8_a_refused_render_keeps_the_old_file(world, case) -> None:
    """D13c-3. A first render writes a file. A second render is refused after
    its PDF: the record changed, the app was published, or the object turned
    append-only. The old row, the field and the serve of the old file stay,
    and the refusal adds no row."""
    async def between() -> None:
        if case == "changed":
            await asyncio.to_thread(
                _admin, world, "UPDATE studio_records SET data = data || "
                "'{\"title\": \"Edited\"}', updated_at = now() WHERE id = CAST(:r AS uuid)",
                r=world.r1)
        elif case == "app_changed":
            status, got = await _route("publish", world.a, OWEN, world.pid, payload={})
            assert status == 200, got
        else:
            await asyncio.to_thread(
                _admin, world, "UPDATE studio_objects SET append_only = true "
                "WHERE package_id = CAST(:p AS uuid)", p=world.pid)

    async def go() -> Any:
        first = await _render(world.a, OWEN, world.pid, world.r1)
        world.between = between
        second = await _render(world.a, OWEN, world.pid, world.r1)
        world.between = None
        old = await _get(world.a, OWEN, world.pid, world.r1, first[1]["file"]["id"])
        return first, second, old

    (s1, g1), (status, detail), old = _run(world, go)
    assert s1 == 200, g1
    want = {"changed": (409, "record_changed"), "app_changed": (409, "app_changed"),
            "append_only": (422, "access_denied")}[case]
    assert (status, detail["code"]) == want, detail
    assert [r[0] for r in _files(world, world.r1)] == [g1["file"]["id"]]
    assert _data(world, world.r1)["pdf"] == {"id": g1["file"]["id"]}
    assert old[0] == 200
    last = _audits(world, world.pid)[-1]
    assert last["outcome"] == "refused" and "file_id" not in last and "replaced" not in last


# ── D13c-3. A render needs a live version that holds the object ───────────


async def _draft_record(org: str, pid: str) -> str:
    """Define ``invoice`` in the draft of *pid*, and add one record."""
    async with tenant_session(org) as db:
        obj = await objects_store.define_object(
            db, OWEN, package_id=pid, name="invoice",
            fields=[{"key": "title", "type": "text"}, {"key": "pdf", "type": "file"}])
        assert obj is not None
    return await _record(org, OWEN, pid, {"title": "Draft"})


def test_r8_a_render_with_no_live_version_is_409_not_published(world) -> None:
    """A package that was never published: no reader reads it, so no PDF."""
    async def go() -> Any:
        status, got = await _route("create_package", world.a, OWEN,
                                   payload=_manifest(f"d13c{TAG}-draft"))
        assert status == 200, got
        pid = str(got["package"]["id"])
        rid = await _draft_record(world.a, pid)
        world.rendered = asyncio.Event()
        return pid, rid, await _render(world.a, OWEN, pid, rid)

    pid, rid, (status, detail) = _run(world, go)
    assert (status, detail["code"]) == (409, "not_published"), detail
    # STU-RUN-2: the check of the door refuses first, for each action.
    assert detail["message"] == invoke.NOT_PUBLISHED_TEXT
    assert not world.rendered.is_set() and _files(world, rid) == []
    last = _audits(world, pid)[-1]
    assert (last["outcome"], last["reason"]) == ("refused", "not_published")


def test_r8_a_render_action_of_the_draft_only_is_403_not_declared(world) -> None:
    """Version 1 holds ``memo`` only. The draft adds ``invoice`` and the
    render action, and no publish follows. STU-RUN-2 (task 6019): the door runs
    version 1, so the render action is not there. The 409 of a version that
    declares the render and not the object stays in the hermetic twin."""
    def memo(mid: str, *, invoice: bool) -> dict[str, Any]:
        m = _manifest(mid)
        objects = [{"name": "memo", "fields": [{"key": "title", "type": "text"}]}]
        actions = [{"id": "note", "uses": "object:memo.get"}]
        m["objects"] = objects + (m["objects"] if invoice else [])
        m["actions"] = actions + (m["actions"] if invoice else [])
        return m

    async def go() -> Any:
        mid = f"d13c{TAG}-memo"
        status, got = await _route("create_package", world.a, OWEN,
                                   payload=memo(mid, invoice=False))
        assert status == 200, got
        pid = str(got["package"]["id"])
        assert (await _route("publish", world.a, OWEN, pid, payload={}))[0] == 200
        status, got = await _route("save_draft", world.a, OWEN, pid,
                                   payload=memo(mid, invoice=True))
        assert status == 200, got
        rid = await _draft_record(world.a, pid)
        world.rendered = asyncio.Event()
        return pid, rid, await _render(world.a, OWEN, pid, rid)

    pid, rid, (status, detail) = _run(world, go)
    assert (status, detail["code"]) == (403, "not_declared"), detail
    assert detail["message"] == invoke.DRAFT_ONLY_TEXT
    assert not world.rendered.is_set() and _files(world, rid) == []
    assert _audits(world, pid)[-1]["reason"] == "not_declared"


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
        world.r2 = await _record(world.a, OWEN, world.pid, {"title": "INV 8"})
        rounds = []
        for i in range(6):
            calls = [_render(world.a, OWEN, world.pid, world.r1),
                     _route("publish", world.a, OWEN, world.pid, payload={}),
                     _render(world.a, OWEN, world.pid, world.r2)]
            if i % 2:
                calls.reverse()
            rounds.append(list(await asyncio.gather(*calls, return_exceptions=True)))
        return rounds

    rounds = _run(world, go)
    ran: set[str] = set()
    for got in rounds:
        for answer in got:
            assert not isinstance(answer, BaseException), repr(answer)
            status, detail = answer
            # 429: one member makes one PDF at a time (render_pdf). 503: a
            # bounded lock wait, or no free slot of the renderer. 409
            # app_changed (round 2): a publish came between the two sessions.
            assert status in (200, 409, 429, 503), (status, detail)
            if status == 409:
                assert detail["code"] == "app_changed", detail
            if status == 503:
                assert detail["code"] in ("store_busy", "render_failed"), detail
            if status == 200 and isinstance(detail, dict) and "file" in detail:
                ran.add(detail["record"]["id"])
    # D13c-3: each record that a render answered 200 for holds one file row,
    # the row that its field names. No other render left a row.
    rows = _admin(world, "SELECT record_id::text, id::text FROM studio_record_files "
                         "WHERE package_id = CAST(:p AS uuid)", p=world.pid)
    assert sorted(r[0] for r in rows) == sorted(ran)
    for rid, fid in rows:
        assert _data(world, rid)["pdf"] == {"id": fid}


# ── e. Round 2 (P0): a viewer reads no value of the PDF that it may not see ─
#
# Org A: Owen owns the app ``hr``. Ana is in the group ``ops``, and the app is
# installed for ``ops``. The object ``employee`` has two roles: ``hr`` reads
# all, and ``employee`` reads the records where ``employee = $me`` and may not
# see ``name`` (the title field) or ``bank_account``. Its relation ``dept``
# points at an object that only ``hr`` reads. C8b is not built, so the serve
# route reads a viewer with no role. The fixture ``as_employee`` gives each
# viewer of the route the role ``employee`` through one patch of
# ``files.Viewer``, as ``test_studio_record_files_r8.py`` does, so the real
# row rule and the real hide run in the real SQL.

ANA = f"ana.{TAG}@d13c.test"
OPS = f"group:ops{TAG}"
PUBLISHER = ("feature:studio", "studio:publish")
MARKS = ("MARKNAME", "MARKBANK", "MARKDEPT")


def _hr(mid: str, *, hide_salary: bool = False, extra: bool = False) -> dict[str, Any]:
    hide = ["name", "bank_account", *(["salary"] if hide_salary else [])]
    fields = [{"key": "name", "type": "text"}, {"key": "employee", "type": "person", "hot": True},
              {"key": "bank_account", "type": "text"}, {"key": "salary", "type": "text"},
              {"key": "dept", "type": "relation", "to": "dept"},
              {"key": "payslip", "type": "file"}]
    if extra:
        fields.append({"key": "newer", "type": "text"})
    return {
        "studio": 1, "id": mid, "name": "HR", "purpose": "Pay the team.",
        "roles": ["hr", "employee"],
        "objects": [
            {"name": "employee", "label": "Employee", "fields": fields, "access": [
                {"role": "hr", "read": "all", "write": "all"},
                {"role": "employee", "read": {"where": "employee = $me"}, "hide": hide}]},
            {"name": "dept", "fields": [{"key": "title", "type": "text"}],
             "access": [{"role": "hr", "read": "all"}]},
        ],
        "actions": [{"id": "slip", "uses": "object:employee.render"},
                    {"id": "peek", "uses": "object:employee.get"},
                    {"id": "dept_get", "uses": "object:dept.get"}],
    }


async def _install(org: str, pid: str) -> tuple[int, Any]:
    from tests.unit._install_consent import with_consent

    payload = await with_consent(org, OWEN, pid, {"scope": OPS})
    response = Response()
    token = bind_tenant(org)
    try:
        await packages.install_package(pid, request=_Request(payload), response=response,
                                       user=UserContext(email=OWEN, role=UserRole.EMPLOYEE,
                                                        access=build_access(list(PUBLISHER)),
                                                        organization_id=org))
        return 200, None
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _hr_record(org: str, pid: str, name: str, data: dict[str, Any]) -> str:
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, OWEN, obj.id, data, package_id=pid,
                                                viewer=Viewer(OWEN))
        return str(rec.id)


async def _render_hr(org: str, pid: str, rid: str) -> tuple[int, Any]:
    where = f"/studio/apps/{pid}/actions/slip"
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, OWEN, "POST", where)}
    request = _Request({"id": rid, "field": "payslip"}, headers=headers, path=where)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, "slip", request=request,
                                               user=_user(org, OWEN))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _get_hr(org: str, email: str, pid: str, rid: str, fid: str) -> tuple[int, Any]:
    token = bind_tenant(org)
    try:
        return 200, await files.get_record_file(pid, "employee", rid, fid,
                                                user=_user(org, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _pdf_text(body: bytes) -> str:
    import pymupdf

    with pymupdf.open(stream=body, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


@pytest.fixture
def hr(world, monkeypatch):
    """The app ``hr`` of Owen, installed for ``ops`` (Ana), with one employee
    record of Ana and one dept record."""
    p = world.p
    monkeypatch.setattr(get_settings(), "package_host_orgs", world.a)
    with p.admin_engine.begin() as c:
        ana = str(c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
            {"e": ANA, "org": world.a}).scalar_one())
        owen = str(c.execute(text("SELECT id FROM app_user WHERE email = :e"),
                             {"e": OWEN}).scalar_one())
        gid = str(c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (:org, :s, :s) RETURNING id"),
            {"org": world.a, "s": OPS.removeprefix("group:")}).scalar_one())
        for uid in (ana, owen):
            c.execute(text("INSERT INTO org_group_member (group_id, user_id, organization_id) "
                           "VALUES (:g, :u, :org)"), {"g": gid, "u": uid, "org": world.a})
    h = SimpleNamespace(mid=f"d13c{TAG}-hr")

    async def setup() -> None:
        status, got = await _route("create_package", world.a, OWEN, payload=_hr(h.mid))
        assert status == 200, got
        h.pid = str(got["package"]["id"])
        assert (await _route("publish", world.a, OWEN, h.pid, payload={}))[0] == 200
        status, got = await _install(world.a, h.pid)
        assert status == 200, got
        h.dept = await _hr_record(world.a, h.pid, "dept", {"title": "MARKDEPT"})
        h.rid = await _hr_record(world.a, h.pid, "employee", {
            "name": "MARKNAME", "employee": ANA, "bank_account": "MARKBANK",
            "salary": "MARKSALARY", "dept": {"id": h.dept}})

    _run(world, setup)
    yield h
    invoke._READS_IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM package_install WHERE app_id IN "
                       "(SELECT id FROM apps WHERE slug LIKE :t)"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug = :s"),
                  {"s": OPS.removeprefix("group:")})


@pytest.fixture
def as_employee(monkeypatch):
    """C8b gives a viewer its roles. Until then, each viewer of the serve
    route gets the role ``employee``, so the real row rule and hide run."""
    monkeypatch.setattr(files._viewer, "row_viewer",
                        lambda email, *_: Viewer(email, roles=frozenset({"employee"})))


def _leaks(text_or_name: str) -> list[str]:
    return [m for m in MARKS if m in text_or_name]


def test_r8_an_employee_viewer_reads_no_hidden_value_of_the_pdf(world, hr, as_employee) -> None:
    """The reviewer's P0. Owen renders Ana's record. Ana opens the PDF as an
    employee: the bytes hold no ``name``, no ``bank_account`` and no title of
    the dept that she may not read, also in the title and the file name.
    Before round 2 this test is red: the PDF held all three."""
    async def go() -> Any:
        status, got = await _render_hr(world.a, hr.pid, hr.rid)
        assert status == 200, got
        served = await _get_hr(world.a, ANA, hr.pid, hr.rid, got["file"]["id"])
        return got, served

    got, (status, served) = _run(world, go)
    assert status == 200, served
    text_of = _pdf_text(served.body)
    assert _leaks(text_of) == [], text_of
    assert _leaks(got["file"]["name"]) == [] and _leaks(
        served.headers["content-disposition"]) == []
    # What every reader may see stays: the salary and the dept id.
    assert "MARKSALARY" in text_of and hr.dept in text_of
    assert hr.rid in text_of and got["file"]["name"] == f"Employee — {hr.rid}.pdf"


def test_r8_a_later_publish_that_adds_a_hide_closes_an_older_file(world, hr, as_employee) -> None:
    """A PDF printed ``salary``. A later publish hides ``salary`` from the
    employee, and the install moves to that version. The older file is 404 for
    Ana, and a new render leaves ``salary`` out and serves."""
    async def go() -> Any:
        _s, old = await _render_hr(world.a, hr.pid, hr.rid)
        before = await _get_hr(world.a, ANA, hr.pid, hr.rid, old["file"]["id"])
        assert (await _route("save_draft", world.a, OWEN, hr.pid,
                             payload=_hr(hr.mid, hide_salary=True)))[0] == 200
        assert (await _route("publish", world.a, OWEN, hr.pid, payload={}))[0] == 200
        moved = await _install(world.a, hr.pid)
        after = await _get_hr(world.a, ANA, hr.pid, hr.rid, old["file"]["id"])
        # The owner still reads the file that the field holds.
        owner_old = await _get_hr(world.a, OWEN, hr.pid, hr.rid, old["file"]["id"])
        _s, new = await _render_hr(world.a, hr.pid, hr.rid)
        fresh = await _get_hr(world.a, ANA, hr.pid, hr.rid, new["file"]["id"])
        return before, moved, after, fresh, owner_old

    before, moved, after, fresh, owner_old = _run(world, go)
    assert before[0] == 200 and "MARKSALARY" in _pdf_text(before[1].body)
    assert moved[0] == 200, moved
    assert after[0] == 404
    assert fresh[0] == 200 and "MARKSALARY" not in _pdf_text(fresh[1].body)
    assert owner_old[0] == 200  # the owner reads each file


def test_r8_a_viewer_of_an_older_version_reads_no_file(world, hr, as_employee) -> None:
    """A publish adds the field ``newer``, and the group install stays at the
    older version. Each file is 404 for Ana until the install moves."""
    async def go() -> Any:
        assert (await _route("save_draft", world.a, OWEN, hr.pid,
                             payload=_hr(hr.mid, extra=True)))[0] == 200
        assert (await _route("publish", world.a, OWEN, hr.pid, payload={}))[0] == 200
        _s, got = await _render_hr(world.a, hr.pid, hr.rid)
        pinned = await _get_hr(world.a, ANA, hr.pid, hr.rid, got["file"]["id"])
        await _install(world.a, hr.pid)
        moved = await _get_hr(world.a, ANA, hr.pid, hr.rid, got["file"]["id"])
        return pinned, moved

    pinned, moved = _run(world, go)
    assert pinned[0] == 404
    assert moved[0] == 200


def test_r8_the_row_rule_of_the_record_binds_the_serve_route(world, hr, as_employee) -> None:
    """A record of another employee: Ana reads no file of it."""
    async def go() -> Any:
        other = await _hr_record(world.a, hr.pid, "employee", {
            "name": "Ben", "employee": f"ben.{TAG}@d13c.test"})
        _s, got = await _render_hr(world.a, hr.pid, other)
        return await _get_hr(world.a, ANA, hr.pid, other, got["file"]["id"])

    assert _run(world, go)[0] == 404


def test_r8_reader_hidden_keys_is_the_union_of_each_role(world, hr) -> None:
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "employee", package_id=hr.pid)
            return await objects_store.reader_hidden_keys(
                db, package_id=hr.pid, object_id=obj.id)

    assert _run(world, go) == frozenset({"name", "bank_account"})


# ── D13c-3, slice 4771b. The version on the file row ───────────────────────


def _file_version(world: Any, fid: str) -> Any:
    return _admin(world, "SELECT app_version FROM studio_record_files "
                         "WHERE id = CAST(:f AS uuid)", f=fid)[0][0]


def test_r8_a_file_of_an_older_version_stays_closed_after_a_late_publish(
        world, hr, as_employee) -> None:
    """The race of a late commit. Owen renders at version N, and Ana reads the
    file. Owen publishes N+1. The superuser then moves ``created_at`` of the
    file past the publish of N+1, as a render that read N and committed late
    leaves it. Then the install moves to N+1. The file still holds N, so Ana
    gets 404 and the owner gets 200. Mutation: put the time compare
    ``found.created_at < live.published_at`` back in ``files._read``, and
    this goes red (Ana gets 200)."""
    async def first() -> Any:
        _s, old = await _render_hr(world.a, hr.pid, hr.rid)
        before = await _get_hr(world.a, ANA, hr.pid, hr.rid, old["file"]["id"])
        assert (await _route("save_draft", world.a, OWEN, hr.pid,
                             payload=_hr(hr.mid, extra=True)))[0] == 200
        assert (await _route("publish", world.a, OWEN, hr.pid, payload={}))[0] == 200
        return old, before

    old, before = _run(world, first)
    fid = old["file"]["id"]
    assert before[0] == 200, before  # rendered at the live version: an employee reads it
    assert _file_version(world, fid) == 1
    moved = _admin(world, (
        "UPDATE studio_record_files SET created_at = v.published_at + interval '1 minute' "
        "FROM apps a JOIN app_versions v ON v.app_id = a.id AND v.version = a.live_version "
        "WHERE a.id = CAST(:p AS uuid) AND studio_record_files.id = CAST(:f AS uuid) "
        "RETURNING studio_record_files.created_at > v.published_at, v.version"),
        p=hr.pid, f=fid)
    assert [tuple(r) for r in moved] == [(True, 2)]

    async def second() -> Any:
        installed = await _install(world.a, hr.pid)
        viewer = await _get_hr(world.a, ANA, hr.pid, hr.rid, fid)
        owner = await _get_hr(world.a, OWEN, hr.pid, hr.rid, fid)
        return installed, viewer, owner

    installed, viewer, owner = _run(world, second)
    assert installed[0] == 200, installed
    assert viewer[0] == 404, viewer
    assert owner[0] == 200, owner


def test_r8_a_file_with_no_version_is_closed_to_a_viewer(world, hr, as_employee) -> None:
    """A row with NULL ``app_version`` (a row of an upload, or of no known
    version) is 404 for an employee viewer at the live version, and 200 for
    the owner. No backfill opens it. Mutation: let NULL through in
    ``files._read``, and this goes red."""
    async def render() -> Any:
        _s, got = await _render_hr(world.a, hr.pid, hr.rid)
        return got, await _get_hr(world.a, ANA, hr.pid, hr.rid, got["file"]["id"])

    got, before = _run(world, render)
    fid = got["file"]["id"]
    assert before[0] == 200, before
    assert _file_version(world, fid) == 1
    _admin(world, "UPDATE studio_record_files SET app_version = NULL "
                  "WHERE id = CAST(:f AS uuid)", f=fid)

    async def read() -> Any:
        return (await _get_hr(world.a, ANA, hr.pid, hr.rid, fid),
                await _get_hr(world.a, OWEN, hr.pid, hr.rid, fid))

    viewer, owner = _run(world, read)
    assert viewer[0] == 404, viewer
    assert owner[0] == 200, owner


# ── D13c-2. The lines of the record (``ai_studio_rows/D13c-2.md``) ──────────
#
# The app ``lines`` holds ``invoice`` with the lines field ``items`` and the
# line object ``line`` (back relation ``invoice``, not hot, as C13 leaves
# it). Org A and org B each hold one install of the same shape.
#
# **R7: mutate.** Run by the builder (2026-12-02), each restored after:
#
# * Ml1. ``invoke._lines_unchanged``: return True at once. Red:
#   ``test_r8_a_line_change_between_the_sessions_gives_409`` and the hermetic
#   stamp and budget tests.
# * Ml2. ``invoke._line_target``: drop the check of ``access``. Red:
#   ``test_r8_a_line_object_with_access_is_refused`` (a PDF with no rows, 200)
#   and the hermetic ``lines_restricted`` tests.
# * Ml3. ``invoke``: read the lines with a limit of 500, not 501. Red:
#   ``test_r8_501_lines_give_413_and_no_file_row`` (a PDF of 500 rows, 200) and
#   the hermetic ``test_the_lines_read_is_the_narrowest_reader_with_the_limit_of_501``.
# * The line of org B (``test_r8_a_line_of_org_b_never_prints_for_org_a``)
#   has no mutation here: RLS and ``_IN_PACKAGE`` hold it, and neither is
#   code of this slice.


def _lines_manifest(mid: str, *, access: bool = False) -> dict[str, Any]:
    line: dict[str, Any] = {"name": "line", "fields": [
        {"key": "invoice", "type": "relation", "to": "invoice"},
        {"key": "item", "type": "text"}, {"key": "qty", "type": "number"}]}
    manifest: dict[str, Any] = {
        "studio": 1, "id": mid, "name": "Invoices", "purpose": "Bill the work.",
        "objects": [{"name": "invoice", "fields": [
            {"key": "title", "type": "text"},
            {"key": "items", "type": "relation", "to": "line", "lines": "invoice"},
            {"key": "pdf", "type": "file"}]}, line],
        "actions": [{"id": "slip", "uses": "object:invoice.render"},
                    {"id": "peek", "uses": "object:invoice.get"},
                    {"id": "rows", "uses": "object:line.list"}],
    }
    if access:
        manifest["roles"] = ["clerk"]
        line["access"] = [{"role": "clerk", "read": "all", "write": "all"}]
    return manifest


async def _lines_package(org: str, member: str, mid: str, *, access: bool = False) -> str:
    status, got = await _route("create_package", org, member,
                               payload=_lines_manifest(mid, access=access))
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await _route("publish", org, member, pid, payload={})
    assert status == 200, got
    return pid


async def _parent_with_lines(org: str, member: str, pid: str, title: str,
                             items: list[str]) -> str:
    """One invoice and its lines, the lines in saves of at most 50 writes."""
    async with tenant_session(org) as db:
        inv = await objects_store.get_object_by_name(db, "invoice", package_id=pid)
        line = await objects_store.get_object_by_name(db, "line", package_id=pid)
        assert inv is not None and line is not None
        rec = await objects_store.create_record(db, member, inv.id, {"title": title},
                                                package_id=pid, viewer=Viewer(member))
        rid = str(rec.id)
    for at in range(0, len(items), 50):
        async with tenant_session(org) as db:
            writes = [objects_store.Write("create", line.id, data={
                "invoice": {"id": rid}, "item": item, "qty": n + at})
                for n, item in enumerate(items[at:at + 50])]
            await objects_store.apply_writes(db, member, package_id=pid, writes=writes,
                                             viewer=Viewer(member))
    return rid


def _pdf_of(world: Any, rid: str) -> str:
    (row,) = _files(world, rid)
    return _pdf_text(bytes(row[5]))


def test_r8_a_render_prints_the_lines_of_its_parent_only(world) -> None:
    async def go() -> Any:
        pid = await _lines_package(world.a, OWEN, f"d13c{TAG}-lines")
        one = await _parent_with_lines(world.a, OWEN, pid, "INV 1",
                                       ["LINEA1", "LINEA2", "LINEA3"])
        two = await _parent_with_lines(world.a, OWEN, pid, "INV 2", ["LINEB1", "LINEB2"])
        return pid, one, two, await _render(world.a, OWEN, pid, one)

    pid, one, _two, (status, got) = _run(world, go)
    assert status == 200, got
    text_of = _pdf_of(world, one)
    for item in ("LINEA1", "LINEA2", "LINEA3", "item", "qty"):
        assert item in text_of, item
    assert "LINEB1" not in text_of and "LINEB2" not in text_of
    detail = _audits(world, pid)[-1]
    assert (detail["line_rows"], detail["line_columns"]) == (3, 2)
    assert "LINEA1" not in json.dumps(detail)


def test_r8_a_line_of_org_b_never_prints_for_org_a(world) -> None:
    """The superuser puts a line in org B whose back relation names a parent
    of org A. RLS and the bound org keep it out of the PDF of org A."""
    async def go() -> Any:
        pid = await _lines_package(world.a, OWEN, f"d13c{TAG}-lines-a")
        pid_b = await _lines_package(world.b, ZED, f"d13c{TAG}-lines-b")
        one = await _parent_with_lines(world.a, OWEN, pid, "INV 1", ["LINEA1"])
        return pid, pid_b, one

    pid, pid_b, one = _run(world, go)
    (line_b,) = _admin(world, "SELECT id::text FROM studio_objects WHERE package_id = "
                              "CAST(:p AS uuid) AND name = 'line'", p=pid_b)[0]
    _admin(world, "INSERT INTO studio_records (organization_id, object_id, data, created_by, "
                  "updated_by) VALUES (CAST(:org AS uuid), CAST(:o AS uuid), CAST(:d AS jsonb), "
                  "'zed', 'zed')", org=world.b, o=line_b,
           d=json.dumps({"invoice": {"id": one}, "item": "LEAKB", "qty": 9}))
    status, got = _run(world, lambda: _render(world.a, OWEN, pid, one))
    assert status == 200, got
    text_of = _pdf_of(world, one)
    assert "LINEA1" in text_of and "LEAKB" not in text_of
    assert _audits(world, pid)[-1]["line_rows"] == 1


def test_r8_501_lines_give_413_and_no_file_row(world) -> None:
    """500 lines render. One more line gives 413 ``render_too_large`` in
    session A: no child process starts and no file row is added."""
    async def go() -> Any:
        pid = await _lines_package(world.a, OWEN, f"d13c{TAG}-lines-500")
        rid = await _parent_with_lines(world.a, OWEN, pid, "INV 500",
                                       [f"L{n:03d}" for n in range(500)])
        first = await _render(world.a, OWEN, pid, rid)
        await _parent_more(world.a, pid, rid)
        world.rendered = asyncio.Event()
        second = await _render(world.a, OWEN, pid, rid)
        return pid, rid, first, second

    pid, rid, (s1, g1), (s2, d2) = _run(world, go)
    assert s1 == 200, g1
    assert _audits(world, pid)[-2]["line_rows"] == 500
    assert (s2, d2["code"]) == (413, "render_too_large"), d2
    assert d2["message"] == record_document.TOO_MANY_LINES_TEXT
    assert not world.rendered.is_set()
    assert [r[0] for r in _files(world, rid)] == [g1["file"]["id"]]


async def _parent_more(org: str, pid: str, rid: str) -> None:
    async with tenant_session(org) as db:
        line = await objects_store.get_object_by_name(db, "line", package_id=pid)
        await objects_store.apply_writes(db, OWEN, package_id=pid, writes=[objects_store.Write(
            "create", line.id, data={"invoice": {"id": rid}, "item": "L500", "qty": 500})],
            viewer=Viewer(OWEN))


def test_r8_a_line_change_between_the_sessions_gives_409(world) -> None:
    """Another writer changes one line while the PDF is made. Session B reads
    the lines again under the locks and finds another stamp: 409
    ``record_changed``, and no file row. The parent did not change."""
    async def setup() -> Any:
        pid = await _lines_package(world.a, OWEN, f"d13c{TAG}-lines-409")
        rid = await _parent_with_lines(world.a, OWEN, pid, "INV 9", ["LINEC1", "LINEC2"])
        return pid, rid

    pid, rid = _run(world, setup)

    def between() -> None:
        _admin(world, "UPDATE studio_records SET data = data || '{\"item\": \"EDITED\"}', "
                      "updated_at = now() WHERE data -> 'invoice' ->> 'id' = :r "
                      "AND data ->> 'item' = 'LINEC2'", r=rid)

    world.between = between
    status, detail = _run(world, lambda: _render(world.a, OWEN, pid, rid))
    assert (status, detail["code"]) == (409, "record_changed"), detail
    assert _files(world, rid) == [] and "pdf" not in _data(world, rid)
    last = _audits(world, pid)[-1]
    assert last["outcome"] == "refused" and last["reason"] == "record_changed"


def test_r8_a_line_object_with_access_is_refused(world) -> None:
    """Owner choice Q1, default A: 422 ``lines_restricted``, no child process
    and no file row."""
    async def go() -> Any:
        pid = await _lines_package(world.a, OWEN, f"d13c{TAG}-lines-acc", access=True)
        rid = await _parent_with_lines(world.a, OWEN, pid, "INV 3", ["LINED1"])
        world.rendered = asyncio.Event()
        return pid, rid, await _render(world.a, OWEN, pid, rid)

    pid, rid, (status, detail) = _run(world, go)
    assert (status, detail["code"]) == (422, "lines_restricted"), detail
    assert detail["message"] == record_document.LINES_RESTRICTED_TEXT.format(name="line")
    assert not world.rendered.is_set() and _files(world, rid) == []
    assert _audits(world, pid)[-1]["reason"] == "lines_restricted"
