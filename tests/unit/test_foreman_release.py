"""Fences of a Foreman release (metorite_forge.md §22.5, task 7340).

The program and its app are one release, so they have one version. The keys that sign an update are public, there are
at most two, and no private key is near them. `affected_tests.py` finds this file by the full paths that it names:
`apps/connectors/foreman_app/Cargo.toml` and `apps/connectors/foreman_app/Cargo.lock`.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "apps" / "connectors" / "foreman"
APP = ROOT / "apps" / "connectors" / "foreman_app"
UPDATE = ENGINE / "src" / "selfupdate"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_program_and_the_app_have_one_version() -> None:
    home = json.loads(_text(ENGINE / "package.json"))["version"]
    assert re.fullmatch(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})", home), "an update reads three numbers"
    package = tomllib.loads(_text(APP / "Cargo.toml"))["package"]
    assert package["version"] == home
    locked = [p for p in tomllib.loads(_text(APP / "Cargo.lock"))["package"] if p["name"] == package["name"]]
    assert [p["version"] for p in locked] == [home]
    # Tauri takes the version of Cargo.toml when its own file names none.
    assert "version" not in json.loads(_text(APP / "tauri.conf.json"))


def test_the_pinned_keys_are_public_and_at_most_two() -> None:
    text = _text(UPDATE / "keys.mjs")
    found = re.search(r"^export const UPDATE_KEYS = Object\.freeze\(\[(.*?)\]\);$", text, re.M | re.S)
    assert found, "one frozen list"
    keys = re.findall(r"'([^']*)'", found[1])
    assert len(keys) <= 2
    assert len(set(keys)) == len(keys)
    assert all(re.fullmatch(r"[0-9a-f]{64}", k) for k in keys)
    # Each long hex value of the file is in that list, so no other value of a key is there.
    assert re.findall(r"[0-9a-fA-F]{64,}", text) == keys


def test_no_private_key_is_in_the_program() -> None:
    built = {"target", "node_modules", "gen"}
    files = [p for d in (ENGINE, APP) for p in d.rglob("*") if p.is_file() and not built & set(p.relative_to(d).parts)]
    assert len(files) > 40, "the scan finds the files"
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not re.search(r"BEGIN (?:[A-Z]+ )?PRIVATE KEY|302e020100300506032b6570|MC4CAQAwBQYDK2VwBCIE", text), path


def test_the_keys_of_foreman_sign_no_other_product() -> None:
    other = _text(ROOT / "apps/connectors/tally_bridge/tally_bridge/update/pinned.py")
    ours = set(re.findall(r"[0-9a-f]{64}", _text(UPDATE / "keys.mjs")))
    assert not ours & set(re.findall(r"[0-9a-f]{64}", other))
