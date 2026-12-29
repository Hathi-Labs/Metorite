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
each value in strict mode, so a wrong value opens no card. Neither does a value
that the app can never store (:func:`_storable`): a date that is no date, and a
number out of its range.

**The card (:func:`prepare`).** It reads the deal or the project through the
app, as the caller, so the refusal of the app comes before a card. The title is
the server's. Each name is a value of a record, and the card marks it. The card
names a stage, a lost reason and a project, and never a bare id. Two projects
can have one name, so the card also shows where the project is, who made it and
when, and if it is personal. A ``note`` says what the app does by itself after a
stage move: it can start automations, and it can fill the probability.

**The send (:func:`send`).** One call and no retry. A 2xx is ``done``, a 4xx is
``refused``, and each other result is ``unknown``: the write ran, or it did not.
The answer of a done write is the id and ``updated_at`` only. A PATCH of a deal
answers the whole deal, and an app with no declared read would get it. A refusal
gives the status and the sentence of the app, and never its body: the 412 of
``projects.core.require_precondition`` holds the whole record in ``current``.

⚠️ Import ``gateway.routes.crm`` only inside a function. The CRM package reaches
``admin.me``, which imports this package, so an import at the top is a cycle.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from types import SimpleNamespace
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
from gateway.routes.projects.core import assert_holds_tasks, assert_project_open_for_writes
from gateway.routes.studio import door_op
from pydantic import BaseModel, ValidationError

__all__ = ["DONE", "REFUSED", "UNKNOWN", "Card", "Sent", "args_of", "call_of",
           "place_moved", "prepare", "send"]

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
    "importance": "Priority", "estimate_mins": "Estimate (minutes)",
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

