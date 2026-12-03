"""WS-SF SF-8b — the three write-back hooks against a real Postgres (R8).

Spec: ``project-docs/specs/software_factory.md`` §4.3.4 (task 4391).
Code: ``gateway/github_writeback.py`` (``on_claim``, ``on_triaged``,
``on_release``, ``task_issues``, ``_repo_on``) and the call sites in
``routes/projects/tasks.py``, ``routes/projects/intake.py`` and
``routes/releases.py``.

**R8**, a real Postgres: the promoted phase-4 catalog, as the NON-privileged
role (FORCE RLS). The claim, the accept, the duplicate ruling and the release
record go through the real routers. The job is the real ``jobs`` row.

What it shows (§4.3.4 "Done when"):

* Each hook enqueues ONE job in the tenant transaction of its change, for an
  opted-in repo of an allowed org only.
* A second claim of the task enqueues nothing new.
* A repo that did not opt in, or a task of another org, gets nothing.
* With the flag off, no hook enqueues.
* A rolled-back change leaves no job.
* The handler's read of the repo row (decision A) sees the opt-in.

R7, the mutations. Each one turns a test here red:

* **H1** ``claim_task`` calls the hook on every claim ->
  ``test_a_second_claim_enqueues_nothing_new``.
* **H2** the hook enqueues before the gate -> ``test_the_flag_off_enqueues_nothing``.
* **H3** ``task_issues`` drops the opt-in -> ``test_a_repo_not_opted_in_gets_nothing``.

Run it on a private database::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://... \\
      uv run pytest tests/unit/test_github_writeback_hooks_r8.py -v -rs
"""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_release_events_r8 import _body, _post, _raw

pytestmark = _DB_GATE

ADMIN_A = "sf8b-admin@a-writeback.test"
ADMIN_B = "sf8b-admin@b-writeback.test"
KIND = "github.writeback"
INSTALLATION = 7_001


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


def _exec(p: Any, sql: str, **params: Any) -> Any:
    with p.admin_engine.begin() as c:
        return c.execute(text(sql), params)


def _lanes(p: Any, org: str, proj: dict[str, Any]) -> None:
    """Add a triage and an in progress lane to the root of *proj*."""
    for name, category, position in (("Triage", "triage", 5), ("Doing", "in_progress", 15)):
        sid = str(uuid.uuid4())
        _exec(p, "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, "
                 "category, position) VALUES (:id, :o, :proj, :n, :c, :pos)",
              id=sid, o=org, proj=proj["root"], n=name, c=category, pos=position)
        proj["lanes"][category] = sid


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    w = SimpleNamespace(p=p)
    w.admin_a = b._principal(ADMIN_A, p.org_a)
    w.admin_b = b._principal(ADMIN_B, p.org_b)
    w.proj_a = b.project(p, p.org_a, ADMIN_A, grant="org")
    w.proj_b = b.project(p, p.org_b, ADMIN_B, grant="org")
    _lanes(p, p.org_a, w.proj_a)
    _lanes(p, p.org_b, w.proj_b)
    return w


@pytest.fixture
def w(world, monkeypatch):
    p = world.p
    s = _settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", f"{p.org_a},{p.org_b}")
    monkeypatch.setattr(s, "release_record_secret", "r8-release-record-secret")
    monkeypatch.setattr(s, "release_record_org", p.org_a)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": KIND})
        c.execute(text("DELETE FROM pm_github_repos"))
        c.execute(text("DELETE FROM pm_release_events"))
        c.execute(text("DELETE FROM pm_task_refs"))
    return world


def _linked(w: Any, org: str, *, opted_in: bool = True, category: str = "todo",
            intake: bool = False, number: int = 7) -> tuple[str, int, str]:
    """A task of *org* that a GitHub issue holds. Answers ``(task, repo_id,
    full_name)``."""
    p = w.p
    proj, email = (w.proj_a, ADMIN_A) if org == p.org_a else (w.proj_b, ADMIN_B)
    task = b.task(p, org, email, proj, category=category, title="SF-8b secret title")
    repo_id = random.randint(1, 2**40)
    full_name = f"acme/wb-{repo_id}"
    _exec(p, "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, "
             "full_name, issues_enabled, enabled_at, enabled_by, writeback_enabled) "
             "VALUES (CAST(:o AS uuid), :r, :i, :n, true, now(), :e, :wb)",
          o=org, r=repo_id, i=INSTALLATION, n=full_name, e=email, wb=opted_in)
    _exec(p, "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
             "task_id, issue_updated_at, state, seen_hash, written_hash) VALUES "
             "(CAST(:o AS uuid), :r, :n, CAST(:t AS uuid), now(), 'open', 'h', 'h')",
          o=org, r=repo_id, n=number, t=task)
    if intake:
        _exec(p, "INSERT INTO pm_intake (task_id, status, source, source_ref, "
                 "organization_id, created_by) VALUES (CAST(:t AS uuid), 'pending', "
                 "'github', :ref, CAST(:o AS uuid), 'system:github')",
              t=task, ref=f"{full_name}#{number}", o=org)
    return task, repo_id, full_name


