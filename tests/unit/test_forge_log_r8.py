"""SRV-5a (task 7391): the work log of an agent session on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §23.5 and §23.6 (Done when). The
hermetic half is ``test_foreman_log_wire.py``.

Each call goes to the REAL gateway app, and one also through the REAL edge app.
The rows live in a private promoted catalog with two organizations, and the app
runs as a role with no BYPASSRLS. The helpers are those of
``test_foreman_sync_r8.py``.

Without the database every test SKIPS, and the run reads green. A skip is not a
pass.

**The mutations (R7).** ``L`` is ``routes/foreman_log.py``.

* M1. ``L`` ``_OWN_ORDERS_SQL`` drops the seat or the member.
  ``test_an_order_of_another_machine_stores_nothing``. It drops
  ``taken_by_instance``. ``test_an_order_that_nobody_took_stores_nothing``. It
  compares the instance. ``test_the_log_goes_on_after_a_restart_of_foreman``.
* M2. ``L`` :func:`foreman_log` drops the read of the setting.
  ``test_with_a_switch_off_nothing_is_stored``.
* M3. ``L`` ``_INSERT_SQL`` drops ``ON CONFLICT``.
  ``test_the_same_batch_twice_is_one_row``.
* M4. ``L`` :func:`_masked` keeps ``line.said``.
  ``test_each_form_of_a_key_arrives_masked``.
* M5. ``L`` :func:`read_agent_run_log` drops ``_load_visible_run``.
  ``TestTheRead``.
* M6. ``L`` ``_READ_SQL`` drops the days. ``test_a_shorter_time_works_at_once``.
* M7. ``L`` ``_TRIM_SQL`` keeps the oldest rows. ``test_the_newest_rows_stay``.
* M8. ``L`` :func:`foreman_log` lets the error of the driver go up.
  ``test_a_failed_write_repeats_no_text``.
* M9. ``L`` ``works`` drops ``worker_enabled``.
  ``test_with_no_delete_nothing_is_stored_and_an_admin_reads_why``.
* M10. ``L`` ``_SETTING_SHARE_SQL`` drops ``FOR SHARE``.
  ``test_no_text_is_stored_after_the_answer_of_off``.
* M11. ``L`` :func:`store_batches` drops the check of the days.
  ``test_a_batch_older_than_the_days_goes_in_silence``.
* M12. ``L`` :func:`store_batches` puts an old batch in ``gone``. The same test.
* M13. ``L`` ``_READ_SQL`` drops ``s.run_id`` or ``a.run_id``.
  ``test_a_read_never_shows_another_run``.
* M14. ``L`` ``read_router`` drops the feature.
  ``test_a_member_without_projects_is_refused``.
* M15. ``L`` :func:`_held` returns the time of the machine, or the check of the
  days reads that time. ``test_the_clock_of_a_machine_counts_for_nothing``.
* M16. ``routes/admin/agent_work_log.py`` asks for ``require_admin_user`` only.
  ``test_an_admin_with_no_right_on_access_is_refused``. It drops ``is_person``.
  ``test_a_caller_that_is_no_person_changes_nothing``.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from acb_common.db import tenant_session
from agent_edge import app as edge_app_module
from gateway import agent_log_prune
from gateway.routes import foreman_log
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit import test_mcp_edge_writes as w
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_box_health_r8 import (  # noqa: F401 (two are fixtures)
    DOMAIN,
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
from tests.unit.test_foreman_sync_r8 import (  # noqa: F401 (one is a fixture)
    ONE,
    SYNC,
    TWO,
    _body,
    _project,
    _sql,
    fw,
    order,
    person,
    sync,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_DB_GATE = w._DB_GATE
_APP_ROLE = "acb_app_forgelog"
_APP_PW = "forgelog_scratch_pw"
LOG = agent_oauth.FOREMAN_LOG_ROUTE
SETTING = "/admin/agent-work-log"
#: An admin of the organization with no right on a project.
ADMIN = f"admin-only@{DOMAIN}"
#: An admin who may look at the members, and may not change the access.
LOOKS = f"looks-only@{DOMAIN}"
#: A member with a right on the project and no Projects app.
NO_APP = f"no-app@{DOMAIN}"
MARK = "mark7391"


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog with two tenants. ``live_app`` uses it."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_forgelog"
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
    orgs = [str(uuid.uuid4()) for _ in range(2)]
    with eng.begin() as c:
        for oid in orgs:
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"),
                      {"id": oid, "s": f"forgelog-{uuid.uuid4().hex[:12]}"})
    a, b = (w._Seeder(eng, oid) for oid in orgs)
    a.member(OWNER_A, ["feature:projects"])
    a.member(MEMBER_A2, ["feature:projects"])
    a.member(ADMIN, ["feature:projects", "admin:members:read", "admin:access:manage"])
    a.member(LOOKS, ["feature:projects", "admin:members:read"])
    a.member(NO_APP, ["feature:email"])
    b.member(MEMBER_B, ["feature:projects"])
    ws = SimpleNamespace(admin=eng, org_a=orgs[0], org_b=orgs[1], c={}, tok={}, org={}, a=a, b=b)
    runner, write = (RUNNER,), ("projects:read", "projects:write")
    for name, seeder, member, scopes, box in (
            ("seat_a", a, OWNER_A, runner, "vj-pc"),
            ("seat_a_two", a, OWNER_A, runner, "vj-laptop"),
            ("seat_a2", a, MEMBER_A2, runner, "a2-pc"),
            ("seat_b", b, MEMBER_B, runner, "b-pc"),
            # `live` warms the app up with this one. It holds no box:runner.
            ("box_a_projects", a, OWNER_A, write, "agents-of-vj-pc"),
            ("oauth_a", a, OWNER_A, write, None)):
        ws.c[name], ws.tok[name] = _connection(seeder, member, scopes, box=box)
        ws.org[name] = seeder.org
    ws.project, ws.lane = _project(a, OWNER_A, "Forge")
    ws.hidden, ws.hidden_lane = _project(a, OWNER_A, "Private")
    ws.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield ws

    eng.dispose()
    w._drop_database(admin_url, dedicated)


def switch(ws: Any, on: bool = True, days: int = 30, org: str | None = None) -> None:
    _sql(ws, "INSERT INTO org_settings (organization_id, key, value) VALUES"
             " (CAST(:o AS uuid), 'agent_work_log', CAST(:v AS jsonb))"
             " ON CONFLICT (organization_id, key) DO UPDATE SET value = EXCLUDED.value",
         o=org or ws.org_a, v=json.dumps({"on": on, "days": days}))


@pytest.fixture
async def lg(fw, monkeypatch):  # noqa: F811 (a fixture)
    """The Forge with the flag and the switch of both organizations on, and
    with no log."""
    monkeypatch.setattr(get_settings(), "forge_log_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "job_queue", True)
    _sql(fw, "DELETE FROM pm_agent_run_log")
    for org in (fw.org_a, fw.org_b):
        switch(fw, org=org)
    return fw


async def taken(ws: Any, *, hidden: bool = False) -> dict[str, Any]:
    """A start order that the machine ``seat_a`` took, as instance ONE."""
    folders = [{"label": "Metorite", "project_id": ws.project},
               {"label": "Private", "project_id": ws.hidden}]
    await sync(ws, folders=folders)
    made = await order(ws, hidden=hidden)
    out = await sync(ws, folders=folders)
    assert made["id"] in [o["start_id"] for o in out["start"]]
    return made


def said(words: str = "I read the task.", at: str = "2026-12-31T05:00:00Z") -> dict[str, Any]:
    return {"at": at, "said": words}


def step(k: str = "change", n: int = 3, failed: int = 0) -> dict[str, Any]:
    return {"at": "2099-01-01T00:00:00Z", "k": k, "n": n, "failed": failed}


def batch(made: dict[str, Any], seq: int = 0, *lines: dict[str, Any]) -> dict[str, Any]:
    return {"start_id": made["id"], "seq": seq, "lines": list(lines or (said(), step()))}


async def send(ws: Any, *batches: dict[str, Any], seat: str = "seat_a",
               instance: str = ONE) -> httpx.Response:
    return await _signed(ws, seat, "POST", LOG, {"instance": instance, "batches": list(batches)})


async def stored(ws: Any, *batches: dict[str, Any], **kw: Any) -> dict[str, Any]:
    r = await send(ws, *batches, **kw)
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"on", "wait_s", "gone"}
    return r.json()


def rows(ws: Any) -> list[Any]:
    with ws.admin.connect() as c:
        return list(c.execute(text("SELECT * FROM pm_agent_run_log ORDER BY start_id, seq")))


def one(ws: Any, sql: str, **params: Any) -> Any:
    with ws.admin.connect() as c:
        return c.execute(text(sql), params).one()


async def read(ws: Any, made: dict[str, Any], email: str = OWNER_A,
               query: str = "") -> httpx.Response:
    return await person(ws, "GET", f"/projects/agent-runs/{made['run_id']}/log{query}",
                        email=email)


async def shown(ws: Any, made: dict[str, Any], query: str = "") -> dict[str, Any]:
    r = await read(ws, made, query=query)
    assert r.status_code == 200, r.text
    return r.json()


@_DB_GATE
class TestTheTable:

    def test_the_table_forces_row_security_for_the_app_role(self, world) -> None:
        got = one(world, "SELECT c.relrowsecurity AS on_, c.relforcerowsecurity AS forced"
                         " FROM pg_class c WHERE c.oid = to_regclass('pm_agent_run_log')")
        assert got.on_ and got.forced
        role = one(world, "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r",
                   r=_APP_ROLE)
        assert not role.rolsuper and not role.rolbypassrls

    async def test_two_organizations_never_meet(self, lg) -> None:
        """The app role itself, with no route between."""
        made = await taken(lg)
        await stored(lg, batch(made))

        async def seen(org: str) -> int:
            async with tenant_session(org) as db:
                return (await db.execute(text("SELECT count(*) FROM pm_agent_run_log"))).scalar()

        async def plant() -> None:
            async with tenant_session(lg.org_b) as db:
                await db.execute(text("INSERT INTO pm_agent_run_log (start_id, seq, lines)"
                                      " VALUES (CAST(:s AS uuid), 7, '[]')"), {"s": made["id"]})
        assert await _in_scope(lg, lambda: seen(lg.org_a)) == 1
        assert await _in_scope(lg, lambda: seen(lg.org_b)) == 0
        with pytest.raises(DBAPIError):
            await _in_scope(lg, plant)
        assert len(rows(lg)) == 1


@_DB_GATE
class TestTheDoor:

    async def test_a_batch_is_stored_for_its_order(self, lg) -> None:
        made = await taken(lg)
        assert await stored(lg, batch(made)) == {"on": True, "wait_s": 60, "gone": []}
        row, = rows(lg)
        assert str(row.organization_id) == lg.org_a and str(row.start_id) == made["id"]
        first, second = row.lines
        assert first["said"] == "I read the task." and set(first) == {"at", "said"}
        assert {**second, "at": None} == {"at": None, "k": "change", "n": 3, "failed": 0}
        # The old time moves up to the order, and the late one down to now.
        made_at = one(lg, "SELECT made_at, now() AS n FROM pm_agent_run_starts"
                          " WHERE id = CAST(:s AS uuid)", s=made["id"])
        assert foreman_log.datetime.fromisoformat(second["at"]) <= made_at.n
        assert foreman_log.datetime.fromisoformat(first["at"]) <= made_at.n

    async def test_the_same_batch_twice_is_one_row(self, lg) -> None:
        made = await taken(lg)
        await stored(lg, batch(made))
        before = rows(lg)
        assert (await stored(lg, batch(made)))["gone"] == []
        assert (await stored(lg, batch(made, 0, said("Another text"))))["gone"] == []
        assert (await stored(lg, batch(made, 1), batch(made, 1)))["gone"] == []
        assert rows(lg)[0] == before[0] and [r.seq for r in rows(lg)] == [0, 1]

    async def test_an_order_of_another_machine_stores_nothing(self, lg) -> None:
        made = await taken(lg)
        other = {"id": str(uuid.uuid4())}
        for kw in ({"seat": "seat_a_two"}, {"seat": "seat_a2"}, {"seat": "seat_b"},
                   {"seat": "seat_a_two", "instance": TWO}):
            out = await stored(lg, batch(made), batch(made, 1), **kw)
            assert out["gone"] == [made["id"]], kw
        # The seat matches, and the member of the order is another one.
        _sql(lg, "UPDATE pm_agent_run_starts SET member_email = :m WHERE id = CAST(:s AS uuid)",
             m=MEMBER_A2, s=made["id"])
        assert (await stored(lg, batch(made)))["gone"] == [made["id"]]
        assert rows(lg) == []
        _sql(lg, "UPDATE pm_agent_run_starts SET member_email = :m WHERE id = CAST(:s AS uuid)",
             m=OWNER_A, s=made["id"])
        assert (await stored(lg, batch(other), batch(made)))["gone"] == [other["id"]]
        assert len(rows(lg)) == 1

    async def test_the_log_goes_on_after_a_restart_of_foreman(self, lg) -> None:
        made = await taken(lg)
        assert (await stored(lg, batch(made)))["gone"] == []
        # A restart makes a new instance, and the order keeps the old one.
        assert (await stored(lg, batch(made, 1), instance=TWO))["gone"] == []
        kept = one(lg, "SELECT taken_by_instance AS i FROM pm_agent_run_starts"
                       " WHERE id = CAST(:s AS uuid)", s=made["id"])
        assert kept.i == ONE and [r.seq for r in rows(lg)] == [0, 1]
        assert (await send(lg, batch(made, 2), instance="x")).status_code == 422
        assert len(rows(lg)) == 2

    async def test_an_order_that_nobody_took_stores_nothing(self, lg) -> None:
        await sync(lg)
        made = await order(lg)
        assert (await stored(lg, batch(made)))["gone"] == [made["id"]] and rows(lg) == []

    async def test_who_may_call(self, lg) -> None:
        made = await taken(lg)
        for seat in ("box_a_projects", "oauth_a"):
            r = await send(lg, batch(made), seat=seat)
            assert (r.status_code, r.json()["detail"]) == (403, "box_only"), seat
        r = await person(lg, "POST", LOG, {"instance": ONE, "batches": [batch(made)]})
        assert (r.status_code, r.json()["detail"]) == (403, "box_only") and rows(lg) == []

    async def test_with_a_switch_off_nothing_is_stored(self, lg, monkeypatch) -> None:
        made = await taken(lg)
        await stored(lg, batch(made))
        off = {"on": False, "wait_s": 900, "gone": []}
        switch(lg, on=False)
        assert await stored(lg, batch(made, 1)) == off
        assert await shown(lg, made) == {"on": False, "rows": [], "next": None, "more": False, "tool": None}
        _sql(lg, "DELETE FROM org_settings WHERE key = 'agent_work_log'")
        assert await stored(lg, batch(made, 1)) == off, "the default is off"
        switch(lg)
        monkeypatch.setattr(get_settings(), "forge_log_orgs", lg.org_b)
        assert (await send(lg, batch(made, 1))).status_code == 404
        assert (await read(lg, made)).status_code == 404
        assert (await person(lg, "GET", SETTING, email=ADMIN)).status_code == 404
        assert [r.seq for r in rows(lg)] == [0]

    async def test_with_no_delete_nothing_is_stored_and_an_admin_reads_why(
        self, lg, monkeypatch,
    ) -> None:
        """The worker holds the daily delete. While it is off, the log is off."""
        made = await taken(lg)
        await stored(lg, batch(made))
        monkeypatch.setattr(get_settings(), "job_queue", False)
        assert await stored(lg, batch(made, 1)) == {"on": False, "wait_s": 900, "gone": []}
        assert await shown(lg, made) == {"on": False, "rows": [], "next": None, "more": False, "tool": None}
        assert [r.seq for r in rows(lg)] == [0]
        out = (await person(lg, "GET", SETTING, email=ADMIN)).json()
        assert (out["on"], out["works"]) == (True, False) and "daily job" in out["why"]
        r = await person(lg, "PUT", SETTING, {"on": True, "days": 7}, email=ADMIN)
        assert r.status_code == 409 and r.json()["detail"] == out["why"]
        r = await person(lg, "PUT", SETTING, {"on": False, "days": 7}, email=ADMIN)
        assert r.status_code == 200 and not r.json()["on"], "Off always works"

    async def test_no_text_is_stored_after_the_answer_of_off(self, lg, monkeypatch) -> None:
        """Two sessions. The door has read On. An admin turns the log off, and
        the answer comes only after the door commits."""
        made = await taken(lg)
        real, seen = foreman_log.store_batches, []

        async def slow(db: Any, batches: Any, **kw: Any) -> list[str]:
            put = asyncio.create_task(
                person(lg, "PUT", SETTING, {"on": False, "days": 30}, email=ADMIN))
            done, _ = await asyncio.wait({put}, timeout=2)
            seen.append((put, bool(done)))
            return await real(db, batches, **kw)
        monkeypatch.setattr(foreman_log, "store_batches", slow)
        await stored(lg, batch(made))
        (put, early), = seen
        assert not early, "the admin got the answer of Off before the text was stored"
        assert (await asyncio.wait_for(put, 20)).status_code == 200 and len(rows(lg)) == 1
        # The other order: the admin holds the row, and the door waits for the end.
        switch(lg)
        with lg.admin.begin() as c:
            c.execute(text("UPDATE org_settings SET value = CAST(:v AS jsonb)"
                           " WHERE key = 'agent_work_log' AND organization_id = CAST(:o AS uuid)"),
                      {"v": json.dumps({"on": False, "days": 30}), "o": lg.org_a})
            call = asyncio.create_task(stored(lg, batch(made, 1)))
            done, _ = await asyncio.wait({call}, timeout=2)
            assert not done
        assert not (await asyncio.wait_for(call, 20))["on"] and len(rows(lg)) == 1

    async def test_a_batch_older_than_the_days_goes_in_silence(self, lg) -> None:
        """The newest line counts. ``gone`` ends the log of an order on the
        machine, so it never names an order of this machine. A laptop can sleep
        longer than the days, and its job goes on."""
        def day(days: int) -> str:
            return (datetime.now(UTC) - timedelta(days=days)).isoformat()
        made = await taken(lg)
        _sql(lg, "UPDATE pm_agent_run_starts SET made_at = now() - interval '9 days'"
                 " WHERE id = CAST(:s AS uuid)", s=made["id"])
        switch(lg, days=7)
        old = said(at=day(8))
        # A clock that is years behind gives no way past the days.
        for late in (old, said(at="2001-01-01T00:00:00Z")):
            assert await stored(lg, batch(made, 0, late)) == {
                "on": True, "wait_s": 60, "gone": []}
        assert rows(lg) == []
        other = {"id": str(uuid.uuid4())}
        out = await stored(lg, batch(made, 1, old), batch(other, 0, old),
                           batch(made, 2, old, said(at=day(6))))
        assert out["gone"] == [other["id"]] and [r.seq for r in rows(lg)] == [2]

    async def test_the_clock_of_a_machine_counts_for_nothing(self, lg) -> None:
        """Each time is held between the order and now, in the table and in the
        read. The check of the days reads the held time. So a clock that is
        years behind loses no text of a new order."""
        made = await taken(lg)
        _sql(lg, "UPDATE pm_agent_run_starts SET made_at = now() - interval '1 hour'"
                 " WHERE id = CAST(:s AS uuid)", s=made["id"])
        late, old = "2099-01-01T00:00:00Z", "2001-01-01T00:00:00Z"
        await stored(lg, batch(made, 0, said(at=late), step()), batch(made, 1, said(at=old)))
        order_at = one(lg, "SELECT made_at FROM pm_agent_run_starts"
                           " WHERE id = CAST(:s AS uuid)", s=made["id"]).made_at
        first, second = (await shown(lg, made))["rows"]
        when = datetime.fromisoformat
        assert [when(line["at"]) for line in first["lines"]] == [when(first["created_at"])] * 2
        assert [when(line["at"]) for line in second["lines"]] == [order_at]

    async def test_one_insert_and_one_trim_for_a_call(self, lg, monkeypatch) -> None:
        """The first read holds no lock. The mask runs only while the log is on,
        and before the transaction of the write opens."""
        made, other = await taken(lg), await taken(lg)
        calls: list[str] = []
        mask, session = foreman_log.mask_batches, foreman_log._tenant_session
        monkeypatch.setattr(foreman_log, "mask_batches",
                            lambda b: calls.append("mask") or mask(b))
        monkeypatch.setattr(foreman_log, "_tenant_session",
                            lambda *a, **k: calls.append("open") or session(*a, **k))
        sent: list[str] = []

        def watch(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
            if "pm_agent_run_log" in statement:
                sent.append(statement.split()[0])
        event.listen(Engine, "before_cursor_execute", watch)
        try:
            await stored(lg, *[batch(m, i) for m in (made, other) for i in range(5)])
        finally:
            event.remove(Engine, "before_cursor_execute", watch)
        assert calls == ["open", "mask", "open"] and sent == ["INSERT", "DELETE"]
        assert len(rows(lg)) == 10
        for off in (switch, lambda ws, on: monkeypatch.setattr(get_settings(), "job_queue", on)):
            switch(lg)
            off(lg, on=False)
            calls.clear()
            assert not (await stored(lg, batch(made, 9)))["on"] and calls == ["open"]

    async def test_no_batch_asks_for_the_switch_only(self, lg) -> None:
        assert await stored(lg) == {"on": True, "wait_s": 60, "gone": []} and rows(lg) == []

    async def test_the_run_row_does_not_change_and_is_never_locked(self, lg) -> None:
        """The admin holds the run row and the order row of the sync. The log
        still commits, and the run is byte for byte as before."""
        made = await taken(lg)
        run = "SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"
        before = one(lg, run, r=made["run_id"])
        with lg.admin.begin() as c:
            c.execute(text(f"{run} FOR UPDATE"), {"r": made["run_id"]})
            c.execute(text("SELECT 1 FROM pm_agent_run_starts WHERE id = CAST(:s AS uuid)"
                           " FOR NO KEY UPDATE"), {"s": made["id"]})
            await asyncio.wait_for(stored(lg, batch(made)), 20)
        assert len(rows(lg)) == 1 and one(lg, run, r=made["run_id"]) == before

    async def test_the_newest_rows_stay(self, lg) -> None:
        made = await taken(lg)
        keep = foreman_log.ROWS_PER_START
        _sql(lg, "INSERT INTO pm_agent_run_log (organization_id, start_id, seq, lines)"
                 " SELECT CAST(:o AS uuid), CAST(:s AS uuid), g, '[]'"
                 " FROM generate_series(0, 59) g", o=lg.org_a, s=made["id"])
        await stored(lg, batch(made, 60), batch(made, 61))
        assert keep == 60 and [r.seq for r in rows(lg)] == list(range(2, 62))

    async def test_the_log_and_the_sync_share_one_budget(self, lg, monkeypatch) -> None:
        made = await taken(lg)  # two syncs
        monkeypatch.setattr(get_settings(), "agent_write_cap", 4)
        await stored(lg, batch(made))
        await sync(lg)
        r = await send(lg, batch(made, 1))
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
        assert (await _signed(lg, "seat_a", "POST", SYNC, _body(lg))).status_code == 429
        assert [r.seq for r in rows(lg)] == [0]

    async def test_the_edge_door_reaches_the_table(self, lg) -> None:
        made = await taken(lg)

        async def go() -> httpx.Response:
            async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                    base_url="http://edge.test") as client:
                return await client.post(
                    LOG, content=json.dumps({"instance": ONE, "batches": [batch(made)]}),
                    headers={"authorization": f"Bearer {lg.tok['seat_a']}",
                             "content-type": "application/json"})
        r = await _in_scope(lg, go)
        assert (r.status_code, r.json()) == (200, {"on": True, "wait_s": 60, "gone": []})
        assert len(rows(lg)) == 1


def _keys() -> dict[str, str]:
    """One sample of each form. ⚠️ Each is built from parts, so no scanner of
    a push reads a key here. None of them is real."""
    x, h = "A1b2C3d4" * 5, "0f1e2d3c" * 4
    return {
        "sk": "s" + "k-" + x, "stripe": "r" + "k_live_" + x, "groq": "g" + "sk_" + x,
        "github": "gh" + "p_" + x, "github fine": "github" + "_pat_" + x,
        "slack": "xo" + "xb-" + x, "console": "cc" + "_live_" + x, "sandbox": "ms" + "bx_" + x,
        "aws": "AK" + "IA" + "A1B2C3D4E5F6G7H8", "google": "AI" + "za" + x[:35],
        "jwt": "ey" + "J" + x + "." + x + "." + x, "zoho": "10" + "00." + h + "." + h,
        "password": "DB_PASS" + "WORD=" + x, "bearer": "Bea" + "rer " + x,
        "pem": "-----BEGIN PRIV" + "ATE KEY-----\n" + x + "\n-----END PRIV" + "ATE KEY-----",
        "link": "https://user:" + x + "@db.example.com/x", "path": "/home/vj/" + x,
        "windows": "C:\\Users\\vj\\" + x, "address": x + "@example.com",
    }


@_DB_GATE
class TestTheMask:

    async def test_each_form_of_a_key_arrives_masked(self, lg) -> None:
        made = await taken(lg)
        keys = _keys()
        lines = [said(f"{name}: before {key} after") for name, key in keys.items()]
        await stored(lg, batch(made, 0, *lines[:10]), batch(made, 1, *lines[10:]))
        words = [line["said"] for r in rows(lg) for line in r.lines]
        assert len(words) == len(keys)
        for name, text_ in zip(keys, words, strict=True):
            for secret in ("A1b2", "A1B2", "0f1e2d3c", "PRIVATE", "example.com"):
                assert secret not in text_, name
            assert "removed>" in text_ and "before" in text_, name

    async def test_a_character_that_json_refuses_does_not_stop_the_log(self, lg) -> None:
        """Postgres refuses a NUL in JSONB. The machine would send the batch for
        ever, so the text loses the character."""
        made = await taken(lg)
        await stored(lg, batch(made, 0, said("a\x00b\u200bc\nd"), said("\x00\u200b")))
        row, = rows(lg)
        assert [line["said"] for line in row.lines] == ["abc d"]

    async def test_a_refused_body_repeats_no_text(self, lg) -> None:
        made = await taken(lg)
        for bad in (batch(made, 0, {**said(MARK), "path": MARK}), batch(made, 0, step(k=MARK)),
                    {**batch(made), MARK: 1}, batch({"id": MARK})):
            r = await send(lg, bad)
            assert r.status_code == 422 and MARK not in r.text
        assert rows(lg) == []

    async def test_a_failed_write_repeats_no_text(self, lg, monkeypatch, caplog) -> None:
        """The message of the driver holds the parameters of the statement."""
        made = await taken(lg)
        monkeypatch.setattr(foreman_log, "_INSERT_SQL",
                            foreman_log._INSERT_SQL.replace("(start_id, seq, lines)",
                                                            "(start_id, seq, no_such_column)"))
        with structlog.testing.capture_logs() as logs:
            r = await send(lg, batch(made, 0, said(MARK)))
        assert r.status_code == 503 and r.headers["retry-after"] == "3"
        assert "foreman_log.store_failed" in {line["event"] for line in logs}
        assert MARK not in r.text + json.dumps(logs, default=str) + caplog.text
        assert rows(lg) == []


@_DB_GATE
class TestTheRead:

    async def test_a_person_who_can_open_the_task_reads_the_log(self, lg) -> None:
        made = await taken(lg)
        await stored(lg, batch(made), batch(made, 2, said("Done.")))
        out = await shown(lg, made)
        assert set(out) == {"on", "rows", "next", "more", "tool"} and out["on"] and not out["more"]
        assert [(r["start_id"], r["seq"]) for r in out["rows"]] == [
            (made["id"], 0), (made["id"], 2)]
        assert set(out["rows"][0]) == {"start_id", "seq", "created_at", "lines"}
        assert out["rows"][1]["lines"][0]["said"] == "Done."
        # The next read brings the new rows only.
        assert (await shown(lg, made, f"?after={out['next']}"))["rows"] == []
        await stored(lg, batch(made, 3))
        more = await shown(lg, made, f"?after={out['next']}")
        assert [r["seq"] for r in more["rows"]] == [3]
        assert (await read(lg, made, query="?after=x")).status_code == 422

    async def test_the_read_names_the_coding_tool_of_the_newest_start(self, lg) -> None:
        """Only a word of the closed list leaves, also with no line in the log.
        Mutations caught: the stored key as it is, the tool of the log rows (a
        tool with no steps has none), and the tool of an older order."""
        made = await taken(lg)
        name = "UPDATE pm_agent_run_starts SET agent = :a WHERE id = CAST(:s AS uuid)"
        for stored_key, word in (
                ("codex", "codex"), ("claude", "claude"), ("custom:secret-name", "custom"),
                ("strange", None), (None, None)):
            _sql(lg, name, a=stored_key, s=made["id"])
            out = await shown(lg, made)
            assert out["tool"] == word and out["rows"] == [], stored_key
        # A newer order of the same run, which no machine took yet.
        _sql(lg, name, a="codex", s=made["id"])
        _sql(lg, "UPDATE pm_agent_run_starts SET state = 'ended' WHERE id = CAST(:s AS uuid)",
             s=made["id"])
        _sql(lg, "INSERT INTO pm_agent_run_starts SELECT (jsonb_populate_record("
                 "NULL::pm_agent_run_starts, to_jsonb(s) || jsonb_build_object("
                 "'id', gen_random_uuid(), 'made_at', now() + interval '1 second',"
                 " 'agent', NULL, 'state', 'waiting'))).*"
                 " FROM pm_agent_run_starts s WHERE s.id = CAST(:s AS uuid)", s=made["id"])
        assert (await shown(lg, made))["tool"] is None

    async def test_a_read_never_shows_another_run(self, lg) -> None:
        """Two runs of one organization, and one is private. The place in
        ``after`` must be of the run too, and a strange one gives no row."""
        _sql(lg, "INSERT INTO pm_project_grants (project_id, subject, created_by,"
                 " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))"
                 " ON CONFLICT DO NOTHING", p=lg.project, s=MEMBER_A2, o=lg.org_a)
        private, open_ = await taken(lg, hidden=True), await taken(lg)
        assert private["run_id"] != open_["run_id"]
        await stored(lg, batch(private, 0, said(MARK)), batch(open_, 0, said("Open.")))
        for email in (MEMBER_A2, OWNER_A):
            r = await read(lg, open_, email)
            assert r.status_code == 200 and MARK not in r.text, email
            assert [x["start_id"] for x in r.json()["rows"]] == [open_["id"]], email
        assert [x["start_id"] for x in (await shown(lg, private))["rows"]] == [private["id"]]
        # The private order is the older one, so each row of the open run is
        # after its place. The answer is as for an order that does not exist.
        for sid in (private["id"], str(uuid.uuid4())):
            r = await read(lg, open_, MEMBER_A2, f"?after={sid}:0")
            assert r.status_code == 200 and r.json()["rows"] == [], sid

    async def test_a_member_without_projects_is_refused(self, lg) -> None:
        """A right on the project is not enough. The member needs the app."""
        _sql(lg, "INSERT INTO pm_project_grants (project_id, subject, created_by,"
                 " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))"
                 " ON CONFLICT DO NOTHING", p=lg.project, s=NO_APP, o=lg.org_a)
        made = await taken(lg)
        await stored(lg, batch(made, 0, said(MARK)))
        r = await read(lg, made, NO_APP)
        assert r.status_code == 403 and "feature:projects" in r.json()["detail"], r.text

    async def test_a_late_batch_needs_a_read_of_the_whole_log(self, lg) -> None:
        """The known limit of ``after``. The reader loads all again at the end."""
        made = await taken(lg)
        await stored(lg, batch(made, 5))
        seen = await shown(lg, made)
        await stored(lg, batch(made, 4))
        assert (await shown(lg, made, f"?after={seen['next']}"))["rows"] == []
        assert [r["seq"] for r in (await shown(lg, made))["rows"]] == [4, 5]

    async def test_a_long_log_comes_in_pages(self, lg) -> None:
        made = await taken(lg)
        _sql(lg, "INSERT INTO pm_agent_run_log (organization_id, start_id, seq, lines)"
                 " SELECT CAST(:o AS uuid), CAST(:s AS uuid), g, '[]'"
                 " FROM generate_series(1, 45) g", o=lg.org_a, s=made["id"])
        seen, query, calls = [], "", 0
        while True:
            out = await shown(lg, made, query)
            seen += [r["seq"] for r in out["rows"]]
            query, calls = f"?after={out['next']}", calls + 1
            if not out["more"]:
                break
        assert seen == list(range(1, 46)) and calls == 3

    async def test_nobody_else_reads_it(self, lg) -> None:
        """No right, an admin with no right, and another tenant: one 404, and
        it is the 404 of a run that does not exist."""
        made = await taken(lg, hidden=True)
        await stored(lg, batch(made, 0, said(MARK)))
        assert MARK in (await read(lg, made)).text
        none = await read(lg, {"run_id": str(uuid.uuid4())})
        for email in (MEMBER_A2, ADMIN, MEMBER_B):
            r = await read(lg, made, email)
            assert (r.status_code, r.text) == (404, none.text), email

    async def test_the_right_counts_at_the_time_of_the_read(self, lg) -> None:
        """A reader loses the log when the task moves to a private project, and
        the readers of a wider project see the old log."""
        _sql(lg, "INSERT INTO pm_project_grants (project_id, subject, created_by,"
                 " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))"
                 " ON CONFLICT DO NOTHING", p=lg.project, s=MEMBER_A2, o=lg.org_a)
        made = await taken(lg)
        await stored(lg, batch(made))
        assert (await read(lg, made, MEMBER_A2)).status_code == 200
        move = ("UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
                " CAST(:p AS uuid), status_id = CAST(:l AS uuid) WHERE id ="
                " (SELECT task_id FROM pm_agent_runs WHERE id = CAST(:r AS uuid))")
        _sql(lg, move, p=lg.hidden, l=lg.hidden_lane, r=made["run_id"])
        assert (await read(lg, made, MEMBER_A2)).status_code == 404
        assert (await read(lg, made)).status_code == 200
        _sql(lg, move, p=lg.project, l=lg.lane, r=made["run_id"])
        assert (await read(lg, made, MEMBER_A2)).json()["rows"]

    async def test_no_agent_connection_reads_it(self, lg, monkeypatch) -> None:
        """Branch 0 refuses the pair before the route, and the route gives 404
        to a caller that is no person."""
        made = await taken(lg)
        await stored(lg, batch(made, 0, said(MARK)))
        path = f"/projects/agent-runs/{made['run_id']}/log"
        for name in ("oauth_a", "box_a_projects", "seat_a"):
            r = await _signed(lg, name, "GET", path)
            assert r.status_code == 401 and MARK not in r.text, name
        pair = ("GET", "/projects/agent-runs/{run_id}/log")
        monkeypatch.setattr(agent_oauth, "MCP_ROUTES", agent_oauth.MCP_ROUTES | {pair})
        for name in ("oauth_a", "box_a_projects"):
            r = await _signed(lg, name, "GET", path)
            assert r.status_code == 404 and MARK not in r.text, name


@_DB_GATE
class TestTheDays:

    @staticmethod
    def age(ws: Any, seq: int, days: int) -> None:
        _sql(ws, "UPDATE pm_agent_run_log SET created_at = now() - make_interval(days => :d)"
                 " WHERE seq = :q", d=days, q=seq)

    @staticmethod
    async def prune(ws: Any, org: str) -> None:
        async def go() -> None:
            async with tenant_session(org) as db:
                await agent_log_prune.prune_hook(db, date(2026, 12, 31))
        await _in_scope(ws, go)

    async def test_a_shorter_time_works_at_once_and_the_prune_deletes(self, lg) -> None:
        made = await taken(lg)
        await stored(lg, *[batch(made, i) for i in range(3)])
        self.age(lg, 0, 31)
        self.age(lg, 1, 2)
        assert [r["seq"] for r in (await shown(lg, made))["rows"]] == [1, 2]
        r = await person(lg, "PUT", SETTING, {"on": True, "days": 1}, email=ADMIN)
        assert r.status_code == 200, r.text
        assert [r["seq"] for r in (await shown(lg, made))["rows"]] == [2]
        assert len(rows(lg)) == 3
        await self.prune(lg, lg.org_b)
        assert len(rows(lg)) == 3, "the prune of one org leaves the other"
        await self.prune(lg, lg.org_a)
        assert [r.seq for r in rows(lg)] == [2]

    async def test_the_rows_end_while_the_switch_is_off(self, lg, monkeypatch) -> None:
        made = await taken(lg)
        await stored(lg, batch(made), batch(made, 1))
        self.age(lg, 0, 8)
        switch(lg, on=False, days=7)
        monkeypatch.setattr(get_settings(), "forge_log_orgs", "")
        await self.prune(lg, lg.org_a)
        assert [r.seq for r in rows(lg)] == [1]

    async def test_a_delete_of_the_run_takes_the_log(self, lg) -> None:
        made = await taken(lg)
        await stored(lg, batch(made))
        _sql(lg, "DELETE FROM pm_agent_runs WHERE id = CAST(:r AS uuid)", r=made["run_id"])
        assert rows(lg) == []


@_DB_GATE
class TestTheSetting:

    async def test_an_admin_turns_it_on_and_the_audit_log_says_so(
        self, lg, monkeypatch,
    ) -> None:
        # The audit writer has its own engine, so it takes the app role here too.
        from acb_graph import db as graph_db
        eng = create_engine(lg.app_dsn, future=True, poolclass=NullPool)
        factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
        monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
        monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "1")
        _sql(lg, "DELETE FROM org_settings WHERE key = 'agent_work_log'")
        r = await person(lg, "GET", SETTING, email=ADMIN)
        assert r.json() == {"on": False, "works": False, "why": None, "days": 30,
                            "updated_by": None, "updated_at": None}
        audit = ("SELECT count(*) AS n FROM audit_event WHERE action = 'org.agent_work_log_set'"
                 " AND organization_id = CAST(:o AS uuid)")
        before = one(lg, audit, o=lg.org_a).n
        for _ in range(2):  # the second save changes nothing
            r = await person(lg, "PUT", SETTING, {"on": True, "days": 7}, email=ADMIN)
            assert r.status_code == 200 and r.json()["updated_by"] == ADMIN
            assert (r.json()["on"], r.json()["days"]) == (True, 7)
        got = one(lg, "SELECT value FROM org_settings WHERE key = 'agent_work_log'"
                      " AND organization_id = CAST(:o AS uuid)", o=lg.org_a)
        assert got.value == {"on": True, "days": 7}
        for _ in range(50):
            if one(lg, audit, o=lg.org_a).n > before:
                break
            await asyncio.sleep(0.1)
        assert one(lg, audit, o=lg.org_a).n == before + 1

    async def test_who_may_not(self, lg) -> None:
        for method, sent in (("GET", None), ("PUT", {"on": True, "days": 1})):
            assert (await person(lg, method, SETTING, sent)).status_code == 403
            assert (await _signed(lg, "oauth_a", method, SETTING, sent)).status_code == 401

    async def test_an_admin_with_no_right_on_access_is_refused(self, lg) -> None:
        """The floor of the package is not enough: who may look at the members
        may not open the log of a company."""
        for method, sent in (("GET", None), ("PUT", {"on": False, "days": 1})):
            r = await person(lg, method, SETTING, sent, email=LOOKS)
            assert r.status_code == 403 and "admin:access:manage" in r.json()["detail"], r.text
        assert (await person(lg, "GET", SETTING, email=ADMIN)).json()["on"]

    async def test_a_caller_that_is_no_person_changes_nothing(self, lg) -> None:
        """A service with the role of an agent and the access of an admin."""
        from gateway.main import app as gateway_app

        async def go() -> httpx.Response:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                         base_url="http://gateway.test") as client:
                return await client.put(SETTING, json={"on": False, "days": 1}, headers={
                    "Authorization": f"Bearer {INTERNAL}", "X-User-Email": ADMIN,
                    "X-User-Role": "agent"})
        r = await _in_scope(lg, go)
        assert (r.status_code, r.json()["detail"]) == (
            403, "Only a person changes this setting.")
        got = (await person(lg, "GET", SETTING, email=ADMIN)).json()
        assert (got["on"], got["days"]) == (True, 30)

    @pytest.mark.parametrize("sent", [
        {"on": True}, {"days": 7}, {"on": True, "days": 2}, {"on": True, "days": 31},
        {"on": True, "days": True}, {"on": 1, "days": 7}, {"on": True, "days": 7.0},
        {"on": True, "days": 7, "organization_id": "x"}, []])
    async def test_a_bad_value_is_422(self, lg, sent) -> None:
        r = await person(lg, "PUT", SETTING, sent, email=ADMIN)
        assert r.status_code == 422, r.text
