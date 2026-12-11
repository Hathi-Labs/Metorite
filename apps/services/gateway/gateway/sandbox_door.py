"""The size cap and the log line of the sandbox door (SBX-2, task 3801).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.2 decisions 8, 9 and 13.

``SandboxDoorLimits`` is a pure ASGI middleware. It opens one record of the
call for each HTTP request (``sandbox_capabilities.open_door_call``). The
sandbox sibling of branch 0 (``acb_auth.deps._sandbox_user``) fills it at its
last step. A request that the sibling did not admit passes through byte for
byte, with one step before its status. When the sibling refused a live
capability for a code of ``COUNTED_REFUSALS``, the middleware adds 1 to the
refusal counter of the token BEFORE it forwards ``http.response.start``
(``sandbox_capabilities.count_refusal``, §12.4 decision 9). So the count
exists before the client reads the status. For an admitted call, the middleware buffers the answer up to
:data:`~acb_auth.sandbox_capabilities.ANSWER_CAP_BYTES` (4 MB). A larger
answer becomes the 422 ``sandbox_response_too_large``, and no byte of it
leaves. After the answer it writes the line ``sandbox.door.call``.

**The 5xx count (SBX-5b3, §12.6 decision 20).** When the answer to a call
with a noted capability row is a 5xx, or the app raises, the middleware adds
1 to the 5xx count of the token (``sandbox_door_faults.count_fault``) BEFORE
it forwards ``http.response.start``. It counts once for each request. A
persist of a user tool refuses a run with a count above 0.

**The answer count (SBX-12a, §12.12 decision 3).** When the answer to a
call with a noted capability row is a 403, a 404 or a 429, the middleware
adds 1 to the answer count of the token (``sandbox_door_faults.count_answer``)
BEFORE it forwards ``http.response.start``. It counts once for each request.
A refusal that ``count_refusal`` took gets no answer count, so a door call
gives one count and at most one mark. A failed run of a user tool with a
count above 0 gets no repair.

**The mail-read count (SBX-2b-1, §12.2).** When the answer to an admitted
call of one of the four CRM record timelines is a 200, the middleware adds 1
to the mail-read count of the token (``sandbox_door_faults.count_mail_read``)
BEFORE it forwards ``http.response.start``. It counts once for each request.
A refused call gets no mail-read count. The orchestrator reads the count
after the run and marks the run as one that read outside content (Q3).

**The body cap (SBX-2d, §12.2, the slice SBX-2d).** A door request for a
pair of ``app_manifests.SANDBOX_POST_READ_PAIRS`` carries a body of at most
:data:`BODY_CAP_BYTES` (64 KiB). The middleware reads that body from
``receive`` BEFORE the app runs, and gives the app a ``receive`` that plays
the same messages again. A larger body gets the 422
:data:`BODY_TOO_LARGE` at once: no dependency, no row read, no
``request.body()`` and no upstream call runs. A door request is one with a
header whose NAME starts with ``x-sandbox-``, as
``acb_auth.deps._is_sandbox_request`` reads it. The cap runs only while
``SANDBOX_DOOR_ORGS`` and ``SANDBOX_DOOR_API_ORGS`` are both on, so a dark
door keeps its 401 or its 404 for any body.

It holds no token, no hash and no answer text. It reads no header value.
Fence: ``tests/unit/test_sandbox_door_identity.py``,
``tests/unit/test_sandbox_door_log_lines.py`` and
``tests/unit/test_sandbox_door_api.py`` and
``tests/unit/test_user_tool_repair.py::test_the_door_counts_its_mail_reads``.
"""
from __future__ import annotations

import json
import re
from typing import Any

from acb_auth import sandbox_capabilities, sandbox_door_faults
from acb_common import app_manifests
from acb_common.api_connections_flag import sandbox_door_api_on

