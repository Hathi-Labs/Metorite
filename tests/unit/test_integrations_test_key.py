"""Task 6668: ``GET /integrations/test`` answers with no key and no provider text.

Spec ``integrations_console.md`` §7.2, row IN-14. These cases need no database.
The two-organization proof is ``test_integrations_test_key_r8.py``.

Fence (R7): these tests fail when an answer or a log line repeats the body of a
provider or the text of an exception, when a service with no saved key reaches
a provider, and when the route drops ``integrations:manage``.

Run: ``uv run pytest tests/unit/test_integrations_test_key.py -q``.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from acb_llm.key_store import ProviderKeyStore, StoredKeyUnreadableError
from cryptography.fernet import Fernet
from gateway.routes import integrations

ORG = "11111111-1111-1111-1111-111111111111"
KEY = "cust-KEY-0123456789abcdef"
OPERATOR = "operator-SENTINEL-must-not-leave"
KEYED = ("apollo", "google-maps", "instantly")
USER = UserContext(
    email="admin@example.test", role=UserRole.EMPLOYEE,
    access=build_access(["feature:integrations", "integrations:manage"]),
    organization_id=ORG,
)
REAL_CLIENT = httpx.AsyncClient


class _Store:
    def __init__(self, key: str) -> None:
        self.key = key
        self.asked: list[tuple[str, Any]] = []

    async def get(
        self, provider: str, organization_id: str | None = None, *, strict: bool = False,
    ) -> str:
        self.asked.append((provider, organization_id))
        return self.key


@pytest.fixture()
def provider(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A provider whose answer a test sets, and the operator's own keys."""
    settings = integrations.get_settings()
    for name in ("apollo_api_key", "google_maps_api_key", "instantly_api_key"):
        monkeypatch.setattr(settings, name, OPERATOR, raising=False)
    for name in ("APOLLO_API_KEY", "GOOGLE_MAPS_API_KEY", "INSTANTLY_API_KEY"):
        monkeypatch.setenv(name, OPERATOR)

    class _Provider:
        requests: list[httpx.Request] = []
        answer: Any = staticmethod(lambda request: _accept(request))
        store = _Store(KEY)

    state = _Provider()
    state.requests = []

    def _handle(request: httpx.Request) -> httpx.Response:
        state.requests.append(request)
        return state.answer(request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: REAL_CLIENT(
        *a, transport=httpx.MockTransport(_handle), **k))
    monkeypatch.setattr("acb_llm.key_store.get_key_store", lambda: state.store)
    scope = bind_tenant(ORG)
    yield state
    release_tenant(scope)


def _accept(request: httpx.Request) -> httpx.Response:
    """The body that each provider gives for a good key."""
    if "apollo" in request.url.host:
        return httpx.Response(200, json={"healthy": True, "is_logged_in": True})
    return httpx.Response(200, json={"places": [{"id": "p1"}]})


