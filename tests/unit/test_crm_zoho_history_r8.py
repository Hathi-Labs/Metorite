"""R8 — the read of the Zoho stage history (CRX rung 1b, task 5884).

Spec: ``project-docs/specs/crm_complete.md`` §4, "1b". Code:
``gateway/routes/crm/zoho_history.py``, the Zoho statements of ``pipeline.py``,
``ZohoSource.list_stage_history`` and ``scripts/crm_zoho_history.py``.

Zoho is a fake (``httpx.MockTransport``). ⚠️ So the shape of a Stage_History
row is what Zoho documents, and no live account has confirmed it.

What this proves against a REAL Postgres, as the role with no BYPASSRLS, with
two orgs:

1. A dry run writes nothing, and its counts are the counts of the apply.
2. The apply writes the exact entries, moves and links, and no other row of any table.
3. A re-run adds zero rows. Two runs at one time write each move once.
4. An unknown stage id lands in the report and not in a guess.
5. A Mirror org is refused. No lead and no deal is made or removed.
6. A stop keeps what it wrote, names the last deal, and the next run goes on.
7. Zoho gets GET only. No token reaches a line.
8. The undo takes back its own rows and links only.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.crm_sources.base import OAuthClientConfig, SourceCredential
from gateway.crm_sources.zoho import ZohoSource
from gateway.routes.crm import journey_backfill, pipeline
from gateway.routes.crm import zoho_history as job
from sqlalchemy import text

from tests.unit._crm_fakes import crm_switch_on
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _app_dsn, _exec, _set_mode
from tests.unit.test_crm_journey_backfill_r8 import _everything, _make, _move_row, _stage_name
from tests.unit.test_crm_journey_log_r8 import (  # noqa: F401 — fixtures
    _DB_GATE,
    _entries,
    _flag,
    _lead_stage,
    _moves,
    _record,
    app_engine,
    deal_ns,
    jl,
    ns,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
IMPORT_DAY = datetime(2026, 10, 11, 9, 30, tzinfo=UTC)
#: 10:00 in India is 04:30 UTC.
D1, D2, D3 = "2025-06-01T10:00:00+05:30", "2025-06-03T10:00:00+05:30", "2025-07-01T10:00:00+05:30"
U1, U2, U3 = (datetime(2025, 6, 1, 4, 30, tzinfo=UTC), datetime(2025, 6, 3, 4, 30, tzinfo=UTC),
              datetime(2025, 7, 1, 4, 30, tzinfo=UTC))
DAY = 86_400
SECRETS = ("SECRET-ACCESS", "SECRET-REFRESH", "SECRET-CLIENT")


def _row(stage: Any, at: Any, **more: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4().hex, "Stage": stage, "Modified_Time": at, **more}


class Zoho:
    """The fake account. ``history`` holds the rows of a deal, newest first."""

    def __init__(self) -> None:
        self.deals: dict[str, dict[str, Any]] = {}
        self.history: dict[str, list[dict[str, Any]]] = {}
        self.leads: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str]] = []
        #: The path, to the answer that takes its place.
        self.fail: dict[str, httpx.Response] = {}
        self.headers: dict[str, str] = {}
        self.per_page = 200

    def deal(self, ext_id: str, *rows: dict[str, Any], stage: str | None = None) -> None:
        self.history[ext_id] = list(reversed(rows))
        now = stage or (rows[-1]["Stage"] if rows else "Any")
        self.deals[ext_id] = {"id": ext_id, "Deal_Name": "x", "Stage": now}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if path == "/oauth/v2/token":
            body = parse_qs(request.content.decode())
            assert body["refresh_token"] == ["SECRET-REFRESH"]
            return httpx.Response(200, json={"access_token": "SECRET-ACCESS", "expires_in": 3600})
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Zoho-oauthtoken SECRET-ACCESS"
        for part, answer in self.fail.items():
            if path.endswith(part):
                return answer
        params = request.url.params
        if path.endswith("/Stage_History"):
            rows = self.history[path.split("/")[-2]]
        elif path == "/crm/v2/Deals":
            rows = [self.deals[i] for i in params["ids"].split(",") if i in self.deals]
        elif path == "/crm/v2/Leads":
            assert params["converted"] == "both"
            rows = self.leads
        elif path == "/crm/v8/settings/layouts":
            return httpx.Response(200, json={"layouts": [{"id": "1"}]})
        elif path == "/crm/v8/settings/pipeline":
            return httpx.Response(200, json={"pipeline": [
                {"id": "5", "maps": [{"id": "700", "display_value": "Old Zoho stage"}]}]})
        else:
            raise AssertionError(path)
        page = int(params.get("page", 1))
        size = self.per_page if path.endswith("/Stage_History") else 200
        part = rows[(page - 1) * size:page * size]
        if not part:
            return httpx.Response(204)
        return httpx.Response(200, headers=self.headers, json={
            "data": part, "info": {"more_records": len(rows) > page * size}})

    def source(self, max_calls: int = 1000) -> ZohoSource:
        async def no_wait(_s: float) -> None:
            return None

        return ZohoSource(
            OAuthClientConfig("id", "SECRET-CLIENT", ""),
            SourceCredential("old", "SECRET-REFRESH", datetime(2000, 1, 1, tzinfo=UTC),
                             provider_meta={"accounts_server": "https://accounts.zoho.in",
                                            "api_domain": "https://www.zohoapis.in"}),
            transport=httpx.MockTransport(self), sleep=no_wait, credit_budget=max_calls)

    @property
    def read(self) -> list[str]:
        """The Zoho ids of the deals whose history was read."""
        return [p.split("/")[-2] for _m, p in self.calls if p.endswith("/Stage_History")]


@pytest.fixture
def zo(jl, monkeypatch):  # noqa: F811 — a fixture
    """Org A: four deals and four leads from Zoho, and one deal of its own."""
    p, a, b, z = jl, jl.org_a, jl.org_b, Zoho()
    crm_switch_on(monkeypatch, "*")
    d, ids = p.deal[a], {}
    n = {k: _stage_name(p, a, k) for k in ("new", "qual", "won")}

    def deal(name: str, ext: str | None, key: str, **more: Any) -> str:
        zid = {"ext_source": "zoho", "ext_id": ext, "zoho_id": ext} if ext else {}
        ids[name] = _make(p, "crm_deals", a, name, d[key], IMPORT_DAY,
                          pipeline_id=d["sales"], **zid, **more)
        return ids[name]

    deal("moved", "100", "won")
    z.deal("100", _row(n["new"], D1), _row(n["new"], D1, Amount=9),
           _row(f" {n['qual'].upper()} ", D2), _row(n["won"], D3))
    # The old importer wrote `zoho_id` and no `ext_source`.
    ids["old stage"] = _make(p, "crm_deals", a, "old", d["new"], IMPORT_DAY,
                             pipeline_id=d["sales"], zoho_id="101")
    z.deal("101", _row("A stage that went", D1), _row(n["new"], D2))
    deal("still", "102", "new")
    z.deal("102", _row(n["new"], D1))
    deal("gone", "103", "new")
    deal("own", None, "new")

    def lead(name: str, ext: str, **more: Any) -> None:
        ids[name] = _make(p, "crm_leads", a, name, _lead_stage(p, a, "New"), IMPORT_DAY,
                          zoho_id=ext, **more)

    lead("converted", "200")
    lead("second", "201")
    lead("open", "202")
    lead("no deal", "203")
    z.leads = [
        {"id": "200", "Converted__s": True, "Converted_Deal": {"id": "100", "name": "x"}},
        {"id": "201", "$converted": True, "$converted_detail": {"deal": "100"}},
        {"id": "202"},
        {"id": "203", "Converted__s": True, "Converted_Deal": {"id": "999"}},
        {"id": "204", "Converted__s": True, "Converted_Deal": {"id": "100"}},
    ]
    # Org B holds the same Zoho ids. Nothing of it may change.
    ids["b deal"] = _make(p, "crm_deals", b, "b deal", p.deal[b]["new"], IMPORT_DAY,
                          pipeline_id=p.deal[b]["sales"], zoho_id="100")
    ids["b lead"] = _make(p, "crm_leads", b, "b lead", _lead_stage(p, b, "New"), IMPORT_DAY,
                          zoho_id="200")
    p.ids, p.z, p.n = ids, z, n
    yield p
    for org in (a, b):
        for table in ("crm_deals", "crm_leads"):
            _exec(p, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)


async def _run(p: Any, org: str | None = None, *, max_calls: int = 1000, **over: Any) -> job.Report:
    over.setdefault("record", io.StringIO())
    p.record = over["record"]
    p.record.fileno = lambda: 0
    async with tenant_engine_scope(_app_dsn(p)):
        return await job.run(org or p.org_a, p.z.source(max_calls), pause_s=0, **over)


async def _undo(p: Any, **over: Any) -> job.Report:
    async with tenant_engine_scope(_app_dsn(p)):
        return await job.undo(p.org_a, **over)


@pytest.fixture(autouse=True)
def _no_fsync(monkeypatch):
    monkeypatch.setattr(job.os, "fsync", lambda _fd: None)


def _log(p: Any, name: str) -> list[tuple[Any, ...]]:
    return [(r.from_status, r.to_status, r.changed_at, r.dwell_seconds)
            for r in _moves(p, p.ids[name])]


def _order(p: Any, *names: str) -> list[str]:
    """*names* in the order of the run, which is by id."""
    return sorted(names, key=lambda n: uuid.UUID(str(p.ids[n])))


@_DB_GATE
class TestTheRead:

    async def test_a_dry_run_writes_nothing_and_counts_the_apply(self, zo) -> None:
        before = _everything(zo)
        dry = await _run(zo)
        assert _everything(zo) == before
        wet = await _run(zo, apply=True)
        assert dry.counts == wet.counts and dry.deals == wet.deals == 4
        assert +dry.counts == {
            job.FOUND: 3, job.GONE: 1, job.STILL: 1, job.ENTRIES: 3, job.MOVES: 3,
            job.CONVERTED: 4, job.NO_LEAD: 1, job.NO_DEAL: 1, job.OTHER: 1,
            job.LINK_LEAD: 2, job.LINK_DEAL: 1}
        # Four deals, one batch, and one page of leads. The read of three
        # histories, the probe, the batch and the leads is six: one deal is gone.
        assert (dry.need, dry.calls) == (7, 6)

    async def test_the_apply_writes_the_exact_moves(self, zo) -> None:
        p, d, n = zo, zo.deal[zo.org_a], zo.n
        before = _everything(p)
        await _run(p, apply=True, links=False)
        # Zoho sends the time in its own zone. The stage name takes the case of
        # this CRM. A new amount is no move.
        assert _log(p, "moved") == [(n["new"], n["qual"], U2, 2 * DAY),
                                    (n["qual"], n["won"], U3, 28 * DAY)]
        # A name that this CRM no longer has stays, and it has no id.
        assert _log(p, "old stage") == [("A stage that went", n["new"], U2, 2 * DAY)]
        assert _log(p, "still") == _log(p, "gone") == _log(p, "own") == _log(p, "b deal") == []
        assert [(str(r.from_status_id) if r.from_status_id else None, str(r.to_status_id),
                 r.changed_by, r.origin, str(r.pipeline_id)) for r in
                _moves(p, p.ids["moved"]) + _moves(p, p.ids["old stage"])] == [
            (d["new"], d["qual"], "zoho-history", "zoho_history", d["sales"]),
            (d["qual"], d["won"], "zoho-history", "zoho_history", d["sales"]),
            (None, d["new"], "zoho-history", "zoho_history", d["sales"])]
        after = _everything(p)
        assert after.pop("crm_status_changes") == before.pop("crm_status_changes") + 6
        after.pop("crm_status_changes rows"), before.pop("crm_status_changes rows")
        # No deal and no lead is made, removed or changed.
        assert after == before

    async def test_the_apply_links_the_lead_and_its_deal(self, zo) -> None:
        p, ids = zo, zo.ids
        leads = {k: dict(_record(p, "crm_leads", ids[k])._mapping) for k in ("converted", "open")}
        deal = dict(_record(p, "crm_deals", ids["moved"])._mapping)
        await _run(p, apply=True, history=False)
        for name, to in (("converted", "moved"), ("second", "moved")):
            assert str(_record(p, "crm_leads", ids[name]).converted_deal_id) == ids[to]
        for name in ("no deal", "b lead"):
            assert _record(p, "crm_leads", ids[name]).converted_deal_id is None
        assert _record(p, "crm_deals", ids["b deal"]).lead_id is None
        assert dict(_record(p, "crm_leads", ids["open"])._mapping) == leads["open"]
        # One column changes. So the row does not wait for a push to Zoho.
        leads["converted"]["converted_deal_id"] = uuid.UUID(ids["moved"])
        deal["lead_id"] = uuid.UUID(ids["converted"])
        assert dict(_record(p, "crm_leads", ids["converted"])._mapping) == leads["converted"]
        assert dict(_record(p, "crm_deals", ids["moved"])._mapping) == deal

    async def test_a_link_that_a_person_made_stays(self, zo) -> None:
        p, ids = zo, zo.ids
        _exec(p, "UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid) "
                 "WHERE id = CAST(:l AS uuid)", d=ids["own"], l=ids["converted"])
        told = await _run(p, apply=True, history=False)
        assert told.counts[job.OTHER] == 1
        assert str(_record(p, "crm_leads", ids["converted"]).converted_deal_id) == ids["own"]
        assert str(_record(p, "crm_deals", ids["moved"]).lead_id) == ids["second"]

    async def test_a_deal_that_names_another_lead_keeps_it(self, zo) -> None:
        p, ids = zo, zo.ids
        _exec(p, "UPDATE crm_deals SET lead_id = CAST(:l AS uuid) WHERE id = CAST(:d AS uuid)",
              l=ids["open"], d=ids["moved"])
        told = await _run(p, apply=True, history=False)
        assert told.counts[job.OTHER] == 2 and told.counts[job.LINK_DEAL] == 0
        assert str(_record(p, "crm_deals", ids["moved"]).lead_id) == ids["open"]

    async def test_a_linked_lead_is_no_match_for_a_form(self, zo) -> None:
        """A post of the same person makes a new lead or finds the contact. It
        does not go to a lead that left the list."""
        from gateway.routes.crm import form_deal, form_lead

        p, ids = zo, zo.ids
        _exec(p, "UPDATE crm_leads SET email = 'a@x.test', phone = '9876543210' "
                 "WHERE id = CAST(:l AS uuid)", l=ids["converted"])

        async def found() -> list[bool]:
            async with tenant_engine_scope(_app_dsn(p)), job._tenant_session(p.org_a) as db:
                return [
                    await form_lead.find_match(db, "a@x.test", None) is not None,
                    await form_lead.find_match(db, None, "9876543210") is not None,
                    *[(await db.execute(text(sql), bound)).first() is not None
                      for sql, bound in ((form_deal._LEAD_BY_EMAIL_SQL, {"e": "a@x.test"}),
                                         (form_deal._LEAD_BY_PHONE_SQL, {"k": "9876543210"}),
                                         (form_lead._TWIN_SQL["lead"], {"r": ids["converted"]}))]]

        assert await found() == [True] * 5
        await _run(p, apply=True, history=False)
        assert await found() == [False] * 5

    async def test_a_re_run_adds_zero_rows(self, zo) -> None:
        p = zo
        await _run(p, apply=True)
        before = _everything(p)
        told = await _run(p, apply=True)
        assert _everything(p) == before
        # The deal of the second lead names the first one, so its link is another.
        assert told.counts[job.ALREADY] == 3
        assert (told.counts[job.LINKED], told.counts[job.OTHER]) == (1, 1)
        assert told.counts[job.ENTRIES] == told.counts[job.MOVES] == told.counts[job.LINK_LEAD] == 0

    async def test_a_later_run_adds_a_move_that_zoho_did_not_give_before(self, zo) -> None:
        p, n = zo, zo.n
        await _run(p, apply=True, links=False)
        p.z.deal("102", _row(n["new"], D1), _row(n["qual"], D2))
        p.z.deal("101", _row("A stage that went", D1), _row(n["new"], D2), _row(n["won"], D3))
        told = await _run(p, apply=True, links=False)
        assert (told.counts[job.MOVES], told.counts[job.LATE]) == (2, 0)
        assert [m[1] for m in _log(p, "old stage")] == [n["new"], n["won"]]

    async def test_a_link_that_a_person_makes_in_the_run_stays(self, zo, monkeypatch) -> None:
        p, ids, real = zo, zo.ids, Zoho.__call__

        def answer(self: Zoho, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/Leads"):
                _exec(p, "UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid) "
                         "WHERE id = CAST(:l AS uuid)", d=ids["own"], l=ids["converted"])
            return real(self, request)

        monkeypatch.setattr(Zoho, "__call__", answer)
        told = await _run(p, apply=True, history=False)
        assert told.counts[job.LINK_LEAD] == 1
        assert str(_record(p, "crm_leads", ids["converted"]).converted_deal_id) == ids["own"]

    async def test_two_runs_at_one_time_write_each_move_once(self, zo) -> None:
        p = zo
        both = await asyncio.gather(_run(p, apply=True, links=False),
                                    _run(p, apply=True, links=False))
        assert sum(r.counts[job.MOVES] for r in both) == 3
        assert len(_log(p, "moved")) == 2

    async def test_a_move_of_this_crm_ends_the_part_of_zoho(self, zo) -> None:
        """A move that went to Zoho from here comes back with a later time."""
        p, n = zo, zo.n
        _move_row(p, p.org_a, p.ids["moved"], n["qual"], n["won"],
                  datetime(2025, 6, 20, tzinfo=UTC), "rep@x.test")
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.LATE] == 1
        assert [m[:2] for m in _log(p, "moved")] == [(n["new"], n["qual"]), (n["qual"], n["won"])]

    async def test_the_same_move_of_a_member_is_already_there(self, zo) -> None:
        p, n = zo, zo.n
        _move_row(p, p.org_a, p.ids["moved"], n["new"], n["qual"], U2, "rep@x.test")
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.ALREADY] == 1 and told.counts[job.LATE] == 1

    async def test_each_deal_gets_its_entry_in_its_first_stage(self, zo) -> None:
        """A deal in one stage, and a deal that moved, both came in on day 1.
        Mutation: take the first move -> red."""
        p, d, n = zo, zo.deal[zo.org_a], zo.n
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.ENTRIES] == 3
        for name, stage, key, kind in (
            ("moved", n["new"], "new", "open"), ("still", n["new"], "new", "open"),
            ("old stage", "A stage that went", None, None),
        ):
            (r,) = _entries(p, p.ids[name])
            assert (r.to_status, r.changed_at, r.from_status, r.dwell_seconds) == (
                stage, U1, None, None), name
            assert (str(r.to_status_id) if r.to_status_id else None, r.to_kind) == (
                d[key] if key else None, kind), name
            assert (r.changed_by, r.origin, str(r.pipeline_id), str(r.organization_id)) == (
                "zoho-history", "zoho_history", d["sales"], p.org_a), name
        for name in ("gone", "own", "b deal"):
            assert _entries(p, p.ids[name]) == []

    async def test_an_entry_that_is_there_stays(self, zo) -> None:
        p = zo
        _exec(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                 "to_status, changed_by, event, origin) VALUES (CAST(:o AS uuid), 'deal', "
                 "CAST(:d AS uuid), 'x', 'live', 'entered', 'live')", o=p.org_a, d=p.ids["still"])
        dry = await _run(p, links=False)
        wet = await _run(p, apply=True, links=False)
        assert dry.counts[job.ENTRIES] == wet.counts[job.ENTRIES] == 2
        (r,) = _entries(p, p.ids["still"])
        assert r.origin == "live"

    async def test_the_backfill_then_leaves_the_deal(self, zo) -> None:
        """The order of the runbook: this read, then the command of 4a-b."""
        p = zo
        await _run(p, apply=True)
        async with tenant_engine_scope(_app_dsn(p)):
            told = await journey_backfill.run(p.org_a, apply=True, pause_s=0)
        for name in ("moved", "still"):
            (entry,) = _entries(p, p.ids[name])
            assert entry.changed_at == U1
        assert told.history == 0

    @pytest.mark.parametrize("cutover", [None, "2026-11-01T00:00:00Z"])
    async def test_a_move_of_zoho_after_the_crm_took_over_is_left_out(self, zo, cutover) -> None:
        """The import day, or the day of the switch. Mutation: drop the cut,
        or read one of the two days only -> red."""
        p, n = zo, zo.n
        end = cutover or IMPORT_DAY.isoformat()
        late = "2026-11-02T00:00:00Z" if cutover else "2026-10-12T00:00:00Z"
        _exec(p, "UPDATE crm_settings SET cutover_at = CAST(CAST(:c AS text) AS timestamptz) "
                 "WHERE organization_id = CAST(:o AS uuid)", c=cutover, o=p.org_a)
        p.z.deal("100", _row(n["new"], D1), _row(n["qual"], end), _row(n["won"], late))
        p.z.deal("101", _row(n["new"], late), _row(n["won"], late))
        dry = await _run(p, links=False)
        told = await _run(p, apply=True, links=False)
        _exec(p, "UPDATE crm_settings SET cutover_at = NULL "
                 "WHERE organization_id = CAST(:o AS uuid)", o=p.org_a)
        assert dry.counts == told.counts
        assert [m[:2] for m in _log(p, "moved")] == [(n["new"], n["qual"])]
        # A deal of which Zoho knows nothing from before has no entry at all.
        assert not _log(p, "old stage") and not _entries(p, p.ids["old stage"])
        assert told.counts[job.LATE] == 2
        # The history of "moved" stops at Qualified, and this CRM shows Won.
        assert told.counts[job.BEHIND] == 1

    async def test_a_deal_that_a_person_moved_is_not_behind(self, zo) -> None:
        p, n = zo, zo.n
        _move_row(p, p.org_a, p.ids["moved"], n["qual"], n["won"], IMPORT_DAY, "rep@x.test")
        p.z.deal("100", _row(n["new"], D1), _row(n["qual"], D2))
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.BEHIND] == 0

    async def test_a_write_names_the_organization(self, zo) -> None:
        """The DSN of an operator can bypass RLS. Mutation: drop the org of
        the JOIN of a write -> red."""
        p, n, b = zo, zo.n, zo.ids["b deal"]
        url = p.admin_engine.url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url), job._tenant_session(p.org_a) as db:
            assert await pipeline.write_zoho_moves(
                db, p.org_a, [(b, n["new"], n["qual"], U1, 1)]) == 0
            for apply in (False, True):
                assert await pipeline.write_zoho_entries(
                    db, p.org_a, [(b, n["new"], U1)], apply=apply) == 0


@_DB_GATE
class TestNoGuess:

    async def test_an_unknown_stage_id_lands_in_the_report(self, zo) -> None:
        p, n = zo, zo.n
        p.z.deal("100", _row(n["new"], D1), _row("4567", D2), _row(n["won"], D3))
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.UNKNOWN] == 2 and told.unknown_ids == {"4567"}
        assert _log(p, "moved") == []
        assert "  Stage ids with no name: 4567" in job.lines(told, apply=True)

    async def test_the_pipeline_settings_name_a_stage_id(self, zo) -> None:
        p, n = zo, zo.n
        p.z.deal("100", _row({"id": "700"}, D1), _row("700", D2), _row(n["won"], D3))
        told = await _run(p, apply=True, links=False)
        assert _log(p, "moved") == [("Old Zoho stage", n["won"], U3, 30 * DAY)]
        assert told.old_stages["Old Zoho stage"] == 1
        assert sum(path.endswith("/settings/pipeline") for _m, path in p.z.calls) == 1

    @pytest.mark.parametrize("bad", [
        _row("", D2), _row("New", None), _row("New", "2025-06-01T10:00:00"),
        _row("New", "1970-01-01T00:00:00Z"), _row("New", "2999-01-01T00:00:00Z")])
    async def test_a_row_that_nobody_can_read_skips_the_deal(self, zo, bad) -> None:
        p, n = zo, zo.n
        p.z.deal("100", _row(n["new"], D1), bad, _row(n["won"], D3))
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.UNREADABLE] == 1 and _log(p, "moved") == []

    async def test_a_history_that_ends_elsewhere_skips_the_deal(self, zo) -> None:
        p, n = zo, zo.n
        p.z.deals["100"]["Stage"] = n["qual"]
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.DISAGREES] == 1 and _log(p, "moved") == []

    async def test_a_long_history_is_read_to_its_end(self, zo) -> None:
        p = zo
        p.z.per_page = 2
        await _run(p, apply=True, links=False)
        assert len(_log(p, "moved")) == 2 and p.z.read.count("100") == 2


@_DB_GATE
class TestTheGates:

    @pytest.mark.parametrize("apply", [False, True])
    async def test_a_mirror_org_is_refused(self, zo, apply) -> None:
        _set_mode(zo, zo.org_a, "mirror")
        try:
            with pytest.raises(job.Refused, match="mirror"):
                await _run(zo, apply=apply)
            with pytest.raises(job.Refused, match="mirror"):
                await _undo(zo, apply=apply)
        finally:
            _set_mode(zo, zo.org_a, "native")
        assert zo.z.calls == []

    async def test_a_crm_that_is_off_is_refused(self, zo, monkeypatch) -> None:
        crm_switch_on(monkeypatch, str(zo.org_b))
        with pytest.raises(job.Refused, match="off"):
            await _run(zo)
        assert zo.z.calls == []

    async def test_an_org_off_the_journey_log_is_refused(self, zo, monkeypatch) -> None:
        _flag(monkeypatch, str(zo.org_b))
        with pytest.raises(job.Refused, match="CRM_JOURNEY_LOG_ORGS"):
            await _run(zo, apply=True)
        assert zo.z.calls == []

    async def test_an_unknown_organization_is_refused(self, zo, monkeypatch) -> None:
        _flag(monkeypatch, "*")
        with pytest.raises(job.Refused, match="No organization"):
            await _run(zo, str(uuid.uuid4()))

    async def test_another_zoho_account_is_refused(self, zo) -> None:
        before = _everything(zo)
        zo.z.deals = {}
        for part in ({}, {"history": False}, {"after": zo.ids[_order(zo, "moved", "gone")[-1]]}):
            with pytest.raises(job.Refused, match="wrong account"):
                await _run(zo, apply=True, **part)
        assert _everything(zo) == before and zo.z.read == []

    async def test_an_org_that_goes_to_a_mirror_in_the_run_gets_no_row(self, zo) -> None:
        class Flip(ZohoSource):
            async def list_stage_history(self, ext: str) -> list[dict[str, Any]]:
                _set_mode(zo, zo.org_a, "mirror")
                return await super().list_stage_history(ext)

        src = zo.z.source()
        src.__class__ = Flip
        try:
            async with tenant_engine_scope(_app_dsn(zo)):
                with pytest.raises(job.Refused, match="mirror"):
                    await job.run(zo.org_a, src, apply=True, links=False, pause_s=0)
        finally:
            _set_mode(zo, zo.org_a, "native")
        assert _log(zo, "moved") == []

    async def test_an_apply_of_links_needs_a_record(self, zo) -> None:
        with pytest.raises(ValueError, match="record"):
            await job.run(zo.org_a, zo.z.source(), apply=True)


@_DB_GATE
class TestAStop:

    async def test_a_rate_limit_keeps_the_batch_and_the_next_run_goes_on(self, zo) -> None:
        p = zo
        order = _order(p, "moved", "old stage", "still", "gone")
        ext = {"moved": "100", "old stage": "101", "still": "102"}
        read = [n for n in order if n != "gone"]
        p.z.fail = {f"/{ext[read[1]]}/Stage_History": httpx.Response(429)}
        told = job.Report()
        with pytest.raises(job.Stopped, match="rate limit"):
            await _run(p, apply=True, report=told)
        assert told.counts[job.FOUND] == 1 and not told.history_done and not told.links_done
        # The last deal before the one that Zoho refused, a deal that went too.
        assert told.after == p.ids[order[order.index(read[1]) - 1]]
        assert bool(_log(p, read[0])) == (read[0] != "still")
        assert told.calls == len(p.z.calls) - 1
        p.z.fail, p.z.calls = {}, []
        await _run(p, apply=True, after=told.after)
        assert p.z.read == [ext[n] for n in read[1:]]
        assert len(_log(p, "moved")) == 2 and len(_log(p, "old stage")) == 1

    async def test_the_limit_of_calls_stops_the_run(self, zo) -> None:
        told = job.Report()
        with pytest.raises(job.Stopped, match="limit of calls"):
            await _run(zo, max_calls=2, report=told)
        assert told.calls == 2 and len(zo.z.read) == 0

    async def test_the_reserve_of_the_account_stops_the_run(self, zo) -> None:
        zo.z.headers = {"X-API-CREDITS-REMAINING": "1000"}
        with pytest.raises(job.Stopped, match="rate limit"):
            await _run(zo)
        assert len(zo.z.read) == 1

    async def test_one_deal_that_fails_does_not_stop_the_run(self, zo) -> None:
        p = zo
        p.z.fail = {"/101/Stage_History": httpx.Response(400, json={"code": "INVALID_DATA"})}
        told = await _run(p, apply=True, links=False)
        assert told.counts[job.FAILED] == 1 and told.counts[job.FOUND] == 2 and told.history_done
        assert len(_log(p, "moved")) == 2

    async def test_three_deals_that_fail_stop_the_run(self, zo) -> None:
        told = job.Report()
        zo.z.fail = {"/Stage_History": httpx.Response(400, json={"code": "INVALID_DATA"})}
        with pytest.raises(job.Stopped):
            await _run(zo, report=told)
        assert len(zo.z.read) == 3

    async def test_a_missing_scope_stops_at_the_first_deal(self, zo) -> None:
        zo.z.fail = {"/Stage_History": httpx.Response(
            401, json={"code": "OAUTH_SCOPE_MISMATCH", "message": "invalid oauth scope"})}
        with pytest.raises(job.Stopped, match="may not read"):
            await _run(zo)
        assert len(zo.z.read) == 1

    async def test_a_stop_in_the_leads_keeps_the_history(self, zo) -> None:
        told = job.Report()
        zo.z.fail = {"/Leads": httpx.Response(429)}
        with pytest.raises(job.Stopped):
            await _run(zo, apply=True, report=told)
        assert told.history_done and not told.links_done and len(_log(zo, "moved")) == 2


@_DB_GATE
class TestTheUndo:

    async def test_it_takes_back_its_own_rows_and_links(self, zo) -> None:
        p, ids, n = zo, zo.ids, zo.n
        _move_row(p, p.org_a, ids["own"], n["new"], n["qual"], U1, "rep@x.test")
        _move_row(p, p.org_b, ids["b deal"], n["new"], n["qual"], U1, "zoho-history")
        before = _everything(p)
        await _run(p, apply=True)
        record = p.record.getvalue().splitlines()
        assert len(record) == 3
        mid = _everything(p)
        dry = await _undo(p, record=record)
        assert _everything(p) == mid
        wet = await _undo(p, apply=True, record=record)
        assert dry.counts == wet.counts == {job.ROWS: 6, job.LINK_LEAD: 2, job.LINK_DEAL: 1}
        assert _everything(p) == before
        assert set((await _undo(p, apply=True, record=record)).counts.values()) == {0}

    async def test_a_link_that_a_person_changed_stays(self, zo) -> None:
        p, ids = zo, zo.ids
        await _run(p, apply=True)
        _exec(p, "UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid) "
                 "WHERE id = CAST(:l AS uuid)", d=ids["own"], l=ids["converted"])
        await _undo(p, apply=True, record=p.record.getvalue().splitlines())
        assert str(_record(p, "crm_leads", ids["converted"]).converted_deal_id) == ids["own"]

    async def test_the_record_of_another_org_does_nothing(self, zo) -> None:
        p, ids = zo, zo.ids
        await _run(p, apply=True)
        other = [json.dumps({**json.loads(r), "org": str(p.org_b)})
                 for r in p.record.getvalue().splitlines()]
        told = await _undo(p, apply=True, record=other)
        assert told.counts[job.LINK_LEAD] == 0
        assert _record(p, "crm_leads", ids["converted"]).converted_deal_id is not None

    async def test_a_file_of_something_else_is_refused(self, zo) -> None:
        with pytest.raises(job.Refused, match="record file"):
            await _undo(zo, record=["hello"])

    async def test_without_a_record_the_links_stay(self, zo) -> None:
        await _run(zo, apply=True)
        told = await _undo(zo, apply=True)
        assert told.counts[job.ROWS] == 6 and told.counts[job.LINK_LEAD] == 0


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "crm_zoho_history", _ROOT / "scripts" / "crm_zoho_history.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@_DB_GATE
class TestTheCommand:

    @pytest.fixture
    def cli(self, zo, monkeypatch):
        """Run the command in a thread, with the server's account on the fake."""
        script, real = _script(), job.open_source
        for key, value in {"zoho_client_id": "id", "zoho_client_secret": "SECRET-CLIENT",
                           "zoho_refresh_token": "SECRET-REFRESH",
                           "zoho_accounts_url": "https://accounts.zoho.in",
                           "zoho_api_domain": "https://www.zohoapis.in"}.items():
            monkeypatch.setattr(get_settings(), key, value)

        async def opened(org: str, **kw: Any) -> ZohoSource:
            source = await real(org, **kw, transport=httpx.MockTransport(zo.z))

            async def no_wait(_s: float) -> None:
                return None

            source._sleep = no_wait
            return source

        monkeypatch.setattr(job, "open_source", opened)

        async def go(*args: str) -> int:
            def inside() -> int:
                async def scoped(ns_: Any, org: str) -> int:
                    async with tenant_engine_scope(_app_dsn(zo)):
                        return await real_run(ns_, org)

                real_run = script.run
                monkeypatch.setattr(script, "run", scoped)
                try:
                    return script.main(["--org", str(zo.org_a), "--pause", "0", *args])
                finally:
                    monkeypatch.setattr(script, "run", real_run)

            return await asyncio.to_thread(inside)

        return go

    async def test_the_plan_calls_nobody(self, zo, cli, capsys) -> None:
        assert await cli("--plan") == 0
        assert "about 7" in capsys.readouterr().out and zo.z.calls == []

    async def test_a_native_org_with_no_connection_must_name_the_account(
        self, zo, cli, capsys,
    ) -> None:
        assert await cli() == 2
        assert "--server-account" in capsys.readouterr().err and zo.z.calls == []

    async def test_the_whole_way_and_no_secret_in_a_line(self, zo, cli, capsys, tmp_path) -> None:
        before = _everything(zo)
        file = str(tmp_path / "links.jsonl")
        assert await cli("--server-account") == 0
        assert _everything(zo) == before
        assert await cli("--server-account", "--apply") == 2, "an apply needs its record"
        assert _everything(zo) == before
        assert await cli("--server-account", "--apply", "--record", file) == 0
        assert len(_log(zo, "moved")) == 2
        assert Path(file).stat().st_mode & 0o777 == 0o600
        assert await cli("--undo", "--record", file, "--apply") == 0
        assert _everything(zo) == before
        said = "".join(capsys.readouterr())
        assert "Entry rows written: 3" in said and "Moves written: 3" in said and "Moves to write: 3" in said
        assert not [s for s in SECRETS if s in said]
        assert {m for m, path in zo.z.calls if path != "/oauth/v2/token"} == {"GET"}

    async def test_a_stop_says_how_to_go_on(self, zo, cli, capsys) -> None:
        assert await cli("--server-account", "--only", "history", "--max-calls", "3") == 3
        err = capsys.readouterr().err
        assert "--after " in err and "limit of calls" in err
        assert await cli("--server-account", "--only", "history", "--after",
                         err.split("--after ")[1].strip()) == 0
        zo.z.fail = {"/Leads": httpx.Response(429)}
        assert await cli("--server-account") == 3
        assert "--only links" in capsys.readouterr().err

    async def test_a_deal_that_failed_says_run_again(self, zo, cli, capsys) -> None:
        zo.z.fail = {"/101/Stage_History": httpx.Response(400, json={"code": "INVALID_DATA"})}
        assert await cli("--server-account") == 3
        said = capsys.readouterr()
        assert "did not answer for 1 deals" in said.err and "without --after" in said.err
        assert "Moves to write: 2" in said.out

    async def test_a_dead_sign_in_stops_and_prints_no_secret(
        self, zo, cli, capsys, monkeypatch,
    ) -> None:
        real = Zoho.__call__

        def dead(self: Zoho, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/oauth/v2/token":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return real(self, request)

        monkeypatch.setattr(Zoho, "__call__", dead)
        assert await cli("--server-account") == 3
        said = "".join(capsys.readouterr())
        assert "refused the sign-in" in said and not [s for s in SECRETS if s in said]

    async def test_a_wrong_argument_is_refused(self, zo, cli) -> None:
        assert await cli("--batch", "101") == 2
        assert await cli("--after", "x") == 2
        assert await cli("--plan", "--apply", "--record", "x") == 2
        assert zo.z.calls == []

    async def test_the_own_connection_is_used_and_stays(self, zo, cli, monkeypatch) -> None:
        """A live connection of the org signs in, and no token is stored."""
        from gateway.connections import store

        class Row:
            status = "connected"

        async def get(*_a: Any, **_k: Any) -> Any:
            return Row

        async def load(*_a: Any, **_k: Any) -> SourceCredential:
            return SourceCredential("old", "SECRET-REFRESH", datetime(2000, 1, 1, tzinfo=UTC),
                                    provider_meta={"accounts_server": "https://accounts.zoho.in",
                                                   "api_domain": "https://www.zohoapis.in"})

        monkeypatch.setattr(store, "get", get)
        monkeypatch.setattr(store, "load_credential", load)
        monkeypatch.setattr(job, "zoho_oauth_config",
                            lambda: OAuthClientConfig("id", "SECRET-CLIENT", ""))
        before = _everything(zo)
        assert await cli() == 0
        assert _everything(zo) == before
        Row.status = "needs_reset"
        assert await cli() == 2
