"""Task 6758: the code screen names the server that gave the code, and each
release build has its own version number (integrations_console.md §3.8.16.10).

Mutation notes. Each change turns a test red:
- Read the host from the brand and not from LINK_URL: the follow test fails.
- Drop ``other_host``, or the warning element: the warning tests fail.
- Print the whole LINK_URL in the diagnostics: the host-only test fails.
- Skip ``refuse_reused_version``: the reused-version tests fail.
- Put a version literal back into pyproject or a build script: the one-source
  test fails.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tally_bridge import __version__, brand, diagnostics, linkcli  # noqa: E402
from tally_bridge import settings as st  # noqa: E402
from tally_bridge.transport.link.controller import LinkController  # noqa: E402
from tally_bridge.transport.link.store import MemoryLinkStore  # noqa: E402
from test_tally_bridge_link import FakeLink  # noqa: E402

SCRIPT = REPO / "scripts" / "connector_dist.py"


def _brands() -> dict:
    """The master brand table, loaded by path. The Windows job installs the
    bridge only, so ``acb_common`` is not installed there."""
    path = REPO / "packages" / "acb_common" / "acb_common" / "brand.py"
    spec = importlib.util.spec_from_file_location("_link_host_brand", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # A dataclass module must be there before it runs.
    spec.loader.exec_module(mod)
    return mod.BRANDS


BRANDS = _brands()
HOSTS = {key: b.mcp_host for key, b in BRANDS.items()}


@pytest.fixture
def build(monkeypatch):
    """Set the brand and the LINK_URL default that a build packs."""
    monkeypatch.delenv("BRAND", raising=False)
    monkeypatch.setattr(brand, "_setting", "")

    def pack(key: str, default: str) -> None:
        monkeypatch.setattr(brand, "_build_default", lambda: key)
        monkeypatch.setattr(st, "build_link_url", lambda: default)

    pack("", "")
    return pack


# --- The host and the warning -----------------------------------------------------


@pytest.mark.parametrize("key", sorted(BRANDS))
def test_the_host_of_the_brand_gets_no_warning(build, key):
    build(key, "https://" + HOSTS[key])
    assert not st.is_other_link_host("https://" + HOSTS[key])
    other = next(k for k in BRANDS if k != key)
    assert st.is_other_link_host("https://" + HOSTS[other])


def test_a_build_with_a_wrong_packed_default_still_warns(build):
    build("aroh", "https://" + HOSTS["metorite"])
    assert st.is_other_link_host("https://" + HOSTS["metorite"])


def test_a_brand_setting_on_another_build_warns(build, monkeypatch):
    build("metorite", "https://" + HOSTS["metorite"])
    monkeypatch.setattr(brand, "_setting", "aroh")
    assert st.is_other_link_host("https://" + HOSTS["metorite"])
    assert not st.is_other_link_host("https://" + HOSTS["aroh"])


def test_a_test_box_warns_beside_the_packed_host(build):
    build("aroh", "https://" + HOSTS["aroh"])
    assert st.is_other_link_host("https://test.aroh.example")
    assert not st.is_other_link_host("")


def _controller(url) -> LinkController:
    async def up() -> bool:
        return True

    async def fast(_s: float) -> None:
        await asyncio.sleep(0)

    link = FakeLink(pending=10_000)
    return LinkController(
        MemoryLinkStore(), url, up, __version__, "OFFICE-PC",
        api_factory=lambda u: link.api(), sleep=fast,
    )


def test_the_host_on_the_code_screen_follows_the_url_that_gave_the_code(build):
    build("aroh", "https://" + HOSTS["aroh"])
    live = ["https://" + HOSTS["metorite"]]
    ctl = _controller(lambda: live[0])

    async def go():
        state, error = await ctl.pair("example.com")
        assert error is None and state["code"]
        assert (state["host"], state["other_host"]) == (HOSTS["metorite"], True)
        # A later change of the setting does not rename the code on screen.
        live[0] = "https://" + HOSTS["aroh"]
        assert ctl.state()["host"] == HOSTS["metorite"]
        await ctl.unlink()
        assert (ctl.state()["host"], ctl.state()["other_host"]) == (HOSTS["aroh"], False)

    asyncio.run(go())


@pytest.mark.parametrize(
    ("url", "warns"),
    [("https://" + HOSTS["metorite"], False), ("https://link.example", True)],
)
def test_the_pair_command_names_the_host_before_the_code(build, capsys, url, warns):
    link = FakeLink(pending=0)
    settings = st.Settings(link_url=url)

    class Args:
        domain = "example.com"

    async def fast(_s: float) -> None:
        return None

    assert linkcli.do_pair(Args(), settings, MemoryLinkStore(), link.api(), fast) == 0
    out = capsys.readouterr().out
    host = url.removeprefix("https://")
    assert out.index(f"This code is for {host}.") < out.index("WDJB-MJHT")
    assert ("WARNING" in out) is warns
    if warns:
        assert out.index("WARNING") < out.index("WDJB-MJHT")


def test_the_code_box_has_the_host_line_and_the_warning_before_the_code():
    static = ROOT / "tally_bridge" / "setup" / "static"
    html = (static / "setup.html").read_text(encoding="utf-8")
    code = html.index('id="link-code"')
    assert html.index('id="link-host-warning"') < code
    assert html.index('id="link-host-line"') < code
    script = (static / "setup.js").read_text(encoding="utf-8")
    assert 'text("link-host", s.link.host || "")' in script
    assert '$("link-host-warning").hidden = !s.link.other_host' in script


def test_a_trailing_dot_names_the_same_host(build):
    build("aroh", "https://" + HOSTS["aroh"])
    dotted = "https://" + HOSTS["aroh"] + "."
    assert st.link_host(dotted) == HOSTS["aroh"]
    assert not st.is_other_link_host(dotted)


def test_a_long_host_wraps_on_the_code_card():
    # The card hides what overflows, so an unwrapped host loses its end.
    css = (ROOT / "tally_bridge" / "setup" / "static" / "setup.css").read_text(encoding="utf-8")
    rules = re.findall(r"#link-host\s*\{([^}]*)\}", css)
    assert any("overflow-wrap: anywhere" in body for body in rules)


# --- The diagnostics --------------------------------------------------------------


def test_the_diagnostics_hold_the_host_and_nothing_else_of_the_url():
    block = diagnostics.build_diagnostics(
        version=__version__,
        link_url="https://someone:hunter2@box.example:8443/a/path?k=abc123#part",
    )
    assert "\nLink host: box.example\n" in block
    for word in ("someone", "hunter2", "8443", "path", "abc123", "part", "https"):
        assert word not in block, word
    assert "\nLink host: not known\n" in diagnostics.build_diagnostics(version=__version__)


# --- One version, and no reuse ----------------------------------------------------


def test_the_version_has_one_source():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in project["project"]
    assert project["project"]["dynamic"] == ["version"]
    assert project["tool"]["hatch"]["version"]["path"] == "tally_bridge/__init__.py"
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    for path in (
        "installer/build.ps1",
        "installer/macos/build_macos.sh",
        "installer/macos/connector_macos.spec",
    ):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert "__version__" in text, path
        assert not re.search(r"""["']\d+\.\d+\.\d+["']""", text), path
    workflow = (REPO / ".github/workflows/tally-bridge-installer.yml").read_text(encoding="utf-8")
    assert "pyproject.toml" not in workflow
    assert workflow.count("is not the source version") == 2


def _pins() -> list[dict]:
    return [
        json.loads((REPO / "deploy" / box / "connector_dist.json").read_text(encoding="utf-8"))
        for box in ("gcp", "hostinger")
    ]


def _dist_json(
    tmp_path: Path, pin: dict, sha: str, version: str, artifact: str | None = None
) -> subprocess.CompletedProcess:
    kind = ["--artifact", artifact] if artifact else []
    return subprocess.run(
        [
            sys.executable, str(SCRIPT), "dist-json", *kind,
            "--brand", pin["brand"], "--link-url", pin["link_url"], "--version", version,
            "--sha256", sha, "--size", "42", "--commit", "deadbeef", "--run-id", "7",
            "--out", str(tmp_path / "dist.json"),
        ],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("pin", _pins(), ids=lambda p: p["brand"])
def test_a_build_refuses_a_published_version_with_another_sha(tmp_path, pin):
    bad = _dist_json(tmp_path, pin, "ab" * 32, pin["version"])
    assert bad.returncode != 0 and "Raise __version__" in bad.stderr
    assert not (tmp_path / "dist.json").exists()
    assert _dist_json(tmp_path, pin, pin["sha256"], pin["version"]).returncode == 0
    assert _dist_json(tmp_path, pin, "ab" * 32, "999.0.0").returncode == 0


@pytest.mark.parametrize("pin", _pins(), ids=lambda p: p["brand"])
def test_each_artifact_kind_compares_only_with_a_pin_of_its_kind(tmp_path, pin):
    # The pins hold the Windows .exe, so a .pkg of the same version must build.
    assert pin["asset_url"].endswith(".exe")
    windows = _dist_json(tmp_path, pin, "ab" * 32, pin["version"], "windows")
    assert windows.returncode != 0 and "Raise __version__" in windows.stderr
    macos = _dist_json(tmp_path, pin, "ab" * 32, pin["version"], "macos")
    assert macos.returncode == 0, macos.stderr


def test_each_job_names_its_artifact_kind():
    text = (REPO / ".github/workflows/tally-bridge-installer.yml").read_text(encoding="utf-8")
    assert "dist-json --artifact windows " in text
    assert "--artifact macos --brand" in text


@pytest.mark.parametrize(("box", "key"), [("gcp", "aroh"), ("hostinger", "metorite")])
def test_the_pin_command_refuses_a_published_version_with_another_sha(tmp_path, box, key):
    path = tmp_path / "connector_dist.json"
    shutil.copy(REPO / "deploy" / box / "connector_dist.json", path)
    before = path.read_text(encoding="utf-8")
    pin = json.loads(before)
    record = tmp_path / "dist-windows.json"
    record.write_text(
        json.dumps({
            "brand": key, "link_url": pin["link_url"], "version": pin["version"],
            "sha256": "ab" * 32, "size": 42,
        }),
        encoding="utf-8",
    )
    done = subprocess.run(
        [
            sys.executable, str(SCRIPT), "pin", "--record", str(record),
            "--asset-url", pin["asset_url"], "--pin-file", str(path),
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode != 0 and "Raise __version__" in done.stderr
    assert path.read_text(encoding="utf-8") == before
