"""R7 + R8 fence — an admin edits the stages of one pipeline (CRM-M3c, task 2042).

Spec: ``project-docs/specs/crm_conversational.md`` §8 CRM-M3, "Built as
(CRM-M3c)". Routes: the add, the removal and ``PUT .../stages/order`` in
``apps/services/gateway/gateway/routes/crm/pipelines.py``.

**What this file holds.**

- ``CRM_STAGE_EDIT_ORGS`` ships empty. Off it, each older route answers as
  before, the new route is 404, and ``GET /crm/mode`` names no ``stage_edit``.
- Through the real ``/crm`` router, against a real Postgres, as the
  NON-privileged app role (R8): an add of a known and of a new stage, the
  place of it, each refusal of a removal, the order of one pipeline, the
  lanes of the default pipeline, two admins, the Undo of each write, Mirror,
  a member, and a second org.

⚠️ Every test here runs in the R8 lane (``pytestmark``)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from tests.unit import _r8_lists as r8_lists

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._crm_fakes import crm_switch_on
from tests.unit.test_crm_change_history import (  # noqa: F401 — ns is a fixture
    _admin,
    _member,
    _one,
    _rows,
    _settings,
    ns,
)
from tests.unit.test_crm_pipelines_native import (  # noqa: F401 — pns is a fixture
    STAMP,
    TOKEN,
    _call,
    _code,
    _seed,
    _undo_of,
    _until_waiting,
    _words,
    pns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ORG = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
#: A second pipeline, with an order that is not the order of the lanes.
SECOND = {"name": "Renewals", "stages": [
    {"name": "Proposal"}, {"name": "Qualify"}, {"name": "Signed off", "type": "won"},
    {"name": "Gone", "type": "lost"}]}


@pytest.fixture
def se(pns, monkeypatch):  # noqa: F811 — a fixture
    """The ladder with the stage editor open for each org."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_stage_edit_orgs", "*", raising=False)
    yield pns
    with pns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM crm_forms WHERE created_by = 'm3c@b.test'"))


async def _second(p: Any) -> tuple[dict[str, str], dict[str, Any]]:
    """The seeded default pipeline, and "Renewals" beside it."""
    ids = _seed(p, p.org_a)
    r = await _call(p, _admin(p.org_a), "POST", "/crm/pipelines", SECOND)
    assert r.status_code == 201, r.text
    return ids, r.json()


async def _list(p: Any, org: str | None = None) -> dict[str, dict[str, Any]]:
    r = await _call(p, _admin(org or p.org_a), "GET", "/crm/pipelines")
    assert r.status_code == 200, r.text
    return {x["name"]: x for x in r.json()}


async def _names(p: Any, pipeline: str) -> list[str]:
    return [s["name"] for s in (await _list(p))[pipeline]["stages"]]


def _ids(pipeline: dict[str, Any], *names: str) -> list[str]:
    by = {s["name"]: s["id"] for s in pipeline["stages"]}
    return [by[n] for n in names]


def _path(pipeline: str, tail: str = "") -> str:
    return f"/crm/pipelines/{pipeline}/stages{tail}"


def _deal(p: Any, status: str, pipeline: str | None) -> str:
    return str(_one(p, "INSERT INTO crm_deals (organization_id, name, status_id, pipeline_id) "
                       "VALUES (CAST(:o AS uuid), 'Acme', CAST(:s AS uuid), CAST(:pl AS uuid)) "
                       "RETURNING id", o=p.org_a, s=status, pl=pipeline))


