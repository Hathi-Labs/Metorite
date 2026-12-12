"""R8 — the funnel and the journey of a Mirror org (CRX rung 7b, task 6189).

Spec: ``project-docs/specs/crm_complete.md`` §13, "7b". Code: the one gate
``core.refuse_unread_moves`` (with ``core.mirror_moves_since``), and its three
readers: ``funnel.py``, ``flow.py`` (through ``funnel._open``) and ``journey.py``.
``GET /crm/mode`` and the chat tool ``crm_funnel`` follow it. The cohorts (5d) stay
Native: a Mirror record has no entry date, so it is in no month, and the cohorts
route keeps its 409.

Against a REAL Postgres, through the real ``/crm`` router, as the role with no
BYPASSRLS, with two organizations. The seed is the one of
``test_crm_funnel_v2_r8.py``: day *n* is *n* October 2026 at noon, and today is
day 30.

The acceptance of 7b, one test each:

* a Native org gets byte-equal answers: each read, with the new gate and with
  the gate of before, and with the flag on and off;
* the sum of the steps equals the records of the board;
* the chat tool ``crm_funnel`` gives the same numbers as the route;
* a Mirror org off the flag, or with fewer than 10 moves, keeps the 409 of before.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit._crm_agent_fakes import fake_gateway, load_agent_module
from tests.unit.test_crm_flow_r8 import flow_of
from tests.unit.test_crm_forms_r8 import _set_mode
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    TODAY,
    check_sums,
    day,
    dropped,
    reached,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: Each read of the stage moves, with an input that it takes, and its 409 code.
_FUNNEL = "mirror_mode_funnel"
_READS: dict[str, tuple[dict[str, Any], str]] = {
    "/reports/funnel/v2": ({}, _FUNNEL),
    "/reports/funnel/v2/dropped": ({"step": "entry"}, _FUNNEL),
    "/reports/flow": ({}, _FUNNEL),
    "/reports/cumulative": ({}, _FUNNEL),
    "/reports/cohorts": ({"pipeline": ""}, "mirror_mode_cohorts"),
    "/reports/sources": ({"pipeline": ""}, "mirror_mode_cohorts"),
}


def _flags(monkeypatch: pytest.MonkeyPatch, journey: str) -> None:
    for flag in ("crm_flow_orgs", "crm_cohorts_orgs", "crm_journey_strip_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_mirror_journey_orgs", journey, raising=False)


@pytest.fixture
async def m(w, monkeypatch):  # noqa: F811 — a fixture
    """The funnel world: "Machines" (Meet, Quote, Trial) in org A. Each read is
    on, and ``CRM_MIRROR_JOURNEY_ORGS`` names org A. Today is day 30."""
    from gateway.routes.crm import flow

    monkeypatch.setattr(flow, "now", lambda: day(TODAY))
    _flags(monkeypatch, w.a)
    return w


def mirrored(world: Any, kind: str, name: str, path: str, pipeline: str | None = None,
             org: str | None = None, **more: Any) -> str:
    """A record that the Zoho mirror holds, with the moves that the sync saw:
    no ``entered`` row, and each move with the origin ``mirror``."""
    org = org or world.a
    found = world.record(kind, name, path, pipeline, log="none", imported=True, org=org, **more)
    walk = [s.rsplit(" ", 1) for s in path.split(" > ")]
    for (before, _d), (after, at) in pairwise(walk):
        world.row(kind, found, after, float(at), from_=before, pipeline=pipeline,
              origin="mirror", org=org, to_id=world.stage_id(after, kind, org),
              from_id=world.stage_id(before, kind, org))
    return found


def seed_machines(world: Any) -> dict[str, str]:
    """Seven Zoho deals with 11 moves. D1 has none, so it is an estimate."""
    deals = {
        "D1": "Meet 1",
        "D2": "Meet 1 > Quote 3",
        "D3": "Meet 1 > Quote 2 > Trial 4 > Won 6",
        "D4": "Meet 1 > Lost 5",
        "D5": "Meet 1 > Quote 2 > Trial 3",
        "D6": "Meet 2 > Quote 3 > Won 5",
        "D7": "Meet 1 > Quote 4 > Lost 7",
    }
    reasons = {"D4": "Price"}
    return {name: mirrored(world, "deal", name, path, world.machines, reason=reasons.get(name))
            for name, path in deals.items()}


def moves(world: Any, org: str | None = None) -> int:
    return int(world.one(
        "SELECT count(*) FROM crm_status_changes WHERE organization_id = CAST(:o AS uuid) "
        "AND event = 'move' AND origin = 'mirror'", o=org or world.a))


def drop_one_move(world: Any, org: str | None = None) -> None:
    world.one("DELETE FROM crm_status_changes WHERE id = (SELECT id FROM crm_status_changes "
          "WHERE organization_id = CAST(:o AS uuid) AND event = 'move' "
          "ORDER BY changed_at DESC, id DESC LIMIT 1)", o=org or world.a)


async def ask(world: Any, path: str, pipeline: str, **more: Any) -> Any:
    base, _code = _READS.get(path, ({}, ""))
    return await world.get(path, **{"pipeline": pipeline, **base, **more})


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_mirror_funnel_r8.py" in r8_lists.must_run()


# ── A Mirror org reads ──────────────────────────────────────────────────────


async def test_a_mirror_org_reads_its_funnel_by_the_rules_of_4c(m) -> None:
    """The hand count. Rules 3, 4 and 5 of ``funnel.py`` hold for the moves of the
    sync, and ``moves_from`` says the day of the first move."""
    seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    assert moves(m) == 11

    body = await m.funnel(m.machines)

    assert [s["label"] for s in body["steps"]] == ["Entered", "Meet", "Quote", "Trial", "Won"]
    # D6 skipped Trial, so it passed it (rule 3).
    assert reached(body) == {"Entered": 7, "Meet": 7, "Quote": 5, "Trial": 3, "Won": 2}
    # Lost, open, idle. The last sign of life of each open deal is older than 14 days.
    assert dropped(body) == {"Meet": (1, 1, 1), "Quote": (1, 1, 1), "Trial": (0, 1, 1)}
    # D1 has no move, so it is the one estimate (rule 5). A mirror writes no
    # `entered` row, and an imported record has no entry date (rule 1).
    assert (body["entered"], body["won"], body["estimated"], body["undated"]) == (7, 2, 1, 7)
    # The first move is the one of D3 and D5 on day 2, at noon UTC. A Mirror org
    # with no source profile has the zone UTC.
    assert (body["moves_from"], body["zone"]) == ("2026-10-02", "UTC")
    await m.check_every_list(m.machines, body)


async def test_a_window_leaves_each_mirror_record_out_and_says_so(m) -> None:
    """Rule 1 holds for a Mirror org: a mirror writes no ``entered`` row, so each
    record is undated, and a window leaves it out. The screen opens at "All time"
    for that reason, and its footnote words ``undated`` with the dates."""
    seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    body = await m.funnel(m.machines, from_="2026-10-01", to="2026-10-30")
    assert (body["entered"], body["won"], body["undated"]) == (0, 0, 7)
    assert (body["date_from"], body["date_to"]) == ("2026-10-01", "2026-10-30")
    assert body["moves_from"] == "2026-10-02"
    assert all(s["reached"] == 0 for s in body["steps"])


async def test_moves_from_is_the_first_move_of_the_sync(m) -> None:
    """One old Zoho history row of one deal counts for the gate of 10 moves, and
    never moves the day of the line."""
    ids = seed_machines(m)
    for _ in range(2):
        drop_one_move(m)
    assert moves(m) == 9
    m.row("deal", ids["D2"], "Quote", -2000, from_="Meet", pipeline=m.machines,
          origin="zoho_history", to_id=m.stage_id("Quote"), from_id=m.stage_id("Meet"))
    _set_mode(m.p, m.a, "mirror")
    body = await m.funnel(m.machines)
    assert body["moves_from"] == "2026-10-02"
    # Only the history: its first move is the day of the line.
    m.one("DELETE FROM crm_status_changes WHERE organization_id = CAST(:o AS uuid) "
          "AND origin = 'mirror'", o=m.a)
    for n in range(10):
        m.row("deal", ids["D1"], "Quote", 3 + n, from_="Meet", pipeline=m.machines,
              origin="zoho_history", to_id=m.stage_id("Quote"), from_id=m.stage_id("Meet"))
    assert (await m.funnel(m.machines))["moves_from"] == day(-2000).date().isoformat()


async def test_the_sum_of_the_steps_equals_the_records_of_the_board(m) -> None:
    seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    body = await m.funnel(m.machines)
    board = await m.get("/pipeline", pipeline_id=m.machines)
    assert board.status_code == 200, board.text
    on_board = sum(lane["count"] for lane in board.json()["lanes"])
    stops = sum(s["drop"]["records"] for s in body["steps"][:-1])
    assert on_board == body["entered"] == body["won"] + stops == 7


async def test_the_chain_starts_at_the_zoho_lead_statuses(m) -> None:
    """A Mirror org has no lead pipeline. Its leads are on the default list, and
    the chain goes on into the default deal pipeline."""
    sales = m.sales()
    stage = m.one("SELECT s.name FROM crm_deal_statuses s JOIN crm_pipeline_stages ps "
                  "ON ps.status_id = s.id WHERE ps.pipeline_id = CAST(:p AS uuid) "
                  "AND s.type IN ('open', 'ongoing') ORDER BY s.position LIMIT 1", p=sales)
    lead_ids = [mirrored(m, "lead", f"L{n}", "Enquiry 1 > Called 2 > Qualified 3")
                for n in range(4)]
    mirrored(m, "lead", "L4", "Enquiry 1 > Lost 2")
    for n, lead in enumerate(lead_ids[:2]):
        mirrored(m, "deal", f"X{n}", f"{stage} 4 > Won 6", sales, lead=lead)
    _set_mode(m.p, m.a, "mirror")
    assert moves(m) >= 10

    body = await m.funnel("leads", chain=True)

    assert body["pipeline"]["id"] is None and body["feeds"]["id"] == sales
    labels = [s["label"] for s in body["steps"]]
    # The lead statuses of the org, in the order of the board, then the deal stages.
    assert labels[0] == "Entered" and labels[-1] == "Won"
    assert labels.index("Enquiry") < labels.index("Called") < labels.index("Deal created")
    assert [s["half"] for s in body["steps"]][labels.index("Deal created")] == "deal"
    got = reached(body)
    assert (got["Entered"], got["Called"], got["Deal created"], got["Won"]) == (5, 4, 2, 2)


async def test_the_flow_and_the_journey_read_too_and_the_cohorts_stay_native(m) -> None:
    ids = seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    flow = await flow_of(m, m.machines)
    assert flow["entered"] == 7
    res = await ask(m, "/reports/cumulative", m.machines)
    assert res.status_code == 200, res.text
    # The cohorts keep the 409 of before, until a Mirror record has an entry date.
    for path in ("/reports/cohorts", "/reports/sources"):
        res = await ask(m, path, m.machines)
        assert res.status_code == 409, (path, res.text)
        assert res.json()["detail"]["code"] == "mirror_mode_cohorts"
    journey = await m.get(f"/deals/{ids['D3']}/journey")
    assert journey.status_code == 200, journey.text
    # A move that the sync saw is an estimate of its time (7a).
    assert [(i["stage"], i["basis"]) for i in journey.json()["items"]
            if i["kind"] == "stage"][1:] == [
        ("Quote", "estimated"), ("Trial", "estimated"), ("Closed Won", "estimated")]
    mode = (await m.get("/mode")).json()
    assert {k: mode.get(k) for k in ("mode", "funnel", "flow", "cohorts", "journey")} == {
        "mode": "mirror", "funnel": True, "flow": True, "cohorts": None, "journey": True}
    assert "cohorts" not in mode


async def test_the_chat_tool_gives_the_numbers_of_the_route(m, monkeypatch) -> None:
    seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    route = await m.funnel(m.machines)
    answers = {
        "/crm/mode": (await m.get("/mode")).json(),
        "/crm/pipelines": (await m.get("/pipelines")).json(),
        "/crm/pipelines?lead": (await m.get("/pipelines", kind="lead")).json(),
    }
    sent: list[dict[str, Any]] = []

    def responder(call: dict[str, Any]) -> Any:
        assert call["method"] == "GET"
        if call["path"] == "/crm/reports/funnel/v2":
            sent.append(call["params"])
            return route
        if call["path"] == "/crm/pipelines" and call["params"].get("kind") == "lead":
            return answers["/crm/pipelines?lead"]
        return answers[call["path"]]

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
    agent = load_agent_module("crm_mirror_funnel_tool")
    fake_gateway(agent, monkeypatch, responder, user=f"admin.{m.a[:8]}@funnel-r8.test")
    out = await agent.crm_funnel("Machines")

    assert sent == [{"pipeline": m.machines}]
    assert f"{route['entered']} records entered, and {route['won']} reached Won." in out
    for s in route["steps"]:
        assert f"- «{s['label']}»: {s['reached']} reached" in out, s["label"]
    assert "The moves of this CRM count from 2026-10-02." in out
    assert "copy of Zoho" not in out


# ── A Mirror org that may not read keeps the 409 ────────────────────────────


async def _refused(m: Any, code_of: dict[str, str] | None = None) -> None:
    for path, (_base, code) in _READS.items():
        res = await ask(m, path, m.machines)
        assert res.status_code == 409, (path, res.text)
        assert res.json()["detail"]["code"] == (code_of or {}).get(path, code), path
    deal = m.one("SELECT id FROM crm_deals WHERE organization_id = CAST(:o AS uuid) LIMIT 1",
                 o=m.a)
    res = await m.get(f"/deals/{deal}/journey")
    assert res.status_code == 409 and res.json()["detail"]["code"] == "mirror_mode_journey"
    mode = (await m.get("/mode")).json()
    assert not {"funnel", "flow", "cohorts", "journey"} & set(mode), mode


async def test_off_the_flag_a_mirror_org_keeps_the_409(m, monkeypatch) -> None:
    seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    for journey in ("", m.b):
        _flags(monkeypatch, journey)
        await _refused(m)


async def test_with_fewer_than_10_moves_a_mirror_org_keeps_the_409(m) -> None:
    seed_machines(m)
    _set_mode(m.p, m.a, "mirror")
    drop_one_move(m)
    assert moves(m) == 10
    assert (await m.funnel(m.machines))["entered"] == 7
    drop_one_move(m)
    assert moves(m) == 9
    await _refused(m)


async def test_the_moves_of_another_org_never_count(m, monkeypatch) -> None:
    """Org B holds 11 moves, and org A 9. Both are on the flag."""
    _flags(monkeypatch, f"{m.a},{m.b}")
    m.stage("Meet", 101, org=m.b)
    m.stage("Quote", 102, org=m.b)
    for n in range(11):
        mirrored(m, "deal", f"B{n}", "Meet 1 > Quote 2", org=m.b)
    seed_machines(m)
    drop_one_move(m)
    drop_one_move(m)
    for org in (m.a, m.b):
        _set_mode(m.p, org, "mirror")
    assert (moves(m), moves(m, m.b)) == (9, 11)
    await _refused(m)


# ── A Native org gets the answers of before, byte for byte ──────────────────


async def test_a_native_org_gets_byte_equal_answers(m, monkeypatch) -> None:
    """Each read of a Native org, with the gate of before and with the new one,
    with the flag off and on. Mirror rows in its log change nothing either."""
    from gateway.routes.crm import funnel, journey
    from gateway.routes.crm.core import refuse_in_mirror_mode

    lead = m.lead("L1", "Enquiry 1 > Called 2 > Won 3", m.website)
    m.deal("X1", "Meet 3 > Quote 4 > Won 9", m.machines, lead=lead)
    m.deal("X2", "Meet 2 > Lost 5", m.machines, reason="Price")
    m.deal("X3", "Meet 2 > Quote 6", m.machines, alive=25)
    seed_machines(m)
    deal = m.one("SELECT id FROM crm_deals WHERE organization_id = CAST(:o AS uuid) "
                 "AND name = 'X1'", o=m.a)
    paths = [(path, {**base, "pipeline": pipe})
             for path, (base, _code) in _READS.items()
             for pipe in (m.machines, m.website)
             if not (path.startswith("/reports/cohorts") or path.startswith("/reports/sources"))
             or pipe == m.website]
    paths += [("/reports/flow/records", {"pipeline": m.machines, "start": "none",
                                         "end": "deal:won"}),
              (f"/deals/{deal}/journey", {}), ("/mode", {})]

    async def every() -> list[tuple[int, bytes]]:
        return [((res := await m.get(path, **params)).status_code, res.content)
                for path, params in paths]

    new = await every()
    assert all(code == 200 for code, _body in new), [
        (p, c, b[:200]) for (p, _a), (c, b) in zip(paths, new, strict=True) if c != 200]
    assert all(b'"moves_from"' not in body for _code, body in new)

    _flags(monkeypatch, "*")
    assert await every() == new

    async def before(db: Any, code: str, message: str) -> None:
        await refuse_in_mirror_mode(db, code, message)

    for module in (funnel, journey):
        monkeypatch.setattr(module, "refuse_unread_moves", before)
    assert await every() == new


async def test_the_answer_of_a_native_org_checks_its_sums(m) -> None:
    """The guard of the hand counts: a Native org with the same seed reads the
    same steps, and has no ``moves_from``."""
    seed_machines(m)
    native = await m.funnel(m.machines)
    _set_mode(m.p, m.a, "mirror")
    mirror = await m.funnel(m.machines)
    check_sums(mirror)
    assert "moves_from" not in native
    assert {**native, "moves_from": mirror["moves_from"]} == mirror
