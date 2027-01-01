"""FastAPI dependency helpers for RBAC (WBS 1.7).

Usage in routes
---------------
    from acb_auth import get_current_user, require_permission, require_role, UserRole

    # Any authenticated user:
    @app.post("/pull")
    async def pull(req: PullRequest, user=Depends(get_current_user)):
        ...

    # Permission-gated (preferred for new routes):
    @app.get("/whatsapp/chats", dependencies=[require_permission("feature:whatsapp")])
    async def list_chats():
        ...

    # Executive-only (legacy coarse role — still honoured, see roles.py):
    @app.post("/pull/sales", dependencies=[require_role(UserRole.EXECUTIVE)])
    async def pull_sales(req: PullRequest):
        ...

Headers (set by Next.js SSO proxy):
    X-User-Email   -- the SSO-verified email of the signed-in member.
                     ⚠️ **No domain is implied and none is checked.** This line
                     used to read "the Google-verified email (fracktal.in
                     domain)", which was wrong on both counts: the provider is
                     NextAuth (Microsoft Entra and/or Google, `workbench/
                     control_plane/src/auth.ts`), and since WS-31 CP-0 the
                     product deliberately accepts identities from directories we
                     do not own — a customer's staff are not in our directory
                     (D33.1). Any code inferring tenancy, trust or membership
                     from the domain part is wrong; the organization comes from
                     the resolved session, never from the address
                     (`user_management_contract.md` R11).
    X-User-Role    -- one of: executive | employee | agent
                     Falls back to "employee" if missing/unrecognised.

Both are INTERNAL-ONLY headers and nothing in this module can tell a forwarded
one from a forged one — the Bearer token beside them is the whole of the proof.
That token is ``GATEWAY_INTERNAL_TOKEN`` only. It has no fallback (WS-24b).
The boundary therefore has to be the reverse proxy: the public vhost must
delete ``X-User-Email`` and ``X-User-Role`` from every inbound request, so they
can only ever be set by a caller already on the box. As of 2026-08-03
``deploy/hostinger/caddy/Caddyfile`` does NOT do that — the required patch is
in the WS-0 live-access-defects write-up and applying it is an owner action
(``work_plan.md`` §6). Everything in this module is defence in depth behind it.

Two secrets, deliberately distinct (BO-2 residual #4):

    GATEWAY_INTERNAL_TOKEN  -- SERVICE IDENTITY. Proves the caller *is* the
        platform (Next.js proxy, cron, CI) and grants SERVICE_ACCESS, i.e.
        everything. Never handed to agent code. Checked by
        require_internal_auth() and get_current_user()'s Bearer branch.

    LITELLM_MASTER_KEY      -- the /v1 API key. Handed to every agent's BYOK
        client so completions route through the gateway. Checked ONLY by
        require_llm_api_auth(). Treat as semi-public within the deployment.

They used to be one value: the identity token fell back to the LLM key, and
the orchestrator handed agents whichever it resolved to. Every agent therefore
held the identity token and could call /admin/* to grant itself anything.
WS-24b (2026-11-06) removed that fallback.

An unset ``GATEWAY_INTERNAL_TOKEN`` FAILS CLOSED outside ``ACB_ENV=dev``: no
Bearer is service identity, ``require_internal_auth`` answers 401, and a bare
``X-User-Email`` resolves anonymous. On ``ACB_ENV=dev`` an unset token is
open, the same rule as ``require_llm_api_auth``. This is new: the old
``sk-local`` default kept a dev box with no token closed.

Branch 0 (WS-55 EA-3a, ``external_agent_access.md`` §10.1): a request that
carries an ``X-Agent-*`` header or an ``mcp:`` actor stamp is an outside
agent's, signed by the agent edge with an HMAC (``acb_auth.agent_signing``).
It holds no bearer and no member header. Branch 0 checks the HMAC, reads the
connection row, and resolves the member FROM THAT ROW. It never falls through
to the bearer branches. With the flag off or no usable key, it refuses every
such request. Fence: ``tests/unit/test_mcp_edge_signing.py``.
"""
from __future__ import annotations

import dataclasses
import hashlib
import os
import secrets
from collections.abc import Collection
from typing import Annotated

from acb_common import app_manifests, bind_run_context, db_busy, get_logger, tenant_redis
from acb_common.api_connections_flag import sandbox_door_api_allowed
from acb_common.brand import branded
from acb_common.db import bind_actor, bind_tenant, clear_tenant
from acb_common.settings import (
    RUN_AGENT_HEADER,
    RUN_TASK_HEADER,
    run_agent_name,
    run_task_id,
)
from fastapi import Depends, Header, HTTPException, Request

from acb_auth import (
    agent_oauth,
    agent_signing,
    agent_tokens,
    app_requests,
    page_org_check,
    sandbox_capabilities,
)
from acb_auth.access import (
    SERVICE_ACCESS,
    IdentityUnavailable,
    identity_cutover_enabled,
    identity_read_failed,
    note_identity,
    resolve_access,
    resolve_identity,
    role_read_failed,
)
from acb_auth.actor_via import actor_stamp
from acb_auth.permissions import NO_ACCESS
from acb_auth.roles import AgentScope, SandboxScope, UserContext, UserRole, _coerce_role

_log = get_logger("acb_auth.deps")

# ---------------------------------------------------------------------------
# Internal service token (server → gateway calls, e.g. Next.js proxy route)
# ---------------------------------------------------------------------------

def _get_llm_api_token() -> str:
    """The API key for the gateway's OpenAI-compatible ``/v1`` endpoint.

    This one is handed OUT — every agent's BYOK client presents it to route
    completions through the gateway. Treat it as semi-public within the
    deployment: anything it authenticates, an agent can do.
    """
    tok = os.getenv("LITELLM_MASTER_KEY", "").strip()
    if not tok:
        try:
            from acb_common import get_settings  # noqa: PLC0415
            tok = (get_settings().litellm_master_key or "").strip()
        except Exception:  # noqa: BLE001
            pass
    return tok


def _get_internal_token() -> str:
    """The SERVICE IDENTITY token: proof that a caller *is* the platform.

    Grants ``SERVICE_ACCESS`` (everything), so it must never be given to code
    that runs untrusted input. That is why it is separate from the ``/v1`` API
    key (BO-2 residual #4).

    It reads ``GATEWAY_INTERNAL_TOKEN``, then the settings field of the same
    name. There is NO other rung. Before WS-24b (2026-11-06) an unset token
    fell back to ``LITELLM_MASTER_KEY``, the key that every agent's BYOK client
    holds, so any agent could authenticate as the platform. ``""`` means
    unprovisioned. Then no Bearer is service identity, and
    :func:`_unset_token_is_open` decides the rest. Fence:
    ``tests/unit/test_service_identity_and_webhook_auth.py``.
    """
    tok = os.getenv("GATEWAY_INTERNAL_TOKEN", "").strip()
    if not tok:
        try:
            from acb_common import get_settings  # noqa: PLC0415
            tok = (get_settings().gateway_internal_token or "").strip()
        except Exception:  # noqa: BLE001
            pass
    return tok


def _unset_token_is_open() -> bool:
    """May an unprovisioned box trust a caller that it cannot check?

    True only when ``ACB_ENV`` is ``dev``. A laptop has nothing to protect,
    and the rule is the one of :func:`require_llm_api_auth`. On every other
    box an unset ``GATEWAY_INTERNAL_TOKEN`` FAILS CLOSED:
    :func:`require_internal_auth` answers 401, and :func:`get_current_user`
    refuses a bare ``X-User-Email``. Before WS-24b the ``LITELLM_MASTER_KEY``
    fallback kept the token non-empty, so these two checks were closed on
    every real box. This rule keeps them closed with the fallback gone.
    """
    return _acb_env() == "dev"


def allowed_email_domain() -> str:
    """The company's own sign-in domain, normalised (``fracktal.in``).

    The one **live** reader of ``ALLOWED_EMAIL_DOMAIN``, so the default cannot
    drift between the two branches of :func:`get_current_user` and the surfaces
    that need to *display* the distinction — the sign-in request queue marks an
    off-domain address, and the browser must never re-derive a policy the
    server owns. (``acb_common.settings`` also declares an
    ``allowed_email_domain`` field with the same default; it has **no**
    consumers today. If anything ever reads it, collapse the two — two
    declarations of one policy is how a default drifts.)

    ⚠️ **This is a label, not a boundary.** Branch 1a only LOGS a mismatch
    (``auth.identity_domain_mismatch``) and carries on: the internal-token
    holder is trusted to say who it is acting as, and refusing here would lock
    out any member whose sign-in address is off-domain. Nor does the Entra
    tenant pin exclude these addresses — a B2B guest **is** a directory member
    and authenticates against the tenant like anybody else.
    """
    return os.getenv("ALLOWED_EMAIL_DOMAIN", "fracktal.in").lower().lstrip("@")


#: Task 3865. The mismatch line fired on EVERY request of an off-domain member
#: (54,959 lines in three days). It logs once per (address, domain) per process
#: per :data:`_MISMATCH_LOG_WINDOW_S`. The log only labels, so the behaviour is
#: the same. Fence: tests/unit/test_auth_domain_mismatch_log.py.
_MISMATCH_LOG_WINDOW_S = 3600.0
_MISMATCH_LOG_MAX_KEYS = 4096
_mismatch_logged: dict[tuple[str, str], float] = {}


def _mismatch_due(asserted: str, domain: str) -> bool:
    """True when this (address, domain) has not logged in the window."""
    import time  # noqa: PLC0415

    now = time.monotonic()
    key = (asserted.lower(), domain)
    last = _mismatch_logged.get(key)
    if last is not None and now - last < _MISMATCH_LOG_WINDOW_S:
        return False
    _mismatch_logged.pop(key, None)
    _mismatch_logged[key] = now  # re-inserted last, so dict order is age order
    while len(_mismatch_logged) > _MISMATCH_LOG_MAX_KEYS:
        _mismatch_logged.pop(next(iter(_mismatch_logged)))
    return True


def is_company_email(email: str | None) -> bool:
    """Is this address inside :func:`allowed_email_domain`?"""
    return bool(email) and (email or "").lower().endswith(
        "@" + allowed_email_domain()
    )


def _trust_unverified_sso_headers() -> bool:
    """Escape hatch: when true, X-User-Email is trusted even without a valid
    internal Bearer token (the pre-2026-07 behaviour).

    Default is FALSE. A bare X-User-Email (no Bearer) is spoofable by anyone who
    can reach the gateway directly, so trusting it was a cross-account auth
    bypass. Flip this to 1/true ONLY as a temporary rollback if a token MISMATCH
    between the Next.js proxy and the gateway is turning legitimate proxied
    traffic anonymous — the real fix is to align the two tokens.
    """
    return os.getenv(
        "GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", ""
    ).strip().lower() in {"1", "true", "yes", "on"}



#: The body of the 503 for an identity read that timed out (2026-10-07).
IDENTITY_UNAVAILABLE_DETAIL = (
    "We could not reach the directory that says which organization you"
    " belong to. This is a fault on our side and your account is fine."
    " Try again in a moment."
)


async def _with_resolved_access(user: UserContext) -> UserContext:
    """Attach the member's DB-resolved access, or answer 503 on a timeout.

    🔴 **A pool or connect timeout is a 503, never "nobody" (2026-10-07).**
    The two resolvers raise :class:`IdentityUnavailable` for exactly that
    case. Before, they returned NO ACCESS and no org, and a live member
    signed in as nobody in no org while the database was starved of IO.
    Every other failure keeps the answer it had.

    Fence: ``tests/unit/test_identity_pool_timeout.py``.

    LOG-2 (``project_management_app.md`` §3.8a.4): it names no actor. No tenant
    session opens between this resolve and :func:`_bind_request_actor`, which
    binds the actor when the agent, the sandbox and the stamp are known.
    """
    try:
        return await _resolve_and_bind(user)
    except IdentityUnavailable as exc:
        raise _identity_unavailable() from exc


def _identity_unavailable() -> HTTPException:
    """The ONE 503 of an identity read that timed out. Branch 0 reuses it."""
    return HTTPException(
        status_code=503,
        detail=IDENTITY_UNAVAILABLE_DETAIL,
        headers={"Retry-After": "2"},
    )


