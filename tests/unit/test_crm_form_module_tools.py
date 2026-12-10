"""The chat and a module as the place of a form's answers (WF-2c, task 5896).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2c build
notes". Code: ``apps/agents/agent-crm/agents.py`` and
``packages/acb_skills/acb_skills/crm_tools.py``.

* A member says "send the answers to my Event sign-up module". The chat reads the
  id in ``crm_form_targets``, and each card and each answer names the module.
* A form with no module costs no read more than before.
* A module that the company made is no Zoho module: no tool offers a total of
  it, because the total route answers 404.

Hermetic: no gateway, no database, no network.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.unit._crm_agent_fakes import approve, writes
from tests.unit.test_crm_form_write_tools import (  # noqa: F401 — a fixture
    _FIELDS,
    _M,
    FORM_ID,
    _card_text,
    _form,
    _gateway,
    _internal_token_env,
    _route,
)

ID = "m_0123456789ab"
TARGETS = {"items": [
    {"target_id": "lead", "label": "Lead", "fields": []},
    {"target_id": ID, "label": "Event sign-up", "fields": [
        {"field_key": "contact.email", "label": "Email", "types": ["email"], "required": False}]}]}
FIELDS = [{**_FIELDS[0], "maps_to": {"target_id": ID, "field_key": "contact.email"}}]


def _world(monkeypatch: Any, *, targets: Any = TARGETS, **over: Any) -> list[dict]:
    inner = _route()

    def answer(call: dict) -> tuple[int, Any]:
        if call["path"] == "/crm/forms/targets":
            return 200, targets
        if call["method"] == "GET" and call["path"] == "/crm/forms":
            return 200, {"items": [{"id": FORM_ID, "name": "Demo", "status": "live",
                                    **{k: v for k, v in over.items() if k == "target"}}]}
        if call["method"] == "GET" and call["path"] == f"/crm/forms/{FORM_ID}":
            return 200, _form(**over)
        if call["path"] == "/crm/pipelines":
            return 200, []
        return inner(call)

    return _gateway(monkeypatch, answer)


def _reads(calls: list[dict]) -> int:
    return sum(1 for c in calls if c["path"] == "/crm/forms/targets")


async def test_the_targets_name_the_module_and_its_id(monkeypatch) -> None:
    _world(monkeypatch)
    out = await _M.crm_form_targets()
    assert f"Target «Event sign-up» (id «{ID}»):" in out
    assert "(key «contact.email», takes «email»)" in out


async def test_a_move_to_the_module_names_it_on_the_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _world(monkeypatch)
    await _M.crm_update_form(FORM_ID, {"target": ID, "fields": FIELDS, "version": 3})
    shown = _card_text(cards[0])
    assert "lead» → the module «Event sign-up»" in shown
    assert ("New answers go to the module «Event sign-up». The 7 answers you have stay where "
            "they are.") in shown
    assert writes(calls)[0]["json"] == {"target": ID, "fields": FIELDS, "version": 3}


async def test_a_new_form_for_the_module_names_it_on_the_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _world(monkeypatch)
    await _M.crm_create_form("Sign-up", FIELDS, target=ID)
    assert "the module «Event sign-up»" in _card_text(cards[0])
    assert writes(calls)[0]["json"]["target"] == ID


async def test_the_publish_card_says_what_each_answer_becomes(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _world(monkeypatch, target=ID, status="draft", token=None)
    await _M.crm_publish_form(FORM_ID)
    assert "a new record in the module «Event sign-up»" in _card_text(cards[0])


async def test_the_reads_of_a_form_name_the_module(monkeypatch) -> None:
    _world(monkeypatch, target=ID)
    assert f"Target: «{ID}», the module «Event sign-up»." in await _M.crm_get_form(FORM_ID)
    assert "target the module «Event sign-up»" in await _M.crm_list_forms()
    _world(monkeypatch, target=ID, targets={"items": []})
    assert f"a module that is gone, id «{ID}»" in await _M.crm_get_form(FORM_ID)


async def test_a_form_of_a_lead_reads_no_target_list(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _world(monkeypatch)
    await _M.crm_list_forms()
    out = await _M.crm_get_form(FORM_ID)
    await _M.crm_update_form(FORM_ID, {"name": "Other"})
    await _M.crm_publish_form(FORM_ID)
    assert "Target: «lead»." in out and _reads(calls) == 0


# ── The modules are no Zoho modules (review of CRX-1a, P3) ──────────────────


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Any:
    from acb_skills import crm_tools

    async def none(*_a: Any) -> Any:
        return None

    async def empty(*_a: Any) -> str:
        return ""

    monkeypatch.setattr(crm_tools, "_catalogue_body", none)
    monkeypatch.setattr(crm_tools, "_short_note", empty)

    def serve(body: Any) -> None:
        async def get(*_a: Any, **_k: Any) -> Any:
            return body

        monkeypatch.setattr(crm_tools, "_get", get)

    crm_tools_serve = serve
    crm_tools.serve_for_test = crm_tools_serve
    yield crm_tools
    del crm_tools.serve_for_test


MADE = {"api_name": ID, "label": "Event sign-up", "count": 2, "own": True}
ZOHO = {"api_name": "Quotes", "label": "Quotes", "count": 9}


@pytest.mark.parametrize(("modules", "hint"), [
    ([MADE], ""), ([ZOHO, MADE], "To total a Zoho module"), ([ZOHO], "To total a module"),
])
async def test_the_list_marks_a_module_of_the_company_and_offers_no_total_of_it(
        tools, modules: list[dict], hint: str) -> None:
    tools.serve_for_test(modules)
    out = await tools._modules_answer(1)
    assert ("made by the company" in out) is (MADE in modules)
    assert (hint in out) if hint else ("crm_aggregate" not in out)


async def test_the_records_of_a_module_of_the_company_offer_no_total(tools) -> None:
    row = {"id": "r1", "name": "Asha"}
    defs = [{"key": "Stage", "type": "select"}]
    body = {"rows": [row], "total": 1, "module": ID, "field_defs": defs, "own": True,
            "label": "Event sign-up"}
    out = await tools._module_records_body(ID, body, 1, 25)
    assert out.startswith(f"Event sign-up (module {ID}): 1 records, page 1.")
    assert "crm_aggregate" not in out
    zoho = await tools._module_records_body("Quotes", {
        "rows": [row], "total": 1, "module": "Quotes", "field_defs": defs}, 1, 25)
    assert "crm_aggregate" in zoho


async def test_a_count_that_the_store_stopped_reads_as_at_least(tools) -> None:
    rows = [{"id": str(i), "name": "x"} for i in range(25)]
    out = await tools._module_records_body(ID, {
        "rows": rows, "total": 10_001, "module": ID, "own": True, "label": "Event sign-up",
        "total_at_least": True, "field_defs": []}, 1, 25)
    assert "at least 10001 records" in out and "of 10001" not in out
    assert "More records exist" in out
