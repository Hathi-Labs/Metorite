"""R8 — a start over of the CRM beside another action (task 7491).

Spec: ``project-docs/specs/crm_platform.md`` §19.11 item 6. Code: ``settings._start_over``,
``core.refuse_in_mirror_mode(lock=True)`` and ``imports._run(lock=True)``.

The start over locks the row of ``crm_settings`` first, and then the tables of
``core.RESET_TABLES``. An action that holds a CRM row and then wants one that the start over
holds closes a cycle, and Postgres stops one of the two (40P01). So each of these actions
takes the settings row ``FOR SHARE`` before its first row lock. Each test stops the action
after its first row lock, runs the start over until it waits, and lets the action go on.

Mutation: the share lock of one action goes -> its case is red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import (
    admin,
    change_log,
    core,
    imports,
    merge,
    pipelines,
    records,
    recycle,
    settings,
    tags,
    targets,
)
from sqlalchemy import text
from starlette.requests import Request

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_merge_r8 import _compare, _merge, ms  # noqa: F401
from tests.unit.test_crm_product_r8 import _admin, _app_dsn
from tests.unit.test_crm_recycle_r8 import _delete, _make, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: The advisory lock that stops the daily clean-up between its two statements.
_STOP = 7491
Act = Callable[[], Awaitable[Any]]


def _sql(p: Any, sql: str, **args: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        done = c.execute(text(sql), {"o": p.org_a, **args})
        return list(done) if done.returns_rows else []


def _import(p: Any, state: str, age: str, *, ended: str | None = None, n: int = 1) -> str:
    """One import of org A with *n* rows that an import wrote already."""
    run = str(_sql(
        p, "INSERT INTO crm_import_runs (organization_id, entity, file_name, file_sha, headers, "
           "mapping, total, done, created_by, state, created_at, started_at, beat_at, finished_at) "
           "VALUES (CAST(:o AS uuid), 'leads', 'a.csv', 'x', '[]', '[]', :n, :n, 'a@x.test', :s, "
           "now() - CAST(:age AS interval), now() - CAST(:age AS interval), "
           "now() - CAST(:age AS interval), now() - CAST(:ended AS interval)) RETURNING id",
        s=state, age=age, ended=ended, n=n)[0].id)
    _sql(p, "INSERT INTO crm_import_rows (organization_id, run_id, n, cells, outcome) "
            "SELECT CAST(:o AS uuid), CAST(:r AS uuid), g, '[]', 'made' "
            "FROM generate_series(1, :n) g", r=run, n=n)
    return run


async def _delete_tag(p: Any, stop: Any) -> Act:
    tag = str(_sql(p, "INSERT INTO crm_tags (organization_id, name, name_fold, created_by) "
                      "VALUES (CAST(:o AS uuid), 'Expo', 'expo', 'a@x.test') RETURNING id")[0].id)
    _sql(p, "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) "
            "VALUES (CAST(:o AS uuid), 'deals', CAST(:t AS uuid), gen_random_uuid())", t=tag)
    stop(tags, "live")
    return lambda: tags.delete_tag(tag, user=_admin(p.org_a))


async def _restore(p: Any, stop: Any) -> Act:
    lead = _make(p, p.org_a, "crm_leads", lead_name="Asha")
    entry = await _delete(p, p.org_a, "leads", lead)
    stop(recycle, "_entry")
    return lambda: recycle.restore_record(entry, user=_admin(p.org_a))


async def _merge_two(p: Any, stop: Any) -> Act:
    kept, other = (_make(p, p.org_a, "crm_companies", name="Kite Works") for _ in range(2))
    seen = (await _compare(p, p.org_a, "organizations", kept, other))["seen"]
    stop(merge, "_two", lock=True)
    body = merge.MergeIn(other=other, picks=[], seen=seen)
    return lambda: merge.merge_records("organizations", kept, body, user=_admin(p.org_a))


async def _undo_merge(p: Any, stop: Any) -> Act:
    kept, other = (_make(p, p.org_a, "crm_companies", name="Kite Works") for _ in range(2))
    change = (await _merge(p, p.org_a, "organizations", kept, other))["change_id"]
    stop(recycle, "merged_row")
    return lambda: merge.undo_merge(change, user=_admin(p.org_a))


async def _write_batch(p: Any, stop: Any) -> Act:
    run = _import(p, "running", "1 minute")
    stop(imports, "_run", lock=True)
    return lambda: imports.write_batch(p.org_a, run)


async def _end_stuck(p: Any, stop: Any) -> Act:
    _import(p, "running", "40 days")
    stop(imports, "_run", lock=True)
    return lambda: imports._end_stuck(p.org_a)


async def _delete_record(p: Any, stop: Any) -> Act:
    lead = _make(p, p.org_a, "crm_leads", lead_name="Asha")
    stop(core, "load_row", lock=True)
    return lambda: records.delete_record(core.LEADS, lead, _admin(p.org_a))


async def _edit_record(p: Any, stop: Any) -> Act:
    """With ``If-Match``, the edit locks the record before its check."""
    lead = _make(p, p.org_a, "crm_leads", lead_name="Asha")
    at = _sql(p, "SELECT updated_at FROM crm_leads WHERE id = CAST(:l AS uuid) "
                 "AND organization_id = CAST(:o AS uuid)", l=lead)[0].updated_at
    stop(core, "load_row", lock=True)
    return lambda: records.patch_record(
        core.LEADS, lead, core.LeadIn(lead_name="Asha K"), _admin(p.org_a),
        if_match=f'"{at.isoformat()}"')


async def _delete_status(p: Any, stop: Any) -> Act:
    status = _make(p, p.org_a, "crm_lead_statuses", name="Parked", type="open", position=9)
    stop(admin, "load_row", lock=True)
    return lambda: admin.delete_status("lead", status, user=_admin(p.org_a))


async def _feed(p: Any, stop: Any) -> Act:
    lead, deal = (_make(p, p.org_a, "crm_pipelines", name=f"The {k}s", kind=k, position=9)
                  for k in ("lead", "deal"))
    stop(pipelines, "load_row", lock=True)

    async def act() -> None:
        async with core._tenant_session() as db:
            await pipelines.set_feed_in(db, _admin(p.org_a), lead, deal)

    return act


async def _erase(p: Any, stop: Any) -> Act:
    """Two merges into one record. The erase of the second one then reads the first one."""
    kept, one, two = (_make(p, p.org_a, "crm_companies", name=n) for n in ("Kite", "Kito", "Kita"))
    # The start over reads the bin in the order of the record ids. It must hold the entry of
    # the first merge when it waits on the second one.
    one, two = sorted((one, two))
    for other in (one, two):
        await _merge(p, p.org_a, "organizations", kept, other)
    entry = _sql(p, "SELECT id FROM crm_deleted_records WHERE record_id = CAST(:r AS uuid) "
                    "AND organization_id = CAST(:o AS uuid)", r=two)[0].id
    stop(recycle, "_entry")
    return lambda: recycle.erase_record(str(entry), user=_admin(p.org_a))


async def _target(p: Any, stop: Any) -> Act:
    """A new amount for the target of a pipeline. The start over takes the pipeline away,
    and the cascade of that delete wants the target."""
    line = _make(p, p.org_a, "crm_pipelines", name="The deals", kind="deal", position=9)
    _make(p, p.org_a, "crm_targets", period_kind="month", period_start=date(2026, 12, 1),
          pipeline_id=line, amount=5, currency="INR", created_by="a@x.test",
          updated_by="a@x.test")
    body = json.dumps({"period": "month", "start": "2026-12-01", "pipeline_id": line,
                       "amount": 9, "currency": "INR"}).encode()

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    stop(targets, "_find")
    return lambda: targets.set_target(
        Request({"type": "http", "method": "PUT", "path": "/", "headers": []}, receive),
        user=_admin(p.org_a))


ACTIONS = {"delete a tag": _delete_tag, "restore a record": _restore,
           "merge two records": _merge_two, "undo a merge": _undo_merge, "write an import": _write_batch,
           "end an import that stands still": _end_stuck, "delete a record": _delete_record,
           "edit a record that did not change": _edit_record, "delete a status": _delete_status,
           "feed a pipeline": _feed, "erase a merged record": _erase,
           "change a target": _target}


async def _beside_a_start_over(
    p: Any, act: Act, holds: asyncio.Event, go_on: Callable[[], None],
) -> None:
    """Run *act* until it holds its row, then a start over until it waits, then both."""
    from acb_common.db import bind_tenant, release_tenant

    waited = False
    async with tenant_engine_scope(_app_dsn(p)):  # one engine for both
        token = bind_tenant(p.org_a)
        try:
            acting = asyncio.ensure_future(act())
            await asyncio.wait_for(holds.wait(), 30)
            reset = asyncio.create_task(
                settings._start_over(mode="native", org=p.org_a, user=_admin(p.org_a)))
            for _ in range(300):
                await asyncio.sleep(0.05)
                waited = bool(_sql(
                    p, "SELECT 1 FROM pg_stat_activity WHERE datname = current_database() "
                       "AND wait_event_type = 'Lock' AND (query LIKE 'DELETE FROM crm_%' OR "
                       "query LIKE '%crm_settings%FOR UPDATE%') AND CAST(:o AS uuid) IS NOT NULL"))
                if waited or reset.done():
                    break
            go_on()
            acted, removed = await asyncio.wait_for(
                asyncio.gather(acting, reset, return_exceptions=True), 60)
        finally:
            release_tenant(token)
    assert waited, "the start over did not wait for the other action"
    assert not isinstance(acted, BaseException), f"the other action stopped: {acted!r}"
    assert not isinstance(removed, BaseException), f"the start over stopped: {removed!r}"
    left = {t: _sql(p, f"SELECT count(*) AS n FROM {t} WHERE organization_id = CAST(:o AS uuid)")[0].n
            for t in ("crm_leads", "crm_companies", "crm_tags", "crm_record_tags",
                      "crm_deleted_records", "crm_import_runs", "crm_import_rows")}
    assert set(left.values()) == {0}, left


@pytest.mark.parametrize("name", list(ACTIONS))
async def test_r8_a_start_over_beside_an_action_never_deadlocks(
    ms, app_engine, monkeypatch, name,
) -> None:
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "*", raising=False)
    holds, free = asyncio.Event(), asyncio.Event()

    def stop(module: Any, attr: str, **only: Any) -> None:
        """Stop after the first call of *attr*, when it has the values of *only*."""
        real = getattr(module, attr)

        async def late(*args: Any, **kw: Any) -> Any:
            out = await real(*args, **kw)
            if only.items() <= kw.items() and not holds.is_set():
                holds.set()
                await free.wait()
            return out

        monkeypatch.setattr(module, attr, late)

    await _beside_a_start_over(ms, await ACTIONS[name](ms, stop), holds, free.set)


async def test_r8_a_start_over_beside_the_clean_up_of_the_imports(
    ms, app_engine, monkeypatch,
) -> None:
    """The clean-up deletes old drafts first, and then the rows of old imports. The start
    over reaches the rows in the order of the table, so the old import stands first."""
    _import(ms, "done", "99 days", ended="99 days", n=3)
    _import(ms, "draft", "99 days", n=3)
    first, second = imports._SWEEP_SQL
    monkeypatch.setattr(imports, "_SWEEP_SQL", (
        first, f"SELECT pg_advisory_xact_lock({_STOP}) WHERE CAST(:org AS text) IS NOT NULL",
        second))
    holds = asyncio.Event()

    async def watch() -> None:
        while not _sql(ms, "SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND "
                           "wait_event_type = 'Lock' AND query LIKE '%pg_advisory_xact_lock(7491)%' "
                           "AND pid <> pg_backend_pid() AND CAST(:o AS uuid) IS NOT NULL"):
            await asyncio.sleep(0.05)
        holds.set()

    gate = ms.admin_engine.connect()
    held = gate.begin()
    gate.execute(text(f"SELECT pg_advisory_xact_lock({_STOP})"))
    watching = asyncio.create_task(watch())
    try:
        await _beside_a_start_over(ms, lambda: imports.clean_up(ms.org_a), holds, held.commit)
    finally:
        watching.cancel()
        gate.close()


async def test_r8_a_start_over_beside_the_undo_of_an_import(ms, app_engine, monkeypatch) -> None:
    """The handler alone, as ``undo_change`` calls it."""
    monkeypatch.setattr(get_settings(), "crm_import_orgs", "*", raising=False)
    run = _import(ms, "done", "1 day", ended="1 day")
    lead = _make(ms, ms.org_a, "crm_leads", lead_name="Asha")
    # The import made this lead, so the Undo locks it and takes it out.
    _sql(ms, "UPDATE crm_import_rows SET writes = (SELECT jsonb_build_array(jsonb_build_object("
             "'e', 'leads', 'id', id, 'a', 'made', 'at', updated_at)) FROM crm_leads "
             "WHERE id = CAST(:lead AS uuid)) WHERE organization_id = CAST(:o AS uuid) "
             "AND run_id = CAST(:r AS uuid)", lead=lead, r=run)
    change = str(_sql(
        ms, "INSERT INTO crm_change_log (organization_id, actor_email, via, ladder_level, area, "
            "action, entity_id, summary, after, reversible, mode) VALUES (CAST(:o AS uuid), "
            "'a@x.test', 'ui', 'company', 'import', 'create', :r, 'Import', '{}', true, "
            "'native') RETURNING id", r=run)[0].id)
    holds, free, real = asyncio.Event(), asyncio.Event(), imports._run

    async def late(*args: Any, **kw: Any) -> Any:
        out = await real(*args, **kw)
        holds.set()
        await free.wait()
        return out

    monkeypatch.setattr(imports, "_run", late)
    await _beside_a_start_over(
        ms, lambda: change_log.undo_change(change, user=_admin(ms.org_a)), holds, free.set)
