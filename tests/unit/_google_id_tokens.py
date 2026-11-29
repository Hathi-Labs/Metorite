"""Test helpers: a fake Google key server and Google-shaped ID tokens.

AROH-5 (task 4242). No OAuth client exists yet, so no test can use a live
Google sign-in. These helpers make a test RSA key, publish it in the JWKS shape
of ``https://www.googleapis.com/oauth2/v3/certs`` (``kty``, ``kid``, ``n``,
``e``, ``alg``, ``use``), and sign tokens with the claims that Google's OpenID
Connect page lists for an ID token.
"""
from __future__ import annotations

import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

CLIENT_ID = "123-operator.apps.googleusercontent.com"
OTHER_CLIENT_ID = "456-member.apps.googleusercontent.com"
HD = "dewin.in"
KID = "test-kid-1"


def new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk_of(key: rsa.RSAPrivateKey, kid: str = KID) -> dict[str, Any]:
    """The public half of *key*, as one entry of Google's JWKS."""
    entry = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    entry.update({"kid": kid, "alg": "RS256", "use": "sig"})
    return entry


def claims(email: str = f"ops@{HD}", **overrides: Any) -> dict[str, Any]:
    """The claims of a fresh Google ID token for the operator client."""
    now = int(time.time())
    body: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "azp": CLIENT_ID,
        "aud": CLIENT_ID,
        "sub": "110169484474386276334",
        "hd": HD,
        "email": email,
        "email_verified": True,
        "iat": now,
        "exp": now + 3600,
    }
    for name, value in overrides.items():
        if value is _DROP:
            body.pop(name, None)
        else:
            body[name] = value
    return body


#: Pass as a claim value to leave that claim out of the token.
_DROP = object()
DROP = _DROP


def mint(key: rsa.RSAPrivateKey, body: dict[str, Any], *, kid: str = KID,
         alg: str = "RS256") -> str:
    return jwt.encode(body, key, algorithm=alg, headers={"kid": kid})


class Response:
    def __init__(self, status_code: int, payload: Any):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class KeyServer:
    """A stand-in for Google's JWKS endpoint. It counts each fetch."""

    def __init__(self, *entries: dict[str, Any]):
        self.entries = list(entries)
        self.calls: list[str] = []
        self.fail: Exception | None = None
        self.status = 200

    def __call__(self, url: str, **_: Any) -> Response:
        self.calls.append(url)
        if self.fail is not None:
            raise self.fail
        return Response(self.status, {"keys": list(self.entries)})
