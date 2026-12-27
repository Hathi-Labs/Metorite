"""API connections: the connect flow of Zoho Books (API-2, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.2, §2.10 and §2.11. The
pure helpers are in ``gateway/connections/api/connect.py``.

    POST  /integrations/api/zoho_books/start
    GET   /integrations/api/zoho/callback
    POST  /integrations/api/zoho_books/pick
    GET   /integrations/api/zoho_books
    POST  /integrations/api/salesforce/connect    (API-11)
    GET   /integrations/api/salesforce            (API-11)
    POST  /integrations/api/org/connect           (API-8a S3b)
    POST  /integrations/api/org/draft             (API-8a S4a and S4b)

⚠️ **Dark by org.** The first dependency of the router answers 404 while
``API_CONNECTIONS_ORGS`` does not hold the org of the session
(``acb_common.api_connections_flag``). It runs before the feature gate and the
permission, so a dark route tells nobody that it exists.

**Who may do what.** Each route needs ``integrations:manage``. Only the admin
role holds it (the owner holds ``*``). The row gets ``grant = admin`` in
``provider_meta``. API-3 and API-4 read it.

**The client.** The CRM's Zoho client (``routes/crm/connection.py``) is the
one reader of its settings. This module calls ``zoho_oauth_config`` through
that module, and it reads no setting of its own. The redirect URI is the one
that the owner registered for the CRM. The BFF callback sends a state with the
mark ``zb.`` here, and every other state to the CRM.

**The callback**, in the order of ``routes/crm/connection.py::zoho_callback``:

1. The state, before any other work: the MAC of :data:`STATE_PURPOSE`, the
   org and the member of the session, then the one-use mark in Redis (GETDEL).
   Each refusal is the same 400, and Zoho gets no call.
2. A provider ``error`` or no code: a redirect with the code.
3. The accounts server and the location, checked against
   ``ZOHO_DATA_CENTRES``. A bad one is 400, and Zoho gets no call.
4. The code for tokens (``ZohoSource.finish_consent``). An API domain that is
   not a host of the template is 400, and the new token is revoked.
5. The context read ``GET /books/v3/organizations`` through
   ``outbound_guard.request_https``. No organization: revoke, and fail. One:
   go on. Several: the sealed credential waits in Redis for 600 s under the
   state nonce, and the admin picks one (``POST .../pick``).
6. The test read of ``list_invoices`` with ``per_page=1``, BEFORE the save.
   ``store.save_credential`` always writes ``connected``, so a failed read
   writes no row, keeps an older row as it is, and revokes the new token.
7. The save under the advisory lock ``api.connect:<org>:api:zoho_books``,
   then the revoke of the old refresh token after the commit.

**API-5.** A new start revokes and deletes the admin's own older pending pick
(``_start_again``, gap 1). The pick reads the member of the entry before it
takes the entry (gap 3). The status of a connected row carries the result card
of IN-9 (``acb_common.connector_result_card``).

**The scopes (API-10c).** The save writes the scopes of the consent
(``credential.scopes``), and a refresh never changes them. A connected row
whose scopes lack the scope of an op reads ``needs_reconnect`` in the status,
so the console offers "Connect again" (``connect.missing_scopes``). Only the
ops of the missing scopes refuse (``api_egress.ready``).

**The state (FLOW-1, ``integrations_console.md`` §3.11).** The callback
reads the granted scopes of the token answer (``auth.granted_scopes``). An
answer with no usable ``scope`` saves the asked list and the mark
``scopes_unconfirmed``. Each status answer carries ``attention``, ``reasons``
and ``missing`` from ``connect.attention``, the one function. ``finishing``
comes only from the Books status with no ``?pick``, and only for the admin
whose pending pick it is (:func:`_finishing`). A Redis fault or a slow read
there gives the state of the row, never a 503.

**Tenancy (R5).** The org and the member come from the server-side
``UserContext``, never from the request. The row is read and written inside
``tenant_session(org)``. The Redis keys carry the org (``TenantRedis``). The
Zoho ``organization_id`` is a context value of the connection, never a
Metorite organization.

**No secret out.** A code, a token and the client secret never reach a
response body, a redirect, ``provider_meta`` or a log line. A refusal carries
a short code (``auth.safe_code``). Fence:
``tests/unit/test_api_connect_zoho_books.py``. R8:
``tests/unit/test_api_connect_r8.py``.

**Salesforce (API-11, ``api_connections.md`` §2.13).** The admin gives the
My Domain host, the client id and the secret of the org's own External
Client App. ``POST .../salesforce/connect`` reads its body by hand, after the
flag, so a dark route is 404 for any body and no 422 echoes a value. The
order: the host rule (``connect.admin_host``), the shapes, a token of the
client credentials flow (``api_egress.client_token``), the test read of
``list_recent`` with ``limit=1``, then the save under the lock
``api.connect:<org>:api:salesforce``. A failure writes no row, keeps an older
row and revokes the new token. After the commit, a reconnect revokes the
older token at its sealed host. The secret and the host are in the sealed
blob. ``provider_meta`` holds the public facts of ``connect.client_meta``.
Fence: ``tests/unit/test_api_connect_salesforce.py``.

**An org template (API-8a S3b, ``api_connections.md`` §2.14).** ``POST
.../org/connect`` needs ``API_DISCOVERY_ORGS`` too, and it answers 404 before
the permission while that flag does not hold the org. It reads its body by
hand. ``api_org_templates.plan_connect`` runs the pure checks: the id rule,
the reserved T1 ids, the confirmed host, the approved ops by presets, the
caps and the key. Then ``outbound_guard.check_mcp_url`` checks the host, one
call of the limiter goes, and ``api_egress.test_read`` runs the test read.
A failure answers ``test_read_failed`` and the upstream status only, and
writes no row. The save writes the template row and the connection row in
one transaction, under the lock ``api.connect:<org>:api:<id>``. The key is
sealed by ``store.save_credential``, and the sealed ``api_domain`` equals the
plain column. The save takes the org lock ``api.org_templates:<org>`` first,
then the provider lock, and counts the cap of 25 under the org lock. :func:`disconnect_org_template` deletes the template row and
drops the sealed key, in one transaction under the same lock. Fences:
``tests/unit/test_api_org_templates.py``,
``tests/unit/test_api_org_templates_r8.py`` (R8).

**A reconnect (FLOW-4, §2.11).** While ``API_RECONNECT_ORGS`` holds the org,
the callback takes the organization of the row with no pick when the row asks
for a sign-in and the consent holds that organization. ``connect.reconnect_pick``
is the rule. A pick that no person made never replaces an organization that
another admin saved: ``_finish`` compares again under the lock. The save keeps
the grant for the same organization. When the test read of an automatic pick
fails and the consent holds several, the new token stays and the sheet opens.
This changes steps 5 and 6 above. Fences:
``tests/unit/test_api_connect_reconnect.py``,
``tests/unit/test_api_connect_r8.py`` (R8).

**The draft of the model (SEM-18b-1, ``semantic_model.md`` §10.15).** After
the save commits, ``_finish``, ``connect_salesforce`` and
``connect_org_template`` call ``profile_trigger.queue_api_profile`` with the id
of the saved row. The door never raises, so the answer stays the same. Fence:
``tests/unit/test_connection_profile_job.py``.

**The document draft (API-8a S4a, §2.14).** ``POST .../org/draft`` takes
``{document_url}`` and needs the same two flags and the same permission. It
checks the address with no lookup, spends one call of the limiter and one of
the daily cap (``api-discover``, 30 for each org), then
``connections/api_discovery.py`` fetches the document ONCE, and a child
process with hard limits parses it and converts it. In this document mode, it writes no row and calls no model.
Fences: ``tests/unit/test_api_discovery_draft.py``,
``tests/unit/test_api_discovery_r8.py`` (R8).

**The AI draft (API-8a S4b, §2.14).** The same route takes ``{name}`` in
place of ``{document_url}``, never both. With the Router off it answers 503
``ai_unavailable`` and spends nothing. Else it spends the same two limits,
makes ONE metered model call (``api_discovery_ai.draft_from_name``), and runs
the answer through the checks of a document op. No fetch runs. Fence:
``tests/unit/test_api_discovery_ai.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import httpx
from acb_auth import UserContext, get_current_user, require_feature_router, require_permission
from acb_common import get_logger, tenant_redis
from acb_common.api_connections_flag import (
    api_connections_allowed,
    api_discovery_allowed,
    api_reconnect_allowed,
)
from acb_common.connector_result_card import result_card
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from gateway import outbound_guard
from gateway.connections import (
    api_discovery,
    api_discovery_ai,
    api_egress,
    api_org_templates,
    mcp_tools,
    profile_trigger,
    store,
)
from gateway.connections.api import connect, salesforce
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.crm_sources.base import (
    NeedsReconnect,
    SourceCredential,
    SourceError,
    UntrustedHost,
)
from gateway.crm_sources.zoho import auth
from gateway.db import tenant_session
from gateway.routes.email.transport.signing import (
    SigningUnavailable,
    sign_state,
    verify_state,
)
from pydantic import BaseModel, Field
from sqlalchemy import text

_log = get_logger("gateway.integrations.api_connect")

TEMPLATE = ZOHO_BOOKS
PROVIDER = TEMPLATE.provider
OWNING_APP = "integrations"
MANAGE_PERMISSION = "integrations:manage"
STATE_PURPOSE = connect.STATE_PURPOSE

#: The route paths, after the router prefix.
START_ROUTE = "/api/zoho_books/start"
CALLBACK_ROUTE = "/api/zoho/callback"
PICK_ROUTE = "/api/zoho_books/pick"
#: API-5 review, P2: the admin closes the pick sheet or the tab.
CANCEL_ROUTE = "/api/zoho_books/cancel"
STATUS_ROUTE = "/api/zoho_books"

#: The Redis namespaces and the life of a pending entry.
STATE_NAMESPACE = "api-connect-state"
PICK_NAMESPACE = "api-connect-pick"
#: API-5 (gap 1): the nonce of each admin's newest pending pick, under a hash
#: of the member, so a new start finds the old entry and revokes its token.
PICK_MEMBER_NAMESPACE = "api-connect-pick-member"
PENDING_TTL_S = 600
#: FLOW-1: the longest wait for the read of the caller's pending pick in the
#: status route. A slower read gives the state of the row.
FINISHING_READ_TIMEOUT_S = 0.5

#: Where the callback sends the browser. The BFF passes only these shapes.
RETURN_OK = "/integrations?api_connected=zoho_books"
RETURN_FAILED = "/integrations?api_connect_error="
RETURN_PICK = "/integrations?api_pick="

#: One connect or disconnect at a time for each org and provider.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"

#: The shape of a pick handle: the nonce of the state.
_PICK_PATTERN = r"^[A-Za-z0-9_-]{16,64}$"


def _crm_connection():
    # Lazy on purpose (task 4112). A top-level import loads ``routes/crm``, which
    # reaches ``routes/api_connections``, and that module imports this one.
    # Fence: tests/unit/test_api_connect_import_order.py.
    from gateway.routes.crm import connection

    return connection


async def require_api_connections(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless ``API_CONNECTIONS_ORGS`` holds the org of the session.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not api_connections_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    # ⚠️ The ORDER is load-bearing: the flag runs first, so a dark route is a
    # 404 for every caller, also one that the feature gate would refuse.
    dependencies=[
        Depends(require_api_connections),
        require_feature_router("integrations"),
    ],
)


class StartOut(BaseModel):
    url: str


class Choice(BaseModel):
    """One Zoho Books organization of a pending pick."""

    id: str
    name: str


class StatusOut(BaseModel):
    """What an admin may see of the connection. No token, no blob."""

    connected: bool = False
    provider: str = PROVIDER
    status: str | None = None
    location: str | None = None
    organization_id: str | None = None
    grant: str | None = None
    scopes: list[str] = []
    connected_by: str | None = None
    updated_at: datetime | None = None
    #: The organizations of a pending pick, with ``?pick=``.
    choices: list[Choice] = []
    #: FLOW-4: with ``choices``, the organization that the connection used
    #: before. The sheet marks it, or says that this account does not hold it.
    #: ``None`` while ``API_RECONNECT_ORGS`` does not hold the org.
    previous_organization_id: str | None = None
    #: API-5: the result card (IN-9) of a connected row, from
    #: ``acb_common.connector_result_card``. ``None`` while not connected.
    card: dict[str, Any] | None = None
    #: API-10a: True when the row may not run the ops of the template now
    #: (``connect.ops_approved``, §2.2, D-API-10). Each call then answers 409
    #: ``operations_changed``, until an admin connects again. The console
    #: says so on the row. API-10c: a new read op of Zoho Books leaves it
    #: False. A missing scope sets ``status`` to ``needs_reconnect``.
    operations_changed: bool = False
    #: FLOW-1 (``integrations_console.md`` §3.11.3): the one state, its
    #: reason codes and what is missing. Never ``None``: ``none`` with no row.
    attention: str = connect.ATTENTION_NONE
    reasons: list[str] = Field(default_factory=list)
    missing: dict[str, list[dict[str, str]]] = Field(default_factory=connect.empty_missing)


class PickIn(BaseModel):
    """The pick of one organization of a pending consent."""

    pick: str = Field(pattern=_PICK_PATTERN)
    zoho_organization_id: str = Field(pattern=r"^[0-9]{1,20}$")


class _TestReadFailed(Exception):
    """The test read did not answer the list of the op."""


class _OrganizationChanged(Exception):
    """FLOW-4: another connect saved another organization after the read of
    the row. No person chose the one of this consent, so the admin picks."""


def _organization(user: UserContext) -> str:
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


def _member(user: UserContext) -> str:
    return (user.email or "").strip().lower()


def _failed(code: str) -> RedirectResponse:
    return RedirectResponse(f"{RETURN_FAILED}{auth.safe_code(code) or 'failed'}", status_code=302)


def _row_attention(template: Any, row: store.Connection | None, *,
                   finishing: bool = False) -> dict[str, Any]:
    """The three keys of §3.11.3 for *row* of *template* (FLOW-1)."""
    if row is None:
        return connect.attention(None, None, template, None, None, finishing=finishing).keys()
    return connect.attention(row.status, row.last_error, template, row.provider_meta,
                             row.scopes, finishing=finishing).keys()


def _status(row: store.Connection | None, choices: list[Choice] | None = None, *,
            finishing: bool = False) -> StatusOut:
    keys = _row_attention(TEMPLATE, row, finishing=finishing)
    if row is None:
        return StatusOut(choices=choices or [], **keys)
    meta = row.provider_meta
    status = row.status
    connected = status == store.STATUS_CONNECTED
    if connected and connect.missing_scopes(TEMPLATE, row.scopes):
        # API-10c: the consent of the row lacks the scope of an op. The
        # console draws "Connect again" from ``needs_reconnect``. The ops of
        # the held scopes keep running until an admin connects again.
        status, connected = store.STATUS_NEEDS_RECONNECT, False
    return StatusOut(
        connected=connected,
        # IN-9: the one card model. Nothing uses the connection yet: the chat
        # tools of API-4 are not built, so the card names no app.
        card=result_card(PROVIDER, apps=(), templates=()) if connected else None,
        status=status,
        location=str(meta.get(auth.META_LOCATION) or "") or None,
        organization_id=str(meta.get(connect.META_ORGANIZATION_ID) or "") or None,
        grant=str(meta.get(connect.META_GRANT) or "") or None,
        scopes=list(row.scopes),
        connected_by=row.connected_by,
        updated_at=row.updated_at,
        choices=choices or [],
        operations_changed=not connect.ops_approved(TEMPLATE, meta),
        **keys,
    )


def _audit(user: UserContext, org: str, **payload: Any) -> None:
    audit_integration_api(user, org, PROVIDER, **payload)


def audit_integration_api(user: UserContext, org: str, provider: str, **payload: Any) -> None:
    """The audit line of a connected API connection."""
    # Lazy: the module of the old routes is large.
    from gateway.routes.integrations import audit_integration

    audit_integration(user, org, provider, action="integration.api.connected", **payload)


# ── Seams that a test replaces ──────────────────────────────────────────────


def _redis() -> tenant_redis.TenantRedis:
    """The tenant-prefixed client."""
    return tenant_redis.get_tenant_redis()


async def _https(method: str, url: str, headers: dict[str, str]) -> outbound_guard.Answer:
    """One request to a template host: https on 443 only, through the guard."""
    return await outbound_guard.request_https(method, url, headers=headers)


async def _revoke(credential: SourceCredential | None, why: str) -> str | None:
    """Revoke at Zoho, best effort, with the CRM's one revoke of its client."""
    return await _crm_connection()._best_effort_revoke(credential, f"api:{why}")


