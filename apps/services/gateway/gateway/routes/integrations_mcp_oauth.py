"""MCP OAuth for an org connection: the routes (WS-54 IN-8a, D98).

Spec: ``project-docs/specs/integrations_console.md`` §3.6.3 to §3.6.6.

    POST  /integrations/mcp/{name}/oauth/start
    GET   /integrations/mcp/{name}/oauth/client     (IN-8e)
    GET   /integrations/mcp/oauth/callback
    GET   /integrations/mcp/oauth/client-metadata

⚠️ **Dark.** With ``MCP_OAUTH_ENABLED`` off, each route answers 404, before
any other check (:func:`require_mcp_oauth`, the first dependency of the
router). The protocol half is ``gateway.connections.mcp_oauth``.

**Who may do what (§3.5).** The start and the callback need
``integrations:manage``. The client-metadata document is the same for every
caller and names nobody: the BFF serves it at ``/oauth/mcp-client.json`` on
the workbench origin, so an auth server can fetch it with no session. It is
exempt from the feature gate only. The app-wide authentication still holds.

**D98.** The connection acts as the admin who connected it. ``connected_by``
is that admin, and a reconnect by another admin changes it.

**The start**, in the order of §3.6.4: the server row of the caller's org,
discovery, registration, a new PKCE verifier, the signed state (purpose
``integrations.mcp.connect``, bound to the org and the member, ten minutes),
and the pending flow in Redis under the nonce of the state, through
``TenantRedis``. The verifier never goes into the state or a URL. A DCR
``client_secret`` is sealed before it goes to Redis. INT-SEC-1 release 2: for
an org on ``MCP_URL_SEALED_ORGS``, the server URL and the resource are sealed
there too, and the consent keeps the full resource in the token blob only.

**The callback**, in the order of the Zoho callback
(``routes/crm/connection.py``): the state first, then the pending flow, read
and deleted in ONE command, so a replayed state finds nothing. Then ``iss``
(RFC 9207), then a provider ``error``, then the code for tokens through the
guard, then the save on the registry row under its row lock, then the revoke
of the old refresh token, best effort, after the commit. Last, a dark producer
queues a profile of the server through the guard of
``connections/profile_trigger.py`` (SEM-13e-3).

**The admin's own client (IN-8e, §3.6.12).** For an org on
``MCP_OAUTH_OWN_CLIENT_ORGS``, the start reads an optional raw body of at most
4096 bytes by hand, so the route declares no body model, its OpenAPI schema
does not change, and no 422 can echo a secret. For any other org the body is
not read. The form route answers what the console shows, and never a secret.
The client secret goes only into the sealed pending record, the sealed blob
of the row and the token endpoint of the discovered issuer.

**Tenancy (R5).** The org and the member come from the server-side
``UserContext``, never from the request. The registry is read and written
inside ``tenant_session(org)``, and each statement names the org. The Redis
key carries the org (``TenantRedis``).

**No secret out.** A code, a token, a verifier and a client secret never
reach a response body, a redirect URL or a log line. A refusal carries a short
code. Fences: ``tests/unit/test_mcp_oauth_*.py``.
"""

from __future__ import annotations

import json
import secrets
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature_router, require_permission
from acb_common import get_logger, tenant_redis
from acb_common.url_mask import mask_server_url
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from gateway.connections import mcp as mcp_registry
from gateway.connections import mcp_oauth, profile_trigger, store
from gateway.connections.mcp_oauth import OAuthFailed
from gateway.db import tenant_session
from gateway.routes.email.transport.signing import (
    SigningUnavailable,
    sign_state,
    verify_state,
)
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

_log = get_logger("gateway.integrations.mcp_oauth")

MANAGE_PERMISSION = "integrations:manage"

#: The route paths, after the router prefix.
START_ROUTE = "/mcp/{name}/oauth/start"
CLIENT_ROUTE = "/mcp/{name}/oauth/client"
CALLBACK_ROUTE = "/mcp/oauth/callback"
CLIENT_METADATA_ROUTE = "/mcp/oauth/client-metadata"

