"""A Google ID token, checked against Google's public keys (AROH-5).

Board: task 4242 (AROH-5), epic 4236. AROH-0 point 4 chose plain Google
OpenID Connect over Identity Platform. Spec:
``project-docs/specs/operator_identity_and_access.md`` §4.1a.

⚠️ **This is the SECOND token source, and it ships dark.**
:func:`customer_console.operator_signin.token_source` picks one. The default
is ``supabase``, so a box that sets nothing still asks Supabase who the bearer
is, exactly as before. Aroh has no Supabase, so it sets
``OPERATOR_TOKEN_SOURCE=google``, and the Console then reads a Google ID token
in the same request field.

**Why a local check here, when the Supabase path refuses one.** The header of
:mod:`customer_console.operator_signin` gives three reasons to ask the issuer
rather than parse a JWT. Each one is answered here, and not ignored:

1. *"A hand-rolled JWT verifier is the wrong thing to hand-roll."* This module
   hand-rolls none of it. PyJWT checks the signature, and it accepts RS256
   ONLY, so ``alg=none`` and the HS256 key-confusion trick both fail. PyJWT is
   already in ``uv.lock`` for the gateway, so the Console takes no new package.
2. *"Revocation is immediate."* Google offers no endpoint that revokes an ID
   token. So the token buys ONE exchange, and it must be fresh: an ``iat``
   older than :data:`MAX_TOKEN_AGE_SECONDS` is refused. After the exchange,
   our own ``cc_sess_`` session carries the operator, and an admin revokes
   that row as before.
3. *"It adds no dependency."* It adds a dependency EDGE, not a package.

⚠️ **Every unknown fails CLOSED.** Keys we cannot fetch, a ``kid`` we do not
hold, a claim we cannot read: each one is a refusal, never an admission.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from typing import Any

import jwt

_log = logging.getLogger("platform.auth")

__all__ = [
    "CLIENT_ID_ENV",
    "GOOGLE_ISSUERS",
    "GOOGLE_JWKS_URL",
    "KEYS",
    "LEEWAY_SECONDS",
    "MAX_TOKEN_AGE_SECONDS",
    "GoogleTokenRejected",
    "GoogleTokenUnconfigured",
    "client_id",
    "verify",
]

#: Google's two spellings of its own issuer. Google's OpenID Connect page
#: names both, and a token may carry either.
GOOGLE_ISSUERS: tuple[str, ...] = (
    "https://accounts.google.com",
    "accounts.google.com",
)

#: The JWKS document of Google's OpenID Connect discovery page.
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"

#: The OAuth client of the operator console. Each token must name it as its
#: ``aud``. A token minted for ANOTHER client, such as the member app, must
#: never open the cross-customer console.
CLIENT_ID_ENV = "OPERATOR_GOOGLE_CLIENT_ID"

#: The ONLY algorithm that this module accepts. Google signs with RS256.
_ALGORITHMS = ["RS256"]

#: Clock skew between this box and Google, in seconds.
LEEWAY_SECONDS = 60

#: The oldest ``iat`` that this module accepts. Google's ID token lives one
#: hour. The console swaps it for our session within seconds of the sign-in,
#: so ten minutes is generous, and it cuts the replay window by five sixths.
MAX_TOKEN_AGE_SECONDS = 600

#: How long a fetched key set stays fresh.
_KEYS_TTL_SECONDS = 3600

#: The oldest key set that a failed refresh may keep in use. After this, a
#: box that cannot reach Google refuses every token, because Google may have
#: retired the key (review finding P3, 2026-11-28).
_KEYS_MAX_STALE_SECONDS = 24 * 3600

#: The shortest gap between two fetches that an unknown ``kid`` forces.
#: ⚠️ Without it, a stranger who sends a random ``kid`` on every request makes
#: this box fetch Google's keys on every request.
_FORCED_REFETCH_GAP_SECONDS = 60

#: Google's key server must answer in this time.
_FETCH_TIMEOUT_SECONDS = 10


class GoogleTokenUnconfigured(Exception):
    """The box has no operator client id. Callers map this to **503**."""


class GoogleTokenRejected(Exception):
    """The token did not prove an identity. Callers map this to **401**.

    ``why`` is a short reason for the log only. The person sees one message.
    """

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


def client_id(env: dict[str, str] | None = None) -> str:
    """The operator console's Google OAuth client id. Raises when unset."""
    source = os.environ if env is None else env
    value = (source.get(CLIENT_ID_ENV) or "").strip()
    if not value:
        raise GoogleTokenUnconfigured(
            f"{CLIENT_ID_ENV} is not configured — the operator console "
            "refuses every Google sign-in until its OAuth client is pinned"
        )
    return value