# ── Redis: the one-use state and the pending pick ───────────────────────────


async def _put(org: str, namespace: str, nonce: str, value: str) -> None:
    with tenant_redis.organization_scope(org):
        client = _redis()
        await client.setex(client.key(namespace, nonce), PENDING_TTL_S, value)


async def _take(org: str, namespace: str, nonce: str) -> Any:
    """Read the entry and delete it, in ONE command (GETDEL)."""
    with tenant_redis.organization_scope(org):
        client = _redis()
        return await client.getdel(client.key(namespace, nonce))


async def _peek(org: str, namespace: str, nonce: str) -> Any:
    with tenant_redis.organization_scope(org):
        client = _redis()
        return await client.get(client.key(namespace, nonce))


def _unavailable(exc: Exception) -> HTTPException:
    _log.warning("api.connect_pending_unavailable", error=type(exc).__name__)
    return HTTPException(status_code=503, detail="pending_unavailable")


def _member_key(member: str) -> str:
    """The Redis part of a member: a hash, so no address is in a key."""
    return hashlib.sha256(member.encode("utf-8")).hexdigest()[:32]


async def _keep_pending(org: str, member: str, nonce: str, record: str) -> None:
    """Keep a pending pick, and point the member's index at its nonce.

    API-5 review (P3-3): two consents of one admin can be in flight. When the
    index already points at an OLDER entry, that entry is dropped and its
    token revoked, so the index never strands it. Best effort.
    """
    await _put(org, PICK_NAMESPACE, nonce, record)
    index = _member_key(member)
    try:
        older = await _take(org, PICK_MEMBER_NAMESPACE, index)
    except Exception as exc:  # the class only
        _log.warning("api.connect_index_unread", error=type(exc).__name__)
        older = None
    await _put(org, PICK_MEMBER_NAMESPACE, index, nonce)
    if older and str(older) != nonce:
        await _drop_pending(org, member, str(older), "api.connect_superseded")


