"""A hidden character of a name turns no approval card around (task 7408).

A member approves what the card shows. A name that held U+202E drew the rest of
its line backwards, so 1,250.50 read as 05.052,1. The rule sits at the one
function that sends each card, ``ask_tools.request_confirmation``, so it binds
every app. The CRM does it before its card budget too.

R7, each with the mutation that turns it red:

* ``test_no_card_sends_a_hidden_character`` - drop ``_card_seen`` in
  ``request_confirmation``.
* ``test_a_row_of_a_card_sends_no_hidden_character`` - drop it in
  ``clean_card_rows``.
* ``test_a_real_word_and_an_emoji_stay`` - escape each joiner.
* ``test_a_long_crm_card_keeps_its_last_field`` - drop ``hidden_escaped`` in
  ``_fields_block``.
* ``test_a_crm_field_name_forges_no_line`` - drop ``one_line(key)``.
* ``test_each_crm_card_with_marks_says_so`` - drop ``fenced=True`` of one card.
  ``_crm_agent_fakes`` checks the same on each card that a CRM test draws.
"""
from __future__ import annotations

import ast
import asyncio
import importlib

import pytest
from acb_common.card_body import CARD_CLIP
from acb_skills.hidden_text import find_hidden, hidden_escaped
from orchestrator import executor

from tests.unit._crm_agent_fakes import agent_source, load_agent_module

at = importlib.import_module("acb_skills.ask_tools")

THREAD = "t-hidden-card"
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
        assert hidden_escaped(name) in value[part], part
    assert value["context"].endswith("\nprice: 1,250.50")


def test_a_row_of_a_card_sends_no_hidden_character() -> None:
    bad = f"invoice{chr(0x202E)}fdp.exe"
    row = {"id": "f1", "label": bad, "hint": bad, "warning": bad}
    (sent,) = at.clean_card_rows([row])
    assert sent["label"] == sent["hint"] == sent["warning"] == "invoice\\u202efdp.exe"


@pytest.mark.parametrize("text", [
    "नमस्ते", "می‌خواهم", "👨‍👩‍👧 and ❤️", "a\nb\tc", "Müller & Söhne", "שלום 1,250.50",
])
def test_a_real_word_and_an_emoji_stay(text: str) -> None:
    assert hidden_escaped(text) == text


def test_a_second_run_changes_nothing() -> None:
    once = hidden_escaped("a".join(HIDDEN))
    assert hidden_escaped(once) == once


def test_a_long_crm_card_keeps_its_last_field() -> None:
    agents = load_agent_module()
    name = chr(0x202E) * 300
    body = agents._fields_block({"name": name, "description": "x" * 5000, "price": "1,250.50"})
    value = _sent("Add?", "", body)
    assert len(body) <= CARD_CLIP
    assert value["context"] == str(body)
    assert "\nprice: 1,250.50" in value["context"]


def test_a_crm_field_name_forges_no_line() -> None:
    agents = load_agent_module()
    body = agents._fields_block({"Size\nprice: 1": "XL"}, note="Note")
    assert body == "Note\nSize price: 1: XL"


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
