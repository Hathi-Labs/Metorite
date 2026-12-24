"""WS-55 MCP-G28b (Metorite task 2541): the batch path, on a real Postgres (R8).

Spec: ``project-docs/specs/external_agent_access.md`` §9.2, "MCP-G28b, the
batch path: six decisions" (owner, 2026-12-09). Route:
``apps/services/gateway/gateway/routes/projects/batch.py``.

**Hermetic** (no database). The edge holds a copy of the item codes and of
the seven fields. A test pins each copy equal to the gateway.

**R8** (the class carries ``_DB_GATE``). The real ``/projects`` router runs
as the non-privileged role of the phase-4 rehearsal. The fixture seeds its
own data (decision 5): the target org gets 20,000 tasks in 40 projects with
2 activities each, and two other orgs get 5,000 tasks each. It proves:

* the write of one call binds the tenant once, in one transaction. The
  watchers and the notices of the PATCH run after the commit, in one more
  transaction that binds once too;
* the write of 10 items and the write of 50 items run the same number of
  statements, so no statement runs in a loop;
* the whole call of 10 and of 50 items, with its watchers, mentions, links
  and jobs after the commit, stays inside 14 + 18 statements for each item.
  The time is printed and gates nothing (QA-5855, task 5867);
* a mention notifies and makes a watcher, and the editor watches each
  changed task, as on the PATCH;
* each of 50 changed titles gets its link;
* a value that its column cannot hold fails its own item;
* two calls with crossed id sets end with no deadlock and no 500;
* a failed item never stops the others: a task of another org reads as not
  found, a stale ``If-Match`` gives the conflict of its item, an archived
  project refuses its item, and a field outside the seven fails its item
  before any write;
* each task that changed gets one ``field_change`` row;
* a database error rolls the whole call back, and each item answers busy;
* an empty list and a list of 51 items get 422.

**The mutations (R7).** ``G`` is ``apps/services/gateway/gateway/routes/projects``.
Commit first, and restore from HEAD.

* P1. ``G/batch.py``: in ``_write_set``, run one ``SELECT 1`` for each item
  that passes (the planted query in a loop) ->
  ``test_10_and_50_items_run_the_same_statements``.
* P2. ``G/batch.py``: drop ``ORDER BY t.id`` and lock each row by its own
  read in the order of the call -> ``test_10_and_50_items_run_the_same_statements``
  and ``test_crossed_id_sets_end_with_no_deadlock_and_no_500``.
* P3. ``G/batch.py``: drop the ``except SQLAlchemyError`` of ``batch_edit``
  -> ``test_a_database_error_rolls_the_whole_call_back``.
* P4. ``G/batch.py``: ``_judge`` skips the archive check ->
  ``test_a_failed_item_never_stops_the_others``.
* P5. ``G/core.py``: ``record_field_changes`` writes nothing ->
  ``test_a_failed_item_never_stops_the_others``.
* P6. ``G/batch.py``: in the loop of ``_watch_and_mention``, run one more
  ``SELECT 1`` for each changed task (a query in the pass after the commit) ->
  ``test_the_whole_call_stays_inside_its_statement_budget``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_batch_path_r8.py -v -rs -s
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from agent_edge import tools
from gateway.routes.projects import batch
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit.test_decisions import _principal
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_sprint_store_r8 import (
    _WAIT,
    _member,
    _node,
    _session,
    _settle,
    _until_lock_waits,
)

ROUTE = "/projects/tasks/batch"

#: Decision 5: the size of the seed and the budget.
TARGET_TASKS = 20_000
TARGET_PROJECTS = 40
ACTIVITIES_PER_TASK = 2
OTHER_TASKS = 5_000
#: The statements of the WHOLE call (the write, and the watchers, mentions,
#: links and jobs after the commit): 14 + 18 for each item. Measured on
#: 2026-12-10: 183 for 10 items and 866 for 50, so about 12 + 17.1 for each
#: item. One more query for each item raises 50 items to 916 and fails.
STATEMENTS_FIXED = 14
STATEMENTS_PER_ITEM = 18


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic: the copies of the edge
# ═══════════════════════════════════════════════════════════════════════════


def test_the_edge_maps_each_item_code_of_the_gateway():
    codes = {
        batch.ITEM_NOT_FOUND,
        batch.ITEM_STALE,
        batch.ITEM_ARCHIVED,
        batch.ITEM_FIELD,
        batch.ITEM_EMPTY,
        batch.ITEM_INVALID,
        batch.ITEM_BUSY,
        batch.ITEM_FENCE,
    }
    assert set(tools.BATCH_ITEM_TEXTS) == codes
    assert tools.BATCH_ITEM_TEXTS[batch.ITEM_FIELD] == tools.TEXT_BULK_FIELD
    # SW-16b: an item outside the write fence reads the fence text of the edge.
    assert batch.ITEM_FENCE == tools.WRITE_FENCE_CODE
    assert tools.BATCH_ITEM_TEXTS[batch.ITEM_FENCE] == tools.TEXT_WRITE_FENCE
    assert "update_task" in tools.TEXT_BULK_FIELD


def test_the_edge_and_the_gateway_take_the_same_seven_fields():
    from gateway.routes.projects.automation import PATCHABLE_FIELDS

    assert tuple(tools.BATCH_FIELDS) == tuple(batch.BATCH_FIELDS) == tuple(PATCHABLE_FIELDS)
    assert len(batch.BATCH_FIELDS) == 7


def test_the_cap_of_a_call_is_the_one_number():
    """Decision 4: the cap stays 50, with no second number."""
    from acb_auth import agent_oauth

    assert batch.MAX_BATCH == tools.MAX_BULK_UPDATES == agent_oauth.WRITE_ROWS_PER_CALL == 50


def test_the_route_answers_a_race_as_409():
    import inspect

    source = inspect.getsource(batch)
    assert '@router.post("/tasks/batch")\n@transient_as_409' in source


# ═══════════════════════════════════════════════════════════════════════════
# R8: the seed of decision 5
# ═══════════════════════════════════════════════════════════════════════════


def _bound(p: Any, org: str):
    """One admin transaction bound to *org*, as the seed of the rehearsal
    binds each org (FORCE RLS holds for a managed owner too)."""

    @contextlib.contextmanager
    def go():
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            yield c

    return go()


def _new_org(p: Any, slug: str) -> str:
    org = str(uuid.uuid4())
    with _bound(p, org) as c:
        c.execute(
            text("INSERT INTO organization (id, slug, display_name) VALUES (:id, :s, :s)"),
            {"id": org, "s": slug},
        )
    return org


def _seed_tasks(
    p: Any,
    org: str,
    creator: str,
    projects: list[dict[str, Any]],
    count: int,
    *,
    activities: int = 0,
    tag: str,
    base: int = 1_000_000,
) -> None:
    """*count* tasks spread over *projects*, in one statement, and
    *activities* field_change rows for each task, in one more."""
    root, lane = projects[0]["root"], projects[0]["lanes"]["todo"]
    with _bound(p, org) as c:
        c.execute(
            text(
                "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id,"
                " task_number, status_id, title, created_by)"
                " SELECT gen_random_uuid(), CAST(:o AS uuid),"
                "        (CAST(:projects AS uuid[]))[1 + (g % :np)], CAST(:root AS uuid),"
                "        :base + g, CAST(:s AS uuid), :tag || ' ' || g, :e"
                "   FROM generate_series(1, :n) AS g"
            ),
            {
                "o": org,
                "projects": [n["id"] for n in projects],
                "np": len(projects),
                "root": root,
                "s": lane,
                "tag": tag,
                "e": creator,
                "n": count,
                "base": base,
            },
        )
        if activities:
            c.execute(
                text(
                    "INSERT INTO pm_activities (type, task_id, meta, created_by)"
                    " SELECT 'field_change', t.id,"
                    "        jsonb_build_object('changes', jsonb_build_array(jsonb_build_object("
                    "          'field', 'importance', 'old', NULL, 'new', k))), :e"
                    "   FROM pm_tasks t CROSS JOIN generate_series(1, :a) AS k"
                    "  WHERE t.organization_id = CAST(:o AS uuid) AND t.title LIKE :tag || ' %'"
                ),
                {"o": org, "e": creator, "a": activities, "tag": tag},
            )


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    ns = SimpleNamespace(p=p)
    ns.alice = "alice@batch-r8.test"
    ns.bob = "bob@batch-r8-b.test"
    ns.cleo = "cleo@batch-r8-c.test"
    ns.org_c = _new_org(p, "batch-r8-c")
    _member(p, p.org_a, ns.alice)
    _member(p, p.org_b, ns.bob)
    _member(p, ns.org_c, ns.cleo)
    ns.ana = "ana@batch-r8.test"
    _member(p, p.org_a, ns.ana)
    ns.space = _node(p, p.org_a, ns.alice, grants=(ns.alice, ns.ana))
    ns.projects = [_node(p, p.org_a, ns.alice, parent=ns.space) for _ in range(TARGET_PROJECTS)]
    ns.archived = _node(p, p.org_a, ns.alice, parent=ns.space)
    _seed_tasks(
        p,
        p.org_a,
        ns.alice,
        ns.projects,
        TARGET_TASKS,
        activities=ACTIVITIES_PER_TASK,
        tag="g28b seed",
    )
    _seed_tasks(p, p.org_a, ns.alice, [ns.archived], 3, tag="g28b archived", base=2_000_000)
    with p.admin_engine.begin() as c:
        c.execute(
            text("UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:p AS uuid)"),
            {"p": ns.archived["id"]},
        )
    for org, who, tag in ((p.org_b, ns.bob, "g28b other b"), (ns.org_c, ns.cleo, "g28b other c")):
        space = _node(p, org, who, grants=(who,))
        _seed_tasks(p, org, who, [space], OTHER_TASKS, tag=tag)
    with p.admin_engine.begin() as c:
        c.execute(text("ANALYZE pm_tasks"))
        c.execute(text("ANALYZE pm_activities"))
        ns.ids = [
            str(r.id)
            for r in c.execute(
                text(
                    "SELECT id FROM pm_tasks WHERE organization_id = CAST(:o AS uuid)"
                    " AND title LIKE 'g28b seed %' ORDER BY task_number"
                ),
                {"o": p.org_a},
            )
        ]
        ns.archived_ids = [
            str(r.id)
            for r in c.execute(text("SELECT id FROM pm_tasks WHERE title LIKE 'g28b archived %'"))
        ]
        ns.foreign = [
            str(r.id)
            for r in c.execute(
                text("SELECT id FROM pm_tasks WHERE title LIKE 'g28b other %' LIMIT 2")
            )
        ]
    assert len(ns.ids) == TARGET_TASKS
    # The target of the links: the task number 123 in the root of the space.
    ns.target_number = 123
    _seed_tasks(
        p, p.org_a, ns.alice, [ns.projects[0]], 1, tag="g28b target", base=ns.target_number - 1
    )
    with p.admin_engine.connect() as c:
        ns.target = str(
            c.execute(text("SELECT id FROM pm_tasks WHERE title LIKE 'g28b target %'")).scalar()
        )
    ns.u_alice = _principal(ns.alice, p.org_a)
    ns.next = 0
    return ns


def _take(w: Any, n: int) -> list[str]:
    """*n* seeded tasks that no other test of this module used."""
    out = w.ids[w.next : w.next + n]
    w.next += n
    assert len(out) == n, "the seed ran out of tasks"
    return out


def _row(w: Any, task: str) -> Any:
    with w.p.admin_engine.connect() as c:
        return c.execute(
            text("SELECT * FROM pm_tasks WHERE id = CAST(:t AS uuid)"), {"t": task}
        ).one()


def _version(w: Any, task: str) -> str:
    return _row(w, task).updated_at.isoformat()


def _changes(w: Any, tasks: list[str], since: Any) -> dict[str, list[Any]]:
    with w.p.admin_engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT task_id, meta FROM pm_activities WHERE type = 'field_change'"
                " AND task_id = ANY(CAST(:t AS uuid[])) AND created_at >= :since"
            ),
            {"t": tasks, "since": since},
        ).fetchall()
    out: dict[str, list[Any]] = {}
    for r in rows:
        meta = r.meta if isinstance(r.meta, dict) else json.loads(r.meta)
        out.setdefault(str(r.task_id), []).append(meta)
    return out


def _now(w: Any) -> Any:
    with w.p.admin_engine.connect() as c:
        return c.execute(text("SELECT clock_timestamp()")).scalar()


def _items(tasks: list[str], **fields: Any) -> dict[str, Any]:
    return {"items": [{"task_id": t, "fields": dict(fields)} for t in tasks]}


class _Statements:
    """Each statement, transaction and tenant bind that the engines run
    while it listens. The engine of the app is async, and its sync core
    fires the events of ``Engine``."""

    def __init__(self) -> None:
        self.statements: list[str] = []
        #: The statements of each transaction, in the order of its begin.
        self.by_transaction: list[list[str]] = []
        self.begins = 0
        self.ends = 0

    def _statement(self, conn, cursor, statement, parameters, context, executemany) -> None:
        self.statements.append(statement)
        if self.by_transaction:
            self.by_transaction[-1].append(statement)

    def _begin(self, conn) -> None:
        self.begins += 1
        self.by_transaction.append([])

    @property
    def write(self) -> list[str]:
        """The statements of the write transaction: the first of the call,
        the one with the locked read."""
        assert self.by_transaction and any(
            "FOR UPDATE OF t" in s for s in self.by_transaction[0]
        ), self.by_transaction
        return self.by_transaction[0]

    def _end(self, conn) -> None:
        self.ends += 1

    @property
    def binds(self) -> int:
        return sum("set_config('app.tenant_id'" in s for s in self.statements)

    @contextlib.contextmanager
    def listen(self):
        hooks = (
            ("before_cursor_execute", self._statement),
            ("begin", self._begin),
            ("commit", self._end),
            ("rollback", self._end),
        )
        for name, fn in hooks:
            event.listen(Engine, name, fn)
        try:
            yield self
        finally:
            for name, fn in hooks:
                event.remove(Engine, name, fn)


async def _counted(call: Any, user: Any, body: dict[str, Any]) -> tuple[Any, _Statements]:
    seen = _Statements()
    with seen.listen():
        r = await call(user, "POST", ROUTE, body)
    return r, seen


@_DB_GATE
class TestTheBatchPathOnARealDatabase:
    async def test_the_seed_is_the_size_of_decision_5(self, world):
        p = world.p
        with p.admin_engine.connect() as c:
            per_org = dict(
                c.execute(
                    text(
                        "SELECT organization_id::text, count(*) FROM pm_tasks"
                        " WHERE title LIKE 'g28b seed %' OR title LIKE 'g28b other %'"
                        " GROUP BY 1"
                    )
                ).fetchall()
            )
            projects = c.execute(
                text(
                    "SELECT count(DISTINCT project_id) FROM pm_tasks WHERE title LIKE 'g28b seed %'"
                )
            ).scalar()
            activities = c.execute(
                text(
                    "SELECT count(*) FROM pm_activities a JOIN pm_tasks t ON t.id = a.task_id"
                    " WHERE t.title LIKE 'g28b seed %'"
                )
            ).scalar()
        assert per_org == {p.org_a: TARGET_TASKS, p.org_b: OTHER_TASKS, world.org_c: OTHER_TASKS}
        assert projects == TARGET_PROJECTS
        assert activities >= TARGET_TASKS * ACTIVITIES_PER_TASK

    async def test_one_call_binds_once_in_one_transaction(self, world):
        async with _session(world.p) as call:
            r, seen = await _counted(call, world.u_alice, _items(_take(world, 50), importance=3))
        assert r.status_code == 200, r.text
        assert r.json()["changed"] == 50
        # Decision 2: the write is ONE transaction with ONE tenant bind. The
        # watchers of the editor run after the commit, in one more
        # transaction that binds once too.
        assert sum("set_config('app.tenant_id'" in s for s in seen.write) == 1, seen.write
        assert any(s.startswith("UPDATE pm_tasks t SET") for s in seen.write)
        assert (seen.begins, seen.ends) == (2, 2), (seen.begins, seen.ends)
        assert seen.binds == seen.begins

    async def test_10_and_50_items_run_the_same_statements(self, world):
        """Decision 2: no query in a loop in the write transaction. The count
        holds for a change of a number and for a change of a title, which
        folds nothing. The watchers, the notices and the links run after the
        commit, as the PATCH of one task runs them for its task."""
        counts = {}
        async with _session(world.p) as call:
            for n in (10, 50):
                tasks = _take(world, n)
                r, seen = await _counted(call, world.u_alice, _items(tasks, importance=2))
                assert r.status_code == 200 and r.json()["changed"] == n, r.text
                counts[("number", n)] = len(seen.write)
                r, seen = await _counted(
                    call,
                    world.u_alice,
                    {
                        "items": [
                            {
                                "task_id": t,
                                "fields": {"title": f"g28b count {n} {i}", "leveraged": True},
                            }
                            for i, t in enumerate(tasks)
                        ]
                    },
                )
                assert r.status_code == 200 and r.json()["changed"] == n, r.text
                counts[("title", n)] = len(seen.write)
        assert counts[("number", 10)] == counts[("number", 50)], counts
        assert counts[("title", 10)] == counts[("title", 50)], counts
        print(f"\nMCP-G28b statements of one call: {counts}")

    async def test_the_whole_call_stays_inside_its_statement_budget(self, world):
        """The budget of the whole call (QA-5855, task 5867): the write, then
        the watchers, a mention notice for each task and a link for each task.
        A wall-clock bound turned red on a loaded runner, so this counts the
        statements of ALL transactions of one call. The count does not depend
        on the load. A query that a later edit adds for each item raises the
        slope, and the case fails. The time of the call is printed and gates
        nothing (decision 4 gave the 1 s p95 as a goal, not as a gate)."""
        totals: list[tuple[int, int]] = []
        timings: list[float] = []
        async with _session(world.p) as call:
            for n_items in (10, 50, 50):
                tasks = _take(world, n_items)
                body = {
                    "items": [
                        {
                            "task_id": t,
                            "if_match": _version(world, t),
                            "fields": {
                                "title": f"g28b budget {n_items} {i} #{world.target_number}",
                                "description": f"For @{world.ana} {n_items} {i}",
                                "importance": 1 + i % 3,
                                "estimate_mins": 30,
                            },
                        }
                        for i, t in enumerate(tasks)
                    ]
                }
                seen = _Statements()
                started = time.perf_counter()
                with seen.listen():
                    r = await call(world.u_alice, "POST", ROUTE, body)
                timings.append(time.perf_counter() - started)
                assert r.status_code == 200 and r.json()["changed"] == n_items, r.text
                totals.append((n_items, len(seen.statements)))
        print(f"\nMCP-G28b statements of the whole call: {totals}, seconds {timings}")
        for n_items, count in totals:
            budget = STATEMENTS_FIXED + STATEMENTS_PER_ITEM * n_items
            assert count <= budget, (n_items, count, budget, totals)

    async def test_crossed_id_sets_end_with_no_deadlock_and_no_500(self, world, monkeypatch):
        """Two calls with the same 50 tasks, in opposite order, wait behind a
        held row. When it goes, both end, each with 50 changes. The work after
        the commit of each call ends with no failure too."""
        warned: list[str] = []
        real_warning = batch._log.warning

        def warning(event_name: str, **kw: Any) -> None:
            warned.append(event_name)
            real_warning(event_name, **kw)

        monkeypatch.setattr(batch._log, "warning", warning)
        tasks = _take(world, 50)
        held = tasks[25]
        first = second = None
        async with _session(world.p) as call:
            with world.p.admin_engine.connect() as holder:
                tx = holder.begin()
                holder.execute(
                    text("SELECT 1 FROM pm_tasks WHERE id = CAST(:t AS uuid) FOR UPDATE"),
                    {"t": held},
                )
                try:
                    first = asyncio.ensure_future(
                        call(
                            world.u_alice,
                            "POST",
                            ROUTE,
                            {"items": [{"task_id": t, "fields": {"importance": 1}} for t in tasks]},
                        )
                    )
                    second = asyncio.ensure_future(
                        call(
                            world.u_alice,
                            "POST",
                            ROUTE,
                            {
                                "items": [
                                    {"task_id": t, "fields": {"importance": 3}}
                                    for t in reversed(tasks)
                                ]
                            },
                        )
                    )
                    # The text of the visibility clause is long, and Postgres
                    # cuts the text that it shows. The head of the read names
                    # the archive column.
                    await _until_lock_waits(world.p, "project_archived_at", n=2)
                finally:
                    tx.rollback()
            try:
                answers = await asyncio.wait_for(asyncio.gather(first, second), _WAIT)
            finally:
                await _settle(first, second)
        for r in answers:
            assert r.status_code == 200, r.text
            assert r.json()["changed"] == 50, r.json()["results"][:2]
        assert {_row(world, t).importance for t in tasks} in ({1}, {3})
        # The work after the commit ran for both calls too, in id order, so
        # the watcher rows did not deadlock.
        assert warned == [], warned
        with world.p.admin_engine.connect() as c:
            watched = c.execute(
                text(
                    "SELECT count(*) FROM pm_task_watchers WHERE watcher = :w"
                    " AND task_id = ANY(CAST(:t AS uuid[]))"
                ),
                {"w": world.alice, "t": tasks},
            ).scalar()
        assert watched == 50

    async def test_a_failed_item_never_stops_the_others(self, world):
        good, stale, field, empty = _take(world, 4)
        old_stale = _version(world, stale)
        with world.p.admin_engine.begin() as c:
            c.execute(
                text(
                    "UPDATE pm_tasks SET title = 'g28b moved on', updated_at = now()"
                    " WHERE id = CAST(:t AS uuid)"
                ),
                {"t": stale},
            )
        field_before = _row(world, field)
        since = _now(world)
        async with _session(world.p) as call:
            r = await call(
                world.u_alice,
                "POST",
                ROUTE,
                {
                    "items": [
                        {"task_id": world.foreign[0], "fields": {"title": "g28b leak"}},
                        {"task_id": stale, "if_match": old_stale, "fields": {"title": "g28b late"}},
                        {"task_id": world.archived_ids[0], "fields": {"title": "g28b archived"}},
                        {"task_id": field, "fields": {"title": "g28b field", "tags": ["x"]}},
                        {"task_id": empty, "fields": {}},
                        {"task_id": "not-a-uuid", "fields": {"title": "x"}},
                        {
                            "task_id": good,
                            "if_match": _version(world, good),
                            "fields": {"title": "g28b good", "importance": 3},
                        },
                    ]
                },
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert [(x["ok"], x.get("error")) for x in body["results"]] == [
            (False, batch.ITEM_NOT_FOUND),
            (False, batch.ITEM_STALE),
            (False, batch.ITEM_ARCHIVED),
            (False, batch.ITEM_FIELD),
            (False, batch.ITEM_EMPTY),
            (False, batch.ITEM_NOT_FOUND),
            (True, None),
        ]
        assert (body["changed"], body["failed"]) == (1, 6)
        assert body["results"][6]["task"]["title"] == "g28b good"
        # Nothing of a failed item landed, and the other org kept its row.
        assert _row(world, stale).title == "g28b moved on"
        assert _row(world, field).updated_at == field_before.updated_at
        assert _row(world, world.archived_ids[0]).title.startswith("g28b archived ")
        with world.p.admin_engine.connect() as c:
            assert (
                c.execute(
                    text("SELECT title FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                    {"t": world.foreign[0]},
                ).scalar()
                != "g28b leak"
            )
        # Decision 6: one field_change row for the task that changed.
        changes = _changes(world, [good, stale, field, world.archived_ids[0]], since)
        assert list(changes) == [good]
        [meta] = changes[good]
        assert {c["field"] for c in meta["changes"]} == {"title", "importance"}

    async def test_a_plain_error_after_the_commit_leaves_the_write_standing(
        self, world, monkeypatch
    ):
        """P3-c of the re-verify. A helper of the pass after the commit raises
        a plain RuntimeError. The call still answers 200, the write stays,
        and the pass logs its one line."""
        warned: list[str] = []
        real_warning = batch._log.warning

        def warning(event_name: str, **kw: Any) -> None:
            warned.append(event_name)
            real_warning(event_name, **kw)

        async def broken(*_: Any, **__: Any) -> list[str]:
            raise RuntimeError("the watcher helper failed")

        monkeypatch.setattr(batch._log, "warning", warning)
        monkeypatch.setattr(batch, "ensure_watchers", broken)
        [task] = _take(world, 1)
        async with _session(world.p) as call:
            r = await call(world.u_alice, "POST", ROUTE, _items([task], importance=2))
        assert r.status_code == 200, r.text
        assert r.json()["changed"] == 1
        assert _row(world, task).importance == 2
        assert warned == ["projects.batch.follow_up_failed"]

    def _jobs_on(self, world: Any, monkeypatch: Any, orgs: str) -> None:
        """The worker on with the two align kinds, and ALIGN_JOBS_ORGS and
        TRIAGE_VERDICT_ORGS set to *orgs*."""
        from acb_common import get_settings
        from gateway.align import trigger
        from gateway.jobs import worker

        settings = get_settings()
        monkeypatch.setattr(settings, "job_queue", True, raising=False)
        monkeypatch.setattr(settings, "align_jobs_orgs", orgs, raising=False)
        monkeypatch.setattr(settings, "triage_verdict_orgs", orgs, raising=False)
        monkeypatch.setattr(settings, "task_vectors_orgs", "", raising=False)
        monkeypatch.setattr(worker, "kinds", lambda: [trigger.KIND, trigger.TRIAGE_KIND])

    def _pending_intake(self, world: Any, task: str) -> None:
        with _bound(world.p, world.p.org_a) as c:
            c.execute(
                text(
                    "INSERT INTO pm_intake (task_id, organization_id, created_by)"
                    " VALUES (CAST(:t AS uuid), CAST(:o AS uuid), :e)"
                ),
                {"t": task, "o": world.p.org_a, "e": world.alice},
            )

    def _queued(self, world: Any, tasks: list[str]) -> set[tuple[str, str]]:
        with world.p.admin_engine.connect() as c:
            return {
                (r.kind, r.task_id)
                for r in c.execute(
                    text(
                        "SELECT kind, payload->>'task_id' AS task_id FROM jobs"
                        " WHERE kind IN ('align.check', 'align.triage')"
                        "   AND payload->>'task_id' = ANY(:t)"
                    ),
                    {"t": tasks},
                )
            }

    async def test_a_new_text_queues_the_jobs_of_the_patch(self, world, monkeypatch):
        """P2 of the diff review. A retitle queues align.check and
        align.triage, after the commit. A change that keeps the text equal
        queues none, and the write keeps its 10 statements. The tenth is the
        one read of the root mask for the whole answer (task 6656)."""
        self._jobs_on(world, monkeypatch, world.p.org_a)
        retitled, same, number = _take(world, 3)
        for task in (retitled, same):
            self._pending_intake(world, task)
        same_title = _row(world, same).title
        async with _session(world.p) as call:
            r, seen = await _counted(
                call,
                world.u_alice,
                {
                    "items": [
                        {"task_id": retitled, "fields": {"title": "g28b jobs, new title"}},
                        {"task_id": same, "fields": {"title": same_title}},
                        {"task_id": number, "fields": {"importance": 2}},
                    ]
                },
            )
        assert r.status_code == 200 and r.json()["changed"] == 3, r.text
        assert len(seen.write) == 10, seen.write
        assert self._queued(world, [retitled, same, number]) == {
            ("align.check", retitled),
            ("align.triage", retitled),
        }

    async def test_an_org_that_is_off_queues_no_job(self, world, monkeypatch):
        self._jobs_on(world, monkeypatch, "")
        [task] = _take(world, 1)
        self._pending_intake(world, task)
        async with _session(world.p) as call:
            r = await call(
                world.u_alice,
                "POST",
                ROUTE,
                {"items": [{"task_id": task, "fields": {"title": "g28b jobs off, new title"}}]},
            )
        assert r.status_code == 200 and r.json()["changed"] == 1, r.text
        assert self._queued(world, [task]) == set()

    async def test_one_failed_task_after_the_commit_keeps_the_others(self, world, monkeypatch):
        """P3-3 of the diff review. Each task of the pass after the commit
        runs in its own savepoint. A task whose watcher write fails logs one
        line, and the watcher and the notice of the other task stay."""
        bad, good = sorted(_take(world, 2))
        real = batch.ensure_watchers
        warned: list[str] = []
        real_warning = batch._log.warning

        def warning(event_name: str, **kw: Any) -> None:
            warned.append(event_name)
            real_warning(event_name, **kw)

        async def failing(db: Any, task_id: str, recipients: Any, *, by: str) -> list[str]:
            if task_id == bad:
                await db.execute(text("SELECT 1 / 0"))
            return await real(db, task_id, recipients, by=by)

        monkeypatch.setattr(batch._log, "warning", warning)
        monkeypatch.setattr(batch, "ensure_watchers", failing)
        async with _session(world.p) as call:
            r = await call(
                world.u_alice,
                "POST",
                ROUTE,
                {
                    "items": [
                        {"task_id": t, "fields": {"description": f"Ask @{world.ana} now."}}
                        for t in (bad, good)
                    ]
                },
            )
        assert r.status_code == 200 and r.json()["changed"] == 2, r.text
        assert warned == ["projects.batch.follow_up_failed"]
        with world.p.admin_engine.connect() as c:
            watchers = {
                (str(x.task_id), x.watcher)
                for x in c.execute(
                    text(
                        "SELECT task_id, watcher FROM pm_task_watchers"
                        " WHERE task_id = ANY(CAST(:t AS uuid[]))"
                    ),
                    {"t": [bad, good]},
                )
            }
            notices = {
                str(x.task_id)
                for x in c.execute(
                    text(
                        "SELECT task_id FROM pm_notifications WHERE kind = 'mention'"
                        " AND task_id = ANY(CAST(:t AS uuid[]))"
                    ),
                    {"t": [bad, good]},
                )
            }
        assert watchers == {(good, world.alice), (good, world.ana)}
        assert notices == {good}

    async def test_the_gateway_refuses_an_agent_value_for_its_item(self, world):
        """P3-2 of the diff review. A signed agent sends importance 3 straight
        to the route. The gateway copy of the agent limits
        (``tasks._refuse_agent_values``) fails that item alone."""
        from acb_auth import AgentScope

        agent = _principal(
            world.alice,
            world.p.org_a,
            agent=AgentScope(
                connection_id=str(uuid.uuid4()),
                pinned_projects=(world.space["id"],),
                actor_via="mcp:test",
            ),
        )
        bad, good = _take(world, 2)
        async with _session(world.p) as call:
            r = await call(
                agent,
                "POST",
                ROUTE,
                {
                    "items": [
                        {"task_id": bad, "fields": {"importance": 3}},
                        {"task_id": good, "fields": {"importance": 2}},
                    ]
                },
            )
        assert r.status_code == 200, r.text
        assert [(x["ok"], x.get("error")) for x in r.json()["results"]] == [
            (False, batch.ITEM_INVALID),
            (True, None),
        ]
        assert _row(world, bad).importance != 3

    async def test_a_database_error_rolls_the_whole_call_back(self, world, monkeypatch):
        """The UPDATE runs, then the field-change write fails in the database.
        Nothing stays, and each item answers busy."""
        tasks = _take(world, 5)
        before = {t: _row(world, t).title for t in tasks}

        async def broken(db: Any, **_: Any) -> None:
            await db.execute(text("SELECT 1 / 0"))

        monkeypatch.setattr(batch, "record_field_changes", broken)
        since = _now(world)
        async with _session(world.p) as call:
            r = await call(world.u_alice, "POST", ROUTE, _items(tasks, title="g28b rolled back"))
        assert r.status_code == 200, r.text
        body = r.json()
        assert [(x["ok"], x["error"]) for x in body["results"]] == [(False, batch.ITEM_BUSY)] * 5
        assert (body["changed"], body["failed"]) == (0, 5)
        assert {t: _row(world, t).title for t in tasks} == before
        assert _changes(world, tasks, since) == {}

    async def test_a_mention_notifies_and_each_editor_watches_as_on_the_patch(self, world):
        """P2-1 of the review. The batch uses the helpers of the PATCH: the
        editor watches each changed task, and a new mention in a description
        notifies the person and makes them a watcher. A mention that the
        description held before notifies nobody again."""
        named, plain = _take(world, 2)
        body = {
            "items": [
                {"task_id": named, "fields": {"description": f"Ask @{world.ana} first."}},
                {"task_id": plain, "fields": {"importance": 2}},
            ]
        }
        async with _session(world.p) as call:
            r = await call(world.u_alice, "POST", ROUTE, body)
            assert r.status_code == 200 and r.json()["changed"] == 2, r.text
            again = await call(
                world.u_alice,
                "POST",
                ROUTE,
                {
                    "items": [
                        {
                            "task_id": named,
                            "fields": {"description": f"Ask @{world.ana} first, today."},
                        }
                    ]
                },
            )
            assert again.status_code == 200 and again.json()["changed"] == 1, again.text
        with world.p.admin_engine.connect() as c:
            watchers = {
                (str(r.task_id), r.watcher)
                for r in c.execute(
                    text(
                        "SELECT task_id, watcher FROM pm_task_watchers"
                        " WHERE task_id = ANY(CAST(:t AS uuid[]))"
                    ),
                    {"t": [named, plain]},
                )
            }
            notices = c.execute(
                text(
                    "SELECT recipient, kind FROM pm_notifications WHERE task_id = CAST(:t AS uuid)"
                ),
                {"t": named},
            ).fetchall()
        assert watchers == {(named, world.alice), (named, world.ana), (plain, world.alice)}
        assert [(n.recipient, n.kind) for n in notices] == [(world.ana, "mention")]

    async def test_50_items_each_get_the_link_of_their_new_title(self, world):
        """P2-2 of the review. ``link_from_text`` reads at most 25 tasks in
        one save, so the batch sends its tasks in groups. Each of 50 titles
        that names #123 gets its link."""
        tasks = _take(world, 50)
        body = {
            "items": [
                {"task_id": t, "fields": {"title": f"g28b link {i} #{world.target_number}"}}
                for i, t in enumerate(tasks)
            ]
        }
        async with _session(world.p) as call:
            r = await call(world.u_alice, "POST", ROUTE, body)
        assert r.status_code == 200 and r.json()["changed"] == 50, r.text
        with world.p.admin_engine.connect() as c:
            linked = {
                str(x.source_task_id)
                for x in c.execute(
                    text(
                        "SELECT source_task_id FROM pm_task_links"
                        " WHERE target_task_id = CAST(:g AS uuid) AND link_type = 'relates_to'"
                        "   AND source_task_id = ANY(CAST(:t AS uuid[]))"
                    ),
                    {"g": world.target, "t": tasks},
                )
            }
        assert linked == set(tasks)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("importance", 40_000),
            ("importance", -40_000),
            ("estimate_mins", 2**31),
            ("title", "bad\x00title"),
            ("description", "bad\x00text"),
        ],
    )
    async def test_a_value_its_column_cannot_hold_fails_alone(self, world, field, value):
        """P3-5 of the review. Postgres would refuse the value and roll the
        whole call back. The check in memory fails that item alone."""
        bad, good = _take(world, 2)
        async with _session(world.p) as call:
            r = await call(
                world.u_alice,
                "POST",
                ROUTE,
                {
                    "items": [
                        {"task_id": bad, "fields": {field: value}},
                        {"task_id": good, "fields": {"importance": 2}},
                    ]
                },
            )
        assert r.status_code == 200, r.text
        assert [(x["ok"], x.get("error")) for x in r.json()["results"]] == [
            (False, batch.ITEM_INVALID),
            (True, None),
        ]
        assert _row(world, good).importance == 2

    @pytest.mark.parametrize("count", [0, 51])
    async def test_an_empty_or_an_oversize_list_gets_422(self, world, count):
        tasks = world.ids[-count:] if count else []
        async with _session(world.p) as call:
            r = await call(world.u_alice, "POST", ROUTE, _items(tasks, importance=1))
        assert r.status_code == 422, r.text

    async def test_a_task_twice_gets_422(self, world):
        [task] = _take(world, 1)
        async with _session(world.p) as call:
            r = await call(
                world.u_alice,
                "POST",
                ROUTE,
                {
                    "items": [
                        {"task_id": task, "fields": {"importance": 1}},
                        {"task_id": task.upper(), "fields": {"importance": 2}},
                    ]
                },
            )
        assert r.status_code == 422, r.text
