"""Email routes — shared kernel.

The shared ``router``, Pydantic models, DB/Redis/provider infrastructure,
message row<->model mappers and small generic helpers used by BOTH the
transport and automation layers. This module depends on nothing inside the
package (it is the leaf), so importing it never pulls in a feature layer.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from acb_auth import require_feature_router
from acb_common import get_logger
from acb_common.db import current_tenant
from email_ingestion import html_tier
from email_ingestion import storage as ingest_storage
from email_ingestion.body_backfill import _html_to_text, still_the_mail
from email_ingestion.persist import strip_nul
from email_ingestion.providers.base import (
    STORED_MAIL_COLUMNS,
    STORED_MESSAGE_ID_EXPR,
    ProviderFileRefused,
    ProviderSignInUnchecked,
    StoredMail,
    read_stored_mail,
    reads_check_stored_mail,
    trash_checks_message_id,
)
from fastapi import APIRouter, HTTPException

# The shared gateway engine (BO-10) — see the DB section below.
from gateway.db import get_session_factory as _get_session_factory

# The shared tenant-bound seam (BO-10 → MT-1c/H2). `_tenant_session` IS
# `acb_common.db.tenant_session`, aliased per-package for the same reason
# `_get_db` was: every submodule imports it from here BY NAME, which is the
# seam the hermetic tests patch per module. The tenant comes from the request
# context — bound once in `_with_resolved_access` — so no call site passes
# one (H2). A call outside a bound request raises `TenantUnbound` rather than
# defaulting: fail closed, never "the usual org". The OAuth callback and the
# Graph webhook pass an explicit tenant (EM-T1a). Since EM-T1b the sync loop
# binds the organization of each mailbox, so the scheduler hooks and the ten
# automation jobs they reach use `_tenant_session()` with that ambient tenant
# (EM-T1b-2). None of them calls `commit()`: a commit inside a block ends
# SET LOCAL. Since EM-T4a-0 the ten jobs that a request starts use
# `_tenant_session()` too. A BackgroundTask runs inside the tenant scope of its
# request, and a task that `asyncio.create_task` starts copies that context,
# so the ambient tenant is the organization of the request. The one
# `_get_db` site left in the package is the discovery read of
# `scheduler_hooks.mailbox_owner` (fence: test_email_request_jobs_tenancy.py).
from gateway.db import tenant_session as _tenant_session

# The ONE mailbox access seam (WS-65 SM-2). A leaf too: it imports nothing
# from this package.
from gateway.routes.email.mailbox_access import (
    assert_mailbox_access,
    mailbox_ids_sql,
    mailbox_predicate,
)
from pydantic import BaseModel
from sqlalchemy import text

_log = get_logger("gateway.email")


router = APIRouter(
    prefix="/email", tags=["email"],
    # Org access control. Both OAuth legs are GATED (EM-T1a). The browser
    # reaches each one through a workbench BFF route that holds the session.
    # The callback must see the member, because that member must be the
    # member in the signed state (spec risk R-4).
    # Exempt: provider-initiated entrypoints with their own trust.
    #   webhook/microsoft— Graph change notification. It echoes the
    #                      validationToken, verifies the signed `org` in its
    #                      own URL, then checks clientState inside that tenant.
    #   signature-image  — WS-17 SG-1 (D-EM-68). A mail reader fetches a
    #                      signature logo with no session. The 256-bit token in
    #                      the URL is the capability, and the route reads it
    #                      under tenant_session(org) and RLS. Never gated, so a
    #                      mail that went out keeps its logo.
    dependencies=[require_feature_router("email", exempt=[
        "/email/webhook/microsoft",
        "/email/signature-image/{org}/{token}.{ext}",
    ])],
)


class EmailAddressModel(BaseModel):
    name: str = ""
    email: str


class AttachmentModel(BaseModel):
    id: str
    filename: str
    mime_type: str = "application/octet-stream"
    size_bytes: int | None = None
    download_url: str | None = None


MAX_BODY_TEXT_BYTES = 500 * 1024      # 500 KB


MAX_BODY_HTML_BYTES = 2 * 1024 * 1024  # 2 MB


ATTACHMENT_CACHE_TTL_SECS = 3600       # 1 hour


class EmailMessageModel(BaseModel):
    id: str
    provider_message_id: str
    thread_id: str | None = None
    account_id: str
    from_address: EmailAddressModel | None = None
    to_addresses: list[EmailAddressModel] = []
    cc_addresses: list[EmailAddressModel] = []
    bcc_addresses: list[EmailAddressModel] = []
    subject: str = ""
    body_text: str = ""
    body_html: str | None = None
    # True when the provider holds the HTML of this message, and the store
    # holds none: ``body_html`` is NULL and the message is older than the HTML
    # hot window (WS-17 EM-S1, D-EM-49). The pane then calls
    # ``GET /email/messages/{id}/html``. With the flag of ``html_tier`` off it
    # is always false. :func:`_html_remote` is the one rule.
    html_remote: bool = False
    body_truncated: bool = False
    # Set when the body is empty because nothing proved which mail the mailbox
    # holds at the stored id (task 6066). A sentence for the member, shown in
    # place of the body. It is never the body, so no reply quotes it.
    body_notice: str | None = None
    # True when a later try can read the text, so the pane keeps its button.
    body_retry: bool = False
    # True when ``GET /email/messages/{id}?trim=true`` cut the quoted thread,
    # the signature or a legal footer from ``body_text`` (WS-17, 2026-10-09,
    # ``quoting.strip_for_reading``). Without ``trim`` it is always false.
    body_trimmed: bool = False
    snippet: str = ""
    has_attachments: bool = False
    attachments: list[AttachmentModel] = []
    # "failed" only when the provider call for the files failed, so the
    # reader can offer a retry. An empty list with "ok" is a mail whose parts
    # are all inline pictures (Graph sets ``hasAttachments`` for those).
    attachments_status: Literal["ok", "failed"] = "ok"
    is_read: bool = False
    is_starred: bool = False
    is_flagged: bool = False
    importance: str = "normal"
    labels: list[str] = []
    categories: list[str] = []
    folder: str = "INBOX"
    received_at: str | None = None
    synced_at: str | None = None
    # When set and in the future, the conversation is snoozed out of the inbox
    # until this time (see migration 90). Null for the vast majority of mail.
    snoozed_until: str | None = None


def _truncate_body(text: str, max_bytes: int) -> str:
    """Truncate text to fit within max_bytes when UTF-8 encoded.

    Appends a truncation marker \"… [truncated]\" so the UI can offer a
    \"Load full message\" button.
    """
    if not text:
        return text
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text
    marker = b" ... [truncated]"
    # Find a safe cut point that doesn't split a multi-byte character
    cut = max_bytes - len(marker)
    while cut > 0 and (encoded[cut] & 0xC0) == 0x80:
        cut -= 1
    return encoded[:cut].decode("utf-8", errors="replace") + marker.decode()


def _instantiate_provider(provider_name: str, creds: dict[str, Any]):
    """Construct an email provider instance from its name + decrypted creds.

    Thin gateway adapter over ``email_ingestion.providers.build_provider`` (the
    single name→class factory): translates the factory's ``ValueError`` into an
    HTTPException(400) so route callers get a clean HTTP error.
    """
    from email_ingestion.providers.factory import build_provider
    try:
        return build_provider(provider_name, creds)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _scope_provider(provider: Any, account_id: str) -> None:
    """Name the mailbox on a provider that keeps a shared folder-id cache."""
    if hasattr(provider, "folder_cache_scope"):
        provider.folder_cache_scope = account_id


def _decrypt_credentials(blob: str) -> tuple[dict, Any]:
    """Decrypt a stored credential blob. Returns the credentials and the store.

    The one decrypt site for this module and for the disconnect route. A caller
    that keeps rotated tokens needs the store for ``_persist_rotated_creds``.
    ``test_credential_tenant_threading.py`` caps the call sites of the store.
    """
    from acb_llm.key_store import get_key_store
    store = get_key_store()
    return json.loads(store.decrypt(blob)), store


async def _provider_for_message(db: Any, message_id: str, user_email: str):
    """Load the provider + provider_message_id for a stored message.

    Returns (provider, provider_message_id, account_id, store) or raises 404.
    Persisting rotated OAuth tokens is the caller's responsibility via
    ``_persist_rotated_creds``.

    The owner check is the seam at its default level, ``manage``, so a
    shared mailbox fails closed until SM-4 names the level of each write.
    """
    result = await db.execute(
        text(
            """SELECT em.provider_message_id, em.account_id,
                      ea.provider, ea.credentials_encrypted
               FROM email_messages em
               JOIN email_accounts ea ON em.account_id = ea.id
               WHERE em.id = :mid AND """
            + mailbox_predicate("ea", uid="user_id")
        ),
        {"mid": message_id, "user_id": user_email},
    )
    row = result.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")
    creds, store = _decrypt_credentials(row.credentials_encrypted)
    provider = _instantiate_provider(row.provider, creds)
    _scope_provider(provider, str(row.account_id))
    return provider, row.provider_message_id, str(row.account_id), store


#: The rule and its reasons live beside ``StoredMail`` (task 6066).
_STORED_MESSAGE_ID_EXPR = STORED_MESSAGE_ID_EXPR
_STORED_MESSAGE_ID_SQL = (
    f"SELECT {_STORED_MESSAGE_ID_EXPR} AS message_id"
    " FROM email_messages WHERE id = CAST(:id AS uuid)")
_STORED_MESSAGE_IDS_SQL = (
    f"SELECT provider_message_id, {_STORED_MESSAGE_ID_EXPR} AS message_id"
    " FROM email_messages"
    " WHERE account_id = CAST(:aid AS uuid) AND provider_message_id = ANY(:pmids)")


_STORED_MAIL_SQL = (
    f"SELECT {STORED_MAIL_COLUMNS} FROM email_messages WHERE id = CAST(:id AS uuid)")


async def _stored_mail(db: Any, provider: Any, message_id: str) -> StoredMail | None:
    """The proof that a read of the stored mail needs (``read_stored_mail``,
    task 6066). ``provider`` is the provider, or its name. Gmail and Outlook
    need none, so they cost no query."""
    if isinstance(provider, str):
        checks = provider.lower() == "imap"
    else:
        checks = reads_check_stored_mail(provider)
    if not checks:
        return None
    return StoredMail.of((await db.execute(
        text(_STORED_MAIL_SQL), {"id": message_id})).fetchone())


async def _trash_message_id(db: Any, provider: Any, message_id: str) -> str | None:
    """The stored Message-ID of row ``message_id``, for the trash of
    ``provider`` (``base.trash_checked``), or None.

    It reads only for a provider whose trash checks it (IMAP), so a Gmail or
    an Outlook trash makes no extra read. A row with no value gives None, and
    the IMAP trash then raises and moves nothing."""
    if not trash_checks_message_id(provider):
        return None
    row = (await db.execute(text(_STORED_MESSAGE_ID_SQL),
                            {"id": message_id})).fetchone()
    return (getattr(row, "message_id", None) or None) if row else None


async def _stored_message_id_before_trash(db: Any, message_id: str) -> str | None:
    """The stored Message-ID of row ``message_id``, read BEFORE a write that
    sets its folder to ``trash`` (task 4100, review P2).

    ``_STORED_MESSAGE_ID_EXPR`` gates on the folder, so a read after that
    write sees ``trash`` and loses the gate of a Drafts or Sent row. The
    caller keeps this value and uses it only for a provider whose trash
    checks it (``trash_checks_message_id``). An id that is no uuid gives
    None, and the read sends nothing to the database."""
    try:
        UUID(str(message_id))
    except ValueError:
        return None
    row = (await db.execute(text(_STORED_MESSAGE_ID_SQL),
                            {"id": message_id})).fetchone()
    return (getattr(row, "message_id", None) or None) if row else None


async def _trash_message_ids(
    db: Any, provider: Any, account_id: str, provider_message_ids: list[str],
) -> dict[str, str | None] | None:
    """The stored Message-ID of each provider id of one mailbox, for the
    ``message_ids`` of ``bulk_apply``. None when the trash of ``provider``
    does not check it, so the caller passes nothing new."""
    if not trash_checks_message_id(provider):
        return None
    if not provider_message_ids:
        return {}
    rows = (await db.execute(text(_STORED_MESSAGE_IDS_SQL), {
        "aid": account_id, "pmids": list(provider_message_ids)})).fetchall()
    return {r.provider_message_id: r.message_id for r in rows}


async def _provider_for_account(db: Any, account_id: str, user_email: str):
    """Load the provider for an account (no specific message).

    Returns (provider, store, owner_email) or raises 404. Used by the draft
    write-path, which creates/updates/sends provider drafts that aren't tied to
    a single stored message. Persisting rotated creds is the caller's job.
    The owner check is the seam at ``manage``, as in ``_provider_for_message``.
    """
    row = (await db.execute(
        text(
            """SELECT provider, credentials_encrypted, email_address
               FROM email_accounts WHERE id = :id AND """
            + mailbox_predicate(uid="uid")
        ),
        {"id": account_id, "uid": user_email},
    )).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Account not found")
    creds, store = _decrypt_credentials(row.credentials_encrypted)
    provider = _instantiate_provider(row.provider, creds)
    _scope_provider(provider, str(account_id))
    return provider, store, row.email_address


async def _provider_for_account_any(db: Any, account_id: str):
    """Unscoped account loader — for BACKGROUND jobs (scheduler ticks, webhook
    tasks, fire-and-forget cleanups) that act on an account with no request user
    to scope by. Same contract as ``_provider_for_account`` (404 on a missing
    account, returns ``(provider, store, owner_email)``) minus the ownership
    filter, which a background job has no user to apply.
    """
    row = (await db.execute(
        text(
            """SELECT provider, credentials_encrypted, email_address
               FROM email_accounts WHERE id = :id"""
        ),
        {"id": account_id},
    )).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Account not found")
    creds, store = _decrypt_credentials(row.credentials_encrypted)
    provider = _instantiate_provider(row.provider, creds)
    _scope_provider(provider, str(account_id))
    return provider, store, row.email_address


async def _persist_rotated_creds(db: Any, store: Any, account_id: str, provider) -> None:
    """Persist refreshed OAuth tokens if the provider rotated them mid-request."""
    if provider.credentials_dirty():
        await db.execute(
            text(
                """UPDATE email_accounts
                   SET credentials_encrypted = :creds, updated_at = now()
                   WHERE id = :id"""
            ),
            {"id": account_id, "creds": store.encrypt(json.dumps(provider.export_credentials()))},
        )


#: The 401 of a mailbox whose sign-in the provider refused, for a send, a
#: forward, a draft and a file.
SIGN_IN_REFUSED = "Email account authentication failed"

#: The limit of the token store of :func:`signed_in_provider`. It is longer
#: than the longest wait for a database slot, the background one
#: (``db_pool_timeout * 3``, 30 s). A shorter limit drops a rotated token.
TOKEN_STORE_LIMIT_S = 35.0


class SignInRefused(HTTPException):
    """The 401 of :func:`signed_in_provider`: the mailbox refused the sign-in.

    A best-effort caller tells it from another 401 by its class."""


@asynccontextmanager
async def signed_in_provider(
    provider: Any, store: Any, account_id: str, *,
    refused: str = "Email account authentication failed — reconnect.",
):
    """*provider*, signed in, with NO session open (EM-T4a-4).

    Enter it after the session that loaded the mailbox is closed. A refused
    sign-in is 401 with the text *refused*. A new session stores a rotated
    token, also when the call failed. A failed store never fails the request,
    and a store that hangs ends after ``TOKEN_STORE_LIMIT_S``.
    """
    try:
        if not await provider.authenticate():
            raise SignInRefused(status_code=401, detail=refused)
        yield provider
    finally:
        try:
            if provider.credentials_dirty():
                async with asyncio.timeout(TOKEN_STORE_LIMIT_S), _tenant_session() as db:
                    await _persist_rotated_creds(db, store, account_id, provider)
        except Exception as exc:  # the type only: the text can hold a token
            _log.warning("email.creds_persist_failed", account_id=account_id,
                         error=type(exc).__name__)


@dataclass
class ProviderSession:
    """The live handle yielded by :func:`provider_session`.

    ``provider`` is authenticated (unless ``require_auth=False`` and it failed —
    then ``authed`` is False and the caller decides what to do). ``account_id``
    and ``store`` are what a persist needs; ``provider_message_id`` is set only
    for the message-scoped form, ``owner_email`` only for the account-scoped
    form (each is the extra datum its ``_provider_for_*`` loader returns).
    """

    provider: Any
    account_id: str
    store: Any
    authed: bool = False
    provider_message_id: str | None = None
    owner_email: str | None = None


@asynccontextmanager
async def provider_session(
    db: Any,
    user_email: str | None,
    *,
    account_id: str | None = None,
    message_id: str | None = None,
    require_auth: bool = True,
):
    """Instantiate → authenticate → (on clean exit) persist rotated creds.

    The three-step provider dance — load+decrypt+instantiate, ``authenticate()``,
    and ``_persist_rotated_creds`` — was hand-copied at ~a dozen call sites, each
    an opportunity to forget the persist (dropping a refreshed OAuth token, so
    the NEXT request re-auths from a stale refresh token and eventually fails).
    This is that dance in ONE place.

    Pass EITHER ``message_id`` (message-scoped: yields ``provider_message_id``)
    OR ``account_id`` (account-scoped: yields ``owner_email``). A 404 loader
    error propagates unchanged.

    ``user_email=None`` selects the UNSCOPED account loader — for background
    jobs (scheduler ticks, webhook tasks, fire-and-forget cleanups) that act on
    an account with no request user to scope by. Message-scoped sessions always
    require a user (no background path loads by message today).

    ``require_auth=True`` (default) raises ``HTTPException(401)`` on auth failure,
    matching the send/draft write-paths. ``require_auth=False`` yields with
    ``authed=False`` so best-effort readers (body hydrate, the cleaner's
    categorize pass) keep their own skip-or-abort handling.

    The rotated-cred persist runs in a ``finally`` ONLY on a clean exit — never
    after the body raised (a half-failed request must not commit a token write
    onto a session that is about to roll back). This preserves the pre-refactor
    "persist after the work succeeds" ordering exactly; the caller still owns the
    ``db.commit()`` boundary, so nothing here changes when the transaction lands.
    """
    if message_id is not None:
        if user_email is None:
            raise ValueError("message-scoped provider_session needs a user")
        provider, pmid, account_id, store = await _provider_for_message(
            db, message_id, user_email,
        )
        sess = ProviderSession(
            provider=provider, account_id=account_id, store=store,
            provider_message_id=pmid,
        )
    elif account_id is not None:
        if user_email is None:
            provider, store, owner = await _provider_for_account_any(
                db, account_id,
            )
        else:
            provider, store, owner = await _provider_for_account(
                db, account_id, user_email,
            )
        sess = ProviderSession(
            provider=provider, account_id=account_id, store=store,
            owner_email=owner,
        )
    else:
        raise ValueError("provider_session needs account_id or message_id")

    try:
        sess.authed = await provider.authenticate()
    except ProviderSignInUnchecked:
        # Task 4211: the check got no answer. A route that needs the sign-in
        # lets it go up (the gateway answers 503). A best-effort reader gets
        # ``authed=False``, as before.
        if require_auth:
            raise
        sess.authed = False
    if require_auth and not sess.authed:
        raise HTTPException(status_code=401, detail=SIGN_IN_REFUSED)

    raised = False
    try:
        yield sess
    except BaseException:
        raised = True
        raise
    finally:
        if not raised:
            await _persist_rotated_creds(db, sess.store, sess.account_id, provider)


@asynccontextmanager
async def _savepoint(db: Any):
    """A SAVEPOINT around one best-effort write inside a ``_tenant_session``
    block (EM-T1b-2 fix round 1).

    A caller that swallows a failed statement leaves the transaction aborted,
    and the seam then commits an aborted transaction: every write of the block
    is lost in silence. Inside a savepoint, the failure rolls back only the
    savepoint, and the block goes on. ``ROLLBACK TO SAVEPOINT`` keeps the
    ``SET LOCAL`` tenant that the seam set before the savepoint.

    Only a real ``AsyncSession`` gets a savepoint. A hermetic test double runs
    the body as it is, because it has no transaction to abort.
    """
    from sqlalchemy.ext.asyncio import AsyncSession

    if isinstance(db, AsyncSession):
        async with db.begin_nested():
            yield
    else:
        yield


async def _rekey(db: Any, message_id: str, old: str, new: str) -> None:
    """Store the new provider id of a re-keyed mail (Outlook /move).

    The one guarded write of a new id: the mail routes and the rules use it.
    The push runs after the local write committed (2026-10-28), so another
    writer can change the row first. The write runs only while the row still
    holds ``old``. It runs in a savepoint: a sweep that stored ``new`` first
    makes the unique key refuse it, and the rest of the block, a rotated
    token too, still commits.
    """
    try:
        async with _savepoint(db):
            res = await db.execute(
                text(
                    """UPDATE email_messages
                       SET provider_message_id = :pid, updated_at = now()
                       WHERE id = :id AND provider_message_id = :old"""
                ),
                {"pid": new, "id": message_id, "old": old},
            )
    except Exception as exc:
        _log.warning("email.rekey_skipped", message_id=message_id,
                     reason=type(exc).__name__)
        return
    if getattr(res, "rowcount", 1) == 0:
        _log.warning("email.rekey_skipped", message_id=message_id,
                     reason="row_changed")


#: One provider body fetch of `hydrate_message_body` (WS-17 EM-T17 PR-A,
#: `email_app_master_plan.md` §17.3.7). The httpx bound of the provider is 30 s
#: for each phase, not a total. Fence: tests/unit/test_email_draft_no_stall.py.
BODY_FETCH_TIMEOUT_S = 8.0

#: The times, in ms, of each provider body fetch of `hydrate_message_body` in
#: this context. The stream route sets a list, and `email.draft_timing` sums it
#: as `fetch_ms`. With no list set (each other caller) nothing is recorded. A
#: hydrate that finds the body stored makes no fetch and records nothing.
body_fetch_times: ContextVar[list[int] | None] = ContextVar(
    "email_body_fetch_times", default=None)


def _note_body_fetch(started: float) -> None:
    """Record the time of one provider body fetch, if a caller asked for it."""
    times = body_fetch_times.get()
    if times is not None:
        times.append(int((time.monotonic() - started) * 1000))


def mail_refused(exc: ProviderFileRefused) -> HTTPException:
    """The answer for a mail whose text cannot be proved (task 6066)."""
    return HTTPException(status_code=exc.status, detail=exc.reason)


# ── The write rules of a hydrate (one seam, two callers) ────────────────────
# `hydrate_message_body` runs the three steps in one session. `BodyFetch` runs
# them with no session across the provider (WS-17 EM-T17 PR-A1, §17.3.7). Both
# read the row, shape the columns and write them through the helpers below, so
# the storage limit and the cold-HTML rule are written once.


async def _hydrate_row(db: Any, message_id: str) -> Any:
    """The stored body columns of one message, and the meter of its mailbox."""
    return (await db.execute(
        text(
            """SELECT em.body_text, em.body_html, em.snippet, em.received_at,
                      ea.stored_bytes
                 FROM email_messages em
                 LEFT JOIN email_accounts ea ON ea.id = em.account_id
                WHERE em.id = :id"""
        ),
        {"id": message_id},
    )).fetchone()


def _hydrated_columns(full: Any, received_at: Any) -> tuple[str, str | None]:
    """The ``body_text`` and ``body_html`` to keep from a provider body.

    🔴 No cold HTML (WS-17 EM-S3, §14.4.3 item 4). With `html_tier.hot_only()`
    true, a cold row stores its text only, and keeps the HTML that it holds.
    An HTML-only mail gets a text made from its HTML first, as the upsert
    does, so the drafter reads a body and the next call fetches nothing
    (fix round 1).
    """
    body_text = _truncate_body(full.body_text or "", MAX_BODY_TEXT_BYTES)
    body_html = (
        _truncate_body(full.body_html, MAX_BODY_HTML_BYTES)
        if full.body_html else None
    )
    if (full.body_html and not body_text.strip()
            and html_tier.drops_html(received_at)):
        body_text = _truncate_body(
            _html_to_text(full.body_html), MAX_BODY_TEXT_BYTES)
    return body_text, body_html


async def _store_hydrated_body(
    db: Any, message_id: str, body_text: str, body_html: str | None,
    *, stored_bytes: Any, stored: StoredMail | None = None,
) -> None:
    """Write a fetched body. At the storage limit, write none (EM-T6c G2)."""
    if not await still_the_mail(db, message_id, stored):
        return
    if ingest_storage.at_limit(stored_bytes):
        _log.info("hydrate_message_body.not_stored_at_limit",
                  message_id=message_id)
        return
    await db.execute(
        text(
            f"""UPDATE email_messages
               SET body_text = :bt, {html_tier.COLD_SAFE_HTML_SET},
                   updated_at = now()
               WHERE id = :id"""
        ),
        {"id": message_id, "bt": strip_nul(body_text),
         "bh": strip_nul(body_html),
         "html_cold_before": html_tier.cold_before()},
    )


@dataclass
class BodyFetch:
    """``hydrate_message_body`` in three steps, with no session across the
    provider (WS-17 EM-T17 PR-A1, ``email_app_master_plan.md`` §17.3.7).

    1. :meth:`load` runs in a session block. It reads the row and loads the
       provider of the mailbox. It returns None when the body is stored.
    2. :meth:`fetch` runs with no session. One bound covers ``authenticate()``
       and ``get_message_body``.
    3. :meth:`store` runs in a later block. It writes the body and the rotated
       creds (the EM-T4c idiom), each in its own savepoint.

    ``_compose_assist_run``, ``/draft-reply``, the follow-up nudge
    (``automation/followups.py``) and the rules job
    (``automation/rule_draft.py``) use it. Each other caller keeps
    ``hydrate_message_body(db, message_id, user_email)``.
    """

    message_id: str
    row: Any
    provider: Any
    provider_message_id: str
    account_id: str
    store_handle: Any
    body_text: str | None = None
    body_html: str | None = None
    stored: StoredMail | None = None
    #: Set when nothing proved that the mailbox holds this mail (task 6066).
    refused: ProviderFileRefused | None = None

    @classmethod
    async def load(cls, db: Any, message_id: str, user_email: str) -> BodyFetch | None:
        """Step 1, in a block. A 404 of the owner check raises, as the
        hydrate does. Any other failure logs and fetches nothing.

        The reads run in a savepoint, as the hydrate's provider step does. A
        failed statement (a lock or statement timeout) then rolls back only
        the savepoint, and the caller's block goes on."""
        try:
            async with _savepoint(db):
                row = await _hydrate_row(db, message_id)
                if row is None or (row.body_text or "").strip():
                    return None
                provider, pmid, account_id, store = await _provider_for_message(
                    db, message_id, user_email)
                stored = await _stored_mail(db, provider, message_id)
        except HTTPException:
            raise
        except Exception as exc:  # a draft goes on without it
            _log.warning("hydrate_message_body.failed", message_id=message_id,
                         error=str(exc)[:200])
            return None
        return cls(message_id=message_id, row=row, provider=provider,
                   provider_message_id=pmid, account_id=account_id,
                   store_handle=store, stored=stored)

    async def fetch(self, *, bound_s: float) -> None:
        """Step 2, with NO session open. It sets :attr:`body_text` and
        :attr:`body_html`, and leaves them None past the bound or on a
        failure. A token that ``authenticate()`` refreshed stays on the
        provider, and :meth:`store` writes it."""
        started = time.monotonic()
        try:
            async with asyncio.timeout(bound_s):
                if not await self.provider.authenticate():
                    return
                # The body only, never `get_message` (EM-T17 PR-A).
                full = await read_stored_mail(
                    self.provider, self.provider_message_id, self.stored,
                    body_only=True)
        except ProviderFileRefused as exc:  # the mailbox holds another mail there
            self.refused = exc
            _log.warning("hydrate_message_body.refused",
                         message_id=self.message_id, reason=exc.code)
            return
        except TimeoutError:
            _log.warning("hydrate_message_body.timeout",
                         message_id=self.message_id, bound_s=bound_s)
            return
        except Exception as exc:  # never break the draft
            _log.warning("hydrate_message_body.failed",
                         message_id=self.message_id, error=str(exc)[:200])
            return
        finally:
            _note_body_fetch(started)
        self.body_text, self.body_html = _hydrated_columns(
            full, getattr(self.row, "received_at", None))

    def needs_store(self) -> bool:
        """True when step 3 has a body or a rotated token to write."""
        return self.body_text is not None or bool(self.provider.credentials_dirty())

    async def store(self, db: Any) -> None:
        """Step 3, in a block. Each write runs in a savepoint and logs its own
        failure, so a failed body write still keeps the rotated token."""
        if self.body_text is not None:
            try:
                async with _savepoint(db):
                    await _store_hydrated_body(
                        db, self.message_id, self.body_text, self.body_html,
                        stored_bytes=getattr(self.row, "stored_bytes", None),
                        stored=self.stored)
            except Exception as exc:  # a cache write
                _log.warning("hydrate_message_body.store_failed",
                             message_id=self.message_id, error=str(exc)[:200])
        try:
            async with _savepoint(db):
                await _persist_rotated_creds(
                    db, self.store_handle, self.account_id, self.provider)
        except Exception as exc:
            _log.warning("hydrate_message_body.creds_failed",
                         account_id=self.account_id, error=str(exc)[:200])


