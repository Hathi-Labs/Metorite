"""``POST /studio/apps/{app_id}/screen/writes`` — the direct writes of a custom screen (STU-CF-R3 A2, task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-A2, and the
choices 1, 3 and 4 of the group. The owner decided on task 5545 (Q1) that "the
click is the consent". So a screen of an org on ``STUDIO_SCREEN_SDK_ORGS`` writes
the app's OWN Studio objects with no card, after a click of the viewer. The
route registers on the one Studio router of ``routes/studio/actions.py``, so the
gate of J1 (``feature:studio``) runs first.

The parent page of a screen frame calls it through the BFF. The frame never
calls it: the frame has no network. ``cc.data(o).create``, ``.update`` and
``.remove`` send a batch of one op, and ``cc.data(o).batch`` sends up to 50.

**The body.** ``{"ops": [op, ...]}``, and no other key. Each op is ``{action,
id?, data?}``. ``action`` is the id of a declared action of the manifest, and
``id`` and ``data`` are the body of that write as the door takes it
(``invoke._WRITE_KEYS``). The frame names no org, no member and no package.

**The order of the checks.** Each check runs before the next one:

1. The switch ``STUDIO_ORGS``, then the flag ``STUDIO_SCREEN_SDK_ORGS``. An org
   off either one gets 404 ``Not found``, for each body. So with the flag off a
   screen has no direct write at all, and the card of L1c is its only write.
2. The app id is a UUID (422).
3. The direct proof of the BFF (``invoke._is_direct``): the member's own call
   through the page. Each other caller gets 403 ``approval_required``. This
   route opens no card. No body byte is read.
4. The first check, in one session: ``invoke._check`` with no action. It reads
   the package as the member, the pause (J3a) and the connection gate (I1a).
   A package of another member or of another org is 404. A viewer of an
   install (J2a) gets 403 ``read_only`` for each write, so a viewer reads no
   body byte. The declaration of the empty action is ``not_declared``, and the
   route drops that code.
5. The body: at most ``invoke.MAX_BODY_BYTES`` (413). Then the shape: ``ops``
   is a list of 1 to :data:`~acb_common.studio_rules.MAX_WRITES_PER_BATCH`
   ops. More ops get 422 ``too_many_writes`` with :data:`TOO_MANY_TEXT`, and
   nothing runs. A bad op gets 422 ``bad_input`` with its ``index``.
6. One writer slot of the org (``invoke._writer_slot``), else 503 ``store_busy``.
7. The second check, in a NEW session, for each distinct action: the same
   ``invoke._check`` as the door, as a direct call. So the declaration, the
   class of ``OBJECT_OP_CLASSES`` and ``refusal_for`` decide, and a viewer
   gets ``read_only``. The action must be a create, an update or a delete of
   an object (``invoke.DIRECT_EXECUTORS``), else 403 ``source_not_open``.
   Each op is checked, and its body is built, BEFORE any write.
8. ONE ``objects_store.apply_writes`` call holds every write, so the batch is
   all or none. The viewer of each write is the session member (C8a). A
   refusal names the ``index`` of its op, and nothing is written.
9. One ``app_audit`` row for each op, in the SAME session, through
   ``record_app_audit_in``. A failed audit raises, so the session rolls the
   whole batch back. Each row holds ``surface: "screen"``, the action, its
   ``uses``, its class, the ``index``, the count of ``writes`` and the record
   id, and no value. A refused batch writes ONE row with ``outcome:
   "refused"``, the reason and the index. The change history keeps ``via``
   None: a ``screen`` kind needs a CHECK change, and A2 has no migration.
10. After the commit, the record event (C3) of each write, once.

**Identity and tenant (R5).** The member is ``user.email``, and the org is the
bound session. No check reads an org, a member or a package from the body or
the query. The parent sends ``act`` to the dispatcher of the frame, and this
route never reads it: the click guard is in the page, and the proof is here.

**The click guard is not a security boundary.** The frame is untrusted code.
The parent runs a direct write only when the frame reports a recent click of
the viewer AND the browser of the parent has a transient user activation. A
screen that lies about the click can still write after any click of the
viewer. The guard stops a screen from writing on load. The proof, the flag,
the declaration, the class and the row rules of the viewer are the walls.

Fences: ``tests/unit/test_studio_screen_writes.py`` (hermetic),
``tests/unit/test_studio_screen_writes_r8.py`` (R8) and
``tests/unit/test_studio_direct_proof.py`` (the proof path and the one write).
"""