async def _resolve_and_bind(user: UserContext) -> UserContext:
    """Attach the member's DB-resolved permission set to a UserContext.

    Best-effort by construction: :func:`acb_auth.access.resolve_access` never
    raises, except :class:`IdentityUnavailable` on a pool timeout. It
    degrades to the legacy executive/employee mapping when the access
    tables are absent and to no-access when the member is unknown. Results are
    cached for 60s, so this costs one indexed query per member per minute
    rather than one per request.

    **This is the one place that passes ``record_request=True``** — an
    authenticated identity reaching a request IS the knock, and the resolver's
    unprovisioned branch is the only place the platform ever learns about it
    (spec ``colleague_onboarding.md`` §6, done-when 3). Do not copy the flag
    onto a fan-out over other people's emails: ``routes/rooms.py`` and
    ``resolve_session_access`` resolve participants, not callers, and filing
    those would queue people who never tried to sign in. The 60s cache above
    is also what bounds the write rate.
    """
    if not user.email:
        return user

    # MT-1c / H2 — the ONE place a request binds its tenant
    # (`saas_multitenancy_handover.md` H2: "bind once, centrally, from the
    # authenticated session", never from a header/query/body — R11; the
    # organization_id below came from a DB read keyed on the authenticated
    # email, not from the caller). `tenant_session()` then needs no argument
    # anywhere on the request path. No release here: the gateway's
    # TenantScopeMiddleware opened this request's scope and releases it after
    # the response, so the binding cannot outlive the request even on servers
    # that reuse a task. An unresolved identity binds nothing, and a converted
    # handler then fails closed with TenantUnbound rather than defaulting.
    if identity_cutover_enabled():
        # ── H6 slice 3b — the read cutover (DARK behind IDENTITY_CUTOVER) ──
        # TWO-PHASE resolve, so sign-in survives H3's phase-4 RLS:
        #   1. IDENTITY LEG — `resolve_identity` reads the RLS-EXEMPT
        #      `user_identity ⋈ org_membership` on the UNBOUND session (the
        #      tenant is what it resolves), filtered to an ACTIVE membership.
        #      Under phase-4 the old `app_user` reads returned 0 rows here and
        #      sign-in bricked; the exempt tables do not.
        #   2. BIND the resolved tenant — BEFORE the role leg, so `app_user`
        #      becomes visible to it.
        #   3. ROLE LEG — `resolve_access` reads roles/permissions from
        #      `app_user`, UNCHANGED SQL (RBAC re-key is slice 4). Because a
        #      tenant is now bound, `resolve_access` opens its read through
        #      `tenant_session()` — the ONE GUC seam — so `app.tenant_id` is set
        #      and phase-4 RLS lets it see `app_user`; WITHOUT that the FORCE-RLS
        #      read returns 0 rows and every member is locked out (the P0 the
        #      cutover exists to fix — `bind_tenant` sets only the ContextVar,
        #      never the GUC). It remains the ACCESS authority: a residual shadow
        #      orphan resolves to bind-with-no-access (fail-closed), never a
        #      wrong-admit (§H6).
        user_id, organization_id = await resolve_identity(user.email)
        if organization_id:
            bind_tenant(organization_id)
        access = await resolve_access(
            user.email, legacy_role=user.role.value, record_request=True,
        )
        enriched = user.with_access(
            access, user_id=user_id, organization_id=organization_id
        )
    else:
        # Flag OFF — byte-identical to today: same calls, same order, same SQL
        # (`resolve_access` first, then `resolve_identity`, then bind).
        access = await resolve_access(
            user.email, legacy_role=user.role.value, record_request=True,
        )
        user_id, organization_id = await resolve_identity(user.email)
        enriched = user.with_access(
            access, user_id=user_id, organization_id=organization_id
        )
        if enriched.organization_id:
            bind_tenant(enriched.organization_id)
    # Task 6025: the one fact behind "you are not a member of any organization".
    note_identity(user.email, organization_id)

    # Keep the legacy coarse role consistent with the org model, so a member
    # promoted to `admin` in the members UI immediately passes the
    # require_role(EXECUTIVE) routes that have not migrated to permissions yet.
    #
    # Upgrade-only, deliberately: the Next.js proxy still derives X-User-Role
    # from EXECUTIVE_EMAILS, and an admin listed there who has never signed in
    # has no app_user row to resolve. Letting the DB *downgrade* the header
    # would lock exactly that person out during rollout.
    if enriched.role is not UserRole.EXECUTIVE and access.has("admin:settings:manage"):
        return UserContext(
            email=enriched.email,
            role=UserRole.EXECUTIVE,
            user_id=enriched.user_id,
            organization_id=enriched.organization_id,
            access=access,
        )
    return enriched


async def member_context(email: str) -> UserContext:
    """The ``UserContext`` that a signed-in request for *email* gets.

    For an in-process caller that has ALREADY proved who the member is and
    bound their org: the WhatsApp channel's run (WS-47 WAC-10c), whose org
    comes from the phone's link row and whose ``resolve_identity`` check has
    passed. It is the request path's own resolve (:func:`_resolve_and_bind`),
    so the permissions, the org and the legacy role match a web request.

    ⚠️ Never call it with an email that came from request input. The caller
    must own the identity, as ``get_current_user`` owns it for a request.
    """
    return await _resolve_and_bind(UserContext(email=email, role=UserRole.EMPLOYEE))


def _bind_session_member(email: str | None) -> None:
    """Name the signed-in member on every AI call this request makes.

    🔴 **Measured on production, 2026-09-24.** `POST /tasks/items/{id}/clarify`
    calls the model directly, outside any agent run, so nothing bound the
    member and four Tasks calls reached the meter with no person on them. Every
    route that calls `acb_llm` itself has the same gap, and this is the one
    seam they all pass through.

    ⚠️ **Branch 1a only.** The internal Bearer matched AND the Next.js proxy
    forwarded the email it verified from the session. That is the same trust
    `gateway.routes.agent._session_member` extends, so `member_verified` is
    honest here and the Router may sign the member (H-73). A bare internal
    call names nobody, and binds nothing.

    ⚠️ Scoped to this request's task: contextvars do not leak between
    requests, and an agent run re-binds its own inside `run_context_scope`.
    """
    if email and "@" in email:
        bind_run_context(user=email, member_verified=True)


# ---------------------------------------------------------------------------
# Branch 0 — the signed request of an outside agent (WS-55 EA-3a, EA3-1)
# ---------------------------------------------------------------------------


def _anonymous() -> UserContext:
    """The context every refusal returns. Default-deny then answers 401."""
    return UserContext(email=None, role=UserRole.EMPLOYEE, access=NO_ACCESS)


def _is_agent_request(request: Request) -> bool:
    """True when branch 0 owns this request (spec §10.1, the trigger).

    Any header whose name starts with ``X-Agent-``, or any ``X-Actor-Via``
    value that starts with ``mcp:`` after strip and lower case. Every value
    of a repeated header counts, so a second header cannot hide the first.
    """
    for name in request.headers:
        if name.lower().startswith(agent_signing.AGENT_HEADER_PREFIX):
            return True
    for value in request.headers.getlist(agent_signing.HEADER_ACTOR_VIA):
        if value.strip().lower().startswith(agent_signing.MCP_ACTOR_PREFIX):
            return True
    return False


def _one_header(request: Request, name: str) -> str | None:
    """The value of *name* when the request sends it exactly once."""
    values = request.headers.getlist(name)
    return values[0] if len(values) == 1 else None


#: Refusals that anybody on the internet can cause without a key. They log at
#: info, so a stranger cannot fill the warning log. A refusal after a good
#: signature logs at warning, because only a key holder reaches it. The two
#: write refusals of EA-6a, "method" and "nonce", come before the signature.
_UNSIGNED_REFUSALS = frozenset({
    "disabled", "no_key", "headers", "connection_header", "body", "query",
    "signature", "method", "nonce", "session", "approval", "batch",
})


def _refuse_agent(reason: str, **ids: str) -> UserContext:
    """Log one refusal of branch 0 and answer anonymous. Ids only, no secret."""
    log = _log.info if reason in _UNSIGNED_REFUSALS else _log.warning
    log("auth.agent_refused", reason=reason, **ids)
    return _anonymous()


def _verify_signed_request(
    request: Request, keys: dict[str, str], body: bytes | None, nonce: str | None,
) -> tuple[str, str, str, str | None, str | None, str | None] | str:
    """Step 2 of branch 0: ``(organization, connection, actor stamp,
    session key, approval, batch key)`` of a well-signed, fresh request, or
    the reason to refuse it.

    SW-7 (spec §12.5): ``X-Agent-Session`` is optional. Once and in its
    shape, it is a line of the signed string. Twice, or in another
    shape, it is a refusal. The session key comes ONLY from this signed
    header, never from a body or a query.

    MCP-P1b-2 (AD-6): ``X-Agent-Approval`` is optional too, and only a write
    may carry it. Once and in the shape of a request id, it is the line
    after the session line. Twice, in another shape, or on a GET, it is a
    refusal. The request id comes ONLY from this signed header.

    MCP-G28a (D209): ``X-Agent-Batch`` is optional too, and only a write
    may carry it. Once and in its shape, it is the last line of the signed
    string, after the approval line. Twice, in another shape, or on a GET,
    it is a refusal. The batch key comes ONLY from this signed header. It
    only lowers the CALL count of a bulk call. Each write still counts one
    row (:func:`_claim_write`).

    A GET passes ``b""`` and no *nonce*. A write (EA-6a) passes the body that
    ``_signed_body`` read and the nonce it checked, and both are signed.
    CIV-14b: a write whose body ``_signed_body`` could not give (``None``) is
    the refusal ``body``.
    """
    if body is None:
        return "body"
    # 2. The four headers, once each. The HMAC under a usable `kid`. The time.
    connection_header = _one_header(request, agent_signing.HEADER_CONNECTION)
    timestamp = _one_header(request, agent_signing.HEADER_TIMESTAMP)
    signature = _one_header(request, agent_signing.HEADER_SIGNATURE)
    actor_via = _one_header(request, agent_signing.HEADER_ACTOR_VIA)
    if not connection_header or not timestamp or not signature or not actor_via:
        return "headers"
    organization_id, _, connection_id = connection_header.partition(".")
    if not organization_id or not connection_id:
        return "connection_header"
    sessions = request.headers.getlist(agent_signing.HEADER_SESSION)
    session = sessions[0] if sessions else None
    if len(sessions) > 1 or (
        session is not None and not agent_signing.session_key_is_well_formed(session)
    ):
        return "session"
    approvals = request.headers.getlist(agent_signing.HEADER_APPROVAL)
    approval = approvals[0] if approvals else None
    if len(approvals) > 1 or (approval is not None and (
        nonce is None or not agent_signing.approval_is_well_formed(approval)
    )):
        return "approval"
    batches = request.headers.getlist(agent_signing.HEADER_BATCH)
    batch = batches[0] if batches else None
    if len(batches) > 1 or (batch is not None and (
        nonce is None or not agent_signing.batch_key_is_well_formed(batch)
    )):
        return "batch"
    # A GET has no nonce and a write has one. Anything else never signs.
    if (request.method.upper() == "GET") != (nonce is None):
        return "nonce"
    # A GET has no body, so the body line is the hash of zero bytes. A GET
    # that announces a body is refused rather than read.
    if nonce is None and (
        request.headers.get("content-length", "0").strip() not in ("", "0")
        or "transfer-encoding" in request.headers
    ):
        return "body"
    # The path and the query come from the ASGI scope, never from `request.url`.
    # `request.url` is built with the Host header, and this branch reads no
    # host input (fence: `test_tenant_request_binding.py`). The query parses
    # strictly, and a repeated key is refused: Starlette keeps the LAST value
    # of a key, and the signed string sorts every pair, so a reordered replay
    # would read another value under the same signature.
    pairs = agent_signing.query_pairs(request.scope.get("query_string") or b"")
    if pairs is None:
        return "query"
    canonical = agent_signing.canonical_string(
        timestamp=timestamp,
        organization_id=organization_id,
        connection_id=connection_id,
        actor_via=actor_via,
        method=request.method,
        path=str(request.scope.get("path") or ""),
        query=pairs,
        body=body,
        nonce=nonce,
        session=session,
        approval=approval,
        batch=batch,
    )
    if not agent_signing.verify(signature, canonical, keys):
        return "signature"
    if not agent_signing.timestamp_is_fresh(timestamp):
        return "timestamp"
    return organization_id, connection_id, actor_via, session, approval, batch


async def _read_connection(
    organization_id: str, connection_id: str,
) -> agent_tokens.LiveConnection | None:
    """Step 4 of branch 0: the live connection in the SIGNED organization.

    ``None`` for no live connection and for any other failed read, which is
    a refusal. A database outage (``db_busy.is_db_outage``) raises the ONE
    503 of :func:`_identity_unavailable` instead.
    """
    try:
        return await agent_tokens.read_live_connection(
            organization_id, connection_id,
        )
    except Exception as exc:
        if db_busy.is_db_outage(exc):
            db_busy.mark()
            _log.warning("auth.agent_connection_db_unavailable",
                         error=type(exc).__name__)
            raise _identity_unavailable() from exc
        # Any other failed read is a refusal, not a 500. Ids only in the log.
        _log.exception("auth.agent_connection_read_failed")
        return None