def _refuse(request: httpx.Request) -> httpx.Response:
    """The answer that each provider gave for a made-up key on 2026-12-24."""
    if "apollo" in request.url.host:
        return httpx.Response(200, json={"healthy": True, "is_logged_in": False})
    if "places.googleapis" in request.url.host:
        return httpx.Response(400, json={"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
    return httpx.Response(401, json={"error": "Unauthorized"})


def _echo(request: httpx.Request) -> httpx.Response:
    """A provider that repeats the key everywhere that it can."""
    return httpx.Response(400, text=f"bad key {KEY} in {request.url}")


def _echo_google(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={
        "status": "REQUEST_DENIED", "error_message": f"The key {KEY} is invalid."})


def _echo_status(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"status": f"BAD {KEY}"})


def _raise(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url} with {KEY}")


def _not_json(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=f"<html>{KEY}</html>")


@pytest.mark.parametrize("service", KEYED)
async def test_the_saved_key_goes_out_and_the_operator_key_does_not(
    provider: Any, service: str,
) -> None:
    out = await integrations.test_integration(service=service, user=USER)
    assert out["ok"] is True, out
    assert provider.store.asked == [(f"{service}:api_key", ORG)]
    (request,) = provider.requests
    sent = f"{request.url} {dict(request.headers)}"
    assert KEY in sent
    assert OPERATOR not in sent


@pytest.mark.parametrize("service", KEYED)
async def test_a_wrong_key_never_reads_as_accepted(provider: Any, service: str) -> None:
    provider.answer = _refuse
    out = await integrations.test_integration(service=service, user=USER)
    assert provider.requests
    assert out["ok"] is False, out
    assert "refused the saved key" in out["detail"]


@pytest.mark.parametrize("body", [{}, {"healthy": True}, {"is_logged_in": "false"}])
async def test_apollo_needs_a_clear_yes(provider: Any, body: dict[str, Any]) -> None:
    provider.answer = lambda request: httpx.Response(200, json=body)
    out = await integrations.test_integration(service="apollo", user=USER)
    assert out["ok"] is False, out


async def test_google_maps_asks_the_api_of_the_setup_guide(provider: Any) -> None:
    """A key that our guide restricts to Places fails on every other API."""
    await integrations.test_integration(service="google-maps", user=USER)
    (request,) = provider.requests
    assert request.url.host == "places.googleapis.com"
    assert KEY not in str(request.url)
    assert "Places API (New)" in integrations._SETUP_GUIDES["google-maps"]["instructions"]


@pytest.mark.parametrize("service", KEYED)
async def test_with_no_saved_key_nothing_is_sent(provider: Any, service: str) -> None:
    provider.store.key = ""
    out = await integrations.test_integration(service=service, user=USER)
    assert out["ok"] is False
    assert "key is saved for your organization" in out["detail"]
    assert provider.requests == []


async def test_with_no_bound_tenant_the_store_is_not_asked(provider: Any) -> None:
    """``get(None)`` means "the sole organization", so it is never called."""
    scope = clear_tenant()
    try:
        out = await integrations.test_integration(service="apollo", user=USER)
    finally:
        release_tenant(scope)
    assert out["ok"] is False
    assert provider.store.asked == [] and provider.requests == []


@pytest.mark.parametrize("service", KEYED)
@pytest.mark.parametrize("answer", [_echo, _echo_google, _echo_status, _raise, _not_json])
async def test_no_answer_and_no_log_line_holds_the_key(
    provider: Any, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str],
    service: str, answer: Any,
) -> None:
    provider.answer = answer
    with caplog.at_level(logging.DEBUG):
        out = await integrations.test_integration(service=service, user=USER)
    logged = caplog.text + "".join(capsys.readouterr())
    assert provider.requests, "the provider was not asked, so this proves nothing"
    assert KEY not in str(out)
    assert "://" not in out["detail"]
    assert KEY not in logged


async def test_the_httpx_request_line_is_in_the_log_with_the_key_masked(
    provider: Any, caplog: pytest.LogCaptureFixture,
) -> None:
    """Instantly takes the key in the URL. The line must be there, or
    the test above passes for the wrong reason."""
    with caplog.at_level(logging.INFO, logger="httpx"):
        await integrations.test_integration(service="google-maps", user=USER)
        await integrations.test_integration(service="instantly", user=USER)
    lines = [r.getMessage() for r in caplog.records if r.name == "httpx"]
    assert len(lines) == 2, lines
    assert "places.googleapis.com" in lines[0] and "campaign/list" in lines[1]
    assert KEY not in "\n".join(lines)


@pytest.mark.parametrize(
    "service", ["smtp", "serpapi", "apify", "anymailfinder", "google-sheets", "whatsapp"])
async def test_a_service_with_no_test_says_so(provider: Any, service: str) -> None:
    out = await integrations.test_integration(service=service, user=USER)
    assert out["ok"] is False
    assert "cannot test" in out["detail"]
    assert provider.requests == []


