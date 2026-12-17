"""Transport · imap_inline_files — old IMAP mail gets its inline files (task 6040).

The import lists an inline file since PR 4347. A mail that was stored before has
no row for one, so the chat does not see its PDF. This module reads each such
mail once more, newest first, and adds the rows.

:func:`fill_old_mail` is a post-sync hook. One loop cycle of a mailbox runs one
share, after the new mail. The share ends after :data:`MAILS` mails,
:data:`SHARE_S` or :data:`SHARE_BYTES`. One share runs in the process at a time.
``scripts/backfill_imap_inline_files.py`` runs the same :func:`scan` by hand.

1. **It calls no model**, changes no mail, and leaves each mail unread.
2. **It asks for the structure first** (``BODYSTRUCTURE``). It reads a mail whole
   only for a named part that is no attachment, because an attachment has its
   row. A structure that says too little costs a whole read.
3. **It proves the mail.** A UID can name another mail. A mail whose own
   Message-ID is not the stored one gets nothing. The write checks the row again.
4. **It keeps its place in Redis**, so a restart goes on. With no Redis it does
   nothing. A lost place repeats work and doubles no row.
5. **One bad mail never repeats for ever.** The place counts a try before each
   read, so a crash counts too. After :data:`TRIES` the share goes past the mail.
   A temporary NO of the server is a fault, and never "the mail moved".
6. **A share ends after** :data:`SHARE_MAX_S`, so it never holds the one slot.
   Its worker thread can live on, for :data:`READ_S` and the parse of one mail.
   It writes nothing, because only the event loop writes. Its socket is shut, so
   it keeps no connection.

7. **It reads at most** :data:`DAY_BYTES` of a mailbox in a day. Gmail stops the
   sync of a mailbox that reads about 2.5 GB over IMAP in a day.

The log line ``email.inline_files_filled`` holds counts only.

Spec: ``email_app_master_plan.md`` §10.4.12. Fence:
``tests/unit/test_email_imap_inline_backfill.py`` (R8).
"""
from __future__ import annotations

import asyncio
import imaplib
import json
import re
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import takewhile
from typing import Any, NamedTuple
from uuid import UUID

from acb_common.db import mark_background, release_background
from acb_common.tenant_redis import get_tenant_redis, key, organization_scope
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.base import Attachment
from gateway.db import current_tenant, tenant_session
from gateway.routes.email.core import (
    _STORED_MESSAGE_ID_EXPR,
    _log,
    _provider_for_account_any,
)
from gateway.routes.email.transport.messages import _insert_attachments
from sqlalchemy import text

#: The bounds of one share: the mails, the seconds and the bytes.
MAILS = 60
SHARE_S = 10.0
SHARE_BYTES = 40 * 1024 * 1024
#: The bytes of one mailbox in one day (UTC), over all its shares.
DAY_BYTES = 500 * 1024 * 1024
#: The longest sign-in, and the longest share with all its waits.
SIGN_IN_S = 30.0
SHARE_MAX_S = 120.0
#: The longest read of one mail. The socket then closes, and it is a fault.
READ_S = 30.0
#: The tries of one mail. After them the share goes past it.
TRIES = 5

#: Mail that the import stored after this time has its rows already.
STORED_BEFORE = datetime(2026, 12, 20, tzinfo=UTC)

#: ``key(NAMESPACE, <mailbox id>, "place")``. ``teardown`` deletes it.
NAMESPACE = "email-inline-files"
_PLACE_TTL_S = 400 * 86_400
_REDIS_S = 2.0

#: One token of a BODYSTRUCTURE: a bracket, a quoted string or an atom.
_TOKEN = re.compile(rb'\s*(?:([()])|"((?:[^"\\]|\\.)*)"|([^\s()"{}]+))', re.DOTALL)
_STRUCTURE = re.compile(rb"\bBODYSTRUCTURE\s+(?=\()", re.IGNORECASE)

#: The answers that say "there is no such folder" (RFC 5530 and RFC 3501).
_NO_FOLDER = re.compile(rb"\[(?:NONEXISTENT|TRYCREATE)\]", re.IGNORECASE)
_SIZE = re.compile(rb"\bRFC822\.SIZE\s+(\d+)", re.IGNORECASE)

#: The mailboxes that are done, in this process. They cost nothing more.
_DONE: set[str] = set()
_busy = False


class Place(NamedTuple):
    """The last mail that is done. The order is the newest mail first."""

    at: datetime
    id: str


#: Before the newest mail.
START = Place(datetime(2100, 1, 1, tzinfo=UTC), str(UUID(int=0)))

