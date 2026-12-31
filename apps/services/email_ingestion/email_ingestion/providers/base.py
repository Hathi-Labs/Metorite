"""Abstract base class for email providers.

All email providers (Gmail, Microsoft Graph, IMAP) implement this interface.
The sync engine calls these methods without knowing the provider details.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import math
import re
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import unquote

import httpx

from ..import_window import CEILING_DAYS

logger = logging.getLogger(__name__)


class ProviderListRefused(Exception):
    """The provider itself refused a one-time list with an answer that does
    not change on a second try: a 400, a 403 or a 404 (CE-16h2). A refused
    token refresh is not this error, so a mailbox that connects again still
    gets its list."""


class ProviderRateLimited(Exception):
    """A provider refused a request for a rate limit, and its tries are spent.

    A typed error of a provider adds this class, as ``GmailRateLimited``
    does. A cycle that gets it stops, and the next cycle comes soon. It is a
    failure only after ``RATE_LIMIT_SOFT_SECS`` with no progress, and the loop
    then backs off (WS-17 EM-G4a item 9, EM-G4b-f3). The scheduler reads it
    where it degrades other failures, so a rate limit is never degraded
    (EM-G4b review round 1, F2)."""


class ProviderDidNotAnswer(Exception):
    """A provider did not answer a request that writes (HRD-20, task 3224).

    A 502, 503 or 504, or a read timeout, on a send, a reply or a draft write.
    The write may have landed, so no code tries it again. It holds the name of
    the provider and the kind of write, and nothing else. It never takes a
    URL, a request or a response, and it never subclasses
    ``httpx.HTTPStatusError``, whose text holds the URL. The gateway answers
    503 with :attr:`detail` (``main._provider_did_not_answer``).

    ``kind`` is ``"send"`` or ``"draft"``. The text never says that nothing
    was written, because the provider may have done the write before the
    failure."""

    def __init__(self, provider: str, kind: str) -> None:
        self.provider = provider
        self.kind = kind
        if kind == "draft":
            tail = "It may not have saved the draft. Check Drafts before you try again."
        else:
            tail = "It may not have sent the mail. Check Sent before you try again."
        self.detail = f"{provider} did not answer. {tail}"
        super().__init__(self.detail)


class ProviderSignInUnchecked(Exception):
    """The provider did not answer the sign-in check (task 4211).

    A timeout, a network error, a 5xx or a 429 at the token endpoint or at
    the probe of ``authenticate``. Such a check proves nothing, so
    ``authenticate`` raises this and does not give False. False means that
    the provider refused the sign-in.

    The text names the provider, the step and the fault. It holds no URL
    and no token, so ``auth_failure.is_auth_failure`` does not match it. The
    sync loop then keeps its exponential backoff and starts no sign-in wait.
    The gateway answers 503 (``main._provider_sign_in_unchecked``)."""

    def __init__(self, provider: str, step: str, fault: str) -> None:
        self.provider = provider
        self.step = step
        self.fault = fault
        self.detail = (f"{provider} did not answer the sign-in check at the "
                       f"{step} ({fault}). The sync tries again.")
        super().__init__(self.detail)


class ProviderSignInThrottled(ProviderSignInUnchecked, ProviderRateLimited):
    """A 429 of the sign-in check (task 4211).

    It is a ``ProviderRateLimited``, so the scheduler takes it as a delay
    (``_raised_limit_is_soft``) and the gateway as a throttle. ``response``
    is the 429, for its ``Retry-After``."""

    def __init__(self, provider: str, step: str,
                 response: httpx.Response | None = None) -> None:
        super().__init__(provider, step, "HTTP 429")
        self.response = response


#: The statuses of a probe of the mail API that refuse the access token. The
#: token endpoint refuses with a 400 or a 401 (``_refresh_refused``).
PROBE_REFUSED = frozenset({401, 403})


def sign_in_fault(provider: str, step: str, exc: BaseException) -> ProviderSignInUnchecked:
    """The error that ``authenticate`` raises for *exc*, a fault of *step*.

    *exc* is an ``httpx.HTTPError`` that is no refusal. A 429 gives
    :class:`ProviderSignInThrottled`. Another status gives ``HTTP <n>``. A
    transport error gives its class and its text. The text never holds the
    URL, because ``str`` of an ``HTTPStatusError`` names the token endpoint,
    and the sign-in classifier matches that endpoint."""
    response = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
    if response is not None:
        if response.status_code == 429:
            return ProviderSignInThrottled(provider, step, response)
        return ProviderSignInUnchecked(provider, step, f"HTTP {response.status_code}")
    detail = str(exc).strip()
    fault = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    return ProviderSignInUnchecked(provider, step, fault[:200])


def probe_answer(provider: str, step: str, response: httpx.Response) -> bool:
    """The answer of ``authenticate`` for the probe *response* (task 4211).

    True for a 2xx, and False for a refusal (:data:`PROBE_REFUSED`). Any
    other status raises :func:`sign_in_fault`, because it proves nothing
    about the sign-in."""
    if response.is_success:
        return True
    if response.status_code in PROBE_REFUSED:
        return False
    raise sign_in_fault(provider, step, httpx.HTTPStatusError(
        f"HTTP {response.status_code}", request=response.request,
        response=response))


#: A gateway fault of a mail API. A read that gets one is tried again. A write
#: that gets one is not, because the write may have landed (HRD-20).
GATEWAY_FAULTS = frozenset({502, 503, 504})
#: The waits before the tries again of a read, and the cap of ``Retry-After``.
READ_FAULT_WAITS = (0.5, 1.5)
READ_RETRY_MAX_WAIT_SECS = 5.0


def guard_client(
    client: httpx.AsyncClient, provider: str,
    write_kind: Callable[[httpx.Request], str | None],
    *, retry_reads: Callable[[], bool] | bool = True,
) -> httpx.AsyncClient:
    """Give *client* the two rules of HRD-20 (task 3224), and return it.

    * A GET that gets 502, 503 or 504 is tried again, twice at most. The wait
      is ``Retry-After`` up to :data:`READ_RETRY_MAX_WAIT_SECS`, else a short
      back-off. ``retry_reads`` is a flag, or a function that gives it at each
      request. Outlook gives ``provider.read_retry_429``, which is OFF unless
      the caller holds no database session (H-352). Gmail gives False, because
      ``test_gmail_rate_limits.py`` fences "a 5xx is not retried" (§12.3.5.1).
    * A request for which *write_kind* gives ``"send"`` or ``"draft"`` is
      never tried again. A 502, 503 or 504, or a read timeout, raises
      :class:`ProviderDidNotAnswer`, because the write may have landed.

    It wraps ``client.send`` on the instance, and not a subclass, so a test
    that replaces ``httpx.AsyncClient`` still reaches the guard.
    Fence: ``tests/unit/test_outlook_gateway_faults.py`` and
    ``tests/unit/test_gmail_gateway_faults.py``."""
    inner = client.send

    async def send(request: httpx.Request, **kwargs: Any) -> httpx.Response:
        if request.method == "GET" and (
                retry_reads() if callable(retry_reads) else retry_reads):
            waits = list(READ_FAULT_WAITS)
            while True:
                resp = await inner(request, **kwargs)
                if resp.status_code not in GATEWAY_FAULTS or not waits:
                    return resp
                wait = waits.pop(0)
                if "Retry-After" in resp.headers:
                    with contextlib.suppress(ValueError):
                        asked = float(resp.headers["Retry-After"])
                        # nan and inf are no wait that a caller can use.
                        if math.isfinite(asked):
                            wait = asked
                    wait = min(max(wait, 0.0), READ_RETRY_MAX_WAIT_SECS)
                await resp.aclose()
                await asyncio.sleep(wait)
        kind = write_kind(request) if request.method != "GET" else None
        if kind is None:
            return await inner(request, **kwargs)
        try:
            resp = await inner(request, **kwargs)
        except httpx.ReadTimeout:
            raise ProviderDidNotAnswer(provider, kind) from None
        if resp.status_code in GATEWAY_FAULTS:
            await resp.aclose()
            raise ProviderDidNotAnswer(provider, kind)
        return resp

    client.send = send  # type: ignore[method-assign]
    return client


class FolderCheckIncomplete(ValueError):
    """The provider could not read the whole folder tree, so it made no
    folder. The cause may pass, so a later try can succeed (H-267)."""


class ProviderAttachmentFailed(Exception):
    """A file did not reach a draft at the provider (WS-17 EM-T9).

    It holds the name of the file and nothing else. The upload URL of an
    Outlook session carries a token in its query, so this class never takes
    a URL, a response or a status, and it never subclasses
    ``httpx.HTTPStatusError``, whose text holds the URL. The draft route
    answers 502 with the name (``email_app_master_plan.md`` §10.4.10)."""

    def __init__(self, filename: str) -> None:
        self.filename = filename
        super().__init__(f"The file {filename} could not be attached.")


class ProviderMailTooLarge(Exception):
    """A mail is too large for the provider (WS-17 EM-G3c-1).

    It holds the size of the built mail and the limit, in bytes, and nothing
    else. It never takes a URL, a request or a response, and it never
    subclasses ``httpx.HTTPStatusError``, whose text holds the URL. A typed
    error of a provider adds this class, as ``GmailMailTooLarge`` does. The
    send and the draft routes answer 413 (``email_app_master_plan.md``
    §12.3.3b items 6 and 7). Outlook raises ``OutlookMailTooLarge`` on a
    size refusal of Graph (``email_app_master_plan.md`` §15), and the SMTP
    send of an IMAP mailbox raises this class itself (task 7265).

    ``limit`` is ``None`` when the provider refused the mail (a 413) under
    the local limit, so the text never names a limit that did not apply."""

    def __init__(self, size: int, limit: int | None) -> None:
        self.size = size
        self.limit = limit
        super().__init__(
            f"The mail has {size} bytes, and the limit is {limit} bytes."
            if limit is not None else
            f"The provider refused a mail of {size} bytes as too large.")


class ProviderTooSlow(Exception):
    """The time of a send ended before the mail left, so nothing was sent
    (task 7265). See :attr:`BaseEmailProvider.send_by`."""


#: A send with files does not start with less time than this.
SEND_MIN_S = 10.0

#: The threads that build and read a mail with files. Two at once in the
#: process, because one mail with 18 MB of files takes up to 275 MB of memory
#: and two seconds of CPU for it (task 7265).
_MAIL_WORK = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mail-build")


async def mail_work[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Run *fn* in :data:`_MAIL_WORK`, off the event loop that serves everyone."""
    return await asyncio.get_running_loop().run_in_executor(
        _MAIL_WORK, functools.partial(fn, *args, **kwargs))