from __future__ import annotations

import dataclasses
import json
import re
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.app_manifests.base import OP_PATTERN
from acb_common.studio_rules import MAX_WRITES_PER_BATCH
from fastapi import Depends, HTTPException, Request
from gateway.db import tenant_session as _tenant_session
from gateway.routes.apps._common import record_app_audit_bound, record_app_audit_in
from gateway.routes.studio import flags
from gateway.routes.studio import invoke as _door
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.studio import objects_store, packages_store
from gateway.studio.preview import emit_record_event

__all__ = [
    "BATCH_KEYS",
    "MAX_SCREEN_WRITES",
    "OP_KEYS",
    "SURFACE",
    "screen_writes",
]

_log = get_logger("gateway.studio.screen_writes")

#: The most ops of one screen batch: the cap of the store, all or none.
MAX_SCREEN_WRITES = MAX_WRITES_PER_BATCH

#: The keys of the body, and of each op.
BATCH_KEYS = frozenset({"ops"})
OP_KEYS = frozenset({"action", "id", "data"})

#: The mark of each audit row of this route.
SURFACE = "screen"

#: The action of the first check: no action. The declaration answers
#: ``not_declared`` for it, and the route drops that code.
_NO_ACTION = ""

_ACTION = re.compile(OP_PATTERN)

TOO_MANY_WRITES = "too_many_writes"
TOO_MANY_TEXT = (
    f"A screen batch holds at most {MAX_WRITES_PER_BATCH} writes, so split it into "
    f"batches of {MAX_WRITES_PER_BATCH} or fewer.")
BAD_BATCH_TEXT = "Send a JSON object with the key ops: a list of writes."
BAD_OP_TEXT = "Send each write as an object with action, and id or data as its action takes them."
NO_LINES = "no_lines"
NO_LINES_TEXT = (
    "A direct screen write takes no lines. Save a record with lines through "
    "cc.door.run(<action>, ...), which opens the card.")
NOT_DIRECT_TEXT = "A screen writes only from a click of the member in the app."
NOT_A_WRITE = (
    "A screen batch runs only the create, the update and the delete of an object of this app.")
GONE_TEXT = "That record is gone, so reload the list."


@dataclasses.dataclass
class _Op:
    """One op of the body, checked for its shape."""

    action: str
    body: dict[str, Any]


@dataclasses.dataclass
class _Held:
    """One op after the second check: its action, its ``uses``, its class, the
    object and the write."""

    action: str
    uses: str | None
    cls: str | None
    obj: objects_store.StudioObject
    op: str
    write: objects_store.Write
    changed: list[str]


@dataclasses.dataclass
class _Batch:
    """What the route decided: a refusal (code, index and HTTP error), or the
    writes that ran. ``audited`` is True when the session holds the row."""

    held: list[_Held] = dataclasses.field(default_factory=list)
    answers: list[Any] = dataclasses.field(default_factory=list)
    change_ids: list[int | None] = dataclasses.field(default_factory=list)
    error: HTTPException | None = None
    reason: str | None = None
    outcome: str = "refused"
    index: int | None = None
    action: str | None = None
    uses: str | None = None
    cls: str | None = None
    viewer: bool = False
    version: int | None = None
    audited: bool = False
    #: The number of ops of the body, for each audit row. It is 0 when the
    #: door read no list of ops (a refusal before the body, or a bad body).
    total: int = 0


