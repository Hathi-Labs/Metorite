"""R8 — the mirror keeps the moves (CRX rung 7a, task 6145).

Spec: ``project-docs/specs/crm_complete.md`` §13, "7a". Code:
``crm_sync/engine.py`` (``_stage_held``, ``_keep_move``), the mirror statements
of ``routes/crm/pipeline.py``, and ``run_mirror`` of ``routes/crm/zoho_history.py``.

Zoho is the fake of ``test_crm_sync_engine_r8.py``, with a Stage_History door.
No test calls the network.

What this proves against a REAL Postgres, as the role with no BYPASSRLS, with
two orgs:

1. One change of a stage in Zoho is one row. A first sight, a second sync, a
   full read and a start over add none. Back and forth gives each move.
2. With the flag off, the sync writes no move and sends no SQL of the slice.
3. A crash loses the record and its move together, and the next run writes both.
4. A rename of a stage in Zoho is no move.
5. The history takes the place of what the sync saw: one real move is one row.
6. A rate limit, the budget or 200 deals stop the job, and the next run goes on.
7. The job needs a gate of its own. Zoho gets GET only.
8. No screen of a Mirror org changes. A Native org gets no row.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.crm_sources.base import RateLimited
from gateway.crm_sync import engine
from gateway.routes.crm import pipeline
from gateway.routes.crm import zoho_history as job
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_sync_engine_r8 import (  # noqa: F401 — fixtures
    ZOHO_A,
    ZOHO_B,
    _admin,
    _call,
    _connect,
    _count,
    _q,
    _transport,
    ns,
    stamp,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
#: Stage words of the picklist of the fake.
QUALIFY, WON, GONE = "Qualify", "Won It", "Gone"
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def at(minute: int) -> datetime:
    return T0 + timedelta(minutes=minute)


# ── The fixture and its helpers ─────────────────────────────────────────────


class History:
    """The Stage_History door of the fake Zoho: the rows of a deal, oldest first."""

    def __init__(self) -> None:
        self.rows: dict[str, list[tuple[str, int]]] = {}
        self.read: list[str] = []
        #: The number of good answers before a 429.
        self.limit: int | None = None
        #: Called before an answer, with the Zoho id of the deal.
        self.before: Any = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        deal = request.url.path.split("/")[-2]
        if self.limit is not None and len(self.read) >= self.limit:
            return httpx.Response(429)
        if self.before is not None:
            self.before(deal)
        self.read.append(deal)
        rows = [{"Stage": s, "Modified_Time": stamp(m)}
                for s, m in reversed(self.rows.get(deal, []))]
        page, per = (int(request.url.params[k]) for k in ("page", "per_page"))
        part = rows[(page - 1) * per: page * per]
        if page > 1:
            self.read.pop()
        if not part:
            return httpx.Response(204)
        return httpx.Response(200, json={
            "data": part, "info": {"more_records": page * per < len(rows)}})


def _flags(monkeypatch: pytest.MonkeyPatch, journey: str = "", history: str = "") -> None:
    for name, value in (("crm_mirror_journey_orgs", journey),
                        ("crm_mirror_history_orgs", history)):
        monkeypatch.setattr(get_settings(), name, value, raising=False)


@pytest.fixture
async def mj(ns, monkeypatch):  # noqa: F811 — a fixture
    """Org A and org B mirror a Zoho each. The moves are on for A. Each Zoho has
    one deal and one lead, and the first import is done."""
    history = History()
    plain = {}
    for z in (ZOHO_A, ZOHO_B):
        plain[z] = z.handle

        def handle(request: httpx.Request, z: Any = z) -> httpx.Response:
            if request.url.path.endswith("/Stage_History"):
                z.requests.append(request)
                return history.answer(request)
            return plain[z](request)

        monkeypatch.setattr(z, "handle", handle)
        z.add("Deals", f"{z.tag}d1", 1, Deal_Name="Big", Stage=QUALIFY)
        z.add("Leads", f"{z.tag}l1", 1, Last_Name="Ann", Lead_Status="Fresh")
    _flags(monkeypatch, str(ns.org_a))
    ns.h = history
    for org, z in ((ns.org_a, ZOHO_A), (ns.org_b, ZOHO_B)):
        await _connect(ns, org, z)
        assert (await engine.run_org(org)).status == "ok"
    yield ns
    for org in (ns.org_a, ns.org_b):
        for table in ("crm_status_changes", "crm_pipelines", "crm_source_profiles"):
            _exec(ns, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _set(z: Any, module: str, ident: str, minute: int, **fields: Any) -> None:
    """A person changes a record in Zoho."""
    (row,) = [r for r in z.data[module] if r["id"] == ident]
    row.update(Modified_Time=stamp(minute), **fields)


async def _sync(p: Any, org: str | None = None, status: str = "ok") -> Any:
    done = await engine.run_org(org or p.org_a, credit_budget=500)
    assert done.status == status, done
    return done


async def _stage(p: Any, stage: str, minute: int) -> None:
    _set(ZOHO_A, "Deals", "Ad1", minute, Stage=stage)
    await _sync(p)


def _rows(p: Any, org: str | None = None) -> list[Any]:
    return _q(p, "SELECT * FROM crm_status_changes WHERE organization_id = CAST(:o AS uuid) "
                 "ORDER BY changed_at, (event <> 'entered'), id", o=org or p.org_a)


def _path(p: Any, org: str | None = None) -> list[tuple[Any, ...]]:
    return [(r.from_status, r.to_status, r.origin) for r in _rows(p, org)]


def _deal(p: Any, ext: str = "Ad1") -> Any:
    (row,) = _q(p, "SELECT d.*, s.name AS stage FROM crm_deals d JOIN crm_deal_statuses s "
                   "ON s.id = d.status_id WHERE d.ext_id = :e", e=ext)
    return row


def _forget(p: Any) -> None:
    """The next run reads everything again, as the first import does."""
    _exec(p, "DELETE FROM crm_sync_cursors WHERE organization_id = CAST(:o AS uuid)", o=p.org_a)


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_mirror_journey_r8.py" in r8_lists.must_run()


def test_no_timer_and_no_route_starts_the_history_job() -> None:
    """The owner starts it, from the script. The files that start a job of the CRM."""
    gateway = _ROOT / "apps/services/gateway/gateway"
    for name in ("crm_sync/scheduler.py", "crm_sync/engine.py", "routes/crm/sync.py",
                 "routes/crm/admin.py", "routes/crm/import_job.py", "main.py"):
        assert "run_mirror" not in (gateway / name).read_text(encoding="utf-8"), name
    assert "run_mirror(" in (_ROOT / "scripts/crm_zoho_history.py").read_text(encoding="utf-8")


# ── Part 1: the moves of now ────────────────────────────────────────────────


class TestTheSync:

    async def test_the_first_sight_is_no_move(self, mj) -> None:
        assert _rows(mj) == []

    async def test_one_change_is_one_row(self, mj) -> None:
        p = mj
        before = _deal(p)
        await _stage(p, WON, 20)
        (row,) = _rows(p)
        after = _deal(p)
        assert (row.event, row.from_status, row.to_status, row.changed_at) == (
            "move", QUALIFY, WON, at(20))
        assert (str(row.entity_id), row.entity_type, row.origin, row.changed_by) == (
            str(after.id), "deal", "mirror", "zoho-mirror")
        assert (row.from_status_id, row.to_status_id, row.to_kind, row.pipeline_id) == (
            before.status_id, after.status_id, "won", after.pipeline_id)
        assert row.dwell_seconds is None
        await _sync(p)
        await _sync(p)
        assert len(_rows(p)) == 1

    async def test_a_lead_moves_too(self, mj) -> None:
        _set(ZOHO_A, "Leads", "Al1", 20, Lead_Status="Called")
        await _sync(mj)
        (row,) = _rows(mj)
        assert (row.entity_type, row.from_status, row.to_status) == ("lead", "Fresh", "Called")

    async def test_back_and_forth_gives_each_move(self, mj) -> None:
        for n, stage in enumerate((WON, QUALIFY, WON, QUALIFY)):
            await _stage(mj, stage, 20 + n)
        assert [(r.from_status, r.to_status, r.dwell_seconds) for r in _rows(mj)] == [
            (QUALIFY, WON, None), (WON, QUALIFY, 60), (QUALIFY, WON, 60), (WON, QUALIFY, 60)]

    async def test_the_time_is_the_stage_time_of_zoho(self, mj) -> None:
        """A person moved the deal, and changed its amount an hour later."""
        _set(ZOHO_A, "Deals", "Ad1", 80, Stage=WON, Amount=5,
             Stage_Modified_Time=stamp(20))
        await _sync(mj)
        assert _rows(mj)[0].changed_at == at(20)

    async def test_an_old_stage_time_is_not_the_time_of_the_move(self, mj) -> None:
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON, Stage_Modified_Time=stamp(0))
        await _sync(mj)
        assert _rows(mj)[0].changed_at == at(20)

    async def test_an_edit_is_no_move(self, mj) -> None:
        _set(ZOHO_A, "Deals", "Ad1", 20, Amount=7)
        await _sync(mj)
        assert _deal(mj).amount == 7 and _rows(mj) == []

    async def test_a_full_read_adds_none(self, mj) -> None:
        await _stage(mj, WON, 20)
        _forget(mj)
        await _sync(mj)
        assert len(_rows(mj)) == 1

    async def test_our_repair_of_a_stage_is_no_move(self, mj) -> None:
        """The stage here changes, and Zoho changed nothing. A full read then
        puts each record in its right stage."""
        p = mj
        _exec(p, "UPDATE crm_deals SET status_id = (SELECT id FROM crm_deal_statuses WHERE "
                 "name = :n AND organization_id = CAST(:o AS uuid)) "
                 "WHERE organization_id = CAST(:o AS uuid)", n=GONE, o=p.org_a)
        _forget(p)
        await _sync(p)
        assert _deal(p).stage == QUALIFY and _rows(p) == []

    async def test_a_start_over_adds_none(self, mj) -> None:
        p = mj
        await _stage(p, WON, 20)
        for table in ("crm_status_changes", "crm_deals", "crm_leads", "crm_sync_cursors"):
            _exec(p, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=p.org_a)
        await _sync(p)
        assert _deal(p).stage == WON and _rows(p) == []

    async def test_a_record_with_no_stage_is_no_move(self, mj) -> None:
        await _stage(mj, None, 20)
        assert _deal(mj).stage == engine.UNKNOWN_STATUS
        await _stage(mj, WON, 21)
        assert _rows(mj) == []

    async def test_a_hidden_change_time_still_gives_the_move(self, mj) -> None:
        ZOHO_A.hide.add("Deals")
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON)
        _forget(mj)
        before = datetime.now(UTC) - timedelta(minutes=5)
        await _sync(mj)
        (row,) = _rows(mj)
        assert (row.to_status, row.changed_at > before) == (WON, True)
        _forget(mj)
        await _sync(mj)
        assert len(_rows(mj)) == 1

    async def test_a_deleted_record_keeps_its_rows_and_one_that_comes_back_adds_none(
        self, mj,
    ) -> None:
        p = mj
        await _stage(p, WON, 20)
        (kept,) = [r for r in ZOHO_A.data["Deals"] if r["id"] == "Ad1"]
        ZOHO_A.drop("Deals", "Ad1", tombstone=True)
        # The deleted list is read once an hour.
        _exec(p, "UPDATE crm_sync_cursors SET last_pulled_at = last_pulled_at - interval '2 days', "
                 "cursor_state = NULL WHERE module = 'zoho:deal:deleted'")
        await _sync(p)
        assert _count(p, "crm_deals", p.org_a) == 0 and len(_rows(p)) == 1
        ZOHO_A.tombstones["Deals"].clear()
        ZOHO_A.data["Deals"].append({**kept, "Modified_Time": stamp(30), "Stage": GONE})
        await _sync(p)
        assert _deal(p).stage == GONE and len(_rows(p)) == 1

    async def test_a_converted_lead(self, mj) -> None:
        p = mj
        _set(ZOHO_A, "Leads", "Al1", 20, Lead_Status="Done", **{
            "Converted__s": True, "Converted_Date_Time": stamp(20),
            "Converted_Deal": {"id": "Ad1", "name": "Big"}})
        await _sync(p)
        await _sync(p)
        assert _path(p) == [("Fresh", "Done", "mirror")]
        (lead,) = _q(p, "SELECT converted_at FROM crm_leads WHERE ext_id = 'Al1'")
        assert lead.converted_at is not None

    async def test_two_orgs_and_the_flag_of_one(self, mj) -> None:
        p = mj
        for z in (ZOHO_A, ZOHO_B):
            _set(z, "Deals", f"{z.tag}d1", 20, Stage=WON)
        await _sync(p)
        await _sync(p, p.org_b)
        assert len(_rows(p)) == 1 and _rows(p, p.org_b) == []

    async def test_off_sends_no_sql_of_the_slice(self, mj, monkeypatch) -> None:
        _flags(monkeypatch)
        monkeypatch.setattr(engine, "_STAGE_HELD_SQL", "SELECT broken")

        async def broken(*_a: Any, **_k: Any) -> None:
            raise AssertionError("the flag is off")

        for name in ("record_mirror_move", "fold_mirror_stage"):
            monkeypatch.setattr(pipeline, name, broken)
        done = None
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON)
        _forget(mj)
        done = await _sync(mj)
        assert done.counts["deals"]["failed"] == 0
        assert _deal(mj).stage == WON and _rows(mj) == []

    async def test_a_crash_takes_the_record_and_the_move(self, mj, monkeypatch) -> None:
        p, real, wrote = mj, pipeline.record_mirror_move, []

        async def crash(db: Any, *a: Any, **k: Any) -> bool:
            wrote.append(await real(db, *a, **k))
            raise KeyboardInterrupt

        monkeypatch.setattr(pipeline, "record_mirror_move", crash)
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON)
        with pytest.raises(KeyboardInterrupt):
            await engine.run_org(p.org_a, credit_budget=500)
        assert wrote == [True]
        assert _deal(p).stage == QUALIFY and _rows(p) == []
        monkeypatch.setattr(pipeline, "record_mirror_move", real)
        _exec(p, "UPDATE crm_sync_runs SET status = 'failed', finished_at = now() "
                 "WHERE status = 'running'")
        await _sync(p)
        assert _deal(p).stage == WON and len(_rows(p)) == 1

    async def test_a_log_that_fails_keeps_the_record(self, mj, monkeypatch) -> None:
        monkeypatch.setattr(pipeline, "MIRROR_ACTOR", None)  # the column is NOT NULL
        done = None
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON)
        done = await _sync(mj)
        assert done.counts["deals"]["failed"] == 0
        assert _deal(mj).stage == WON and _rows(mj) == []


class TestARename:
    """Zoho renames the stage "Qualify" to "Qualified"."""

    @pytest.fixture
    def named(self, mj, monkeypatch):
        """The picklist has ids, and each run reads it."""
        self.label = QUALIFY

        def fields(module: str) -> list[dict[str, Any]]:
            if module != "Deals":
                return []
            return [{"api_name": "Stage", "data_type": "picklist", "pick_list_values": [
                {"id": str(n), "actual_value": name, "display_value": name,
                 "sequence_number": n, "forecast_category": {"name": kind}}
                for n, (name, kind) in enumerate(
                    ((self.label, "Pipeline"), (WON, "Closed Won"), (GONE, "Closed Lost")), 1)]}]

        monkeypatch.setattr(ZOHO_A, "_fields", fields)
        self.due = True
        real = engine._discovery_due
        monkeypatch.setattr(engine, "_discovery_due", lambda ctx: self.due and real(ctx))
        return mj

    def _stale(self, p: Any) -> None:
        """The list of the stages is due again."""
        _exec(p, "DELETE FROM crm_source_profiles WHERE organization_id = CAST(:o AS uuid)",
              o=p.org_a)

    async def _read_list(self, p: Any) -> None:
        """The read of the stages alone, as a run does it."""
        handle = await engine.acquire(p.org_a)
        ctx = engine._Ctx(handle, should_stop=lambda: False, credit_budget=500)
        await engine._field_defs(ctx, ("deal",), statuses_only=True)
        _exec(p, "UPDATE crm_sync_runs SET status = 'ok', finished_at = now() "
                 "WHERE status = 'running'")

    async def test_the_list_first(self, named) -> None:
        p = named
        await self._read_list(p)
        self.label = "Qualified"
        await self._read_list(p)
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage="Qualified")
        await _sync(p)
        assert _deal(p).stage == "Qualified" and _rows(p) == []

    async def test_a_record_first(self, named) -> None:
        """The record comes with the new name before the list does. The list
        then takes the false move back, and the real one after it stays."""
        p = named
        await self._read_list(p)
        first = _deal(p).status_id
        self.due, self.label = False, "Qualified"
        await _stage(p, "Qualified", 20)
        await _stage(p, WON, 21)
        assert [x[:2] for x in _path(p)] == [(QUALIFY, "Qualified"), ("Qualified", WON)]
        await self._read_list(p)
        (row,) = _rows(p)
        assert (row.from_status, row.to_status, row.from_status_id) == ("Qualified", WON, first)


class TestNothingChangesOnAScreen:

    async def test_the_reads_of_a_mirror_org(self, mj, monkeypatch) -> None:
        p = mj
        for flag in ("crm_funnel_orgs", "crm_journey_strip_orgs", "crm_stage_time_orgs"):
            monkeypatch.setattr(get_settings(), flag, "*", raising=False)
        user, deal = _admin("admin@crm-sync.test", p.org_a), str(_deal(p).id)
        paths = ("/crm/reports/funnel", "/crm/reports/pipeline", "/crm/reports/win-loss",
                 "/crm/reports/funnel/v2?pipeline=leads", f"/crm/deals/{deal}/journey",
                 f"/crm/deals/{deal}/timeline", "/crm/pipeline?entity=deals")


        async def read() -> dict[str, Any]:
            out = {}
            for path in paths:
                got = await _call(user, "GET", path)
                body = got.json()
                body.pop("since", None)  # the clock of the read
                out[path] = (got.status_code, body)
            return out

        await _stage(p, WON, 20)
        shown = await read()
        assert shown[paths[0]][0] == shown[paths[5]][0] == 200, shown
        assert (shown[paths[3]][0], shown[paths[4]][0]) == (409, 409), shown
        assert shown[paths[0]][1]["transitions"] == 0
        await _add_history(p, deal)
        assert len(_rows(p)) == 2
        assert await read() == shown
        _exec(p, "DELETE FROM crm_status_changes")
        assert await read() == shown

    async def test_the_basis_of_a_move(self, mj, monkeypatch) -> None:
        """After 7b or a switch to Native, a move of the sync is an estimate and
        a move of the history is recorded."""
        p = mj
        await _stage(p, WON, 20)
        await _add_history(p, str(_deal(p).id))
        _exec(p, "UPDATE crm_settings SET mode = 'native' "
                 "WHERE organization_id = CAST(:o AS uuid)", o=p.org_a)
        monkeypatch.setattr(get_settings(), "crm_journey_strip_orgs", "*", raising=False)
        got = await _call(_admin("admin@crm-sync.test", p.org_a), "GET",
                          f"/crm/deals/{_deal(p).id}/journey")
        assert got.status_code == 200, got.text
        assert [(i["stage"], i["basis"]) for i in got.json()["items"]
                if i["kind"] == "stage"][1:] == [(QUALIFY, "recorded"), (WON, "estimated")]

    async def test_a_native_org_gets_no_row(self, mj) -> None:
        p = mj
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON)
        _exec(p, "UPDATE crm_settings SET mode = 'native' "
                 "WHERE organization_id = CAST(:o AS uuid)", o=p.org_a)
        with pytest.raises(engine.NotConnected):
            await engine.run_org(p.org_a)
        assert _rows(p) == []


async def _add_history(p: Any, deal: str) -> None:
    """A move of the history, before the move of the sync."""
    async with tenant_session(p.org_a) as db:
        assert await pipeline.write_zoho_moves(
            db, p.org_a, [(deal, GONE, QUALIFY, at(5), 60)]) == 1


# ── Part 2: the old history ─────────────────────────────────────────────────


@pytest.fixture
def mh(mj, monkeypatch):
    """The history is open for org A."""
    _flags(monkeypatch, str(mj.org_a), str(mj.org_a))
    return mj


async def _read(p: Any, *, max_calls: int = 1000, **over: Any) -> job.Report:
    source = await job.open_source(
        p.org_a, transport=httpx.MockTransport(_transport), max_calls=max_calls, mirror=True)

    async def no_wait(_s: float) -> None:
        return None

    source._sleep = no_wait
    return await job.run_mirror(p.org_a, source, pause_s=0, **{"apply": True, **over})


def _state(p: Any) -> dict[str, Any]:
    found = _q(p, "SELECT cursor_state FROM crm_sync_cursors WHERE module = :m "
                  "AND organization_id = CAST(:o AS uuid)", m=job.MIRROR_STATE, o=p.org_a)
    return found[0][0] if found else {}


#: The history of the deal Ad1, and what it makes.
ROWS = [(GONE, 1), (QUALIFY, 2), (WON, 19)]
MADE = [(None, GONE, "zoho_history"), (GONE, QUALIFY, "zoho_history"),
        (QUALIFY, WON, "zoho_history")]


class TestTheGate:

    @pytest.mark.parametrize(("journey", "history"), [("", "A"), ("A", ""), ("A", "*"), ("A", "B")])
    async def test_closed(self, mj, monkeypatch, journey, history) -> None:
        ids = {"A": str(mj.org_a), "B": str(mj.org_b)}
        _flags(monkeypatch, ids.get(journey, journey), ids.get(history, history))
        calls = len(ZOHO_A.requests)
        with pytest.raises(job.Refused):
            await _read(mj)
        with pytest.raises(job.Refused):
            await job.plan_mirror(mj.org_a)
        assert len(ZOHO_A.requests) == calls

    async def test_the_job_of_a_native_org_stays_closed_for_a_mirror(self, mh, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "*", raising=False)
        with pytest.raises(job.Refused, match="is a Zoho mirror"):
            await job.plan(mh.org_a)
        with pytest.raises(job.Refused, match="its own Zoho account"):
            await job.open_source(mh.org_a, server_account=True, mirror=True)

    async def test_a_native_org_is_refused(self, mh) -> None:
        _exec(mh, "UPDATE crm_settings SET mode = 'native' "
                  "WHERE organization_id = CAST(:o AS uuid)", o=mh.org_a)
        with pytest.raises(job.Refused, match="is not a Zoho mirror"):
            await _read(mh)


class TestTheHistory:

    async def test_it_takes_the_place_of_what_the_sync_saw(self, mh) -> None:
        p = mh
        await _stage(p, WON, 20)
        assert _path(p) == [(QUALIFY, WON, "mirror")]
        p.h.rows["Ad1"] = ROWS
        told = await _read(p)
        assert _path(p) == MADE
        assert [r.changed_at for r in _rows(p)] == [at(1), at(2), at(19)]
        assert [r.dwell_seconds for r in _rows(p)] == [None, 60, 17 * 60]
        assert (told.counts[job.MOVES], told.counts[job.TAKEN], told.history_done) == (2, 1, True)
        await _sync(p)
        await _read(p, restart=True)
        assert _path(p) == MADE
        # A move after it, and the next read.
        await _stage(p, GONE, 30)
        assert _path(p) == [*MADE, (WON, GONE, "mirror")]
        p.h.rows["Ad1"] = [*ROWS, (GONE, 29)]
        await _read(p, restart=True)
        assert _path(p) == [*MADE, (WON, GONE, "zoho_history")]
        assert _rows(p, p.org_b) == []

    async def test_zoho_gets_get_only(self, mh) -> None:
        mh.h.rows["Ad1"] = [(GONE, 1), (QUALIFY, 2)]
        calls = len(ZOHO_A.requests)
        await _read(mh)
        assert {(r.method, r.url.path) for r in ZOHO_A.requests[calls:]} == {
            ("GET", "/crm/v2/Deals"), ("GET", "/crm/v2/Deals/Ad1/Stage_History")}
        assert not [r for r in ZOHO_B.requests if "Stage_History" in r.url.path]

    async def test_a_move_that_the_sync_did_not_see_yet(self, mh) -> None:
        """Zoho is at "Won It", and the CRM still shows "Qualify"."""
        p = mh
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=WON)
        p.h.rows["Ad1"] = ROWS
        told = await _read(p)
        assert _path(p) == MADE[:2] and told.counts[job.LATE] == 1
        await _sync(p)
        assert _path(p) == [*MADE[:2], (QUALIFY, WON, "mirror")]

    async def test_a_deal_whose_history_never_reached_the_stage(self, mh) -> None:
        _set(ZOHO_A, "Deals", "Ad1", 20, Stage=GONE)
        mh.h.rows["Ad1"] = [(WON, 1), (GONE, 2)]
        told = await _read(mh)
        assert _rows(mh) == [] and told.counts[job.BEHIND] == 1

    async def test_a_history_with_fewer_moves_than_the_sync_saw(self, mh) -> None:
        for n, stage in enumerate((WON, QUALIFY, WON)):
            await _stage(mh, stage, 20 + n)
        before = _path(mh)
        mh.h.rows["Ad1"] = [(QUALIFY, 1), (WON, 22)]
        told = await _read(mh)
        assert _path(mh) == before and told.counts[job.FEWER] == 1

    async def test_a_deal_that_changes_during_the_read(self, mh) -> None:
        p = mh
        await _stage(p, WON, 20)
        before = _path(p)
        p.h.rows["Ad1"] = ROWS
        deal = str(_deal(p).id)

        def moved(_deal_id: str) -> None:
            _exec(p, "UPDATE crm_deals SET status_id = (SELECT id FROM crm_deal_statuses "
                     "WHERE name = :n AND organization_id = CAST(:o AS uuid)) "
                     "WHERE id = CAST(:d AS uuid)", n=GONE, o=p.org_a, d=deal)

        p.h.before = moved
        told = await _read(p)
        assert _path(p) == before and told.counts[job.CHANGED] == 1

    async def test_a_deal_that_the_sync_holds(self, mh) -> None:
        """The job waits for no lock, so it cannot stop the sync."""
        p = mh
        await _stage(p, WON, 20)
        p.h.rows["Ad1"] = ROWS
        with p.admin_engine.connect() as c, c.begin():
            c.execute(text("SELECT 1 FROM crm_deals WHERE ext_id = 'Ad1' FOR UPDATE"))
            told = await _read(p)
        assert told.counts[job.CHANGED] == 1 and _path(p) == [(QUALIFY, WON, "mirror")]

    async def test_a_dry_run_writes_nothing(self, mh) -> None:
        p = mh
        await _stage(p, WON, 20)
        p.h.rows["Ad1"] = ROWS
        dry = await _read(p, apply=False)
        assert _path(p) == [(QUALIFY, WON, "mirror")] and "after" not in _state(p)
        wet = await _read(p)
        assert dry.counts == wet.counts

    async def test_the_undo(self, mh) -> None:
        p = mh
        p.h.rows["Ad1"] = [(GONE, 1), (QUALIFY, 2)]
        await _read(p)
        assert (await job.undo(p.org_a, mirror=True)).counts[job.ROWS] == 2 == len(_rows(p))
        await job.undo(p.org_a, apply=True, mirror=True)
        assert _rows(p) == []
        await _read(p)
        assert len(_rows(p)) == 2
        with pytest.raises(job.Refused):
            await job.undo(p.org_a, apply=True)

    async def test_a_crash_in_the_middle(self, mh, monkeypatch) -> None:
        """The moves of the sync come back, and the place does not move."""
        p = mh
        await _stage(p, WON, 20)
        p.h.rows["Ad1"] = ROWS
        real = pipeline.write_zoho_moves

        async def crash(db: Any, *a: Any) -> int:
            await real(db, *a)
            raise RuntimeError

        monkeypatch.setattr(pipeline, "write_zoho_moves", crash)
        with pytest.raises(RuntimeError):
            await _read(p)
        assert _path(p) == [(QUALIFY, WON, "mirror")] and "after" not in _state(p)
        monkeypatch.setattr(pipeline, "write_zoho_moves", real)
        await _read(p)
        assert _path(p) == MADE


class TestTheRuns:

    @pytest.fixture
    async def many(self, mh):
        """Six deals, each with one move."""
        for n in range(2, 7):
            ZOHO_A.add("Deals", f"Ad{n}", n, Deal_Name="x", Stage=QUALIFY)
        await _sync(mh)
        for n in range(1, 7):
            mh.h.rows[f"Ad{n}"] = [(GONE, 1), (QUALIFY, 2)]
        return mh

    async def test_two_hundred_deals_a_run(self, many, monkeypatch) -> None:
        assert job.MIRROR_DEALS == 200
        monkeypatch.setattr(job, "MIRROR_DEALS", 4)
        plan = await job.plan_mirror(many.org_a)
        assert (plan.deals, plan.need, plan.counts[job.LEFT]) == (6, 5, 2)
        one = await _read(many)
        assert (len(many.h.read), one.counts[job.LEFT], one.history_done) == (4, 2, False)
        two = await _read(many)
        assert (len(many.h.read), two.counts[job.LEFT], two.history_done) == (6, 0, True)
        assert len(set(many.h.read)) == 6 and len(_rows(many)) == 12
        await _read(many)
        assert len(many.h.read) == 6

    async def test_a_rate_limit_stops_it_and_the_next_run_goes_on(self, many) -> None:
        many.h.limit = 3
        with pytest.raises(job.Stopped, match="rate limit"):
            await _read(many)
        assert len(_rows(many)) == 6
        with pytest.raises(job.Stopped):
            await _read(many)
        assert len(_rows(many)) == 6
        many.h.limit = None
        told = await _read(many)
        assert len(_rows(many)) == 12 and len(set(many.h.read)) == len(many.h.read) == 6
        assert told.history_done

    async def test_the_read_budget_of_the_day(self, many, monkeypatch) -> None:
        monkeypatch.setattr(job, "daily_budget", lambda _profile: 4)
        with pytest.raises(job.Stopped, match="limit of calls"):
            await _read(many)
        assert (len(many.h.read), [n for _at, n in _state(many)["spent"]]) == (3, [4])
        with pytest.raises(job.Refused, match="read budget"):
            await _read(many)
        old = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        _exec(many, "UPDATE crm_sync_cursors SET cursor_state = jsonb_set(cursor_state, "
                    "'{spent,0,0}', to_jsonb(CAST(:t AS text))) WHERE module = :m",
              t=old, m=job.MIRROR_STATE)
        assert (await _read(many)).history_done
        assert len(many.h.read) == 6

    async def test_the_reserve_of_the_customer(self, many, monkeypatch) -> None:
        async def low(_source: Any) -> None:
            raise RateLimited("few calls left", tries=0)

        monkeypatch.setattr(job, "_floor", low)
        with pytest.raises(job.Stopped, match="rate limit"):
            await _read(many)
        assert len(many.h.read) == 1

    async def test_the_flag_goes_off_during_a_run(self, many, monkeypatch) -> None:
        many.h.before = lambda _d: _flags(monkeypatch, str(many.org_a))
        with pytest.raises(job.Refused):
            await _read(many)
        assert _rows(many) == []


# ── The command ─────────────────────────────────────────────────────────────


def _script() -> Any:
    spec = importlib.util.spec_from_file_location("z7a", _ROOT / "scripts/crm_zoho_history.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("more", [["--server-account"], ["--only", "links"], ["--record", "x"]])
def test_the_command_refuses(more) -> None:
    org = "11111111-1111-1111-1111-111111111111"
    assert _script().main(["--org", org, "--mirror", *more]) == 2


async def test_the_command_says_what_it_read(mh, capsys, monkeypatch) -> None:
    import argparse

    real = job.open_source
    monkeypatch.setattr(job, "open_source", lambda org, **more: real(
        org, transport=httpx.MockTransport(_transport), **more))
    mh.h.rows["Ad1"] = [(GONE, 1), (QUALIFY, 2)]
    args = argparse.Namespace(
        mirror=True, undo=False, plan=False, apply=True, restart=False, batch=50,
        max_calls=1000, pause=0, record=None, only=None, server_account=False, after=job.START)
    assert await _script().run(args, str(mh.org_a)) == 0
    out = capsys.readouterr().out
    assert "Moves written: 1" in out and "Each deal was read" in out
    assert "ACCESS" not in out and "REFRESH" not in out
    args.undo = True
    assert await _script().run(args, str(mh.org_a)) == 0
    assert _rows(mh) == []
