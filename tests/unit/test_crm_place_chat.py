"""CRX 11a-c (task 6306): the chat finds, counts and writes a place.

Spec: ``project-docs/specs/crm_complete.md`` §18.1 rule 4 ("how many in
Karnataka" gets the count of the list) and slice 11a. Tools: ``search_crm``
(place filters), ``create_lead`` (place) and ``crm_update_record`` (place).

* On the flag, the tool sends the place filters of the list, with the same
  names, so the count is the count of the screen.
* Off the flag (``GET /crm/mode`` has no ``places``), a place asked is one
  plain answer, and no search or write goes out.
* A place write shows one card with the before and after, sends only the
  changed parts, and a named empty part is a typed clear (null).

Hermetic: no gateway, no database, no model. The SQL of the filters is R8 in
``test_crm_places_r8.py``.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from tests.unit._crm_agent_fakes import (
    approve,
    fake_gateway,
    load_agent_module,
    writes,
)

_M = load_agent_module("crm_assistant_agent_place_chat")
_ID = str(uuid4())


def _gateway(monkeypatch, *, places: bool, stored: dict | None = None) -> list[dict]:
    def respond(call: dict) -> Any:
        method, path = call["method"], call["path"]
        if path == "/crm/mode":
            return {"mode": "native", **({"places": True} if places else {})}
        if method == "GET" and path.startswith("/crm/leads/"):
            return {"id": _ID, "lead_name": "Ravi", "place": stored}
        if method == "GET":
            return {"rows": [{"id": _ID, "lead_name": "Ravi", "status_name": "New"}], "total": 41}
        return {"id": _ID, "lead_name": "Ravi", "owner_email": "a@b.test"}
    return fake_gateway(_M, monkeypatch, respond, user="sales@fracktal.in")


async def test_a_place_search_sends_the_filters_of_the_list(monkeypatch) -> None:
    calls = _gateway(monkeypatch, places=True)
    out = await _M.search_crm(place_state="Karnataka", entity="leads")
    sent = next(c for c in calls if c["path"] == "/crm/leads")["params"]
    assert sent["place.state"] == "Karnataka" and "q" not in sent
    assert "(41" in out and "that place" in out


async def test_no_place_is_place_none(monkeypatch) -> None:
    calls = _gateway(monkeypatch, places=True)
    await _M.search_crm(no_place=True, entity="leads")
    assert next(c for c in calls if c["path"] == "/crm/leads")["params"]["place"] == "none"


async def test_off_the_flag_a_place_search_is_one_plain_answer(monkeypatch) -> None:
    calls = _gateway(monkeypatch, places=False)
    out = await _M.search_crm(place_city="Pune")
    assert "Places are not open" in out
    assert all(c["path"] == "/crm/mode" for c in calls)


async def test_a_text_search_off_the_flag_is_the_search_of_before(monkeypatch) -> None:
    calls = _gateway(monkeypatch, places=False)
    await _M.search_crm("Ravi", entity="leads")
    assert all(c["path"] != "/crm/mode" for c in calls)
    assert next(c for c in calls if c["path"] == "/crm/leads")["params"]["q"] == "Ravi"


async def test_an_empty_search_asks_for_words(monkeypatch) -> None:
    calls = _gateway(monkeypatch, places=True)
    assert "What should I search for" in await _M.search_crm("")
    assert calls == []


async def test_a_new_lead_takes_a_place(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, places=True)
    await _M.create_lead("Ravi", place={"city": "Pune", "state": "Maharashtra", "pin": "411001"})
    assert writes(calls)[0]["json"]["place"] == {
        "city": "Pune", "state_name": "Maharashtra", "pin": "411001"}


async def test_a_new_lead_off_the_flag_writes_nothing(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, places=False)
    out = await _M.create_lead("Ravi", place={"city": "Pune"})
    assert "Places are not open" in out and writes(calls) == []


async def test_a_bad_part_of_a_place_is_refused_before_the_card(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch, places=True)
    out = await _M.create_lead("Ravi", place={"street": "MG Road"})
    assert "not a part of a place" in out and asked == [] and writes(calls) == []


async def test_a_place_edit_shows_the_before_and_after_and_sends_the_change(monkeypatch) -> None:
    asked = approve(monkeypatch)
    stored = {"city": "Pune", "state_name": "Maharashtra", "country_code": "IN", "pin": None}
    calls = _gateway(monkeypatch, places=True, stored=stored)
    out = await _M.crm_update_record(
        "leads", _ID, {"place": {"city": "Mumbai", "state": "Maharashtra"}})
    assert len(asked) == 1
    assert "Pune, Maharashtra → Mumbai, Maharashtra" in asked[0]["context"]
    assert writes(calls)[0]["json"] == {"place": {"city": "Mumbai"}}
    assert "Changed" in out


async def test_an_empty_part_is_a_typed_clear(monkeypatch) -> None:
    approve(monkeypatch)
    stored = {"city": "Pune", "state_name": "Maharashtra", "country_code": "IN", "pin": "411001"}
    calls = _gateway(monkeypatch, places=True, stored=stored)
    await _M.crm_update_record("leads", _ID, {"place": {"pin": ""}})
    assert writes(calls)[0]["json"] == {"place": {"pin": None}}


async def test_the_same_place_changes_nothing(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch, places=True, stored={"city": "Pune"})
    out = await _M.crm_update_record("leads", _ID, {"place": {"city": "Pune"}})
    assert "nothing was changed" in out and asked == [] and writes(calls) == []


@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_a_place_edit_off_the_flag_writes_nothing(monkeypatch, slug: str) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch, places=False)
    out = await _M.crm_update_record(slug, _ID, {"place": {"city": "Pune"}})
    assert "Places are not open" in out and asked == [] and writes(calls) == []


async def test_a_deal_has_no_place_of_its_own(monkeypatch) -> None:
    asked = approve(monkeypatch)
    calls = _gateway(monkeypatch, places=True)
    out = await _M.crm_update_record("deals", _ID, {"place": {"city": "Pune"}})
    assert "place of its company" in out and asked == [] and writes(calls) == []


async def test_a_new_pin_sends_every_part_so_a_typed_city_wins(monkeypatch) -> None:
    asked = approve(monkeypatch)
    stored = {"city": "Pune", "state_name": "Maharashtra", "country_code": "IN", "pin": "411001"}
    calls = _gateway(monkeypatch, places=True, stored=stored)
    await _M.crm_update_record(
        "leads", _ID, {"place": {"city": "Pune", "state": "Maharashtra", "pin": "560066"}})
    assert writes(calls)[0]["json"] == {"place": {
        "city": "Pune", "state_name": "Maharashtra", "pin": "560066"}}
    assert "the PIN fills" in asked[0]["context"]


def test_the_words_of_a_place_match_the_screen() -> None:
    assert _M._place_words({"city": "Bengaluru", "state_name": "Karnataka",
                            "country_code": "IN", "pin": "560066"}) == "Bengaluru, Karnataka 560066"
    assert _M._place_words({"country_code": "IN"}) == "India"
    assert _M._place_words({"city": "Dubai", "country_code": "AE"}) == "Dubai, AE"


async def test_a_pin_only_edit_says_the_pin_fills_the_city(monkeypatch) -> None:
    asked = approve(monkeypatch)
    stored = {"city": "Pune", "state_name": "Maharashtra", "country_code": "IN", "pin": "411001"}
    _gateway(monkeypatch, places=True, stored=stored)
    await _M.crm_update_record("leads", _ID, {"place": {"pin": "560066"}})
    context = asked[0]["context"]
    assert "→ 560066 (the PIN fills the city and the state" in context
    assert "Pune, Maharashtra 560066" not in context


async def test_a_postal_code_abroad_fills_nothing_and_the_card_keeps_the_city(monkeypatch) -> None:
    asked = approve(monkeypatch)
    stored = {"city": "Dubai", "country_code": "AE", "pin": "12345", "state_name": None}
    _gateway(monkeypatch, places=True, stored=stored)
    await _M.crm_update_record("leads", _ID, {"place": {"pin": "54321"}})
    context = asked[0]["context"]
    assert "Dubai, AE 12345 → Dubai, AE 54321" in context
    assert "the PIN fills" not in context


async def test_a_lowercase_country_reads_as_the_gateway_reads_it(monkeypatch) -> None:
    asked = approve(monkeypatch)
    stored = {"city": "Dubai", "country_code": "AE", "pin": "12345", "state_name": None}
    calls = _gateway(monkeypatch, places=True, stored=stored)
    await _M.crm_update_record("leads", _ID, {"place": {"country": "in", "pin": "560066"}})
    assert "the PIN fills" in asked[0]["context"]
    assert writes(calls)[0]["json"]["place"]["country_code"] == "IN"
