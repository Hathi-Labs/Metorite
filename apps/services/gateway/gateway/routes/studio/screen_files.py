"""``POST /studio/apps/{app_id}/screen/files`` — ``cc.files.upload`` of a custom screen (STU-CF-R3 D, task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-D, and the
choices 3 and 4 of the group. A screen of an org on ``STUDIO_SCREEN_SDK_ORGS``
puts ONE file into a ``file`` field of ONE record of an object of its OWN app,
after a click of the viewer. The route registers on the one Studio router of
``routes/studio/actions.py``, so the gate of J1 (``feature:studio``) runs
first.

The parent page of a screen frame calls it through the BFF. The frame never
calls it: the frame has no network.

**The request.** The body is the bytes of the file, and nothing else
(``application/octet-stream``). The query holds four keys, and no other:
``object`` (the name of an object of the app), ``id`` (the id of the record),
``field`` (the key of a ``file`` field) and ``name`` (the name of the file).
The frame names no org, no member, no package and no type. The BFF signs the
path, and it passes the bytes with a cap of its own (``route.ts``).

**The order of the checks.** Each check runs before the next one:

1. The switch ``STUDIO_ORGS``, then ``STUDIO_SCREEN_SDK_ORGS``. An org off
   either one gets 404 ``Not found``.
2. The app id is a UUID (422).
3. The direct proof of the BFF (``invoke._is_direct``). The page posts only
   after a click of the viewer (choice 3). Each other caller gets 403
   ``approval_required``. No body byte is read.
4. The first check, in session A: ``invoke._check`` with no action, as for
   the screen writes. A package of another member or of another org is 404.
   A viewer of an install (J2a) gets 403 ``read_only`` (choice 4), and reads
   no body byte.
5. The query: the four keys, the object name, a UUID id, a field key, and
   the name of the file (:func:`file_name_ok`). Else 422 ``bad_input``.
6. The write right, in session A. The manifest must declare a plain
   ``object:<object>.update`` (with no ``set``). Else 403 ``not_declared``.
   ``invoke._check`` runs for that action as a direct call, so the class and
   ``refusal_for`` decide as for an A2 write. The object exists (404). The
   field is ONE ``file`` field of the object, with no ``many`` (422
   ``field_invalid``). OPM-1a: an object with a ``writer`` or with
   ``append_only`` refuses here. The record exists and the row rule of the
   viewer reads it (``get_record`` with the session member). A record of
   another org is 404 by FORCE RLS, never by input.
7. The size. A ``Content-Length`` over :data:`MAX_FILE_BYTES` is 413 before
   the read. Then the read of the stream stops at the first chunk past
   :data:`MAX_FILE_BYTES` (413), so the route never holds more than one chunk
   over the cap. An empty file is 422 ``file_empty``.
8. The type, by the MAGIC BYTES only (:func:`sniff`): PDF, PNG or JPEG. The
   name and the client type never decide. Else 422 ``file_type``.
9. One writer slot of the org (``invoke._writer_slot``), else 503
   ``store_busy``.
10. Session B: the check of step 6 again, on the fresh manifest. The record
    lock in the one lock order (``objects_store.lock_record``): the ``apps``
    row first. Then the live version under that lock. Then ONE SAVEPOINT:
    ``files_store.put_file`` with ``app_version`` set to the live version,
    the update of the field through ``invoke._do_object_write`` as the
    viewer, and ``files_store.drop_replaced``. A refused update rolls the
    SAVEPOINT back, so no file row stays. This is the order of the render
    (``invoke._render_store``).
11. One ``app_audit`` row with ``surface: "screen"``, in session B, so a
    failed audit rolls the write back. It holds the action, the record id,
    the field, ``file_id``, ``size_bytes`` and ``mime``. It holds no byte of
    the file and no name. A refusal before session B writes one ``refused``
    row through ``record_app_audit_bound``.
12. After the commit, the record event (C3) of the update, once.

**The version of the file (D13c-3).** The row holds the live version that
session B read under the ``apps`` row lock. So the serve route
(``routes/studio/files.py``) gives the file to a viewer at that version. An
app with no live version writes NULL: its owner reads the file, and no
viewer does.

**The answer.** ``{"file": {"id", "name", "mime", "size_bytes"}}``.

**Identity and tenant (R5).** The member is ``user.email``, and the org is
the bound session. No check reads an org, a member or a package from the
query or the body. A key of the query other than the four is 422.

**The types and the size.** They stay those of ``files_store``: PDF, PNG and
JPEG, at most 10,000,000 bytes. FO-10 (task 4431) owns a change of the
CHECK. This slice adds no migration.

Fences: ``tests/unit/test_studio_screen_files.py`` (hermetic),
``tests/unit/test_studio_screen_files_r8.py`` (R8),
``tests/unit/test_studio_direct_proof.py`` (the proof path) and
``tests/unit/test_studio_route_gate.py``.
"""

