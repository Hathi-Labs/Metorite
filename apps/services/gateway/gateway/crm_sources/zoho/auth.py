"""Zoho OAuth for one connection: the consent URL, the code exchange, the refresh.

One OAuth client serves every Zoho data centre (multi-DC). The consent request
goes to ``accounts.zoho.com``. The redirect returns ``location`` and
``accounts-server``, and the token request goes to that server. The token
response returns ``api_domain``, and every later API call goes there.

Three rules bind this module:

* **One allowlist.** :data:`ZOHO_DATA_CENTRES` is the only list of Zoho hosts.
  An ``accounts_server`` or an ``api_domain`` that is not on it, or that is not
  https, raises :class:`UntrustedHost` before a request leaves. A redirect
  parameter is request input, so it is never trusted as it is.
* **No storage.** Each function returns a new :class:`SourceCredential`. The
  caller stores it (CRM-Z2). This module reads no settings and no file.
* **No secret in a message.** The token call sends the secret in the form
  body, never in the URL, because httpx logs the URL of each request. An error
  names the Zoho error code or the HTTP status, and nothing else.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from gateway.crm_sources.base import (
    NeedsReconnect,
    OAuthClientConfig,
    RateLimited,
    SourceCredential,
    SourceError,
    UntrustedHost,
)


@dataclass(frozen=True)
class DataCentre:
    """The two hosts of one Zoho data centre."""

    accounts_host: str
    api_host: str


#: The ONE allowlist of Zoho hosts. Keyed by the ``location`` that the
#: consent redirect returns. Source: zoho.com/developer/oauth/
#: multi-dc-support.html, read 2026-10-11. It lists eight data centres here.
#: China (`cn`) is out: a CN org cannot consent through `accounts.zoho.com`,
#: so a CN consent fails closed with `UntrustedHost`.
ZOHO_DATA_CENTRES: Mapping[str, DataCentre] = MappingProxyType(
    {
        "us": DataCentre("accounts.zoho.com", "www.zohoapis.com"),
        "eu": DataCentre("accounts.zoho.eu", "www.zohoapis.eu"),
        "in": DataCentre("accounts.zoho.in", "www.zohoapis.in"),
        "au": DataCentre("accounts.zoho.com.au", "www.zohoapis.com.au"),
        "jp": DataCentre("accounts.zoho.jp", "www.zohoapis.jp"),
        "ca": DataCentre("accounts.zohocloud.ca", "www.zohoapis.ca"),
        "sa": DataCentre("accounts.zoho.sa", "www.zohoapis.sa"),
        "uk": DataCentre("accounts.zoho.uk", "www.zohoapis.uk"),
    }
)

ACCOUNTS_HOSTS: frozenset[str] = frozenset(dc.accounts_host for dc in ZOHO_DATA_CENTRES.values())
API_HOSTS: frozenset[str] = frozenset(dc.api_host for dc in ZOHO_DATA_CENTRES.values())

#: The keys of ``SourceCredential.provider_meta`` for Zoho.
META_ACCOUNTS_SERVER = "accounts_server"
META_API_DOMAIN = "api_domain"
META_LOCATION = "location"
#: FLOW-1 (``api_connections.md`` §2.2a): the mark of a credential whose
#: token answer named no usable ``scope``. Its scopes are the ASKED list. The
#: value is always ``"1"``. A confirmed list has no such key.
META_SCOPES_UNCONFIRMED = "scopes_unconfirmed"

#: The shape of one granted scope name, and the most names that one answer
#: may hold (FLOW-1). A name off the shape or more names read as unconfirmed.
SCOPE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.]{0,80}")
MAX_GRANTED_SCOPES = 64

#: A multi-DC client always starts the consent at the US accounts server.
CONSENT_SERVER = "https://accounts.zoho.com"

#: Zoho answers a dead refresh token with ``invalid_code`` (often with HTTP
#: 200). ``invalid_grant`` is the OAuth word for the same thing.
_RECONNECT_ERRORS = frozenset({"invalid_grant", "invalid_code"})

#: Refresh a token this long before it expires.
_EXPIRY_SKEW = timedelta(minutes=5)

_TOKEN_TIMEOUT = 30.0

#: An error code is echoed into a message only when it looks like a code.
_SAFE_CODE = re.compile(r"^[A-Za-z_ ]{1,40}$")

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    """The current time in UTC. Tests pass their own clock."""
    return datetime.now(UTC)


# ── The allowlist check ─────────────────────────────────────────────────────


def _checked_origin(url: str, allowed: frozenset[str], what: str) -> str:
    """Return ``https://<host>`` when ``url`` is a bare https origin on ``allowed``."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise UntrustedHost(f"The Zoho {what} is not a valid URL") from exc
    host = parts.hostname or ""
    if parts.scheme != "https":
        raise UntrustedHost(f"The Zoho {what} must use https")
    if (
        host not in allowed
        or port not in (None, 443)
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise UntrustedHost(f"The Zoho {what} {host[:80]!r} is not on the allowlist")
    return f"https://{host}"


def check_accounts_server(url: str) -> str:
    """The origin of an accounts server, or :class:`UntrustedHost`."""
    return _checked_origin(url, ACCOUNTS_HOSTS, "accounts server")


def check_api_domain(url: str) -> str:
    """The origin of an API domain, or :class:`UntrustedHost`."""
    return _checked_origin(url, API_HOSTS, "API domain")


def checked_location(location: str | None, accounts_server: str) -> str:
    """The data-centre key of ``location``, checked against ``accounts_server``.

    The redirect returns ``location`` as request input, so it is never trusted
    as it is. It must be a key of :data:`ZOHO_DATA_CENTRES`, and that centre
    must own ``accounts_server``. With no ``location``, the key comes from the
    server. ``accounts_server`` must already be a checked origin.
    """
    host = accounts_server.removeprefix("https://")
    owner = next((k for k, dc in ZOHO_DATA_CENTRES.items() if dc.accounts_host == host), None)
    if owner is None:
        raise UntrustedHost(f"The Zoho accounts server {host[:80]!r} is not on the allowlist")
    if location is None:
        return owner
    key = location.strip().lower()
    if key not in ZOHO_DATA_CENTRES:
        raise UntrustedHost(f"The Zoho location {location[:20]!r} is not on the allowlist")
    if key != owner:
        raise UntrustedHost(f"The Zoho location {key!r} does not own the accounts server {host!r}")
    return key


def meta(credential: SourceCredential, key: str) -> str:
    """One key of ``provider_meta``, or ``""`` when it is not there."""
    return str(credential.provider_meta.get(key) or "")


def safe_code(value: object) -> str:
    text = str(value or "")
    return text if _SAFE_CODE.match(text) else ""


# ── Consent ─────────────────────────────────────────────────────────────────


def consent_url(config: OAuthClientConfig, *, scopes: Sequence[str], state: str) -> str:
    """The URL that sends an admin to Zoho to consent.

    The caller passes the scopes and a signed ``state`` (CRM-Z2 owns both).
    ``access_type=offline`` asks for a refresh token, and ``prompt=consent``
    makes Zoho issue one again on a reconnect.
    """
    if not scopes:
        raise ValueError("A Zoho consent needs at least one scope")
    if not state:
        raise ValueError("A Zoho consent needs a state")
    query = urlencode(
        {
            "scope": ",".join(scopes),
            "client_id": config.client_id,
            "response_type": "code",
            "access_type": "offline",
            "prompt": "consent",
            "redirect_uri": config.redirect_uri,
            "state": state,
        }
    )
    return f"{CONSENT_SERVER}/oauth/v2/auth?{query}"


# ── The token endpoint ──────────────────────────────────────────────────────


async def _token_call(
    accounts_server: str,
    form: dict[str, str],
    transport: httpx.AsyncBaseTransport | None,
) -> tuple[int, dict[str, Any]]:
    """One POST to the token endpoint. It adds no credit and never retries."""
    server = check_accounts_server(accounts_server)
    try:
        async with httpx.AsyncClient(timeout=_TOKEN_TIMEOUT, transport=transport) as http:
            r = await http.post(f"{server}/oauth/v2/token", data=form)
    except httpx.TransportError as exc:
        # The name of the error type only. The form holds the secret.
        raise SourceError(f"The Zoho token request failed ({type(exc).__name__})") from exc
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body if isinstance(body, dict) else {}


def _is_token_throttle(error: str, body: Mapping[str, Any]) -> bool:
    """Zoho's accounts server throttles with ``Access Denied`` and a text that
    says "too many requests". It answers with HTTP 200 (Kaizen #43), so this
    reads the body and never the status."""
    description = str(body.get("error_description") or "").lower()
    return error.lower() == "access denied" and "too many requests" in description


def granted_scopes(raw: object, asked: Sequence[str]) -> tuple[tuple[str, ...], bool]:
    """The scopes of a token answer (FLOW-1), and True when they are confirmed.

    *raw* is the ``scope`` value of the answer: a text split at each comma or
    space, with the empty parts dropped. Each name must match
    :data:`SCOPE_NAME`, and at most :data:`MAX_GRANTED_SCOPES` names may come.
    No value, an empty one, a bad name or too many names give *asked* and
    False. The answer text never reaches a log or an error.
    """
    # A text longer than the most names of the longest shape cannot pass, so
    # it is not split at all.
    if not isinstance(raw, str) or len(raw) > MAX_GRANTED_SCOPES * 82:
        return tuple(asked), False
    names = [n for n in re.split(r"[,\s]+", raw) if n]
    if (not names or len(names) > MAX_GRANTED_SCOPES
            or not all(SCOPE_NAME.fullmatch(n) for n in names)):
        return tuple(asked), False
    return tuple(dict.fromkeys(names)), True


def _expiry(body: Mapping[str, Any], now: datetime) -> datetime:
    try:
        seconds = int(body.get("expires_in") or 3600)
    except (TypeError, ValueError):
        seconds = 3600
    return now + timedelta(seconds=seconds)


async def exchange_code(
    config: OAuthClientConfig,
    *,
    code: str,
    accounts_server: str,
    scopes: Sequence[str],
    location: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Clock = utcnow,
    read_granted_scopes: bool = False,
) -> SourceCredential:
    """Trade the consent code for tokens at the data centre that issued it.

    FLOW-1: with *read_granted_scopes* (off by default, so the CRM row stays
    as it was), the scopes are those of the answer (:func:`granted_scopes`).
    An answer with no usable ``scope`` keeps *scopes* and marks the
    credential with :data:`META_SCOPES_UNCONFIRMED`. Only the API connect
    asks for it.
    """
    server = check_accounts_server(accounts_server)
    location = checked_location(location, server)
    status, body = await _token_call(
        server,
        {
            "grant_type": "authorization_code",
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            "redirect_uri": config.redirect_uri,
            "code": code,
        },
        transport,
    )
    error = safe_code(body.get("error"))
    if status >= 300 or body.get("error") or not body.get("access_token"):
        raise SourceError(f"Zoho refused the consent code ({error or status})")
    if not body.get("refresh_token"):
        raise SourceError("Zoho sent no refresh token. Consent again with access_type=offline")
    api_domain = check_api_domain(str(body.get("api_domain") or ""))
    provider_meta = {
        META_ACCOUNTS_SERVER: server,
        META_API_DOMAIN: api_domain,
        META_LOCATION: location,
    }
    kept = tuple(scopes)
    if read_granted_scopes:
        kept, confirmed = granted_scopes(body.get("scope"), scopes)
        if not confirmed:
            provider_meta[META_SCOPES_UNCONFIRMED] = "1"
    return SourceCredential(
        access_token=str(body["access_token"]),
        refresh_token=str(body["refresh_token"]),
        expires_at=_expiry(body, clock()),
        scopes=kept,
        provider_meta=provider_meta,
    )


async def refresh(
    config: OAuthClientConfig,
    credential: SourceCredential,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Clock = utcnow,
) -> SourceCredential:
    """A new access token for ``credential``. It returns a new credential.

    Only ``invalid_grant`` and ``invalid_code`` raise :class:`NeedsReconnect`,
    and a dead token is never retried. The status code alone decides nothing.
    A throttle (``Access Denied``, too many requests) raises
    :class:`RateLimited`. Any other refusal, ``invalid_client`` for example,
    raises :class:`SourceError`, because a new consent does not repair it.
    """
    status, body = await _token_call(
        meta(credential, META_ACCOUNTS_SERVER),
        {
            "grant_type": "refresh_token",
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            "refresh_token": credential.refresh_token,
        },
        transport,
    )
    raw_error = str(body.get("error") or "")
    error = safe_code(raw_error)
    if raw_error in _RECONNECT_ERRORS:
        dead = NeedsReconnect(f"Zoho refused the refresh ({error}). An admin must connect again")
        dead.code = error
        raise dead
    if _is_token_throttle(raw_error, body):
        raise RateLimited("The Zoho accounts server throttled the refresh", tries=1)
    if status >= 300 or raw_error or not body.get("access_token"):
        failed = SourceError(f"The Zoho token refresh failed ({error or status})")
        failed.code = error
        raise failed
    provider_meta = dict(credential.provider_meta)
    if body.get("api_domain"):
        provider_meta[META_API_DOMAIN] = check_api_domain(str(body["api_domain"]))
    return replace(
        credential,
        access_token=str(body["access_token"]),
        expires_at=_expiry(body, clock()),
        provider_meta=provider_meta,
    )


async def revoke(
    config: OAuthClientConfig,
    credential: SourceCredential,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Revoke the refresh token at Zoho. True when Zoho confirms.

    The token goes in the FORM BODY, never in the URL, because httpx logs the
    URL of each request (spec section 5.2 item 4). Zoho documents the token as
    a query value, and this form is not yet measured against a live Zoho. A
    False answer means Zoho did not confirm. The caller treats a revoke as
    best effort: it logs the outcome by code only and goes on.

    ``config`` is part of the adapter protocol. Zoho needs only the token.
    """
    _ = config
    token = credential.refresh_token
    if not token:
        return False
    server = check_accounts_server(meta(credential, META_ACCOUNTS_SERVER))
    try:
        async with httpx.AsyncClient(timeout=_TOKEN_TIMEOUT, transport=transport) as http:
            r = await http.post(f"{server}/oauth/v2/token/revoke", data={"token": token})
    except httpx.TransportError as exc:
        raise SourceError(f"The Zoho revoke request failed ({type(exc).__name__})") from exc
    try:
        body = r.json()
    except ValueError:
        return False
    return r.status_code < 300 and isinstance(body, dict) and body.get("status") == "success"


def needs_refresh(credential: SourceCredential, now: datetime) -> bool:
    """True when the access token is missing or expires within five minutes."""
    return not credential.access_token or now >= credential.expires_at - _EXPIRY_SKEW


__all__ = [
    "ACCOUNTS_HOSTS",
    "API_HOSTS",
    "CONSENT_SERVER",
    "MAX_GRANTED_SCOPES",
    "META_ACCOUNTS_SERVER",
    "META_API_DOMAIN",
    "META_LOCATION",
    "META_SCOPES_UNCONFIRMED",
    "SCOPE_NAME",
    "ZOHO_DATA_CENTRES",
    "DataCentre",
    "check_accounts_server",
    "check_api_domain",
    "checked_location",
    "consent_url",
    "exchange_code",
    "granted_scopes",
    "meta",
    "needs_refresh",
    "refresh",
    "revoke",
    "safe_code",
    "utcnow",
]