class ProviderFileRefused(Exception):
    """A provider does not hand over a file of a mail (task 6029).

    ``reason`` is a sentence for the member, with no name and no address. The
    gateway answers it with ``status``: 404 when the mailbox no longer holds
    that file, 413 when its mail is too large to read, and 503 when the search
    for it did not finish. ``code`` is one word for the log line."""

    def __init__(self, code: str, reason: str, status: int = 404) -> None:
        self.code = code
        self.reason = reason
        self.status = status
        super().__init__(reason)


#: The bytes of a saved attachment that go to the file at one time (task 6227).
SAVE_CHUNK = 1024 * 1024
#: The reason of a file over the limit of :meth:`BaseEmailProvider.save_attachment`.
FILE_TOO_LARGE = "This file is larger than the limit of this read, so I did not read it."


def file_too_large() -> ProviderFileRefused:
    """The refusal of a file over the limit of a save (task 6227): a 413."""
    return ProviderFileRefused("too_large", FILE_TOO_LARGE, 413)


async def write_chunks(chunks: AsyncIterator[bytes], out: Any, max_bytes: int) -> int:
    """Write *chunks* to the open file *out*, and return the count of bytes.

    It raises :func:`file_too_large` as soon as the count passes *max_bytes*.
    Each write runs in a thread, so a slow disk never stops the event loop.
    """
    count = 0
    async for chunk in chunks:
        count += len(chunk)
        if count > max_bytes:
            raise file_too_large()
        await asyncio.to_thread(out.write, chunk)
    return count


#: The bytes of a JSON answer that may come before its base64 field.
_FIELD_HEAD_MAX = 64 * 1024


async def base64_field(
    chunks: AsyncIterator[bytes], name: str,
) -> AsyncIterator[bytes]:
    """The decoded bytes of the base64url string field *name* of a JSON answer.

    Task 6227. Gmail gives an attachment only as base64 in a JSON object. This
    reads the answer a chunk at a time, and yields the bytes of the field a
    part at a time, so the whole file is never in memory. A base64 text holds
    no quote and no escape, so the first quote ends the field. The rest of
    the answer is read and dropped. ``ValueError`` when the field is missing.
    """
    import base64

    find = re.compile(rb'"' + re.escape(name.encode()) + rb'"\s*:\s*"')
    head = bytearray()
    rest = b""
    state = "head"
    async for chunk in chunks:
        if state == "tail":
            continue
        if state == "head":
            head += chunk
            found = find.search(head)
            if found is None:
                if len(head) > _FIELD_HEAD_MAX:
                    raise ValueError("the answer has no file field")
                continue
            chunk, state = bytes(head[found.end():]), "field"
            head.clear()
        end = chunk.find(b'"')
        if end >= 0:
            chunk, state = chunk[:end], "tail"
        text = rest + chunk
        cut = len(text) if state == "tail" else len(text) - len(text) % 4
        rest = text[cut:]
        if cut:
            yield base64.urlsafe_b64decode(text[:cut] + b"=" * (-cut % 4))
    if state != "tail":
        raise ValueError("the answer ended inside the file field")


class _RefreshableProvider(Protocol):
    """What :class:`RefreshingBearer` reads from an OAuth provider."""

    _access_token: str | None
    _refresh_token: str | None
    _refresh_lock: asyncio.Lock

    async def _refresh_access_token(self) -> None: ...


def _refresh_refused(exc: BaseException) -> bool:
    """True when the token endpoint refused a refresh for good (EM-T4c).

    ``_refresh_access_token`` sends one request, the POST to the token
    endpoint. A 400 or a 401 from that endpoint refuses the refresh token or
    the app. A ``ValueError`` means that the refresh token or the app
    credentials are missing. Each of these fails again on the next try.

    A timeout, a transport error, a 5xx or a body that is not JSON can pass,
    so this gives ``False`` for them."""
    if isinstance(exc, httpx.HTTPStatusError):
        return (exc.response.status_code in (400, 401)
                and exc.request.url.path.endswith("/token"))
    return (isinstance(exc, ValueError)
            and not isinstance(exc, json.JSONDecodeError))


async def refresh_for_sign_in(provider: _RefreshableProvider, name: str) -> bool:
    """The refresh of ``authenticate`` (task 4211).

    True when the token endpoint gave a new token. False when it refused the
    refresh with a 400 or a 401 (:func:`_refresh_refused`). A timeout, a
    network error, a 5xx or a 429 raises :func:`sign_in_fault`, with no URL
    in its text. A ``ValueError`` (no refresh token, or no app credentials)
    goes up as it is, so its own text names the cause."""
    try:
        await provider._refresh_access_token()
    except httpx.HTTPError as exc:
        if _refresh_refused(exc):
            return False
        raise sign_in_fault(name, "token endpoint", exc) from None
    return True