async def hydrate_message_body(db: Any, message_id: str, user_email: str) -> str:
    """Ensure a message's full ``body_text`` is present, fetching it if needed.

    Some providers (notably Outlook/Graph) sync message *headers* only, so the
    stored ``body_text`` is empty and only a ~200-char ``snippet`` exists.  Any
    consumer that does ``body_text or snippet`` then silently operates on the
    200-char preview — which for the reply drafter meant it saw the incoming
    message cut off mid-sentence (e.g. "…I am ava") and wrote that truncation
    into the draft.  This helper fetches the full body from the provider ONCE
    and persists it, so the drafter (and any other reader) gets the real body.

    Returns the full ``body_text`` (possibly still empty if the provider has no
    text body, e.g. a pure-HTML or attachment-only message).  Best-effort: a
    provider/auth failure logs and returns whatever is already stored — it
    does not raise, so it can't break a draft/classify call.

    One failure raises (task 6066): nothing proves that the mailbox still holds
    this mail at the stored id. An ``HTTPException`` with words for the member
    then stops the draft, which has no text to answer.

    At the storage limit of the mailbox it returns the body and writes none
    (WS-17 EM-T6c gap G2, owner answer Q4). The reply drafter and the
    follow-up path then load the body live again at each call. The same read
    returns the meter, so the check costs no query.

    The fetch reads the body alone (``get_message_body``), and it ends at
    ``BODY_FETCH_TIMEOUT_S`` (WS-17 EM-T17 PR-A, §17.3.7). Each caller gets
    this.

    Compose-assist, ``/draft-reply``, the follow-up nudge and the split rule
    draft hold no session across the provider, so they run the same steps
    through :class:`BodyFetch` (EM-T17 PR-A1, EM-T4a-3, EM-T4a-4). Both write through
    ``_hydrated_columns`` and ``_store_hydrated_body``.
    """
    row = await _hydrate_row(db, message_id)
    if row is None:
        return ""
    if (row.body_text or "").strip():
        return row.body_text  # already hydrated
    # Header-only row: fetch the full body from the provider and persist it.
    # `email.draft_timing` reads the time of this path as `fetch_ms`.
    fetch_started = time.monotonic()
    try:
        # The savepoint covers the UPDATE and the creds persist on exit, so a
        # failed write here never aborts the caller's transaction.
        async with _savepoint(db), provider_session(
            db, user_email, message_id=message_id, require_auth=False,
        ) as sess:
            if not sess.authed:
                return row.body_text or ""
            # EM-T17 PR-A (§17.3.7): the body only, never `get_message`, which
            # makes Graph send each file in base64. One bound for the fetch.
            stored = await _stored_mail(db, sess.provider, message_id)
            try:
                full = await asyncio.wait_for(
                    read_stored_mail(sess.provider, sess.provider_message_id,
                                     stored, body_only=True),
                    timeout=BODY_FETCH_TIMEOUT_S)
            except TimeoutError:
                _log.warning("hydrate_message_body.timeout",
                             message_id=message_id, bound_s=BODY_FETCH_TIMEOUT_S)
                return row.body_text or ""
            body_text, body_html = _hydrated_columns(
                full, getattr(row, "received_at", None))
            await _store_hydrated_body(
                db, message_id, body_text, body_html,
                stored_bytes=getattr(row, "stored_bytes", None), stored=stored)
        # No commit here: the CALLER owns the transaction boundary. Converted
        # request handlers pass a `_tenant_session` session, and a mid-block
        # commit would end that transaction and silently drop the tenant GUC
        # for everything after it (H2); background callers commit their own
        # session as before, and a rolled-back hydrate persist just re-fetches
        # next time — it is a cache write, not state.
        return body_text
    except HTTPException:
        raise
    except ProviderFileRefused as exc:
        _log.warning("hydrate_message_body.refused", message_id=message_id,
                     reason=exc.code)
        raise mail_refused(exc) from None
    except Exception as exc:  # noqa: BLE001 — never break the caller on a hydrate miss
        import structlog  # noqa: PLC0415
        structlog.get_logger("email.core").warning(
            "hydrate_message_body.failed", message_id=message_id, error=str(exc)[:200],
        )
        return row.body_text or ""
    finally:
        _note_body_fetch(fetch_started)


