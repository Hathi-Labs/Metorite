"""Task 6428: the approval mark of a Needs Reply mail is on for Aroh.

Ishaan approved it on 2026-12-29 for every Aroh org. The Aroh gateway env holds
``EMAIL_APPROVAL_ASK_ORGS=*`` (``deploy/gcp/env/app.env.template``).

The fences:

1. The template holds the line one time, and the real reader takes it as on.
2. The real merge of ``render_env.sh`` keeps it after each parity overlay.
3. The merged env also decides the thread status, which the mark needs.
4. Metorite does not change: the default of the settings field stays empty.
"""
from __future__ import annotations

import re
import subprocess
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
TEMPLATE = GCP / "env" / "app.env.template"
OVERLAYS = (GCP / "parity" / "metorite_flags.env", GCP / "parity" / "decide.env")
NAME = "EMAIL_APPROVAL_ASK_ORGS"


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


def test_the_template_turns_the_mark_on():
    assert _values(_read(TEMPLATE), NAME) == ["*"]


def test_the_rendered_gateway_env_keeps_the_mark_on(merged: str):
    assert _values(merged, NAME) == ["*"]


def test_the_rendered_gateway_env_decides_the_thread_status(merged: str):
    (modes,) = _values(merged, "DECIDE_FEATURE_MODES")
    assert "email.thread_status=on" in modes.split(",")


def test_the_real_reader_takes_the_value_as_on(monkeypatch: pytest.MonkeyPatch):
    from acb_common import get_settings
    from gateway.routes.email.automation import approval_ask

    (value,) = _values(_read(TEMPLATE), NAME)
    org = str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "email_approval_ask_orgs", "")
    assert approval_ask.approval_ask_on(org) is False
    monkeypatch.setattr(get_settings(), "email_approval_ask_orgs", value)
    assert approval_ask.approval_ask_on(org) is True


def test_the_metorite_default_stays_empty():
    from acb_common import get_settings

    assert type(get_settings()).model_fields["email_approval_ask_orgs"].default == ""
