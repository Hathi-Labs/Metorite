"""STU-CF-R3 A1 and B1, the hermetic half (task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3. The R8 half is
``test_studio_screen_records_r8.py``.

* The grammar reads ``core:<app>.<kind>.<verb>`` as the source ``core``.
* ``refusal_for`` opens a class A core read only with the switch, a viewer
  too, and the door key is ``CORE_OP``.
* The catalog lists the core reads only for an org on the switch.
* ``GET /studio/screen/me`` answers four keys, and none names an id.
* A core list that pages gets a ``page_size`` of at most 50, also with none,
  so its ``page`` skips no row. The calendar window and a get go on as sent.
* A page size that is not an int or plain ASCII digits, or is below 1, is
  refused: the route reads ``"+100"`` as 100, so the door fails closed.
"""
from __future__ import annotations

import json

import pytest
from acb_common import app_manifests, get_settings
from acb_common.studio_manifest import parse_uses, validate_manifest
from gateway.routes.studio import actions, door_op, flags, invoke, screen_sdk

ORG = "11111111-1111-4111-8111-111111111111"


def test_the_grammar_reads_a_core_read():
    ref = parse_uses("core:crm.deals.list")
    assert ref is not None
    assert (ref.source, ref.app, ref.kind, ref.op, ref.object) == (
        "core", "crm", "deals", "list", None)
    for bad in ("core:crm.deals", "core:Crm.deals.list", "core:crm.deals.list\n",
                "core:crm..list", "core:"):
        assert parse_uses(bad) is None


def test_a_manifest_with_a_core_read_validates_against_the_catalog():
    manifest = {"studio": 1, "id": "pulse", "name": "Pulse", "purpose": "Read deals.",
                "objects": [], "actions": [{"id": "deals", "uses": "core:crm.deals.list"}]}
    assert validate_manifest(manifest, catalog={"core:crm.deals.list": "A"}) == []
    errors = validate_manifest(manifest, catalog={})
    assert errors and "not in the catalog" in errors[0].message