#: The Redis namespace and the life of one pending flow.
PENDING_NAMESPACE = "mcp-oauth-pending"
PENDING_TTL_S = 600

#: Where the callback sends the browser. The BFF route passes only these.
RETURN_OK = "/integrations?mcp_connected="
RETURN_FAILED = "/integrations?mcp_connect_error="

#: A failure that the customer's URL caused, and not the provider.
_CLIENT_FAULTS = frozenset({"refused", "insecure_endpoint"})
#: IN-8e: the status of each refusal of the admin's own client.
_OWN_CLIENT_STATUS = {"bad_client": 400, "client_secret_required": 400, "client_changed": 409}


async def require_mcp_oauth() -> None:
    """404 unless ``MCP_OAUTH_ENABLED`` is on. It reads nothing else."""
    if not mcp_oauth.oauth_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


async def require_own_client(user: UserContext = Depends(get_current_user)) -> None:
    """404 unless ``MCP_OAUTH_OWN_CLIENT_ORGS`` holds the org of the session.
    It runs before the permission, so a dark route is 404 for every caller."""
    if not mcp_oauth.own_client_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    # ⚠️ The ORDER is load-bearing: the flag runs first, so a dark route is a
    # 404 for every caller, also one that the feature gate would refuse.
    dependencies=[
        Depends(require_mcp_oauth),
        require_feature_router(
            "integrations", exempt=[f"/integrations{CLIENT_METADATA_ROUTE}"]),
    ],
)


class StartOut(BaseModel):
    url: str


class ClientOut(BaseModel):
    """The form of the admin's own client (IN-8e). Never a secret."""

    redirect_uri: str
    client_id: str
    has_secret: bool
    token_host: str
    error: str


def _organization(user: UserContext) -> str:
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


def _member(user: UserContext) -> str:
    return (user.email or "").strip().lower()


def _redis() -> tenant_redis.TenantRedis:
    """The tenant-prefixed client. A test replaces it."""
    return tenant_redis.get_tenant_redis()


def _failed(code: str) -> RedirectResponse:
    return RedirectResponse(
        f"{RETURN_FAILED}{mcp_oauth.safe_code(code, 'failed')}", status_code=302)


def _audit(user: UserContext, org: str, name: str, **payload: Any) -> None:
    # Lazy: the module of the old routes is large.
    from gateway.routes.integrations import audit_integration

    audit_integration(user, org, mcp_registry.provider_for(name),
                      action="integration.mcp.oauth_connected", **payload)


# ── The pending flow ────────────────────────────────────────────────────────


def _pending_record(
    plan: mcp_oauth.Plan, client: mcp_oauth.Client, *, name: str, member: str,
    verifier: str, seal: bool = False,
) -> str:
    """The pending flow as Redis keeps it for ten minutes.

    INT-SEC-1 release 2 (task 5356): with *seal* (the org is on
    ``MCP_URL_SEALED_ORGS``), the server URL and the resource are sealed with
    the one key of the store, as the client secret is. The plain keys then
    hold only their masks, so Redis holds no URL in clear. Off, the record is
    the record of before."""
    sealed = store.seal_value(client.secret) if client.secret else ""
    urls: dict[str, str] = {"server_url": plan.server_url, "resource": plan.resource}
    if seal:
        urls = {
            "server_url": mask_server_url(plan.server_url),
            "resource": mask_server_url(plan.resource),
            "server_url_sealed": store.seal_value(plan.server_url),
            "resource_sealed": store.seal_value(plan.resource),
        }
    return json.dumps({
        "name": name, "member": member, **urls, "issuer": plan.issuer,
        "iss_required": plan.iss_required, "token_endpoint": plan.token_endpoint,
        "revocation_endpoint": mcp_oauth.revocation_for(plan, client),
        "client_id": client.client_id, "registration": client.kind,
        "token_auth": client.token_auth, "scope": plan.scope,
        "verifier": verifier, "client_secret_sealed": sealed,
        "authorization_endpoint": plan.authorization_endpoint,
    }, separators=(",", ":"))


