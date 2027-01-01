"""READY-4 (task 7333): Resume and "Ask for a change" start an agent, or say why not (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §21.12, the rows Y15 to Y18.

The REAL routes run on the promoted catalog, as a role with no BYPASSRLS. The
world is the one of ``test_foreman_sync_r8.py``. It needs
``TENANT_LADDER_DATABASE_URL`` (``scripts/dev_db.sh --export``). Without it
every test SKIPS, and a skip is not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py`` and
``R`` is ``routes/projects/agent_runs.py``.

* M1. ``R`` does not call ``resume_at``. ``test_a_new_agent_goes_on``.
* M2. ``S`` :func:`resume_target` takes a live order too.
  ``test_a_live_agent_gets_the_prompt_as_before``.
* M3. ``S`` drops the test of the member. ``test_only_the_person_of_the_agent``.
* M4. ``R`` calls ``resume_target`` after the prompt and keeps it on a refusal, or
  ``S`` drops the test of the place. ``test_a_machine_that_is_not_ready``.
* M5. ``S`` :func:`_claimed_seat` gives the connection of the run.
  ``test_a_run_with_no_order_goes_to_the_machine_of_its_token``.
* M6. ``S`` makes each order an ``answer``. ``test_a_fix_stays_a_fix``.
* M7. ``R`` drops ``goes_on`` on a replay. ``test_a_new_agent_goes_on``.
* M8. ``S`` :func:`resume_target` drops the return for a live order on a machine
  that answers. ``test_a_live_order_on_a_machine_that_answers``.
* M9. ``R`` ``_mark_refused`` tests no state. ``test_the_card_reads_a_refusal``.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import filters
from sqlalchemy import text

from tests.unit.test_agent_box_health_r8 import (  # noqa: F401 (two are fixtures)
    MEMBER_A2,
    OWNER_A,
    _signed,
    live,
    live_app,
)
from tests.unit.test_foreman_sync_r8 import (  # noqa: F401 (two are fixtures)
    _DB_GATE,
    _ids,
    _order,
    _sql,
    fw,
    person,
    sync,
    world,
)
from tests.unit.test_forge_ready_r8 import (  # noqa: F401 (ready is a fixture)
    CODEX,
    TABLE,
    _task,
    cli,
    facts,
    press,
    ready,
    refused,
    silent,
)

ENDED = "state = 'ended', result = 'done', ended_at = now(), lease_until = NULL"
#: The stored states of a newest order whose process is gone, or never lived.
GONE = {
    "ended": ENDED,
    "refused": "state = 'refused', ended_at = now(), lease_until = NULL",
    "cancelled": "state = 'cancelled', ended_at = now(), lease_until = NULL",
    "waiting": "state = 'waiting', lease_until = NULL",
}


def _strand(ws: Any, run: str) -> None:
    """The run went quiet 3 hours ago, and the sweep missed it two times."""
    _sql(ws, "UPDATE pm_agent_runs SET status = 'in_progress',"
             " last_activity_at = now() - interval '3 hours',"
             " last_agent_activity_at = now() - interval '3 hours'"
             " WHERE id = CAST(:r AS uuid)", r=run)
    _sql(ws, "INSERT INTO pm_agent_run_strands (organization_id, run_id, task_id,"
             " member_email, reason, seen_activity_at, nudged_at, recovered_at, evidence)"
             " SELECT r.organization_id, r.id, r.task_id, r.member_email, 'agent_quiet',"
             f" {filters.run_life_at_sql('r')}, now(), now(), '{{}}' FROM pm_agent_runs r"
             " WHERE r.id = CAST(:r AS uuid)", r=run)


async def _claimed(ws: Any, task: str | None = None) -> tuple[str, str, str]:
    """A job of ``seat_a`` that an agent claimed: the task, the run, the order."""
    if not getattr(ws, "doing", None):  # a claim needs a started lane
        ws.doing = ws.a.status(ws.project, "Doing", "in_progress", 20)
    await sync(ws, **facts(ws))
    task = task or _task(ws)
    made = (await press(ws, task, agent="claude")).json()
    run, sid = made["run"]["id"], made["start"]["id"]
    assert _ids(await sync(ws, **facts(ws))) == [sid]
    got = await _signed(ws, "box_a_projects", "POST", f"/projects/tasks/{task}/claim",
                        {"start_order": sid})
    assert got.status_code in (200, 201), got.text
    await sync(ws, **facts(ws, jobs=[{"start_id": sid, "state": "running"}]))
    return task, run, sid


async def _stalled(ws: Any, state: str = ENDED) -> tuple[str, str, str]:
    """:func:`_claimed`, with its order in *state* and a recovery record."""
    task, run, sid = await _claimed(ws)
    if state:
        _sql(ws, f"UPDATE pm_agent_run_starts SET {state} WHERE id = CAST(:s AS uuid)", s=sid)
    _strand(ws, run)
    return task, run, sid


async def _resume(ws: Any, run: str, key: str | None = None, **who: Any) -> Any:
    return await person(ws, "POST", f"/projects/agent-runs/{run}/resume",
                        {"idempotency_key": key or uuid.uuid4().hex}, **who)


def _all(ws: Any) -> tuple[Any, ...]:
    """Each row that a press could touch."""
    with ws.admin.connect() as c:
        return tuple(tuple(map(tuple, c.execute(text(q)).fetchall())) for q in (
            "SELECT id, status, session_key, last_activity_at FROM pm_agent_runs ORDER BY id",
            "SELECT id, state, reason, ended_at FROM pm_agent_run_starts ORDER BY id",
            "SELECT id, type, content::text FROM pm_agent_run_activities ORDER BY id",
            "SELECT id, body FROM pm_activities ORDER BY id"))


def _runs(ws: Any, task: str) -> dict[str, str]:
    with ws.admin.connect() as c:
        return {str(r.id): r.status for r in c.execute(text(
            "SELECT id, status FROM pm_agent_runs WHERE task_id = CAST(:t AS uuid)"),
            {"t": task})}


@_DB_GATE
class TestResume:

    @pytest.mark.parametrize("state", list(GONE))
    async def test_a_new_agent_goes_on(self, ready, state) -> None:  # noqa: F811
        """Y15. One new run and one order. The old run keeps the prompt and the
        key, so a replay gives the same new run and writes nothing."""
        ws, key = ready, uuid.uuid4().hex
        task, run, _sid = await _stalled(ws, GONE[state])
        got = await _resume(ws, run, key)
        assert got.status_code == 200, got.text
        body = got.json()
        new, start = body["run"]["id"], body["start"]
        assert body["resumed"] is True and body["created"] is True
        assert _runs(ws, task) == {run: "abandoned", new: "created"}
        assert (start["run_id"], start["state"], start["agent"], start["seat_connection_id"]) == (
            new, "waiting", "claude", ws.c["seat_a"])
        assert _order(ws, start["id"]).kind == "answer"
        assert body["activity"]["content"]["body"].endswith(run)

        before = _all(ws)
        again = await _resume(ws, run, key)
        assert again.status_code == 200, again.text
        assert (again.json()["run"]["id"], again.json()["created"]) == (new, False)
        assert again.json()["start"]["id"] == start["id"]
        assert (await _resume(ws, run)).status_code == 409, "another key finds no record"
        assert _all(ws) == before
        assert _ids(await sync(ws, **facts(ws))) == [start["id"]]

    async def test_two_presses_at_once_make_one(self, ready) -> None:  # noqa: F811
        ws = ready
        task, run, _sid = await _stalled(ws)
        got = await asyncio.gather(*(_resume(ws, run) for _ in range(4)))
        assert sorted(g.status_code for g in got) == [200, 409, 409, 409]
        assert sorted(_runs(ws, task).values()) == ["abandoned", "created"]

    async def test_an_answer_that_nobody_read_goes_along(self, ready) -> None:  # noqa: F811
        """The new agent reads the old run, so the answer stays there."""
        ws = ready
        task, run, sid = await _claimed(ws)
        say = f"/projects/agent-runs/{run}/activities"
        asked = await _signed(ws, "box_a_projects", "POST", say, {
            "type": "elicitation", "body": "Drop it?", "idempotency_key": uuid.uuid4().hex})
        assert asked.status_code in (200, 201), asked.text
        said = await person(ws, "POST", say, {"type": "prompt", "body": "Yes.",
                                              "idempotency_key": uuid.uuid4().hex})
        assert said.status_code == 201, said.text
        _sql(ws, f"UPDATE pm_agent_run_starts SET {ENDED} WHERE id = CAST(:s AS uuid)", s=sid)
        _strand(ws, run)
        got = await _resume(ws, run)
        assert got.status_code == 200, got.text
        assert got.json()["run"]["id"] != run
        assert sorted(_runs(ws, task).values()) == ["abandoned", "created"]

    async def test_a_run_with_no_order_goes_to_the_machine_of_its_token(self, ready) -> None:  # noqa: F811
        """§21.12 "The place". The token claimed an order of the machine before."""
        ws = ready
        await _claimed(ws)
        task = _task(ws)
        got = await _signed(ws, "box_a_projects", "POST", f"/projects/tasks/{task}/claim", {})
        assert got.status_code in (200, 201), got.text
        [run] = _runs(ws, task)
        _strand(ws, run)
        got = await _resume(ws, run)
        assert got.status_code == 200, got.text
        assert got.json()["start"]["seat_connection_id"] == ws.c["seat_a"]

    async def test_a_session_of_no_machine_says_so(self, ready) -> None:  # noqa: F811
        ws = ready
        await sync(ws, **facts(ws))
        if not getattr(ws, "doing", None):
            ws.doing = ws.a.status(ws.project, "Doing", "in_progress", 20)
        task = _task(ws)
        got = await _signed(ws, "box_a_projects", "POST", f"/projects/tasks/{task}/claim", {})
        assert got.status_code in (200, 201), got.text
        [run] = _runs(ws, task)
        _strand(ws, run)
        before = _all(ws)
        refused(await _resume(ws, run), "no_foreman")
        assert _all(ws) == before

    async def test_a_fix_stays_a_fix(self, ready) -> None:  # noqa: F811
        ws = ready
        _task_id, run, sid = await _stalled(ws)
        _sql(ws, "UPDATE pm_agent_run_starts SET kind = 'fix' WHERE id = CAST(:s AS uuid)", s=sid)
        got = await _resume(ws, run)
        assert got.status_code == 200, got.text
        assert _order(ws, got.json()["start"]["id"]).kind == "fix"

    async def test_another_ready_cli_goes_on(self, ready) -> None:  # noqa: F811
        """The order then names none, and the take picks the ready one."""
        ws = ready
        _task_id, run, _sid = await _stalled(ws)
        agents = [cli(blocked="account"), CODEX]
        await sync(ws, **facts(ws, agents=agents))
        got = await _resume(ws, run)
        assert (got.status_code, got.json()["start"]["agent"]) == (200, None), got.text
        assert [o["agent"] for o in (await sync(ws, **facts(ws, agents=agents)))["start"]] == ["codex"]


@_DB_GATE
class TestNotReady:

    async def test_a_machine_that_is_not_ready(self, ready) -> None:  # noqa: F811
        """Y16. Each code of the rule: the sentence and the step, and no write."""
        ws = ready
        _task_id, run, _sid = await _stalled(ws)
        for name, over, wanted, code in TABLE:
            if wanted is not None or code is None:
                continue
            await sync(ws, **facts(ws, **over))
            before = _all(ws)
            assert refused(await _resume(ws, run), code), name
            assert _all(ws) == before, name

    async def test_a_sign_in_that_is_no_place(self, ready) -> None:  # noqa: F811
        """Y16, ``not_a_place``: the newest order is of an editor sign-in."""
        ws = ready
        _task_id, run, sid = await _stalled(ws)
        _sql(ws, "UPDATE pm_agent_run_starts SET seat_connection_id = CAST(:c AS uuid)"
                 " WHERE id = CAST(:s AS uuid)", c=ws.c["oauth_a"], s=sid)
        before = _all(ws)
        refused(await _resume(ws, run), "not_a_place")
        assert _all(ws) == before

    @pytest.mark.parametrize("state", [ENDED, ""], ids=["over", "running"])
    async def test_a_silent_machine(self, ready, state) -> None:  # noqa: F811
        """A silent machine starts nothing, also when its order still runs."""
        ws = ready
        _task_id, run, _sid = await _stalled(ws, state)
        silent(ws)
        before = _all(ws)
        refused(await _resume(ws, run), "offline")
        assert _all(ws) == before

    async def test_a_machine_that_is_gone(self, ready) -> None:  # noqa: F811
        ws = ready
        _task_id, run, _sid = await _stalled(ws)
        revoke = "UPDATE agent_connection SET revoked_at = {} WHERE id = CAST(:c AS uuid)"
        _sql(ws, revoke.format("now()"), c=ws.c["seat_a"])
        try:
            before = _all(ws)
            refused(await _resume(ws, run), "not_your_machine")
            assert _all(ws) == before
        finally:
            _sql(ws, revoke.format("NULL"), c=ws.c["seat_a"])

    async def test_an_archived_project(self, ready) -> None:  # noqa: F811
        ws = ready
        _task_id, run, _sid = await _stalled(ws)
        archive = "UPDATE pm_projects SET archived_at = {} WHERE id = CAST(:p AS uuid)"
        _sql(ws, archive.format("now()"), p=ws.project)
        try:
            before = _all(ws)
            got = await _resume(ws, run)
            assert got.status_code == 409 and isinstance(got.json()["detail"], str), got.text
            assert _all(ws) == before
        finally:
            _sql(ws, archive.format("NULL"), p=ws.project)


@_DB_GATE
class TestAsBefore:
    """Y17."""

    async def test_a_live_agent_gets_the_prompt_as_before(self, ready) -> None:  # noqa: F811
        ws = ready
        task, run, sid = await _stalled(ws, "")
        got = await _resume(ws, run)
        assert got.status_code == 200, got.text
        body = got.json()
        assert body["run"]["id"] == run and "start" not in body
        assert body["activity"]["content"]["resume"] is True
        assert _runs(ws, task) == {run: "in_progress"} and _order(ws, sid).state == "running"

    async def test_a_live_order_on_a_machine_that_answers(self, ready) -> None:  # noqa: F811
        """The machine is full, and its agent still lives. So Resume writes the
        prompt as before, and it does not say that the machine is not ready."""
        ws = ready
        task, run, sid = await _stalled(ws, "")
        await sync(ws, **facts(ws, agents=[cli(blocked="room")], jobs=[
            {"start_id": sid, "state": "running"}]))
        got = await _resume(ws, run)
        assert got.status_code == 200, got.text
        assert got.json()["run"]["id"] == run and "start" not in got.json()
        assert _runs(ws, task) == {run: "in_progress"}

    async def test_a_machine_that_comes_back_in_the_press(self, ready, monkeypatch) -> None:  # noqa: F811
        """The order is live, the first read says silent, and the second says ready."""
        from gateway.routes import box_health

        ws = ready
        task, run, _sid = await _stalled(ws, "")
        real = box_health.seat_facts
        reads: list[str] = []

        async def first_silent(db: Any, me: str, seats: Any) -> Any:
            got = await real(db, me, seats)
            reads.append("read")
            if len(reads) > 1:
                return got
            return {k: dataclasses.replace(v, silent=True) for k, v in got.items()}

        monkeypatch.setattr(box_health, "seat_facts", first_silent)
        got = await _resume(ws, run)
        assert got.status_code == 200, got.text
        assert reads and got.json()["run"]["id"] == run and "start" not in got.json()
        assert _runs(ws, task) == {run: "in_progress"}

    async def test_with_the_flag_off(self, ready, monkeypatch) -> None:  # noqa: F811
        ws, key = ready, uuid.uuid4().hex
        task, run, _sid = await _stalled(ws)
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", "")
        for created in (True, False):
            got = await _resume(ws, run, key)
            assert got.status_code == 200, got.text
            assert set(got.json()) == {"run", "activity", "resumed", "created"}
            assert got.json()["run"]["id"] == run and got.json()["created"] is created
        assert _runs(ws, task) == {run: "in_progress"}

    async def test_only_the_person_of_the_agent(self, ready, monkeypatch) -> None:  # noqa: F811
        """An assignee may end the run, and a new agent is of its person only."""
        ws = ready
        task, run, _sid = await _stalled(ws)
        _sql(ws, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
                 " SELECT organization_id, id, :m, :m FROM pm_tasks WHERE id = CAST(:t AS uuid)",
             m=MEMBER_A2, t=task)
        before = _all(ws)
        got = await _resume(ws, run, email=MEMBER_A2)
        assert got.status_code == 403 and got.json()["detail"]["error"] == "not_your_run", got.text
        assert _all(ws) == before
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", "")
        assert (await _resume(ws, run, email=MEMBER_A2)).status_code == 200


@_DB_GATE
class TestAskForAChange:
    """Y18. The start that the finished card sends."""

    async def test_the_list_says_the_mode(self, ready, monkeypatch) -> None:  # noqa: F811
        """An empty list says it too. With the flag off, the key is absent."""
        ws = ready
        for email in (OWNER_A, MEMBER_A2):
            got = await person(ws, "GET", "/agent-access/connections", email=email)
            assert got.json()["ready_mode"] is True, got.text
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", "")
        got = await person(ws, "GET", "/agent-access/connections")
        assert "ready_mode" not in got.json()

    async def test_a_change_is_a_new_run(self, ready) -> None:  # noqa: F811
        ws = ready
        task, run, sid = await _claimed(ws)
        done = await _signed(ws, "box_a_projects", "POST", f"/projects/agent-runs/{run}/finish",
                             {"summary": "Done.", "idempotency_key": uuid.uuid4().hex})
        assert done.status_code in (200, 201), done.text
        await sync(ws, **facts(ws, jobs=[
            {"start_id": sid, "state": "ended", "result": "done"}]))
        await sync(ws, **facts(ws, folders=[]))
        before = _all(ws)
        refused(await press(ws, task, new_run=True, body="Make it blue."), "no_folder")
        assert _all(ws) == before
        await sync(ws, **facts(ws))
        got = await press(ws, task, new_run=True, body="Make it blue.")
        assert got.status_code == 201, got.text
        assert _runs(ws, task) == {run: "completed", got.json()["run"]["id"]: "created"}
        assert _ids(await sync(ws, **facts(ws))) == [got.json()["start"]["id"]]


@_DB_GATE
class TestTheCardOfAStart:
    """Task 7417."""

    async def test_the_card_reads_a_refusal(self, ready) -> None:  # noqa: F811
        """A refusal of the machine is final. The key is there only then."""
        ws = ready
        await sync(ws, **facts(ws))
        made = (await press(ws, _task(ws), agent="claude")).json()
        path, sid = f"/projects/agent-runs/{made['run']['id']}", made["start"]["id"]

        async def card() -> dict[str, Any]:
            return (await person(ws, "GET", path)).json()["run"]

        assert "start_refused" not in await card()
        await sync(ws, **facts(ws))  # the machine takes the order
        assert "start_refused" not in await card()
        await sync(ws, **facts(ws, jobs=[
            {"start_id": sid, "state": "refused", "result": "room"}]))
        silent(ws)
        got = await card()
        assert got["start_refused"] is True and got["agent_has_it"] is False