async def _drop_pending(org: str, member: str, nonce: str, event: str) -> bool:
    """Take the pending pick *nonce* of *member*, revoke its token, drop it.

    The one way that a pending entry ends with no pick (API-5): a new start,
    a newer consent, or a cancel. It reads the member of the entry FIRST, so
    the entry of another member stays: only its own admin may end it. The
    entry is taken with GETDEL, so two calls revoke the token once.

    ⚠️ An entry that expired cannot be revoked: Redis dropped the sealed
    credential with it, so nothing holds the token any more.

    Best effort: it never raises. The log line *event* holds counts only,
    never a token, a nonce or an address. True when it dropped an entry.
    """
    try:
        raw = await _peek(org, PICK_NAMESPACE, nonce)
        if raw is None or connect.pending_member(raw) != member:
            return False
        raw = await _take(org, PICK_NAMESPACE, nonce)
    except Exception as exc:  # the class only
        _log.warning("api.connect_pending_unread", error=type(exc).__name__)
        return False
    pending = connect.pending_from(raw, store.open_value) if raw else None
    if pending is None:
        return False
    revoked, failed = 0, 0
    try:
        outcome = await _revoke(pending.credential, "pending_dropped")
        if outcome is not None:
            revoked, failed = (1, 0) if outcome == "confirmed" else (0, 1)
    except Exception:  # the count only: the error text can hold the token
        failed = 1
    _log.info(event, revoked=revoked, failed=failed)
    return True


async def _pending_is_mine(org: str, member: str) -> bool:
    """True when the index of *member* points at a live pending pick of
    *member*. The index holds the nonce only, so the member of the ENTRY is
    compared (``connect.pending_member``). A dead index entry is False."""
    if not member:
        return False
    nonce = await _peek(org, PICK_MEMBER_NAMESPACE, _member_key(member))
    if not nonce:
        return False
    raw = await _peek(org, PICK_NAMESPACE, str(nonce))
    return raw is not None and connect.pending_member(raw) == member


async def _finishing(org: str, member: str) -> bool:
    """FLOW-1: True when *member* has a pending pick of this org (§3.11.3).

    It reads Redis under :data:`FINISHING_READ_TIMEOUT_S`. A fault or a
    timeout logs the class only and gives False, so the status route answers
    with the state of the row and no 503."""
    try:
        return await asyncio.wait_for(_pending_is_mine(org, member),
                                      timeout=FINISHING_READ_TIMEOUT_S)
    except Exception as exc:  # the class only, a timeout too
        _log.warning("api.connect_finishing_unread", error=type(exc).__name__)
        return False


async def _start_again(org: str, member: str) -> None:
    """API-5, gap 1 of §2.11: drop the admin's own older pending pick.

    A consent that found several organizations keeps its sealed credential in
    Redis until the pick. When the admin starts again, this takes that entry,
    revokes its refresh token at Zoho and deletes it, before the new consent.
    Zoho keeps 20 tokens for each user and client, so a stranded token could
    push out the token of the CRM mirror. Best effort: a fault here never
    blocks the new start.
    """
    try:
        nonce = await _take(org, PICK_MEMBER_NAMESPACE, _member_key(member))
    except Exception as exc:  # the class only
        _log.warning("api.connect_restart_unread", error=type(exc).__name__)
        return
    if nonce:
        await _drop_pending(org, member, str(nonce), "api.connect_restarted")


# ── The steps ───────────────────────────────────────────────────────────────


async def _organizations(credential: SourceCredential, host: str) -> list[tuple[str, str]]:
    """The context read. Raises :class:`connect.ContextUnreadable`."""
    try:
        answer = await _https("GET", connect.organizations_url(host),
                              connect.auth_headers(TEMPLATE, credential.access_token))
    except (outbound_guard.OutboundRefused, httpx.HTTPError) as exc:
        raise connect.ContextUnreadable(type(exc).__name__) from None
    if not answer.is_success:
        raise connect.ContextUnreadable(f"status {answer.status_code}")
    return connect.parse_organizations(answer.body)


