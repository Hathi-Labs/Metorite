"""CLI-3b (task 6654): "Update now" for a coding CLI, on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §20.6. The hermetic half is
``test_forge_cli_update.py``.

Each call goes to the REAL gateway app. A machine signs its call, and a person
comes with the internal bearer, as the web app sends one. The rows are in a
private promoted catalog, read as a role with no BYPASSRLS, with two
organizations. The helpers are those of ``test_foreman_sync_r8.py``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_forge_cli_update_r8.py -v -rs

Without the database every test SKIPS, and the run reads green. A skip is not
a pass.

**The mutations (R7).** ``B`` is ``routes/box_health.py``.

* U1. ``B`` ``_CLI_TAKE_SQL`` drops the connection, or the member.
  ``test_an_order_goes_down_one_time_and_only_to_its_machine``.
* U2. ``B`` ``_CLI_TAKE_SQL`` tests the stored state only.
  ``test_no_order_goes_down_after_one_hour``.
* U3. ``B`` ``_CLI_SLOT_SQL`` drops ``FOR UPDATE`` and ``_CLI_ORDER_SQL``
  drops the open states. ``test_two_presses_at_once_make_one_order``.
* U4. ``B`` ``_CLI_RESULT_SQL`` drops the order id, the connection or the
  stored state. ``test_a_result_that_changes_nothing``.
* U5. ``B`` ``_CLI_RESULT_SQL`` lets ``running`` move from ``running``.
  ``test_running_moves_only_from_taken``.
* U7. ``B`` :func:`is_person` drops the test of ``agent_service``.
  ``test_only_a_person_with_the_permission_asks``.
* U6. ``B`` ``_SET_FOREMAN_SQL`` keeps an absent ``cli_updates``.
  ``test_a_sync_with_no_list_clears_it_and_a_health_report_does_not``.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import acb_audit
from acb_auth import access as access_module
from acb_auth import agent_oauth
from acb_common import get_settings
from acb_common.db import bind_tenant, tenant_session
from gateway.routes import box_health
from gateway.routes.projects import agent_run_starts as starts
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit.test_agent_box_health_r8 import (  # noqa: F401 (two are fixtures)
    DOMAIN,
    INTERNAL,
    MEMBER_A2,
    OWNER_A,
    _in_scope,
    _signed,
    live,
    live_app,
)
from tests.unit.test_foreman_sync_r8 import (  # noqa: F401 (two are fixtures)
    _DB_GATE,
    SYNC,
    _body,
    _ids,
    _sql,
    fw,
    order,
    person,
    world,
)

BOSS, BOSS_B = f"boss@{DOMAIN}", f"boss-b@{DOMAIN}"
COLUMNS = ("cli_updates", "cli_order_id", "cli_order_agent", "cli_order_state",
           "cli_order_result", "cli_order_at", "cli_order_taken_at", "cli_order_ended_at")


@pytest.fixture(scope="module")
def admins(world):  # noqa: F811 (a fixture)
    """An org admin in each organization."""
    grants = ["feature:projects", "admin:settings:manage", "data:org:read"]
    world.a.member(BOSS, grants)
    world.b.member(BOSS_B, grants)
    return world


@pytest.fixture
async def cw(admins, fw, monkeypatch):  # noqa: F811 (a fixture)
    """The live app with "Update now" open. ``cw.audits`` holds each event."""
    for flag in ("forge_cli_orgs", "forge_cli_update_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*")
    fw.audits = []
    monkeypatch.setattr(acb_audit, "record", fw.audits.append)
    return fw


async def sync(ws: Any, seat: str = "seat_a", keys: Any = ("claude",),
               **over: Any) -> dict[str, Any]:
    if keys is not None:
        over["cli_updates"] = list(keys)
    r = await _signed(ws, seat, "POST", SYNC, _body(ws, **over))
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) - {"update"} == {"start", "stop", "wait_s"}
    for down in out.get("update", []):
        assert tuple(down) == agent_oauth.UPDATE_ORDER_KEYS
    return out


async def press(ws: Any, seat: str = "seat_a", email: str = BOSS,
                body: dict[str, Any] | None = None) -> httpx.Response:
    return await person(ws, "POST", f"/agent-machines/{ws.c.get(seat, seat)}/cli-update",
                        {"agent": "claude"} if body is None else body, email=email)


async def as_service(ws: Any, monkeypatch: Any, method: str, path: str,
                     body: Any = None) -> httpx.Response:
    """A service caller on the legacy fallback: no access tables, and the
    role ``agent``. ``access.legacy_access`` then gives it the system role
    ``agent_service``, and that role holds ``admin:settings:manage``."""
    from gateway.main import app as gateway_app

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, json=body, headers={
                "Authorization": f"Bearer {INTERNAL}", "X-User-Email": BOSS,
                "X-User-Role": "agent"})
    with monkeypatch.context() as m:
        m.setenv("ACCESS_LEGACY_FALLBACK", "1")
        m.setattr(access_module, "_tables_missing", True)
        access_module.invalidate()
        try:
            return await _in_scope(ws, go)
        finally:
            access_module.invalidate()


async def report(ws: Any, order_id: str, state: str, result: str | None = None,
                 seat: str = "seat_a") -> dict[str, Any]:
    return await sync(ws, seat, cli_update={
        "order_id": order_id, "state": state, "result": result})


async def taken(ws: Any) -> str:
    """An order that ``seat_a`` took. Its id."""
    await sync(ws)
    assert (await press(ws)).status_code == 201
    (down,) = (await sync(ws))["update"]
    return down["order_id"]


def slot(ws: Any, seat: str = "seat_a") -> Any:
    with ws.admin.connect() as c:
        return c.execute(text(f"SELECT {', '.join(COLUMNS)} FROM agent_box_health"
                              " WHERE connection_id = CAST(:c AS uuid)"),
                         {"c": ws.c[seat]}).one()


def older(ws: Any, column: str, minutes: int) -> None:
    _sql(ws, f"UPDATE agent_box_health SET {column} = {column}"
             " - CAST(:m AS integer) * interval '1 minute'", m=minutes)


async def rows(ws: Any, email: str = BOSS) -> dict[str, dict[str, Any]]:
    r = await person(ws, "GET", "/agent-machines", email=email)
    assert r.status_code == 200, r.text
    return {m["connection_id"]: m for m in r.json()["machines"]}


@_DB_GATE
class TestThePress:

    async def test_an_admin_asks_and_a_second_press_gives_the_same_order(self, cw) -> None:
        await sync(cw)
        first = await press(cw)
        assert first.status_code == 201, first.text
        out = first.json()
        assert out["connection_id"] == cw.c["seat_a"] and out["created"] is True
        assert {**out["cli_update"], "at": None} == {
            "agent": "claude", "state": "waiting", "result": None, "at": None}
        before = slot(cw)
        again = await press(cw)
        assert again.status_code == 200
        assert again.json() == {**out, "created": False} and slot(cw) == before
        # One audit row, with no text of the machine.
        (event,) = cw.audits
        assert (event.action, event.actor, event.target, event.payload,
                event.organization_id) == (
            "agent_machine.cli_update", f"user:{BOSS}",
            f"agent_connection:{cw.c['seat_a']}", {"agent": "claude"}, cw.org_a)

    async def test_two_presses_at_once_make_one_order(self, cw) -> None:
        await sync(cw)
        got = await asyncio.gather(*(press(cw) for _ in range(4)))
        assert sorted(r.status_code for r in got) == [200, 200, 200, 201]
        assert len({r.json()["cli_update"]["at"] for r in got}) == 1
        assert len(cw.audits) == 1

    async def test_only_a_person_with_the_permission_asks(self, cw, monkeypatch) -> None:
        await sync(cw)
        plain = await press(cw, email=OWNER_A)
        assert plain.status_code == 403 and "admin:settings:manage" in plain.text
        # A service caller holds the permission, and it is no person.
        service = await as_service(cw, monkeypatch, "POST",
                                   f"/agent-machines/{cw.c['seat_a']}/cli-update",
                                   {"agent": "claude"})
        assert service.status_code == 403, service.text
        assert service.json()["detail"]["error"] == "member_only"
        # The internal caller with no member has no organization.
        assert (await press(cw, email="")).status_code in (403, 404)
        # A signed agent, and the machine itself. No list names the pair, so
        # branch 0 gives each one nobody's identity, before the route runs.
        for name in ("oauth_a", "seat_a"):
            r = await _signed(cw, name, "POST", f"/agent-machines/{cw.c['seat_a']}/cli-update",
                              {"agent": "claude"})
            assert r.status_code == 401, r.text
        assert slot(cw).cli_order_id is None and cw.audits == []

    async def test_two_organizations_never_meet(self, cw) -> None:
        await sync(cw)
        await sync(cw, "seat_b")
        assert (await press(cw, email=BOSS_B)).status_code == 404
        assert (await press(cw, "seat_b")).status_code == 404
        assert (await press(cw, str(uuid.uuid4()))).status_code == 404
        assert (await press(cw, "not-a-uuid")).status_code == 404
        assert slot(cw).cli_order_id is slot(cw, "seat_b").cli_order_id is None
        assert (await press(cw)).status_code == 201
        assert set(await rows(cw, BOSS_B)) == {cw.c["seat_b"]}
        # The app role of org B reads and writes no row of org A.
        async def other() -> tuple[int, int]:
            async with tenant_session(cw.org_b) as db:
                read = (await db.execute(text(
                    "SELECT count(*) FROM agent_box_health WHERE cli_order_id IS NOT NULL"
                ))).scalar()
                wrote = (await db.execute(text(
                    "UPDATE agent_box_health SET cli_updates = NULL"
                    " WHERE connection_id = CAST(:c AS uuid)"), {"c": cw.c["seat_a"]})).rowcount
            return read, wrote
        assert await _in_scope(cw, other) == (0, 0)

    async def test_the_machine_must_agree_and_be_online(self, cw) -> None:
        for keys in (None, [], ["codex"]):
            await sync(cw, keys=keys)
            r = await press(cw)
            assert (r.status_code, r.json()["detail"]["error"]) == (409, "updates_not_allowed")
        await sync(cw)
        # The health runner keeps `reported_at` fresh. It proves no Foreman.
        older(cw, "foreman_seen_at", agent_oauth.BOX_OFFLINE_AFTER_S // 60 + 1)
        r = await press(cw)
        assert (r.status_code, r.json()["detail"]["error"]) == (409, "machine_offline")
        row = (await rows(cw))[cw.c["seat_a"]]
        assert row["cli_can_update"] == [] and row["offline"] is False
        assert slot(cw).cli_order_id is None

    async def test_a_bad_body_is_422(self, cw) -> None:
        await sync(cw)
        for body in ({}, {"agent": "codex"}, {"agent": "claude", "version": "1.0"}):
            assert (await press(cw, body=body)).status_code == 422, body

    @pytest.mark.parametrize("flag", [
        "forge_cli_orgs", "forge_cli_update_orgs", "agent_box_health_orgs"])
    async def test_with_a_flag_off_the_route_is_404(self, cw, monkeypatch, flag) -> None:
        await sync(cw)
        monkeypatch.setattr(get_settings(), flag, cw.org_b)
        assert (await press(cw)).status_code == 404
        # The 404 comes before the read of the body and the permission.
        assert (await press(cw, body={"x": 1})).status_code == 404
        assert (await press(cw, email=OWNER_A)).status_code == 404


@_DB_GATE
class TestTheTake:

    async def test_an_order_goes_down_one_time_and_only_to_its_machine(self, cw) -> None:
        for seat in ("seat_a", "seat_a_two", "seat_a2", "seat_b"):
            await sync(cw, seat)
        assert (await press(cw)).status_code == 201
        for seat in ("seat_a_two", "seat_a2", "seat_b"):
            assert "update" not in await sync(cw, seat), seat
        out = await sync(cw)
        assert out["update"] == [{"order_id": str(slot(cw).cli_order_id), "agent": "claude"}]
        assert slot(cw).cli_order_state == "taken" and slot(cw).cli_order_taken_at
        assert "update" not in await sync(cw)

    async def test_the_take_names_the_member_of_the_connection(self, cw) -> None:
        await sync(cw)
        await press(cw)

        async def take(member: str) -> Any:
            # `_in_scope` runs this in its own task, so the binding ends there.
            bind_tenant(cw.org_a)
            return await box_health.take_cli_update(
                connection_id=cw.c["seat_a"], member=member, keys=["claude"])
        assert await _in_scope(cw, lambda: take(MEMBER_A2)) is None
        assert (await _in_scope(cw, lambda: take(OWNER_A)))["agent"] == "claude"

    async def test_two_syncs_at_once_give_the_order_to_one(self, cw) -> None:
        await sync(cw)
        await press(cw)
        got = await asyncio.gather(*(sync(cw) for _ in range(3)))
        assert sum("update" in out for out in got) == 1

    async def test_no_order_goes_down_after_one_hour(self, cw) -> None:
        await sync(cw)
        await press(cw)
        older(cw, "cli_order_at", 61)
        assert "update" not in await sync(cw)
        assert slot(cw).cli_order_state == "waiting"

    async def test_no_order_goes_down_when_the_machine_took_its_yes_back(self, cw) -> None:
        await sync(cw)
        await press(cw)
        for keys in (None, [], ["codex"]):
            assert "update" not in await sync(cw, keys=keys)
        assert "update" in await sync(cw)

    async def test_no_order_goes_down_with_the_flag_off(self, cw, monkeypatch) -> None:
        await sync(cw)
        await press(cw)
        monkeypatch.setattr(get_settings(), "forge_cli_update_orgs", cw.org_b)
        assert "update" not in await sync(cw)
        assert not {"cli_update", "cli_can_update"} & set((await rows(cw))[cw.c["seat_a"]])
        # The report is still stored.
        assert slot(cw).cli_updates == ["claude"]

    async def test_the_start_orders_do_not_need_the_update(self, cw, monkeypatch) -> None:
        """A fault of the take keeps the start order. A fault of the start
        orders keeps the update order for the next call."""
        await sync(cw)
        made = await order(cw)
        await press(cw)

        async def broken(*_: Any, **__: Any) -> None:
            raise RuntimeError("broke")
        with monkeypatch.context() as m:
            m.setattr(starts, "sync_orders", broken)
            with pytest.raises(RuntimeError):
                await sync(cw)
        assert slot(cw).cli_order_state == "waiting"
        with monkeypatch.context() as m:
            m.setattr(box_health, "_CLI_TAKE_SQL", "SELECT no_such_column")
            out = await sync(cw)
        assert _ids(out) == [made["id"]] and "update" not in out
        assert "update" in await sync(cw)


@_DB_GATE
class TestTheResult:

    async def test_the_order_runs_and_ends_and_the_audit_has_one_row(self, cw) -> None:
        oid = await taken(cw)
        cw.audits.clear()
        await report(cw, oid, "running")
        assert slot(cw).cli_order_state == "running" and cw.audits == []
        row = (await rows(cw))[cw.c["seat_a"]]
        assert row["cli_update"]["state"] == "running" and row["cli_can_update"] == []
        for _ in range(2):
            await report(cw, oid, "ended", "updated")
        got = slot(cw)
        assert (got.cli_order_state, got.cli_order_result) == ("ended", "updated")
        assert got.cli_order_ended_at is not None
        (event,) = cw.audits
        assert (event.action, event.target, event.payload, event.organization_id) == (
            "agent_machine.cli_update_result", f"agent_connection:{cw.c['seat_a']}",
            {"order_id": oid, "result": "updated"}, cw.org_a)
        assert event.actor.startswith(agent_oauth.BOX_STAMP_PREFIX)
        row = (await rows(cw))[cw.c["seat_a"]]
        assert (row["cli_update"]["state"], row["cli_update"]["result"]) == ("ended", "updated")
        assert row["cli_can_update"] == ["claude"]
        assert (await press(cw)).status_code == 201

    @pytest.mark.parametrize(("state", "word"), [
        (state, word) for state, words in box_health.CLI_UPDATE_WORDS.items() for word in words])
    async def test_the_check_takes_each_word_of_the_model(self, cw, state, word) -> None:
        await report(cw, await taken(cw), state, word)
        got = slot(cw)
        assert (got.cli_order_state, got.cli_order_result) == (state, word)

    async def test_running_moves_only_from_taken(self, cw) -> None:
        await sync(cw)
        await press(cw)
        oid = str(slot(cw).cli_order_id)
        # Hold the take back, so the order is still `waiting` at the report.
        await sync(cw, keys=None, cli_update={"order_id": oid, "state": "running"})
        await sync(cw, keys=None, cli_update={
            "order_id": oid, "state": "ended", "result": "updated"})
        assert slot(cw).cli_order_state == "waiting"
        (down,) = (await sync(cw))["update"]
        await report(cw, down["order_id"], "ended", "failed")
        before = slot(cw)
        await report(cw, oid, "running")
        assert slot(cw) == before and before.cli_order_state == "ended"

    async def test_a_result_that_changes_nothing(self, cw) -> None:
        """Another id, another machine of the same member, another member and
        another organization."""
        oid = await taken(cw)
        cw.audits.clear()
        before = slot(cw)
        await report(cw, str(uuid.uuid4()), "ended", "updated")
        for seat in ("seat_a_two", "seat_a2", "seat_b"):
            await report(cw, oid, "ended", "updated", seat=seat)
        assert slot(cw) == before and cw.audits == []

    async def test_a_late_result_counts_until_a_new_press(self, cw) -> None:
        oid = await taken(cw)
        older(cw, "cli_order_taken_at", 46)
        row = (await rows(cw))[cw.c["seat_a"]]
        assert row["cli_update"]["state"] == "lost" and row["cli_can_update"] == ["claude"]
        await report(cw, oid, "ended", "updated")
        assert slot(cw).cli_order_state == "ended"
        # After a new press, the old id is not in the slot.
        assert (await press(cw)).status_code == 201
        await report(cw, oid, "ended", "failed")
        assert slot(cw).cli_order_result is None

    @pytest.mark.parametrize(("column", "limit", "took", "reads"), [
        ("cli_order_at", 60, False, "expired"), ("cli_order_taken_at", 45, True, "lost")])
    async def test_the_read_makes_the_state_and_a_new_press_works(
            self, cw, column, limit, took, reads) -> None:
        await sync(cw)
        await press(cw)
        if took:
            await sync(cw)
        old = slot(cw)
        older(cw, column, limit - 1)
        assert (await press(cw)).status_code == 200
        older(cw, column, 1)
        row = (await rows(cw))[cw.c["seat_a"]]
        assert row["cli_update"]["state"] == reads
        # Nothing wrote the state. A new press takes the slot.
        assert slot(cw).cli_order_state == old.cli_order_state
        assert (await press(cw)).status_code == 201
        new = slot(cw)
        assert new.cli_order_id != old.cli_order_id and new.cli_order_state == "waiting"
        assert new.cli_order_taken_at is None and "update" in await sync(cw)


@_DB_GATE
class TestTheRecord:

    async def test_a_sync_with_no_list_clears_it_and_a_health_report_does_not(self, cw) -> None:
        await report(cw, await taken(cw), "ended", "unchanged")
        before = slot(cw)
        r = await _signed(cw, "seat_a", "POST", agent_oauth.BOX_HEALTH_ROUTE, {"sessions": 2})
        assert r.status_code == 200, r.text
        assert slot(cw) == before and None not in before
        await sync(cw, keys=None)
        after = slot(cw)
        assert after.cli_updates is None and after[1:] == before[1:]

    async def test_who_reads_the_two_keys(self, cw, monkeypatch) -> None:
        """The person of the machine sees the state and can press nothing."""
        await sync(cw)
        assert (await rows(cw))[cw.c["seat_a"]]["cli_can_update"] == ["claude"]
        mine = (await rows(cw, OWNER_A))[cw.c["seat_a"]]
        assert mine["cli_can_update"] == [] and mine["cli_update"] is None
        # A service caller holds the permission, and an agent holds the read.
        service = await as_service(cw, monkeypatch, "GET", "/agent-machines")
        assert service.status_code == 200, service.text
        assert [m["cli_can_update"] for m in service.json()["machines"]] == [[]]
        agent = await _signed(cw, "oauth_a", "GET", "/agent-machines")
        assert agent.status_code == 200, agent.text
        assert [m["cli_can_update"] for m in agent.json()["machines"]] == [[]]

    async def test_the_migration_runs_twice_and_keeps_force_rls(self, cw) -> None:
        from pathlib import Path

        (path,) = [p for p in (Path(__file__).resolve().parents[2] / "infra" / "postgres").glob(
            "[0-9]*.sql") if "ADD COLUMN IF NOT EXISTS cli_order_id" in p.read_text("utf-8")]
        await taken(cw)
        before = slot(cw)
        raw = cw.admin.raw_connection()
        try:
            raw.driver_connection.autocommit = True
            raw.driver_connection.execute(path.read_text(encoding="utf-8"))
        finally:
            raw.close()
        assert slot(cw) == before
        with cw.admin.connect() as c:
            assert tuple(c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE oid = to_regclass('agent_box_health')")).one()) == (True, True)
            assert c.execute(text(
                "SELECT count(*) FROM pg_constraint WHERE convalidated"
                " AND conname LIKE 'agent_box_health_cli_%'")).scalar() == 2

    @pytest.mark.parametrize("bad", [
        "cli_updates = '{}'", "cli_updates = '[1,2,3,4,5,6,7,8,9]'",
        "cli_order_id = NULL", "cli_order_agent = NULL", "cli_order_at = NULL",
        "cli_order_agent = 'Claude Code'", "cli_order_state = NULL",
        "cli_order_state = 'lost'", "cli_order_state = 'expired'",
        "cli_order_result = 'updated'", "cli_order_taken_at = NULL",
        "cli_order_state = 'waiting'", "cli_order_state = 'ended'",
        "cli_order_state = 'ended', cli_order_ended_at = now(), cli_order_result = 'busy'",
        "cli_order_state = 'ended', cli_order_ended_at = now(), cli_order_result = '2.1.0'",
        "cli_order_state = 'refused', cli_order_ended_at = now(), cli_order_result = 'lost'"])
    async def test_the_checks_refuse_a_shape_that_no_state_has(self, cw, bad) -> None:
        await taken(cw)
        with pytest.raises(IntegrityError):
            _sql(cw, f"UPDATE agent_box_health SET {bad}")

    async def test_the_purge_of_the_admin_finds_nothing_here(self, cw) -> None:
        """No column names the admin."""
        await taken(cw)
        with cw.admin.connect() as c:
            whole = c.execute(text("SELECT CAST(to_jsonb(h) AS text) FROM agent_box_health h"
                                   " WHERE cli_order_id IS NOT NULL")).scalar_one()
        assert BOSS not in whole
