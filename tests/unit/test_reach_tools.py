"""NDG-6 (task 7008): ``pause_nudges``, the pause of the nudges from the chat.

Spec: ``project-docs/specs/proactive_reach.md`` §19.4. The tool meets the REAL
router of ``gateway.reach.routes`` over an ASGI app. Only the store under it is a
fake. Mutations (R7), each red here: send a time or a member, skip the solo check,
skip the card of a held chat, or build the tool with no flag test.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from acb_common import get_settings
from acb_skills import home_tools, reach_tools
from acb_skills.tool_annotations import get_annotations
from fastapi import FastAPI, Request
from gateway.reach import pause

ORG = "aaaaaaaa-7008-4008-8008-aaaaaaaaaaaa"
MEMBER = "ana@ndg6.test"
#: 13:30 in Kolkata. The clock of the machine is no input: from 05:00 to 09:00, the
#: cap of 24 hours ends "tomorrow" before 09:00.
NOW = datetime(2026, 12, 29, 8, 0, tzinfo=UTC)


@pytest.fixture
def gw(monkeypatch) -> Any:
    from acb_auth import get_current_user
    from gateway.reach.routes import router

    ns = SimpleNamespace(kept={}, asked=[], must=False, decision="approved")
    app = FastAPI()
    app.include_router(router)

    async def caller(request: Request) -> Any:
        return SimpleNamespace(email=request.headers.get("x-user-email", ""),
                               organization_id=ORG, has_permission=lambda _p: True,
                               can_use_feature=lambda _s: True)

    app.dependency_overrides[get_current_user] = caller

    async def store_pause(org, member, length, now):
        ns.kept[(org, member)] = (
            pause.end_of(length, NOW, ZoneInfo("Asia/Kolkata")) if length else None)

    async def read_pause(org, member, now):
        return ns.kept.get((org, member)), ZoneInfo("Asia/Kolkata")

    async def must() -> bool:
        return ns.must

    async def decide(title: str, context: str, member: str, **_k: Any) -> str:
        ns.asked.append(context)
        return ns.decision

    monkeypatch.setattr(pause, "store_pause", store_pause)
    monkeypatch.setattr(pause, "read_pause", read_pause)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "t")
    monkeypatch.setattr(get_settings(), "gateway_internal_token", "t", raising=False)
    monkeypatch.setattr(get_settings(), "reach_pause_orgs", ORG)
    monkeypatch.setattr(home_tools, "_transport", lambda: httpx.ASGITransport(app=app))
    monkeypatch.setattr(home_tools, "_member", lambda: MEMBER)
    monkeypatch.setattr(home_tools, "_solo_run", lambda: True)
    monkeypatch.setattr(home_tools, "_must_ask", must)
    monkeypatch.setattr(home_tools, "_decide", decide)
    return ns


async def test_it_pauses_reads_and_resumes_as_the_member(gw) -> None:
    out = await reach_tools.pause_nudges("tomorrow")
    assert out["ok"] is True and "09:00" in out["message"], out
    assert reach_tools.STILL_COME in out["message"]
    assert list(gw.kept) == [(ORG, MEMBER)]
    assert (await reach_tools.pause_nudges("status"))["paused_until"] == out["paused_until"]
    ended = await reach_tools.pause_nudges("resume")
    assert ended["paused_until"] is None
    # A member with no yes to WhatsApp must not read that nudges are on (WN-1).
    assert ended["message"] == "No pause runs."
    assert gw.asked == []


async def test_a_chat_that_must_ask_shows_one_card(gw) -> None:
    gw.must, gw.decision = True, "rejected"
    out = await reach_tools.pause_nudges("1h")
    assert out["ok"] is False and out["decision"] == "rejected" and gw.kept == {}
    assert len(gw.asked) == 1 and "for 1 hour" in gw.asked[0]
    gw.decision = "approved"
    assert (await reach_tools.pause_nudges("1h"))["ok"] is True


@pytest.mark.parametrize("name,value,words", [
    ("_member", "", reach_tools.NO_MEMBER), ("_solo_run", False, reach_tools.SHARED_ROOM)])
async def test_no_member_or_a_shared_room_changes_nothing(gw, monkeypatch, name, value,
                                                          words) -> None:
    monkeypatch.setattr(home_tools, name, lambda: value)
    out = await reach_tools.pause_nudges("1h")
    assert (out["ok"], out["message"]) == (False, words) and gw.kept == {}


async def test_a_length_outside_the_list_and_a_dark_flag_change_nothing(gw, monkeypatch) -> None:
    assert (await reach_tools.pause_nudges("3 days"))["message"] == reach_tools.BAD_LENGTH
    monkeypatch.setattr(get_settings(), "reach_pause_orgs", "")
    assert (await reach_tools.pause_nudges("1h"))["message"] == reach_tools.OFF
    assert gw.kept == {}


def test_it_takes_no_identity_and_says_that_it_writes() -> None:
    assert list(inspect.signature(inspect.unwrap(reach_tools.pause_nudges)).parameters) == [
        "length"]
    hints = get_annotations("pause_nudges")
    assert hints and hints["read_only"] is False and hints["open_world"] is False


def test_only_an_org_on_the_flag_holds_the_tool(monkeypatch) -> None:
    from tests.unit.test_exact_tool_count import _agents_mod

    agents = _agents_mod()
    monkeypatch.setattr(get_settings(), "reach_pause_orgs", "")
    assert agents._reach_pause_enabled(ORG) is False
    monkeypatch.setattr(get_settings(), "reach_pause_orgs", ORG)
    assert agents._reach_pause_enabled(ORG) is True
    assert agents._reach_pause_enabled("bbbbbbbb-7008-4008-8008-bbbbbbbbbbbb") is False
    src = Path(str(agents.__file__)).read_text(encoding="utf-8")
    assert "if _reach_pause_enabled(organization_id):" in src and "*reach_tools," in src
