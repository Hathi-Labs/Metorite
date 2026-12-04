"""SF-8b (task 4391): the three write-back hooks, hermetic.

Spec: ``project-docs/specs/software_factory.md`` §4.3.4. The hooks are
``github_writeback.on_claim``, ``on_triaged`` and ``on_release``. They are
called from ``claim_task``, ``accept_intake`` and ``duplicate_intake``, and
``receive_release_record``.

What this file holds:

* The gate runs first. With the flag off, no hook runs SQL or opens a
  savepoint (a counting fake session).
* Each enqueue runs inside a savepoint. A failure there is swallowed, and
  the hook answers 0 with no raise.
* The release hook queues one job for each issue. At most ``MAX_LIVE_JOBS``
  come due together, and each next batch waits ``LIVE_BATCH_GAP`` (SF-8d).
* A source fence: the claim hook runs only under ``moved is not None``, and
  each Triaged hook only under ``user.agent is None``.
* The handler reads the repo row again at send time. A repo that opted out
  after the enqueue gets no write (decision A).

The R8 suite is ``tests/unit/test_github_writeback_hooks_r8.py``.
"""

from __future__ import annotations

import ast
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_common import get_settings
from gateway import github_writeback as wb
from gateway.jobs import queue

ORG = "11111111-1111-1111-1111-111111111111"
TASK = "33333333-3333-3333-3333-333333333333"
ORIGINAL = "44444444-4444-4444-4444-444444444444"
REPO = "acme/widgets"
LIVE_AT = datetime(2026, 12, 1, 14, 0, tzinfo=UTC)
SECRET = "SENTINEL-PRIVATE-TASK-TEXT"
_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"


class _Nested:
    def __init__(self, db: FakeDB) -> None:
        self.db = db

    async def __aenter__(self) -> None:
        self.db.savepoints += 1
        self.db.depth += 1

    async def __aexit__(self, *exc: Any) -> bool:
        self.db.depth -= 1
        return False


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    def fetchall(self) -> list[Any]:
        return self.rows


class FakeDB:
    """A tenant session that counts statements and savepoints."""

    def __init__(self, issues: list[Any] | None = None,
                 refs: list[Any] | None = None) -> None:
        self.statements = 0
        self.savepoints = 0
        self.depth = 0
        self.issues = issues or []
        self.refs = refs or []

    def begin_nested(self) -> _Nested:
        return _Nested(self)

    async def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        self.statements += 1
        sql = str(statement)
        if "FROM pm_github_issues" in sql:
            ids = set((params or {}).get("ids") or [])
            return _Result([r for r in self.issues if r.task_id in ids])
        if "FROM pm_task_refs" in sql:
            return _Result(list(self.refs))
        raise AssertionError(f"unexpected SQL: {sql[:40]}")


def _issue(task_id: str, number: int, *, repo_id: int = 4242, full_name: str = REPO,
           enabled: bool = True) -> SimpleNamespace:
    return SimpleNamespace(task_id=task_id, repo_id=repo_id, issue_number=number,
                           full_name=full_name, enabled=enabled)


@pytest.fixture
def on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", ORG)


@pytest.fixture
def jobs(monkeypatch):
    """The queue: each enqueue is recorded with the savepoint depth."""
    seen: list[dict[str, Any]] = []

    async def _enqueue(db: Any, kind: str, payload: dict[str, Any], **kw: Any) -> queue.Enqueued:
        seen.append({"kind": kind, "payload": payload, "depth": db.depth, **kw})
        return queue.Enqueued(f"job-{len(seen)}", True)

    monkeypatch.setattr(queue, "enqueue", _enqueue)
    return seen


# ── The gate runs first ─────────────────────────────────────────────────────


async def test_with_the_flag_off_no_hook_runs_sql(monkeypatch, jobs) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", "")
    db = FakeDB(issues=[_issue(TASK, 7)], refs=[SimpleNamespace(task_id=TASK, ref=f"{REPO}#5")])
    assert await wb.on_claim(db, ORG, TASK) == 0
    assert await wb.on_triaged(db, ORG, TASK) == 0
    assert await wb.on_triaged(db, ORG, TASK, duplicate_of_task_id=ORIGINAL) == 0
    assert await wb.on_release(db, ORG, [f"{REPO}#5"], LIVE_AT) == 0
    assert (db.statements, db.savepoints, jobs) == (0, 0, [])


async def test_another_org_runs_no_sql(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)])
    assert await wb.on_claim(db, "22222222-2222-2222-2222-222222222222", TASK) == 0
    assert await wb.on_claim(db, None, TASK) == 0
    assert (db.statements, jobs) == (0, [])


# ── Each hook ───────────────────────────────────────────────────────────────