_ROWS_SQL = (
    f"SELECT id, provider_message_id, received_at, {_STORED_MESSAGE_ID_EXPR} AS message_id"
    " FROM email_messages"
    " WHERE account_id = CAST(:account AS uuid)"
    " AND received_at > now() - make_interval(days => :days)"
    " AND (synced_at IS NULL OR synced_at < CAST(:stored_before AS timestamptz))"
    " AND (received_at, id) < (CAST(:at AS timestamptz), CAST(:id AS uuid))"
    " AND EXISTS (SELECT 1 FROM email_accounts ea"
    "  WHERE ea.id = email_messages.account_id AND ea.provider = 'imap')"
    " AND NOT EXISTS (SELECT 1 FROM email_attachments a"
    "  WHERE a.message_id = email_messages.id AND a.provider_part_id LIKE 'i%')"
    # A row with no time is out by the test above. NULLS FIRST is the order of
    # the index (account_id, received_at DESC).
    " ORDER BY received_at DESC NULLS FIRST, id DESC LIMIT :mails")

#: The row still holds the mail that was read. A sync can give it another one.
_SAME_MAIL_SQL = (
    "SELECT 1 FROM email_messages WHERE id = CAST(:id AS uuid)"
    f" AND {_STORED_MESSAGE_ID_EXPR} = CAST(:message_id AS text) FOR UPDATE")

_FLAG_SQL = (
    "UPDATE email_messages SET has_attachments = true"
    " WHERE id = CAST(:id AS uuid) AND has_attachments IS DISTINCT FROM true")


class SignInFailed(Exception):
    """The mailbox refused the sign-in, so nothing ran."""


# ── The read of one mail, on a worker thread ────────────────────────────────


class _Read(NamedTuple):
    #: ``files``, or why there are none: ``moved``, ``no_file``, ``other_mail``,
    #: ``too_large``, or ``no_room`` (the bytes of the share are used).
    word: str
    bytes: int = 0
    attachments: list[Attachment] | None = None

    @property
    def inline(self) -> list[Attachment]:
        return [a for a in self.attachments or () if a.inline]


async def _sign_in(provider: Any) -> Any:
    """One connection, in :data:`SIGN_IN_S` and on the small login pool, so a
    server that never answers holds no worker of the process."""
    try:
        return await provider._connect_imap(
            executor=imap_mod.LOGIN_POOL, total_s=SIGN_IN_S)
    except imaplib.IMAP4.abort:  # a dropped connection, and no refusal
        raise
    except (imaplib.IMAP4.error, ValueError):
        raise SignInFailed from None


def _shut(imap: Any) -> None:
    """Shut the socket. A thread that still reads from it ends at once."""
    if getattr(imap, "sock", None) is not None:
        imap_mod._Deadline(None)._kill(imap.sock)


def _structure(answer: bytes) -> list[Any]:
    """The BODYSTRUCTURE of a FETCH answer, as lists of bytes. It raises
    ``ValueError`` for an answer that holds none, or that it cannot read."""
    start = _STRUCTURE.search(answer)
    if start is None:
        raise ValueError("no structure")
    open_lists: list[list[Any]] = [[]]
    at = start.end()
    while len(open_lists) > 1 or not open_lists[0]:
        token = _TOKEN.match(answer, at)
        if token is None:  # a literal, or the end
            raise ValueError("a structure that is cut")
        at = token.end()
        bracket, quoted, atom = token.groups()
        if bracket == b"(":
            open_lists.append([])
        elif bracket:
            done = open_lists.pop()
            open_lists[-1].append(done)
        else:
            open_lists[-1].append(atom if quoted is None else quoted)
    return open_lists[0][0]


def _param(params: Any, name: bytes) -> bool:
    """True when a list of parameters holds *name*, in a form of RFC 2231 too."""
    return isinstance(params, list) and any(
        key.lower().split(b"*")[0] == name for key in params[::2])


def _part_is_file(part: list[Any]) -> bool:
    """True when a part, or one inside it, has a name and is no attachment.

    A part that says nothing of its disposition can be a file, so it gives True.
    Only the word as the import reads it (``imap._is_file_part``) is an
    attachment."""
    if isinstance(part[0], list):
        # The parts come first, and the subtype ends them.
        return any(_part_is_file(p) for p in takewhile(
            lambda p: isinstance(p, list), part))
    kind = (part[0].lower(), part[1].lower())
    # The place of the disposition (RFC 3501, "body-fld-dsp").
    place = 11 if kind == (b"message", b"rfc822") else 9 if kind[0] == b"text" else 8
    if place == 11 and _part_is_file(part[8]):
        return True
    if len(part) <= place:
        return True
    disposition = part[place]
    named = _param(part[2], b"name")
    if isinstance(disposition, list):
        if disposition[0] == b"attachment":
            return False
        return named or _param(disposition[1], b"filename")
    return named


