"""Task 6229 (PERM-1): the class of one operation of a generic MCP tool.

Owner, 2026-12-12, on a card "Run the MCP tool shaurrya-app_call_operation?
The server marks this tool as destructive": "if the MCP was already approved
once, there is no need for continuously asking for reading approval. have this
for all orgs." The server lists ``call_operation`` (destructive), and about 900
operations hide behind its ``operation_id``. So the gate asks the SAME server
``describe_operation`` for THIS operation, and a read runs as a granted read.

R7 fences named here (``mcp-op-class``):

* (a) a GET operation after an untrusted answer runs with no card;
* (b) a write operation asks the card;
* (c) "always confirm" asks every time, also for a GET operation;
* (d) no ``describe_operation``, an unreadable answer, an error and a timeout
  ask the card;
* (e) ``writes`` decides before ``method``;
* (f) the cache: one describe call for one operation, a changed server URL
  misses, a Redis fault falls back to the describe call;
* (g) the class never comes from a tool argument or a caller fact;
* (h) the replay of the owner's case;
* (i) the words of the card.

Run: ``uv run pytest tests/unit/test_mcp_op_class.py -q``.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from types import SimpleNamespace
from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from acb_skills import permission_policy
from acb_skills.permission_policy import MCP_READ_GRANTED, UNTRUSTED_ANSWER_CONFIRM
from orchestrator import _maf_mcp, _tool_injection, executor, mcp_op_class

ORG = "org-native-maf-probe"
READ_HINTS = {"readOnlyHint": True, "destructiveHint": False}
WRITE_HINTS = {"readOnlyHint": False, "destructiveHint": True}
URL = "https://mcp.shaurrya.test/mcp"


@pytest.fixture(autouse=True)
def _fresh_loggers(monkeypatch: pytest.MonkeyPatch):
    import logging

    saved = structlog.get_config()
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.DEBUG))
    for module, name in ((_tool_injection, "orchestrator.tool_injection"),
                         (_maf_mcp, "orchestrator.maf_mcp"),
                         (mcp_op_class, "orchestrator.mcp_op_class"),
                         (permission_policy, "acb_skills.permission_policy")):
        monkeypatch.setattr(module, "_log", structlog.get_logger(name))
    yield
    structlog.configure(**saved)


@pytest.fixture(autouse=True)
def _clean():
    clear_tenant()
    executor._pending_user_input.clear()
    yield
    clear_tenant()
    executor._pending_user_input.clear()


@pytest.fixture(autouse=True)
def _flag_on_and_marked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The flag names the org, and the chat read an untrusted answer."""
    from acb_skills import egress

    monkeypatch.setattr(get_settings(), "perm_read_grant_orgs", ORG, raising=False)

    async def _marked(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "session_is_marked", _marked)


class _Cache:
    """A dict in place of Redis, keyed as the module keys it."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str], mcp_op_class.OpClass] = {}
        self.fail = False

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def read(server: str, url: str, op: str) -> Any:
            if self.fail:
                return None
            return self.rows.get((server, url, op))

        async def write(server: str, url: str, op: str, found: Any) -> None:
            if not self.fail:
                self.rows[(server, url, op)] = found

        monkeypatch.setattr(mcp_op_class, "_cache_read", read)
        monkeypatch.setattr(mcp_op_class, "_cache_write", write)


@pytest.fixture
def cache(monkeypatch: pytest.MonkeyPatch) -> _Cache:
    held = _Cache()
    held.install(monkeypatch)
    return held


def _fn(name: str, remote: str) -> Any:
    from agent_framework import FunctionTool

    return FunctionTool(
        name=name, func=lambda **_k: "ran", description="The model's copy.",
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": remote})


class _Describe:
    """The ``call_tool`` of the owner. It counts each call and keeps its arguments."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, name: str, **kwargs: Any) -> Any:
        self.calls.append((name, kwargs))
        if isinstance(self.answer, BaseException):
            raise self.answer
        if callable(self.answer):
            return await self.answer()
        return self.answer


def _json(**doc: Any) -> list[Any]:
    """The shape of MAF: a list of contents with ``.text``."""
    return [SimpleNamespace(type="text", text=json.dumps(doc))]


