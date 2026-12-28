"""MAIL: the one mail sender of the Console plane (OPC-PK-1a, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.2 and threat T29.

🔴 No case sends a mail, and no case reaches a real host. ``no_real_host`` runs
for each case. It moves the address of Resend to this machine, and it refuses
each name that is not this machine. ``resend`` gets an ``httpx.MockTransport``
or a small HTTP server on 127.0.0.1. ``smtp`` gets a small SMTP server there,
so the real ``smtplib`` runs. A case with an outside host name reaches that same
server. A case with TLS makes its own certificate.
"""
from __future__ import annotations

import ast
import contextlib
import email
import json
import logging
import socket
import socketserver
import ssl
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.policy import default as default_policy
from pathlib import Path
from typing import Any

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
_CONSOLE = _MODULE.parent
_REAL_ENDPOINT = om.RESEND_ENDPOINT
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_SUBJECT = "Your Example sign-in code"
_TEXT = f"Your code is {_CODE}.\n\nIf you did not ask for this, tell an admin.\n"


Install = Callable[..., list[httpx.Request]]
Hosts = list[tuple[str, int]]


def _send(
    config: om.MailConfig, to: str = _TO, subject: str = _SUBJECT, text: str = _TEXT
) -> None:
    om.send_text_mail(config, to=to, subject=subject, text=text)


@pytest.fixture(autouse=True)
def no_real_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """No case can reach a host that is not this machine."""
    real = socket.getaddrinfo

    def resolve(host: Any, *args: Any, **kwargs: Any) -> Any:
        assert host in _LOOPBACK, f"a case asked for the real host {host!r}"
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    # Port 9 has no server, so a case that forgets its server fails at once.
    monkeypatch.setattr(om, "RESEND_ENDPOINT", "http://127.0.0.1:9/emails")
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)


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
def resend() -> Iterator[Install]:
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
        #: Each reply goes out one byte at a time, with this wait between them.
        self.drip_s = 0.0
        self.drip_from = ""
        #: The wait before the whole reply to ``drip_from``.
        self.quiet_s = 0.0
        self.ended = threading.Event()

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def verbs(self) -> list[str]:
        return [c.split(" ")[0].split(":")[0].upper() for c in self.commands]


class _Session(socketserver.StreamRequestHandler):
    server: _Relay

    def _say(self, line: str) -> None:
        raw = line.encode() + b"\r\n"
        verb = self.server.verbs()[-1] if self.server.commands else "CONNECT"
        if self.server.drip_from != verb:
            self.wfile.write(raw)
            return
        time.sleep(self.server.quiet_s)
        for byte in raw:
            self.wfile.write(bytes([byte]))
            time.sleep(self.server.drip_s)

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
        self.server.ended.set()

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
def every_host_is_the_relay(relay: _Relay, monkeypatch: pytest.MonkeyPatch) -> Hosts:
    """Each connection goes to the fake relay. Returns the hosts asked for."""
    asked: Hosts = []
    real = socket.create_connection

    def connect(address: tuple[str, int], *args: Any, **kwargs: Any) -> socket.socket:
        asked.append(address)
        return real(("127.0.0.1", relay.port), *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", connect)
    return asked


def _local(relay: _Relay) -> om.MailConfig:
    return replace(_SMTP, smtp_host="127.0.0.1", smtp_port=relay.port)


# ── Resend ──────────────────────────────────────────────────────────────────


def test_resend_gets_one_request_of_the_right_shape(resend: Install) -> None:
    seen = resend()
    _send(_RESEND)
    assert len(seen) == 1
    request = seen[0]
    assert (request.method, str(request.url)) == ("POST", om.RESEND_ENDPOINT)
    assert _REAL_ENDPOINT == "https://api.resend.com/emails"
    assert request.headers["authorization"] == f"Bearer {_KEY}"
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {
        "from": '"Example" <signin@console.example.test>',
        "to": _TO,
        "subject": _SUBJECT,
        "text": _TEXT,
    }
    assert request.extensions["timeout"] == {
        "connect": 10.0, "read": None, "write": None, "pool": None,
    }, "only the limit of the whole send binds the rest"
    assert om.SEND_TOTAL_S == 30.0


def test_a_brand_name_cannot_change_the_sender(resend: Install) -> None:
    seen = resend()
    _send(replace(_RESEND, brand_name='A" <x@example.test>, "\\'))
    sender = json.loads(seen[0].content)["from"]
    message = email.message_from_string(f"From: {sender}\n\n", policy=default_policy)
    assert [a.addr_spec for a in message["From"].addresses] == ["signin@console.example.test"]


@pytest.mark.parametrize("status", [301, 401, 422, 429, 500])
def test_a_refusal_of_resend_is_a_failure(resend: Install, status: int) -> None:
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
    assert relay.commands[0].lower() == "ehlo console.example.test"
    assert relay.verbs() == ["EHLO", "MAIL", "RCPT", "DATA", "QUIT"]
    assert relay.commands[2].lower() == f"rcpt to:<{_TO}>"
    message = email.message_from_bytes(relay.data, policy=default_policy)
    sender = message["From"].addresses[0]
    assert (sender.display_name, sender.addr_spec) == ("Example", "signin@console.example.test")
    assert message["To"] == _TO
    assert message["Subject"] == _SUBJECT
    assert message.get_content_type() == "text/plain"
    assert message.get_content().replace("\r\n", "\n") == _TEXT


def test_a_host_that_is_not_local_needs_tls(
    relay: _Relay, every_host_is_the_relay: Hosts
) -> None:
    """The relay offers no TLS. The mail, its address and its text stay here."""
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_SMTP)
    assert caught.value.reason == "SMTPNotSupportedError"
    assert every_host_is_the_relay == [("relay.example.test", 587)]
    assert relay.verbs() == ["EHLO"] and relay.data == b""
    assert _CODE not in "".join(relay.commands) and _TO not in "".join(relay.commands).lower()


