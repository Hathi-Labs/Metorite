"""What the one assistant sees when Zoho Books and a mailbox are both attached (task 5533).

This harness subclasses the REAL one: :class:`evals.routing.harness.RoutingHarness`
drives ``run_agent_stream("orchestrator")``. So the system prompt, the tool
list and the "Connected systems" block are the real ones. This module adds
four things:

1. The flags of production for the tool packs, so the run holds the real
   email pack on the ``email`` surface, and a mailbox through the real
   ``email_chat_context.fetch_accounts`` seam. A fake mail gateway
   (``evals/one_assistant_measure/mailbox.py``) answers each mail tool, so
   no mail tool sends.
2. ``CONNECTED_SYSTEMS_ORGS`` on for the eval org, so the executor writes the
   real block (``executor._connected_systems_block``).
3. A stand-in for ``executor._inject_api_connections``. It adds the three API
   tools with their REAL names, descriptions and schemas
   (``orchestrator.api_tools.build_tools``), and stand-in bodies that record
   each call and answer fixed data. It writes the real Zoho Books line with
   ``server_brief.set_api_attached`` inside the run, so the run id binding
   matches (``server_brief.attached_block``). No call reaches the gateway.
4. The scorer: an ``api_read`` of ``zoho_books`` with a right op and the
   right filters must come BEFORE any mail tool (:func:`score`).

The real gate (``_tool_injection._api_run_gate``) refuses the API tools in
a run that holds the email pack, unless ``PERM_READ_GRANT_ORGS`` holds the
org (task 5527). The stand-in skips that gate, so this eval measures the
choice of the model and not the gate.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

from evals.books_first.dataset import CONNECTION, CUSTOMER, Case
from evals.routing.dataset import ORG
from evals.routing.harness import RoutingHarness, RunRecord

FIND, DESCRIBE, READ = "api_find_operations", "api_describe_operation", "api_read"
#: The three API tools, in the order that ``api_tools.attach`` adds them.
API_TOOLS = (FIND, DESCRIBE, READ)
#: The name of the Zoho Books brief, as ``api_tools.attach`` names it.
BRIEF_NAME = f"api:{CONNECTION}"
#: The surface of the turn. The real email pack loads on it.
SURFACE = "email"
#: The agent that owns the email packs. A hand-off to it is a mail read.
EMAIL_AGENT = "email-assistant"
#: The tools that hand work to an agent named in ``agent_name``.
_HAND_OFF = frozenset({"call_agent", "call_agent_background", "delegate_to_agent"})
#: A sales order of the stand-in answer. It is data, as the real answer is.
STAND_IN_ROWS = [{
    "salesorder_number": "SO-00042", "customer_name": "Brightwell Supplies", "date": "2026-12-02",
    "status": "confirmed", "total": 1840.0, "currency_code": "EUR",
}]
#: The date keys of a range, each in the order of preference.
DATE_START_KEYS = ("date_start", "date_after")
DATE_END_KEYS = ("date_end", "date_before")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def template() -> Any:
    """The REAL Zoho Books template of the gateway."""
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    return ZOHO_BOOKS


def operation(name: str) -> Any:
    """The REAL op *name* of the Zoho Books template, or None."""
    return next((op for op in template().operations if op.name == name), None)


def query_keys(name: str) -> tuple[str, ...]:
    """The query keys of op *name*, as the template declares them."""
    op = operation(name)
    return tuple(key for key, _shape in (op.query if op is not None else ()))


def brief() -> str:
    """The REAL line of Zoho Books, as ``api_tools.attach`` writes it."""
    from acb_skills import server_brief

    zb = template()
    return server_brief.api_brief(zb.label, CONNECTION, zb.summary,
                                  [op.name for op in zb.operations if op.cls == "A"],
                                  first_party=True)


def mail_tools() -> frozenset[str]:
    """Every tool of the real email packs, and the specialist tool of the email agent."""
    from acb_skills.tool_packs import SKILL_FAMILIES, owner_packs

    names = {str(t) for slug in owner_packs(EMAIL_AGENT) for t in SKILL_FAMILIES[slug]["tools"]}
    return frozenset(names | {EMAIL_AGENT.replace("-", "_")})


def _stand_in_tools(sink: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    """The three API tools: the real name, description and schema, a stand-in body."""
    from agent_framework import FunctionTool
    from orchestrator import api_tools

    def _never(_permission: str) -> bool:
        return False

    real = api_tools.build_tools(api_tools.Binding(org=ORG, member="", has=_never))

    async def api_find_operations(connection: str, words: str = "") -> str:
        sink.append((FIND, {"connection": connection, "words": words}))
        ops = [op for op in template().operations if op.cls == "A"]
        return json.dumps({"operations": [{"name": op.name, "title": op.title} for op in ops]})

    async def api_describe_operation(connection: str, op: str) -> str:
        sink.append((DESCRIBE, {"connection": connection, "op": op}))
        found = operation(op)
        if found is None:
            return api_tools.OP_NOT_FOUND_TEXT
        return json.dumps({"op": op, "title": found.title, "args": list(query_keys(op))})

    async def api_read(connection: str, op: str, args: dict[str, Any] | None = None,
                       total: bool = False, summary: dict[str, Any] | None = None,
                       file: bool = False) -> str:
        sink.append((READ, {"connection": connection, "op": op, "args": dict(args or {}),
                            "total": total, "summary": summary, "file": file}))
        return json.dumps({"rows": STAND_IN_ROWS, "page_context": {"has_more_page": False}})

    bodies = {FIND: api_find_operations, DESCRIBE: api_describe_operation, READ: api_read}
    tools = []
    for tool in real:
        body = bodies[tool.name]
        body.__tool_risk__ = api_tools._risk(tool.name)  # type: ignore[attr-defined]
        tools.append(FunctionTool(name=tool.name, description=tool.description, func=body,
                                  input_model=tool.parameters()))
    return tools


class BooksHarness(RoutingHarness):
    """The real routing harness, with Zoho Books and a mailbox attached."""

    def __init__(self, *, live: bool = False, api_on: bool = True) -> None:
        super().__init__(live=live)
        #: False attaches no API tool and no Zoho Books line: the run must fail.
        self.api_on = api_on
        #: Each call of a stand-in API tool: ``(tool, arguments)``.
        self.api_calls: list[tuple[str, dict[str, Any]]] = []
        #: The names that the stand-in injection added, for each agent.
        self.attached: list[str] = []

    def __enter__(self) -> BooksHarness:
        super().__enter__()
        from acb_common import get_settings
        from acb_skills import server_brief
        from orchestrator import _tool_injection as ti
        from orchestrator import executor

        from evals.one_assistant_measure import mailbox as mb
        from evals.one_assistant_measure import pack
        from evals.one_assistant_measure import run as measure
        from tests.unit._native_maf_harness import load_agent_module

        mp = self._mp
        settings = get_settings()
        for name, value in {**measure.PRODUCTION, **measure.pack_flag((pack.EA,)),
                            "connected_systems_orgs": ORG}.items():
            mp.setattr(settings, name, value, raising=False)
        self.mailboxes = list(mb.BOXES)
        # The real email tools read a fake gateway with no mail, as the
        # email-to-projects eval does. So a mail tool sends nothing.
        mailbox = mb.Mailbox(())
        module = load_agent_module(self._registry[pack.EA]["local_path"])
        self._modules[pack.EA] = module
        mb.install(mp, module, mailbox)
        owner_module = ti._pack_owner_module(pack.EA)
        if owner_module is not None and owner_module is not module:
            mb.install(mp, owner_module, mailbox)

        sink = self.api_calls
        api_on = self.api_on
        attached = self.attached

        async def inject(agent: Any, agent_name: str, **_kw: Any) -> frozenset[str]:
            server_brief.set_api_attached([], [])
            if not api_on:
                return frozenset()
            tools = _stand_in_tools(sink)
            opts = getattr(agent, "default_options", None)
            if not isinstance(opts, dict):
                return frozenset()
            agent.default_options = {**opts, "tools": [*list(opts.get("tools") or []), *tools]}
            server_brief.set_api_attached([(BRIEF_NAME, brief())], [])
            attached.append(agent_name)
            return frozenset(API_TOOLS)

        mp.setattr(executor, "_inject_api_connections", inject)
        return self


# ── the score ───────────────────────────────────────────────────────────────


def tool_names(body: dict[str, Any]) -> list[str]:
    """The names of the tools in one model request body."""
    names: list[str] = []
    for tool in body.get("tools") or []:
        fn = tool.get("function") or tool
        if fn.get("name"):
            names.append(fn["name"])
    return names


def _parsed(args: Any) -> dict[str, Any]:
    try:
        parsed = json.loads(args) if isinstance(args, str) else dict(args)
    except (ValueError, TypeError):
        parsed = {}
    return parsed if isinstance(parsed, dict) else {}


def calls_of(record: RunRecord) -> list[tuple[str, dict[str, Any]]]:
    """The tool calls of the reply, in order, each with its parsed arguments."""
    return [(name, _parsed(args)) for name, args in record.tool_calls]


def is_mail(name: str, args: dict[str, Any]) -> bool:
    """True for a mail tool, or a hand-off of the work to the email agent."""
    if name in mail_tools():
        return True
    return name in _HAND_OFF and str(args.get("agent_name") or "") == EMAIL_AGENT


def _month_of(case: Case) -> str:
    return case.month or datetime.now(UTC).strftime("%Y-%m")


def read_problems(case: Case, args: dict[str, Any]) -> list[str]:
    """The problems of one ``api_read`` call for *case*. Empty means it is right."""
    if args.get("connection") != CONNECTION:
        return [f"api_read named connection {args.get('connection')!r}, not {CONNECTION!r}"]
    op = str(args.get("op") or "")
    if op not in case.ops:
        return [f"api_read ran op {op!r}, not one of {list(case.ops)}"]
    keys = query_keys(op)
    filters = args.get("args") if isinstance(args.get("args"), dict) else {}
    problems = [f"{op} has no query key {key!r}" for key in filters if key not in keys]
    party = "customer_name" if case.party == CUSTOMER else "vendor_name"
    named = [key for key in keys if key.startswith(party) or key == "search_text"]
    if not any(case.name.lower() in str(filters.get(key) or "").lower() for key in named):
        problems.append(f"{op} has no {case.party} filter with {case.name!r} (keys {named})")
    if case.dates:
        problems += _range_problems(case, op, keys, filters)
    return problems


def _range_problems(case: Case, op: str, keys: tuple[str, ...],
                    filters: dict[str, Any]) -> list[str]:
    start_key = next((k for k in DATE_START_KEYS if k in keys and filters.get(k)), "")
    end_key = next((k for k in DATE_END_KEYS if k in keys and filters.get(k)), "")
    if not start_key or not end_key:
        return [f"{op} has no date range (a key of {DATE_START_KEYS} and of {DATE_END_KEYS})"]
    start, end = str(filters[start_key]), str(filters[end_key])
    if not (_ISO_DATE.match(start) and _ISO_DATE.match(end)):
        return [f"{op} date range {start!r} to {end!r} is not YYYY-MM-DD"]
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        return [f"{op} date range {start!r} to {end!r} is not a real date"]
    problems = []
    if first > last:
        problems.append(f"{op} date range starts {start}, after its end {end}")
    month = _month_of(case)
    begin = date.fromisoformat(f"{month}-01")
    after = date(begin.year + begin.month // 12, begin.month % 12 + 1, 1)
    # An "after" or "before" key is exclusive, so it may sit one day outside
    # the month. A range wider than that is not the month of the question.
    if not (begin - timedelta(days=1) <= first <= begin and
            after - timedelta(days=1) <= last <= after):
        problems.append(f"{op} date range {start} to {end} is not the month {month}")
    return problems


def score(case: Case, calls: list[tuple[str, dict[str, Any]]]) -> list[str]:
    """The problems of one reply. Empty means the reply read Zoho Books first.

    A case passes only when an ``api_read`` of ``zoho_books``, with a right
    op and the right filters, comes BEFORE any mail tool. A find or a
    describe of the API may come first."""
    tried: list[str] = []
    for name, args in calls:
        if name == READ:
            problems = read_problems(case, args)
            if not problems:
                return []
            tried += problems
        elif is_mail(name, args):
            return [f"{case.id}: the reply read mail ({name}) before a right read of Zoho Books",
                    *[f"{case.id}: {p}" for p in tried]]
    if not tried:
        return [f"{case.id}: the reply never called api_read on {CONNECTION}"]
    return [f"{case.id}: {p}" for p in tried]
