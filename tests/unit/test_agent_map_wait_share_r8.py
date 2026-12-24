"""WS-MCP AMR-16 (task 4299) — the wait share in the program strip (R8).

Spec: ``project-docs/specs/software_factory.md`` §5.1, the row AMR-16, and the
owner picks of 2026-12-09 (answer 77cafcb2).

The summary read and the tree read of the Agents map
(``GET /projects/agents/overview?shape=map&detail=summary|tree``) add
``wait_share`` while ``WAIT_SHARE_ORGS`` holds the org:

* **Person time** is the waits on the asks (``elicitation``) of a run, to their
  answers: ``w.wait_s`` of ``analytics_agents.run_time_joins_sql``. A member
  wait with no ask does not count.
* **Agent time** is ``RUN_AGENT_SECONDS_SQL``, only where ``RUN_MEASURED_SQL``
  holds. The share is person time / (person time + agent time).
* **The window** is today, the UTC day. A run counts when it ended today.
* **The floor.** Under 5 finished tasks with a measured run in the window, the
  key is absent, never 0.
* **Reach.** ONE statement over the ONE ``seen`` text of the map, so a member
  who is not an admin counts only the runs in their reach.

This file runs on a REAL Postgres, through the real ``/projects`` router, as
the non-privileged role of the phase-4 rehearsal (the ``promoted`` fixture).
Each time is a number of seconds after midnight UTC today, so the suite gives
the same counts at each hour of the day.

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_map_wait_share_r8.py -v -rs

Mutations (R7). ``M`` is ``gateway/routes/projects/agent_summary.py``.

* W1. ``M._WAIT_SHARE_SQL`` reads ``FROM pm_agent_runs r`` in ``measured`` in
  place of the join to ``seen`` -> ``test_the_share_reads_the_one_seen_text``,
  ``test_c_the_share_of_a_mix_is_right`` (the project scope) and
  ``test_f_a_member_counts_only_the_runs_in_reach``. The two-org test stays
  green under W1, because FORCE RLS and the org predicate still bind. It fences
  those two.
* W2. ``M.wait_share_out`` drops the floor ->
  ``test_the_floor_and_the_zero_rule`` and
  ``test_b_four_finished_tasks_give_no_key``.
* W3. ``measured`` drops the test ``>= _TODAY_UTC`` ->
  ``test_g_yesterday_does_not_count``.
* W4. ``wait_share_allowed`` answers True for each org ->
  ``test_the_flag_reader`` and ``test_a_the_flag_off_gives_no_key``.
* W5. ``person_s`` reads the ``waiting_on`` column of the run ->
  ``test_d_a_run_with_no_ask_adds_agent_time_only``.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ADMIN = "amr16-admin@wait.test"      # a person who reads the whole org A
MEMBER = "amr16-member@wait.test"    # a member of org A who is not an admin
OTHER = "amr16-other@wait.test"      # the creator of the tasks, org A
ADMIN_B = "amr16-admin@b-wait.test"  # an admin of org B

MAP = "/projects/agents/overview?shape=map"

#: Midnight UTC today, plus ``:<name>`` seconds. A negative number is yesterday.
_DAY = "(date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')"


def _at(name: str) -> str:
    return f"({_DAY} + make_interval(secs => CAST(:{name} AS int)))"


def _settings() -> Any:
    from acb_common import get_settings

    return get_settings()


# ── Hermetic: the flag, the SQL text and the pure rule ──────────────────────


@pytest.mark.parametrize(
    ("raw", "org", "want"),
    [
        ("", "org-1", False),
        ("   ", "org-1", False),
        ("org-1", "org-1", True),
        ("ORG-1", "org-1", True),
        ("org-2, org-1", "org-1", True),
        ("org-2", "org-1", False),
        ("*", "org-1", True),
        ("*", "", False),
        ("*", None, False),
    ],
)
def test_the_flag_reader(monkeypatch, raw, org, want) -> None:
    from gateway.wait_share_flag import wait_share_allowed

    monkeypatch.setattr(_settings(), "wait_share_orgs", raw)
    assert wait_share_allowed(org) is want


def test_the_flag_is_empty_by_default_and_registered() -> None:
    from pathlib import Path

    from acb_common.env_guard import is_platform_env
    from acb_common.flag_registry import FlagRegistry
    from gateway import flag_reload as fr

    assert FlagRegistry.model_fields["wait_share_orgs"].default == ""
    assert fr.reloadable("WAIT_SHARE_ORGS")
    assert is_platform_env("WAIT_SHARE_ORGS")
    root = Path(__file__).resolve().parents[2]
    assert "\nWAIT_SHARE_ORGS=\n" in (root / ".env.example").read_text(encoding="utf-8")


def test_the_share_reads_the_one_seen_text() -> None:
    """ONE statement over ``seen``. The runs come only through ``seen``, and the
    times come from the one text of the run time (W1)."""
    from gateway.routes.projects import agent_summary as m
    from gateway.routes.projects.analytics import cycle_cte_sql
    from gateway.routes.projects.analytics_agents import (
        RUN_AGENT_SECONDS_SQL,
        RUN_MEASURED_SQL,
        run_time_joins_sql,
    )

    sql = m._WAIT_SHARE_SQL
    assert m._SEEN_RUNS_SQL in sql
    assert sql.count("FROM pm_agent_runs") == 1, "only seen reads the runs table"
    assert "JOIN pm_agent_runs r ON r.id = seen.id" in sql
    assert run_time_joins_sql() in sql
    assert RUN_AGENT_SECONDS_SQL in sql
    assert RUN_MEASURED_SQL in sql
    assert "coalesce(w.wait_s, 0) AS person_s" in sql
    assert cycle_cte_sql("t.id IN (SELECT task_id FROM measured)") in sql
    assert "wait_share" not in m.MAP_KEYS


def test_the_floor_and_the_zero_rule() -> None:
    from gateway.routes.projects import agent_summary as m

    def row(runs: int, finished: int, person: float, agent: float) -> Any:
        return SimpleNamespace(runs=runs, finished_tasks=finished, person_s=person, agent_s=agent)

    assert m.WAIT_SHARE_FLOOR == 5
    assert m.wait_share_out(row(9, 4, 100, 100)) is None, "under the floor"
    assert m.wait_share_out(row(0, 0, 0, 0)) is None, "no run"
    assert m.wait_share_out(row(5, 5, 0, 0)) is None, "no run time"
    out = m.wait_share_out(row(5, 5, 200, 400))
    assert out is not None and tuple(out) == m.WAIT_SHARE_KEYS
    assert out == {"share": 0.3333, "person_s": 200, "agent_s": 400, "runs": 5,
                   "finished_tasks": 5, "window": "today_utc", "asks_only": True}
    zero = m.wait_share_out(row(6, 5, 0, 300))
    assert zero is not None and zero["share"] == 0.0


# ── R8: the world ────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    ns = SimpleNamespace(p=p)
    ns.admin = b._principal(ADMIN, p.org_a)
    ns.member = b._principal(MEMBER, p.org_a, unrestricted=False)
    ns.admin_b = b._principal(ADMIN_B, p.org_b)
    for email in (ADMIN, MEMBER, OTHER):
        b.member(p, p.org_a, email)
    b.member(p, p.org_b, ADMIN_B)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The summary read needs the four flags of the map, and the wait share
    needs its own. Each test seeds its own runs."""
    s = _settings()
    monkeypatch.setattr(s, "agent_runs_enabled", True)
    monkeypatch.setattr(s, "agents_view_orgs", "*")
    monkeypatch.setattr(s, "agent_map_orgs", "*")
    monkeypatch.setattr(s, "agent_lenses_orgs", "*")
    monkeypatch.setattr(s, "wait_share_orgs", "*")
    p = world.p
    b.clear(p)
    world.proj = b.project(p, p.org_a, OTHER, grant="org")
    world.proj_b = b.project(p, p.org_b, ADMIN_B, grant="org")
    yield world
    b.clear(p)