#: The detail of the 503 of a Redis outage on a write (EA3-28).
WRITES_UNAVAILABLE_DETAIL = branded("Metorite could not check this change. Try again.")

#: The details of the two 429 answers of the cap (EA3-30, MCP-G28a). The
#: edge reads them from ``agent_oauth`` to name the counter that refused.
WRITE_CAP_DETAIL = agent_oauth.WRITE_CAP_DETAIL
WRITE_ROW_CAP_DETAIL = agent_oauth.WRITE_ROW_CAP_DETAIL


def _writes_disabled() -> HTTPException:
    """The 403 of a SIGNED write while ``agent_access_writes_enabled`` is off.

    EA-6a fix round 1. Its ``detail`` is ``agent_oauth.WRITES_DISABLED_CODE``,
    and the edge maps that code to a tool error. A 401 here made the edge
    answer the MCP 401, so a client dropped a good token and lost its reads.
    """
    _log.info("auth.agent_refused", reason="writes_disabled")
    return HTTPException(status_code=403, detail=agent_oauth.WRITES_DISABLED_CODE)


async def _count_write(client: tenant_redis.TenantRedis, counter: tenant_redis.TenantKey,
                       cap: int, window: int, amount: int = 1) -> int | None:
    """One ``INCR`` of one counter of the cap by *amount* (EA3-30, MCP-G28a,
    MCP-G28e). The seconds left in the window when the count is over *cap*,
    else ``None``.

    The counter's life starts at its first count of the window. A counter
    whose expire was lost gets one again, so it never pins a connection for
    good. The caller binds the organization of the ROW first.
    """
    count = int(await client.incr(counter, amount))
    if count == amount:
        await client.expire(counter, window)
    if count <= cap:
        return None
    left = int(await client.ttl(counter))
    if left < 0:
        await client.expire(counter, window)
        left = window
    return max(left, 1)


async def _drop_unpaid_batch(client: tenant_redis.TenantRedis, organization_id: str,
                             connection_id: str, batch_key: tenant_redis.TenantKey) -> None:
    """MCP-G28a fix round 1. Best effort: delete a batch key that may hold a
    row whose call was not charged, because the store failed between the
    ``INCR`` of the key and the charge. Then the next row of the key pays
    the call again. The organization of the ROW is bound again, because the
    failure ended the scope of :func:`_claim_write`. A second failure leaves
    the key, logs, and the caller still answers the 503.
    """
    try:
        with tenant_redis.organization_scope(organization_id):
            await client.delete(batch_key)
    except Exception as exc:
        _log.warning("auth.agent_write_batch_kept", error=type(exc).__name__,
                     connection_id=connection_id)


async def _claim_write(
    connection: agent_tokens.LiveConnection, nonce: str, scope: str,
    batch: str | None = None, rows: int = 1,
) -> str | None:
    """Steps 5b to 5d of branch 0, for a write (EA-6a, EA3-28 to EA3-30).

    5b: the connection's scopes hold *scope*, else ``"write_scope"``. The
    scope is ``projects:write`` for a pair of ``MCP_WRITE_ROUTES``, and the
    write scope of the pair's app for a door pair (MCP-P1a, AD-4). Then, in
    the tenant Redis wrapper bound to the ROW's
    organization: 5c ``SET NX EX`` of the nonce, and 5d the two counters of
    the connection. Returns ``"replay"`` when the key already holds
    the nonce. Each string is a refusal (401). Returns ``None`` when the
    write may go on.

    MCP-G28a (D209): 5d has two counters, both per connection and both with
    the window of ``agent_oauth.write_window_s``.

    * The CALL counter (``write_cap``) counts 1 for a write with no *batch*.
      A write with the signed batch key *batch* counts its row in the batch
      key first. Only the first row of the key, and then each
      ``WRITE_ROWS_PER_CALL`` rows more, count a call. So a bulk call of 50
      rows is 1 call, and a key used again never escapes the counter. When
      the call counter refuses, the batch key goes, so the next row of that
      key counts a call again and gets no free pass.
    * Fix round 1: a failure of the store between the ``INCR`` of the batch
      key and the charge of a call that the row was due also drops the key
      (:func:`_drop_unpaid_batch`), before the 503. So the next row of that
      key pays the call again, and a lost ``EXPIRE`` or a lost call ``INCR``
      gives no free rows.
    * The ROW counter (``write_row_cap``) counts 1 for each write that the
      call counter let through, with or without a batch key.
    * MCP-G28e (task 4124): *rows* is what the write costs on the row counter
      (``agent_oauth.rows_of_write``), 1 unless ``agent_write_move_rows`` is
      on. A write of N rows pays N rows, and its calls by the same rule as a
      batch: one call for the first row and one more for each further
      ``WRITE_ROWS_PER_CALL`` rows, of the request or of its batch key. A
      write of 0 rows (the move preview) pays one call and no row.

    Raises the 503 of a Redis outage or of a client that cannot be built
    (``Retry-After: 2``), never a 401 or a 500, and the 429 of the counter
    that refused, with its own detail and the seconds left in its window.
    """
    if scope not in connection.scopes:
        return "write_scope"
    organization_id = connection.organization_id
    connection_id = connection.connection_id
    over: int | None = None
    detail = WRITE_CAP_DETAIL
    # The batch key while it holds a row whose call is not charged yet.
    unpaid: tenant_redis.TenantKey | None = None
    try:
        # Inside the `try` (fix round 1): a client that cannot be built, such
        # as one with a malformed `redis_url`, is the 503, never a 500.
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(organization_id):
            fresh = await client.set(
                tenant_redis.key(agent_signing.NONCE_NAMESPACE, connection_id, nonce),
                "1", nx=True, ex=agent_signing.NONCE_TTL_S,
            )
            if not fresh:
                return "replay"
            # MCP-G20: the live caps and window, read at each write
            # (`AGENT_WRITE_CAP`, `AGENT_WRITE_ROW_CAP`, `AGENT_WRITE_WINDOW_S`).
            window = agent_oauth.write_window_s()
            # MCP-G28e: the rows that decide the calls. A write of 0 rows
            # still pays its first call.
            per_call = agent_oauth.WRITE_ROWS_PER_CALL
            weight = max(rows, 1)
            # The rows of this call before this write, and after it.
            before, after = 0, weight
            if batch is not None:
                batch_key = tenant_redis.key(
                    agent_oauth.WRITE_BATCH_NAMESPACE, connection_id, batch)
                # Fix round 1: from here until the charge, the key may hold a
                # row that has not paid its call. The `except` drops it.
                unpaid = batch_key
                after = int(await client.incr(batch_key, weight))
                if after == weight:
                    await client.expire(batch_key, window)
                before = after - weight
            # One call for the first row and one for each further `per_call`
            # rows: the starts of a block of `per_call` that this write
            # crosses. With 1 row it is the rule of MCP-G28a.
            calls = (after - 1) // per_call - (before - 1) // per_call
            if calls == 0:
                unpaid = None
            else:
                over = await _count_write(
                    client, tenant_redis.key(agent_oauth.WRITE_CAP_NAMESPACE, connection_id),
                    agent_oauth.write_cap(), window, calls)
                if over is not None and unpaid is not None:
                    await client.delete(unpaid)
                unpaid = None
            if over is None and rows > 0:
                over = await _count_write(
                    client, tenant_redis.key(agent_oauth.WRITE_ROW_CAP_NAMESPACE, connection_id),
                    agent_oauth.write_row_cap(), window, rows)
                if over is not None:
                    detail = WRITE_ROW_CAP_DETAIL
    except Exception as exc:
        # Every failure of the store fails closed as the 503: an outage
        # (`tenant_redis.OUTAGE_ERRORS`), and a client that cannot be built.
        # Fix round 1: a batch row that did not pay its call drops its key.
        if unpaid is not None:
            await _drop_unpaid_batch(client, organization_id, connection_id, unpaid)
        _log.warning("auth.agent_write_redis_unavailable", error=type(exc).__name__,
                     connection_id=connection_id)
        raise HTTPException(
            status_code=503, detail=WRITES_UNAVAILABLE_DETAIL,
            headers={"Retry-After": "2"},
        ) from exc
    if over is not None:
        _log.warning("auth.agent_write_cap", connection_id=connection_id,
                     counter="rows" if detail == WRITE_ROW_CAP_DETAIL else "calls")
        raise HTTPException(
            status_code=429, detail=detail,
            headers={"Retry-After": str(over)},
        )
    return None


#: The detail of the 503 of a Redis outage on a door read (MCP-P1a, AD-13).
DOOR_UNAVAILABLE_DETAIL = branded("Metorite could not check this read. Try again.")

#: The detail of the 429 of the door read cap (AD-13).
DOOR_READ_CAP_DETAIL = "Too many reads from this connection. Wait a few minutes."


def _audit_door(
    connection: agent_tokens.LiveConnection, door: app_manifests.DoorOp | None,
    via: str, decision: str, request_id: str | None = None,
) -> None:
    """AD-14: the ONE audit row of a door call, allowed or refused. A call
    that is not a door call (*door* is ``None``) writes none.

    It holds the organization, the connection, the member and the stamp,
    then the app, the op, the class, the request id and the decision of
    branch 0. It holds no body and no argument value. The write is best
    effort, as ``acb_audit.record`` is. *request_id* is the approval that
    the call spends (MCP-P1b-2), and ``None`` for a call with none.
    """
    if door is None:
        return
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(
            actor=f"user:{connection.member_email}",
            action="agent_door_call",
            target=f"app:{door.app.id}.{door.name}",
            payload={
                "organization_id": connection.organization_id,
                "connection_id": connection.connection_id,
                "member": connection.member_email,
                "via": via,
                "app": door.app.id,
                "op": door.name,
                "class": door.route.cls,
                "request_id": request_id,
                "decision": decision,
                # BR-7b (core_brief.md §8.2): the app scope that the door
                # checks. The close-out names it on an allowed call.
                "policy": door.scope,
            },
            organization_id=connection.organization_id,
        ))
    except Exception as exc:  # a lost audit row never refuses the call
        _log.warning("auth.agent_door_audit_failed", error=type(exc).__name__,
                     connection_id=connection.connection_id)


async def _claim_door_read(connection: agent_tokens.LiveConnection) -> int | None:
    """AD-13: count one door read of the connection, in the tenant Redis
    wrapper bound to the ROW's organization. The seconds left in the window
    when the read is over the cap, else ``None``. Every failure of the store
    raises the 503, never a 401 or a 500."""
    organization_id = connection.organization_id
    connection_id = connection.connection_id
    over: int | None = None
    try:
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(organization_id):
            counter = tenant_redis.key(agent_oauth.DOOR_READ_NAMESPACE, connection_id)
            count = int(await client.incr(counter))
            if count == 1:
                await client.expire(counter, agent_oauth.DOOR_READ_WINDOW_S)
            if count > agent_oauth.DOOR_READ_CAP:
                left = int(await client.ttl(counter))
                if left < 0:
                    await client.expire(counter, agent_oauth.DOOR_READ_WINDOW_S)
                    left = agent_oauth.DOOR_READ_WINDOW_S
                over = max(left, 1)
    except Exception as exc:
        _log.warning("auth.agent_door_redis_unavailable", error=type(exc).__name__,
                     connection_id=connection_id)
        raise HTTPException(
            status_code=503, detail=DOOR_UNAVAILABLE_DETAIL,
            headers={"Retry-After": "2"},
        ) from exc
    return over


def _box_only(code: str) -> HTTPException:
    """SW-77a. The coded 403 of a box pair from a caller that is not a box
    with the runner scope (``box_only``), or of another pair from a runner
    connection (``box_runner_only``). Never a 401, so the client keeps its
    token."""
    _log.info("auth.agent_refused", reason=code)
    return HTTPException(status_code=403, detail=code)


