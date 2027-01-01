"""The structured plan card of a Studio build (STU-CF-R2, task 5548).

R7 fence ``studio-plan-card-sections``: the payload holds sections in words, and no « » mark, no
action id and no hidden character reaches it. The card event carries it beside the old text.
"""

from __future__ import annotations

import json
import re
from typing import Any

from acb_common.studio_manifest import validate_manifest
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


def test_the_card_call_builds_the_plan_only_on_the_code_first_flag() -> None:
    """STU-LAND (task 5554). The event carries the sections only for an org on STUDIO_CODE_FIRST_ORGS. The
    behaviour of both arms is fenced in ``test_studio_package_tools.py``
    (``test_the_plan_card_carries_its_sections_only_on_the_code_first_flag``). This reads the call site."""
    import inspect

    src = inspect.getsource(st.studio_plan)
    assert "first = _code_first()" in src and "    if first:\n        sections[\"plan\"] = plan_card_data(" in src
    assert "**sections)" in src and "plan=plan" not in src


#: One manifest that holds every part that the text of the card names (STU-LAND, task 5554).
FULL: dict[str, Any] = {
    **MANIFEST,
    "objects": [{"name": "estimate", "label": "Estimate", "fields": [
        {"key": "weight_g", "label": "Weight", "type": "number", "hot": True, "required": True},
        {"key": "customer_name", "type": "text"}],
        "rules": [{"kind": "required_if", "field": "customer_name"}]},
        {"name": "printer", "label": "Printer", "fields": [{"key": "model", "type": "text"}]}],
    "views": [{"id": "all-estimates", "title": "All estimates", "block": "table", "object": "estimate"},
              {"id": "printers", "title": "Printers", "block": "table", "object": "printer"}],
    "workflows": [{"id": "quote-follow-up", "title": "Quote follow-up"}, {"id": "daily-digest"}],
    "skill": {"actions": ["send"]},
    "connections": [{"name": "gmail", "as": "sales@print.test"}],
}

#: The sections of the outline that hold a count, and the key of each twin in the plan.
_COUNTED = {"Objects": "data", "Pages": "screens", "Workflows": "workflows", "Connections": "connections",
            "Views": "views", "Actions": "actions"}


def _twin(line: str, plan: dict[str, Any]) -> str | None:
    """The section that *line* of the card text names, after a check that *plan* holds its twin."""
    head = line.split(" ", 1)[0].rstrip(":")
    if line.startswith("App "):
        assert plan["name"] == "STL Cost Calculator"
        return "app"
    if head in _COUNTED:
        n = int(line.split("(", 1)[1].split(")", 1)[0])
        key = _COUNTED[head]
        shown = len(plan[key]) + plan.get(f"{key}_more", 0)
        # The record actions of one object fold into one line, so the count of actions is a floor.
        assert (shown >= 1) if head == "Actions" else (shown == n), (line, plan[key])
        # STU-LAND review P2.3: the account of a connection shows in the plan as in the text.
        for account in re.findall(r" as «([^»]*)»", line) if head == "Connections" else []:
            assert any(c.endswith(f" as {account}") for c in plan["connections"]), (line, plan["connections"])
        return head
    checks = {
        "Nav:": ("nav", lambda: plan["nav"] == "1 menu section, 1 menu row"),
        "Skill: yes": ("skill", lambda: "1 action" in plan["skill"]),
        "Parts:": ("parts", lambda: plan["parts"] == int(line.split(": ", 1)[1])),
        "Fields:": ("tables", lambda: plan["tables"] == line),
        "Runtime:": ("runtime", lambda: bool(plan["runtime"])),
        "For:": ("audience", lambda: plan["audience"] == "The print shop"),
        "First screen:": ("first", lambda: plan["screens"][0]["name"] == "Home"),
        "Pieces:": ("pieces", lambda: bool(plan["custom"] and plan["ready_made"])),
        "Files:": ("files", lambda: plan["files_summary"] == {"count": 2, "lines": 4, "hash": "f" * 12}
                   and len(plan["files"]) == 2),
    }
    for prefix, (name, ok) in checks.items():
        if line.startswith(prefix):
            assert ok(), (line, plan)
            return name
    if line.startswith("Record actions"):
        assert plan["notes"]
        return "note"
    if line == st.COST_LINE:
        assert plan["cost"]
        return "cost"
    if line in (st.PLAN_APPROVE_CLEAR, st.PLAN_APPROVE_HELD):
        assert plan["approve"]
        return "approve"
    return None


