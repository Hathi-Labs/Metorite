"""The ONE mail sender of the Console plane (OPC-PK-1a, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.2.

It has one function. :func:`send_text_mail` sends one text mail to one address.
A later mail of the Console uses it too. The caller makes the words.

⚠️ **Nothing calls this module yet, and it reads no environment.** The caller
gives a :class:`MailConfig`. OPC-PK-1b owns the settings and adds the caller,
behind ``OPERATOR_PASSKEY_SIGNIN``. ``httpx`` and ``ssl`` still honour the
environment themselves: the proxy values, ``SSL_CERT_FILE`` and
``SSL_CERT_DIR``.

``MailConfig.transport`` picks the transport:

* ``resend``: the HTTP API of Resend, through ``httpx``.
* ``smtp``: a relay, through ``smtplib``. The relay knows the sender by the IP
  address of the box, so this transport takes no password.

🔴 **A code never crosses a network in clear text.** SMTP needs TLS with a
checked certificate for each host but the three names of this machine.

🔴 **No log line and no error holds a mail.** Each one names the transport and
one reason: a status number or the class of an error. A relay can put the
address or the text in its error, so its words stop here.

**A send has 30 seconds, for the whole send** (:data:`SEND_TOTAL_S`). A relay
that sends one byte at a time, a slow TLS handshake, a slow name server and a
host with many addresses all count. :class:`_Attempt` holds the clock.

It blocks, so a caller runs it after the HTTP answer, in a background task.

Fence: ``tests/unit/test_operator_mail.py``.
"""
from __future__ import annotations

import contextlib
import logging
import re
import smtplib
import socket
import ssl
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.utils import formatdate, make_msgid
from typing import Any

import httpx

__all__ = [
    "MailConfig",
    "MailNotConfigured",
    "MailRefused",
    "MailSendFailed",
    "send_text_mail",
    "set_transport",
]

_log = logging.getLogger("platform.operator_mail")

RESEND_ENDPOINT = "https://api.resend.com/emails"

#: The limit of one connect (§8.2). A host with many addresses gets it for each.
CONNECT_TIMEOUT_S = 10.0

#: The limit of the whole send, on both transports (§8.2). It includes each
#: connect, the TLS handshake and each read.
SEND_TOTAL_S = 30.0

#: The hosts that need no TLS: this machine, for a local mail sink.
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

#: The port where TLS starts with the connection. Each other port uses STARTTLS.
_IMPLICIT_TLS_PORT = 465

_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"

#: A host name, or an IPv4 address.
_HOST = re.compile(rf"(?=.{{1,253}}\Z){_LABEL}(?:\.{_LABEL})*")

#: One address and nothing else: no list, no display name, no line break. Only
#: ASCII, because a mail header and an SMTP command hold nothing else.
_ONE_ADDRESS = re.compile(rf"(?=[^@]{{1,64}}@){_ATOM}(?:\.{_ATOM})*@{_HOST.pattern}")

#: A key goes in an HTTP header, so it is printable ASCII with no space. Any
#: other key makes ``httpcore`` write the header, and the key, in a DEBUG line.
_KEY = re.compile(r"[!-~]+")

#: The start of an encoded word. A mail program decodes it, so the name or the
#: address that a person reads is then not the one that this module checked.
_ENCODED_WORD = "=?"

#: Tests set a mock transport here (``httpx.MockTransport``). Production leaves
#: it ``None``, and httpx uses the network.
_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    """Replace the network of ``resend`` for tests. ``None`` puts it back."""
    global _transport
    _transport = transport


class MailNotConfigured(Exception):
    """A field of the config has no value, or a wrong value.

    It names the field and never the value. OPC-PK-1b gives it the name of the
    setting, for its 503.
    """

    def __init__(self, name: str) -> None:
        super().__init__(f"the mail config needs {name}: it is empty, or it is not valid")
        self.name = name


class MailRefused(ValueError):
    """The caller gave a mail that this module does not send.

    ``part`` is ``recipient``, ``subject`` or ``text``. It never holds the value.
    """

    def __init__(self, part: str) -> None:
        super().__init__(f"the {part} of the mail is not valid")
        self.part = part


class MailSendFailed(Exception):
    """The transport did not take the mail. It holds no word of the mail."""

    def __init__(self, transport: str, reason: str) -> None:
        super().__init__(f"the {transport} transport did not take the mail ({reason})")
        self.transport = transport
        self.reason = reason


def _is_one_address(value: object) -> bool:
    return (
        isinstance(value, str)
        and _ENCODED_WORD not in value
        and _ONE_ADDRESS.fullmatch(value) is not None
    )


def _one_line(value: object) -> bool:
    """True for a text that a header can hold.

    It has some text, no control character, no lone surrogate and no encoded
    word. ``isprintable`` is false for the second and the third.
    """
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value.isprintable()
        and _ENCODED_WORD not in value
    )


