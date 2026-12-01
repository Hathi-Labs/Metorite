"""WS-SF SF-10b — the review-round read (R8).

Spec: ``project-docs/specs/software_factory.md`` §5.3, "The read (SF-10b)".

``GET /projects/agents/overview?shape=reviews`` folds the review records of
SF-10 to one row for each pull request. It gives the share that passed the
first review, and with ``pr`` the rounds of one pull request. One statement,
``agent_summary._REVIEW_ROUNDS_SQL``, reads the record through the ONE ``seen``
text of the map.

This file runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal (R8). The structural
fence is ``test_agent_label_fence.py`` (``TestTheReviewRecordGrantsNothing``).

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_review_read_r8.py -v -rs

Mutations (R7). ``S`` is ``gateway/routes/projects/agent_summary.py``.

* W0. ``S`` ``_reach_sql``: return ``true``.
  ``test_a_run_or_a_node_that_the_viewer_cannot_see_gives_nothing``.
* W1. ``S`` ``_REVIEW_ROUNDS_SQL``: ``JOIN`` in place of ``LEFT JOIN node_of``.
  ``test_a_hidden_round_1_record_leaves_the_pr_out``.
* W2. ``S`` ``_REVIEW_ROUNDS_SQL``: give ``first_at`` with no ``CASE WHEN
  complete``. ``test_one_pr_with_a_hidden_round_1_gives_no_figure_of_it``.
* W3. ``S`` ``_REVIEW_ROUNDS_SQL``: drop ``run_id IS NOT NULL`` from the four
  round arrays. ``test_one_pr_with_a_hidden_round_1_gives_no_figure_of_it``.
* W4. ``S`` ``_REVIEW_ROUNDS_SQL``: drop ``FILTER (WHERE round_no = 1)`` from
  ``complete``. ``test_a_hidden_later_round_changes_nothing``.
* W5. ``S`` ``_agent_reviews``: ``only=_IN_SUBTREE`` for a ``project_id``.
  ``test_a_record_outside_the_project_counts_in_the_fold``.
* W6. ``S`` ``_REVIEW_ROUNDS_SQL``: move the owner filter into ``rec``, as ``AND
  node_of.id = CAST(:run AS uuid)``.
  ``test_a_record_outside_the_lane_or_the_run_counts_in_the_fold``.
* W7. ``S`` ``_REVIEW_ROUNDS_SQL``: read ``cur`` or ``live`` in place of
  ``seen``. ``test_the_filters_work_under_ended_runs``.
* W8. ``S`` ``_review_answer``: count ``len(entries)`` in place of the SQL
  count. ``test_more_than_500_prs_keeps_exact_counts``.
* W9. ``S`` ``_REVIEW_ROUNDS_SQL``: drop the ``HAVING``.
  ``test_one_pr_with_a_hidden_round_1_gives_no_figure_of_it``.
* W10. ``S`` ``_reach_sql``: give an admin the member arm.
  ``test_a_viewer_who_sees_each_record_keeps_the_pr``.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit.test_agent_review_record_r8 import _claim, _record, _report
from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ADMIN_A = "sf10b-admin@a-review.test"
LEAD_A = "sf10b-lead@a-review.test"
MEMBER_A = "sf10b-member@a-review.test"
OTHER_A = "sf10b-other@a-review.test"
ALICE_A = "sf10b-alice@a-review.test"
ADMIN_B = "sf10b-admin@b-review.test"

VIA = "mcp:acme:review-agent"
PATH = "/projects/agents/overview"
READ = PATH + "?shape=reviews"
MAP = PATH + "?shape=map&show_quiet=true"
NOT_FOUND = {"detail": "Not Found"}

#: One clock for a whole run of this file, so two records can share a time.
#: The module fixture ``world`` pins it when it seeds, never at import: CI
#: runs a file up to 30 minutes after import (the clock-flake fence, #951). The code under test reads SQL now() and has no _now() seam, so a
#: fixed instant cannot work. A pin at run time keeps the import gap out.
NOW: datetime


def _pr(number: int) -> str:
    return f"acme/app#{number}"


def _of(number: int) -> str:
    """The read of one pull request. ``%23`` is the ``#``."""
    return f"{READ}&pr=acme/app%23{number}"


# ── Hermetic: the statement and the parse ───────────────────────────────────


def test_the_read_wraps_the_one_seen_text() -> None:
    """The read adds no second rule of reach, and it uses neither ``live`` nor
    ``cur``, which hold only open and newly ended runs."""
    from gateway.routes.projects import agent_summary as m

    sql = m._REVIEW_ROUNDS_SQL
    assert m._SEEN_RUNS_SQL in sql
    assert "LEFT JOIN node_of ON node_of.id = c.parent_run_id" in sql
    assert "FROM live" not in sql and "FROM cur" not in sql
    assert "c.organization_id = " + m.BOUND_ORG_SQL in sql


def test_the_floor_is_the_floor_of_the_capacity_advisor() -> None:
    from acb_common import capacity_advice
    from gateway.routes.projects import agent_summary as m

    assert m.FLOOR_ITEMS is capacity_advice.FLOOR_ITEMS
    assert m._REVIEW_WORST == {1: "approve", 2: "changes", 3: "block"}


