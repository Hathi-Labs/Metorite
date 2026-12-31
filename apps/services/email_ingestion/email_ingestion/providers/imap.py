"""IMAP/SMTP email provider.

Uses standard IMAP (imaplib) for receiving and SMTP (smtplib) for sending.
Supports any IMAP-capable email server: Gmail app passwords, Microsoft 365
basic auth, WP Mail SMTP, Brevo SMTP relay, self-hosted, etc.

Credentials JSON shape for generic IMAP accounts:
  {
    "imap_host": "imap.example.com",
    "imap_port": 993,
    "imap_username": "user@example.com",
    "imap_password": "...",
    "imap_use_ssl": true,
    "smtp_host": "smtp.example.com",
    "smtp_port": 587,
    "smtp_username": "user@example.com",
    "smtp_password": "...",
    "smtp_use_starttls": true
  }

The import by date (task 5225, ``email_app_master_plan.md`` §10.4.18):

* ``import_batches`` searches INBOX and Sent with ``UID SEARCH SINCE`` on the
  floor of ``import_window.sync_floor``, orders the mails of both by their
  internal date, and reads them newest first in batches. A resume passes the
  date that it reached. A change of UIDVALIDITY plans the rest again, by date.
  A mail of Sent gets the id ``<mailbox>:<uid>`` (task 4100). It reads no
  Drafts.
* ``sync_messages`` reads each new UID of INBOX after the cursor. With no
  cursor it reads the newest mails, and the mail since the catch-up watermark.
  It reads no Sent.
* ``list_messages`` pages older mail for "Load older", down to the ceiling.

``SINCE`` and ``BEFORE`` compare the date of the internal date and not its
time or zone. So each search takes one day of margin on each side, and the
exact test runs on the internal date.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import email as email_lib
import imaplib
import logging
import re
import smtplib
import socket
import ssl
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from email.header import decode_header
from email.mime.text import MIMEText
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple

from acb_common.brand import product_name
from acb_common.linear_text import decode
from acb_common.public_address import PublicAddressRefused, pinned_public_address

from .. import import_window
from ..addresses import (
    first_raw_header,
    parse_address_list,
    parse_sender,
    raw_header_values,
    reply_addresses,
)
from ..imap_threads import (
    MAX_REFS,
    imap_threading_on,
    own_ref,
    reference_ids,
    thread_key,
)
from ..mail_policy import parse_mail
from .base import (
    SEND_MIN_S,
    Attachment,
    BaseEmailProvider,
    EmailFolder,
    EmailMessage,
    EstimateCallback,
    ProviderFileRefused,
    ProviderMailTooLarge,
    ProviderTooSlow,
    StoredMail,
    SyncResult,
    canonical_folder,
    find_unsubscribe_link_in_html,
    inline_document,
    mail_work,
    received_key,
    sign_in_fault,
)

#: The provider name in the text of a sign-in check that got no answer.
_SIGN_IN_NAME = "IMAP"

_log = logging.getLogger(__name__)


#: The most new mails that one recurring sweep reads (task 5225). The cursor
#: stops at the last UID that it read, so the next sweep reads the rest.
SWEEP_MAX_MAILS = 500

#: The UIDs of one date FETCH of the import plan.
_PLAN_CHUNK = 500

#: A change of UIDVALIDITY plans an import again at most this often in one run.
#: After that the run fails, and the next cycle resumes it by date.
IMPORT_REPLANS = 3

#: The month names of an IMAP date. ``strftime('%b')`` follows the locale.
_IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

#: The items of a full read. ``BODY.PEEK`` leaves the mail unread.
_FULL_ITEMS = "(UID FLAGS INTERNALDATE BODY.PEEK[])"


#: The wait of one IMAP socket step, in seconds. A stored ``imap_timeout`` is
#: member-controlled data, so :func:`_clamp_timeout` keeps it in this range.
_TIMEOUT_MIN_S = 5.0
_TIMEOUT_MAX_S = 60.0
_TIMEOUT_DEFAULT_S = 30.0

#: The login test of a new mailbox runs on THIS small pool and never on the
#: shared default executor, so a host that never answers cannot starve the
#: gateway. Four workers bound the harm, and the route refuses more at once.
LOGIN_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="imap-login")


def _clamp_timeout(raw: Any) -> float:
    """The IMAP step timeout: a number in 5..60 s, else 30. Booleans, text,
    NaN and infinity are ignored."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return _TIMEOUT_DEFAULT_S
    if raw != raw or raw in (float("inf"), float("-inf")):
        return _TIMEOUT_DEFAULT_S
    return max(_TIMEOUT_MIN_S, min(_TIMEOUT_MAX_S, float(raw)))


class _Deadline:
    """A wall-clock limit for the whole connect and login.

    The socket timeout is per read, so a server that sends one byte every few
    seconds would hold a worker for ever. This timer shuts the socket down at
    the deadline, and the blocked read or handshake then fails at once.

    ⚠️ ``SSLContext.wrap_socket`` DETACHES the plain socket (its fileno
    becomes -1), so a shutdown of the old object fails with EBADF. After a
    wrap the caller must call :meth:`repoint` with the SSL socket that
    ``wrap_socket`` returned. :func:`_wrap_tls` does both steps."""

    def __init__(self, seconds: float | None, *, from_now: bool = False) -> None:
        self._seconds = seconds
        #: With ``from_now`` the time of the TCP connect counts too (task 7265).
        self._end = (time.monotonic() + seconds
                     if from_now and seconds is not None else None)
        self._timer: threading.Timer | None = None
        self._sock: socket.socket | None = None
        self.expired = False

    def remaining(self, step: float) -> float:
        return step if self._seconds is None else max(0.1, min(step, self._seconds))

    def arm(self, sock: socket.socket) -> None:
        self._sock = sock
        if self._seconds is None or self._timer is not None:
            return
        left = (self._seconds if self._end is None
                else max(0.1, self._end - time.monotonic()))
        self._timer = threading.Timer(left, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def repoint(self, sock: socket.socket) -> None:
        """Aim the timer at a new socket, for example the one after TLS."""
        self._sock = sock
        if self.expired:  # the timer fired between the wrap and this call
            self._kill(sock)

    def _kill(self, sock: socket.socket) -> None:
        for act in (lambda: sock.shutdown(socket.SHUT_RDWR), sock.close):
            try:
                act()
            except OSError as exc:  # EBADF here means a detached socket
                _log.debug("imap.deadline.close_failed errno=%s", exc.errno)

    def _expire(self) -> None:
        self.expired = True
        sock = self._sock
        if sock is not None:
            self._kill(sock)

    def cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()


def _pinned_socket(ip: str, port: int, timeout: float, deadline: _Deadline) -> socket.socket:
    """Connect to the CHECKED address (``ip``), never to the name again."""
    sock = socket.create_connection((ip, port), deadline.remaining(timeout))
    deadline.arm(sock)
    return sock


def _wrap_tls(
    sock: socket.socket, context: ssl.SSLContext, hostname: str, deadline: _Deadline,
) -> ssl.SSLSocket:
    """TLS over a pinned socket, with the certificate checked against the NAME.

    The handshake is a separate step, so the deadline can aim at the SSL
    socket before it blocks (``wrap_socket`` has detached the plain one)."""
    tls = context.wrap_socket(
        sock, server_hostname=hostname, do_handshake_on_connect=False)
    deadline.repoint(tls)
    tls.do_handshake()
    return tls


class _PinnedIMAP4(imaplib.IMAP4):
    """Plain IMAP to a pinned address."""

    def __init__(self, host: str, port: int, *, ip: str, timeout: float,
                 deadline: _Deadline) -> None:
        self._ip, self._deadline = ip, deadline
        super().__init__(host, port, timeout)

    def _create_socket(self, timeout):  # type: ignore[override]
        return _pinned_socket(self._ip, self.port, timeout, self._deadline)


class _PinnedIMAP4_SSL(imaplib.IMAP4_SSL):  # noqa: N801 - mirrors imaplib
    """IMAP over TLS to a pinned address. TLS checks the certificate against
    the HOST NAME (``server_hostname``), and the socket goes to the address."""

    def __init__(self, host: str, port: int, *, ip: str, timeout: float,
                 deadline: _Deadline) -> None:
        self._ip, self._deadline = ip, deadline
        super().__init__(host, port, ssl_context=ssl.create_default_context(),
                         timeout=timeout)

    def _create_socket(self, timeout):  # type: ignore[override]
        sock = _pinned_socket(self._ip, self.port, timeout, self._deadline)
        return _wrap_tls(sock, self.ssl_context, self.host, self._deadline)


class _PinnedSMTP(smtplib.SMTP):
    """SMTP to a pinned address. STARTTLS verifies the certificate against the
    HOST NAME, and the same deadline covers the handshake."""

    def __init__(self, host: str, port: int, *, ip: str, timeout: float,
                 deadline: _Deadline) -> None:
        self._ip, self._deadline = ip, deadline
        super().__init__(host, port, timeout=timeout)

    def _get_socket(self, host, port, timeout):  # type: ignore[override]
        return _pinned_socket(self._ip, port, timeout, self._deadline)

    def starttls(self, *, context=None):  # type: ignore[override]
        self.ehlo_or_helo_if_needed()
        if not self.has_extn("starttls"):
            raise smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server.")
        resp, reply = self.docmd("STARTTLS")
        if resp != 220:
            raise smtplib.SMTPResponseException(resp, reply)
        self.sock = _wrap_tls(
            self.sock, context or ssl.create_default_context(), self._host, self._deadline)
        self.file = None
        self.helo_resp = None
        self.ehlo_resp = None
        self.esmtp_features = {}
        self.does_esmtp = False
        return resp, reply


class _PinnedSMTP_SSL(smtplib.SMTP_SSL):  # noqa: N801 - mirrors smtplib
    """SMTP over TLS to a pinned address, verified against the host name."""

    def __init__(self, host: str, port: int, *, ip: str, timeout: float,
                 deadline: _Deadline) -> None:
        self._ip, self._deadline = ip, deadline
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())

    def _get_socket(self, host, port, timeout):  # type: ignore[override]
        sock = _pinned_socket(self._ip, port, timeout, self._deadline)
        return _wrap_tls(sock, self.context, self._host, self._deadline)


#: The most seconds one send may hold its worker, from connect to quit.
SMTP_TOTAL_S = 60.0
#: The same for a mail with more than :data:`SMTP_LARGE_FILES` bytes of files
#: (task 7265). It stays under the 120 s of the Next proxy.
SMTP_LARGE_TOTAL_S = 100.0
SMTP_LARGE_FILES = 5_000_000
#: The most seconds one socket step of such a send waits. A server can scan a
#: large mail for longer than 30 s before it answers the end of the data.
SMTP_LARGE_STEP_S = 90.0


def _smtp_size_refusal(exc: smtplib.SMTPResponseException) -> bool:
    """True when the mail server refused the SIZE of the mail (task 7265).

    RFC 1870 answers 552, and RFC 3463 names 5.3.4 and 5.2.3. A 552 with any
    other enhanced code is another refusal: 5.2.2 is a full mailbox, and Gmail
    answers 552 5.7.0 for a file that it blocks."""
    said = exc.smtp_error
    words = said.decode("utf-8", "replace") if isinstance(said, bytes) else str(said)
    enhanced = re.match(r"\s*([245]\.\d{1,3}\.\d{1,3})\b", words)
    if enhanced:
        return enhanced[1] in ("5.3.4", "5.2.3")
    return exc.smtp_code == 552


def _body_part(body_text: str, body_html: str | None) -> Any:
    """The body of an SMTP mail or an IMAP draft (task 5536).

    With HTML it is ``multipart/alternative``: the text part first, then the
    HTML part, as RFC 2046 orders them and as Gmail builds them. With no HTML
    it is one ``text/plain`` part. Before task 5536 a mail with HTML sent its
    TEXT under ``text/html`` and dropped the HTML. Fence:
    ``tests/unit/test_imap_multipart_body.py``."""
    if not body_html:
        return MIMEText(body_text, "plain", "utf-8")
    from email.mime.multipart import MIMEMultipart  # noqa: PLC0415

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(body_text, "plain", "utf-8"))
    alt.attach(MIMEText(body_html, "html", "utf-8"))
    return alt


class CheckedMail(NamedTuple):
    """A mail that the read proved to be the stored one (task 6029). With no
    stored Message-ID there is no proof of its body, so its text is None."""

    files: list[bytes | ProviderFileRefused]
    body_text: str | None
    body_html: str | None


