"""The three link routes of a local connector: the door (WS-LNK LNK-3a).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.5 (decisions D1 to
D12 of the LNK-3 audit), §3.8.6, §3.8.7 rules b and i, and §3.8.14.

* ``POST /connectors/link/poll`` takes ``tally``, ``version`` and
  ``copy_at``. The door writes the health key, then holds the poll up to
  25 s. It answers ``{"requests": [...]}``: at most 32 items, each with
  ``id``, ``method``, ``headers``, ``body`` and ``deadline_s``.
* ``POST /connectors/link/reply`` takes ``id``, ``status``, ``headers`` and
  ``body``. It answers 200, or 404 when the request is not a live request of
  the connection of the credential (a late reply, another connection,
  another org). A body over 1 MiB gets 413. The door checks the credential
  BEFORE it reads the body. A large reply takes a slot first (503 when none
  is free), and each read ends in 20 s (408).
* ``POST /connectors/link/revoke`` ends the credential of the caller. It
  answers 200, also for an unknown credential (RFC 7009). Then it deletes
  the health key of the connection, so a run stops listing the row at once
  (LNK-4b part a). A Redis fault on that delete only logs, and the answer
  stays 200. An unknown credential makes no Redis call.

**The answers that keep the credential.** Only a credential that
``lookup_link_credential`` refuses gets 401 ``{"error": "revoked"}``, and the
program then deletes its credential (§3.8.14). A missing or badly shaped
bearer gets 401 ``invalid_token``. An org off ``LINK_CONNECTOR_ORGS`` gets
403, and an outage gets 503 (edge rule 12). While the flag names no org,
each route answers 404, as the pairing routes do.

**The request count (EA-7d).** While ``AGENT_DOOR_LIMIT_ENABLED`` is on,
:func:`_first` counts a request by its source address before its first lookup
(``agent_edge.door_count``). A live credential takes no room. Past the limit, a
poll and a reply get 429 ``rate_limited``, which keeps the credential, and a
revoke gets 403 ``too_many_requests``, because an installed program reads
a 429 there as a success.

**The tenant comes from the credential row (R5).** The org and the
connection of every act are the ones of the row that the lookup found. No
route reads an org, a member or a connection from the request.

**The order of a poll.** The flag, no query string, the bearer, the type
``application/json``, the capped body, the lookup, the flag of the org, the
fields, the health key and the idle clock. Then the hold: one ``xrange`` in
each step of 250 ms. When it finds an entry, the door looks the credential
up again before it takes the entry. At the end of an empty hold it looks the
credential up again too (§3.8.6). So a poll that waits during a Disconnect
gets 401 and no request. A claim that a Redis fault stopped with no item
ends the hold with 503, so an outage costs no lookup in each step.

**The order of a reply.** The flag, no query string, the bearer, the type,
the declared length, the lookup and the flag of the org. Only then the slot
of a large reply and the read. So a caller with no live credential costs one
indexed lookup and no buffer.

**The answer cannot fail to render.** Each answer is JSON with
``ensure_ascii``, so a lone surrogate in a body becomes an escape and never
an error after the claim took the items.

**The rules live in ``acb_auth``.** ``acb_auth.connector_link`` holds the
keys, the frame, the caps, the timers and every Redis act. This module reads
the request and maps each answer, so it names no Redis client (edge rule
17). No log line holds a credential, a body or a header value.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Iterator
from typing import Any

from acb_auth import connector_link as link
from acb_auth import connector_pairing as pairing
from acb_common import get_logger
from acb_common.db_busy import is_db_outage
from fastapi import Request
from fastapi.responses import Response

from agent_edge import door_count

_log = get_logger("agent_edge.connector_link")

POLL_PATH = "/connectors/link/poll"
REPLY_PATH = "/connectors/link/reply"
REVOKE_PATH = "/connectors/link/revoke"

#: A poll or a reply must not be cached.
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

#: The ``Retry-After`` of an outage.
OUTAGE_RETRY_AFTER_S = 2

#: The one body of a refused credential. Nothing else gets it (§3.8.14).
REVOKED = {"error": "revoked"}

_JSON = "application/json"


class _Refused(Exception):
    def __init__(self, status: int, error: str,
                 retry_after: int | None = None) -> None:
        super().__init__(error)
        self.status = status
        self.error = error
        #: The ``Retry-After`` of a request count (``foreman_door``, EA-7c).
        self.retry_after = retry_after


def _answer(body: dict[str, Any], status: int = 200,
            retry_after: int | None = None) -> Response:
    """The JSON answer. ``ensure_ascii`` escapes each character outside ASCII,
    a lone surrogate too, so the render never raises. ``JSONResponse`` renders
    with ``ensure_ascii=False`` and then fails the UTF-8 encode, after the
    claim took the items (repair round 1)."""
    headers = dict(NO_STORE)
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    content = json.dumps(body, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return Response(content=content.encode("ascii"), status_code=status,
                    media_type=_JSON, headers=headers)


def _not_found() -> Response:
    return _answer({"detail": "Not Found"}, 404)


def _outage() -> Response:
    return _answer({"error": "temporarily_unavailable"}, 503, OUTAGE_RETRY_AFTER_S)


#: The count of the large replies that the edge reads now, and the count of
#: each connection. The idiom of ``mcp._large_slot`` (CIV-14b). The edge runs
#: one event loop, and no ``await`` sits between a check and its change, so a
#: plain count needs no lock.
_LARGE_REPLIES = [0]
_LARGE_BY_CONNECTION: dict[str, int] = {}


@contextlib.contextmanager
def _large_slot(connection_id: str) -> Iterator[None]:
    """One slot of a large reply for *connection_id*, or raise 503. The slot
    goes back when the block ends, on every path."""
    if (_LARGE_REPLIES[0] >= link.LARGE_REPLIES_AT_ONCE
            or _LARGE_BY_CONNECTION.get(connection_id, 0) >= link.LARGE_REPLIES_PER_CONNECTION):
        raise _Refused(503, "busy")
    _LARGE_REPLIES[0] += 1
    _LARGE_BY_CONNECTION[connection_id] = _LARGE_BY_CONNECTION.get(connection_id, 0) + 1
    try:
        yield
    finally:
        _LARGE_REPLIES[0] -= 1
        left = _LARGE_BY_CONNECTION.get(connection_id, 1) - 1
        if left > 0:
            _LARGE_BY_CONNECTION[connection_id] = left
        else:
            _LARGE_BY_CONNECTION.pop(connection_id, None)


def _bearer(request: Request) -> str:
    """The link credential of the ``Authorization`` header, or raise 401
    ``invalid_token``. It never reads a query or a form field."""
    values = request.headers.getlist("authorization")
    if len(values) != 1:
        raise _Refused(401, "invalid_token")
    scheme, _, raw = values[0].partition(" ")
    raw = raw.strip()
    if scheme.lower() != "bearer" or not pairing.well_formed_credential(raw):
        raise _Refused(401, "invalid_token")
    return raw


def _declared(request: Request, cap: int) -> int | None:
    """The declared ``Content-Length``, or ``None``. Over *cap* is 413, and a
    bad value is 400. It reads the headers only."""
    declared = request.headers.get("content-length")
    if declared is None:
        return None
    try:
        length = int(declared)
    except ValueError:
        raise _Refused(400, "invalid_request") from None
    if length < 0:
        raise _Refused(400, "invalid_request")
    if length > cap:
        raise _Refused(413, "too_large")
    return length


async def _read_capped(request: Request, cap: int, declared: int | None) -> bytes:
    """The body, of *cap* bytes at most and of its declared length at most,
    within :data:`link.BODY_READ_TIMEOUT_S`, or raise 413 or 408."""
    limit = cap if declared is None else min(cap, declared)
    body = bytearray()
    try:
        async with asyncio.timeout(link.BODY_READ_TIMEOUT_S):
            async for chunk in request.stream():
                body += chunk
                if len(body) > limit:
                    raise _Refused(413, "too_large")
    except TimeoutError:
        raise _Refused(408, "too_slow") from None
    return bytes(body)


def _parse(raw: bytes) -> dict[str, Any]:
    """The JSON object of *raw*, or raise 400."""
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        # RecursionError: a body of deeply nested arrays passes the size cap
        # and overflows the parser. It is the same 400, never a 500, as in
        # ``mcp._serve_body`` (repair round 1).
        raise _Refused(400, "invalid_request") from None
    if not isinstance(value, dict):
        raise _Refused(400, "invalid_request")
    return value


async def _credential(raw: str) -> pairing.LinkCredential:
    """The live credential of *raw*, or raise 401 ``revoked``, 403 or 503.

    A failed lookup is 503 and never 401, so the program keeps a good
    credential through an outage (edge rule 12). An org off the flag is 403
    and never 401 (D11).
    """
    try:
        cred = await pairing.lookup_link_credential(raw)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("connector_link.lookup_failed", error=type(exc).__name__,
                     outage=is_db_outage(exc))
        raise _Refused(503, "temporarily_unavailable") from None
    if cred is None:
        door_count.forget_link(raw)
        raise _Refused(401, "revoked")
    if not pairing.link_connector_allowed(cred.organization_id):
        raise _Refused(403, "not_allowed")
    return cred


async def _first(request: Request, raw: str) -> pairing.LinkCredential:
    """The first lookup of a request, with the request count before it (EA-7d).
    Each later lookup of a held poll uses :func:`_credential`."""
    entry = await door_count.enter_link(request, raw)
    if entry.wait:
        raise _Refused(429, "rate_limited", entry.wait)
    try:
        cred = await _credential(raw)
    except _Refused as refused:
        if refused.status == 403:
            entry.passed()  # a live credential of an organization off the flag
        else:
            entry.failed(status=refused.status, outage=refused.status == 503)
        raise
    entry.passed()
    return cred


def _refusal(refused: _Refused) -> Response:
    if refused.status == 503 and refused.error == "busy":
        return _answer({"error": "temporarily_unavailable"}, 503,
                       link.LARGE_REPLY_RETRY_AFTER_S)
    if refused.status == 503:
        return _outage()
    if refused.status == 401 and refused.error == "revoked":
        return _answer(dict(REVOKED), 401)
    return _answer({"error": refused.error}, refused.status, refused.retry_after)


def _start(request: Request, cap: int | None) -> tuple[str, int | None]:
    """The checks of a route that read the headers only: no query, the
    bearer, and for a body the type and the declared length."""
    if request.url.query:
        raise _Refused(400, "invalid_request")
    raw = _bearer(request)
    if cap is None:
        return raw, None
    content_type = request.headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() != _JSON:
        raise _Refused(400, "invalid_request")
    return raw, _declared(request, cap)


async def _touch(cred: pairing.LinkCredential) -> None:
    """The idle clock (D10): ``last_used_at``, at most once an hour. A
    failure only logs, because the poll itself is good."""
    try:
        if await link.first_use_this_hour(cred.organization_id, cred.credential_id):
            await pairing.touch_link_credential(cred.credential_id, every_s=link.USED_EVERY_S)
    except Exception as exc:
        _log.warning("connector_link.touch_failed", connection=cred.connection_id,
                     error=type(exc).__name__)


async def _same(raw: str, cred: pairing.LinkCredential) -> None:
    """Look the credential up again before an answer of a held poll
    (§3.8.6). It raises the refusal of :func:`_credential`, and 401
    ``revoked`` when the credential now names another connection."""
    again = await _credential(raw)
    if (again.credential_id != cred.credential_id
            or again.connection_id != cred.connection_id
            or again.organization_id != cred.organization_id):
        raise _Refused(401, "revoked")


async def _hold(request: Request, raw: str, cred: pairing.LinkCredential) -> Response:
    """Hold the poll up to :data:`link.HOLD_S` and answer the waiting items."""
    org, conn = cred.organization_id, cred.connection_id
    loop = asyncio.get_running_loop()
    end = loop.time() + link.HOLD_S
    read_failed = False
    while True:
        try:
            entries = await link.look(org, conn)
        except Exception as exc:  # a read fault is an empty step, not a refusal
            if not read_failed:  # one line for each hold, not for each step
                _log.warning("connector_link.read_failed", connection=conn,
                             error=type(exc).__name__)
            read_failed = True
            entries = []
        if entries:
            await _same(raw, cred)
            claimed = await link.claim(org, conn, entries, now=time.time())
            if claimed.items:
                now = time.time()
                return _answer({"requests": [link.handout(item, now)
                                             for item in claimed.items]})
            if claimed.failed:
                # The read works and the take does not. Each next step would
                # look the credential up again for nothing, so end the hold.
                raise _Refused(503, "temporarily_unavailable")
        left = end - loop.time()
        if left <= 0:
            break
        if await request.is_disconnected():
            # The program went away. Take nothing, so the next poll gets it.
            return _answer({"requests": []})
        await asyncio.sleep(min(link.READ_STEP_S, left))
    await _same(raw, cred)
    return _answer({"requests": []})


async def poll(request: Request) -> Response:
    """``POST /connectors/link/poll``."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        raw, declared = _start(request, link.POLL_BODY_BYTES)
        body = _parse(await _read_capped(request, link.POLL_BODY_BYTES, declared))
        cred = await _first(request, raw)
        fields = link.check_poll(body)
        if fields is None:
            raise _Refused(400, "invalid_request")
        try:
            before = await link.note_health(cred.organization_id, cred.connection_id, fields)
        except Exception as exc:
            _log.warning("connector_link.health_failed", connection=cred.connection_id,
                         error=type(exc).__name__)
            raise _Refused(503, "temporarily_unavailable") from None
        if before != fields.tally:
            _log.info("connector_link.state", connection=cred.connection_id,
                      tally=fields.tally, before=before or "none")
        await _touch(cred)
        return await _hold(request, raw, cred)
    except _Refused as refused:
        return _refusal(refused)


