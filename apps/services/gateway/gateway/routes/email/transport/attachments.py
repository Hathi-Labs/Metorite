"""Transport · attachments — attachment download, the text of an attachment,
and the sandboxed image proxy.

The download route and the text route (WS-17 EM-T11) share ONE owned fetch,
:func:`_fetch_owned_attachment`: the ownership query, the tenant cache and the
provider dance. No second copy of the ownership query exists.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import tempfile
import threading
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin, urlparse

import httpx
from acb_auth import UserContext, get_current_user
from acb_common import db_busy
from acb_common.email_attachment_text_flag import email_attachment_text_on
from acb_common.public_address import host_is_public
from acb_common.tenant_redis import (
    BINARY_POOL_MAX_CONNECTIONS,
    get_tenant_redis,
    key,
    organization_scope,
)
from acb_skills import attachment_ocr
from acb_skills.attachment_child import LARGE_DEADLINE_SECONDS, LARGE_MAX_FILE_BYTES
from acb_skills.attachment_text import (
    LEGACY_OFFICE,
    READ_SUFFIXES,
    ReaderBusy,
    text_state,
    unsupported_sentence,
)
from acb_skills.attachment_tools import parse_bounded, parse_large_bounded
from email_ingestion.providers.base import ProviderFileRefused, ProviderSignInUnchecked
from fastapi import Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from gateway.db import TenantUnbound
from gateway.file_headers import one_type, type_guard
from gateway.pdf_render import attachment_disposition
from gateway.routes.email.core import (
    ATTACHMENT_CACHE_TTL_SECS,
    SIGN_IN_REFUSED,
    _log,
    _provider_for_account,
    _provider_for_account_any,
    _tenant_session,
    router,
    signed_in_provider,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from pydantic import BaseModel
from sqlalchemy import text

MAX_PROXY_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
#: A picture from a foreign server loads nothing and runs nothing in a tab.
#: The styles inside an SVG stay, so it looks as the sender drew it.
_PICTURE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; sandbox"

#: How many binary Redis calls run at once in this process. The binary pool
#: of ``tenant_redis`` holds ``BINARY_POOL_MAX_CONNECTIONS`` and raises when it
#: is full, with no wait. Both of its users, the file cache below and the
#: inline pictures (``inline_images.py``), queue on this gate, one below the
#: pool, so a burst waits instead of failing (security review 2026-10-13,
#: P2-1 and P3-c). The pool itself stays as it is.
BINARY_REDIS_GATE_SIZE = max(1, BINARY_POOL_MAX_CONNECTIONS - 1)

#: One gate for each event loop. An ``asyncio.Semaphore`` binds to the loop
#: that first waits on it, so a gate kept across loops would break.
_BINARY_GATES: dict[int, asyncio.Semaphore] = {}


def _binary_redis_gate() -> asyncio.Semaphore:
    """The gate of each call on the binary Redis pool."""
    loop = id(asyncio.get_running_loop())
    gate = _BINARY_GATES.get(loop)
    if gate is None:
        _BINARY_GATES.clear()
        gate = _BINARY_GATES[loop] = asyncio.Semaphore(BINARY_REDIS_GATE_SIZE)
    return gate


def _resolve_is_public(host: str) -> bool:
    """True only if every A/AAAA record for host is a public, routable IP.

    Blocks SSRF to loopback/private/link-local/metadata endpoints. The rules
    live in ``acb_common.public_address``, the one shared test.
    """
    return host_is_public(host)


@router.get("/image-proxy")
async def image_proxy(
    url: str = Query(..., max_length=4096),
    user: UserContext = Depends(get_current_user),
):
    """Fetch a remote email image server-side and stream it back.

    Lets the reading pane show images without the sender's tracking pixel
    seeing the *user's* IP — only the gateway's IP is exposed.  Guarded
    against SSRF (scheme + private-IP checks) and size-capped.
    """
    # This proxy fetches arbitrary URLs server-side, so it must not be an open
    # relay: require an authenticated caller. (Direct-to-gateway requests resolve
    # to anonymous now that the header-trust bypass is closed.)
    if not user.email:
        raise HTTPException(status_code=401, detail="Unauthorized")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid image URL")
    if not await asyncio.to_thread(_resolve_is_public, parsed.hostname):
        raise HTTPException(status_code=400, detail="Blocked image host")

    try:
        # Follow redirects MANUALLY, re-validating each hop's host against the
        # public-IP guard. httpx's own follow_redirects only checks the first URL,
        # then happily jumps to an internal target (SSRF). Images legitimately
        # redirect via CDNs, so we can't just disable redirects here.
        async with httpx.AsyncClient(
            follow_redirects=False, timeout=15.0
        ) as client:
            current = url
            resp = None
            for _ in range(4):  # initial request + up to 3 redirects
                resp = await client.get(
                    current,
                    headers={
                        "User-Agent": "Mozilla/5.0 (Metorite image proxy)",
                        "Accept": "image/*",
                    },
                )
                if resp.is_redirect and resp.headers.get("location"):
                    nxt = urljoin(current, resp.headers["location"])
                    p = urlparse(nxt)
                    if p.scheme not in ("http", "https") or not p.hostname:
                        raise HTTPException(
                            status_code=400, detail="Invalid redirect")
                    if not await asyncio.to_thread(_resolve_is_public, p.hostname):
                        raise HTTPException(
                            status_code=400, detail="Blocked redirect host")
                    current = nxt
                    continue
                break
            else:
                raise HTTPException(status_code=400, detail="Too many redirects")
            resp.raise_for_status()
            # Task 7262. The sender of the mail picks this server and its header.
            # "image/png, text/html" is HTML to a browser, so only ONE clean
            # image type passes, and an SVG runs nothing when a tab opens it.
            # A server that sends the same type twice still passes.
            sent = {one_type(part) for part in resp.headers.get("content-type", "").split(",")}
            content_type = (sent.pop() if len(sent) == 1 else None) or ""
            if not content_type.startswith("image/"):
                raise HTTPException(status_code=415, detail="Not an image")
            content = resp.content
            if len(content) > MAX_PROXY_IMAGE_BYTES:
                raise HTTPException(status_code=413, detail="Image too large")
            return StreamingResponse(
                io.BytesIO(content),
                media_type=content_type,
                headers={
                    "Content-Length": str(len(content)),
                    "Cache-Control": "private, max-age=3600",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": _PICTURE_POLICY,
                },
            )
    except HTTPException:
        raise
    except Exception as exc:
        _log.warning("image_proxy.failed", error=str(exc)[:200])
        raise HTTPException(status_code=502, detail="Failed to fetch image")


# ── The one owned fetch of an attachment (WS-17 EM-T11) ─────────────────────


@dataclass(frozen=True)
class _OwnedAttachment:
    """The row and the bytes of one attachment that the caller owns.

    ``stopped`` holds what the caller's ``stop`` returned, and then
    ``content`` is empty: the helper read no cache and called no provider.

    ``pending`` is the provider read, which is still to come. It is a
    :class:`_PendingFile` for Gmail and Outlook (EM-T4a-4), and an
    ``imap_files.PendingRead`` for IMAP (task 6029). ⚠️ Each caller gives the
    answer to ``imap_files.read_pending``, after its session has closed.
    Fence: ``tests/unit/test_email_imap_files_source.py``.
    """

    row: Any
    content: bytes = b""
    cached: bool = False
    stopped: Any = None
    pending: Any = None


@dataclass(frozen=True)
class _PendingFile:
    """What the read of a Gmail or Outlook file needs, with no session open."""

    provider: Any
    store: Any
    account_id: str
    #: The organization of the cache entry. None: the read writes no cache.
    cache_org: Any
    max_bytes: int | None


async def _fetch_owned_attachment(
    db: Any,
    attachment_id: str,
    user: UserContext,
    *,
    max_bytes: int | None = None,
    stop: Callable[[Any], Awaitable[Any]] | None = None,
) -> _OwnedAttachment:
    """The row and the bytes of an attachment of the caller's own mail.

    The ONE fetch of the download route and the text route (EM-T11,
    ``email_app_master_plan.md`` §10.4.12). It keeps this order:

    1. The ownership query runs first, and a row of another member is 404.
       A UUID in a spelling that :func:`_canonical_uuid` reads goes into the
       query in its canonical form.
    2. *stop* sees the owned row. A truthy answer ends the fetch here, with
       no cache read and no provider call.
    3. *max_bytes* refuses a row whose stored size is larger, with 413,
       before the cache and the provider.
    4. The cache: only with an organization in the session, inside
       ``organization_scope``, on the binary pool, keyed by the id of the ROW.
       So two spellings of one id share one entry. A Redis failure turns the
       cache off for this request.
    5. The load of the provider, inside the caller's tenant session. The
       answer is then ``pending``.
    6. ``imap_files.read_pending``, which the caller calls after its session
       has closed (EM-T4a-4). It signs in, downloads the file and writes the
       cache. It caches only bytes that are not empty and not over
       *max_bytes*. A file that the text route refuses takes no cache space.

    ⚠️ **The caller opens the tenant session, OUTSIDE its own ``try``**
    (EM-T11 review round 1). So ``TenantUnbound`` and a refused connect reach
    the handlers of ``main.py`` (403 or 503, and 503 "busy"), as they did
    before EM-T11. Inside a route's ``except Exception`` they became a 500 or
    a 502. Fence: ``TestTheSessionFaultsReachTheHandlers``.
    """
    aid = _canonical_uuid(attachment_id) or attachment_id
    # Look up attachment and verify user owns the parent message
    result = await db.execute(
        text(
            """SELECT ea.id, ea.filename, ea.mime_type, ea.size_bytes,
                      ea.provider_attachment_id, ea.storage_path,
                      em.provider_message_id, em.account_id, p.provider,
                      em.id AS message_id, em.received_at
               FROM email_attachments ea
               JOIN email_messages em ON ea.message_id = em.id
               JOIN email_accounts p ON em.account_id = p.id
               WHERE ea.id = :aid AND """
            + mailbox_predicate("p", uid="user_id", level="read")
        ),
        {"aid": aid, "user_id": user.email or "anonymous"},
    )
    row = result.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Attachment not found")

    stopped = await stop(row) if stop is not None else None
    if stopped:
        return _OwnedAttachment(row=row, stopped=stopped)
    if max_bytes is not None and (row.size_bytes or 0) > max_bytes:
        raise HTTPException(status_code=413, detail=_too_large(max_bytes))

    return await _bytes_of_row(
        db, row, org_id=user.organization_id,
        user_email=user.email or "anonymous", max_bytes=max_bytes)


async def _bytes_of_row(
    db: Any, row: Any, *, org_id: Any, user_email: str | None,
    max_bytes: int | None,
) -> _OwnedAttachment:
    """The bytes of an attachment row that a caller already proved it may
    read, from the cache, or the ``pending`` read of them.

    The ONE inner fetch of :func:`_fetch_owned_attachment` (the owner proof of
    a member) and :func:`fetch_attachment_for_account` (the account proof of
    a background job). Both share the cache and its caps (§13.5 item 4).
    ``user_email`` None selects the unscoped loader, which the background
    jobs use.

    A file that is not in the cache comes back ``pending``, and this calls no
    provider. The caller closes its session and calls ``read_pending``
    (task 6029 for IMAP, EM-T4a-4 for Gmail and Outlook).
    """
    if str(getattr(row, "provider", None) or "").lower() == "imap":
        from gateway.routes.email.transport import imap_files

        ready = await imap_files.prepare(db, row, org_id=org_id, user_email=user_email)
        if isinstance(ready, bytes):
            return _OwnedAttachment(row=row, content=ready, cached=True)
        return _OwnedAttachment(row=row, pending=ready)

    # ── Ownership confirmed — NOW it's safe to serve from the Redis cache.
    #    Reading the cache before this check was an IDOR: any caller who knew
    #    an attachment_id could pull another user's cached bytes. ──
    #    The key carries the tenant (MT-1e, EM-T2b): the session's org is
    #    bound for each Redis call, so org B never reads org A's entry for
    #    the same attachment id. No org in the session → no cache at all,
    #    and no Redis call. The binary pool returns bytes unchanged.
    #    The key holds the id of the ROW, never the path text (review round
    #    1): `uuid.UUID` and asyncpg read an upper-case id and extra hyphens,
    #    and each spelling used to write its own 15 MB entry.
    use_cache = bool(org_id)
    cached: bytes | None = None
    if use_cache:
        try:
            async with _binary_redis_gate():
                with organization_scope(org_id):
                    cached = await get_tenant_redis(binary=True).get(
                        key("email-att", str(row.id))
                    )
        except Exception:
            use_cache = False  # fall through to provider fetch
    if cached:
        return _OwnedAttachment(row=row, content=cached, cached=True)

    account_id = str(row.account_id)
    if user_email is None:
        provider, store, _owner = await _provider_for_account_any(db, account_id)
    else:
        provider, store, _owner = await _provider_for_account(db, account_id, user_email)
    return _OwnedAttachment(row=row, pending=_PendingFile(
        provider=provider, store=store, account_id=account_id,
        cache_org=org_id if use_cache else None, max_bytes=max_bytes))


async def _read_file(got: _OwnedAttachment) -> _OwnedAttachment:
    """*got* with the bytes of its :class:`_PendingFile`, and the cache write.

    ⚠️ Only ``imap_files.read_pending`` calls it, with NO session open.
    """
    row, due = got.row, got.pending
    async with signed_in_provider(
        due.provider, due.store, due.account_id, refused=SIGN_IN_REFUSED,
    ) as provider:
        content = await provider.get_attachment(
            row.provider_message_id, row.provider_attachment_id
        )

    # ── Store in Redis cache ── never empty bytes: an Outlook item or
    #    reference attachment gives b"", and a cached b"" reads as a miss.
    #    Never bytes over *max_bytes* either: the stored size can be NULL or
    #    wrong, and the caller refuses such a file (review round 1).
    fits = due.max_bytes is None or len(content or b"") <= due.max_bytes
    if due.cache_org and content and fits:
        try:
            async with _binary_redis_gate():
                with organization_scope(due.cache_org):
                    await get_tenant_redis(binary=True).setex(
                        key("email-att", str(row.id)),
                        ATTACHMENT_CACHE_TTL_SECS,
                        content,
                    )
        except Exception:
            pass

    return _OwnedAttachment(row=row, content=content or b"")


#: The columns that :func:`_bytes_of_row` reads, by the ACCOUNT of a job.
_ACCOUNT_FILE_SQL = text(
    """SELECT ea.id, ea.filename, ea.mime_type, ea.size_bytes,
              ea.provider_attachment_id, ea.storage_path,
              em.provider_message_id, em.account_id, p.provider,
              em.id AS message_id, em.received_at
       FROM email_attachments ea
       JOIN email_messages em ON ea.message_id = em.id
       JOIN email_accounts p ON em.account_id = p.id
       WHERE ea.id = CAST(:aid AS uuid)
         AND em.account_id = CAST(:account_id AS uuid)""")


async def fetch_attachment_for_account(
    db: Any, attachment_id: str, account_id: str, *, max_bytes: int,
) -> _OwnedAttachment | None:
    """The row and the bytes of a file of the mailbox ``account_id``, or None.

    WS-17 EM-T14b-2 (§13.5 item 4). A background job holds an account id
    from the loop, never a member request. The SQL binds the account, so a
    file of another mailbox answers None (fence: M6 of §13.9.2). Row level
    security binds the organization, which comes from ``current_tenant()``.
    A file over ``max_bytes`` by its stored size answers None before the
    cache and the provider. The caller opens the tenant session. It calls
    ``read_pending`` after that session has closed, as the route does.
    """
    from gateway.db import current_tenant

    aid = _canonical_uuid(attachment_id)
    acc = _canonical_uuid(account_id)
    if aid is None or acc is None:
        return None
    row = (await db.execute(
        _ACCOUNT_FILE_SQL, {"aid": aid, "account_id": acc})).fetchone()
    if row is None or (row.size_bytes or 0) > max_bytes:
        return None
    org = current_tenant()
    return await _bytes_of_row(db, row, org_id=str(org) if org else None,
                               user_email=None, max_bytes=max_bytes)


async def fetch_file_for_account(
    attachment_id: str, account_id: str, *, max_bytes: int, fresh: bool = False,
) -> _OwnedAttachment | None:
    """The row and the bytes of a file of the mailbox *account_id*, with NO
    session open across the provider call (WS-MIQ MIQ-2, R-MIQ-5).

    The account proof and the SQL are those of
    :func:`fetch_attachment_for_account`. This one takes three steps, as
    ``inline_images`` does: a session that reads the row and the credentials,
    the provider with no session, and a new session only when the provider
    rotated its tokens. None means that the row is gone, or that its stored
    size is over *max_bytes*. A file that the provider gives over *max_bytes* raises ``ProviderFileRefused`` (413).

    A file of Gmail or Outlook goes into NO cache. A file of an IMAP mailbox
    goes through ``imap_files``, which reads the whole mail once and keeps its
    own cache, so the other files of the mail cost no second read. That cache
    lasts ``BACKGROUND_KEEP_S`` here, because no member waits for these files.
    *fresh* reads past that cache, for a caller that must know if the mail server
    answers.
    """
    from gateway.db import current_tenant
    from gateway.routes.email.transport.imap_files import (
        BACKGROUND_KEEP_S,
        prepare_mail,
        read_pending,
    )

    aid, acc = _canonical_uuid(attachment_id), _canonical_uuid(account_id)
    if aid is None or acc is None:
        return None
    async with _tenant_session() as db:
        row = (await db.execute(
            _ACCOUNT_FILE_SQL, {"aid": aid, "account_id": acc})).fetchone()
        if row is None or (row.size_bytes or 0) > max_bytes:
            return None
        imap = str(row.provider or "").lower() == "imap"
        if imap:
            org = str(current_tenant() or "") or None
            if fresh:
                got = _OwnedAttachment(row=row, pending=await prepare_mail(
                    db, row, message_id=str(row.message_id), org_id=org, user_email=None))
            else:
                got = await _bytes_of_row(
                    db, row, org_id=org, user_email=None, max_bytes=max_bytes)
        else:
            provider, store, _owner = await _provider_for_account_any(db, acc)
    if imap:
        if got.pending is not None:
            got = replace(got, pending=replace(got.pending, keep_s=BACKGROUND_KEEP_S))
        return await read_pending(got)
    out = io.BytesIO()
    async with signed_in_provider(provider, store, acc, refused=SIGN_IN_REFUSED):
        await provider.save_attachment(
            row.provider_message_id, row.provider_attachment_id, out,
            max_bytes=max_bytes)
    return _OwnedAttachment(row=row, content=out.getvalue())


#: The bytes of one chunk of a download. A ``BytesIO`` gives one chunk for
#: each LINE, so a file of 26 MB took 30 s (task 6029).
DOWNLOAD_CHUNK_BYTES = 64 * 1024

_NO_BYTES = (
    "The mail provider gave no bytes for this file. It can be a link to a "
    "cloud file. Open it in the mail app."
)


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: str,
    user: UserContext = Depends(get_current_user),
    format_: Literal["table", "slides", "text"] | None = Query(
        None,
        alias="format",
        description="`table` (FV-1) gives a sheet as JSON. `slides` (FV-2) gives a deck as JSON",
    ),
):
    """Proxy download an email attachment, streaming from the provider.

    Checks Redis cache first (TTL 1 hour) to avoid redundant provider API
    calls for attachments downloaded multiple times. The ownership check, the
    cache and the provider fetch are :func:`_fetch_owned_attachment`.
    """
    # ⚠️ The session opens OUTSIDE the try, as it did before EM-T11 (review
    # round 1). `TenantUnbound` and a refused connect then reach main.py's
    # handlers, never the 500 below.
    async with _tenant_session() as db:
        try:
            got = await _fetch_owned_attachment(db, attachment_id, user)
        except HTTPException:
            raise
        except Exception as exc:
            _log.error("download_attachment.failed", aid=attachment_id, error=str(exc)[:200])
            raise HTTPException(status_code=500, detail="Failed to download attachment")
    from gateway.routes.email.transport.imap_files import read_pending

    # EM-T4a-4: no session is open here.
    try:
        got = await read_pending(got)
    except (HTTPException, ProviderSignInUnchecked):
        raise  # its own answer: 401, or the 503 of main.py
    except Exception as exc:
        _log.error("download_attachment.failed", aid=attachment_id, error=str(exc)[:200])
        raise HTTPException(
            status_code=500, detail="Failed to download attachment") from None
    row = got.row
    attached_mail = _mime_base(row.mime_type).startswith("message/")
    if not got.content and (attached_mail or getattr(row, "size_bytes", None)):
        # Task 6029: an attached mail came back as a file of 0 bytes.
        raise HTTPException(status_code=422, detail=_NO_BYTES)
    if format_ in ("table", "slides", "text"):
        # The ownership check and the provider fetch above are the download's,
        # so the preview has the download's access (FV-1, FV-2).
        from gateway.table_preview import preview_response

        return await preview_response(format_, got.content, _text_suffix(row.filename, row.mime_type))

    # A hit keeps the octet-stream default, and a miss sends the row's type
    # as it is, exactly as the route did before EM-T11.
    media_type = (row.mime_type or "application/octet-stream") if got.cached else row.mime_type
    name = row.filename or "attachment"
    if _mime_base(row.mime_type) == _ATTACHED_MAIL and _name_suffix(name) != ".eml":
        name += ".eml"  # Outlook names it after its subject
    content, step = got.content, DOWNLOAD_CHUNK_BYTES
    return StreamingResponse(
        (content[i:i + step] for i in range(0, len(content), step)),
        media_type=media_type,
        headers={
            # A sender chooses the name. The one builder drops the quotes and
            # the line breaks, and it carries a name outside Latin-1, which
            # answered 500 before task 6029.
            "Content-Disposition": attachment_disposition(name),
            **type_guard(media_type),
            "Content-Length": str(len(got.content)),
            "X-Cache": "HIT" if got.cached else "MISS",
        },
    )


# ── The text of an attachment, for the email assistant (WS-17 EM-T11) ───────

#: The bytes that the text route reads at most. Above it the route answers 413.
MAX_TEXT_INPUT_BYTES = 15 * 1024 * 1024
#: The bytes that the text route reads at most for an organization that
#: ``EMAIL_LARGE_ATTACHMENT_READ_ORGS`` names (task 6227). Above it, 413.
MAX_LARGE_TEXT_INPUT_BYTES = LARGE_MAX_FILE_BYTES
#: The characters that the text route returns at most. ``truncated`` says when
#: it cut. The shared reader's own caps bind first (``attachment_text``).
MAX_TEXT_OUTPUT_CHARS = 48_000

#: The type of a file whose name has no suffix. A name WITH a suffix decides by
#: the suffix alone, so a ``.exe`` that claims ``text/plain`` stays unread and a
#: ``.txt`` that claims ``image/png`` reads as text.
_SUFFIX_OF_MIME = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.presentation": ".odp",
    "application/rtf": ".rtf",
    "text/rtf": ".rtf",
    "text/html": ".html",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "text/tab-separated-values": ".tsv",
    "application/json": ".json",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "application/yaml": ".yaml",
    "text/yaml": ".yaml",
    "application/msword": ".doc",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.ms-outlook": ".msg",
    "application/zip": ".zip",
    "application/x-zip-compressed": ".zip",
    "text/calendar": ".ics",
    "text/vcard": ".vcf",
    "text/x-vcard": ".vcf",
}
#: The type of an attached mail. It wins over the suffix of the name.
_ATTACHED_MAIL = "message/rfc822"
_IMAGE_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic",
})
#: A UUID as hex digits and hyphens only, the forms that asyncpg also reads.
#: ``uuid.UUID`` also takes braces and ``urn:uuid:``, and asyncpg refuses both.
_UUID_TEXT = re.compile(r"[0-9A-Fa-f-]+")
#: The database libraries. An error from one of them is a fault of the
#: database, and the text route never blames the mail provider for it.
_DB_LIBRARIES = frozenset({"sqlalchemy", "asyncpg", "psycopg", "psycopg_pool"})

_IMAGE_REASON = (
    "This attachment is an image. I cannot read the text of an image, "
    "because I have no OCR. Ask the member to type the words that matter, or "
    "for a PDF with text."
)
_EMPTY_REASON = (
    "The mail provider gave no bytes for this attachment. It can be a link "
    "to a cloud file. Ask the member to open it in the mail app, and to attach "
    "the file here."
)
_NO_TEXT_REASON = (
    "This file holds no text that I can read. A scanned page is an image, "
    "and I cannot read the text of an image. Ask the member for a copy with "
    "text, or to type the words that matter."
)
_NO_PAGE_REASON = (
    "I could not read the text of any page of this PDF. The file can be "
    "damaged, or its pages use a form that I cannot read. Ask the member to "
    "print it to a new PDF, or for a text copy."
)
_BUSY_REASON = (
    "I am reading another file for you now, and it took too long. "
    "Try again when that read is done."
)
_LARGE_BUSY_REASON = (
    "Another large file is being read now, so I did not read this one. "
    "Try again in a minute."
)
_LARGE_SLOW_REASON = (
    "This file is large, and too little time was left to read it now. "
    "Try again in a minute."
)
_LARGE_NO_TEXT_REASON = (
    "This file has no text layer, and it is too large to OCR. A scanned page "
    "is an image. Ask the member for a copy with text, or for the pages that "
    "matter as a smaller file."
)


class AttachmentTextModel(BaseModel):
    """The answer of ``GET /email/attachments/{id}/text``.

    ``kind`` is the type that the shared reader read (a key of
    ``acb_skills.attachment_text.KIND_NAMES``, such as ``pdf``, ``docx`` or
    ``pptx``), or one of four answers with no text:
    ``unsupported`` (a type that the slice does not read),
    ``no_text`` (an image, or a file with no text layer) and ``unreadable``
    (the reader refused the file: a password, a limit, a broken file, no page
    that parsed, or a busy reader), and ``busy`` (the OCR slot was in use,
    WS-67 OA-3: try again). Each answer with no text carries
    ``reason``, a sentence for the member. ``chars`` counts the text that the
    reader got, before the cut. ``offset`` is the character where ``text``
    starts, and ``next_offset`` is the one where the next part starts, or
    ``None`` when ``text`` reaches the end.
    """

    filename: str
    mime_type: str
    kind: str
    text: str = ""
    truncated: bool = False
    chars: int = 0
    reason: str | None = None
    offset: int = 0
    next_offset: int | None = None


def _too_large(limit: int) -> str:
    return (
        f"This file is larger than {limit // (1024 * 1024)} MB, so I did not read it. "
        "Attach a smaller file, or a part of it."
    )


def _mime_base(mime: str | None) -> str:
    return (mime or "").split(";", 1)[0].strip().lower()


def _name_suffix(filename: str | None) -> str:
    """The suffix of the file name, lower case, else ``""``."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return os.path.splitext(name)[1].lower()


