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
7. A filter that is not on each root handler, or that skips the exception
   text: ``test_a_root_handler_masks_an_mcp_library_exception`` (review P2).
8. A whole-URL argument that goes through the text rule, so a quote ends it:
   ``test_a_whole_url_arg_with_a_quote_is_masked_whole`` (review P3).
9. A query rule that shows a secret in clear: a secret word that must be a
   whole part of the name, a value of 8 or more characters that stays under a
   name off the allow list, or a key-like value under an allowed name:
   ``test_a_secret_query_value_is_masked`` (review round 3). A name check
   that strips ``[...]`` first, or a long value of letters only or digits
   only that stays under an allowed name: the same test (review round 4). A
   long value under an allowed name that stays with a mark such as ``;``:
   ``test_a_plain_name_masks_a_value_with_another_mark`` (review round 5). A
   mask that hides a plain value under an allowed name:
   ``test_a_plain_query_value_is_unchanged``.
10. A Zoho rule that needs ``/mcp/`` first and a segment after the key, or
    that masks only the first segment after ``mcp``:
    ``test_the_zoho_rule_reads_each_mcp_segment`` (review G2, round 3).
11. A ``holds_mask`` that misses a masked place:
    ``test_holds_mask_finds_each_masked_place`` (review G6).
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
    return sorted({v["url"] for row in data["mcp_catalog"] for v in row["variants"] if v["url"]})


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


@pytest.mark.parametrize(("url", "masked"), [
    # The key is the last segment.
    (f"https://a.zohomcp.in/mcp/{SHORT_ZOHO_KEY}", f"https://a.zohomcp.in/mcp/{MASK}"),
    # ``mcp`` is not the first segment.
    (f"https://a.zohomcp.in/v1/mcp/{SHORT_ZOHO_KEY}/message",
     f"https://a.zohomcp.in/v1/mcp/{MASK}/message"),
    # Any case, and a trailing dot on the host.
    (f"https://A.ZohoMCP.IN./MCP/{SHORT_ZOHO_KEY}/message",
     f"https://A.ZohoMCP.IN./MCP/{MASK}/message"),
    # Empty segments do not count.
    (f"https://a.zohomcp.in//mcp//{SHORT_ZOHO_KEY}//message",
     f"https://a.zohomcp.in//mcp//{MASK}//message"),
    # A key after an endpoint word: ``mcp`` after ``mcp`` is not a key.
    (f"https://a.zohomcp.in/mcp/mcp/{SHORT_ZOHO_KEY}",
     f"https://a.zohomcp.in/mcp/mcp/{MASK}"),
    # An endpoint word after ``mcp`` is not a key.
    ("https://a.zohomcp.in/mcp/message", "https://a.zohomcp.in/mcp/message"),
    ("https://a.zohomcp.in/mcp/sse", "https://a.zohomcp.in/mcp/sse"),
    ("https://a.zohomcp.in/mcp/stream", "https://a.zohomcp.in/mcp/stream"),
    ("https://a.zohomcp.in/MCP/Message", "https://a.zohomcp.in/MCP/Message"),
    ("https://a.zohomcp.in/mcp", "https://a.zohomcp.in/mcp"),
    # Each segment after the first ``mcp`` that is not an endpoint word.
    (f"https://a.zohomcp.in/mcp/sse/{SHORT_ZOHO_KEY}",
     f"https://a.zohomcp.in/mcp/sse/{MASK}"),
    (f"https://a.zohomcp.in/mcp/message/{SHORT_ZOHO_KEY}/sse",
     f"https://a.zohomcp.in/mcp/message/{MASK}/sse"),
    (f"https://a.zohomcp.in/mcp/{SHORT_ZOHO_KEY}/extra/message",
     f"https://a.zohomcp.in/mcp/{MASK}/{MASK}/message"),
    # A segment before the first ``mcp`` is not a Zoho key.
    ("https://a.zohomcp.in/v1/mcp/sse", "https://a.zohomcp.in/v1/mcp/sse"),
    # Not a Zoho host: a short word after ``mcp`` stays.
    (f"https://a.example.com/mcp/{SHORT_ZOHO_KEY}", f"https://a.example.com/mcp/{SHORT_ZOHO_KEY}"),
])
def test_the_zoho_rule_reads_each_mcp_segment(url: str, masked: str) -> None:
    """Review G2: the segment after ANY ``mcp`` segment on a Zoho host."""
    assert mask_server_url(url) == masked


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
    # A key-like value under any name is masked.
    assert mask_server_url("https://mcp.example.com/mcp?x=abcd1234") == (
        f"https://mcp.example.com/mcp?x={MASK}")
    # A value of 8 or more characters under a name off the allow list is
    # masked, as the MAF scrub holds it (review round 3).
    assert mask_server_url("https://mcp.example.com/mcp?x=abcdefghij") == (
        f"https://mcp.example.com/mcp?x={MASK}")
    # A short value under a plain name stays.
    assert mask_server_url("https://mcp.example.com/mcp?x=abc") == (
        "https://mcp.example.com/mcp?x=abc")
    # A bare long part with no name is masked.
    assert mask_server_url(f"https://mcp.example.com/mcp?{QUERY_KEY}") == (
        f"https://mcp.example.com/mcp?{MASK}")