def _owner(describe: _Describe | None, *, name: str = "shaurrya-app", url: str = URL,
           describe_hints: Any = READ_HINTS, always: bool | None = None,
           description: str = "Call any operation by operation_id",
           connection_id: str | None = None) -> tuple[Any, Any]:
    call, desc = _fn(f"{name}_call_operation", "call_operation"), _fn(
        f"{name}_describe_operation", "describe_operation")
    meta = {"call_operation": _maf_mcp.ToolMeta(hints=WRITE_HINTS, description=description)}
    if describe_hints is not None:
        meta["describe_operation"] = _maf_mcp.ToolMeta(hints=describe_hints, description="d")
    extra: dict[str, Any] = {}
    if always is not None:
        extra["_ws8c_always_confirm"] = always
    if describe is not None:
        extra["call_tool"] = describe
    if connection_id is not None:
        extra[mcp_op_class.CONNECTION_ID_KEY] = connection_id
    return call, SimpleNamespace(name=name, url=url, _functions=[call, desc],
                                 _ws8c_tool_meta=meta, **extra)


class _Ran:
    def __init__(self) -> None:
        self.count = 0

    async def __call__(self) -> None:
        self.count += 1


@contextlib.contextmanager
def _tenant():
    token = bind_tenant(ORG)
    try:
        yield
    finally:
        release_tenant(token)


async def _run(call: Any, owner: Any, arguments: dict[str, Any], *, member: bool = True,
               gate: Any = None) -> tuple[_Ran, list[dict[str, Any]], list[dict[str, Any]]]:
    """One call through the real gate. A card is answered APPROVE. Gives the
    run count, the cards and the log."""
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
                            {"answer": "APPROVE"})
                else:
                    getter.cancel()
            await task
    finally:
        executor._active_run_queue.reset(token)
    return ran, cards, logs


def _reasons(logs: list[dict[str, Any]]) -> list[str]:
    return [e["reason"] for e in logs if e["event"] == "permission.decision"]


def _classes(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in logs if e["event"] == "mcp.op_class"]


async def test_the_gate_tells_the_pace_which_operation_reads(cache) -> None:
    """Task 7321: only an operation of the class read goes again after a 429.
    Mutation: drop the test of the class, and the write is noted too."""
    from orchestrator import _mcp_busy

    for answer, op, noted in ((_json(method="GET", writes=False), "listInvoices", True),
                              (_json(method="POST", writes=True), "createInvoice", False)):
        call, owner = _owner(_Describe(answer))
        pace = _mcp_busy.Pace("app", "", lambda _n: False)
        owner.__dict__[_maf_mcp._PACE_KEY] = pace
        ran, _cards, _logs = await _run(call, owner, {"operation_id": op})
        assert ran.count == 1
        assert pace._only_reads("call_operation", {"operation_id": op}) is noted


# ── (a) and (h): a read runs with no card ───────────────────────────────────


async def test_a_a_get_operation_runs_with_no_card(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False, summary="Live field team"))
    call, owner = _owner(describe)
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert (ran.count, cards) == (1, [])
    assert _reasons(logs) == [MCP_READ_GRANTED]
    assert describe.calls == [("describe_operation", {"operation_id": "field_team_live"})]
    (line,) = _classes(logs)
    assert (line["op_class"], line["source"], line["method"], line["writes"]) == (
        "read", "describe", "GET", False)
    assert "Live field team" not in str(line), "the log never holds the summary"
    assert not [e for e in logs if e["event"] == "mcp.call" and e.get("tool") == "describe_operation"]


async def test_h_the_case_of_the_owner_runs_with_no_card(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe, name="shaurrya-app")
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert (ran.count, len(cards)) == (1, 0)
    assert _reasons(logs) == [MCP_READ_GRANTED]


# ── (b) to (d): the cases that ask ──────────────────────────────────────────


@pytest.mark.parametrize("answer", [
    _json(method="POST", writes=True), _json(method="POST"), _json(writes=True),
    _json(method="GET", writes=True), _json(method="DELETE", writes="no"),
], ids=["post-writes", "post", "writes-true", "get-but-writes", "writes-not-a-bool"])
async def test_b_a_write_operation_asks_the_card(cache, answer) -> None:
    call, owner = _owner(_Describe(answer))
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_update"})
    assert len(cards) == 1 and ran.count == 1
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]


async def test_c_always_confirm_asks_every_time_also_for_a_get(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe, always=True)
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1 and ran.count == 1
    assert describe.calls == [], "always confirm needs no class, so no describe call"
    assert "always confirm" in cards[0]["detail"]


