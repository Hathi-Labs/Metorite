"""Datasets: the query tool of the chat (WS-DATA DATA-2c, task 5410).

Spec: ``project-docs/specs/datasets.md`` §5.3, §6.2, §6.3, §11.2 and §12.

ONE native tool, ``data_query(dataset, query)``, asks the one grammar over a
dataset that the member fetched. The rows stay in the database. Only the
small answer reaches the model. It makes no outbound call, so it carries no
MCP marker, and its risk note says ``read_only`` and ``open_world=False``.
DATA-2b adds ``data_fetch`` to this module.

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

Fences: ``tests/unit/test_data_query_compile.py`` and
``tests/unit/test_data_query_r8.py`` (R8).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded

_log = get_logger("orchestrator.data_tools")

QUERY_TOOL = "data_query"
#: The tools of this module, in the order of the tool list.
TOOL_NAMES = (QUERY_TOOL,)

#: The most bytes of one answer, in UTF-8.
MAX_ANSWER_BYTES = 32 * 1024
#: The longest text value of an answer, in characters. A longer one is cut,
#: and the cut names the full length.
MAX_VALUE_CHARS = 200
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


# ── The binding of one run ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Binding:
    """What the tool of ONE run holds: the org and the verified member of the
    run binding, and the folded permission check of the run. No tool argument
    sets any of them."""

    org: str
    member: str
    has: Callable[[str], bool] = field(repr=False)


def flag_on(org: str) -> bool:
    """True when ``DATASETS_ORGS`` holds *org* (``datasets/store.datasets_allowed``)."""
    from gateway.datasets.store import datasets_allowed

    return bool(org) and datasets_allowed(org)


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


# ── The tool ────────────────────────────────────────────────────────────────

def _input_schema() -> dict[str, Any]:
    """The input schema: the shapes of the one grammar, from
    ``studio_query.list_input_schema`` and ``aggregate_input_schema``. No copy
    of a shape lives here."""
    from acb_common import studio_query
    from gateway.datasets import query as dq

    listed = studio_query.list_input_schema()["properties"]
    agg = studio_query.aggregate_input_schema()["properties"]
    query = {
        "type": "object",
        "additionalProperties": False,
        "description": ("With group_by or measures: totals over every matched row, the "
                        "groups in the order of the first measure. Else: matched rows."),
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


# ── The attach of one run ───────────────────────────────────────────────────


async def attach(agent: Any, *, org: str, member: str, has: Callable[[str], bool]) -> list[str]:
    """Give *agent* the query tool. The caller applied the rules of API-4
    (``_api_run_gate``), so *org*, *member* and *has* are the run's own. This
    checks ``DATASETS_ORGS``. Nothing attaches when the agent holds a tool of
    the same name. Returns the names that attached."""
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
    tools = build_tools(Binding(org=org, member=member, has=has))
    # A NEW dict and list, so an agent object that another run holds never
    # changes (a per-run view shares the dict of its agent).
    agent.default_options = {**opts, "tools": [*list(opts.get("tools") or []), *tools]}
    _log.info("data.attached", tools=list(TOOL_NAMES))
    return list(TOOL_NAMES)


__all__ = [
    "MAX_ANSWER_BYTES",
    "MAX_VALUE_CHARS",
    "QUERY_TOOL",
    "TOOL_NAMES",
    "Binding",
    "answer_text",
    "attach",
    "build_tools",
    "flag_on",
]
