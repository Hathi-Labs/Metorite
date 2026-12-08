"""FLEET-9 (task 5090) — the record of an account switch (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.14 rules F4 and F7,
§3.12.11 ("The job") and §3.12.19 (the machine record).

The outside orchestrator reports each switch of the account of a machine
through ``report_job``, kind ``account_switch``. A final report may carry the
switch record: ``box``, ``from_account``, ``to_account`` and ``test``. The
migration ``agent_run_account_switch`` widens the kind CHECK and adds
``switch_box``, ``switch_from``, ``switch_to`` and ``switch_test`` to
``pm_agent_runs``. ``GET /agent-machines`` (``list_agent_machines``) gives
each machine ``last_switch``: the newest record of the same organization and
member whose box equals the label of the machine after trim and lower case.

The database classes run on a REAL Postgres, through the real routers, under
the non-privileged role of the phase-4 rehearsal (R8). The structural fence is
``test_agent_label_fence.py`` (``TestTheSwitchRecordGrantsNothing``).

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_account_switch_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``, ``B`` is
``gateway/routes/box_health.py`` and ``M`` is the migration.

* S1. ``G`` ``switch_record``: take a full address in ``to_account``.
  ``test_switch_record_refuses_an_address_a_token_and_an_extra_field``.
* S2. ``M``: write the switch-job CHECK with ``job_kind = 'account_switch'``.
  ``test_a_switch_field_on_another_kind_is_refused_by_the_check``.
* S3. ``B`` ``_MACHINES_SQL``: drop the member from the join.
  ``test_last_switch_shows_only_on_the_same_member_and_label``.
* S4. ``G`` ``_MOVE_JOB_SQL``: drop the four switch assignments.
  ``test_an_open_switch_job_takes_the_record_when_it_ends``.
"""

from __future__ import annotations

import contextlib
import re
import secrets
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _Client, _rows
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_REPO = Path(__file__).resolve().parents[2]
_MARK = "ADD COLUMN IF NOT EXISTS switch_box TEXT NULL"

ALICE = "fleet9-alice@switch.test"   # the orchestrator's member, org A
BOB = "fleet9-bob@switch.test"       # another member of org A
OTHER = "fleet9-other@switch.test"   # a member of org B

FROM = "a***@example.com"
TO = "b***@example.com"
_SWITCH_COLUMNS = ("switch_box", "switch_from", "switch_to", "switch_test")
#: FLEET-9c (task 5160). The one index that names a switch column, as
#: Postgres gives it back. ``test_agent_label_fence.py`` holds the exemption.
_SWITCH_INDEX_DEF = (
    "CREATE INDEX pm_agent_runs_switch_box ON public.pm_agent_runs USING btree"
    " (organization_id, member_email, lower(btrim(switch_box)),"
    " ended_at DESC NULLS LAST, id DESC) WHERE (switch_box IS NOT NULL)")