def _text_suffix(filename: str | None, mime: str | None) -> str:
    """The suffix of the file name, lower case. With none, the suffix of the
    type, else ``""``. An attached mail is ``.eml`` whatever its name is,
    because Outlook names it after its subject, which can end in ``.pdf``."""
    if _mime_base(mime) == _ATTACHED_MAIL:
        return ".eml"
    return _name_suffix(filename) or _SUFFIX_OF_MIME.get(_mime_base(mime), "")


def _no_fetch(row: Any, *, ocr: bool = True) -> tuple[str, str] | None:
    """``(kind, reason)`` when the route answers without the bytes, else None.

    The owned row decides it, before the cache and the provider: an image, and
    a type that the shared reader does not read. Never a guess: an unknown
    type is never decoded as text. A file of an IMAP mailbox has the same
    rules as each other file (task 6029).

    A name with a suffix decides by the suffix alone (departure 2), so an
    image type does not override ``.txt`` or ``.pdf`` (review round 1). The
    one type that wins over a suffix is ``message/rfc822``, an attached mail
    (:func:`_text_suffix`). The route reads one since task 6040.

    *ocr* ``False`` answers as with ``ATTACHMENT_OCR`` off (fix round 2): the
    reply drafter reads with no OCR. It also reads no ``.zip``: the names of its
    files are not the text of a file.
    """
    use_ocr = ocr and attachment_ocr.ocr_enabled()
    named = _name_suffix(row.filename)
    mime = _mime_base(row.mime_type)
    suffix = _text_suffix(row.filename, row.mime_type)
    if suffix == ".eml":
        return None
    if suffix in _IMAGE_SUFFIXES or (not named and mime.startswith("image/")):
        # WS-67 OA-3: with ATTACHMENT_OCR on, an image of a kind that OCR reads
        # is fetched and read. Any other image kind says so.
        if use_ocr and attachment_ocr.image_suffix(named, mime):
            return None
        if use_ocr:
            return "no_text", attachment_ocr.OTHER_IMAGE_SENTENCE
        return "no_text", _IMAGE_REASON
    if suffix not in READ_SUFFIXES or (suffix == ".zip" and not ocr):
        return "unsupported", unsupported_sentence(suffix)
    return None


