"""Bug 3766 (S1a): ``/integrations/test`` tells the truth for a custom API.

No checker exists for a custom API, so the old answer was "missing required env
vars", also when the org had saved each key. Spec ``api_connections.md`` §4
(the residue of API-6).

Fence (R7): these tests fail when a custom id gets the "missing env vars" text,
when the route reads a key for it, or when a built-in id costs a custom read.

Run: ``uv run pytest tests/unit/test_integrations_custom_api_test_route.py -q``.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_auth import UserContext, UserRole
from fastapi import HTTPException
from gateway.routes import integrations

USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)


@pytest.fixture()
def definitions(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The org holds one custom API, ``acme``. The list records each read."""
    reads: list[str] = []

    async def _sql(sql: str, **params: Any) -> list[dict[str, Any]]:
        reads.append(params["service_id"])
        return [{"service_id": "acme"}] if params["service_id"] == "acme" else []

    monkeypatch.setattr(integrations, "_custom_api_sql", _sql)
    return reads


async def test_a_custom_api_says_it_cannot_be_tested(
    definitions: list[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the custom path read an env or a key")

    monkeypatch.setattr(integrations, "_is_configured", _never)
    monkeypatch.setattr(integrations.os, "getenv", _never)
    out = await integrations.test_integration(service="acme", user=USER)
    assert out == {
        "service": "acme", "ok": False, "detail": integrations.CUSTOM_API_NOT_TESTABLE,
    }
    assert "cannot test a custom API yet" in out["detail"]
    assert "chat cannot use it" in out["detail"]
    assert "env var" not in out["detail"]


async def test_an_unknown_id_is_not_called_a_custom_api(definitions: list[str]) -> None:
    out = await integrations.test_integration(service="no-such-thing", user=USER)
    assert out["ok"] is False
    assert out["detail"] != integrations.CUSTOM_API_NOT_TESTABLE
    assert definitions == ["no-such-thing"]


async def test_a_built_in_id_costs_no_custom_read(
    definitions: list[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(integrations, "_is_configured", lambda *_a: False)
    out = await integrations.test_integration(service="apollo", user=USER)
    assert out["detail"] != integrations.CUSTOM_API_NOT_TESTABLE
    assert definitions == []


async def test_a_failed_read_gets_the_fixed_message(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _broken(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        raise RuntimeError("db detail sentinel")

    monkeypatch.setattr(integrations, "_custom_api_sql", _broken)
    with pytest.raises(HTTPException) as caught:
        await integrations.test_integration(service="acme", user=USER)
    assert caught.value.status_code == 500
    assert caught.value.detail == integrations.CUSTOM_API_STORE_ERROR