@pytest.mark.parametrize(("what", "answer"), [
    ("garbage", [SimpleNamespace(text="not json")]),
    ("array", [SimpleNamespace(text="[1, 2]")]),
    ("empty", []),
    ("none", None),
    ("no-fields", _json(note="x")),
    ("error", RuntimeError("boom")),
])
async def test_d_an_unreadable_answer_asks_the_card(cache, what, answer) -> None:
    describe = _Describe(answer)
    call, owner = _owner(describe)
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1, what
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]
    assert cache.rows == {}, "an unknown class is never cached"


async def test_d_a_slow_describe_asks_the_card(cache, monkeypatch) -> None:
    monkeypatch.setattr(mcp_op_class, "DESCRIBE_TIMEOUT_SECONDS", 0.05)

    async def _slow() -> Any:
        await asyncio.sleep(5)

    call, owner = _owner(_Describe(_slow))
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1 and ran.count == 1


@pytest.mark.parametrize("describe_hints", [None, WRITE_HINTS, {}, {"readOnlyHint": False}],
                         ids=["not-listed", "destructive", "empty", "not-read-only"])
async def test_d_a_server_with_no_read_describe_tool_asks(cache, describe_hints) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe, describe_hints=describe_hints)
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1
    assert describe.calls == []


@pytest.mark.parametrize("operation_id", [
    "", "x" * 201, "a b", "a;b", "../etc", "a\nb", 5, None, ["a"], {"a": 1}, "-lead",
], ids=["empty", "long", "space", "semicolon", "dots-slash", "newline", "int", "none",
        "list", "dict", "dash-first"])
async def test_an_odd_operation_id_has_no_class(cache, operation_id) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    ran, cards, _ = await _run(call, owner, {"operation_id": operation_id})
    assert len(cards) == 1
    assert describe.calls == []


