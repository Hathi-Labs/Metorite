"""The class of one call of a generic MCP tool (task 6229, PERM-1).

A server such as Shaurrya lists five tools. One of them, ``call_operation``,
runs about 900 operations that the string argument ``operation_id`` picks.
The server marks that tool destructive, because some operations write. So
each call of a read operation asked a card after mail (owner, 2026-12-12).

This module gives such a call its own class. The gate asks the SAME server to
describe the operation with ``describe_operation``, and the answer says if
the operation writes. The class goes to ``permission_policy.decide()`` as the
fact ``mcp_op_class``. ``decide()`` reads only the exact string ``"read"``,
and only for a granted server of a member's run (``_granted_read``).

The pattern is narrow on purpose:

* the remote tool name is exactly :data:`GENERIC_TOOL`;
* the arguments hold a plain ``operation_id`` (:func:`op_id_of`);
* the SAME server lists :data:`DESCRIBE_TOOL`, and its hints show a read.

Any other call has no class, and the card asks as before. A fault, a timeout
and an answer that nobody can read also give no class. Only a real answer is
cached: a ``read`` or a ``write``, for one hour, in Redis through the tenant
prefix wrapper, and in a dict on the gate for one run.

The one call that this module makes to the server has ONE argument, the
operation id. It is not a call of the member, so it writes no ``mcp.call``
line. The log line ``mcp.op_class`` names the server, the operation (cut to
100), the class and the source. It never holds the summary or the answer.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

import structlog

_log = structlog.get_logger(__name__)

#: The remote name of the generic tool, and of the tool that describes it.
GENERIC_TOOL = "call_operation"
DESCRIBE_TOOL = "describe_operation"
#: The argument of the generic tool that names the operation.
OP_ARGUMENT = "operation_id"
#: The class values. ``decide()`` reads :data:`READ` only.
READ = "read"
WRITE = "write"
UNKNOWN = "unknown"
#: The longest operation id, and the characters that it may hold.
OP_ID_MAX = 200
_OP_ID_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_.:/-]*\Z")
#: The most seconds that one describe call may take.
DESCRIBE_TIMEOUT_SECONDS = 10.0
#: The most characters of the summary that the card shows.
SUMMARY_MAX = 300
#: The key on the tool's ``__dict__`` that holds the id of its registry row.
#: Only the attach writes it. Every ``link`` row has the same fixed URL, so
#: the id is part of the identity of the server (task 6229, fix round 1).
CONNECTION_ID_KEY = "_t6229_connection_id"
#: How long Redis keeps a class (one hour), and its namespace (the tenant prefix adds ``cc:<org>:``).
CACHE_TTL_SECONDS = 60 * 60
CACHE_NAMESPACE = "mcp-opclass"
#: The methods of an operation that only read, when ``writes`` says nothing.
_READ_METHODS = frozenset({"GET", "HEAD"})
#: The fields that can hold a summary, in order.
_SUMMARY_FIELDS = ("summary", "description", "title")


@dataclass(frozen=True)
class OpClass:
    """The class of one operation: :data:`READ` or :data:`WRITE`, and its summary."""

    kind: str
    summary: str = ""


def op_id_of(remote: str, arguments: Any) -> str | None:
    """The operation id of a call of the generic tool, or None.

    None for any other tool, for an id that is not a plain string, for an id
    that is empty or longer than :data:`OP_ID_MAX`, and for an id with an odd
    character. The id goes to the server as it is, so only a plain id passes."""
    if remote != GENERIC_TOOL or not isinstance(arguments, dict):
        return None
    op = arguments.get(OP_ARGUMENT)
    if not isinstance(op, str) or not op or len(op) > OP_ID_MAX:
        return None
    return op if _OP_ID_RE.match(op) else None


def _texts(result: Any) -> list[str]:
    """The text parts of an answer of ``call_tool``, in any shape that MAF gives.

    A string, a list of contents with ``.text``, a dict with ``text``, and a
    ``CallToolResult`` with ``.content`` all read. A result with ``isError``
    true has no text part."""
    if result is None:
        return []
    if getattr(result, "isError", False) is True or getattr(result, "is_error", False) is True:
        return []
    if isinstance(result, str):
        return [result]
    if isinstance(result, dict):
        return [result["text"]] if isinstance(result.get("text"), str) else []
    inner = getattr(result, "content", None)
    if isinstance(inner, (list, tuple)) and not isinstance(result, (list, tuple)):
        return _texts(list(inner))
    if isinstance(result, (list, tuple)):
        out: list[str] = []
        for item in result:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                if isinstance(item.get("text"), str):
                    out.append(item["text"])
            elif isinstance(getattr(item, "text", None), str):
                out.append(item.text)
        return out
    text = getattr(result, "text", None)
    return [text] if isinstance(text, str) else []


def _document(result: Any) -> dict[str, Any] | None:
    """The JSON object of the answer, or None. One text part, or all of them joined."""
    parts = _texts(result)
    for candidate in (*parts, "".join(parts)):
        try:
            doc = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if isinstance(doc, dict):
            return doc
    return None


def parse_describe(result: Any, asked: str | None = None) -> tuple[OpClass | None, str, Any]:
    """``(class, method, writes)`` of one answer of ``describe_operation``.

    The class is None when the answer is not a JSON object, or when it names
    no way to tell a read from a write. ``writes`` as a real JSON boolean
    decides. A ``writes`` that is present and is not a boolean gives no class.
    With no ``writes``, the method decides: GET and HEAD read, each other
    method writes. A document that names an operation id must name the asked
    one, so pass *asked*. *method* and *writes* are for the log line."""
    doc = _document(result)
    if doc is None:
        return None, "", None
    if asked is not None:
        for field in ("operation_id", "operationId"):
            if field in doc and doc[field] != asked:
                return None, "", None
    if "writes" in doc and not isinstance(doc["writes"], bool):
        return None, "", doc["writes"]
    writes = doc.get("writes")
    method = doc.get("method")
    method_text = method.strip().upper() if isinstance(method, str) else ""
    if isinstance(writes, bool):
        kind = WRITE if writes else READ
    elif method_text:
        kind = READ if method_text in _READ_METHODS else WRITE
    else:
        return None, "", writes
    summary = ""
    for field in _SUMMARY_FIELDS:
        value = doc.get(field)
        if isinstance(value, str) and value.strip():
            summary = value.strip()[:SUMMARY_MAX]
            break
    return OpClass(kind, summary), method_text, writes


def _digest(text: str, size: int) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:size]


def _bound_org() -> str:
    """The tenant that the run binds at the DB seam, or "" when none is bound.

    Redis keys need their own scope, so each cache call opens it from this
    value. It never comes from a tool argument (R5)."""
    from acb_common.db import current_tenant  # noqa: PLC0415

    return str(current_tenant() or "")


def _identity(owner: Any) -> str:
    """The URL of the server and the id of its registry row ("" for a URL row)."""
    conn = getattr(owner, "__dict__", {}).get(CONNECTION_ID_KEY)
    return f"{getattr(owner, 'url', '') or ''}\n{conn if isinstance(conn, str) else ''}"


def _cache_key(server: str, url: str, op: str) -> Any:
    """The tenant key of one class: server name, a hash of its identity, a hash of the op.

    *url* is the identity of the server: its URL and the id of its registry
    row (:func:`_identity`). A changed URL or row changes the key, so a new
    server never reads an old class. A ``link`` row has a fixed URL, so its
    row id is what tells two of them apart."""
    from acb_common.tenant_redis import key  # noqa: PLC0415

    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", server)[:40] or "server"
    return key(CACHE_NAMESPACE, safe, _digest(url, 12), _digest(op, 24))


async def _cache_read(server: str, url: str, op: str) -> OpClass | None:
    """The class that Redis holds, or None. A fault reads as a miss."""
    try:
        from acb_common.tenant_redis import get_tenant_redis, organization_scope  # noqa: PLC0415

        org = _bound_org()
        if not org:
            return None
        with organization_scope(org):
            raw = await get_tenant_redis().get(_cache_key(server, url, op))
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        doc = json.loads(raw) if raw else None
        if isinstance(doc, dict) and doc.get("k") in (READ, WRITE):
            summary = doc.get("s")
            return OpClass(doc["k"], summary[:SUMMARY_MAX] if isinstance(summary, str) else "")
    except Exception:  # noqa: BLE001 - a cache fault never stops a call
        return None
    return None


async def _cache_write(server: str, url: str, op: str, found: OpClass) -> None:
    """Keep *found* for 24 hours. A fault does nothing."""
    try:
        from acb_common.tenant_redis import get_tenant_redis, organization_scope  # noqa: PLC0415

        org = _bound_org()
        if not org:
            return
        with organization_scope(org):
            await get_tenant_redis().set(
                _cache_key(server, url, op),
                json.dumps({"k": found.kind, "s": found.summary}, ensure_ascii=False),
                ex=CACHE_TTL_SECONDS)
    except Exception:  # noqa: BLE001
        return


def _log_class(server: str, op: str, kind: str, source: str, method: str, writes: Any) -> None:
    _log.info("mcp.op_class", server=server[:100], operation=op[:100], op_class=kind,
              source=source, method=method[:20], writes=writes if isinstance(writes, bool) else None)


class OpClassifier:
    """The classes of one gate, so one run asks the server once for each operation."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str, str], OpClass] = {}

    async def classify(self, owner: Any, server: str, remote: str, arguments: Any,
                       describe_hints: dict[str, bool] | None) -> OpClass | None:
        """The class of this call, or None for a call that has no class.

        *describe_hints* are the hints of :data:`DESCRIBE_TOOL` on the SAME
        server, or None when the server lists no such tool. The tool must
        show a read (``mcp_needs_confirmation`` false), or the call has no
        class. The caller checks the rest of the conditions."""
        from acb_skills.permission_policy import mcp_needs_confirmation  # noqa: PLC0415

        op = op_id_of(remote, arguments)
        if op is None or not describe_hints or mcp_needs_confirmation(describe_hints):
            return None
        url = _identity(owner)
        memo = (server, url, op)
        if memo in self._seen:
            found = self._seen[memo]
            _log_class(server, op, found.kind, "run", "", None)
            return found
        cached = await _cache_read(server, url, op)
        if cached is not None:
            self._seen[memo] = cached
            _log_class(server, op, cached.kind, "cache", "", None)
            return cached
        call = getattr(owner, "call_tool", None)
        if not callable(call):
            return None
        try:
            result = await asyncio.wait_for(
                call(DESCRIBE_TOOL, **{OP_ARGUMENT: op}), timeout=DESCRIBE_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - an error, a timeout: unknown, so the card asks
            _log_class(server, op, UNKNOWN, "describe", "", None)
            return None
        found, method, writes = parse_describe(result, op)
        if found is None:
            _log_class(server, op, UNKNOWN, "describe", method, writes)
            return None
        self._seen[memo] = found
        _log_class(server, op, found.kind, "describe", method, writes)
        await _cache_write(server, url, op, found)
        return found
