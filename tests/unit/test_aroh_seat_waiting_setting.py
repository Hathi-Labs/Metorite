"""Task 6956: ``SEAT_WAITING_ORGS`` on an Aroh box.

The rules (R7):

1. The metadata key ``aroh-seat-waiting`` renders ``*`` or an empty value in
   the gateway env. A missing key is off.
2. ⚠️ Never the landing alone (``signin_and_joining.md`` §4.8). ``infra.sh``
   refuses ``AROH_SIGNIN_LANDING=on`` without ``AROH_SEAT_WAITING=on``.
3. Only the Aroh production conf has it on (Ishaan, 2026-12-28, task 6733).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit import test_aroh_metorite_parity as par
from tests.unit.test_aroh_self_signup import _env_of, _read, needs_bash4

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _run(script: str) -> str:
    r = subprocess.run(["bash", "-c", "set -euo pipefail\nfail() { echo FAIL; exit 1; }\n" + script],
                       capture_output=True, text=True, timeout=30, check=False)
    return r.stdout.strip() or r.stderr


@needs_bash
@pytest.mark.parametrize(("key", "want"), [
    ("on", "[*]"), ("off", "[]"), ("", "[]"), ("*", "FAIL"), ("ON", "FAIL")])
def test_the_key_renders_every_org_or_none(key: str, want: str) -> None:
    text = _read(GCP / "render_env.sh")
    start = text.index('seat_waiting="$(md_key instance/attributes/aroh-seat-waiting)"')
    block = text[start:text.index("\n# ", start)]
    assert _run(f"md_key() {{ printf '%s' '{key}'; }}\n{block}\necho \"[$seat_waiting_orgs]\"\n") == want


@needs_bash
@pytest.mark.parametrize(("landing", "waiting", "want"), [
    ("on", "", "FAIL"), ("on", "off", "FAIL"), ("on", "on", "ok"),
    ("", "on", "ok"), ("off", "off", "ok"), ("", "", "ok"), ("", "*", "FAIL")])
def test_infra_refuses_the_landing_alone(landing: str, waiting: str, want: str) -> None:
    text = _read(GCP / "infra.sh")
    start = text.index('case "$AROH_SEAT_WAITING" in')
    block = text[start:text.index('case "$AROH_CC_DEPLOYMENT_KEY" in', start)]
    assert "AROH_SIGNIN_LANDING=on needs AROH_SEAT_WAITING=on" in block
    assert _run(f"AROH_SIGNIN_LANDING='{landing}'\nAROH_SEAT_WAITING='{waiting}'\n{block}\necho ok\n") == want


@needs_bash4
@pytest.mark.parametrize(("value", "want"), [("*", "*"), ("", ""), (None, "")])
def test_the_gateway_env_gets_the_value_and_the_workbench_does_not(
    tmp_path: Path, value: str | None, want: str,
) -> None:
    r, out = par._render_with(tmp_path, "on", "on",
                              pre="" if value is None else f"seat_waiting_orgs='{value}'\n")
    assert r.returncode == 0, r.stderr
    assert _env_of(out / ".env")["SEAT_WAITING_ORGS"] == want
    assert "SEAT_WAITING_ORGS" not in _env_of(out / "workbench" / "control_plane" / ".env.local")


def test_infra_always_writes_the_key_and_only_aroh_production_has_it_on() -> None:
    assert 'm="$m,aroh-seat-waiting=${AROH_SEAT_WAITING:-off}"' in _read(GCP / "infra.sh")
    on = {c.name for c in GCP.glob("*.conf") if _env_of(c).get("AROH_SEAT_WAITING", "off") != "off"}
    assert on == {"gcp.prod.conf"}
    assert _env_of(GCP / "gcp.prod.conf")["AROH_SEAT_WAITING"] == "on"
