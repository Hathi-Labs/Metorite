"""WS-STU STU-FILE — a member upload in a Studio file field, on a real database (R8).

Row: ``project-docs/specs/ai_studio_rows/STU-FILE.md``. Code:
``gateway/studio/files_store.py`` (slice 1), ``gateway/studio/objects_store.py``
(``_apply_write``, the claim and the release, slice 3) and
``gateway/routes/studio/files.py`` (the upload route, slice 2, and the serve
route, slice 4), over the migrations that add the upload columns and the rate index (673 and 674 at
build), found by CONTENT, never by number (R1). The hermetic twins are
``tests/unit/test_studio_record_files.py`` and
``tests/unit/test_studio_file_field_check.py``.

Each case runs on a phase-4 promoted scratch database, as the app role with
NOBYPASSRLS, so FORCE RLS binds each statement. Org A has Owen (the owner of
the packages), Ana and Ben. Org B has Zed. In the cases of slices 1, 3 and 4,
a staged row comes from ``files_store.stage_file`` directly, with a key in the
shape of the store and no put. The cases of slices 2 and 4 run on a fake of the
seam (``object_store.put_bytes`` and ``iter_chunks``), because no CI job runs a
real S3 server (row: "Which fence runs where").

**Slice 1 (task 5769).**

a. The upload migration runs twice with no change. The INSERT of a render from
   before it, with no new column, still works as the app role.
b. The CHECKs refuse a row with two homes or none, a key of another org or
   slug, a staged or released render row (also with a NULL source), a render
   with a key, an upload with bytes, a bad digest and a bad source.
c. Org B cannot read, claim, release, describe, count or sweep a row of org A.
d. The sweep SQL deletes only old rows, and a claim that holds its row lock,
   or that committed, keeps the row.
e. The plan of ``files_store.UPLOAD_RATE_SQL`` uses ``studio_upload_rate_idx``
   as the app role, for a custom plan and for a generic plan. The rate
   migration runs twice.

**Slice 3 (task 5771).**

f. An update claims a staged upload of the same member, object and field.
   A create claims one in the same write.
g. A staged upload of another member, field, object, package or org is
   refused with the one sentence, and it stays staged. A second claim of one
   row is refused. A refused write keeps the row staged. A preview write
   claims nothing.
h. A replace and a clear release the old upload, and keep a render row. A
   write that names a released id is refused.
i. A ``many`` file field refuses a 21st file. An append-only object claims on
   a create, and refuses each update.
j. The audit row of the door holds the counts of the claim and the release.
   A card that the uploader asks and spends claims the upload. A card that
   another member spends on that upload is refused, and the row stays staged.

**Slice 4 (task 5772).**

k. An upload row streams to the owner with ``attachment``, ``Content-Security-
   Policy: sandbox`` and its length. A staged row and a released row give
   404, also to the owner. An upload row stays open to a viewer after a
   publish that keeps the field visible, and closes after a publish that
   hides it. A render row with no source and no version stays closed to a
   viewer. A missing object is the one 404. The real seam, off as it ships,
   gives 503 ``files_off`` only after the door passed.

**Slice 2 (task 5770).**

l. The upload route, with the real door and the real locks. A staged row and
   its audit row commit together, and a write then claims the row. A refusal
   commits its audit row and writes no file row. A viewer and a member of
   another org upload nothing. Two uploads past the org total give one
   refusal. The 31st upload in a minute is refused, also after a loop of
   claims, replaces and sweeps. An upload and a package delete never deadlock.

**SHARE-1f (task 6600).**

m. With ``STUDIO_APP_ROLES_ORGS`` on, a member whose role writes the object
   uploads, attaches and opens a file. A reader, a hidden key, and a field of a
   newer version are refused. Nobody opens or attaches the file of another member.
   Such a member has a byte limit over all apps of the org, also in a race.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_file_upload_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, direct_proof
from acb_auth import app_requests as request_store
from acb_common import get_settings, object_store
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_fields import FieldError
from fastapi import HTTPException, Response
from fastapi.responses import JSONResponse
from gateway import app_requests, signature_image
from gateway.routes.studio import files, invoke, packages
from gateway.studio import files_store, objects_store, packages_store
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from tests.unit._tenant_ladder import _exec_file, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
#: The two migrations of slice 1, found by content (R1).
_UPLOAD_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS object_key"
    in p.read_text(encoding="utf-8"))
_RATE_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "CREATE INDEX CONCURRENTLY IF NOT EXISTS studio_upload_rate_idx"
    in p.read_text(encoding="utf-8"))

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@stufile.test"
#: Mixed case in ``app_user`` and in the session, so each bind folds it.
ANA = f"Ana.{TAG}@stufile.test"
ANA_LOW = ANA.lower()
BEN = f"ben.{TAG}@stufile.test"
ZED = f"zed.{TAG}@stufile.test"
OPS = f"group:ops{TAG}"
_EMAIL_LIKE = f"%.{TAG}@stufile.test"
_GROUP_LIKE = f"%{TAG}"
_SLUG_LIKE = f"stufile{TAG}-%"
STUDIO = ("feature:studio",)
PUBLISHER = ("feature:studio", "studio:publish")
NOT_FOUND = "Not found"
DIRECT_KEY = "r8-direct-key-" + "f" * 30
#: STU-FILE Q3: the one sentence of each file id that a write may not set.
NOT_CLAIMED = "Field `{key}` takes a file that you uploaded to this field. Upload it again."
#: Bytes with NUL and high bytes, so a text path would break them.
PDF = b"%PDF-1.4\n\x00\xff\xfe binary \x80" + bytes(range(256)) * 20 + b"\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x01\xfe\xff" * 40


def _manifest(mid: str, *, hide_receipt: bool = False) -> dict[str, Any]:
    """Five objects. ``invoice`` holds one file field, a ``many`` file field and
    a second file field. ``log`` is append-only. ``claim`` holds its lines (C13)
    in ``claim_line``, and each line holds a file field and a ``many`` file field.
    The role ``staff`` hides ``receipt`` when *hide_receipt*."""
    access = [{"role": "staff", "read": "all", "write": "all",
               **({"hide": ["receipt"]} if hide_receipt else {})}]
    return {
        "studio": 1, "id": mid, "name": "Expenses", "purpose": "Keep the receipts.",
        "roles": ["staff"],
        "objects": [
            {"name": "invoice", "fields": [
                {"key": "title", "type": "text"}, {"key": "pdf", "type": "file"},
                {"key": "receipt", "type": "file"},
                {"key": "photos", "type": "file", "many": True}], "access": access},
            {"name": "ticket", "fields": [{"key": "att", "type": "file"}]},
            {"name": "log", "append_only": True, "fields": [
                {"key": "note", "type": "text"}, {"key": "att", "type": "file"}]},
            {"name": "claim", "fields": [
                {"key": "title", "type": "text"}, {"key": "cover", "type": "file"},
                {"key": "items", "type": "relation", "to": "claim_line", "lines": "claim"}]},
            {"name": "claim_line", "fields": [
                {"key": "claim", "type": "relation", "to": "claim", "hot": True},
                {"key": "what", "type": "text"}, {"key": "receipt", "type": "file"},
                {"key": "photos", "type": "file", "many": True}]},
        ],
        "actions": [{"id": "show", "uses": "object:invoice.get"},
                    {"id": "add", "uses": "object:invoice.create"},
                    {"id": "change", "uses": "object:invoice.update"},
                    {"id": "write_log", "uses": "object:log.create"},
                    {"id": "change_claim", "uses": "object:claim.update"},
                    {"id": "add_claim", "uses": "object:claim.create"}],
    }


def _user(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


class _Request:
    def __init__(self, payload: Any = None, headers: dict[str, str] | None = None,
                 path: str = "/", query: dict[str, str] | None = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", dict(headers or {})
        self.url = SimpleNamespace(path=path)
        self.query_params: dict[str, str] = dict(query or {})

    async def stream(self) -> Any:
        yield self._raw


async def _route(route: str, org: str, email: str, pid: str | None = None,
                 payload: Any = None, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    handler = getattr(packages, route)
    if route == "install_package":
        from tests.unit._install_consent import with_consent

        # J6b-1: the hash of the live consent, as a client that read it sends.
        payload = await with_consent(org, email, pid, payload)
    kwargs: dict[str, Any] = {"user": _user(org, email, grants)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish", "install_package",
                 "set_install_roles"):
        kwargs["request"] = _Request(payload)
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    if route == "install_package":
        kwargs["response"] = response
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


def _key(org: str) -> str:
    """A new key in the shape of the upload store, for *org*. No put runs."""
    return f"{org}/{files_store.UPLOAD_SLUG}/{uuid.uuid4().hex}"


async def _stage(org: str, member: str, pid: str, oid: str, key: str = "pdf", *,
                 content: bytes = PDF, mime: str = "application/pdf",
                 name: str = "Receipt 1.pdf", object_key: str | None = None) -> str:
    """One staged upload of *member*, written by the one writer of the table."""
    async with tenant_session(org) as db:
        return await files_store.stage_file(
            db, member, package_id=pid, object_id=oid, field_key=key, name=name, mime=mime,
            size_bytes=len(content), object_key=object_key or _key(org),
            sha256=hashlib.sha256(content).hexdigest())


async def _render(org: str, member: str, pid: str, oid: str, rid: str, key: str) -> str:
    """One render row, as ``_render_store`` writes it."""
    async with tenant_session(org) as db:
        return await files_store.put_file(
            db, member, package_id=pid, object_id=oid, record_id=rid, field_key=key,
            name=f"{key}.pdf", mime="application/pdf", content=PDF, app_version=1)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{p.org_a},{p.org_b}")
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org in ((OWEN, p.org_a), (ANA, p.org_a), (BEN, p.org_a), (ZED, p.org_b)):
            users[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
                {"e": email, "org": org}).scalar_one())
        gid = str(c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (:org, :s, :s) RETURNING id"),
            {"org": p.org_a, "s": OPS.removeprefix("group:")}).scalar_one())
        for email in (OWEN, ANA, BEN):
            c.execute(text("INSERT INTO org_group_member (group_id, user_id, organization_id) "
                           "VALUES (:g, :u, :org)"),
                      {"g": gid, "u": users[email], "org": p.org_a})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, mid=f"stufile{TAG}-one")

    async def setup() -> None:
        w.pid = await _package(w.a, OWEN, w.mid)
        w.pid2 = await _package(w.a, OWEN, f"stufile{TAG}-two")
        w.pid_b = await _package(w.b, ZED, f"stufile{TAG}-zed")
        w.inv = await _oid(w.a, w.pid, "invoice")
        w.tic = await _oid(w.a, w.pid, "ticket")
        w.log = await _oid(w.a, w.pid, "log")
        w.inv2 = await _oid(w.a, w.pid2, "invoice")
        w.inv_b = await _oid(w.b, w.pid_b, "invoice")
        w.r1 = await _record(w.a, OWEN, w.pid, "invoice", {"title": "One"})
        w.r2 = await _record(w.a, OWEN, w.pid, "invoice", {"title": "Two"})
        w.rz = await _record(w.b, ZED, w.pid_b, "invoice", {"title": "Org B"})

    _run(w, setup)
    yield w
    invoke._IN_FLIGHT.clear()
    invoke._READS_IN_FLIGHT.clear()
    files._STREAMS_IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        c.execute(text("DELETE FROM package_install WHERE app_id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})
        for table, col in (("studio_record_files", "package_id"), ("app_audit", "app_id"),
                           ("studio_objects", "package_id"), ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": _GROUP_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def _row(world: Any, fid: str) -> dict[str, Any] | None:
    rows = _admin(world, "SELECT record_id::text AS record_id, source, object_key, sha256, "
                         "released_at, content IS NULL AS no_content, name, mime, size_bytes "
                         "FROM studio_record_files WHERE id = CAST(:f AS uuid)", f=fid)
    return dict(rows[0]._mapping) if rows else None


# ── a. The migration runs twice, and old code still works ──────────────────


def _shape(world: Any) -> Any:
    with world.p.admin_engine.connect() as c:
        cols = sorted(tuple(r) for r in c.execute(text(
            "SELECT column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_name = 'studio_record_files' "
            "AND column_name IN ('source', 'object_key', 'sha256', 'released_at', 'content', "
            "'record_id')")).all())
        checks = sorted(str(r[0]) for r in c.execute(text(
            "SELECT conname FROM pg_constraint WHERE conrelid = "
            "'studio_record_files'::regclass AND contype = 'c'")).all())
        indexes = sorted(str(r[0]) for r in c.execute(text(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'studio_record_files'")).all())
    return cols, checks, indexes


def test_r8_the_upload_migration_runs_twice_and_an_old_insert_still_works(world) -> None:
    """R6. A second run of the file changes nothing and raises nothing. The
    INSERT of the render before slice 1, word for word, still works as the app
    role and writes no source and no key."""
    before = _shape(world)
    cols, checks, indexes = before
    assert ("content", "bytea", "YES", None) in cols
    assert ("record_id", "uuid", "YES", None) in cols
    for name, kind in (("source", "text"), ("object_key", "text"), ("sha256", "text"),
                       ("released_at", "timestamp with time zone")):
        assert (name, kind, "YES", None) in cols, name
    for check in ("source", "one_home", "object_key", "key_org", "staged", "released",
                  "upload_key", "sha256", "size", "mime", "name", "field_key", "app_version"):
        assert f"studio_record_files_{check}" in checks, check
    for index in ("studio_upload_key_idx", "studio_upload_staged_idx",
                  "studio_upload_released_idx", "studio_record_files_record_idx"):
        assert index in indexes, index
    with world.p.admin_engine.begin() as c:
        _exec_file(c, str(_UPLOAD_MIGRATION))
    assert _shape(world) == before
    # The INSERT of the store at 595, before slice 1, word for word.
    old_insert = (
        "INSERT INTO studio_record_files "
        "(package_id, object_id, record_id, field_key, name, mime, size_bytes, content, "
        "created_by, app_version) "
        "VALUES (CAST(:pid AS uuid), CAST(:oid AS uuid), CAST(:rid AS uuid), :key, :name, "
        ":mime, :size, :content, :me, :version) "
        "RETURNING id::text")

    async def insert() -> str:
        async with tenant_session(world.a) as db:
            return str((await db.execute(text(old_insert), {
                "pid": world.pid, "oid": world.inv, "rid": world.r1, "key": "pdf",
                "name": "old.pdf", "mime": "application/pdf", "size": 1, "content": b"x",
                "me": OWEN.lower(), "version": 1})).scalar_one())

    fid = _run(world, insert)
    got = _row(world, fid)
    assert got is not None
    assert (got["record_id"], got["source"], got["object_key"], got["no_content"]) == (
        world.r1, None, None, False)


def test_r8_put_file_writes_a_render_row(world) -> None:
    fid = _run(world, lambda: _render(world.a, OWEN, world.pid, world.inv, world.r1, "pdf"))
    got = _row(world, fid)
    assert got is not None and (got["source"], got["object_key"], got["no_content"]) == (
        "render", None, False)


def test_r8_stage_file_writes_a_staged_upload_row(world) -> None:
    key = _key(world.a)
    fid = _run(world, lambda: _stage(world.a, ANA, world.pid, world.inv, object_key=key))
    got = _row(world, fid)
    assert got == {"record_id": None, "source": "upload", "object_key": key,
                   "sha256": hashlib.sha256(PDF).hexdigest(), "released_at": None,
                   "no_content": True, "name": "Receipt 1.pdf", "mime": "application/pdf",
                   "size_bytes": len(PDF)}
    owner = _admin(world, "SELECT created_by, organization_id::text FROM studio_record_files "
                          "WHERE id = CAST(:f AS uuid)", f=fid)
    assert tuple(owner[0]) == (ANA_LOW, world.a)


# ── b. The CHECKs ──────────────────────────────────────────────────────────


_RAW_INSERT = (
    "INSERT INTO studio_record_files (organization_id, package_id, object_id, record_id, "
    "field_key, name, mime, size_bytes, content, created_by, source, object_key, sha256, "
    "released_at) VALUES (CAST(:org AS uuid), CAST(:p AS uuid), CAST(:o AS uuid), "
    "CAST(:r AS uuid), 'pdf', 'x.pdf', 'application/pdf', :s, :c, 'x@y.z', :src, :k, :h, :rel)")


def test_r8_the_checks_refuse_each_bad_row(world) -> None:
    """STU-FILE Q4. Each CHECK of 673 refuses its row, as the admin, so RLS
    plays no part. A good staged upload and a good render pass."""
    staged = dict(org=world.a, p=world.pid, o=world.inv, r=None, s=3, c=None, src="upload",
                  k=_key(world.a), h="a" * 64, rel=None)
    render = dict(staged, r=world.r1, s=1, c=b"x", src="render", k=None, h=None)
    now = datetime.now(UTC)
    for change, check in (
            ({"c": b"abc"}, "studio_record_files_one_home"),          # both homes
            ({"k": None}, "studio_record_files_one_home"),           # no home
            ({"k": _key(world.b)}, "studio_record_files_key_org"),   # a key of org B
            ({"k": f"{world.a}/tasks/{'a' * 32}"}, "studio_record_files_object_key"),
            ({"k": f"{world.a}/studio-files/{'a' * 32}.pdf"}, "studio_record_files_object_key"),
            ({"h": "A" * 64}, "studio_record_files_sha256"),
            ({"src": "import"}, "studio_record_files_source"),
            ({"s": 10_000_001}, "studio_record_files_size")):
        with pytest.raises(Exception, match=check), world.p.admin_engine.begin() as c:
            c.execute(text(_RAW_INSERT), {**staged, **change})
    for change, check in (
            ({"r": None}, "studio_record_files_staged"),            # a staged render
            ({"rel": now}, "studio_record_files_released"),         # a released render
            # A NULL source is a render from before 673, so it fails closed.
            ({"src": None, "r": None}, "studio_record_files_staged"),
            ({"src": None, "rel": now}, "studio_record_files_released"),
            # A render never holds a key, and an upload never holds bytes.
            ({"c": None, "k": _key(world.a)}, "studio_record_files_upload_key"),
            ({"src": None, "c": None, "k": _key(world.a)}, "studio_record_files_upload_key"),
            ({"src": "upload"}, "studio_record_files_upload_key")):
        with pytest.raises(Exception, match=check), world.p.admin_engine.begin() as c:
            c.execute(text(_RAW_INSERT), {**render, **change})
    key = staged["k"]
    with world.p.admin_engine.begin() as c:
        c.execute(text(_RAW_INSERT), staged)
        c.execute(text(_RAW_INSERT), render)
    # One key, one row.
    with pytest.raises(Exception, match="studio_upload_key_idx"), \
            world.p.admin_engine.begin() as c:
        c.execute(text(_RAW_INSERT), {**staged, "k": key})


# ── c. Org B reaches no row of org A ───────────────────────────────────────


def test_r8_org_b_cannot_read_claim_release_describe_count_or_sweep_a_row_of_org_a(
        world) -> None:
    key = _key(world.a)
    fid = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, object_key=key))
    later = datetime.now(UTC) + timedelta(days=30)

    async def as_b() -> dict[str, Any]:
        out: dict[str, Any] = {}
        async with tenant_session(world.b) as db:
            out["rows"] = int((await db.execute(text(
                "SELECT count(*) FROM studio_record_files"))).scalar_one())
            out["claim"] = await files_store.claim_staged(
                db, OWEN, package_id=world.pid, object_id=world.inv, record_id=world.r1,
                wanted=[("pdf", fid)])
            out["describe"] = await files_store.describe(
                db, OWEN, package_id=world.pid, object_id=world.inv, wanted=[("pdf", fid)])
            out["keys"] = await files_store.held_keys(db, [key])
            out["staged"] = await files_store.staged_count(db, OWEN)
            out["bytes"] = (await files_store.used_bytes(db, OWEN))[0]
            out["stale"] = await files_store.drop_stale_staged(db, cutoff=later)
        return out

    got = _run(world, as_b)
    assert got == {"rows": 0, "claim": set(), "describe": [], "keys": set(), "staged": 0,
                   "bytes": 0, "stale": 0}
    # The row of org A is whole, and org A sees it.
    assert _row(world, fid)["record_id"] is None

    async def as_a() -> tuple[Any, ...]:
        async with tenant_session(world.a) as db:
            return (await files_store.held_keys(db, [key]),
                    await files_store.staged_count(db, OWEN),
                    (await files_store.used_bytes(db, OWEN))[0])

    assert _run(world, as_a) == ({key}, 1, len(PDF))


def test_r8_org_b_cannot_release_or_sweep_a_released_row_of_org_a(world) -> None:
    fid = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv))
    _admin(world, "UPDATE studio_record_files SET record_id = CAST(:r AS uuid) "
                  "WHERE id = CAST(:f AS uuid)", r=world.r1, f=fid)
    later = datetime.now(UTC) + timedelta(days=30)

    async def as_b() -> tuple[int, int]:
        async with tenant_session(world.b) as db:
            released = await files_store.release_files(
                db, package_id=world.pid, object_id=world.inv, record_id=world.r1,
                released=[("pdf", fid)])
            return released, await files_store.drop_released(db, cutoff=later)

    assert _run(world, as_b) == (0, 0)
    assert _row(world, fid)["released_at"] is None


def test_r8_a_staged_row_of_org_b_cannot_name_a_package_or_key_of_org_a(world) -> None:
    """The composite foreign key refuses a package of another org, and the
    CHECK refuses a key of another org, also as the app role."""
    async def stage(pid: str, key: str) -> str:
        try:
            await _stage(world.b, ZED, pid, world.inv_b, object_key=key)
        except Exception as exc:
            return str(exc)
        return ""

    assert "studio_record_files_package_fk" in _run(world, lambda: stage(world.pid, _key(world.b)))
    assert "studio_record_files_key_org" in _run(world, lambda: stage(world.pid_b, _key(world.a)))


def test_r8_describe_and_the_counts_bind_the_member(world) -> None:
    async def go() -> tuple[Any, ...]:
        f1 = await _stage(world.a, ANA, world.pid, world.inv, "pdf", name="a.pdf")
        f2 = await _stage(world.a, ANA, world.pid, world.inv, "photos", content=PNG,
                          mime="image/png", name="b.png")
        f3 = await _stage(world.a, BEN, world.pid, world.inv, "pdf", name="ben.pdf")
        async with tenant_session(world.a) as db:
            mine = await files_store.describe(
                db, ANA, package_id=world.pid, object_id=world.inv,
                wanted=[("pdf", f1), ("photos", f2), ("pdf", f3), ("photos", f1)])
            other_obj = await files_store.describe(
                db, ANA, package_id=world.pid, object_id=world.tic, wanted=[("pdf", f1)])
            return (f1, f2, mine, other_obj, await files_store.staged_count(db, ANA),
                    await files_store.staged_count(db, BEN), (await files_store.used_bytes(db, OWEN))[0])

    f1, f2, mine, other_obj, ana, ben, total = _run(world, go)
    assert [(i.field_key, i.id, i.name, i.mime, i.size_bytes) for i in mine] == [
        ("pdf", f1, "a.pdf", "application/pdf", len(PDF)),
        ("photos", f2, "b.png", "image/png", len(PNG))]
    assert other_obj == []
    assert (ana, ben, total) == (2, 1, 2 * len(PDF) + len(PNG))
    # A staged row older than 48 hours leaves the count of the member.
    _admin(world, "UPDATE studio_record_files SET created_at = now() - interval '49 hours' "
                  "WHERE id = CAST(:f AS uuid)", f=f1)

    async def count() -> int:
        async with tenant_session(world.a) as db:
            return await files_store.staged_count(db, ANA)

    assert _run(world, count) == 1


# ── d. The sweep SQL ───────────────────────────────────────────────────────


def test_r8_the_sweep_sql_deletes_only_old_rows(world) -> None:
    async def stage_three() -> list[str]:
        return [await _stage(world.a, OWEN, world.pid, world.inv) for _ in range(3)]

    old, young, claimed = _run(world, stage_three)
    _admin(world, "UPDATE studio_record_files SET created_at = now() - interval '3 days' "
                  "WHERE id = ANY(CAST(:f AS uuid[]))", f=[old, claimed])
    _admin(world, "UPDATE studio_record_files SET record_id = CAST(:r AS uuid) "
                  "WHERE id = CAST(:f AS uuid)", r=world.r1, f=claimed)
    cutoff = datetime.now(UTC) - timedelta(hours=files_store.STAGED_HOURS)

    async def sweep() -> int:
        async with tenant_session(world.a) as db:
            return await files_store.drop_stale_staged(db, cutoff=cutoff)

    assert _run(world, sweep) == 1
    assert _row(world, old) is None and _row(world, young) is not None
    assert _row(world, claimed) is not None
    # A released row goes only after its cutoff, and the limit binds.
    _admin(world, "UPDATE studio_record_files SET released_at = now() - interval '2 days' "
                  "WHERE id = CAST(:f AS uuid)", f=claimed)
    extra = _run(world, stage_three)
    _admin(world, "UPDATE studio_record_files SET record_id = CAST(:r AS uuid), "
                  "released_at = now() - interval '2 days' WHERE id = ANY(CAST(:f AS uuid[]))",
           r=world.r1, f=extra)

    async def released(limit: int) -> int:
        async with tenant_session(world.a) as db:
            return await files_store.drop_released(
                db, cutoff=datetime.now(UTC) - timedelta(days=1), limit=limit)

    assert _run(world, lambda: released(2)) == 2
    assert _run(world, lambda: released(500)) == 2
    assert _run(world, lambda: released(500)) == 0


def _app_conn(world: Any) -> Any:
    return create_engine(world.p.app_url, future=True, poolclass=NullPool)


def _bind(conn: Any, org: str) -> None:
    conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
    conn.execute(text("SET LOCAL lock_timeout = '10s'"))


def _claim_sql(conn: Any, world: Any, fid: str) -> list[Any]:
    return conn.execute(text(files_store._CLAIM_SQL), {
        "pid": world.pid, "oid": world.inv, "rid": world.r1, "me": OWEN,
        "keys": ["pdf"], "fids": [fid]}).all()


def _sweep_sql(conn: Any) -> int:
    later = datetime.now(UTC) + timedelta(days=30)
    return int(conn.execute(text(files_store._DROP_STALE_SQL),
                            {"cutoff": later, "n": 500}).rowcount or 0)


def test_r8_a_claim_in_flight_survives_the_sweep(world) -> None:
    """STU-FILE Q9, on two connections as the app role. A claim that holds its
    row lock makes the sweep skip the row, and after the claim commits no
    sweep deletes it. A sweep that holds the row first deletes it, and the
    claim that waited then claims nothing, so its write gets 422."""
    first, second = _run(world, lambda: _two(world))
    eng = _app_conn(world)
    try:
        # 1. The claim holds the lock. The sweep skips the row.
        with eng.connect() as claim, eng.connect() as sweep:
            tx = claim.begin()
            _bind(claim, world.a)
            assert len(_claim_sql(claim, world, first)) == 1
            with sweep.begin():
                _bind(sweep, world.a)
                assert _sweep_sql(sweep) == 1  # the second row only
            tx.commit()
        with eng.begin() as sweep:
            _bind(sweep, world.a)
            assert _sweep_sql(sweep) == 0
        assert _row(world, first)["record_id"] == world.r1
        assert _row(world, second) is None
        # 2. The sweep holds the row first. The claim waits, then finds none.
        third = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv))
        got: dict[str, Any] = {}
        with eng.connect() as sweep:
            tx = sweep.begin()
            _bind(sweep, world.a)
            assert _sweep_sql(sweep) == 1

            def claim_it() -> None:
                with eng.begin() as claim:
                    _bind(claim, world.a)
                    got["rows"] = _claim_sql(claim, world, third)

            waiter = threading.Thread(target=claim_it)
            waiter.start()
            waiter.join(timeout=1.0)
            assert waiter.is_alive(), "the claim did not wait for the row lock"
            tx.commit()
            waiter.join(timeout=15)
            assert not waiter.is_alive()
        assert got["rows"] == [] and _row(world, third) is None
    finally:
        eng.dispose()


async def _two(world: Any) -> tuple[str, str]:
    return (await _stage(world.a, OWEN, world.pid, world.inv),
            await _stage(world.a, OWEN, world.pid, world.inv))


# ── e. The rate index ──────────────────────────────────────────────────────


def _seed_audit(world: Any) -> None:
    """Many rows that are not uploads, so the plan must choose, then upload rows
    of Ana: three that count and one refusal and one of another package."""
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_audit (app_id, user_email, kind, detail, at, organization_id) "
            "SELECT CAST(:pid AS uuid), 'm' || (g % 50) || :tail, 'action', "
            "jsonb_build_object('action', 'show', 'outcome', 'ran'), "
            "now() - make_interval(secs => g), CAST(:org AS uuid) "
            "FROM generate_series(1, 5000) AS g"),
            {"pid": world.pid, "tail": f".{TAG}@stufile.test", "org": world.a})
        for pid, ago, outcome in ((world.pid, "5 seconds", "ok"), (world.pid, "10 minutes", "ok"),
                                  (world.pid, "2 hours", "ok"), (world.pid, "3 seconds", "refused"),
                                  (world.pid, "2 days", "ok"), (world.pid2, "4 seconds", "ok")):
            c.execute(text(
                "INSERT INTO app_audit (app_id, user_email, kind, detail, at, organization_id) "
                "VALUES (CAST(:pid AS uuid), :me, 'action', CAST(:d AS jsonb), "
                "now() - CAST(:ago AS interval), CAST(:org AS uuid))"),
                {"pid": pid, "me": ANA_LOW, "ago": ago, "org": world.a,
                 "d": json.dumps({"op": "upload", "outcome": outcome})})
    with world.p.admin_engine.connect() as c:
        c.execution_options(isolation_level="AUTOCOMMIT").execute(text("ANALYZE app_audit"))


def _generic(sql: str) -> str:
    """*sql* with its two binds as ``$n`` parameters, for PREPARE."""
    out = sql.replace("CAST(:pid AS uuid)", "CAST($1 AS uuid)").replace(":me", "$2")
    assert ":" not in out.replace("::", "")
    return out


def test_r8_the_rate_count_reads_the_partial_index_as_the_app_role(world) -> None:
    """STU-FILE Q5. The count of ``files_store.UPLOAD_RATE_SQL``, run as the app
    role under FORCE RLS, counts the ``ok`` uploads of the member in the
    package, and its plan reads ``studio_upload_rate_idx``: the custom plan of
    the bound values, and the generic plan of a prepared statement. The text
    writes ``'upload'`` as a literal, so the planner proves the predicate of
    the index. Mutation: make ``'upload'`` a bind, and the generic plan goes
    red."""
    _seed_audit(world)

    async def go() -> tuple[Any, ...]:
        async with tenant_session(world.a) as db:
            counts = await files_store.upload_rate(db, ANA, package_id=world.pid)
            other = await files_store.upload_rate(db, BEN, package_id=world.pid)
            custom = "\n".join(str(r[0]) for r in (await db.execute(
                text("EXPLAIN " + files_store.UPLOAD_RATE_SQL),
                {"pid": world.pid, "me": ANA_LOW})).all())
            await db.execute(text("SET LOCAL plan_cache_mode = force_generic_plan"))
            await db.execute(text(
                f"PREPARE stufile_rate(text, text) AS {_generic(files_store.UPLOAD_RATE_SQL)}"))
            generic = "\n".join(str(r[0]) for r in (await db.execute(text(
                f"EXPLAIN EXECUTE stufile_rate('{world.pid}', '{ANA_LOW}')"))).all())
            await db.execute(text("DEALLOCATE stufile_rate"))
        async with tenant_session(world.b) as db:
            org_b = await files_store.upload_rate(db, ANA, package_id=world.pid)
        return counts, other, custom, generic, org_b

    counts, other, custom, generic, org_b = _run(world, go)
    assert counts == (1, 3)
    assert other == (0, 0) and org_b == (0, 0)
    assert "studio_upload_rate_idx" in custom, custom
    assert "studio_upload_rate_idx" in generic, generic
    # The member is an index condition, not a filter, for the app role.
    assert "user_email" in _index_cond(custom) and "user_email" in _index_cond(generic)


def _index_cond(plan: str) -> str:
    """The ``Index Cond`` lines of a plan, joined."""
    return "\n".join(line for line in plan.splitlines() if "Index Cond:" in line)


def test_r8_lower_of_the_column_gives_the_app_role_no_index_condition(world) -> None:
    """Why the rate compares the member as plain text (task 5769). ``lower()``
    is not leakproof. So under FORCE RLS the app role gets no index condition
    on ``lower(user_email)``, also from an index whose key is
    ``lower(user_email)``: the compare runs as a filter on each upload row of
    the package. The plain compare of ``UPLOAD_RATE_SQL`` is an index
    condition (the case above). So the upload route writes ``user_email``
    lower-cased, and the rate binds the member lower-cased."""
    _seed_audit(world)
    lower_sql = files_store.UPLOAD_RATE_SQL.replace("user_email = :me", "lower(user_email) = :me")
    assert lower_sql != files_store.UPLOAD_RATE_SQL
    _admin(world, "CREATE INDEX stufile_r8_lower_idx ON app_audit "
                  "(app_id, lower(user_email), at) WHERE detail->>'op' = 'upload'")
    try:
        with world.p.admin_engine.connect() as c:
            c.execution_options(isolation_level="AUTOCOMMIT").execute(text("ANALYZE app_audit"))

        async def go() -> str:
            async with tenant_session(world.a) as db:
                await db.execute(text("SET LOCAL plan_cache_mode = force_generic_plan"))
                await db.execute(text(f"PREPARE stufile_lower(text, text) AS {_generic(lower_sql)}"))
                plan = "\n".join(str(r[0]) for r in (await db.execute(text(
                    f"EXPLAIN EXECUTE stufile_lower('{world.pid}', '{ANA_LOW}')"))).all())
                await db.execute(text("DEALLOCATE stufile_lower"))
                return plan

        plan = _run(world, go)
    finally:
        _admin(world, "DROP INDEX IF EXISTS stufile_r8_lower_idx")
    assert "Index Cond" in plan, plan
    assert "lower(user_email)" not in _index_cond(plan), plan
    assert "lower(user_email) = $2" in plan, plan


def test_r8_the_rate_migration_runs_twice(world) -> None:
    """The second run builds nothing and raises nothing. The index stays valid
    and partial. (``_exec_file`` drops CONCURRENTLY for the transaction of
    the test. The real runner applies the file with it: dev_db.sh.)"""
    def index() -> list[Any]:
        return [tuple(r) for r in _admin(
            world, "SELECT i.indisvalid, pg_get_indexdef(i.indexrelid) FROM pg_index i "
                   "JOIN pg_class c ON c.oid = i.indexrelid "
                   "WHERE c.relname = 'studio_upload_rate_idx'")]

    before = index()
    assert len(before) == 1 and before[0][0] is True
    assert "(app_id, user_email, at)" in before[0][1]
    assert "WHERE ((detail ->> 'op'::text) = 'upload'::text)" in before[0][1]
    with world.p.admin_engine.begin() as c:
        _exec_file(c, str(_RATE_MIGRATION))
    assert index() == before


# ── f. The claim ───────────────────────────────────────────────────────────


def _data(world: Any, rid: str) -> dict[str, Any] | None:
    rows = _admin(world, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)", r=rid)
    return rows[0][0] if rows else None


def _write(world: Any, op: str, data: dict[str, Any], *, rid: str | None = None,
           member: str = OWEN, oid: str | None = None, pid: str | None = None) -> Any:
    """One create or update through the store, as *member*. Answers the
    record, or the error that the store raised."""
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            try:
                if op == "create":
                    return await objects_store.create_record(
                        db, member, oid or world.inv, data, package_id=pid or world.pid,
                        viewer=Viewer(member))
                return await objects_store.update_record(
                    db, member, oid or world.inv, rid or world.r1, data,
                    package_id=pid or world.pid, viewer=Viewer(member))
            except (FieldError, objects_store.ObjectStoreError) as exc:
                return exc
    return _run(world, go)


def _refused(got: Any, key: str) -> None:
    assert isinstance(got, FieldError), got
    assert (got.field, got.message) == (key, NOT_CLAIMED.format(key=key))


def test_r8_an_update_claims_a_staged_upload_of_the_member_and_field(world) -> None:
    fid = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, "pdf"))
    got = _write(world, "update", {"pdf": {"id": fid}})
    assert isinstance(got, objects_store.Record), got
    assert _data(world, world.r1)["pdf"] == {"id": fid}
    assert _row(world, fid)["record_id"] == world.r1
    # The member writes the field again: the held file stays, with no claim.
    got = _write(world, "update", {"title": "Again", "pdf": {"id": fid}})
    assert isinstance(got, objects_store.Record), got


def test_r8_a_create_claims_a_staged_upload_in_one_write(world) -> None:
    """STU-FILE Q3 replaces the refusal of D13b-2: a staged row names no
    record, so a create claims it in the same write, after the INSERT."""
    async def stage() -> tuple[str, str, str]:
        return (await _stage(world.a, OWEN, world.pid, world.inv, "pdf"),
                await _stage(world.a, OWEN, world.pid, world.inv, "photos", content=PNG,
                             mime="image/png", name="a.png"),
                await _stage(world.a, OWEN, world.pid, world.inv, "photos", content=PNG,
                             mime="image/png", name="b.png"))

    pdf, p1, p2 = _run(world, stage)
    got = _write(world, "create", {"title": "New", "pdf": {"id": pdf},
                                   "photos": [{"id": p1}, {"id": p2}]})
    assert isinstance(got, objects_store.Record), got
    assert {_row(world, f)["record_id"] for f in (pdf, p1, p2)} == {got.id}


# ── g. Each other staged row is refused, and stays staged ──────────────────


@pytest.mark.parametrize("which", ["member", "field", "object", "package", "org", "none"])
def test_r8_a_staged_upload_of_another_place_is_refused(world, which: str) -> None:
    """The claim binds the member, the field, the object, the package and the
    org. Each other row is refused with the one sentence, on an update and on
    a create, and it stays staged. Mutation: drop one bind of ``_CLAIM_SQL``,
    and its case goes red."""
    async def stage() -> str:
        if which == "member":
            return await _stage(world.a, BEN, world.pid, world.inv, "pdf")
        if which == "field":
            return await _stage(world.a, OWEN, world.pid, world.inv, "receipt")
        if which == "object":
            return await _stage(world.a, OWEN, world.pid, world.tic, "pdf")
        if which == "package":
            return await _stage(world.a, OWEN, world.pid2, world.inv2, "pdf")
        if which == "org":
            return await _stage(world.b, OWEN, world.pid_b, world.inv_b, "pdf")
        return str(uuid.uuid4())

    fid = _run(world, stage)
    before = _data(world, world.r1)
    _refused(_write(world, "update", {"title": "Changed", "pdf": {"id": fid}}), "pdf")
    _refused(_write(world, "create", {"title": "New", "pdf": {"id": fid}}), "pdf")
    assert _data(world, world.r1) == before
    if which != "none":
        assert _row(world, fid)["record_id"] is None


def test_r8_a_second_claim_of_one_row_is_refused(world) -> None:
    fid = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, "pdf"))
    assert isinstance(_write(world, "update", {"pdf": {"id": fid}}), objects_store.Record)
    _refused(_write(world, "update", {"pdf": {"id": fid}}, rid=world.r2), "pdf")
    _refused(_write(world, "create", {"title": "New", "pdf": {"id": fid}}), "pdf")
    assert _row(world, fid)["record_id"] == world.r1


def test_r8_a_refused_write_keeps_the_row_staged(world) -> None:
    """Write 0 claims a staged row, and write 1 is refused. The batch rolls
    back, so the row stays staged. A create that claims one file and names
    one bad id is refused, and its claim rolls back too."""
    fid = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, "pdf"))
    before = (_data(world, world.r1), _data(world, world.r2))

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            with pytest.raises(objects_store.BatchError) as err:
                await objects_store.apply_writes(db, OWEN, package_id=world.pid, writes=[
                    objects_store.Write(op="update", object_id=world.inv, record_id=world.r1,
                                        data={"pdf": {"id": fid}}),
                    objects_store.Write(op="update", object_id=world.inv, record_id=world.r2,
                                        data={"pdf": {"id": str(uuid.uuid4())}}),
                ], viewer=Viewer(OWEN))
            await db.execute(text("SELECT 1"))
            return err.value

    err = _run(world, go)
    assert err.index == 1 and isinstance(err.cause, FieldError)
    assert (_data(world, world.r1), _data(world, world.r2)) == before
    assert _row(world, fid)["record_id"] is None
    count = int(_admin(world, "SELECT count(*) FROM studio_records WHERE object_id = "
                              "CAST(:o AS uuid)", o=world.inv)[0][0])
    _refused(_write(world, "create", {"pdf": {"id": fid},
                                      "photos": [{"id": str(uuid.uuid4())}]}), "photos")
    assert _row(world, fid)["record_id"] is None
    assert int(_admin(world, "SELECT count(*) FROM studio_records WHERE object_id = "
                             "CAST(:o AS uuid)", o=world.inv)[0][0]) == count


def _door(world: Any, action: str, payload: Any, *, preview: bool = False) -> tuple[int, Any]:
    """The real action door, as Owen. Each call carries the direct proof. A
    preview call carries ``preview=1`` too."""
    where = f"/studio/apps/{world.pid}/actions/{action}"
    headers = {
        direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, OWEN, "POST", where)}
    request = _Request(payload, headers=headers, path=where,
                       query={"preview": "1"} if preview else None)

    async def go() -> tuple[int, Any]:
        invoke._IN_FLIGHT.clear()
        token = bind_tenant(world.a)
        try:
            return 200, await invoke.invoke_action(world.pid, action, request=request,
                                                   user=_user(world.a, OWEN))
        except HTTPException as exc:
            return exc.status_code, exc.detail
        finally:
            release_tenant(token)
    return _run(world, go)


def _audits(world: Any) -> list[dict[str, Any]]:
    rows = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                         "AND kind = 'action' ORDER BY id", p=world.pid)
    return [r[0] for r in rows]


def test_r8_a_preview_write_claims_nothing(world) -> None:
    fid = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, "pdf"))
    status, got = _door(world, "change", {"id": world.r1, "data": {"pdf": {"id": fid}}},
                        preview=True)
    assert status == 200, got
    assert _row(world, fid)["record_id"] is None
    assert "pdf" not in _data(world, world.r1)
    last = _audits(world)[-1]
    assert last["outcome"] == "simulated" and "files_claimed" not in last


# ── h. The release ─────────────────────────────────────────────────────────


def test_r8_a_replace_and_a_clear_release_the_old_upload_and_keep_a_render_row(world) -> None:
    """STU-FILE Q3. A replace releases the old upload. A clear releases the
    upload of the field. A render row of another field is never released: the
    sweep of D13c-3 owns it. A field that the write does not name keeps its
    file. Mutation: drop ``source = 'upload'`` from the release, and the render
    case goes red with the CHECK of 673."""
    async def stage() -> tuple[str, str, str]:
        return (await _stage(world.a, OWEN, world.pid, world.inv, "pdf"),
                await _stage(world.a, OWEN, world.pid, world.inv, "pdf"),
                await _render(world.a, OWEN, world.pid, world.inv, world.r1, "receipt"))

    s1, s2, render = _run(world, stage)
    assert isinstance(_write(world, "update", {"pdf": {"id": s1}, "receipt": {"id": render}}),
                      objects_store.Record)
    assert isinstance(_write(world, "update", {"pdf": {"id": s2}}), objects_store.Record)
    assert _row(world, s1)["released_at"] is not None
    assert _row(world, s2)["released_at"] is None and _row(world, s2)["record_id"] == world.r1
    # A render row is never released, also when the write clears its field.
    s3 = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, "receipt"))
    assert isinstance(_write(world, "update", {"receipt": {"id": s3}}), objects_store.Record)
    assert _row(world, render)["released_at"] is None
    assert isinstance(_write(world, "update", {"pdf": None}), objects_store.Record)
    assert _row(world, s2)["released_at"] is not None
    assert _row(world, s3)["released_at"] is None
    assert _data(world, world.r1)["receipt"] == {"id": s3}


def test_r8_a_write_that_names_a_released_id_is_refused(world) -> None:
    s1, s2 = _run(world, lambda: _two_pdf(world))
    assert isinstance(_write(world, "update", {"pdf": {"id": s1}}), objects_store.Record)
    assert isinstance(_write(world, "update", {"pdf": {"id": s2}}), objects_store.Record)
    assert _row(world, s1)["released_at"] is not None
    _refused(_write(world, "update", {"pdf": {"id": s1}}), "pdf")
    _refused(_write(world, "create", {"pdf": {"id": s1}}), "pdf")
    assert _data(world, world.r1)["pdf"] == {"id": s2}


async def _two_pdf(world: Any) -> tuple[str, str]:
    return (await _stage(world.a, OWEN, world.pid, world.inv, "pdf"),
            await _stage(world.a, OWEN, world.pid, world.inv, "pdf"))


# ── i. The cap of a many field, and an append-only object ──────────────────


def test_r8_a_many_file_field_refuses_a_21st_file(world) -> None:
    async def stage() -> list[str]:
        return [await _stage(world.a, OWEN, world.pid, world.inv, "photos", content=PNG,
                             mime="image/png", name=f"{i}.png") for i in range(21)]

    ids = _run(world, stage)
    got = _write(world, "update", {"photos": [{"id": f} for f in ids]})
    assert isinstance(got, FieldError) and got.field == "photos"
    assert got.message == "Field `photos` holds at most 20 files."
    assert all(_row(world, f)["record_id"] is None for f in ids)
    got = _write(world, "update", {"photos": [{"id": f} for f in ids[:20]]})
    assert isinstance(got, objects_store.Record), got
    assert len(_data(world, world.r1)["photos"]) == 20


def _photos(world: Any, n: int) -> list[str]:
    async def stage() -> list[str]:
        return [await _stage(world.a, OWEN, world.pid, world.inv, "photos", content=PNG,
                             mime="image/png", name=f"{i}.png") for i in range(n)]
    return _run(world, stage)


def _ids(*fids: str) -> list[dict[str, str]]:
    return [{"id": f} for f in fids]


def test_r8_a_write_keeps_each_file_of_a_list_once(world) -> None:
    """Task 6735. A list that names one file twice, also in another form of the id, stores it once: an update, a
    create and the action door. The cap counts the files and not the names. Mutation: drop
    ``one_of_each_file`` from the create or from the update, and this goes red."""
    f = _photos(world, 23)
    got = _write(world, "update", {"photos": _ids(f[0], f[1], f[0], f[0].upper(), "{" + f[1] + "}")})
    assert isinstance(got, objects_store.Record) and got.data["photos"] == _ids(f[0], f[1])
    assert _data(world, world.r1)["photos"] == _ids(f[0], f[1])
    made = _write(world, "create", {"title": "New", "photos": _ids(f[2], f[2])})
    assert isinstance(made, objects_store.Record) and _data(world, made.id)["photos"] == _ids(f[2])
    assert _door(world, "change", {"id": world.r1, "data": {"photos": _ids(f[1], f[0], f[1])}})[0] == 200
    assert _data(world, world.r1)["photos"] == _ids(f[1], f[0])
    # Twenty files and one of them again is twenty files. The one that leaves is released, and no other.
    got = _write(world, "update", {"photos": _ids(*f[1:2], *f[3:22], f[3])})
    assert isinstance(got, objects_store.Record), got
    assert len(_data(world, world.r1)["photos"]) == 20
    assert _row(world, f[0])["released_at"] is not None
    assert all(_row(world, x)["released_at"] is None for x in f[1:2] + f[3:22])


def test_r8_a_stored_double_stays_until_its_list_changes(world) -> None:
    """Task 6735. A record from before the rule may hold one file twice. A write of another field, and a form
    that sends the same list again, change nothing in it: the history names no file field. The next change of the
    list stores each file once. Mutation: ignore ``before`` in ``one_of_each_file``, and this goes red."""
    one, two = _photos(world, 2)
    assert isinstance(_write(world, "update", {"photos": _ids(one)}), objects_store.Record)
    _admin(world, "UPDATE studio_records SET data = jsonb_set(data, '{photos}', CAST(:v AS jsonb)) "
                  "WHERE id = CAST(:r AS uuid)", r=world.r1, v=json.dumps(_ids(one, one)))

    def last() -> dict[str, Any]:
        return _admin(world, "SELECT changes FROM studio_record_changes WHERE record_id = CAST(:r AS uuid) "
                             "ORDER BY id DESC LIMIT 1", r=world.r1)[0][0]

    assert isinstance(_write(world, "update", {"title": "A"}), objects_store.Record)
    assert _data(world, world.r1)["photos"] == _ids(one, one) and set(last()) == {"title"}
    assert isinstance(_write(world, "update", {"title": "B", "photos": _ids(one, one)}), objects_store.Record)
    assert _data(world, world.r1)["photos"] == _ids(one, one) and set(last()) == {"title"}
    assert isinstance(_write(world, "update", {"photos": _ids(one, one, two)}), objects_store.Record)
    assert _data(world, world.r1)["photos"] == _ids(one, two)
    assert _row(world, one)["released_at"] is None


def test_r8_an_append_only_object_claims_on_a_create_and_refuses_each_update(world) -> None:
    async def stage() -> tuple[str, str]:
        return (await _stage(world.a, OWEN, world.pid, world.log, "att"),
                await _stage(world.a, OWEN, world.pid, world.log, "att"))

    s1, s2 = _run(world, stage)
    made = _write(world, "create", {"note": "In", "att": {"id": s1}}, oid=world.log)
    assert isinstance(made, objects_store.Record), made
    assert _row(world, s1)["record_id"] == made.id
    got = _write(world, "update", {"att": {"id": s2}}, rid=made.id, oid=world.log)
    assert isinstance(got, objects_store.AppendOnly), got
    assert _row(world, s2)["record_id"] is None
    assert _row(world, s1)["released_at"] is None


# ── j. The audit row of the door ───────────────────────────────────────────


def test_r8_the_audit_row_of_the_door_counts_the_claim_and_the_release(world) -> None:
    """STU-FILE Q9. The audit row of a write that claims or releases a file
    holds the counts, and no name and no key. A write with no file holds
    neither count. Mutation: drop the sink in ``_apply_batch``, and this goes
    red."""
    s1, s2 = _run(world, lambda: _two_pdf(world))
    assert _door(world, "change", {"id": world.r1, "data": {"title": "T"}})[0] == 200
    assert _door(world, "change", {"id": world.r1, "data": {"pdf": {"id": s1}}})[0] == 200
    assert _door(world, "change", {"id": world.r1, "data": {"pdf": {"id": s2}}})[0] == 200
    plain, first, second = _audits(world)[-3:]
    assert "files_claimed" not in plain and "files_released" not in plain
    assert (first["files_claimed"], first["files_released"]) == (1, 0)
    assert (second["files_claimed"], second["files_released"]) == (1, 1)
    text_of = json.dumps(_audits(world))
    assert "Receipt 1.pdf" not in text_of and "studio-files" not in text_of


# ── j2. The card spend path (STU-L1c) ──────────────────────────────────────
#
# A custom screen writes with ``door.run``, and the parent asks the member on a
# card. The spend runs the stored call as the member who spends it
# (``invoke._run_spend`` passes the session member to ``_do_object_write``).


@pytest.fixture
def cards(world, monkeypatch):
    """The request store on for each org. A call with no proof is delegated,
    and ``ask=1`` opens a card."""
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*")
    yield world
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' "
                       "AND member_email LIKE :e"), {"e": _EMAIL_LIKE})


async def _delegated(world: Any, email: str, action: str, payload: Any,
                     request_id: str | None = None) -> tuple[int, Any]:
    """The real door with NO proof, so the call is delegated. With no
    *request_id* it asks (``ask=1``). With one, it spends that request."""
    query = {"ask": "1"} if request_id is None else {"request_id": request_id}
    request = _Request(payload, path=f"/studio/apps/{world.pid}/actions/{action}",
                       query=query)
    token = bind_tenant(world.a)
    try:
        found = await invoke.invoke_action(world.pid, action, request=request,
                                           user=_user(world.a, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)
    if isinstance(found, JSONResponse):
        return found.status_code, json.loads(found.body)
    return 200, found


async def _ask_and_spend(world: Any, email: str, payload: Any) -> tuple[int, Any, str]:
    """*email* asks a card for ``change``, approves it on the card, and spends
    it. Answers the status and the answer of the spend, and the request id."""
    invoke._IN_FLIGHT.clear()
    status, asked = await _delegated(world, email, "change", payload)
    assert status == 202, asked
    rid = str(asked["request_id"])
    async with tenant_session(world.a) as db:
        await app_requests.decide(db, org=world.a, member=email, request_id=rid,
                                  decision="approve", idempotency_key=uuid.uuid4().hex)
    invoke._IN_FLIGHT.clear()
    status, got = await _delegated(world, email, "change", None, rid)
    return status, got, rid


def test_r8_a_card_claims_only_an_upload_of_the_member_who_spends_it(world, cards) -> None:
    """STU-FILE Q3 on the card path. Owen stages an upload, asks a card whose
    write names it, approves it and spends it: the spend writes as Owen, so it
    claims the row, and its audit row counts the claim. Then Owen asks and
    spends a card that names a staged upload of Ben. The claim binds the member
    who spends, so the write is refused with the one sentence, the row of Ben
    stays staged, and the request closes as ``refused`` (task 5937: a rule
    refusal never changes on a second try, and nothing was saved). Only the owner writes through the door of a package (J2a), so
    the member who spends is the owner here, and Ben is the other member.
    Mutation: drop the member bind of ``_CLAIM_SQL``, and the second spend
    claims the row of Ben."""
    async def go() -> dict[str, Any]:
        mine = await _stage(world.a, OWEN, world.pid, world.inv, "pdf")
        bens = await _stage(world.a, BEN, world.pid, world.inv, "pdf")
        ok = await _ask_and_spend(world, OWEN, {"id": world.r1, "data": {"pdf": {"id": mine}}})
        refused = await _ask_and_spend(world, OWEN,
                                       {"id": world.r2, "data": {"pdf": {"id": bens}}})
        async with tenant_session(world.a) as db:
            state = await app_requests.read_request(db, org=world.a, member=OWEN,
                                                    request_id=refused[2])
        invoke._IN_FLIGHT.clear()
        again = await _delegated(world, OWEN, "change", None, refused[2])
        return {"mine": mine, "bens": bens, "ok": ok, "refused": refused, "state": state,
                "again": again}

    got = _run(world, go)
    status, answer, _ = got["ok"]
    assert status == 200, answer
    assert _row(world, got["mine"])["record_id"] == world.r1
    assert _data(world, world.r1)["pdf"] == {"id": got["mine"]}
    status, detail, _ = got["refused"]
    assert (status, detail["code"]) == (422, "field_invalid"), detail
    assert detail["fieldErrors"] == [{"field": "pdf", "message": NOT_CLAIMED.format(key="pdf")}]
    assert _row(world, got["bens"])["record_id"] is None
    assert "pdf" not in _data(world, world.r2)
    assert got["state"] is not None and got["state"]["state"] == "refused"
    # A later spend of the closed request is 409 request_closed, never request_spent.
    assert got["again"][0] == 409 and got["again"][1]["code"] == "request_closed", got["again"]
    assert _row(world, got["bens"])["record_id"] is None
    spends = [a for a in _audits(world) if a.get("request_id") and a["outcome"] == "ran"]
    assert [(a["files_claimed"], a["files_released"]) for a in spends] == [(1, 0)]


# ── j3. The card names the file (slice 9, task 5777) ───────────────────────
#
# The title of the card holds server words only: the type and the size of the
# staged rows. The names go in ``request.card.files``, as values. The digest
# covers the call and the binding only.


def _stored_request(world: Any, rid: str) -> dict[str, Any]:
    """The stored request of one ask, with its digest and its binding."""
    rows = _admin(world, "SELECT content_metadata->'request' AS r FROM pm_agent_run_activities "
                         "WHERE id = CAST(:rid AS uuid)", rid=rid)
    got = rows[0][0]
    return got if isinstance(got, dict) else json.loads(got)


async def _ask_only(world: Any, email: str, payload: Any) -> tuple[int, Any]:
    invoke._IN_FLIGHT.clear()
    return await _delegated(world, email, "change", payload)


def test_r8_the_card_names_each_staged_file_and_the_spend_claims_those(world, cards, monkeypatch) -> None:
    """STU-FILE Q3, slice 9. Owen stages a PDF and asks a card for a change that
    names it. The title holds the server words "Attach 1 file (PDF, 5 KB).", and
    ``card.files`` holds the field and the name. No part of the card holds the
    file id. The ask reads no byte: each read of the store fails the test. The
    digest equals the digest of the same call and binding, with no file text.
    After Approve, the spend claims exactly the files that the card showed.
    Mutation (2026-12-09): drop the ``files`` of ``_open_or_find`` -> red."""
    def no_bytes(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the ask read the bytes of a file")
    monkeypatch.setattr(object_store, "iter_chunks", no_bytes)
    monkeypatch.setattr(object_store, "get_bytes", no_bytes)
    payload: dict[str, Any] = {}

    async def go() -> dict[str, Any]:
        mine = await _stage(world.a, OWEN, world.pid, world.inv, "pdf", name="Receipt März.pdf")
        payload.update({"id": world.r1, "data": {"title": "One", "pdf": {"id": mine}}})
        status, asked = await _ask_only(world, OWEN, payload)
        assert status == 202, asked
        rid = str(asked["request_id"])
        async with tenant_session(world.a) as db:
            seen = await app_requests.read_request(db, org=world.a, member=OWEN, request_id=rid)
            await app_requests.decide(db, org=world.a, member=OWEN, request_id=rid,
                                      decision="approve", idempotency_key=uuid.uuid4().hex)
        invoke._IN_FLIGHT.clear()
        spent = await _delegated(world, OWEN, "change", None, rid)
        return {"mine": mine, "rid": rid, "seen": seen, "spent": spent}

    got = _run(world, go)
    card = got["seen"]["card"]
    assert card["title"] == f"Change a record of invoice. Attach 1 file (PDF, {invoke.size_words(len(PDF))})."
    assert card["files"] == [{"field": "pdf", "change": "add", "name": "Receipt März.pdf"}]
    assert got["mine"] not in json.dumps(card)
    stored = _stored_request(world, got["rid"])
    # Verifier P2-A: the stored call holds the stamp of the record that the ask read, and no file text.
    assert stored["call"]["if_match"]
    plain = request_store.call_digest(
        invoke._door_call(world.pid, "change", "object:invoice.update", payload,
                          if_match=stored["call"]["if_match"]),
        request_store.studio_binding(OWEN, invoke.REQUEST_APP, world.pid))
    assert stored["digest"] == plain
    status, answer = got["spent"]
    assert status == 200, answer
    claimed = _admin(world, "SELECT field_key, name FROM studio_record_files "
                            "WHERE record_id = CAST(:r AS uuid) AND source = 'upload' ORDER BY created_at",
                     r=world.r1)
    assert [{"field": r[0], "name": r[1]} for r in claimed] == [
        {"field": e["field"], "name": e["name"]} for e in card["files"] if e["change"] == "add"]


def test_r8_a_file_of_another_member_or_field_adds_nothing_to_the_card(world, cards) -> None:
    """STU-FILE Q3, slice 9. The card names only a staged upload of the member
    who asks, in the field that the write names. A file of Ben, and a file of
    Owen that the write puts in another field, add no name and no words to the
    title. Each one shows as ``unknown``, a file that the claim refuses, with
    no id. Mutation (2026-12-09): drop the member bind of ``_DESCRIBE_SQL`` ->
    red."""
    async def go() -> dict[str, Any]:
        bens = await _stage(world.a, BEN, world.pid, world.inv, "receipt", name="Ben.pdf")
        other = await _stage(world.a, OWEN, world.pid, world.inv, "pdf", name="Other field.pdf")
        status, asked = await _ask_only(world, OWEN, {"id": world.r2, "data": {
            "receipt": {"id": bens}, "photos": [{"id": other}]}})
        assert status == 202, asked
        async with tenant_session(world.a) as db:
            return await app_requests.read_request(db, org=world.a, member=OWEN,
                                                   request_id=str(asked["request_id"]))

    card = _run(world, go)["card"]
    assert card["title"] == "Change a record of invoice."
    assert card["files"] == [{"field": "receipt", "change": "unknown"},
                             {"field": "photos", "change": "unknown"}]


def test_r8_the_card_names_each_file_that_the_claim_takes_in_any_case_of_the_id(world, cards) -> None:
    """Verifier P1 of slice 9. ``studio_fields._file`` takes an upper-case id
    and stores the canonical one, and the claim binds the canonical id. So the
    card canonicalises each id too. A ``many`` field with one lower-case and one
    upper-case id names both files, and Approve claims exactly those two. Then
    a write that keeps one and takes the other out shows ``keep`` and
    ``remove``, with no id, and the title says "Remove 1 file."
    Mutation (2026-12-09): compare the raw id in ``_ask_files`` -> red."""
    async def go() -> dict[str, Any]:
        one = await _stage(world.a, OWEN, world.pid, world.inv, "photos", name="Front.pdf")
        two = await _stage(world.a, OWEN, world.pid, world.inv, "photos", name="Back.pdf")
        status, asked = await _ask_only(world, OWEN, {"id": world.r1, "data": {
            "photos": [{"id": one}, {"id": two.upper()}]}})
        assert status == 202, asked
        rid = str(asked["request_id"])
        async with tenant_session(world.a) as db:
            seen = await app_requests.read_request(db, org=world.a, member=OWEN, request_id=rid)
            await app_requests.decide(db, org=world.a, member=OWEN, request_id=rid,
                                      decision="approve", idempotency_key=uuid.uuid4().hex)
        invoke._IN_FLIGHT.clear()
        spent = await _delegated(world, OWEN, "change", None, rid)
        status2, asked2 = await _ask_only(world, OWEN, {"id": world.r1, "data": {
            "photos": [{"id": "{" + one.upper() + "}"}]}})
        assert status2 == 202, asked2
        async with tenant_session(world.a) as db:
            later = await app_requests.read_request(db, org=world.a, member=OWEN,
                                                    request_id=str(asked2["request_id"]))
        return {"one": one, "two": two, "seen": seen, "spent": spent, "later": later}

    got = _run(world, go)
    card = got["seen"]["card"]
    assert card["files"] == [{"field": "photos", "change": "add", "name": "Front.pdf"},
                             {"field": "photos", "change": "add", "name": "Back.pdf"}]
    assert card["title"] == (
        f"Change a record of invoice. Attach 2 files (PDF, {invoke.size_words(2 * len(PDF))}).")
    status, answer = got["spent"]
    assert status == 200, answer
    claimed = _admin(world, "SELECT id::text FROM studio_record_files WHERE record_id = CAST(:r AS uuid) "
                            "AND field_key = 'photos' AND source = 'upload'", r=world.r1)
    assert sorted(r[0] for r in claimed) == sorted([got["one"], got["two"]])
    later = got["later"]["card"]
    assert later["files"] == [{"field": "photos", "change": "keep"},
                              {"field": "photos", "change": "remove", "name": "Back.pdf"}]
    assert later["title"] == "Change a record of invoice. Remove 1 file."
    assert got["one"] not in json.dumps(later) and got["two"] not in json.dumps(card)


def test_r8_a_write_between_the_ask_and_approve_refuses_the_spend(world, cards) -> None:
    """Verifier P2-A of slice 9. The card of Owen keeps the one photo that
    record 2 holds. Then a direct update adds Extra.pdf to the field. The
    stored body names only the first photo, so a spend would release Extra.pdf,
    and the sweep would delete its bytes. The stored call holds the stamp of
    the record at the ask, so the spend refuses with 409 ``record_changed`` and
    a plain sentence. Extra.pdf stays claimed and not released, and the field
    keeps both files. Mutation (2026-12-09): drop the ``_record_unmoved`` call
    of ``_run_spend`` -> red."""
    async def go() -> dict[str, Any]:
        first = await _stage(world.a, OWEN, world.pid, world.inv, "photos", name="First.pdf")
        extra = await _stage(world.a, OWEN, world.pid, world.inv, "photos", name="Extra.pdf")
        return {"first": first, "extra": extra}

    ids = _run(world, go)
    held = _write(world, "update", {"photos": [{"id": ids["first"]}]}, rid=world.r2)
    assert not isinstance(held, Exception), held

    async def ask() -> dict[str, Any]:
        status, asked = await _ask_only(world, OWEN, {"id": world.r2, "data": {
            "title": "Two, checked", "photos": [{"id": ids["first"]}]}})
        assert status == 202, asked
        return asked

    asked = _run(world, ask)
    stored = _stored_request(world, str(asked["request_id"]))
    assert stored["call"]["if_match"], stored["call"]
    assert stored["card"]["files"] == [{"field": "photos", "change": "keep"}]
    # The race: a direct write adds a file after the card was made.
    moved = _write(world, "update", {"photos": [{"id": ids["first"]}, {"id": ids["extra"]}]}, rid=world.r2)
    assert not isinstance(moved, Exception), moved

    async def spend() -> tuple[int, Any]:
        rid = str(asked["request_id"])
        async with tenant_session(world.a) as db:
            await app_requests.decide(db, org=world.a, member=OWEN, request_id=rid,
                                      decision="approve", idempotency_key=uuid.uuid4().hex)
        invoke._IN_FLIGHT.clear()
        return await _delegated(world, OWEN, "change", None, rid)

    status, detail = _run(world, spend)
    assert (status, detail["code"]) == (409, "record_changed"), detail
    assert detail["message"] == invoke.RECORD_MOVED_TEXT
    row = _row(world, ids["extra"])
    assert row["record_id"] == world.r2 and row["released_at"] is None
    assert _data(world, world.r2)["photos"] == [{"id": ids["first"]}, {"id": ids["extra"]}]
    assert _data(world, world.r2).get("title") == "Two"


def test_r8_a_card_with_too_many_files_is_refused_with_422(world, cards) -> None:
    """Verifier P3-1 of slice 9. A ``many`` file field with more than
    ``MAX_FILES_PER_FIELD`` ids gets the 422 of the store at the ask, with the
    words of the store, and no card. It was a 500 before. Mutation
    (2026-12-09): drop the cap of ``_ask_files`` -> red."""
    many = [{"id": str(uuid.uuid4())} for _ in range(objects_store.MAX_FILES_PER_FIELD + 1)]

    async def go() -> tuple[int, Any]:
        return await _ask_only(world, OWEN, {"id": world.r1, "data": {"photos": many}})

    status, detail = _run(world, go)
    assert status == 422, detail
    assert detail["code"] == "field_invalid"
    assert detail["fieldErrors"] == [{"field": "photos", "message": (
        f"Field `photos` holds at most {objects_store.MAX_FILES_PER_FIELD} files.")}]
    runs = _admin(world, "SELECT count(*) FROM pm_agent_runs WHERE app = 'studio' AND member_email = :e",
                  e=OWEN.lower())
    assert runs[0][0] == 0


# ── j4. The files of the lines of a save, and a busy store (review of PR 4227) ─


async def _approve(world: Any, email: str, rid: str) -> None:
    async with tenant_session(world.a) as db:
        await app_requests.decide(db, org=world.a, member=email, request_id=rid,
                                  decision="approve", idempotency_key=uuid.uuid4().hex)
    invoke._IN_FLIGHT.clear()


async def _claim_with_a_line(world: Any) -> dict[str, str]:
    """One ``claim`` of Owen with one line, whose ``photos`` hold First.pdf."""
    line_oid = await _oid(world.a, world.pid, "claim_line")
    rid = await _record(world.a, OWEN, world.pid, "claim", {"title": "March"})
    first = await _stage(world.a, OWEN, world.pid, line_oid, "photos", name="First.pdf")
    lid = await _record(world.a, OWEN, world.pid, "claim_line", {
        "claim": {"id": rid}, "what": "Taxi", "photos": [{"id": first}]})
    return {"rid": rid, "lid": lid, "first": first, "line_oid": line_oid}


def test_r8_the_card_names_the_files_of_each_line_and_the_spend_claims_those(world, cards) -> None:
    """Review P2-2 of PR 4227. A save carries its lines (C13), and the claim takes
    the files of each line. Owen asks for a change with a new line that attaches
    Taxi.pdf, and a changed line that swaps First.pdf for Second.pdf. The card
    names each file, with the lines field and the place of the line, and no id.
    The title counts them. The stored call holds the stamp of the record and the
    stamp of the changed line. After Approve, the spend claims exactly those
    files. Mutation (2026-12-10): drop the lines of ``_file_places`` -> red."""
    async def go() -> dict[str, Any]:
        ids = await _claim_with_a_line(world)
        taxi = await _stage(world.a, OWEN, world.pid, ids["line_oid"], "receipt", name="Taxi.pdf")
        second = await _stage(world.a, OWEN, world.pid, ids["line_oid"], "photos", name="Second.pdf")
        invoke._IN_FLIGHT.clear()
        status, asked = await _delegated(world, OWEN, "change_claim", {"id": ids["rid"], "data": {
            "title": "March, checked", "items": [
                {"data": {"what": "Cab", "receipt": {"id": taxi}}},
                {"id": ids["lid"].upper(), "data": {"photos": [{"id": second}]}}]}})
        assert status == 202, asked
        rid = str(asked["request_id"])
        async with tenant_session(world.a) as db:
            seen = await app_requests.read_request(db, org=world.a, member=OWEN, request_id=rid)
        await _approve(world, OWEN, rid)
        spent = await _delegated(world, OWEN, "change_claim", None, rid)
        return {**ids, "taxi": taxi, "second": second, "seen": seen, "spent": spent, "ask": rid}

    got = _run(world, go)
    card = got["seen"]["card"]
    assert card["files"] == [
        {"field": "receipt", "change": "add", "name": "Taxi.pdf", "list": "items", "line": 1},
        {"field": "photos", "change": "add", "name": "Second.pdf", "list": "items", "line": 2},
        {"field": "photos", "change": "remove", "name": "First.pdf", "list": "items", "line": 2}]
    assert card["title"] == ("Change a record of claim. Attach 2 files (PDF, "
                             f"{invoke.size_words(2 * len(PDF))}). Remove 1 file.")
    for fid in (got["taxi"], got["second"], got["first"]):
        assert fid not in json.dumps(card)
    stamps = invoke._stamps(_stored_request(world, got["ask"])["call"]["if_match"])
    assert set(stamps) == {invoke.RECORD_STAMP, got["lid"]}
    status, answer = got["spent"]
    assert status == 200, answer
    assert _row(world, got["second"])["record_id"] == got["lid"]
    assert _row(world, got["taxi"])["record_id"] not in (None, got["lid"])
    assert _row(world, got["first"])["released_at"] is not None


def test_r8_a_line_that_changed_after_the_ask_refuses_the_spend(world, cards) -> None:
    """Review P2-2 of PR 4227. The card keeps the one photo of a line. Then a
    direct update adds Extra.pdf to the line. The record itself did not move. The
    stored body would take Extra.pdf out, so the spend refuses with 409, and
    Extra.pdf stays. Mutation (2026-12-10): drop the lines of ``_record_unmoved``
    -> red."""
    async def ask() -> dict[str, Any]:
        ids = await _claim_with_a_line(world)
        extra = await _stage(world.a, OWEN, world.pid, ids["line_oid"], "photos", name="Extra.pdf")
        invoke._IN_FLIGHT.clear()
        status, asked = await _delegated(world, OWEN, "change_claim", {"id": ids["rid"], "data": {
            "items": [{"id": ids["lid"], "data": {"photos": [{"id": ids["first"]}]}}]}})
        assert status == 202, asked
        return {**ids, "extra": extra, "ask": str(asked["request_id"])}

    got = _run(world, ask)
    assert _stored_request(world, got["ask"])["card"]["files"] == [
        {"field": "photos", "change": "keep", "list": "items", "line": 1}]

    async def move_and_spend() -> tuple[int, Any]:
        async with tenant_session(world.a) as db:
            await objects_store.update_record(
                db, OWEN, got["line_oid"], got["lid"],
                {"photos": [{"id": got["first"]}, {"id": got["extra"]}]},
                package_id=world.pid, viewer=Viewer(OWEN))
        await _approve(world, OWEN, got["ask"])
        return await _delegated(world, OWEN, "change_claim", None, got["ask"])

    status, detail = _run(world, move_and_spend)
    assert (status, detail["code"]) == (409, "record_changed"), detail
    row = _row(world, got["extra"])
    assert row["record_id"] == got["lid"] and row["released_at"] is None


def test_r8_a_line_with_too_many_files_opens_no_card(world, cards) -> None:
    """Review P2-2 of PR 4227. The cap of a ``many`` field binds a line too, and
    the refusal names the line. Mutation (2026-12-10): drop the lines of
    ``_file_places`` -> red."""
    many = [{"id": str(uuid.uuid4())} for _ in range(objects_store.MAX_FILES_PER_FIELD + 1)]

    async def go() -> tuple[int, Any]:
        invoke._IN_FLIGHT.clear()
        return await _delegated(world, OWEN, "add_claim", {"data": {
            "title": "April", "items": [{"data": {"photos": many}}]}})

    status, detail = _run(world, go)
    assert (status, detail["code"]) == (422, "field_invalid"), detail
    assert detail["message"].startswith("Line 1 of `items`:")


def test_r8_a_busy_store_at_the_stamp_check_writes_nothing_and_keeps_the_request(
        world, cards, monkeypatch) -> None:
    """Review P2-1 of PR 4227. ``StoreBusy`` is a subclass of ``ObjectStoreError``.
    A busy store did not compare the stamp, so the spend answers 503 and writes
    nothing. The request stays approved, and the next spend runs. Mutation
    (2026-12-10): drop the ``StoreBusy`` branch of ``_record_unmoved`` -> red."""
    async def ask() -> dict[str, Any]:
        mine = await _stage(world.a, OWEN, world.pid, world.inv, "receipt", name="Busy.pdf")
        status, asked = await _ask_only(world, OWEN, {"id": world.r1, "data": {
            "title": "One, busy", "receipt": {"id": mine}}})
        assert status == 202, asked
        await _approve(world, OWEN, str(asked["request_id"]))
        return {"mine": mine, "ask": str(asked["request_id"])}

    got = _run(world, ask)
    real = objects_store.lock_record

    async def busy(*_a: Any, **_k: Any) -> Any:
        raise objects_store.StoreBusy("busy")

    async def spend() -> tuple[int, Any]:
        invoke._IN_FLIGHT.clear()
        return await _delegated(world, OWEN, "change", None, got["ask"])

    monkeypatch.setattr(objects_store, "lock_record", busy)
    status, detail = _run(world, spend)
    assert (status, detail["code"]) == (503, "store_busy"), detail
    assert _data(world, world.r1)["title"] == "One"
    assert _row(world, got["mine"])["record_id"] is None
    monkeypatch.setattr(objects_store, "lock_record", real)
    status, answer = _run(world, spend)
    assert status == 200, answer
    assert _row(world, got["mine"])["record_id"] == world.r1


# ── k. The serve route for both kinds of row (slice 4) ─────────────────────
#
# CI runs no S3 server, so the bytes come from a fake of the seam: a dict of
# keys. The fake runs the real tenant check of the seam (``check_key``).


@pytest.fixture
def store(monkeypatch) -> dict[str, bytes]:
    """The objects of the fake store, by key."""
    objects: dict[str, bytes] = {}

    async def _chunks(data: bytes) -> Any:
        for i in range(0, len(data), 100):
            yield data[i:i + 100]

    async def _iter_chunks(key: str, *, organization_id: str | None = None) -> Any:
        object_store.check_key(key, organization_id=organization_id)
        if key not in objects:
            raise object_store.ObjectNotFound("no object at that key")
        return _chunks(objects[key])

    monkeypatch.setattr(files.object_store, "iter_chunks", _iter_chunks)
    return objects


@pytest.fixture
def staff(monkeypatch):
    """This test sets no role map. Each viewer of the serve
    route gets the role ``staff``, so the real row rule and hide run."""
    monkeypatch.setattr(files._viewer, "row_viewer",
                        lambda email, *_, **__: Viewer(email, roles=frozenset({"staff"})))


async def _install(world: Any) -> tuple[int, Any]:
    return await _route("install_package", world.a, OWEN, world.pid,
                        payload={"scope": OPS}, grants=PUBLISHER)


async def _publish(world: Any, manifest: dict[str, Any]) -> None:
    assert (await _route("save_draft", world.a, OWEN, world.pid, payload=manifest))[0] == 200
    assert (await _route("publish", world.a, OWEN, world.pid, payload={}))[0] == 200


@pytest.fixture
def installed(world):
    """Owen installs the app for ``ops``, so Ana reads it as a viewer."""
    status, got = _run(world, lambda: _install(world))
    assert status in (200, 201), got
    return world


async def _serve(org: str, email: str, pid: str, rid: str, fid: str,
                 obj: str = "invoice") -> tuple[int, Any, bytes]:
    """The real serve route. A stream is read whole, in this loop."""
    token = bind_tenant(org)
    try:
        resp = await files.get_record_file(pid, obj, rid, fid, user=_user(org, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail, b""
    finally:
        release_tenant(token)
    if isinstance(resp, files.StreamingResponse):
        return 200, resp, b"".join([c async for c in resp.body_iterator])
    return 200, resp, bytes(resp.body)


async def _upload(world: Any, store: dict[str, bytes], key: str, data: bytes = PNG,
                  mime: str = "image/png", name: str = "Receipt 1.png",
                  member: str = OWEN) -> str:
    """Put *data* in the fake store and stage its row, as slice 2 will."""
    object_key = _key(world.a)
    store[object_key] = data
    return await _stage(world.a, member, world.pid, world.inv, key, content=data, mime=mime,
                        name=name, object_key=object_key)


def test_r8_an_upload_row_streams_to_the_owner_with_the_upload_headers(world, store) -> None:
    async def go() -> Any:
        fid = await _upload(world, store, "pdf", PDF, "application/pdf", "Receipt 1.pdf")
        async with tenant_session(world.a) as db:
            assert await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {"pdf": {"id": fid}}, package_id=world.pid,
                viewer=Viewer(OWEN))
        return await _serve(world.a, OWEN, world.pid, world.r1, fid)

    status, resp, body = _run(world, go)
    assert status == 200 and body == PDF
    assert resp.headers["content-disposition"].startswith('attachment; filename="Receipt_1.pdf"')
    assert resp.headers["content-security-policy"] == "sandbox"
    assert resp.headers["content-length"] == str(len(PDF))
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["cache-control"] == "private, no-store"
    assert files._STREAMS_IN_FLIGHT == {}


def _put_field(world: Any, rid: str, key: str, fid: str) -> None:
    """Write *fid* into the field *key* as the admin, with no store: a value
    that the store would refuse."""
    rows = _admin(world, "UPDATE studio_records SET data = data || CAST(:d AS jsonb) "
                         "WHERE id = CAST(:r AS uuid) RETURNING id",
                  d=json.dumps({key: {"id": fid}}), r=rid)
    assert len(rows) == 1


def test_r8_a_staged_row_and_a_released_row_give_404_also_to_the_owner(world, store) -> None:
    """A staged row names no record, and a released row is never served, also
    when a field names its id (a value from raw SQL). Mutation: drop
    ``released_at IS NULL`` from ``_READ_SQL``, and the released case goes
    red."""
    async def setup() -> tuple[str, str, str]:
        staged = await _upload(world, store, "pdf")
        old = await _upload(world, store, "receipt")
        new = await _upload(world, store, "receipt")
        async with tenant_session(world.a) as db:
            for fid in (old, new):
                assert await objects_store.update_record(
                    db, OWEN, world.inv, world.r1, {"receipt": {"id": fid}},
                    package_id=world.pid, viewer=Viewer(OWEN))
        return staged, old, new

    staged, old, new = _run(world, setup)
    assert _row(world, old)["released_at"] is not None
    assert _row(world, new)["released_at"] is None
    _put_field(world, world.r1, "pdf", staged)
    _put_field(world, world.r1, "receipt", old)

    async def go() -> list[Any]:
        return [(await _serve(world.a, OWEN, world.pid, world.r1, staged))[:2],
                (await _serve(world.a, OWEN, world.pid, world.r1, old))[:2]]

    assert _run(world, go) == [(404, NOT_FOUND)] * 2
    assert files._STREAMS_IN_FLIGHT == {}


def test_r8_an_upload_row_follows_the_visible_field_across_publishes(
        world, store, installed, staff) -> None:
    """STU-FILE Q4. An upload row has no version compare. A publish that keeps
    the field visible keeps the file open to Ana. A publish that hides the
    field closes it, and the owner still reads it. Mutation: compare the
    version of an upload row, and the second read goes red."""
    async def go() -> dict[str, Any]:
        fid = await _upload(world, store, "receipt")
        async with tenant_session(world.a) as db:
            assert await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {"receipt": {"id": fid}},
                package_id=world.pid, viewer=Viewer(OWEN))
        out = {"first": (await _serve(world.a, ANA, world.pid, world.r1, fid))[::2]}
        kept = _manifest(world.mid)
        kept["purpose"] = "Keep the receipts, version two."
        await _publish(world, kept)
        assert (await _install(world))[0] in (200, 201)
        out["kept"] = (await _serve(world.a, ANA, world.pid, world.r1, fid))[::2]
        await _publish(world, _manifest(world.mid, hide_receipt=True))
        assert (await _install(world))[0] in (200, 201)
        out["hidden"] = (await _serve(world.a, ANA, world.pid, world.r1, fid))[:2]
        out["owner"] = (await _serve(world.a, OWEN, world.pid, world.r1, fid))[::2]
        return out

    got = _run(world, go)
    assert got["first"] == (200, PNG)
    assert got["kept"] == (200, PNG)
    assert got["hidden"] == (404, NOT_FOUND)
    assert got["owner"] == (200, PNG)


@pytest.fixture
def uploads_on(monkeypatch):
    """The org is on ``STUDIO_FILE_UPLOAD_ORGS``, which the names of files need."""
    monkeypatch.setattr(invoke.flags, "file_upload_allowed", lambda _org: True)


def _shown(world: Any, email: str) -> dict[str, Any]:
    """The real action door: the get of ``r1`` for *email*."""
    where = f"/studio/apps/{world.pid}/actions/show"
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", where)}

    async def go() -> Any:
        invoke._IN_FLIGHT.clear()
        token = bind_tenant(world.a)
        try:
            return await invoke.invoke_action(
                world.pid, "show", user=_user(world.a, email),
                request=_Request({"id": world.r1, "read": True}, headers=headers, path=where))
        finally:
            release_tenant(token)
    return _run(world, go)


def _hold_upload(world: Any, store: dict[str, bytes], key: str, name: str) -> str:
    async def go() -> str:
        fid = await _upload(world, store, key, name=name)
        async with tenant_session(world.a) as db:
            assert await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {key: {"id": fid}}, package_id=world.pid,
                viewer=Viewer(OWEN))
        return fid
    return _run(world, go)


def test_r8_a_read_names_the_files_of_the_record_for_the_owner_and_a_viewer(
        world, store, installed, staff, uploads_on) -> None:
    """Task 6781. The answer names an upload that the member sees. It never names a
    render to a viewer, a released file, or a file of another record. Mutations:
    drop ``f.upload or not installed`` and the viewer case goes red. Drop the
    ``in good`` test of ``shown_files`` and the case of another record goes red."""
    fid = _hold_upload(world, store, "receipt", "Gate photo.png")
    named = {fid: {"name": "Gate photo.png", "mime": "image/png"}}
    pdf = _run(world, lambda: _render(world.a, OWEN, world.pid, world.inv, world.r1, "pdf"))
    _put_field(world, world.r1, "pdf", pdf)
    assert _shown(world, OWEN)["files"] == {**named, pdf: {"name": "pdf.pdf", "mime": "application/pdf"}}
    assert _shown(world, ANA)["files"] == named

    # The other field of the same record names the receipt: the field binds.
    _put_field(world, world.r1, "pdf", fid)
    _put_field(world, world.r1, "receipt", str(uuid.uuid4()))
    assert _shown(world, OWEN)["files"] == {}
    # A released file has no name, also when a field still holds its id.
    _put_field(world, world.r1, "receipt", fid)
    _admin(world, "UPDATE studio_record_files SET released_at = now() WHERE id = CAST(:f AS uuid)", f=fid)
    assert _shown(world, OWEN)["files"] == {}


def test_r8_a_read_names_no_file_that_the_serve_route_refuses(
        world, store, installed, staff, uploads_on) -> None:
    """Task 6781. Ana runs version one. Version two hides nothing, but the serve route
    gives her 404 until she gets it, so the read gives no name. Then version three
    hides the receipt, and she gets no name before and after its install. Mutation:
    drop the live version test of ``_file_names`` and the first case goes red."""
    fid = _hold_upload(world, store, "receipt", "Gate photo.png")
    assert list(_shown(world, ANA)["files"]) == [fid]
    _run(world, lambda: _publish(world, {**_manifest(world.mid), "purpose": "Version two."}))
    assert _run(world, lambda: _serve(world.a, ANA, world.pid, world.r1, fid))[0] == 404
    assert _shown(world, ANA)["files"] == {}
    assert _run(world, lambda: _install(world))[0] in (200, 201)
    assert list(_shown(world, ANA)["files"]) == [fid]
    _run(world, lambda: _publish(world, _manifest(world.mid, hide_receipt=True)))
    assert _run(world, lambda: _serve(world.a, ANA, world.pid, world.r1, fid))[0] == 404
    assert not _shown(world, ANA).get("files")
    assert _run(world, lambda: _install(world))[0] in (200, 201)
    assert not _shown(world, ANA).get("files")
    assert list(_shown(world, OWEN)["files"]) == [fid]


def test_r8_a_read_names_no_file_to_a_viewer_of_a_version_with_no_get(
        world, store, installed, staff, uploads_on, monkeypatch) -> None:
    """Task 6781. The serve route needs a declared ``get``. A save adds one, so only a
    version from before that rule has none, and the patch stands for it. Such a viewer
    gets 404 for the file, and no name. Mutation: drop the ``_get_action`` test of
    ``_file_names``."""
    fid = _hold_upload(world, store, "receipt", "Gate photo.png")
    for module in (files, invoke):
        monkeypatch.setattr(module, "_get_action", lambda *_: None)
    assert _run(world, lambda: _serve(world.a, ANA, world.pid, world.r1, fid))[0] == 404
    assert _shown(world, ANA)["files"] == {}
    assert list(_shown(world, OWEN)["files"]) == [fid]


def test_r8_a_read_has_no_files_key_with_the_upload_flag_off(world, store, uploads_on, monkeypatch) -> None:
    """Task 6781. Flag off: the answer is the answer of before."""
    _hold_upload(world, store, "receipt", "Gate photo.png")
    monkeypatch.setattr(invoke.flags, "file_upload_allowed", lambda _org: False)
    assert "files" not in _shown(world, OWEN)


def test_r8_a_render_row_with_no_source_and_no_version_stays_closed_to_a_viewer(
        world, installed, staff) -> None:
    """A render row from before 673 holds no source and no version. The rule
    of D13c-3 still closes it to each viewer, and the owner reads it."""
    async def go() -> tuple[Any, Any]:
        async with tenant_session(world.a) as db:
            fid = await files_store.put_file(
                db, OWEN, package_id=world.pid, object_id=world.inv, record_id=world.r1,
                field_key="pdf", name="old.pdf", mime="application/pdf", content=PDF,
                app_version=None)
            assert await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {"pdf": {"id": fid}}, package_id=world.pid,
                viewer=Viewer(OWEN))
        _admin(world, "UPDATE studio_record_files SET source = NULL WHERE id = CAST(:f AS uuid)",
               f=fid)
        return ((await _serve(world.a, ANA, world.pid, world.r1, fid))[:2],
                (await _serve(world.a, OWEN, world.pid, world.r1, fid))[::2])

    viewer, owner = _run(world, go)
    assert viewer == (404, NOT_FOUND)
    assert owner == (200, PDF)


def test_r8_a_missing_object_is_the_one_404_and_org_b_reads_nothing(world, store) -> None:
    async def go() -> list[Any]:
        fid = await _upload(world, store, "pdf")
        async with tenant_session(world.a) as db:
            assert await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {"pdf": {"id": fid}}, package_id=world.pid,
                viewer=Viewer(OWEN))
        zed = (await _serve(world.b, ZED, world.pid, world.r1, fid))[:2]
        store.clear()
        return [zed, (await _serve(world.a, OWEN, world.pid, world.r1, fid))[:2]]

    assert _run(world, go) == [(404, NOT_FOUND)] * 2
    assert files._STREAMS_IN_FLIGHT == {}


def test_r8_the_real_seam_off_is_503_files_off_only_after_the_door(world, monkeypatch) -> None:
    """No fake: the real seam, with ``OBJECT_STORE_ENABLED`` off as it ships.
    An upload row that the door serves is 503 ``files_off``. A file that the
    record does not hold is 404, so the 503 tells no one of a file."""
    monkeypatch.setattr(get_settings(), "object_store_enabled", False)
    async def go() -> list[Any]:
        fid = await _stage(world.a, OWEN, world.pid, world.inv, "pdf")
        async with tenant_session(world.a) as db:
            assert await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {"pdf": {"id": fid}}, package_id=world.pid,
                viewer=Viewer(OWEN))
        other = await _stage(world.a, OWEN, world.pid, world.inv, "pdf")
        return [(await _serve(world.a, OWEN, world.pid, world.r1, fid))[:2],
                (await _serve(world.a, OWEN, world.pid, world.r1, other))[:2]]

    off, hidden = _run(world, go)
    assert off[0] == 503 and off[1]["code"] == "files_off"
    assert hidden == (404, NOT_FOUND)
    assert files._STREAMS_IN_FLIGHT == {}


# ── l. The upload route (slice 2) ──────────────────────────────────────────
#
# The real handler, door, locks and SQL. The put is a fake of the seam that
# makes its key with the real ``new_key``, so the tenant check of the seam and
# the CHECKs of the table both bind the key.


class _UploadRequest:
    def __init__(self, data: bytes) -> None:
        self._data, self.headers = data, {"content-length": str(len(data))}

    async def stream(self) -> Any:
        yield self._data


@pytest.fixture
def uploads(world, monkeypatch) -> Any:
    """Uploads open for each org. ``objects`` holds each put, by key. ``on_put``
    is awaited in each put, where no session is open."""
    w = SimpleNamespace(objects={}, on_put=None)
    monkeypatch.setattr(get_settings(), "studio_file_upload_orgs", "*")

    async def _put(app: str, data: bytes, *, content_type: str,
                   organization_id: str | None = None) -> object_store.StoredObject:
        key = object_store.new_key(app, organization_id=organization_id)
        w.objects[key] = data
        if w.on_put is not None:
            await w.on_put()
        return object_store.StoredObject(key, len(data), content_type,
                                         hashlib.sha256(data).hexdigest())

    monkeypatch.setattr(files.object_store, "enabled", lambda: True)
    monkeypatch.setattr(files.object_store, "put_bytes", _put)
    yield w
    assert files._UPLOADS_IN_FLIGHT == {} and files._MEMBER_UPLOADS == {}


async def _send(world: Any, email: str = OWEN, data: bytes = PDF, *, org: str | None = None,
                pid: str | None = None, field: str = "pdf", obj: str = "invoice",
                name: str = "Receipt 1.pdf") -> tuple[int, Any, dict[str, str]]:
    """The real upload route."""
    token = bind_tenant(org or world.a)
    try:
        got = await files.upload_record_file(
            pid or world.pid, obj, _UploadRequest(data), field=field,  # type: ignore[arg-type]
            name=name, user=_user(org or world.a, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail, dict(exc.headers or {})
    finally:
        release_tenant(token)
    return 201, got, {}


def _uploads_of(world: Any, pid: str | None = None) -> list[dict[str, Any]]:
    """The upload rows of ``app_audit``, with the member."""
    rows = _admin(world, "SELECT detail, user_email, organization_id::text FROM app_audit "
                         "WHERE app_id = CAST(:p AS uuid) AND detail->>'op' = 'upload' "
                         "ORDER BY id", p=pid or world.pid)
    return [{**r[0], "user_email": r[1], "org": r[2]} for r in rows]


def _files_of(world: Any, pid: str | None = None) -> int:
    return int(_admin(world, "SELECT count(*) FROM studio_record_files "
                             "WHERE package_id = CAST(:p AS uuid)", p=pid or world.pid)[0][0])


def test_r8_an_upload_stages_a_row_with_its_audit_row_and_a_write_claims_it(
        world, uploads) -> None:
    """The whole path. The row is a staged upload of the member, its key is in
    the prefix of the org, and the audit row counts for the rate."""
    # The session spells the address in capitals, and the audit row does not.
    status, got, _ = _run(world, lambda: _send(world, f" {OWEN.upper()} "))
    assert status == 201, got
    assert got == {"id": got["id"], "name": "Receipt 1.pdf", "mime": "application/pdf",
                   "size_bytes": len(PDF)}
    row = _row(world, got["id"])
    [key] = uploads.objects
    digest = hashlib.sha256(PDF).hexdigest()
    assert row is not None and row["record_id"] is None and row["no_content"] is True
    assert (row["source"], row["object_key"], row["sha256"]) == ("upload", key, digest)
    assert key.startswith(f"{world.a}/studio-files/")
    [audit] = _uploads_of(world)
    assert audit == {"op": "upload", "outcome": "ok", "object": "invoice", "field": "pdf",
                     "file_id": got["id"], "size_bytes": len(PDF), "mime": "application/pdf",
                     "sha256": digest, "key": key.removeprefix(f"{world.a}/studio-files/"),
                     "user_email": OWEN, "org": world.a}

    async def rate() -> Any:
        async with tenant_session(world.a) as db:
            return await files_store.upload_rate(db, f" {OWEN.upper()}", package_id=world.pid)

    assert _run(world, rate) == (1, 1)
    status, _ = _door(world, "change", {"id": world.r1, "data": {"pdf": {"id": got["id"]}}})
    assert status == 200 and _row(world, got["id"])["record_id"] == world.r1


def test_r8_a_refused_upload_commits_its_audit_row_and_writes_no_file_row(
        world, uploads) -> None:
    """Session A and session B. An ``HTTPException`` inside the block would
    roll the audit row back. Mutation: raise inside the session, and this goes
    red."""
    assert _run(world, lambda: _send(world, OWEN, field="title"))[0] == 422
    assert _run(world, lambda: _send(world, OWEN, obj="ticket"))[0] == 403
    assert _run(world, lambda: _send(world, OWEN, b"<svg/>"))[0] == 415
    assert [a["reason"] for a in _uploads_of(world)] == [
        "field_invalid", "not_declared", "file_type"]
    assert uploads.objects == {} and _files_of(world) == 0

    async def change() -> None:
        # The app pauses while the bytes move.
        await asyncio.to_thread(
            _admin, world, "UPDATE apps SET paused_at = now(), paused_by = owner_email "
                           "WHERE id = CAST(:p AS uuid)", p=world.pid)

    uploads.on_put = change
    status, detail, _ = _run(world, lambda: _send(world, OWEN))
    assert (status, detail["code"]) == (423, "package_paused")
    assert len(uploads.objects) == 1 and _files_of(world) == 0
    assert _uploads_of(world)[-1]["reason"] == "package_paused"
    assert all(a["outcome"] != "ok" for a in _uploads_of(world))


def test_r8_a_viewer_and_another_org_upload_nothing(installed, uploads) -> None:
    """Ana reads the app through an install. Zed is in org B. Neither stages a
    file in the app of Owen, and the refused row of Ana holds her address in
    lower case. Zed still uploads to the app of Zed."""
    world = installed
    status, detail, _ = _run(world, lambda: _send(world, ANA))
    assert (status, detail["code"]) == (403, "read_only")
    assert _run(world, lambda: _send(world, ZED, org=world.b))[:2] == (404, "Not found")
    assert uploads.objects == {} and _files_of(world) == 0
    [audit] = _uploads_of(world)
    assert (audit["user_email"], audit["reason"]) == (ANA_LOW, "read_only")
    status, got, _ = _run(world, lambda: _send(world, ZED, org=world.b, pid=world.pid_b))
    assert status == 201, got
    [key] = uploads.objects
    assert key.startswith(f"{world.b}/studio-files/")
    owner = _admin(world, "SELECT organization_id::text FROM studio_record_files "
                          "WHERE id = CAST(:f AS uuid)", f=got["id"])
    assert owner == [(world.b,)]
    assert [a["org"] for a in _uploads_of(world, world.pid_b)] == [world.b]


def _barrier(count: int) -> Callable[[], Awaitable[None]]:
    """Each caller waits until *count* callers are here."""
    here = {"n": 0}
    opened = asyncio.Event()

    async def wait() -> None:
        here["n"] += 1
        if here["n"] >= count:
            opened.set()
        await asyncio.wait_for(opened.wait(), 20)

    return wait


def _slow_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold each session B open after its INSERT, so a second one that takes no
    lock reads the limits before the first one commits."""
    real = files_store.stage_file

    async def _stage_slow(*args: Any, **kw: Any) -> str:
        fid = await real(*args, **kw)
        await asyncio.sleep(0.4)
        return fid

    monkeypatch.setattr(files.files_store, "stage_file", _stage_slow)


