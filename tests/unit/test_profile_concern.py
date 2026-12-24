"""WS-63 PZ-54: the kind ``concern``, kept only from the offer card.

Owning spec: ``project-docs/specs/personalization.md`` §20.1 items 1, 2 and
5 (D235.1). A concern is what the member worries about, or asks Metorite to
watch, in the member's own words.

Hermetic. The gateway is the fake of ``test_profile_write_tools``, and the
offer runs on the fixtures of ``test_profile_pz32`` (one card, once a chat,
tenant Redis). The gateway half is ``test_assistant_profile.py`` and the R8
half is ``test_assistant_profile_concern_r8.py``.

Mutations this file catches (R7):

* a concern saves with no card, or on a no, or from a plain save;
* a concern replaces a fact or answers an interview area;
* the POST of a concern goes without ``X-Profile-Offer``, or a plain fact
  carries it;
* with ``ASSISTANT_PROFILE_CONCERNS_ORGS`` off for the org, a refusal, the
  tool docstring or the persona differs from the text before PZ-54;
* the persona gains the concern line without the card writes;
* a save lists the member's other concerns for the model.
"""
# ruff: noqa: F811 — the imported fixtures are the arguments of each test
from __future__ import annotations

import json
from typing import Any

import pytest
from acb_common import assistant_profile as ap
from acb_skills import profile_tools as pt

from tests.unit.test_profile_pz32 import (  # noqa: F401
    ORG,
    _card_writes,
    _cards_on,
    _no_saved_alias,
    offer_chat,
)
from tests.unit.test_profile_write_tools import (  # noqa: F401
    _orchestrator_module,
    _refused,
    _run,
    _status_of,
    _undo_of,
    gateway,
    own_chat,
)

#: The member's typed words of each test: each concern text is in them.
WORDS = "Keep an eye on overdue invoices for me. I like tea."
#: The text before PZ-54 of a kind that the tool does not take.
OLD_KIND_REFUSAL = ("The kind is one of about, routine, preference, work, relationship. "
                    "Nothing saved.")


def _concerns(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "assistant_profile_concerns_orgs", value,
                        raising=False)


@pytest.fixture()
def watch_chat(offer_chat, monkeypatch):
    """The member's own web chat, with the card writes and the concerns on."""
    _concerns(monkeypatch, ORG)
    with ap.member_typed(WORDS):
        yield offer_chat


def _offer(text: str = "overdue invoices", **kw: Any) -> Any:
    return pt.profile_remember(text, "concern", offer=True, **kw)


def _fact_posts(gw: Any) -> list[Any]:
    return [r for r in gw.writes() if r.method == "POST" and r.url.path.endswith("/facts")]


def test_the_offer_card_keeps_a_concern(watch_chat) -> None:
    out = _run(_offer())
    assert _undo_of(out)["op"] == "delete"
    (card,) = watch_chat.cards
    assert card["title"] == pt.CONCERN_TITLE
    assert card["context"] == "concern: overdue invoices"
    assert pt.CONCERN_DETAIL in card["detail"]
    (post,) = _fact_posts(watch_chat)
    assert json.loads(post.content) == {"text": "overdue invoices", "kind": "concern"}
    assert post.headers["X-Profile-Via"] == "chat"
    assert post.headers[pt.OFFER_HEADER] == pt.OFFER_YES
    # The offer of the chat is used: a second one asks nothing.
    assert _status_of(_run(_offer("I like tea")))["reason"] == "no_offer"


def test_a_save_lists_no_other_concern(watch_chat) -> None:
    watch_chat.profile["facts"].append(
        {"id": "f0009", "text": "late payroll", "kind": "concern"})
    out = _run(_offer())
    assert "late payroll" not in out and "other concern" not in out


def test_a_no_keeps_nothing(watch_chat) -> None:
    watch_chat.approve = False
    out = _run(_offer())
    assert _status_of(out)["reason"] == "declined"
    assert _fact_posts(watch_chat) == []


def test_a_concern_needs_the_offer(watch_chat) -> None:
    """§20.1 item 2: no plain save, no replace and no area writes a concern."""
    out = _run(pt.profile_remember("overdue invoices", "concern"))
    # Review P2: the reason `no_offer` hides the receipt, so the member never
    # sees an empty "Not saved".
    assert _refused(out, "no_offer") == pt.CONCERN_OFFER_ONLY
    for kw in ({"replaces": "f0001"}, {"area": "goals"}):
        text = _refused(_run(_offer(**kw)), "no_offer")
        assert text.startswith(pt.FOR_ASSISTANT) and "a concern is kept only" in text
    assert watch_chat.cards == [] and watch_chat.writes() == []
    assert watch_chat.redis.store == {}