@pytest.mark.parametrize("query", [
    "version=2025-03-26",
    "transport=streamable-http",
    "format=json",
    "read_only=true",
    "readonly=true",
    "Version=2025-03-26",
    "api-version=2025-03-26",
    "monitor=on&region=eu",
    "lang=en&locale=en-GB&page=2&limit=50",
    # Review round 4: a long value with a mark that is not a letter or a digit.
    "mode=read_write",
    "version=2025.03.26",
])
def test_a_plain_query_value_is_unchanged(query: str) -> None:
    """An allowed plain name shows a value that is not key-like. A short value
    under any other name that holds no secret word stays too."""
    url = f"https://mcp.example.com/mcp?{query}"
    assert mask_server_url(url) == url


@pytest.mark.parametrize("query", ["design=x", "author=jane", "unicode=yes"])
def test_a_secret_word_inside_a_name_masks_the_value(query: str) -> None:
    """Review round 3: protection wins over display. A secret word matches
    inside a name (``design`` holds ``sig``, ``author`` holds ``auth`` and
    ``unicode`` holds ``code``), so these keyless values are masked. That is
    cosmetic, because a save of the mask keeps the stored URL."""
    name = query.partition("=")[0]
    assert mask_server_url(f"https://mcp.example.com/mcp?{query}") == (
        f"https://mcp.example.com/mcp?{name}={MASK}")


