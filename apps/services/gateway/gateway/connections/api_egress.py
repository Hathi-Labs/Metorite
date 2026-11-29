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
   secret fields, and holds the row's cap.
9. :func:`fetch` removes each credential form from the answer and from each
   error text.

:func:`spend_day` is the one counter of the daily budget (§2.3a, decision c).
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

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from acb_common import get_logger, tenant_redis
from acb_common.app_manifests.base import ARG_KEY_PATTERN, BadCall
from acb_skills.hidden_text import strip_hidden

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections import shared_token, store
from gateway.connections.api import call, connect
from gateway.connections.api.template import Operation, Template, build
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

#: The most argument keys of one call.
MAX_ARGS = 32

#: The code of a refusal that the route answers as its one 404 "Not Found".
NOT_FOUND = "not_found"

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


async def _https(method: str, url: str, headers: dict[str, str]) -> outbound_guard.Answer:
    """One request to a template host: https on 443 only, through the guard."""
    return await outbound_guard.request_https(method, url, headers=headers)


# ── Step 4: the daily budget ────────────────────────────────────────────────


async def spend_day(org: str, redis: Callable[[], tenant_redis.TenantRedis], now: datetime,
                    *, namespace: str, counter: str, cap: int, code: str) -> None:
    """One call of the daily counter *counter* in *namespace*, in ONE MULTI block.

    The INCR and an EXPIREAT at the end of the UTC day run together, so no
    key lives without an end and no second command races the first. Over
    *cap* raises :class:`Refused` 429 *code*. *redis* gives the client
    inside the guard, so a fault of the client too raises 503
    ``budget_unavailable`` (fail closed).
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
        raise Refused(429, code, retry_after=left)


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


def refresher(template: Template) -> Callable[[SourceCredential], Awaitable[SourceCredential]]:
    """The refresh of the template's client (§2.3a, decision i)."""
    if template.sign_in.client == "zoho":
        async def _zoho(credential: SourceCredential) -> SourceCredential:
            # The one reader of the CRM's Zoho client (API-2). A lazy import,
            # because a connections module does not load a route package.
            from gateway.routes.crm import connection as crm_connection

            return await auth.refresh(crm_connection.zoho_oauth_config(), credential)
        return _zoho
    raise Refused(503, "sign_in_unsupported")


async def ready(org: str, template: Template, row: store.Connection, op: Operation) -> Ready:
    """Steps 6 and 7: a fresh credential of the row, and the checked host."""
    row_id = row.id
    try:
        credential = await shared_token.fresh_credential(
            org, provider=template.provider, owning_app=OWNING_APP,
            refresh=refresher(template), needs_refresh=auth.needs_refresh,
            now=auth.utcnow, accept=lambda found: found.id == row_id,
        )
    except NeedsReconnect:
        raise Refused(409, "needs_reconnect") from None
    except SourceError:
        raise Refused(503, "refresh_failed") from None
    if credential is None:
        raise Refused(404, NOT_FOUND)
    forms = call.secret_forms(
        (credential.access_token, credential.refresh_token, credential.client_secret),
        scheme=template.sign_in.scheme)
    # §2.3a: each secret is plain and at least call.MIN_SECRET long, so the
    # remover never takes a short value. An empty refresh token or client
    # secret is absent, and passes.
    if not call.token_is_plain(credential.access_token) or not all(
            not value or call.token_is_plain(value)
            for value in (credential.refresh_token, credential.client_secret)):
        raise Refused(503, "credential_unusable")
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
                 token=credential.access_token, context=context, forms=forms)


# ── Steps 7 to 9: one request ───────────────────────────────────────────────


def too_large(op: Operation) -> Refused:
    """The refusal of an answer over its cap. It names the page argument."""
    page = op.paging.size_key if op.paging is not None else None
    return Refused(422, "answer_too_large", page_argument=page)


async def fetch(ready_call: Ready, args: dict[str, Any], record: Record, *,
                exact: bool = False) -> Any:
    """Steps 7 to 9 for one request. Returns the cleaned JSON."""
    op, template = ready_call.op, ready_call.template
    try:
        url = connect.call_url(ready_call.host, template, op.name, args, ready_call.context)
    except BadCall as exc:
        raise Refused(422, "bad_argument", why=exc.why) from None
    headers = connect.auth_headers(template, ready_call.token)
    try:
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
                      message=call.error_message(answer.body, ready_call.forms, strip_hidden))
    try:
        data = call.clean(call.parse(answer.body, exact=exact),
                          secret_fields=op.secret_fields, forms=ready_call.forms,
                          strip=strip_hidden)
    except call.AnswerRefused as exc:
        raise Refused(502, exc.code) from None
    if call.size_of(data) > op.answer_cap:
        raise too_large(op)
    return data


__all__ = [
    "API_NAMESPACE",
    "BUDGET_NAMESPACE",
    "MAX_ARGS",
    "NOT_FOUND",
    "OWNING_APP",
    "Ready",
    "Record",
    "Refused",
    "check_args",
    "fetch",
    "ready",
    "refresher",
    "spend_day",
    "too_large",
]
