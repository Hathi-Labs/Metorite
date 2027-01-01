"""TC-L8 (task 6174): ``TEAM_CHATS_OFF_ORGS`` closes Team chats for one company while
``TEAM_CHATS_ORGS`` is ``*``.

Spec: ``project-docs/specs/team_chats.md`` §10. Runbook: ``docs/team_chats_runbook.md`` §4.
Code: ``gateway/team_channels/flags.py`` and ``scripts/flag_flip.py``. Hermetic.

Mutation table (R7). The build ran each one.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``team_chats_allowed`` ignores the off list | ``test_an_org_on_both_lists_is_off_everywhere`` |
| M2 | a fault of the off list reads as "not off" | ``test_a_fault_of_the_off_list_closes`` |
| M3 | ``--off`` and ``--remove`` need no owner answer | ``test_only_an_add_closes_with_no_owner_answer`` |
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import get_settings
from acb_llm import routed
from acb_skills import egress
from acb_skills import tool_packs as tp
from fastapi import HTTPException
from gateway import team_chat_insights_job as job
from gateway.routes.shell import intent
from gateway.routes.team_chats import core, whatsapp
from gateway.team_channels import flags

REPO = Path(__file__).resolve().parents[2]
ORG = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
ANSWER = "33333333-3333-4333-8333-333333333333"


@pytest.fixture
def lists(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Team chats, Connect WhatsApp and the packs are on for everybody."""
    for name in ("team_chats_orgs", "team_chats_connect_orgs", "team_chats_reply_orgs", "tool_packs",
                 "tool_packs_orgs"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    monkeypatch.setattr(get_settings(), "team_chats_off_orgs", "", raising=False)
    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    return monkeypatch


def _member(org: str) -> Any:
    return SimpleNamespace(organization_id=org, email="ana@tcl8.test", access=None,
                           has_permission=lambda _p: True, has_feature=lambda _f: True)


async def _status(gate: Any, org: str) -> int:
    try:
        await gate(user=_member(org))
    except HTTPException as exc:
        return exc.status_code
    return 200


async def _doors(org: str) -> dict[str, bool]:
    """Each place that Team chats opens, and if it is open for *org*."""
    return {
        "routes": await _status(core.require_team_chats, org) == 200,
        "connect routes": await _status(whatsapp.require_connect, org) == 200,
        "door of the service": flags.team_chats_connect_allowed(org),
        "job": job._may_run(org),
        "run": egress._team_chats_on(org),
        "pack": "team-chats" in tp.packs_on(org),
        "pack of the groups": "whatsapp-groups" in tp.packs_on(org),
        "pack of the answers": "whatsapp-answers" in tp.packs_on(org),
        "page": "ask-group" in {j.id for j in intent.held_jobs(_member(org))},
    }


async def test_an_org_on_both_lists_is_off_everywhere(lists: pytest.MonkeyPatch) -> None:
    assert set((await _doors(ORG)).values()) == {True}, "non-vacuity"
    for value in (ORG, f" {ORG.upper()} , x"):
        lists.setattr(get_settings(), "team_chats_off_orgs", value)
        assert set((await _doors(ORG)).values()) == {False}, await _doors(ORG)
        assert set((await _doors(OTHER)).values()) == {True}, "the other companies keep it"
    lists.setattr(get_settings(), "team_chats_orgs", ORG)
    assert not flags.team_chats_allowed(ORG), "the off list wins over a named org too"
    lists.setattr(get_settings(), "team_chats_off_orgs", "*")
    assert not flags.team_chats_allowed(OTHER)


def test_the_off_list_opens_nothing(lists: pytest.MonkeyPatch) -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["team_chats_off_orgs"].default == ""
    lists.setattr(get_settings(), "team_chats_orgs", "")
    lists.setattr(get_settings(), "team_chats_off_orgs", OTHER)
    assert not flags.team_chats_allowed(ORG) and not flags.team_chats_allowed(None)


def test_a_fault_of_the_off_list_closes(lists: pytest.MonkeyPatch) -> None:
    import acb_common

    real = get_settings()

    class _Broken:
        def __getattr__(self, name: str) -> Any:
            if name == "team_chats_off_orgs":
                raise RuntimeError("settings fault")
            return getattr(real, name)

    lists.setattr(acb_common, "get_settings", _Broken)
    assert flags._listed("team_chats_orgs", ORG), "non-vacuity"
    assert not flags.team_chats_allowed(ORG)


@pytest.fixture
def flip(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """``flag_flip.py`` with no app folder: a flip that passes the owner check
    then stops at the deploy lock, so it writes nothing."""
    if importlib.util.find_spec("fcntl") is None:  # Windows
        monkeypatch.setitem(sys.modules, "fcntl", types.ModuleType("fcntl"))
    spec = importlib.util.spec_from_file_location("flag_flip_l8", REPO / "scripts/flag_flip.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("FLAG_FLIP_DEPLOY_LOCK", str(tmp_path / "missing" / "lock"))

    def run(key: str = "TEAM_CHATS_OFF_ORGS", approved: str | None = None, **op: Any) -> str:
        args = {"add": None, "remove": None, "set": None, "off": False, **op}
        with pytest.raises(mod.Refused) as refused:
            mod.flip(argparse.Namespace(key=key, task="6174", owner_approved=approved, **args))
        return str(refused.value)

    return run


@pytest.mark.parametrize("op", [{"remove": ORG}, {"off": True}, {"set": OTHER}, {"add": "*"}, {"add": "*,"}, {"add": '"*"'}, {"add": f"{ORG},*"}])
def test_only_an_add_closes_with_no_owner_answer(flip: Any, op: dict[str, Any]) -> None:
    assert "deploy lock" in flip(add=ORG), "an add needs no answer"
    assert "owner-only" in flip(**op)
    assert "deploy lock" in flip(approved=ANSWER, **op)


def test_the_on_list_keeps_its_rule(flip: Any) -> None:
    assert "owner-only" in flip(key="TEAM_CHATS_ORGS", add=ORG)
    assert "deploy lock" in flip(key="TEAM_CHATS_ORGS", remove=ORG)
