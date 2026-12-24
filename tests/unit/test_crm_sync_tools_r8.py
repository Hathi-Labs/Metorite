"""R8 (P-3h, task 3958): the Zoho connection and sync tools of the CRM agent,
on the real ``/crm`` router and a real database.

Five tools of ``apps/agents/agent-crm/agents.py``, each through the tool
transport, as the member, on the app role, with two organizations:

1. ``crm_set_module_sync``: the module on the card is the key of the hold
   entry that the route writes in ``crm_settings.sync_holds``. Org B keeps no
   entry.
2. ``crm_sync_now``: the card names the credits of the health read, and the
   run row that the route writes reads only the module of the card. The test
   replaces ``scheduler.spawn``, so no run starts and nothing calls Zoho. Org B
   gets no run.
3. A member who is no admin gets words and no card, and no row changes.
4. The three reads answer from the real routes, and print no token.

No test touches a real Zoho connection (CLAUDE.md §3a rule 3). The connection
row of the seed has no blob.

Mutation: build a card from the arguments of the model, or send another key
-> the card and the rows differ -> red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._crm_agent_fakes import approve, load_agent_module
from tests.unit.test_crm_answer_first_r8 import _through_the_crm
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    mirror,
    module_row,
    q_env,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_M = load_agent_module("crm_assistant_sync_tools_r8")

TOKEN = "t3958-test-internal-token-0123456789abcdef"


@pytest.fixture
def sy(q_env):
    """Both orgs in Mirror mode with a live connection row (no blob) and the
    generic module Invoices. The run rows go after the test."""
    p = q_env
    for org in (p.org_a, p.org_b):
        mirror(p, org, [module_row("Invoices", singular="Invoice")])
    yield p
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            c.execute(text("DELETE FROM crm_sync_runs WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


@pytest.fixture
def no_run(monkeypatch):
    """``scheduler.spawn`` records the handle and runs nothing, so no test
    calls Zoho."""
    from gateway.crm_sync import scheduler

    handles: list[Any] = []
    monkeypatch.setattr(scheduler, "spawn", lambda handle: handles.append(handle))
    return handles


async def _as_tool(p: Any, user: Any, monkeypatch: Any, fn: Any) -> Any:
    async def run() -> Any:
        monkeypatch.setattr(_M, "_current_user_email", lambda: user.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", TOKEN)
        return await fn()

    return await _through_the_crm(p, user, monkeypatch, run)


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        return list(c.execute(text(sql), params))


def _holds(p: Any, org: str) -> dict[str, Any]:
    [row] = _q(p, "SELECT sync_holds FROM crm_settings WHERE organization_id = "
                  "CAST(:o AS uuid)", o=org)
    return dict(row.sync_holds or {})


async def test_the_hold_card_names_the_key_that_the_route_writes(
    sy, app_engine, monkeypatch,
) -> None:
    p = sy
    admin = _user(p.org_a)
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch,
                         lambda: _M.crm_set_module_sync("Invoices", False))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert cards[0]["title"] == "Hold the module «Invoices» from the scheduled sync?"
    assert "field Module: the module «Invoices»" in context
    assert "field Scheduled sync: on → off" in context
    holds = _holds(p, p.org_a)
    assert set(holds) == {"module:Invoices"}, holds
    assert holds["module:Invoices"]["held"] is True
    assert holds["module:Invoices"]["by"] == "admin"
    assert _holds(p, p.org_b) == {}
    assert out == "The scheduled sync holds the module «Invoices» now. Its records here stay."

    # And back on: the same entry, held false.
    out = await _as_tool(p, admin, monkeypatch,
                         lambda: _M.crm_set_module_sync("module:Invoices", True))
    assert "field Scheduled sync: off → on" in cards[1]["context"], out
    assert _holds(p, p.org_a)["module:Invoices"]["held"] is False


async def test_the_sync_now_card_names_the_run_that_the_route_starts(
    sy, app_engine, monkeypatch, no_run,
) -> None:
    p = sy
    admin = _user(p.org_a)
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_sync_now("deals"))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert cards[0]["title"] == "Sync Deals from Zoho now?"
    assert "field Zoho credits: 0 of " in context
    assert "field Modules: only Deals, also when it is held" in context
    assert out.startswith("A Zoho sync run started."), out
    [handle] = no_run
    assert handle.org == p.org_a and handle.only == frozenset({"deals"})
    runs = _q(p, "SELECT organization_id::text AS org, status, counts FROM crm_sync_runs "
                 "WHERE organization_id = ANY(CAST(:o AS uuid[]))", o=[p.org_a, p.org_b])
    assert [(r.org, r.status) for r in runs] == [(p.org_a, "running")]
    assert runs[0].counts["run_only"] == {"deals": 1}


async def test_a_member_who_is_no_admin_gets_words_and_no_row_changes(
    sy, app_engine, monkeypatch, no_run,
) -> None:
    p = sy
    member = _user(p.org_a, admin=False)
    cards = approve(monkeypatch)

    started = await _as_tool(p, member, monkeypatch, lambda: _M.crm_sync_now())
    held = await _as_tool(p, member, monkeypatch,
                          lambda: _M.crm_set_module_sync("deals", False))

    assert cards == [] and no_run == []
    assert started.startswith("Only a CRM admin can start a Zoho sync."), started
    assert held.startswith("Only a CRM admin can change the Zoho sync."), held
    assert _holds(p, p.org_a) == {}
    assert _q(p, "SELECT id FROM crm_sync_runs WHERE organization_id = CAST(:o AS uuid)",
              o=p.org_a) == []
    # The connection and the status stay open to each member of the CRM.
    read = await _as_tool(p, member, monkeypatch, lambda: _M.crm_zoho_connection())
    assert "Zoho: connected." in read and "CRM mode: mirror." in read, read


async def test_the_three_reads_answer_from_the_real_routes(
    sy, app_engine, monkeypatch, no_run,
) -> None:
    p = sy
    admin = _user(p.org_a)
    approve(monkeypatch)
    assert (await _as_tool(p, admin, monkeypatch, lambda: _M.crm_sync_status())
            ) == "No Zoho sync has run yet."
    await _as_tool(p, admin, monkeypatch, lambda: _M.crm_sync_now())
    status = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_sync_status())
    assert status.startswith("The Zoho sync is running now."), status
    health = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_sync_health())
    assert "Running now: yes." in health, health
    assert "Zoho credits: 0 of " in health
    assert "(API name «Invoices», mirrored)" in health
    connection = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_zoho_connection())
    for out in (status, health, connection):
        assert "token" not in out.lower() and "secret" not in out.lower(), out