async def _test_read(credential: SourceCredential, host: str, books_org: str) -> bool:
    """One read of :data:`connect.TEST_READ_OP`, with the picked organization."""
    url = connect.call_url(host, TEMPLATE, connect.TEST_READ_OP, connect.TEST_READ_ARGS,
                           {connect.META_ORGANIZATION_ID: books_org})
    try:
        answer = await _https("GET", url, connect.auth_headers(TEMPLATE, credential.access_token))
    except (outbound_guard.OutboundRefused, httpx.HTTPError) as exc:
        _log.warning("api.connect_test_read_failed", error=type(exc).__name__)
        return False
    if not answer.is_success:
        _log.warning("api.connect_test_read_failed", status=answer.status_code)
        return False
    return connect.read_answer_ok(TEMPLATE, connect.TEST_READ_OP, answer.body)


async def _old_credential_locked(
    db: Any, org: str,
) -> tuple[store.Connection | None, SourceCredential | None]:
    """The row and its stored credential under the connect lock, or ``None``.

    The advisory lock makes two first connects at one time wait for each
    other, so the second one reads the token of the first and revokes it. A
    blob that does not open counts as no old token.
    """
    await db.execute(text(_LOCK_SQL), {"key": f"api.connect:{org}:{PROVIDER}"})
    row = await store.get(db, org, PROVIDER, OWNING_APP)
    if row is None:
        return None, None
    try:
        return row, await store.load_credential_locked(db, org, row.id)
    except store.Undecryptable:
        _log.warning("api.connect_old_blob_unopened")
        return row, None


async def _reconnect_pick(org: str, credential: SourceCredential,
                          choices: list[tuple[str, str]], *, reconnect: bool) -> str | None:
    """FLOW-4: the organization to take with no sheet, or ``None``: ask.

    ``connect.reconnect_pick`` holds the rule. With *reconnect* False (the
    flag is off), it reads no row, and only one choice connects. A
    fault of the read revokes the new token, because nothing keeps it.
    """
    ids = [i for i, _ in choices]
    if not reconnect:
        return connect.reconnect_pick(None, connect.ATTENTION_NONE, ids)
    try:
        async with tenant_session(org) as db:
            row = await store.get(db, org, PROVIDER, OWNING_APP)
    except Exception:
        await _revoke(credential, "row_unread")
        raise
    stored = connect.stored_organization(row.provider_meta) if row else None
    return connect.reconnect_pick(stored, _row_attention(TEMPLATE, row)["attention"], ids)


async def _open_pick(org: str, member: str, nonce: str, credential: SourceCredential,
                     choices: list[tuple[str, str]]) -> RedirectResponse:
    """Keep the sealed consent and send the admin to the pick sheet."""
    try:
        record = connect.pending_record(
            member, store.seal_value(connect.credential_text(credential)), choices)
        await _keep_pending(org, member, nonce, record)
    except Exception as exc:  # the class only
        _log.warning("api.connect_pending_unavailable", error=type(exc).__name__)
        await _revoke(credential, "pending_unavailable")
        return _failed("pending_unavailable")
    _log.info("api.connect_pick_pending", template=TEMPLATE.id, choices=len(choices))
    return RedirectResponse(f"{RETURN_PICK}{nonce}", status_code=302)


async def _finish(org: str, member: str, credential: SourceCredential,
                  books_org: str, *, reconnect: bool, automatic: bool = False,
                  keep_token: bool = False) -> store.Connection:
    """The test read, then the save, then the revoke of the old token.

    Raises :class:`_TestReadFailed` after it revokes the new token. A failure
    writes no row and leaves an older row as it is.

    FLOW-4, with *reconnect* only: the caller's ONE read of
    ``API_RECONNECT_ORGS``, so a reload in the middle changes nothing. The
    save keeps the grant of the row (``connect.keep_grant``). *automatic* says that no person picked
    *books_org*: when the row names another organization under the lock, it
    raises :class:`_OrganizationChanged`, saves nothing and revokes nothing.
    *keep_token* leaves the new token alive after a failed test read, for the
    pick sheet that follows.
    """
    host = connect.template_host(TEMPLATE, auth.meta(credential, auth.META_API_DOMAIN))
    credential = replace(credential, provider_meta=connect.provider_meta(
        TEMPLATE, credential.provider_meta, organization_id=books_org))
    if not await _test_read(credential, host, books_org):
        if not keep_token:
            await _revoke(credential, "test_read_failed")
        raise _TestReadFailed()
    try:
        async with tenant_session(org) as db:
            before, old = await _old_credential_locked(db, org)
            if reconnect and before is not None:
                stored = connect.stored_organization(before.provider_meta)
                if automatic and stored is not None and stored != books_org:
                    raise _OrganizationChanged()
                # Before the save: the sealed blob holds a copy of the meta,
                # and a refresh writes that copy over the column.
                credential = replace(credential, provider_meta=connect.keep_grant(
                    credential.provider_meta, before.provider_meta))
            row = await store.save_credential(
                db, org, PROVIDER, OWNING_APP, credential,
                # API-10c: the scopes of the consent that made this
                # credential, never the constant of the running code. A
                # refresh never writes the column (``store.update_tokens``).
                connected_by=member, scopes=credential.scopes,
            )
    except _OrganizationChanged:
        raise  # the token stays: the pick sheet uses it
    except Exception:
        await _revoke(credential, "save_failed")
        raise
    # A reconnect: revoke the old refresh token, only after the commit, so a
    # failed save never kills the old token.
    if old is not None and old.refresh_token and old.refresh_token != credential.refresh_token:
        await _revoke(old, "reconnect")
    # SEM-18b-1 (D-18b-6): the draft of the model, from the saved row. The
    # door never raises, so the answer of the connect never changes.
    await profile_trigger.queue_api_profile(org, row.id)
    return row


async def _connect_or_pick(user: UserContext, org: str, member: str, nonce: str,
                           credential: SourceCredential,
                           choices: list[tuple[str, str]]) -> RedirectResponse:
    """Steps 5 to 7 of the callback, for a consent with one or more *choices*."""
    # FLOW-4: a reconnect takes the organization of the row with no sheet.
    reconnect = api_reconnect_allowed(org)
    books_org = await _reconnect_pick(org, credential, choices, reconnect=reconnect)
    if books_org is None:
        return await _open_pick(org, member, nonce, credential, choices)
    # 6 and 7. The test read, the save and the old token.
    several = len(choices) > 1
    try:
        await _finish(org, member, credential, books_org, reconnect=reconnect,
                      automatic=True, keep_token=several)
    except _OrganizationChanged:
        _log.info("api.connect_organization_changed")
        return await _open_pick(org, member, nonce, credential, choices)
    except _TestReadFailed:
        if several:  # the person may lack that organization now, so they pick
            return await _open_pick(org, member, nonce, credential, choices)
        return _failed("test_read_failed")
    if reconnect:
        # Another consent of this admin may still wait for a pick. End it, so
        # its token does not stay alive and the status does not say so.
        await _start_again(org, member)
    _audit(user, org, organizations=len(choices))
    _log.info("api.connect_connected", template=TEMPLATE.id)
    return RedirectResponse(RETURN_OK, status_code=302)


# ── Routes ──────────────────────────────────────────────────────────────────


@router.post(START_ROUTE, response_model=StartOut,
             dependencies=[require_permission(MANAGE_PERMISSION)])
async def start_zoho_books(user: UserContext = Depends(get_current_user)) -> StartOut:
    """The consent URL with a marked, signed state. The admin follows it."""
    org = _organization(user)
    member = _member(user)
    _crm_connection().zoho_oauth_config()  # 503 zoho_not_configured
    try:
        state = sign_state(purpose=STATE_PURPOSE, org=org, member=member)
    except SigningUnavailable as exc:
        raise HTTPException(status_code=503, detail="signing_unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_member") from exc
    opened = verify_state(state, purpose=STATE_PURPOSE)
    if opened is None:  # a state that this process just signed always opens
        raise HTTPException(status_code=503, detail="signing_unavailable")
    # API-5 (gap 1): an older pending pick of this admin goes, but only once
    # the new state is signed, so a 503 above never ends the old pick.
    await _start_again(org, member)
    try:
        await _put(org, STATE_NAMESPACE, opened["nonce"], member)
    except Exception as exc:  # the class only
        raise _unavailable(exc) from None
    url = _crm_connection()._source().consent_url(
        scopes=connect.ZOHO_BOOKS_SCOPES, state=connect.mark_state(state))
    _log.info("api.connect_started", template=TEMPLATE.id)
    return StartOut(url=url)