@pytest.mark.parametrize("where", ["whatsapp", "shared_room", "no_card", "card_writes_off"])
def test_a_concern_offer_keeps_every_gate(watch_chat, monkeypatch, where) -> None:
    if where == "shared_room":
        monkeypatch.setattr(pt, "_current_user_email", lambda: "room:thread-1")
    if where == "no_card":
        watch_chat.card_channel = False
    if where == "card_writes_off":
        _card_writes(monkeypatch, "")
    if where == "whatsapp":
        with ap.profile_channel("whatsapp", writes=True):
            out = _run(_offer())
    else:
        out = _run(_offer())
    assert _status_of(out)["reason"] == "no_offer"
    assert watch_chat.cards == [] and watch_chat.writes() == []


def test_flag_off_the_kind_refuses_as_before(watch_chat, monkeypatch) -> None:
    """Off for the org, each answer is the text before PZ-54, byte for byte."""
    _concerns(monkeypatch, "")
    plain = _run(pt.profile_remember("overdue invoices", "concern"))
    assert _refused(plain, "invalid") == OLD_KIND_REFUSAL
    offered = _refused(_run(_offer()), "no_offer")
    assert offered.endswith(OLD_KIND_REFUSAL)
    assert watch_chat.cards == [] and watch_chat.writes() == []
    # Another org on the list does not open it for this one.
    _concerns(monkeypatch, "bbbbbbbb-2222-4222-8222-222222222222")
    assert _refused(_run(pt.profile_remember("overdue invoices", "concern")),
                    "invalid") == OLD_KIND_REFUSAL


def test_a_plain_fact_never_carries_the_offer_header(watch_chat) -> None:
    assert _undo_of(_run(pt.profile_remember("I like tea", "preference", offer=True)))
    assert _undo_of(_run(pt.profile_remember("I like tea", "about")))
    posts = _fact_posts(watch_chat)
    assert len(posts) == 2
    assert all(pt.OFFER_HEADER not in p.headers for p in posts)


def test_the_tool_schema_does_not_change() -> None:
    """The tool list is the same in each org: the docstring of the tool names
    the five plain kinds only. The persona line tells the model of a concern,
    and only with the flag on."""
    doc = pt.profile_remember.__doc__ or ""
    assert "kind: One of about, routine, preference, work, relationship." in doc
    assert "concern" not in doc


def test_the_concern_line_needs_the_card_writes() -> None:
    mod = _orchestrator_module()
    cards = mod._orchestrator_instructions(False, profile=True, card_writes=True)
    on = mod._orchestrator_instructions(False, profile=True, card_writes=True, concerns=True)
    assert on == cards.replace(*mod._PROFILE_CONCERN_SWAP, 1) != cards
    assert "kind concern" in on and "kind concern" not in cards
    # Without the card writes, or without the profile, no line.
    assert mod._orchestrator_instructions(False, profile=True, concerns=True) == \
        mod._orchestrator_instructions(False, profile=True)
    assert mod._orchestrator_instructions(False, concerns=True) is mod._PULL_INSTRUCTIONS


def test_the_concern_line_follows_the_org(monkeypatch) -> None:
    from tests.unit.test_profile_write_tools import _build

    mod = _orchestrator_module()
    org = "11111111-1111-4111-8111-111111111111"  # the org that `_build` passes
    _card_writes(monkeypatch, org)
    _concerns(monkeypatch, "")
    off = _build(monkeypatch, True)
    _concerns(monkeypatch, org)
    on = _build(monkeypatch, True)
    assert "kind concern" not in off.kwargs["instructions"]
    assert on.kwargs["instructions"] == off.kwargs["instructions"].replace(
        *mod._PROFILE_CONCERN_SWAP, 1)
    # The tool list is the same, flag on or off.
    names = [getattr(t, "__name__", "") for t in off.kwargs["tools"]]
    assert names == [getattr(t, "__name__", "") for t in on.kwargs["tools"]]
    # The card writes off: no concern line, even with the concerns on.
    _card_writes(monkeypatch, "")
    assert "kind concern" not in _build(monkeypatch, True).kwargs["instructions"]


def test_a_forgotten_concern_offers_no_undo(watch_chat) -> None:
    """Review P2: a concern comes back only through a new offer, so its forget
    gives no undo line for the card and no "To undo" for the model."""
    watch_chat.profile["facts"].append(
        {"id": "f0009", "text": "late payroll", "kind": "concern"})
    out = _run(pt.profile_forget("f0009"))
    assert not out.startswith(pt.UNDO_PREFIX)
    assert _status_of(out)["status"] == "saved"
    assert pt.TO_UNDO not in out and pt.CONCERN_FORGOT in out


def test_a_spoken_undo_of_a_concern_says_why() -> None:
    """Review P2: the gateway's undo refusal of a concern has its own words."""
    assert pt._UNDO_REFUSALS["concern_offer_only"] != "There is no change to undo."
