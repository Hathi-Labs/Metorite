"""MAIL: the one mail sender of the Console plane (OPC-PK-1a, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.2 and threat T29.

🔴 No case sends a mail. ``resend`` gets an ``httpx.MockTransport``. ``smtp``
gets a small SMTP server on 127.0.0.1, so the real ``smtplib`` runs. A case
with an outside host name reaches that same server and never the network.
A case with TLS makes its own certificate.
"""
from __future__ import annotations

import ast
import contextlib
import email
import json
import logging
import smtplib
import socket
import socketserver
import ssl
import sys
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.policy import default as default_policy
from pathlib import Path
from typing import ClassVar

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from customer_console import operator_mail as om

_MODULE = (
    Path(__file__).resolve().parents[2]
    / "apps/services/customer_console/customer_console/operator_mail.py"
)
_TO = "priya@staff.example.test"
_CODE = "493027"
#: Not a real key, and no shape of one.
_KEY = "k" * 12

_RESEND = om.MailConfig(
    transport="resend", sender="signin@console.example.test", brand_name="Example",
    resend_key=_KEY,
)
_SMTP = om.MailConfig(
    transport="smtp", sender="signin@console.example.test", brand_name="Example",
    smtp_host="relay.example.test", smtp_port=587,
)
_SUBJECT = "Your Example sign-in code"
_TEXT = f"Your code is {_CODE}.\n\nIf you did not ask for this, tell an admin.\n"


def _send(config: om.MailConfig, to: str = _TO, subject: str = _SUBJECT) -> None:
    om.send_text_mail(config, to=to, subject=subject, text=_TEXT)


NOT_ONE_ADDRESS = [
    "", " ", "priya", "@staff.example.test", "priya@",
    f"{_TO},other@example.test", f"{_TO} other@example.test", f"{_TO};other@example.test",
    f"Priya <{_TO}>", f"<{_TO}>", f" {_TO}", f"{_TO} ",
    "a@b@staff.example.test", "a..b@staff.example.test", "priya@staff..example.test",
    "priyä@staff.example.test", "priya@[127.0.0.1]", "a" * 65 + "@example.test",
]
LINE_BREAKS = [
    f"{_TO}\n", f"{_TO}\r\n", f"\n{_TO}", f"{_TO}\r\nBcc: other@example.test",
    "priya@staff.example.test\u2028", "pri\nya@staff.example.test", f"{_TO}\x00",
]


# ── The two fake transports ─────────────────────────────────────────────────


