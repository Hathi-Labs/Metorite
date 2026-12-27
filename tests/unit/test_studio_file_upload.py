"""WS-STU STU-FILE slice 2 — the upload route of a Studio file field, the hermetic half.

Row: ``project-docs/specs/ai_studio_rows/STU-FILE.md``, slice 2 (task 5770).
Code: ``gateway/routes/studio/files.py`` (``upload_record_file``). The R8 half
is ``tests/unit/test_studio_file_upload_r8.py``.

CI runs no S3 server, so the put runs on a fake of the seam
(``object_store.put_bytes``). The encoder is the real one, with its child
replaced by the pure encode of that child, so each case runs on each system.

**Acceptance (hermetic).**

a. A dark org gets 404, with no session and no body read. The store off, a
   residency org and a big ``Content-Length`` are refused before the body read.
b. The door: a viewer, an undeclared write, a paused package, a missing
   connection, a field that holds no file and an object of a logic module.
c. The slots: a third upload of a member and a fourth of an org get 503 before
   a session opens.
d. The sniff: only PDF, PNG and JPEG bytes pass.
e. The encode: one at a time for Studio, and an avatar still gets a child.
f. A stored image holds no EXIF block, and the row, the put and the name agree
   on the stored type.
g. No session is open during the body read, the encode and the put.
h. A refusal in session B writes no row and deletes no object.
i. The audit row holds no name of the file, and the member in lower case.
j. Only this route puts with the slug of the upload store.
"""

from __future__ import annotations

import ast
import asyncio
import base64
import contextlib
import hashlib
import io
import json
import sys
import threading
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import pymupdf
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings, object_store
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway import signature_image, signature_image_worker
from gateway.package_host.viewer import InstalledApp
from gateway.routes.studio import files, invoke
from gateway.studio import files_store, objects_store, reach
from PIL import Image
from starlette.requests import ClientDisconnect

_ROOT = Path(__file__).resolve().parents[2]
_ROUTE = _ROOT / "apps/services/gateway/gateway/routes/studio/files.py"

ORG = "00000000-0000-0000-0000-0000000000aa"
OTHER_ORG = "00000000-0000-0000-0000-0000000000ab"
PID = "00000000-0000-0000-0000-0000000000bb"
OID = "00000000-0000-0000-0000-0000000000ee"
FID = "00000000-0000-0000-0000-0000000000dd"
#: Mixed case and a space, so each bind folds and trims it.
ANA = " Ana@Example.test"
ANA_LOW = "ana@example.test"
NAME = "My secret receipt.pdf"

PDF = b"%PDF-1.4\n\x00\xff binary" + bytes(range(256)) * 4
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>'
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\0" * 20

_MANIFEST: dict[str, Any] = {
    "studio": 1, "id": "docs", "name": "Docs", "purpose": "Hold documents.",
    "objects": [{"name": "invoice", "fields": [
        {"key": "title", "type": "text"}, {"key": "pdf", "type": "file"}]}],
    "actions": [{"id": "show", "uses": "object:invoice.get"},
                {"id": "change", "uses": "object:invoice.update"}],
}
_NO_WRITE = {**_MANIFEST, "actions": [{"id": "show", "uses": "object:invoice.get"},
                                      {"id": "add", "uses": "object:other.create"}]}


def _jpeg() -> bytes:
    """A JPEG with a GPS block and the name of the phone."""
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    ifd = exif.get_ifd(0x8825)
    ifd[1], ifd[2], ifd[3], ifd[4] = "N", (12.0, 58.0, 30.0), "E", (77.0, 35.0, 10.0)
    exif[0x8825] = ifd
    buf = io.BytesIO()
    Image.new("RGB", (80, 40), (200, 30, 30)).save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def _png(clear: bool = False) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (80, 40), (200, 30, 30, 0 if clear else 255)).save(buf, "PNG")
    return buf.getvalue()


class _Body:
    """The request: its headers, and a body that counts each read. ``gate`` holds
    the body until it opens, so a test keeps an upload in flight."""

    def __init__(self, data: bytes = PDF, *, length: int | str | None = -1,
                 gate: asyncio.Event | None = None, gone: bool = False) -> None:
        self._data, self._gate, self._gone, self.reads = data, gate, gone, 0
        size = len(data) if length == -1 else length
        self.headers = {} if size is None else {"content-length": str(size)}
        self.on_read: Any = None

    async def stream(self) -> AsyncIterator[bytes]:
        self.reads += 1
        if self.on_read is not None:
            self.on_read()
        if self._gate is not None:
            await self._gate.wait()
        if self._gone:
            raise ClientDisconnect()
        for at in range(0, len(self._data), 64 * 1024):
            yield self._data[at:at + 64 * 1024]


def _user(email: str = ANA, org: str = ORG) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:studio"]))


