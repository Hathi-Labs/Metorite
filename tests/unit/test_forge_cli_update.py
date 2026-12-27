"""CLI-3b (task 6654, ``metorite_forge.md`` §20.6): "Update now" for a coding
CLI, the part that needs no database. The R8 half is
``test_forge_cli_update_r8.py``.

**The mutations (R7).** ``B`` is ``routes/box_health.py`` and ``F`` is
``routes/foreman_sync.py``.

* H1. ``B`` :func:`is_person` tests ``agent`` only.
  ``test_only_a_person_is_a_person``.
* H2. ``F`` :func:`_update_order` lets the fault through.
  ``test_a_fault_of_the_update_never_loses_a_start_order``.
* H3. ``B`` :func:`_machine` writes the two keys with the flag off.
  ``test_with_the_flag_off_a_row_is_as_before``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_auth.access import SERVICE_ACCESS, legacy_access
from acb_auth.roles import AgentScope, SandboxScope, UserContext, UserRole
from acb_common import get_settings
from agent_edge import tools
from fastapi import HTTPException
from gateway.routes import box_health, foreman_sync
from gateway.routes.projects.forge_checks import cli_updates_open, forge_cli_update_allowed

from tests.unit.test_foreman_wire import GOOD
from tests.unit.test_forge_cli_versions import ORG_A, ORG_B, _row

AT = datetime(2026, 12, 23, tzinfo=UTC)


def _order_row(**over: Any) -> SimpleNamespace:
    base = {**vars(_row([{"agent": "claude", "version": "2.1.357"}])),
            "cli_updates": ["claude"], "cli_order_agent": None, "cli_order_result": None,
            "cli_order_at": None, "cli_state": None, "foreman_silent": False}
    return SimpleNamespace(**{**base, **over})


def test_the_flag_is_per_org_off_by_default_and_needs_the_read_flag(monkeypatch) -> None:
    assert get_settings().forge_cli_update_orgs == ""
    monkeypatch.setattr(get_settings(), "forge_cli_orgs", "*")
    assert not forge_cli_update_allowed(ORG_A) and not cli_updates_open(ORG_A)
    monkeypatch.setattr(get_settings(), "forge_cli_update_orgs", ORG_A)
    assert forge_cli_update_allowed(ORG_A) and cli_updates_open(ORG_A)
    assert not forge_cli_update_allowed(ORG_B) and not forge_cli_update_allowed(None)
    monkeypatch.setattr(get_settings(), "forge_cli_orgs", "")
    assert forge_cli_update_allowed(ORG_A) and not cli_updates_open(ORG_A)


def test_with_the_flag_off_a_row_is_as_before() -> None:
    row = _order_row()
    assert not {"cli_update", "cli_can_update"} & set(box_health._machine(row, True, True))
    on = box_health._machine(row, clis_on=True, updates_on=True, may_update=True)
    assert set(on) - set(box_health._machine(row, clis_on=True)) == {
        "cli_update", "cli_can_update"}
    assert on["cli_update"] is None and on["cli_can_update"] == ["claude"]


@pytest.mark.parametrize(("over", "may", "keys"), [
    ({}, True, ["claude"]),
    ({}, False, []),
    ({"cli_updates": None}, True, []),
    ({"cli_updates": []}, True, []),
    ({"cli_updates": ["codex", "custom:x"]}, True, []),
    ({"foreman_silent": True}, True, []),
    ({"cli_state": "waiting", "cli_order_agent": "claude", "cli_order_at": AT}, True, []),
    ({"cli_state": "running", "cli_order_agent": "claude", "cli_order_at": AT}, True, []),
    ({"cli_state": "lost", "cli_order_agent": "claude", "cli_order_at": AT}, True, ["claude"]),
])
def test_what_a_caller_can_update_now(over, may, keys) -> None:
    out = box_health._machine(_order_row(**over), updates_on=True, may_update=may)
    assert out["cli_can_update"] == keys


def test_the_row_holds_the_last_order_and_no_id() -> None:
    row = _order_row(cli_state="ended", cli_order_agent="claude", cli_order_result="updated",
                     cli_order_at=AT, cli_order_id="secret-id")
    assert box_health._machine(row, updates_on=True)["cli_update"] == {
        "agent": "claude", "state": "ended", "result": "updated", "at": AT.isoformat()}


def test_the_mcp_tool_does_not_give_the_two_keys() -> None:
    """§20.6. ``list_agent_machines`` and the Foreman screen read this shape."""
    wire = box_health._machine(_order_row(), clis_on=True, updates_on=True, may_update=True)
    (box,) = tools.agent_machines({"machines": [wire]})["machines"]
    assert "clis" in box and not {"cli_update", "cli_can_update"} & set(box)


_MEMBER = {"email": "a@example.com", "role": UserRole.EMPLOYEE}
_AGENT = AgentScope(connection_id="c")


@pytest.mark.parametrize(("user", "person"), [
    (UserContext(**_MEMBER, access=legacy_access("executive")), True),
    # The internal caller with no member. It holds every permission.
    (UserContext(email="system:internal", role=UserRole.AGENT, access=SERVICE_ACCESS), False),
    # The legacy fallback gives a service caller the permission.
    (UserContext(**_MEMBER, access=legacy_access("agent")), False),
    (UserContext(email="a@example.com", role=UserRole.AGENT,
                 access=legacy_access("executive")), False),
    (UserContext(**_MEMBER, access=legacy_access("executive"), agent=_AGENT), False),
    (UserContext(**_MEMBER, access=legacy_access("executive"), run_agent="agent-x"), False),
    (UserContext(**_MEMBER, access=legacy_access("executive"),
                 sandbox=SandboxScope(run_id="r", thread_id="t", phase="run")), False),
    (UserContext(email=None, role=UserRole.EMPLOYEE, access=legacy_access("executive")), False),
])
async def test_only_a_person_is_a_person(monkeypatch, user, person) -> None:
    """Each caller here holds ``admin:settings:manage``, so the permission
    alone would let each one press."""
    assert user.has_permission("admin:settings:manage")
    assert box_health.is_person(user) is person
    monkeypatch.setattr(box_health, "cli_updates_open", lambda _org: True)
    if person:
        await box_health._cli_update_gate(user)
        return
    with pytest.raises(HTTPException) as refused:
        await box_health._cli_update_gate(user)
    assert refused.value.status_code == 403
    assert refused.value.detail["error"] == "member_only"


async def test_with_the_flag_off_the_gate_is_404_for_each_caller() -> None:
    for user in (UserContext(**_MEMBER, access=legacy_access("executive")),
                 UserContext(**_MEMBER, agent=_AGENT)):
        with pytest.raises(HTTPException) as refused:
            await box_health._cli_update_gate(user)
        assert refused.value.status_code == 404


@pytest.mark.parametrize("bad", [
    {}, {"agent": "codex"}, {"agent": None}, {"agent": ["claude"]},
    {"agent": "claude", "version": "2.1.0"}, {"agent": "claude", "organization_id": ORG_A}])
def test_the_body_names_one_known_cli_and_nothing_else(bad) -> None:
    with pytest.raises(ValueError):
        box_health.CliUpdateIn.model_validate(bad)


def test_no_agent_reaches_the_route() -> None:
    """Branch 0 refuses a pair that no list names."""
    pair = ("POST", f"{agent_oauth.BOX_MACHINES_ROUTE}/{{connection_id}}/cli-update")
    assert pair not in agent_oauth.MCP_WRITE_ROUTES and pair not in agent_oauth.BOX_WRITE_ROUTES
    assert pair[1] in [r.path for r in box_health.machines_router.routes]


# ── The order of the steps of a sync ────────────────────────────────────────


@pytest.fixture
def steps(monkeypatch) -> SimpleNamespace:
    """:func:`foreman_sync` with each step faked. ``ran`` holds the order."""
    ws = SimpleNamespace(ran=[], fault=None, seen=None)
    start = [{"start_id": "s"}]

    async def store(_payload: Any, *, foreman: Any, **_: Any) -> None:
        ws.ran.append("report")
        ws.seen = foreman

    class _Session:
        async def __aenter__(self) -> None:
            ws.ran.append("open")

        async def __aexit__(self, *_: Any) -> None:
            ws.ran.append("commit")

    async def orders(*_: Any, **__: Any) -> dict[str, Any]:
        ws.ran.append("orders")
        return {"start": start, "stop": []}

    async def take(**given: Any) -> dict[str, str]:
        ws.ran.append("update")
        ws.given = given
        if ws.fault:
            raise ws.fault
        return {"order_id": "o", "agent": "claude"}

    monkeypatch.setattr(foreman_sync, "store_report", store)
    monkeypatch.setattr(foreman_sync, "_tenant_session", _Session)
    monkeypatch.setattr(foreman_sync.agent_run_starts, "sync_orders", orders)
    monkeypatch.setattr(foreman_sync, "take_cli_update", take)
    monkeypatch.setattr(foreman_sync, "current_tenant", lambda: ORG_A)
    monkeypatch.setattr(get_settings(), "forge_cli_orgs", "*")
    monkeypatch.setattr(get_settings(), "forge_cli_update_orgs", "*")
    return ws


async def _sync(**over: Any) -> dict[str, Any]:
    payload = foreman_sync.ForemanSyncIn.model_validate({**GOOD, **over})
    user = UserContext(email="A@example.com", role=UserRole.EMPLOYEE, agent=AgentScope(
        connection_id="c1", scopes=(agent_oauth.BOX_RUNNER,),
        actor_via=f"{agent_oauth.BOX_STAMP_PREFIX}pc"))
    return await foreman_sync.foreman_sync(payload, user)


async def test_the_update_is_taken_last(steps) -> None:
    out = await _sync(cli_updates=["claude"])
    assert steps.ran == ["report", "open", "orders", "commit", "update"]
    assert out["update"] == [{"order_id": "o", "agent": "claude"}]
    assert steps.given == {"connection_id": "c1", "member": "a@example.com",
                           "keys": ["claude"]}


async def test_a_fault_of_the_update_never_loses_a_start_order(steps) -> None:
    """The start orders are already ``taken``, so the answer must go."""
    steps.fault = RuntimeError("the slot broke")
    out = await _sync(cli_updates=["claude"])
    assert out == {"start": [{"start_id": "s"}], "stop": [],
                   "wait_s": agent_oauth.FOREMAN_WAIT_S}


@pytest.mark.parametrize("off", ["forge_cli_orgs", "forge_cli_update_orgs"])
async def test_with_a_flag_off_the_answer_is_as_before(steps, monkeypatch, off) -> None:
    """The report still goes to the store, with its result."""
    monkeypatch.setattr(get_settings(), off, "")
    oid = str(uuid.uuid4())
    out = await _sync(cli_updates=["claude"], cli_update={
        "order_id": oid, "state": "ended", "result": "updated"})
    assert set(out) == {"start", "stop", "wait_s"} and "update" not in steps.ran
    assert steps.seen.cli_updates == ["claude"]
    assert steps.seen.cli_update == {"order_id": oid, "state": "ended", "result": "updated"}
    assert steps.seen.stamp.startswith(agent_oauth.BOX_STAMP_PREFIX)


async def test_a_machine_that_did_not_agree_costs_no_query(monkeypatch) -> None:
    def never() -> None:
        raise AssertionError("no session opens")

    monkeypatch.setattr(box_health, "_tenant_session", never)
    for keys in ([], ["codex"]):
        assert await box_health.take_cli_update(
            connection_id="c", member="a@example.com", keys=keys) is None


def test_no_refusal_says_foreman_or_order() -> None:
    """UX-5 (§11.1)."""
    for _status, words in box_health.CLI_UPDATE_REFUSED.values():
        assert "foreman" not in words.lower() and "order" not in words.lower()
