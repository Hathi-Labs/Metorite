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
  another org). A body over 1 MiB gets 413.
* ``POST /connectors/link/revoke`` ends the credential of the caller. It
  answers 200, also for an unknown credential (RFC 7009).

**The answers that keep the credential.** Only a credential that
``lookup_link_credential`` refuses gets 401 ``{"error": "revoked"}``, and the
program then deletes its credential (§3.8.14). A missing or badly shaped
bearer gets 401 ``invalid_token``. An org off ``LINK_CONNECTOR_ORGS`` gets
403, and an outage gets 503 (edge rule 12). While the flag names no org,
each route answers 404, as the pairing routes do.

**The tenant comes from the credential row (R5).** The org and the
connection of every act are the ones of the row that the lookup found. No
route reads an org, a member or a connection from the request.

**The order of a poll.** The flag, no query string, the bearer, the type
``application/json``, the capped body, the lookup, the flag of the org, the
fields, the health key and the idle clock. Then the hold: one ``xrange`` in
each step of 250 ms. When it finds an entry, the door looks the credential
up again before it takes the entry. At the end of an empty hold it looks the
credential up again too (§3.8.6). So a poll that waits during a Disconnect
gets 401 and no request.

**The rules live in ``acb_auth``.** ``acb_auth.connector_link`` holds the
keys, the frame, the caps, the timers and every Redis act. This module reads
the request and maps each answer, so it names no Redis client (edge rule
17). No log line holds a credential, a body or a header value.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from acb_auth import connector_link as link
from acb_auth import connector_pairing as pairing
from acb_common import get_logger
from acb_common.db_busy import is_db_outage
from fastapi import Request
from fastapi.responses import JSONResponse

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
    def __init__(self, status: int, error: str) -> None:
        super().__init__(error)
        self.status = status
        self.error = error


def _answer(body: dict[str, Any], status: int = 200,
            retry_after: int | None = None) -> JSONResponse:
    headers = dict(NO_STORE)
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(body, status_code=status, headers=headers)


def _not_found() -> JSONResponse:
    return _answer({"detail": "Not Found"}, 404)


def _outage() -> JSONResponse:
    return _answer({"error": "temporarily_unavailable"}, 503, OUTAGE_RETRY_AFTER_S)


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


async def _read_capped(request: Request, cap: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > cap:
                raise _Refused(413, "too_large")
        except ValueError:
            raise _Refused(400, "invalid_request") from None
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > cap:
            raise _Refused(413, "too_large")
    return bytes(body)


async def _read_body(request: Request, cap: int) -> dict[str, Any]:
    """The JSON object of the body, or raise :class:`_Refused`."""
    content_type = request.headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() != _JSON:
        raise _Refused(400, "invalid_request")
    raw = await _read_capped(request, cap)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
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
        raise _Refused(401, "revoked")
    if not pairing.link_connector_allowed(cred.organization_id):
        raise _Refused(403, "not_allowed")
    return cred


def _refusal(refused: _Refused) -> JSONResponse:
    if refused.status == 503:
        return _outage()
    if refused.status == 401 and refused.error == "revoked":
        return _answer(dict(REVOKED), 401)
    return _answer({"error": refused.error}, refused.status)


async def _start(request: Request, cap: int | None) -> tuple[str, dict[str, Any]]:
    """The common checks of a route: no query, the bearer and the body."""
    if request.url.query:
        raise _Refused(400, "invalid_request")
    raw = _bearer(request)
    body = await _read_body(request, cap) if cap is not None else {}
    return raw, body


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


async def _hold(request: Request, raw: str, cred: pairing.LinkCredential) -> JSONResponse:
    """Hold the poll up to :data:`link.HOLD_S` and answer the waiting items."""
    org, conn = cred.organization_id, cred.connection_id
    loop = asyncio.get_running_loop()
    end = loop.time() + link.HOLD_S
    while True:
        try:
            entries = await link.look(org, conn)
        except Exception as exc:  # a read fault is an empty step, not a refusal
            _log.warning("connector_link.read_failed", connection=conn,
                         error=type(exc).__name__)
            entries = []
        if entries:
            await _same(raw, cred)
            items = await link.claim(org, conn, entries, now=time.time())
            if items:
                now = time.time()
                return _answer({"requests": [link.handout(item, now) for item in items]})
        left = end - loop.time()
        if left <= 0:
            break
        if await request.is_disconnected():
            # The program went away. Take nothing, so the next poll gets it.
            return _answer({"requests": []})
        await asyncio.sleep(min(link.READ_STEP_S, left))
    await _same(raw, cred)
    return _answer({"requests": []})


async def poll(request: Request) -> JSONResponse:
    """``POST /connectors/link/poll``."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        raw, body = await _start(request, link.POLL_BODY_BYTES)
        cred = await _credential(raw)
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


async def reply(request: Request) -> JSONResponse:
    """``POST /connectors/link/reply``."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        raw, body = await _start(request, link.REPLY_ENVELOPE_BYTES)
        cred = await _credential(raw)
        try:
            checked = link.check_reply(body)
        except link.BodyTooLarge:
            raise _Refused(413, "too_large") from None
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


async def revoke(request: Request) -> JSONResponse:
    """``POST /connectors/link/revoke``. RFC 7009: 200 for an unknown
    credential too. It reads no body."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        raw, _ = await _start(request, None)
        try:
            await pairing.revoke_link_credential(raw, reason=pairing.REVOKE_PROGRAM)
        except Exception as exc:
            _log.warning("connector_link.revoke_failed", error=type(exc).__name__,
                         outage=is_db_outage(exc))
            raise _Refused(503, "temporarily_unavailable") from None
        return _answer({})
    except _Refused as refused:
        return _refusal(refused)


__all__ = ["NO_STORE", "POLL_PATH", "REPLY_PATH", "REVOKED", "REVOKE_PATH",
           "poll", "reply", "revoke"]
