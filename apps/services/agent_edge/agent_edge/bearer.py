"""The bearer check of ``/mcp`` (WS-55 EA-3b-1, spec §7.1 steps 1 to 4).

Spec ``project-docs/specs/external_agent_access.md`` §7.1 and §9.6, check 6.

1. Read the bearer token of the request. No token, or a token that
   ``agent_tokens.lookup_token`` does not find live, is a 401.
   A token whose organization ``agent_oauth.org_allowed`` refuses is a 401
   too (EA-10p, spec §10.6). The lookup does not check the list, because
   ``/oauth/revoke`` must still find such a token.
2. **An outage is a 503 (EA3-10).** When the lookup raises and
   ``acb_common.db_busy.is_db_outage`` says the database could not be reached,
   the answer is HTTP 503 with ``Retry-After: 2``. It is never a 401, because
   a 401 makes an MCP client drop a good token and sign in again. Any other
   error of the lookup is a 401.
3. The token audience must equal ``agent_oauth.resource()``. The lookup does
   not check it, so the edge must.
4. The effective scopes are the token scope intersected with the connection
   scopes (``agent_oauth.effective_scopes``). ``projects:write`` covers
   ``projects:read`` on both sides, and the write scope of an app covers its
   read scope (MCP-P1a). Since EA-17c-3 the token carries what the agent
   asked for, and the connection scopes alone narrow it.
5. **A box token (EA-19b, spec §10.9).** A token of a connection of
   credential ``box`` is a 401 while ``agent_oauth.box_tokens_enabled`` is
   false, next to the allowlist check. After a check that passes, the edge
   stamps the use with ``agent_tokens.touch_box_use`` and the client
   address that ``mcp.py`` passes in (``request.client.host``, never
   ``X-Real-IP``). A failed stamp never fails the request.
6. **The runner scope (SW-77a).** The bearer passes the credential of the
   connection row to ``agent_oauth.effective_scopes``. That ONE rule counts
   ``box:runner`` only for a box token. This module adds no scope rule.

The tenant comes from the token row and from nowhere else. This module reads
one request input, the ``Authorization`` header, and it never sends that
token on: the gateway gets the signed headers of §10.1 only.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from acb_auth import agent_oauth, agent_tokens
from acb_auth.agent_tokens import TokenLookup
from acb_common import get_logger
from acb_common.db_busy import is_db_outage

_log = get_logger("agent_edge.bearer")

#: The longest token the edge looks up. A real one is 43 characters.
MAX_TOKEN_CHARS = 512

#: The ``Retry-After`` of a database outage (EA3-10).
OUTAGE_RETRY_AFTER_S = 2


@dataclass(frozen=True)
class Caller:
    """A live token, its connection, and the scopes it may use."""

    lookup: TokenLookup
    scopes: frozenset[str]
    #: STU-MCP S0. True on the read-only door, where a new sign-in adds no
    #: write tool. Only :func:`read_only` sets it.
    read_only_door: bool = False


class BearerRefused(Exception):
    """The request carries no usable token (401), or the store is down (503).

    ``sent`` is true when the request carried a token, so the 401 challenge
    adds ``error="invalid_token"``. ``outage`` is true when the lookup gave no
    answer on the token. Only the request count reads it (EA-7b).
    """

    def __init__(self, status: int, *, sent: bool, reason: str,
                 outage: bool = False) -> None:
        super().__init__(reason)
        self.status = status
        self.sent = sent
        self.reason = reason
        self.outage = outage


def token_of(header_value: str | None) -> str | None:
    """The token of an ``Authorization: Bearer <token>`` value, else ``None``.

    The scheme is case-insensitive (RFC 7235 §2.1). Another scheme, or a
    bearer with no token, counts as no token.
    """
    scheme, _, rest = (header_value or "").strip().partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = rest.strip()
    return token or None


def effective_scopes(token_scope: str | None, connection_scopes: Iterable[str], *,
                     credential: str | None = None) -> frozenset[str]:
    """The token scope intersected with the connection scopes (§7.1 step 4).

    ``agent_oauth.effective_scopes`` holds the ONE rule, and this name calls
    it (EA-17c-3). A broader scope covers a narrower one on each side before
    the intersection, so a ``projects:write`` token on a ``projects:read``
    connection may read. A malformed token scope gives no scope. ⚠️ Since
    EA-17c-3 a token carries every scope that the agent asked for, so the
    connection side is the grant. Never read the token scope of a lookup
    alone. SW-77a: *credential* is the credential of the connection row.
    The ONE rule counts a box scope only for ``box`` (Q18).
    """
    return agent_oauth.effective_scopes(token_scope, connection_scopes,
                                        credential=credential)


def read_only(caller: Caller) -> Caller:
    """*caller* with its scopes narrowed to the read scopes (SW-34b).

    The read-only door ``/mcp/readonly`` calls it once, right after
    :func:`authenticate`. Each later check reads the narrowed scopes, so the
    list, check 8, the prompt, the resources and the instructions follow
    the door with no second scope rule. The rule is
    ``agent_oauth.read_only``, and it only removes a scope.
    """
    return Caller(lookup=caller.lookup, scopes=agent_oauth.read_only(caller.scopes),
                  read_only_door=True)


def covers(scopes: frozenset[str], required: str | None) -> bool:
    """True when *scopes* hold *required*. ``None`` means any live token."""
    return required is None or required in scopes


async def _touch_box(found: TokenLookup, client_addr: str | None) -> None:
    """Stamp the use of a box token (step 5). Any error only logs."""
    try:
        await agent_tokens.touch_box_use(
            found.connection_id, found.organization_id, client_addr)
    except Exception as exc:
        _log.warning("agent_edge.box_touch_failed", error=type(exc).__name__,
                     connection_id=found.connection_id)


def checked_token(header_value: str | None) -> str:
    """The token that the lookup gets, or raise :class:`BearerRefused`.

    The ONE rule for "a lookup follows". :func:`authenticate` uses it, and
    ``mcp._caller_of`` uses it before the request count (EA-7b)."""
    raw = token_of(header_value)
    if raw is None:
        raise BearerRefused(401, sent=False, reason="no_token")
    if len(raw) > MAX_TOKEN_CHARS:
        raise BearerRefused(401, sent=True, reason="token_too_long")
    return raw


async def authenticate(header_value: str | None, client_addr: str | None = None) -> Caller:
    """§7.1 steps 1 to 4 and step 5, or raise :class:`BearerRefused`.

    *client_addr* is the client address of the request. Only a box token
    reads it (EA-19b).
    """
    raw = checked_token(header_value)
    try:
        found = await agent_tokens.lookup_token(raw, kind=agent_tokens.ACCESS)
    except Exception as exc:
        if is_db_outage(exc):
            _log.warning("agent_edge.token_lookup_outage", error=type(exc).__name__)
            raise BearerRefused(503, sent=True, reason="outage", outage=True) from None
        _log.warning("agent_edge.token_lookup_failed", error=type(exc).__name__)
        raise BearerRefused(401, sent=True, reason="lookup_failed", outage=True) from None
    if found is None:
        raise BearerRefused(401, sent=True, reason="not_live")
    # EA-10p: an organization off ``agent_access_orgs`` has no live token.
    # The organization is the token row's, never a request input.
    if not agent_oauth.org_allowed(found.organization_id):
        _log.info("agent_edge.token_org_not_allowed", connection_id=found.connection_id)
        raise BearerRefused(401, sent=True, reason="org_not_allowed")
    # EA-19b: a box token is live only while the box flag is on (a pause).
    box = found.credential == agent_tokens.BOX
    if box and not agent_oauth.box_tokens_enabled():
        _log.info("agent_edge.box_tokens_off", connection_id=found.connection_id)
        raise BearerRefused(401, sent=True, reason="box_tokens_off")
    if found.resource != agent_oauth.resource():
        _log.info("agent_edge.token_wrong_audience", connection_id=found.connection_id)
        raise BearerRefused(401, sent=True, reason="audience")
    if box:
        await _touch_box(found, client_addr)
    return Caller(lookup=found, scopes=effective_scopes(
        found.scope, found.scopes, credential=found.credential))


__all__ = [
    "MAX_TOKEN_CHARS",
    "OUTAGE_RETRY_AFTER_S",
    "BearerRefused",
    "Caller",
    "authenticate",
    "checked_token",
    "covers",
    "effective_scopes",
    "read_only",
    "token_of",
]