def _jobs(w: Any) -> list[Any]:
    with w.p.admin_engine.begin() as c:
        return c.execute(text(
            "SELECT organization_id::text AS org, dedupe_key, payload FROM jobs "
            "WHERE kind = :k ORDER BY created_at"), {"k": KIND}).fetchall()


def _drop_jobs(w: Any) -> None:
    _exec(w.p, "DELETE FROM jobs WHERE kind = :k", k=KIND)


async def _call(w: Any, user: Any, method: str, path: str, body: dict | None = None) -> Any:
    async with b._session(w.p) as call:
        return await call(user, method, path, body)


# ── The claim ───────────────────────────────────────────────────────────────


async def test_a_claim_enqueues_one_in_progress_job(w) -> None:
    task, repo_id, full_name = _linked(w, w.p.org_a)
    got = await _call(w, w.admin_a, "POST", f"/projects/tasks/{task}/claim")
    assert got.status_code == 200, got.text
    assert got.json()["moved"] is True
    jobs = _jobs(w)
    assert len(jobs) == 1
    assert jobs[0].org == w.p.org_a
    assert jobs[0].dedupe_key == f"sf8:{repo_id}:7:in_progress"
    assert jobs[0].payload["full_name"] == full_name
    assert "SF-8b secret title" not in repr(jobs[0].payload)


async def test_a_second_claim_enqueues_nothing_new(w) -> None:
    task, _, _ = _linked(w, w.p.org_a)
    assert (await _call(w, w.admin_a, "POST", f"/projects/tasks/{task}/claim")).status_code == 200
    # Drop the first job, so a dedupe hit cannot hide a second enqueue.
    _drop_jobs(w)
    again = await _call(w, w.admin_a, "POST", f"/projects/tasks/{task}/claim")
    assert again.status_code == 200, again.text
    assert again.json()["moved"] is False
    assert _jobs(w) == []


async def test_a_repo_not_opted_in_gets_nothing(w) -> None:
    task, _, _ = _linked(w, w.p.org_a, opted_in=False)
    assert (await _call(w, w.admin_a, "POST", f"/projects/tasks/{task}/claim")).status_code == 200
    assert _jobs(w) == []


async def test_an_org_that_the_flag_does_not_list_gets_nothing(w, monkeypatch) -> None:
    monkeypatch.setattr(_settings(), "github_writeback_orgs", w.p.org_a)
    task, _, _ = _linked(w, w.p.org_b)
    assert (await _call(w, w.admin_b, "POST", f"/projects/tasks/{task}/claim")).status_code == 200
    assert _jobs(w) == []


async def test_the_flag_off_enqueues_nothing(w, monkeypatch) -> None:
    monkeypatch.setattr(_settings(), "github_writeback_orgs", "")
    task, _, _ = _linked(w, w.p.org_a)
    assert (await _call(w, w.admin_a, "POST", f"/projects/tasks/{task}/claim")).status_code == 200
    task2, _, _ = _linked(w, w.p.org_a, category="triage", intake=True, number=8)
    accepted = await _call(w, w.admin_a, "POST", f"/projects/intake/{task2}/accept",
                           {"status_id": w.proj_a["lanes"]["todo"]})
    assert accepted.status_code == 200, accepted.text
    assert _jobs(w) == []


# ── The rulings ─────────────────────────────────────────────────────────────


async def test_a_person_accept_enqueues_one_triaged_job(w) -> None:
    task, repo_id, _ = _linked(w, w.p.org_a, category="triage", intake=True)
    got = await _call(w, w.admin_a, "POST", f"/projects/intake/{task}/accept",
                      {"status_id": w.proj_a["lanes"]["todo"]})
    assert got.status_code == 200, got.text
    jobs = _jobs(w)
    assert [j.dedupe_key for j in jobs] == [f"sf8:{repo_id}:7:triaged"]
    assert "verdict" not in jobs[0].payload


async def test_a_duplicate_ruling_names_the_original_issue(w) -> None:
    original, _, _ = _linked(w, w.p.org_a, number=3)
    task, repo_id, full_name = _linked(w, w.p.org_a, category="triage", intake=True)
    # The original sits in the same repo, so the words may name its number.
    _exec(w.p, "UPDATE pm_github_issues SET repo_id = :r WHERE task_id = CAST(:t AS uuid)",
          r=repo_id, t=original)
    got = await _call(w, w.admin_a, "POST", f"/projects/intake/{task}/duplicate",
                      {"duplicate_of_task_id": original})
    assert got.status_code == 200, got.text
    jobs = _jobs(w)
    assert len(jobs) == 1
    assert jobs[0].payload["verdict"] == "duplicate"
    assert jobs[0].payload["duplicate_of"] == f"{full_name}#3"


# ── The release record ──────────────────────────────────────────────────────


