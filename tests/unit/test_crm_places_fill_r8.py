"""R8 — "Places filled" on the CRM Home, and the PIN code of a web form (CRX
11b-1, task 6241, ``crm_complete.md`` §18, slice 11b).

It runs the real routes of ``/crm`` and of the public door on a database that
holds the whole migration ladder.

* The counts of ``GET /crm/home`` agree with each list and with the list
  filtered by ``place=none``. Off the flag, the answer has no new key.
* A post with a PIN code makes a lead with its place and ``place_source =
  'form'``. An unknown PIN is kept and fills nothing.
* Off the flag, no form target offers ``pin``. A Mirror CRM gives no line and
  writes no place.

Mutations, each turns a case red:
  - count without the ``HAS_PLACE_SQL`` filter -> "agree with the lists".
  - drop the flag test of ``places_filled`` -> "off the flag".
  - keep ``pin`` in ``lead_fields`` for each org -> "not offered".
  - let ``form_place`` raise on an unknown PIN -> "keeps the PIN".
"""

# ruff: noqa: F811 — the fixtures of the other suites are imported by name.
from __future__ import annotations

from typing import Any

import pytest
from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _call as _forms_call
from tests.unit.test_crm_forms_r8 import _q, _rep
from tests.unit.test_crm_places_r8 import _flag as _places_flag
from tests.unit.test_crm_places_r8 import _lead, _ok, _raw_lead, pl  # noqa: F401
from tests.unit.test_crm_public_form_r8 import _DB_GATE, _fields, _form, _submit, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    app_engine,
    promoted,
)

_PIN_FIELD = {"key": "pin", "label": "PIN code", "type": "text",
              "maps_to": {"target_id": "lead", "field_key": "pin"}}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_places_fill_r8.py" in r8_lists.must_run()


def _home_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "app_home_orgs", "*", raising=False)


def _mode(p: Any, org: str, mode: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = :m "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"m": mode, "o": org})


# ── 1. The line of the CRM Home ─────────────────────────────────────────────


@_DB_GATE
async def test_r8_the_home_counts_agree_with_the_lists(pl, app_engine, monkeypatch) -> None:
    _home_on(monkeypatch)
    org = pl.org_a
    await _lead(pl, org, "By PIN", {"pin": "560066"})
    await _lead(pl, org, "By country", {"country_code": "FR"})
    await _lead(pl, org, "No place")
    converted = await _lead(pl, org, "Converted", {"pin": "560066"})
    with pl.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET converted_at = now(), ext_source = 'zoho', ext_id = 'z1' "
                       "WHERE id = CAST(:i AS uuid)"), {"i": converted["id"]})
        _raw_lead(c, pl.org_b, "Other org")
    for body in ({"first_name": "Asha", "place": {"city": "Pune"}},
                 {"first_name": "Ravi"}, {"first_name": "Meera"}):
        await _ok(pl, org, "POST", "/crm/contacts", body, 201)
    for body in ({"name": "Acme", "place": {"state_name": "Karnataka"}}, {"name": "Beta"}):
        await _ok(pl, org, "POST", "/crm/organizations", body, 201)

    home = await _ok(pl, org, "GET", "/crm/home")
    filled = home["places_filled"]
    assert filled == {"leads": {"with_place": 2, "total": 3},
                      "contacts": {"with_place": 1, "total": 3},
                      "companies": {"with_place": 1, "total": 2}}
    for key, path in (("leads", "/crm/leads"), ("contacts", "/crm/contacts"),
                      ("companies", "/crm/organizations")):
        total = (await _ok(pl, org, "GET", path))["total"]
        none = (await _ok(pl, org, "GET", f"{path}?place=none"))["total"]
        assert filled[key] == {"with_place": total - none, "total": total}, key
        assert home["places"][key] == total, key


@_DB_GATE
async def test_r8_off_the_flag_the_home_has_no_new_key(pl, app_engine, monkeypatch) -> None:
    _home_on(monkeypatch)
    await _lead(pl, pl.org_a, "By PIN", {"pin": "560066"})
    on = await _ok(pl, pl.org_a, "GET", "/crm/home")
    _places_flag(monkeypatch, "")
    off = await _ok(pl, pl.org_a, "GET", "/crm/home")
    assert "places_filled" not in off
    on.pop("places_filled")
    assert off == on


