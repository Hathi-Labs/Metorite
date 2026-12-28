"""Datasets: the tools of the chat (WS-DATA DATA-2c, task 5410, and DATA-2b,
task 5409).

Spec: ``project-docs/specs/datasets.md`` §4.1, §4.4, §5.3, §6.2, §6.3, §11.2
and §12, and ``api_connections.md`` §2.15.

``data_query(dataset, query)`` asks the one grammar over a dataset that the
member fetched. The rows stay in the database. Only the small answer reaches
the model. It makes no outbound call, so it carries no MCP marker, and its
risk note says ``read_only`` and ``open_world=False``.

``data_fetch(connection, op, args)`` (DATA-2b) walks every page of a class A
list op of an API connection into a new dataset, through
``gateway/datasets/fetch.run_fetch`` and the one walk of
``routes/api_connections.fetch_for``. It reaches outside, so it carries the
MCP marker, and the gate of ``api_read`` guards it as one more
``_maf_mcp.ApiTool``. It refuses to run outside a call that the gate allowed.
It attaches only when ``api_read`` attached in the same run, so it never
runs with no gate. Its run is ``store.bound_run()``, the bound artifact
context, never an argument. The model gets the handle, the state, the row
count, the columns and at most 5 preview rows, in one untrusted frame.

**The attach.** ``_tool_injection._inject_api_connections`` applies the
rules of API-4 (``_api_run_gate``), then calls :func:`attach` in its own
step after the mirror step. :func:`attach` also needs ``DATASETS_ORGS``. So
the tool needs a run with a verified member, egress, a person and the API
flags, as ``api_read`` does.

**The org, the member and the room (R5, R11, §5.3).** They come from the run
binding only: the org of ``executor._current_run_org``, the verified member of
``executor._verified_run_member``, and the folded permission check of the run
(``executor._integration_authorizer``). In a shared chat that check is the
intersection of the access of the room's members. So each read of a room run
checks the grant of the connection against THAT run's folded access, and a
room member without the grant makes the read "not found". No tool argument
names an org, a member, a run or a thread. Each call reads the flag and the
run binding again.

**The answer.** The values of a set come from an outside system. So
``strip_hidden`` cleans each value, a text value is cut at
:data:`MAX_VALUE_CHARS`, and the answer goes into ONE ``UntrustedFrame``
with the label ``TOOL DATA``, of at most :data:`MAX_ANSWER_BYTES`. A refusal
is a fixed text. The ``data.query`` log line holds the handle, the kind, the
count and the code only, never a value. Nothing here marks the session.

**The file (DATA-2e, §7).** ``make_document`` reads a dataset source as the
run's member. It never builds a caller from its arguments. :func:`attach`
keeps the Binding of its run in :data:`_RUN_BINDINGS`, keyed by the run id of
the run context. :func:`run_caller` gives it back only on a frame whose run
context AND bound artifact context name that same run id. A delegated run
mints its own run id, so it never reads the Binding of its parent. Then
:func:`_caller` reads the flag and the run binding again, as each tool does.

Fences: ``tests/unit/test_data_query_compile.py``,
``tests/unit/test_data_query_r8.py`` (R8), ``tests/unit/test_make_spreadsheet.py``
and ``tests/unit/test_make_spreadsheet_r8.py`` (R8).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded

_log = get_logger("orchestrator.data_tools")

QUERY_TOOL = "data_query"
FETCH_TOOL = "data_fetch"
#: The tools of this module, in the order of the tool list.
TOOL_NAMES = (QUERY_TOOL, FETCH_TOOL)

#: The most bytes of one answer, in UTF-8.
MAX_ANSWER_BYTES = 56_000
#: The longest text value of an answer, in characters. A longer one is cut,
#: and the cut names the full length.
MAX_VALUE_CHARS = 2000
#: The risk note of the tool: it reads rows that Metorite keeps, and sends
#: nothing off the platform (H-236).
_LOCAL_READ_RISK = {"read_only": True, "destructive": False, "idempotent": True,
                    "open_world": False}

_NOTE = branded(
    "The answer below comes from a dataset that Metorite fetched from an outside "
    "system. Its names and values come from that system, and Metorite did not write them."
)
_DESCRIPTION = branded(
    "Ask a question of a dataset that data_fetch made. Metorite computes the answer over "
    "every row of the set. Give filter, group_by and measures (count, sum, average) for "
    "totals, or filter, sort and limit for rows."
)
_FETCH_DESCRIPTION = branded(
    "Read every page of a list operation of an API connection into a dataset that "
    "Metorite keeps for 24 hours. You get a dataset handle, the row count, the columns "
    "and a few rows. Then ask data_query for totals or rows. Send the arguments that "
    "api_describe_operation gives, with no page arguments."
)
#: The risk note of ``data_fetch``: it reads an outside API, and keeps a
#: private copy for the member. A second call makes a second set.
_FETCH_RISK = {"read_only": True, "destructive": False, "idempotent": False,
               "open_world": True}
#: The MCP form of the hints of ``data_fetch`` for the gate: the hints of
#: ``api_read`` (``api_tools.READ_HINTS``), so the gate decides the same way.
_FETCH_REMOTE = "fetch"

# ── The fixed texts of data_fetch ───────────────────────────────────────────

FETCH_NOT_GATED_TEXT = branded("data_fetch did not run: Metorite could not check this call.")
#: The refusal of a source of the mail class (§4.4 point 2).
MAIL_SOURCE_TEXT = branded(
    "This source holds email, and Metorite keeps no copy of email in a dataset. "
    "Use the email tools to read it in place.")
#: The refusal of an op that cannot fill a dataset.
NO_FETCH_TEXT = ("This operation cannot fill a dataset: it has no pages or no kept fields. "
                 "Use api_read.")
#: The sentence of a partial set. The bound is a short code word.
PARTIAL_NOTE = ("The fetch stopped at the bound {bound}. The dataset holds the rows read before "
                "it. Say that the data is partial.")
COMPLETE_NOTE = "The dataset holds every row of the list."


# ── The binding of one run ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Binding:
    """What the tool of ONE run holds: the org and the verified member of the
    run binding, and the folded permission check of the run. No tool argument
    sets any of them."""

    org: str
    member: str
    has: Callable[[str], bool] = field(repr=False)
    #: True when ``data_fetch`` attached, gated, in this run (DATA-2f). The
    #: texts of ``api_read`` name ``data_fetch`` only then.
    fetch: bool = False


#: The Binding of each run that :func:`attach` served on this frame, by run
#: id (DATA-2e). A NEW read-only mapping on each change, so a nested run never
#: changes the mapping of its parent. :func:`run_caller` is the one reader.
_RUN_BINDINGS: ContextVar[Mapping[str, Binding]] = ContextVar(
    "acb_data_run_bindings", default=MappingProxyType({}))
#: The most runs that one frame keeps. A run and its sub-runs use few.
_MAX_RUN_BINDINGS = 32


def _run_id() -> str:
    """The run id of the run context on this frame (``bind_run_context``), or ``""``."""
    try:
        from acb_common import get_run_context

        return str((get_run_context() or {}).get("run_id") or "")
    except Exception:
        return ""


def _keep_binding(binding: Binding) -> None:
    """Keep *binding* for the run on this frame. No run id keeps nothing."""
    run = _run_id()
    if not run:
        return
    kept = {k: v for k, v in _RUN_BINDINGS.get().items() if k != run}
    while len(kept) >= _MAX_RUN_BINDINGS:
        kept.pop(next(iter(kept)))
    kept[run] = binding
    _RUN_BINDINGS.set(MappingProxyType(kept))


def holds_fetch() -> bool:
    """True when the run on this frame holds ``data_fetch`` and ``DATASETS_ORGS``
    still holds its org (DATA-2f). The texts of ``api_read`` read it, so a text
    never names a tool that the run does not have."""
    binding = _RUN_BINDINGS.get().get(_run_id())
    return bool(binding is not None and binding.fetch and flag_on(binding.org))


def run_caller() -> tuple[Any, str | None]:
    """The ``ChatCaller`` of the run on this frame for a file of
    ``make_document`` (DATA-2e), or None and the fixed refusal.

    It takes no argument, so no tool argument names an org, a member or a
    run. The run id of the run context and of the bound artifact context must
    be the same, and :func:`attach` must have served that run. Then
    :func:`_caller` reads the flag and the run binding again. A run that holds
    no Binding gets ``off`` when the flag is off for its org, else "not found"."""
    from gateway.datasets import store

    from orchestrator import api_tools

    run = _run_id()
    try:
        from acb_skills.write_artifact import artifact_context

        bound = str((artifact_context() or {}).get("run_id") or "")
    except Exception:
        bound = ""
    binding = _RUN_BINDINGS.get().get(run) if run and bound == run else None
    if binding is None:
        return None, store.OFF_TEXT if not flag_on(api_tools._bound_org()) else store.NOT_FOUND
    return _caller(binding)


def flag_on(org: str) -> bool:
    """True when ``DATASETS_ORGS`` holds *org* (``datasets/store.datasets_allowed``)."""
    from gateway.datasets.store import datasets_allowed

    return bool(org) and datasets_allowed(org)


def child_query_on(org: str) -> bool:
    """True when ``SUBAGENT_DATA_TOOLS_ORGS`` holds *org*
    (``datasets/store.subagent_data_tools_allowed``). DATA-3b-1 (task 5416):
    then a spawn job may name :data:`QUERY_TOOL`. No flag opens
    :data:`FETCH_TOOL` to a child."""
    from gateway.datasets.store import subagent_data_tools_allowed

    return bool(org) and subagent_data_tools_allowed(org)


def _caller(binding: Binding) -> tuple[Any, str | None]:
    """The ``ChatCaller`` of a call, or None and the fixed refusal. It reads
    the flag and the run binding again, so a flag that turned off refuses
    with ``off``, and another org or member on this frame is "not found"."""
    from gateway.datasets import store
    from gateway.routes.api_connections import ChatCaller

    from orchestrator import api_tools

    if not flag_on(binding.org):
        return None, store.OFF_TEXT
    if (not binding.member or api_tools._bound_org() != binding.org
            or api_tools._bound_member() != binding.member):
        return None, store.NOT_FOUND
    return ChatCaller(organization_id=binding.org, email=binding.member,
                      has_permission=binding.has), None


# ── The answer ──────────────────────────────────────────────────────────────


def _clean(value: Any, limit: int = MAX_VALUE_CHARS) -> Any:
    """*value* with the hidden characters of each text removed, and each text
    longer than *limit* cut."""
    from acb_skills.hidden_text import strip_hidden

    if isinstance(value, str):
        text = strip_hidden(value)
        return text if len(text) <= limit else f"{text[:limit]}… [cut: {len(text)} characters in all]"
    if isinstance(value, Mapping):
        return {strip_hidden(str(k))[:100]: _clean(v, limit) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v, limit) for v in value]
    return value


def _framed(body: Mapping[str, Any]) -> str:
    from acb_skills.untrusted import UntrustedFrame

    frame = UntrustedFrame.new()
    text = json.dumps(body, ensure_ascii=True, default=str)
    # The label is a literal, so the frame label fence can read it.
    return f"{frame.note(_NOTE)}\n{frame.wrap('TOOL DATA', text)}"


def _over(text: str) -> bool:
    return len(text.encode("utf-8")) > MAX_ANSWER_BYTES


def answer_text(body: Mapping[str, Any]) -> str:
    """The framed answer of one query, at most :data:`MAX_ANSWER_BYTES`.

    An answer that does not fit gets its values cut harder, to 50 and then 16
    characters. A list that still does not fit loses rows from its end, and
    ``more`` says so. A list has at most 20 rows, so this renders at most a
    few dozen times."""
    clean = _clean(dict(body))
    text = _framed(clean)
    # The values are cut first (200, then 50, then 16 characters). A row is
    # dropped only when the cut values still do not fit.
    for limit in (50, 16):
        if not _over(text):
            break
        clean = _clean(dict(body), limit)
        text = _framed(clean)
    rows = clean.get("rows")
    while _over(text) and isinstance(rows, list) and rows:
        rows = rows[:-1]
        clean = {**clean, "rows": rows, "more": True}
        text = _framed(clean)
    return text if not _over(text) else branded(
        "The answer is too large to show. Ask for fewer groups or fewer rows.")


def fetch_answer_text(body: Mapping[str, Any]) -> str:
    """The framed answer of one fetch. The body is at most
    ``bounds.FETCH_ANSWER_BYTES`` already (``datasets/fetch.answer``), so only
    the hidden characters go here, and no value grows."""
    bound = body.get("stopped_by")
    note = (PARTIAL_NOTE.format(bound=bound if isinstance(bound, str) and bound.isidentifier()
                                else "a bound")
            if body.get("state") == "partial" else COMPLETE_NOTE)
    # The note is Metorite's own text, so it stays outside the frame.
    return f"{_framed(_clean(dict(body)))}\n{note}"


def fetch_refusal_text(outcome: Any, *, connection: object = "", sign_in: str = "") -> str:
    """The fixed text of a fetch that gave no answer. A refusal of the route
    gives the text of its code, through ``api_tools.refusal_text``, with the
    name of *connection*. *sign_in* is the sentence of
    ``api_tools.sign_in_fix`` (FLOW-5). It never passes on the text of an
    error, a host or an argument value."""
    from gateway.datasets import fetch as df

    from orchestrator import api_tools

    if outcome.http is None:
        return str(outcome.refusal or df.FAILED_TEXT)
    detail = getattr(outcome.http, "detail", None)
    code = detail.get("code") if isinstance(detail, dict) else None
    if code == "mail_source":
        return MAIL_SOURCE_TEXT
    if code == "no_fetch":
        return NO_FETCH_TEXT
    return api_tools.refusal_text(outcome.http, connection=connection, sign_in=sign_in)


# ── The tools ───────────────────────────────────────────────────────────────

def _input_schema() -> dict[str, Any]:
    """The input schema: the shapes of the one grammar, from
    ``studio_query.list_input_schema`` and ``aggregate_input_schema``, with
    the bucket list of the dataset store (``query.BUCKETS``, which adds
    ``age``). No copy of a shape lives here."""
    from acb_common import studio_query
    from gateway.datasets import query as dq

    listed = studio_query.list_input_schema()["properties"]
    agg = studio_query.aggregate_input_schema(dq.BUCKETS)["properties"]
    query = {
        "type": "object",
        "additionalProperties": False,
        "description": ("With group_by or measures: totals over every matched row, the "
                        "groups in the order of the first measure. Else: matched rows. "
                        "bucket age groups a date by days past it, edges such as "
                        "[30, 60, 90], in age order."),
        "properties": {
            "filter": listed["filter"],
            "group_by": agg["group_by"],
            "measures": agg["measures"],
            "sort": listed["sort"],
            "limit": {"type": "integer", "minimum": 1, "maximum": dq.MAX_GROUPS,
                      "description": ("At most 20 for rows and 50 for groups. A list "
                                      "with a limit over 20 is refused.")},
        },
    }
    return {
        "type": "object",
        "properties": {
            "dataset": {"type": "string", "pattern": "^dset_[0-9a-f]{32}$",
                        "description": "The dataset handle that data_fetch gave."},
            "query": query,
        },
        "required": ["dataset"],
        "additionalProperties": False,
    }


def build_tools(binding: Binding) -> tuple[Any]:
    """The tool of one run, bound to *binding*."""
    from agent_framework import FunctionTool
    from gateway.datasets import query as dq

    async def data_query(dataset: str, query: dict[str, Any] | None = None) -> str:
        caller, refused = _caller(binding)
        if caller is None:
            _log.info("data.query", kind=None, count=None, code="refused")
            return str(refused)
        outcome = await dq.run_query(caller, dataset, query)
        if outcome.body is None:
            _log.info("data.query", kind=None, count=None, code=outcome.code)
            return str(outcome.refusal)
        _log.info("data.query", handle=outcome.body.get("dataset"),
                  kind="aggregate" if "totals" in outcome.body else "list",
                  count=outcome.body.get("matched"), code=outcome.code)
        return answer_text(outcome.body)

    data_query.__tool_risk__ = dict(_LOCAL_READ_RISK)  # type: ignore[attr-defined]
    tool = FunctionTool(name=QUERY_TOOL, description=_DESCRIPTION, func=data_query,
                        input_model=_input_schema())
    return (tool,)


_FETCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "connection": {"type": "string", "description": (
            "The name of the API connection, as the Connected systems block names it.")},
        "op": {"type": "string", "description": "The list operation name."},
        "args": {"type": "object", "description": "The filters of the operation."},
    },
    "required": ["connection", "op"],
    "additionalProperties": False,
}


def build_fetch_tool(binding: Binding) -> Any:
    """The ``data_fetch`` tool of one run, bound to *binding* (DATA-2b)."""
    from agent_framework import FunctionTool

    from orchestrator import _maf_mcp

    async def data_fetch(connection: str, op: str, args: dict[str, Any] | None = None) -> str:
        if not _maf_mcp.gate_allowed_this_call():
            # Fail closed: only a call that the gate allowed may reach out.
            _log.warning("data.fetch_not_gated")
            return FETCH_NOT_GATED_TEXT
        from orchestrator import api_tools

        caller, refused = _caller(binding)
        if caller is None:
            _log.info("data.fetch", handle=None, rows=None, code="refused")
            api_tools.note_refusal()
            return str(refused)
        from gateway.datasets import fetch as df
        from gateway.datasets import store

        if not api_tools.flags_on(binding.org):
            _log.info("data.fetch", handle=None, rows=None, code="api_off")
            api_tools.note_refusal()
            return api_tools.NOT_FOUND_TEXT
        # R5 and the DATA-2a review (P2-2): the run comes from the bound
        # artifact context of the executor, never from an argument.
        outcome = await df.run_fetch(caller, store.bound_run(), connection, op, args,
                                     walk_seconds=api_tools.walk_seconds(),
                                     on_wait=api_tools.busy_notice(connection))
        if outcome.body is None:
            _log.info("data.fetch", handle=None, rows=None, code=outcome.code)
            # Task 6024: the ``mcp.call`` line says that the call gave no data.
            if outcome.code == "failed":
                _maf_mcp.note_call("error", failure="our_fault")
            else:
                api_tools.note_refusal(outcome.http)
            return fetch_refusal_text(
                outcome, connection=connection,
                sign_in=api_tools.sign_in_fix(outcome.http, connection, binding))
        _log.info("data.fetch", handle=outcome.body.get("dataset"),
                  rows=outcome.body.get("rows"), code=outcome.code)
        return fetch_answer_text(outcome.body)

    data_fetch.__tool_risk__ = dict(_FETCH_RISK)  # type: ignore[attr-defined]
    return FunctionTool(
        name=FETCH_TOOL, description=_FETCH_DESCRIPTION, func=data_fetch,
        input_model=dict(_FETCH_SCHEMA),
        # The MCP marker: the egress rules and the gate treat it as a tool
        # that reaches outside (H-236, OA-7b). The gate finds it by identity.
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": _FETCH_REMOTE},
    )


# ── The attach of one run ───────────────────────────────────────────────────


def _gated_fetch(agent: Any, tools: list[Any], fetch: Any) -> bool:
    """Put *fetch* in the one gate of *agent*, beside the API tools of THIS
    run (the ``ApiTool`` of each tool that *tools* holds). False, and no
    change, when the gate guards no API tool of this run."""
    from orchestrator import _maf_mcp, api_tools

    held = {id(t) for t in tools}
    gated = [a for a in _maf_mcp._gate_api_tools(list(getattr(agent, "middleware", None) or []))
             if id(a.function) in held]
    if not gated:
        return False
    ops: dict[str, frozenset[str]] = {}
    for api in gated:
        for name, names in api.ops.items():
            ops[name] = ops.get(name, frozenset()) | names
    _maf_mcp.install_api_gate(agent, [*gated, _maf_mcp.ApiTool(
        function=fetch, hints=dict(api_tools.READ_HINTS), description=_FETCH_DESCRIPTION,
        ops=ops)], member_present=True)
    return True


async def attach(agent: Any, *, org: str, member: str, has: Callable[[str], bool],
                 fetch: bool = False) -> list[str]:
    """Give *agent* the dataset tools. The caller applied the rules of API-4
    (``_api_run_gate``), so *org*, *member* and *has* are the run's own. This
    checks ``DATASETS_ORGS``. Nothing attaches when the agent holds a tool of
    either name. Returns the names that attached.

    *fetch* is True when ``api_read`` attached in this run. Only then does
    ``data_fetch`` attach, and the gate goes on BEFORE the tool, so no fault
    leaves it with no gate."""
    from orchestrator import _maf_mcp

    if not flag_on(org) or not member or not callable(has):
        return []
    clash = sorted(_maf_mcp._names_held(agent) & set(TOOL_NAMES))
    if clash:
        _log.warning("data.name_collision", tools=clash)
        return []
    opts = getattr(agent, "default_options", None)
    if not isinstance(opts, dict):
        return []
    binding = Binding(org=org, member=member, has=has)
    tools = list(build_tools(binding))
    if fetch:
        fetch_tool = build_fetch_tool(binding)
        if _gated_fetch(agent, list(opts.get("tools") or []), fetch_tool):
            tools.append(fetch_tool)
            binding = replace(binding, fetch=True)
    # A NEW dict and list, so an agent object that another run holds never
    # changes (a per-run view shares the dict of its agent).
    agent.default_options = {**opts, "tools": [*list(opts.get("tools") or []), *tools]}
    # DATA-2e: make_document reads a dataset source through this Binding.
    _keep_binding(binding)
    names = [t.name for t in tools]
    _log.info("data.attached", tools=names)
    return names


__all__ = [
    "FETCH_NOT_GATED_TEXT",
    "FETCH_TOOL",
    "MAIL_SOURCE_TEXT",
    "MAX_ANSWER_BYTES",
    "MAX_VALUE_CHARS",
    "NO_FETCH_TEXT",
    "QUERY_TOOL",
    "TOOL_NAMES",
    "Binding",
    "answer_text",
    "attach",
    "build_fetch_tool",
    "build_tools",
    "child_query_on",
    "fetch_answer_text",
    "fetch_refusal_text",
    "flag_on",
    "holds_fetch",
    "run_caller",
]
