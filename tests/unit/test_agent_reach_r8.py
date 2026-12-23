"""FORGE-STEER (task 6526): how to reach the live session of a run.

Spec: ``project-docs/specs/metorite_forge.md`` §11.9.

The hermetic tests need no database: the patterns of the body, the pinned
copies of the edge and the gate of the tool. The R8 tests run the real
``/projects`` router as the NON-privileged app role, so FORCE RLS holds.

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** Each one turns the named test red.

* M1. ``agent_reach`` drops the member test.
  ``test_another_member_gets_403_or_404``.
* M2. ``agent_reach`` drops the connection test.
  ``test_another_connection_of_the_member_gets_403``.
* M3. ``agent_reach`` drops the agent test. ``test_a_person_gets_403``.
* M4. ``decorate`` drops the member filter.
  ``test_only_the_runs_member_reads_reach_and_steers``.
* M5. ``decorate`` drops the flag. ``test_with_the_flag_off_nothing_changes``.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import agent_reach, agent_runs
from pydantic import ValidationError
from sqlalchemy import text

from tests.unit.test_agent_ask_for_r8 import (  # noqa: F401 — fixtures
    MEMBER,
    world,
)
from tests.unit.test_agent_ask_for_r8 import w as ask_for_w  # noqa: F401 — a fixture
from tests.unit.test_agent_notices_r8 import (  # noqa: F401 — fixtures
    _open,
    _sent,
    _thought,
    n,
)
from tests.unit.test_agent_runs_r8 import _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

URL = "https://claude.ai/code/session_01ABCDEFGH234567"
REACH = {"session": "9b6d3d50", "url": URL, "account": "v***@dewin.in",
         "name": "6524 · steer"}


def _route(run: str) -> str:
    return f"/projects/agent-runs/{run}/reach"


class TestTheBody:

    def test_a_body_names_no_member_and_no_machine(self) -> None:
        assert set(agent_reach.ReachIn.model_fields) == {"session", "url", "account", "name"}
        for extra in ("member_email", "machine", "connection_id"):
            with pytest.raises(ValidationError):
                agent_reach.ReachIn(**{extra: "x"})

    @pytest.mark.parametrize("bad", [
        {"url": "http://claude.ai/code/session_01ABCDEFGH"},
        {"url": "https://claude.ai.evil.example/code"},
        {"url": "https://claude.ai/code/session_01ABCDEFGH?token=x"},
        {"session": "9b6d3d50; rm -rf /"},
        {"session": "9B6D3D50"},
        {"account": "vijay@dewin.in"},
    ])
    def test_a_bad_value_is_refused(self, bad: dict[str, str]) -> None:
        with pytest.raises(ValidationError):
            agent_reach.ReachIn(**bad)

    def test_the_good_values_pass(self) -> None:
        agent_reach.ReachIn(**REACH)
        agent_reach.ReachIn(url="https://claude.ai/code")


class TestTheEdge:

    def test_the_copies_equal_the_gateway(self) -> None:
        from agent_edge import tools

        assert tools.REACH_SESSION_PATTERN == agent_reach.SESSION_PATTERN
        assert tools.REACH_URL_PATTERN == agent_reach.URL_PATTERN
        assert set(tools.REACH_KEYS) == set(agent_reach.ReachIn.model_fields)
        assert tools.REACH_NOT_YOUR_RUN_DETAIL == agent_reach.NOT_YOUR_RUN
        assert tools.REACH_ENDED_DETAIL == agent_reach.RUN_ENDED
        assert tools.REACH_NOTHING_DETAIL == agent_reach.NOTHING_SENT

    def test_the_tool_shows_only_for_a_listed_org(self, monkeypatch) -> None:
        from agent_edge import tools

        org = "11111111-1111-1111-1111-111111111111"
        tool = tools.TOOLS["report_session_reach"]
        monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
        monkeypatch.setattr(get_settings(), "agent_access_writes_enabled", True,
                            raising=False)
        monkeypatch.setattr(get_settings(), "forge_steer_orgs", "")
        assert tools.offered(tool, org) is False
        monkeypatch.setattr(get_settings(), "forge_steer_orgs", org)
        assert tools.offered(tool, org) is True
        assert tool.session_reach is True
        assert tool.method == "POST" and tool.route == agent_reach_route()


def agent_reach_route() -> str:
    from agent_edge import tools

    return tools.RUN_REACH_ROUTE


@pytest.fixture
def s(n, monkeypatch):  # noqa: F811 — a fixture
    """The world of the notices test, with the steer flag on."""
    monkeypatch.setattr(get_settings(), "forge_steer_orgs", "*")
    return n


async def _report(call: Any, who: Any, run: str, **body: Any) -> Any:
    return await call(who, "POST", _route(run), body or REACH)


async def _reads(call: Any, who: Any, task: str, run: str) -> tuple[dict, dict]:
    """The run as *who* sees it, from the list of the task and from the run."""
    listed = await call(who, "GET", f"/projects/tasks/{task}/agent-runs")
    one = await call(who, "GET", f"/projects/agent-runs/{run}")
    assert listed.status_code == 200 and one.status_code == 200, listed.text + one.text
    mine = [r for r in listed.json()["rows"] if r["id"] == run]
    return mine[0], one.json()["run"]


@_DB_GATE
class TestReach:

    async def test_the_member_reads_what_the_connection_reported(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            got = await _report(call, s.agent, run)
            assert got.status_code == 200, got.text
            listed, one = await _reads(call, s.member, s.task, run)
        for shown in (listed, one):
            assert shown["reach"]["url"] == URL
            assert shown["reach"]["session"] == "9b6d3d50"
            assert shown["reach"]["account"] == "v***@dewin.in"
            assert shown["reach"]["reported_at"]

    async def test_a_report_of_the_same_session_keeps_the_other_keys(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            assert (await _report(call, s.agent, run)).status_code == 200
            got = await _report(call, s.agent, run, session=REACH["session"], name="later")
            assert got.status_code == 200, got.text
            _, one = await _reads(call, s.member, s.task, run)
        assert one["reach"]["name"] == "later" and one["reach"]["url"] == URL

    async def test_another_session_keeps_no_value_of_the_old_one(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            assert (await _report(call, s.agent, run)).status_code == 200
            assert (await _report(call, s.agent, run, session="0b599d39")).status_code == 200
            _, one = await _reads(call, s.member, s.task, run)
        assert one["reach"]["session"] == "0b599d39"
        assert not {"url", "account", "name"} & set(one["reach"])

    async def test_the_clear_of_the_next_session_takes_reach_too(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            assert (await _report(call, s.agent, run)).status_code == 200
        # The statement of a Resume and of a reopen (`_clear_run_label`).
        with s.p.admin_engine.begin() as c:
            c.execute(text(agent_runs._CLEAR_LABEL_SQL), {"rid": run})
            assert c.execute(text("SELECT reach FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                             {"r": run}).scalar() is None

    async def test_only_the_runs_member_reads_reach_and_steers(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            assert (await _report(call, s.agent, run)).status_code == 200
            for who in (s.owner, s.assignee):
                listed, one = await _reads(call, who, s.task, run)
                for shown in (listed, one):
                    assert "reach" not in shown and "steers" not in shown
            listed, _ = await _reads(call, s.agent, s.task, run)
        assert "reach" not in listed

    async def test_a_steer_reads_sent_then_read(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            sent = await _sent(call, s.member, run)
            _, before = await _reads(call, s.member, s.task, run)
            await _thought(call, s.agent, run)
            _, after = await _reads(call, s.member, s.task, run)
        assert [(x["id"], x["read"]) for x in before["steers"]] == [(sent, False)]
        assert [(x["id"], x["read"]) for x in after["steers"]] == [(sent, True)]

    async def test_with_notices_off_there_is_no_steers_key(self, s, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "agent_notices_orgs", "")
        async with _session(s.p) as call:
            run = await _open(s, call)
            _, one = await _reads(call, s.member, s.task, run)
        assert one["reach"] is None and "steers" not in one

    async def test_with_the_flag_off_nothing_changes(self, s, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_steer_orgs", "")
        async with _session(s.p) as call:
            run = await _open(s, call)
            got = await _report(call, s.agent, run)
            listed, one = await _reads(call, s.member, s.task, run)
        assert got.status_code == 404, got.text
        assert "reach" not in listed and "reach" not in one

    async def test_a_person_gets_403(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            got = await _report(call, s.member, run)
        assert got.status_code == 403, got.text

    async def test_another_connection_of_the_member_gets_403(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            got = await _report(call, s.other_conn, run)
        assert got.status_code == 403, got.text

    async def test_another_member_gets_403_or_404(self, s) -> None:
        from tests.unit.test_agent_runs_r8 import _principal, _seed_connection

        other = _principal(
            "sw64-assignee@askfor.test", s.org,
            agent_connection=_seed_connection(s.p, s.org, "sw64-assignee@askfor.test"))
        async with _session(s.p) as call:
            run = await _open(s, call)
            got = await _report(call, other, run)
        assert got.status_code in (403, 404), got.text

    async def test_an_ended_run_gets_409(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            done = await call(s.agent, "POST", f"/projects/agent-runs/{run}/finish", {})
            assert done.status_code == 200, done.text
            got = await _report(call, s.agent, run)
        assert got.status_code == 409, got.text

    async def test_an_empty_body_gets_422(self, s) -> None:
        async with _session(s.p) as call:
            run = await _open(s, call)
            got = await call(s.agent, "POST", _route(run), {})
        assert got.status_code == 422, got.text

    async def test_the_column_takes_only_an_object(self, s) -> None:
        import sqlalchemy

        async with _session(s.p) as call:
            run = await _open(s, call)
        stmt = text("UPDATE pm_agent_runs SET reach = CAST(:v AS jsonb)"
                    " WHERE id = CAST(:r AS uuid)")
        with s.p.admin_engine.begin() as c:
            assert c.execute(stmt, {"v": "{}", "r": run}).rowcount == 1
        with pytest.raises(sqlalchemy.exc.DBAPIError), s.p.admin_engine.begin() as c:
            c.execute(stmt, {"v": "[1]", "r": run})