#: SBX-2d: the most bytes of the body of a POST read of the door (decision 3).
BODY_CAP_BYTES = 64 * 1024
#: SBX-2d: the fixed code of a body over :data:`BODY_CAP_BYTES`.
BODY_TOO_LARGE = "sandbox_body_too_large"

_SANDBOX_PREFIX = b"x-sandbox-"


def _template_pattern(template: str) -> re.Pattern[str]:
    """The concrete paths of *template*: each ``{param}`` is one segment."""
    parts = re.split(r"(\{[^/{}]+\})", template)
    return re.compile("".join("[^/]+" if p.startswith("{") else re.escape(p) for p in parts))


#: Each POST read pair of the hand-held set, with the pattern of its paths.
_POST_READS: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple(
    (method, template, _template_pattern(template))
    for method, template in sorted(app_manifests.SANDBOX_POST_READ_PAIRS))


def _post_read_template(scope: Any) -> str | None:
    """The template of a POST read pair that this door request asks for, or
    ``None``. Only a request with an ``x-sandbox-`` header name counts."""
    method = str(scope.get("method", "")).upper()
    path = str(scope.get("path", ""))
    match = next((t for m, t, pattern in _POST_READS
                  if m == method and pattern.fullmatch(path)), None)
    if match is None:
        return None
    for name, _value in scope.get("headers") or ():
        if bytes(name).lower().startswith(_SANDBOX_PREFIX):
            return match
    return None


async def _read_capped(receive: Any) -> tuple[list[Any], bool]:
    """The ``http.request`` messages of the body, and False. Or no message
    and True, as soon as the body passes :data:`BODY_CAP_BYTES`."""
    messages: list[Any] = []
    size = 0
    while True:
        message = await receive()
        messages.append(message)
        if message.get("type") != "http.request":
            return messages, False
        size += len(message.get("body", b"") or b"")
        if size > BODY_CAP_BYTES:
            return [], True
        if not message.get("more_body", False):
            return messages, False


def _body_too_large() -> tuple[dict[str, Any], bytes]:
    body = json.dumps({"detail": BODY_TOO_LARGE}).encode("utf-8")
    start = {
        "type": "http.response.start",
        "status": 422,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
    }
    return start, body


def _too_large() -> tuple[dict[str, Any], bytes]:
    body = json.dumps({"detail": sandbox_capabilities.TOO_LARGE}).encode("utf-8")
    start = {
        "type": "http.response.start",
        "status": 422,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
    }
    return start, body


async def _count_fault(state: dict[str, Any], holder: sandbox_capabilities.DoorCall,
                       status: int) -> None:
    """Add 1 to the 5xx count of the token, once for each request, and only
    for a 5xx (§12.6 decision 20)."""
    if state["fault"] or not sandbox_door_faults.is_fault(status):
        return
    state["fault"] = True
    await sandbox_door_faults.count_fault(holder)


async def _count_answer(state: dict[str, Any], holder: sandbox_capabilities.DoorCall,
                        status: int) -> None:
    """Add 1 to the answer count of the token, once for each request, and
    only for a 403, a 404 or a 429 (SBX-12a, §12.12 decision 3).

    A call whose refusal ``count_refusal`` already took gets no answer count.
    The refusal count stops a repair already, and a second count would write
    a second mark when Redis is down. So each door call gives one count and
    at most one mark."""
    if (state["answer"] or holder.refusal_counted
            or not sandbox_door_faults.is_answer(status)):
        return
    state["answer"] = True
    await sandbox_door_faults.count_answer(holder)


async def _count_mail_read(state: dict[str, Any], holder: sandbox_capabilities.DoorCall,
                           status: int) -> None:
    """Add 1 to the mail-read count of the token, once for each request, and
    only for a 200 answer of an admitted call to a pair of
    ``sandbox_door_faults.MAIL_READ_PAIRS`` (SBX-2b-1)."""
    if (state["mail"] or not holder.admitted
            or not sandbox_door_faults.is_mail_read(holder.method, holder.template, status)):
        return
    state["mail"] = True
    await sandbox_door_faults.count_mail_read(holder)


