"""WS-STU STU-FILE — a member upload in a Studio file field, on a real database (R8).

Row: ``project-docs/specs/ai_studio_rows/STU-FILE.md``. Code:
``gateway/studio/files_store.py`` (slice 1), ``gateway/studio/objects_store.py``
(``_apply_write``, the claim and the release, slice 3) and
``gateway/routes/studio/files.py`` (the serve route, slice 4), over the
migrations that add the upload columns and the rate index (660 and 661 at
build), found by CONTENT, never by number (R1). The hermetic twins are
``tests/unit/test_studio_record_files.py`` and
``tests/unit/test_studio_file_field_check.py``.

Each case runs on a phase-4 promoted scratch database, as the app role with
NOBYPASSRLS, so FORCE RLS binds each statement. Org A has Owen (the owner of
the packages), Ana and Ben. Org B has Zed. The upload route (slice 2) is not
built, so a staged row comes from ``files_store.stage_file`` directly, with a
key in the shape of the store and no put. The serve cases of slice 4 read the
bytes from a fake of the seam (``object_store.iter_chunks``), because no CI
job runs a real S3 server (row: "Which fence runs where").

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

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException, Response
from gateway.routes.studio import packages
from gateway.studio import files_store, objects_store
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
#: Bytes with NUL and high bytes, so a text path would break them.
PDF = b"%PDF-1.4\n\x00\xff\xfe binary \x80" + bytes(range(256)) * 20 + b"\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x01\xfe\xff" * 40


def _manifest(mid: str, *, hide_receipt: bool = False) -> dict[str, Any]:
    """Three objects. ``invoice`` holds one file field, a ``many`` file field and
    a second file field. ``log`` is append-only. The role ``staff`` hides
    ``receipt`` when *hide_receipt*."""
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
        ],
        "actions": [{"id": "show", "uses": "object:invoice.get"},
                    {"id": "add", "uses": "object:invoice.create"},
                    {"id": "change", "uses": "object:invoice.update"},
                    {"id": "write_log", "uses": "object:log.create"}],
    }


def _user(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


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
                 payload: Any = None, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    handler = getattr(packages, route)
    if route == "install_package":
        from tests.unit._install_consent import with_consent

        # J6b-1: the hash of the live consent, as a client that read it sends.
        payload = await with_consent(org, email, pid, payload)
    kwargs: dict[str, Any] = {"user": _user(org, email, grants)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish", "install_package"):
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
        w.rz = await _record(w.b, ZED, w.pid_b, "invoice", {"title": "Org B"})

    _run(w, setup)
    yield w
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
    """STU-FILE Q4. Each CHECK of 660 refuses its row, as the admin, so RLS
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
            # A NULL source is a render from before 660, so it fails closed.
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
            out["bytes"] = await files_store.org_bytes(db)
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
                    await files_store.org_bytes(db))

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
                    await files_store.staged_count(db, BEN), await files_store.org_bytes(db))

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
                {"pid": pid, "me": ANA, "ago": ago, "org": world.a,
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
                {"pid": world.pid, "me": ANA})).all())
            await db.execute(text("SET LOCAL plan_cache_mode = force_generic_plan"))
            await db.execute(text(
                f"PREPARE stufile_rate(text, text) AS {_generic(files_store.UPLOAD_RATE_SQL)}"))
            generic = "\n".join(str(r[0]) for r in (await db.execute(text(
                f"EXPLAIN EXECUTE stufile_rate('{world.pid}', '{ANA}')"))).all())
            await db.execute(text("DEALLOCATE stufile_rate"))
        async with tenant_session(world.b) as db:
            org_b = await files_store.upload_rate(db, ANA, package_id=world.pid)
        return counts, other, custom, generic, org_b

    counts, other, custom, generic, org_b = _run(world, go)
    assert counts == (1, 3)
    assert other == (0, 0) and org_b == (0, 0)
    assert "studio_upload_rate_idx" in custom, custom
    assert "studio_upload_rate_idx" in generic, generic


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
