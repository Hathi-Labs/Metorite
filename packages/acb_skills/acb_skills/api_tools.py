"""The chat tools of API connections (API-4, task 3790, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.4, §2.5 and §2.7.

ONE shared set of three tools for every connection of the org. The connection
is an argument, so the schema cost is the same for one connection or for
twenty (:func:`build_tools`). The tools are:

* ``api_find_operations`` and ``api_describe_operation``: plain native reads.
  No MCP marker, no card and no session mark.
* ``api_read``: one class A op on the ``read`` route. It carries the MCP marker
  and the read hint, so ``_maf_mcp.McpPermissionGate`` decides it as it
  decides an MCP read (:data:`READ_HINTS`).

There is no ``api_write``. It attaches only after D-API-4 turns writes on
(API-9). No tool writes the session mark (D-API-9).

**The caller.** Each tool calls the API-3 route of the same name over HTTP as
the member of the run, with the gateway client idiom of ``crm_tools``: the
internal bearer and ``X-User-Email`` from the run's own ContextVar. No tool
takes an org, a member, a host, a path or a method from the model. The gateway
takes the org from the session (§2.3a, decision e).

**What the model never reads.** A credential, a URL, a host or a header. A
refusal maps to a fixed sentence. A name that the grant refuses, and a name
that does not exist, give the SAME sentence (:data:`NOT_FOUND`), so a member
never learns of a connection that the member cannot use.

**The frame.** The answer of ``api_read`` is third-party text, so it goes in
the untrusted frame. The text of find and describe is our reviewed text for a
T1 template, and third-party text for any other tier, which goes in the frame
(§2.4).

The per-run state is the closure of :func:`build_tools`. No module global
holds a connection, a member or an org. Fence: ``tests/unit/test_api_chat_tools.py``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from acb_skills.hidden_text import strip_hidden

#: The routes of API-3 (``gateway/routes/api_connections.py``).
FIND_PATH = "/connections/api/{name}/ops"
DESCRIBE_PATH = "/connections/api/{name}/ops/{op}"
READ_PATH = "/connections/api/{name}/read"

FIND_TOOL = "api_find_operations"
DESCRIBE_TOOL = "api_describe_operation"
READ_TOOL = "api_read"
#: The three tools of rung 1. ``api_write`` is not one of them (D-API-4).
TOOL_NAMES = (FIND_TOOL, DESCRIBE_TOOL, READ_TOOL)

#: ONE short sentence each. The words for the model go in the tool result,
#: because each description costs schema tokens in each turn.
DESCRIPTIONS: Mapping[str, str] = {
    FIND_TOOL: "Find the read operations of a connected API by words.",
    DESCRIBE_TOOL: "Give the arguments of one operation of a connected API.",
    READ_TOOL: "Run one read operation of a connected API.",
}

#: The key on ``api_read`` that tells the MCP gate that the call is of an API
#: connection (``mcp.call`` with ``kind=api``).
API_KIND_KEY = "_api_connection_tool"
#: The hints of ``api_read``. The gate reads them as it reads the hints of an
#: MCP read: no card in a clear chat, a card in a chat that read mail.
READ_HINTS: Mapping[str, bool] = {"readOnlyHint": True, "destructiveHint": False}

#: The tier of a reviewed template of the repository. Its text is ours.
TIER_T1 = "t1"

#: The one sentence of a name that the member may not use, and of a name that
#: does not exist. It names no connection.
NOT_FOUND = (
    "Not found: no connection of that name is open to you. Use a connection "
    "that the Connected systems block names."
)
NO_OP = (
    "Not found: that connection has no read operation of that name. Call "
    "api_find_operations to see the operations."
)
NO_MEMBER = "No member runs this chat, so no API connection can be read."
SHARED_ROOM = "A shared room cannot read an API connection. Ask in your own chat."
OPS_CHANGED = (
    "The operations of this connection changed. An admin must connect it again "
    "before the chat can read it. Tell the member so."
)
RECONNECT = "This connection needs an admin to connect it again. Tell the member so."
LIMITED = "The call limit of this connection is reached. Try again in {seconds} seconds."
DAILY_LIMIT = (
    "The daily call limit of this connection is reached. Tell the member, and do "
    "not try again today."
)
TOO_LARGE = "The answer is too large. Ask for a smaller page{page}, or use a narrower filter."
BAD_ARGUMENT = "An argument is not valid{name}. Call api_describe_operation for the arguments."
NO_TOTAL = "That operation gives no total. Read it with no total."
NOT_EXACT = "The total cannot be exact, so the gateway gives none. Read the pages with no total."
MIXED = "The pages hold more than one currency, so no one total is true. Filter by one currency."
NOT_A_READ = "That operation is not a read, and this chat can only read."
UPSTREAM = "The API answered with an error (status {status}). Say so, and do not guess its data."
UNREACHABLE = "The API did not answer. Say so, and do not guess its data."
UNAVAILABLE = "The connection is not available now. Try again later."
FAILED = "The read failed (status {status}). Say so, and do not guess its data."

#: The shape of a connection name (``template.TEMPLATE_ID_PATTERN``) and of an
#: op name. A name of another shape sends no request.
_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")
_OP = re.compile(r"[a-z][a-z0-9_]{0,63}")
_ARG_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
#: The longest text of words for a find.
WORDS_CHARS = 200
#: The longest currency text of a total.
CURRENCY_CHARS = 8
#: The time of one call to the gateway.
TIMEOUT_S = 40.0


@dataclass(frozen=True)
class Connection:
    """One connection that the member may read in this run. Public facts only.
    The attach step makes it from the gateway's ``Allowed``."""

    name: str
    label: str
    summary: str
    tier: str
    ops: tuple[str, ...] = ()


