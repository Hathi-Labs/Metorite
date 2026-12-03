"""R8 — the reads of the SF-3 triage verdict against a real Postgres (task 4309).

Spec: ``project-docs/specs/software_factory.md`` §3.3.
Code: ``apps/services/gateway/gateway/align/verdict.py``.

Each read runs as the NOBYPASSRLS app role of the phase-4 rehearsal, with two
orgs, inside ``tenant_session``. The rows are seeds of the RLS-bypassing
admin. Visibility comes from the real ``core.resolve_visibility_for``. A
hermetic fake agrees with any SQL, so only this suite proves:

1. Org B's projects and epics never appear for a member of org A.
2. A personal project, and an epic in it, never appear for another member.
   The owner still sees them. An assignee still opens the task.
3. The ``Rung N`` tag of an epic gives its rung. No such tag gives None.
4. A done epic and an archived epic are not offered.
5. A candidate that the member cannot open is dropped, and its title never
   reaches the model request.
6. ``triage_verdict`` runs end to end with a scripted ``ask``. It runs SF-2
   as the member of the item. A payer who sees more does not widen it.
7. The same run on the REAL SF-2, with no fake finder: real rows reach the
   request. Only ``embed_door.embed`` is a stub.

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_triage_verdict_r8.py -v -rs

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``verdict.visible_open_epics``: put ``"TRUE"`` in place of
  ``task_visibility_clause(vis)``. ``test_r8_a_personal_tree_stays_with_its_owner``
  and ``test_r8_a_hidden_candidate_never_reaches_the_model`` go red. The two
  orgs still never meet, because FORCE RLS holds the tenant below the clause.
* M2. ``verdict.visible_candidates``: the same change. Those two tests and
  ``test_r8_an_exact_key_the_member_cannot_open_is_dropped`` go red.
* M3. ``verdict.visible_candidates``: keep ``c`` in place of
  ``replace(c, project="")``.
  ``test_r8_an_assignee_only_candidate_keeps_no_project_name`` goes red.
* M4. ``verdict.Candidate.of``: read ``project`` with ``str()`` and loop over
  ``reporters``. ``test_r8_real_sf2_rows_reach_the_model`` goes red.
* M5. ``verdict.triage_verdict``: pass ``vector=None`` to the finder. The same
  test goes red.
* M6. ``verdict.triage_verdict``: ask the finder for ``limit`` rows for an item
  with a task. The same test goes red.
* M7. ``verdict.triage_verdict``: drop the probe (SF-3d, task 4583). The same
  test goes red, because the exact-key run grows the calls of the embed door.

On 2026-11-30, M4 to M6 turned tests of ``test_triage_verdict.py`` red. Nobody
had run this suite with them on a database, because no scratch set was free.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from acb_common._log import get_run_context
from acb_common.db import bind_tenant, tenant_session
from acb_llm import BooleanAnswer, ChoiceAnswer, Decision
from gateway.align import verdict as v
from gateway.routes.projects import core, similar
from sqlalchemy import text

from tests.unit import _agent_board_r8
from tests.unit._agent_board_r8 import project, task
from tests.unit.test_agent_runs_r8 import _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_similar_tasks_r8 import _exec, _intake, _vector
from tests.unit.test_task_vectors_r8 import Door, _type

pytestmark = _DB_GATE

DOMAIN = "sf3-r8.test"
A, C, E, B = (f"{n}@{DOMAIN}" for n in ("owner-a", "member-c", "assignee-e", "owner-b"))


# ── Seeds, as the superuser ──────────────────────────────────────────────────


def _member_of(p: Any, email: str, org: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"e": email, "o": org})


def _epic_type(p: Any, org: str, root: str) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_task_types (organization_id, project_id, name, is_epic) "
            "VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'Epic', true) RETURNING id"),
            {"o": org, "p": root}).scalar())


def _personal(p: Any, org: str, email: str) -> dict[str, Any]:
    node = project(p, org, email, grant=email)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_projects SET personal_owner = :e WHERE id = CAST(:i AS uuid)"),
                  {"e": email, "i": node["id"]})
    return node


def _epic(p: Any, org: str, email: str, proj: dict[str, Any], type_id: str, title: str, *,
          tags: list[str] | None = None, category: str = "todo",
          archived: bool = False) -> str:
    tid = task(p, org, email, proj, category=category, title=title)
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_tasks SET type_id = CAST(:ty AS uuid), tags = CAST(:tags AS text[]), "
            "archived_at = CASE WHEN :arch THEN now() END WHERE id = CAST(:id AS uuid)"),
            {"ty": type_id, "tags": tags or [], "arch": archived, "id": tid})
    return tid


@pytest.fixture(scope="module")
def w(promoted):
    """Org A: a team project that the org sees, and a personal tree of A.
    Org B: a team project. Each holds epics. A and C and E are restricted."""
    p = promoted
    _agent_board_r8._NUMBER[0] = max(_agent_board_r8._NUMBER[0], 3_000_000)
    ns = SimpleNamespace(p=p)
    for email in (A, C, E):
        _member_of(p, email, p.org_a)
    _member_of(p, B, p.org_b)
    space_a = project(p, p.org_a, A, grant="org")
    ns.team_a = project(p, p.org_a, A, parent=space_a)
    ns.own = _personal(p, p.org_a, A)
    space_b = project(p, p.org_b, B, grant="org")
    ns.team_b = project(p, p.org_b, B, parent=space_b)
    ns.space_a, ns.space_b = space_a, space_b
    ty_a = _epic_type(p, p.org_a, space_a["id"])
    ty_own = _epic_type(p, p.org_a, ns.own["id"])
    ty_b = _epic_type(p, p.org_b, space_b["id"])
    ns.epic_rung = _epic(p, p.org_a, A, ns.team_a, ty_a, "Sign-in epic", tags=["Rung 2", "x"])
    ns.epic_plain = _epic(p, p.org_a, A, ns.team_a, ty_a, "Plain epic", tags=["later"])
    ns.epic_done = _epic(p, p.org_a, A, ns.team_a, ty_a, "Done epic", tags=["Rung 1"],
                         category="done")
    ns.epic_archived = _epic(p, p.org_a, A, ns.team_a, ty_a, "Archived epic", archived=True)
    ns.epic_own = _epic(p, p.org_a, A, ns.own, ty_own, "Private epic", tags=["Rung 1"])
    ns.epic_b = _epic(p, p.org_b, B, ns.team_b, ty_b, "Other org epic", tags=["Rung 0"])
    ns.t_team = task(p, p.org_a, A, ns.team_a, title="Login spinner never stops")
    ns.t_own = task(p, p.org_a, A, ns.own, assignee=E, title="SECRET private bug of A")
    ns.t_b = task(p, p.org_b, B, ns.team_b, title="SECRET bug of org B")
    ns.item = task(p, p.org_a, C, ns.team_a, title="The intake item")
    return ns


# ── Calls, as the app role ──────────────────────────────────────────────────


def _as(p: Any, org: str, fn: Any) -> Any:
    async def go() -> Any:
        async with _session(p), tenant_session(org) as db:
            return await fn(db)
    return asyncio.run(go())


def _reads(w: Any, org: str, email: str, cands: list[str] | None = None,
           default: str | None = None) -> SimpleNamespace:
    async def fn(db: Any) -> SimpleNamespace:
        vis = await core.resolve_visibility_for(db, email)
        found = [v.Candidate(t, 1, "t", "p", "s", match="similar") for t in cands or []]
        return SimpleNamespace(
            projects=await v.visible_projects(db, vis, default),
            epics={e.id: e for e in await v.visible_open_epics(db, vis)},
            kept=[c.task_id for c in await v.visible_candidates(db, vis, found)])
    return _as(w.p, org, fn)


def _ids(*nodes: dict[str, Any]) -> set[str]:
    return {n["id"] for n in nodes}


def test_r8_the_suite_runs_as_a_role_that_cannot_bypass_rls(w: Any) -> None:
    async def fn(db: Any) -> Any:
        return (await db.execute(text(
            "SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = current_user"))
        ).fetchone()
    bypass, superuser = _as(w.p, w.p.org_a, fn)
    assert bypass is False and superuser is False


def test_r8_two_orgs_never_meet(w: Any) -> None:
    got = _reads(w, w.p.org_a, C, [w.t_team, w.t_b])
    assert not set(got.projects) & _ids(w.space_b, w.team_b)
    assert w.epic_b not in got.epics
    assert got.kept == [w.t_team]
    other = _reads(w, w.p.org_b, B, [w.t_team, w.t_b])
    assert set(other.projects) == _ids(w.space_b, w.team_b)
    assert set(other.epics) == {w.epic_b}
    assert other.kept == [w.t_b]


def test_r8_a_personal_tree_stays_with_its_owner(w: Any) -> None:
    c = _reads(w, w.p.org_a, C, [w.t_own])
    assert set(c.projects) == _ids(w.space_a, w.team_a)
    assert w.epic_own not in c.epics and c.kept == []
    a = _reads(w, w.p.org_a, A, [w.t_own])
    assert w.own["id"] in a.projects and w.epic_own in a.epics and a.kept == [w.t_own]
    e = _reads(w, w.p.org_a, E, [w.t_own])
    assert w.own["id"] not in e.projects and w.epic_own not in e.epics
    assert e.kept == [w.t_own]  # the assignee arm still opens the task


def test_r8_an_assignee_only_candidate_keeps_no_project_name(w: Any) -> None:
    """E opens ``t_own`` as its assignee, but cannot see the personal project."""
    async def fn(db: Any) -> Any:
        vis = await core.resolve_visibility_for(db, E)
        found = [v.Candidate(w.t_own, 1, "Assigned pump task", "SECRET PROJECT NAME", "todo",
                             match="similar"),
                 v.Candidate(w.t_team, 2, "Team task", "Team board", "todo", match="similar")]
        return await v.visible_candidates(db, vis, found)
    kept = _as(w.p, w.p.org_a, fn)
    assert [(c.task_id, c.project) for c in kept] == [(w.t_own, ""), (w.t_team, "Team board")]
    text_ = json.dumps(v.build_request("x", kept, {}, []).state)
    assert "Assigned pump task" in text_ and "SECRET PROJECT NAME" not in text_


def test_r8_the_rung_tag_gives_the_rung(w: Any) -> None:
    epics = _reads(w, w.p.org_a, A).epics
    assert epics[w.epic_rung].rung == 2 and epics[w.epic_rung].title == "Sign-in epic"
    assert epics[w.epic_plain].rung is None
    assert epics[w.epic_own].rung == 1


def test_r8_a_done_or_archived_epic_is_not_offered(w: Any) -> None:
    epics = _reads(w, w.p.org_a, A).epics
    assert w.epic_done not in epics and w.epic_archived not in epics
    assert set(epics) == {w.epic_rung, w.epic_plain, w.epic_own}


def test_r8_a_visible_default_project_comes_first(w: Any) -> None:
    got = _reads(w, w.p.org_a, C, default=w.team_a["id"])
    assert next(iter(got.projects)) == w.team_a["id"]
    hidden = _reads(w, w.p.org_a, C, default=w.own["id"])
    assert w.own["id"] not in hidden.projects


# ── The whole run ───────────────────────────────────────────────────────────


def _cand(tid: str, match: str = "similar") -> v.Candidate:
    return v.Candidate(tid, 1, "from SF-2", "p", "s", match=match)


def _run(w: Any, *, member: str, payer: str | None, found: list[v.Candidate],
         pick: str = "dup", default: str | None = None) -> SimpleNamespace:
    seen: dict[str, Any] = {"finder": [], "requests": []}

    async def finder(db: Any, vis: Any, **kw: Any) -> list[v.Candidate]:
        seen["finder"].append(vis.email)
        return list(found)

    async def ask(feature: str, *, build: Any, read: Any, member: str | None = None,
                  **kw: Any) -> Any:
        state, _questions = build()
        seen["requests"].append(json.dumps(state))
        seen["payer"] = member
        choice = "dup_c1" if pick == "dup" else "new"
        answers: dict[str, Any] = {"verdict": ChoiceAnswer(choice, {choice: 0.9}, 0.9)}
        for flag in v.RUNG_ZERO_FLAGS:
            answers[f"flag.{flag}"] = BooleanAnswer(0.9 if flag == "leak" else 0.1)
        epic_key = next((k for k, s in state["epics"].items() if "Sign-in epic" in s), None)
        if epic_key:
            answers["epic"] = ChoiceAnswer(epic_key, {epic_key: 0.9}, 0.9)
        return read(Decision(answers=answers))[0]

    @asynccontextmanager
    async def open_session() -> Any:
        async with tenant_session(w.p.org_a) as db:
            yield db

    async def go() -> Any:
        async with _session(w.p):
            return await v.triage_verdict(
                v.Item(text="Login spins for ever", task_id=w.item), member=member,
                payer=payer, finder=finder, open_session=open_session, ask=ask,
                mode=lambda _f: "on", default_project_id=default)
    seen["verdict"] = asyncio.run(go())
    return SimpleNamespace(**seen)


def test_r8_a_hidden_candidate_never_reaches_the_model(w: Any) -> None:
    r = _run(w, member=C, payer=A, found=[_cand(w.t_own), _cand(w.t_b), _cand(w.t_team),
                                          _cand(w.item)])
    assert r.finder == [C]  # SF-2 runs as the member of the item, not the payer
    assert r.payer == A
    (request,) = r.requests
    assert "SECRET" not in request and "Private epic" not in request
    assert "Other org epic" not in request
    assert request.count("from SF-2") == 1  # only the team task is a candidate
    assert r.verdict == v.Verdict(kind="duplicate_of", task_id=w.t_team,
                                  reason="The model rates this item as the same work as "
                                         "task #1.", flags=("leak",))


def test_r8_an_exact_key_returns_with_no_model_call(w: Any) -> None:
    r = _run(w, member=C, payer=None, found=[_cand(w.t_team, "exact")])
    assert r.requests == []
    assert r.verdict.origin == "exact" and r.verdict.task_id == w.t_team


def test_r8_an_exact_key_the_member_cannot_open_is_dropped(w: Any) -> None:
    r = _run(w, member=C, payer=A, found=[_cand(w.t_own, "exact")], pick="new")
    assert len(r.requests) == 1 and r.verdict.kind == "new"


def test_r8_a_new_verdict_takes_the_epic_rung_zero_and_a_visible_default(w: Any) -> None:
    r = _run(w, member=C, payer=None, found=[_cand(w.t_team)], pick="new",
             default=w.team_a["id"])
    got = r.verdict
    assert (got.kind, got.epic_id, got.project_id, got.rung) == (
        "new", w.epic_rung, w.team_a["id"], 0)
    hidden = _run(w, member=C, payer=A, found=[], pick="new", default=w.own["id"]).verdict
    assert hidden.project_id is None


# ── The real SF-2 ───────────────────────────────────────────────────────────

REPORT = "Gantry belt slips under load"
BOARD = "SF3 Gantry Board"


def test_r8_real_sf2_rows_reach_the_model(w: Any, monkeypatch) -> None:
    """No fake finder and no fake session. C is the member of the item, and A
    pays. A sees the private task, and C does not."""
    p = w.p
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", p.org_a, raising=False)
    door = Door()
    embeds: list[tuple[str | None, str | None]] = []

    async def embed(texts: list[str], *, org: str | None = None, **kw: Any) -> Any:
        embeds.append((org, get_run_context().get("user")))
        return await door(texts, org=org, **kw)

    monkeypatch.setattr(similar.embed_door, "embed", embed)
    bug = _type(p, p.org_a, w.space_a["id"], "Bug")
    bug_own = _type(p, p.org_a, w.own["id"], "bug")
    made: list[str] = []

    def seed(title: str, proj: dict[str, Any], type_id: str | None = None,
             vector: bool = False) -> str:
        tid = task(p, p.org_a, A, proj, title=title)
        made.append(tid)
        if type_id:
            _exec(p, "UPDATE pm_tasks SET type_id = CAST(:y AS uuid) "
                     "WHERE id = CAST(:t AS uuid)", y=type_id, t=tid)
        if vector:
            _vector(w, tid, REPORT)
        return tid

    def run(item: v.Item) -> tuple[Any, list[dict[str, Any]]]:
        requests: list[dict[str, Any]] = []

        async def ask(feature: str, *, build: Any, read: Any, **kw: Any) -> Any:
            requests.append(state := build()[0])
            # Pick the vector hit, so its key maps back to its real id.
            key = next(k for k, line in state["candidates"].items()
                       if "Compressor fault" in line)
            pick = f"dup_{key}"
            return read(Decision(answers={
                "verdict": ChoiceAnswer(pick, {pick: 0.9}, 0.9)}))[0]

        async def go() -> Any:
            async with _session(p):
                bind_tenant(p.org_a)
                return await v.triage_verdict(
                    item, member=C, payer=A, ask=ask, mode=lambda _f: "on", limit=2)

        return asyncio.run(go()), requests

    try:
        _exec(p, "UPDATE pm_projects SET name = :n WHERE id = CAST(:i AS uuid)",
              n=BOARD, i=w.team_a["id"])
        near = seed("Compressor fault", w.team_a, bug, vector=True)  # no shared word
        seed("Gantry belt slips again", w.team_a, bug)  # no vector
        seed("SECRET gantry belt slips under load", w.own, bug_own, vector=True)
        item = seed(REPORT, w.team_a, vector=True)
        _intake(w, item, ref="<sf3-item>")

        got, requests = run(v.Item(text=REPORT, task_id=item, source="email",
                                   source_ref="<sf3-item>"))
        assert got is not None, "the verdict could not read the SF-2 rows"
        (state,) = requests
        assert got.kind == "duplicate_of" and got.origin == "model"
        assert got.task_id == near
        lines = list(state["candidates"].values())
        assert len(lines) == 2  # the item's own task takes no place
        shown = "\n".join(lines)
        assert "Compressor fault" in shown and "Gantry belt slips again" in shown
        assert shown.count(f"(status To do, project {BOARD})") == 2
        assert REPORT not in shown and "SECRET" not in json.dumps(state)
        assert door.calls == [[REPORT]] and embeds == [(p.org_a, A)]

        twin = seed("Belt report from mail", w.team_a)
        _intake(w, twin, ref="<sf3-twin>")
        exact, requests = run(v.Item(text=REPORT, task_id=item, source="Email",
                                     source_ref="<sf3-twin>"))
        assert requests == []
        assert (exact.origin, exact.task_id) == ("exact", twin)
        # SF-3d: the probe found the key on the REAL SF-2. No embed went out.
        assert door.calls == [[REPORT]] and embeds == [(p.org_a, A)]
    finally:
        _exec(p, "DELETE FROM pm_tasks WHERE id = ANY(CAST(:ids AS uuid[]))", ids=made)
        _exec(p, "DELETE FROM pm_task_types WHERE id = ANY(CAST(:ids AS uuid[]))",
              ids=[bug, bug_own])
        _exec(p, "UPDATE pm_projects SET name = 'sub' WHERE id = CAST(:i AS uuid)",
              i=w.team_a["id"])
