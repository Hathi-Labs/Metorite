"""R8 — the guess against a real Postgres (WS-64 PF-2, task 6577).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.5.
Code: ``gateway/routes/projects/guess.py``, ``core.company_home_clause`` and
``similar.tasks_that_share_words``.

Every call goes through the real ``/projects`` router as the NOBYPASSRLS app
role of the phase-4 rehearsal, with two organizations.

**The shape of each hidden case.** The hidden project carries a name that the
text holds in full, and a task whose title is the text. So it would be the
first and strong guess with its rule away. Each test asserts two things: the
hidden project is in no answer, and the answer is byte for byte the answer of
before. So a hidden row does not move the strength, the order or the others.

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_guess_r8.py -v -rs

**The mutations (R7).** Each line makes the named test go red.

* M1. ``core.company_home_clause``: drop ``vis.project_clause``.
  ``test_r8_a_closed_project_never_shows_through_an_assigned_task`` goes red,
  and so do the private project and the sealed project.
* M2. ``similar.shared_words_sql``: drop ``company_home_clause``.
  ``test_r8_the_task_read_itself_leaves_out_a_closed_project`` goes red.
* M3. ``_COMPANY_HOMES_SQL``: drop ``AND c.archived_at IS NULL`` or the same
  test on the root. The archived cases go red.
* M4. ``_COMPANY_HOMES_SQL``: drop ``parent_project_id IS NOT NULL``, the
  ``personal_owner`` line or the ``kind`` line. The space, the personal and
  the folder cases go red.
* M5. ``guess.guess_my_project``: drop the dependency, or read the flag in the
  body. ``test_r8_the_flag_off_is_404_with_no_sql`` goes red.
* M6. ``guess.guess_my_project``: log the text, or drop ``hide_parameters``.
  ``test_r8_the_log_and_an_error_hold_no_text`` goes red.
* M7. ``similar.shared_words_sql``: drop ``_agent_triage``.
  ``test_r8_an_agent_never_sees_a_task_of_the_triage_lane`` goes red.
* M8. ``core._FINISHED_SQL``: drop a state, or the walk down to the children.
  ``test_r8_a_finished_project_is_weak_at_most`` goes red.
* M9. ``guess.guess_my_project``: drop the time limit.
  ``test_r8_a_read_past_its_limit_answers_none`` goes red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments,
# and the texts in other scripts are on purpose
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import structlog
from acb_common import get_settings
from gateway.routes.projects import core, guess, similar
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from tests.unit import _agent_board_r8
from tests.unit._agent_board_r8 import project, task
from tests.unit.test_agent_runs_r8 import _principal, _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_task_vectors_r8 import _member_of

pytestmark = _DB_GATE

DOMAIN = "pf2-r8.test"
#: OWNER made the projects. M is the caller, with no `data:org:read`. X is a second
#: member of the same organization. B is a member of the second one.
OWNER, M, X, B = (f"{n}@{DOMAIN}" for n in ("owner", "member", "other", "foreign"))
#: The text of each hidden case. A hidden project has this name, and a hidden
#: task has this title.
TEXT = "Quasar turbine overhaul"
NOBODY = {"strength": "none", "project": None, "why": None, "others": []}


# ── Seeds, as the superuser ──────────────────────────────────────────────────


def _exec(p: Any, statement: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(statement), params)


def _set(w: Any, node: dict, **columns: Any) -> dict:
    """Write columns of a project. ``archived`` true stamps ``archived_at``."""
    if columns.pop("archived", False):
        _exec(w.p, "UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:i AS uuid)",
              i=node["id"])
    if columns.pop("sealed", False):
        _exec(w.p, "UPDATE pm_projects SET sealed_at = now() WHERE id = CAST(:i AS uuid)",
              i=node["id"])
    for column, value in columns.items():
        assert column in {"name", "kind", "personal_owner", "status"}
        _exec(w.p, f"UPDATE pm_projects SET {column} = :v WHERE id = CAST(:i AS uuid)",
              v=value, i=node["id"])
    w.made.append(node["id"])
    return node


def _node(w: Any, parent: dict | None, name: str, *, grant: str | None = None,
          org: str | None = None, owner: str = OWNER, **columns: Any) -> dict:
    return _set(w, project(w.p, org or w.p.org_a, owner, parent=parent, grant=grant),
                name=name, **columns)


def _task(w: Any, node: dict, title: str = TEXT, *, assignee: str | None = None,
          category: str = "todo", org: str | None = None, owner: str = OWNER) -> str:
    return task(w.p, org or w.p.org_a, owner, node, title=title, assignee=assignee,
                category=category)


@pytest.fixture(scope="module")
def world(promoted):
    p = promoted
    _agent_board_r8._NUMBER[0] = max(_agent_board_r8._NUMBER[0], 5_000_000)
    ns = SimpleNamespace(p=p, made=[])
    for email in (OWNER, M, X):
        _member_of(p, email, p.org_a)
    _member_of(p, B, p.org_b)
    ns.m = _principal(M, p.org_a, unrestricted=False)
    ns.admin = _principal(OWNER, p.org_a)
    ns.b = _principal(B, p.org_b, unrestricted=False)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The flag on, and one open space with two open projects. Each test starts
    with no row of the last one."""
    p = world.p
    monkeypatch.setattr(get_settings(), "plain_flow_orgs", f"{p.org_a},{p.org_b}", raising=False)

    def wipe() -> None:
        with p.admin_engine.begin() as c:
            ids = {"ps": world.made}
            c.execute(text("DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[]))"), ids)
            c.execute(text("DELETE FROM pm_projects WHERE id = ANY(CAST(:ps AS uuid[]))"), ids)
        world.made.clear()

    wipe()
    world.space = _node(world, None, "Works", grant="org")
    world.pumps = _node(world, world.space, "Pump upkeep")
    world.site = _node(world, world.space, "Website redesign")
    yield world
    wipe()


