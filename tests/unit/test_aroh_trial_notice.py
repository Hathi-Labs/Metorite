"""Task 6959: Aroh hides the free-trial notice while it is free. Metorite shows it.

Only the workbench server reads ``TRIAL_NOTICE_HIDDEN``. The rule that it hides
the state ``trial`` alone is in ``accountStateBanner.test.ts``.
"""
from __future__ import annotations

from pathlib import Path

from tests.unit.test_aroh_self_signup import _env_of

ROOT = Path(__file__).resolve().parents[2]
NAME = "TRIAL_NOTICE_HIDDEN"


def test_the_aroh_workbench_template_turns_it_on() -> None:
    template = ROOT / "deploy" / "gcp" / "env" / "workbench.env.local.template"
    assert _env_of(template)[NAME] == "true"


def test_no_metorite_deploy_file_names_it() -> None:
    paths = [ROOT / ".env.example", ROOT / "scripts" / "vps_apply.sh", ROOT / "scripts" / "dev_up.sh"]
    for folder in (ROOT / "deploy" / "hostinger", ROOT / "scripts" / "dev_up"):
        paths += [p for p in folder.rglob("*") if p.is_file() and p.suffix != ".pyc"]
    assert len(paths) > 3
    for path in paths:
        assert NAME not in path.read_text(encoding="utf-8", errors="ignore"), path
