"""The ``held`` key of a chat mail card form (task 5536, R7 fence).

A held run (``no_egress``) sends the text part alone, and an open run sends
HTML too. The card previews what goes out, so it must know which. It reads
the ``held`` key of its form (``mailBody.sendsTextOnly``), never ``classes``:
a reply card carries ``classes`` whenever ``EMAIL_HELD_CARD_SEND`` is on.

Three writers set the key, and the form cleaners must keep it:

* the agent's reply card (``compose_reply``), from ``_egress_held()``, the
  same value that the gateway record keeps as ``held`` for the act;
* the gateway's held new-mail form (``held_card.new_mail_form``);
* ``ask_tools.clean_reply_form`` and ``_clean_new_mail_form`` keep a true
  ``held`` and drop any other value.

A mutation that drops any one of them makes a held card preview HTML that
does not go out → red here.
"""
from __future__ import annotations

from typing import Any

import pytest
from acb_skills.ask_tools import _clean_new_mail_form, clean_reply_form
from gateway.routes.email.automation import held_card as hc

from tests.unit import _held_card_fakes as F
from tests.unit._held_card_fakes import email_tool_mode  # noqa: F401 - the owner and pack fixture

MAIL = "0b0b0b0b-0000-4000-8000-00000000000b"
BOX = "0a0a0a0a-0000-4000-8000-00000000000a"
KIM = "kim@client.test"


async def _reply_card(monkeypatch: pytest.MonkeyPatch, *, held: bool) -> dict[str, Any]:
    agents = F.load_email_agent(f"ea_card_held_{held}")
    cards: list[dict[str, Any]] = []

    async def post(_path: str, _body: dict[str, Any]) -> dict[str, Any]:
        return {"message_id": MAIL, "card_id": "c" * 32, "reply_all": False, "body": "Hi",
                "recipients": {"reply": {"to": [KIM], "cc": []},
                               "reply_all": {"to": [KIM], "cc": []}}}

    async def confirm(**kw: Any) -> None:
        cards.append(kw)

    monkeypatch.setattr(agents, "_post", post)
    monkeypatch.setattr(agents, "_egress_held", lambda: held)
    monkeypatch.setattr(agents, "_held_card_mode", lambda: False)
    monkeypatch.setattr("acb_skills.ask_tools.reply_card_channel_open", lambda: True)
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", confirm)
    await agents.compose_reply(MAIL, BOX)
    assert len(cards) == 1
    return cards[0]["reply"]


async def test_a_held_reply_card_says_held(monkeypatch) -> None:
    """Mutation: drop ``form["held"] = True`` in ``compose_reply`` → red."""
    assert (await _reply_card(monkeypatch, held=True)).get("held") is True


async def test_an_open_reply_card_does_not_say_held(monkeypatch) -> None:
    assert "held" not in await _reply_card(monkeypatch, held=False)


def _reply_form(**extra: Any) -> dict[str, Any]:
    people = {"to": [KIM], "cc": []}
    return {"message_id": MAIL, "mailbox": "Work", "subject": "Re: Rates", "body": "Hi",
            "original": {"from": KIM, "subject": "Rates", "received": "", "excerpt": ""},
            "recipients": {"reply": people, "reply_all": people}, "notices": [], "note": "",
            **extra}


def _new_form(**extra: Any) -> dict[str, Any]:
    people = {"to": [KIM], "cc": []}
    return {"kind": "new", "mailbox": "Work", "subject": "Rates", "body": "Hi",
            "recipients": {"reply": people, "reply_all": people}, "files": [],
            "notices": [], "note": "", **extra}


@pytest.mark.parametrize(("clean", "form"), [
    (clean_reply_form, _reply_form), (_clean_new_mail_form, _new_form)])
def test_the_cleaners_keep_a_true_held_only(clean, form) -> None:
    """Mutation: drop ``held`` from either cleaner → red."""
    assert clean(form(held=True))["held"] is True
    assert "held" not in clean(form(held="yes"))
    assert "held" not in clean(form())


def test_the_held_new_mail_form_says_held() -> None:
    """Mutation: drop ``"held": True`` from ``new_mail_form`` → red."""
    rows = [{"kind": "to", "address": KIM, "checked": True, "class": "known", "hint": ""}]
    form = hc.new_mail_form(rows, "Rates", "Hi", "Work")
    assert form["held"] is True
    assert _clean_new_mail_form(form)["held"] is True