def test_a_relay_that_refuses_starttls_gets_no_mail(
    relay: _Relay, every_host_is_the_relay: Hosts
) -> None:
    relay.offers_starttls = True
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_SMTP)
    assert caught.value.reason == "status 454"
    assert relay.verbs() == ["EHLO", "STARTTLS"]


@pytest.mark.parametrize("host", ["localhost.example.test", "127.0.0.2", "10.0.0.5", "LOCALHOST"])
def test_only_this_machine_is_local(
    relay: _Relay, every_host_is_the_relay: Hosts, host: str
) -> None:
    with pytest.raises(om.MailSendFailed):
        _send(replace(_SMTP, smtp_host=host))
    assert "MAIL" not in relay.verbs()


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
    relay: _Relay, every_host_is_the_relay: Hosts, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    port: int, name: str, trusted: bool,
) -> None:
    cert_file, context = _certificate(tmp_path, name)
    if trusted:
        monkeypatch.setenv("SSL_CERT_FILE", str(cert_file))
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_tls_relay(relay, context, port))
    assert caught.value.reason == "SSLCertVerificationError"
    assert "MAIL" not in relay.verbs() and relay.data == b""


@pytest.mark.parametrize("port", [25, 587, 2525])
def test_each_other_port_needs_starttls(
    relay: _Relay, every_host_is_the_relay: Hosts, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, port: int,
) -> None:
    """A valid certificate gets the mail, and only after STARTTLS."""
    cert_file, context = _certificate(tmp_path, "relay.example.test")
    monkeypatch.setenv("SSL_CERT_FILE", str(cert_file))
    _send(_tls_relay(relay, context, port))
    assert every_host_is_the_relay == [("relay.example.test", port)]
    assert relay.verbs() == ["EHLO", "STARTTLS", "EHLO", "MAIL", "RCPT", "DATA", "QUIT"]
    assert _CODE.encode() in relay.data


