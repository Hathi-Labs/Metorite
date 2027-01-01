"""Microsoft 365 / Outlook provider.

Uses the Microsoft Graph REST API with OAuth 2.0 authentication.
Supports both personal Outlook.com accounts and Microsoft 365 work/school accounts.

API reference: https://learn.microsoft.com/en-us/graph/api/resources/mail-api-overview
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import re
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.message import Message
from typing import Any

import httpx
from acb_common.invite import SIZE_MAX as INVITE_SIZE_MAX
from acb_common.linear_text import decode

from ..mail_policy import MAIL_COMPAT32
from ..sender_auth import first_header
from .app_credentials import MICROSOFT_OAUTH_BASE, OAuthApp, token_fields
from .base import (
    SAVE_CHUNK,
    USER_FOLDERS_NAME,
    Attachment,
    BaseEmailProvider,
    DeltaShadowReport,
    EmailAddress,
    EmailFolder,
    EmailMessage,
    EstimateCallback,
    FolderCheckIncomplete,
    InlineImage,
    InlineRead,
    MailInvite,
    ProviderAttachmentFailed,
    ProviderDidNotAnswer,
    ProviderListRefused,
    ProviderMailTooLarge,
    ProviderRateLimited,
    ProviderSignInUnchecked,
    ProviderTooSlow,
    RefreshingBearer,
    SyncResult,
    canonical_folder,
    find_unsubscribe_link_in_html,
    guard_client,
    inline_document,
    normalize_content_id,
    probe_answer,
    received_key,
    refresh_for_sign_in,
    sign_in_fault,
    write_chunks,
)

GRAPH_API_BASE = "https://graph.microsoft.com/v1.0"
#: The provider name in the text of a sign-in check that got no answer.
_SIGN_IN_NAME = "Microsoft"

logger = logging.getLogger(__name__)

#: Resolved folder ids, shared by the provider objects of one mailbox. A
#: provider object lives for one request, so a bulk apply builds one per
#: message. The key holds the account id that the gateway sets on the
#: provider, so two mailboxes and two tenants never share an entry. A
#: provider with no scope uses no module entry (H-267).
_FOLDER_ID_TTL_SECONDS = 300.0
_FOLDER_ID_MAX_ENTRIES = 1000
_folder_id_shared: OrderedDict[tuple[str, str], tuple[str, float]] = OrderedDict()


def _folder_shared_get(scope: str, key: str) -> str | None:
    hit = _folder_id_shared.get((scope, key))
    if hit is None:
        return None
    if hit[1] <= time.monotonic():
        _folder_id_shared.pop((scope, key), None)
        return None
    _folder_id_shared.move_to_end((scope, key))
    return hit[0]


def _folder_shared_put(scope: str, key: str, folder_id: str) -> None:
    _folder_id_shared[(scope, key)] = (
        folder_id, time.monotonic() + _FOLDER_ID_TTL_SECONDS)
    _folder_id_shared.move_to_end((scope, key))
    while len(_folder_id_shared) > _FOLDER_ID_MAX_ENTRIES:
        _folder_id_shared.popitem(last=False)

# Cap on how long we'll honour a Graph 429 ``Retry-After`` before giving up on
# the retry. Graph throttles bulk labelling; a short, bounded wait lets the apply
# succeed instead of the caller eating the 429 and logging a phantom failure —
# but we never block a whole sync cycle on one throttled message.
_MAX_RETRY_AFTER_SECS = 30.0

#: The longest wait of the one retry of a read (``_graph_read``). A 429 that
#: asks for more gets no retry: the route then answers 429 with the
#: provider's own ``Retry-After``, and the caller tries again later. The
#: retry is OFF unless the caller sets ``read_retry_429``, because some
#: callers hold a database session across the read, and a wait there holds a
#: pool slot (HANDOFF H-352). Fence: tests/unit/test_email_provider_errors.py.
_READ_RETRY_MAX_WAIT_SECS = 5.0

# Canonical keys that mean "system folder" (used to classify by display name on
# personal/consumer accounts, which omit wellKnownName — see below).
_CORE_CANONICAL = frozenset({"inbox", "sent", "drafts", "trash", "junk", "archive"})

# Display names Graph reports for well-known/system folders. We classify against
# these because personal (MSA/consumer) accounts reject ``$select=wellKnownName``
# with HTTP 400, so that property is never requested/returned for them and the
# only reliable signal left is the (English) folder name.
_OUTLOOK_SYSTEM_FOLDER_NAMES = frozenset({
    "inbox", "drafts", "sent items", "deleted items", "junk email",
    "junk e-mail", "archive", "outbox", "conversation history", "clutter",
    "notes", "rss feeds", "rss subscriptions", "sync issues",
    "scheduled", "snoozed",
})

# Diagnostic folders Outlook desktop clients auto-create to log synchronization
# problems (the "Sync Issues" tree). They aren't real mailboxes — hide them and
# their whole subtree from the folder list so they don't clutter the sidebar.
_OUTLOOK_HIDDEN_FOLDER_NAMES = frozenset({
    "sync issues", "conflicts", "local failures", "server failures",
})


#: The system folders of a full sweep, in the order of the sweep. The user
#: folders follow them. The import reads the same set (EM-T6b item 2).
SWEEP_SYSTEM_FOLDERS = ("inbox", "sent", "drafts", "archive", "junk", "trash")

#: The ``$select`` of a message read. The sweep and the delta send the same
#: one, so the ids of the two reads compare (EM-T4d item 4).
_MESSAGE_SELECT = ("id,internetMessageId,subject,from,toRecipients,"
                   "ccRecipients,bccRecipients,receivedDateTime,isRead,"
                   "hasAttachments,flag,bodyPreview,categories,"
                   "parentFolderId,conversationId,importance,"
                   "internetMessageHeaders,isDraft,lastModifiedDateTime,"
                   "createdDateTime")

#: The Graph path of each folder key that is not a folder id.
_WELL_KNOWN_PATHS: dict[str, str] = {
    "inbox": "inbox",
    "sent": "sentitems",
    "sentitems": "sentitems",
    "drafts": "drafts",
    "trash": "deleteditems",
    "deleteditems": "deleteditems",
    "archive": "archive",
    "junk": "junkemail",
    "junkemail": "junkemail",
}


#: The Graph types of a mail that holds a meeting invite or a cancel (CE-16c).
#: ``eventMessageResponse`` is the answer of a guest, so it is not here. Graph
#: sends the type of a derived message with every ``$select``.
_INVITE_TYPES = frozenset({
    "#microsoft.graph.eventMessage", "#microsoft.graph.eventMessageRequest",
})
#: The most bytes of one raw mail that the invite read takes. A meeting mail
#: with a large file is over it, and it makes no invite.
INVITE_MIME_MAX = 2 * 1024 * 1024
#: The most MIME parts that the invite read looks at.
_INVITE_PARTS_MAX = 100
#: The page size of the one-time list of meeting mail (CE-16h2).
INVITE_LIST_TOP = 500
#: The most pages of that list: 20 000 mails of the window, newest first.
INVITE_LIST_MAX_PAGES = 40
#: The answers of Graph to the list that do not change on a second try.
_LIST_REFUSED = frozenset({400, 403, 404})


def _mail_invite(raw: bytes) -> MailInvite | None:
    """The calendar part and the first ``Authentication-Results`` header of the
    raw mail *raw* (CE-16i item 1). It runs in a worker thread, because a
    stranger's mail of 2 MiB takes about 0.5 s to parse (item 2)."""
    data = _calendar_text(raw)
    if data is None:
        return None
    try:
        mail = message_from_bytes(raw, policy=MAIL_COMPAT32)
        found = mail.get_all("Authentication-Results") or []
    except (RecursionError, ValueError, TypeError, LookupError):
        found = []
    return MailInvite(data, first_header([str(v) for v in found]))


def _calendar_text(raw: bytes) -> str | None:
    """The calendar part of the raw mail *raw*, or None (CE-16c).

    A ``text/calendar`` part comes first, then an ``application/ics`` part or a
    ``*.ics`` file. The walk never opens an attached mail, because its invite
    belongs to that mail. A stranger writes *raw*, so the count of parts and
    the size of the part are bound."""
    try:
        todo: deque[Message] = deque([message_from_bytes(raw, policy=MAIL_COMPAT32)])
        parts: list[Message] = []
        for _ in range(_INVITE_PARTS_MAX):
            if not todo:
                break
            part = todo.popleft()
            if part.get_content_maintype() == "message":
                continue
            if part.is_multipart():
                todo.extend(part.get_payload())  # type: ignore[arg-type]
            else:
                parts.append(part)
        found = next((p for p in parts if p.get_content_type() == "text/calendar"), None)
        found = found or next(
            (p for p in parts if p.get_content_type() == "application/ics"
             or str(p.get_filename() or "").lower().endswith(".ics")), None)
        data = found.get_payload(decode=True) if found is not None else None
        if not isinstance(data, bytes) or not data or len(data) > INVITE_SIZE_MAX:
            return None
        return decode(data, found.get_content_charset())
    except (RecursionError, ValueError, TypeError, LookupError):
        return None  # a mail that does not parse holds no invite


def _folder_path(folder: str) -> str:
    """The Graph path of *folder*: a well-known name, or the folder id."""
    return _WELL_KNOWN_PATHS.get(folder.lower(), folder)


def _graph_time(value: datetime) -> str:
    """*value* as the UTC text that a Graph ``$filter`` takes. A naive value
    is read as UTC."""
    if value.tzinfo is not None:
        value = value.astimezone(UTC)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _whole_second(value: datetime) -> datetime:
    """*value* with no fraction of a second, with a time zone."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.replace(microsecond=0)


def _received_filter(since: datetime | None, until: datetime | None) -> str | None:
    """The ``$filter`` of a time window on ``receivedDateTime``, or None.

    ``since`` is the import floor (EM-T6a). ``until`` is the point that an
    import resumes from (EM-T6b item 7), and its whole second is inclusive.

    ⚠️ The upper bound is ``lt <whole second of until> + 1 s``, never
    ``le until`` (fix round 2). Exchange keeps a fraction of a second, and
    Graph shows whole seconds. ``le 10:00:05`` is ``le 10:00:05.000``, so it
    dropped each message at 10:00:05.3 that a page edge left behind. The
    caller drops the ids that it read again in that second."""
    parts = []
    if since is not None:
        parts.append(f"receivedDateTime ge {_graph_time(since)}")
    if until is not None:
        top = _whole_second(until) + timedelta(seconds=1)
        parts.append(f"receivedDateTime lt {_graph_time(top)}")
    return " and ".join(parts) or None


def _newer_than(messages: list[EmailMessage], watermark: datetime | None) -> bool:
    """True when the oldest dated message of *messages* is newer than
    *watermark*. The catch-up of a recurring sweep then reads one more page
    (EM-T6b item 9). False with no watermark, or with no dated message."""
    dated = [received_key(m) for m in messages if m.received_at is not None]
    if watermark is None or not dated:
        return False
    if watermark.tzinfo is None:
        watermark = watermark.replace(tzinfo=UTC)
    return min(dated) > watermark


#: The statuses of a folder read that say the folder is missing (404) or
#: forbidden (403). ``_skips_folder`` decides what they do.
_ABSENT_STATUSES = frozenset({403, 404})

#: The system folders that a mailbox can lack: a mailbox can have no
#: Archive. A user folder can go away too. Every other system folder exists
#: in each mailbox (fix rounds 2 and 4).
_OPTIONAL_SYSTEM_FOLDERS = frozenset({"archive"})

#: The page statuses that a sync tries once more, after ``Retry-After``
#: (EM-T6b fix round 1). Graph sends them for throttling and for a short
#: outage.
_RETRY_STATUSES = frozenset({429, 503, 504})
#: The seconds that one read of the folder list can wait for throttled
#: subtrees. The sync holds the mailbox lock in that time (task 6952).
_LIST_WAIT_SECS = 60.0
#: The error of an import that could not list the user folders (task 6952).
FOLDERS_NOT_LISTED = (
    "Outlook did not give the full list of your folders. "
    "Try again in a few minutes.")


def _status(exc: BaseException) -> int | None:
    """The HTTP status of a failed Graph request, or None."""
    return getattr(getattr(exc, "response", None), "status_code", None)


def _skips_folder(folder: str, canon: str | None, exc: BaseException) -> bool:
    """True when a failed read of *folder* skips the folder with no harm.

    ONE rule for the import and the recurring sweep (fix round 4). A 403 or
    a 404 skips Archive or a user folder (``canon`` is set for a user
    folder). On Inbox, Sent, Drafts, Junk or Deleted Items, a 403 or a 404
    is a failure, because each mailbox has them. A revoked grant or a
    missing mailbox must reach the member as an error, not as a quiet skip
    that moves the watermark on."""
    optional = canon is not None or folder in _OPTIONAL_SYSTEM_FOLDERS
    return optional and _status(exc) in _ABSENT_STATUSES


def _retry_after(exc: BaseException) -> float:
    """The wait that a failed page asks for, with the bound of ``_graph_send``."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        delay = float(headers.get("Retry-After", "1") or 1)
    except (TypeError, ValueError):
        delay = 1.0
    return min(max(delay, 0.0), _MAX_RETRY_AFTER_SECS)


def _write_kind(request: httpx.Request) -> str | None:
    """``"send"`` or ``"draft"`` for a POST that writes mail, else None.

    A POST of any other path keeps its old path, so a label or a rule that
    fails still raises ``HTTPStatusError`` as before."""
    if request.method != "POST":
        return None
    path = request.url.path.rstrip("/")
    if path.endswith(("/sendMail", "/reply", "/replyAll", "/forward", "/send")):
        return "send"
    if (path.endswith(("/createReply", "/createReplyAll", "/attachments"))
            or path.endswith("/me/messages")):
        return "draft"
    return None


def _guard_client(
    client: httpx.AsyncClient, retry_reads: Any = True,
) -> httpx.AsyncClient:
    """The Graph client with the rules of HRD-20 (``base.guard_client``).

    ``retry_reads`` is the opt-in of the 5xx read retry. The provider passes
    ``lambda: self.read_retry_429``, the one flag of the read retry."""
    return guard_client(client, "Outlook", _write_kind, retry_reads=retry_reads)


class OutlookMailTooLarge(ProviderMailTooLarge):
    """Graph refused a mail for its size (``email_app_master_plan.md`` §15).

    A send, a file of a draft and the send of a draft raise it (task 7265).
    The routes answer 413. The text holds no URL."""


def _graph_too_large(resp: httpx.Response) -> bool:
    """True for a Graph answer that says the mail is too large."""
    if resp.status_code == 413:
        return True
    if resp.status_code != 400:
        return False
    try:
        code = str((resp.json().get("error") or {}).get("code") or "")
    except Exception:
        return False
    return "TooLarge" in code or ("Size" in code and "Exceeded" in code)


class CatchUpIncomplete(RuntimeError):
    """A sweep page failed before the folder read back to its watermark.

    It carries the messages that the folder read before the failure.
    ``sync_messages`` keeps them and sets ``catch_up_incomplete``. Phase (d)
    then writes them and keeps ``last_synced_at``, so the next cycle catches
    up from the old watermark (EM-T6b fix round 2)."""

    def __init__(self, message: str, messages: list[EmailMessage]) -> None:
        super().__init__(message)
        self.messages = messages


#: The page size of the one query that reads a whole second (fix round 2).
_WHOLE_SECOND_TOP = 1000


@dataclass
class _FolderStream:
    """One folder of an import: the messages of its current page, newest
    first, and how to read the next page.

    The next page is a new query with ``lt <bound> + 1 s``, where ``bound``
    is the whole second of the oldest message of the last page. ``seen``
    holds the ids already read at that second, and the stream drops them. A
    ``$skip`` link would shift when a message moves out of the folder, and
    the import would never read one message at a page edge. When one second
    fills a whole page, one query with ``$top=1000`` reads that second, and
    the next page starts below it."""
    folder: str
    canonical: str | None
    buffer: deque[EmailMessage] = field(default_factory=deque)
    bound: datetime | None = None
    seen: set[str] = field(default_factory=set)
    more: bool = True
    pages: int = 0


# ── The Graph delta, in shadow (WS-17 EM-T4d) ───────────────────────────────
#
# Delta stopped new mail once (2026-06-23), and nobody found the cause. So the
# full sweep stays the one writer of each poll. In ``shadow`` the poll ALSO
# reads the delta of each swept folder, compares the NEW mail of the two
# reads, and stores the links. Spec: email_app_master_plan.md §10.4.6.

#: The version of the delta cursor in ``last_history_id`` (EM-T4d item 5).
DELTA_CURSOR_VERSION = 1

