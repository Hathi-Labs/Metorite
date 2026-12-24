"""MCP-G13 (task 1062) — a task link of the MCP edge names its organization.

A member with several accounts in one browser opens a task link. With no
``org``, the page reads the task as the active account and says "Task not
found". MT-1k ("Org-aware links") switches the account for a link with
``?org=``. Database-free. The fakes are those of the edge suites.

The fence of each rule, as a mutation of ``agent_edge/tools.py``:

* ``task_url`` drops ``org``. Each test of :class:`TestEachResult`.
* The org comes from the task row, or from a value that one call leaves for
  the next. ``test_the_org_is_that_of_the_connection_never_of_the_row`` and
  ``test_two_connections_at_once_get_their_own_org``.
* ``org_link`` adds a value that is not a UUID.
  ``test_an_unknown_org_gives_the_link_with_no_org``.
"""
# F811: a pytest fixture is imported, then named as a parameter.
# ruff: noqa: F811
from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from agent_edge import tools

from tests.unit import test_mcp_edge_protocol as p
from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w

# The fixtures of the two fakes: reads, then writes.
from tests.unit.test_mcp_edge_claim import edge, redis_fake  # noqa: F401
from tests.unit.test_mcp_edge_protocol import armed, gateway, store  # noqa: F401

APP = "https://app.metorite.com"
OTHER_ORG = "99999999-2222-4333-8444-555555555555"
OTHER = "other-token"


@pytest.fixture(autouse=True)
def _app_url(monkeypatch):
    monkeypatch.setattr(get_settings(), "app_public_url", APP)


def _link(task_id: str, org: str) -> str:
    return f"{APP}/projects?task={task_id}&org={org}"


def _structured(result: dict[str, Any]) -> dict[str, Any]:
    assert result["isError"] is False, result
    return result["structuredContent"]


async def _read(name: str, arguments: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return _structured(await p._tool(name, arguments, **kw))


async def _write(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return _structured(await w._tool(name, arguments))


class TestEachResult:
    """Each tool result that carries a task link holds ``org``."""

    @pytest.mark.parametrize("tool", ["get_task", "get_task_context"])
    async def test_the_reads_of_one_task(self, armed, tool):
        body = await _read(tool, {"task_id": p.T_ONE})
        assert body["task"]["url"] == _link(p.T_ONE, p.ORG)

    async def test_the_waiting_link_of_get_task(self, armed):
        armed.gateway.task_rows[p.T_ONE]["waiting_on_person"] = True
        body = await _read("get_task", {"task_id": p.T_ONE})
        assert body["work_stage"]["waiting_link"] == _link(p.T_ONE, p.ORG)

    async def test_create_task_and_its_replay(self, edge):
        args = {"project_id": w.PROJECT, "title": "t", "idempotency_key": "org-link-key-0001"}
        first = await _write("create_task", args)
        again = await _write("create_task", args)
        assert (first["created"], again["created"]) == (True, False)
        for body in (first, again):
            assert body["task"]["url"] == _link(tw.NEW, w.ORG)

    async def test_update_task(self, edge):
        body = await _write("update_task", {"task_id": w.TASK, "title": "x",
                                            "expected_version": w.V1})
        assert body["task"]["url"] == _link(w.TASK, w.ORG)

    async def test_claim_task(self, edge):
        body = await _write("claim_task", {"task_id": w.TASK, "expected_version": w.V1})
        assert body["task"]["url"] == _link(w.TASK, w.ORG)

    async def test_search_company_hits_and_related(self, armed):
        task = p._uuid(9101)
        near = p._uuid(9102)
        hit = {"app": "tasks", "kind": "task", "id": task, "title": "t",
               "href": f"/projects?task={task}"}
        armed.gateway.answers["/search/company"] = (200, {
            "hits": [hit],
            "related": [{**hit, "id": near, "href": f"/projects?task={near}",
                         "from": f"task:{task}", "edge": "task_link"}]})
        body = await _read("search_company", {"query": "acme"})
        assert [h["url"] for h in body["hits"]] == [_link(task, p.ORG)]
        assert [h["url"] for h in body["related"]] == [_link(near, p.ORG)]

    def test_the_card_of_get_entity(self):
        company, task = p._uuid(9105), p._uuid(9101)
        ref = f"company:{company}"
        body = {"rows": [{"app": "crm", "kind": "company", "id": company, "name": "Acme",
                          "href": f"/crm/companies/{company}"}],
                "card": {"of": ref, "loaded": True, "related": [
                    {"app": "tasks", "kind": "task", "id": task, "title": "t",
                     "href": f"/projects?task={task}", "from": ref, "edge": "task_link"}]}}
        card = tools.entity_card(body, frozenset({"tasks", "crm"}), p.ORG)["card"]
        assert [r["url"] for r in card["related"]] == [_link(task, p.ORG)]
        # A link that is not a task link stays as it was.
        assert card["record"]["url"] == f"{APP}/crm/companies/{company}"


class TestTheSourceOfTheOrg:
    """R5: the org is that of the token row, and of this call only."""

    async def test_the_org_is_that_of_the_connection_never_of_the_row(self, armed):
        row = armed.gateway.task_rows[p.T_ONE]
        row["organization_id"] = OTHER_ORG
        row["description"] = f"{APP}/projects?task={p.T_ONE}&org={OTHER_ORG}"
        body = await _read("get_task", {"task_id": p.T_ONE})
        assert body["task"]["url"] == _link(p.T_ONE, p.ORG)

    async def test_two_connections_at_once_get_their_own_org(self, armed):
        """One process serves both. The gateway holds each answer back, so the
        two calls run over each other."""
        armed.store.tokens[OTHER] = replace(
            p._lookup(connection=p.OTHER_CONN), organization_id=OTHER_ORG)
        armed.gateway.delay = 0.05
        one, two, three = await asyncio.gather(
            _read("get_task", {"task_id": p.T_ONE}),
            _read("get_task", {"task_id": p.T_ONE}, token=OTHER),
            _read("get_task", {"task_id": p.T_ONE}))
        assert one["task"]["url"] == three["task"]["url"] == _link(p.T_ONE, p.ORG)
        assert two["task"]["url"] == _link(p.T_ONE, OTHER_ORG)
        assert armed.gateway.max_in_flight > 1

    # The bearer check refuses a token row with no organization UUID, so no
    # tool call can reach this case. The builder still holds the rule.
    @pytest.mark.parametrize("org", [None, "", "org-a", f"{OTHER_ORG}&task=x",
                                     f"{OTHER_ORG}\n"])
    def test_an_unknown_org_gives_the_link_with_no_org(self, org):
        assert tools.task_url(p.T_ONE, org) == f"{APP}/projects?task={p.T_ONE}"
