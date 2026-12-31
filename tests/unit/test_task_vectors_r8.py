"""R8 — task vectors against a real Postgres (WS-SF SF-1, task 4307).

Spec: ``project-docs/specs/software_factory.md`` §3.1.
Code: ``gateway/routes/projects/task_vectors.py``, migration ``pm_task_vectors``.

Every call goes through the real ``/projects`` router and the real job
worker, as the NOBYPASSRLS app role of the phase-4 rehearsal, with two orgs.
The embed door is a stub that gives a vector from the words of the text, so
an edit gives another vector. A hermetic fake agrees with any SQL, so only
this suite proves the done-when of §3.1:

1. Two orgs never see each other's rows.
2. A private task never matches for another member, and its owner and its
   assignee still match it.
3. An edit rewrites the vector: the md5 and the vector change.
4. A row closed more than 90 days ago is pruned, and a younger one stays.
5. With the flag off, nothing is written and the door gets no call.

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_task_vectors_r8.py -v -rs

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``task_vectors.nearest_sql``: drop the ``task_visibility_clause`` line.
  ``test_r8_a_private_task_never_matches_for_another_member`` goes red.
* M2. ``541_pm_task_vectors.sql``: drop ``FORCE ROW LEVEL SECURITY``.
  ``test_r8_force_rls_and_one_policy`` goes red.
* M3. ``task_vectors.decide``: return ``none`` in place of ``embed``.
  ``test_r8_an_edit_rewrites_the_vector`` goes red.
* M4. ``task_vectors._PRUNE_SQL``: drop the ``closed_at <`` test.
  ``test_r8_a_closed_row_older_than_90_days_is_pruned`` goes red.
* M5. ``task_vectors.jobs_enabled``: answer True with the flag off.
  ``test_r8_the_flag_off_writes_nothing`` goes red.
* M6. ``task_vectors.decide``: drop ``state.archived or``.
  ``test_r8_an_archived_bug_closes_and_is_pruned`` and
  ``test_r8_a_merged_source_is_not_returned_as_open`` go red.
* M7. ``task_vectors.run_job``: settle with no SQL on ``no_member``.
  ``test_r8_tasks_with_no_payer_never_starve_the_reconcile`` goes red.
* M8. ``task_vectors.nearest_sql``: drop the ``triage`` line.
  ``test_r8_a_triage_task_matches_only_when_asked`` goes red.
* M9. ``task_vectors.run_job``: count a 402 as a failure.
  ``test_r8_refusals_for_credits_never_park_a_task`` goes red.
* M10. ``task_vectors.run_job``: drop the ``cooling`` check.
  ``test_r8_one_refusal_answers_for_the_whole_batch`` goes red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.jobs import worker
from gateway.routes.projects import core, task_vectors
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _agent_board_r8
from tests.unit._agent_board_r8 import project, task
from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_agent_runs_r8 import _principal, _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
DIMS = 1536
DOMAIN = "sf1-r8.test"
A, C, D, E, B = (f"{n}@{DOMAIN}" for n in ("owner-a", "member-c", "admin-d", "assignee-e",
                                           "owner-b"))
TEXT = "Pump leaks at plant seven"


def word_vector(words: str) -> list[float]:
    """1.0 on the axis of each word, by md5, and 0.01 on the last axis."""
    vec = [0.0] * DIMS
    vec[-1] = 0.01
    for word in words.lower().split():
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % (DIMS - 1)] += 1.0
    return vec


_REAL_EMBED = task_vectors.embed_door.embed


class Door:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str], *, org: str | None = None, **_: Any) -> Any:
        self.calls.append(list(texts))
        return [word_vector(t) for t in texts]


# ── Seeds, as the superuser ──────────────────────────────────────────────────


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


def _member_of(p: Any, email: str, org: str) -> None:
    """An active member, in ``app_user`` and in the identity tables that
    ``my_day_loop.departed`` reads."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"e": email, "o": org})
        uid = c.execute(text(
            "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
            "ON CONFLICT (lower(email)) DO UPDATE SET updated_at = now() "
            "RETURNING id::text"), {"e": email}).scalar()
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_id, status, joined_at) "
            "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active', now()) "
            "ON CONFLICT (organization_id, user_id) DO NOTHING"), {"o": org, "u": uid})


