"""The ONE egress seam of an API call (API-10b, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.3, §2.3a, §2.7 and §4.0.
Two entries call it: the read route of the chat
(``gateway/routes/api_connections.py``) and the background org read with no
member (``gateway/connections/api_org_read.py``). Neither one keeps its own
copy of these steps, so no second egress seam exists
(``tests/unit/test_api_call_egress.py`` holds it).

The steps, in the order of §2.3:

5. :func:`check_args`: ``template.build`` checks each argument against the row.
6. :func:`ready`: ``shared_token.fresh_credential`` with the refresh of the
   template's client. Each secret must be plain. The secret forms of step 9.
7. :func:`ready` checks the host (``call.check_host``). :func:`fetch` sends
   through ``outbound_guard.request_https`` (:func:`_https`), with
   ``connect.auth_headers``.
8. :func:`fetch` refuses a cut answer, removes the hidden characters and the
   secret fields, and holds the row's cap. API-10c-P: an op with a
   projection reads up to its raw cap, and keeps only the projected fields
   of each row BEFORE the clean and the size check.
9. :func:`fetch` removes each credential form from the answer and from each
   error text.

:func:`spend_day` is the one counter of the daily budget (§2.3a, decision c).

**The second try of a read (task 6024, §2.4a).** A caller that can wait gives
:func:`fetch` a :class:`Patience`. Then a 429, a 503 or a timeout of a class A
GET runs one more time: :data:`READ_TRIES` requests in all, and at most
:data:`READ_TOTAL_S` seconds. The wait follows ``Retry-After``. A limit of the
day and a wait that does not fit get no second try. A write never gets one.
One :class:`Patience` serves one tool call, so a walk of many pages waits at
most one time. No database session is open during the wait: the row read and
:func:`ready` ended before. The second try spends one more call of our own
limits (``Patience.spend``), and a refused spend ends it. ⚠️ The org read and
the test read give no :class:`Patience`.

**A key in a header and no sign-in (API-8a, §2.14).** For the kinds of
:data:`STATIC_SIGN_INS`, :func:`ready` asks for no refresh, and
:func:`refresher` gives a refresh that no caller runs. For ``none`` the
sealed blob gives the host only, and no sign-in header goes. For
``key_header`` the key is the sealed access token, and ``MIN_SECRET`` binds.
For both, the sealed host must equal the plain column. :func:`test_read` runs
the test read of an org template before the save, through :func:`fetch`.

**Client credentials (API-11, §2.13).** :func:`client_token` asks the
customer's host for a token, and :func:`revoke_client_token` revokes one.
Both take the host from a sealed credential or from the connect step, and
check it by ``template.suffix_host`` BEFORE the secret or the token goes.
:func:`refresher` uses :func:`client_token` for this sign-in, with the host
of the sealed blob only. :func:`ready` reads the sealed host too, and refuses
a row whose plain column names another host.
The route passes its own Redis client and clock, so its test seams stay.

A refusal raises :class:`Refused`, with an HTTP status, a code and the extra
keys. The route turns it into the same ``HTTPException`` as before. No
refusal holds a credential value.

This module is outside ``gateway/connections/api/`` on purpose: that package
does no I/O (the purity fence of ``tests/unit/test_api_templates.py``). It
reads no environment and imports no ``acb_skills.integrations``
(``tests/unit/test_api_no_env_credentials.py`` scans it).
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import random
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

import httpx
from acb_common import get_logger, tenant_redis
from acb_common.app_manifests.base import ARG_KEY_PATTERN, BadCall
from acb_common.outside_failures import retry_after_seconds
from acb_skills.hidden_text import strip_hidden

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections import shared_token, store
from gateway.connections.api import call, connect, salesforce
from gateway.connections.api.template import (
    Operation,
    Template,
    TemplateError,
    build,
    validate_org,
)
from gateway.crm_sources.base import (
    NeedsReconnect,
    SourceCredential,
    SourceError,
    UntrustedHost,
)
from gateway.crm_sources.zoho import auth

_log = get_logger("gateway.api_egress")

#: The owning app of each ``api:`` row. It equals
#: ``routes/integrations_api_connect.OWNING_APP``, and
#: ``tests/unit/test_api_call_egress.py`` holds the two equal. A connections
#: module does not import a route module for one constant.
OWNING_APP = "integrations"

#: The namespace of the per-minute limiter counters of an API call. The Studio
#: live read keeps ``mcp_tools.LIVE_NAMESPACE``, so the two never share a
#: counter. The read route and the org read both spend here.
API_NAMESPACE = "api-call"

#: The namespace of the daily budget of each connection.
BUDGET_NAMESPACE = "api-budget"

#: The namespace of the share of each member of the daily budget of a
#: connection (API-10c-P).
MEMBER_BUDGET_NAMESPACE = "api-budget-member"

#: The namespace of the share of each Studio app of the daily budget of a
#: connection (WS-STU CONN-3b). All members of the app share one counter.
APP_BUDGET_NAMESPACE = "api-budget-app"

# ── The limits of an API call (owner, task 5428) ────────────────────────────
#
# The limiter of ``mcp_tools._spend`` takes these values for the namespace
# :data:`API_NAMESPACE` only, so the Studio live read and the API discovery
# keep 10 and 60. A whole walk is ONE call.

#: The calls of one member to the API connections in one minute.
API_MEMBER_CALLS_PER_MINUTE = 60
#: The calls of one org to the API connections in one minute.
API_ORG_CALLS_PER_MINUTE = 300

# ── The shares of the daily budget (API-10c-P, review P2) ────────────────────
#
# The daily budget of a connection is ``call.daily_budget`` (500 Zoho calls).
# Each value below is a divisor of it, so a small budget keeps the same shape.

#: The calls of members never use the last ``budget // ORG_READ_RESERVE`` of
#: the day, which the nightly org read (``api_org_read``) keeps. It equals the
#: share of that read.
ORG_READ_RESERVE = 4
#: One member spends at most ``budget // MEMBER_BUDGET_PART`` calls in a day.
MEMBER_BUDGET_PART = 2
#: One Studio app spends at most ``member_budget // APP_BUDGET_PART`` calls in a
#: day, for all its members together (WS-STU CONN-3b): 125 of 500.
APP_BUDGET_PART = 2
#: One walk spends at most ``budget // WALK_BUDGET_PART`` calls.
WALK_BUDGET_PART = 4


def member_budget(template: Template) -> int:
    """The most calls of the connection's day that one member spends."""
    return max(1, call.daily_budget(template) // MEMBER_BUDGET_PART)


def app_budget(template: Template) -> int:
    """The most calls of the connection's day that one Studio app spends, for
    all its members together. It is a part of the share of one member, so an
    app that loops leaves the chat of each member its own reads (CONN-3b)."""
    return max(1, member_budget(template) // APP_BUDGET_PART)


def members_budget(template: Template) -> int:
    """The most calls of the connection's day that the members spend in
    all. The rest is the reserve of the org read."""
    budget = call.daily_budget(template)
    return max(1, budget - budget // ORG_READ_RESERVE)


def walk_budget(template: Template) -> int:
    """The most calls of the daily budget that one walk spends."""
    return max(1, call.daily_budget(template) // WALK_BUDGET_PART)

# ── The second try of a read (task 6024) ─────────────────────────────────────

#: The most requests of one read: the first one and one more.
READ_TRIES = 2
#: The most seconds of one read with its wait and its second request.
READ_TOTAL_S = 30.0
#: The wait before the second try when the API names none. With the stagger it
#: is near the longest wait that fits, because a limit of one minute needs it.
BUSY_WAIT_S = 15.0
#: The most seconds that :func:`_stagger` adds to a wait. The chat can send
#: several reads at the same time, and one limit stops them all. With no
#: stagger they would all try again at the same moment.
STAGGER_S = 3.0
#: The statuses that say "not now" (429 and 503).
BUSY_STATUSES = frozenset({429, 503})
#: The longest wait that a refusal passes on: two days.
MAX_WAIT_HINT_S = 2 * 24 * 60 * 60
#: The timeout classes of ``httpx``, and the timeout word of the guard.
_TIMEOUT_KINDS = frozenset({"ConnectTimeout", "PoolTimeout", "ReadTimeout", "WriteTimeout"})
_GUARD_TIMEOUT = "timeout"


@dataclass
class Patience:
    """The one wait that ONE tool call may take (task 6024).

    *on_wait* tells the member, before the wait, how many seconds it takes.
    *ends_at* is the time, on :func:`_monotonic`, when a walk must end. *used*
    is True after the second try, so a walk of many pages waits one time."""

    on_wait: Callable[[float], Awaitable[object]]
    #: One call of our own limits, for the second request. None spends nothing.
    spend: Callable[[], Awaitable[None]] | None = None
    ends_at: float | None = None
    used: bool = False

    async def may_spend(self) -> bool:
        """Spend one call of our own limits. False when a limit refuses it, or
        when it cannot count, and then no second request goes."""
        try:
            if self.spend is not None:
                await self.spend()
        except Exception:
            return False
        return True


def _monotonic() -> float:
    """The clock of the second try. A test replaces it."""
    return time.monotonic()


async def _sleep(seconds: float) -> None:
    """The wait before the second try. A test replaces it."""
    await asyncio.sleep(seconds)


def _stagger() -> float:
    """A small random part of a wait. A test replaces it."""
    return random.uniform(0.0, STAGGER_S)


#: The most argument keys of one call.
MAX_ARGS = 32

#: The code of a refusal that the route answers as its one 404 "Not Found".
NOT_FOUND = "not_found"

#: The sign-ins whose credential never refreshes (API-8a, §2.14): no sign-in,
#: and an API key in a header.
STATIC_SIGN_INS: tuple[str, ...] = ("none", "key_header")

_ARG_KEY = re.compile(ARG_KEY_PATTERN)


class Refused(Exception):
    """A refusal of one call. ``status`` is the HTTP status of the route,
    ``code`` names the reason, ``extra`` holds the other keys of the detail and
    ``retry_after`` the seconds to wait for a limit. No field holds a
    credential."""

    def __init__(self, status: int, code: str, /, *, retry_after: int | None = None,
                 **extra: Any) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.extra = extra
        self.retry_after = retry_after


@dataclass
class Record:
    """The facts of the one log line of a call. No value of the caller."""

    status: int = 0
    upstream: int | None = None
    size: int = 0
    #: True when the call waited and sent a request one more time (task 6024).
    second_try: bool = False


@dataclass(frozen=True)
class Ready:
    """A call that may go: the checked host, a fresh token, the context
    values of the row and the secret forms of step 9."""

    template: Template
    row: store.Connection
    op: Operation
    host: str
    token: str
    context: dict[str, str]
    forms: tuple[str, ...]


# ── The seam that a test replaces ───────────────────────────────────────────


async def _https(method: str, url: str, headers: dict[str, str],
                 max_bytes: int | None = None) -> outbound_guard.Answer:
    """One request to a template host: https on 443 only, through the guard.

    *max_bytes* is the raw cap of the op (API-10c-P): its ``answer_cap``, or
    the larger ``Projection.raw_cap``. An op whose cap is the 64 KiB of the
    guard passes none. This file is on the allow list of the cap fence
    (``tests/unit/test_outbound_guard_cap.py``)."""
    if max_bytes is None:
        return await outbound_guard.request_https(method, url, headers=headers)
    return await outbound_guard.request_https(method, url, headers=headers, max_bytes=max_bytes)


async def _post_form(url: str, body: bytes) -> outbound_guard.Answer:
    """One form POST to a checked customer host (API-11): https on 443 only,
    through the guard. The body can hold the client secret, so no caller logs
    it."""
    return await outbound_guard.request_https(
        "POST", url, content=body,
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "Accept": "application/json", "Accept-Encoding": "identity"})


# ── Step 4: the daily budget ────────────────────────────────────────────────


async def spend_day(org: str, redis: Callable[[], tenant_redis.TenantRedis], now: datetime,
                    *, namespace: str, counter: str, cap: int, code: str) -> None:
    """One call of the daily counter *counter* in *namespace*, in ONE MULTI block.

    The INCR and an EXPIREAT at the end of the UTC day run together, so no
    key lives without an end and no second command races the first. Over
    *cap* raises :class:`Refused` 429 *code*. *redis* gives the client
    inside the guard, so a fault of the client too raises 503
    ``budget_unavailable`` (fail closed).

    API-10c-P (fix round 2): a refused call gives its count back
    (:func:`refund_day`), so a refused call never shrinks a budget, such as
    the reserve of the nightly org read. Two callers that race at the cap
    can both be refused for a moment, and then both counts go back: the
    count never ends above the calls that went.
    """
    day, ends_at, left = call.utc_day(now)
    try:
        with tenant_redis.organization_scope(org):
            client = redis()
            key = client.key(namespace, counter, day)
            pipe = client.pipeline(transaction=True)
            pipe.incr(key)
            pipe.expireat(key, ends_at)
            result = await pipe.execute()
        count = int(result[0])
    except Exception as exc:  # the class only: fail closed
        _log.warning("api.budget_unavailable", error=type(exc).__name__)
        raise Refused(503, "budget_unavailable") from None
    if count > cap:
        await refund_day(org, redis, now, namespace=namespace, counter=counter)
        raise Refused(429, code, retry_after=left)


async def refund_day(org: str, redis: Callable[[], tenant_redis.TenantRedis], now: datetime,
                     *, namespace: str, counter: str) -> None:
    """Give one call of the daily counter *counter* back: a call that
    :func:`spend_day` counted, and that did not go. Best effort: a fault
    logs its class only, and the call stays counted (the safe side)."""
    day, _ends_at, _left = call.utc_day(now)
    try:
        with tenant_redis.organization_scope(org):
            client = redis()
            await client.decrby(client.key(namespace, counter, day), 1)
    except Exception as exc:  # the class only
        _log.warning("api.budget_refund_failed", error=type(exc).__name__)


# ── Step 5: the arguments ───────────────────────────────────────────────────


def check_args(template: Template, op: Operation, args: dict[str, Any]) -> None:
    """The ONE builder refuses a key outside the row, a key that the gateway
    sets, and a value outside its shape. The error names the key only when it
    has the shape of a key."""
    if len(args) > MAX_ARGS:
        raise Refused(422, "bad_argument", why="too_many")
    try:
        build(template, op.name, args)
    except BadCall as exc:
        named = exc.name if _ARG_KEY.fullmatch(str(exc.name)) else None
        raise Refused(422, "bad_argument", argument=named, why=exc.why) from None


# ── Steps 6 and 7: the credential and the host ──────────────────────────────


# ── Client credentials (API-11, §2.13) ──────────────────────────────────────


async def client_token(template: Template, origin: str, client_id: str, client_secret: str,
                       provider_meta: Mapping[str, str], *,
                       spare: frozenset[str] = frozenset()) -> SourceCredential:
    """A new token of the client credentials flow at *origin*.

    *origin* passes the one rule of the host BEFORE the secret goes
    (``connect.token_url`` raises :class:`UntrustedHost`). An answer whose
    ``instance_url`` names another host raises :class:`UntrustedHost`, and the
    new token is revoked at *origin* first, unless it is in *spare*: the live
    token of the stored row, which Salesforce can give again. ``invalid_client_id``,
    ``invalid_client`` and ``invalid_grant`` raise :class:`NeedsReconnect`.
    No error holds the secret or a token.
    """
    url = connect.token_url(template, origin)
    if not connect.client_text_ok(client_id) or not connect.client_text_ok(client_secret):
        failed = NeedsReconnect("The client id or the secret has the wrong shape")
        failed.code = "invalid_client"
        raise failed
    try:
        answer = await _post_form(url, connect.token_body(client_id, client_secret))
    except outbound_guard.OutboundRefused as exc:
        raise SourceError(f"The token request was refused ({type(exc).__name__})") from None
    except httpx.HTTPError as exc:
        raise SourceError(f"The token request failed ({type(exc).__name__})") from None
    if answer.cut:
        raise SourceError("The token answer is too large")
    try:
        return connect.client_token(origin, answer.status_code, answer.body, now=auth.utcnow(),
                                    provider_meta=provider_meta, client_secret=client_secret)
    except UntrustedHost:
        try:
            data = call.parse(answer.body)
        except call.AnswerRefused:
            data = None
        token = data.get("access_token") if isinstance(data, dict) else None
        if isinstance(token, str) and call.token_is_plain(token) and token not in spare:
            await _revoke_at(template, origin, token)
        raise


async def _revoke_at(template: Template, origin: str, token: str) -> str:
    """Revoke *token* at *origin*, best effort. ``confirmed`` or ``failed``."""
    try:
        url = f"{connect.template_host(template, origin)}{salesforce.REVOKE_PATH}"
        answer = await _post_form(url, urlencode({"token": token}).encode("ascii"))
    except Exception as exc:  # the class only: a text can hold the token
        _log.warning("api.revoke_failed", error=type(exc).__name__)
        return "failed"
    return "confirmed" if answer.is_success else "failed"


async def revoke_client_token(template: Template, credential: SourceCredential | None) -> str | None:
    """Revoke the access token of *credential* at its SEALED host (§2.13).

    The host comes from the sealed ``provider_meta`` only, and passes the rule
    before the token goes. ``None`` when there is nothing to revoke, else
    ``confirmed`` or ``failed``. It never raises.
    """
    if credential is None or not credential.access_token:
        return None
    origin = credential.provider_meta.get(auth.META_API_DOMAIN)
    try:
        connect.template_host(template, origin or "")
    except UntrustedHost:
        _log.warning("api.revoke_untrusted_host")
        return "failed"
    return await _revoke_at(template, str(origin), credential.access_token)


def _never_due(credential: SourceCredential, now: datetime) -> bool:
    """A credential of :data:`STATIC_SIGN_INS` never needs a refresh."""
    return False


def refresher(template: Template) -> Callable[[SourceCredential], Awaitable[SourceCredential]]:
    """The refresh of the template's client (§2.3a, decision i).

    API-11: for ``client_credentials``, a new token with the sealed client id
    and secret, at the sealed host. A plain column never names that host.

    API-8a: for :data:`STATIC_SIGN_INS`, a refresh that raises
    :class:`SourceError` if a caller runs it. :func:`ready` calls this
    function at once, so it must not raise for these kinds. Nothing runs the
    refresh, because :func:`ready` passes :func:`_never_due`.
    """
    if template.sign_in.kind in STATIC_SIGN_INS:
        async def _static(credential: SourceCredential) -> SourceCredential:
            raise SourceError("This sign-in never refreshes")
        return _static
    if template.sign_in.kind == "client_credentials":
        async def _client(credential: SourceCredential) -> SourceCredential:
            meta = credential.provider_meta
            return await client_token(
                template, meta.get(auth.META_API_DOMAIN) or "",
                meta.get(connect.META_CLIENT_ID) or "", credential.client_secret, meta,
                spare=frozenset({credential.access_token}))
        return _client
    if template.sign_in.client == "zoho":
        async def _zoho(credential: SourceCredential) -> SourceCredential:
            # The one reader of the CRM's Zoho client (API-2). A lazy import,
            # because a connections module does not load a route package.
            from gateway.routes.crm import connection as crm_connection

            return await auth.refresh(crm_connection.zoho_oauth_config(), credential)
        return _zoho
    raise Refused(503, "sign_in_unsupported")


#: CONN-3. The account of *row* is not the account of the pin of the caller.
ACCOUNT_CHANGED = "account_changed"


async def ready(org: str, template: Template, row: store.Connection, op: Operation,
                pin: tuple[str, str] | None = None) -> Ready:
    """Steps 6 and 7: a fresh credential of the row, and the checked host.

    API-10c: an op whose scope the row's consent lacks answers 409
    ``needs_reconnect`` first, with no refresh and no request. The ops of the
    held scopes still run (``connect.scope_missing``). ``reason`` tells this
    refusal from a dead sign-in (FLOW-5).

    *pin* (WS-STU CONN-3) is the connection id and the consent id that an admin
    approved for a Studio app. The row of the credential must be that account,
    before the lock and under it. Else 409 :data:`ACCOUNT_CHANGED`, and no
    request goes. With no pin, each step is that of before."""
    if connect.scope_missing(template, op, row.scopes):
        raise Refused(409, "needs_reconnect", reason=connect.REASON_MISSING_SCOPE)
    row_id = row.id
    kind = template.sign_in.kind
    static = kind in STATIC_SIGN_INS
    try:
        credential = await shared_token.fresh_credential(
            org, provider=template.provider, owning_app=OWNING_APP,
            refresh=refresher(template),
            # API-8a: auth.needs_refresh is True for an empty token, so a
            # ``none`` row would ask for a refresh at each call.
            needs_refresh=_never_due if static else auth.needs_refresh,
            now=auth.utcnow,
            accept=lambda found: found.id == row_id and (
                pin is None or store.same_account(found, *pin)),
            **({} if pin is None else {"accept_locked": True}),
        )
    except NeedsReconnect:
        raise Refused(409, "needs_reconnect") from None
    except SourceError:
        raise Refused(503, "refresh_failed") from None
    if credential is None and pin is not None:
        raise Refused(409, ACCOUNT_CHANGED)
    if credential is None:
        raise Refused(404, NOT_FOUND)
    forms = call.secret_forms(
        (credential.access_token, credential.refresh_token, credential.client_secret),
        scheme=template.sign_in.scheme)
    # §2.3a: each secret is plain and at least call.MIN_SECRET long, so the
    # remover never takes a short value. An empty refresh token or client
    # secret is absent, and passes. API-8a: sign-in ``none`` has no token,
    # so it skips the check of the access token, and no token goes.
    token = "" if kind == "none" else credential.access_token
    if (kind != "none" and not call.token_is_plain(token)) or not all(
            not value or call.token_is_plain(value)
            for value in (credential.refresh_token, credential.client_secret)):
        raise Refused(503, "credential_unusable")
    if kind == "client_credentials" or static:
        # API-11 and API-8a: the host of the sealed blob only. A plain column
        # that names another host is refused, and no request goes.
        domain = credential.provider_meta.get(auth.META_API_DOMAIN)
        if row.provider_meta.get(auth.META_API_DOMAIN) != domain:
            raise Refused(502, "untrusted_host")
    else:
        domain = (credential.provider_meta.get(auth.META_API_DOMAIN)
                  or row.provider_meta.get(auth.META_API_DOMAIN))
    try:
        host = call.check_host(template, domain, api_templates.CLIENT_HOSTS)
        context = call.context_values(template, row.provider_meta)
    except UntrustedHost:
        raise Refused(502, "untrusted_host") from None
    except call.AnswerRefused as exc:
        raise Refused(409, exc.code) from None
    return Ready(template=template, row=row, op=op, host=host,
                 token=token, context=context, forms=forms)


# ── Steps 7 to 9: one request ───────────────────────────────────────────────


def raw_read_cap(op: Operation) -> int:
    """The raw bytes that the guard reads for *op*: its answer cap, or the
    larger raw cap of its projection (API-10c-P)."""
    return max(op.answer_cap, op.projection.raw_cap if op.projection is not None else 0)


def too_large(op: Operation) -> Refused:
    """The refusal of an answer over its cap. It names the page argument."""
    page = op.paging.size_key if op.paging is not None else None
    return Refused(422, "answer_too_large", page_argument=page)


def _parse(body: bytes, op: Operation, exact: bool) -> Any:
    """The JSON of *body*, with the projection of *op* when it has one. The
    projection runs on the parsed answer, before the clean and the size
    check, so the dropped fields cost no clean work."""
    data = call.parse(body, exact=exact)
    return call.project(data, op.projection) if op.projection is not None else data


def _wire_cap_held(wire_cap: int) -> int:
    """*wire_cap*, when it is a whole number from 1 to the ceiling of the
    guard. Else ``ValueError``: a bad cap is a fault of the code. The range
    rule is the one rule of the guard, ``outbound_guard.check_caps``. That
    rule reads None as "keep the default", so None is refused here first."""
    if wire_cap is None:
        raise ValueError("the wire cap is 1 to the ceiling of the guard")
    outbound_guard.check_caps(wire_cap, None)
    return wire_cap


def _timed_out(refused: Refused) -> bool:
    """True when the API did not answer in time."""
    return (refused.code == "refused" and refused.extra.get("reason") == _GUARD_TIMEOUT) or (
        refused.code == "transport_error" and refused.extra.get("kind") in _TIMEOUT_KINDS)


def _wait_for(refused: Refused, op: Operation, patience: Patience, spent: float) -> float | None:
    """The seconds to wait before the second try of *op*, or None for no
    second try. *spent* is the time of the first request."""
    if patience.used or op.cls != "A" or op.method != "GET":
        return None  # ⚠️ a write never runs twice
    if refused.code == "upstream_error" and refused.extra.get("limit") == call.LIMIT_BUSY:
        asked = refused.extra.get("wait_s")
        wait = BUSY_WAIT_S if asked is None else max(1.0, float(asked))
    elif _timed_out(refused):
        wait = 0.0
    else:
        return None
    # The second request may take the whole deadline of the guard.
    left = READ_TOTAL_S - spent - outbound_guard.TOTAL_TIMEOUT_S
    if patience.ends_at is not None:
        left = min(left, patience.ends_at - _monotonic() - outbound_guard.TOTAL_TIMEOUT_S)
    if wait > left:
        return None
    return min(left, wait + _stagger()) if wait else 0.0


async def fetch(ready_call: Ready, args: dict[str, Any], record: Record, *,
                exact: bool = False, wire_cap: int | None = None,
                patience: Patience | None = None) -> Any:
    """Steps 7 to 9 for one call. Returns the cleaned JSON (:func:`_request`).

    With *patience*, a read that the API did not take now runs one more time
    (task 6024, the module docstring). A refusal after the second try holds
    ``tries`` and ``seconds``."""
    started = _monotonic()
    try:
        return await _request(ready_call, args, record, exact=exact, wire_cap=wire_cap)
    except Refused as refused:
        wait = (_wait_for(refused, ready_call.op, patience, _monotonic() - started)
                if patience is not None else None)
        if patience is None or wait is None or not await patience.may_spend():
            raise
    patience.used = record.second_try = True
    if wait:
        with contextlib.suppress(Exception):  # a line for the member never fails a call
            await patience.on_wait(wait)
        await _sleep(wait)
    record.upstream = None  # the log line holds the status of the last request
    try:
        return await _request(ready_call, args, record, exact=exact, wire_cap=wire_cap)
    except Refused as refused:
        refused.extra.update(tries=READ_TRIES, seconds=round(_monotonic() - started))
        raise


def _limit_of(template: Template, answer: outbound_guard.Answer) -> dict[str, Any]:
    """The closed facts of a "not now" answer of the API (task 6024): the kind
    of the limit, and the seconds of ``Retry-After``. Never a text of the API.

    Salesforce says 403 ``REQUEST_LIMIT_EXCEEDED`` for its limit of the day."""
    if (answer.status_code == 403 and template.id == "salesforce"
            and b'"REQUEST_LIMIT_EXCEEDED"' in answer.body):
        return {"limit": call.LIMIT_DAILY}
    if answer.status_code not in BUSY_STATUSES:
        return {}
    kind = (call.limit_kind(template.id, answer.body) if answer.status_code == 429
            else call.LIMIT_BUSY)
    asked = retry_after_seconds(answer.headers.get("Retry-After"))
    out: dict[str, Any] = {"limit": kind}
    if asked is not None:
        out["wait_s"] = math.ceil(min(asked, MAX_WAIT_HINT_S))
    return out


async def _request(ready_call: Ready, args: dict[str, Any], record: Record, *,
                   exact: bool = False, wire_cap: int | None = None) -> Any:
    """Steps 7 to 9 for one request. Returns the cleaned JSON.

    API-10c-P: for an op with a projection, the guard reads up to its raw
    cap, the gateway keeps only the projected fields of each row, and the
    size check measures the columns and rows form (``call.table``) that the
    chat gets. The return keeps each projected row as an object, so the
    total, the summary and ``org_read`` read rows as before.

    DATA-2b (``datasets.md`` §4.1): *wire_cap* is the cap of a fetch into a
    dataset. The guard reads up to it, and the size check holds it, because
    the rows go to the dataset and not to the model. Each other step is the
    same. No other caller passes it."""
    op, template = ready_call.op, ready_call.template
    try:
        url = connect.call_url(ready_call.host, template, op.name, args, ready_call.context)
    except BadCall as exc:
        raise Refused(422, "bad_argument", why=exc.why) from None
    headers = connect.auth_headers(template, ready_call.token)
    raw_cap = raw_read_cap(op) if wire_cap is None else _wire_cap_held(wire_cap)
    answer_cap = op.answer_cap if wire_cap is None else raw_cap
    try:
        if raw_cap > outbound_guard.MAX_ANSWER_BYTES:
            answer = await _https(op.method, url, headers, max_bytes=raw_cap)
        else:
            answer = await _https(op.method, url, headers)
    except outbound_guard.OutboundRefused as exc:
        raise Refused(502, "refused", reason=call.clean_text(
            exc.reason, ready_call.forms, strip_hidden)) from None
    except httpx.HTTPError as exc:
        raise Refused(502, "transport_error", kind=type(exc).__name__) from None
    record.upstream = answer.status_code
    record.size += len(answer.body)
    if answer.cut:
        raise too_large(op)
    if not answer.is_success:
        raise Refused(502, "upstream_error", status=answer.status_code,
                      message=call.error_message(answer.body, ready_call.forms, strip_hidden),
                      **_limit_of(template, answer))
    try:
        if len(answer.body) > outbound_guard.MAX_ANSWER_BYTES:
            # A large raw page parses off the event loop (API-10c-P).
            parsed = await asyncio.to_thread(_parse, answer.body, op, exact)
        else:
            parsed = _parse(answer.body, op, exact)
        data = call.clean(parsed, secret_fields=op.secret_fields, forms=ready_call.forms,
                          strip=strip_hidden)
    except call.AnswerRefused as exc:
        raise Refused(502, exc.code) from None
    measured = call.table(data, op.projection) if op.projection is not None else data
    if call.size_of(measured) > answer_cap:
        raise too_large(op)
    return data


# ── The test read of an org template (API-8a, §2.14) ────────────────────────


async def test_read(template: Template, origin: str, key: str | None, op: str, *,
                    record: Record | None = None) -> bool:
    """One test read of an org template before the save (§2.14). True when it
    succeeds.

    The template must pass ``validate_org``, *origin* must be its host, and
    *op* must be a class A op of it with no path key. For ``key_header``,
    *key* must pass ``call.token_is_plain``. For ``none``, *key* must be
    empty. Else this function answers False and sends nothing. The request
    goes through :func:`fetch` with a :class:`Ready` in memory, so it takes
    every step of the call route: the guard, the host check, the strips and
    the remover. *record* gets the upstream status. The answer body never
    leaves this function. The caller spends the limiter first.
    """
    try:
        validate_org(template, api_templates.CLIENT_HOSTS)
    except TemplateError:
        return False
    row_op = template.op(op) if isinstance(op, str) else None
    if row_op is None or row_op.cls != "A" or row_op.path_shapes:
        return False
    if template.sign_in.kind == "none":
        if key:
            return False
        token = ""
    elif call.token_is_plain(key):
        token = str(key)
    else:
        return False
    try:
        host = call.check_host(template, origin, api_templates.CLIENT_HOSTS)
        context = call.context_values(template, {})
    except (UntrustedHost, call.AnswerRefused):
        return False
    row = store.Connection(
        id="", organization_id="", provider=template.provider, owning_app=OWNING_APP,
        scope_kind=store.SCOPE_ORG, member_email=None, status="test",
        provider_meta={auth.META_API_DOMAIN: host}, scopes=(), connected_by=None,
        last_sync_at=None, last_error=None, created_at=None, updated_at=None)
    in_memory = Ready(template=template, row=row, op=row_op, host=host, token=token,
                      context=context,
                      forms=call.secret_forms((token,), scheme=template.sign_in.scheme))
    try:
        await fetch(in_memory, {}, record if record is not None else Record())
    except Refused:
        return False
    return True


#: ``test_read`` is not a test, so pytest never collects it.
test_read.__test__ = False  # type: ignore[attr-defined]


__all__ = [
    "ACCOUNT_CHANGED",
    "API_MEMBER_CALLS_PER_MINUTE",
    "API_NAMESPACE",
    "API_ORG_CALLS_PER_MINUTE",
    "APP_BUDGET_NAMESPACE",
    "APP_BUDGET_PART",
    "BUDGET_NAMESPACE",
    "MAX_ARGS",
    "MEMBER_BUDGET_NAMESPACE",
    "MEMBER_BUDGET_PART",
    "NOT_FOUND",
    "ORG_READ_RESERVE",
    "OWNING_APP",
    "READ_TOTAL_S",
    "READ_TRIES",
    "STATIC_SIGN_INS",
    "WALK_BUDGET_PART",
    "Patience",
    "Ready",
    "Record",
    "Refused",
    "app_budget",
    "check_args",
    "client_token",
    "fetch",
    "member_budget",
    "members_budget",
    "raw_read_cap",
    "ready",
    "refresher",
    "refund_day",
    "revoke_client_token",
    "spend_day",
    "test_read",
    "too_large",
    "walk_budget",
]