_NODE = "0123456789abcdef01234567"
_RUN = "6a0c6c1e-6f8e-4a51-9a52-2f3b1b2e9d10"


@pytest.mark.parametrize(
    ("values", "want"),
    [
        # (pr, session, run, project_id, days)
        ((None, None, None, None, None), {"days": 28}),
        ((None, None, None, None, "1"), {"days": 1}),
        ((None, None, None, None, "90"), {"days": 90}),
        ((None, _NODE, None, None, None), {"days": 28, "node_id": _NODE}),
        ((None, None, _RUN.upper(), None, "7"), {"days": 7, "run": _RUN}),
        ((None, None, None, _RUN, None), {"days": 28, "project_id": _RUN}),
        (("Acme/App#12", None, None, None, None), {"pr": "acme/app#12"}),
        (("acme/app#12", _NODE, None, None, None), None),
        (("acme/app#12", None, _RUN, None, None), None),
        (("acme/app#12", None, None, _RUN, None), None),
        (("acme/app#12", None, None, None, "28"), None),
        (("", None, None, None, None), None),
        (("acme/app", None, None, None, None), None),
        (("acme/app#0", None, None, None, None), None),
        (("acme/app#12\n", None, None, None, None), None),
        (("acme/\N{KELVIN SIGN}it#12", None, None, None, None), None),
        (("a" * 101 + "/app#1", None, None, None, None), None),
        ((None, _NODE, _RUN, None, None), None),
        ((None, "abc", None, None, None), None),
        ((None, _NODE.upper(), None, None, None), None),
        ((None, None, "not-a-run", None, None), None),
        ((None, None, "6" * 65, None, None), None),
        ((None, None, None, "not-a-project", None), None),
        ((None, None, None, None, "0"), None),
        ((None, None, None, None, "91"), None),
        ((None, None, None, None, "100"), None),
        ((None, None, None, None, "07"), None),
        ((None, None, None, None, "-1"), None),
        ((None, None, None, None, "1.5"), None),
        ((None, None, None, None, " 7"), None),
        ((None, None, None, None, ""), None),
        ((None, None, None, None, "\N{ARABIC-INDIC DIGIT SEVEN}"), None),
    ],
)
def test_the_review_query_parse(values, want) -> None:
    from gateway.routes.projects.agent_summary import ReviewQuery, parse_review_query

    got = parse_review_query(*values)
    assert got == (None if want is None else ReviewQuery(**want))


# ── R8: the world ───────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    global NOW
    NOW = datetime.now(UTC).replace(microsecond=0)
    p = promoted
    ns = SimpleNamespace(p=p)
    ns.admin_a = b._principal(ADMIN_A, p.org_a)
    ns.lead_a = b._principal(LEAD_A, p.org_a, unrestricted=False)
    ns.member_a = b._principal(MEMBER_A, p.org_a, unrestricted=False)
    ns.other_a = b._principal(OTHER_A, p.org_a, unrestricted=False)
    ns.admin_b = b._principal(ADMIN_B, p.org_b)
    for email in (ADMIN_A, LEAD_A, MEMBER_A, OTHER_A):
        b.member(p, p.org_a, email)
    b.member(p, p.org_b, ADMIN_B)

    ns.open = b.project(p, p.org_a, OTHER_A, grant="org")
    ns.led = b.project(p, p.org_a, OTHER_A, grant="org")
    ns.sub = b.project(p, p.org_a, OTHER_A, parent=ns.led)
    # A project with one grant, to OTHER_A: only OTHER_A and an admin see it.
    ns.private = b.project(p, p.org_a, OTHER_A, grant=OTHER_A)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"),
                  {"l": LEAD_A, "p": ns.led["id"]})
    ns.conn = b._seed_connection(p, p.org_a, OTHER_A)
    ns.conn_m = b._seed_connection(p, p.org_a, MEMBER_A)
    ns.proj_b = b.project(p, p.org_b, ADMIN_B, grant="org")
    ns.conn_b = b._seed_connection(p, p.org_b, ADMIN_B)

    # A1: a real claim and a real ``report_job``.
    with p.admin_engine.begin() as c:
        _member_row(c, p.org_a, ALICE_A, "Alice Reviews")
    conn_alice = _connection(p, p.org_a, ALICE_A, CLIENT_ID, "Claude Code")
    ns.alice = _agent(ALICE_A, p.org_a, conn_alice, R8_VIA)
    ns.alice_person = _person(ALICE_A, p.org_a)
    ns.org = p.org_a
    return ns


