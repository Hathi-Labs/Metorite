"""FORGE-4a (task 5957): the call of the Foreman on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2, §4.3, §4.5, §4.7 and
§14.2 FORGE-4 (Done when). The hermetic half is ``test_foreman_wire.py``.

Each call goes to the REAL gateway app with a signature that the test makes,
as the edge door of FORGE-4b will. Branch 0, the routers and the rows run on
a private promoted catalog, as a role with no BYPASSRLS, with two
organizations. The helpers are those of ``test_agent_box_health_r8.py``.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_foreman_sync_r8.py -v -rxs

Without the database every test SKIPS, and the run reads green. A skip is not
a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py`` and
``B`` is ``routes/box_health.py``.

* M1. ``S`` ``_MINE_SQL`` drops the seat. ``test_a_sync_of_another_seat_gets_nothing``.
* M2. ``S`` ``_TAKE_SQL`` drops the whole test and the lock.
  ``test_two_syncs_at_once_give_the_order_to_one`` and
  ``test_a_lock_on_the_order_or_its_run_is_skipped``.
* M3. ``S`` ``_TAKEABLE_SQL`` drops the tests of a claim.
  ``test_a_claimed_run_is_skipped``.
* M4. ``S`` :func:`sync_orders` drops the flag test.
  ``test_with_the_flag_off_the_answer_carries_stops_only``.
* M5. ``B`` ``_SEAT_SQL`` drops ``foreman_seen_at``.
  ``test_a_machine_with_no_foreman_is_not_a_seat``.
* M6. ``S`` ``_JOB_LIVE_SQL`` needs the instance again.
  ``test_a_restarted_foreman_reports_its_live_job``.
* M8. ``S`` ``STOP_RUN_STATUSES`` drops ``released``, or ``_TAKEABLE_SQL``
  drops ``_TASK_BUSY_SQL``.
  ``test_a_released_run_stops_before_its_task_starts_again``.
* M9. ``S`` :func:`_apply_job` stops an unknown order.
  ``test_a_stop_needs_a_positive_reason``.
* M10. ``S`` :func:`sync_orders` drops the sort of the jobs.
  ``test_syncs_with_jobs_in_opposite_order_do_not_deadlock``.
* M12. ``S`` ``_JOB_LIVE_SQL`` takes ``ended`` too.
  ``test_a_live_job_never_revives_an_order_that_is_over``.
* M13. ``S`` ``_JOB_STOP_SQL`` needs the seat, or drops the member.
  ``test_a_stop_reaches_the_job_after_a_reconnect``.
* M14. ``S`` ``_TASK_BUSY_SQL`` reads the stored ``running`` again.
  ``test_an_order_that_nobody_reports_never_blocks_its_task``.
* M11. ``S`` ``_MINE_SQL`` drops the member.
  ``test_a_sync_of_another_seat_gets_nothing``.
* M7. ``S`` ``_TAKEABLE_SQL`` reads the stored state only.
  ``test_an_order_that_is_over_is_skipped``.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_writes as w
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_box_health_r8 import (  # noqa: F401 (two are fixtures)
    INTERNAL,
    MEMBER_A2,
    MEMBER_B,
    OWNER_A,
    RUNNER,
    _connection,
    _in_scope,
    _signed,
    live,
    live_app,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_DB_GATE = w._DB_GATE
_APP_ROLE = "acb_app_foremansync"
_APP_PW = "foremansync_scratch_pw"
SYNC = agent_oauth.FOREMAN_SYNC_ROUTE
ONE, TWO = "1" * 16, "2" * 16


def _project(seeder: Any, member: str, name: str) -> tuple[str, str]:
    """A project that *member* alone sees, and its lane."""
    pid = str(seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses) VALUES (:n, 'active', 'manual', 'x@y.test',"
        " CAST(:o AS uuid), 'Asia/Kolkata', true) RETURNING id", n=name, o=seeder.org))
    seeder.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
               " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))"
               " RETURNING project_id", p=pid, s=member, o=seeder.org)
    return pid, seeder.status(pid, "To do", "todo", 10)


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog with two tenants. ``live_app`` uses it."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_foremansync"
    _clone_promoted_database(admin_url, dedicated)
    ded = admin_url.set(database=dedicated)
    eng = create_engine(ded, future=True)
    with create_engine(ded, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public",
                      "EXECUTE ON ALL FUNCTIONS IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_APP_ROLE}"))
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, "foremansync-a"), (org_b, "foremansync-b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    a, b = w._Seeder(eng, org_a), w._Seeder(eng, org_b)
    a.member(OWNER_A, ["feature:projects"])
    a.member(MEMBER_A2, ["feature:projects"])
    b.member(MEMBER_B, ["feature:projects"])
    ws = SimpleNamespace(admin=eng, org_a=org_a, org_b=org_b, c={}, tok={}, org={}, a=a, b=b)
    runner, write = (RUNNER,), ("projects:read", "projects:write")
    for name, seeder, member, scopes, box in (
            ("seat_a", a, OWNER_A, runner, "vj-pc"),
            # Another seat of the SAME member.
            ("seat_a_two", a, OWNER_A, runner, "vj-laptop"),
            ("seat_a2", a, MEMBER_A2, runner, "a2-pc"),
            ("seat_b", b, MEMBER_B, runner, "b-pc"),
            # `live` warms the app up with this one. It holds no box:runner.
            ("box_a_projects", a, OWNER_A, write, "agents-of-vj-pc"),
            ("oauth_a", a, OWNER_A, write, None)):
        ws.c[name], ws.tok[name] = _connection(seeder, member, scopes, box=box)
        ws.org[name] = seeder.org
    ws.project, ws.lane = _project(a, OWNER_A, "Forge")
    ws.hidden, ws.hidden_lane = _project(a, OWNER_A, "Was shared")
    ws.project_b, ws.lane_b = _project(b, MEMBER_B, "B")
    ws.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield ws

    eng.dispose()
    w._drop_database(admin_url, dedicated)


@pytest.fixture
async def fw(live, monkeypatch):  # noqa: F811 (a fixture)
    """The live app with the Forge on, and with no run and no order."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    with live.admin.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return live