async def _order(p: Any, pipeline: str, ids: list[str], seen: list[str] | None = None) -> Any:
    body: dict[str, Any] = {"ids": ids, **({} if seen is None else {"seen": seen})}
    return await _call(p, _admin(p.org_a), "PUT", _path(pipeline, "/order"), body)


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_ships_empty_and_needs_the_pipelines_flag(monkeypatch) -> None:
    """Mutation: drop ``pipelines_allowed`` of ``stage_edit_allowed`` -> red."""
    from acb_common import get_settings
    from acb_common.flag_registry import OWNER_ONLY_FLAGS, FlagRegistry
    from gateway import flag_reload
    from gateway.routes.crm import flags

    assert FlagRegistry.model_fields["crm_stage_edit_orgs"].default == ""
    assert "crm_stage_edit_orgs" not in OWNER_ONLY_FLAGS
    assert flag_reload.reloadable("CRM_STAGE_EDIT_ORGS")
    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_pipelines_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_stage_edit_orgs", "", raising=False)
    assert flags.stage_edit_allowed(ORG) is False
    monkeypatch.setattr(settings, "crm_stage_edit_orgs", ORG, raising=False)
    assert flags.stage_edit_allowed(ORG) is True
    assert flags.stage_edit_allowed(OTHER) is False
    assert flags.stage_edit_allowed(None) is False
    monkeypatch.setattr(settings, "crm_stage_edit_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_pipelines_orgs", "", raising=False)
    assert flags.stage_edit_allowed(ORG) is False


def test_this_suite_is_named_in_the_must_run_list() -> None:
    assert "tests/unit/test_crm_stage_edit.py" in r8_lists.must_run()


async def test_off_the_flag_each_answer_is_as_before(pns) -> None:  # noqa: F811
    """Dark (the fixture sets no ``crm_stage_edit_orgs``). Mutation: open one
    half of the editor to each org -> red."""
    ids, second = await _second(pns)
    admin = _admin(pns.org_a)
    assert "stage_edit" not in (await _call(pns, admin, "GET", "/crm/mode")).json()
    order = await _order(pns, second["id"], _ids(second, "Gone", "Signed off", "Qualify", "Proposal"))
    assert order.status_code == 404, order.text
    # A name with no id is the 422 of a body with no stage.
    named = await _call(pns, admin, "POST", _path(second["id"]), {"name": "Visit"})
    assert named.status_code == 422
    assert named.json()["detail"][0]["loc"][-1] == "status_id"
    # An add by id goes to the end, behind the lost stage.
    added = await _call(pns, admin, "POST", _path(second["id"]), {"status_id": ids["won"]})
    assert [s["name"] for s in added.json()["stages"]][-1] == "Won"
    # The last open stages leave with no refusal of the editor.
    for name in ("Proposal", "Qualify"):
        r = await _call(pns, admin, "DELETE", _path(second["id"], f"/{_ids(second, name)[0]}"))
        assert r.status_code == 200, r.text
    # The default pipeline lists its stored places, not the lanes.
    _one(pns, "UPDATE crm_deal_statuses SET position = 1 WHERE id = CAST(:i AS uuid) RETURNING 1",
         i=ids["proposal"])
    assert await _names(pns, "Sales pipeline") == ["Qualify", "Proposal", "Won", "Lost"]


async def test_the_mode_names_the_editor_in_native_only(se) -> None:
    admin = _admin(se.org_a)
    assert (await _call(se, admin, "GET", "/crm/mode")).json()["stage_edit"] is True
    _settings(se, se.org_a, "mirror")
    assert "stage_edit" not in (await _call(se, admin, "GET", "/crm/mode")).json()


# ── Add ─────────────────────────────────────────────────────────────────────


async def test_a_new_stage_joins_one_pipeline_before_the_won_stage(se) -> None:
    """With its own values. Mutation: ``into_default=True`` -> it shows on the
    default board too -> red. Drop ``_before_closed`` -> it lands last -> red."""
    _, second = await _second(se)
    admin = _admin(se.org_a)
    r = await _call(se, admin, "POST", _path(second["id"]), {
        "name": " Site  visit ", "probability": 30, "max_dwell_days": 5})
    assert r.status_code == 201, r.text
    assert [s["name"] for s in r.json()["stages"]] == [
        "Proposal", "Qualify", "Site visit", "Signed off", "Gone"]
    made = next(s for s in r.json()["stages"] if s["name"] == "Site visit")
    assert (made["probability"], made["max_dwell_days"], made["type"]) == (30, 5, "open")
    assert "Site visit" not in await _names(se, "Sales pipeline")


