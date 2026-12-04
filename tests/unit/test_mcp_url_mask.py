"""The display mask of an MCP server URL (task 5154, INT-SEC-1a).

A Zoho generated MCP URL holds its key in the path
(``https://<server>.zohomcp.<dc>/mcp/<key>/message``). Before this change the
URL went in clear to ``GET /integrations/mcp``, to the error of
``POST /integrations/mcp/test`` and to the httpx INFO line of each MCP call.
``acb_common.url_mask`` is the ONE display mask, and the one rule of a key-like
URL part. The MAF error scrub (``orchestrator._maf_mcp``) reads the same rule.

Hermetic: no database and no socket. The R8 twin is
``tests/unit/test_mcp_url_masked_r8.py``. Each key below is made up.

Mutations that turn this file red (R7):

1. A mask that skips the Zoho key (a key with no digit is not key-like):
   ``test_a_zoho_key_is_masked_in_each_data_centre``.
2. A mask that keeps a query value: ``test_a_query_key_is_masked``.
3. A mask that keeps the user info: ``test_the_user_info_is_dropped``.
4. A mask that changes a URL with no key: ``test_each_catalog_url_is_unchanged``.
5. A filter that is not on the ``httpx`` logger, or that raises:
   the ``*_filter_*`` cases.
6. A second copy of the key rule in ``_maf_mcp``:
   ``test_the_maf_scrub_reads_the_one_key_rule``.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_common import url_mask
from acb_common.url_mask import MASK, key_like, mask_server_url, mask_urls_in_text

_ROOT = Path(__file__).resolve().parents[2]
_CATALOG = _ROOT / "packages" / "acb_common" / "acb_common" / "connector_list.json"

#: A made-up Zoho key with letters only, so ``key_like`` alone would miss a
#: short one. The Zoho rule masks it by its place in the path.
ZOHO_KEY = "fakezohokeyabcdefghijklmnopqrstu"
SHORT_ZOHO_KEY = "abcdef"
QUERY_KEY = "fake-query-key-9f3e2a71"
USER_PASS = "fakeuser:fakepass-4c21"


def _catalog_urls() -> list[str]:
    data = json.loads(_CATALOG.read_text(encoding="utf-8"))
    return sorted({v["url"] for row in data["mcp_catalog"] for v in row["variants"]})


# ── The mask ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("dc", ["in", "com", "eu", "com.au", "jp", "ca", "sa", "uk", "ae"])
def test_a_zoho_key_is_masked_in_each_data_centre(dc: str) -> None:
    for key in (ZOHO_KEY, SHORT_ZOHO_KEY):
        url = f"https://zoho-crm-data-operations-60065097786.zohomcp.{dc}/mcp/{key}/message"
        masked = mask_server_url(url)
        assert key not in masked
        assert masked == (
            f"https://zoho-crm-data-operations-60065097786.zohomcp.{dc}/mcp/{MASK}/message")


def test_the_zoho_projects_catalog_url_is_not_a_key() -> None:
    """``/mcp/message`` has no key segment, so it stays."""
    url = "https://projects.zohomcp.in/mcp/message"
    assert mask_server_url(url) == url


def test_a_key_like_path_segment_is_masked_on_any_host() -> None:
    url = "https://mcp.example.com/v1/abcd1234efgh/mcp"
    assert mask_server_url(url) == f"https://mcp.example.com/v1/{MASK}/mcp"
    long_word = "https://mcp.example.com/" + "k" * 20 + "/sse"
    assert mask_server_url(long_word) == f"https://mcp.example.com/{MASK}/sse"


def test_a_query_key_is_masked() -> None:
    url = f"https://mcp.example.com/mcp?api_key={QUERY_KEY}&region=eu"
    masked = mask_server_url(url)
    assert QUERY_KEY not in masked
    assert masked == f"https://mcp.example.com/mcp?api_key={MASK}&region=eu"
    # A short value under a secret name is masked too.
    assert mask_server_url("https://mcp.example.com/mcp?token=abc") == (
        f"https://mcp.example.com/mcp?token={MASK}")
    # A long value under any name is masked, as the MAF scrub holds it.
    assert mask_server_url("https://mcp.example.com/mcp?x=abcdefghij") == (
        f"https://mcp.example.com/mcp?x={MASK}")
    # A bare long part with no name is masked.
    assert mask_server_url(f"https://mcp.example.com/mcp?{QUERY_KEY}") == (
        f"https://mcp.example.com/mcp?{MASK}")


def test_a_percent_encoded_query_key_is_masked() -> None:
    url = "https://mcp.example.com/mcp?k=fake%2Dkey%2D12345678"
    assert "fake" not in mask_server_url(url)


def test_the_user_info_is_dropped() -> None:
    url = f"https://{USER_PASS}@mcp.example.com/mcp"
    masked = mask_server_url(url)
    assert "fakeuser" not in masked and "fakepass" not in masked
    assert masked == "https://mcp.example.com/mcp"


def test_a_fragment_key_is_masked() -> None:
    masked = mask_server_url(f"https://mcp.example.com/mcp#access_token={QUERY_KEY}")
    assert QUERY_KEY not in masked


def test_the_mask_never_raises() -> None:
    for bad in (None, "", 12, "http://[::1", "not a url", b"bytes"):
        out = mask_server_url(bad)
        assert isinstance(out, str)
    assert mask_server_url(None) == ""
    assert mask_server_url("") == ""
    # A URL that does not parse shows nothing of itself.
    assert mask_server_url("http://[::1/" + ZOHO_KEY) == MASK


@pytest.mark.parametrize("url", _catalog_urls())
def test_each_catalog_url_is_unchanged(url: str) -> None:
    assert mask_server_url(url) == url


def test_the_catalog_table_is_not_empty() -> None:
    urls = _catalog_urls()
    assert len(urls) >= 30
    assert any("?" in u for u in urls), "the table must hold a URL with a query"


@pytest.mark.parametrize("url", [
    "https://mcp.example.com/mcp",
    "https://one.example.com/mcp",
    "https://legacy.example.com/mcp",
    "https://mcp.example.com/sse",
    "https://mcp.neon.tech/mcp?readonly=true",
])
def test_a_url_with_no_key_is_unchanged(url: str) -> None:
    assert mask_server_url(url) == url


def test_the_text_mask_finds_each_url() -> None:
    text = (f"cannot reach https://a.zohomcp.in/mcp/{ZOHO_KEY}/message and "
            f"https://mcp.example.com/mcp?api_key={QUERY_KEY}, then stop")
    out = mask_urls_in_text(text)
    assert ZOHO_KEY not in out and QUERY_KEY not in out
    assert out.startswith("cannot reach https://a.zohomcp.in/mcp/***/message and ")
    assert out.endswith(", then stop")
    assert mask_urls_in_text("no url here") == "no url here"


# ── The one key rule ─────────────────────────────────────────────────────────


def test_the_key_rule_is_the_rule_of_the_maf_scrub() -> None:
    assert key_like("a" * 16)
    assert key_like("abcd1234")
    assert not key_like("abc123")       # too short
    assert not key_like("readonly")     # letters only, under 16
    assert not key_like("sobject-reads")


def test_the_maf_scrub_reads_the_one_key_rule() -> None:
    pytest.importorskip("agent_framework", reason="agent_framework not installed")
    from orchestrator import _maf_mcp

    assert _maf_mcp._key_like is url_mask.key_like
    assert _maf_mcp._HELD_MIN == url_mask.HELD_MIN


def test_the_maf_scrub_still_holds_a_zoho_path_key() -> None:
    """``_maf_mcp`` behaviour stays: a key-like path part is held."""
    pytest.importorskip("agent_framework", reason="agent_framework not installed")
    from orchestrator import _maf_mcp

    class _Owner:
        url = f"https://a.zohomcp.in/mcp/{ZOHO_KEY}/message?api_key={QUERY_KEY}"

    held = _maf_mcp._held_values(_Owner())
    assert ZOHO_KEY in held and QUERY_KEY in held


# ── The log filter ───────────────────────────────────────────────────────────


def _httpx_record(url: Any) -> logging.LogRecord:
    """A record in the shape of the INFO line of ``httpx._client``."""
    return logging.LogRecord(
        "httpx", logging.INFO, "httpx/_client.py", 1740,
        'HTTP Request: %s %s "%s %d %s"', ("POST", url, "HTTP/1.1", 200, "OK"), None)


def test_the_filter_masks_an_httpx_url_object() -> None:
    record = _httpx_record(httpx.URL(f"https://a.zohomcp.in/mcp/{ZOHO_KEY}/message"))
    assert url_mask.ServerUrlMaskFilter().filter(record) is True
    message = record.getMessage()
    assert ZOHO_KEY not in message
    assert message == 'HTTP Request: POST https://a.zohomcp.in/mcp/***/message "HTTP/1.1 200 OK"'


def test_the_filter_masks_a_string_message() -> None:
    record = logging.LogRecord(
        "httpx", logging.INFO, "x.py", 1,
        f"GET https://{USER_PASS}@mcp.example.com/mcp?api_key={QUERY_KEY}", None, None)
    url_mask.ServerUrlMaskFilter().filter(record)
    message = record.getMessage()
    assert QUERY_KEY not in message and "fakepass" not in message


def test_the_filter_never_raises() -> None:
    class _Bad:
        def __str__(self) -> str:
            raise RuntimeError("no text")

    record = _httpx_record(_Bad())
    assert url_mask.ServerUrlMaskFilter().filter(record) is True
    record = logging.LogRecord("httpx", logging.INFO, "x.py", 1, 12345, ({"a": 1},), None)
    assert url_mask.ServerUrlMaskFilter().filter(record) is True


def test_the_filter_sits_on_the_httpx_logger_once() -> None:
    from gateway import outbound_guard  # noqa: F401 - its import installs the filter

    url_mask.install_url_mask_filter()
    url_mask.install_url_mask_filter()
    marks = [f for f in logging.getLogger("httpx").filters
             if getattr(f, "server_url_mask", False)]
    assert len(marks) == 1


def test_configure_logging_installs_the_filter(monkeypatch) -> None:
    from acb_common import _log

    target = logging.getLogger("httpx")
    kept = list(target.filters)
    for f in kept:
        target.removeFilter(f)
    monkeypatch.setattr(_log.logging, "basicConfig", lambda **_: None)
    monkeypatch.setattr(_log.structlog, "configure", lambda **_: None)
    try:
        _log.configure_logging("INFO")
        assert any(getattr(f, "server_url_mask", False) for f in target.filters)
    finally:
        for f in list(target.filters):
            target.removeFilter(f)
        for f in kept:
            target.addFilter(f)


async def test_a_real_httpx_call_logs_no_key_and_sends_the_full_url(caplog) -> None:
    """A real httpx request to a mock transport. The server gets the full
    URL, and the INFO line holds the masked URL only."""
    url_mask.install_url_mask_filter()
    full = f"https://a.zohomcp.in/mcp/{ZOHO_KEY}/message?api_key={QUERY_KEY}"
    seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={})

    with caplog.at_level(logging.INFO, logger="httpx"):
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            await client.post(full, json={})
    assert seen == [full], "the outbound call must get the full URL"
    lines = [r.getMessage() for r in caplog.records if r.name == "httpx"]
    assert lines, "httpx logged no line, so this proves nothing"
    text = "\n".join(lines) + "\n".join(str(r.__dict__) for r in caplog.records)
    assert ZOHO_KEY not in text and QUERY_KEY not in text