@pytest.fixture
def w(world, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agents_view_orgs", "*")
    monkeypatch.setattr(settings, "agent_map_orgs", "*")
    # The read needs no lenses flag, not even for ``session=``.
    monkeypatch.setattr(settings, "agent_lenses_orgs", "")
    b.clear(world.p)
    return world


def _run(w: Any, proj: dict[str, Any] | None = None, *, runner: str = OTHER_A,
         creator: str = OTHER_A, label: str | None = None, org: str | None = None) -> str:
    """One open task run of *runner* on a new task of *creator* in *proj*. Each
    run with no *label* is a session node of its own."""
    p, org = w.p, org or w.p.org_a
    proj = proj or w.open
    rid = b.run(p, org, b.task(p, org, creator, proj), runner, "in_progress", via=VIA)
    conn = w.conn_b if org == w.p.org_b else (w.conn_m if runner == MEMBER_A else w.conn)
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET agent_label = :l, session_key = :k,"
            " connection_id = CAST(:c AS uuid) WHERE id = CAST(:r AS uuid)"),
            {"l": label, "k": secrets.token_urlsafe(16), "c": conn, "r": rid})
    return rid


def _end(w: Any, run_id: str, *, days_ago: int) -> None:
    # A terminal move of the product clears the session key too.
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET status = 'completed', ended_at = :at,"
            " session_key = NULL,"
            " last_activity_at = :at, last_agent_activity_at = :at"
            " WHERE id = CAST(:r AS uuid)"),
            {"at": NOW - timedelta(days=days_ago), "r": run_id})


def _job(w: Any, parent: str, *, pr: str | None = None, verdict: str | None = "approve",
         number: int | None = 1, hours: float = 1, kind: str | None = "review",
         rid: str | None = None) -> str:
    """One ended child of *parent*, in the shape of the one writer. With no
    *pr*, the job holds no record. *hours* is the age of the end of the job."""
    rid = rid or str(uuid.uuid4())
    if pr is None:
        verdict, number = None, None
    status = "failed" if verdict in ("changes", "block") else "completed"
    with w.p.admin_engine.begin() as c:
        done = c.execute(text(
            "INSERT INTO pm_agent_runs (id, organization_id, kind, parent_run_id,"
            " member_email, connection_id, client_via, status, started_by, started_at,"
            " ended_at, last_activity_at, job_kind, review_verdict, review_round,"
            " review_pr)"
            " SELECT CAST(:id AS uuid), organization_id, 'child', id, member_email,"
            "        connection_id, client_via, :status, client_via, :at, :at, :at,"
            "        CAST(:kind AS text), CAST(:verdict AS text), CAST(:n AS integer),"
            "        CAST(:pr AS text)"
            "   FROM pm_agent_runs WHERE id = CAST(:parent AS uuid)"),
            {"id": rid, "parent": parent, "status": status, "kind": kind,
             "verdict": verdict, "n": number, "pr": pr,
             "at": NOW - timedelta(hours=hours)})
        assert done.rowcount == 1
    return rid


def _drop(w: Any, *prs: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE review_pr = ANY(:prs)"),
                  {"prs": list(prs)})


async def _get(w: Any, user: Any, query: str = READ) -> tuple[int, Any, str]:
    async with b._session(w.p) as call:
        got = await call(user, "GET", query)
    try:
        body = got.json()
    except ValueError:
        body = got.text
    return got.status_code, body, got.text


async def _read(w: Any, user: Any, query: str = READ) -> dict[str, Any]:
    status, body, raw = await _get(w, user, query)
    assert status == 200, (query, raw)
    return body


def _rows_of(body: dict[str, Any]) -> dict[str, tuple[Any, Any]]:
    return {e["pr"]: (e["verdict"], e["first_pass"]) for e in body["prs"]}


def _names(body: dict[str, Any]) -> list[str]:
    return [e["pr"] for e in body["prs"]]


def _figures(body: dict[str, Any]) -> tuple[Any, Any, Any]:
    return body["reviewed"], body["approved_first"], body["share"]


def _empty(viewer: str, days: int | None = 28) -> dict[str, Any]:
    return {"floor": 5, "days": days, "reviewed": 0, "approved_first": None,
            "share": None, "prs": [], "truncated": False, "viewer": viewer}


async def _node_of(w: Any, run_id: str) -> str:
    """The node id of an OPEN run, as the map gives it."""
    body = await _read(w, w.admin_a, MAP)
    return next(r["session_id"] for r in body["runs"] if r["run_id"] == run_id)


# ── A1: the rounds of one pull request ──────────────────────────────────────


