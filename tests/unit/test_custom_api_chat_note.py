"""API-6 (task 3792) and API-6b (bug 3766): a custom "Add API" row says that the
chat cannot use it, for each org and with no flag.

Fence (R7): these tests fail when the note leaves a custom row, when a flag
hides it again, or when the text claims that the chat can use the row.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_auth import UserContext, UserRole
from gateway.routes import integrations

ROW = {"service_id": "acme", "label": "Acme", "env_vars": [{"key": "ACME_KEY"}]}
USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)


def test_the_note_text_says_the_chat_cannot_use_the_row() -> None:
    use = integrations.CUSTOM_ROW_CHAT_USE
    assert use["usable"] is False
    assert "cannot use" in use["note"]
    assert "MCP server" in use["note"]
    assert "template" not in use["note"]


@pytest.mark.parametrize("keys", [{}, {"acme": ["acme_key"]}])
def test_each_custom_status_row_carries_the_note(keys: dict[str, list[str]]) -> None:
    row = integrations._custom_status_row(ROW, keys)
    assert row["chat_use"] == integrations.CUSTOM_ROW_CHAT_USE
    # A copy, so a caller cannot change the note of the next row.
    assert row["chat_use"] is not integrations.CUSTOM_ROW_CHAT_USE
    # `configured` true is legal only beside `usable` false.
    assert row["configured"] is bool(keys)
    assert row["chat_use"]["usable"] is False


@pytest.mark.parametrize("flag", ["", "*"])
async def test_the_list_carries_the_note_whatever_the_flag_says(
    flag: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "api_connections_orgs", flag, raising=False)

    async def _rows(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return [dict(ROW)]

    class _NoKeys:
        async def get_by_type(self, *_a: Any, **_k: Any) -> dict[str, str]:
            return {}

    import acb_llm.key_store as key_store

    monkeypatch.setattr(integrations, "_custom_api_sql", _rows)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _NoKeys())
    result = await integrations.integration_status(agent=None, user=USER)
    custom = [r for r in result if r["is_custom"]]
    assert [r["service"] for r in custom] == ["acme"]
    assert custom[0]["chat_use"] == integrations.CUSTOM_ROW_CHAT_USE
    # A built-in row carries no note.
    assert not [r for r in result if not r["is_custom"] and "chat_use" in r]
