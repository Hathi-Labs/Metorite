"""API-10c-S (task 5435): a ``spawn_subagents`` job may name ``api_read``.

Spec: ``project-docs/specs/api_connections.md`` §2.4 and the API-10c-S row of
§5. The chat run adds the API tools that attached to ``run_tools``
(``executor.run_agent_stream``), so ``subagent_contract.parse_jobs`` lets a
job name them. The worker run asks the one gate of the API tools again
(``_tool_injection._api_run_gate``) through ``_inject_job_api_tools``, as the
parent's verified member, in the parent's org.

The end-to-end tests drive the REAL ``run_agent_stream`` of a native parent
that holds ``spawn_subagents``, the REAL spawn tool, the REAL
``_run_sub_agent_streaming`` and ``run_agent`` of the REAL worker agent. Only
the two model wires, the row store, Redis and the API wire are fakes
(``_api_call_fakes``). No request leaves the box. The R8 half is
``tests/unit/test_spawn_api_tools_r8.py``.

Mutation table. Each mutation was made by hand, and the named test failed.

| # | Mutation | Test that fails |
|---|---|---|
| S1 | the stream path drops the API names from ``run_tools`` | ``test_a_job_that_names_api_read_runs_as_the_member_and_returns_rows`` |
| S2 | ``_assemble_batch_agents`` skips ``_inject_job_api_tools`` | ``test_a_job_that_names_api_read_runs_as_the_member_and_returns_rows`` |
| S3 | ``_inject_job_api_tools`` skips ``_api_run_gate`` | ``test_the_worker_never_widens_the_parent`` |
| S4 | ``_inject_job_api_tools`` serves an agent that is not the worker | ``test_the_worker_never_widens_the_parent`` |
| S5 | ``read_for`` drops the class check | ``test_a_class_b_or_c_op_is_refused_also_one_added_later`` |
| S6 | the registry drops ``api_read`` | ``test_the_registry_marks_the_three_tools_read_only`` |
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from acb_auth import build_access
from acb_common import bind_run_context, clear_run_context, get_settings
from acb_skills import agent_tools as at
from acb_skills import server_brief
from acb_skills import subagent_contract as sc
from acb_skills.tool_annotations import get_annotations
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from gateway.connections import mcp_tools
from gateway.connections.api.template import Operation
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from orchestrator import _tool_injection as ti
from orchestrator import api_tools, executor

from tests.unit import _api_call_fakes as f
from tests.unit._maf_mcp_fakes import native_agent
from tests.unit._native_maf_harness import (
    REPO_ROOT,
    ScriptedModel,
    _a_tenant,  # noqa: F401 — a fixture, used by name
    load_agent_module,
    parse_frames,
    text_turn,
    tool_turn,
)
from tests.unit._subagent_harness import WORKER_DIR, WireModel, completion

ORG = "org-native-maf-probe"  # the tenant of ``_a_tenant``
PARENT = "apis-config"
PARENT_DIR = "apps/agents/agent-apis-config"
READ_ARGS = json.dumps({"connection": "zoho_books", "op": "list_invoices", "args": {}})
ITEMS = json.dumps({"items": [{"value": "1 invoice", "kind": "quoted", "source": "api_read"}]})
NO_TOOL_LINE = "this chat has no tool 'api_read', and a sub-agent gets only tools of this chat."


# ── The harness ─────────────────────────────────────────────────────────────


def _authorizer(perms: list[str] | None = None) -> Any:
    """A grant check of the shape of ``executor._integration_authorizer``."""
    access = build_access(perms if perms is not None else f.ADMIN_PERMS)

    def _authorized(service: str) -> bool:
        return access.has(f"integrations:use:{service}")

    _authorized.has_permission = access.has  # type: ignore[attr-defined]
    return _authorized


def _flags(monkeypatch: pytest.MonkeyPatch, *, chat: str = ORG) -> None:
    """The spawn flag, ``API_CHAT_ORGS`` and the brief block for :data:`ORG`."""
    monkeypatch.setattr(get_settings(), "spawn_subagents_orgs", ORG, raising=False)
    monkeypatch.setattr(get_settings(), "api_chat_orgs", chat, raising=False)
    monkeypatch.setattr(get_settings(), "connected_systems_orgs", "*", raising=False)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, _a_tenant) -> Iterator[SimpleNamespace]:  # noqa: F811
    """One Zoho Books row of :data:`ORG`, a fake wire, a fake Redis, and the
    flags on. The authorizer of every run is the admin's."""
    rows, wire, raw = f.hermetic(monkeypatch)
    rows.put(ORG, f.credential())
    _flags(monkeypatch)
    authz = _authorizer()

    async def _authorizer_of_run(*_a: Any, **_k: Any) -> Any:
        return authz

    monkeypatch.setattr(executor, "_integration_authorizer", _authorizer_of_run)
    sc._SPAWNS.clear()
    yield SimpleNamespace(rows=rows, wire=wire, redis=raw)
    clear_run_context()
    server_brief.set_api_attached([], [])


