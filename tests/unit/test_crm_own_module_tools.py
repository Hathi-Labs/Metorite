"""The chat makes a module of the company and adds a record to it (CRX-1b, task 2734).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "CRX-1b build notes".
The tools are ``crm_create_module`` and ``crm_add_module_record`` of
``apps/agents/agent-crm/agents.py``, and ``crm_list_modules`` of
``packages/acb_skills/acb_skills/crm_tools.py``. The routes are the ones of
``own_modules.py``. The two writes are in the dark pack ``crm-modules``
(``test_crm_modules_pack_dark.py``) and in the lists of ``test_held_card_writes.py``.

Mutations this file catches (R7):

* a card that does not name the stages, the fields or the sentence that stages
  and fields stay -> ``test_the_new_module_card_names_its_stages_fields_and_the_limit``;
* a write before a card, or after a decline -> ``test_a_decline_writes_nothing``;
* a card or a write in Mirror mode or off the flag ->
  ``test_a_mirror_crm_and_a_dark_org_get_words_and_no_card``;
* a record that goes to an imported module, or to a stage that the module does
  not have -> ``test_a_record_goes_only_to_a_module_of_the_company_at_one_of_its_stages``;
* ``crm_list_modules`` that says "Zoho" of a module of the company, or that
  changes the answer of a company with none -> ``test_the_list_names_own_modules_as_own``.

Hermetic: no gateway, no database, no network.
"""

from __future__ import annotations

from typing import Any

import acb_skills.crm_tools as _T
import pytest

from tests.unit._crm_agent_fakes import (
    FakeClient,
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    load_agent_module,
    writes,
)

_M = load_agent_module("crm_assistant_own_module_tools")
_USER = "admin@fracktal.in"
_CONTACT = "c1000000-0000-4000-8000-000000000003"
_MID = "m_event_sign_ups"

OWN = {"api_name": _MID, "label": "Event sign-ups", "singular_label": "Event sign-ups",
       "count": 2, "own": True}
ZOHO = {"api_name": "Products", "label": "Products", "singular_label": "Product", "count": 3}

DEFS = [
    {"key": "stage", "label": "Stage", "type": "select", "options": ["New", "In progress", "Done"]},
    {"key": "contact", "label": "Contact", "type": "lookup"},
    {"key": "answers", "label": "Answers", "type": "textarea"},
    {"key": "company_size", "label": "Company size", "type": "number"},
    {"key": "city", "label": "City", "type": "text"},
]


class _World:
    def __init__(self) -> None:
        self.mode: dict[str, Any] = {"mode": "native", "modules": True}
        self.modules: list[dict[str, Any]] = [ZOHO, OWN]


