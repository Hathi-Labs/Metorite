"""The executor of a door op at the Studio action door (STU-B2b-2b).

Spec: ``project-docs/specs/ai_studio.md`` §14 B2b-2. The checks stay in
``invoke.py``. This module holds only the call: it builds it, sends it to the
app, and reads the answer.

**The call is a loopback (B2b-2a).** The door sends the call through
``request.app`` with ``httpx.ASGITransport``, in the process and with no
network. So the app's own router runs it, with each gate of that router: for
Knowledge, ``require_knowledge_enabled``, ``feature:knowledge`` and
``capture_actor_via``. The door calls no handler directly, and it keeps no
second table of handlers (D136).

**The one builder.** :func:`call_of` gives the body of the door call, the
args, to ``app_manifests.build_call`` (AD-7). A core read of a screen
(STU-CF-R3 B1) is a ``sandbox`` row with no op, so it goes to
``build_route_call``, the builder that ``build_call`` calls. A ``BadCall`` raises
:class:`BadArgs` with the key name. Before the build, the row limit of the
args is at most :data:`MAX_ROWS` (AD-12), and a paged op with no limit gets
:data:`MAX_ROWS`. So the app reads no more rows than the door gives, and a
cursor of the app never skips a row that the door cut.

**A core write of a screen (STU-CF-R3 B2).** A ``sandbox_write`` row with no
op (:func:`is_screen_write`). Its body is ``{id, values}`` for an update and
``{values}`` for a create, and no other key (:func:`screen_write_args`).
Each key of ``values`` must be on the allowlist of the row,
``app_manifests.SCREEN_WRITE_FIELDS``. The builder puts ``values`` in
the JSON body of the call, and :func:`run` sends that body. It reads no row
limit.

**The identity.** The call carries the inbound ``Authorization``,
``X-User-Email``, ``X-User-Role`` and ``X-Actor-Via`` (:data:`FORWARDED`).
The door refuses a call that sends one of them twice (:func:`repeated`),
before the body read. The door never makes a header from the
``UserContext``, and it never reads the internal token. It sends no proof of
a direct write (B2c-1), no cookie, and no byte of the inbound body. A core
write sends only the body that the builder made. ``test_studio_direct_proof.py``
holds that this file never names that proof header. So the app decides the
call as it decides a call of the member, and the app's own gates and rules of
who sees what hold.

**The context.** :func:`run` sends the call in a NEW task. A task runs in a
copy of the context, so a ContextVar that the inner request sets
(``ACTOR_VIA`` of ``routes/projects/core.py`` and ``_TENANT`` of
``acb_common/db.py`` among them) does not come back to the door. The caller
holds no database session during the call.

**The answer (AD-12).** A 2xx gives ``{result, truncated}``: the JSON of the
app with each list of its top level cut to :data:`MAX_ROWS` rows, then cut
to :data:`MAX_ANSWER_BYTES` bytes of JSON. ``truncated`` is also true when
the door lowered the limit and a list came back full, because the app can
hold more rows. A 4xx of the app is that app's own refusal: its status and
its bytes pass unchanged, with ``Retry-After``. A 5xx, an answer that is not
JSON, a call past :data:`TIMEOUT_S` and an error of the send give
:attr:`Answer.unavailable`, which the door answers 503. ``Retry-After`` of
the app passes.

⚠️ **This is the dark server half, and nothing calls it yet.** No chat tool
of ``acb_skills/studio_tools.py`` sends a door op, and the page door of the
workbench (``realDoor.ts``) reads object sources only. The door adds NO
untrusted wrap. So the first consumer that gives this answer to a model must
apply the wrap of AD-10 and drop each key that names a secret, as
``door_value`` of ``agent_edge/tools.py`` does. Slice B2b-2c of
``ai_studio.md`` §14 owns that consumer.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from acb_common import get_logger
from acb_common.app_manifests import (
    BadCall,
    Call,
    DoorOp,
    build_call,
    screen_page_key,
    screen_write_fields,
)
from acb_common.app_manifests.base import build_route_call, path_params
from acb_common.mentions import mention_targets
from fastapi import Request
from fastapi.responses import Response

__all__ = ["FORWARDED", "LIMIT_ARG", "LOOPBACK", "MAX_ANSWER_BYTES", "MAX_ROWS",
           "STUDIO_PREFIX", "TIMEOUT_S", "WRITE_KEYS", "Answer", "BadArgs", "call_of", "cut",
           "forwarded", "is_screen_write", "repeated", "run", "screen_write_args"]

_log = get_logger("gateway.studio.door_op")

#: The inbound headers that the call carries, and no other identity header.
FORWARDED: tuple[str, ...] = ("authorization", "x-user-email", "x-user-role", "x-actor-via")

#: The base of the loopback URL. The transport sends nothing on a network.
LOOPBACK = "http://studio-door.loopback"

#: A route under this prefix is a route of Studio itself. The door refuses a
#: door op whose template starts with it, so a call never comes back to the
#: door.
STUDIO_PREFIX = "/studio"

#: AD-12: the rows of one list, and the bytes of one answer.
MAX_ROWS = 50
MAX_ANSWER_BYTES = 256 * 1024

#: The longest wait for the app, in seconds. A call past it is 503.
TIMEOUT_S = 30.0

#: A ``Retry-After`` value that passes: a whole number of seconds.
_RETRY_AFTER = re.compile(r"[0-9]{1,6}")

#: The ``args`` key of the row limit of an op that pages with no ``Page``, as
#: the edge names it (AD-12). A paged op names its own key in ``Page.limit``.
LIMIT_ARG = "limit"

#: A row limit sent as text, which the app reads as a number.
_LIMIT_TEXT = re.compile(r"[0-9]{1,9}")


class BadArgs(ValueError):
    """The body of the door call is not args that ``build_call`` can use.
    ``field`` is the key of the args, or None when the body is not a JSON
    object."""

    def __init__(self, field: str | None) -> None:
        super().__init__(field or "args")
        self.field = field


@dataclass(frozen=True)
class Answer:
    """What the app answered. Exactly one of ``reply``, ``unavailable`` and a
    2xx ``result`` holds."""

    #: The HTTP status of the app, or None when no answer came.
    status: int | None
    #: The JSON of a 2xx, cut by AD-12.
    result: Any = None
    truncated: bool = False
    #: A 4xx of the app, unchanged.
    reply: Response | None = None
    #: A 5xx, an answer that is not JSON, or no answer in time.
    unavailable: bool = False
    retry_after: str | None = None


def _limited(door: DoorOp, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """*args* with the row limit at most :data:`MAX_ROWS` (AD-12), and True
    when the door lowered a limit of the caller. A paged op with no limit gets
    :data:`MAX_ROWS`, so its cursor points after the last row that the door
    gives. A limit of another type goes on as it is, and the app refuses it.

    A core read of a screen (STU-CF-R3 B1) has no ``op`` and no ``Page``. Its
    key is ``app_manifests.screen_page_key``, the page size of the route, and
    a read with no page size gets :data:`MAX_ROWS` there too. The route counts
    ``page`` in units of that size, so a page of 50 rows skips no row. A
    screen read with no page key, the calendar window or a get, goes on as it
    is. A screen page size that is not a whole number of 1 or more, as an int
    or as plain ASCII digits, raises :class:`BadArgs`: the route reads text
    such as ``"+100"`` or ``"100.0"`` as 100, so the door fails closed."""
    out = dict(args)
    page = door.route.page
    if not door.name:
        screen_key = screen_page_key(door)
        if screen_key is None:
            return out, False
        return _screen_page(screen_key, out)
    else:
        key, paged = (page.limit if page is not None else LIMIT_ARG), page is not None
    value = args.get(key)
    if value is None:
        if paged:
            out[key] = MAX_ROWS
        return out, False
    if isinstance(value, int) and not isinstance(value, bool):
        wanted = value
    elif isinstance(value, str) and _LIMIT_TEXT.fullmatch(value):
        wanted = int(value)
    else:
        return out, False
    if wanted <= MAX_ROWS:
        return out, False
    out[key] = MAX_ROWS
    return out, True


def _screen_page(key: str, out: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """*out* with the screen page size *key* at most :data:`MAX_ROWS`, and
    True when the door lowered it. No page size gets :data:`MAX_ROWS`. Only an
    int that is not a bool, or text of plain ASCII digits, passes, and its
    value must be 1 or more. Each other value raises :class:`BadArgs`."""
    value = out.get(key)
    if value is None:
        out[key] = MAX_ROWS
        return out, False
    if isinstance(value, int) and not isinstance(value, bool):
        wanted = value
    elif isinstance(value, str) and _LIMIT_TEXT.fullmatch(value):
        wanted = int(value)
    else:
        raise BadArgs(key)
    if wanted < 1:
        raise BadArgs(key)
    if wanted <= MAX_ROWS:
        out[key] = wanted
        return out, False
    out[key] = MAX_ROWS
    return out, True


#: STU-CF-R3 B2. The keys of the body of a core write of a screen: ``id`` for
#: an update, and ``values`` for each write.
WRITE_KEYS: dict[bool, frozenset[str]] = {
    True: frozenset({"id", "values"}),
    False: frozenset({"values"}),
}


def is_screen_write(door: DoorOp) -> bool:
    """True when *door* is a core write of a screen (STU-CF-R3 B2): a row with
    no op that is not a GET. ``app_manifests.screen_write_op`` gives only
    ``sandbox_write`` rows of class B."""
    return not door.name and door.route.method != "GET"


#: A task route of Projects reads an @mention in a description, and then it
#: notifies the person and makes them a watcher (WS-27v). A screen writes
#: with no card, so it must never send a mention (STU-CF-R3 B2).
MENTION_PATH = "/projects/tasks"


def screen_write_args(door: DoorOp, body: dict[str, Any]) -> dict[str, Any]:
    """The args of the core write *door* from the body ``{id?, values}`` of
    the door call (STU-CF-R3 B2). An update names its record in ``id``, and
    ``id`` fills the one path parameter of the row. A create names none.

    The body takes no other key. ``values`` is an object, and each of its keys
    must be on the ALLOWLIST of the row, ``app_manifests.SCREEN_WRITE_FIELDS``.
    So a key that names an org, a member or an agent, a relation id, a Check,
    and a key that the model of the app drops never reach the app (R5). Each
    required key must be there. Each miss raises :class:`BadArgs` with the key
    name, and the app is not called."""
    names = path_params(door.route.path)
    fields = screen_write_fields(door)
    if len(names) > 1 or fields is None:  # pragma: no cover - each row of the table has its list
        raise BadArgs(None)
    allowed, required = fields
    wants = WRITE_KEYS[bool(names)]
    if set(body) != wants:
        missing = sorted(wants - set(body)) or sorted(set(body) - wants)
        raise BadArgs(missing[0][:64])
    values = body["values"]
    if not isinstance(values, dict):
        raise BadArgs("values")
    for key in values:
        if not isinstance(key, str) or key not in allowed:
            raise BadArgs(str(key)[:64])
    for key in sorted(required):
        if values.get(key) in (None, ""):
            raise BadArgs(key)
    if door.route.path.startswith(MENTION_PATH) and mention_targets(
        values.get("description") if isinstance(values.get("description"), str) else None
    ):
        raise BadArgs("description")
    args = dict(values)
    if names:
        if not isinstance(body["id"], str) or not body["id"]:
            raise BadArgs("id")
        args[names[0]] = body["id"]
    return args


def call_of(door: DoorOp, raw: bytes) -> tuple[Call, bool]:
    """The call of *door*, from the body *raw* of the door call, and True when
    the door lowered the row limit. An empty body means ``{}``. The ONE
    builder is ``app_manifests.build_call`` (AD-7)."""
    args: Any = {}
    if raw:
        try:
            args = json.loads(raw)
        except (ValueError, RecursionError):
            raise BadArgs(None) from None
    if not isinstance(args, dict):
        raise BadArgs(None)
    if is_screen_write(door):
        # STU-CF-R3 B2: a core write of a screen. Its body has a fixed shape,
        # and it reads no row limit.
        args, lowered = screen_write_args(door, args), False
    else:
        args, lowered = _limited(door, args)
    try:
        if not door.name:
            # STU-CF-R3 B1: a core read of a screen is a ``sandbox`` row with no
            # op. The one builder of a row, with the open query of the door.
            return build_route_call(door.route, args, open_query=True), lowered
        return build_call(door.app, door.name, args), lowered
    except BadCall as exc:
        raise BadArgs(exc.name[:64]) from None


def _values(headers: Any, name: str) -> list[str]:
    """Each value of the header *name* in *headers*."""
    getlist = getattr(headers, "getlist", None)
    if getlist is not None:
        return list(getlist(name))
    found = headers.get(name) if hasattr(headers, "get") else None
    return [] if found is None else [found]


def repeated(headers: Any) -> bool:
    """True when *headers* holds a name of :data:`FORWARDED` more than once.
    The door then refuses the call, because two values of one identity
    header give the app no single caller."""
    return any(len(_values(headers, name)) > 1 for name in FORWARDED)


def forwarded(headers: Any) -> dict[str, str]:
    """The headers of the call: each name of :data:`FORWARDED` that *headers*
    holds once. The door refuses a repeated one first (:func:`repeated`), and
    this function never sends one either."""
    out: dict[str, str] = {}
    for name in FORWARDED:
        values = _values(headers, name)
        if len(values) == 1:
            out[name] = values[0]
    return out


async def _send(app: Any, call: Call, headers: Mapping[str, str]) -> httpx.Response:
    """Send *call* to *app* in the process. The client holds no cookie and
    follows no redirect. An error of the app comes back as its 500."""
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    sent = dict(headers)
    extra: dict[str, Any] = {}
    if call.method != "GET":
        # STU-CF-R3 B2: a core write sends the JSON body that the one builder
        # made, and ``If-Match`` when the args named a version.
        sent["content-type"] = "application/json"
        if call.if_match is not None:
            sent["if-match"] = call.if_match
        extra["content"] = call.body
    async with httpx.AsyncClient(transport=transport, base_url=LOOPBACK,
                                 follow_redirects=False, trust_env=False) as client:
        return await client.request(call.method, call.path, params=list(call.query),
                                    headers=sent, **extra)


def _retry_after(reply: httpx.Response) -> str | None:
    found = reply.headers.get("retry-after")
    return found if found is not None and _RETRY_AFTER.fullmatch(found) else None


def _json_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _rows(result: Any) -> tuple[Any, bool]:
    """Each list of the top level of *result* cut to :data:`MAX_ROWS` rows."""
    if isinstance(result, list):
        return (result[:MAX_ROWS], True) if len(result) > MAX_ROWS else (result, False)
    if not isinstance(result, dict):
        return result, False
    cut_any = False
    out: dict[str, Any] = {}
    for name, value in result.items():
        if isinstance(value, list) and len(value) > MAX_ROWS:
            value, cut_any = value[:MAX_ROWS], True
        out[name] = value
    return out, cut_any


def _size(result: Any) -> tuple[Any, bool]:
    """*result* cut to at most :data:`MAX_ANSWER_BYTES` bytes of JSON. Each
    list of the top level loses rows from its end, the longest list first. A
    result that still does not fit is None."""
    if _json_size(result) <= MAX_ANSWER_BYTES:
        return result, False
    if isinstance(result, dict):
        out = dict(result)
        names = sorted((k for k, v in out.items() if isinstance(v, list)),
                       key=lambda k: -_json_size(out[k]))
        for name in names:
            rows = list(out[name])
            while rows and _json_size(out) > MAX_ANSWER_BYTES:
                rows = rows[: len(rows) // 2] if len(rows) > 1 else []
                out[name] = rows
            if _json_size(out) <= MAX_ANSWER_BYTES:
                return out, True
    if isinstance(result, list):
        rows = list(result)
        while rows and _json_size(rows) > MAX_ANSWER_BYTES:
            rows = rows[: len(rows) // 2] if len(rows) > 1 else []
        if _json_size(rows) <= MAX_ANSWER_BYTES:
            return rows, True
    return None, True


def cut(result: Any) -> tuple[Any, bool]:
    """``(result, truncated)``: *result* under the two caps of AD-12."""
    rows, by_rows = _rows(result)
    fitted, by_size = _size(rows)
    return fitted, by_rows or by_size


def _full(result: Any) -> bool:
    """True when *result* is a list of :data:`MAX_ROWS` rows or more, or holds
    one at its top level. After the door lowered the limit, a full list means
    that the app can hold more rows."""
    if isinstance(result, list):
        return len(result) >= MAX_ROWS
    if isinstance(result, dict):
        return any(isinstance(v, list) and len(v) >= MAX_ROWS for v in result.values())
    return False


def _answer_of(reply: httpx.Response, lowered: bool = False) -> Answer:
    status = reply.status_code
    retry = _retry_after(reply)
    if 200 <= status < 300:
        try:
            body = reply.json() if reply.content else None
        except ValueError:
            _log.warning("studio.door_op.not_json", status=status)
            return Answer(status, unavailable=True)
        result, truncated = cut(body)
        return Answer(status, result=result, truncated=truncated or (lowered and _full(result)))
    if 400 <= status < 500:
        headers = {"Retry-After": retry} if retry is not None else None
        return Answer(status, reply=Response(
            content=reply.content, status_code=status,
            media_type=reply.headers.get("content-type"), headers=headers))
    _log.warning("studio.door_op.app_failed", status=status)
    return Answer(status, unavailable=True, retry_after=retry)


async def run(request: Request, call: Call, lowered: bool = False) -> Answer:
    """Send *call* through ``request.app`` as the caller, in a new task, and
    read the answer. *lowered* says that :func:`call_of` lowered the row
    limit. The caller holds no session during this await.

    A call past :data:`TIMEOUT_S`, and each error of the send (a header value
    that is not ASCII, for one), gives :attr:`Answer.unavailable`. The door
    then answers 503 with its audit row, never a 500."""
    task = asyncio.create_task(_send(request.app, call, forwarded(request.headers)))
    try:
        reply = await asyncio.wait_for(task, TIMEOUT_S)
    except TimeoutError:
        _log.warning("studio.door_op.timeout", template=call.template)
        return Answer(None, unavailable=True)
    except Exception as exc:
        # The log names the type only: a value of a header must not leave.
        _log.warning("studio.door_op.send_failed", template=call.template,
                     error=type(exc).__name__)
        return Answer(None, unavailable=True)
    return _answer_of(reply, lowered)