def _opened(data: Any, key: str) -> str | None:
    """The plain value of the sealed *key* of a pending record, the plain
    ``key`` of a record of before, or ``None`` when a sealed value does not
    open. INT-SEC-1 release 2: it reads a sealed value flag or not, so a flag
    change inside the ten minutes never loses a flow."""
    sealed = data.get(f"{key}_sealed")
    if sealed:
        return store.open_value(str(sealed)) or None
    return str(data[key])


def _pending_from(raw: Any) -> mcp_oauth.Pending | None:
    try:
        data = json.loads(raw)
        secret = ""
        if data.get("client_secret_sealed"):
            secret = store.open_value(str(data["client_secret_sealed"])) or ""
            if not secret:
                return None
        server_url, resource = _opened(data, "server_url"), _opened(data, "resource")
        if server_url is None or resource is None:
            return None
        return mcp_oauth.Pending(
            name=str(data["name"]), member=str(data["member"]),
            server_url=server_url, resource=resource,
            issuer=str(data["issuer"]), iss_required=data["iss_required"] is True,
            token_endpoint=str(data["token_endpoint"]),
            revocation_endpoint=(str(data["revocation_endpoint"])
                                 if data.get("revocation_endpoint") else None),
            client_id=str(data["client_id"]), registration=str(data["registration"]),
            token_auth=str(data["token_auth"]),
            scope=str(data["scope"]) if data.get("scope") else None,
            verifier=str(data["verifier"]), client_secret=secret,
            authorization_endpoint=str(data.get("authorization_endpoint") or ""),
        )
    except (TypeError, ValueError, KeyError, AttributeError):
        return None


async def _put_pending(org: str, nonce: str, record: str) -> None:
    with tenant_redis.organization_scope(org):
        client = _redis()
        await client.setex(client.key(PENDING_NAMESPACE, nonce), PENDING_TTL_S, record)


async def _take_pending(org: str, nonce: str) -> Any:
    """Read the pending flow and delete it, in ONE command (GETDEL)."""
    with tenant_redis.organization_scope(org):
        client = _redis()
        return await client.getdel(client.key(PENDING_NAMESPACE, nonce))


# ── The admin's own client (IN-8e) ──────────────────────────────────────────


async def _read_body(request: Request) -> bytes:
    """The raw body, read by hand. More than ``MAX_CLIENT_BODY`` bytes is
    ``bad_client``, before the rest of the body is read."""
    cap = mcp_oauth.MAX_CLIENT_BODY
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > cap:
        raise OAuthFailed("bad_client")
    body = bytearray()
    try:
        async for chunk in request.stream():
            body += chunk
            if len(body) > cap:
                raise OAuthFailed("bad_client")
    except ClientDisconnect:
        # The browser left before the body arrived. A 400, never a 500.
        raise OAuthFailed("bad_client") from None
    return bytes(body)


async def _stored_client(org: str, name: str) -> mcp_oauth.StoredClient | None:
    """The ``customer`` client of the row of *name* in *org*, from its sealed
    blob. The row lock ends with the session, before any fetch."""
    async with tenant_session(org) as db:
        found = await store.lock_row(
            db, org, mcp_registry.provider_for(name), mcp_registry.OWNING_APP)
    return mcp_oauth.stored_client(found[1] if found is not None else None)


async def _server(org: str, name: str) -> Any:
    if not mcp_registry.NAME_RE.match(name or ""):
        raise HTTPException(status_code=404, detail="no_server")
    server = next((s for s in await mcp_registry.list_servers(org) if s.name == name), None)
    if server is None or not server.url:
        raise HTTPException(status_code=404, detail="no_server")
    return server


def _start_status(code: str) -> int:
    if code in _OWN_CLIENT_STATUS:
        return _OWN_CLIENT_STATUS[code]
    return 400 if code in _CLIENT_FAULTS else 502


# ── Routes ──────────────────────────────────────────────────────────────────


@router.get(CLIENT_METADATA_ROUTE)
async def client_metadata() -> JSONResponse:
    """The CIMD document (§3.6.3). The same for every caller. No secret."""
    return JSONResponse(
        mcp_oauth.client_metadata_document(),
        headers={"Cache-Control": "public, max-age=300"},
    )


