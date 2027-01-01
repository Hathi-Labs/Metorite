"""WN-3 (task 7154): the settings of a member for Reach, from the chat.

Spec: ``project-docs/specs/proactive_reach.md`` §20.3 and §20.4. The tools meet the
REAL routers of ``gateway.reach.routes`` and ``whatsapp_channel.link``. Only the
stores under them are fakes. Mutations (R7), each red here: show no card for ``on``,
show one for ``off``, take a group away from the app with ``only_on_whatsapp``, send
a member, or build the tools with no flag test.
"""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_common import get_settings
from acb_skills import home_tools, reach_tools
from acb_skills.reach_tools import reach_get_preferences, reach_set_preferences
from acb_skills.tool_annotations import get_annotations
from fastapi import FastAPI, HTTPException, Request
from gateway.reach import routes, settings
from gateway.routes.whatsapp_channel import link

ORG = "aaaaaaaa-7154-4154-8154-aaaaaaaaaaaa"
MEMBER = "ana@wn3.test"


@pytest.fixture
def gw(monkeypatch) -> Any:
    from acb_auth import get_current_user

    ns = SimpleNamespace(kept={}, linked=True, yes=False, removed=[], asked=[], must=False,
                         decision="approved", broken=False, breaks=False,
                         while_open=None)
    app = FastAPI()
    app.include_router(routes.router)

    async def caller(request: Request) -> Any:
        return SimpleNamespace(email=request.headers.get("x-user-email", ""),
                               organization_id=ORG, has_permission=lambda _p: True,
                               can_use_feature=lambda _s: True)

    async def change(org: str, uid: str, patch: dict[str, Any]) -> None:
        assert (org, uid) == (ORG, MEMBER)
        for key, value in patch.items():
            if key == "channels" and value is not None:
                both = {**(ns.kept.get(key) or {}), **value}
                value = {g: c for g, c in both.items() if c is not None} or None
            ns.kept[key] = value
        ns.broken = ns.broken or ns.breaks

    async def body(org: str, email: str) -> dict[str, Any]:
        if ns.broken:
            raise HTTPException(503, "The store is away.")
        mine = settings.parse(ns.kept)
        picked = ns.kept.get("channels") or {}
        return {"available": True, "whatsapp": {"linked": ns.linked, "nudges": ns.yes},
                "chosen": {k: ns.kept.get(k) for k in settings.KEYS},
                "effective": {"channels": {g: picked.get(g) or "both" for g in settings.GROUPS},
                              "cap": mine.daily_cap(3), "quiet": ns.kept.get("quiet")
                              or {"from": "22:00", "to": "07:00"}, "brief": mine.brief,
                              "brief_at": ns.kept.get("brief_at") or "07:00", "hide": mine.hide}}

    # The bodies and the paths are the ones of the real link router.
    @app.get("/me/whatsapp-link")
    async def links() -> dict[str, Any]:
        return {"links": [{"id": "old", "status": "revoked", "is_current": False},
                          {"id": "b", "status": "active", "is_current": False,
                           "phone_hint": "1111"},
                          {"id": "a", "status": "active", "is_current": True,
                           "phone_hint": "2222"}]
                if ns.linked else []}

    @app.put("/me/whatsapp-link/nudges")
    async def nudges(req: link.NudgesBody) -> link.NudgesState:
        if req.nudges and not ns.linked:
            raise HTTPException(409, link.NO_LINK_DETAIL)
        ns.yes = req.nudges
        return link.NudgesState(nudges=ns.yes)

    @app.delete("/me/whatsapp-link/{link_id}", status_code=204)
    async def remove(link_id: str) -> None:
        ns.removed.append(link_id)
        ns.linked = ns.yes = False

    app.dependency_overrides[get_current_user] = caller

    async def must() -> bool:
        return ns.must

    async def decide(title: str, context: str, member: str, **_k: Any) -> str:
        assert member == MEMBER
        ns.asked.append(f"{title}\n{context}")
        if ns.while_open:
            ns.while_open()
        return ns.decision

    monkeypatch.setattr(settings, "change", change)
    monkeypatch.setattr(routes, "_settings_body", body)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "t")
    monkeypatch.setattr(get_settings(), "gateway_internal_token", "t", raising=False)
    monkeypatch.setattr(get_settings(), "reach_settings_orgs", ORG)
    for name, value in (("_transport", lambda: httpx.ASGITransport(app=app)),
                        ("_member", lambda: MEMBER), ("_solo_run", lambda: True),
                        ("_must_ask", must), ("_decide", decide)):
        monkeypatch.setattr(home_tools, name, value)
    return ns