#: The page size of each delta request. A delta request sends no ``$top``.
_DELTA_PREFER = "odata.maxpagesize=100"

#: The status of a link that Graph no longer knows. It drops the link of the
#: folder, so the next poll seeds it again (EM-T4d item 11).
_DELTA_GONE = 410

#: The status of a stored link that Graph refuses as a request. A stored link
#: is a fixed request, so each later poll gets the same 400. It drops the link
#: as a 410 does (EM-T4d item 11, review round 1 F3).
_DELTA_BAD_REQUEST = 400

#: The start of each link that the delta may call. A stored link and each
#: link in a Graph answer must start with it. Else the bearer goes to the host
#: that the link names (EM-T4d review round 1 F1).
_GRAPH_LINK_PREFIX = f"{GRAPH_API_BASE}/"


class _ForeignLink(RuntimeError):
    """A delta link that does not start with ``_GRAPH_LINK_PREFIX``.

    ``source`` names where the link came from: ``stored`` (the cursor),
    ``next`` (an ``@odata.nextLink``) or ``delta`` (an ``@odata.deltaLink``).
    The message holds no URL, so no log line can print the link."""

    def __init__(self, source: str) -> None:
        super().__init__(f"a {source} delta link is not a Graph link")
        self.source = source


def _graph_link(link: Any, source: str) -> str:
    """*link* when it is a Graph link, else raise ``_ForeignLink``.

    The delta calls this before it sends a request to a link, and before it
    stores a link. So no request with the bearer goes to another host
    (review round 1 F1)."""
    if not isinstance(link, str) or not link.startswith(_GRAPH_LINK_PREFIX):
        raise _ForeignLink(source)
    return link


def _from_graph(exc: BaseException) -> bool:
    """True when the failed request of *exc* went to Graph.

    A refused refresh fails on the token endpoint with a 400 (EM-T4c). That
    is a fault of the token, not of the link, so it must not drop a link."""
    try:
        url = str(exc.response.request.url)  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError):
        return False
    return url.startswith(_GRAPH_LINK_PREFIX)


def _drops_link(exc: BaseException) -> bool:
    """True when a failed round drops the stored link of its folder.

    A refused link, a 410 and a 400 of Graph drop it, so the folder seeds
    again at the next poll (EM-T4d item 11, review round 1 F1 and F3). Any
    other failure keeps it: a 401, a 403 or a 404 on a system folder, a 429,
    a 5xx, a timeout and a transport error. A 403 or a 404 on Archive or a
    user folder never gets here, because ``_skips_folder`` skips it first."""
    if isinstance(exc, _ForeignLink):
        return True
    status = _status(exc)
    if status == _DELTA_GONE:
        return True
    return status == _DELTA_BAD_REQUEST and _from_graph(exc)


def parse_delta_cursor(raw: str | None) -> dict[str, dict[str, str | None]]:
    """The entries of a stored delta cursor, by folder key (EM-T4d items 5, 6).

    The shape is ``{"v": 1, "folders": {<key>: {"link": <url>, "at": <UTC
    time>}}}``. NULL, a bare token, text that is not JSON, and JSON with
    another version or shape are no cursor, so each folder seeds. An entry
    with no link is dropped. An ``at`` that is not text is None, which means
    the round of that folder has not ended."""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    version = data.get("v")
    if type(version) is not int or version != DELTA_CURSOR_VERSION:
        return {}
    folders = data.get("folders")
    if not isinstance(folders, dict):
        return {}
    out: dict[str, dict[str, str | None]] = {}
    for key, entry in folders.items():
        if not isinstance(entry, dict):
            continue
        link, at = entry.get("link"), entry.get("at")
        if isinstance(link, str) and link:
            out[str(key)] = {"link": link, "at": at if isinstance(at, str) else None}
    return out


def dump_delta_cursor(folders: dict[str, dict[str, str | None]]) -> str:
    """The text of a delta cursor for ``last_history_id`` (EM-T4d item 5)."""
    return json.dumps({"v": DELTA_CURSOR_VERSION, "folders": folders},
                      sort_keys=True, separators=(",", ":"))


def _cursor_time(value: str | None) -> datetime | None:
    """The ``at`` of a cursor entry as an aware time, or None."""
    if not value:
        return None
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)


def _new_since(received: datetime | None, at: datetime) -> bool:
    """True when a message received at *received* is NEW: after *at*."""
    if received is None:
        return False
    if received.tzinfo is None:
        received = received.replace(tzinfo=UTC)
    return received > at


@dataclass
class _DeltaRound:
    """The delta of one folder in one poll (EM-T4d).

    ``entry`` is the cursor entry to store. ``ended`` is True when the round
    reached an ``@odata.deltaLink``. ``new_ids`` holds the ids of the items
    received after the ``at`` of the last round, and ``removed`` counts the
    ``@removed`` items."""
    entry: dict[str, str | None]
    ended: bool = False
    new_ids: set[str] = field(default_factory=set)
    removed: int = 0


def _classify_folder_type(folder: dict[str, Any]) -> str:
    """Return 'system' or 'user' for a Graph mailFolder.

    Prefers Graph's ``wellKnownName`` (present on work/school accounts) and falls
    back to matching the display name, since consumer accounts never return it.
    """
    if folder.get("wellKnownName"):
        return "system"
    name = (folder.get("displayName") or "").strip().lower()
    if name in _OUTLOOK_SYSTEM_FOLDER_NAMES:
        return "system"
    return "system" if canonical_folder(name) in _CORE_CANONICAL else "user"


# ── A file on a draft (WS-17 EM-T9, email_app_master_plan.md §10.4.10) ──────

#: A file of this size or more goes through an upload session. Graph takes a
#: file in one POST only under 3 MB (item 2).
_UPLOAD_SESSION_MIN_BYTES = 3_000_000

#: The most bytes of files and text, together, that one ``/me/sendMail`` carries inline.
#: Graph refuses a JSON body over about 4 MB, and base64 makes 3,000,000 bytes
#: into 4,000,000. A larger mail goes through a draft (task 7265).
_INLINE_SEND_MAX_BYTES = 2_900_000

#: The most seconds that the steps before the send of a draft may take (task
#: 7265). With the 30 s of the send, it stays under the 120 s of the proxy.
_PREPARE_SEND_MAX_S = 80.0

#: The size of one PUT of an upload session. Each range must stay under 4 MB,
#: and the ranges go in order (item 2).
_UPLOAD_RANGE_BYTES = 2 * 1024 * 1024

#: The code of Graph when a session is refused for a file under its minimum.
#: "3 MB" can mean 3,000,000 or 3,145,728 bytes, so the code falls back to
#: one POST on this code (item 3).
_MIN_SIZE_REFUSAL = "ErrorAttachmentSizeShouldNotBeLessThanMinimumSize"

#: Each absolute URL in a log text. A quote is legal in the path of an
#: upload URL (``Messages('AAMk…')``), so the class keeps it.
_URL_IN_TEXT = re.compile(r"https?://[^\s\"<>]+", re.IGNORECASE)


def _strip_upload_query(url: str) -> str:
    """*url* with no query, when the URL is an upload URL (B2).

    An upload URL has ``authtoken`` in its query, or ``AttachmentSessions``
    in its path. Each other URL comes back the same."""
    base, sep, query = url.partition("?")
    if sep and ("authtoken" in query.lower()
                or "attachmentsessions" in base.lower()):
        return f"{base}?<redacted>"
    return url


def _redact_upload_urls(value: Any) -> Any:
    """*value* with the query of each upload URL in it removed."""
    if isinstance(value, httpx.URL):
        text = str(value)
        clean = _URL_IN_TEXT.sub(lambda m: _strip_upload_query(m[0]), text)
        return value if clean == text else clean
    if isinstance(value, str):
        return _URL_IN_TEXT.sub(lambda m: _strip_upload_query(m[0]), value)
    return value


class _UploadUrlFilter(logging.Filter):
    """Keeps the token of an upload URL out of each ``httpx`` record (B2).

    httpx logs each request at INFO with its full URL, and the gateway logs at
    INFO. The ``uploadUrl`` of a session is pre-authenticated, with a token in
    its query, and a holder of that token can write to the draft. So this
    filter removes the query of an upload URL from the message and from each
    argument of a record. It never drops a record."""

    #: The mark that :func:`_install_upload_log_filter` looks for. A class
    #: check would add a second filter after a reload of this module.
    upload_url_filter = True

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_redact_upload_urls(a) for a in record.args)
        if isinstance(record.msg, str):
            record.msg = _redact_upload_urls(record.msg)
        return True


def _install_upload_log_filter() -> None:
    """Add :class:`_UploadUrlFilter` to the ``httpx`` logger, once."""
    target = logging.getLogger("httpx")
    if not any(getattr(f, "upload_url_filter", False) for f in target.filters):
        target.addFilter(_UploadUrlFilter())


_install_upload_log_filter()


def _answer_status(resp: Any) -> int | None:
    """The HTTP status of an answer, or None when it has no int status."""
    status = getattr(resp, "status_code", None)
    return status if isinstance(status, int) else None


def _is_2xx(status: int | None) -> bool:
    """True for each 2xx. Graph answers 201 to a POST, so ``== 200`` is wrong."""
    return status is not None and 200 <= status < 300


def _json_or_none(resp: Any) -> Any:
    """The JSON body of an answer, or None when it has none."""
    try:
        return resp.json()
    except Exception:  # an empty or HTML body has no JSON
        return None


def _error_code(body: Any) -> str | None:
    """``error.code`` of a Graph error body, or None."""
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else None


def _next_range_start(body: Any) -> int | None:
    """The first offset of ``nextExpectedRanges`` in a PUT answer, or None.

    The ``uploadUrl`` is an Outlook REST URL, and its answers can spell the
    key ``NextExpectedRanges``. So the key is read in any case. A range is
    ``"2097152"`` or ``"2097152-"``."""
    if not isinstance(body, dict):
        return None
    for key, value in body.items():
        if not (isinstance(key, str) and key.lower() == "nextexpectedranges"):
            continue
        if not (isinstance(value, list) and value and isinstance(value[0], str)):
            return None
        head = value[0].split("-", 1)[0].strip()
        return int(head) if head.isdigit() else None
    return None


def _size_can_be(size: Any, content: Any) -> bool:
    """True when a file that Graph lists with *size* can hold *content*.

    Graph gives a size that is not always the count of the bytes, and it can
    count some metadata too. So this only rules out a file that is clearly
    another one, to save the read. The bytes decide."""
    if not isinstance(size, int) or not isinstance(content, (bytes, bytearray)):
        return True
    return len(content) <= size <= len(content) * 3 // 2 + _SIZE_SLACK


def _log_attachment_failure(stage: str, reason: str, size: int) -> None:
    """One log line for a failed file. It names no URL and no file name."""
    logger.warning("outlook.attachment_failed stage=%s reason=%s size=%d",
                   stage, reason, size)


def _file_name(att: dict[str, Any]) -> str:
    """The name of a file for an error text."""
    return att.get("filename") or "attachment"


async def _post_file(
    client: httpx.AsyncClient, draft_id: str, att: dict[str, Any],
    content: bytes,
) -> None:
    """Add one file to a draft in one POST of a ``fileAttachment``.

    The request is the one that ``_attach_files`` sent before EM-T9, byte for
    byte. Each answer that is not 2xx raises, and so does a transport error
    (item 1). The raise is outside the ``except`` block, so it chains no
    error of httpx."""
    reason: str | None = None
    try:
        resp = await client.post(
            f"/me/messages/{draft_id}/attachments",
            json={
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": att.get("filename", "attachment"),
                "contentType": att.get(
                    "mime_type", "application/octet-stream"),
                "contentBytes": base64.b64encode(content).decode(),
            },
        )
    except Exception as exc:  # each failure is a failed file
        reason = type(exc).__name__
    else:
        status = _answer_status(resp)
        if not _is_2xx(status):
            if _graph_too_large(resp):
                _log_attachment_failure("post", str(status), len(content))
                raise OutlookMailTooLarge(len(content), None)
            reason = str(status)
    if reason is not None:
        _log_attachment_failure("post", reason, len(content))
        raise ProviderAttachmentFailed(_file_name(att))


async def _put_ranges(upload_url: str, content: bytes) -> str | None:
    """PUT *content* to an upload URL in ranges of 2 MiB, in order.

    It returns None when the last PUT answers 201, else the reason of the
    failure (items 4 and 5). The client is made here, with no auth and no
    ``Authorization`` header, because the URL is pre-authenticated. The Graph
    client puts the bearer on each request, so it must not send these PUTs.

    * A 200 must name the next offset in ``nextExpectedRanges``.
    * A 201 before the last range fails, and so does a 200 after it.
    * A 429, a 5xx or a transport error fails with no retry.

    The reason never holds the URL. The function never calls
    ``raise_for_status()``, because the text of that error holds the URL."""
    total = len(content)
    start = 0
    async with httpx.AsyncClient(timeout=30.0) as uploader:
        while start < total:
            end = min(start + _UPLOAD_RANGE_BYTES, total) - 1
            chunk = content[start:end + 1]
            try:
                resp = await uploader.put(upload_url, content=chunk, headers={
                    "Content-Range": f"bytes {start}-{end}/{total}",
                    "Content-Length": str(len(chunk)),
                    "Content-Type": "application/octet-stream",
                })
            except Exception as exc:  # its text can hold the URL
                return type(exc).__name__
            status = _answer_status(resp)
            if end + 1 == total:
                return None if status == 201 else f"last_{status}"
            if status != 200:
                return str(status)
            if _next_range_start(_json_or_none(resp)) != end + 1:
                return "range"
            start = end + 1
    return None


async def _upload_file(
    client: httpx.AsyncClient, draft_id: str, att: dict[str, Any],
    content: bytes,
) -> bool:
    """Add one file of 3 MB or more to a draft through an upload session.

    It returns True when the file went up, and False when Graph refused the
    session for the minimum size. The caller then sends one POST (item 3).
    Each other failure raises :class:`ProviderAttachmentFailed`.

    The POST that opens the session goes through the Graph client with no
    retry. It never goes through ``_graph_send``, because that wait can reach
    30 seconds (item 5). The PUTs go through :func:`_put_ranges`."""
    total = len(content)
    reason: str | None = None
    session: Any = None
    try:
        resp = await client.post(
            f"/me/messages/{draft_id}/attachments/createUploadSession",
            json={"AttachmentItem": {
                "attachmentType": "file",
                "name": att.get("filename", "attachment"),
                "size": total,
                "contentType": att.get(
                    "mime_type", "application/octet-stream"),
            }},
        )
    except Exception as exc:  # each failure is a failed file
        reason = type(exc).__name__
    else:
        status = _answer_status(resp)
        session = _json_or_none(resp)
        if not _is_2xx(status):
            if _error_code(session) == _MIN_SIZE_REFUSAL:
                return False
            if _graph_too_large(resp):
                _log_attachment_failure("session", str(status), total)
                raise OutlookMailTooLarge(total, None)
            reason = str(status)
    upload_url = session.get("uploadUrl") if isinstance(session, dict) else None
    if reason is None and not (isinstance(upload_url, str) and upload_url):
        reason = "no_upload_url"
    if reason is None:
        reason = await _put_ranges(upload_url, content)
    if reason is not None:
        _log_attachment_failure("session", reason, total)
        if reason in ("413", "last_413"):
            raise OutlookMailTooLarge(total, None)
        raise ProviderAttachmentFailed(_file_name(att))
    return True


GRAPH_SCOPES = [
    # offline_access is REQUIRED on refresh — without it Microsoft returns a new
    # access token but NOT a renewed refresh token, so the refresh chain expires
    # and the account eventually needs a manual "reconnect".
    "offline_access",
    "https://graph.microsoft.com/Mail.ReadWrite",
    "https://graph.microsoft.com/Mail.Send",
    "https://graph.microsoft.com/User.Read",
    # Lets us create Outlook master categories (coloured labels) via
    # /me/outlook/masterCategories — without it that endpoint 403s and a rule's
    # new label is only tagged on the message, never created as a real category.
    "https://graph.microsoft.com/MailboxSettings.ReadWrite",
]


#: Waits before the two retries of a 412 (message changed under us).
_PRECONDITION_RETRY_WAITS = (0.5, 1.5)


