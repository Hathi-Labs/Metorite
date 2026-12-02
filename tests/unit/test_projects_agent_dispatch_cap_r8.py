"""H-444 gap 1: the cap on live dispatched runs holds across gateway workers.

Spec: ``project_management_app.md`` §6.4, task 4693.

``agent_dispatch.on_event`` starts an agent run when a member assigns a task
to ``agent:<name>``. ``_RUNS`` and ``_LIVE`` live in one process, so they
cannot cap a gateway with two workers. The cap reads the ledger
``pm_agent_dispatch_runs`` (migration 575), which each worker shares. It
takes an advisory lock on the org and the member, counts that member's open
runs, and inserts the ledger row of each run it admits, in the transaction
that writes the "started" row. Its ``task_id`` has no foreign key, so a task
delete does not free a slot.

The sink, the session seam and the SQL are real. They run on the H3
rehearsal's phase-4 catalog as its NOSUPERUSER NOBYPASSRLS role (R8). Only
``run_agent`` is a stand-in, so a run can stay live until the test lets it
end. The module catalog lives for the whole module, so each test uses its own
member and its own tasks.

Mutations this suite catches (R7):

* the cap removed: tests 1 to 5 start a run that the cap refuses;
* the cap counts ``_RUNS`` of this process only: the second worker in
  test 2 starts a run;
* the advisory lock removed: both racers in test 3 count 0, and two start;
* the time window removed: the old row in test 4 holds the slot;
* the ``closed_at IS NULL`` test removed: the closed run in test 4 holds
  the slot;
* the cap moved before the flag check: test 6 sees a ``capped`` row and not
  the ``disabled`` row;
* the cap counts ``pm_activities`` again: the task delete of test 7 frees
  the slot;
* a close path that drops the run id: test 8 keeps the slot held;
* the cap admits on a database error: test 9 starts a run.

Run::

    ~/lanes/r8run timeout 560 uv run pytest \\
        tests/unit/test_projects_agent_dispatch_cap_r8.py -q -rs
"""
from __future__ import annotations

import asyncio
import sys
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

AGENT = "researcher"


# ── The stand-ins: the run, the log and the limit ───────────────────────────


class _Runs:
    """``run_agent`` for the sink. A held run waits until :meth:`release`."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        self.gate: asyncio.Event | None = None

    def hold(self) -> None:
        self.gate = asyncio.Event()

    def release(self) -> None:
        if self.gate is not None:
            self.gate.set()

    async def run_agent(self, agent: str, payload: dict[str, Any], **kw: Any) -> Any:
        self.calls.append((agent, payload, kw))
        if self.gate is not None:
            await self.gate.wait()
        return {"result": "done"}


class _Log:
    def __init__(self) -> None:
        self.warnings: list[tuple[str, dict[str, Any]]] = []
        self.infos: list[tuple[str, dict[str, Any]]] = []

    def warning(self, event: str, **fields: Any) -> None:
        self.warnings.append((event, fields))

    def info(self, event: str, **fields: Any) -> None:
        self.infos.append((event, fields))


@pytest.fixture(autouse=True)
def may_run(monkeypatch) -> None:
    """H-444 gap 4: the sink checks ``agents:run:<name>`` before the cap. The
    members here are not app users, and this suite holds the cap, so the
    check passes. ``test_projects_agent_dispatch_reach_r8.py`` holds the real
    check."""
    from gateway.routes.projects import agent_dispatch

    async def ok(*_a: Any) -> str:
        return agent_dispatch.RUN_CHECK_OK

    monkeypatch.setattr(agent_dispatch, "run_check", ok)


@pytest.fixture
def runs(monkeypatch) -> _Runs:
    """The flag ON, a stand-in executor, and the sink's state clean after."""
    from gateway.routes.projects import agent_dispatch

    fake = _Runs()
    monkeypatch.setenv(agent_dispatch.DISPATCH_FLAG, "1")
    monkeypatch.setitem(
        sys.modules, "orchestrator.executor",
        SimpleNamespace(run_agent=fake.run_agent),
    )
    try:
        yield fake
    finally:
        agent_dispatch._RUNS.clear()
        agent_dispatch._LIVE.clear()


@pytest.fixture
def log(monkeypatch) -> _Log:
    from gateway.routes.projects import agent_dispatch

    recorder = _Log()
    monkeypatch.setattr(agent_dispatch, "_log", recorder)
    return recorder


