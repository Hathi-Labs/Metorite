"""Transport · folders & labels — folder/label listing and per-folder backfill."""

from __future__ import annotations

import json
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from email_ingestion import import_window
from email_ingestion import storage as ingest_storage
from email_ingestion.persist import refusal_class
from email_ingestion.providers.base import FolderCheckIncomplete
from fastapi import Depends, HTTPException
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import (
    _instantiate_provider,
    _log,
    _persist_rotated_creds,
    _tenant_session,
    _upsert_message,
    router,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from pydantic import BaseModel, Field
from sqlalchemy import text


class BackfillRequest(BaseModel):
    folder: str = "inbox"
    page_token: str | None = None
    max_pages: int = Field(default=3, ge=1, le=10)


class CreateFolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class LabelInfo(BaseModel):
    """A user-applicable label/category with its canonical colour token."""
    name: str
    # 'preset0'..'preset24' (see providers/label_colors.py) or null if unset.
    color: str | None = None


class SetLabelColorRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    color: str = Field(pattern=r"^preset(2[0-4]|1[0-9]|[0-9])$")


#: The answer of a folder or label list for a mailbox with no live credential.
NO_CREDENTIAL = "This mailbox has no working sign-in at the provider, so its folders cannot be read."


def _stored_credentials(store: Any, blob: Any, account_id: str, route: str) -> dict[str, Any] | None:
    """The decrypted credential of a mailbox, or None when it holds none.

    Task 6315. A seeded demo mailbox (``scripts/demo_seed/aroh_mfg/email.py``,
    point 3) stores a placeholder that is not a Fernet token, so ``decrypt``
    raises. A real mailbox does the same after a key change. The folder and
    label lists then answer 409 (``NO_CREDENTIAL``), not a 500 and not an empty
    list: an empty list would make the email agent say that the mailbox has no
    folder. The UI keeps its default folders on any error that is not 401/403.
    The warning names the account, so the cause stays visible in the log.
    """
    try:
        creds = json.loads(store.decrypt(blob))
    except Exception as exc:  # InvalidToken, a bad blob, bad JSON
        _log.warning(f"{route}.no_credential", account_id=account_id, error=type(exc).__name__)
        return None
    return creds if isinstance(creds, dict) else None


class EmailFolderModel(BaseModel):
    provider_folder_id: str
    name: str
    type: str = "system"  # 'system' | 'user'
    message_count: int = 0
    unread_count: int = 0


@router.get("/accounts/{account_id}/folders", response_model=list[EmailFolderModel])
async def list_folders(
    account_id: str,
    user: UserContext = Depends(get_current_user),
):
    """List folders/labels for a connected email account.

    Fetches live from the provider (Gmail labels, Outlook folders, IMAP mailboxes)
    so the UI always shows the current folder structure.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        try:
            result = await db.execute(
                text(
                    """SELECT provider, credentials_encrypted
                       FROM email_accounts
                       WHERE id = :id AND """
                    + mailbox_predicate(uid="user_id", level="read")
                ),
                {"id": account_id, "user_id": user.email or "anonymous"},
            )
            row = result.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Account not found")

            # Decrypt credentials
            from acb_llm.key_store import get_key_store
            store = get_key_store()
            creds = _stored_credentials(store, row.credentials_encrypted, account_id, "list_folders")
            if creds is None:
                raise HTTPException(status_code=409, detail=NO_CREDENTIAL)

            # Instantiate provider
            provider = _instantiate_provider(row.provider, creds)

            # Authenticate and fetch folders
            if not await provider.authenticate():
                raise HTTPException(
                    status_code=401,
                    detail="Email account authentication failed — token may have expired",
                )

            folders = await provider.list_folders()

            # Persist rotated OAuth tokens so a later sync doesn't reuse a stale one.
            if provider.credentials_dirty():
                await db.execute(
                    text(
                        """UPDATE email_accounts
                           SET credentials_encrypted = :creds, updated_at = now()
                           WHERE id = :id"""
                    ),
                    {
                        "id": account_id,
                        "creds": store.encrypt(
                            json.dumps(provider.export_credentials())
                        ),
                    },
                )

            return [
                EmailFolderModel(
                    provider_folder_id=f.provider_folder_id,
                    name=f.name,
                    type=f.type,
                    message_count=f.message_count,
                    unread_count=f.unread_count,
                )
                for f in folders
            ]
        except HTTPException:
            raise
        except Exception as exc:
            _log.error("list_folders.failed", account_id=account_id, error=str(exc)[:200])
            raise HTTPException(
                status_code=500,
                detail=f"Failed to list folders: {str(exc)}",
            )


@router.post(
    "/accounts/{account_id}/folders", response_model=EmailFolderModel
)
async def create_folder(
    account_id: str,
    req: CreateFolderRequest,
    user: UserContext = Depends(get_current_user),
):
    """Create (or reuse) a folder/label on the connected account and persist it.

    Backs the rule editor's "Create new folder" affordance.  Idempotent — the
    provider returns the existing folder if one with the same name already
    exists (Outlook get-or-create, Gmail label create).
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        try:
            row = (await db.execute(
                text(
                    """SELECT provider, credentials_encrypted
                       FROM email_accounts
                       WHERE id = :id AND """
                    + mailbox_predicate(uid="user_id", level="send")
                ),
                {"id": account_id, "user_id": user.email or "anonymous"},
            )).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Account not found")

            from acb_llm.key_store import get_key_store
            store = get_key_store()
            creds = json.loads(store.decrypt(row.credentials_encrypted))
            provider = _instantiate_provider(row.provider, creds)
            if not await provider.authenticate():
                raise HTTPException(
                    status_code=401,
                    detail="Email account authentication failed — reconnect.",
                )

            try:
                folder = await provider.create_folder(req.name)
            except NotImplementedError:
                raise HTTPException(
                    status_code=400,
                    detail="This account type doesn't support creating folders.",
                )
            except FolderCheckIncomplete as exc:
                raise HTTPException(
                    status_code=502,
                    detail=(
                        branded("Outlook did not answer when Metorite checked your "
                        "folders, so no folder was made. Try again in a minute.")
                    ),
                ) from exc

            # Mirror into email_folders so the folder is queryable immediately.
            await db.execute(
                text(
                    """INSERT INTO email_folders
                         (account_id, provider_folder_id, name, type)
                       VALUES (:aid, :pid, :name, :type)
                       ON CONFLICT (account_id, provider_folder_id)
                       DO UPDATE SET name = EXCLUDED.name"""
                ),
                {"aid": account_id, "pid": folder.provider_folder_id,
                 "name": folder.name, "type": folder.type},
            )
            await _persist_rotated_creds(db, store, account_id, provider)

            return EmailFolderModel(
                provider_folder_id=folder.provider_folder_id,
                name=folder.name,
                type=folder.type,
                message_count=folder.message_count,
                unread_count=folder.unread_count,
            )
        except HTTPException:
            raise
        except Exception as exc:
            _log.error(
                "create_folder.failed", account_id=account_id, error=str(exc)[:200]
            )
            raise HTTPException(
                status_code=500, detail=f"Failed to create folder: {str(exc)}"
            )


@router.get("/accounts/{account_id}/labels", response_model=list[LabelInfo])
async def list_labels(
    account_id: str,
    user: UserContext = Depends(get_current_user),
):
    """List user-applicable labels/categories (with colours) for an account.

    Each entry is ``{name, color}`` where ``color`` is a canonical preset token
    ('preset0'..'preset24') or null. Gmail = user labels, Outlook = master
    categories, IMAP = none.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        try:
            result = await db.execute(
                text(
                    """SELECT provider, credentials_encrypted
                       FROM email_accounts
                       WHERE id = :id AND """
                    + mailbox_predicate(uid="user_id", level="read")
                ),
                {"id": account_id, "user_id": user.email or "anonymous"},
            )
            row = result.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Account not found")

            from acb_llm.key_store import get_key_store
            store = get_key_store()
            creds = _stored_credentials(store, row.credentials_encrypted, account_id, "list_labels")
            if creds is None:
                raise HTTPException(status_code=409, detail=NO_CREDENTIAL)

            try:
                provider = _instantiate_provider(row.provider, creds)
            except HTTPException:
                # list_labels degrades gracefully for an unknown provider.
                return []

            if not await provider.authenticate():
                raise HTTPException(
                    status_code=401,
                    detail="Email account authentication failed — reconnect.",
                )
            labels = await provider.list_labels()

            if provider.credentials_dirty():
                await db.execute(
                    text(
                        """UPDATE email_accounts
                           SET credentials_encrypted = :creds, updated_at = now()
                           WHERE id = :id"""
                    ),
                    {
                        "id": account_id,
                        "creds": store.encrypt(
                            json.dumps(provider.export_credentials())
                        ),
                    },
                )
            return labels
        except HTTPException:
            raise
        except Exception as exc:
            _log.error("list_labels.failed", account_id=account_id, error=str(exc)[:200])
            raise HTTPException(status_code=500, detail=f"Failed to list labels: {exc}")


@router.patch("/accounts/{account_id}/labels", response_model=LabelInfo)
async def set_label_color(
    account_id: str,
    req: SetLabelColorRequest,
    user: UserContext = Depends(get_current_user),
):
    """Set a label/category's colour on the provider (Gmail label / Outlook
    master category). The colour is a canonical preset token; it round-trips to
    the real mailbox. No-op for providers without label colours (IMAP)."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        try:
            result = await db.execute(
                text(
                    """SELECT provider, credentials_encrypted
                       FROM email_accounts
                       WHERE id = :id AND """
                    + mailbox_predicate(uid="user_id", level="send")
                ),
                {"id": account_id, "user_id": user.email or "anonymous"},
            )
            row = result.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Account not found")

            from acb_llm.key_store import get_key_store
            store = get_key_store()
            creds = json.loads(store.decrypt(row.credentials_encrypted))
            provider = _instantiate_provider(row.provider, creds)

            if not await provider.authenticate():
                raise HTTPException(
                    status_code=401,
                    detail="Email account authentication failed — reconnect.",
                )
            await provider.set_label_color(req.name, req.color)
            await _persist_rotated_creds(db, store, account_id, provider)
            return LabelInfo(name=req.name, color=req.color)
        except HTTPException:
            raise
        except Exception as exc:
            _log.error(
                "set_label_color.failed", account_id=account_id, error=str(exc)[:200]
            )
            raise HTTPException(
                status_code=500, detail=f"Failed to set label colour: {exc}"
            )


