"""LCJ-5 (task 5879): the bell item and the "Connect again" act of a local
connector that needs an admin.

Spec: ``project-docs/specs/integrations_console.md`` §3.11.5, §3.11.6 and
§3.8.6. One rule (``mcp.link_down_states``) feeds two surfaces: the
``integrations`` needs source (``routes/shell/needs.py``) and the
``link_attention`` field of the Connections row. The R8 twin is
``tests/unit/test_link_bell_r8.py``.

Mutations, each killed here:

* drop ``permission`` of the provider: the member test fails.
* drop the ``CONNECT_GUIDE_ORGS`` gate: the flag test fails.
* put the read time, or a poll count, in the item: the repeat test fails.
* key the item by the poll and not by the state: the repeat test fails.
* count clock minutes, not working minutes: the weekend test fails.
* read the working week on each read: the no-read test fails.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from gateway import work_schedule
from gateway.connections import mcp
from gateway.routes.shell import needs as shell

#: A UUID, as ``mcp._org`` reads it.
ORG = "0c5e1a7e-5879-4c00-8000-000000000001"
ME = "admin@customer.example"
#: Tuesday 13 October 2026, 12:00 UTC: inside the default working day.
NOW = datetime(2026, 10, 13, 12, 0, tzinfo=UTC)


def _srv(name: str = "tally-office", *, status: str = "connected",
         last_error: str | None = None, kind: str = "",
         approved: datetime | None = None,
         updated: datetime | None = None) -> mcp.StoredServer:
    connector: dict[str, str] = {"machine": "OFFICE-PC"}
    if kind:
        connector["kind"] = kind
    if approved is not None:
        connector["notice_accepted_at"] = approved.isoformat()
    return mcp.StoredServer(
        name=name, label=name, description="", transport=mcp.LINK_TRANSPORT, url="",
        agent_scope=("*",), enabled=status == "connected", header_names=(),
        status=status, last_error=last_error, connector=connector,
        connection_id=f"id-{name}", organization_id=ORG, updated_at=updated)


def _clock(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60


def _state(srv: mcp.StoredServer, polled: datetime | None = None, *, first: bool = False,
           minutes: Any = _clock) -> str | None:
    return mcp.link_down_state(srv, polled_at=polled, first_poll=first, now=NOW,
                               working_minutes=minutes)


# ── The one rule ────────────────────────────────────────────────────────────


class TestTheRule:
    def test_a_connected_row_with_a_recent_poll_needs_nothing(self):
        assert _state(_srv(), NOW - timedelta(minutes=5)) is None
        assert _state(_srv(), NOW - timedelta(minutes=120)) is None

    def test_a_connected_row_quiet_for_more_than_two_working_hours(self):
        assert _state(_srv(), NOW - timedelta(minutes=121)) == mcp.LINK_NOT_POLLING
        # No poll known at all.
        assert _state(_srv(), None) == mcp.LINK_NOT_POLLING

    def test_the_rule_counts_working_minutes_not_clock_minutes(self):
        # Ten clock hours, of which the working week counts none.
        assert _state(_srv(), NOW - timedelta(hours=10), minutes=lambda a, b: 0.0) is None

    def test_a_revoked_row_needs_pairing(self):
        srv = _srv(status="needs_reconnect", last_error=mcp.LINK_REVOKED)
        assert _state(srv) == mcp.LINK_NEEDS_PAIRING

    def test_a_fresh_approval_waits_and_an_old_one_needs_pairing(self):
        young = _srv(status="needs_reconnect", approved=NOW - timedelta(minutes=5))
        old = _srv(status="needs_reconnect", approved=NOW - timedelta(minutes=11))
        assert _state(young) is None
        assert _state(old) == mcp.LINK_NEEDS_PAIRING

    def test_a_first_poll_clears_the_waiting_row(self):
        srv = _srv(status="needs_reconnect", last_error=mcp.LINK_REVOKED,
                   approved=NOW - timedelta(hours=1))
        assert _state(srv, first=True) is None

    def test_a_disconnected_row_and_a_url_row_need_nothing(self):
        assert _state(_srv(status="disconnected")) is None
        url_row = mcp.StoredServer(
            name="web", label="web", description="", transport="http", url="https://x.example",
            agent_scope=("*",), enabled=True, header_names=(), status="connected")
        assert _state(url_row, None) is None

    def test_the_wait_matches_the_console_line(self):
        """The console says "Connect this computer again." after the same wait."""
        from pathlib import Path

        ts = (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src" / "app"
              / "integrations" / "lib" / "connectorLink.ts").read_text(encoding="utf-8")
        assert "PAIR_AGAIN_MS = 10 * 60_000" in ts
        assert mcp.PAIR_AGAIN_S == 10 * 60


class TestTheWorkingWeek:
    """``work_schedule.working_minutes_between``: the company week only."""

    def test_a_working_day_counts_its_clock_minutes(self):
        start = datetime(2026, 10, 13, 10, 0, tzinfo=UTC)
        assert work_schedule.working_minutes_between(None, start, start + timedelta(hours=3)) == 180

    def test_the_night_and_the_weekend_count_nothing(self):
        # Friday 18:00 to Monday 09:30 UTC, in the default week.
        fri = datetime(2026, 10, 16, 18, 0, tzinfo=UTC)
        mon = datetime(2026, 10, 19, 9, 30, tzinfo=UTC)
        assert work_schedule.working_minutes_between(None, fri, mon) == 0

    def test_a_holiday_and_the_zone_of_the_company_count(self):
        policy = {"holidays": ["2026-10-13"], "default_timezone": "Asia/Kolkata"}
        start = datetime(2026, 10, 13, 5, 0, tzinfo=UTC)
        assert work_schedule.working_minutes_between(policy, start, start + timedelta(hours=4)) == 0
        policy = {"default_timezone": "Asia/Kolkata"}
        # 05:00 UTC is 10:30 in Kolkata, inside 09:30 to 18:00.
        assert work_schedule.working_minutes_between(policy, start, start + timedelta(hours=1)) == 60

    def test_no_clock_counts_the_whole_working_day_and_a_cap_stops_the_walk(self):
        policy = {"start": None, "end": None}
        start = datetime(2026, 10, 13, 0, 0, tzinfo=UTC)
        assert work_schedule.working_minutes_between(policy, start, start + timedelta(hours=2)) == 120
        far = start + timedelta(days=3000)
        assert work_schedule.working_minutes_between(None, start, far, cap=121) >= 121

    def test_a_naive_instant_is_utc(self):
        naive = datetime(2026, 10, 13, 10, 0)
        aware = naive.replace(tzinfo=UTC)
        span = timedelta(hours=3)
        assert (work_schedule.working_minutes_between(None, naive, naive + span)
                == work_schedule.working_minutes_between(None, aware, aware + span) == 180)
        # One naive end and one aware end mix with no TypeError.
        assert work_schedule.working_minutes_between(None, naive, aware + span) == 180

    def test_a_weekend_alone_counts_nothing_and_monday_counts_from_the_start(self):
        sat = datetime(2026, 10, 17, 10, 0, tzinfo=UTC)
        assert work_schedule.working_minutes_between(None, sat, sat + timedelta(hours=30)) == 0
        # Saturday 10:00 to Monday 11:30 UTC: Monday from 09:30, so 120 minutes.
        mon = datetime(2026, 10, 19, 11, 30, tzinfo=UTC)
        assert work_schedule.working_minutes_between(None, sat, mon) == 120

    def test_the_cap_stops_the_walk_and_no_cap_walks_at_most_the_limit(self):
        start = datetime(2026, 10, 13, 10, 0, tzinfo=UTC)
        far = start + timedelta(days=3000)
        capped = work_schedule.working_minutes_between(None, start, far, cap=121)
        # The walk stops at the end of the first day that reaches the cap.
        assert 121 <= capped <= 24 * 60
        whole = work_schedule.working_minutes_between(None, start, far)
        days = work_schedule.MAX_WALK_DAYS
        assert whole <= days * 24 * 60

    def test_an_end_before_the_start_and_a_bad_value_count_nothing(self):
        start = datetime(2026, 10, 13, 10, 0, tzinfo=UTC)
        assert work_schedule.working_minutes_between(None, start, start - timedelta(hours=1)) == 0
        assert work_schedule.working_minutes_between(None, "2026-10-13", start) == 0

    def test_a_night_shift_works_across_midnight(self):
        policy = {"start": "22:00", "end": "06:00", "working_days": [1, 2, 3, 4, 5, 6, 7]}
        start = datetime(2026, 10, 13, 21, 0, tzinfo=UTC)
        assert work_schedule.working_minutes_between(policy, start, start + timedelta(hours=3)) == 120


# ── The states of one org ──────────────────────────────────────────────────


@pytest.fixture()
def flags(monkeypatch):
    """``LINK_CONNECTOR_ORGS`` and the BC kind gate, as fakes."""
    from acb_auth import connector_pairing

    state = {"link": True, "bc": True}
    monkeypatch.setattr(connector_pairing, "link_connector_allowed",
                        lambda org: state["link"] and bool(org))
    monkeypatch.setattr(connector_pairing, "connector_kind_allowed",
                        lambda kind, org: kind != "business-central" or state["bc"])
    return state


class TestTheStates:
    def _policy(self, monkeypatch) -> list[str]:
        reads: list[str] = []

        async def policy(org: str) -> dict:
            reads.append(org)
            return work_schedule.normalise_policy({"working_days": [1, 2, 3, 4, 5, 6, 7],
                                                   "start": None, "end": None})

        monkeypatch.setattr(mcp, "_org_policy", policy)
        return reads

    def test_one_state_for_each_row_that_needs_an_admin(self, flags, monkeypatch):
        reads = self._policy(monkeypatch)
        quiet, well = _srv("quiet"), _srv("well")
        revoked = _srv("gone", status="needs_reconnect", last_error=mcp.LINK_REVOKED,
                       updated=NOW - timedelta(days=1))
        found = asyncio.run(mcp.link_down_states(ORG, [
            (quiet, NOW - timedelta(hours=3), False),
            (well, NOW - timedelta(minutes=1), False),
            (revoked, None, False)], now=NOW))
        assert {k: v.state for k, v in found.items()} == {
            "quiet": mcp.LINK_NOT_POLLING, "gone": mcp.LINK_NEEDS_PAIRING}
        # The time of the item: the last poll, or the last write of the row.
        assert found["quiet"].at == NOW - timedelta(hours=3)
        assert found["gone"].at == NOW - timedelta(days=1)
        assert reads == [ORG]

    def test_no_quiet_row_reads_no_working_week(self, flags, monkeypatch):
        reads = self._policy(monkeypatch)
        asyncio.run(mcp.link_down_states(ORG, [(_srv(), NOW - timedelta(minutes=30), False)],
                                         now=NOW))
        assert reads == []

    def test_the_flag_off_and_a_gated_kind_give_nothing(self, flags, monkeypatch):
        self._policy(monkeypatch)
        entry = (_srv("bc", kind="business-central"), NOW - timedelta(hours=5), False)
        flags["bc"] = False
        assert asyncio.run(mcp.link_down_states(ORG, [entry], now=NOW)) == {}
        flags["bc"], flags["link"] = True, False
        assert asyncio.run(mcp.link_down_states(ORG, [entry], now=NOW)) == {}


# ── The bell: the `integrations` needs source ──────────────────────────────


def _holder(*, manage: bool = True, org: str = ORG) -> UserContext:
    granted = {"feature:integrations"} | ({"integrations:manage"} if manage else set())
    return UserContext(email=ME, role=UserRole.EMPLOYEE, organization_id=org,
                       access=EffectiveAccess(role_granted=frozenset(granted)))


def _answer(user: UserContext) -> dict:
    from acb_common.db import bind_tenant, release_tenant

    async def go() -> dict:
        token = bind_tenant(str(user.organization_id))
        try:
            run = await shell.run_providers(user, [shell.REGISTRY["integrations"]],
                                            budget_s=5.0, timeout_s=5.0, event="shell.needs")
        finally:
            release_tenant(token)
        return shell.needs_answer(run, shell.DEFAULT_LIMIT)

    return asyncio.run(go())


@pytest.fixture()
def bell(monkeypatch):
    """The bell part with its two flags on, the asks off, and a fake reader of
    the link rows. ``state["rows"]`` is what the reader gives. ``calls`` holds
    the org of each read."""
    from acb_auth import connector_pairing
    from acb_common import studio_flags as gate_flags
    from gateway.routes import integrations_connections as console
    from gateway.routes.studio import flags as studio_flags

    state: dict[str, Any] = {"guide": True, "link": True, "studio": False, "rows": [],
                             "calls": []}
    monkeypatch.setattr(console, "connect_guide_allowed", lambda org: state["guide"])
    monkeypatch.setattr(connector_pairing, "link_connector_allowed",
                        lambda org: state["link"])
    monkeypatch.setattr(studio_flags, "studio_allowed", lambda org: state["studio"])
    monkeypatch.setattr(gate_flags, "connection_gate_on", lambda org: state["studio"])

    async def rows(org: str) -> list[mcp.LinkDown]:
        state["calls"].append(org)
        return list(state["rows"])

    monkeypatch.setattr(mcp, "link_down_rows", rows)
    return state


def _mine(answer: dict) -> list[dict]:
    return [i for i in answer["items"] if i["kind"] == "connection_attention"]


class TestTheBell:
    def test_one_item_for_each_connection_that_needs_an_admin(self, bell):
        bell["rows"] = [
            mcp.LinkDown("tally-office", "", mcp.LINK_NEEDS_PAIRING, NOW - timedelta(days=1)),
            mcp.LinkDown("bc-hq", "business-central", mcp.LINK_NOT_POLLING,
                         NOW - timedelta(hours=4)),
        ]
        answer = _answer(_holder())
        rows = _mine(answer)
        assert answer["sources"]["integrations"] == "ok"
        assert answer["totals"]["integrations"] == 2
        assert [r["id"] for r in rows] == [
            "integrations:link:tally-office:needs_pairing",
            "integrations:link:bc-hq:not_polling"]
        tally, bc = rows
        assert (tally["app"], tally["act"], tally["act_ref"]) == ("integrations", None, None)
        assert tally["title"] == "Connect Tally again"
        assert bc["title"] == "Business Central has not answered"
        assert tally["href"] == "/integrations?view=connections&reconnect=tally-office"
        assert tally["at"] == (NOW - timedelta(days=1)).isoformat()
        # The computer name is the program's text, and no row holds it.
        assert "OFFICE-PC" not in repr(rows)
        assert bell["calls"] == [ORG]

    def test_repeated_reads_give_the_same_item(self, bell):
        bell["rows"] = [mcp.LinkDown("tally-office", "", mcp.LINK_NOT_POLLING,
                                     NOW - timedelta(hours=3))]
        first, second = _mine(_answer(_holder())), _mine(_answer(_holder()))
        assert first == second and len(first) == 1

    def test_a_new_state_replaces_the_item_and_a_well_row_clears_it(self, bell):
        bell["rows"] = [mcp.LinkDown("tally-office", "", mcp.LINK_NOT_POLLING, NOW)]
        [quiet] = _mine(_answer(_holder()))
        bell["rows"] = [mcp.LinkDown("tally-office", "", mcp.LINK_NEEDS_PAIRING, NOW)]
        [pairing] = _mine(_answer(_holder()))
        assert quiet["id"] != pairing["id"]
        bell["rows"] = []
        answer = _answer(_holder())
        assert _mine(answer) == [] and answer["sources"]["integrations"] == "ok"

    def test_a_member_without_the_right_gets_no_item_and_no_read(self, bell):
        bell["rows"] = [mcp.LinkDown("tally-office", "", mcp.LINK_NEEDS_PAIRING, NOW)]
        answer = _answer(_holder(manage=False))
        assert answer["sources"]["integrations"] == "absent"
        assert _mine(answer) == []
        assert bell["calls"] == []

    @pytest.mark.parametrize("off", ["guide", "link"])
    def test_with_a_flag_off_there_is_no_item_and_no_read(self, bell, off):
        bell["rows"] = [mcp.LinkDown("tally-office", "", mcp.LINK_NEEDS_PAIRING, NOW)]
        bell[off] = False
        answer = _answer(_holder())
        # The asks are off too, so the whole source is dark.
        assert answer["sources"]["integrations"] == "absent"
        assert bell["calls"] == []

    def test_the_link_rows_do_not_ride_the_studio_flags_of_the_asks(self, bell, monkeypatch):
        from gateway.connections import attention

        async def no_asks(org, *, limit=attention.OPEN_ASKS_LIMIT):
            return []

        monkeypatch.setattr(attention, "open_asks", no_asks)
        bell["rows"] = [mcp.LinkDown("tally-office", "", mcp.LINK_NEEDS_PAIRING, NOW)]
        assert len(_mine(_answer(_holder()))) == 1
        bell["studio"] = True
        assert len(_mine(_answer(_holder()))) == 1

    def test_the_kind_is_an_admin_kind_of_the_needs_order(self):
        assert shell.KIND_ORDER["connection_attention"] == shell.KIND_ORDER["connection_broken"] + 1
        assert "connection_attention" in shell.YIELDING_KINDS
        assert shell.NEWEST_FIRST["connection_attention"] is False
        assert shell.REGISTRY["integrations"].permission == "integrations:manage"
        from gateway.reach import classes

        assert classes.REACH_CLASS["connection_attention"] == "none"


# ── The Connections row reads the same rule ────────────────────────────────


class TestTheConnectionsRow:
    def _console(self, monkeypatch, servers: list[mcp.StoredServer], *, guide: bool = True,
                 polled: datetime | None = None) -> dict[str, Any]:
        from gateway.routes import integrations_connections as console

        async def list_servers(org: str) -> list[mcp.StoredServer]:
            return servers

        async def view(org: str, srv: Any, now: float | None = None) -> mcp.LinkView:
            return mcp.LinkView(code=mcp.LINK_NO_POLL, polled_at=polled, copy_at=None)

        async def shown(org: str, srv: Any, now: float | None = None) -> None:
            return None

        async def states(org: str, entries: Any, now: Any = None) -> dict[str, mcp.LinkDown]:
            return {srv.name: mcp.LinkDown(srv.name, "", mcp.LINK_NOT_POLLING, at)
                    for srv, at, _first in entries}

        monkeypatch.setattr(mcp, "list_servers", list_servers)
        monkeypatch.setattr(mcp, "link_view", view)
        monkeypatch.setattr(mcp, "link_display_state", shown)
        monkeypatch.setattr(mcp, "link_down_states", states)
        monkeypatch.setattr(console, "connect_guide_allowed", lambda org: guide)
        user = _holder()
        return {r.detail["name"]: r for r in asyncio.run(console._mcp_rows(ORG, user))}

    def test_a_row_that_needs_an_admin_carries_the_state(self, monkeypatch):
        rows = self._console(monkeypatch, [_srv("quiet")], polled=NOW - timedelta(hours=5))
        assert rows["quiet"].link_attention == mcp.LINK_NOT_POLLING
        # The stored facts of LNK-4c stay as they were.
        assert (rows["quiet"].status, rows["quiet"].last_error) == ("error", mcp.LINK_NO_POLL)

    def test_the_guide_flag_off_carries_no_state(self, monkeypatch):
        rows = self._console(monkeypatch, [_srv("quiet")], guide=False,
                             polled=NOW - timedelta(hours=5))
        assert rows["quiet"].link_attention is None