@pytest.fixture
def limit(monkeypatch):
    """Set ``CHAT_MAX_RUNS_PER_MEMBER``, which the cap reads through
    ``orchestrator.run_cap.run_cap_limit``."""
    from acb_common import get_settings

    def set_limit(n: int) -> None:
        monkeypatch.setattr(get_settings(), "chat_max_runs_per_member", n)

    return set_limit


# ── The board: one project and five tasks in org B ──────────────────────────


@pytest.fixture
def board(promoted):  # noqa: F811
    """Five tasks in an ordinary org, and a member of this test only."""
    org = promoted.org_b
    project, status = str(uuid.uuid4()), str(uuid.uuid4())
    member = f"m-{uuid.uuid4().hex[:10]}@cap.test"
    tasks = [str(uuid.uuid4()) for _ in range(5)]
    with promoted.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_projects (id, organization_id, name, source, "
            "created_by, owns_statuses) VALUES (CAST(:p AS uuid), "
            "CAST(:o AS uuid), 'Cap', 'manual', :me, true)"),
            {"p": project, "o": org, "me": member})
        c.execute(text(
            "INSERT INTO pm_task_statuses (id, project_id, name, position, "
            "category, is_default) VALUES (CAST(:s AS uuid), CAST(:p AS uuid), "
            "'To do', 1, 'todo', true)"),
            {"s": status, "p": project})
        for n, task in enumerate(tasks, start=1):
            c.execute(text(
                "INSERT INTO pm_tasks (id, organization_id, project_id, "
                "root_project_id, status_id, title, source, created_by, "
                "task_number) VALUES (CAST(:t AS uuid), CAST(:o AS uuid), "
                "CAST(:p AS uuid), CAST(:p AS uuid), CAST(:s AS uuid), :ti, "
                "'manual', :me, :n)"),
                {"t": task, "o": org, "p": project, "s": status,
                 "ti": f"Cap task {n}", "me": member, "n": n})
    return SimpleNamespace(
        promoted=promoted, org=org, tasks=tasks, member=member,
        url=promoted.app_url.render_as_string(hide_password=False),
    )


def _rows(board: SimpleNamespace, task: str) -> list[Any]:
    """The task's ``agent_run`` rows, oldest first, read as the superuser."""
    with board.promoted.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT body, meta, organization_id FROM pm_activities "
            "WHERE task_id = CAST(:t AS uuid) AND type = 'agent_run' "
            "ORDER BY created_at, id"), {"t": task}))


def _states(board: SimpleNamespace, task: str) -> list[str]:
    return [r.meta.get("state") for r in _rows(board, task)]


def _seed_started(board: SimpleNamespace, task: str, *, age_s: float) -> None:
    """A ledger row of the member that nothing closed, *age_s* old."""
    with board.promoted.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_dispatch_runs (run_id, organization_id, "
            "member, agent, task_id, started_at) VALUES (CAST(:r AS uuid), "
            "CAST(:o AS uuid), :m, :a, CAST(:t AS uuid), "
            "now() - make_interval(secs => :age))"),
            {"r": str(uuid.uuid4()), "o": board.org, "m": board.member,
             "a": AGENT, "t": task, "age": age_s})


def _ledger(board: SimpleNamespace, task: str) -> list[Any]:
    """The ledger rows of the task, read as the superuser."""
    with board.promoted.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT run_id, member, agent, closed_at, close_state "
            "FROM pm_agent_dispatch_runs WHERE task_id = CAST(:t AS uuid) "
            "ORDER BY started_at"), {"t": task}))


async def _assign(
    board: SimpleNamespace, task: str, member: str | None = "",
) -> None:
    """The event ``PUT /tasks/{id}/assignees`` emits, through the real sink.

    *member* ``""`` names the board's member. ``None`` names nobody.
    """
    from gateway.routes.projects import agent_dispatch

    event: dict[str, Any] = {
        "task_id": task, "assignees": [f"agent:{AGENT}"],
        "organization_id": board.org,
    }
    if member is not None:
        event[agent_dispatch.MEMBER_KEY] = member or board.member
    await agent_dispatch.on_event("projects", "pm.task.assigned", event)


async def _end(runs: _Runs, held: list[asyncio.Task[None]] | None = None) -> None:
    """Let each held run end, and wait for its closing row."""
    from gateway.routes.projects import agent_dispatch

    runs.release()
    if held:
        await asyncio.gather(*held, return_exceptions=True)
    await agent_dispatch.wait_for_runs()


# ── 1. The limit ────────────────────────────────────────────────────────────