async def _claim_call(
    connection: agent_tokens.LiveConnection, door: app_manifests.DoorOp | None,
    nonce: str | None, via: str, pair: tuple[str, str | None],
    *, approval: tuple[str, str | None] | None = None, batch: str | None = None,
    rows: int = 1,
) -> str | None:
    """Steps 5a to 5e of branch 0: :func:`_door_gate` for a door pair, else
    :func:`_claim_write` for a write of ``MCP_WRITE_ROUTES``. A read of
    ``MCP_ROUTES`` needs neither. A refusal reason (401), or ``None``.

    STU-ONE-5 (``ai_studio.md`` §6.5 rule 11): each pair of
    ``agent_oauth.STUDIO_ROUTES``, a read too, needs ``studio:write`` on the
    connection row, else ``"write_scope"``. A write of those pairs needs it
    IN PLACE of ``projects:write``. STU-MCP S1 (§6.9): the publish pair needs
    ``studio:release`` in its place (``agent_oauth.studio_scope_of``).

    A write of ``MCP_WRITE_ROUTES`` needs ``projects:write``. The ask of
    ``app_write`` (MCP-P1b-2, AD-4) needs any ``<app>:write`` of an app that
    the door serves (``agent_oauth.request_write_scope``), and the route
    checks the app of its path.

    MCP-P1b-2 (AD-6): only a door write that waits for the member may carry
    an *approval*, and only one whose digest :func:`_approval_of` could
    form. Any other approval is ``"approval"``, with its audit row for a door
    pair, so no approval reaches a route that does not spend it.

    MCP-G28a (D209): only a write of ``MCP_WRITE_ROUTES`` passes the signed
    batch key on. A door write never takes one, so it always counts 1 call
    and 1 row, the stricter count.

    SW-77a (Q18), branch 0 of the box pairs. A pair of
    ``agent_oauth.BOX_WRITE_ROUTES`` needs a connection of credential ``box``
    whose row holds the box scope of the pair, else the coded 403
    :func:`_box_only`. Then the nonce and the cap of :func:`_claim_write`,
    with that scope in place of ``projects:write``. A connection whose row
    holds a box scope reaches no other pair: the coded 403
    ``box_runner_only``. The credential and the scopes come from the
    connection row, never from the request.

    FORGE-W12a: a pair of ``agent_oauth.BOX_READ_ROUTES`` takes the same
    lock, and then no nonce and no cap. Any other connection gets the coded
    403 ``box_only``."""
    if approval is not None and (door is None or door.asks == "never"
                                 or approval[1] is None):
        _audit_door(connection, door, via, "approval", approval[0])
        return "approval"
    template = pair[1]
    # FORGE-W12a: a box READ pair (`agent_oauth.BOX_READ_ROUTES`). The same
    # credential and scope lock as a box write, and then no nonce and no cap.
    box_read = (agent_oauth.BOX_READ_ROUTES.get((pair[0], template))
                if template is not None else None)
    if box_read is not None:
        if (connection.credential != agent_oauth.BOX_CREDENTIAL
                or box_read not in connection.scopes):
            raise _box_only(agent_oauth.BOX_ONLY_CODE)
        return "method" if nonce is not None or batch is not None else None
    box_scope = (agent_oauth.BOX_WRITE_ROUTES.get((pair[0], template))
                 if template is not None else None)
    if box_scope is not None:
        if (connection.credential != agent_oauth.BOX_CREDENTIAL
                or box_scope not in connection.scopes):
            raise _box_only(agent_oauth.BOX_ONLY_CODE)
        if nonce is None or batch is not None:
            return "method"
        return await _claim_write(connection, nonce, box_scope)
    if agent_oauth.box_scopes_in(connection.scopes):
        raise _box_only(agent_oauth.BOX_RUNNER_ONLY_CODE)
    if door is not None:
        return await _door_gate(connection, door, nonce, via, approval)
    studio = agent_oauth.studio_scope_of(pair)
    if studio is not None and studio not in connection.scopes:
        # STU-ONE-5: each pair of the Studio folder tools, a read too.
        return "write_scope"
    if nonce is not None:
        scope: str | None = agent_oauth.PROJECTS_WRITE
        if pair == agent_oauth.REQUEST_ASK_ROUTE:
            scope = agent_oauth.request_write_scope(connection.scopes)
        elif studio is not None:
            scope = studio
        if scope is None:
            return "write_scope"
        return await _claim_write(connection, nonce, scope, batch, rows)
    return None


def _approval_of(
    connection_id: str, approval_id: str | None, method: str, template: str | None,
    path: str, query: str | bytes, body: bytes, if_match: list[str],
) -> tuple[str, str | None] | None:
    """The approval of a call and the digest of the call (MCP-P1b-2,
    AD-17): ``(request id, digest)``, or ``None`` for a call with no
    approval. The digest is ``None`` when branch 0 must refuse the call.

    The parts are the method, the matched template, the signed path and
    query, the hash of the signed body, the ONE ``If-Match`` that the route
    reads, and the binding of the ROW's connection. Two ``If-Match`` headers,
    or a part that cannot form one line of the digest, give no digest.
    """
    if approval_id is None:
        return None
    pairs = agent_signing.query_pairs(query)
    if len(if_match) > 1 or not template or pairs is None:
        return approval_id, None
    try:
        return approval_id, app_requests.digest_of(
            binding=app_requests.mcp_binding(connection_id),
            method=method, template=template, path=path, query=pairs,
            body_sha256=hashlib.sha256(body).hexdigest(),
            if_match=if_match[0] if if_match else None,
        )
    except ValueError:
        return approval_id, None


#: MCP-P1b-2 (AD-6). Each class of a refused spend, with its status and its
#: code. A request that waits for the member, or that this member, app and
#: connection do not hold, has no approval to spend.
_SPEND_REFUSALS: dict[str, tuple[int, str]] = {
    "mismatch": (409, agent_oauth.APPROVAL_MISMATCH_CODE),
    "declined": (409, agent_oauth.APPROVAL_USED_CODE),
    "spent": (409, agent_oauth.APPROVAL_USED_CODE),
    "expired": (409, agent_oauth.APPROVAL_USED_CODE),
    "awaiting": (403, agent_oauth.APPROVAL_REQUIRED_CODE),
    "not_found": (403, agent_oauth.APPROVAL_REQUIRED_CODE),
    # Task 5267: the connection died after step 4 read it. The 401 of a
    # dead connection, as branch 0 answers it.
    "signed_out": (401, "Authentication required"),
}


async def _spend_approval(
    connection: agent_tokens.LiveConnection, door: app_manifests.DoorOp,
    approval: tuple[str, str | None], via: str,
) -> None:
    """Step 5e of branch 0 (MCP-P1b-2, AD-6): spend the approval once.

    *approval* is the signed request id and the digest of THIS call
    (:func:`_approval_of`). ``acb_auth.app_requests.spend`` is the ONE
    spend: one ``UPDATE ... RETURNING`` whose WHERE holds the org, the app,
    the member, the connection, the whole binding, the decision, the expiry
    and the digest, so two calls that race get one winner. It runs in a
    tenant session of the ROW's organization, and it commits before the
    route runs. So a route that refuses the call after the spend changes
    nothing, and the request stays spent (§19.12).

    A refused spend changes nothing. It answers 409 ``approval_mismatch``
    for another call (the request stays approved), 409 ``approval_used`` for
    a spent, declined or expired request, and 403 ``approval_required`` for
    a request with no decision or one that this member, app and connection
    do not hold. Task 5267: a connection that step 4 read live, and that a
    revoke or an expiry killed before the spend, answers the 401 of a dead
    connection (``signed_out``). Each refusal writes its audit row. A failure of the
    database is the ONE 503 of :func:`_identity_unavailable`, never a 401.
    """
    from acb_common.db import tenant_session

    # `_claim_call` refused an approval with no digest. An empty digest
    # matches no request, so this line cannot open a spend.
    request_id, digest = approval[0], approval[1] or ""
    binding = app_requests.mcp_binding(connection.connection_id)
    spent: app_requests.Spent | None = None
    why = "not_found"
    try:
        async with tenant_session(connection.organization_id) as db:
            spent = await app_requests.spend(
                db, org=connection.organization_id, request_id=request_id,
                app=door.app.id, member=connection.member_email, binding=binding,
                digest=digest)
            if spent is None:
                why = await app_requests.classify_refusal(
                    db, org=connection.organization_id, request_id=request_id,
                    app=door.app.id, member=connection.member_email, binding=binding,
                    digest=digest)
    except Exception as exc:
        if db_busy.is_db_outage(exc):
            db_busy.mark()
        _log.warning("auth.agent_spend_failed", error=type(exc).__name__,
                     connection_id=connection.connection_id)
        _audit_door(connection, door, via, "unavailable", request_id)
        raise _identity_unavailable() from exc
    if spent is not None:
        _log.info("auth.agent_approval_spent", request_id=request_id,
                  connection_id=connection.connection_id)
        return
    status, code = _SPEND_REFUSALS.get(why, (403, agent_oauth.APPROVAL_REQUIRED_CODE))
    # The audit row names the refusal. A 401 detail is not a decision code.
    _audit_door(connection, door, via, why if status == 401 else code, request_id)
    _log.info("auth.agent_refused", reason=why if status == 401 else code, why=why,
              connection_id=connection.connection_id)
    raise HTTPException(status_code=status, detail=code)


async def _door_gate(
    connection: agent_tokens.LiveConnection, door: app_manifests.DoorOp,
    nonce: str | None, via: str, approval: tuple[str, str | None] | None = None,
) -> str | None:
    """Step 5a of branch 0, for a door pair (MCP-P1a, spec §19.5 to §19.7).

    In order, after the connection and the stamp passed:

    0. A write while the writes flag is off gets the coded 403 of
       :func:`_writes_disabled`, as step 3b gives a write of
       ``MCP_WRITE_ROUTES``. It runs here, so the refusal has a connection
       for its audit row.
    1. The door flag names the app, else the coded 403 ``app_off``.
    2. AD-18: a write of class B or C that is not a proposal needs the
       member's approval. A call with no *approval* gets the coded 403
       ``approval_required``, whatever the scope. :func:`_claim_call`
       already refused an approval on a call that asks nothing.
    3. AD-4: the connection holds the app scope of the op, ``<app>:read`` for
       a read and ``<app>:write`` for a change, else ``"door_scope"`` (401).
    4. AD-13: a read counts under the door read cap (429). A write takes the
       nonce and the write cap of :func:`_claim_write`, with the app's write
       scope. So the ask and the spend of one change count as two writes.
    5. MCP-P1b-2 (AD-6): the spend of *approval* (:func:`_spend_approval`),
       last, so a refused call spends nothing.

    Returns a refusal reason, or ``None`` when the call may go on. Each
    refusal writes its audit row (:func:`_audit_door`) before it returns or
    raises. The caller writes the row of an allowed call at the end.
    """
    request_id = approval[0] if approval is not None else None
    if nonce is not None and not agent_oauth.writes_enabled():
        _audit_door(connection, door, via, agent_oauth.WRITES_DISABLED_CODE, request_id)
        raise _writes_disabled()
    if not agent_oauth.door_serves(door.app.id):
        _audit_door(connection, door, via, agent_oauth.APP_OFF_CODE, request_id)
        _log.info("auth.agent_refused", reason=agent_oauth.APP_OFF_CODE)
        raise HTTPException(status_code=403, detail=agent_oauth.APP_OFF_CODE)
    if door.asks != "never" and approval is None:
        _audit_door(connection, door, via, agent_oauth.APPROVAL_REQUIRED_CODE)
        _log.info("auth.agent_refused", reason=agent_oauth.APPROVAL_REQUIRED_CODE)
        raise HTTPException(status_code=403, detail=agent_oauth.APPROVAL_REQUIRED_CODE)
    if not agent_oauth.scope_holds(connection.scopes, door.scope):
        _audit_door(connection, door, via, "door_scope", request_id)
        return "door_scope"
    over: int | None = None
    refused: str | None = None
    try:
        if nonce is None:
            over = await _claim_door_read(connection)
        else:
            refused = await _claim_write(connection, nonce, door.scope)
    except HTTPException as exc:
        _audit_door(connection, door, via,
                    "write_cap" if exc.status_code == 429 else "unavailable", request_id)
        raise
    if over is not None:
        _audit_door(connection, door, via, "read_cap")
        _log.warning("auth.agent_door_read_cap", connection_id=connection.connection_id)
        raise HTTPException(
            status_code=429, detail=DOOR_READ_CAP_DETAIL,
            headers={"Retry-After": str(over)},
        )
    if refused is not None:
        _audit_door(connection, door, via, refused, request_id)
        return refused
    if approval is not None:
        await _spend_approval(connection, door, approval, via)
    return None


async def _signed_body(request: Request) -> bytes | None:
    """The body bytes that the signature of a write covers, or ``None``.

    EA-6a: the ONE reader of the body in branch 0. A JSON route reads its body
    with ``request.body()``, which keeps the bytes. CIV-14b: a form route
    parses a multipart body BEFORE any dependency runs, so the stream is gone
    here. For the upload of ``upload_task_image``, the gateway wrapper
    ``AgentUploadBody`` puts the whole body in the scope, as ``bytes``, under
    the key ``agent_signing.SIGNED_BODY_SCOPE_KEY``, and this reads it. A
    client cannot set a scope key. A consumed stream with no copy gives
    ``None``, and :func:`_verify_signed_request` refuses it as ``body``.
    """
    kept = request.scope.get("acb.agent_signed_body")
    if isinstance(kept, bytes):
        return kept
    try:
        return await request.body()
    except RuntimeError:  # "Stream consumed": a form route with no copy
        return None