def _body(ws: Any, **over: Any) -> dict[str, Any]:
    return {"instance": ONE, "machine": "a" * 32, "foreman_version": "0.4.0",
            "agents": [{"agent": "codex", "signed_in": "no"},
                       {"agent": "claude", "signed_in": "yes"}],
            "folders": [{"label": "Metorite", "project_id": ws.project}], **over}


async def sync(ws: Any, seat: str = "seat_a", **over: Any) -> dict[str, Any]:
    r = await _signed(ws, seat, "POST", SYNC, _body(ws, **over))
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == {"start", "stop", "wait_s"}
    assert all(set(o) == set(starts.START_KEYS) for o in out["start"])
    assert all(set(o) == set(starts.STOP_KEYS) for o in out["stop"])
    return out


async def person(ws: Any, method: str, path: str, body: dict[str, Any] | None = None,
                 email: str = OWNER_A) -> httpx.Response:
    from gateway.main import app as gateway_app

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, json=body, headers={
                "Authorization": f"Bearer {INTERNAL}", "X-User-Email": email})
    return await _in_scope(ws, go)


async def order(ws: Any, *, agent: str | None = None, hidden: bool = False,
                seat: str = "seat_a") -> dict[str, Any]:
    """A fresh task, and a start of its member at *seat*. The order."""
    project, lane = (ws.hidden, ws.hidden_lane) if hidden else (ws.project, ws.lane)
    task = ws.a.task(project, lane, "Fix it")
    r = await person(ws, "POST", f"/projects/tasks/{task}/starts",
                     {"connection_id": ws.c[seat], **({"agent": agent} if agent else {})})
    assert r.status_code == 201, r.text
    return r.json()["start"]


def _sql(ws: Any, sql: str, **params: Any) -> None:
    with ws.admin.begin() as c:
        c.execute(text(sql), params)


def _order(ws: Any, sid: str) -> Any:
    with ws.admin.connect() as c:
        return c.execute(text("SELECT * FROM pm_agent_run_starts WHERE id = CAST(:s AS uuid)"),
                         {"s": sid}).one()


def _ids(out: dict[str, Any], kind: str = "start") -> list[str]:
    return [o["start_id"] for o in out[kind]]


def _machine(ws: Any) -> list[Any]:
    with ws.admin.connect() as c:
        return list(c.execute(text("SELECT * FROM agent_box_health ORDER BY connection_id")))


