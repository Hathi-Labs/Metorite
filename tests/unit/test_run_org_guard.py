"""Task 4348 slice 2b-1 (task 4922): the org of a detached run, before the keys move.

Owning spec: ``project-docs/specs/saas_multitenancy.md`` MT-1e, the block
"Slice 2b". Each test names the acceptance row that it fences (R7).

Slice 2b-2b (task 4923) moved the run keys of ``stream_relay`` under
``cc:<org>:``. So org B reads ``idle`` on the run keys of a live run of org
A, because B reads its own keys. The checks of slice 2b-1 must hold EVEN
WHEN ``run_liveness.run_control_verdict`` reads ``idle``. The tests that use
the ``relay`` fixture force that answer, as a second layer behind the holder
of design G. The tests with NO forced verdict are in
``test_run_org_guard_design_g.py`` and ``test_run_control_tenant.py``.

* Row 1: a start with no org raises ``RunOrgMissing`` as its FIRST
  statement. It writes no key and never runs the generator. The run route
  and ``/copilot/chat`` answer a refusal, never the direct stream.
* Row 3: ``cancel_run`` of org B, and a control command of org B, never
  reach the local task of org A.
* Row 4: the same org supersedes, stops and steers as before.
* Row 5: the holder ``cc:runowner`` lives as long as ``cc:active``, and it
  goes when the run ends. Slice 2b-2a: its EXPIRE goes out at most once a
  minute.
* Slice 2b-2a (task 5003): the org is a required keyword of each threaded
  function, each production call names it, and ``cancel_run`` has no
  unchecked default.

The real Redis half of row 3 (two processes, one pub/sub channel) is in
``test_tenant_keys_real_redis.py``. Row 2 is design G only, and its fence is
``test_run_org_guard_design_g.py``.

Hermetic: no SQL changes, so no database (R8 does not apply).
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
from pathlib import Path
from typing import Any

import pytest

stream_relay = pytest.importorskip("orchestrator.stream_relay")
run_liveness = pytest.importorskip("orchestrator.run_liveness")
steer = pytest.importorskip("orchestrator.steer")

# Fixtures, resolved by name (F401 and F811 otherwise). ``world`` is the
# route harness of ``test_steer_follow_up``: the REAL run route, with only
# the edges faked.
from tests.unit.test_chat_deploy_recovery import (  # noqa: E402
    _FakeRedis,
    fake_redis,  # noqa: F401
)
from tests.unit.test_steer_follow_up import _body, world  # noqa: E402, F401

_ORG_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaa4922"
_ORG_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbb4922"
_TID = "t-4922"
_ALICE = "alice@a.test"
_REPO = Path(__file__).resolve().parents[2]
#: The real starter, read before any fixture fakes it.
_REAL_RUN_DETACHED = stream_relay.run_detached


class _Log:
    """A stand-in for ``stream_relay._log`` that keeps each warning."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def warning(self, event: str, **kw: Any) -> None:
        self.lines.append((event, kw))

    info = exception = warning


@pytest.fixture
def relay(fake_redis, monkeypatch):  # noqa: F811
    """The shared fake raw Redis, no heartbeat loop, and a verdict that
    reads ``idle`` (the state after the cutover of slice 2b-2)."""

    async def _idle(_tid: str, _org: Any) -> str:
        return run_liveness.RUN_IDLE

    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "run_control_verdict", _idle)
    steer._PENDING_GUIDANCE.clear()
    steer._SEEN_STEER_IDS.clear()
    steer._CLOSED.clear()
    yield fake_redis
    steer._PENDING_GUIDANCE.clear()
    steer._SEEN_STEER_IDS.clear()
    steer._CLOSED.clear()


async def _start(org: str, *, actor: str = _ALICE, hold: asyncio.Event | None = None):
    """A real detached run of *org* on ``_TID`` that waits on *hold*."""
    gate = hold or asyncio.Event()

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "r1"}\n\n'
        await gate.wait()

    return await stream_relay.start_detached(
        _TID, _gen(), tee=True, actor=actor, source="chat",
        organization_id=org, record={"runId": f"run-{org[:4]}"},
    )


