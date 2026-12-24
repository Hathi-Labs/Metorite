"""Task 2874: the act rules of the email pack, behind ``CHAT_ACT_RULES_ORGS``.

Off, the rules of each pack are byte-identical. On for an org, only the
``email`` pack adds the rules. The evals are
``evals/one_assistant_measure/scenarios_2874.py``.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_skills import tool_packs as tp

ORG = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
ENV = Path(__file__).resolve().parents[2] / ".env.example"


@pytest.fixture
def flag(monkeypatch):
    """Set the flag, and bind *ORG* as the tenant of the run."""
    token = bind_tenant(ORG)

    def _set(value: str) -> None:
        monkeypatch.setenv("CHAT_ACT_RULES_ORGS", value)
        get_settings.cache_clear()

    yield _set
    release_tenant(token)
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.mark.parametrize("value", ["", OTHER])
def test_off_the_flag_the_rules_are_byte_identical(flag, value):
    flag(value)
    email = tp.pack("email")
    assert tp.pack_rules(email) == email.rules
    assert "keeps the act" not in email.rules


@pytest.mark.parametrize("value", ["*", f"{OTHER}, {ORG.upper()}"])
def test_on_the_flag_only_the_email_pack_adds_the_rules(flag, value):
    flag(value)
    email = tp.pack("email")
    assert tp.pack_rules(email) == email.rules + tp._EMAIL_ACT_RULES
    setup = tp.pack("email-setup")
    assert tp.pack_rules(setup) == setup.rules


def test_no_tenant_reads_as_off(monkeypatch):
    monkeypatch.setenv("CHAT_ACT_RULES_ORGS", ORG)
    get_settings.cache_clear()
    try:
        assert tp._act_rules_on() is False
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_the_rules_name_the_six_acts():
    rules = " ".join(tp._EMAIL_ACT_RULES.split())
    for words in (
        "a forward stays a forward",
        "Never say that you will check or do something later",
        "is the confirmation",
        "discarded or declined is closed",
        "mark_thread_done",
        "find_contact",
    ):
        assert words in rules


def test_on_the_flag_the_rules_stay_small_and_name_only_pack_tools(flag):
    """The off text keeps its own pins. This pins the on text."""
    flag("*")
    email = tp.pack("email")
    assert len(tp.pack_rules(email)) < 3800
    named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", tp._EMAIL_ACT_RULES))
    assert named == {"mark_thread_done", "find_contact"}
    assert named <= set(email.tools)


def test_the_flag_is_off_by_default():
    assert "\nCHAT_ACT_RULES_ORGS=\n" in ENV.read_text(encoding="utf-8")