@_DB_GATE
class TestOnePullRequest:
    async def test_the_rounds_come_in_order_from_the_real_write(self, w):
        """A real claim and three real ``report_job`` calls, round 2 first. The
        read lower-cases ``pr`` and lists the rounds by round, then time."""
        session = _in_session(w.alice, secrets.token_urlsafe(16))
        async with b._session(w.p) as call:
            parent = await _claim(call, w, session, owner=ALICE_A)
            for job, state, record in (
                ("r2", "passed", _record("approve", 2)),
                ("r1", "failed", _record("changes", 1)),
                ("r3", "failed", _record("block", 3)),
            ):
                made = await _report(call, session, parent, job, state, **record)
                assert made.status_code == 201, made.text
        body = await _read(w, w.alice_person, f"{READ}&pr=Acme/App%2312")
        from gateway.routes.projects import agent_summary as m

        assert tuple(body) == m.REVIEW_KEYS
        assert body["days"] is None and body["truncated"] is False
        assert _figures(body) == (1, None, None)
        [entry] = body["prs"]
        assert tuple(entry) == (*m.REVIEW_ENTRY_KEYS, "rounds")
        assert (entry["pr"], entry["verdict"], entry["first_pass"]) == (
            "acme/app#12", "changes", False)
        assert all(tuple(r) == m.REVIEW_ROUND_KEYS for r in entry["rounds"])
        assert [(r["round"], r["verdict"], r["run_id"]) for r in entry["rounds"]] == [
            (1, "changes", parent), (2, "approve", parent), (3, "block", parent)]
        assert entry["first_at"] == entry["rounds"][0]["at"]
        # The list holds the same row, with no rounds, no title and no name.
        listed = await _read(w, w.alice_person)
        assert [tuple(e) for e in listed["prs"]] == [m.REVIEW_ENTRY_KEYS]
        assert _names(listed) == ["acme/app#12"] and listed["days"] == 28
        _, _, raw = await _get(w, w.alice_person, f"{READ}&pr=acme/app%2312")
        assert "reviewer" not in raw and "title" not in raw and ALICE_A not in raw

    async def test_one_round_sorts_by_the_time_of_each_record(self, w):
        parent = _run(w)
        _job(w, parent, pr=_pr(1), number=2, verdict="approve", hours=1)
        _job(w, parent, pr=_pr(1), number=1, verdict="approve", hours=2)
        _job(w, parent, pr=_pr(1), number=1, verdict="changes", hours=3)
        [entry] = (await _read(w, w.admin_a, _of(1)))["prs"]
        assert [(r["round"], r["verdict"]) for r in entry["rounds"]] == [
            (1, "changes"), (1, "approve"), (2, "approve")]
        assert entry["first_at"] == entry["rounds"][0]["at"]

    async def test_a_pr_with_no_record_gives_an_empty_list(self, w):
        _job(w, _run(w), pr=_pr(1))
        assert await _read(w, w.admin_a, _of(999)) == _empty("admin", days=None)


# ── A2 to A4: the figures ───────────────────────────────────────────────────


@_DB_GATE
class TestTheFigures:
    async def test_five_prs_give_a_share_and_four_give_null(self, w):
        assert await _read(w, w.admin_a) == _empty("admin")
        parent = _run(w)
        for n, verdict in enumerate(("approve", "approve", "approve", "changes"), 1):
            _job(w, parent, pr=_pr(n), verdict=verdict, hours=n)
        four = await _read(w, w.admin_a)
        assert _figures(four) == (4, None, None) and four["floor"] == 5
        assert len(four["prs"]) == 4
        _job(w, parent, pr=_pr(5), hours=5)
        five = await _read(w, w.admin_a)
        assert _figures(five) == (5, 4, 0.8)
        assert five["truncated"] is False
        # The newest pull request comes first.
        assert _names(five) == [_pr(n) for n in range(1, 6)]

    async def test_the_worst_round_1_verdict_wins_and_a_later_round_changes_nothing(self, w):
        parent = _run(w)
        # Approve and changes in round 1.
        _job(w, parent, pr=_pr(1), verdict="approve", hours=3)
        _job(w, parent, pr=_pr(1), verdict="changes", hours=2)
        # Block, changes and approve in round 1.
        for verdict in ("changes", "block", "approve"):
            _job(w, parent, pr=_pr(2), verdict=verdict)
        # A second approve of one round adds no pull request.
        _job(w, parent, pr=_pr(3), hours=4)
        _job(w, parent, pr=_pr(3), hours=3)
        # Later rounds, one bad and one good.
        _job(w, parent, pr=_pr(3), number=2, verdict="block", hours=1)
        _job(w, parent, pr=_pr(1), number=2, verdict="approve", hours=1)
        body = await _read(w, w.admin_a)
        assert _rows_of(body) == {_pr(1): ("changes", False), _pr(2): ("block", False),
                                  _pr(3): ("approve", True)}
        assert body["reviewed"] == 3 and len(body["prs"]) == 3
        # The date is the earliest round-1 record.
        first = next(e for e in body["prs"] if e["pr"] == _pr(3))["first_at"]
        assert datetime.fromisoformat(first) == NOW - timedelta(hours=4)

    async def test_only_a_round_1_record_counts(self, w):
        """A pull request with only round 2 is not counted. A verify job, a CI
        job and a sub-agent hold no record, so they change nothing."""
        parent = _run(w)
        _job(w, parent, pr=_pr(1))
        before = await _read(w, w.admin_a)
        _job(w, parent, pr=_pr(2), number=2, verdict="approve")
        _job(w, parent, kind="review")          # a verifier: no record
        _job(w, parent, kind="ci_local")
        _job(w, parent, kind=None)              # a sub-agent
        after = await _read(w, w.admin_a)
        assert after == before and _names(after) == [_pr(1)]
        one = await _read(w, w.admin_a, _of(2))
        assert _figures(one) == (0, None, None)
        [entry] = one["prs"]
        assert (entry["verdict"], entry["first_pass"], entry["first_at"]) == (None, None, None)
        assert [r["round"] for r in entry["rounds"]] == [2]


# ── A5: D12 ─────────────────────────────────────────────────────────────────


