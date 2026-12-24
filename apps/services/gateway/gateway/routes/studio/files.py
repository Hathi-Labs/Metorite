"""The files of a record of a Studio app: the serve route (WS-STU D13b) and the
upload route (STU-FILE slice 2).

Spec: ``project-docs/specs/ai_studio.md`` §14 D13b and the row
``ai_studio_rows/STU-FILE.md``. Two routes on the router of ``actions.py``, so
``main.py`` mounts no second router and the gate
``require_feature_router("studio")`` holds (J1)::

    GET  /studio/packages/{pid}/objects/{name}/records/{rid}/files/{fid}
    POST /studio/packages/{pid}/objects/{name}/files?field=<key>&name=<file name>

This module runs no SQL. ``studio/files_store.py`` reads and writes the rows.

**The serve route.** The text from here to "The upload route" is about the
GET.

**The order of the checks** is the door order of ``invoke._check``:

1. The switch ``STUDIO_ORGS`` (404, no session), and the ids and the object
   name (404). A bad UUID names nothing.
2. The owned package, through the shared resolver ``studio/reach.py``. The
   owner of a paused package gets 423, as at the door. STU-RUN-2 (task 6019):
   the owner reads through the PUBLISHED version (``reach.live_package``), as
   at the door. With none published, the serve route gives 404 and the upload
   route gives 409 ``not_published``.
3. The install, behind ``PACKAGE_HOST_ORGS``, when the member owns no such
   package. A viewer takes a slot of ``invoke._reader_slot`` (503
   ``store_busy`` past the cap). ⚠️ The door takes the slot BEFORE it opens a
   session. This route cannot: it knows that the member is a viewer only after
   ``reach_package``, which reads. So the session and two reads run first, and
   the slot bounds the rest (the record read and the bytes). The cap still
   bounds the heavy work, but not the two reads.
4. The object of the package. A viewer needs an installed version that
   declares the object AND declares an action with ``uses`` of
   ``object:<name>.get``. The I1a gate (``invoke._needs_connection``, behind
   ``STUDIO_CONNECTION_GATE_ORGS``) runs here with that action id, and a
   refusal is 404. The type of a field of a viewer is the type of the
   installed version, not of the draft.
5. ``objects_store.get_record`` with the viewer, so the row rules of C8 bind.
6. For a viewer, ``project_record``: the keys of the installed version only.
7. The visible value of a ``file`` field of the object must hold
   ``{"id": <fid>}``. A key that the roles hide, a key of a newer version,
   and an id that another record holds are not in the visible record, so
   they fail here.
8. ``files_store.read_file``, bound to the package, the object, the record,
   the field and the file.
9. D13c round 2 (P0) and D13c-3. A viewer reads a render file only when the
   installed version is the live version of the package
   (``resolve.live_version``), and only when the row of the file holds that
   version (``app_version``). A render (D13c) builds its PDF from the live
   version with each key that some reader may not see left out, and stamps
   that version on the row. A later publish can add a hide or a field, so a
   file of an older version can hold a value that the access of now hides.
   The rule compares version numbers, never two times: a render that read
   version N and committed after the publish of N+1 still holds N. A row with
   no version (NULL) is closed to each viewer. The owner reads each file.
   Fence: ``test_studio_document_render_r8.py``.

**Two kinds of row (STU-FILE Q4 and Q7, slice 4, task 5772).** The rule of
step 9 binds each row whose ``source`` is not ``'upload'``: a render, and a
render from before migration 673 (NULL). An upload row has no version
compare, because it holds no value of the record. Steps 4 to 7 still bind it,
so a later publish that hides the field hides the file too. SHARE-1f: a viewer
of an older version reads an upload only while ``STUDIO_APP_ROLES_ORGS`` holds
the org. Then the store compares the installed access with the stored one, so
no later rule is missed. With the flag off, that viewer gets 404. A staged row
(no record) and a released row never answer: ``read_file`` binds the record
and skips a released row.

**EVERY other failure is 404, with one body.** Another org, no row access, an
uninstalled or paused install, a deleted record, a hidden key and a bad id
cannot be told apart. The two other answers are the 423 of the owner (the
owner knows the package) and the 503 of a viewer past the reader cap.

**The answer of a row with ``content``** (a render). The bytes, with the type
of the row. ``Content-Disposition`` is ``inline`` for ``application/pdf``
only, and ``attachment`` for each other type. ``X-Content-Type-Options:
nosniff``, and ``Cache-Control: private, no-store`` because the answer is for
one member.

**The answer of a row with ``object_key``** (an upload, STU-FILE Q7). The
route reads the row, CLOSES the session, and only then opens the object with
``object_store.iter_chunks`` and the session org. So no database session
stays open while the bytes stream. The answer streams with ``Content-Length``
of ``size_bytes``, ``Content-Disposition: attachment`` for each type (a PDF
too), ``Content-Security-Policy: sandbox``, ``nosniff`` and ``private,
no-store``. ``ObjectNotFound`` gives the one 404 body. ``ObjectStoreDisabled``
gives 503 ``files_off``, and another fault of the store 503
``store_unavailable``. Each comes only after each check of the door passed,
so it tells no one of a file that they cannot read.

**The stream slot.** An upload row takes a slot of :data:`STREAMS_PER_ORG`
and :data:`STREAMS_TOTAL`, in the shape of ``invoke._slot``, past the cap
503 ``store_busy``. The kind of a row is known only after the read, so the
route takes the slot after the session closes and before it opens the
object, and a render row takes none (row deviation, task 5772). The slot
stays taken until the body of the store is closed. :class:`_HeldStream` gives
it back once: at the end of the stream, when the client stops reading, at a
fault of the store, and when the answer is dropped unread. A read that is
still in flight keeps the slot, so clients that leave a slow store never pass
the cap. The reader slot of a viewer bounds the database sessions, so it goes
back when the session closes. A slow download then never takes the reads of
the other members of the org.

The org and the member come from the session, never from the path or a body.

**The upload route (STU-FILE Q2, slice 2, task 5770).** The body is the bytes
of one file. The route names no record: it writes a STAGED row, and a later
create or update of the member claims it (Q3). Dark behind
``STUDIO_FILE_UPLOAD_ORGS``. The order of the checks:

1. The switches ``STUDIO_ORGS`` and ``STUDIO_FILE_UPLOAD_ORGS`` (404), then the
   ids, the field key (404) and the name (422 ``file_invalid``).
2. ``Content-Length`` (413 ``file_too_large``), the store (503 ``files_off``)
   and the residency (409 ``residency_refused``).
3. The upload slots of the member and the org (503 ``store_busy``). A slot goes
   back when the request ends.
4. Session A: the door (:func:`_may_upload`), then the limits
   (:func:`_over_limit`). No step before this one opens a session.
5. The body, the sniff and the encode, with NO session open. The magic bytes
   decide the type. An image goes through ``encode_capture``, so no EXIF and no
   GPS tag survives, and the type of the RESULT is the stored type. Then the
   limits again with the real size (:func:`_check_room`), so a refusal leaves
   no object. Then the put, with no session open.
6. A writer slot, then session B: the door again, the ``apps`` row and the org
   lock (``objects_store.lock_package``), the limits again, the staged row and
   the audit row. All of it commits together.

**The upload of a member who does not own the app (SHARE-1f, task 6600).** While
``STUDIO_APP_ROLES_ORGS`` holds the org, :func:`_viewer_refusal` opens the route
for a member whose role writes the object. It asks the helpers of the door:
``viewer.may_save`` and ``objects_store.object_scope``. A field that is no file field
of the INSTALLED version gets the one text of a field that takes no file. A key
that no write of the member sets (``Scope.closed_keys``) is refused. That holds a
sensitive key too, if a file field ever takes a level (SHARE-2a refuses one
today). The claim binds the member who uploaded, so nobody attaches the file of
another member. A staged row answers nobody. Flag off: ``read_only``.
The uploads of such a member take at most one part of :data:`MEMBER_FILE_SHARE` of
the org total, counted over all apps of the org under the same lock.
Fences: part m of ``test_studio_file_upload_r8.py``.

Each upload that reaches session A writes one ``app_audit`` row, also a refused
one. The row holds ids, the type, the size and the digest. It never holds the
name of the file or its bytes. After a put, it holds the random part of the
object key (``key``), so the sweep knows which objects the database saw. A
refusal after the put leaves the object, and the sweep (Q9) deletes it. No code
of this module deletes one.
Fences: ``test_studio_file_upload.py`` and ``test_studio_file_upload_r8.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import threading
import unicodedata
import uuid
import weakref
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from acb_auth import UserContext, get_current_user
from acb_common import object_store, studio_residency
from acb_common.studio_access import AccessChanged, Viewer
from acb_common.studio_fields import NAME_PATTERN, storable_text
from acb_common.studio_manifest import parse_uses
from acb_skills.untrusted import is_invisible
from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from gateway import signature_image
from gateway.app_requests import JOINERS
from gateway.db import tenant_session as _tenant_session
from gateway.package_host import resolve as _resolve
from gateway.package_host import viewer as _viewer
from gateway.routes.apps._common import record_app_audit_bound, record_app_audit_in
from gateway.routes.studio import flags
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.invoke import (
    ACCESS_DENIED,
    BUSY_RETRY_AFTER,
    CONNECTION_STATUS,
    CONNECTION_TEXT,
    FIELD_INVALID,
    NEEDS_CONNECTION,
    NOT_DECLARED,
    NOT_PUBLISHED,
    NOT_PUBLISHED_STATUS,
    NOT_PUBLISHED_TEXT,
    OBJECT_MISSING,
    PACKAGE_PAUSED,
    PAUSED_STATUS,
    PAUSED_TEXT,
    READ_BUSY_MESSAGE,
    READ_ONLY,
    REFUSALS,
    STORE_BUSY,
    _access_changed,
    _Fail,
    _needs_connection,
    _Outcome,
    _reader_slot,
    _refusal_detail,
    _refused,
    _slot,
    _writer_slot,
)
from gateway.routes.studio.invoke import (
    _busy as _write_busy,
)
from gateway.studio import files_store, objects_store
from gateway.studio.reach import Reach, live_package, reach_package
from starlette.requests import ClientDisconnect

__all__ = ["router"]

_NAME = re.compile(NAME_PATTERN, re.ASCII)
_ASCII_NAME = re.compile(r"[^A-Za-z0-9._-]")
#: The one type that a browser shows in the page. Each other type downloads.
INLINE_MIME = "application/pdf"

#: STU-FILE Q7. The streams of upload bytes in flight, for one org and in the
#: process, in the shape of ``invoke._slot``: the first stream of an org
#: always gets a slot. The gateway runs one uvicorn worker, so the count of
#: the process is the count of the box.
STREAMS_PER_ORG = 3
STREAMS_TOTAL = 6
#: The streams in flight, by org. An org with none has no entry.
_STREAMS_IN_FLIGHT: dict[str, int] = {}
#: STU-FILE Q2 and Q7. The 503 of a store that is off, and of a store fault.
FILES_OFF = "files_off"
FILES_OFF_TEXT = "File uploads are not ready for this workspace yet."
STORE_UNAVAILABLE = "store_unavailable"
STORE_UNAVAILABLE_TEXT = "The file store did not answer, so try again in a moment."
#: STU-FILE Q5. The headers of an upload row: the browser never runs it.
UPLOAD_CSP = "sandbox"

# ── STU-FILE Q5: the limits of an upload ─────────────────────────────────────

#: The bytes of one upload, in. The encoder of D24a takes the same number.
MAX_UPLOAD_BYTES = signature_image.MAX_CAPTURE_UPLOAD_BYTES
#: The uploads in flight, for one member, for one org and in the process.
UPLOADS_PER_MEMBER = 2
UPLOADS_PER_ORG = 3
UPLOADS_TOTAL = 6
#: The staged files of one member at one time: as many as a ``many`` field holds.
MAX_STAGED = 20
#: The uploads of one member in one package, in a minute and in a day.
UPLOADS_PER_MINUTE = 30
UPLOADS_PER_DAY = 500
#: The bytes of each file row of one org. D108 item 5 pools 5 GB for each seat.
#: The gateway reads no seat count until PLN-15, so it counts one seat (owner
#: question Q1, 2026-12-09).
ORG_FILE_BYTES = 5 * 1024 * 1024 * 1024
#: SHARE-1f. The part of :data:`ORG_FILE_BYTES` that the uploads of one member
#: take, over all apps of the org: one of 10. It binds an upload to an app that
#: the member does not own.
MEMBER_FILE_SHARE = 10
#: The codes of the refusals, and one sentence that names the next step.
FILE_INVALID = "file_invalid"
FILE_TOO_LARGE = "file_too_large"
FILE_TYPE = "file_type"
RESIDENCY_REFUSED = "residency_refused"
ENCODER_BUSY = "busy"
TOO_MANY_STAGED = "too_many_staged"
UPLOAD_RATE = "upload_rate"
STORAGE_QUOTA = "storage_quota_exhausted"
CLIENT_GONE = "client_gone"
NAME_TEXT = (
    f"The name of a file holds 1 to {files_store.MAX_NAME} visible characters, so rename "
    "the file, then try again.")
TOO_LARGE_TEXT = (
    f"This file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB, so choose a smaller file.")
PDF_TOO_LARGE_TEXT = (
    f"This PDF is larger than {files_store.MAX_FILE_BYTES // 1_000_000} MB, so choose a "
    "smaller file.")
TYPE_TEXT = "A file is a PDF, a PNG or a JPEG."
UPLOAD_BUSY_TEXT = "Other uploads run now, so try this upload again in a moment."
ENCODER_BUSY_TEXT = (
    "This photo cannot be read now, so try again in a moment, or choose a smaller photo.")
UPLOAD_FIELD_TEXT = "Field `{key}` of this app takes no file, so open the app again."
#: SHARE-1f. The refusal of a field that no write of the member sets.
UPLOAD_CLOSED_TEXT = "Your roles in this app cannot set `{key}` of `{name}`."
STAGED_TEXT = (
    f"You have {MAX_STAGED} uploaded files that no record holds yet. Save them in a record, "
    f"or wait {files_store.STAGED_HOURS} hours, then try again.")
MINUTE_TEXT = (
    f"You can upload {UPLOADS_PER_MINUTE} files in a minute in one app, so wait a minute, "
    "then try again.")
DAY_TEXT = (
    f"You can upload {UPLOADS_PER_DAY} files in a day in one app, so try again tomorrow.")
QUOTA_TEXT = "This workspace is at its storage limit. Remove old files, then try again."
MEMBER_QUOTA_TEXT = (
    "Your files are at the storage limit of one member. Remove old files that you added, "
    "then try again tomorrow, or ask the owner of the app.")
GONE_TEXT = "The upload stopped before its end, so send the file again."

#: The uploads in flight, by org, and by ``<org>/<member>``.
_UPLOADS_IN_FLIGHT: dict[str, int] = {}
_MEMBER_UPLOADS: dict[str, int] = {}
#: Q5, the encoder. ``signature_image`` runs 2 children, and avatars and email
#: signatures share them. Studio takes this semaphore first, so it holds at
#: most one of them. It is a ``threading`` one, as the slot of that module is,
#: so a second event loop starts no extra child.
_STUDIO_ENCODE = threading.BoundedSemaphore(1)
_ENCODE_POLL_S = 0.1
#: The members, as ``<org>/<member>``, that hold the encoder or wait for it.
#: Each member has ONE place, so a member with two slow photos never fills the
#: queue of every tenant (review of PR 4249). ``_LAST_ENCODER`` is the member
#: that held the encoder last. That member lets each other waiting member go
#: first, so a loop of slow photos of one member holds no other member out.
_ENCODING: set[str] = set()
_LAST_ENCODER = ""
#: The mark of an audit row whose photo used the encoder and was refused, there
#: or at a limit after it. ``files_store.UPLOAD_RATE_SQL`` counts it, so a loop of
#: refused photos meets the rate. A fault of this server never gets it.
ENCODER_RAN = "ran"

#: The magic bytes that the sniff reads, at offset 0.
_PDF_MAGIC = b"%PDF-"
_IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")
_PDF_MIME = "application/pdf"
#: The extensions of each stored type. The first one goes on a stored name.
_EXTENSIONS: dict[str, tuple[str, ...]] = {
    _PDF_MIME: (".pdf",), "image/png": (".png",), "image/jpeg": (".jpg", ".jpeg")}
_IMAGE_EXTENSIONS = frozenset(_EXTENSIONS["image/png"] + _EXTENSIONS["image/jpeg"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=NOT_FOUND)


def _uuid(raw: str) -> str:
    try:
        return str(uuid.UUID(raw))
    except (ValueError, TypeError, AttributeError):
        raise _not_found() from None


def _get_action(manifest: dict[str, Any], object_name: str) -> str | None:
    """The id of the first action with ``uses`` of ``object:<object_name>.get``,
    or None. A viewer needs it, as the door needs it for a ``get`` of the
    object. The id feeds the I1a gate."""
    actions = manifest.get("actions")
    if not isinstance(actions, list):
        return None
    for entry in actions:
        ref = parse_uses(entry.get("uses")) if isinstance(entry, dict) else None
        if ref is not None and ref.source == "object" and ref.object == object_name \
                and ref.op == "get" and isinstance(entry.get("id"), str):
            return str(entry["id"])
    return None


def _declares_get(manifest: dict[str, Any], object_name: str) -> bool:
    """True when the manifest declares a ``get`` action of the object."""
    return _get_action(manifest, object_name) is not None


def _holds_file(value: Any, file_id: str) -> bool:
    """True when the visible value of a ``file`` field names *file_id*. The
    value is ``{"id": ...}``, or a list of such objects for a ``many`` field."""
    items = value if isinstance(value, list) else [value]
    return any(isinstance(item, dict) and item.get("id") == file_id for item in items)


def disposition(mime: str, name: str, *, attachment: bool = False) -> str:
    """The ``Content-Disposition`` value: ``inline`` for a PDF, else
    ``attachment``. *attachment* gives ``attachment`` for each type (an
    upload, STU-FILE Q5). The name goes as an ASCII fallback and as
    ``filename*``."""
    kind = "inline" if mime == INLINE_MIME and not attachment else "attachment"
    plain = _ASCII_NAME.sub("_", name)[:100] or "file"
    return f"{kind}; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


def _stream_slot(org: str) -> contextlib.AbstractContextManager[bool]:
    """STU-FILE Q7. One slot of the streams of *org*: :data:`STREAMS_PER_ORG`
    and :data:`STREAMS_TOTAL`."""
    return _slot(_STREAMS_IN_FLIGHT, org, True, STREAMS_PER_ORG, STREAMS_TOTAL)


def _busy() -> HTTPException:
    return HTTPException(status_code=503, detail={"code": STORE_BUSY, "message": READ_BUSY_MESSAGE},
                         headers={"Retry-After": BUSY_RETRY_AFTER})


def _store_down(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=503, detail={"code": code, "message": message},
                         headers={"Retry-After": BUSY_RETRY_AFTER})


class _HeldStream:
    """STU-FILE Q7. The chunks of one upload, and the slots that the stream
    holds. The slots go back ONCE: at the last chunk, at a fault or a cancel
    of a read, at :meth:`aclose`, and, as the last resort, when the stream is
    dropped unread. An async generator that never starts never runs its
    ``finally``, so a ``weakref.finalize`` holds the last case."""

    def __init__(self, chunks: AsyncIterator[bytes], held: contextlib.ExitStack) -> None:
        self._chunks = chunks
        # The callback names the stack, never this object, so it can run.
        self._release = weakref.finalize(self, held.close)

    def release(self) -> None:
        """Give the slots back. A second call does nothing."""
        self._release()

    def __aiter__(self) -> _HeldStream:
        return self

    async def __anext__(self) -> bytes:
        try:
            return await self._chunks.__anext__()
        except BaseException:
            # The end of the stream, a fault of the store, or a cancel.
            await self.aclose()
            raise

    async def aclose(self) -> None:
        """Close the chunks of the store, and give the slots back once the
        body is closed. A cancel can end the wait while a read is in flight,
        and the slots then go back when the thread of the close ends."""
        try:
            close = getattr(self._chunks, "aclose", None)
            if close is not None:
                await close()
        finally:
            closing = getattr(self._chunks, "closing", None)
            if closing is None or closing.done():
                self.release()
            else:
                closing.add_done_callback(lambda _done: self.release())


class _UploadResponse(StreamingResponse):
    """A stream that closes its chunks when the send ends in any way: the last
    chunk, a client that stops reading (``ClientDisconnect``), or a cancel."""

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            body = self.body_iterator
            if isinstance(body, _HeldStream):
                await body.aclose()


@router.get("/packages/{package_id}/objects/{object_name}/records/{record_id}/files/{file_id}")
async def get_record_file(
    package_id: str,
    object_name: str,
    record_id: str,
    file_id: str,
    user: UserContext = Depends(get_current_user),
) -> Response:
    """The bytes of the file *file_id* of the record *record_id*, for a member
    who reads the record and the file field."""
    org = user.organization_id
    if not flags.studio_allowed(org):
        raise _not_found()
    pid, rid, fid = _uuid(package_id), _uuid(record_id), _uuid(file_id)
    if not _NAME.fullmatch(object_name or ""):
        raise _not_found()
    async with _tenant_session() as db:
        reached = await reach_package(db, user.email, org, pid)
        if reached is None:
            raise _not_found()
        if reached.paused:
            raise HTTPException(status_code=PAUSED_STATUS, detail={
                "code": PACKAGE_PAUSED, "message": PAUSED_TEXT})
        package = await _runs(db, reached)
        if package is None:
            raise _not_found()
        with _reader_slot(str(org or ""), reached.app is not None) as admitted:
            if reached.app is not None and not admitted:
                raise _busy()
            found = await _read(db, user, package, reached.app is not None,
                                object_name, pid, rid, fid)
    # The session is closed. No byte of an upload is read while it is open.
    if found is None:
        raise _not_found()
    return await file_response(found, str(org or ""))


async def file_response(found: files_store.RecordFile, org: str) -> Response:
    """The answer with the bytes of *found*, a file that the caller may read.
    No session is open here. The backup of the data uses it too (STU-MCP S3a-2)."""
    if found.object_key is None:
        if found.content is None:
            raise _not_found()
        return Response(content=found.content, media_type=found.mime, headers={
            "Content-Disposition": disposition(found.mime, found.name),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        })
    with contextlib.ExitStack() as slots:
        chunks = await _open(found, org, slots)
        stream = _HeldStream(chunks, slots.pop_all())
    return _UploadResponse(stream, media_type=found.mime, headers={
        "Content-Length": str(found.size_bytes),
        "Content-Disposition": disposition(found.mime, found.name, attachment=True),
        "Content-Security-Policy": UPLOAD_CSP,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


async def _open(found: files_store.RecordFile, org: str,
                slots: contextlib.ExitStack) -> AsyncIterator[bytes]:
    """STU-FILE Q7. Take a stream slot, then open the object of an upload row
    with the session org. Each check of the door passed before this runs. A
    refusal raises, and the caller's stack gives each slot back."""
    if not slots.enter_context(_stream_slot(org)):
        raise _busy()
    try:
        return await object_store.iter_chunks(str(found.object_key), organization_id=org)
    except (object_store.ObjectNotFound, object_store.ObjectKeyRefused):
        raise _not_found() from None
    except object_store.ObjectStoreDisabled:
        raise _store_down(FILES_OFF, FILES_OFF_TEXT) from None
    except object_store.ObjectStoreError:
        raise _store_down(STORE_UNAVAILABLE, STORE_UNAVAILABLE_TEXT) from None