def test_each_section_of_the_card_text_has_its_twin_in_the_plan() -> None:
    """STU-LAND (task 5554), item 1 of the verifier: no structured card hides what Approve publishes. The
    facts come from the TEXT of the card: each line names a section, and the plan must hold it. Mutation:
    drop the workflows, the views, the skill, the tables line, the nav, the parts or the file hash -> red."""
    files = st.files_card_lines({"screens/price.tsx": "a\nb\nc\n", "screens/list.tsx": "x\n"}, "f" * 64)
    assert files is not None
    pieces = [{"need": "A price screen", "source": "custom", "kind": "screen", "gap": "No piece prices it."},
              {"need": "A list", "source": "prebuilt", "id": "table"}]
    added = [{"id": "estimate_create", "uses": "object:estimate.create"}]
    text = st.plan_card_text(FULL, added=added, pieces=pieces, audience="The print shop", files=files)
    plan = plan_card_data(FULL, added=added, pieces=pieces, audience="The print shop", files=files,
                          parts=st.parts_count(FULL), tables=st.structure_line(FULL))
    seen = {s for s in (_twin(line, plan) for line in text.split("\n")) if s}
    want = {"app", "Objects", "Actions", "Views", "Pages", "nav", "Workflows", "skill", "Connections", "parts",
            "tables", "runtime", "audience", "first", "pieces", "files", "note", "cost", "approve"}
    assert want <= seen, sorted(want - seen)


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



def test_a_custom_piece_past_the_cap_still_shows_as_more() -> None:
    """STU-LAND review P2.3. The plan holds at most 12 custom pieces, and ``custom_more`` counts the rest, so the
    card never hides a custom piece that Approve builds. Mutation: drop ``custom_more`` -> red."""
    from acb_skills.studio_plan_card import MAX_CUSTOM

    pieces = [{"need": f"Screen {i}", "source": "custom", "kind": "screen", "gap": "No piece does it."}
              for i in range(MAX_CUSTOM + 3)]
    plan = plan_card_data(MANIFEST, pieces=pieces)
    assert len(plan["custom"]) == MAX_CUSTOM and plan["custom_more"] == 3
    assert plan_card_data(MANIFEST, pieces=pieces[:2])["custom_more"] == 0


def test_first_mode_payload_uses_plain_words() -> None:
    """STU-PLAN-CARD (task 5554): with ``first`` the payload holds no type mark, no parts count, no tables
    line, no menu line and no cost line, and it says ``first``. Without it the payload is the one of before.
    Mutation: drop the ``first`` arm of ``_data``, ``_runtime`` or the tables line -> red."""
    manifest = {**MANIFEST, "objects": [{"name": "meal", "label": "Meal", "fields": [
        {"key": "kind", "label": "Meal", "type": "select"}, {"key": "how", "label": "How to feed", "type": "longText"}]}]}
    plan = plan_card_data(manifest, parts=3, tables="Fields: 12 (3 hot, 6 required). Rules: 0.", runtime="none", first=True)
    assert plan["first"] is True
    assert plan["data"][0]["fields"] == ["Meal", "How to feed"]
    assert plan["parts"] == 0 and plan["tables"] == "" and plan["nav"] == "" and plan["cost"] == "" and plan["runtime"] == ""
    assert plan_card_data(manifest, runtime="sandbox", first=True)["runtime"] == "Part of it runs on a server."
    old = plan_card_data(manifest, parts=3, tables="Fields: 12.", first=False)
    assert old["first"] is False and old["data"][0]["fields"] == ["Meal (choice)", "How to feed (long text)"]
    assert old["parts"] == 3 and old["cost"] == "Build cost: not priced yet."