def _cache_namespace(*, ocr: bool = True) -> str:
    """The tenant Redis namespace of the text cache.

    With ``ATTACHMENT_OCR`` on (WS-67 OA-3) the answers of an OCR read live
    under their own name. So a "no text" answer that was cached before the
    flag turned on does not hide the OCR text for the hour of its TTL. A read
    with *ocr* ``False`` uses the old name (fix round 2), so it never writes a
    "no text" answer where an OCR read looks, and never reads an OCR answer.

    A change of what the reader reads takes a new ``v`` number here, so the
    "I cannot read it" of the release before does not stay for its hour.
    """
    if ocr and attachment_ocr.ocr_enabled():
        return "email-att-text-v2-ocr"
    return "email-att-text-v2"


def _canonical_uuid(value: str) -> str | None:
    """The canonical form of a UUID, else ``None``.

    Strict: hex digits and hyphens only, 32 digits. ``uuid.UUID`` also takes
    braces and ``urn:uuid:``, which asyncpg refuses, so the text route answers
    404 for such an id (review round 1).
    """
    raw = str(value or "")
    if not _UUID_TEXT.fullmatch(raw) or len(raw.replace("-", "")) != 32:
        return None
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return None


def _is_database_fault(exc: BaseException) -> bool:
    """True for a fault of the database, never of the mail provider.

    ``TenantUnbound`` and a refused connect (``acb_common.db_busy``) keep the
    answers of ``main.py``: 403 or 503, and 503 "busy". Any other error of a
    database library is the generic 500. Each is ours, not the provider's.
    """
    if isinstance(exc, TenantUnbound) or db_busy.is_db_unavailable(exc):
        return True
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen and len(seen) < 8:
        seen.add(id(cur))
        if type(cur).__module__.split(".", 1)[0] in _DB_LIBRARIES:
            return True
        cur = cur.__cause__
    return False


