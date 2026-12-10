"""The MCP host follows the brand (AROH-3e, Metorite task 4808, epic 4236).

Fences (R7):

1. ``mcp_url()`` gives ``https://<mcp_host>/mcp`` for each brand.
2. With ``BRAND=aroh``, no kit zip holds ``metorite`` in a file name or in a
   byte. Mutation: put ``metorite`` back in ``_STEP`` or skip ``_branded`` in
   ``kit_zip.build_files``. The Aroh test fails.
3. With no ``BRAND``, each kit zip equals the zip of the build from before
   this slice, byte for byte. Mutation: change one README word. The
   reference test fails.
4. ``agent_oauth.issuer()``, ``resource()`` and ``authorize_url()`` give
   today's values with no ``BRAND``, the Aroh hosts with ``BRAND=aroh``, and
   a value that the operator sets in each brand.
5. The gateway names the zip with the brand key.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pytest
from acb_auth import agent_oauth
from acb_common import brand as brand_mod
from acb_common import get_settings
from acb_common.brand import BRANDS, mcp_server_name, mcp_url
from acb_playbook import CLIENTS, build_kit_zip, kit_zip
from acb_playbook.kit_zip import CONTENT_DIR, DEFAULT_MCP_URL, PACK_PATHS, PACKS_DIR

AROH_URL = "https://mcp.aroh.si/mcp"
OTHER_URL = "https://mcp.example.test/mcp"


def _use_brand(monkeypatch, raw: str) -> None:
    monkeypatch.setattr(brand_mod, "current_brand", lambda: brand_mod.brand_for(raw))


# ── 1. The brand table ──────────────────────────────────────────────────────


def test_mcp_url_of_each_brand():
    assert mcp_url(BRANDS["metorite"]) == "https://mcp.metorite.com/mcp"
    assert mcp_url(BRANDS["aroh"]) == AROH_URL
    assert mcp_server_name(BRANDS["metorite"]) == "metorite"
    assert mcp_server_name(BRANDS["aroh"]) == "aroh"
    assert BRANDS["aroh"].app_host == "app.aroh.si"


def test_mcp_url_is_empty_with_no_host():
    import dataclasses

    assert mcp_url(dataclasses.replace(BRANDS["aroh"], mcp_host="")) == ""


# ── 2. The Aroh kit ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("client", CLIENTS)
def test_aroh_kit_names_no_metorite(monkeypatch, client):
    _use_brand(monkeypatch, "aroh")
    body = build_kit_zip(client, AROH_URL)
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        for info in zf.infolist():
            assert "metorite" not in info.filename.lower(), info.filename
            text = zf.read(info).decode("utf-8")
            assert "metorite" not in text.lower(), (info.filename, text)
        names = zf.namelist()
    assert "AROH_KIT.md" in names
    readme = zipfile.ZipFile(io.BytesIO(body)).read("AROH_KIT.md").decode()
    assert readme.startswith(f"Aroh agent kit for {client},")


def test_aroh_kit_uses_the_aroh_server_name(monkeypatch):
    _use_brand(monkeypatch, "aroh")
    files = kit_zip.build_files("codex", AROH_URL)
    toml = files[".codex/config.toml.example"].decode()
    assert "[mcp_servers.aroh]" in toml
    assert f'url = "{AROH_URL}"' in toml
    assert "codex mcp login aroh" in files["AROH_KIT.md"].decode()
    generic = json.loads(kit_zip.build_files("generic", AROH_URL)["mcp.json.example"])
    assert generic == {"mcpServers": {"aroh": {"url": AROH_URL}}}


def test_an_address_that_holds_the_word_stays_whole(monkeypatch):
    # The operator may set an address. The build never rewrites it.
    _use_brand(monkeypatch, "aroh")
    url = "https://metorite-edge.test/mcp"
    files = kit_zip.build_files("gemini", url)
    assert url in files[".gemini/settings.json.example"].decode()


# ── 3. The Metorite kit is the kit from before this slice ───────────────────

#: ``_STEP`` and the README as they were before AROH-3e. Task 5120 changed the claude row on purpose.
_OLD_STEP = {
    # Task 5120: the one step that changed after AROH-3e. The org slug is empty here.
    "claude": (
        "CLAUDE.md imports AGENTS.md. Then run this command: "
        "claude mcp add --scope project --transport http metorite {url}\n"
        "The command writes .mcp.json in your repo. It holds only the server name and address, "
        "and no token, so it is safe to commit."
    ),
    "codex": "Add .codex/config.toml.example to .codex/config.toml, then run: codex mcp login metorite.",
    "copilot": "Rename .vscode/mcp.json.example to .vscode/mcp.json. For GitHub.com, use coding-agent-mcp.json.example.",
    "gemini": "Merge .gemini/settings.json.example into .gemini/settings.json, then run: /mcp auth metorite.",
    "antigravity": "Rename .agents/mcp_config.json.example to .agents/mcp_config.json, then restart Antigravity.",
    "generic": "Add mcp.json.example to the MCP settings of your client. The address is {url}.",
}


def _old_build_files(client: str, url: str, org: str | None = None) -> dict[str, bytes]:
    """The ``build_files`` of before AROH-3e, from the same inputs."""
    version = kit_zip.kit_version()
    text = {"AGENTS.md": kit_zip._body(CONTENT_DIR / "kit" / "agents-md.md")}
    for path in sorted((CONTENT_DIR / "kit" / "skill").glob("*.md")):
        text[f"kit/skill/{path.name}"] = kit_zip._body(path)
    for dest, name in PACK_PATHS.get(client, {}).items():
        text[dest] = kit_zip._text(PACKS_DIR / client / name)
    if client == "claude":
        text["CLAUDE.md"] = "@AGENTS.md\n"
    if client == "generic":
        text["mcp.json.example"] = json.dumps({"mcpServers": {"metorite": {"url": url}}}, indent=2) + chr(10)
    files = {p: t.replace(DEFAULT_MCP_URL, url).encode("utf-8") for p, t in text.items()}
    readme = [
        f"Metorite agent kit for {client}, kit_version {version}.",
        "Unzip the files into your project. If AGENTS.md, CLAUDE.md or GEMINI.md exists, merge the two files.",
        _OLD_STEP[client].format(url=url),
        "Sign in with OAuth, or mint a box token. The kit holds no token.",
        *([kit_zip._CLAUDE_OPTIONAL] if client == "claude" else []),
        "Then send the first message: Call my_work.",
    ]
    files["METORITE_KIT.md"] = ("\n".join(readme) + "\n").encode("utf-8")
    files["KIT_VERSION"] = f"{version}\n".encode()
    sums = "".join(f"{hashlib.sha256(files[p]).hexdigest()}  {p}\n" for p in sorted(files))
    files["SHA256SUMS"] = sums.encode("utf-8")
    return files


@pytest.mark.parametrize("raw", ["", "metorite", "typo"])
@pytest.mark.parametrize("url", [DEFAULT_MCP_URL, OTHER_URL])
@pytest.mark.parametrize("client", CLIENTS)
def test_metorite_kit_bytes_are_unchanged(monkeypatch, client, url, raw):
    _use_brand(monkeypatch, raw)
    now = build_kit_zip(client, url)
    monkeypatch.setattr(kit_zip, "build_files", _old_build_files)
    assert now == build_kit_zip(client, url)


# ── 4. The OAuth addresses ──────────────────────────────────────────────────

METORITE_OAUTH = (
    "https://mcp.metorite.com",
    "https://mcp.metorite.com/mcp",
    "https://app.metorite.com/connect/authorize",
)


def _oauth() -> tuple[str, str, str]:
    return agent_oauth.issuer(), agent_oauth.resource(), agent_oauth.authorize_url()


@pytest.mark.parametrize("raw", ["", "metorite", "typo"])
def test_oauth_defaults_with_the_default_brand(monkeypatch, raw):
    _use_brand(monkeypatch, raw)
    assert _oauth() == METORITE_OAUTH


def test_oauth_defaults_with_aroh(monkeypatch):
    _use_brand(monkeypatch, "aroh")
    assert _oauth() == ("https://mcp.aroh.si", AROH_URL, "https://app.aroh.si/connect/authorize")
    assert agent_oauth.token_endpoint() == "https://mcp.aroh.si/oauth/token"


@pytest.mark.parametrize("raw", ["", "aroh"])
def test_a_set_value_wins_in_each_brand(monkeypatch, raw):
    _use_brand(monkeypatch, raw)
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_issuer", "https://edge.test/")
    monkeypatch.setattr(settings, "agent_resource", "https://edge.test/mcp")
    monkeypatch.setattr(settings, "agent_authorize_url", "https://app.test/connect/authorize")
    assert _oauth() == ("https://edge.test", "https://edge.test/mcp", "https://app.test/connect/authorize")


# ── 5. The download name ────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "prefix"), [("", "metorite"), ("aroh", "aroh")])
def test_the_download_name_has_the_brand_key(monkeypatch, raw, prefix):
    import asyncio

    from gateway.routes import agent_kit

    _use_brand(monkeypatch, raw)
    monkeypatch.setattr(agent_kit, "current_brand", brand_mod.current_brand)
    res = asyncio.run(agent_kit.kit_download("codex"))
    name = f"{prefix}-agent-kit-codex-v{kit_zip.kit_version()}.zip"
    assert res.headers["content-disposition"] == f'attachment; filename="{name}"'
    # The zip body is deflated, so read each file in it, not the raw bytes.
    with zipfile.ZipFile(io.BytesIO(res.body)) as zf:
        found = any("metorite" in n.lower() or b"metorite" in zf.read(n).lower() for n in zf.namelist())
    assert found == (prefix == "metorite")


# ── 5. The Claude Code server name (task 5120) ──────────────────────────────

#: ``(raw, slug)``. ``workbench/control_plane/src/app/integrations/lib/brandMcp.test.ts`` holds the SAME table.
ORG_SLUG_CASES = [
    ("Hathi", "hathi"),
    ("Fracktal Works", "fracktal-works"),
    ("  --A__B!!C--  ", "a-b-c"),
    ("a" * 40, "a" * 40),
    ("hathilabs-engineering-india", "hathilabs-engineering-india"),
    ("hathilabs-engineering-intl", "hathilabs-engineering-intl"),
    ("\u00c9cole", "cole"),
    ("!!!", ""),
    ("", ""),
]


@pytest.mark.parametrize(("raw", "slug"), ORG_SLUG_CASES)
def test_org_slug(raw, slug):
    assert kit_zip.org_slug(raw) == slug


def test_org_slug_of_none_is_empty():
    assert kit_zip.org_slug(None) == ""


@pytest.mark.parametrize(
    ("brand", "org", "name"),
    [
        ("metorite", "hathi", "metorite-hathi"),
        ("metorite", "Fracktal", "metorite-fracktal"),
        ("metorite", "", "metorite"),
        ("aroh", "hathi", "aroh-hathi"),
        ("aroh", None, "aroh"),
    ],
)
def test_claude_server_name(monkeypatch, brand, org, name):
    _use_brand(monkeypatch, brand)
    assert kit_zip.claude_server_name(org) == name


def test_the_aroh_claude_kit_uses_the_aroh_command(monkeypatch):
    _use_brand(monkeypatch, "aroh")
    readme = kit_zip.build_files("claude", AROH_URL, "hathi")["AROH_KIT.md"].decode()
    assert f"claude mcp add --scope project --transport http aroh-hathi {AROH_URL}\n" in readme


def test_two_long_slugs_that_share_24_characters_get_two_names(monkeypatch):
    _use_brand(monkeypatch, "metorite")
    one = kit_zip.claude_server_name("hathilabs-engineering-india")
    two = kit_zip.claude_server_name("hathilabs-engineering-intl")
    assert one != two