def _wired(agent: Any, handler: Any) -> Any:
    oc = agent.client.client  # the AsyncOpenAI under the MAF client
    oc._client = httpx.AsyncClient(transport=httpx.MockTransport(handler),
                                   event_hooks=oc._client.event_hooks)
    return agent


class _Load:
    """What ``executor.load_agent`` gives back: the parent or the worker.

    The parent is the real agent of :data:`PARENT_DIR`, with the spawn tool in
    its own pool, as the orchestrator holds it for an org of the flag."""

    def __init__(self, name: str, parent: ScriptedModel, worker: WireModel,
                 built: dict[str, list[Any]]) -> None:
        self.agent_name = name
        rel = WORKER_DIR if name == sc.WORKER_NAME else PARENT_DIR
        self.agent_dir = REPO_ROOT / rel
        self.config = json.loads((self.agent_dir / "config.json").read_text(encoding="utf-8"))
        self._parent, self._worker, self._built = parent, worker, built

    def build_agents(self) -> list[Any]:
        if self.agent_name == sc.WORKER_NAME:
            agent = _wired(load_agent_module(WORKER_DIR).build_agents()[0], self._worker)
        else:
            agent = _wired(load_agent_module(PARENT_DIR).build_agents()[0], self._parent)
            agent.default_options["tools"].append(at.spawn_subagents)
        self._built.setdefault(self.agent_name, []).append(agent)
        return [agent]

    def cleanup(self) -> None:
        return None

    def __enter__(self) -> _Load:
        return self

    def __exit__(self, *_a: Any) -> bool:
        return False