# ── Calls ────────────────────────────────────────────────────────────────────


def _post(w: Any, user: Any, body: Any) -> Any:
    async def go() -> Any:
        async with _session(w.p) as call:
            return await call(user, "POST", "/projects/my/guess", body)
    return asyncio.run(go())


def _guess(w: Any, user: Any = None, line: str = TEXT) -> dict[str, Any]:
    answer = _post(w, user or w.m, {"text": line})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _ids(answer: dict[str, Any]) -> list[str]:
    first = [answer["project"]["id"]] if answer["project"] else []
    return first + [o["id"] for o in answer["others"]]


def _in_session(w: Any, user: Any, act: Any) -> Any:
    """Run *act(db, vis)* in the tenant session of *user*, as the app role."""
    from acb_common.db import tenant_session

    async def go() -> Any:
        async with _session(w.p), tenant_session(user.organization_id) as db:
            return await act(db, await core.resolve_visibility(db, user))
    return asyncio.run(go())


# ── 1. The guess works, so an empty answer below means something ────────────


def test_r8_a_name_gives_a_strong_guess(w: Any) -> None:
    answer = _guess(w, line="new copy for the website redesign")
    assert answer == {
        "strength": "strong",
        "project": {"id": w.site["id"], "name": "Website redesign"},
        "why": {"kind": "name", "words": ["website", "redesign"]}, "others": [],
    }


@pytest.mark.parametrize("category", ["todo", "done"])
def test_r8_a_like_task_of_no_type_gives_a_strong_guess(w: Any, category: str) -> None:
    """The task has no type and never came through intake, so
    ``find_similar_tasks`` does not see it. An open and a closed task count."""
    _task(w, w.pumps, "Quasar turbine overhaul, second try", category=category)
    answer = _guess(w)
    assert answer["strength"] == "strong" and _ids(answer) == [w.pumps["id"]]
    assert answer["why"] == {"kind": "similar", "words": ["Quasar", "turbine", "overhaul"]}


def test_r8_an_archived_task_does_not_count(w: Any) -> None:
    tid = _task(w, w.pumps)
    _exec(w.p, "UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)", t=tid)
    assert _guess(w) == NOBODY