@_DB_GATE
class TestTheReport:

    async def test_the_report_updates_one_machine_row(self, fw) -> None:
        await sync(fw, mem_free_mb=10)
        await sync(fw, mem_free_mb=20)
        row, = _machine(fw)
        assert str(row.connection_id) == fw.c["seat_a"] and row.member_email == OWNER_A
        assert str(row.organization_id) == fw.org_a and row.mem_free_mb == 20
        assert row.foreman_version == "0.4.0" and row.foreman_seen_at == row.reported_at
        # CLI-4a N2: the whole item, so a report with no key stores no key.
        assert row.agents == [
            {"agent": "codex", "version": None, "signed_in": "no", "proof": "untested"},
            {"agent": "claude", "version": None, "signed_in": "yes", "proof": "untested"}]
        assert row.folders == [{"label": "Metorite", "project_id": fw.project}]

    async def test_the_health_report_leaves_the_foreman_columns_alone(self, fw) -> None:
        await sync(fw)
        before, = _machine(fw)
        r = await _signed(fw, "seat_a", "POST", agent_oauth.BOX_HEALTH_ROUTE, {"sessions": 4})
        assert r.status_code == 200, r.text
        after, = _machine(fw)
        assert after.sessions == 4 and after.reported_at > before.reported_at
        for column in ("foreman_seen_at", "foreman_version", "agents", "folders"):
            assert getattr(after, column) == getattr(before, column), column

    async def test_a_sync_keeps_each_health_value_that_it_omits(self, fw) -> None:
        """The health runner may use the same connection. Its own report
        still replaces each value."""
        sent = {"mem_free_mb": 99, "sign_in_state": "signed_in", "sessions": 3,
                "leases": {"port": 1}, "host_label": "vj-pc", "reporter_version": "1.0",
                "idle_counts": {"S1": {"did": 1, "would": 2}}}
        health = agent_oauth.BOX_HEALTH_ROUTE
        assert (await _signed(fw, "seat_a", "POST", health, sent)).status_code == 200
        await sync(fw)
        row, = _machine(fw)
        assert {k: getattr(row, k) for k in sent} == sent
        await sync(fw, sessions=4, mem_free_mb=None, leases={})
        row, = _machine(fw)
        assert (row.sessions, row.mem_free_mb, row.leases) == (4, 99, {})
        assert (await _signed(fw, "seat_a", "POST", health, {})).status_code == 200
        row, = _machine(fw)
        assert (row.mem_free_mb, row.sessions, row.sign_in_state, row.host_label) == (
            None, None, "unknown", None)

    async def test_a_bad_order_cannot_lose_the_report(self, fw, monkeypatch) -> None:
        async def broken(*_: Any, **__: Any) -> None:
            raise RuntimeError("the order half broke")

        monkeypatch.setattr(starts, "sync_orders", broken)
        with pytest.raises(RuntimeError):
            await _signed(fw, "seat_a", "POST", SYNC, _body(fw))
        assert _machine(fw)[0].foreman_seen_at is not None

    async def test_an_unknown_key_is_422_and_echoes_nothing(self, fw) -> None:
        for key in ("organization_id", "connection_id", "member_email"):
            r = await _signed(fw, "seat_a", "POST", SYNC, _body(fw, **{key: "leak-me"}))
            assert r.status_code == 422 and "leak-me" not in r.text, r.text
        assert _machine(fw) == []

    @pytest.mark.parametrize("name", ["box_a_projects", "oauth_a"])
    async def test_a_token_without_the_runner_scope_gets_403(self, fw, name) -> None:
        r = await _signed(fw, name, "POST", SYNC, _body(fw))
        assert r.status_code == 403 and r.json()["detail"] == agent_oauth.BOX_ONLY_CODE
        assert _machine(fw) == []

    async def test_a_person_gets_403(self, fw) -> None:
        r = await person(fw, "POST", SYNC, _body(fw))
        assert r.status_code == 403 and r.json()["detail"] == agent_oauth.BOX_ONLY_CODE

    async def test_with_the_health_flag_off_the_route_is_404(self, fw, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "agent_box_health_orgs", fw.org_b)
        r = await _signed(fw, "seat_a", "POST", SYNC, _body(fw))
        assert r.status_code == 404 and _machine(fw) == []