# ── DB (the one shared gateway engine — gateway/db.py, BO-10) ────────────────
#
# This package used to build its own engine here with its own 10+20 pool — the
# engine that drained on 2026-08-06 behind a transaction left `idle in
# transaction` for 14h44m. Both bounds that came out of that incident now live
# on the shared seam (``acb_common.db.engine_connect_args``, re-exported as
# ``gateway.db``), which is where the reasoning for the 10-minute deadline is
# written down.
#
# `_get_session_factory` at the top of this module is a re-export of that seam.
# `_get_db` stays a real function here only to keep its signature: callers pass
# nothing today, but the parameter is part of the historical surface this
# package flattens into ``gateway.routes.email`` (see __init__.py). Since
# EM-T4a-0 its one caller in the package is `scheduler_hooks.mailbox_owner`.


async def _get_db(request_id: str | None = None):
    """Return a new async session from the shared, pooled engine."""
    return _get_session_factory()()


#: The predicate that leaves out a separate mailbox (EM-T8g-1, D-EM-28). It
#: reads the column of migration 229 on ``email_accounts``. A caller that joins
#: the table as ``ea`` writes ``ea.`` in front of it.
IN_ALL_INBOXES_SQL = "in_all_inboxes"


def _owned_accounts_sql(
    account_id: str | None, params: dict[str, Any], *, pooled_only: bool = False,
    level: str = "manage",
) -> str:
    """The ids of the mailboxes of ``:uid``, as a subquery with no alias.

    ``account_id`` narrows it to that one mailbox, and binds ``:aid``. With
    ``pooled_only`` and no ``account_id``, the subquery leaves out each
    separate mailbox (EM-T8g-1, D-EM-30). A named mailbox is never left out,
    so a read by its ``account_id`` still gets its rows.

    ``level`` is the level of the act (WS-65 SM-2), and the default
    ``manage`` fails closed for a shared mailbox. With the flag off the text
    is ``SELECT id FROM email_accounts WHERE user_id = :uid``, as before.
    """
    frag = mailbox_ids_sql(uid="uid", level=level)
    if account_id:
        frag += " AND id = :aid"
        params["aid"] = account_id
    elif pooled_only:
        frag += f" AND {IN_ALL_INBOXES_SQL}"
    return frag