@router.get(CALLBACK_ROUTE, dependencies=[require_permission(MANAGE_PERMISSION)])
async def zoho_books_callback(
    code: str | None = Query(default=None, max_length=2048),
    state: str | None = Query(default=None, max_length=4096),
    error: str | None = Query(default=None, max_length=200),
    location: str | None = Query(default=None, max_length=40),
    accounts_server: str | None = Query(default=None, alias="accounts-server", max_length=200),
    user: UserContext = Depends(get_current_user),
) -> RedirectResponse:
    """Finish the consent. See the module doc for the order of the checks."""
    org = _organization(user)
    member = _member(user)
    # 1. The state, before any other work. Every refusal is the same 400.
    payload = verify_state(connect.unmark_state(state), purpose=STATE_PURPOSE)
    if payload is None or payload["org"] != org or payload["member"] != member:
        raise HTTPException(status_code=400, detail="invalid_state")
    nonce = str(payload["nonce"])
    try:
        started_by = await _take(org, STATE_NAMESPACE, nonce)
    except Exception as exc:  # the class only
        raise _unavailable(exc) from None
    if started_by is None or str(started_by) != member:
        raise HTTPException(status_code=400, detail="invalid_state")
    # 2. The admin said no at Zoho.
    if error:
        return _failed(error)
    if not code:
        return _failed("no_code")
    # 3. The data centre, checked against the allowlist before any call.
    try:
        server = auth.check_accounts_server(accounts_server or auth.CONSENT_SERVER)
        auth.checked_location(location, server)
    except UntrustedHost as exc:
        raise HTTPException(status_code=400, detail="untrusted_host") from exc
    # 4. The code for tokens. Zoho is called here and not before.
    params = {"code": code, "accounts-server": server,
              **({"location": location} if location else {})}
    try:
        # FLOW-1: the API connect reads the granted scopes of the answer.
        credential = await _crm_connection()._source().finish_consent(
            params=params, scopes=connect.ZOHO_BOOKS_SCOPES, read_granted_scopes=True)
    except UntrustedHost as exc:
        raise HTTPException(status_code=400, detail="untrusted_host") from exc
    except SourceError as exc:
        _log.warning("api.connect_not_finished", code=auth.safe_code(exc.code) or "error")
        return _failed(exc.code or "exchange_failed")
    # Counts only: never a scope name of the answer, never a token.
    _log.info("api.connect_scopes", template=TEMPLATE.id, granted=len(credential.scopes),
              confirmed=credential.provider_meta.get(connect.META_SCOPES_UNCONFIRMED) != "1")
    try:
        host = connect.template_host(TEMPLATE, auth.meta(credential, auth.META_API_DOMAIN))
    except UntrustedHost as exc:
        await _revoke(credential, "untrusted_host")
        raise HTTPException(status_code=400, detail="untrusted_host") from exc
    # 5. The context: the Zoho Books organizations of the account.
    try:
        choices = await _organizations(credential, host)
    except connect.ContextUnreadable:
        _log.warning("api.connect_context_unreadable")
        await _revoke(credential, "context_unreadable")
        return _failed("context_unreadable")
    if not choices:
        await _revoke(credential, "no_organization")
        return _failed("no_books_organization")
    return await _connect_or_pick(user, org, member, nonce, credential, choices)


@router.post(PICK_ROUTE, response_model=StatusOut,
             dependencies=[require_permission(MANAGE_PERMISSION)])
async def pick_zoho_books(
    body: PickIn, user: UserContext = Depends(get_current_user),
) -> StatusOut:
    """Finish a consent that found several organizations, with one of them.

    The id must be one of the pending list that the server holds. The entry
    is taken once, so a second pick of one consent is 400.

    API-5 (gap 3 of §2.11): the route reads the member of the entry BEFORE it
    takes the entry. The org is the session's, through the tenant key. So
    another admin of the org who holds the nonce gets 400, and the entry
    stays for the admin who started the consent.
    """
    org = _organization(user)
    member = _member(user)
    try:
        seen = await _peek(org, PICK_NAMESPACE, body.pick)
    except Exception as exc:  # the class only
        raise _unavailable(exc) from None
    if seen is None or connect.pending_member(seen) != member:
        raise HTTPException(status_code=400, detail="invalid_pick")
    try:
        raw = await _take(org, PICK_NAMESPACE, body.pick)
    except Exception as exc:  # the class only
        raise _unavailable(exc) from None
    pending = connect.pending_from(raw, store.open_value) if raw else None
    if pending is None:
        raise HTTPException(status_code=400, detail="invalid_pick")
    if pending.member != member:  # defence: the entry changed after the read
        await _revoke(pending.credential, "pick_refused")
        raise HTTPException(status_code=400, detail="invalid_pick")
    if body.zoho_organization_id not in {i for i, _ in pending.choices}:
        await _revoke(pending.credential, "pick_refused")
        raise HTTPException(status_code=400, detail="unknown_organization")
    try:
        row = await _finish(org, member, pending.credential, body.zoho_organization_id,
                            reconnect=api_reconnect_allowed(org))
    except UntrustedHost as exc:
        await _revoke(pending.credential, "untrusted_host")
        raise HTTPException(status_code=400, detail="untrusted_host") from exc
    except _TestReadFailed:
        raise HTTPException(status_code=502, detail="test_read_failed") from None
    _audit(user, org, organizations=len(pending.choices))
    _log.info("api.connect_connected", template=TEMPLATE.id)
    return _status(row)


class CancelIn(BaseModel):
    """The pick handle of the pending consent that the admin leaves."""

    pick: str = Field(pattern=_PICK_PATTERN)


class CancelOut(BaseModel):
    #: True when this call dropped the entry and asked Zoho to revoke its token.
    cancelled: bool


@router.post(CANCEL_ROUTE, response_model=CancelOut,
             dependencies=[require_permission(MANAGE_PERMISSION)])
async def cancel_zoho_books(
    body: CancelIn, user: UserContext = Depends(get_current_user),
) -> CancelOut:
    """End the admin's own pending pick: revoke its token and drop it.

    API-5 review, P2. The pick sheet calls it on close, and the tab sends it
    as a beacon when it closes. The member check comes first, as in the pick:
    another admin who holds the nonce changes nothing. A second cancel finds
    no entry, so Zoho gets one revoke. A tab that dies with no cancel still
    strands the token until Redis drops the entry (accepted, §2.11 gap 1).
    """
    org = _organization(user)
    member = _member(user)
    done = await _drop_pending(org, member, body.pick, "api.connect_cancelled")
    if done:
        # The index pointed at this entry. Drop it only when it still does.
        try:
            index = _member_key(member)
            if str(await _peek(org, PICK_MEMBER_NAMESPACE, index) or "") == body.pick:
                await _take(org, PICK_MEMBER_NAMESPACE, index)
        except Exception as exc:  # the class only
            _log.warning("api.connect_index_unread", error=type(exc).__name__)
    return CancelOut(cancelled=done)


@router.get(STATUS_ROUTE, response_model=StatusOut,
            dependencies=[require_permission(MANAGE_PERMISSION)])
