"""Task 4211 — the sign-in check tells a refusal from a fault.

Review P1 of PR 2978. Each ``authenticate`` gave False for any error. The
scheduler then wrote ``Provider authentication failed`` for a timeout, a DNS
error, a 5xx or a 429 too, and the sign-in wait counted it. A provider
outage of 2 hours gave a stop of 6 hours and a false banner.

R7 fence named here: ``email-sign-in-check``.

**Hermetic.**

* Outlook and Gmail: a 400 (``invalid_grant``) or a 401 of the token
  endpoint gives False. A 401 or a 403 of the probe gives False. A timeout,
  a connection error, a 503 and a 429, at the token endpoint or at the
  probe, raise ``ProviderSignInUnchecked``. A 429 is also a
  ``ProviderRateLimited``. Gmail's 403 with a rate-limit reason is a 429.
* IMAP: a NO to the login and missing credentials give False. A socket
  error, a timeout and a dropped connection raise.
* The text of each fault holds no URL, and the sign-in classifier does not
  match it.
* The gateway: ``provider_http_error`` and the app handler answer 503 for a
  fault (429 for a throttle). ``provider_session`` with
  ``require_auth=False`` gives ``authed=False`` for a fault, and with
  ``require_auth=True`` lets it go up.

Run::

    uv run pytest tests/unit/test_email_sign_in_check.py -v
"""
from __future__ import annotations

import imaplib
import socket
from collections.abc import Callable
from typing import Any

import httpx
import pytest

# Imported here, before any test replaces ``httpx.AsyncClient``: ``acb_llm``
# imports a client that subclasses it.
from acb_llm import key_store  # noqa: F401
from email_ingestion.auth_failure import is_auth_failure
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.app_credentials import MICROSOFT_OAUTH_BASE, OAuthApp
from email_ingestion.providers.base import (
    ProviderRateLimited,
    ProviderSignInThrottled,
    ProviderSignInUnchecked,
)
from email_ingestion.providers.gmail import GMAIL_API_BASE, GmailProvider
from email_ingestion.providers.imap import IMAPProvider
from email_ingestion.providers.outlook import GRAPH_API_BASE, OutlookProvider

Handler = Callable[[httpx.Request], httpx.Response]

_OUTLOOK = ("outlook", OutlookProvider, f"{MICROSOFT_OAUTH_BASE}/token",
            f"{GRAPH_API_BASE}/me")
_GMAIL = ("gmail", GmailProvider, "https://oauth2.googleapis.com/token",
          f"{GMAIL_API_BASE}/users/me/profile")
KINDS = pytest.mark.parametrize("kind", [_OUTLOOK, _GMAIL], ids=lambda k: k[0])


def _provider(kind, *, access_token: str | None = "at-1",
              refresh_token: str | None = "r-1") -> Any:
    creds: dict[str, Any] = {}
    if access_token:
        creds["access_token"] = access_token
    if refresh_token:
        creds["refresh_token"] = refresh_token
    return kind[1](creds, app=OAuthApp(client_id="cid", client_secret="secret"))


