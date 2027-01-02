"""POST /integrations/discover asks the Console, never a vendor. Task 3007.

Owner report, 2026-11-12. Integrations → Add API → AI Discovery, query
"salesforce", showed the member this in a red box::

    Gateway 500: {"detail":"Discovery failed: litellm.AuthenticationError:
    AnthropicException - ... x-api-key header is required ..."}

``discover_api`` called ``litellm.acompletion`` directly over four hard-coded
models. The tenant plane holds no provider key (owner rule, 2026-11-08), so
all four failed, and the last vendor error went to the member word for word.

The fix sends the call through ``acb_llm.client.complete``, the seam that
goes to the Console when routing is on. This file proves three things:

* the route calls ``complete`` with a tier and the ``structured`` job,
* it reads the answer in each shape that the model gives,
* a failure shows plain copy, and the vendor text stays in the log.

``test_no_direct_ai_vendor_calls.py`` is the fence that keeps ``litellm``
out of ``integrations.py``.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import acb_llm.client as llm_client
import pytest
from acb_auth import UserContext, UserRole
from fastapi import HTTPException
from gateway.routes import integrations

USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)

_SALESFORCE = {
    "service_id": "salesforce",
    "label": "Salesforce",
    "category": "crm",
    "description": "CRM records.",
    "domain": "salesforce.com",
    "setup_url": "https://help.salesforce.com/",
    "docs_url": "https://developer.salesforce.com/docs",
    "instructions": "1. Make a connected app.",
    "env_vars": [{"key": "SALESFORCE_TOKEN", "label": "Token", "sensitive": True}],
}


@pytest.fixture(autouse=True)
def _no_web_search(monkeypatch: pytest.MonkeyPatch) -> None:
    # The SerpAPI step is optional. Without a key it does not run, so the
    # test makes no network call.
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.setattr(
        integrations, "get_settings", lambda: SimpleNamespace(serpapi_api_key=""),
    )


def _answer(text: str | Exception) -> tuple[list[dict[str, Any]], Any]:
    calls: list[dict[str, Any]] = []

    async def fake_complete(**kwargs: Any) -> str:
        calls.append(kwargs)
        if isinstance(text, Exception):
            raise text
        return text

    return calls, fake_complete


async def _discover(monkeypatch: pytest.MonkeyPatch, text: str | Exception) -> Any:
    calls, fake = _answer(text)
    monkeypatch.setattr(llm_client, "complete", fake)
    out = await integrations.discover_api(
        integrations.DiscoverRequest(query="salesforce"), user=USER,
    )
    return calls, out


async def test_the_route_asks_the_console_seam_with_a_tier(monkeypatch):
    calls, out = await _discover(monkeypatch, json.dumps([_SALESFORCE]))
    assert len(calls) == 1
    assert calls[0]["tier"] == llm_client.LLMTier.TIER_2
    assert calls[0]["job"] == "structured"
    # The TIER travels, never a model name. The Console picks the model.
    assert "model" not in calls[0]
    assert "salesforce" in calls[0]["messages"][0]["content"]
    assert out["ok"] is True
    assert [r["service_id"] for r in out["results"]] == ["salesforce"]
    assert "model" not in out


@pytest.mark.parametrize("text", [
    json.dumps([_SALESFORCE]),
    json.dumps(_SALESFORCE),  # one object, not an array
    "```json\n" + json.dumps([_SALESFORCE]) + "\n```",  # a markdown fence
])
async def test_each_answer_shape_reads(monkeypatch, text):
    _calls, out = await _discover(monkeypatch, text)
    assert [r["label"] for r in out["results"]] == ["Salesforce"]


async def test_an_item_without_its_fields_is_dropped(monkeypatch):
    partial = {"service_id": "x", "label": "X"}  # no env_vars
    _calls, out = await _discover(monkeypatch, json.dumps([partial, _SALESFORCE, "junk"]))
    assert [r["service_id"] for r in out["results"]] == ["salesforce"]


async def test_a_console_failure_hides_the_vendor_text(monkeypatch):
    vendor = RuntimeError(
        'litellm.AuthenticationError: AnthropicException - '
        '{"type":"error","error":{"message":"x-api-key header is required"}}'
    )
    with pytest.raises(HTTPException) as caught:
        await _discover(monkeypatch, vendor)
    assert caught.value.status_code == 502
    detail = caught.value.detail
    assert "x-api-key" not in detail
    assert "litellm" not in detail
    assert "Anthropic" not in detail
    assert detail.startswith("AI discovery could not reach the AI model")
    assert "Reference: " in detail


async def test_a_public_api_with_no_key_is_kept(monkeypatch):
    # Bug 3766 (S1b): an empty list means "no key needed". Discover used to
    # drop the item, and then answered 502 for a public API.
    public = {**_SALESFORCE, "service_id": "open-meteo", "label": "Open-Meteo", "env_vars": []}
    _calls, out = await _discover(monkeypatch, json.dumps([public]))
    assert [r["service_id"] for r in out["results"]] == ["open-meteo"]
    assert out["results"][0]["env_vars"] == []


@pytest.mark.parametrize("env_vars", [None, "", "SOME_KEY", {}])
async def test_an_item_whose_env_vars_is_no_list_is_dropped(monkeypatch, env_vars):
    bad = {**_SALESFORCE, "service_id": "bad", "env_vars": env_vars}
    _calls, out = await _discover(monkeypatch, json.dumps([bad, _SALESFORCE]))
    assert [r["service_id"] for r in out["results"]] == ["salesforce"]


def test_a_saved_public_api_reads_as_set_up_and_never_as_usable():
    row = integrations._custom_status_row(
        {"service_id": "open-meteo", "label": "Open-Meteo", "env_vars": []}, {},
    )
    assert row["configured"] is True
    assert row["missing_keys"] == []
    assert row["storage"] == "none"
    assert row["chat_use"]["usable"] is False


@pytest.mark.parametrize("text", ["", "I cannot help with that.", "[]", "{}"])
async def test_an_unreadable_answer_says_so_plainly(monkeypatch, text):
    with pytest.raises(HTTPException) as caught:
        await _discover(monkeypatch, text)
    assert caught.value.status_code == 502
    assert caught.value.detail.startswith("AI discovery could not make an API list")


async def test_an_empty_query_never_calls_the_model(monkeypatch):
    calls, fake = _answer("[]")
    monkeypatch.setattr(llm_client, "complete", fake)
    with pytest.raises(HTTPException) as caught:
        await integrations.discover_api(integrations.DiscoverRequest(query="  "), user=USER)
    assert caught.value.status_code == 400
    assert calls == []


# ── Task 7128: discovery offers no key that the save refuses ────────────────

_ODOO = {
    **_SALESFORCE, "service_id": "odoo", "label": "Odoo", "domain": "odoo.com",
    "env_vars": [
        {"key": "ODOO_URL", "label": "Odoo address", "sensitive": False},
        {"key": "ODOO_API_KEY", "label": "API key", "sensitive": True},
        {"key": "odoo_host", "label": "", "sensitive": False},
        {"key": "ODOO\nKEY", "label": "Broken", "sensitive": True},
    ],
}


async def test_each_returned_key_passes_the_rule_of_the_save(monkeypatch):
    _calls, out = await _discover(monkeypatch, json.dumps([_ODOO, _SALESFORCE]))
    odoo, salesforce = out["results"]
    assert [v["key"] for v in odoo["env_vars"]] == ["ODOO_API_KEY"]
    assert odoo["not_saved"] == ["Odoo address", "odoo_host", "Broken"]
    assert "not_saved" not in salesforce
    integrations._refuse_unsafe_env_writes(
        [(v["key"], "") for r in out["results"] for v in r["env_vars"]],
    )


async def test_a_definition_from_discovery_saves_as_it_is(monkeypatch):
    writes: list[dict[str, Any]] = []

    async def fake_sql(sql: str, **params: Any) -> list[dict[str, Any]]:
        if "INSERT" in sql:
            writes.append(params)
        return []

    monkeypatch.setattr(integrations, "_custom_api_sql", fake_sql)
    _calls, out = await _discover(monkeypatch, json.dumps([_ODOO]))
    saved = await integrations.create_custom_api(
        integrations.CustomApiDef(**out["results"][0]), user=USER,
    )
    assert saved == {"ok": True, "service_id": "odoo"}
    assert [v["key"] for v in json.loads(writes[0]["env_vars"])] == ["ODOO_API_KEY"]


@pytest.mark.parametrize("key", ["ODOO_URL", "OPENAI_API_KEY", "GOOGLE_SHEETS_SA_JSON_PATH"])
async def test_a_service_with_no_key_that_can_save_is_told_so(monkeypatch, key):
    only = {**_ODOO, "env_vars": [{"key": key, "label": "Value", "sensitive": True}]}
    with pytest.raises(HTTPException) as caught:
        await _discover(monkeypatch, json.dumps([only]))
    assert caught.value.status_code == 422
    assert caught.value.detail == integrations.DISCOVER_NONE_CAN_SAVE
    # The cause differs, so the text names none.
    assert "address" not in caught.value.detail
    # It does not read as a public API, and the answer names what it left out.
    _calls, out = await _discover(monkeypatch, json.dumps([only, _SALESFORCE]))
    assert [r["service_id"] for r in out["results"]] == ["salesforce"]
    assert out["left_out"] == ["Odoo"]


async def test_the_prompt_asks_for_the_address_and_shows_only_keys_that_save(monkeypatch):
    """The window can name an address only when the model lists it."""
    calls, _out = await _discover(monkeypatch, json.dumps([_SALESFORCE]))
    prompt = calls[0]["messages"][0]["content"]
    assert "also the address of the customer's own server" in prompt
    [line] = [x for x in prompt.splitlines() if x.startswith("- env var keys:")]
    examples = line.split("e.g. ")[1].split(", ")
    assert len(examples) == 2
    assert all(integrations._can_save_key(k) for k in examples), examples


async def test_a_not_saved_list_of_the_model_never_passes(monkeypatch):
    _calls, out = await _discover(
        monkeypatch, json.dumps([{**_SALESFORCE, "not_saved": ["words of the model"]}]))
    assert "not_saved" not in out["results"][0]


async def test_the_answer_says_that_the_chat_does_not_use_a_saved_api(monkeypatch):
    _calls, out = await _discover(monkeypatch, json.dumps([_SALESFORCE]))
    assert out["chat_use"] == integrations.CUSTOM_ROW_CHAT_USE
    assert out["chat_use"]["usable"] is False