@router.post(
    START_ROUTE, response_model=StartOut,
    dependencies=[require_permission(MANAGE_PERMISSION)],
)
async def start_mcp_oauth(
    name: str, request: Request, user: UserContext = Depends(get_current_user),
) -> StartOut:
    """The consent URL of one MCP server of the caller's org."""
    # ⚠️ The docstring is the OpenAPI description, so IN-8e keeps it as it
    # was (§3.6.12: the schema of the start does not change). IN-8e: for an
    # org on MCP_OAUTH_OWN_CLIENT_ORGS, an optional body names the org's own
    # client, and a stored customer client serves a start with no body. For
    # any other org the body is not read.
    org = _organization(user)
    member = _member(user)
    server = await _server(org, name)
    own = mcp_oauth.own_client_allowed(org)
    try:
        ask = mcp_oauth.parse_client_ask(await _read_body(request)) if own else None
        stored = await _stored_client(org, name) if own else None
        plan = await mcp_oauth.discover(server.url)
        client = mcp_oauth.own_client(plan, ask, stored) if own else None
        if client is None:
            client = await mcp_oauth.register(plan)
    except OAuthFailed as exc:
        _log.warning("mcp.oauth_start_failed", name=name, code=exc.code)
        raise HTTPException(status_code=_start_status(exc.code), detail=exc.code) from None
    try:
        state = sign_state(purpose=mcp_oauth.STATE_PURPOSE, org=org, member=member)
    except SigningUnavailable as exc:
        raise HTTPException(status_code=503, detail="signing_unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_member") from exc
    opened = verify_state(state, purpose=mcp_oauth.STATE_PURPOSE)
    if opened is None:  # a state that this process just signed always opens
        raise HTTPException(status_code=503, detail="signing_unavailable")
    verifier = mcp_oauth.new_verifier()
    try:
        await _put_pending(org, opened["nonce"], _pending_record(
            plan, client, name=name, member=member, verifier=verifier,
            seal=mcp_registry.mcp_url_sealed_allowed(org)))
    except Exception as exc:  # the class only
        _log.warning("mcp.oauth_pending_unavailable", error=type(exc).__name__)
        raise HTTPException(status_code=503, detail="pending_unavailable") from None
    _log.info("mcp.oauth_started", name=name, registration=client.kind)
    return StartOut(url=mcp_oauth.consent_url(plan, client, state=state, verifier=verifier))


@router.get(
    CLIENT_ROUTE, response_model=ClientOut,
    dependencies=[Depends(require_own_client), require_permission(MANAGE_PERMISSION)],
)
async def mcp_oauth_client(
    name: str, user: UserContext = Depends(get_current_user),
) -> ClientOut:
    """The form of the admin's own client (IN-8e, §3.6.12). It runs
    discovery, so the console can name the host that gets the secret. A
    failed discovery answers an empty ``token_host`` and a short code."""
    org = _organization(user)
    server = await _server(org, name)
    stored = await _stored_client(org, name)
    host, error = "", ""
    try:
        host = mcp_oauth.token_host(await mcp_oauth.discover(server.url))
    except OAuthFailed as exc:
        error = exc.code
    return ClientOut(
        redirect_uri=mcp_oauth.redirect_uri(),
        client_id=stored.client_id if stored is not None else "",
        has_secret=bool(stored is not None and stored.secret),
        token_host=host, error=error,
    )