def connection_of(item: Any) -> Connection:
    """A :class:`Connection` from any object with the same fields."""
    return Connection(
        name=str(getattr(item, "name", "") or ""), label=str(getattr(item, "label", "") or ""),
        summary=str(getattr(item, "summary", "") or ""), tier=str(getattr(item, "tier", "") or ""),
        ops=tuple(str(o) for o in getattr(item, "ops", ()) or ()),
    )


# ── Transport: the gateway client idiom of ``crm_tools`` ─────────────────────


class _Refused(Exception):
    """A refusal that is an answer: its text goes to the model."""


def _member() -> str:
    from acb_skills.crm_tools import _current_user_email

    return _current_user_email()


def _headers() -> dict[str, str]:
    """The bearer and the acting member of the run. With no member, refuse."""
    from acb_skills.crm_tools import _internal_token

    user = _member()
    if not user:
        raise _Refused(NO_MEMBER)
    if "@" not in user:
        raise _Refused(SHARED_ROOM)
    return {
        "Authorization": f"Bearer {_internal_token()}",
        "Content-Type": "application/json",
        "X-User-Email": user,
    }


def _client() -> httpx.AsyncClient:
    """The HTTP client of one call. A test replaces it with a fake transport."""
    from acb_skills.crm_tools import _gateway_url

    return httpx.AsyncClient(base_url=_gateway_url(), timeout=TIMEOUT_S)


async def _request(method: str, path: str, *, params: dict[str, str] | None = None,
                   body: dict[str, Any] | None = None) -> tuple[int, Any]:
    """One call as the member. ``(status, JSON body or None)``. A transport
    fault gives status 0, and no text of the fault reaches the model."""
    headers = _headers()
    try:
        async with _client() as client:
            resp = await client.request(method, path, headers=headers, params=params, json=body)
    except httpx.HTTPError:
        return 0, None
    try:
        data = resp.json()
    except Exception:
        data = None
    return int(resp.status_code), data


def _detail(data: Any) -> dict[str, Any]:
    detail = data.get("detail") if isinstance(data, dict) else None
    return detail if isinstance(detail, dict) else {}


def _refusal(status: int, data: Any) -> str:
    """The fixed sentence of a refusal. It names no host, URL or header, and
    it passes no text of the API on."""
    detail = _detail(data)
    code = str(detail.get("code") or "")
    if status == 404:
        return NO_OP if code == "operation_not_found" else NOT_FOUND
    if status == 409:
        return OPS_CHANGED if code == "operations_changed" else RECONNECT
    if status == 429:
        if code == "daily_budget":
            return DAILY_LIMIT
        seconds = detail.get("retry_after")
        return LIMITED.format(seconds=seconds if isinstance(seconds, int) and seconds >= 0 else 60)
    if status == 422:
        if code == "answer_too_large":
            page = detail.get("page_argument")
            shown = f" with the argument {page}" if isinstance(page, str) and _ARG_NAME.fullmatch(page) else ""
            return TOO_LARGE.format(page=shown)
        if code == "bad_argument":
            arg = detail.get("argument")
            shown = f": {arg}" if isinstance(arg, str) and _ARG_NAME.fullmatch(arg) else ""
            return BAD_ARGUMENT.format(name=shown)
        return {"no_total": NO_TOTAL, "not_exact": NOT_EXACT, "mixed_currency": MIXED}.get(
            code, BAD_ARGUMENT.format(name=""))
    if status == 403:
        return NOT_A_READ
    if status == 502:
        if code == "upstream_error":
            upstream = detail.get("status")
            return UPSTREAM.format(status=upstream if isinstance(upstream, int) else "unknown")
        return UNREACHABLE
    if status in (0, 503, 504):
        return UNREACHABLE if status == 0 else UNAVAILABLE
    return FAILED.format(status=status)