Getter = Callable[..., Any]


class _KeyCache:
    """Google's signing keys by ``kid``, fetched at most once an hour.

    ⚠️ **The fetch runs OUTSIDE the lock, and only one caller fetches at a
    time** (review finding P2, 2026-11-28). A sync FastAPI route runs in a
    thread pool. With the fetch inside the lock, a key server that hangs for
    10 s held every other sign-in behind it, and a stranger with random
    ``kid`` values could fill the pool. Now a caller who finds a fetch in
    flight uses the set that it has, or is refused at once.

    ⚠️ **A failed fetch counts toward the gap too.** The once-a-minute limit
    reads the last TRY, not the last success. Without that, an outage at
    Google turned every request into a fresh fetch.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._keys: dict[str, Any] = {}
        self._fetched_at: float | None = None
        self._tried_at: float | None = None
        self._fetching = False
        #: A monotonic clock, so a change of the wall clock cannot age the set.
        #: Tests replace it to move the cache forward in time.
        self._now: Callable[[], float] = time.monotonic

    def clear(self) -> None:
        with self._lock:
            self._keys = {}
            self._fetched_at = None
            self._tried_at = None
            self._fetching = False

    def _cached(self, kid: str, now: float) -> Any | None:
        """A key from the set we hold, while the set is young enough to use.

        ⚠️ **A stale set has a ceiling** (review finding P3). Without one, a
        box cut off from Google kept a key that Google had retired, for ever.
        """
        if self._fetched_at is None or now - self._fetched_at >= _KEYS_MAX_STALE_SECONDS:
            return None
        return self._keys.get(kid)

    def key(self, kid: str, *, get: Getter) -> Any | None:
        with self._lock:
            now = self._now()
            fresh = (
                self._fetched_at is not None
                and now - self._fetched_at < _KEYS_TTL_SECONDS
            )
            if fresh and kid in self._keys:
                return self._keys[kid]
            recent = (
                self._tried_at is not None
                and now - self._tried_at < _FORCED_REFETCH_GAP_SECONDS
            )
            if recent or self._fetching:
                # No fetch now. Use what we hold, or refuse at once.
                held = self._cached(kid, now)
                if held is not None:
                    return held
                # ⚠️ The log reason names the true cause. A fetch in flight
                # is not an outage: the person can try again in a moment.
                if self._fetching:
                    raise GoogleTokenRejected("keys-busy")
                if self._fetched_at is None or (
                    self._tried_at is not None and self._tried_at > self._fetched_at
                ):
                    raise GoogleTokenRejected("keys-unreachable")
                return None
            self._fetching = True
            self._tried_at = now

        fetched: dict[str, Any] | None = None
        try:
            fetched = _fetch_keys(get)
        except GoogleTokenRejected:
            with self._lock:
                held = self._cached(kid, self._now())
            # A key that we fetched from Google before is still a Google key
            # when the key server does not answer now, until the ceiling.
            if held is not None:
                return held
            raise
        finally:
            with self._lock:
                self._fetching = False
                if fetched is not None:
                    self._keys = fetched
                    self._fetched_at = now
        return fetched.get(kid)


#: The one key cache of this process. Tests call ``KEYS.clear()``.
KEYS = _KeyCache()


def _fetch_keys(get: Getter) -> dict[str, Any]:
    """Fetch Google's JWKS and keep each RSA key that PyJWT can load."""
    try:
        response = get(GOOGLE_JWKS_URL, timeout=_FETCH_TIMEOUT_SECONDS)
    except Exception as exc:
        # ⚠️ A refusal, never an admission. A key server we cannot reach has
        # told us nothing.
        raise GoogleTokenRejected("keys-unreachable") from exc
    if getattr(response, "status_code", None) != 200:
        raise GoogleTokenRejected("keys-status")
    try:
        body = response.json()
    except Exception as exc:
        raise GoogleTokenRejected("keys-body") from exc

    entries = body.get("keys") if isinstance(body, dict) else None
    keys: dict[str, Any] = {}
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        kid = entry.get("kid")
        if not isinstance(kid, str) or not kid or entry.get("kty") != "RSA":
            continue
        # ⚠️ Skip a malformed entry, and keep the good ones. PyJWT raises
        # `InvalidKeyError` for an RSA entry with no `n`, and that is not a
        # `PyJWKError`, so catching only that let one bad entry answer 500
        # (verifier finding, 2026-11-28).
        try:
            keys[kid] = jwt.PyJWK(entry, algorithm="RS256").key
        except (jwt.exceptions.PyJWTError, ValueError, TypeError, KeyError):
            continue
    if not keys:
        raise GoogleTokenRejected("keys-empty")
    return keys