# ── 2. No hidden project shows, and none moves the answer ───────────────────


def _hidden(w: Any, case: str) -> list[str]:
    """Plant *case*. Answer the ids that must never show to M."""
    if case == "private project of a second member":
        space = _node(w, None, "Closed space", grant=X, owner=X)
        node = _node(w, space, TEXT, owner=X)
        _task(w, node, owner=X)
        return [space["id"], node["id"]]
    if case == "project of a second organization":
        space = _node(w, None, "Foreign space", grant="org", org=w.p.org_b, owner=B)
        node = _node(w, space, TEXT, org=w.p.org_b, owner=B)
        _task(w, node, org=w.p.org_b, owner=B)
        return [space["id"], node["id"]]
    if case == "archived project":
        node = _node(w, w.space, TEXT, archived=True)
        _task(w, node)
        return [node["id"]]
    if case == "project under an archived parent":
        # The child's own `archived_at` stays NULL.
        parent = _node(w, w.space, "Old line", archived=True)
        node = _node(w, parent, TEXT)
        _task(w, node)
        return [parent["id"], node["id"]]
    if case == "project under an archived space":
        space = _node(w, None, "Old space", grant="org", archived=True)
        node = _node(w, space, TEXT)
        _task(w, node)
        return [space["id"], node["id"]]
    if case == "space":
        space = _node(w, None, TEXT, grant="org")
        _task(w, space)
        return [space["id"]]
    if case == "folder":
        node = _node(w, w.space, TEXT, kind="folder")
        _task(w, node)
        return [node["id"]]
    if case in ("own personal project and Area", "personal project and Area of another"):
        who = M if case.startswith("own") else X
        root = _node(w, None, TEXT, grant=who, owner=who, personal_owner=who)
        area = _node(w, root, TEXT, owner=who, personal_owner=who)
        _task(w, root, owner=who, assignee=M)
        _task(w, area, owner=who, assignee=M)
        return [root["id"], area["id"]]
    if case == "sealed project":
        root = _node(w, None, "Left member", grant="org", sealed=True)
        node = _node(w, root, TEXT, sealed=True)
        _task(w, node, assignee=M)
        return [root["id"], node["id"]]
    raise AssertionError(case)


CASES = (
    "private project of a second member", "project of a second organization",
    "archived project", "project under an archived parent",
    "project under an archived space", "space", "folder",
    "own personal project and Area", "personal project and Area of another",
    "sealed project",
)


@pytest.mark.parametrize("case", CASES)
def test_r8_a_project_that_takes_no_task_of_mine_never_shows(w: Any, case: str) -> None:
    """The text is the exact name of the project and the title of its task. The
    answer stays the answer of before, also with a real rival in reach."""
    assert _guess(w) == NOBODY
    hidden = _hidden(w, case)
    assert _guess(w) == NOBODY
    # A visible project that holds two of the three words. The hidden one, the
    # better match, takes no place and does not lower the strength.
    _task(w, w.pumps, "Quasar turbine check")
    with_hidden = _guess(w)
    assert _ids(with_hidden) == [w.pumps["id"]]
    _exec(w.p, "DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[]))", ps=hidden)
    assert _guess(w) == with_hidden


def test_r8_a_closed_project_never_shows_through_an_assigned_task(w: Any) -> None:
    """THE leak of this slice. M holds a task in a project that is closed to M.
    The task clause shows that task, through its assignee arm. The project, and
    its name, must stay hidden."""
    space = _node(w, None, "Closed space", grant=X, owner=X)
    closed = _node(w, space, "Secret merger", owner=X)
    tid = _task(w, closed, owner=X, assignee=M)

    async def seen(db: Any, vis: Any) -> Any:
        return await core.load_visible_task(db, vis, tid)
    assert str(_in_session(w, w.m, seen).project_id) == closed["id"], "M can open the task"
    assert _guess(w) == NOBODY
    assert _guess(w, line="Secret merger") == NOBODY
    # The owner of the closed project gets it, so the case is a real match.
    assert _ids(_guess(w, _principal(X, w.p.org_a, unrestricted=False))) == [closed["id"]]