async def test_a_known_stage_is_the_same_row_with_values_of_this_pipeline(se) -> None:
    """Mutation: write the values to the stage row -> the other pipeline moves -> red."""
    ids, second = await _second(se)
    visit = str(_one(se, "INSERT INTO crm_deal_statuses (organization_id, name, type, position, "
                         "probability) VALUES (CAST(:o AS uuid), 'Visit', 'open', 25, 60) "
                         "RETURNING id", o=se.org_a))
    admin = _admin(se.org_a)
    for pipeline in (ids["pipeline"], second["id"]):
        body: dict[str, Any] = {"name": "visit"}
        if pipeline == second["id"]:
            body |= {"probability": 20, "max_dwell_days": 3}
        r = await _call(se, admin, "POST", _path(pipeline), body)
        assert r.status_code == 201, r.text
    got = await _list(se)
    for name, want in (("Sales pipeline", (60, None)), ("Renewals", (20, 3))):
        stage = next(s for s in got[name]["stages"] if s["id"] == visit)
        assert (stage["probability"], stage["max_dwell_days"]) == want, name
    again = await _call(se, admin, "POST", _path(second["id"]), {"name": "VISIT"})
    assert again.status_code == 409 and _code(again) == "stage_in_pipeline", again.text


async def test_a_bad_add_writes_nothing(se) -> None:
    _, second = await _second(se)
    admin = _admin(se.org_a)
    before = len(_rows(se, se.org_a))
    for body in ({"name": "Won two", "type": "won", "probability": 40},
                 {"name": "Visit", "probability": 101}, {"name": "  "},
                 {"name": "Visit", "type": "nonsense"}, {"name": "Visit", "max_dwell_days": 0}):
        r = await _call(se, admin, "POST", _path(second["id"]), body)
        assert r.status_code == 422, (body, r.text)
    assert len(_rows(se, se.org_a)) == before
    assert _one(se, "SELECT count(*) FROM crm_deal_statuses WHERE organization_id = "
                    "CAST(:o AS uuid) AND name IN ('Visit', 'Won two')", o=se.org_a) == 0


async def test_the_undo_of_an_add_goes_newest_first(se) -> None:
    """Each step logged its own row: the order, the add, the new stage."""
    _, second = await _second(se)
    admin = _admin(se.org_a)
    start = {r.id for r in _rows(se, se.org_a)}
    await _call(se, admin, "POST", _path(second["id"]), {"name": "Visit"})
    fresh = [r for r in _rows(se, se.org_a) if r.id not in start]
    assert sorted((r.area, r.action) for r in fresh) == [
        ("deal_stage", "create"), ("pipeline_stage", "change"), ("pipeline_stage", "create")]
    for area, action in (("pipeline_stage", "change"), ("pipeline_stage", "create"),
                         ("deal_stage", "create")):
        row = next(r for r in fresh if (r.area, r.action) == (area, action))
        undo = await _undo_of(se, admin, row)
        assert undo.status_code == 200, (area, action, undo.text)
    assert await _names(se, "Renewals") == ["Proposal", "Qualify", "Signed off", "Gone"]


# ── Remove ──────────────────────────────────────────────────────────────────


async def test_a_stage_with_deals_stays_and_names_the_count(se) -> None:
    """No deal ever moves. Mutation: drop the count of ``_check_removal`` and
    of ``remove_stage_in`` -> red."""
    ids, second = await _second(se)
    for _ in range(2):
        _deal(se, ids["proposal"], second["id"])
    r = await _call(se, _admin(se.org_a), "DELETE", _path(second["id"], f"/{ids['proposal']}"))
    assert r.status_code == 409 and _code(r) == "stage_in_use", r.text
    assert "holds 2 deals" in _words(r)
    assert "Proposal" in await _names(se, "Renewals")
    # A deal of the other pipeline is no reason.
    other = await _call(se, _admin(se.org_a), "DELETE",
                        _path(ids["pipeline"], f"/{ids['proposal']}"))
    assert other.status_code == 200, other.text


async def test_a_deal_with_no_pipeline_counts_on_the_default(se) -> None:
    """It shows on the default board. Mutation: count ``pipeline_id = :p`` only
    -> the stage leaves, and the deal loses its column -> red."""
    ids, second = await _second(se)
    _deal(se, ids["proposal"], None)
    r = await _call(se, _admin(se.org_a), "DELETE", _path(ids["pipeline"], f"/{ids['proposal']}"))
    assert r.status_code == 409 and _code(r) == "stage_in_use", r.text
    assert "holds 1 deal " in _words(r)
    ok = await _call(se, _admin(se.org_a), "DELETE", _path(second["id"], f"/{ids['proposal']}"))
    assert ok.status_code == 200, ok.text