@pytest.mark.parametrize(("limit", "code"), [
    ("total", "storage_quota_exhausted"), ("staged", "too_many_staged"),
    ("rate", "upload_rate")])
def test_r8_two_uploads_past_a_limit_give_one_refusal(
        world, uploads, monkeypatch, limit, code) -> None:
    """STU-FILE Q5. The room of the limit is for one file. Both uploads pass
    session A, and the org lock of session B lets one through. Mutation: skip
    ``lock_package``, and both answer 201."""
    async def held() -> int:
        async with tenant_session(world.a) as db:
            return (await files_store.used_bytes(db, OWEN))[0]

    if limit == "total":
        monkeypatch.setattr(files, "ORG_FILE_BYTES", _run(world, held) + len(PDF))
    else:
        monkeypatch.setattr(files, "MAX_STAGED" if limit == "staged" else "UPLOADS_PER_MINUTE", 1)
    _slow_stage(monkeypatch)

    async def go() -> Any:
        uploads.on_put = _barrier(2)
        return await asyncio.gather(_send(world), _send(world))

    got = sorted(_run(world, go), key=lambda g: g[0])
    assert [g[0] for g in got] == [201, 429], got
    assert got[1][1]["code"] == code
    assert len(uploads.objects) == 2, "the refused object waits for the sweep"
    assert _files_of(world) == 1
    assert sorted(a["outcome"] for a in _uploads_of(world)) == ["ok", "refused"]


