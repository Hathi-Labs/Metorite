"""R8 (task 3952): the card of each studio write names the row that the route
writes, on the real ``/crm`` router and a real database.

A P0 of an earlier slice: a card named one row and the route wrote another.
Here each tool of the Field studio and the lead conversion map runs through
the real router, as an admin of a Native org on ``CRM_FIELD_STUDIO_ORGS``,
and each test compares the card with the row that the database holds after
the click. Two shapes of a decoy make a wrong pick visible: a retired field
with the same name as a live one, and a second section.

Mutations this file catches (R7):

* pick the first field of a name, not the live one -> the retired field
  changes and the card names it -> ``test_a_field_change_writes_the_live_field_of_the_card``;
* send a key that the model gave -> the wrong row -> the same test;
* a section delete that names another section -> ``test_a_section_delete_moves_the_fields_of_the_card``;
* a PUT of the map that drops a cell -> ``test_a_map_change_writes_the_cell_of_the_card_and_keeps_the_rest``.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from tests.unit._crm_agent_fakes import approve, load_agent_module
from tests.unit.test_crm_field_studio_r8 import (  # noqa: F401
    _as_admin,
    _def,
    _field,
    _layout,
    studio,
)
from tests.unit.test_crm_pipelines_r8 import _admin as _admin_of
from tests.unit.test_crm_sync_engine_r8 import _q, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_M = load_agent_module("crm_assistant_studio_tools_r8")


async def _through(org: str, monkeypatch: pytest.MonkeyPatch, fn: Any) -> Any:
    """Run *fn* with the agent's one transport pointed at the real ``/crm``
    router, as the admin of *org*. ``_request`` and its guard run as they are."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    user = _admin_of(org)

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    real = httpx.AsyncClient

    def client(**kwargs: Any) -> Any:
        return real(transport=httpx.ASGITransport(app=app), base_url="http://gw.test",
                    timeout=kwargs.get("timeout"))

    monkeypatch.setattr(_M, "httpx", SimpleNamespace(AsyncClient=client,
                                                     HTTPError=httpx.HTTPError))
    monkeypatch.setattr(_M, "_current_user_email", lambda: user.email)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "r8-internal-token")
    scope = clear_tenant()
    try:
        return await fn()
    finally:
        release_tenant(scope)


async def _twin_regions(org: str) -> tuple[str, str]:
    """A retired field "Region" and a live field "Region", in that order."""
    old = await _field(org, "deals", {"label": "Region", "type": "text"})
    gone = await _as_admin(org, "DELETE", f"/crm/fields/deals/{old['key']}")
    assert gone.status_code == 200, gone.text
    live = await _field(org, "deals", {"label": "Region", "type": "text"})
    assert old["key"] != live["key"]
    return old["key"], live["key"]


async def test_a_field_add_writes_the_row_of_the_card(studio, monkeypatch) -> None:
    p = studio
    cards = approve(monkeypatch)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_edit_field(
        "deals", "add", "Tier", field_type="select", options=["Gold", "Silver"],
        required=True))
    assert out.startswith("Added the deal field «Tier»."), out
    row = next(f for f in (await _layout(p.org_a))["fields"] if f["label"] == "Tier")
    context = cards[0]["context"]
    assert "name: «Tier»" in context and "type: select" in context
    assert "options: «Gold», «Silver»" in context and "Required: yes" in context
    assert row["type"] == "select" and row["required"] is True
    assert [o["label"] for o in row["options"]] == ["Gold", "Silver"]
    assert _def(p, p.org_b, row["key"]) is None


