"""The read door of the Foreman, ``GET /foreman/map`` (FORGE-W12a, task 6204).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2. The gateway half is
``gateway/routes/foreman_map.py``. The sibling door is :mod:`foreman_door`.

The Foreman screen needs the agent map and the machines of its member. The
token of a Foreman holds ``box:runner`` and nothing else (Q18), so it cannot
call ``get_agent_map`` or ``list_agent_machines``. This door signs ONE call to
the gateway, and the gateway calls the same two reads. The edge adds no
query, no store and no cache.

**The answer.** ``{"map": ..., "machines": ...}`` and no other key. ``map`` is
shaped by :func:`tools.agent_map`, and ``machines`` by
:func:`tools.agent_machines`, the functions of the two MCP tools. So the pinned
keys and the untrusted-text marks are the same.

**No full address leaves.** The two reads hold the address of a person in
some values. :func:`masked` walks each string of the answer:

* A value that is the address of the member of the box alone, after trim and
  in any case, becomes the word :data:`YOU`. The gateway sends that address
  as ``me``, from the signed connection, and the door never sends it on. So
  the screen knows its own sessions and machines with no guess from a mask.
* Each other address, and each address inside a longer text (the own one
  too), keeps the first character, ``...`` and the domain, for example
  ``a...@example.com``.

A value that is the word ``you`` already stays as it is. The screen reads
``you`` only in a ``person`` or a ``member`` field, and the two shapes give
those fields only from addresses. Only this door masks. The two tools are
not changed.

**The order of the checks.** The token, the dark flags
``AGENT_BOX_HEALTH_ORGS`` and ``FOREMAN_MAP_ORGS``, the scope ``box:runner``, the request shape, the
signing key, then the call. The token check is :func:`foreman_door._caller`,
so a token answers here as it answers at the sync door. The gateway gives the
ONE 404 of the map while ``AGENTS_VIEW_ORGS`` or ``AGENT_MAP_ORGS`` leaves the
organization out, and this door gives the same 404 body.

**No second try.** The token check also holds the request count (edge rule 8,
EA-7c): past it, 429 ``rate_limited`` with ``Retry-After``. An outage, a time-out or a 5xx
gives 503 with the words of the sync door. A log line holds no value.
"""
from __future__ import annotations

import re
from typing import Any

from acb_auth import agent_oauth, agent_signing
from acb_common import get_logger
from fastapi import Request
from fastapi.responses import Response

from agent_edge import tools
from agent_edge.connector_link import OUTAGE_RETRY_AFTER_S, _answer, _not_found, _Refused
from agent_edge.foreman_door import INVALID_TOKEN, UNAVAILABLE, _caller
from agent_edge.gateway_client import Answer, GatewayUnreachable
from agent_edge.gateway_client import get as gateway_get

_log = get_logger("agent_edge.foreman_map_door")

PATH = agent_oauth.FOREMAN_MAP_ROUTE

#: The two keys of a good answer, and no other.
ANSWER_KEYS: tuple[str, ...] = ("map", "machines")

#: The word of each value that is the address of the member of the box.
YOU = "you"

#: The longest text that the mask reads. The door cuts each string to this
#: length before the match, with no mark, so the cost of a string has a hard
#: ceiling. A title or a name of the map is far shorter.
TEXT_MAX = 2000

#: One character of a local part.
_LOCAL_CHAR = r"[^\s@\"'<>(),;:\[\]{}]"
#: One label of a domain: letters and digits (an IDN too), a hyphen inside.
_LABEL = r"[^\W_](?:[\w-]{0,60}[^\W_])?"

#: An address in a text: a local part, ``@`` or the percent form ``%40``, and
#: a domain. The domain holds 1 to 7 labels and a dot each, and then a last
#: label of 2 or more letters (an IDN too, or its ``xn--`` form). So
#: ``react@18.2.0``, ``build@main`` and ``user@localhost`` are no address.
#: A local part of more than 64 characters is no address either. The local part
#: starts at the start of the text or after a character that cannot be in
#: it, and it holds 1 to 64 characters. So the match tries one start for
#: each word, and each quantifier has a bound. The sign and the domain stay,
#: and the local part keeps its first character. A ``@`` with a space or
#: nothing before it (``use @mentions``, ``5 @ 3``) is no address.
_ADDRESS = re.compile(
    rf"(?<!{_LOCAL_CHAR})({_LOCAL_CHAR}{{1,64}})(@|%40)"
    rf"((?:{_LABEL}\.){{1,7}}(?:[^\W\d_]{{2,63}}|xn--[a-z0-9-]{{1,59}}))(?![\w-])",
    re.IGNORECASE)