def _account_scope(
    account_id: str | None, params: dict[str, Any], *, pooled_only: bool = False,
    level: str = "manage",
) -> str:
    """Return a SQL fragment scoping email_messages `em` to the user's accounts.

    Adds :uid (and optionally :aid) to `params`. The caller must have already
    set params["uid"] to the user's email.

    ``pooled_only`` is for a read of more than one mailbox: the list, the
    facets, search and ``/senders`` (EM-T8g-1). With it and no
    ``account_id``, the fragment leaves out each separate mailbox. With no
    flag the text does not change, and ``test_crm_email_timeline.py`` pins
    that text. A read by mail id, a thread load and a bulk act by ids keep
    the owner scope only (D-EM-30).
    """
    return (
        "em.account_id IN ("
        + _owned_accounts_sql(account_id, params, pooled_only=pooled_only, level=level)
        + ")"
    )


# The scope sentinel behind both the sidebar's All folder and the search bar's
# "All folders" scope. The sentinel is shared; the SET it resolves to is not —
# see the two constants below, and folder_scope's `include_sent`. That split is
# deliberate and is the one place "all" is allowed to mean two things.
FOLDER_ALL = "all"

# What "everything" deliberately leaves out when BROWSING.
#
# Junk and trash are mail the user has already thrown away — sweeping them into
# an unscoped view would bury real mail under spam. Sent and drafts are excluded
# for a different reason: All is a view of mail that ARRIVED, and neither of them
# ever did. Sent doubles every conversation and makes the list read as a log
# rather than an inbox (442 of the live account's messages); a draft is unfinished
# text with no counterparty, and it belongs in a composer rather than a reading
# list. A reply is still visible where it belongs — the thread view ignores the
# folder filter entirely, so opening a conversation shows both sides.
#
# All four stay reachable by selecting the folder explicitly. There is no
# "spam" entry because there is no such folder to exclude: providers/base.py
# canonicalises spam → junk on ingestion, for Gmail as well as Outlook, so junk
# already covers it. Listing it would be dead weight that reads as coverage.
# "draft" needs no entry either, for the same reason — it canonicalises to
# "drafts".
FOLDER_ALL_EXCLUDES = ("junk", "trash", "sent", "drafts")