def test_r8_the_task_read_itself_leaves_out_a_closed_project(w: Any) -> None:
    """The read of ``similar.py`` holds the rule in its own WHERE. More closed
    tasks than its limit do not push out the one open task."""
    space = _node(w, None, "Closed space", grant=X, owner=X)
    closed = _node(w, space, "Secret merger", owner=X)
    _task(w, w.pumps)
    for _ in range(similar.SHARED_MAX + 1):
        _task(w, closed, owner=X, assignee=M)
    words = similar.telling_words(TEXT)

    async def read(db: Any, vis: Any) -> Any:
        return await similar.tasks_that_share_words(db, vis, words)
    assert _in_session(w, w.m, read) == [similar.SharedTask(w.pumps["id"], (0, 1, 2))]


def test_r8_a_task_of_a_second_organization_assigned_to_me_never_shows(w: Any) -> None:
    space = _node(w, None, "Foreign space", grant="org", org=w.p.org_b, owner=B)
    node = _node(w, space, TEXT, org=w.p.org_b, owner=B)
    tid = _task(w, node, org=w.p.org_b, owner=B)
    _exec(w.p, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by) "
               "VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :b)",
          o=w.p.org_b, t=tid, a=M, b=B)
    assert _guess(w) == NOBODY
    assert _ids(_guess(w, w.b)) == [node["id"]]


@pytest.mark.parametrize("case", [c for c in CASES if c != "private project of a second member"])
def test_r8_a_member_who_reads_the_whole_company_gets_the_same_rule(w: Any, case: str) -> None:
    """``data:org:read`` widens the projects of the company. It opens no other
    organization, no sealed tree, no personal tree and no archived project."""
    hidden = set(_hidden(w, case))
    assert not hidden & set(_ids(_guess(w, w.admin)))
    assert _guess(w, w.admin) == NOBODY


def test_r8_the_one_read_of_the_projects_that_take_a_task(w: Any) -> None:
    """``core.company_task_homes`` is the read that CL-2 takes too. Each case
    is in the database at once."""
    for case in CASES:
        _hidden(w, case)
    folder = _node(w, w.space, "Group", kind="folder")
    inside = _node(w, folder, "In the folder")
    mine = _node(w, _node(w, None, "Shared with M", grant=M), "Mine")

    async def read(db: Any, vis: Any) -> Any:
        return {row.id for row in await core.company_task_homes(db, vis)}
    assert _in_session(w, w.m, read) == {
        w.pumps["id"], w.site["id"], inside["id"], mine["id"]}


def test_r8_an_agent_never_sees_a_task_of_the_triage_lane(w: Any) -> None:
    """The text of the triage lane comes from outside the company, so an agent
    gets no project from it. The member does."""
    tid = _task(w, w.pumps)
    agent = _principal(M, w.p.org_a, unrestricted=False, agent_connection=str(uuid.uuid4()))
    assert _ids(_guess(w, agent)) == [w.pumps["id"]], "the case is a real match"
    lane = str(uuid.uuid4())
    _exec(w.p, "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, category, "
               "position) VALUES (CAST(:i AS uuid), CAST(:o AS uuid), CAST(:node AS uuid), "
               "'Triage', 'triage', 5)", i=lane, o=w.p.org_a, node=w.space["id"])
    _exec(w.p, "UPDATE pm_tasks SET status_id = CAST(:l AS uuid) WHERE id = CAST(:t AS uuid)",
          l=lane, t=tid)
    assert _guess(w, agent) == NOBODY
    assert _ids(_guess(w)) == [w.pumps["id"]]


@pytest.mark.parametrize("line", [
    "कल का मौसम", "ग्राहक को बिल भेजो", "vitamin C or D", "東京都の件"])
def test_r8_a_text_in_another_script_or_of_short_words_gives_no_wrong_guess(
    w: Any, line: str,
) -> None:
    for name in ("काम", "बिक्री", "C D", "京都"):
        _node(w, w.space, name)
    _task(w, w.pumps, "बिक्री का काम")
    assert _guess(w, line=line) == NOBODY


