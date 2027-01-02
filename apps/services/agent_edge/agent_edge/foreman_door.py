"""The door of the Foreman, ``POST /foreman/sync`` (FORGE-4b, task 5957).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2, §4.10 and §14.2 FORGE-4,
criteria C1 to C11. The gateway half is ``gateway/routes/foreman_sync.py``.

The Foreman of a machine sends its report, and its orders come back. This
module checks the token, reads the body and signs one call to the gateway. It
decides nothing about a job, and FORGE-28 moves it to its own service.

**The order of the checks.** The token, the dark flag
``AGENT_BOX_HEALTH_ORGS``, the scope ``box:runner``, the headers, the signing
key, then the body. So a caller with no good token never makes the door read.

⚠️ **401 ``revoked`` stops every job of a machine (C3).** A Foreman ends its
jobs after two of them, one minute apart. So only :func:`_person_revoked`
gives it, and each doubt gives 401 ``invalid_token`` or 503. A 401 of the
gateway is never ``revoked``, because it also means a bad key, a clock or a
suspended person.

**No second try.** The gateway can take an order and then answer too late. The
order then waits for the end of its lease. A second call would get no order.

**The limits (edge rule 8).** The write cap of the connection is the limit of
a live token, and its 429 goes to the Foreman with its ``Retry-After``. Before
the token lookup, :func:`_caller` also counts the request by its source
address (EA-7c, ``agent_edge.door_count``), while ``AGENT_DOOR_LIMIT_ENABLED``
is on. Past it, the answer is the same 429 ``rate_limited``. Never another
status: a Foreman rolls an update back at a 400, and it reads each 401 as a
fact on its token.

**The log.** Ids and error classes only. A body holds the folder labels and
the machine number of a person, so no line holds a value or a key of it.

The frame helpers are those of :mod:`agent_edge.connector_link`. ⚠️ Not its
``_credential``: that one says ``revoked`` for EVERY refused credential.
"""
from __future__ import annotations

import json
import re
from typing import Any

from acb_auth import agent_oauth, agent_signing, agent_tokens
from acb_common import get_logger
from acb_common.db_busy import is_db_outage
from fastapi import Request
from fastapi.responses import Response
from starlette.requests import ClientDisconnect

from agent_edge import bearer, door_count, foreman_update, tools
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
from agent_edge.gateway_client import Answer, GatewayUnreachable
from agent_edge.gateway_client import write as gateway_write

_log = get_logger("agent_edge.foreman_door")

PATH = agent_oauth.FOREMAN_SYNC_ROUTE

#: The longest body. The gateway reads 64 jobs, 32 folders and 8 CLIs at most.
BODY_BYTES = 128 * 1024

INVALID_TOKEN = "invalid_token"
REVOKED = "revoked"
UNAVAILABLE = "temporarily_unavailable"
RATE_LIMITED = "rate_limited"
#: The ``reason`` of :func:`bearer.authenticate` for a token that the store
#: does not find live. It is the ONLY refusal that may become ``revoked``.
NOT_LIVE = "not_live"


async def _person_revoked(raw: str | None) -> bool | None:
    """True only when a person revoked the box connection of *raw* (C3).

    An outage of the database raises 503. Any other error is ``None``, no
    answer, so an error never stops a job. An organization that the edge does not serve, or
    a token of another audience, gets no ``revoked``. ⚠️ The box-token flag
    does not count: after a leak an admin turns it off and then revokes all
    box tokens, and that press must stop the machines.
    """
    if raw is None or not raw.startswith(agent_tokens.BOX_TOKEN_PREFIX):
        return False
    try:
        found = await agent_tokens.box_revoked_by_person(raw)
    except Exception as exc:  # the class only: a message can echo a value
        outage = is_db_outage(exc)
        _log.warning("agent_edge.foreman_revoked_check_failed",
                     error=type(exc).__name__, outage=outage)
        if outage:
            raise _Refused(503, UNAVAILABLE) from None
        return None
    if (found is None
            or found.resource != agent_oauth.resource()
            or not agent_oauth.org_allowed(found.organization_id)
            or not agent_oauth.box_health_allowed(found.organization_id)):
        return False
    _log.info("agent_edge.foreman_revoked", connection_id=found.connection_id)
    return True


async def _caller(request: Request) -> bearer.Caller:
    """The live caller, or raise 401, 429 or 503 (C2, C3, C4). Headers only.

    THE one token check of the three routes of a machine. EA-7c: the request
    count comes right before the lookup, and a request with no lookup takes no
    count."""
    sent = request.headers.getlist("authorization")
    if len(sent) != 1:
        raise _Refused(401, INVALID_TOKEN)
    entry = door_count.Entry()
    try:
        entry = await door_count.enter_machine(request, bearer.checked_token(sent[0]))
        if entry.wait:
            raise _Refused(429, RATE_LIMITED, entry.wait)
        # The client address that uvicorn read from the proxy, as `mcp.py`
        # passes it. Only the stamp of a box reads it.
        caller = await bearer.authenticate(
            sent[0], request.client.host if request.client else None)
    except bearer.BearerRefused as exc:
        refused = exc
    else:
        entry.passed()
        return caller
    outage = refused.outage
    if refused.reason == NOT_LIVE:
        try:
            revoked = await _person_revoked(bearer.token_of(sent[0]))
        except _Refused:  # an outage of the second lookup
            entry.failed(status=503, outage=True)
            raise
        if revoked:
            entry.revoked()
            raise _Refused(401, REVOKED)
        outage = revoked is None
    entry.failed(status=refused.status, outage=outage)
    if refused.status == 503:
        raise _Refused(503, UNAVAILABLE)
    raise _Refused(401, INVALID_TOKEN)