async def _agent_user(request: Request) -> UserContext:
    """Branch 0 of :func:`get_current_user`: the seven steps of spec §10.1.

    Every failed step answers the anonymous context, so default-deny answers
    401. It NEVER falls through to branch 1a, 1b or 2: a request that
    triggered branch 0 is decided here, whatever bearer or ``X-User-Email``
    it also carries. The member comes ONLY from the connection row.

    The order differs from the numbering of §10.1 on purpose: the stamp and
    both organization checks run BEFORE the member resolve, so a refused
    request never binds a tenant.

    A write (EA-6a, EA3-28 to EA3-30) is a method other than GET. It needs a
    pair of ``MCP_WRITE_ROUTES`` and a well-formed nonce before its body is
    read and signed. After the signature, the writes flag: off answers the
    coded 403 of :func:`_writes_disabled`. Then ``projects:write`` on the
    connection, a fresh nonce and room under the cap before the resolve. A
    Redis outage answers 503 and the cap answers 429 (:func:`_claim_write`).

    The app door (MCP-P1a, spec §19). A pair that a door op of the manifests
    reaches is a door pair (``agent_oauth.door_route``, AD-3). It passes the
    method and route steps in place of ``MCP_ROUTES``. After the stamp,
    :func:`_door_gate` checks the writes flag of a door write, the door flag,
    the refusal of AD-18, the app scope (AD-4) and the read or write cap
    (AD-13). Each door call that reaches a live connection writes ONE audit
    row (AD-14): the stamp check and the gate write a refusal, the seat check
    its own, and the end writes ``allowed``.

    The spend (MCP-P1b-2, AD-6). A door write that waits for the member
    carries the signed ``X-Agent-Approval``. Branch 0 computes the digest of
    the call (:func:`_approval_of`), and the gate spends the request
    once, last, in place of the blanket refusal of AD-18
    (:func:`_spend_approval`). A call with no approval still gets the 403
    ``approval_required``.

    ⚠️ A database outage is not a refusal. It answers the ONE 503 of
    :func:`_identity_unavailable`, with ``Retry-After: 2``, and it never
    falls through to another branch. A 401 there would make an MCP client
    drop a good token and sign in again.

    * Step 4, the connection read: ``db_busy.is_db_outage``. Every other
      failed read is a refusal.
    * Step 6, the member resolve: a pool or connect timeout raises in
      ``acb_auth.access`` (:class:`IdentityUnavailable`). Any other failed
      identity read is recorded by ``access.identity_read_failed()``, the
      same flag ``gateway.main`` reads to answer 503 for an unbound tenant.
      A role read that failed with an outage (``db_busy.is_db_outage``) is
      recorded by ``access.role_read_failed()``, which only branch 0 reads.
      When the seat check would refuse and either flag is set, branch 0
      answers the 503, not the 401.
    """
    # 1. The flag is on, and a usable key is set.
    if not agent_oauth.enabled():
        return _refuse_agent("disabled")
    keys = agent_signing.usable_keys()
    if not keys:
        return _refuse_agent("no_key")

    # The pair of the method and the matched route template. The template
    # comes from `_matched_template`, which has no URL fallback. With no
    # matched route it is None, and no pair holds None.
    method = request.method.upper()
    pair = (method, _matched_template(request))
    # MCP-P1a: the door op of the pair, from the manifests, or None (AD-3).
    door = agent_oauth.door_route(pair)

    # 2a. A write (EA-6a, EA3-28). BEFORE the body is read: a pair of
    # MCP_WRITE_ROUTES or a door pair, and a well-formed nonce. Then the
    # body, which the signature covers. A GET reads no body.
    body = b""
    nonce = None
    if method != "GET":
        if pair not in agent_oauth.MCP_WRITE_ROUTES and door is None:
            return _refuse_agent("method")
        nonce = _one_header(request, agent_signing.HEADER_NONCE)
        if not agent_signing.nonce_is_well_formed(nonce):
            return _refuse_agent("nonce")
        body = await _signed_body(request)

    # 2. The four headers, once each. The HMAC under a usable `kid`. The time.
    signed = _verify_signed_request(request, keys, body, nonce)
    if isinstance(signed, str):
        return _refuse_agent(signed)
    organization_id, connection_id, actor_via, session, approval_id, batch = signed

    # 3. The matched route template is in MCP_ROUTES, or it is a door pair.
    if pair not in agent_oauth.MCP_ROUTES and door is None:
        return _refuse_agent("route")

    # 3b. A signed write while the writes flag is off (EA3-29, fix round 1):
    # the coded 403, never the 401, so the edge keeps the client's token.
    # After the signature, so only a key holder learns the flag's state. A
    # door write meets the same check first in `_door_gate`, after the
    # connection and the stamp, so that it writes its audit row (AD-14).
    if nonce is not None and door is None and not agent_oauth.writes_enabled():
        raise _writes_disabled()

    # 4. The live connection, read in the SIGNED organization.
    connection = await _read_connection(organization_id, connection_id)
    if connection is None or not connection.member_email:
        return _refuse_agent("connection")
    ids = {"connection_id": connection.connection_id}
    # The organization is the one the ROW holds (the read selects it). The
    # signed one must equal it. The read also filters on it, so this check
    # holds even for a read that runs as a role which bypasses RLS and lost
    # its predicate (R8: test_mcp_edge_authority.py).
    if connection.organization_id != organization_id:
        return _refuse_agent("connection_org", **ids)

    # 5. Checked before the resolve, so a bad stamp binds no tenant. The stamp
    # is the one the connection's origin and client id give (EA-13a), and it
    # has the stamp's shape. When the row's client id gives a slug, its legacy
    # host stamp `mcp:<host>` gets the 401 too (H-356 closed the window of
    # EA-13a fix round 1).
    expected_via = agent_oauth.actor_via_for(
        connection.client_origin, client_id=connection.client_id,
        # EA-19b: a box connection stamps `mcp:box:<slug>-<8 hex>`.
        credential=connection.credential,
        connection_id=connection.connection_id,
        client_name=connection.client_name,
    )
    if (
        not connection.client_origin
        or actor_via != expected_via
        or not agent_oauth.ACTOR_VIA_PATTERN.fullmatch(expected_via)
    ):
        # AD-14: a refused door call writes its row too. The row holds the
        # row's own stamp, never the header value.
        _audit_door(connection, door, expected_via, "actor_via", approval_id)
        return _refuse_agent("actor_via", **ids)

    # 5a'. MCP-P1b-2 (AD-6, AD-17): the approval of THIS call and its digest,
    # for the spend, or None. The parts are the signed path, query and body,
    # the matched template, the ONE `If-Match` that the route reads, and the
    # ROW's connection.
    approval = _approval_of(
        connection.connection_id, approval_id, method, pair[1],
        str(request.scope.get("path") or ""), request.scope.get("query_string") or b"",
        body, request.headers.getlist("if-match"),
    )

    # 5a, a door pair (MCP-P1a): the door flag, AD-18, the app scope, the
    # caps and, last, the spend of an approval (MCP-P1b-2), in `_door_gate`.
    # 5b to 5d, a write of MCP_WRITE_ROUTES: its write scope (EA3-29), a
    # fresh nonce (EA3-28) and room under the cap (EA3-30). They run before
    # the resolve, so a refused call binds no tenant. MCP-G28a: the signed
    # batch key of a bulk call counts the call once, and each write still
    # counts its row.
    refused = await _claim_call(connection, door, nonce, expected_via, pair,
                                 approval=approval, batch=batch,
                                 rows=agent_oauth.rows_of_write(pair, body))
    if refused is not None:
        return _refuse_agent(refused, **ids)

    # 6. The member from the ROW, never from a header. Resolved as a request.
    resolved = await _with_resolved_access(
        UserContext(email=connection.member_email, role=UserRole.EMPLOYEE)
    )

    # 7. The seat: the member's organization is the row's, and active.
    if (
        resolved.organization_id != connection.organization_id
        or not resolved.access.is_active
    ):
        # `_with_resolved_access` may have bound the member's tenant. A refused
        # request keeps none.
        clear_tenant()
        outage = identity_read_failed() or role_read_failed()
        _audit_door(connection, door, expected_via, "unavailable" if outage else "seat",
                    approval_id)
        if outage:
            # The database refused a read: an outage, not "no seat".
            db_busy.mark()
            raise _identity_unavailable()
        return _refuse_agent("seat", **ids)

    # The audit row of an allowed door call (AD-14), with the request id of
    # the approval that it spent (MCP-P1b-2).
    _audit_door(connection, door, expected_via, "allowed", approval_id)
    # Attach the scope LAST. No `_bind_session_member`: no route in
    # MCP_ROUTES and no door op calls a model (AD-11).
    return dataclasses.replace(
        resolved,
        agent=AgentScope(
            connection_id=connection.connection_id,
            scopes=connection.scopes,
            pinned_projects=connection.pinned_projects,
            include_personal=connection.include_personal,
            left_out_projects=connection.left_out_projects,
            client_origin=connection.client_origin,
            actor_via=expected_via,
            session_key=session,
        ),
    )


# ---------------------------------------------------------------------------
# The sandbox sibling of branch 0 (SBX-2, agent_sandbox.md §12.2)
# ---------------------------------------------------------------------------

#: The body of each 401 of the sandbox door. It is the text of the default
#: deny, so the 401 cases are alike and a stranger learns nothing.
SANDBOX_UNAUTHENTICATED_DETAIL = "Authentication required"

#: Refusals that anybody on the network can cause with no live capability.
#: They log at info. A refusal after a live row logs at warning.
_SANDBOX_UNSIGNED_REFUSALS = frozenset({"disabled", "headers", "credential", "capability"})


def _refuse_sandbox(
    status: int, code: str, capability: sandbox_capabilities.Capability | None,
    method: str, template: str | None,
) -> HTTPException:
    """Log one refusal of the sandbox door and give its exception (decision
    8). A 401 has the text of the default deny. Every other refusal has its
    fixed code. The line holds ids only: no token, hash or header value."""
    sandbox_capabilities.log_door_call(
        status=status, code=code, method=method, template=template,
        org=capability.organization_id if capability is not None else "",
        run_id=capability.run_id if capability is not None else "",
        phase=capability.phase if capability is not None else "",
        warn=code not in _SANDBOX_UNSIGNED_REFUSALS,
    )
    detail = SANDBOX_UNAUTHENTICATED_DETAIL if status == 401 else code
    return HTTPException(status_code=status, detail=detail)


async def _read_capability(
    raw: str, method: str, template: str | None,
) -> sandbox_capabilities.Capability | None:
    """Step 3 of the sandbox door: the live row of the header value.

    ``None`` for no live row and for any other failed read, which is a
    refusal. A database outage (``db_busy.is_db_outage``) raises the ONE 503
    of :func:`_identity_unavailable` instead. The log names the class of the
    error only, because a database error can print its bound values, and
    one of them is the hash.
    """
    try:
        return await sandbox_capabilities.lookup(raw)
    except Exception as exc:
        if db_busy.is_db_outage(exc):
            db_busy.mark()
            sandbox_capabilities.log_door_call(
                status=503, code="unavailable", method=method, template=template, warn=True)
            raise _identity_unavailable() from None
        _log.warning("sandbox.capability_read_failed", error=type(exc).__name__)
        return None


async def _claim_sandbox_call(
    capability: sandbox_capabilities.Capability, method: str, template: str | None,
) -> int:
    """Step 9 of the sandbox door: count one call of the capability, in the
    tenant Redis wrapper bound to the ROW's organization. The count after
    this call (``call_n``).

    The key is the token hash under ``sandbox_door_calls``. Its life is the
    time to ``expires_at`` from the database clock, plus 60 seconds, set in
    the MULTI block of the INCR, so no counter lives without an end. Every
    failure of the store raises the 503 (fail closed), never a 401 or a 500.
    Call 601 and later raise the 429 with ``Retry-After``.
    """
    org, run_id, phase = capability.organization_id, capability.run_id, capability.phase
    try:
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(capability.organization_id):
            counter = tenant_redis.key(
                sandbox_capabilities.CALLS_NAMESPACE, capability.token_sha256)
            pipe = client.pipeline(transaction=True)
            pipe.incr(counter)
            pipe.expire(counter, capability.seconds_left + sandbox_capabilities.CALLS_GRACE_S)
            replies = await pipe.execute()
            count = int(replies[0])
    except Exception as exc:
        _log.warning("sandbox.door_redis_unavailable", error=type(exc).__name__)
        sandbox_capabilities.log_door_call(
            status=503, code="unavailable", method=method, template=template, warn=True,
            org=org, run_id=run_id, phase=phase)
        raise HTTPException(
            status_code=503, detail=DOOR_UNAVAILABLE_DETAIL,
            headers={"Retry-After": "2"},
        ) from None
    if count > sandbox_capabilities.CALL_CAP:
        sandbox_capabilities.log_door_call(
            status=429, code=sandbox_capabilities.CALL_CAP_CODE, method=method,
            template=template, call_n=count, warn=True, org=org, run_id=run_id, phase=phase)
        raise HTTPException(
            status_code=429, detail=sandbox_capabilities.CALL_CAP_CODE,
            headers={"Retry-After": str(max(capability.seconds_left, 1))},
        )
    return count