async def test_the_claim_queues_in_progress_in_a_savepoint(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)])
    assert await wb.on_claim(db, ORG, TASK) == 1
    assert len(jobs) == 1 and jobs[0]["depth"] >= 1
    assert jobs[0]["dedupe_key"] == "sf8:4242:7:in_progress"
    assert jobs[0]["payload"]["step"] == "in_progress"


async def test_a_repo_that_did_not_opt_in_gets_no_job(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7, enabled=False)])
    assert await wb.on_claim(db, ORG, TASK) == 0
    assert jobs == []


async def test_a_task_with_no_issue_gets_no_job(on, jobs) -> None:
    assert await wb.on_claim(FakeDB(), ORG, TASK) == 0
    assert jobs == []


async def test_accept_queues_planned(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)])
    assert await wb.on_triaged(db, ORG, TASK) == 1
    payload = jobs[0]["payload"]
    assert payload["step"] == "triaged" and "verdict" not in payload
    assert "planned" in wb.render("triaged", full_name=REPO)


async def test_a_duplicate_names_the_issue_of_the_original(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7), _issue(ORIGINAL, 3)])
    assert await wb.on_triaged(db, ORG, TASK, duplicate_of_task_id=ORIGINAL) == 1
    payload = jobs[0]["payload"]
    assert payload["verdict"] == "duplicate" and payload["duplicate_of"] == f"{REPO}#3"
    assert payload["issue_number"] == 7


async def test_a_duplicate_of_a_task_with_no_issue_has_no_number(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)])
    assert await wb.on_triaged(db, ORG, TASK, duplicate_of_task_id=ORIGINAL) == 1
    assert "duplicate_of" not in jobs[0]["payload"]


async def test_no_payload_holds_task_text(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)],
                refs=[SimpleNamespace(task_id=TASK, ref=f"{REPO}#5")])
    await wb.on_claim(db, ORG, TASK)
    await wb.on_triaged(db, ORG, TASK)
    await wb.on_release(db, ORG, [f"{REPO}#5"], LIVE_AT)
    allowed = {"repo_id", "full_name", "writeback_enabled", "issue_number", "step",
               "verdict", "duplicate_of", "live_at", "pr_ref"}
    for job in jobs:
        assert set(job["payload"]) <= allowed
        assert SECRET not in repr(job)


async def test_release_queues_live_with_the_same_repo_pr(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)],
                refs=[SimpleNamespace(task_id=TASK, ref="other/repo#9"),
                      SimpleNamespace(task_id=TASK, ref=f"{REPO}#5")])
    assert await wb.on_release(db, ORG, ["other/repo#9", f"{REPO}#5"], LIVE_AT) == 1
    payload = jobs[0]["payload"]
    assert payload["step"] == "live" and payload["pr_ref"] == f"{REPO}#5"


async def test_release_with_no_live_at_queues_nothing(on, jobs) -> None:
    db = FakeDB(issues=[_issue(TASK, 7)])
    assert await wb.on_release(db, ORG, [f"{REPO}#5"], None) == 0
    assert db.statements == 0


async def test_release_spreads_the_jobs_over_batches_and_drops_none(on, jobs) -> None:
    n = 2 * wb.MAX_LIVE_JOBS + 30
    tasks = [f"00000000-0000-0000-0000-{i:012d}" for i in range(n)]
    db = FakeDB(issues=[_issue(t, i + 1) for i, t in enumerate(tasks)],
                refs=[SimpleNamespace(task_id=t, ref=f"{REPO}#{i + 1}")
                      for i, t in enumerate(tasks)])
    before = datetime.now(UTC)
    with structlog.testing.capture_logs() as caps:
        got = await wb.on_release(db, ORG, [f"{REPO}#{i + 1}" for i in range(n)], LIVE_AT)
    assert got == n == len(jobs)
    assert len({j["dedupe_key"] for j in jobs}) == n
    first = [j for j in jobs if j["run_at"] is None]
    assert len(first) == wb.MAX_LIVE_JOBS
    later = Counter(j["run_at"] for j in jobs if j["run_at"] is not None)
    due = sorted(later)
    assert [later[d] for d in due] == [wb.MAX_LIVE_JOBS, 30]
    assert due[0] >= before + wb.LIVE_BATCH_GAP
    assert due[1] - due[0] == wb.LIVE_BATCH_GAP
    lines = [c for c in caps if c["event"] == "github_writeback.live_spread"]
    assert len(lines) == 1 and lines[0]["found"] == n and lines[0]["cap"] == wb.MAX_LIVE_JOBS
    assert set(lines[0]) <= {"event", "log_level", "found", "cap", "timestamp", "logger"}


# ── The savepoint ───────────────────────────────────────────────────────────