async def reply(request: Request) -> Response:
    """``POST /connectors/link/reply``. The credential check comes before the
    read of the body (repair round 1)."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        raw, declared = _start(request, link.REPLY_ENVELOPE_BYTES)
        cred = await _first(request, raw)
        large = declared is None or declared > link.LARGE_REPLY_BYTES
        with _large_slot(cred.connection_id) if large else contextlib.nullcontext():
            body = _parse(await _read_capped(request, link.REPLY_ENVELOPE_BYTES, declared))
        try:
            checked = link.check_reply(body)
        except link.BodyTooLarge:
            raise _Refused(413, "too_large") from None
        except link.BodyNotText:
            raise _Refused(400, "invalid_request") from None
        if checked is None:
            raise _Refused(400, "invalid_request")
        request_id, answer = checked
        try:
            written = await link.answer(cred.organization_id, cred.connection_id,
                                        request_id, answer)
        except Exception as exc:
            _log.warning("connector_link.reply_failed", connection=cred.connection_id,
                         error=type(exc).__name__)
            raise _Refused(503, "temporarily_unavailable") from None
        if not written:
            raise _Refused(404, "not_found")
        return _answer({})
    except _Refused as refused:
        return _refusal(refused)


async def _drop_health(ended: pairing.RevokedLink) -> None:
    """Delete the health key of the connection of a revoked credential
    (LNK-4b part a), so a run stops listing the row at once. The org and the
    connection come from the credential row (R5). A fault only logs the
    class, because Postgres ended the credential already."""
    try:
        await link.drop_health(ended.organization_id, ended.connection_id)
    except Exception as exc:
        _log.warning("connector_link.health_drop_failed", connection=ended.connection_id,
                     error=type(exc).__name__)


async def revoke(request: Request) -> Response:
    """``POST /connectors/link/revoke``. RFC 7009: 200 for an unknown
    credential too. It reads no body."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        raw, _ = _start(request, None)
        entry = await door_count.enter_link(request, raw)
        if entry.wait:
            # ⚠️ Not a 429: see "The request count" in the module docstring.
            raise _Refused(403, "too_many_requests", entry.wait)
        try:
            ended = await pairing.revoke_link(raw, reason=pairing.REVOKE_PROGRAM)
        except Exception as exc:
            _log.warning("connector_link.revoke_failed", error=type(exc).__name__,
                         outage=is_db_outage(exc))
            entry.failed(status=503, outage=True)
            raise _Refused(503, "temporarily_unavailable") from None
        if ended is not None:
            entry.passed()
            await _drop_health(ended)
        door_count.forget_link(raw)
        return _answer({})
    except _Refused as refused:
        return _refusal(refused)


__all__ = ["NO_STORE", "POLL_PATH", "REPLY_PATH", "REVOKED", "REVOKE_PATH",
           "poll", "reply", "revoke"]
