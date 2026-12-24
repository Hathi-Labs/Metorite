"""WS-WB WB-1b — the verified connect of an org WhatsApp number.

Spec: ``project-docs/specs/whatsapp_bots.md`` §9.7 and §14.3 (WB-1b).

``POST /whatsapp/org/numbers`` saves a ``wa_accounts`` row with
``owner_kind = 'org'``, no ``user_id`` and ``waba_verified_at`` set. Only this
route sets ``waba_verified_at``, and the resolver
``wa_org_accounts_for_waba_id`` reads only rows that carry it. So an account
event of the webhook resolves only to an org whose account id Meta confirmed.

Who may call it: ``feature:whatsapp`` (the router of the package) and
``integrations:manage``, the one right of an org connection
(``integrations_console.md`` §3.5). The org comes from the session, never
from the body (contract R11).

The order is the contract:

1. Refuse with 403 when ``WHATSAPP_BOTS_ORGS`` does not hold the org
   (``org_events.bots_enabled``, the one reader of the flag).
2. The number id and the account id must be digits. Meta confirms the token
   for the number (``verify_cloud_number``).
3. Meta lists the numbers of the account id. The list must hold the number.
4. One bound transaction takes a GLOBAL advisory lock on the account id. The
   key holds no org, so two orgs that connect one account at once take turns.
5. Under the lock, the resolver names each org that holds a verified row of
   the account. Another org gives 409 ``waba_claimed``.
6. ``reverify_org_account`` verifies the org's own row of the number
   again, else ``persist_account`` saves a new org row.
7. The resolver must now return the new row and only this org. Else the
   route answers 503 and the transaction rolls back (fail closed).

Meta is called before the session opens, so no connection waits on Meta. The
route never starts the history sync and never calls ``smb_app_data``. It does
not subscribe the app to the account: WB-3 adds Embedded Signup and that step.

``POST /whatsapp/org/numbers/{account_id}/reconnect`` (WS-20 WA-C4a) saves a
new token for an org number that is already there. The body holds only the
token. Both ids come from the row, and then the same seven steps run.
"""

from __future__ import annotations

import os
from typing import Any
from uuid import UUID

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.routes.integrations import MANAGE_PERMISSION
from gateway.routes.whatsapp import org_events, reauth
from gateway.routes.whatsapp.core import _tenant_session, router
from pydantic import BaseModel
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_numbers")

#: The one advisory lock idiom of the repo, with a key that holds no org.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"

#: The orgs that hold a verified org row of an account, across every tenant.
_CLAIMS_SQL = """SELECT DISTINCT organization_id
                   FROM public.wa_org_accounts_for_waba_id(:waba)"""

#: The rows that the resolver returns for an account, after the insert.
_SEEN_SQL = """SELECT account_id, organization_id
                 FROM public.wa_org_accounts_for_waba_id(:waba)"""

#: The 503 when the resolver cannot see the row that the connect saved.
RESOLVER_BLIND = {"code": "resolver_blind",
                  "message": "The number could not be checked against other "
                             "organizations. Nothing was saved. Try again later."}

#: The 400 when the number may be on a page that the connect did not read.
LIST_TOO_LONG = ("This WhatsApp Business account lists more numbers than "
                 "the connect can read, and the read did not reach this "
                 "number. Contact support.")

#: The 403 of an org that is not on the flag.
BOTS_OFF = {"code": "whatsapp_bots_off",
            "message": "WhatsApp bots are not turned on for this organization."}
#: The 409 of an account that another org verified first.
WABA_CLAIMED = {"code": "waba_claimed",
                "message": "Another organization already connected this "
                           "WhatsApp Business account."}


def lock_key(waba_id: str) -> str:
    """The key of the global lock on one account id. Pure."""
    return f"wa_waba_verify:{waba_id}"


class OrgNumberConnect(BaseModel):
    """What an admin sends. The token is the system-user token of the
    account. No field names an org."""
    phone_number_id: str
    waba_id: str
    access_token: str
    display_name: str = ""


class OrgNumberReconnect(BaseModel):
    """The one thing an admin sends to connect an org number again. No other
    key is read. An unknown key is not refused, because the refusal would name
    the key, and a token can sit there. The router keeps the refused value out
    of a 422 (``gateway/no_echo.py``)."""
    access_token: str


