"""A hidden character turns no form of an approval card around (task 7477).

Task 7408 covers the title, the detail, the text and the rows of a card. A form
goes to the client beside them, and it kept U+202E. Two rules:

* A text that no answer sends back shows one U+FFFD for each hidden character.
* A value that the answer sends back never gets a sign, because the sign would be
  written. So a hidden character there gives no form.

R7, each with the mutation that turns it red:

* ``test_a_reply_form_shows_the_sign_in_each_line`` - drop ``_card_seen`` in
  ``_clip_line``, in ``_whole_line`` or at ``excerpt``.
* ``test_an_address_with_a_hidden_character_shows_no_card`` - drop the check in
  ``_clean_recipients``.
* ``test_a_new_mail_*`` - drop the check of the subject, or ``_card_seen`` at the note.
* ``test_the_filler_of_a_newsletter_*`` - use ``_card_seen`` alone in ``_excerpt``.
* ``test_what_changed_*`` - drop ``_card_seen`` in ``_new_mail_changed``.
* ``test_an_edit_form_with_a_hidden_character_is_no_form`` - drop the check in
  ``clean_task_edit_form``.
* ``test_a_plan_form_with_a_hidden_character_is_no_form`` - drop it in
  ``clean_plan_form``.
* ``test_a_studio_plan_and_an_earlier_draft_show_the_sign`` - send ``plan`` as it is.
* ``test_a_line_separator_gets_the_sign`` - drop ``_LINE_SEPARATORS``.
"""
from __future__ import annotations

import copy
from typing import Any

import pytest
from acb_skills.ask_tools import clean_earlier, clean_reply_form
from acb_skills.hidden_text import hidden_marked, holds_hidden
from acb_skills.plan_edit_card import clean_plan_form
from acb_skills.task_card import create_task_form

from tests.unit.test_card_hidden_characters import _sent
from tests.unit.test_plan_edit_card import FORM

SEEN = chr(0xFFFD)
HIDDEN = pytest.mark.parametrize(
    "ch", [chr(c) for c in (0x202E, 0x2066, 0x200B)], ids=["RLO", "LRI", "ZWSP"])


def _reply(**over: Any) -> dict[str, Any]:
    people = {"to": ["ravi@contoso.test"], "cc": []}
    return {"message_id": "m1", "mailbox": "me@contoso.test", "subject": "Quote",
            "original": {"from": "Ravi", "subject": "Quote", "received": "today", "excerpt": "Hi"},
            "recipients": {"reply": people, "reply_all": copy.deepcopy(people)},
            "body": "Hello", "note": "", "notices": [], **over}


def _task(**over: Any) -> Any:
    return create_task_form(**{
        "project_id": "0b6f6f3e-7f0e-4d0c-9a55-0d3f5a9b1c11", "due": "", "start": "",
        "status": "To do", "important": None, "leveraged": False, "description": "Pay 1,250",
        "assignees": ["ravi@contoso.test"], **over})


@HIDDEN
def test_a_reply_form_shows_the_sign_in_each_line(ch: str) -> None:
    bad, good = f"Pay {ch}1,250", f"Pay {SEEN}1,250"
    form = clean_reply_form(_reply(
        mailbox=bad, subject=bad, note=bad, notices=[bad], marks={"ravi@contoso.test": bad},
        original={k: bad for k in ("from", "subject", "received", "excerpt")}))
    assert form is not None and not holds_hidden(form)
    assert [form[k] for k in ("mailbox", "subject", "note")] == [good] * 3
    assert form["notices"] == [good]
    assert form["original"] == {"from": good, "subject": good, "received": good,
                                "excerpt": "Pay 1,250"}
    assert form["marks"] == {"ravi@contoso.test": good}


def test_the_filler_of_a_newsletter_shows_no_row_of_signs() -> None:
    filler = (chr(0x34F) + chr(0x200C) + " ") * 50
    original = {"excerpt": f"Sale now {filler}{chr(0x2028)}Buy"}
    form = clean_reply_form(_reply(original=original))
    assert form is not None and SEEN not in form["original"]["excerpt"]
    assert form["original"]["excerpt"].split() == ["Sale", "now", "Buy"]