async def zoho_books_status(
    pick: str | None = Query(default=None, pattern=_PICK_PATTERN),
    user: UserContext = Depends(get_current_user),
) -> StatusOut:
    """The state of the org's Zoho Books connection. No token, no blob.

    With ``pick``, it also names the organizations of the admin's own pending
    pick. It reads the entry and leaves it. FLOW-1: with no ``pick``, the
    admin whose pending pick waits reads ``attention`` ``finishing``. Each
    other member reads the state of the row.
    """
    org = _organization(user)
    member = _member(user)
    choices: list[Choice] = []
    finishing = False
    if not pick:
        finishing = await _finishing(org, member)
    else:
        try:
            raw = await _peek(org, PICK_NAMESPACE, pick)
        except Exception as exc:  # the class only
            raise _unavailable(exc) from None
        pending = connect.pending_from(raw, store.open_value) if raw else None
        if pending is not None and pending.member == member:
            choices = [Choice(id=i, name=n) for i, n in pending.choices]
    async with tenant_session(org) as db:
        row = await store.get(db, org, PROVIDER, OWNING_APP)
    out = _status(row, choices, finishing=finishing)
    if choices and row is not None and api_reconnect_allowed(org):
        out.previous_organization_id = connect.stored_organization(row.provider_meta)
    return out


# ── The console disconnect ──────────────────────────────────────────────────


async def disconnect_books(org: str) -> store.Connection | None:
    """Revoke at Zoho, delete the blob and set ``disconnected`` for *org*.

    The Integrations console calls it for an ``api:zoho_books`` row
    (``POST /integrations/connections/{id}/disconnect``). One transaction under
    the connect lock, as the CRM disconnect. It does not read the flag: the
    caller owns its gate. ``None`` when the org has no row. A second call
    changes nothing.
    """
    async with tenant_session(org) as db:
        await db.execute(text(_LOCK_SQL), {"key": f"api.connect:{org}:{PROVIDER}"})
        row = await store.get(db, org, PROVIDER, OWNING_APP)
        if row is None or row.status == store.STATUS_DISCONNECTED:
            return row
        credential = await store.load_credential(db, org, PROVIDER, OWNING_APP)
        await _revoke(credential, "disconnect")
        return await store.disconnect(db, org, row.id)


# ── Salesforce: a host for each customer (API-11, §2.13) ───────────────────

SALESFORCE = salesforce.SALESFORCE
SALESFORCE_PROVIDER = SALESFORCE.provider
SALESFORCE_CONNECT_ROUTE = "/api/salesforce/connect"
SALESFORCE_STATUS_ROUTE = "/api/salesforce"

#: The largest body of the Salesforce connect. Three short texts fit well.
MAX_CONNECT_BODY = 4096

#: The keys of the Salesforce connect body, and no other.
_SALESFORCE_KEYS = frozenset({"domain", "client_id", "client_secret"})


class SalesforceStatusOut(BaseModel):
    """What an admin may see of the Salesforce connection. No token, no
    secret, no blob."""

    connected: bool = False
    provider: str = SALESFORCE_PROVIDER
    status: str | None = None
    #: The My Domain host, such as ``acme.my.salesforce.com``.
    domain: str | None = None
    grant: str | None = None
    connected_by: str | None = None
    updated_at: datetime | None = None
    card: dict[str, Any] | None = None
    operations_changed: bool = False
    #: FLOW-1 (§3.11.3). Never ``None``. Salesforce has no pick, so it is
    #: never ``finishing``.
    attention: str = connect.ATTENTION_NONE
    reasons: list[str] = Field(default_factory=list)
    missing: dict[str, list[dict[str, str]]] = Field(default_factory=connect.empty_missing)


def _salesforce_status(row: store.Connection | None) -> SalesforceStatusOut:
    keys = _row_attention(SALESFORCE, row)
    if row is None:
        return SalesforceStatusOut(**keys)
    meta = row.provider_meta
    connected = row.status == store.STATUS_CONNECTED
    try:
        origin = connect.template_host(SALESFORCE, str(meta.get(auth.META_API_DOMAIN) or ""))
        domain: str | None = origin.removeprefix("https://")
    except UntrustedHost:
        domain = None
    return SalesforceStatusOut(
        connected=connected,
        card=result_card(SALESFORCE_PROVIDER, apps=(), templates=()) if connected else None,
        status=row.status,
        domain=domain,
        grant=str(meta.get(connect.META_GRANT) or "") or None,
        connected_by=row.connected_by,
        updated_at=row.updated_at,
        operations_changed=not connect.ops_approved(SALESFORCE, meta),
        **keys,
    )


async def _salesforce_body(request: Request) -> tuple[str, str, str]:
    """The host origin, the client id and the secret, read AFTER the flag.

    No 422 names a value or a key that the admin sent: a bad body is
    ``bad_body``, and a host off the rule is ``bad_domain``.
    """
    raw = await request.body()
    try:
        data = json.loads(raw) if 0 < len(raw) <= MAX_CONNECT_BODY else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    if not isinstance(data, dict) or set(data) != _SALESFORCE_KEYS:
        raise HTTPException(status_code=422, detail="bad_body")
    client_id, secret = data["client_id"], data["client_secret"]
    if not connect.client_text_ok(client_id) or not connect.client_text_ok(secret):
        raise HTTPException(status_code=422, detail="bad_body")
    origin = connect.admin_host(SALESFORCE, data["domain"])
    if origin is None:
        raise HTTPException(status_code=422, detail="bad_domain")
    return origin, client_id, secret


async def _salesforce_test_read(credential: SourceCredential, origin: str) -> bool:
    """One read of ``list_recent`` with ``limit=1`` at the checked host."""
    url = connect.call_url(connect.template_host(SALESFORCE, origin), SALESFORCE,
                           salesforce.TEST_READ_OP, salesforce.TEST_READ_ARGS, {})
    try:
        answer = await _https("GET", url, connect.auth_headers(SALESFORCE, credential.access_token))
    except (outbound_guard.OutboundRefused, httpx.HTTPError) as exc:
        _log.warning("api.connect_test_read_failed", error=type(exc).__name__)
        return False
    if not answer.is_success or answer.cut:
        _log.warning("api.connect_test_read_failed", status=answer.status_code)
        return False
    return connect.read_answer_ok(SALESFORCE, salesforce.TEST_READ_OP, answer.body)


async def _salesforce_revoke(credential: SourceCredential | None, why: str) -> None:
    """Revoke at the sealed host of *credential*, best effort. The log line
    holds the reason and the outcome only."""
    outcome = await api_egress.revoke_client_token(SALESFORCE, credential)
    if outcome is not None:
        _log.info("api.connect_revoked", template=SALESFORCE.id, why=why, outcome=outcome)


async def _stored_token(org: str) -> str:
    """The access token of the stored row, or empty. A failed connect never
    revokes it, because Salesforce can give the same token again (review
    P2-2)."""
    async with tenant_session(org) as db:
        row = await store.get(db, org, SALESFORCE_PROVIDER, OWNING_APP)
        if row is None or row.status == store.STATUS_DISCONNECTED:
            return ""
        try:
            old = await store.load_credential_locked(db, org, row.id)
        except store.Undecryptable:
            return ""
    return old.access_token if old is not None else ""


async def _revoke_new(credential: SourceCredential, stored: str, why: str) -> None:
    """Revoke the token of a failed connect, unless it is the stored row's."""
    if credential.access_token and credential.access_token == stored:
        _log.info("api.connect_revoke_skipped", template=SALESFORCE.id, why=why)
        return
    await _salesforce_revoke(credential, why)


async def _revoke_new_shielded(credential: SourceCredential, stored: str, why: str) -> None:
    """:func:`_revoke_new` under ``asyncio.shield``, for a connect that a
    cancel or a fault ends (review P2-3). Best effort: it never raises."""
    try:
        await asyncio.shield(_revoke_new(credential, stored, why))
    except BaseException as exc:  # the class only: the caller raises its own error
        _log.warning("api.connect_revoke_interrupted", error=type(exc).__name__)