class OrgNumberOut(BaseModel):
    account_id: str
    phone_number: str
    display_name: str
    waba_id: str
    waba_verified: bool


def _org(user: UserContext) -> str:
    if not user.organization_id:
        raise HTTPException(status_code=403,
                            detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


async def _meta_lists_number(waba_id: str, phone_number_id: str, token: str) -> None:
    """Meta's numbers of the account must hold the number, or 400."""
    from gateway.routes.whatsapp.transport.connect import (
        connect_error,
        list_waba_phone_numbers,
        meta_error_fields,
    )
    from whatsapp_ingestion.providers.factory import safe_graph_version

    gv = safe_graph_version(
        os.environ.get("WHATSAPP_GRAPH_VERSION", "").strip() or None)
    try:
        numbers = await list_waba_phone_numbers(waba_id, token, gv)
    except Exception as exc:
        _log.info("whatsapp.org_connect.list_failed", **meta_error_fields(exc))
        raise HTTPException(status_code=400, detail=connect_error(exc)) from exc
    ids = {str(n.get("id")) for n in numbers if isinstance(n.get("id"), str | int)}
    if phone_number_id not in ids:
        if getattr(numbers, "truncated", False):
            raise HTTPException(status_code=400, detail=LIST_TOO_LONG)
        raise HTTPException(
            status_code=400,
            detail="Meta does not list this number in this WhatsApp Business account.")


def resolver_sees(row_id: str, organization_id: str, seen: list[Any]) -> bool:
    """The fail-closed check after the save (WB-1b F5). Pure. True only when
    the resolver returns the saved row AND names no org but this one."""
    return (str(row_id) in {str(r.account_id) for r in seen}
            and {str(r.organization_id) for r in seen} == {organization_id})


async def assert_resolver_sees(db: Any, *, row_id: str, organization_id: str,
                               waba_id: str) -> None:
    """Read the resolver in the locked transaction, or raise 503. The claim
    read trusts "no row" to mean "no claim", and a resolver that cannot see
    through RLS (the definer policy gone) also answers no row. The raise
    rolls the save back."""
    seen = (await db.execute(text(_SEEN_SQL), {"waba": waba_id})).fetchall()
    if not resolver_sees(row_id, organization_id, seen):
        _log.error("whatsapp.org_connect.resolver_blind", waba_id=waba_id)
        raise HTTPException(status_code=503, detail=RESOLVER_BLIND)


async def claim_and_save(
    db: Any, *, organization_id: str, waba_id: str, phone_number_id: str,
    phone_number: str, display_name: str, token: str, profile: dict[str, Any],
) -> Any:
    """Steps 4 to 7 in *db*, which is bound to *organization_id*. The caller
    owns the transaction, so the lock holds until its commit."""
    from gateway.routes.whatsapp.transport.accounts import (
        persist_account,
        reverify_org_account,
    )

    await db.execute(text(_LOCK_SQL), {"key": lock_key(waba_id)})
    owners = {str(r.organization_id) for r in (
        await db.execute(text(_CLAIMS_SQL), {"waba": waba_id})).fetchall()}
    if owners - {organization_id}:
        _log.warning("whatsapp.org_connect.waba_claimed", waba_id=waba_id)
        raise HTTPException(status_code=409, detail=WABA_CLAIMED)
    credentials = {"access_token": token, "waba_id": waba_id, "onboarding": "cloud"}
    # The org's own org row of this number, for example after its claim
    # lapsed, is verified again in place. A row of another org stays hidden
    # by RLS, so the INSERT below meets the index of migration 230: 409.
    row = await reverify_org_account(
        db, phone_number_id=phone_number_id, waba_id=waba_id,
        credentials=credentials)
    if row is None:
        row = await persist_account(
            db, user_id=None, phone_number=phone_number,
            phone_number_id=phone_number_id, waba_id=waba_id,
            display_name=display_name, credentials=credentials,
            webhook_verify_token=os.environ.get("WHATSAPP_VERIFY_TOKEN") or None,
            verified_profile=profile, owner_kind="org", waba_verified=True)
    await assert_resolver_sees(db, row_id=str(row.id),
                               organization_id=organization_id, waba_id=waba_id)
    return row


@router.post("/org/numbers", response_model=OrgNumberOut, status_code=201,
             dependencies=[require_permission(MANAGE_PERMISSION)])
async def connect_org_number(
    req: OrgNumberConnect, user: UserContext = Depends(get_current_user),
):
    """Connect an org number after Meta confirms the number and its account."""
    from gateway.routes.whatsapp.transport.accounts import verify_cloud_number
    from whatsapp_ingestion.providers.factory import is_phone_number_id

    org = _org(user)
    if not org_events.bots_enabled(org):
        raise HTTPException(status_code=403, detail=BOTS_OFF)
    waba_id = req.waba_id.strip()
    phone_number_id = req.phone_number_id.strip()
    token = req.access_token.strip()
    # Both ids go into a Graph URL path, so they must be digits before any call.
    if not is_phone_number_id(waba_id):
        raise HTTPException(
            status_code=400, detail="waba_id must be the numeric id that Meta shows.")
    profile = await verify_cloud_number(phone_number_id, {"access_token": token})
    await _meta_lists_number(waba_id, phone_number_id, token)

    phone = str(profile.get("display_phone_number") or "")
    display = (req.display_name.strip() or str(profile.get("verified_name") or "")
               or "WhatsApp")
    async with _tenant_session() as db:
        row = await claim_and_save(
            db, organization_id=org, waba_id=waba_id,
            phone_number_id=phone_number_id, phone_number=phone,
            display_name=display, token=token, profile=profile)
    _log.info("whatsapp.org_connect.saved", account_id=str(row.id))
    return OrgNumberOut(account_id=str(row.id), phone_number=row.phone_number or "",
                        display_name=row.display_name or "", waba_id=waba_id,
                        waba_verified=True)


#: The ids of one org number of the bound org. RLS hides a row of another org.
_RECONNECT_ROW_SQL = """SELECT phone_number_id, waba_id FROM wa_accounts
    WHERE id = CAST(:id AS uuid) AND provider = 'cloud_api'
      AND owner_kind = 'org'"""


@router.post("/org/numbers/{account_id}/reconnect", response_model=OrgNumberOut,
             dependencies=[require_permission(MANAGE_PERMISSION)])
async def reconnect_org_number(
    account_id: str, req: OrgNumberReconnect,
    user: UserContext = Depends(get_current_user),
):
    """Save a new token for an org number that is already connected (WS-20
    WA-C4a). The right, the flag, the checks of Meta, the lock and the save
    are the ones of :func:`connect_org_number`."""
    from gateway.routes.whatsapp.transport.accounts import verify_cloud_number
    from whatsapp_ingestion.providers.factory import is_phone_number_id
    from whatsapp_ingestion.providers.failure import token_refusal

    org = _org(user)
    if not org_events.bots_enabled(org):
        raise HTTPException(status_code=403, detail=BOTS_OFF)
    try:
        own_id = str(UUID(account_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Account not found") from None
    async with _tenant_session() as db:
        own = (await db.execute(
            text(_RECONNECT_ROW_SQL), {"id": own_id})).fetchone()
    if own is None or not is_phone_number_id(own.waba_id or ""):
        raise HTTPException(status_code=404, detail="Account not found")
    token = req.access_token.strip()
    try:
        profile = await verify_cloud_number(own.phone_number_id, {"access_token": token})
        await _meta_lists_number(own.waba_id, own.phone_number_id, token)
    except HTTPException as err:
        if err.__cause__ is not None and token_refusal(err.__cause__) is not None:
            raise HTTPException(status_code=400, detail=reauth.WORDS_NEW_TOKEN) from None
        raise
    async with _tenant_session() as db:
        row = await claim_and_save(
            db, organization_id=org, waba_id=own.waba_id,
            phone_number_id=own.phone_number_id,
            phone_number=str(profile.get("display_phone_number") or ""),
            display_name=str(profile.get("verified_name") or "") or "WhatsApp",
            token=token, profile=profile)
        if str(row.id) != own_id:
            # The row went away during the calls. Save no new row for it.
            raise HTTPException(status_code=404, detail="Account not found")
    _log.info("whatsapp.org_connect.reconnected", account_id=str(row.id))
    return OrgNumberOut(account_id=str(row.id), phone_number=row.phone_number or "",
                        display_name=row.display_name or "", waba_id=own.waba_id,
                        waba_verified=True)
