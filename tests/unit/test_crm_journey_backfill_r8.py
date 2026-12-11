"""R8 — the backfill of the journey log (CRX rung 4a-b, H1b, task 6058).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4a-b. H1b". Code:
``gateway/routes/crm/journey_backfill.py``, the backfill statements of
``pipeline.py`` and ``scripts/crm_journey_backfill.py``.

What this proves against a REAL Postgres, as the role with no BYPASSRLS, with
two orgs and one hand-counted fixture (:data:`PLAN`):

1. A dry run writes nothing, and its counts are the counts of the apply.
2. The apply writes the exact row of each dated record, and no other row of any
   table. A record with no date gets none. ⚠️ An import day is never a date.
3. A second run, and a second run at the same moment, write nothing more.
4. The other org, each live entry and each move stay as they are.
5. A record that moves, comes in or goes during the run keeps a true log. A
   batch holds the settings row, so a start over waits for it.
6. It stops for an org off the flag, for a mirror and for an unknown id.
7. The reports give the numbers of before, and a cohort finds the records.
8. It marks the Zoho history moves, and the undo takes its own rows back.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import journey_backfill as job
from gateway.routes.crm import pipeline
from gateway.routes.crm.core import DEALS, LEADS
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _app_dsn, _exec, _q, _set_mode
from tests.unit.test_crm_journey_log_r8 import (  # noqa: F401 — fixtures
    _DB_GATE,
    _deal,
    _entries,
    _flag,
    _lead,
    _lead_pipe,
    _lead_stage,
    _log,
    _moves,
    _numbers,
    _ok,
    _record,
    _rep,
    app_engine,
    deal_ns,
    jl,
    ns,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "crm_journey_backfill.py"

#: The day of the import. No row may ever hold it.
IMPORT_DAY = datetime(2026, 10, 11, 9, 30, tzinfo=UTC)
T1 = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
T2 = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
ZOHO_DAY = "2025-06-01T10:00:00+05:30"
ZOHO_AT = datetime(2025, 6, 1, 4, 30, tzinfo=UTC)
H1, H2 = datetime(2024, 1, 5, tzinfo=UTC), datetime(2024, 2, 5, tzinfo=UTC)

#: The hand count: 8 rows. ``name`` to (kind, pipeline, stage, date).
PLAN: dict[str, tuple[str, str | None, str, datetime]] = {
    "native lead 1": ("lead", None, "New", T1),
    "native lead 2": ("lead", None, "New", T2),
    "web lead": ("lead", "web", "Working", T1),
    "zoho lead": ("lead", None, "New", ZOHO_AT),
    "old zoho lead": ("lead", None, "New", ZOHO_AT),
    "native deal": ("deal", "sales", "new", T1),
    "events deal": ("deal", "events", "intro", T2),
    "moved deal": ("deal", "sales", "won", T1),
}
#: The records with no date: 6 leads and 3 deals.
UNDATED = {
    ("lead", job.NO_LEAD_DATE): 5, ("lead", job.NO_SOURCE_ID): 1,
    ("deal", job.NO_DEAL_DATE): 3,
}


def _make(p: Any, table: str, org: str, name: str, status: str, at: datetime, **more: Any) -> str:
    column = "lead_name" if table == "crm_leads" else "name"
    values = {"organization_id": org, column: name, "status_id": status, "created_at": at,
              "updated_at": at, **more}
    casts = {"organization_id": "uuid", "status_id": "uuid", "pipeline_id": "uuid",
             "custom": "jsonb"}
    binds = ", ".join(f"CAST(:{k} AS {casts[k]})" if k in casts else f":{k}" for k in values)
    return str(_exec(p, f"INSERT INTO {table} ({', '.join(values)}) VALUES ({binds}) RETURNING id",
                     **values).scalar())


def _move_row(p: Any, org: str, deal: str, old: str, new: str, at: datetime, by: str) -> None:
    _exec(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, from_status, "
             "to_status, changed_by, changed_at, dwell_seconds) VALUES (CAST(:o AS uuid), 'deal', "
             "CAST(:d AS uuid), :f, :t, :b, :a, 60)", o=org, d=deal, f=old, t=new, b=by, a=at)


def _stage_name(p: Any, org: str, key: str) -> str:
    return _record(p, "crm_deal_statuses", p.deal[org][key]).name


@pytest.fixture
def old(jl):  # noqa: F811 — a fixture
    """The records of org A from before the journey log: 8 with a date, 9
    with none. Org B holds one lead and one deal."""
    p, a, b = jl, jl.org_a, jl.org_b
    pipe = _lead_pipe(p, a)
    new, working = _lead_stage(p, a, "New"), _lead_stage(p, a, "Working")
    d, ids = p.deal[a], {}

    def lead(name: str, at: datetime = IMPORT_DAY, status: str = new, **more: Any) -> None:
        if "custom" in more:
            more["custom"] = json.dumps(more["custom"])
        ids[name] = _make(p, "crm_leads", a, name, status, at, **more)

    def zoho(n: int) -> dict[str, Any]:
        return {"ext_source": "zoho", "ext_id": f"z{n}", "zoho_id": f"z{n}", "source": "import"}

    lead("native lead 1", T1)
    lead("native lead 2", T2, source="form")
    lead("web lead", T1, working, pipeline_id=pipe)
    lead("zoho lead", **zoho(1), custom={"Created_Time": ZOHO_DAY})
    # The old importer wrote `zoho_id` and no `ext_source`.
    lead("old zoho lead", zoho_id="z2", source="import", custom={"Created_Time": ZOHO_DAY})
    for n, value in enumerate((None, "soon", "2025-06-01T10:00:00", "2999-01-01T00:00:00Z",
                               "0001-01-01T00:00:00+05:30")):
        lead(f"undated lead {n}", **zoho(10 + n),
             custom={} if value is None else {"Created_Time": value})
    lead("file lead", source="import")

    def deal(name: str, key: str, at: datetime = IMPORT_DAY, pipe: str = "sales",
             **more: Any) -> None:
        ids[name] = _make(p, "crm_deals", a, name, d[key], at, pipeline_id=d[pipe], **more)

    names = {k: _stage_name(p, a, k) for k in ("new", "qual", "won")}
    deal("native deal", "new", T1)
    deal("events deal", "intro", T2, "events")
    deal("moved deal", "won", T1)
    _move_row(p, a, ids["moved deal"], names["new"], names["won"], T2, "rep@x.test")
    deal("zoho deal", "won", **zoho(3))
    _move_row(p, a, ids["zoho deal"], names["qual"], names["won"], H2, "zoho-history")
    _move_row(p, a, ids["zoho deal"], names["new"], names["qual"], H1, "zoho-history")
    deal("undated deal", "new", **zoho(4))
    # A move that a person made here is not the date of the source. And a
    # Created_Time on a deal is not the rule of the spec.
    deal("undated moved deal", "qual", **zoho(5), custom=json.dumps({"Created_Time": ZOHO_DAY}))
    _move_row(p, a, ids["undated moved deal"], names["new"], names["qual"], IMPORT_DAY, "rep@x.test")

    ids["b lead"] = _make(p, "crm_leads", b, "b lead", _lead_stage(p, b, "New"), T1)
    ids["b deal"] = _make(p, "crm_deals", b, "b deal", p.deal[b]["new"], T1,
                          pipeline_id=p.deal[b]["sales"])
    p.ids, p.web = ids, pipe
    yield p
    # `crm_leads` names a pipeline, so the leads go before the fixtures below.
    for org in (a, b):
        for table in ("crm_deals", "crm_leads", "crm_lead_pipeline_stages"):
            _exec(p, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)


async def _backfill(p: Any, org: str | None = None, **over: Any) -> job.Report:
    async with tenant_engine_scope(_app_dsn(p)):
        return await job.run(org or p.org_a, **{"pause_s": 0, **over})


async def _undo(p: Any, **over: Any) -> job.Report:
    async with tenant_engine_scope(_app_dsn(p)):
        return await job.undo(p.org_a, **over)


def _everything(p: Any) -> dict[str, Any]:
    """The number of rows of each table, and the rows of the records."""
    tables = [r.tablename for r in _q(p, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
    told: dict[str, Any] = {
        t: n for t, n in _q(p, " UNION ALL ".join(
            f"SELECT '{t}', count(*) FROM public.\"{t}\"" for t in tables))}
    for table in ("crm_leads", "crm_deals", "crm_status_changes"):
        told[f"{table} rows"] = sorted(str(dict(r._mapping)) for r in _q(p, f"SELECT * FROM {table}"))
    return told


def _mine(p: Any) -> list[Any]:
    return [r for r in _log(p, p.org_a, "entered") if r.origin == "backfill_current"]


def _hand_rows(p: Any) -> Counter[tuple[str, str, str]]:
    """The counts per pipeline and stage of PLAN, as the report prints them."""
    pipes = {None: "no pipeline", "web": "Web", "sales": "Sales", "events": "Events"}
    return Counter(
        (kind, pipes[pipe], stage if kind == "lead" else _stage_name(p, p.org_a, stage))
        for kind, pipe, stage, _at in PLAN.values())


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_journey_backfill_r8.py" in r8_lists.must_run()


def test_the_script_opens_no_session_and_names_no_table() -> None:
    src = _SCRIPT.read_text(encoding="utf-8")
    for word in ("crm_status_changes", "create_engine", "tenant_session", "asyncpg", "text("):
        assert word not in src, word


def test_the_date_rules() -> None:
    """The rules with no database. ⚠️ Mutation: return `created_at` of an
    imported record -> red."""
    now = datetime(2026, 12, 11, tzinfo=UTC)

    def row(**over: Any) -> Any:
        return SimpleNamespace(**{"created_at": IMPORT_DAY, "source": "manual", "ext_source": None,
                                  "zoho_id": None, "created_time": None, **over})

    for entity in (LEADS, DEALS):
        assert job.birth(entity, row(), now) == (IMPORT_DAY, "created_at")
        assert job.birth(entity, row(source="import"), now)[0] is None
        for key in ("ext_source", "zoho_id"):
            assert job.birth(entity, row(**{key: "z"}), now)[0] is None
    assert job.birth(LEADS, row(zoho_id="z", created_time=ZOHO_DAY), now) == (
        ZOHO_AT, "zoho_created_time")
    assert job.birth(DEALS, row(zoho_id="z", created_time=ZOHO_DAY), now)[0] is None
    assert job.birth(DEALS, row(source="import", zoho_id="z"), now) == (None, job.NO_DEAL_DATE)


# ── 1 to 4. The run ─────────────────────────────────────────────────────────


@_DB_GATE
class TestTheRun:

    async def test_a_dry_run_counts_by_hand_and_writes_nothing(self, old) -> None:
        before = _everything(old)
        told = await _backfill(old)
        assert _everything(old) == before
        assert told.rows == _hand_rows(old) and told.total == len(PLAN) == 8
        assert dict(told.undated) == UNDATED
        assert dict(told.dates) == {"created_at": 6, "zoho_created_time": 2}
        assert (told.already, told.estimated, told.history) == (0, 7, 2)
        assert IMPORT_DAY.date().isoformat() not in told.days

    async def test_a_dry_run_cannot_write(self, old, monkeypatch) -> None:
        """Postgres refuses it. Mutation: drop READ ONLY -> red."""
        async def bad(db: Any, *_a: Any, **_k: Any) -> list[Any]:
            await db.execute(text("DELETE FROM crm_status_changes"))
            return []

        monkeypatch.setattr(job, "_page", bad)
        with pytest.raises(Exception, match="read-only transaction"):
            await _backfill(old)

    @pytest.mark.parametrize("size", [1, 2, 200])
    async def test_the_apply_writes_the_exact_row_of_each_dated_record(self, old, size) -> None:
        p, a = old, old.org_a
        dry = await _backfill(p)
        before = _everything(p)
        told = await _backfill(p, apply=True, batch=size)
        assert told == dry, "the dry run tells what the apply does"
        rows = {str(r.entity_id): r for r in _mine(p)}
        assert set(rows) == {p.ids[name] for name in PLAN}
        pipes = {None: None, "web": p.web, **p.deal[a]}
        for name, (kind, pipe, stage, at) in PLAN.items():
            row = rows[p.ids[name]]
            record = _record(p, "crm_leads" if kind == "lead" else "crm_deals", p.ids[name])
            status = _record(p, f"crm_{kind}_statuses", record.status_id)
            assert status.name == (stage if kind == "lead" else _stage_name(p, a, stage)), name
            assert (row.entity_type, row.event, row.origin, row.changed_by) == (
                kind, "entered", "backfill_current", "system:backfill"), name
            assert (row.from_status, row.from_status_id, row.dwell_seconds) == (None,) * 3, name
            assert (row.to_status, row.to_status_id, row.to_kind) == (
                status.name, status.id, status.type), name
            assert (str(row.pipeline_id) if row.pipeline_id else None) == pipes[pipe], name
            assert (row.changed_at, str(row.organization_id)) == (at, a), name
        assert all(r.changed_at.date() != IMPORT_DAY.date() for r in rows.values())
        # Nothing else changed: no activity, no event, no record.
        after = _everything(p)
        changed = {k for k in after if after[k] != before[k]}
        assert changed == {"crm_status_changes", "crm_status_changes rows"}
        assert after["crm_status_changes"] == before["crm_status_changes"] + 8

    async def test_it_sends_no_event_and_wakes_no_trigger(self, old, monkeypatch) -> None:
        from ingestion import event_hooks

        sent: list[Any] = []

        async def emit(*a: Any, **k: Any) -> None:
            sent.append((a, k))

        monkeypatch.setattr(event_hooks, "emit_event", emit)
        monkeypatch.setattr(get_settings(), "core_events_orgs", "*", raising=False)
        monkeypatch.setattr(get_settings(), "workflow_unattended_orgs", "*", raising=False)
        await _backfill(old, apply=True)
        assert len(_mine(old)) == 8 and sent == []
        assert _q(old, "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal "
                       "AND tgrelid = 'crm_status_changes'::regclass") == []

    async def test_a_second_run_writes_nothing(self, old) -> None:
        await _backfill(old, apply=True)
        before = _everything(old)
        told = await _backfill(old, apply=True)
        assert _everything(old) == before
        assert (told.total, told.already, told.history) == (0, 8, 0)
        assert dict(told.undated) == UNDATED

    async def test_two_runs_at_one_time_write_each_row_once(self, old, monkeypatch) -> None:
        """Both read the same page before either one writes. Mutation: drop
        the ON CONFLICT -> red."""
        real, here = pipeline.write_backfill_entries, asyncio.Barrier(2)

        async def both(db: Any, *args: Any) -> list[Any]:
            await asyncio.wait_for(here.wait(), 10)
            return await real(db, *args)

        monkeypatch.setattr(pipeline, "write_backfill_entries", both)
        async with tenant_engine_scope(_app_dsn(old)):
            first, second = await asyncio.gather(*(
                job.run(old.org_a, apply=True, pause_s=0) for _ in range(2)))
        assert first.total + second.total == 8
        assert Counter(str(r.entity_id) for r in _mine(old)) == Counter(
            old.ids[name] for name in PLAN)

    async def test_the_other_org_and_the_live_rows_stay(self, old, monkeypatch) -> None:
        p, a, b = old, old.org_a, old.org_b
        _flag(monkeypatch, "*")
        live, theirs = await _deal(p, a), await _lead(p, b)
        (mine,) = _entries(p, live["id"])
        moves = _log(p, a, "move")
        other = _log(p, b)
        told = await _backfill(p, apply=True)
        assert (told.total, told.already) == (8, 1)
        assert _entries(p, live["id"]) == [mine]
        assert _log(p, b) == other == _entries(p, theirs["id"])
        assert [r.id for r in _log(p, a, "move")] == [r.id for r in moves]

    async def test_an_org_with_no_row_level_security_still_writes_one_org(self, old) -> None:
        """The DSN of an operator can bypass RLS. Each statement names the org.
        Mutation: drop the org of `_page` -> red."""
        url = old.admin_engine.url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            assert (await job.run(old.org_a)).rows == _hand_rows(old)
            told = await job.run(old.org_a, apply=True, pause_s=0)
            assert told.total == 8 and _log(old, old.org_b) == []
            assert {str(r.organization_id) for r in _mine(old)} == {old.org_a}
            _exec(old, "UPDATE crm_status_changes SET organization_id = CAST(:b AS uuid) "
                       "WHERE entity_id = CAST(:d AS uuid) AND event = 'entered'",
                  b=old.org_b, d=old.ids["native deal"])
            gone = await job.undo(old.org_a, apply=True)
        assert gone.removed == 7 and len(_log(old, old.org_b)) == 1


# ── 5. Beside live use ──────────────────────────────────────────────────────


@_DB_GATE
class TestBesideLiveUse:

    async def test_a_record_that_moves_comes_in_or_goes_during_the_run(
        self, old, monkeypatch,
    ) -> None:
        """Between the read and the write of one batch: a deal moves, a deal
        goes, a lead gets its live entry. Mutation: take the stage from the
        read -> red."""
        p, a, d = old, old.org_a, old.deal[old.org_a]
        real, done = pipeline.write_backfill_entries, []

        async def slow(db: Any, entity: Any, *args: Any) -> list[Any]:
            if entity.slug == "deals":
                _exec(p, "UPDATE crm_deals SET status_id = CAST(:s AS uuid) WHERE id = CAST(:d AS uuid)",
                      s=d["qual"], d=p.ids["native deal"])
                _move_row(p, a, p.ids["native deal"], _stage_name(p, a, "new"),
                          _stage_name(p, a, "qual"), datetime.now(UTC), "rep@x.test")
                _exec(p, "DELETE FROM crm_deals WHERE id = CAST(:d AS uuid)", d=p.ids["events deal"])
            else:
                _exec(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                         "to_status, changed_by, event, origin) VALUES (CAST(:o AS uuid), 'lead', "
                         "CAST(:l AS uuid), 'New', 'live', 'entered', 'live')",
                      o=a, l=p.ids["native lead 1"])
            # The batch holds the settings row, so a start over waits.
            with pytest.raises(OperationalError, match="could not obtain lock"):
                _exec(p, "SELECT 1 FROM crm_settings WHERE organization_id = CAST(:o AS uuid) "
                         "FOR UPDATE NOWAIT", o=a)
            done.append(entity.slug)
            return await real(db, entity, *args)

        monkeypatch.setattr(pipeline, "write_backfill_entries", slow)
        told = await _backfill(p, apply=True)
        assert done == ["leads", "deals"] and told.total == 6
        (row,) = _entries(p, p.ids["native deal"])
        assert (str(row.to_status_id), row.to_status, row.changed_at) == (
            d["qual"], _stage_name(p, a, "qual"), T1)
        assert told.rows["deal", "Sales", _stage_name(p, a, "qual")] == 1
        assert _entries(p, p.ids["events deal"]) == []
        (row,) = _entries(p, p.ids["native lead 1"])
        assert row.origin == "live"
        assert (await _backfill(p, apply=True)).total == 0

    async def test_a_fault_in_a_batch_keeps_the_batches_before_it(
        self, old, monkeypatch, capsys,
    ) -> None:
        real, calls = pipeline.write_backfill_entries, []

        async def breaks(db: Any, *args: Any) -> list[Any]:
            calls.append(1)
            if len(calls) == 3:
                await db.execute(text("SELECT CAST('a secret name' AS int)"))
            return await real(db, *args)

        monkeypatch.setattr(pipeline, "write_backfill_entries", breaks)
        async with tenant_engine_scope(_app_dsn(old)):
            code = await _script().run(old.org_a, apply=True, batch=1, pause_s=0)
        err = capsys.readouterr().err
        assert code == 1 and len(_mine(old)) == 2
        assert "wrote 2 entry rows" in err and "secret" not in err
        monkeypatch.setattr(pipeline, "write_backfill_entries", real)
        assert (await _backfill(old, apply=True)).total == 6

    async def test_a_change_to_the_mirror_stops_the_run(self, old, monkeypatch, capsys) -> None:
        real = pipeline.write_backfill_entries

        async def after_one(db: Any, *args: Any) -> list[Any]:
            rows = await real(db, *args)
            await db.commit()  # frees the lock of the settings row, as the end of the batch
            _set_mode(old, old.org_a, "mirror")
            return rows

        monkeypatch.setattr(pipeline, "write_backfill_entries", after_one)
        async with tenant_engine_scope(_app_dsn(old)):
            assert await _script().run(old.org_a, apply=True, batch=1, pause_s=0) == 2
        err = capsys.readouterr().err
        assert "mirror" in err and "wrote 1 entry rows, and it keeps them" in err
        assert len(_mine(old)) == 1

    async def test_a_lost_connection_stops_the_run_with_a_message(
        self, old, monkeypatch, capsys,
    ) -> None:
        """Mutation: drop the OSError -> red."""
        async def gone(*_a: Any) -> list[Any]:
            raise ConnectionRefusedError("db.internal:5432")

        monkeypatch.setattr(job, "_page", gone)
        async with tenant_engine_scope(_app_dsn(old)):
            assert await _script().run(old.org_a, apply=False, batch=9, pause_s=0) == 1
        err = capsys.readouterr().err
        assert "ConnectionRefusedError" in err and "db.internal" not in err and "wrote" not in err

    async def test_the_backfill_changes_no_dwell(self, old) -> None:
        """The first move after it counts as it did before. Mutation: let the
        backfill row start a dwell -> the first lead says 500 days."""
        p, a = old, old.org_a
        await _backfill(p, apply=True)
        took = []
        for name in ("zoho lead", "undated lead 0"):  # imported on one day, one has a row
            await _ok(p, _rep(a), "PATCH", f"/leads/{p.ids[name]}",
                      {"status_id": _lead_stage(p, a, "Working")})
            (move,) = _moves(p, p.ids[name])
            took.append(move.dwell_seconds)
        wanted = (datetime.now(UTC) - IMPORT_DAY).total_seconds()
        assert all(abs(seconds - wanted) < 60 for seconds in took)


# ── 6. The gates ────────────────────────────────────────────────────────────


def _script() -> Any:
    spec = importlib.util.spec_from_file_location("crm_journey_backfill", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@_DB_GATE
class TestTheGates:

    @pytest.mark.parametrize("apply", [False, True])
    async def test_it_stops_for_an_org_that_may_not_run_it(
        self, old, monkeypatch, capsys, apply,
    ) -> None:
        """Mutations: drop the flag check, or the mode check -> red."""
        p, a, run = old, old.org_a, _script().run
        before = _everything(p)
        more: dict[str, Any] = {"apply": apply, "batch": 200, "pause_s": 0}
        async with tenant_engine_scope(_app_dsn(p)):
            assert await run(p.org_b, **more) == 2, "the flag names org A only"
            assert "CRM_JOURNEY_LOG_ORGS" in capsys.readouterr().err
            _set_mode(p, a, "mirror")
            assert await run(a, **more) == 2
            assert "mirror" in capsys.readouterr().err
            _set_mode(p, a, "native")
            _flag(monkeypatch, "*")
            assert await run(str(uuid.uuid4()), **more) == 2
            assert "No organization" in capsys.readouterr().err
            monkeypatch.setattr(get_settings(), "crm_enabled", False, raising=False)
            assert await run(a, **more) == 2
        assert _everything(p) == before

    async def test_the_command_is_dry_by_default_and_prints_no_record(self, old, capsys) -> None:
        script, p = _script(), old
        async with tenant_engine_scope(_app_dsn(p)):
            assert await script.run(p.org_a, apply=False, batch=200, pause_s=0) == 0
            dry = capsys.readouterr().out
            assert _mine(p) == []
            assert await script.run(p.org_a, apply=True, batch=200, pause_s=0) == 0
        out = capsys.readouterr().out
        assert "dry run" in dry and "Nothing changed" in dry and "Entry rows to write: 8" in dry
        assert "Entry rows written: 8" in out and "Nothing changed" not in out
        assert "  lead | no pipeline | New: 4" in out
        assert "undated" not in out and "Records with no date, and so with no row: 9" in out
        for told in (dry, out):
            assert not any(name in told or p.ids[name] in told for name in PLAN)


@_DB_GATE
class TestTheReport:

    async def test_a_long_run_tells_its_progress(self, old, capsys) -> None:
        async with tenant_engine_scope(_app_dsn(old)):
            assert await _script().run(old.org_a, apply=True, batch=1, pause_s=0) == 0
        out = capsys.readouterr().out
        # Five leads of the plan and six with no date, in the order of their ids.
        assert out.count("leads: 10 batches done") == 1 == out.count("batches done")

    async def test_a_day_is_a_day_of_the_funnel(self, old, monkeypatch) -> None:
        async def zone(*_a: Any) -> str:
            return "Asia/Kolkata"

        _exec(old, "UPDATE crm_leads SET created_at = '2026-03-01T20:00:00Z' "
                   "WHERE id = CAST(:l AS uuid)", l=old.ids["native lead 1"])
        assert (await _backfill(old)).days["2026-03-01"] == 4
        monkeypatch.setattr(job, "crm_zone", zone)
        told = await _backfill(old)
        assert (told.days["2026-03-01"], told.days["2026-03-02"]) == (3, 3)
        assert "Days are in Asia/Kolkata." in " ".join(job.lines(told, apply=False))

    async def test_the_list_names_each_organization(self, old, capsys) -> None:
        async with tenant_engine_scope(_app_dsn(old)):
            assert await _script().list_organizations() == 0
        rows = capsys.readouterr().out.splitlines()
        for org in (old.org_a, old.org_b):
            (name,) = [r.display_name for r in _q(
                old, "SELECT display_name FROM organization WHERE id = CAST(:o AS uuid)", o=org)]
            assert len([r for r in rows if r.startswith(f"{org}  {name} (")]) == 1


def test_the_command_takes_one_org(monkeypatch, capsys) -> None:
    script, seen = _script(), []

    async def run(org: str, **kw: Any) -> int:
        seen.append((org, kw["apply"], kw["undo"]))
        return 0

    monkeypatch.setattr(script, "run", run)
    for bad in ([], ["--org", str(uuid.uuid4()), "--list"]):
        with pytest.raises(SystemExit):
            script.main(bad)
    org = str(uuid.uuid4())
    assert script.main(["--org", "not-a-uuid"]) == script.main(["--org", org, "--batch", "0"]) == 2
    assert script.main(["--org", org]) == script.main(["--org", org, "--apply"]) == 0
    assert script.main(["--org", org, "--undo"]) == 0
    assert seen == [(org, False, False), (org, True, False), (org, False, True)]


# ── 7. The readers ──────────────────────────────────────────────────────────


@_DB_GATE
class TestTheFunnel:

    async def test_the_numbers_before_and_after_on_the_hand_count(self, old, monkeypatch) -> None:
        """Six deals of org A. The old reports read the stage names and the
        moves, so the backfill changes none of them. A cohort reads the
        ``entered`` rows: empty before, the hand count after."""
        p, a = old, old.org_a
        monkeypatch.setattr(get_settings(), "app_home_orgs", "*", raising=False)
        cohort = (
            "SELECT e.entity_type AS kind, coalesce(pl.name, '-') AS pipe, e.to_status AS stage, "
            "to_char(e.changed_at AT TIME ZONE 'UTC', 'YYYY-MM') AS month, count(*) AS n "
            "FROM crm_status_changes e LEFT JOIN crm_pipelines pl ON pl.id = e.pipeline_id "
            "WHERE e.organization_id = CAST(:o AS uuid) AND e.event = 'entered' GROUP BY 1, 2, 3, 4")
        before = await _numbers(p, a)
        funnel = before["/reports/funnel"]
        names = {k: _stage_name(p, a, k) for k in ("new", "qual", "won", "intro")}
        # New: native, moved, zoho, undated, undated moved. Qualified: zoho, undated moved.
        # Won: moved, zoho. Intro: events.
        assert {s["status"]["name"]: s["entered"] for s in funnel["stages"]
                if s["entered"]} == {
            names["new"]: 5, names["qual"]: 2, names["won"]: 2, names["intro"]: 1}
        assert (funnel["deals"], funnel["transitions"], funnel["unmatched"]) == (6, 4, [])
        assert _q(p, cohort, o=a) == []
        await _backfill(p, apply=True)
        assert await _numbers(p, a) == before
        assert {(r.kind, r.pipe, r.stage, r.month): r.n for r in _q(p, cohort, o=a)} == {
            ("lead", "-", "New", "2026-03"): 2,
            ("lead", "-", "New", "2025-06"): 2,
            ("lead", "Web", "Working", "2026-03"): 1,
            ("deal", "Sales", names["new"], "2026-03"): 1,
            ("deal", "Sales", names["won"], "2026-03"): 1,
            ("deal", "Events", names["intro"], "2026-03"): 1,
        }


# ── 8. The Zoho history and the undo ────────────────────────────────────────


@_DB_GATE
class TestTheHistoryAndTheUndo:

    async def test_the_zoho_moves_get_their_origin_and_their_ids(self, old) -> None:
        p, a, d = old, old.org_a, old.deal[old.org_a]
        _move_row(p, a, p.ids["zoho deal"], "A stage that went", _stage_name(p, a, "new"),
                  H1 - timedelta(days=9), "zoho-history")
        told = await _backfill(p, apply=True, batch=1)
        assert told.history == 3
        rows = [r for r in _log(p, a, "move") if r.changed_by == "zoho-history"]
        assert [(str(r.from_status_id) if r.from_status_id else None, str(r.to_status_id),
                 r.to_kind) for r in rows] == [
            (None, d["new"], "open"), (d["new"], d["qual"], "ongoing"), (d["qual"], d["won"], "won")]
        assert {(r.origin, str(r.pipeline_id)) for r in rows} == {("zoho_history", d["sales"])}
        assert all(r.origin is None and r.to_status_id is None
                   for r in _log(p, a, "move") if r.changed_by == "rep@x.test")
        # The day of its first move is no day of birth, so it has no entry.
        assert _entries(p, p.ids["zoho deal"]) == []

    async def test_the_entry_of_the_zoho_history_stays(self, old) -> None:
        """The read of the Zoho history writes the entry of a deal, with the
        day of its first stage. This job and its undo leave it."""
        p, a, deal = old, old.org_a, old.ids["zoho deal"]
        _exec(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                 "to_status, changed_by, changed_at, event, origin) VALUES (CAST(:o AS uuid), "
                 "'deal', CAST(:d AS uuid), :s, 'zoho-history', :at, 'entered', 'zoho_history')",
              o=a, d=deal, s=_stage_name(p, a, "new"), at=H1 - timedelta(days=9))
        (entry,) = _entries(p, deal)
        told = await _backfill(p, apply=True)
        assert (told.total, told.already) == (8, 1)
        assert told.undated["deal", job.NO_DEAL_DATE] == 2
        await _undo(p, apply=True)
        assert _entries(p, deal) == [entry]

    async def test_the_undo_takes_back_its_own_rows_only(self, old, monkeypatch) -> None:
        """Mutation: drop the origin of the DELETE -> red."""
        p, a = old, old.org_a
        live = await _deal(p, a)
        await _backfill(p, apply=True)
        kept = [r for r in _log(p, a) if r.origin != "backfill_current"]
        before = _everything(p)
        assert (await _undo(p)).removed == 8
        assert _everything(p) == before, "the undo is dry by default"
        # It goes back with the flag off too.
        _flag(monkeypatch, "")
        assert (await _undo(p, apply=True)).removed == 8
        assert _log(p, a) == kept and _entries(p, live["id"])
        assert (await _undo(p, apply=True)).removed == 0
        _flag(monkeypatch, a)
        assert (await _backfill(p, apply=True)).total == 8
