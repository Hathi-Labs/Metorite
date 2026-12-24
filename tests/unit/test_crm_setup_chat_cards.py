"""SET-1b (task 6264): the setup conversation of the CRM assistant.

The two cards ``crmSetupUnderstood`` and ``crmSetupPath`` are held by the
catalog fence (``test_genui_catalog_lockstep.py``) and by the vitest files
``crmSetupCards.test.ts`` and ``crmSetupCards.render.test.ts``. This file holds
the Python side: the result card that ``crm_apply_setup`` draws, and the
prompt block that sends Mira through the cards.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from tests.unit._crm_agent_fakes import load_agent_module

_M = load_agent_module("crm_assistant_agent_setup_cards")
REPO = Path(__file__).resolve().parents[2]
MADE = {"pipelines": [{"name": "Pump sales"}, {"name": "AMC"}], "stages": 10,
        "change_set_id": "s-1", "undo_until": "2026-12-20T09:30:00+00:00"}


def test_the_result_card_shows_counts_the_undo_pill_and_the_end_date() -> None:
    card = _M._setup_result_card(MADE, 10)
    assert [(s["label"], s["value"]) for s in card["stats"]] == [("Pipelines", 2), ("Stages", 10)]
    assert card["pills"][0] == "Undo this setup"
    assert card["note"] == "You can undo this setup until 20 Dec 2026."


def test_a_setup_of_fields_only_counts_fields_and_no_pipelines() -> None:
    card = _M._setup_result_card({"pipelines": [], "fields": [{"label": "Region"}, {"label": "Size"}]}, 0)
    assert [(s["label"], s["value"]) for s in card["stats"]] == [("Fields", 2)]
    both = _M._setup_result_card({**MADE, "fields": [{"label": "Region"}]}, 10)
    assert [s["label"] for s in both["stats"]] == ["Pipelines", "Stages", "Fields"]


def test_a_missing_end_date_leaves_no_note() -> None:
    assert _M._setup_result_card({"pipelines": []}, 0)["note"] == ""


async def test_the_result_card_is_drawn_as_a_report_card(monkeypatch: pytest.MonkeyPatch) -> None:
    drawn: list[dict] = []

    async def fake(spec: str) -> str:
        drawn.append(json.loads(spec))
        return "ok"

    monkeypatch.setattr(importlib.import_module("acb_skills.write_artifact"), "emit_generative_ui", fake)
    await _M._show_setup_result(MADE, 10)
    assert drawn[0]["props"]["name"] == "reportCard"
    assert drawn[0]["props"]["data"]["pills"][0] == "Undo this setup"


async def test_a_card_that_fails_to_draw_never_fails_the_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(spec: str) -> str:
        raise RuntimeError("no stream")

    monkeypatch.setattr(importlib.import_module("acb_skills.write_artifact"), "emit_generative_ui", boom)
    await _M._show_setup_result(MADE, 10)


def test_the_prompt_sends_mira_through_the_cards_and_never_writes_before_apply() -> None:
    text = (REPO / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8")
    for needle in ("crmSetupUnderstood", "crmSetupPath", "crm_apply_setup", "Never call it before Apply",
                   "I'll set it up myself",
                   "ONLY when `crm_apply_setup` is one of"):
        assert needle in text, needle


def test_the_setup_cites_a_file_and_offers_no_filing_it_cannot_do() -> None:
    """CRM-SET SET-3 part 1 (task 6266): a fact from an upload names its file
    and page. The CRM assistant holds no Knowledge write, so it offers none."""
    text = (REPO / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8")
    step = text.split("Show the card `crmSetupUnderstood`")[1].split("3. Propose")[0]
    flat = " ".join(step.split())
    assert "read it with `read_attachment` first" in flat
    assert '"<file name>, page N"' in flat
    assert "`[Page N]` head" in flat and "`## Slide N` head" in flat
    assert "You cannot file the upload in Knowledge. Do not offer it." in flat
    names = {getattr(fn, "__name__", "") for fn in _M._TOOLS}
    assert "propose_page" not in names, "then offer the save, and drop the line above"
