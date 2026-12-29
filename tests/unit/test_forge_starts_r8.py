"""FORGE-3 (task 5956) and FORGE-3b (task 6022): the start order of Metorite Forge (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.3, §4.4, §4.5 and §14.2
FORGE-3 (Done when). Migration: the file that creates ``pm_agent_run_starts``,
found by its CONTENT, never by number (R1).

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. The world is the one of
``test_agent_runs_r8.py``: org A with a member, a task and a live connection,
and org B with its own. This file adds one machine record (a seat) for each
connection that it uses.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_forge_starts_r8.py -v -rxs

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py``,
``R`` is ``routes/projects/agent_runs.py`` and ``M`` is the migration.

* M1. ``R`` writes the member's prompt on the joined run of a Forge start.
  ``test_a_double_click_joins_the_run_and_writes_no_second_order``.
* M2. ``S`` drops ``_require_forge`` from a route.
  ``test_with_the_flag_off_each_route_is_404``.
* M3. ``M`` drops FORCE RLS.
  ``test_the_table_has_force_rls_and_the_role_cannot_bypass_it`` (R8), and
  ``test_the_policy_text_of_the_file_is_the_tenant_form_of_655`` (hermetic).
* M4. ``S`` reads the stored state, with no derived ``cancelled``.
  ``test_an_order_24_hours_old_reads_cancelled``.
* M5. ``S`` sends the text as it is. ``test_a_start_with_no_text_gets_the_wish``.
* M6 (FORGE-3b). ``S`` writes the order in a session of its own.
  ``test_a_failed_order_insert_leaves_no_run``.
* M7 (FORGE-3b). ``S`` :func:`free_stale_own_run` drops the takeover.
  ``test_a_stale_own_run_does_not_block_its_member``.
* M8 (FORGE-3b). ``S`` :func:`forge_start` drops the flag test.
  ``test_with_the_flag_off_the_member_start_writes_no_order``.
* M9 (FORGE-3b). ``M`` drops ``NULLIF`` or ``WITH CHECK`` from the policy.
  ``test_the_policy_text_of_the_file_is_the_tenant_form_of_655``.
* M10 (FORGE-3b fix). ``S`` :func:`skips_prompt` skips each join.
  ``test_a_follow_up_on_a_live_run_writes_a_prompt_with_the_flag_on``.
* M12 (FORGE-3b fix 2). ``S`` :func:`skips_prompt` skips on a ``created``
  run for any text (it drops the compare with the first prompt).
  ``test_another_text_on_a_created_run_gets_the_old_409`` and
  ``test_a_join_skips_the_prompt_only_on_a_created_run_or_a_starts_call``.
* M11 (FORGE-3b fix). ``R`` calls the takeover before the replay read.
  ``test_a_replay_with_the_key_of_a_stale_run_takes_nothing_over``.

FORGE-9c (task 6109), the class ``TestAStatedStart``. ``G`` is the call of
``_refuse_stated_join`` at the head of the join in ``R``.

* M13. Delete ``G``. Each ``..._gets_409`` case goes red.
* M14. Move ``G`` after ``_write_activity``. The 409 rolls the prompt back, so only the 409 text of a created run goes red.
* M15. Move ``G`` before ``_replay_start``.
  ``test_a_stated_replay_returns_the_first_answer`` goes red.
* M16. ``G`` fires for ``new_run`` None or false.
  ``test_a_start_that_does_not_state_it_is_unchanged`` goes red.
* M17. ``G`` drops ``via is None``. No R8 case sees it, because the 422 of
  an agent comes first. ``test_stated_join_refuses_only_a_person`` pins it.
"""

from __future__ import annotations

import asyncio
import inspect
import re
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_agent_run_exclusive import _seed_task as _claimable_task
from tests.unit.test_agent_runs_r8 import (  # noqa: F401 — fixtures
    _act,
    _count,
    _principal,
    _seed_connection,
    _session,
    w,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]


def _route(task: str) -> str:
    return f"/projects/tasks/{task}/starts"


def _by_content(marker: str) -> str:
    found = [p.read_text(encoding="utf-8")
             for p in (_ROOT / "infra" / "postgres").glob("[0-9]*.sql")
             if marker in p.read_text(encoding="utf-8")]
    assert len(found) == 1, len(found)
    return found[0]


def _migration() -> str:
    return _by_content("CREATE TABLE IF NOT EXISTS pm_agent_run_starts")


def _run_route(task: str) -> str:
    return f"/projects/tasks/{task}/agent-runs"


#: The tenant form of 655: the setting in NULLIF, so '' reads no row.
_TENANT_FORM = "organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic
# ═══════════════════════════════════════════════════════════════════════════


