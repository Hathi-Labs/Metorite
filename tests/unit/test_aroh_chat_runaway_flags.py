"""Fence for the limits of one chat answer on Aroh only (task 6367, R7).

Ishaan, Aroh decider, decided on 2026-12-17: the hand-off guard and the step
limit are on for every org of every Aroh box, and the spend limit too, at
USD 0.50 for one answer (task 6367 comment bf3e50f5). Metorite keeps all
three off. So the code defaults are off, and only the Aroh gateway template
turns them on.

This file reads the env files only. It reads no box and no secret.

Mutation notes (each edit must turn a test red):
  - Drop or narrow CHAT_HANDOFF_GUARD_ORGS or CHAT_STEP_LIMIT_ORGS in the
    Aroh template: the template test fails.
  - Blank or narrow CHAT_SPEND_LIMIT_ORGS, or change its USD: the template
    test fails.
  - Give a flag a default other than empty: the default test fails.
  - Set one of the keys in a parity overlay or in the local production
    flags: the Metorite test fails.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "deploy" / "gcp" / "env" / "app.env.template"
PARITY = REPO / "deploy" / "gcp" / "parity"
PROD_FLAGS = REPO / "scripts" / "dev_up" / "prod_flags.env"

KEYS = (
    "CHAT_HANDOFF_GUARD_ORGS",
    "CHAT_STEP_LIMIT_ORGS",
    "CHAT_STEP_LIMIT",
    "CHAT_SPEND_LIMIT_ORGS",
    "CHAT_SPEND_LIMIT_USD",
)


def _assignments(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.split(":", 1)[-1].strip()  # prod_flags.env has <scope>:<NAME>
        out[key] = value.strip()
    return out


def test_the_aroh_template_turns_on_the_guard_and_the_step_limit():
    env = _assignments(TEMPLATE)
    assert env["CHAT_HANDOFF_GUARD_ORGS"] == "*"
    assert env["CHAT_STEP_LIMIT_ORGS"] == "*"
    assert env["CHAT_STEP_LIMIT"] == "20"
    # Ishaan, 2026-12-17, task 6367 comment bf3e50f5: USD 0.50 on Aroh.
    assert env["CHAT_SPEND_LIMIT_ORGS"] == "*"
    assert env["CHAT_SPEND_LIMIT_USD"] == "0.50"


def test_each_flag_is_off_in_the_code():
    from acb_common.settings import Settings

    for name in ("chat_handoff_guard_orgs", "chat_step_limit_orgs", "chat_spend_limit_orgs"):
        assert Settings.model_fields[name].default == "", name
    env = _assignments(REPO / ".env.example")
    for key in ("CHAT_HANDOFF_GUARD_ORGS", "CHAT_STEP_LIMIT_ORGS", "CHAT_SPEND_LIMIT_ORGS"):
        assert env[key] == "", key


@pytest.mark.parametrize(
    "path",
    [PROD_FLAGS, *sorted(PARITY.glob("*.env"))],
    ids=lambda p: p.name,
)
def test_metorite_does_not_turn_them_on(path: Path):
    if not path.exists():
        pytest.skip(f"{path.name} is not in this checkout")
    env = _assignments(path)
    assert not [key for key in KEYS if key in env], path.name


def test_the_reload_takes_each_org_list():
    from gateway import flag_reload

    for key in ("CHAT_HANDOFF_GUARD_ORGS", "CHAT_STEP_LIMIT_ORGS", "CHAT_SPEND_LIMIT_ORGS"):
        assert flag_reload.reloadable(key), key