#: Task 4100 (review P1): the canonical folders whose old IMAP rows the
#: backfill re-keys. Before task 4100 the backfill stored a Sent or Drafts mail
#: under its bare UID, and the folder as the lower-case canonical key. Only the
#: backfill writes these two exact values: the INBOX sync writes ``DRAFTS`` in
#: upper case, and ``MOVE_REFUSED_FOLDERS`` stops a local move into them. Other
#: folders are not safe to re-key: a local trash or archive of an INBOX row
#: writes ``trash`` or ``archive`` and keeps the INBOX UID.
_IMAP_REKEY_FOLDERS = ("sent", "drafts")

_REKEY_LEGACY_IMAP_SQL = text(
    """UPDATE email_messages SET provider_message_id = :mailbox || ':' || provider_message_id,
              updated_at = now()
        WHERE account_id = CAST(:aid AS uuid)
          AND folder = :canon
          AND provider_message_id ~ '^[0-9]+$'
          AND NOT EXISTS (
              SELECT 1 FROM email_messages e
               WHERE e.account_id = CAST(:aid AS uuid)
                 AND e.provider_message_id
                     = :mailbox || ':' || email_messages.provider_message_id)""")


async def _rekey_legacy_imap_rows(db: Any, account_id: str, canon: str,
                                  mailbox: str) -> None:
    """Give each old bare-UID IMAP row of ``canon`` its new id (task 4100).

    The new id is ``<mailbox>:<uid>`` (``imap.imap_message_id``). So the
    backfill that runs next updates the old row, and the mail never shows
    twice. A row whose new id already exists stays as it is."""
    if not mailbox or mailbox.upper() == "INBOX":
        return
    await db.execute(_REKEY_LEGACY_IMAP_SQL,
                     {"aid": account_id, "canon": canon, "mailbox": mailbox})