# ── The sentences of the owner ──────────────────────────────────────────────


async def test_stop_sending_me_whatsapp_messages_goes_at_once(gw) -> None:
    gw.yes, gw.must, gw.decision = True, True, "stopped"  # a held chat, and nobody approves
    out = await reach_set_preferences(whatsapp="off")
    assert out["ok"] is True and gw.yes is False and gw.asked == []
    assert out["settings"]["whatsapp_messages"] == "off"


async def test_a_stop_works_with_the_settings_flag_off(gw, monkeypatch) -> None:
    gw.yes = True
    monkeypatch.setattr(get_settings(), "reach_settings_orgs", "")
    assert (await reach_set_preferences(whatsapp="off"))["ok"] is True and gw.yes is False
    assert (await reach_set_preferences(brief="off"))["message"] == reach_tools.SETTINGS_OFF


async def test_only_customer_emails_and_approvals_on_whatsapp(gw) -> None:
    gw.kept["channels"] = {"crm": "whatsapp", "email": "app", "tasks": "none"}
    out = await reach_set_preferences(only_on_whatsapp="email, approvals")
    assert out["ok"] is True, out
    assert out["settings"]["channels"] == {
        "email": "both", "approvals": "both", "tasks": "none", "calendar": "app",
        "agents": "app", "crm": "none", "knowledge": "app", "connections": "app"}
    # The choice of a group is no yes to WhatsApp.
    assert gw.yes is False and reach_tools.NUDGES_OFF in out["message"]


def test_the_card_says_that_the_brief_keeps_an_app_group() -> None:
    """WN-11: a group on app stays in the WhatsApp brief, and only none leaves it."""
    rows = dict(reach_tools._card_rows({"channels": {"email": "app", "crm": "none"}}, None))
    assert rows["brief_keeps"] == reach_tools.BRIEF_KEEPS
    for body in ({"channels": {"crm": "none"}}, {"channels": {"crm": "app"}, "brief": False}):
        assert "brief_keeps" not in dict(reach_tools._card_rows(body, None))


async def test_the_brief_at_8_and_hidden_details(gw) -> None:
    assert (await reach_set_preferences(brief_at="08:00"))["settings"]["brief_at"] == "08:00"
    out = await reach_set_preferences(hide_details="on", daily_limit=0, quiet_from="21:00",
                                      quiet_to="08:30")
    assert gw.kept == {"brief_at": "08:00", "hide": True, "cap": 0,
                       "quiet": {"from": "21:00", "to": "08:30"}}
    assert out["settings"]["hide_details"] == "on" and gw.asked == []
    out = await reach_set_preferences(use_default="daily_limit,quiet_hours,channels")
    assert out["settings"]["chosen_by_member"] == ["brief_at", "hide_details"]


async def test_link_my_whatsapp_names_the_page_and_makes_no_code(gw) -> None:
    gw.linked = False
    assert (await reach_get_preferences())["link_page"] == "/people/me"
    out = await reach_set_preferences(whatsapp="on")
    assert (out["ok"], out["open"], gw.asked) == (False, "/people/me", [])
    assert "/code" not in inspect.getsource(reach_tools)


# ── The yes ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("must", [False, True])
async def test_on_always_asks_and_the_card_holds_the_words_of_the_yes(gw, must) -> None:
    gw.must, gw.decision = must, "stopped"
    out = await reach_set_preferences(whatsapp="on", brief="off")
    assert out["ok"] is False and gw.yes is False and gw.kept == {}
    [card] = gw.asked
    assert "I agree that" in card and "STOP" in card and "Morning brief: off" in card
    gw.decision = "approved"
    out = await reach_set_preferences(whatsapp="on")
    assert out["ok"] is True and gw.yes is True


async def test_the_removal_asks_and_takes_the_current_phone(gw) -> None:
    gw.decision = "revised"
    assert (await reach_set_preferences(whatsapp="remove"))["ok"] is False and not gw.removed
    gw.decision = "approved"
    assert (await reach_set_preferences(whatsapp="remove"))["ok"] is True
    assert gw.removed == ["a"] and len(gw.asked) == 2