def test_the_switch_has_one_reader_and_is_off_by_default(monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
    assert not flags.screen_sdk_allowed(ORG)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", f" {ORG.upper()} ")
    assert flags.screen_sdk_allowed(ORG) and not flags.screen_sdk_allowed(None)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    assert flags.screen_sdk_allowed(ORG)


def test_a_core_read_opens_only_with_the_switch():
    ref = parse_uses("core:projects.tasks.list")
    assert invoke._key(ref) == invoke.CORE_OP
    assert invoke.refusal_for(ref, "A") == invoke.SOURCE_NOT_OPEN
    assert invoke.refusal_for(ref, "A", screen_sdk=True) is None
    # A viewer reads too: the app's own route decides as the viewer.
    assert invoke.refusal_for(ref, "A", viewer=True, screen_sdk=True) is None
    # The door op switch does not open a core read.
    assert invoke.refusal_for(ref, "A", door_ops=True) == invoke.SOURCE_NOT_OPEN
    assert invoke.refusal_for(ref, None, screen_sdk=True) == invoke.NOT_IN_CATALOG
    assert invoke.refusal_for(ref, "B", screen_sdk=True) == invoke.APPROVAL_REQUIRED


def test_the_core_op_of_a_read_is_its_sandbox_row():
    class _User:
        agent = None

    refusal, door = invoke._core_op_of(parse_uses("core:crm.companies.get"), _User())
    assert refusal is None and door is not None
    assert (door.route.method, door.route.path) == ("GET", "/crm/organizations/{record_id}")
    refusal, door = invoke._core_op_of(parse_uses("core:projects.calendar.create"), _User())
    assert (refusal, door) == (invoke.NOT_IN_CATALOG, None)

    class _Agent:
        agent = object()

    refusal, door = invoke._core_op_of(parse_uses("core:crm.deals.list"), _Agent())
    assert (refusal, door) == (invoke.OUTSIDE_AGENT, None)


def test_the_catalog_lists_the_core_reads_only_for_an_org_on_the_switch(monkeypatch):
    monkeypatch.setattr(actions, "current_tenant", lambda: ORG)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
    assert actions._core_rows() == []
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", ORG)
    rows = actions._core_rows()
    reads = [r for r in rows if r["class"] == "A"]
    assert [r["id"] for r in reads] == list(app_manifests.screen_ids())
    # STU-CF-R3 B2: the core writes are the only other rows, each of class B.
    assert [r["id"] for r in rows if r not in reads] == list(app_manifests.screen_write_ids())
    assert {r["class"] for r in rows} == {"A", "B"} and {r["source"] for r in rows} == {"core"}
    assert "core:projects.calendar.create" not in {r["id"] for r in rows}


def test_the_me_answer_names_no_id():
    assert screen_sdk.ME_KEYS == ("name", "email", "role", "org_name")
    assert not [k for k in screen_sdk.ME_KEYS if "id" in k.split("_")]


@pytest.mark.parametrize("email,agent", [("system:internal", None), ("ana@x.test", object())])
def test_me_is_for_a_member_only(email, agent):
    class _User:
        pass

    u = _User()
    u.email, u.agent, u.is_agent = email, agent, False
    assert not screen_sdk._member(u)


#: Each core list of a screen that pages, with the largest page size that its
#: route takes: 100 for the CRM (``crm/core.py`` MAX_PAGE_SIZE) and 500 for a
#: compact task list (``projects/tasks.py`` COMPACT_MAX_PAGE_SIZE).
PAGED_LISTS = [(("crm", "deals", "list"), 100), (("crm", "companies", "list"), 100),
               (("crm", "contacts", "list"), 100), (("projects", "tasks", "list"), 500)]


def _query(door, args):
    call, lowered = door_op.call_of(door, json.dumps(args).encode())
    return dict(call.query), lowered


def test_each_paged_screen_list_names_its_page_size_key():
    paged = {k for k, v in app_manifests.SCREEN_OPS.items()
             if v in app_manifests.SCREEN_PAGE_KEYS}
    assert paged == {k for k, _ in PAGED_LISTS}
    assert set(app_manifests.SCREEN_PAGE_KEYS.values()) == {"page_size"}


@pytest.mark.parametrize("key,most", PAGED_LISTS)
def test_a_screen_list_reads_at_most_50_rows_a_page(key, most):
    door = app_manifests.screen_op(*key)
    assert door is not None and app_manifests.screen_page_key(door) == "page_size"
    # The route's own ceiling is lowered to 50, and the page stays as sent.
    assert _query(door, {"page_size": most, "page": 2}) == (
        {"page_size": "50", "page": "2"}, True)
    assert _query(door, {"page_size": str(most)}) == ({"page_size": "50"}, True)
    # A read with no page size gets 50 too, so a later page counts in 50s.
    assert _query(door, {}) == ({"page_size": "50"}, False)
    assert _query(door, {"page": 3}) == ({"page": "3", "page_size": "50"}, False)
    # A smaller page goes on as sent.
    assert _query(door, {"page_size": 20}) == ({"page_size": "20"}, False)
    # ``limit`` is not the key of these routes, so it changes nothing.
    assert _query(door, {"limit": 500})[0]["page_size"] == "50"


def test_the_calendar_window_and_a_get_go_on_as_sent():
    calendar = app_manifests.screen_op("projects", "calendar", "list")
    assert calendar is not None and app_manifests.screen_page_key(calendar) is None
    args = {"from": "2026-12-01", "to": "2026-12-31"}
    assert _query(calendar, args) == (args, False)
    deal = app_manifests.screen_op("crm", "deals", "get")
    assert deal is not None and app_manifests.screen_page_key(deal) is None
    rid = "22222222-2222-4222-8222-222222222222"
    call, lowered = door_op.call_of(deal, json.dumps({"record_id": rid}).encode())
    assert (call.path, call.query, lowered) == (f"/crm/deals/{rid}", (), False)


#: Each page size that the route reads as a number, or that is no page size,
#: as raw JSON. The door refuses each one with the key name.
BAD_PAGE_SIZES = ['"+100"', '" 100"', '"100 "', '"100.0"', "1e2", "100.0", "true", "-1",
                  "0", '"0"', '""', '"\\u0661\\u0660\\u0660"', '"100\\n"', "[100]", '{"a": 1}']


@pytest.mark.parametrize("key,_most", PAGED_LISTS)
@pytest.mark.parametrize("raw", BAD_PAGE_SIZES)
def test_a_page_size_that_the_route_reads_loosely_is_refused(key, _most, raw):
    door = app_manifests.screen_op(*key)
    with pytest.raises(door_op.BadArgs) as caught:
        door_op.call_of(door, f'{{"page_size": {raw}, "page": 1}}'.encode())
    assert caught.value.field == "page_size"


@pytest.mark.parametrize("raw", ['"100"', "100"])
def test_a_plain_page_size_of_100_is_lowered_to_50(raw):
    door = app_manifests.screen_op("crm", "deals", "list")
    call, lowered = door_op.call_of(door, f'{{"page_size": {raw}}}'.encode())
    assert (dict(call.query), lowered) == ({"page_size": "50"}, True)