@_DB_GATE
async def test_r8_a_mirror_crm_gives_no_line(pl, app_engine, monkeypatch) -> None:
    _home_on(monkeypatch)
    _mode(pl, pl.org_a, "mirror")
    home = await _ok(pl, pl.org_a, "GET", "/crm/home")
    assert home["mode"] == "mirror"
    assert "places_filled" not in home


# ── 2. The PIN code of a web form ───────────────────────────────────────────


async def _targets(p: Any, org: str) -> dict[str, list[str]]:
    res = await _forms_call(p, _rep(org), "GET", "/forms/targets")
    assert res.status_code == 200, res.text
    return {t["target_id"]: [f["field_key"] for f in t["fields"]] for t in res.json()["items"]}


def _one_lead(p: Any, org: str) -> Any:
    rows = _q(p, "SELECT * FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=org)
    assert len(rows) == 1
    return rows[0]


async def _post(ns_: Any, pin: str) -> Any:
    form = await _form(ns_, ns_.org_a, fields=_fields(_PIN_FIELD))
    res = await _submit(ns_, form, {"first_name": "Asha", "email": "asha@shop.test",
                                    "pin": pin})
    assert res.status_code == 200, res.text
    return _one_lead(ns_, ns_.org_a)


@_DB_GATE
async def test_r8_a_post_with_a_pin_fills_the_place(ns, monkeypatch) -> None:
    _places_flag(monkeypatch, "*")
    assert "pin" in (await _targets(ns, ns.org_a))["lead"]
    lead = await _post(ns, "560 066")
    assert (lead.pin, lead.city, lead.state_name, lead.state_code, lead.country_code) == (
        "560066", "Bengaluru", "Karnataka", "KA", "IN")
    assert lead.lat is not None and lead.lng is not None
    assert (lead.place_precision, lead.place_source) == ("pin", "form")
    sub = _q(ns, "SELECT outcome FROM crm_form_submissions WHERE organization_id = "
                 "CAST(:o AS uuid)", o=ns.org_a)
    assert [r.outcome for r in sub] == ["created"]


@_DB_GATE
@pytest.mark.parametrize("pin", ["999999", "SW1A 1AA"])
async def test_r8_an_unknown_pin_keeps_the_pin_and_fills_nothing(ns, monkeypatch, pin) -> None:
    _places_flag(monkeypatch, "*")
    lead = await _post(ns, pin)
    assert (lead.pin, lead.place_source) == (pin.replace(" ", ""), "form")
    assert all(getattr(lead, c) is None for c in (
        "city", "state_name", "state_code", "district", "country_code", "lat", "lng",
        "place_precision"))
    assert lead.source == "form"


@_DB_GATE
async def test_r8_off_the_flag_pin_is_not_offered_and_writes_nothing(ns, monkeypatch) -> None:
    _places_flag(monkeypatch, "")
    targets = await _targets(ns, ns.org_a)
    assert "pin" not in targets["lead"] and "website" in targets["lead"]
    res = await _forms_call(ns, _rep(ns.org_a), "POST", "/forms", {
        "name": "Contact us", "fields": _fields(_PIN_FIELD),
        "thank_you": {"kind": "message", "text": "Thanks."}})
    assert res.status_code == 422, res.text
    assert res.json()["detail"]["code"] == "unknown_field_key"


@_DB_GATE
async def test_r8_a_mirror_crm_writes_no_place_and_offers_no_pin(ns, monkeypatch) -> None:
    from gateway.routes.crm import places

    from tests.unit._tenant_ladder import tenant_engine_scope
    from tests.unit.test_crm_forms_r8 import _app_dsn

    _places_flag(monkeypatch, "*")
    _mode(ns, ns.org_a, "mirror")
    assert "pin" not in (await _targets(ns, ns.org_a))["lead"]

    from acb_common.db import bind_tenant, release_tenant, tenant_session

    token = bind_tenant(ns.org_a)
    try:
        async with tenant_engine_scope(_app_dsn(ns)), tenant_session(ns.org_a) as db:
            assert await places.form_place(db, "560066") == {}
    finally:
        release_tenant(token)
