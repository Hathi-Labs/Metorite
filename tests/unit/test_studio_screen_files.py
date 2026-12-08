"""STU-CF-R3 D, the hermetic half: ``cc.files.upload`` of a custom screen (task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-D. Code:
``gateway/routes/studio/screen_files.py``. The R8 half, on a real Postgres, is
``test_studio_screen_files_r8.py``. The click guard of the page is in
``ccBridge.test.ts`` (``cc.files.upload (STU-CF-R3 D)``).

The real route runs on the fake session of ``test_studio_action_door.py``. The
real ``invoke._check`` and ``invoke._do_object_write`` run. The store reads,
``apply_writes``, ``put_file``, ``drop_replaced`` and the live version are
fakes that log each call, so the order of the SAVEPOINT shows in ``w.log``.
This file proves:

- with ``STUDIO_SCREEN_SDK_ORGS`` off, the route is 404 and opens no session;
- with no proof of the BFF, the route is 403 and opens no session;
- a viewer of an install gets 403 ``read_only`` and reads no body byte;
- a field that is not one ``file`` field is 422 ``field_invalid``;
- a file of 11 MB is 413 BEFORE the full read: the stream raises past
  ``MAX_FILE_BYTES + 1`` bytes, and a ``Content-Length`` over the cap is 413
  with no read at all;
- the type comes from the magic bytes: a ``.exe`` named ``.png`` is 422, and a
  PDF, a PNG and a JPEG each pass with the type that their bytes name;
- the name rules, and an empty file;
- an org, a member or a package in the query is 422, and the member of the
  write is the session member;
- the audit row holds no byte and no name of the file.

**The mutations (R7).** Each one ran alone on 2026-12-08, restored from a copy
and confirmed with ``cmp``. The report of the slice names the red tests.

* F1. ``_steps``: drop the ``sniff`` check (store each file as a PDF).
* F2. ``read_capped``: read the whole stream, then check the size.
* F3. ``_store``: put the file row before ``db.begin_nested()``.
* F4. ``screen_files``: drop the flag check.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, direct_proof, get_current_user
from acb_common import get_settings
from acb_common.studio_fields import FieldSpec
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.package_host import viewer as _viewer
from gateway.routes.studio import actions, invoke, screen_files
from gateway.studio import files_store, objects_store

from tests.unit.test_studio_action_door import (  # noqa: F401
    ANA,
    MANIFEST,
    NOW,
    ORG,
    OTHER,
    _package,
    world,
)

DIRECT_KEY = "screen-files-direct-key-" + "k" * 30
MAX = files_store.MAX_FILE_BYTES

PDF = b"%PDF-1.7\n\x00\xff binary \x80" + b"x" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
EXE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64
#: A marker in the bytes of each file, so a test can look for it in the audit.
SECRET = b"SECRET-BYTES-OF-THE-FILE"

FILE_MANIFEST: dict[str, Any] = {
    **MANIFEST,
    "objects": [{"name": "visit", "fields": [
        {"key": "site", "type": "text"}, {"key": "notes", "type": "text"},
        {"key": "pdf", "type": "file"}, {"key": "pics", "type": "file", "many": True}]}],
}
NO_UPDATE_MANIFEST: dict[str, Any] = {
    **FILE_MANIFEST,
    "actions": [a for a in FILE_MANIFEST["actions"] if a["uses"] != "object:visit.update"],
}
SET_UPDATE_MANIFEST: dict[str, Any] = {
    **NO_UPDATE_MANIFEST,
    "actions": [*NO_UPDATE_MANIFEST["actions"],
                {"id": "approve", "uses": "object:visit.update", "set": {"notes": "Approved"}}],
}

_FIELDS = (FieldSpec(key="site", type="text"), FieldSpec(key="notes", type="text"),
           FieldSpec(key="pdf", type="file"), FieldSpec(key="pics", type="file", many=True))


@pytest.fixture
def fw(world, monkeypatch):  # noqa: F811, C901
    """The world, with the screen SDK on, a usable direct key, one object with
    a file field, and fakes of the store that log each call."""
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    w = world
    w.puts, w.drops, w.writes, w.rows_in, w.rows_bound, w.events = [], [], [], [], [], []
    w.write_raises, w.live, w.recs, w.objs = None, 3, {}, {}

    def _obj(pid: str) -> objects_store.StudioObject:
        return objects_store.StudioObject(
            id=w.objs.setdefault(pid, str(uuid.uuid4())), package_id=pid, name="visit",
            label=None, created_by=ANA, created_at=NOW, updated_at=NOW, fields=_FIELDS)

    async def _get_object(db, name, *, package_id):
        w.log.append("object")
        pkg = w.packages.get(package_id)
        if name != "visit" or pkg is None or pkg["org"] != db.org:
            return None
        return _obj(package_id)

    def _rec(db, rid):
        found = w.recs.get(rid)
        if found is None or found[0] != db.org:
            return None
        return objects_store.Record(rid, found[1], {"site": "Plant 4"}, ANA, ANA, NOW, NOW)

    async def _get_record(db, object_id, record_id, *, package_id, viewer, budget_s=None):
        w.log.append("record")
        return _rec(db, record_id)

    async def _lock_record(db, object_id, record_id, *, package_id, viewer, updated_at):
        w.log.append("lock")
        return _rec(db, record_id)

    async def _live(db, *, app_id):
        w.log.append("live")
        return None if w.live is None else SimpleNamespace(version=w.live)

    async def _put(db, member, **kw):
        w.log.append("put_file")
        w.puts.append({"member": member, **kw})
        return str(uuid.uuid4())

    async def _drop(db, **kw):
        w.log.append("drop")
        w.drops.append(kw)
        return 1

    async def _apply(db, actor, *, package_id, writes, viewer, via=None):
        w.log.append("write")
        w.writes.append({"actor": actor, "writes": list(writes), "viewer": viewer})
        if w.write_raises is not None:
            raise w.write_raises
        return [objects_store.Record(str(s.record_id), s.object_id, dict(s.data or {}), actor,
                                     actor, NOW, NOW) for s in writes]

    async def _audit_in(db, **kw):
        w.log.append("audit_in")
        w.rows_in.append(kw)

    async def _audit_bound(**kw):
        w.log.append("audit_bound")
        w.rows_bound.append(kw)

    async def _emit(event_type, payload, link=None):
        w.events.append((event_type, payload))

    monkeypatch.setattr(objects_store, "get_object_by_name", _get_object)
    monkeypatch.setattr(objects_store, "get_record", _get_record)
    monkeypatch.setattr(objects_store, "lock_record", _lock_record)
    monkeypatch.setattr(objects_store, "apply_writes", _apply)
    monkeypatch.setattr(files_store, "put_file", _put)
    monkeypatch.setattr(files_store, "drop_replaced", _drop)
    monkeypatch.setattr(screen_files._resolve, "live_version", _live)
    monkeypatch.setattr(screen_files, "_tenant_session", invoke._tenant_session)
    monkeypatch.setattr(screen_files, "record_app_audit_in", _audit_in)
    monkeypatch.setattr(screen_files, "record_app_audit_bound", _audit_bound)
    monkeypatch.setattr(screen_files, "emit_record_event", _emit)
    invoke._IN_FLIGHT.clear()
    yield w
    invoke._IN_FLIGHT.clear()


def _setup(w: Any, manifest: dict[str, Any] | None = None, org: str = ORG) -> tuple[str, str]:
    """A package of Ana with the file object, and one record in *org*."""
    pid = _package(w, org=org, manifest=manifest or FILE_MANIFEST)
    rid = str(uuid.uuid4())
    w.recs[rid] = (org, "visit")
    return pid, rid


def _path(pid: str) -> str:
    return f"/studio/apps/{pid}/screen/files"


def _client(w: Any, org: str = ORG, email: str = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        w.org = org
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=org)

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


def _query(rid: str, field: str = "pdf", name: str = "Plan.pdf", **extra: str) -> dict[str, str]:
    return {"object": "visit", "id": rid, "field": field, "name": name, **extra}


def _post(w: Any, pid: str, content: bytes, query: dict[str, str], *, signed: bool = True,
          email: str = ANA, org: str = ORG) -> Any:
    headers = {"Content-Type": "application/octet-stream"}
    if signed:
        headers[direct_proof.HEADER] = direct_proof.sign(DIRECT_KEY, email, "POST", _path(pid))
    return _client(w, org, email).post(_path(pid), params=query, content=content, headers=headers)


class _Stream:
    """A request that the route reads directly: the proof, the query and a
    stream of chunks. The stream RAISES when the route asks for a chunk after
    *stop_after* bytes went out, so a full read fails loud."""

    def __init__(self, pid: str, query: dict[str, str], *, chunk: int = 1 << 20,
                 total: int = 11_000_000, stop_after: int | None = None,
                 length: int | None = None, email: str = ANA) -> None:
        self.method = "POST"
        self.url = SimpleNamespace(path=_path(pid))
        self.headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST",
                                                               _path(pid))}
        if length is not None:
            self.headers["content-length"] = str(length)
        self.query_params = dict(query)
        self._chunk, self._total, self._stop = chunk, total, stop_after
        self.sent = 0
        self.reads = 0

    async def stream(self) -> Any:
        self.reads += 1
        head = PDF
        while self.sent < self._total:
            if self._stop is not None and self.sent > self._stop:
                raise AssertionError("the route read past the cap")
            size = min(self._chunk, self._total - self.sent)
            piece = (head + b"x" * size)[:size] if self.sent == 0 else b"x" * size
            self.sent += size
            yield piece


def _direct(w: Any, pid: str, request: Any, email: str = ANA) -> tuple[int, Any]:
    user = UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=ORG)
    w.org = ORG

    async def go() -> Any:
        return await screen_files.screen_files(pid, request=request, user=user)

    try:
        return 200, asyncio.run(go())
    except HTTPException as exc:
        return exc.status_code, exc.detail


class TestTheGate:
    def test_the_flag_off_is_404_and_opens_no_session(self, fw, monkeypatch):
        pid, rid = _setup(fw)
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
        r = _post(fw, pid, PDF, _query(rid))
        assert (r.status_code, r.json()) == (404, {"detail": "Not found"})
        assert "open" not in fw.log and fw.puts == [] and fw.rows_bound == []
        monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", OTHER)
        assert _post(fw, pid, PDF, _query(rid)).status_code == 404
        assert fw.puts == []

    def test_no_proof_is_403_and_opens_no_session(self, fw):
        pid, rid = _setup(fw)
        r = _post(fw, pid, PDF, _query(rid), signed=False)
        assert r.status_code == 403
        assert r.json()["detail"]["code"] == "approval_required"
        assert "open" not in fw.log and fw.puts == []

    def test_a_proof_of_another_path_is_403(self, fw):
        pid, rid = _setup(fw)
        headers = {"Content-Type": "application/octet-stream", direct_proof.HEADER:
                   direct_proof.sign(DIRECT_KEY, ANA, "POST", f"/studio/apps/{pid}/screen/ai")}
        r = _client(fw).post(_path(pid), params=_query(rid), content=PDF, headers=headers)
        assert r.status_code == 403 and fw.puts == []

    def test_an_install_viewer_is_read_only_and_reads_no_body(self, fw, monkeypatch):
        pid, rid = _setup(fw)
        monkeypatch.setattr(get_settings(), "package_host_orgs", "*")

        async def _installed(db, *, viewer, app_id):
            return _viewer.InstalledApp(id=app_id, version=3, manifest=FILE_MANIFEST)

        monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
        req = _Stream(pid, _query(rid), total=100, email="ben@example.test")
        status, got = _direct(fw, pid, req, email="ben@example.test")
        assert status == 403 and got["code"] == "read_only"
        assert req.reads == 0 and fw.puts == [] and fw.writes == []
        row = fw.rows_bound[0]["detail"]
        assert (row["reason"], row["viewer"], row["version"], row["surface"]) == (
            "read_only", True, 3, "screen")

    def test_a_package_of_another_org_is_404(self, fw):
        pid, rid = _setup(fw, org=OTHER)
        assert _post(fw, pid, PDF, _query(rid)).status_code == 404
        assert fw.puts == []

    def test_a_record_of_another_org_is_404_and_reads_no_body(self, fw):
        pid, _rid = _setup(fw)
        other = str(uuid.uuid4())
        fw.recs[other] = (OTHER, "visit")
        req = _Stream(pid, _query(other), total=100)
        status, _got = _direct(fw, pid, req)
        assert status == 404 and req.reads == 0 and fw.puts == []

    def test_no_declared_update_is_403_not_declared(self, fw):
        for manifest in (NO_UPDATE_MANIFEST, SET_UPDATE_MANIFEST):
            pid, rid = _setup(fw, manifest)
            r = _post(fw, pid, PDF, _query(rid))
            assert r.status_code == 403, r.json()
            assert r.json()["detail"] == {
                "code": "not_declared", "message": screen_files.NO_UPDATE_TEXT, "rule": None,
                "fieldErrors": []}
        assert fw.puts == []


class TestTheInput:
    @pytest.mark.parametrize("field", ["site", "pics", "nope"])
    def test_a_field_that_is_not_one_file_field_is_422(self, fw, field):
        pid, rid = _setup(fw)
        r = _post(fw, pid, PDF, _query(rid, field=field))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "field_invalid"
        assert fw.puts == []

    @pytest.mark.parametrize("name", [
        "", " ", ".", "..", "a" * 256, "a/b.pdf", "a\\b.pdf", "a\x00b.pdf", "a\nb.pdf",
        "a\x7fb.pdf", "\u202egnp.exe", "a\u2028b.pdf"])
    def test_a_bad_name_is_422_before_the_body(self, fw, name):
        pid, rid = _setup(fw)
        req = _Stream(pid, _query(rid, name=name), total=100)
        status, got = _direct(fw, pid, req)
        assert status == 422 and got["code"] == "bad_input", got
        assert got["message"] == screen_files.BAD_NAME_TEXT
        assert req.reads == 0 and fw.puts == []

    def test_a_name_of_255_characters_and_unicode_passes(self, fw):
        pid, rid = _setup(fw)
        for name in ("a" * 251 + ".pdf", "Plan 4 — Hosur (final).pdf"):
            r = _post(fw, pid, PDF, _query(rid, name=name))
            assert r.status_code == 200, r.json()
            assert r.json()["file"]["name"] == name

    @pytest.mark.parametrize("extra", [
        {"organization_id": OTHER}, {"member": "zed@example.test"}, {"package_id": OTHER},
        {"mime": "image/png"}, {"ask": "1"}])
    def test_an_identity_key_in_the_query_is_422(self, fw, extra):
        pid, rid = _setup(fw)
        r = _post(fw, pid, PDF, _query(rid, **extra))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_input"
        assert fw.puts == []

    @pytest.mark.parametrize("query", [
        {"object": "visit", "id": "not-a-uuid", "field": "pdf", "name": "a.pdf"},
        {"object": "Visit", "id": str(uuid.uuid4()), "field": "pdf", "name": "a.pdf"},
        {"object": "visit", "id": str(uuid.uuid4()), "field": "pdf"},
    ])
    def test_a_bad_query_is_422(self, fw, query):
        pid, _rid = _setup(fw)
        r = _post(fw, pid, PDF, query)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_input"

    def test_a_key_twice_is_422(self, fw):
        pid, rid = _setup(fw)
        q = f"object=visit&id={rid}&field=pdf&name=a.pdf&name=b.pdf"
        headers = {"Content-Type": "application/octet-stream", direct_proof.HEADER:
                   direct_proof.sign(DIRECT_KEY, ANA, "POST", _path(pid))}
        r = _client(fw).post(f"{_path(pid)}?{q}", content=PDF, headers=headers)
        assert r.status_code == 422 and fw.puts == []

    def test_the_member_of_the_write_is_the_session_member(self, fw):
        pid, rid = _setup(fw)
        r = _post(fw, pid, PDF + b"member=zed@example.test organization_id=x", _query(rid))
        assert r.status_code == 200, r.json()
        assert fw.puts[0]["member"] == ANA
        assert fw.writes[0]["actor"] == ANA and fw.writes[0]["viewer"].email == ANA


class TestTheSize:
    def test_11_mb_is_413_before_the_full_read(self, fw):
        """The stream raises when the route asks past MAX + 1 bytes. The route
        stops at the first chunk past the cap, so it never asks."""
        pid, rid = _setup(fw)
        req = _Stream(pid, _query(rid), total=11_000_000, stop_after=MAX + 1)
        status, got = _direct(fw, pid, req)
        assert status == 413 and got["code"] == "file_too_large", got
        assert req.sent <= MAX + (1 << 20)
        assert fw.puts == [] and fw.writes == []
        assert fw.rows_bound[0]["detail"]["reason"] == "file_too_large"

    def test_a_content_length_over_the_cap_is_413_with_no_read(self, fw):
        pid, rid = _setup(fw)
        req = _Stream(pid, _query(rid), total=11_000_000, stop_after=0, length=11_000_000)
        status, got = _direct(fw, pid, req)
        assert status == 413 and got["code"] == "file_too_large"
        assert req.reads == 0 and fw.puts == []

    def test_exactly_the_cap_passes(self, fw):
        pid, rid = _setup(fw)
        req = _Stream(pid, _query(rid), total=MAX, stop_after=MAX)
        status, got = _direct(fw, pid, req)
        assert status == 200, got
        assert got["file"]["size_bytes"] == MAX and fw.puts[0]["content"][:5] == b"%PDF-"

    def test_an_empty_file_is_422(self, fw):
        pid, rid = _setup(fw)
        r = _post(fw, pid, b"", _query(rid))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "file_empty"
        assert fw.puts == []


class TestTheType:
    def test_an_exe_named_png_is_422_by_its_magic_bytes(self, fw):
        pid, rid = _setup(fw)
        r = _post(fw, pid, EXE, _query(rid, name="photo.png"))
        assert r.status_code == 422, r.json()
        assert r.json()["detail"]["code"] == "file_type"
        assert r.json()["detail"]["message"] == screen_files.TYPE_TEXT
        assert fw.puts == [] and fw.writes == []

    @pytest.mark.parametrize(("content", "mime", "name"), [
        (PDF, "application/pdf", "a.png"), (PNG, "image/png", "a.pdf"),
        (JPEG, "image/jpeg", "a.exe")])
    def test_a_pdf_a_png_and_a_jpeg_pass_with_the_type_of_their_bytes(self, fw, content, mime,
                                                                       name):
        pid, rid = _setup(fw)
        r = _post(fw, pid, content, _query(rid, name=name))
        assert r.status_code == 200, r.json()
        assert r.json()["file"]["mime"] == mime and fw.puts[0]["mime"] == mime

    def test_the_magic_table_is_the_store_types(self):
        assert {m for _, m in screen_files.MAGIC} == set(files_store.ALLOWED_MIMES)
        assert screen_files.sniff(b"%PDF") is None
        assert screen_files.sniff(b"\x89PNG") is None
        assert screen_files.sniff(b"\xff\xd8") is None


class TestTheWrite:
    def test_one_upload_is_one_savepoint_of_the_file_the_field_and_the_sweep(self, fw):
        pid, rid = _setup(fw)
        r = _post(fw, pid, PDF + SECRET, _query(rid, name="Plan 4.pdf"))
        assert r.status_code == 200, r.json()
        fid = fw.puts[0] and r.json()["file"]["id"]
        assert r.json() == {"file": {"id": fid, "name": "Plan 4.pdf", "mime": "application/pdf",
                                     "size_bytes": len(PDF + SECRET)}}
        tail = fw.log[fw.log.index("lock"):]
        assert tail[:tail.index("audit_in") + 1] == [
            "lock", "live", "savepoint", "put_file", "object", "write", "drop",
            "release_savepoint", "audit_in"]
        assert fw.puts[0]["app_version"] == 3 and fw.puts[0]["field_key"] == "pdf"
        assert fw.puts[0]["name"] == "Plan 4.pdf" and fw.puts[0]["record_id"] == rid
        write = fw.writes[0]["writes"][0]
        assert (write.op, write.record_id, dict(write.data)) == ("update", rid, {"pdf": {"id": fid}})
        assert fw.drops[0]["keep_id"] == fid and fw.drops[0]["field_key"] == "pdf"
        assert [e[0] for e in fw.events] == ["studio.record.updated"]

    def test_no_live_version_writes_null(self, fw):
        pid, rid = _setup(fw)
        fw.live = None
        assert _post(fw, pid, PDF, _query(rid)).status_code == 200
        assert fw.puts[0]["app_version"] is None

    def test_a_refused_update_rolls_the_file_back(self, fw):
        pid, rid = _setup(fw)
        fw.write_raises = objects_store.BatchError(0, objects_store.AccessDenied("no write"))
        r = _post(fw, pid, PDF, _query(rid))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "access_denied"
        tail = fw.log[fw.log.index("savepoint"):]
        assert tail[:4] == ["savepoint", "put_file", "object", "write"]
        assert "rollback_savepoint" in tail and "release_savepoint" not in tail
        assert fw.drops == [] and fw.events == []
        row = fw.rows_in[0]["detail"]
        assert row["outcome"] == "refused" and "file_id" not in row

    def test_the_audit_row_holds_no_byte_and_no_name(self, fw):
        pid, rid = _setup(fw)
        name = "Salary of Ana.pdf"
        r = _post(fw, pid, PDF + SECRET, _query(rid, name=name))
        assert r.status_code == 200
        row = fw.rows_in[0]
        assert row["kind"] == "action" and row["user_email"] == ANA and row["app_id"] == pid
        d = row["detail"]
        assert (d["surface"], d["outcome"], d["op"], d["action"], d["class"]) == (
            "screen", "ran", "file", "change", "B")
        assert (d["record_id"], d["field"], d["file_id"], d["size_bytes"], d["mime"]) == (
            rid, "pdf", r.json()["file"]["id"], len(PDF + SECRET), "application/pdf")
        text = json.dumps(row, default=str)
        assert SECRET.decode() not in text and name not in text and "%PDF" not in text
        # A refusal after the read holds no byte either.
        _post(fw, pid, EXE + SECRET, _query(rid, name=name))
        assert SECRET.decode() not in json.dumps(fw.rows_bound, default=str)
        assert name not in json.dumps(fw.rows_bound, default=str)


def test_the_order_of_the_route() -> None:
    """The fence of the order (R7): the flags, the proof, the gate, the size,
    the read, the type, then the write in one SAVEPOINT."""
    route = inspect.getsource(screen_files.screen_files)
    assert route.index("screen_sdk_allowed(") < route.index("_is_direct(") < route.index(
        "_steps(")
    assert route.count("_is_direct(") == 1
    steps = inspect.getsource(screen_files._steps)
    assert (steps.index("first.viewer") < steps.index("_query(") < steps.index("_gate(")
            < steps.index("_declared_length(") < steps.index("read_capped(")
            < steps.index("sniff(") < steps.index("_writer_slot("))
    store = inspect.getsource(screen_files._store)
    nested = store.index("async with db.begin_nested():")
    assert store.index("lock_record(") < store.index("live_version(") < nested
    assert nested < store.index("put_file(") < store.index("_do_object_write(") < store.index(
        "raise _door._Undo") < store.index("drop_replaced(")