async def _runs(db: Any, reached: Reach) -> Any:
    """What the member of *reached* RUNS (STU-RUN-2): the installed version of
    a viewer, or the package of the owner with its PUBLISHED manifest. None for
    an owner whose app has no published version. A draft never decides here."""
    if reached.owned is not None:
        return await live_package(db, reached.owned)
    return reached.app


async def _read(db: Any, user: UserContext, package: Any, is_viewer: bool,
                object_name: str, pid: str, rid: str, fid: str) -> files_store.RecordFile | None:
    """Steps 4 to 8 of the order above. None means 404. A busy store raises 503."""
    action = _get_action(package.manifest, object_name)
    who = _viewer.row_viewer(user.email, package, user.organization_id)
    if is_viewer and (object_name not in package.object_names or action is None):
        return None
    # I1a: the same helper as the door. A refusal hides the file (404). SHARE-1f:
    # with the roles on, the approval of the install meets an `org` need here too,
    # as in `_may_upload`. With the flag off, such a need hides the file as before.
    install = package if is_viewer and who.installed is not None else None
    if await _needs_connection(db, user.email, package.manifest, action or "",
                               org=user.organization_id, install=install):
        return None
    obj = await objects_store.get_object_by_name(db, object_name, package_id=pid)
    if obj is None:
        return None
    live = None
    if is_viewer:
        # D13c round 2 (P0): a viewer reads a file only at the live version.
        live = await _resolve.live_version(db, app_id=pid)
        # SHARE-1f: with the roles on, the store compares the access itself, so an
        # upload stays open at an older version. A render never does (see below).
        if live is None or (live.version != package.version and who.installed is None):
            return None
    try:
        rec = await objects_store.get_record(db, obj.id, rid, package_id=pid, viewer=who)
    except AccessChanged:
        return None  # SHARE-1a: the access changed after the install, so no file
    except objects_store.StoreBusy:
        raise HTTPException(
            status_code=503, detail={"code": STORE_BUSY, "message": READ_BUSY_MESSAGE},
            headers={"Retry-After": BUSY_RETRY_AFTER}) from None
    except objects_store.ObjectStoreError:
        return None
    if rec is None:
        return None
    if is_viewer:
        rec = package.project_record(obj.name, rec)
        types = package.field_types(obj.name)
    else:
        types = {f.key: f.type for f in obj.fields}
    for key, kind in types.items():
        if kind == "file" and key in rec.data and _holds_file(rec.data[key], fid):
            try:
                found = await files_store.read_file(
                    db, package_id=pid, object_id=obj.id, record_id=rid,
                    field_key=key, file_id=fid)
            except files_store.FileStoreError:
                return None
            # D13c round 2 (P0) and D13c-3: a render of another version, or of
            # no known version, may hold a value that the access of now
            # hides, so a viewer gets none. Compare the numbers, never times.
            # STU-FILE Q4: an upload holds no value of the record, so it has no
            # version compare. A NULL source is a render from before 673.
            if found is not None and live is not None \
                    and found.source != files_store.SOURCE_UPLOAD \
                    and not found.app_version == live.version == package.version:
                return None
            return found
    return None