async def test_a_failed_enqueue_is_swallowed(on, monkeypatch) -> None:
    async def _boom(db: Any, kind: str, payload: dict[str, Any], **kw: Any) -> Any:
        raise RuntimeError(f"INSERT failed for {SECRET}")

    monkeypatch.setattr(queue, "enqueue", _boom)
    db = FakeDB(issues=[_issue(TASK, 7)])
    with structlog.testing.capture_logs() as caps:
        assert await wb.on_claim(db, ORG, TASK) == 0
        assert await wb.on_triaged(db, ORG, TASK) == 0
    lines = [c for c in caps if c["event"] == "github_writeback.enqueue_failed"]
    assert len(lines) == 2 and lines[0]["error"] == "RuntimeError"
    assert SECRET not in repr(caps)


async def test_a_failed_map_is_swallowed(on, jobs) -> None:
    class Broken(FakeDB):
        async def execute(self, *a: Any, **k: Any) -> Any:
            raise RuntimeError("relation does not exist")

    assert await wb.on_claim(Broken(), ORG, TASK) == 0
    assert await wb.on_release(Broken(), ORG, [f"{REPO}#5"], LIVE_AT) == 0
    assert jobs == []


# ── The handler reads the repo row at send time (decision A) ────────────────


async def test_the_handler_refuses_a_repo_that_opted_out_after_the_enqueue(
        on, monkeypatch) -> None:
    sent: list[Any] = []
    settled: list[str] = []

    async def _repo_on(org: str, repo_id: int) -> str | None:
        return None

    async def _installation(org: str) -> int:
        sent.append("installation")
        return 99

    async def _settle(org: str, claim: Any) -> None:
        settled.append(org)

    monkeypatch.setattr(wb, "_repo_on", _repo_on)
    monkeypatch.setattr(wb.github_sync, "installation_of_org", _installation)
    monkeypatch.setattr(wb, "_settle", _settle)
    payload = wb.build_payload(repo_id=4242, full_name=REPO, writeback_enabled=True,
                               issue_number=7, step="in_progress")
    claim = queue.Claim(id="job-1", organization_id=ORG, kind=wb.KIND, payload=payload,
                        attempts=1, max_attempts=5, token="tok-1")
    await wb.send_step(ORG, payload, claim)
    assert sent == [] and settled == [ORG]


# ── The release record: the refs that this write made live ──────────────────


def test_newly_live_refs() -> None:
    from gateway.routes import releases

    row = SimpleNamespace(pr_refs=["a/b#1", "a/b#2"], live_at=LIVE_AT)
    assert releases._newly_live(None, row) == ["a/b#1", "a/b#2"]
    old = SimpleNamespace(pr_refs=["a/b#1"], live_at=LIVE_AT)
    assert releases._newly_live(old, row) == ["a/b#2"]
    assert releases._newly_live(SimpleNamespace(pr_refs=["a/b#1"], live_at=None), row) == [
        "a/b#1", "a/b#2"]
    assert releases._newly_live(None, SimpleNamespace(pr_refs=["a/b#1"], live_at=None)) == []
    assert releases._newly_live(releases._UNREAD, row) == []


# ── The source fence of the call sites ──────────────────────────────────────


def _guards_of_call(path: Path, function: str, callee: str) -> list[list[str]]:
    """For each call of *callee* in *function*, the tests of its enclosing ifs."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[list[str]] = []

    def walk(node: ast.AST, guards: list[str]) -> None:
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == callee):
            found.append(list(guards))
        if isinstance(node, ast.If):
            walk(node.test, guards)
            for sub in node.body:
                walk(sub, [*guards, ast.unparse(node.test)])
            for sub in node.orelse:
                walk(sub, guards)
            return
        for child in ast.iter_child_nodes(node):
            walk(child, guards)

    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == function:
            for sub in node.body:
                walk(sub, [])
    return found


def test_the_claim_hook_runs_only_on_a_move() -> None:
    guards = _guards_of_call(_GATEWAY / "routes" / "projects" / "tasks.py",
                             "claim_task", "writeback_on_claim")
    assert guards == [["moved is not None"]]


@pytest.mark.parametrize("function", ["accept_intake", "duplicate_intake"])
def test_the_triaged_hook_runs_only_for_a_person(function: str) -> None:
    guards = _guards_of_call(_GATEWAY / "routes" / "projects" / "intake.py",
                             function, "writeback_on_triaged")
    assert guards == [["user.agent is None"]]


def test_the_release_hook_runs_inside_the_tenant_session() -> None:
    tree = ast.parse((_GATEWAY / "routes" / "releases.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "receive_release_record")
    withs = [n for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)
             and "tenant_session" in ast.unparse(n.items[0].context_expr)]
    calls = [n for w in withs for n in ast.walk(w) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "writeback_on_release"]
    assert len(calls) == 1
