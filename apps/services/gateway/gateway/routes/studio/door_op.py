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
args, to ``app_manifests.build_call`` (AD-7). A ``BadCall`` raises
:class:`BadArgs` with the key name. Before the build, the row limit of the
args is at most :data:`MAX_ROWS` (AD-12), and a paged op with no limit gets
:data:`MAX_ROWS`. So the app reads no more rows than the door gives, and a
cursor of the app never skips a row that the door cut.

**The identity.** The call carries the inbound ``Authorization``,
``X-User-Email``, ``X-User-Role`` and ``X-Actor-Via`` (:data:`FORWARDED`).
The door refuses a call that sends one of them twice (:func:`repeated`),
before the body read. The door never makes a header from the
``UserContext``, and it never reads the internal token. It sends no proof of
a direct write (B2c-1) and no cookie. A read sends no body. A core write of
BRAIN-8c sends the body and the ``If-Match`` of its :class:`Call`, through
:func:`call_app`, and only ``core_write.py`` builds one, after the approval of
the member. ``test_studio_direct_proof.py`` holds that this file never names
that proof header. So the app decides the call as it decides a call of the member, and the app's own gates and rules of
who sees what hold.

**The context.** :func:`call_app` sends the call in a NEW task. A task runs in a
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

**Who calls it.** The chat tool ``studio_app_read`` of
``acb_skills/studio_tools.py`` sends a read, and it wraps the answer as
untrusted text (AD-10). A screen of an app reads through ``realDoor.ts`` of the
workbench: the core reads of BRAIN-8a go to the network from a code screen
(BRAIN-8b).

⚠️ The door adds NO untrusted wrap. So a new consumer that gives this answer to
a model must apply the wrap of AD-10 and drop each key that names a secret, as
``acb_common.door_values.door_value`` does.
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
    path_params,
    studio_read_op,
)
from fastapi import Request
from fastapi.responses import Response

__all__ = ["FORWARDED", "LIMIT_ARG", "LOOPBACK", "MAX_ANSWER_BYTES", "MAX_ROWS",
           "STUDIO_PREFIX", "TIMEOUT_S", "Answer", "BadArgs", "by_number", "call_app",
           "call_of", "cut", "forwarded", "repeated", "run", "size_of"]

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

#: The same key of a list that pages by number (BRAIN-8a, CRM and Projects).
#: The door lowers it before the call. A cut after the call would give 50 rows
#: of a page of 200, and page 2 would then skip 150 rows.
PAGE_SIZE_ARG = "page_size"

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
    #: BRAIN-8a. A page by number that lost rows to :data:`MAX_ANSWER_BYTES`:
    #: the ``page_size`` that fits. The next page starts after the whole page,
    #: so the caller asks again from page 1 with this size, and loses no row.
    page_size_fits: int | None = None
    #: A 4xx of the app, unchanged.
    reply: Response | None = None
    #: A 5xx, an answer that is not JSON, or no answer in time.
    unavailable: bool = False
    retry_after: str | None = None


def by_number(door: DoorOp) -> bool:
    """True when *door* pages with ``page`` and ``page_size``: a core read of a
    list (BRAIN-8a). The answer of the app does not say it, so the door reads
    it from the op. Fence: ``test_studio_core_reads.py`` holds this answer
    against the real args of each op."""
    return (studio_read_op(door.app.id, door.name) is not None
            and not path_params(door.route.path))


def size_of(door: DoorOp, call: Call) -> int | None:
    """The rows of one page of *call*, or None when *door* does not page by
    number. With no ``page_size``, both apps give :data:`MAX_ROWS` rows."""
    if not by_number(door):
        return None
    sent = dict(call.query).get(PAGE_SIZE_ARG)
    return int(sent) if sent is not None else MAX_ROWS