async def test_a_stop_goes_before_a_read_that_fails(gw) -> None:
    gw.yes, gw.broken = True, True
    out = await reach_set_preferences(whatsapp="off", brief="off")
    assert gw.yes is False and out["ok"] is False
    assert out["message"] == reach_tools.STOPPED + reach_tools.PARTIAL
    # A bad name stops the whole call, the stop too.
    gw.yes = True
    assert (await reach_set_preferences(whatsapp="off", only_on_whatsapp="x"))["ok"] is False
    assert gw.yes is True


async def test_a_part_that_went_through_is_never_called_nothing(gw) -> None:
    """The phone goes while the card is open: the brief is saved, the yes is not."""
    gw.while_open = lambda: setattr(gw, "linked", False)
    out = await reach_set_preferences(whatsapp="on", brief="off")
    assert gw.kept["brief"] is False and gw.yes is False and out["ok"] is False
    assert out["message"] == "The settings are saved. " + reach_tools.PARTIAL_NO_LINK


async def test_a_save_with_a_lost_answer_is_never_called_nothing(gw) -> None:
    """The store takes the change, and the read back of the same route fails."""
    gw.breaks = True
    out = await reach_set_preferences(brief="off")
    assert gw.kept["brief"] is False
    assert (out["ok"], out["message"]) == (False, reach_tools.UNSURE)


async def test_a_switch_on_the_page_while_the_card_waits_wins(gw) -> None:
    gw.must, gw.while_open = True, lambda: gw.kept.update(channels={"crm": "none"})
    out = await reach_set_preferences(only_on_whatsapp="email")
    assert out["message"] == reach_tools.CHANGED and gw.kept["channels"] == {"crm": "none"}


async def test_a_held_chat_shows_one_card_for_the_rest_and_a_stop_stays(gw) -> None:
    gw.must, gw.yes, gw.decision = True, True, "stopped"
    out = await reach_set_preferences(whatsapp="off", daily_limit=1)
    assert out["ok"] is False and gw.yes is False and gw.kept == {} and len(gw.asked) == 1
    assert "WhatsApp messages are off" in out["message"]


# ── What changes nothing ────────────────────────────────────────────────────


@pytest.mark.parametrize("args", [
    {}, {"whatsapp": "maybe"}, {"daily_limit": 7}, {"daily_limit": True}, {"brief_at": "8am"},
    {"quiet_from": "21:00"}, {"quiet_from": "08:00", "quiet_to": "08:00"},
    {"only_on_whatsapp": "payroll"}, {"channels_json": '{"email": "sms"}'},
    {"channels_json": "email"}, {"use_default": "all"},
    {"daily_limit": 2, "use_default": "daily_limit"},
    {"only_on_whatsapp": "email", "use_default": "channels"}])
async def test_a_bad_argument_changes_nothing(gw, args) -> None:
    out = await reach_set_preferences(**args)
    assert out["ok"] is False and "Nothing changed." in out["message"] and gw.kept == {}


@pytest.mark.parametrize("name,value", [("_member", ""), ("_solo_run", False)])
async def test_no_member_or_a_shared_room_changes_nothing(gw, monkeypatch, name, value) -> None:
    monkeypatch.setattr(home_tools, name, lambda: value)
    gw.yes = True
    assert (await reach_set_preferences(whatsapp="off"))["ok"] is False and gw.yes is True
    assert (await reach_get_preferences())["ok"] is False


def test_the_tools_take_no_identity_and_know_the_groups_of_the_store() -> None:
    names = set(inspect.signature(inspect.unwrap(reach_set_preferences)).parameters)
    assert not names & {"member", "email", "org", "phone", "user", "confirm"}
    assert tuple(reach_tools.GROUPS) == tuple(settings.GROUPS)
    assert set(reach_tools.CHANNELS) == set(settings.CHANNELS)
    assert reach_tools.MAX_LIMIT == settings.MAX_CAP
    assert set(reach_tools.DEFAULTS.values()) == set(settings.KEYS)
    assert get_annotations("reach_get_preferences")["read_only"] is True
    assert get_annotations("reach_set_preferences")["read_only"] is False


def test_only_an_org_on_the_flag_holds_the_tools(monkeypatch) -> None:
    from tests.unit.test_exact_tool_count import _agents_mod

    agents = _agents_mod()
    monkeypatch.setattr(get_settings(), "reach_settings_orgs", "")
    assert agents._reach_settings_enabled(ORG) is False
    monkeypatch.setattr(get_settings(), "reach_settings_orgs", ORG)
    assert agents._reach_settings_enabled(ORG) is True
    assert agents._reach_pause_enabled(ORG) is False
    src = inspect.getsource(agents)
    assert "if _reach_settings_enabled(organization_id):" in src
