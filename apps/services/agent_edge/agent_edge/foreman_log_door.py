"""The door of the work log, ``POST /foreman/log`` (SRV-5a, task 7391).

Spec: ``project-docs/specs/metorite_forge.md`` §23.5 D. The gateway half is
``gateway/routes/foreman_log.py``. The sibling door is :mod:`foreman_door`.

A Foreman sends what its agents said, and their steps. This module checks the
token, reads the body and signs one call to the gateway. It stores nothing and
it masks nothing: the machine masks before it sends, and the gateway masks again
before it stores.

**The order of the checks.** The token, the dark flags
``AGENT_BOX_HEALTH_ORGS`` and ``FORGE_LOG_ORGS``, the scope ``box:runner``, the
headers, the signing key, then the body of 96 KB at most. So a caller with no
good token, and a machine of an organization with the flag off, never make the
door read a text.

**The answer.** ``{on, wait_s, gone}`` and no other key. A 404 means off.

**No second try.** The key of a batch makes a second call of the Foreman safe.

**The limits (edge rule 8).** The write cap of the connection is the limit of a
live token, and the sync shares it. The token check also holds the request count
(EA-7c). Past either one: 429 ``rate_limited`` with ``Retry-After``. The
client must then keep the batch and send it again (SRV-5b).

⚠️ **The log.** Ids and error classes only. The body is the text of an agent, so
no line and no answer holds a part of it.
"""
from __future__ import annotations

from typing import Any

from acb_auth import agent_oauth, agent_signing
from acb_common import get_logger
from fastapi import Request
from fastapi.responses import Response

from agent_edge import tools
from agent_edge.connector_link import (
    _JSON,
    OUTAGE_RETRY_AFTER_S,
    _answer,
    _not_found,
    _Refused,
)
from agent_edge.foreman_door import _ORDER_ID, UNAVAILABLE, _body, _caller, _refusal
from agent_edge.gateway_client import Answer, GatewayUnreachable
from agent_edge.gateway_client import write as gateway_write

_log = get_logger("agent_edge.foreman_log_door")

PATH = agent_oauth.FOREMAN_LOG_ROUTE


def _shaped(body: Any) -> dict[str, Any] | None:
    """The three keys of a good answer, or ``None`` for another shape."""
    if not isinstance(body, dict):
        return None
    on, wait_s, gone = body.get("on"), body.get("wait_s"), body.get("gone")
    if not isinstance(on, bool) or not isinstance(gone, list):
        return None
    if isinstance(wait_s, bool) or not isinstance(wait_s, int) or wait_s < 0:
        return None
    if not all(isinstance(sid, str) and _ORDER_ID.fullmatch(sid) for sid in gone):
        return None
    return {"on": on, "wait_s": wait_s, "gone": gone}


def _mapped(answer: Answer) -> Response:
    """The answer of the door for an answer of the gateway. No text of the
    gateway goes out (edge rule 13)."""
    if answer.status == 200:
        shaped = _shaped(answer.body)
        if shaped is not None:
            return _answer(shaped)
        _log.warning("agent_edge.foreman_log_answer_shape")
    return _refusal(answer)


async def _serve(request: Request) -> Response:
    caller = await _caller(request)
    org = caller.lookup.organization_id
    if not (agent_oauth.box_health_allowed(org) and agent_oauth.forge_log_allowed(org)):
        return _not_found()
    if not tools.is_box_runner(caller):
        raise _Refused(403, agent_oauth.BOX_ONLY_CODE)
    content_type = request.headers.get("content-type", "")
    if request.url.query or content_type.split(";")[0].strip().lower() != _JSON:
        raise _Refused(400, "invalid_request")
    key = agent_signing.signing_key()
    if key is None:
        raise _Refused(503, UNAVAILABLE)
    body = await _body(request, agent_oauth.FOREMAN_LOG_BODY_BYTES)
    try:
        answer = await gateway_write(key, caller.lookup, "POST", PATH, json_body=body)
    except GatewayUnreachable:
        raise _Refused(503, UNAVAILABLE) from None
    return _mapped(answer)


async def log(request: Request) -> Response:
    """``POST /foreman/log``."""
    try:
        return await _serve(request)
    except _Refused as refused:
        return _answer({"error": refused.error}, refused.status,
                       OUTAGE_RETRY_AFTER_S if refused.status == 503 else refused.retry_after)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.foreman_log_failed", error=type(exc).__name__)
        return _answer({"error": UNAVAILABLE}, 503, OUTAGE_RETRY_AFTER_S)


__all__ = ["PATH", "log"]