def test_r8_the_31st_upload_in_a_minute_is_429_also_after_claims_and_replaces(
        world, uploads) -> None:
    """STU-FILE Q5. Each upload is claimed by the same field, so it releases
    the one before it, and a sweep then deletes the released rows. The audit
    rows stay, so the 31st upload is refused. Mutation: count the live rows,
    and this goes red."""
    async def loop() -> list[int]:
        seen = []
        for _ in range(30):
            invoke._IN_FLIGHT.clear()
            status, got, _ = await _send(world)
            seen.append(status)
            async with tenant_session(world.a) as db:
                assert await objects_store.update_record(
                    db, OWEN, world.inv, world.r1, {"pdf": {"id": got["id"]}},
                    package_id=world.pid, viewer=Viewer(OWEN)) is not None
        async with tenant_session(world.a) as db:
            assert await files_store.drop_released(
                db, cutoff=datetime.now(UTC) + timedelta(minutes=1)) == 29
        return seen

    assert _run(world, loop) == [201] * 30
    assert _files_of(world) == 1
    status, detail, headers = _run(world, lambda: _send(world))
    assert (status, detail["code"], headers) == (429, "upload_rate", {"Retry-After": "60"})
    # A refused upload does not count, and the rate is for one package.
    assert _run(world, lambda: _send(world, pid=world.pid2))[0] == 201
    _admin(world, "UPDATE app_audit SET at = at - interval '2 minutes' "
                  "WHERE app_id = CAST(:p AS uuid)", p=world.pid)
    assert _run(world, lambda: _send(world))[0] == 201
    # The day: 31 uploads so far, and 469 more make 500.
    _admin(world, "INSERT INTO app_audit (organization_id, app_id, user_email, kind, detail, at) "
                  "SELECT CAST(:o AS uuid), CAST(:p AS uuid), :e, 'action', "
                  "CAST(:d AS jsonb), now() - interval '2 hours' FROM generate_series(1, 469)",
           o=world.a, p=world.pid, e=OWEN, d=json.dumps({"op": "upload", "outcome": "ok"}))
    status, detail, _ = _run(world, lambda: _send(world))
    assert (status, detail["code"]) == (429, "upload_rate") and "in a day" in detail["message"]


