"""One bad address on a received mail does not stop the reply (task 7477).

Any sender can write a Cc with a hidden character. The reply form refuses such an
address, so without the check in the gateway each reply to that mail failed with no
reason, after its draft was saved.

R7, each with the mutation that turns it red:

* ``test_a_bad_cc_*`` - take ``_showable`` out of ``_Mail``, or the count out of
  ``reply_to_notices``.
* ``test_a_bad_sender_or_reply_to_*`` - drop ``ANSWER_ADDRESS_REFUSED`` in ``reply_card``.
* ``test_a_bad_address_of_the_draft_*`` - take ``_showable`` out of ``_draft_people``.

No test sends a mail.
"""
from __future__ import annotations

import types
from typing import Any

import pytest
from acb_skills.ask_tools import clean_reply_form
from fastapi import HTTPException
from gateway.routes.email.automation import reply_card as rc

from tests.unit import _held_card_fakes as F
from tests.unit._held_card_fakes import email_tool_mode  # noqa: F401 - OA-7b: owner and pack
from tests.unit.test_recipient_intent import ANANDA, MAIL, SAGAR, _mail, _World

HIDDEN = pytest.mark.parametrize(
    "ch", [chr(c) for c in (0x202E, 0x2066, 0x200B)], ids=["RLO", "LRI", "ZWSP"])


def _bad(ch: str) -> str:
    return f"asha@{ch}x.test"


@HIDDEN
async def test_a_bad_cc_leaves_the_card_and_the_draft_and_the_card_says_so(
        ch: str, monkeypatch: Any) -> None:
    w = _World(monkeypatch, _mail(cc=[ANANDA, _bad(ch)]))
    out = await w.card()
    agents = F.load_email_agent(f"ea_hidden_{ord(ch)}")
    form = clean_reply_form(agents._reply_form(out, True))
    assert form is not None, "the card shows"
    assert form["recipients"]["reply_all"]["cc"] == [ANANDA]
    assert any("1 address of this conversation holds a hidden character" in n
               for n in form["notices"])
    assert w.drafts and all(_bad(ch) not in [*to, *cc] for to, cc in w.drafts)
    await w.act(out, to=[SAGAR], cc=[ANANDA])
    assert w.sent[0].cc == [ANANDA], "the act derives the same list"


@HIDDEN
@pytest.mark.parametrize("where", ["sender", "reply_to"])
async def test_a_bad_sender_or_reply_to_is_refused_before_a_draft(
        ch: str, where: str, monkeypatch: Any) -> None:
    mail = _mail(cc=[ANANDA])
    setattr(mail, where, _bad(ch) if where == "sender" else [_bad(ch)])
    w = _World(monkeypatch, mail)
    with pytest.raises(HTTPException) as err:
        await w.card()
    assert err.value.status_code == 422 and "hidden character" in err.value.detail
    assert not w.drafts and not w.sent


@HIDDEN
async def test_a_bad_address_of_the_draft_is_left_out_and_counted(
        ch: str, monkeypatch: Any) -> None:
    w = _World(monkeypatch)
    row = types.SimpleNamespace(cc_addresses=[{"email": _bad(ch)}, {"email": ANANDA}],
                                bcc_addresses=[{"email": _bad(ch)}])

    async def execute(*_a: Any, **_k: Any) -> Any:
        return types.SimpleNamespace(fetchone=lambda: row)

    monkeypatch.setattr(w.db, "execute", execute)
    w.mail.thread_id = "t-1"
    assert await rc._draft_people(w.mail) == ([ANANDA], [])
    assert "2 addresses" in w.mail.reply_to_notices()[-1]


def test_a_mail_with_good_addresses_says_nothing_new() -> None:
    assert _mail(cc=[ANANDA]).reply_to_notices() == []
    assert MAIL