from __future__ import annotations

import dataclasses
import json
import re
import unicodedata
import uuid
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.studio_manifest import UsesRef, parse_uses
from fastapi import Depends, HTTPException, Request
from gateway.db import tenant_session as _tenant_session
from gateway.package_host import resolve as _resolve
from gateway.routes.apps._common import record_app_audit_bound, record_app_audit_in
from gateway.routes.studio import flags
from gateway.routes.studio import invoke as _door
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.studio import files_store, objects_store, packages_store
from gateway.studio.preview import emit_record_event

__all__ = [
    "MAGIC",
    "MAX_FILE_BYTES",
    "QUERY_KEYS",
    "SURFACE",
    "file_name_ok",
    "read_capped",
    "screen_files",
    "sniff",
]

_log = get_logger("gateway.studio.screen_files")

#: The most bytes of one file: the cap of the store and of its CHECK.
MAX_FILE_BYTES = files_store.MAX_FILE_BYTES
#: The keys of the query, and no other.
QUERY_KEYS = frozenset({"object", "id", "field", "name"})
#: The mark of each audit row of this route.
SURFACE = "screen"

#: The first bytes of each type that the store takes, in order. The name and
#: the type that the client says never decide the type.
MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)
assert {m for _, m in MAGIC} == set(files_store.ALLOWED_MIMES), "one magic for each type"

#: The categories of a character that a file name never holds: a control
#: character, a format character (such as a right-to-left override, which can
#: hide the real end of a name), a surrogate, and a line or paragraph break.
_BAD_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_OBJECT = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)
_FIELD = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)

#: The action of the first check: no action. The declaration answers
#: ``not_declared`` for it, and the route drops that code.
_NO_ACTION = ""

FILE_TOO_LARGE = "file_too_large"
FILE_EMPTY = "file_empty"
FILE_TYPE = "file_type"

NOT_DIRECT_TEXT = "A screen uploads a file only from a click of the member in the app."
BAD_QUERY_TEXT = (
    "Send the object, the record id, the field and the name of the file, and no other key.")
BAD_NAME_TEXT = (
    "The name of a file holds 1 to 255 characters, with no slash and no control character.")
TOO_LARGE_TEXT = (
    f"A file holds at most {MAX_FILE_BYTES:,} bytes, so pick a smaller file.")
EMPTY_TEXT = "The file is empty, so pick a file with content."
TYPE_TEXT = "A file is a PDF, a PNG or a JPEG, and the content of this file is not one of them."
FIELD_TEXT = "That field is not one file field of this object, so name a file field."
CHANGED_TEXT = "This record changed during the upload, so upload the file again."
NO_UPDATE_TEXT = (
    "This app declares no update of that object, so a screen cannot put a file into it.")


def sniff(head: bytes) -> str | None:
    """The type of a file from its first bytes, or None. Pure."""
    for magic, mime in MAGIC:
        if head.startswith(magic):
            return mime
    return None


def file_name_ok(name: Any) -> bool:
    """True when *name* is a name that the store may keep: 1 to
    ``files_store.MAX_NAME`` characters, not blank, not ``.`` or ``..``, with
    no ``/`` or ``\\`` and no character of :data:`_BAD_CATEGORIES`. Pure."""
    if not isinstance(name, str) or not 1 <= len(name) <= files_store.MAX_NAME:
        return False
    if not name.strip() or name in (".", ".."):
        return False
    return not any(ch in "/\\" or unicodedata.category(ch) in _BAD_CATEGORIES for ch in name)