@_DB_GATE
class TestTheTake:

    async def test_a_sync_takes_an_order_one_time(self, fw) -> None:
        await sync(fw)
        made = await order(fw)
        out = await sync(fw)
        assert out["start"] == [{
            "start_id": made["id"], "run_id": made["run_id"], "task_id": made["task_id"],
            "project_id": fw.project, "agent": "claude", "folder": "Metorite", "kind": "work"}]
        assert out["stop"] == [] and out["wait_s"] == agent_oauth.FOREMAN_WAIT_S
        row = _order(fw, made["id"])
        assert (row.state, row.taken_by_instance, row.agent, row.folder) == (
            "taken", ONE, "claude", "Metorite")
        assert (row.lease_until - row.taken_at).total_seconds() == starts.TAKE_LEASE_S
        assert _ids(await sync(fw)) == []

    async def test_two_syncs_at_once_give_the_order_to_one(self, fw, monkeypatch) -> None:
        """Both calls read the order as a candidate before either one takes it."""
        await sync(fw)
        made = await order(fw)
        real, gate, read = starts.member_sees_project, asyncio.Event(), []

        async def both_first(*args: Any) -> Any:
            read.append(1)
            if len(read) == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), 10)
            return await real(*args)

        monkeypatch.setattr(starts, "member_sees_project", both_first)
        got = await asyncio.gather(sync(fw), sync(fw, instance=TWO))
        assert sorted(len(g["start"]) for g in got) == [0, 1], got
        winner = ONE if got[0]["start"] else TWO
        assert _order(fw, made["id"]).taken_by_instance == winner

    @pytest.mark.parametrize("lock", [
        "SELECT 1 FROM pm_agent_run_starts WHERE id = CAST(:s AS uuid) FOR UPDATE",
        "UPDATE pm_agent_runs SET session_key = NULL WHERE id = CAST(:r AS uuid)"])
    async def test_a_lock_on_the_order_or_its_run_is_skipped(self, fw, lock) -> None:
        """A take, or a claim, that is in flight: no wait and no order."""
        await sync(fw)
        made = await order(fw)
        with fw.admin.connect() as c:
            c.execute(text(lock), {"s": made["id"], "r": made["run_id"]})
            out = await asyncio.wait_for(sync(fw), 20)
            c.rollback()
        assert _ids(out) == []
        assert _ids(await sync(fw)) == [made["id"]]

    async def test_a_sync_of_another_seat_gets_nothing(self, fw) -> None:
        """Another seat of the same member, another member, another org."""
        for seat in ("seat_a", "seat_a_two", "seat_a2", "seat_b"):
            await sync(fw, seat)
        made = await order(fw)
        for seat in ("seat_a_two", "seat_a2", "seat_b"):
            out = await sync(fw, seat, jobs=[{"start_id": made["id"], "state": "ended",
                                              "result": "done"}])
            assert out["start"] == [], seat
            assert _order(fw, made["id"]).state == "waiting", seat
        # An order at the seat of another member than its own: nobody takes it,
        # also when the run moved there and that member sees the project.
        _sql(fw, "UPDATE pm_agent_run_starts SET seat_connection_id = CAST(:c AS uuid)",
             c=fw.c["seat_a2"])
        _sql(fw, "UPDATE pm_agent_runs SET connection_id = CAST(:c AS uuid)", c=fw.c["seat_a2"])
        _sql(fw, "INSERT INTO pm_project_grants (project_id, subject, created_by,"
                 " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))",
             p=fw.project, s=MEMBER_A2, o=fw.org_a)
        try:
            assert (await sync(fw, "seat_a2"))["start"] == []
        finally:
            _sql(fw, "DELETE FROM pm_project_grants WHERE subject = :s", s=MEMBER_A2)

    async def test_the_app_role_of_another_org_reads_no_order(self, fw) -> None:
        from acb_common.db import tenant_session

        await sync(fw)
        made = await order(fw)

        async def read() -> tuple[int, int]:
            out = []
            for org in (fw.org_a, fw.org_b):
                async with tenant_session(org) as db:
                    out.append((await db.execute(text(
                        "SELECT count(*) FROM pm_agent_run_starts"
                        " WHERE id = CAST(:s AS uuid)"), {"s": made["id"]})).scalar())
            return out[0], out[1]
        assert await _in_scope(fw, read) == (1, 0)

    @pytest.mark.parametrize("claim", [
        "status = 'in_progress'", "session_key = 'abcdefghijklmnopqrstuv'", "last_agent_activity_at = now()",
        "connection_id = CAST(:other AS uuid)"])
    async def test_a_claimed_run_is_skipped(self, fw, claim) -> None:
        await sync(fw)
        made = await order(fw)
        _sql(fw, f"UPDATE pm_agent_runs SET {claim}, id = id"
                 " WHERE id = CAST(:r AS uuid) AND CAST(:other AS text) <> ''",
             r=made["run_id"], other=fw.c["box_a_projects"])
        assert _ids(await sync(fw)) == []
        assert _order(fw, made["id"]).state == "waiting"

    @pytest.mark.parametrize("over", [
        "UPDATE pm_agent_runs SET status = 'abandoned' WHERE id = CAST(:r AS uuid)",
        "UPDATE pm_agent_run_starts SET made_at = now() - interval '24 hours 1 minute'"
        " WHERE run_id = CAST(:r AS uuid)"])
    async def test_an_order_that_is_over_is_skipped(self, fw, over) -> None:
        await sync(fw)
        made = await order(fw)
        _sql(fw, over, r=made["run_id"])
        out = await sync(fw)
        assert out["start"] == [] and out["stop"] == []

    async def test_an_order_that_fails_a_check_does_not_block_the_next(self, fw) -> None:
        """A hidden task, a project with no folder and a signed-out CLI stay
        ``waiting``. The newest order still starts."""
        await sync(fw)
        hidden = await order(fw, hidden=True)
        out_cli = await order(fw, agent="codex")
        no_cli = await order(fw, agent="gemini")
        good = await order(fw)
        with fw.admin.begin() as c:
            c.execute(text("DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)"),
                      {"p": fw.hidden})
        try:
            # The folder is there, so only the project check can refuse it.
            out = await sync(fw, folders=[{"label": "Metorite", "project_id": fw.project},
                                          {"label": "H", "project_id": fw.hidden}])
        finally:
            fw.a.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                     " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))"
                     " RETURNING project_id", p=fw.hidden, s=OWNER_A, o=fw.org_a)
        assert _ids(out) == [good["id"]]
        waits = {x["id"]: (_order(fw, x["id"]).state, _order(fw, x["id"]).reason)
                 for x in (hidden, out_cli, no_cli)}
        assert waits == {hidden["id"]: ("waiting", None),
                         out_cli["id"]: ("waiting", "signed_out"),
                         no_cli["id"]: ("waiting", "agent_missing")}

    async def test_with_no_folder_the_order_waits(self, fw) -> None:
        await sync(fw)
        made = await order(fw)
        assert _ids(await sync(fw, folders=[])) == []
        row = _order(fw, made["id"])
        assert (row.state, row.reason) == ("waiting", "no_folder")
        assert _ids(await sync(fw)) == [made["id"]]
        assert _order(fw, made["id"]).reason is None

    async def test_an_archived_project_starts_nothing(self, fw) -> None:
        await sync(fw)
        await order(fw)
        _sql(fw, "UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:p AS uuid)",
             p=fw.project)
        try:
            assert _ids(await sync(fw)) == []
        finally:
            _sql(fw, "UPDATE pm_projects SET archived_at = NULL WHERE id = CAST(:p AS uuid)",
                 p=fw.project)

    async def test_one_answer_holds_the_cap(self, fw, monkeypatch) -> None:
        monkeypatch.setattr(agent_oauth, "FOREMAN_ORDERS_MAX", 2)
        await sync(fw)
        made = [(await order(fw))["id"] for _ in range(3)]
        assert _ids(await sync(fw)) == made[:2]
        assert _ids(await sync(fw)) == made[2:]

    async def test_a_lease_that_ends_puts_the_order_back_for_its_seat(self, fw) -> None:
        for seat in ("seat_a", "seat_a_two"):
            await sync(fw, seat)
        made = await order(fw)
        assert _ids(await sync(fw)) == [made["id"]]
        _sql(fw, "UPDATE pm_agent_run_starts SET lease_until = now() - interval '1 second'")
        assert _ids(await sync(fw, "seat_a_two")) == []
        assert _order(fw, made["id"]).state == "taken"
        assert _ids(await sync(fw, folders=[])) == []
        assert _order(fw, made["id"]).state == "waiting"
        assert _ids(await sync(fw, instance=TWO)) == [made["id"]]
        assert _order(fw, made["id"]).taken_by_instance == TWO

    async def test_a_machine_with_no_foreman_is_not_a_seat(self, fw) -> None:
        """Contract item 7. A machine that only reports its health starts as
        before: a run in ``needs_agent`` and no order. ``/starts`` says why."""
        r = await _signed(fw, "seat_a", "POST", agent_oauth.BOX_HEALTH_ROUTE, {"sessions": 1})
        assert r.status_code == 200, r.text
        task = fw.a.task(fw.project, fw.lane, "No Foreman")
        refused = await person(fw, "POST", f"/projects/tasks/{task}/starts",
                               {"connection_id": fw.c["seat_a"]})
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["error"] == starts.NO_FOREMAN == "no_foreman"
        with fw.admin.connect() as c:
            assert c.execute(text("SELECT count(*) FROM pm_agent_runs")).scalar() == 0
        # A CLI key there is 422, as at any connection that is not a seat.
        keyed = await person(fw, "POST", f"/projects/tasks/{task}/agent-runs",
                             {"connection_id": fw.c["seat_a"], "body": "x", "agent": "claude"})
        assert keyed.status_code == 422, keyed.text
        made = await person(fw, "POST", f"/projects/tasks/{task}/agent-runs",
                            {"connection_id": fw.c["seat_a"], "body": "Fix it."})
        assert made.status_code == 201, made.text
        assert set(made.json()) == {"run", "created"}
        with fw.admin.connect() as c:
            assert c.execute(text("SELECT count(*) FROM pm_agent_run_starts")).scalar() == 0
        listed = await person(fw, "GET", "/projects/agent-runs?needs_agent=true")
        assert made.json()["run"]["id"] in [x["id"] for x in listed.json()["rows"]]
        # The seat of another member is still 403, before the 409.
        other = await person(fw, "POST", f"/projects/tasks/{task}/starts",
                             {"connection_id": fw.c["seat_a2"]})
        assert other.status_code == 403, other.text