def _may_hold_a_file(imap: Any, uid: str) -> bool:
    """False only when the structure proves that the mail holds no inline file.
    A server that does not know BODYSTRUCTURE answers BAD. That mail, and a mail
    with a structure that says too little, is read whole."""
    try:
        status, data = imap.uid("FETCH", uid, "(UID BODYSTRUCTURE)")
    except imaplib.IMAP4.abort:
        raise
    except imaplib.IMAP4.error:
        return True
    if status != "OK":
        raise RuntimeError(f"IMAP UID FETCH answered {status}")
    try:
        return _part_is_file(_structure(imap_mod._answer_bytes(data)))
    except Exception:  # any shape that is not the one of the RFC
        return True


def _read_mail(imap: Any, pid: str, message_id: str | None, room: int | None) -> _Read:
    mailbox, uid = imap_mod.split_imap_message_id(pid)
    wanted = imap_mod._message_id_key(message_id)
    if not re.fullmatch(r"[0-9]+", uid):
        return _Read("moved")
    if not wanted:
        return _Read("other_mail")
    deadline = imap_mod._Deadline(READ_S)
    if getattr(imap, "sock", None) is not None:
        deadline.arm(imap.sock)
    try:
        status, data = imap.select(imap_mod._imap_quote(mailbox), readonly=True)
        if status != "OK":
            if _NO_FOLDER.search(imap_mod._answer_bytes(data)):
                return _Read("moved")
            raise RuntimeError(f"IMAP SELECT answered {status}")
        status, data = imap.uid("FETCH", uid, "(UID RFC822.SIZE)")
        if status != "OK":
            raise RuntimeError(f"IMAP UID FETCH answered {status}")
        found = _SIZE.search(imap_mod._answer_bytes(data))
        if found is None:
            return _Read("moved")
        size = int(found.group(1))
        if not _may_hold_a_file(imap, uid):
            return _Read("no_file")
        if size > imap_mod.FILE_MAIL_MAX_BYTES:
            return _Read("too_large")
        if room is not None and size > room:
            return _Read("no_room")
        raw = imap_mod._mail_at(imap, mailbox, uid)
    finally:
        deadline.cancel()
    if raw is None:  # gone, or a refusal, since the size. The next try tells.
        raise RuntimeError("IMAP gave no mail")
    mail = imap_mod._parse_imap_raw_message(
        raw.decode("utf-8", errors="replace"), uid, [], "")
    if mail is None or imap_mod._message_id_key(mail.internet_message_id) != wanted:
        return _Read("other_mail", len(raw))
    return _Read("files", len(raw), mail.attachments)


async def _write(org: str, row: Any, attachments: list[Attachment]) -> bool:
    """Add the rows of one mail. False when the row holds another mail now."""
    async with tenant_session(org) as db:
        ids = {"id": str(row.id)}
        if (await db.execute(text(_SAME_MAIL_SQL),
                             {**ids, "message_id": row.message_id})).first() is None:
            return False
        # Each file of the mail, so that an attachment finds its own old row
        # first. An old row has no part id, and an inline file of the same
        # name and size would take it.
        await _insert_attachments(db, ids["id"], attachments)
        await db.execute(text(_FLAG_SQL), ids)
    return True


# ── The scan ────────────────────────────────────────────────────────────────


@dataclass
class Scan:
    """What one scan did. ``counts`` holds numbers only."""

    place: Place
    counts: Counter[str] = field(default_factory=Counter)
    #: No mail is left after ``place``.
    done: bool = False
    #: The faults in a row stopped the scan.
    stopped: bool = False
    #: The dates of the newest mail with a fault, and of the first fault of the
    #: faults in a row at the end.
    first_fault: datetime | None = None
    last_faults: datetime | None = None


