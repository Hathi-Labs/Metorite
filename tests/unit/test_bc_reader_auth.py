"""BC-OP-2: the sign-in modes and TLS of the BC reader (§3.8.15.3).

- ``basic`` sends HTTP Basic with the BC user and the key.
- ``windows`` runs a live Negotiate (NTLM) handshake with the ``pyspnego``
  acceptor of the fake, on one kept connection. BC-Q10: the acceptor works on
  Linux, so the fake needs no recorded handshake.
- ``pin`` checks the leaf certificate after the handshake and before the
  request. A pin that does not match sends no ``Authorization`` header.
- ``verify`` refuses a certificate that the machine does not trust.
- No log line, no error text and no repr holds the key or the password.
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import logging
import ssl
import sys
import time
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from tally_bridge.bc.credentials import BcCredential  # noqa: E402
from tally_bridge.bc.reader import client as bc_client  # noqa: E402
from tally_bridge.bc.reader import tls  # noqa: E402
from tally_bridge.bc.reader.auth import BasicSignIn, NegotiateSignIn  # noqa: E402
from tally_bridge.bc.reader.errors import BcAuth, BcError, BcTls  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402

from tests.unit.bc_fake_server import (  # noqa: E402
    DOMAIN,
    INSTANCE,
    KEY,
    USER,
    WIN_PASSWORD,
    WIN_USER,
    FakeBc,
    self_signed_cert,
)

FIRST = "1b2c3d4e-0001-4a5b-8c6d-000000000001"
#: The fake runs the NTLM acceptor of pyspnego with NTLM_USER_FILE. On Windows,
#: pyspnego takes SSPI instead, which checks real Windows accounts.
LINUX_ACCEPTOR = pytest.mark.skipif(
    sys.platform == "win32",
    reason="the NTLM acceptor of the fake BC server runs on Linux only (BC-Q10)",
)
SECRETS = (
    KEY,
    WIN_PASSWORD,
    base64.b64encode(f"{USER}:{KEY}".encode()).decode(),
)


async def _no_wait(_s: float) -> None:
    return None


def _reader(url: str, cred: BcCredential, **kw) -> bc_client.BcClient:
    base = dict(bc_url=url, bc_instance=INSTANCE, bc_tls="plain", bc_auth="basic")
    base.update(kw)
    return bc_client.BcClient(Settings(**base).validate(), cred, sleep=_no_wait)  # type: ignore[arg-type]


def _started(**kw) -> FakeBc:
    bc = FakeBc(**kw)
    bc.start()
    return bc


# -- basic ---------------------------------------------------------------------


async def test_basic_sends_the_user_and_the_key():
    fake = _started()
    try:
        page = await _reader(fake.url, BcCredential(USER, KEY)).api_rows(FIRST, "customers")
        assert len(page.rows) == 5
        assert fake.seen[0].headers["authorization"].startswith("Basic ")
    finally:
        fake.stop()


async def test_basic_with_a_wrong_key_is_bc_auth_and_one_request():
    fake = _started()
    try:
        with pytest.raises(BcAuth) as exc:
            await _reader(fake.url, BcCredential(USER, "wrong")).api_rows(FIRST, "customers")
        assert exc.value.code == "bc_auth" and len(fake.seen) == 1
    finally:
        fake.stop()


# -- windows (Negotiate, NTLM) ---------------------------------------------------


@LINUX_ACCEPTOR
async def test_windows_runs_the_handshake_on_one_connection():
    fake = _started(auth="windows")
    try:
        reader = _reader(
            fake.url, BcCredential(f"{DOMAIN}\\{WIN_USER}", WIN_PASSWORD), bc_auth="windows"
        )
        page = await reader.api_rows(FIRST, "customers")
        assert len(page.rows) == 5
        assert fake.seen[0].headers["authorization"].startswith("Negotiate ")
        assert len(fake.handshake_ports) >= 2
        assert len(set(fake.handshake_ports)) == 1  # one kept connection
    finally:
        fake.stop()


@LINUX_ACCEPTOR
async def test_windows_pages_on_the_signed_in_connection():
    fake = _started(auth="windows")
    fake.extra_customers = 150
    try:
        reader = _reader(
            fake.url, BcCredential(f"{DOMAIN}\\{WIN_USER}", WIN_PASSWORD), bc_auth="windows"
        )
        page = await reader.api_rows(FIRST, "customers")
        assert len(page.rows) == 155 and page.more is False
    finally:
        fake.stop()


@LINUX_ACCEPTOR
async def test_windows_with_a_wrong_password_is_bc_auth():
    fake = _started(auth="windows")
    try:
        reader = _reader(
            fake.url, BcCredential(f"{DOMAIN}\\{WIN_USER}", "wrong"), bc_auth="windows"
        )
        with pytest.raises(BcAuth):
            await reader.api_rows(FIRST, "customers")
    finally:
        fake.stop()


# -- TLS -------------------------------------------------------------------------


@pytest.fixture
def tls_fake(tmp_path):
    cert, key, der = self_signed_cert(tmp_path)
    bc = FakeBc(certfile=cert, keyfile=key)
    bc.start()
    yield bc, der
    bc.stop()


async def test_pin_that_matches_reads(tls_fake):
    fake, der = tls_fake
    reader = _reader(
        fake.url, BcCredential(USER, KEY), bc_tls="pin", bc_cert_sha256=tls.fingerprint(der)
    )
    page = await reader.api_rows(FIRST, "customers")
    assert len(page.rows) == 5


async def test_pin_that_does_not_match_sends_no_authorization(tls_fake):
    fake, _der = tls_fake
    reader = _reader(fake.url, BcCredential(USER, KEY), bc_tls="pin", bc_cert_sha256="ab" * 32)
    with pytest.raises(BcTls) as exc:
        await reader.api_rows(FIRST, "customers")
    assert exc.value.code == "bc_tls"
    # The fake got no HTTP request at all, so no Authorization header.
    assert fake.seen == []


async def test_verify_refuses_a_certificate_that_the_machine_does_not_trust(tls_fake):
    fake, _der = tls_fake
    reader = _reader(fake.url, BcCredential(USER, KEY), bc_tls="verify")
    with pytest.raises(BcTls):
        await reader.api_rows(FIRST, "customers")
    assert fake.seen == []


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows store exists on Windows only")
async def test_verify_runs_the_windows_store_on_windows(tls_fake):
    """On Windows, truststore checks the chain with the Windows store. A
    self-signed certificate is not in it, so the reader refuses it."""
    import truststore

    fake, _der = tls_fake
    assert isinstance(tls.verify_context(), truststore.SSLContext)
    reader = _reader(fake.url, BcCredential(USER, KEY), bc_tls="verify")
    with pytest.raises(BcTls):
        await reader.api_rows(FIRST, "customers")
    assert fake.seen == []


def test_verify_uses_the_store_of_the_machine():
    import truststore

    ctx = tls.context_for("verify")
    assert isinstance(ctx, truststore.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED


def test_a_pin_is_64_hex_characters():
    assert tls.normal_pin("AB:" * 31 + "AB") == "ab" * 32
    with pytest.raises(ValueError):
        tls.normal_pin("abc")


async def test_plain_reads_over_http():
    fake = _started()
    try:
        reader = _reader(fake.url, BcCredential(USER, KEY), bc_tls="plain")
        assert len((await reader.api_rows(FIRST, "customers")).rows) == 5
    finally:
        fake.stop()


# -- no secret anywhere ------------------------------------------------------------


async def test_no_log_line_error_text_or_repr_holds_the_secret(tls_fake, caplog):
    caplog.set_level(logging.DEBUG)
    tls_server, _der = tls_fake
    errors: list[BcError] = []
    texts: list[str] = []
    basic = _started()
    # The Windows sign-in runs only where the fake can accept it (Linux).
    windows = _started(auth="windows") if sys.platform != "win32" else None
    try:
        good = BcCredential(USER, KEY)
        win = BcCredential(f"{DOMAIN}\\{WIN_USER}", WIN_PASSWORD)
        runs = [
            _reader(basic.url, good),
            _reader(basic.url, BcCredential(USER, KEY + "x")),
            _reader(tls_server.url, good, bc_tls="pin", bc_cert_sha256="cd" * 32),
            _reader(tls_server.url, good, bc_tls="verify"),
        ]
        if windows is not None:
            runs += [
                _reader(windows.url, win, bc_auth="windows"),
                _reader(windows.url, BcCredential(win.user, WIN_PASSWORD + "x"), bc_auth="windows"),
            ]
        basic.forced.append((503, {}))
        for reader in runs:
            texts.append(repr(reader))
            try:
                await reader.detect()
                await reader.api_rows(FIRST, "customers")
            except BcError as exc:
                errors.append(exc)
        texts += [
            repr(good),
            str(good),
            repr(win),
            repr(BasicSignIn(good)),
            repr(NegotiateSignIn(win, "bc01")),
        ]
    finally:
        basic.stop()
        if windows is not None:
            windows.stop()
    # The wrong key, the pin and verify fail. On Linux the wrong Windows password fails too.
    assert len(errors) >= (4 if windows is not None else 3)
    texts += [str(e) for e in errors] + [repr(e) for e in errors] + [caplog.text]
    for text in texts:
        for secret in SECRETS:
            assert secret not in text


# -- the Negotiate steps run off the event loop ------------------------------------


class _SlowContext:
    """A pyspnego context whose each step blocks, as SSPI or Kerberos can."""

    def __init__(self) -> None:
        self.complete = False
        self.steps = 0

    def step(self, token: bytes | None = None) -> bytes | None:
        time.sleep(0.3)
        self.steps += 1
        if token is not None:
            self.complete = True
        return b"token-%d" % self.steps


async def test_a_slow_negotiate_step_does_not_stall_the_event_loop(monkeypatch):
    ctx = _SlowContext()
    monkeypatch.setattr(NegotiateSignIn, "_context", lambda self: ctx)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["authorization"] == "Negotiate " + base64.b64encode(b"token-1").decode():
            challenge = base64.b64encode(b"challenge").decode()
            return httpx.Response(401, headers={"WWW-Authenticate": f"Negotiate {challenge}"})
        return httpx.Response(200, json={"value": [{"id": "x"}]})

    reader = bc_client.BcClient(
        Settings(
            bc_url="http://127.0.0.1:7048", bc_instance=INSTANCE, bc_tls="plain", bc_auth="windows"
        ).validate(),
        BcCredential(f"{DOMAIN}\\{WIN_USER}", WIN_PASSWORD),
        transport=httpx.MockTransport(handler),
        sleep=_no_wait,
    )
    stamps: list[float] = []
    done = asyncio.Event()

    async def ticker() -> None:
        while not done.is_set():
            stamps.append(time.monotonic())
            await asyncio.sleep(0.02)

    tick_task = asyncio.create_task(ticker())
    await asyncio.sleep(0)  # the ticker takes its first stamp
    try:
        page = await reader.api_rows(FIRST, "customers")
    finally:
        done.set()
        await tick_task
    stamps.append(time.monotonic())
    assert page.rows == [{"id": "x"}] and ctx.steps == 2
    # Each step blocks for 0.3 s. A step on the event loop leaves a gap of
    # 0.3 s or more between two ticks. In a thread, no gap reaches 0.1 s.
    gaps = [b - a for a, b in itertools.pairwise(stamps)]
    # A blocked step stalls the loop for 0.3 s. The Windows timer is coarse (about 15 ms), and a thread start can take 0.15 s.
    assert max(gaps) < 0.25, max(gaps)


async def test_a_sign_in_library_that_does_not_load_is_bc_auth(monkeypatch):
    def broken(self):
        raise OSError("the SSPI library does not load")

    monkeypatch.setattr(NegotiateSignIn, "_context", broken)
    reader = bc_client.BcClient(
        Settings(
            bc_url="http://127.0.0.1:7048", bc_instance=INSTANCE, bc_tls="plain", bc_auth="windows"
        ).validate(),
        BcCredential(f"{DOMAIN}\\{WIN_USER}", WIN_PASSWORD),
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"value": []})),
        sleep=_no_wait,
    )
    with pytest.raises(BcAuth) as exc:
        await reader.api_rows(FIRST, "customers")
    assert exc.value.__cause__ is None and WIN_PASSWORD not in str(exc.value)