def _with_index(error: HTTPException, index: int | None) -> HTTPException:
    """*error* with the index of its op in the detail, when it names one."""
    if index is None:
        return error
    found = error.detail
    detail: dict[str, Any] = ({**found, "index": index} if isinstance(found, dict) else
                              {"code": "not_found", "message": GONE_TEXT, "index": index})
    return HTTPException(status_code=error.status_code, detail=detail, headers=error.headers)


def _refuse(batch: _Batch, status: int, code: str, message: str,
            index: int | None = None, outcome: str = "refused") -> None:
    """Set the refusal of *batch*: one code and one fixed sentence."""
    batch.error = HTTPException(status_code=status, detail={
        "code": code, "message": message, "rule": None, "fieldErrors": []})
    batch.reason, batch.index, batch.outcome = code, index, outcome


def _from_outcome(batch: _Batch, out: Any, index: int | None) -> None:
    """Set the refusal of *batch* from the door outcome *out*, with the answer
    that the door gives for it (``invoke._answer``)."""
    outcome, reason = _door._plain_outcome(out)
    try:
        _door._answer(out)
    except HTTPException as exc:
        batch.error = exc
    else:  # pragma: no cover - each caller passes a refused outcome
        batch.error = HTTPException(status_code=500, detail="The batch failed.")
    batch.reason, batch.index, batch.outcome = reason, index, outcome
    batch.action, batch.uses, batch.cls = out.action, out.uses, out.cls


def _count(raw: bytes) -> int:
    """The number of ops of the body *raw*, or 0 when it holds no list of ops."""
    body = _door._json_object(raw)
    found = body.get("ops") if body is not None else None
    return len(found) if isinstance(found, list) else 0


def _ops(raw: bytes) -> list[_Op] | tuple[int, str, str, int | None]:
    """The ops of the body *raw*, or ``(status, code, message, index)`` of
    its refusal. Pure: it runs no statement, and no text echoes a value."""
    body = _door._json_object(raw)
    if body is None or set(body) != BATCH_KEYS or not isinstance(body["ops"], list):
        return 422, _door.BAD_INPUT, BAD_BATCH_TEXT, None
    ops = body["ops"]
    if len(ops) > MAX_SCREEN_WRITES:
        return 422, TOO_MANY_WRITES, TOO_MANY_TEXT, None
    if not ops:
        return 422, _door.BAD_INPUT, BAD_BATCH_TEXT, None
    out: list[_Op] = []
    for i, op in enumerate(ops):
        if (not isinstance(op, dict) or not OP_KEYS.issuperset(op)
                or not isinstance(op.get("action"), str) or not _ACTION.fullmatch(op["action"])):
            return 422, _door.BAD_INPUT, BAD_OP_TEXT, i
        out.append(_Op(op["action"], {k: op[k] for k in ("id", "data") if k in op}))
    return out