@router.post(SALESFORCE_CONNECT_ROUTE, response_model=SalesforceStatusOut,
             dependencies=[require_permission(MANAGE_PERMISSION)])
async def connect_salesforce(
    request: Request, user: UserContext = Depends(get_current_user),
) -> SalesforceStatusOut:
    """Connect Salesforce with the org's own app. See the module doc."""
    org = _organization(user)
    member = _member(user)
    origin, client_id, secret = await _salesforce_body(request)
    meta = connect.client_meta(SALESFORCE, origin, client_id)
    stored = await _stored_token(org)
    try:
        credential = await api_egress.client_token(
            SALESFORCE, origin, client_id, secret, meta, spare=frozenset({stored} - {""}))
    except UntrustedHost as exc:
        raise HTTPException(status_code=400, detail="untrusted_host") from exc
    except NeedsReconnect as exc:
        _log.warning("api.connect_not_finished", code=auth.safe_code(exc.code) or "refused")
        raise HTTPException(status_code=400, detail="sign_in_refused") from None
    except SourceError:
        _log.warning("api.connect_not_finished", code="token_failed")
        raise HTTPException(status_code=502, detail="token_failed") from None
    # From here to the commit, each way out revokes the new token: a failed
    # test read, a failed save, and a cancel (review P2-3).
    try:
        if not await _salesforce_test_read(credential, origin):
            await _revoke_new(credential, stored, "test_read_failed")
            raise HTTPException(status_code=502, detail="test_read_failed")
        async with tenant_session(org) as db:
            await db.execute(text(_LOCK_SQL), {"key": f"api.connect:{org}:{SALESFORCE_PROVIDER}"})
            old_row = await store.get(db, org, SALESFORCE_PROVIDER, OWNING_APP)
            old: SourceCredential | None = None
            if old_row is not None:
                try:
                    old = await store.load_credential_locked(db, org, old_row.id)
                except store.Undecryptable:
                    _log.warning("api.connect_old_blob_unopened")
            row = await store.save_credential(
                db, org, SALESFORCE_PROVIDER, OWNING_APP, credential,
                connected_by=member, scopes=())
    except HTTPException:
        raise
    except BaseException:
        await _revoke_new_shielded(credential, stored, "save_failed")
        raise
    # A reconnect: revoke the older token after the commit, so a failed save
    # never kills it. It goes to the host of the OLD sealed blob.
    if old is not None and old.access_token and old.access_token != credential.access_token:
        await _salesforce_revoke(old, "reconnect")
    audit_integration_api(user, org, SALESFORCE_PROVIDER)
    _log.info("api.connect_connected", template=SALESFORCE.id)
    await profile_trigger.queue_api_profile(org, row.id)
    return _salesforce_status(row)


@router.get(SALESFORCE_STATUS_ROUTE, response_model=SalesforceStatusOut,
            dependencies=[require_permission(MANAGE_PERMISSION)])
async def salesforce_status(user: UserContext = Depends(get_current_user)) -> SalesforceStatusOut:
    """The state of the org's Salesforce connection, and its domain. No token
    and no secret."""
    org = _organization(user)
    async with tenant_session(org) as db:
        row = await store.get(db, org, SALESFORCE_PROVIDER, OWNING_APP)
    return _salesforce_status(row)


async def disconnect_salesforce(org: str) -> store.Connection | None:
    """Revoke at the sealed host, delete the blob and set ``disconnected``.

    The Integrations console calls it for an ``api:salesforce`` row. One
    transaction under the connect lock. It does not read the flag: the caller
    owns its gate. ``None`` when the org has no row.
    """
    async with tenant_session(org) as db:
        await db.execute(text(_LOCK_SQL), {"key": f"api.connect:{org}:{SALESFORCE_PROVIDER}"})
        row = await store.get(db, org, SALESFORCE_PROVIDER, OWNING_APP)
        if row is None or row.status == store.STATUS_DISCONNECTED:
            return row
        # Under the row lock (review P2-1): a refresh that runs now waits, so
        # the token read here is the live one, and it is the one revoked.
        try:
            credential = await store.load_credential_locked(db, org, row.id)
        except store.Undecryptable:
            credential = None
        await _salesforce_revoke(credential, "disconnect")
        return await store.disconnect(db, org, row.id)


# ── An org template (API-8a S3b, §2.14) ────────────────────────────────────

ORG_CONNECT_ROUTE = "/api/org/connect"

#: The life that the sealed blob of an org template names. Its sign-in never
#: refreshes (``api_egress.STATIC_SIGN_INS``), so the value only fills the
#: field of the blob.
ORG_KEY_LIFE = timedelta(days=3650)