def _migration() -> Path:
    """Found by CONTENT, never by number (R1)."""
    found = [p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
             if _MARK in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def _app(users: dict[str, Any]) -> Any:
    """The real ``/projects`` router and the real machine read. The caller is
    the principal that the test header names, and the override binds the
    tenant from it. The tenant never comes from the request."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes import box_health
    from gateway.routes import projects as projects_package

    async def _caller(request: Request) -> Any:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(projects_package.router)
    app.include_router(box_health.machines_router)
    app.dependency_overrides[get_current_user] = _caller
    return app


@contextlib.asynccontextmanager
async def _session(p: Any):
    from acb_common.db import clear_tenant, release_tenant

    users: dict[str, Any] = {}
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(users)),
                              base_url="http://projects.test") as client,
        ):
            yield _Client(client, users)
    finally:
        release_tenant(scope)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Switch")
        _member_row(c, org, BOB, "Bob Switch")
        _member_row(c, org_b, OTHER, "Other Switch")
    ns.conn_alice = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.conn_alice_box = _connection(promoted, org, ALICE, CLIENT_ID, "Box")
    ns.conn_alice_box_2 = _connection(promoted, org, ALICE, CLIENT_ID, "Box")
    ns.conn_bob_box = _connection(promoted, org, BOB, CLIENT_ID, "Box")
    ns.conn_other = _connection(promoted, org_b, OTHER, CLIENT_ID, "Claude Code")
    ns.conn_other_box = _connection(promoted, org_b, OTHER, CLIENT_ID, "Box")
    ns.alice = _agent(ALICE, org, ns.conn_alice, R8_VIA)
    ns.other = _agent(OTHER, org_b, ns.conn_other, R8_VIA)
    ns.alice_person = _person(ALICE, org, sees_all=False)
    ns.bob_person = _person(BOB, org, sees_all=False)
    ns.org_reader = _person(ALICE, org)
    ns.other_person = _person(OTHER, org_b)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The job writes are dark behind ``AGENT_MAP_ORGS`` (SW-116), and the
    machine read behind ``AGENT_BOX_HEALTH_ORGS`` (SW-77b). Each test runs
    with both flags on for every org."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_map_orgs", "*")
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
        c.execute(text("DELETE FROM agent_box_health"))
    return world


_numbers = iter(range(190_000, 200_000))


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _claim(call: Any, w: Any, user: Any, org: str | None = None,
                 owner: str = ALICE) -> str:
    task = _seed_task(w.p, org or w.org, owner, n=next(_numbers))
    answer = await call(user, "POST", f"/projects/tasks/{task}/claim", None)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["agent_run_id"])


async def _report(call: Any, user: Any, parent: str, job_id: str, state: str, *,
                  kind: str = "account_switch", name: str = "switch box-1",
                  **extra: Any) -> Any:
    body = {"job_id": job_id, "kind": kind, "name": name, "state": state, **extra}
    return await call(user, "POST", f"/projects/agent-runs/{parent}/jobs", body)


def _record(box: str = "box-1", source: str | None = FROM, target: str = TO,
            test: str = "passed") -> dict[str, Any]:
    out = {"box": box, "to_account": target, "test": test}
    if source is not None:
        out["from_account"] = source
    return out


def _jobs(w: Any, parent: str) -> list[Any]:
    return _rows(w.p, "SELECT idempotency_key, status, job_kind, switch_box, switch_from,"
                      " switch_to, switch_test, ended_at, organization_id"
                      " FROM pm_agent_runs WHERE parent_run_id = CAST(:parent AS uuid)"
                      " ORDER BY created_at, id", parent=parent)


def _stored(row: Any) -> tuple[Any, ...]:
    return (row.switch_box, row.switch_from, row.switch_to, row.switch_test)


_NONE = (None, None, None, None)


def _box(w: Any, org: str, connection: str, member: str, label: str | None) -> None:
    """One row of the machine record, written by the admin with its org."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
            " sessions, quota_state, host_label) VALUES (CAST(:o AS uuid),"
            " CAST(:c AS uuid), :m, 1, 'ok', :label)"),
            {"o": org, "c": connection, "m": member, "label": label})


def _machines(answer: httpx.Response) -> dict[str, Any]:
    assert answer.status_code == 200, answer.text
    return {m["connection_id"]: m.get("last_switch") for m in answer.json()["machines"]}


def _snapshot(w: Any) -> dict[str, Any]:
    """Each table that a switch could move, other than its own child row."""
    return {
        "tasks": _rows(w.p, "SELECT id, status_id, updated_at FROM pm_tasks"
                            " ORDER BY id"),
        "boxes": _rows(w.p, "SELECT * FROM agent_box_health ORDER BY connection_id"),
        "activities": _rows(w.p, "SELECT count(*) FROM pm_agent_run_activities"),
        "notifications": _rows(w.p, "SELECT count(*) FROM pm_notifications"),
        "task_activity": _rows(w.p, "SELECT count(*) FROM pm_activities"),
        "dispatches": _rows(w.p, "SELECT count(*) FROM pm_agent_dispatches"),
        "parents": _rows(w.p, "SELECT id, status, task_id, member_email, connection_id,"
                              " session_key, ended_at FROM pm_agent_runs"
                              " WHERE kind = 'run' ORDER BY id"),
    }