@pytest.fixture
def resend() -> Iterator[Callable[..., list[httpx.Request]]]:
    """Install a fake Resend. It returns the list of the requests it gets."""

    def install(
        answer: Callable[[httpx.Request], httpx.Response] = lambda _r: httpx.Response(200),
    ) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def handle(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return answer(request)

        om.set_transport(httpx.MockTransport(handle))
        return seen

    yield install
    om.set_transport(None)


class _Relay(socketserver.ThreadingTCPServer):
    """An SMTP server of one mail. It offers TLS only when a case asks."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Session)
        self.commands: list[str] = []
        self.data = b""
        self.offers_starttls = False
        #: With a context, STARTTLS works. ``implicit_tls`` starts with TLS.
        self.tls: ssl.SSLContext | None = None
        self.implicit_tls = False
        self.rcpt_reply = "250 ok"
        self.quit_reply = "221 bye"

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def verbs(self) -> list[str]:
        return [c.split(" ")[0].split(":")[0].upper() for c in self.commands]


class _Session(socketserver.StreamRequestHandler):
    server: _Relay

    def _say(self, line: str) -> None:
        self.wfile.write(line.encode() + b"\r\n")

    def _start_tls(self) -> bool:
        """Put this connection in TLS. False when the client stops the handshake."""
        assert self.server.tls is not None
        try:
            self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        except OSError:
            return False
        self.rfile = self.request.makefile("rb")
        self.wfile = self.request.makefile("wb", buffering=0)
        return True

    def handle(self) -> None:
        # A client that stops in the middle is a normal end of a case.
        with contextlib.suppress(OSError):
            self._talk()

    def _talk(self) -> None:
        if self.server.implicit_tls and not self._start_tls():
            return
        self._say("220 relay ready")
        while raw := self.rfile.readline():
            line = raw.decode().rstrip("\r\n")
            self.server.commands.append(line)
            verb = line[:4].upper()
            if verb == "EHLO":
                if self.server.offers_starttls:
                    self._say("250-relay")
                    self._say("250 STARTTLS")
                else:
                    self._say("250 relay")
            elif verb == "STAR":
                if self.server.tls is None:
                    self._say("454 TLS not available")
                    continue
                self._say("220 go")
                if not self._start_tls():
                    return
            elif verb == "RCPT":
                self._say(self.server.rcpt_reply)
            elif verb == "DATA":
                self._say("354 go")
                body = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    body += part
                self.server.data = body
                self._say("250 queued")
            elif verb == "QUIT":
                self._say(self.server.quit_reply)
                return
            else:
                self._say("250 ok")


@pytest.fixture
def relay() -> Iterator[_Relay]:
    server = _Relay()
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(5)


@pytest.fixture
def every_host_is_the_relay(relay: _Relay, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Each connection goes to the fake relay. Returns the hosts asked for."""
    asked: list[tuple[str, int]] = []
    real = socket.create_connection

    def connect(address: tuple[str, int], *args: object, **kwargs: object) -> socket.socket:
        asked.append(address)
        return real(("127.0.0.1", relay.port), *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(smtplib.socket, "create_connection", connect)
    return asked


def _local(relay: _Relay) -> om.MailConfig:
    return replace(_SMTP, smtp_host="127.0.0.1", smtp_port=relay.port)


# ── Resend ──────────────────────────────────────────────────────────────────


def test_resend_gets_one_request_of_the_right_shape(resend) -> None:
    seen = resend()
    _send(_RESEND)
    assert len(seen) == 1
    request = seen[0]
    assert (request.method, str(request.url)) == ("POST", "https://api.resend.com/emails")
    assert request.headers["authorization"] == f"Bearer {_KEY}"
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {
        "from": '"Example" <signin@console.example.test>',
        "to": _TO,
        "subject": _SUBJECT,
        "text": _TEXT,
    }
    assert request.extensions["timeout"] == {
        "connect": 10.0, "read": 30.0, "write": 30.0, "pool": 30.0,
    }


def test_a_brand_name_cannot_change_the_sender(resend) -> None:
    seen = resend()
    _send(replace(_RESEND, brand_name='A" <x@example.test>, "\\'))
    sender = json.loads(seen[0].content)["from"]
    message = email.message_from_string(f"From: {sender}\n\n", policy=default_policy)
    assert [a.addr_spec for a in message["From"].addresses] == ["signin@console.example.test"]


@pytest.mark.parametrize("status", [301, 401, 422, 429, 500])
def test_a_refusal_of_resend_is_a_failure(resend, status: int) -> None:
    seen = resend(lambda _r: httpx.Response(
        status, text=f"no {_CODE} for {_TO}", headers={"location": "https://other.example.test/"}
    ))
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_RESEND)
    assert len(seen) == 1, "it follows no redirect and does not try again"
    assert (caught.value.transport, caught.value.reason) == ("resend", f"status {status}")


# ── SMTP ────────────────────────────────────────────────────────────────────


def test_smtp_delivers_to_a_local_sink(relay: _Relay) -> None:
    _send(_local(relay))
    assert relay.commands[0] == "ehlo console.example.test"
    assert relay.verbs() == ["EHLO", "MAIL", "RCPT", "DATA", "QUIT"]
    assert relay.commands[2] == f"rcpt TO:<{_TO}>"
    message = email.message_from_bytes(relay.data, policy=default_policy)
    sender = message["From"].addresses[0]
    assert (sender.display_name, sender.addr_spec) == ("Example", "signin@console.example.test")
    assert message["To"] == _TO
    assert message["Subject"] == _SUBJECT
    assert message.get_content_type() == "text/plain"
    assert message.get_content().replace("\r\n", "\n") == _TEXT


def test_a_host_that_is_not_local_needs_tls(
    relay: _Relay, every_host_is_the_relay: list[tuple[str, int]]
) -> None:
    """The relay offers no TLS. The mail, its address and its text stay here."""
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_SMTP)
    assert caught.value.reason == "SMTPNotSupportedError"
    assert every_host_is_the_relay == [("relay.example.test", 587)]
    assert relay.verbs() == ["EHLO"] and relay.data == b""
    assert _CODE not in "".join(relay.commands) and _TO not in "".join(relay.commands)