@pytest.fixture()
def wire(monkeypatch):
    """Send each ``httpx.AsyncClient`` to *token* or *probe* by URL."""
    real = httpx.AsyncClient

    def _wire(kind, *, token: Handler | None = None,
              probe: Handler | None = None) -> dict[str, int]:
        calls = {"token": 0, "probe": 0}

        def _handle(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if url == kind[2]:
                calls["token"] += 1
                assert token is not None, "the token endpoint was not expected"
                return token(request)
            if url == kind[3]:
                calls["probe"] += 1
                assert probe is not None, "the probe was not expected"
                return probe(request)
            return httpx.Response(404)

        def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
            kwargs["transport"] = httpx.MockTransport(_handle)
            return real(*args, **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", _client)
        return calls

    return _wire


def _status(code: int, body: dict | None = None) -> Handler:
    return lambda _r: httpx.Response(code, json=body or {})


def _raises(exc_type: type[Exception]) -> Handler:
    def _h(request: httpx.Request) -> httpx.Response:
        raise exc_type("the network failed", request=request)
    return _h


def _token_ok(_r: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"access_token": "at-2", "refresh_token": "r-2"})


_FAULTS = [
    pytest.param(_raises(httpx.ReadTimeout), "ReadTimeout", id="timeout"),
    pytest.param(_raises(httpx.ConnectError), "ConnectError", id="connect"),
    pytest.param(_status(503), "HTTP 503", id="503"),
    pytest.param(_status(429), "HTTP 429", id="429"),
]


def _assert_fault(err: ProviderSignInUnchecked, fault: str, step: str) -> None:
    text = str(err)
    assert fault in text and step in text, text
    assert "://" not in text, f"a URL in the text: {text}"
    assert not is_auth_failure(text), f"the classifier matched a fault: {text}"
    assert isinstance(err, ProviderRateLimited) is (fault == "HTTP 429")


# ── Outlook and Gmail: refusals give False ──────────────────────────────────


@KINDS
@pytest.mark.parametrize("code", [400, 401])
async def test_a_refusal_of_the_token_endpoint_gives_false(kind, code, wire):
    calls = wire(kind, token=_status(code, {"error": "invalid_grant"}))
    p = _provider(kind, access_token=None)
    assert await p.authenticate() is False
    assert calls == {"token": 1, "probe": 0}


@KINDS
@pytest.mark.parametrize("code", [400, 401])
async def test_a_refused_refresh_after_a_probe_401_gives_false(kind, code, wire):
    calls = wire(kind, probe=_status(401),
                 token=_status(code, {"error": "invalid_grant"}))
    assert await _provider(kind).authenticate() is False
    assert calls == {"token": 1, "probe": 1}


@KINDS
@pytest.mark.parametrize("code", [401, 403])
async def test_a_refusal_of_the_probe_gives_false(kind, code, wire):
    wire(kind, probe=_status(code, {"error": {"errors": [
        {"reason": "insufficientPermissions"}]}}))
    assert await _provider(kind, refresh_token=None).authenticate() is False


@KINDS
async def test_no_token_at_all_gives_false(kind, wire):
    calls = wire(kind)
    p = _provider(kind, access_token=None, refresh_token=None)
    assert await p.authenticate() is False
    assert calls == {"token": 0, "probe": 0}


@KINDS
async def test_a_good_token_and_a_good_refresh_give_true(kind, wire):
    wire(kind, probe=_status(200), token=_token_ok)
    assert await _provider(kind).authenticate() is True
    assert await _provider(kind, access_token=None).authenticate() is True


# ── Outlook and Gmail: faults raise ─────────────────────────────────────────


@KINDS
@pytest.mark.parametrize(("handler", "fault"), _FAULTS)
async def test_a_fault_of_the_token_endpoint_raises(kind, handler, fault, wire):
    wire(kind, token=handler)
    with pytest.raises(ProviderSignInUnchecked) as err:
        await _provider(kind, access_token=None).authenticate()
    _assert_fault(err.value, fault, "token endpoint")


@KINDS
@pytest.mark.parametrize(("handler", "fault"), _FAULTS)
async def test_a_fault_of_the_refresh_after_a_probe_401_raises(
    kind, handler, fault, wire,
):
    wire(kind, probe=_status(401), token=handler)
    with pytest.raises(ProviderSignInUnchecked) as err:
        await _provider(kind).authenticate()
    _assert_fault(err.value, fault, "token endpoint")


@KINDS
@pytest.mark.parametrize(("handler", "fault"), _FAULTS)
async def test_a_fault_of_the_probe_raises(kind, handler, fault, wire):
    wire(kind, probe=handler)
    with pytest.raises(ProviderSignInUnchecked) as err:
        await _provider(kind).authenticate()
    _assert_fault(err.value, fault, "profile check")


async def test_a_gmail_403_rate_limit_is_a_throttle(wire):
    wire(_GMAIL, probe=_status(403, {"error": {"errors": [
        {"reason": "userRateLimitExceeded"}]}}))
    with pytest.raises(ProviderSignInThrottled) as err:
        await _provider(_GMAIL).authenticate()
    assert isinstance(err.value, ProviderRateLimited)
    assert err.value.response.status_code == 403


async def test_a_429_keeps_its_answer_for_retry_after(wire):
    wire(_OUTLOOK, probe=lambda _r: httpx.Response(
        429, headers={"Retry-After": "7"}))
    with pytest.raises(ProviderSignInThrottled) as err:
        await _provider(_OUTLOOK).authenticate()
    assert err.value.response.headers["Retry-After"] == "7"


@KINDS
async def test_the_client_still_builds_when_the_check_gets_no_answer(kind, wire):
    """``_get_client`` calls ``authenticate`` and ignores a fault of it, as
    it ignored False before. The calls of the client raise their own errors."""
    wire(kind, probe=_status(503))
    p = _provider(kind)
    assert await p._get_client() is not None


# ── IMAP ────────────────────────────────────────────────────────────────────


def _imap(monkeypatch, *, init_error: BaseException | None = None,
          login_error: BaseException | None = None,
          logout_error: BaseException | None = None) -> IMAPProvider:
    """An IMAP provider whose pinned client is a fake. The real
    ``_connect_imap`` runs around it."""

    class _Fake:
        def __init__(self, host, port, *, ip, timeout, deadline) -> None:
            if init_error is not None:
                raise init_error

        def login(self, user, password) -> None:
            if login_error is not None:
                raise login_error

        def logout(self) -> None:
            if logout_error is not None:
                raise logout_error

    monkeypatch.setattr(imap_mod, "pinned_public_address", lambda h, p: "203.0.113.5")
    monkeypatch.setattr(imap_mod, "_PinnedIMAP4_SSL", _Fake)
    return IMAPProvider({"imap_host": "imap.example.test", "imap_port": 993,
                         "imap_username": "u", "imap_password": "secret-pw"})


async def test_imap_no_on_login_gives_false(monkeypatch):
    p = _imap(monkeypatch, login_error=imaplib.IMAP4.error(
        "b'[AUTHENTICATIONFAILED] Invalid credentials (Failure)'"))
    assert await p.authenticate() is False


async def test_imap_missing_credentials_give_false():
    assert await IMAPProvider({"imap_host": "imap.example.test"}).authenticate() is False


async def test_imap_login_gives_true_and_a_failed_logout_does_not_matter(monkeypatch):
    assert await _imap(monkeypatch).authenticate() is True
    assert await _imap(monkeypatch, logout_error=OSError("gone")).authenticate() is True


@pytest.mark.parametrize(("kw", "fault"), [
    pytest.param({"init_error": ConnectionRefusedError(111, "Connection refused")},
                 "ConnectionRefusedError", id="refused"),
    pytest.param({"init_error": socket.gaierror(-2, "Name or service not known")},
                 "gaierror", id="dns"),
    pytest.param({"init_error": TimeoutError("timed out")}, "TimeoutError",
                 id="timeout"),
    pytest.param({"login_error": imaplib.IMAP4.abort("socket error: EOF")},
                 "abort", id="dropped"),
])
async def test_imap_a_socket_fault_raises(monkeypatch, kw, fault):
    with pytest.raises(ProviderSignInUnchecked) as err:
        await _imap(monkeypatch, **kw).authenticate()
    text = str(err.value)
    assert fault in text and "login" in text and text.startswith("IMAP ")
    assert "secret-pw" not in text
    assert not is_auth_failure(text)


# ── The gateway ─────────────────────────────────────────────────────────────


def test_provider_http_error_answers_503_for_a_fault_and_429_for_a_throttle():
    from gateway.routes.email import provider_errors as pe

    fault = pe.provider_http_error(
        ProviderSignInUnchecked("Microsoft", "token endpoint", "HTTP 503"),
        route="t")
    assert fault.status_code == 503
    assert fault.detail == pe.SIGN_IN_UNCHECKED_DETAIL
    throttle = pe.provider_http_error(
        ProviderSignInThrottled("Gmail", "profile check", httpx.Response(
            429, headers={"Retry-After": "12"},
            request=httpx.Request("GET", "https://x.test/"))),
        route="t")
    assert throttle.status_code == 429
    assert throttle.headers["Retry-After"] == "12"


def test_the_gateway_answers_503_for_a_fault():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway import main as gw
    from gateway.routes.email import provider_errors as pe

    app = FastAPI()
    app.add_exception_handler(
        ProviderSignInUnchecked, gw._provider_sign_in_unchecked)

    @app.get("/boom")
    async def boom():
        raise ProviderSignInUnchecked("Microsoft", "profile check", "ReadTimeout")

    resp = TestClient(app).get("/boom")
    assert resp.status_code == 503
    assert resp.json() == {"detail": pe.SIGN_IN_UNCHECKED_DETAIL,
                           "code": "sign_in_unchecked"}
    assert resp.headers["Retry-After"] == str(pe.SIGN_IN_RETRY_AFTER_SECS)


class _Faulty:
    async def authenticate(self) -> bool:
        raise ProviderSignInUnchecked("Microsoft", "profile check", "HTTP 503")

    def credentials_dirty(self) -> bool:
        return False


async def test_provider_session_keeps_its_contract(monkeypatch):
    from gateway.routes.email import core

    async def _loader(db, account_id):
        return _Faulty(), None, "a@x.test"

    async def _no_persist(*_a, **_k):
        return None

    monkeypatch.setattr(core, "_provider_for_account_any", _loader)
    monkeypatch.setattr(core, "_persist_rotated_creds", _no_persist)

    async with core.provider_session(None, None, account_id="acc-1",
                                     require_auth=False) as sess:
        assert sess.authed is False
    with pytest.raises(ProviderSignInUnchecked):
        async with core.provider_session(None, None, account_id="acc-1"):
            pass
