"""WS-STU D13b-2 — the store checks each file id that a write sets, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §14, row ``ai_studio_rows/D13b-2.md``.
Code: ``objects_store._apply_write`` (``_claim_files`` and ``_check_files``)
over ``files_store.held_files`` and ``files_store.claim_staged``. The hermetic twin is
``tests/unit/test_studio_file_field_check.py``.

The store and the door run on a phase-4 promoted scratch database, as the app
role with NOBYPASSRLS, so FORCE RLS binds each statement. Org A has Owen, who
owns two packages of one shape. Org B has Zed, who owns a third. Each package
has the object ``invoice`` (``title``, the file fields ``pdf`` and ``other``,
and the ``many`` file field ``photos``) and the object ``ticket`` (``att``).

**Acceptance.**

a. An update that names a file of the same org, package, object, record and
   field saves. So does a ``many`` list of such files.
b. Each of these is refused with one sentence, as a ``FieldError`` on the key,
   and the batch writes nothing: a file of org B, of another record, of
   another field, of another package, of another object, an id that names no
   row, a held or unknown id on a create, and one bad id in a ``many`` list.
   STU-FILE slice 3 (task 5771) replaces the refusal of each id on a create
   with the claim of a staged upload, and gives each refusal the one sentence
   of the claim. ``test_studio_file_upload_r8.py`` runs the claim.
c. An update that does not name the file key passes over an old id that names
   no row. An update that sends the old id again passes too.
d. ``held_files`` binds each of the five columns on its own.
e. The door answers 422 ``field_invalid`` and writes nothing.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_file_field_check_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**R7: mutate.** Run by the builder (2026-11-30), each restored after the run:

* M1. ``_apply_write``: remove the ``_check_files`` call. Red: the ten update
  refusal cases here (the door case too), and the hermetic
  ``test_apply_write_calls_the_check_on_the_update_path``.
* M2. ``_apply_write``: remove the ``_claim_files`` call of the create path
  (STU-FILE slice 3). Red:
  ``test_r8_a_create_that_names_a_held_or_unknown_file_id_is_refused`` and the
  hermetic ``test_apply_write_claims_on_the_create_path_after_the_insert``.
* M3. ``files_store._HELD_SQL``: drop the pair test of the field key. Red:
  ``test_r8_held_files_binds_each_column`` and the hermetic
  ``test_the_sql_lives_in_files_store_and_binds_each_column``.
  ``test_r8_a_file_of_another_field_is_refused`` stays green, because
  ``_check_files`` also compares the pair that the read answers.
* M4. ``files_store._HELD_SQL``: drop ``AND package_id = ...``. Red:
  ``test_r8_held_files_binds_each_column`` and the same hermetic test.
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
from acb_common.studio_fields import FieldError
from fastapi import HTTPException, Response
from gateway.routes.studio import invoke, packages
from gateway.studio import files_store, objects_store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@d13b2.test"
ZED = f"zed.{TAG}@d13b2.test"
_EMAIL_LIKE = f"%.{TAG}@d13b2.test"
_SLUG_LIKE = f"d13b2{TAG}-%"
STUDIO = ("feature:studio",)
PDF = b"%PDF-1.4\n\x00\xff binary\n%%EOF"
DIRECT_KEY = "r8-direct-key-" + "k" * 30
#: STU-FILE Q3: the one sentence of each refused file id, on a create and on
#: an update. It replaces the two sentences of D13b-2.
NOT_HELD = "Field `{key}` takes a file that you uploaded to this field. Upload it again."


def _manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Documents", "purpose": "Hold the files of a record.",
        "objects": [
            {"name": "invoice", "fields": [
                {"key": "title", "type": "text"}, {"key": "pdf", "type": "file"},
                {"key": "other", "type": "file"},
                {"key": "photos", "type": "file", "many": True}]},
            {"name": "ticket", "fields": [{"key": "att", "type": "file"}]},
        ],
        "actions": [{"id": "show", "uses": "object:invoice.get"},
                    {"id": "change", "uses": "object:invoice.update"}],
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
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    token = bind_tenant(org)
    try:
        got = await handler(**kwargs)
        return response.status_code or 200, got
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


async def _oid(org: str, pid: str, name: str) -> str:
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        return str(obj.id)


async def _record(org: str, member: str, pid: str, name: str,
                  data: dict[str, Any]) -> str:
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, member, obj.id, data, package_id=pid,
                                                viewer=Viewer(member))
        assert rec is not None
        return str(rec.id)


async def _file(org: str, member: str, pid: str, oid: str, rid: str, key: str) -> str:
    """One row of ``studio_record_files``, put by the one writer of the table."""
    async with tenant_session(org) as db:
        return await files_store.put_file(
            db, member, package_id=pid, object_id=oid, record_id=rid, field_key=key,
            name=f"{key}.pdf", mime="application/pdf", content=PDF, app_version=None)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    with p.admin_engine.begin() as c:
        for email, org in ((OWEN, p.org_a), (ZED, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": email, "org": org})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b)

    async def setup() -> None:
        w.pid = await _package(w.a, OWEN, f"d13b2{TAG}-one")
        w.pid2 = await _package(w.a, OWEN, f"d13b2{TAG}-two")
        w.pid_b = await _package(w.b, ZED, f"d13b2{TAG}-zed")
        w.inv = await _oid(w.a, w.pid, "invoice")
        w.tic = await _oid(w.a, w.pid, "ticket")
        w.inv2 = await _oid(w.a, w.pid2, "invoice")
        w.inv_b = await _oid(w.b, w.pid_b, "invoice")
        # Record one holds three files in `pdf`, one in `other`, two in `photos`.
        w.r1 = await _record(w.a, OWEN, w.pid, "invoice", {"title": "One"})
        w.f1 = await _file(w.a, OWEN, w.pid, w.inv, w.r1, "pdf")
        w.f1b = await _file(w.a, OWEN, w.pid, w.inv, w.r1, "pdf")
        w.fo = await _file(w.a, OWEN, w.pid, w.inv, w.r1, "other")
        w.p1 = await _file(w.a, OWEN, w.pid, w.inv, w.r1, "photos")
        w.p2 = await _file(w.a, OWEN, w.pid, w.inv, w.r1, "photos")
        # The files of each other place.
        w.r2 = await _record(w.a, OWEN, w.pid, "invoice", {"title": "Two"})
        w.f2 = await _file(w.a, OWEN, w.pid, w.inv, w.r2, "pdf")
        w.t1 = await _record(w.a, OWEN, w.pid, "ticket", {})
        w.ft = await _file(w.a, OWEN, w.pid, w.tic, w.t1, "att")
        w.q1 = await _record(w.a, OWEN, w.pid2, "invoice", {"title": "Other app"})
        w.fq = await _file(w.a, OWEN, w.pid2, w.inv2, w.q1, "pdf")
        w.z1 = await _record(w.b, ZED, w.pid_b, "invoice", {"title": "Org B"})
        w.fz = await _file(w.b, ZED, w.pid_b, w.inv_b, w.z1, "pdf")

    _run(w, setup)
    yield w
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("studio_record_files", "package_id"), ("app_audit", "app_id"),
                           ("studio_objects", "package_id"), ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def _data(world: Any, rid: str) -> dict[str, Any]:
    return _admin(world, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)",
                  r=rid)[0][0]


def _update(world: Any, rid: str, changes: dict[str, Any]) -> Any:
    """Update record *rid* of ``invoice`` as Owen. Answers the record, or the
    error that the store raised."""
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            try:
                return await objects_store.update_record(
                    db, OWEN, world.inv, rid, changes, package_id=world.pid,
                    viewer=Viewer(OWEN))
            except FieldError as exc:
                return exc
    return _run(world, go)


def _refused(got: Any, key: str) -> None:
    assert isinstance(got, FieldError), got
    assert (got.field, got.message) == (key, NOT_HELD.format(key=key))


# ── a. The files of the record save ────────────────────────────────────────


def test_r8_an_update_that_names_a_file_of_the_record_and_field_saves(world) -> None:
    got = _update(world, world.r1, {"pdf": {"id": world.f1b}})
    assert not isinstance(got, Exception), got
    assert _data(world, world.r1)["pdf"] == {"id": world.f1b}
    # An upper-case id is the same id, as `validate_record` keeps it.
    got = _update(world, world.r1, {"pdf": {"id": world.f1.upper()}})
    assert not isinstance(got, Exception), got
    assert _data(world, world.r1)["pdf"] == {"id": world.f1}


def test_r8_a_many_list_of_files_of_the_record_saves(world) -> None:
    got = _update(world, world.r1, {"photos": [{"id": world.p1}, {"id": world.p2}]})
    assert not isinstance(got, Exception), got
    assert _data(world, world.r1)["photos"] == [{"id": world.p1}, {"id": world.p2}]


# ── b. Each other id is refused, and the write changes nothing ─────────────


@pytest.mark.parametrize("which", ["fz", "f2", "fq", "ft", "none"])
def test_r8_a_file_of_another_place_is_refused(world, which: str) -> None:
    """``fz`` is a file of org B, ``f2`` of another record, ``fq`` of another
    package, ``ft`` of another object, and ``none`` names no row."""
    fid = str(uuid.uuid4()) if which == "none" else getattr(world, which)
    before = _data(world, world.r1)
    _refused(_update(world, world.r1, {"title": "Changed", "pdf": {"id": fid}}), "pdf")
    assert _data(world, world.r1) == before


def test_r8_a_file_of_another_field_is_refused(world) -> None:
    before = _data(world, world.r1)
    _refused(_update(world, world.r1, {"pdf": {"id": world.fo}}), "pdf")
    _refused(_update(world, world.r1, {"photos": [{"id": world.f1}]}), "photos")
    assert _data(world, world.r1) == before


def test_r8_one_bad_id_in_a_many_list_is_refused(world) -> None:
    before = _data(world, world.r1)
    for bad in (world.f2, str(uuid.uuid4())):
        _refused(_update(world, world.r1, {"photos": [{"id": world.p1}, {"id": bad}]}),
                 "photos")
    assert _data(world, world.r1) == before


def test_r8_a_create_that_names_a_held_or_unknown_file_id_is_refused(world) -> None:
    """STU-FILE Q3 replaces the refusal of D13b-2 with the claim. A create may
    name a staged upload of the member (``test_studio_file_upload_r8.py``).
    A file that a record holds, or an id that names no row, is refused with
    the one sentence, and the create writes no record."""
    count = int(_admin(world, "SELECT count(*) FROM studio_records WHERE object_id = "
                              "CAST(:o AS uuid)", o=world.inv)[0][0])

    async def go() -> list[Any]:
        out = []
        for data in ({"title": "New", "pdf": {"id": world.f1}},
                     {"title": "New", "photos": [{"id": world.p1}]},
                     {"title": "New", "other": {"id": str(uuid.uuid4())}}):
            async with tenant_session(world.a) as db:
                try:
                    out.append(await objects_store.create_record(
                        db, OWEN, world.inv, data, package_id=world.pid,
                        viewer=Viewer(OWEN)))
                except FieldError as exc:
                    out.append(exc)
        return out

    got = _run(world, go)
    assert [(g.field, g.message) for g in got] == [
        (k, NOT_HELD.format(key=k)) for k in ("pdf", "photos", "other")]
    assert int(_admin(world, "SELECT count(*) FROM studio_records WHERE object_id = "
                             "CAST(:o AS uuid)", o=world.inv)[0][0]) == count


def test_r8_a_refused_id_rolls_back_the_whole_batch(world) -> None:
    """Write 0 changes the title of record two, write 1 names a bad file. The
    batch writes nothing, and the error names write 1 and the key."""
    before = (_data(world, world.r1), _data(world, world.r2))

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            with pytest.raises(objects_store.BatchError) as err:
                await objects_store.apply_writes(db, OWEN, package_id=world.pid, writes=[
                    objects_store.Write(op="update", object_id=world.inv, record_id=world.r2,
                                        data={"title": "Lost"}),
                    objects_store.Write(op="update", object_id=world.inv, record_id=world.r1,
                                        data={"pdf": {"id": world.f2}}),
                ], viewer=Viewer(OWEN))
            # The SAVEPOINT rolled back, so the session still runs a statement.
            await db.execute(text("SELECT 1"))
            return err.value

    err = _run(world, go)
    assert err.index == 1 and isinstance(err.cause, FieldError)
    assert err.cause.field == "pdf"
    assert (_data(world, world.r1), _data(world, world.r2)) == before


# ── c. A value that the write does not name stays ──────────────────────────


def test_r8_an_update_that_does_not_name_the_key_passes_over_an_old_id(world) -> None:
    """An id from before D13b-2 names no row. An update of another key saves,
    and so does an update that sends the old id again (the Form block sends
    each field on an edit). A new bad id beside it is still refused."""
    old = str(uuid.uuid4())
    _admin(world, "UPDATE studio_records SET data = data || CAST(:d AS jsonb) "
                  "WHERE id = CAST(:r AS uuid)",
           d=json.dumps({"pdf": {"id": old}, "photos": [{"id": old}]}), r=world.r1)
    got = _update(world, world.r1, {"title": "Edited"})
    assert not isinstance(got, Exception), got
    got = _update(world, world.r1, {"title": "Again", "pdf": {"id": old},
                                    "photos": [{"id": old}, {"id": world.p1}]})
    assert not isinstance(got, Exception), got
    data = _data(world, world.r1)
    assert (data["title"], data["pdf"]) == ("Again", {"id": old})
    assert data["photos"] == [{"id": old}, {"id": world.p1}]
    _refused(_update(world, world.r1, {"photos": [{"id": old}, {"id": world.f2}]}), "photos")


# ── d. The read binds each column ──────────────────────────────────────────


def test_r8_held_files_binds_each_column(world) -> None:
    async def held(org: str, **kw: Any) -> set[tuple[str, str]]:
        args = {"package_id": world.pid, "object_id": world.inv, "record_id": world.r1,
                "wanted": [("pdf", world.f1)], **kw}
        async with tenant_session(org) as db:
            return await files_store.held_files(db, **args)

    async def go() -> dict[str, set[tuple[str, str]]]:
        return {
            "own": await held(world.a),
            "pair": await held(world.a, wanted=[("pdf", world.f1), ("pdf", world.fo),
                                                ("other", world.fo), ("other", world.f1)]),
            "org_b": await held(world.b),
            "package": await held(world.a, package_id=world.pid2),
            "object": await held(world.a, object_id=world.tic),
            "record": await held(world.a, record_id=world.r2),
            "field": await held(world.a, wanted=[("other", world.f1)]),
            "none": await held(world.a, wanted=[]),
        }

    got = _run(world, go)
    assert got["own"] == {("pdf", world.f1)}
    assert got["pair"] == {("pdf", world.f1), ("other", world.fo)}
    assert all(got[k] == set() for k in ("org_b", "package", "object", "record", "field",
                                         "none")), got


# ── e. The door ────────────────────────────────────────────────────────────


def test_r8_the_door_answers_field_invalid_and_writes_nothing(world) -> None:
    before = _data(world, world.r1)
    where = f"/studio/apps/{world.pid}/actions/change"

    async def call(fid: str) -> tuple[int, Any]:
        headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, OWEN, "POST", where)}
        request = _Request({"id": world.r1, "data": {"title": "Door", "pdf": {"id": fid}}},
                           headers=headers, path=where)
        token = bind_tenant(world.a)
        try:
            return 200, await invoke.invoke_action(world.pid, "change", request=request,
                                                   user=_user(world.a, OWEN))
        except HTTPException as exc:
            return exc.status_code, exc.detail
        finally:
            release_tenant(token)

    async def go() -> list[tuple[int, Any]]:
        invoke._IN_FLIGHT.clear()
        return [await call(world.fz), await call(world.f1b)]

    (status, detail), (ok, _) = _run(world, go)
    invoke._IN_FLIGHT.clear()
    assert (status, detail["code"]) == (422, "field_invalid"), detail
    assert detail["fieldErrors"][0]["field"] == "pdf"
    assert world.fz not in json.dumps(detail)
    assert ok == 200
    after = _data(world, world.r1)
    assert after["pdf"] == {"id": world.f1b} and after["title"] == "Door"
    assert before["title"] == "One"