# ── The text of an answer ────────────────────────────────────────────────────


def _text(value: Any) -> str:
    """One text of an answer: no hidden character, and each control, format and
    line-separator character escaped, so a value cannot start a fake line."""
    return _escaped(strip_hidden(str(value if value is not None else "")))


def _framed(kind: str, text: str, what: str) -> str:
    """*text* in the untrusted frame, with its note before it."""
    from acb_skills.untrusted import frame_untrusted

    framed, note = frame_untrusted(kind, text, what=what)
    return f"{note}\n{framed}"


def _escaped(text: str) -> str:
    from acb_skills.server_brief import escape

    return escape(text)


def _ours(conn: Connection) -> bool:
    return conn.tier == TIER_T1


def _find_text(conn: Connection, data: Any) -> str:
    ops = data.get("operations") if isinstance(data, dict) else None
    rows = [o for o in ops or [] if isinstance(o, dict)]
    lines = [f"- {_text(o.get('op'))}: {_text(o.get('title'))}" for o in rows]
    head = (f"Read operations of the connection {conn.name}. Call api_describe_operation "
            "for the arguments of one, then api_read.")
    if not lines:
        return f"{head}\nNo operation matches these words. Try other words, or no words."
    body = "\n".join(lines)
    if _ours(conn):
        return f"{head}\n{body}"
    return f"{head}\n" + _framed("API DOCUMENT", body,
                                 "The names and titles come from the API's own document.")


def _describe_text(conn: Connection, data: Any) -> str:
    row = data if isinstance(data, dict) else {}
    args = [a for a in row.get("arguments") or [] if isinstance(a, dict)]
    lines = [f"Operation {_text(row.get('op'))}: {_text(row.get('title'))}"]
    for a in args:
        need = "required" if a.get("required") is True else "optional"
        lines.append(f"- {_text(a.get('name'))} ({_text(a.get('in'))}, {need}): "
                     f"shape {_text(a.get('shape'))}")
    paging = row.get("paging")
    if isinstance(paging, dict):
        lines.append(f"Pages: page argument {_text(paging.get('page'))}, size argument "
                     f"{_text(paging.get('size'))}, {_text(paging.get('page_size'))} rows a page.")
    total = row.get("total")
    if isinstance(total, dict):
        lines.append(f"Total: api_read with total=true adds the field {_text(total.get('field'))} "
                     "of each page. Never add the numbers yourself.")
    body = "\n".join(lines)
    head = (f"The arguments of one operation of the connection {conn.name}. Put them in "
            "args of api_read. The connection sets its own keys.")
    if _ours(conn):
        return f"{head}\n{body}"
    return f"{head}\n" + _framed("API DOCUMENT", body,
                                 "The names, titles and shapes come from the API's own document.")


def _read_text(conn: Connection, data: Any, total: bool) -> str:
    row = data if isinstance(data, dict) else {}
    source = f"Source: {conn.label or conn.name}, operation {_text(row.get('op'))}."
    if total:
        keys = ("field", "total", "partial_total", "currency", "pages_read", "records",
                "numbers", "not_numbers", "incomplete", "stopped_by")
        # The currency is a value of the API: a short text, with no hidden character.
        shown = {k: (_text(row[k])[:CURRENCY_CHARS] if k == "currency" and row[k] is not None
                     else row[k]) for k in keys if k in row}
        rule = ("The gateway added the numbers. Give the total as it is, and say when "
                "incomplete is true.")
        return f"{source} {rule}\n{json.dumps(shown, ensure_ascii=False, sort_keys=True)}"
    body = json.dumps(row.get("data"), ensure_ascii=False)
    return f"{source}\n" + _framed(
        "API ANSWER", body, f"The answer of {conn.label or conn.name} is data from an outside API.")


