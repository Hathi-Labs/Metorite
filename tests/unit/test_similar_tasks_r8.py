"""R8 — similar tasks against a real Postgres (WS-SF SF-2, task 4308).

Spec: ``project-docs/specs/software_factory.md`` §3.2.
Code: ``gateway/routes/projects/similar.py``, the route
``GET /projects/search/similar`` in ``search.py``, and
``task_vectors.stored_vector``.

Every call goes through the real ``/projects`` router as the NOBYPASSRLS app
role of the phase-4 rehearsal, with two orgs. The embed door is a stub that
gives a vector from the words of a text, and the test writes each stored
vector by hand. A hermetic fake agrees with any SQL, so only this suite proves
the done-when of §3.2:

1. An exact hit: the same capture source and reference, score 1.0, first.
2. A similar hit: a task whose stored vector is near, with no shared word.
3. A lexical hit: a task with no vector, by its words.
4. The visibility filter, in each layer and in the answer: a private project,
   its owner and its assignee, a member with a grant, and a merge or a
   duplicate ruling that points at a hidden task.
5. Two orgs never meet.
6. An outside agent makes no embed call.
7. With the flag off, the route answers 404 and sends no SQL and no embed.

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_similar_tasks_r8.py -v -rs

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``similar.exact_sql``: drop the ``task_visibility_clause`` line.
  ``test_r8_a_hidden_hit_never_takes_the_place_of_a_visible_one`` goes red.
  The answer statement still hides the row, so no test sees a leak.
* M2. ``similar.lexical_sql``: drop the ``task_visibility_clause`` line.
  The same test goes red.
* M3. ``similar.hydrate_sql``: drop the clause on a step of the walk (``n``).
  ``test_r8_each_step_of_a_pointer_is_under_the_clause`` goes red.
* M4. ``relations.report_counts_sql`` (SF-4b, the one count that
  ``reporters`` reads): drop the clause on a step back (``c``). The same
  test goes red, and so does
  ``test_r8_reporters_count_the_visible_duplicates_and_merges``.
* M5. ``similar.query_vector``: drop the ``user.agent`` check.
  ``test_r8_an_outside_agent_makes_no_embed_call`` goes red.
* M6. ``search.search_similar``: drop the flag check.
  ``test_r8_the_flag_off_is_404_with_no_sql_and_no_embed`` goes red.
* M7. ``similar.find_similar_tasks``: skip the ``task_vectors_allowed``
  check. ``test_r8_the_vector_half_needs_task_vectors_orgs`` goes red.
* M8. ``similar.lexical_sql``: drop the type rule.
  ``test_r8_a_lexical_hit_with_no_vector`` goes red.
* M9. ``similar.interleave``: put the similar hits before the lexical hits.
  ``test_r8_a_lexical_hit_shows_beside_the_vector_hits`` goes red.
* M10. ``similar.find_similar_tasks``: read triage for an agent in the similar
  layer (``include_triage=True``).
  ``test_r8_triage_hits_never_take_the_places_of_an_agent`` goes red.
* M11. ``similar.MAX_HOPS``: 50 steps.
  ``test_r8_a_duplicate_of_a_duplicate_maps_to_the_final_original`` goes red.

The clause on ``r`` and on ``g`` of the answer has no R8 test that turns red
alone: each layer already filters ``r``, and ``g`` is ``r`` or a step of the
walk. ``tests/unit/test_similar_tasks.py`` pins both clauses in the SQL.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from gateway.routes.projects import similar
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit import _agent_board_r8
from tests.unit._agent_board_r8 import project, task
from tests.unit.test_agent_runs_r8 import _principal, _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_task_vectors_r8 import Door, _member_of, _personal, _type, word_vector

pytestmark = _DB_GATE

DOMAIN = "sf2-r8.test"
A, C, E, B = (f"{n}@{DOMAIN}" for n in ("owner-a", "member-c", "assignee-e", "owner-b"))
WORDS = "pump leaks plant seven"
TITLE = "Pump leaks at plant seven"
#: The steps of a walk, written here and not read from ``similar.MAX_HOPS``, so
#: a change of the cap turns the chain test red.
HOPS = 5


# ── Seeds, as the superuser ──────────────────────────────────────────────────


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _bug(w: Any, proj: dict, title: str, *, type_id: str | None = None,
         category: str = "todo", assignee: str | None = None, owner: str = A,
         org: str | None = None, description: str | None = None) -> str:
    tid = task(w.p, org or w.p.org_a, owner, proj, category=category, assignee=assignee,
               title=title)
    _exec(w.p, "UPDATE pm_tasks SET type_id = CAST(:y AS uuid), description = :d "
               "WHERE id = CAST(:t AS uuid)",
          y=type_id if type_id is not None else w.bug_a, d=description, t=tid)
    return tid


def _untyped(w: Any, proj: dict, title: str, *, org: str | None = None,
             owner: str = A) -> str:
    return task(w.p, org or w.p.org_a, owner, proj, title=title)


def _intake(w: Any, tid: str, *, source: str = "email", ref: str = "<msg-1>",
            status: str = "pending", duplicate_of: str | None = None) -> None:
    _exec(w.p, "INSERT INTO pm_intake (task_id, status, source, source_ref, created_by, "
               "duplicate_of_task_id) VALUES (CAST(:t AS uuid), :s, :src, :ref, 'seed', "
               "CAST(:d AS uuid))",
          t=tid, s=status, src=source, ref=ref, d=duplicate_of)
    if status in ("duplicate", "declined"):
        _exec(w.p, "UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)", t=tid)


def _merge(w: Any, source: str, target: str) -> None:
    _exec(w.p, "UPDATE pm_tasks SET merged_into_task_id = CAST(:d AS uuid), "
               "archived_at = now() WHERE id = CAST(:s AS uuid)", d=target, s=source)


def _vector(w: Any, tid: str, words: str, *, org: str | None = None) -> None:
    vec = "[" + ",".join(f"{x:g}" for x in word_vector(words)) + "]"
    _exec(w.p, "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5, "
               "embedding, embedded_at, failures) VALUES (CAST(:t AS uuid), "
               "CAST(:o AS uuid), 'hand', CAST(:v AS vector), now(), 0)",
          t=tid, o=org or w.p.org_a, v=vec)


@pytest.fixture(scope="module")
def world(promoted):
    """Org A: a team project that the org sees, and a personal tree of A.
    Org B: a team project. Each root holds a Bug type, and A's holds a
    Feature type too."""
    p = promoted
    _agent_board_r8._NUMBER[0] = max(_agent_board_r8._NUMBER[0], 3_000_000)
    ns = SimpleNamespace(p=p)
    for email in (A, C, E):
        _member_of(p, email, p.org_a)
    _member_of(p, B, p.org_b)
    ns.a = _principal(A, p.org_a)
    ns.c = _principal(C, p.org_a, unrestricted=False)
    ns.e = _principal(E, p.org_a, unrestricted=False)
    ns.b = _principal(B, p.org_b)
    ns.agent_c = _principal(C, p.org_a, unrestricted=False, agent_connection=str(uuid.uuid4()),
                            scopes=("projects:read",))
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
    """Both flags on for both orgs, no job worker, a stub door, and no row
    left from the last test."""
    p = world.p
    settings = get_settings()
    both = f"{p.org_a},{p.org_b}"
    monkeypatch.setattr(settings, "similar_tasks_orgs", both, raising=False)
    monkeypatch.setattr(settings, "task_vectors_orgs", both, raising=False)
    monkeypatch.setattr(settings, "job_queue", False, raising=False)
    monkeypatch.setattr(settings, "align_jobs_orgs", "", raising=False)
    world.door = Door()
    monkeypatch.setattr(similar.embed_door, "embed", world.door)

    def wipe() -> None:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_task_vectors"))
            c.execute(text(
                "DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[]))"),
                {"ps": [world.team_a["id"], world.own["id"], world.team_b["id"]]})

    wipe()
    yield world
    wipe()


# ── Calls ────────────────────────────────────────────────────────────────────


def _get(w: Any, user: Any, **query: Any) -> Any:
    path = "/projects/search/similar?" + urlencode({k: v for k, v in query.items() if v})

    async def go() -> Any:
        async with _session(w.p) as call:
            return await call(user, "GET", path)
    return asyncio.run(go())


def _rows(w: Any, user: Any, **query: Any) -> list[dict[str, Any]]:
    answer = _get(w, user, **query)
    assert answer.status_code == 200, answer.text
    return answer.json()["rows"]


def _ids(rows: list[dict[str, Any]]) -> list[str]:
    return [r["task_id"] for r in rows]


# ── 1. The exact layer ───────────────────────────────────────────────────────


def test_r8_an_exact_hit_is_first_with_score_one(w: Any) -> None:
    """A capture through the real intake route, then a text search with its
    source and reference. The capture is in triage and still a hit."""
    made = asyncio.run(_capture(w, w.a, "Order 417 arrived broken", "<msg-417>"))
    lexical = _bug(w, w.team_a, "Order arrived broken, box crushed")
    rows = _rows(w, w.c, q="order arrived broken", source="Email", source_ref="<msg-417>")
    assert rows[0]["task_id"] == made
    assert rows[0]["match"] == "exact" and rows[0]["score"] == 1.0
    assert rows[0]["status"]["category"] == "triage"
    assert rows[0]["reporters"] == 1
    assert set(rows[0]) == set(similar.ROW_KEYS)
    assert set(rows[0]["project"]) == {"id", "name"}
    assert set(rows[0]["status"]) == {"id", "name", "category"}
    assert lexical in _ids(rows[1:])
    # A search by a second capture of the same thread finds the first, and
    # never the seed itself.
    second = asyncio.run(_capture(w, w.a, "Re: order arrived broken", "<msg-417>"))
    by_task = _rows(w, w.c, task_id=second)
    assert by_task[0]["task_id"] == made and by_task[0]["match"] == "exact"
    assert second not in _ids(by_task)


async def _capture(w: Any, user: Any, title: str, ref: str) -> str:
    async with _session(w.p) as call:
        made = await call(user, "POST", "/projects/intake", {
            "project_id": w.team_a["id"], "title": title, "source": "email",
            "source_ref": ref})
    assert made.status_code == 201, made.text
    return str(made.json()["task"]["id"])


# ── 2. The similar layer ─────────────────────────────────────────────────────


def test_r8_a_similarity_hit_with_a_hand_written_vector(w: Any) -> None:
    """The task shares no word with the query. Only its vector finds it."""
    near = _bug(w, w.team_a, "Compressor fault")
    _vector(w, near, WORDS)
    rows = _rows(w, w.c, q=WORDS)
    assert _ids(rows) == [near]
    assert rows[0]["match"] == "similar" and rows[0]["score"] == 1.0
    assert w.door.calls == [[WORDS]], "a member's text search makes one embed call"
    # A search by a task reads its stored vector and sends no embed call.
    seed = _bug(w, w.team_a, "Gasket worn")
    _vector(w, seed, WORDS)
    w.door.calls.clear()
    by_task = _rows(w, w.c, task_id=seed)
    assert _ids(by_task) == [near] and by_task[0]["match"] == "similar"
    assert w.door.calls == []


def test_r8_the_vector_half_needs_task_vectors_orgs(w: Any, monkeypatch) -> None:
    """With TASK_VECTORS_ORGS off, a text search makes no embed call and a
    search by a task reads no stored vector: only the other layers answer."""
    near = _bug(w, w.team_a, "Compressor fault")
    _vector(w, near, WORDS)
    seed = _bug(w, w.team_a, "Gasket worn")
    _vector(w, seed, WORDS)
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", "", raising=False)
    assert _rows(w, w.c, q=WORDS) == []
    assert _rows(w, w.c, task_id=seed) == []
    assert w.door.calls == []


# ── 3. The lexical layer ─────────────────────────────────────────────────────


def test_r8_a_lexical_hit_with_no_vector(w: Any, monkeypatch) -> None:
    """No vector row exists. A Bug and a capture with no type are hits. A
    Feature, and a task with no type that never came through intake, are not.
    A closed Bug is a hit with its status."""
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", "", raising=False)
    bug = _bug(w, w.team_a, TITLE)
    done = _bug(w, w.team_a, "Pump leaks again at plant seven", category="done")
    captured = _untyped(w, w.team_a, "Leaks at the pump of plant seven")
    _intake(w, captured, ref="<msg-9>")
    _bug(w, w.team_a, TITLE, type_id=w.feature_a)
    _untyped(w, w.team_a, TITLE)
    rows = _rows(w, w.c, q="Pump leaks, plant seven!", limit=10)
    assert sorted(_ids(rows)) == sorted([bug, done, captured])
    assert {r["match"] for r in rows} == {"lexical"}
    assert all(r["score"] == 1.0 for r in rows)
    assert next(r for r in rows if r["task_id"] == done)["status"]["category"] == "done"
    assert w.door.calls == []


# ── 4. The visibility filter ─────────────────────────────────────────────────


def test_r8_each_layer_hides_a_private_task_from_another_member(w: Any) -> None:
    """A task in A's personal tree, assigned to E. It is an exact, a similar
    and a lexical hit for A and E, and no hit at all for C."""
    private = _bug(w, w.own, TITLE, type_id=w.bug_own, assignee=E)
    _intake(w, private, ref="<msg-private>")
    _vector(w, private, WORDS)
    for user in (w.a, w.e):
        assert _ids(_rows(w, user, q="nothing alike", source="email",
                          source_ref="<msg-private>")) == [private]
        found = _rows(w, user, q=WORDS)
        assert _ids(found) == [private] and found[0]["match"] == "similar"
    w.door.calls.clear()
    assert _rows(w, w.c, q="nothing alike", source="email", source_ref="<msg-private>") == []
    assert _rows(w, w.c, q=WORDS) == []
    # The lexical layer alone, with the vector half off for this call.
    _exec(w.p, "DELETE FROM pm_task_vectors")
    assert _ids(_rows(w, w.e, q=WORDS)) == [private]
    assert _rows(w, w.c, q=WORDS) == []
    # A search by the hidden task is a 404, never an empty answer.
    hidden = _get(w, w.c, task_id=private)
    assert hidden.status_code == 404 and hidden.json()["detail"] == "Task not found"


def test_r8_a_pointer_to_a_hidden_task_gives_no_row(w: Any) -> None:
    """A visible capture, merged into a private task, and a visible capture
    ruled a duplicate of it. Each is an exact hit, and each points at a task
    that C cannot see. So C gets no row, and A gets the private task once."""
    private = _bug(w, w.own, TITLE, type_id=w.bug_own)
    merged = _untyped(w, w.team_a, "Order 88 is late")
    _intake(w, merged, ref="<msg-88>")
    _merge(w, merged, private)
    ruled = _untyped(w, w.team_a, "Order 88 is late again")
    _intake(w, ruled, ref="<msg-88>", status="duplicate", duplicate_of=private)
    assert _rows(w, w.c, q="order late", source="email", source_ref="<msg-88>") == []
    rows = _rows(w, w.a, q="order late", source="email", source_ref="<msg-88>")
    assert _ids(rows) == [private] and rows[0]["match"] == "exact"
    # Two steps: a visible capture ruled a duplicate of a visible task, which a
    # merge then folded into the private task. The second step is hidden too.
    middle = _untyped(w, w.team_a, "Order 89 is late")
    _merge(w, middle, private)
    second = _untyped(w, w.team_a, "Order 89 is late again")
    _intake(w, second, ref="<msg-89>", status="duplicate", duplicate_of=middle)
    assert _rows(w, w.c, q="order late", source="email", source_ref="<msg-89>") == []
    assert _ids(_rows(w, w.a, q="order late", source="email",
                      source_ref="<msg-89>")) == [private]


def test_r8_a_hidden_hit_never_takes_the_place_of_a_visible_one(w: Any, monkeypatch) -> None:
    """Each layer filters in its own SQL, so hidden rows never fill the places
    that the layer reads. With limit 1 a layer reads 3 rows. Three older
    private captures and three newer private Bugs come first without the
    clause, and the visible task is then lost."""
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", "", raising=False)
    for n in range(similar.OVERFETCH):
        hidden = _untyped(w, w.own, f"Crowd {n}")
        _intake(w, hidden, ref="<msg-crowd>")
    _exec(w.p, "UPDATE pm_intake SET created_at = now() - interval '1 hour' "
               "WHERE source_ref = '<msg-crowd>'")
    shown = _untyped(w, w.team_a, "Crowd visible")
    _intake(w, shown, ref="<msg-crowd>")
    # The words match no task, so only the exact layer can find it.
    assert _ids(_rows(w, w.c, q="nothing alike", source="email", source_ref="<msg-crowd>",
                      limit=1)) == [shown]
    _exec(w.p, "DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[]))",
          ps=[w.team_a["id"], w.own["id"]])
    visible = _bug(w, w.team_a, TITLE)
    for _n in range(similar.OVERFETCH):
        _bug(w, w.own, TITLE, type_id=w.bug_own)
    _exec(w.p, "UPDATE pm_tasks SET updated_at = now() - interval '1 day' "
               "WHERE id = CAST(:t AS uuid)", t=visible)
    assert _ids(_rows(w, w.c, q=WORDS, limit=1)) == [visible]


def test_r8_a_merged_source_returns_its_target_once(w: Any) -> None:
    target = _bug(w, w.team_a, "Order 51 is late")
    for n in range(2):
        stub = _untyped(w, w.team_a, f"Order 51 is late, mail {n}")
        _intake(w, stub, ref="<msg-51>")
        _merge(w, stub, target)
    declined = _untyped(w, w.team_a, "Order 51 spam")
    _intake(w, declined, ref="<msg-51>", status="declined")
    rows = _rows(w, w.c, q="order late", source="email", source_ref="<msg-51>")
    assert _ids(rows) == [target], "two stubs give one row, and a decline gives none"
    assert rows[0]["reporters"] == 3


def test_r8_reporters_count_the_visible_duplicates_and_merges(w: Any) -> None:
    """The known bug, one visible duplicate capture, one visible merged task
    and one duplicate capture in A's personal tree. C counts 3, and A, who
    sees the private capture too, counts 4."""
    known = _bug(w, w.team_a, TITLE)
    dup = _untyped(w, w.team_a, "Pump leak report")
    _intake(w, dup, ref="<msg-d1>", status="duplicate", duplicate_of=known)
    stub = _untyped(w, w.team_a, "Pump leak report two")
    _merge(w, stub, known)
    hidden = _untyped(w, w.own, "Pump leak, my note")
    _intake(w, hidden, ref="<msg-d2>", status="duplicate", duplicate_of=known)
    seen_by_c = _rows(w, w.c, q=WORDS)
    assert _ids(seen_by_c) == [known] and seen_by_c[0]["reporters"] == 3
    seen_by_a = _rows(w, w.a, q=WORDS)
    assert seen_by_a[0]["task_id"] == known and seen_by_a[0]["reporters"] == 4


def test_r8_a_search_by_task_leaves_out_the_seed_and_its_relatives(w: Any) -> None:
    seed = _bug(w, w.team_a, TITLE)
    child = _bug(w, w.team_a, "Pump leaks at plant seven, part 2")
    linked = _bug(w, w.team_a, "Pump leaks at plant seven, the valve")
    other = _bug(w, w.team_a, "Pump leaks at plant seven, a new one")
    _exec(w.p, "UPDATE pm_tasks SET parent_task_id = CAST(:s AS uuid) "
               "WHERE id = CAST(:c AS uuid)", s=seed, c=child)
    _exec(w.p, "INSERT INTO pm_task_links (organization_id, source_task_id, target_task_id, "
               "link_type, created_by) VALUES (CAST(:o AS uuid), CAST(:s AS uuid), "
               "CAST(:t AS uuid), 'relates_to', 'seed')", o=w.p.org_a, s=seed, t=linked)
    for tid in (seed, child, linked, other):
        _vector(w, tid, WORDS)
    rows = _rows(w, w.c, task_id=seed, limit=10)
    assert _ids(rows) == [other]


# ── 5. Two orgs ──────────────────────────────────────────────────────────────


def test_r8_two_orgs_never_meet(w: Any) -> None:
    mine = _bug(w, w.team_a, TITLE)
    _intake(w, mine, ref="<msg-shared>")
    _vector(w, mine, WORDS)
    theirs = _bug(w, w.team_b, TITLE, type_id=w.ticket_b, owner=B, org=w.p.org_b)
    _intake(w, theirs, ref="<msg-shared>")
    _vector(w, theirs, WORDS, org=w.p.org_b)
    query = {"q": WORDS, "source": "email", "source_ref": "<msg-shared>", "limit": 10}
    assert _ids(_rows(w, w.c, **query)) == [mine]
    assert _ids(_rows(w, w.b, **query)) == [theirs]
    # A search by a task of the other org is a 404.
    assert _get(w, w.b, task_id=mine).status_code == 404


# ── 6. An outside agent ──────────────────────────────────────────────────────


def test_r8_an_outside_agent_makes_no_embed_call(w: Any) -> None:
    """AD-11. The agent gets the exact and the lexical layers, and no embed
    call. The same search by the member makes one."""
    near = _bug(w, w.team_a, "Compressor fault")
    _vector(w, near, WORDS)
    lexical = _bug(w, w.team_a, TITLE)
    rows = _rows(w, w.agent_c, q=WORDS)
    assert _ids(rows) == [lexical] and rows[0]["match"] == "lexical"
    assert w.door.calls == []
    member = _rows(w, w.c, q=WORDS)
    assert _ids(member) == [near, lexical]
    assert len(w.door.calls) == 1
    # A search by a task reads the stored vector, so the agent gets it.
    seed = _bug(w, w.team_a, "Gasket worn")
    _vector(w, seed, WORDS)
    w.door.calls.clear()
    assert near in _ids(_rows(w, w.agent_c, task_id=seed))
    assert w.door.calls == []


# ── 7. The flag ──────────────────────────────────────────────────────────────


def _statements(w: Any, user: Any, **query: Any) -> tuple[Any, list[str]]:
    seen: list[str] = []

    def record(_conn, _cursor, statement, *_args) -> None:
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        return _get(w, user, **query), seen
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def test_r8_the_flag_off_is_404_with_no_sql_and_no_embed(w: Any, monkeypatch) -> None:
    _bug(w, w.team_a, TITLE)
    on, on_sql = _statements(w, w.c, q=WORDS)
    assert on.status_code == 200 and on_sql, "the count is not blind"
    assert len(w.door.calls) == 1
    w.door.calls.clear()
    monkeypatch.setattr(get_settings(), "similar_tasks_orgs", str(uuid.uuid4()), raising=False)
    for query in ({"q": WORDS}, {"task_id": str(uuid.uuid4())}, {"q": WORDS, "task_id": "x"}):
        off, off_sql = _statements(w, w.c, **query)
        assert off.status_code == 404, off.text
        assert off.json()["detail"] == agent_oauth.SIMILAR_TASKS_OFF
        assert off_sql == []
    assert w.door.calls == []


def test_r8_the_route_refuses_a_bad_mix_of_inputs(w: Any) -> None:
    seed = _bug(w, w.team_a, TITLE)
    assert _get(w, w.c).status_code == 422
    assert _get(w, w.c, q=WORDS, task_id=seed).status_code == 422
    assert _get(w, w.c, task_id=seed, source="email", source_ref="x").status_code == 422
    assert _get(w, w.c, task_id="not-an-id").status_code == 422


# ── 8. The fix round: the turns of two layers, triage for an agent, chains ──


def _near(words: str) -> str:
    """Words whose vector is near ``word_vector(words)`` and not equal to it."""
    return words + " extra"


def test_r8_a_lexical_hit_shows_beside_the_vector_hits(w: Any) -> None:
    """With the vectors on, the similar and the lexical layers take turns. At
    limit 2, more vector hits than the limit come back, and the one task with
    no vector, which holds every word, still shows. Mutation: put the similar
    hits before the lexical ones -> red."""
    for n, words in enumerate(("cobalt drill", "amber valve", "copper belt")):
        unrelated = _bug(w, w.team_a, f"Unrelated {n}")
        _vector(w, unrelated, words)
    lexical = _bug(w, w.team_a, TITLE)
    rows = _rows(w, w.c, q=WORDS, limit=2)
    assert [r["match"] for r in rows] == ["similar", "lexical"]
    assert rows[1]["task_id"] == lexical


def test_r8_an_agent_sees_no_task_in_triage_in_any_layer(w: Any) -> None:
    """D11. A capture in triage is an exact, a similar and a lexical hit for a
    member, and no hit for an outside agent. A search by it is a 404 for the
    agent."""
    parked = asyncio.run(_capture(w, w.a, TITLE, "<msg-parked>"))
    _vector(w, parked, WORDS)
    seed = _bug(w, w.team_a, "Gasket worn")
    _vector(w, seed, WORDS)
    exact = {"q": "nothing alike", "source": "email", "source_ref": "<msg-parked>"}
    # With the vectors on, the member's text search also finds the two vectors.
    member = _rows(w, w.c, **exact)
    assert member[0]["task_id"] == parked and member[0]["match"] == "exact"
    assert _rows(w, w.agent_c, **exact) == []
    assert parked in _ids(_rows(w, w.c, q=WORDS))
    assert parked not in _ids(_rows(w, w.agent_c, q=WORDS))
    assert parked in _ids(_rows(w, w.c, task_id=seed))
    assert parked not in _ids(_rows(w, w.agent_c, task_id=seed))
    assert _get(w, w.agent_c, task_id=parked).status_code == 404
    assert _get(w, w.c, task_id=parked).status_code == 200


def test_r8_triage_hits_never_take_the_places_of_an_agent(w: Any) -> None:
    """The similar layer leaves out triage for an agent in its own SQL. At
    limit 1 the layer reads 3 rows. Three captures in triage sit on the seed's
    own vector, and one visible Bug sits a little farther. Mutation: read
    triage for an agent in the similar layer (include_triage=True) -> the
    three fill the places, the answer drops them, and the Bug is lost -> red."""
    seed = _bug(w, w.team_a, "Gasket worn")
    _vector(w, seed, WORDS)
    for n in range(similar.OVERFETCH):
        parked = asyncio.run(_capture(w, w.a, f"Crowd {n}", f"<msg-crowd-{n}>"))
        _vector(w, parked, WORDS)
    shown = _bug(w, w.team_a, "Compressor fault")
    _vector(w, shown, _near(WORDS))
    assert _ids(_rows(w, w.agent_c, task_id=seed, limit=1)) == [shown]
    assert _ids(_rows(w, w.c, task_id=seed, limit=1)) != [shown], "a member sees triage"


def test_r8_a_duplicate_of_a_duplicate_maps_to_the_final_original(w: Any) -> None:
    """A capture ruled a duplicate of a capture that a person ruled a
    duplicate of the known bug gives the known bug. reporters counts each
    task whose pointers reach it, also the duplicate of a task merged into
    it. A chain longer than MAX_HOPS gives no row."""
    known = _bug(w, w.team_a, TITLE)
    first = _untyped(w, w.team_a, "Order 61 is late")
    _intake(w, first, ref="<msg-61a>", status="duplicate", duplicate_of=known)
    second = _untyped(w, w.team_a, "Order 61 is late again")
    _intake(w, second, ref="<msg-61b>", status="duplicate", duplicate_of=first)
    rows = _rows(w, w.c, q="nothing alike", source="email", source_ref="<msg-61b>")
    assert _ids(rows) == [known] and rows[0]["match"] == "exact"
    assert rows[0]["reporters"] == 3
    merged = _untyped(w, w.team_a, "Order 61, a third mail")
    _merge(w, merged, known)
    later = _untyped(w, w.team_a, "Order 61, a fourth mail")
    _intake(w, later, ref="<msg-61d>", status="duplicate", duplicate_of=merged)
    rows = _rows(w, w.c, q="nothing alike", source="email", source_ref="<msg-61d>")
    assert _ids(rows) == [known] and rows[0]["reporters"] == 5
    # A chain of HOPS + 1 steps ends on an archived capture: no row.
    head = known
    for n in range(HOPS + 1):
        link = _untyped(w, w.team_a, f"Long chain {n}")
        _intake(w, link, ref=f"<msg-long-{n}>", status="duplicate", duplicate_of=head)
        head = link
    assert _rows(w, w.c, q="nothing alike", source="email",
                 source_ref=f"<msg-long-{HOPS}>") == []
    assert _ids(_rows(w, w.c, q="nothing alike", source="email",
                      source_ref=f"<msg-long-{HOPS - 1}>")) == [known]
    assert similar.MAX_HOPS == HOPS, "the spec says 5 steps"


def test_r8_each_step_of_a_pointer_is_under_the_clause(w: Any) -> None:
    """R7. A visible capture, ruled a duplicate of a private task that a merge
    then folded into a visible task: the walk stops at the private step, so C
    gets no row and A gets the visible task. Mutation: drop the clause on the
    step (``n``) -> C gets it -> red. Back from the visible task, the private
    step hides the capture behind it from the count of C. Mutation: drop the
    clause on the step back (``c`` of ``relations.report_counts_sql``) -> C
    counts 3 -> red."""
    shown = _bug(w, w.team_a, TITLE)
    private = _untyped(w, w.own, "My note of the leak")
    _merge(w, private, shown)
    capture = _untyped(w, w.team_a, "Leak report")
    _intake(w, capture, ref="<msg-step>", status="duplicate", duplicate_of=private)
    exact = {"q": "nothing alike", "source": "email", "source_ref": "<msg-step>"}
    assert _rows(w, w.c, **exact) == []
    seen_by_a = _rows(w, w.a, **exact)
    assert _ids(seen_by_a) == [shown] and seen_by_a[0]["reporters"] == 3
    seen_by_c = _rows(w, w.c, q=WORDS)
    assert _ids(seen_by_c) == [shown] and seen_by_c[0]["reporters"] == 1


def test_r8_a_nul_byte_is_a_422(w: Any) -> None:
    for field in ("q", "source", "source_ref"):
        query = {"q": WORDS, field: "pu" + chr(0) + "mp"}
        answer = _get(w, w.c, **query)
        assert answer.status_code == 422, (field, answer.text)