async def test_the_last_open_won_and_lost_stage_stay(se) -> None:
    """A hidden stage is no start. Mutation: drop ``unusable`` -> red."""
    ids, second = await _second(se)
    admin = _admin(se.org_a)
    for name, word in (("Signed off", "won"), ("Gone", "lost")):
        r = await _call(se, admin, "DELETE", _path(second["id"], f"/{_ids(second, name)[0]}"))
        assert r.status_code == 409 and _code(r) == "last_stage", r.text
        assert f"the last {word} stage" in _words(r)
    await _call(se, admin, "PATCH", f"/crm/statuses/deal/{ids['qualify']}", {"hidden": True})
    r = await _call(se, admin, "DELETE", _path(second["id"], f"/{ids['proposal']}"))
    assert r.status_code == 409 and "the last open stage" in _words(r), r.text
    hidden = await _call(se, admin, "DELETE", _path(second["id"], f"/{ids['qualify']}"))
    assert hidden.status_code == 200, hidden.text


@pytest.mark.parametrize(("status", "rule", "code"), [
    ("live", False, "stage_in_form"), ("paused", True, "stage_in_form"), ("draft", False, None),
])
async def test_a_stage_that_a_live_form_starts_in_stays(
    se, status: str, rule: bool, code: str | None,
) -> None:
    """Mutation: drop the ``routing`` half of the read -> the rule case is red."""
    ids, second = await _second(se)
    place = {"pipeline_id": second["id"], "stage_id": ids["proposal"]}
    with se.admin_engine.begin() as c:
        c.execute(text("SET LOCAL session_replication_role = replica"))
        c.execute(text(
            "INSERT INTO crm_forms (organization_id, name, target, owner_rule, thank_you, "
            "created_by, status, door_id, deal_pipeline_id, deal_stage_id, routing) VALUES "
            "(CAST(:o AS uuid), 'Quote form', 'deal', "
            "'{\"kind\":\"member\",\"email\":\"a@b.test\"}', "
            "'{\"kind\":\"message\",\"text\":\"t\"}', 'm3c@b.test', CAST(:st AS text), "
            "CASE WHEN CAST(:st AS text) = 'draft' THEN NULL ELSE gen_random_uuid() END, "
            "CAST(:p AS uuid), CAST(:s AS uuid), CAST(:r AS jsonb))"),
            {"o": se.org_a, "st": status, "p": None if rule else second["id"],
             "s": None if rule else ids["proposal"],
             "r": json.dumps({"rules": [{"when": "x", **place}]}) if rule else None})
    r = await _call(se, _admin(se.org_a), "DELETE", _path(second["id"], f"/{ids['proposal']}"))
    assert (r.status_code, _code(r) if code else None) == ((409, code) if code else (200, None))
    if code:
        assert '"Quote form"' in _words(r)


async def test_the_undo_of_a_removal_puts_the_stage_back_with_its_values(se) -> None:
    ids, second = await _second(se)
    admin = _admin(se.org_a)
    await _call(se, admin, "PATCH", _path(second["id"], f"/{ids['qualify']}"),
                {"probability": 77, "max_dwell_days": 9})
    r = await _call(se, admin, "DELETE", _path(second["id"], f"/{ids['qualify']}"))
    assert r.status_code == 200, r.text
    row = next(x for x in _rows(se, se.org_a)
               if (x.area, x.action) == ("pipeline_stage", "delete"))
    assert (await _undo_of(se, admin, row)).status_code == 200
    back = next(s for s in (await _list(se))["Renewals"]["stages"] if s["id"] == ids["qualify"])
    assert (back["probability"], back["max_dwell_days"]) == (77, 9)


