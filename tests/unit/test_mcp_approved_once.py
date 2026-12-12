"""Task 6229, PR 2 (item 38): "approved once" for an MCP operation.

Owner, 2026-12-12: "if the MCP was already approved once, there is no need for
continuously asking for reading approval. have this for all orgs." A member who
approves a card for one operation of one server gets no card for that operation
for 30 days. The member can withdraw it in Settings.

R7 fences named here (``mcp-approved-once``):

* (a) the second call of an approved operation runs with no card;
* (b) another operation, another member and another server identity ask;
* (c) "always confirm" asks every time, reads nothing and stores nothing;
* (d) a denied card stores nothing;
* (e) an expired and a withdrawn approval ask;
* (f) a fault of the store asks, and a fault of the write never stops the call;
* (g) a run with no member, and a run that refuses cards, never read the store;
* (h) the logs never hold the label.

The SQL of the store runs against a real database in
``tests/unit/test_mcp_approvals_r8.py``.

Run: ``uv run pytest tests/unit/test_mcp_approved_once.py -q``.
"""
# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import get_settings
from acb_common._log import bind_run_context, clear_run_context
from acb_common.db import bind_tenant, release_tenant
from orchestrator import _maf_mcp, executor, mcp_approvals

from tests.unit.test_mcp_op_class import (  # noqa: F401 - autouse fixtures come in by import
    ORG,
    URL,
    WRITE_HINTS,
    _clean,
    _Describe,
    _flag_on_and_marked,
    _fn,
    _fresh_loggers,
    _json,
    _owner,
    _Ran,
    cache,
)

ALICE, BOB = "alice@approved-once.test", "bob@approved-once.test"