async def _second_check(db: Any, member: str, pid: str, org: str, ops: list[_Op],
                        batch: _Batch, may_use: Any) -> packages_store.Package | None:
    """Run the check of the door for each distinct action of *ops*, in this
    session, as a direct call. Answers the package, or None after it set the
    refusal of the first op whose action the door refuses."""
    package: Any = None
    checked: dict[str, Any] = {}
    for i, op in enumerate(ops):
        if op.action in checked:
            continue
        out = _door._Outcome(action=op.action)
        package, ref = await _door._check(db, member, pid, op.action, out, True, False, False,
                                          org=org, may_use=may_use)
        batch.viewer, batch.version = out.viewer, out.version
        if out.refusal is None and ref is not None and (
                ref.source != "object" or (ref.source, ref.op) not in _door.DIRECT_EXECUTORS):
            out.refusal = _door.SOURCE_NOT_OPEN
        if out.refusal is None and not isinstance(package, packages_store.Package):
            # J2a: a viewer never reaches a write, whatever the class says.
            out.refusal = _door.READ_ONLY
        if out.refusal is not None or ref is None:
            out.refusal = out.refusal or _door.NOT_DECLARED
            _from_outcome(batch, out, i)
            return None
        checked[op.action] = (out, ref)
    if not isinstance(package, packages_store.Package):  # pragma: no cover - checked above
        _refuse(batch, 403, _door.READ_ONLY, _door.REFUSALS[_door.READ_ONLY])
        return None
    batch.held = []
    names: dict[str, objects_store.StudioObject | None] = {}
    for i, op in enumerate(ops):
        out, ref = checked[op.action]
        verb = str(ref.op)
        # F10b-2a: the declared set joins the data, as for a direct write.
        out.fail = None
        merged = _door._with_set(verb, json.dumps(op.body).encode("utf-8"), out)
        if merged is None:
            _from_outcome(batch, out, i)
            return None
        body = _door._write_input(verb, merged)
        if body is None:
            _refuse(batch, 422, _door.BAD_INPUT, _door.BAD_WRITE_INPUT, i)
            return None
        name = str(ref.object)
        if name not in names:
            try:
                names[name] = await objects_store.get_object_by_name(
                    db, name, package_id=package.id)
            except objects_store.ObjectStoreError:
                names[name] = None
        obj = names[name]
        if obj is None:
            out.object_missing = True
            _from_outcome(batch, out, i)
            return None
        split = _door._split_lines(verb, obj, body)
        if isinstance(split, _door._Fail):
            batch.error, batch.reason, batch.index = split.error, split.reason, i
            batch.outcome = split.outcome
            return None
        data, lines = split
        if lines:
            _refuse(batch, 422, NO_LINES, NO_LINES_TEXT, i)
            batch.action, batch.uses, batch.cls = op.action, out.uses, out.cls
            return None
        batch.held.append(_Held(
            op.action, out.uses, out.cls, obj, verb,
            objects_store.Write(op=verb, object_id=obj.id, record_id=body.get("id"), data=data),
            [] if verb == "delete" else sorted(data or {})))
    return package


async def _apply(db: Any, member: str, package: packages_store.Package, batch: _Batch) -> None:
    """The ONE ``apply_writes`` of the batch, and its refusal by index. The
    SAVEPOINT of the store rolls a refused batch back, so the session stays
    usable for the audit row."""
    try:
        with objects_store.collect_change_ids() as change_ids:
            batch.answers = await objects_store.apply_writes(
                db, member, package_id=package.id,
                writes=[h.write for h in batch.held], viewer=_door._row_viewer(member))
        batch.change_ids = list(change_ids)
    except objects_store.BatchError as exc:
        # The SAVEPOINT of the batch rolled back, so the session is usable.
        out = _door._Outcome(action="")
        if not _door._set_write_error(out, exc.cause):
            raise
        index = exc.index if 0 <= exc.index < len(batch.held) else None
        if index is not None:
            held = batch.held[index]
            out.action, out.uses, out.cls = held.action, held.uses, held.cls
        _from_outcome(batch, out, index)
        return
    except Exception as exc:
        # A refusal before the batch, such as an actor that the store refuses.
        out = _door._Outcome(action="")
        if not _door._set_write_error(out, exc):
            raise
        _from_outcome(batch, out, None)
        return
    batch.outcome, batch.reason = "ran", None


def _row(batch: _Batch, held: _Held | None, index: int | None) -> dict[str, Any]:
    """One audit row of the batch: no record data, each text capped."""
    row: dict[str, Any] = {
        "surface": SURFACE, "outcome": batch.outcome, "writes": batch.total,
        "action": _door._cap(held.action if held else batch.action),
        "uses": _door._cap(held.uses if held else batch.uses),
        "class": _door._cap(held.cls if held else batch.cls)}
    if index is not None:
        row["index"] = index
    if batch.reason is not None:
        row["reason"] = batch.reason
    if held is not None and batch.outcome == "ran":
        rid = held.write.record_id if held.op == "delete" else getattr(
            batch.answers[index or 0], "id", None)
        if rid is not None:
            row["record_id"] = _door._uuid_or_none(str(rid))
    if batch.viewer:
        row["viewer"], row["version"] = True, batch.version
    return row


