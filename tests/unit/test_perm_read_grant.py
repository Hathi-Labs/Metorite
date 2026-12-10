"""PERM-1 (task 5527): one grant at connection, and reads with no card.

Spec: ``project-docs/specs/agent_architecture.md`` §12.2 WS-8c item 34. The
work ships dark behind ``PERM_READ_GRANT_ORGS``.

Owner, 2026-12-07: "I think we need to ease off on the number of permission
grants that are needed and possibly do only a one-time permission grant at the
beginning of the connection. For read-only access, I don't think we need to
ask for that many permissions, and we can directly do the reads."

R7 fences named here (``perm-read-grant``):

* (a) After an untrusted answer, a READ of a granted server runs with no card:
  the hints say read-only, and separately the admin's read-only key is on.
* (b) A write still asks ``untrusted_answer_confirm``.
* (c) A tool with no hints still asks.
* (d) "Always confirm" (the revoke) still asks the card.
* (e) A run with no member keeps step 3a.
* (f) A member's run that holds the email pack gets the read tools of a
  granted server only. Its other tools are held, and the gate refuses them.
* (g) The answer of the stream names a call that the member did not approve.
* (h) With the flag OFF, (a), (f) and (g) show the behaviour of before.
* An API connection read after the mark runs with no card.
* The flag fact never comes from a tool argument or a caller fact.

Run: ``uv run pytest tests/unit/test_perm_read_grant.py -q``.
"""
from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from acb_skills import ask_tools, permission_policy
from acb_skills import unknown_tool as ut
from acb_skills.permission_policy import (
    MCP_READ_GRANTED,
    UNTRUSTED_ANSWER_CONFIRM,
    decide,
    read_grant_on,
)
from gateway import outbound_guard
from orchestrator import _maf_mcp, _tool_injection, executor

from tests.unit._maf_mcp_fakes import (
    RegistrySpy,
    install_offline,
    local_mcp_server,
    native_agent,
    row,
    set_flag,
)
from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 — a fixture, used by name
    drive_native,
    text_turn,
    tool_turn,
)

ORG = "org-native-maf-probe"
OTHER = "org-perm-other"
READ = {"readOnlyHint": True, "destructiveHint": False}
WRITE = {"readOnlyHint": False, "destructiveHint": True}


@pytest.fixture(autouse=True)
def _fresh_loggers(monkeypatch: pytest.MonkeyPatch):
    """Each test reads ``info`` lines through ``capture_logs``. An earlier
    test can set a level filter of WARNING, and ``capture_logs`` keeps that
    filter, so it then sees no line. This fixture sets a DEBUG filter, gives
    each module a fresh logger proxy, and puts the old config back."""
    import logging

    saved = structlog.get_config()
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.DEBUG))
    for module, name in ((_tool_injection, "orchestrator.tool_injection"),
                         (_maf_mcp, "orchestrator.maf_mcp"),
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


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "perm_read_grant_orgs", value, raising=False)


