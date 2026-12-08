"""Task 4637: the Meta verify handshake takes the platform token only.

The old fallback read ``wa_accounts.webhook_verify_token`` on a session with
no tenant bound. Under FORCE ROW LEVEL SECURITY it saw no row, so it never
matched. The fallback is removed. Fence: the handshake never opens a database
session, so a per-account token cannot pass it.
"""

from __future__ import annotations

import pytest
from starlette.requests import Request

from gateway.routes.whatsapp.transport import webhook


def _request(**query: str) -> Request:
    qs = "&".join(f"{k.replace('_', '.', 1)}={v}" for k, v in query.items())
    return Request({"type": "http", "method": "GET", "path": "/whatsapp/webhook",
                    "query_string": qs.encode(), "headers": []})


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    async def boom():
        raise AssertionError("the verify handshake must not open a database session")

    monkeypatch.setattr(webhook, "_get_db", boom)


async def test_platform_token_echoes_the_challenge(monkeypatch) -> None:
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "platform-token")
    r = await webhook.verify_webhook(_request(
        hub_mode="subscribe", hub_verify_token="platform-token", hub_challenge="1234"))
    assert r.status_code == 200
    assert r.body == b"1234"


async def test_a_stored_account_token_does_not_pass(monkeypatch) -> None:
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "platform-token")
    r = await webhook.verify_webhook(_request(
        hub_mode="subscribe", hub_verify_token="account-token", hub_challenge="1234"))
    assert r.status_code == 403


async def test_an_unset_platform_token_fails_closed(monkeypatch) -> None:
    monkeypatch.delenv("WHATSAPP_VERIFY_TOKEN", raising=False)
    r = await webhook.verify_webhook(_request(
        hub_mode="subscribe", hub_verify_token="", hub_challenge="1234"))
    assert r.status_code == 403


async def test_a_wrong_mode_is_refused(monkeypatch) -> None:
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "platform-token")
    r = await webhook.verify_webhook(_request(
        hub_mode="unsubscribe", hub_verify_token="platform-token", hub_challenge="1234"))
    assert r.status_code == 403


async def test_a_non_ascii_token_is_refused_not_a_500(monkeypatch) -> None:
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "platform-token")
    r = await webhook.verify_webhook(_request(
        hub_mode="subscribe", hub_verify_token="%C3%A9", hub_challenge="1234"))
    assert r.status_code == 403