#: Task 5225: the date of the stored row with the LOWEST IMAP UID of a folder.
#: INBOX rows hold a bare UID, and each other folder holds ``<mailbox>:<uid>``
#: (task 4100). It reads the lowest UID and not the oldest date, because one
#: old mail that a client moved in later has a high UID, and a start at its
#: date would skip every mail between.
_IMAP_OLDER_START_SQL = text(
    """SELECT received_at FROM email_messages
        WHERE account_id = CAST(:aid AS uuid)
          AND lower(folder) = :canon
          AND received_at IS NOT NULL
          AND provider_message_id ~ :pattern
        ORDER BY CAST(substring(provider_message_id from '[0-9]+$') AS numeric)
        LIMIT 1""")


async def _first_page_token(
    db: Any, account_id: str, canon: str, kind: str, provider: Any,
    page_token: str | None,
) -> str | None:
    """The first page token of a "Load older" request.

    ``page_token`` when the client sends one, and for each provider that is
    not IMAP. For IMAP with no token (task 5225), the pages start at the mail
    that is stored, and not at the newest mail, so the first click loads older
    mail. None, so the newest page, when the folder holds no row with a UID."""
    if page_token or kind != "imap":
        return page_token
    pattern = "^[0-9]+$" if canon == "inbox" else "^.*:[0-9]+$"
    row = (await db.execute(
        _IMAP_OLDER_START_SQL,
        {"aid": account_id, "canon": canon, "pattern": pattern},
    )).fetchone()
    oldest = getattr(row, "received_at", None)
    return None if oldest is None else provider.older_than_token(oldest)