def test_r8_refused_photos_count_toward_the_rate(world, uploads, monkeypatch) -> None:
    """The review of PR 4249. A photo that the encoder refuses writes no file row,
    but its audit row counts. A refusal that never reached the encoder does not.
    Mutation: count only ``ok`` in ``UPLOAD_RATE_SQL``, and the loop never ends."""
    async def refuse(data: bytes) -> Any:
        raise signature_image.SignatureImageError("It may be damaged.", 400)

    monkeypatch.setattr(signature_image, "encode_capture", refuse)
    monkeypatch.setattr(files, "UPLOADS_PER_MINUTE", 3)
    photo = b"\x89PNG\r\n\x1a\n broken"

    async def go() -> list[tuple[int, Any, dict[str, str]]]:
        # An SVG stops at the sniff, so it costs the encoder nothing.
        svgs = [await _send(world, data=b"<svg/>", name="a.svg") for _ in range(3)]
        return svgs + [await _send(world, data=photo, name="a.png") for _ in range(4)]

    got = _run(world, go)
    assert [g[0] for g in got] == [415, 415, 415, 400, 400, 400, 429]
    assert got[-1][1]["code"] == "upload_rate"
    assert [a.get("encoder") for a in _uploads_of(world)] == [None] * 3 + ["ran"] * 3 + [None]
    # The rate is for one package, and a good file of it stops there too.
    assert _run(world, lambda: _send(world))[0] == 429
    assert _run(world, lambda: _send(world, pid=world.pid2))[0] == 201