def test_the_assignment_past_the_limit_starts_no_run_and_says_why(
    board, runs, log, limit, app_engine,  # noqa: F811
) -> None:
    """Limit 2. Two runs stay live. The third assignment starts no run, and
    the task gets one ``capped`` row that tells the member to try later."""
    from gateway.routes.projects import agent_dispatch

    limit(2)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            runs.hold()
            for task in board.tasks[:3]:
                await _assign(board, task)
            await _end(runs)

    asyncio.run(go())
    assert len(runs.calls) == 2, runs.calls
    assert _states(board, board.tasks[0]) == ["started", "finished"]
    assert _states(board, board.tasks[1]) == ["started", "finished"]
    [capped] = _rows(board, board.tasks[2])
    assert capped.meta["state"] == "capped"
    assert capped.meta["reason"] == "limit" and capped.meta["limit"] == 2
    assert capped.body == agent_dispatch.CAPPED_BODY.format(live=2, limit=2)
    assert "Assign the task again later" in capped.body
    assert str(capped.organization_id) == board.org
    assert [e for e, _ in log.warnings] == ["projects.agent_dispatch_capped"]
    # The start row and the close row carry the same run id and the member.
    started, finished = _rows(board, board.tasks[0])
    assert started.meta["run_id"] and started.meta["run_id"] == finished.meta["run_id"]
    assert started.meta["assigned_by"] == finished.meta["assigned_by"] == board.member
    # The ledger row has the same run id, and the close set its state.
    [ledger] = _ledger(board, board.tasks[0])
    assert str(ledger.run_id) == started.meta["run_id"]
    assert (ledger.member, ledger.agent, ledger.close_state) == (
        board.member, AGENT, "finished")
    assert _ledger(board, board.tasks[2]) == []


# ── 2. Two workers ──────────────────────────────────────────────────────────


def test_a_second_worker_sees_the_runs_of_the_first(
    board, runs, log, limit, app_engine,  # noqa: F811
) -> None:
    """Limit 2. Worker one starts two runs. Worker two holds none of them in
    ``_RUNS`` or ``_LIVE``, and its assignment still starts no run."""
    from gateway.routes.projects import agent_dispatch

    limit(2)

    async def go() -> list[asyncio.Task[None]]:
        async with tenant_engine_scope(board.url):
            runs.hold()
            await _assign(board, board.tasks[0])
            await _assign(board, board.tasks[1])
            held = list(agent_dispatch._RUNS)
            # Worker two: a process that started none of these runs.
            agent_dispatch._RUNS.clear()
            agent_dispatch._LIVE.clear()
            await _assign(board, board.tasks[2])
            second = list(agent_dispatch._RUNS)
            await _end(runs, held)
            return second

    second = asyncio.run(go())
    assert second == [], "the second worker started a run past the limit"
    assert len(runs.calls) == 2, runs.calls
    assert _states(board, board.tasks[2]) == ["capped"]


# ── 3. The race ─────────────────────────────────────────────────────────────


