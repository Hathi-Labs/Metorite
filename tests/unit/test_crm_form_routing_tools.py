"""CRM-FORMS WF-2a and WF-2b (tasks 5894 and 5895): the chat says where the
answers of a form go.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2a and WF-2b
build notes". Code: ``apps/agents/agent-crm/agents.py``.

* ``crm_create_form`` and ``crm_update_form`` take ``routing``, and the card
  says the rules in words with the names of the pipelines.
* The card of a change of the place of a form in use says "New answers go to
  X. The N answers you have stay where they are.", as the form editor does.
* Each code of ``form_routing.py`` has words, and ``crm_test_form`` says where
  the answer would land.

Hermetic: no gateway, no database, no network.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.unit._crm_agent_fakes import approve, deny, writes
from tests.unit.test_crm_form_write_tools import (  # noqa: F401 — a fixture
    _FIELDS,
    _M,
    FORM_ID,
    FORMS_PY,
    _card_text,
    _form,
    _gateway,
    _internal_token_env,
    _route,
)

NEED = {"key": "need", "label": "What do you need?", "type": "select", "required": True,
        "placeholder": None, "options": ["Printer", "Parts"], "maps_to": None}
RULES = [{"choice": "Printer", "pipeline_id": "pl-print", "stage_id": "st-new", "owner_rule": None},
         {"choice": "Parts", "pipeline_id": "pl-spare", "stage_id": "st-order",
          "owner_rule": {"kind": "member", "email": "tara@shop.test"}}]
ROUTING = {"field_key": "need", "rules": RULES}
DEAL = {"target": "deal", "deal_pipeline_id": "pl-print", "deal_stage_id": "st-new",
        "fields": [*_form()["fields"], NEED]}
WORDS = ("the answer to «What do you need?» picks the place: «Printer» goes to «Printers», at "
         "«New enquiry»; «Parts» goes to «Spares», at «New order», owned by the member "
         "«tara@shop.test»; anything else goes to the place of the form")
NOW = "New answers go to «Spares», at «New order»."
MOVE = {"deal_pipeline_id": "pl-spare", "deal_stage_id": "st-order"}


def _world(monkeypatch: Any, *, pipelines: int = 200, **over: Any) -> list[dict]:
    """The gateway with a deal form and the pipelines of the org."""
    inner = _route()

    def answer(call: dict) -> tuple[int, Any]:
        if call["path"] == "/crm/pipelines":
            if pipelines != 200:
                return pipelines, {"detail": "no"}
            if call["params"].get("kind") == "lead":
                return 200, [{"id": "lp-web", "name": "Web leads", "stages": []}]
            return 200, [
                {"id": "pl-print", "name": "Printers", "stages": [{"id": "st-new", "name": "New enquiry"}]},
                {"id": "pl-spare", "name": "Spares", "stages": [{"id": "st-order", "name": "New order"}]}]
        if call["method"] == "GET" and call["path"] == f"/crm/forms/{FORM_ID}":
            return 200, _form(**{**DEAL, **over})
        return inner(call)

    return _gateway(monkeypatch, answer)


# ── The rules on a card ─────────────────────────────────────────────────────


async def test_the_create_card_says_the_rules_in_words(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _world(monkeypatch)
    await _M.crm_create_form("Sign-up", [*_FIELDS, NEED], target="deal", routing=ROUTING)
    assert WORDS in _card_text(cards[0])
    assert writes(calls)[0]["json"]["routing"] == ROUTING
    for empty in (None, {}):
        calls.clear(), cards.clear()
        await _M.crm_create_form("Sign-up", _FIELDS, routing=empty)
        assert "routing" not in writes(calls)[0]["json"]
        assert not any(c["path"] == "/crm/pipelines" for c in calls), "no read for nothing"


async def test_the_update_card_says_the_rules_before_and_after(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _world(monkeypatch)
    await _M.crm_update_form(FORM_ID, {"routing": ROUTING})
    shown = _card_text(cards[0])
    assert f"no, one place → {WORDS}" in shown
    assert "New answers go to the places above. The 7 answers you have stay where they are." in shown
    assert writes(calls)[0]["json"] == {"routing": ROUTING, "version": 3}


async def test_a_null_takes_the_rules_away(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _world(monkeypatch, routing=ROUTING)
    await _M.crm_update_form(FORM_ID, {"routing": None})
    shown = _card_text(cards[0])
    assert f"{WORDS} → no, one place" in shown
    assert "New answers go to «Printers», at «New enquiry». The 7 answers" in shown
    assert writes(calls)[0]["json"] == {"routing": None, "version": 3}
    calls.clear(), cards.clear()
    out = await _M.crm_update_form(FORM_ID, {"routing": ROUTING})
    assert "has those values already" in out and cards == [] and writes(calls) == []


@pytest.mark.parametrize("bad", [
    {"field_key": "need", "rules": "all"}, {"field_key": "need", "rules": [7]}, "deals",
    {"field_key": "need", "rules": []}, {**ROUTING, "else": "x"},
    {"field_key": "need", "rules": [{**RULES[0], "secret": "x"}]},
])
async def test_a_value_of_another_shape_shows_whole(bad: Any, monkeypatch) -> None:
    """The route refuses it. The card hides nothing."""
    cards = approve(monkeypatch)
    _world(monkeypatch)
    await _M.crm_update_form(FORM_ID, {"routing": bad})
    assert _M._form_value(bad) in _card_text(cards[0])


async def test_a_pipeline_that_the_chat_cannot_read_shows_its_id(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _world(monkeypatch, pipelines=403)
    await _M.crm_update_form(FORM_ID, MOVE)
    assert "New answers go to «pl-spare», at «st-order»." in _card_text(cards[0])


# ── The move of a form that is in use ───────────────────────────────────────


@pytest.mark.parametrize(("over", "stay"), [
    ({}, "The 7 answers you have stay where they are."),
    ({"status": "paused", "submissions_total": 1}, "The 1 answer you have stays where it is."),
    ({"status": "live", "submissions_total": 0}, "This form has no answers yet."),
    ({"status": "draft", "submissions_total": 2}, "The 2 answers you have stay where they are."),
])
async def test_the_card_says_where_new_answers_go(over: dict, stay: str, monkeypatch) -> None:
    """Mutation: leave the sentence out -> red."""
    cards = approve(monkeypatch)
    _world(monkeypatch, **over)
    await _M.crm_update_form(FORM_ID, MOVE)
    assert f"{NOW} {stay}" in _card_text(cards[0])


async def test_a_lead_form_and_a_form_with_rules(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _world(monkeypatch, target="lead", lead_pipeline_id=None)
    await _M.crm_update_form(FORM_ID, {"lead_pipeline_id": "lp-web"})
    assert "New answers go to «Web leads». The 7" in _card_text(cards[-1])
    _world(monkeypatch, target="lead", lead_pipeline_id="lp-web")
    await _M.crm_update_form(FORM_ID, {"lead_pipeline_id": None})
    assert "New answers go to the leads, with no pipeline. The 7" in _card_text(cards[-1])
    _world(monkeypatch, routing=ROUTING)
    await _M.crm_update_form(FORM_ID, MOVE)
    assert "New answers go to «Spares», at «New order» for anything else. The 7" in _card_text(cards[-1])


@pytest.mark.parametrize(("over", "changes"), [
    ({}, {"name": "Other"}), ({"status": "draft", "submissions_total": 0}, MOVE),
    ({"status": "closed"}, MOVE),
])
async def test_no_sentence_for_a_change_that_moves_nothing(over, changes, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _world(monkeypatch, **over)
    await _M.crm_update_form(FORM_ID, changes)
    assert "New answers go to" not in _card_text(cards[0])
    assert "Only the values above." in _card_text(cards[0])
    if "name" in changes:
        assert not any(c["path"] == "/crm/pipelines" for c in calls)


async def test_a_decline_moves_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _world(monkeypatch)
    await _M.crm_update_form(FORM_ID, MOVE)
    assert writes(calls) == []


# ── The words ───────────────────────────────────────────────────────────────


def test_each_code_of_the_rules_has_words() -> None:
    source = (FORMS_PY.parent / "form_routing.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'_refused\(\s*"([a-z_]+)"', source))
    assert {"routing_question", "routing_choice", "pipeline_not_found"} <= codes, "non-vacuity"
    assert codes - set(_M._FORM_CODE_WORDS) == set()


def test_the_keys_of_a_place_are_the_keys_of_the_route() -> None:
    from gateway.routes.crm import form_routing, forms

    assert _M._FORM_PLACE_KEYS == forms.TARGET_KEYS
    doc = _M.crm_create_form.__doc__
    for key in (*form_routing.Routing.model_fields, *form_routing.Rule.model_fields):
        assert f'"{key}"' in doc, key


async def test_a_read_says_the_rules(monkeypatch) -> None:
    _world(monkeypatch, routing=ROUTING)
    out = await _M.crm_get_form(FORM_ID)
    assert "Depends on an answer: the answer to «What do you need?»" in out and "«pl-spare»" in out
    _world(monkeypatch)
    assert "Depends on an answer" not in await _M.crm_get_form(FORM_ID)


@pytest.mark.parametrize(("place", "want"), [
    ({"pipeline": "Spares", "stage": "New order", "choice": "Parts", "other": False, "gone": False},
     "The deal would land in the pipeline «Spares», at «New order». The answer «Parts» picks this place."),
    ({"pipeline": "Sales", "stage": "New", "choice": None, "other": True, "gone": False},
     "The deal would land in the pipeline «Sales», at «New». No rule of the form fits the answer"),
    ({"pipeline": "Sales", "stage": "New", "choice": None, "other": True, "gone": True},
     "The place that the form names for this answer is gone."),
    ({"pipeline": None, "stage": "New", "choice": None, "other": False, "gone": False},
     "The deal would land in no pipeline, at «New»."),
])
def test_a_test_says_where_the_answer_lands(place: dict, want: str) -> None:
    got = {"outcome": "created", "record_kind": "deal", "place": place, "door": "open"}
    assert want in "\n".join(_M._form_test_lines(got, FORM_ID))
    assert "would land" not in "\n".join(_M._form_test_lines({**got, "place": None}, FORM_ID))
