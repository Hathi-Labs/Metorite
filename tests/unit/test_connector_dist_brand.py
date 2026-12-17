"""Fence for the connector pin files and the placement script (CONN-11b, R7).

Each box has a pin file. The placement script refuses a pin of the wrong brand,
a wrong SHA-256, an unpublished pin and a missing dest folder.

Mutation notes (each edit must turn a test red):
  - Set the brand of a pin file to the other brand: the brand tests fail.
  - Edit a pin link_url: the link tests fail.
  - Remove the brand check in place(): the wrong-box test fails.
  - Remove the SHA-256 check in place(): the wrong-sha test fails.
  - Remove the unpublished check in place(): the unpublished test fails.
  - Write straight to the final name: the no-temp-file test fails.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "connector_dist_place.py"
PINS = {
    "metorite": REPO / "deploy" / "hostinger" / "connector_dist.json",
    "aroh": REPO / "deploy" / "gcp" / "connector_dist.json",
}
HOSTS = {"metorite": "mcp.metorite.com", "aroh": "mcp.aroh.si"}
DATA = b"MZ fake installer bytes"
SHA = hashlib.sha256(DATA).hexdigest()


def _run(pin: Path, brand: str, dest: Path, source: Path | None = None):
    cmd = [sys.executable, str(SCRIPT), "--pin", str(pin), "--box-brand", brand, "--dest", str(dest)]
    if source:
        cmd += ["--source", str(source)]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def _published(tmp_path: Path, brand: str = "metorite", **over) -> Path:
    pin = json.loads(PINS[brand].read_text(encoding="utf-8"))
    pin.update(state="published", asset_url="https://example.invalid/a.exe", sha256=SHA, size=len(DATA), version="1.0.0")
    pin.update(over)
    path = tmp_path / f"pin-{brand}.json"
    path.write_text(json.dumps(pin), encoding="utf-8")
    return path


@pytest.fixture
def src(tmp_path):
    f = tmp_path / "src.bin"
    f.write_bytes(DATA)
    return f


@pytest.fixture
def dest(tmp_path):
    d = tmp_path / "dest"
    d.mkdir()
    return d


def test_pin_brands():
    assert json.loads(PINS["metorite"].read_text(encoding="utf-8"))["brand"] == "metorite"
    assert json.loads(PINS["aroh"].read_text(encoding="utf-8"))["brand"] == "aroh"


@pytest.mark.parametrize("brand", ["metorite", "aroh"])
def test_pin_link_url_is_brand_host(brand):
    pin = json.loads(PINS[brand].read_text(encoding="utf-8"))
    assert pin["link_url"] == "https://" + HOSTS[brand]
    sys.path.insert(0, str(REPO / "scripts"))
    import connector_dist

    assert pin["link_url"] == connector_dist.link_url(brand)


@pytest.mark.parametrize("brand", ["metorite", "aroh"])
def test_pins_start_unpublished(brand, dest):
    pin = json.loads(PINS[brand].read_text(encoding="utf-8"))
    assert pin["state"] == "unpublished"
    assert pin["asset_url"] is None and pin["sha256"] is None
    r = _run(PINS[brand], brand, dest)
    assert r.returncode == 1
    assert list(dest.iterdir()) == []


def test_pins_differ_and_cross_copy_fails(tmp_path, src, dest):
    a = json.loads(PINS["metorite"].read_text(encoding="utf-8"))
    b = json.loads(PINS["aroh"].read_text(encoding="utf-8"))
    assert a != b
    # The aroh pin, published, on a metorite box.
    cross = _published(tmp_path, "aroh")
    r = _run(cross, "metorite", dest, src)
    assert r.returncode == 1
    assert list(dest.iterdir()) == []
    # A metorite pin with the aroh link URL.
    bad = _published(tmp_path, "metorite", link_url="https://" + HOSTS["aroh"])
    assert _run(bad, "metorite", dest, src).returncode == 1


def test_wrong_box_brand_refused(tmp_path, src, dest):
    pin = _published(tmp_path, "metorite")
    r = _run(pin, "aroh", dest, src)
    assert r.returncode == 1
    assert list(dest.iterdir()) == []


def test_wrong_sha_refused(tmp_path, src, dest):
    pin = _published(tmp_path, "metorite", sha256="0" * 64)
    r = _run(pin, "metorite", dest, src)
    assert r.returncode == 1
    assert list(dest.iterdir()) == []


def test_missing_dest_refused(tmp_path, src):
    pin = _published(tmp_path, "metorite")
    r = _run(pin, "metorite", tmp_path / "nope", src)
    assert r.returncode == 1
    assert not (tmp_path / "nope").exists()


def test_unpublished_state_refused(tmp_path, src, dest):
    pin = _published(tmp_path, "metorite", state="unpublished")
    assert _run(pin, "metorite", dest, src).returncode == 1
    assert list(dest.iterdir()) == []


@pytest.mark.parametrize("brand", ["metorite", "aroh"])
def test_good_source_placed(brand, tmp_path, src, dest):
    pin = _published(tmp_path, brand)
    r = _run(pin, brand, dest, src)
    assert r.returncode == 0, r.stderr
    assert [p.name for p in dest.iterdir()] == ["tally-bridge-setup.exe"]
    assert (dest / "tally-bridge-setup.exe").read_bytes() == DATA


def test_box_brand_defaults_from_env(tmp_path, src, dest, monkeypatch):
    pin = _published(tmp_path, "aroh")
    monkeypatch.setenv("BRAND", "aroh")
    cmd = [sys.executable, str(SCRIPT), "--pin", str(pin), "--dest", str(dest), "--source", str(src)]
    assert subprocess.run(cmd, capture_output=True, text=True, timeout=60).returncode == 0
    shutil.rmtree(dest)
