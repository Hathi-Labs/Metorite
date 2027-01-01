"""NDG-5 (task 7007): the pure rules of the push of an interrupt card.

Spec: ``project-docs/specs/proactive_reach.md`` §19.1. The steps on a real
database are in ``test_reach_card_push_r8.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from acb_common import get_settings
from gateway.reach import card_push, exceptions, flags, pause, push_message, settings

ORG = "00000000-0000-4000-8000-00000000000a"
NOW = datetime(2099, 3, 10, 10, tzinfo=UTC)


def _card(kind: str = "needs_reply", sid: str = "email:t1", **facts: Any) -> dict[str, Any]:
    return {"signal_id": sid, "kind": kind, "title": "Price list", "state": "new",
            "at": "2099-03-10T09:57:00+00:00", "facts": {"who": "Priya", **facts}}


def _push(cards: list[dict[str, Any]], *, hide: bool = False) -> Any:
    return push_message.build_cards(cards, now=NOW, org_name="Acme", hide_details=hide,
                                    org_id=ORG, tag="t")


def test_one_card_says_what_happened_and_what_is_ready() -> None:
    got = _push([_card()])
    assert got.title == 'Reply to Priya: "Price list" (waiting 3 min)'
    assert got.body == "Open it to reply · Acme"
    assert got.url.startswith("/open?item=") and got.url.endswith(f"&org={ORG}")
    assert "email:t1" not in got.url
    assert _push([_card(draft={"id": "d1"})]).body == "A draft is ready to check · Acme"


def test_a_batch_opens_my_day() -> None:
    got = _push([_card(), _card("approval", "approvals:1")])
    assert got.url == f"/?org={ORG}" and got.title == "2 things need you"
    assert got.body.endswith("and 1 more · Acme")


@pytest.mark.parametrize("n", [1, 2])
def test_hidden_details_hold_no_word_of_a_card(n: int) -> None:
    got = _push([_card(sid=f"email:{i}") for i in range(n)], hide=True)
    assert got.body == "Acme"
    assert "Priya" not in got.title and "Price" not in got.title


def test_a_block_push_does_not_outlive_the_start() -> None:
    assert _push([_card("block_soon", "calendar:x", minutes=10)]).ttl == push_message.BLOCK_TTL_S
    assert _push([_card()]).ttl == push_message.INTERRUPT_TTL_S


def test_one_reason_is_one_key_for_one_member() -> None:
    a, card = "a@x.test", _card(message_id="m1")
    key = card_push.dedupe_key(a, card)
    assert key == card_push.dedupe_key(a, _card(message_id="m1")) and "x.test" not in key
    assert key != card_push.dedupe_key("b@x.test", card)
    assert key != card_push.dedupe_key(a, _card(message_id="m2"))


def test_a_pause_holds_a_card_and_not_the_alert_that_the_member_asked_for() -> None:
    block = {**_card("block_soon", "calendar:x"), exceptions.RULE_KEY: exceptions.ASKED_RULE}
    assert pause.holds(card_push.KIND, card_push.dedupe_key("a@x.test", _card()))
    assert not pause.holds(card_push.KIND, card_push.dedupe_key("a@x.test", block))


def test_why_a_card_stays_in_my_day(monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "push_interrupts_orgs", "")
    mine = settings.DEFAULT
    assert card_push.why_not(_card(), mine, ORG) is None
    assert card_push.why_not({**_card(), "state": "seen"}, mine, ORG) == "seen"
    off = settings.parse({"channels": {"email": "whatsapp"}})
    assert card_push.why_not(_card(), off, ORG) == "turned_off"
    mention = _card("notification", "tasks:1", notification="mention")
    assert card_push.why_not(mention, mine, ORG) is None
    monkeypatch.setattr(s, "push_interrupts_orgs", ORG)
    assert card_push.why_not(mention, mine, ORG) == "bell"
    assert card_push.why_not(_card("agent_asks", "chat:1"), mine, ORG) is None


def test_the_flag_is_off_by_default(monkeypatch) -> None:
    assert type(get_settings()).model_fields["reach_card_push_orgs"].default == ""
    monkeypatch.setattr(get_settings(), "reach_card_push_orgs", "")
    assert not flags.card_push_allowed(ORG)
    monkeypatch.setattr(get_settings(), "reach_card_push_orgs", f" {ORG.upper()} ")
    assert flags.card_push_allowed(ORG) and not flags.card_push_allowed("other")
    assert not flags.card_push_allowed(None)


async def test_with_redis_down_no_member_is_read(monkeypatch) -> None:
    def down() -> Any:
        raise ConnectionError

    monkeypatch.setattr(card_push.tenant_redis, "get_tenant_redis", down)
    assert await card_push._turn_of(ORG, "a@x.test") is False