async def scan(
    org: str, account: str, after: Place, *, mails: int, apply: bool, max_faults: int,
    days: int = 36_500, seconds: float | None = None, max_bytes: int | None = None,
    pause_s: float = 0.0, skip_first: bool = False,
    note: Callable[[Place, int], Awaitable[None]] | None = None,
) -> Scan:
    """Read the mails of one mailbox after the place *after*, newest first, and
    add the rows of their inline files.

    ``note`` gets the place and the bytes so far, before each read. ``skip_first`` goes past the first
    mail, because its tries are used. The scan stops after ``max_faults`` faults
    in a row. No database session is open across a read."""
    got = Scan(after)
    end = None if seconds is None else time.monotonic() + seconds
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_ROWS_SQL), {
            "account": account, "days": days, "stored_before": STORED_BEFORE,
            "at": after.at, "id": after.id, "mails": mails})).fetchall()
        if not rows:
            got.done = True
            return got
        provider, _store, _owner = await _provider_for_account_any(db, account)
    faults, imap = 0, None
    try:
        imap = await _sign_in(provider)
        for i, row in enumerate(rows):
            if i == 0 and skip_first:
                got.counts["given_up"] += 1
                got.place = Place(row.received_at, str(row.id))
                continue
            if i and end is not None and time.monotonic() > end:
                return got
            if note is not None:
                await note(got.place, got.counts["bytes"])
            used = got.counts["bytes"]
            try:
                imap = imap or await _sign_in(provider)
                read = await asyncio.to_thread(
                    _read_mail, imap, row.provider_message_id, row.message_id,
                    max_bytes - used if max_bytes is not None and used else None)
                if read.word == "no_room":
                    return got
                inline = read.inline
                if inline and apply and not await _write(org, row, read.attachments or []):
                    read, inline = _Read("other_mail", read.bytes), []
            except Exception as exc:
                _shut(imap)
                faults, imap = faults + 1, None
                got.counts["faults"] += 1
                got.first_fault = got.first_fault or row.received_at
                got.last_faults = got.last_faults or row.received_at
                _log.warning("email.inline_files_fault", account_id=account,
                             error=type(exc).__name__)
                if faults >= max_faults:
                    got.stopped = True
                    return got
                continue
            faults, got.last_faults = 0, None
            got.place = Place(row.received_at, str(row.id))
            got.counts["read"] += 1
            got.counts["bytes"] += read.bytes
            if inline:
                got.counts["with_files"] += 1
                got.counts["files"] += len(inline)
            elif read.word != "files":
                got.counts[read.word] += 1
            await asyncio.sleep(pause_s)
        got.done = not faults and len(rows) < mails
        return got
    except asyncio.CancelledError:  # a worker thread can still read
        _shut(imap)
        imap = None
        raise
    finally:
        if imap is not None:
            provider._imap = imap
            await provider.close_open_connection()


# ── The share of one sync cycle ─────────────────────────────────────────────


async def _redis(org: str, mailbox: str, value: dict[str, Any] | None = None) -> Any:
    """Read the place of a mailbox, or write *value* as its place. A Redis
    fault raises, and the share ends."""
    with organization_scope(org):
        k = key(NAMESPACE, mailbox, "place")
        async with asyncio.timeout(_REDIS_S):
            if value is not None:
                return await get_tenant_redis().setex(k, _PLACE_TTL_S, json.dumps(value))
            raw = await get_tenant_redis().get(k)
    return json.loads(raw) if raw else {}


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


async def fill_old_mail(account_id: str) -> None:
    """The post-sync hook: one share of one mailbox."""
    global _busy
    org, mailbox = current_tenant(), str(UUID(str(account_id)))
    # Nothing awaits between the test and the set, so one share runs at once.
    # A whole mail is up to 35 MB, so the mailboxes take turns.
    if not org or mailbox in _DONE or _busy:
        return
    _busy = True
    bg = mark_background()
    try:
        async with asyncio.timeout(SHARE_MAX_S):
            await _share(str(org), mailbox)
    finally:
        release_background(bg)
        _busy = False


async def _share(org: str, mailbox: str) -> None:
    state = await _redis(org, mailbox)
    if state.get("done"):
        _DONE.add(mailbox)
        return
    start = Place(datetime.fromisoformat(state["at"]), state["id"]) if state else START
    tries, day = int(state.get("tries", 0)), _today()
    used = int(state.get("bytes", 0)) if state.get("day") == day else 0
    if tries:  # the last read failed. Its size is not known, so it counts as full.
        used += imap_mod.FILE_MAIL_MAX_BYTES
    left = DAY_BYTES - used
    if left < imap_mod.FILE_MAIL_MAX_BYTES:
        return  # the day has no room for the largest mail. Tomorrow goes on.

    def _at(place: Place, tries: int, read: int) -> dict[str, Any]:
        return {"at": place.at.isoformat(), "id": place.id, "tries": tries,
                "day": day, "bytes": used + read}

    async def _note(place: Place, read: int) -> None:
        # The tries of a place belong to the mail after it.
        await _redis(org, mailbox, _at(place, tries + 1 if place == start else 1, read))

    got = await scan(
        org, mailbox, start, mails=MAILS, apply=True, max_faults=1, seconds=SHARE_S,
        max_bytes=min(SHARE_BYTES, left), skip_first=tries >= TRIES, note=_note)
    if got.done:
        await _redis(org, mailbox, {"done": True})
        _DONE.add(mailbox)
    elif not got.stopped:  # a fault keeps the place, with its count of tries
        await _redis(org, mailbox, _at(got.place, 0, got.counts["bytes"]))
    if got.counts:
        _log.info("email.inline_files_filled", account_id=mailbox, done=got.done,
                  # True: this mailbox waits for the next day.
                  day_limit=left - got.counts["bytes"] < imap_mod.FILE_MAIL_MAX_BYTES,
                  **got.counts)
