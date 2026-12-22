"""R8 — the aggregate groups by state and by country (CRX rung 11f, task 6245).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11f. Code:
``routes/crm/aggregate.py`` (``PLACE_GROUPS``) and the list filter of
``routes/crm/places.py`` (``list_filters``).

What this proves against a REAL Postgres, as the NON-privileged role under FORCE
RLS, through the real ``/crm`` router, with two organizations:

1. The count of each region equals the count of the list with
   ``place.state=<label>`` or ``place.country=<key>``, under the same filters,
   for leads, contacts, companies and deals.
2. A state groups by its name in any case, and a state with no code counts.
   Only a DataMeet name is a state group. A code, an alias and a state of
   another country go to the null group, "Other or no state".
3. A deal takes the place of its company, never of its contact.
4. Org B never counts a record of org A.
5. Off ``CRM_MAP_ORGS``, off the places, and for a Mirror CRM, each group is the
   unknown-group 422 of before the slice, word for word.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_places_r8 import _flag as _places_flag
from tests.unit.test_crm_places_r8 import _lead, _ok, pl  # noqa: F401
from tests.unit.test_crm_product_r8 import _call, _member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

PUNE, BENGALURU, DELHI = "411001", "560066", "110001"

#: The 422 of an unknown group of a core entity, as main words it.
_UNKNOWN = ("Unknown group_by '{g}'. One of: ['status', 'owner', 'pipeline', 'source', "
            "'created_month', 'updated_month', 'close_month']. To group by a field, give "
            "group_field=<key> instead, or give no group for one total.")


def _map_flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_map_orgs", orgs, raising=False)


@pytest.fixture
def mp(pl, monkeypatch):
    """The places fixture of 11a, with the Map layout on for both orgs."""
    _map_flag(monkeypatch, "*")
    return pl


async def _groups(p: Any, org: str, entity: str, group: str, query: str = "",
                  measure: str = "count") -> dict[str | None, float]:
    body = await _ok(p, org, "GET",
                     f"/crm/aggregate?entity={entity}&group_by={group}&measure={measure}{query}")
    assert body["omitted"] == 0
    return {g["key"]: g["value"] for g in body["groups"]} | {
        f"label:{g['key']}": g["label"] for g in body["groups"]}


async def _count(p: Any, org: str, entity: str, query: str) -> int:
    return int((await _ok(p, org, "GET", f"/crm/{entity}?page_size=1{query}"))["total"])


async def _seed_leads(p: Any, org: str) -> dict[str, dict]:
    """Six leads: Pune, Bengaluru by PIN, Bengaluru typed, Delhi, a country only, none."""
    made = {}
    for name, place in (
        ("Asha Pune", {"pin": PUNE}), ("Ravi Blr", {"pin": BENGALURU}),
        ("Meera Blr", {"city": "Bengaluru", "state_name": "Karnataka", "country_code": "IN"}),
        ("Dev Delhi", {"pin": DELHI}), ("Lena Berlin", {"country_code": "DE"}),
        ("Nobody", None),
    ):
        made[name] = await _lead(p, org, name, place)
    return made


async def _region_counts_match(p: Any, org: str, entity: str, extra: str = "") -> None:
    """Each named region counts the records of its list, under the same filters."""
    states = await _groups(p, org, entity, "state", extra)
    for key, value in states.items():
        if key is None or key.startswith("label:"):
            continue
        label = states[f"label:{key}"]
        assert value == await _count(p, org, entity, f"&place.state={label}{extra}"), label
    countries = await _groups(p, org, entity, "country", extra)
    for key, value in countries.items():
        if key is None or key.startswith("label:"):
            continue
        assert value == await _count(p, org, entity, f"&place.country={key}{extra}"), key


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_aggregate_places_r8.py" in r8_lists.must_run()


# ── 1. A region holds the records of its list ───────────────────────────────


@pytest.mark.parametrize("extra", ["", "&q=Blr", "&place.country=IN"])
async def test_r8_a_lead_region_counts_its_list(mp, app_engine, extra) -> None:
    await _seed_leads(mp, mp.org_a)
    await _region_counts_match(mp, mp.org_a, "leads", extra)


async def test_r8_the_lead_groups_name_each_region(mp, app_engine) -> None:
    await _seed_leads(mp, mp.org_a)
    states = await _groups(mp, mp.org_a, "leads", "state")
    assert states["karnataka"] == 2 and states["label:karnataka"] == "Karnataka"
    assert states["maharashtra"] == 1 and states["delhi"] == 1
    assert states[None] == 2  # Berlin (a country only) and Nobody
    countries = await _groups(mp, mp.org_a, "leads", "country")
    assert countries["IN"] == 4 and countries["DE"] == 1 and countries[None] == 1


async def test_r8_a_state_groups_by_its_name_in_any_case_and_with_no_code(mp, app_engine) -> None:
    made = await _seed_leads(mp, mp.org_a)
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET state_name = 'KARNATAKA', state_code = NULL "
                       "WHERE id = CAST(:i AS uuid)"), {"i": made["Meera Blr"]["id"]})
    states = await _groups(mp, mp.org_a, "leads", "state")
    assert states["karnataka"] == 2 and states["label:karnataka"] == "Karnataka"
    assert await _count(mp, mp.org_a, "leads", "&place.state=Karnataka") == 2


@pytest.mark.parametrize("entity", ["contacts", "organizations"])
async def test_r8_a_contact_and_a_company_region_counts_its_list(mp, app_engine, entity) -> None:
    for i, place in enumerate(({"pin": PUNE}, {"pin": BENGALURU}, {"pin": BENGALURU},
                               {"country_code": "AE"}, None)):
        body: dict[str, Any] = ({"first_name": f"C{i}"} if entity == "contacts"
                                else {"name": f"Co{i}"})
        if place is not None:
            body["place"] = place
        await _ok(mp, mp.org_a, "POST", f"/crm/{entity}", body, code=201)
    states = await _groups(mp, mp.org_a, entity, "state")
    assert states["karnataka"] == 2 and states["maharashtra"] == 1
    await _region_counts_match(mp, mp.org_a, entity)


# ── 2b. Only a DataMeet name is a state group (§18 11f Decision 1) ──────────


async def _stored_states(p: Any, org: str) -> None:
    """Five leads with a state as an import stores it, past the place fill."""
    for name, state, country in (("US GA", "GA", "US"), ("US TN", "TN", "US"),
                                 ("Tamil", "Tamil Nadu", "IN"), ("Old name", "Orissa", "IN"),
                                 ("New name", "Odisha", "IN")):
        made = await _lead(p, org, name, None)
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE crm_leads SET state_name = :s, state_code = NULL, "
                           "country_code = :c WHERE id = CAST(:i AS uuid)"),
                      {"s": state, "c": country, "i": made["id"]})


async def test_r8_a_code_an_alias_or_a_foreign_state_is_in_the_other_group(mp, app_engine) -> None:
    await _stored_states(mp, mp.org_a)
    states = await _groups(mp, mp.org_a, "leads", "state")
    named = {k: v for k, v in states.items() if k is not None and not k.startswith("label:")}
    # US "GA" never fills Goa, US "TN" never joins Tamil Nadu, "Orissa" never joins Odisha.
    assert named == {"tamil nadu": 1, "odisha": 1}
    assert states[None] == 3 and states["label:None"] == "Other or no state"
    labels = [v for k, v in states.items() if k is not None and k.startswith("label:")]
    assert len(labels) == len(set(labels)), labels
    for key in named:
        label = states[f"label:{key}"]
        assert named[key] == await _count(mp, mp.org_a, "leads", f"&place.state={label}"), label
    assert await _count(mp, mp.org_a, "leads", "&place.state=Goa") == 0


# ── 3. A deal takes the place of its company ────────────────────────────────


async def test_r8_a_deal_region_is_the_region_of_its_company(mp, app_engine) -> None:
    blr = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {
        "name": "Blr Co", "place": {"pin": BENGALURU}}, code=201)
    bare = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {"name": "Bare"}, code=201)
    pune = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {
        "first_name": "Pune person", "place": {"pin": PUNE}}, code=201)
    for name, company, amount in (("A", blr, 100), ("B", blr, 50), ("C", bare, 70),
                                  ("D", None, 30)):
        body: dict[str, Any] = {"name": name, "amount": amount, "currency": "INR"}
        if company is not None:
            body["company_id"] = company["id"]
        deal = await _ok(mp, mp.org_a, "POST", "/crm/deals", body, code=201)
        if name == "C":
            # The map takes this contact's point. The region does not (the list rule).
            with mp.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id, "
                    "is_primary) VALUES (CAST(:o AS uuid), CAST(:d AS uuid), "
                    "CAST(:c AS uuid), true)"),
                    {"o": mp.org_a, "d": deal["id"], "c": pune["id"]})
    states = await _groups(mp, mp.org_a, "deals", "state")
    assert states["karnataka"] == 2 and states[None] == 2
    assert "maharashtra" not in states
    assert states["label:karnataka"] == "Karnataka"
    await _region_counts_match(mp, mp.org_a, "deals")
    money = await _groups(mp, mp.org_a, "deals", "state", measure="sum_amount")
    assert money["karnataka"] == 150 and money[None] == 100
    weighted = await _groups(mp, mp.org_a, "deals", "country", measure="weighted")
    assert weighted["IN"] == pytest.approx(15)


# ── 4. Another org ──────────────────────────────────────────────────────────


async def test_r8_a_second_org_never_counts_a_record_of_the_first(mp, app_engine) -> None:
    await _seed_leads(mp, mp.org_a)
    await _lead(mp, mp.org_b, "B only", {"pin": DELHI})
    states = await _groups(mp, mp.org_b, "leads", "state")
    assert {k: v for k, v in states.items() if not str(k).startswith("label:")} == {"delhi": 1}


# ── 5. Off the flag, and Mirror ─────────────────────────────────────────────


@pytest.mark.parametrize("group", ["state", "country"])
@pytest.mark.parametrize("off", ["map", "places"])
async def test_r8_off_the_flag_a_place_group_is_the_422_of_main(
        mp, app_engine, monkeypatch, group, off) -> None:
    (_map_flag if off == "map" else _places_flag)(monkeypatch, "")
    res = await _call(mp, _member(mp.org_a), "GET",
                      f"/crm/aggregate?entity=leads&group_by={group}")
    assert res.status_code == 422, res.text
    assert res.json()["detail"] == _UNKNOWN.format(g=group)


async def test_r8_a_mirror_crm_has_no_place_group(mp, app_engine) -> None:
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": mp.org_a})
    res = await _call(mp, _member(mp.org_a), "GET", "/crm/aggregate?entity=deals&group_by=state")
    assert res.status_code == 422, res.text
    assert res.json()["detail"] == _UNKNOWN.format(g="state")


async def test_r8_the_other_groups_are_the_groups_of_before(mp, app_engine) -> None:
    await _seed_leads(mp, mp.org_a)
    body = await _ok(mp, mp.org_a, "GET", "/crm/aggregate?entity=leads&group_by=status")
    assert [g["label"] for g in body["groups"]] == ["New"] and body["records"] == 6