def test_r8_a_like_task_in_hindi_is_found_by_its_whole_words(w: Any) -> None:
    _task(w, w.pumps, "पानी टंकी मरम्मत करो")
    answer = _guess(w, line="पानी टंकी मरम्मत")
    assert answer["strength"] == "strong" and _ids(answer) == [w.pumps["id"]]
    assert answer["why"] == {"kind": "similar", "words": ["पानी", "टंकी", "मरम्मत"]}


@pytest.mark.parametrize("status", ["done", "stopped"])
@pytest.mark.parametrize("on_parent", [False, True])
def test_r8_a_finished_project_is_weak_at_most(w: Any, status: str, on_parent: bool) -> None:
    """It still takes a task, so the guess offers it and never files there. A
    paused project is not finished, and neither is the project beside it."""
    child = _node(w, w.site, "Quasar turbine overhaul")
    for running in ("queued", "active", "on_hold"):
        _set(w, child, status=running)
        assert _guess(w)["strength"] == "strong", running
    _set(w, child, status="active")
    _set(w, w.site if on_parent else child, status=status)
    answer = _guess(w)
    assert (answer["strength"], answer["project"]["id"]) == ("weak", child["id"])
    assert _guess(w, line="pump upkeep")["strength"] == "strong"


# ── 3. The eval leaves a task out ───────────────────────────────────────────


def test_r8_a_left_out_task_is_not_its_own_like_task(w: Any) -> None:
    tid = _task(w, w.pumps)

    async def with_it(db: Any, vis: Any) -> Any:
        return guess.answer_of(await guess.guess_standings(db, vis, TEXT))

    async def without(db: Any, vis: Any) -> Any:
        return guess.answer_of(
            await guess.guess_standings(db, vis, TEXT, exclude_task_ids=[tid]))
    assert _ids(_in_session(w, w.m, with_it)) == [w.pumps["id"]]
    assert _in_session(w, w.m, without) == NOBODY


# ── 4. The flag, the body, the writes and the log ───────────────────────────


def _statements(w: Any, user: Any, body: Any) -> tuple[Any, list[str]]:
    seen: list[str] = []

    def record(_conn, _cursor, statement, *_args) -> None:
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        return _post(w, user, body), seen
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def test_r8_the_flag_off_is_404_with_no_sql(w: Any, monkeypatch) -> None:
    on, on_sql = _statements(w, w.m, {"text": TEXT})
    assert on.status_code == 200 and on_sql, "the count is not blind"
    assert not [s for s in on_sql if s.split()[0].upper() in ("INSERT", "UPDATE", "DELETE")]
    for value in ("", str(uuid.uuid4())):
        monkeypatch.setattr(get_settings(), "plain_flow_orgs", value, raising=False)
        # A body that the route would refuse gets the 404 too.
        for body in ({"text": TEXT}, {"text": "x" * 501}, {}):
            off, off_sql = _statements(w, w.m, body)
            assert off.status_code == 404, off.text
            assert off_sql == []


def test_r8_the_body_is_the_text_and_nothing_else(w: Any) -> None:
    assert _post(w, w.m, {"text": "x" * 500}).status_code == 200
    for body in ({"text": "x" * 501}, {}, {"text": TEXT, "organization_id": w.p.org_b},
                 {"text": TEXT, "exclude_task_ids": []}):
        assert _post(w, w.m, body).status_code == 422
    for line in ("", "  ", "a\x00b", "50% _off_ \\ 'x'"):
        assert _guess(w, line=line) == NOBODY