class TestTheShape:

    def test_the_body_names_no_member_and_no_org(self) -> None:
        """R5. The member and the tenant come from the session."""
        assert set(starts.StartOrderIn.model_fields) == {"connection_id", "text", "agent"}

    def test_the_migration_holds_the_states_and_force_rls(self) -> None:
        sql = _migration()
        for state in starts.START_STATES:
            assert f"'{state}'" in sql
        assert "ALTER TABLE pm_agent_run_starts FORCE  ROW LEVEL SECURITY" in sql
        assert "WHERE state IN ('waiting', 'taken', 'running', 'stopping')" in sql
        assert sql.count("CREATE UNIQUE INDEX") == 1

    def test_the_migration_is_expand_only(self) -> None:
        body = "\n".join(ln for ln in _migration().splitlines() if not ln.startswith("--"))
        for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "DELETE FROM",
                     "ALTER TABLE pm_agent_runs", "ALTER TABLE pm_tasks"):
            assert word not in body, word
        assert not re.search(r"^\s*UPDATE\s", body, re.MULTILINE), "the file writes no row"

    def test_the_run_opens_by_the_member_start(self) -> None:
        """The route calls the one member start and copies none of it."""
        source = inspect.getsource(starts.post_start_order)
        assert "agent_runs.start_agent_run(" in source
        assert "INSERT INTO pm_agent_runs" not in inspect.getsource(starts)
        # FORGE-3b: one door. The route writes no order and opens no session.
        for word in ("_INSERT_SQL", "_tenant_session(", "db.execute("):
            assert word not in source, word

    def test_the_member_start_writes_the_order_in_its_own_transaction(self) -> None:
        """FORGE-3b. The three hooks sit inside the one session of the run,
        in the order of the checks: the project, then the Forge checks, then
        the gate, then the run, then the order."""
        from gateway.routes.projects import agent_runs

        source = inspect.getsource(agent_runs.start_agent_run)
        marks = ("forge.forge_start(", "_tenant_session()", "load_visible_task(",
                 "forge.check_start(", "_replay_start(", "forge.free_stale_own_run(",
                 "_gate_task(", "_INSERT_RUN_SQL", "forge.write_order(",
                 "forge.with_start(")
        at = [source.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))
        assert source.count("_tenant_session()") == 1
        check = inspect.getsource(starts.check_start)
        marks = ("assert_task_project_open(", "check_person(")
        at = [check.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))
        # The takeover is after the replay read, never inside the checks.
        assert "_take_over(" not in check
        assert "_take_over(" in inspect.getsource(starts.free_stale_own_run)

    async def test_a_join_skips_the_prompt_only_on_a_created_run_or_a_starts_call(
            self) -> None:
        """FORGE-3b review P1. A plain start skips the prompt only on a
        ``created`` run with the same text as its first prompt. A ``/starts``
        call always skips it. Any other join keeps its prompt."""
        from types import SimpleNamespace

        class _Db:
            """The first prompt of the run is *first*."""

            def __init__(self, first: str | None) -> None:
                self.first = first

            async def execute(self, *_: Any) -> Any:
                return SimpleNamespace(scalar=lambda: self.first)

        def plain(body: str) -> Any:
            return starts.StartIn(connection_id=str(uuid.uuid4()), body=body)

        door = starts.SeatStartIn(connection_id=str(uuid.uuid4()), body="x")
        rid = str(uuid.uuid4())
        created = SimpleNamespace(id=rid, status="created")
        live = SimpleNamespace(id=rid, status="in_progress")
        same = _Db("Fix it.")
        assert await starts.skips_prompt(same, created, plain("  Fix it. "), on=True)
        assert not await starts.skips_prompt(same, created, plain("Other."), on=True)
        assert await starts.skips_prompt(
            _Db(starts.DEFAULT_WISH), created, plain(starts.DEFAULT_WISH), on=True)
        assert await starts.skips_prompt(same, live, door, on=True)
        for status in ("in_progress", "awaiting", "stopping"):
            run = SimpleNamespace(id=rid, status=status)
            assert not await starts.skips_prompt(same, run, plain("Fix it."), on=True)
        assert not await starts.skips_prompt(same, created, plain("Fix it."), on=False)
        assert not await starts.skips_prompt(same, live, door, on=False)

    def test_the_policy_text_of_the_file_is_the_tenant_form_of_655(self) -> None:
        """FORGE-3b item 5. The file itself holds ENABLE, FORCE and one policy
        with USING and WITH CHECK in the NULLIF form of 655. So a broken
        policy in this file alone goes red with no database."""
        sql = _migration()
        notices = _by_content("CREATE TABLE IF NOT EXISTS pm_agent_run_notices")
        assert notices.count(_TENANT_FORM) == 2, "655 changed its tenant form"
        block = re.search(r"DO \$rls\$(.*?)\$rls\$;", sql, re.DOTALL)
        assert block is not None, "the RLS block is gone"
        body = block.group(1)
        assert "ALTER TABLE pm_agent_run_starts ENABLE ROW LEVEL SECURITY;" in body
        assert "ALTER TABLE pm_agent_run_starts FORCE  ROW LEVEL SECURITY;" in body
        policy = re.search(
            r"CREATE POLICY pm_agent_run_starts_tenant_isolation ON pm_agent_run_starts\s+"
            r"USING\s+\((.*?)\)\s+WITH CHECK\s+\((.*?)\);", body, re.DOTALL)
        assert policy is not None, "the policy has no USING and WITH CHECK"
        assert policy.group(1) == policy.group(2) == _TENANT_FORM, policy.groups()
        assert sql.count("CREATE POLICY") == 1
        assert "relrowsecurity" in body and "relforcerowsecurity" in body


# ═══════════════════════════════════════════════════════════════════════════
# R8: the world
# ═══════════════════════════════════════════════════════════════════════════


