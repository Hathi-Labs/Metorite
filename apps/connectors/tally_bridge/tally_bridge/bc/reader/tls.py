"""The TLS choices of the BC reader (§3.8.15.3, "TLS").

- ``verify``: the certificate store of the machine, through ``truststore``.
  On Windows that is the Windows store, so the office's own CA passes.
- ``pin``: only the leaf certificate whose SHA-256 the admin confirmed. The
  check runs at the end of the TLS handshake, before the first byte of the
  request. So no ``Authorization`` header reaches a wrong server.
- ``plain``: HTTP with no TLS. ``Settings.validate`` allows it only to a
  loopback or private address.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import ssl

from tally_bridge.bc.reader.errors import BcDown, BcTimeout, BcTls
from tally_bridge.settings import normal_pin

TLS_CHOICES = ("verify", "pin", "plain")
__all__ = [
    "TLS_CHOICES",
    "PinMismatch",
    "context_for",
    "fingerprint",
    "normal_pin",
    "server_fingerprint",
]


class PinMismatch(ssl.SSLError):
    """The leaf certificate of the server is not the pinned one."""


def fingerprint(der: bytes) -> str:
    """The SHA-256 fingerprint of a DER certificate, as the setup page shows it."""
    return hashlib.sha256(der).hexdigest()


def _pinned_object_class(pin: str) -> type[ssl.SSLObject]:
    class PinnedSSLObject(ssl.SSLObject):
        def do_handshake(self) -> None:
            super().do_handshake()
            der = self.getpeercert(binary_form=True) or b""
            if not hmac.compare_digest(fingerprint(der), pin):
                raise PinMismatch("The certificate of the server is not the pinned one.")

    return PinnedSSLObject


def _pinned_socket_class(pin: str) -> type[ssl.SSLSocket]:
    class PinnedSSLSocket(ssl.SSLSocket):
        def do_handshake(self, block: bool = False) -> None:
            super().do_handshake(block)
            der = self.getpeercert(binary_form=True) or b""
            if not hmac.compare_digest(fingerprint(der), pin):
                raise PinMismatch("The certificate of the server is not the pinned one.")

    return PinnedSSLSocket


def pinned_context(pin: str) -> ssl.SSLContext:
    """A context that takes only the leaf certificate with this SHA-256."""
    pin = normal_pin(pin)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    # The pin replaces the chain check and the name check: the admin
    # confirmed this one certificate on the setup page.
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.sslobject_class = _pinned_object_class(pin)
    ctx.sslsocket_class = _pinned_socket_class(pin)
    return ctx


def verify_context() -> ssl.SSLContext:
    """The store of the machine, through truststore."""
    import truststore

    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx  # type: ignore[return-value]


def context_for(tls: str, pin: str = "") -> ssl.SSLContext | bool:
    """The ``verify`` value of httpx for a TLS choice. ``plain`` needs no TLS."""
    if tls == "verify":
        return verify_context()
    if tls == "pin":
        return pinned_context(pin)
    if tls == "plain":
        # An http:// URL opens no TLS. Settings.validate refuses https with
        # plain, and a wrong mix still checks the store and never skips it.
        return verify_context()
    raise ValueError(f"BC_TLS must be one of {', '.join(TLS_CHOICES)}.")


def is_tls_error(exc: BaseException) -> bool:
    """True when an httpx error comes from TLS: a refused certificate or pin."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, ssl.SSLError | ssl.CertificateError):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


async def server_fingerprint(host: str, port: int, timeout_s: float = 5.0) -> str:
    """The SHA-256 fingerprint of the leaf certificate of a TLS server (BC-OP-4b).

    The setup Test shows it when the machine does not trust the certificate,
    and the admin confirms it for ``pin`` (§3.8.15.3). This runs only the TLS
    handshake, with no check, and sends no byte of a request. So no
    credential leaves the machine. Raises ``BcDown``, ``BcTimeout`` or
    ``BcTls``."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ctx, server_hostname=host), timeout_s
        )
    except TimeoutError:
        raise BcTimeout(f"the TLS handshake with {host} took too long") from None
    except ssl.SSLError:
        raise BcTls(f"no TLS handshake with {host}") from None
    except OSError:
        raise BcDown(f"no connect to {host}", server=host) from None
    try:
        tls = writer.get_extra_info("ssl_object")
        der = tls.getpeercert(binary_form=True) if tls is not None else None
    finally:
        writer.close()
        with contextlib.suppress(OSError, ssl.SSLError, TimeoutError):
            await asyncio.wait_for(writer.wait_closed(), 2.0)
    if not der:
        raise BcTls(f"no certificate from {host}")
    return fingerprint(der)