async def _settle(task: asyncio.Task) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# ---------------------------------------------------------------------------
# Row 1: no org, no run
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("org", [None, ""])
def test_row1_a_start_with_no_org_refuses_first_and_writes_nothing(relay, monkeypatch, org):
    """``RunOrgMissing`` is a ``SupersedeRefused``. It raises before any
    read or write: no key, no task, no token, no applier, and the generator
    never starts. The log line says ``refused=true``. Red when the guard
    moves below the first await, or when it is gone."""
    log = _Log()
    monkeypatch.setattr(stream_relay, "_log", log)
    ran: list[str] = []
    # The guard is the FIRST statement, so the start never asks for a
    # client: not for a read and not for a write.
    asked: list[str] = []

    async def _no_client():
        asked.append("client")
        return relay

    monkeypatch.setattr(stream_relay, "_get_client", _no_client)

    async def _gen():
        ran.append("started")
        yield 'data: {"type": "RUN_STARTED"}\n\n'

    async def _go(fn):
        if fn is stream_relay.start_detached:
            await fn(_TID, _gen(), actor=_ALICE, organization_id=org)
        else:
            async for _ in fn(_TID, _gen(), actor=_ALICE, organization_id=org):
                pass

    for fn in (stream_relay.start_detached, stream_relay.run_detached):
        with pytest.raises(stream_relay.RunOrgMissing) as caught:
            asyncio.run(_go(fn))
        assert isinstance(caught.value, stream_relay.SupersedeRefused)
    assert ran == [], "the generator ran"
    assert asked == [], "the start read Redis before the guard"
    assert relay.store == {}, f"a refused start wrote {sorted(relay.store)}"
    assert stream_relay._DETACHED_TASKS == {}
    assert stream_relay._DETACHED_ORGS == {}
    assert stream_relay._RUN_TOKENS == {}
    assert stream_relay._LOCAL_CONTROL_HANDLERS == {}
    assert ("stream_relay.detached_run_missing_org",
            {"thread_id": _TID, "source": None, "refused": True}) in log.lines


#: Task 4348 slice 2b-2a (task 5003): each function of the two relay
#: modules that reads or writes a run key that slice 2b-2b moves under
#: ``cc:<org>:`` (the 2b-2 audit §1a), and each function that reaches one.
_THREADED_RELAY = (
    "push_event", "push_sse_event", "replay_events",
    "subscribe_events", "mark_active", "get_run_actor", "get_run_source",
    "get_run_floor", "mark_inactive", "keep_parked_stream", "parked_end_of",
    "stream_head_ms", "is_active", "touch_active", "latest_step",
    "stream_head", "stream_exists", "cancel_run",
    # Slice 2b-2b: the listener hears the channel of the run's org only.
    "_control_listener", "_start_control_listener",
)
_THREADED_LIVENESS = (
    "claim_run", "run_liveness", "claim_recovery", "release_recovery",
    "_keep_claim", "_start_keeper", "recovery_in_progress", "wait_out_recovery",
    "claim_dead_run", "_dead_run_snapshot", "interrupt_run",
)


