"""WS-SF SF-1 — task vectors, the hermetic half (no database).

Spec: ``project-docs/specs/software_factory.md`` §3.1, task 4307.
Code: ``gateway/routes/projects/task_vectors.py``.

These run in every environment. They pin the rule of what gets a vector, the
md5 skip, the closed gate, the place of the visibility clause in the SQL, the
savepoint of the enqueue and the four write sites. The R8 half
(``test_task_vectors_r8.py``) proves the SQL against a real Postgres.

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``decide``: drop the test of ``eligible_type``.
  ``test_only_a_bug_or_a_ticket_gets_a_vector`` goes red.
* M2. ``decide``: embed when the md5 is the same.
  ``test_the_same_text_with_a_vector_is_never_sent_again`` goes red.
* M3. ``jobs_enabled``: drop the test of ``task_vectors_allowed``.
  ``test_the_flag_off_enqueues_nothing_and_sends_no_sql`` goes red.
* M4. ``run_job``: drop the test of ``task_vectors_allowed``.
  ``test_the_flag_off_makes_no_embed_call`` goes red.
* M5. ``nearest_sql``: drop the ``task_visibility_clause`` line.
  ``test_the_read_filters_by_visibility_in_sql`` goes red.
* M6. ``enqueue_embed``: drop the ``except``.
  ``test_a_failed_enqueue_never_raises_into_the_write`` goes red.
* M7. ``tasks.patch_task``: drop the ``enqueue_embed`` call.
  ``test_the_four_write_sites_enqueue`` goes red.
* M8. ``decide``: drop ``state.archived or``.
  ``test_an_archived_task_counts_as_closed`` goes red.
* M9. ``nearest_sql``: drop the ``triage`` line.
  ``test_the_read_leaves_out_triage_unless_asked`` goes red.
* M10. ``run_job``: settle with no SQL on ``no_member``.
  ``test_a_task_with_no_payer_is_parked`` goes red.
* M11. ``merge.merge_tasks``: drop the ``enqueue_embed`` call.
  ``test_the_archive_unarchive_and_merge_sites_enqueue`` goes red.
* M12. Write ``pm_task_vectors`` from another gateway module, or add a
  ``'task'`` kind to a ``kb_chunks`` CHECK.
  ``test_no_second_vector_store_for_tasks`` goes red.
* M13. ``run_job``: drop the ``402 in refused`` branch.
  ``test_only_a_refusal_for_credits_counts_no_failure`` goes red.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import structlog

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_llm import decide_policy
from gateway.jobs import worker
from gateway.routes.projects import core, flags, intake, task_vectors, tasks

ORG = "11111111-1111-1111-1111-111111111111"
TASK = "22222222-2222-2222-2222-222222222222"
SECRET = "the secret plan for the customer"


class _NoDatabase:
    """A session that fails on any use, so a test proves no SQL reached it."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"no SQL may run here ({name})")


def _state(**more: Any) -> task_vectors.TaskState:
    base: dict[str, Any] = {
        "task_id": TASK, "title": "Pump leaks", "description": "At plant 7",
        "category": "todo", "type_name": "Bug", "content_md5": "m1",
    }
    base.update(more)
    return task_vectors.TaskState(**base)


def _gate(monkeypatch: Any, *, orgs: str, worker_on: bool = True,
          registered: bool = True) -> None:
    monkeypatch.setattr(flags, "get_settings", lambda: SimpleNamespace(task_vectors_orgs=orgs))
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(job_queue=worker_on))
    kinds = [task_vectors.KIND] if registered else []
    monkeypatch.setattr(worker, "kinds", lambda: kinds)


# ── What gets a vector ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("type_name", "ok"), [
    ("Bug", True), ("bug", True), (" TICKET ", True), ("Ticket", True),
    ("Feature", False), ("Bugfix", False), ("", False), (None, False),
])
def test_only_a_bug_or_a_ticket_gets_a_vector(type_name: str | None, ok: bool) -> None:
    assert task_vectors.eligible_type(type_name) is ok
    assert task_vectors.decide(_state(type_name=type_name)) == ("embed" if ok else "none")


@pytest.mark.parametrize("category", sorted(core.CLOSING_CATEGORIES))
def test_a_closed_task_is_never_embedded(category: str) -> None:
    assert task_vectors.decide(_state(category=category)) == "none"
    closed_now = _state(category=category, has_row=True, row_md5="m1", has_vector=True)
    assert task_vectors.decide(closed_now) == "close"
    already = _state(category=category, has_row=True, row_md5="old", closed=True)
    assert task_vectors.decide(already) == "none", "a closed task keeps its old vector"


