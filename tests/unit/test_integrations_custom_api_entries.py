"""Bug 3766 (S1f): an ``env_vars`` entry with no key name hides no custom API.

``_custom_status_row`` raised ``KeyError`` on such an entry. The status route
caught the error, so EVERY custom row of the organization left the list.

Fence (R7): these tests fail when the save takes an entry with no key name,
when discover returns one, when one bad stored entry removes a row from the
status list, or when the discover prompt drops the rule for a public API.

Run: ``uv run pytest tests/unit/test_integrations_custom_api_entries.py -q``.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole
from fastapi import HTTPException
from gateway.routes import integrations

USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)
GOOD = {"key": "ACME_API_KEY", "label": "API Key", "sensitive": True}

BAD_ENTRIES: list[dict[str, Any]] = [
    {},
    {"label": "API Key"},
    {"key": None},
    {"key": ""},
    {"key": "   "},
    {"key": 7},
]


@pytest.fixture()
def saved(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    async def _sql(sql: str, **params: Any) -> list[dict[str, Any]]:
        if sql.strip().upper().startswith("INSERT"):
            rows.append(params)
        return []

    monkeypatch.setattr(integrations, "_custom_api_sql", _sql)
    return rows


@pytest.mark.parametrize("entry", BAD_ENTRIES)
async def test_the_save_refuses_an_entry_with_no_key_name(
    entry: dict[str, Any], saved: list[dict[str, Any]],
) -> None:
    req = integrations.CustomApiDef(service_id="acme", label="Acme", env_vars=[GOOD, entry])
    with pytest.raises(HTTPException) as caught:
        await integrations.create_custom_api(req, user=USER)
    assert caught.value.status_code == 400
    assert caught.value.detail == integrations.CUSTOM_API_ENTRY_WITHOUT_KEY
    assert "key name" in caught.value.detail
    assert "remove the entry" in caught.value.detail
    assert saved == []


def test_discover_drops_an_entry_with_no_key_name() -> None:
    answer = [
        {"service_id": "mixed", "label": "Mixed", "env_vars": [*BAD_ENTRIES, "junk", GOOD]},
        # No good entry is left. The item must not turn into a public API.
        {"service_id": "broken", "label": "Broken", "env_vars": [{"label": "Token"}]},
        {"service_id": "public", "label": "Public", "env_vars": []},
    ]
    found = integrations._discovered_definitions(json.dumps(answer))
    assert [d["service_id"] for d in found] == ["mixed", "public"]
    assert found[0]["env_vars"] == [GOOD]
    assert found[1]["env_vars"] == []


async def test_a_bad_stored_entry_removes_no_row_from_the_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"service_id": "mixed", "label": "Mixed", "env_vars": [{"label": "x"}, "junk", GOOD]},
        {"service_id": "broken", "label": "Broken", "env_vars": [*BAD_ENTRIES]},
        {"service_id": "no-list", "label": "No list", "env_vars": 7},
        {"service_id": "fine", "label": "Fine", "env_vars": [GOOD]},
    ]

    async def _sql(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return rows

    async def _get_by_type(*_a: Any, **_k: Any) -> dict[str, str]:
        return {}

    import acb_llm.key_store as key_store

    monkeypatch.delenv("ACME_API_KEY", raising=False)
    monkeypatch.setattr(integrations, "_custom_api_sql", _sql)
    monkeypatch.setattr(
        key_store, "get_key_store", lambda: SimpleNamespace(get_by_type=_get_by_type))
    result = await integrations.integration_status(agent=None, user=USER)
    custom = {r["service"]: r for r in result if r["is_custom"]}
    assert list(custom) == ["mixed", "broken", "no-list", "fine"]
    assert custom["mixed"]["env_vars"] == [GOOD]
    assert custom["mixed"]["missing_keys"] == ["ACME_API_KEY"]
    # A row whose entries are all bad is not a public API, so it is not set up.
    for service in ("broken", "no-list"):
        assert custom[service]["configured"] is False
        assert custom[service]["env_vars"] == []
        assert custom[service]["missing_keys"] == []


#: Stored values that cannot go in a set or cannot be walked (finding F2).
BAD_STORED = [
    [{"key": ["l"]}],
    [{"key": {"a": 1}}],
    [{"label": "x"}, "junk", None],
    7,
    True,
]


@pytest.mark.parametrize("stored", BAD_STORED)
async def test_a_bad_stored_row_stops_no_later_save(
    stored: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A TypeError here made every later create answer a raw 500."""
    rows = [
        {"service_id": "bad", "env_vars": stored},
        {"service_id": "fine", "env_vars": [GOOD]},
    ]
    inserts: list[str] = []

    async def _sql(sql: str, **params: Any) -> list[dict[str, Any]]:
        if sql.strip().upper().startswith("INSERT"):
            inserts.append(params["service_id"])
            return []
        return rows

    monkeypatch.setattr(integrations, "_custom_api_sql", _sql)
    new = integrations.CustomApiDef(
        service_id="globex", label="Globex", env_vars=[{"key": "GLOBEX_API_KEY"}])
    assert (await integrations.create_custom_api(new, user=USER))["ok"] is True
    assert inserts == ["globex"]
    # A good entry of another row still counts.
    clash = integrations.CustomApiDef(service_id="two", label="Two", env_vars=[GOOD])
    with pytest.raises(HTTPException) as caught:
        await integrations.create_custom_api(clash, user=USER)
    assert caught.value.status_code == 409
    # The configure check reads the same rows.
    assert await integrations._custom_key_services() == {"ACME_API_KEY": "fine"}


async def test_the_prompt_asks_for_an_empty_list_for_a_public_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import acb_llm.client as llm_client

    prompts: list[str] = []

    async def _complete(**kwargs: Any) -> str:
        prompts.append(kwargs["messages"][0]["content"])
        return json.dumps([{"service_id": "public", "label": "Public", "env_vars": []}])

    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.setattr(
        integrations, "get_settings", lambda: SimpleNamespace(serpapi_api_key=""))
    monkeypatch.setattr(llm_client, "complete", _complete)
    await integrations.discover_api(integrations.DiscoverRequest(query="public"), user=USER)
    assert "env_vars: use [] for a public API that needs no key" in prompts[0]