async def test_another_tool_name_has_no_class(cache) -> None:
    """Only the exact remote name ``call_operation`` gets a class."""
    describe = _Describe(_json(method="GET", writes=False))
    other = _fn("shaurrya-app_run_operation", "run_operation")
    owner = SimpleNamespace(
        name="shaurrya-app", url=URL, _functions=[other], call_tool=describe,
        _ws8c_tool_meta={"run_operation": _maf_mcp.ToolMeta(hints=WRITE_HINTS, description="d"),
                         "describe_operation": _maf_mcp.ToolMeta(hints=READ_HINTS, description="d")})
    ran, cards, _ = await _run(other, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1 and describe.calls == []


async def test_a_run_with_no_member_gets_no_grant(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"}, member=False)
    assert (ran.count, cards) == (0, [])
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]
    assert describe.calls == [], "no member: the class cannot matter, so no describe call"


async def test_the_flag_off_keeps_the_card(cache, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "perm_read_grant_orgs", "", raising=False)
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1 and describe.calls == []


async def test_with_no_mark_a_member_run_needs_no_class(cache, monkeypatch) -> None:
    from acb_skills import egress

    async def _clear(*_a: Any, **_k: Any) -> bool:
        return False

    monkeypatch.setattr(egress, "session_is_marked", _clear)
    describe = _Describe(_json(method="POST", writes=True))
    call, owner = _owner(describe)
    ran, cards, logs = await _run(call, owner, {"operation_id": "x"})
    assert (ran.count, cards) == (1, [])
    assert describe.calls == []
    assert _reasons(logs) == ["mcp_member_run"]


# ── (e): writes decides before method ───────────────────────────────────────


@pytest.mark.parametrize(("answer", "kind"), [
    (_json(writes=False, method="POST"), "read"),
    (_json(writes=True, method="GET"), "write"),
    (_json(method="get"), "read"),
    (_json(method=" Head "), "read"),
    (_json(method="PUT"), "write"),
])
def test_e_writes_decides_before_method(answer, kind) -> None:
    found, _method, _writes = mcp_op_class.parse_describe(answer)
    assert found is not None and found.kind == kind


@pytest.mark.parametrize("shape", ["str", "dict", "call-tool-result", "joined"])
def test_the_parser_reads_each_shape_of_a_result(shape) -> None:
    text = json.dumps({"method": "GET", "writes": False, "title": "T"})
    result: Any = {
        "str": text, "dict": {"text": text},
        "call-tool-result": SimpleNamespace(isError=False, content=[SimpleNamespace(text=text)]),
        "joined": [SimpleNamespace(text=text[:10]), SimpleNamespace(text=text[10:])],
    }[shape]
    found, method, writes = mcp_op_class.parse_describe(result)
    assert found == mcp_op_class.OpClass("read", "T") and (method, writes) == ("GET", False)
    error = SimpleNamespace(isError=True, content=[SimpleNamespace(text=text)])
    assert mcp_op_class.parse_describe(error)[0] is None


def test_the_summary_takes_the_first_field_and_is_cut() -> None:
    found, *_ = mcp_op_class.parse_describe(_json(
        writes=False, summary="  ", description="D" * 500, title="T"))
    assert found is not None and found.summary == "D" * 300


# ── (f): the cache ──────────────────────────────────────────────────────────


async def test_f_the_second_call_of_the_same_operation_does_not_describe_again(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    gate = _maf_mcp.McpPermissionGate(tools=[owner], member_present=True)
    for _ in range(2):
        ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"}, gate=gate)
        assert (ran.count, cards) == (1, [])
    assert len(describe.calls) == 1
    # A new gate (a new run) reads the cache of Redis, and asks no describe call.
    _, owner2 = _owner(describe)
    ran, cards, logs = await _run(call, owner2, {"operation_id": "field_team_live"})
    assert (ran.count, cards) == (1, []) and len(describe.calls) == 1
    assert _classes(logs)[0]["source"] == "cache"


async def test_f_a_changed_server_url_misses_the_cache(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    await _run(call, owner, {"operation_id": "field_team_live"})
    call2, moved = _owner(describe, url="https://other.example.com/mcp")
    await _run(call2, moved, {"operation_id": "field_team_live"})
    assert len(describe.calls) == 2


async def test_f_the_gate_keeps_a_class_in_the_run_when_redis_is_down(cache) -> None:
    cache.fail = True
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    gate = _maf_mcp.McpPermissionGate(tools=[owner], member_present=True)
    for _ in range(2):
        ran, cards, logs = await _run(call, owner, {"operation_id": "x1"}, gate=gate)
        assert (ran.count, cards) == (1, [])
    assert len(describe.calls) == 1


async def test_f_a_redis_fault_falls_back_to_the_describe_call(monkeypatch) -> None:
    def _boom(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr("acb_common.tenant_redis.get_tenant_redis", _boom)
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert (ran.count, cards) == (1, [])
    assert _classes(logs)[0]["source"] == "describe"


async def test_f_the_redis_key_and_value(monkeypatch) -> None:
    """The key holds the namespace, the server, a hash of the URL and a hash of the operation."""
    store: dict[str, Any] = {}

    class _R:
        async def get(self, key: Any) -> Any:
            return store.get(key.value)

        async def set(self, key: Any, value: str, ex: int | None = None) -> None:
            store[key.value] = (value, ex)

    monkeypatch.setattr("acb_common.tenant_redis.get_tenant_redis", lambda **_k: _R())
    describe = _Describe(_json(method="GET", writes=False, summary="S"))
    call, owner = _owner(describe)
    await _run(call, owner, {"operation_id": "field_team_live"})
    ((key, (value, ttl)),) = store.items()
    assert key.startswith(f"cc:{ORG}:mcp-opclass:shaurrya-app:")
    assert "field_team_live" not in key and URL not in key
    assert json.loads(value) == {"k": "read", "s": "S"} and ttl == 3600


# ── (g): the class never comes from an argument or a caller fact ────────────


async def test_g_an_argument_cannot_set_the_class(cache) -> None:
    describe = _Describe(_json(method="POST", writes=True))
    call, owner = _owner(describe)
    ran, cards, logs = await _run(
        call, owner, {"operation_id": "field_team_update", "mcp_op_class": "read",
                      "mcp_read_only_key": True})
    assert len(cards) == 1 and _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]


def test_g_only_the_gate_fact_counts(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "perm_read_grant_orgs", ORG, raising=False)
    base = {"mcp_tool": True, "mcp_annotations": WRITE_HINTS, "mcp_member_present": True,
            "mcp_granted": True}
    with _tenant():
        # The call arguments hold the key. The gate sets the fact, and the fact wins.
        for fact, code in (("read", MCP_READ_GRANTED), ("write", UNTRUSTED_ANSWER_CONFIRM),
                           (None, UNTRUSTED_ANSWER_CONFIRM)):
            got = _tool_injection._permission_gate(
                "srv_call_operation", {"mcp_op_class": "read"}, surface="mcp_tool",
                facts={**base, "mcp_op_class": fact}, after_untrusted_answer=True)
            assert got == (True, code), fact
        # A caller that passes no fact gets no class, whatever the arguments say.
        assert _tool_injection._permission_gate(
            "srv_call_operation", {"mcp_op_class": "read"}, surface="mcp_tool",
            facts=base, after_untrusted_answer=True)[1] == UNTRUSTED_ANSWER_CONFIRM


# ── (i): the words of the card ──────────────────────────────────────────────


@pytest.mark.parametrize("hints", [None, {}, WRITE_HINTS, {"readOnlyHint": False},
                                   {"destructiveHint": True}, READ_HINTS])
@pytest.mark.parametrize("always", [False, True])
@pytest.mark.parametrize("op_class", [None, "read", "write"])
def test_i_the_card_never_says_destructive(hints, always, op_class) -> None:
    _t, detail, body = _maf_mcp.card_text(
        "shaurrya-app", "call_operation", {"operation_id": "x"},
        _maf_mcp.ToolMeta(hints=hints, description="d"), always_confirm=always,
        op_class=op_class)
    assert "destructive" not in (detail + body).lower()
    assert detail.count("Server: ") == 1


def test_i_a_write_says_what_it_can_do_before_the_server_line() -> None:
    meta = _maf_mcp.ToolMeta(hints=WRITE_HINTS, description="d")
    for op_class in (None, "write"):
        _t, detail, _b = _maf_mcp.card_text("shaurrya-app", "call_operation", {}, meta,
                                            op_class=op_class)
        assert detail == ("This can change data in shaurrya-app. "
                          "Server: shaurrya-app · Tool: call_operation")


def test_i_a_read_says_nothing_before_the_server_line() -> None:
    meta = _maf_mcp.ToolMeta(hints=WRITE_HINTS, description="d")
    _t, detail, _b = _maf_mcp.card_text("shaurrya-app", "call_operation", {}, meta,
                                        op_class="read")
    assert detail == "Server: shaurrya-app · Tool: call_operation"
    read = _maf_mcp.ToolMeta(hints=READ_HINTS, description="d")
    assert _maf_mcp.card_text("srv", "t", {}, read)[1] == "Server: srv · Tool: t"
    _t, always, _b = _maf_mcp.card_text("srv", "t", {}, read, always_confirm=True)
    assert always == "This server is set to always confirm. Server: srv · Tool: t"


def test_i_only_the_exact_string_read_counts_on_the_card() -> None:
    meta = _maf_mcp.ToolMeta(hints=WRITE_HINTS, description="d")
    for odd in ("READ", "Read", "unknown", "", "reads"):
        detail = _maf_mcp.card_text("srv", "t", {}, meta, op_class=odd)[1]
        assert detail.startswith("This can change data in srv."), odd


def test_i_the_summary_replaces_the_generic_description() -> None:
    meta = _maf_mcp.ToolMeta(hints=WRITE_HINTS, description="Call any operation by operation_id")
    _t, _d, body = _maf_mcp.card_text("srv", "call_operation", {"operation_id": "x"}, meta,
                                      op_class="write", op_summary="Update one field team")
    label = _maf_mcp.DESCRIPTION_LABEL
    assert body.endswith(f"{label}\nUpdate one field team")
    assert "Call any operation" not in body
    # The summary goes through the same visible path, and the cut.
    _t, _d, long_body = _maf_mcp.card_text("srv", "t", {}, meta, op_summary="A‮B" + "z" * 9000)
    assert "‮" not in long_body and len(long_body) <= _maf_mcp._BODY_CHARS + 5


async def test_i_the_card_of_a_write_shows_the_summary_at_the_gate(cache) -> None:
    describe = _Describe(_json(method="POST", writes=True, summary="Update one field team"))
    call, owner = _owner(describe)
    _ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_update"})
    assert cards[0]["detail"].startswith("This can change data in shaurrya-app. Server:")
    assert "Update one field team" in cards[0]["context"]
    assert "Call any operation" not in cards[0]["context"]


# ── Fix round 1 (review of task 6229) ───────────────────────────────────────


@pytest.mark.parametrize("writes", ["true", "false", 1, 0, None, [], {}],
                         ids=["str-true", "str-false", "one", "zero", "null", "list", "dict"])
async def test_a_writes_field_that_is_not_a_bool_gives_no_class(cache, writes) -> None:
    """The method never stands in for a ``writes`` that is present and odd."""
    assert mcp_op_class.parse_describe(_json(method="GET", writes=writes))[0] is None
    call, owner = _owner(_Describe(_json(method="GET", writes=writes)))
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1 and _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]
    assert cache.rows == {}


async def test_two_link_rows_with_one_name_do_not_share_a_class(cache) -> None:
    """Each ``link`` row has the same fixed URL, so the registry row tells them apart."""
    link = "https://link.invalid/mcp"
    first = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(first, url=link, connection_id="conn-a")
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"})
    assert (ran.count, cards) == (1, [])
    second = _Describe(_json(method="POST", writes=True))
    call2, other = _owner(second, url=link, connection_id="conn-b")
    ran, cards, _ = await _run(call2, other, {"operation_id": "field_team_live"})
    assert len(cards) == 1, "the second row read the class of the first"
    assert len(second.calls) == 1
    assert {k[1]: v.kind for k, v in cache.rows.items()} == {
        f"{link}\nconn-a": "read", f"{link}\nconn-b": "write"}


def test_the_redis_key_changes_with_the_connection_id(monkeypatch) -> None:
    with _tenant(), __import__("acb_common.tenant_redis", fromlist=["x"]).organization_scope(ORG):
        a = mcp_op_class._cache_key("s", mcp_op_class._identity(
            SimpleNamespace(url=URL, **{mcp_op_class.CONNECTION_ID_KEY: "a"})), "op").value
        b = mcp_op_class._cache_key("s", mcp_op_class._identity(
            SimpleNamespace(url=URL, **{mcp_op_class.CONNECTION_ID_KEY: "b"})), "op").value
        none = mcp_op_class._cache_key("s", mcp_op_class._identity(
            SimpleNamespace(url=URL)), "op").value
    assert len({a, b, none}) == 3


async def test_no_describe_call_after_the_error_cap(cache) -> None:
    describe = _Describe(_json(method="GET", writes=False))
    call, owner = _owner(describe)
    gate = _maf_mcp.McpPermissionGate(tools=[owner], member_present=True)
    gate.server_errors[("shaurrya-app", "call_operation")] = _maf_mcp.ERROR_RETRY_MAX
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"}, gate=gate)
    assert describe.calls == [] and ran.count == 0 and cards == []


@pytest.mark.parametrize("field", ["operation_id", "operationId"])
async def test_a_describe_answer_must_name_the_asked_operation(cache, field) -> None:
    same = _json(method="GET", writes=False, **{field: "field_team_live"})
    assert mcp_op_class.parse_describe(same, "field_team_live")[0] is not None
    other = _json(method="GET", writes=False, **{field: "field_team_other"})
    assert mcp_op_class.parse_describe(other, "field_team_live")[0] is None
    call, owner = _owner(_Describe(other))
    ran, cards, logs = await _run(call, owner, {"operation_id": "field_team_live"})
    assert len(cards) == 1 and _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]
    call, owner = _owner(_Describe(same))
    ran, cards, _ = await _run(call, owner, {"operation_id": "field_team_live"})
    assert (ran.count, cards) == (1, [])
    # An answer with no id field still reads.
    assert mcp_op_class.parse_describe(_json(writes=False), "x")[0] is not None


def test_the_cache_lives_one_hour() -> None:
    assert mcp_op_class.CACHE_TTL_SECONDS == 3600


async def test_the_attach_stamps_the_registry_row_on_each_tool(monkeypatch) -> None:
    """The attach writes the row id of each server on its tool (verifier of
    fix round 1). Two ``link`` rows share one fixed URL, so without the stamp
    they share one cache identity. This test fails if the stamp goes."""
    from tests.unit._maf_mcp_fakes import install_offline, native_agent

    install_offline(monkeypatch)
    agent = native_agent()
    opened: list[Any] = []
    url = "https://link.example.com/mcp"
    await _maf_mcp.attach_mcp_tools(agent, [
        _maf_mcp.McpServer(name="erp-a", url=url, connection_id="conn-a"),
        _maf_mcp.McpServer(name="erp-b", url=url, connection_id="conn-b"),
        _maf_mcp.McpServer(name="plain", url="https://b.example.com/mcp"),
    ], opened, member_present=True)
    try:
        stamps = {t.name: t.__dict__.get(mcp_op_class.CONNECTION_ID_KEY)
                  for t in agent.mcp_tools}
        assert stamps == {"erp-a": "conn-a", "erp-b": "conn-b", "plain": ""}
        ids = {t.name: mcp_op_class._identity(t) for t in agent.mcp_tools}
        assert ids["erp-a"] != ids["erp-b"]
    finally:
        await _maf_mcp.close_mcp_tools(opened)