@pytest.mark.parametrize(("query", "masked"), [
    ("api_key=abc12345", f"api_key={MASK}"),
    ("x-api-key=shortk", f"x-api-key={MASK}"),
    ("X-Api-Key=shortk", f"X-Api-Key={MASK}"),
    ("apikey=abc", f"apikey={MASK}"),
    ("access_token=abc", f"access_token={MASK}"),
    ("accesstoken=abc", f"accesstoken={MASK}"),
    ("client.secret=abc", f"client.secret={MASK}"),
    ("clientsecret=abc", f"clientsecret={MASK}"),
    ("password=pw", f"password={MASK}"),
    ("pass=pw", f"pass={MASK}"),
    ("auth=abc", f"auth={MASK}"),
    ("Authorization=abc", f"Authorization={MASK}"),
    ("sig=abc", f"sig={MASK}"),
    ("signature=abc", f"signature={MASK}"),
    ("credential=abc", f"credential={MASK}"),
    ("credentials=abc", f"credentials={MASK}"),
    ("session=abc", f"session={MASK}"),
    ("session_id=abc", f"session_id={MASK}"),
    ("code=abc", f"code={MASK}"),
    ("key=abc", f"key={MASK}"),
    ("tokens=abc", f"tokens={MASK}"),
    ("x=abcd1234", f"x={MASK}"),
    ("region=eu&api_key=abc", f"region=eu&api_key={MASK}"),
    # Review round 3: each case below showed in clear at c4e26cc386.
    ("passwd=sunshine", f"passwd={MASK}"),
    ("pwd=sunshine", f"pwd={MASK}"),
    ("userPassword=sunshine", f"userPassword={MASK}"),
    ("dbPass=sunshine", f"dbPass={MASK}"),
    ("apiPassword=abc", f"apiPassword={MASK}"),
    ("passcode=12345678", f"passcode={MASK}"),
    ("pin=48151623", f"pin={MASK}"),
    ("otp=48151623", f"otp={MASK}"),
    ("bearer=abcdefghijkl", f"bearer={MASK}"),
    ("k=abcdefghijklmno", f"k={MASK}"),
    ("password1=x1", f"password1={MASK}"),
    ("sessionid=abcdefghij", f"sessionid={MASK}"),
    ("authcode=abcdefghij", f"authcode={MASK}"),
    ("tokenid=abcd", f"tokenid={MASK}"),
    ("keyid=abcd", f"keyid={MASK}"),
    ("accesskeyid=abcd", f"accesskeyid={MASK}"),
    ("key1=abcd", f"key1={MASK}"),
    ("apikey2=abcd", f"apikey2={MASK}"),
    ("secretkeyref=abcd", f"secretkeyref={MASK}"),
    ("signing=abcdefgh", f"signing={MASK}"),
    ("api_key[]=abc", f"api_key[]={MASK}"),
    ("api_key[0]=abc", f"api_key[0]={MASK}"),
    ("token[]=abc", f"token[]={MASK}"),
    ("key%00=abc", f"key%00={MASK}"),
    ("jwt=abcdefghijk", f"jwt={MASK}"),
    ("pat=abcdefghijkl", f"pat={MASK}"),
    ("sid=abcdefghij", f"sid={MASK}"),
    ("sas=abcdefghij", f"sas={MASK}"),
    ("hmac=abcdefgh", f"hmac={MASK}"),
    ("abcdefghijkl", MASK),
    # An allowed name with a key-like value is masked.
    ("version=abcd1234", f"version={MASK}"),
    ("mode=" + "a" * 16, f"mode={MASK}"),
    ("page[]=abcd1234", f"page[]={MASK}"),
    # Review round 4: a secret word in brackets. Each showed in clear at
    # d93b5d5226, because the name check stripped the brackets first.
    ("user[password]=hunter2", f"user[password]={MASK}"),
    ("cfg[token]=abc123", f"cfg[token]={MASK}"),
    ("params[api_key]=abcd", f"params[api_key]={MASK}"),
    ("a%5Btoken%5D=abc", f"a%5Btoken%5D={MASK}"),
    ("v[key]=abcdefghijklmno", f"v[key]={MASK}"),
    ("mode[secret]=abcdefghij", f"mode[secret]={MASK}"),
    ("version[token]=abcdefghij", f"version[token]={MASK}"),
    # Review round 4: a name with brackets is never plain.
    ("page[0]=abcd-efgh", f"page[0]={MASK}"),
    # Review round 4: a long value of letters only or digits only under an
    # allowed name. It can be a PIN, an account number or a token.
    ("page=12345678", f"page={MASK}"),
    ("mode=abcdefghijk", f"mode={MASK}"),
    ("v=abcdefghij", f"v={MASK}"),
])
def test_a_secret_query_value_is_masked(query: str, masked: str) -> None:
    """Review G1: each secret name, and each key-like value, is still masked."""
    assert mask_server_url(f"https://mcp.example.com/mcp?{query}") == (
        f"https://mcp.example.com/mcp?{masked}")


#: Review round 5: a long value under a plain name, with a mark outside
#: ``A-Z a-z 0-9 . _ : -``. Each showed in clear at 5e24ff5a41, because the
#: pairs split only on ``&``.
_ROUND_5_MASKED = [
    "mode=read;sig=abcd",
    "lang=en;auth=xyz",
    "version=a-b;api_key=q",
    "version=x;token=abcde",
    "version=r;pwd=hunter",
    "mode=x;pwd=hunter",
    "mode=abcd+efgh",
    "mode=abcd%20efgh",
    "mode=ab/cdefgh",
    "mode=abc~defgh",
    "mode=a,b,c,d,e",
    "mode=abcd efgh",
    "mode=abcd=efgh",
    "mode=r-o;abcdefg",  # R7: only the shape rule catches a lone ";"
]


@pytest.mark.parametrize("query", _ROUND_5_MASKED)
@pytest.mark.parametrize("mark", ["?", "#"])
def test_a_plain_name_masks_a_value_with_another_mark(mark: str, query: str) -> None:
    """Review round 5: under a plain name, a long value stays only when it is
    made of ``A-Z a-z 0-9 . _ : -``. The mask hides each other value, in the
    query and in the fragment."""
    name = query.partition("=")[0]
    assert mask_server_url(f"https://mcp.example.com/mcp{mark}{query}") == (
        f"https://mcp.example.com/mcp{mark}{name}={MASK}")


@pytest.mark.parametrize("query", [
    "pwd=abc12", "pin=1234", "otp=123456", "bearer=abc", "jwt=abc", "sid=abc",
    "hmac=ab12",
])
def test_each_new_secret_word_masks_a_short_value(query: str) -> None:
    """Review round 4 (R7): a value under 8 characters, so only the secret
    word can mask it. Remove a word from the list and its case goes red."""
    name = query.partition("=")[0]
    assert mask_server_url(f"https://mcp.example.com/mcp?{query}") == (
        f"https://mcp.example.com/mcp?{name}={MASK}")