def verify(
    id_token: str | None,
    *,
    env: dict[str, str] | None = None,
    get: Getter | None = None,
) -> dict[str, Any]:
    """Check a Google ID token and return its claims.

    The checks, in order: a header with an RS256 ``alg`` and a ``kid`` that
    Google publishes, then the signature, ``iss``, ``aud`` (the operator
    client), ``exp``, ``iat``, ``sub``, then ``azp`` when present, then the age
    of ``iat``. It does NOT check ``email_verified`` or ``hd``. Those belong to
    the caller, which reads them into the operator identity.

    *get* is injected by the tests. In production it is ``httpx.get``. PyJWT
    and the age check both read the wall clock, so they agree. The key cache
    reads a monotonic clock of its own.
    """
    audience = client_id(env)
    token = (id_token or "").strip()
    if not token:
        raise GoogleTokenRejected("empty")

    if get is None:  # pragma: no cover - the real transport
        import httpx

        get = httpx.get
    try:
        header = jwt.get_unverified_header(token)
    except jwt.exceptions.PyJWTError as exc:
        raise GoogleTokenRejected("header") from exc
    if header.get("alg") not in _ALGORITHMS:
        raise GoogleTokenRejected("alg")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise GoogleTokenRejected("kid")

    key = KEYS.key(kid, get=get)
    if key is None:
        raise GoogleTokenRejected("kid-unknown")

    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=_ALGORITHMS,
            audience=audience,
            # A list, not the tuple: PyJWT before 2.10 accepted only a str or
            # a list here (review finding P3). The pin is >=2.10.1 as well.
            issuer=list(GOOGLE_ISSUERS),
            leeway=LEEWAY_SECONDS,
            # PyJWT verifies the signature, `exp`, `iat`, `aud` and `iss` by
            # default. `require` makes an ABSENT claim a refusal too.
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.exceptions.PyJWTError as exc:
        raise GoogleTokenRejected(type(exc).__name__) from exc

    # ⚠️ PyJWT accepts a LIST `aud` that merely contains our client. Google
    # issues one string, so anything else is not a token Google gave us.
    if claims.get("aud") != audience:
        raise GoogleTokenRejected("aud")

    # A web client's ID token names the same client as `aud` and `azp`. A
    # different `azp` means another client asked for the token.
    azp = claims.get("azp")
    if azp is not None and azp != audience:
        raise GoogleTokenRejected("azp")

    iat = claims.get("iat")
    age = time.time() - iat if isinstance(iat, (int, float)) else None
    if age is None or age > MAX_TOKEN_AGE_SECONDS + LEEWAY_SECONDS:
        raise GoogleTokenRejected("stale")

    return claims