@_DB_GATE
class TestTheMigration:

    def test_the_migration_widens_the_kind_check_and_adds_four_nullable_columns(self, w):
        cols = {r.column_name: (r.data_type, r.is_nullable, r.column_default) for r in _rows(
            w.p, "SELECT column_name, data_type, is_nullable, column_default"
                 " FROM information_schema.columns WHERE table_name = 'pm_agent_runs'"
                 " AND column_name LIKE 'switch\\_%'")}
        assert cols == {name: ("text", "YES", None) for name in _SWITCH_COLUMNS}
        checks = {r.conname: r.convalidated for r in _rows(
            w.p, "SELECT conname, convalidated FROM pg_constraint"
                 " WHERE conrelid = to_regclass('pm_agent_runs')"
                 " AND (conname LIKE 'pm\\_agent\\_runs\\_switch\\_%'"
                 "      OR conname LIKE 'pm\\_agent\\_runs\\_job\\_kind%')")}
        assert checks == {name: True for name in (
            "pm_agent_runs_job_kind_check_v2", "pm_agent_runs_switch_box_check",
            "pm_agent_runs_switch_from_check", "pm_agent_runs_switch_to_check",
            "pm_agent_runs_switch_test_check", "pm_agent_runs_switch_all_or_none",
            "pm_agent_runs_switch_on_switch_job")}
        # No index names the kind or a column of the record. One exemption:
        # the FLEET-9c index of the machine read (task 5160), with this exact
        # definition. Its R8 half is test_agent_switch_index_r8.py.
        indexes = _rows(w.p, "SELECT indexdef FROM pg_indexes"
                             " WHERE tablename = 'pm_agent_runs'")
        assert not [r.indexdef for r in indexes
                    if re.search(r"job_kind|switch_", r.indexdef)
                    and r.indexdef != _SWITCH_INDEX_DEF], indexes

    def test_a_second_apply_changes_nothing(self, w):
        sql = _migration().read_text(encoding="utf-8")
        query = ("SELECT conname, pg_get_constraintdef(oid) AS d FROM pg_constraint"
                 " WHERE conrelid = to_regclass('pm_agent_runs') ORDER BY conname")
        before = _rows(w.p, query)
        with w.p.admin_engine.connect().execution_options(
                isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql(sql.replace("%", "%%"))
        assert _rows(w.p, query) == before

    async def test_a_switch_field_on_another_kind_is_refused_by_the_check(self, w):
        """S2. The database holds each rule of the row without the route."""
        async with _session(w.p) as call:
            session = _in_session(w.alice, _key())
            parent = await _claim(call, w, session)
        [row] = _rows(w.p, "SELECT member_email, client_via FROM pm_agent_runs"
                           " WHERE id = CAST(:i AS uuid)", i=parent)
        insert = text(
            "INSERT INTO pm_agent_runs (organization_id, kind, parent_run_id,"
            " member_email, client_via, status, started_by, job_kind,"
            " switch_box, switch_from, switch_to, switch_test)"
            " VALUES (CAST(:o AS uuid), 'child', CAST(:p AS uuid), :m, :v,"
            " 'completed', :v, :j, :box, :src, :dst, :test)")
        base = {"o": w.org, "p": parent, "m": row.member_email, "v": row.client_via}
        good = {"j": "account_switch", "box": "box-1", "src": FROM, "dst": TO,
                "test": "passed"}
        with w.p.admin_engine.begin() as c:
            c.execute(insert, {**base, **good})
            c.execute(insert, {**base, **good, "src": None})
            # The old kinds still pass the widened CHECK, with no record.
            for kind in ("github_action", "ci_local", "merge_queue", "release", "review"):
                c.execute(insert, {**base, "j": kind, "box": None, "src": None,
                                   "dst": None, "test": None})
        bad = (
            {"j": "deploy"}, {"j": "ci_local"}, {"j": "review"},
            # A sub-agent: ``job_kind`` is NULL, and ``=`` would pass on it.
            {"j": None},
            {"box": ""}, {"box": "x" * 61}, {"box": "a@b"},
            {"src": "alice@example.com"}, {"dst": "alice@example.com"},
            {"dst": "sk-ant-oat01-abcdefghijklmnop"}, {"dst": "a***@example.com\n"},
            {"test": "ok"},
            {"box": None}, {"dst": None}, {"test": None},
            {"box": None, "dst": None, "test": None},
        )
        for change in bad:
            with pytest.raises(IntegrityError), w.p.admin_engine.begin() as c:
                c.execute(insert, {**base, **good, **change})


@_DB_GATE
class TestTheRecord:

    async def test_a_switch_report_writes_one_row_and_moves_nothing(self, w):
        """Acceptance 3. A switch writes one child row and nothing else: no
        task, no box record, no bell, no activity and no parent change."""
        session = _in_session(w.alice, _key())
        _box(w, w.org, w.conn_alice_box, ALICE, "box-1")
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            before = _snapshot(w)
            count = _rows(w.p, "SELECT count(*) AS n FROM pm_agent_runs")[0].n
            made = await _report(call, session, parent, "sw-1", "passed", **_record())
        assert made.status_code == 201, made.text
        assert made.json()["run"]["job_kind"] == "account_switch"
        assert _rows(w.p, "SELECT count(*) AS n FROM pm_agent_runs")[0].n == count + 1
        [row] = _jobs(w, parent)
        assert (row.status, row.job_kind, _stored(row)) == (
            "completed", "account_switch", ("box-1", FROM, TO, "passed"))
        assert row.ended_at is not None and str(row.organization_id) == w.org
        assert _snapshot(w) == before

    async def test_an_open_switch_job_takes_the_record_when_it_ends(self, w):
        """S4. A running switch job, then the final report with the record."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "sw-1", "running")
            [row] = _jobs(w, parent)
            assert _stored(row) == _NONE
            done = await _report(call, session, parent, "sw-1", "failed",
                                 **_record(source=None, test="failed"))
        assert done.status_code == 200 and done.json()["moved"] is True, done.text
        [row] = _jobs(w, parent)
        assert (row.status, _stored(row)) == ("failed", ("box-1", None, TO, "failed"))

    async def test_a_record_never_moves_onto_another_kind(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "ci", "running", kind="ci_local",
                          name="pr-check")
            [before] = _jobs(w, parent)
            answer = await _report(call, session, parent, "ci", "passed", **_record())
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"] == (
            "That job_id is a job of another kind. Report a switch under its own job_id.")
        [after] = _jobs(w, parent)
        assert after == before

    @pytest.mark.parametrize(("state", "kind", "extra", "detail"), [
        ("passed", "account_switch", {"box": "box-1"}, "box, to_account and test"),
        ("passed", "account_switch", {"to_account": TO, "test": "passed"},
         "box, to_account and test"),
        ("passed", "account_switch", {"from_account": FROM}, "box, to_account and test"),
        ("running", "account_switch", _record(), "box, to_account and test"),
        ("passed", "ci_local", _record(), "box, to_account and test"),
        ("passed", "account_switch", _record(test="failed"), "state passed needs"),
        ("passed", "account_switch", _record(test="not_run"), "state passed needs"),
        ("passed", "account_switch", _record(box="a@b"), "box must be the label"),
        ("passed", "account_switch", _record(box="x" * 61), "box must be the label"),
        ("passed", "account_switch", _record(box="box‮1"), "box must be the label"),
        ("passed", "account_switch", _record(box="box\x071"), "box must be the label"),
        ("passed", "account_switch", _record(box="   "), "box must be the label"),
        ("passed", "account_switch", _record(target="bob@example.com"),
         "from_account and to_account"),
        ("passed", "account_switch", _record(source="alice@example.com"),
         "from_account and to_account"),
        ("passed", "account_switch", _record(target="sk-ant-oat01-abcdefghijklmnop"),
         "from_account and to_account"),
        ("passed", "account_switch", _record(target="b***@example.com\n"),
         "from_account and to_account"),
    ])
    async def test_a_bad_record_is_422_and_writes_nothing(self, w, state, kind, extra,
                                                          detail):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            answer = await _report(call, session, parent, "sw-1", state, kind=kind,
                                   **extra)
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"].startswith(detail), answer.text
        assert _jobs(w, parent) == []

    async def test_an_at_in_the_name_or_an_unknown_field_is_422(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            named = await _report(call, session, parent, "sw-1", "passed",
                                  name="switch to bob@example.com", **_record())
            extra = await _report(call, session, parent, "sw-2", "passed",
                                  token="sk-ant-oat01-abc", **_record())
            column = await _report(call, session, parent, "sw-3", "passed",
                                   switch_box="box-1", **_record())
        assert named.status_code == 422
        assert named.json()["detail"] == "The name of an account switch must not hold @."
        assert extra.status_code == 422 and column.status_code == 422
        assert _jobs(w, parent) == []

    async def test_a_link_on_a_switch_is_422(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            linked = await _report(
                call, session, parent, "sw-4", "passed",
                link="https://hub.example/accounts/bob@example.com", **_record())
        assert linked.status_code == 422
        assert linked.json()["detail"] == "An account switch takes no link."
        assert _jobs(w, parent) == []


@_DB_GATE
class TestTheMachineRead:

    async def test_last_switch_shows_only_on_the_same_member_and_label(self, w):
        """Acceptance 1. S3. The record shows on Alice's machine with the label
        "box-1" after trim and lower case. It does not show on Bob's machine
        with the same label, on Alice's machine with another label, or on a
        machine of org B with the same label."""
        _box(w, w.org, w.conn_alice_box, ALICE, " BOX-1 ")
        _box(w, w.org, w.conn_alice_box_2, ALICE, "box-2")
        _box(w, w.org, w.conn_bob_box, BOB, "box-1")
        _box(w, w.org_b, w.conn_other_box, OTHER, "box-1")
        session = _in_session(w.alice, _key())
        other = _in_session(w.other, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            first = await _report(call, session, parent, "sw-1", "passed",
                                  **_record(box="box-1", source=None))
            second = await _report(call, session, parent, "sw-2", "failed",
                                   **_record(box="Box-1", source=TO, target=FROM,
                                             test="failed"))
            parent_b = await _claim(call, w, other, org=w.org_b, owner=OTHER)
            await _report(call, other, parent_b, "sw-b", "passed",
                          **_record(box="box-9"))
            mine = _machines(await call(w.alice_person, "GET", "/agent-machines", None))
            bobs = _machines(await call(w.bob_person, "GET", "/agent-machines", None))
            org = _machines(await call(w.org_reader, "GET", "/agent-machines", None))
            org_b = _machines(await call(w.other_person, "GET", "/agent-machines", None))
        assert first.status_code == 201 and second.status_code == 201, second.text
        [_, newest] = _jobs(w, parent)
        want = {"at": newest.ended_at.isoformat(), "from": TO, "to": FROM,
                "test": "failed", "state": "failed"}
        assert mine == {w.conn_alice_box: want, w.conn_alice_box_2: None}
        assert bobs == {w.conn_bob_box: None}
        assert org == {w.conn_alice_box: want, w.conn_alice_box_2: None,
                       w.conn_bob_box: None}
        assert org_b == {w.conn_other_box: None}

    async def test_a_machine_with_no_label_or_no_switch_reads_null(self, w):
        _box(w, w.org, w.conn_alice_box, ALICE, None)
        async with _session(w.p) as call:
            mine = _machines(await call(w.alice_person, "GET", "/agent-machines", None))
        assert mine == {w.conn_alice_box: None}


class TestHermetic:
    """No database: the gateway rule, the edge copy and the pins."""

    @staticmethod
    def _job(**extra: Any) -> Any:
        from gateway.routes.projects import agent_runs

        body = {"job_id": "sw-1", "kind": "account_switch", "name": "switch",
                "state": "passed", **_record(), **extra}
        return agent_runs.JobIn.model_validate(body)

    def test_switch_record_refuses_an_address_a_token_and_an_extra_field(self) -> None:
        """S1. Acceptance 2, without a database."""
        from gateway.routes.projects import agent_runs
        from pydantic import ValidationError

        assert agent_runs.switch_record(self._job()) == {
            "switch_box": "box-1", "switch_from": FROM, "switch_to": TO,
            "switch_test": "passed"}
        assert agent_runs.switch_record(self._job(box=" box-1 "))["switch_box"] == "box-1"
        refused = {
            agent_runs.SWITCH_ACCOUNT_REFUSED: (
                {"to_account": "bob@example.com"}, {"from_account": "alice@example.com"},
                {"to_account": "sk-ant-oat01-abcdefghijklmnop"},
                {"to_account": "eyJhbGciOiJIUzI1NiJ9.e30.abc"},
                {"to_account": "b***@example.com\n"}, {"to_account": "b**@example.com"},
                {"to_account": "\N{KELVIN SIGN}***@example.com"}),
            agent_runs.SWITCH_BOX_REFUSED: (
                {"box": "a@b"}, {"box": "x" * 61}, {"box": "box​1"},
                {"box": "box‮1"}, {"box": "box\n1"}, {"box": ""}),
            agent_runs.SWITCH_STATE_REFUSED: ({"test": "failed"}, {"test": "not_run"}),
            agent_runs.SWITCH_FIELDS_REFUSED: (
                {"box": None}, {"to_account": None}, {"test": None},
                {"kind": "review"}, {"state": "running"}, {"state": "queued"}),
        }
        for detail, changes in refused.items():
            for change in changes:
                with pytest.raises(HTTPException) as caught:
                    agent_runs.switch_record(self._job(**change))
                assert (caught.value.status_code, caught.value.detail) == (422, detail), change
        # Each refusal has its own text.
        texts = (agent_runs.SWITCH_FIELDS_REFUSED, agent_runs.SWITCH_BOX_REFUSED,
                 agent_runs.SWITCH_ACCOUNT_REFUSED, agent_runs.SWITCH_STATE_REFUSED,
                 agent_runs.SWITCH_NAME_REFUSED, agent_runs.SWITCH_KIND_REFUSED,
                 agent_runs.SWITCH_LINK_REFUSED)
        assert len(set(texts)) == len(texts)
        # An unknown field is a 422 of the model (extra=forbid).
        for extra in ({"token": "x"}, {"switch_box": "box-1"}, {"account": FROM}):
            with pytest.raises(ValidationError):
                self._job(**extra)
        # No record: None, so a report of before FLEET-9 still works.
        none = agent_runs.JobIn.model_validate(
            {"job_id": "a", "kind": "ci_local", "name": "ci", "state": "passed"})
        assert agent_runs.switch_record(none) is None

    def test_the_masked_check_equals_the_python_pattern(self) -> None:
        from acb_auth import agent_oauth
        from gateway.routes.projects import agent_runs

        sql = _migration().read_text(encoding="utf-8")
        anchored = f"'^{agent_oauth.BOX_ACCOUNT_MASKED_PATTERN}$'"
        assert sql.count(anchored) == 2
        assert f"switch_from ~ {anchored}" in sql and f"switch_to ~ {anchored}" in sql
        assert agent_runs.SWITCH_ACCOUNT_RE.pattern == agent_oauth.BOX_ACCOUNT_MASKED_PATTERN
        assert f"BETWEEN 1 AND {agent_oauth.BOX_HOST_LABEL_MAX}" in sql
        words = re.search(r"switch_test IN \(([^)]*)\)", sql)
        assert words is not None
        assert tuple(re.findall(r"'(\w+)'", words.group(1))) == agent_runs.SWITCH_TESTS
        assert agent_runs.SwitchTest.__args__ == agent_runs.SWITCH_TESTS
        kinds = re.search(r"job_kind IN \(([^)]*)\)", " ".join(sql.split()))
        assert kinds is not None
        assert tuple(re.findall(r"'(\w+)'", kinds.group(1))) == agent_runs.JOB_KINDS
        # The longest masked name fits the body cap.
        longest = "a***@" + "b" * 253
        assert agent_runs.SWITCH_ACCOUNT_RE.fullmatch(longest)
        assert len(longest) == agent_runs.SWITCH_ACCOUNT_MAX

    def test_the_migration_is_expand_only(self) -> None:
        body = "\n".join(line for line in _migration().read_text(encoding="utf-8").splitlines()
                         if not line.startswith("--"))
        assert "SET lock_timeout = '5s';" in body
        assert body.count("NOT VALID") == 7 and body.count("VALIDATE CONSTRAINT") == 7
        assert "BEGIN;" not in body and "COMMIT" not in body
        for word in ("INDEX", "POLICY", "DEFAULT", "UPDATE ", "DROP COLUMN"):
            assert word not in body, word
        drops = re.findall(r"DROP CONSTRAINT[^;]*;", body)
        assert drops == ["DROP CONSTRAINT IF EXISTS pm_agent_runs_job_kind_check;"]
        # The old CHECK drops only after the new one is valid.
        assert body.index("VALIDATE CONSTRAINT pm_agent_runs_job_kind_check_v2") < body.index(
            drops[0])
        for column in _SWITCH_COLUMNS:
            assert f"COMMENT ON COLUMN pm_agent_runs.{column} IS" in body, column

    def test_the_edge_maps_last_switch_and_drops_a_bad_word(self) -> None:
        """Acceptance 1 at the edge: ``list_agent_machines`` carries
        ``last_switch`` with the pinned keys, and the masked names leave as
        untrusted text."""
        from agent_edge import tools

        good = {"at": "2026-12-04T10:00:00+00:00", "from": FROM, "to": TO,
                "test": "passed", "state": "passed", "leak": "x"}
        row = tools.machine({"connection_id": None, "last_switch": good})
        assert row["last_switch"] == {
            "at": "2026-12-04T10:00:00+00:00", "from": {"untrusted_text": FROM},
            "to": {"untrusted_text": TO}, "test": "passed", "state": "passed"}
        bad = tools.machine({"last_switch": {"test": "maybe", "state": "done", "at": "x"}})
        assert bad["last_switch"] == {"at": None, "from": None, "to": None,
                                      "test": None, "state": None}
        assert tools.machine({})["last_switch"] is None
        schema = tools.LIST_AGENT_MACHINES.output_schema
        assert "last_switch" in schema["properties"]["machines"]["items"]["properties"]
        assert tools.SWITCH_TESTS == ("passed", "failed", "not_run")