def _sandbox_gate(
    capability: sandbox_capabilities.Capability, method: str, template: str | None,
    query: bytes | str, *, ticketed: bool = False,
) -> None:
    """Steps 5 to 8 of the sandbox door, after a live row. Each refusal
    raises its fixed code (decision 8). It sees the method, the matched
    template and the raw query, never the request.

    SBX-3a (§12.5 decision 4). Step 5 admits two more cases. The batch pair
    (``app_manifests.SANDBOX_BATCH_PAIR``) skips steps 6 to 8, because the
    batch handler checks each of its rows. A request with a live ticket
    (*ticketed*) passes step 5. Its step 6 is ``SANDBOX_WRITE_ROUTES``, and
    its step 7 is the write scope of the pair's app.

    SBX-2d (§12.2, the slice SBX-2d). Step 5 admits a POST read with no
    ticket only for a pair of the hand-held set
    ``app_manifests.SANDBOX_POST_READ_PAIRS``. That pair is 404
    ``sandbox_route_unknown`` unless ``SANDBOX_DOOR_API_ORGS`` holds the
    ROW's organization. Steps 6 to 8 then run as for a GET read.
    """
    # 5. Reads only, the batch pair, a POST read of the hand-held set, or one
    # approved write.
    if not ticketed and (method, template) == app_manifests.SANDBOX_BATCH_PAIR:
        return
    post_read = not ticketed and (method, template) in app_manifests.SANDBOX_POST_READ_PAIRS
    if method != "GET" and not ticketed and not post_read:
        raise _refuse_sandbox(403, sandbox_capabilities.READ_ONLY, capability, method,
                              template)
    if post_read and not sandbox_door_api_allowed(capability.organization_id):
        raise _refuse_sandbox(404, sandbox_capabilities.ROUTE_UNKNOWN, capability, method,
                              template)
    # 6. The pair is on the allowlist of the manifests.
    if ticketed:
        needed = app_manifests.sandbox_write_scope((method, template))
        held = capability.write_scopes
    else:
        needed = app_manifests.sandbox_scope((method, template))
        held = capability.read_scopes
    if needed is None:
        if app_manifests.sandbox_excluded((method, template)):
            raise _refuse_sandbox(403, sandbox_capabilities.ROUTE_EXCLUDED, capability,
                                  method, template)
        raise _refuse_sandbox(404, sandbox_capabilities.ROUTE_UNKNOWN, capability, method,
                              template)
    # 7. The read scope, or for a ticket the write scope, of the pair's app.
    if not agent_oauth.scope_holds(held, needed):
        raise _refuse_sandbox(403, sandbox_capabilities.SCOPE, capability, method, template)
    # 8. The query, with no repeated key, and the page cap.
    pairs = agent_signing.query_pairs(query)
    if pairs is None:
        raise _refuse_sandbox(422, sandbox_capabilities.BAD_QUERY, capability, method,
                              template)
    if not sandbox_capabilities.page_within_cap(pairs):
        raise _refuse_sandbox(422, sandbox_capabilities.PAGE_CAP_CODE, capability, method,
                              template)


async def _take_sandbox_ticket(
    capability: sandbox_capabilities.Capability, ticket: str, method: str,
    template: str | None, path: object, query: bytes | str, body: bytes | None,
) -> str:
    """Step 4b of the sandbox door (SBX-3a, §12.5 decision 4): take the
    ticket once, and give its stamp.

    ``GETDEL`` in the tenant Redis wrapper bound to the ROW's organization.
    A miss, a second use, a ticket of another capability and a ticket of
    another wire (method, path, query or body hash) raise 403
    ``sandbox_ticket``. A fault of the store raises the 503, as the call cap
    does. No tenant is bound yet, so a refusal leaves none. The line holds
    no ticket, no hash and no body.
    """
    org, run_id, phase = capability.organization_id, capability.run_id, capability.phase
    try:
        stamp = await sandbox_capabilities.take_ticket(
            capability, ticket, method=method, path=path, query=query, body=body)
    except Exception as exc:
        _log.warning("sandbox.door_redis_unavailable", error=type(exc).__name__)
        sandbox_capabilities.log_door_call(
            status=503, code="unavailable", method=method, template=template, warn=True,
            org=org, run_id=run_id, phase=phase)
        raise HTTPException(
            status_code=503, detail=DOOR_UNAVAILABLE_DETAIL,
            headers={"Retry-After": "2"},
        ) from None
    if stamp is None:
        raise _refuse_sandbox(403, sandbox_capabilities.TICKET, capability, method, template)
    return stamp


def _is_sandbox_request(request: Request) -> bool:
    """True when the sandbox sibling owns this request (§12.2 decision 3).

    Any header whose name starts with ``X-Sandbox-``, in any case. Every
    name of a repeated header counts, so a second header cannot hide the
    first.
    """
    for name in request.headers:  # noqa: SIM110 - the scan reads this loop shape
        if name.lower().startswith("x-sandbox-"):
            return True
    return False


async def _sandbox_user(request: Request) -> UserContext:
    """The sandbox sibling of branch 0 (SBX-2, ``agent_sandbox.md`` §12.2).

    It decides each request that triggers it, and it NEVER falls through to
    branch 0, 1a, 1b or 2. The member and the organization come ONLY from
    the row of ``sandbox_capabilities``. Each refusal RAISES its
    ``HTTPException``: it never returns the anonymous context, so a request
    with a capability never reaches a template of the ``public`` list of
    :func:`require_authenticated`.

    The steps, in order. No step before step 10 binds a tenant, so a refused
    request leaves no tenant bound.

    1. ``SANDBOX_DOOR_ORGS`` is not empty, else 401 with no database read and
       no Redis call.
    2. One ``X-Sandbox-Capability`` in its shape, at most one
       ``X-Sandbox-Ticket`` in its shape (SBX-3a), no other ``X-Sandbox-``
       header, and no second credential: no ``Authorization``,
       ``X-User-Email``, ``X-User-Role``, ``X-Actor-Via`` or ``X-Agent-``
       header. A GET carries no ticket. Else 401.
    3. A live row (:func:`_read_capability`). Else 401, or the 503 of an
       outage.
    4. The flag names the row's organization, or holds ``*``. Else 401.
    4b. SBX-3a: with a ticket, the body through :func:`_signed_body` (the one
       body reader), and the ticket taken once
       (:func:`_take_sandbox_ticket`). Else 403 ``sandbox_ticket``.
    5. The method is GET, or the pair is the batch pair, or a ticket was
       taken, or the pair is in ``SANDBOX_POST_READ_PAIRS`` (SBX-2d). Else
       403 ``sandbox_read_only``. The batch pair skips steps 6 to 8. A POST
       read pair is 404 ``sandbox_route_unknown`` unless
       ``SANDBOX_DOOR_API_ORGS`` holds the ROW's organization.
    6. The pair is in ``SANDBOX_ROUTES`` or ``SANDBOX_POST_READ_PAIRS``, or
       with a ticket in ``SANDBOX_WRITE_ROUTES``. A class X row of ``SANDBOX_APPS`` gets 403
       ``sandbox_route_excluded``, and any other pair 404
       ``sandbox_route_unknown``.
    7. The row's read scopes, or with a ticket its write scopes, hold the
       scope of the pair's app. Else 403 ``sandbox_scope``.
    8. The query parses with no repeated key, else 422 ``sandbox_bad_query``.
       Each page key holds 100 or less, else 422 ``sandbox_page_cap``.
    9. The call cap (:func:`_claim_sandbox_call`): 429 past 600, 503 when
       Redis is down.
    10. The member of the ROW resolves. The resolved organization must equal
        the row's, and the access must be active. Else ``clear_tenant()`` and
        401, or the 503 of an outage.
    11. The member's ``UserContext`` with ``sandbox`` set. ``agent`` stays
        ``None``. No ``_bind_session_member``: no row of ``SANDBOX_ROUTES``
        calls a model. The stamp of the scope comes only from the ticket.
    """
    method = request.method.upper()
    template = _matched_template(request)

    # 1. The flag, before any read.
    orgs = sandbox_capabilities.door_orgs()
    if not orgs:
        raise _refuse_sandbox(401, "disabled", None, method, template)

    # 2. One capability and at most one ticket, in their shapes, and no
    # second credential.
    marks = 0
    for name in request.headers:
        if name.lower().startswith("x-sandbox-"):
            marks += 1
        if name.lower().startswith(agent_signing.AGENT_HEADER_PREFIX):
            raise _refuse_sandbox(401, "credential", None, method, template)
    raw = _one_header(request, "x-sandbox-capability")
    ticket = _one_header(request, "x-sandbox-ticket")
    wanted = 1 if ticket is None else 2
    if marks != wanted or raw is None or not sandbox_capabilities.well_formed(raw):
        raise _refuse_sandbox(401, "headers", None, method, template)
    # A ticket is for one write. A GET with one reads no body and is refused.
    if ticket is not None and (method == "GET"
                               or not sandbox_capabilities.ticket_well_formed(ticket)):
        raise _refuse_sandbox(401, "headers", None, method, template)
    if (
        "authorization" in request.headers
        or "x-user-email" in request.headers
        or "x-user-role" in request.headers
        or "x-actor-via" in request.headers
    ):
        raise _refuse_sandbox(401, "credential", None, method, template)

    # 3. The live row, by the hash of the header value. No tenant is bound.
    capability = await _read_capability(raw, method, template)
    if capability is None:
        raise _refuse_sandbox(401, "capability", None, method, template)

    # 4. The flag names the ROW's organization.
    if "*" not in orgs and capability.organization_id not in orgs:
        raise _refuse_sandbox(401, "org", capability, method, template)

    # 4b. SBX-3a: one approved write. The ticket binds the body hash, and the
    # body comes from the one body reader.
    stamp = ""
    if ticket is not None:
        body = await _signed_body(request)
        stamp = await _take_sandbox_ticket(
            capability, ticket, method, template, request.scope.get("path"),
            request.scope.get("query_string") or b"", body)

    # 5 to 8. Reads only, the allowlist, the scope, the query.
    _sandbox_gate(capability, method, template, request.scope.get("query_string") or b"",
                  ticketed=ticket is not None)

    # 9. The call cap, in the ROW's organization. Fails closed.
    call_n = await _claim_sandbox_call(capability, method, template)

    # 10. The member of the ROW, never of a header. Resolved as a request.
    try:
        resolved = await _with_resolved_access(
            UserContext(email=capability.member_email, role=UserRole.EMPLOYEE)
        )
    except HTTPException:
        # The 503 of an identity read that timed out. No tenant stays bound.
        clear_tenant()
        raise
    if (
        resolved.organization_id != capability.organization_id
        or not resolved.access.is_active
    ):
        # `_with_resolved_access` may have bound the member's tenant. A refused
        # request keeps none.
        clear_tenant()
        if identity_read_failed() or role_read_failed():
            # The database refused a read: an outage, not "no seat".
            db_busy.mark()
            sandbox_capabilities.log_door_call(
                status=503, code="unavailable", method=method, template=template,
                org=capability.organization_id, run_id=capability.run_id,
                phase=capability.phase, warn=True)
            raise _identity_unavailable()
        raise _refuse_sandbox(401, "seat", capability, method, template)

    # 11. Admitted. The middleware caps the answer and writes the log line.
    sandbox_capabilities.admit(capability, method, template, call_n)
    return dataclasses.replace(
        resolved,
        sandbox=SandboxScope(
            run_id=capability.run_id,
            thread_id=capability.thread_id,
            phase=capability.phase,
            app_id=capability.app_id,
            version=capability.version,
            read_scopes=capability.read_scopes,
            write_scopes=capability.write_scopes,
            stamp=stamp,
        ),
    )


