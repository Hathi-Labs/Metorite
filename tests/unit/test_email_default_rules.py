"""The flag of task 5636: the default email rules run by default.

Spec: ``email_app_master_plan.md`` §12.3.13.7 (owner 2026-12-08). The R8
proof of the seed, the Auto-run read and the backfill is
``test_email_default_rules_r8.py``. This file holds the flag only.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from acb_common.settings import Settings, get_settings
from gateway.routes.email.automation import rules

ROOT = Path(__file__).resolve().parents[2]
ORG = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_default_rules_orgs", value)


def test_the_default_is_empty_and_off(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings.model_fields["email_default_rules_orgs"].default == ""
    _flag(monkeypatch, "")
    assert rules.default_rules_on(ORG) is False


def test_a_listed_org_and_star(monkeypatch: pytest.MonkeyPatch) -> None:
    _flag(monkeypatch, f"{OTHER}, {ORG.upper()}")
    assert rules.default_rules_on(ORG) is True
    _flag(monkeypatch, OTHER)
    assert rules.default_rules_on(ORG) is False
    _flag(monkeypatch, "*")
    assert rules.default_rules_on(ORG) is True


def test_no_org_under_a_list_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _flag(monkeypatch, ORG)
    assert rules.default_rules_on(None) is False


def test_a_fault_reads_off(monkeypatch: pytest.MonkeyPatch) -> None:
    import acb_common

    def _boom() -> None:
        raise RuntimeError("settings fault")

    monkeypatch.setattr(acb_common, "get_settings", _boom)
    assert rules.default_rules_on(ORG) is False


def test_the_flag_reloads_and_stays_operator_only() -> None:
    from acb_common.env_guard import is_platform_env
    from gateway import flag_reload as fr

    assert fr.reloadable("EMAIL_DEFAULT_RULES_ORGS")
    assert is_platform_env("EMAIL_DEFAULT_RULES_ORGS")
    doc = (ROOT / "docs" / "flag_reload.md").read_text(encoding="utf-8")
    assert "`EMAIL_DEFAULT_RULES_ORGS`" in doc and "default_rules_on" in doc
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "\nEMAIL_DEFAULT_RULES_ORGS=\n" in example


def test_no_module_reads_the_setting_but_its_one_reader() -> None:
    hits = []
    for base in (ROOT / "packages", ROOT / "apps"):
        for p in base.rglob("*.py"):
            if ".venv" in p.parts:
                continue
            if "email_default_rules_orgs" in p.read_text(encoding="utf-8", errors="replace"):
                hits.append(p.relative_to(ROOT).as_posix())
    assert sorted(hits) == [
        "apps/services/gateway/gateway/routes/email/automation/rules.py",
        "packages/acb_common/acb_common/flag_registry.py",
    ]


def test_one_seeder_and_one_writer_of_the_mark() -> None:
    """``_seed_preset_rules`` stays the one seeder. Only
    ``seed_presets_once`` writes ``preset_rules_seeded_at``."""
    hits = []
    for p in (ROOT / "apps").rglob("*.py"):
        if ".venv" in p.parts:
            continue
        src = p.read_text(encoding="utf-8", errors="replace")
        if "SET preset_rules_seeded_at" in src:
            hits.append(p.relative_to(ROOT).as_posix())
    assert hits == ["apps/services/gateway/gateway/routes/email/automation/rules.py"]
    script = (ROOT / "scripts" / "seed_default_email_rules.py").read_text(encoding="utf-8")
    assert "seed_presets_once" in script
    assert "INSERT INTO email_rules" not in script
    assert "preset_rules_seeded_at =" not in script
    # Review P2: no option seeds an org that the flag does not list.
    assert "ignore" not in script.lower()