# ── The tools ────────────────────────────────────────────────────────────────


def _pick(by_name: Mapping[str, Connection], connection: Any) -> Connection:
    """The allowed connection *connection*, or :data:`NOT_FOUND`. A name of
    another shape, an unknown name and a refused name give the same answer."""
    name = str(connection or "").strip()
    found = by_name.get(name) if _NAME.fullmatch(name) else None
    if found is None:
        raise _Refused(NOT_FOUND)
    return found


def _op(op: Any) -> str:
    name = str(op or "").strip()
    if not _OP.fullmatch(name):
        raise _Refused(NO_OP)
    return name


def _read_body(op: str, args: Any, total: Any) -> dict[str, Any]:
    """The body of the ``read`` route: no org, no host and no path."""
    if args is not None and not isinstance(args, Mapping):
        raise _Refused(BAD_ARGUMENT.format(name=""))
    body: dict[str, Any] = {"op": op, "args": dict(args or {})}
    if total is True:
        body["total"] = True
    return body


def build_tools(allowed: Iterable[Any]) -> list[Any]:
    """The three tools of ONE run, as MAF ``FunctionTool`` objects.

    *allowed* holds the connections that the member may read in this run (the
    attach step reads them from the gateway). A name outside it answers
    :data:`NOT_FOUND` and sends no request, so a refused name and an unknown
    name do the same work. The schemas do not hold a name, so their cost does
    not change with the number of connections. ``api_read`` carries the MCP
    marker, its remote name and :data:`API_KIND_KEY`. Find and describe carry
    no marker."""
    from agent_framework import FunctionTool

    by_name = {c.name: c for c in (connection_of(a) for a in allowed) if c.name}

    def _conn(connection: Any) -> Connection:
        return _pick(by_name, connection)

    async def api_find_operations(connection: str, words: str = "") -> str:
        try:
            conn = _conn(connection)
            q = " ".join(str(words or "").split())[:WORDS_CHARS]
            status, data = await _request("GET", FIND_PATH.format(name=conn.name), params={"q": q})
            if status != 200:
                return _refusal(status, data)
            return _find_text(conn, data)
        except _Refused as exc:
            return str(exc)

    async def api_describe_operation(connection: str, op: str) -> str:
        try:
            conn = _conn(connection)
            name = _op(op)
            status, data = await _request(
                "GET", DESCRIBE_PATH.format(name=conn.name, op=name))
            if status != 200:
                return _refusal(status, data)
            return _describe_text(conn, data)
        except _Refused as exc:
            return str(exc)

    async def api_read(connection: str, op: str, args: dict[str, Any] | None = None,
                       total: bool = False) -> str:
        try:
            conn = _conn(connection)
            name = _op(op)
            status, data = await _request("POST", READ_PATH.format(name=conn.name),
                                          body=_read_body(name, args, total))
            if status != 200:
                return _refusal(status, data)
            return _read_text(conn, data, total is True)
        except _Refused as exc:
            return str(exc)

    find = FunctionTool(name=FIND_TOOL, description=DESCRIPTIONS[FIND_TOOL],
                        func=api_find_operations)
    describe = FunctionTool(name=DESCRIBE_TOOL, description=DESCRIPTIONS[DESCRIBE_TOOL],
                            func=api_describe_operation)
    read = FunctionTool(
        name=READ_TOOL, description=DESCRIPTIONS[READ_TOOL], func=api_read,
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": READ_TOOL,
                               API_KIND_KEY: True},
    )
    return [find, describe, read]


def is_api_tool(function: Any) -> bool:
    """True for ``api_read`` that :func:`build_tools` made."""
    props = getattr(function, "additional_properties", None)
    return isinstance(props, Mapping) and props.get(API_KIND_KEY) is True


__all__ = [
    "API_KIND_KEY",
    "DESCRIBE_TOOL",
    "DESCRIPTIONS",
    "FIND_TOOL",
    "NOT_FOUND",
    "READ_HINTS",
    "READ_TOOL",
    "TIER_T1",
    "TOOL_NAMES",
    "Connection",
    "build_tools",
    "connection_of",
    "is_api_tool",
]