class RefreshingBearer(httpx.Auth):
    """The bearer of an OAuth mail provider, with one refresh on a 401.

    WS-17 EM-T4c (``email_app_master_plan.md`` §10.4.6). The Gmail and the
    Outlook client used to carry the bearer as a header, written once when
    the client was built. A token that expired during a sync then failed each
    later request, and the sweep dropped each folder after it.

    This class reads ``provider._access_token`` on EACH request. On a 401,
    when the provider holds a refresh token, it refreshes under
    ``provider._refresh_lock`` and sends the same request once more. It
    refreshes only when the token is still the one that the request used,
    because another request may have refreshed it while this one waited.

    * A second 401 goes back to the caller. There is no third try.
    * A refresh that fails raises to the caller, which then fails as it did
      on the 401 before.
    * Every body on these clients is JSON or a query, so httpx can send it
      again. The flow reads the body into memory before the first try, so a
      stream cannot reach the second try empty.

    **One refresh for each token that a refresh cannot help.** A mailbox can
    answer 401 to each request while the token endpoint still works. Then
    each request would post to the token endpoint. So the flow remembers a
    token for which a refresh did not help: the token endpoint refused the
    refresh (:func:`_refresh_refused`), or the new token got a 401 too. Each
    later 401 with that token goes back to the caller with no refresh and no
    second try. A success with that token clears it, so a token that expires
    later can refresh again. A timeout, a transport error or a 5xx of the
    token endpoint is not remembered, so the next 401 tries the refresh
    again (fix round 2).

    The fence is ``tests/unit/test_email_provider_401_retry.py``.
    """

    def __init__(self, provider: _RefreshableProvider) -> None:
        self._provider = provider
        #: The token for which a refresh did not help, or ``None``.
        self._no_refresh_for: str | None = None

    def sync_auth_flow(
        self, request: httpx.Request,
    ) -> Generator[httpx.Request, httpx.Response, None]:
        raise RuntimeError("RefreshingBearer serves an httpx.AsyncClient only")

    def _cannot_help(self, token: str | None) -> bool:
        """True when a refresh did not help *token* before. ``None`` is
        never remembered, so a request with no token can still refresh."""
        return token is not None and token == self._no_refresh_for

    def _note_success(self, token: str | None, response: httpx.Response) -> None:
        """A success with a remembered token clears it."""
        if response.is_success and self._cannot_help(token):
            self._no_refresh_for = None

    async def _refresh_once(self, used: str | None) -> None:
        """Refresh under the lock, unless another request did it already or a
        refresh cannot help *used*."""
        provider = self._provider
        async with provider._refresh_lock:
            # Another request may have refreshed while this one waited.
            if provider._access_token != used or self._cannot_help(used):
                return
            try:
                await provider._refresh_access_token()
            except Exception as exc:
                if _refresh_refused(exc):
                    self._no_refresh_for = used
                raise
            logger.info(
                "provider.token_refreshed_on_401 provider=%s",
                provider.__class__.__name__,
            )

    async def async_auth_flow(
        self, request: httpx.Request,
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        provider = self._provider
        await request.aread()
        used = provider._access_token
        request.headers["Authorization"] = f"Bearer {used}"
        response = yield request
        if response.status_code != 401 or not provider._refresh_token:
            self._note_success(used, response)
            return
        await self._refresh_once(used)
        fresh = provider._access_token
        if fresh == used:
            # No new token: the token endpoint refused this token in another
            # request, or it sent the same token back. A second try with
            # that token gets the same 401.
            self._no_refresh_for = used
            return
        request.headers["Authorization"] = f"Bearer {fresh}"
        retry = yield request
        if retry.status_code == 401:
            self._no_refresh_for = fresh
            logger.warning(
                "provider.token_refused_after_refresh provider=%s",
                provider.__class__.__name__,
            )
        else:
            self._note_success(fresh, retry)


# Canonical folder keys shared by the whole stack (DB, gateway query, UI store).
# Provider-specific folder names/IDs (Outlook ``parentFolderId``, Gmail label IDs,
# IMAP mailbox names) MUST be normalized to one of these before persisting so the
# inbox query ``WHERE folder = 'inbox'`` actually matches.  The workbench email
# store uses these exact lowercase keys.
_CANONICAL_FOLDERS: dict[str, str] = {
    "inbox": "inbox",
    "sent": "sent",
    "sentitems": "sent",
    "sent items": "sent",
    "sent mail": "sent",
    "drafts": "drafts",
    "draft": "drafts",
    "trash": "trash",
    "deleteditems": "trash",
    "deleted items": "trash",
    "bin": "trash",
    "archive": "archive",
    "junk": "junk",
    "junkemail": "junk",
    "junk email": "junk",
    "spam": "junk",
}


#: The folder keys that no move may reach (§21 fix round 1, P1-a). A
#: provider files mail in Sent and Drafts itself, on a send and on a save.
MOVE_REFUSED_FOLDERS: frozenset[str] = frozenset({"sent", "drafts"})


#: What a member reads when a rule asks for a move into Sent or Drafts (H-395).
MOVE_REFUSED_SENTENCE = (
    "A rule cannot move mail into Sent or Drafts. Your mailbox files mail "
    "there itself. Choose another folder.")


_SENT_DRAFT_ALIASES = {"sent messages": "sent"}


def move_refusal(name: str | None) -> str | None:
    """The plain sentence when a move to ``name`` is refused, else ``None``.

    The one check for the rule save (create, update, batch, generate) and the
    rule run, so a new rule cannot hold the move and an old one fails with
    the same words (H-395, ``email_app_master_plan.md`` §21.10).
    """
    if not name:
        return None
    key = canonical_folder(name)
    if key not in MOVE_REFUSED_FOLDERS:
        # IMAP and Gmail spell the folder with a path: "[Gmail]/Sent Mail",
        # "INBOX.Sent", "Sent Messages". Compare the last segment too.
        last = re.split(r"[/.\\]", name.strip())[-1]
        key = canonical_folder(_SENT_DRAFT_ALIASES.get(last.strip().lower(), last))
    if key in MOVE_REFUSED_FOLDERS:
        return MOVE_REFUSED_SENTENCE
    return None


def canonical_folder(name: str | None) -> str:
    """Normalize a provider folder name/ID to a canonical lowercase key.

    Unknown names fall through lowercased (so user-created folders keep a stable
    key) and a missing name defaults to ``inbox``.
    """
    if not name:
        return "inbox"
    key = name.strip().lower()
    return _CANONICAL_FOLDERS.get(key, key)


# Anchor tags + the words that signal an unsubscribe / opt-out link in a body.
# 🔴 In linear time (task 6029). One pattern for the anchor and its text tried
# each ``<a`` to the end of the mail. Any sender could hold the process with it.
_ANCHOR_OPEN = re.compile(r"<a\b([^<>]*)>", re.IGNORECASE)
_ANCHOR_CLOSE = re.compile(r"</a>", re.IGNORECASE)
_ANCHOR_HREF = re.compile(r"""\bhref\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_UNSUB_WORDS = (
    "unsubscribe", "opt out", "opt-out", "optout", "manage preferences",
    "manage your subscription", "manage subscription", "email preferences",
    "notification settings", "subscription preferences", "stop receiving",
    "remove me", "update your preferences",
)


def find_unsubscribe_link_in_html(html: str | None) -> str | None:
    """Best-effort: scrape an unsubscribe URL from an email's HTML body.

    Fallback for senders that ship no ``List-Unsubscribe`` header but do put an
    "Unsubscribe" link in the body (very common for marketing mail). Returns the
    first ``http(s)`` href whose URL or visible anchor text mentions
    unsubscribe / opt-out / preferences, else ``None``. Mirrors inbox-zero's
    ``findUnsubscribeLink`` (which uses cheerio); we use a dependency-free regex.
    """
    if not html:
        return None
    pos = 0
    while (tag := _ANCHOR_OPEN.search(html, pos)) is not None:
        pos = tag.end()
        hrefs = _ANCHOR_HREF.findall(tag.group(1))
        if not hrefs:
            continue
        close = _ANCHOR_CLOSE.search(html, pos)
        if close is None:
            return None  # no later anchor closes either
        inner, pos = html[pos:close.start()], close.end()
        href = hrefs[-1].strip()
        if not href.lower().startswith("http"):
            continue
        # No `<` after the last `>` is a tag, and the pattern would look for one.
        cut = inner.rfind(">") + 1
        text = (re.sub(r"<[^>]+>", " ", inner[:cut]) + inner[cut:]).lower()
        haystack = f"{href.lower()} {text}"
        if any(word in haystack for word in _UNSUB_WORDS):
            # Decode the entity-escaped ampersands mailers put in href query
            # strings so the resulting URL is actually fetchable.
            return href.replace("&amp;", "&")
    return None


def best_unsubscribe_link(header_value: str | None, html: str | None) -> str | None:
    """Pick the best unsubscribe target: the RFC ``List-Unsubscribe`` header
    (one-click capable — https preferred, else mailto:) when present, otherwise a
    link scraped from the HTML body. Returns ``None`` when neither exists."""
    return _parse_list_unsubscribe(header_value) or find_unsubscribe_link_in_html(html)


def _parse_list_unsubscribe(header: str | None) -> str | None:
    """Pick the best target from a ``List-Unsubscribe`` header.

    The header is a comma-separated list of ``<...>`` targets, e.g.
    ``<https://x.com/unsub?id=1>, <mailto:unsub@x.com>``. Prefer an https
    one-click URL (RFC 8058); fall back to a ``mailto:``. ``None`` if neither.
    """
    if not header:
        return None
    targets: list[str] = []
    for part in header.split(","):
        part = part.strip()
        if part.startswith("<") and part.endswith(">"):
            part = part[1:-1].strip()
        if part:
            targets.append(part)
    for t in targets:
        if t.lower().startswith("http"):
            return t
    for t in targets:
        if t.lower().startswith("mailto:"):
            return t
    return targets[0] if targets else None


@dataclass
class EmailAddress:
    name: str
    email: str


@dataclass
class Attachment:
    id: str
    filename: str
    mime_type: str
    size_bytes: int
    provider_attachment_id: str
    #: The stable id of the part inside its mail, the dedupe key of the
    #: stored row (task 5779). Gmail: ``partId``. IMAP: the part number.
    #: Outlook: the attachment id. ``provider_attachment_id`` is only the
    #: download handle, and Gmail changes it on each fetch.
    provider_part_id: str | None = None
    #: True for a file with no ``attachment`` disposition (task 6040). The
    #: import listed none before, so no row from before migration 660 is its
    #: own, and ``persist`` never gives it one by its name and size.
    inline: bool = False


@dataclass(frozen=True)
class MailInvite:
    """The calendar part of one mail and the sender check of its receiver
    (WS-CAL CE-16i item 1).

    ``auth_results`` is the FIRST ``Authentication-Results`` header of the
    mail, or None. ``sender_auth.verdict`` reads it. A
    stranger writes ``text``, so it is data only.
    """

    text: str
    auth_results: str | None = None


@dataclass(frozen=True)
class InlineImage:
    """One inline part of a mail, which its HTML names with ``cid:``.

    ``content_id`` is in the form of :func:`normalize_content_id`. The
    ``mime_type`` is the type that the provider declares. The gateway does not
    trust it and reads the type from the bytes (WS-17, the inline images fix).
    """

    content_id: str
    content: bytes
    mime_type: str = ""


@dataclass(frozen=True)
class InlineRead:
    """The answer of :meth:`BaseEmailProvider.get_inline_images`.

    ``complete`` is false when the read of one or more parts failed for a
    reason other than a rate limit. The gateway then keeps the list of names
    for a short time only, so a part that failed once is read again soon
    (security review of 2026-10-13, P2-4). A part that a cap leaves out does
    not make the read incomplete, because no later read can give it.
    """

    images: list[InlineImage] = field(default_factory=list)
    complete: bool = True


#: The types of an inline part that are the mail itself, its proof or what its
#: mail app put there, and never a file of the member.
_INLINE_NO_FILE_TYPES = frozenset({
    "text/plain", "text/html", "text/enriched", "text/x-amp-html",
    "text/calendar", "application/ics", "application/pgp-signature",
    "application/pgp-encrypted", "application/pkcs7-signature",
    "application/x-pkcs7-signature", "application/pkcs7-mime",
    "application/x-pkcs7-mime", "text/rfc822-headers", "text/vcard",
    "text/x-vcard", "text/directory", "application/ms-tnef", "application/x-mso",
    "application/vnd.ms-officetheme", "application/applefile",
})
#: The same, by the name: the parts that Word and Outlook put in a mail, and
#: the card of a signature.
_INLINE_NO_FILE_SUFFIXES = (
    ".mso", ".wmz", ".emz", ".wmf", ".emf", ".thmx", ".vcf", ".ics", ".asc", ".p7s",
    ".p7m",
)
_INLINE_NO_FILE_NAMES = frozenset({
    "winmail.dat", "filelist.xml", "colorschememapping.xml", "header.htm", "header.html",
})

#: The image types that hold a drawing or a scan, and never a logo.
_DRAWING_TYPES = frozenset({
    "image/tiff", "image/vnd.dwg", "image/vnd.dxf", "image/x-dwg", "image/x-dxf",
})

#: The type of a part that names none. ``mimetypes`` reads a table of the
#: system, and the read of an IMAP file must find what the import found.
_TYPE_OF_SUFFIX = {
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".heic",
                     ".ico"), "image/x-picture"),
    **dict.fromkeys((".txt", ".htm", ".html"), "text/plain"),
}


def inline_document(filename: str | None, mime_type: str | None) -> bool:
    """True when an inline part is a file that a member wants, and no picture
    and no text of the mail. The ONE rule of the three providers (task 6040).

    Apple Mail and many scanners send a PDF or an Office file with
    ``Content-Disposition: inline``, or with a name and no disposition. The
    part must have a name. A picture is not here: Gmail and Outlook show it
    in the body, and IMAP has its own rule (``imap._inline_file``).
    """
    name = str(filename or "").strip().lower()
    kind = str(mime_type or "").split(";", 1)[0].strip().lower()
    if kind in ("", "application/octet-stream"):
        kind = _TYPE_OF_SUFFIX.get(
            "." + name.rpartition(".")[2], "application/octet-stream")
    main = kind.partition("/")[0]
    if (not name or kind in _INLINE_NO_FILE_TYPES or name in _INLINE_NO_FILE_NAMES
            or name.endswith(_INLINE_NO_FILE_SUFFIXES)):
        return False
    if main == "multipart" or (main == "image" and kind not in _DRAWING_TYPES):
        return False
    return main != "message" or kind == "message/rfc822"


def normalize_content_id(value: str | None) -> str:
    """The one form of a Content-ID that a ``cid:`` URL and a part share.

    A part header holds ``<id>``, and RFC 2392 encodes a ``cid:`` URL with
    ``%`` escapes. So the form drops the angle brackets, decodes the escapes
    and uses lower case, as ``gmail._named_cids`` does.
    """
    return unquote(str(value or "")).strip().strip("<>").strip().lower()


@dataclass
class EmailMessage:
    """Normalized email message across all providers."""
    provider_message_id: str
    thread_id: str | None
    folder: str
    # The RFC 5322 Message-ID header — stable across a provider re-key. Outlook
    # changes provider_message_id when a message moves folders, which would
    # otherwise insert a duplicate "ghost" row; the ingest upsert dedupes on this
    # instead. None when the provider doesn't expose it (kept nullable so nothing
    # that omits it breaks).
    internet_message_id: str | None = None
    labels: list[str] = field(default_factory=list)
    from_address: EmailAddress | None = None
    to_addresses: list[EmailAddress] = field(default_factory=list)
    cc_addresses: list[EmailAddress] = field(default_factory=list)
    bcc_addresses: list[EmailAddress] = field(default_factory=list)
    subject: str = ""
    body_text: str = ""
    body_html: str | None = None
    snippet: str = ""
    has_attachments: bool = False
    attachments: list[Attachment] = field(default_factory=list)
    is_read: bool = False
    is_starred: bool = False
    is_flagged: bool = False
    importance: str = "normal"  # 'high' | 'normal' | 'low'
    categories: list[str] = field(default_factory=list)
    # True only when this provider genuinely round-trips user labels/categories,
    # so an empty ``categories`` means "the user removed them" rather than "this
    # provider doesn't report them". Ingest REPLACES the stored categories only
    # when this is set; otherwise it keeps what's already there. Without this,
    # a provider that never fills ``categories`` (generic IMAP, and Gmail before
    # its label-name map existed) silently erased every label the rule engine had
    # applied on the next re-sync — and since ``rules_processed_at`` was already
    # stamped, the rules never re-applied them. See persist._ON_CONFLICT_UPDATE.
    # Task 6640: False too when one label of the mail has an id that Gmail does
    # not list, when the list answer was empty, and when an Outlook item has no
    # ``categories`` key.
    categories_authoritative: bool = False
    # The user label ids of the mail that the label list does not name, while it
    # names others. Then the read can still ADD a label to a stored mail, and it
    # removes none (``scheduler._add_named_labels``, task 6640).
    unnamed_labels: set[str] = field(default_factory=set)
    # The label names that the PROVIDER added and took since its last read, as
    # ``(added, taken)``. The scheduler writes it on a stored mail before the
    # label learner runs. None means that nobody judged this mail.
    label_moves: tuple[set[str], set[str]] | None = None
    # Best unsubscribe target parsed from the List-Unsubscribe header (https
    # one-click preferred, else mailto:). Powers bulk unsubscribe.
    unsubscribe_link: str | None = None
    received_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    # True only on a ``[DELETED]`` marker that a change feed made (WS-17
    # EM-G4b E-B2, review round 1 F3). Only the Gmail history sets it. A
    # marker with it deletes a row in ``drafts``. A real message whose
    # subject is "[DELETED]" never has it, so the rule cannot meet its row.
    deletion_marker: bool = False
    # True when the mail holds a calendar invite part (WS-CAL CE-16b). The
    # Gmail parse sets it from the MIME tree, and the Outlook parse from the
    # Graph message type (CE-16c). The part itself is not stored.
    has_invite_part: bool = False
    # True when the item may only change a stored row, never add one (task
    # 5248). The Outlook parse sets it for an item with no receivedDateTime
    # and no internetMessageId, or with an id that Graph cannot address.
    # ``persist.upsert_message`` then inserts nothing, and it writes only the
    # fields in ``known_state``.
    update_only: bool = False
    # The state fields that an ``update_only`` item really carries, by column
    # name (``is_read``, ``is_flagged``). A field that the item left out is
    # not here, so the update never writes a default over a stored value.
    known_state: dict[str, bool] = field(default_factory=dict)
    # True when ``received_at`` is an estimate and not a date that the
    # provider gave (DIG-4a, task 5378). The Outlook parse sets it for an
    # item with no ``receivedDateTime`` that is not a draft with a
    # ``lastModifiedDateTime``. The upsert then keeps a stored date.
    received_at_estimated: bool = False
    # The ids of ``References`` and then ``In-Reply-To``, each as ``<id>``
    # (task 5648, §25). Only the IMAP parse sets it, and an empty list means
    # "read, and no reference". None means that the provider gives its own
    # thread id (Outlook, Gmail), so the IMAP threading rule never applies.
    thread_refs: list[str] | None = None
    # True when the server can give ``provider_message_id`` to ANOTHER mail
    # later (task 6029). Only the IMAP parse sets it: an IMAP UID names another
    # mail after the server builds the folder again. Gmail and Outlook never
    # use an id twice. ``persist.upsert_message`` then empties the row first.
    provider_id_reusable: bool = False


@dataclass
class EmailFolder:
    """Normalized folder/label."""
    provider_folder_id: str
    name: str
    type: str  # 'system' | 'user'
    message_count: int = 0
    unread_count: int = 0
    # Canonical colour token ('preset0'..'preset24') for user labels, or None
    # when uncoloured. See providers/label_colors.py.
    color: str | None = None


@dataclass
class DeltaShadowReport:
    """The record of one poll of the Graph delta in shadow (WS-17 EM-T4d).

    It holds counts and statuses only: no subject, no address and no link.
    ``both``, ``sweep_only`` and ``delta_only`` count the ids of NEW mail: a
    message received after the end of the last round of its folder. A
    folder in its first round adds to ``seeding`` and to no other count. An
    ``@removed`` item adds to ``removed`` only. ``failed`` counts the folders
    whose delta failed, and ``statuses`` names each failure: the HTTP status,
    or the class of the error."""
    folders: int = 0
    both: int = 0
    sweep_only: int = 0
    delta_only: int = 0
    seeding: int = 0
    removed: int = 0
    failed: int = 0
    statuses: list[str] = field(default_factory=list)


@dataclass
class SyncResult:
    """Result of a sync operation."""
    messages_synced: int = 0
    messages_skipped: int = 0
    new_history_id: str | None = None
    messages: list[EmailMessage] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    # True when ``messages`` is a complete multi-folder snapshot (every folder
    # swept), so the caller may reconcile provider-side deletions: a stored
    # message absent from the snapshot was removed on the provider.  False for
    # incremental syncs (Gmail history, IMAP UIDNEXT) where absence means
    # "unchanged", not "deleted".
    full_snapshot: bool = False
    # True when a sweep folder failed before it read back to the catch-up
    # watermark (EM-T6b fix rounds 2 and 3). The messages above hold what the
    # sweep read. Phase (d) writes them and keeps ``last_synced_at``.
    # ``catch_up_folders`` names those folders.
    catch_up_incomplete: bool = False
    catch_up_folders: list[str] = field(default_factory=list)
    # The record of the Graph delta in shadow (WS-17 EM-T4d), or None when no
    # delta ran. The scheduler logs it. It never changes the fields above.
    delta_report: DeltaShadowReport | None = None
    # A fresh cursor that the provider read because its stored cursor was
    # stale (WS-17 EM-G4b items 5 and 6). Only Gmail sets it. When the sweep
    # back to the watermark read to the end, ``new_history_id`` holds the
    # same value. When the sweep stopped short, ``new_history_id`` is None,
    # so the stale cursor stays and the next cycle sweeps again (E-B1). The
    # scheduler writes this value only when it abandons that catch-up.
    reseed_history_id: str | None = None
    # True when the provider found its cursor stale and swept again (WS-17
    # EM-G4b review round 1 F6). The scheduler then logs the reset with the
    # mailbox id. When ``reseed_history_id`` is None too, the seed failed.
    cursor_reset: bool = False
    # True when a rate limit or the share of the cycle stopped the read after
    # one or more finished pages (WS-17 EM-G4b-f1, D-G4b-f1-2). The messages
    # above are those of the finished pages, and ``new_history_id`` is the
    # end of the last finished page. The scheduler writes both, keeps the
    # watermark and comes back soon. Gmail sets it, and IMAP sets it when a
    # sweep left new mail unread (EM-T6i). Outlook never sets it.
    rate_limited: bool = False


#: The name in ``catch_up_folders`` for user folders that the provider could not
#: list (task 6952). The scheduler counts it (``_count_missing_folders``).
USER_FOLDERS_NAME = "your own folders"

#: The callback that an import calls once, before its first batch, with the
#: count of the messages that it expects to read. ``None`` means "unknown"
#: (WS-17 EM-T6b item 3).
EstimateCallback = Callable[[int | None], Awaitable[None]]

#: The sort key of a message with no ``received_at``: older than any date.
_NO_DATE = datetime.min.replace(tzinfo=UTC)


def _aware(value: datetime) -> datetime:
    """``value`` with a time zone. A naive value is read as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def received_key(msg: EmailMessage) -> datetime:
    """The time of *msg* for a newest-first order, always with a time zone.

    A message with no date sorts as the oldest."""
    return _NO_DATE if msg.received_at is None else _aware(msg.received_at)


class BaseEmailProvider(ABC):
    """Abstract email provider interface."""

    #: The moment of ``time.monotonic()`` when the caller of a send stops to
    #: wait, or None for no such moment (task 7265). The send route sets it. A
    #: send that starts later goes out after the member read a failure, and the
    #: member then sends it again.
    send_by: float | None = None

    def send_time_left(self, most: float) -> float:
        """The seconds that this send may still take, *most* at most."""
        if self.send_by is None:
            return most
        return min(most, self.send_by - time.monotonic())

    #: True when ``import_batches`` reads every folder of the sweep, so its
    #: messages are a full snapshot of each folder back to the floor. The
    #: deep sync of a member act then reconciles deletions from it (EM-T6b).
    import_full_snapshot: bool = False

    #: True when that reconcile leaves out each row in drafts (WS-17 EM-G5b
    #: item 9). Gmail gives a draft a new message id at each update, so a
    #: missing draft id proves no delete. The scheduler reads it with
    #: ``getattr``, so a fake that does not subclass this class gets False.
    import_reconcile_skips_drafts: bool = False

    #: True when the provider gives a message a new id when it moves, so the
    #: ingest upsert may move the one row of a Message-ID to the new id
    #: (``persist.upsert_message(reclaim=...)``). Only Outlook does that.
    #: Gmail never changes an id, and two Gmail messages can hold one
    #: Message-ID, so a reclaim would fold them into one row (D-EM-34, GM-2).
    #: A caller reads it with ``getattr(provider, "REKEYS_MESSAGE_IDS",
    #: False)``, because some test fakes do not subclass this class.
    REKEYS_MESSAGE_IDS: bool = False

    #: True when :meth:`forward_message` forwards a message at the provider,
    #: so its files never pass through Metorite (``email_app_master_plan.md``
    #: §15). Only Outlook does. The forward route reads it with ``getattr``,
    #: because some test fakes do not subclass this class.
    forwards_natively: bool = False

    #: True when :meth:`trash_message` takes the stored Message-ID of the
    #: mail as ``message_id=`` and refuses a mail with another one (task
    #: 4095, ``email_app_master_plan.md`` §18.13.3). Only IMAP does, because
    #: an IMAP UID can name another mail after a change of UIDVALIDITY. Call
    #: the trash through :func:`trash_checked`, which reads this flag.
    TRASH_CHECKS_MESSAGE_ID: bool = False

    #: True when a stored id can name another mail, so a read of a stored mail
    #: needs its proof (task 6066). Only IMAP. Call :func:`read_stored_mail`.
    READS_CHECK_STORED_MAIL: bool = False

    #: The ``max_days`` of the floor of this mailbox (WS-17 HIST-1). The
    #: scheduler sets it from ``window_policy.window_max_days(row)`` before
    #: each sync. A provider that clamps a floor again, such as the IMAP
    #: import, passes it to ``import_window.sync_floor``. The default is the
    #: floor of a mailbox with no chosen window.
    window_max_days: int = CEILING_DAYS

    #: The day of the choice, for an import that is not finished (WS-17 EM-T6g
    #: part A). The scheduler sets it from ``import_window.choice_anchor``
    #: before each sync, and a provider that clamps its floor again passes it
    #: to ``import_window.sync_floor``. None for each other sync.
    import_anchor: datetime | None = None

    #: The floor that the last :meth:`import_batches` really read to, when it
    #: is not the ``since`` that the call gave (WS-17 EM-T6g). Only a provider
    #: that clamps its floor again sets it, such as IMAP. The end of an import
    #: writes the later of the two (``scheduler._run_import``).
    import_floor: datetime | None = None

    #: True when :meth:`import_batches` reads all mail in one list, whatever
    #: the folder. Only Gmail does (WS-17 EM-T6h).
    import_reads_all: bool = False

    #: The stored folder names, in lower case, that the last :meth:`import_batches` found mail
    #: in, once it gave its first batch (WS-17 EM-T6h). A Hard resync deletes
    #: the mail of these folders only. So a folder that did not open, that was
    #: empty, or whose name two folders share stays out. A provider with
    #: ``import_reads_all`` leaves it empty.
    import_folders: frozenset[str] = frozenset()

    #: The mailbox that the last :meth:`import_batches` read for each name of
    #: ``import_folders``, when the stored id of a mail names its mailbox. Only
    #: IMAP does (``<mailbox>:<uid>``, task 4100). A server can have two Sent
    #: folders over time, and both are ``sent`` here. So a Hard resync deletes
    #: a mail only when its id names the mailbox that is read now.
    import_mailboxes: dict[str, str] | None = None

    #: True for the import of a Hard resync (WS-17 EM-T6h). That act deleted
    #: the mail, so :meth:`import_batches` raises where another import skips a
    #: folder or a mail that a later cycle can still read. The scheduler sets
    #: it from ``_waits_for_folders``, and ``hard_resync`` sets it for the
    #: first batch, before the delete.
    import_waits_for_all: bool = False

    #: False when :meth:`estimate_window` gives a rough count, so the step
    #: says "about" (WS-17 EM-S7, §14.4.5 item 3). The estimate route reads it
    #: with ``getattr``.
    ESTIMATE_EXACT: bool = True

    #: The most counts of :meth:`estimate_window` that may run at once on one
    #: provider. The route runs at most 4. A provider with one connection that
    #: takes one command at a time sets 1.
    ESTIMATE_COUNTS_AT_ONCE: int = 4

    def __init__(self, credentials: dict[str, Any]):
        self.credentials = credentials

    def credentials_dirty(self) -> bool:
        """Whether the in-memory credentials changed (e.g. token refresh).

        Providers that rotate OAuth tokens override this so the caller can
        persist the refreshed credentials back to storage.  Defaults to False
        for providers (like IMAP) that never mutate their credentials.
        """
        return False

    def export_credentials(self) -> dict[str, Any]:
        """Return the current credentials for persistence after a refresh."""
        return self.credentials

    @abstractmethod
    async def authenticate(self) -> bool:
        """Validate credentials and obtain an access token.

        Returns True if authentication succeeded.
        """
        ...

    @abstractmethod
    async def list_folders(self) -> list[EmailFolder]:
        """List all folders/labels for the account."""
        ...

    @abstractmethod
    async def list_messages(
        self,
        folder: str = "INBOX",
        query: str | None = None,
        max_results: int = 50,
        page_token: str | None = None,
    ) -> tuple[list[EmailMessage], str | None]:
        """List email headers (without full body) for a folder.

        Returns (messages, next_page_token).
        """
        ...

    @abstractmethod
    async def get_message(self, provider_message_id: str) -> EmailMessage:
        """Get full email message including body."""
        ...

    async def get_reply_to(
        self, provider_message_id: str, *,
        folder: str | None = None, message_id: str | None = None,
    ) -> list[str]:
        """The Reply-To addresses of one message, or ``[]`` when it names none.

        The reply card of the chat (EM-CR, ``email_app_master_plan.md`` §18)
        sends a reply to the Reply-To when the mail has one, as a mail app
        does. The sync stores no Reply-To, so the card asks the provider for
        the one message it answers. The default names none, and the reply
        goes to the sender. Gmail, Outlook and IMAP read the one header.

        *folder* is the stored canonical folder, and *message_id* the stored
        Message-ID. A provider whose message id is unique in one folder only
        (IMAP) reads that folder, and names no Reply-To unless the message it
        read has that Message-ID (security review of #1191).
        """
        return []

    async def get_message_body(self, provider_message_id: str) -> EmailMessage:
        """The message, for a caller that reads its body only.

        The HTML route of the reading pane calls it (WS-17 EM-S1). The
        default reads :meth:`get_message`. A provider whose full read costs
        more, as Outlook's does, reads the body alone.
        """
        return await self.get_message(provider_message_id)

    @abstractmethod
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
        """Send an email. Returns the provider message ID of the sent message.

        ``attachments`` is a list of ``{"filename", "content" (bytes),
        "mime_type"}`` dicts to attach to the outgoing message.

        ``reply_to_message_id`` / ``thread_id`` carry threading intent. Their
        exact meaning is provider-specific (Gmail threads by ``thread_id``,
        Outlook replies to ``reply_to_message_id``, IMAP sets In-Reply-To from
        whichever is given) — callers should pass both when replying and let the
        provider use what it needs."""
        ...

    async def forward_message(
        self,
        provider_message_id: str,
        to: list[str],
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        comment: str = "",
        subject: str | None = None,
    ) -> str | None:
        """Forward a message at the provider, with ALL of its files.

        Only a provider with :attr:`forwards_natively` implements it. The
        provider keeps the files, so a forward of any size sends no byte
        through Metorite. Returns the provider id of the sent mail, or None.
        """
        raise NotImplementedError(f"{type(self).__name__} has no native forward")

    @abstractmethod
    async def modify_message(
        self,
        provider_message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> None:
        """Modify labels/read-state on a message."""
        ...

    @abstractmethod
    async def trash_message(self, provider_message_id: str) -> str | None:
        """Move message to trash.

        Returns the message's new provider id if the operation re-keys it
        (e.g. Outlook /move issues a new id), otherwise ``None``.
        """
        ...

    async def apply_flags(
        self,
        provider_message_id: str,
        *,
        is_read: bool | None = None,
        is_starred: bool | None = None,
        is_flagged: bool | None = None,
    ) -> None:
        """Push read/star/flag state changes to the provider (two-way sync).

        Default implementation is a no-op so providers that don't support a
        given flag (e.g. IMAP stars) degrade gracefully.  Gmail/Outlook override.
        """
        return None

    async def move_to_folder(
        self, provider_message_id: str, folder: str
    ) -> str | None:
        """Move a message to the given folder on the provider.

        ``folder`` is a canonical key (inbox/archive/trash/junk/...) or the
        name of a user folder, in its own case. The default is a no-op, and
        IMAP keeps it. Gmail changes labels, and Outlook calls ``/move``
        (WS-17 EM-G3b item 11).

        Returns the message's new provider id if the move re-keys it (Outlook
        /move returns a fresh id), otherwise ``None`` (id unchanged).
        """
        return None

    def folder_after_move(self, name: str) -> str | None:
        """The folder key that a move to ``name`` leaves the message in.

        WS-17 EM-G3b item 4 (``email_app_master_plan.md`` §12.3.4). A caller
        stores this key in the local row, so the row matches the next parse.
        It makes no network call. ``None`` means that the provider refuses
        the move. The base returns ``canonical_folder(name)``. Gmail files a
        user label as ``archive`` (O-GM-1). Call it through
        :func:`local_folder_after_move`, because some test fakes do not
        subclass this class.

        §21 fix round 1 (P1-a): a move INTO Sent or Drafts is refused for
        every provider. Mail cannot be moved into Sent, and a row that a move
        files there would read as mail the member sent.
        """
        key = canonical_folder(name)
        return None if key in MOVE_REFUSED_FOLDERS else key

    # Canonical bulk actions, shared by every provider so callers name them once.
    BULK_ACTIONS = ("archive", "trash", "read", "unread", "star", "unstar")

    async def bulk_apply(
        self, provider_message_ids: list[str], action: str,
        failed_out: list[str] | None = None,
        *, message_ids: dict[str, str | None] | None = None,
    ) -> dict[str, str]:
        """Apply one of :attr:`BULK_ACTIONS` to many messages.

        Returns ``{old_provider_id: new_provider_id}`` for messages the provider
        re-keyed (Outlook ``/move`` mints a fresh id); callers MUST persist those
        or every follow-up action on the message 404s until the next full sync.

        ``failed_out``, when given, collects the ids this could NOT apply. One
        failed message never aborts the rest — at 10,000 messages a single 404 on
        a since-deleted mail would otherwise strand the other 9,999 half-applied
        — but swallowing the failure entirely was its own bug: the local mirror
        had already been written, so the caller believed a message was archived
        that the provider still had in the inbox, and the next sync silently
        pulled it back. Callers that care pass a list and retry what's in it.

        The default walks the per-message API one call at a time — correct
        everywhere, slow at volume. Providers with a native batch endpoint
        override this (see :class:`GmailProvider`).

        ``message_ids`` maps each provider id to the stored Message-ID of its
        row (task 4095). A trash passes it through :func:`trash_checked`, so
        an IMAP id with no entry fails and lands in ``failed_out``.
        """
        rekeys: dict[str, str] = {}
        for pmid in provider_message_ids:
            try:
                new_id: str | None = None
                if action == "archive":
                    new_id = await self.move_to_folder(pmid, "archive")
                elif action == "trash":
                    new_id = await trash_checked(
                        self, pmid, (message_ids or {}).get(pmid))
                elif action in ("read", "unread"):
                    await self.apply_flags(pmid, is_read=action == "read")
                elif action in ("star", "unstar"):
                    await self.apply_flags(pmid, is_starred=action == "star")
                else:
                    raise ValueError(f"unknown bulk action {action!r}")
                if new_id and new_id != pmid:
                    rekeys[pmid] = new_id
            except Exception as exc:  # noqa: BLE001
                if failed_out is not None:
                    failed_out.append(pmid)
                logger.warning(
                    "provider.bulk_apply_item_failed provider=%s action=%s "
                    "pmid=%s error=%s",
                    self.__class__.__name__, action, pmid, str(exc)[:120],
                )
        return rekeys

    async def create_folder(self, name: str) -> EmailFolder:
        """Create (or reuse) a folder named ``name`` and return it normalized.

        Default raises NotImplementedError so callers can log and skip on
        providers without a folder concept.  Outlook creates a mail folder;
        Gmail creates a label; IMAP creates a mailbox.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support creating folders"
        )

    async def create_filter(
        self,
        *,
        from_email: str,
        archive: bool = True,
        label: str | None = None,
    ) -> str | None:
        """Create a provider-native filter so FUTURE mail from ``from_email`` is
        auto-archived (skips the inbox) and optionally labeled.

        Returns a provider filter/rule id, or ``None`` when the provider has no
        filter concept (generic IMAP) or the filter already exists. Gmail
        creates a settings filter; Outlook creates an Inbox message rule. When
        this returns ``None`` the server-side ``_maybe_auto_archive`` sweep is
        the fallback that keeps the inbox clean on each sync.
        """
        return None

    async def delete_filter(self, filter_id: str) -> None:
        """Remove a previously-created auto-archive filter/rule by its id.

        Called when a sender is re-approved ("Keep") so future mail stops being
        auto-archived at the provider. Default no-op for providers without
        filters; an already-missing filter is ignored."""
        return None

    async def list_filters(self) -> list[dict[str, Any]]:
        """The provider-native inbox rules/filters, read-only, as plain dicts:

        ``{id, name, enabled, from_addresses: [str], summary: [str]}``

        ``summary`` is a list of human tokens describing conditions beyond the
        sender plus the rule's actions (e.g. ``["subject contains 'invoice'",
        "move to folder", "mark read"]``). Used to DISPLAY upstream rules in the
        app's rules screen — never to mutate them. Default: empty, for
        providers with no filter concept or no read scope.
        """
        return []

    async def list_labels(self) -> list[dict[str, str | None]]:
        """User-applicable labels/categories as ``{name, color}`` dicts.

        ``color`` is a canonical preset token ('preset0'..'preset24') or None.
        Gmail = user labels, Outlook = master categories.  Default (e.g. generic
        IMAP, which has no label concept) returns nothing.
        """
        return []

    def label_name(self, label_id: str) -> str | None:
        """The name of one entry of ``EmailMessage.labels``, with no call. The
        entry is the name itself, except for Gmail."""
        return label_id

    async def labels_listed_now(self, label_ids: set[str]) -> dict[str, str]:
        """``{label id: name}`` of those *label_ids* that the mailbox still
        lists, from ONE read of its list now (task 6640).

        ``{}`` when the provider has no list or gave no honest answer. The
        scheduler asks after a sync in which a label went, so an answer from a
        cache would be wrong here. It never raises.
        """
        return {}

    async def set_labels(
        self,
        provider_message_id: str,
        add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> None:
        """Apply/remove labels (by name) on a message; creating labels if needed.

        Default is a no-op so providers without labels degrade gracefully.
        """
        return None

    async def message_labels(self, provider_message_id: str) -> set[str] | None:
        """The label names that the message wears at the provider NOW, or None
        when the provider says that the message does not exist. Any other
        failure raises.

        The sweep of refused labels asks this before it writes (task 6501), so
        it never writes over a label that the member set in the mail client.
        The default is for a provider with no labels: none are worn."""
        return set()

    # True only where fetch_label_assignments below is really implemented.
    # Callers MUST branch on this rather than on an empty result: "{}" from a
    # provider that cannot read labels back is indistinguishable from "{}"
    # meaning the mailbox genuinely has no labels, and reporting the second
    # when the first is true tells the user their labels are gone when they are
    # sitting right there upstream.
    SUPPORTS_LABEL_READBACK: bool = False

    async def fetch_label_assignments(
        self, max_pages: int = 20,
    ) -> dict[str, list[str]]:
        """``{provider_message_id: [label name, …]}`` for the whole mailbox.

        The cheap way to answer "which of my messages carry which labels" without
        re-downloading a single message body — Gmail can list message IDs per
        label, so this costs roughly one paged request PER LABEL rather than per
        message.

        Exists to repair local state: labels live upstream, and a mailbox whose
        stored ``categories`` were lost (see EmailMessage.categories_
        authoritative) can be restored from this in seconds instead of forcing a
        full deep re-sync. Default {} for providers with no label concept —
        guard with ``SUPPORTS_LABEL_READBACK`` before believing that empty.
        """
        return {}

    async def set_label_color(self, name: str, color: str) -> None:
        """Set a label/category's colour (canonical 'presetN' token).

        Creates the label/category if it doesn't exist yet so the colour
        sticks.  Default is a no-op for providers without label colours.
        """
        return None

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
        """Create a DRAFT message (not sent) on the provider; return its id.

        ``cc`` / ``bcc`` (optional): additional recipients stored ON the draft, so
        a draft with a Cc survives a reopen/edit instead of silently losing it (the
        reason the composer used to fall back to a full send for any Cc'd reply).

        ``attachments`` (optional): a list of ``{"filename": str, "content":
        bytes, "mime_type": str}`` to attach to the draft.

        ``exact_to`` (keyword only, WS-17 EM-T10 item 6): the To of a reply
        draft is ``to`` exactly. Only the composers pass it, through
        ``PUT /email/drafts``, because the member typed that To. Outlook then
        writes ``toRecipients`` over the To that ``createReply`` set. With the
        default, a reply keeps the To of the provider, so a Reply-To address
        stays. Gmail and IMAP build ``to`` into the mail, so they ignore it.

        Used by Assistant reply/forward/draft rule actions. Raises
        NotImplementedError if the provider doesn't support drafts so the caller
        can log and skip rather than fail the whole rule.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support drafts"
        )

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
        """Update an existing draft in place; return the (possibly new) draft id.

        ``thread_id`` (when the provider needs it, e.g. Gmail) keeps the draft
        attached to its conversation across the update — omitting it would strip
        the draft's threading. Providers that thread implicitly ignore it.

        ``attachments`` (optional, same ``{"filename", "content", "mime_type"}``
        shape as ``create_draft``): files to add to the draft. Callers pass these
        only once, at the explicit pre-send save — the debounced auto-save omits
        them — so providers may add them unconditionally without duplicating.

        Default raises NotImplementedError so callers can fall back to creating a
        fresh draft on providers without an update primitive.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support updating drafts"
        )

    async def send_draft(self, draft_id: str) -> str | None:
        """Send an existing draft natively (Drafts → Sent), no duplicate.

        Default raises NotImplementedError so callers can fall back to sending a
        fresh message and deleting the draft.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support sending drafts"
        )

    async def get_draft_recipients(self, draft_id: str) -> dict[str, list[str]]:
        """The To, Cc and Bcc that the PROVIDER draft holds now.

        Keys ``to``, ``cc`` and ``bcc``, each a list of addresses. WS-17
        EM-T13b-1 review round 2: an unsigned draft send of the email
        assistant compares them with the card before ``send_draft``. The
        provider draft can differ from the local row: ``createReply`` sets a
        Reply-To, and a member can add a Bcc in the mail app. A read that
        fails raises, and the caller sends nothing.

        Default raises NotImplementedError. A provider without it (IMAP) has
        no native ``send_draft`` either, so its caller sends from the row.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not read draft recipients"
        )

    async def seed_cursor(self) -> str | None:
        """The cursor of the mailbox at this moment, or None.

        WS-17 EM-G4b (E-B3). ``_sync_cycle`` calls it BEFORE an import when
        the mailbox has no cursor, and the sweep after the import then reads
        each change from it. A change made during the import is not lost.
        A provider with no cursor to seed keeps this default, so Outlook and
        IMAP see no change. Gmail reads ``users.getProfile``.
        """
        return None

    @abstractmethod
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
        """Incremental sync — fetch new/updated messages since history_id.

        If history_id is None, performs an initial full sync.  ``deep`` requests
        the one-time deep backfill (page each folder back to ``since``); when
        False the sync stays shallow/incremental.  ``since`` is the import floor.
        The scheduler passes it on every sync, deep or shallow (EM-T6a).
        Providers that support a server-side date filter use it.

        ``catch_up`` is the watermark of the recurring sweep after a pause
        (WS-17 EM-T6b item 9, D-EM-13). A provider that pages newest first
        reads more pages while its last page holds only mail newer than it.
        A provider with an incremental cursor ignores it.

        ``delta_shadow`` runs the Graph delta of Outlook in shadow after the
        sweep (WS-17 EM-T4d). The sweep stays the one writer. Gmail and IMAP
        ignore it.
        """
        ...

    async def import_batches(
        self,
        since: datetime | None,
        until: datetime | None = None,
        size: int = 100,
        *,
        on_estimate: EstimateCallback | None = None,
    ) -> AsyncIterator[list[EmailMessage]]:
        """The import of a mailbox, in lists of up to ``size`` messages.

        WS-17 EM-T6b item 1. Each list is newest first, and the lists in
        sequence are newest first across every swept folder. The import reads
        no message older than ``since``, and none newer than ``until`` when
        ``until`` is set. A resume passes the point that it reached as
        ``until``.

        ``on_estimate`` is awaited at most once, before the first list. This
        default never calls it. It calls ``sync_messages(deep=True,
        since=since)``, drops each message newer than ``until``, sorts and
        cuts. IMAP uses it. Outlook merges its folders page by page, and
        Gmail pages one list of all mail (WS-17 EM-G5a).
        """
        size = max(size, 1)
        result = await self.sync_messages(deep=True, since=since)
        top = None if until is None else _aware(until)
        kept = [m for m in result.messages
                if top is None or m.received_at is None or received_key(m) <= top]
        kept.sort(key=received_key, reverse=True)
        for start in range(0, len(kept), size):
            yield kept[start:start + size]

    async def estimate_window(
        self, since: datetime, until: datetime | None = None,
    ) -> int | None:
        """The count of the mail that an import from ``since`` would read.

        WS-17 EM-S7 and HIST-1 (``email_app_master_plan.md`` §14.4.5 item 3,
        §14.6.7). It counts the folders of the import, from ``since``, and
        below ``until`` when ``until`` is set. So a count can cover only the
        new history of an extend (§14.4.5b). It reads and writes no database
        row. A failed request raises. This default knows no count and gives
        None, and the route then answers ``messages: null``.
        """
        return None

    async def close_open_connection(self) -> None:
        """Close a connection that this provider holds open, with no wait.

        The estimate route calls it in a ``finally``, after a count that
        succeeded, failed or timed out (WS-17 HIST-1). An HTTP provider
        holds no connection of its own, so this default does nothing. IMAP
        logs out."""
        return None

    @abstractmethod
    async def get_attachment(
        self, provider_message_id: str, provider_attachment_id: str
    ) -> bytes:
        """Download an attachment's raw bytes."""
        ...

    async def save_attachment(
        self, provider_message_id: str, provider_attachment_id: str, out: Any,
        *, max_bytes: int,
    ) -> int:
        """Write the raw bytes of an attachment to the open file *out* (task 6227).

        It returns the count of bytes. Past *max_bytes* it raises
        :func:`file_too_large`. This default reads the whole file with
        :meth:`get_attachment`, and then writes it. A provider that can send
        the file in parts overrides it, so a large file is never whole in memory.
        """
        data = await self.get_attachment(provider_message_id, provider_attachment_id)
        if len(data) > max_bytes:
            raise file_too_large()
        await asyncio.to_thread(out.write, data)
        return len(data)

    async def get_inline_images(
        self, provider_message_id: str, *, max_count: int, max_bytes: int,
        max_total: int,
    ) -> InlineRead:
        """The inline parts of one message that can be pictures.

        The reading pane shows ``<img src="cid:...">`` through the gateway
        route ``GET /email/messages/{id}/inline`` (WS-17, the inline images
        fix, ``email_app_master_plan.md`` §16.6). The route calls this once
        for each message and caches each part. It reads at most *max_count*
        parts, and it skips a part over *max_bytes*. It stops choosing parts
        when their sizes reach *max_total*, before it reads any bytes. A part
        with no Content-ID is not in the list.

        The default gives no part, so a provider with no override (IMAP)
        shows the alt text, as before.
        """
        return InlineRead()