def _hidden_world(w: Any) -> SimpleNamespace:
    """Five pull requests that MEMBER_A sees whole, and three that hold a
    round-1 record under a run that MEMBER_A cannot see. ``open_hidden`` is on
    a visible project, outside the reach of the member. ``private`` is on a
    project that the member cannot see."""
    ns = SimpleNamespace()
    ns.own = _run(w, runner=MEMBER_A)
    ns.on_mine = _run(w, creator=MEMBER_A)
    ns.open_hidden = _run(w)
    ns.private = _run(w, w.private)
    ns.ids = [ns.open_hidden, ns.private]
    for n, verdict in enumerate(("approve", "approve", "approve", "approve", "changes"), 1):
        _job(w, ns.own if n % 2 else ns.on_mine, pr=_pr(n), verdict=verdict, hours=n)
    # 71: the hidden record is the LATER one, and it blocks.
    _job(w, ns.own, pr=_pr(71), hours=3)
    ns.ids.append(_job(w, ns.open_hidden, pr=_pr(71), verdict="block", hours=2))
    # 72: the hidden record is the EARLIEST one, and it approves.
    ns.ids.append(_job(w, ns.private, pr=_pr(72), hours=30))
    _job(w, ns.own, pr=_pr(72), hours=1)
    # 73: each record is hidden.
    ns.ids.append(_job(w, ns.private, pr=_pr(73), verdict="block", hours=1))
    ns.hidden_prs = (_pr(71), _pr(72), _pr(73))
    return ns


@_DB_GATE
class TestWhatAViewerCannotSee:
    async def test_a_hidden_round_1_record_leaves_the_pr_out(self, w):
        """W1. No row, and no figure differs from a world where the three pull
        requests do not exist."""
        seeded = _hidden_world(w)
        own_node = await _node_of(w, seeded.own)
        queries = (READ, f"{READ}&days=90", f"{READ}&run={seeded.own}",
                   f"{READ}&session={own_node}", f"{READ}&project_id={w.open['id']}")
        got = {q: await _get(w, w.member_a, q) for q in queries}
        body = got[READ][1]
        assert sorted(_names(body)) == [_pr(n) for n in range(1, 6)]
        assert _figures(body) == (5, 4, 0.8) and body["truncated"] is False
        for query, (status, seen, raw) in got.items():
            assert status == 200, (query, raw)
            assert not set(_names(seen)) & set(seeded.hidden_prs), query
            assert "block" not in raw, query
            assert not [i for i in seeded.ids if i in raw], query
        _drop(w, *seeded.hidden_prs)
        for query, (_, seen, _) in got.items():
            assert await _read(w, w.member_a, query) == seen, query

    async def test_a_viewer_who_sees_each_record_keeps_the_pr(self, w):
        """The admin, and OTHER_A, who ran or created each of the runs."""
        seeded = _hidden_world(w)
        for user in (w.admin_a, w.other_a):
            body = await _read(w, user)
            rows = _rows_of(body)
            assert rows[_pr(71)] == ("block", False), body["viewer"]
            assert rows[_pr(72)] == ("approve", True), body["viewer"]
            assert rows[_pr(73)] == ("block", False), body["viewer"]
            assert _figures(body) == (8, 5, 0.625), body["viewer"]
        # A member whose own two runs hold both records keeps the PR.
        mine = _run(w, runner=MEMBER_A)
        _job(w, mine, pr=_pr(80), hours=2)
        _job(w, seeded.own, pr=_pr(80), verdict="changes", hours=1)
        assert _rows_of(await _read(w, w.member_a))[_pr(80)] == ("changes", False)

    async def test_a_lead_sees_the_pr_only_when_the_lead_sees_each_record(self, w):
        led, sub, outside = _run(w, w.led), _run(w, w.sub), _run(w)
        _job(w, led, pr=_pr(1), hours=2)
        _job(w, sub, pr=_pr(1), verdict="changes")
        _job(w, led, pr=_pr(2), hours=2)
        _job(w, outside, pr=_pr(2))
        body = await _read(w, w.lead_a)
        assert body["viewer"] == "lead"
        assert _rows_of(body) == {_pr(1): ("changes", False)}
        assert body["reviewed"] == 1

    async def test_one_pr_with_a_hidden_round_1_gives_no_figure_of_it(self, w):
        """W2 and W3. With ``pr``, the entry holds the visible rounds only, and
        no verdict and no date of the whole group."""
        seeded = _hidden_world(w)
        for number, age in ((71, 3), (72, 1)):
            status, body, raw = await _get(w, w.member_a, _of(number))
            assert status == 200, raw
            assert _figures(body) == (0, None, None)
            [entry] = body["prs"]
            assert (entry["verdict"], entry["first_pass"], entry["first_at"]) == (
                None, None, None), number
            assert [(r["run_id"], r["verdict"]) for r in entry["rounds"]] == [
                (seeded.own, "approve")], number
            assert "block" not in raw and not [i for i in seeded.ids if i in raw]
            # The one time of the answer is the time of the visible record.
            assert [datetime.fromisoformat(r["at"]) for r in entry["rounds"]] == [
                NOW - timedelta(hours=age)], number
        # Each record hidden reads as a pull request with no record.
        assert await _read(w, w.member_a, _of(73)) == await _read(w, w.member_a, _of(999))

    async def test_a_hidden_later_round_changes_nothing(self, w):
        """W4."""
        seeded = _hidden_world(w)
        listed = await _read(w, w.member_a)
        one = await _read(w, w.member_a, _of(1))
        _job(w, seeded.private, pr=_pr(1), number=2, verdict="block", hours=0.5)
        assert await _read(w, w.member_a) == listed
        assert await _read(w, w.member_a, _of(1)) == one
        # The admin sees the round, and the figures stay.
        admin = await _read(w, w.admin_a, _of(1))
        assert [r["round"] for r in admin["prs"][0]["rounds"]] == [1, 2]
        assert admin["prs"][0]["verdict"] == "approve"

    async def test_a_run_or_a_node_that_the_viewer_cannot_see_gives_nothing(self, w):
        seeded = _hidden_world(w)
        # 74: the hidden run on a VISIBLE project owns a pull request too.
        _job(w, seeded.open_hidden, pr=_pr(74))
        hidden_node = await _node_of(w, seeded.private)
        open_node = await _node_of(w, seeded.open_hidden)
        for query in (f"{READ}&run={seeded.private}", f"{READ}&session={hidden_node}",
                      f"{READ}&run={seeded.open_hidden}", f"{READ}&session={open_node}",
                      f"{READ}&run={uuid.uuid4()}", f"{READ}&session={'0' * 24}"):
            assert await _read(w, w.member_a, query) == _empty("member"), query
        # The admin sees both nodes, and each owns its pull requests.
        admin = await _read(w, w.admin_a, f"{READ}&session={hidden_node}")
        assert _names(admin) == [_pr(73), _pr(72)]
        assert _names(await _read(w, w.admin_a, f"{READ}&session={open_node}")) == [_pr(74)]