# ── The upload route (STU-FILE slice 2) ──────────────────────────────────────


@dataclass(frozen=True)
class _Upload:
    """One upload: the org and the member of the session, and the place that
    the path and the query name. *member* is lower-cased and trimmed, the form
    that ``files_store.UPLOAD_RATE_SQL`` compares."""

    org: str
    member: str
    package_id: str
    object_name: str
    field: str
    name: str


@dataclass(frozen=True)
class _Stored:
    """The bytes to store, after the sniff and the encode. *encoded* says that
    they used the encoder."""

    data: bytes
    mime: str
    name: str
    encoded: bool = False


class _Refuse(Exception):
    """A refusal between the two sessions. It carries the :class:`_Fail`, and
    *encoded* says that the photo used the encoder first."""

    def __init__(self, fail: _Fail, *, encoded: bool = False) -> None:
        super().__init__(fail.reason)
        self.fail = fail
        self.encoded = encoded


def _answer(status: int, code: str, message: str, *, outcome: str = "refused",
            retry_after: str | None = None) -> _Fail:
    headers = None if retry_after is None else {"Retry-After": retry_after}
    return _Fail(outcome, code, HTTPException(
        status_code=status, detail={"code": code, "message": message}, headers=headers))


def _extension(name: str) -> str:
    """The last extension of *name* in lower case with its dot, or ``""``."""
    stem, dot, ext = name.rpartition(".")
    return f".{ext.lower()}" if dot and stem else ""


