"""The one-reader fence of the CRM kill switch (WS-53 CRM-0, item 10).

CIV-33f (task 3223). These tests walk the source tree, so a file that holds them
is a scanner file and runs on each Python change. They live apart from
``test_crm_kill_switch.py`` so that its slow behaviour tests stay out of that set.
The bodies are unchanged.
"""

from __future__ import annotations

import ast
from pathlib import Path

# ── 10. One reader (R7) ──────────────────────────────────────────────────────

_REPO = Path(__file__).resolve().parents[2]
_READER = _REPO / "apps/services/gateway/gateway/routes/crm/flags.py"


#: The CRM settings that only ``flags.py`` may read.
_SWITCHES = frozenset({
    "crm_enabled", "crm_orgs", "crm_mirror", "crm_mirror_orgs",
    # WS-53 CRM-C4a: the field studio list.
    "crm_field_studio_orgs",
    # WS-53 CRM-Q17a-1: the fill rank list.
    "crm_fill_rank_orgs",
    # WS-53 CRM-Z10b: the list of the switch to Native.
    "crm_cutover_orgs",
    # WS-OPS OPM-1b: the list of the catalog product.
    "crm_products_orgs",
    # CRX rung 6c: the list of the bulk edit.
    "crm_bulk_edit_orgs",
    # CRX rung 6a: the list of the import of a file.
    "crm_import_orgs",
    # CRX rung 6d: the list of the Recycle bin.
    "crm_recycle_bin_orgs",
    # CRX rung 9c: the list of the targets.
    "crm_targets_orgs",
    # CRX rung 6b: the list of the merge of two records.
    "crm_merge_orgs",
    # BRAIN-12a: the list of the merges that move the links of the Studio apps.
    "crm_merge_app_links_orgs",
    # CRX rung 10c: the list of the points of a lead.
    "crm_lead_points_orgs",
    # CRX rung 10f-1: the list of the prices of the products.
    "crm_prices_orgs",
    # CRX rung 10k-1: the list of the price lists.
    "crm_price_lists_orgs",
    # CRX rung 10g-1: the list of the quotes of a deal.
    "crm_quotes_orgs",
    # CRX rung 10g-6c: the list of the quotes that keep their tax.
    "crm_quote_tax_orgs",
    # CRX rung 10b: the list of the rules of a new lead's owner.
    "crm_lead_assign_orgs",
    # CRX rung 8a: the list of the links of a task to a record.
    "crm_task_links_orgs",
    # CRX rung 7a: the moves of a mirror, and the read of its old history.
    "crm_mirror_journey_orgs", "crm_mirror_history_orgs",
    # CRX-1a: the list of the modules that an org makes.
    "crm_modules_orgs",
    # CRX rung 4a: the list of the journey log.
    "crm_journey_log_orgs",
    # CRM-M3c: the list of the stage editor of each pipeline.
    "crm_stage_edit_orgs",
    # CRM-SET SET-1a: the list of the setup in a chat.
    "crm_setup_chat_orgs",
    # CRX rung 4c: the list of the funnel of drop-offs.
    "crm_funnel_orgs",
    # CRX rung 5c: the list of the flow charts.
    "crm_flow_orgs",
    # CRX rung 5d: the list of the leads by month and of the sources.
    "crm_cohorts_orgs",
    # MAP-3: the list of the Company map.
    "company_map_orgs",
    # CRX rung 9a: the list of the Explore screen.
    "crm_explore_orgs",
    # CRX rung 5a: the list of the journey strip.
    "crm_journey_strip_orgs",
    # CRX rung 8c: the list of the meetings on a timeline.
    "crm_meetings_orgs",
    # CRX rung 5b: the list of the time in a stage.
    "crm_stage_time_orgs",
    # CRX rung 9d: the list of the rules of a stage on the screen.
    "crm_stage_rules_orgs",
    # CRX rung 2b: the list of the value groups.
    "crm_value_groups_orgs",
    # CRM-Q34-8: the list of the rules that name a field.
    "crm_rule_fields_orgs",
    "crm_tags_orgs",
    # CRX rung 11a: the list of the places on the records.
    "crm_places_orgs",
    # CRX rung 11d: the list of the Map layout.
    "crm_map_orgs",
    # CRX rung 2a: the list of the touch.
    "crm_touch_orgs",
    # CRM-FORMS WF-3c: the list of the draft of a live form.
    "crm_form_draft_orgs",
    "crm_form_kit_orgs",
    # #1443 item 4: the list of the follow-up of the record owner.
    "crm_followup_owner_orgs",
})


def _setting_readers(roots: list[Path]) -> list[str]:
    """Each file that reads one of the CRM switches as an attribute."""
    hits: list[str] = []
    for root in roots:
        for path in root.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in _SWITCHES:
                    hits.append(path.resolve().as_posix())
                    break
    return hits


def test_flags_is_the_one_reader_of_the_switch() -> None:
    readers = _setting_readers([_REPO / "apps", _REPO / "packages"])
    assert readers == [_READER.as_posix()], (
        "Only routes/crm/flags.py may read settings.crm_enabled, "
        f"settings.crm_orgs, settings.crm_mirror or settings.crm_mirror_orgs. Readers found: {readers}"
    )


def test_the_one_reader_fence_sees_a_second_reader(tmp_path: Path) -> None:
    plant = tmp_path / "second.py"
    plant.write_text("def f(s):\n    return s.crm_orgs\n", encoding="utf-8")
    assert _setting_readers([tmp_path]) == [plant.resolve().as_posix()]
