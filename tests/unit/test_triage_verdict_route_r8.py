"""R8 — the verdict route of the Triage rail against a real Postgres (WS-SF SF-4d, task 4649).

Spec: ``project-docs/specs/software_factory.md`` §3.4.1.
Code: ``gateway/routes/projects/intake.py`` (``list_intake_verdicts``) and
``gateway/align/triage.py`` (``read_triage_findings``).

Each request goes through the real ``/projects`` router, as the NOBYPASSRLS
app role of the phase-4 rehearsal, with two orgs. The world, the scripted
decide call and the finder are those of ``test_alignment_findings_r8.py``.
A hermetic fake agrees with any SQL, so only this suite proves that:

1. A member reads only the verdicts that the read rules allow. A hidden
   subject or target hides the row. A hidden suggestion comes back empty.
2. Two orgs never meet.
3. With the flag off, the route opens no session and sends no SQL.
4. A shadow row, a stale hash and a ruled item are absent. A request cannot
   ask for a shadow row.
5. A hidden project is a 404.
6. A GET writes nothing.

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_triage_verdict_route_r8.py -v -rs

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``triage.read_sql``: drop ``task_visibility_clause(vis, 't')`` from the
  batch read. ``test_r8_the_batch_read_equals_the_single_read`` goes red. The
  route stays green, because its ids come from the queue read, which holds
  the same clause. So the route has two guards on the subject.
* M2. ``intake.list_intake_verdicts``: skip the flag check.
  ``test_r8_the_flag_off_opens_no_session_and_sends_no_sql`` goes red.
* M3. ``intake.list_intake_verdicts``: pass ``include_shadow=True``.
  ``test_r8_a_shadow_row_never_reaches_the_route`` goes red.
* M4. ``triage.read_triage_findings``: skip the stale-hash rule.
  ``test_r8_a_stale_hash_and_a_ruled_item_are_absent`` goes red.
* M5. ``intake.list_intake_verdicts``: ignore the ``task_id`` filter (SF-5b,
  task 4385). ``test_r8_the_task_id_filter_narrows_to_one_item`` goes red.
* M6. ``intake.list_intake_verdicts``: answer ``waiting`` true without the
  queue read. ``test_r8_waiting_is_true_only_for_a_pending_item_the_member_sees``
  goes red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.align import triage, trigger
from gateway.routes.projects import intake

from tests.unit._agent_board_r8 import task
from tests.unit.test_alignment_findings_r8 import (  # noqa: F401
    A,
    _call,
    _capture,
    _drain,
    _exec,
    _finding,
    _insert,
    _q,
    _rows,
    app_engine,
    promoted,
    w,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE

pytestmark = _DB_GATE

ROUTE = "/projects/intake/verdicts"


def _verdicts(w: Any, user: Any, proj: dict | None = None, extra: str = "") -> Any:
    query = f"?project_id={proj['id']}" if proj else ""
    if extra:
        query = f"{query}&{extra}" if query else f"?{extra}"
    return _call(w.p, user, "GET", f"{ROUTE}{query}")


def _rows_of(w: Any, user: Any, proj: dict | None = None, extra: str = "") -> list[dict]:
    got = _verdicts(w, user, proj, extra)
    assert got.status_code == 200, got.text
    return got.json()["rows"]


def _by_task(rows: list[dict]) -> dict[str, dict]:
    return {r["task_id"]: r for r in rows}


def _hash(title: str) -> str:
    return trigger.content_hash(SimpleNamespace(title=title,
                                                description="It happens each morning."))


# ── 1. The read rules ────────────────────────────────────────────────────────


def test_r8_a_member_sees_only_the_verdicts_the_rules_allow(w: Any) -> None:
    p = w.p
    # A duplicate of A's private task: A sees it, C sees the item but not the target.
    w.script.candidates = [w.private_a]
    hidden_target = _capture(w, w.a, w.team_a, "The pump leaks again")
    _drain(p, p.org_a)
    # An item in A's own tree: C cannot see the subject.
    w.script.candidates = []
    w.script.pick = "new"
    private_item = _capture(w, w.a, w.own, "My own note about the pump")
    _drain(p, p.org_a)
    # An item that C can see, with a suggestion that C cannot see.
    title = "A suggestion that C cannot see"
    shown = _capture(w, w.a, w.team_a, title)
    epic = task(p, p.org_a, A, w.own, title="A private epic")
    _insert(p, _finding(p, p.org_a, shown, project_id=w.team_a["id"],
                        content_hash=_hash(title), suggested_project_id=w.own["id"],
                        suggested_epic_id=epic, suggested_rung=3, visibility="live"))

    mine = _by_task(_rows_of(w, w.a))
    assert set(mine) == {hidden_target, private_item, shown}
    assert mine[hidden_target]["verdict"] == "duplicate_of"
    assert mine[hidden_target]["target_task_id"] == w.private_a
    assert mine[shown]["suggested"] == {"project_id": w.own["id"], "epic_id": epic, "rung": 3}
    for row in mine.values():
        assert set(row) == {"task_id", "verdict", "target_task_id", "reason", "suggested"}

    theirs = _by_task(_rows_of(w, w.c))
    assert set(theirs) == {shown}, "a hidden subject and a hidden target hide the row"
    assert theirs[shown]["suggested"] is None, "a hidden suggestion comes back empty"
    _exec(p, "UPDATE pm_alignment_findings SET suggested_rung = 0 "
             "WHERE subject_id = CAST(:t AS uuid)", t=shown)
    assert _by_task(_rows_of(w, w.c))[shown]["suggested"] == {
        "project_id": None, "epic_id": None, "rung": 0}

    # The project scope: the team project holds two items, the own tree one.
    assert set(_by_task(_rows_of(w, w.a, w.team_a))) == {hidden_target, shown}
    assert set(_by_task(_rows_of(w, w.a, w.own))) == {private_item}


def test_r8_two_orgs_never_meet(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    ia = _capture(w, w.a, w.team_a, "Login spins for ever")
    ib = _capture(w, w.b, w.team_b, "Login spins for ever")
    _drain(p, p.org_a)
    _drain(p, p.org_b)
    assert len(_rows(p, ia)) == 1 and len(_rows(p, ib)) == 1
    assert [r["task_id"] for r in _rows_of(w, w.a)] == [ia]
    assert [r["task_id"] for r in _rows_of(w, w.b)] == [ib]
    assert _verdicts(w, w.b, w.team_a).status_code == 404


# ── 2. The flag ──────────────────────────────────────────────────────────────


def test_r8_the_flag_off_opens_no_session_and_sends_no_sql(w: Any, monkeypatch: Any) -> None:
    p = w.p
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "A verdict behind the flag")
    _drain(p, p.org_a)
    assert len(_rows(p, item)) == 1
    assert [r["task_id"] for r in _rows_of(w, w.a, w.team_a)] == [item]

    opened: list[str] = []
    real = intake._tenant_session

    def spy() -> Any:
        opened.append("session")
        return real()

    monkeypatch.setattr(intake, "_tenant_session", spy)
    monkeypatch.setattr(get_settings(), "triage_verdict_orgs", "", raising=False)
    got = _verdicts(w, w.a, w.team_a)
    assert got.status_code == 200 and got.json() == {"rows": []}
    assert opened == [], "the flag-off route opened a session"
    # Off, even a hidden project gives no rows and no 404: the route reads nothing.
    assert _verdicts(w, w.c, w.own).json() == {"rows": []}
    assert opened == []


# ── 3. Shadow, stale and ruled ──────────────────────────────────────────────


def test_r8_a_shadow_row_never_reaches_the_route(w: Any) -> None:
    p = w.p
    w.mode = "shadow"
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "A shadow verdict")
    _drain(p, p.org_a)
    (row,) = _rows(p, item)
    assert row[7] == "shadow"
    assert _rows_of(w, w.a, w.team_a) == []
    assert _rows_of(w, w.a, w.team_a, "include_shadow=true") == []
    assert _rows_of(w, w.a, None, "include_shadow=1") == []


def test_r8_a_stale_hash_and_a_ruled_item_are_absent(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    stale = _capture(w, w.a, w.team_a, "Words at the check")
    ruled = _capture(w, w.a, w.team_a, "An item that a member declines")
    snoozed = _capture(w, w.a, w.team_a, "An item that a member snoozes")
    _drain(p, p.org_a)
    assert set(_by_task(_rows_of(w, w.a, w.team_a))) == {stale, ruled, snoozed}
    _exec(p, "UPDATE pm_tasks SET title = 'Words after' WHERE id = CAST(:t AS uuid)", t=stale)
    declined = _call(p, w.a, "POST", f"/projects/intake/{ruled}/decline", {})
    assert declined.status_code == 200, declined.text
    later = _call(p, w.a, "POST", f"/projects/intake/{snoozed}/snooze",
                  {"until": "2999-01-01T00:00:00Z"})
    assert later.status_code == 200, later.text
    # Each row is still open in the table. The route hides all three.
    assert {r[6] for r in _rows(p)} == {"open"}
    assert _rows_of(w, w.a, w.team_a) == []
    # A snooze past due is back in the queue, and so is its verdict.
    _exec(p, "UPDATE pm_intake SET snoozed_until = now() - interval '1 minute' "
             "WHERE task_id = CAST(:t AS uuid)", t=snoozed)
    assert [r["task_id"] for r in _rows_of(w, w.a, w.team_a)] == [snoozed]


# ── 4. The guard and the write ──────────────────────────────────────────────


def test_r8_a_hidden_project_is_404(w: Any) -> None:
    assert _verdicts(w, w.c, w.own).status_code == 404
    assert _verdicts(w, w.c, {"id": "00000000-0000-0000-0000-000000000000"}).status_code == 404


def test_r8_a_get_writes_nothing(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "Read me twice")
    _drain(p, p.org_a)
    before = _q(p, "SELECT id, raised_at, surfaced_at, state FROM pm_alignment_findings")
    assert [r["task_id"] for r in _rows_of(w, w.a, w.team_a)] == [item]
    assert [r["task_id"] for r in _rows_of(w, w.a, w.team_a)] == [item]
    after = _q(p, "SELECT id, raised_at, surfaced_at, state FROM pm_alignment_findings")
    assert before == after and after[0][2] is None


def test_r8_the_batch_read_equals_the_single_read(w: Any) -> None:
    """One builder and one row rule: the batch gives each row that the single
    read gives, for each member."""
    import asyncio

    from acb_common.db import tenant_session
    from gateway.routes.projects import core

    from tests.unit.test_agent_runs_r8 import _session

    p = w.p
    w.script.candidates = [w.private_a]
    one = _capture(w, w.a, w.team_a, "One duplicate")
    _drain(p, p.org_a)
    w.script.candidates = []
    w.script.pick = "new"
    two = _capture(w, w.a, w.own, "One private")
    _drain(p, p.org_a)

    async def go(user: Any) -> tuple[list[Any], list[Any]]:
        async with _session(p), tenant_session(user.organization_id) as db:
            vis = await core.resolve_visibility(db, user)
            many = await triage.read_triage_findings(db, vis, [one, two, "not-a-uuid"])
            single = [await triage.read_triage_finding(db, vis, t) for t in (one, two)]
            return many, [f for f in single if f is not None]

    for user in (w.a, w.c):
        many, single = asyncio.run(go(user))
        assert sorted(many, key=lambda f: f.task_id) == sorted(single, key=lambda f: f.task_id)
    assert len(asyncio.run(go(w.a))[0]) == 2 and asyncio.run(go(w.c))[0] == []


# ── 5. The one-item filter (SF-5b, task 4385) ───────────────────────────────


def test_r8_the_task_id_filter_narrows_to_one_item(w: Any) -> None:
    """``task_id`` gives the verdict of that item alone. A bad id, an id that
    is not in the queue and a hidden id give no rows, never an error."""
    p = w.p
    w.script.pick = "new"
    one = _capture(w, w.a, w.team_a, "The first report")
    two = _capture(w, w.a, w.team_a, "The second report")
    private_item = _capture(w, w.a, w.own, "A private report")
    _drain(p, p.org_a)
    assert set(_by_task(_rows_of(w, w.a, w.team_a))) == {one, two}

    assert [r["task_id"] for r in _rows_of(w, w.a, None, f"task_id={one}")] == [one]
    assert [r["task_id"] for r in _rows_of(w, w.a, w.team_a, f"task_id={two}")] == [two]
    # The project scope still holds: the item is outside the project.
    assert _rows_of(w, w.a, w.team_a, f"task_id={private_item}") == []
    # A bad id and an id that is not in the queue give no rows.
    assert _rows_of(w, w.a, None, "task_id=not-a-uuid") == []
    assert _rows_of(w, w.a, None, "task_id=00000000-0000-0000-0000-000000000000") == []
    # A hidden subject gives no rows, the same answer as no verdict.
    assert _rows_of(w, w.c, None, f"task_id={private_item}") == []
    # The guard comes first: a hidden project is still a 404.
    assert _verdicts(w, w.c, w.own, f"task_id={private_item}").status_code == 404
    # The other org never sees the item.
    assert _rows_of(w, w.b, None, f"task_id={one}") == []


def test_r8_the_task_id_filter_keeps_the_flag_first(w: Any, monkeypatch: Any) -> None:
    """With the flag off, a filtered request opens no session either."""
    p = w.p
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "A filtered verdict behind the flag")
    _drain(p, p.org_a)
    opened: list[str] = []
    real = intake._tenant_session

    def spy() -> Any:
        opened.append("session")
        return real()

    monkeypatch.setattr(intake, "_tenant_session", spy)
    monkeypatch.setattr(get_settings(), "triage_verdict_orgs", "", raising=False)
    got = _verdicts(w, w.a, None, f"task_id={item}")
    assert got.status_code == 200 and got.json() == {"rows": [], "waiting": False}
    assert opened == []
    # The list read keeps its shape, for the Triage rail.
    assert _verdicts(w, w.a, None).json() == {"rows": []}


def _one(w: Any, user: Any, item: str, proj: dict | None = None) -> dict:
    got = _verdicts(w, user, proj, f"task_id={item}")
    assert got.status_code == 200, got.text
    return got.json()


def test_r8_waiting_is_true_only_for_a_pending_item_the_member_sees(w: Any) -> None:
    """``waiting``: True only for an item in the member's pending queue that
    has no verdict yet. Each other cause reads exactly alike: False."""
    p = w.p
    w.script.pick = "new"
    pending = _capture(w, w.a, w.team_a, "A report the job has not read")
    private_item = _capture(w, w.a, w.own, "A private report with no verdict")
    ruled = _capture(w, w.a, w.team_a, "A report that a member declines")
    snoozed = _capture(w, w.a, w.team_a, "A report that a member snoozes")
    # No drain yet: no item has a verdict.
    assert _one(w, w.a, pending) == {"rows": [], "waiting": True}
    assert _one(w, w.a, private_item) == {"rows": [], "waiting": True}
    assert _one(w, w.a, pending, w.team_a)["waiting"] is True
    # The project scope holds: the item is outside the project.
    assert _one(w, w.a, private_item, w.team_a) == {"rows": [], "waiting": False}
    # A hidden item, a foreign org, an absent id and a bad id read alike.
    closed = {"rows": [], "waiting": False}
    assert _one(w, w.c, private_item) == closed
    assert _one(w, w.b, pending) == closed
    assert _one(w, w.a, "00000000-0000-0000-0000-000000000000") == closed
    assert _one(w, w.a, "not-a-uuid") == closed
    # A ruled item and a snoozed item that is not due read alike.
    assert _call(p, w.a, "POST", f"/projects/intake/{ruled}/decline", {}).status_code == 200
    assert _call(p, w.a, "POST", f"/projects/intake/{snoozed}/snooze",
                 {"until": "2999-01-01T00:00:00Z"}).status_code == 200
    assert _one(w, w.a, ruled) == closed and _one(w, w.a, snoozed) == closed
    # With a verdict, the row comes back and the wait is over.
    _drain(p, p.org_a)
    got = _one(w, w.a, pending)
    assert [r["task_id"] for r in got["rows"]] == [pending] and got["waiting"] is False