def trash_checks_message_id(provider: Any) -> bool:
    """True when the trash of ``provider`` checks the stored Message-ID.

    Task 4095 (§18.13.3). It reads :attr:`BaseEmailProvider.TRASH_CHECKS_MESSAGE_ID`
    and asks for ``True`` itself, because an attribute of a ``MagicMock`` fake
    is a mock and not ``True``."""
    return getattr(provider, "TRASH_CHECKS_MESSAGE_ID", False) is True


async def trash_checked(
    provider: Any, provider_message_id: str, message_id: str | None,
) -> str | None:
    """Trash one mail, with its stored Message-ID when the provider checks it.

    Task 4095 (§18.13.3). Each caller that has the row of the mail calls the
    trash through this function. IMAP gets ``message_id=``, and it raises,
    and moves nothing, when the mail at the UID has another Message-ID or
    when ``message_id`` is empty. Gmail and Outlook get the call as before,
    so their signature and each test fake stay as they are."""
    if trash_checks_message_id(provider):
        return await provider.trash_message(provider_message_id, message_id=message_id)
    return await provider.trash_message(provider_message_id)


#: Task 4095 (``email_app_master_plan.md`` §18.13.3): the stored Message-ID
#: of a row. An IMAP row from before task 4100 keeps it as the thread id and
#: leaves ``internet_message_id`` empty, so the read falls back to
#: ``thread_id``, as ``reply_card._read_reply_to`` does.
#:
#: Task 4100: a Drafts or Sent row reads no ``thread_id``. The IMAP parse puts
#: the In-Reply-To of the parent in ``thread_id`` when a mail has no
#: Message-ID, and an old Drafts or Sent row holds a bare UID that can name
#: that parent in INBOX. So such a row gives NULL, and its trash moves nothing.
#: Since task 4100 the parse stores the mail's own Message-ID in
#: ``internet_message_id``, which wins for each folder. The gate names the
#: folders and not ``inbox``, because the delete route and the bulk route
#: write ``folder = 'trash'`` before this read. Known limit: an old Drafts or
#: Sent row that those two routes trash has already lost its folder here.
STORED_MESSAGE_ID_EXPR = (
    "COALESCE(NULLIF(internet_message_id, ''),"
    " CASE WHEN LOWER(COALESCE(folder, '')) NOT IN ('drafts', 'draft', 'sent')"
    " THEN thread_id END)")

