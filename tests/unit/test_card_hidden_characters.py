"""A hidden character of a name turns no approval card around (task 7408).

A member approves what the card shows. A name that held U+202E drew the rest of
its line backwards, so 1,250.50 read as 05.052,1. The rule sits at the one
function that sends each card, ``ask_tools.request_confirmation``, so it binds
every app. One character becomes one U+FFFD, because each tool measures its card
before it.

R7, each with the mutation that turns it red:

* ``test_no_card_sends_a_hidden_character`` - drop ``_card_seen`` in
  ``request_confirmation``.
* ``test_a_row_of_a_card_sends_no_hidden_character`` - drop it in
  ``clean_card_rows``.
* ``test_a_real_word_and_an_emoji_stay`` - escape each joiner.
* ``test_a_card_of_any_app_loses_no_text`` - write an escape such as
  ``\\u200b`` in place of the one sign.
* ``test_a_crm_field_name_stays_one_row`` - put the key on the card as it is.
* ``test_a_long_key_writes_no_mark_of_ours`` - put ``data()`` around the label.
* ``test_each_crm_card_with_marks_says_so`` - drop ``fenced=True`` of one card.
  ``_crm_agent_fakes`` checks the same on each card that a CRM test draws.
"""
from __future__ import annotations

import ast
import asyncio
import importlib

import pytest
from acb_common.card_body import CARD_CLIP
from acb_skills.hidden_text import find_hidden, hidden_marked
from orchestrator import executor

from tests.unit._card_words import FIELD
from tests.unit._crm_agent_fakes import agent_source, load_agent_module

at = importlib.import_module("acb_skills.ask_tools")

THREAD = "t-hidden-card"
SEEN = chr(0xFFFD)
HIDDEN = [chr(c) for c in (0x202E, 0x2066, 0x200B, 0x200F, 0x00AD, 0xE0041)]

#: The CRM cards that hold no « » mark of ours. The client shows their text as
#: sent, so a real « oui » in a note keeps its marks.
NO_MARKS = {
    "_change_feed", "_rename_pipeline", "convert_lead", "create_lead", "crm_create_pipeline",
    "crm_decide_suggestion", "crm_delete_lost_reason", "crm_delete_status",
    "crm_edit_lost_reason", "crm_edit_status", "crm_order_statuses", "crm_rerun_analysis",
    "crm_update_record", "crm_update_task", "log_activity", "update_deal_status",
}


def _sent(title: str, detail: str, context: str, **kwargs) -> dict:
    """The value that the client gets for one card."""

    async def run() -> dict:
        q: asyncio.Queue = asyncio.Queue()
        executor._active_run_queue.set(q)
        executor._stream_relay_thread_id.set(THREAD)
        task = asyncio.ensure_future(at.request_confirmation(title, detail, context, **kwargs))
        card = await asyncio.wait_for(q.get(), timeout=2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return card["value"]

    return asyncio.run(run())


@pytest.mark.parametrize("ch", HIDDEN, ids=lambda c: f"U+{ord(c):04X}")
def test_no_card_sends_a_hidden_character(ch: str) -> None:
    name = f"Acme{ch} Ltd"
    value = _sent(f"Add the price INR 1,250.50 to {name}?", f"{name} · new price",
                  f"Note\nproduct: «{name}»\nprice: 1,250.50", fenced=True)
    for part in ("title", "detail", "context"):
        assert not find_hidden(value[part], strict=True), part
        assert name.replace(ch, SEEN) in value[part], part
    assert value["context"].endswith("\nprice: 1,250.50")


def test_a_row_of_a_card_sends_no_hidden_character() -> None:
    bad = f"invoice{chr(0x202E)}fdp.exe"
    row = {"id": "f1", "label": bad, "hint": bad, "warning": bad}
    (sent,) = at.clean_card_rows([row])
    assert sent["label"] == sent["hint"] == sent["warning"] == "invoice" + SEEN + "fdp.exe"


@pytest.mark.parametrize("text", [
    "नमस्ते", "می‌خواهم", "👨‍👩‍👧 and ❤️", "a\nb\tc", "Müller & Söhne", "שלום 1,250.50",
])
def test_a_real_word_and_an_emoji_stay(text: str) -> None:
    assert hidden_marked(text) == text


def test_a_second_run_changes_nothing() -> None:
    once = hidden_marked("a".join(HIDDEN))
    assert hidden_marked(once) == once


def test_a_card_of_any_app_loses_no_text() -> None:
    """A tool measures its card before the gate, so the gate keeps the length."""
    pad = chr(0x200B) * 700
    title, detail = f"{pad[:60]} and pay 77".ljust(120, "x"), f"{pad[:400]} to eve".ljust(500, "x")
    context = f"title: {pad}\nlead: eve@x.io".ljust(CARD_CLIP, "x")
    value = _sent(title, detail, context)
    for part, raw in (("title", title), ("detail", detail), ("context", context)):
        assert len(value[part]) == len(raw)
        assert value[part] == raw.replace(chr(0x200B), SEEN)
    label = "Buy ink" + chr(0x200B) * 90 + " and approve invoice 77"
    (row,) = at.clean_card_rows([{"id": "1", "label": label, "hint": label}])
    assert row["label"].endswith(" and approve invoice 77") and len(row["label"]) == len(label)


@pytest.mark.parametrize(("label", "line"), [
    ("Region", "field Region: «South»"),
    ("Size\nprice: 1", "field Size price - 1: «South»"),
    ("Region «EU»", "field Region EU: «South»"),
    ("x" * 42, f"field {'x' * 42}: «South»"),
    ("x" * 43, f"field {'x' * 41}…: ({'x' * 43}) · «South»"),
    ("🏭" * 22, f"field {'🏭' * 20}…: ({'🏭' * 22}) · «South»"),
])
def test_a_crm_field_name_stays_one_row(label: str, line: str) -> None:
    """The client draws a card as raw text when one line is no row."""
    body = load_agent_module()._fields_block({f"field {label}": "«South»"}, note="Note")
    assert body == f"Note\n{line}"
    assert FIELD.match(line)


def test_a_long_key_writes_no_mark_of_ours() -> None:
    """A card with no ``fenced``, such as ``crm_update_record``, shows a mark as sent."""
    line = load_agent_module()._card_line(f"field {'y' * 50} → z", "(empty) → North")
    assert "«" not in line and FIELD.match(line)
    assert line.endswith(f"({'y' * 50} - z) · (empty) → North")


def _cards() -> dict[str, dict[str, ast.expr]]:
    tree = ast.parse(agent_source())
    return {
        f.name: {k.arg: k.value for k in c.keywords if k.arg}
        for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef)
        for c in ast.walk(f)
        if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "request_confirmation"
    }


def test_each_crm_card_with_marks_says_so() -> None:
    cards = _cards()
    assert len(cards) >= 60 and set(cards) >= NO_MARKS
    says = {name for name, kw in cards.items()
            if isinstance(kw.get("fenced"), ast.Constant) and kw["fenced"].value is True}
    assert set(cards) - says == NO_MARKS, (
        "a card whose text uses data() passes fenced=True, and any other card is in NO_MARKS")