def _is_text(value: object) -> bool:
    """True for a text that UTF-8 can hold: one with no lone surrogate."""
    if not isinstance(value, str):
        return False
    return not any("\ud800" <= char <= "\udfff" for char in value)


@dataclass(frozen=True)
class MailConfig:
    """How one box sends its mail. A config with a missing part cannot exist."""

    transport: str = ""
    #: One bare address. ``brand_name`` is the name that the mail shows with it.
    sender: str = ""
    brand_name: str = ""
    #: For ``resend`` only.
    resend_key: str = field(default="", repr=False)
    #: For ``smtp`` only.
    smtp_host: str = ""
    smtp_port: int = 0

    def __post_init__(self) -> None:
        for name in ("transport", "sender", "brand_name", "resend_key", "smtp_host"):
            if not isinstance(getattr(self, name), str):
                raise MailNotConfigured(name)
        if type(self.smtp_port) is not int:  # a bool is an int too
            raise MailNotConfigured("smtp_port")
        if self.transport not in {"resend", "smtp"}:
            raise MailNotConfigured("transport")
        if not _is_one_address(self.sender):
            raise MailNotConfigured("sender")
        if not _one_line(self.brand_name):
            raise MailNotConfigured("brand_name")
        if self.transport == "resend":
            if not _KEY.fullmatch(self.resend_key):
                raise MailNotConfigured("resend_key")
            return
        if self.smtp_host not in _LOCAL_HOSTS and not _HOST.fullmatch(self.smtp_host):
            raise MailNotConfigured("smtp_host")
        if not 1 <= self.smtp_port <= 65535:
            raise MailNotConfigured("smtp_port")

    @property
    def from_header(self) -> str:
        """The brand as the display name, and the address of the sender."""
        name = self.brand_name.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{name}" <{self.sender}>'


def send_text_mail(config: MailConfig, *, to: str, subject: str, text: str) -> None:
    """Send one text mail to one address, or raise.

    It raises these errors and no other:

    * :class:`MailNotConfigured`: *config* is not a :class:`MailConfig`.
    * :class:`MailRefused`: the recipient is not one address, the subject is
      not one line, or the text is not text.
    * :class:`MailSendFailed`: the transport did not take the mail. The reason
      is ``timeout`` when the whole send reached :data:`SEND_TOTAL_S`. It means
      "perhaps sent", because the relay can hold the mail before its answer.

    For the last two it has then written the one log line of the failure.
    """
    if not isinstance(config, MailConfig):
        raise MailNotConfigured("config")
    for part, good in (
        ("recipient", _is_one_address(to)),
        ("subject", _one_line(subject)),
        ("text", _is_text(text)),
    ):
        if not good:
            _log_failure(config.transport, f"refused {part}")
            raise MailRefused(part)

    send = _send_resend if config.transport == "resend" else _send_smtp
    reason = _Attempt().run(lambda attempt: send(attempt, config, to, subject, text))
    if reason is not None:
        _log_failure(config.transport, reason)
        raise MailSendFailed(config.transport, reason)
    _log.info(
        "operator_mail.sent transport=%s", config.transport,
        extra={"mail_transport": config.transport},
    )


def _log_failure(transport: str, reason: str) -> None:
    """The one log line of a failure. The journal prints no ``extra``."""
    _log.warning(
        "operator_mail.send_failed transport=%s reason=%s", transport, reason,
        extra={"mail_transport": transport, "mail_reason": reason},
    )