@pytest.mark.parametrize("service", sorted(integrations.RESERVED_SERVICE_IDS - {
    "github", "zoho-crm"}))
@pytest.mark.parametrize("key", ["", KEY])
async def test_no_answer_names_an_env_var(provider: Any, service: str, key: str) -> None:
    provider.store.key = key
    out = await integrations.test_integration(service=service, user=USER)
    detail = out["detail"].lower()
    assert "env" not in detail.split() and "env var" not in detail


@pytest.mark.parametrize("service", sorted(integrations.MAIL_APP_SERVICE_IDS))
async def test_a_mail_app_probe_repeats_no_provider_text(provider: Any, service: str,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    settings = integrations.get_settings()
    for name in ("gmail_oauth_client_id", "gmail_oauth_client_secret",
                 "msft_oauth_client_id", "msft_oauth_client_secret"):
        monkeypatch.setattr(settings, name, OPERATOR, raising=False)
    provider.answer = lambda request: httpx.Response(
        400, json={"error": "other", "error_description": OPERATOR})
    out = await integrations.test_integration(service=service, user=USER)
    assert out["ok"] is False
    assert OPERATOR not in str(out)
    assert provider.store.asked == []


def test_the_route_asks_for_the_manage_right() -> None:
    (route,) = [r for r in integrations.router.routes
                if getattr(r, "path", "") == "/integrations/test"]
    assert integrations._REQUIRE_MANAGE.dependency in {
        d.dependency for d in route.dependencies}


@pytest.mark.parametrize("service", KEYED)
@pytest.mark.parametrize(("error", "words"), [
    (StoredKeyUnreadableError("p"), "Save the key again"),
    (RuntimeError(f"no master key, row {KEY}"), "The saved key could not be read."),
])
async def test_an_unreadable_key_is_never_a_missing_key(
    provider: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    service: str, error: Exception, words: str,
) -> None:
    """Task 6805. Only a broken row asks for a new save. A fault of the server does not."""
    async def _get(*_a: Any, **kwargs: Any) -> str:
        assert kwargs["strict"] is True
        raise error

    monkeypatch.setattr(provider.store, "get", _get)
    out = await integrations.test_integration(service=service, user=USER)
    assert out["ok"] is False and words in out["detail"]
    assert "key is saved for your organization" not in out["detail"]
    assert provider.requests == []
    assert KEY not in str(out) + "".join(capsys.readouterr())


async def test_only_a_strict_read_raises_for_a_broken_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each other caller of ``get`` still gets an empty text."""
    store = ProviderKeyStore()
    store._fernet = Fernet(Fernet.generate_key())

    async def _rows(sql: str, **_p: Any) -> list[dict[str, Any]]:
        return [{"encrypted": "bm90LWEta2V5"}]

    monkeypatch.setattr(store, "_execute", _rows)
    assert await store.get("apollo:api_key", organization_id=ORG) == ""
    with pytest.raises(StoredKeyUnreadableError):
        await store.get("apollo:api_key", organization_id=ORG, strict=True)


async def test_a_missing_master_key_never_reads_as_a_broken_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The server is at fault, so a new save would not help the admin."""
    store = ProviderKeyStore()
    monkeypatch.setattr("acb_llm.key_store.get_settings", lambda: SimpleNamespace(acb_master_key=""))
    monkeypatch.delenv("ACB_MASTER_KEY", raising=False)

    async def _rows(sql: str, **_p: Any) -> list[dict[str, Any]]:
        return [{"encrypted": "bm90LWEta2V5"}]

    monkeypatch.setattr(store, "_execute", _rows)
    with pytest.raises(RuntimeError, match="ACB_MASTER_KEY"):
        await store.get("apollo:api_key", organization_id=ORG, strict=True)
    assert await store.get("apollo:api_key", organization_id=ORG) == ""