#: The characters that draw nothing and that ``is_invisible`` does not hold, for
#: they count as letters: the four Hangul fillers, and the blank of Braille.
_BLANKS = frozenset("\u115f\u1160\u3164\uffa0\u2800")
#: The categories that draw nothing alone: each space, control and format
#: character, and each mark that sits on another character.
_NO_INK = ("Z", "C", "Mn", "Me")


def _hides(name: str) -> bool:
    """True when *name* holds a character that a card cannot show.

    The rule is ``is_invisible`` less ``app_requests.JOINERS``, as on the card. A
    joiner (U+200C, U+200D) must follow a letter with no case, or a mark. Hindi,
    Tamil and Urdu use it there, and no Latin name does."""
    before = ""
    for ch in name:
        joins = ch in JOINERS and before and unicodedata.category(before) in ("Lo", "Mn", "Mc")
        if ch in _BLANKS or unicodedata.category(ch) in ("Cc", "Zl", "Zp") \
                or (is_invisible(ch) and not joins):
            return True
        before = ch
    return False


def _check_name(name: str) -> str:
    """*name* when a card can show all of it (Q3), else 422 ``file_invalid``. A
    name that is blank to the eye is refused too."""
    shows = any(not unicodedata.category(ch).startswith(_NO_INK) for ch in name)
    if not 1 <= len(name) <= files_store.MAX_NAME or not storable_text(name) \
            or not shows or _hides(name):
        raise _answer(422, FILE_INVALID, NAME_TEXT).error
    return name


