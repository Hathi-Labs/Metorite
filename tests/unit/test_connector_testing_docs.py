"""CONN-5 (task 5632): the two test-kit pages of the connector.

``TESTING-windows.md`` and ``TESTING-macos.md`` tell a tester how to get a
build and check it. This fence reads the two files, and it fails when a page
loses its STE tier line, names another workflow file or artifact, or links to
a file that does not exist. Spec: integrations_console.md section 3.8.16.6.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "apps" / "connectors" / "tally_bridge"
WORKFLOW = "tally-bridge-installer.yml"
PAGES = {
    "TESTING-windows.md": ("connector-windows", "connector-checksums", "SHA256SUMS.txt"),
    "TESTING-macos.md": ("connector-macos", "connector-checksums", "SHA256SUMS.txt"),
}
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_exists_and_is_strict_ste(name: str) -> None:
    assert (ROOT / name).is_file(), name
    assert "<!-- ste-tier: strict -->" in _read(name)


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_names_the_workflow_and_the_artifacts(name: str) -> None:
    text = _read(name)
    assert WORKFLOW in text
    for artifact in PAGES[name]:
        assert artifact in text, (name, artifact)


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_relative_links_resolve(name: str) -> None:
    targets = [t for t in LINK.findall(_read(name)) if not re.match(r"^[a-z]+:", t)]
    assert targets, f"{name} links to no file"
    for target in targets:
        path = target.split("#", 1)[0]
        assert (ROOT / path).resolve().exists(), (name, target)


def test_macos_page_names_the_uninstall_and_the_gatekeeper_steps() -> None:
    text = _read("TESTING-macos.md")
    assert "uninstall-macos" in text
    assert "Gatekeeper" in text and "Open Anyway" in text
    assert "shasum -a 256" in text


def test_windows_page_names_smartscreen_and_get_filehash() -> None:
    text = _read("TESTING-windows.md")
    assert "Run anyway" in text and "More info" in text
    assert "Get-FileHash -Algorithm SHA256" in text