async def read_capped(request: Request, cap: int) -> bytes | None:
    """The bytes of the body, or None past *cap*. The read stops at the first
    chunk past the cap, so the route holds at most one chunk over it, and it
    never asks the stream for more."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > cap:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _declared_length(request: Request) -> int | None:
    """The ``Content-Length`` of the request as a number, or None."""
    raw = request.headers.get("content-length")
    try:
        return int(raw) if raw is not None else None
    except ValueError:
        return None


@dataclasses.dataclass(frozen=True)
class _Ask:
    """The query of one upload, checked for its shape."""

    object: str
    record_id: str
    field: str
    name: str


def _query(request: Request) -> _Ask | None:
    """The four keys of the query, or None. Pure: no text echoes a value. A
    key that comes twice is refused, as is each key outside :data:`QUERY_KEYS`."""
    params = request.query_params
    keys = list(params.keys())
    if set(keys) != QUERY_KEYS or len(keys) != len(QUERY_KEYS):
        return None
    if hasattr(params, "getlist") and any(len(params.getlist(k)) != 1 for k in QUERY_KEYS):
        return None
    obj, rid, field, name = (params.get(k) for k in ("object", "id", "field", "name"))
    if not isinstance(obj, str) or _OBJECT.fullmatch(obj) is None:
        return None
    if not isinstance(field, str) or _FIELD.fullmatch(field) is None:
        return None
    try:
        canon = str(uuid.UUID(str(rid)))
    except (ValueError, TypeError, AttributeError):
        return None
    return _Ask(obj, canon, field, str(name))


def _update_action(manifest: Any, object_name: str) -> str | None:
    """The id of the first plain action ``object:<object_name>.update`` of
    *manifest*, with no ``set``, or None. An action with a ``set`` writes
    values that the upload did not send, so it never counts."""
    actions = manifest.get("actions") if isinstance(manifest, dict) else None
    for entry in actions if isinstance(actions, list) else ():
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if entry.get("set") not in (None, {}):
            continue
        ref = parse_uses(entry.get("uses"))
        if ref is not None and ref.source == "object" and ref.object == object_name \
                and ref.op == "update":
            return str(entry["id"])
    return None


def _file_field(obj: objects_store.StudioObject, key: str) -> bool:
    """True when *key* names one ``file`` field of *obj*, with no ``many`` and
    no ``lines``."""
    spec = next((f for f in obj.fields if f.key == key), None)
    return spec is not None and spec.type == "file" and not spec.many and spec.lines is None


@dataclasses.dataclass
class _Upload:
    """What the route decided, for the audit row and the answer."""

    action: str | None = None
    uses: str | None = None
    cls: str | None = None
    outcome: str = "refused"
    reason: str | None = None
    error: HTTPException | None = None
    object: str | None = None
    field: str | None = None
    record_id: str | None = None
    file_id: str | None = None
    size: int | None = None
    mime: str | None = None
    replaced: int | None = None
    viewer: bool = False
    version: int | None = None
    audited: bool = False
    #: The name of the file, for the answer only. The audit row never holds it.
    name: str | None = None
    #: C3: the record event of the update, after the commit.
    event: tuple[str, dict[str, Any]] | None = None
    event_change: int | None = None


def _refuse(up: _Upload, status: int, code: str, message: str, **extra: Any) -> None:
    """Set the refusal of *up*: one code and one fixed sentence."""
    up.error = HTTPException(status_code=status, detail={
        "code": code, "message": message, "rule": None, "fieldErrors": [], **extra})
    up.reason, up.outcome = code, "refused"


def _from_outcome(up: _Upload, out: _door._Outcome) -> None:
    """Set the refusal of *up* from the door outcome *out*, with the answer
    that the door gives for it. Each path of ``_answer`` raises for a refused
    outcome, and an outcome with no mark at all is 404."""
    outcome, reason = _door._plain_outcome(out)
    error: HTTPException = HTTPException(status_code=404, detail=NOT_FOUND)
    try:
        _door._answer(out)
    except HTTPException as exc:
        error = exc
    up.error, up.outcome, up.reason = error, outcome, reason
    up.uses, up.cls = up.uses or out.uses, up.cls or out.cls


async def _gate(db: Any, member: str, pid: str, org: str, ask: _Ask, up: _Upload,
                may_use: Any) -> tuple[packages_store.Package, objects_store.StudioObject,
                                       objects_store.Record] | None:
    """Step 6, and step 10 before the lock: the declared update, its check as a
    direct call, the object, the file field, the object options and the record
    as the viewer. Answers the package, the object and the record, or None
    after it set the refusal of *up*."""
    package, _ = await _door._check(db, member, pid, _NO_ACTION, _door._Outcome(action=""),
                                    True, False, False, org=org, may_use=may_use)
    action = _update_action(getattr(package, "manifest", None), ask.object)
    if action is None:
        _refuse(up, 403, _door.NOT_DECLARED, NO_UPDATE_TEXT)
        return None
    up.action = action
    out = _door._Outcome(action=action)
    package, ref = await _door._check(db, member, pid, action, out, True, False, False,
                                      org=org, may_use=may_use)
    up.viewer, up.version, up.uses, up.cls = out.viewer, out.version, out.uses, out.cls
    if out.refusal is None and (ref is None or ref.source != "object" or ref.op != "update"
                                or ref.object != ask.object):
        out.refusal = _door.SOURCE_NOT_OPEN
    if out.refusal is None and not isinstance(package, packages_store.Package):
        # J2a: a viewer never reaches a write, whatever the class says.
        out.refusal = _door.READ_ONLY
    if out.refusal is not None:
        _from_outcome(up, out)
        return None
    assert isinstance(package, packages_store.Package)
    try:
        obj = await objects_store.get_object_by_name(db, ask.object, package_id=package.id)
    except objects_store.ObjectStoreError:
        obj = None
    if obj is None:
        out.object_missing = True
        _from_outcome(up, out)
        return None
    if not _file_field(obj, ask.field):
        _refuse(up, 422, _door.FIELD_INVALID, FIELD_TEXT)
        return None
    refused = objects_store.option_refusal(obj)
    if refused is not None:
        _door._set_write_error(out, refused)
        _from_outcome(up, out)
        return None
    try:
        rec = await objects_store.get_record(db, obj.id, ask.record_id, package_id=package.id,
                                             viewer=_door._row_viewer(member))
    except objects_store.StoreBusy:
        out.fail = _door._busy()
        _from_outcome(up, out)
        return None
    except objects_store.ObjectStoreError:
        rec = None
    if rec is None:
        out.missing = True
        _from_outcome(up, out)
        return None
    up.record_id = rec.id
    return package, obj, rec


async def _store(db: Any, member: str, package: packages_store.Package,
                 obj: objects_store.StudioObject, rec: objects_store.Record, ask: _Ask,
                 content: bytes, mime: str, up: _Upload) -> None:
    """Step 10 after the gate: the record lock, the live version under the
    ``apps`` row lock, then ONE SAVEPOINT of the file, the field and the
    sweep. A refused update raises ``_Undo`` in the SAVEPOINT, so the file
    row goes with it."""
    out = _door._Outcome(action=up.action or "")
    viewer = _door._row_viewer(member)
    try:
        held = await objects_store.lock_record(db, obj.id, rec.id, package_id=package.id,
                                               viewer=viewer, updated_at=rec.updated_at)
    except objects_store.RecordChanged:
        _refuse(up, 409, _door.RECORD_CHANGED, CHANGED_TEXT)
        return
    except objects_store.StoreBusy:
        out.fail = _door._busy()
        _from_outcome(up, out)
        return
    if held is None:
        out.missing = True
        _from_outcome(up, out)
        return
    # D13c-3: the apps row is held now, so no publish moves the version under
    # the write. The serve route gives a viewer the file at this version only.
    live = await _resolve.live_version(db, app_id=package.id)
    version = live.version if live is not None else None
    update = UsesRef(source="object", object=obj.name, op="update")
    fid: str | None = None
    replaced = 0
    try:
        async with db.begin_nested():
            # The file first: D13b-2 refuses a file id with no file row.
            fid = await files_store.put_file(
                db, member, package_id=package.id, object_id=obj.id, record_id=held.id,
                field_key=ask.field, name=ask.name, mime=mime, content=content,
                app_version=version)
            body = json.dumps({"id": held.id, "data": {ask.field: {"id": fid}}}).encode("utf-8")
            await _door._do_object_write(db, member, package, update, body, out)
            if not _door._wrote(out):
                # _do_object_write sets out and never raises, so the route
                # raises here, and the file row goes with the SAVEPOINT.
                raise _door._Undo
            replaced = await files_store.drop_replaced(
                db, package_id=package.id, object_id=obj.id, record_id=held.id,
                field_key=ask.field, keep_id=fid)
    except _door._Undo:
        fid = None
    except files_store.FileStoreError as exc:
        fid = None
        out.fail = _door._refused(_door.FILE_REFUSED, str(exc))
    if fid is None:
        _from_outcome(up, out)
        return
    up.outcome, up.reason, up.error = "ran", None, None
    up.file_id, up.replaced = fid, replaced
    up.event, up.event_change = out.event, out.event_change


def _row(up: _Upload) -> dict[str, Any]:
    """The audit row of one upload: ids, the size and the type, and no byte
    and no name of the file. Each text is capped."""
    row: dict[str, Any] = {
        "surface": SURFACE, "outcome": up.outcome, "op": "file",
        "action": _door._cap(up.action), "uses": _door._cap(up.uses),
        "class": _door._cap(up.cls), "object": _door._cap(up.object),
        "field": _door._cap(up.field)}
    if up.reason is not None:
        row["reason"] = up.reason
    if up.record_id is not None:
        row["record_id"] = _door._uuid_or_none(up.record_id)
    if up.size is not None:
        row["size_bytes"] = up.size
    if up.mime is not None:
        row["mime"] = up.mime
    if up.outcome == "ran":
        row["file_id"] = up.file_id
        row["replaced"] = up.replaced
    if up.viewer:
        row["viewer"], row["version"] = True, up.version
    return row


async def _emit(up: _Upload, org: str) -> None:
    """The record event of the update that committed (C3), once. It never raises."""
    if up.event is None:
        return
    event_type, payload = up.event
    try:
        await emit_record_event(event_type, {**payload, "organization_id": org},
                                link=_door._record_link(payload, up.event_change))
    except Exception as exc:
        _log.warning("studio.screen_files.record_event_failed", error=type(exc).__name__)


async def _steps(request: Request, member: str, org: str, pid: str, may_use: Any,
                 up: _Upload) -> None:
    """Steps 4 to 11. Each refusal sets *up* and returns."""
    first = _door._Outcome(action=_NO_ACTION)
    async with _tenant_session() as db:
        await _door._check(db, member, pid, _NO_ACTION, first, True, False, False,
                           org=org, may_use=may_use)
    if first.refusal == _door.NOT_DECLARED:
        first.refusal = None
    up.viewer, up.version = first.viewer, first.version
    if first.refusal is None and first.viewer:
        # Choice 4: a viewer of an install writes no file into the owner's app.
        first.refusal = _door.READ_ONLY
    if first.refusal is not None:
        _from_outcome(up, first)
        return
    ask = _query(request)
    if ask is None:
        _refuse(up, 422, _door.BAD_INPUT, BAD_QUERY_TEXT)
        return
    up.object, up.field = ask.object, ask.field
    if not file_name_ok(ask.name):
        _refuse(up, 422, _door.BAD_INPUT, BAD_NAME_TEXT)
        return
    async with _tenant_session() as db:
        found = await _gate(db, member, pid, org, ask, up, may_use)
    if found is None:
        return
    declared = _declared_length(request)
    if declared is not None and declared > MAX_FILE_BYTES:
        _refuse(up, 413, FILE_TOO_LARGE, TOO_LARGE_TEXT)
        return
    content = await read_capped(request, MAX_FILE_BYTES)
    if content is None:
        _refuse(up, 413, FILE_TOO_LARGE, TOO_LARGE_TEXT)
        return
    up.size = len(content)
    if not content:
        _refuse(up, 422, FILE_EMPTY, EMPTY_TEXT)
        return
    mime = sniff(content)
    if mime is None:
        _refuse(up, 422, FILE_TYPE, TYPE_TEXT)
        return
    up.mime = mime
    with _door._writer_slot(org, True) as admitted:
        if not admitted:
            busy = _door._busy()
            up.error, up.reason, up.outcome = busy.error, busy.reason, busy.outcome
            return
        async with _tenant_session() as db:
            again = await _gate(db, member, pid, org, ask, up, may_use)
            if again is not None:
                package, obj, rec = again
                await _store(db, member, package, obj, rec, ask, content, mime, up)
            # The audit row of session B commits with the write, or with nothing.
            await record_app_audit_in(db, app_id=pid, user_email=member, kind="action",
                                      detail=_row(up))
            up.audited = True
    up.name = ask.name


@router.post("/apps/{app_id}/screen/files", response_model=None)
async def screen_files(
    app_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Put one file into a file field of one record, as the member. See the
    module docstring for the order of the checks."""
    org = str(user.organization_id or "")
    if not flags.studio_allowed(user.organization_id) or not flags.screen_sdk_allowed(
            user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _door._app_id(app_id)
    if not _door._is_direct(request, user):
        raise HTTPException(status_code=403, detail={
            "code": _door.APPROVAL_REQUIRED, "message": NOT_DIRECT_TEXT})
    member = str(user.email)
    up = _Upload()
    await _steps(request, member, org, pid, user.has_permission, up)
    if not up.audited:
        await record_app_audit_bound(app_id=pid, user_email=member, kind="action",
                                     detail=_row(up))
    if up.error is not None or up.outcome != "ran" or up.file_id is None:
        raise up.error or HTTPException(status_code=404, detail=NOT_FOUND)
    _log.info("studio.screen_files.stored", app_id=pid, record_id=up.record_id,
              file_id=up.file_id, size_bytes=up.size, mime=up.mime, replaced=up.replaced)
    await _emit(up, org)
    return {"file": {"id": up.file_id, "name": up.name, "mime": up.mime, "size_bytes": up.size}}