def _sending(objects: int) -> dict[str, Any]:
    """An app whose *objects* objects each send the text of 4 fields. Each name is as long as the rules allow."""
    keys = [f"{letter * 47}{letter}" for letter in "abcd"]
    names = [f"t{n:02}_{'x' * 44}" for n in range(objects)]
    return {"studio": 1, "id": "claims", "name": "Claims", "purpose": "Track claims.", "shell": {"search": names},
            "objects": [{"name": n, "fields": [{"key": k, "type": "text"} for k in keys],
                         "search": {"fields": keys, "semantic": True}} for n in names]}


def test_each_card_that_a_member_approves_names_all_text_that_goes_out() -> None:
    """BRAIN-10h. Off ``STUDIO_CODE_FIRST_ORGS`` the plan card is the approval of the publish. Mutations, each red:
    drop ``sent_lines`` of ``plan_card_text`` or of ``_package_rows``, or count the names with ``_line``."""
    doc = _sending(6)
    assert validate_manifest(doc) == []
    rows = "\n".join(text for _key, text in st._package_rows(doc, "a" * 64))
    for text in (st.plan_card_text(doc)[: st.CARD_CLIP], rows):
        for obj in doc["objects"]:
            names = ", ".join(f"«{k}»" for k in obj["search"]["fields"])
            assert (f"The text of {names} in each record of «{obj['name']}» goes to an outside AI service, "
                    "so that search finds it by meaning.") in text, obj["name"]
    assert "outside AI service" not in st.plan_card_text({**doc, "shell": {}})


async def test_a_plan_whose_text_that_goes_out_does_not_fit_shows_no_card(monkeypatch) -> None:
    """Mutation: drop the refusal in ``studio_plan`` -> red (a cut card shows, and a yes approves what it hides)."""
    from acb_skills import ask_tools

    async def checked(doc: Any, _diff: Any) -> dict[str, Any]:
        return {"ok": True, "manifest": doc}

    async def nothing(*_a: Any) -> Any:
        return {}, []

    async def no_files(*_a: Any) -> Any:
        return [], None

    async def no_hold() -> bool:
        return False

    async def shown(*_a: Any, **_k: Any) -> bool:
        raise AssertionError("a card shows")

    for name, new in (("_checked", checked), ("_plan_app", nothing), ("_plan_files", no_files), ("_chat_must_ask", no_hold)):
        monkeypatch.setattr(st, name, new)
    monkeypatch.setattr(st, "_code_first", lambda: False)
    monkeypatch.setattr(ask_tools, "request_confirmation", shown)
    out = await st.studio_plan(_sending(20))
    assert out["ok"] is False and out["errors"][0]["message"] == st._PLAN_SENT_WONT_FIT, out


def test_the_refusal_of_a_plan_card_names_its_cause() -> None:
    """A plan with code files. Mutations, each red: answer the words of the files when only the text that goes
    out is too long, or show these lines on the code-first flag, where the publish card names the text."""
    doc, files = _sending(9), ["Files: 1", "- «screens/a/index.tsx»"]
    text = st.plan_card_text(doc, files=files)
    assert len(text) > st.CARD_CLIP
    assert st._plan_unfit(doc, text, files, None, False)["errors"][0]["message"] == st._PLAN_SENT_WONT_FIT
    # No file, and the lines of the sent text are whole: the cut would hide the consent lines after them.
    text = st.plan_card_text(doc, closes=["claim"])
    assert "\n".join(st.sent_lines(doc)) in text[: st.CARD_CLIP] and len(text) > st.CARD_CLIP
    assert st._plan_unfit(doc, text, [], None, False)["errors"][0]["message"] == st._PLAN_SENT_WONT_FIT
    on = st.plan_card_text(doc, files=files, first=True)
    assert "outside AI service" not in on and st._plan_unfit(doc, on, files, None, True) is None
    quiet, long = {**doc, "shell": {}}, [f"- «screens/{'x' * 60}/{n}.tsx»" for n in range(60)]
    for app in (quiet, _sending(1)):
        text = st.plan_card_text(app, files=long)
        assert st._plan_unfit(app, text, long, None, False)["errors"][0]["message"] == st._PLAN_FILES_WONT_FIT
    assert st._plan_unfit(quiet, st.plan_card_text(quiet), [], None, False) is None