def _gateway(monkeypatch: pytest.MonkeyPatch, world: _World | None = None) -> list[dict]:
    world = world or _World()

    def responder(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == "/crm/mode":
            return world.mode
        if path == f"/crm/contacts/{_CONTACT}":
            return {"id": _CONTACT, "first_name": "Asha", "last_name": "Iyer"}
        if path == "/crm/modules" and method == "GET":
            return world.modules
        if path == f"/crm/modules/{_MID}/records" and method == "GET":
            return {"rows": [], "total": 0, "field_defs": DEFS}
        if path == "/crm/modules" and method == "POST":
            return {"api_name": _MID, "label": call["json"]["name"], "count": 0, "own": True,
                    "stages": call["json"].get("stages") or ["New", "In progress", "Done"]}
        if path == f"/crm/modules/{_MID}/records" and method == "POST":
            return {"record": {"id": "r1", "name": call["json"]["name"],
                               "fields": {"stage": call["json"]["fields"].get("stage")}}}
        raise AssertionError(f"a tool reached an unexpected route: {method} {path}")

    return fake_gateway(_M, monkeypatch, responder, user=_USER)


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


# ── 5. The chat makes a module ──────────────────────────────────────────────


async def test_the_new_module_card_names_its_stages_fields_and_the_limit(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_create_module(
        "Event sign-ups",
        fields=[{"label": "Company size", "type": "number"}, {"label": "City", "type": "text"}],
    )
    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert cards[0]["title"] == "Make the module «Event sign-ups»?"
    assert "field Module: «Event sign-ups»" in context
    # No stage was named, so the card says the three that the module gets.
    assert "stage 1: «New»" in context and "stage 3: «Done»" in context
    assert "field Company size: Number" in context and "field City: Text" in context
    assert _M.MODULE_NO_TAKING_AWAY in context
    assert "Zoho" not in context  # a card of the company's own list says nothing of Zoho
    [sent] = writes(calls)
    assert (sent["method"], sent["path"]) == ("POST", "/crm/modules")
    assert sent["json"] == {"name": "Event sign-ups", "fields": [
        {"label": "Company size", "type": "number"}, {"label": "City", "type": "text"}]}
    assert _M.MODULE_NO_TAKING_AWAY in out and "More modules" in out


async def test_a_module_with_named_stages_shows_each_on_the_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_create_module("Leads of June", stages=["Hot", "Cold"])
    assert "stage 1: «Hot»" in cards[0]["context"] and "stage 2: «Cold»" in cards[0]["context"]
    assert writes(calls)[0]["json"]["stages"] == ["Hot", "Cold"]


async def test_a_decline_writes_nothing(monkeypatch) -> None:
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_create_module("Event sign-ups")
    assert len(cards) == 1 and writes(calls) == []
    assert "was not made" in out
    out = await _M.crm_add_module_record("Event sign-ups", "Asha")
    assert len(cards) == 2 and writes(calls) == [] and "was not added" in out


async def test_a_mirror_crm_and_a_dark_org_get_words_and_no_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    world = _World()
    calls = _gateway(monkeypatch, world)
    world.mode = {"mode": "native"}  # the route leaves `modules` out of a dark org
    for call in (lambda: _M.crm_create_module("X"), lambda: _M.crm_add_module_record("Event sign-ups", "A")):
        out = await call()
        assert out.startswith("Modules of your own are not on") and out.endswith("Nothing was changed.")
    world.mode = {"mode": "mirror", "modules": True}
    for call in (lambda: _M.crm_create_module("X"), lambda: _M.crm_add_module_record("Event sign-ups", "A")):
        assert "shows a copy of Zoho" in await call()
    assert cards == [] and writes(calls) == []


async def test_a_refusal_of_the_route_is_said_in_words(monkeypatch) -> None:
    approve(monkeypatch)

    class _Refuses(FakeClient):
        async def request(self, method: str, url: str, **kwargs: Any):
            if method == "POST" and url.endswith("/crm/modules"):
                self._calls.append({"method": method, "url": url})
                return FakeResponse({"detail": {"code": "module_name_taken",
                                                "message": "Your CRM has a list with this name."}}, 409)
            return await super().request(method, url, **kwargs)

    fake_gateway(_M, monkeypatch, lambda c: {"mode": "native", "modules": True}, user=_USER,
                 client_class=_Refuses)
    out = await _M.crm_create_module("Deals")
    assert out.startswith("Nothing was changed. The CRM refused it (409).")


# ── 5. The chat adds a record ───────────────────────────────────────────────


async def test_a_record_goes_only_to_a_module_of_the_company_at_one_of_its_stages(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_add_module_record(
        "event sign-ups", "Asha", stage="in progress",
        fields={"Company size": 40, "city": "Pune"}, owner_email="vj@fracktal.in", contact_id=_CONTACT)
    context = cards[0]["context"]
    assert cards[0]["title"] == "Add «Asha» to «Event sign-ups»?"
    assert "field Stage: «In progress»" in context and "field Company size: «40»" in context
    assert "owner_email: «vj@fracktal.in»" in context
    assert "contact: «Asha Iyer»" in context and _CONTACT not in context  # the name, not the id
    assert "Zoho" not in context and "Zoho" not in out
    [sent] = writes(calls)
    assert (sent["method"], sent["path"]) == ("POST", f"/crm/modules/{_MID}/records")
    assert sent["json"] == {
        "name": "Asha", "owner_email": "vj@fracktal.in",
        "fields": {"stage": "In progress", "company_size": 40, "city": "Pune",
                   "contact": {"id": _CONTACT}}}
    assert out.startswith("Added «Asha» to «Event sign-ups», at the stage «In progress»")

    cards.clear()
    bad = await _M.crm_add_module_record("Event sign-ups", "Asha", stage="Won")
    assert "has no stage «Won»" in bad and "«Done»" in bad
    imported = await _M.crm_add_module_record("Products", "Pump")
    assert "comes from Zoho" in imported
    missing = await _M.crm_add_module_record("Nothing here", "Pump")
    assert "Its own modules: «Event sign-ups»" in missing
    unknown = await _M.crm_add_module_record("Event sign-ups", "Asha", fields={"Colour": "Red"})
    assert "has no field «Colour»" in unknown
    assert cards == [] and len(writes(calls)) == 1


# ── The list names own modules as own ───────────────────────────────────────


class _CatalogueOff(FakeClient):
    async def request(self, method: str, url: str, **kwargs: Any):
        if url.endswith("/crm/catalogue"):
            self._calls.append({"method": method, "url": url})
            return FakeResponse({"detail": {"code": "catalogue_off"}}, 404)
        return await super().request(method, url, **kwargs)


@pytest.fixture
def _flag_on(monkeypatch) -> None:
    """The org is on CRM_MODULES_ORGS. Off the flag the catalogue path reads nothing more."""
    from acb_skills import tool_packs

    monkeypatch.setattr(tool_packs, "modules_flag_on", lambda _org: True)


async def test_the_list_names_own_modules_as_own(monkeypatch, _flag_on) -> None:
    # With the catalogue off, the list of main names a module of the company as made by it.
    fake_gateway(_T, monkeypatch, lambda c: [ZOHO, OWN], client_class=_CatalogueOff)
    out = await _T.crm_list_modules()
    assert "- Products (api_name Products): 3 records" in out
    assert f"api_name {_MID}, made by the company): 2 records" in out
    assert "«Event sign-ups»" in out  # a name that an admin typed is data
    # With the catalogue on, the company's own modules follow it, and the hint names the pack.
    def responder(call: dict) -> Any:
        if call["path"] == "/crm/catalogue":
            return {"entries": [{"kind": "module", "name": "Products", "label": "Products",
                                 "records": 3}]}
        return [ZOHO, OWN]

    fake_gateway(_T, monkeypatch, responder)
    on = await _T.crm_list_modules()
    own = on.split(_T.OWN_MODULES_HEAD)[1]
    assert "crm-modules" in own and "crm-forms" not in own and "crm_add_module_record" in own


async def test_the_list_of_a_company_with_no_module_of_its_own_is_the_old_answer(monkeypatch) -> None:
    fake_gateway(_T, monkeypatch, lambda c: [ZOHO], client_class=_CatalogueOff)
    out = await _T.crm_list_modules()
    assert out.startswith("Modules:\n- Products (api_name Products): 3 records")
    assert "made by the company" not in out and _T.OWN_MODULES_HEAD not in out
    fake_gateway(_T, monkeypatch, lambda c: [], client_class=_CatalogueOff)
    assert await _T.crm_list_modules() == "This CRM mirrors no other module."


async def test_the_catalogue_answer_is_followed_by_the_own_modules(monkeypatch, _flag_on) -> None:
    def responder(call: dict) -> Any:
        if call["path"] == "/crm/catalogue":
            return {"entries": [{"kind": "module", "name": "Products", "label": "Products",
                                 "records": 3}]}
        return [ZOHO, OWN]

    fake_gateway(_T, monkeypatch, responder)
    out = await _T.crm_list_modules()
    assert _T.OWN_MODULES_HEAD in out and _MID in out


async def test_a_type_that_the_screen_cannot_edit_is_refused_before_a_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_create_module("Deals of May", fields=[{"label": "Price", "type": "money"}])
    assert "has the type «money»" in out and "Nothing was changed." in out
    assert cards == [] and writes(calls) == []


async def test_a_failed_read_of_the_modules_keeps_the_catalogue_answer(monkeypatch) -> None:
    class _Fails(FakeClient):
        async def request(self, method: str, url: str, **kwargs: Any):
            if url.endswith("/crm/modules"):
                self._calls.append({"method": method, "url": url})
                return FakeResponse({"detail": "boom"}, 500)
            return await super().request(method, url, **kwargs)

    def responder(call: dict) -> Any:
        return {"entries": [{"kind": "module", "name": "Products", "label": "Products", "records": 3}]}

    fake_gateway(_T, monkeypatch, responder, client_class=_Fails)
    out = await _T.crm_list_modules()
    assert "CRM catalogue" in out and _T.OWN_MODULES_HEAD not in out