def test_each_plain_name_has_the_plain_shape() -> None:
    """A plain name holds only ``a-z``, ``0-9``, ``_`` and ``-``, so a name
    with brackets or a dot is never plain (review round 4)."""
    for name in url_mask._PLAIN_NAMES:
        assert url_mask._PLAIN_NAME_SHAPE.fullmatch(name), name
        assert not any(word in name for word in url_mask._SECRET_NAME_WORDS), name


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
    # A bare fragment of 8 or more characters is masked (review round 3).
    assert mask_server_url("https://mcp.example.com/mcp#abcdefghij") == (
        f"https://mcp.example.com/mcp#{MASK}")


@pytest.mark.parametrize(("url", "held"), [
    (f"https://a.zohomcp.in/mcp/{MASK}/message", True),
    ("https://a.zohomcp.in/mcp/%2A%2A%2A/message", True),
    (f"https://mcp.example.com/mcp?api_key={MASK}&region=eu", True),
    (f"https://mcp.example.com/mcp?{MASK}", True),
    (f"https://mcp.example.com/mcp#access_token={MASK}", True),
    ("https://mcp.example.com/mcp", False),
    ("https://mcp.example.com/mcp?q=a***b", False),
    ("https://mcp.example.com/a***b/mcp", False),
    ("", False),
    (None, False),
])
def test_holds_mask_finds_each_masked_place(url: Any, held: bool) -> None:
    """Review G6: the save refuses a URL that holds the mask in a masked place."""
    assert url_mask.holds_mask(url) is held


def test_holds_mask_is_true_for_each_mask_of_a_key() -> None:
    for url in (f"https://a.zohomcp.in/mcp/{ZOHO_KEY}/message",
                f"https://mcp.example.com/mcp?api_key={QUERY_KEY}",
                f"https://mcp.example.com/mcp#access_token={QUERY_KEY}"):
        assert url_mask.holds_mask(mask_server_url(url)) is True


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


def test_the_maf_scrub_keeps_its_length_rule() -> None:
    """The MAF error scrub keeps its own length rule, with no allow list. A
    long query value under any name is held."""
    pytest.importorskip("agent_framework", reason="agent_framework not installed")
    from orchestrator import _maf_mcp

    class _Owner:
        url = "https://mcp.example.com/mcp?x=abcdefghij&version=2025-03-26&y=short"

    held = _maf_mcp._held_values(_Owner())
    assert "abcdefghij" in held and "2025-03-26" in held
    assert "short" not in held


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


QUOTE_KEY = "fakequotekeyabcdefgh"


@pytest.mark.parametrize("arg", [
    httpx.URL(f"https://h.example.com/mcp?x='&api_key={QUOTE_KEY}"),
    f"https://h.example.com/mcp?x='&api_key={QUOTE_KEY}",
    f"https://h.example.com/mcp?x=\"&api_key={QUOTE_KEY}",
])
def test_a_whole_url_arg_with_a_quote_is_masked_whole(arg: Any) -> None:
    """Review P3: a quote inside a whole-URL argument does not end the URL."""
    record = _httpx_record(arg)
    assert url_mask.ServerUrlMaskFilter().filter(record) is True
    message = record.getMessage()
    assert QUOTE_KEY not in message
    assert "api_key=***" in message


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


# ── The root handler filter (review P2) ─────────────────────────────────────


def _drop_root_filters(kept: dict[int, list[logging.Filter]]) -> None:
    """Take each root filter that a test added off each root handler, so no
    other test (or pytest's own capture handler) keeps it."""
    for handler in logging.getLogger().handlers:
        before = kept.get(id(handler), [])
        for f in list(handler.filters):
            if getattr(f, "server_url_root_mask", False) and f not in before:
                handler.removeFilter(f)


@pytest.fixture
def root_stream():
    """A handler on the REAL root logger with a full formatter, and the
    filters that ``install_url_mask_filter`` puts on it. It is removed after."""
    import io

    root = logging.getLogger()
    kept = {id(h): list(h.filters) for h in root.handlers}
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    root.addHandler(handler)
    level = root.level
    root.setLevel(logging.DEBUG)
    try:
        url_mask.install_url_mask_filter()
        yield handler, stream
    finally:
        root.removeHandler(handler)
        root.setLevel(level)
        _drop_root_filters(kept)


def _zoho_status_error() -> httpx.HTTPStatusError:
    """The real error of httpx for a 404 of a made-up Zoho URL."""
    url = f"https://a.zohomcp.in/mcp/{SHORT_ZOHO_KEY}/message"
    response = httpx.Response(404, request=httpx.Request("POST", url))
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return exc
    raise AssertionError("httpx raised no error")


