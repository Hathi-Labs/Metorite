"""The serve route of a file of a record of a Studio app (WS-STU D13b).

Spec: ``project-docs/specs/ai_studio.md`` §14 D13b. One route on the router of
``actions.py``, so ``main.py`` mounts no second router and the gate
``require_feature_router("studio")`` holds (J1)::

    GET /studio/packages/{pid}/objects/{name}/records/{rid}/files/{fid}

It runs no SQL. ``studio/files_store.read_file`` reads the bytes.

**The order of the checks** is the door order of ``invoke._check``:

1. The switch ``STUDIO_ORGS`` (404, no session), and the ids and the object
   name (404). A bad UUID names nothing.
2. The owned package, through the shared resolver ``studio/reach.py``. The
   owner of a paused package gets 423, as at the door.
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
so a later publish that hides the field hides the file too. A staged row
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
"""

from __future__ import annotations

import contextlib
import re
import uuid
import weakref
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

from acb_auth import UserContext, get_current_user
from acb_common import object_store
from acb_common.studio_access import Viewer
from acb_common.studio_fields import NAME_PATTERN
from acb_common.studio_manifest import parse_uses
from fastapi import Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from gateway.db import tenant_session as _tenant_session
from gateway.package_host import resolve as _resolve
from gateway.routes.studio import flags
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.invoke import (
    BUSY_RETRY_AFTER,
    PACKAGE_PAUSED,
    PAUSED_STATUS,
    PAUSED_TEXT,
    READ_BUSY_MESSAGE,
    STORE_BUSY,
    _needs_connection,
    _reader_slot,
    _slot,
)
from gateway.studio import files_store, objects_store
from gateway.studio.reach import reach_package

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
        package = reached.package
        with _reader_slot(str(org or ""), reached.app is not None) as admitted:
            if reached.app is not None and not admitted:
                raise _busy()
            found = await _read(db, user, package, reached.app is not None,
                                object_name, pid, rid, fid)
    # The session is closed. No byte of an upload is read while it is open.
    if found is None:
        raise _not_found()
    if found.object_key is None:
        if found.content is None:
            raise _not_found()
        return Response(content=found.content, media_type=found.mime, headers={
            "Content-Disposition": disposition(found.mime, found.name),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        })
    with contextlib.ExitStack() as slots:
        chunks = await _open(found, str(org or ""), slots)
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


async def _read(db: Any, user: UserContext, package: Any, is_viewer: bool,
                object_name: str, pid: str, rid: str, fid: str) -> files_store.RecordFile | None:
    """Steps 4 to 8 of the order above. None means 404. A busy store raises 503."""
    action = _get_action(package.manifest, object_name)
    if is_viewer and (object_name not in package.object_names or action is None):
        return None
    # I1a: the same helper as the door. A refusal hides the file (404).
    if await _needs_connection(db, user.email, package.manifest, action or "",
                               org=user.organization_id):
        return None
    obj = await objects_store.get_object_by_name(db, object_name, package_id=pid)
    if obj is None:
        return None
    live = None
    if is_viewer:
        # D13c round 2 (P0): a viewer reads a file only at the live version.
        live = await _resolve.live_version(db, app_id=pid)
        if live is None or live.version != package.version:
            return None
    try:
        rec = await objects_store.get_record(db, obj.id, rid, package_id=pid,
                                             viewer=Viewer(user.email))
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
                    and found.app_version != live.version:
                return None
            return found
    return None