def test_a_type_change_away_drops_the_row() -> None:
    assert task_vectors.decide(_state(type_name="Feature", has_row=True)) == "drop"
    assert task_vectors.decide(_state(type_name=None, has_row=True)) == "drop"


def test_the_same_text_with_a_vector_is_never_sent_again() -> None:
    same = _state(has_row=True, row_md5="m1", has_vector=True)
    assert task_vectors.decide(same) == "none"
    assert task_vectors.decide(_state(has_row=True, row_md5="m0", has_vector=True)) == "embed"


def test_a_reopened_task_clears_its_mark_and_a_changed_one_is_sent() -> None:
    reopened = _state(has_row=True, row_md5="m1", has_vector=True, closed=True)
    assert task_vectors.decide(reopened) == "reopen"
    edited = _state(has_row=True, row_md5="m0", has_vector=True, closed=True)
    assert task_vectors.decide(edited) == "embed"


def test_a_failed_text_parks_after_the_last_try() -> None:
    tries = task_vectors.MAX_FAILURES
    assert task_vectors.decide(_state(has_row=True, row_md5="m1", failures=tries - 1)) == "embed"
    assert task_vectors.decide(_state(has_row=True, row_md5="m1", failures=tries)) == "none"
    assert task_vectors.decide(_state(has_row=True, row_md5="m2", failures=tries)) == "embed"


def test_the_text_is_the_title_and_the_description_clipped() -> None:
    assert task_vectors.task_text(_state()) == "Pump leaks\nAt plant 7"
    assert task_vectors.task_text(_state(description=None)) == "Pump leaks"
    long = _state(description="x" * (task_vectors.TEXT_CLIP * 2))
    assert len(task_vectors.task_text(long)) == task_vectors.TEXT_CLIP


# ── The gate and the trigger ────────────────────────────────────────────────


@pytest.mark.parametrize(("orgs", "worker_on", "registered", "open_"), [
    (ORG, True, True, True),
    ("*", True, True, True),
    (f" {ORG.upper()} ,x", True, True, True),
    ("", True, True, False),
    ("other", True, True, False),
    (ORG, False, True, False),
    (ORG, True, False, False),
])
def test_the_gate_needs_the_flag_the_worker_and_the_kind(
    monkeypatch: Any, orgs: str, worker_on: bool, registered: bool, open_: bool,
) -> None:
    _gate(monkeypatch, orgs=orgs, worker_on=worker_on, registered=registered)
    assert task_vectors.jobs_enabled(ORG) is open_
    assert task_vectors.jobs_enabled(None) is False


def test_the_flag_off_enqueues_nothing_and_sends_no_sql(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs="")
    row = SimpleNamespace(title="t", description=None, status_id="s", type_id="y")
    out = asyncio.run(task_vectors.enqueue_embed(_NoDatabase(), TASK, ORG, row=row))
    assert out is None
    assert asyncio.run(task_vectors.reconcile(_NoDatabase(), ORG, date(2026, 11, 29))) == 0


def test_an_edit_of_no_watched_field_enqueues_nothing(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs=ORG)
    before = SimpleNamespace(title="t", description="d", status_id="s", type_id="y", due_at=1)
    after = SimpleNamespace(title="t", description="d", status_id="s", type_id="y", due_at=2)
    out = asyncio.run(task_vectors.enqueue_embed(
        _NoDatabase(), TASK, ORG, row=after, before=before))
    assert out is None


def test_the_dedupe_key_follows_the_watched_fields() -> None:
    a = SimpleNamespace(title="t", description="d", status_id="s", type_id="y")
    b = SimpleNamespace(title="t", description="d", status_id="s2", type_id="y")
    assert task_vectors.dedupe_key(TASK, a) != task_vectors.dedupe_key(TASK, b)
    assert task_vectors.dedupe_key(TASK, a).startswith(f"task_embed:{TASK}:")
    assert len(task_vectors.dedupe_key(TASK, a)) <= 200


class _Savepoints:
    """A session with savepoints and nothing else."""

    def __init__(self) -> None:
        self.nested = 0

    @contextlib.asynccontextmanager
    async def _nested(self):
        self.nested += 1
        yield

    def begin_nested(self) -> Any:
        return self._nested()


