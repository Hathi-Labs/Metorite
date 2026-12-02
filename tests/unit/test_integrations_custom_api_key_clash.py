"""Bug 3766 (S1e): two custom APIs cannot declare one key name.

The oldest definition owns a key name (``_custom_key_services``). So the key of
a second API went into the slot of the first one. The save now answers 409.
The R8 case, with two organizations on a real database, is in
``test_integrations_custom_api_r8.py``.

Fence (R7): these tests fail when the save takes a key of another definition,
or when a save of the same definition again is refused.

Run: ``uv run pytest tests/unit/test_integrations_custom_api_key_clash.py -q``.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_auth import UserContext, UserRole
from fastapi import HTTPException
from gateway.routes import integrations

USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)


def _row(service_id: str, *keys: str) -> dict[str, Any]:
    return {"service_id": service_id, "env_vars": [{"key": k} for k in keys]}


@pytest.fixture()
def table(monkeypatch: pytest.MonkeyPatch) -> tuple[list[dict[str, Any]], list[str]]:
    """The definitions of the org, and each service id that the route writes."""
    rows: list[dict[str, Any]] = [_row("acme", "ACME_TOKEN", "ACME_TEAM_TOKEN")]
    inserts: list[str] = []

    async def _sql(sql: str, **params: Any) -> list[dict[str, Any]]:
        if sql.strip().upper().startswith("INSERT"):
            inserts.append(params["service_id"])
            return []
        return list(rows)

    monkeypatch.setattr(integrations, "_custom_api_sql", _sql)
    return rows, inserts


async def _save(service_id: str, *keys: str) -> dict[str, Any]:
    req = integrations.CustomApiDef(
        service_id=service_id, label=service_id,
        env_vars=[{"key": k, "label": k} for k in keys],
    )
    return await integrations.create_custom_api(req, user=USER)


async def test_a_key_of_another_definition_is_409(table) -> None:
    _rows, inserts = table
    with pytest.raises(HTTPException) as caught:
        await _save("globex", "GLOBEX_TOKEN", "ACME_TEAM_TOKEN")
    assert caught.value.status_code == 409
    assert "ACME_TEAM_TOKEN" in caught.value.detail
    assert "'acme'" in caught.value.detail
    assert "Use another key name" in caught.value.detail
    assert inserts == []


async def test_the_same_definition_saves_again(table) -> None:
    _rows, inserts = table
    assert (await _save("acme", "ACME_TOKEN", "ACME_TEAM_TOKEN"))["ok"] is True
    assert inserts == ["acme"]


async def test_a_new_key_and_no_key_both_save(table) -> None:
    _rows, inserts = table
    assert (await _save("globex", "GLOBEX_TOKEN"))["ok"] is True
    assert (await _save("public"))["ok"] is True
    assert inserts == ["globex", "public"]


async def test_a_row_with_a_built_in_id_owns_no_key(table) -> None:
    rows, inserts = table
    rows.append(_row("github", "OLD_TOKEN"))
    assert (await _save("globex", "OLD_TOKEN"))["ok"] is True
    assert inserts == ["globex"]


async def test_a_failed_read_saves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[str] = []

    async def _broken(sql: str, **_: Any) -> list[dict[str, Any]]:
        statements.append(sql)
        raise RuntimeError("db detail sentinel")

    monkeypatch.setattr(integrations, "_custom_api_sql", _broken)
    with pytest.raises(HTTPException) as caught:
        await _save("globex", "GLOBEX_TOKEN")
    assert caught.value.status_code == 500
    assert caught.value.detail == integrations.CUSTOM_API_STORE_ERROR
    assert not [s for s in statements if s.strip().upper().startswith("INSERT")]