async def _body(request: Request, cap: int = BODY_BYTES) -> dict[str, Any]:
    """The JSON object of the request, or raise 400, 408 or 413 (C6). *cap*
    is the longest body in bytes. ``foreman_log_door`` has its own."""
    try:
        body = _parse(await _read_capped(
            request, cap, _declared(request, cap)))
        # The signed call sends these bytes. A lone surrogate, a NaN or a
        # deep value fails HERE as a 400. In the call it would read as an
        # outage, and the Foreman would send the same body for ever.
        json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError, ClientDisconnect):
        raise _Refused(400, "invalid_request") from None
    return body


#: An order id as the gateway writes it: a UUID in lower case.
_ORDER_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _update(value: Any) -> list[dict[str, str]] | None:
    """CLI-3b (§20.6). The one update order of the answer, or ``None`` for no
    order and for a bad one. A bad one never stops the answer: the ``start``
    orders in it left the gateway, and a 503 would lose them. The log line
    holds no value."""
    if value is None or value == []:
        return None
    order = value[0] if isinstance(value, list) and len(value) == 1 else None
    if (isinstance(order, dict)
            and set(order) == set(agent_oauth.UPDATE_ORDER_KEYS)
            and isinstance(order["order_id"], str)
            and _ORDER_ID.fullmatch(order["order_id"])
            and order["agent"] in agent_oauth.UPDATE_CLI_KEYS):
        return [{key: order[key] for key in agent_oauth.UPDATE_ORDER_KEYS}]
    _log.warning("agent_edge.foreman_update_shape")
    return None


def _orders(body: Any) -> dict[str, Any] | None:
    """The three keys of a good answer, or ``None`` for another shape (C8).
    CLI-3b adds the key ``update`` only when the answer holds a good one."""
    if not isinstance(body, dict):
        return None
    start, stop, wait_s = body.get("start"), body.get("stop"), body.get("wait_s")
    if not (isinstance(start, list) and isinstance(stop, list)
            and all(isinstance(order, dict) for order in (*start, *stop))):
        return None
    if isinstance(wait_s, bool) or not isinstance(wait_s, int) or wait_s < 0:
        return None
    out = {"start": start, "stop": stop, "wait_s": wait_s}
    update = _update(body.get("update"))
    return out if update is None else {**out, "update": update}


def _mapped(answer: Answer) -> Response:
    """The answer of the door for an answer of the gateway (C8). No text of
    the gateway goes out (edge rule 13)."""
    if answer.status == 200:
        orders = _orders(answer.body)
        if orders is not None:
            # APP-4b (§22.5 U9): a hint of the edge, never a key of the gateway.
            return _answer({**orders, **foreman_update.latest()})
        _log.warning("agent_edge.foreman_answer_shape")
    return _refusal(answer)


def _refusal(answer: Answer) -> Response:
    """The answer of the door for each other answer of the gateway, a 200 of
    a bad shape too. ``foreman_log_door`` uses it."""
    status, body = answer.status, answer.body
    if status == 401:
        # ⚠️ Never `revoked`. See the module docstring.
        return _answer({"error": INVALID_TOKEN}, 401)
    elif status == 403:
        code = body.get("detail") if isinstance(body, dict) else None
        only = agent_oauth.BOX_ONLY_CODE
        return _answer({"error": only if code == only else "not_allowed"}, 403)
    elif status == 404:
        return _not_found()
    elif status in (400, 422):
        # Never a 503: a Foreman would send the same bad body for ever.
        return _answer({"error": "invalid_request"}, status)
    elif status == 429:
        return _answer({"error": RATE_LIMITED}, 429, answer.retry_after)
    return _answer({"error": UNAVAILABLE}, 503,
                   answer.retry_after or OUTAGE_RETRY_AFTER_S)


async def _serve(request: Request) -> Response:
    caller = await _caller(request)
    if not agent_oauth.box_health_allowed(caller.lookup.organization_id):
        return _not_found()
    if not tools.is_box_runner(caller):
        raise _Refused(403, agent_oauth.BOX_ONLY_CODE)
    content_type = request.headers.get("content-type", "")
    if request.url.query or content_type.split(";")[0].strip().lower() != _JSON:
        raise _Refused(400, "invalid_request")
    key = agent_signing.signing_key()
    if key is None:
        raise _Refused(503, UNAVAILABLE)
    body = await _body(request)
    try:
        answer = await gateway_write(key, caller.lookup, "POST", PATH, json_body=body)
    except GatewayUnreachable:
        raise _Refused(503, UNAVAILABLE) from None
    return _mapped(answer)


async def sync(request: Request) -> Response:
    """``POST /foreman/sync``."""
    try:
        return await _serve(request)
    except _Refused as refused:
        return _answer({"error": refused.error}, refused.status,
                       OUTAGE_RETRY_AFTER_S if refused.status == 503 else refused.retry_after)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.foreman_sync_failed", error=type(exc).__name__)
        return _answer({"error": UNAVAILABLE}, 503, OUTAGE_RETRY_AFTER_S)


__all__ = ["BODY_BYTES", "NOT_LIVE", "PATH", "sync"]