def test_a_failed_enqueue_never_raises_into_the_write(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs=ORG)

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(task_vectors.queue, "enqueue", broken)
    db = _Savepoints()
    row = SimpleNamespace(title=SECRET, description=None, status_id="s", type_id="y")
    with structlog.testing.capture_logs() as caps:
        out = asyncio.run(task_vectors.enqueue_embed(db, TASK, ORG, row=row))
    assert out is None and db.nested == 1, "the enqueue ran in a savepoint"
    lines = [c for c in caps if c["event"] == "task_vectors.enqueue_failed"]
    assert len(lines) == 1 and lines[0]["error"] == "RuntimeError"
    assert SECRET not in repr(caps)


def test_the_four_write_sites_enqueue() -> None:
    """ALN-1's four sites call :func:`enqueue_embed` too, on the session of
    the write. A bulk create (``align`` False) leaves it to the reconcile."""
    for fn in (tasks.create_task_in, tasks.patch_task, tasks.move_task_in,
               intake.capture_task_in):
        source = inspect.getsource(fn)
        assert "await enqueue_embed(db, " in source, fn.__name__
    # SF-7: the capture core holds the enqueue, and the route calls the core
    # on the session of its write.
    route = inspect.getsource(intake.capture_intake)
    assert route.index("async with _tenant_session() as db:") < route.index(
        "await capture_task_in(") < route.index("await emit(")
    assert "before=before" in inspect.getsource(tasks.patch_task).split("enqueue_embed(")[1][:80]


# ── The job ─────────────────────────────────────────────────────────────────


class _Door:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str], *, org: str | None = None, **_: Any) -> Any:
        self.calls.append(list(texts))
        return [[0.1] * task_vectors.embed_door.EMBED_DIMS for _ in texts]


def _job_world(monkeypatch: Any, state: task_vectors.TaskState | None) -> tuple[_Door, list]:
    door = _Door()
    settled: list[Any] = []
    monkeypatch.setattr(task_vectors.embed_door, "embed", door)

    @contextlib.asynccontextmanager
    async def session(org: str):
        yield _NoDatabase()

    async def read(db: Any, org: str, task_id: str) -> Any:
        return None if state is None else (state, ["owner@x.test"])

    async def settle(org: str, claim: Any, sql: str | None = None,
                     params: dict | None = None) -> int:
        settled.append((sql, params))
        return 1

    async def payer(org: str, candidates: Any) -> tuple[str | None, bool]:
        return "owner@x.test", False

    monkeypatch.setattr(task_vectors, "tenant_session", session)
    monkeypatch.setattr(task_vectors, "read_state", read)
    monkeypatch.setattr(task_vectors, "_settle", settle)
    monkeypatch.setattr(task_vectors, "_payer", payer)
    return door, settled


def test_the_flag_off_makes_no_embed_call(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs="")
    door, settled = _job_world(monkeypatch, _state())
    asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
    assert door.calls == []
    assert settled == [(None, None)], "the job settles and writes nothing"


def test_a_new_bug_is_embedded_and_written_with_its_md5(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs=ORG)
    door, settled = _job_world(monkeypatch, _state())
    asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
    assert door.calls == [["Pump leaks\nAt plant 7"]]
    sql, params = settled[0]
    assert sql == task_vectors._VECTOR_SQL
    assert params["md5"] == "m1" and params["o"] == ORG and params["task_id"] == TASK


def test_an_unchanged_text_makes_no_embed_call(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs=ORG)
    door, settled = _job_world(
        monkeypatch, _state(has_row=True, row_md5="m1", has_vector=True))
    asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
    assert door.calls == [] and settled == [(None, None)]


def test_a_failed_vector_counts_a_failure(monkeypatch: Any) -> None:
    _gate(monkeypatch, orgs=ORG)
    _door, settled = _job_world(monkeypatch, _state())

    async def down(texts: list[str], **_: Any) -> Any:
        return [None]

    monkeypatch.setattr(task_vectors.embed_door, "embed", down)
    asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
    assert settled[0][0] == task_vectors._FAILED_SQL


@pytest.mark.parametrize(("status", "sql"), [
    (402, task_vectors._OUTDATED_SQL), (403, task_vectors._FAILED_SQL), (503, task_vectors._FAILED_SQL)])
