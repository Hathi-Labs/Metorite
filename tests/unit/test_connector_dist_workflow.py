"""The installer workflow takes its link URL from the brand (CONN-11a, task 6372).

Fence: this file. It reads the real workflow and the real BRANDS table.
A build for one brand must never pair with the host of another brand.

Mutation notes. Each change below turns a test red:
- Add a ``link_url`` input back to the workflow: the input set test fails.
- Change ``mcp_host`` of ``aroh`` in brand.py: the derived URL no longer
  matches the host that the script prints for the brand, and the pinned
  host test fails.
- Hard-code ``https://mcp.metorite.com`` in a job: the hard-code test fails.
- Drop ``dist-windows.json`` or ``dist-macos.json`` from an upload: the
  artifact test fails.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from acb_common.brand import BRANDS

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "tally-bridge-installer.yml"
SCRIPT = REPO / "scripts" / "connector_dist.py"


def _flow() -> dict:
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_the_workflow_inputs_are_brand_version_and_publish():
    inputs = _flow()[True]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"brand", "version", "publish"}
    # The brand choice is the brand table, no more and no less.
    assert set(inputs["brand"]["options"]) == set(BRANDS)


def test_no_job_hard_codes_a_brand_host():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "inputs.link_url" not in text
    for brand in BRANDS.values():
        assert brand.mcp_host not in text, brand.mcp_host


@pytest.mark.parametrize("brand", sorted(BRANDS))
def test_the_script_prints_the_host_of_the_brand(brand):
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "link-url", brand],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert out == "https://" + BRANDS[brand].mcp_host
    other = [b for b in BRANDS if b != brand]
    assert all(out != "https://" + BRANDS[o].mcp_host for o in other)


def test_a_dist_record_refuses_a_link_url_of_another_brand(tmp_path):
    def run(brand: str, url: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "dist-json",
                "--brand",
                brand,
                "--link-url",
                url,
                "--version",
                "1.2.3",
                "--sha256",
                "ab" * 32,
                "--size",
                "42",
                "--commit",
                "deadbeef",
                "--run-id",
                "7",
                "--out",
                str(tmp_path / f"{brand}.json"),
            ],
            capture_output=True,
            text=True,
        )

    for brand, other in (("aroh", "metorite"), ("metorite", "aroh")):
        bad = run(brand, "https://" + BRANDS[other].mcp_host)
        assert bad.returncode != 0
        assert not (tmp_path / f"{brand}.json").exists()
        good = run(brand, "https://" + BRANDS[brand].mcp_host)
        assert good.returncode == 0, good.stderr
        record = json.loads((tmp_path / f"{brand}.json").read_text(encoding="utf-8"))
        assert record == {
            "brand": brand,
            "link_url": "https://" + BRANDS[brand].mcp_host,
            "version": "1.2.3",
            "sha256": "ab" * 32,
            "size": 42,
            "commit": "deadbeef",
            "run_id": "7",
        }


def test_each_job_derives_the_link_url_and_uploads_its_dist_record():
    jobs = _flow()["jobs"]
    for job, record in (("windows", "dist-windows.json"), ("macos", "dist-macos.json")):
        steps = jobs[job]["steps"]
        (link,) = [s for s in steps if s.get("id") == "link"]
        assert "connector_dist.py link-url" in link["run"]
        # The link step runs before the build step.
        names = [s.get("name", "") for s in steps]
        assert names.index(link["name"]) < min(
            i for i, n in enumerate(names) if n.startswith("Build the")
        )
        run = "\n".join(s.get("run", "") for s in steps)
        assert "connector_dist.py dist-json" in run
        assert record in run
        (upload,) = [s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@")]
        assert record in upload["with"]["path"]
    text = WORKFLOW.read_text(encoding="utf-8")
    assert len(re.findall(r"steps\.link\.outputs\.link_url", text)) == 4


def test_the_publish_job_is_gated_and_never_overwrites():
    flow = _flow()
    inputs = flow[True]["workflow_dispatch"]["inputs"]
    assert inputs["publish"]["type"] == "boolean" and inputs["publish"]["default"] is False
    jobs = flow["jobs"]
    job = jobs["publish"]
    assert "inputs.publish" in job["if"]
    assert job["needs"] == ["windows"]
    # Write access sits on the publish job only.
    assert job["permissions"] == {"contents": "write"}
    assert flow["permissions"] == {"contents": "read"}
    assert [n for n, j in jobs.items() if "permissions" in j] == ["publish"]
    run = "\n".join(s.get("run", "") for s in job["steps"])
    assert 'tag="connector-${version}-${BRIDGE_BRAND}"' in run
    assert "gh release create" in run
    for word in ("--clobber", "gh release upload", "gh release edit", "--force"):
        assert word not in run, word
    assert "ConnectorSetup-${version}.exe" in run
    assert "unsigned" in run.lower() or "UNSIGNED" in run
    (up,) = [s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert up["with"]["name"] == "connector-pin-${{ inputs.brand }}"
    # Each action pins a tag, the same as the other jobs.
    for step in job["steps"]:
        if "uses" in step:
            assert re.search(r"@v\d+(\.\d+)*$", step["uses"]), step["uses"]


def test_publish_checks_fail_closed_and_hash_the_file():
    """Mutation: go back to `> /dev/null 2>&1` checks and this test fails."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "release not found" in text
    assert "HTTP 404" in text
    assert 'sha256sum "$file"' in text