async def test_a_field_change_writes_the_live_field_of_the_card(studio, monkeypatch) -> None:
    p = studio
    old, live = await _twin_regions(p.org_a)
    cards = approve(monkeypatch)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_edit_field(
        "deals", "change", "region", new_label="Sales region", required=True))
    assert out.startswith("Changed the deal field «Region»"), out
    assert cards[0]["title"] == "Change the deal field «Region»?"
    assert "Name: «Region» → «Sales region»" in cards[0]["context"]
    written, kept = _def(p, p.org_a, live), _def(p, p.org_a, old)
    assert (written.label, written.required, written.retired_at) == ("Sales region", True, None)
    assert (kept.label, kept.required) == ("Region", False) and kept.retired_at is not None


async def test_a_retire_retires_the_live_field_of_the_card(studio, monkeypatch) -> None:
    p = studio
    old, live = await _twin_regions(p.org_a)
    record = await _as_admin(p.org_a, "POST", "/crm/deals",
                             {"name": "Pump AMC", "custom": {live: "North"}})
    assert record.status_code == 201, record.text
    cards = approve(monkeypatch)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_retire_field("deals", "Region"))
    assert out.startswith("Retired the deal field «Region»."), out
    assert cards[0]["title"] == "Retire the deal field «Region»?"
    assert "each record keeps its value of it" in cards[0]["context"]
    assert _def(p, p.org_a, live).retired_at is not None
    assert _def(p, p.org_a, old).label == "Region"
    # The card says that each record keeps its value. The database agrees.
    held = _q(p, "SELECT custom FROM crm_deals WHERE id = CAST(:i AS uuid)",
              i=record.json()["id"])[0][0]
    assert held[live] == "North"


async def test_a_section_delete_moves_the_fields_of_the_card(studio, monkeypatch) -> None:
    p = studio
    keep = (await _as_admin(p.org_a, "POST", "/crm/field-sections/deals", {"label": "Main"})).json()
    gone = (await _as_admin(p.org_a, "POST", "/crm/field-sections/deals", {"label": "More"})).json()
    inside = await _field(p.org_a, "deals", {"label": "Tier", "type": "text",
                                             "section_id": gone["id"]})
    stays = await _field(p.org_a, "deals", {"label": "Zone", "type": "text",
                                            "section_id": keep["id"]})
    cards = approve(monkeypatch)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_delete_field_section("deals", "More"))
    assert "Fields: 1 move to no section, and keep their values: «Tier»" in cards[0]["context"]
    assert out.startswith("Deleted the section «More» of the deal form. 1 fields"), out
    sections = [s["label"] for s in (await _layout(p.org_a))["sections"]]
    assert sections == ["Main"]
    assert _def(p, p.org_a, inside["key"]).section_id is None
    assert str(_def(p, p.org_a, stays["key"]).section_id) == keep["id"]


async def test_a_section_rename_renames_the_section_of_the_card(studio, monkeypatch) -> None:
    p = studio
    for label in ("Main", "More"):
        made = await _as_admin(p.org_a, "POST", "/crm/field-sections/deals", {"label": label})
        assert made.status_code == 201, made.text
    cards = approve(monkeypatch)
    await _through(p.org_a, monkeypatch, lambda: _M.crm_edit_field_section(
        "deals", "rename", "more", new_label="Extra"))
    assert "Name: «More» → «Extra»" in cards[0]["context"]
    assert [s["label"] for s in (await _layout(p.org_a))["sections"]] == ["Main", "Extra"]


async def test_an_order_writes_the_form_of_the_card(studio, monkeypatch) -> None:
    p = studio
    main = (await _as_admin(p.org_a, "POST", "/crm/field-sections/deals", {"label": "Main"})).json()
    await _as_admin(p.org_a, "POST", "/crm/field-sections/deals", {"label": "More"})
    await _field(p.org_a, "deals", {"label": "Tier", "type": "text", "section_id": main["id"]})
    await _field(p.org_a, "deals", {"label": "Zone", "type": "text"})
    before = await _layout(p.org_a)
    names = [f["label"] for f in before["fields"] if not f["retired"]]
    groups = [
        {"section": "More", "fields": ["Zone"]},
        {"section": "Main", "fields": ["Tier"]},
        {"section": "none", "fields": [n for n in names if n not in ("Zone", "Tier")]},
    ]
    cards = approve(monkeypatch)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_order_fields("deals", groups))
    assert out.startswith("The deal form is in the new order."), out
    after = await _layout(p.org_a)
    # The card lines, drawn again from the form that the database holds now.
    drawn = [
        f"Section {i}: {_M._group_line(place, [f for f in fs if not f.get('retired')])}"
        for i, (place, fs) in enumerate(
            _M._layout_groups(after["sections"], after["fields"]), start=1)
    ]
    context = cards[0]["context"]
    assert [s["label"] for s in after["sections"]] == ["More", "Main"]
    for line in drawn:
        assert line in context, (line, context)