def _with_run_agent(
    user: UserContext, values: list[str] | None,
    task_values: list[str] | None = None,
) -> UserContext:
    """*user* with ``run_agent`` set from ``X-Run-Agent`` (H-444 gap 5, D-PM-9).

    Only branch 1a calls this, after the internal bearer checked. Only the
    sink of a dispatched run binds the header (``acb_common.settings``
    ``run_agent_scope``). *values* are each value of the header. The header
    must come exactly once, and its value must match ``RUN_AGENT_PATTERN``
    exactly, with no change of case. Any other input leaves *user* unchanged.
    The header names the agent that acts and grants nothing.

    Branch 1a reads *values* and *task_values* from the request with
    ``request.headers.getlist``. Neither is a ``Header`` parameter of
    ``get_current_user``: FastAPI analyses each such parameter again in every
    route's dependency tree, and that made each build of an app slower (task
    4842). The branch-0 scan of ``test_tenant_request_binding.py`` allows
    these reads, by the named constants, only in a branch that the internal
    bearer opened.

    H-444 gap 4: *task_values* are each value of ``X-Run-Task``. With a valid
    agent, the header sets ``run_task`` by the same checks: exactly once, and
    a valid UUID (``run_task_id``). Without a valid agent it sets nothing. A
    run with no valid task keeps ``run_task`` unset, and the Projects reads
    of the run then show nothing.
    """
    agent = run_agent_name(values[0]) if values and len(values) == 1 else ""
    if values and not agent:
        # Only the bearer holder reaches this, so a WARNING is no flood risk.
        _log.warning("auth.run_agent_refused", count=len(values),
                     value=str(values[0])[:80])
    if not agent:
        return user
    task = (
        run_task_id(task_values[0]) if task_values and len(task_values) == 1
        else ""
    )
    if not task:
        _log.warning("auth.run_task_refused", agent=agent,
                     count=len(task_values or []),
                     value=str((task_values or [""])[0])[:80])
    return dataclasses.replace(user, run_agent=agent, run_task=task or None)


def _bind_request_actor(user: UserContext, header: str | None = None) -> UserContext:
    """Name who acts for the database sessions of this request (LOG-2).

    ``project_management_app.md`` §3.8a.4. Each branch of
    :func:`get_current_user` ends here with its final *user*. The actor comes
    only from *user*, which a branch resolved. *header* is ``X-Actor-Via``. It
    can move the stamp, and the channel ``chat``, and never the actor.

    * A refused or an anonymous call binds no actor and no stamp.
    * A dispatched run is ``agent:<name>``, on behalf of the member.
    * An outside agent has the stamp of its connection row.
    * ``system:internal`` acts as itself, and it reads as ``automation``.
    """
    if not user.email:
        bind_actor(None, via="")
        return user
    stamp = actor_stamp(user, user.agent.actor_via if user.agent else header)
    if user.run_agent:
        bind_actor(f"agent:{user.run_agent}", on_behalf_of=user.email, via=stamp)
    else:
        bind_actor(user.email, via=stamp)
    return user


async def get_current_user(
    x_user_email: Annotated[str | None, Header(alias="X-User-Email")] = None,
    x_user_role: Annotated[str | None, Header(alias="X-User-Role")] = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    request: Request = None,  # type: ignore[assignment]
) -> UserContext:
    """Resolve identity from SSO-injected headers or an internal Bearer token.

    Priority:
    00. A sandbox call (SBX-2, :func:`_sandbox_user`): any ``X-Sandbox-``
       header → the capability row's member, with ``UserContext.sandbox``
       set, or an ``HTTPException``. It runs before branch 0 and never falls
       through. It is the one branch that raises.
    0. A signed request of an outside agent (WS-55 EA-3a, :func:`_agent_user`)
       → that connection's member, with ``UserContext.agent`` set, or the
       anonymous context. Branch 0 never falls through to 1 or 2.
    1. If ``Authorization: Bearer <token>`` matches the internal token →
       synthetic ``UserContext(email="system:internal", role=AGENT)``.
    2. If ``X-User-Email`` is set → resolve from SSO headers (normal user flow).
    3. Otherwise → anonymous ``UserContext(email=None, role=EMPLOYEE)``.

    Every branch also resolves the caller's effective access (org roles +
    per-user overrides) onto the context, so routes can call
    ``user.has_permission(...)`` without a second lookup.

    ``request`` is keyword-only in practice: FastAPI injects it for an HTTP
    request. A direct caller (the tests) and a WebSocket route pass none, and
    branch 0 then does not run. Branch 0 reads the method, the path, the
    query and its own four headers. It reads no host header.

    Never raises outside the sandbox sibling — missing/wrong headers resolve
    to the lowest-privilege role and an empty permission set. Enforcement is done by require_role() /
    require_permission().
    """
    # 00. A sandbox call (SBX-2, agent_sandbox.md §12.2). It runs FIRST and
    # decides each request that triggers it. Each refusal raises.
    if request is not None and _is_sandbox_request(request):
        return _bind_request_actor(await _sandbox_user(request))

    # 0. A signed outside-agent request (spec §10.1). Decided here, always.
    if request is not None and _is_agent_request(request):
        return _bind_request_actor(await _agent_user(request))

    # LOG-2: the raw stamp. It names no actor (`_bind_request_actor`).
    actor_via = request.headers.get("x-actor-via") if request is not None else None

    # 1. Internal Bearer token (Next.js proxy, cron jobs, CI)
    bearer_ok = False
    if authorization and authorization.startswith("Bearer "):
        submitted = authorization.removeprefix("Bearer ").strip()
        expected = _get_internal_token()
        # Only accept if expected is non-empty AND tokens match.
        if expected and secrets.compare_digest(submitted, expected):
            bearer_ok = True

    # 1a. Bearer-matched call WITH user identity headers → real user context.
    #     This is the normal browser flow: Next.js proxy authenticates the
    #     session (NextAuth Google SSO) and forwards the verified email + role
    #     alongside the internal Bearer token.  We trust the identity because
    #     only the Next.js server can produce a valid Bearer token.
    if bearer_ok and x_user_email:
        allowed_domain = allowed_email_domain()
        email = x_user_email
        if not is_company_email(email):
            # NOT a rejection, deliberately: the token holder is trusted to say
            # who it is acting as, and refusing here would lock out any member
            # whose sign-in address is off-domain. The mismatch is only ever
            # LOGGED — the `or x_user_email` below is what makes that explicit,
            # since the assignment above otherwise reads as a check it is not.
            if _mismatch_due(email[:64], allowed_domain):
                _log.warning(
                    "auth.identity_domain_mismatch",
                    asserted_email=email[:64],
                    allowed_domain=allowed_domain,
                )
            email = None
        _bind_session_member(email or x_user_email)
        # H-444 gap 5: the agent of a dispatched run, from `X-Run-Agent`. Only
        # this branch reads it, because only here did the bearer check. Gap 4
        # adds the run's task, from `X-Run-Task`, by the same rule. Each is a
        # read of the request, not a parameter (task 4842). ⚠️ A WebSocket
        # dependency gets `request=None`, so it would see no run header. A run
        # would lose its narrowing here, and branch 1b would not refuse it. So
        # no WebSocket route may depend on this function. The app-wide gate is
        # the one exemption, because it refuses every WebSocket. Fence:
        # test_websocket_routes_skip_get_current_user.
        run_agents = (request.headers.getlist(RUN_AGENT_HEADER)
                      if request is not None else None)
        run_tasks = (request.headers.getlist(RUN_TASK_HEADER)
                     if request is not None else None)
        return _bind_request_actor(_with_run_agent(await _with_resolved_access(
            UserContext(
                email=email or x_user_email,  # still trust Next.js but flag domain mismatch
                role=_coerce_role(x_user_role),
            )
        ), run_agents, run_tasks), actor_via)

    # 1b. Bearer-matched call WITHOUT user headers → internal service call.
    #     Used by cron jobs, CI pipelines, and legacy LangGraph batch mode
    #     that predates the identity-forwarding fix.
    #
    #     Granted everything: whoever holds the internal token can already
    #     assert any X-User-Email, so a narrower set would be theatre.
    #
    #     H-444 gap 4: NOT for a call of a dispatched run. Such a call carries
    #     `X-Run-Agent` (or `X-Run-Task`) and names no member. As the service
    #     principal it would hold every grant, and the run gate would not see
    #     it. So it resolves to nobody, and `require_authenticated` answers 401.
    #     The run headers are reads of the request, not parameters (task 4842).
    if bearer_ok:
        run_headers = ([*request.headers.getlist(RUN_AGENT_HEADER),
                        *request.headers.getlist(RUN_TASK_HEADER)]
                       if request is not None else [])
        if run_headers:
            _log.warning("auth.run_without_member_refused", count=len(run_headers))
            return _bind_request_actor(UserContext(email=None, role=UserRole.EMPLOYEE))
        return _bind_request_actor(UserContext(
            email="system:internal",
            role=UserRole.AGENT,
            access=SERVICE_ACCESS,
        ), actor_via)

    # 2. SSO headers WITHOUT a valid Bearer token.
    #    X-User-Email is only trustworthy when it arrives WITH the internal Bearer
    #    token (branch 1a) — that proves it came from the Next.js proxy, which
    #    authenticated the Google/NextAuth session. A bare X-User-Email is
    #    spoofable by anyone who can reach the gateway directly (it is exposed via
    #    Caddy), so trusting it was a full cross-account auth bypass. When an
    #    internal token IS configured we refuse to authenticate such a caller.
    #    When none is configured we refuse it too, except on a dev laptop
    #    (_unset_token_is_open, WS-24b). The escape hatch forces trust for a
    #    token-mismatch rollback.
    if (
        x_user_email
        and (_get_internal_token() or not _unset_token_is_open())
        and not _trust_unverified_sso_headers()
    ):
        return _bind_request_actor(_anonymous())

    # Domain enforcement (defence in depth) for the fail-open / escape-hatch
    # paths that still trust the header. An off-domain address is treated as
    # anonymous rather than raising — callers use require_role() to enforce.
    # Note this is the OPPOSITE of branch 1a, which only logs: there the Bearer
    # already proved the caller is the proxy, here nothing has.
    email = x_user_email if is_company_email(x_user_email) else None

    return _bind_request_actor(await _with_resolved_access(
        UserContext(email=email, role=_coerce_role(x_user_role))
    ), actor_via)


async def require_internal_auth(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> None:
    """Reject callers that do not present a valid internal Bearer token.

    Unlike :func:`get_current_user` (which never rejects — it only *labels* the
    caller), this dependency 401s anyone without the internal service token. Use
    it on server-to-server endpoints that must not be world-reachable — notably
    the OpenAI-compatible ``/v1/chat/completions`` proxy, which otherwise bills
    the server's stored provider keys for any anonymous caller.

    SSO ``X-User-*`` headers are deliberately NOT accepted here: they are
    spoofable without the Next.js proxy, and every legitimate caller of these
    endpoints (MAF agents, Copilot BYOK, mem0/graphiti, the Next.js server
    routes) already forwards ``Authorization: Bearer <internal token>``.

    If no internal token is configured (``_get_internal_token()`` returns ""),
    this FAILS CLOSED with a 401, except on a dev laptop
    (:func:`_unset_token_is_open`). Before WS-24b (2026-11-06) the
    ``LITELLM_MASTER_KEY`` fallback kept the token non-empty on every real box.
    With that fallback gone, an open answer here would open every internal
    route of a box that forgot the token.
    """
    expected = _get_internal_token()
    if not expected:
        if _unset_token_is_open():
            return
        _log.warning(
            "gateway_internal_token_unset",
            detail=(
                "GATEWAY_INTERNAL_TOKEN is not set, so no caller can prove it "
                "is the platform. Refusing. Set GATEWAY_INTERNAL_TOKEN in the "
                "gateway .env and in the workbench .env.local."
            ),
        )
        raise HTTPException(status_code=401, detail="Unauthorized")
    if authorization and authorization.startswith("Bearer "):
        submitted = authorization.removeprefix("Bearer ").strip()
        if submitted and secrets.compare_digest(submitted, expected):
            return
    raise HTTPException(status_code=401, detail="Unauthorized")


def _acb_env() -> str:
    """The deployment's environment name. Absent means ``prod`` (H-90)."""
    try:
        from acb_common import get_settings  # noqa: PLC0415

        return str(get_settings().acb_env)
    except Exception:  # noqa: BLE001
        return "prod"


async def require_llm_api_auth(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> None:
    """Guard the OpenAI-compatible ``/v1`` endpoint.

    Accepts **either** the ``/v1`` API key (``LITELLM_MASTER_KEY``, which every
    agent's BYOK client holds) **or** the service identity token (the Next.js
    server and internal jobs route completions too).

    This is deliberately weaker than :func:`require_internal_auth` and must
    stay that way. ``/v1`` bills the server's stored provider keys, so it needs
    authentication — but it is the one endpoint agents are *supposed* to reach,
    so gating it on the identity token is what forced agents to hold that token
    in the first place. Separating the two is the fix.
    """
    submitted = ""
    if authorization and authorization.startswith("Bearer "):
        submitted = authorization.removeprefix("Bearer ").strip()

    accepted = [t for t in (_get_llm_api_token(), _get_internal_token()) if t]
    if not accepted:
        # Unconfigured. Open in dev, where a laptop has no keys to spend.
        # Closed anywhere else: `/v1` is in PUBLIC_ROUTES (the app-wide gate
        # cannot see the LLM key), so this check is its ONLY lock, and it
        # spends the server's stored provider keys.
        if _acb_env() == "dev":
            return
        raise HTTPException(status_code=401, detail="Unauthorized")
    if submitted and any(secrets.compare_digest(submitted, t) for t in accepted):
        return
    raise HTTPException(status_code=401, detail="Unauthorized")


def require_role(*allowed: UserRole) -> Depends:
    """Return a FastAPI Depends that 403s if the caller role is not in allowed.

    Unchanged from the pre-org-access-control behaviour on purpose: every route
    written against the coarse executive/employee split keeps working exactly
    as before. New routes should prefer :func:`require_permission`.
    """
    allowed_set = frozenset(allowed)

    async def _check(user: Annotated[UserContext, Depends(get_current_user)]) -> UserContext:
        if user.role not in allowed_set:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Forbidden: role '{user.role}' is not allowed. "
                    f"Required: {sorted(r.value for r in allowed_set)}."
                ),
            )
        return user

    return Depends(_check)