async def require_api_discovery(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless ``API_DISCOVERY_ORGS`` holds the org of the session.

    It runs before the permission of the route, so a dark route tells nobody
    that it exists. It reads ``user.organization_id`` only.
    """
    if not api_discovery_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


class OrgTemplateOut(BaseModel):
    """What an admin sees of a connected org template. No key, no blob."""

    connected: bool
    provider: str
    template_id: str
    version: int
    host: str
    sign_in: str
    grant: str
    operations: list[str]


async def _org_room(org: str, template_id: str) -> None:
    """409 ``too_many_templates`` when the org holds its most org templates
    and not this one. A check before the test read, so a full org sends
    nothing. The save checks again under the lock."""
    async with tenant_session(org) as db:
        if not await api_org_templates.has_room(db, org, template_id):
            raise HTTPException(status_code=409, detail={"code": "too_many_templates"})


async def _org_spend(org: str, member: str) -> None:
    """One call of the limiter, in the API namespace, before the test read."""
    try:
        await mcp_tools._spend(org, member, namespace=api_egress.API_NAMESPACE,
                               member_cap=api_egress.API_MEMBER_CALLS_PER_MINUTE,
                               org_cap=api_egress.API_ORG_CALLS_PER_MINUTE)
    except mcp_tools.LiveLimited as exc:
        raise HTTPException(status_code=429, detail={"code": "rate_limit"},
                            headers={"Retry-After": str(exc.retry_after)}) from None
    except mcp_tools.ListFailed:
        raise HTTPException(status_code=503, detail={"code": "limiter_unavailable"}) from None


def _org_meta(plan: api_org_templates.Plan, version: int) -> dict[str, str]:
    """The public facts of the row (§2.2): the host, the version, the op
    hash and the grant. The sealed blob holds the same keys."""
    meta = {
        auth.META_API_DOMAIN: plan.origin,
        connect.META_TEMPLATE_VERSION: str(version),
        connect.META_OPS_HASH: plan.ops_hash,
        connect.META_GRANT: connect.GRANT_ADMIN,
    }
    return {k: meta[k] for k in connect.PUBLIC_META_KEYS if k in meta}


@router.post(ORG_CONNECT_ROUTE, response_model=OrgTemplateOut,
             dependencies=[Depends(require_api_discovery),
                           require_permission(MANAGE_PERMISSION)])
async def connect_org_template(
    request: Request, user: UserContext = Depends(get_current_user),
) -> OrgTemplateOut:
    """Connect an API template of the org (§2.14). See the module doc.

    The order: the pure plan, the cap of org templates, ``check_mcp_url``,
    one call of the limiter, the test read, then the save under the lock. No
    answer and no log line holds the key, the body of the test read or an
    input value.
    """
    org = _organization(user)
    member = _member(user)
    try:
        plan = api_org_templates.plan_connect(await request.body())
    except api_org_templates.Refused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail()) from None
    template = plan.template
    await _org_room(org, template.id)
    try:
        await outbound_guard.check_mcp_url(plan.origin)
    except Exception as exc:  # the class only: a reason can name the host
        _log.warning("api.org_connect_untrusted_host", error=type(exc).__name__)
        raise HTTPException(status_code=400, detail={"code": "untrusted_host"}) from None
    await _org_spend(org, member)
    record = api_egress.Record()
    if not await api_egress.test_read(template, plan.origin, plan.key, plan.test_op,
                                      record=record):
        _log.warning("api.org_connect_test_read_failed", status=record.upstream)
        raise HTTPException(status_code=502, detail={"code": "test_read_failed",
                                                     "status": record.upstream})
    async with tenant_session(org) as db:
        # The org lock FIRST, then the provider lock (the order of the
        # disconnect too). The cap counts under the org lock, so two connects
        # of two ids cannot both pass it.
        await db.execute(text(_LOCK_SQL), {"key": api_org_templates.org_lock_key(org)})
        await db.execute(text(_LOCK_SQL), {"key": f"api.connect:{org}:{template.provider}"})
        if not await api_org_templates.has_room(db, org, template.id):
            raise HTTPException(status_code=409, detail={"code": "too_many_templates"})
        version = await api_org_templates.save(db, org, plan, approved_by=member)
        meta = _org_meta(plan, version)
        credential = SourceCredential(
            access_token=plan.key or "", refresh_token="",
            expires_at=auth.utcnow() + ORG_KEY_LIFE, scopes=(), provider_meta=meta)
        row = await store.save_credential(
            db, org, template.provider, OWNING_APP, credential,
            connected_by=member, scopes=())
    audit_integration_api(user, org, template.provider)
    _log.info("api.connect_connected", template=template.id, version=version)
    await profile_trigger.queue_api_profile(org, row.id)
    return OrgTemplateOut(
        connected=row.status == store.STATUS_CONNECTED, provider=template.provider,
        template_id=template.id, version=version, host=plan.host,
        sign_in=template.sign_in.kind, grant=connect.GRANT_ADMIN,
        operations=[op.name for op in template.operations])


# ── The document draft (API-8a S4a, §2.14 "Discovery (S4)") ─────────────────

ORG_DRAFT_ROUTE = "/api/org/draft"


def _discover_http(exc: api_discovery.Refused) -> HTTPException:
    """The HTTP answer of a refusal of the draft. Only the code, a status
    number or a closed ``kind``."""
    return HTTPException(status_code=exc.status, detail=exc.detail())


async def _discover_spend(org: str, member: str) -> None:
    """The two limits of a draft, before the fetch: one call of the limiter
    in :data:`api_discovery.DISCOVER_NAMESPACE`, then one call of the daily
    cap of the org. Over a limit is 429 with ``Retry-After``. A cache that
    does not answer is 503, and nothing goes out."""
    try:
        await mcp_tools._spend(org, member, namespace=api_discovery.DISCOVER_NAMESPACE)
    except mcp_tools.LiveLimited as exc:
        raise HTTPException(status_code=429, detail={"code": "rate_limit"},
                            headers={"Retry-After": str(exc.retry_after)}) from None
    except mcp_tools.ListFailed:
        raise HTTPException(status_code=503, detail={"code": "limiter_unavailable"}) from None
    try:
        await api_egress.spend_day(
            org, _redis, datetime.now(UTC), namespace=api_discovery.DISCOVER_NAMESPACE,
            counter=api_discovery.DISCOVER_DAILY_COUNTER, cap=api_discovery.DISCOVER_DAILY_CAP,
            code=api_discovery.DISCOVER_DAILY_CODE)
    except api_egress.Refused as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        raise HTTPException(status_code=exc.status, detail={"code": exc.code},
                            headers=headers) from None


@router.post(ORG_DRAFT_ROUTE,
             dependencies=[Depends(require_api_discovery),
                           require_permission(MANAGE_PERMISSION)])
async def draft_org_template(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A draft of an org template from an OpenAPI document (§2.14, S4a), or
    from the name of an API (S4b, :func:`_draft_from_name`).

    The order: the body and the address (400 ``bad_document_url``, no
    lookup), the two limits, the ONE fetch, the parse and the converter in a
    child process with hard limits (``api_discovery.draft_in_child``), then ``replaces_existing`` in the tenant session. The
    route writes no row and, in this document mode, calls no model. No answer and no log line holds
    the path or the query of the address, a text of the document or the
    body. The answer is the contract of S5 (``api_discovery.Draft.answer``).
    """
    org = _organization(user)
    member = _member(user)
    try:
        mode, value = api_discovery.read_draft_body(await request.body())
    except api_discovery.Refused as exc:
        raise _discover_http(exc) from None
    if mode == api_discovery.MODE_NAME:
        return await _draft_from_name(org, member, value)
    await _discover_spend(org, member)
    try:
        body = await api_discovery.fetch_document(value)
        draft = await api_discovery.draft_in_child(body, value)
    except api_discovery.Refused as exc:
        _log.warning("api.discover_refused", mode="document", code=exc.code)
        raise _discover_http(exc) from None
    async with tenant_session(org) as db:
        replaces = await api_org_templates.holds(db, org, draft.template_id)
    _log.info("api.discover_draft", mode="document", host=draft.host, seen=draft.seen,
              kept=draft.kept, dropped=draft.dropped_count, truncated=draft.truncated)
    return draft.answer(replaces_existing=replaces)


async def _draft_from_name(org: str, member: str, name: str) -> dict[str, Any]:
    """The AI draft of the route (§2.14 "The AI draft (S4b)").

    The order: the Router check (503 ``ai_unavailable``, no call and no
    limit spent), the two limits, the ONE model call, the checks of the
    answer, then ``replaces_existing`` in the tenant session. No fetch runs,
    and nothing fetches ``suggested_document_url``. No session is open
    during the call. No log line holds the name or the answer of the model.
    """
    from acb_llm import routed

    if not routed.routing_is_on():
        raise _discover_http(api_discovery.Refused(503, "ai_unavailable"))
    await _discover_spend(org, member)
    try:
        draft, suggested = await api_discovery_ai.draft_from_name(member, name)
    except api_discovery.Refused as exc:
        _log.warning("api.discover_refused", mode="name", code=exc.code)
        raise _discover_http(exc) from None
    async with tenant_session(org) as db:
        replaces = await api_org_templates.holds(db, org, draft.template_id)
    _log.info("api.discover_draft", mode="name", host=draft.host, seen=draft.seen,
              kept=draft.kept, dropped=draft.dropped_count, truncated=draft.truncated)
    return draft.answer(replaces_existing=replaces, guessed=True,
                        suggested_document_url=suggested)


async def disconnect_org_template(org: str, provider: str) -> store.Connection | None:
    """Delete the template row and drop the sealed key of an org template.

    The Integrations console calls it for an ``api:<id>`` row whose id is
    not a T1 id. One transaction under the connect lock of the connect
    route, so a connect and a disconnect never interleave. It does not read
    the flag: the caller owns its gate. ``None`` when the org has no row.
    """
    template_id = provider.removeprefix("api:")
    async with tenant_session(org) as db:
        # The lock order of the connect: the org lock, then the provider lock.
        await db.execute(text(_LOCK_SQL), {"key": api_org_templates.org_lock_key(org)})
        await db.execute(text(_LOCK_SQL), {"key": f"api.connect:{org}:{provider}"})
        await api_org_templates.delete(db, org, template_id)
        row = await store.get(db, org, provider, OWNING_APP)
        if row is None or row.status == store.STATUS_DISCONNECTED:
            return row
        return await store.disconnect(db, org, row.id)


__all__ = [
    "SALESFORCE_PROVIDER",
    "connect_org_template",
    "disconnect_books",
    "disconnect_org_template",
    "disconnect_salesforce",
    "draft_org_template",
    "require_api_connections",
    "require_api_discovery",
    "router",
]