# What "All folders" leaves out when SEARCHING — deliberately NOT the same set.
#
# Browsing All answers "what came in?"; searching All answers "where is that
# message?", and "what did I tell them?" is one of the commonest reasons to
# search at all. A scope labelled "All folders" that silently skipped the user's
# own sent mail would be a worse defect than the one excluding it from the list
# fixes. The same holds for drafts: half-written text is a poor thing to browse
# but a perfectly good thing to go looking for. Junk/trash stay out of both —
# search offers them as explicit scopes.
FOLDER_ALL_SEARCH_EXCLUDES = ("junk", "trash")

# The folders whose mail is NOT a copy of a mail in another mailbox (WS-17
# EM-T8g-3, §11.6 edge cases 10 and 11). "Also in" and the draft dedupe both
# read it, so one mail never counts as a copy in one place and not the other.
# A draft is unfinished text with no counterparty, and the member threw junk
# and trash away. Canonical keys only, for the reason above: the ingest maps
# "draft" to "drafts" and "spam" to "junk".
NOT_A_COPY_FOLDERS = ("drafts", "junk", "trash")


# ── Label vocabulary ────────────────────────────────────────────────────────
# Every label the RULE ENGINE writes to email_messages.categories. It lives in
# core (not in automation) because both layers need the same answer to "is this
# message categorized?" — the Email Cleaner's Uncategorized tab and the inbox's
# Uncategorized chip look at the same mailbox, and two definitions of
# "uncategorized" in two views of one mailbox is exactly the drift this package
# keeps paying down.

# Sender-stable cleanup categories (the preset cleanup rules).
CLEANUP_CATEGORIES = (
    "Newsletter", "Marketing", "Receipt", "Calendar", "Notification", "Cold Email",
)
# Reply Zero conversation labels, plus the legacy names from before the rename —
# mail stamped with an old name is still categorized and must not resurface as
# uncategorized.
CONVERSATION_LABELS_LOWER = frozenset({
    "needs reply", "awaiting reply", "fyi", "done", "follow-up",
    # Legacy names still present on provider-side messages the reconciler
    # hasn't replaced yet ("Reply"/"To Reply" → "Needs Reply", "Actioned" →
    # "Done") — kept so old-labelled mail doesn't read as uncategorized.
    "reply", "to reply", "actioned",
})
KNOWN_LABELS_LOWER: list[str] = (
    [c.lower() for c in CLEANUP_CATEGORIES] + sorted(CONVERSATION_LABELS_LOWER)
)

# SENDER-level category for someone there is an ongoing exchange with: several
# of their messages carry conversation labels and none was ever filed as bulk
# mail. Unlike the cleanup categories this is never written onto a message and
# never syncs to the provider — it is derived per sender (senders._rule_category)
# and shown only in the Email Cleaner.
#
# Was "Personal" until 2026-07-20. The word implied private-life mail; every
# sender it matched was in fact a work colleague or client, and it collided
# with Cold Email — also a person writing one-to-one, just a stranger. The
# distinguishing signal is the ongoing conversation, so the name says that.
CONVERSATION_SENDER_CATEGORY = "Conversation"
# Sender categories that mark a human correspondent, so mail from them ranks
# higher in "important emails". Bound as a query parameter — defined ONCE here
# because the producer (senders) and the consumer (messages) are in different
# modules and a rename that reached only one of them would silently drop the
# boost rather than fail.
HUMAN_SENDER_CATEGORIES_LOWER: list[str] = [
    CONVERSATION_SENDER_CATEGORY.lower(), "support",
]

# "Uncategorized" = carries none of the labels above. NOT "has no labels at
# all": a user's own hand-made label doesn't make a message categorized as far
# as the rules are concerned, and treating it as such would hide exactly the
# mail the cleaner exists to find.
#
# OUTBOUND MAIL IS NEVER UNCATEGORIZED (#467). The rules run reads inbox mail
# only, so a message the member wrote or has not sent yet never gets a label,
# and "carries no label" would put every one of them in the chip and the count.
# Cleanup categories describe inbound mail. ``NOT_INBOUND_FOLDERS`` names the
# canonical folder keys of such mail, and the Email Cleaner's scope reads the
# same fragment (``NOT_OUTBOUND_SQL``), so the two views cannot disagree.
NOT_INBOUND_FOLDERS = ("sent", "drafts", "outbox")
NOT_OUTBOUND_SQL = (
    "LOWER(COALESCE(em.folder, '')) NOT IN ("
    + ", ".join(f"'{f}'" for f in NOT_INBOUND_FOLDERS) + ")"
)
UNCATEGORIZED_SQL = (
    f"({NOT_OUTBOUND_SQL} AND "
    "NOT EXISTS (SELECT 1 FROM unnest(COALESCE(em.categories, '{}')) AS c"
    " WHERE LOWER(TRIM(c)) = ANY(:known_labels)))"
)

