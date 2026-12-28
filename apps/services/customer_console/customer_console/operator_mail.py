"""The ONE mail sender of the Console plane (OPC-PK-1a, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.2.

It has one function. :func:`send_text_mail` sends one text mail to one address.
A later mail of the Console uses it too. The caller makes the words.

⚠️ **Nothing calls this module yet, and it reads no environment.** The caller
gives a :class:`MailConfig`. OPC-PK-1b owns the settings and adds the caller,
behind ``OPERATOR_PASSKEY_SIGNIN``.

``MailConfig.transport`` picks the transport:

* ``resend``: the HTTP API of Resend, through ``httpx``.
* ``smtp``: a relay, through ``smtplib``. The relay knows the sender by the IP
  address of the box, so this transport takes no password.

🔴 **A code never crosses a network in clear text.** SMTP needs TLS with a
checked certificate for each host but the three names of this machine.

🔴 **No log line and no error holds a mail.** Each one names the transport and
one reason: a status number or the class of an error. A relay can put the
address or the text in its error, so its words stop here.

It blocks, so a caller runs it after the HTTP answer, in a background task.

Fence: ``tests/unit/test_operator_mail.py``.
"""
from __future__ import annotations

import contextlib
import logging
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.utils import formatdate, make_msgid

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

#: The limits of §8.2, for each step on the network.
CONNECT_TIMEOUT_S = 10.0
SEND_TIMEOUT_S = 30.0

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
    """The caller gave a mail that this module does not send."""


class MailSendFailed(Exception):
    """The transport did not take the mail. It holds no word of the mail."""

    def __init__(self, transport: str, reason: str) -> None:
        super().__init__(f"the {transport} transport did not take the mail ({reason})")
        self.transport = transport
        self.reason = reason


def _is_one_address(value: str) -> bool:
    return _ONE_ADDRESS.fullmatch(value) is not None


def _one_line(value: str) -> bool:
    """True for a text that a header can hold: some text, and no control character."""
    return bool(value.strip()) and value.isprintable()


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
        if self.transport not in {"resend", "smtp"}:
            raise MailNotConfigured("transport")
        if not _is_one_address(self.sender):
            raise MailNotConfigured("sender")
        if not _one_line(self.brand_name):
            raise MailNotConfigured("brand_name")
        if self.transport == "resend":
            # An HTTP header holds printable ASCII only. The error of httpx for
            # another key names a part of that key.
            if not self.resend_key.isascii() or not _one_line(self.resend_key):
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

    :class:`MailRefused` says that the recipient is not one address, or that
    the subject is not one line. :class:`MailSendFailed` says that the
    transport did not take the mail. This function has then written the one log
    line of the failure.
    """
    if not _is_one_address(to):
        raise MailRefused("the recipient is not one address")
    if not _one_line(subject):
        raise MailRefused("the subject is not one line")

    send = _send_resend if config.transport == "resend" else _send_smtp
    reason = send(config, to, subject, text)
    if reason is not None:
        _log.warning(
            "operator_mail.send_failed",
            extra={"mail_transport": config.transport, "mail_reason": reason},
        )
        raise MailSendFailed(config.transport, reason)
    _log.info("operator_mail.sent", extra={"mail_transport": config.transport})


def _send_resend(config: MailConfig, to: str, subject: str, text: str) -> str | None:
    """Send through Resend. Return ``None``, or the reason of the failure."""
    try:
        with httpx.Client(
            transport=_transport,
            timeout=httpx.Timeout(SEND_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            follow_redirects=False,
        ) as client:
            answer = client.post(
                RESEND_ENDPOINT,
                headers={"Authorization": f"Bearer {config.resend_key}"},
                json={"from": config.from_header, "to": to, "subject": subject, "text": text},
            )
    except httpx.HTTPError as exc:
        return type(exc).__name__
    return None if answer.is_success else f"status {answer.status_code}"


def _send_smtp(config: MailConfig, to: str, subject: str, text: str) -> str | None:
    """Send through the relay. Return ``None``, or the reason of the failure."""
    sender_domain = config.sender.rpartition("@")[2]
    message = EmailMessage(policy=SMTP_POLICY)
    message["From"] = config.from_header
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=sender_domain)
    message.set_content(text)
    try:
        client = _connect_smtp(config, sender_domain)
        try:
            client.send_message(message, from_addr=config.sender, to_addrs=[to])
            # The relay has the mail now. A fault of the goodbye is no failure.
            with contextlib.suppress(smtplib.SMTPException, OSError):
                client.quit()
        finally:
            client.close()
    except smtplib.SMTPResponseException as exc:
        return f"status {exc.smtp_code}"
    except (smtplib.SMTPException, OSError) as exc:
        return type(exc).__name__
    return None


def _connect_smtp(config: MailConfig, helo_name: str) -> smtplib.SMTP:
    """A connection that is ready for the mail, with TLS where it must be.

    ``starttls`` raises when the relay does not offer TLS or refuses it, so the
    mail then never leaves. The context checks the certificate and the name of
    the host. ``smtplib`` with no context checks neither.

    The greeting gives the domain of the sender. A relay can refuse the name of
    this machine, which is the default of ``smtplib``.
    """
    host, port = config.smtp_host, config.smtp_port
    if port == _IMPLICIT_TLS_PORT:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            host, port, local_hostname=helo_name, timeout=CONNECT_TIMEOUT_S,
            context=ssl.create_default_context(),
        )
    else:
        client = smtplib.SMTP(
            host, port, local_hostname=helo_name, timeout=CONNECT_TIMEOUT_S
        )
    try:
        if port != _IMPLICIT_TLS_PORT and host not in _LOCAL_HOSTS:
            client.starttls(context=ssl.create_default_context())
        if client.sock is not None:
            client.sock.settimeout(SEND_TIMEOUT_S)
    except BaseException:
        client.close()
        raise
    return client