@HIDDEN
def test_what_changed_on_a_new_mail_shows_the_sign(ch: str) -> None:
    bad = f"ravi@{ch}contoso.test"
    form = clean_reply_form(_reply(
        kind="new", changed={"cc": {"added": ["a@contoso.test"], "removed": [bad]}}, revises="a" * 32, draft=2))
    assert form is not None and not holds_hidden(form)
    assert form["changed"]["cc"] == {"added": ["a@contoso.test"], "removed": [bad.replace(ch, SEEN)]}


@HIDDEN
@pytest.mark.parametrize("kind", ["reply", "new"])
def test_an_address_with_a_hidden_character_shows_no_card(ch: str, kind: str) -> None:
    people = {"to": [f"ravi@{ch}contoso.test"], "cc": []}
    with pytest.raises(ValueError, match="hidden character"):
        clean_reply_form(_reply(kind=kind, recipients={"reply": people, "reply_all": people}))


@HIDDEN
def test_a_new_mail_subject_with_a_hidden_character_shows_no_card(ch: str) -> None:
    with pytest.raises(ValueError, match="hidden character"):
        clean_reply_form(_reply(kind="new", subject=f"Pay {ch}1,250"))


@HIDDEN
def test_a_new_mail_form_shows_the_sign_in_each_line(ch: str) -> None:
    bad, good = f"a{ch}fdp.exe", f"a{SEEN}fdp.exe"
    form = clean_reply_form(_reply(
        kind="new", mailbox=bad, note=bad, notices=[bad], files=[bad],
        file_rows=[{"id": "f1", "label": bad, "hint": bad}], earlier=bad))
    assert form is not None and not holds_hidden(form)
    assert form["files"] == form["notices"] == [good]
    assert form["file_rows"][0]["label"] == form["note"] == form["earlier"] == good


@HIDDEN
def test_an_edit_form_with_a_hidden_character_is_no_form(ch: str) -> None:
    assert _task() is not None
    for over in ({"description": f"Pay {ch}1,250"}, {"status": f"To{ch} do"},
                 {"assignees": [f"ravi@{ch}contoso.test"]}):
        assert _task(**over) is None, over


def test_an_edit_form_keeps_a_real_word_and_its_lines() -> None:
    text = "नमस्ते " + chr(0x1F468) + chr(0x200D) + chr(0x1F469) + "\n\tPay 1,250\r\nend"
    form = _task(description=text)
    assert form is not None and form["values"]["description"] == text


@HIDDEN
def test_a_plan_form_with_a_hidden_character_is_no_form(ch: str) -> None:
    assert clean_plan_form(copy.deepcopy(FORM))
    places = 0
    for row in (*FORM["milestones"], *FORM["tasks"]):
        for key, value in row.items():
            if key in ("key", "date", "owner", "after") or not (value and isinstance(value, str)):
                continue
            form = copy.deepcopy(FORM)
            twin = next(r for r in (*form["milestones"], *form["tasks"]) if r == row)
            twin[key] = value + ch + "x"
            places += 1
            with pytest.raises(ValueError, match="plan form"):
                clean_plan_form(form)
    with pytest.raises(ValueError, match="plan form"):
        clean_plan_form({**copy.deepcopy(FORM), "project": f"A{ch}B"})
    assert places >= 2


@HIDDEN
def test_a_studio_plan_and_an_earlier_draft_show_the_sign(ch: str) -> None:
    bad = f"Pay {ch}1,250"
    plan = {"name": bad, "screens": [{"title": bad}], "notes": (bad,), "parts": 3, "first": True}
    value = _sent("Build?", "", "x", plan=plan, earlier={"earlier": bad})
    good = f"Pay {SEEN}1,250"
    assert value["plan"] == {"name": good, "screens": [{"title": good}], "notes": [good],
                             "parts": 3, "first": True}
    assert value["earlier"] == clean_earlier({"earlier": bad})["earlier"] == good
    assert plan["name"] == bad, "the gate changes no value of the caller"


@pytest.mark.parametrize("ch", ["\u2028", "\u2029"])
def test_a_line_separator_gets_the_sign(ch: str) -> None:
    assert hidden_marked(f"a{ch}price: 1") == f"a{SEEN}price: 1"
    assert _sent("t", "", f"name: a{ch}price: 1")["context"] == f"name: a{SEEN}price: 1"