class _Store:
    """A dict in place of the table, with the active test of the SQL."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self.reads = 0
        self.writes = 0
        self.fail_read = False
        self.fail_write = False

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def remember(org: str, member: str, owner: Any, server: str,
                           operation: str, label: str = "") -> bool:
            self.writes += 1
            if self.fail_write:
                return False
            self.rows[(org, member, mcp_approvals.identity_hash(owner), operation)] = {
                "server": server, "label": label, "withdrawn": False,
                "expires": datetime.now(UTC) + timedelta(days=mcp_approvals.TTL_DAYS)}
            return True

        async def is_remembered(org: str, member: str, owner: Any, operation: str,
                                server: str = "") -> bool:
            self.reads += 1
            if self.fail_read:
                return False
            row = self.rows.get((org, member, mcp_approvals.identity_hash(owner), operation))
            return bool(row and not row["withdrawn"] and row["expires"] > datetime.now(UTC))

        monkeypatch.setattr(mcp_approvals, "remember", remember)
        monkeypatch.setattr(mcp_approvals, "is_remembered", is_remembered)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> _Store:
    held = _Store()
    held.install(monkeypatch)
    return held


@pytest.fixture(autouse=True)
def _member_run():
    """A verified member runs. Each test may bind another."""
    bind_run_context(user=ALICE, member_verified=True)
    yield
    clear_run_context()


@contextlib.contextmanager
def _tenant():
    token = bind_tenant(ORG)
    try:
        yield
    finally:
        release_tenant(token)


async def _run(call: Any, owner: Any, arguments: dict[str, Any], *, member: bool = True,
               answer: str = "APPROVE", gate: Any = None) -> tuple[_Ran, list[dict[str, Any]], list[dict[str, Any]]]:
    """One call through the real gate. A card gets *answer*."""
    gate = gate or _maf_mcp.McpPermissionGate(tools=[owner], member_present=member)
    ran = _Ran()
    ctx = SimpleNamespace(function=call, arguments=dict(arguments), result=None)
    cards: list[dict[str, Any]] = []
    queue: asyncio.Queue[Any] = asyncio.Queue()
    token = executor._active_run_queue.set(queue)
    try:
        with _tenant(), structlog.testing.capture_logs() as logs:
            task = asyncio.create_task(gate.process(ctx, ran))
            while not task.done():
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait({task, getter}, timeout=5,
                                             return_when=asyncio.FIRST_COMPLETED)
                if not done:
                    raise AssertionError("the gate hung")
                if getter in done:
                    event = getter.result()
                    if event and event.get("name") == "confirmation_requested":
                        cards.append(event["value"])
                        executor._pending_user_input[event["value"]["request_id"]].set_result(
                            {"answer": answer})
                else:
                    getter.cancel()
            await task
    finally:
        executor._active_run_queue.reset(token)
    return ran, cards, logs


def _confirm(logs: list[dict[str, Any]]) -> list[str]:
    return [e["outcome"] for e in logs if e["event"] == "mcp.confirm"]


def _write_server(**kw: Any) -> tuple[Any, Any]:
    return _owner(_Describe(_json(method="POST", writes=True, summary="Update a field team")), **kw)


# ── (a) the second call runs with no card ───────────────────────────────────


async def test_a_approve_once_then_the_same_operation_needs_no_card(cache, store) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    ran, cards, logs = await _run(call, owner, args)
    assert (ran.count, len(cards)) == (1, 1)
    assert _confirm(logs) == ["approved"]
    assert store.writes == 1
    (key,) = store.rows
    assert key[1:] == (ALICE, mcp_approvals.identity_hash(owner), "field_team_update")
    assert store.rows[key]["label"] == "Update a field team"
    ran, cards, logs = await _run(call, owner, args)
    assert (ran.count, cards) == (1, [])
    assert _confirm(logs) == ["remembered"]
    (call_line,) = [e for e in logs if e["event"] == "mcp.call"]
    assert call_line["outcome"] == "ok"


# ── (b) the cases that ask ──────────────────────────────────────────────────


async def test_b_another_operation_still_asks(cache, store) -> None:
    call, owner = _write_server()
    await _run(call, owner, {"operation_id": "field_team_update"})
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_delete"})
    assert (ran.count, len(cards)) == (1, 1)
    assert _confirm(logs) == ["approved"]
    assert len(store.rows) == 2


async def test_b_another_member_asks(cache, store) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    await _run(call, owner, args)
    bind_run_context(user=BOB, member_verified=True)
    ran, cards, _ = await _run(call, owner, args)
    assert (ran.count, len(cards)) == (1, 1)
    assert {k[1] for k in store.rows} == {ALICE, BOB}


async def test_b_a_changed_server_identity_asks(cache, store) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    await _run(call, owner, args)
    call2, moved = _write_server(url="https://mcp.elsewhere.test/mcp")
    _, cards, _ = await _run(call2, moved, args)
    assert len(cards) == 1
    call3, other_row = _write_server(connection_id="row-2")
    _, cards, _ = await _run(call3, other_row, args)
    assert len(cards) == 1, "a link row with the same URL but another registry row asks"


async def test_b_a_tool_of_another_name_keys_on_the_tool_name(cache, store) -> None:
    from agent_framework import FunctionTool

    fn = FunctionTool(
        name="shaurrya-app_send_invoice", func=lambda **_k: "ran", description="d",
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": "send_invoice"})
    owner = SimpleNamespace(
        name="shaurrya-app", url=URL, _functions=[fn],
        _ws8c_tool_meta={"send_invoice": _maf_mcp.ToolMeta(hints=WRITE_HINTS, description="x")})
    _, cards, _ = await _run(fn, owner, {"invoice": "1"})
    assert len(cards) == 1
    assert {k[3] for k in store.rows} == {"send_invoice"}
    ran, cards, _ = await _run(fn, owner, {"invoice": "2"})
    assert (ran.count, cards) == (1, [])


async def test_b_an_argument_cannot_name_the_member_or_the_org(cache, store) -> None:
    call, owner = _write_server()
    await _run(call, owner, {"operation_id": "field_team_update",
                             "member": BOB, "organization_id": "other"})
    ((org, member, _identity, _op),) = store.rows
    assert (org, member) == (ORG, ALICE)


# ── (c) always confirm ──────────────────────────────────────────────────────


async def test_c_always_confirm_asks_every_time_and_stores_nothing(cache, store) -> None:
    call, owner = _write_server(always=True)
    args = {"operation_id": "field_team_update"}
    for _ in range(2):
        _, cards, _ = await _run(call, owner, args)
        assert len(cards) == 1
    assert (store.rows, store.reads, store.writes) == ({}, 0, 0)


async def test_c_a_row_of_before_does_not_open_an_always_confirm_server(cache, store) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    await _run(call, owner, args)
    call2, strict = _write_server(always=True)
    _, cards, _ = await _run(call2, strict, args)
    assert len(cards) == 1


# ── (d) a denied card ───────────────────────────────────────────────────────


async def test_d_a_denied_card_stores_nothing(cache, store) -> None:
    call, owner = _write_server()
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_update"},
                                  answer="DENY")
    assert (ran.count, len(cards)) == (0, 1)
    assert _confirm(logs) == ["denied"]
    assert (store.rows, store.writes) == ({}, 0)


# ── (e) expired and withdrawn ───────────────────────────────────────────────


@pytest.mark.parametrize("change", [
    {"withdrawn": True},
    {"expires": datetime.now(UTC) - timedelta(seconds=1)},
], ids=["withdrawn", "expired"])
async def test_e_a_withdrawn_or_expired_approval_asks(cache, store, change) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    await _run(call, owner, args)
    for row in store.rows.values():
        row.update(change)
    _, cards, _ = await _run(call, owner, args)
    assert len(cards) == 1


async def test_e_a_new_approval_after_a_withdraw_runs_again_with_no_card(cache, store) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    await _run(call, owner, args)
    for row in store.rows.values():
        row["withdrawn"] = True
    await _run(call, owner, args)
    ran, cards, _ = await _run(call, owner, args)
    assert (ran.count, cards) == (1, [])


def test_e_the_ttl_is_thirty_days() -> None:
    assert mcp_approvals.TTL_DAYS == 30


# ── (f) a fault of the store ────────────────────────────────────────────────


async def test_f_a_fault_of_the_read_asks(cache, store) -> None:
    call, owner = _write_server()
    args = {"operation_id": "field_team_update"}
    await _run(call, owner, args)
    store.fail_read = True
    ran, cards, _ = await _run(call, owner, args)
    assert (ran.count, len(cards)) == (1, 1)


async def test_f_a_fault_of_the_write_never_stops_the_call(cache, store) -> None:
    call, owner = _write_server()
    store.fail_write = True
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_update"})
    assert (ran.count, len(cards)) == (1, 1)
    assert _confirm(logs) == ["approved"]


class _Boom:
    def __call__(self, org: str) -> Any:
        raise RuntimeError("database down")


async def test_f_the_real_functions_fail_closed_and_swallow(monkeypatch) -> None:
    monkeypatch.setattr(mcp_approvals, "_session", _Boom())
    owner = SimpleNamespace(url=URL)
    assert await mcp_approvals.is_remembered(ORG, ALICE, owner, "op") is False
    assert await mcp_approvals.remember(ORG, ALICE, owner, "srv", "op", "label") is False


# ── (g) no member, no card channel ──────────────────────────────────────────


async def test_g_a_run_with_no_member_never_reads_the_store(cache, store) -> None:
    call, owner = _write_server()
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_update"}, member=False)
    assert (ran.count, len(cards)) == (0, 0)
    assert (store.reads, store.writes, store.rows) == (0, 0, {})


async def test_g_an_unverified_member_never_reads_the_store(cache, store) -> None:
    clear_run_context()
    bind_run_context(user=ALICE, member_verified=False)
    call, owner = _write_server()
    await _run(call, owner, {"operation_id": "field_team_update"})
    assert (store.reads, store.writes) == (0, 0)


async def test_g_a_run_that_refuses_cards_never_reads_the_store(cache, store, monkeypatch) -> None:
    monkeypatch.setattr(_maf_mcp, "_refuses_cards", lambda: True)
    call, owner = _write_server()
    await _run(call, owner, {"operation_id": "field_team_update"})
    assert (store.reads, store.writes, store.rows) == (0, 0, {})


# ── (h) the logs ────────────────────────────────────────────────────────────


class _Session:
    def __init__(self) -> None:
        self.params: list[dict[str, Any]] = []

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *_a: Any) -> None:
        return None

    async def execute(self, _sql: Any, params: dict[str, Any]) -> Any:
        self.params.append(params)
        return SimpleNamespace(first=lambda: object())


async def test_h_the_log_lines_hold_no_label_and_cut_the_server_and_operation(monkeypatch) -> None:
    import logging

    saved = structlog.get_config()
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.DEBUG))
    monkeypatch.setattr(mcp_approvals, "_log", structlog.get_logger("test"))
    session = _Session()
    monkeypatch.setattr(mcp_approvals, "_session", lambda _org: session)
    owner = SimpleNamespace(url=URL)
    try:
        with structlog.testing.capture_logs() as logs:
            assert await mcp_approvals.remember(
                ORG, ALICE, owner, "s" * 300, "o" * 300, "SECRET LABEL " + "x" * 400)
            assert await mcp_approvals.is_remembered(ORG, ALICE, owner, "o" * 300, server="s" * 300)
    finally:
        structlog.configure(**saved)
    events = [e for e in logs if e["event"].startswith("mcp.approval_")]
    assert [e["event"] for e in events] == ["mcp.approval_remembered", "mcp.approval_used"]
    for e in events:
        assert "SECRET LABEL" not in str(e)
        assert len(e["server"]) == len(e["operation"]) == mcp_approvals.LOG_CUT
    assert len(session.params[0]["label"]) == mcp_approvals.LABEL_MAX
    assert session.params[0]["member"] == ALICE


def test_the_store_stays_dark_of_flags() -> None:
    """The owner asked for all orgs, so no flag names this store."""
    import inspect

    assert "get_settings" not in inspect.getsource(mcp_approvals)
    assert get_settings() is not None