def _type(p: Any, org: str, root: str, name: str) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_task_types (organization_id, project_id, name) "
            "VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :n) RETURNING id"),
            {"o": org, "p": root, "n": name}).scalar())


def _personal(p: Any, org: str, email: str) -> dict[str, Any]:
    node = project(p, org, email, grant=email)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_projects SET personal_owner = :e WHERE id = CAST(:i AS uuid)"),
                  {"e": email, "i": node["id"]})
    return node


def _migration() -> Path:
    found = [f for f in _MIGRATIONS.glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS pm_task_vectors" in f.read_text(encoding="utf-8")]
    assert len(found) == 1, [f.name for f in found]
    return found[0]


@pytest.fixture(scope="module")
def world(promoted):
    """Org A: a team project that the org sees, and a personal tree of A.
    Org B: a team project. Each root holds a Bug and a Feature type."""
    p = promoted
    _agent_board_r8._NUMBER[0] = max(_agent_board_r8._NUMBER[0], 2_000_000)
    ns = SimpleNamespace(p=p)
    for email in (A, C, D, E):
        _member_of(p, email, p.org_a)
    _member_of(p, B, p.org_b)
    ns.a = _principal(A, p.org_a)
    ns.c = _principal(C, p.org_a, unrestricted=False)
    ns.d = _principal(D, p.org_a)
    ns.e = _principal(E, p.org_a, unrestricted=False)
    ns.b = _principal(B, p.org_b)
    space_a = project(p, p.org_a, A, grant="org")
    ns.team_a = project(p, p.org_a, A, parent=space_a)
    ns.own = _personal(p, p.org_a, A)
    space_b = project(p, p.org_b, B, grant="org")
    ns.team_b = project(p, p.org_b, B, parent=space_b)
    ns.bug_a = _type(p, p.org_a, space_a["id"], "Bug")
    ns.feature_a = _type(p, p.org_a, space_a["id"], "Feature")
    ns.bug_own = _type(p, p.org_a, ns.own["id"], "bug")
    ns.ticket_b = _type(p, p.org_b, space_b["id"], "Ticket")
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The flag on for both orgs, the worker on with the task kind alone, a
    stub door, and no row or job left from the last test."""
    p = world.p
    settings = get_settings()
    monkeypatch.setattr(settings, "task_vectors_orgs", f"{p.org_a},{p.org_b}", raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(settings, "align_jobs_orgs", "", raising=False)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "prune_hooks", [])
    # An earlier test in the same process (a lifespan shutdown, a stop_job_worker
    # call) can leave the worker stop flag set. run_org then breaks before it
    # claims one job, so the drain writes no rows. Clear it, restore it after.
    was_stopping = worker._stopping.is_set()
    worker._stopping.clear()
    task_vectors.register_jobs()
    world.door = Door()
    monkeypatch.setattr(task_vectors.embed_door, "embed", world.door)

    def wipe() -> None:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": task_vectors.KIND})
            c.execute(text("DELETE FROM pm_task_vectors"))
            c.execute(text(
                "DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[]))"),
                {"ps": [world.team_a["id"], world.own["id"], world.team_b["id"]]})

    wipe()
    yield world
    wipe()
    if was_stopping:
        worker._stopping.set()


# ── Calls ────────────────────────────────────────────────────────────────────


def _call(p: Any, user: Any, method: str, path: str, body: dict | None = None) -> Any:
    async def go() -> Any:
        async with _session(p) as call:
            return await call(user, method, path, body)
    return asyncio.run(go())


def _create(w: Any, user: Any, proj: dict, title: str, *, type_id: str,
            description: str | None = None) -> str:
    made = _call(w.p, user, "POST", "/projects/tasks", {
        "title": title, "description": description, "project_id": proj["id"],
        "type_id": type_id})
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def _drain(p: Any, org: str) -> Any:
    async def go() -> Any:
        async with _session(p):
            return await worker.run_org(org, datetime.now(UTC) + timedelta(minutes=1))
    return asyncio.run(go())


def _enqueue(p: Any, org: str, tid: str) -> None:
    row = SimpleNamespace(title=str(tid), description=None, status_id=None, type_id=None)

    async def go() -> None:
        async with _session(p), tenant_session(org) as db:
            assert await task_vectors.enqueue_embed(db, tid, org, row=row) is not None
    asyncio.run(go())


def _prune(p: Any, org: str) -> None:
    async def go() -> None:
        async with _session(p), tenant_session(org) as db:
            await task_vectors.prune_hook(db, date.today())
    asyncio.run(go())


def _hits(p: Any, user: Any, words: str, *, include_triage: bool = False) -> list[Any]:
    async def go() -> list[Any]:
        async with _session(p), tenant_session(user.organization_id) as db:
            vis = await core.resolve_visibility(db, user)
            return await task_vectors.nearest(db, vis, word_vector(words), limit=20,
                                              include_triage=include_triage)
    return asyncio.run(go())


def _nearest(p: Any, user: Any, words: str, *, include_triage: bool = False) -> list[str]:
    return [h.task_id for h in _hits(p, user, words, include_triage=include_triage)]


def _rows(p: Any) -> dict[str, Any]:
    return {r[0]: r for r in _q(
        p, "SELECT task_id::text, organization_id::text, content_md5, embedding::text, "
           "closed_at, failures FROM pm_task_vectors")}


def _jobs(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT id, state FROM jobs WHERE kind = :k AND organization_id = "
                 "CAST(:o AS uuid)", k=task_vectors.KIND, o=org)


def _md5(text_: str) -> str:
    return hashlib.md5(text_.encode("utf-8")).hexdigest()


def _vec_text(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:g}" for x in vec) + "]"


# ── 0. The table ─────────────────────────────────────────────────────────────


def test_r8_the_suite_runs_as_a_role_that_cannot_bypass_rls(w: Any) -> None:
    async def go() -> Any:
        async with _session(w.p), tenant_session(w.p.org_a) as db:
            return (await db.execute(text(
                "SELECT rolbypassrls, rolsuper FROM pg_roles "
                "WHERE rolname = current_user"))).fetchone()

    bypass, superuser = asyncio.run(go())
    assert bypass is False and superuser is False


def test_r8_the_columns_the_key_and_the_cascade(w: Any) -> None:
    cols = dict(_q(w.p, "SELECT column_name, is_nullable FROM information_schema.columns "
                        "WHERE table_name = 'pm_task_vectors'"))
    assert set(cols) == {"task_id", "organization_id", "content_md5", "embedding",
                         "embedded_at", "failures", "closed_at"}
    assert cols["task_id"] == cols["organization_id"] == cols["content_md5"] == "NO"
    pk = _q(w.p, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = "
                 "to_regclass('public.pm_task_vectors') AND contype = 'p'")
    assert pk == [("PRIMARY KEY (task_id)",)]
    fks = {r[0]: r[1] for r in _q(
        w.p, "SELECT confrelid::regclass::text, confdeltype FROM pg_constraint "
             "WHERE conrelid = to_regclass('public.pm_task_vectors') AND contype = 'f'")}
    assert fks == {"organization": "c", "pm_tasks": "c"}
    hnsw = [r[0] for r in _q(w.p, "SELECT indexdef FROM pg_indexes "
                                  "WHERE tablename = 'pm_task_vectors'") if "hnsw" in r[0]]
    assert len(hnsw) == 1 and "WHERE (embedding IS NOT NULL)" in hnsw[0]


def test_r8_force_rls_and_one_policy(w: Any) -> None:
    """Strip the RLS, replay the migration alone, and read it back."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("DROP POLICY IF EXISTS pm_task_vectors_tenant_isolation "
                       "ON pm_task_vectors"))
        c.execute(text("ALTER TABLE pm_task_vectors NO FORCE ROW LEVEL SECURITY"))
        c.execute(text("ALTER TABLE pm_task_vectors DISABLE ROW LEVEL SECURITY"))
    with w.p.admin_engine.begin() as c:
        _exec_file(c, str(_migration()))
    with w.p.admin_engine.begin() as c:
        _exec_file(c, str(_migration()))  # a replay changes nothing
    assert _q(w.p, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                   "WHERE oid = to_regclass('public.pm_task_vectors')") == [(True, True)]
    assert _q(w.p, "SELECT qual IS NOT NULL, with_check IS NOT NULL FROM pg_policies "
                   "WHERE policyname <> 'r8_owner_parity' AND tablename = 'pm_task_vectors'") == [(True, True)]


