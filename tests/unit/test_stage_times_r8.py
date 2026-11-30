"""WS-SF SF-9 — the stage entry times of a project scope (R8).

Spec: ``project-docs/specs/software_factory.md`` §5.2.

``GET /projects/analytics/stage-times`` gives, for each task of a project
scope, the time that it entered and passed each stage of the SW-119 order
(``work_stage.STAGES``). The read derives every time at read time and stores
nothing. A time that no record proves is null with a fixed reason. An entry
time that an agent reported has the basis ``claim``.

The first half is hermetic (the pure rules of ``work_stage.stage_times``). The
second half is **R8**: a real Postgres, through the real ``/projects`` router
as the non-privileged role (FORCE RLS).

R7, the mutations. ``W`` is ``gateway/routes/projects/work_stage.py``, ``A`` is
``analytics.py``.

* **T1** ``W``: read the build start from the capped ``_RUNS_SQL``, or the
  children from ``_CHILDREN_SQL`` -> the cap test.
* **T2** ``W``: take ``updated_at`` where ``merged_at`` is null -> the merge
  test.
* **T3** ``W``: take ``checks_fetched_at`` as the ci pass -> the ci test.
* **T4** ``W``: drop the entry-after-pass rule -> the late entry test.
* **T5** ``A``: drop the visibility clause -> the visibility test.
* **T6** ``A``: drop the flag check -> the dark test.

Run it on a private database::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://... \\
      uv run pytest tests/unit/test_stage_times_r8.py -v -rs
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway.routes.projects import work_stage as ws
from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit.test_agent_runs_r8 import _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

BASE = datetime(2026, 11, 1, tzinfo=UTC)
PR = "https://github.com/acme/widgets/pull/1"
NOT_TRACKED = "not tracked yet"
NO_RECORD = "no record"
NO_RELEASE = "no release record"
CLAIM_ONLY = "claim only"
NO_TIME = "no event time"


def t(minutes: int) -> datetime:
    return BASE + timedelta(minutes=minutes)


def iso(minutes: int) -> str:
    return t(minutes).isoformat()


def ref(state: str, created: int, *, merged: int | None = None, url: str = PR,
        checks: str | None = None) -> dict[str, Any]:
    return {"kind": "pull_request", "url": url, "state": state, "created_at": t(created),
            "merged_at": None if merged is None else t(merged), "updated_at": t(900),
            "checks_state": checks, "checks_fetched_at": t(901)}


def first(minutes: int, *, kind: str | None = None, label: str | None = None) -> dict[str, Any]:
    return {"job_kind": kind, "agent_label": label, "first_at": t(minutes)}


def by_stage(stages: list[dict[str, Any]]) -> dict[str, tuple[Any, ...]]:
    return {s["stage"]: (s["entered_at"], s["entered_basis"], s["entered_reason"],
                         s["passed_at"], s["passed_basis"], s["passed_reason"])
            for s in stages}


def at(minutes: int, basis: str = "record") -> tuple[Any, ...]:
    return (iso(minutes), basis, None)


def none(reason: str = NO_RECORD) -> tuple[Any, ...]:
    return (None, None, reason)


# ── The pure rules ──────────────────────────────────────────────────────────


def test_a_task_with_no_record_reads_a_reason_for_every_time() -> None:
    got = ws.stage_times()
    assert [s["stage"] for s in got] == list(ws.STAGES)
    assert all(tuple(s) == ws.STAGE_TIME_KEYS for s in got)
    found = by_stage(got)
    for stage in ("audit", "preview"):
        assert found[stage] == none(NOT_TRACKED) + none(NOT_TRACKED)
    assert found["build"] == none() + none()
    for stage in ("verify", "review"):
        assert found[stage] == none() + none(CLAIM_ONLY)
    assert found["ci"] == none() + none()
    assert found["merge"] == none() + none()
    for stage in ("release", "live"):
        assert found[stage] == none() + none(NO_RELEASE)


def test_a_full_task_reads_each_sourced_time() -> None:
    found = by_stage(ws.stage_times(
        build_started=t(1),
        child_firsts=[first(3, label="verifier"), first(5, label="verifier (Opus)"),
                      first(6, kind="review"), first(7, label="reviewer"),
                      first(8, kind="ci_local"), first(9, kind="github_action"),
                      first(11, kind="merge_queue"), first(2, kind="release"),
                      first(2, label="builder")],
        refs=[ref("merged", 4, merged=20, checks="passing")],
        releases=[{"pull_requests": [PR], "released_at": t(30), "live_at": t(31)}]))
    assert found["build"] == at(1) + at(4)
    assert found["verify"] == at(3, "claim") + none(CLAIM_ONLY)
    assert found["review"] == at(6, "claim") + none(CLAIM_ONLY)
    assert found["ci"] == at(8, "claim") + none(NO_TIME)
    assert found["merge"] == at(11, "claim") + at(20)
    assert found["release"] == none() + at(30)
    assert found["live"] == none() + at(31)


def test_a_merged_reference_with_no_merge_time_never_takes_another_time() -> None:
    """T2. A second merged reference with a time does not hide the gap."""
    other = "https://github.com/acme/widgets/pull/2"
    found = by_stage(ws.stage_times(
        refs=[ref("merged", 4), ref("merged", 5, merged=20, url=other)]))
    assert found["merge"][3:] == none(NO_TIME)


def test_passing_checks_give_no_time() -> None:
    """T3."""
    found = by_stage(ws.stage_times(refs=[ref("open", 4, checks="passing")]))
    assert found["ci"][3:] == none(NO_TIME)
    failing = by_stage(ws.stage_times(refs=[ref("open", 4, checks="failing")]))
    assert failing["ci"][3:] == none()


def test_a_closed_reference_passes_nothing() -> None:
    found = by_stage(ws.stage_times(refs=[ref("closed", 4)]))
    assert found["build"][3:] == none()


def test_an_entry_later_than_the_pass_is_not_a_time() -> None:
    """T4. A run that started after the link does not say when build began."""
    found = by_stage(ws.stage_times(
        build_started=t(10), child_firsts=[first(30, kind="merge_queue")],
        refs=[ref("merged", 4, merged=20)]))
    assert found["build"] == none() + at(4)
    assert found["merge"] == none() + at(20)


def test_a_record_pass_never_runs_backwards() -> None:
    """A pull request linked after its merge: the link time is not the time
    that build passed. A claim keeps its time, and it is marked as a claim."""
    found = by_stage(ws.stage_times(
        build_started=t(40), child_firsts=[first(50, label="verifier")],
        refs=[ref("merged", 500, merged=20)],
        releases=[{"pull_requests": [PR], "released_at": t(30), "live_at": t(31)}]))
    assert found["build"] == none() + none()
    assert found["merge"] == none() + at(20)
    assert found["release"] == none() + at(30)
    assert found["live"] == none() + at(31)
    assert found["verify"][:3] == at(50, "claim")


def test_a_release_record_of_an_unmerged_reference_passes_nothing() -> None:
    releases = [{"pull_requests": [PR], "released_at": t(30), "live_at": None}]
    assert by_stage(ws.stage_times(refs=[ref("open", 4)], releases=releases))[
        "release"][3:] == none(NO_RELEASE)
    merged = by_stage(ws.stage_times(refs=[ref("merged", 4, merged=20)], releases=releases))
    assert merged["release"][3:] == at(30)
    assert merged["live"][3:] == none()


def test_the_words_are_fixed() -> None:
    got = ws.stage_times(
        build_started=t(1), child_firsts=[first(3, label="verifier")],
        refs=[ref("merged", 4, merged=20)])
    for item in got:
        for side in ("entered", "passed"):
            time, basis, reason = (item[f"{side}_at"], item[f"{side}_basis"],
                                   item[f"{side}_reason"])
            assert (time is None) != (reason is None), item
            assert (time is None) == (basis is None), item
            assert reason is None or reason in ws.TIME_REASONS
            assert basis is None or basis in ws.TIME_BASES


def test_the_reads_hold_no_cap_and_both_org_arms() -> None:
    """The earliest record counts, so a newest-first cap would lose it."""
    for sql in (ws._BUILD_START_SQL, ws._CHILD_FIRSTS_SQL):
        assert "LIMIT" not in sql and "row_number" not in sql
    assert ws._BUILD_START_SQL.count(ws.BOUND_ORG_SQL) == 1
    assert ws._CHILD_FIRSTS_SQL.count(ws.BOUND_ORG_SQL) == 2


# ── The read, on a real database ────────────────────────────────────────────

ADMIN_A = "sf9-admin@a-times.test"
OWNER_A = "sf9-owner@a-times.test"
MEMBER_A = "sf9-member@a-times.test"
ADMIN_B = "sf9-admin@b-times.test"
VIA = "mcp:acme:times-agent"
ROUTE = "/projects/analytics/stage-times?project_id="


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    ns = SimpleNamespace(p=p)
    ns.admin_a = b._principal(ADMIN_A, p.org_a)
    ns.member_a = b._principal(MEMBER_A, p.org_a, unrestricted=False)
    ns.admin_b = b._principal(ADMIN_B, p.org_b)
    for email in (ADMIN_A, OWNER_A, MEMBER_A):
        b.member(p, p.org_a, email)
    b.member(p, p.org_b, ADMIN_B)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(_settings(), "agent_map_orgs", "*")
    b.clear(world.p)
    return world


def _sql(db: Any, statement: str, /, **params: Any) -> Any:
    with db.admin_engine.begin() as c:
        return c.execute(text(statement), params)


def _run_at(p: Any, run_id: str, minutes: int) -> None:
    _sql(p, "UPDATE pm_agent_runs SET started_at = :at, created_at = :at"
            " WHERE id = CAST(:i AS uuid)", at=t(minutes), i=run_id)


def _child(p: Any, parent: str, minutes: int, *, label: str | None = None,
           kind: str | None = None) -> None:
    _sql(p, "INSERT INTO pm_agent_runs (organization_id, task_id, app, kind, parent_run_id,"
            " member_email, client_via, status, started_by, created_at, started_at,"
            " last_activity_at, ended_at, agent_label, job_kind)"
            " SELECT organization_id, NULL, NULL, 'child', id, member_email, client_via,"
            "        'completed', client_via, :at, :at, :at, :at,"
            "        CAST(:l AS text), CAST(:k AS text)"
            "   FROM pm_agent_runs WHERE id = CAST(:p AS uuid)",
         p=parent, at=t(minutes), l=label, k=kind)


def _pr(p: Any, task: str, n: int, state: str, created: int, *, merged: int | None = None,
        checks: str | None = None) -> str:
    b.ref(p, p.org_a, task, n, state, checks=checks)
    url = f"https://github.com/acme/widgets/pull/{n}"
    _sql(p, "UPDATE pm_task_refs SET created_at = :c, merged_at = :m, updated_at = :u,"
            " checks_fetched_at = :u WHERE task_id = CAST(:t AS uuid) AND url = :url",
         c=t(created), m=None if merged is None else t(merged), u=t(900), t=task, url=url)
    return url


async def _get(w: Any, user: Any, path: str) -> Any:
    async with _session(w.p) as call:
        return await call(user, "GET", path, None)


def _rows_by_task(answer: Any) -> dict[str, dict[str, tuple[Any, ...]]]:
    assert answer.status_code == 200, answer.text
    return {row["task_id"]: by_stage(row["stages"]) for row in answer.json()["rows"]}


def _same(got: tuple[Any, ...], want: tuple[Any, ...]) -> None:
    """The database answers in its own zone, so compare the instants."""
    def norm(value: Any) -> Any:
        if isinstance(value, str) and value[:4].isdigit():
            return datetime.fromisoformat(value).timestamp()
        return value

    assert tuple(map(norm, got)) == tuple(map(norm, want)), got


@_DB_GATE
class TestTheRead:

    async def test_each_stage_reads_from_the_seeded_rows(self, w):
        p, org = w.p, w.p.org_a
        proj = b.project(p, org, OWNER_A, grant="org")
        task = b.task(p, org, OWNER_A, proj, title="SF-9 full")
        run = b.run(p, org, task, OWNER_A, "in_progress", via=VIA)
        _run_at(p, run, 1)
        _child(p, run, 3, label="verifier (Opus)")
        _child(p, run, 6, kind="review")
        _child(p, run, 8, kind="ci_local")
        _child(p, run, 11, kind="merge_queue")
        url = _pr(p, task, 201, "merged", 4, merged=20, checks="passing")
        _sql(p, "INSERT INTO pm_release_events (organization_id, repository, release_sha,"
                " served_sha, pr_refs, version_line, released_at, live_at)"
                " VALUES (CAST(:o AS uuid), 'acme/widgets', repeat('a', 40), repeat('b', 40),"
                " ARRAY['acme/widgets#201'], CAST('{}' AS jsonb), :r, :l)",
             o=org, r=t(30), l=t(31))
        empty = b.task(p, org, OWNER_A, proj, title="SF-9 empty")
        answer = await _get(w, w.admin_a, ROUTE + proj["id"])
        found = _rows_by_task(answer)
        assert answer.json()["total"] == 2
        assert set(found) == {task, empty}
        full = found[task]
        assert url.endswith("/201")
        _same(full["build"], at(1) + at(4))
        _same(full["verify"], at(3, "claim") + none(CLAIM_ONLY))
        _same(full["review"], at(6, "claim") + none(CLAIM_ONLY))
        _same(full["ci"], at(8, "claim") + none(NO_TIME))
        _same(full["merge"], at(11, "claim") + at(20))
        _same(full["release"], none() + at(30))
        _same(full["live"], none() + at(31))
        for stage in ("audit", "preview"):
            assert full[stage] == none(NOT_TRACKED) + none(NOT_TRACKED)
        assert found[empty] == by_stage(ws.stage_times())

    async def test_no_cap_loses_the_earliest_record(self, w):
        """T1. 21 runs and 101 children: the oldest ones still count."""
        p, org = w.p, w.p.org_a
        proj = b.project(p, org, OWNER_A, grant="org")
        task = b.task(p, org, OWNER_A, proj, title="SF-9 busy")
        oldest = b.run(p, org, task, OWNER_A, "completed", via=VIA)
        _run_at(p, oldest, 1)
        newest = oldest
        for n in range(20):
            newest = b.run(p, org, task, OWNER_A, "completed", via=VIA)
            _run_at(p, newest, 100 + n)
        _child(p, oldest, 2, label="verifier")
        for n in range(100):
            _child(p, newest, 200 + n, label="verifier")
        found = _rows_by_task(await _get(w, w.admin_a, ROUTE + proj["id"]))[task]
        _same(found["build"], at(1) + none())
        _same(found["verify"], at(2, "claim") + none(CLAIM_ONLY))

    async def test_a_hidden_project_and_another_org_never_show(self, w):
        """T5. A member sees only the tasks of the projects that they see."""
        p, org = w.p, w.p.org_a
        open_ = b.project(p, org, OWNER_A, grant="org")
        hidden = b.project(p, org, OWNER_A, parent=open_)
        seen = b.task(p, org, OWNER_A, open_, title="SF-9 seen")
        secret = b.task(p, org, OWNER_A, hidden, title="SF-9 secret")
        before = await _get(w, w.member_a, ROUTE + open_["id"])
        assert set(_rows_by_task(before)) == {seen, secret}
        # Seal the subproject: the grant of the parent no longer reaches it.
        _sql(p, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:i AS uuid)",
             i=hidden["id"])
        mine = await _get(w, w.member_a, ROUTE + open_["id"])
        assert set(_rows_by_task(mine)) == {seen} and mine.json()["total"] == 1
        assert secret not in mine.text
        unreadable = await _get(w, w.member_a, ROUTE + hidden["id"])
        assert unreadable.status_code == 404
        other = await _get(w, w.admin_b, ROUTE + open_["id"])
        assert other.status_code == 404 and seen not in other.text
        # The portfolio holds the caller's own rows only.
        wide = await _get(w, w.member_a, "/projects/analytics/stage-times")
        assert seen in _rows_by_task(wide) and secret not in wide.text
        outside = await _get(w, w.admin_b, "/projects/analytics/stage-times")
        assert seen not in outside.text and secret not in outside.text

    async def test_the_scope_and_the_pages(self, w):
        p, org = w.p, w.p.org_a
        parent = b.project(p, org, OWNER_A, grant="org")
        child = b.project(p, org, OWNER_A, parent=parent)
        top = b.task(p, org, OWNER_A, parent, title="SF-9 top")
        below = b.task(p, org, OWNER_A, child, title="SF-9 below")
        _sql(p, "UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:i AS uuid)",
             i=below)
        whole = await _get(w, w.admin_a, ROUTE + parent["id"])
        assert set(_rows_by_task(whole)) == {top, below}
        flat = await _get(w, w.admin_a, ROUTE + parent["id"] + "&include_subtree=false")
        assert set(_rows_by_task(flat)) == {top}
        one = await _get(w, w.admin_a, ROUTE + parent["id"] + "&page_size=1")
        two = await _get(w, w.admin_a, ROUTE + parent["id"] + "&page_size=1&page=2")
        assert one.json()["total"] == two.json()["total"] == 2
        # The newest task comes first.
        assert [r["task_id"] for r in one.json()["rows"]] == [below]
        assert [r["task_id"] for r in two.json()["rows"]] == [top]
        portfolio = await _get(w, w.admin_a, "/projects/analytics/stage-times")
        assert {top, below} <= set(_rows_by_task(portfolio))
        assert portfolio.json()["project_id"] is None

    @pytest.mark.parametrize(("query", "status", "rows"), [
        ("?project_id=not-a-uuid", 404, None),
        ("?project_id=", 404, None),
        ("?page=1000000000000000000", 200, 0),
        ("?page=9223372036854775807&page_size=100", 200, 0),
        ("?page=0", 422, None),
        ("?page_size=100000", 422, None),
    ])
    async def test_a_bad_input_never_gives_a_500(self, w, query, status, rows):
        p, org = w.p, w.p.org_a
        proj = b.project(p, org, OWNER_A, grant="org")
        b.task(p, org, OWNER_A, proj, title="SF-9 bad input")
        answer = await _get(w, w.admin_a, "/projects/analytics/stage-times" + query)
        assert answer.status_code == status, answer.text
        if rows is not None:
            assert len(answer.json()["rows"]) == rows

    async def test_the_flag_off_answers_404(self, w, monkeypatch):
        """T6."""
        proj = b.project(w.p, w.p.org_a, OWNER_A, grant="org")
        monkeypatch.setattr(_settings(), "agent_map_orgs", "")
        answer = await _get(w, w.admin_a, ROUTE + proj["id"])
        assert answer.status_code == 404

    async def test_the_runs_flag_off_reads_no_run(self, w, monkeypatch):
        p, org = w.p, w.p.org_a
        proj = b.project(p, org, OWNER_A, grant="org")
        task = b.task(p, org, OWNER_A, proj, title="SF-9 no runs")
        run = b.run(p, org, task, OWNER_A, "in_progress", via=VIA)
        _run_at(p, run, 1)
        monkeypatch.setattr(ws, "agent_runs_enabled", lambda: False)
        found = _rows_by_task(await _get(w, w.admin_a, ROUTE + proj["id"]))[task]
        assert found["build"] == none() + none()