# ── The text cache and one read for each member (review round 1) ────────────

#: The members with a text read in flight, as (organization, email).
#: ⚠️ In memory, and that is enough: the gateway runs as ONE process (one
#: uvicorn with no ``--workers``, ``deploy/hostinger/acb-gateway.service``),
#: and the parse pool of ``attachment_tools`` is one for each process too. A
#: second process would need a lock in Redis.
#: ⚠️ The loop thread changes it and ``_WAITERS`` (task 3888). The parse
#: worker thread calls ``_ReadHold.release`` (H-253), and the release then
#: runs on the loop. Only a release after the loop closed drops a key from
#: another thread. Fence: tests/unit/test_email_attachment_text.py
#: (``TestTheReleaseFromTheWorkerThread``).
_READING: set[tuple[str, str]] = set()


#: The requests of one member that wait for the hold, oldest first. Each
#: waiter is a future that ``release`` resolves.
_WAITERS: dict[tuple[str, str], list[asyncio.Future[None]]] = {}

#: The seconds that a read waits for an earlier read of the same member before
#: it answers busy (Task 3865). The model asks for the files of one mail at
#: once, and the parse pool has two slots, so the hold serves one read at a
#: time. On the OCR path this wait comes after a first fetch of up to
#: :data:`FETCH_TIMEOUT_S` (30 s), so 20 s keeps the two inside the 60 s that
#: ``read_email_attachment`` allows for the whole call. Fence:
#: tests/unit/test_email_attachment_text.py (``TestTheTextRoute``, the tests
#: whose names say "waits", "wait past the limit" and "cached").
HOLD_WAIT_S = 20.0


def _running_loop() -> asyncio.AbstractEventLoop | None:
    """The loop that runs in this thread, or ``None`` in a thread with no loop."""
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


class _ReadHold:
    """One member's right to read a file now, at most one at a time.

    The parse pool has two slots for the whole process. Without this, one
    member who calls the route in a loop holds both slots, and the
    ``read_attachment`` of every other member answers busy. ``take`` runs on
    the event loop with no ``await`` between the test and the add, so two
    requests of one member cannot both take it. ``take_waiting`` queues
    behind the holder for at most :data:`HOLD_WAIT_S`, so a burst of reads
    runs one after the other and does not refuse. ``release`` is safe from
    any thread (task 3888).
    """

    def __init__(self, user: UserContext) -> None:
        self._key = (str(user.organization_id or ""), (user.email or "").strip().lower())
        self._held = False
        self._handed = False
        #: The loop that owns ``_READING`` and ``_WAITERS`` for this hold.
        self._loop = _running_loop()

    def take(self) -> bool:
        if self._held:
            return True
        if self._key in _READING:
            return False
        _READING.add(self._key)
        self._held = True
        return True

    async def take_waiting(self, seconds: float | None = None) -> bool:
        """Take the hold, waiting up to *seconds* (default :data:`HOLD_WAIT_S`)."""
        if self.take():
            return True
        loop = asyncio.get_running_loop()
        end = loop.time() + (HOLD_WAIT_S if seconds is None else seconds)
        while True:
            left = end - loop.time()
            if left <= 0:
                return False
            waiter: asyncio.Future[None] = loop.create_future()
            _WAITERS.setdefault(self._key, []).append(waiter)
            woken = False
            try:
                await asyncio.wait_for(waiter, left)
                woken = True
            except TimeoutError:
                return False
            finally:
                queue = _WAITERS.get(self._key)
                if queue is not None:
                    if waiter in queue:
                        queue.remove(waiter)
                    if not queue:
                        _WAITERS.pop(self._key, None)
                if not woken and waiter.done() and not waiter.cancelled() and not self._held:
                    # Woken, then cancelled before it could take: pass the
                    # turn on, so the queue does not stall.
                    self._wake_next()
            if self.take():
                return True

    def _wake_next(self) -> None:
        for waiter in _WAITERS.get(self._key, ()):
            if not waiter.done():
                waiter.set_result(None)
                return

    def release(self) -> None:
        """Give the hold back and wake the next waiter. Safe from any thread.

        H-253 calls it on the parse worker thread. ``Future.set_result`` from
        that thread does not wake the loop, and in debug mode it raises. So a
        call from another thread only sends the release to the loop of the
        hold (task 3888). A call on that loop releases at once.
        """
        loop = self._loop
        if loop is None or _running_loop() is loop:
            self._release_here()
            return
        try:
            loop.call_soon_threadsafe(self._release_here)
        except RuntimeError as exc:
            # The loop is closed, so no waiter of it is left. Drop the key, so
            # the hold cannot stay for ever. The log holds no member address.
            if self._held:
                _READING.discard(self._key)
                self._held = False
            _log.warning("attachment_text.hold_loop_closed", error=type(exc).__name__)

    def _release_here(self) -> None:
        """The release itself, on the loop thread of the hold."""
        if self._held:
            _READING.discard(self._key)
            self._held = False
            self._wake_next()

    def hand_off(self) -> None:
        """``parse_bounded`` now owns the release: it ends with the worker (H-253)."""
        self._handed = True

    def release_request(self) -> None:
        """The release at the end of a request. A handed-off hold waits for its worker."""
        if not self._handed:
            self.release()