def test_r8_a_row_cannot_name_a_task_of_another_org(w: Any) -> None:
    """R5, SF-1. The key and the org of a row must agree. The admin engine
    bypasses RLS, so only the trigger of 541 can refuse the pair. A mutation
    that drops the trigger turns this red (the fence of the pm_* keys too)."""
    p = w.p
    ta = _create(w, w.a, w.team_a, TEXT, type_id=w.bug_a)
    with pytest.raises(DBAPIError) as caught:
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5) "
                "VALUES (CAST(:t AS uuid), CAST(:o AS uuid), 'x')"),
                {"t": ta, "o": p.org_b})
    assert "not a task of this organization" in str(caught.value)
    with p.admin_engine.begin() as c:  # the same task and its own org is fine
        c.execute(text(
            "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5) "
            "VALUES (CAST(:t AS uuid), CAST(:o AS uuid), 'x') "
            "ON CONFLICT (task_id) DO NOTHING"), {"t": ta, "o": p.org_a})


# ── 1. Two orgs ──────────────────────────────────────────────────────────────


def test_r8_two_orgs_never_see_each_other(w: Any) -> None:
    p = w.p
    ta = _create(w, w.a, w.team_a, TEXT, type_id=w.bug_a)
    tb = _create(w, w.b, w.team_b, TEXT, type_id=w.ticket_b)
    _drain(p, p.org_a)
    _drain(p, p.org_b)
    rows = _rows(p)
    assert rows[ta][1] == p.org_a and rows[tb][1] == p.org_b

    assert _nearest(p, w.a, TEXT) == [ta]
    assert _nearest(p, w.b, TEXT) == [tb]

    async def go() -> tuple[int, str]:
        async with _session(p):
            async with tenant_session(p.org_b) as db:
                seen = (await db.execute(text(
                    "SELECT count(*) FROM pm_task_vectors"))).scalar_one()
            try:
                async with tenant_session(p.org_b) as db:
                    await db.execute(text(
                        "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5) "
                        "VALUES (CAST(:t AS uuid), CAST(:o AS uuid), 'x')"),
                        {"t": ta, "o": p.org_a})
            except DBAPIError as exc:
                return seen, type(exc.orig).__name__
        return seen, "inserted"

    seen, refused = asyncio.run(go())
    assert seen == 1, "org B reads its own row only"
    assert refused != "inserted", "WITH CHECK refuses a row of another org"