# ── A6 and A7: the filters ──────────────────────────────────────────────────


@_DB_GATE
class TestTheFilters:
    async def test_a_record_outside_the_project_counts_in_the_fold(self, w):
        """W5. The owner is in the project. A second round-1 record outside it
        still sets the verdict. A pull request that a run outside owns is not
        in the project read, even with a record inside."""
        led, sub, outside = _run(w, w.led), _run(w, w.sub), _run(w)
        _job(w, led, pr=_pr(1), hours=3)
        _job(w, outside, pr=_pr(1), verdict="changes", hours=2)
        _job(w, sub, pr=_pr(2), hours=2)
        _job(w, outside, pr=_pr(3), hours=3)
        _job(w, led, pr=_pr(3), hours=2)
        body = await _read(w, w.admin_a, f"{READ}&project_id={w.led['id']}")
        assert _rows_of(body) == {_pr(1): ("changes", False), _pr(2): ("approve", True)}
        assert body["reviewed"] == 2
        under = await _read(w, w.admin_a, f"{READ}&project_id={w.sub['id']}")
        assert _names(under) == [_pr(2)]

    async def test_a_record_outside_the_lane_or_the_run_counts_in_the_fold(self, w):
        """W6."""
        one, two = _run(w, label="lane-one"), _run(w, label="lane-two")
        _job(w, one, pr=_pr(1), hours=3)
        _job(w, two, pr=_pr(1), verdict="block", hours=2)
        node = await _node_of(w, one)
        for query in (f"{READ}&run={one}", f"{READ}&session={node}"):
            assert _rows_of(await _read(w, w.admin_a, query)) == {
                _pr(1): ("block", False)}, query

    async def test_the_filters_work_under_ended_runs(self, w):
        """W7. The parent runs ended 40 days ago, so ``live`` and ``cur`` hold
        none of them. Each pull request has one owner: the run of its earliest
        round-1 record."""
        one, two = _run(w, label="lane-one"), _run(w, label="lane-two")
        again = _run(w, w.led, label="lane-one")
        node_one, node_two = await _node_of(w, one), await _node_of(w, two)
        assert await _node_of(w, again) == node_one != node_two
        for run_id in (one, two, again):
            _end(w, run_id, days_ago=40)
        # 1: lane one first, lane two second. 2: lane two only.
        _job(w, one, pr=_pr(1), hours=5)
        _job(w, two, pr=_pr(1), verdict="changes", hours=4)
        _job(w, two, pr=_pr(2), hours=3)
        # 3: a second run of lane one.
        _job(w, again, pr=_pr(3), hours=2)
        # 4: lane two reports round 2 first in time. Round 1 of lane one owns.
        _job(w, two, pr=_pr(4), number=2, hours=9)
        _job(w, one, pr=_pr(4), hours=1)
        # 5: one time for two records. The lower record id owns.
        _job(w, two, pr=_pr(5), hours=6, rid="ffffffff-0000-4000-8000-000000000005")
        _job(w, one, pr=_pr(5), hours=6, rid="00000000-0000-4000-8000-000000000005")

        async def names(query: str) -> set[str]:
            body = await _read(w, w.admin_a, query)
            assert body["reviewed"] == len(body["prs"]), query
            return set(_names(body))

        lane_one = await names(f"{READ}&session={node_one}")
        lane_two = await names(f"{READ}&session={node_two}")
        assert lane_one == {_pr(1), _pr(3), _pr(4), _pr(5)} and lane_two == {_pr(2)}
        assert await names(READ) == lane_one | lane_two and not lane_one & lane_two
        assert await names(f"{READ}&run={one}") == {_pr(1), _pr(4), _pr(5)}
        assert await names(f"{READ}&run={two}") == {_pr(2)}
        assert await names(f"{READ}&run={again}") == {_pr(3)}
        assert await names(f"{READ}&project_id={w.led['id']}") == {_pr(3)}
        assert await names(
            f"{READ}&session={node_one}&project_id={w.led['id']}") == {_pr(3)}
        assert await names(
            f"{READ}&session={node_two}&project_id={w.led['id']}") == set()

    async def test_session_reads_the_node_that_the_owner_run_has_now(self, w):
        """The limit of §5.3. ``session=`` reads the node of the owner run as it
        is now. An unnamed run leaves its node when it ends. A new connection
        makes a new node for the same name. The unfiltered list keeps both."""
        bare = _run(w)
        _job(w, bare, pr=_pr(1), hours=2)
        before = await _node_of(w, bare)
        assert _names(await _read(w, w.admin_a, f"{READ}&session={before}")) == [_pr(1)]
        _end(w, bare, days_ago=1)
        assert _names(await _read(w, w.admin_a, f"{READ}&session={before}")) == []
        assert _names(await _read(w, w.admin_a, READ)) == [_pr(1)]

        old, new = _run(w, label="lane-one"), _run(w, label="lane-one")
        second = b._seed_connection(w.p, w.p.org_a, OTHER_A)
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE pm_agent_runs SET connection_id = CAST(:c AS uuid)"
                " WHERE id = CAST(:r AS uuid)"), {"c": second, "r": new})
        _job(w, old, pr=_pr(2), hours=1)
        _job(w, new, pr=_pr(3), hours=1)
        node_old, node_new = await _node_of(w, old), await _node_of(w, new)
        assert node_old != node_new
        assert _names(await _read(w, w.admin_a, f"{READ}&session={node_old}")) == [_pr(2)]
        assert _names(await _read(w, w.admin_a, f"{READ}&session={node_new}")) == [_pr(3)]

    async def test_the_window_picks_pull_requests_never_records(self, w):
        parent = _run(w)
        _end(w, parent, days_ago=80)
        # 1: the earliest record is 40 days old, and a second one is new.
        _job(w, parent, pr=_pr(1), hours=40 * 24)
        _job(w, parent, pr=_pr(1), verdict="changes", hours=1)
        # 2: five days old. 3: a hundred days old.
        _job(w, parent, pr=_pr(2), hours=5 * 24)
        _job(w, parent, pr=_pr(3), hours=100 * 24)
        for query, days, want in (
            (READ, 28, [_pr(2)]),
            (f"{READ}&days=28", 28, [_pr(2)]),
            (f"{READ}&days=3", 3, []),
            (f"{READ}&days=6", 6, [_pr(2)]),
            (f"{READ}&days=90", 90, [_pr(2), _pr(1)]),
        ):
            body = await _read(w, w.admin_a, query)
            assert (body["days"], _names(body), body["reviewed"]) == (days, want, len(want))
        wide = await _read(w, w.admin_a, f"{READ}&days=90")
        assert _rows_of(wide)[_pr(1)] == ("changes", False)
        # ``pr`` takes no window.
        old = await _read(w, w.admin_a, _of(3))
        assert old["reviewed"] == 1 and old["prs"][0]["verdict"] == "approve"