def _obj(writer: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(id=OID, name="invoice", writer=writer, append_only=False, fields=(
        SimpleNamespace(key="title", type="text"), SimpleNamespace(key="pdf", type="file")))


def _owner(manifest: dict[str, Any] = _MANIFEST, paused: bool = False) -> reach.Reach:
    return reach.Reach(owned=SimpleNamespace(
        paused_at="now" if paused else None, manifest=manifest))  # type: ignore[arg-type]


def _viewer(manifest: dict[str, Any] = _MANIFEST) -> reach.Reach:
    return reach.Reach(app=InstalledApp(id=PID, version=1, manifest=manifest))


async def _pure_child(argv: list[str], data: bytes, timeout: float, cap: int = 0) -> Any:
    """The decode of the real child, in process: the pure ``_encode`` of the
    worker, with the mark of a dev box that has no Landlock."""
    spec = json.loads(argv[-1])
    try:
        ok = signature_image_worker._encode(pymupdf, data, spec)
    except signature_image_worker._Refused as exc:
        return json.dumps({"refused": exc.reason}).encode(), False
    mark = {"confined": True} if sys.platform == "linux" else {"unconfined_os": sys.platform}
    return json.dumps({"ok": {**ok, **mark}}).encode(), False


def _fake_store(w: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """The object store of the world: each put lands in ``w.puts``."""
    async def _put(app: str, data: bytes, *, content_type: str,
                   organization_id: str | None = None, **kw: Any) -> object_store.StoredObject:
        assert kw == {}, "an upload key has no suffix"
        w.trace.append("put")
        w.puts.append(SimpleNamespace(app=app, data=data, mime=content_type,
                                      org=organization_id, open=w.open))
        if w.on_put is not None:
            w.on_put()
        if w.put_error is not None:
            raise w.put_error
        key = f"{organization_id}/{app}/{uuid.uuid4().hex}"
        return object_store.StoredObject(key, len(data), content_type,
                                         hashlib.sha256(data).hexdigest())

    async def _delete(key: str, **kw: Any) -> None:  # pragma: no cover
        w.deletes.append(key)

    monkeypatch.setattr(files.object_store, "enabled", lambda: True)
    monkeypatch.setattr(files.object_store, "put_bytes", _put)
    monkeypatch.setattr(files.object_store, "delete", _delete)
    monkeypatch.setattr(signature_image, "_run_child", _pure_child)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Uploads on. Each store call is a stand-in. ``open`` counts the sessions
    that are open now, and ``sessions`` each session that opened."""
    w = SimpleNamespace(open=0, sessions=0, trace=[], reach=_owner(), obj=_obj(), rate=(0, 0),
                        staged=0, bytes=0, puts=[], rows=[], audits=[], deletes=[],
                        put_error=None, lock=True, on_put=None)
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    monkeypatch.setattr(get_settings(), "studio_file_upload_orgs", ORG)
    for counts in (files._UPLOADS_IN_FLIGHT, files._MEMBER_UPLOADS, invoke._IN_FLIGHT,
                   files._ENCODING):
        counts.clear()
    monkeypatch.setattr(files, "_LAST_ENCODER", "")

    @contextlib.asynccontextmanager
    async def _session() -> AsyncIterator[object]:
        w.sessions += 1
        w.open += 1
        w.trace.append("session")
        try:
            yield object()
        finally:
            w.open -= 1
            w.trace.append("close")

    async def _reach(db: Any, member: str, org: Any, pid: str) -> Any:
        w.trace.append("reach")
        assert (org, pid) == (ORG, PID)
        return w.reach

    async def _get_object(db: Any, name: str, *, package_id: str) -> Any:
        w.trace.append("object")
        return w.obj

    async def _lock(db: Any, package_id: str) -> bool:
        w.trace.append("lock")
        if isinstance(w.lock, Exception):
            raise w.lock
        return w.lock

    async def _rate(db: Any, member: str, *, package_id: str) -> Any:
        w.trace.append("limits")
        assert package_id == PID
        return w.rate

    async def _staged(db: Any, member: str) -> int:
        return w.staged

    async def _bytes(db: Any, member: str) -> tuple[int, int]:
        return (w.bytes() if callable(w.bytes) else w.bytes), 0

    async def _stage(db: Any, member: str, **kw: Any) -> str:
        w.trace.append("row")
        w.rows.append({"member": member, **kw})
        return FID

    async def _audit_in(db: Any, **kw: Any) -> None:
        w.trace.append("audit")
        w.audits.append({**kw, "open": w.open})

    async def _audit_bound(**kw: Any) -> None:
        w.audits.append({**kw, "open": w.open})

    async def _runs(db: Any, owned: Any) -> Any:
        # STU-RUN-2: the published version of this package equals its draft.
        return owned

    monkeypatch.setattr(files, "_tenant_session", _session)
    monkeypatch.setattr(files, "live_package", _runs)
    monkeypatch.setattr(files, "reach_package", _reach)
    monkeypatch.setattr(files.objects_store, "get_object_by_name", _get_object)
    monkeypatch.setattr(files.objects_store, "lock_package", _lock)
    monkeypatch.setattr(files.files_store, "upload_rate", _rate)
    monkeypatch.setattr(files.files_store, "staged_count", _staged)
    monkeypatch.setattr(files.files_store, "used_bytes", _bytes)
    monkeypatch.setattr(files.files_store, "stage_file", _stage)
    monkeypatch.setattr(files, "record_app_audit_in", _audit_in)
    monkeypatch.setattr(files, "record_app_audit_bound", _audit_bound)
    _fake_store(w, monkeypatch)
    yield w
    # Each slot went back, whatever the answer was.
    assert files._UPLOADS_IN_FLIGHT == {} and files._MEMBER_UPLOADS == {}
    assert invoke._IN_FLIGHT == {} and set() == files._ENCODING
    assert files._STUDIO_ENCODE.acquire(blocking=False)
    files._STUDIO_ENCODE.release()
    assert w.open == 0 and w.deletes == []


async def _send(body: Any = None, *, pid: str = PID, obj: str = "invoice", field: str = "pdf",
                name: str = NAME, user: UserContext | None = None) -> tuple[int, Any]:
    try:
        got = await files.upload_record_file(
            pid, obj, body if body is not None else _Body(), field=field, name=name,
            user=user or _user())
    except HTTPException as exc:
        return exc.status_code, exc.detail
    return 201, got


def _call(*args: Any, **kw: Any) -> tuple[int, Any]:
    return asyncio.run(_send(*args, **kw))


def _code(got: tuple[int, Any]) -> tuple[int, Any]:
    status, detail = got
    return status, detail["code"] if isinstance(detail, dict) else detail


# ── a. Before the first session, and before the body ───────────────────────


def test_an_upload_stages_one_file_and_answers_201(world) -> None:
    status, got = _call()
    assert status == 201
    assert got == {"id": FID, "name": NAME, "mime": "application/pdf", "size_bytes": len(PDF)}
    [put], [row] = world.puts, world.rows
    assert (put.app, put.org, put.data, put.mime) == ("studio-files", ORG, PDF, "application/pdf")
    assert row["member"] == ANA_LOW and row["field_key"] == "pdf" and row["object_id"] == OID
    assert row["package_id"] == PID and row["name"] == NAME
    assert row["object_key"].startswith(f"{ORG}/studio-files/")
    assert row["sha256"] == hashlib.sha256(PDF).hexdigest() and row["size_bytes"] == len(PDF)


def test_the_two_switches_are_the_first_check_of_the_handler() -> None:
    tree = ast.parse(_ROUTE.read_text(encoding="utf-8"))
    [fn] = [n for n in tree.body
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "upload_record_file"]
    body = [n for n in fn.body if not isinstance(n, ast.Expr)]
    assert isinstance(body[1], ast.If)  # body[0] is the org of the session
    assert ast.unparse(body[0].value) == "str(user.organization_id or '')"
    assert ast.unparse(body[1].test) == (
        "not flags.studio_allowed(org) or not flags.file_upload_allowed(org)")


@pytest.mark.parametrize(("switch", "value"), [
    ("studio_orgs", ""), ("studio_file_upload_orgs", ""), ("studio_file_upload_orgs", OTHER_ORG)])
def test_a_dark_org_is_404_with_no_session_and_no_body_read(world, monkeypatch, switch, value):
    monkeypatch.setattr(get_settings(), switch, value)
    body = _Body(length=None)
    assert _call(body) == (404, "Not found")
    # The switch answers before the checks of the name and the length.
    assert _call(body, name="") == (404, "Not found")
    assert (world.sessions, body.reads, world.audits) == (0, 0, [])


def test_the_flag_is_dark_by_default() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["studio_file_upload_orgs"].default == ""


@pytest.mark.parametrize("kw", [{"pid": "x"}, {"obj": "Bad-Name"}, {"field": "Bad"},
                                {"field": ""}, {"field": "a/b"}, {"obj": "../x"}])
def test_a_bad_id_object_or_field_is_404_before_a_session(world, kw) -> None:
    body = _Body()
    assert _call(body, **kw) == (404, "Not found")
    assert (world.sessions, body.reads) == (0, 0)


@pytest.mark.parametrize("name", ["", "   ", "a" * 256, "a\x00.pdf", "a\n.pdf", "a\x7f.pdf",
                                  "a\u202efdp.exe", "a\u200b.pdf", "a\u2028b.pdf", "a\U000e0041.pdf"])
def test_a_name_that_a_card_cannot_show_is_422(world, name) -> None:
    """STU-FILE Q2 step 2. The card of the write shows the whole name."""
    body = _Body()
    assert _code(_call(body, name=name)) == (422, "file_invalid")
    assert (world.sessions, body.reads) == (0, 0)


@pytest.mark.parametrize("name", [
    "\u3164", "\u2800\u2800.pdf", "invoice\u3164.pdf", "\uffa0", "\u115f\u1160", "\u00a0\u3000",
    "\u200d", "\u200c\u200d", "\u0301", "\ufe0f"])
def test_a_name_that_is_blank_to_the_eye_is_422(world, name) -> None:
    """The review of PR 4249. A Hangul filler (U+3164) is a letter and a blank of
    Braille (U+2800) is a symbol, so ``is_invisible`` holds neither. Mutation:
    drop ``_BLANKS``, and U+3164 gives 201."""
    assert _code(_call(name=name)) == (422, "file_invalid")
    assert world.sessions == 0


@pytest.mark.parametrize("name", [
    "\u0915\u094d\u200d\u0937.pdf",  # Hindi: ka, virama, U+200D, ssa
    "\u0930\u094d\u200c\u0915 1.pdf",  # Hindi: ra, virama, U+200C, ka
    "\u0b95\u0bcd\u200c\u0bb7.pdf",  # Tamil: ka, pulli, U+200C, ssa
    "\u0d05\u0d35\u0d28\u0d4d\u200d.pdf",  # Malayalam: U+200D at the end of a word
    "\u0645\u06cc\u200c\u0631\u0648\u062f.pdf"])  # Urdu: U+200C between letters
def test_a_joiner_inside_an_indian_name_is_legal(world, name) -> None:
    """The rule of ``app_requests.JOINERS``. The customers write Hindi and
    Tamil. Mutation: use ``is_invisible`` alone, and each case gives 422."""
    status, got = _call(name=name)
    assert status == 201 and got["name"] == name


@pytest.mark.parametrize("name", ["inv\u200doice.pdf", "\u200dabc.pdf", "a\u200c.pdf",
                                  "\u0915\u094d\u200d\u200d.pdf", "1\u200d2.pdf"])
def test_a_joiner_that_no_script_needs_is_422(world, name) -> None:
    assert _code(_call(name=name)) == (422, "file_invalid")


def test_a_name_in_another_script_passes(world) -> None:
    assert _call(name="रसीद 1 — été.pdf")[1]["name"] == "रसीद 1 — été.pdf"


@pytest.mark.parametrize("length", [None, "", "abc", "-1", "1e3", "\uff19", files.MAX_UPLOAD_BYTES + 1,
                                    "9" * 5000])
def test_no_length_or_a_big_length_is_413_before_the_body_read(world, length) -> None:
    body = _Body(length=length)
    assert _code(_call(body)) == (413, "file_too_large")
    assert (world.sessions, body.reads) == (0, 0)


def test_the_cap_is_the_cap_of_the_encoder() -> None:
    assert files.MAX_UPLOAD_BYTES == signature_image.MAX_CAPTURE_UPLOAD_BYTES == 15 * 1024 * 1024


def test_the_store_off_is_503_before_any_session_or_body_read(world, monkeypatch) -> None:
    monkeypatch.setattr(files.object_store, "enabled", lambda: False)
    body = _Body()
    status, detail = _call(body)
    assert (status, detail["code"]) == (503, "files_off")
    assert detail["message"] == "File uploads are not ready for this workspace yet."
    assert (world.sessions, body.reads) == (0, 0)


def test_a_residency_org_is_409_while_the_region_of_the_store_is_unknown(world, monkeypatch):
    """The registry holds ``object_store`` as ``unknown`` until MT-1g-2. The real
    guard runs. Mutation: drop ``require_path``, and the upload answers 201."""
    monkeypatch.setattr(get_settings(), "studio_residency_orgs", ORG)
    body = _Body()
    status, detail = _call(body)
    assert (status, detail["code"]) == (409, "residency_refused")
    assert "India" in detail["message"]
    assert (world.sessions, body.reads) == (0, 0)
    monkeypatch.setattr(get_settings(), "studio_residency_orgs", OTHER_ORG)
    assert _call()[0] == 201


# ── b. The door ────────────────────────────────────────────────────────────


def _refused_in_a(world: Any, got: tuple[int, Any], status: int, reason: str, body: _Body,
                  outcome: str = "refused") -> None:
    """A refusal of session A: one audit row in that session, no body read, no
    put and no row."""
    assert got[0] == status, got
    assert (world.sessions, body.reads, world.puts, world.rows) == (1, 0, [], [])
    [audit] = world.audits
    assert audit["open"] == 1 and audit["app_id"] == PID and audit["kind"] == "action"
    assert audit["detail"] == {"op": "upload", "object": "invoice", "field": "pdf",
                               "outcome": outcome, "reason": reason}


@pytest.mark.parametrize(("change", "status", "code"), [
    ({"reach": _viewer()}, 403, "read_only"),
    ({"reach": _owner(_NO_WRITE)}, 403, "not_declared"),
    ({"reach": _viewer(_NO_WRITE)}, 403, "not_declared"),
    ({"reach": _owner(paused=True)}, 423, "package_paused"),
    ({"obj": _obj(writer="post")}, 422, "access_denied"),
    ({"rate": (30, 30)}, 429, "upload_rate"),
    ({"rate": (0, 500)}, 429, "upload_rate"),
    ({"staged": 20}, 429, "too_many_staged"),
    ({"bytes": files.ORG_FILE_BYTES}, 429, "storage_quota_exhausted"),
])
def test_session_a_refuses_before_the_body_read_and_audits_it(world, change, status, code):
    for key, value in change.items():
        setattr(world, key, value)
    body = _Body()
    got = _call(body)
    assert _code(got) == (status, code)
    _refused_in_a(world, got, status, code, body)


@pytest.mark.parametrize("change", [{"rate": (29, 499)}, {"staged": 19},
                                    {"bytes": files.ORG_FILE_BYTES - len(PDF)}])
def test_one_less_than_each_limit_passes(world, change) -> None:
    for key, value in change.items():
        setattr(world, key, value)
    assert _call()[0] == 201


def test_the_limits_are_the_table_of_the_row() -> None:
    assert (files.MAX_STAGED, files.UPLOADS_PER_MINUTE, files.UPLOADS_PER_DAY) == (20, 30, 500)
    assert (files.UPLOADS_PER_MEMBER, files.UPLOADS_PER_ORG, files.UPLOADS_TOTAL) == (2, 3, 6)
    # D108 item 5 and owner question Q1: one seat, 5 GB, as ARTIFACT_MEMBER_QUOTA_MB 5120.
    assert files.ORG_FILE_BYTES == 5120 * 1024 * 1024
    assert files_store.STAGED_HOURS == 48
    # SHARE-1f: one member who does not own the app takes 10 percent.
    assert files.MEMBER_FILE_SHARE == 10


@pytest.mark.parametrize("field", ["title", "gone"])
def test_a_field_that_holds_no_file_is_422(world, field) -> None:
    status, detail = _call(field=field)
    assert (status, detail["code"]) == (422, "field_invalid")
    assert detail["fieldErrors"][0]["field"] == field


def test_a_missing_object_and_a_missing_package_are_one_404(world) -> None:
    world.obj = None
    body = _Body()
    assert _call(body) == (404, "Not found")
    _refused_in_a(world, (404, None), 404, "object_missing", body, outcome="not_found")
    world.audits.clear()
    world.reach = None
    assert _call(body) == (404, "Not found")
    # The package is not the member's, so the route writes no row, as the door.
    assert world.audits == [] and body.reads == 0


def test_a_missing_connection_is_409_with_the_id_of_the_write(world, monkeypatch) -> None:
    seen: list[Any] = []

    async def _need(db: Any, member: str, manifest: Any, action: str, **kw: Any) -> Any:
        seen.append((action, kw))
        return invoke._Unmet("github", "member", "missing")

    monkeypatch.setattr(files, "_needs_connection", _need)
    body = _Body()
    status, detail = _call(body)
    assert (status, detail["code"], detail["provider"]) == (409, "needs_connection", "github")
    _refused_in_a(world, (status, detail), 409, "needs_connection", body)
    assert seen == [("change", {"org": ORG, "install": None})]


def test_the_door_order_of_a_good_upload(world) -> None:
    assert _call()[0] == 201
    assert world.trace == [
        "session", "reach", "object", "limits", "close",
        "session", "limits", "close", "put",
        "session", "reach", "object", "lock", "limits", "row", "audit", "close"]


# ── c. The upload slots ────────────────────────────────────────────────────


async def _settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


def test_a_third_upload_of_a_member_is_503_before_session_a(world) -> None:
    """Two uploads of Ana wait in the body read. The third opens no session. A
    member of another address still gets the third slot of the org, and then
    the org is full. The slots go back at the end. Mutation: open session A
    before the slots, or raise the bound, and this goes red."""
    async def go() -> None:
        gate = asyncio.Event()
        held = [asyncio.ensure_future(_send(_Body(gate=gate))) for _ in range(2)]
        await _settle()
        assert world.sessions == 2 and world.open == 0
        status, detail = await _send()
        assert (status, detail["code"]) == (503, "store_busy")
        assert world.sessions == 2
        held.append(asyncio.ensure_future(_send(_Body(gate=gate), user=_user("ben@example.test"))))
        await _settle()
        assert world.sessions == 3
        assert _code(await _send(user=_user("cy@example.test"))) == (503, "store_busy")
        assert world.sessions == 3
        gate.set()
        assert [got[0] for got in await asyncio.gather(*held)] == [201, 201, 201]
        assert (await _send())[0] == 201

    asyncio.run(go())


def test_the_slots_count_the_member_in_lower_case(world) -> None:
    """The same member with another spelling of the address has the same two
    slots, and a slot key never mixes two orgs."""
    with files._upload_slots(ORG, ANA_LOW) as one, files._upload_slots(ORG, ANA_LOW) as two:
        assert one and two
        assert _code(_call(user=_user("ANA@EXAMPLE.TEST"))) == (503, "store_busy")
        with files._upload_slots(OTHER_ORG, ANA_LOW) as other:
            assert other


def test_a_busy_org_gives_the_slot_of_the_member_back(world) -> None:
    files._UPLOADS_IN_FLIGHT[ORG] = files.UPLOADS_PER_ORG
    assert _code(_call()) == (503, "store_busy")
    assert files._MEMBER_UPLOADS == {}
    files._UPLOADS_IN_FLIGHT.clear()


# ── d. The sniff ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("data", "name"), [
    (SVG, "a.svg"), (SVG, "a.png"), (b"<?xml version='1.0'?>" + SVG, "a.jpg"),
    (b"<!doctype html><script>1</script>", "a.pdf"), (b"<html></html>", "a.html"),
    (WEBP, "a.webp"), (WEBP, "a.png"), (b"GIF89a" + b"\0" * 30, "a.png"),
    (b"\0\0\0\x18ftypheic" + b"\0" * 20, "a.heic"), (b"PK\x03\x04", "a.docx"),
    (b" %PDF-1.4", "a.pdf"), (b"junk%PDF-1.4", "a.pdf"), (b"\xff\xd8", "a.jpg"),
    (b"", "a.pdf"), (b"just text", "a.pdf"),
    # The row: a PNG with the name x.pdf. And a PDF with the name of a photo.
    (_png(), "x.pdf"), (_jpeg(), "X.PDF"), (PDF, "x.png"), (PDF, "x.JPEG"),
])
def test_each_other_type_is_415_and_reaches_no_decoder_and_no_store(
        world, monkeypatch, data, name) -> None:
    async def _never(*a: Any, **k: Any) -> Any:  # pragma: no cover
        raise AssertionError("a decoder ran")

    monkeypatch.setattr(signature_image, "encode_capture", _never)
    status, detail = _call(_Body(data), name=name)
    assert status == 415
    assert detail == {"code": "file_type", "message": "A file is a PDF, a PNG or a JPEG."}
    assert world.puts == [] and world.rows == []
    [audit] = world.audits
    assert audit["open"] == 0 and audit["detail"]["reason"] == "file_type"


def test_the_bytes_decide_the_type_and_not_the_client_or_the_name(world) -> None:
    body = _Body(PDF)
    body.headers["content-type"] = "image/svg+xml"
    assert _call(body, name="notes.html")[1] == {
        "id": FID, "name": "notes.html.pdf", "mime": "application/pdf", "size_bytes": len(PDF)}


@pytest.mark.parametrize(("name", "mime", "want"), [
    ("a.png", "image/png", "a.png"), ("a.PNG", "image/png", "a.PNG"),
    ("a.png", "image/jpeg", "a.jpg"), ("a.jpeg", "image/jpeg", "a.jpeg"),
    ("a.jpg", "image/png", "a.png"), ("a", "image/jpeg", "a.jpg"),
    ("report v1.2", "application/pdf", "report v1.2.pdf"), (".png", "image/jpeg", ".png.jpg"),
    ("a.svg", "image/png", "a.svg.png"), ("x" * 255, "image/png", "x" * 251 + ".png"),
    ("x" * 251 + ".png", "image/jpeg", "x" * 251 + ".jpg"),
])
def test_the_stored_name_ends_with_the_stored_type(name, mime, want) -> None:
    got = files._stored_name(name, mime)
    assert got == want and 1 <= len(got) <= files_store.MAX_NAME


def test_a_body_past_the_cap_is_413_also_when_its_length_lies(world, monkeypatch) -> None:
    monkeypatch.setattr(files, "MAX_UPLOAD_BYTES", 100)
    assert _code(_call(_Body(PDF, length=50))) == (413, "file_too_large")
    assert world.puts == [] and world.audits[0]["detail"]["reason"] == "file_too_large"


def test_a_pdf_past_the_cap_of_the_table_is_413(world, monkeypatch) -> None:
    assert files_store.MAX_FILE_BYTES == 10_000_000
    data = b"%PDF-" + b"x" * (files_store.MAX_FILE_BYTES - 5)
    assert _call(_Body(data))[0] == 201
    status, detail = _call(_Body(data + b"x"))
    assert (status, detail["code"]) == (413, "file_too_large") and "10 MB" in detail["message"]


def test_a_client_that_leaves_in_the_body_leaves_one_audit_row(world) -> None:
    assert _code(_call(_Body(gone=True))) == (400, "client_gone")
    [audit] = world.audits
    assert audit["detail"]["outcome"] == "failed" and world.puts == []


# ── e. The encode ──────────────────────────────────────────────────────────


def test_two_studio_encodes_never_run_together_and_an_avatar_gets_a_child(
        world, monkeypatch) -> None:
    """Two photos of two members, with a child that waits. One child of Studio
    runs, and an avatar encode gets the second child of ``signature_image`` at
    once. Mutation: drop the semaphore, and Studio takes both children."""
    running: list[str] = []
    high: list[int] = []

    async def go() -> None:
        gate = asyncio.Event()

        async def _child(argv: list[str], data: bytes, timeout: float, cap: int = 0) -> Any:
            kind = json.loads(argv[-1])["kind"]
            running.append(kind)
            high.append(running.count("capture"))
            if kind == "capture":
                await gate.wait()
                got = await _pure_child(argv, data, timeout, cap)
            else:
                got = (b"avatar", False)
            running.remove(kind)
            return got

        monkeypatch.setattr(signature_image, "_run_child", _child)
        photos = [asyncio.ensure_future(_send(_Body(_jpeg()), name="a.jpg", user=_user(who)))
                  for who in ("ana@example.test", "ben@example.test")]
        while not running:
            await asyncio.sleep(0.01)
        avatar = await asyncio.wait_for(signature_image.run_worker("avatar", b"x"), timeout=1)
        assert avatar == (b"avatar", False)
        assert running == ["capture"]
        gate.set()
        assert [got[0] for got in await asyncio.gather(*photos)] == [201, 201]

    asyncio.run(go())
    assert max(high) == 1


def test_a_studio_encode_that_waits_too_long_is_503_busy(world, monkeypatch) -> None:
    monkeypatch.setattr(files, "_encode_wait", lambda: 0.05)
    monkeypatch.setattr(files, "_ENCODE_POLL_S", 0.01)
    assert files._STUDIO_ENCODE.acquire(blocking=False)
    try:
        assert _code(_call(_Body(_jpeg()), name="a.jpg")) == (503, "busy")
        assert _call(_Body(PDF))[0] == 201, "a PDF needs no encoder"
    finally:
        files._STUDIO_ENCODE.release()
    assert world.audits[0]["detail"]["outcome"] == "failed"


def _slow_child(monkeypatch: pytest.MonkeyPatch) -> tuple[list[bytes], asyncio.Event]:
    """A child of the encoder that waits for the event. The list holds the bytes
    of each photo, in the order in which its child started."""
    started: list[bytes] = []
    gate = asyncio.Event()

    async def _child(argv: list[str], data: bytes, timeout: float, cap: int = 0) -> Any:
        started.append(data)
        await gate.wait()
        return await _pure_child(argv, data, timeout, cap)

    monkeypatch.setattr(signature_image, "_run_child", _child)
    return started, gate


async def _until(holds: Any) -> None:
    for _ in range(500):
        if holds():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the wait never ended")


def test_one_member_encodes_one_photo_at_a_time(world, monkeypatch) -> None:
    """The review of PR 4249: one member held the one encoder of every tenant. This
    test gives Studio room for two encodes, so only the rule of the member can
    hold the second photo of Ana back. Ben gets the free room at once.
    Mutation: drop ``place``, and Ana takes both."""
    monkeypatch.setattr(files, "_STUDIO_ENCODE", threading.BoundedSemaphore(2))
    monkeypatch.setattr(files, "_ENCODE_POLL_S", 0.01)
    monkeypatch.setattr(signature_image, "SLOT_WAIT_S", 30.0)

    async def go() -> None:
        started, gate = _slow_child(monkeypatch)
        anas = [asyncio.ensure_future(_send(_Body(_jpeg()), name="a.jpg")) for _ in range(2)]
        await _until(lambda: files._UPLOADS_IN_FLIGHT.get(ORG) == 2 and len(started) == 1)
        await asyncio.sleep(0.1)
        assert len(started) == 1
        ben = asyncio.ensure_future(_send(_Body(_jpeg()), name="a.jpg",
                                          user=_user("ben@example.test")))
        await _until(lambda: len(started) == 2)
        gate.set()
        assert [g[0] for g in await asyncio.gather(*anas, ben)] == [201, 201, 201]
        assert len(started) == 3

    asyncio.run(go())


def test_the_member_that_encoded_last_lets_the_next_member_go_first(world, monkeypatch) -> None:
    """Ana encoded last, and she waits. Ben waits too. The encoder comes free, and
    Ana asks first. She gets it only after Ben. So a loop of slow photos of one
    member holds no other member out. The test asks for each member by hand.
    Mutation: drop the ``_LAST_ENCODER`` rule, and Ana gets it at once."""
    monkeypatch.setattr(files, "_LAST_ENCODER", f"{ORG}/{ANA_LOW}")
    held = files._STUDIO_ENCODE
    assert held.acquire(blocking=False)
    order: list[str] = []

    async def go() -> None:
        ask = {"ana": asyncio.Event(), "ben": asyncio.Event()}

        async def wait(taken: Any, end: float) -> None:
            me = ask[asyncio.current_task().get_name()]  # type: ignore[union-attr]
            while not taken():
                await me.wait()
                me.clear()

        monkeypatch.setattr(files, "_wait_until", wait)

        async def encode(who: str, member: str) -> None:
            up = files._Upload(ORG, member, PID, "invoice", "pdf", NAME)
            async with files._encode_slot(up):
                order.append(who)

        ana = asyncio.create_task(encode("ana", ANA_LOW), name="ana")
        ben = asyncio.create_task(encode("ben", "ben@example.test"), name="ben")
        await _settle()
        held.release()
        ask["ana"].set()
        await _settle()
        assert order == []
        ask["ben"].set()
        await ben
        ask["ana"].set()
        await ana

    asyncio.run(asyncio.wait_for(go(), 10))
    assert order == ["ben", "ana"]


def test_a_member_whose_place_is_taken_too_long_is_503_busy(world, monkeypatch) -> None:
    monkeypatch.setattr(files, "_ENCODE_POLL_S", 0.01)
    monkeypatch.setattr(files, "_encode_wait", lambda: 0.05)
    files._ENCODING.add(f"{ORG}/{ANA_LOW}")
    assert _code(_call(_Body(_jpeg()), name="a.jpg")) == (503, "busy")
    files._ENCODING.add(f"{ORG}/{ANA_LOW}")
    assert _call(_Body(_jpeg()), name="a.jpg", user=_user("ben@example.test"))[0] == 201
    files._ENCODING.clear()
    assert "encoder" not in world.audits[0]["detail"], "no child ran, so the rate counts nothing"


def test_the_wait_is_longer_than_one_photo_holds_the_encoder() -> None:
    """The wait comes from the times of the encoder, so a change of one of them
    moves it. Mutation: write a number."""
    hold = signature_image.SLOT_WAIT_S + signature_image.TIMEOUT_S + signature_image._REAP_S
    assert files._encode_wait() > hold > signature_image.TIMEOUT_S == 10.0


def test_a_loop_of_slow_photos_of_one_member_never_refuses_another_member(
        world, monkeypatch) -> None:
    """The second review of PR 4249: another member got 503 on 9 of 12 tries. Every
    time of the encoder is one twentieth of its real value, so the ratios are
    the real ones. Ana sends two slow photos at once, in a loop, and the parent
    kills each one at ``TIMEOUT_S``. Each of the 12 photos of Ben passes.
    Mutation: wait ``SLOT_WAIT_S`` only, and Ben gets 503."""
    for name in ("SLOT_WAIT_S", "TIMEOUT_S", "_REAP_S"):
        monkeypatch.setattr(signature_image, name, getattr(signature_image, name) / 20)
    monkeypatch.setattr(files, "_ENCODE_POLL_S", files._ENCODE_POLL_S / 20)
    slow = _jpeg() + b"slow"

    async def _child(argv: list[str], data: bytes, timeout: float, cap: int = 0) -> Any:
        if data.endswith(b"slow"):
            await asyncio.sleep(timeout)
            return None, True
        return await _pure_child(argv, data, timeout, cap)

    monkeypatch.setattr(signature_image, "_run_child", _child)

    async def go() -> list[int]:
        done = asyncio.Event()

        async def attack() -> None:
            while not done.is_set():
                assert (await _send(_Body(slow), name="a.jpg"))[0] == 503

        loops = [asyncio.ensure_future(attack()) for _ in range(2)]
        got = []
        for i in range(12):
            # Each try starts at another moment of the slow photo.
            await asyncio.sleep(signature_image.TIMEOUT_S * i / 12)
            got.append((await _send(_Body(_jpeg()), name="b.jpg",
                                    user=_user("ben@example.test")))[0])
        done.set()
        await asyncio.gather(*loops)
        return got

    assert asyncio.run(go()) == [201] * 12


def test_the_type_check_runs_before_the_wait_for_the_encoder(world, monkeypatch) -> None:
    """No child starts, so the encoder is not held and nothing counts. Mutation:
    drop the check, and the photo waits for the encoder."""
    def _check(data: bytes, kind: str = "logo") -> str:
        assert kind == signature_image.CAPTURE
        raise signature_image.SignatureImageError("Not an image.", 400)

    monkeypatch.setattr(signature_image, "check_type", _check)
    assert files._STUDIO_ENCODE.acquire(blocking=False)
    try:
        assert _code(_call(_Body(_jpeg()), name="a.jpg")) == (400, "file_invalid")
    finally:
        files._STUDIO_ENCODE.release()
    assert "encoder" not in world.audits[0]["detail"]


def test_a_child_that_cannot_confine_itself_is_a_fault_of_the_server() -> None:
    """The real parse of the answer names it, so it never counts. Mutation: drop
    the code in ``_parse``."""
    with pytest.raises(signature_image.SignatureImageError) as caught:
        signature_image._parse(b'{"refused": "unavailable"}', signature_image.CAPTURE)
    assert (caught.value.status, caught.value.code) == (503, "unavailable")
    with pytest.raises(signature_image.SignatureImageError) as caught:
        signature_image._parse(b'{"refused": "pixels"}', signature_image.CAPTURE)
    assert caught.value.code == ""


def test_the_member_that_encoded_last_gets_the_encoder_when_nobody_waits(world) -> None:
    for _ in range(3):
        assert _call(_Body(_jpeg()), name="a.jpg")[0] == 201


@pytest.mark.parametrize(("exc", "ran"), [
    (signature_image.SignatureImageError("no slot", 503, code="busy"), False),
    (signature_image.SignatureImageError("no start", 503, code="no_start"), False),
    (signature_image.SignatureImageError("cannot isolate", 503, code="unavailable"), False),
    (signature_image.SignatureImageError("took longer than 10 seconds", 503), True),
    (signature_image.SignatureImageError("Too many pixels.", 400), True),
    (signature_image.SignatureImageError("Too big.", 413), True)])
def test_a_refused_photo_that_used_the_encoder_counts_toward_the_rate(
        world, monkeypatch, exc, ran) -> None:
    """The audit row holds the mark that ``UPLOAD_RATE_SQL`` counts. Mutation:
    drop ``encoded=ran``, and a loop of slow photos never meets the rate."""
    async def _encode(data: bytes) -> Any:
        raise exc

    monkeypatch.setattr(signature_image, "encode_capture", _encode)
    assert _call(_Body(_jpeg()), name="a.jpg")[0] == exc.status
    [audit] = world.audits
    assert audit["detail"].get("encoder") == (files.ENCODER_RAN if ran else None)
    assert f"detail->>'encoder' = '{files.ENCODER_RAN}'" in files_store.UPLOAD_RATE_SQL


@pytest.mark.parametrize(("exc", "status", "code"), [
    (signature_image.SignatureImageError("no slot", 503, code="busy"), 503, "busy"),
    (signature_image.SignatureImageError("cannot take signature images", 503), 503, "busy"),
    (signature_image.SignatureImageError("Too many pixels.", 400), 400, "file_invalid"),
    (signature_image.SignatureImageError("Too big.", 413), 413, "file_too_large"),
])
def test_a_refusal_of_the_encoder_is_a_sentence(world, monkeypatch, exc, status, code) -> None:
    async def _encode(data: bytes) -> Any:
        raise exc

    monkeypatch.setattr(signature_image, "encode_capture", _encode)
    got = _call(_Body(_jpeg()), name="a.jpg")
    assert _code(got) == (status, code)
    assert "signature" not in got[1]["message"]
    assert world.puts == []


def test_a_broken_image_is_refused_by_the_encoder(world) -> None:
    assert _code(_call(_Body(PNG_MAGIC + b"junk"), name="a.png")) == (400, "file_invalid")


# ── f. The stored image ────────────────────────────────────────────────────


def test_a_jpeg_with_a_gps_tag_is_stored_with_no_exif(world) -> None:
    """Mutation: put the bytes of the body, and this goes red."""
    data = _jpeg()
    assert b"Exif" in data and b"PhoneMaker" in data
    status, got = _call(_Body(data), name="site.jpg")
    assert status == 201 and (got["mime"], got["name"]) == ("image/jpeg", "site.jpg")
    [put] = world.puts
    assert put.data.startswith(b"\xff\xd8\xff")
    assert b"Exif" not in put.data and b"PhoneMaker" not in put.data
    reopened = Image.open(io.BytesIO(put.data))
    assert len(reopened.getexif()) == 0 and len(reopened.getexif().get_ifd(0x8825)) == 0


@pytest.mark.parametrize(("clear", "mime", "name", "magic"), [
    (False, "image/jpeg", "logo.jpg", b"\xff\xd8\xff"), (True, "image/png", "logo.png", PNG_MAGIC)])
def test_the_row_the_put_and_the_name_agree_on_the_stored_type(world, clear, mime, name, magic):
    """The encoder turns a PNG with no clear pixel into a JPEG. Mutation: take
    the type from the sniff, and the first case goes red."""
    status, got = _call(_Body(_png(clear)), name="logo.png")
    assert status == 201 and (got["mime"], got["name"]) == (mime, name)
    [put], [row] = world.puts, world.rows
    assert put.mime == row["mime"] == mime and row["name"] == name
    assert put.data.startswith(magic)
    assert row["size_bytes"] == len(put.data) == got["size_bytes"]
    assert row["sha256"] == hashlib.sha256(put.data).hexdigest()


def test_a_pdf_is_stored_with_no_change(world) -> None:
    assert _call()[0] == 201
    assert world.puts[0].data == PDF


# ── g. No session while the bytes move ─────────────────────────────────────


def test_no_session_is_open_in_the_body_read_the_encode_and_the_put(world, monkeypatch) -> None:
    seen: list[tuple[str, int]] = []
    body = _Body(_jpeg())
    body.on_read = lambda: seen.append(("body", world.open))
    real = signature_image.encode_capture

    async def _encode(data: bytes) -> Any:
        seen.append(("encode", world.open))
        return await real(data)

    monkeypatch.setattr(signature_image, "encode_capture", _encode)
    assert _call(body, name="a.jpg")[0] == 201
    assert seen == [("body", 0), ("encode", 0)]
    assert world.puts[0].open == 0
    assert world.sessions == 3, "session A, the room check, session B"


# ── h. Session B and the store ─────────────────────────────────────────────


@pytest.mark.parametrize(("change", "status", "code"), [
    ({"reach": _viewer()}, 403, "read_only"), ({"reach": _owner(paused=True)}, 423, "package_paused"),
    ({"reach": _owner(_NO_WRITE)}, 403, "not_declared"), ({"rate": (30, 30)}, 429, "upload_rate"),
    ({"staged": 20}, 429, "too_many_staged"),
    ({"bytes": files.ORG_FILE_BYTES - len(PDF) + 1}, 429, "storage_quota_exhausted"),
    ({"obj": _obj(writer="post")}, 422, "access_denied"),
    ({"lock": objects_store.StoreBusy("busy")}, 503, "store_busy"),
])
def test_a_refusal_in_session_b_writes_no_row_and_deletes_no_object(
        world, change, status, code) -> None:
    """Something changes while the put runs. The object stays for the sweep, and the
    audit row names its random part. Mutation: run no check in session B, and
    each case goes red."""
    def _change() -> None:
        for key, value in change.items():
            setattr(world, key, value)

    world.on_put = _change
    assert _code(_call()) == (status, code)
    assert len(world.puts) == 1 and world.rows == [] and world.deletes == []
    [audit] = world.audits
    assert audit["open"] == 1, "the audit row commits in session B"
    assert audit["detail"]["reason"] == code and "file_id" not in audit["detail"]
    assert len(audit["detail"]["key"]) == 32


@pytest.mark.parametrize("change", [
    {"bytes": files.ORG_FILE_BYTES - 10}, {"staged": 20}, {"rate": (30, 30)}])
@pytest.mark.parametrize("photo", [False, True])
def test_a_refusal_before_the_put_leaves_no_object_and_a_photo_counts(
        world, change, photo) -> None:
    """The second review of PR 4249. Near the storage cap, session A lets one byte
    through. The limits run again with the real size before the put, so the
    refusal leaves no object. A photo used the encoder, so it counts toward
    the rate. Mutation: drop ``_check_room``, and the object is put. Or drop the
    ``stored.encoded`` mark, and a loop of photos costs the member nothing."""
    body = _Body(_jpeg()) if photo else _Body()
    body.on_read = lambda: [setattr(world, k, v) for k, v in change.items()]
    status, detail = _call(body, name="a.jpg" if photo else NAME)
    assert status == 429, detail
    assert world.puts == [] and world.rows == []
    [audit] = world.audits
    assert audit["open"] == 1 and "key" not in audit["detail"]
    assert audit["detail"].get("encoder") == (files.ENCODER_RAN if photo else None)


@pytest.mark.parametrize("change", [{"bytes": files.ORG_FILE_BYTES}, {"reach": _viewer()},
                                    {"lock": objects_store.StoreBusy("busy")}])
def test_a_photo_that_session_b_refuses_counts_toward_the_rate(world, change) -> None:
    world.on_put = lambda: [setattr(world, k, v) for k, v in change.items()]
    assert _call(_Body(_jpeg()), name="a.jpg")[0] in (403, 429, 503)
    assert world.audits[-1]["detail"]["encoder"] == files.ENCODER_RAN


def test_a_good_photo_and_a_fault_of_the_store_hold_no_mark_of_the_encoder(world) -> None:
    """A good photo counts once, as ``ok``. A store that does not answer is a fault
    of the server, so it costs the member nothing."""
    assert _call(_Body(_jpeg()), name="a.jpg")[0] == 201
    world.put_error = object_store.ObjectStoreError("the object store refused put: 500")
    assert _call(_Body(_jpeg()), name="a.jpg")[0] == 503
    assert ["encoder" in a["detail"] for a in world.audits] == [False, False]


@pytest.mark.parametrize("change", [{"reach": None}, {"lock": False}])
def test_a_package_that_goes_while_the_bytes_move_is_404(world, change) -> None:
    world.on_put = lambda: [setattr(world, k, v) for k, v in change.items()]
    assert _call() == (404, "Not found")
    assert len(world.puts) == 1 and world.rows == []


def test_the_limits_run_again_under_the_org_lock(world) -> None:
    """The order in session B: the lock, then the limits, then the row."""
    assert _call()[0] == 201
    second = world.trace[world.trace.index("put"):]
    assert second.index("lock") < second.index("limits") < second.index("row")


def test_a_busy_writer_is_503_with_no_second_session(world) -> None:
    body = _Body()
    body.on_read = lambda: invoke._IN_FLIGHT.update({ORG: invoke.WRITERS_PER_ORG})
    assert _code(_call(body)) == (503, "store_busy")
    invoke._IN_FLIGHT.clear()
    assert world.sessions == 2 and world.rows == []
    assert [a["detail"]["reason"] for a in world.audits] == ["store_busy"]


@pytest.mark.parametrize(("error", "code"), [
    (object_store.ObjectStoreDisabled("off"), "files_off"),
    (object_store.ObjectStoreError("the object store refused put: 500"), "store_unavailable"),
    (object_store.ObjectKeyRefused("differs"), "store_unavailable")])
def test_a_fault_of_the_store_is_503_and_writes_no_row(world, error, code) -> None:
    world.put_error = error
    status, detail = _call()
    assert (status, detail["code"]) == (503, code)
    assert "object store refused" not in detail["message"]
    assert world.rows == [] and world.sessions == 2
    assert [a["detail"]["outcome"] for a in world.audits] == ["failed"]


# ── i. The audit row ───────────────────────────────────────────────────────


def test_the_audit_row_holds_no_name_and_the_member_in_lower_case(world) -> None:
    """STU-FILE Q9, and the note of slice 1: ``UPLOAD_RATE_SQL`` compares
    ``user_email`` as plain text, so the row holds it lower-cased and trimmed.
    Mutation: pass ``user.email``, and this goes red."""
    assert _call()[0] == 201
    [audit] = world.audits
    assert audit["user_email"] == ANA_LOW and audit["open"] == 1
    assert audit["detail"] == {
        "op": "upload", "outcome": "ok", "object": "invoice", "field": "pdf", "file_id": FID,
        "size_bytes": len(PDF), "mime": "application/pdf",
        "sha256": hashlib.sha256(PDF).hexdigest(),
        "key": world.rows[0]["object_key"].removeprefix(f"{ORG}/studio-files/")}
    text = json.dumps(audit["detail"])
    assert "secret" not in text and "receipt" not in text
    assert ORG not in text, "the random part of the key only"


@pytest.mark.parametrize("data", [PDF, SVG, b""])
def test_each_audit_row_of_a_refusal_holds_the_member_in_lower_case(world, data) -> None:
    _call(_Body(data))
    world.reach = _viewer()
    _call()
    assert {a["user_email"] for a in world.audits} == {ANA_LOW}
    assert all("receipt" not in json.dumps(a["detail"]) for a in world.audits)


def test_the_values_of_the_audit_row_are_the_values_that_the_rate_reads() -> None:
    up = files._Upload(ORG, ANA_LOW, PID, "invoice", "pdf", NAME)
    detail = files._upload_detail(up, None)
    assert f"detail->>'op' = '{detail['op']}'" in files_store.UPLOAD_RATE_SQL
    assert f"detail->>'outcome' = '{detail['outcome']}'" in files_store.UPLOAD_RATE_SQL


# ── j. One caller puts with the slug ───────────────────────────────────────


def _puts_with_the_slug(source: str) -> bool:
    """True when *source* puts an object with the slug of the upload store: the
    name ``UPLOAD_SLUG``, or its text, as an argument of a ``put_*`` call."""
    if "UPLOAD_SLUG" not in source and "studio-files" not in source:
        return False
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ""
        if not name.startswith(("put_", "_put", "new_key")):
            continue
        for arg in [*node.args, *(k.value for k in node.keywords)]:
            text = ast.unparse(arg)
            if "UPLOAD_SLUG" in text or "studio-files" in text:
                return True
    return False


def test_the_slug_scan_sees_each_form() -> None:
    for src in ("await object_store.put_bytes(files_store.UPLOAD_SLUG, data)",
                "put_bytes('studio-files', data)", "object_store.put_file(app=UPLOAD_SLUG, path=p)",
                "object_store.new_key('studio-files')"):
        assert _puts_with_the_slug(f"async def f():\n    {src}"), src
    assert not _puts_with_the_slug("async def f():\n    await put_bytes('tasks', b'x')")


def test_only_the_upload_route_puts_with_the_upload_slug() -> None:
    """STU-FILE Q1. The sweep of Q9 deletes each object under the slug that no
    row names, so a second writer with that slug would lose its objects.
    Mutation: put with ``UPLOAD_SLUG`` in another module, and this goes red."""
    hits = sorted(
        p.relative_to(_ROOT).as_posix()
        for top in ("apps", "packages", "scripts") for p in (_ROOT / top).rglob("*.py")
        if not {"node_modules", ".venv", "tests"}.intersection(p.parts)
        and _puts_with_the_slug(p.read_text(encoding="utf-8-sig", errors="replace")))
    assert hits == ["apps/services/gateway/gateway/routes/studio/files.py"], hits


def test_the_route_deletes_no_object() -> None:
    """STU-FILE Q9. The sweep is the one module that deletes an object."""
    tree = ast.parse(_ROUTE.read_text(encoding="utf-8"))
    calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    assert [c for c in calls if c.startswith("object_store.")
            and c != "object_store.StoredObject"] \
        and not [c for c in calls if c.endswith(".delete")]


# ── k. The wire ────────────────────────────────────────────────────────────


@pytest.fixture
def client(world) -> TestClient:
    app = FastAPI()
    app.include_router(files.router)
    app.dependency_overrides[get_current_user] = _user
    return TestClient(app)


_URL = f"/studio/packages/{PID}/objects/invoice/files"


def test_the_wire_takes_the_raw_bytes_and_answers_201(world, client) -> None:
    got = client.post(_URL, params={"field": "pdf", "name": NAME}, content=PDF,
                      headers={"content-type": "application/octet-stream"})
    assert got.status_code == 201, got.text
    assert got.json() == {"id": FID, "name": NAME, "mime": "application/pdf",
                          "size_bytes": len(PDF)}
    assert world.puts[0].data == PDF


def test_the_wire_answers_a_dark_org_with_404_and_no_query_check(world, client, monkeypatch):
    """A missing ``field`` and a missing ``name`` must not answer before the
    switch does."""
    monkeypatch.setattr(get_settings(), "studio_file_upload_orgs", "")
    assert client.post(_URL, content=PDF).status_code == 404
    monkeypatch.setattr(get_settings(), "studio_file_upload_orgs", ORG)
    assert client.post(_URL, content=PDF).status_code == 404  # no field
    assert client.post(_URL, params={"field": "pdf"}, content=PDF).status_code == 422  # no name
    assert world.sessions == 0


def test_the_wire_refuses_a_chunked_body_with_no_length(world, client) -> None:
    def _chunks() -> Any:
        yield PDF

    got = client.post(_URL, params={"field": "pdf", "name": NAME}, content=_chunks())
    assert (got.status_code, got.json()["detail"]["code"]) == (413, "file_too_large")


def test_a_busy_answer_names_when_to_try_again(world, client) -> None:
    files._UPLOADS_IN_FLIGHT[ORG] = files.UPLOADS_PER_ORG
    got = client.post(_URL, params={"field": "pdf", "name": NAME}, content=PDF)
    files._UPLOADS_IN_FLIGHT.clear()
    assert got.status_code == 503 and got.headers["retry-after"] == "1"


def test_the_fake_child_writes_what_the_real_one_writes() -> None:
    """The fake of this file runs the pure encode of the real child, so a change
    of the answer of the worker reaches this file too."""
    data = json.loads(asyncio.run(_pure_child(
        ["x", json.dumps(signature_image._spec("capture"))], _png(), 1))[0])["ok"]
    assert base64.b64decode(data["data"]).startswith(b"\xff\xd8\xff")