# ── 2. A private task ────────────────────────────────────────────────────────


def test_r8_a_private_task_never_matches_for_another_member(w: Any) -> None:
    p = w.p
    team = _create(w, w.a, w.team_a, TEXT, type_id=w.bug_a)
    private = task(p, p.org_a, A, w.own, assignee=E, title=TEXT)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET type_id = CAST(:y AS uuid) "
                       "WHERE id = CAST(:t AS uuid)"), {"y": w.bug_own, "t": private})
    _enqueue(p, p.org_a, private)
    _drain(p, p.org_a)
    assert set(_rows(p)) == {team, private}, "both tasks have a vector"

    assert _nearest(p, w.c, TEXT) == [team], "a member with a grant"
    assert _nearest(p, w.d, TEXT) == [team], "an admin with data:org:read"
    assert sorted(_nearest(p, w.a, TEXT)) == sorted([team, private]), "the owner"
    assert sorted(_nearest(p, w.e, TEXT)) == sorted([team, private]), "the assignee"
    assert _nearest(p, w.b, TEXT) == [], "another org"


# ── 3. An edit ───────────────────────────────────────────────────────────────


def test_r8_an_edit_rewrites_the_vector(w: Any) -> None:
    p = w.p
    tid = _create(w, w.a, w.team_a, "Pump leaks", type_id=w.bug_a, description="at plant 7")
    assert len(_jobs(p, p.org_a)) == 1
    _drain(p, p.org_a)
    first = _rows(p)[tid]
    assert first[2] == _md5("Pump leaks\nat plant 7")
    assert first[3] == _vec_text(word_vector("Pump leaks\nat plant 7"))

    edited = _call(p, w.a, "PATCH", f"/projects/tasks/{tid}", {"title": "Valve sticks"})
    assert edited.status_code == 200, edited.text
    _drain(p, p.org_a)
    second = _rows(p)[tid]
    assert second[2] == _md5("Valve sticks\nat plant 7") != first[2]
    assert second[3] == _vec_text(word_vector("Valve sticks\nat plant 7")) != first[3]
    assert w.door.calls == [["Pump leaks\nat plant 7"], ["Valve sticks\nat plant 7"]]

    # An edit of no watched field enqueues nothing, and a job of the same
    # text makes no door call.
    due = _call(p, w.a, "PATCH", f"/projects/tasks/{tid}",
                {"due_at": "2099-01-02T10:00:00+00:00"})
    assert due.status_code == 200
    _enqueue(p, p.org_a, tid)
    _drain(p, p.org_a)
    assert len(w.door.calls) == 2