def test_a_relay_that_refuses_starttls_gets_no_mail(
    relay: _Relay, every_host_is_the_relay: list[tuple[str, int]]
) -> None:
    relay.offers_starttls = True
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_SMTP)
    assert caught.value.reason == "status 454"
    assert relay.verbs() == ["EHLO", "STARTTLS"]


@pytest.mark.parametrize("host", ["localhost.example.test", "127.0.0.2", "10.0.0.5", "LOCALHOST"])
def test_only_this_machine_is_local(
    relay: _Relay, every_host_is_the_relay: list[tuple[str, int]], host: str
) -> None:
    with pytest.raises(om.MailSendFailed):
        _send(replace(_SMTP, smtp_host=host))
    assert "MAIL" not in relay.verbs()


class _FakeClient:
    """Records how the sender opens a connection. It opens no socket."""

    made: ClassVar[list[_FakeClient]] = []

    def __init__(self, host: str, port: int, **kwargs: object) -> None:
        self.args, self.kwargs, self.calls = (host, port), kwargs, []
        self.sock = self
        _FakeClient.made.append(self)

    def settimeout(self, seconds: float) -> None:
        self.calls.append(("settimeout", seconds))

    def starttls(self, *, context: ssl.SSLContext) -> None:
        self.calls.append(("starttls", context))

    def send_message(self, message, from_addr: str, to_addrs: list[str]) -> None:
        self.calls.append(("send", (from_addr, to_addrs)))

    def quit(self) -> None:
        self.calls.append(("quit", None))

    def close(self) -> None:
        self.calls.append(("close", None))