def _mask_one(found: re.Match[str]) -> str:
    return f"{found.group(1)[0]}...{found.group(2)}{found.group(3)}"


def _own(me: Any) -> str | None:
    """The address of the member, trimmed and in lower case, or ``None``."""
    if not isinstance(me, str) or "@" not in me:
        return None
    return me.strip().lower() or None


def masked(value: Any, me: str | None = None) -> Any:
    """*value* with each address in each string masked, and each string cut to
    :data:`TEXT_MAX` characters. A string that is the address *me* alone (after trim, in any case) becomes :data:`YOU`. Keys
    stay, because each key of the two shapes is a fixed word or a pattern
    with no ``@``."""
    if isinstance(value, str):
        if me is not None and value.strip().lower() == me:
            return YOU
        return _ADDRESS.sub(_mask_one, value[:TEXT_MAX])
    if isinstance(value, list):
        return [masked(item, me) for item in value]
    if isinstance(value, dict):
        return {key: masked(item, me) for key, item in value.items()}
    return value


def _shaped(body: Any) -> dict[str, Any] | None:
    """The two shaped keys of a good answer, or ``None`` for another shape."""
    if not isinstance(body, dict):
        return None
    me = _own(body.get("me"))
    if me is None:
        return None
    try:
        out = {"map": tools.agent_map(body.get("map")),
               "machines": tools.agent_machines(body.get("machines"))}
    except tools.ToolError:
        return None
    return masked(out, me)


def _mapped(answer: Answer) -> Response:
    """The answer of the door for an answer of the gateway. No text of the
    gateway goes out (edge rule 13)."""
    status, body = answer.status, answer.body
    if status == 200:
        shaped = _shaped(body)
        if shaped is not None:
            return _answer(shaped)
        _log.warning("agent_edge.foreman_map_answer_shape")
    elif status == 401:
        # Never `revoked`: a 401 of the gateway can mean a key or a clock.
        return _answer({"error": INVALID_TOKEN}, 401)
    elif status == 403:
        code = body.get("detail") if isinstance(body, dict) else None
        only = agent_oauth.BOX_ONLY_CODE
        return _answer({"error": only if code == only else "not_allowed"}, 403)
    elif status == 404:
        return _not_found()
    return _answer({"error": UNAVAILABLE}, 503, answer.retry_after or OUTAGE_RETRY_AFTER_S)


async def _serve(request: Request) -> Response:
    caller = await _caller(request)
    org = caller.lookup.organization_id
    if not (agent_oauth.box_health_allowed(org) and agent_oauth.foreman_map_allowed(org)):
        return _not_found()
    if not tools.is_box_runner(caller):
        raise _Refused(403, agent_oauth.BOX_ONLY_CODE)
    if request.url.query:
        raise _Refused(400, "invalid_request")
    key = agent_signing.signing_key()
    if key is None:
        raise _Refused(503, UNAVAILABLE)
    try:
        answer = await gateway_get(key, caller.lookup, PATH)
    except GatewayUnreachable:
        raise _Refused(503, UNAVAILABLE) from None
    return _mapped(answer)


async def read(request: Request) -> Response:
    """``GET /foreman/map``."""
    try:
        return await _serve(request)
    except _Refused as refused:
        return _answer({"error": refused.error}, refused.status,
                       OUTAGE_RETRY_AFTER_S if refused.status == 503 else refused.retry_after)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("agent_edge.foreman_map_failed", error=type(exc).__name__)
        return _answer({"error": UNAVAILABLE}, 503, OUTAGE_RETRY_AFTER_S)


__all__ = ["ANSWER_KEYS", "PATH", "YOU", "masked", "read"]