def test_r8_a_type_change_away_drops_the_row(w: Any) -> None:
    p = w.p
    tid = _create(w, w.a, w.team_a, TEXT, type_id=w.bug_a)
    _drain(p, p.org_a)
    assert tid in _rows(p)
    moved = _call(p, w.a, "PATCH", f"/projects/tasks/{tid}", {"type_id": w.feature_a})
    assert moved.status_code == 200, moved.text
    _drain(p, p.org_a)
    assert tid not in _rows(p)


# ── 4. Close and prune ───────────────────────────────────────────────────────


def test_r8_a_closed_row_older_than_90_days_is_pruned(w: Any) -> None:
    p = w.p
    old = _create(w, w.a, w.team_a, "Old report", type_id=w.bug_a)
    young = _create(w, w.a, w.team_a, "Young report", type_id=w.bug_a)
    open_ = _create(w, w.a, w.team_a, "Open report", type_id=w.bug_a)
    _drain(p, p.org_a)
    for tid in (old, young):
        done = _call(p, w.a, "PATCH", f"/projects/tasks/{tid}",
                     {"status_id": w.team_a["lanes"]["done"]})
        assert done.status_code == 200, done.text
    _drain(p, p.org_a)
    rows = _rows(p)
    assert rows[old][4] is not None and rows[young][4] is not None, "closing marks the row"
    assert rows[open_][4] is None
    assert len(w.door.calls) == 3, "a close makes no door call"
    # A closed task still matches inside its 90 days.
    assert old in _nearest(p, w.a, "Old report")

    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_task_vectors SET closed_at = now() - interval '91 days' "
                       "WHERE task_id = CAST(:t AS uuid)"), {"t": old})
        c.execute(text("UPDATE pm_task_vectors SET closed_at = now() - interval '89 days' "
                       "WHERE task_id = CAST(:t AS uuid)"), {"t": young})
    _prune(p, p.org_a)
    assert set(_rows(p)) == {young, open_}


def test_r8_the_reconcile_catches_a_task_that_no_hook_saw(w: Any) -> None:
    p = w.p
    tid = task(p, p.org_a, A, w.team_a, title="Seeded with no job")
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET type_id = CAST(:y AS uuid) "
                       "WHERE id = CAST(:t AS uuid)"), {"y": w.bug_a, "t": tid})
    assert _jobs(p, p.org_a) == []
    _prune(p, p.org_a)
    assert len(_jobs(p, p.org_a)) == 1
    _drain(p, p.org_a)
    assert _rows(p)[tid][2] == _md5("Seeded with no job\n")


@pytest.fixture
def no_pause() -> Any:
    """The end of the 15 minutes after a refusal: the table is empty again."""
    from acb_llm import decide_policy

    table = decide_policy.ISOLATED_UNTIL[decide_policy.EMBED_JOBS_AREA]
    table.clear()
    yield table.clear
    table.clear()


