"""WS-SF SF-8a — the write-back ledger and the sender against a real Postgres (R8).

Spec: ``project-docs/specs/software_factory.md`` §4.3.3 (task 4315).
Table: ``pm_github_writeback`` (migration 557). Code: ``gateway/github_writeback.py``.

**R8**, a real Postgres: the promoted phase-4 catalog, as the NON-privileged
role (FORCE RLS). The sender runs through the real job queue: the real
``enqueue_step`` in ``tenant_session(org)``, then ``worker.run_one``. GitHub
is a fake at the level of the HTTP door (``github_app.call``), with the
recorded payloads of ``test_github_writeback.py``. No test reaches
``api.github.com``.

R7, the mutations. Each one turns a test here red:

* **L1** the migration drops FORCE (or ENABLE) ROW LEVEL SECURITY ->
  ``test_force_rls_holds_for_the_app_role``.
* **L2** the unique index drops ``organization_id`` ->
  ``test_the_unique_key_holds_and_two_orgs_never_meet`` (org B cannot write
  the same step of the same issue).
* **L3** the unique index is gone -> the same test (a second row lands).
* **L4** ``_RECORD_SQL`` loses ``ON CONFLICT`` -> ``test_a_second_send_edits_*``
  (a unique violation, so the job retries and never settles).
* **L5** ``_LEDGER_SQL`` ignores the step -> ``test_the_crash_window_*``.
* **L6** the state CHECK is gone -> ``test_the_state_check_refuses_another_word``.

Run it on a private database::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://... \\
      uv run pytest tests/unit/test_github_writeback_r8.py -v -rs
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_github_writeback import (
    INSTALLATION,
    ISSUE,
    LIVE_AT,
    REPO,
    REPO_ID,
    TOKEN,
    FakeGitHub,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_INSERT = (
    "INSERT INTO pm_github_writeback (repo_id, issue_number, step, comment_id, state) "
    "VALUES (:r, :i, :s, :c, :st)"
)


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


@pytest.fixture
def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    s = _settings()
    monkeypatch.setattr(s, "github_app_enabled", True)
    monkeypatch.setattr(s, "github_app_orgs", "*")
    monkeypatch.setattr(s, "github_writeback_orgs", promoted.org_a)
    monkeypatch.setattr(s, "github_app_slug", "metorite")
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_github_writeback"))
        c.execute(text("DELETE FROM jobs WHERE kind = 'github.writeback'"))
    return promoted


@pytest.fixture
def gh(monkeypatch):
    from gateway import github_sync
    from gateway.connections import github as github_connection
    from gateway.connections import github_app

    fake = FakeGitHub()
    monkeypatch.setattr(github_app, "call", fake.call)

    async def _token(installation_id: int, *, now: Any = None) -> str:
        assert installation_id == INSTALLATION
        return TOKEN

    async def _refuse(*a: Any, **k: Any) -> Any:
        raise AssertionError("a legacy or App-level credential was asked for")

    async def _installation(org: str) -> int:
        return INSTALLATION

    monkeypatch.setattr(github_app, "installation_token", _token)
    monkeypatch.setattr(github_app, "app_call", _refuse)
    monkeypatch.setattr(github_connection, "token_or_none", _refuse)
    monkeypatch.setattr(github_connection, "token_for_org", _refuse)
    async def _repo_on(org: str, repo_id: int) -> str | None:
        # SF-8b reads the repo row at send time. This suite plants no
        # ``pm_github_repos`` row, so the read answers the payload's repo.
        # ``test_github_writeback_hooks_r8.py`` runs the real read.
        return REPO

    from gateway import github_writeback as wb

    monkeypatch.setattr(github_sync, "installation_of_org", _installation)
    monkeypatch.setattr(wb, "_repo_on", _repo_on)
    return fake


def _rows(w: Any) -> list[Any]:
    with w.admin_engine.begin() as c:
        return c.execute(text(
            "SELECT organization_id::text AS org, repo_id, issue_number, step, comment_id, "
            "state FROM pm_github_writeback ORDER BY step")).fetchall()


async def _enqueue_and_run(w: Any, org: str, step: str, **over: Any) -> tuple[Any, str | None]:
    from gateway import github_writeback as wb
    from gateway.db import tenant_session
    from gateway.jobs import worker

    now = datetime.now(UTC)
    async with tenant_engine_scope(w.app_url.render_as_string(hide_password=False)):
        async with tenant_session(org) as db:
            queued = await wb.enqueue_step(
                db, org, repo_id=REPO_ID, full_name=REPO, writeback_enabled=True,
                issue_number=ISSUE, step=step, now=now, **over)
        outcome = None
        if queued is not None:
            outcome = await worker.run_one(org, now)
    return queued, outcome


# ── The table ───────────────────────────────────────────────────────────────


def test_force_rls_holds_for_the_app_role(w, app_engine) -> None:  # noqa: F811
    with w.admin_engine.begin() as c:
        flags = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'pm_github_writeback'::regclass")).one()
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": w.app_url.username}).one()
    assert tuple(flags) == (True, True)
    assert tuple(role) == (False, False)
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_a})
        c.execute(text(_INSERT), {"r": REPO_ID, "i": ISSUE, "s": "triaged", "c": 11,
                                  "st": "posted"})
        org = c.execute(text("SELECT organization_id::text FROM pm_github_writeback")).scalar()
        assert org == w.org_a
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_b})
        assert c.execute(text("SELECT count(*) FROM pm_github_writeback")).scalar() == 0
    # WITH CHECK: a session of org B cannot write a row of org A.
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_b})
        c.execute(text(
            "INSERT INTO pm_github_writeback (organization_id, repo_id, issue_number, step, "
            "state) VALUES (CAST(:o AS uuid), 1, 1, 'live', 'skipped')"), {"o": w.org_a})
    # No tenant bound: the DEFAULT gives NULL, and NOT NULL refuses it.
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text(_INSERT), {"r": REPO_ID, "i": 2, "s": "live", "c": None,
                                  "st": "skipped"})


def test_the_unique_key_holds_and_two_orgs_never_meet(w, app_engine) -> None:  # noqa: F811
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_a})
        c.execute(text(_INSERT), {"r": REPO_ID, "i": ISSUE, "s": "live", "c": 21,
                                  "st": "posted"})
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_a})
        c.execute(text(_INSERT), {"r": REPO_ID, "i": ISSUE, "s": "live", "c": 22,
                                  "st": "posted"})
    # The same repo, issue and step in org B is its own row.
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_b})
        c.execute(text(_INSERT), {"r": REPO_ID, "i": ISSUE, "s": "live", "c": 23,
                                  "st": "posted"})
        assert c.execute(text("SELECT comment_id FROM pm_github_writeback")).scalars().all() == [
            23]
    by_org = {(r.org, r.comment_id) for r in _rows(w)}
    assert by_org == {(w.org_a, 21), (w.org_b, 23)}


@pytest.mark.parametrize(("column", "value"), [
    ("state", "sent"), ("step", "closed"),
])
def test_the_state_check_refuses_another_word(w, app_engine, column, value) -> None:  # noqa: F811
    params = {"r": REPO_ID, "i": ISSUE, "s": "triaged", "c": None, "st": "skipped"}
    params["st" if column == "state" else "s"] = value
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_a})
        c.execute(text(_INSERT), params)


# ── The sender through the real queue ───────────────────────────────────────


async def test_each_step_posts_once_and_writes_its_row(w, gh) -> None:
    for step, over in (("triaged", {"verdict": "new"}), ("in_progress", {}),
                       ("live", {"live_at": LIVE_AT, "pr_ref": "acme/widgets#501"})):
        queued, outcome = await _enqueue_and_run(w, w.org_a, step, **over)
        assert queued is not None and outcome == "done", (step, outcome)
    assert len(gh.posts()) == 3
    rows = _rows(w)
    assert [(r.step, r.state, r.org) for r in rows] == [
        ("in_progress", "posted", w.org_a), ("live", "posted", w.org_a),
        ("triaged", "posted", w.org_a)]
    assert {r.comment_id for r in rows} == set(gh.comments)
    assert gh.issue_state == "closed"
    assert {c["auth"] for c in gh.calls} == {f"Bearer {TOKEN}"}


async def test_a_second_send_edits_the_stored_comment(w, gh) -> None:
    await _enqueue_and_run(w, w.org_a, "in_progress")
    cid = _rows(w)[0].comment_id
    gh.calls.clear()
    _queued, outcome = await _enqueue_and_run(w, w.org_a, "in_progress")
    assert outcome == "done"
    assert gh.posts() == []
    assert [c["path"] for c in gh.patches()] == [f"/repos/{REPO}/issues/comments/{cid}"]
    assert len(_rows(w)) == 1


async def test_the_crash_window_finds_the_marker_and_edits(w, gh) -> None:
    from gateway import github_writeback as wb

    # A comment of an earlier try of another step, and the one of this step.
    gh.add(wb.render("triaged", full_name=REPO))
    cid = gh.add(wb.render("in_progress", full_name=REPO))
    _queued, outcome = await _enqueue_and_run(w, w.org_a, "in_progress")
    assert outcome == "done"
    assert gh.posts() == []
    assert [c["path"] for c in gh.patches()] == [f"/repos/{REPO}/issues/comments/{cid}"]
    assert [(r.step, r.comment_id, r.state) for r in _rows(w)] == [
        ("in_progress", cid, "posted")]


async def test_a_refusal_writes_skipped_and_ends_the_job(w, gh) -> None:
    gh.force[("post", "POST")] = (410, {})
    _queued, outcome = await _enqueue_and_run(w, w.org_a, "triaged", verdict="new")
    assert outcome == "done"
    assert [(r.step, r.comment_id, r.state) for r in _rows(w)] == [
        ("triaged", None, "skipped")]


async def test_a_5xx_leaves_no_row_and_the_queue_retries(w, gh) -> None:
    gh.force[("post", "POST")] = (503, {})
    _queued, outcome = await _enqueue_and_run(w, w.org_a, "in_progress")
    assert outcome == "retry"
    assert _rows(w) == []


async def test_org_b_is_off_and_never_sees_org_a(w, gh) -> None:
    await _enqueue_and_run(w, w.org_a, "in_progress")
    gh.calls.clear()
    # Org B is not on GITHUB_WRITEBACK_ORGS: nothing is queued and nothing is sent.
    queued, outcome = await _enqueue_and_run(w, w.org_b, "in_progress")
    assert queued is None and outcome is None
    assert gh.calls == []
    with w.admin_engine.begin() as c:
        jobs_b = c.execute(text(
            "SELECT count(*) FROM jobs WHERE kind = 'github.writeback' "
            "AND organization_id = CAST(:o AS uuid)"), {"o": w.org_b}).scalar()
    assert jobs_b == 0
    # On for both: org B posts its own comment, and the ledger of A does not stop it.
    _settings().github_writeback_orgs = f"{w.org_a},{w.org_b}"
    gh.comments.clear()  # The issue of org B is its own issue.
    queued, outcome = await _enqueue_and_run(w, w.org_b, "in_progress")
    assert outcome == "done"
    assert len(gh.posts()) == 1
    assert sorted((r.org, r.step) for r in _rows(w)) == sorted(
        [(w.org_a, "in_progress"), (w.org_b, "in_progress")])


async def test_the_flag_off_queues_nothing(w, gh) -> None:
    _settings().github_writeback_orgs = ""
    queued, _outcome = await _enqueue_and_run(w, w.org_a, "in_progress")
    assert queued is None
    with w.admin_engine.begin() as c:
        assert c.execute(text(
            "SELECT count(*) FROM jobs WHERE kind = 'github.writeback'")).scalar() == 0
    assert gh.calls == []
    assert copy.deepcopy(_rows(w)) == []