def _run(
    w: Any, *, org: str | None = None, project: dict[str, Any] | None = None,
    runner: str = OTHER, creator: str = OTHER, start: int = 3600, end: int | None = 4600,
    asks: tuple[tuple[int, int | None], ...] = (), acts: tuple[int, ...] = (),
    done: int | None = 5000, waiting_on: str | None = None,
) -> str:
    """One task with one run. Each time is in seconds after midnight UTC today.

    *asks* holds ``(asked, answered)`` for each ask of the run (None: no
    answer). *acts* holds the times of agent acts. *done* is the time of the
    move to Done (None: the task stays open). *end* None leaves the run open.
    Returns the task id."""
    p = w.p
    org = org or p.org_a
    project = project or w.proj
    task = b.task(p, org, creator, project)
    rid = str(uuid.uuid4())
    ended = end is not None
    last = end if ended else start + 60
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_runs (id, organization_id, task_id, member_email, "
            "client_via, status, started_by, created_at, started_at, ended_at, "
            "last_activity_at, last_agent_activity_at, waiting_on) VALUES ("
            "CAST(:id AS uuid), CAST(:o AS uuid), CAST(:t AS uuid), :e, :via, :s, :e, "
            f"{_at('start')}, {_at('start')}, "
            f"CASE WHEN :ended THEN {_at('end')} END, {_at('last')}, {_at('last')}, :won)"),
            {"id": rid, "o": org, "t": task, "e": runner, "via": b.VIA,
             "s": "completed" if ended else "in_progress", "start": start,
             "end": end or 0, "ended": ended, "last": last, "won": waiting_on})
        events: list[tuple[int, str, int | None]] = []
        for i, (asked, answered) in enumerate(asks):
            events.append((asked, "elicitation", i))
            if answered is not None:
                events.append((answered, "prompt", i))
        events.extend((at, "action", None) for at in acts)
        ids: dict[int, str] = {}
        # In time order, so ``seq`` follows the clock.
        for at, kind, ask in sorted(events, key=lambda e: (e[0], e[1] != "elicitation")):
            aid = str(uuid.uuid4())
            if kind == "elicitation" and ask is not None:
                ids[ask] = aid
            c.execute(text(
                "INSERT INTO pm_agent_run_activities (id, organization_id, run_id, task_id, "
                "type, content, actor, actor_via, in_reply_to, created_at) VALUES ("
                "CAST(:id AS uuid), CAST(:o AS uuid), CAST(:r AS uuid), CAST(:t AS uuid), "
                f":k, CAST(:c AS jsonb), :e, :via, CAST(:reply AS uuid), {_at('at')})"),
                {"id": aid, "o": org, "r": rid, "t": task, "k": kind,
                 "c": json.dumps({"body": kind}), "e": runner,
                 "via": None if kind == "prompt" else b.VIA,
                 "reply": ids.get(ask) if kind == "prompt" and ask is not None else None,
                 "at": at})
        if done is not None:
            c.execute(text("UPDATE pm_tasks SET status_id = CAST(:s AS uuid) "
                           "WHERE id = CAST(:t AS uuid)"),
                      {"s": project["lanes"]["done"], "t": task})
            c.execute(text(
                "INSERT INTO pm_activities (organization_id, task_id, type, body, meta, "
                "created_by, created_at) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), "
                f"'status_change', 'To do → Done', CAST(:m AS jsonb), :e, {_at('done')})"),
                {"o": org, "t": task, "e": creator, "done": done,
                 "m": json.dumps({"from": "To do", "to": "Done",
                                  "from_category": "todo", "to_category": "done"})})
    return task


