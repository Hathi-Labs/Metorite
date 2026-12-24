"""Transport · accounts — connected WhatsApp Business numbers (list/create/delete).

``POST /whatsapp/accounts`` is the manual path. The member pastes the ids and a
token, Meta confirms them, and the row is saved with ``sync_status='importing'``.
The Embedded Signup path (``connect.embedded_signup``) uses the same
``persist_account``. It subscribes the app to the WABA as a hard step first, so
it saves its row as ``'live'`` (WS-20 WA-C2). There is no polling scheduler,
because Meta pushes events to the webhook. The manual path does not subscribe
the app, so it keeps ``'importing'`` (spec §12.3 F6, open).
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from acb_auth import UserContext, get_current_user
from acb_common import db_busy, get_logger
from fastapi import Depends, HTTPException
from gateway.routes.whatsapp import org_events as _org_events
from gateway.routes.whatsapp import reauth as _reauth
from gateway.routes.whatsapp.core import (
    WhatsAppAccountModel,
    _instantiate_provider,
    _tenant_session,
    router,
)
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import StatementError

_log = get_logger("gateway.whatsapp.accounts")

#: SQLSTATE of a unique violation.
_UNIQUE_VIOLATION = "23505"

#: The 409 detail of a number that is already connected, by anyone.
ALREADY_CONNECTED = "Number already connected"

#: The answer to a save that the database refused, for any other reason.
NOT_SAVED = "The number was not saved. Check the ids, then try again."


def _sqlstate(err: BaseException) -> str | None:
    """The SQLSTATE of ``err``, or of a driver error under it.

    SQLAlchemy wraps the driver error. psycopg carries ``sqlstate`` and the
    asyncpg adapter carries ``pgcode``, so the check walks ``orig`` and
    ``__cause__`` (the shape of ``email/transport/accounts._is_lock_timeout``).
    """
    seen: BaseException | None = err
    for _ in range(5):
        if seen is None:
            return None
        code = getattr(seen, "sqlstate", None) or getattr(seen, "pgcode", None)
        if code:
            return str(code)
        seen = getattr(seen, "orig", None) or seen.__cause__
    return None


async def _save_token(db: Any, sql: str, params: dict[str, Any]) -> Any:
    """Run a write that carries the ciphertext of a token, and return its row.

    Every such write goes through here (WS-20 WA-C4a, A13). The text of a
    failed statement holds its parameters, asyncpg quotes the value that it
    refuses, and a DETAIL of Postgres quotes the row. An error that leaves the
    route is logged with its traceback. So the error of the database stops
    here. The new error is raised outside the ``except``, so it holds no link
    to the old one."""
    try:
        return (await db.execute(text(sql), params)).fetchone()
    except StatementError as exc:
        code, kind = _sqlstate(exc), type(exc).__name__
        busy = db_busy.is_db_unavailable(exc)
    if code == _UNIQUE_VIOLATION:
        raise HTTPException(status_code=409, detail=ALREADY_CONNECTED)
    _log.error("whatsapp.account.save_failed", error_class=kind, sqlstate=code)
    if busy:
        db_busy.mark()
        raise HTTPException(
            status_code=503, headers={"Retry-After": "3"},
            detail="The number was not saved. Try again in a moment.")
    raise HTTPException(status_code=500, detail=NOT_SAVED)


class CreateAccountRequest(BaseModel):
    """The identifiers Embedded Signup returns, plus the system-user token."""
    phone_number: str
    phone_number_id: str
    waba_id: str | None = None
    display_name: str = ""
    webhook_verify_token: str | None = None
    credentials: dict[str, Any]     # {access_token, graph_version?}


#: Meta allows the coexistence history sync for 24 hours after the connect
#: (Meta, "Onboard WhatsApp Business app users"). WS-20 WA-C3 P4, P11.
HISTORY_SYNC_WINDOW = timedelta(hours=24)

#: The columns that every account read returns, so the list, the insert and
#: the model cannot disagree.
_ACCOUNT_COLUMNS = """id, phone_number, phone_number_id, waba_id,
                      display_name, avatar_color, sync_status, sync_error,
                      history_import_phase, quality_rating, last_synced_at,
                      is_default, provider, history_sync_state,
                      history_sync_error, history_import_progress, created_at"""


def history_sync_deadline(created_at: Any) -> datetime | None:
    """When the history sync window of an account closes, or None. Pure."""
    if not isinstance(created_at, datetime):
        return None
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return created_at + HISTORY_SYNC_WINDOW


class ConnectedAccountModel(WhatsAppAccountModel):
    """The answer of the manual connect. ``reconnected`` is true for a number
    of this member that Meta refused before (WS-20 WA-C4b), as in the answer
    of Embedded Signup. The page then never says that older chats are gone."""
    reconnected: bool = False


def _account_model(row: Any) -> WhatsAppAccountModel:
    from gateway.routes.whatsapp.transport.connect import history_sync_enabled
    from whatsapp_ingestion.providers.factory import retired_reason

    # A row of a retired provider can still store 'live'. It says so no more.
    retired = retired_reason(getattr(row, "provider", None))
    state = getattr(row, "history_sync_state", None)
    deadline = history_sync_deadline(getattr(row, "created_at", None))
    progress = getattr(row, "history_import_progress", None)
    return WhatsAppAccountModel(
        id=str(row.id),
        phone_number=row.phone_number,
        phone_number_id=row.phone_number_id,
        waba_id=row.waba_id,
        display_name=row.display_name or "",
        avatar_color=row.avatar_color or "#25D366",
        sync_status="disconnected" if retired else row.sync_status or "idle",
        sync_error=retired or row.sync_error,
        history_import_phase=row.history_import_phase or 0,
        quality_rating=row.quality_rating,
        last_synced_at=row.last_synced_at.isoformat() if row.last_synced_at else None,
        is_default=bool(row.is_default),
        provider=getattr(row, "provider", None) or "cloud",
        history_sync_state=state,
        history_sync_error=getattr(row, "history_sync_error", None),
        history_import_progress=int(progress) if progress is not None else None,
        history_sync_deadline=(
            deadline.isoformat() if state is not None and deadline else None),
        history_sync_available=history_sync_enabled(),
        needs_reconnect=_reauth.needs_reconnect(row),
    )


@router.get("/accounts", response_model=list[WhatsAppAccountModel])
async def list_accounts(user: UserContext = Depends(get_current_user)):
    """List the WhatsApp Business numbers connected by the current user."""
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(f"""SELECT {_ACCOUNT_COLUMNS}
                    FROM wa_accounts WHERE user_id = :uid
                    ORDER BY is_default DESC, created_at"""),
            {"uid": user.email or "anonymous"},
        )).fetchall()
        return [_account_model(r) for r in rows]


async def verify_cloud_number(
    phone_number_id: str, credentials: dict[str, Any],
) -> dict[str, Any]:
    """Prove that the supplied token can act for this Cloud API number.

    Meta's phone-number profile answers 200 only when the token holds the
    number. Returns that profile. A refusal answers 400 with Meta's own
    message, cleaned by ``friendly_meta_error``.

    WA-C1 review P1. The index of migration 230 makes the first claim of a
    number exclusive. Without this check, a member of org B could register
    org A's ``phone_number_id`` with any token. Org A's inbound would then go
    to org B, and org A would get 409 for good. Call it BEFORE the session
    opens, so no database connection waits on Meta.

    Round 3 of the review: the check reads ONLY the token from the caller's
    blob. A caller ``graph_version`` such as ``v21.0/<waba>/phone_numbers#``
    once turned the node read into an edge read that the caller's own token
    passed. So the version is the server's, and the number must be digits.
    """
    from whatsapp_ingestion.providers.factory import (
        is_phone_number_id,
        safe_graph_version,
    )

    if not is_phone_number_id(phone_number_id):
        raise HTTPException(
            status_code=400,
            detail="phone_number_id must be the numeric id that Meta shows.")
    token = credentials.get("access_token")
    if not token or not isinstance(token, str):
        raise HTTPException(status_code=400, detail="access_token required")
    creds = {
        "access_token": token,
        "phone_number_id": phone_number_id,
        "graph_version": safe_graph_version(
            os.environ.get("WHATSAPP_GRAPH_VERSION", "").strip() or None),
    }
    try:
        profile = await _instantiate_provider(
            "cloud_api", creds).get_phone_number_profile()
    except HTTPException:
        raise
    except Exception as exc:
        from gateway.routes.whatsapp.transport.connect import connect_error
        raise HTTPException(status_code=400, detail=connect_error(exc)) from exc
    if not isinstance(profile, dict):
        raise HTTPException(status_code=400, detail="Meta returned no profile.")
    # A node read on Graph always returns the `id` of the node. A missing id
    # means Meta read something that is not this number, such as an edge
    # list. A different id means the token answered for another number.
    if profile.get("id") != phone_number_id:
        raise HTTPException(
            status_code=400,
            detail="Meta answered for a different phone number id.")
    return profile


def _encrypt_credentials(
    credentials: dict[str, Any], phone_number_id: str, waba_id: str | None,
) -> str:
    """The encrypted blob of one account. Shared by :func:`persist_account`
    and :func:`reverify_org_account`, so both store the same shape."""
    creds = dict(credentials)
    creds["phone_number_id"] = phone_number_id
    creds.setdefault("waba_id", waba_id)
    # Defence in depth: keep a caller graph_version only when it is a plain
    # version. The provider also refuses a bad one when it reads the blob.
    from whatsapp_ingestion.providers.factory import safe_graph_version
    supplied_version = creds.pop("graph_version", None)
    if supplied_version and safe_graph_version(supplied_version) == supplied_version:
        creds["graph_version"] = supplied_version

    from acb_llm.key_store import get_key_store
    return get_key_store().encrypt(json.dumps(creds))


#: WS-WB WB-1b: the org's own org row of a number, in the bound org.
_OWN_ORG_ROW_SQL = """SELECT id FROM wa_accounts
    WHERE phone_number_id = :pnid AND provider = 'cloud_api'
      AND owner_kind = 'org'"""

#: The states that a connect resets: none, or a lapse of org_events.
_RESETS = ("(account_state IS NULL OR account_state IN ("
           + ", ".join(f"'{w}'" for w in sorted(_org_events.LAPSE_STATES)) + "))")

#: Verify the row again. A state of a lapse (or none) starts again: NULL,
#: because no event came since, at the time of this connect, so an event
#: older than the connect changes nothing. Any other state, such as a ban,
#: keeps its value and its time (delta review B).
#: WS-20 WA-C4a: the new token also ends `reauth_needed`. The row goes back to
#: `importing`, the first state of an org row. This reads no flag.
_REVERIFY_SQL = f"""UPDATE wa_accounts
    SET waba_id = :waba, credentials_encrypted = :creds,
        waba_verified_at = now(),
        sync_status = CASE WHEN sync_status = '{_reauth.REAUTH_NEEDED}'
                           THEN 'importing' ELSE sync_status END,
        sync_error = CASE WHEN sync_status = '{_reauth.REAUTH_NEEDED}'
                          THEN NULL ELSE sync_error END,
        account_state = CASE WHEN {_RESETS} THEN NULL ELSE account_state END,
        account_state_at = CASE WHEN {_RESETS} THEN now() ELSE account_state_at END,
        updated_at = now()
  WHERE id = :id
  RETURNING {_ACCOUNT_COLUMNS}"""


async def reverify_org_account(
    db: Any, *, phone_number_id: str, waba_id: str,
    credentials: dict[str, Any],
) -> Any | None:
    """Verify the org's OWN org row of *phone_number_id* again, or None when
    the bound org holds no such row (WS-WB WB-1b).

    *db* is bound, so FORCE RLS hides a row of another org: that org's
    INSERT then meets the index of migration 230 and gets 409. The caller
    holds the account lock and has checked the claims."""
    if not credentials.get("access_token"):
        raise HTTPException(status_code=400, detail="access_token required")
    own = (await db.execute(text(_OWN_ORG_ROW_SQL),
                            {"pnid": phone_number_id})).fetchone()
    if own is None:
        return None
    return await _save_token(db, _REVERIFY_SQL, {
        "id": own.id, "waba": waba_id,
        "creds": _encrypt_credentials(credentials, phone_number_id, waba_id),
    })


#: WS-20 WA-C4a: the member's OWN row of a number whose token Meta refused.
#: The row lock makes a mark that runs now wait, and it then finds the new
#: ciphertext.
_OWN_REFUSED_SQL = f"""SELECT id, waba_id FROM wa_accounts
    WHERE user_id = :uid AND phone_number_id = :pnid
      AND provider = 'cloud_api' AND owner_kind = 'member'
      AND sync_status = '{_reauth.REAUTH_NEEDED}'
    FOR UPDATE"""

#: The new token also ends the words that a refused token left in
#: ``history_sync_error`` (the two fixed texts of ``reauth.py``). Another
#: text stays. An org row never holds one, because the history sync serves a
#: member's row only.
_RECONNECT_SQL = f"""UPDATE wa_accounts
    SET credentials_encrypted = :creds, waba_id = :waba,
        sync_status = 'live', sync_error = NULL,
        history_sync_error = CASE WHEN history_sync_error IN (:words_call, :words_new)
                                  THEN NULL ELSE history_sync_error END,
        updated_at = now()
  WHERE id = :id AND user_id = :uid AND sync_status = '{_reauth.REAUTH_NEEDED}'
  RETURNING {_ACCOUNT_COLUMNS}"""


async def reconnect_member_account(
    db: Any, *, user_id: str, phone_number_id: str, waba_id: str | None,
    credentials: dict[str, Any],
) -> Any | None:
    """Save the new token in the member's own row of a number that Meta
    refused, or None when the member has no such row (WS-20 WA-C4a).

    Both member connect routes call it before :func:`persist_account`, after
    Meta confirmed the token for this number. The row id, the chats, the name
    and the history state stay. A number that is not marked gives None, and
    the insert then answers 409 as before. It reads no flag, so a flip back
    leaves no number stuck. The caller owns the transaction."""
    if not credentials.get("access_token"):
        return None
    own = (await db.execute(text(_OWN_REFUSED_SQL), {
        "uid": user_id, "pnid": phone_number_id})).fetchone()
    if own is None:
        return None
    waba = waba_id or own.waba_id
    return await _save_token(db, _RECONNECT_SQL, {
        "id": own.id, "uid": user_id, "waba": waba,
        "words_call": _reauth.WORDS_CALL, "words_new": _reauth.WORDS_NEW_TOKEN,
        "creds": _encrypt_credentials(credentials, phone_number_id, waba),
    })


async def persist_account(
    db: Any,
    *,
    user_id: str | None,
    phone_number: str,
    phone_number_id: str,
    waba_id: str | None,
    display_name: str,
    credentials: dict[str, Any],
    webhook_verify_token: str | None,
    verified_profile: dict[str, Any],
    sync_status: str = "importing",
    history_sync_state: str | None = None,
    owner_kind: str = "member",
    waba_verified: bool = False,
) -> Any:
    """Encrypt the credentials + insert a wa_account, returning the row. Shared by
    the manual create route AND the Embedded Signup flow (W12) so both write the
    number the same way. Raises 409 if anyone already connected the number.
    Caller owns the transaction (commit).

    ``verified_profile`` is required and has no default. It is the profile
    that Meta returned for this token and this number, from
    ``verify_cloud_number`` or from the Embedded Signup check. So no path can
    insert a Cloud API row that Meta did not confirm (WA-C1 review P1).

    ``sync_status`` is the first status of the row. The Embedded Signup path
    passes ``'live'``, because it subscribed the app to the WABA before it
    calls this. The manual path keeps the default (WS-20 WA-C2 P3).

    ``history_sync_state`` is ``'pending'`` for a coexistence row, and None
    for every other row (WS-20 WA-C3 P3). The sync call runs after this.

    The read-first check below sees only this member's rows in this tenant.
    Under FORCE RLS a row of another member or another org is invisible to it.
    The INSERT then meets a unique index, and the member gets the same 409,
    never a 500. Two indexes can refuse it: migration 102's
    ``UNIQUE (user_id, phone_number_id)``, and WA-C1's platform-wide index on a
    Cloud API ``phone_number_id`` (F7). The violation aborts the transaction,
    so the caller's session rolls back on the raised 409.

    WS-WB WB-1b (``whatsapp_bots.md`` §14.3). ``owner_kind='org'`` saves an
    org number: ``user_id`` must be None, the row is never a member's
    default, and ``waba_verified`` sets ``waba_verified_at``. Only the org
    connect (``routes/whatsapp/org_numbers.py``) passes them, after Meta
    listed the number under the account id, under the account lock. A member
    row never gets ``waba_verified_at``, so it never answers the resolver."""
    if not credentials.get("access_token"):
        raise HTTPException(status_code=400, detail="access_token required")
    if not isinstance(verified_profile, dict):
        raise TypeError("persist_account needs the profile Meta verified")
    org_row = owner_kind == "org"
    if owner_kind not in ("member", "org"):
        raise ValueError(f"unknown owner_kind {owner_kind!r}")
    if org_row != (user_id is None):
        raise ValueError("an org row has no user_id, and a member row has one")
    if waba_verified and not (org_row and waba_id):
        raise ValueError("only an org row with an account id is verified")

    # The provider reads phone_number_id/waba_id from the creds blob — fold them
    # in so the stored blob is self-contained. The number is the one Meta
    # verified, so a blob cannot name a second number.
    encrypted = _encrypt_credentials(credentials, phone_number_id, waba_id)

    if org_row:
        # An org row has no member, so it is nobody's default. The index of
        # migration 230 refuses a number that any row holds.
        is_first = False
    else:
        existing = (await db.execute(
            text("""SELECT id FROM wa_accounts
                    WHERE user_id = :uid AND phone_number_id = :pnid"""),
            {"uid": user_id, "pnid": phone_number_id},
        )).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail=ALREADY_CONNECTED)

        # First account for this user becomes the default.
        is_first = (await db.execute(
            text("SELECT COUNT(*) FROM wa_accounts WHERE user_id = :uid"),
            {"uid": user_id},
        )).scalar() == 0

    # The member INSERT is the one of WS-20, column for column. The org
    # INSERT adds `owner_kind` and `waba_verified_at` (WB-1b).
    # An org row starts with no state (no event came), at the time of the
    # connect, so an account event older than the connect changes no state
    # of it (WB-1b, delta review B).
    org_columns = ", owner_kind, waba_verified_at, account_state_at" if org_row else ""
    org_values = (", 'org', CASE WHEN CAST(:verified AS boolean) THEN now() END,"
                  " now()" if org_row else "")
    params = {"id": str(uuid4()), "uid": user_id,
              "phone": phone_number, "pnid": phone_number_id,
              "waba": waba_id, "name": display_name, "creds": encrypted,
              "verify": webhook_verify_token, "sync_status": sync_status,
              "is_default": is_first, "history_sync_state": history_sync_state}
    if org_row:
        params["verified"] = bool(waba_verified)
    return await _save_token(db, f"""INSERT INTO wa_accounts
              (id, user_id, phone_number, phone_number_id, waba_id,
               display_name, credentials_encrypted, webhook_verify_token,
               sync_status, is_default, history_sync_state{org_columns})
            VALUES
              (:id, :uid, :phone, :pnid, :waba, :name, :creds, :verify,
               :sync_status, :is_default, :history_sync_state{org_values})
            RETURNING {_ACCOUNT_COLUMNS}""", params)


@router.post("/accounts", response_model=ConnectedAccountModel, status_code=201)
async def create_account(
    req: CreateAccountRequest, user: UserContext = Depends(get_current_user),
):
    """Register a WhatsApp Business number (the manual / guided-wizard path).

    Meta must confirm the supplied token for this number first. Then the
    session opens (WA-C1 review P1). A number of this member that Meta refused
    comes back in place (WS-20 WA-C4a)."""
    profile = await verify_cloud_number(req.phone_number_id, req.credentials)
    async with _tenant_session() as db:
        row = await reconnect_member_account(
            db, user_id=user.email or "anonymous",
            phone_number_id=req.phone_number_id, waba_id=req.waba_id,
            credentials=req.credentials)
        reconnected = row is not None
        if row is None:
            row = await persist_account(
                db, user_id=user.email or "anonymous",
                phone_number=req.phone_number, phone_number_id=req.phone_number_id,
                waba_id=req.waba_id, display_name=req.display_name,
                credentials=req.credentials,
                webhook_verify_token=req.webhook_verify_token,
                verified_profile=profile,
            )
        return ConnectedAccountModel(
            **_account_model(row).model_dump(), reconnected=reconnected)


@router.delete("/accounts/{account_id}", status_code=204)
async def delete_account(
    account_id: str, user: UserContext = Depends(get_current_user),
):
    """Disconnect a number. This deletes the account row, and every ``wa_*``
    table that keys on it cascades, so the chats, messages, contacts and media
    go with it. The UI confirm and the privacy policy (``site/privacy.html``,
    section 9) both say so."""
    async with _tenant_session() as db:
        result = await db.execute(
            text("DELETE FROM wa_accounts WHERE id = :id AND user_id = :uid"),
            {"id": account_id, "uid": user.email or "anonymous"},
        )
        # A miss deleted nothing, so the 404's rollback discards an empty
        # transaction — same outcome as the old commit-then-404 ordering.
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Account not found")