#: The fields of a cached answer. The file name and the type come from the
#: owned row at each read. The cache holds the WHOLE text that the reader got,
#: so a read at an ``offset`` parses nothing. ``truncated`` in the cache says
#: only that the reader stopped early. An entry without ``"whole": true`` is
#: from before ``offset`` (it holds the first part only), and reads as a miss.
_CACHED_FIELDS = ("kind", "text", "truncated", "chars", "reason")

#: The most characters of one file that the cache holds and that an offset
#: can reach (review of #1220, P2). A 2,000,000-character entry can take
#: about 12 MB of Redis after JSON escapes. 1,000,000 is about 300 pages of a document.
MAX_CACHED_TEXT_CHARS = 1_000_000
#: The cap before task 5890. An entry cut there is a miss (see :func:`_cached_text`).
_OLD_CACHE_CAP = 200_000


def _text_part(answer: AttachmentTextModel, offset: int) -> AttachmentTextModel:
    """The part of a whole-text *answer* that starts at character *offset*.

    At most ``MAX_TEXT_OUTPUT_CHARS`` characters. ``truncated`` is true when
    text follows this part, or when the reader stopped early. An answer with
    no text comes back as it is. Fence: tests/unit/test_email_attachment_text.py.
    """
    full = answer.text
    if not full:
        return answer
    start = min(max(0, int(offset or 0)), len(full))
    end = start + MAX_TEXT_OUTPUT_CHARS
    more = end < len(full)
    return answer.model_copy(update={
        "text": full[start:end],
        "truncated": more or answer.truncated,
        "offset": start,
        "next_offset": end if more else None,
    })


def _base(row: Any) -> dict[str, str]:
    return {
        "filename": row.filename or "attachment",
        "mime_type": row.mime_type or "application/octet-stream",
    }


async def _stored_text(
    db: Any, org_id: str | None, row: Any, *, ocr: bool,
) -> AttachmentTextModel | None:
    """The stored text of *row* (WS-MIQ MIQ-2), else ``None``.

    Only after the ownership check of :func:`_fetch_owned_attachment`, in its
    session. With ``EMAIL_ATTACHMENT_TEXT_ORGS`` off for the organization it
    sends no SQL. A row that is not ``done`` gives ``None``, so the file is
    read from the provider as before. So does a ``truncated`` one: the reader
    stopped before the end, and a live read with more time can give the rest.
    *ocr* ``False`` skips a text that OCR read, because that caller asked for
    none.
    """
    if not email_attachment_text_on(org_id):
        return None
    from gateway.routes.email.transport.attachment_texts import read_stored

    got = await read_stored(db, str(row.id))
    if got is None or got.truncated or (got.ocr and not ocr):
        return None
    return AttachmentTextModel(
        **_base(row), kind=got.kind, text=got.text, chars=len(got.text))


async def _cached_text(
    org_id: str | None, row: Any, namespace: str = "email-att-text-v2",
) -> AttachmentTextModel | None:
    """The answer that an earlier read of this row cached, else ``None``.

    Only after the ownership check, only with an organization, and keyed by
    the id of the row in tenant Redis, under *namespace*
    (:func:`_cache_namespace`). A Redis failure or a bad entry is a miss.
    """
    if not org_id:
        return None
    try:
        with organization_scope(org_id):
            raw = await get_tenant_redis().get(key(namespace, str(row.id)))
        if not raw:
            return None
        data = json.loads(raw)
        if data.get("whole") is not True:
            return None
        if data.get("truncated") and data.get("chars") == _OLD_CACHE_CAP:
            return None  # cut at the old cap: read again, the cap is higher now
        return AttachmentTextModel(**_base(row), **{f: data[f] for f in _CACHED_FIELDS})
    except Exception:
        return None


async def _remember_text(
    org_id: str | None, row: Any, answer: AttachmentTextModel,
    namespace: str = "email-att-text-v2",
) -> None:
    """Cache *answer* under *namespace* for the TTL of the bytes cache. Best
    effort."""
    if not org_id:
        return
    try:
        payload = json.dumps(
            {**{f: getattr(answer, f) for f in _CACHED_FIELDS}, "whole": True})
        with organization_scope(org_id):
            await get_tenant_redis().setex(
                key(namespace, str(row.id)), ATTACHMENT_CACHE_TTL_SECS, payload,
            )
    except Exception:
        pass


#: The seconds that the text route may take for a read with OCR (WS-67 OA-3
#: fix round 2). ``read_email_attachment`` waits 60 s for the route, and the
#: rest is for the database query, the Redis cache and the reply. The OCR
#: child, its slot wait and its reap all end before this deadline.
TEXT_ROUTE_BUDGET_S = 55.0
#: The seconds that the route waits for the owned fetch (the query, the bytes
#: cache and the mail provider) in a read with OCR. The fetch itself goes on
#: after that and fills the bytes cache, so the next read is fast (fix round
#: 3, P2-2). A read with no OCR keeps its old, unbounded fetch, so the flag
#: off changes nothing. 30 s and the 22 s of the text parse still end before
#: the deadline of :data:`TEXT_ROUTE_BUDGET_S`.
FETCH_TIMEOUT_S = 30.0

#: The fetches that may run on after their route answered 504 (fix round 4).
#: Each one can hold a whole file in memory, and no connection during the
#: download (EM-T4a-4). Above this count, the route cancels its fetch at its
#: timeout, as in round 2. The fetch takes NO background mark (fix round 5): the
#: H-390 gate has 4 slots for sync, rules, classify and embed, and a member's
#: read that waited there answered 504 before the provider was asked.
MAX_BACKGROUND_FETCHES = 2
#: The 504 of a fetch that did not end in time, for each path that answers it.
_SLOW_FETCH = "The mail provider did not give the file in time. Try again in a minute."
#: The 502 of a fetch that failed.
_FAILED_FETCH = "The mail provider did not give the file. Try again in a minute."
#: The longest one fetch may run in total, also after its route answered.
#: httpx bounds each read of the provider, not the whole download.
BACKGROUND_FETCH_LIMIT_S = 120.0


@dataclass
class _FetchJob:
    """One running fetch of a read with OCR, and the hold of its member.

    ``detached`` is set when the route ends while the fetch still runs. The
    done callback then releases the hold, so the member's next read answers
    busy until the fetch ends (fix round 4).
    """

    task: asyncio.Task[Any]
    hold: Any
    detached: bool = False


#: The running fetch of each (organization, member, attachment id). A retry
#: of the same read joins it and starts no second fetch. The key holds the
#: member, because each member proves ownership with the query of their own
#: fetch, and a join must never hand bytes to another member.
_RUNNING_FETCHES: dict[tuple[str, str, str], _FetchJob] = {}
#: The fetches that run on after their route answered, at most
#: :data:`MAX_BACKGROUND_FETCHES`. Each task stays here until it ends, so
#: nothing collects it half done.
_BACKGROUND_FETCHES: set[asyncio.Task[Any]] = set()


def _start_fetch(key: tuple[str, str, str], fetch: Awaitable[Any], hold: Any) -> _FetchJob:
    """Start *fetch* as the one running fetch of *key*."""
    task = asyncio.ensure_future(fetch)
    job = _FetchJob(task=task, hold=hold)
    _RUNNING_FETCHES[key] = job

    def _done(done: asyncio.Task[Any]) -> None:
        if _RUNNING_FETCHES.get(key) is job:
            del _RUNNING_FETCHES[key]
        _BACKGROUND_FETCHES.discard(done)
        if job.detached:
            job.hold.release()
        if not done.cancelled() and done.exception() is not None:
            _log.info("attachment_text.fetch_ended_badly",
                      error=type(done.exception()).__name__)

    task.add_done_callback(_done)
    return job


def _keep_or_cancel(job: _FetchJob) -> None:
    """At the route's fetch timeout: keep the fetch running under the cap,
    so that it fills the bytes cache, or cancel it above the cap."""
    if job.task.done():
        return  # the fetch itself ran out of time (BACKGROUND_FETCH_LIMIT_S)
    if len(_BACKGROUND_FETCHES) < MAX_BACKGROUND_FETCHES:
        _BACKGROUND_FETCHES.add(job.task)
        return
    job.task.cancel()
    _log.info("attachment_text.fetch_cancelled", reason="background_cap")


