"""The core writes of a Studio app: a CRM deal and a project task (BRAIN-8c).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-8c.md``. The checks, the order
and the approval stay in ``invoke.py``. This module holds the parts that know
the two apps: the keys of a call, the reads behind its card, the send, and the
reading of the answer. It opens no session, and it writes no request.

**The set is apart.** The two ops come only from
``app_manifests.STUDIO_WRITE_APPS``. They are in no executor set of
``invoke.py``. So ``plan_workflow_write`` and ``run_workflow_write``, which read
``DELEGATED_EXECUTORS``, never reach them.

**The keys (:func:`args_of`).** The path parameters of the route and
``Route.studio_write_keys``, and no other. A null value is refused, because
``build_call`` drops it, and the card would then show a change that is never
sent. A list and an object are refused too. The body model of the route checks
each value in strict mode, so a wrong value opens no card.

**The card (:func:`prepare`).** It reads the deal or the project through the
app, as the caller, so the refusal of the app comes before a card. The title is
the server's. Each name is a value of a record, and the card marks it. The card
names a stage, a lost reason and a project, and never a bare id.

**The send (:func:`send`).** One call and no retry. A 2xx is ``done``, a 4xx is
``refused``, and each other result is ``unknown``: the write ran, or it did not.
The answer of a done write is the id and ``updated_at`` only. A PATCH of a deal
answers the whole deal, and an app with no declared read would get it. A refusal
gives the status and the sentence of the app, and never its body: the 412 of
``projects.core.require_precondition`` holds the whole record in ``current``.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from acb_common import get_logger
from acb_common.app_manifests import (
    VERSION_ARG,
    BadCall,
    Call,
    DoorOp,
    build_call,
    path_params,
    studio_read_op,
)
from fastapi import HTTPException, Request
from gateway import app_requests
from gateway.routes.studio import door_op
from pydantic import BaseModel, ValidationError

__all__ = ["DONE", "REFUSED", "UNKNOWN", "Card", "Sent", "args_of", "call_of",
           "prepare", "send"]

_log = get_logger("gateway.studio.core_write")

DONE = "done"
REFUSED = "refused"
UNKNOWN = "unknown"

#: The code of a 4xx of the app that names no code of its own.
APP_REFUSED = "app_refused"
APP_REFUSED_TEXT = "The app refused this change, so nothing was saved."
#: The 412 of the app: the record moved after the ask read it.
RECORD_CHANGED = "record_changed"
RECORD_CHANGED_TEXT = "This record changed after the card was made, so ask for the change again."
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
#: The most characters of a sentence of the app that the door passes on.
MAX_WORDS = 400

#: The words of each key on the card, in the order of the card.
LABELS: dict[str, str] = {
    "name": "Name", "title": "Title", "status_id": "Stage", "amount": "Amount",
    "currency": "Currency", "probability": "Probability (%)",
    "expected_close_date": "Expected close date", "lost_reason_id": "Lost reason",
    "lost_note": "Lost note", "next_step": "Next step", "description": "Description",
    "importance": "Importance", "estimate_mins": "Estimate (minutes)",
    "start_date": "Start date", "due_at": "Due date",
}

#: The keys that a call must hold, by op: a task always names its project, so
#: the card always shows where the text goes (the accepted risk of the row).
_REQUIRED: dict[str, tuple[str, ...]] = {"create_task": ("project_id", "title")}

#: The keys whose value is an id, with the read that names it: the path and the
#: key of the name in each row of the answer.
_NAMED: dict[str, tuple[str, str]] = {
    "status_id": ("/crm/statuses/deal", "name"),
    "lost_reason_id": ("/crm/lost-reasons", "label"),
}
_IDS = frozenset({"record_id", "project_id", *_NAMED})


@dataclass(frozen=True)
class Card:
    """What the ask read for the card: the server title, the app that holds the
    record, the change, and the ``updated_at`` that the write sends back."""

    title: str
    undo_in: str
    change: dict[str, Any]
    stamp: str | None = None


@dataclass(frozen=True)
class Sent:
    """What the app did with one write."""

    state: str
    status: int | None = None
    result: dict[str, Any] | None = None
    error: HTTPException | None = None


def _model_of(door: DoorOp) -> type[BaseModel]:
    """The body model of the route of *door*, from the live router."""
    from gateway.routes.agent_apps import _route_of

    route = _route_of(door.app, door)
    if route is None:
        raise LookupError(f"no route serves {door.route.method} {door.route.path}")
    return route.dependant.body_params[0].field_info.annotation


def _checked(door: DoorOp, args: Any) -> dict[str, Any]:
    """*args* when it holds only the keys of the op, with a plain value for
    each, else :class:`door_op.BadArgs` with the key."""
    if not isinstance(args, dict):
        raise door_op.BadArgs(None)
    names = path_params(door.route.path)
    allowed = {*names, *door.route.studio_write_keys}
    out: dict[str, Any] = {}
    for key, value in args.items():
        if key not in allowed or not isinstance(value, (str, int, float, bool)):
            raise door_op.BadArgs(str(key)[:64])
        if key in _IDS:
            try:
                value = str(uuid.UUID(value))
            except (AttributeError, TypeError, ValueError):
                raise door_op.BadArgs(key) from None
        out[key] = value
    for key in (*names, *_REQUIRED.get(door.name, ())):
        if key not in out or out[key] == "" or (isinstance(out[key], str) and not out[key].strip()):
            raise door_op.BadArgs(key)
    body = {k: v for k, v in out.items() if k not in names}
    if not body:
        raise door_op.BadArgs(None)
    try:
        _model_of(door).model_validate(body, strict=True)
    except ValidationError as exc:
        where = exc.errors()[0].get("loc") or ("args",)
        raise door_op.BadArgs(str(where[0])[:64]) from None
    return out


def args_of(door: DoorOp, raw: bytes) -> dict[str, Any]:
    """The args of an ask, from its body *raw*."""
    try:
        args = json.loads(raw)
    except (ValueError, RecursionError):
        raise door_op.BadArgs(None) from None
    return _checked(door, args)


def call_of(door: DoorOp, args: Any, stamp: str | None) -> Call:
    """The one call of the stored *args*, with *stamp* as its ``If-Match``. It
    checks the keys again, so a stored request of an older build that holds a
    key which left the list runs nothing. The ONE builder is ``build_call``."""
    given = dict(_checked(door, args))
    if stamp is not None:
        given[VERSION_ARG] = stamp
    try:
        return build_call(door.app, door.name, given)
    except BadCall as exc:
        raise door_op.BadArgs(exc.name[:64]) from None


# ── The answer of the app ──────────────────────────────────────────────────


def _json(reply: httpx.Response) -> Any:
    try:
        return reply.json() if reply.content else None
    except ValueError:
        return None


def _refusal(reply: httpx.Response) -> HTTPException:
    """The refusal of the app: its status, and one code and one sentence of it.
    No other part of the body passes, because a refusal can hold the record."""
    if reply.status_code == 412:
        return HTTPException(status_code=412, detail={
            "code": RECORD_CHANGED, "message": RECORD_CHANGED_TEXT})
    body = _json(reply)
    detail = body.get("detail") if isinstance(body, dict) else None
    code, words = APP_REFUSED, APP_REFUSED_TEXT
    if isinstance(detail, str) and detail.strip():
        words = detail
    elif isinstance(detail, Mapping):
        found = detail.get("code") or detail.get("error")
        if isinstance(found, str) and _CODE.fullmatch(found):
            code = found
        if isinstance(detail.get("message"), str) and detail["message"].strip():
            words = detail["message"]
    if len(words) > MAX_WORDS:
        words = words[:MAX_WORDS] + "..."
    retry = reply.headers.get("retry-after")
    return HTTPException(
        status_code=reply.status_code, detail={"code": code, "message": words},
        headers={"Retry-After": retry} if retry and retry.isdecimal() else None)


class Unavailable(Exception):
    """A read behind the card got no answer. Nothing was sent, so a new ask is
    safe."""


async def _read(request: Request, call: Call) -> Any:
    """The JSON of a read behind the card. A 4xx raises the refusal of the app."""
    reply = await door_op.call_app(request, call)
    if reply is not None and 400 <= reply.status_code < 500:
        raise _refusal(reply)
    body = _json(reply) if reply is not None and 200 <= reply.status_code < 300 else None
    if body is None:
        raise Unavailable
    return body


def _get(path: str, template: str | None = None) -> Call:
    return Call(method="GET", template=template or path, path=path, query=(), body=b"")


# ── The card ───────────────────────────────────────────────────────────────


async def _names(request: Request, args: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """The names behind each id of *args*, by key and then by id. An id that the
    app does not hold is refused, so the card never shows a bare id."""
    out: dict[str, dict[str, str]] = {}
    for key, (path, field) in _NAMED.items():
        if key not in args:
            continue
        rows = await _read(request, _get(path))
        out[key] = {str(r.get("id")): str(r.get(field) or "")
                    for r in rows if isinstance(r, dict)} if isinstance(rows, list) else {}
        if not out[key].get(args[key]):
            raise door_op.BadArgs(key)
    return out


def _row(key: str, new: Any, old: Any = None, *, change: bool) -> dict[str, Any]:
    row: dict[str, Any] = {"key": key, "label": LABELS[key], "new": new}
    if change:
        row["old"] = old
    return row


async def _deal_card(request: Request, door: DoorOp, args: dict[str, Any]) -> Card:
    read = studio_read_op("crm", "get_deal")
    if read is None:  # the manifest fence holds it
        raise Unavailable
    deal = await _read(request, build_call(read.app, read.name, {"record_id": args["record_id"]}))
    if not isinstance(deal, dict) or not isinstance(deal.get("updated_at"), str):
        raise Unavailable
    names = await _names(request, args)
    rows = []
    for key in (k for k in LABELS if k in args):
        new, old = args[key], deal.get(key)
        if key in names:
            held = names[key].get(str(old)) if old else None
            if key == "status_id":
                held = held or deal.get("status_name")
            new, old = names[key][args[key]], held
        rows.append(_row(key, new, old, change=True))
    return Card(f"{door.route.title}.", "the CRM",
                {"kind": "update", "place": {"label": "Deal", "name": deal.get("name")},
                 "rows": rows}, stamp=deal["updated_at"])


async def _task_card(request: Request, door: DoorOp, args: dict[str, Any]) -> Card:
    pid = args["project_id"]
    project = await _read(
        request, _get(f"/projects/nodes/{pid}", "/projects/nodes/{project_id}"))
    if not isinstance(project, dict) or not project.get("name"):
        raise Unavailable
    rows = [_row(k, args[k], change=False) for k in LABELS if k in args]
    return Card(f"{door.route.title}.", "Projects",
                {"kind": "create", "place": {"label": "Project", "name": project["name"]},
                 "rows": rows})


#: The card of each op. A new write op needs an entry here, and the unit fence
#: holds the keys equal to the ops of ``STUDIO_WRITE_APPS``.
CARDS = {"crm.update_deal": _deal_card, "projects.create_task": _task_card}


async def prepare(request: Request, door: DoorOp, args: dict[str, Any]) -> Card:
    """Read what the card shows, as the caller. The caller holds no session.

    It raises the refusal of the app (``HTTPException``), :class:`door_op.BadArgs`
    for an id that names nothing, and :class:`Unavailable`."""
    card = await CARDS[f"{door.app.id}.{door.name}"](request, door, args)
    return Card(card.title, card.undo_in, app_requests.clean_change(card.change), card.stamp)


# ── The send ───────────────────────────────────────────────────────────────


async def send(request: Request, call: Call) -> Sent:
    """Send the write *call* ONE time, as the caller, and say what happened. The
    approval is spent and committed before this call, and no session is open."""
    reply = await door_op.call_app(request, call)
    if reply is None:
        return Sent(UNKNOWN)
    status = reply.status_code
    if 400 <= status < 500:
        return Sent(REFUSED, status, error=_refusal(reply))
    body = _json(reply) if 200 <= status < 300 else None
    if not isinstance(body, dict) or not isinstance(body.get("id"), str):
        _log.warning("studio.core_write.unknown", template=call.template, status=status)
        return Sent(UNKNOWN, status)
    stamp = body.get("updated_at")
    return Sent(DONE, status, result={
        "id": body["id"], "updated_at": stamp if isinstance(stamp, str) else None})
