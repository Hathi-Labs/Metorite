"""The kit zip builder (KIT-4a). R7: this file is the fence of ``acb_playbook.kit_zip``."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from acb_playbook import CLIENTS, build_kit_zip
from acb_playbook.kit_zip import DEFAULT_MCP_URL, PACKS_DIR

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_kit_packs import secret_hits
from test_playbook_org_neutral import hits

OTHER_URL = "https://mcp.example.test/mcp"
KIT_VERSION_LINE = re.compile(r"^kit_version: (\d+)$", re.M)


def _entries(client: str, url: str = DEFAULT_MCP_URL) -> dict[str, bytes]:
    with zipfile.ZipFile(BytesIO(build_kit_zip(client, url))) as zf:
        return {i.filename: zf.read(i) for i in zf.infolist()}


@pytest.mark.parametrize("client", CLIENTS)
def test_the_zip_is_deterministic(client):
    assert build_kit_zip(client, DEFAULT_MCP_URL) == build_kit_zip(client, DEFAULT_MCP_URL)


@pytest.mark.parametrize("client", CLIENTS)
def test_agents_md_has_one_version_line_equal_to_kit_version(client):
    files = _entries(client)
    text = files["AGENTS.md"].decode("utf-8")
    assert not text.startswith("---")
    found = KIT_VERSION_LINE.findall(text)
    assert len(found) == 1
    assert found[0] == files["KIT_VERSION"].decode().strip()


@pytest.mark.parametrize("client", CLIENTS)
def test_sha256sums_verify(client):
    files = _entries(client)
    lines = files["SHA256SUMS"].decode("utf-8").splitlines()
    listed = {}
    for line in lines:
        digest, _, path = line.partition("  ")
        listed[path] = digest
    assert [ln.partition("  ")[2] for ln in lines] == sorted(listed)
    assert set(listed) == set(files) - {"SHA256SUMS"}
    for path, digest in listed.items():
        assert hashlib.sha256(files[path]).hexdigest() == digest


@pytest.mark.parametrize("client", CLIENTS)
def test_no_path_escapes(client):
    for path in _entries(client):
        assert not path.startswith(("/", "\\"))
        assert ".." not in path.split("/")
        assert ":" not in path and "\\" not in path


@pytest.mark.parametrize("client", CLIENTS)
def test_no_secret_and_no_org_term(client):
    for path, data in _entries(client).items():
        if path == "SHA256SUMS":
            continue  # hex digests are not secrets
        text = data.decode("utf-8")
        assert not secret_hits(text), path
        assert not hits(text), path


@pytest.mark.parametrize("client", CLIENTS)
def test_the_mcp_address_is_substituted(client):
    files = _entries(client, OTHER_URL)
    joined = "\n".join(d.decode("utf-8") for p, d in files.items() if p != "SHA256SUMS")
    assert OTHER_URL in joined
    assert DEFAULT_MCP_URL not in joined


@pytest.mark.parametrize("client", [c for c in CLIENTS if (PACKS_DIR / c).is_dir()])
def test_every_pack_file_is_in_the_zip(client):
    zipped = list(_entries(client).values())
    for f in (PACKS_DIR / client).iterdir():
        if f.name == "README.md" or not f.is_file():
            continue
        body = f.read_text(encoding="utf-8").replace("\r\n", "\n")
        assert body.encode("utf-8") in zipped, f.name


def test_the_skill_folder_is_in_every_zip():
    for client in CLIENTS:
        paths = _entries(client)
        assert "kit/skill/SKILL.md" in paths
        assert all(not d.decode().startswith("---") for p, d in paths.items() if p.startswith("kit/skill/"))


def test_per_client_install_paths():
    expect = {
        "codex": {".codex/config.toml.example"},
        "copilot": {".github/copilot-instructions.md", ".vscode/mcp.json.example", "coding-agent-mcp.json.example"},
        "gemini": {"GEMINI.md", ".gemini/settings.json.example"},
        "antigravity": {"GEMINI.md", ".agents/mcp_config.json.example"},
        "claude": {"CLAUDE.md", ".claude/settings.json.example"},
        "generic": {"mcp.json.example"},
    }
    for client, paths in expect.items():
        assert paths <= set(_entries(client)), client
    assert _entries("claude")["CLAUDE.md"].decode().splitlines()[0] == "@AGENTS.md"


def test_unknown_client_raises():
    with pytest.raises(ValueError):
        build_kit_zip("cursor", DEFAULT_MCP_URL)
    with pytest.raises(ValueError):
        build_kit_zip("../x", DEFAULT_MCP_URL)


@pytest.mark.parametrize("client", CLIENTS)
def test_readme_has_at_most_five_lines_and_no_semicolon(client):
    text = _entries(client)["METORITE_KIT.md"].decode("utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    # Task 5120: the Claude Code step adds two lines (the .mcp.json note, the /mcp step).
    assert 1 <= len(lines) <= (7 if client == "claude" else 5)
    assert ";" not in text
    for ln in lines:
        for sentence in re.split(r"(?<=[.:])\s+", ln):
            assert len(sentence.split()) <= 20, sentence


@pytest.mark.parametrize("client", CLIENTS)
def test_the_zip_never_replaces_a_project_readme(client):
    """P1 of the review: an unzip into a repository must not replace its README.md."""
    names = set(_entries(client))
    assert "README.md" not in names
    assert "METORITE_KIT.md" in names


@pytest.mark.parametrize("client", CLIENTS)
def test_the_install_note_tells_the_member_to_merge_instruction_files(client):
    text = _entries(client)["METORITE_KIT.md"].decode("utf-8")
    assert "merge" in text.lower()


def test_the_claude_instruction_file_is_one_import_line():
    assert _entries("claude")["CLAUDE.md"] == b"@AGENTS.md\n"


def test_a_command_in_the_note_has_no_trailing_period_after_the_address():
    text = _entries("claude", "https://mcp.example.test/mcp")["METORITE_KIT.md"].decode("utf-8")
    assert "https://mcp.example.test/mcp." not in text


def test_the_claude_zip_ships_both_sub_agent_hooks_with_a_checksum():
    """KIT-SUB (task 5139). Each hook calls the MCP tool, so an OAuth session reports too."""
    files = _entries("claude")
    path = ".claude/settings.json.example"
    hooks = json.loads(files[path])["hooks"]
    assert set(hooks) == {"SubagentStart", "SubagentStop"}
    for event, word in (("SubagentStart", "start"), ("SubagentStop", "stop")):
        [one] = hooks[event][0]["hooks"]
        assert (one["type"], one["tool"], one["onFailure"]) == ("mcp_tool", "report_subagent", "continue")
        assert one["input"]["event"] == word
    assert f"  {path}" in files["SHA256SUMS"].decode()


def test_the_claude_readme_names_the_server_by_org_and_scopes_it_to_the_project():
    """Task 5120: the command writes .mcp.json in the repo, under ``metorite-<org>``."""
    text = build_kit_zip("claude", DEFAULT_MCP_URL, "Hathi Labs LLP")
    with zipfile.ZipFile(BytesIO(text)) as zf:
        readme = zf.read("METORITE_KIT.md").decode("utf-8")
    assert (
        "claude mcp add --scope project --transport http metorite-hathi-labs-llp "
        f"{DEFAULT_MCP_URL}\n" in readme
    )
    assert "holds only the server name and address, and no token, so it is safe to commit" in readme
    assert readme.splitlines()[-2] == "Optional: if you already connected another organization, turn its server off for this project in `/mcp`."


def test_the_claude_readme_with_no_org_uses_the_bare_brand_name():
    readme = _entries("claude")["METORITE_KIT.md"].decode("utf-8")
    assert f"--transport http metorite {DEFAULT_MCP_URL}\n" in readme


@pytest.mark.parametrize("client", [c for c in CLIENTS if c != "claude"])
def test_the_org_changes_no_other_client(client):
    assert build_kit_zip(client, DEFAULT_MCP_URL, "hathi") == build_kit_zip(client, DEFAULT_MCP_URL)
