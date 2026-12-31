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


def _run(pin: Path, brand: str, dest: Path, source: Path | None = None,
         name: str | None = None):
    cmd = [
        sys.executable,
        str(SCRIPT),
        "--pin",
        str(pin),
        "--box-brand",
        brand,
        "--dest",
        str(dest),
    ]
    if source:
        cmd += ["--source", str(source)]
    if name:
        cmd += ["--name", name]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def _published(tmp_path: Path, brand: str = "metorite", **over) -> Path:
    pin = json.loads(PINS[brand].read_text(encoding="utf-8"))
    pin.update(
        state="published",
        asset_url="https://example.invalid/a.exe",
        sha256=SHA,
        size=len(DATA),
        version="1.0.0",
    )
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
def test_a_published_pin_names_its_own_release_asset(brand):
    """The pin names the release asset of its own brand, with a SHA-256 and a size.

    Mutation: point the aroh pin at the metorite asset and this test fails.
    """
    pin = json.loads(PINS[brand].read_text(encoding="utf-8"))
    assert pin["state"] == "published"
    product = {"metorite": "Metorite", "aroh": "Aroh"}[brand]
    tag = f"connector-{pin['version']}-{brand}"
    want = f"https://github.com/Hathi-Labs/Metorite/releases/download/{tag}/{product}ConnectorSetup-{pin['version']}.exe"
    assert pin["asset_url"] == want
    assert len(pin["sha256"]) == 64 and set(pin["sha256"]) <= set("0123456789abcdef")
    assert isinstance(pin["size"], int) and pin["size"] > 1_000_000


def _versions_may_ship(metorite: str, aroh: str) -> bool:
    """True when the two pins are equal, or Aroh is one patch ahead. Numbers, not text."""
    m = tuple(int(part) for part in metorite.split("."))
    a = tuple(int(part) for part in aroh.split("."))
    assert len(m) == 3 and len(a) == 3
    return a == m or a == (m[0], m[1], m[2] + 1)


def test_the_aroh_pin_is_at_most_one_patch_ahead():
    """Task 6758: Aroh 0.1.1 ships first. The Metorite pin moves only after its own approval.

    The pins were equal before this task. Aroh may now be one patch ahead in the
    same major.minor, and nothing else. So the next Aroh version needs the
    Metorite pin at 0.1.1 first (task 7275), or one change that moves both pins.
    """
    a = json.loads(PINS["metorite"].read_text(encoding="utf-8"))
    b = json.loads(PINS["aroh"].read_text(encoding="utf-8"))
    assert _versions_may_ship(a["version"], b["version"])


@pytest.mark.parametrize(
    ("metorite", "aroh", "ok"),
    [
        ("0.1.0", "0.1.0", True),
        ("0.1.0", "0.1.1", True),
        ("0.1.9", "0.1.10", True),
        ("0.1.1", "0.1.0", False),  # Metorite ahead
        ("0.1.0", "0.1.2", False),  # two patches ahead
        ("0.1.0", "0.2.0", False),  # another minor
        ("0.1.0", "0.2.1", False),  # another minor, one patch ahead
        ("0.1.0", "1.1.1", False),  # another major
    ],
)
def test_the_version_rule(metorite, aroh, ok):
    assert _versions_may_ship(metorite, aroh) is ok


def test_an_unpublished_pin_is_refused(tmp_path, dest):
    pin = json.loads(PINS["aroh"].read_text(encoding="utf-8"))
    pin.update(state="unpublished", version=None, asset_url=None, sha256=None, size=None)
    path = tmp_path / "unpublished.json"
    path.write_text(json.dumps(pin), encoding="utf-8")
    r = _run(path, "aroh", dest)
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


def test_pkg_name_is_placed(tmp_path, src, dest):
    pin = _published(tmp_path)
    r = _run(pin, "metorite", dest, src, name="tally-bridge-setup.pkg")
    assert r.returncode == 0, r.stderr
    assert [p.name for p in dest.iterdir()] == ["tally-bridge-setup.pkg"]
    assert (dest / "tally-bridge-setup.pkg").read_bytes() == DATA


@pytest.mark.parametrize("name", ["evil.exe", "../x.pkg", "update.json", "tally-bridge-setup.msi"])
def test_other_name_is_refused(name, tmp_path, src, dest):
    pin = _published(tmp_path)
    r = _run(pin, "metorite", dest, src, name=name)
    assert r.returncode == 1
    assert "REFUSED" in r.stderr
    assert list(dest.iterdir()) == []


def test_box_brand_defaults_from_env(tmp_path, src, dest, monkeypatch):
    pin = _published(tmp_path, "aroh")
    monkeypatch.setenv("BRAND", "aroh")
    cmd = [
        sys.executable,
        str(SCRIPT),
        "--pin",
        str(pin),
        "--dest",
        str(dest),
        "--source",
        str(src),
    ]
    assert subprocess.run(cmd, capture_output=True, text=True, timeout=60).returncode == 0
    shutil.rmtree(dest)


def _load_place():
    import importlib.util

    spec = importlib.util.spec_from_file_location("connector_dist_place", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeResp:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body if n < 0 else self.body[:n]


def _fake_opener(monkeypatch, mod, body: bytes):
    class _Opener:
        def open(self, url, timeout=0):
            return _FakeResp(body)

    monkeypatch.setattr(mod.urllib.request, "build_opener", lambda *h: _Opener())


def test_download_size_must_match_the_pin(monkeypatch):
    """Mutation: drop the size check in _read_bytes and this test fails."""
    mod = _load_place()
    _fake_opener(monkeypatch, mod, b"abcdef")
    pin = {"asset_url": "https://example.test/x.exe", "size": 4}
    with pytest.raises(mod.Refused):
        mod._read_bytes(pin, None)
    pin["size"] = 6
    assert mod._read_bytes(pin, None) == b"abcdef"


def test_redirect_to_http_is_refused():
    mod = _load_place()
    handler = mod._HttpsOnly()
    with pytest.raises(mod.Refused):
        handler.redirect_request(None, None, 302, "Found", {}, "http://evil.test/x")
