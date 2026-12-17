"""R8 — the funnel: where do leads and deals drop off (CRX rung 4c, task 6059).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4c. H3, funnel route v2".
Code: ``gateway/routes/crm/funnel.py``. Its module docstring holds the six rules
that this file calls by number.

Against a REAL Postgres, through the real ``/crm`` router, as the role with no
BYPASSRLS, with two organizations.

**How to read a seed.** ``w.deal("D8", "Meet 1 > Quote 2 > Trial 5 > Won 20")``
is a deal that came in at the stage Meet on day 1 and moved to Quote on day 2.
It is in Won now. Day *n* is *n* October 2026 at noon, and today is day 30. So a
person can count each number of the hand-computed tests by eye.

**Two kinds of proof.** The tests with a fixed seed hold one rule each, with the
numbers counted by hand. ``test_the_route_agrees_with_a_model_of_the_rules``
makes many random CRMs, and compares each number of the route with a small model
of the rules in Python. A sum check alone passes with wrong numbers.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import random
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _call, _principal, _set_mode
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

#: What a test writes, in the order of the delete.
_TABLES = (
    "crm_value_group_members", "crm_value_groups",
    "crm_status_changes", "crm_activities", "crm_deals", "crm_leads",
    "crm_lead_pipeline_stages", "crm_pipeline_stages", "crm_pipelines",
    "crm_change_log", "crm_settings", "crm_deal_statuses", "crm_lead_statuses",
    "crm_lost_reasons",
)

_RECORDS = {"lead": "crm_leads", "deal": "crm_deals"}
_STAGES = {"lead": "crm_lead_statuses", "deal": "crm_deal_statuses"}
_MEMBERS = {"lead": "crm_lead_pipeline_stages", "deal": "crm_pipeline_stages"}

#: The words of a seed for the two closing stages of each kind.
_SHORT = {
    "lead": {"Won": "Qualified"}, "deal": {"Won": "Closed Won", "Lost": "Closed Lost"},
}


def day(n: float) -> datetime:
    """Noon of *n* October 2026."""
    return datetime(2026, 10, 1, 12, tzinfo=UTC) + timedelta(days=n - 1)


TODAY = 30


def _admin(org: str) -> Any:
    return _principal(f"admin.{org[:8]}@funnel-r8.test", org, "feature:crm",
                      "admin:access:manage")


# ── The seed ────────────────────────────────────────────────────────────────


class World:
    """One CRM to seed, and the route to ask. Each text of a seed is plain."""

    def __init__(self, p: Any) -> None:
        self.p = p
        self.a, self.b = p.org_a, p.org_b

    # ── the database ──

    def one(self, sql: str, **params: Any) -> Any:
        with self.p.admin_engine.begin() as c:
            found = c.execute(text(sql), params)
            return found.scalar() if found.returns_rows else None

    def stage_id(self, name: str, kind: str = "deal", org: str | None = None) -> str:
        found = self.one(
            f"SELECT id FROM {_STAGES[kind]} WHERE organization_id = CAST(:o AS uuid) "
            "AND name = :n", o=org or self.a, n=_SHORT[kind].get(name, name))
        assert found, f"no {kind} stage {name!r}"
        return str(found)

    def stage(self, name: str, position: int, type_: str = "ongoing", kind: str = "deal",
              org: str | None = None, hidden: bool = False) -> str:
        return str(self.one(
            f"INSERT INTO {_STAGES[kind]} (organization_id, name, position, type, hidden) "
            "VALUES (CAST(:o AS uuid), :n, :p, :t, :h) RETURNING id",
            o=org or self.a, n=name, p=position, t=type_, h=hidden))

    def pipeline(self, name: str, stages: list[str], kind: str = "deal",
                 feeds: str | None = None, org: str | None = None) -> str:
        """A pipeline that lists *stages*, and the two closing ones."""
        org = org or self.a
        found = str(self.one(
            "INSERT INTO crm_pipelines (organization_id, name, position, kind, "
            "feeds_pipeline_id) VALUES (CAST(:o AS uuid), :n, 9, :k, CAST(:f AS uuid)) "
            "RETURNING id", o=org, n=name, k=kind, f=feeds))
        for place, stage in enumerate([*stages, "Won", "Lost"]):
            self.lists(found, stage, place, kind, org)
        return found

    def lists(self, pipeline: str, stage: str, place: int, kind: str = "deal",
              org: str | None = None) -> None:
        self.one(
            f"INSERT INTO {_MEMBERS[kind]} (organization_id, pipeline_id, status_id, position) "
            "VALUES (CAST(:o AS uuid), CAST(:p AS uuid), CAST(:s AS uuid), :place)",
            o=org or self.a, p=pipeline, s=self.stage_id(stage, kind, org), place=place)

    def sales(self) -> str:
        """The default deal pipeline that the change to Native mode makes."""
        return str(self.one(
            "SELECT id FROM crm_pipelines WHERE organization_id = CAST(:o AS uuid) "
            "AND is_default", o=self.a))

    def reason(self, label: str) -> str:
        return str(self.one(
            "SELECT id FROM crm_lost_reasons WHERE organization_id = CAST(:o AS uuid) "
            "AND label = :l", o=self.a, l=label))

    def row(self, kind: str, record: str, to: str | None, at: float, *,
            from_: str | None = None, event: str = "move", pipeline: str | None = None,
            origin: str | None = "live", org: str | None = None,
            to_id: str | None = None, from_id: str | None = None) -> None:
        """One row of the stage log. Give the ids that it holds."""
        self.one(
            "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
            "from_status, to_status, changed_by, changed_at, event, pipeline_id, "
            "from_status_id, to_status_id, origin) VALUES (CAST(:o AS uuid), :k, "
            "CAST(:r AS uuid), :f, :t, 'seed', :at, :e, CAST(:p AS uuid), "
            "CAST(:fi AS uuid), CAST(:ti AS uuid), :origin)",
            o=org or self.a, k=kind, r=record, f=from_, t=to, at=day(at), e=event,
            p=pipeline, fi=from_id, ti=to_id, origin=origin)

    def deal(self, name: str, path: str, pipeline: str | None = None, **more: Any) -> str:
        return self.record("deal", name, path, pipeline, **more)

    def lead(self, name: str, path: str, pipeline: str | None = None, **more: Any) -> str:
        return self.record("lead", name, path, pipeline, **more)

    def record(
        self, kind: str, name: str, path: str, pipeline: str | None = None, *,
        log: str = "full", made: float | None = None, imported: bool = False,
        owner: str | None = None, source: str | None = None, reason: str | None = None,
        lead: str | None = None, alive: float | None = None, org: str | None = None,
    ) -> str:
        """A lead or a deal that walked *path*. It is in the last stage now.

        *log* says which rows the log holds:

        * ``full``: the ``entered`` row and each move, as the journey log does.
        * ``moves``: each move, and no ``entered`` row.
        * ``names``: each move as the log of before 4a wrote it: names, no id.
        * ``backfill``: one ``entered`` row of the backfill, at the last stage.
        * ``none``: no row.

        *alive* is the day of the last note or call on the record."""
        org = org or self.a
        walk = [step.rsplit(" ", 1) for step in path.split(" > ")]
        stages = [_SHORT[kind].get(s, s) for s, _d in walk]
        days = [float(d) for _s, d in walk]
        ids = [self.stage_id(s, kind, org) for s in stages]
        columns = {
            "organization_id": org, "status_id": ids[-1], "pipeline_id": pipeline,
            "owner_email": owner, "created_at": day(made if made is not None else days[0]),
            "last_activity_at": day(alive) if alive is not None else None,
            "ext_source": "zoho" if imported else None,
            "ext_id": uuid.uuid4().hex if imported else None,
            "lost_reason_id": self.reason(reason) if reason else None,
            "lead_name" if kind == "lead" else "name": name,
        }
        columns |= {"lead_source": source} if kind == "lead" else {"lead_id": lead}
        uuids = {"organization_id", "status_id", "pipeline_id", "lost_reason_id", "lead_id"}
        found = str(self.one(
            f"INSERT INTO {_RECORDS[kind]} ({', '.join(columns)}) VALUES ("
            + ", ".join(f"CAST(:{c} AS uuid)" if c in uuids else f":{c}" for c in columns)
            + ") RETURNING id", **columns))
        named = log == "names"
        home = None if named else pipeline
        origin = None if named else "live"
        if log == "full":
            self.row(kind, found, stages[0], days[0], event="entered", pipeline=home,
                     to_id=ids[0], org=org)
        if log == "backfill":
            self.row(kind, found, stages[-1], days[0], event="entered", pipeline=home,
                     to_id=ids[-1], origin="backfill_current", org=org)
        if log in ("full", "moves", "names"):
            for i in range(1, len(stages)):
                self.row(kind, found, stages[i], days[i], from_=stages[i - 1],
                         pipeline=home, origin=origin, org=org,
                         to_id=None if named else ids[i],
                         from_id=None if named else ids[i - 1])
        return found

    # ── the route ──

    async def get(self, path: str, user: Any = None, **ask: Any) -> Any:
        query = urlencode({k.rstrip("_"): str(v).lower() if isinstance(v, bool) else v
                           for k, v in ask.items()})
        return await _call(self.p, user or _admin(self.a), "GET",
                           path + (f"?{query}" if query else ""))

    async def funnel(self, pipeline: str, **ask: Any) -> dict[str, Any]:
        """The answer, with the sums of rule 4 checked on every one."""
        res = await self.get("/reports/funnel/v2", pipeline=pipeline, **ask)
        assert res.status_code == 200, res.text
        body = res.json()
        check_sums(body)
        return body

    async def dropped(self, pipeline: str, step: str, **ask: Any) -> dict[str, Any]:
        res = await self.get("/reports/funnel/v2/dropped", pipeline=pipeline, step=step, **ask)
        assert res.status_code == 200, res.text
        return res.json()

    async def check_every_list(self, pipeline: str, body: dict[str, Any], **ask: Any) -> None:
        """Rule 4: the list of each drop holds the records that its count counted."""
        for step in body["steps"][:-1]:
            page = await self.dropped(pipeline, step["key"], **ask)
            rows, drop = page["rows"], step["drop"]
            assert page["total"] == drop["records"], step["label"]
            assert len(rows) == min(drop["records"], 50), step["label"]
            assert len({r["id"] for r in rows}) == len(rows)
            if page["total"] <= 50:
                assert sum(r["state"] == "lost" for r in rows) == drop["lost"]
                assert sum(r["state"] == "open" for r in rows) == drop["open"]
                assert sum(r["idle"] for r in rows) == drop["idle"]
                assert sum(r["estimated"] for r in rows) == drop["estimated"]
                for reason in drop["reasons"]:
                    assert reason["records"] == sum(
                        r["lost_reason"] == reason["label"] for r in rows)


def check_sums(body: dict[str, Any]) -> None:
    steps = body["steps"]
    drops = [s["drop"] for s in steps]
    assert drops[-1] is None and all(d is not None for d in drops[:-1])
    assert body["entered"] == steps[0]["reached"]
    assert body["won"] == steps[-1]["reached"]
    assert body["entered"] == body["won"] + sum(d["records"] for d in drops[:-1])
    for here, after in pairwise(steps):
        assert here["reached"] >= after["reached"], "the funnel narrows"
        drop = here["drop"]
        assert drop["records"] == here["reached"] - after["reached"]
        assert drop["records"] == drop["lost"] + drop["open"]
        assert drop["lost"] == sum(r["records"] for r in drop["reasons"])
        assert drop["idle"] <= drop["open"] and drop["estimated"] <= drop["records"]


def reached(body: dict[str, Any]) -> dict[str, int]:
    return {s["label"]: s["reached"] for s in body["steps"]}


def dropped(body: dict[str, Any]) -> dict[str, tuple[int, int, int]]:
    """Each step with a drop → its lost, its open and its idle records."""
    return {s["label"]: (d["lost"], d["open"], d["idle"])
            for s in body["steps"] if (d := s["drop"]) and d["records"]}


def step(body: dict[str, Any], label: str) -> dict[str, Any]:
    return next(s for s in body["steps"] if s["label"] == label)


@pytest.fixture
async def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    """Two Native CRMs with the flag on. In A: the deal pipeline "Machines" with
    Meet, Quote and Trial. The lead pipeline "Website" with Enquiry and Called
    feeds it. Today is day 30."""
    from gateway.routes.crm import funnel

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_funnel_orgs", "*", raising=False)
    monkeypatch.setattr(funnel, "now", lambda: day(TODAY))
    for org in (promoted.org_a, promoted.org_b):
        res = await _call(promoted, _admin(org), "PATCH", "/settings", {"mode": "native"})
        assert res.status_code == 200, res.text
    world = World(promoted)
    # After the position of Closed Won, which is 50. Won is still the last step.
    for place, name in enumerate(("Meet", "Quote", "Trial")):
        world.stage(name, 101 + place)
    for place, name in enumerate(("Enquiry", "Called")):
        world.stage(name, 101 + place, kind="lead")
    world.machines = world.pipeline("Machines", ["Meet", "Quote", "Trial"])
    world.website = world.pipeline("Website", ["Enquiry", "Called"], "lead", world.machines)
    yield world
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in _TABLES:
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_funnel_v2_r8.py" in r8_lists.must_run()


# ── The two hand counts ─────────────────────────────────────────────────────


async def test_a_three_stage_pipeline_matches_the_hand_count(w) -> None:
    """Rules 1, 2, 3, 4 and 6."""
    w.deal("D1", "Meet 1", w.machines)
    w.deal("D2", "Meet 1", w.machines, alive=25)
    w.deal("D3", "Meet 1 > Lost 5", w.machines, reason="Price")
    w.deal("D4", "Meet 1 > Quote 3", w.machines)
    w.deal("D5", "Meet 2 > Quote 4 > Lost 8", w.machines, reason="Price")
    w.deal("D6", "Meet 2 > Quote 4 > Lost 9", w.machines)
    w.deal("D7", "Meet 1 > Quote 2 > Trial 6", w.machines)
    w.deal("D8", "Meet 1 > Quote 2 > Trial 5 > Won 20", w.machines)
    w.deal("D9", "Meet 1 > Trial 4 > Won 10", w.machines)
    w.deal("D10", "Meet 3 > Quote 5 > Meet 17", w.machines)

    body = await w.funnel(w.machines)

    assert [s["label"] for s in body["steps"]] == ["Entered", "Meet", "Quote", "Trial", "Won"]
    assert [s["kind"] for s in body["steps"]] == ["entry", "stage", "stage", "stage", "won"]
    assert reached(body) == {"Entered": 10, "Meet": 10, "Quote": 7, "Trial": 3, "Won": 2}
    # Lost, open, idle. D2 had a call on day 25, and D10 moved on day 17.
    assert dropped(body) == {"Meet": (1, 2, 1), "Quote": (2, 2, 1), "Trial": (0, 1, 1)}
    assert step(body, "Quote")["drop"]["reasons"] == [
        {"label": "Price", "records": 1, "attributed": True},
        {"label": "Not recorded", "records": 1, "attributed": False},
    ]
    assert [s["percent_of_previous"] for s in body["steps"]] == [None, 100.0, 70.0, 42.9, 66.7]
    assert [s["percent_of_start"] for s in body["steps"]] == [100.0, 100.0, 70.0, 30.0, 20.0]
    # Meet to Quote took 2, 2, 2, 1, 1 and 2 days. D9 never was in Quote, so it
    # gives no sample. Two deals are too few for the last two steps.
    assert [s["median_days"] for s in body["steps"]] == [None, 0.0, 2.0, None, None]
    assert [s["median_samples"] for s in body["steps"]] == [0, 10, 6, 2, 2]
    assert (body["entered"], body["won"], body["estimated"], body["undated"]) == (10, 2, 0, 0)
    assert body["unmatched"] == {"records": 0, "stages": []}
    assert body["pipeline"] == {"id": w.machines, "name": "Machines", "kind": "deal"}
    assert body["feeds"] is None
    await w.check_every_list(w.machines, body)

    # Rule 4: the records behind one drop. Open first, the longest idle first.
    page = await w.dropped(w.machines, step(body, "Quote")["key"])
    assert (page["step"], page["label"], page["total"], page["page"], page["page_size"]) == (
        w.stage_id("Quote"), "Quote", 4, 1, 50)
    assert [(r["name"], r["state"], r["stage"], r["lost_reason"], r["idle_days"], r["idle"])
            for r in page["rows"]] == [
        ("D4", "open", "Quote", None, 27, True),
        ("D10", "open", "Meet", None, 13, False),
        ("D5", "lost", "Closed Lost", "Price", 22, False),
        ("D6", "lost", "Closed Lost", "Not recorded", 21, False),
    ]
    assert page["rows"][0]["kind"] == "deal" and page["rows"][0]["deal_id"] is None


async def test_a_chain_of_leads_and_deals_matches_the_hand_count(w) -> None:
    """Rules 2, 3 and 4 across the lead pipeline and the deal pipeline it feeds."""
    w.lead("L1", "Enquiry 1", w.website)
    w.lead("L2", "Enquiry 1 > Lost 4", w.website, reason="No budget")
    w.lead("L3", "Enquiry 1 > Called 2", w.website)
    w.lead("L4", "Enquiry 1 > Called 2 > Lost 6", w.website, reason="Price")
    # L5 is qualified, and it has no deal.
    w.lead("L5", "Enquiry 1 > Called 3 > Won 5", w.website)
    l6 = w.lead("L6", "Enquiry 1 > Called 2 > Won 5", w.website, owner="Asha@x.test")
    w.deal("X6", "Meet 5", w.machines, lead=l6, alive=28)
    l7 = w.lead("L7", "Enquiry 2 > Won 4", w.website)
    w.deal("X7", "Meet 4 > Quote 6 > Lost 9", w.machines, lead=l7, reason="Price")
    # L8 has two deals, and it counts once, by the one that was won.
    l8 = w.lead("L8", "Enquiry 1 > Called 2 > Won 3", w.website)
    w.deal("X8", "Meet 3 > Quote 5 > Trial 7 > Won 12", w.machines, lead=l8)
    w.deal("X8 again", "Meet 4", w.machines, lead=l8)
    # These two are not in this funnel.
    w.deal("A deal with no lead", "Meet 1 > Won 2", w.machines)
    w.lead("A lead of the default list", "Enquiry 1")

    body = await w.funnel(w.website, chain=True)

    assert [(s["label"], s["half"]) for s in body["steps"]] == [
        ("Entered", "lead"), ("Enquiry", "lead"), ("Called", "lead"),
        ("Deal created", "deal"), ("Meet", "deal"), ("Quote", "deal"), ("Trial", "deal"),
        ("Won", "deal"),
    ]
    assert reached(body) == {
        "Entered": 8, "Enquiry": 8, "Called": 6, "Deal created": 3, "Meet": 3, "Quote": 2,
        "Trial": 1, "Won": 1,
    }
    # X6 had a call on day 28. L5 is open: it is qualified, with no deal.
    assert dropped(body) == {
        "Enquiry": (1, 1, 1), "Called": (1, 2, 2), "Meet": (0, 1, 0), "Quote": (1, 0, 0)}
    # The worked example of the spec (crm_complete.md 4c) shows these numbers.
    assert [(s["percent_of_previous"], s["percent_of_start"]) for s in body["steps"]] == [
        (None, 100.0), (100.0, 100.0), (75.0, 75.0), (50.0, 37.5), (100.0, 37.5),
        (66.7, 25.0), (50.0, 12.5), (100.0, 12.5)]
    assert [(s["median_days"], s["median_samples"]) for s in body["steps"]] == [
        (None, 0), (0.0, 8), (1.0, 5), (None, 2), (None, 3), (None, 2), (None, 1), (None, 1)]
    assert body["pipeline"]["id"] == w.website
    assert body["feeds"] == {"id": w.machines, "name": "Machines", "kind": "deal"}
    assert (body["deals_elsewhere"], body["unmatched"]["records"]) == (0, 0)
    await w.check_every_list(w.website, body, chain=True)

    page = await w.dropped(w.website, w.stage_id("Meet"), chain=True)
    assert page["rows"] == [{
        "id": l6, "kind": "lead", "name": "L6", "owner_email": "Asha@x.test", "stage": "Meet",
        "state": "open", "lost_reason": None, "idle_days": 2, "idle": False,
        "estimated": False, "entered_at": day(1).isoformat(),
        "deal_id": page["rows"][0]["deal_id"], "deal_name": "X6",
    }]
    # Without the chain, the same leads end at the won stage of a lead.
    alone = await w.funnel(w.website)
    assert reached(alone) == {"Entered": 8, "Enquiry": 8, "Called": 6, "Won": 4}


# ── Rule 1: the cohort ──────────────────────────────────────────────────────


async def test_the_window_reads_the_entry_day_and_both_ends_are_inside(w) -> None:
    w.deal("entered on day 5", "Meet 5 > Quote 9", w.machines)
    w.deal("entered on day 10", "Meet 10", w.machines)
    # The row says day 6, and the record was made on day 1. The row wins.
    w.deal("the row wins", "Meet 6", w.machines, made=1)
    # No row. A record of Metorite takes the day that it was made.
    w.deal("made on day 7", "Meet 7", w.machines, log="none")
    # The backfill gave the import its date of birth, day 8.
    w.deal("backfilled", "Meet 8", w.machines, log="backfill", imported=True, made=20)
    for since, until, count in (
        ("2026-10-05", "2026-10-10", 5), ("2026-10-06", "2026-10-09", 3),
        ("2026-10-10", None, 1), (None, "2026-10-05", 1), (None, None, 5),
        ("2026-10-01", "2026-10-04", 0),
    ):
        ask = {"from": since, "to": until}
        body = await w.funnel(w.machines, **{k: v for k, v in ask.items() if v})
        assert (body["entered"], body["undated"]) == (count, 0), ask
        assert (body["date_from"], body["date_to"], body["zone"]) == (since, until, "UTC")


async def test_an_imported_record_with_no_date_is_out_of_every_window(w) -> None:
    w.deal("dated", "Meet 5", w.machines)
    w.deal("imported", "Quote 5", w.machines, log="none", imported=True)
    w.deal("imported, then moved", "Meet 5 > Quote 12", w.machines, log="moves", imported=True)

    inside = await w.funnel(w.machines, **{"from": "2020-01-01", "to": "2030-01-01"})
    assert (inside["entered"], inside["undated"]) == (1, 2)
    every = await w.funnel(w.machines)
    assert (every["entered"], every["undated"]) == (3, 2)
    page = await w.dropped(w.machines, w.stage_id("Quote"))
    assert [(r["name"], r["entered_at"]) for r in page["rows"]] == [
        ("imported", None), ("imported, then moved", None)]


async def test_the_entry_row_of_a_file_import_is_no_date(w) -> None:
    """A record of a spreadsheet gets a live entry row on the import day. The
    strip says "unknown" for it, so the funnel leaves it undated. A row of the
    Zoho history is a true day. Mutation: read ``entered_row`` for each -> red."""
    for name, origin in (("of a file", "live"), ("of Zoho", "zoho_history")):
        deal = w.deal(name, "Meet 5", w.machines)
        w.one("UPDATE crm_deals SET source = 'import' WHERE id = CAST(:d AS uuid)", d=deal)
        w.one("UPDATE crm_status_changes SET origin = :o WHERE entity_id = CAST(:d AS uuid)",
              o=origin, d=deal)
    body = await w.funnel(w.machines, **{"from": "2026-10-01", "to": "2026-10-30"})
    assert (body["entered"], body["undated"]) == (1, 1)
    body = await w.funnel(w.machines)
    assert (body["entered"], body["undated"]) == (2, 1)


async def test_the_day_of_a_file_import_gives_no_median(w) -> None:
    """Five deals of a spreadsheet, each moved 3 days later. No step says
    "3 days". Mutation: drop ``file_day`` from ``seen`` -> red."""
    for n in range(5):
        deal = w.deal(f"D{n}", "Meet 5 > Quote 8", w.machines)
        w.one("UPDATE crm_deals SET source = 'import' WHERE id = CAST(:d AS uuid)", d=deal)
    quote = step(await w.funnel(w.machines), "Quote")
    assert (quote["reached"], quote["median_days"], quote["median_samples"]) == (5, None, 0)


# ── Rule 2: the steps, and the order of the board ───────────────────────────


async def test_the_steps_follow_the_order_of_the_board(w) -> None:
    """Add "Demo" in Settings, and drag it before "Proposal". The pipeline keeps
    it after Closed Lost, and the board shows it before Proposal."""
    admin = _admin(w.a)
    res = await _call(w.p, admin, "POST", "/statuses/deal", {"name": "Demo", "type": "ongoing"})
    assert res.status_code in (200, 201), res.text
    stages = (await _call(w.p, admin, "GET", "/statuses/deal")).json()
    order = [s["id"] for s in stages if s["name"] != "Demo"]
    order.insert(order.index(w.stage_id("Proposal")), w.stage_id("Demo"))
    res = await _call(w.p, admin, "PUT", "/statuses/deal/order", {"ids": order})
    assert res.status_code == 200, res.text
    with w.p.admin_engine.connect() as c:
        listed = [r.name for r in c.execute(text(
            "SELECT s.name FROM crm_pipeline_stages ps JOIN crm_deal_statuses s "
            "ON s.id = ps.status_id WHERE ps.pipeline_id = CAST(:p AS uuid) "
            "ORDER BY ps.position"), {"p": w.sales()})]
    assert listed[-2:] == ["Closed Lost", "Demo"], "the seed of this test"

    w.deal("in Demo", "Qualification 1 > Demo 2", w.sales())
    body = await w.funnel(w.sales())
    assert [s["label"] for s in body["steps"]] == [
        "Entered", "Qualification", "Needs Analysis", "Demo", "Proposal", "Negotiation", "Won"]
    assert reached(body)["Demo"] == 1 and reached(body)["Proposal"] == 0


@pytest.mark.parametrize("editor", [True, False])
async def test_a_second_pipeline_ranks_by_its_own_order_with_the_stage_editor(
    w, monkeypatch, editor: bool,
) -> None:
    """CRM-M3c (task 2042). "Renewals" lists Proposal before Qualification, so a
    deal that came in at Qualification reached Proposal too. The default pipeline
    keeps the order of the lanes. Mutation: rank by the lanes -> red."""
    monkeypatch.setattr(get_settings(), "crm_pipelines_orgs", "*", raising=False)
    monkeypatch.setattr(
        get_settings(), "crm_stage_edit_orgs", w.a if editor else "", raising=False)
    renewals = w.pipeline("Renewals", ["Proposal", "Qualification"])
    w.deal("D1", "Qualification 1", renewals)
    body = await w.funnel(renewals)
    own = ["Proposal", "Qualification"]
    assert [s["label"] for s in body["steps"]] == [
        "Entered", *(own if editor else reversed(own)), "Won"]
    assert reached(body)["Proposal"] == (1 if editor else 0)
    sales = await w.funnel(w.sales())
    assert [s["label"] for s in sales["steps"]] == [
        "Entered", "Qualification", "Needs Analysis", "Proposal", "Negotiation", "Won"]


async def test_the_lead_steps_follow_the_order_of_the_leads_board(w) -> None:
    """The pipeline lists Called before Enquiry, and the board does not read that."""
    w.one("UPDATE crm_lead_pipeline_stages SET position = -1 WHERE status_id = CAST(:s AS uuid)",
          s=w.stage_id("Called", "lead"))
    body = await w.funnel(w.website)
    assert [s["label"] for s in body["steps"]] == ["Entered", "Enquiry", "Called", "Won"]
    # The default list holds each lead stage of the organization, as its board.
    body = await w.funnel("leads")
    assert [s["label"] for s in body["steps"]] == [
        "Entered", "New", "Contacted", "Nurture", "Enquiry", "Called", "Won"]
    assert body["pipeline"] == {"id": None, "name": "Default list", "kind": "lead"}


async def test_a_stage_that_is_not_listed_is_a_step_while_it_holds_a_deal(w) -> None:
    """Its place is the position of the organization, and a filter never moves it."""
    w.stage("Pilot", 102)  # Quote is at 102 too, and "Pilot" comes before "Quote".
    assert "Pilot" not in reached(await w.funnel(w.machines))
    w.deal("held", "Meet 1 > Pilot 2", w.machines, owner="asha@x.test")
    body = await w.funnel(w.machines)
    assert [s["label"] for s in body["steps"]] == [
        "Entered", "Meet", "Pilot", "Quote", "Trial", "Won"]
    assert reached(body)["Pilot"] == 1 and reached(body)["Quote"] == 0
    none = await w.funnel(w.machines, owner="nobody@x.test")
    assert [s["label"] for s in none["steps"]] == [s["label"] for s in body["steps"]]
    assert none["entered"] == 0
    assert {s["percent_of_previous"] for s in none["steps"]} == {None}


async def test_lost_and_on_hold_are_never_a_step(w) -> None:
    """The board shows Parked after Quote. A move into it is no progress, so the
    log says Meet. With no log, the open stages before it are the estimate."""
    w.stage("Parked", 102, "on_hold", kind="lead")
    w.lists(w.website, "Parked", 9, "lead")
    w.one("UPDATE crm_deal_statuses SET position = 104 WHERE id = CAST(:s AS uuid)",
          s=w.stage_id("Trial"))
    w.stage("Parked", 103, "on_hold")
    w.lists(w.machines, "Parked", 9)
    w.deal("parked after Meet", "Meet 1 > Parked 2", w.machines)
    w.deal("parked, no history", "Parked 2", w.machines, log="none")
    w.deal("lost", "Meet 1 > Lost 3", w.machines)
    body = await w.funnel(w.machines)
    assert [s["label"] for s in body["steps"]] == ["Entered", "Meet", "Quote", "Trial", "Won"]
    assert reached(body) == {"Entered": 3, "Meet": 3, "Quote": 1, "Trial": 0, "Won": 0}
    assert dropped(body) == {"Meet": (1, 1, 1), "Quote": (0, 1, 1)}
    assert (body["estimated"], body["unmatched"]["records"]) == (1, 0)
    # The same in the lead half, where a won lead passed every lead step.
    w.lead("parked lead", "Parked 2", w.website, log="none")
    assert reached(await w.funnel(w.website, chain=True))["Called"] == 1


async def test_a_hidden_stage_is_a_step_only_while_it_holds_a_deal(w) -> None:
    w.one("UPDATE crm_deal_statuses SET hidden = true WHERE id = CAST(:s AS uuid)",
          s=w.stage_id("Quote"))
    w.deal("was in Quote", "Meet 1 > Quote 2 > Lost 3", w.machines)
    body = await w.funnel(w.machines)
    assert reached(body) == {"Entered": 1, "Meet": 1, "Trial": 0, "Won": 0}
    assert body["unmatched"]["records"] == 0
    w.deal("is in Quote", "Meet 1 > Quote 2", w.machines)
    assert reached(await w.funnel(w.machines)) == {
        "Entered": 2, "Meet": 2, "Quote": 2, "Trial": 0, "Won": 0}


# ── Rule 3: the furthest step ───────────────────────────────────────────────


@pytest.mark.parametrize(("path", "furthest"), [
    ("Meet 1 > Trial 2", "Trial"),                         # a jump over Quote
    ("Meet 1 > Quote 2 > Trial 3 > Meet 4", "Trial"),      # a move back
    ("Meet 1 > Won 2 > Quote 3", "Won"),                   # won, then opened again
    ("Meet 1 > Won 2 > Lost 3", "Won"),                    # won, then lost
    ("Meet 1 > Lost 2 > Quote 3", "Quote"),                # lost, then opened again
    ("Meet 1 > Quote 2 > Lost 3 > Meet 4", "Quote"),       # lost, then back to Meet
    ("Meet 1 > Lost 2", "Meet"),
])
async def test_the_furthest_step_ever_reached_counts(w, path: str, furthest: str) -> None:
    w.deal("D", path, w.machines)
    for log in ("moves", "names"):
        w.deal(f"D {log}", path, w.machines, log=log)
    body = await w.funnel(w.machines)
    labels = [s["label"] for s in body["steps"]]
    at = labels.index(furthest)
    assert [s["reached"] for s in body["steps"]] == [3] * (at + 1) + [0] * (len(labels) - at - 1)
    last = path.rsplit(" > ", 1)[-1]
    if furthest != "Won":
        # A drop is lost when the record is in Lost NOW, not when it once was.
        assert body["steps"][at]["drop"]["lost"] == (3 if last.startswith("Lost") else 0)
    assert body["estimated"] == 0


# ── Ids first, then names ───────────────────────────────────────────────────


async def test_a_renamed_stage_keeps_its_history(w) -> None:
    """Quote becomes "Offer". Then a NEW stage takes the name "Quote"."""
    old = w.stage_id("Quote")
    w.deal("D1", "Meet 1 > Quote 2 > Lost 3", w.machines)
    w.deal("D2", "Meet 1 > Quote 2", w.machines)
    w.one("UPDATE crm_deal_statuses SET name = 'Offer' WHERE id = CAST(:s AS uuid)", s=old)
    w.stage("Quote", 200)
    w.lists(w.machines, "Quote", 9)
    body = await w.funnel(w.machines)
    assert reached(body) == {
        "Entered": 2, "Meet": 2, "Offer": 2, "Trial": 0, "Quote": 0, "Won": 0}
    assert dropped(body) == {"Offer": (1, 1, 1)}
    assert body["unmatched"] == {"records": 0, "stages": []}


async def test_an_old_row_with_a_name_that_no_stage_has_is_unmatched(w) -> None:
    """The rows of before 4a hold a name only, so a rename orphans them."""
    w.deal("D1", "Meet 1 > Quote 2 > Lost 3", w.machines, log="names")
    w.deal("D2", "Meet 1 > Quote 2 > Trial 3", w.machines, log="names")
    w.deal("D3", "Meet 1", w.machines)
    w.one("UPDATE crm_deal_statuses SET name = 'Offer' WHERE id = CAST(:s AS uuid)",
          s=w.stage_id("Quote"))
    body = await w.funnel(w.machines)
    # D1 counts as far as the log still says: Meet. D2 is in Trial now.
    assert reached(body) == {"Entered": 3, "Meet": 3, "Offer": 1, "Trial": 1, "Won": 0}
    assert body["unmatched"] == {
        "records": 2, "stages": [{"name": "Quote", "records": 2}]}


async def test_a_deleted_stage_is_unmatched_and_never_past_the_end(w) -> None:
    gone = w.stage("Pilot", 300)
    w.lists(w.machines, "Pilot", 9)
    w.deal("D", "Meet 1 > Pilot 2 > Lost 3", w.machines)
    w.one("DELETE FROM crm_deal_statuses WHERE id = CAST(:s AS uuid)", s=gone)
    body = await w.funnel(w.machines)
    assert reached(body) == {"Entered": 1, "Meet": 1, "Quote": 0, "Trial": 0, "Won": 0}
    assert body["unmatched"] == {"records": 1, "stages": [{"name": "Pilot", "records": 1}]}


async def test_an_id_that_names_no_stage_falls_back_to_the_name(w) -> None:
    """Build note B7 of 4a: a merge of two stages deletes one of the two ids."""
    deal = w.deal("D", "Meet 1 > Lost 3", w.machines)
    w.row("deal", deal, "Trial", 2, from_="Meet", pipeline=w.machines,
          to_id=str(uuid.uuid4()), from_id=w.stage_id("Meet"))
    body = await w.funnel(w.machines)
    assert reached(body)["Trial"] == 1 and body["unmatched"]["records"] == 0


async def test_a_stage_of_another_pipeline_is_unmatched(w) -> None:
    w.stage("Fit", 400)
    w.pipeline("Spares", ["Fit"])
    deal = w.deal("D", "Meet 1", w.machines)
    w.row("deal", deal, "Fit", 2, from_="Meet", pipeline=w.machines, to_id=w.stage_id("Fit"),
          from_id=w.stage_id("Meet"))
    body = await w.funnel(w.machines)
    assert reached(body) == {"Entered": 1, "Meet": 1, "Quote": 0, "Trial": 0, "Won": 0}
    assert body["unmatched"] == {"records": 1, "stages": [{"name": "Fit", "records": 1}]}


async def test_a_deal_that_moved_between_pipelines_keeps_no_move_of_the_other_one(w) -> None:
    """Both pipelines list Meet, Quote and Trial. The deal came to Trial in
    Spares, and then it started again at Meet in Machines."""
    spares = w.pipeline("Spares", ["Meet", "Quote", "Trial"])
    deal = w.deal("D", "Meet 5", w.machines, log="none")
    w.row("deal", deal, "Meet", 1, event="entered", pipeline=spares, to_id=w.stage_id("Meet"))
    w.row("deal", deal, "Trial", 2, from_="Meet", pipeline=spares,
          to_id=w.stage_id("Trial"), from_id=w.stage_id("Meet"))
    w.row("deal", deal, "Meet", 5, from_="Trial", pipeline=w.machines,
          to_id=w.stage_id("Meet"), from_id=w.stage_id("Trial"))
    body = await w.funnel(w.machines)
    assert reached(body) == {"Entered": 1, "Meet": 1, "Quote": 0, "Trial": 0, "Won": 0}
    # An estimate: a change of the pipeline alone leaves this same log.
    assert (body["estimated"], body["unmatched"]["records"]) == (1, 0)
    # The entry is the day that the deal came in, in the pipeline it came in at.
    assert (await w.funnel(w.machines, to="2026-10-01"))["entered"] == 1
    assert (await w.funnel(spares))["entered"] == 0
    # With no move in Machines, the stage it is in now is all that is known.
    w.one("DELETE FROM crm_status_changes WHERE pipeline_id = CAST(:p AS uuid)", p=w.machines)
    body = await w.funnel(w.machines)
    assert reached(body)["Quote"] == 0 and body["estimated"] == 1


async def test_a_change_of_the_pipeline_alone_makes_an_estimate(w) -> None:
    """That change writes no row, so no row says when the deal came to Trial in
    Machines. It must not read as a recorded drop at the entry."""
    spares = w.pipeline("Spares", ["Meet", "Quote", "Trial"])
    trial, lost = w.stage_id("Trial"), w.stage_id("Lost")
    for name, home in (("from Spares", spares), ("from the default one", None)):
        deal = w.deal(name, "Lost 5", w.machines, log="none")
        w.row("deal", deal, "Trial", 1, event="entered", pipeline=home, to_id=trial)
        w.row("deal", deal, "Closed Lost", 5, from_="Trial", pipeline=w.machines,
              to_id=lost, from_id=trial)
    body = await w.funnel(w.machines)
    assert dropped(body) == {"Entered": (2, 0, 0)} and body["estimated"] == 2
    assert (await w.funnel(w.machines, recorded_only=True))["entered"] == 0
    # From a stage that Machines does not have: the row itself dates the move.
    w.stage("Fit", 400)
    w.lists(spares, "Fit", 9)
    deal = w.deal("from Fit", "Meet 5", w.machines, log="none")
    w.row("deal", deal, "Fit", 1, event="entered", pipeline=spares, to_id=w.stage_id("Fit"))
    w.row("deal", deal, "Meet", 5, from_="Fit", pipeline=w.machines,
          to_id=w.stage_id("Meet"), from_id=w.stage_id("Fit"))
    body = await w.funnel(w.machines)
    assert (body["estimated"], body["entered"], body["unmatched"]["records"]) == (2, 3, 0)


async def test_a_live_row_with_no_pipeline_is_of_the_default_one(w) -> None:
    """``NULL`` in a row of the journey log means the default, so it counts in
    the default deal pipeline and in no other one."""
    here = w.deal("in Machines now", "Meet 5", w.machines, log="none")
    there = w.deal("in no pipeline", "Qualification 5", None, log="none")
    for deal in (here, there):
        w.row("deal", deal, "Proposal", 2, from_="Qualification", pipeline=None,
              to_id=w.stage_id("Proposal"), from_id=w.stage_id("Qualification"))
    assert reached(await w.funnel(w.machines))["Meet"] == 1
    assert (await w.funnel(w.machines))["unmatched"]["records"] == 0
    sales = await w.funnel(w.sales())
    assert sales["entered"] == 1 and reached(sales)["Proposal"] == 1
    # A row of the backfill names no pipeline for the same reason.
    later = w.deal("backfilled, then put in Machines", "Meet 5", w.machines, log="none")
    w.row("deal", later, "Proposal", 2, event="entered", pipeline=None,
          origin="backfill_current", to_id=w.stage_id("Proposal"))
    body = await w.funnel(w.machines)
    assert (body["entered"], body["unmatched"]["records"]) == (2, 0)


# ── Rule 4: idle ────────────────────────────────────────────────────────────


async def test_idle_is_more_than_14_days_with_no_move_and_no_activity(w) -> None:
    w.deal("moved on day 16", "Meet 1 > Quote 16", w.machines)      # 14 days, not more
    w.deal("moved on day 15", "Meet 1 > Quote 15", w.machines)      # 15 days
    w.deal("a call on day 29", "Meet 1 > Quote 2", w.machines, alive=29)
    w.deal("a call on day 3", "Meet 1 > Quote 2", w.machines, alive=3)
    # Imported before day 16, with nothing logged since: idle, for how long is unknown.
    w.deal("imported long ago", "Quote 1", w.machines, log="none", imported=True)
    w.deal("imported this week", "Quote 25", w.machines, log="none", imported=True)
    w.deal("lost", "Meet 1 > Quote 2 > Lost 3", w.machines)
    body = await w.funnel(w.machines)
    assert dropped(body) == {"Quote": (1, 6, 3)}
    page = await w.dropped(w.machines, w.stage_id("Quote"))
    assert {r["name"]: (r["idle"], r["idle_days"]) for r in page["rows"]} == {
        "moved on day 16": (False, 14), "moved on day 15": (True, 15),
        "a call on day 29": (False, 1), "a call on day 3": (True, 27),
        "imported long ago": (True, None), "imported this week": (False, None),
        "lost": (False, 27),
    }
    assert body["idle_after_days"] == 14


async def test_the_row_of_a_backfill_is_no_sign_of_life(w) -> None:
    """Its date is the creation in Zoho, long before the import. Mutation: let
    it count as life -> the first deal is 900 days idle."""
    w.deal("imported this week", "Quote -870", w.machines, log="backfill", imported=True, made=25)
    w.deal("imported long ago", "Quote -870", w.machines, log="backfill", imported=True, made=1)
    w.deal("made here", "Quote 1", w.machines, log="backfill")
    moved = w.deal("moved this week", "Quote -870", w.machines, log="backfill", imported=True, made=1)
    w.row("deal", moved, "Quote", 28, from_="Meet", pipeline=w.machines,
          from_id=w.stage_id("Meet"), to_id=w.stage_id("Quote"))
    page = await w.dropped(w.machines, w.stage_id("Quote"))
    assert {r["name"]: (r["idle"], r["idle_days"]) for r in page["rows"]} == {
        "imported this week": (False, None), "imported long ago": (True, None),
        "made here": (True, 29), "moved this week": (False, 2)}


async def test_a_record_of_a_file_import_is_an_import(w) -> None:
    """It has no id of a source, and its ``created_at`` is the import day. Its
    live entry row holds that day too, so it has no date. Mutation: drop the source from
    ``imported`` -> red."""
    bare = w.deal("file", "Quote 5", w.machines, log="none", made=2)
    live = w.deal("file, with the log on", "Quote 5", w.machines, made=2)
    for deal in (bare, live):
        w.one("UPDATE crm_deals SET source = 'import' WHERE id = CAST(:d AS uuid)", d=deal)
    inside = await w.funnel(w.machines, **{"from": "2020-01-01", "to": "2030-01-01"})
    assert (inside["entered"], inside["undated"]) == (0, 2)
    page = await w.dropped(w.machines, w.stage_id("Quote"))
    assert {r["name"]: (r["entered_at"] is None, r["idle"], r["idle_days"])
            for r in page["rows"]} == {
        "file": (True, True, None), "file, with the log on": (True, True, 25)}


async def test_a_drop_of_more_than_50_records_has_pages(w) -> None:
    for n in range(53):
        w.deal(f"D{n}", f"Meet {1 + n / 100}", w.machines)
    body = await w.funnel(w.machines)
    key = w.stage_id("Meet")
    pages = [await w.dropped(w.machines, key, page=n) for n in (1, 2, 3)]
    assert [(p["total"], len(p["rows"]), p["page"]) for p in pages] == [
        (53, 50, 1), (53, 3, 2), (53, 0, 3)]
    names = [r["name"] for p in pages for r in p["rows"]]
    assert names == [f"D{n}" for n in range(53)], "the longest idle first, and each one once"
    assert step(body, "Meet")["drop"]["records"] == 53


# ── Rule 5: the estimates ───────────────────────────────────────────────────


async def test_a_record_with_no_history_is_an_estimate(w) -> None:
    w.deal("in Trial", "Trial 5", w.machines, log="none")
    w.deal("won", "Won 5", w.machines, log="none")
    w.deal("lost", "Lost 5", w.machines, log="none", reason="Price")
    # The only row is the one of the backfill: the stage of today, not a history.
    w.deal("backfilled in Quote", "Quote 5", w.machines, log="backfill")
    w.deal("backfilled in Lost", "Lost 5", w.machines, log="backfill")
    w.deal("recorded", "Quote 5", w.machines)
    body = await w.funnel(w.machines)
    assert reached(body) == {"Entered": 6, "Meet": 4, "Quote": 4, "Trial": 2, "Won": 1}
    assert [s["estimated"] for s in body["steps"]] == [5, 3, 3, 2, 1]
    assert dropped(body) == {"Entered": (2, 0, 0), "Quote": (0, 2, 2), "Trial": (0, 1, 1)}
    assert step(body, "Quote")["drop"]["estimated"] == 1
    assert (body["estimated"], body["estimates_left_out"]) == (5, 0)
    await w.check_every_list(w.machines, body)

    only = await w.funnel(w.machines, recorded_only=True)
    assert reached(only) == {"Entered": 1, "Meet": 1, "Quote": 1, "Trial": 0, "Won": 0}
    assert (only["estimated"], only["estimates_left_out"], only["recorded_only"]) == (0, 5, True)
    await w.check_every_list(w.machines, only, recorded_only=True)


async def test_a_move_after_the_backfill_is_a_history(w) -> None:
    deal = w.deal("D", "Trial 5", w.machines, log="backfill")
    w.row("deal", deal, "Meet", 9, from_="Trial", pipeline=w.machines,
          to_id=w.stage_id("Meet"), from_id=w.stage_id("Trial"))
    w.one("UPDATE crm_deals SET status_id = CAST(:s AS uuid) WHERE id = CAST(:d AS uuid)",
          s=w.stage_id("Meet"), d=deal)
    body = await w.funnel(w.machines)
    assert body["estimated"] == 0 and reached(body)["Trial"] == 1


@pytest.mark.parametrize("when", [1, 5, 9])
async def test_a_backfill_takes_no_from_of_the_first_move(w, when: int) -> None:
    """One old row, Trial to Lost. H1b adds an entry row at Lost, the stage of
    now, dated before that move, at it, or after it. The deal was in Trial."""
    deal = w.deal("D", "Lost 5", w.machines, log="none")
    w.row("deal", deal, "Closed Lost", 5, from_="Trial", origin=None)
    old = w.deal("Old", "Lost 5", w.machines, log="none")
    w.row("deal", old, "Closed Lost", 5, from_="Old name", origin=None)
    for one in (deal, old):
        w.row("deal", one, "Closed Lost", when, event="entered", pipeline=w.machines,
              origin="backfill_current", to_id=w.stage_id("Lost"))
    body = await w.funnel(w.machines)
    assert dropped(body) == {"Entered": (1, 0, 0), "Trial": (1, 0, 0)}
    assert body["estimated"] == 0
    assert body["unmatched"] == {"records": 1, "stages": [{"name": "Old name", "records": 1}]}


async def test_a_backfill_of_another_pipeline_lets_no_from_count(w) -> None:
    """The deal was in Trial of Spares on the day of the backfill. Then it
    started again at Meet in Machines, so Machines never saw its Trial."""
    spares = w.pipeline("Spares", ["Meet", "Quote", "Trial"])
    deal = w.deal("D", "Meet 9", w.machines, log="none")
    w.row("deal", deal, "Trial", 1, event="entered", pipeline=spares,
          origin="backfill_current", to_id=w.stage_id("Trial"))
    w.row("deal", deal, "Meet", 9, from_="Trial", pipeline=w.machines,
          to_id=w.stage_id("Meet"), from_id=w.stage_id("Trial"))
    body = await w.funnel(w.machines)
    assert reached(body)["Meet"] == 1 and reached(body)["Quote"] == 0
    assert body["estimated"] == 1


async def test_a_chain_record_is_an_estimate_when_either_half_has_no_history(w) -> None:
    for name, lead_log, deal_log in (
        ("both", "full", "full"), ("no lead history", "none", "full"),
        ("no deal history", "full", "none"),
    ):
        lead = w.lead(name, "Enquiry 1 > Won 3", w.website, log=lead_log)
        w.deal(name, "Quote 3", w.machines, lead=lead, log=deal_log)
    body = await w.funnel(w.website, chain=True)
    assert reached(body)["Quote"] == 3 and step(body, "Quote")["estimated"] == 2
    only = await w.funnel(w.website, chain=True, recorded_only=True)
    assert reached(only)["Quote"] == 1


# ── Rule 6: the median ──────────────────────────────────────────────────────


async def test_the_median_needs_five_samples_and_never_an_estimate(w) -> None:
    for n in range(4):
        w.deal(f"D{n}", f"Meet 1 > Quote {3 + n}", w.machines)
    # No sample: it skipped Meet, it has no history, or its Meet is a backfill.
    w.deal("jump", "Trial 1 > Quote 20", w.machines)
    w.deal("estimate", "Quote 20", w.machines, log="none")
    late = w.deal("backfill", "Meet 1", w.machines, log="backfill")
    w.row("deal", late, "Quote", 20, from_="Meet", pipeline=w.machines,
          to_id=w.stage_id("Quote"), from_id=w.stage_id("Meet"))
    # No sample: it was in Quote first, and it came to Meet after that.
    w.deal("back", "Quote 1 > Meet 9", w.machines)
    quote = step(await w.funnel(w.machines), "Quote")
    assert (quote["median_days"], quote["median_samples"]) == (None, 4)
    w.deal("the fifth", "Meet 1 > Quote 11 > Meet 12 > Quote 25", w.machines)
    quote = step(await w.funnel(w.machines), "Quote")
    # 2, 3, 4, 5 and 10 days. The first time in a stage counts.
    assert (quote["median_days"], quote["median_samples"]) == (4.0, 5)


# ── The filters ─────────────────────────────────────────────────────────────


async def test_the_source_filter_ignores_case_and_spacing(w) -> None:
    for n, source in enumerate((
        "Website", "WEBSITE ", "web site", "Web-site", "Chat", "Chatbot", "Trade show", None,
    )):
        lead = w.lead(f"L{n}", "Enquiry 1", w.website, source=source)
        w.deal(f"D{n}", "Meet 1", w.machines, lead=lead)
    w.deal("a deal with no lead", "Meet 1", w.machines)
    for asked, count in (("website", 4), (" Web  Site ", 4), ("chat", 1), ("tradeshow", 1),
                         ("trade", 1), ("nothing like it", 0), ("", 8)):
        body = await w.funnel(w.website, source=asked)
        assert body["entered"] == count, asked
        # A source that no lead has says so. A zero alone does not.
        assert (body["source_values"] == []) == (asked == "nothing like it"), asked
        assert (body["source_values"] is None) == (asked == ""), asked
        # A deal has the source of the lead that it came from.
        deals = (await w.funnel(w.machines, source=asked))["entered"]
        assert deals == (count if asked else 9), asked


async def test_the_source_means_what_a_total_of_the_leads_means(w, monkeypatch) -> None:
    """2b with 4c: the group "Online" counts each value in it. Each question has
    the count of ``/crm/aggregate?custom.lead_source=``, and each list of a drop
    holds that count.

    Mutations: no call of the groups; no short form; the groups with the flag
    off; a suggestion that counts."""
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "*", raising=False)
    for n, source in enumerate((
        "Website", "web site", "Chat", "Google Ads", "Trade show", "Referral", "Ref", None,
    )):
        lead = w.lead(f"L{n}", "Enquiry 1", w.website, source=source)
        w.deal(f"D{n}", "Meet 1", w.machines, lead=lead)
    # The other company groups other values under the same name.
    w.lead("other company", "New 1", None, source="Chat", org=w.b)

    async def group(label: str, values: list[str], org: str) -> dict[str, Any]:
        res = await _call(w.p, _admin(org), "POST", "/value-groups", {
            "entity": "leads", "field": "lead_source", "label": label, "values": values})
        assert res.status_code == 201, res.text
        return next(g for g in res.json()["groups"] if g["label"] == label)

    online = await group("Online", ["Website", "Chat"], w.a)
    await group("Online", ["Referral"], w.b)
    waits = await group("Waits", ["Google Ads", "Trade show"], w.a)
    res = await _call(w.p, _admin(w.a), "PATCH", f"/value-groups/{waits['id']}",
                      {"state": "proposed"})
    assert res.status_code == 200, res.text
    token = f"group:{online['id']}:Online"
    for asked, count in (("Online", 3), ("ONLINE ", 3), (token, 3), ("Chat", 1),
                         ("value:Website", 2), ("web-site", 2), ("Ref", 1),
                         ("trade", 1), ("Waits", 0), ("nothing like it", 0)):
        total = await w.get("/aggregate", entity="leads", **{"custom.lead_source": asked})
        assert total.status_code == 200, total.text
        assert int(total.json()["total"]) == count, asked
        body = await w.funnel(w.website, source=asked)
        assert body["entered"] == count, asked
        assert (body["source_values"] == []) == (count == 0), asked
        await w.check_every_list(w.website, body, source=asked)
        chained = await w.funnel(w.website, source=asked, chain=True)
        assert chained["entered"] == count and reached(chained)["Meet"] == count, asked
        # A deal has the source of the lead that it came from.
        assert (await w.funnel(w.machines, source=asked))["entered"] == count, asked

    # With the flag off, the name of a group is a source that no lead has.
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", w.b, raising=False)
    off = await w.funnel(w.website, source="Online")
    assert off["entered"] == 0 and off["source_values"] == []
    assert (await w.funnel(w.website, source="website"))["entered"] == 2


@pytest.mark.parametrize("groups", [False, True])
async def test_a_deal_of_a_form_counts_by_its_own_source(w, monkeypatch, groups: bool) -> None:
    """2a, migration 714: a deal form writes ``crm_deals.lead_source``. The lead
    of a deal goes first, and a deal with none, or with a lead with no source,
    has its own.

    Mutations: no own source; the own source before the lead's; a blank source
    of the lead as a source; the values of the deals for a funnel of leads."""
    if groups:
        monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "*", raising=False)

    def deal(name: str, own: str | None, lead: str | None = None, org: str | None = None) -> None:
        found = w.deal(name, "Meet 1", None if org else w.machines, lead=lead, org=org)
        w.one("UPDATE crm_deals SET lead_source = :s WHERE id = CAST(:d AS uuid)", s=own, d=found)

    web = w.lead("web", "Enquiry 1", w.website, source="Website")
    blank = w.lead("blank", "Enquiry 1", w.website, source="  ")
    none = w.lead("none", "Enquiry 1", w.website)
    deal("form", "Brochure form")
    deal("form 2", "brochure-form ")
    deal("of a lead with no source", "Brochure form", none)
    deal("of a lead with a blank source", "Brochure form", blank)
    deal("converted", "Website", web)
    deal("the lead goes first", "Brochure form", web)
    deal("no source", None)
    w.lead("other lead", "New 1", None, source="Secret", org=w.b)
    if groups:
        res = await _call(w.p, _admin(w.a), "POST", "/value-groups", {
            "entity": "leads", "field": "lead_source", "label": "Online",
            "values": ["Website", "Chat"]})
        assert res.status_code == 201, res.text
        deal("a form in a group", "chat")
    for asked, count in (("Brochure form", 4), ("BROCHURE  form", 4), ("brochure", 4),
                         ("website", 2), ("Secret", 0), ("", 8 if groups else 7),
                         *([("Online", 3)] if groups else [])):
        body = await w.funnel(w.machines, source=asked)
        assert body["entered"] == count, asked
        assert (body["source_values"] == []) == (asked == "Secret"), asked
        await w.check_every_list(w.machines, body, source=asked)
    if groups:
        # The source picker of a funnel of deals offers the source that only deals hold.
        listed = (await _call(w.p, _admin(w.a), "GET", "/value-groups")).json()
        assert listed["deal_values"] == [], "only the Funnel asks for them"
        listed = (await _call(w.p, _admin(w.a), "GET", "/value-groups?deals=1")).json()
        assert listed["deal_values"] == [{"value": "Brochure form", "records": 5}]
        assert "Brochure form" not in [v["value"] for v in listed["values"]]
    # No lead holds it, so a funnel of leads says so.
    leads = await w.funnel(w.website, source="Brochure form")
    assert leads["entered"] == 0 and leads["source_values"] == []
    chain = await w.funnel(w.website, source="Brochure form", chain=True)
    assert chain["entered"] == 0 and chain["source_values"] == []


async def test_the_owner_filter_reads_the_lead_in_a_chain(w) -> None:
    mine = w.lead("mine", "Enquiry 1 > Won 2", w.website, owner=" Asha@X.test ")
    w.deal("not mine", "Meet 2", w.machines, lead=mine, owner="ravi@x.test")
    w.lead("other", "Enquiry 1", w.website, owner="ravi@x.test")
    body = await w.funnel(w.website, chain=True, owner="asha@x.test")
    assert body["entered"] == 1 and reached(body)["Meet"] == 1
    w.lead("the caller", "Enquiry 1", w.website, owner=_admin(w.a).email.upper())
    assert (await w.funnel(w.website, owner="me"))["entered"] == 1


# ── The chain ───────────────────────────────────────────────────────────────


async def test_a_lead_pipeline_with_no_feed_goes_on_into_the_default_one(w) -> None:
    """The feed rule: ``NULL`` means the default deal pipeline of now. The
    default lead list goes there too."""
    plain = w.pipeline("Trade show", ["Enquiry"], "lead")
    for pipeline in (plain, None):
        lead = w.lead("L", "Enquiry 1 > Won 2", pipeline)
        # A deal with no pipeline belongs to the default one.
        w.deal("D", "Qualification 2 > Proposal 3", None, lead=lead)
    for asked in (plain, "leads"):
        body = await w.funnel(asked, chain=True)
        assert body["feeds"] == {"id": w.sales(), "name": "Sales pipeline", "kind": "deal"}
        assert reached(body)["Proposal"] == 1 and body["deals_elsewhere"] == 0


async def test_a_deal_in_another_deal_pipeline_reaches_deal_created_only(w) -> None:
    lead = w.lead("L1", "Enquiry 1 > Won 2", w.website)
    w.deal("elsewhere", "Qualification 2 > Closed Won 5", w.sales(), lead=lead)
    both = w.lead("L2", "Enquiry 1 > Won 2", w.website)
    w.deal("elsewhere too", "Qualification 2 > Closed Won 5", w.sales(), lead=both)
    w.deal("here", "Meet 2", w.machines, lead=both)
    body = await w.funnel(w.website, chain=True)
    assert reached(body) == {
        "Entered": 2, "Enquiry": 2, "Called": 2, "Deal created": 2, "Meet": 1, "Quote": 0,
        "Trial": 0, "Won": 0}
    assert (body["deals_elsewhere"], body["unmatched"]["records"]) == (1, 0)
    page = await w.dropped(w.website, "deal_created", chain=True)
    assert [(r["name"], r["deal_name"], r["stage"]) for r in page["rows"]] == [
        ("L1", "elsewhere", "Closed Won")]


# ── The door ────────────────────────────────────────────────────────────────

_ROUTES = ("/reports/funnel/v2", "/reports/funnel/v2/dropped")


async def test_the_flag_off_is_404_before_any_input_is_checked(w, monkeypatch) -> None:
    ask = {"pipeline": w.machines, "step": "entry"}
    for orgs, on in (("", False), (w.b, False), (w.a, True), (f"{w.b},{w.a.upper()}", True)):
        monkeypatch.setattr(get_settings(), "crm_funnel_orgs", orgs, raising=False)
        for path in _ROUTES:
            assert (await w.get(path, **ask)).status_code == (200 if on else 404), (path, orgs)
            bad = await w.get(path, pipeline="nonsense", chain="maybe", page=0)
            assert bad.status_code == (422 if on else 404), (path, orgs)
        mode = (await w.get("/mode")).json()
        assert mode.get("funnel") is (True if on else None)


async def test_a_member_whom_the_access_rule_does_not_admit_gets_403(w) -> None:
    rep = _principal("rep@funnel-r8.test", w.a, "feature:crm")
    for path in _ROUTES:
        ask = {"pipeline": w.machines, "step": "entry"}
        assert (await w.get(path, user=rep, **ask)).status_code == 403
        nobody = _principal("nobody@funnel-r8.test", w.a)
        assert (await w.get(path, user=nobody, **ask)).status_code == 403


async def test_a_mirror_organization_gets_409(w) -> None:
    _set_mode(w.p, w.a, "mirror")
    for path in _ROUTES:
        res = await w.get(path, pipeline=w.machines, step="entry")
        assert res.status_code == 409 and res.json()["detail"]["code"] == "mirror_mode_funnel"
    assert "funnel" not in (await w.get("/mode")).json()


async def test_records_and_pipelines_of_another_organization_never_count(w) -> None:
    w.deal("ours", "Meet 1", w.machines)
    w.lead("ours", "Enquiry 1", None)
    w.stage("Enquiry", 101, kind="lead", org=w.b)
    w.stage("Meet", 101, org=w.b)
    theirs = w.pipeline("Machines", ["Meet"], org=w.b)
    their_leads = w.pipeline("Website", ["Enquiry"], "lead", theirs, org=w.b)
    lead = w.lead("theirs", "Enquiry 1", their_leads, org=w.b)
    w.lead("theirs, default list", "Enquiry 1", None, org=w.b)
    w.deal("theirs", "Meet 1", theirs, lead=lead, org=w.b)
    w.deal("theirs, no pipeline", "Meet 1", None, org=w.b)

    for pipeline in (theirs, their_leads):
        for path in _ROUTES:
            res = await w.get(path, pipeline=pipeline, step="entry")
            assert res.status_code == 404 and "does not exist" in res.json()["detail"]
    assert (await w.funnel(w.machines))["entered"] == 1
    assert (await w.funnel("leads"))["entered"] == 1
    assert (await w.funnel("leads", chain=True))["entered"] == 1
    body = (await w.get("/reports/funnel/v2", user=_admin(w.b), pipeline=their_leads,
                        chain=True)).json()
    assert (body["entered"], reached(body)["Meet"]) == (1, 1)
    # A row of the other organization on our record id changes nothing.
    ours = w.deal("ours too", "Meet 1", w.machines)
    w.row("deal", ours, "Trial", 2, from_="Meet", pipeline=w.machines, org=w.b,
          to_id=w.stage_id("Trial"), from_id=w.stage_id("Meet"))
    assert reached(await w.funnel(w.machines))["Trial"] == 0


@pytest.mark.parametrize(("ask", "status", "words"), [
    ({}, 422, "Pick a pipeline"),
    ({"pipeline": "not-an-id"}, 404, "does not exist"),
    ({"pipeline": str(uuid.UUID(int=0))}, 404, "does not exist"),
    ({"pipeline": "MACHINES", "chain": "true"}, 422, "That is a deal pipeline"),
    ({"pipeline": "MACHINES", "from": "soon"}, 422, "ISO date"),
    ({"pipeline": "MACHINES", "from": "2026-10-09", "to": "2026-10-08"}, 422,
     "The start date is after the end date"),
    ({"pipeline": "MACHINES", "source": "a\x00b"}, 422, "NUL"),
    ({"pipeline": "MACHINES", "owner": "a\x00b"}, 422, "NUL"),
    ({"pipeline": "a\x00b"}, 422, "NUL"),
])
async def test_a_bad_input_says_what_to_do(w, ask, status, words) -> None:
    ask = {k: w.machines if v == "MACHINES" else v for k, v in ask.items()}
    for path in _ROUTES:
        res = await w.get(path, **{**ask, "step": "entry"})
        assert res.status_code == status, res.text
        assert words in str(res.json()["detail"]), res.text


async def test_a_bad_step_says_what_to_do(w) -> None:
    for key, status, words in (
        ("won", 422, "Nothing drops off"), ("deal_created", 404, "not in this funnel"),
        (w.stage_id("Proposal"), 404, "not in this funnel"), ("", 404, "not in this funnel"),
    ):
        res = await w.get("/reports/funnel/v2/dropped", pipeline=w.machines, step=key)
        assert res.status_code == status and words in res.json()["detail"], key
    res = await w.get("/reports/funnel/v2/dropped", pipeline=w.machines, step="entry", page=0)
    assert res.status_code == 422
    # The far end of the dates is a real day to the reader.
    assert (await w.funnel(w.machines, to="9999-12-31"))["entered"] == 0


async def test_an_empty_pipeline_answers_with_zeros(w) -> None:
    for ask in ({"pipeline": w.machines}, {"pipeline": w.website, "chain": True}):
        body = await w.funnel(**ask)
        assert {s["reached"] for s in body["steps"]} == {0}
        assert {s["percent_of_start"] for s in body["steps"]} == {None}
        await w.check_every_list(body=body, **ask)


async def test_the_old_funnel_does_not_change(w, monkeypatch) -> None:
    w.deal("D1", "Meet 1 > Quote 2", w.machines)
    w.deal("D2", "Qualification 1 > Closed Won 2", w.sales())
    on = (await w.get("/reports/funnel")).json()
    assert (on["deals"], on["transitions"]) == (2, 2)
    monkeypatch.setattr(get_settings(), "crm_funnel_orgs", "", raising=False)
    assert (await w.get("/reports/funnel")).json() == on


# ── The cost ────────────────────────────────────────────────────────────────


@contextmanager
def statements():
    seen: list[str] = []

    def note(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", note)


async def test_one_statement_reads_the_records_however_many_there_are(w) -> None:
    async def cost(path: str, **ask: Any) -> int:
        with statements() as seen:
            res = await w.get(path, pipeline=w.website, chain=True, **ask)
        assert res.status_code == 200, res.text
        assert sum("crm_status_changes" in s for s in seen) == 1
        # Right after an import, a join row by row took 49 s in place of 0.4 s.
        log = next(i for i, s in enumerate(seen) if "crm_status_changes" in s)
        assert "enable_nestloop" in seen[log - 1]
        return len(seen)

    async def costs() -> list[int]:
        return [await cost(_ROUTES[0]), await cost(_ROUTES[1], step=w.stage_id("Meet"))]

    before = await costs()
    for n in range(12):
        lead = w.lead(f"L{n}", "Enquiry 1 > Called 2 > Won 3", w.website)
        w.deal(f"D{n}", "Meet 3", w.machines, lead=lead)
    assert await costs() == before


# ── The model of the rules ──────────────────────────────────────────────────


@dataclass
class Row:
    """One row of the log. ``to`` and ``from_`` are ``(id, name)``."""

    event: str
    origin: str | None
    pipeline: str | None
    from_: tuple[str | None, str | None]
    to: tuple[str | None, str]
    at: float


@dataclass
class Record:
    kind: str
    id: str
    pipeline: str | None
    stage: str
    made: float
    imported: bool
    alive: float | None
    reason: str | None
    owner: str
    lead: str | None = None
    rows: list[Row] = field(default_factory=list)


@dataclass
class Half:
    """What a person reads off the Settings page: one pipeline and its steps."""

    kind: str
    pipeline: str | None
    default: bool
    #: Stage name → its step. 0 is no step, and a name that is missing is
    #: unmatched.
    steps: dict[str, int]
    #: The step of a record that is in no stage of this half.
    base: int = 0
    #: True when Won is a step of its own. In a chain, a lead that is won
    #: passed the lead steps, and no step of the lead half is "Won".
    won: bool = True


class Model:
    """The rules 1 to 6 of the module docstring, over a list of records."""

    def __init__(self, names: dict[str, str]) -> None:
        #: Stage id → the name it has NOW.
        self.names = names

    def step_of(self, half: Half, said: tuple[str | None, str | None]) -> int | None:
        """The step of a log name, or None for a name that is unmatched."""
        name = self.names.get(said[0] or "", said[1])
        return half.steps.get(name or "")

    def counts(self, half: Half, row: Row) -> bool:
        if row.pipeline is not None:
            return row.pipeline == half.pipeline
        return half.default or row.origin not in ("live", "backfill_current")

    def walk(self, half: Half, rec: Record) -> dict[str, Any]:
        mine = rec.pipeline == half.pipeline or (half.default and rec.pipeline is None)
        furthest, known, strays, times = half.base, False, set(), {}
        if mine:
            furthest = max(furthest, half.steps[rec.stage])
            log = sorted(rec.rows, key=lambda r: r.at)
            moves = [r for r in log if r.origin != "backfill_current"]
            # The stage before the log began, and whether it was this pipeline's.
            was_away = any(r not in moves and not self.counts(half, r) for r in log)
            began = moves[0] if moves and not was_away else None
            for row in log:
                if not self.counts(half, row):
                    continue
                if (row.event, row.origin) != ("entered", "backfill_current"):
                    known = True
                said = [row.to] + ([row.from_] if row is began and row.from_[1] else [])
                for which in said:
                    to = self.step_of(half, which)
                    if to is None:
                        strays.add(self.names.get(which[0] or "", which[1]))
                    else:
                        furthest = max(furthest, to)
                to = self.step_of(half, row.to)
                won = self.names.get(row.to[0] or "", row.to[1]) == "Won"
                by_file = rec.imported and (row.event, row.origin) == ("entered", "live")
                if to and not by_file and row.origin != "backfill_current" and (
                        half.won or not won):
                    times.setdefault(to, row.at)
            # It came to a step of this half, and no row says when.
            first = next((r for r in moves if self.counts(half, r)), None)
            if first and first is not began and self.step_of(half, first.from_):
                known = False
        # The live entry row of a file import holds the import day.
        entries = [r.at for r in rec.rows if r.event == "entered"
                   and not (rec.imported and r.origin == "live")]
        entered = min(entries) if entries else (None if rec.imported else rec.made)
        life = [r.at for r in rec.rows if r.origin != "backfill_current"]
        life += [rec.alive] if rec.alive is not None else []
        life += [] if rec.imported else [rec.made]
        return {
            "furthest": furthest, "estimated": mine and not known, "strays": strays,
            "times": times, "entered": entered, "lost": rec.stage == "Lost",
            "reason": rec.reason if rec.stage == "Lost" else None, "mine": mine,
            "life": life, "made": rec.made,
        }

    def person(self, halves: list[Half], rec: Record, deals: list[Record]) -> dict[str, Any]:
        lead = self.walk(halves[0], rec)
        out = {**lead, "times": {0: lead["entered"], **lead["times"]}, "elsewhere": False}
        mine = [d for d in deals if d.lead == rec.id]
        if len(halves) > 1 and mine:
            walks = [self.walk(halves[1], d) for d in mine]
            # The one that went furthest. Then: here, not lost, recorded, newest.
            best = max(walks, key=lambda d: (
                d["furthest"], d["mine"], not d["lost"], not d["estimated"], d["made"]))
            out |= {k: best[k] for k in ("furthest", "lost", "reason")}
            out["estimated"] = lead["estimated"] or best["estimated"]
            out["elsewhere"] = not best["mine"]
            out["strays"] = lead["strays"] | best["strays"]
            out["times"] |= {halves[1].base: best["entered"], **best["times"]}
            out["life"] = lead["life"] + best["life"]
            out["made"] = max(lead["made"], best["made"])
        out["idle"] = not out["lost"] and TODAY - (
            max(out["life"]) if out["life"] else out["made"]) > 14
        return out

    def answer(
        self, halves: list[Half], records: list[Record], *, top: int,
        since: float | None = None, until: float | None = None, recorded_only: bool = False,
        owner: str | None = None,
    ) -> dict[str, Any]:
        first = halves[0]
        deals = [r for r in records if r.kind == "deal"]
        people = [
            self.person(halves, r, deals) for r in records
            if r.kind == first.kind and (owner is None or r.owner == owner)
            and (r.pipeline == first.pipeline or (first.default and r.pipeline is None))
        ]
        inside = [
            p for p in people if (since is None and until is None) or (
                p["entered"] is not None and p["entered"] >= (since or 0)
                and p["entered"] <= (until or 999))
        ]
        left = [p for p in inside if p["estimated"]] if recorded_only else []
        if recorded_only:
            people = [p for p in people if not p["estimated"]]
            inside = [p for p in inside if not p["estimated"]]
        strays = [name for p in inside for name in p["strays"]]
        steps = []
        for k in range(top + 1):
            here = [p for p in inside if p["furthest"] >= k]
            stop = [p for p in inside if p["furthest"] == k]
            lost = [p["reason"] or "Not recorded" for p in stop if p["lost"]]
            waits = [
                p["times"][k] - p["times"][k - 1] for p in inside
                if not p["estimated"] and None not in (
                    p["times"].get(k), p["times"].get(k - 1))
                and p["times"][k] >= p["times"][k - 1]
            ]
            steps.append({
                "reached": len(here), "estimated": sum(p["estimated"] for p in here),
                "median_days": round(median(waits), 1) if len(waits) >= 5 else None,
                "median_samples": len(waits),
                "drop": None if k == top else {
                    "records": len(stop), "lost": len(lost), "open": len(stop) - len(lost),
                    "idle": sum(p["idle"] for p in stop),
                    "estimated": sum(p["estimated"] for p in stop),
                    "reasons": {r: lost.count(r) for r in lost},
                },
            })
        return {
            "entered": len(inside), "undated": sum(p["entered"] is None for p in people),
            "estimates_left_out": len(left),
            "deals_elsewhere": sum(p["elsewhere"] for p in inside),
            "unmatched": (sum(bool(p["strays"]) for p in inside),
                          {n: strays.count(n) for n in strays}),
            "steps": steps,
        }


def read_out(body: dict[str, Any]) -> dict[str, Any]:
    """The answer of the route in the shape of the model."""
    return {
        **{k: body[k] for k in ("entered", "undated", "estimates_left_out", "deals_elsewhere")},
        "unmatched": (body["unmatched"]["records"],
                      {s["name"]: s["records"] for s in body["unmatched"]["stages"]}),
        "steps": [{
            **{k: s[k] for k in ("reached", "estimated", "median_days", "median_samples")},
            "drop": s["drop"] and {
                **s["drop"],
                "reasons": {r["label"]: r["records"] for r in s["drop"]["reasons"]}},
        } for s in body["steps"]],
    }


class Dice:
    """A random CRM: every kind of log, both pipelines, moved deals, deleted
    stages, renamed stages and imports."""

    LEAD = ("Enquiry", "Called", "Won", "Lost")
    DEAL = ("Meet", "Quote", "Trial", "Won", "Lost")

    def __init__(self, w: World, seed: int) -> None:
        self.w, self.r = w, random.Random(seed)
        # Spares shares each stage of Machines, and it has "Fit" of its own.
        w.stage("Fit", 104)
        self.spares = w.pipeline("Spares", ["Meet", "Quote", "Trial", "Fit"])
        self.ids = {
            kind: {n: w.stage_id(n, kind) for n in names}
            for kind, names in (("lead", self.LEAD), ("deal", (*self.DEAL, "Fit")))
        }
        self.names = {i: n for found in self.ids.values() for n, i in found.items()}
        self.reasons = {"Price": w.reason("Price"), "Other": w.reason("Other")}
        self.records: list[Record] = []

    def one(self, kind: str, pipeline: str | None, lead: Record | None = None) -> Record:
        r = self.r
        stages = list(self.LEAD if kind == "lead" else self.DEAL)
        path = [stages[0]] if r.random() < 0.7 else [r.choice(stages[:-2])]
        while len(path) < 6 and r.random() < 0.6:
            # On to the next stage most of the time, and anywhere now and then.
            here = stages.index(path[-1])
            path.append(stages[min(here + 1, len(stages) - 1)] if r.random() < 0.7
                        else r.choice(stages))
        day_, days = r.randint(1, 8) + r.random() / 3, []
        for _ in path:
            days.append(day_)
            day_ += r.randint(1, 5) + r.random() / 2
        rec = Record(
            kind=kind, id=str(uuid.UUID(int=r.getrandbits(128), version=4)), pipeline=pipeline,
            stage=path[-1], made=days[0] + r.choice((0, 0, 1)), imported=r.random() < 0.25,
            alive=r.choice((None, None, 12.0, 26.0)),
            reason=r.choice((None, "Price", "Other")) if path[-1] == "Lost" else None,
            owner=r.choice(("asha@x.test", "ravi@x.test")), lead=lead.id if lead else None,
        )
        self.log(rec, path, days)
        self.records.append(rec)
        return rec

    def log(self, rec: Record, path: list[str], days: list[float]) -> None:
        r, ids = self.r, self.ids[rec.kind]
        mode = r.choice(("full", "full", "full", "moves", "names", "none", "backfill",
                         "filled moves", "filled names", "moved"))
        if mode == "none":
            return
        if mode == "backfill":
            rec.rows.append(Row("entered", "backfill_current", rec.pipeline, (None, None),
                                (ids[path[-1]], path[-1]), days[0]))
            return
        if mode == "full":
            rec.rows.append(Row("entered", "live", rec.pipeline, (None, None),
                                (ids[path[0]], path[0]), days[0]))
        here = rec.pipeline
        if mode.startswith("filled"):
            # H1b came by: the stage of NOW, on any day, in any pipeline now
            # and then.
            away = rec.kind == "deal" and r.random() < 0.2
            rec.rows.append(Row("entered", "backfill_current", self.spares if away else here,
                                (None, None), (ids[path[-1]], path[-1]),
                                days[0] + r.choice((-1.5, 0.01, 9.5))))
        away = mode == "moved" and rec.kind == "deal"
        if away:
            # It began in Spares, and each of its first moves was there.
            rec.rows.append(Row("entered", "live", self.spares, (None, None),
                                (ids[path[0]], path[0]), days[0]))
        gone = r.randint(1, len(path)) if away else 0
        named = mode.endswith("names")
        for i in range(1, len(path)):
            home = self.spares if i < gone else here
            rec.rows.append(Row(
                "move", None if named else "live", None if named else home,
                (None if named else ids[path[i - 1]], path[i - 1]),
                (None if named else ids[path[i]], path[i]), days[i]))
        for _ in range(r.choice((0, 0, 1))):
            at = days[-1] + r.random()
            here = (ids[path[-1]], path[-1])
            rec.rows.append(r.choice((
                # A stage that was deleted, and a name that no stage has.
                Row("move", "live", rec.pipeline, here, (str(uuid.uuid4()), "Pilot"), at),
                Row("move", None, None, here, (None, "Old name"), at),
                # An id that a merge deleted, with a name that a stage has.
                Row("move", "live", rec.pipeline, here,
                    (str(uuid.uuid4()), path[0]), at),
                # A name that went stale, with an id that still names the stage.
                Row("move", "live", rec.pipeline, here, (ids[path[0]], "Old name"), at),
                # A move of another pipeline, to a stage that both share.
                Row("move", "live", self.spares if rec.kind == "deal" else str(uuid.uuid4()),
                    here, (ids["Won"], "Won"), at),
                Row("move", "live", None, here, (ids["Won"], "Won"), at),
            )))

    def fill(self) -> None:
        for _ in range(45):
            lead = self.one("lead", self.r.choice((self.w.website, self.w.website, None)))
            for _ in range(self.r.choice((0, 0, 1, 1, 2))):
                self.one("deal", self.r.choice(
                    (self.w.machines, self.w.machines, self.spares, None)), lead)
        for _ in range(15):
            self.one("deal", self.w.machines)
        self.save()

    def save(self) -> None:
        w = self.w
        with w.p.admin_engine.begin() as c:
            for rec in self.records:
                c.execute(text(
                    f"INSERT INTO {_RECORDS[rec.kind]} (id, organization_id, status_id, "
                    "pipeline_id, created_at, last_activity_at, ext_source, source, lost_reason_id, "
                    f"owner_email, {'lead_name' if rec.kind == 'lead' else 'lead_id, name'}) "
                    "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), CAST(:s AS uuid), "
                    "CAST(:p AS uuid), :made, :alive, :ext, :source, CAST(:reason AS uuid), :owner, "
                    + ("" if rec.kind == "lead" else "CAST(:lead AS uuid), ") + ":id)"),
                    {"id": rec.id, "o": w.a, "s": self.ids[rec.kind][rec.stage],
                     "p": rec.pipeline, "made": day(rec.made),
                     "alive": day(rec.alive) if rec.alive is not None else None,
                     # A file import has no id of a source.
                     "ext": "zoho" if rec.imported and rec.id[0] < "8" else None,
                     "source": "import" if rec.imported else "manual", "owner": rec.owner,
                     "reason": self.reasons.get(rec.reason or ""),
                     **({} if rec.kind == "lead" else {"lead": rec.lead})})
                whole = _SHORT[rec.kind]
                for row in rec.rows:
                    c.execute(text(
                        "INSERT INTO crm_status_changes (organization_id, entity_type, "
                        "entity_id, from_status, to_status, changed_by, changed_at, event, "
                        "pipeline_id, from_status_id, to_status_id, origin) VALUES ("
                        "CAST(:o AS uuid), :k, CAST(:r AS uuid), :f, :t, 'seed', :at, :e, "
                        "CAST(:p AS uuid), CAST(:fi AS uuid), CAST(:ti AS uuid), :origin)"),
                        {"o": w.a, "k": rec.kind, "r": rec.id, "t": whole.get(row.to[1], row.to[1]),
                         "f": whole.get(row.from_[1] or "", row.from_[1]), "at": day(row.at), "e": row.event,
                         "p": row.pipeline, "fi": row.from_[0], "ti": row.to[0],
                         "origin": row.origin})


@pytest.mark.parametrize("seed", range(10))
async def test_the_route_agrees_with_a_model_of_the_rules(w, seed: int) -> None:
    dice = Dice(w, seed)
    dice.fill()
    model = Model(dice.names)
    deals = Half("deal", w.machines, False,
                 {"Meet": 1, "Quote": 2, "Trial": 3, "Won": 4, "Lost": 0})
    leads = Half("lead", w.website, False, {"Enquiry": 1, "Called": 2, "Won": 3, "Lost": 0})
    # The chain: Entered, Enquiry, Called, Deal created, Meet, Quote, Trial, Won.
    chain = [
        Half("lead", w.website, False, {"Enquiry": 1, "Called": 2, "Won": 2, "Lost": 0},
             won=False),
        Half("deal", w.machines, False,
             {"Meet": 4, "Quote": 5, "Trial": 6, "Won": 7, "Lost": 0}, base=3),
    ]
    window = {"from": "2026-10-03", "to": "2026-10-06"}
    inside = {"since": 2.5, "until": 6.5}
    for pipeline, halves, top, ask, how in (
        (w.machines, [deals], 4, {}, {}),
        (w.machines, [deals], 4, {"recorded_only": True}, {"recorded_only": True}),
        (w.machines, [deals], 4, window, inside),
        (w.website, [leads], 3, {"owner": "asha@x.test"}, {"owner": "asha@x.test"}),
        (w.website, chain, 7, {"chain": True}, {}),
        (w.website, chain, 7, {"chain": True, **window}, inside),
        (w.website, chain, 7, {"chain": True, "recorded_only": True, **window},
         {"recorded_only": True, **inside}),
    ):
        body = await w.funnel(pipeline, **ask)
        assert read_out(body) == model.answer(halves, dice.records, top=top, **how), (seed, ask)
        # The same question gives the same answer.
        assert await w.funnel(pipeline, **ask) == body
        await w.check_every_list(pipeline, body, **ask)
