"""The pin sub-command of scripts/connector_dist.py (CONN-11b, task 6373).

Mutation notes. Each change turns a test red:
- Skip the brand check in ``pin``: the wrong-brand test fails.
- Skip the link URL check: the wrong-link test fails.
- Reorder the keys of the pin file: the key order test fails.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from acb_common.brand import BRANDS

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "connector_dist.py"
PINS = {"metorite": "hostinger", "aroh": "gcp"}
URL = "https://github.com/o/r/releases/download/connector-1.2.3-metorite/MetoriteConnectorSetup-1.2.3.exe"


def _record(tmp_path: Path, brand: str, link_url: str | None = None) -> Path:
    rec = {
        "brand": brand,
        "link_url": link_url or "https://" + BRANDS[brand].mcp_host,
        "version": "1.2.3",
        "sha256": "ab" * 32,
        "size": 42,
        "commit": "deadbeef",
        "run_id": "7",
    }
    path = tmp_path / "dist-windows.json"
    path.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return path


def _pin_copy(tmp_path: Path, brand: str) -> Path:
    dest = tmp_path / "connector_dist.json"
    shutil.copy(REPO / "deploy" / PINS[brand] / "connector_dist.json", dest)
    return dest


def _run(record: Path, pin: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "pin",
            "--record",
            str(record),
            "--asset-url",
            URL,
            "--pin-file",
            str(pin),
        ],
        capture_output=True,
        text=True,
    )


def test_a_good_record_publishes_the_pin(tmp_path):
    pin = _pin_copy(tmp_path, "metorite")
    before = json.loads(pin.read_text(encoding="utf-8"))
    out = _run(_record(tmp_path, "metorite"), pin)
    assert out.returncode == 0, out.stderr
    text = pin.read_text(encoding="utf-8")
    assert text.endswith("}\n") and not text.endswith("\n\n")
    after = json.loads(text)
    assert list(after) == list(before)
    assert after["state"] == "published"
    assert after["asset_url"] == URL
    assert after["sha256"] == "ab" * 32
    assert after["size"] == 42 and after["version"] == "1.2.3"
    assert after["brand"] == "metorite"
    assert after["link_url"] == "https://" + BRANDS["metorite"].mcp_host


def test_a_record_of_another_brand_is_refused(tmp_path):
    pin = _pin_copy(tmp_path, "metorite")
    before = pin.read_text(encoding="utf-8")
    out = _run(_record(tmp_path, "aroh"), pin)
    assert out.returncode != 0
    assert pin.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("brand", sorted(BRANDS))
def test_a_wrong_link_url_is_refused(tmp_path, brand):
    other = next(b for b in BRANDS if b != brand)
    pin = _pin_copy(tmp_path, brand)
    before = pin.read_text(encoding="utf-8")
    out = _run(_record(tmp_path, brand, "https://" + BRANDS[other].mcp_host), pin)
    assert out.returncode != 0
    assert pin.read_text(encoding="utf-8") == before
