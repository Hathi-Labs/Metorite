"""The trade of a one-time code, ``POST /foreman/enroll`` (SRV-2a, task 7469).

Spec: ``project-docs/specs/metorite_forge.md`` §23.3 B. The store and each rule
of the code are in ``acb_auth.foreman_enroll``. This module reads the request
and maps the answer. It holds no SQL.

A new server sends ``{code}`` and gets ``{setup_code}``. The route is public,
because the machine has no credential yet. The code is the credential.

**The checks, in order.** The flag (404 while ``FORGE_ENROLL_ORGS`` is empty, and
while ``AGENT_OAUTH_LIMIT_ENABLED`` is off, because then no limit works),
the request count of its source, no query string, the type
``application/json``, a body of :data:`MAX_BODY_BYTES` bytes at most, and the one
key ``code``. The count comes before the body, as on the sign-in routes.

**One refusal.** An unknown, used, late or ended code gets :data:`REFUSED`, and
so does a live code that Metorite refuses. A caller learns nothing from it. A
body of the wrong form gets ``invalid_request``, and it reads no row.

**An outage is a 503**, never a 400. The code is still good then, and the
installer tries again on a 503 and stops on a 400 (§23.3 C).

⚠️ **No log line holds a code or a token.** A line names the class of an error.
"""
from __future__ import annotations

from typing import Any

from acb_auth import agent_oauth, foreman_enroll
from acb_common import get_logger
from acb_common.db_busy import is_db_outage
from fastapi import Request
from fastapi.responses import Response
from starlette.requests import ClientDisconnect

from agent_edge import oauth_limit, oauth_turn
from agent_edge.connector_link import (
    _JSON,
    OUTAGE_RETRY_AFTER_S,
    _answer,
    _declared,
    _not_found,
    _parse,
    _read_capped,
    _Refused,
)

_log = get_logger("agent_edge.foreman_enroll_door")

PATH = "/foreman/enroll"

#: The longest body. A real one has 58 bytes.
MAX_BODY_BYTES = 1024

#: The one refusal of a code.
REFUSED = "invalid_code"
UNAVAILABLE = "temporarily_unavailable"


async def _code(request: Request) -> Any:
    """The value of ``code``, or raise 400, 408 or 413."""
    content_type = request.headers.get("content-type", "")
    if request.url.query or content_type.split(";")[0].strip().lower() != _JSON:
        raise _Refused(400, "invalid_request")
    try:
        body = _parse(await _read_capped(
            request, MAX_BODY_BYTES, _declared(request, MAX_BODY_BYTES)))
    except (ValueError, RecursionError, ClientDisconnect):
        raise _Refused(400, "invalid_request") from None
    if set(body) != {"code"}:
        raise _Refused(400, "invalid_request")
    return body["code"]


async def enroll(request: Request) -> Response:
    """``POST /foreman/enroll``."""
    if not agent_oauth.forge_enroll_any():
        return _not_found()
    limited = await oauth_limit.refusal(request, oauth_limit.ENROLL)
    if limited is not None:
        return limited
    try:
        code = await _code(request)
        async with oauth_turn.turn(request):
            made = await foreman_enroll.trade(code)
    except _Refused as refused:
        return _answer({"error": refused.error}, refused.status)
    except oauth_turn.Busy:
        return oauth_turn.busy()
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.foreman_enroll_failed", error=type(exc).__name__,
                     outage=is_db_outage(exc))
        return _answer({"error": UNAVAILABLE}, 503, OUTAGE_RETRY_AFTER_S)
    if made is None:
        return _answer({"error": REFUSED}, 400)
    return _answer({"setup_code": made.setup_code})


__all__ = ["MAX_BODY_BYTES", "PATH", "REFUSED", "enroll"]