async def _audit(db: Any, pid: str, member: str, batch: _Batch) -> None:
    """The audit rows of the batch, in the session *db* of the write. A failed
    row raises, so the session rolls the whole batch back."""
    if batch.outcome == "ran":
        for i, held in enumerate(batch.held):
            await record_app_audit_in(db, app_id=pid, user_email=member, kind="action",
                                            detail=_row(batch, held, i))
    else:
        await record_app_audit_in(db, app_id=pid, user_email=member, kind="action",
                                        detail=_row(batch, None, batch.index))
    batch.audited = True


async def _emit(batch: _Batch, package: packages_store.Package, member: str, org: str) -> None:
    """The record event of each write that committed (C3), once. It never raises."""
    for i, held in enumerate(batch.held):
        answer = batch.answers[i] if i < len(batch.answers) else None
        rid = held.write.record_id if held.op == "delete" else getattr(answer, "id", None)
        if rid is None:
            continue
        payload = _door._record_payload(package, held.obj, held.op, str(rid), member,
                                        held.changed)
        change = batch.change_ids[i] if i < len(batch.change_ids) else None
        try:
            await emit_record_event(_door.RECORD_EVENT_TYPES[held.op],
                                          {**payload, "organization_id": org},
                                          link=_door._record_link(payload, change))
        except Exception as exc:
            _log.warning("studio.screen_writes.record_event_failed", error=type(exc).__name__)


def _answer(batch: _Batch) -> dict[str, Any]:
    """The answer of a batch that ran: the object, the op and the id of each
    write, in order, and no value."""
    rows = []
    for i, held in enumerate(batch.held):
        answer = batch.answers[i] if i < len(batch.answers) else None
        rid = held.write.record_id if held.op == "delete" else getattr(answer, "id", None)
        rows.append({"object": held.obj.name, "op": held.op, "id": rid})
    return {"writes": rows}


@router.post("/apps/{app_id}/screen/writes", response_model=None)
async def screen_writes(
    app_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Run the writes of a custom screen as the member, all or none. See the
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
    batch = _Batch()
    first = _door._Outcome(action=_NO_ACTION)
    async with _tenant_session() as db:
        package, _ = await _door._check(db, member, pid, _NO_ACTION, first, True, False, False,
                                        org=org, may_use=user.has_permission)
    if first.refusal == _door.NOT_DECLARED:
        first.refusal = None
    if first.refusal is None and first.viewer:
        first.refusal = _door.READ_ONLY
    raw: bytes | None = None
    if first.refusal is not None:
        _from_outcome(batch, first, None)
        batch.viewer, batch.version = first.viewer, first.version
    else:
        raw = await _door._read_body(request)
        if raw is None:
            _refuse(batch, 413, _door.BODY_TOO_LARGE, _door.BODY_OVER_CAP)
    ops: Any = None
    if batch.error is None and raw is not None:
        ops = _ops(raw)
        batch.total = _count(raw) if isinstance(ops, tuple) else len(ops)
        if isinstance(ops, tuple):
            status, code, message, index = ops
            _refuse(batch, status, code, message, index)
    if batch.error is None and isinstance(ops, list):
        with _door._writer_slot(org, True) as admitted:
            if not admitted:
                busy = _door._busy()
                batch.error, batch.reason, batch.outcome = busy.error, busy.reason, busy.outcome
                batch.audited = True
            else:
                async with _tenant_session() as db:
                    held = await _second_check(db, member, pid, org, ops, batch,
                                               user.has_permission)
                    if held is not None:
                        package = held
                        await _apply(db, member, held, batch)
                    await _audit(db, pid, member, batch)
    if not batch.audited:
        await record_app_audit_bound(app_id=pid, user_email=member, kind="action",
                                           detail=_row(batch, None, batch.index))
    if batch.error is not None:
        raise _with_index(batch.error, batch.index)
    if isinstance(package, packages_store.Package):
        await _emit(batch, package, member, org)
    return _answer(batch)