def test_a_root_handler_masks_an_mcp_library_exception(root_stream) -> None:
    """The ``mcp`` library logs ``Error in post_writer`` with the traceback of
    an ``httpx.HTTPStatusError``. Its text names the full URL. The record goes
    through a root handler, and the key is not in the output."""
    _handler, stream = root_stream
    error = _zoho_status_error()
    assert f"/mcp/{SHORT_ZOHO_KEY}/" in str(error), "the error must name the URL"
    log = logging.getLogger("mcp.client.streamable_http")
    try:
        raise error
    except httpx.HTTPStatusError:
        log.exception("Error in post_writer")
    out = stream.getvalue()
    assert "Error in post_writer" in out, "the filter must never drop the record"
    assert "HTTPStatusError" in out, "the traceback must stay"
    assert f"/mcp/{SHORT_ZOHO_KEY}/" not in out
    assert "https://a.zohomcp.in/mcp/***/message" in out


def test_a_root_handler_masks_a_debug_message_of_any_logger(root_stream) -> None:
    """``Connecting to StreamableHTTP endpoint: {url}`` is an f-string at DEBUG,
    and ``mcp.client.sse`` keeps the path of the URL."""
    _handler, stream = root_stream
    url = f"https://a.zohomcp.in/mcp/{SHORT_ZOHO_KEY}/message"
    logging.getLogger("mcp.client.streamable_http").debug(
        f"Connecting to StreamableHTTP endpoint: {url}")
    logging.getLogger("mcp.client.sse").debug("Connecting to SSE endpoint: %s", url)
    out = stream.getvalue()
    assert out.count("https://a.zohomcp.in/mcp/***/message") == 2
    assert f"/mcp/{SHORT_ZOHO_KEY}/" not in out


def test_the_root_filter_is_on_each_root_handler_once(root_stream) -> None:
    handler, _stream = root_stream
    url_mask.install_url_mask_filter()
    url_mask.install_url_mask_filter()
    marks = [f for f in handler.filters if getattr(f, "server_url_root_mask", False)]
    assert len(marks) == 1


def test_the_root_filter_never_raises_and_never_drops(root_stream) -> None:
    class _Bad:
        def __str__(self) -> str:
            raise RuntimeError("no text")

    handler, stream = root_stream
    (root_filter,) = [f for f in handler.filters if getattr(f, "server_url_root_mask", False)]
    record = logging.LogRecord("x", logging.ERROR, "x.py", 1, "bad %s", (_Bad(),), None)
    assert root_filter.filter(record) is True
    record = logging.LogRecord("x", logging.ERROR, "x.py", 1, "%d", ("not a number",), None)
    assert root_filter.filter(record) is True
    record = logging.LogRecord("x", logging.ERROR, "x.py", 1, 12345, None, ("a", "b", "c"))
    assert root_filter.filter(record) is True
    logging.getLogger("x.clean").error("clean line with no url")
    assert "clean line with no url" in stream.getvalue()


def test_configure_logging_puts_the_root_filter_on_each_root_handler(monkeypatch) -> None:
    import io

    from acb_common import _log

    root = logging.getLogger()
    kept = {id(h): list(h.filters) for h in root.handlers}
    handler = logging.StreamHandler(io.StringIO())
    root.addHandler(handler)
    monkeypatch.setattr(_log.logging, "basicConfig", lambda **_: None)
    monkeypatch.setattr(_log.structlog, "configure", lambda **_: None)
    monkeypatch.setattr(_log, "install_box_token_filter", lambda *_a, **_k: None)
    try:
        _log.configure_logging("INFO")
        assert any(getattr(f, "server_url_root_mask", False) for f in handler.filters)
    finally:
        root.removeHandler(handler)
        _drop_root_filters(kept)


def test_the_import_of_outbound_guard_puts_no_root_filter() -> None:
    """The root filter comes from configure_logging. The import of
    outbound_guard puts the ``httpx`` filter only, so a capture handler of a
    test stays as it was."""
    source = (_ROOT / "apps" / "services" / "gateway" / "gateway"
              / "outbound_guard.py").read_text(encoding="utf-8")
    assert "install_url_mask_filter(root_handlers=False)" in source
    root = logging.getLogger()
    kept = {id(h): list(h.filters) for h in root.handlers}
    url_mask.install_url_mask_filter(root_handlers=False)
    assert {id(h): list(h.filters) for h in root.handlers} == kept