def test_r8_the_21st_staged_file_is_429_and_an_old_one_does_not_count(world, uploads) -> None:
    async def fill() -> list[str]:
        return [await _stage(world.a, OWEN, world.pid, world.inv) for _ in range(20)]

    ids = _run(world, fill)
    status, detail, _ = _run(world, lambda: _send(world))
    assert (status, detail["code"]) == (429, "too_many_staged")
    _admin(world, "UPDATE studio_record_files SET created_at = now() - interval '49 hours' "
                  "WHERE id = CAST(:f AS uuid)", f=ids[0])
    assert _run(world, lambda: _send(world))[0] == 201


def _waiters(world: Any) -> int:
    """The sessions of this database that wait for a lock now. The scratch server
    holds the databases of other test workers too."""
    return int(_admin(world, "SELECT count(*) FROM pg_stat_activity "
                             "WHERE wait_event_type = 'Lock' "
                             "AND datname = current_database()")[0][0])


def test_r8_an_upload_that_waits_for_the_apps_row_holds_no_org_lock(world, uploads) -> None:
    """The one lock order. The holder plays a package delete: the ``apps`` row
    ``FOR UPDATE``, then the org lock. Session B of the upload starts between
    the two, and it waits at the ``apps`` row. It must hold no org lock there,
    so the holder gets that lock with no wait. Mutation: take the org lock
    first in ``lock_package``, and the try-lock answers false."""
    async def go() -> tuple[bool, Any]:
        ready, go_on = asyncio.Event(), asyncio.Event()

        async def put() -> None:
            ready.set()
            await go_on.wait()

        uploads.on_put = put
        task = asyncio.create_task(_send(world))
        await asyncio.wait_for(ready.wait(), 20)
        async with tenant_session(world.a) as hold:
            assert await packages_store.get_package(hold, OWEN, world.pid, for_update=True)
            go_on.set()
            # The wait of the upload lasts 1 s at most, so look until it waits.
            while not await asyncio.to_thread(_waiters, world):
                assert not task.done(), "the upload never waited for the apps row"
                await asyncio.sleep(0.01)
            got = (await hold.execute(text(objects_store._ORG_LOCK_SQL.replace(
                "pg_advisory_xact_lock", "pg_try_advisory_xact_lock")))).scalar_one()
        return bool(got), await task

    free, (status, detail, headers) = _run(world, go)
    assert free is True
    assert status in (201, 503), detail
    if status == 503:
        assert detail["code"] == "store_busy" and headers["Retry-After"] == "1"


