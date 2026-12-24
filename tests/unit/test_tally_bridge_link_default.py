"""CONN-7c (task 5689): the LINK_URL default of an installer build.

On 8 Dec the person on the FINANCE PC added ``LINK_URL`` to settings.json by
hand. Without it the setup wizard shows the access-token screen and never the
pairing code. ``installer/build.ps1 -LinkUrl`` now packs a default beside the
code, and the settings take it when they hold no LINK_URL.

The program folder holds no domain of ours (brief test 17), so the default
value comes from the brand in the workflow (CONN-11a).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge import settings as st  # noqa: E402

WORKFLOW = REPO / ".github" / "workflows" / "tally-bridge-installer.yml"
BUILD = ROOT / "installer" / "build.ps1"
SPEC = ROOT / "installer" / "tally_bridge.spec"
DEFAULT = "https://link.example"


@pytest.fixture
def packed(monkeypatch):
    monkeypatch.setattr(st, "build_link_url", lambda: DEFAULT)


def test_no_default_is_packed_in_the_repo():
    assert not (ROOT / "tally_bridge" / st.LINK_DEFAULT_FILE).exists()
    assert st.build_link_url() == ""


def test_a_fresh_install_takes_the_default_of_the_build(packed, tmp_path):
    assert st.FileSettingsStore(tmp_path / "settings.json").load().link_url == DEFAULT


def test_a_settings_file_with_no_link_url_takes_the_default(packed, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"TALLY_URL": "http://127.0.0.1:9000"}), encoding="utf-8")
    assert st.FileSettingsStore(path).load().link_url == DEFAULT


def test_the_env_store_takes_the_default_too(packed):
    assert st.EnvSettingsStore({}).load().link_url == DEFAULT


def test_a_link_url_of_the_settings_wins(packed, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"LINK_URL": "https://other.example"}), encoding="utf-8")
    assert st.FileSettingsStore(path).load().link_url == "https://other.example"


def test_no_packed_default_keeps_link_mode_off(tmp_path):
    assert st.FileSettingsStore(tmp_path / "settings.json").load().link_url == ""


def test_a_bad_packed_default_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(st, "build_link_url", lambda: "http://link.example")
    with pytest.raises(st.SettingsError, match="LINK_URL"):
        st.FileSettingsStore(tmp_path / "settings.json").load()


def test_the_build_checks_the_value_and_packs_and_removes_the_file():
    text = BUILD.read_text(encoding="utf-8")
    assert '[string]$LinkUrl = ""' in text
    m = re.search(r"-notmatch '([^']+)'", text)
    assert m, "build.ps1 must check -LinkUrl"
    pattern = re.compile(m.group(1))
    assert pattern.match("https://mcp.metorite.com")
    for bad in ("http://x.example", "https://x.example/path", "https://u@x.example", "x.example"):
        assert not pattern.match(bad), bad
    assert "link_url_default.txt" in text
    assert text.count("Remove-Item -Path $linkFile") == 2


def test_the_spec_packs_the_default_beside_the_code():
    text = SPEC.read_text(encoding="utf-8")
    assert '"link_url_default.txt"' in text and "LINK_DEFAULT" in text


def test_the_workflow_takes_the_link_url_of_the_brand_and_reaches_the_build():
    """CONN-11a (task 6372). The workflow has no link_url input. The brand step gives
    the value, and each build passes it to the build script."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "link_url:\n        description" not in text
    assert "inputs.link_url" not in text
    assert "-LinkUrl $env:BRIDGE_LINK_URL" in text
    assert "BRIDGE_LINK_URL: ${{ steps.link.outputs.link_url }}" in text


def test_the_packed_file_is_ignored_by_git():
    assert "apps/connectors/tally_bridge/tally_bridge/link_url_default.txt" in (
        REPO / ".gitignore"
    ).read_text(encoding="utf-8")