# "Uncategorized" is a STATE — the absence of any known label — never a label
# itself. It must not be writable as a category anywhere: not by a rule's LABEL
# action (an AI-resolved {{...}} label could produce it), not by the manual
# label endpoint, not synced in from the provider. Every category writer checks
# this set; letting it through would turn the indicator into a real provider
# category that then reads as "categorized" forever.
RESERVED_INDICATORS = frozenset({"uncategorized"})


def folder_scope(
    folder: str | None,
    params: dict[str, Any],
    *,
    include_sent: bool = False,
) -> str | None:
    """SQL scoping `em` to a folder, or None when the scope spans every folder.

    Handles the two pseudo-folders the UI offers alongside real ones:
      • ``all``     — every folder except junk/trash/spam, and (unless
                      ``include_sent``) the user's own sent mail
      • ``starred`` — a flag, not a stored folder

    ``include_sent`` is for SEARCH, the one caller that means "look everywhere":
    browsing All is a view of what arrived, searching All is a hunt for a
    message, and the user's own replies are a legitimate target of the second.
    Callers that render a folder listing — the message list and its facet chips
    — must leave it False, or the chip counts would describe a different set of
    mail than the list under them.

    Adds :folder / :folder_excludes to `params` as needed.
    """
    key = (folder or "").strip().lower()
    if not key:
        return None
    if key == FOLDER_ALL:
        params["folder_excludes"] = list(
            FOLDER_ALL_SEARCH_EXCLUDES if include_sent else FOLDER_ALL_EXCLUDES)
        return "LOWER(em.folder) <> ALL(:folder_excludes)"
    if key == "starred":
        return "em.is_starred = true"
    if key == "snoozed":
        # The virtual Snoozed view: conversations still sleeping. (Every OTHER
        # browse excludes these — that filter lives in list_messages so it also
        # covers All/user folders, which don't route through here.)
        return "em.snoozed_until > now()"
    params["folder"] = folder
    return "LOWER(em.folder) = LOWER(:folder)"


def _bound_org() -> str:
    """The SQL of the session's bound tenant, the one GUC predicate of the
    gateway (``tasks.settings._BOUND_ORG``). Imported at the call, so this
    module takes no import of the tasks package at load."""
    from gateway.routes.tasks.settings import _BOUND_ORG

    return _BOUND_ORG


async def _assert_account_owner(
    db: Any, account_id: str, user_email: str, *,
    # On: every caller opens tenant_session, which refuses an unbound tenant.
    # A session with no app.tenant_id compares to NULL and gets 404.
    this_tenant: bool = True,
    level: str = "manage",
) -> None:
    """Raise 404 if the user may not act on the account at ``level``.

    ``this_tenant`` also names the session's bound tenant in the SQL (WS-58
    MD-3d). A member may own one mailbox in each of two organizations. RLS
    keeps the other one out for production's role ``acb_app``, so the
    predicate is defence in depth (R5). It holds also for a role that
    bypasses RLS. It is on by default (WS-29 H-334). Each caller runs in a
    bound tenant. With no tenant bound, the predicate compares to NULL, so
    the check fails closed with 404. No caller passes ``False``.
    R8: ``tests/unit/test_email_owner_tenant_r8.py``.

    ``level`` is ``read``, ``send`` or ``manage`` (WS-65 SM-2). The default
    ``manage`` fails closed for a shared mailbox. The check is
    ``mailbox_access.assert_mailbox_access``, and with the flag off its SQL
    is the text of before WS-65."""
    await assert_mailbox_access(
        db, account_id, user_email, level, this_tenant=this_tenant)


#: A mail of the mailbox ``:aid`` has the thread ``:tid`` (D-EM-19).
THREAD_IN_MAILBOX_SQL = (
    "SELECT 1 FROM email_messages "
    "WHERE account_id = :aid AND thread_id = :tid LIMIT 1")


async def _assert_thread_in_mailbox(
    db: Any, account_id: str, thread_id: str,
) -> None:
    """404 when no mail of ``account_id`` has ``thread_id`` (D-EM-19,
    EM-T8e-1). A route that takes the pair calls this before it writes, so a
    thread of another mailbox never gets a row of this one."""
    row = (await db.execute(text(THREAD_IN_MAILBOX_SQL),
                            {"aid": account_id, "tid": thread_id})).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Thread not found")


async def _assert_mail_in_mailbox(
    db: Any, account_id: str, message_id: str,
) -> None:
    """404 when ``message_id`` is not a mail of ``account_id`` (D-EM-19,
    EM-T8e-1)."""
    row = (await db.execute(text(
        "SELECT 1 FROM email_messages WHERE id = :mid AND account_id = :aid"
    ), {"mid": message_id, "aid": account_id})).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")


def _safe_json(content: str) -> Any | None:
    """Extract a JSON object/array from an LLM response.

    Tolerates ``` fences, leading prose, and trailing commentary. First tries a
    naive first-open→last-close slice; if that doesn't parse (e.g. prose contains
    a stray brace, or there's text after the JSON), falls back to a string-aware
    balanced-bracket scan that returns the first complete {...}/[...] span. Still
    returns None for genuinely truncated JSON (no matching close)."""
    if not content:
        return None
    s = content.strip()
    if s.startswith("```"):
        s = s.split("```", 2)[1] if "```" in s[3:] else s.strip("`")
        if s.startswith("json"):
            s = s[4:]
    start = min((i for i in (s.find("{"), s.find("[")) if i >= 0), default=-1)
    if start < 0:
        return None
    s = s[start:]
    # Fast path: trim to the last closing bracket and parse.
    end = max(s.rfind("}"), s.rfind("]"))
    if end >= 0:
        try:
            return json.loads(s[:end + 1])
        except Exception:  # noqa: BLE001 — fall through to the tolerant scan
            pass
    # Backstop: decode the first valid JSON value starting at any '{'/'[',
    # ignoring trailing text and stray braces in surrounding prose. Truncated
    # JSON (no matching close) still fails, returning None.
    decoder = json.JSONDecoder()
    for i, ch in enumerate(s):
        if ch in "{[":
            try:
                obj, _ = decoder.raw_decode(s, i)
                return obj
            except Exception:  # noqa: BLE001 — try the next opening bracket
                continue
    return None


#: The names of the email model calls on the usage report (AI-call
#: attribution, 2026-10-10). A call binds ``agent=email.<feature>``. The six
#: ``decide`` features of ``gateway.decide_features.FEATURES`` keep their
#: names. Spec: ``customer_console.md`` §4.3a. Fence:
#: ``tests/unit/test_usage_attribution.py::TestEveryEmailCallNamesItsFeature``.
EMAIL_AI_FEATURES: frozenset[str] = frozenset({
    "rule_match", "thread_status", "cold_check", "sender_pin", "draft",
    "compose_assist", "draft_consult", "reply_memory", "voice_profile",
    "digest", "template_fill", "rules_generate", "insights_screen",
    "insights_extract", "notify",
})


def email_feature_agent(feature: str | None) -> str | None:
    """``email.<feature>`` for a name in :data:`EMAIL_AI_FEATURES`, else None.

    An unknown name binds nothing, so the call keeps the name the job bound
    (``email.automation``). It never fails a model call over a report.
    """
    if feature in EMAIL_AI_FEATURES:
        return f"email.{feature}"
    if feature:
        _log.warning("email.ai_feature_unknown", feature=str(feature)[:40])
    return None


