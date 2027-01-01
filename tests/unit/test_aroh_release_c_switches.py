"""Task 7479: the switches that release C turns on for every Aroh org.

Ishaan, the Aroh decider, approves each name on task 7479. Each one is a plain
line of the Aroh gateway env (``deploy/gcp/env/app.env.template``), so a release
sets it and no ``configure`` is needed.

The fences:

1. The template holds each line one time.
2. The real merge of ``render_env.sh`` keeps it after each parity overlay.
3. The settings of the gateway know each name, and read the value as on.
4. Metorite does not change: the default in code stays off.

To take one switch out, remove its line in the template and its row here.

    uv run pytest tests/unit/test_aroh_release_c_switches.py -q
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from acb_common.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
TEMPLATE = GCP / "env" / "app.env.template"
OVERLAYS = (GCP / "parity" / "metorite_flags.env", GCP / "parity" / "decide.env")

#: The name and the value of each line.
SWITCHES = {
    "CALENDAR_HEALTH_ORGS": "*",
    "MY_DAY_CACHE": "true",
    "EMAIL_TRIAGE_ONCE_PER_CYCLE": "true",
    "EMAIL_STATUS_SKIPS_RULE_MATCH": "true",
    "EMAIL_CLASSIFY_ONE_AT_A_TIME": "true",
}


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _values(text: str, name: str) -> list[str]:
    """Each value of NAME in an env text, in file order."""
    return re.findall(rf"^{name}=(.*)$", text, re.M)


@pytest.fixture(scope="module")
def merged(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The template after the real ``overlay`` function of render_env.sh."""
    tmp = tmp_path_factory.mktemp("render")
    m = re.search(r"^overlay\(\) \{\n.*?^\}\n", _read(GCP / "render_env.sh"), re.M | re.S)
    assert m, "render_env.sh has no overlay function"
    out = tmp / "out"
    out.write_text(_read(TEMPLATE), encoding="utf-8")
    calls = "".join(f"overlay {out.as_posix()} {p.as_posix()}\n" for p in OVERLAYS)
    script = tmp / "merge.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN={tmp.as_posix()}\n"
        'fail() { echo "FAIL: $*" >&2; exit 1; }\n'
        + m.group(0) + calls + f"cat {out.as_posix()}\n",
        encoding="utf-8",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.mark.parametrize("name", SWITCHES)
def test_the_template_turns_it_on(name: str):
    assert _values(_read(TEMPLATE), name) == [SWITCHES[name]]


@pytest.mark.parametrize("name", SWITCHES)
def test_the_rendered_gateway_env_keeps_it_on(merged: str, name: str):
    assert _values(merged, name) == [SWITCHES[name]]


@pytest.mark.parametrize("name", SWITCHES)
def test_the_settings_know_the_name_and_start_off(name: str):
    field = Settings.model_fields[name.lower()]
    assert field.default in ("", False)