def _console(monkeypatch: Any) -> SimpleNamespace:
    """The REAL embed door over a fake Router, so the status takes its real way."""
    from acb_auth import console_resolve

    fake = SimpleNamespace(status=402, calls=0)

    async def answer(payload: dict[str, Any], **_: Any) -> tuple[int, dict[str, Any]]:
        fake.calls += 1
        if fake.status != 200:
            return fake.status, {"detail": "refused"}
        return 200, {"data": [{"index": i, "embedding": word_vector(t)}
                              for i, t in enumerate(payload["input"])]}

    monkeypatch.setattr(console_resolve, "embeddings_on_console", answer)
    monkeypatch.setattr(task_vectors.embed_door, "embed", _REAL_EMBED)
    return fake


def test_r8_refusals_for_credits_never_park_a_task(
    w: Any, monkeypatch: Any, no_pause: Any,
) -> None:
    """Task 7289: 5 refusals, then a top-up. The daily pass makes the vector."""
    p = w.p
    fake = _console(monkeypatch)
    tid = _create(w, w.a, w.team_a, "Pump leaks", type_id=w.bug_a)
    _drain(p, p.org_a)
    for _day in range(4):
        no_pause()
        _prune(p, p.org_a)
        _drain(p, p.org_a)
    assert fake.calls == 5, "one call for each daily pass"
    assert tid not in _rows(p)
    no_pause()
    fake.status = 200
    _prune(p, p.org_a)
    _drain(p, p.org_a)
    row = _rows(p)[tid]
    assert row[3] == _vec_text(word_vector("Pump leaks\n")) and row[5] == 0


def test_r8_one_refusal_answers_for_the_whole_batch(
    w: Any, monkeypatch: Any, no_pause: Any,
) -> None:
    """The daily pass can enqueue 500 tasks. An org with no credits sends one
    call, and each task gets its vector after the top-up."""
    p = w.p
    fake = _console(monkeypatch)
    tids = {_create(w, w.a, w.team_a, f"Pump {n} leaks", type_id=w.bug_a) for n in range(6)}
    _drain(p, p.org_a)
    assert fake.calls == 1 and not tids & set(_rows(p))
    no_pause()
    fake.status = 200
    _prune(p, p.org_a)
    _drain(p, p.org_a)
    rows = _rows(p)
    assert fake.calls == 7 and all(rows[t][3] and rows[t][5] == 0 for t in tids)


def test_r8_tasks_that_wait_for_credits_keep_no_other_work_out(
    w: Any, monkeypatch: Any, no_pause: Any,
) -> None:
    """The limit of the daily pass is full of tasks that wait for credits. The
    close of a task and the clear of an outdated vector still go first."""
    p = w.p
    fake = _console(monkeypatch)
    fake.status = 200
    tids = sorted(_create(w, w.a, w.team_a, f"Fan {n} stops", type_id=w.bug_a) for n in range(6))
    _drain(p, p.org_a)
    # The ids are random. The two tasks take the middle ids, so an order by the
    # id alone, up or down, never puts them first.
    shut, edited = tids[2:4]
    waiting = tids[:2] + tids[4:]
    fake.status = 402
    with p.admin_engine.begin() as c:
        gone = c.execute(
            text("DELETE FROM pm_task_vectors WHERE task_id::text = ANY(:t)"), {"t": waiting})
        assert gone.rowcount == 4
    # Two edits that no hook saw, as a bulk edit or an import makes them.
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"),
                  {"t": shut})
        c.execute(text("UPDATE pm_tasks SET title = 'Valve sticks' WHERE id = CAST(:t AS uuid)"),
                  {"t": edited})
    monkeypatch.setattr(task_vectors, "RECONCILE_LIMIT", 2)
    _prune(p, p.org_a)
    _drain(p, p.org_a)
    rows = _rows(p)
    assert rows[shut][4] is not None and rows[edited][3] is None


def test_r8_three_other_refusals_still_park_the_task(
    w: Any, monkeypatch: Any, no_pause: Any,
) -> None:
    p = w.p
    fake = _console(monkeypatch)
    fake.status = 503
    tid = _create(w, w.a, w.team_a, "Pump leaks", type_id=w.bug_a)
    _drain(p, p.org_a)
    for _day in range(4):
        _prune(p, p.org_a)
        _drain(p, p.org_a)
    assert fake.calls == 3 and _rows(p)[tid][5] == 3


