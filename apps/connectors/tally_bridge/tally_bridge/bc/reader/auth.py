"""The sign-in modes of the BC reader (§3.8.15.3).

- ``basic``: HTTP Basic. The BC user name, and the web service access key (or
  the BC password) as the password.
- ``windows``: Negotiate (Kerberos or NTLM) with a domain user and its
  password, through ``pyspnego``. One small ``httpx.Auth`` flow runs the
  handshake. The client of the reader keeps one connection for each call, so
  the handshake stays on one kept connection.

The reader never logs a header, and the repr of each auth hides the secret.
"""

from __future__ import annotations

import base64
from collections.abc import Generator
from typing import Protocol

import httpx

AUTH_MODES = ("basic", "windows")


class SignIn(Protocol):
    """The user name and the secret. ``bc.credentials.BcCredential`` is one."""

    @property
    def user(self) -> str: ...

    @property
    def secret(self) -> str: ...


class BasicSignIn(httpx.Auth):
    """HTTP Basic, built from the credential on each request."""

    def __init__(self, sign_in: SignIn) -> None:
        self._sign_in = sign_in

    def __repr__(self) -> str:
        return "BasicSignIn(<hidden>)"

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        raw = f"{self._sign_in.user}:{self._sign_in.secret}".encode()
        request.headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
        yield request


def _negotiate_token(response: httpx.Response) -> bytes | None:
    """The token of ``WWW-Authenticate: Negotiate <base64>``, or None."""
    for value in response.headers.get_list("www-authenticate"):
        for part in value.split(","):
            scheme, _, data = part.strip().partition(" ")
            if scheme.lower() in ("negotiate", "ntlm") and data.strip():
                try:
                    return base64.b64decode(data.strip(), validate=True)
                except ValueError:
                    return None
    return None


class NegotiateSignIn(httpx.Auth):
    """Negotiate over ``pyspnego``. ``protocol`` is ``negotiate`` on a
    customer's machine. A test can ask for ``ntlm``."""

    def __init__(self, sign_in: SignIn, host: str, protocol: str = "negotiate") -> None:
        self._sign_in = sign_in
        self._host = host
        self._protocol = protocol

    def __repr__(self) -> str:
        return f"NegotiateSignIn(host={self._host!r}, <hidden>)"

    def _context(self):
        import spnego

        return spnego.client(
            self._sign_in.user,
            self._sign_in.secret,
            hostname=self._host,
            service="HTTP",
            protocol=self._protocol,
        )

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        from spnego.exceptions import SpnegoError

        try:
            context = self._context()
            token = context.step()
        except SpnegoError:
            # No token: send the request with no header, and BC answers 401.
            yield request
            return
        # NTLM ties the handshake to the connection. Ask the server to keep it.
        request.headers["Connection"] = "keep-alive"
        prefix = "NTLM" if self._protocol == "ntlm" else "Negotiate"
        for _ in range(4):
            if token is None:
                break
            request.headers["Authorization"] = f"{prefix} {base64.b64encode(token).decode()}"
            response = yield request
            if response.status_code != 401:
                return
            challenge = _negotiate_token(response)
            if challenge is None or context.complete:
                return
            try:
                token = context.step(challenge)
            except SpnegoError:
                return
