"""The connector list (WS-54 IN-11).

R7 fence: ``connector_list.json`` is the one curated file. Each provider with
a connect flow has a row, each row names an owning app or the console, and the
TypeScript reader reads the same file by a generated twin.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from acb_common import connector_list as cl
from acb_common.studio_manifest import CONNECTION_NAME_RE
from gateway.calendar_sync import connections as cal
from gateway.connections import mcp as mcp_registry
from gateway.kb_sources.registry import SOURCES as DRIVE_SOURCES
from gateway.routes import integrations
from gateway.routes import integrations_api_connect as api_connect
from gateway.routes import integrations_connections as ic

ROOT = Path(__file__).resolve().parents[2]
TS = ROOT / "workbench/control_plane/src/lib/connectors.ts"
GEN_TS = ROOT / "workbench/control_plane/src/lib/connectors.generated.ts"
GEN_PY = ROOT / "scripts/gen_connectors.py"

#: The guides that the console does not offer as a key. An app owns the
#: connect flow, or the operator owns the platform app.
_NOT_A_KEY_GUIDE = {"zoho-crm", "whatsapp", "github", "gmail-oauth", "microsoft-oauth"}

#: The apps that own a connect flow beside the console apps of ``_SETUP_HREF``.
_OTHER_OWNERS = {"calendar", "knowledge", "console"}
_KEYS_OF_ROW = {
    "id", "label", "signin", "owning_app", "unlocks",
    "built_in_app_shows_data", "key_hint", "scope",
}


def _ids() -> list[str]:
    return [r["id"] for r in cl.connector_rows()]


def _flows() -> set[str]:
    """The provider ids that have a connect flow, derived from the code."""
    out = {"mailbox", "whatsapp", "zoho", "github", "mcp"}
    # API-5: each API template with a connect flow (``api_connections.md`` §2.11).
    out.add(api_connect.PROVIDER)
    # API-11: the Salesforce connect (``api_connections.md`` §2.13).
    out.add(api_connect.SALESFORCE_PROVIDER)
    out |= set(cal.SOURCES)
    out |= set(DRIVE_SOURCES)
    out |= {s.replace("-", "_") for s in integrations._SETUP_GUIDES if s not in _NOT_A_KEY_GUIDE}
    return out


def test_each_provider_with_a_connect_flow_has_a_row() -> None:
    assert _flows() - set(_ids()) == set()


def test_no_row_for_a_provider_without_a_flow() -> None:
    assert set(_ids()) - _flows() == set()


def test_ids_are_unique_and_match_the_connection_grammar() -> None:
    ids = _ids()
    assert len(ids) == len(set(ids))
    for i in ids:
        assert CONNECTION_NAME_RE.fullmatch(i), i


def test_each_row_names_an_owning_app_or_the_console() -> None:
    known = set(ic._KNOWN_APPS) | _OTHER_OWNERS
    for r in cl.connector_rows():
        assert r["owning_app"] in known, r["id"]


def test_row_shape_and_values() -> None:
    for r in cl.connector_rows():
        # API-5: an api: row carries one more key, the switch ``chat_reads``.
        api = r["id"].startswith("api:")
        assert set(r) == (_KEYS_OF_ROW | {cl.CHAT_READS} if api else _KEYS_OF_ROW), r["id"]
        if api:
            assert isinstance(r[cl.CHAT_READS], bool), r["id"]
        assert r["signin"] in cl.SIGNIN_KINDS
        assert r["scope"] in cl.SCOPES
        assert isinstance(r["built_in_app_shows_data"], bool)
        assert r["label"].strip() and r["unlocks"].strip()
        if r["signin"] == "key":
            assert r["key_hint"].strip(), r["id"]
        if r["signin"] == "one_click":
            assert r["key_hint"] == "", r["id"]


def test_the_file_holds_no_credential() -> None:
    from acb_common.secret_shapes import is_secret_field_key

    for r in cl.connector_rows():
        for k, v in r.items():
            assert not is_secret_field_key(k), k
            if isinstance(v, str):
                assert not re.search(r"(sk-|ghp_|xox[bp]-|Bearer )\S{8,}", v), r["id"]


def test_copy_follows_the_style() -> None:
    for r in cl.connector_rows():
        for field in ("unlocks", "key_hint"):
            text = r[field]
            assert ";" not in text, r["id"]
            for sentence in filter(None, re.split(r"(?<=[.!?])\s+", text)):
                assert len(sentence.split()) <= 20, (r["id"], sentence)


def test_connector_lookup() -> None:
    assert cl.connector("zoho")["owning_app"] == "crm"
    assert cl.connector("nope") is None


# ── The MCP catalog (INT-UX, integrations_console.md §3.10.3, row C3) ─────

_ENTRY_KEYS = {
    "id", "label", "line", "aliases", "domain", "connector", "signin",
    "variants", "note", "docs_url", "checked",
}


def test_mcp_catalog_entry_shape() -> None:
    entries = cl.mcp_catalog()
    assert entries
    for e in entries:
        want = _ENTRY_KEYS | ({"header"} if e["signin"] == "key" else set())
        want |= {"own_address"} & set(e)
        assert set(e) == want, e["id"]
        assert e["signin"] in cl.MCP_SIGNINS, e["id"]
        assert e["label"].strip() and e["line"].strip() and e["domain"].strip(), e["id"]
        assert re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", e["domain"]), e["id"]
        assert all(isinstance(a, str) and a == a.strip().lower() for a in e["aliases"]), e["id"]
        if e["signin"] == "key":
            assert set(e["header"]) == {"name", "prefix", "hint"}, e["id"]
            assert e["header"]["name"] == "Authorization" and e["header"]["hint"].strip(), e["id"]
            assert e["header"]["prefix"] in ("", "Bearer "), e["id"]
        assert e["variants"], e["id"]
        for v in e["variants"]:
            assert set(v) == {"id", "label", "url"}, e["id"]
            assert v["label"].strip(), e["id"]


def test_mcp_catalog_names_pass_the_server_name_rule_and_are_unique() -> None:
    """A card fills the add form, so each name it can fill passes ``NAME_RE``."""
    ids = [e["id"] for e in cl.mcp_catalog()]
    assert len(ids) == len(set(ids))
    names = ids + [
        f"{e['id']}-{v['id']}" for e in cl.mcp_catalog() for v in e["variants"][1:]
    ]
    assert len(names) == len(set(names))
    for name in names:
        assert mcp_registry.NAME_RE.fullmatch(name), name
    for e in cl.mcp_catalog():
        vids = [v["id"] for v in e["variants"]]
        assert len(vids) == len(set(vids)), e["id"]


def test_mcp_catalog_urls_are_https_and_unique() -> None:
    fixed = [e for e in cl.mcp_catalog() if "own_address" not in e]
    urls = [v["url"] for e in fixed for v in e["variants"]]
    assert len(urls) == len(set(urls))
    for url in urls + [e["docs_url"] for e in cl.mcp_catalog()]:
        parts = urlsplit(url)
        assert parts.scheme == "https" and parts.hostname, url
        assert parts.username is None and parts.password is None, url
        # §3.10.3: a URL with a placeholder is per customer, and does not ship.
        assert not set("<>{}[] ") & set(url), url


def test_an_entry_with_an_own_address_holds_no_url_and_says_what_to_type() -> None:
    """Task 7128: the server of Odoo is at the address of each customer plus ``/mcp``."""
    own = [e for e in cl.mcp_catalog() if "own_address" in e]
    assert [e["id"] for e in own] == ["odoo"]
    for e in own:
        assert [v["url"] for v in e["variants"]] == [""], e["id"]
        assert set(e["own_address"]) == {"label", "placeholder", "path", "needs"}, e["id"]
        assert re.fullmatch(r"https://[a-z.]+", e["own_address"]["placeholder"]), e["id"]
        for text in e["own_address"].values():
            assert ";" not in text, e["id"]
    [odoo] = own
    assert odoo["own_address"]["path"] == "/mcp"
    assert "19.4" in odoo["own_address"]["needs"]
    assert "older Odoo has no MCP server" in odoo["own_address"]["needs"]
    assert odoo["signin"] == "key" and odoo["header"]["prefix"] == "Bearer "
    for step in ("My Preferences", "Security", "API key", "scope MCP"):
        assert step in odoo["header"]["hint"], step


def test_mcp_catalog_dates_and_connectors() -> None:
    for e in cl.mcp_catalog():
        checked = date.fromisoformat(e["checked"])
        assert date(2026, 12, 1) <= checked, e["id"]
        if e["connector"]:
            assert cl.connector(e["connector"]) is not None, e["id"]


def test_mcp_catalog_copy_follows_the_style() -> None:
    for e in cl.mcp_catalog():
        for text in [e["line"], e["note"], *[v["label"] for v in e["variants"]]]:
            assert ";" not in text, e["id"]
            for sentence in filter(None, re.split(r"(?<=[.!?])\s+", text)):
                assert len(sentence.split()) <= 20, (e["id"], sentence)


def test_mcp_catalog_holds_no_credential() -> None:
    from acb_common.secret_shapes import is_secret_field_key

    for e in cl.mcp_catalog():
        assert not any(is_secret_field_key(k) for k in e), e["id"]
        assert not re.search(r"(sk-|ghp_|xox[bp]-|Bearer )\S{8,}", json.dumps(e)), e["id"]


def test_the_ts_reader_reads_the_one_file() -> None:
    spec = importlib.util.spec_from_file_location("gen_connectors", GEN_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gen_connectors"] = mod
    spec.loader.exec_module(mod)
    assert GEN_TS.read_text(encoding="utf-8") == mod.render_ts(), (
        "Run: uv run python scripts/gen_connectors.py"
    )
    src = TS.read_text(encoding="utf-8")
    assert "@/lib/connectors.generated" in src
    assert "connector_list.json" in src