class OutlookProvider(BaseEmailProvider):
    """Microsoft Graph API email provider."""

    #: Graph gives a message a new id when it moves to another folder, so the
    #: ingest upsert moves its one row to the new id (D-EM-34).
    REKEYS_MESSAGE_IDS = True

    def __init__(
        self, credentials: dict[str, Any], *, app: OAuthApp | None = None,
    ):
        super().__init__(credentials)
        self._access_token: str | None = credentials.get("access_token")
        self._refresh_token: str | None = credentials.get("refresh_token")
        # The app credentials come from settings through the factory, never
        # from the blob (EM-T3a item 1). With none, a refresh fails closed.
        self._app: OAuthApp = app or OAuthApp()
        self._http: httpx.AsyncClient | None = None
        self._creds_dirty = False
        # RefreshingBearer refreshes under this lock, so two requests that
        # get a 401 at the same time cause one refresh (EM-T4c).
        self._refresh_lock = asyncio.Lock()
        # Lower-cased master-category names, fetched once per provider instance.
        # A sweep or rule run applies labels to many messages through the SAME
        # instance; without this every apply re-GET the whole master list just to
        # check existence, so this turns the 3-Graph-call apply into 2. None =
        # not yet fetched; a set (possibly empty for MSA/403) = fetched.
        self._master_categories: set[str] | None = None
        #: True lets ``_graph_read`` retry a short 429 once. Only a caller
        #: that holds NO database session across the read may set it: the
        #: full-body route does. A caller with a session open (the body
        #: hydrate, the lazy hydrate of ``get_message``) keeps it False, so
        #: a throttled read never sleeps on a pool slot (H-352).
        self.read_retry_429 = False
        # True when the last ``list_folders`` skipped a failed ``childFolders``
        # read. The delta then keeps the links of the folders that the list
        # left out (WS-17 EM-T4d review round 1 F2).
        self._folder_list_partial = False
        # name (trimmed, lower-cased) -> Graph folder id, for the life of this
        # provider instance (one request, sweep or rule run). It spares the
        # per-message move a tree read (H-267).
        self._folder_id_cache: dict[str, str] = {}
        # folder id -> parent folder id (None at top level), set by the last
        # ``list_folders`` read. It ranks same-name folders.
        self._folder_parent_ids: dict[str, str | None] = {}
        # HTTP status of each ``childFolders`` read that failed twice in the
        # last ``list_folders`` (0 = no HTTP answer, e.g. a network error).
        self._folder_list_failures: list[int] = []
        #: The names of the user folders that no sweep and no import reads,
        #: because a system folder has the same name (WS-17 EM-T6h).
        self._folders_not_read: set[str] = set()
        # The error of the last failed ``list_folders`` of a sweep.
        self._folder_list_error: Exception | None = None
        # The seconds that a throttled subtree can still wait before its
        # second try. It is 0 outside ``_folders_with_retry``, so the folder
        # list of a member does not wait.
        self._list_wait_left = 0.0
        #: The scheduler sets it after ``CATCH_UP_MAX_MISSES`` loop cycles with
        #: folders missing. The import then goes on without them (task 6952).
        self.take_short_folder_list = False
        #: The account id, set by the gateway. It scopes the shared cache.
        self.folder_cache_scope: str | None = None

    def credentials_dirty(self) -> bool:
        return self._creds_dirty

    def export_credentials(self) -> dict[str, Any]:
        """Return the token fields with the latest (possibly refreshed) tokens.

        No app credential is written, so the next token write removes one
        that an old callback left in the blob (EM-T3a item 1).
        """
        return {
            **token_fields(self.credentials),
            "access_token": self._access_token,
            "refresh_token": self._refresh_token,
        }

    async def _get_client(self) -> httpx.AsyncClient:
        # No Authorization header here. RefreshingBearer sets the current
        # token on each request, and refreshes once on a 401 (EM-T4c).
        if self._http is None:
            # A check that got no answer does not stop the client (task
            # 4211). Its calls raise their own errors, as before.
            with contextlib.suppress(ProviderSignInUnchecked):
                await self.authenticate()
            self._http = _guard_client(httpx.AsyncClient(
                base_url=GRAPH_API_BASE,
                headers={"Content-Type": "application/json"},
                auth=RefreshingBearer(self),
                timeout=30.0,
            ), lambda: self.read_retry_429)
        return self._http

    async def _graph_send(
        self, method: str, url: str, **kwargs: Any,
    ) -> httpx.Response:
        """One Graph request that honours a single 429 ``Retry-After`` backoff.

        Graph throttles the label-apply loop under bulk categorisation. Without
        this, a 429 surfaces as a failed apply — a phantom "FAILED" audit row for
        a message the mailbox would have accepted a second later. Wait out one
        Retry-After (bounded) and retry once; anything past that the caller
        handles as before.
        """
        client = await self._get_client()
        for attempt in (0, 1):
            resp = await client.request(method, url, **kwargs)
            if resp.status_code == 429 and attempt == 0:
                try:
                    delay = float(resp.headers.get("Retry-After", "1") or 1)
                except ValueError:
                    delay = 1.0
                await asyncio.sleep(min(max(delay, 0.0), _MAX_RETRY_AFTER_SECS))
                continue
            return resp
        return resp

    async def _retry_on_412(self, attempt: Any) -> httpx.Response:
        """Run ``attempt`` and run it again when Graph answers 412.

        A 412 means the message changed between our read and our write.
        There are at most two retries, after a wait of 0.5 s and then 1.5 s.
        No other status gets a retry. The last answer goes back to the caller.
        """
        resp = await attempt()
        for wait in _PRECONDITION_RETRY_WAITS:
            if resp.status_code != 412:
                return resp
            await asyncio.sleep(wait)
            resp = await attempt()
        return resp

    async def _graph_read(self, url: str, **kwargs: Any) -> httpx.Response:
        """One Graph GET, with one bounded retry when the caller asks for it.

        With ``read_retry_429`` False (the default) a 429 goes straight back.
        With it True, a 429 waits for ``Retry-After`` (1 second with none) and
        tries once more, but only when the wait is at most
        :data:`_READ_RETRY_MAX_WAIT_SECS`. A longer wait gets no retry. The
        answer of the last try goes back, and the caller calls
        ``raise_for_status()``, so the route sees the 429 and its header.
        ``_graph_send`` keeps its own longer bound for the label applies of
        a sync.
        """
        client = await self._get_client()
        resp = await client.get(url, **kwargs)
        if resp.status_code != 429 or not self.read_retry_429:
            return resp
        try:
            delay = float(resp.headers.get("Retry-After", "1") or 1)
        except ValueError:
            delay = 1.0
        if delay > _READ_RETRY_MAX_WAIT_SECS:
            return resp
        await asyncio.sleep(max(delay, 0.0))
        return await client.get(url, **kwargs)

    async def _master_category_names(self) -> set[str]:
        """Lower-cased master-category names for this account, fetched once and
        cached on the instance. Personal/MSA accounts 403 on the endpoint; that
        (and any other failure) caches an empty set so we don't re-GET per apply.
        """
        if self._master_categories is not None:
            return self._master_categories
        client = await self._get_client()
        try:
            resp = await client.get("/me/outlook/masterCategories")
            resp.raise_for_status()
            self._master_categories = {
                (c.get("displayName") or "").lower()
                for c in resp.json().get("value", [])
            }
        except Exception:  # noqa: BLE001 — 403 (MSA) or transient: treat as none
            self._master_categories = set()
        return self._master_categories

    async def _refresh_access_token(self) -> None:
        """Refresh the OAuth access token."""
        if not self._refresh_token:
            raise ValueError("Missing OAuth credentials for token refresh")
        if not self._app.configured:
            raise ValueError(
                "Microsoft OAuth app credentials are not configured "
                "(MSFT_OAUTH_CLIENT_ID and MSFT_OAUTH_CLIENT_SECRET)"
            )

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{MICROSOFT_OAUTH_BASE}/token",
                data={
                    "client_id": self._app.client_id,
                    "client_secret": self._app.client_secret,
                    "refresh_token": self._refresh_token,
                    "grant_type": "refresh_token",
                    "scope": " ".join(GRAPH_SCOPES),
                },
            )
            resp.raise_for_status()
            data = resp.json()
            self._access_token = data["access_token"]
            # Microsoft rotates refresh tokens on every use — persist the new one
            # or subsequent refreshes will fail with the stale token.
            if "refresh_token" in data:
                self._refresh_token = data["refresh_token"]
            self._creds_dirty = True

    async def authenticate(self) -> bool:
        """Validate the access token.

        False only when Microsoft refused the sign-in: no refresh token, a
        400 or a 401 of the token endpoint, or a 401 or a 403 of ``/me``. A
        timeout, a network error, a 5xx or a 429 raises
        ``ProviderSignInUnchecked`` (task 4211), because it proves nothing."""
        if not self._access_token:
            if not self._refresh_token:
                return False
            if not await refresh_for_sign_in(self, _SIGN_IN_NAME):
                return False

        try:
            async with httpx.AsyncClient(
                headers={"Authorization": f"Bearer {self._access_token}"},
                timeout=10.0,
            ) as client:
                resp = await client.get(f"{GRAPH_API_BASE}/me")
        except httpx.HTTPError as exc:
            raise sign_in_fault(_SIGN_IN_NAME, "profile check", exc) from None
        # A token that a refresh on this instance made, and that still gets
        # a 401, gets no second refresh (EM-T4c). A sync calls this twice,
        # once itself and once in _get_client.
        if (resp.status_code == 401 and self._refresh_token
                and not self._creds_dirty):
            return await refresh_for_sign_in(self, _SIGN_IN_NAME)
        return probe_answer(_SIGN_IN_NAME, "profile check", resp)

    @staticmethod
    def _folder_from_graph(folder: dict[str, Any]) -> EmailFolder:
        return EmailFolder(
            provider_folder_id=folder["id"],
            name=folder["displayName"],
            type=_classify_folder_type(folder),
            message_count=folder.get("totalItemCount", 0),
            unread_count=folder.get("unreadItemCount", 0),
        )

    async def list_folders(self) -> list[EmailFolder]:
        """List ALL mail folders, including user-created and nested ones.

        Graph's ``/me/mailFolders`` defaults to ~10 top-level folders and omits
        children, so we request ``$top=200``, follow ``@odata.nextLink``, and
        descend into ``childFolders`` (one level covers inbox-zero's flat set;
        deeper nesting is followed only when a child reports its own children).
        """
        client = await self._get_client()
        self._folder_list_partial = False
        self._folder_parent_ids = {}
        self._folder_list_failures = []
        # NB: ``wellKnownName`` is intentionally NOT requested — personal/consumer
        # (MSA) accounts reject it in ``$select`` with HTTP 400, which used to fail
        # the whole folder listing. We classify system vs user by name instead
        # (see ``_classify_folder_type``).
        select = "id,displayName,totalItemCount,unreadItemCount,childFolderCount"

        async def _page(url: str, params: dict[str, Any] | None) -> list[dict[str, Any]]:
            items: list[dict[str, Any]] = []
            # First request uses params; subsequent ones follow the absolute
            # @odata.nextLink URL verbatim (httpx keeps the client's auth header).
            try:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                # Defensive: if a $select field is still rejected (400) on some
                # account type, retry once with default properties so listing
                # degrades instead of failing outright. The 400 of a failed
                # token refresh (EM-T4c) comes from the token endpoint, so it
                # goes back to the caller.
                if (
                    params and "$select" in params
                    and exc.response is not None
                    and exc.response.status_code == 400
                    and not str(exc.request.url).startswith(MICROSOFT_OAUTH_BASE)
                ):
                    params = {k: v for k, v in params.items() if k != "$select"}
                    resp = await client.get(url, params=params)
                    resp.raise_for_status()
                else:
                    raise
            while True:
                data = resp.json()
                items.extend(data.get("value", []))
                next_link = data.get("@odata.nextLink")
                if not next_link:
                    return items
                resp = await client.get(next_link)
                resp.raise_for_status()

        async def _descend(
            raw: dict[str, Any], parent: str | None = None,
        ) -> list[EmailFolder]:
            # Skip the Outlook "Sync Issues" diagnostic tree entirely (the folder
            # and its Conflicts / Local Failures / Server Failures children).
            if (raw.get("displayName") or "").strip().lower() in \
                    _OUTLOOK_HIDDEN_FOLDER_NAMES:
                return []
            out = [self._folder_from_graph(raw)]
            self._folder_parent_ids[raw["id"]] = parent
            if raw.get("childFolderCount"):
                try:
                    children = None
                    for attempt in (0, 1):
                        try:
                            children = await _page(
                                f"/me/mailFolders/{raw['id']}/childFolders",
                                {"$top": 200, "$select": select},
                            )
                            break
                        except Exception as exc:
                            if attempt:
                                resp = getattr(exc, "response", None)
                                self._folder_list_failures.append(
                                    resp.status_code if resp is not None else 0)
                                raise
                            await self._wait_in_a_sync(exc)
                    for child in children or []:
                        out.extend(await _descend(child, raw["id"]))
                except Exception:  # noqa: BLE001
                    # A forbidden subtree shouldn't drop the parent. The mark
                    # tells the delta that the list is short (EM-T4d review
                    # round 1 F2). The list itself does not change.
                    self._folder_list_partial = True
            return out

        top = await _page("/me/mailFolders", {"$top": 200, "$select": select})
        folders: list[EmailFolder] = []
        for raw in top:
            folders.extend(await _descend(raw))
        return folders

    async def _find_folder_any_depth(self, name: str) -> str | None:
        """Return the id of the folder named ``name`` at any depth, or None.

        The cheap top-level ``$filter`` call comes first. Only when it finds
        nothing does this read the whole tree with ``list_folders``. With
        several matches the pick is fixed: top-level, then the Inbox
        subtree, then the shallowest, then list order. A tree read that
        skipped a failed subtree and found nothing raises, because the
        folder may sit in the part that failed (H-267).
        """
        client = await self._get_client()
        esc = name.replace("'", "''")
        resp = await client.get(
            "/me/mailFolders",
            params={"$filter": f"displayName eq '{esc}'",
                    "$select": "id,displayName", "$top": 1},
        )
        resp.raise_for_status()
        vals = resp.json().get("value", [])
        if vals:
            return vals[0]["id"]
        folders = await self.list_folders()
        want = name.strip().lower()
        matches = [
            f for f in folders
            if (f.name or "").strip().lower() == want
        ]
        if not matches:
            if self._folder_list_partial:
                if any(c not in (403, 404) for c in self._folder_list_failures):
                    # A 429, a 5xx or a network error may pass. Fail now and
                    # let the next run succeed, with no duplicate folder.
                    raise FolderCheckIncomplete(
                        f"Could not check the Outlook folders for {name!r}: "
                        "part of the folder tree could not be read. "
                        "No folder was made."
                    )
                # Every failure is permanent (403 or 404). Waiting does not
                # help, so the create goes on.
                logger.warning(
                    "outlook.folder_tree_unreadable count=%d name=%r",
                    len(self._folder_list_failures), name)
            return None
        parents = self._folder_parent_ids

        def chain(fid: str) -> list[str]:
            out: list[str] = []
            cur = parents.get(fid)
            while cur and cur not in out:
                out.append(cur)
                cur = parents.get(cur)
            return out

        inbox_id = next(
            (f.provider_folder_id for f in folders
             if not parents.get(f.provider_folder_id)
             and (f.name or "").strip().lower() == "inbox"), None)

        def rank(item: tuple[int, EmailFolder]) -> tuple[int, int, int]:
            idx, f = item
            up = chain(f.provider_folder_id)
            return (
                0 if not up else 1,
                0 if inbox_id and inbox_id in up else 1,
                len(up) * 1000 + idx,
            )

        ordered = sorted(enumerate(matches), key=rank)
        if len(matches) > 1:
            logger.info(
                "outlook.folder_name_matches name=%r count=%d",
                name, len(matches))
        return ordered[0][1].provider_folder_id

    def _cached_folder_id(self, key: str) -> str | None:
        hit = self._folder_id_cache.get(key)
        if hit:
            return hit
        if self.folder_cache_scope:
            hit = _folder_shared_get(self.folder_cache_scope, key)
            if hit:
                self._folder_id_cache[key] = hit
        return hit

    def _remember_folder_id(self, key: str, folder_id: str) -> None:
        self._folder_id_cache[key] = folder_id
        if self.folder_cache_scope:
            _folder_shared_put(self.folder_cache_scope, key, folder_id)

    def _forget_folder_id(self, key: str) -> None:
        self._folder_id_cache.pop(key, None)
        if self.folder_cache_scope:
            _folder_id_shared.pop((self.folder_cache_scope, key), None)

    async def _get_or_create_folder_id(
        self, name: str, *, use_cache: bool = True,
    ) -> str | None:
        """Return the Graph id of the folder named ``name``, creating it if absent.

        Looks the name up at any depth first, so a folder under Inbox is
        reused and no second top-level folder appears (H-267). Tolerates the
        create race (``ErrorFolderExists`` / HTTP 409) by looking again at
        any depth. The id is cached on this instance for the length of one run.
        """
        if not name or not name.strip():
            return None
        name = name.strip()
        key = name.lower()
        if use_cache:
            cached = self._cached_folder_id(key)
            if cached:
                return cached
        client = await self._get_client()
        found = await self._find_folder_any_depth(name)
        if found:
            self._remember_folder_id(key, found)
            return found
        resp = await client.post("/me/mailFolders", json={"displayName": name})
        if resp.is_success:
            new_id = resp.json().get("id")
            if new_id:
                self._remember_folder_id(key, new_id)
            return new_id
        if resp.status_code == 409 or "ErrorFolderExists" in resp.text:
            found = await self._find_folder_any_depth(name)
            if found:
                self._remember_folder_id(key, found)
            return found
        resp.raise_for_status()
        return None

    async def create_folder(self, name: str) -> EmailFolder:
        """Create (or reuse) a top-level mail folder; return it normalized."""
        folder_id = await self._get_or_create_folder_id(name, use_cache=False)
        if not folder_id:
            raise ValueError(f"Could not create Outlook folder: {name!r}")
        return EmailFolder(
            provider_folder_id=folder_id, name=name.strip(), type="user"
        )

    async def list_messages(
        self,
        folder: str = "inbox",
        query: str | None = None,
        max_results: int = 50,
        page_token: str | None = None,
        canonical_override: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        page_cap: int = 100,
    ) -> tuple[list[EmailMessage], str | None]:
        """One page of a folder, newest first. ``page_cap`` bounds ``$top``.
        Only the import raises it, to read one whole second in one query."""
        client = await self._get_client()

        if page_token and "://" in page_token:
            # The page cursor is Graph's @odata.nextLink — follow it VERBATIM.
            # Message collections paginate with ``$skip`` (a numeric offset), not
            # ``$skiptoken``, so the cursor can't be reduced to a bare token and
            # rebuilt; re-issuing the exact URL is the only reliable way to
            # advance. (Re-adding our own params here is what previously capped
            # every folder at one page of 100.) httpx keeps the client's auth
            # header for absolute URLs, and the URL already carries $orderby,
            # $select and any $filter from the first page.
            resp = await client.get(page_token)
        else:
            # First page: build the query for the requested folder.
            url = f"/me/mailFolders/{_folder_path(folder)}/messages"
            params: dict[str, Any] = {
                "$top": min(max_results, page_cap),
                "$orderby": "receivedDateTime desc",
                "$select": _MESSAGE_SELECT,
            }
            if query:
                params["$search"] = f'"{query}"'
            elif since is not None or until is not None:
                # Server-side time bound: the import floor of every sync sweep
                # (EM-T6a), and the resume point of an import (EM-T6b).
                # Filtering and ordering on the same property
                # (receivedDateTime) is allowed by
                # Graph; $search would NOT combine with $orderby, so they're
                # mutually exclusive here (sync never passes a query).
                params["$filter"] = _received_filter(since, until)
            resp = await client.get(url, params=params)

        resp.raise_for_status()
        data = resp.json()

        # Normalize every message to the canonical folder key for the folder we
        # queried — Graph's ``parentFolderId`` is an opaque ID that would never
        # match the gateway's ``WHERE folder = 'inbox'`` filter.
        canon = canonical_override or canonical_folder(folder)
        messages: list[EmailMessage] = []
        for msg_data in data.get("value", []):
            msg = self._parse_graph_message(msg_data)
            msg.folder = canon
            if msg.update_only:
                # Task 5248: names the read that sent a stub. It logs the key
                # names and the id alphabet, and no value of the mail.
                logger.warning(
                    "email.outlook_partial_item folder=%s reason=%s keys=%s "
                    "id_form=%s page=%s", canon, partial_item_reason(msg_data),
                    ",".join(sorted(str(k) for k in msg_data)),
                    _id_form(msg.provider_message_id),
                    "next" if page_token else "first")
            messages.append(msg)

        # The page cursor is the full @odata.nextLink URL (None when exhausted),
        # fed straight back into ``page_token`` to fetch the next page verbatim.
        next_token = data.get("@odata.nextLink")
        return messages, next_token

    async def get_message(self, provider_message_id: str) -> EmailMessage:
        # One bounded retry on a 429, when the caller asked (``_graph_read``).
        resp = await self._graph_read(
            f"/me/messages/{provider_message_id}",
            params={"$expand": "attachments"},
        )
        resp.raise_for_status()
        return self._parse_graph_message(resp.json())

    async def get_reply_to(
        self, provider_message_id: str, *,
        folder: str | None = None, message_id: str | None = None,
    ) -> list[str]:
        """The Reply-To of one message (EM-CR). Graph names it ``replyTo``,
        and the read selects nothing else. A Graph id is unique in the
        mailbox, so *folder* and *message_id* change nothing."""
        resp = await self._graph_read(
            f"/me/messages/{provider_message_id}", params={"$select": "replyTo"})
        resp.raise_for_status()
        out: list[str] = []
        for item in (resp.json() or {}).get("replyTo") or []:
            addr = str(((item or {}).get("emailAddress") or {}).get("address") or "").strip()
            if "@" in addr:
                out.append(addr)
        return out

    async def get_message_body(self, provider_message_id: str) -> EmailMessage:
        """The id and the body of a message, and no files (WS-17 EM-S1).

        :meth:`get_message` sends ``$expand=attachments``, and Graph then sends
        the bytes of each file in base64. The HTML route of the pane needs the
        body only, so this read selects ``id`` and ``body`` and expands
        nothing. Fence: ``tests/unit/test_email_html_tier.py``.
        """
        resp = await self._graph_read(
            f"/me/messages/{provider_message_id}",
            params={"$select": "id,body"},
        )
        resp.raise_for_status()
        return self._parse_graph_message(resp.json())

    async def send_message(
        self,
        to: list[str],
        subject: str,
        body_text: str,
        body_html: str | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to_message_id: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        thread_id: str | None = None,
    ) -> str:
        # ``thread_id`` (conversationId) is unused: Graph threads a reply via the
        # /reply action on ``reply_to_message_id``; a fresh sendMail can't be
        # forced into a conversation, so callers reply-thread through drafts.
        # The text counts too: it goes in the same JSON body, with no base64.
        text = len((body_html or body_text).encode()) * 3 // 4
        if attachments and (sum(len(a.get("content") or b"") for a in attachments)
                            + text > _INLINE_SEND_MAX_BYTES):
            return await self._send_through_draft(
                to=to, subject=subject, body_text=body_text,
                body_html=body_html, cc=cc, bcc=bcc,
                reply_to_message_id=reply_to_message_id,
                attachments=attachments)
        client = await self._get_client()

        message: dict[str, Any] = {
            "subject": subject,
            "body": {
                "contentType": "html" if body_html else "text",
                "content": body_html or body_text,
            },
            "toRecipients": [{"emailAddress": {"address": addr}} for addr in to],
        }
        if cc:
            message["ccRecipients"] = [
                {"emailAddress": {"address": addr}} for addr in cc
            ]
        if bcc:
            message["bccRecipients"] = [
                {"emailAddress": {"address": addr}} for addr in bcc
            ]
        if attachments:
            import base64 as _b64  # noqa: PLC0415
            # Inline file attachments (base64), for small files only. Larger
            # files left through ``_send_through_draft`` above.
            message["attachments"] = [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": att.get("filename", "attachment"),
                    "contentType": att.get(
                        "mime_type", "application/octet-stream"),
                    "contentBytes": _b64.b64encode(att.get("content") or b"").decode(),
                }
                for att in attachments
            ]

        if reply_to_message_id:
            # Send as reply
            resp = await client.post(
                f"/me/messages/{reply_to_message_id}/reply",
                json={"message": message},
            )
        else:
            resp = await client.post("/me/sendMail", json={"message": message})

        if _graph_too_large(resp):
            raise OutlookMailTooLarge(
                sum(len(a.get("content") or b"") for a in attachments or []), None)
        resp.raise_for_status()
        return "sent"  # Graph API doesn't return the sent message ID

    async def _send_through_draft(
        self, *, to: list[str], subject: str, body_text: str,
        body_html: str | None, cc: list[str] | None, bcc: list[str] | None,
        reply_to_message_id: str | None,
        attachments: list[dict[str, Any]] | None,
    ) -> str:
        """Send a mail whose files are too large for one JSON body (task 7265).

        Graph takes a large file only on a draft, through an upload session.
        So this makes a draft, adds the files and sends it. ``create_draft``
        deletes its draft when a step fails. When Graph REFUSES the send, the
        draft goes too, because the caller still has the whole mail. After a
        send with no answer the draft stays, because the mail may have gone.

        The steps before the send have :data:`_PREPARE_SEND_MAX_S` in all. So
        the send never starts after the Next proxy gave up, and a member who
        tries again does not send the mail twice."""
        left = self.send_time_left(_PREPARE_SEND_MAX_S + 30) - 30
        if left <= 0:
            raise ProviderTooSlow
        try:
            async with asyncio.timeout(left):
                draft_id = await self.create_draft(
                    to=to, subject=subject, body_text=body_text, body_html=body_html,
                    reply_to_message_id=reply_to_message_id, attachments=attachments,
                    cc=cc or None, bcc=bcc or None, exact_to=True)
                if reply_to_message_id and subject:
                    # ``createReply`` writes its own subject.
                    try:
                        await self.update_draft(draft_id, subject=subject)
                    except BaseException:
                        await self._delete_new_draft(await self._get_client(), draft_id)
                        raise
        except (TimeoutError, ProviderDidNotAnswer):
            # Nothing was sent, and the words of this error say so.
            raise ProviderAttachmentFailed(_file_name((attachments or [{}])[0])) from None
        try:
            await self.send_draft(draft_id)
        except (OutlookMailTooLarge, httpx.HTTPStatusError,
                httpx.ConnectError, httpx.ConnectTimeout) as exc:
            if not (isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code >= 500):
                await self._delete_new_draft(await self._get_client(), draft_id)
            raise
        return "sent"

    #: Graph forwards a message with its files at the server, at any size.
    forwards_natively = True

    async def forward_message(
        self,
        provider_message_id: str,
        to: list[str],
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        comment: str = "",
        subject: str | None = None,
    ) -> str | None:
        """Forward a message with Graph's own ``POST /me/messages/{id}/forward``.

        Graph copies every file of the original into the forward at the
        server, so a forward of any size sends no file through Metorite and
        meets no limit of a JSON body (``email_app_master_plan.md`` §15).

        The recipients ride in the ``message`` parameter, whose writable
        properties include ``ccRecipients`` and ``bccRecipients``. That is the
        shape Graph documents for a forward with more than ``toRecipients``.
        ``comment`` goes above the forwarded mail. Graph answers 202 with no
        body, so there is no id of the sent mail.
        """
        message: dict[str, Any] = {"toRecipients": self._recipient_list(to)}
        if cc:
            message["ccRecipients"] = self._recipient_list(cc)
        if bcc:
            message["bccRecipients"] = self._recipient_list(bcc)
        if subject:
            message["subject"] = subject
        resp = await self._graph_send(
            "POST", f"/me/messages/{provider_message_id}/forward",
            json={"comment": comment or "", "message": message},
        )
        if _graph_too_large(resp):
            raise OutlookMailTooLarge(0, None)
        resp.raise_for_status()
        return None

    @staticmethod
    def _recipient_list(addrs: list[str] | None) -> list[dict[str, Any]]:
        return [{"emailAddress": {"address": a}} for a in (addrs or []) if a]

    async def create_draft(
        self,
        to: list[str],
        subject: str,
        body_text: str,
        body_html: str | None = None,
        reply_to_message_id: str | None = None,
        thread_id: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        *,
        exact_to: bool = False,
    ) -> str:
        """Create an Outlook draft. For replies, use createReply (keeps threading)
        then set the body; otherwise create a standalone draft message. File
        attachments are added to the draft via the Graph attachments endpoint.

        ``createReply`` sets the To of a reply to the sender (or the Reply-To)
        only. With ``exact_to``, the PATCH of the reply also writes ``to``, so
        a reply-all draft keeps each address that the member gave (WS-17
        EM-T10 item 6, C8). The default keeps the To of ``createReply``."""
        client = await self._get_client()
        body_block = {
            "contentType": "html" if body_html else "text",
            "content": body_html or body_text,
        }
        # Cc/Bcc live ON the draft so they survive a reopen/edit (Graph stores
        # ccRecipients/bccRecipients on the message). Only set when provided, so
        # createReply's prefilled recipients aren't wiped by an empty list.
        recipients: dict[str, Any] = {}
        if cc is not None:
            recipients["ccRecipients"] = self._recipient_list(cc)
        if bcc is not None:
            recipients["bccRecipients"] = self._recipient_list(bcc)
        if reply_to_message_id:
            resp = await client.post(
                f"/me/messages/{reply_to_message_id}/createReply"
            )
            resp.raise_for_status()
            draft_id = resp.json().get("id", "")
            self._require_new_draft_id(draft_id, attachments)
            reply_to: dict[str, Any] = (
                {"toRecipients": self._recipient_list(to)} if exact_to else {}
            )
            try:
                patch = await client.patch(
                    f"/me/messages/{draft_id}",
                    json={"body": body_block, **reply_to, **recipients},
                )
                patch.raise_for_status()
            except BaseException:
                # The caller gets no id, so nobody could find this draft again.
                await self._delete_new_draft(client, draft_id)
                raise
            await self._attach_to_new_draft(client, draft_id, attachments)
            return draft_id
        message: dict[str, Any] = {
            "subject": subject,
            "body": body_block,
            "toRecipients": self._recipient_list(to),
            **recipients,
        }
        resp = await client.post("/me/messages", json=message)
        resp.raise_for_status()
        draft_id = resp.json().get("id", "")
        self._require_new_draft_id(draft_id, attachments)
        await self._attach_to_new_draft(client, draft_id, attachments)
        return draft_id

    @staticmethod
    def _require_new_draft_id(
        draft_id: str, attachments: list[dict[str, Any]] | None,
    ) -> None:
        """Raise before any file when Graph gave a new draft no id (EM-T9 item 10).

        With no id, a file has no draft to go to, and no draft to delete. A
        draft with no file keeps the old behaviour, byte for byte."""
        if attachments and not draft_id:
            raise ProviderAttachmentFailed(_file_name(attachments[0]))

    @staticmethod
    async def _attach_to_new_draft(
        client: httpx.AsyncClient, draft_id: str,
        attachments: list[dict[str, Any]] | None,
    ) -> None:
        """Add the files to a draft that ``create_draft`` made, or delete it.

        WS-17 EM-T9 item 9 (B3). A failed file deletes the NEW draft before the
        error raises, so Outlook keeps no draft without the file of the member.
        Only ``create_draft`` calls this. ``update_draft`` holds a draft that
        the member already has, so it keeps that draft, and the delete never
        goes into ``_attach_files``. A failed DELETE is dropped, and the first
        error raises. The DELETE moves the draft to Deleted Items (known limit
        EM-T9-f7)."""
        try:
            await OutlookProvider._attach_files(client, draft_id, attachments)
        except BaseException:  # a time limit cancels, and the draft goes too
            await OutlookProvider._delete_new_draft(client, draft_id)
            raise

    @staticmethod
    async def _delete_new_draft(client: httpx.AsyncClient, draft_id: str) -> None:
        """Delete a draft that this provider made. A failure is logged only,
        because the caller raises the first error."""
        try:
            gone = await client.delete(f"/me/messages/{draft_id}")
            status = _answer_status(gone)
            if not _is_2xx(status):
                logger.warning("outlook.new_draft_delete_failed reason=%s",
                               status)
        except Exception as exc:  # the first error raises
            logger.warning("outlook.new_draft_delete_failed reason=%s",
                           type(exc).__name__)

    async def update_draft(
        self,
        draft_id: str,
        to: list[str] | None = None,
        subject: str | None = None,
        body_text: str | None = None,
        body_html: str | None = None,
        thread_id: str | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> str:
        """Update an existing Outlook draft in place (PATCH /me/messages/{id}).

        Only the supplied fields are changed. Returns the (unchanged) draft id so
        callers can keep tracking the same provider message — this is what lets
        the editor save repeatedly without spawning duplicate drafts.

        ``thread_id`` is ignored: a Graph reply-draft (createReply) keeps its
        conversation across a PATCH, so threading needs no re-assertion.

        ``attachments`` are POSTed to the draft's attachments collection (the same
        endpoint ``create_draft`` uses). Callers supply them once, at the pre-send
        save, so this doesn't re-upload on every keystroke auto-save. A save
        that stopped can have left some of them on the draft, so this adds only
        the files that the draft does not hold (:meth:`_not_on_draft`).
        """
        client = await self._get_client()
        patch: dict[str, Any] = {}
        if body_text is not None or body_html is not None:
            patch["body"] = {
                "contentType": "html" if body_html else "text",
                "content": body_html if body_html is not None else (body_text or ""),
            }
        if subject is not None:
            patch["subject"] = subject
        if to is not None:
            patch["toRecipients"] = self._recipient_list(to)
        if cc is not None:
            patch["ccRecipients"] = self._recipient_list(cc)
        if bcc is not None:
            patch["bccRecipients"] = self._recipient_list(bcc)
        if patch:
            resp = await client.patch(f"/me/messages/{draft_id}", json=patch)
            resp.raise_for_status()
        if attachments:
            attachments = await self._not_on_draft(client, draft_id, attachments)
        await self._attach_files(client, draft_id, attachments)
        return draft_id

    @staticmethod
    async def _not_on_draft(
        client: httpx.AsyncClient, draft_id: str,
        attachments: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """The files of *attachments* that the draft does not hold (task 7315).

        A save adds its files one at a time. One that stops keeps the files
        that landed, also one that landed after the time limit, and the
        composer then sends every file again. So a file is not added when the
        draft holds a file of the same name with the same bytes. Each file of
        the draft answers for one file only, so two equal files stay two. An
        inline picture answers for none. Nothing is deleted.

        A read that fails raises, because a blind add could double a file.

        Known limits: a file that Graph takes AFTER this read, from a request
        that timed out, goes up two times. A member who adds, to a draft that
        holds it, one more file of the same name and bytes gets no second
        copy."""
        held: dict[str, list[tuple[str, Any]]] = {}
        url: str | None = f"/me/messages/{draft_id}/attachments"
        params: dict[str, str] | None = {"$select": "id,name,isInline,size"}
        while url:
            body = await OutlookProvider._read_draft_files(
                client, url, attachments[0], params=params)
            page = _json_or_none(body)
            if not isinstance(page, dict):
                raise ProviderAttachmentFailed(_file_name(attachments[0]))
            for row in page.get("value") or []:
                kind = str(row.get("@odata.type") or "")
                if row.get("isInline") or (kind and not kind.endswith("fileAttachment")):
                    continue
                held.setdefault(str(row.get("name")), []).append(
                    (str(row.get("id")), row.get("size")))
            # The next link of Graph holds the query already.
            url, params = page.get("@odata.nextLink"), None

        read: dict[str, bytes] = {}
        missing: list[dict[str, Any]] = []
        for att in attachments:
            rows = held.get(att.get("filename", "attachment")) or []
            content = att.get("content")
            for row in rows:
                att_id, size = row
                if not _size_can_be(size, content):
                    continue
                if att_id not in read:
                    resp = await OutlookProvider._read_draft_files(
                        client,
                        f"/me/messages/{draft_id}/attachments/{att_id}/$value", att)
                    read[att_id] = resp.content
                if read[att_id] == content:
                    rows.remove(row)
                    break
            else:
                missing.append(att)
        return missing

    @staticmethod
    async def _read_draft_files(
        client: httpx.AsyncClient, url: str, att: dict[str, Any],
        *, params: dict[str, str] | None = None,
    ) -> httpx.Response:
        """One GET of :meth:`_not_on_draft`. A failure names the file *att*."""
        reason: str | None = None
        try:
            resp = await client.get(url, params=params)
        except Exception as exc:  # each failure is a failed file
            reason = type(exc).__name__
        else:
            status = _answer_status(resp)
            if not _is_2xx(status):
                reason = str(status)
        if reason is not None:
            _log_attachment_failure("list", reason, 0)
            raise ProviderAttachmentFailed(_file_name(att))
        return resp

    async def send_draft(self, draft_id: str) -> str | None:
        """Send an existing draft natively (POST /me/messages/{id}/send).

        Graph moves the message Drafts → Sent itself (no leftover draft, no
        duplicate). Returns None — Graph's send endpoint yields no message id.
        """
        client = await self._get_client()
        resp = await client.post(f"/me/messages/{draft_id}/send")
        if _graph_too_large(resp):
            raise OutlookMailTooLarge(0, None)
        resp.raise_for_status()
        return None

    async def get_draft_recipients(self, draft_id: str) -> dict[str, list[str]]:
        """The To, Cc and Bcc of a Graph draft, read with one ``$select``.

        WS-17 EM-T13b-1 review round 2. A reply draft holds the To that
        ``createReply`` set, which is the Reply-To of the mail."""
        client = await self._get_client()
        resp = await client.get(
            f"/me/messages/{draft_id}",
            params={"$select": "toRecipients,ccRecipients,bccRecipients"},
        )
        resp.raise_for_status()
        raw = resp.json() or {}
        return {
            key: [
                str((r.get("emailAddress") or {}).get("address") or "")
                for r in (raw.get(f"{key}Recipients") or [])
                if (r.get("emailAddress") or {}).get("address")
            ]
            for key in ("to", "cc", "bcc")
        }

    @staticmethod
    async def _attach_files(
        client: httpx.AsyncClient, draft_id: str,
        attachments: list[dict[str, Any]] | None,
    ) -> None:
        """Add each file to a Graph draft, or raise (WS-17 EM-T9).

        A file under 3,000,000 bytes goes in one POST to the ``attachments``
        collection, as before (item 1). A larger file goes through an upload
        session (item 2). A session that Graph refuses for the minimum size
        falls back to one POST (item 3). A file of 0 bytes goes in one POST,
        and a file with no bytes raises (item 12).

        Each failure raises :class:`ProviderAttachmentFailed` with the name of
        the file, so a mail never goes out without a file of the member. A
        refusal for the size raises :class:`OutlookMailTooLarge`. Before
        EM-T9 this dropped each failure with ``continue``, and a file of 3 MB
        or more was lost with no error.

        This never deletes the draft. ``update_draft`` shares it with a draft
        that the member already has (B3)."""
        for att in attachments or []:
            content = att.get("content")
            if not isinstance(content, (bytes, bytearray)):
                raise ProviderAttachmentFailed(_file_name(att))
            content = bytes(content)
            if (len(content) >= _UPLOAD_SESSION_MIN_BYTES
                    and await _upload_file(client, draft_id, att, content)):
                continue
            await _post_file(client, draft_id, att, content)

    # ── Change-notification subscriptions (push) ─────────────────────────────

    async def create_subscription(
        self,
        notification_url: str,
        client_state: str,
        resource: str = "/me/mailFolders('inbox')/messages",
        minutes: int = 4000,
    ) -> dict[str, Any]:
        """Create a Graph change-notification subscription for new inbox mail.

        Graph validates ``notification_url`` synchronously (it POSTs a
        validationToken that the endpoint must echo within 10s). Mail
        subscriptions live at most ~4230 min, so callers must renew.
        """
        from datetime import datetime, timedelta, timezone  # noqa: PLC0415
        exp = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
        body = {
            "changeType": "created",
            "notificationUrl": notification_url,
            "resource": resource,
            "expirationDateTime": exp,
            "clientState": client_state,
        }
        client = await self._get_client()
        resp = await client.post("/subscriptions", json=body)
        resp.raise_for_status()
        return resp.json()

    async def renew_subscription(
        self,
        subscription_id: str,
        minutes: int = 4000,
        notification_url: str | None = None,
    ) -> dict[str, Any]:
        """Extend a subscription's expiry, and optionally move its URL.

        Graph v1.0 accepts ``notificationUrl`` in the same PATCH. It validates
        the new URL with a ``validationToken`` first. EM-T1a passes the signed
        URL on every renewal, so a subscription made before EM-T1a gets one.
        """
        from datetime import datetime, timedelta, timezone  # noqa: PLC0415
        exp = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
        body: dict[str, Any] = {"expirationDateTime": exp}
        if notification_url:
            body["notificationUrl"] = notification_url
        client = await self._get_client()
        resp = await client.patch(
            f"/subscriptions/{subscription_id}",
            json=body,
        )
        resp.raise_for_status()
        return resp.json()

    async def delete_subscription(self, subscription_id: str) -> int:
        """Delete a subscription, and return the HTTP status that Graph sent.

        Graph sends 204 when it deletes the subscription and 404 when the
        subscription is already gone. The caller decides what each status
        means. A transport error, or a failed token refresh, raises (WS-17
        EM-T4f). This method used to swallow every error and read no status,
        so a disconnect could not tell a 403 from a 204.
        """
        client = await self._get_client()
        resp = await client.delete(f"/subscriptions/{subscription_id}")
        return resp.status_code

    async def modify_message(
        self,
        provider_message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> None:
        client = await self._get_client()
        patch: dict[str, Any] = {}

        if add_labels:
            if "READ" in add_labels:
                patch["isRead"] = True
            if "UNREAD" in add_labels:
                patch["isRead"] = False
            if "FLAGGED" in add_labels:
                patch["flag"] = {"flagStatus": "flagged"}
        if remove_labels:
            if "UNREAD" in remove_labels:
                patch["isRead"] = True

        if patch:
            resp = await self._retry_on_412(
                lambda: client.patch(
                    f"/me/messages/{provider_message_id}", json=patch,
                )
            )
            resp.raise_for_status()

    async def trash_message(self, provider_message_id: str) -> str | None:
        # Graph "delete" moves the item to Deleted Items (soft delete), which is
        # what we want for a trash action. /move re-keys the message, so return
        # the new id for the caller to persist.
        return await self.move_to_folder(provider_message_id, "trash")

    # Canonical folder key → Graph well-known folder name for moves.
    _MOVE_TARGETS = {
        "inbox": "inbox",
        "archive": "archive",
        "trash": "deleteditems",
        "drafts": "drafts",
        "junk": "junkemail",
        "sent": "sentitems",
    }

    async def apply_flags(
        self,
        provider_message_id: str,
        *,
        is_read: bool | None = None,
        is_starred: bool | None = None,
        is_flagged: bool | None = None,
    ) -> None:
        """PATCH read state / flag on the Graph message.

        Outlook has no "star" concept, so ``is_starred`` is ignored (the star is
        kept as a local-only marker in Metorite).
        """
        patch: dict[str, Any] = {}
        if is_read is not None:
            patch["isRead"] = is_read
        if is_flagged is not None:
            patch["flag"] = {"flagStatus": "flagged" if is_flagged else "notFlagged"}
        if patch:
            client = await self._get_client()
            resp = await self._retry_on_412(
                lambda: client.patch(
                    f"/me/messages/{provider_message_id}", json=patch,
                )
            )
            resp.raise_for_status()

    async def move_to_folder(
        self, provider_message_id: str, folder: str
    ) -> str | None:
        # Well-known system folders use their Graph well-known name; any other
        # name is treated as a user folder and created on demand (inbox-zero
        # parity — promo/automation rules file into same-named folders).
        target = self._MOVE_TARGETS.get((folder or "").lower())
        from_cache = False
        if not target:
            from_cache = bool(
                self._cached_folder_id((folder or "").strip().lower()))
            target = await self._get_or_create_folder_id(folder)
        if not target:
            return None
        client = await self._get_client()
        resp = await client.post(
            f"/me/messages/{provider_message_id}/move",
            json={"destinationId": target},
        )
        if resp.status_code == 404 and from_cache:
            # The cached folder may be gone. Drop it and resolve again once.
            self._forget_folder_id((folder or "").strip().lower())
            fresh = await self._get_or_create_folder_id(folder)
            if fresh and fresh != target:
                resp = await client.post(
                    f"/me/messages/{provider_message_id}/move",
                    json={"destinationId": fresh},
                )
        resp.raise_for_status()
        # Graph /move creates the message in the destination folder with a NEW
        # id; the old id is no longer valid. Return it so the caller can re-key
        # the stored provider_message_id (otherwise follow-up actions 404 until
        # the next full sync).
        try:
            return resp.json().get("id")
        except Exception:  # noqa: BLE001
            return None

    async def create_filter(
        self,
        *,
        from_email: str,
        archive: bool = True,
        label: str | None = None,
    ) -> str | None:
        """Create an Inbox message rule so future mail from ``from_email`` is
        moved to Archive (and optionally categorized) at the provider.

        Consumer (MSA) accounts or a missing ``MailboxSettings.ReadWrite`` scope
        make ``/messageRules`` 403/404 — degrade to ``None`` so the server-side
        AUTO_ARCHIVED sweep keeps handling future mail."""
        if not from_email:
            return None
        actions: dict[str, Any] = {}
        if archive:
            actions["moveToFolder"] = self._MOVE_TARGETS.get("archive", "archive")
        if label:
            await self._ensure_categories([label])
            actions["assignCategories"] = [label]
        if not actions:
            return None
        actions["stopProcessingRules"] = True
        body = {
            "displayName": f"Auto-archive {from_email}"[:255],
            "sequence": 1,
            "isEnabled": True,
            "conditions": {
                "fromAddresses": [{"emailAddress": {"address": from_email}}]
            },
            "actions": actions,
        }
        client = await self._get_client()
        resp = await client.post("/me/mailFolders/inbox/messageRules", json=body)
        if resp.status_code in (403, 404):
            return None
        resp.raise_for_status()
        return resp.json().get("id")

    async def delete_filter(self, filter_id: str) -> None:
        """Delete an Inbox message rule (e.g. when a sender is re-approved)."""
        if not filter_id:
            return
        client = await self._get_client()
        resp = await client.delete(
            f"/me/mailFolders/inbox/messageRules/{filter_id}"
        )
        if resp.status_code not in (200, 204, 403, 404):
            resp.raise_for_status()

    async def list_filters(self) -> list[dict[str, Any]]:
        """Read the Inbox message rules for display in the app's rules screen.

        Same scope caveat as ``create_filter``: consumer (MSA) accounts or a
        missing ``MailboxSettings.ReadWrite`` scope make ``/messageRules``
        403/404 — degrade to an empty list rather than failing the caller."""
        client = await self._get_client()
        resp = await client.get("/me/mailFolders/inbox/messageRules")
        if resp.status_code in (403, 404):
            return []
        resp.raise_for_status()
        out: list[dict[str, Any]] = []
        for r in resp.json().get("value", []):
            conds = r.get("conditions") or {}
            froms = [
                (a.get("emailAddress") or {}).get("address", "")
                for a in conds.get("fromAddresses") or []
            ]
            summary: list[str] = []
            for phrase in conds.get("subjectContains") or []:
                summary.append(f"subject contains “{phrase}”")
            for phrase in conds.get("senderContains") or []:
                summary.append(f"sender contains “{phrase}”")
            acts = r.get("actions") or {}
            if acts.get("moveToFolder"):
                summary.append("move to folder")
            if acts.get("delete"):
                summary.append("delete")
            if acts.get("assignCategories"):
                summary.append(
                    "label: " + ", ".join(acts["assignCategories"]))
            if acts.get("forwardTo"):
                summary.append("forward")
            if acts.get("markAsRead"):
                summary.append("mark read")
            if acts.get("markImportance"):
                summary.append(f"importance: {acts['markImportance']}")
            out.append({
                "id": r.get("id", ""),
                "name": r.get("displayName", ""),
                "enabled": bool(r.get("isEnabled", True)),
                "from_addresses": [f for f in froms if f],
                "summary": summary,
            })
        return out

    # ── Labels (Outlook categories) ──────────────────────────────────────

    async def list_labels(self) -> list[dict[str, str | None]]:
        """Outlook master categories as ``{name, color}`` dicts.

        ``color`` is the category's preset token ('preset0'..'preset24'), which
        is already our canonical colour id.  Personal/consumer (MSA) accounts
        don't expose ``/me/outlook/masterCategories`` (HTTP 403), so treat that
        as "no master categories" rather than an error — the caller degrades to
        the standard category set and categories can still be applied.
        """
        from .label_colors import is_preset
        client = await self._get_client()
        resp = await client.get("/me/outlook/masterCategories")
        if resp.status_code in (403, 404):
            return []
        resp.raise_for_status()
        out: list[dict[str, str | None]] = []
        for c in resp.json().get("value", []):
            name = c.get("displayName")
            if not name:
                continue
            color = c.get("color")
            out.append({"name": name, "color": color if is_preset(color) else None})
        return sorted(out, key=lambda x: (x["name"] or "").lower())

    async def labels_listed_now(self, label_ids: set[str]) -> dict[str, str]:
        """See the base, over the master categories. ``{}`` when Graph refused
        the list (403 on some personal accounts) or did not answer."""
        try:
            client = await self._get_client()
            resp = await client.get("/me/outlook/masterCategories")
            resp.raise_for_status()
            listed = {(c.get("displayName") or "").lower()
                      for c in resp.json()["value"]}
            return {name: name for name in label_ids if name.lower() in listed}
        except Exception as exc:
            logger.warning("outlook.category_list_failed error=%s",
                           type(exc).__name__)
            return {}

    async def _ensure_categories(self, names: list[str]) -> None:
        """Create any missing Outlook master categories so an applied category is
        a real, coloured category (matches Gmail's label-on-apply behaviour).

        Uses the per-instance cache: when every requested category already
        exists (the common case once the mailbox is warm) this makes NO Graph
        call at all — the saving that turns the 3-call apply into 2."""
        names = [n for n in names if n]
        if not names:
            return
        existing = await self._master_category_names()
        missing = [n for n in names if n.lower() not in existing]
        if not missing:
            return  # all present — no Graph round-trip
        client = await self._get_client()
        from .label_colors import preset_for_name
        for name in missing:
            # Stable colour from the name so the same category is consistent.
            color = preset_for_name(name)
            try:
                await client.post(
                    "/me/outlook/masterCategories",
                    json={"displayName": name, "color": color},
                )
                existing.add(name.lower())  # keep the cache current
            except Exception:  # noqa: BLE001
                pass  # best-effort — applying the category still works

    async def set_label_color(self, name: str, color: str) -> None:
        """Set an Outlook master category's colour (creating it if needed).

        Categories are identified by id; we look up the id by displayName, then
        PATCH the colour (or POST a new category when it doesn't exist yet)."""
        from .label_colors import is_preset
        if not name or not is_preset(color):
            return
        client = await self._get_client()
        try:
            resp = await client.get("/me/outlook/masterCategories")
            if resp.status_code in (403, 404):
                return  # MSA / missing scope — categories aren't manageable
            resp.raise_for_status()
            cat_id = next(
                (
                    c.get("id")
                    for c in resp.json().get("value", [])
                    if (c.get("displayName") or "").lower() == name.lower()
                ),
                None,
            )
        except Exception:  # noqa: BLE001
            cat_id = None
        if cat_id:
            await client.patch(
                f"/me/outlook/masterCategories/{cat_id}",
                json={"color": color},
            )
        else:
            await client.post(
                "/me/outlook/masterCategories",
                json={"displayName": name, "color": color},
            )
            # Keep the per-instance cache consistent so a following apply doesn't
            # try to re-create the category it just made.
            if self._master_categories is not None:
                self._master_categories.add(name.lower())

    async def set_labels(
        self,
        provider_message_id: str,
        add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> None:
        """Add/remove categories on a message (categories are plain names).

        Missing categories are first created in the account's master category
        list so they show up as real, coloured Outlook categories."""
        await self._ensure_categories(add or [])

        async def attempt() -> httpx.Response:
            # A retry after a 412 reads the categories again.
            resp = await self._graph_send(
                "GET", f"/me/messages/{provider_message_id}",
                params={"$select": "categories"},
            )
            resp.raise_for_status()
            current: list[str] = list(resp.json().get("categories", []) or [])
            for name in add or []:
                if name not in current:
                    current.append(name)
            for name in remove or []:
                if name in current:
                    current.remove(name)
            return await self._graph_send(
                "PATCH", f"/me/messages/{provider_message_id}",
                json={"categories": current},
            )

        patch = await self._retry_on_412(attempt)
        patch.raise_for_status()

    async def message_labels(self, provider_message_id: str) -> set[str] | None:
        """See the base. ⚠️ Graph gives a moved message a new id, so None can
        also mean that it moved (:attr:`REKEYS_MESSAGE_IDS`)."""
        resp = await self._graph_send(
            "GET", f"/me/messages/{provider_message_id}",
            params={"$select": "categories"})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return set(resp.json().get("categories") or [])

    # Recurring polls stay shallow (newest pages only) — cheap and enough to
    # catch new mail + recent inbound changes. The one-time deep initial sync
    # pages until the $filter(since) window is exhausted, capped for safety.
    RECURRING_SYNC_MAX_PAGES = 2
    DEEP_SYNC_MAX_PAGES = 200  # ~20k/folder ceiling; since-filter normally exhausts first
    #: The pages of one folder in an import (EM-T6b fix round 1). The merge
    #: holds one page for each folder, so memory does not bound it. The cap
    #: only guards against a server that never ends a folder.
    IMPORT_MAX_PAGES = 5000
    #: The delta pages of one folder that one poll reads (EM-T4d item 13). A
    #: seed round for a mailbox of 6 months can need more than 100 Graph
    #: calls, and the poll holds the mailbox lock. A folder at the cap stores
    #: its ``@odata.nextLink`` and goes on at the next poll.
    DELTA_MAX_PAGES = 20
    #: The import of Outlook reads every swept folder, so the deep sync of a
    #: member act may reconcile deletions from it (EM-T6b fix round 1).
    import_full_snapshot = True

    async def _page_with_retry(
        self, **kwargs: Any,
    ) -> tuple[list[EmailMessage], str | None]:
        """One page of ``list_messages``. A 429, 503 or 504 waits for
        ``Retry-After``, bounded as in ``_graph_send``, and tries once more.
        Any other failure raises at once."""
        try:
            return await self.list_messages(**kwargs)
        except Exception as exc:
            if _status(exc) not in _RETRY_STATUSES:
                raise
            await asyncio.sleep(_retry_after(exc))
        return await self.list_messages(**kwargs)

    async def _sweep_folder(
        self,
        folder: str,
        max_results: int,
        canonical_override: str | None = None,
        *,
        max_pages: int | None = None,
        since: datetime | None = None,
        catch_up: datetime | None = None,
    ) -> list[EmailMessage]:
        """Page a single folder (newest-first), following ``@odata.nextLink``.

        ``max_pages`` bounds the number of pages. ``since`` adds a server-side
        receivedDateTime floor, so a sweep stops at the import floor of the
        mailbox (EM-T6a).

        ``catch_up`` is the watermark after a pause (EM-T6b item 9). After
        ``max_pages``, the sweep reads one more page while the oldest message
        of the last page is newer than it. ``DEEP_SYNC_MAX_PAGES`` caps the
        pages, and ``since`` still binds each page.

        Each page tries once more on 429, 503 and 504. A page that fails
        after the sweep read a page newer than the watermark raises
        ``CatchUpIncomplete`` with the pages already read. The cycle writes
        them and keeps its watermark. A first page that fails raises, and
        ``sync_messages`` decides by ``_skips_folder`` (fix round 4).
        """
        out: list[EmailMessage] = []
        token: str | None = None
        pages = max_pages or self.RECURRING_SYNC_MAX_PAGES
        cap = pages if catch_up is None else max(pages, self.DEEP_SYNC_MAX_PAGES)
        short = False
        for read in range(1, cap + 1):
            try:
                msgs, token = await self._page_with_retry(
                    folder=folder,
                    max_results=max_results,
                    page_token=token,
                    canonical_override=canonical_override,
                    since=since,
                )
            except Exception as exc:
                if short:
                    raise CatchUpIncomplete(
                        f"the sweep of {folder} failed on page {read}, before "
                        "the catch-up watermark", out) from exc
                raise
            out.extend(msgs)
            short = _newer_than(msgs, catch_up)
            if not token:
                break
            if read >= pages and not short:
                break
            if short and read == cap and catch_up is not None:
                # A named limit (EM-T6i): the older mail of the pause stays
                # out, because the next cycle has no resume point.
                logger.warning(
                    "outlook.catch_up_capped folder=%s count=%d",
                    folder if folder in SWEEP_SYSTEM_FOLDERS else "user",
                    len(out))
        return out

    async def _user_sweep_folder_list(self) -> tuple[list[tuple[str, str]], bool]:
        """The user folders of a full sweep, and True when the folder list
        answered.

        Each item is (folder id, canonical name). Each Outlook message lives
        in exactly one folder, so storing folder=canonical(displayName) is
        unambiguous and makes the user's own folders openable in the UI. A
        folder whose canonical name is a system folder is skipped, because
        the sweep reads it by its well-known name. A failed folder list
        gives no user folder and False, so the delta keeps the link of each
        user folder (EM-T4d item 9). A list that skipped a failed
        ``childFolders`` read gives the folders it has and False, so the
        delta keeps the links of the folders it left out (review round 1
        F2). The sweep reads only the folders, so its result stays the same.
        """
        self._folder_list_error = None
        try:
            folders = await self._folders_with_retry()
        except Exception as exc:
            self._folder_list_error = exc
            return [], False
        system = [canonical_folder(f.name) for f in folders if f.type == "system"]
        self._folders_not_read = {n for n in system if system.count(n) > 1}
        out: list[tuple[str, str]] = []
        for f in folders:
            if f.type == "system":
                continue
            canon = canonical_folder(f.name)
            if canon in _CORE_CANONICAL:
                self._folders_not_read.add(canon)
                continue
            out.append((f.provider_folder_id, canon))
        return out, not self._folder_list_partial

    async def _wait_in_a_sync(self, exc: BaseException) -> None:
        """The wait before the second read of a throttled subtree, inside the
        budget of this list."""
        if self._list_wait_left > 0 and _status(exc) in _RETRY_STATUSES:
            wait = min(_retry_after(exc), self._list_wait_left)
            self._list_wait_left -= wait
            await asyncio.sleep(wait)

    async def _folders_with_retry(self) -> list[EmailFolder]:
        """``list_folders``, with the one more try of ``_page_with_retry``."""
        self._list_wait_left = _LIST_WAIT_SECS
        try:
            try:
                return await self.list_folders()
            except Exception as exc:
                if _status(exc) not in _RETRY_STATUSES:
                    raise
                await self._wait_in_a_sync(exc)
            return await self.list_folders()
        finally:
            self._list_wait_left = 0.0

    def _folders_missing(self) -> bool:
        """True when the last ``_user_sweep_folder_list`` left out a folder
        that a later read can give (task 6952).

        A failed list leaves out each user folder. A ``childFolders`` read
        that failed leaves out a subtree, but a 403 or a 404 there skips it
        with no harm, as ``_skips_folder`` does for one folder."""
        return self._folder_list_error is not None or any(
            status not in _ABSENT_STATUSES
            for status in self._folder_list_failures)

    def _missing_statuses(self) -> list[int | None]:
        """The statuses behind ``_folders_missing``, for the log."""
        if self._folder_list_error is not None:
            return [_status(self._folder_list_error)]
        return list(self._folder_list_failures)

    async def _user_sweep_folders(self) -> list[tuple[str, str]]:
        """The user folders of an import: (folder id, canonical name).

        A list with a folder missing raises (task 6952). Else the import
        ends as done without that folder, and nothing reads it later. The
        next cycle resumes the import, and a member act shows the error.

        A folder that never answers must not stop the import for good. After
        ``CATCH_UP_MAX_MISSES`` such cycles, ``take_short_folder_list`` is
        true, and the import reads the folders that the list gave. It is never
        true for the read of a Hard resync (``scheduler._waits_for_folders``),
        because the mail of the missing folder is deleted (EM-T6h)."""
        folders, _ = await self._user_sweep_folder_list()
        if self._folders_missing() and self.take_short_folder_list:
            logger.warning("outlook.import_folders_missing statuses=%s",
                           self._missing_statuses())
        elif self._folders_missing():
            # The status only: an error text can hold a name.
            logger.warning("outlook.import_folder_list_failed statuses=%s",
                           self._missing_statuses())
            raise RuntimeError(FOLDERS_NOT_LISTED) from self._folder_list_error
        return folders

    async def sync_messages(
        self,
        history_id: str | None = None,
        max_results: int = 100,
        deep: bool = False,
        since: datetime | None = None,
        catch_up: datetime | None = None,
        *,
        delta_shadow: bool = False,
    ) -> SyncResult:
        """The full multi-folder sweep, the one writer of each poll.

        Each poll sweeps the 6 system folders and each user folder, so
        messages land in the right folder in the UI. A deep sync pages each
        folder back to the floor. A recurring poll reads only the newest
        pages, and ``catch_up`` reads past them after a pause (EM-T6b item
        9). The floor ``since`` binds both (EM-T6a item 5).

        The sweep never reads ``history_id``. Delta stopped new mail once,
        and nobody found the cause (commits ``55bec57f`` and ``a350b578``,
        2026-06-23). So with no ``delta_shadow`` the poll makes no delta
        request and returns ``new_history_id=None``. Phase (d) writes the
        cursor through ``COALESCE``, so a stored cursor STAYS as it is.

        With ``delta_shadow`` (WS-17 EM-T4d), a shallow poll then runs the
        Graph delta of each swept folder (``_delta_shadow``). It returns the
        next cursor as ``new_history_id`` and the record as
        ``delta_report``. The delta never changes ``messages``,
        ``full_snapshot``, ``catch_up_incomplete`` or ``catch_up_folders``,
        and no ``@removed`` item becomes a ``[DELETED]`` marker.
        """
        await self._get_client()
        max_pages = self.DEEP_SYNC_MAX_PAGES if deep else self.RECURRING_SYNC_MAX_PAGES
        messages: list[EmailMessage] = []
        incomplete: list[str] = []
        # The messages of each swept folder, by the key of the sweep. The
        # delta compares its new mail against them (EM-T4d item 8).
        swept: dict[str, list[EmailMessage]] = {}

        async def _sweep(folder_key: str, canon: str | None) -> None:
            try:
                got = await self._sweep_folder(
                    folder_key, max_results, canonical_override=canon,
                    max_pages=max_pages, since=since, catch_up=catch_up,
                )
            except CatchUpIncomplete as exc:
                # Keep what the folder read, and keep the watermark: new
                # mail still lands this cycle (owner answer Q2, EM-T6b).
                got = exc.messages
                incomplete.append(canon or folder_key)
                logger.warning("sync.catch_up_incomplete folder=%s error=%s",
                               folder_key, str(exc.__cause__)[:160])
            except Exception as exc:
                # One rule with the import (fix round 4): a 403 or a 404
                # skips only Archive or a user folder. On a folder that
                # each mailbox has, it fails the cycle, and the error
                # path writes ``sync_status = 'error'``. Any other failure
                # leaves the folder unread, so the cycle keeps its
                # watermark (fix round 3).
                if _skips_folder(folder_key, canon, exc):
                    return
                if _status(exc) in _ABSENT_STATUSES:
                    raise
                incomplete.append(canon or folder_key)
                logger.warning("sync.sweep_folder_failed folder=%s status=%s",
                               folder_key, _status(exc))
                return
            messages.extend(got)
            swept[folder_key] = got

        for folder_key in SWEEP_SYSTEM_FOLDERS:
            await _sweep(folder_key, None)
        user_folders, listed = await self._user_sweep_folder_list()
        for folder_id, canon in user_folders:
            await _sweep(folder_id, canon)
        if self._folders_missing():
            # The sweep did not read these folders, so the cycle is no good
            # sync, and it keeps its watermark (task 6952).
            incomplete.append(USER_FOLDERS_NAME)
            logger.warning("sync.sweep_folder_list_failed statuses=%s",
                           self._missing_statuses())

        new_history_id: str | None = None
        report: DeltaShadowReport | None = None
        if delta_shadow and not deep:
            keys = [*SWEEP_SYSTEM_FOLDERS, *(f for f, _ in user_folders)]
            try:
                new_history_id, report = await self._delta_shadow(
                    history_id, keys, listed=listed, since=since, swept=swept)
            except Exception as exc:
                # A delta failure never changes the sync (EM-T4d item 11).
                # No new cursor, so phase (d) keeps the stored one.
                new_history_id = None
                report = DeltaShadowReport(folders=len(keys), failed=len(keys),
                                           statuses=[type(exc).__name__])

        return SyncResult(
            messages_synced=len(messages),
            messages=messages,
            new_history_id=new_history_id,
            # A full multi-folder snapshot → the gateway can reconcile
            # provider-side deletions (messages gone from every folder).
            full_snapshot=True,
            catch_up_incomplete=bool(incomplete),
            catch_up_folders=incomplete,
            delta_report=report,
        )

    async def _delta_shadow(
        self,
        raw_cursor: str | None,
        keys: list[str],
        *,
        listed: bool,
        since: datetime | None,
        swept: dict[str, list[EmailMessage]],
    ) -> tuple[str, DeltaShadowReport]:
        """The Graph delta of each swept folder, after the sweep (EM-T4d).

        It runs AFTER the sweep on purpose. A message that the sweep read
        arrived before the delta started, so a delta that works returns it.
        A message that arrives between the two reads can only add to
        ``delta_only``, never to ``sweep_only``.

        It returns the next cursor and the record. The folder set follows
        the sweep (item 9): a new user folder seeds, and a folder that the
        list no longer returns loses its link. A failed or short folder list
        (``listed`` False) keeps the link of each stored user folder that
        this poll does not read (review round 1 F2).

        A failed folder never raises (item 11). A refused link, a 410 and a
        400 of Graph drop its link (``_drops_link``), and any other failure
        keeps the stored entry. The record counts each failure and names its
        status. A refused link logs ``email.delta_link_refused`` with the
        folder and the source, and never the link. A 403 or a 404 on
        Archive or a user folder skips the folder with no count and no link,
        by the one rule of the sweep (``_skips_folder``). A mailbox with no
        Archive then logs no failure on each poll."""
        stored = parse_delta_cursor(raw_cursor)
        report = DeltaShadowReport()
        out: dict[str, dict[str, str | None]] = {}
        seen = set(keys)
        if not listed:
            out.update({k: v for k, v in stored.items()
                        if k not in SWEEP_SYSTEM_FOLDERS and k not in seen})
        user = seen - set(SWEEP_SYSTEM_FOLDERS)
        for key in keys:
            entry = stored.get(key)
            after = _cursor_time(entry.get("at")) if entry else None
            try:
                got = await self._delta_folder(key, entry, since=since, after=after)
            except Exception as exc:
                if _skips_folder(key, key if key in user else None, exc):
                    continue
                status = _status(exc)
                report.folders += 1
                report.failed += 1
                if isinstance(exc, _ForeignLink):
                    logger.warning(
                        "email.delta_link_refused folder=%s source=%s "
                        "reason=foreign_host", key, exc.source)
                    report.statuses.append("link_refused")
                else:
                    report.statuses.append(
                        str(status) if status is not None else type(exc).__name__)
                if entry is not None and not _drops_link(exc):
                    out[key] = entry
                continue
            report.folders += 1
            out[key] = got.entry
            report.removed += got.removed
            if after is None or not got.ended:
                # The first round of a folder, or a round that the page cap
                # cut: it seeds, and adds no count (item 8).
                report.seeding += 1
                continue
            sweep_new = {m.provider_message_id for m in swept.get(key, [])
                         if _new_since(m.received_at, after)}
            report.both += len(sweep_new & got.new_ids)
            report.sweep_only += len(sweep_new - got.new_ids)
            report.delta_only += len(got.new_ids - sweep_new)
        return dump_delta_cursor(out), report

    async def _delta_folder(
        self,
        key: str,
        entry: dict[str, str | None] | None,
        *,
        since: datetime | None,
        after: datetime | None,
    ) -> _DeltaRound:
        """One round of the Graph delta of the folder *key* (EM-T4d items 3,
        4 and 13).

        With a stored entry it calls the stored link as it is. With none it
        starts a seed round at ``/me/mailFolders/{key}/messages/delta``, with
        the ``$select`` of the sweep and the floor ``since``. Each request
        sends ``Prefer: odata.maxpagesize=100``, no ``$top`` and no
        ``IdType`` preference. It follows each ``@odata.nextLink`` to the
        ``@odata.deltaLink``, for at most ``DELTA_MAX_PAGES`` pages.

        A round that ends stores the delta link and the time it ended as
        ``at``. A round at the page cap stores its next link and no ``at``,
        so the next poll goes on, and the folder seeds until a round ends.
        A failed request raises, and the caller decides.

        Each link that the code did not build must be a Graph link
        (``_graph_link``, review round 1 F1). That is the stored link, each
        ``@odata.nextLink`` and the ``@odata.deltaLink``. A link that fails
        raises ``_ForeignLink`` before any request goes to it. The seed path
        is relative to the base URL of the client, so it cannot leave
        Graph."""
        client = await self._get_client()
        headers = {"Prefer": _DELTA_PREFER}
        params: dict[str, Any] | None = None
        if entry is not None:
            url: str | None = _graph_link(entry["link"], "stored")
        else:
            url = f"/me/mailFolders/{_folder_path(key)}/messages/delta"
            params = {"$select": _MESSAGE_SELECT}
            if since is not None:
                params["$filter"] = f"receivedDateTime ge {_graph_time(since)}"
        out = _DeltaRound(entry={})
        for _ in range(self.DELTA_MAX_PAGES):
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            for item in data.get("value") or []:
                if "@removed" in item:
                    out.removed += 1
                    continue
                received = self._parse_received_datetime(item.get("receivedDateTime"))
                if after is not None and item.get("id") and _new_since(received, after):
                    out.new_ids.add(str(item["id"]))
            ended = data.get("@odata.deltaLink")
            if ended:
                out.entry = {"link": _graph_link(ended, "delta"),
                             "at": datetime.now(UTC).isoformat()}
                out.ended = True
                return out
            url, params = data.get("@odata.nextLink"), None
            if not url:
                raise RuntimeError("a delta page with no next link and no delta link")
            url = _graph_link(url, "next")
        out.entry = {"link": url, "at": None}
        return out

    async def import_batches(
        self,
        since: datetime | None,
        until: datetime | None = None,
        size: int = 100,
        *,
        on_estimate: EstimateCallback | None = None,
    ) -> AsyncIterator[list[EmailMessage]]:
        """The import, newest first across every folder (EM-T6b items 2, 3).

        It opens one page stream for each folder of the full sweep. Each
        stream filters on ``receivedDateTime ge since``, and below the whole
        second after ``until`` when ``until`` is set. The merge always
        takes the newest head across the streams. It reads the next page of a
        folder only when that folder held the newest head and has no message
        left. So a stop part way keeps the newest mail of every folder. Each
        stream pages by time, not by offset (``_FolderStream``).

        A 403 or a 404 on the first page skips only Archive or a user folder
        (``_skips_folder``, fix round 4), and the log names the folder and the
        status. A 403 or a 404 on any other system folder raises, because
        each mailbox has it. Any other failure raises, after
        one more try on 429, 503 and 504. The import then resumes from the
        point that it reached. With no folder left, it raises, so the import
        is never ``done`` without a folder. Before the first list, it awaits
        ``on_estimate`` with the sum of the folder counts, or with ``None``
        when a folder gives no count.
        """
        size = max(size, 1)
        self.import_folders = frozenset()
        streams: list[_FolderStream] = []
        folders = [(f, None) for f in SWEEP_SYSTEM_FOLDERS]
        folders += await self._user_sweep_folders()
        for folder, canon in folders:
            stream = _FolderStream(folder, canon)
            try:
                await self._read_page(stream, size, since=since, until=until)
            except Exception as exc:
                if not _skips_folder(folder, canon, exc):
                    raise
                logger.info("sync.import_folder_skipped folder=%s status=%s",
                            folder, _status(exc))
                continue
            streams.append(stream)
        if not streams:
            raise RuntimeError("the import found no folder of the mailbox")
        self.import_folders = self._folders_with_mail(
            [canon or folder for folder, canon in folders], streams)
        if on_estimate is not None:
            await on_estimate(await self._import_estimate(streams, since, until))

        batch: list[EmailMessage] = []
        while True:
            for stream in streams:
                # Only the folder whose head the merge took last can be empty
                # with a page left, so this reads that folder alone.
                while not stream.buffer and stream.more:
                    await self._read_page(stream, size, since=since, until=until)
            live = [s for s in streams if s.buffer]
            if not live:
                break
            newest = max(live, key=lambda s: received_key(s.buffer[0]))
            batch.append(newest.buffer.popleft())
            if len(batch) >= size:
                yield batch
                batch = []
        if batch:
            yield batch

    def _folders_with_mail(
        self, tried: list[str], streams: list[_FolderStream],
    ) -> frozenset[str]:
        """``import_folders`` of this import (WS-17 EM-T6h), in lower case. A
        name that two folders share is not in it, because one of them can be
        the folder that did not open or that the import never reads. With a
        part of the folder list missing, no folder of the member is in it."""
        names = [name.lower() for name in tried]
        skipped = {name.lower() for name in self._folders_not_read}
        return frozenset(
            name for s in streams if s.buffer
            and not (s.canonical and self._folder_list_partial)
            for name in [(s.canonical or s.folder).lower()]
            if names.count(name) == 1 and name not in skipped)

    async def _read_page(
        self, stream: _FolderStream, size: int, *,
        since: datetime | None, until: datetime | None,
    ) -> None:
        """Read the next page of *stream* into its buffer.

        The first page takes the window. Each later page is a new query
        below ``bound + 1 s``, where ``bound`` is the whole second of the
        oldest message of the last page. So the page reads that second again,
        and the stream drops the ids that it already read there.

        When one second fills a whole page, the bound cannot move. Then one
        query with ``$top=1000`` reads that whole second, and the next page
        starts below it. No ``$skip`` link is followed, except inside a
        second that holds more than 1000 messages.

        A page that adds no message, or ``IMPORT_MAX_PAGES`` pages, ends the
        folder and logs ``sync.import_folder_capped``."""
        bound = until if stream.pages == 0 else stream.bound
        msgs, link = await self._page_with_retry(
            folder=stream.folder, max_results=size,
            canonical_override=stream.canonical, since=since, until=bound)
        stream.pages += 1
        fresh = self._fresh(stream, msgs, bound)
        stream.buffer.extend(fresh)
        if not link or not msgs:
            stream.more = False
            return
        second = _whole_second(min(received_key(m) for m in msgs))
        if all(_whole_second(received_key(m)) == second for m in msgs):
            stream.seen |= {m.provider_message_id for m in msgs}
            rest = await self._read_second(stream, second)
            stream.buffer.extend(rest)
            fresh += rest
            stream.bound, stream.seen = second - timedelta(seconds=1), set()
        else:
            at_second = {m.provider_message_id for m in msgs
                         if _whole_second(received_key(m)) == second}
            kept = stream.seen if second == stream.bound else set()
            stream.bound, stream.seen = second, kept | at_second
        if not fresh or stream.pages >= self.IMPORT_MAX_PAGES:
            stream.more = False
            logger.warning("sync.import_folder_capped folder=%s pages=%d new=%d",
                           stream.folder, stream.pages, len(fresh))

    @staticmethod
    def _fresh(stream: _FolderStream, msgs: list[EmailMessage],
               bound: datetime | None) -> list[EmailMessage]:
        """The messages of a page that the stream has not read yet.

        It drops each id that it read at the bound second. A message after
        the bound second came before it, so the stream read it already. Only
        a server that ignores the bound sends one."""
        top = None if bound is None else _whole_second(bound)
        return [m for m in msgs if m.provider_message_id not in stream.seen
                and (top is None or _whole_second(received_key(m)) <= top)]

    async def _read_second(
        self, stream: _FolderStream, second: datetime,
    ) -> list[EmailMessage]:
        """Every message of *second* in the folder that the stream has not
        read, with one query of ``$top=1000`` (fix round 2)."""
        out: list[EmailMessage] = []
        token: str | None = None
        while True:
            msgs, token = await self._page_with_retry(
                folder=stream.folder, max_results=_WHOLE_SECOND_TOP,
                page_cap=_WHOLE_SECOND_TOP, page_token=token,
                canonical_override=stream.canonical, since=second, until=second)
            stream.pages += 1
            for m in msgs:
                if (m.provider_message_id not in stream.seen
                        and _whole_second(received_key(m)) == second):
                    stream.seen.add(m.provider_message_id)
                    out.append(m)
            if not token or stream.pages >= self.IMPORT_MAX_PAGES:
                return out

    async def message_exists(self, internet_message_id: str) -> bool:
        """True when a message with *internet_message_id* is in any folder.

        The reconcile of a member-act import asks this before it trashes a
        row (fix round 3). A move in the Outlook client gives the message a
        new id, and the internet message id stays. A failed request raises,
        and the caller then keeps the row."""
        quoted = internet_message_id.replace("'", "''")
        resp = await self._graph_send(
            "GET", "/me/messages",
            params={"$filter": f"internetMessageId eq '{quoted}'",
                    "$select": "id", "$top": 1})
        resp.raise_for_status()
        return bool(resp.json().get("value"))

    async def _import_estimate(
        self, streams: list[_FolderStream],
        since: datetime | None, until: datetime | None,
    ) -> int | None:
        """The sum of ``$count`` over the folders of an import (EM-T6b item 3).

        Each request takes the window of the import and ``$top=1``. Graph
        needs ``ConsistencyLevel: eventual`` for ``$count`` on some
        collections, and a mail folder ignores it. A failed request, or an
        answer with no ``@odata.count``, makes the whole estimate ``None``.
        """
        client = await self._get_client()
        window = _received_filter(since, until)
        total = 0
        for stream in streams:
            try:
                count = await self._folder_count(client, stream.folder, window)
            except Exception:
                return None
            if count is None:
                return None
            total += count
        return total

    @staticmethod
    async def _folder_count(
        client: Any, folder: str, window: str | None,
    ) -> int | None:
        """The ``$count`` of one folder in *window*, or None when the answer
        has no count. A failed request raises.

        The one count of a folder, for the import estimate and for
        :meth:`estimate_window` (WS-17 EM-S7). It sends ``$count=true``,
        ``$top=1``, ``$select=id`` and ``ConsistencyLevel: eventual``."""
        params: dict[str, Any] = {"$count": "true", "$top": 1, "$select": "id"}
        if window:
            params["$filter"] = window
        resp = await client.get(
            f"/me/mailFolders/{_folder_path(folder)}/messages",
            params=params, headers={"ConsistencyLevel": "eventual"})
        resp.raise_for_status()
        count = resp.json().get("@odata.count")
        if not isinstance(count, int) or isinstance(count, bool):
            return None
        return count

    async def _estimate_folders(self) -> list[tuple[str, str | None]] | None:
        """The folders of an import, read once for each provider object.

        ``SWEEP_SYSTEM_FOLDERS`` and ``_user_sweep_folders()``, as
        :meth:`import_batches` reads them. None when the folder list failed
        or was partial, because a count without some folders is wrong. The
        lock makes the counts of one estimate share one folder list."""
        lock = self.__dict__.setdefault("_estimate_lock", asyncio.Lock())
        async with lock:
            if "_estimate_folder_list" not in self.__dict__:
                users, complete = await self._user_sweep_folder_list()
                self._estimate_folder_list = (
                    [(f, None) for f in SWEEP_SYSTEM_FOLDERS] + list(users)
                    if complete else None)
            return self._estimate_folder_list

    async def estimate_window(
        self, since: datetime, until: datetime | None = None,
    ) -> int | None:
        """The sum of ``$count`` over the folders of an import (WS-17 EM-S7).

        The folders are ``SWEEP_SYSTEM_FOLDERS`` and the user folders, and
        the window is the filter of the import (``_received_filter``). A 403
        or a 404 skips Archive or a user folder, as the import does
        (``_skips_folder``). Any other failure raises. A folder answer with
        no count, or a failed folder list, gives None."""
        folders = await self._estimate_folders()
        if folders is None:
            return None
        client = await self._get_client()
        window = _received_filter(since, until)
        total = 0
        for folder, canon in folders:
            try:
                count = await self._folder_count(client, folder, window)
            except Exception as exc:
                if _skips_folder(folder, canon, exc):
                    continue
                raise
            if count is None:
                return None
            total += count
        return total

    async def get_attachment(
        self, provider_message_id: str, provider_attachment_id: str
    ) -> bytes:
        client = await self._get_client()
        path = f"/me/messages/{provider_message_id}/attachments/{provider_attachment_id}"
        resp = await client.get(path)
        resp.raise_for_status()
        data = resp.json()
        if data.get("@odata.type") == _ITEM_ATTACHMENT:
            # Task 6040: an attached mail has no ``contentBytes``. ``$value``
            # gives its MIME text, the bytes of an ``.eml`` file.
            raw = await client.get(f"{path}/$value")
            raw.raise_for_status()
            return raw.content
        # Graph API returns content as base64 in contentBytes
        import base64
        return base64.b64decode(data.get("contentBytes") or "")

    async def save_attachment(
        self, provider_message_id: str, provider_attachment_id: str, out: Any,
        *, max_bytes: int,
    ) -> int:
        """Write the raw bytes of an attachment to *out*, a chunk at a time (task 6227).

        ``$value`` gives the raw bytes of a file attachment and the MIME text
        of an attached mail, so no base64 and no JSON are in memory.
        """
        client = await self._get_client()
        path = f"/me/messages/{provider_message_id}/attachments/{provider_attachment_id}"
        async with client.stream("GET", f"{path}/$value") as resp:
            resp.raise_for_status()
            return await write_chunks(resp.aiter_bytes(SAVE_CHUNK), out, max_bytes)

    async def get_calendar_text(self, provider_message_id: str) -> str | None:
        """The text of the calendar part of one mail, or None (CE-16c)."""
        found = await self.get_calendar_invite(provider_message_id)
        return None if found is None else found.text

    async def list_invite_ids(
        self, since: datetime, until: datetime,
    ) -> list[str]:
        """The ids of the meeting mail received from *since* to *until*, newest
        first (CE-16h2).

        Graph keeps the calendar data of an ``eventMessage`` out of the
        attachments, so a stored row of old Outlook mail has no ``.ics`` row.
        This list is the only way to find that mail. It reads ``/me/messages``
        (every folder) with ``$select=id``. Graph gives the ``@odata.type`` of a
        derived message with every ``$select``, and the type decides, as in
        :meth:`_parse_graph_message`. It needs only Mail.Read. The caller
        applies the exact bounds and the folder rules to the stored rows.

        The read stops after :data:`INVITE_LIST_MAX_PAGES` pages. A 429 raises
        ``ProviderRateLimited``. A 400, 403 or 404 of Graph raises
        ``ProviderListRefused``. Each other failure raises, a refused token
        refresh too. A next link that
        is not a Graph link raises before any request goes to it."""
        client = await self._get_client()
        params: dict[str, Any] | None = {
            "$filter": _received_filter(since, until),
            "$orderby": "receivedDateTime desc",
            "$select": "id",
            "$top": INVITE_LIST_TOP,
        }
        url = "/me/messages"
        found: list[str] = []
        for _ in range(INVITE_LIST_MAX_PAGES):
            resp = await client.get(url, params=params)
            if resp.status_code == 429:
                raise ProviderRateLimited("Graph refused the list for a rate limit")
            if resp.status_code in _LIST_REFUSED:
                raise ProviderListRefused(f"Graph refused the list: {resp.status_code}")
            resp.raise_for_status()
            body = resp.json()
            for item in body.get("value") or []:
                mid = item.get("id") if isinstance(item, dict) else None
                if isinstance(mid, str) and item.get("@odata.type") in _INVITE_TYPES:
                    found.append(mid)
            link = body.get("@odata.nextLink")
            if not link:
                return found
            url, params = _graph_link(link, "next"), None
        logger.warning("email.outlook_invite_list_capped pages=%d found=%d",
                       INVITE_LIST_MAX_PAGES, len(found))
        return found

    async def get_calendar_invite(self, provider_message_id: str) -> MailInvite | None:
        """The calendar part of one mail (CE-16c), with its sender check
        (CE-16i). One read of the
        raw mail (``$value``). None means that there is no invite to read: no
        calendar part, a mail over ``INVITE_MIME_MAX`` or a part over the size
        bound of the parser. A rate limit raises ``ProviderRateLimited``, and
        each other failure raises, so the caller tries again.

        ⚠️ A 404 raises too. A move changes the id of an Outlook mail, so a 404
        does not say that the mail is gone. The next sweep gives the row its
        new id (``persist.upsert_message``), and the mark must still be there.

        ⚠️ A stranger writes this mail, so the read stops at the bound."""
        client = await self._get_client()
        raw = bytearray()
        async with client.stream(
            "GET", f"/me/messages/{provider_message_id}/$value",
        ) as resp:
            if resp.status_code == 429:
                raise ProviderRateLimited("Graph refused the read for a rate limit")
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes():
                raw += chunk
                if len(raw) > INVITE_MIME_MAX:
                    return None
        # CE-16i item 2: the parse runs off the loop of the sync.
        return await asyncio.to_thread(_mail_invite, bytes(raw))

    async def get_inline_images(
        self, provider_message_id: str, *, max_count: int, max_bytes: int,
        max_total: int,
    ) -> InlineRead:
        """The inline pictures of one message (WS-17, the inline images fix).

        Two steps, so the read never pulls the bytes of a real file:

        1. The list of the parts, with the base properties of ``attachment``
           only. ``contentId`` is a property of ``fileAttachment``, and a
           ``$select`` of it on the list is not a base property. So this
           read gets no bytes and no Content-ID.
        2. One read of each part that can be a picture. That read gives the
           ``contentId`` and the bytes. It runs four at a time.

        A part can be a picture when Graph marks it ``isInline`` or its type
        is ``image/*``, and it is a file attachment of *max_bytes* or less.
        The choice takes the ``isInline`` parts first. It stops at
        *max_count* parts, and it skips a part that would take the listed
        sizes over *max_total*, before any byte is read (review P2-3, P3-a).
        A skipped inline part makes the read incomplete.

        A failed read of one part skips that part and makes the read
        incomplete (review P2-4). A 429 that remains after the one retry of
        :meth:`_graph_send` raises, so the route answers 503. It also cancels
        the reads that still run (review P3-5).
        """
        base = f"/me/messages/{provider_message_id}/attachments"
        listed: list[dict[str, Any]] = []
        url: str | None = base
        params: dict[str, str] | None = {"$select": "id,name,contentType,size,isInline"}
        for _page in range(5):
            if url is None:
                break
            resp = await self._graph_send("GET", url, params=params)
            resp.raise_for_status()
            data = resp.json()
            listed.extend(data.get("value", []) or [])
            url, params = data.get("@odata.nextLink"), None
        # Inline parts first, so a large image file that the body never
        # names cannot crowd out a small logo that it does. A part over the
        # budget is skipped, and a smaller one after it can still fit. A
        # skipped INLINE part makes the read incomplete, so the list of names
        # lives a minute, not an hour (review P3-a).
        candidates = [a for a in listed if _inline_candidate(a, max_bytes)]
        candidates.sort(key=lambda a: not a.get("isInline"))
        picks: list[dict[str, Any]] = []
        chosen = 0
        capped_inline = False
        for att in candidates:
            if len(picks) >= max_count:
                capped_inline = capped_inline or any(
                    a.get("isInline") for a in candidates[candidates.index(att):])
                break
            size = _listed_size(att)
            if chosen + size > max_total:
                capped_inline = capped_inline or bool(att.get("isInline"))
                continue
            chosen += size
            picks.append(att)
        if not picks:
            return InlineRead(complete=not capped_inline)
        gate = asyncio.Semaphore(4)
        failed: list[str] = []

        async def _one(att: dict[str, Any]) -> InlineImage | None:
            try:
                async with gate:
                    resp = await self._graph_send("GET", f"{base}/{att['id']}")
            except httpx.TransportError:
                failed.append(att["id"])
                return None
            if resp.status_code == 429:
                resp.raise_for_status()
            if resp.status_code != 200:
                failed.append(att["id"])
                return None
            data = resp.json()
            cid = normalize_content_id(data.get("contentId"))
            raw = data.get("contentBytes")
            if not cid or not raw:
                return None
            try:
                content = base64.b64decode(raw)
            except (ValueError, TypeError):
                return None
            if not content or len(content) > max_bytes:
                return None
            return InlineImage(
                content_id=cid, content=content,
                mime_type=str(data.get("contentType") or att.get("contentType") or ""),
            )

        # A TaskGroup cancels each read that still runs when one raises, so a
        # 429 stops the burst at once. The first error goes out by itself,
        # so the route still reads its status.
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(_one(a)) for a in picks]
        except ExceptionGroup as errors:
            raise errors.exceptions[0] from None
        found = [t.result() for t in tasks]
        return InlineRead(
            images=[img for img in found if img is not None],
            complete=not failed and not capped_inline,
        )

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _parse_received_datetime(received_dt: str | None) -> datetime | None:
        """Parse Microsoft Graph receivedDateTime ISO string into datetime."""
        if not received_dt:
            return None
        try:
            return datetime.fromisoformat(received_dt.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None

    def _graph_date(self, raw: dict[str, Any]) -> tuple[datetime | None, bool]:
        """The date of one Graph item, and True when it is an estimate.

        DIG-4a (task 5378), class ``no_date`` of §24.2: each row has a date,
        the received time or the last change of a draft.

        1. ``receivedDateTime`` when Graph sends one that parses.
        2. A draft (``isDraft``) takes ``lastModifiedDateTime``, its last
           change. Its row moves when the member edits it.
        3. A draft with no last change takes ``createdDateTime``, else the
           time of this read. Each is an ESTIMATE, and the upsert never
           writes an estimate over a stored date (``persist._SYNCED_COLUMNS``).

        An item that is no draft gets no date here. Then ``refusal_class``
        can still refuse an empty shell (task 5252), and a stub
        (``partial_item_reason``, task 5248) still inserts no row.
        """
        received = self._parse_received_datetime(raw.get("receivedDateTime"))
        if (received is not None or raw.get("isDraft") is not True
                or partial_item_reason(raw) is not None):
            return received, False
        changed = self._parse_received_datetime(raw.get("lastModifiedDateTime"))
        if changed is not None:
            return changed, False
        created = self._parse_received_datetime(raw.get("createdDateTime"))
        return created or datetime.now(UTC), True

    def _parse_graph_message(self, raw: dict[str, Any]) -> EmailMessage:
        """Parse a Microsoft Graph message into our normalized EmailMessage."""

        def _parse_recipients(recipients: list[dict] | None) -> list[EmailAddress]:
            if not recipients:
                return []
            return [
                EmailAddress(
                    name=r.get("emailAddress", {}).get("name", ""),
                    email=r.get("emailAddress", {}).get("address", ""),
                )
                for r in recipients
            ]

        from_addr = None
        if raw.get("from"):
            fa = raw["from"].get("emailAddress", {})
            from_addr = EmailAddress(name=fa.get("name", ""), email=fa.get("address", ""))

        # Categories (Outlook user categories, e.g. "Red category"). Graph
        # returns the full category list on every message, and set_labels writes
        # back to the same field, so this genuinely round-trips — an empty list
        # means the user cleared them, not that we failed to look. An item with
        # no list at all says nothing about them (task 6640, point 4).
        categories = raw.get("categories", []) or []

        # Flag status
        flag = raw.get("flag", {})
        is_flagged = flag.get("flagStatus") == "flagged"

        # Importance: 'low' | 'normal' | 'high'
        importance = str(raw.get("importance", "normal")).lower()
        if importance not in ("low", "normal", "high"):
            importance = "normal"

        # Attachments — real files only (inline ``cid:`` body images skipped).
        attachments = _outlook_attachments(raw)

        # Body
        body = raw.get("body", {})
        body_text = body.get("content", "") if body.get("contentType") == "text" else ""
        body_html = body.get("content") if body.get("contentType") == "html" else None

        # List-Unsubscribe (present when internetMessageHeaders was $select'd);
        # fall back to scraping the HTML body for an unsubscribe link.
        unsubscribe_link = None
        for h in raw.get("internetMessageHeaders", []) or []:
            if str(h.get("name", "")).lower() == "list-unsubscribe":
                unsubscribe_link = _parse_list_unsubscribe(h.get("value", ""))
                break
        if not unsubscribe_link:
            unsubscribe_link = find_unsubscribe_link_in_html(body_html)

        received_at, estimated = self._graph_date(raw)

        return EmailMessage(
            provider_message_id=raw["id"],
            internet_message_id=raw.get("internetMessageId"),
            thread_id=raw.get("conversationId"),
            folder=raw.get("parentFolderId", "inbox"),
            labels=categories,
            from_address=from_addr,
            to_addresses=_parse_recipients(raw.get("toRecipients")),
            cc_addresses=_parse_recipients(raw.get("ccRecipients")),
            bcc_addresses=_parse_recipients(raw.get("bccRecipients")),
            subject=raw.get("subject", "(no subject)"),
            body_text=body_text,
            body_html=body_html,
            snippet=raw.get("bodyPreview", "") or body_text[:200],
            # When attachments were expanded (detail fetch), trust the filtered
            # count so an inline-only message doesn't show an empty paperclip;
            # for the list fetch (no $expand) fall back to Graph's flag.
            has_attachments=(
                len(attachments) > 0
                if raw.get("attachments")
                else raw.get("hasAttachments", False)
            ),
            attachments=attachments,
            is_read=raw.get("isRead", False),
            is_starred=False,  # Outlook doesn't have stars — use flag/categories
            is_flagged=is_flagged,
            importance=importance,
            categories=categories,
            categories_authoritative=isinstance(raw.get("categories"), list),
            unsubscribe_link=unsubscribe_link,
            received_at=received_at,
            received_at_estimated=estimated,
            raw=raw,
            has_invite_part=raw.get("@odata.type") in _INVITE_TYPES,
            update_only=partial_item_reason(raw) is not None,
            known_state=_known_state(raw),
        )


def partial_item_reason(raw: dict[str, Any]) -> str | None:
    """Why the Graph item *raw* may not add a row, or None (task 5248).

    * ``id_not_rest``: the id holds ``/`` or ``+``. A Graph REST id uses the
      URL-safe alphabet (``-`` and ``_``). An id in the standard alphabet is
      the EWS form, and ``/me/messages/{id}`` answers 400 for it. The code
      does not convert it, because no Graph contract says that the two forms
      name one item.
    * ``no_date_no_message_id``: the item has no ``receivedDateTime`` and no
      ``internetMessageId``. The read selects both, and Graph sets both on a
      real mail and on a draft (the draft gets its creation time). So such
      an item is a stub of a message, not a message.
    """
    pid = str(raw.get("id") or "")
    if "/" in pid or "+" in pid:
        return "id_not_rest"
    if not raw.get("receivedDateTime") and not raw.get("internetMessageId"):
        return "no_date_no_message_id"
    return None


def _known_state(raw: dict[str, Any]) -> dict[str, bool]:
    """The state fields that the Graph item *raw* carries (task 5248)."""
    out: dict[str, bool] = {}
    if isinstance(raw.get("isRead"), bool):
        out["is_read"] = raw["isRead"]
    flag = raw.get("flag")
    if isinstance(flag, dict) and flag.get("flagStatus"):
        out["is_flagged"] = flag.get("flagStatus") == "flagged"
    return out


def _id_form(pid: str) -> str:
    """The alphabet of a Graph id, for a log line. It never logs the id."""
    if "/" in pid or "+" in pid:
        return "standard"
    if "-" in pid or "_" in pid:
        return "urlsafe"
    return "plain"


#: The Graph type of an attached Outlook item: a mail, an event or a contact.
_ITEM_ATTACHMENT = "#microsoft.graph.itemAttachment"
#: The Graph types of a part that holds no bytes of its own: an attached
#: Outlook item and a link to a cloud file.
_NO_BYTES_TYPES = frozenset({
    _ITEM_ATTACHMENT, "#microsoft.graph.referenceAttachment",
})
#: The room for the metadata that Graph counts in the ``size`` of a part.
_SIZE_SLACK = 64 * 1024


def _listed_size(att: dict[str, Any]) -> int:
    """The ``size`` of a listed part, or 0 when Graph gives none."""
    try:
        return max(0, int(att.get("size") or 0))
    except (TypeError, ValueError):
        return 0


def _inline_candidate(att: dict[str, Any], max_bytes: int) -> bool:
    """True when a listed part can be an inline picture of the body.

    Graph marks a ``cid:`` part ``isInline``. Some senders send a picture
    with a Content-ID as a plain attachment, so an ``image/*`` part counts
    too. A part with no bytes, or larger than *max_bytes*, never counts.
    """
    if not att.get("id") or att.get("@odata.type") in _NO_BYTES_TYPES:
        return False
    if _listed_size(att) > max_bytes + _SIZE_SLACK:
        return False
    kind = str(att.get("contentType") or "").lower()
    return bool(att.get("isInline")) or kind.startswith("image/")


def _outlook_attachments(raw: dict) -> list[Attachment]:
    """Real (non-inline) attachments from an expanded Graph message.

    Microsoft Graph returns inline body images (signature logos, pasted
    screenshots referenced from the HTML via ``cid:``) in the same
    ``attachments`` collection as real files, flagged with ``isInline: true``.
    Skip those — they belong in the body, not the attachment list — otherwise a
    signature with three logos shows as "3 attachments". An inline part that is
    no picture is a file (``base.inline_document``, task 6040).

    Graph gives an attached mail no type, so its row gets ``message/rfc822``.
    """
    out: list[Attachment] = []
    for att in raw.get("attachments", []) or []:
        if att.get("isInline") and not inline_document(att.get("name"), att.get("contentType")):
            continue
        out.append(Attachment(
            id=att["id"],
            filename=att.get("name") or "attachment",
            mime_type=att.get("contentType") or (
                "message/rfc822" if att.get("@odata.type") == _ITEM_ATTACHMENT
                else "application/octet-stream"),
            size_bytes=att.get("size", 0),
            provider_attachment_id=att["id"],
            provider_part_id=att["id"],
            inline=bool(att.get("isInline")),
        ))
    return out


def _parse_list_unsubscribe(header: str) -> str | None:
    """Pick the best link from a List-Unsubscribe header (https preferred)."""
    if not header:
        return None
    targets: list[str] = []
    for part in header.split(","):
        p = part.strip()
        if p.startswith("<") and p.endswith(">"):
            p = p[1:-1].strip()
        if p:
            targets.append(p)
    for t in targets:
        if t.lower().startswith("http"):
            return t
    for t in targets:
        if t.lower().startswith("mailto:"):
            return t
    return targets[0] if targets else None
