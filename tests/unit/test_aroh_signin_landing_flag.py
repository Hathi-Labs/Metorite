"""Task 6733: ``SIGNIN_LANDING_ENABLED`` on an Aroh box.

The rules (R7):

1. One metadata key, ``aroh-signin-landing``, renders both sides, so the
   workbench and the gateway agree. A missing key is off.
2. ⚠️ The landing refuses every person on a box with no Console deployment
   key. So the render keeps it off until this boot proved the arm.
3. Only the Aroh production conf sets it (Ishaan, 2026-12-28, task 6733). No
   other conf file and no Metorite deploy file does.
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
LINE = "SIGNIN_LANDING_ENABLED={{var:SIGNIN_LANDING}}"


def _block() -> str:
    text = _read(GCP / "render_env.sh")
    start = text.index('signin_landing="$(md_key instance/attributes/aroh-signin-landing)"')
    return text[start:text.index("\n# ", start)]


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("key", "armed", "want"), [
    ("on", "true", "true"), ("on", "false", "false"), ("off", "true", "false"),
    ("", "true", "false"), ("true", "true", "FAIL"), ("ON", "true", "FAIL")])
def test_the_key_turns_the_landing_on_only_with_a_proven_arm(key: str, armed: str, want: str) -> None:
    script = ("set -euo pipefail\nfail() { echo FAIL; exit 1; }\nnote() { :; }\n"
              f"md_key() {{ printf '%s' '{key}'; }}\ncc_router_depl={armed}\n"
              + _block() + '\necho "$signin_landing"\n')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == want, r.stderr


def test_the_guard_runs_after_the_arm_is_known_and_before_the_render() -> None:
    text = _read(GCP / "render_env.sh")
    arm = text.index("cc_router_depl=true")
    guard = text.index('if [ "$signin_landing" = true ] && [ "$cc_router_depl" != true ]; then')
    assert arm < guard < text.index('[SIGNIN_LANDING]="${signin_landing:-false}"')


@needs_bash4
@pytest.mark.parametrize("value", ["true", "false", None])
def test_both_env_files_get_the_same_value(tmp_path: Path, value: str | None) -> None:
    r, out = par._render_with(tmp_path, "on", "on",
                              pre=f"signin_landing={value}\n" if value else "")
    assert r.returncode == 0, r.stderr
    for f in (out / ".env", out / "workbench" / "control_plane" / ".env.local"):
        assert _env_of(f)["SIGNIN_LANDING_ENABLED"] == (value or "false"), f


def test_infra_always_writes_the_key_and_it_defaults_off() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-signin-landing=${AROH_SIGNIN_LANDING:-off}"' in infra
    assert "AROH_SIGNIN_LANDING must be on or off" in infra
    for name in ("app.env.template", "workbench.env.local.template"):
        assert LINE in _read(GCP / "env" / name).splitlines(), name


def test_only_aroh_production_has_it_on() -> None:
    on = {c.name for c in GCP.glob("*.conf") if _env_of(c).get("AROH_SIGNIN_LANDING", "off") != "off"}
    assert on == {"gcp.prod.conf"}
    assert _env_of(GCP / "gcp.prod.conf")["AROH_SIGNIN_LANDING"] == "on"
    for path in (ROOT / "deploy" / "hostinger").rglob("*"):
        if path.is_file():
            assert "SIGNIN_LANDING" not in path.read_text(encoding="utf-8", errors="ignore"), path
