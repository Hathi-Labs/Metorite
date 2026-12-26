"""The import of an export file (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §5 and §7.2.

* ``POST /team-chats`` makes a group from a file.
* ``POST /team-chats/{id}/import`` adds a later file to a group.

The work runs in the request, in this order: the flag and the right, the
capped read of the body, a check of the title and of the readers, the parse in
a thread, then ONE transaction. A failure in the transaction leaves no group
and no row.

**One import for each org at a time.** A second one gets 409 ``busy``. Two
checks hold it. :data:`_RUNNING` refuses it before it reads the file, because
the gateway is one process. ``chat_admin.take_turn`` refuses it in the
transaction, and that one is the truth. The same turn guards the title, so
two requests at the same time cannot make one title twice.

**The memory.** One import holds about 380 MB at its peak, and the box has
7.9 GB for everything. So :data:`MAX_IMPORTS` run in the process, over all the
orgs, and the next one gets 503 before it reads its file. The file goes after
the parse, and each message goes when the store has it.

**The time.** An import stops after :data:`IMPORT_S` seconds with a 503, and
its transaction rolls back. The browser route waits 180 seconds, so nothing
runs on after it gave up. The parse is in a thread, which nothing can stop. It
takes some seconds.

No connection is open while the body comes in and while the parse runs.

**After the commit**, an import that added a message puts one job on the
queue, which finds what happened in the group (``team_chat_insights_job``).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.db import mark_background, release_background
from fastapi import Depends, HTTPException, Request
from gateway import team_chat_insights_job
from gateway.db import tenant_session
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats.core import (
    MANAGE,
    answered,
    busy,
    chat_row,
    refuse,
    router,
    server_busy,
    title_free,
    write_session,
)
from gateway.routes.team_chats.upload import UploadForm, read_form
from gateway.team_channels import chat_admin, files, store
from gateway.team_channels.chat_read import readable_channels
from gateway.team_channels.flags import team_chats_files_allowed
from gateway.team_channels.ingest import (
    IngestCounts,
    SourceMessage,
    from_export,
    ingest_messages,
    media_of,
    record_import,
)
from gateway.team_channels.store import TeamChannelError
from gateway.team_channels.whatsapp_export import ExportError, ParsedMessage, parse_export

_log = get_logger("gateway.routes.team_chats.imports")

#: The orgs with an import that runs now, in this process.
_RUNNING: set[str] = set()
#: The most imports that run at once in this process, over all the orgs.
MAX_IMPORTS = 2
#: The longest import, in seconds. ``UPLOAD_MS`` of the browser route is longer.
IMPORT_S = 170

#: The value of the form field ``keep_days`` for "until I remove the group".
NO_END = "none"
#: ``team_channel_imports.tz`` holds 64 characters.
_MAX_TZ = 64


@asynccontextmanager
async def _one_import(user: UserContext) -> AsyncIterator[None]:
    """The place of one import, for :data:`IMPORT_S` seconds at most."""
    org = str(user.organization_id)
    if org in _RUNNING:
        raise busy()
    if len(_RUNNING) >= MAX_IMPORTS:
        raise server_busy()
    _RUNNING.add(org)
    late = False
    try:
        async with asyncio.timeout(IMPORT_S) as limit:
            yield
    except TimeoutError:
        late = limit.expired()
        if not late:  # another wait ran out
            raise
    finally:
        _RUNNING.discard(org)
    if late:
        # It does not say that nothing was saved: the stop can come in the commit.
        raise refuse(503, "import_timeout", "The import took too long, and it was stopped. "
                                            "Look at the list before you try again.")


def _keep_days(raw: str | None) -> int | None:
    """The period of the form. No field gives the default, and :data:`NO_END`
    gives no end. Raises ``bad_keep_days``."""
    if raw is None:
        return store.DEFAULT_KEEP_DAYS
    if raw.lower() == NO_END:
        return None
    for days in store.KEEP_DAYS:
        if raw == str(days):
            return days
    raise TeamChannelError("bad_keep_days", "not one of the periods")


@dataclass
class _File:
    """What the parse found. The ``repr`` hides the messages."""

    messages: deque[ParsedMessage] = field(repr=False)
    pasted_lines: int
    dropped_lines: int
    #: The key and the name of each file that the export names (FILES-6a).
    media: list[tuple[str, str]] = field(default_factory=list, repr=False)

    def drain(self) -> Iterator[SourceMessage]:
        """Each message once, oldest first. It goes from here as it goes out,
        so a big file is not in memory twice."""
        while self.messages:
            message = from_export(self.messages.popleft())
            media = media_of(message)
            if media is not None:
                self.media.append(media)
            yield message


async def _parse(form: UploadForm, tz: str | None) -> _File:
    """The messages of the file, or a typed refusal.

    A file with no line of a chat is not an export, whatever its date order.
    A file that does not say its date order gives 409, and the page asks a
    person.
    """
    if not tz or len(tz) > _MAX_TZ:
        raise ExportError(ExportError.E_BAD_TIMEZONE)
    parsed = await asyncio.to_thread(
        parse_export, form.file, tz=tz, date_order=form.one("date_order"))
    if parsed.platform == "unknown" or not (parsed.messages or parsed.needs_date_order):
        raise refuse(422, "no_messages",
                     "This file holds no WhatsApp messages. Export the chat and try again.")
    if parsed.needs_date_order:
        raise refuse(409, "date_order_unknown",
                     "The file does not say if 4/5 is the 4th of May or the 5th of April.")
    return _File(deque(parsed.messages), parsed.pasted_lines, parsed.dropped_lines)


async def _store(
    db: Any, chat_id: str, file: _File, *, tz: str, by: str,
) -> IngestCounts:
    """The messages of the file and the record of the import."""
    import_id = uuid.uuid4()
    counts = await ingest_messages(
        db, chat_id, "export", file.drain(), import_id=import_id)
    await record_import(db, chat_id, import_id=import_id, imported_by=by, tz=tz, counts=counts)
    return counts


async def _wanted(db: Any, user: UserContext, chat_id: str, file: _File) -> dict[str, Any]:
    """The files that this export can bring now: ``files`` and ``files_more``
    (§7.15.9 item 3). Empty off the flag, and for a caller who does not read the
    group, because the list says which messages it holds."""
    if not team_chats_files_allowed(user.organization_id):
        return {}
    chat = str(uuid.UUID(chat_id))
    for channel in await readable_channels(db, user.email or ""):
        if channel.id == chat:
            found, more = await files.wanted_of_export(db, channel, file.media)
            return {"files": [{"message_id": mid, "name": name} for mid, name in found],
                    "files_more": more}
    return {}


def _counts(counts: IngestCounts, file: _File) -> dict[str, Any]:
    return {
        "read": counts.read, "added": counts.added, "skipped": counts.skipped,
        "too_old": counts.too_old, "first_at": counts.first_sent_at,
        "last_at": counts.last_sent_at, "pasted_lines": file.pasted_lines,
        "dropped_lines": file.dropped_lines,
    }


async def _look(user: UserContext, chat_id: str, counts: IngestCounts) -> None:
    """Queue the job that finds what happened (§6.2). The import is committed."""
    if counts.added:
        await team_chat_insights_job.after_import(
            str(user.organization_id), str(uuid.UUID(chat_id)))


async def _add(request: Request, user: UserContext) -> dict[str, Any]:
    by = user.email or ""
    form = await read_form(request)
    keep_days = _keep_days(form.one("keep_days"))
    title, readers, tz = form.one("title") or "", form.every("readers"), form.one("tz")
    async with tenant_session() as db:
        # Before the long work, and with no lock. The transaction checks again.
        await title_free(db, title)
        await store.check_readers(db, readers)
    file = await _parse(form, tz)
    del form
    token = mark_background()
    try:
        async with write_session(turn=True) as db:
            await title_free(db, title)
            made = await store.create_channel(
                db, title=title, created_by=by, readers=None, keep_days=keep_days)
            counts = await _store(db, made.id, file, tz=str(tz), by=by)
            # The readers come LAST. A naming locks the row of each member
            # until the commit, and a suspension must not wait for an import.
            await store.set_readers(db, made.id, readers, changed_by=by)
            chat = await chat_row(db, user, made.id)
            wanted = await _wanted(db, user, made.id, file)
    finally:
        release_background(token)
    record_admin_change(
        by, "org.team_chat_added", f"team_chat:{made.id}", keep_days=keep_days,
        readers=[r["email"] for r in chat["readers"]], added=counts.added,
        too_old=counts.too_old)
    await _look(user, made.id, counts)
    return {"chat": chat, "counts": _counts(counts, file), **wanted}


async def _add_file(chat_id: str, request: Request, user: UserContext) -> dict[str, Any]:
    by = user.email or ""
    async with tenant_session() as db:
        last_tz = await chat_admin.last_import_tz(db, chat_id)
    form = await read_form(request)
    # The phone of this person can be in another zone than the last one (§5).
    tz = form.one("tz") or last_tz
    file = await _parse(form, tz)
    del form
    token = mark_background()
    try:
        async with write_session(turn=True) as db:
            counts = await _store(db, chat_id, file, tz=str(tz), by=by)
            wanted = await _wanted(db, user, chat_id, file)
    finally:
        release_background(token)
    record_admin_change(
        by, "org.team_chat_imported", f"team_chat:{uuid.UUID(chat_id)}", added=counts.added,
        skipped=counts.skipped, too_old=counts.too_old)
    await _look(user, chat_id, counts)
    return {"counts": _counts(counts, file), **wanted}


def _chat_uuid(raw: str | None) -> str | None:
    """The id of a group when it is a UUID. A path that is not one is text from
    the request, and it stays out of a log."""
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError):
        return None


async def _logged(
    user: UserContext, kind: str, chat_id: str | None, work: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """Run one import, and write ONE line for it.

    ``team_chats.import_done`` holds the counts and the time. A refusal or a
    failure gives ``team_chats.import_refused`` with the code and the status.
    The lines hold no title, name, file name or text, only codes and numbers.
    """
    started = time.perf_counter()
    org = str(user.organization_id)
    try:
        async with _one_import(user):
            result = await answered(work())
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        code = detail.get("code")
        status = exc.status_code
        line = _log.warning if status >= 500 else _log.info
        line("team_chats.import_refused", code=code if isinstance(code, str) else "unknown",
             status=status, kind=kind, organization_id=org, channel_id=_chat_uuid(chat_id))
        raise
    except Exception:
        _log.warning("team_chats.import_refused", code="import_failed", status=500, kind=kind,
                     organization_id=org, channel_id=_chat_uuid(chat_id))
        raise
    counts = result["counts"]
    made = result.get("chat", {}).get("id")
    _log.info(
        "team_chats.import_done", kind=kind, organization_id=org,
        channel_id=_chat_uuid(made or chat_id), read=counts["read"], added=counts["added"],
        skipped=counts["skipped"], too_old=counts["too_old"],
        duration_ms=int((time.perf_counter() - started) * 1000))
    return result


@router.post("", status_code=201, dependencies=[MANAGE], summary="Add a group from a file")
async def add_team_chat(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _logged(user, "new", None, lambda: _add(request, user))


@router.post("/{chat_id}/import", dependencies=[MANAGE], summary="Add a later file to a group")
async def import_team_chat(
    chat_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _logged(user, "later", chat_id, lambda: _add_file(chat_id, request, user))
