"""WN-4, the pure half: the link of each item in a Reach message
(``proactive_reach.md`` §9.4). The database half is
``test_reach_open_link_r8.py``.

Mutation, by hand (2026-12-29): put the signal id in ``item_url`` in place of
its key, and ``test_a_link_holds_no_private_text`` fails. Drop the test of
``MAX_LINKED_CHARS`` in ``plan._fit_count``, and
``test_short_lines_with_links_stay_under_the_limit_of_the_message`` fails. Drop
the agent test in ``_require_on``, and ``test_a_signed_agent_opens_nothing``
fails.
"""
from __future__ import annotations

import importlib
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException
from gateway.reach import flags, plan
from gateway.reach.item_link import KEY_PATTERN, item_key, item_url
from gateway.routes.shell import open_item

APP = "https://app.metorite.com"
ORG = "11111111-1111-4111-8111-111111111111"
NOW = datetime(2026, 10, 15, 6, 0, tzinfo=UTC)
#: The thread id of an IMAP mailbox is the Message-ID that the sender wrote.
PRIVATE = "email:acc:<priya.shah@acme.example>"


def card(sid: str, kind: str = "overdue", href: str | None = "/x", **kw) -> dict:
    return {"signal_id": sid, "kind": kind, "group": "now", "state": "new", "app": "tasks",
            "score": 50, "title": f"Title {sid[-3:]}", "at": NOW.isoformat(), "facts": {},
            "href": href, **kw}


def test_a_link_holds_no_private_text():
    url = item_url(APP + "/", ORG, PRIVATE)
    assert re.fullmatch(
        rf"https://app\.metorite\.com/open\?item=[0-9a-f]{{32}}&org={ORG}", url)
    assert re.fullmatch(KEY_PATTERN, item_key(PRIVATE))
    for word in ("priya", "acme", "acc", "email:", "token"):
        assert word not in url
    ask = card("request:r1", "notify_me", href="/email?email=INBOX.Legal%3A7&account=a1")
    for text in (
        plan.compose_interrupt([card(PRIVATE, "needs_reply")], APP, now=NOW, org=ORG),
        plan.compose_brief([card(PRIVATE)], APP, date(2026, 10, 15), now=NOW, org=ORG),
        plan.compose_interrupt([ask], APP, now=NOW, org=ORG),
    ):
        assert text.count(f"{APP}/open?item=") == 1
        assert "priya" not in text and "Legal" not in text


def test_each_line_is_followed_by_the_link_of_its_own_item():
    cards = [card("tasks:t1"), card("approvals:p1", "approval"), card("tasks:t2", href=None)]
    text = plan.compose_interrupt(cards, APP, now=NOW, org=ORG)
    rows = text.splitlines()
    assert rows[2] == item_url(APP, ORG, "tasks:t1")
    assert rows[4] == item_url(APP, ORG, "approvals:p1")
    assert rows[5].startswith("• ") and rows[6] == ""  # no place to open, no link
    assert text.endswith(f"open My Day: {APP}/")


@pytest.mark.parametrize(("listed", "on"), [
    ("", False), ("other", False), (ORG, True), ("*", True)])
def test_the_text_is_the_old_one_until_the_flag_lists_the_org(monkeypatch, listed, on):
    monkeypatch.setattr(get_settings(), "reach_link_orgs", listed)
    org = flags.link_org(ORG)
    assert (org, flags.links_allowed(ORG)) == ((ORG, True) if on else ("", False))
    assert flags.links_allowed(None) is False
    text = plan.compose_interrupt([card("tasks:t1")], APP, now=NOW, org=org)
    ask = plan.compose_interrupt([card("request:r1", "notify_me", href="/x?y=1")], APP,
                                 now=NOW, org=org)
    assert ("/open?" in text, "/open?" in ask, ask.endswith(f"{APP}/x?y=1")) == (on, on, not on)


@pytest.mark.parametrize("name", ["loop", "routes"])
def test_each_composer_asks_the_flag(name):
    """A call with the bare org would give the new text to an org that is off."""
    path = Path(importlib.import_module(f"gateway.reach.{name}").__file__)
    calls = re.findall(r"plan\.compose_\w+\((.*?now=snap\.now.*?)\)",
                       path.read_text(encoding="utf-8"), re.S)
    assert calls
    assert all("flags.link_org(org" in c for c in calls), calls


def test_a_full_brief_keeps_seven_lines_and_seven_links():
    cards = [card(f"tasks:{n}", title="x" * 300, score=60 - n) for n in range(9)]
    text = plan.compose_brief(cards, APP, date(2026, 10, 15), now=NOW, org=ORG)
    assert text.count("• ") == text.count("/open?item=") == plan.BRIEF_LINES
    assert "+2 more" in text
    assert len(text) <= plan.MAX_LINKED_CHARS


def test_a_line_and_its_link_leave_together():
    cards = [card(f"tasks:{n}", title="x" * 300) for n in range(40)]
    text, kept = plan.compose_message(cards, APP, now=NOW, org=ORG)
    assert 0 < len(kept) < 40
    assert text.count("• ") == text.count("/open?item=") == len(kept)
    assert len(text) <= plan.MAX_LINKED_CHARS


def test_short_lines_with_links_stay_under_the_limit_of_the_message():
    cards = [card(f"tasks:{n}", title="P", at=None) for n in range(60)]
    text, kept = plan.compose_message(cards, APP, now=NOW, org=ORG)
    assert 0 < len(kept) < 60
    words = [r for r in text.splitlines() if "/open?" not in r]
    assert len("\n".join(words)) < plan.MAX_CHARS  # the links stop it, not the words
    assert len(text) <= plan.MAX_LINKED_CHARS


async def test_a_signed_agent_opens_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "item_chat_orgs", ORG)
    assert await open_item._require_on(_user()) is None
    with pytest.raises(HTTPException) as err:
        await open_item._require_on(_user(agent=object()))
    assert err.value.status_code == 404


def _user(**kw) -> UserContext:
    return UserContext(email="me@x.test", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:chat"], roles=["member"]), **kw)


@pytest.mark.parametrize(("reach", "chat", "on"), [
    ("", "", False), (ORG, "", True), ("", ORG, True), ("", "*", True),
])
async def test_the_route_is_dark_until_reach_or_the_item_chat_is_on(monkeypatch, reach, chat, on):
    s = get_settings()
    monkeypatch.setattr(s, "reach_enabled", True)
    monkeypatch.setattr(s, "reach_orgs", reach)
    monkeypatch.setattr(s, "item_chat_orgs", chat)
    if on:
        assert await open_item._require_on(_user()) is None
        return
    with pytest.raises(HTTPException) as err:
        await open_item._require_on(_user())
    assert (err.value.status_code, err.value.detail) == (404, "Not Found")
