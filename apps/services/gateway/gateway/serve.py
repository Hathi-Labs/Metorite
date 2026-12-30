"""Start the gateway on 127.0.0.1, and on one more private address (BH-9b).

    python -m gateway.serve --port 8080 --also 10.77.0.1

Spec: ``project-docs/specs/box_hardening.md`` BH-9.

``uvicorn`` takes one ``--host``. The sandbox box reaches the gateway through the
tunnel address of this box, so a plain ``--host 127.0.0.1`` cuts the sandbox door.
A forwarder in front of 127.0.0.1 is worse: the gateway would see each sandbox
request as a loopback peer, and it trusts ``X-Real-IP`` and ``X-Forwarded-For``
from loopback. So one process holds both sockets, and each request keeps its peer.

🔴 The second address can never stop the gateway, and it can never open the port:

* An address that no interface holds yet still binds (``IP_FREEBIND``). The door
  works as soon as the tunnel is up.
* An address that is wide, public or not an address is refused with an error line.
  Then the gateway serves 127.0.0.1 only. So the door fails, and production stays up.

🔴 A bind is no proof of a listener. The startup of the app takes 9 to 16 s between
the bind and ``listen()``. Another process can take the port in that time, and uvloop
reports no error then. So ``_Server`` reads each socket after the startup. With no
listener on 127.0.0.1 the process ends, and systemd starts it again.

⚠️ The address comes from ``ExecStart``, which root owns. Never read it from the
environment: the gateway can write ``.env``, so an injected agent could open the port.

Fence: ``tests/unit/test_gateway_bind.py``.
"""
from __future__ import annotations

import argparse
import ipaddress
import logging
import socket
import sys
from typing import Any

import uvicorn
from uvicorn.main import STARTUP_FAILURE

LOOPBACK = "127.0.0.1"

#: The private networks of RFC 1918, and loopback. ``is_private`` of Python is wider:
#: it also takes ``0.0.0.0/8`` and the documentation and benchmark networks.
ALLOWED = tuple(ipaddress.IPv4Network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"))

#: ``uvicorn`` configures this logger, so the lines land in the journal.
_log = logging.getLogger("uvicorn.error")


def why_refused(address: str) -> str | None:
    """Why the gateway must not listen on *address*, or None when it may.

    Only one exact IPv4 address of ``ALLOWED`` passes."""
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return "not one IPv4 address"
    if not any(ip in net for net in ALLOWED):
        return "not a private address"
    if str(ip) == LOOPBACK:
        return "the gateway listens there already"
    return None


def _bound(address: str, port: int) -> socket.socket:
    """A socket that is bound to *address* and does not listen yet.

    ``uvicorn`` starts to listen after the startup of the app. Before that a client
    gets a refusal, as today, and Caddy and the workbench try again."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if address != LOOPBACK and sys.platform == "linux":
            # Python names this option from 3.15 only. 15 is its number on Linux.
            sock.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_FREEBIND", 15), 1)
        sock.bind((address, port))
    except OSError:
        sock.close()
        raise
    return sock


def open_sockets(port: int, also: str | None) -> list[socket.socket]:
    """The loopback socket, and the one of *also* when it is allowed and binds.

    Raises ``OSError`` only when 127.0.0.1 does not bind."""
    socks = [_bound(LOOPBACK, port)]
    if also is None:
        return socks
    reason = why_refused(also)
    if reason is None:
        try:
            socks.append(_bound(also, socks[0].getsockname()[1]))
        except OSError as exc:
            reason = str(exc)
    if reason is not None:
        _no_second(also, reason)
    return socks


def _no_second(address: str, reason: str) -> None:
    _log.error("gateway.serve: no socket on %r (%s). Serving %s only.",
               address, reason, LOOPBACK)


class _Server(uvicorn.Server):
    """``uvicorn.Server`` that proves its listeners after the startup of the app."""

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        socks = sockets or []
        # uvloop closes the descriptor of a socket whose listen() fails, and the number
        # can then name another file. A copy keeps the same socket readable.
        copies = [s.dup() for s in socks]
        try:
            await super().startup(sockets=sockets)
            dead = [s for s, copy in zip(socks, copies, strict=True)
                    if not copy.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)]
            names = [c.getsockname() for s, c in zip(socks, copies, strict=True) if s in dead]
        finally:
            for copy in copies:
                copy.close()
        for sock in dead:
            sock.detach()  # so the shutdown never closes a descriptor of another file
        for address, port in names:
            if address != LOOPBACK:
                _no_second(address, "another process took the port")
                continue
            # The same end as plain uvicorn at a port that is taken.
            _log.error("gateway.serve: another process took %s:%s", address, port)
            await self.lifespan.shutdown()
            sys.exit(STARTUP_FAILURE)


def main(argv: list[str] | None = None, app: Any = "gateway.main:app") -> None:
    parser = argparse.ArgumentParser(prog="python -m gateway.serve")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--also", metavar="ADDRESS",
                        help="one more private IPv4 address of this box")
    parser.add_argument("--timeout-graceful-shutdown", type=int, default=5)
    args = parser.parse_args(argv)

    # The config comes first, because it sets up the log that open_sockets writes to.
    config = uvicorn.Config(
        app, host=LOOPBACK, port=args.port,
        timeout_graceful_shutdown=args.timeout_graceful_shutdown,
        # The uvicorn default, but fixed: FORWARDED_ALLOW_IPS=* in .env would let the
        # sandbox box forge its address.
        forwarded_allow_ips=LOOPBACK,
    )
    try:
        socks = open_sockets(args.port, args.also)
    except OSError as exc:
        _log.error("gateway.serve: no socket on %s:%s (%s)", LOOPBACK, args.port, exc)
        sys.exit(STARTUP_FAILURE)
    _log.info("gateway.serve: sockets on %s",
              ", ".join(":".join(map(str, s.getsockname())) for s in socks))
    server = _Server(config)
    server.run(sockets=socks)
    if not server.started:
        sys.exit(STARTUP_FAILURE)


if __name__ == "__main__":
    main()