#: The keys that no write may make empty: the name of the record.
_NEVER_BLANK = frozenset({"name", "title"})
#: The range of each number: what the column holds, and for a percent and the
#: importance the scale of the product (``projects/templates.py`` holds 0 to 3).
#: A number out of its range would fail in the database after the card.
_RANGES: dict[str, tuple[float, float]] = {
    "probability": (0, 100), "importance": (0, 3), "estimate_mins": (0, 2**31 - 1),
    "amount": (-999_999_999_999.99, 999_999_999_999.99),
}
_CURRENCY = re.compile(r"[A-Za-z]{3}", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
#: The years that a date may hold, so no zone moves it out of the calendar.
_YEARS = range(1900, 3000)

#: The codes of a project that takes no task, so the screen can say why with a
#: sentence of ours. The sentence of Projects names the project.
PROJECT_ARCHIVED = "project_archived"
PROJECT_HOLDS_NO_TASKS = "project_holds_no_tasks"
#: The code of the CRM for a stage that the pipeline of the deal does not list.
STAGE_NOT_IN_PIPELINE = "stage_not_in_pipeline"

#: The words of what a stage move does by itself (``crm.pipeline``).
CLOSES_LINE = "This closes the deal and can start automations."
#: A new task sends ``pm.task.created``, which a workflow can start on. A delete
#: of the task does not take back what the workflow did.
NEW_TASK_LINE = "A new task can start automations. A delete of the task does not stop them."
DELETE_LINE = "You can delete the task in Projects."
MOVES_LINE = "A new stage can start automations. A move back does not stop them."
PROBABILITY_LINE = "The deal has no probability, so it takes the one of the new stage."

#: The most parents that the card names. The tree of Projects is not deeper.
MAX_PARENTS = 6
#: The most seconds of all the reads behind one card. Each call has its own
#: limit too, but a chain of slow reads must not hold the ask for minutes.
PREPARE_S = 20.0


#: The start of the stamp of a new task: a hash of the place on its card. No
#: ``updated_at`` starts so, and no call sends it to an app.
PLACE_STAMP = "place:"


@dataclass(frozen=True)
class Card:
    """What the ask read for the card: the server title, the app that holds the
    record, the change, and the *stamp*. For a deal the stamp is the
    ``updated_at`` that the write sends back. For a new task it is the hash of
    the place on the card (:data:`PLACE_STAMP`)."""

    title: str
    undo_in: str
    change: dict[str, Any]
    stamp: str | None = None
    #: The line under the title in place of "You can undo this in ...".
    class_line: str = ""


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


def _is_day(value: Any, *, time: bool) -> bool:
    """True for a text that the app parses as a date, or with *time* as a date
    with or without a time. A time needs its zone: the app stores a time with no
    zone as UTC, and the member who typed it meant another moment. The parsers are the ones of ``coerce_write_values``.
    A week date and a date with no dash parse too, and a member cannot read
    them, so they are refused."""
    if not isinstance(value, str) or not _DATE.fullmatch(value[:10]) or value[10:11] not in ("", "T", " "):
        return False
    try:
        if len(value) == 10 or not time:
            return date.fromisoformat(value).year in _YEARS
        when = datetime.fromisoformat(value)
        return when.tzinfo is not None and when.astimezone(UTC).year in _YEARS
    except (OverflowError, ValueError):
        return False


def _storable(key: str, value: Any) -> bool:
    """False for a value that the app can never store as the card shows it."""
    if key in _NEVER_BLANK:
        return isinstance(value, str) and bool(value.strip())
    if key in _RANGES:
        low, high = _RANGES[key]
        # The column of the amount holds two decimals, and it rounds the rest.
        return (isinstance(value, (int, float)) and low <= value <= high
                and (key != "amount" or round(value, 2) == value))
    if key == "currency":
        return isinstance(value, str) and _CURRENCY.fullmatch(value) is not None
    if key in ("start_date", "expected_close_date", "due_at"):
        return _is_day(value, time=key == "due_at")
    return True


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
            # A key of the caller goes back in the answer, so it must be plain.
            raise door_op.BadArgs(key[:64] if key.isascii() else None)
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
    for key, value in body.items():
        if not _storable(key, value):
            raise door_op.BadArgs(key)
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
    if stamp is not None and not stamp.startswith(PLACE_STAMP):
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


async def _names(request: Request, args: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The row behind each id of *args*, by key and then by id, with its name in
    ``name``. An id that the app does not hold is refused, so the card never
    shows a bare id."""
    out: dict[str, dict[str, Any]] = {}
    for key, (path, field) in _NAMED.items():
        if key not in args:
            continue
        rows = await _read(request, _get(path))
        out[key] = {str(r.get("id")): {"name": str(r[field]), "type": r.get("type")}
                    for r in rows if isinstance(r, dict) and r.get(field)
                    } if isinstance(rows, list) else {}
        if args[key] not in out[key]:
            raise door_op.BadArgs(key)
    return out


def _row(key: str, new: Any, old: Any = None, *, change: bool) -> dict[str, Any]:
    row: dict[str, Any] = {"key": key, "label": LABELS[key], "new": new}
    if change:
        row["old"] = old
    return row


def _side_effects(args: Mapping[str, Any], deal: Mapping[str, Any],
                  stage: Mapping[str, Any]) -> tuple[str, list[str]]:
    """What ``crm.pipeline.apply_status_transition`` does by itself on a move to
    *stage*: the line under the title, and the notes. A move to the stage that
    the deal has does nothing."""
    from gateway.routes.crm.core import CLOSING_TYPES

    if args["status_id"] == str(deal.get("status_id") or ""):
        return "", []
    closes = stage["type"] in CLOSING_TYPES
    notes = [] if closes else [MOVES_LINE]
    if "probability" not in args and deal.get("probability") is None:
        notes.append(PROBABILITY_LINE)
    return CLOSES_LINE if closes else "", notes


async def _in_pipeline(request: Request, deal: Mapping[str, Any], stage_id: str) -> None:
    """Refuse a stage that the pipeline of the deal does not list, as
    ``crm.records._check_stage_in_pipeline`` does after Approve. A pipeline with
    no listed stage takes any. For a deal with no pipeline the CRM decides at
    the write, because its rule there follows a flag that this read cannot see."""
    if not deal.get("pipeline_id") or stage_id == str(deal.get("status_id") or ""):
        return
    rows = await _read(request, _get("/crm/pipelines"))
    for row in rows if isinstance(rows, list) else ():
        if str(row.get("id")) == str(deal["pipeline_id"]):
            listed = {str(s.get("id")) for s in row.get("stages") or ()}
            if listed and stage_id not in listed:
                raise HTTPException(status_code=422, detail={
                    "code": STAGE_NOT_IN_PIPELINE,
                    "message": "This stage is not in the pipeline of the deal."})


async def _deal_card(request: Request, door: DoorOp, args: dict[str, Any]) -> Card:
    from gateway.routes.crm.currency import normalise_currency

    read = studio_read_op("crm", "get_deal")
    if read is None:  # the manifest fence holds it
        raise Unavailable
    deal = await _read(request, build_call(read.app, read.name, {"record_id": args["record_id"]}))
    if not isinstance(deal, dict) or not isinstance(deal.get("updated_at"), str):
        raise Unavailable
    names = await _names(request, args)
    line, notes = "", []
    if "status_id" in args:
        stage = names["status_id"][args["status_id"]]
        await _in_pipeline(request, deal, args["status_id"])
        line, notes = _side_effects(args, deal, stage)
        if stage["type"] == "lost" and args["status_id"] != str(deal.get("status_id") or "") \
                and not (args.get("lost_reason_id") or deal.get("lost_reason_id")):
            raise door_op.BadArgs("lost_reason_id")
    held_in = normalise_currency(deal.get("currency"))
    rows = []
    for key in (k for k in LABELS if k in args):
        new, old = args[key], deal.get(key)
        if key in names:
            held = (names[key].get(str(old)) or {}).get("name") if old else None
            if key == "status_id":
                held = held or deal.get("status_name")
            new, old = names[key][args[key]]["name"], held
        row = _row(key, new, old, change=True)
        if key == "amount":  # a number alone does not say how much money it is
            row |= {"unit": normalise_currency(args.get("currency", held_in)), "old_unit": held_in}
        rows.append(row)
    return Card(f"{door.route.title}.", "the CRM",
                {"kind": "update", "place": {"label": "Deal", "name": deal.get("name")},
                 "rows": rows, "notes": notes}, stamp=deal["updated_at"], class_line=line)


async def _node(request: Request, node_id: str) -> dict[str, Any]:
    node = await _read(
        request, _get(f"/projects/nodes/{node_id}", "/projects/nodes/{project_id}"))
    if not isinstance(node, dict) or not node.get("name"):
        raise Unavailable
    return node


def _takes_tasks(project: Mapping[str, Any]) -> None:
    """Refuse an archived project, a folder and a space with the two rules of
    Projects. A hidden parent has no id in the answer, and the node is no space."""
    node = SimpleNamespace(
        name=project["name"], kind=project.get("kind"), archived_at=project.get("archived_at"),
        parent_project_id=project.get("parent_project_id") or project.get("parent_hidden") or None,
        personal_owner=project.get("personal") or None)
    for code, rule in ((PROJECT_HOLDS_NO_TASKS,
                        lambda: assert_holds_tasks(node, then="Create the task in")),
                       (PROJECT_ARCHIVED, lambda: assert_project_open_for_writes(node))):
        try:
            rule()
        except HTTPException as exc:
            raise HTTPException(status_code=exc.status_code, detail={
                "code": code, "message": str(exc.detail)}) from None


async def _place(request: Request, project: Mapping[str, Any]) -> dict[str, Any]:
    """Where *project* is, as the member can see it: each parent from the top,
    if it is personal, its lead, who made it and when. Two projects of one name
    differ here. A parent that the member may not see is said, and never named.
    A path past :data:`MAX_PARENTS` says that it has more."""
    path: list[dict[str, Any]] = []
    node, hidden, seen = project, bool(project.get("parent_hidden")), {str(project.get("id"))}
    more = False
    while not hidden and (up := node.get("parent_project_id")):
        if str(up) in seen or len(path) == MAX_PARENTS:
            more = True
            break
        seen.add(str(up))
        try:
            node = await _node(request, str(up))
        except HTTPException:  # the member lost the parent between two reads
            hidden = True
            break
        path.insert(0, {"level": node.get("level"), "name": node["name"]})
        hidden = bool(node.get("parent_hidden"))
    made = " by ".join(filter(None, (str(project.get("created_at") or "")[:10],
                                      str(project.get("created_by") or ""))))
    facts = [("Sharing", "Personal project" if project.get("personal") else "Shared project"),
             ("Lead", project.get("lead")), ("Created", made)]
    return {"label": "Project", "name": project["name"], "path": path, "hidden": hidden, "more": more,
            "facts": [{"label": k, "value": v} for k, v in facts if v]}


async def _task_card(request: Request, door: DoorOp, args: dict[str, Any]) -> Card:
    project = await _node(request, args["project_id"])
    _takes_tasks(project)
    rows = [_row(k, args[k], change=False) for k in LABELS if k in args]
    place = await _place(request, project)
    seen = hashlib.sha256(json.dumps(place, sort_keys=True, default=str).encode()).hexdigest()
    return Card(f"{door.route.title}.", "Projects",
                {"kind": "create", "place": place, "rows": rows, "notes": [NEW_TASK_LINE]},
                stamp=PLACE_STAMP + seen, class_line=DELETE_LINE)


#: The card of each op. A new write op needs an entry here, and the unit fence
#: holds the keys equal to the ops of ``STUDIO_WRITE_APPS``.
CARDS = {"crm.update_deal": _deal_card, "projects.create_task": _task_card}


async def prepare(request: Request, door: DoorOp, args: dict[str, Any]) -> Card:
    """Read what the card shows, as the caller. The caller holds no session.

    It raises the refusal of the app (``HTTPException``), :class:`door_op.BadArgs`
    for an id that names nothing, and :class:`Unavailable`. The reads of one card
    have :data:`PREPARE_S` in all."""
    try:
        async with asyncio.timeout(PREPARE_S):
            card = await CARDS[f"{door.app.id}.{door.name}"](request, door, args)
    except TimeoutError:
        _log.warning("studio.core_write.prepare_timeout", op=door.name)
        raise Unavailable from None
    return replace(card, change=app_requests.clean_change(card.change))


#: The 4xx answers that a second try can lose: a time limit, an early call, a rate limit.
_PASSING = frozenset({408, 425, 429})


async def place_moved(request: Request, door: DoorOp, args: Any, stamp: Any) -> bool:
    """True when the place on the card of a new task is not the place of the
    project now: the project moved, or it has another name or lead. The member
    approved the old place, so the write must not run. The caller holds no
    session, and it spends nothing before this read.

    A stamp of a deal is False with no read, because the CRM checks it at the
    write. A refusal of the read is False too: Projects gives the same refusal
    at the write. A refusal that passes (:data:`_PASSING`) says nothing about the
    write, so it raises :class:`Unavailable`, as no answer does."""
    if not isinstance(stamp, str) or not stamp.startswith(PLACE_STAMP):
        return False
    try:
        return (await prepare(request, door, _checked(door, args))).stamp != stamp
    except HTTPException as exc:
        if exc.status_code in _PASSING:
            raise Unavailable from None
        return False
    except door_op.BadArgs:
        return False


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