def _check_length(request: Request) -> None:
    """413 before the body read: no ``Content-Length``, or one over the cap."""
    raw = request.headers.get("content-length") or ""
    if not (raw.isascii() and raw.isdigit()) or len(raw) > 12 or int(raw) > MAX_UPLOAD_BYTES:
        raise _answer(413, FILE_TOO_LARGE, TOO_LARGE_TEXT).error


def _check_store(org: str) -> None:
    """The store is on (503 ``files_off``), and the residency of the org allows
    its region (409 ``residency_refused``)."""
    if not object_store.enabled():
        raise _store_down(FILES_OFF, FILES_OFF_TEXT)
    try:
        studio_residency.require_path(org, "object_store")
    except studio_residency.ResidencyRefusal as exc:
        raise _answer(409, RESIDENCY_REFUSED, str(exc)).error from None


@contextlib.contextmanager
def _upload_slots(org: str, member: str) -> Iterator[bool]:
    """Q5. One slot of *member* and one of *org*, in the shape of
    ``invoke._slot``. Yields True when the upload holds both. The first upload
    of an org always gets its slot."""
    # The total of the member counter never binds: the org counter holds it.
    with _slot(_MEMBER_UPLOADS, f"{org}/{member}", True, UPLOADS_PER_MEMBER, 1 << 30) as mine, \
            _slot(_UPLOADS_IN_FLIGHT, org, mine, UPLOADS_PER_ORG, UPLOADS_TOTAL) as admitted:
        yield admitted