def _drive(monkeypatch: pytest.MonkeyPatch, jobs: list[dict[str, Any]], worker: WireModel,
           *, session_user: str | None = f.ADMIN) -> SimpleNamespace:
    """One chat turn of the parent: it calls ``spawn_subagents`` with *jobs*,
    and then answers "done". Returns the parent model, the events and the
    agents that each run built."""
    import asyncio

    from gateway.routes import agent as routes_agent

    parent = ScriptedModel([
        tool_turn(sc.SPAWN_TOOL, json.dumps({"jobs": json.dumps(jobs)})),
        text_turn("done"),
    ])
    built: dict[str, list[Any]] = {}
    monkeypatch.setattr(executor, "load_agent",
                        lambda name, *a, **k: _Load(name, parent, worker, built))
    monkeypatch.setattr(executor, "build_integrations", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(executor, "record", lambda *a, **k: None)
    monkeypatch.setattr(routes_agent, "_load_dynamic_agents", lambda: [])

    async def _collect() -> list[str]:
        return [line async for line in executor.run_agent_stream(
            PARENT, {"message": "How many invoices are open?"},
            run_id="run-api10cs", thread_id="thread-api10cs", think_mode="auto",
            shows_cards=True, session_user=session_user)]

    events = parse_frames(asyncio.run(_collect()))
    return SimpleNamespace(parent=parent, events=events, built=built)


def _spawn_answer(run: SimpleNamespace) -> str:
    """The text that ``spawn_subagents`` gave the parent model."""
    out = [str(m.get("content")) for body in run.parent.bodies
           for m in body.get("messages") or [] if m.get("role") == "tool"]
    assert out, [e.get("type") for e in run.events]
    return out[-1]


def _tool_results(wire: WireModel) -> list[str]:
    return [str(m.get("content")) for body in wire.bodies
            for m in body.get("messages") or [] if m.get("role") == "tool"]


def _limiter(raw: f.FakeRedis, member: str) -> int:
    """The calls in the member's window of the API limiter."""
    part = mcp_tools._member_part(member)
    return sum(int(v) for k, v in raw.data.items()
               if ":rate:m:" in k and part in k and str(v).isdigit())


def _budget(raw: f.FakeRedis) -> int:
    """The calls in the daily budget of the connections (``api_egress.spend_day``)."""
    from gateway.connections import api_egress
    from gateway.routes import api_connections as routes

    return sum(int(v) for k, v in raw.data.items()
               if routes.BUDGET_NAMESPACE in k
               and api_egress.MEMBER_BUDGET_NAMESPACE not in k
               and str(v).isdigit())


# ── The registry ────────────────────────────────────────────────────────────


def test_the_registry_marks_the_three_tools_read_only() -> None:
    """The registry is the one source of the risk hints of the three tools,
    and it agrees with the risk note on each function."""
    tools = api_tools.build_tools(api_tools.Binding(org="o", member="m", has=lambda _p: False))
    for tool in tools:
        hints = get_annotations(tool.name)
        assert hints is not None and hints["read_only"] is True, tool.name
        assert hints == tool.func.__tool_risk__, tool.name
        assert sc.annotated_read_only(tool.name)
    assert get_annotations(api_tools.READ_TOOL)["open_world"] is True


# ── (a) and (d): the production path, end to end ───────────────────────────


def test_a_job_that_names_api_read_runs_as_the_member_and_returns_rows(
        world, monkeypatch) -> None:
    """The parent's ``run_tools`` holds ``api_read``, so the job passes the
    contract. The worker holds ``api_read`` as the parent's member, reads one
    page through the gate, and the rows reach it. The member limiter and the
    daily budget each count the one read."""
    worker = WireModel([completion(calls=[(api_tools.READ_TOOL, READ_ARGS)]),
                        completion(text=ITEMS)])
    limiter_before, budget_before = _limiter(world.redis, f.ADMIN), _budget(world.redis)
    run = _drive(monkeypatch, [{"job": "Count the open invoices of zoho_books.",
                                "tools": [api_tools.READ_TOOL], "tier": "fast"}], worker)
    answer = _spawn_answer(run)
    assert "did not run" not in answer, answer
    assert "1 invoice" in answer, answer
    # The worker held api_read, and no other API tool, in its first request.
    assert api_tools.READ_TOOL in worker.tool_names(0), worker.tool_names(0)
    assert not {api_tools.FIND_TOOL, api_tools.DESCRIBE_TOOL} & set(worker.tool_names(0))
    (result,) = _tool_results(worker)
    assert "invoice_id" in result and "<<<MCP RESULT" in result, result
    (sent,) = world.wire.sent
    assert sent.headers["Authorization"].endswith(f.S_ACCESS)
    # (d) The spawned read is the member's call, and the budget binds it.
    assert _limiter(world.redis, f.ADMIN) == limiter_before + 1
    assert _budget(world.redis) == budget_before + 1
    for value in f.SENTINELS:
        assert value not in answer and value not in result


# ── (b): the class gate is read at the call ─────────────────────────────────


def test_a_class_b_or_c_op_is_refused_also_one_added_later(world, monkeypatch) -> None:
    """A job may not name an op as a tool. And a worker that holds
    ``api_read`` cannot run a class B or C op through it, also when the op
    joins the catalog after the parent run started, and an admin approved
    it. The route reads the class at the call, so no request leaves."""
    writer = Operation(name="create_invoice", method="POST", path="/books/v3/invoices",
                       cls="B", title="Make one invoice.", always_confirm=True)
    deleter = Operation(name="delete_invoice", method="DELETE",
                        path="/books/v3/invoices/{invoice_id}", cls="C",
                        title="Delete one invoice.", path_shapes=(("invoice_id", "id"),),
                        always_confirm=True)
    later = f.with_op(f.with_op(ZOHO_BOOKS, writer), deleter)

    def _add_later(index: int) -> None:
        if index == 0:  # the worker's first model call: the parent run started before
            f.use_template(monkeypatch, later)
            world.rows.put(ORG, f.credential(template=later))  # an admin approved it

    calls = [(api_tools.READ_TOOL, json.dumps({"connection": "zoho_books", "op": op,
                                                "args": args}))
             for op, args in (("create_invoice", {}), ("delete_invoice", {"invoice_id": "1"}))]
    worker = _HookedWire([completion(calls=calls), completion(text=ITEMS)], _add_later)
    run = _drive(monkeypatch, [
        {"job": "Read the invoices.", "tools": [api_tools.READ_TOOL]},
        {"job": "Make an invoice.", "tools": ["create_invoice"]},
        {"job": "Delete an invoice.", "tools": ["delete_invoice"]},
    ], worker)
    answer = _spawn_answer(run)
    assert "Job 2 (\"Make an invoice.\") did not run: this chat has no tool " \
        "'create_invoice'" in answer, answer
    assert "Job 3 (\"Delete an invoice.\") did not run: this chat has no tool " \
        "'delete_invoice'" in answer, answer
    results = _tool_results(worker)
    assert results == [api_tools.OP_NOT_FOUND_TEXT] * 2, results
    assert world.wire.sent == []


class _HookedWire(WireModel):
    """A :class:`WireModel` that runs *hook* with the index of each request
    before it answers."""

    def __init__(self, replies: list[dict[str, Any]], hook: Any) -> None:
        super().__init__(replies)
        self.hook = hook

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.hook(len(self.bodies))
        return super().__call__(request)


# ── (c): no member or the gate off means no API tool ───────────────────────


@pytest.mark.parametrize("case", ["no-member", "chat-flag-off"])
def test_no_member_or_the_gate_off_refuses_the_job_as_today(world, monkeypatch, case) -> None:
    """With no verified member, or with ``API_CHAT_ORGS`` off, the parent
    holds no API tool. The job gets the same line as before API-10c-S, and
    no worker starts."""
    session_user: str | None = f.ADMIN
    if case == "no-member":
        session_user = None
    else:
        _flags(monkeypatch, chat="")
    worker = WireModel([completion(text=ITEMS)])
    run = _drive(monkeypatch, [{"job": "Count the invoices.",
                                "tools": [api_tools.READ_TOOL]}], worker,
                 session_user=session_user)
    answer = _spawn_answer(run)
    assert f'Job 1 ("Count the invoices.") did not run: {NO_TOOL_LINE}' in answer, answer
    assert worker.bodies == [] and world.wire.sent == []
    assert sc.WORKER_NAME not in run.built


# ── The worker step alone: it never widens the parent ──────────────────────


async def _worker_step(agent_name: str, tools: tuple[str, ...], **kw: Any) -> tuple[Any, Any]:
    agent = native_agent()
    with artifact_context_scope():
        bind_artifact_context(run_id="run-step", agent_name=agent_name)
        sc.bind_job(sc.Job(number=1, job="Read.", tools=tools, tier="fast"))
        kw.setdefault("organization_id", ORG)
        kw.setdefault("is_authorized", _authorizer())
        kw.setdefault("batch_thread", False)
        kw.setdefault("no_egress", False)
        held = await ti._inject_job_api_tools([agent], agent_name, frozenset({"web_search"}),
                                              **kw)
    return agent, held


def _api_names(agent: Any) -> set[str]:
    return {getattr(t, "name", "") for t in agent.default_options.get("tools") or []
            } & set(api_tools.TOOL_NAMES)


async def test_the_worker_never_widens_the_parent(world, monkeypatch) -> None:
    """The worker gets an API tool only for a job that names it, only when
    the one gate passes, and only the names of the job. Every other agent,
    and every run that the gate refuses, keeps its tools."""
    bind_run_context(user=f.ADMIN, member_verified=True)
    agent, held = await _worker_step(sc.WORKER_NAME, (api_tools.READ_TOOL,))
    assert _api_names(agent) == set(api_tools.TOOL_NAMES)  # the attach adds the three
    assert held == {"web_search", api_tools.READ_TOOL}  # the job names one
    # Another agent, a job with no API tool, and each refusal of the gate.
    for name, tools, kw in [
        ("orchestrator", (api_tools.READ_TOOL,), {}),
        (sc.WORKER_NAME, ("web_search",), {}),
        (sc.WORKER_NAME, (api_tools.READ_TOOL,), {"no_egress": True}),
        (sc.WORKER_NAME, (api_tools.READ_TOOL,), {"batch_thread": True}),
        (sc.WORKER_NAME, (api_tools.READ_TOOL,), {"is_authorized": None}),
        (sc.WORKER_NAME, (api_tools.READ_TOOL,), {"is_authorized": lambda _s: True}),
    ]:
        agent, held = await _worker_step(name, tools, **kw)
        assert _api_names(agent) == set() and held == {"web_search"}, (name, tools, kw)
    # A member who is not verified, and a flag that turned off.
    clear_run_context()
    bind_run_context(user=f.ADMIN, member_verified=False)
    agent, held = await _worker_step(sc.WORKER_NAME, (api_tools.READ_TOOL,))
    assert _api_names(agent) == set() and held == {"web_search"}
    clear_run_context()
    bind_run_context(user=f.ADMIN, member_verified=True)
    _flags(monkeypatch, chat="")
    agent, held = await _worker_step(sc.WORKER_NAME, (api_tools.READ_TOOL,))
    assert _api_names(agent) == set() and held == {"web_search"}


async def test_the_chat_attach_gives_the_names_that_attached(world) -> None:
    """``_inject_api_connections`` gives the three names when the tools
    attach, and nothing when the gate refuses."""
    bind_run_context(user=f.ADMIN, member_verified=True)
    names = await ti._inject_api_connections(native_agent(), PARENT, organization_id=ORG,
                                             is_authorized=_authorizer())
    assert names == frozenset(api_tools.TOOL_NAMES)
    assert await ti._inject_api_connections(native_agent(), PARENT, organization_id=ORG,
                                            is_authorized=None) == frozenset()


def test_the_source_adds_the_names_on_both_paths() -> None:
    """The stream path adds the names to ``run_tools`` before the bind, and
    the batch assembly passes ``job_api`` for a delegated run only."""
    src = Path(executor.__file__).read_text(encoding="utf-8")
    assert "_run_tools = frozenset(_run_tools) | _api_names" in src
    assert "if _parent_ctx.get(\"run_id\") else None" in src
    assert src.count("_inject_job_api_tools(") == 1