def _page_size(value: Any) -> int:
    """The number of *value*, the size of a page (BRAIN-8a). Any spelling but a
    whole number or its digits is :class:`BadArgs`. The app reads ``" 100"``
    and ``100.0`` as 100, so such a value would pass the cap."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and _LIMIT_TEXT.fullmatch(value):
        return int(value)
    raise BadArgs(PAGE_SIZE_ARG)


def _limited(door: DoorOp, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """*args* with the row limit at most :data:`MAX_ROWS` (AD-12), and True
    when the door lowered a limit of the caller. A paged op with no limit gets
    :data:`MAX_ROWS`, so its cursor points after the last row that the door
    gives. A limit of another type goes on as it is, and the app refuses it."""
    page = door.route.page
    key = page.limit if page is not None else (
        PAGE_SIZE_ARG if by_number(door) else LIMIT_ARG)
    value = args.get(key)
    out = dict(args)
    if value is None:
        if page is not None:
            out[key] = MAX_ROWS
        return out, False
    if key == PAGE_SIZE_ARG:
        wanted = _page_size(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        wanted = value
    elif isinstance(value, str) and _LIMIT_TEXT.fullmatch(value):
        wanted = int(value)
    else:
        return out, False
    if wanted <= MAX_ROWS:
        return out, False
    out[key] = MAX_ROWS
    return out, True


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
    args, lowered = _limited(door, args)
    try:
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
    follows no redirect. An error of the app comes back as its 500. A call with
    a body or a version (a core write of BRAIN-8c) sends them too."""
    sent = dict(headers)
    if call.body:
        sent["content-type"] = "application/json"
    if call.if_match is not None:
        sent["if-match"] = call.if_match
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=LOOPBACK,
                                 follow_redirects=False, trust_env=False) as client:
        return await client.request(call.method, call.path, params=list(call.query),
                                    headers=sent, content=call.body or None)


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


def _fits(body: Any, result: Any, size: int | None) -> int | None:
    """The ``page_size`` that fits, when the byte cap cut rows of a page of
    *size* rows. None when no row is lost, when the op does not page by number
    (*size* is None), and when no smaller page exists: one row alone is then
    over the cap, and the caller reads that record by its id."""
    if size is None or not isinstance(body, dict) or not isinstance(result, dict):
        return None
    kept = [len(result[k]) for k, v in body.items()
            if isinstance(v, list) and len(result[k]) < min(len(v), MAX_ROWS)]
    if not kept:
        return None
    fits = max(1, min(kept))
    return fits if fits < size else None


def _full(result: Any) -> bool:
    """True when *result* is a list of :data:`MAX_ROWS` rows or more, or holds
    one at its top level. After the door lowered the limit, a full list means
    that the app can hold more rows."""
    if isinstance(result, list):
        return len(result) >= MAX_ROWS
    if isinstance(result, dict):
        return any(isinstance(v, list) and len(v) >= MAX_ROWS for v in result.values())
    return False


def _answer_of(reply: httpx.Response, lowered: bool = False,
               size: int | None = None) -> Answer:
    status = reply.status_code
    retry = _retry_after(reply)
    if 200 <= status < 300:
        try:
            body = reply.json() if reply.content else None
        except ValueError:
            _log.warning("studio.door_op.not_json", status=status)
            return Answer(status, unavailable=True)
        result, truncated = cut(body)
        return Answer(status, result=result, truncated=truncated or (lowered and _full(result)),
                      page_size_fits=_fits(body, result, size))
    if 400 <= status < 500:
        headers = {"Retry-After": retry} if retry is not None else None
        return Answer(status, reply=Response(
            content=reply.content, status_code=status,
            media_type=reply.headers.get("content-type"), headers=headers))
    _log.warning("studio.door_op.app_failed", status=status)
    return Answer(status, unavailable=True, retry_after=retry)


async def call_app(request: Request, call: Call) -> httpx.Response | None:
    """The answer of the app to *call*, sent through ``request.app`` as the
    caller, in a new task. None past :data:`TIMEOUT_S` and for each error of
    the send. For a write, None means that nobody knows if it ran. The caller
    holds no session during this await."""
    task = asyncio.create_task(_send(request.app, call, forwarded(request.headers)))
    try:
        return await asyncio.wait_for(task, TIMEOUT_S)
    except TimeoutError:
        _log.warning("studio.door_op.timeout", template=call.template)
    except Exception as exc:
        # The log names the type only: a value of a header must not leave.
        _log.warning("studio.door_op.send_failed", template=call.template,
                     error=type(exc).__name__)
    return None


async def run(request: Request, call: Call, lowered: bool = False,
              size: int | None = None) -> Answer:
    """Send *call* through ``request.app`` as the caller, in a new task, and
    read the answer. *lowered* says that :func:`call_of` lowered the row
    limit, and *size* is :func:`size_of`. The caller holds no session during
    this await.

    A call past :data:`TIMEOUT_S`, and each error of the send (a header value
    that is not ASCII, for one), gives :attr:`Answer.unavailable`. The door
    then answers 503 with its audit row, never a 500."""
    reply = await call_app(request, call)
    if reply is None:
        return Answer(None, unavailable=True)
    return _answer_of(reply, lowered, size)