async def test_a_map_change_writes_the_cell_of_the_card_and_keeps_the_rest(
    studio, monkeypatch,
) -> None:
    p = studio
    for entity, label in (("leads", "Region"), ("leads", "Score"), ("contacts", "Region"),
                          ("deals", "Zone"), ("deals", "Area")):
        await _field(p.org_a, entity, {"label": label, "type": "text"})
    seeded = await _as_admin(p.org_a, "PUT", "/crm/conversion-mapping", {"rows": [
        {"source_key": "region", "target_entity": "deal", "target_key": "zone"},
        {"source_key": "score", "target_entity": "contact", "skip": True}]})
    assert seeded.status_code == 200, seeded.text
    cards = approve(monkeypatch)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_map_conversion_field(
        "Region", "deal", "Area"))
    assert "Now: «Zone»" in cards[0]["context"] and "New: «Area»" in cards[0]["context"]
    assert out.startswith("«Region» now fills, in a Deal: «Area»."), out
    got = (await _as_admin(p.org_a, "GET", "/crm/conversion-mapping")).json()
    cells = {f["key"]: f["mapping"] for f in got["fields"]}
    assert (cells["region"]["deal"]["reason"], cells["region"]["deal"]["target_key"]) == (
        "explicit", "area")
    # Every other cell keeps its choice: the skip, and the auto of the contact.
    assert cells["score"]["contact"]["reason"] == "skip"
    assert (cells["region"]["contact"]["reason"], cells["region"]["contact"]["target_key"]) == (
        "auto", "region")
    assert _q(p, "SELECT count(*) FROM crm_convert_mappings WHERE organization_id = "
                 "CAST(:o AS uuid)", o=p.org_b)[0][0] == 0


async def test_a_change_between_the_card_and_the_click_is_not_undone(
    studio, monkeypatch,
) -> None:
    """Review of task 3952: the PATCH of a new option carries the option list
    of the first read. Another admin retires an option while the card is
    open. The chat writes nothing, and the retire stays. Mutation: drop the
    second read of crm_edit_field -> the option is live again -> red."""
    import acb_skills.ask_tools as ask_tools

    p = studio
    made = await _field(p.org_a, "deals", {
        "label": "Tier", "type": "select",
        "options": [{"label": "Gold"}, {"label": "Silver"}]})
    key = made["key"]
    cards: list[dict] = []

    async def other_admin_then_approve(**card: Any) -> bool:
        cards.append(card)
        changed = await _as_admin(p.org_a, "PATCH", f"/crm/fields/deals/{key}", {"options": [
            {"label": "Gold", "value": "gold", "retired": True},
            {"label": "Silver", "value": "silver"}]})
        assert changed.status_code == 200, changed.text
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", other_admin_then_approve)
    out = await _through(p.org_a, monkeypatch, lambda: _M.crm_edit_field(
        "deals", "change", "Tier", options=["Bronze"]))
    assert len(cards) == 1, out
    assert "changed after the card was shown, so nothing was written" in out, out
    row = next(f for f in (await _layout(p.org_a))["fields"] if f["key"] == key)
    assert [(o["label"], bool(o.get("retired"))) for o in row["options"]] == [
        ("Gold", True), ("Silver", False)]