# ── A8: the tenant, the flags and the bad values ────────────────────────────


@_DB_GATE
class TestTheTenantAndTheFlags:
    async def test_another_org_sees_nothing(self, w):
        mine = _run(w)
        _job(w, mine, pr=_pr(1), verdict="block")
        _job(w, mine, pr=_pr(2))
        node = await _node_of(w, mine)
        for query in (READ, f"{READ}&run={mine}", f"{READ}&session={node}"):
            assert await _read(w, w.admin_b, query) == _empty("admin"), query
        assert await _read(w, w.admin_b, _of(1)) == _empty("admin", days=None)
        status, body, _ = await _get(w, w.admin_b, f"{READ}&project_id={w.open['id']}")
        assert status == 404 and body == NOT_FOUND
        # One key in two orgs: each org reads its own record.
        theirs = _run(w, w.proj_b, runner=ADMIN_B, creator=ADMIN_B, org=w.p.org_b)
        _job(w, theirs, pr=_pr(1))
        b_read = await _read(w, w.admin_b, _of(1))
        assert b_read["prs"][0]["verdict"] == "approve"
        assert [r["run_id"] for r in b_read["prs"][0]["rounds"]] == [theirs]
        a_read = await _read(w, w.admin_a, _of(1))
        assert [r["run_id"] for r in a_read["prs"][0]["rounds"]] == [mine]

    @pytest.mark.parametrize("flag", ["agents_view_orgs", "agent_map_orgs"])
    async def test_each_flag_off_is_the_one_404(self, w, monkeypatch, flag):
        _job(w, _run(w), pr=_pr(1))
        monkeypatch.setattr(get_settings(), flag, "")
        for query in (READ, _of(1), f"{READ}&days=maybe", f"{READ}&pr=nonsense"):
            for user in (w.admin_a, w.member_a):
                status, body, raw = await _get(w, user, query)
                assert (status, body) == (404, NOT_FOUND), (query, raw)
        monkeypatch.setattr(get_settings(), flag, w.p.org_a)
        assert (await _get(w, w.admin_a))[0] == 200
        assert (await _get(w, w.admin_b))[0] == 404

    @pytest.mark.parametrize("tail", [
        "&pr=nonsense", "&pr=", "&pr=acme/app", "&pr=acme/app%230",
        "&pr=acme/app%2312%0A", "&pr=acme/%E2%84%AAit%2312",
        "&pr=acme/app%2312&days=28", "&pr=acme/app%2312&run=" + _RUN,
        "&pr=acme/app%2312&session=" + _NODE, "&pr=acme/app%2312&project_id=" + _RUN,
        "&session=abc", "&run=not-a-run", "&session=" + _NODE + "&run=" + _RUN,
        "&project_id=not-a-project", "&project_id=" + _RUN,
        "&days=0", "&days=91", "&days=maybe", "&days=",
    ])
    async def test_a_bad_value_is_the_one_404(self, w, tail):
        status, body, raw = await _get(w, w.admin_a, READ + tail)
        assert (status, body) == (404, NOT_FOUND), raw

    async def test_a_hidden_project_is_the_one_404(self, w):
        status, body, raw = await _get(w, w.member_a, f"{READ}&project_id={w.private['id']}")
        assert (status, body) == (404, NOT_FOUND), raw
        assert (await _get(w, w.admin_a, f"{READ}&project_id={w.private['id']}"))[0] == 200

    async def test_the_runs_flag_off_gives_an_empty_answer(self, w, monkeypatch):
        _job(w, _run(w), pr=_pr(1))
        monkeypatch.setattr(get_settings(), "agent_runs_enabled", False)
        assert await _read(w, w.admin_a) == _empty("admin")
        assert await _read(w, w.admin_a, _of(1)) == _empty("admin", days=None)

    async def test_a_request_never_names_the_org_or_the_member(self, w):
        _job(w, _run(w), pr=_pr(1))
        hostile = f"{READ}&organization_id={w.p.org_a}&me={OTHER_A}"
        assert await _read(w, w.admin_b, hostile) == _empty("admin")

    async def test_the_other_shapes_read_no_review_value(self, w):
        _run(w)
        for base in (PATH, PATH + "?shape=map"):
            sep = "&" if "?" in base else "?"
            odd = f"{base}{sep}pr=nonsense&run=nonsense&days=nonsense"
            status, plain, _ = await _get(w, w.admin_a, base)
            assert status == 200
            assert (await _get(w, w.admin_a, odd))[0] == 200
            assert set(await _read(w, w.admin_a, odd)) == set(plain)