#: The columns that :meth:`StoredMail.of` reads. A Sent row with the id
#: ``<mailbox>:<uid>`` names a mail of that mailbox (``_rekey_legacy_imap_rows``),
#: so its ``thread_id`` counts too. A read of it needs the arrival date as well.
STORED_MAIL_COLUMNS = (
    f"internet_message_id AS own_id, COALESCE({STORED_MESSAGE_ID_EXPR},"
    " CASE WHEN LOWER(folder) = 'sent' AND provider_message_id ~ ':[0-9]+$'"
    " THEN thread_id END) AS message_id, received_at")


@dataclass(frozen=True)
class StoredMail:
    """What a row says about its mail, so that a read can prove that the mail
    at the stored id is the same one (task 6066)."""

    #: The Message-ID of the mail, or None when the row holds none for sure.
    own_id: str | None = None
    #: :data:`STORED_MESSAGE_ID_EXPR`. With no ``own_id`` it can name the parent.
    message_id: str | None = None
    #: The INTERNALDATE of the mail, as the import stored it.
    received_at: datetime | None = None

    @classmethod
    def of(cls, row: Any) -> StoredMail:
        return cls(getattr(row, "own_id", None), getattr(row, "message_id", None),
                   getattr(row, "received_at", None))


def reads_check_stored_mail(provider: Any) -> bool:
    """True when a read of a stored mail of ``provider`` needs its
    :class:`StoredMail`. It asks for ``True`` itself, because an attribute of a
    ``MagicMock`` fake is a mock."""
    return getattr(provider, "READS_CHECK_STORED_MAIL", False) is True