class FileWanted(NamedTuple):
    """The stored row of one file: what a read of its bytes checks (task 6029)."""

    attachment_id: str | None
    filename: str
    size: int | None


class IMAPProvider(BaseEmailProvider):
    """IMAP + SMTP email provider for generic email accounts."""

    #: The mails that a first import reads before the cycle pauses, so the
    #: recurring sweep gets its turn. The next cycle resumes by date.
    IMPORT_CYCLE_MAILS = 500

    #: ``UID SEARCH SINCE`` compares whole days in the zone of the server, so
    #: the count is rough (WS-17 EM-S7).
    ESTIMATE_EXACT = False

    #: One IMAP connection takes one command at a time, so the counts of an
    #: estimate run one after the other.
    ESTIMATE_COUNTS_AT_ONCE = 1

    def __init__(self, credentials: dict[str, Any]):
        super().__init__(credentials)
        self._imap: imaplib.IMAP4 | None = None
        # A count of the estimate holds it on its worker thread, so
        # :meth:`close_open_connection` logs out only after that count ends
        # (WS-17 HIST-1).
        self._estimate_lock = threading.Lock()

    # -- IMAP connection management ------------------------------------------

    async def _get_imap(self) -> imaplib.IMAP4:
        if self._imap is not None:
            try:
                self._imap.noop()
                return self._imap
            except Exception:
                self._imap = None
        self._imap = await self._connect_imap()
        return self._imap

    async def _connect_imap(
        self, *, executor: ThreadPoolExecutor | None = None,
        total_s: float | None = None,
    ) -> imaplib.IMAP4:
        host = self.credentials.get("imap_host", "")
        port = int(self.credentials.get("imap_port", 993))
        username = self.credentials.get("imap_username", "")
        password = self.credentials.get("imap_password", "")
        use_ssl = self.credentials.get("imap_use_ssl", True)
        timeout = _clamp_timeout(self.credentials.get("imap_timeout"))

        if not host or not username or not password:
            raise ValueError(
                "Missing IMAP creds: imap_host, imap_username, imap_password"
            )
        host = str(host)

        def _connect() -> imaplib.IMAP4:
            # SSRF: resolve ONCE, refuse a private address, and connect to the
            # checked address (DNS rebinding cannot swap it).
            try:
                ip = pinned_public_address(host, port)
            except PublicAddressRefused as exc:
                raise OSError(f"{host} {exc.reason}") from None
            deadline = _Deadline(total_s)
            try:
                if use_ssl:
                    conn: imaplib.IMAP4 = _PinnedIMAP4_SSL(
                        host, port, ip=ip, timeout=timeout, deadline=deadline)
                else:
                    conn = _PinnedIMAP4(
                        host, port, ip=ip, timeout=timeout, deadline=deadline)
                conn.login(username, password)
            except Exception:
                if deadline.expired:
                    raise OSError(f"{host} did not answer in time") from None
                raise
            finally:
                deadline.cancel()
            return conn

        return await asyncio.get_running_loop().run_in_executor(executor, _connect)

    # -- Provider interface --------------------------------------------------

    async def verify_login(self, timeout: float = 10.0) -> None:
        """Log in once and log out, and say why it failed.

        ``authenticate`` answers a bare bool. This raises, so the caller can
        tell a refused sign-in (``imaplib.IMAP4.error``) from a server that
        it cannot reach (``OSError``: a timeout, a refused connection, a name
        that does not resolve, a private address, a TLS failure). The error
        never carries the password: the caller must not echo it.

        ``timeout`` is a WALL-CLOCK limit for the connect, the TLS handshake
        and the login together, and not only the wait of one read. The work
        runs on :data:`LOGIN_POOL`, so it cannot starve the shared executor.
        """
        saved = self.credentials
        self.credentials = {**saved, "imap_timeout": timeout}
        try:
            conn = await self._connect_imap(executor=LOGIN_POOL, total_s=timeout)
        finally:
            self.credentials = saved
        try:
            conn.logout()
        except Exception:  # noqa: BLE001 - the login worked, so the check passed
            pass

    async def authenticate(self) -> bool:
        """Log in once and log out.

        False only when the sign-in is refused: the server answers NO to the
        login (``imaplib.IMAP4.error``), or the credentials are missing. Any
        other fault raises ``ProviderSignInUnchecked`` (task 4211): a timeout,
        a refused connection, a name that does not resolve, a TLS failure or
        a dropped connection (``imaplib.IMAP4.abort``). The text never holds
        the password, because the errors of the connect never take it."""
        try:
            conn = await self._connect_imap()
        except imaplib.IMAP4.abort as exc:
            raise sign_in_fault(_SIGN_IN_NAME, "login", exc) from None
        except (imaplib.IMAP4.error, ValueError):
            return False
        except Exception as exc:  # a fault, never a refusal
            raise sign_in_fault(_SIGN_IN_NAME, "login", exc) from None
        # The login worked, so a failed logout does not fail the check.
        with contextlib.suppress(Exception):
            conn.logout()
        return True

    async def list_folders(self) -> list[EmailFolder]:
        imap = await self._get_imap()

        def _list() -> list[EmailFolder]:
            status, data = imap.list()
            if status != "OK":
                return []

            system_names = {
                "INBOX", "SENT", "DRAFTS", "TRASH", "SPAM", "JUNK",
                "ARCHIVE", "SENT MAIL", "SENT ITEMS",
                "DELETED ITEMS", "DELETED MESSAGES", "DRAFT",
            }

            folders: list[EmailFolder] = []
            for line in data:
                if not line:
                    continue
                # Task 5225: a server can send a name with no quotes (Dovecot
                # sends ``Sent``). ``_list_entry`` reads each form, so "Load
                # older" opens the real mailbox.
                entry = _list_entry(line)
                name = entry[1] if entry else ""

                if not name:
                    continue

                short_name = name.split("/")[-1] if "/" in name else name
                ftype = "system" if short_name.upper().strip() in system_names else "user"

                msg_count = 0
                unread_count = 0
                try:
                    s, d = imap.status(f'"{name}"', "(MESSAGES UNSEEN)")
                    if s == "OK" and d and d[0]:
                        status_str = (
                            d[0].decode("utf-8", errors="replace")
                            if isinstance(d[0], bytes)
                            else str(d[0])
                        )
                        mm = re.search(r"MESSAGES\s+(\d+)", status_str)
                        if mm:
                            msg_count = int(mm.group(1))
                        um = re.search(r"UNSEEN\s+(\d+)", status_str)
                        if um:
                            unread_count = int(um.group(1))
                except Exception:
                    pass

                folders.append(
                    EmailFolder(
                        provider_folder_id=name,
                        name=short_name or name,
                        type=ftype,
                        message_count=msg_count,
                        unread_count=unread_count,
                    )
                )
            return folders

        return await asyncio.to_thread(_list)

    async def list_messages(
        self,
        folder: str = "INBOX",
        query: str | None = None,
        max_results: int = 50,
        page_token: str | None = None,
        canonical_override: str | None = None,
    ) -> tuple[list[EmailMessage], str | None]:
        """One page of a folder, newest first, down to the ceiling.

        "Load older" calls it (task 5225). ``page_token`` is None for the
        newest page, ``u:<uidvalidity>:<uid>`` for the mails below the lowest
        UID of the last page, or ``d:<date>`` from ``older_than_token``. The
        answer gives the next token, or None when no older mail is left
        above the ceiling of 180 days (D-EM-10). A token from another
        UIDVALIDITY starts again at the newest page, because its UID names
        nothing now."""
        imap = await self._get_imap()

        # IMAP per-message folder is inferred from flags (INBOX/DRAFTS/TRASH);
        # for any other mailbox we stamp the canonical key of the selected folder
        # so the message is filed under the folder the user actually opened.
        canon = canonical_override or canonical_folder(folder)
        floor = import_window.sync_floor(since=None, import_since=None)
        size = max(max_results, 1)

        def _list() -> tuple[list[EmailMessage], str | None]:
            s, _ = imap.select(_imap_quote(folder), readonly=True)
            if s != "OK":
                return [], None
            _next, validity = _mailbox_status(imap, folder)
            below, before = _read_page_token(page_token, validity)
            if below is not None and below <= 1:
                return [], None

            criteria = _date_criteria(floor, before)
            if query:
                if query in ("is:unread", "is:unread in:inbox"):
                    criteria.append("UNSEEN")
                elif query != "is:read":
                    criteria.append(f'TEXT "{query}"')
            if below is not None:
                criteria += ["UID", f"1:{below - 1}"]
            if canon in _IMPORT_CANONS:
                criteria.append("UNDELETED")

            uids = _search_uids(imap, *criteria)
            if below is not None:
                uids = [u for u in uids if u < below]
            page = uids[-size:]
            if not page:
                return [], None

            messages = [m for m in _fetch_full(imap, page)
                        if _in_range(m.received_at, floor, before)]
            messages.sort(key=received_key, reverse=True)
            # Stamp the canonical folder for non-INBOX mailboxes so Sent/Drafts/
            # user folders file correctly (the flag-based default is INBOX).
            # Task 4100: a UID is unique in one folder only, and the upsert
            # keys on (account_id, provider_message_id). So a mail outside
            # INBOX gets the id ``<mailbox>:<uid>`` and never overwrites the
            # INBOX row with the same UID number.
            if canon != "inbox":
                for m in messages:
                    m.folder = canon
                    m.provider_message_id = imap_message_id(
                        folder, m.provider_message_id)
            older = len(uids) > len(page)
            return messages, f"u:{validity}:{page[0]}" if older else None

        return await asyncio.to_thread(_list)

    @staticmethod
    def older_than_token(when: datetime) -> str:
        """The page token that starts "Load older" at ``when``, the oldest
        mail that is stored. Pass it as ``page_token`` to ``list_messages``."""
        return f"d:{_aware(when).isoformat()}"

    async def get_message(self, provider_message_id: str) -> EmailMessage:
        """The mail at the UID, whatever mail that is. ⚠️ A read for a stored
        row goes through ``base.read_stored_mail``, which proves it."""
        imap = await self._get_imap()
        mailbox, uid = split_imap_message_id(provider_message_id)

        def _get() -> EmailMessage:
            s, _ = imap.select(_imap_quote(mailbox), readonly=True)
            if s != "OK":
                raise ValueError(f"Cannot select {mailbox}")

            s, data = imap.uid(
                "FETCH", uid, "(FLAGS BODY[] INTERNALDATE UID)"
            )
            if s != "OK" or not data:
                raise ValueError(f"Message not found: {provider_message_id}")

            messages = _parse_imap_fetch_full(data)
            if not messages:
                raise ValueError(f"Message not found: {provider_message_id}")
            # Task 4100: the answer keeps the id that the caller asked for, so
            # a mail outside INBOX never comes back under a bare INBOX UID.
            messages[0].provider_message_id = provider_message_id
            return messages[0]

        return await asyncio.to_thread(_get)

    async def get_reply_to(
        self, provider_message_id: str, *,
        folder: str | None = None, message_id: str | None = None,
    ) -> list[str]:
        """The Reply-To of one message (EM-CR), read with ``BODY.PEEK`` so the
        mail stays unread.

        An IMAP UID is unique in ONE folder only (security review of #1191).
        So the read selects the folder of the stored row, and it fetches the
        Message-ID with the Reply-To. It names no Reply-To, and the reply goes
        to the sender, when the folder is unknown, when the stored Message-ID
        is unknown, or when the message it read has another Message-ID.

        Task 4100: an id ``<mailbox>:<uid>`` names its own mailbox, and that
        mailbox wins over ``folder``."""
        wanted = (message_id or "").strip()
        named, uid = split_imap_message_id(provider_message_id)
        if named != "INBOX":
            mailbox: str | None = named
            provider_message_id = uid
        else:
            mailbox = await self._imap_mailbox_of(folder)
        if not mailbox or not wanted:
            _log.warning("imap.reply_to_skipped reason=%s",
                         "no_folder" if not mailbox else "no_message_id")
            return []
        imap = await self._get_imap()

        def _get() -> list[str]:
            s, _ = imap.select(f'"{mailbox}"', readonly=True)
            if s != "OK":
                return []
            s, data = imap.uid(
                "FETCH", provider_message_id,
                "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID REPLY-TO)])")
            if s != "OK" or not data:
                return []
            raw = b"".join(part[1] for part in data
                           if isinstance(part, tuple) and isinstance(part[1], bytes))
            if not raw:
                return []
            headers = email_lib.message_from_bytes(raw)
            if str(headers.get("Message-ID", "") or "").strip() != wanted:
                _log.warning("imap.reply_to_skipped reason=%s", "another_message")
                return []
            return reply_addresses(headers.get("Reply-To", ""))

        return await asyncio.to_thread(_get)

    async def _imap_mailbox_of(self, folder: str | None) -> str | None:
        """The IMAP mailbox name of a stored canonical folder, or None.

        The sync stores the canonical key of a folder (``canonical_folder``),
        so a mailbox other than INBOX is found by its listing."""
        canon = (folder or "").strip()
        if not canon:
            return None
        if canonical_folder(canon) == canonical_folder("INBOX"):
            return "INBOX"
        try:
            for f in await self.list_folders():
                if canonical_folder(f.name) == canonical_folder(canon):
                    return f.provider_folder_id or f.name
        except Exception:  # noqa: BLE001 - an unknown folder names no Reply-To
            return None
        return None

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
        self.last_refused = frozenset()
        #: Task 6029: False until the server gets the mail. A fault before that
        #: (no connection, no TLS, no sign-in) sent nothing.
        self.mail_started = False
        smtp_host = self.credentials.get("smtp_host", "")
        smtp_port = int(self.credentials.get("smtp_port", 587))
        smtp_username = self.credentials.get(
            "smtp_username", self.credentials.get("imap_username", "")
        )
        smtp_password = self.credentials.get(
            "smtp_password", self.credentials.get("imap_password", "")
        )
        use_starttls = self.credentials.get("smtp_use_starttls", True)

        if not smtp_host:
            raise ValueError("Missing SMTP configuration: smtp_host")

        def _build() -> Any:
            msg: Any
            if attachments:
                from email import encoders  # noqa: PLC0415
                from email.mime.base import MIMEBase  # noqa: PLC0415
                from email.mime.multipart import MIMEMultipart  # noqa: PLC0415

                from .gmail import _attachment_part
                msg = MIMEMultipart()
                msg.attach(_body_part(body_text, body_html))
                for att in attachments:
                    if att.get("calendar_method"):
                        # CE-19b: an iTIP part names its type and method.
                        part = MIMEBase("text", "calendar",
                                        method=str(att["calendar_method"]), charset="utf-8")
                        part.set_payload(att.get("content") or b"")
                        encoders.encode_base64(part)
                        part.add_header(
                            "Content-Disposition", "attachment",
                            filename=str(att.get("filename") or "attachment"))
                    else:
                        # Task 4965: the one builder of an attachment part, so the
                        # type stays and a name outside ASCII survives.
                        part = _attachment_part(att)
                    msg.attach(part)
            else:
                msg = _body_part(body_text, body_html)
            return msg

        # A thread, because 18 MB of files take a third of a second to encode
        # and the event loop serves every member (task 7265).
        msg = await mail_work(_build) if attachments else _build()
        msg["From"] = smtp_username
        msg["To"] = ", ".join(to)
        msg["Subject"] = subject
        if cc:
            msg["Cc"] = ", ".join(cc)
        # Thread the reply via In-Reply-To/References (tasks 4965, 5648).
        irt, refs = await self._reply_headers(reply_to_message_id, thread_id)
        if irt:
            msg["In-Reply-To"] = irt
            msg["References"] = refs

        def _send() -> str:
            # SSRF: a saved public host can later resolve to a private address.
            # Resolve ONCE, refuse that, and connect to the checked address.
            try:
                ip = pinned_public_address(smtp_host, smtp_port)
            except PublicAddressRefused as exc:
                raise OSError(
                    f"{product_name()} will not send through {smtp_host}: {exc.reason}."
                ) from None
            file_bytes = sum(len(a.get("content") or b"") for a in attachments or [])
            large = file_bytes > SMTP_LARGE_FILES
            left = self.send_time_left(SMTP_LARGE_TOTAL_S if large else SMTP_TOTAL_S)
            if left < SEND_MIN_S:
                raise ProviderTooSlow
            deadline = _Deadline(left, from_now=True)
            try:
                if use_starttls and smtp_port == 587:
                    server: smtplib.SMTP = _PinnedSMTP(
                        smtp_host, smtp_port, ip=ip, timeout=30, deadline=deadline)
                    server.starttls()
                else:
                    server = _PinnedSMTP_SSL(
                        smtp_host, smtp_port, ip=ip, timeout=30, deadline=deadline)
                server.login(smtp_username, smtp_password)
                # §21.15 review P1: the envelope names To, Cc AND Bcc. The
                # MIME holds no Bcc header, so no recipient sees the Bcc.
                # ``send_message`` with no ``to_addrs`` reads only To and
                # Cc from the headers, and a Bcc went nowhere.
                envelope = [*to, *(cc or []), *(bcc or [])]
                self.mail_started = True
                if large:
                    server.sock.settimeout(SMTP_LARGE_STEP_S)
                try:
                    refused = server.send_message(msg, to_addrs=envelope) or {}
                except smtplib.SMTPResponseException as exc:
                    if not _smtp_size_refusal(exc):
                        raise
                    raise ProviderMailTooLarge(file_bytes, None) from None
                self.last_refused = frozenset(str(a).lower() for a in refused)
                # The server has the mail now. A fault of the goodbye is no
                # fault of the send, and an error here made a member send it
                # twice (task 6029).
                with contextlib.suppress(Exception):
                    server.quit()
            finally:
                deadline.cancel()
            ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
            return f"smtp-{ts}-{hash(subject) & 0xFFFF:04x}"

        return await asyncio.to_thread(_send)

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
        """Save a draft by APPENDing it to the Drafts mailbox with the \\Draft flag.

        ``exact_to`` changes nothing here. The mail carries ``to`` in its To
        header, so the To of an IMAP draft is always ``to`` (EM-T10 item 6)."""
        username = self.credentials.get(
            "imap_username", self.credentials.get("smtp_username", "")
        )
        msg = _body_part(body_text, body_html)
        msg["From"] = username
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(a for a in cc if a)
        if bcc:
            msg["Bcc"] = ", ".join(a for a in bcc if a)
        msg["Subject"] = subject
        irt, refs = await self._reply_headers(reply_to_message_id, thread_id)
        if irt:
            msg["In-Reply-To"] = irt
            msg["References"] = refs

        imap = await self._get_imap()

        def _append() -> str:
            import imaplib  # noqa: PLC0415
            import time  # noqa: PLC0415
            stamp = imaplib.Time2Internaldate(time.time())
            for folder in ("Drafts", "INBOX.Drafts", "[Gmail]/Drafts"):
                try:
                    typ, _ = imap.append(
                        folder, "(\\Draft)", stamp, msg.as_bytes()
                    )
                    if typ == "OK":
                        return f"draft-{folder}"
                except Exception:  # noqa: BLE001
                    continue
            raise RuntimeError("No Drafts mailbox available for APPEND")

        return await asyncio.to_thread(_append)

    async def modify_message(
        self,
        provider_message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> None:
        imap = await self._get_imap()
        # Task 4100: the flags go to the mail in the mailbox that the id
        # names, never to the INBOX mail with the same UID number.
        mailbox, provider_message_id = split_imap_message_id(provider_message_id)

        def _modify() -> None:
            s, _ = imap.select(_imap_quote(mailbox), readonly=False)
            if s != "OK":
                raise ValueError(f"Cannot select {mailbox}")

            if add_labels:
                flags: list[str] = []
                for label in add_labels:
                    lu = label.upper()
                    if lu in ("READ", "SEEN"):
                        flags.append("\\Seen")
                    if lu in ("STARRED", "FLAGGED", "IMPORTANT"):
                        flags.append("\\Flagged")
                if flags:
                    imap.uid("STORE", provider_message_id, "+FLAGS", " ".join(flags))

            if remove_labels:
                flags = []
                for label in remove_labels:
                    if label.upper() == "UNREAD":
                        flags.append("\\Seen")
                if flags:
                    imap.uid("STORE", provider_message_id, "-FLAGS", " ".join(flags))

        await asyncio.to_thread(_modify)

    #: Task 6066: the read of a stored mail checks it against its row.
    READS_CHECK_STORED_MAIL = True

    #: Task 4095 (§18.13.3): the trash checks the stored Message-ID.
    TRASH_CHECKS_MESSAGE_ID = True

    async def trash_message(
        self, provider_message_id: str, *, message_id: str | None = None,
    ) -> None:
        """Move one INBOX message to the Trash folder, by its UID.

        Task 3977 (§18.13): a draft that Metorite saved has the id
        ``draft-<folder>``, not a UID, and the sync reads INBOX only. So this
        raises for an id that is not a UID.

        Task 4025 (§18.13.3): every command runs with INBOX selected, because
        a UID is unique in one folder only. The order is UID MOVE when the
        server has MOVE. Else it is UID COPY, a STORE of ``\\Deleted`` and a
        UID EXPUNGE of this one UID (UIDPLUS). A server with neither keeps
        the original flagged ``\\Deleted`` after the copy, because a plain
        EXPUNGE also removes each mail that another client flagged.

        It raises, and removes and flags nothing, when no Trash folder
        exists, when the UID is not in INBOX, or when the copy or the move
        is not OK. A caller then knows that nothing was trashed. It answers
        None: the Trash copy has a new UID, but an IMAP id always names a
        message of INBOX (``sync_messages``).

        Task 4095 (§18.13.3): ``message_id`` is the stored Message-ID of the
        row. After a change of UIDVALIDITY, a stored UID can name another
        mail. So the trash reads the Message-ID of the mail at the UID with
        ``BODY.PEEK``, and it raises, and moves nothing, when the two differ,
        when the mail has none, or when ``message_id`` is empty. Call it
        through ``base.trash_checked``.

        Task 4100: an id ``<mailbox>:<uid>`` names a mail outside INBOX, so
        this raises for it and moves nothing."""
        uid = str(provider_message_id or "")
        if not uid.isdigit():
            raise ValueError("IMAP trash needs the UID of an INBOX message")
        wanted = _message_id_key(message_id)
        if not wanted:
            raise ValueError("IMAP trash needs the stored Message-ID of the mail")
        imap = await self._get_imap()
        await asyncio.to_thread(_trash_inbox_uid, imap, uid, wanted)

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
        """The recurring sweep of INBOX, by UID.

        history_id format: "last_uid:uidvalidity".

        With a cursor, it reads each UID after ``last_uid``, the oldest first,
        up to ``SWEEP_MAX_MAILS``. The cursor then stops at the last UID that
        it read, so the next sweep reads the rest. With no cursor, or after a
        change of UIDVALIDITY, it reads the newest ``max_results`` mails, and
        the mail since ``catch_up`` (D-EM-13) down to ``since``. When that is
        more than ``SWEEP_MAX_MAILS``, it reads the lowest UIDs first, and the
        cursor stops there too.

        A sweep that left mail for the next one sets ``rate_limited``, so the
        scheduler keeps its watermark (EM-T6i). It trusts ``since``
        (``import_window.sweep_floor``) and clamps no floor of its own. A
        sweep that could not open INBOX read nothing, so it sets
        ``catch_up_incomplete``. The scheduler never reads ``errors``.

        ``deep=True`` reads the import of ``import_batches`` back to
        ``since``. ``delta_shadow`` is for interface parity and unused.
        """
        imap = await self._get_imap()

        def _unread(error: str) -> SyncResult:
            return SyncResult(errors=[error], catch_up_incomplete=True,
                              catch_up_folders=["inbox"])

        def _sync(read_mail: bool) -> SyncResult:
            s, _ = imap.select("INBOX", readonly=True)
            if s != "OK":
                return _unread("Cannot select INBOX")
            try:
                uidnext, uidvalidity = _mailbox_status(imap, "INBOX")
            except RuntimeError:
                return _unread("Cannot get mailbox status")

            last_uid = 0
            stored_validity = None
            if history_id and ":" in history_id:
                parts = history_id.split(":", 1)
                last_uid = int(parts[0]) if parts[0].isdigit() else 0
                stored_validity = int(parts[1]) if parts[1].isdigit() else None
            if stored_validity is not None and stored_validity != uidvalidity:
                last_uid = 0  # force full resync

            new_history_id = f"{max(uidnext - 1, last_uid)}:{uidvalidity}"
            if not read_mail:
                return SyncResult(new_history_id=new_history_id)

            limit = max(max_results, SWEEP_MAX_MAILS)
            more = False
            if last_uid > 0:
                # ``UID <set>`` searches by UID. A bare set names message
                # sequence numbers. ``n:*`` also gives the highest UID when it
                # is below n, so the filter drops it.
                new = [u for u in _search_uids(imap, "UID", f"{last_uid + 1}:*")
                       if u > last_uid]
                uids, more = new[:limit], len(new) > limit
            else:
                uids = _search_uids(imap, "ALL")[-max(max_results, 1):]
                if catch_up is not None:
                    start = _aware(catch_up)
                    if since is not None:
                        start = max(start, _aware(since))
                    back = _search_uids(imap, *_date_criteria(start, None))
                    more = len(back) > limit
                    uids = (back[:limit] if more
                            else sorted(set(uids) | set(back)))
            if more:
                new_history_id = f"{uids[-1]}:{uidvalidity}"

            messages = _fetch_full(imap, uids) if uids else []
            return SyncResult(
                messages_synced=len(messages),
                messages=messages,
                new_history_id=new_history_id,
                rate_limited=more,
            )

        # NOTE: the sweep reads INBOX only, because its cursor holds one
        # UIDVALIDITY and one UID. The import also reads Sent, with
        # the ids ``<mailbox>:<uid>`` of task 4100 (task 5225).
        result = await asyncio.to_thread(_sync, not deep)
        if deep and not result.errors:
            result.messages = [
                m async for batch in self.import_batches(since) for m in batch]
            result.messages_synced = len(result.messages)
        return result

    async def import_batches(
        self,
        since: datetime | None,
        until: datetime | None = None,
        size: int = 100,
        *,
        on_estimate: EstimateCallback | None = None,
    ) -> AsyncIterator[list[EmailMessage]]:
        """The import of INBOX and Sent by date, newest first (task
        5225).

        It plans first. For each folder, ``UID SEARCH SINCE`` gives the UIDs
        of the range, and a FETCH of ``INTERNALDATE`` gives their dates. A
        client can move old mail into a folder, so a high UID can hold an old
        date. The plan orders the mails of both folders by date. Then it
        reads them in batches of ``size`` mails. Each batch is newest first,
        and no batch holds a mail older than one before it. So the scheduler
        can resume at the oldest date that it wrote (``until``), and the one
        resume point serves each folder.

        It reads no mail older than ``now - window_max_days``, whatever
        ``since`` says (``import_window.sync_floor``). For an import that is
        not finished, the days count from ``import_anchor``, the day of the
        choice (EM-T6g part A). The scheduler sets
        ``window_max_days`` from ``window_policy`` (WS-17 HIST-1), and its
        default is the ceiling of 180 days (D-EM-10).

        A change of UIDVALIDITY makes each planned UID of that folder
        worthless. The batch that saw it is dropped, and the rest is planned
        again from the oldest date that was given. After ``IMPORT_REPLANS``
        plans, it raises."""
        floor = import_window.sync_floor(
            since=since, import_since=None, max_days=self.window_max_days,
            anchor=self.import_anchor)
        #: WS-17 EM-T6g: this floor can be later than ``since``. The end of
        #: the import must name the one that it read to.
        self.import_floor = floor
        top = None if until is None else _aware(until)
        size = max(size, 1)

        self.import_folders = frozenset()
        self.import_mailboxes = {}
        pending = await self._in_imap(
            _plan_import, floor, top, self.import_waits_for_all)
        self.import_folders = frozenset(p.canon.lower() for p in pending)
        self.import_mailboxes = {p.canon.lower(): p.mailbox for p in pending}
        if on_estimate is not None:
            await on_estimate(len(pending))

        reached = top
        replans = 0
        while pending:
            messages = await self._in_imap(_fetch_planned, pending[:size])
            if messages is None:
                replans += 1
                if replans > IMPORT_REPLANS:
                    raise RuntimeError("IMAP UIDVALIDITY keeps changing")
                _log.warning("imap.import_uidvalidity_changed replans=%d", replans)
                pending = await self._in_imap(
                    _plan_import, floor, reached, self.import_waits_for_all)
                continue
            pending = pending[size:]
            messages = [m for m in messages
                        if _in_range(m.received_at, floor, top)]
            messages.sort(key=received_key, reverse=True)
            if messages:
                dated = [_aware(m.received_at) for m in messages if m.received_at]
                if dated:
                    reached = min(dated)
                yield messages

    async def estimate_window(
        self, since: datetime, until: datetime | None = None,
    ) -> int | None:
        """The count of the mail of INBOX and Sent from ``since`` (WS-17
        EM-S7, HIST-1).

        One ``UID SEARCH SINCE <day>`` in each folder of the import, and
        ``BEFORE <day of until>`` when ``until`` is set. It reads no Drafts,
        as the import reads none (task 5225). A Sent mail that a client
        flagged ``\\Deleted`` stays out, as in the plan of the import. A
        folder that the server will not open counts 0. A refusal of INBOX
        raises.

        The count holds ``_estimate_lock`` on its worker thread. A timeout of
        the route does not stop that thread, so
        :meth:`close_open_connection` waits for the lock before its LOGOUT."""
        imap = await self._get_imap()
        start = _aware(since)
        top = None if until is None else _aware(until)

        def _step() -> int:
            with self._estimate_lock:
                return _count_import(imap, start, top)

        return await asyncio.to_thread(_step)

    async def close_open_connection(self) -> None:
        """Log out of the open connection, with no wait (WS-17 HIST-1).

        A daemon thread takes ``_estimate_lock`` first, so the LOGOUT never
        runs during a count that a timeout left on its worker thread. The
        caller does not wait for it, so the 20 s budget of the estimate
        holds. A failed LOGOUT is ignored, because the server then drops the
        connection."""
        imap, self._imap = self._imap, None
        if imap is None:
            return
        lock = self._estimate_lock

        def _logout() -> None:
            with lock, contextlib.suppress(Exception):
                imap.logout()

        threading.Thread(target=_logout, name="imap-estimate-logout",
                         daemon=True).start()

    async def _in_imap(self, step: Callable[..., Any], *args: Any) -> Any:
        """Run ``step(imap, *args)`` on a worker thread. ``_get_imap``
        connects again when the server dropped the connection."""
        imap = await self._get_imap()
        return await asyncio.to_thread(step, imap, *args)

    async def _reply_headers(
        self, reply_to_message_id: str | None, thread_id: str | None,
    ) -> tuple[str | None, str | None]:
        """``(In-Reply-To, References)`` of a reply, or ``(None, None)``.

        Task 5648 (review P1): under D-EM-76 a ``thread_id`` is the key of a
        conversation, lower case and with no brackets, and never the
        Message-ID of the mail that the member answers. So when the reply
        names a UID, the headers come from that mail at the server: its own
        Message-ID, with its case, and its References with that id at the
        end. When the read fails, the rule of task 4965 applies. A key then
        goes out with brackets: it is the root id in lower case, which
        threads when the root id has no capital, and which matches nothing
        (as no header) when it has one."""
        pid = str(reply_to_message_id or "")
        _box, uid = split_imap_message_id(pid)
        # Dark (review P2, 2026-12-10): with the flag off, a thread_id is
        # still the parent's own Message-ID, so the rule of task 4965 holds
        # and no UID read goes to the server.
        if uid.isdigit() and imap_threading_on():
            try:
                own, refs = (await self.fetch_thread_headers([pid])).get(
                    pid, (None, []))
            except Exception:
                _log.warning("imap.reply_headers_unread", exc_info=True)
                own, refs = None, []
            # Review P2 (2026-12-17): after a folder rebuild the UID can name
            # ANOTHER mail (task 6029). Its headers count only when they
            # belong to the conversation of the reply: the thread key is
            # one of its ids. Else the rule of task 4965 applies.
            known = {thread_key(r) for r in (*refs, own) if r}
            if own and thread_id and thread_key(thread_id) in known:
                chain = [r for r in refs if r != own] + [own]
                if len(chain) > MAX_REFS:
                    chain = chain[:1] + chain[-(MAX_REFS - 1):]
                return own, " ".join(chain)
        ref = _reply_header_id(reply_to_message_id, thread_id)
        return ref, ref

    async def fetch_thread_headers(
        self, provider_message_ids: list[str],
    ) -> dict[str, tuple[str | None, list[str]]]:
        """The own Message-ID and the references of each stored mail (task
        5648, §25.3). It reads three header fields with ``BODY.PEEK``, so
        each mail stays unread. A UID that the server no longer holds is not
        in the answer. A folder that the server refuses is skipped."""
        by_box: dict[str, dict[str, str]] = {}
        for pid in provider_message_ids:
            box, uid = split_imap_message_id(pid)
            if uid.isdigit():
                by_box.setdefault(box, {})[uid] = pid
        return await self._in_imap(_fetch_thread_headers, by_box)

    async def get_attachment(
        self, provider_message_id: str, provider_attachment_id: str
    ) -> bytes:
        """Refused. An IMAP file id is a count, so it alone can name another
        file. :meth:`get_checked_mail` checks it against its row (task 6029)."""
        raise ValueError("An IMAP file reads through get_checked_mail, with its row")

    async def get_checked_mail(
        self, provider_message_id: str, wanted: list[FileWanted], *,
        message_id: str | None, received_at: datetime | None = None,
    ) -> CheckedMail:
        """The body of ONE mail and the decoded bytes of some of its files, in
        the order of ``wanted`` (task 6029). A file that does not match its row
        gives a ``ProviderFileRefused`` in its place.

        The stored id of an IMAP file is its place in the walk of the import
        (``_file_parts``). It is no MIME section, so the read fetches the whole
        mail once, with ``BODY.PEEK[]``, which leaves it unread. It raises
        ``ProviderFileRefused`` when no mail with the stored ``message_id`` is
        there, or when the mail is too large. A moved mail must also have the
        stored ``received_at`` (``_find_moved``).

        The commands and the parse run on one worker thread, for at most
        :data:`FILE_READ_S`. The gateway builds a provider for each request,
        so the read never takes the connection of the sync."""
        mailbox, uid = split_imap_message_id(provider_message_id)
        return await self._in_imap(
            _read_files, mailbox, uid, _message_id_key(message_id), received_at,
            wanted)

    async def get_checked_message(
        self, provider_message_id: str, stored: StoredMail, *, search: bool = True,
    ) -> EmailMessage:
        """The stored mail, proved by ``stored``, or ``ProviderFileRefused``
        (task 6066). It leaves the mail unread, as :meth:`get_checked_mail`.

        With ``search`` False it does not look for a mail that moved."""
        mailbox, uid = split_imap_message_id(provider_message_id)
        if not re.fullmatch(r"[0-9]+", uid):  # a draft that Metorite saved
            raise ValueError(f"Message not found: {provider_message_id}")
        try:
            message = await self._in_imap(_read_message, mailbox, uid, stored, search)
        except ProviderFileRefused as exc:
            # A new one: the traceback of `exc` keeps the whole mail.
            reason = {404: product_name() + _TEXT_UNPROVED, 413: _TEXT_TOO_LARGE}.get(
                exc.status, exc.reason)
            raise ProviderFileRefused(exc.code, reason, exc.status) from None
        message.provider_message_id = provider_message_id
        return message


# -- The search and the read by date (task 5225) --------------------------------


def _aware(value: datetime) -> datetime:
    """``value`` in UTC. A naive value is read as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _in_range(
    received_at: datetime | None, floor: datetime, top: datetime | None,
) -> bool:
    """True for a mail from ``floor`` to ``top``, both ends included. A mail
    with no date counts, as ``import_window.below_floor`` keeps it."""
    if received_at is None:
        return True
    if import_window.below_floor(received_at, floor):
        return False
    return top is None or _aware(received_at) <= top


def _imap_date(value: datetime) -> str:
    """The date of an IMAP search key, as ``05-Dec-2026``."""
    day = _aware(value)
    return f"{day.day:02d}-{_IMAP_MONTHS[day.month - 1]}-{day.year}"


def _date_criteria(since: datetime, until: datetime | None) -> list[str]:
    """The search keys of the mails from ``since`` to ``until``.

    A server compares the date of the internal date in its own zone, and
    ``BEFORE`` leaves out its day. So each end takes one day of margin, and
    ``_in_range`` then tests the exact time."""
    keys = ["SINCE", _imap_date(since - timedelta(days=1))]
    if until is not None:
        keys += ["BEFORE", _imap_date(until + timedelta(days=2))]
    return keys


def _search_uids(imap: Any, *criteria: str) -> list[int]:
    """The UIDs of the selected mailbox that match, ascending."""
    status, data = imap.uid("SEARCH", None, *criteria)
    if status != "OK":
        raise RuntimeError(f"IMAP UID SEARCH answered {status}")
    found = b" ".join(d for d in (data or []) if isinstance(d, bytes))
    return sorted(int(u) for u in found.split() if u.isdigit())


def _mailbox_status(imap: Any, mailbox: str) -> tuple[int, int]:
    """``(uidnext, uidvalidity)`` of ``mailbox``."""
    name = "INBOX" if mailbox.upper() == "INBOX" else _imap_quote(mailbox)
    status, data = imap.status(name, "(UIDNEXT UIDVALIDITY)")
    if status != "OK" or not data or not data[0]:
        raise RuntimeError(f"IMAP STATUS answered {status}")
    line = (data[0].decode("utf-8", errors="replace")
            if isinstance(data[0], bytes) else str(data[0]))
    nxt = re.search(r"UIDNEXT\s+(\d+)", line)
    validity = re.search(r"UIDVALIDITY\s+(\d+)", line)
    return (int(nxt.group(1)) if nxt else 0,
            int(validity.group(1)) if validity else 0)


def _uid_dates(imap: Any, uids: list[int]) -> dict[int, datetime | None]:
    """The internal date of each UID that the server still has."""
    dates: dict[int, datetime | None] = {}
    for start in range(0, len(uids), _PLAN_CHUNK):
        chunk = ",".join(str(u) for u in uids[start:start + _PLAN_CHUNK])
        status, data = imap.uid("FETCH", chunk, "(UID INTERNALDATE)")
        if status != "OK":
            raise RuntimeError(f"IMAP UID FETCH answered {status}")
        for item in data or []:
            head = item[0] if isinstance(item, tuple) else item
            if not isinstance(head, bytes):
                continue
            line = head.decode("ascii", errors="replace")
            uid = re.search(r"\bUID\s+(\d+)", line)
            if uid:
                dates[int(uid.group(1))] = _parse_imap_internaldate(
                    _internaldate_text(line))
    return dates


class _Planned(NamedTuple):
    """One mail of an import plan."""

    mailbox: str
    canon: str
    validity: int
    uid: int
    when: datetime | None


def _select_for_import(
    imap: Any, mailbox: str, canon: str, *, waits: bool = False,
) -> bool:
    """Select ``mailbox`` for a read. False when the server refuses a folder
    other than INBOX. A refusal of INBOX raises. So does a refusal that means
    "not now" (``_TRANSIENT_SELECT``, WS-17 EM-T6h), or the import ends as
    ``done`` with no mail of that folder. With ``waits``
    (``import_waits_for_all``), each refusal raises, because the mail of the
    folder is deleted here."""
    inbox = canon == "inbox"
    status, answer = imap.select(
        "INBOX" if inbox else _imap_quote(mailbox), readonly=True)
    if status == "OK":
        return True
    if inbox:
        raise RuntimeError("Cannot select INBOX")
    if waits or _refused_for_now(answer):
        raise RuntimeError(f"Cannot select the {canon} folder now")
    return False


def _plan_import(
    imap: Any, floor: datetime, top: datetime | None, waits: bool = False,
) -> list[_Planned]:
    """The mails of INBOX and Sent from ``floor`` to ``top``, newest
    first by internal date. A folder that the server will not open is skipped,
    with a warning, so INBOX still imports. With ``waits`` it raises instead,
    before the first mail, so the resume point stays. A mail of Sent that a
    client flagged ``\\Deleted`` stays out."""
    planned: list[_Planned] = []
    for mailbox, canon in _import_folders(imap):
        if not _select_for_import(imap, mailbox, canon, waits=waits):
            _log.warning("imap.import_folder_skipped folder=%s", canon)
            continue
        _next, validity = _mailbox_status(imap, mailbox)
        criteria = _date_criteria(floor, top)
        if canon != "inbox":
            criteria.append("UNDELETED")
        uids = _search_uids(imap, *criteria)
        dates = _uid_dates(imap, uids)
        planned += [
            _Planned(mailbox, canon, validity, u, dates[u])
            for u in uids if u in dates and _in_range(dates[u], floor, top)]
    last = datetime.max.replace(tzinfo=UTC)
    planned.sort(key=lambda p: (p.when or last, p.uid), reverse=True)
    return planned


def _count_import(
    imap: Any, since: datetime, until: datetime | None,
) -> int:
    """The count of the mails of INBOX and Sent from the day of ``since`` to
    the day before ``until``, by ``UID SEARCH``. It fetches no mail and no
    date, so it stays cheap on a large mailbox."""
    total = 0
    for mailbox, canon in _import_folders(imap):
        if not _select_for_import(imap, mailbox, canon):
            continue
        criteria = ["SINCE", _imap_date(since)]
        if until is not None:
            criteria += ["BEFORE", _imap_date(until)]
        if canon != "inbox":
            criteria.append("UNDELETED")
        total += len(_search_uids(imap, *criteria))
    return total


def _fetch_planned(
    imap: Any, batch: list[_Planned],
) -> list[EmailMessage] | None:
    """The mails of one planned batch, or None when the UIDVALIDITY of a
    folder changed, so a UID can name another mail. It reads the value before
    and after each folder.

    A mail outside INBOX takes the canonical folder and the id
    ``<mailbox>:<uid>`` of task 4100, as "Load older" gives it. So the two
    never make two rows for one mail."""
    folders: dict[tuple[str, str, int], list[int]] = {}
    for item in batch:
        folders.setdefault(
            (item.mailbox, item.canon, item.validity), []).append(item.uid)
    messages: list[EmailMessage] = []
    for (mailbox, canon, validity), uids in folders.items():
        if not _select_for_import(imap, mailbox, canon):
            raise RuntimeError(f"Cannot select the {canon} folder")
        if _mailbox_status(imap, mailbox)[1] != validity:
            return None
        found = _fetch_full(imap, uids)
        if _mailbox_status(imap, mailbox)[1] != validity:
            return None
        if canon != "inbox":
            for m in found:
                m.folder = canon
                m.provider_message_id = imap_message_id(
                    mailbox, m.provider_message_id)
        messages += found
    return messages


_THREAD_ITEMS = "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES)])"


#: SELECT response codes that mean "not now" (RFC 5530). Any other refusal,
#: such as [LIMIT] or [CONTACTADMIN], can last, so the folder is skipped as
#: before, and one folder never stops its mailbox for good (re-review P2). The
#: import of a Hard resync skips none (``import_waits_for_all``).
_TRANSIENT_SELECT = ("[UNAVAILABLE]", "[INUSE]")


def _refused_for_now(answer: Any) -> bool:
    """True when the answer of a refused SELECT means "not now"."""
    said = " ".join(
        x.decode("ascii", "replace") if isinstance(x, bytes) else str(x)
        for x in (answer or [])).upper()
    return any(code in said for code in _TRANSIENT_SELECT)


def _fetch_thread_headers(
    imap: Any, by_box: dict[str, dict[str, str]],
) -> dict[str, tuple[str | None, list[str]]]:
    """``{provider id: (own Message-ID, references)}`` for each UID of each
    mailbox (task 5648). A server can name the UID before the literal or
    after it, so each part reads the line of its literal and the next one."""
    out: dict[str, tuple[str | None, list[str]]] = {}
    for box, uids in by_box.items():
        status, answer = imap.select(
            "INBOX" if box.upper() == "INBOX" else _imap_quote(box),
            readonly=True)
        if status != "OK":
            # A folder that is gone is skipped: its mails read as no answer.
            # A short refusal raises, so the rows stay NULL and the next run
            # reads them again (review P2, 2026-12-10).
            if _refused_for_now(answer):
                raise RuntimeError(f"IMAP SELECT of folder {box!r} answered {status}")
            continue
        typ, data = imap.uid("FETCH", ",".join(uids), _THREAD_ITEMS)
        if typ != "OK":
            raise RuntimeError(f"IMAP UID FETCH answered {typ}")
        parts = list(data or [])
        for i, part in enumerate(parts):
            if not (isinstance(part, tuple) and len(part) >= 2
                    and isinstance(part[1], bytes)):
                continue
            after = parts[i + 1] if i + 1 < len(parts) else b""
            around = b" ".join(x for x in (part[0], after)
                               if isinstance(x, bytes))
            m = re.search(r"\bUID\s+(\d+)",
                          around.decode("ascii", errors="replace"))
            if not m or m.group(1) not in uids:
                continue
            headers = email_lib.message_from_bytes(part[1])

            def _all(name: str, h: Any = headers) -> str:
                return " ".join(str(v) for v in h.get_all(name) or [])

            out[uids[m.group(1)]] = (
                own_ref(_all("Message-ID")),
                reference_ids(_all("References"), _all("In-Reply-To")))
    return out


def _fetch_full(imap: Any, uids: list[int]) -> list[EmailMessage]:
    """The full mails of ``uids`` in the selected mailbox, unread as before.

    A UID that the server no longer holds gives no mail, and no error."""
    status, data = imap.uid(
        "FETCH", ",".join(str(u) for u in uids), _FULL_ITEMS)
    if status != "OK":
        raise RuntimeError(f"IMAP UID FETCH answered {status}")
    return _parse_imap_fetch_full(data or [])


def _read_page_token(
    token: str | None, validity: int,
) -> tuple[int | None, datetime | None]:
    """``(below_uid, before)`` of a page token of ``list_messages``.

    A token of another UIDVALIDITY, or a token that does not parse, gives the
    newest page."""
    kind, _, rest = (token or "").partition(":")
    if kind == "u":
        stored, _, uid = rest.partition(":")
        if stored == str(validity) and uid.isdigit():
            return int(uid), None
    if kind == "d":
        with contextlib.suppress(ValueError):
            return None, _aware(datetime.fromisoformat(rest))
    return None, None


# -- The trash of one INBOX message (task 4025) --------------------------------

#: The names of a Trash folder, in order, for a server with no SPECIAL-USE
#: ``\Trash`` flag (RFC 6154). The flag wins over each name.
TRASH_FOLDER_NAMES = (
    "Trash", "TRASH", "Deleted Items", "Deleted Messages", "[Gmail]/Trash",
    "INBOX.Trash",
)

_LIST_LINE = re.compile(
    r'^\((?P<flags>[^)]*)\)\s+(?:"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.+)$',
    re.IGNORECASE,
)


def imap_message_id(mailbox: str, uid: str) -> str:
    """The stored id of mail ``uid`` of ``mailbox`` (task 4100).

    A UID is unique in one mailbox only, and ``email_messages`` keys on
    ``(account_id, provider_message_id)``. So an INBOX mail keeps its bare
    UID, as every stored row has it, and a mail of another mailbox gets
    ``<mailbox>:<uid>``. The UID is the last part, and it holds digits only,
    so ``split_imap_message_id`` reads the id back for any mailbox name."""
    if not mailbox or mailbox.upper() == "INBOX":
        return str(uid)
    return f"{mailbox}:{uid}"


def split_imap_message_id(provider_message_id: str) -> tuple[str, str]:
    """The mailbox and the UID of one stored IMAP id (task 4100).

    A bare UID names an INBOX mail. Any other id gives INBOX and the id as
    it is, so a command with it fails at the server and changes nothing."""
    pid = str(provider_message_id or "")
    mailbox, sep, uid = pid.rpartition(":")
    if sep and mailbox and uid.isdigit():
        return mailbox, uid
    return "INBOX", pid


def _imap_quote(name: str) -> str:
    """``name`` as an IMAP quoted string. imaplib sends a mailbox name of
    UID MOVE as it is, and Python 3.12 does that for UID COPY too, so a name
    with a space such as ``Deleted Items`` needs the quotes."""
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _list_entry(item: Any) -> tuple[set[str], str] | None:
    """The flags and the name of one LIST line, or None.

    A name can come as a quoted string, as an atom (Dovecot sends ``Trash``
    with no quotes) or as a literal (imaplib gives a tuple)."""
    literal: bytes | None = None
    if isinstance(item, tuple) and len(item) >= 2:
        head, literal = item[0], item[1]
    else:
        head = item
    if not isinstance(head, (bytes, str)):
        return None
    line = (head.decode("utf-8", errors="replace")
            if isinstance(head, bytes) else head).strip()
    m = _LIST_LINE.match(line)
    if not m:
        return None
    flags = {f.lower() for f in m.group("flags").split()}
    if literal is not None:
        return flags, (literal.decode("utf-8", errors="replace")
                       if isinstance(literal, bytes) else str(literal))
    raw = m.group("name").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        raw = re.sub(r"\\(.)", r"\1", raw[1:-1])
    return flags, raw


#: Task 5225: the folders that the import reads besides INBOX, as (canonical
#: key, SPECIAL-USE flag of RFC 6154, names for a server with no flag). Drafts
#: is deferred (§10.4.18), so it is not here.
IMPORT_FOLDERS = (
    ("sent", "\\sent", (
        "Sent", "Sent Items", "Sent Messages", "Sent Mail", "INBOX.Sent",
        "INBOX/Sent", "[Gmail]/Sent Mail")),
)
_IMPORT_CANONS = tuple(canon for canon, _flag, _names in IMPORT_FOLDERS)


def _open_folders(imap: Any) -> list[tuple[set[str], str]]:
    """The flags and the name of each folder of LIST that can be opened.

    LIST selects no folder, so it cannot move the selected folder."""
    typ, data = imap.list()
    if typ != "OK":
        raise RuntimeError(f"IMAP LIST answered {typ}")
    entries = (_list_entry(item) for item in data or [])
    return [
        (flags, name) for flags, name in filter(None, entries)
        if "\\noselect" not in flags and "\\nonexistent" not in flags]


def _import_folders(imap: Any) -> list[tuple[str, str]]:
    """``(mailbox, canonical)`` of each folder of the import, INBOX first.

    The SPECIAL-USE flag wins over each name. A server with neither has no
    such folder, and the import reads the others."""
    listed = _open_folders(imap)
    by_name = {name.lower(): name for _flags, name in listed}
    folders = [("INBOX", "inbox")]
    for canon, flag, names in IMPORT_FOLDERS:
        found = next((name for flags, name in listed if flag in flags), None)
        if found is None:
            found = next((by_name[n.lower()] for n in names
                          if n.lower() in by_name), None)
        if found is not None and found.upper() != "INBOX":
            folders.append((found, canon))
    return folders


def _find_trash_folder(imap: Any) -> str | None:
    """The Trash folder of the account, read from LIST, or None."""
    names: list[str] = []
    for flags, name in _open_folders(imap):
        if "\\trash" in flags:
            return name
        names.append(name)
    for wanted in TRASH_FOLDER_NAMES:
        if wanted in names:
            return wanted
    return None


def _capabilities(imap: Any) -> set[str]:
    """The capabilities of the server after the login, in upper case.

    imaplib reads them before the login only, and a server can name more
    after it. So this asks again, and it falls back to the first list."""
    words: list[str] = []
    try:
        typ, data = imap.capability()
        if typ == "OK":
            for part in data or []:
                text = (part.decode("ascii", errors="replace")
                        if isinstance(part, bytes) else str(part))
                words.extend(text.split())
    except Exception:  # the list that imaplib read at connect stays
        words = []
    if not words:
        words = [str(c) for c in (getattr(imap, "capabilities", None) or ())]
    return {w.upper() for w in words}


def _message_id_key(value: Any) -> str:
    """The compare key of one Message-ID, or "" when it holds none.

    Task 4095 (§18.13.3). The key removes folding and white space, keeps the
    first ``<...>`` id with no brackets, and drops a comment after it. It
    keeps the case, because both values come from the same header bytes on
    one server. So a change of case is another id, and the trash fails
    closed."""
    text = re.sub(r"\s+", "", str(value or ""))
    m = re.search(r"<([^<>]+)>", text)
    if m:
        return m.group(1)
    return "" if "<" in text or ">" in text else text


def _reply_header_id(*values: str | None) -> str | None:
    """The first value that is an RFC Message-ID, as ``<id>``, else None.

    A provider id of IMAP is a UID, or ``<mailbox>:<uid>``. Neither is a
    Message-ID, so neither goes into ``In-Reply-To`` or ``References``
    (task 4965). A value with ``<...>`` is a Message-ID. A bare value is one
    only with an ``@``, and never when it ends as ``:<uid>`` does."""
    for value in values:
        key = _message_id_key(value)
        if not key:
            continue
        if "<" in str(value) or ("@" in key and not re.search(r":\d+$", key)):
            return f"<{key}>"
    return None


def _message_id_at(imap: Any, uid: str) -> set[str]:
    """The compare keys of each Message-ID of INBOX message ``uid``.

    It reads with ``BODY.PEEK``, so the mail stays unread. It keeps only the
    parts of the answer for this UID, because a server can add a FETCH line
    for another mail. A server can name the UID before the header or after
    it, so the check reads the line of the literal and the line after it."""
    typ, data = imap.uid(
        "FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
    if typ != "OK":
        raise RuntimeError(f"IMAP UID FETCH answered {typ}")
    parts = list(data or [])
    raw = b""
    for i, part in enumerate(parts):
        if not (isinstance(part, tuple) and len(part) >= 2
                and isinstance(part[1], bytes)):
            continue
        after = parts[i + 1] if i + 1 < len(parts) else b""
        around = b" ".join(x for x in (part[0], after) if isinstance(x, bytes))
        if re.search(rf"\bUID\s+{uid}\b", around.decode("ascii", errors="replace")):
            raw += part[1]
    headers = email_lib.message_from_bytes(raw)
    keys = {_message_id_key(v) for v in headers.get_all("Message-ID") or []}
    return {k for k in keys if k}


def _trash_inbox_uid(imap: Any, uid: str, wanted: str) -> None:
    """Move INBOX message ``uid`` to the Trash folder, or raise.

    It runs in one worker thread, so no other command can select another
    folder between the steps. It never sends a plain EXPUNGE. ``wanted`` is
    the compare key of the stored Message-ID (``_message_id_key``). The mail
    at the UID must hold that one Message-ID, or nothing moves (task 4095)."""
    trash = _find_trash_folder(imap)
    if not trash:
        raise RuntimeError("The IMAP account has no Trash folder")
    if trash.upper() == "INBOX":
        raise RuntimeError("The IMAP Trash folder is INBOX")
    caps = _capabilities(imap)

    typ, _ = imap.select("INBOX", readonly=False)
    if typ != "OK":
        raise RuntimeError(f"IMAP SELECT INBOX answered {typ}")
    typ, data = imap.uid("SEARCH", None, f"UID {uid}")
    found = b" ".join(d for d in (data or []) if isinstance(d, bytes)).split()
    if typ != "OK" or uid.encode() not in found:
        raise RuntimeError(f"IMAP UID {uid} is not in INBOX")
    keys = _message_id_at(imap, uid)
    if not keys:
        raise RuntimeError(f"IMAP UID {uid} has no Message-ID to check")
    if keys != {wanted}:
        # A rebuild of INBOX gave the UID to another mail (task 4095).
        raise RuntimeError(f"IMAP UID {uid} names another mail now")

    target = _imap_quote(trash)
    if "MOVE" in caps:
        typ, _ = imap.uid("MOVE", uid, target)
        if typ != "OK":
            raise RuntimeError(f"IMAP UID MOVE answered {typ}")
        return

    typ, _ = imap.uid("COPY", uid, target)
    if typ != "OK":
        raise RuntimeError(f"IMAP UID COPY answered {typ}")
    typ, _ = imap.uid("STORE", uid, "+FLAGS.SILENT", "(\\Deleted)")
    if typ != "OK":
        # The copy is in Trash and the original is in INBOX, not flagged.
        raise RuntimeError(f"IMAP STORE answered {typ}")
    if "UIDPLUS" not in caps:
        # No safe expunge of one UID. The copy is in Trash, and the original
        # stays flagged \Deleted until the next expunge of any client.
        _log.info("imap.trash_left_flagged reason=no_uidplus")
        return
    try:
        typ, _ = imap.uid("EXPUNGE", uid)
    except imaplib.IMAP4.error as exc:
        typ = f"error {str(exc)[:80]}"
    if typ != "OK":
        # The copy is in Trash, so the trash stands. The original keeps its
        # \Deleted flag, as on a server with no UIDPLUS.
        _log.warning("imap.trash_expunge_not_ok answer=%s", typ)


# -- The file of one mail (task 6029) ------------------------------------------

#: The largest mail that a read of a file fetches, in bytes. The server names
#: the size first (``RFC822.SIZE``), so a larger mail is never fetched. It is
#: the 35 MiB of ``gmail.GMAIL_MAIL_MAX_BYTES``, which holds the 25 MB of
#: files that a forward and a saved chat file allow, in base64.
FILE_MAIL_MAX_BYTES = 36_700_160

#: The most seconds of one read of a mail, from its first command. A timer
#: shuts the socket down, so a slow server cannot hold a worker thread.
FILE_READ_S = 60.0

#: The bytes that one read copies to write attached mails again, and its seconds
#: (:func:`_files_of_mail`). A real mail has few levels, and this is 10 copies
#: of the largest one. The timer of :data:`FILE_READ_S` has ended then.
FILE_BUILD_WORK = 10 * FILE_MAIL_MAX_BYTES
FILE_BUILD_S = 10.0

#: The seconds that the read looks in the other folders for a moved mail.
FILE_SEARCH_S = 15.0

#: The folders that this search leaves out. Anyone can put a mail in Junk, and
#: a mail in Trash or Drafts is not the mail of the row.
_NOT_SEARCHED = frozenset({"junk", "trash", "drafts"})

_MAIL_MOVED = (
    "This mail moved or was deleted in the mailbox, so its file cannot be "
    "read here. Open it in the mail app."
)
#: After the product name. It says what is known: there is no proof.
_TEXT_UNPROVED = (
    " could not confirm that the mail on the mail server is still this one, "
    "so it does not show a text. Open the mail in your mail program."
)
_SEARCH_FAILED = "The search took too long. Try again in a few minutes."
_FILE_TOO_DEEP = (
    "This mail holds too many mails inside each other, so this one cannot be "
    "read here. Open it in the mail app."
)
_FILE_SLOW = "The files of this mail took too long to read. Try again in a few minutes."
_FILE_NOT_FOUND = (
    "The mail in the mailbox does not hold this file any more, so it cannot "
    "be read here. Open the mail in the mail app."
)
_FILE_MAIL_TOO_LARGE = (
    f"This mail is larger than {FILE_MAIL_MAX_BYTES // (1024 * 1024)} MB, so "
    "its file cannot be read here. Open it in the mail app."
)
_TEXT_TOO_LARGE = _FILE_MAIL_TOO_LARGE.replace("file", "text")


class _FilePart(NamedTuple):
    """One file of a parsed mail. ``index`` is its place in ``walk()``, and
    ``place`` is the stored id of the file."""

    index: int
    part: Any
    filename: str
    size: int
    place: str


#: The least bytes of an inline picture that the import stores as a file. A
#: smaller one is a logo of a signature (task 6040). IMAP shows no inline
#: picture in the body, so a member sees a larger one only as a file.
INLINE_PICTURE_MIN_BYTES = 50 * 1024


def _is_file_part(part: Any) -> bool:
    """True when the import stores this part as an attachment.

    ⚠️ Each stored ordinal comes from this test. A change of it gives a stored
    ordinal to another file. So an inline file has its own test, and its own
    ids (:func:`_inline_files`)."""
    return "attachment" in str(part.get("Content-Disposition", ""))


def _inline_file(part: Any) -> tuple[str, int] | None:
    """The name and the size of a part that is no attachment and is still a
    file (task 6040): a named document (``base.inline_document``), or a named
    picture that is too large for the logo of a signature.

    It never raises: a part with a broken name is no file, and the mail still
    imports."""
    with contextlib.suppress(Exception):
        name, kind = part.get_filename(), part.get_content_type()
        document = inline_document(name, kind)
        if document or (name and kind.startswith("image/")):
            size = len(part.get_payload(decode=True) or b"")
            if size >= (1 if document else INLINE_PICTURE_MIN_BYTES) or (
                    kind == "message/rfc822"):
                return name, size
    return None


def _file_parts(parsed: Any) -> list[_FilePart]:
    """The attachments of a parsed mail, in the order of the import (task 6029).

    The import and the read of a file share it, so the two never drift. The
    stored id of a file is its place in this list, from 1. ``walk()`` also
    enters an attached mail, so the files of that mail count too. An inline
    file is not here (:func:`_inline_files`)."""
    found: list[_FilePart] = []
    if not parsed.is_multipart():
        return found
    for index, part in enumerate(parsed.walk()):
        if not _is_file_part(part):
            continue
        payload = part.get_payload(decode=True)
        found.append(_FilePart(
            index, part, part.get_filename() or f"attachment-{len(found)}",
            len(payload) if payload else 0, f"{len(found) + 1}"))
    return found


def _inline_files(parsed: Any) -> list[_FilePart]:
    """The inline files of a parsed mail (task 6040).

    The stored id is ``i`` and the place of the part in ``walk()``. So it
    moves no ordinal of :func:`_file_parts` that is stored, and a change of
    :func:`_inline_file` moves no id at all."""
    if not parsed.is_multipart():
        return []
    return [_FilePart(index, part, *inline, f"i{index}")
            for index, part in enumerate(parsed.walk())
            if not _is_file_part(part) and (inline := _inline_file(part)) is not None]


def _parse_as_import(raw: bytes) -> Any:
    """The mail as the import parses it, from text with each bad byte
    replaced. So a name and a size compare equal with the stored ones."""
    return parse_mail(raw.decode("utf-8", errors="replace"))


def _one_file(files: list[_FilePart], want: FileWanted) -> _FilePart | ProviderFileRefused:
    """One file of a mail, or the refusal.

    The part at the stored place must have the stored name and size. Else the
    one part that has both is the file. With none or several it refuses, and
    never gives a wrong file. The stored size of an attached mail is 0, and
    its bytes are its mail (:func:`_mail_bytes`)."""
    def _fits(f: _FilePart) -> bool:
        return (f.filename.replace("\x00", "") == want.filename
                and (want.size is None or f.size == want.size))

    at_place = [f for f in files if f.place == want.attachment_id]
    fits = [f for f in at_place if _fits(f)] or [f for f in files if _fits(f)]
    if len(fits) != 1:
        return ProviderFileRefused("mismatch" if not fits else "ambiguous", _FILE_NOT_FOUND)
    return fits[0]


def _build_costs(root: Any) -> dict[int, int]:
    """The bytes that the generator copies to write each part of a mail, by the
    ``id`` of the part: its size times its levels, because the generator copies
    the whole part once for each level. One pass, with no recursion."""
    order: list[Any] = [root]
    for part in order:  # it grows while it runs
        if part.is_multipart():
            order.extend(part.get_payload())
    weight: dict[int, tuple[int, int]] = {}
    for part in reversed(order):  # each part comes after the one that holds it
        size = sum(len(k) + len(str(v)) for k, v in part.raw_items())
        levels = 0
        if part.is_multipart():
            for sub in part.get_payload():
                size += weight[id(sub)][0]
                levels = max(levels, weight[id(sub)][1])
        else:
            size += len(part.get_payload(decode=True) or b"") * 4 // 3
        weight[id(part)] = (size, levels + 1)
    return {key: size * levels for key, (size, levels) in weight.items()}


def _is_attached_mail(part: Any) -> bool:
    return part.get_content_type() == "message/rfc822" and part.is_multipart()


class _AsItCame(email_lib.policy.Compat32):
    """How an attached mail is written: each header as it came in. The other
    policies parse and fold a header again, which is slow for a long one."""

    def fold_binary(self, name: str, value: Any) -> bytes:
        lines = re.split(r"\r\n|\r|\n", f"{name}: {value}")
        return (self.linesep.join(lines) + self.linesep).encode("utf-8", "surrogateescape")


_AS_IT_CAME = _AsItCame(linesep="\r\n", cte_type="8bit", mangle_from_=False)


def _mail_bytes(part: Any) -> bytes:
    """The mail inside an attached mail, the bytes of an ``.eml`` file (task
    6040). RFC 2046 gives such a part no base64, and some senders use it. The
    parser then reads the base64 text as the body of a mail."""
    mail = part.get_payload(0)
    encoding = str(part.get("Content-Transfer-Encoding", "")).strip().lower()
    if encoding == "base64" and not len(mail):  # a mail with no header at all
        # ``decode=True`` gives the bytes. Without it, the parser decodes them
        # in the charset that the sender names, and ``punycode`` takes minutes.
        with contextlib.suppress(ValueError):
            return base64.b64decode(mail.get_payload(decode=True) or b"")
    with contextlib.suppress(Exception):  # no bytes answers 422 with words
        return mail.as_bytes(policy=_AS_IT_CAME)
    return b""


def _files_of_mail(
    raw: bytes, parsed: Any, wanted: list[FileWanted],
) -> list[bytes | ProviderFileRefused]:
    """The files of the mail ``raw``, which ``parsed`` holds as the import
    parses it. Names and sizes compare in that view.

    A part with raw 8-bit bytes is damaged in that view, and so is its stored
    size. So the bytes then come from a second parse, of the bytes.

    ⚠️ Attached mails inside each other hold one another, so 100 of them hold
    the mail 100 times (1 GB). So they come last, and they get
    :data:`FILE_MAIL_MAX_BYTES`, :data:`FILE_BUILD_WORK` and :data:`FILE_BUILD_S`
    in all. The other files are parts of their own, so together they are never
    larger than the mail."""
    exact: list[Any] | None = None
    if not raw.isascii():
        exact = list(parse_mail(raw).walk())
        # The two parses split the mail on the same lines. If not, refuse.
        if len(exact) != sum(1 for _ in parsed.walk()):
            return [ProviderFileRefused("mismatch", _FILE_NOT_FOUND) for _ in wanted]
    files = _file_parts(parsed) + _inline_files(parsed)
    chosen = [_one_file(files, want) for want in wanted]
    found: list[bytes | ProviderFileRefused] = []
    mails: list[tuple[int, Any]] = []
    for place, file in enumerate(chosen):
        if isinstance(file, ProviderFileRefused):
            found.append(file)
            continue
        part = exact[file.index] if exact is not None else file.part
        if _is_attached_mail(part):
            mails.append((place, part))
            found.append(b"")
        else:
            found.append(part.get_payload(decode=True) or b"")
    left, end = FILE_MAIL_MAX_BYTES, time.monotonic() + FILE_BUILD_S
    work = FILE_BUILD_WORK
    costs = _build_costs(exact[0] if exact is not None else parsed) if mails else {}
    for place, part in mails:
        cost = costs[id(part)]
        if left <= 0 or cost > work:
            found[place] = ProviderFileRefused("too_deep", _FILE_TOO_DEEP, status=413)
        elif time.monotonic() > end:
            found[place] = ProviderFileRefused("slow", _FILE_SLOW, status=503)
        else:
            found[place] = raw_mail = _mail_bytes(part)
            left -= len(raw_mail)
            work -= cost
    return found


def _is_the_mail(parsed: Any, wanted: str) -> bool:
    """True when the mail has the stored Message-ID, or when none is stored.

    It reads the id as the import does, from the same parse, so the two agree
    for any shape of the header. The import takes the In-Reply-To of a mail
    with no Message-ID. Python cuts an odd id such as ``<a@b@c>``, so the raw
    text of the header counts too."""
    return not wanted or wanted in (
        _header_ids(parsed, "Message-ID") or _header_ids(parsed, "In-Reply-To"))


def _header_ids(parsed: Any, name: str) -> set[str]:
    """The compare keys of the ids in one header of a mail."""
    values = [str(parsed.get(name, "")), *raw_header_values(parsed, name)]
    return {k for k in map(_message_id_key, values) if k}


def _import_id(parsed: Any) -> str:
    """The id of a mail as the import stores it, with each cut of Python. The
    In-Reply-To stands in for a Message-ID that is not there."""
    return (str(parsed.get("Message-ID", "")).strip()
            or str(parsed.get("In-Reply-To", "")).strip())


def _is_the_stored(imap: Any, uid: str, parsed: Any, stored: StoredMail) -> bool:
    """True when the mail ``uid`` of the selected folder is the stored one, so
    a member may read its text (task 6066).

    The Message-ID of the row proves it. Each other row needs the arrival date
    too, to the second, which costs one more command:

    * a row with no id, or an old row whose ``message_id`` can be the one of its
      PARENT.
    * a row with an id that Python cut, such as ``<a`` of ``<a:b@x>``. It is
      compared with the same cut of the mail, as the import stores it.

    Such a row never takes a mail whose id the row does not know."""
    own = _message_id_key(stored.own_id)
    if own:
        return own in _header_ids(parsed, "Message-ID")
    wanted = stored.own_id or stored.message_id or ""
    if _message_id_key(wanted):
        known = _is_the_mail(parsed, _message_id_key(wanted))
    else:
        known = wanted.strip() == _import_id(parsed)
    if stored.received_at is None or not known:
        return False
    date = _uid_dates(imap, [int(uid)]).get(int(uid))
    return date is not None and _aware(date) == _aware(
        stored.received_at).replace(microsecond=0)


def _answer_bytes(data: Any) -> bytes:
    """Each byte of one FETCH answer, whatever its shape: a literal, a quoted
    string, or an attribute before or after it."""
    flat: list[bytes] = []
    for item in data or []:
        flat += [x for x in (item if isinstance(item, tuple) else (item,))
                 if isinstance(x, bytes)]
    return b" ".join(flat)


def _mail_size(imap: Any, uid: str) -> int | None:
    """The bytes of mail ``uid`` of the selected folder, or None when the
    folder has no such mail."""
    status, data = imap.uid("FETCH", uid, "(UID RFC822.SIZE)")
    size = re.search(rb"\bRFC822\.SIZE\s+(\d+)", _answer_bytes(data), re.IGNORECASE)
    return int(size.group(1)) if status == "OK" and size else None


def _mail_at(imap: Any, mailbox: str, uid: str) -> bytes | None:
    """The raw bytes of mail ``uid`` of ``mailbox``, or None when it is not
    there. ``BODY.PEEK[]`` leaves the mail unread. A mail over
    :data:`FILE_MAIL_MAX_BYTES` raises before the fetch."""
    if imap.select(_imap_quote(mailbox), readonly=True)[0] != "OK":
        return None
    size = _mail_size(imap, uid)
    if size is None:
        return None
    if size > FILE_MAIL_MAX_BYTES:
        raise ProviderFileRefused("too_large", _FILE_MAIL_TOO_LARGE, status=413)
    status, data = imap.uid("FETCH", uid, "(UID BODY.PEEK[])")
    found = [p[1] for p in data or []
             if isinstance(p, tuple) and len(p) > 1 and isinstance(p[1], bytes)]
    if status != "OK" or not found:
        raise RuntimeError(f"IMAP UID FETCH answered {status}")
    return max(found, key=len)


def _searched_folders(imap: Any, mailbox: str) -> list[str]:
    """The folders where a moved mail can be, the folder of the row first."""
    names = [mailbox]
    for flags, name in _open_folders(imap):
        last = re.split(r"[/.]", name)[-1]
        kind = {f.lstrip("\\") for f in flags} | {
            canonical_folder(name), canonical_folder(last)}
        if name.isascii() and not (kind & _NOT_SEARCHED or name in TRASH_FOLDER_NAMES):
            names.append(name)
    return list(dict.fromkeys(names))


def _find_moved(
    imap: Any, mailbox: str, wanted: str, arrived: datetime | None,
) -> tuple[str, str] | None:
    """The folder and the UID of the moved mail, or None.

    It has the Message-ID ``wanted`` and the arrival date ``arrived``, to the
    second. A sender can write any Message-ID. A sender cannot write the
    INTERNALDATE, which the server gives a mail as it arrives, which COPY and
    MOVE keep, and which the import stores. Two such mails of different sizes
    are both refused. After :data:`FILE_SEARCH_S` it refuses too."""
    # Printable ASCII only: a mail chose this text, and it goes in a command.
    if arrived is None or not re.fullmatch(r"[!-~]{1,500}", wanted):
        return None
    arrived = _aware(arrived).replace(microsecond=0)
    sock = getattr(imap, "sock", None)
    if sock is not None:
        sock.settimeout(FILE_SEARCH_S)
    end = time.monotonic() + FILE_SEARCH_S
    hits: list[tuple[str, str, int]] = []
    try:
        for name in _searched_folders(imap, mailbox):
            if imap.select(_imap_quote(name), readonly=True)[0] != "OK":
                continue
            found = _search_uids(imap, "HEADER", "Message-ID", _imap_quote(wanted))
            dates = _uid_dates(imap, found)
            for hit in found:
                date = dates.get(hit)
                if date is None or _aware(date) != arrived:
                    continue
                # SEARCH HEADER finds a part of a value, so check the hit, with
                # the one compare of the two ids.
                _s, data = imap.uid(
                    "FETCH", str(hit), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
                header = b"".join(p[1] for p in data or [] if isinstance(p, tuple))
                if header.strip() and not _is_the_mail(_parse_as_import(header), wanted):
                    continue
                size = _mail_size(imap, str(hit))
                if size is not None:
                    hits.append((name, str(hit), size))
            if time.monotonic() > end:
                raise TimeoutError
    except (OSError, imaplib.IMAP4.error, RuntimeError):
        raise ProviderFileRefused("search_failed", _SEARCH_FAILED, status=503) from None
    if len({size for _name, _hit, size in hits}) > 1:
        raise ProviderFileRefused("several_mails", _MAIL_MOVED)
    if sock is not None:
        sock.settimeout(_TIMEOUT_DEFAULT_S)
    return hits[0][:2] if hits else None


def _mail_of_files(
    imap: Any, mailbox: str, uid: str, wanted: str, arrived: datetime | None,
    *, proves: Callable[[Any], bool] | None = None, search: bool = True,
) -> tuple[bytes, Any]:
    """The mail that holds the files: its raw bytes, and its parse.

    A stored UID can name no mail, or another mail: a client moved the mail,
    or the server built the folder again. So the mail at the UID must hold the
    stored Message-ID ``wanted``, else the read looks for the mail. With no
    stored Message-ID the UID alone names the mail, and ``_one_file`` still
    checks the name and the size of each file.

    A read of a text gives ``proves``, a stricter test of the mail at the UID."""
    raw = _mail_at(imap, mailbox, uid) if re.fullmatch(r"[0-9]+", uid) else None
    if raw is not None:
        parsed = _parse_as_import(raw)
        if proves(parsed) if proves is not None else _is_the_mail(parsed, wanted):
            return raw, parsed
    code = "moved_uid_gone" if raw is None else "moved_other_mail"
    del raw
    found = _find_moved(imap, mailbox, wanted, arrived) if search else None
    raw = _mail_at(imap, *found) if found else None
    if raw is not None:
        parsed = _parse_as_import(raw)
        if _is_the_mail(parsed, wanted):
            return raw, parsed
    raise ProviderFileRefused(code, _MAIL_MOVED)


@contextlib.contextmanager
def _read_deadline(imap: Any) -> Iterator[None]:
    """End the commands of one read after :data:`FILE_READ_S`."""
    deadline = _Deadline(FILE_READ_S)
    sock = getattr(imap, "sock", None)
    if sock is not None:
        deadline.arm(sock)
    try:
        yield
    finally:
        deadline.cancel()


def _read_files(
    imap: Any, mailbox: str, uid: str, wanted_id: str, arrived: datetime | None,
    wanted: list[FileWanted],
) -> CheckedMail:
    """The files and the body of one mail. It runs on one worker thread, so no other
    command can select another folder between the steps. It ends after
    :data:`FILE_READ_S`, because the timer shuts the socket down."""
    with _read_deadline(imap):
        raw, parsed = _mail_of_files(imap, mailbox, uid, wanted_id, arrived)
    # 🔴 With no stored Message-ID, only the UID names this mail, and that can be
    # another one. A file has its name and size too. A body has no such proof.
    body: tuple[str | None, str | None] = _bodies(parsed) if wanted_id else (None, None)
    return CheckedMail(_files_of_mail(raw, parsed, wanted), *body)


def _read_message(
    imap: Any, mailbox: str, uid: str, stored: StoredMail, search: bool,
) -> EmailMessage:
    """The stored mail, on one worker thread, as :func:`_read_files`."""
    with _read_deadline(imap):
        raw, parsed = _mail_of_files(
            imap, mailbox, uid,
            _message_id_key(stored.own_id) or _message_id_key(stored.message_id),
            stored.received_at, search=search,
            proves=lambda found: _is_the_stored(imap, uid, found, stored))
    message = _parse_imap_raw_message(
        raw.decode("utf-8", errors="replace"), uid, [], "", parsed)
    if message is None:
        raise ValueError("The mail did not parse")
    return message


# -- IMAP message parsing helpers ----------------------------------------------


def _decode_imap_header(value: str) -> str:
    """Decode RFC 2047 encoded header values."""
    if not value:
        return ""
    try:
        parts = decode_header(value)
        result = ""
        for part, charset in parts:
            if isinstance(part, bytes):
                result += decode(part, charset)
            else:
                result += str(part)
        return result
    except Exception:
        return value


def _parse_imap_internaldate(raw_date: str) -> datetime | None:
    """Parse IMAP INTERNALDATE format into a timezone-aware datetime."""
    if not raw_date:
        return None
    try:
        # INTERNALDATE format: "17-Jun-2026 14:30:00 +0000"
        raw_str = raw_date.strip().strip('"')
        dt = parsedate_to_datetime(raw_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _internaldate_text(line: str) -> str:
    """The quoted value of ``INTERNALDATE`` in one FETCH line, or ""."""
    found = re.search(r'INTERNALDATE\s+"([^"]*)"', line)
    return found.group(1) if found else ""


_FLAGS = re.compile(r"FLAGS\s+\(([^)]*)\)")


def _parse_imap_fetch_full(msg_data: list) -> list[EmailMessage]:
    """Parse IMAP FETCH response with full BODY[].

    Used by the sync, the import, "Load older" and get_message. A server can
    name an attribute before the literal or after it, so each mail reads the
    line of its literal and the line that follows it.
    """
    messages: list[EmailMessage] = []
    parts = list(msg_data)

    for i, item in enumerate(parts):
        if item is None or not isinstance(item, tuple):
            continue

        line = item[0].decode("utf-8", errors="replace") if isinstance(item[0], bytes) else str(item[0])
        after = parts[i + 1] if i + 1 < len(parts) else b""
        if isinstance(after, bytes):
            line += " " + after.decode("utf-8", errors="replace")
        uid_match = re.search(r"UID\s+(\d+)", line)
        uid = uid_match.group(1) if uid_match else ""

        # The search ends at the last ``)``. Else it looks for one from each
        # ``FLAGS (`` of a line that a hostile server sends (task 6069).
        flags_match = _FLAGS.search(line, 0, line.rfind(")") + 1)
        flags = flags_match.group(1).split() if flags_match else []

        raw_body = item[1].decode("utf-8", errors="replace") if isinstance(item[1], bytes) else str(item[1])

        msg = _parse_one_imap_message(raw_body, uid, flags, _internaldate_text(line))
        if msg:
            messages.append(msg)

    return messages


def _decode_body(payload: bytes, charset: str) -> str:
    """The text of one body part. A charset that is no real one, such as
    ``unknown-8bit`` or ``punycode``, reads as UTF-8 with each bad byte
    replaced, as the inbound receiver does. The mail is stored, never skipped
    (task 4016)."""
    return decode(payload, charset)


def _parse_one_imap_message(
    raw: str, uid: str, flags: list[str], internaldate: str
) -> EmailMessage | None:
    """One message of a FETCH batch, or None when it does not parse.

    One bad message never fails the whole batch (task 4016). The batch gives
    the other messages, and a log line names the UID. The sync cursor still
    moves past the UID, because ``sync_messages`` takes it from UIDNEXT. So
    the sync does not try that message again, and it stays on the server.
    """
    try:
        return _parse_imap_raw_message(raw, uid, flags, internaldate)
    except Exception as exc:
        _log.warning("IMAP message uid=%s did not parse (%s), so the sync "
                       "skips it", uid, type(exc).__name__)
        return None


def _bodies(parsed: Any) -> tuple[str, str | None]:
    """The text and the HTML of a parsed mail, for the import and for the read
    of one mail (task 6029)."""
    body_text = ""
    body_html = None
    if parsed.is_multipart():
        for part in parsed.walk():
            content_type = part.get_content_type()

            if _is_file_part(part):
                continue
            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    body_text = _decode_body(payload, charset)
            elif content_type == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    body_html = _decode_body(payload, charset)
    else:
        content_type = parsed.get_content_type()
        payload = parsed.get_payload(decode=True)
        if payload:
            charset = parsed.get_content_charset() or "utf-8"
            if content_type == "text/html":
                body_html = _decode_body(payload, charset)
            else:
                body_text = _decode_body(payload, charset)
    return body_text, body_html


def _parse_imap_raw_message(
    raw: str, uid: str, flags: list[str], internaldate: str, parsed: Any = None,
) -> EmailMessage | None:
    """Parse raw RFC 2822 message text into our normalized EmailMessage.
    ``parsed`` is the parse of ``raw`` when the caller has it."""
    if parsed is None:
        parsed = parse_mail(raw)

    # Headers
    subject = _decode_imap_header(str(parsed.get("Subject", "(no subject)")))
    # The address headers parse RAW, never the decoded value of the policy
    # (task 4016). Each ``From`` header counts, so two senders give none.
    from_addr = parse_sender(raw_header_values(parsed, "From"))
    to_addrs = parse_address_list(first_raw_header(parsed, "To"))
    cc_addrs = parse_address_list(first_raw_header(parsed, "Cc"))
    bcc_addrs = parse_address_list(first_raw_header(parsed, "Bcc"))
    thread_id_raw = str(parsed.get("Message-ID", "")).strip()
    # Task 5648 (§25): the conversation of the mail. ``persist`` decides the
    # thread from it when EMAIL_IMAP_THREADING_ORGS lists the org.
    refs = reference_ids(" ".join(raw_header_values(parsed, "References")),
                         " ".join(raw_header_values(parsed, "In-Reply-To")))

    # Body
    attachments: list[Attachment] = []

    # Task 6029: the id of a file is its place in this walk, and the read of
    # the file walks the mail again with the same function.
    for place, found in enumerate(_file_parts(parsed), start=1):
        attachments.append(Attachment(
            id=f"{uid}_{place}",
            filename=found.filename,
            mime_type=found.part.get_content_type(),
            size_bytes=found.size,
            provider_attachment_id=f"{place}",
            provider_part_id=f"{place}",
        ))

    body_text, body_html = _bodies(parsed)

    # Flags
    is_seen = "\\Seen" in flags
    is_flagged = "\\Flagged" in flags
    is_draft = "\\Draft" in flags

    # Determine folder from flags
    if is_draft:
        folder = "DRAFTS"
    elif "\\Deleted" in flags:
        folder = "TRASH"
    else:
        folder = "INBOX"

    labels: list[str] = flags

    # Snippet: first 200 chars of body_text
    snippet = body_text[:200] if body_text else (body_html[:200] if body_html else "")

    # Use thread_id from In-Reply-To if Message-ID not present
    thread_id = _import_id(parsed) or None

    unsubscribe_link = _parse_list_unsubscribe(
        str(parsed.get("List-Unsubscribe", ""))
    ) or find_unsubscribe_link_in_html(body_html)

    # Task 6040: the inline files come last, with ids of their own.
    attachments += [Attachment(
        id=f"{uid}_{f.place}", filename=f.filename,
        mime_type=f.part.get_content_type(), size_bytes=f.size,
        provider_attachment_id=f.place, provider_part_id=f.place, inline=True,
    ) for f in _inline_files(parsed)]

    return EmailMessage(
        provider_message_id=uid,
        thread_id=thread_id,
        # Task 4100: the mail's OWN Message-ID, or None. ``thread_id`` can
        # hold the In-Reply-To of the parent, so a trash check never reads it
        # for a mail outside INBOX (``gateway.routes.email.core``).
        internet_message_id=thread_id_raw or None,
        provider_id_reusable=True,
        folder=folder,
        labels=labels,
        from_address=from_addr,
        to_addresses=to_addrs,
        cc_addresses=cc_addrs,
        bcc_addresses=bcc_addrs,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        snippet=snippet,
        has_attachments=len(attachments) > 0,
        attachments=attachments,
        is_read=is_seen,
        is_starred=is_flagged,
        is_flagged=is_flagged,
        unsubscribe_link=unsubscribe_link,
        received_at=_parse_imap_internaldate(internaldate),
        thread_refs=refs,
    )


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