def test_r8_the_log_and_an_error_hold_no_text(w: Any, monkeypatch, caplog) -> None:
    """One line for each guess: the strength, the kind and the time. A failed
    statement carries its binds, so its error must hide them."""
    _task(w, w.pumps)
    caplog.set_level(logging.DEBUG)
    with structlog.testing.capture_logs() as lines:
        _guess(w)
    mine = [line for line in lines if line["event"] == "projects.guess"]
    assert len(mine) == 1
    assert {k: v for k, v in mine[0].items() if k != "ms"} == {
        "event": "projects.guess", "log_level": "info", "strength": "strong", "kind": "similar"}
    assert isinstance(mine[0]["ms"], int)
    said = f"{lines} {caplog.text}".lower()
    for word in ("quasar", "turbine", "overhaul", "pump upkeep", w.pumps["id"], M):
        assert word.lower() not in said

    real = similar.shared_words_sql
    monkeypatch.setattr(similar, "shared_words_sql",
                        lambda vis, n: real(vis, n).replace("t.archived_at", "t.no_such_column"))
    with pytest.raises(DBAPIError) as caught:
        _post(w, w.m, {"text": TEXT})
    assert "no_such_column" in str(caught.value), "the statement did fail"
    assert "Quasar" not in str(caught.value)


def test_r8_a_read_past_its_limit_answers_none(w: Any, monkeypatch, caplog) -> None:
    _task(w, w.pumps)
    assert _guess(w)["strength"] == "strong"
    real = similar.shared_words_sql
    monkeypatch.setattr(guess, "READ_MS", 300)
    monkeypatch.setattr(similar, "shared_words_sql", lambda vis, n: real(vis, n).replace(
        "SELECT", "SELECT /* slow */", 1).replace("WHERE", "WHERE pg_sleep(20) IS NOT NULL AND", 1))
    caplog.set_level(logging.DEBUG)
    started = time.perf_counter()
    with structlog.testing.capture_logs() as lines:
        assert _guess(w) == NOBODY
    assert time.perf_counter() - started < 15, "the read stopped before its end"
    mine = [line for line in lines if line["event"] == "projects.guess"]
    assert [(m["strength"], m["kind"]) for m in mine] == [("none", "timeout")]
    assert "quasar" not in f"{lines} {caplog.text}".lower()


def test_r8_the_time_limit_ends_with_the_request(w: Any) -> None:
    """The limit is LOCAL. One engine and one connection, so the read after the
    guess runs where the guess ran. A guess that works commits, and a rollback
    would hide a limit of the session. Mutation: ``false`` in
    ``guess._READ_LIMIT_SQL`` -> red."""
    from acb_common.db import tenant_session

    async def read() -> tuple[int, str]:
        async with tenant_session(w.m.organization_id) as db:
            row = (await db.execute(text(
                "SELECT pg_backend_pid(), current_setting('statement_timeout')"))).one()
            return row[0], row[1]

    async def go() -> tuple[Any, Any, Any]:
        async with _session(w.p) as call:
            before = await read()
            answer = await call(w.m, "POST", "/projects/my/guess", {"text": "website redesign"})
            return before, answer.json()["strength"], await read()
    before, strength, after = asyncio.run(go())
    assert strength == "strong"
    assert after == before, "the same connection, and the same limit as before"


# ── 5. The eval (`scripts/eval_project_guess.py`) ───────────────────────────


def test_r8_the_eval_counts_and_prints_no_title_and_no_name(w: Any) -> None:
    """Two tasks with one title in one project find each other. A lone title
    finds nothing, because the task under test is left out."""
    from scripts import eval_project_guess as ev

    for _ in range(2):
        _task(w, w.pumps, owner=OWNER)
    _task(w, w.site, "Solitary unicorn banner", owner=OWNER)

    async def go() -> Any:
        async with _session(w.p):
            return await ev.run([w.p.org_a], sample=50, seconds=120)
    asked, notes = asyncio.run(go())
    assert len(asked) == 3 and notes["organizations"] == 1
    assert sorted(a.place for a in asked) == [-1, 0, 0]
    lines = ev.report(asked, notes)
    assert "strong: 66.7% (2/3)" in lines and "strong and right: 100.0% (2/2)" in lines
    said = "\n".join(lines).lower()
    for secret in ("quasar", "unicorn", "pump", "website", DOMAIN, w.pumps["id"], w.p.org_a):
        assert secret.lower() not in said