async def test_a_removal_waits_for_a_deal_that_enters_the_stage(se) -> None:
    """A deal moves into the stage, and its transaction is open. The removal
    waits, and then counts that deal. Mutation: drop the lock of the stage
    row -> the removal answers 200, and the deal has no column -> red."""
    ids, second = await _second(se)
    task: Any = None
    with se.admin_engine.connect() as c:
        hold = c.begin()
        c.execute(text(
            "INSERT INTO crm_deals (organization_id, name, status_id, pipeline_id) VALUES "
            "(CAST(:o AS uuid), 'Late', CAST(:s AS uuid), CAST(:p AS uuid))"),
            {"o": se.org_a, "s": ids["proposal"], "p": second["id"]})
        try:
            task = asyncio.ensure_future(_call(
                se, _admin(se.org_a), "DELETE", _path(second["id"], f"/{ids['proposal']}")))
            await _until_waiting(se, 1, "the removal")
        finally:
            hold.commit()
            r = await asyncio.wait_for(task, timeout=60)
    assert r.status_code == 409 and _code(r) == "stage_in_use", r.text


# ── The order ───────────────────────────────────────────────────────────────


async def test_the_order_of_one_pipeline_leaves_the_other(se) -> None:
    """Done when. Mutation: write the lanes for each pipeline -> the default
    board moves -> red."""
    _, second = await _second(se)
    assert await _names(se, "Renewals") == ["Proposal", "Qualify", "Signed off", "Gone"]
    want = _ids(second, "Gone", "Qualify", "Proposal", "Signed off")
    r = await _order(se, second["id"], want)
    assert r.status_code == 200, r.text
    assert [s["id"] for s in r.json()["stages"]] == want
    assert await _names(se, "Sales pipeline") == ["Qualify", "Proposal", "Won", "Lost"]
    rows = [x for x in _rows(se, se.org_a) if (x.area, x.action) == ("pipeline_stage", "change")]
    assert len(rows) == 1
    assert rows[0].before["order"][0] == "Proposal" and rows[0].after["order"][0] == "Gone"
    assert "lanes" not in rows[0].after
    # The same order again writes nothing.
    assert (await _order(se, second["id"], want)).status_code == 200
    assert len([x for x in _rows(se, se.org_a) if x.area == "pipeline_stage"]) == 1
    undo = await _undo_of(se, _admin(se.org_a), rows[0])
    assert undo.status_code == 200, undo.text
    assert await _names(se, "Renewals") == ["Proposal", "Qualify", "Signed off", "Gone"]


async def test_the_default_pipeline_shows_and_writes_the_lanes(se) -> None:
    """The flip of the flag changes no default board: its order IS the lanes.
    Mutation: drop the lanes of ``order_stages_in`` -> the answer keeps the
    old order -> red."""
    ids, _ = await _second(se)
    admin = _admin(se.org_a)
    everyone = [str(x["id"]) for x in (await _call(se, admin, "GET", "/crm/statuses/deal")).json()]
    moved = [ids["proposal"], *[i for i in everyone if i != ids["proposal"]]]
    assert (await _call(se, admin, "PUT", "/crm/statuses/deal/order",
                        {"ids": moved})).status_code == 200
    assert await _names(se, "Sales pipeline") == ["Proposal", "Qualify", "Won", "Lost"]
    want = [ids["won"], ids["qualify"], ids["proposal"], ids["lost"]]
    r = await _order(se, ids["pipeline"], want)
    assert r.status_code == 200, r.text
    assert await _names(se, "Sales pipeline") == ["Won", "Qualify", "Proposal", "Lost"]
    # The stages of the other pipeline alone keep their slot in the lanes.
    lanes = [x["name"] for x in (await _call(se, admin, "GET", "/crm/statuses/deal")).json()]
    assert [n for n in lanes if n in ("Won", "Qualify", "Proposal", "Lost")] == [
        "Won", "Qualify", "Proposal", "Lost"]
    assert await _names(se, "Renewals") == ["Proposal", "Qualify", "Signed off", "Gone"]
    row = next(x for x in _rows(se, se.org_a)
               if (x.area, x.action) == ("pipeline_stage", "change"))
    undo = await _undo_of(se, admin, row)
    assert undo.status_code == 200, undo.text
    assert await _names(se, "Sales pipeline") == ["Proposal", "Qualify", "Won", "Lost"]