def test_only_a_refusal_for_credits_counts_no_failure(
    monkeypatch: Any, status: int, sql: str,
) -> None:
    """Task 7289: a 402 clears only the vector of an older text."""
    _gate(monkeypatch, orgs=ORG)
    _door, settled = _job_world(monkeypatch, _state())

    async def refused(texts: list[str], *, on_refusal: Any, **_: Any) -> Any:
        on_refusal(status)
        return [None]

    monkeypatch.setattr(task_vectors.embed_door, "embed", refused)
    pause = decide_policy.ISOLATED_UNTIL[decide_policy.EMBED_JOBS_AREA]
    pause.clear()
    try:
        asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
        assert [s[0] for s in settled] == [sql]
        assert (ORG in pause) is (status == 402)
    finally:
        pause.clear()


def test_a_paused_org_makes_no_embed_call(monkeypatch: Any) -> None:
    """One refusal answers for the whole batch of the reconcile."""
    _gate(monkeypatch, orgs=ORG)
    door, settled = _job_world(monkeypatch, _state())
    decide_policy.start_cooldown(ORG, area=decide_policy.EMBED_JOBS_AREA)
    try:
        asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
    finally:
        decide_policy.ISOLATED_UNTIL[decide_policy.EMBED_JOBS_AREA].clear()
    assert door.calls == [] and [s[0] for s in settled] == [task_vectors._OUTDATED_SQL]


def test_the_write_is_guarded_on_the_md5_that_the_job_read() -> None:
    for sql in (task_vectors._VECTOR_SQL, task_vectors._FAILED_SQL):
        assert f"AND {task_vectors._MD5} = :md5" in sql


# ── The read ────────────────────────────────────────────────────────────────


def _vis(unrestricted: bool = False) -> Any:
    return core.Visibility(unrestricted=unrestricted, email="c@x.test", groups=("group:a",),
                           organization_id=ORG)


@pytest.mark.parametrize("unrestricted", [False, True])
def test_the_read_filters_by_visibility_in_sql(unrestricted: bool) -> None:
    vis = _vis(unrestricted)
    sql = task_vectors.nearest_sql(vis)
    clause = core.task_visibility_clause(vis, "t")
    where, order = sql.split(" WHERE ", 1)[1].split("ORDER BY", 1)
    assert clause in where, "the D12 clause sits in the WHERE"
    assert "JOIN pm_tasks t ON t.id = v.task_id" in sql
    assert "LIMIT :n" in order


class _Rows:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    def fetchall(self) -> list[Any]:
        return self.rows


class _ReadDb:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, stmt: Any, params: dict | None = None) -> Any:
        self.calls.append((str(stmt), dict(params or {})))
        return _Rows(self.rows)


def test_the_read_keeps_each_row_of_the_database_and_binds_the_visibility() -> None:
    """No filter after the fetch: each row the SQL answers comes back."""
    rows = [SimpleNamespace(task_id=f"t{i}", distance=0.1 * i, closed=False) for i in range(3)]
    db = _ReadDb(rows)
    vis = _vis()
    vec = [0.5] * task_vectors.embed_door.EMBED_DIMS
    out = asyncio.run(task_vectors.nearest(db, vis, vec, limit=3))
    assert [n.task_id for n in out] == ["t0", "t1", "t2"]
    sql, params = db.calls[-1]
    for key, value in vis.params.items():
        assert params[key] == value
    assert task_vectors.nearest_sql(vis) == sql


def test_a_visibility_with_no_org_reads_nothing() -> None:
    vis = core.Visibility(unrestricted=False, email="c@x.test", groups=(), organization_id=None)
    vec = [0.5] * task_vectors.embed_door.EMBED_DIMS
    assert asyncio.run(task_vectors.nearest(_NoDatabase(), vis, vec)) == []


# ── Registration ────────────────────────────────────────────────────────────


def test_the_kind_and_the_prune_hook_register_at_import(monkeypatch: Any) -> None:
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "prune_hooks", [])
    task_vectors.register_jobs()
    task_vectors.register_jobs(replace=True)
    assert worker.effects()[task_vectors.KIND] == ("own_rows", None)
    assert worker._HANDLERS[task_vectors.KIND].mode == "detached"
    assert worker.prune_hooks == [task_vectors.prune_hook]


# ── Fix round 1: archive, merge, triage and the parked row ──────────────────


def test_an_archived_task_counts_as_closed() -> None:
    assert task_vectors.decide(_state(archived=True)) == "none"
    row = {"has_row": True, "row_md5": "m1", "has_vector": True}
    assert task_vectors.decide(_state(archived=True, **row)) == "close"
    assert task_vectors.decide(_state(archived=True, closed=True, **row)) == "none"
    assert task_vectors.decide(_state(closed=True, **row)) == "reopen", "an unarchive"