async def read_stored_mail(
    provider: Any, provider_message_id: str, stored: StoredMail | None, *,
    body_only: bool = False, search: bool = True,
) -> EmailMessage:
    """The full mail of one stored row. THE one read of it (task 6066).

    A UID of IMAP can name another mail after the server built the folder
    again. So IMAP raises :class:`ProviderFileRefused` when nothing proves that
    the mail is the one of ``stored``, and the caller then shows and stores no
    text. With ``search`` it looks for a mail that moved. The id of Gmail and of
    Outlook is stable, so they get the call as before. ``body_only`` is for
    them."""
    if reads_check_stored_mail(provider):
        return await provider.get_checked_message(
            provider_message_id, stored or StoredMail(), search=search)
    if body_only:
        return await provider.get_message_body(provider_message_id)
    return await provider.get_message(provider_message_id)


def local_folder_after_move(provider: Any, name: str) -> str | None:
    """The folder key that the local row stores after a move to ``name``.

    WS-17 EM-G3b item 6 (``email_app_master_plan.md`` §12.3.4). The one
    reader of :meth:`BaseEmailProvider.folder_after_move`. A provider that is
    no ``BaseEmailProvider`` gets ``canonical_folder(name)``: an ``AsyncMock``
    fake would return a coroutine, and a plain fake has no such method.
    ``None`` means that the provider refuses the move, so the caller writes
    nothing.
    """
    key = canonical_folder(name)
    if key in MOVE_REFUSED_FOLDERS:
        # §21 fix round 1 (P1-a): for every provider, before any override.
        return None
    if isinstance(provider, BaseEmailProvider):
        return provider.folder_after_move(name)
    return key