def test_r8_a_refusal_for_credits_clears_only_an_outdated_vector(
    w: Any, monkeypatch: Any, no_pause: Any,
) -> None:
    """The search must not serve the old words of an edited task. A task with
    the same text keeps its vector."""
    p = w.p
    fake = _console(monkeypatch)
    fake.status = 200
    tid = _create(w, w.a, w.team_a, "Pump leaks", type_id=w.bug_a)
    _drain(p, p.org_a)
    other = _create(w, w.a, w.team_a, "Belt slips", type_id=w.bug_a)
    _drain(p, p.org_a)
    before = _rows(p)
    fake.status = 402
    assert _call(p, w.a, "PATCH", f"/projects/tasks/{tid}",
                 {"title": "Valve sticks"}).status_code == 200
    _drain(p, p.org_a)
    row = _rows(p)[tid]
    assert row[3] is None and row[5] == 0 and row[2] == before[tid][2]
    # The statement itself keeps the vector of a task with the same text.
    with p.admin_engine.begin() as c:
        done = c.execute(text(task_vectors._OUTDATED_SQL), {
            "task_id": other, "o": p.org_a, "md5": before[other][2]})
        assert done.rowcount == 0
    assert _rows(p)[other] == before[other]
    no_pause()
    fake.status = 200
    _prune(p, p.org_a)
    _drain(p, p.org_a)
    assert _rows(p)[tid][2] == _md5("Valve sticks\n")


# ── 5. The flag off ──────────────────────────────────────────────────────────


def test_r8_the_flag_off_writes_nothing(w: Any, monkeypatch: Any) -> None:
    p = w.p
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", "", raising=False)
    tid = _create(w, w.a, w.team_a, TEXT, type_id=w.bug_a)
    edited = _call(p, w.a, "PATCH", f"/projects/tasks/{tid}", {"title": "Other"})
    assert edited.status_code == 200
    _prune(p, p.org_a)
    _drain(p, p.org_a)
    assert _jobs(p, p.org_a) == []
    assert _rows(p) == {}
    assert w.door.calls == []


def test_r8_a_failed_enqueue_leaves_the_write_intact(w: Any, monkeypatch: Any) -> None:
    """A real Postgres error inside the savepoint of the enqueue."""
    p = w.p

    async def broken(db: Any, *args: Any, **kwargs: Any) -> Any:
        await db.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(task_vectors.queue, "enqueue", broken)
    tid = _create(w, w.a, w.team_a, f"Kept {uuid.uuid4().hex}", type_id=w.bug_a)
    edited = _call(p, w.a, "PATCH", f"/projects/tasks/{tid}", {"title": "Second title"})
    assert edited.status_code == 200, edited.text
    assert _q(p, "SELECT title FROM pm_tasks WHERE id = CAST(:t AS uuid)",
              t=tid) == [("Second title",)]
    assert _jobs(p, p.org_a) == []


# ── 6. Fix round 1: archive, merge, starvation, triage ──────────────────────


def _seed(p: Any, tid: str, proj: dict, title: str, created_by: str, type_id: str,
          status_id: str | None = None) -> str:
    _agent_board_r8._NUMBER[0] += 1
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
            "task_number, status_id, type_id, title, created_by) VALUES (CAST(:id AS uuid), "
            "CAST(:o AS uuid), :p, :r, :n, CAST(:s AS uuid), CAST(:y AS uuid), :t, :e)"),
            {"id": tid, "o": p.org_a, "p": proj["id"], "r": proj["root"],
             "n": _agent_board_r8._NUMBER[0], "s": status_id or proj["lanes"]["todo"],
             "y": type_id, "t": title, "e": created_by})
    return tid