class _Attempt:
    """One send in a thread of its own, with one limit for all of it.

    A socket timeout is for one read, so a relay that sends one byte at a time
    never meets it. Here the caller waits for the thread, and no longer than
    the limit. It then shuts the connection down, so the thread ends too. A
    thread that has no connection yet stops at :meth:`watch`, so no mail leaves
    after the limit.

    It keeps a DUPLICATE of the socket. TLS detaches the first one, and a
    shutdown of the duplicate still ends the same connection.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._socket: socket.socket | None = None
        self._over = False
        self._reason: str | None = "NoAnswer"
        #: The transport has the mail. What comes after is no failure.
        self.accepted = False

    def watch(self, connection: socket.socket) -> None:
        """Take a new connection. It raises when the limit has passed."""
        with self._lock:
            if self._over:
                raise TimeoutError
            old, self._socket = self._socket, connection.dup()
        if old is not None:
            old.close()

    def run(self, job: Callable[[_Attempt], str | None]) -> str | None:
        """Run *job*. Return ``None``, or the reason of the failure."""

        def work() -> None:
            try:
                self._reason = job(self)
            except Exception as exc:
                # The class only. The error of a library can hold the mail.
                self._reason = type(exc).__name__

        thread = threading.Thread(target=work, name="operator-mail", daemon=True)
        try:
            thread.start()
        except RuntimeError:  # the box cannot start a thread
            return "RuntimeError"
        late = True
        try:
            thread.join(SEND_TOTAL_S)
            late = thread.is_alive()
        finally:
            # Also for a ``KeyboardInterrupt`` in the caller: no socket stays open.
            self._end(shut_down=late)
        if self.accepted:
            return None
        return "timeout" if late else self._reason

    def _end(self, *, shut_down: bool) -> None:
        """Close the duplicate. With *shut_down*, end the connection of the thread."""
        with self._lock:
            self._over = True
            connection, self._socket = self._socket, None
        if connection is not None:
            with contextlib.suppress(OSError), connection:
                if shut_down:
                    connection.shutdown(socket.SHUT_RDWR)


def _send_resend(
    attempt: _Attempt, config: MailConfig, to: str, subject: str, text: str
) -> str | None:
    """Send through Resend. Return ``None``, or the reason of the failure.

    It reads the status only. The body can hold the address, so it stays there.
    """

    def trace(event: str, info: dict[str, Any]) -> None:
        if event == "connection.connect_tcp.complete":
            attempt.watch(info["return_value"].get_extra_info("socket"))

    with (
        httpx.Client(
            transport=_transport,
            timeout=httpx.Timeout(None, connect=CONNECT_TIMEOUT_S),
            follow_redirects=False,
        ) as client,
        client.stream(
            "POST",
            RESEND_ENDPOINT,
            headers={"Authorization": f"Bearer {config.resend_key}"},
            json={"from": config.from_header, "to": to, "subject": subject, "text": text},
            extensions={"trace": trace},
        ) as answer,
    ):
        attempt.accepted = answer.is_success
        return None if answer.is_success else f"status {answer.status_code}"


def _send_smtp(
    attempt: _Attempt, config: MailConfig, to: str, subject: str, text: str
) -> str | None:
    """Send through the relay. Return ``None``, or the reason of the failure."""
    sender_domain = config.sender.rpartition("@")[2]
    message = EmailMessage(policy=SMTP_POLICY)
    message["From"] = config.from_header
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=sender_domain)
    # No 8-bit body, because a relay can lack ``8BITMIME``.
    message.set_content(text, cte="quoted-printable")
    try:
        client = _connect_smtp(attempt, config, sender_domain)
        try:
            client.send_message(message, from_addr=config.sender, to_addrs=[to])
            attempt.accepted = True
            client.quit()
        finally:
            client.close()
    except smtplib.SMTPResponseException as exc:
        return f"status {exc.smtp_code}"
    except smtplib.SMTPRecipientsRefused as exc:
        codes = [code for code, _words in exc.recipients.values()]
        return f"refused recipient, status {codes[0]}"
    return None


class _WatchedSMTP(smtplib.SMTP):
    """``smtplib`` with the connection given to the attempt before the first read.

    The connect has its own limit. After it, only the limit of the whole send
    counts, so the socket itself has none.
    """

    def __init__(self, attempt: _Attempt, host: str, port: int, helo_name: str) -> None:
        self._attempt = attempt
        super().__init__(host, port, local_hostname=helo_name, timeout=CONNECT_TIMEOUT_S)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        connection: socket.socket = super()._get_socket(host, port, timeout)  # type: ignore[misc]
        try:
            self._attempt.watch(connection)
        except TimeoutError:
            connection.close()
            raise
        connection.settimeout(None)
        return connection


class _WatchedSMTPS(smtplib.SMTP_SSL, _WatchedSMTP):
    """The same, with TLS from the start. ``SMTP_SSL`` wraps the socket that
    :meth:`_WatchedSMTP._get_socket` returns."""

    def __init__(self, attempt: _Attempt, host: str, port: int, helo_name: str) -> None:
        self._attempt = attempt
        smtplib.SMTP_SSL.__init__(
            self, host, port, local_hostname=helo_name, timeout=CONNECT_TIMEOUT_S,
            context=ssl.create_default_context(),
        )


def _connect_smtp(attempt: _Attempt, config: MailConfig, helo_name: str) -> smtplib.SMTP:
    """A connection that is ready for the mail, with TLS where it must be.

    ``starttls`` raises when the relay does not offer TLS or refuses it, so the
    mail then never leaves. The context checks the certificate and the name of
    the host. ``smtplib`` with no context checks neither.

    The greeting gives the domain of the sender. A relay can refuse the name of
    this machine, which is the default of ``smtplib``.
    """
    host, port = config.smtp_host, config.smtp_port
    if port == _IMPLICIT_TLS_PORT:
        return _WatchedSMTPS(attempt, host, port, helo_name)
    client = _WatchedSMTP(attempt, host, port, helo_name)
    if host not in _LOCAL_HOSTS:
        try:
            client.starttls(context=ssl.create_default_context())
        except BaseException:
            client.close()
            raise
    return client