async def _delete_package(world: Any, pid: str) -> tuple[int, Any, dict[str, str]]:
    """The real delete route, with the token of its own preview."""
    token = bind_tenant(world.a)
    response = Response()
    try:
        seen = await packages.delete_preview(package_id=pid, user=_user(world.a, OWEN))
        got = await packages.delete_package(
            package_id=pid, request=_Request({"confirm": seen["confirm"]}), response=response,
            user=_user(world.a, OWEN))
        return response.status_code or 200, got, {}
    except HTTPException as exc:
        return exc.status_code, exc.detail, dict(exc.headers or {})
    finally:
        release_tenant(token)


def test_r8_an_upload_and_a_package_delete_never_deadlock(world, uploads) -> None:
    """Six rounds. Two uploads and a delete of one package at once, on real
    connections, with the delete before the uploads in each second round. A
    racer may get 404 (the package went) or 503 ``store_busy`` (a bounded
    wait). No racer raises 40P01, and no file row outlives its package."""
    async def go() -> list[Any]:
        rounds = []
        for i in range(6):
            pid = await _package(world.a, OWEN, f"stufile{TAG}-race{i}")
            calls = [_send(world, pid=pid), _send(world, pid=pid), _delete_package(world, pid)]
            if i % 2:
                calls.reverse()
            got = await asyncio.gather(*calls, return_exceptions=True)
            if i % 2:
                got.reverse()
            rounds.append((pid, got))
        return rounds

    for pid, (one, two, gone) in _run(world, go):
        for answer, ok in ((one, (201, 404)), (two, (201, 404)), (gone, (200, 202, 409))):
            assert not isinstance(answer, BaseException), repr(answer)
            assert answer[0] in (*ok, 503), answer
            if answer[0] == 503:
                assert answer[1]["code"] == "store_busy" and answer[2].get("Retry-After"), answer
        left = _admin(world, "SELECT count(*) FROM apps WHERE id = CAST(:p AS uuid)", p=pid)
        if left == [(0,)]:
            assert _files_of(world, pid) == 0


