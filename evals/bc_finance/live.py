"""The live run: a real model answers the 20 questions (task 7229).

It runs the real ``run_agent_stream("orchestrator")`` with the real connector
attach (``_tool_injection._inject_mcp_servers``). So the model gets the real
tool list, the server's instructions and each piece of connector guidance that
the product adds. Three things stand in:

1. The registry read gives one ``link`` row of the kind ``business-central``.
2. The link transport goes to the BC server on 127.0.0.1.
3. The member holds the connector (no database, so no access read).

Redis is in memory. Each card is approved, because each tool only reads.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx

from evals.bc_finance import day as d
from evals.bc_finance.judge import grade
from evals.bc_finance.questions import deciding_first, questions
from evals.bc_finance.reader import NOT_RUN, Result
from evals.bc_finance.server import bc_server, serve_http
from evals.routing import memory_redis
from evals.routing.dataset import MEMBER, ORG
from evals.routing.harness import RoutingHarness

NAME = "business-central"
FIRST_CASE_GUESS_USD = 0.05


class _ToLocal(httpx.AsyncBaseTransport):
    """Send each request of the link client to the local server."""

    def __init__(self, base: str) -> None:
        self._base = httpx.URL(base)
        self._inner = httpx.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url.copy_with(
            scheme=self._base.scheme, host=self._base.host, port=self._base.port
        )
        headers = {**request.headers, "host": f"{self._base.host}:{self._base.port}"}
        out = httpx.Request(request.method, url, headers=headers, content=await request.aread())
        return await self._inner.handle_async_request(out)

    async def aclose(self) -> None:
        await self._inner.aclose()


class BcHarness(RoutingHarness):
    def __init__(self, url: str, *, rules: bool = True) -> None:
        super().__init__(live=True)
        self.url, self.rules = url, rules

    def __enter__(self) -> BcHarness:
        super().__enter__()
        from acb_common import get_settings
        from gateway import outbound_guard
        from gateway.connections import mcp
        from orchestrator import _tool_injection as ti

        mp = self._mp
        self.redis = memory_redis.install(mp)
        settings = get_settings()
        mp.setattr(settings, "maf_mcp_orgs", ORG, raising=False)
        mp.setattr(settings, "connected_systems_orgs", ORG, raising=False)
        # The rules and the guide of task 7241, which this run must prove.
        mp.setattr(settings, "connector_answer_rules_orgs", ORG if self.rules else "", raising=False)

        async def servers_for_org(org: str, **_kw: Any) -> list[Any]:
            return [
                mcp.StoredServer(
                    name=NAME, label="Business Central", description="", transport="link",
                    url="", agent_scope=("*",), enabled=True, header_names=(),
                    connector={"kind": "business-central"}, connection_id=str(uuid.uuid4()),
                    organization_id=org, read_only_key=True,
                )
            ] if org == ORG else []

        async def client_for(_server: Any, **_kw: Any) -> httpx.AsyncClient:
            return httpx.AsyncClient(transport=_ToLocal(self.url), timeout=60.0)

        real_maf_servers = ti._maf_servers
        mp.setattr(mcp, "servers_for_org", servers_for_org)
        mp.setattr(outbound_guard, "client_for", client_for)
        mp.setattr(ti, "_link_member_present", lambda *_a: True)
        mp.setattr(ti, "_maf_servers", lambda servers, _auth: real_maf_servers(servers, None))
        return self


def _approve(_record: Any, _value: dict[str, Any]) -> str:
    return "APPROVE"


def _tool_texts(events: list[dict[str, Any]]) -> str:
    return "\n".join(
        json.dumps(e.get("result") or e.get("content") or "")
        for e in events if e.get("type") == "TOOL_CALL_RESULT"
    )


async def live(
    ids: set[str] | None, *, tier: str, budget_usd: float, rules: bool = True
) -> list[Result]:
    from evals.one_assistant_measure.run import call_row
    from evals.routing import shell

    day = d.build()
    results: list[Result] = []
    spent, worst = 0.0, FIRST_CASE_GUESS_USD
    with bc_server(day) as server, serve_http(server) as url:
        descriptions = json.dumps([t.description for t in await server.list_tools()])
        with BcHarness(url, rules=rules) as harness:
            for q in deciding_first(questions(day)):
                if ids and q.id not in ids:
                    continue
                if spent + worst > budget_usd:
                    results.append(Result(q.id, NOT_RUN, "the budget is spent"))
                    continue
                mark = len(harness.model_calls)
                record = await harness.drive(
                    q.words, shell.system_context(None, guide=False), member=MEMBER, org=ORG,
                    tier=tier, on_card=_approve, timeout=240.0,
                )
                cost = sum(call_row(c)["cost_usd"] for c in harness.model_calls[mark:])
                spent, worst = spent + cost, max(worst, cost)
                verdict, note = grade(
                    q, record.answer, descriptions + _tool_texts(record.events), record.error or ""
                )
                calls = ", ".join(n for n, _a in record.tool_calls) or "no tool"
                results.append(Result(
                    q.id, verdict, f"{note} [{calls}] ${cost:.4f}".strip(), answer=record.answer))
                # At once: a run that breaks keeps the answers that are paid.
                print(results[-1].in_full(), flush=True)
    print(f"cost USD {spent:.4f} of the budget USD {budget_usd:.2f}, tier {tier}, "
          f"answer rules {'on' if rules else 'off'}")
    return results