def seat(p: Any, org: str, member: str, connection: str) -> str:
    """One machine record (a seat) of *member* on *connection*. FORGE-4a: a
    seat is a machine that reported a Foreman, so the row says it did."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
            " foreman_seen_at) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :m, now())"
            " ON CONFLICT DO NOTHING"),
            {"o": org, "c": connection, "m": member})
    return connection


@pytest.fixture
def f(w, monkeypatch):  # noqa: F811 — a fixture
    """The world of the agent runs, with a seat for each connection, the
    flag on, and no order of the last test."""
    if getattr(w, "forge3", None) is None:
        p = w.p
        w.seat_a = seat(p, p.org_a, w.a_email, w.conn_a)
        w.seat_b = seat(p, p.org_b, "ea12-b@runs-r8.test", w.conn_b)
        w.conn_c = _seed_connection(p, p.org_a, w.c_email)
        w.seat_c = seat(p, p.org_a, w.c_email, w.conn_c)
        # A live connection of A with no machine record.
        w.bare_a = _seed_connection(p, p.org_a, w.a_email)
        w.m_email = "ea12-m@runs-r8.test"
        w.conn_m = _seed_connection(p, p.org_a, w.m_email)
        w.seat_m = seat(p, p.org_a, w.m_email, w.conn_m)
        w.forge3 = True
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_run_starts"))
    return w


async def order(call: Any, who: Any, task: str, connection: str, **body: Any) -> Any:
    return await call(who, "POST", _route(task), {"connection_id": connection, **body})


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestTheStartOrder:

    async def test_the_table_has_force_rls_and_the_role_cannot_bypass_it(
            self, f, app_engine) -> None:  # noqa: F811
        with app_engine.connect() as c:
            role = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).first()
            forced = c.execute(text(
                "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class"
                " WHERE relname = 'pm_agent_run_starts'")).scalar()
        assert role is not None and not role[0] and not role[1]
        assert forced is True

    async def test_a_double_click_joins_the_run_and_writes_no_second_order(self, f) -> None:
        """FORGE-3b item 2. The second start of the same member joins the open
        run (EA12-6): 200, ``created: false``, the same run and order. No
        second order and no second prompt. ``/starts`` skips the prompt for
        any text. ``/agent-runs`` skips it for the SAME text as the first
        prompt (here the standard wish)."""
        async with _session(f.p) as call:
            first = await order(call, f.a, f.task_a, f.seat_a, agent="claude")
            second = await order(call, f.a, f.task_a, f.seat_a, text="Again.")
            third = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": starts.DEFAULT_WISH})
        assert first.status_code == 201, first.text
        got = first.json()
        assert got["created"] is True
        assert got["run"]["status"] == "created"
        assert got["start"]["state"] == "waiting"
        assert got["start"]["run_id"] == got["run"]["id"]
        assert got["start"]["seat_connection_id"] == f.seat_a
        assert got["start"]["member_email"] == f.a_email
        assert got["start"]["agent"] == "claude"
        assert got["start"]["kind"] == "work"
        for joined in (second, third):
            assert joined.status_code == 200, joined.text
            assert joined.json()["created"] is False
            assert joined.json()["run"]["id"] == got["run"]["id"]
            assert joined.json()["start"] == got["start"]
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 1

    async def test_two_starts_at_once_give_one_run_one_order_one_prompt(self, f) -> None:
        """FORGE-3b item 2, the race. Two starts of one member at once: one
        makes the run, the other joins it."""
        async with _session(f.p) as call:
            got = await asyncio.gather(
                order(call, f.a, f.task_a, f.seat_a),
                order(call, f.a, f.task_a, f.seat_a))
        assert sorted(g.status_code for g in got) == [200, 201], [g.text for g in got]
        assert got[0].json()["run"]["id"] == got[1].json()["run"]["id"]
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 1

    async def test_a_failed_order_insert_leaves_no_run(self, f, monkeypatch) -> None:
        """FORGE-3b item 1. The run and its order commit together. An insert
        of the order that fails (a CHECK here) rolls back the run and its
        prompt too, so no run stays ``created`` with no order."""
        monkeypatch.setattr(starts, "_INSERT_SQL", starts._INSERT_SQL.replace(
            ":kind, 'waiting'", ":kind, 'no_such_state'"))
        failed = None
        async with _session(f.p) as call:
            try:
                got = await call(f.a, "POST", _run_route(f.task_a),
                                 {"connection_id": f.seat_a, "body": "Fix it."})
                failed = got.status_code >= 500
            except DBAPIError:
                failed = True
        assert failed is True
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_the_member_start_at_a_seat_writes_the_order(self, f) -> None:
        """FORGE-3b item 3. ``/agent-runs`` is the one door: with the flag on,
        a person who names a seat gets the run and its order."""
        async with _session(f.p) as call:
            got = await call(f.a, "POST", _run_route(f.task_a),
                             {"connection_id": f.seat_a, "body": "Fix it.", "agent": "codex"})
        assert got.status_code == 201, got.text
        body = got.json()
        assert set(body) == {"run", "created", "start"}
        assert body["start"]["run_id"] == body["run"]["id"]
        assert body["start"]["agent"] == "codex"
        assert body["start"]["state"] == "waiting"
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1

    async def test_with_the_flag_off_the_member_start_writes_no_order(
            self, f, monkeypatch) -> None:
        """FORGE-3b item 3. Off, ``/agent-runs`` is the start of before: 201,
        the keys ``run`` and ``created`` only, one prompt, and no order. A CLI
        key is 422, as the body model refused it before."""
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            got = await call(f.a, "POST", _run_route(f.task_a),
                             {"connection_id": f.seat_a, "body": "Fix it."})
            again = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Again."})
            keyed = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "x", "agent": "claude"})
        assert got.status_code == 201, got.text
        assert set(got.json()) == {"run", "created"}
        # The join of before: the text is a prompt on the open run, and the
        # status machine refuses a prompt on a `created` run with 409.
        assert again.status_code == 409, again.text
        assert keyed.status_code == 422, keyed.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 1

    async def test_an_agent_start_writes_no_order(self, f) -> None:
        """FORGE-3b item 3. A start with no seat (an agent's own start) is the
        start of before, with the flag on too."""
        async with _session(f.p) as call:
            got = await call(f.agent_a, "POST", _run_route(f.task_a), {})
            keyed = await call(f.agent_a, "POST", _run_route(f.task_a), {"agent": "claude"})
        assert got.status_code == 201, got.text
        assert set(got.json()) == {"run", "created"}
        assert keyed.status_code == 422, keyed.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_the_checks_hold_on_the_member_start(self, f) -> None:
        """FORGE-3b item 3. On ``/agent-runs``, a seat of another member is
        403 ``not_your_machine`` (it was 422 before the flag), and a hidden
        task is 404 first."""
        async with _session(f.p) as call:
            other = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_c, "body": "x"})
            hidden = await call(f.m, "POST", _run_route(f.task_a),
                                {"connection_id": f.seat_c, "body": "x"})
        assert other.status_code == 403, other.text
        assert other.json()["detail"]["error"] == "not_your_machine"
        assert hidden.status_code == 404, hidden.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    async def test_an_editor_sign_in_keeps_the_start_of_before(self, f) -> None:
        """FORGE-3b. A connection with no machine record is not a seat (an
        editor sign-in, §11.4 ``when_open``). With the flag on, ``/agent-runs``
        starts it as before and writes no order. A CLI key on it is 422.
        ``/starts`` refuses it with 403: ``test_forge_checks_r8.py``,
        ``test_an_own_connection_with_no_machine_record_gets_403``."""
        async with _session(f.p) as call:
            keyed = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.bare_a, "body": "x", "agent": "claude"})
            got = await call(f.a, "POST", _run_route(f.task_a),
                             {"connection_id": f.bare_a, "body": "x"})
        assert keyed.status_code == 422, keyed.text
        assert got.status_code == 201, got.text
        assert set(got.json()) == {"run", "created"}
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_the_archived_guard_holds_on_the_member_start(self, f) -> None:
        archive = ("UPDATE pm_projects SET archived_at = {} WHERE id ="
                   " (SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid))")
        with f.p.admin_engine.begin() as c:
            c.execute(text(archive.format("now()")), {"t": f.task_a})
        try:
            async with _session(f.p) as call:
                got = await call(f.a, "POST", _run_route(f.task_a),
                                 {"connection_id": f.seat_a, "body": "x"})
        finally:
            with f.p.admin_engine.begin() as c:
                c.execute(text(archive.format("NULL")), {"t": f.task_a})
        assert got.status_code == 409, got.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_a_follow_up_on_a_live_run_writes_a_prompt_with_the_flag_on(
            self, f) -> None:
        """FORGE-3b review P1. With the flag on, a new start (a new key) of the
        member on their own ``in_progress`` run is a follow-up. It joins the
        run, writes its prompt as before, and writes no second order."""
        async with _session(f.p) as call:
            first = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix it."})
            assert first.status_code == 201, first.text
            run = first.json()["run"]["id"]
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = 'in_progress',"
                               " started_at = now() WHERE id = CAST(:r AS uuid)"), {"r": run})
            more = await call(f.a, "POST", _run_route(f.task_a),
                              {"connection_id": f.seat_a, "body": "Also the tests.",
                               "idempotency_key": uuid.uuid4().hex})
        assert more.status_code == 200, more.text
        assert more.json()["created"] is False
        assert more.json()["run"]["id"] == run
        assert more.json()["start"]["run_id"] == run
        with f.p.admin_engine.connect() as c:
            bodies = [r[0] for r in c.execute(text(
                "SELECT content ->> 'body' FROM pm_agent_run_activities"
                " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt'"
                " ORDER BY created_at"), {"r": run})]
        assert bodies == ["Fix it.", "Also the tests."]
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1

    async def test_a_second_start_on_a_created_run_writes_no_prompt_or_order(
            self, f) -> None:
        """FORGE-3b review P1. On ``/agent-runs`` with the flag on, a second
        start with the SAME text on a run that is still ``created`` is the
        double click that the order covers: 200, no second prompt and no
        second order."""
        async with _session(f.p) as call:
            first = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix it."})
            again = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix it.",
                                "idempotency_key": uuid.uuid4().hex})
        assert first.status_code == 201, first.text
        assert again.status_code == 200, again.text
        assert again.json()["run"]["id"] == first.json()["run"]["id"]
        assert again.json()["start"] == first.json()["start"]
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 1

    async def test_another_text_on_a_created_run_gets_the_old_409(self, f) -> None:
        """FORGE-3b review P1, round 2. With the flag on, another text on a run
        that is still ``created`` takes the old path. The status machine
        answers 409 "The agent has not picked this run up yet", as with the
        flag off, so the screen keeps the text. No second prompt, no order."""
        async with _session(f.p) as call:
            first = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix it."})
            other = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix the tests too."})
        assert first.status_code == 201, first.text
        assert other.status_code == 409, other.text
        assert "not picked this run up" in other.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 1

    async def test_with_the_flag_off_a_follow_up_on_a_live_run_is_unchanged(
            self, f, monkeypatch) -> None:
        """Off, a follow-up on an ``in_progress`` run is a prompt, as before,
        and the answer has no ``start`` key. This case pins the old behavior.
        No mutation of fix rounds 1 and 2 can fail it, because the flag-off
        path never reaches :func:`skips_prompt` past its ``on`` test."""
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            first = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix it."})
            assert first.status_code == 201, first.text
            run = first.json()["run"]["id"]
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = 'in_progress',"
                               " started_at = now() WHERE id = CAST(:r AS uuid)"), {"r": run})
            more = await call(f.a, "POST", _run_route(f.task_a),
                              {"connection_id": f.seat_a, "body": "Also the tests."})
        assert more.status_code == 200, more.text
        assert set(more.json()) == {"run", "created"}
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities"
                           " WHERE type = 'prompt'") == 2
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_a_replay_with_the_key_of_a_stale_run_takes_nothing_over(
            self, f) -> None:
        """FORGE-3b review P3. The replay read comes before the takeover. A
        replay with the key of the stale run answers that run and leaves it
        open: no ``abandoned`` and no new run."""
        key = uuid.uuid4().hex
        async with _session(f.p) as call:
            first = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "Fix it.",
                                "idempotency_key": key})
            assert first.status_code == 201, first.text
            run = first.json()["run"]["id"]
            with f.p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE pm_agent_runs SET last_activity_at = now() - interval '3 hours',"
                    " last_signal_at = NULL WHERE id = CAST(:r AS uuid)"), {"r": run})
            replay = await call(f.a, "POST", _run_route(f.task_a),
                                {"connection_id": f.seat_a, "body": "Fix it.",
                                 "idempotency_key": key})
        assert replay.status_code == 200, replay.text
        assert replay.json()["run"]["id"] == run
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs"
                           " WHERE status = 'abandoned'") == 0

    async def test_a_stale_own_run_does_not_block_its_member(self, f) -> None:
        """FORGE-3b item 4. The own run of a person is found with no lease, so
        a ``created`` run with no Foreman held its member for ever. Now a
        Forge start moves it to ``abandoned`` when its lease ended, and opens
        a new run. The old order then reads ``cancelled``."""
        async with _session(f.p) as call:
            first = await order(call, f.a, f.task_a, f.seat_a)
            assert first.status_code == 201, first.text
            old_run = first.json()["run"]["id"]
            with f.p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE pm_agent_runs SET last_activity_at = now() - interval '3 hours',"
                    " last_signal_at = NULL WHERE id = CAST(:r AS uuid)"), {"r": old_run})
            second = await order(call, f.a, f.task_a, f.seat_a)
            read = await call(f.a, "GET", _route(f.task_a))
        assert second.status_code == 201, second.text
        assert second.json()["created"] is True
        assert second.json()["run"]["id"] != old_run
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"
                           " AND status = 'abandoned'", r=old_run) == 1
        states = {s["run_id"]: s["state"] for s in read.json()["starts"]}
        assert states == {old_run: "cancelled", second.json()["run"]["id"]: "waiting"}

    async def test_with_the_flag_off_a_stale_own_run_is_joined_as_before(
            self, f, monkeypatch) -> None:
        """The stale rule is of the Forge start only. Off, the start finds the
        stale own run as before: no takeover and no second run. The status
        machine then refuses the prompt on the `created` run (409)."""
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            first = await call(f.a, "POST", _run_route(f.task_a),
                               {"connection_id": f.seat_a, "body": "x"})
            with f.p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE pm_agent_runs SET last_activity_at = now() - interval '3 hours',"
                    " last_signal_at = NULL"))
            second = await call(f.a, "POST", _run_route(f.task_a),
                                {"connection_id": f.seat_a, "body": "y"})
        assert first.status_code == 201, first.text
        assert second.status_code == 409, second.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs"
                           " WHERE status = 'abandoned'") == 0

    async def test_after_24_hours_the_order_and_its_run_keep_nothing(self, f) -> None:
        """FORGE-3b, the 24 h read. The order reads ``cancelled``, and its run
        (idle past the lease) no longer keeps the task: another member's
        start takes it over, and the order still reads ``cancelled``."""
        async with _session(f.p) as call:
            first = await order(call, f.a, f.task_a, f.seat_a)
            assert first.status_code == 201, first.text
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_run_starts SET made_at = now()"
                               " - interval '25 hours'"))
                c.execute(text("UPDATE pm_agent_runs SET last_activity_at = now()"
                               " - interval '25 hours', last_signal_at = NULL"))
            other = await order(call, f.c, f.task_a, f.seat_c)
            read = await call(f.a, "GET", _route(f.task_a))
        assert other.status_code == 201, other.text
        states = {s["run_id"]: s["state"] for s in read.json()["starts"]}
        assert states[first.json()["run"]["id"]] == "cancelled"
        assert states[other.json()["run"]["id"]] == "waiting"

    async def test_another_member_on_a_held_task_gets_409(self, f) -> None:
        async with _session(f.p) as call:
            first = await order(call, f.a, f.task_a, f.seat_a)
            other = await order(call, f.c, f.task_a, f.seat_c)
        assert first.status_code == 201, first.text
        assert other.status_code == 409, other.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1

    async def test_a_start_with_no_text_gets_the_wish(self, f) -> None:
        async with _session(f.p) as call:
            blank = await order(call, f.a, f.task_a, f.seat_a, text="   ")
        assert blank.status_code == 201, blank.text
        with f.p.admin_engine.connect() as c:
            body = c.execute(text(
                "SELECT content ->> 'body' FROM pm_agent_run_activities"
                " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt'"),
                {"r": blank.json()["run"]["id"]}).scalar_one()
        assert body == starts.DEFAULT_WISH == "Work on this task"

    async def test_a_start_with_text_keeps_it(self, f) -> None:
        async with _session(f.p) as call:
            said = await order(call, f.a, f.task_a, f.seat_a, text="Fix the build.")
        assert said.status_code == 201, said.text
        with f.p.admin_engine.connect() as c:
            body = c.execute(text(
                "SELECT content ->> 'body' FROM pm_agent_run_activities"
                " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt'"),
                {"r": said.json()["run"]["id"]}).scalar_one()
        assert body == "Fix the build."

    async def test_an_order_24_hours_old_reads_cancelled(self, f) -> None:
        async with _session(f.p) as call:
            made = await order(call, f.a, f.task_a, f.seat_a)
            assert made.status_code == 201, made.text
            sid = made.json()["start"]["id"]
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_run_starts SET made_at = now()"
                               " - interval '23 hours' WHERE id = CAST(:s AS uuid)"), {"s": sid})
            young = await call(f.a, "GET", _route(f.task_a))
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_run_starts SET made_at = now()"
                               " - interval '24 hours 1 minute' WHERE id = CAST(:s AS uuid)"),
                          {"s": sid})
            old = await call(f.a, "GET", _route(f.task_a))
        assert young.status_code == 200, young.text
        assert [s["state"] for s in young.json()["starts"]] == ["waiting"]
        assert [s["state"] for s in old.json()["starts"]] == ["cancelled"]
        # A read derives it. No writer changed the stored row.
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts"
                           " WHERE state = 'waiting'") == 1

    async def test_an_order_of_org_b_never_shows_to_org_a(self, f, app_engine) -> None:  # noqa: F811
        async with _session(f.p) as call:
            made_b = await order(call, f.b, f.task_b, f.seat_b)
            made_a = await order(call, f.a, f.task_a, f.seat_a)
            read_a = await call(f.a, "GET", _route(f.task_a))
            cross = await call(f.a, "GET", _route(f.task_b))
        assert made_b.status_code == 201, made_b.text
        assert made_a.status_code == 201, made_a.text
        assert [s["id"] for s in read_a.json()["starts"]] == [made_a.json()["start"]["id"]]
        assert cross.status_code == 404, cross.text
        # The app role, bound to org A, reads no row of org B.
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": f.p.org_a})
            orgs = {str(r[0]) for r in c.execute(text(
                "SELECT organization_id FROM pm_agent_run_starts")).all()}
            by_id = c.execute(text(
                "SELECT count(*) FROM pm_agent_run_starts WHERE id = CAST(:s AS uuid)"),
                {"s": made_b.json()["start"]["id"]}).scalar()
        assert orgs == {str(f.p.org_a)}
        assert by_id == 0
        # And it cannot write a row of org B.
        with app_engine.connect() as c, pytest.raises(DBAPIError), c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": f.p.org_a})
            c.execute(text(
                "INSERT INTO pm_agent_run_starts (organization_id, run_id, task_id,"
                " member_email, ordered_by, state) VALUES (CAST(:o AS uuid),"
                " CAST(:r AS uuid), CAST(:t AS uuid), 'x@y.test', 'member', 'ended')"),
                {"o": f.p.org_b, "r": made_b.json()["run"]["id"], "t": f.task_b})

    async def test_with_the_flag_off_each_route_is_404(self, f, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            post = await order(call, f.a, f.task_a, f.seat_a)
            read = await call(f.a, "GET", _route(f.task_a))
        assert post.status_code == 404, post.text
        assert read.status_code == 404, read.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_with_the_flag_off_a_malformed_body_is_404_and_not_422(
            self, f, monkeypatch) -> None:
        """A 422 would show that the dark route exists. The gate is a route
        dependency, so it runs before FastAPI reads the body. Mutation: move
        the gate back into the handler and this case goes red."""
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            got = await call(f.a, "POST", _route(f.task_a), {})
        assert got.status_code == 404, got.text

    async def test_the_flag_of_another_org_does_not_open_this_one(
            self, f, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_orgs", str(f.p.org_b))
        async with _session(f.p) as call:
            post = await order(call, f.a, f.task_a, f.seat_a)
        assert post.status_code == 404, post.text

    async def test_a_signed_agent_gets_403(self, f) -> None:
        agent = _principal(f.a_email, f.p.org_a, agent_connection=f.conn_a)
        async with _session(f.p) as call:
            got = await order(call, agent, f.task_a, f.seat_a)
        assert got.status_code == 403, got.text
        assert got.json()["detail"]["error"] == starts.MEMBER_ONLY
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    async def test_an_unknown_key_in_the_body_is_422(self, f) -> None:
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.seat_a,
                              organization_id=str(uuid.uuid4()))
        assert got.status_code == 422, got.text


# ═══════════════════════════════════════════════════════════════════════════
# FORGE-9c: a stated start never answers a question (task 6109)
# ═══════════════════════════════════════════════════════════════════════════

_PROMPTS = "SELECT count(*) FROM pm_agent_run_activities WHERE type = 'prompt'"
_OTHER_ORIGIN = "https://chatgpt.com"
_OTHER_CLIENT = "https://chatgpt.com/codex-client-metadata"


def test_stated_join_refuses_only_a_person() -> None:
    """Hermetic (M17). The guard refuses a person who states a new run, and
    nothing else. An agent never reaches it with ``new_run`` (422 first)."""
    from fastapi import HTTPException
    from gateway.routes.projects.agent_runs import StartIn, _refuse_stated_join

    with pytest.raises(HTTPException) as refused:
        _refuse_stated_join(None, StartIn(new_run=True))
    assert refused.value.status_code == 409
    for via, value in (("mcp:claude.ai:claude-code", True), (None, False), (None, None)):
        _refuse_stated_join(via, StartIn(new_run=value))


def _other_client(p: Any, org: str, email: str) -> str:
    """A live connection of *email* with ANOTHER client, so another stamp."""
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO agent_connection (organization_id, member_email, client_id,"
            " client_name, client_origin, scopes, pinned_projects, include_personal,"
            " expires_at) VALUES (CAST(:o AS uuid), :m, :client, 'Codex', :origin,"
            " ARRAY['projects:read', 'projects:write'], CAST('{}' AS uuid[]), false,"
            " now() + interval '1 day') RETURNING id"),
            {"o": org, "m": email, "origin": _OTHER_ORIGIN, "client": _OTHER_CLIENT}).scalar())


async def stated(call: Any, who: Any, task: str, connection: str,
                 body: str = "Work on this task", **more: Any) -> Any:
    """A start that states a new run (FORGE-9c), as the chat and the dialog send it."""
    return await call(who, "POST", _run_route(task),
                      {"connection_id": connection, "body": body, "new_run": True, **more})


async def _awaiting(f: Any, call: Any) -> str:
    """A run of A on ``task_a`` that waits on the question "Delete the old table?"."""
    first = await call(f.a, "POST", _run_route(f.task_a),
                       {"connection_id": f.seat_a, "body": "Clean the schema."})
    assert first.status_code == 201, first.text
    run = first.json()["run"]["id"]
    asked = await _act(call, f.agent_a, run, type="elicitation", body="Delete the old table?")
    assert asked.status_code == 201, asked.text
    assert asked.json()["run"]["status"] == "awaiting"
    return run


def _stale(f: Any, run: str) -> None:
    """Past the lease of a run that waits on a question (three leases)."""
    with f.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET last_activity_at = now() - interval '3 days',"
            " last_signal_at = NULL WHERE id = CAST(:r AS uuid)"), {"r": run})


def _run_status(f: Any, run: str) -> str:
    with f.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT status FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
            {"r": run}).scalar_one())


@_DB_GATE
class TestAStatedStart:
    """FORGE-9c. ``new_run: true`` on ``/agent-runs``: the caller wants a NEW
    run. A start that finds the caller's own open run is 409, and it writes no
    prompt, no order and no activity. Mutations: the head of this file."""

    @pytest.mark.parametrize("flag", ["*", ""])
    async def test_a_stated_start_on_an_awaiting_run_gets_409_and_the_question_stays_open(
            self, f, monkeypatch, flag) -> None:
        monkeypatch.setattr(get_settings(), "forge_orgs", flag)
        async with _session(f.p) as call:
            run = await _awaiting(f, call)
            before = _count(f.p, "SELECT count(*) FROM pm_agent_run_activities")
            got = await stated(call, f.a, f.task_a, f.seat_a,
                               idempotency_key=uuid.uuid4().hex)
        assert got.status_code == 409, got.text
        assert got.json()["detail"] == (
            "You already have an agent session on this task. Nothing was sent."
            " Answer it or stop it on the task.")
        assert _run_status(f, run) == "awaiting"
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_activities") == before
        assert _count(f.p, _PROMPTS) == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1

    @pytest.mark.parametrize(("flag", "text_again"),
                             [("*", "Work on this task"), ("", "Another text.")])
    async def test_a_stated_start_on_a_created_run_gets_409(
            self, f, monkeypatch, flag, text_again) -> None:
        """The same text as the first prompt too: the double click of FORGE-3b
        does not apply to a stated start. The answer is the 409 of the guard,
        never the 409 of the status machine (M14: the guard after the write)."""
        monkeypatch.setattr(get_settings(), "forge_orgs", flag)
        async with _session(f.p) as call:
            first = await stated(call, f.a, f.task_a, f.seat_a)
            again = await stated(call, f.a, f.task_a, f.seat_a, body=text_again,
                                 idempotency_key=uuid.uuid4().hex)
        assert first.status_code == 201, first.text
        assert first.json()["created"] is True
        assert again.status_code == 409, again.text
        assert "Nothing was sent" in again.text
        assert _run_status(f, first.json()["run"]["id"]) == "created"
        assert _count(f.p, _PROMPTS) == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == (1 if flag else 0)

    async def test_a_stated_start_on_an_in_progress_run_gets_409(self, f) -> None:
        async with _session(f.p) as call:
            first = await stated(call, f.a, f.task_a, f.seat_a, body="Fix it.")
            assert first.status_code == 201, first.text
            run = first.json()["run"]["id"]
            moved = await _act(call, f.agent_a, run, type="thought", body="On it")
            assert moved.json()["run"]["status"] == "in_progress"
            got = await stated(call, f.a, f.task_a, f.seat_a, body="Also the tests.")
        assert got.status_code == 409, got.text
        assert _run_status(f, run) == "in_progress"
        assert _count(f.p, _PROMPTS) == 1

    async def test_two_stated_starts_at_once_give_one_run_and_no_prompt(self, f) -> None:
        """Two keys: the open-run index decides. One run (201), one 409, and
        ONE prompt, the ``member_start`` of the winner."""
        async with _session(f.p) as call:
            got = await asyncio.gather(
                stated(call, f.a, f.task_a, f.seat_a, idempotency_key=uuid.uuid4().hex),
                stated(call, f.a, f.task_a, f.seat_a, idempotency_key=uuid.uuid4().hex))
        assert sorted(g.status_code for g in got) == [201, 409], [g.text for g in got]
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 1
        won = next(g for g in got if g.status_code == 201).json()["run"]["id"]
        assert _count(f.p, _PROMPTS + " AND run_id = CAST(:r AS uuid)", r=won) == 1
        assert _count(f.p, _PROMPTS) == 1

    async def test_two_stated_starts_with_one_key_at_once_replay(self, f) -> None:
        """One key: the loser replays the winner, 200 with ``created: false``."""
        key = uuid.uuid4().hex
        async with _session(f.p) as call:
            got = await asyncio.gather(
                stated(call, f.a, f.task_a, f.seat_a, idempotency_key=key),
                stated(call, f.a, f.task_a, f.seat_a, idempotency_key=key))
        assert sorted(g.status_code for g in got) == [200, 201], [g.text for g in got]
        assert got[0].json()["run"]["id"] == got[1].json()["run"]["id"]
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, _PROMPTS) == 1

    async def test_a_stated_replay_returns_the_first_answer(self, f) -> None:
        """A retry with the same key after a lost 201 is never refused. It
        replays when the run is still ``created`` and when it waits on a
        question."""
        key = uuid.uuid4().hex
        async with _session(f.p) as call:
            first = await stated(call, f.a, f.task_a, f.seat_a, idempotency_key=key)
            assert first.status_code == 201, first.text
            run = first.json()["run"]["id"]
            again = await stated(call, f.a, f.task_a, f.seat_a, idempotency_key=key)
            asked = await _act(call, f.agent_a, run, type="elicitation", body="Delete it?")
            assert asked.json()["run"]["status"] == "awaiting"
            later = await stated(call, f.a, f.task_a, f.seat_a, idempotency_key=key)
        for replay in (again, later):
            assert replay.status_code == 200, replay.text
            assert replay.json()["created"] is False
            assert replay.json()["run"]["id"] == run
        assert _run_status(f, run) == "awaiting"
        assert _count(f.p, _PROMPTS) == 1

    async def test_a_stated_start_takes_a_stale_own_run_over_with_the_flag_on(
            self, f) -> None:
        """Flag on: ``free_stale_own_run`` moves the stale own run to
        ``abandoned`` first, so the stated start opens a NEW run. It writes
        only the ``member_start`` of the new run, never a prompt on the old."""
        async with _session(f.p) as call:
            old = await _awaiting(f, call)
            _stale(f, old)
            got = await stated(call, f.a, f.task_a, f.seat_a)
        assert got.status_code == 201, got.text
        assert got.json()["created"] is True
        assert got.json()["run"]["id"] != old
        assert _run_status(f, old) == "abandoned"
        assert _count(f.p, _PROMPTS + " AND run_id = CAST(:r AS uuid)", r=old) == 1
        assert _count(f.p, _PROMPTS) == 2

    async def test_with_the_flag_off_a_stated_start_gets_409_on_an_open_run(
            self, f, monkeypatch) -> None:
        """Flag off: no takeover of the own run, so the stale own run is
        joined, and the stated start gets the 409. The question stays open."""
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        async with _session(f.p) as call:
            old = await _awaiting(f, call)
            _stale(f, old)
            got = await stated(call, f.a, f.task_a, f.seat_a)
        assert got.status_code == 409, got.text
        assert _run_status(f, old) == "awaiting"
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, _PROMPTS) == 1

    @pytest.mark.parametrize("value", [True, False])
    async def test_an_agent_that_sends_new_run_gets_422(self, f, value) -> None:
        async with _session(f.p) as call:
            got = await call(f.agent_a, "POST", _run_route(f.task_a), {"new_run": value})
        assert got.status_code == 422, got.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    @pytest.mark.parametrize("flag", ["*", ""])
    @pytest.mark.parametrize("sent", [{}, {"new_run": False}, {"new_run": None}])
    async def test_a_start_that_does_not_state_it_is_unchanged(
            self, f, monkeypatch, flag, sent) -> None:
        """No ``new_run``, or false: the join of before. The text is a prompt
        on the awaiting run, and it answers the question (in_progress)."""
        monkeypatch.setattr(get_settings(), "forge_orgs", flag)
        async with _session(f.p) as call:
            run = await _awaiting(f, call)
            got = await call(f.a, "POST", _run_route(f.task_a),
                             {"connection_id": f.seat_a, "body": "Yes, delete it.", **sent})
        assert got.status_code == 200, got.text
        assert set(got.json()) == ({"run", "created", "start"} if flag else {"run", "created"})
        assert got.json()["created"] is False
        assert got.json()["run"]["id"] == run
        assert _run_status(f, run) == "in_progress"
        assert _count(f.p, _PROMPTS) == 2

    async def test_a_stated_start_from_the_same_client_on_another_machine_gets_409(
            self, f) -> None:
        """A person's own run is of the member and the stamp, on any
        connection. So another machine of the same client joins, and the
        stated start gets the 409 with no prompt."""
        async with _session(f.p) as call:
            run = await _awaiting(f, call)
            got = await stated(call, f.a, f.task_a, f.bare_a)
        assert got.status_code == 409, got.text
        assert "Nothing was sent" in got.text
        assert _run_status(f, run) == "awaiting"
        assert _count(f.p, _PROMPTS) == 1

    @pytest.mark.parametrize("flag", ["*", ""])
    async def test_a_stated_start_from_another_client_is_task_held(
            self, f, monkeypatch, flag) -> None:
        """Another stamp of the same member is not the own run. A live run is
        a holder, so the answer is 409 ``task_held``, with no prompt."""
        monkeypatch.setattr(get_settings(), "forge_orgs", flag)
        if getattr(f, "other_client_a", None) is None:
            f.other_client_a = seat(f.p, f.p.org_a, f.a_email,
                                    _other_client(f.p, f.p.org_a, f.a_email))
        async with _session(f.p) as call:
            run = await _awaiting(f, call)
            got = await stated(call, f.a, f.task_a, f.other_client_a)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == "task_held"
        assert _run_status(f, run) == "awaiting"
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 1
        assert _count(f.p, _PROMPTS) == 1


# ── FORGE-8c: a start on the row that "Ask an agent" offers ─────────────────


def _box_token(p: Any, org: str, member: str, name: str, *scopes: str) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO agent_connection (organization_id, member_email, client_id,"
            " client_name, client_origin, scopes, pinned_projects, include_personal,"
            " expires_at, credential, last_used_at) VALUES (CAST(:o AS uuid), :m, :client,"
            " :name, 'https://box.test', CAST(:s AS text[]), CAST('{}' AS uuid[]), false,"
            " now() + interval '1 day', 'box', now()) RETURNING id"),
            {"o": org, "m": member, "client": agent_oauth.BOX_CLIENT_ID, "name": name,
             "s": list(scopes)}).scalar())


def _box_via(connection: str, name: str) -> str:
    """The stamp that branch 0 gives the calls of a box token."""
    return agent_oauth.actor_via_for(
        None, client_id=agent_oauth.BOX_CLIENT_ID, credential=agent_oauth.BOX_CREDENTIAL,
        connection_id=connection, client_name=name)


def _box_agent(member: str, org: str, connection: str, name: str) -> Any:
    """The agent that calls with the box token *connection*."""
    user = _principal(member, org, agent_connection=connection)
    return replace(user, agent=replace(user.agent, actor_via=_box_via(connection, name)))


@_DB_GATE
class TestTheOfferedMachine:

    async def _offered(self, f: Any) -> list[str]:
        """The offered rows of member A, by the function of the list route."""
        from acb_auth import agent_tokens
        from acb_common.db import bind_tenant, release_tenant
        from gateway.routes import agent_access

        scope = bind_tenant(f.p.org_a)
        try:
            rows = [r for r in await agent_tokens.list_connections(
                f.p.org_a, member_email=f.a_email) if r.credential == "box"]
            places = await agent_access._places_of(
                rows, f.a_email, datetime.now(UTC), forge=True)
        finally:
            release_tenant(scope)
        return [cid for cid, place in places.items() if place["offer"]]

    async def test_a_start_on_the_offered_row_writes_an_order_for_the_seat(self, f) -> None:
        """The whole path. The runner token is offered, the start writes an
        order for that seat, and a sync of that seat takes it. The agent then
        claims with its own token, and the machine stays ONE row, with two
        names that differ."""
        p = f.p
        task = _claimable_task(p, p.org_a, f.a_email, n=68_300, grant=f.a_email)
        agents = _box_token(p, p.org_a, f.a_email, "my laptop",
                            "projects:read", "projects:write")
        spare = _box_token(p, p.org_a, f.a_email, "vps", "projects:read", "projects:write")
        runner = seat(p, p.org_a, f.a_email,
                      _box_token(p, p.org_a, f.a_email, "vj-pc", "box:runner"))
        agent = _box_agent(f.a_email, p.org_a, agents, "my laptop")
        try:
            async with _session(p) as call:
                assert set(await self._offered(f)) == {runner, agents, spare}, "not linked yet"
                got = await call(f.a, "POST", _run_route(task),
                                 {"connection_id": runner, "body": "Fix it."})
                assert got.status_code == 201, got.text
                made = got.json()["start"]
                assert (made["seat_connection_id"], made["state"]) == (runner, "waiting")
                taken = await self._sync(f, runner, task)
                assert [o["start_id"] for o in taken["start"]] == [made["id"]]
                claim = await call(agent, "POST", f"/projects/tasks/{task}/claim",
                                   {"start_order": made["id"]})
                assert claim.status_code == 200, claim.text
                assert set(await self._offered(f)) == {runner, spare}
                # FORGE-8e. One write from the machine with no Foreman moves
                # the connection of the run, and changes no row of the list.
                run = got.json()["run"]["id"]
                stray = await call(
                    _box_agent(f.a_email, p.org_a, spare, "vps"), "POST",
                    f"/projects/agent-runs/{run}/activities",
                    {"type": "thought", "body": "A stray line.", "idempotency_key": "stray-8e"})
                assert stray.status_code == 201, stray.text
                with p.admin_engine.connect() as c:
                    holds = c.execute(text(
                        "SELECT CAST(connection_id AS text) FROM pm_agent_runs"
                        " WHERE id = CAST(:r AS uuid)"), {"r": run}).scalar()
                assert holds == spare, "the stray write moved nothing, so this proves nothing"
                assert set(await self._offered(f)) == {runner, spare}
        finally:
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM pm_agent_runs"))
                c.execute(text("DELETE FROM agent_connection WHERE id = ANY(CAST(:i AS uuid[]))"),
                          {"i": [agents, spare, runner]})

    async def test_each_agent_token_of_a_seat_links(self, f) -> None:
        """Two agent tokens claimed orders of one seat. Both are of that
        machine, and not only the one of the newest order."""
        from acb_common.db import bind_tenant, release_tenant

        p = f.p
        tokens = [_box_token(p, p.org_a, f.a_email, n, "projects:read", "projects:write")
                  for n in ("old agents", "new agents")]
        try:
            async with _session(p) as call:
                for n, token in enumerate(tokens):
                    task = _claimable_task(p, p.org_a, f.a_email, n=68_310 + n, grant=f.a_email)
                    got = await order(call, f.a, task, f.seat_a)
                    assert got.status_code == 201, got.text
                    with p.admin_engine.begin() as c:
                        c.execute(text("UPDATE pm_agent_runs SET connection_id = CAST(:c AS uuid),"
                                       " client_via = :v WHERE id = CAST(:r AS uuid)"),
                                  {"c": token, "v": _box_via(token, "agents"),
                                   "r": got.json()["run"]["id"]})
                scope = bind_tenant(p.org_a)
                try:
                    found = await starts.seat_agents(
                        f.a_email, [f.seat_a], tokens, datetime.now(UTC) - timedelta(days=30))
                finally:
                    release_tenant(scope)
            assert found == {f.seat_a: frozenset(tokens)}
        finally:
            with p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM pm_agent_runs"))
                c.execute(text("DELETE FROM agent_connection WHERE id = ANY(CAST(:i AS uuid[]))"),
                          {"i": tokens})

    async def _sync(self, f: Any, runner: str, task: str) -> dict[str, Any]:
        """The orders of one sync of the seat, as ``foreman_sync`` asks for them."""
        from acb_common.db import bind_tenant, release_tenant
        from gateway.routes.projects.core import _tenant_session

        with f.p.admin_engine.connect() as c:
            project = str(c.execute(text(
                "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"), {"t": task}).scalar())
        scope = bind_tenant(f.p.org_a)
        try:
            async with _tenant_session() as db:
                return await starts.sync_orders(
                    db, organization_id=f.p.org_a, seat=runner, me=f.a_email,
                    instance="a" * 16, jobs=[],
                    agents=[{"agent": "claude", "version": "2.1", "signed_in": "yes",
                             "proof": "live"}],
                    folders=[{"label": "app", "project_id": project}])
        finally:
            release_tenant(scope)

    async def test_the_agent_token_of_another_member_never_links(self, f) -> None:
        """The link names the member of the session, not only the ids."""
        from acb_common.db import bind_tenant, release_tenant

        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.seat_a)
            assert got.status_code == 201, got.text
            with f.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET connection_id = CAST(:c AS uuid),"
                               " client_via = :v"),
                          {"c": f.bare_a, "v": _box_via(f.bare_a, "bare")})
            since = datetime.now(UTC) - timedelta(days=30)
            scope = bind_tenant(f.p.org_a)
            try:
                mine = await starts.seat_agents(f.a_email, [f.seat_a], [f.bare_a], since)
                other = await starts.seat_agents(f.c_email, [f.seat_a], [f.bare_a], since)
            finally:
                release_tenant(scope)
            scope = bind_tenant(f.p.org_b)
            try:
                tenant_b = await starts.seat_agents(f.a_email, [f.seat_a], [f.bare_a], since)
            finally:
                release_tenant(scope)
        assert mine == {f.seat_a: frozenset({f.bare_a})}
        assert other == {} and tenant_b == {}
