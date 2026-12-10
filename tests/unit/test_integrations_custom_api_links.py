"""Bug 3766 (S1c): a link that a model wrote does not reach the console unchecked.

``POST /integrations/custom`` saved ``setup_url``, ``docs_url`` and ``domain``
as sent. The console puts the URLs in ``href`` and the domain in logo URLs.

Fence (R7): these tests fail when the save takes a URL that is not https, or a
domain that is not a bare host, and when discover returns a value that the save
refuses.

Run: ``uv run pytest tests/unit/test_integrations_custom_api_links.py -q``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from acb_auth import UserContext, UserRole
from fastapi import HTTPException
from gateway.routes import integrations

USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)

BAD_URLS = [
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    "java\tscript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "http://example.test/keys",
    "//example.test/keys",
    "example.test/keys",
    "https://",
    "https:///keys",
    "https://exa mple.test/",
    "https://example.test\\@other.test/",
    "https://[bad/",
    # User information hides the real host (verifier finding F1).
    "https://good.com@evil.com/",
    "https://user:password@evil.com/",
    "https://user@evil.com",
    "https://:password@evil.com/",
    "https://@evil.com/",
    "https://good.com%40evil.com/",
    "https://evil%2ecom/",
    "https://\u0435xample.test/",  # a Cyrillic letter that looks like "e"
    "https://good.com\uff20evil.com/",  # a full-width "@"
    "https://exam\x00ple.test/",
    "https://exam\u200bple.test/",
]

BAD_DOMAINS = [
    "https://notion.so",
    "notion.so/path",
    "notion.so:443",
    "notion.so?x=1",
    "notion.so&sz=1",
    "user@notion.so",
    "notion .so",
    "-notion.so",
    "notion..so",
    "javascript:alert(1)",
    "a" * 64 + ".so",
    ".".join(["a" * 60] * 5),
]


@pytest.fixture()
def saved(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Each row that the route writes. No database."""
    rows: list[dict[str, Any]] = []

    async def _sql(sql: str, **params: Any) -> list[dict[str, Any]]:
        if sql.strip().upper().startswith("INSERT"):
            rows.append(params)
        return []

    monkeypatch.setattr(integrations, "_custom_api_sql", _sql)
    return rows


async def _save(**fields: str) -> dict[str, Any]:
    req = integrations.CustomApiDef(service_id="acme", label="Acme", **fields)
    return await integrations.create_custom_api(req, user=USER)


@pytest.mark.parametrize("field", ["setup_url", "docs_url"])
@pytest.mark.parametrize("value", BAD_URLS)
async def test_a_url_that_is_not_https_is_400(
    field: str, value: str, saved: list[dict[str, Any]],
) -> None:
    with pytest.raises(HTTPException) as caught:
        await _save(**{field: value})
    assert caught.value.status_code == 400
    assert "https://" in caught.value.detail
    assert "leave the field empty" in caught.value.detail
    assert saved == []


@pytest.mark.parametrize("value", BAD_DOMAINS)
async def test_a_domain_that_is_not_a_bare_host_is_400(
    value: str, saved: list[dict[str, Any]],
) -> None:
    with pytest.raises(HTTPException) as caught:
        await _save(domain=value)
    assert caught.value.status_code == 400
    assert "host name only" in caught.value.detail
    assert saved == []


@pytest.mark.parametrize("fields", [
    {},
    {"setup_url": "", "docs_url": "", "domain": ""},
    {"setup_url": "   ", "domain": " "},
    {
        "setup_url": "https://help.salesforce.com/",
        "docs_url": "HTTPS://developer.notion.com:443/docs?a=1#keys",
        "domain": "sheets.google.com",
    },
    {"domain": "notion.so"},
    {"domain": "xn--bcher-kva.example"},
])
async def test_a_legal_or_empty_value_is_saved(
    fields: dict[str, str], saved: list[dict[str, Any]],
) -> None:
    assert (await _save(**fields))["ok"] is True
    assert len(saved) == 1
    for field in ("setup_url", "docs_url", "domain"):
        assert saved[0][field] == fields.get(field, "").strip()


@pytest.mark.parametrize("value", BAD_URLS)
def test_discover_empties_each_url_that_the_save_refuses(value: str) -> None:
    answer = [{"service_id": "x", "label": "X", "env_vars": [],
               "setup_url": value, "docs_url": value}]
    found = integrations._discovered_definitions(json.dumps(answer))
    assert (found[0]["setup_url"], found[0]["docs_url"]) == ("", "")


@pytest.mark.parametrize("value", [
    "https://example.test/search?q=a%20b#x@y",
    "https://example.test/@team/keys",
    "https://[2001:db8::1]:8443/keys",
])
async def test_a_percent_or_an_at_sign_after_the_host_is_legal(
    value: str, saved: list[dict[str, Any]],
) -> None:
    assert (await _save(setup_url=value))["ok"] is True
    assert saved[0]["setup_url"] == value


async def test_each_discovered_definition_saves(saved: list[dict[str, Any]]) -> None:
    """A model answer with empty, null or bad links still saves. The bad value
    goes, and a good one stays."""
    base = {"label": "X", "env_vars": []}
    answer = [
        {**base, "service_id": "empty", "setup_url": "", "docs_url": "", "domain": ""},
        {**base, "service_id": "nulls", "setup_url": None, "docs_url": None, "domain": None},
        {**base, "service_id": "bad", "setup_url": "javascript:alert(1)",
         "docs_url": "http://x.test/", "domain": "https://x.test/"},
        {**base, "service_id": "good", "setup_url": " https://x.test/keys ",
         "docs_url": "https://x.test/docs", "domain": "x.test"},
        {**base, "service_id": "absent"},
    ]
    found = integrations._discovered_definitions(json.dumps(answer))
    assert [d["service_id"] for d in found] == ["empty", "nulls", "bad", "good", "absent"]
    for item in found[:3]:
        assert (item["setup_url"], item["docs_url"], item["domain"]) == ("", "", "")
    assert found[3]["setup_url"] == "https://x.test/keys"
    assert found[3]["domain"] == "x.test"
    assert "domain" not in found[4]
    for item in found:
        await integrations.create_custom_api(integrations.CustomApiDef(**item), user=USER)
    assert len(saved) == 5