def test_row1_the_org_is_a_required_keyword_of_each_threaded_function():
    """A caller that forgets the org fails at once (no silent default).

    Slice 2b-1 made the org a required keyword of the starters and of the
    control bus. Slice 2b-2a (task 5003, acceptance row 1) adds each
    function of ``_THREADED_RELAY`` and ``_THREADED_LIVENESS``, and
    ``cancel_run`` loses its unchecked default (row 2, owner answer
    70025e60). Red when a keyword goes, or when a default comes back."""
    fns = [
        stream_relay.start_detached, stream_relay.run_detached,
        stream_relay.dispatch_control, stream_relay.publish_control,
        stream_relay.register_control_command, stream_relay._apply_control_local,
    ]
    fns += [getattr(stream_relay, n) for n in _THREADED_RELAY]
    fns += [getattr(run_liveness, n) for n in _THREADED_LIVENESS]
    for fn in fns:
        param = inspect.signature(fn).parameters["organization_id"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY, fn.__name__
        assert param.default is inspect.Parameter.empty, (
            f"{fn.__name__} has a default org, which hides a missing caller")


_RELAY_MODULES = {"orchestrator.stream_relay": "stream_relay.py",
                  "orchestrator.run_liveness": "run_liveness.py"}


def _relay_bindings(tree: ast.AST, names: set[str], own: bool) -> tuple[set[str], dict[str, str]]:
    """Review P2-3 of slice 2b-2a: the local names of *tree* that reach a
    relay module or one of its functions in *names*.

    A module base: ``stream_relay`` and ``run_liveness`` themselves,
    ``import orchestrator.stream_relay as X``, ``from orchestrator import
    stream_relay as X``, the dotted ``orchestrator.stream_relay``, and a
    plain ``X = stream_relay``. A function: ``from orchestrator.stream_relay
    import f as Y``, a plain ``Y = stream_relay.f``, and the bare name inside
    the module itself (*own*)."""
    bases = {"stream_relay", "run_liveness", *_RELAY_MODULES}
    funcs = {n: n for n in names} if own else {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in _RELAY_MODULES and alias.asname:
                    bases.add(alias.asname)
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if full in _RELAY_MODULES:
                    bases.add(alias.asname or alias.name)
                elif node.module in _RELAY_MODULES and alias.name in names:
                    funcs[alias.asname or alias.name] = alias.name
    for _ in range(2):  # an alias of an alias
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                continue
            target, value = node.targets[0].id, node.value
            if ast.unparse(value) in bases:
                bases.add(target)
            elif (isinstance(value, ast.Attribute) and ast.unparse(value.value) in bases
                  and value.attr in names):
                funcs[target] = value.attr
            elif isinstance(value, ast.Name) and value.id in funcs:
                funcs[target] = funcs[value.id]
    return bases, funcs


def _production_calls(names: set[str]) -> list[tuple[str, int, str, ast.Call]]:
    """Each call under ``apps/`` and ``packages/`` of a function in *names*
    of ``orchestrator.stream_relay`` or ``orchestrator.run_liveness``.
    :func:`_relay_bindings` resolves the aliases, so ``import
    orchestrator.stream_relay as _sr`` does not go around the fence."""
    out: list[tuple[str, int, str, ast.Call]] = []
    for root in ("apps", "packages"):
        for path in (_REPO / root).rglob("*.py"):
            rel = path.relative_to(_REPO).as_posix()
            text = path.read_text(encoding="utf-8-sig")
            own = any(rel.endswith(f"orchestrator/orchestrator/{f}")
                      for f in _RELAY_MODULES.values())
            if not own and "stream_relay" not in text and "run_liveness" not in text:
                continue
            tree = ast.parse(text)
            bases, funcs = _relay_bindings(tree, names, own)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                name = None
                if isinstance(f, ast.Name) and f.id in funcs:
                    name = funcs[f.id]
                elif (isinstance(f, ast.Attribute) and f.attr in names
                      and ast.unparse(f.value) in bases):
                    name = f.attr
                if name:
                    out.append((rel, node.lineno, name, node))
    return out


def test_row1_each_production_call_names_the_org():
    """Acceptance row 1 of slice 2b-2a: each production call of a threaded
    function names ``organization_id``. The signature test above makes a
    call with no org fail at once. This fence finds such a call before it
    runs. Red when a caller drops the keyword."""
    names = {*_THREADED_RELAY, *_THREADED_LIVENESS}
    calls = _production_calls(names)
    assert len(calls) > 80, f"the scan found only {len(calls)} calls"
    bad = [f"{rel}:{line} {name}" for rel, line, name, node in calls
           if not any(k.arg in ("organization_id", None) for k in node.keywords)]
    assert not bad, f"a call with no org: {bad}"


#: Review F2 of slice 2b-2a: the gateway and ``send_once`` helpers whose
#: signature gained the required org. Many callers sit in an ``except
#: Exception`` that fails open, so a missing org must fail here, before run
#: time. The value is the owning module, by its import path.
_THREADED_HELPERS = {
    "recover_dead_run": "gateway.chat_recovery",
    "card_answer_after_restart": "gateway.chat_recovery",
    "card_answer_from_ask": "gateway.chat_recovery",
    "settle_active_run": "gateway.chat_supersede",
    "_recover_if_dead": "gateway.chat_supersede",
    "_route_incoming_turn": "gateway.routes.agent",
    "_replay_run_events": "gateway.routes.agent",
    "_close_if_dead": "gateway.routes.agent",
    "_replay_ok": "gateway.routes.agent",
    "_refuse_if_another_run_is_active": "gateway.routes.agent",
    "_refuse_if_any_run_is_active": "gateway.routes.agent",
    "_thread_at_rest": "gateway.routes.agent",
    "_send_once_answer": "gateway.routes.agent",
    "_thread_busy": "gateway.routes.whatsapp_channel.bot_run",
    "_stream_run_id": "orchestrator.send_once",
    "_is_stale": "orchestrator.send_once",
}


def _module_file(module: str) -> str:
    """``gateway.routes.agent`` -> ``gateway/routes/agent.py``."""
    return module.replace(".", "/") + ".py"


def _helper_bindings(tree: ast.AST, rel: str) -> tuple[dict[str, str], dict[str, str]]:
    """The names of *tree* that reach a helper of ``_THREADED_HELPERS``:
    a helper name (bare in its own module, or imported with its alias), and
    a name bound to an owning module (``from gateway.routes import agent``)."""
    owners = set(_THREADED_HELPERS.values())
    own = {m for m in owners if rel.endswith("/" + _module_file(m))}
    local = {n: n for n, m in _THREADED_HELPERS.items() if m in own}
    mods: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if full in owners:
                    mods[alias.asname or alias.name] = full
                elif _THREADED_HELPERS.get(alias.name) == node.module:
                    local[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in owners and alias.asname:
                    mods[alias.asname] = alias.name
    return local, mods


def _helper_calls() -> list[tuple[str, int, str, ast.Call]]:
    """Each call under ``apps/`` and ``packages/`` of a name in
    ``_THREADED_HELPERS``, through its owning module only: a bare call in
    that module, a name imported from it (with its alias), or an attribute
    of a name bound to it (``from gateway.routes import agent as x``)."""
    owners = set(_THREADED_HELPERS.values())
    out: list[tuple[str, int, str, ast.Call]] = []
    for root in ("apps", "packages"):
        for path in (_REPO / root).rglob("*.py"):
            rel = path.relative_to(_REPO).as_posix()
            text = path.read_text(encoding="utf-8-sig")
            if not any(m.rsplit(".", 1)[-1] in text for m in owners):
                continue
            tree = ast.parse(text)
            local, mods = _helper_bindings(tree, rel)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                name = None
                if isinstance(f, ast.Name) and f.id in local:
                    name = local[f.id]
                elif (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                      and f.value.id in mods
                      and _THREADED_HELPERS.get(f.attr) == mods[f.value.id]):
                    name = f.attr
                if name:
                    out.append((rel, node.lineno, name, node))
    return out


def test_row1_each_helper_call_names_the_org():
    """Review F2 of slice 2b-2a. Each production call of a helper in
    ``_THREADED_HELPERS`` names ``organization_id=`` itself, and no call
    passes ``**kwargs``, which would hide a missing org. Red when a caller
    drops the keyword, for example ``recover_dead_run`` in
    ``_close_if_dead``."""
    calls = _helper_calls()
    seen = {name for _rel, _line, name, _node in calls}
    missing = set(_THREADED_HELPERS) - seen
    assert not missing, f"the scan found no call of {sorted(missing)}"
    bad = [f"{rel}:{line} {name}" for rel, line, name, node in calls
           if not any(k.arg == "organization_id" for k in node.keywords)
           or any(k.arg is None for k in node.keywords)]
    assert not bad, f"a helper call with no explicit org: {bad}"


def test_row2_the_unchecked_default_of_cancel_run_is_gone():
    """Acceptance row 2 of slice 2b-2a: the name of the unchecked default
    of ``cancel_run`` is absent from each Python file of the tree. Red when
    it comes back."""
    gone = "_ORG_" + "UNCHECKED"
    found = [
        path.relative_to(_REPO).as_posix()
        for root in ("apps", "packages", "tests", "evals", "scripts")
        for path in (_REPO / root).rglob("*.py")
        if gone in path.read_text(encoding="utf-8-sig")
    ]
    assert not found, f"{gone} is in {found}"


def test_row1_the_run_route_answers_a_refusal_for_a_session_with_no_org(world, monkeypatch):  # noqa: F811
    """``POST /agent/run/stream`` with a session that has no org. The REAL
    ``run_detached`` refuses, and the route sends ``run_org_missing``. It
    never falls back to the direct stream, so the agent never runs. Red when
    the route catches ``RunOrgMissing`` as a plain exception."""
    import orchestrator.executor as executor
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes.agent import run_agent_stream_endpoint

    iterated: list[str] = []

    async def _agent_lines():
        iterated.append("agent ran")
        yield 'data: {"type": "RUN_STARTED"}\n\n'

    monkeypatch.setattr(executor, "run_agent_stream", lambda *_a, **_k: _agent_lines())
    monkeypatch.setattr(stream_relay, "run_detached", _REAL_RUN_DETACHED)
    user = UserContext(email=_ALICE, role=UserRole.EMPLOYEE, organization_id=None)
    app = FastAPI()
    app.post("/agent/run/stream")(run_agent_stream_endpoint)
    app.dependency_overrides[get_current_user] = lambda: user
    body = _body("t-no-org", "hello", typed=True)
    with TestClient(app).stream("POST", "/agent/run/stream", json=body) as r:
        text = r.read().decode()
        status = r.status_code
    assert status == 200, text
    events = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]
    assert events, text
    assert {"type": "RUN_ERROR", "code": "run_org_missing"}.items() <= events[-1].items(), events
    assert iterated == [], "the route ran the agent with no org (the direct stream)"
    assert not any(str(k).endswith("active:t-no-org") for k in world.redis.kv)
    assert stream_relay.get_detached_task("t-no-org") is None


def _handlers_of(tree: ast.AST, fn_name: str) -> list[ast.ExceptHandler]:
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == fn_name:
            for inner in ast.walk(node):
                if isinstance(inner, ast.Try) and inner.handlers:
                    return inner.handlers
    raise AssertionError(f"{fn_name} has no try")


def test_row1_copilot_chat_answers_a_refusal_and_not_the_direct_stream():
    """``/copilot/chat`` (``gateway/main.py``) needs the whole MAF stack to
    run, so this fence reads its ``relayed_generator``. ``RunOrgMissing``
    has its own handler. It comes before ``SupersedeRefused`` and before
    ``Exception`` (the direct stream). It sends ``run_org_missing``, returns,
    and never calls ``event_generator``. Red when the handler is gone or
    sits below ``Exception``."""
    src = (_REPO / "apps/services/gateway/gateway/main.py").read_text(encoding="utf-8")
    handlers = _handlers_of(ast.parse(src), "relayed_generator")
    names = [ast.unparse(h.type) if h.type else "" for h in handlers]
    assert names[:4] == [
        "RunOrgMissing", "RunHolderFault", "SupersedeRefused", "Exception"], names
    body = ast.unparse(handlers[0])
    assert "'run_org_missing'" in body and "return" in body
    assert "event_generator" not in body
    # Review F3 of slice 2b-2a: a holder fault has its own answer. It blames
    # nobody, and it never runs the direct stream.
    fault = ast.unparse(handlers[1])
    assert "'run_state_unavailable'" in fault and "return" in fault
    assert "event_generator" not in fault and "participant" not in fault


def test_a_holder_fault_has_its_own_answer_before_the_refusal_in_the_run_route():
    """Review F3 of slice 2b-2a. In ``routes/agent.py``, each ``try`` that
    catches ``SupersedeRefused`` around a run start catches
    ``RunHolderFault`` first, and answers ``run_state_unavailable``. Red
    when a holder fault falls to the "another participant" answer."""
    src = (_REPO / "apps/services/gateway/gateway/routes/agent.py").read_text(
        encoding="utf-8")
    tries = [
        node for node in ast.walk(ast.parse(src))
        if isinstance(node, ast.Try)
        and any(h.type is not None and ast.unparse(h.type) == "RunOrgMissing"
                for h in node.handlers)
    ]
    assert len(tries) == 2, "the stream door and the continuation"
    for node in tries:
        names = [ast.unparse(h.type) if h.type else "" for h in node.handlers]
        assert "RunHolderFault" in names, names
        assert names.index("RunHolderFault") < names.index("SupersedeRefused"), names
        fault = ast.unparse(node.handlers[names.index("RunHolderFault")])
        assert "_HOLDER_FAULT_" in fault and "participant" not in fault


def test_the_run_route_answers_run_state_unavailable_on_a_holder_fault(world, monkeypatch):  # noqa: F811
    """Review F3 of slice 2b-2a. ``POST /agent/run/stream``: the REAL
    ``run_detached`` meets a holder fault (a Redis outage). The route sends
    ``run_state_unavailable`` with a text that blames nobody. The agent never
    runs, and no key is written. Red when the route answers
    ``run_in_progress`` or falls back to the direct stream."""
    import orchestrator.executor as executor
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes.agent import run_agent_stream_endpoint

    iterated: list[str] = []

    async def _agent_lines():
        iterated.append("agent ran")
        yield 'data: {"type": "RUN_STARTED"}\n\n'

    async def _fault(thread_id: str, _org: str, actor: str | None) -> object:
        assert _org == _ORG_A, _org  # B9 (slice 2b-2b): the session's org
        raise stream_relay.RunHolderFault(thread_id, actor or "")

    monkeypatch.setattr(executor, "run_agent_stream", lambda *_a, **_k: _agent_lines())
    monkeypatch.setattr(stream_relay, "run_detached", _REAL_RUN_DETACHED)
    monkeypatch.setattr(stream_relay, "_refuse_start_over_another_org", _fault)
    user = UserContext(email=_ALICE, role=UserRole.EMPLOYEE, organization_id=_ORG_A)
    app = FastAPI()
    app.post("/agent/run/stream")(run_agent_stream_endpoint)
    app.dependency_overrides[get_current_user] = lambda: user
    body = _body("t-holder-fault", "hello", typed=True)
    with TestClient(app).stream("POST", "/agent/run/stream", json=body) as r:
        text = r.read().decode()
        status = r.status_code
    assert status == 200, text
    events = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]
    assert events, text
    assert events[-1] == {
        "type": "RUN_ERROR", "code": "run_state_unavailable",
        "message": "The run state cannot be read now. Try again in a moment.",
    }, events
    assert iterated == [], "the route ran the agent (the direct stream)"
    assert not any(str(k).endswith("active:t-holder-fault") for k in world.redis.kv)
    assert stream_relay.get_detached_task("t-holder-fault") is None


# ---------------------------------------------------------------------------
# Row 3: a Stop or a control command of org B never reaches org A's task
# ---------------------------------------------------------------------------

def test_row3_cancel_run_of_another_org_never_touches_the_local_task(relay):
    """The verdict reads ``idle``. Org B and ``None`` get False, the task of
    org A runs on, no Stop mark is written, and no terminal event lands.
    Org A then stops it. Red when ``cancel_run`` reads only the verdict."""

    async def _go():
        task = await _start(_ORG_A)
        await asyncio.sleep(0.05)
        refused_b = await stream_relay.cancel_run(_TID, organization_id=_ORG_B)
        refused_none = await stream_relay.cancel_run(_TID, organization_id=None)
        await asyncio.sleep(0)
        alive = not task.done()
        active = await stream_relay.is_active(_TID, organization_id=_ORG_A)
        events = [e["type"] for e in await stream_relay.replay_events(_TID, organization_id=_ORG_A)]
        stopped_a = await stream_relay.cancel_run(_TID, organization_id=_ORG_A)
        return refused_b, refused_none, alive, active, events, stopped_a, task.done()

    refused_b, refused_none, alive, active, events, stopped_a, done = asyncio.run(_go())
    assert (refused_b, refused_none) == (False, False)
    assert alive and active
    assert "RUN_FINISHED" not in events, "a refused Stop pushed a terminal event"
    assert f"cc:{_ORG_B}:steer-stopped:{_TID}" not in relay.store
    assert (stopped_a, done) == (True, True), "the same org still stops its run (row 4)"
    assert relay.store.get(f"cc:{_ORG_A}:steer-stopped:{_TID}") == "1"


def test_row3_a_control_command_of_another_org_is_refused(relay, monkeypatch):
    """A steer and a cancel of org B, through ``dispatch_control`` and
    through the listener's ``_apply_control_local``, never reach the run of
    org A. A command with no org touches nothing. Red when the applier
    ignores the org."""

    async def _publish_nowhere(*_a: Any, **_k: Any) -> int:
        # B9 (slice 2b-2b): only the dispatch of org B reaches the publisher.
        assert _k.get("organization_id") == _ORG_B, _k
        return 0

    monkeypatch.setattr(stream_relay, "publish_control", _publish_nowhere)
    monkeypatch.setattr(stream_relay.asyncio, "sleep", _fast_sleep(asyncio.sleep))

    async def _go():
        task = await _start(_ORG_A)
        await asyncio.sleep(0.05)
        out: dict[str, Any] = {}
        steer_b = {"cmd": "steer", "text": "stop the deploy", "author": "carol@b.test"}
        out["steer_b"] = await stream_relay.dispatch_control(
            _TID, steer_b, organization_id=_ORG_B)
        out["steer_b_delivery"] = stream_relay.delivery_of(steer_b)
        out["cancel_b_local"] = stream_relay._apply_control_local(
            _TID, {"cmd": "cancel"}, organization_id=_ORG_B)
        out["cancel_none_local"] = stream_relay._apply_control_local(
            _TID, {"cmd": "cancel"}, organization_id=None)
        none_cmd = {"cmd": "cancel"}
        out["cancel_none"] = await stream_relay.dispatch_control(
            _TID, none_cmd, organization_id=None)
        out["cancel_none_delivery"] = stream_relay.delivery_of(none_cmd)
        await asyncio.sleep(0)
        out["alive"] = not task.done()
        out["buffered"] = steer.has_guidance(_TID)
        out["steer_a"] = await stream_relay.dispatch_control(
            _TID, {"cmd": "steer", "text": "also X", "author": _ALICE},
            organization_id=_ORG_A)
        out["buffered_a"] = steer.has_guidance(_TID)
        await _settle(task)
        return out

    out = asyncio.run(_go())
    assert out["steer_b"] is False and out["steer_b_delivery"] != "applied"
    assert out["cancel_b_local"] is False and out["cancel_none_local"] is False
    assert out["cancel_none"] is False and out["cancel_none_delivery"] == "unacked"
    assert out["alive"] is True, "a command of org B cancelled org A's run"
    assert out["buffered"] is False, "a steer of org B reached org A's run"
    assert out["steer_a"] is True and out["buffered_a"] is True, "row 4: same-org steer"
    assert not any(":control:" in ch for ch, _ in relay.published), \
        "a command with no org was published"


def _fast_sleep(real_sleep):
    """The zero-subscriber retry waits 0.3 s. Keep the test fast."""
    async def _sleep(delay: float, *a: Any, **k: Any) -> Any:
        return await real_sleep(min(delay, 0.01), *a, **k)

    return _sleep


def _channel(org: str, tid: str = _TID) -> str:
    """The wire name of the control channel of a run of *org* (slice 2b-2b)."""
    return f"cc:{org}:control:{tid}"


def test_row3_the_relayed_command_goes_on_the_channel_of_the_callers_org(relay):
    """Slice 2b-2b (task 4923), row B5. ``publish_control`` sends on
    ``cc:<org>:control:<thread>`` of the CALLER's org, and the wire carries
    the command only (no ``_org`` field). A listener of a run of org A
    subscribes to A's channel, so a publish of org B reaches no listener of
    A: the count of B is 0 while A's channel has its listener. With no org,
    nothing is published. Red when the channel loses the org, or when the
    wire field comes back."""

    async def _go():
        relay.subscribers[_channel(_ORG_A)] = 1
        n_b = await stream_relay.publish_control(
            _TID, {"cmd": "cancel", "ack_id": "a1"}, organization_id=_ORG_B)
        n_a = await stream_relay.publish_control(
            _TID, {"cmd": "cancel", "ack_id": "a2", "_org": _ORG_B},
            organization_id=_ORG_A)
        none = await stream_relay.publish_control(
            _TID, {"cmd": "cancel"}, organization_id=None)
        return n_b, n_a, none

    n_b, n_a, none = asyncio.run(_go())
    assert (n_b, n_a, none) == (0, 1, 0)
    assert relay.published == [
        (_channel(_ORG_B), {"cmd": "cancel", "ack_id": "a1"}),
        (_channel(_ORG_A), {"cmd": "cancel", "ack_id": "a2"}),
    ], "the channel lost the org, or the wire kept a field of the org"


# ---------------------------------------------------------------------------
# Row 4: the same org works as before
# ---------------------------------------------------------------------------

def test_row4_a_same_org_supersede_cancels_the_earlier_run_and_takes_the_thread(relay):
    """The token rule of task 3388 holds: the start sets its token BEFORE it
    cancels the run before it. The new task and its org replace the old."""

    async def _go():
        first = await _start(_ORG_A)
        await asyncio.sleep(0.05)
        second = await _start(_ORG_A)
        await asyncio.sleep(0.05)
        out = (first.done(), second.done(), stream_relay._DETACHED_ORGS.get(_TID),
               stream_relay._DETACHED_TASKS.get(_TID) is second)
        await _settle(second)
        await asyncio.sleep(0)
        return (*out, stream_relay._DETACHED_ORGS.get(_TID))

    assert asyncio.run(_go()) == (True, False, _ORG_A, True, None)


def test_row4_the_task_and_its_org_leave_together():
    """``_forget_task`` removes the org only with its own task."""

    async def _go():
        old = asyncio.get_running_loop().create_task(asyncio.sleep(0))
        new = asyncio.get_running_loop().create_task(asyncio.sleep(30))
        stream_relay._DETACHED_TASKS[_TID] = new
        stream_relay._DETACHED_ORGS[_TID] = _ORG_A
        stream_relay._forget_task(_TID, old)
        kept = (stream_relay._DETACHED_TASKS.get(_TID) is new,
                stream_relay._DETACHED_ORGS.get(_TID))
        stream_relay._forget_task(_TID, new)
        gone = (_TID in stream_relay._DETACHED_TASKS, _TID in stream_relay._DETACHED_ORGS)
        new.cancel()
        await old
        return kept, gone

    try:
        assert asyncio.run(_go()) == ((True, _ORG_A), (False, False))
    finally:
        stream_relay._DETACHED_TASKS.pop(_TID, None)
        stream_relay._DETACHED_ORGS.pop(_TID, None)


# ---------------------------------------------------------------------------
# Row 5: the holder lives as long as the run
# ---------------------------------------------------------------------------

class _TtlRedis(_FakeRedis):
    """The fake of the recovery suite, with a clock and real TTLs."""

    def __init__(self) -> None:
        super().__init__()
        self.now = 0.0
        self.deadline: dict[str, float] = {}

    def advance(self, seconds: float) -> None:
        self.now += seconds
        for key, at in list(self.deadline.items()):
            if at <= self.now:
                self.store.pop(key, None)
                self.deadline.pop(key, None)

    async def set(self, key, value, ex=None, xx=False, nx=False, **kw):
        done = await super().set(key, value, ex=ex, xx=xx, nx=nx, **kw)
        if done and ex:
            self.deadline[key] = self.now + ex
        return done

    async def expire(self, key, seconds, *_a, **_kw):
        if key not in self.store:
            return False
        self.deadline[key] = self.now + seconds
        return True

    async def delete(self, *keys):
        for k in keys:
            self.deadline.pop(k, None)
        return await super().delete(*keys)


def test_the_holder_lives_as_long_as_the_active_flag_and_goes_at_the_end(monkeypatch):
    """Row 5. ``cc:runowner`` was set once for ``STREAM_TTL_SECONDS`` and
    lapsed on a run of more than an hour, while ``cc:active`` lived on. Now
    each event and each heartbeat of a wait push both out. Red when
    ``_keep_holder_alive`` drops the holder. Since slice 2b-2b the flag is
    ``cc:<org>:active:<thread>``, and the holder stays raw (design G)."""
    r = _TtlRedis()

    async def _client():
        return r

    monkeypatch.setattr(stream_relay, "_get_client", _client)
    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    # Slice 2b-2a: the holder throttle reads the clock of the fake.
    monkeypatch.setattr(stream_relay, "_holder_clock", lambda: r.now)
    ttl = stream_relay.STREAM_TTL_SECONDS
    owner = run_liveness.run_owner_key(_TID)
    active = f"cc:{_ORG_A}:active:{_TID}"

    async def _go():
        await stream_relay.mark_active(_TID, reset=True, actor=_ALICE, organization_id=_ORG_A)
        seen = []
        for step in range(3):
            r.advance(ttl * 0.8)
            if step == 1:
                await stream_relay.touch_active(_TID, organization_id=_ORG_A)  # a wait on a question
            else:
                await stream_relay.push_event(_TID, {"type": "TEXT_MESSAGE_CONTENT"}, organization_id=_ORG_A)
            seen.append((owner in r.store, active in r.store))
        r.advance(ttl * 0.8)
        seen.append((owner in r.store, active in r.store))
        await stream_relay.mark_inactive(_TID, organization_id=_ORG_A)
        return seen, owner in r.store, active in r.store

    seen, owner_left, active_left = asyncio.run(_go())
    assert seen == [(True, True)] * 4, "the holder lapsed under a live run"
    assert r.store.get(owner) is None and not owner_left, "the holder outlived the run"
    assert not active_left
    # A late push after the end never makes the holder again.
    asyncio.run(stream_relay.push_event(_TID, {"type": "RUN_FINISHED"}, organization_id=_ORG_A))
    assert owner not in r.store and active not in r.store


class _CountingRedis(_TtlRedis):
    """The TTL fake, which counts each EXPIRE of each key."""

    def __init__(self) -> None:
        super().__init__()
        self.expires: dict[str, int] = {}

    async def expire(self, key, seconds, *_a, **_kw):
        self.expires[key] = self.expires.get(key, 0) + 1
        return await super().expire(key, seconds)


def test_the_holder_expire_goes_out_at_most_once_a_minute(monkeypatch):
    """Slice 2b-2a (step 6 of 2b-1 in its 2b-2a form): each event still
    sets the ACTIVE flag, but the holder EXPIRE goes out at most once a
    minute for a thread. The holder lives an hour, so it never lapses under
    a live run. Red when each event sends the holder EXPIRE again."""
    r = _CountingRedis()

    async def _client():
        return r

    monkeypatch.setattr(stream_relay, "_get_client", _client)
    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(stream_relay, "_holder_clock", lambda: r.now)
    owner = run_liveness.run_owner_key(_TID)

    async def _go():
        await stream_relay.mark_active(_TID, reset=True, actor=_ALICE, organization_id=_ORG_A)
        for _ in range(50):  # 50 events in 5 seconds
            r.advance(0.1)
            await stream_relay.push_event(
                _TID, {"type": "TEXT_MESSAGE_CONTENT"}, organization_id=_ORG_A)
        first = r.expires.get(owner, 0)
        records = run_liveness.instance_runs_key(run_liveness.INSTANCE_ID)
        records_first = r.expires.get(records, 0)
        r.advance(stream_relay.HOLDER_PUSH_EVERY_SECONDS)
        await stream_relay.push_event(
            _TID, {"type": "TEXT_MESSAGE_CONTENT"}, organization_id=_ORG_A)
        records_after = r.expires.get(records, 0)
        await stream_relay.mark_inactive(_TID, organization_id=_ORG_A)
        return first, r.expires.get(owner, 0), records_first, records_after

    first, after, records_first, records_after = asyncio.run(_go())
    assert first == 0, "the claim gave the holder its life, so no event pushed it again"
    assert after == 1, "a minute later one event pushes the holder out once"
    # MT-1e slice 2b-2b: the run records of this process get the same push,
    # so a run of more than two hours keeps its record (the rule C6).
    assert (records_first, records_after) == (0, 1)
    assert _TID not in stream_relay._HOLDER_PUSHED, "the throttle entry outlived the run"


class _WirePubSub:
    """A pub/sub that hands the real listener the messages of a queue, and
    keeps the channels that it subscribed to and left."""

    def __init__(self, queue: asyncio.Queue) -> None:
        self.queue = queue
        self.subscribed: list[str] = []
        self.left_all = False
        self.closed = False

    async def subscribe(self, *channels: str) -> None:
        self.subscribed.extend(channels)

    async def unsubscribe(self, *channels: str) -> None:
        # Slice 2b-2b: the listener leaves with no argument, so no raw
        # channel name is left in the relay.
        self.left_all = not channels

    async def listen(self):
        while True:
            yield await self.queue.get()

    async def aclose(self) -> None:
        self.closed = True


def test_row3_the_real_listener_hears_only_its_own_orgs_channel(relay, monkeypatch):
    """Slice 2b-2b (task 4923), row B5: the HERMETIC fence of the channel.

    The REAL ``_control_listener`` of a run of org A subscribes to
    ``cc:<A>:control:<thread>`` only, through ``TenantRedis.subscribe``. A
    message on that channel was published by a caller of org A, so the
    listener applies it under A. A field ``_org`` of the old wire shape is
    taken out, so the applier never sees it. The listener ends with
    ``unsubscribe()`` and ``aclose()``. A second check stays: a listener of
    org B on a thread whose applier is of org A applies nothing and writes
    no ack. Red when the listener subscribes to a channel of another org, or
    when it applies under an org that is not its own."""
    queue: asyncio.Queue = asyncio.Queue()
    wire = _WirePubSub(queue)
    monkeypatch.setattr(relay, "pubsub", lambda: wire, raising=False)
    calls: list[dict[str, Any]] = []
    stream_relay.register_control_command(
        _TID, "cancel", lambda c: calls.append(c) or True, organization_id=_ORG_A)

    async def _go():
        listener = asyncio.get_running_loop().create_task(
            stream_relay._control_listener(_TID, organization_id=_ORG_A))
        await queue.put({"type": "message", "data": json.dumps(
            {"cmd": "cancel", "ack_id": "ack-a", "_org": _ORG_B})})
        for _ in range(20):
            await asyncio.sleep(0)
        listener.cancel()
        await asyncio.gather(listener, return_exceptions=True)
        applied = (list(calls), stream_relay._ack_key("ack-a") in relay.store)
        # The second check: a listener of org B, for the applier of org A.
        calls.clear()
        wire_b = _WirePubSub(queue)
        monkeypatch.setattr(relay, "pubsub", lambda: wire_b, raising=False)
        other = asyncio.get_running_loop().create_task(
            stream_relay._control_listener(_TID, organization_id=_ORG_B))
        await queue.put({"type": "message", "data": json.dumps(
            {"cmd": "cancel", "ack_id": "ack-b"})})
        for _ in range(20):
            await asyncio.sleep(0)
        other.cancel()
        await asyncio.gather(other, return_exceptions=True)
        refused = (list(calls), stream_relay._ack_key("ack-b") in relay.store)
        return applied, refused, wire_b.subscribed

    try:
        applied, refused, b_channels = asyncio.run(_go())
    finally:
        stream_relay.unregister_control_handler(_TID)
    assert wire.subscribed == [_channel(_ORG_A)], wire.subscribed
    assert b_channels == [_channel(_ORG_B)], b_channels
    assert applied == ([{"cmd": "cancel", "ack_id": "ack-a"}], True), (
        "the listener did not apply its own org's command, or the applier saw _org")
    assert refused == ([], False), "a listener of org B applied to a run of org A"
    assert wire.left_all and wire.closed, "the listener did not leave with no argument"