# ── A9: the caps ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheCaps:
    async def test_more_than_500_prs_keeps_exact_counts(self, w):
        """W8. 503 pull requests, one for each second of age. The first 300
        approve."""
        parent = _run(w)
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_agent_runs (organization_id, kind, parent_run_id,"
                " member_email, client_via, status, started_by, ended_at, job_kind,"
                " review_verdict, review_round, review_pr)"
                " SELECT r.organization_id, 'child', r.id, r.member_email, r.client_via,"
                "        CASE WHEN g <= 300 THEN 'completed' ELSE 'failed' END,"
                "        r.client_via, CAST(:now AS timestamptz) - make_interval(secs => g),"
                "        'review', CASE WHEN g <= 300 THEN 'approve' ELSE 'changes' END,"
                "        1, 'acme/bulk#' || g"
                "   FROM pm_agent_runs r, generate_series(1, 503) g"
                "  WHERE r.id = CAST(:parent AS uuid)"),
                {"parent": parent, "now": NOW})
        body = await _read(w, w.admin_a)
        assert body["truncated"] is True
        assert _names(body) == [f"acme/bulk#{g}" for g in range(1, 501)]
        assert _figures(body) == (503, 300, 300 / 503)
        _drop(w, "acme/bulk#501", "acme/bulk#502", "acme/bulk#503")
        full = await _read(w, w.admin_a)
        assert full["truncated"] is False and len(full["prs"]) == 500
        assert _figures(full) == (500, 300, 0.6)

    async def test_the_101st_round_sets_truncated(self, w):
        parent = _run(w)
        for number in range(1, 102):
            _job(w, parent, pr=_pr(1), number=number, hours=200 - number)
        body = await _read(w, w.admin_a, _of(1))
        assert body["truncated"] is True
        assert [r["round"] for r in body["prs"][0]["rounds"]] == list(range(1, 101))
        assert body["prs"][0]["verdict"] == "approve"
        # The list holds no round, so no round cap applies to it.
        assert (await _read(w, w.admin_a))["truncated"] is False
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_agent_runs WHERE review_round = 101"))
        assert (await _read(w, w.admin_a, _of(1)))["truncated"] is False