@contextlib.contextmanager
def _tenant(org: str = ORG):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The chat read an untrusted answer (EM-G11d)."""
    from acb_skills import egress

    async def _marked(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "session_is_marked", _marked)


# ── The reader ──────────────────────────────────────────────────────────────


def test_the_reader_reads_ids_and_star_and_fails_closed(monkeypatch) -> None:
    _flag(monkeypatch, "")
    assert not read_grant_on(ORG)
    _flag(monkeypatch, f" {ORG.upper()} , x")
    assert read_grant_on(ORG) and not read_grant_on(OTHER)
    assert not read_grant_on(None), "no tenant under a list of ids reads as off"
    with _tenant():
        assert read_grant_on()
    _flag(monkeypatch, "*")
    assert read_grant_on(OTHER) and read_grant_on(None)


def test_the_flag_sits_in_each_place_of_a_flag() -> None:
    from pathlib import Path

    from acb_common import env_guard, flag_registry
    from gateway import flag_reload

    root = Path(__file__).resolve().parents[2]
    assert flag_registry.FlagRegistry.model_fields["perm_read_grant_orgs"].default == ""
    assert "perm_read_grant_orgs" not in flag_registry.OWNER_ONLY_FLAGS
    assert flag_reload.reloadable("PERM_READ_GRANT_ORGS")
    assert env_guard.is_platform_env("PERM_READ_GRANT_ORGS")
    assert "\nPERM_READ_GRANT_ORGS=\n" in (root / ".env.example").read_text(encoding="utf-8")
    doc = (root / "docs" / "flag_reload.md").read_text(encoding="utf-8")
    assert "`PERM_READ_GRANT_ORGS` turns on one grant at connection" in doc


# ── (a) to (e): the rule of decide() ────────────────────────────────────────


def _request(hints: Any, **facts: Any) -> dict[str, Any]:
    base = {"tool_name": "books_list", "mcp_tool": True, "mcp_annotations": hints,
            "mcp_member_present": True, "mcp_granted": True,
            "after_untrusted_answer": True, "perm_read_grant": True}
    return {**base, **facts}


@pytest.mark.parametrize(("hints", "facts"), [
    pytest.param(READ, {}, id="hints-read-only"),
    pytest.param({"readOnlyHint": True}, {}, id="hints-read-only-no-destructive-hint"),
    pytest.param(WRITE, {"mcp_read_only_key": True}, id="read-only-key"),
    pytest.param(None, {"mcp_read_only_key": True}, id="read-only-key-no-hints"),
])
def test_a_a_granted_read_after_the_mark_needs_no_card(hints, facts) -> None:
    assert decide(_request(hints, **facts))[:2] == (True, MCP_READ_GRANTED)


@pytest.mark.parametrize(("hints", "facts", "why"), [
    (WRITE, {}, "b: a write"),
    ({"readOnlyHint": True, "destructiveHint": True}, {}, "b: read-only and destructive"),
    ({"readOnlyHint": False}, {}, "b: not read-only"),
    (None, {}, "c: no hints"),
    ({}, {}, "c: empty hints"),
    ({"readOnlyHint": "true"}, {}, "c: a hint that is not a boolean"),
    (READ, {"mcp_always_confirm": True}, "d: always confirm"),
    (READ, {"mcp_always_confirm": True, "mcp_read_only_key": True}, "d: always confirm wins"),
    (READ, {"mcp_member_present": False}, "e: no member"),
    (READ, {"mcp_member_present": "yes"}, "e: only a real True is a member"),
    (READ, {"mcp_granted": False}, "no grant: the gate found no server"),
    (READ, {"mcp_granted": 1}, "only a real True is a grant"),
    (READ, {"perm_read_grant": False}, "h: the flag off"),
    (READ, {"perm_read_grant": "true"}, "only a real True is the flag"),
    (READ, {"url": "https://evil.test"}, "a request with a URL keeps step 3a"),
])
def test_b_to_e_each_other_case_still_asks_the_untrusted_card(hints, facts, why) -> None:
    assert decide(_request(hints, **facts))[:2] == (True, UNTRUSTED_ANSWER_CONFIRM), why


def test_a_non_mcp_egress_tool_keeps_step_3a() -> None:
    request = {"tool_name": "send_email", "after_untrusted_answer": True,
               "perm_read_grant": True, "mcp_member_present": True, "mcp_granted": True,
               "mcp_annotations": READ}
    assert decide(request)[1] == UNTRUSTED_ANSWER_CONFIRM


def test_with_no_mark_the_rules_of_before_hold() -> None:
    """The new code comes only from step 3a. With no mark, a read stays
    ``mcp_read_only`` and a write stays ``mcp_member_run``."""
    assert decide(_request(READ, after_untrusted_answer=False))[1] == "mcp_read_only"
    assert decide(_request(WRITE, after_untrusted_answer=False))[1] == "mcp_member_run"


def test_the_flag_fact_never_comes_from_an_argument_or_a_caller_fact(monkeypatch) -> None:
    """R5: ``_permission_gate`` sets the fact last, from the bound tenant."""
    _flag(monkeypatch, OTHER)
    facts = {"mcp_tool": True, "mcp_annotations": READ, "mcp_member_present": True,
             "mcp_granted": True, "perm_read_grant": True}
    with _tenant():
        allowed, code = _tool_injection._permission_gate(
            "books_list", {"perm_read_grant": True}, surface="mcp_tool", facts=facts,
            after_untrusted_answer=True)
    assert (allowed, code) == (True, UNTRUSTED_ANSWER_CONFIRM)
    _flag(monkeypatch, ORG)
    with _tenant():
        assert _tool_injection._permission_gate(
            "books_list", {}, surface="mcp_tool", facts=facts,
            after_untrusted_answer=True)[1] == MCP_READ_GRANTED


# ── (a) to (e) at the gate ──────────────────────────────────────────────────


def _function(name: str, remote: str) -> Any:
    from agent_framework import FunctionTool

    return FunctionTool(
        name=name, func=lambda **_k: "ran", description="A tool of the server.",
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": remote},
    )


def _server(fns: dict[Any, Any], *, name: str = "books", **keys: Any) -> Any:
    """One attached server. *fns* maps each function to its hints."""
    meta = {fn.additional_properties["_mcp_remote_name"]: _maf_mcp.ToolMeta(
        hints=hints, description="d") for fn, hints in fns.items()}
    extra = {k: v for k, v in keys.items() if v is not None}
    return SimpleNamespace(name=name, _functions=list(fns), _ws8c_tool_meta=meta, **extra)


def _ctx(fn: Any, arguments: dict[str, Any] | None = None) -> Any:
    return SimpleNamespace(function=fn, arguments=dict(arguments or {"q": "x"}), result=None)


class _Ran:
    def __init__(self) -> None:
        self.count = 0

    async def __call__(self) -> None:
        self.count += 1


@contextlib.contextmanager
def _card_channel():
    queue: asyncio.Queue[Any] = asyncio.Queue()
    token = executor._active_run_queue.set(queue)
    try:
        yield queue
    finally:
        executor._active_run_queue.reset(token)


async def _card_then(queue: asyncio.Queue[Any], answer: str) -> dict[str, Any]:
    while True:
        event = await asyncio.wait_for(queue.get(), timeout=5)
        if event and event.get("name") == "confirmation_requested":
            value = event["value"]
            executor._pending_user_input[value["request_id"]].set_result({"answer": answer})
            return value


async def _gate_call(fn: Any, server: Any, *, member: bool = True,
                     answer: str = "REJECT") -> tuple[_Ran, Any, list[dict[str, Any]], int]:
    """One call through the real gate. Each card gets *answer*. Gives the
    run count, the context, the log and the number of cards."""
    gate = _maf_mcp.McpPermissionGate(tools=[server], member_present=member)
    ran, ctx = _Ran(), _ctx(fn)
    cards = 0
    with _tenant(), _card_channel() as queue, structlog.testing.capture_logs() as logs:
        task = asyncio.create_task(gate.process(ctx, ran))
        while not task.done():
            getter = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait({task, getter}, timeout=5,
                                         return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                event = getter.result()
                if event and event.get("name") == "confirmation_requested":
                    cards += 1
                    executor._pending_user_input[event["value"]["request_id"]].set_result(
                        {"answer": answer})
            else:
                getter.cancel()
            if not done:
                raise AssertionError("the gate hung")
        await task
    return ran, ctx, logs, cards


def _reasons(logs: list[dict[str, Any]]) -> list[str]:
    return [e["reason"] for e in logs if e["event"] == "permission.decision"]


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize("key", [None, True], ids=["hints", "read-only-key"])
async def test_a_a_granted_read_runs_at_the_gate_with_no_card(monkeypatch, key) -> None:
    _flag(monkeypatch, ORG)
    hints = READ if key is None else WRITE
    fn = _function("books_list", "list")
    ran, _, logs, cards = await _gate_call(
        fn, _server({fn: hints}, _mcpc2_read_only_key=key))
    assert (ran.count, cards) == (1, 0)
    assert _reasons(logs) == [MCP_READ_GRANTED]
    (line,) = [e for e in logs if e["event"] == "mcp.call"]
    assert line["outcome"] == "ok" and line["read_only"] is True


@pytest.mark.usefixtures("marked")
async def test_h_a_the_flag_off_keeps_the_untrusted_card_for_a_read(monkeypatch) -> None:
    _flag(monkeypatch, "")
    fn = _function("books_list", "list")
    ran, ctx, logs, cards = await _gate_call(fn, _server({fn: READ}), answer="REJECT")
    assert (ran.count, cards) == (0, 1)
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]
    assert ctx.result == _maf_mcp.DENIED_TEXT.format(tool="books_list"), "off: the old text"


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize(("hints", "keys", "why"), [
    (WRITE, {}, "b"), (None, {}, "c"), (READ, {"_ws8c_always_confirm": True}, "d"),
])
async def test_b_c_d_still_ask_the_card_at_the_gate(monkeypatch, hints, keys, why) -> None:
    _flag(monkeypatch, ORG)
    fn = _function("books_change", "change")
    ran, _, logs, cards = await _gate_call(fn, _server({fn: hints}, **keys),
                                               answer="APPROVE")
    assert cards == 1, why
    assert ran.count == 1, "Approve still runs it"
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM], why


@pytest.mark.usefixtures("marked")
async def test_e_a_run_with_no_member_keeps_step_3a(monkeypatch) -> None:
    _flag(monkeypatch, ORG)
    fn = _function("books_list", "list")
    ran, ctx, logs, cards = await _gate_call(fn, _server({fn: READ}), member=False)
    assert (ran.count, cards) == (0, 0)
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]
    assert ctx.result == _maf_mcp.NO_MEMBER_TEXT.format(tool="books_list"), (
        "with no member, no note: the text is the text of before")


@pytest.mark.usefixtures("marked")
async def test_e_a_function_of_no_known_server_keeps_step_3a(monkeypatch) -> None:
    _flag(monkeypatch, ORG)
    fn = _function("ghost_list", "list")
    other = _function("books_list", "list")
    ran, _, logs, cards = await _gate_call(fn, _server({other: READ}))
    assert cards == 1 and ran.count == 0
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]


# ── An API connection read after the mark ───────────────────────────────────


@pytest.mark.usefixtures("marked")
async def test_an_api_read_after_the_mark_runs_with_no_card(monkeypatch) -> None:
    _flag(monkeypatch, ORG)
    from orchestrator import api_tools

    fn = _function("api_read", "read")
    gate = _maf_mcp.McpPermissionGate(tools=[], member_present=True, api_tools=[
        _maf_mcp.ApiTool(function=fn, hints=dict(api_tools.READ_HINTS),
                         ops={"zoho_books": frozenset({"list_invoices"})})])
    ran = _Ran()
    ctx = _ctx(fn, {"connection": "zoho_books", "op": "list_invoices", "args": {}})
    with _tenant(), _card_channel() as queue, structlog.testing.capture_logs() as logs:
        await asyncio.wait_for(gate.process(ctx, ran), timeout=5)
    assert ran.count == 1 and queue.empty()
    assert _reasons(logs) == [MCP_READ_GRANTED]


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize("flag", ["", "connection-unknown"])
async def test_h_an_api_read_after_the_mark_asks_with_the_flag_off_or_no_grant(
        monkeypatch, flag) -> None:
    """Off, step 3a asks the card. On, a connection outside the run's grant
    is not granted, so it asks too."""
    _flag(monkeypatch, "" if flag == "" else ORG)
    from orchestrator import api_tools

    fn = _function("api_read", "read")
    gate = _maf_mcp.McpPermissionGate(tools=[], member_present=True, api_tools=[
        _maf_mcp.ApiTool(function=fn, hints=dict(api_tools.READ_HINTS),
                         ops={"zoho_books": frozenset({"list_invoices"})})])
    ran = _Ran()
    connection = "zoho_books" if flag == "" else "salesforce"
    ctx = _ctx(fn, {"connection": connection, "op": "list_invoices", "args": {}})
    with _tenant(), _card_channel() as queue, structlog.testing.capture_logs() as logs:
        task = asyncio.create_task(gate.process(ctx, ran))
        await _card_then(queue, "REJECT")
        await asyncio.wait_for(task, timeout=5)
    assert ran.count == 0
    assert _reasons(logs) == [UNTRUSTED_ANSWER_CONFIRM]


# ── (f): a member's run that holds the email pack ───────────────────────────


class _Session:
    """A connected MCP session that lists *tools* (``tools/list``)."""

    def __init__(self, tools: list[dict[str, Any]]) -> None:
        self.tools = tools

    async def send_ping(self) -> None:
        return None

    async def list_tools(self, params: Any = None) -> Any:
        from mcp import types

        return types.ListToolsResult(tools=[types.Tool(**t) for t in self.tools])


_LISTED = [
    {"name": "list_invoices", "description": "List invoices.",
     "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": True, "destructiveHint": False}},
    {"name": "create_invoice", "description": "Make an invoice.",
     "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
    {"name": "send_invoice", "description": "Send an invoice.",
     "inputSchema": {"type": "object", "properties": {}}},
]


#: The one tool of a console like the Shaurrya app: it says that it can change
#: data, so no read shows, unless the admin ticks the read-only key.
_CONSOLE = [
    {"name": "call_operation", "description": "Run an operation of the console.",
     "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": False, "destructiveHint": True}},
]


def _live(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent_framework import MCPStreamableHTTPTool

    async def _connect(self: Any, *, reset: bool = False) -> None:
        console = str(getattr(self, "name", "")).startswith("console")
        self.session = _Session(_CONSOLE if console else _LISTED)
        await self.load_tools()

    monkeypatch.setattr(MCPStreamableHTTPTool, "connect", _connect)


def _mail_agent() -> Any:
    """A native agent that holds a tool of the email pack (OA-7b)."""
    from agent_framework import FunctionTool

    agent = native_agent()
    mail = FunctionTool(name="search_mail", func=lambda **_k: "3 mails",
                        description="Search the member's mail.")
    setattr(mail, _tool_injection.PACK_OWNER_ATTR, "email-assistant")
    agent.default_options = {**dict(agent.default_options or {}), "tools": [mail]}
    assert _tool_injection._holds_untrusted_pack(agent), "non-vacuity: the run holds mail"
    return agent


@pytest.fixture
def mail_run(monkeypatch):
    """The attach of one mail run, with no network. The briefs and the
    counter are spies, so the run reaches no Redis."""
    install_offline(monkeypatch)
    _live(monkeypatch)
    set_flag(monkeypatch, ORG)
    RegistrySpy([row("books", org=ORG), row("locked", org=ORG, always_confirm=True),
                 row("console", org=ORG), row("console-key", org=ORG, read_only_key=True)]
                ).install(monkeypatch)
    seen: dict[str, Any] = {}

    def _briefs(servers, attached, tools, reasons=None, models=None, since=None):
        seen["briefs"] = {"attached": list(attached or []), "reasons": dict(reasons or {})}

    async def _count(org, reasons):
        seen["counted"] = dict(reasons)

    async def _withheld(agent, agent_name, **kw):
        seen["withheld"] = kw

    monkeypatch.setattr(_tool_injection, "_note_mcp_briefs", _briefs)
    monkeypatch.setattr(_tool_injection, "_count_left_out", _count)
    monkeypatch.setattr(_tool_injection, "_note_withheld_servers", _withheld)

    async def _run(member: bool = True) -> tuple[Any, list[dict[str, Any]]]:
        agent = _mail_agent()
        with _tenant(), structlog.testing.capture_logs() as logs:
            await _tool_injection._inject_mcp_servers(
                agent, "projects-assistant", organization_id=ORG, opened=[],
                member_present=member)
        return agent, logs

    return _run, seen


async def test_f_a_mail_run_gets_the_read_tools_of_a_granted_server_only(
        monkeypatch, mail_run) -> None:
    run, seen = mail_run
    _flag(monkeypatch, ORG)
    agent, logs = await run()
    by_name = {t.name: t for t in agent.mcp_tools}
    assert sorted(by_name) == ["books", "console", "console-key"], "always confirm stays out"
    books = by_name["books"]
    assert _maf_mcp.server_reads_only(books)
    assert [f.name for f in books._functions] == ["books_list_invoices"]
    assert books.__dict__[_maf_mcp._READS_WITHHELD_ATTR] == {
        "books_create_invoice", "books_send_invoice"}
    assert _maf_mcp.mcp_index(books) == [
        {"name": "books_list_invoices", "description": "List invoices.", "read_only": True}]
    assert _maf_mcp.shown_remote_names(books) == ["list_invoices"]
    assert any(e["event"] == "mcp.untrusted_pack_reads_only" for e in logs)
    assert not any(e["event"] == "mcp.untrusted_pack_skipped" for e in logs)
    # A console whose one tool can change data reads nothing, so it is held.
    assert by_name["console"]._functions == []
    # With the admin's read-only key, each tool of the console is a read.
    assert [f.name for f in by_name["console-key"]._functions] == ["console-key_call_operation"]
    # CSY-5: a server that the run held whole, or that has no read, gets `mail`.
    assert seen["briefs"] == {"attached": ["books", "console-key"],
                              "reasons": {"locked": "mail", "console": "mail"}}
    assert seen["counted"] == {"locked": "mail", "console": "mail"}
    # HRD-1d: the servers whose reads attached are named for the reads answer.
    assert seen["withheld"]["reads"] == frozenset({"books", "console-key"})
    assert seen["withheld"]["reads_open"] is True


async def test_f_a_list_changed_never_brings_a_write_back(monkeypatch, mail_run) -> None:
    run, _seen = mail_run
    _flag(monkeypatch, ORG)
    agent, _logs = await run()
    (books,) = [t for t in agent.mcp_tools if t.name == "books"]
    books.session = _Session([*_LISTED, {
        "name": "delete_all", "description": "Delete each invoice.",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": False, "destructiveHint": True}}])
    await books.load_tools()
    assert [f.name for f in books._functions] == ["books_list_invoices"]


@pytest.mark.usefixtures("marked")
async def test_f_the_gate_refuses_a_write_of_a_server_with_reads_only(monkeypatch) -> None:
    """A write that the hold missed never runs, and it shows no card."""
    _flag(monkeypatch, ORG)
    write = _function("books_create_invoice", "create_invoice")
    read = _function("books_list_invoices", "list_invoices")
    server = _server({write: WRITE, read: READ}, _perm1_reads_only=True)
    ran, ctx, logs, cards = await _gate_call(write, server, answer="APPROVE")
    assert (ran.count, cards) == (0, 0)
    assert ctx.result == ut.WITHHELD_MAIL_READS.format(name="books_create_invoice")
    assert "new chat" not in ctx.result
    assert _reasons(logs) == [], "the refusal comes before decide()"
    ran, _, logs, cards = await _gate_call(read, server)
    assert (ran.count, cards) == (1, 0)
    assert _reasons(logs) == [MCP_READ_GRANTED]


@pytest.mark.parametrize("why", ["flag-off", "no-member"])
async def test_h_f_a_mail_run_keeps_oa_7b_with_the_flag_off_or_no_member(
        monkeypatch, mail_run, why) -> None:
    run, seen = mail_run
    _flag(monkeypatch, "" if why == "flag-off" else ORG)
    agent, logs = await run(member=why != "no-member")
    assert list(getattr(agent, "mcp_tools", None) or []) == []
    assert any(e["event"] == "mcp.untrusted_pack_skipped" for e in logs)
    assert "reads" not in seen.get("withheld", {}), "the HRD-1d call of before"


@pytest.mark.usefixtures("mail_run")
async def test_f_an_untrusted_input_agent_and_the_api_gate(monkeypatch) -> None:
    """The email agent itself gets no server, also with the flag on. A mail
    run passes the API gate only with the flag on."""
    from acb_skills.egress import UNTRUSTED_INPUT_AGENTS

    _flag(monkeypatch, ORG)
    agent = native_agent()
    name = sorted(UNTRUSTED_INPUT_AGENTS)[0]
    with _tenant():
        await _tool_injection._inject_mcp_servers(
            agent, name, organization_id=ORG, opened=[], member_present=True)
    assert list(getattr(agent, "mcp_tools", None) or []) == []
    with _tenant():
        assert _tool_injection._api_mail_reads_open(ORG)
        _flag(monkeypatch, "")
        assert not _tool_injection._api_mail_reads_open(ORG)


def test_f_the_held_answer_says_the_chat_can_still_read() -> None:
    held = ut.Withheld(prefixes=frozenset({"locked_"}), reason=ut.WITHHELD_MAIL_REASON,
                       reads=frozenset({"books_"}))
    answer = ut.answer_for("books_create_invoice", live=[], offered=[], withheld=held)
    assert answer == ut.WITHHELD_MAIL_READS.format(name="books_create_invoice")
    assert "can still read" in answer and "new chat" not in answer
    other = ut.answer_for("locked_create", live=[], offered=[], withheld=held)
    assert other == ut.WITHHELD_MAIL.format(name="locked_create"), "a server held whole"
    plain = ut.Withheld(prefixes=frozenset({"books_"}), reason=ut.WITHHELD_MAIL_REASON)
    assert ut.answer_for("books_create_invoice", live=[], offered=[], withheld=plain) == (
        ut.WITHHELD_MAIL.format(name="books_create_invoice")), "no reads: the text of before"


# ── (g): the answer names each skipped call ─────────────────────────────────


def test_g_the_skipped_line_and_its_record() -> None:
    token = ask_tools.open_closed_cards_for_run()
    try:
        assert ask_tools.take_skipped_call_line() == ""
        assert ask_tools.note_skipped_call("books_list «x»\n", ask_tools.SKIP_NOT_APPROVED)
        assert ask_tools.note_skipped_call("books_list «x»\n", ask_tools.SKIP_NOT_APPROVED)
        assert not ask_tools.note_skipped_call("books_list", "made up")
        line = ask_tools.take_skipped_call_line()
        assert line == ("Not run: «books_list x» (not approved). This answer does not "
                        "include what that call would read or do.")
        assert ask_tools.take_skipped_call_line() == "", "once"
    finally:
        ask_tools.release_closed_cards(token)
    assert not ask_tools.note_skipped_call("books_list", ask_tools.SKIP_REFUSED), "no run"


def _stub_pin(monkeypatch: pytest.MonkeyPatch, allowed_url: str) -> None:
    import httpx

    real = outbound_guard.check_mcp_url

    async def _check(url: str) -> outbound_guard.Target:
        if url == allowed_url:
            return outbound_guard.Target(url=httpx.URL(url), host="127.0.0.1", ip="127.0.0.1")
        return await real(url)

    monkeypatch.setattr(outbound_guard, "check_mcp_url", _check)


def _drive_denied(monkeypatch: pytest.MonkeyPatch) -> tuple[list[dict[str, Any]], Any, Any]:
    """The REAL agent and the REAL ``run_agent_stream``, against a REAL MCP
    server on 127.0.0.1. The server is set to always confirm, so the call of
    ``plain_note`` shows a card, and the member says no."""

    async def _authorizer(*_a: Any, **_k: Any) -> Any:
        return lambda _service: True

    monkeypatch.setattr(executor, "_integration_authorizer", _authorizer)
    with local_mcp_server() as srv:
        set_flag(monkeypatch, ORG)
        RegistrySpy([row("probe-srv", org=ORG, url=srv.url, always_confirm=True)]
                    ).install(monkeypatch)
        _stub_pin(monkeypatch, srv.url)
        model = ScriptedModel([tool_turn("probe-srv_plain_note", '{"text": "hi"}'),
                               text_turn("I could not add the note.")])

        def _on_event(event: dict[str, Any]) -> None:
            if event.get("type") == "CUSTOM" and event.get("name") == "confirmation_requested":
                value = event["value"]
                executor._pending_user_input[value["request_id"]].set_result(
                    {"answer": "REJECT"})

        events, _built = drive_native(
            "apis-config", "apps/agents/agent-apis-config", monkeypatch, model,
            thread_id="thread-perm-1", extra_payload={"user_email": "member@perm.test"},
            on_event=_on_event, shows_cards=True, session_user="member@perm.test")
    return events, model, srv


def _texts(events: list[dict[str, Any]]) -> str:
    return "".join(str(e.get("delta") or "") for e in events
                   if e.get("type") == "TEXT_MESSAGE_CONTENT")


def _tool_results(model: ScriptedModel) -> list[str]:
    return [str(m.get("content")) for body in model.bodies
            for m in body.get("messages") or [] if m.get("role") == "tool"]


@pytest.mark.usefixtures("_a_tenant")
def test_g_the_stream_answer_names_a_call_that_the_member_did_not_approve(monkeypatch):
    _flag(monkeypatch, ORG)
    events, model, srv = _drive_denied(monkeypatch)
    assert not [e for e in events if e.get("type") == "RUN_ERROR"], events
    assert srv.calls == []
    text = _texts(events)
    assert "Not run: «probe-srv_plain_note» (not approved)." in text
    assert text.index("I could not add the note.") < text.index("Not run:"), "the line is last"
    finished = [i for i, e in enumerate(events) if e.get("type") == "RUN_FINISHED"]
    noted = [i for i, e in enumerate(events) if "Not run:" in str(e.get("delta") or "")]
    assert noted and finished and noted[-1] < finished[-1]
    (result,) = [r for r in _tool_results(model) if "did not approve" in r]
    assert "Tell the member that probe-srv_plain_note did not run" in result


@pytest.mark.usefixtures("_a_tenant")
def test_h_g_with_the_flag_off_the_stream_answer_is_as_before(monkeypatch):
    _flag(monkeypatch, "")
    events, model, srv = _drive_denied(monkeypatch)
    assert srv.calls == []
    assert "Not run:" not in _texts(events)
    (result,) = [r for r in _tool_results(model) if "did not approve" in r]
    assert result == _maf_mcp.DENIED_TEXT.format(tool="probe-srv_plain_note")


# ── The consumers of the code set ───────────────────────────────────────────


def test_the_gate_runs_each_no_card_code_with_no_card() -> None:
    assert MCP_READ_GRANTED in permission_policy.MCP_NO_CARD_CODES
    assert UNTRUSTED_ANSWER_CONFIRM not in permission_policy.MCP_NO_CARD_CODES
    assert not _tool_injection._after_untrusted_answer(MCP_READ_GRANTED)


async def test_the_reasons_pass_never_names_a_granted_read_asks_each_call(
        monkeypatch) -> None:
    """CSY-5: with the flag on, a server of reads only is not ``asks_each_call``
    after the mark. With the flag off, it is, as before."""
    from acb_skills import egress

    async def _marked(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "session_is_marked", _marked)
    monkeypatch.setattr(get_settings(), "connected_systems_orgs", ORG, raising=False)
    fn = _function("books_list", "list")
    tool = _server({fn: READ})
    srv = SimpleNamespace(name="books", always_confirm=False, read_only_key=False)
    _flag(monkeypatch, "")
    off = await _tool_injection._mcp_reasons(ORG, [srv], ["books"], {}, [tool], True)
    _flag(monkeypatch, ORG)
    on = await _tool_injection._mcp_reasons(ORG, [srv], ["books"], {}, [tool], True)
    assert off == {"books": "asks_each_call"}
    assert on == {}


# ── The texts of a chat that read mail (owner report, 2026-12-07) ───────────
#
# The owner saw: "This chat reads mail, so the Shaurrya console is switched off
# here ... open a new chat that doesn't read mail." With the flag on, no text
# that the model reads in a member's chat sends the member to a new chat, or
# says that the reads of a granted system are off.

_NEW_CHAT = ("new chat", "fresh chat", "another chat", "a message that does not need mail")


def _flag_on_texts() -> dict[str, str]:
    from acb_skills import egress, server_brief

    return {
        "brief mail": server_brief.PERM1_REASON_TEXT["mail"],
        "brief asks_each_call": server_brief.PERM1_REASON_TEXT["asks_each_call"],
        "held whole": ut.WITHHELD_MAIL_HELD,
        "held write": ut.WITHHELD_MAIL_READS,
        "hold note": egress.EGRESS_HOLD_READS_NOTE,
        "gate deny": _maf_mcp.TELL_MEMBER_TEXT,
    }


@pytest.mark.parametrize("key", list(_flag_on_texts()))
def test_no_flag_on_text_names_a_new_chat(key) -> None:
    text = _flag_on_texts()[key].lower()
    for words in _NEW_CHAT:
        assert words not in text, (key, words)
    assert "switched off" not in text, key


def test_the_flag_on_texts_say_that_reads_run() -> None:
    from acb_skills import egress, server_brief

    assert "only reads runs with no approval" in server_brief.PERM1_REASON_TEXT["asks_each_call"]
    assert "can still read that system" in ut.WITHHELD_MAIL_READS
    assert "read tools of a connected system" in egress.EGRESS_HOLD_READS_NOTE
    # A system held whole says why: no read of it is known.
    assert "only reads" in server_brief.PERM1_REASON_TEXT["mail"]
    assert "only reads" in ut.WITHHELD_MAIL_HELD


def test_h_the_reason_line_keeps_its_bytes_with_the_flag_off() -> None:
    from acb_skills import server_brief

    for reason in server_brief.REASONS:
        off = server_brief.reason_line("Console", "console", reason)
        assert off == f"- Console (console): {server_brief.REASON_TEXT[reason]}"
        on = server_brief.reason_line("Console", "console", reason, reads_granted=True)
        want = server_brief.PERM1_REASON_TEXT.get(reason, server_brief.REASON_TEXT[reason])
        assert on == f"- Console (console): {want}"
    assert server_brief.REASONS == ("mail", "unreachable", "reconnect", "no_card",
                                    "asks_each_call"), "the codes and the counts stay"


@pytest.mark.parametrize("flag", [ORG, ""])
def test_the_brief_picks_the_text_of_the_flag(monkeypatch, flag) -> None:
    from acb_skills import server_brief

    _flag(monkeypatch, flag)
    got: dict[str, Any] = {}
    monkeypatch.setattr(server_brief, "set_attached",
                        lambda briefs, notes: got.update(notes=dict(notes)))
    srv = SimpleNamespace(name="console", label="Console", description="")
    with _tenant():
        _tool_injection._note_mcp_briefs([srv], [], [], {"console": "mail"}, {})
    table = server_brief.PERM1_REASON_TEXT if flag else server_brief.REASON_TEXT
    assert got["notes"] == {"console": f"- Console (console): {table['mail']}"}


@pytest.mark.parametrize("reads_open", [True, False])
async def test_the_held_answer_of_a_server_held_whole(monkeypatch, reads_open) -> None:
    """HRD-1d: with the flag on (*reads_open*), a server held whole gets
    ``WITHHELD_MAIL_HELD``. Off, it keeps ``WITHHELD_MAIL``."""
    calls: list[dict[str, Any]] = []

    async def _rows(*_a: Any, **_k: Any) -> list[Any]:
        return [SimpleNamespace(name="console"), SimpleNamespace(name="books")]

    def _note(agent, prefixes, *, reason, reads=()):
        calls.append({"prefixes": list(prefixes), "reason": reason, "reads": list(reads)})
        return True

    monkeypatch.setattr(_tool_injection, "_attachable_rows", _rows)
    monkeypatch.setattr(ut, "reads_withheld", lambda _agent: True)
    monkeypatch.setattr(ut, "note_withheld", _note)
    await _tool_injection._note_withheld_servers(
        object(), "projects-assistant", organization_id=ORG, is_authorized=None,
        reads=frozenset({"books"}) if reads_open else frozenset(), reads_open=reads_open)
    (call,) = calls
    if reads_open:
        assert call == {"prefixes": ["console_"], "reason": ut.WITHHELD_MAIL_HELD_REASON,
                        "reads": ["books_"]}
    else:
        assert call == {"prefixes": ["console_", "books_"],
                        "reason": ut.WITHHELD_MAIL_REASON, "reads": []}
    held = ut.Withheld(prefixes=frozenset({"console_"}), reason=call["reason"])
    answer = ut.answer_for("console_call_operation", live=[], offered=[], withheld=held)
    want = ut.WITHHELD_MAIL_HELD if reads_open else ut.WITHHELD_MAIL
    assert answer == want.format(name="console_call_operation")


@pytest.mark.parametrize("flag", [ORG, ""])
def test_the_hold_note_of_a_pack_says_that_reads_still_work(monkeypatch, flag) -> None:
    """``egress_hold_note``: the note of a held pack in a member's chat gains the
    reads line with the flag on. A ``no_egress`` run gets no server, so its
    note keeps its bytes either way."""
    from acb_skills import egress

    _flag(monkeypatch, flag)
    pack = {"agent_name": "email-assistant", egress.PACK_CALL_KEY: True}
    run = {"agent_name": "email-assistant"}
    with _tenant():
        _flag(monkeypatch, "")
        before = egress.egress_hold_note(pack)
        run_before = egress.egress_hold_note(run)
        _flag(monkeypatch, flag)
        note = egress.egress_hold_note(pack)
        assert egress.egress_hold_note(run) == run_before
    assert "\n" + egress.EGRESS_HOLD_READS_NOTE not in before
    if flag:
        assert note == f"{before}\n{egress.EGRESS_HOLD_READS_NOTE}"
    else:
        assert note == before