@pytest.mark.parametrize("port", [587, 465])
def test_tls_checks_the_certificate_and_the_host_name(monkeypatch: pytest.MonkeyPatch, port: int) -> None:
    """``smtplib`` with no context checks neither. Port 465 starts with TLS."""
    monkeypatch.setattr(_FakeClient, "made", [])
    unused = "SMTP" if port == 465 else "SMTP_SSL"
    monkeypatch.setattr(om.smtplib, "SMTP_SSL" if port == 465 else "SMTP", _FakeClient)
    monkeypatch.setattr(om.smtplib, unused, None)
    _send(replace(_SMTP, smtp_port=port))

    client = _FakeClient.made[0]
    steps = [name for name, _ in client.calls]
    if port == 465:
        context = client.kwargs["context"]
        assert steps == ["settimeout", "send", "quit", "close"]
    else:
        context = client.calls[0][1]
        assert steps == ["starttls", "settimeout", "send", "quit", "close"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
    assert client.args == ("relay.example.test", port)
    assert client.kwargs["timeout"] == 10.0 and ("settimeout", 30.0) in client.calls
    assert client.kwargs["local_hostname"] == "console.example.test"
    assert ("send", ("signin@console.example.test", [_TO])) in client.calls


def _certificate(folder: Path, name: str) -> tuple[Path, ssl.SSLContext]:
    """A certificate for *name* that nobody signed, and a server that uses it."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = folder / "cert.pem", folder / "key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_file, key_file)
    return cert_file, context


def _tls_relay(relay: _Relay, context: ssl.SSLContext, port: int) -> om.MailConfig:
    relay.tls, relay.offers_starttls, relay.implicit_tls = context, port != 465, port == 465
    return replace(_SMTP, smtp_port=port)


@pytest.mark.parametrize("port", [587, 465])
@pytest.mark.parametrize(
    ("name", "trusted"),
    [("relay.example.test", False), ("other.example.test", True)],
    ids=["nobody signed it", "it names another host"],
)
def test_a_certificate_that_is_not_valid_is_refused(
    relay: _Relay, every_host_is_the_relay, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    port: int, name: str, trusted: bool,
) -> None:
    cert_file, context = _certificate(tmp_path, name)
    if trusted:
        monkeypatch.setenv("SSL_CERT_FILE", str(cert_file))
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_tls_relay(relay, context, port))
    assert caught.value.reason == "SSLCertVerificationError"
    assert "MAIL" not in relay.verbs() and relay.data == b""


@pytest.mark.parametrize("port", [587, 465])
def test_a_valid_certificate_gets_the_mail(
    relay: _Relay, every_host_is_the_relay, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, port: int
) -> None:
    """The twin of the case above. Only the certificate makes the difference."""
    cert_file, context = _certificate(tmp_path, "relay.example.test")
    monkeypatch.setenv("SSL_CERT_FILE", str(cert_file))
    _send(_tls_relay(relay, context, port))
    assert _CODE.encode() in relay.data
    before = relay.verbs()[: relay.verbs().index("MAIL")]
    assert before == (["EHLO"] if port == 465 else ["EHLO", "STARTTLS", "EHLO"])


def test_a_relay_that_refuses_the_recipient_is_a_failure(relay: _Relay) -> None:
    relay.rcpt_reply = f"550 no {_TO}"
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_local(relay))
    assert caught.value.reason == "SMTPRecipientsRefused"
    assert relay.data == b""


def test_a_bad_goodbye_after_the_mail_is_no_failure(relay: _Relay) -> None:
    relay.quit_reply = "500 what"
    _send(_local(relay))
    assert _CODE.encode() in relay.data


# ── The recipient and the subject ───────────────────────────────────────────


@pytest.mark.parametrize("to", NOT_ONE_ADDRESS)
@pytest.mark.parametrize("config", [_RESEND, _SMTP], ids=["resend", "smtp"])
def test_a_recipient_that_is_not_one_address_is_refused(
    resend, every_host_is_the_relay, config: om.MailConfig, to: str
) -> None:
    seen = resend()
    with pytest.raises(om.MailRefused):
        _send(config, to=to)
    assert not seen and not every_host_is_the_relay


@pytest.mark.parametrize("to", LINE_BREAKS)
@pytest.mark.parametrize("config", [_RESEND, _SMTP], ids=["resend", "smtp"])
def test_a_recipient_with_a_line_break_is_refused(
    resend, every_host_is_the_relay, config: om.MailConfig, to: str
) -> None:
    seen = resend()
    with pytest.raises(om.MailRefused):
        _send(config, to=to)
    assert not seen and not every_host_is_the_relay


@pytest.mark.parametrize("to", ["o'neil+ops@mail.example.test", "a@b", "A.B-c_d@EXAMPLE.test"])
def test_one_address_of_any_domain_passes(resend, to: str) -> None:
    seen = resend()
    _send(_RESEND, to=to)
    assert json.loads(seen[0].content)["to"] == to, "it sends to the address it gets"


@pytest.mark.parametrize("subject", ["", "one\ntwo", "one\r\nBcc: other@example.test"])
def test_a_subject_with_a_line_break_is_refused(resend, subject: str) -> None:
    seen = resend()
    with pytest.raises(om.MailRefused):
        _send(_RESEND, subject=subject)
    assert not seen


# ── The config ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("good", "name", "value"),
    [
        (_RESEND, "transport", ""),
        (_RESEND, "transport", "sendmail-x"),
        (_RESEND, "sender", ""),
        (_RESEND, "sender", "Example <signin@console.example.test>"),
        (_RESEND, "sender", "a@example.test, b@example.test"),
        (_RESEND, "brand_name", ""),
        (_RESEND, "brand_name", "  "),
        (_RESEND, "brand_name", "Example\nBcc: other@example.test"),
        (_RESEND, "resend_key", ""),
        (_RESEND, "resend_key", "wrong\x01value"),
        (_RESEND, "resend_key", "wröng-value"),
        (_SMTP, "smtp_host", ""),
        (_SMTP, "smtp_host", "relay.example.test:587"),
        (_SMTP, "smtp_host", "smtp://relay.example.test"),
        (_SMTP, "smtp_host", "a" * 64 + ".example.test"),
        (_SMTP, "smtp_port", 0),
        (_SMTP, "smtp_port", 65536),
    ],
)
def test_a_missing_or_wrong_part_raises_and_names_it(
    good: om.MailConfig, name: str, value: str | int
) -> None:
    """The error names the part. It never holds the value."""
    with pytest.raises(om.MailNotConfigured) as caught:
        replace(good, **{name: value})
    assert caught.value.name == name and name in str(caught.value)
    if str(value).strip() not in ("", "0"):
        assert str(value) not in str(caught.value)


def test_an_empty_config_cannot_exist() -> None:
    with pytest.raises(om.MailNotConfigured) as caught:
        om.MailConfig()
    assert caught.value.name == "transport"


def test_the_config_does_not_print_the_key() -> None:
    assert _KEY not in repr(_RESEND)


# ── The log ─────────────────────────────────────────────────────────────────


def _everything(caplog: pytest.LogCaptureFixture) -> str:
    """Each message of each logger, with the fields that ``extra`` adds."""
    return "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)


def _own(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "platform.operator_mail"]


def _assert_clean(text: str) -> None:
    for secret in (_CODE, _TO, _KEY, "tell an admin", _SUBJECT):
        assert secret not in text


def _boom(_request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"no {_CODE} for {_TO} with {_KEY}")


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda _r: httpx.Response(200, text=_CODE), None),
        (lambda _r: httpx.Response(422, text=f"no {_CODE} for {_TO}"), "status 422"),
        (_boom, "ConnectError"),
    ],
    ids=["sent", "refused", "no answer"],
)
def test_no_log_line_of_resend_holds_the_mail(
    resend, caplog: pytest.LogCaptureFixture, answer, reason: str | None
) -> None:
    caplog.set_level(logging.DEBUG)
    resend(answer)
    if reason is None:
        _send(_RESEND)
        assert _own(caplog) == ["operator_mail.sent"]
    else:
        with pytest.raises(om.MailSendFailed) as caught:
            _send(_RESEND)
        assert caught.value.reason == reason
        assert caught.value.__context__ is None, "a traceback must not print the first error"
        _assert_clean(str(caught.value))
        assert _own(caplog) == ["operator_mail.send_failed"]
    _assert_clean(_everything(caplog))


def test_no_log_line_of_smtp_holds_the_mail(
    relay: _Relay, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    _send(_local(relay))
    relay.rcpt_reply = f"550 no {_TO}"
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_local(relay))
    assert caught.value.__context__ is None
    assert _own(caplog) == ["operator_mail.sent", "operator_mail.send_failed"]
    _assert_clean(_everything(caplog) + str(caught.value))
    out, err = capfd.readouterr()
    _assert_clean(out + err)


# ── The plane ───────────────────────────────────────────────────────────────


def test_the_sender_needs_only_the_standard_library_and_httpx() -> None:
    """No other module can bring ``acb_auth`` in, and no setting is read here.

    ``test_otp_rules_seam.py`` holds the rule on ``acb_auth`` for each file.
    """
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            names.add(node.module or "")
    roots = {name.split(".")[0] for name in names}
    assert roots - set(sys.stdlib_module_names) == {"httpx"}
    assert "os" not in roots, "OPC-PK-1b reads the settings, and not the sender"


def test_nothing_calls_the_sender_yet() -> None:
    """OPC-PK-1a ships no caller. OPC-PK-1b removes this case with its caller."""
    callers = [
        path.name for path in _MODULE.parent.rglob("*.py")
        if path != _MODULE and "operator_mail" in path.read_text(encoding="utf-8")
    ]
    assert callers == []