async def test_two_admins_never_overwrite_each_other(se) -> None:
    """``seen`` is the order that the second admin saw. Mutation: drop the
    ``seen`` check, or the set check -> red."""
    ids, second = await _second(se)
    old = [s["id"] for s in second["stages"]]
    first = [old[1], old[0], *old[2:]]
    assert (await _order(se, second["id"], first, old)).status_code == 200
    late = await _order(se, second["id"], [old[0], old[2], old[1], old[3]], old)
    assert late.status_code == 409 and _code(late) == "stages_changed", late.text
    for bad in (old[:3], [*old, ids["won"]]):
        r = await _order(se, second["id"], bad)
        assert r.status_code == 409 and _code(r) == "stages_changed", r.text
    twice = await _order(se, second["id"], [old[0], *old])
    assert twice.status_code == 422, twice.text
    assert await _names(se, "Renewals") == ["Qualify", "Proposal", "Signed off", "Gone"]


async def test_two_orders_at_one_moment_take_turns(se) -> None:
    """Both send the order that they saw, so exactly one wins."""
    _, second = await _second(se)
    old = [s["id"] for s in second["stages"]]
    got = await asyncio.wait_for(asyncio.gather(
        _order(se, second["id"], [old[1], old[0], *old[2:]], old),
        _order(se, second["id"], [old[2], old[0], old[1], old[3]], old)), timeout=60)
    assert sorted(r.status_code for r in got) == [200, 409]


async def test_an_order_undo_refuses_after_a_later_change(se) -> None:
    _, second = await _second(se)
    admin = _admin(se.org_a)
    old = [s["id"] for s in second["stages"]]
    await _order(se, second["id"], [old[1], old[0], *old[2:]])
    row = next(x for x in _rows(se, se.org_a)
               if (x.area, x.action) == ("pipeline_stage", "change"))
    await _order(se, second["id"], [old[2], old[0], old[1], old[3]])
    undo = await _undo_of(se, admin, row)
    assert undo.status_code == 409 and _code(undo) == "changed_since", undo.text


async def test_a_fed_pipeline_starts_at_its_own_first_open_stage(se) -> None:
    """The order decides where a converted lead's deal starts."""
    ids, second = await _second(se)
    lost, won = _ids(second, "Gone", "Signed off")
    r = await _order(se, second["id"], [lost, ids["qualify"], ids["proposal"], won])
    assert r.status_code == 200, r.text
    first = next(s for s in r.json()["stages"] if s["type"] in ("open", "ongoing"))
    assert first["id"] == ids["qualify"]


# ── Who ─────────────────────────────────────────────────────────────────────


async def test_a_member_a_mirror_and_a_second_org_change_nothing(se) -> None:
    """Mutation: drop ``ADMIN_ONLY`` of the order route -> red."""
    ids, second = await _second(se)
    old = [s["id"] for s in second["stages"]]
    body = {"ids": list(reversed(old))}
    writes = [("PUT", _path(second["id"], "/order"), body),
              ("POST", _path(second["id"]), {"name": "Visit"}),
              ("DELETE", _path(second["id"], f"/{ids['qualify']}"), None)]
    # The CRM is open to each member, so only the admin floor answers 403.
    _settings(se, se.org_a, "native", access="everyone")
    before = len(_rows(se, se.org_a))
    for user, want in ((_member(se.org_a), 403), (_admin(se.org_b, "b@b.test"), 404)):
        for method, path, send in writes:
            r = await _call(se, user, method, path, send)
            assert r.status_code == want, (method, path, r.text)
    _settings(se, se.org_a, "mirror")
    for method, path, send in writes:
        r = await _call(se, _admin(se.org_a), method, path, send)
        assert r.status_code == 409 and _code(r) == "mirror_mode_settings", (method, path, r.text)
    assert len(_rows(se, se.org_a)) == before
    _settings(se, se.org_a, "native")
    assert await _names(se, "Renewals") == ["Proposal", "Qualify", "Signed off", "Gone"]


async def test_the_chat_write_logs_via_chat(se) -> None:
    _, second = await _second(se)
    old = [s["id"] for s in second["stages"]]
    r = await _call(se, _admin(se.org_a), "PUT", _path(second["id"], "/order"),
                    {"ids": [old[1], old[0], *old[2:]]},
                    headers={"Authorization": f"Bearer {TOKEN}", "X-Actor-Via": STAMP})
    assert r.status_code == 200, r.text
    row = next(x for x in _rows(se, se.org_a)
               if (x.area, x.action) == ("pipeline_stage", "change"))
    assert row.via == "chat"
