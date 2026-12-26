"""Transport · imap_files — the bytes of a file of an IMAP mailbox (task 6029).

IMAP gives no handle of one file, so a read fetches the WHOLE mail, up to
35 MB, and parses it. The reading pane asks for each picture of a mail at
once. So a read keeps five rules:

1. **One read serves each file of a mail.** The requests for one mail share
   the read that runs (:data:`_READS`), and the read caches every file.
2. **No database session is open across the mail server.** :func:`prepare`
   reads what it needs inside the caller's session. :func:`read_pending` then
   reads the mail, and the caller calls it AFTER its session has closed.
3. **At most :data:`READS_AT_ONCE` reads run in the process, and one for each
   member.** Another read waits :data:`WAIT_S`, and then answers 503.
4. **A refusal is kept for** :data:`REFUSAL_KEEP_S`, so each open of the mail
   does not repeat the search for a mail that moved.
5. **A refusal logs** ``email.imap_file_refused`` with its reason, and no name
   and no address.

⚠️ The state is in memory, and that is enough: the gateway runs as ONE process
(``attachments._READING`` relies on the same fact).

Fence: ``tests/unit/test_email_imap_files.py``.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Any
from weakref import WeakValueDictionary

from acb_common.tenant_redis import get_tenant_redis, key, organization_scope
from email_ingestion.providers.base import ProviderFileRefused, ProviderSignInUnchecked
from email_ingestion.providers.imap import FileWanted
from fastapi import HTTPException
from gateway.routes.email.core import (
    ATTACHMENT_CACHE_TTL_SECS,
    _log,
    _provider_for_account,
    _provider_for_account_any,
    _stored_message_id_before_trash,
)
from sqlalchemy import text

#: The reads of a whole mail that run at once in this process.
READS_AT_ONCE = 2
#: The seconds that a read waits for its turn before it answers 503.
WAIT_S = 20.0
#: The most seconds of one read with its two sign-ins. The commands of the
#: read end before it (``imap.FILE_READ_S``), so no read loses its thread.
READ_LIMIT_S = 150.0
#: The seconds that a refusal is kept, and the most refusals kept.
REFUSAL_KEEP_S = 300.0
REFUSALS_MAX = 2_000
#: The seconds that the cache keeps a file of a background read (WS-MIQ MIQ-3).
#: A pass over a mailbox reads thousands of files, and an hour of them can fill
#: Redis. It is long enough for the other files of the same mail.
BACKGROUND_KEEP_S = 300
#: The largest file that goes in the cache: the cap of the text route.
CACHE_MAX_BYTES = 15 * 1024 * 1024

_BUSY = (
    "I am reading other files of this mailbox now. Try this file again in a "
    "minute."
)
_FAILED = "Your mail server did not answer. Try again in a minute."

#: The files of the mail that one row belongs to. The caller proved that it
#: may read that row, and each file of one mail has the same owner.
_FILES_OF_THE_MAIL_SQL = text(
    "SELECT id, filename, size_bytes, provider_attachment_id"
    " FROM email_attachments WHERE message_id = CAST(:mid AS uuid)")


class MailReadFailed(HTTPException):
    """The read of the WHOLE mail failed, so none of its files came. A refusal
    of one file is a plain ``HTTPException``."""


@dataclass(frozen=True)
class PendingRead:
    """What the read of a mail needs, with no session open."""

    provider: Any
    account_id: str
    provider_message_id: str
    message_id: str | None
    #: The INTERNALDATE of the mail, as the import stored it.
    received_at: Any
    #: The stored files of the mail: ``(row id, what the read checks)``.
    files: list[tuple[str, FileWanted]]
    org_id: Any
    #: Whose turn it is: one read at a time.
    member: str
    #: The seconds that the cache keeps each file of the mail.
    keep_s: int = ATTACHMENT_CACHE_TTL_SECS


@dataclass(frozen=True)
class MailRead:
    """What one read of a mail gave."""

    #: The bytes of each file, or its refusal, by row id.
    files: dict[str, bytes | ProviderFileRefused]
    #: None when nothing proves that the body is the one of the stored mail.
    body_text: str | None = None
    body_html: str | None = None
    #: Set when the WHOLE mail was refused.
    refused: ProviderFileRefused | None = None


#: The reads that run now, by ``(account, mail)``. A request that comes while
#: one runs waits for its answer, and starts none.
_READS: dict[tuple[str, str], asyncio.Task[MailRead]] = {}

#: ``row id`` → ``(expiry on the monotonic clock, refusal)``.
_REFUSED: dict[str, tuple[float, ProviderFileRefused]] = {}

#: The turns, for each event loop: an asyncio primitive binds to its loop.
_GATES: dict[int, asyncio.Semaphore] = {}
_TURNS: WeakValueDictionary[tuple[int, str], asyncio.Lock] = WeakValueDictionary()


def _clock() -> float:
    """The monotonic clock of the kept refusals. Tests replace it."""
    return time.monotonic()


# ── Before the read: inside the caller's session ────────────────────────────


async def prepare(
    db: Any, row: Any, *, org_id: Any, user_email: str | None,
) -> bytes | PendingRead:
    """The cached bytes of the file ``row``, or what the read of it needs.

    The caller proved that it may read ``row``. Only then is the cache safe.
    ``user_email`` None selects the loader of the background jobs.
    """
    row_id = str(row.id)
    cached = await _cached(org_id, row_id)
    if cached:
        return cached
    kept = _REFUSED.get(row_id)
    if kept is not None and kept[0] > _clock():
        raise HTTPException(status_code=kept[1].status, detail=kept[1].reason)
    return await prepare_mail(
        db, row, message_id=str(row.message_id), org_id=org_id, user_email=user_email)


async def prepare_mail(
    db: Any, row: Any, *, message_id: str, org_id: Any, user_email: str | None,
) -> PendingRead:
    """What :func:`read_mail` needs for the stored mail *message_id*. The
    caller proved that it may read it. ``row`` names its mailbox, its provider
    id and its arrival date."""
    account_id, mid = str(row.account_id), message_id
    if user_email is None:
        provider, _store, _owner = await _provider_for_account_any(db, account_id)
    else:
        provider, _store, _owner = await _provider_for_account(db, account_id, user_email)
    files = (await db.execute(_FILES_OF_THE_MAIL_SQL, {"mid": mid})).fetchall()
    return PendingRead(
        provider=provider, account_id=account_id,
        provider_message_id=row.provider_message_id,
        message_id=await _stored_message_id_before_trash(db, mid),
        received_at=row.received_at,
        files=[(str(f.id), FileWanted(f.provider_attachment_id, f.filename, f.size_bytes))
               for f in files],
        org_id=org_id, member=f"{org_id or ''}:{(user_email or account_id).lower()}",
    )


async def _cached(org_id: Any, row_id: str) -> bytes | None:
    """⚠️ The namespace is not ``email-att``: the fetch before task 6029 wrote
    encoded bytes there. A Redis failure is a miss."""
    from gateway.routes.email.transport.attachments import _binary_redis_gate

    if not org_id:
        return None
    with suppress(Exception):
        async with _binary_redis_gate():
            with organization_scope(org_id):
                return await get_tenant_redis(binary=True).get(key("email-att-imap", row_id))
    return None


async def _remember(org_id: Any, row_id: str, content: bytes, keep_s: int) -> None:
    """Cache one file for *keep_s* seconds. Best effort, and never empty bytes."""
    from gateway.routes.email.transport.attachments import _binary_redis_gate

    if not org_id or not content or len(content) > CACHE_MAX_BYTES:
        return
    with suppress(Exception):
        async with _binary_redis_gate():
            with organization_scope(org_id):
                await get_tenant_redis(binary=True).setex(
                    key("email-att-imap", row_id), keep_s, content)


# ── The read: with no session open ──────────────────────────────────────────


async def read_pending(got: Any, *, db: Any = None) -> Any:
    """``got`` with its bytes: the provider read, if one is due.

    Each caller of ``_fetch_owned_attachment`` calls it, after its session has
    closed. A cache hit and a ``stopped`` answer come back as they are. *db* is
    only for a caller that still holds its session (``attachments._signed_in``).
    """
    from gateway.routes.email.transport.attachments import (
        _OwnedAttachment,
        _PendingFile,
        _read_file,
    )

    pending: PendingRead | _PendingFile | None = getattr(got, "pending", None)
    if pending is None:
        return got
    if isinstance(pending, _PendingFile):  # Gmail and Outlook (EM-T4a-4)
        return await _read_file(got, db)
    read = await read_mail(pending)
    answer = read.files.get(str(got.row.id))
    if answer is None:  # a row that came after the read began
        raise HTTPException(status_code=503, detail=_BUSY)
    if isinstance(answer, ProviderFileRefused):
        kind = HTTPException if read.refused is None else MailReadFailed
        raise kind(status_code=answer.status, detail=answer.reason)
    return _OwnedAttachment(row=got.row, content=answer)


async def read_mail(pending: PendingRead) -> MailRead:
    """The mail of *pending*, checked to be the stored one. Requests that run
    at once for one mail share one read."""
    name = (pending.account_id, pending.provider_message_id)
    task = _READS.get(name)
    if task is None or task.get_loop() is not asyncio.get_running_loop():
        task = _READS[name] = asyncio.ensure_future(_read_mail(pending))
        task.add_done_callback(lambda done: _ended(name, done))
    # Shielded: a member who leaves does not stop the read of the others.
    return await asyncio.shield(task)


def _ended(name: tuple[str, str], task: asyncio.Task[Any]) -> None:
    if _READS.get(name) is task:
        del _READS[name]
    if not task.cancelled():
        task.exception()  # each request has it, so the loop need not log it


async def _read_mail(pending: PendingRead) -> MailRead:
    """The body and the files of one mail. It caches the bytes and keeps the
    refusals, so the next open of the mail reads nothing."""
    provider = pending.provider
    whole: ProviderFileRefused | None = None
    body_text, body_html = None, None
    try:
        async with _turn(pending.member), asyncio.timeout(READ_LIMIT_S):
            if not await provider.authenticate():
                raise HTTPException(
                    status_code=401, detail="Email account authentication failed")
            found, body_text, body_html = await provider.get_checked_mail(
                pending.provider_message_id, [want for _id, want in pending.files],
                message_id=pending.message_id, received_at=pending.received_at)
    except ProviderFileRefused as exc:  # the whole mail
        # A new one: the traceback of `exc` keeps the whole parsed mail.
        whole = ProviderFileRefused(exc.code, exc.reason, exc.status)
        found = [whole] * len(pending.files)
    except (HTTPException, ProviderSignInUnchecked):
        raise
    except Exception as exc:
        _log.warning("email.imap_file_failed", account_id=pending.account_id,
                     error=type(exc).__name__)
        raise MailReadFailed(status_code=502, detail=_FAILED) from None
    finally:
        with suppress(Exception):
            await provider.close_open_connection()
    answers = dict(zip((row_id for row_id, _want in pending.files), found, strict=True))
    _log.info("email.imap_files_read", account_id=pending.account_id, files=len(answers),
              bytes=sum(len(a) for a in answers.values() if isinstance(a, bytes)))
    refused = [a for a in answers.values() if isinstance(a, ProviderFileRefused)]
    if whole is not None and not refused:
        refused = [whole]  # a mail with no file
    if refused:
        _log.warning("email.imap_file_refused", account_id=pending.account_id,
                     reason=",".join(sorted({a.code for a in refused})),
                     files=len(answers), refused=len(refused))
    if len(_REFUSED) > REFUSALS_MAX:
        _REFUSED.clear()
    for row_id, answer in answers.items():
        if isinstance(answer, ProviderFileRefused):
            if answer.status == 503:
                continue  # the search did not finish, so the next open tries again
            _REFUSED[row_id] = (_clock() + REFUSAL_KEEP_S, answer)
        else:
            await _remember(pending.org_id, row_id, answer, pending.keep_s)
    return MailRead(answers, body_text, body_html, whole)


@asynccontextmanager
async def _turn(member: str) -> AsyncIterator[None]:
    """One read of the process, and the one read of ``member``, or 503."""
    loop = id(asyncio.get_running_loop())
    gate = _GATES.get(loop)
    if gate is None:
        _GATES.clear()
        gate = _GATES[loop] = asyncio.Semaphore(READS_AT_ONCE)
    turn = _TURNS.get((loop, member))
    if turn is None:
        turn = _TURNS[(loop, member)] = asyncio.Lock()
    try:
        async with asyncio.timeout(WAIT_S):
            await turn.acquire()
            try:
                await gate.acquire()
            except BaseException:
                turn.release()
                raise
    except TimeoutError:
        _log.warning("email.imap_file_refused", reason="busy")
        raise HTTPException(
            status_code=503, detail=_BUSY, headers={"Retry-After": "30"}) from None
    try:
        yield
    finally:
        gate.release()
        turn.release()