@_DB_GATE
class TestTheJobs:

    async def _taken(self, ws: Any) -> dict[str, Any]:
        await sync(ws)
        made = await order(ws)
        assert _ids(await sync(ws)) == [made["id"]]
        return made

    async def test_a_job_runs_and_ends_and_never_writes_the_run(self, fw) -> None:
        made = await self._taken(fw)

        def run() -> Any:
            with fw.admin.connect() as c:
                return c.execute(text("SELECT to_jsonb(r) FROM pm_agent_runs r")).scalar_one()
        before = run()
        job = {"start_id": made["id"], "state": "running"}
        assert (await sync(fw, jobs=[{**job, "subagents": {"running": 2}}]))["stop"] == []
        row = _order(fw, made["id"])
        assert row.state == "running" and row.running_at and row.lease_until is None
        await sync(fw, jobs=[{**job, "subagents": {"done": 1}, "commit_sha": "abcdef1"}])
        await sync(fw, jobs=[job])
        row = _order(fw, made["id"])
        assert row.subagents == {"running": 2, "done": 1} and row.commit_sha == "abcdef1"
        # A Foreman that restarted reports the end.
        await sync(fw, instance=TWO, jobs=[{**job, "state": "ended", "result": "done"}])
        row = _order(fw, made["id"])
        assert (row.state, row.result) == ("ended", "done") and row.ended_at
        assert run() == before

    async def test_a_refused_job_keeps_its_reason(self, fw) -> None:
        made = await self._taken(fw)
        await sync(fw, jobs=[{"start_id": made["id"], "state": "refused", "result": "room"}])
        row = _order(fw, made["id"])
        assert (row.state, row.reason, row.result) == ("refused", "room", None)

    async def test_a_restarted_foreman_reports_its_live_job(self, fw) -> None:
        """The seat and the journal are the lock, not the instance. Instance
        ONE takes, the agent claims, the lease ends, and TWO reports."""
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        _sql(fw, "UPDATE pm_agent_runs SET status = 'in_progress',"
                 " last_agent_activity_at = now(), connection_id = CAST(:c AS uuid)",
             c=fw.c["box_a_projects"])
        _sql(fw, "UPDATE pm_agent_run_starts SET lease_until = now() - interval '1 second'")
        await sync(fw, instance=TWO)
        assert _order(fw, made["id"]).state == "waiting"
        # Over 24 hours old, so a read says `cancelled`. A live job gets no stop.
        _sql(fw, "UPDATE pm_agent_run_starts SET made_at = now() - interval '25 hours'")
        out = await sync(fw, instance=TWO, jobs=[job])
        assert out["stop"] == [] and _order(fw, made["id"]).state == "running"
        assert (await sync(fw, instance=TWO, jobs=[job]))["stop"] == []
        _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping'")
        assert _ids(await sync(fw, instance=TWO, jobs=[job]), "stop") == [made["id"]]
        assert _order(fw, made["id"]).state == "stopping"

    async def test_a_job_of_an_order_that_nobody_took_stays_waiting(self, fw) -> None:
        await sync(fw)
        made = await order(fw)
        job = {"start_id": made["id"], "state": "running"}
        assert (await sync(fw, folders=[], jobs=[job]))["stop"] == []
        assert _order(fw, made["id"]).state == "waiting"

    async def test_a_stop_needs_a_positive_reason(self, fw, monkeypatch) -> None:
        """§4.10: one bad release, or a machine that connects again, must not
        end every job. No stop: an unknown order, the order of another seat,
        an order that ended, a run that the agent completed."""
        seen: list[dict[str, Any]] = []
        monkeypatch.setattr(starts._log, "warning", lambda _e, **kw: seen.append(kw))
        made = await self._taken(fw)
        ghost = str(uuid.uuid4())
        jobs = [{"start_id": x, "state": "running"} for x in (ghost, made["id"])]
        assert (await sync(fw, jobs=jobs))["stop"] == []
        assert seen == [{"seat": fw.c["seat_a"], "start_ids": [ghost]}]
        await sync(fw, "seat_a_two")
        assert (await sync(fw, "seat_a_two", jobs=[jobs[1]]))["stop"] == []
        assert _order(fw, made["id"]).state == "running"
        _sql(fw, "UPDATE pm_agent_runs SET status = 'completed'")
        assert (await sync(fw, jobs=[jobs[1]]))["stop"] == []
        _sql(fw, "UPDATE pm_agent_run_starts SET state = 'ended'")
        assert (await sync(fw, jobs=[jobs[1]]))["stop"] == []
        # The positive reasons: a stored `cancelled`, and a run that must stop.
        _sql(fw, "UPDATE pm_agent_run_starts SET state = 'cancelled'")
        assert _ids(await sync(fw, jobs=[jobs[1]]), "stop") == [made["id"]]
        _sql(fw, "UPDATE pm_agent_run_starts SET state = 'ended'")
        _sql(fw, "UPDATE pm_agent_runs SET status = 'released'")
        assert _ids(await sync(fw, jobs=[jobs[1]]), "stop") == [made["id"]]

    @pytest.mark.parametrize("status", ["stopping", "stopped", "abandoned", "released"])
    async def test_each_run_that_must_stop_sends_a_stop(self, fw, status) -> None:
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        # The age of the order does not matter (a stop never expires).
        _sql(fw, "UPDATE pm_agent_run_starts SET made_at = now() - interval '30 days'")
        _sql(fw, f"UPDATE pm_agent_runs SET status = '{status}'")
        assert _ids(await sync(fw), "stop") == [made["id"]]
        assert _order(fw, made["id"]).state == "stopping"

    async def test_a_released_run_stops_before_its_task_starts_again(self, fw) -> None:
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        r = await person(fw, "POST", f"/projects/agent-runs/{made['run_id']}/release", {})
        assert r.status_code == 200, r.text
        new = await self._again(fw, made)
        out = await sync(fw, jobs=[job])
        assert _ids(out, "stop") == [made["id"]] and _ids(out) == []
        assert _ids(await sync(fw, jobs=[job])) == []
        out = await sync(fw, jobs=[{**job, "state": "ended", "result": "stopped"}])
        assert out["stop"] == [] and _ids(out) == [new]

    async def _again(self, ws: Any, made: dict[str, Any], seat: str = "seat_a") -> str:
        """A second start of the task of *made*."""
        r = await person(ws, "POST", f"/projects/tasks/{made['task_id']}/starts",
                         {"connection_id": ws.c[seat]})
        assert r.status_code == 201, r.text
        return r.json()["start"]["id"]

    async def test_an_order_that_nobody_reports_never_blocks_its_task(self, fw) -> None:
        """An old order still reads `running`, and its run is over."""
        made = await self._taken(fw)
        _sql(fw, "UPDATE pm_agent_run_starts SET state = 'running', running_at = now(),"
                 " lease_until = NULL, made_at = now() - interval '90 days'")
        _sql(fw, "UPDATE pm_agent_runs SET status = 'completed'")
        new = await self._again(fw, made)
        job = {"start_id": made["id"], "state": "running"}
        assert _ids(await sync(fw, jobs=[job])) == []
        assert (_order(fw, new).state, _order(fw, new).reason) == ("waiting", "line")
        assert _ids(await sync(fw)) == [new]
        assert _order(fw, new).reason is None

    async def test_a_taken_order_under_its_lease_blocks_its_task(self, fw) -> None:
        made = await self._taken(fw)
        _sql(fw, "UPDATE pm_agent_runs SET status = 'released'")
        new = await self._again(fw, made)
        out = await sync(fw)
        assert _ids(out, "stop") == [made["id"]] and _ids(out) == []
        assert _order(fw, new).reason == "line"
        _sql(fw, "UPDATE pm_agent_run_starts SET lease_until = now() - interval '1 second'"
                 " WHERE id = CAST(:s AS uuid)", s=made["id"])
        assert _ids(await sync(fw)) == [new]

    async def test_a_live_job_holds_its_task_after_a_reconnect(self, fw) -> None:
        """The old order is at the old seat, and the new start at the new one."""
        for seat in ("seat_a_two", "seat_b"):
            await sync(fw, seat)
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        _sql(fw, "UPDATE pm_agent_runs SET status = 'released'")
        new = await self._again(fw, made, "seat_a_two")
        out = await sync(fw, "seat_a_two", jobs=[job])
        assert _ids(out, "stop") == [made["id"]] and _ids(out) == []
        assert (_order(fw, new).state, _order(fw, new).reason) == ("waiting", "line")
        # The order id of another organization, or of another member, holds nothing.
        task_b = fw.b.task(fw.project_b, fw.lane_b, "B")
        r = await person(fw, "POST", f"/projects/tasks/{task_b}/starts",
                         {"connection_id": fw.c["seat_b"]}, email=MEMBER_B)
        assert r.status_code == 201, r.text
        _sql(fw, "UPDATE pm_agent_run_starts SET member_email = :m WHERE id = CAST(:s AS uuid)",
             m=MEMBER_A2, s=made["id"])
        other = {"start_id": r.json()["start"]["id"], "state": "running"}
        out = await sync(fw, "seat_a_two", jobs=[job, other])
        assert _ids(out) == [new] and out["stop"] == []

    @pytest.mark.parametrize("state", ["running", "stopping"])
    async def test_a_stop_reaches_the_job_after_a_reconnect(self, fw, state) -> None:
        """The machine signed in again, so it has a new connection id."""
        for seat in ("seat_a_two", "seat_a2", "seat_b"):
            await sync(fw, seat)
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        assert (await sync(fw, "seat_a_two", jobs=[job]))["stop"] == []
        if state == "running":
            _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping'")
        else:
            _sql(fw, "UPDATE pm_agent_run_starts SET state = 'stopping'")
        # Another member and another organization get nothing.
        for seat in ("seat_a2", "seat_b"):
            assert (await sync(fw, seat, jobs=[job]))["stop"] == [], seat
        assert (await sync(fw, "seat_a_two"))["stop"] == []
        assert _ids(await sync(fw, "seat_a_two", jobs=[job]), "stop") == [made["id"]]
        # The answer is the whole effect: no row of the old seat moves.
        assert _order(fw, made["id"]).state == state

    @pytest.mark.parametrize("state", ["ended", "refused", "cancelled"])
    async def test_a_live_job_never_revives_an_order_that_is_over(self, fw, state) -> None:
        made = await self._taken(fw)
        _sql(fw, "UPDATE pm_agent_run_starts SET state = CAST(:st AS text)", st=state)
        await sync(fw, jobs=[{"start_id": made["id"], "state": "running"}])
        row = _order(fw, made["id"])
        assert row.state == state and row.running_at is None

    async def test_the_stops_leave_room_for_starts(self, fw, monkeypatch) -> None:
        monkeypatch.setattr(agent_oauth, "FOREMAN_ORDERS_MAX", 4)
        await sync(fw)
        old = [(await order(fw))["id"] for _ in range(5)]
        _sql(fw, "UPDATE pm_agent_run_starts SET state = 'stopping'")
        assert len((await sync(fw))["stop"]) == 4
        new = [(await order(fw))["id"] for _ in range(3)]
        out = await sync(fw)
        assert _ids(out) == new[:2] and len(out["stop"]) == 2
        assert set(_ids(out, "stop")) < set(old)
        # A live job gets its stop first, so an old order cannot hold its place.
        live_job = {"start_id": old[0], "state": "running"}
        assert old[0] in _ids(await sync(fw, jobs=[live_job]), "stop")

    async def test_syncs_with_jobs_in_opposite_order_do_not_deadlock(self, fw) -> None:
        await sync(fw)
        made = [(await order(fw))["id"] for _ in range(8)]
        await sync(fw)
        _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping' WHERE id IN"
                 " (SELECT run_id FROM pm_agent_run_starts ORDER BY id DESC LIMIT 4)")
        jobs = [{"start_id": x, "state": "running"} for x in made]
        got = await asyncio.gather(*(
            sync(fw, jobs=jobs if n % 3 == 0 else jobs[::-1] if n % 3 == 1 else jobs[2:5])
            for n in range(18)), return_exceptions=True)
        bad = [g for g in got if isinstance(g, BaseException)]
        assert bad == [], bad

    async def test_a_stop_of_the_run_goes_down_until_the_job_ends(self, fw) -> None:
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping'")
        assert _ids(await sync(fw, jobs=[job]), "stop") == [made["id"]]
        assert _ids(await sync(fw, jobs=[{**job, "state": "stopping"}]), "stop") == [made["id"]]
        out = await sync(fw, jobs=[{**job, "state": "ended", "result": "stopped"}])
        assert out["stop"] == [] and out["start"] == []
        assert _order(fw, made["id"]).state == "ended"

    @pytest.mark.parametrize("result", [
        "stopped", "done", "failed", "limit", "signed_out", "lost"])
    async def test_the_end_of_the_job_closes_a_stopping_run(self, fw, result) -> None:
        """Task 7430. The person pressed Stop, and the agent ended with no finish.
        A lost job can come back, so its run stays."""
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping',"
                 " session_key = repeat('k', 22)")
        end = {**job, "state": "ended", "result": result}
        await sync(fw, jobs=[end])
        await sync(fw, jobs=[end])
        with fw.admin.connect() as c:
            [run] = c.execute(text("SELECT * FROM pm_agent_runs")).fetchall()
            lines = c.execute(text(
                "SELECT count(*) FROM pm_agent_run_activities"
                " WHERE content->>'body' = 'The agent stopped.'")).scalar_one()
        if result == "lost":
            assert (run.status, run.ended_at, lines) == ("stopping", None, 0)
        else:
            assert (run.status, run.session_key, lines) == ("stopped", None, 1)
            assert run.ended_at is not None

    @pytest.mark.parametrize("status", [
        "created", "in_progress", "awaiting", "completed", "failed", "stopped",
        "abandoned", "released"])
    async def test_the_end_of_the_job_leaves_each_other_run(self, fw, status) -> None:
        """Task 7430. No Stop waits, or the run is over. An abandoned run is one
        that another session took over."""
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        _sql(fw, f"UPDATE pm_agent_runs SET status = '{status}'")

        def run() -> Any:
            with fw.admin.connect() as c:
                return c.execute(text("SELECT to_jsonb(r) FROM pm_agent_runs r")).scalar_one()
        before = run()
        await sync(fw, jobs=[{**job, "state": "ended", "result": "stopped"}])
        assert _order(fw, made["id"]).state == "ended"
        assert run() == before

    async def test_with_the_flag_off_the_answer_carries_stops_only(
            self, fw, monkeypatch) -> None:
        made = await self._taken(fw)
        job = {"start_id": made["id"], "state": "running"}
        await sync(fw, jobs=[job])
        waiting = await order(fw)
        _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping' WHERE id = CAST(:r AS uuid)",
             r=made["run_id"])
        monkeypatch.setattr(get_settings(), "forge_orgs", fw.org_b)
        out = await sync(fw, jobs=[job])
        assert out["start"] == [] and _ids(out, "stop") == [made["id"]]
        assert _order(fw, waiting["id"]).state == "waiting"