def _write_action(manifest: dict[str, Any], object_name: str) -> str | None:
    """The id of the first action with ``uses`` of ``object:<object_name>.create``
    or ``.update``, or None. An upload needs it, as the door needs it for the
    write that claims the file. The id feeds the I1a gate."""
    actions = manifest.get("actions")
    for entry in actions if isinstance(actions, list) else []:
        ref = parse_uses(entry.get("uses")) if isinstance(entry, dict) else None
        if ref is not None and ref.source == "object" and ref.object == object_name \
                and ref.op in ("create", "update") and isinstance(entry.get("id"), str):
            return str(entry["id"])
    return None


def _viewer_refusal(app: _viewer.InstalledApp, who: Viewer, up: _Upload,
                    obj: objects_store.StudioObject) -> _Fail | None:
    """SHARE-1f. The refusal of an upload to *obj* by a member who does not own
    the app, or None. The caller asked ``viewer.door_saves`` first. *who* comes from
    ``viewer.row_viewer``, so the roles are those of the install now. The store
    checks the record again when a write claims the file."""
    if app.field_types(obj.name).get(up.field) != "file":
        return _refused(FIELD_INVALID, UPLOAD_FIELD_TEXT.format(key=up.field), field=up.field)
    try:
        # The stored grants equal the installed ones that ``may_save`` read.
        scope = objects_store.object_scope(who, obj)
    except AccessChanged:
        return _access_changed()
    if up.field in scope.closed_keys():
        return _refused(ACCESS_DENIED, UPLOAD_CLOSED_TEXT.format(key=up.field, name=obj.name),
                        field=up.field)
    return None


@dataclass(frozen=True)
class _Target:
    """The object of an upload that the door opens. *shared* says that the member
    does not own the app (:func:`_over_limit`)."""

    obj: objects_store.StudioObject
    shared: bool


async def _may_upload(db: Any, user: UserContext, up: _Upload
                      ) -> tuple[_Fail | None, _Target | None]:
    """The door of an upload (Q2 step 7), in the order of ``invoke._check``: the
    refusal, or the target. A package that the member cannot read raises 404,
    and the caller writes no audit row, as at the door."""
    reached = await reach_package(db, user.email, user.organization_id, up.package_id)
    if reached is None:
        raise _not_found()
    if reached.paused:
        return _answer(PAUSED_STATUS, PACKAGE_PAUSED, PAUSED_TEXT), None
    package = await _runs(db, reached)
    if package is None:
        return _answer(NOT_PUBLISHED_STATUS, NOT_PUBLISHED, NOT_PUBLISHED_TEXT), None
    manifest = package.manifest
    action = _write_action(manifest, up.object_name)
    unmet = await _needs_connection(db, user.email, manifest, action or "",
                                    org=user.organization_id, install=reached.app)
    if unmet is not None:
        out = _Outcome(action=action or "", refusal=NEEDS_CONNECTION, unmet=unmet)
        return _Fail("refused", NEEDS_CONNECTION, HTTPException(
            status_code=CONNECTION_STATUS, detail=_refusal_detail(out, CONNECTION_TEXT))), None
    if action is None:
        return _answer(403, NOT_DECLARED, REFUSALS[NOT_DECLARED]), None
    app = reached.app
    who = None if app is None else _viewer.row_viewer(user.email, app, user.organization_id)
    if app is not None and who is not None and not await _viewer.door_saves(
            db, app, who, up.object_name):
        # J2a: no write of this viewer claims a file. SHARE-1f: a role that writes
        # the object opens the upload, behind STUDIO_APP_ROLES_ORGS.
        return _answer(403, READ_ONLY, REFUSALS[READ_ONLY]), None
    obj = await objects_store.get_object_by_name(db, up.object_name, package_id=up.package_id)
    if obj is None:
        return _Fail("not_found", OBJECT_MISSING, _not_found()), None
    if app is not None and who is not None:
        fail = _viewer_refusal(app, who, up, obj)
        if fail is not None:
            return fail, None
    if not any(f.key == up.field and f.type == "file" for f in obj.fields):
        return _refused(FIELD_INVALID, UPLOAD_FIELD_TEXT.format(key=up.field),
                        field=up.field), None
    if obj.writer is not None:
        # Only its logic module writes the object, so no write claims a file.
        return _refused(ACCESS_DENIED, str(objects_store.option_refusal(obj))), None
    return None, _Target(obj, shared=app is not None)


async def _over_limit(db: Any, up: _Upload, size: int, *, shared: bool) -> _Fail | None:
    """Q5. The limit that one more file of *size* bytes passes, or None. Session
    A asks it before the body read. Session B asks it again under the org lock,
    so the answer is exact for any number of processes. *shared* says that the
    member does not own the app, so :data:`MEMBER_FILE_SHARE` binds too."""
    minute, day = await files_store.upload_rate(db, up.member, package_id=up.package_id)
    if minute >= UPLOADS_PER_MINUTE:
        return _answer(429, UPLOAD_RATE, MINUTE_TEXT, retry_after="60")
    if day >= UPLOADS_PER_DAY:
        return _answer(429, UPLOAD_RATE, DAY_TEXT)
    if await files_store.staged_count(db, up.member) >= MAX_STAGED:
        return _answer(429, TOO_MANY_STAGED, STAGED_TEXT)
    used, mine = await files_store.used_bytes(db, up.member)
    if used + size > ORG_FILE_BYTES:
        return _answer(429, STORAGE_QUOTA, QUOTA_TEXT)
    if shared and mine + size > ORG_FILE_BYTES // MEMBER_FILE_SHARE:
        return _answer(429, STORAGE_QUOTA, MEMBER_QUOTA_TEXT)
    return None


