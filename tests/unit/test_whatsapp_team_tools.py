"""The chat tools of the WhatsApp invite (WN-6, task 7157).

Spec: ``project-docs/specs/proactive_reach.md`` §20.7. The tools run here against a
fake gateway. ``test_whatsapp_team_r8.py`` runs the real routes.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_skills import org_admin_tools as oa
from acb_skills import whatsapp_team_tools as tools

ORG = "11111111-1111-1111-1111-111111111111"


def _row(email: str, *, linked: bool = False, days: int | None = None) -> dict[str, Any]:
    at = (datetime.now(UTC) - timedelta(days=days)).isoformat() if days is not None else None
    return {"email": email, "display_name": f"Name of {email}", "linked": linked,
            "invited_at": at}


@pytest.fixture
def gw(monkeypatch) -> Any:
    ns = SimpleNamespace(rights=["admin:members:invite"], open=True, status=200, sent=[],
                         asked=[], decision="approved", rows=[
                             _row("a@x.test", linked=True), _row("b@x.test", days=2),
                             _row("c@x.test"), _row("d@x.test", days=9)])

    async def send(method: str, path: str, body: Any = None, act: str = "",
                   timeout: float = 15.0) -> Any:
        if path == oa.ME_PATH:
            return oa._Reply(200, {"capabilities": ns.rights})
        if method == "GET":
            return oa._Reply(ns.status, {"open": ns.open, "again_days": 7, "members": ns.rows})
        ns.sent.append((path, body))
        return oa._Reply(200, {"invited": body["emails"], "team": {}})

    async def decide(title: str, detail: str, note: str, rows: Any) -> tuple[str, str]:
        ns.asked.append((title, dict(rows)))
        return ns.decision, ""

    monkeypatch.setattr(oa, "_send", send)
    monkeypatch.setattr(oa, "_decide", decide)
    return ns


async def test_the_list_says_linked_or_not_and_nothing_more(gw) -> None:
    out = await tools.whatsapp_team()
    assert (out["ok"], out["members_total"], out["linked"]) == (True, 4, 1)
    assert '"email": "b@x.test"' in out["rows"] and '"invited, not linked yet"' in out["rows"]
    assert "invites" not in out
    gw.open = False
    assert (await tools.whatsapp_team())["invites"] == tools.LINK_CLOSED


async def test_everyone_is_the_exact_list_of_the_card(gw) -> None:
    """The linked member and the one of 2 days ago are out. An old invite is free again."""
    out = await tools.invite_to_whatsapp(everyone=True)
    assert (out["ok"], out["invited"]) == (True, 2)
    [(title, rows)] = gw.asked
    assert title == "Invite 2 members to WhatsApp?" and rows["who"] == "Invite: c@x.test, d@x.test"
    assert rows["skip"] == "Linked or invited already: 2"
    # Never `everyone`: a member who joins while the card is open gets no invite.
    assert gw.sent == [(tools.INVITES_PATH, {"emails": ["c@x.test", "d@x.test"]})]


async def test_one_named_member_gets_one_card(gw) -> None:
    out = await tools.invite_to_whatsapp(emails=["C@X.test"])
    assert out["ok"] is True and gw.sent == [(tools.INVITES_PATH, {"emails": ["c@x.test"]})]
    assert gw.asked[0][0] == "Invite 1 member to WhatsApp?"


@pytest.mark.parametrize("decision", ["revised", "stopped", "no_card"])
async def test_only_approved_sends(gw, decision) -> None:
    gw.decision = decision
    assert (await tools.invite_to_whatsapp(everyone=True))["ok"] is False and gw.sent == []


@pytest.mark.parametrize("args", [
    {}, {"everyone": True, "emails": ["c@x.test"]}, {"emails": ["no address"]},
    {"emails": ["+91 98765 43210"]}, {"emails": ["z@other.test"]}, {"emails": ["a@x.test"]},
    {"emails": [f"{n}@x.test" for n in range(201)]},
])
async def test_a_wrong_or_useless_invite_shows_no_card(gw, args) -> None:
    assert (await tools.invite_to_whatsapp(**args))["ok"] is False
    assert (gw.asked, gw.sent) == ([], [])


@pytest.mark.parametrize(("change", "words"), [
    ({"rights": []}, tools.NO_RIGHT), ({"status": 404}, tools.OFF), ({"open": False}, tools.LINK_CLOSED)])
async def test_no_right_no_flag_or_no_link_shows_no_card(gw, change, words) -> None:
    for name, value in change.items():
        setattr(gw, name, value)
    out = await tools.invite_to_whatsapp(everyone=True)
    assert out["error"] == words and (gw.asked, gw.sent) == ([], [])


def test_no_tool_takes_a_phone_a_member_or_an_org() -> None:
    assert list(inspect.signature(tools.invite_to_whatsapp).parameters) == ["emails", "everyone"]
    assert list(inspect.signature(tools.whatsapp_team).parameters) == ["offset", "limit"]


def test_only_an_org_on_the_flag_holds_the_tools(monkeypatch) -> None:
    from tests.unit.test_exact_tool_count import _agents_mod

    agents = _agents_mod()
    monkeypatch.setattr(get_settings(), "whatsapp_team_invite_orgs", "")
    assert agents._whatsapp_team_enabled(ORG) is False
    monkeypatch.setattr(get_settings(), "whatsapp_team_invite_orgs", ORG)
    assert agents._whatsapp_team_enabled(ORG) is True
    assert agents._whatsapp_team_enabled("22222222-2222-2222-2222-222222222222") is False