def test_an_archive_changes_the_dedupe_key() -> None:
    a = SimpleNamespace(title="t", description="d", status_id="s", type_id="y",
                        archived_at=None)
    b = SimpleNamespace(title="t", description="d", status_id="s", type_id="y",
                        archived_at="2026-11-29")
    assert task_vectors.dedupe_key(TASK, a) != task_vectors.dedupe_key(TASK, b)


def test_the_archive_unarchive_and_merge_sites_enqueue() -> None:
    from gateway.routes.projects import merge

    assert "await enqueue_embed(db, str(source.id), " in inspect.getsource(merge.merge_tasks)
    assert "await enqueue_embed(db, task_id, " in inspect.getsource(tasks.unarchive_task)
    source = inspect.getsource(tasks)
    archive = source.split('{"archived_at": now()}', 1)[1][:400]
    assert "await enqueue_embed(db, task_id, " in archive


def test_the_read_leaves_out_triage_unless_asked() -> None:
    vis = _vis()
    clause = core.triage_exclusion_clause("t")
    assert clause in task_vectors.nearest_sql(vis).split("ORDER BY")[0]
    assert clause not in task_vectors.nearest_sql(vis, include_triage=True)


def test_the_read_passes_include_triage_to_the_sql() -> None:
    db = _ReadDb([])
    vec = [0.5] * task_vectors.embed_door.EMBED_DIMS
    asyncio.run(task_vectors.nearest(db, _vis(), vec, include_triage=True))
    assert core.triage_exclusion_clause("t") not in db.calls[-1][0]
    asyncio.run(task_vectors.nearest(db, _vis(), vec))
    assert core.triage_exclusion_clause("t") in db.calls[-1][0]


@pytest.mark.parametrize(("member", "failed", "sql"), [
    (None, False, "parked"), (None, True, None),
])
def test_a_task_with_no_payer_is_parked(
    monkeypatch: Any, member: str | None, failed: bool, sql: str | None,
) -> None:
    """No payer parks the row, so the reconcile moves on. A failed identity
    read parks nothing, so an outage never parks a batch."""
    _gate(monkeypatch, orgs=ORG)
    door, settled = _job_world(monkeypatch, _state())

    async def payer(org: str, candidates: Any) -> tuple[str | None, bool]:
        return member, failed

    monkeypatch.setattr(task_vectors, "_payer", payer)
    asyncio.run(task_vectors.run_job(ORG, {"task_id": TASK}, SimpleNamespace()))
    assert door.calls == []
    if sql is None:
        assert settled == [(None, None)]
    else:
        assert settled[0][0] == task_vectors._PARKED_SQL
        assert settled[0][1]["max_failures"] == task_vectors.MAX_FAILURES
        parked = _state(has_row=True, row_md5="m1", failures=task_vectors.MAX_FAILURES)
        assert task_vectors.decide(parked) == "none", "a parked row waits for an edit"


# ── No second vector store (software_factory.md §13) ────────────────────────


_REPO = Path(__file__).resolve().parents[2]


def test_no_second_vector_store_for_tasks() -> None:
    """SF-1 took seam (b): ONE table, ``pm_task_vectors``, and ONE module.

    * No migration adds a ``task`` source kind to ``kb_chunks``.
    * The migration of ``pm_task_vectors`` creates that table and no other.
    * No gateway module other than ``task_vectors.py`` names the table in SQL (import_discard.py lists it as a key).
    """
    migrations = sorted((_REPO / "infra" / "postgres").glob("[0-9]*_*.sql"))
    for path in migrations:
        sql = path.read_text(encoding="utf-8")
        if "kb_chunks" in sql and "source_kind" in sql:
            assert "'task'" not in sql, f"{path.name}: kb_chunks takes no task kind"
    owners = [p for p in migrations
              if "CREATE TABLE IF NOT EXISTS pm_task_vectors" in p.read_text(encoding="utf-8")]
    assert len(owners) == 1
    created = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)",
                         owners[0].read_text(encoding="utf-8"))
    assert created == ["pm_task_vectors"]
    gateway = _REPO / "apps" / "services" / "gateway" / "gateway"
    naming = sorted(p.relative_to(gateway).as_posix() for p in gateway.rglob("*.py")
                    if "pm_task_vectors" in p.read_text(encoding="utf-8"))
    # import_discard.py names the table once, as a key of its ignore list.
    assert naming == ["routes/projects/import_discard.py", "routes/projects/task_vectors.py"]