def _route_reads_with_ocr() -> bool:
    """The route's own answer for ``ocr``: always ``True``.

    A dependency with no parameter adds no query parameter. So no request
    can turn OCR off or on, and only a caller in the gateway that calls
    :func:`attachment_text` itself can pass ``ocr=False``.
    """
    return True


# ── A large file (task 6227) ─────────────────────────────────────────────────


def large_read_on(org: object) -> bool:
    """True when ``EMAIL_LARGE_ATTACHMENT_READ_ORGS`` names *org*. THE reader.

    A comma list of organization ids, or ``*`` for each one. Empty means off,
    the default, and the text route reads as before: 413 above
    :data:`MAX_TEXT_INPUT_BYTES`. The route passes the organization of the
    session, never a request field (R5). It reads the settings at each call,
    so a flag reload applies a change with no restart. It fails closed.
    """
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_large_attachment_read_orgs", "") or ""),
            star=True)
        if "*" in orgs:
            return True
        return bool(org) and str(org).strip().lower() in orgs
    except Exception:
        return False


#: The large reads that run at one time in the gateway. Each one has a file of
#: up to 100 MB on disk and a child of up to 1 GB.
LARGE_READ_SLOTS = 1
#: The seconds of a large read, from the start of the route (review round 1).
#: ``read_email_attachment`` waits 60 s for the route. The hold wait, the slot
#: wait, the download and the parse all come out of this budget. The parse
#: answers at most ``_LARGE_PARSE_MARGIN_S`` after its own deadline, so the
#: route answers by 52 s, and 8 s are left for the query and the reply.
LARGE_ROUTE_BUDGET_S = 50.0
#: The least seconds that a parse of a large file needs. With less of the
#: budget left, the route answers "try again in a minute" and starts nothing.
LARGE_MIN_PARSE_S = 10.0
#: The most seconds that a large read waits for a slot, before it answers busy.
LARGE_READ_WAIT_S = 3.0
#: The most seconds that the download of a large file may take.
LARGE_FETCH_TIMEOUT_S = 25.0
#: ``attachment_tools._WAIT_MARGIN``: the await of a parse ends this much after
#: the deadline of its child.
_LARGE_PARSE_MARGIN_S = 2.0
#: A thread semaphore and not one of asyncio: the parse worker thread gives
#: the slot back when its child ends.
_LARGE_READS = threading.BoundedSemaphore(LARGE_READ_SLOTS)
_LARGE_POLL_S = 0.1


@dataclass(frozen=True)
class _LargeRow:
    """The answer of ``stop`` for a row that the large path reads."""

    row: Any


def _is_large(row: Any) -> bool:
    """True when the large path reads *row*. 413 above :data:`MAX_LARGE_TEXT_INPUT_BYTES`.

    The stored size decides. A file of an IMAP mailbox keeps the cap of
    before, because its read has a path of its own (task 6029).
    """
    size = row.size_bytes or 0
    if size <= MAX_TEXT_INPUT_BYTES or str(row.provider or "").lower() == "imap":
        return False
    if size > MAX_LARGE_TEXT_INPUT_BYTES:
        raise HTTPException(status_code=413, detail=_too_large(MAX_LARGE_TEXT_INPUT_BYTES))
    return True


def _left(deadline: float) -> float:
    """The seconds to *deadline*, a time of the running loop."""
    return deadline - asyncio.get_running_loop().time()


async def _large_slot(wait: float = LARGE_READ_WAIT_S) -> bool:
    """Take a slot of :data:`_LARGE_READS`, waiting *wait* seconds at most."""
    loop = asyncio.get_running_loop()
    end = loop.time() + wait
    while not _LARGE_READS.acquire(blocking=False):
        if loop.time() >= end:
            return False
        await asyncio.sleep(_LARGE_POLL_S)
    return True


async def _save_large(
    row: Any, user: UserContext, out: Any, aid: str, seconds: float,
) -> int:
    """Write the bytes of *row* to *out*, a chunk at a time, and return their count.

    The download may take *seconds*, and then the route answers 504. No
    session is open during the sign-in and the download (EM-T4a-4).

    No Redis cache: a large file never goes into the bytes cache. The session
    opens outside the fault mapping, as in the route (review round 1).
    """

    deadline = asyncio.get_running_loop().time() + seconds
    account_id = str(row.account_id)

    async def _save() -> int:
        try:
            async with signed_in_provider(
                provider, store, account_id, refused=SIGN_IN_REFUSED,
            ):
                return await provider.save_attachment(
                    row.provider_message_id, row.provider_attachment_id, out,
                    max_bytes=MAX_LARGE_TEXT_INPUT_BYTES)
        except ProviderFileRefused as exc:
            detail = _too_large(MAX_LARGE_TEXT_INPUT_BYTES) if exc.status == 413 else exc.reason
            raise HTTPException(status_code=exc.status, detail=detail) from None

    async with _tenant_session() as db:
        provider, store, _owner = await _fetch_for_text(
            _provider_for_account(db, account_id, user.email or "anonymous"), aid, seconds)
    return await _fetch_for_text(_save(), aid, _left(deadline))