def _upload_detail(up: _Upload, fail: _Fail | None, stored: _Stored | None = None,
                   file_id: str | None = None, put: object_store.StoredObject | None = None, *,
                   encoded: bool = False) -> dict[str, Any]:
    """Q9. The audit row of one upload. It never holds the name of the file or
    its bytes. ``op``, ``outcome`` and ``encoder`` are the values that the rate
    reads (``files_store.UPLOAD_RATE_SQL``). *encoded* marks a photo that the
    encoder refused, and *stored* one that a limit refused after it. ``key`` is
    the random part of the key of *put*."""
    detail: dict[str, Any] = {"op": "upload", "object": up.object_name, "field": up.field,
                              "outcome": "ok" if fail is None else fail.outcome}
    if fail is not None and fail.reason is not None:
        detail["reason"] = fail.reason
    if stored is not None:
        detail["size_bytes"], detail["mime"] = len(stored.data), stored.mime
    if put is not None:
        detail["key"] = put.key.rsplit("/", 1)[1]
    if file_id is not None and put is not None:
        detail["file_id"], detail["sha256"] = file_id, put.sha256
    if fail is not None and (encoded or (stored is not None and stored.encoded)):
        detail["encoder"] = ENCODER_RAN
    return detail


async def _audit_alone(up: _Upload, fail: _Fail, stored: _Stored | None = None,
                       put: object_store.StoredObject | None = None, *,
                       encoded: bool = False) -> None:
    """The audit row of a refusal while no session is open."""
    await record_app_audit_bound(
        app_id=up.package_id, user_email=up.member, kind="action",
        detail=_upload_detail(up, fail, stored, put=put, encoded=encoded))


async def _upload_body(request: Request) -> bytes:
    """The bytes of the body. The read stops at the first chunk past
    :data:`MAX_UPLOAD_BYTES`, so the route never holds more than one chunk over
    the cap."""
    data = bytearray()
    try:
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
                raise _Refuse(_answer(413, FILE_TOO_LARGE, TOO_LARGE_TEXT))
            data += chunk
    except ClientDisconnect:
        raise _Refuse(_answer(400, CLIENT_GONE, GONE_TEXT, outcome="failed")) from None
    return bytes(data)


def _sniff(data: bytes, name: str) -> str:
    """``"pdf"`` or ``"image"``, from the magic bytes, else 415 ``file_type``.

    The bytes decide the type, and the name never does. One refusal reads the
    name: a PDF name on image bytes, or an image name on PDF bytes. Such a file
    is not what the member picked, so the route takes neither reading of it."""
    kind = "pdf" if data.startswith(_PDF_MAGIC) else \
        "image" if data.startswith(_IMAGE_MAGIC) else None
    claims = _extension(name)
    lies = (kind == "image" and claims in _EXTENSIONS[_PDF_MIME]) or (
        kind == "pdf" and claims in _IMAGE_EXTENSIONS)
    if kind is None or lies:
        raise _Refuse(_answer(415, FILE_TYPE, TYPE_TEXT))
    return kind


def _stored_name(name: str, mime: str) -> str:
    """*name* with an extension of the stored type *mime*. The encoder can turn
    a PNG into a JPEG, and the name must agree with the bytes."""
    own, claims = _EXTENSIONS[mime], _extension(name)
    if claims in own:
        return name
    known = claims in _IMAGE_EXTENSIONS or claims in _EXTENSIONS[_PDF_MIME]
    stem = name[:-len(claims)] if known else name
    return stem[:files_store.MAX_NAME - len(own[0])] + own[0]


async def _wait_until(taken: Callable[[], bool], end: float) -> None:
    """Try *taken* until it answers True. Past the loop time *end*, 503 ``busy``."""
    loop = asyncio.get_running_loop()
    while not taken():
        if loop.time() >= end:
            raise _Refuse(_encoder_busy())
        await asyncio.sleep(_ENCODE_POLL_S)


def _encode_wait() -> float:
    """The seconds that a photo waits for the encoder of Studio. It is longer than
    one member can hold it: the wait for a shared child, the decode until its
    kill, and the reap. So with the turn rule, one slow photo of another
    member never costs this member a 503 (second review of PR 4249)."""
    hold = signature_image.SLOT_WAIT_S + signature_image.TIMEOUT_S + signature_image._REAP_S
    return hold + 10 * _ENCODE_POLL_S


@contextlib.asynccontextmanager
async def _encode_slot(up: _Upload) -> AsyncIterator[None]:
    """Q5. The one encode of Studio, and the one place of the member of *up*
    (:data:`_ENCODING`). A wait past :func:`_encode_wait` is 503 ``busy``."""
    global _LAST_ENCODER
    me = f"{up.org}/{up.member}"

    def place() -> bool:
        if me in _ENCODING:
            return False
        _ENCODING.add(me)
        return True

    def encoder() -> bool:
        if me == _LAST_ENCODER and len(_ENCODING) > 1:
            return False  # another member waits, or holds the encoder
        return _STUDIO_ENCODE.acquire(blocking=False)

    end = asyncio.get_running_loop().time() + _encode_wait()
    await _wait_until(place, end)
    try:
        await _wait_until(encoder, end)
        try:
            yield
        finally:
            _LAST_ENCODER = me
            _STUDIO_ENCODE.release()
    finally:
        _ENCODING.discard(me)


def _encoder_busy() -> _Fail:
    return _answer(503, ENCODER_BUSY, ENCODER_BUSY_TEXT, outcome="failed",
                   retry_after=BUSY_RETRY_AFTER)