def test_port_465_uses_tls_from_the_start(
    relay: _Relay, every_host_is_the_relay: Hosts, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The relay speaks no word before TLS, so the greeting is in TLS too."""
    cert_file, context = _certificate(tmp_path, "relay.example.test")
    monkeypatch.setenv("SSL_CERT_FILE", str(cert_file))
    _send(_tls_relay(relay, context, 465))
    assert every_host_is_the_relay == [("relay.example.test", 465)]
    assert relay.verbs() == ["EHLO", "MAIL", "RCPT", "DATA", "QUIT"]
    assert _CODE.encode() in relay.data


def test_a_relay_that_refuses_the_recipient_is_a_failure(relay: _Relay) -> None:
    relay.rcpt_reply = f"550 no {_TO}"
    with pytest.raises(om.MailSendFailed) as caught:
        _send(_local(relay))
    assert caught.value.reason == "refused recipient, status 550"
    assert relay.data == b""


def test_a_text_that_is_not_ascii_leaves_in_7_bits(relay: _Relay) -> None:
    """The relay offers no ``8BITMIME``, so no byte is above 127."""
    config = replace(_local(relay), brand_name="Exämple")
    text = f"Votre code est {_CODE}. Il expire bientôt.\n"
    _send(config, subject="Votre code à usage unique", text=text)
    assert relay.data.isascii()
    message = email.message_from_bytes(relay.data, policy=default_policy)
    assert message["Content-Transfer-Encoding"] == "quoted-printable"
    assert message["From"].addresses[0].display_name == "Exämple"
    assert message["Subject"] == "Votre code à usage unique"
    assert message.get_content().replace("\r\n", "\n") == text


def test_a_bad_goodbye_after_the_mail_is_no_failure(relay: _Relay) -> None:
    relay.quit_reply = "500 what"
    _send(_local(relay))
    assert _CODE.encode() in relay.data


# ── The limit of the whole send ─────────────────────────────────────────────


class _SlowHttp(socketserver.ThreadingTCPServer):
    """Reads one request, then answers one byte at a time and never ends."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, first: bytes) -> None:
        super().__init__(("127.0.0.1", 0), _SlowAnswer)
        self.first = first
        self.ended = threading.Event()


class _SlowAnswer(socketserver.BaseRequestHandler):
    server: _SlowHttp

    def handle(self) -> None:
        with contextlib.suppress(OSError):
            self.request.recv(65536)
            self.request.sendall(self.server.first)
            for _ in range(200):
                self.request.sendall(b"x")
                time.sleep(0.05)
        self.server.ended.set()


@contextlib.contextmanager
def _serving(server: socketserver.TCPServer) -> Iterator[int]:
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
    thread.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def _times_out(config: om.MailConfig, caplog: pytest.LogCaptureFixture) -> None:
    """The send ends at the limit of 0.4 seconds, with the one named reason."""
    begin = time.monotonic()
    with pytest.raises(om.MailSendFailed) as caught:
        _send(config)
    assert 0.35 < time.monotonic() - begin < 1.5
    assert caught.value.reason == "timeout"
    assert _own(caplog) == [
        f"operator_mail.send_failed transport={config.transport} reason=timeout"
    ]


@pytest.fixture
def short_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(om, "SEND_TOTAL_S", 0.4)


@pytest.mark.parametrize(
    ("scheme", "first"), [("http", b"HTTP/1.1 200 OK\r\nX-Slow: "), ("https", b"")],
    ids=["slow headers", "slow TLS handshake"],
)
def test_a_slow_resend_answer_does_not_hold_the_send_past_the_limit(
    short_limit: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    scheme: str, first: bytes,
) -> None:
    """The https case never ends the handshake: ``xxx`` is no TLS record."""
    server = _SlowHttp(first)
    with _serving(server) as port:
        monkeypatch.setattr(om, "RESEND_ENDPOINT", f"{scheme}://127.0.0.1:{port}/emails")
        if scheme == "https":
            monkeypatch.setattr(_SlowAnswer, "handle", _silent)
        _times_out(_RESEND, caplog)
        assert server.ended.wait(1), "the connection must end with the limit"


def _silent(self: _SlowAnswer) -> None:
    """Take the first bytes of the client and answer nothing, until it leaves."""
    with contextlib.suppress(OSError):
        while self.request.recv(65536):
            pass
    self.server.ended.set()


def test_a_slow_body_after_a_good_status_is_no_failure(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Resend has the mail at the status, so the sender does not read the body."""
    server = _SlowHttp(b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n")
    with _serving(server) as port:
        monkeypatch.setattr(om, "RESEND_ENDPOINT", f"http://127.0.0.1:{port}/emails")
        begin = time.monotonic()
        _send(_RESEND)
        assert time.monotonic() - begin < 1.5
        assert server.ended.wait(1)


@pytest.mark.parametrize("verb", ["CONNECT", "EHLO", "RCPT", "DATA"])
def test_a_slow_relay_does_not_hold_the_send_past_the_limit(
    relay: _Relay, short_limit: None, caplog: pytest.LogCaptureFixture, verb: str
) -> None:
    relay.drip_from, relay.drip_s = verb, 0.1
    _times_out(_local(relay), caplog)


@pytest.mark.parametrize("verb", ["CONNECT", "RCPT", "DATA"])
def test_a_quiet_relay_can_use_the_whole_limit(
    relay: _Relay, monkeypatch: pytest.MonkeyPatch, verb: str
) -> None:
    """The limit of the connect does not bind a read after the connect."""
    monkeypatch.setattr(om, "CONNECT_TIMEOUT_S", 0.2)
    monkeypatch.setattr(om, "SEND_TOTAL_S", 5.0)
    relay.drip_from, relay.quiet_s = verb, 0.5
    _send(_local(relay))
    assert _CODE.encode() in relay.data


def test_an_interrupt_of_the_caller_ends_the_connection(
    relay: _Relay, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The relay is in the middle of its answer, so only a shutdown ends it."""
    relay.drip_from, relay.drip_s = "RCPT", 0.3
    real = threading.Thread.join

    def join(self: threading.Thread, timeout: float | None = None) -> None:
        if self.name != "operator-mail":
            real(self, timeout)
            return
        end = time.monotonic() + 3
        while "RCPT" not in relay.verbs() and time.monotonic() < end:
            time.sleep(0.01)
        raise KeyboardInterrupt

    monkeypatch.setattr(threading.Thread, "join", join)
    with pytest.raises(KeyboardInterrupt):
        _send(_local(relay))
    assert relay.ended.wait(1.2), "the connection must end with the caller"
    assert "DATA" not in relay.verbs() and relay.data == b""


def test_the_thread_of_a_send_does_not_hold_the_program(resend: Install) -> None:
    """A thread that is not a daemon stops the exit of the Console."""
    threads: list[tuple[str, bool]] = []

    def answer(_request: httpx.Request) -> httpx.Response:
        thread = threading.current_thread()
        threads.append((thread.name, thread.daemon))
        return httpx.Response(200)

    resend(answer)
    _send(_RESEND)
    assert threads == [("operator-mail", True)]


def test_a_slow_goodbye_after_the_mail_is_no_failure(relay: _Relay, short_limit: None) -> None:
    relay.drip_from, relay.drip_s = "QUIT", 0.2
    _send(_local(relay))
    assert _CODE.encode() in relay.data


@pytest.mark.parametrize("port", [465, 587])
def test_a_slow_tls_handshake_of_a_relay_meets_the_total_limit(
    every_host_is_the_relay: Hosts, relay: _Relay, short_limit: None,
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, port: int,
) -> None:
    ended = threading.Event()

    def stall(self: _Session) -> bool:
        with contextlib.suppress(OSError):
            while self.request.recv(65536):
                pass
        ended.set()
        return False

    _, context = _certificate(tmp_path, "relay.example.test")
    monkeypatch.setattr(_Session, "_start_tls", stall)
    _times_out(_tls_relay(relay, context, port), caplog)
    assert ended.wait(1), "the connection must end with the limit"


@pytest.mark.parametrize("transport", ["resend", "smtp"])
def test_a_host_with_many_addresses_meets_the_total_limit(
    short_limit: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    transport: str,
) -> None:
    """Each connect waits for its own limit. 6 of them take 1.8 seconds."""
    calls: list[float] = []

    def connect(_address: Any, timeout: float, *_args: Any, **_kwargs: Any) -> socket.socket:
        for _ in range(6):
            calls.append(timeout)
            time.sleep(0.3)
        raise TimeoutError

    monkeypatch.setattr(socket, "create_connection", connect)
    _times_out(_RESEND if transport == "resend" else _SMTP, caplog)
    assert set(calls) == {10.0}, "one connect has 10 seconds"


@pytest.mark.parametrize("transport", ["resend", "smtp"])
def test_no_mail_leaves_after_the_limit(
    relay: _Relay, short_limit: None, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, transport: str,
) -> None:
    """The connect ends after the limit. The thread then says no word."""
    real, made = socket.create_connection, threading.Event()

    def connect(_address: Any, *args: Any, **kwargs: Any) -> socket.socket:
        time.sleep(0.6)
        connection = real(("127.0.0.1", relay.port), *args, **kwargs)
        made.set()
        return connection

    monkeypatch.setattr(socket, "create_connection", connect)
    _times_out(_RESEND if transport == "resend" else _SMTP, caplog)
    assert made.wait(2)
    time.sleep(0.2)
    assert relay.commands == [] and relay.data == b""


# ── The recipient and the subject ───────────────────────────────────────────


@pytest.mark.parametrize("to", NOT_ONE_ADDRESS)
@pytest.mark.parametrize("config", [_RESEND, _SMTP], ids=["resend", "smtp"])
def test_a_recipient_that_is_not_one_address_is_refused(
    resend: Install, every_host_is_the_relay: Hosts, config: om.MailConfig, to: str
) -> None:
    seen = resend()
    with pytest.raises(om.MailRefused):
        _send(config, to=to)
    assert not seen and not every_host_is_the_relay


@pytest.mark.parametrize("to", LINE_BREAKS)
@pytest.mark.parametrize("config", [_RESEND, _SMTP], ids=["resend", "smtp"])
def test_a_recipient_with_a_line_break_is_refused(
    resend: Install, every_host_is_the_relay: Hosts, config: om.MailConfig, to: str
) -> None:
    seen = resend()
    with pytest.raises(om.MailRefused):
        _send(config, to=to)
    assert not seen and not every_host_is_the_relay


@pytest.mark.parametrize("to", ["o'neil+ops@mail.example.test", "a@b", "A.B-c_d@EXAMPLE.test"])
def test_one_address_of_any_domain_passes(resend: Install, to: str) -> None:
    seen = resend()
    _send(_RESEND, to=to)
    assert json.loads(seen[0].content)["to"] == to, "it sends to the address it gets"


@pytest.mark.parametrize(
    "subject",
    ["", "one\ntwo", "one\r\nBcc: other@example.test", "=?utf-8?q?one?=", "one \ud83d", None],
)
def test_a_subject_that_is_not_one_line_is_refused(resend: Install, subject: Any) -> None:
    seen = resend()
    with pytest.raises(om.MailRefused) as caught:
        _send(_RESEND, subject=subject)
    assert not seen and caught.value.part == "subject"


@pytest.mark.parametrize("config", [_RESEND, _SMTP], ids=["resend", "smtp"])
@pytest.mark.parametrize(
    ("part", "value"),
    [
        ("to", "=?utf-8?q?priya?=@staff.example.test"),
        ("to", None),
        ("to", b"priya@staff.example.test"),
        ("subject", f"=?utf-8?q?{_CODE}?="),
        ("subject", f"{_CODE} \udc80"),
        ("text", f"{_CODE} for {_TO} \ud83d"),
        ("text", None),
    ],
)
def test_a_refused_mail_has_a_named_error_and_one_log_line(
    resend: Install, every_host_is_the_relay: Hosts, caplog: pytest.LogCaptureFixture,
    config: om.MailConfig, part: str, value: Any,
) -> None:
    caplog.set_level(logging.DEBUG)
    seen = resend()
    with pytest.raises(om.MailRefused) as caught:
        _send(config, **{part: value})
    name = "recipient" if part == "to" else part
    assert caught.value.part == name and caught.value.__context__ is None
    _assert_clean(f"{caught.value} {caught.value!r} {_everything(caplog)}")
    assert _own(caplog) == [
        f"operator_mail.send_failed transport={config.transport} reason=refused {name}"
    ]
    assert not seen and not every_host_is_the_relay


@pytest.mark.parametrize("error", [ValueError, UnicodeEncodeError, RuntimeError, KeyError])
@pytest.mark.parametrize("config", [_RESEND, _SMTP], ids=["resend", "smtp"])
def test_an_error_of_a_library_becomes_the_named_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    config: om.MailConfig, error: type[Exception],
) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> Any:
        if error is UnicodeEncodeError:
            raise UnicodeEncodeError("ascii", f"{_TO} {_TEXT}", 0, 1, "no")
        raise error(f"{_TO} {_TEXT}")

    monkeypatch.setattr(om, "EmailMessage", fail)
    monkeypatch.setattr(httpx, "Client", fail)
    with pytest.raises(om.MailSendFailed) as caught:
        _send(config)
    assert caught.value.reason == error.__name__
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    _assert_clean(f"{caught.value} {caught.value!r} {_everything(caplog)}")
    assert len(_own(caplog)) == 1


@pytest.mark.parametrize("config", [None, {}, "resend"])
def test_a_config_of_another_type_is_refused(config: Any) -> None:
    with pytest.raises(om.MailNotConfigured) as caught:
        _send(config)
    assert caught.value.name == "config"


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
        (_RESEND, "resend_key", f"{_KEY} "),
        (_RESEND, "resend_key", f" {_KEY}"),
        (_RESEND, "resend_key", f"{_KEY}\n"),
        (_RESEND, "resend_key", f"{_KEY}\t"),
        (_RESEND, "resend_key", f"{_KEY}\x7f"),
        (_RESEND, "sender", "=?utf-8?q?a?=@console.example.test"),
        (_RESEND, "brand_name", "=?utf-8?q?Example?="),
        (_RESEND, "brand_name", "Example \ud83d"),
        (_RESEND, "transport", None),
        (_RESEND, "transport", ["resend"]),
        (_RESEND, "sender", None),
        (_RESEND, "brand_name", None),
        (_RESEND, "resend_key", None),
        (_SMTP, "smtp_host", None),
        (_SMTP, "smtp_port", None),
        (_SMTP, "smtp_port", "587"),
        (_SMTP, "smtp_port", 587.0),
        (_SMTP, "smtp_port", True),
        (_SMTP, "smtp_host", ""),
        (_SMTP, "smtp_host", "relay.example.test:587"),
        (_SMTP, "smtp_host", "smtp://relay.example.test"),
        (_SMTP, "smtp_host", "a" * 64 + ".example.test"),
        (_SMTP, "smtp_port", 0),
        (_SMTP, "smtp_port", 65536),
    ],
)
def test_a_missing_or_wrong_part_raises_and_names_it(
    good: om.MailConfig, name: str, value: Any
) -> None:
    """The error names the part. It never holds the value."""
    with pytest.raises(om.MailNotConfigured) as caught:
        replace(good, **{name: value})
    assert caught.value.__context__ is None
    assert caught.value.name == name and name in str(caught.value)
    if isinstance(value, str) and value.strip():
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
    resend: Install, caplog: pytest.LogCaptureFixture, answer: Callable[[httpx.Request], httpx.Response],
    reason: str | None,
) -> None:
    caplog.set_level(logging.DEBUG)
    resend(answer)
    if reason is None:
        _send(_RESEND)
        assert _own(caplog) == ["operator_mail.sent transport=resend"]
    else:
        with pytest.raises(om.MailSendFailed) as caught:
            _send(_RESEND)
        assert caught.value.reason == reason
        assert caught.value.__context__ is None, "a traceback must not print the first error"
        _assert_clean(str(caught.value))
        assert _own(caplog) == [f"operator_mail.send_failed transport=resend reason={reason}"]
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
    assert _own(caplog) == [
        "operator_mail.sent transport=smtp",
        "operator_mail.send_failed transport=smtp reason=refused recipient, status 550",
    ]
    _assert_clean(_everything(caplog) + str(caught.value))
    out, err = capfd.readouterr()
    _assert_clean(out + err)