async def _llm_json(
    model: str,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int,
    temperature: float = 0.0,
    feature: str | None = None,
    **extra: Any,
) -> tuple[Any, str, str]:
    """The single seam for the email package's "ask the LLM, get JSON" calls.

    Runs a JSON-mode chat completion via ``acompletion_with_fallback`` — forcing
    ``response_format={"type": "json_object"}`` (dropped automatically for models
    that don't support it) — and parses the reply with :func:`_safe_json`.

    Returns ``(data, content, used_model)``:
    - ``data`` — the parsed JSON, or ``None`` when the reply wasn't valid JSON;
    - ``content`` — the raw reply text (for logging an unparseable sample);
    - ``used_model`` — the model the fallback chain actually used.

    Errors are the caller's concern: each call site wraps this in its own
    try/except with a fail-closed default, so this helper does not swallow
    exceptions.

    WS-17 EM-T4b: the model await sits inside ``llm_slot``. In the automation
    scope it holds one permit of the cap and counts one request against the
    daily budget of the mailbox. In ``enforce`` past the limit it raises
    ``LLMBudgetExhausted`` and makes no call. Outside the scope it does
    nothing. The signature does not change: the scope carries the account.

    ``extra`` holds the options of the request that the Router forwards, for
    example ``thinking``. ``acompletion_with_fallback`` sends only the keys
    that ``acb_llm.routed._FORWARDABLE`` names to the Router. A caller with
    no option sends the same request as before.

    ``feature`` is a name of :data:`EMAIL_AI_FEATURES`, as ``rule_match``. The
    call reports the agent ``email.<feature>`` for itself alone, unless a chat
    agent such as ``email-assistant`` runs it (AI-call attribution,
    2026-10-10). It changes nothing else about the call.
    """
    from acb_llm.context import acompletion_with_fallback
    from email_ingestion.llm_cap import llm_slot

    # Built before the slot, which holds the leaf model await only (EM-T4b).
    agent = email_feature_agent(feature)
    async with llm_slot():
        resp, used = await acompletion_with_fallback(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            feature=agent,
            **extra,
        )
    content = resp.choices[0].message.content or ""
    return _safe_json(content), content, used


def _fmt_addr_list(field: Any) -> str:
    """A JSONB ``[{name, email}]`` list → ``"Name <email>, …"`` for an LLM prompt
    (To/Cc rendering). Empty string when there are none. Mirrors the classifier's
    recipient formatter so every engine renders recipients identically."""
    try:
        items = field if isinstance(field, list) else json.loads(field or "[]")
    except Exception:  # noqa: BLE001
        return ""
    out: list[str] = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        em, nm = (it.get("email") or "").strip(), (it.get("name") or "").strip()
        if em and nm:
            out.append(f"{nm} <{em}>")
        elif em or nm:
            out.append(em or nm)
    return ", ".join(out)


async def _attachment_summaries(db: Any, message_ids: Any) -> dict[str, str]:
    """Batched: ``{str(message_id): "Attachments: invoice.pdf (application/pdf),
    q3.xlsx (…)"}`` for the messages that HAVE attachments. One query, so callers
    can enrich an LLM prompt with attachment metadata (filename + MIME) without an
    N+1. Empty dict on error / none — callers simply omit the line. Metadata only;
    extracting attachment TEXT (PDF/doc) is a separate, larger feature."""
    ids = [str(m) for m in (message_ids or []) if m]
    if not ids:
        return {}
    try:
        rows = (await db.execute(text(
            # DISTINCT: a copy that a sync left names the file once (task 5779).
            "SELECT DISTINCT message_id, filename, mime_type FROM email_attachments "
            "WHERE message_id::text = ANY(:ids) ORDER BY filename"
        ), {"ids": ids})).fetchall()
    except Exception:  # noqa: BLE001 — table optional / DB hiccup
        return {}
    by_msg: dict[str, list[str]] = {}
    for r in rows:
        name = (getattr(r, "filename", None) or "file").strip()
        mime = (getattr(r, "mime_type", None) or "").strip()
        mid = str(getattr(r, "message_id", "") or "")
        if mid:
            by_msg.setdefault(mid, []).append(
                f"{name} ({mime})" if mime else name)
    return {mid: "Attachments: " + ", ".join(p) for mid, p in by_msg.items()}