async def _prepare(data: bytes, up: _Upload) -> _Stored:
    """Step 5: the sniff, then the bytes to store. A PDF stays as it is. An image
    goes through the confined encoder of D24a, which writes no metadata."""
    name = up.name
    if _sniff(data, name) == "pdf":
        if len(data) > files_store.MAX_FILE_BYTES:
            raise _Refuse(_answer(413, FILE_TOO_LARGE, PDF_TOO_LARGE_TEXT))
        return _Stored(data, _PDF_MIME, _stored_name(name, _PDF_MIME))
    ran = False
    try:
        # The type check of the encoder, before the wait for it: no child starts.
        signature_image.check_type(data, signature_image.CAPTURE)
        async with _encode_slot(up):
            ran = True
            made = await signature_image.encode_capture(data)
    except signature_image.SignatureImageError as exc:
        # A code names a fault of this server: busy, no_start or unavailable. It
        # never counts against the member.
        ran = ran and not exc.code
        if exc.status == 503:
            raise _Refuse(_encoder_busy(), encoded=ran) from None
        code = FILE_TOO_LARGE if exc.status == 413 else FILE_INVALID
        raise _Refuse(_answer(exc.status, code, str(exc)), encoded=ran) from None
    return _Stored(made.data, made.content_type, _stored_name(name, made.content_type),
                   encoded=True)


async def _put(stored: _Stored, org: str) -> object_store.StoredObject:
    """Put the bytes in the one object store, under the prefix of the session
    org. This is the one caller that puts with ``files_store.UPLOAD_SLUG``."""
    try:
        return await object_store.put_bytes(
            files_store.UPLOAD_SLUG, stored.data, content_type=stored.mime, organization_id=org)
    except object_store.ObjectStoreDisabled:
        raise _Refuse(_answer(503, FILES_OFF, FILES_OFF_TEXT, outcome="failed",
                              retry_after=BUSY_RETRY_AFTER)) from None
    except object_store.ObjectStoreError:
        raise _Refuse(_answer(503, STORE_UNAVAILABLE, STORE_UNAVAILABLE_TEXT, outcome="failed",
                              retry_after=BUSY_RETRY_AFTER)) from None


async def _stage(user: UserContext, up: _Upload, stored: _Stored,
                 put: object_store.StoredObject) -> tuple[_Fail | None, str | None]:
    """Step 6, session B: the door again on a fresh read, the locks, the limits
    again, the staged row and the audit row. All of it commits together."""
    async with _tenant_session() as db:
        fail, target = await _may_upload(db, user, up)
        if fail is None:
            try:
                if not await objects_store.lock_package(db, up.package_id):
                    raise _not_found()
            except objects_store.StoreBusy:
                fail = _write_busy(UPLOAD_BUSY_TEXT)
        if fail is None and target is not None:
            fail = await _over_limit(db, up, len(stored.data), shared=target.shared)
        file_id: str | None = None
        if fail is None:
            assert target is not None
            file_id = await files_store.stage_file(
                db, up.member, package_id=up.package_id, object_id=target.obj.id,
                field_key=up.field, name=stored.name, mime=stored.mime, size_bytes=len(stored.data),
                object_key=put.key, sha256=str(put.sha256))
        await record_app_audit_in(
            db, app_id=up.package_id, user_email=up.member, kind="action",
            detail=_upload_detail(up, fail, stored, file_id, put))
    return fail, file_id


async def _check_room(up: _Upload, stored: _Stored, shared: bool) -> _Fail | None:
    """Step 5, before the put: the limits with the real size of the file, in a
    session of its own. A refusal here leaves no object in the store. Session
    B asks again under the org lock, because another upload can come between."""
    async with _tenant_session() as db:
        fail = await _over_limit(db, up, len(stored.data), shared=shared)
        if fail is not None:
            await record_app_audit_in(db, app_id=up.package_id, user_email=up.member,
                                      kind="action", detail=_upload_detail(up, fail, stored))
    return fail


async def _run_upload(request: Request, user: UserContext, up: _Upload) -> dict[str, Any]:
    """Steps 4 to 6, with the upload slots held. A refusal raises only after its
    session closed, because an ``HTTPException`` inside the block would roll its
    audit row back."""
    async with _tenant_session() as db:
        fail, target = await _may_upload(db, user, up)
        shared = target is not None and target.shared
        if fail is None:
            # The smallest file holds one byte, so an org at its limit stops here.
            fail = await _over_limit(db, up, 1, shared=shared)
        if fail is not None:
            await record_app_audit_in(db, app_id=up.package_id, user_email=up.member,
                                      kind="action", detail=_upload_detail(up, fail))
    if fail is not None:
        raise fail.error
    # No session is open from here to session B.
    try:
        stored = await _prepare(await _upload_body(request), up)
        fail = await _check_room(up, stored, shared)
        if fail is not None:
            raise fail.error
        put = await _put(stored, up.org)
    except _Refuse as exc:
        await _audit_alone(up, exc.fail, encoded=exc.encoded)
        raise exc.fail.error from None
    with _writer_slot(up.org, True) as admitted:
        if admitted:
            fail, file_id = await _stage(user, up, stored, put)
        else:
            fail, file_id = _write_busy(UPLOAD_BUSY_TEXT), None
    if not admitted and fail is not None:
        await _audit_alone(up, fail, stored, put)
    if fail is not None:
        raise fail.error
    return {"id": file_id, "name": stored.name, "mime": stored.mime,
            "size_bytes": len(stored.data)}


@router.post("/packages/{package_id}/objects/{object_name}/files", status_code=201)
async def upload_record_file(
    package_id: str,
    object_name: str,
    request: Request,
    field: str = "",
    name: str = "",
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Stage one file for the ``file`` field *field* of the object *object_name*.
    The answer is ``{id, name, mime, size_bytes}``. See the module docstring
    for the order of the checks."""
    org = str(user.organization_id or "")
    if not flags.studio_allowed(org) or not flags.file_upload_allowed(org):
        raise _not_found()
    pid = _uuid(package_id)
    if not _NAME.fullmatch(object_name or "") or not _NAME.fullmatch(field):
        raise _not_found()
    up = _Upload(org=org, member=str(user.email or "").strip().lower(), package_id=pid,
                 object_name=object_name, field=field, name=_check_name(name))
    _check_length(request)
    _check_store(org)
    with _upload_slots(org, up.member) as admitted:
        if not admitted:
            raise _write_busy(UPLOAD_BUSY_TEXT).error
        return await _run_upload(request, user, up)
