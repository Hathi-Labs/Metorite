"""The two public routes of the pairing of a local connector (WS-LNK LNK-2).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.4 and §3.8.14.

* ``POST /connectors/pair/start`` takes ``domain``, ``machine``, ``version``
  and ``kind``. It answers exactly ``device_code``, ``user_code``,
  ``expires_in`` and ``interval``, in one shape for every domain, and it reads
  no organization row (rule h).
* ``POST /connectors/pair/poll`` takes ``device_code``. It answers 200 with
  ``credential``, ``connector_id`` and ``company_name`` once, after an admin
  approved the code. Otherwise it answers 400 with ``error`` set to
  ``authorization_pending``, ``slow_down`` or ``expired_token``.

The program on the customer's machine stops at any other status of a poll
(``tally_bridge/transport/link/api.py``). So a poll gets a 503 only for a real
outage of the database, and never a 429.

**The checks, in order.** The flag (404 while ``LINK_CONNECTOR_ORGS`` is
empty), for a poll the request count of EA-7b (400 ``slow_down``, while
``AGENT_DOOR_LIMIT_ENABLED`` is on), no query string (400), the type
``application/json`` (400), a body of at most :data:`MAX_BODY_BYTES` bytes, read
with a cap (413), and a JSON object (400). With the same setting on, a good
start then takes the request count of EA-7d (429 ``rate_limited``), right before its first act in the
database. Every answer carries ``Cache-Control: no-store``.

**The source address** is ``request.client.host`` only. No module of the edge
reads ``X-Real-IP``, because a client could set it.

**The rules live in ``acb_auth.connector_pairing``.** This module reads the
request and maps each answer. It holds no SQL and no code rule. The request
counts live in ``agent_edge.door_count``.
No log line holds a code or a credential.
"""
from __future__ import annotations

import json
from typing import Any

from acb_auth import connector_pairing as pairing
from acb_common import get_logger
from acb_common.db_busy import is_db_outage
from fastapi import Request
from fastapi.responses import JSONResponse

from agent_edge import door_count

_log = get_logger("agent_edge.connector_pairing")

START_PATH = "/connectors/pair/start"
POLL_PATH = "/connectors/pair/poll"

#: The cap of one body. A real start is about 120 bytes.
MAX_BODY_BYTES = 4096

#: RFC 8628 §3.2 and §3.5 answers must not be cached.
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

#: The ``Retry-After`` of an outage, and of a start over its limit.
OUTAGE_RETRY_AFTER_S = 2
START_RETRY_AFTER_S = 600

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


async def _read_capped(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > MAX_BODY_BYTES:
                raise _Refused(413, "invalid_request")
        except ValueError:
            raise _Refused(400, "invalid_request") from None
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise _Refused(413, "invalid_request")
    return bytes(body)


async def _read_body(request: Request) -> dict[str, Any]:
    """The JSON object of the body, or raise :class:`_Refused`."""
    if request.url.query:
        raise _Refused(400, "invalid_request")
    content_type = request.headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() != _JSON:
        raise _Refused(400, "invalid_request")
    raw = await _read_capped(request)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise _Refused(400, "invalid_request") from None
    if not isinstance(value, dict):
        raise _Refused(400, "invalid_request")
    return value


async def start(request: Request) -> JSONResponse:
    """``POST /connectors/pair/start``."""
    if not pairing.link_connector_any():
        return _not_found()
    try:
        body = await _read_body(request)
    except _Refused as refused:
        return _answer({"error": refused.error}, refused.status)
    fields = pairing.check_start(body)
    if fields is None:
        return _answer({"error": "invalid_request"}, 400)
    wait = await door_count.start_wait(request)
    if wait:
        return _answer({"error": "rate_limited"}, 429, wait)
    client = request.client.host if request.client else None
    try:
        started = await pairing.start(fields, client)
    except pairing.PairingUnavailable:
        _log.error("connector_pair.start_no_key")
        return _answer({"error": "temporarily_unavailable"}, 503, OUTAGE_RETRY_AFTER_S)
    except pairing.StartCeiling as ceiling:
        # The same 429 as the limit of one source, with the time the ceiling frees.
        return _answer({"error": "rate_limited"}, 429, ceiling.retry_after)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("connector_pair.start_failed", error=type(exc).__name__,
                     outage=is_db_outage(exc))
        return _answer({"error": "temporarily_unavailable"}, 503, OUTAGE_RETRY_AFTER_S)
    if started is None:
        return _answer({"error": "rate_limited"}, 429, START_RETRY_AFTER_S)
    return _answer({
        "device_code": started.device_code,
        "user_code": started.user_code,
        "expires_in": started.expires_in,
        "interval": started.interval,
    })


async def poll(request: Request) -> JSONResponse:
    """``POST /connectors/pair/poll``."""
    if not pairing.link_connector_any():
        return _not_found()
    if await door_count.poll_refused(request):
        # EA-7b. Never a 429: the program stops at it, and it waits at this.
        return _answer({"error": pairing.SLOW_DOWN}, 400)
    try:
        body = await _read_body(request)
    except _Refused as refused:
        return _answer({"error": refused.error}, refused.status)
    try:
        answer = await pairing.poll(body.get("device_code"))
    except Exception as exc:  # the class only: a message can echo a value
        if is_db_outage(exc):
            _log.warning("connector_pair.poll_outage", error=type(exc).__name__)
            return _answer({"error": "temporarily_unavailable"}, 503, OUTAGE_RETRY_AFTER_S)
        # Not an outage. The program stops at any status but 200 and 400, so
        # the answer is "pending". The program polls again, and its own 10
        # minutes end the pairing if the fault stays.
        _log.error("connector_pair.poll_failed", error=type(exc).__name__)
        return _answer({"error": pairing.PENDING}, 400)
    if isinstance(answer, pairing.Paired):
        door_count.remember_link(answer.credential)
        return _answer({
            "credential": answer.credential,
            "connector_id": answer.connector_id,
            "company_name": answer.company_name,
        })
    return _answer({"error": answer}, 400)


__all__ = ["MAX_BODY_BYTES", "NO_STORE", "POLL_PATH", "START_PATH", "poll", "start"]