async def test_a_release_record_enqueues_one_live_job(w) -> None:
    task, repo_id, _ = _linked(w, w.p.org_a)
    b.ref(w.p, w.p.org_a, task, 601, "merged", merged="now() - interval '1 hour'")
    body = _body(w, pr_refs=[f"{b.REPO}#601"])
    got = await _post(w, _raw(body))
    assert got.status_code == 201, got.text
    jobs = _jobs(w)
    assert [j.dedupe_key for j in jobs] == [f"sf8:{repo_id}:7:live"]
    assert jobs[0].org == w.p.org_a
    # The same record again adds no ref, so it enqueues nothing new.
    _drop_jobs(w)
    again = await _post(w, _raw(body))
    assert again.status_code == 200, again.text
    assert _jobs(w) == []


async def test_a_release_of_130_issues_ends_with_130_live_comments(w, monkeypatch) -> None:
    """SF-8d: past the cap, an issue waits for a later batch. None is lost."""
    from gateway import github_sync
    from gateway import github_writeback as wb
    from gateway.jobs import worker

    first, repo_id, _ = _linked(w, w.p.org_a, number=1)
    tasks = [first]
    for number in range(2, 131):
        task = b.task(w.p, w.p.org_a, ADMIN_A, w.proj_a, category="todo")
        _exec(w.p, "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
                   "task_id, issue_updated_at, state, seen_hash, written_hash) VALUES "
                   "(CAST(:o AS uuid), :r, :n, CAST(:t AS uuid), now(), 'open', 'h', 'h')",
              o=w.p.org_a, r=repo_id, n=number, t=task)
        tasks.append(task)
    for task in tasks:
        b.ref(w.p, w.p.org_a, task, 603, "merged", merged="now() - interval '1 hour'")
    got = await _post(w, _raw(_body(w, pr_refs=[f"{b.REPO}#603"])))
    assert got.status_code == 201, got.text
    assert len(_jobs(w)) == 130

    posted: list[int] = []

    async def _installation(org: str) -> int:
        return INSTALLATION

    async def _none(*a: Any) -> None:
        return None

    async def _post_comment(installation: int, repo: Any, issue: int, body: str) -> int:
        posted.append(issue)
        return 10_000 + issue

    monkeypatch.setattr(github_sync, "installation_of_org", _installation)
    monkeypatch.setattr(wb, "_find_marked", _none)
    monkeypatch.setattr(wb, "_post", _post_comment)
    monkeypatch.setattr(wb, "_close", _none)

    async def _drain(at: datetime) -> None:
        for _ in range(200):
            if await worker.run_one(w.p.org_a, at) is None:
                return
        raise AssertionError("the queue did not drain")

    now = datetime.now(UTC) + timedelta(minutes=1)
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        await _drain(now)
        assert len(posted) == wb.MAX_LIVE_JOBS
        await _drain(now + wb.LIVE_BATCH_GAP)
    assert sorted(posted) == list(range(1, 131))


async def test_a_release_ref_of_a_repo_not_opted_in_gets_nothing(w) -> None:
    task, _, _ = _linked(w, w.p.org_a, opted_in=False)
    b.ref(w.p, w.p.org_a, task, 602, "merged", merged="now() - interval '1 hour'")
    got = await _post(w, _raw(_body(w, pr_refs=[f"{b.REPO}#602"])))
    assert got.status_code == 201, got.text
    assert _jobs(w) == []


async def test_a_release_record_never_reaches_another_org(w) -> None:
    task, _, _ = _linked(w, w.p.org_b)
    b.ref(w.p, w.p.org_b, task, 603, "merged", merged="now() - interval '1 hour'")
    got = await _post(w, _raw(_body(w, pr_refs=[f"{b.REPO}#603"])))
    assert got.status_code == 201, got.text
    assert _jobs(w) == []


# ── The tenant transaction ──────────────────────────────────────────────────


async def test_a_rolled_back_change_leaves_no_job(w) -> None:
    from gateway import github_writeback as wb
    from gateway.db import tenant_session

    task, _, _ = _linked(w, w.p.org_a)
    org = w.p.org_a
    url = w.p.app_url.render_as_string(hide_password=False)
    with pytest.raises(RuntimeError):
        async with tenant_engine_scope(url), tenant_session(org) as db:
            assert await wb.on_claim(db, org, task) == 1
            raise RuntimeError("the change fails after the hook")
    assert _jobs(w) == []


async def test_the_send_time_read_sees_the_opt_in(w) -> None:
    from gateway import github_writeback as wb

    _, on_id, on_name = _linked(w, w.p.org_a)
    _, off_id, _ = _linked(w, w.p.org_a, opted_in=False)
    _, b_id, _ = _linked(w, w.p.org_b)
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        assert await wb._repo_on(w.p.org_a, on_id) == on_name
        assert await wb._repo_on(w.p.org_a, off_id) is None
        # FORCE RLS: org A never reads the repo row of org B.
        assert await wb._repo_on(w.p.org_a, b_id) is None