def _parse_iso_date(s: str | None, end_of_day: bool) -> datetime | None:
    """Parse a 'YYYY-MM-DD' string into a UTC datetime (or None)."""
    if not s:
        return None
    try:
        d = datetime.strptime(s.strip()[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if end_of_day:
            d = d.replace(hour=23, minute=59, second=59)
        return d
    except (ValueError, TypeError):
        return None


def _date_range_clause(
    account_id: str, start: datetime | None, end: datetime | None,
    only_unread: bool = False, unprocessed_only: bool = False,
) -> tuple[str, dict[str, Any]]:
    """SQL WHERE clause (+ params) for inbox mail in a received_at date range.

    ``unprocessed_only`` restricts to mail the rules have never run over
    (``rules_processed_at IS NULL``). Overlapping backfills are the normal case —
    the date picker is a range, not a cursor, so widening it re-covers everything
    already done. Each of those messages costs a classification call and rewrites
    a label it already has, so skipping them is both cheaper and quieter.

    The watermark is stamped only by runs that actually applied (live, with a
    working provider), so a dry run or a provider-auth failure leaves mail
    eligible rather than silently consuming it.

    It deliberately does NOT check ``rules_held_back_at``. That column marks mail
    "Clean older mail" downloaded and kept away from the AUTOMATIC per-cycle run
    (migration 84); a deliberate, bounded, user-initiated run over a date range
    is exactly the case the hold-back leaves room for. Adding the guard here
    would make backfilled history permanently un-categorizable.
    """
    clause = "em.account_id = :aid AND LOWER(em.folder) = 'inbox'"
    params: dict[str, Any] = {"aid": account_id}
    if start is not None:
        clause += " AND em.received_at >= :start"
        params["start"] = start
    if end is not None:
        clause += " AND em.received_at <= :end"
        params["end"] = end
    if only_unread:
        clause += " AND em.is_read = false"
    if unprocessed_only:
        clause += " AND em.rules_processed_at IS NULL"
    return clause, params


#: Q-MB-1 (``email_app_master_plan.md`` §11.8), owner, 2026-10-23: the most
#: mailboxes that one member connects. The ONE copy of the number. The chat
#: agent reads it from ``GET /email/accounts`` (``mailbox_limit``) and never
#: keeps its own.
MAX_MAILBOXES_PER_MEMBER = 5
MAILBOX_LIMIT_DETAIL = (
    f"You have {MAX_MAILBOXES_PER_MEMBER} mailboxes connected, the most one "
    "member can have. Disconnect one first."
)


async def member_mailbox_count(db: Any, member: str) -> int:
    """How many mailboxes ``member`` has in the bound tenant.

    A disconnect deletes the row (``DELETE /email/accounts/{id}``), so every
    row counts. The caller holds the ``tenant_session``.
    """
    return int((await db.execute(
        # private-only: the cap of Q-MB-1 counts the member's own rows. SM-3
        # leaves a shared row out of the count (Q-SM-5, WS-65).
        text("SELECT count(*) FROM email_accounts WHERE lower(user_id) = :m"),
        {"m": (member or "").strip().lower()},
    )).scalar() or 0)


async def enforce_mailbox_limit(db: Any, member: str) -> None:
    """Raise 409 when ``member`` already has the most mailboxes.

    Call it inside the block that inserts the new row, and never for a
    reconnect. A transaction lock on the member serializes two tabs that race,
    so both cannot pass the count (Q-MB-1).
    """
    key = (member or "").strip().lower()
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                     {"k": f"email-mailbox-limit:{key}"})
    if await member_mailbox_count(db, key) >= MAX_MAILBOXES_PER_MEMBER:
        raise HTTPException(status_code=409, detail=MAILBOX_LIMIT_DETAIL)


def _default_label(provider: str) -> str:
    labels = {"gmail": "Gmail", "microsoft": "Outlook", "imap": "Email"}
    return labels.get(provider, "Email")


def email_memory_scope(user_email: str, account_id: str | None) -> str:
    """Namespace email-assistant Mem0 memory PER connected account.

    A user with several inboxes (work + personal) must not have one account's
    learned writing style / reply preferences leak into another's drafting.
    Mem0 keys by a single ``user_id`` string, so we fold the account id into it.

    CRITICAL: reads (``remember`` / ``get_memory_context``) and writes
    (``add_memories_background``) for a given account MUST both pass the value
    returned here, or retrieval silently misses. Falls back to the bare user
    email when no account is resolved (legacy / cross-account global scope).

    This is used ONLY for the gateway-side direct Mem0 calls. It is deliberately
    NOT pushed into the agent's memory ContextVar — the email-assistant reuses
    that same var as its ``X-User-Email`` gateway-auth identity, so a scoped
    value there would break the agent's tool calls.

    The account id goes into the key in canonical form, ``str(UUID(id))``,
    when it parses as a UUID (WS-17 EM-T8f-1, review round 2). Some writers
    take the id from the REQUEST. Postgres finds the row for an id in
    capitals or with no hyphens, and the key then differed from the key of
    the database id, so the disconnect purge missed it. An id that is not a
    UUID stays as it is. The canonical form of a canonical id is the same id,
    so a key that a writer built from a database id does not change.
    """
    uid = (user_email or "").strip().lower()
    aid = str(account_id or "").strip()
    if aid:
        # Not a UUID: the key keeps the id as it is.
        with suppress(ValueError):
            aid = str(UUID(aid))
    return f"{uid}#acct:{aid}" if (uid and aid) else uid


def _is_body_truncated(body_text: str, body_html: str) -> bool:
    """Check whether a stored message body was truncated at sync time."""
    if body_text and len(body_text.encode("utf-8", errors="replace")) >= MAX_BODY_TEXT_BYTES:
        return True
    if body_html and len(body_html.encode("utf-8", errors="replace")) >= MAX_BODY_HTML_BYTES:
        return True
    return False


def _html_remote(body_html: str | None, received_at: Any) -> bool:
    """True when the provider holds the HTML and the store holds none.

    The ONE rule of ``html_remote`` (WS-17 EM-S1, §14.4.2 item 3). It is true
    only with the flag of ``html_tier.from_provider`` on, ``body_html`` NULL,
    and a cold message. The test is ``IS NULL``, so an empty string that a
    writer stored is not remote. ``html_tier`` owns the window.
    """
    return (
        body_html is None
        and html_tier.is_cold(received_at)
        and html_tier.from_provider()
    )


def _row_to_message(row: Any) -> EmailMessageModel:
    """Convert a database row to an EmailMessageModel."""
    def _parse_jsonb(val: Any) -> Any:
        if val is None:
            return None
        if isinstance(val, str):
            return json.loads(val)
        return val

    def _parse_address_list(val: Any) -> list[EmailAddressModel]:
        data = _parse_jsonb(val) or []
        if isinstance(data, list):
            return [
                EmailAddressModel(
                    name=a.get("name", ""),
                    email=a.get("email", ""),
                )
                for a in data
            ]
        return []

    def _parse_address(val: Any) -> EmailAddressModel | None:
        data = _parse_jsonb(val)
        if data:
            return EmailAddressModel(
                name=data.get("name", ""),
                email=data.get("email", ""),
            )
        return None

    return EmailMessageModel(
        id=str(row.id),
        provider_message_id=row.provider_message_id,
        thread_id=row.thread_id,
        account_id=str(row.account_id),
        folder=row.folder,
        labels=list(row.labels) if row.labels else [],
        from_address=_parse_address(row.from_address),
        to_addresses=_parse_address_list(row.to_addresses),
        cc_addresses=_parse_address_list(row.cc_addresses),
        bcc_addresses=_parse_address_list(row.bcc_addresses),
        subject=row.subject or "",
        body_text=row.body_text or "",
        body_html=row.body_html,
        html_remote=_html_remote(row.body_html, row.received_at),
        body_truncated=_is_body_truncated(
            row.body_text or "", row.body_html or ""
        ),
        snippet=row.snippet or "",
        has_attachments=row.has_attachments or False,
        attachments=[],  # populated by get_message endpoint
        is_read=row.is_read or False,
        is_starred=row.is_starred or False,
        is_flagged=row.is_flagged or False,
        importance=getattr(row, "importance", None) or "normal",
        categories=list(row.categories) if getattr(row, "categories", None) else [],
        received_at=row.received_at.isoformat() if row.received_at else None,
        synced_at=row.synced_at.isoformat() if row.synced_at else None,
        snoozed_until=(
            row.snoozed_until.isoformat()
            if getattr(row, "snoozed_until", None) else None),
    )


async def _upsert_message(
    db: Any, account_id: str, msg: Any, *, reclaim: bool = False,
) -> None:
    """Insert/update one normalized provider message into ``email_messages``.

    Thin gateway adapter over the shared ingest helper
    (:func:`email_ingestion.persist.upsert_message`) — the ONE upsert every
    ingest path shares. Used here by the on-demand history backfill.
    ``reclaim`` goes to the upsert. The caller passes the
    ``REKEYS_MESSAGE_IDS`` attribute of its provider (WS-17 EM-G1, D-EM-34).
    """
    from email_ingestion.persist import upsert_message
    from gateway.calendar_sync.flags import invites_allowed

    # CE-16b: a mail that "Load older" stores first is read for its invite too.
    marked = {"mark_invite": True} if invites_allowed(current_tenant()) else {}
    await upsert_message(db, account_id, msg, reclaim=reclaim, **marked)


#: Task 5779, the read guard: two rows of a mail with one name, size, type and
#: this key are copies, and the oldest shows. IMAP and Outlook keep each row:
#: their key holds. In a Gmail mailbox a sync once left copies, and at most one
#: of them has a part id. Two part ids are two files, an inline one and an
#: attached one, so both show (task 6040). A draft can move a file to another
#: part, so its rows stay copies.
_ATTACHMENT_COPY = (
    "CASE WHEN ac.provider <> 'gmail' THEN ea.id::text"
    " WHEN LOWER(COALESCE(em.folder, '')) IN ('drafts', 'draft') THEN NULL"
    " ELSE COALESCE(ea.provider_part_id, (SELECT MIN(c.provider_part_id)"
    "  FROM email_attachments c WHERE c.message_id = ea.message_id"
    "  AND c.filename = ea.filename AND c.size_bytes IS NOT DISTINCT FROM ea.size_bytes"
    "  AND c.mime_type IS NOT DISTINCT FROM ea.mime_type)) END")


async def _fetch_attachments(db: Any, message_id: str) -> list[AttachmentModel]:
    """Fetch attachment metadata for a message."""
    result = await db.execute(
        text(
            # Task 5779, the read guard (``_ATTACHMENT_COPY``).
            "SELECT * FROM ("
            " SELECT DISTINCT ON (ea.filename, ea.size_bytes, ea.mime_type,"
            f"  {_ATTACHMENT_COPY})"
            "  ea.id, ea.filename, ea.mime_type, ea.size_bytes, ea.download_url"
            " FROM email_attachments ea"
            " JOIN email_messages em ON em.id = ea.message_id"
            " JOIN email_accounts ac ON ac.id = em.account_id"
            " WHERE ea.message_id = :mid"
            " ORDER BY ea.filename, ea.size_bytes, ea.mime_type,"
            f"  {_ATTACHMENT_COPY},"
            "  ea.created_at ASC NULLS LAST, ea.id"
            ") a ORDER BY filename"
        ),
        {"mid": message_id},
    )
    rows = result.fetchall()
    gateway_url = os.environ.get("GATEWAY_EXTERNAL_URL", "")
    return [
        AttachmentModel(
            id=str(r.id),
            filename=r.filename,
            mime_type=r.mime_type,
            size_bytes=r.size_bytes,
            download_url=f"{gateway_url}/email/attachments/{r.id}/download" if gateway_url else None,
        )
        for r in rows
    ]


async def _fetch_attachments_batch(
    db: Any, message_ids: list[str]
) -> dict[str, list[AttachmentModel]]:
    """Attachment metadata for MANY messages in one query, keyed by message id.

    The conversation/thread list uses this so EVERY message in the thread carries
    its own attachments (the single-message detail path uses _fetch_attachments).
    Mirrors that helper's download_url construction. Returns {} on no input."""
    out: dict[str, list[AttachmentModel]] = {}
    if not message_ids:
        return out
    result = await db.execute(
        text(
            # Task 5779, the read guard, as in _fetch_attachments.
            "SELECT * FROM ("
            " SELECT DISTINCT ON (ea.message_id, ea.filename, ea.size_bytes,"
            f"  ea.mime_type, {_ATTACHMENT_COPY})"
            "  ea.message_id, ea.id, ea.filename, ea.mime_type, ea.size_bytes"
            " FROM email_attachments ea"
            " JOIN email_messages em ON em.id = ea.message_id"
            " JOIN email_accounts ac ON ac.id = em.account_id"
            " WHERE ea.message_id::text = ANY(:mids)"
            " ORDER BY ea.message_id, ea.filename, ea.size_bytes, ea.mime_type,"
            f"  {_ATTACHMENT_COPY},"
            "  ea.created_at ASC NULLS LAST, ea.id"
            ") a ORDER BY message_id, filename"
        ),
        {"mids": [str(m) for m in message_ids]},
    )
    gateway_url = os.environ.get("GATEWAY_EXTERNAL_URL", "")
    for r in result.fetchall():
        out.setdefault(str(r.message_id), []).append(
            AttachmentModel(
                id=str(r.id),
                filename=r.filename,
                mime_type=r.mime_type,
                size_bytes=r.size_bytes,
                download_url=f"{gateway_url}/email/attachments/{r.id}/download"
                if gateway_url else None,
            )
        )
    return out