class _Http(socketserver.ThreadingTCPServer):
    """An HTTP server that answers each request with one status."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, status: str) -> None:
        super().__init__(("127.0.0.1", 0), _HttpAnswer)
        self.status = status
        self.requests: list[bytes] = []


class _HttpAnswer(socketserver.StreamRequestHandler):
    server: _Http

    def handle(self) -> None:
        head = b""
        while (line := self.rfile.readline()) not in (b"\r\n", b""):
            head += line
        size = next(
            int(line.split(b":")[1]) for line in head.splitlines()
            if line.lower().startswith(b"content-length")
        )
        self.server.requests.append(head + b"\r\n" + self.rfile.read(size))
        body = f"no {_CODE} for {_TO}".encode()
        self.wfile.write(
            f"HTTP/1.1 {self.server.status}\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body
        )


@pytest.mark.parametrize("status", ["200 OK", "422 Unprocessable"])
def test_no_log_line_of_the_real_http_stack_holds_the_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    """``httpcore`` writes each step at DEBUG. A mock transport skips it."""
    caplog.set_level(logging.DEBUG)
    server = _Http(status)
    with _serving(server) as port:
        monkeypatch.setattr(om, "RESEND_ENDPOINT", f"http://127.0.0.1:{port}/emails")
        with contextlib.suppress(om.MailSendFailed):
            _send(_RESEND)
    assert len(server.requests) == 1 and f"Bearer {_KEY}".encode() in server.requests[0]
    assert any(r.name.startswith("httpcore") for r in caplog.records)
    _assert_clean(_everything(caplog))


@pytest.mark.parametrize("bad", [" ", "\n", "\r\n", "\t", "\x00", "\x7f", "é"])
@pytest.mark.parametrize("where", ["start", "middle", "end"])
def test_a_key_that_a_header_cannot_hold_reaches_no_log_line(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, bad: str, where: str
) -> None:
    """``h11`` refuses such a header, and ``httpcore`` then logs the header."""
    caplog.set_level(logging.DEBUG)
    key = {"start": bad + _KEY, "middle": _KEY + bad + _KEY, "end": _KEY + bad}[where]
    server = _Http("200 OK")
    with _serving(server) as port:
        monkeypatch.setattr(om, "RESEND_ENDPOINT", f"http://127.0.0.1:{port}/emails")
        caught: Exception | None = None
        try:
            _send(replace(_RESEND, resend_key=key))
        except (om.MailNotConfigured, om.MailSendFailed) as exc:
            caught = exc
    _assert_clean(f"{_everything(caplog)} {caught!r}")
    assert isinstance(caught, om.MailNotConfigured) and caught.name == "resend_key"
    assert not server.requests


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


#: The files of the Console that may import the sender. This one builds the
#: ``MailConfig`` from the settings, and it sends for ``operator_code``.
_PERMITTED_IMPORTERS: set[str] = {"operator_passkey_config.py"}


def _imports_the_sender(source: str) -> bool:
    """True when *source* imports ``operator_mail``, also with a call.

    A comment does not count, and a text outside such a call does not.
    """
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func).split(".")[-1]
            if called not in {"import_module", "__import__"}:
                continue
            values = [*node.args, *(keyword.value for keyword in node.keywords)]
            names = [
                part.value for value in values for part in ast.walk(value)
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
            ]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or "", *(alias.name for alias in node.names)]
        else:
            continue
        if any("operator_mail" in name.split(".") for name in names):
            return True
    return False


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("from customer_console import operator_mail", True),
        ("from customer_console import operator_mail as om", True),
        ("import customer_console.operator_mail", True),
        ("from customer_console.operator_mail import send_text_mail", True),
        ("from . import operator_mail", True),
        ("def f():\n    from .operator_mail import MailConfig", True),
        ('import importlib\nimportlib.import_module("customer_console.operator_mail")', True),
        ('import_module(".operator_mail", "customer_console")', True),
        ('__import__("customer_console.operator_mail")', True),
        ('import_module("customer_console", ["operator_mail"])', True),
        ('import_module("customer_console.operators")', False),
        ('print("operator_mail")', False),
        ("# operator_mail sends the code\nname = 'operator_mail'", False),
        ("from customer_console import operators", False),
    ],
)
def test_the_import_scan_sees_each_form(source: str, found: bool) -> None:
    assert _imports_the_sender(source) is found


def test_only_permitted_files_import_the_sender() -> None:
    files = [p for p in _CONSOLE.rglob("*.py") if "__pycache__" not in p.parts]
    assert _MODULE in files and len(files) > 40
    importers = {
        path.relative_to(_CONSOLE).as_posix() for path in files
        if _imports_the_sender(path.read_text(encoding="utf-8"))
    }
    assert importers == _PERMITTED_IMPORTERS