def test_two_assignments_at_once_start_exactly_the_limit(
    board, runs, log, limit, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """Limit 1. Two assignments run at once on two connections. Each waits
    0.5 s between its count and its "started" row. The advisory lock makes
    the second wait for the first commit, so exactly one run starts."""
    from gateway.routes.projects import agent_dispatch

    limit(1)
    real = agent_dispatch.record_activity

    async def slow(db: Any, **kw: Any) -> Any:
        if (kw.get("meta") or {}).get("state") == "started":
            await asyncio.sleep(0.5)
        return await real(db, **kw)

    monkeypatch.setattr(agent_dispatch, "record_activity", slow)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            runs.hold()
            await asyncio.gather(
                _assign(board, board.tasks[0]), _assign(board, board.tasks[1]),
            )
            await _end(runs)

    asyncio.run(go())
    states = _states(board, board.tasks[0]) + _states(board, board.tasks[1])
    assert len(runs.calls) == 1, runs.calls
    assert sorted(states) == ["capped", "finished", "started"], states


# ── 4. What holds a slot ────────────────────────────────────────────────────


def test_an_old_row_and_a_closed_run_hold_no_slot(
    board, runs, log, limit, app_engine,  # noqa: F811
) -> None:
    """Limit 1. A "started" row older than the window holds no slot. A run
    that ended holds none either. A fresh open row holds the one slot."""
    from gateway.routes.projects import agent_dispatch

    limit(1)
    _seed_started(board, board.tasks[0],
                  age_s=agent_dispatch.CAP_WINDOW_SECONDS + 40)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            await _assign(board, board.tasks[1])  # the old row is out
            await agent_dispatch.wait_for_runs()
            await _assign(board, board.tasks[2])  # the closed run is out
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    assert _states(board, board.tasks[1]) == ["started", "finished"]
    assert _states(board, board.tasks[2]) == ["started", "finished"]

    _seed_started(board, board.tasks[3], age_s=5)

    async def again() -> None:
        async with tenant_engine_scope(board.url):
            await _assign(board, board.tasks[4])
            await agent_dispatch.wait_for_runs()

    asyncio.run(again())
    assert _states(board, board.tasks[4]) == ["capped"]
    assert len(runs.calls) == 2, runs.calls


# ── 5. No member, and a limit of 0 ──────────────────────────────────────────


def test_an_event_with_no_member_starts_no_run(
    board, runs, log, limit, app_engine,  # noqa: F811
) -> None:
    from gateway.routes.projects import agent_dispatch

    limit(5)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            await _assign(board, board.tasks[0], member=None)
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    assert runs.calls == []
    [row] = _rows(board, board.tasks[0])
    assert (row.body, row.meta["state"], row.meta["reason"]) == (
        agent_dispatch.NO_MEMBER_BODY, "capped", "no_member",
    )


def test_a_limit_of_zero_starts_no_run(
    board, runs, log, limit, app_engine,  # noqa: F811
) -> None:
    """Chat reads 0 as "no cap". A dispatched run spends credits, so here 0
    starts nothing."""
    from gateway.routes.projects import agent_dispatch

    limit(0)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            await _assign(board, board.tasks[0])
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    assert runs.calls == []
    [row] = _rows(board, board.tasks[0])
    assert (row.meta["state"], row.meta["reason"], row.meta["limit"]) == (
        "capped", "limit", 0,
    )


# ── 6. The flag OFF ─────────────────────────────────────────────────────────


def test_with_the_flag_off_the_disabled_row_is_unchanged(
    board, runs, log, limit, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """Flag OFF, a limit of 0 and no member: the member still reads the one
    ``disabled`` row of before, and the cap writes nothing."""
    from gateway.routes.projects import agent_dispatch

    monkeypatch.delenv(agent_dispatch.DISPATCH_FLAG, raising=False)
    limit(0)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            await _assign(board, board.tasks[0], member=None)
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    assert runs.calls == []
    [row] = _rows(board, board.tasks[0])
    assert row.body == agent_dispatch.DISABLED_BODY
    assert row.meta == {"agent": AGENT, "agents": [AGENT], "state": "disabled"}
    assert log.warnings == []
    assert [e for e, _ in log.infos] == ["projects.agent_dispatch_disabled"]


# ── 7. A task delete ────────────────────────────────────────────────────────


def test_a_task_delete_does_not_free_the_slot_of_a_live_run(
    board, runs, log, limit, app_engine,  # noqa: F811
) -> None:
    """Limit 1. A run is live on task 0, and a member deletes task 0. The
    delete removes the timeline rows (``pm_activities`` cascades), and the
    ledger row stays. So the next assignment is still refused. When the
    run ends, its close frees the slot, though the task is gone."""
    from gateway.routes.projects import agent_dispatch

    limit(1)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            runs.hold()
            await _assign(board, board.tasks[0])
            with board.promoted.admin_engine.begin() as c:
                c.execute(text("DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                          {"t": board.tasks[0]})
            await _assign(board, board.tasks[1])
            await _end(runs)
            await _assign(board, board.tasks[2])
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    assert _states(board, board.tasks[1]) == ["capped"]
    [ledger] = _ledger(board, board.tasks[0])
    assert ledger.close_state == "finished"
    assert _states(board, board.tasks[2]) == ["started", "finished"]
    assert len(runs.calls) == 2, runs.calls


# ── 8. Each close path frees the slot by its run id ─────────────────────────


@pytest.mark.parametrize("ending", ["error", "timeout", "cancel"])
def test_a_run_that_fails_frees_its_slot(
    board, runs, log, limit, monkeypatch, ending, app_engine,  # noqa: F811
) -> None:
    """Limit 1. The run raises, times out, or a restart cancels it. Its
    close sets ``closed_at`` by run id, so the next assignment starts."""
    from gateway.routes.projects import agent_dispatch

    limit(1)
    real = runs.run_agent

    async def failing(agent: str, payload: dict[str, Any], **kw: Any) -> Any:
        if len(runs.calls) == 0:
            runs.calls.append((agent, payload, kw))
            if ending == "error":
                raise RuntimeError("the model is down")
            await asyncio.Event().wait()  # a run that never ends by itself
        return await real(agent, payload, **kw)

    monkeypatch.setitem(
        sys.modules, "orchestrator.executor", SimpleNamespace(run_agent=failing),
    )
    if ending == "timeout":
        monkeypatch.setattr(agent_dispatch, "AGENT_RUN_TIMEOUT_SECONDS", 0.2)

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            await _assign(board, board.tasks[0])
            if ending == "cancel":
                await asyncio.sleep(0.1)
                await agent_dispatch.stop_runs()
            await agent_dispatch.wait_for_runs()
            await _assign(board, board.tasks[1])
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    [ledger] = _ledger(board, board.tasks[0])
    assert ledger.close_state == "failed" and ledger.closed_at is not None
    assert _states(board, board.tasks[0]) == ["started", "failed"]
    assert _states(board, board.tasks[1]) == ["started", "finished"]


# ── 9. A database error in the cap ──────────────────────────────────────────


@pytest.mark.parametrize("where", ["count", "insert"])
def test_a_database_error_in_the_cap_starts_no_run(
    board, runs, log, limit, monkeypatch, where, app_engine,  # noqa: F811
) -> None:
    """The count fails before it reaches Postgres, or Postgres refuses the
    insert. The sink raises, writes no row and starts no run, and the
    pair leaves ``_LIVE``."""
    from gateway.routes.projects import agent_dispatch
    from sqlalchemy.exc import DBAPIError

    limit(5)
    if where == "count":
        real_text = agent_dispatch.text

        def broken(sql: str) -> Any:
            if sql == agent_dispatch._OPEN_RUNS_SQL:
                raise RuntimeError("the count failed")
            return real_text(sql)

        monkeypatch.setattr(agent_dispatch, "text", broken)
    else:
        monkeypatch.setattr(
            agent_dispatch, "_INSERT_RUN_SQL",
            agent_dispatch._INSERT_RUN_SQL.replace("task_id)", "no_such_column)", 1),
        )

    async def go() -> None:
        async with tenant_engine_scope(board.url):
            with pytest.raises((RuntimeError, DBAPIError)):
                await _assign(board, board.tasks[0])
            await agent_dispatch.wait_for_runs()

    asyncio.run(go())
    assert runs.calls == []
    assert _rows(board, board.tasks[0]) == []
    assert _ledger(board, board.tasks[0]) == []
    assert not agent_dispatch._LIVE
    assert [e for e, _ in log.warnings] == ["projects.agent_dispatch_cap_failed"]


# ── 10. The ledger and its migration ────────────────────────────────────────


def test_the_ledger_refuses_a_task_of_another_org(
    board, app_engine,  # noqa: F811
) -> None:
    """Bound to org A, a ledger row that names a task of org B is refused
    (the same-org guard of migration 575)."""
    from sqlalchemy.exc import DBAPIError

    other = board.promoted.org_a
    assert other != board.org
    with app_engine.connect() as c, pytest.raises(DBAPIError) as err, c.begin():
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                  {"o": other})
        c.execute(text(
            "INSERT INTO pm_agent_dispatch_runs (run_id, member, agent, "
            "task_id) VALUES (CAST(:r AS uuid), :m, :a, CAST(:t AS uuid))"),
            {"r": str(uuid.uuid4()), "m": board.member, "a": AGENT,
             "t": board.tasks[0]})
    assert "not a task of this organization" in str(err.value)


def test_the_migration_is_expand_only_and_forces_rls() -> None:
    """Found by content, never by number (R1)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "infra" / "postgres"
    [path] = [p for p in root.glob("*.sql")
              if "CREATE TABLE IF NOT EXISTS pm_agent_dispatch_runs"
              in p.read_text(encoding="utf-8")]
    sql = path.read_text(encoding="utf-8")
    flat = " ".join(sql.split())
    assert "ALTER TABLE pm_agent_dispatch_runs FORCE ROW LEVEL SECURITY" in flat
    assert "task_id UUID NOT NULL," in flat, "task_id must carry no key"
    assert "WHERE closed_at IS NULL" in flat
    code = "\n".join(line.split("--")[0] for line in sql.splitlines()).upper()
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "ALTER COLUMN"):
        assert word not in code, word
