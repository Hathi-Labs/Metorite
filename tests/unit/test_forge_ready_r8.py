"""FORGE-READY (task 7330, READY-1a): one rule for the list, the press and the take (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §21, the rows Y1 to Y8 and Y13 of
§21.11. The rule itself is pure: ``test_agent_place_ready.py``.

One table of machine facts drives the REAL routes, on the promoted catalog as a
role with no BYPASSRLS::

    GET  /agent-access/connections          the list
    POST /projects/tasks/{id}/agent-runs    the press
    POST /foreman/sync                      the report, and the take

The world is the one of ``test_foreman_sync_r8.py``. It needs
``TENANT_LADDER_DATABASE_URL`` (``scripts/dev_db.sh --export``). Without it every
test SKIPS, and a skip is not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py``, ``R``
is ``routes/projects/agent_runs.py`` and ``B`` is ``routes/box_health.py``.

* R1. ``S`` :func:`_take_orders` calls ``pick_agent`` with the flag on.
  ``test_the_list_the_press_and_the_take_agree``.
* R2. ``R`` drops the call of ``check_ready``. ``test_a_machine_that_goes_away``.
* R3. ``R`` calls ``check_ready`` before the replay read or the gate.
  ``test_only_a_new_run_needs_a_ready_machine``.
* R4. ``R`` reads the own connection after ``check_start``.
  ``test_a_foreign_and_an_unknown_id_read_the_same``.
* R5. ``S`` :func:`_place_left` passes no pairs of a token and a machine.
  ``test_a_token_that_stands_for_a_gone_machine``.
* R6. ``B`` ``_agent_sign_ins`` drops ``blocked``. The first test.
* R7. ``S`` :func:`_silent_target` ignores the flag.
  ``test_a_restart_on_another_machine_passes_the_rule``.
* R9. ``agent_access._seats_of`` says that a failed read is a good one.
  ``test_a_failed_read_makes_nothing_ready``.
* R10. ``S`` :func:`seat_uses` ignores *ready*, or ``agent_access`` does not give it.
  ``test_the_setup_dialog_gets_the_step_of_a_cli_that_takes_tasks``.
* R8. The routes read ``task_id`` with the flag off.
  ``test_with_the_flag_off_nothing_changes``.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway import agent_place_ready as rule
from gateway.routes import box_health
from gateway.routes.projects import agent_runs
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
    SYNC,
    _body,
    _ids,
    _order,
    _sql,
    fw,
    order,
    person,
    sync,
    world,
)

LIST = "/agent-access/connections"


def cli(key: str = "claude", **over: Any) -> dict[str, Any]:
    row = {"agent": key, "signed_in": "yes", "takes_tasks": True, **over}
    return {k: v for k, v in row.items() if v is not None}


CODEX = cli("codex")
#: ``(name, the facts of the report, the CLI that the start names, the code)``.
#: ``None`` is a ready machine. Only one condition fails in each of the first
#: ten rows that has a code (Y2).
TABLE: list[tuple[str, dict[str, Any], str | None, str | None]] = [
    ("ready", {}, None, None),
    ("unknown sign-in", {"agents": [cli(signed_in="unknown")]}, None, None),
    ("a made-up cli", {"agents": [cli("custom:zz-9")]}, None, None),
    ("a full account beside a ready cli",
     {"agents": [cli(blocked="account"), CODEX]}, None, None),
    ("signed out", {"agents": [cli(signed_in="no")]}, None, "signed_out"),
    ("no way to Metorite", {"agents": [cli(takes_tasks=False)]}, None, "agent_missing"),
    ("no cli", {"agents": []}, None, "agent_missing"),
    ("an old Foreman", {"agents": [cli(takes_tasks=None)]}, None, "foreman_old"),
    ("no folder", {"folders": []}, None, "no_folder"),
    ("full", {"agents": [cli(blocked="room"), cli("codex", blocked="room")]}, None, "room"),
    ("account", {"agents": [cli(blocked="account")]}, None, "account"),
    ("sign-in not clear", {"agents": [cli(blocked="sign_in")]}, None, "sign_in"),
    ("the first thing to do", {"agents": [cli(blocked="room")], "folders": []}, None, "no_folder"),
    ("old and no folder", {"agents": [cli(takes_tasks=None)], "folders": []}, None, "foreman_old"),
    ("the named cli is ready", {"agents": [cli(blocked="account"), CODEX]}, "codex", None),
    ("the named cli is blocked", {"agents": [cli(blocked="account"), CODEX]}, "claude", "account"),
    ("the named cli is not there", {"agents": [CODEX]}, "claude", "agent_missing"),
    ("the named cli takes no task", {"agents": [cli(takes_tasks=False), CODEX]}, "claude",
     "agent_missing"),
]


@pytest.fixture
def ready(fw, monkeypatch):  # noqa: F811 (a fixture)
    monkeypatch.setattr(get_settings(), "forge_ready_orgs", "*")
    return fw


def facts(ws: Any, **over: Any) -> dict[str, Any]:
    return {"agents": [cli()],
            "folders": [{"label": "Metorite", "project_id": ws.project}], **over}


def _task(ws: Any, *, hidden: bool = False) -> str:
    project, lane = (ws.hidden, ws.hidden_lane) if hidden else (ws.project, ws.lane)
    return ws.a.task(project, lane, "Fix it")


async def listed(ws: Any, query: str = "", email: str = OWNER_A) -> dict[str, dict[str, Any]]:
    """The ``place`` of each connection, by its id."""
    got = await person(ws, "GET", f"{LIST}{query}", email=email)
    assert got.status_code == 200, got.text
    return {c["id"]: c["place"] for c in got.json()["connections"]}


async def press(ws: Any, task: str, seat: str = "seat_a", *, door: str = "agent-runs",
                email: str = OWNER_A, **body: Any) -> Any:
    words = {"body": "Fix it."} if door == "agent-runs" else {}
    return await person(ws, "POST", f"/projects/tasks/{task}/{door}",
                        {"connection_id": ws.c.get(seat, seat), **words, **body}, email=email)


def rows(ws: Any) -> tuple[int, int]:
    """The runs of tasks, and the start orders."""
    with ws.admin.connect() as c:
        return tuple(c.execute(text(  # type: ignore[return-value]
            "SELECT (SELECT count(*) FROM pm_agent_runs), (SELECT count(*)"
            " FROM pm_agent_run_starts)")).one())


def silent(ws: Any, seat: str = "seat_a", ago: str = "200 seconds") -> None:
    _sql(ws, "UPDATE agent_box_health SET foreman_seen_at = now() - CAST(:a AS interval)"
             " WHERE connection_id = CAST(:c AS uuid)", c=ws.c[seat], a=ago)


def refused(got: Any, code: str) -> dict[str, Any]:
    """A 409 of the rule: the code, the sentence and the next step."""
    assert got.status_code == 409, got.text
    detail = got.json()["detail"]
    assert set(detail) == {"error", "message", "step"} and detail["error"] == code, detail
    assert detail["message"] and detail["step"]
    return detail


def left_of(place: dict[str, Any]) -> str | None:
    assert place["ready"] is ("left" not in place)
    return place["left"]["code"] if "left" in place else None


@_DB_GATE
class TestOneRule:

    @pytest.mark.parametrize(("over", "wanted", "code"), [r[1:] for r in TABLE],
                             ids=[r[0] for r in TABLE])
    async def test_the_list_the_press_and_the_take_agree(self, ready, over, wanted, code) -> None:
        """Y1, Y2, Y4 and Y5. The list names no CLI, so the pure rule says what
        it must show. The press and the take name the one of the row."""
        ws, named = ready, {"agent": wanted} if wanted else {}
        sent = facts(ws, **over)
        # An order that waits since the machine was good.
        await sync(ws, **facts(ws, agents=[cli(), CODEX, cli("custom:zz-9")]))
        waits = (await press(ws, _task(ws), **named)).json()["start"]
        _sql(ws, "UPDATE pm_agent_run_starts SET made_at = now() - interval '1 minute'")

        out = await sync(ws, **sent)
        order = _order(ws, waits["id"])
        if code is None:
            assert _ids(out) == [waits["id"]] and order.state == "taken"
            assert out["start"][0]["agent"] == wanted or wanted is None
        else:
            assert out["start"] == [] and (order.state, order.reason) == ("waiting", code)

        task = _task(ws)
        place = (await listed(ws, f"?task_id={task}"))[ws.c["seat_a"]]
        shown = rule.place_ready(rule.Machine(
            clis=sent["agents"], projects=[f["project_id"] for f in sent["folders"]]),
            (ws.project,))
        assert left_of(place) == shown.code
        assert wanted is not None or shown.code == code

        before = rows(ws)
        got = await press(ws, task, **named)
        if code is None:
            assert got.status_code == 201 and rows(ws) == (before[0] + 1, before[1] + 1), got.text
            assert got.json()["start"]["agent"] == wanted
        else:
            detail = refused(got, code)
            assert rows(ws) == before
            if wanted is None:
                assert (detail["message"], detail["step"]) == (
                    place["left"]["text"], place["left"]["step"])
            elif code == "agent_missing":
                assert (detail["message"], detail["step"]) == (
                    "Claude Code on vj-pc cannot take a task.",
                    "Start it with another tool, or use another machine.")

    async def test_the_take_gives_the_cli_that_passes(self, ready) -> None:
        """Task 7041 point 1. The first signed-in CLI has no way to Metorite."""
        agents = [cli("a", takes_tasks=False), cli("b", blocked="account"), cli("custom:zz-9")]
        await sync(ready, **facts(ready, agents=agents))
        assert (await press(ready, _task(ready))).status_code == 201
        out = await sync(ready, **facts(ready, agents=agents))
        assert [o["agent"] for o in out["start"]] == ["custom:zz-9"]

    async def test_the_older_job_of_the_task_keeps_its_reason(self, ready) -> None:
        """§21.2: ``line`` goes before each code of the rule."""
        await sync(ready, **facts(ready))
        task = _task(ready)
        old = (await press(ready, task)).json()["start"]
        assert _ids(await sync(ready, **facts(ready))) == [old["id"]]
        _sql(ready, "UPDATE pm_agent_runs SET status = 'released', ended_at = now()")
        new = (await press(ready, task)).json()["start"]
        await sync(ready, **facts(ready, agents=[cli(blocked="room")], jobs=[
            {"start_id": old["id"], "state": "running"}]))
        assert _order(ready, new["id"]).reason == "line"

    @pytest.mark.parametrize("kind", ["silent", "no_foreman", "editor"])
    async def test_condition_1_in_the_list_and_the_press(self, ready, kind) -> None:
        """Y1 and Y2. Each other fact is good. No sync means no take."""
        ws = ready
        await sync(ws, **facts(ws))
        seat, code = {"silent": ("seat_a", "offline"), "editor": ("oauth_a", "not_a_place"),
                      "no_foreman": ("box_a_projects", "no_foreman")}[kind]
        if kind == "silent":
            silent(ws)
        task = _task(ws)
        place = (await listed(ws, f"?task_id={task}"))[ws.c[seat]]
        assert left_of(place) == code
        for door in ("agent-runs", "starts"):
            for body in ({}, {"agent": "claude"}):
                detail = refused(await press(ws, task, seat, door=door, **body), code)
                assert detail["message"] == place["left"]["text"] == place["starts_text"]
        assert rows(ws) == (0, 0)

    @pytest.mark.parametrize("pair", ["name", "claim"])
    async def test_a_token_that_stands_for_a_gone_machine(self, ready, pair) -> None:
        """§21.5. The Foreman of vj-pc is silent for 3 days, and the agent token
        of the same machine works. The list offers the token, as a machine that
        does not answer. The press finds the same pair, by the same function:
        one name of the member, or a start that the token claimed."""
        ws, token = ready, ready.c["box_a_projects"]
        if pair == "claim":
            await _silent_job(ws)
        else:
            await sync(ws, **facts(ws))
        silent(ws, ago="3 days")
        before = rows(ws)
        name = ("UPDATE agent_connection SET client_name = :n, last_used_at = now()"
                " WHERE id = CAST(:c AS uuid)")
        _sql(ws, name, c=token, n="VJ-pc" if pair == "name" else "my agents")
        try:
            task = _task(ws)
            places = await listed(ws, f"?task_id={task}")
            assert places[token]["offer"] is True
            assert places[ws.c["seat_a"]]["same_as"] == token
            assert left_of(places[token]) == left_of(places[ws.c["seat_a"]]) == "offline"
            for seat in ("box_a_projects", "seat_a"):
                for door in ("agent-runs", "starts"):
                    detail = refused(await press(ws, task, seat, door=door), "offline")
                    assert detail["message"] == places[ws.c[seat]]["left"]["text"]
        finally:
            _sql(ws, name, c=token, n="agents-of-vj-pc")
        assert rows(ws) == before
        # With no pair, it is a machine that never ran the Foreman.
        _sql(ws, "DELETE FROM pm_agent_runs")
        assert left_of((await listed(ws))[token]) == "no_foreman"
        refused(await press(ws, task, "box_a_projects"), "no_foreman")
        assert rows(ws) == (0, 0)

    async def test_the_token_of_a_machine_that_works(self, ready) -> None:
        """§21.5. The machine is ready, and its agent token is no place. It
        never reads "is not set up to start agents"."""
        ws, token = ready, ready.c["box_a_projects"]
        await _silent_job(ws)  # its claim pairs the token with the machine
        # The sign-in of a real call writes this stamp. The signed call of the test
        # does not, and a token with no stamp is never offered, so it has no pair.
        _sql(ws, "UPDATE agent_connection SET last_used_at = now()"
                 " WHERE id = CAST(:c AS uuid)", c=token)
        await sync(ws, **facts(ws))
        before, task = rows(ws), _task(ws)
        places = await listed(ws, f"?task_id={task}")
        assert places[token]["same_as"] == ws.c["seat_a"]
        assert left_of(places[ws.c["seat_a"]]) is None
        assert left_of(places[token]) == "not_a_place"
        for door in ("agent-runs", "starts"):
            detail = refused(await press(ws, task, "box_a_projects", door=door), "not_a_place")
            assert detail["message"] == places[token]["left"]["text"]
        assert rows(ws) == before

    async def test_condition_5_in_the_three_places(self, ready) -> None:
        """Y1 and Y2. A task that the member cannot see, and an archived one.
        The order of such a task waits with no reason."""
        ws = ready
        await sync(ws, **facts(ws))
        task = _task(ws)
        made = (await press(ws, task)).json()["start"]
        archive = "UPDATE pm_projects SET archived_at = {} WHERE id = CAST(:p AS uuid)"
        _sql(ws, archive.format("now()"), p=ws.project)
        try:
            place = (await listed(ws, f"?task_id={task}"))[ws.c["seat_a"]]
            got = await press(ws, _task(ws))
            assert got.status_code == 409, got.text
            assert place["left"] == {"code": "archived", "text": got.json()["detail"], "step": None}
            assert (await sync(ws, **facts(ws)))["start"] == []
        finally:
            _sql(ws, archive.format("NULL"), p=ws.project)
        assert _order(ws, made["id"]).reason is None

        for seat in ("seat_a2", "oauth_a"):
            got = await press(ws, task, seat, email=MEMBER_A2)
            assert got.status_code == 404, got.text
        gone = await person(ws, "GET", f"{LIST}?task_id={task}", email=MEMBER_A2)
        assert gone.status_code == 404, gone.text


@_DB_GATE
class TestThePress:

    @pytest.mark.parametrize("how", ["silent", "full"])
    async def test_a_machine_that_goes_away(self, ready, how) -> None:
        """Y3. Between the list and the press. The stale own run of the member
        stays too, because the refusal rolls its takeover back."""
        ws = ready
        await sync(ws, **facts(ws))
        task = _task(ws)
        old = (await press(ws, task)).json()["run"]["id"]
        _sql(ws, "UPDATE pm_agent_runs SET last_activity_at = now() - interval '3 hours',"
                 " last_signal_at = NULL")
        assert left_of((await listed(ws, f"?task_id={task}"))[ws.c["seat_a"]]) is None
        if how == "silent":
            silent(ws)
        else:
            await sync(ws, "seat_a", **facts(ws, agents=[cli(blocked="room")]))
        before, code = rows(ws), "offline" if how == "silent" else "room"
        for door in ("agent-runs", "starts"):
            refused(await press(ws, task, door=door), code)
            assert rows(ws) == before == (1, 1)
        with ws.admin.connect() as c:
            assert c.execute(text("SELECT status FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                             {"r": old}).scalar() == "created"

    async def test_only_a_new_run_needs_a_ready_machine(self, ready) -> None:
        """§21.7. The replay of a key and the double click answer as before, also
        when the machine is full now. A new task gets the refusal."""
        ws, key = ready, uuid.uuid4().hex
        await sync(ws, **facts(ws))
        task = _task(ws)
        first = await press(ws, task, idempotency_key=key)
        assert first.status_code == 201, first.text
        await sync(ws, **facts(ws, agents=[cli(blocked="room")]))
        assert _order(ws, first.json()["start"]["id"]).reason == "room"
        for body in ({"idempotency_key": key}, {}, {"idempotency_key": uuid.uuid4().hex}):
            again = await press(ws, task, **body)
            assert again.status_code == 200, again.text
            assert again.json()["run"]["id"] == first.json()["run"]["id"]
        assert (await press(ws, task, new_run=True)).json()["detail"] == (
            agent_runs.STATED_START_JOINS)
        refused(await press(ws, _task(ws)), "room")
        assert rows(ws) == (1, 1)

    async def test_a_foreign_and_an_unknown_id_read_the_same(self, ready) -> None:
        """Y8. The connection of another member, of another organization, a
        revoked one and an unknown id. One answer, on both doors."""
        ws = ready
        for seat, project in (("seat_a", ws.project), ("seat_a2", ws.project),
                              ("seat_b", ws.project_b)):
            await sync(ws, seat, **facts(
                ws, folders=[{"label": "x", "project_id": project}]))
        revoke = "UPDATE agent_connection SET revoked_at = {} WHERE id = CAST(:c AS uuid)"
        _sql(ws, revoke.format("now()"), c=ws.c["seat_a_two"])
        try:
            answers = set()
            for seat in ("seat_a2", "seat_b", "seat_a_two", str(uuid.uuid4())):
                for door in ("agent-runs", "starts"):
                    for body in ({}, {"agent": "claude"}):
                        got = await press(ws, _task(ws), seat, door=door, **body)
                        answers.add((got.status_code, got.text))
        finally:
            _sql(ws, revoke.format("NULL"), c=ws.c["seat_a_two"])
        assert [(code, agent_runs.NOT_OWN_CONNECTION in body) for code, body in answers] == [
            (422, True)]
        assert rows(ws) == (0, 0)

    @pytest.mark.parametrize("on", [False, True])
    async def test_the_start_of_an_agent_does_not_change(self, fw, monkeypatch, on) -> None:  # noqa: F811
        """An agent starts its own run. No machine of it is asked."""
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", "*" if on else "")
        got = await _signed(fw, "box_a_projects", "POST",
                            f"/projects/tasks/{_task(fw)}/agent-runs", {})
        assert got.status_code == 201, got.text
        assert set(got.json()) == {"run", "created"} and rows(fw) == (1, 0)
        assert got.json()["run"]["status"] == "in_progress"


@_DB_GATE
class TestTheScopeOfTheList:

    async def test_it_is_ready_for_the_project_of_each_task(self, ready) -> None:
        """§21.6. ``ws.hidden`` is a second project of the member."""
        ws, seat = ready, ready.c["seat_a"]
        await sync(ws, **facts(ws))
        one, two = _task(ws), _task(ws, hidden=True)
        for query, code in ((f"?task_id={one}", None), (f"?project_id={ws.project}", None),
                            (f"?task_id={one}&task_id={two}", "no_folder"),
                            (f"?project_id={ws.hidden}", "no_folder"), ("", None)):
            assert left_of((await listed(ws, query))[seat]) == code, query
        # With neither key, the folder is not tested, and all the rest is.
        await sync(ws, **facts(ws, folders=[]))
        assert left_of((await listed(ws))[seat]) is None
        await sync(ws, **facts(ws, folders=[], agents=[cli(signed_in="no")]))
        assert left_of((await listed(ws))[seat]) == "signed_out"

    async def test_the_setup_dialog_gets_the_step_of_a_cli_that_takes_tasks(self, ready) -> None:
        """Task 7041. ``agent_left`` is what the setup dialog reads. Claude Code is
        signed out, and a CLI that takes no task is signed in."""
        ws, seat = ready, ready.c["seat_a"]
        other = cli("codex", takes_tasks=False)
        for agents, left, code in (
            ([cli(signed_in="no"), other], "signed_out", "signed_out"),
            ([other], "agent_missing", "agent_missing"),
            ([cli(), other], None, None),
            # The status command gave no answer, so "Ready" would be false.
            ([cli(signed_in="unknown", blocked="sign_in"), other], "signed_out", "sign_in"),
            # A full machine has no step for a person.
            ([cli(blocked="room"), other], None, "room"),
            # An older Foreman does not say which CLI takes a task.
            ([cli(signed_in="no", takes_tasks=None), cli("codex", takes_tasks=None)],
             None, "foreman_old"),
            ([cli(signed_in="no", takes_tasks=None)], "signed_out", "foreman_old"),
        ):
            await sync(ws, **facts(ws, agents=agents))
            place = (await listed(ws))[seat]
            assert (place.get("agent_left"), left_of(place)) == (left, code), agents
            if code is not None:
                refused(await press(ws, _task(ws)), code)

    async def test_an_assignee_asks_by_the_task(self, ready) -> None:
        """An assignee sees a task in a project that they cannot open."""
        ws = ready
        await sync(ws, "seat_a2", **facts(ws))
        task = _task(ws)
        ws.a.one("INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
                 " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :m, :b) RETURNING task_id",
                 o=ws.org_a, t=task, m=MEMBER_A2, b=OWNER_A)
        places = await listed(ws, f"?task_id={task}", MEMBER_A2)
        assert left_of(places[ws.c["seat_a2"]]) is None
        got = await person(ws, "GET", f"{LIST}?project_id={ws.project}", email=MEMBER_A2)
        assert got.status_code == 404, got.text

    async def test_a_bad_scope_is_refused(self, ready) -> None:
        ws, task = ready, _task(ready)
        for query, status in (
                ("&".join(["?x=1", *[f"task_id={task}"] * 20]), 200),
                ("&".join(["?x=1", *[f"task_id={task}"] * 21]), 422),
                (f"?task_id={task}&project_id={ws.project}", 422),
                (f"?task_id={task}&task_id={uuid.uuid4()}", 404),
                ("?task_id=nonsense", 404), (f"?project_id={ws.project_b}", 404)):
            got = await person(ws, "GET", f"{LIST}{query}")
            assert got.status_code == status, (query, got.text)

    async def test_a_failed_read_makes_nothing_ready(self, ready, monkeypatch) -> None:
        async def boom(*_: Any) -> Any:
            raise RuntimeError("down")

        await sync(ready, **facts(ready))
        monkeypatch.setattr(box_health, "own_seats", boom)
        places = await listed(ready, f"?task_id={_task(ready)}")
        assert {seat: left_of(places[ready.c[seat]]) for seat in (
            "seat_a", "seat_a_two", "box_a_projects", "oauth_a")} == {
            "seat_a": "not_checked", "seat_a_two": "not_checked",
            "box_a_projects": "not_checked", "oauth_a": "not_a_place"}
        assert places[ready.c["seat_a"]]["left"] == {
            "code": "not_checked", "text": "Metorite cannot check vj-pc now.",
            "step": "Try again in a minute."}


@_DB_GATE
class TestALeaseThatEnded:
    """Task 7346. Mutations: the take reads ``row.agent`` with no test of
    ``agent_picked``. :data:`_TAKE_SQL` writes ``true`` or ``false`` always, or it
    drops ``OR s.agent_picked``."""

    @pytest.mark.parametrize("named", [None, "claude"])
    async def test_only_a_cli_that_the_server_picked_is_picked_again(self, ready, named) -> None:
        ws = ready
        await sync(ws, **facts(ws, agents=[cli(), CODEX]))
        made = await order(ws, agent=named)

        async def take(agents: list[dict[str, Any]]) -> tuple[Any, ...]:
            _sql(ws, "UPDATE pm_agent_run_starts SET lease_until = now() - interval '1 second'"
                     " WHERE state = 'taken'")
            out = await sync(ws, **facts(ws, agents=agents))
            row = _order(ws, made["id"])
            return [o["agent"] for o in out["start"]], row.state, row.agent, row.reason

        full = [cli(blocked="account"), CODEX]
        assert await take([cli(), CODEX]) == (["claude"], "taken", "claude", None)
        if named:
            assert await take(full) == ([], "waiting", "claude", "account")
            assert await take([cli(), CODEX]) == (["claude"], "taken", "claude", None)
            return
        assert await take(full) == (["codex"], "taken", "codex", None)
        # A second lease that ended: the mark stays.
        assert await take([cli(), cli("codex", blocked="account")]) == (
            ["claude"], "taken", "claude", None)

    async def test_with_the_flag_off_the_order_waits_as_before(self, fw, monkeypatch) -> None:  # noqa: F811
        """The take with the flag off marks the order, and does not read the mark."""
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", "")
        await sync(fw, **facts(fw, agents=[cli(), CODEX]))
        made = await order(fw)
        await sync(fw, **facts(fw, agents=[cli(), CODEX]))
        _sql(fw, "UPDATE pm_agent_run_starts SET lease_until = now() - interval '1 second'")
        out = await sync(fw, **facts(fw, agents=[cli(signed_in="no"), CODEX]))
        row = _order(fw, made["id"])
        assert out["start"] == []
        assert (row.agent, row.agent_picked, row.reason) == ("claude", True, "signed_out")


@_DB_GATE
class TestAnOrderThatGoesOn:
    """Task 7487. Mutations: :func:`_hand_over` gives no *picked*, or always true.
    The take asks for any CLI first when ``agent_picked`` is true."""

    @pytest.mark.parametrize(("named", "full", "want"), [
        (None, False, (["claude"], "taken", "claude", True, None)),
        (None, True, (["codex"], "taken", "codex", True, None)),
        ("claude", False, (["claude"], "taken", "claude", False, None)),
        ("claude", True, ([], "waiting", "claude", False, "account")),
    ])
    async def test_a_restart_keeps_the_mark_and_the_cli_while_it_is_ready(
            self, ready, named, full, want) -> None:
        ws = ready
        await sync(ws, **facts(ws))
        made = await order(ws, agent=named)
        await sync(ws, **facts(ws))
        job = {"start_id": made["id"]}
        await sync(ws, **facts(ws, jobs=[{**job, "state": "running"}]))
        await sync(ws, **facts(ws, jobs=[{**job, "state": "ended", "result": "lost"}]))
        got = await person(ws, "POST", f"/projects/agent-seats/{ws.c['seat_a']}/lost-jobs",
                           {"run_ids": [made["run_id"]]})
        assert got.status_code == 200, got.text
        (new,) = got.json()["starts"]
        # Codex stands first in the report. The order still keeps a CLI that is ready.
        claude = cli(blocked="account") if full else cli()
        out = await sync(ws, **facts(ws, agents=[CODEX, claude]))
        row = _order(ws, new["id"])
        assert ([o["agent"] for o in out["start"]], row.state, row.agent, row.agent_picked,
                row.reason if row.state == "waiting" else None) == want


@_DB_GATE
class TestTheFlagOff:

    @pytest.mark.parametrize("flags", [("*", ""), ("", "*"), ("*", "other")])
    async def test_with_the_flag_off_nothing_changes(self, fw, monkeypatch, flags) -> None:  # noqa: F811
        """Y6. The same machine reports with the two new keys, and without them.
        Each answer, the stored reason and the CLI are the same. The rule would
        refuse each step."""
        forge, ready_orgs = flags
        monkeypatch.setattr(get_settings(), "forge_orgs", forge)
        monkeypatch.setattr(get_settings(), "forge_ready_orgs",
                            fw.org_b if ready_orgs == "other" else ready_orgs)

        async def pass_through(new: dict[str, Any]) -> list[Any]:
            _sql(fw, "DELETE FROM pm_agent_runs")
            agents = [{"agent": "codex", "signed_in": "no", **new},
                      {"agent": "claude", "signed_in": "yes", **new}]
            seen: list[Any] = []
            await sync(fw, agents=agents)
            await sync(fw, "seat_a2", agents=agents)
            await sync(fw, "seat_b", agents=agents)
            for query in ("", f"?task_id={_task(fw)}", "?task_id=nonsense",
                          f"?project_id={uuid.uuid4()}"):
                places = await listed(fw, query)
                assert not any({"ready", "left"} & set(p) for p in places.values())
                seen.append(places)
            assert all(places == seen[0] for places in seen)
            for body in ({}, {"agent": "codex"}):
                got = await press(fw, _task(fw), **body)
                seen.append((got.status_code, set(got.json())))
            await sync(fw, agents=[{"agent": "codex", "signed_in": "no", **new}], folders=[])
            with fw.admin.connect() as c:
                sql = text("SELECT state, reason, agent FROM pm_agent_run_starts ORDER BY made_at")
                seen.append([tuple(r) for r in c.execute(sql)])
                out = await sync(fw, agents=agents)
                seen.append([(o["agent"], o["folder"]) for o in out["start"]])
                seen.append([tuple(r) for r in c.execute(sql)])
            for seat in ("oauth_a", "box_a_projects", "seat_a2", "seat_b", str(uuid.uuid4())):
                for door in ("agent-runs", "starts"):
                    got = await press(fw, _task(fw), seat, door=door)
                    seen.append((seat if seat in fw.c else "unknown", door, got.status_code,
                                 got.json()["detail"] if got.status_code >= 400 else None))
            return seen

        old = await pass_through({})
        assert await pass_through({"takes_tasks": False, "blocked": "room"}) == old
        statuses = {(s[0], s[1]): s[2] for s in old if isinstance(s, tuple) and len(s) == 4}
        assert statuses["oauth_a", "agent-runs"] == 201, "an editor sign-in starts as before"
        if forge:
            assert statuses["seat_a2", "agent-runs"] == 403
            assert statuses["unknown", "agent-runs"] == 422
            assert ("claude", "Metorite") in old[7]
            assert {r[1] for r in old[6]} == {"signed_out"}

    async def test_the_two_keys_go_into_the_store(self, fw) -> None:  # noqa: F811
        """§21.3. An absent key stays out, and an unknown word is a 422."""
        sent = [cli(blocked="account"), cli("codex", takes_tasks=False), cli("pi", takes_tasks=None)]
        await sync(fw, agents=sent)
        with fw.admin.connect() as c:
            stored = c.execute(text("SELECT agents FROM agent_box_health")).scalar()
        assert [{k: a[k] for k in ("takes_tasks", "blocked") if k in a} for a in stored] == [
            {"takes_tasks": True, "blocked": "account"}, {"takes_tasks": False}, {}]
        bad = await _signed(fw, "seat_a", "POST", SYNC, _body(fw, agents=[cli(blocked="soon")]))
        assert bad.status_code == 422, bad.text


async def _silent_job(ws: Any) -> SimpleNamespace:
    """A job of ``seat_a`` by the real path. The agent asked, the member
    answered, and then the machine went silent."""
    if not getattr(ws, "doing", None):  # a claim needs a started lane
        ws.doing = ws.a.status(ws.project, "Doing", "in_progress", 20)
    await sync(ws, **facts(ws))
    task = _task(ws)
    made = (await press(ws, task, agent="claude")).json()
    run, sid = made["run"]["id"], made["start"]["id"]
    assert _ids(await sync(ws, **facts(ws))) == [sid]

    async def agent(path: str, body: dict[str, Any]) -> None:
        got = await _signed(ws, "box_a_projects", "POST", path, body)
        assert got.status_code in (200, 201), got.text

    await agent(f"/projects/tasks/{task}/claim", {"start_order": sid})
    await sync(ws, **facts(ws, jobs=[{"start_id": sid, "state": "running"}]))
    say = f"/projects/agent-runs/{run}/activities"
    await agent(say, {"type": "elicitation", "body": "Drop it?",
                      "idempotency_key": uuid.uuid4().hex})
    said = await person(ws, "POST", say, {"type": "prompt", "body": "Yes.",
                                          "idempotency_key": uuid.uuid4().hex})
    assert said.status_code == 201, said.text
    _sql(ws, "UPDATE pm_agent_run_activities SET created_at = now() - interval '200 seconds'"
             " WHERE in_reply_to IS NOT NULL")
    silent(ws)
    return SimpleNamespace(run=run, order=sid)


async def _again(ws: Any, job: Any, seat: str) -> Any:
    return await person(ws, "POST", f"/projects/agent-runs/{job.run}/restart-silent",
                        {"connection_id": ws.c[seat]})


@_DB_GATE
class TestTheRestart:
    """Y13. "Start again" of FORGE-4c."""

    async def test_a_restart_on_another_machine_passes_the_rule(self, ready) -> None:
        ws, there = ready, "seat_a_two"
        job = await _silent_job(ws)
        before = rows(ws)
        for over, code in (({"folders": []}, "no_folder"),
                           ({"agents": [cli(blocked="room")]}, "room"),
                           ({"agents": [cli(takes_tasks=None)]}, "foreman_old"),
                           ({"agents": [cli(takes_tasks=False), cli("codex", signed_in="no")]},
                            "signed_out")):
            await sync(ws, there, **facts(ws, **over))
            refused(await _again(ws, job, there), code)
        await sync(ws, there, **facts(ws))
        silent(ws, there)
        refused(await _again(ws, job, there), "offline")
        assert rows(ws) == before and _order(ws, job.order).state == "running"

        await sync(ws, there, **facts(ws, agents=[CODEX, cli()]))
        got = await _again(ws, job, there)
        assert got.status_code == 201, got.text
        assert got.json()["agent"] == "claude", "the order keeps its CLI when it is ready"

    async def test_another_cli_goes_on_when_the_own_one_is_blocked(self, ready) -> None:
        """The order then names none, and the take picks the ready one."""
        ws, there = ready, "seat_a_two"
        job = await _silent_job(ws)
        agents = [cli(blocked="account"), CODEX]
        await sync(ws, there, **facts(ws, agents=agents))
        got = await _again(ws, job, there)
        assert (got.status_code, got.json()["agent"]) == (201, None), got.text
        out = await sync(ws, there, **facts(ws, agents=agents))
        assert [(o["start_id"], o["agent"]) for o in out["start"]] == [(got.json()["id"], "codex")]

    async def test_the_old_machine_still_waits(self, ready) -> None:
        """§21.7. Work that is already on a machine stays there."""
        job = await _silent_job(ready)
        got = await _again(ready, job, "seat_a")
        assert (got.status_code, got.json()["state"]) == (201, "waiting"), got.text

    async def test_with_the_flag_off_the_codes_are_as_before(self, ready, monkeypatch) -> None:
        ws, there = ready, "seat_a_two"
        job = await _silent_job(ws)
        monkeypatch.setattr(get_settings(), "forge_ready_orgs", "")
        await sync(ws, there, **facts(ws, agents=[cli(takes_tasks=None)]))
        silent(ws, there)
        got = await _again(ws, job, there)
        assert got.json()["detail"] == {
            "error": "machine_silent",
            "message": "This machine does not answer now. Pick another one."}
        await sync(ws, there, **facts(ws, agents=[cli(takes_tasks=False, blocked="room")]))
        got = await _again(ws, job, there)
        assert (got.status_code, got.json()["agent"]) == (201, "claude"), got.text
