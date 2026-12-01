"""R8: the trigger of the profiler on a real database (WS-SEM SEM-13e-3).

Spec: ``project-docs/specs/semantic_model.md`` §10.10, checks B9, B10 and
B11. Code: ``gateway/connections/profile_job.py``. The checks with no
database are in ``test_connection_profile_job.py``.

Against a REAL Postgres with the whole ladder, as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), with two orgs. The
``jobs`` table, the registry rows, the approvals table, the tenant session
and the worker are real. Only ``profiler.profile`` is a fake, so no list
call and no decide call goes out.

1. B9. A ``stopped:limited`` run settles ``done`` and queues the next try,
   with the reason and the key of its job. At try 4 no job follows.
   ``refused:model:*`` queues none.
2. B10. Two producer starts in the wait give one job. The partial unique
   index of ``jobs`` holds the key.
3. B11. The seed queues one job for each connection and week. A restart
   with an empty cache queues no second job, also when the first job is
   ``done``. Org B never sees a row of org A.

**Mutations (R7), each red here.** Drop ``queue.seen_key`` from
``seed_week`` (case 3). Retry at once after ``refused:model:*`` (case 1).
Queue an ``admin`` follow-up with another reason (case 1).

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

#: Sunday 15 March 2099, 23:50 UTC: each slot of its ISO week is due.
T = datetime(2099, 3, 15, 23, 50, tzinfo=UTC)


def _dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The flag and the worker on, a registry with the kind only, a fixed
    clock and a fake profiler. Teardown deletes the jobs and the rows."""
    from acb_common import get_settings
    from gateway.connections import profile_job, profiler
    from gateway.jobs import worker

    settings = get_settings()
    monkeypatch.setattr(settings, "connection_model_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "seed_hooks", [])
    monkeypatch.setattr(profile_job, "_WEEK_SEEDED", {})
    monkeypatch.setattr(profile_job, "_now", lambda: T)
    profile_job.register_jobs()
    ns = promoted
    ns.result = profiler.Profile(profiler.SAVED)
    ns.runs = []

    async def profile(org: str, cid: Any, *, again: bool = False, **kw: Any) -> Any:
        ns.runs.append((org, str(cid), again))
        return ns.result

    monkeypatch.setattr(profiler, "profile", profile)
    ns.made = []
    try:
        yield ns
    finally:
        with ns.admin_engine.begin() as c:
            c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": profile_job.KIND})
            for cid in ns.made:
                c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:c AS uuid)"),
                          {"c": cid})


def _server(ns: Any, org: str, *, status: str = "connected") -> tuple[str, str]:
    """One ``mcp:`` org row of *org*, seeded as the superuser."""
    name = f"sem13e3-{uuid.uuid4().hex[:8]}"
    with ns.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO integration_connections "
            "(organization_id, provider, owning_app, status, provider_meta, connected_by) "
            "VALUES (CAST(:o AS uuid), :p, 'integrations', :s, CAST(:m AS jsonb), :b) "
            "RETURNING id::text"),
            {"o": org, "p": f"mcp:{name}", "s": status,
             "m": json.dumps({"transport": "http", "url": "https://mcp.example.com/mcp"}),
             "b": "admin@h3rls.test"}).scalar_one()
    ns.made.append(cid)
    return cid, name


def _jobs(ns: Any, org: str) -> list[dict[str, Any]]:
    from gateway.connections import profile_job

    with ns.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT state, payload, dedupe_key, run_at, max_attempts FROM jobs "
            "WHERE kind = :k AND organization_id = CAST(:o AS uuid) ORDER BY created_at, id"),
            {"k": profile_job.KIND, "o": org}).mappings().all()
    return [dict(r) for r in rows]


def _payload(job: dict[str, Any]) -> dict[str, Any]:
    raw = job["payload"]
    return json.loads(raw) if isinstance(raw, str) else dict(raw)


async def _run_one(ns: Any, org: str) -> Any:
    from gateway.jobs import worker

    async with tenant_engine_scope(_dsn(ns)):
        return await worker.run_one(org, T)


# ── 1. B9: the spend table on the real queue ────────────────────────────────