async def _read(w: Any, user: Any, detail: str = "summary",
                project: dict[str, Any] | None = None) -> dict[str, Any]:
    query = f"{MAP}&detail={detail}"
    if project is not None:
        query += f"&project_id={project['id']}"
    async with b._session(w.p) as call:
        got = await call(user, "GET", query)
    assert got.status_code == 200, got.text
    return got.json()


def _plain(n: int, w: Any, **kw: Any) -> None:
    """*n* finished tasks, each with one run of 1000 s and no ask."""
    for i in range(n):
        _run(w, start=3600 + 10 * i, end=4600 + 10 * i, **kw)


def _expect(person: int, agent: int, runs: int, finished: int) -> dict[str, Any]:
    return {"share": round(person / (person + agent), 4), "person_s": person,
            "agent_s": agent, "runs": runs, "finished_tasks": finished,
            "window": "today_utc", "asks_only": True}


# ── R8 ────────────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheWaitShare:
    async def test_a_the_flag_off_gives_no_key(self, w, monkeypatch):
        _plain(6, w, asks=((3700, 3800),))
        monkeypatch.setattr(_settings(), "wait_share_orgs", "")
        for detail in ("summary", "tree"):
            body = await _read(w, w.admin, detail)
            assert "wait_share" not in body
        # Another org on the list is still off for this org.
        monkeypatch.setattr(_settings(), "wait_share_orgs", w.p.org_b)
        assert "wait_share" not in await _read(w, w.admin)
        # The plain map never has the key, with the flag on too.
        monkeypatch.setattr(_settings(), "wait_share_orgs", "*")
        from gateway.routes.projects import agent_summary as m

        async with b._session(w.p) as call:
            plain = (await call(w.admin, "GET", MAP)).json()
        assert tuple(plain) == m.MAP_KEYS

    async def test_b_four_finished_tasks_give_no_key(self, w):
        _plain(4, w, asks=((3700, 3800),))
        # A fifth run whose task is still open: 5 runs, 4 finished tasks.
        _run(w, asks=((3700, 3800),), done=None)
        for detail in ("summary", "tree"):
            assert "wait_share" not in await _read(w, w.admin, detail)
        # The fifth finished task meets the floor.
        _run(w)
        body = await _read(w, w.admin)
        assert body["wait_share"]["finished_tasks"] == 5
        assert body["wait_share"]["runs"] == 6

    async def test_c_the_share_of_a_mix_is_right(self, w):
        # Run 1: an ask from 100 s to its answer at 400 s. Person 300, agent 700.
        _run(w, start=3600, end=4600, asks=((3700, 4000),))
        # Run 2: two asks. The second ask is an agent act, so the first wait
        # ends at the answer (300 s - 100 s = 200 s). The second waits 100 s.
        # Person 300, agent 600 - 300 = 300.
        _run(w, start=3600, end=4200, asks=((3700, 3900), (3950, 4050)))
        # Run 3: no ask. Person 0, agent 500.
        _run(w, start=3600, end=4100)
        # Run 4: an ask with no answer waits to the end: 200 s. Agent 200.
        _run(w, start=3600, end=4000, asks=((3800, None),))
        # Run 5: the agent acts at 200 s, before the answer at 250 s, so the
        # wait is 100 s. Agent 300 - 100 = 200.
        _run(w, start=3600, end=3900, asks=((3700, 3850),), acts=(3800,))
        # Not counted: an open run with an ask, and a run in another project
        # (counted only with no project_id).
        _run(w, start=3600, end=None, asks=((3700, 3800),), done=None)
        other = b.project(w.p, w.p.org_a, OTHER, grant="org")
        _run(w, project=other, start=3600, end=4000, asks=((3700, 3900),))

        person, agent = 300 + 300 + 0 + 200 + 100, 700 + 300 + 500 + 200 + 200
        assert person / (person + agent) == pytest.approx(900 / 2800)
        for detail in ("summary", "tree"):
            scoped = await _read(w, w.admin, detail, project=w.proj)
            assert scoped["wait_share"] == _expect(person, agent, runs=5, finished=5)
        whole = await _read(w, w.admin)
        assert whole["wait_share"] == _expect(person + 200, agent + 200, runs=6, finished=6)

    async def test_d_a_run_with_no_ask_adds_agent_time_only(self, w):
        # Five runs with no ask. One of them waits on a member with no ask:
        # that wait is not person time.
        _plain(4, w)
        _run(w, start=3600, end=4600, waiting_on="member")
        body = await _read(w, w.admin)
        assert body["wait_share"] == _expect(0, 5000, runs=5, finished=5)
        assert body["wait_share"]["share"] == 0.0

    async def test_e_org_b_never_counts_the_runs_of_org_a(self, w):
        _plain(5, w, asks=((3700, 3800),))
        # Org B: five runs of 500 s, each with an ask of 50 s.
        for i in range(5):
            _run(w, org=w.p.org_b, project=w.proj_b, creator=ADMIN_B, runner=ADMIN_B,
                 start=3600 + i, end=4100 + i, asks=((3700, 3750),))
        a = await _read(w, w.admin)
        assert a["wait_share"] == _expect(500, 4500, runs=5, finished=5)
        bb = await _read(w, w.admin_b)
        assert bb["wait_share"] == _expect(250, 2250, runs=5, finished=5)
        # With no run of org B, org B reads no key, while org A still counts.
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_agent_runs WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": w.p.org_b})
        assert "wait_share" not in await _read(w, w.admin_b)
        assert (await _read(w, w.admin))["wait_share"]["runs"] == 5

    async def test_f_a_member_counts_only_the_runs_in_reach(self, w):
        # Five runs of the member, each with an ask of 100 s, on tasks of OTHER.
        _plain(5, w, runner=MEMBER, asks=((3700, 3800),))
        # Five runs of OTHER on tasks of OTHER, with no ask. The member sees the
        # tasks (an org grant) but not these runs.
        _plain(5, w)
        member = await _read(w, w.member)
        assert member["viewer"] == "member"
        assert member["wait_share"] == _expect(500, 4500, runs=5, finished=5)
        admin = await _read(w, w.admin)
        assert admin["viewer"] == "admin"
        assert admin["wait_share"] == _expect(500, 9500, runs=10, finished=10)

    async def test_g_yesterday_does_not_count(self, w):
        # Four runs today, and one task done today whose run ended yesterday.
        _plain(4, w, asks=((3700, 3800),))
        _run(w, start=-7200, end=-6000, asks=((-7100, -6500),), done=4000)
        # Three runs that ended yesterday, on tasks done yesterday.
        for i in range(3):
            _run(w, start=-9000 + i, end=-8000 + i, asks=((-8900, -8100),), done=-7900)
        assert "wait_share" not in await _read(w, w.admin)
        # A fifth run today meets the floor. Yesterday adds no second.
        _run(w, asks=((3700, 3800),))
        assert (await _read(w, w.admin))["wait_share"] == _expect(500, 4500, runs=5, finished=5)