def require_permission(*permissions: str) -> Depends:
    """Return a FastAPI Depends that 403s unless the caller holds **all** of them.

    Anonymous callers get 401 rather than 403 — "you are not signed in" and
    "you are signed in but not allowed" are different problems and the
    frontend routes them differently (sign-in redirect vs. access-denied page).

    The 403 body names the missing permission. That is a deliberate trade:
    a signed-in member learning the *name* of a permission they lack leaks
    nothing an admin screen wouldn't tell them, and without it every access
    bug becomes a support ticket.

        @router.get("/chats", dependencies=[require_permission("feature:whatsapp")])
    """
    required = tuple(permissions)

    async def _check(user: Annotated[UserContext, Depends(get_current_user)]) -> UserContext:
        if not user.email:
            raise HTTPException(status_code=401, detail="Authentication required")
        missing = [p for p in required if not user.has_permission(p)]
        if missing:
            raise HTTPException(
                status_code=403,
                detail=f"Forbidden: missing permission(s) {sorted(missing)}.",
            )
        return user

    return Depends(_check)


def require_feature(slug: str) -> Depends:
    """Sugar for ``require_permission(f"feature:{slug}")``."""
    return require_permission(f"feature:{slug}")


def _route_template(request: Request) -> str:
    """The matched route's path template, e.g. ``/email/oauth/{provider}/callback``.

    Always the template, never the concrete URL: matching on the URL would let
    a path parameter be crafted to spell an exempt path.

    🔴 **The FULL template, with every include prefix on it.** FastAPI 0.137
    stopped copying a router's routes into its parent. Since then
    ``scope["route"]`` is the ORIGINAL ``APIRoute``, and its ``.path`` does not
    carry a prefix given to ``include_router(prefix=...)`` or the prefix of a
    parent router. Measured on 0.141.1: a route reached as
    ``/api/outer/inner/x/{item}`` reports ``/inner/x/{item}``. Read that way, a
    public or exempt template fails CLOSED for its own route, and it fails OPEN
    for any other route whose short path happens to spell it. The gateway
    includes every router with no prefix today, so no live route differs yet.

    So this function asks FastAPI's public ``iter_route_contexts`` (0.137.2)
    for the effective path of the route that matched. Fence:
    ``tests/unit/test_route_template_prefixes.py``.
    """
    return _matched_template(request) or request.url.path


def _matched_template(request: Request) -> str | None:
    """The template of the route that matched, or None. No URL fallback.

    :func:`_route_template` without its last resort, which reads
    ``request.url``. Branch 0 of :func:`get_current_user` calls this one,
    because it reads no host input (``test_tenant_request_binding.py``).
    """
    route = request.scope.get("route")
    full = _effective_template(request, route)
    if full:
        return full
    return getattr(route, "path", None)


#: ``id(route)`` → (the route, the contexts FastAPI serves it at). The route
#: is held, so an id that Python reuses cannot answer for another route.
_TEMPLATES: dict[int, tuple[object, tuple[object, ...]]] = {}


def _effective_template(request: Request, route: object) -> str | None:
    """The prefixed template FastAPI matched for ``route``, or None."""
    if route is None:
        return None
    routes = getattr(request.scope.get("app"), "routes", None)
    if routes is None:
        return None
    try:
        from fastapi.routing import iter_route_contexts
        from starlette.routing import Match
    except ImportError:  # FastAPI < 0.137.2 copies the prefix onto the route
        return None

    cached = _TEMPLATES.get(id(route))
    if cached is None or cached[0] is not route:
        contexts = tuple(
            c for c in iter_route_contexts(routes)
            if getattr(c, "original_route", None) is route
        )
        cached = (route, contexts)
        _TEMPLATES[id(route)] = cached
    contexts = cached[1]
    if len(contexts) == 1:
        return getattr(contexts[0], "path", None)
    # One route object included at two prefixes. The context that matches
    # THIS request is the one that served it.
    for context in contexts:
        try:
            match, _ = context.matches(request.scope)  # type: ignore[attr-defined]
        except Exception:
            continue
        if match == Match.FULL:
            return getattr(context, "path", None)
    return None


def _carries_internal_bearer(request: Request) -> bool:
    """True when *request* holds the internal bearer, by the rule of branch 1
    of :func:`get_current_user`. No token set: false. The comparison is in
    bytes, so a value with other characters is false and not an error."""
    expected = _get_internal_token()
    sent = request.headers.get("authorization") or ""
    return bool(expected) and sent.startswith("Bearer ") and secrets.compare_digest(
        sent.removeprefix("Bearer ").strip().encode(), expected.encode())


def require_authenticated(
    public: Collection[str] = (),
    run_allowed: Collection[tuple[str, str]] = (),
) -> Depends:
    """App-wide default-deny: 401 unless the caller proved who they are.

    BO-2 residual #1. ``get_current_user`` never rejects — it *labels*, which
    means every route was open unless it remembered to opt in to a guard. The
    failure mode of opt-in security is the route nobody opted in, and that is
    exactly what happened: ``/agent/workspace/{id}/history`` and
    ``/promote`` were reading and writing agent workspaces anonymously.

    Attach once at ``FastAPI(dependencies=[...])`` so a route added tomorrow is
    covered without anyone remembering anything.

    "Authenticated" means either a valid internal bearer token or a
    domain-verified ``X-User-Email`` that arrived with one — i.e. anything
    ``get_current_user`` resolved to a non-empty email. It says nothing about
    *authorization*; ``require_permission`` and friends still do that.

    ``public`` holds route templates that must stay reachable anonymously.
    Each one authenticates itself by another means (provider signature, HMAC
    state, shared secret) or is a liveness probe. Gating them would not
    restrict access, it would break ingestion and sign-in.

    H-444 gap 4 (``project_management_app.md`` §6.4). ``run_allowed`` is the
    ONE gate of a dispatched run (``UserContext.run_agent``, set by branch 1a
    only). Each pair is ``(METHOD, route template)``. A run reaches only a
    route on that list. Every other route answers 404, with no detail, and
    never falls back to the member's reach. The default is empty, so an app
    that names no list serves a run nothing. The template is the full one of
    :func:`_route_template`, so a path parameter cannot spell an allowed route.

    A save names the organization that its page was opened for. This gate
    compares it with the session (``page_org_check.check``), because each route
    of the app passes here one time. Dark behind ``PAGE_ORG_CHECK_MODES``.
    """
    public_paths = frozenset(public)
    run_routes = frozenset((m.upper(), t) for m, t in run_allowed)

    async def _check(
        request: Request,
        user: Annotated[UserContext, Depends(get_current_user)],
    ) -> UserContext:
        template = _route_template(request)
        if user.run_agent:
            if (request.method.upper(), template) not in run_routes:
                _log.warning("auth.run_route_refused", agent=user.run_agent,
                             method=request.method, route=template)
                raise HTTPException(status_code=404, detail="Not Found")
            return user
        page_org_check.check(request, user, internal_bearer=_carries_internal_bearer,
                             template=_matched_template)
        if template in public_paths:
            return user
        if not user.email:
            raise HTTPException(status_code=401, detail="Authentication required")
        return user

    return Depends(_check)


def require_feature_router(
    slug: str, *, exempt: Collection[str] = ()
) -> Depends:
    """Gate a whole feature surface at the router, with declared exemptions.

    Attach to an ``APIRouter(dependencies=[...])`` so every route under a
    prefix is covered by construction. A new endpoint added to that router is
    then gated by default, which is the property that matters: the failure
    mode of per-route gating is the route someone forgets.

    ``exempt`` holds **route path templates** (e.g.
    ``"/email/webhook/microsoft"``) that must stay reachable without a
    member. These are not oversights — a provider webhook and an OAuth
    redirect arrive with no session and no internal token, so gating them
    would break message ingestion and account linking rather than merely
    restrict them. Listing them explicitly keeps the set greppable and small;
    matching on the *template* rather than the concrete URL means a path
    parameter can never be used to slip past the gate.

        router = APIRouter(
            prefix="/whatsapp",
            dependencies=[require_feature_router("whatsapp",
                                                 exempt=["/whatsapp/webhook"])],
        )

    Exempting a path here removes the *feature* check only; whatever
    authentication that endpoint already does for itself (signature
    verification, HMAC-signed OAuth state) is untouched.
    """
    permission = f"feature:{slug}"
    exempt_paths = frozenset(exempt)

    async def _check(
        request: Request,
        user: Annotated[UserContext, Depends(get_current_user)],
    ) -> UserContext:
        if _route_template(request) in exempt_paths:
            return user
        if not user.email:
            raise HTTPException(status_code=401, detail="Authentication required")
        if not user.has_permission(permission):
            raise HTTPException(
                status_code=403,
                detail=f"Forbidden: missing permission '{permission}'.",
            )
        return user

    return Depends(_check)


def require_any_permission(*permissions: str) -> Depends:
    """Like :func:`require_permission` but any single match suffices.

    For endpoints that legitimately serve two audiences — e.g. an approvals
    feed readable by both the Approvals pane and platform admins.
    """
    required = tuple(permissions)

    async def _check(user: Annotated[UserContext, Depends(get_current_user)]) -> UserContext:
        if not user.email:
            raise HTTPException(status_code=401, detail="Authentication required")
        if not any(user.has_permission(p) for p in required):
            raise HTTPException(
                status_code=403,
                detail=f"Forbidden: requires one of {sorted(required)}.",
            )
        return user

    return Depends(_check)


def assert_can_run_agent(user: UserContext, agent_name: str) -> None:
    """Raise 403 unless ``user`` may run ``agent_name``.

    A function rather than a dependency because the agent name arrives in the
    request body, not the path — the run endpoints call this after parsing.
    Seam 2 of the spec's enforcement table.
    """
    if user.role is UserRole.AGENT and user.has_permission("*"):
        return  # internal service principal
    if not user.can_run_agent(agent_name):
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden: no access to agent '{agent_name}'.",
        )


async def assert_can_run_agent_in_session(
    user: UserContext, agent_name: str, session_id: str | None,
) -> None:
    """:func:`assert_can_run_agent`, then the shared-session authority rule.

    A shared run acts with the intersection of every participant's access
    (``groups_sessions_authority.md`` §3), so the agent must be runnable by
    the ROOM, not only by the typer — otherwise its output lands in a
    transcript read by members who may not run it. The fold engages only
    when a second member exists; a solo or pre-133 session is exactly the
    plain gate. The refusal names the rule so the cap is never a mystery.
    """
    assert_can_run_agent(user, agent_name)
    if user.role is UserRole.AGENT and user.has_permission("*"):
        return  # internal service principal — no room to intersect
    if not session_id:
        return
    from acb_auth.access import _MAX_PARTICIPANT_EXPANSION, resolve_session_access

    folded, members = await resolve_session_access(session_id, user.email)
    if len(members) > _MAX_PARTICIPANT_EXPANSION:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Forbidden: more than {_MAX_PARTICIPANT_EXPANSION} people can "
                f"read this chat, so no agent runs in it. Start a private chat, "
                f"or share this one with fewer people."
            ),
        )
    if len(members) > 1 and not folded.can_run_agent(agent_name):
        raise HTTPException(
            status_code=403,
            detail=(
                f"Forbidden: agent '{agent_name}' is not runnable by every "
                f"participant of this shared session — a shared run acts at "
                f"the intersection of all participants' access."
            ),
        )