@pytest.mark.parametrize("reason", ["admin", "connect"])
async def test_b9_a_limited_run_settles_done_and_queues_the_next_try(world, reason) -> None:
    from gateway.connections import profile_job, profiler

    cid, _name = _server(world, world.org_a)
    async with tenant_engine_scope(_dsn(world)):
        await profile_job.request(world.org_a, cid, reason, now=T - timedelta(seconds=90))
    world.result = profiler.Profile("stopped:limited")
    assert await _run_one(world, world.org_a) == "done"
    assert world.runs == [(world.org_a, cid, reason == "admin")]
    first, follow = _jobs(world, world.org_a)
    key = f"profile:{cid}:admin" if reason == "admin" else f"profile:{cid}"
    assert first["state"] == "done" and first["dedupe_key"] == key
    assert follow["state"] == "queued" and follow["dedupe_key"] == key
    assert _payload(follow) == {"connection_id": cid, "reason": reason, "try": 2}
    assert follow["run_at"] == T + timedelta(seconds=90) and follow["max_attempts"] == 1


async def test_b9_try_4_and_a_refused_model_queue_none(world) -> None:
    from gateway.connections import profile_job, profiler

    cid, _name = _server(world, world.org_a)
    key = f"profile:{cid}:{profile_job.week_label(T)}"
    async with tenant_engine_scope(_dsn(world)), profile_job.tenant_session(world.org_a) as db:
        await profile_job._enqueue(db, cid, profile_job.WEEK, 4, key, T, now=T)
    world.result = profiler.Profile("stopped:limited")
    assert await _run_one(world, world.org_a) == "done"
    assert [j["state"] for j in _jobs(world, world.org_a)] == ["done"]

    cid2, _name2 = _server(world, world.org_a)
    async with tenant_engine_scope(_dsn(world)):
        await profile_job.request(world.org_a, cid2, profile_job.ADMIN, now=T)
    world.result = profiler.Profile("refused:model:shape:key", requests=2)
    assert await _run_one(world, world.org_a) == "done"
    assert [j["state"] for j in _jobs(world, world.org_a)] == ["done", "done"]


# ── 2. B10: the dedupe key on the real table ────────────────────────────────


async def test_b10_two_starts_give_one_job_due_90_s_later(world) -> None:
    from gateway.connections import profile_job

    cid, name = _server(world, world.org_a)
    async with tenant_engine_scope(_dsn(world)):
        assert await profile_job.after_save(world.org_a, name, profile_job.CONNECT) is True
        assert await profile_job.after_save(world.org_a, name, profile_job.APPROVE) is False
        # Org B holds no server of this name: no job, in either org.
        assert await profile_job.after_save(world.org_b, name, profile_job.CONNECT) is False
    [job] = _jobs(world, world.org_a)
    assert _payload(job) == {"connection_id": cid, "reason": "connect", "try": 1}
    assert job["dedupe_key"] == f"profile:{cid}"
    assert job["run_at"] == T + timedelta(seconds=90) and job["max_attempts"] == 1
    assert _jobs(world, world.org_b) == []


# ── 3. B11: one job for each connection and week ────────────────────────────


async def test_b11_the_seed_queues_one_job_for_each_connection_and_week(world) -> None:
    """Mutation: drop ``queue.seen_key``, and the restart queues a second job."""
    from gateway.connections import profile_job

    one, _ = _server(world, world.org_a)
    two, _ = _server(world, world.org_a)
    _server(world, world.org_a, status="needs_reconnect")
    other, _ = _server(world, world.org_b)
    async with tenant_engine_scope(_dsn(world)):
        await profile_job.seed_week(world.org_a, T)
        await profile_job.seed_week(world.org_a, T + timedelta(minutes=5))
    week = profile_job.week_label(T)
    jobs = _jobs(world, world.org_a)
    assert sorted(j["dedupe_key"] for j in jobs) == sorted(
        [f"profile:{one}:{week}", f"profile:{two}:{week}"])
    assert all(_payload(j)["reason"] == "week" and _payload(j)["try"] == 1 for j in jobs)
    assert _jobs(world, world.org_b) == []

    # A restart empties the cache, and the jobs are done: no second job.
    with world.admin_engine.begin() as c:
        c.execute(text("UPDATE jobs SET state = 'done', finished_at = now() "
                       "WHERE kind = :k AND organization_id = CAST(:o AS uuid)"),
                  {"k": profile_job.KIND, "o": world.org_a})
    profile_job._WEEK_SEEDED.clear()
    async with tenant_engine_scope(_dsn(world)):
        await profile_job.seed_week(world.org_a, T + timedelta(minutes=8))
        await profile_job.seed_week(world.org_b, T)
    assert [j["state"] for j in _jobs(world, world.org_a)] == ["done", "done"]
    [b_job] = _jobs(world, world.org_b)
    assert b_job["dedupe_key"] == f"profile:{other}:{week}"

    # The next week queues again.
    async with tenant_engine_scope(_dsn(world)):
        await profile_job.seed_week(world.org_a, T + timedelta(days=7))
    assert len(_jobs(world, world.org_a)) == 4