# ── m. The upload of a member who does not own the app (SHARE-1f) ──────────

ALL_VERBS = ("get", "list", "create", "update", "delete")


def _shared_manifest(mid: str) -> dict[str, Any]:
    """`bill` has roles. `staff` writes all and does not see `receipt`. `clerk` writes
    the own bills. `memo` is open."""
    grants = [{"role": "staff", "read": "all", "write": "all", "hide": ["receipt"]},
              {"role": "reader", "read": "all"},
              {"role": "clerk", "read": {"where": "who = $me"}, "write": "all"}]
    return {
        "studio": 1, "id": mid, "name": "Bills", "purpose": "Keep the bills.",
        "roles": ["staff", "reader", "clerk"],
        "objects": [
            {"name": "bill", "access": grants, "fields": [
                {"key": "title", "type": "text"}, {"key": "who", "type": "person", "hot": True},
                {"key": "pdf", "type": "file"}, {"key": "receipt", "type": "file"},
                {"key": "passport", "type": "file"}]},
            {"name": "memo", "fields": [
                {"key": "title", "type": "text"}, {"key": "att", "type": "file"}]}],
        "actions": [{"id": f"{o}_{v}", "uses": f"object:{o}.{v}"}
                    for o in ("bill", "memo") for v in ALL_VERBS],
    }


@pytest.fixture
def shared(world, uploads, monkeypatch):
    """Owen shares the app of :func:`_shared_manifest` with ``ops`` at version 1. The
    serve route reads the objects that the upload route put."""
    w = world
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.a)

    async def _iter(key: str, *, organization_id: str | None = None) -> Any:
        object_store.check_key(key, organization_id=organization_id)

        async def chunks() -> Any:
            yield uploads.objects[key]
        return chunks()

    monkeypatch.setattr(files.object_store, "iter_chunks", _iter)
    w.puts, w.smid = uploads, f"stufile{TAG}-shared"

    async def setup() -> None:
        status, got = await _route("create_package", w.a, OWEN, payload=_shared_manifest(w.smid))
        assert status == 200, got
        w.app = str(got["package"]["id"])
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        assert (await _route("install_package", w.a, OWEN, w.app, payload={"scope": OPS},
                             grants=PUBLISHER))[0] in (200, 201)
        w.bill = await _record(w.a, OWEN, w.app, "bill", {"title": "One", "who": ANA_LOW})
        w.memo = await _record(w.a, OWEN, w.app, "memo", {"title": "Memo"})

    _run(w, setup)
    return w


async def _give(w: Any, role_map: Any) -> None:
    from gateway.package_host import store as host_store

    async with tenant_session(w.a) as db:
        found = await host_store.install_at_scope(
            db, app_id=w.app, scope_kind="group", scope_subject=OPS)
        assert found is not None
        await host_store.set_role_map(db, install_id=found.id, role_map=role_map)


async def _up(w: Any, email: str, field: str = "pdf", obj: str = "bill") -> tuple[int, Any]:
    """The real upload route. The answer is the id of the file, or the code."""
    status, got, _ = await _send(w, email, pid=w.app, field=field, obj=obj)
    return status, got["id"] if status == 201 else got["code"]