class SandboxDoorLimits:
    """The 4 MB cap and the log line of each admitted sandbox call."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            receive = await self._capped_receive(scope, receive, send)
            if receive is None:
                return
        await self._serve(scope, receive, send)

    async def _serve(self, scope: Any, receive: Any, send: Any) -> None:
        """The 4 MB cap, the counts and the log line of one request."""
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        holder, token = sandbox_capabilities.open_door_call()
        state: dict[str, Any] = {"start": None, "chunks": [], "size": 0, "over": False,
                                 "sent": False, "status": 0, "fault": False,
                                 "answer": False, "mail": False}

        async def capped_send(message: Any) -> None:
            if not holder.admitted:
                if message.get("type") == "http.response.start":
                    await sandbox_capabilities.count_refusal(holder)
                    await _count_fault(state, holder, int(message.get("status", 0)))
                    await _count_answer(state, holder, int(message.get("status", 0)))
                await send(message)
                return
            kind = message.get("type")
            if kind == "http.response.start":
                state["start"] = message
                state["status"] = int(message.get("status", 0))
                return
            if kind != "http.response.body" or state["sent"]:
                return
            if not state["over"]:
                body = message.get("body", b"") or b""
                state["size"] += len(body)
                if state["size"] > sandbox_capabilities.ANSWER_CAP_BYTES:
                    state["over"] = True
                    state["chunks"] = []
                else:
                    state["chunks"].append(body)
            if message.get("more_body", False):
                return
            state["sent"] = True
            if state["over"]:
                start, body = _too_large()
                state["status"] = 422
                await send(start)
                await send({"type": "http.response.body", "body": body, "more_body": False})
                return
            await _count_fault(state, holder, state["status"])
            await _count_answer(state, holder, state["status"])
            await _count_mail_read(state, holder, state["status"])
            await send(state["start"])
            await send({"type": "http.response.body", "body": b"".join(state["chunks"]),
                        "more_body": False})

        try:
            await self.app(scope, receive, capped_send)
        except Exception:
            if holder.admitted:
                self._log(holder, 500, "error", 0)
            # The server answers 500 for this raise, so it counts as a 5xx.
            await _count_fault(state, holder, 500)
            raise
        else:
            if holder.admitted:
                code = sandbox_capabilities.TOO_LARGE if state["over"] else "allowed"
                size = 0 if state["over"] else state["size"]
                self._log(holder, state["status"], code, size)
        finally:
            # A refusal whose answer never started still counts (no-op when
            # the count ran, or when the call was not refused).
            await sandbox_capabilities.count_refusal(holder)
            sandbox_capabilities.close_door_call(token)

    @staticmethod
    async def _capped_receive(scope: Any, receive: Any, send: Any) -> Any:
        """SBX-2d: the ``receive`` of the app. For a door request of a POST
        read pair, the body read once under the cap and played again. Over
        the cap, it sends the 422 and gives ``None``, so the app never runs."""
        template = _post_read_template(scope)
        if template is None or not sandbox_capabilities.door_orgs() or not sandbox_door_api_on():
            return receive
        messages, over = await _read_capped(receive)
        if over:
            sandbox_capabilities.log_door_call(
                status=422, code=BODY_TOO_LARGE, method="POST", template=template)
            start, body = _body_too_large()
            await send(start)
            await send({"type": "http.response.body", "body": body, "more_body": False})
            return None

        async def replay() -> Any:
            if messages:
                return messages.pop(0)
            return await receive()

        return replay

    @staticmethod
    def _log(holder: sandbox_capabilities.DoorCall, status: int, code: str, size: int) -> None:
        sandbox_capabilities.log_door_call(
            status=status, code=code, method=holder.method, template=holder.template,
            org=holder.organization_id, run_id=holder.run_id, phase=holder.phase,
            call_n=holder.call_n, size=size, warn=code == sandbox_capabilities.TOO_LARGE,
        )