def _remove(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:  # a child on Windows still holds it open
        _log.warning("attachment_text.large_file_kept", error=type(exc).__name__)


def _room(deadline: float) -> float:
    """The seconds of the budget that a step before the parse may take."""
    return _left(deadline) - LARGE_MIN_PARSE_S


async def _read_large(
    row: Any, user: UserContext, hold: _ReadHold, offset: int, namespace: str,
    aid: str, deadline: float, content: bytes | None = None,
) -> AttachmentTextModel:
    """The text of a file of more than 15 MB (task 6227).

    The file goes to a temp file, and the child reads it from there in
    chunks. At most :data:`LARGE_READ_SLOTS` large reads run at once, and a
    read that gets no slot in :data:`LARGE_READ_WAIT_S` answers busy. There is
    no bytes cache and no OCR. The text goes into the text cache, so a read at
    an ``offset`` parses nothing. The temp file goes when the read ends.
    *content* is a file that the plain fetch already got, because its stored
    size was wrong.

    *deadline* is the end of :data:`LARGE_ROUTE_BUDGET_S`, a time of the loop.
    The slot wait, the download and the parse each get what is left of it.
    Each step keeps :data:`LARGE_MIN_PARSE_S` for the parse. When less is
    left, the read answers "try again in a minute", and frees its slot and
    its temp file.
    """
    base = _base(row)
    slow = AttachmentTextModel(**base, kind="busy", reason=_LARGE_SLOW_REASON)
    if _room(deadline) <= 0:
        return slow
    if not await _large_slot(min(LARGE_READ_WAIT_S, _room(deadline))):
        return AttachmentTextModel(**base, kind="busy", reason=_LARGE_BUSY_REASON)
    try:
        fd, name = tempfile.mkstemp(prefix="metorite-att-")
    except OSError:
        _LARGE_READS.release()
        raise
    path = Path(name)
    lock = threading.Lock()
    done: list[bool] = []

    def _end() -> None:
        """Once: the slot, the hold and the temp file. Safe from any thread."""
        with lock:
            if done:
                return
            done.append(True)
        _LARGE_READS.release()
        hold.release()
        _remove(path)

    handed = False
    try:
        with os.fdopen(fd, "wb") as out:
            if content is None:
                if _room(deadline) <= 0:
                    return slow
                fetch_s = min(LARGE_FETCH_TIMEOUT_S, _room(deadline))
                size = await _save_large(row, user, out, aid, fetch_s)
            else:
                await asyncio.to_thread(out.write, content)
                size = len(content)
        if not size:
            return AttachmentTextModel(**base, kind="unsupported", reason=_EMPTY_REASON)
        parse_s = min(LARGE_DEADLINE_SECONDS, _left(deadline) - _LARGE_PARSE_MARGIN_S)
        if parse_s < LARGE_MIN_PARSE_S:
            return slow
        suffix = _text_suffix(row.filename, row.mime_type)
        hold.hand_off()
        handed = True
        parsed = await parse_large_bounded(
            path, size, suffix, on_worker_done=_end, seconds=parse_s)
        if isinstance(parsed, str):
            _log.info("attachment_text.refused", aid=aid, kind=suffix, size=size, large=True)
            kind = "busy" if isinstance(parsed, ReaderBusy) else "unreadable"
            return AttachmentTextModel(**base, kind=kind, reason=str(parsed))
        answer = _parsed_answer(base, parsed, aid, size)
        if answer.kind == "no_text":
            answer = answer.model_copy(update={"reason": _LARGE_NO_TEXT_REASON})
        await _remember_text(user.organization_id, row, answer, namespace)
        return _text_part(answer, offset)
    finally:
        if not handed:
            _end()
        else:
            _remove(path)  # Linux drops an open file when its child ends


def _route_reads_large() -> bool:
    """The route's own answer for ``large_read``: always ``True`` (review round 1).

    A dependency with no parameter adds no query parameter, so no request
    sets it. A caller in the gateway that calls :func:`attachment_text`
    itself, such as the reply drafter (``draft_files.py``), passes nothing,
    and reads with the 15 MB cap of before.
    """
    return True


@router.get("/attachments/{attachment_id}/text", response_model=AttachmentTextModel)
async def attachment_text(  # noqa: C901 - the hold wait (Task 3865) and the large read (task 6227)
    attachment_id: str,
    user: UserContext = Depends(get_current_user),
    offset: int = 0,
    ocr: bool = Depends(_route_reads_with_ocr),
    large_read: bool = Depends(_route_reads_large),
) -> AttachmentTextModel:
    """The text of one attachment of the caller's own mail (WS-17 EM-T11).

    ``offset`` (a query parameter, in characters) picks the part of the text
    to return, ``MAX_TEXT_OUTPUT_CHARS`` at most. The answer's
    ``next_offset`` names the next part. The cache holds the whole text, so
    a read of a later part parses nothing.

    The email assistant's ``read_email_attachment`` calls it. The ownership
    check, the cache and the provider fetch are the download route's
    (:func:`_fetch_owned_attachment`), so an attachment of another member is
    404. A parsed answer is cached for the organization, by the id of the
    row, so a second read parses nothing. A member runs one read at a time.
    The parse runs on the shared bounded pool
    (``acb_skills.attachment_tools.parse_bounded``), after the database
    session has closed. Spec: ``email_app_master_plan.md`` §10.4.12.

    With ``EMAIL_ATTACHMENT_TEXT_ORGS`` on for the organization of the session
    (MIQ-2), a file with a stored text answers from ``email_attachment_texts``,
    after the ownership check and with no provider call (:func:`_stored_text`).

    With ``ATTACHMENT_OCR`` on, the route reads with OCR (WS-67 OA-3). It
    waits :data:`FETCH_TIMEOUT_S` for the fetch and then answers 504, while
    the fetch goes on in its own session and fills the bytes cache (fix
    round 3). At most :data:`MAX_BACKGROUND_FETCHES` go on, in the member
    lane. A retry of the same read joins the running fetch, and the member's
    hold stays taken until the fetch ends (fix round 4). OCR gets a deadline
    of :data:`TEXT_ROUTE_BUDGET_S` from the
    start. A busy OCR slot answers
    ``kind="busy"``. *ocr* ``False`` reads as with the flag off (fix round 2):
    no OCR child, the flag-off cache namespace, the flag-off answers and no
    time bound on the fetch. The reply drafter (``draft_files.py``) passes
    it, because it reads up to six files in a budget of 8 to 20 s.

    With ``EMAIL_LARGE_ATTACHMENT_READ_ORGS`` on for the organization of the
    session (task 6227), a file of more than 15 MB and at most 100 MB reads
    through :func:`_read_large`, within :data:`LARGE_ROUTE_BUDGET_S` (50 s)
    of the start of the route. With it off, the route answers 413 as before.
    Only a request of the route reads a large file. *large_read* is ``True``
    only through :func:`_route_reads_large`. A direct call that passes nothing,
    such as the reply drafter, keeps the 413 above 15 MB.
    """
    from gateway.routes.email.transport.imap_files import read_pending

    aid = _canonical_uuid(attachment_id)
    if aid is None:
        raise HTTPException(status_code=404, detail="Attachment not found")
    ocr = ocr is not False  # a direct call that passes nothing reads as the route
    use_ocr = ocr and attachment_ocr.ocr_enabled()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + TEXT_ROUTE_BUDGET_S if use_ocr else None
    namespace = _cache_namespace(ocr=ocr)
    org_id = user.organization_id
    # `is True`: a direct call gets the Depends object, and reads as off.
    large_on = large_read is True and large_read_on(org_id)
    large_deadline = loop.time() + LARGE_ROUTE_BUDGET_S
    hold = _ReadHold(user)
    #: The fetch that this request started, if any (fix round 4).
    owned: list[_FetchJob] = []
    #: Set when ``_answer_first`` found the hold taken by another read.
    hold_busy: list[bool] = []

    async def _answer_first(db: Any, row: Any) -> AttachmentTextModel | None:
        """An answer with no fetch: a refused type, the stored text, the
        cache, or busy. The ownership query ran, so *row* is the caller's."""
        early = _no_fetch(row, ocr=ocr)
        if early is not None:
            return AttachmentTextModel(**_base(row), kind=early[0], reason=early[1])
        stored = await _stored_text(db, org_id, row, ocr=ocr)
        if stored is not None:
            return stored
        cached = await _cached_text(org_id, row, namespace)
        if cached is not None:
            return cached
        large = large_on and _is_large(row)
        if not hold.take():
            # Task 3865: busy only AFTER the refusal and the cache, so a cached
            # file never waits. The route waits for the hold below, with no
            # session open, and runs the fetch again.
            hold_busy.append(True)
            return AttachmentTextModel(**_base(row), kind="unreadable", reason=_BUSY_REASON)
        return _LargeRow(row) if large else None

    async def _fetch_alone() -> Any:
        """The owned fetch in a tenant session of its own (fix rounds 3 to 5).

        It runs as a task that can outlive the route, so the session must be
        its own: the route closes its session when it answers 504. It stays
        in the member lane (fix round 5), and :data:`MAX_BACKGROUND_FETCHES`
        caps the fetches that run on. It ends after
        :data:`BACKGROUND_FETCH_LIMIT_S` in total. ``TenantUnbound`` and a
        refused connect still reach main.py's handlers, because
        ``_fetch_for_text`` raises each fault of the database as it is.
        """
        async with asyncio.timeout(BACKGROUND_FETCH_LIMIT_S):
            async with _tenant_session() as own:
                got = await _fetch_owned_attachment(
                    own, aid, user, max_bytes=MAX_TEXT_INPUT_BYTES,
                    stop=partial(_answer_first, own),
                )
            return await read_pending(got)

    async def _fetch_once() -> Any:
        if use_ocr:
            # P2-2: the route waits FETCH_TIMEOUT_S, and the fetch may go on
            # and end in the bytes cache. A retry of the same read joins the
            # running fetch (fix round 4).
            key = (str(org_id or ""), (user.email or "").strip().lower(), aid)
            return await _ocr_fetch(key, _fetch_alone, hold, aid, owned)
        # ⚠️ The session opens OUTSIDE the try (review round 1), so
        # `TenantUnbound` and a refused connect reach main.py's handlers.
        async with _tenant_session() as db:
            got = await _fetch_for_text(
                _fetch_owned_attachment(
                    db, aid, user, max_bytes=MAX_TEXT_INPUT_BYTES,
                    stop=partial(_answer_first, db),
                ),
                aid, None,
            )
        return await _fetch_for_text(read_pending(got), aid, None)

    try:
        got = await _fetch_once()
        if hold_busy and got.stopped is not None:
            # Task 3865: another read of this member holds the hold. The
            # session is closed now, so the wait holds no connection. A read
            # that ends meanwhile can fill the cache, and the second pass
            # then answers from it. The OCR deadline started at the top, so
            # the wait shortens it.
            hold_busy.clear()
            owned.clear()
            if await hold.take_waiting():
                got = await _fetch_once()
        if isinstance(got.stopped, _LargeRow):
            return await _read_large(
                got.row, user, hold, offset, namespace, aid, large_deadline)
        if got.stopped:
            return _text_part(got.stopped, offset)
        row = got.row
        base = _base(row)
        if not got.content:
            return AttachmentTextModel(**base, kind="unsupported", reason=_EMPTY_REASON)
        if len(got.content) > MAX_TEXT_INPUT_BYTES:
            # The stored size was wrong. The large read takes the bytes once.
            if not large_on or len(got.content) > MAX_LARGE_TEXT_INPUT_BYTES:
                limit = MAX_LARGE_TEXT_INPUT_BYTES if large_on else MAX_TEXT_INPUT_BYTES
                raise HTTPException(status_code=413, detail=_too_large(limit))
            return await _read_large(
                row, user, hold, offset, namespace, aid, large_deadline, got.content)

        suffix = _text_suffix(row.filename, row.mime_type)
        options: dict[str, Any] = {}
        if use_ocr:
            # An image with no name suffix has an OCR suffix by its type.
            suffix = suffix or attachment_ocr.image_suffix("", row.mime_type or "") or ""
            options["deadline"] = deadline
        elif attachment_ocr.ocr_enabled():
            options["ocr"] = False  # the caller asked for no OCR
        # H-253: the hold ends when the worker gives its parse slot back, and
        # not when this request answers. A parse past its deadline keeps the slot.
        # The worker thread calls it, and the release runs on this loop (task 3888).
        options["on_worker_done"] = hold.release
        hold.hand_off()
        parsed = await parse_bounded(got.content, suffix, **options)
        if isinstance(parsed, str):
            # Not cached: a busy pool and a deadline pass with time.
            _log.info("attachment_text.refused", aid=aid, kind=suffix, size=len(got.content))
            kind = "busy" if isinstance(parsed, ReaderBusy) else "unreadable"
            if suffix in LEGACY_OFFICE and parsed == unsupported_sentence(suffix):
                # A file that does not parse stays one, so this refusal is cached.
                refused = AttachmentTextModel(**base, kind="unsupported", reason=parsed)
                await _remember_text(org_id, row, refused, namespace)
                return refused
            return AttachmentTextModel(**base, kind=kind, reason=str(parsed))
        answer = _parsed_answer(base, parsed, aid, len(got.content))
        await _remember_text(org_id, row, answer, namespace)
        return _text_part(answer, offset)
    finally:
        if owned and not owned[0].task.done():
            # The fetch runs on, and holds the member's hold until it ends.
            owned[0].detached = True
        else:
            hold.release_request()


async def _ocr_fetch(
    key: tuple[str, str, str], fetch_alone: Callable[[], Awaitable[Any]], hold: Any,
    aid: str, owned: list[_FetchJob],
) -> Any:
    """The owned fetch of a read with OCR (fix round 4).

    A retry of the same read joins the fetch that runs already, and starts
    none. Else it starts the fetch, puts its job in *owned*, and waits
    :data:`FETCH_TIMEOUT_S`. At that timeout the fetch runs on under the cap,
    or is cancelled above it. A joined fetch took the hold of the request
    that started it, so this request takes its own hold for its parse, or
    answers busy.

    The request that started a fetch can cancel it at its own timeout, above
    the cap. A request that joined it then gets ``CancelledError``, which is
    not an ``Exception``. It answers the same 504 (fix round 5), unless this
    request itself is being cancelled.
    """
    running = _RUNNING_FETCHES.get(key)
    if running is None:
        job = _start_fetch(key, fetch_alone(), hold)
        owned.append(job)
        return await _fetch_for_text(
            asyncio.shield(job.task), aid, FETCH_TIMEOUT_S,
            on_timeout=lambda: _keep_or_cancel(job),
        )
    try:
        got = await _fetch_for_text(asyncio.shield(running.task), aid, FETCH_TIMEOUT_S)
    except asyncio.CancelledError:
        me = asyncio.current_task()
        if me is not None and me.cancelling():
            raise
        _log.warning("attachment_text.fetch_slow", aid=aid, seconds=FETCH_TIMEOUT_S,
                     joined=True)
        raise HTTPException(status_code=504, detail=_SLOW_FETCH) from None
    if not got.stopped and not await hold.take_waiting():
        busy = AttachmentTextModel(**_base(got.row), kind="unreadable", reason=_BUSY_REASON)
        return _OwnedAttachment(row=got.row, stopped=busy)
    return got


async def _fetch_for_text(
    fetch: Awaitable[Any], aid: str, seconds: float | None,
    on_timeout: Callable[[], None] | None = None,
) -> Any:
    """Await the owned *fetch*, within *seconds* when it is given.

    A fault of the database keeps its own answer (review round 1). A fetch
    past *seconds* is 504 (WS-67 OA-3 fix round 2), and any other fault of
    the provider is 502. *on_timeout* runs before the 504 (fix round 4).
    """
    try:
        if seconds is None:
            return await fetch
        return await asyncio.wait_for(fetch, seconds)
    except HTTPException:
        raise
    except TimeoutError:
        if on_timeout is not None:
            on_timeout()
        _log.warning("attachment_text.fetch_slow", aid=aid, seconds=seconds)
        raise HTTPException(status_code=504, detail=_SLOW_FETCH) from None
    except Exception as exc:
        if _is_database_fault(exc):
            raise
        _log.error("attachment_text.fetch_failed", aid=aid, error=str(exc)[:200])
        raise HTTPException(
            status_code=502, detail=_FAILED_FETCH,
        ) from None


def _parsed_answer(
    base: dict[str, str], parsed: Any, aid: str, size: int,
) -> AttachmentTextModel:
    """The answer to cache for what the reader gave."""
    state = text_state(parsed)
    if state == "unread":
        return AttachmentTextModel(**base, kind="unreadable", reason=_NO_PAGE_REASON)
    if state == "none":
        reason = attachment_ocr.no_words_sentence(parsed) if parsed.ocr else _NO_TEXT_REASON
        return AttachmentTextModel(**base, kind="no_text", reason=reason)
    full = parsed.text
    _log.info("attachment_text.read", aid=aid, kind=parsed.kind,
              size=size, chars=len(full), stopped=parsed.stopped)
    # The text goes in the cache, up to MAX_CACHED_TEXT_CHARS. `truncated`
    # here says that the reader or the cap stopped early, and `_text_part`
    # cuts the reply.
    kept = full[:MAX_CACHED_TEXT_CHARS]
    return AttachmentTextModel(
        **base,
        kind=parsed.kind,
        text=kept,
        truncated=bool(parsed.stopped) or len(full) > len(kept),
        chars=len(kept),
    )


#: The most files, and the most bytes, that one draft or send takes by
#: reference (task 5785). The bytes are the cap of the Attach button, which is
#: ``FILES_MAX_BYTES`` in ``draftAutosave.ts`` (task 7265). Fence:
#: ``test_a_pasted_file_has_the_limit_of_the_attach_button``.
MAX_REFERENCED_FILES = 20
MAX_REFERENCED_BYTES = 18_000_000
REFERENCED_TOO_LARGE = (
    f"The files are too large. Files can be {MAX_REFERENCED_BYTES // 1_000_000} MB "
    "in all, at most."
)


#: The path prefix of a pasted reference to a mail attachment. A reference
#: rides in the ``artifacts`` list of a send or a draft save, so the composer,
#: its chips and its draft bookkeeping need no second list.
EMAIL_ATTACHMENT_PREFIX = "email-attachment:"


def split_email_attachment_refs(artifacts: Any) -> tuple[list[str], list[Any]]:
    """``(ids of mail attachments, the workspace refs that remain)``."""
    ids: list[str] = []
    rest: list[Any] = []
    for ref in artifacts or []:
        path = str(getattr(ref, "path", "") or "")
        if path.startswith(EMAIL_ATTACHMENT_PREFIX):
            ids.append(path[len(EMAIL_ATTACHMENT_PREFIX):].strip())
        else:
            rest.append(ref)
    return ids, rest


async def owned_attachment_files(
    user: UserContext, attachment_ids: list[str] | None, *, held: int = 0,
) -> list[dict[str, Any]]:
    """The files of mail attachments that the member named by id, as the
    ``[{filename, mime_type, content}]`` of a send (task 5785, copy and paste).

    No second reader of attachment bytes: each id goes through
    :func:`_fetch_owned_attachment`, the ONE owned fetch. So the access check is
    the check of the download route: the ownership query with
    :func:`mailbox_predicate` at read level (the member's mailboxes, and the
    grants of a shared one), and the organization of the session. An id that the
    member may not read, or that does not exist, is 404 with one sentence, and
    nothing is sent. The caps of the Attach button apply to the whole set, and
    ``held`` is the bytes of the files that the member picked for this mail.

    ⚠️ Call it with NO session open (EM-T4a-4). Each file gets one short session
    of its own, and that session closes before the provider call.
    """
    from gateway.routes.email.transport.imap_files import read_pending

    ids = list(dict.fromkeys(str(a) for a in (attachment_ids or []) if a))
    if not ids:
        return []
    if len(ids) > MAX_REFERENCED_FILES:
        raise HTTPException(status_code=422, detail="Too many files are named in one mail.")
    out: list[dict[str, Any]] = []
    total = held
    for aid in ids:
        if _canonical_uuid(aid) is None:
            # Not an id at all. Answer like a missing one, not with a 500.
            raise HTTPException(
                status_code=404,
                detail="Attachment not found. Remove the pasted file and copy it again.",
            )
        try:
            async with _tenant_session() as db:
                got = await _fetch_owned_attachment(
                    db, aid, user, max_bytes=MAX_REFERENCED_BYTES)
            got = await read_pending(got)
        except HTTPException as exc:
            if exc.status_code != 413:
                raise
            raise HTTPException(status_code=413, detail=REFERENCED_TOO_LARGE) from None
        if not got.content:
            raise HTTPException(
                status_code=422,
                detail="The mail provider gives no file for a named attachment, so nothing was sent.",
            )
        total += len(got.content)
        if total > MAX_REFERENCED_BYTES:
            raise HTTPException(status_code=413, detail=REFERENCED_TOO_LARGE)
        out.append({
            "filename": str(got.row.filename or "file"),
            "mime_type": str(got.row.mime_type or "application/octet-stream"),
            "content": got.content,
        })
    return out