@router.get(CALLBACK_ROUTE, dependencies=[require_permission(MANAGE_PERMISSION)])
async def mcp_oauth_callback(
    code: str | None = Query(default=None, max_length=4096),
    state: str | None = Query(default=None, max_length=4096),
    error: str | None = Query(default=None, max_length=200),
    iss: str | None = Query(default=None, max_length=2048),
    user: UserContext = Depends(get_current_user),
) -> RedirectResponse:
    """Finish the consent. See the module doc for the order of the checks."""
    org = _organization(user)
    member = _member(user)
    # 1. The state, before any other work. Every refusal is the same 400.
    payload = verify_state(state, purpose=mcp_oauth.STATE_PURPOSE)
    if payload is None or payload["org"] != org or payload["member"] != member:
        raise HTTPException(status_code=400, detail="invalid_state")
    # 2. The pending flow, taken once. A replay finds nothing.
    try:
        raw = await _take_pending(org, payload["nonce"])
    except Exception as exc:  # the class only
        _log.warning("mcp.oauth_pending_unavailable", error=type(exc).__name__)
        raise HTTPException(status_code=503, detail="pending_unavailable") from None
    pending = _pending_from(raw) if raw else None
    if pending is None or pending.member != member:
        raise HTTPException(status_code=400, detail="invalid_state")
    # 3. ``iss`` (RFC 9207), before the code goes anywhere. It is checked when
    #    the answer carries it, or when the metadata says that it will.
    iss_due = iss is not None or pending.iss_required
    if iss_due and not (iss and mcp_oauth.issuers_match(iss, pending.issuer)):
        raise HTTPException(status_code=400, detail="invalid_issuer")
    # 4. The admin said no at the provider.
    if error:
        return _failed(error)
    if not code:
        return _failed("no_code")
    # 5. The code for tokens, through the guard.
    try:
        credential = await mcp_oauth.exchange_code(pending, code)
    except OAuthFailed as exc:
        return _failed(exc.code)
    # 6. The save on the row of the server, under its row lock. The row must
    #    still be the server that the consent was for. The check reads the
    #    URL that a run sends to: the sealed URL of the row when it has one.
    #    INT-SEC-1: a listed org seals that URL beside the new tokens. The
    #    check proves that it is the URL of the row. Release 2: the full
    #    resource goes in the blob too, and the plain meta keeps its mask.
    #    With the flag off, the store still keeps the sealed URL of a row
    #    whose meta holds only the mask.
    provider = mcp_registry.provider_for(pending.name)
    if mcp_registry.mcp_url_sealed_allowed(org):
        credential = mcp_oauth.seal_flow(credential, pending)
    async with tenant_session(org) as db:
        attached = await store.attach_oauth_credential(
            db, org, provider, mcp_registry.OWNING_APP, credential,
            connected_by=member, scopes=credential.scopes,
            check=lambda row: str(row.provider_meta.get("url") or "") == pending.server_url,
        )
        if attached is not None:
            # INT-WALK-2: a new consent is a new credential. An old Test result
            # does not cover it, so the key goes in the same commit. A new
            # consent id stops a Test that is still running with the old token
            # from writing its result later (``mcp.record_test``).
            await store.remove_meta_keys(
                db, org, attached.after.id, [mcp_registry.LAST_TEST_KEY])
            await store.merge_meta_by_key(
                db, org, provider, mcp_registry.OWNING_APP,
                {mcp_registry.CONSENT_KEY: secrets.token_hex(8)})
    if attached is None:
        _log.info("mcp.oauth_revoke", why="server_gone",
                  outcome=await mcp_oauth.revoke(credential))
        return _failed("server_gone")
    # 7. A reconnect: revoke the old refresh token, after the commit.
    old = attached.previous
    if old is not None and old.refresh_token and old.refresh_token != credential.refresh_token:
        _log.info("mcp.oauth_revoke", why="reconnect", outcome=await mcp_oauth.revoke(old))
    _audit(user, org, pending.name, registration=pending.registration,
           issuer=pending.issuer)
    _log.info("mcp.oauth_connected", name=pending.name, registration=pending.registration)
    # 8. SEM-13e-3: queue a profile of the server, due 90 s later. Dark behind
    #    CONNECTION_MODEL_ORGS and JOB_QUEUE. The org is of the session. The
    #    trigger guards the import and the call, so a fault never changes
    #    this answer.
    await profile_trigger.queue_profile(org, pending.name, profile_trigger.CONNECT)
    return RedirectResponse(f"{RETURN_OK}{pending.name}", status_code=302)


__all__ = ["require_mcp_oauth", "router"]