def test_r8_an_archived_bug_closes_and_is_pruned(w: Any) -> None:
    p = w.p
    tid = _create(w, w.a, w.team_a, "Shelved report", type_id=w.bug_a)
    _drain(p, p.org_a)
    assert _rows(p)[tid][4] is None
    shelved = _call(p, w.a, "POST", f"/projects/tasks/{tid}/archive")
    assert shelved.status_code == 200, shelved.text
    _drain(p, p.org_a)
    archived_at = _q(p, "SELECT archived_at FROM pm_tasks WHERE id = CAST(:t AS uuid)",
                     t=tid)[0][0]
    assert _rows(p)[tid][4] == archived_at, "the 90 days start at the archive"
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_task_vectors SET closed_at = now() - interval '91 days' "
                       "WHERE task_id = CAST(:t AS uuid)"), {"t": tid})
    _prune(p, p.org_a)
    assert tid not in _rows(p)


def test_r8_a_merged_source_is_not_returned_as_open(w: Any) -> None:
    p = w.p
    source = _create(w, w.a, w.team_a, "Duplicate pump report", type_id=w.bug_a)
    target = _create(w, w.a, w.team_a, "Pump report", type_id=w.bug_a)
    _drain(p, p.org_a)
    merged = _call(p, w.a, "POST", f"/projects/tasks/{target}/merge", {"sources": [source]})
    assert merged.status_code == 200, merged.text
    _drain(p, p.org_a)
    hits = {h.task_id: h.closed for h in _hits(p, w.a, "Duplicate pump report")}
    assert hits.get(target) is False
    assert hits.get(source, True) is True, "the merged stub is never an open match"


def test_r8_unarchive_reopens_the_row(w: Any) -> None:
    p = w.p
    tid = _create(w, w.a, w.team_a, "Back from the shelf", type_id=w.bug_a)
    _drain(p, p.org_a)
    assert _call(p, w.a, "POST", f"/projects/tasks/{tid}/archive").status_code == 200
    _drain(p, p.org_a)
    assert _rows(p)[tid][4] is not None
    back = _call(p, w.a, "POST", f"/projects/tasks/{tid}/unarchive")
    assert back.status_code == 200, back.text
    _drain(p, p.org_a)
    assert _rows(p)[tid][4] is None
    assert {h.task_id: h.closed for h in _hits(p, w.a, "Back from the shelf")}[tid] is False
    assert len(w.door.calls) == 1, "the text did not change, so no new door call"


def test_r8_tasks_with_no_payer_never_starve_the_reconcile(w: Any, monkeypatch: Any) -> None:
    """More no-payer tasks than the batch, with lower ids than a task that
    has a payer. The reconcile still reaches the task with the payer."""
    p = w.p
    monkeypatch.setattr(task_vectors, "RECONCILE_LIMIT", 2)
    gone = f"left-long-ago@{DOMAIN}"
    for n in (1, 2, 3):
        _seed(p, f"00000000-0000-4000-8000-00000000000{n}", w.team_a, f"Orphan {n}",
              gone, w.bug_a)
    paid = _seed(p, "ffffffff-ffff-4fff-8fff-ffffffffffff", w.team_a, "Paid report", A,
                 w.bug_a)
    for _ in range(2):
        _prune(p, p.org_a)
        _drain(p, p.org_a)
    rows = _rows(p)
    assert rows[paid][3] is not None, "the task with a payer has its vector"
    orphans = [r for t, r in rows.items() if t.startswith("00000000")]
    assert len(orphans) == 3
    assert all(r[3] is None and r[5] == task_vectors.MAX_FAILURES for r in orphans)
    assert w.door.calls == [["Paid report"]]


def test_r8_a_triage_task_matches_only_when_asked(w: Any) -> None:
    p = w.p
    with p.admin_engine.begin() as c:
        triage = str(c.execute(text(
            "INSERT INTO pm_task_statuses (organization_id, project_id, name, category, "
            "position) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :n, 'triage', 1) "
            "RETURNING id"),
            {"o": p.org_a, "p": w.team_a["root"], "n": f"Triage {uuid.uuid4().hex[:6]}"}
        ).scalar())
    tid = _seed(p, str(uuid.uuid4()), w.team_a, "Parked pump report", A, w.bug_a,
                status_id=triage)
    _enqueue(p, p.org_a, tid)
    _drain(p, p.org_a)
    assert tid in _rows(p)
    assert tid not in _nearest(p, w.a, "Parked pump report")
    assert tid in _nearest(p, w.a, "Parked pump report", include_triage=True)