@router.post("/accounts/{account_id}/backfill")
async def backfill_folder(
    account_id: str,
    req: BackfillRequest,
    user: UserContext = Depends(get_current_user),
):
    """Fetch OLDER messages for a folder from the provider and persist them.

    The list view is DB-backed and the initial sync only grabs the newest
    ~100 per folder, so this pages further back through the provider's history
    on demand.  Returns the next page token so the client can keep loading
    older mail until ``exhausted`` is true.

    The ceiling of 180 days binds this path too (D-EM-10, EM-T6a). It writes
    no message older than the ceiling. The pages come newest first, so the
    first page that reaches below the ceiling is the last page, and the answer
    then reads ``exhausted``.

    The storage limit binds this path too (WS-17 EM-T6c review round 1). At
    or over the limit, it writes nothing and makes no provider call, and the
    answer reads ``exhausted``. The list then stops its paging and shows no
    error. Under the limit, it can load again mail that a removal took out,
    down to the ceiling. That is an agent decision that the owner can
    reverse (§10.4.7, EM-T6c).

    IMAP (task 5225): with no ``page_token``, the pages start at the stored
    mail (``_first_page_token``), and each next token is the lowest UID read.
    The Drafts folder of an IMAP mailbox gives nothing: no provider call, no
    write, and ``exhausted`` (§10.4.18).
    """
    from email_ingestion.providers.base import canonical_folder

    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        try:
            result = await db.execute(
                text(
                    """SELECT provider, credentials_encrypted, stored_bytes
                       FROM email_accounts
                       WHERE id = :id AND """
                    # An import spends the storage of the mailbox: send.
                    + mailbox_predicate(uid="user_id", level="send")
                ),
                {"id": account_id, "user_id": user.email or "anonymous"},
            )
            row = result.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Account not found")
            # Task 5225: no IMAP Drafts mail comes in, because the send and the
            # edit of such a row can lose data (§10.4.18). The answer is that of
            # the storage limit, so the list stops and shows no error.
            if row.provider == "imap" and canonical_folder(req.folder) == "drafts":
                _log.info("backfill.imap_drafts_refused", account_id=account_id)
                return {"synced": 0, "next_page_token": None, "exhausted": True}
            if ingest_storage.at_limit(getattr(row, "stored_bytes", None)):
                _log.info("backfill.storage_limit", account_id=account_id,
                          stored_bytes=row.stored_bytes)
                return {"synced": 0, "next_page_token": None, "exhausted": True}

            from acb_llm.key_store import get_key_store
            store = get_key_store()
            creds = json.loads(store.decrypt(row.credentials_encrypted))

            provider = _instantiate_provider(row.provider, creds)

            if not await provider.authenticate():
                raise HTTPException(
                    status_code=401,
                    detail="Email account authentication failed — reconnect.",
                )

            canon_req = canonical_folder(req.folder)

            # Resolve the provider-native folder id/label for the canonical key so
            # both system and user folders page correctly (Gmail label id, Graph
            # folder id, IMAP mailbox name).
            provider_folder = req.folder
            matched = False
            try:
                for f in await provider.list_folders():
                    if canonical_folder(f.name) == canon_req:
                        provider_folder = f.provider_folder_id
                        matched = True
                        break
            except Exception:
                pass

            # Task 4100: re-key only with the real mailbox name from LIST, and
            # only on the first page (re-review P2). A failed LIST leaves the
            # canonical key, which is no mailbox name on a case-sensitive server.
            if (row.provider == "imap" and matched and not req.page_token
                    and canon_req in _IMAP_REKEY_FOLDERS):
                await _rekey_legacy_imap_rows(db, account_id, canon_req,
                                              provider_folder)

            ceiling = import_window.ceiling()
            token = await _first_page_token(
                db, account_id, canon_req, row.provider, provider, req.page_token)
            synced = 0
            for _ in range(req.max_pages):
                msgs, token = await provider.list_messages(
                    folder=provider_folder,
                    max_results=100,
                    page_token=token,
                    canonical_override=canon_req,
                )
                dropped = 0
                for msg in msgs:
                    if import_window.below_floor(msg.received_at, ceiling):
                        dropped += 1
                        continue
                    await _upsert_message(
                        db, account_id, msg,
                        reclaim=getattr(provider, "REKEYS_MESSAGE_IDS", False))
                    # Task 5248: a refused stub adds no row, so it is no mail.
                    # DIG-1: a refused empty shell is no mail either.
                    if (not getattr(msg, "update_only", False)
                            and refusal_class(msg) is None):
                        synced += 1
                if dropped:
                    # Every later page is older still, so stop here.
                    _log.info("backfill.reached_ceiling", account_id=account_id,
                              dropped=dropped)
                    token = None
                if not token:
                    break

            if provider.credentials_dirty():
                await db.execute(
                    text(
                        """UPDATE email_accounts
                           SET credentials_encrypted = :creds, updated_at = now()
                           WHERE id = :id"""
                    ),
                    {
                        "id": account_id,
                        "creds": store.encrypt(
                            json.dumps(provider.export_credentials())
                        ),
                    },
                )

            return {
                "synced": synced,
                "next_page_token": token,
                "exhausted": token is None,
            }
        except HTTPException:
            raise
        except Exception as exc:
            _log.error("backfill.failed", account_id=account_id, error=str(exc)[:200])
            raise HTTPException(status_code=500, detail=f"Backfill failed: {str(exc)}")