async def _save(w: Any, email: str, action: str, payload: Any) -> tuple[int, Any]:
    """The real door with the proof of a click of *email*."""
    where = f"/studio/apps/{w.app}/actions/{action}"
    request = _Request(payload, path=where, headers={
        direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", where)})
    token = bind_tenant(w.a)
    try:
        return 200, await invoke.invoke_action(w.app, action, request=request,
                                               user=_user(w.a, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _get_file(w: Any, email: str, rid: str, fid: str, obj: str = "bill",
                    org: str | None = None) -> tuple[int, bytes]:
    return (await _serve(org or w.a, email, w.app, rid, fid, obj))[::2]


def test_r8_a_writer_uploads_attaches_and_opens_and_a_reader_only_opens(shared) -> None:
    w = shared

    async def go() -> dict[str, Any]:
        await _give(w, {"staff": [ANA], "reader": [BEN]})
        _, fid = first = await _up(w, ANA)
        made = await _save(w, ANA, "bill_create", {"data": {"title": "New", "pdf": {"id": fid}}})
        rid = made[1]["record"]["id"]
        out = {"up": first, "made": made, "ana": await _get_file(w, ANA, rid, fid),
               "ben": await _get_file(w, BEN, rid, fid), "ben_up": await _up(w, BEN),
               "zed": await _get_file(w, ZED, rid, fid, org=w.b)}
        await _give(w, {"staff": [ANA]})
        out["no_role"] = await _get_file(w, BEN, rid, fid)
        return out

    got = _run(w, go)
    assert got["up"][0] == 201 and got["made"][0] == 200, got
    assert got["ana"] == got["ben"] == (200, PDF)
    assert got["ben_up"] == (403, "read_only")
    assert got["zed"] == got["no_role"] == (404, b"")
    [row, refused] = _uploads_of(w, w.app)
    assert (row["user_email"], row["outcome"], row["org"]) == (ANA_LOW, "ok", w.a)
    assert (refused["user_email"], refused["reason"]) == (BEN, "read_only")


def test_r8_an_upload_to_a_closed_a_newer_or_a_no_file_field_is_refused(shared) -> None:
    """`receipt` is hidden from the writer. A manifest gives a file field no level, so
    raw SQL gives `passport` one, and the scope still closes it. A field of version 2, a text field and an unknown field get one text. Mutations:
    drop the ``closed_keys`` check, or read the types of the stored object."""
    w = shared

    async def go() -> dict[str, Any]:
        await _give(w, {"staff": [ANA], "clerk": [BEN]})
        doc = _shared_manifest(w.smid)
        doc["objects"][0]["fields"].append({"key": "extra", "type": "file"})
        assert (await _route("save_draft", w.a, OWEN, w.app, payload=doc))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        _admin(w, "UPDATE studio_object_fields SET spec = spec || "
                  "'{\"sensitivity\": \"restricted\"}' WHERE key = 'passport' AND object_id IN "
                  "(SELECT id FROM studio_objects WHERE package_id = CAST(:p AS uuid))", p=w.app)
        out: dict[str, Any] = {k: (await _send(w, ANA, pid=w.app, obj="bill", field=k))[:2]
                               for k in ("receipt", "passport", "extra", "title", "ghost")}
        out["memo"] = await _up(w, ANA, "att", "memo")
        out["right"] = await _up(w, BEN, "receipt")
        out["owner"] = await _up(w, OWEN, "extra")
        return out

    got = _run(w, go)
    for key in ("receipt", "passport"):
        assert got[key][0] == 422 and got[key][1]["code"] == "access_denied", got[key]
    for key in ("extra", "title", "ghost"):
        assert got[key][0] == 422 and got[key][1]["code"] == "field_invalid"
        assert got[key][1]["message"] == files.UPLOAD_FIELD_TEXT.format(key=key)
    # An open object takes a write of `+editor` only.
    assert got["memo"] == (403, "read_only")
    assert got["right"][0] == got["owner"][0] == 201
    assert _files_of(w, w.app) == len(w.puts.objects) == 2


def test_r8_an_editor_attaches_to_an_open_object_only(shared) -> None:
    w = shared

    async def go() -> list[Any]:
        await _give(w, {"+editor": [ANA]})
        up = await _up(w, ANA, "att", "memo")
        saved = await _save(w, ANA, "memo_update", {"id": w.memo, "data": {"att": {"id": up[1]}}})
        return [await _up(w, ANA), up[0], saved[0], await _get_file(w, ANA, w.memo, up[1], "memo")]

    assert _run(w, go) == [(403, "read_only"), 201, 200, (200, PDF)]


def test_r8_no_member_reads_or_attaches_the_file_of_another_member(shared) -> None:
    """Ana and Ben each write only their own bills. Ben learns the id of a file of Ana.
    Mutation: drop ``created_by`` from ``_CLAIM_SQL``, and this goes red."""
    w = shared

    async def go() -> dict[str, Any]:
        await _give(w, {"clerk": [ANA, BEN]})
        mine = await _save(w, BEN, "bill_create", {"data": {"title": "Ben", "who": BEN}})
        rid = mine[1]["record"]["id"]
        _, fid = await _up(w, ANA)

        async def tries() -> list[Any]:
            put = await _save(w, BEN, "bill_update", {"id": rid, "data": {"pdf": {"id": fid}}})
            new = await _save(w, BEN, "bill_create", {"data": {"who": BEN, "pdf": {"id": fid}}})
            return [put[0], new[0], put[1]["message"], *[
                await _get_file(w, BEN, r, fid) for r in (rid, w.bill)]]

        orphan = await tries()
        ana_orphan = await _get_file(w, ANA, w.bill, fid)
        done = await _save(w, ANA, "bill_update", {"id": w.bill, "data": {"pdf": {"id": fid}}})
        return {"orphan": orphan, "ana_orphan": ana_orphan, "done": done[0],
                "held": await tries(), "ana": await _get_file(w, ANA, w.bill, fid)}

    got = _run(w, go)
    no = [422, 422, NOT_CLAIMED.format(key="pdf"), (404, b""), (404, b"")]
    assert got["orphan"] == got["held"] == no
    assert got["ana_orphan"] == (404, b"") and got["done"] == 200 and got["ana"] == (200, PDF)


def test_r8_a_role_that_goes_during_the_upload_stops_it(shared) -> None:
    """Session B runs the door again. Then version 2 changes the access, and the
    upload answers 409, as the door does. With the flag off, it is as before."""
    w = shared

    async def drop() -> None:
        await _give(w, None)

    async def go() -> dict[str, Any]:
        await _give(w, {"staff": [ANA]})
        w.puts.on_put = drop
        out: dict[str, Any] = {"gone": await _up(w, ANA)}
        w.puts.on_put = None
        await _give(w, {"staff": [ANA]})
        doc = _shared_manifest(w.smid)
        doc["objects"][0]["access"][0]["hide"] = ["receipt", "pdf"]
        assert (await _route("save_draft", w.a, OWEN, w.app, payload=doc))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        out["changed"] = await _up(w, ANA)
        get_settings().studio_app_roles_orgs = w.b
        out["off"] = await _up(w, ANA)
        return out

    got = _run(w, go)
    assert got == {"gone": (403, "read_only"), "changed": (409, "app_changed"),
                   "off": (403, "read_only")}
    assert _files_of(w, w.app) == 0


def test_r8_an_upload_opens_at_an_older_version_and_a_render_does_not(shared, monkeypatch) -> None:
    """A group install stays at version 1. The member can still write, so the file that
    the member attached opens. A render of either version stays shut, and with the flag
    off each file stays shut as before. Mutation: drop the version compare of a render."""
    w = shared

    async def go() -> dict[str, Any]:
        await _give(w, {"staff": [ANA]})
        doc = _shared_manifest(w.smid)
        doc["purpose"] = "Version two."
        assert (await _route("save_draft", w.a, OWEN, w.app, payload=doc))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        _, fid = await _up(w, ANA)
        saved = await _save(w, ANA, "bill_update", {"id": w.bill, "data": {"pdf": {"id": fid}}})
        out: dict[str, Any] = {"saved": saved[0], "own": await _get_file(w, ANA, w.bill, fid)}
        _, att = await _up(w, OWEN, "att", "memo")
        await _save(w, OWEN, "memo_update", {"id": w.memo, "data": {"att": {"id": att}}})
        out["memo"] = await _get_file(w, ANA, w.memo, att, "memo")
        with monkeypatch.context() as m:
            m.setattr(get_settings(), "studio_app_roles_orgs", "")
            out["off"] = await _get_file(w, ANA, w.memo, att, "memo")
        oid = await _oid(w.a, w.app, "bill")
        for version in (1, 2):
            rid = await _record(w.a, OWEN, w.app, "bill", {"title": "R"})
            async with tenant_session(w.a) as db:
                made = await files_store.put_file(
                    db, OWEN, package_id=w.app, object_id=oid, record_id=rid, field_key="pdf",
                    name="r.pdf", mime="application/pdf", content=PDF, app_version=version)
                assert await objects_store.update_record(
                    db, OWEN, oid, rid, {"pdf": {"id": made}}, package_id=w.app,
                    viewer=Viewer(OWEN))
            out[version] = await _get_file(w, ANA, rid, made)
        return out

    got = _run(w, go)
    assert got["saved"] == 200 and got["own"] == got["memo"] == (200, PDF)
    assert got["off"] == got[1] == got[2] == (404, b"")


def _member_room(w: Any, monkeypatch: Any, room: int, email: str = ANA) -> None:
    """The byte limit of one member is what *email* holds now, and *room* more. The
    limit of the org stays far away."""
    async def held() -> int:
        async with tenant_session(w.a) as db:
            return (await files_store.used_bytes(db, email))[1]

    limit = _run(w, held) + room
    monkeypatch.setattr(files, "ORG_FILE_BYTES", limit * 1_000_000)
    monkeypatch.setattr(files, "MEMBER_FILE_SHARE", 1_000_000)


def test_r8_the_byte_limit_of_a_member_who_does_not_own_the_app(shared, monkeypatch) -> None:
    """At the limit, then one byte over. The staged file of another app and the
    attached file count. Ben, Owen (the owner) and org B are not affected.
    Mutations: drop the test of ``shared``, or drop the member from
    ``_USED_BYTES_SQL``, or count the staged rows only."""
    w = shared

    async def first() -> None:
        await _give(w, {"staff": [ANA, BEN]})
        await _stage(w.a, ANA, w.pid, w.inv)
        _, fid = await _up(w, ANA)
        assert (await _save(w, ANA, "bill_update", {
            "id": w.bill, "data": {"pdf": {"id": fid}}}))[0] == 200

    _run(w, first)
    _member_room(w, monkeypatch, 3 * len(PDF) - 1, email=ZED)  # Zed holds nothing in org A
    assert _run(w, lambda: _send(w, ANA, pid=w.app, obj="bill"))[0] == 429
    _member_room(w, monkeypatch, len(PDF) - 1)
    puts = len(w.puts.objects)
    status, got, _ = _run(w, lambda: _send(w, ANA, pid=w.app, obj="bill"))
    assert (status, got) == (429, {"code": "storage_quota_exhausted",
                                   "message": files.MEMBER_QUOTA_TEXT})
    assert len(w.puts.objects) == puts, "the refused file was put"
    _member_room(w, monkeypatch, len(PDF))
    assert _run(w, lambda: _up(w, ANA))[0] == 201
    assert _run(w, lambda: _up(w, ANA)) == (429, "storage_quota_exhausted")
    assert _run(w, lambda: _up(w, BEN))[0] == 201

    async def owner() -> list[int]:
        # Owen passes the limit of a member in the own app.
        return [(await _up(w, OWEN))[0] for _ in range(5)] + [
            (await _send(w, ZED, org=w.b, pid=w.pid_b))[0] for _ in range(5)]

    assert _run(w, owner) == [201] * 10


def test_r8_the_bytes_of_the_address_in_another_org_do_not_count(shared, monkeypatch) -> None:
    """The same address holds files in org B. Mutation: none in the application, for
    the policy of the table holds too. It guards both."""
    w = shared
    _run(w, lambda: _give(w, {"staff": [ANA]}))
    _member_room(w, monkeypatch, len(PDF))
    _run(w, lambda: _stage(w.b, ANA, w.pid_b, w.inv_b))
    assert _run(w, lambda: _up(w, ANA))[0] == 201


def test_r8_two_uploads_past_the_limit_of_a_member_give_one_refusal(
        shared, monkeypatch) -> None:
    """Both uploads pass session A, and the org lock of session B lets one through.
    Mutation: drop ``shared`` from the call in ``_stage``, and both answer 201."""
    w = shared
    _run(w, lambda: _give(w, {"staff": [ANA]}))
    _member_room(w, monkeypatch, len(PDF))
    _slow_stage(monkeypatch)

    async def go() -> Any:
        w.puts.on_put = _barrier(2)
        return await asyncio.gather(_up(w, ANA), _up(w, ANA))

    got = sorted(_run(w, go), key=lambda g: g[0])
    assert got[0][0] == 201 and got[1] == (429, "storage_quota_exhausted"), got
    assert _files_of(w, w.app) == 1


def test_r8_an_app_that_reads_core_records_takes_no_upload(shared, monkeypatch) -> None:
    """BRAIN-8a: the door saves nothing for a viewer of such an app, so no write
    claims the file. Mutation: ``may_write`` for ``may_save`` in ``_may_upload``."""
    w = shared
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", w.a)

    async def go() -> list[Any]:
        await _give(w, {"staff": [ANA], "+editor": [ANA]})
        out = [(await _up(w, ANA))[0]]
        doc = _shared_manifest(w.smid)
        doc["actions"].append({"id": "deals", "uses": "crm.list_deals"})
        assert (await _route("save_draft", w.a, OWEN, w.app, payload=doc))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        moved = await _route("install_package", w.a, OWEN, w.app, payload={"scope": OPS},
                             grants=PUBLISHER)
        assert moved[0] in (200, 201), moved
        save = await _save(w, ANA, "bill_create", {"data": {"title": "x"}})
        out += [save[0], await _up(w, ANA), await _up(w, ANA, "att", "memo"),
                (await _up(w, OWEN))[0]]
        # BRAIN-8b: a version with no core read does not open the upload again.
        assert (await _route("save_draft", w.a, OWEN, w.app,
                             payload=_shared_manifest(w.smid)))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        moved = await _route("install_package", w.a, OWEN, w.app, payload={"scope": OPS},
                             grants=PUBLISHER)
        assert moved[0] in (200, 201), moved
        save = await _save(w, ANA, "bill_create", {"data": {"title": "x"}})
        return [*out, save[0], await _up(w, ANA)]

    assert _run(w, go) == [201, 403, (403, "read_only"), (403, "read_only"), 201,
                           403, (403, "read_only")]


async def _exporter(w: Any) -> str:
    """BRAIN-9b. A second app of Owen, installed for nobody. It exports one object."""
    status, got = await _route("create_package", w.a, OWEN, payload={
        "studio": 1, "id": f"stufile{TAG}-stock", "name": "Stock", "purpose": "Count the items.",
        "objects": [{"name": "item", "fields": [{"key": "title", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:item.list"}],
        "exports": [{"object": "item", "fields": ["title"]}]})
    assert status == 200, got
    pid = str(got["package"]["id"])
    assert (await _route("publish", w.a, OWEN, pid, payload={}))[0] == 200
    return pid


def test_r8_an_app_that_reads_an_export_takes_no_upload(shared, monkeypatch) -> None:
    """BRAIN-9b: the twin of the case above, for a read of another app. The owner still
    uploads. Mutation: ``studio_manifest.reads_core`` counts no ``app_export`` read
    (``_reads_export`` answers False) -> red, because Ana uploads and saves."""
    w = shared
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", w.a)

    async def go() -> list[Any]:
        await _give(w, {"staff": [ANA], "+editor": [ANA]})
        out = [(await _up(w, ANA))[0]]
        doc = _shared_manifest(w.smid)
        doc["actions"].append({"id": "stock", "uses": f"app:{await _exporter(w)}.item.list"})
        assert (await _route("save_draft", w.a, OWEN, w.app, payload=doc))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        moved = await _route("install_package", w.a, OWEN, w.app, payload={"scope": OPS},
                             grants=PUBLISHER)
        assert moved[0] in (200, 201), moved
        save = await _save(w, ANA, "bill_create", {"data": {"title": "x"}})
        return [*out, save[0], await _up(w, ANA), await _up(w, ANA, "att", "memo"),
                (await _up(w, OWEN))[0]]

    assert _run(w, go) == [201, 403, (403, "read_only"), (403, "read_only"), 201]


def test_r8_an_approved_org_account_opens_the_own_file_only_with_the_flag_on(
        shared, monkeypatch) -> None:
    """The app needs an org account, and an admin approved it for this version. The
    member uploads, saves and opens the file. With the flag off the file of a shared
    record stays 404, as before SHARE-1f. Mutations: drop ``install`` from the call
    in ``_read``, or pass it with the flag off."""
    from tests.unit._studio_approval import approve_live
    from tests.unit.test_studio_connections_whose_r8 import _approve_account, _connect

    w, name = shared, f"mcp:bills-{TAG}"

    async def setup() -> None:
        doc = {**_shared_manifest(w.smid), "connections": [{"name": name, "as": "org"}]}
        assert (await _route("save_draft", w.a, OWEN, w.app, payload=doc))[0] == 200
        assert (await _route("publish", w.a, OWEN, w.app, payload={}))[0] == 200
        await approve_live(w.a, OWEN, w.app, BEN)
        status, got = await _route("install_package", w.a, OWEN, w.app,
                                   payload={"scope": "org"}, grants=PUBLISHER)
        assert status in (200, 201), got
        status, got = await _route("set_install_roles", w.a, OWEN, w.app, payload={
            "scope": "org", "role_map": {"staff": [ANA], "+editor": [ANA]}}, grants=PUBLISHER)
        assert status == 200, got

    async def opened() -> list[Any]:
        up = await _up(w, ANA)
        saved = await _save(w, ANA, "bill_update", {"id": w.bill, "data": {"pdf": {"id": up[1]}}})
        w.fid = up[1]
        _, att = await _up(w, ANA, "att", "memo")
        w.att = att
        memo = await _save(w, ANA, "memo_update", {"id": w.memo, "data": {"att": {"id": att}}})
        return [up[0], saved[0], memo[0], await _get_file(w, ANA, w.bill, w.fid),
                await _get_file(w, ANA, w.memo, att, "memo")]

    try:
        _run(w, setup)
        _connect(w, w.a, provider=name)
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", w.a)
        assert _run(w, lambda: _up(w, ANA)) == (409, "needs_connection")
        assert _run(w, lambda: _approve_account(w, w.a, w.app, 2, provider=name, who=BEN))[0] == 200
        assert _run(w, opened) == [201, 200, 200, (200, PDF), (200, PDF)]
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "")
        assert _run(w, lambda: _get_file(w, ANA, w.memo, w.att, "memo")) == (404, b"")
        # The need alone hides it: with the gate off, the member opens the open object.
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
        assert _run(w, lambda: _get_file(w, ANA, w.memo, w.att, "memo")) == (200, PDF)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.a)
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", w.a)
        _admin(w, "DELETE FROM integration_connections WHERE provider = :p", p=name)
        assert _run(w, lambda: _get_file(w, ANA, w.bill, w.fid)) == (404, b"")
    finally:
        _admin(w, "DELETE FROM integration_connections WHERE provider = :p", p=name)
