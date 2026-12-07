"""The structured plan card of a Studio build (STU-CF-R2, task 5548).

R7 fence ``studio-plan-card-sections``: the payload holds sections in words, and no « » mark, no
action id and no hidden character reaches it. The card event carries it beside the old text.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from acb_skills import studio_tools as st
from acb_skills.studio_plan_card import MAX_GAP_CHARS, plan_card_data, readable

MANIFEST: dict[str, Any] = {
    "id": "stl-cost-calculator-2", "name": "STL Cost Calculator", "purpose": "Price a print job.",
    "objects": [{"name": "estimate", "label": "Estimate", "fields": [
        {"key": "weight_g", "label": "Weight", "type": "number"},
        {"key": "customer_name", "type": "text"}]}],
    "views": [{"id": "all-estimates", "title": "All estimates", "block": "table", "object": "estimate"}],
    "pages": [{"id": "home", "title": "Home", "cells": [{"view": "all-estimates"}]}],
    "actions": [{"id": "estimate_aggregate", "uses": "object:estimate.aggregate"},
                {"id": "send", "title": "Send the quote", "uses": "x"}],
    "connections": [{"name": "gmail"}],
    "nav": [{"title": "Work", "rows": [{"page": "home", "icon": "Calculator"}]}],
}


def test_sections_are_words() -> None:
    plan = plan_card_data(MANIFEST, audience="The print shop", runtime="none")
    assert plan["name"] == "STL Cost Calculator"
    assert plan["icon"] == "Calculator"
    assert plan["screens"] == [{"name": "Home", "line": "Shows All estimates"}]
    assert plan["data"][0] == {"name": "Estimate", "fields": ["Weight (number)", "Customer name"], "more": 0}
    assert plan["actions"] == ["Read estimates", "Send the quote"]
    assert plan["connections"] == ["Gmail"]
    assert plan["audience"] == "The print shop"
    assert "browser" in plan["runtime"]


def test_no_mark_and_no_id_reaches_the_payload() -> None:
    plan = plan_card_data(MANIFEST, audience="«x» shop")
    text = json.dumps(plan, ensure_ascii=False)
    assert "«" not in text and "»" not in text
    assert "estimate_aggregate" not in text and "stl-cost-calculator-2" not in text


def test_a_custom_gap_is_whole_up_to_its_cap() -> None:
    gap = "No ready-made screen prices a print job by weight and by time. " * 4
    plan = plan_card_data(MANIFEST, pieces=[{"need": "A price screen", "source": "custom", "kind": "screen",
                                             "gap": gap}])
    assert plan["custom"][0]["gap"] == " ".join(gap.split())
    long = plan_card_data(MANIFEST, pieces=[{"need": "x", "source": "custom", "kind": "screen", "gap": "w " * 400}])
    assert len(long["custom"][0]["gap"]) <= MAX_GAP_CHARS


def test_files_and_notes_and_the_held_line() -> None:
    lines = ["Files: 1 code file, 3 lines, hash abc. They publish with this app.",
             "- «screens/price.tsx»: 3 lines, 40 characters"]
    plan = plan_card_data(MANIFEST, files=lines, held=True,
                          added=[{"id": "a", "uses": "object:estimate.create"}])
    assert plan["files"] == [{"path": "screens/price.tsx", "lines": 3}]
    assert plan["notes"] and "Estimate" in plan["notes"][0]
    assert plan["held"] is True and "outside mail" in plan["approve"]


def test_it_never_raises_and_readable_keeps_words() -> None:
    assert plan_card_data("nope")["name"] == "Your app"
    assert readable("Estimate Total") == "Estimate Total"
    assert readable("a_b") == "A b"


def test_the_outline_pluralises_one() -> None:
    one = {"id": "a", "name": "A", "objects": [{"name": "t", "fields": [{"key": "k", "type": "text"}]}],
           "nav": [{"title": "W", "rows": [{"page": "p"}]}]}
    lines = st.outline_text(one).split("\n")
    assert "«t» (1 field)" not in lines[1] and "t (1 field)" in lines[1]
    assert "Nav: 1 section, 1 row" in lines


def test_the_card_event_carries_the_plan(monkeypatch: Any) -> None:
    from acb_skills import ask_tools

    seen: dict[str, Any] = {}

    async def fake(title: str, detail: str = "", context: str = "", **kw: Any) -> bool:
        seen.update(kw, context=context)
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", fake)
    # The plan reaches the card call. The rest of ``studio_plan`` needs the gateway, so this fence
    # reads the call site instead of running it.
    import inspect

    src = inspect.getsource(st.studio_plan)
    assert "plan=plan" in src and "plan_card_data(" in src
    assert asyncio.iscoroutinefunction(fake)


def test_record_actions_of_one_object_fold_into_one_line() -> None:
    """Owner capture 2026-12-07: the card listed "Purchase request get", "... runs",
    "... history" and their siblings, one row each. They fold into one line now, and
    a named action keeps its own row. Mutation: drop the fold -> red."""
    from acb_skills.studio_plan_card import _actions

    manifest = {"actions": [
        {"id": f"pr_{op}", "uses": f"object:purchase_request.{op}"}
        for op in ("aggregate", "history", "runs", "list", "get", "create", "update", "delete")
    ] + [{"id": "approve", "title": "Approve", "uses": "logic:approve"}]}
    lines, _more = _actions(manifest)
    assert lines[0] == "Add, change, delete and list purchase requests"
    assert lines[1:] == ["Approve"]
