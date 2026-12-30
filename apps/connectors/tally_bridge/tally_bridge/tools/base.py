"""The tool helpers of every connector kind (BC-D8, ``integrations_console.md``
§3.8.15.1). Tally and Business Central both use them.

- ``answer`` and ``refuse``: compact JSON, or one plain sentence as an MCP
  tool error (brief section 6.4 rules 2 and 5).
- ``pick_company``: the allow-list (section 6.5 rule 4). A company that the
  setup screen did not allow is refused by name, and so is every other.
- ``day``, ``day_range`` and ``short``: the checks of the date and text inputs.
- ``guarded``: runs the work of one call inside the deadline. A map of the
  kind turns each reader error into a result code and one plain sentence.
  The log keeps the detail.
- ``BridgeMCP``: FastMCP with the call limit, the call log and the plain
  sentence for a bad input. ``compact_schemas`` keeps ``tools/list`` small.

This module imports no reader. Each kind keeps its own error map:
``tools/common.py`` for Tally, ``bc/tools/guard.py`` for Business Central.
Fence: ``tests/unit/test_tally_bridge_fences.py``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from contextvars import ContextVar
from datetime import date
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import ValidationError

from tally_bridge import calllog
from tally_bridge.calllog import CallLimiter

log = logging.getLogger("tally_bridge.tools")

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

NONE_ALLOWED = "No company is allowed yet. Choose the companies in the program setup."

# Brief section 6.4 rule 4: one answer goes into the model context.
MAX_ANSWER_BYTES = 20_000
TOO_LARGE = "The answer is too large. Ask for a shorter range or a narrower filter."
TEXT_LIMIT = 100


class Refusal(Exception):
    """A plain sentence for the member. The call answers it as a tool error."""


_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def day(text: str, field: str) -> date:
    """A date input. Raises Refusal unless it is exactly YYYY-MM-DD."""
    try:
        if not _ISO_DAY.fullmatch(text):
            raise ValueError
        return date.fromisoformat(text)
    except (ValueError, TypeError):
        raise Refusal(f"Write {field} as YYYY-MM-DD.") from None


def day_range(start: str, end: str, max_days: int) -> tuple[date, date]:
    """A date range of max_days or fewer, both ends included."""
    first, last = day(start, "from_date"), day(end, "to_date")
    if last < first:
        raise Refusal("The end date is before the start date.")
    days = (last - first).days + 1
    if days > max_days:
        raise Refusal(f"The range is {days} days. Ask for {max_days} days or less.")
    return first, last


def short(*texts: str | None) -> None:
    """Refuse a text input that is longer than TEXT_LIMIT."""
    if any(len(t or "") > TEXT_LIMIT for t in texts):
        raise Refusal(f"Keep each name and filter to {TEXT_LIMIT} characters.")


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def answer(payload: dict[str, Any]) -> CallToolResult:
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return CallToolResult(content=[TextContent(type="text", text=text)])


def refuse(sentence: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=sentence)], isError=True)


def _allowed_list(allowed: tuple[str, ...]) -> str:
    return ", ".join(allowed)


def pick_company(settings: Any, company: str | None) -> str:
    """The company of this call, from the allow-list. Raises Refusal."""
    allowed = tuple(settings.allowed_companies)
    if not allowed:
        raise Refusal(NONE_ALLOWED)
    if company is None or not company.strip():
        if len(allowed) == 1:
            return allowed[0]
        raise Refusal(f"Name the company. The allowed companies are: {_allowed_list(allowed)}.")
    if company not in allowed:
        raise Refusal(
            f"The company '{company}' is not allowed. "
            f"The allowed companies are: {_allowed_list(allowed)}."
        )
    return company


#: One reader error class (or a tuple of them), and the function that gives
#: its result code and its plain sentence. The first class that matches wins,
#: so a subclass comes before its base class.
ErrorMap = Mapping[
    type[BaseException] | tuple[type[BaseException], ...],
    Callable[[BaseException], tuple[str, str]],
]


async def guarded(
    settings: Any,
    tool: str,
    work: Callable[[], Awaitable[dict[str, Any]]],
    errors: ErrorMap,
    max_bytes: int | None = None,
) -> CallToolResult:
    """Run one call. Each failure that *errors* names becomes one plain sentence.

    A ``Refusal`` is always the code ``refused``. An error that the map does
    not name goes up, and ``BridgeMCP`` answers it with one plain sentence.
    It also sets ``CALL_CODE``, the result code of the call log (rule 6).
    """
    limit = MAX_ANSWER_BYTES if max_bytes is None else max_bytes
    try:
        result = answer(await asyncio.wait_for(work(), settings.call_deadline_s))
        if len(result.content[0].text.encode("utf-8")) > limit:
            return _coded("too_large", refuse(TOO_LARGE))
        return _coded("ok", result)
    except Refusal as exc:
        return _coded("refused", refuse(str(exc)))
    except Exception as exc:
        for kinds, say in errors.items():
            if isinstance(exc, kinds):
                code, sentence = say(exc)
                return _coded(code, refuse(sentence))
        raise


# The result code of the call that runs now. ``guarded`` sets it, and the
# call log reads it after the call (``BridgeMCP``).
CALL_CODE: ContextVar[str] = ContextVar("tally_bridge_call_code", default="error")


def _coded(code: str, result: CallToolResult) -> CallToolResult:
    CALL_CODE.set(code)
    return result


class BridgeMCP(FastMCP):
    """FastMCP, with three changes that hold for every tool call.

    1. The call limit (brief section 6.5 rule 5): past the limit, the call
       answers one plain sentence and never reaches the tool or the reader.
    2. The call log (rule 6): one line for each call, with no token.
    3. A missing or wrong input answers one plain sentence that names the
       inputs (section 6.4 rule 5), not the raw validation text of pydantic.
    """

    def __init__(self, limiter: CallLimiter, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._limiter = limiter
        # An input that the schema does not name any more, for each tool. A
        # saved call can still send it, and it still filters.
        self.old_inputs: dict[str, set[str]] = {}

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        start = time.monotonic()
        code, rows = "error", None
        CALL_CODE.set("error")
        try:
            wait = self._limiter.take()
            if wait:
                code = "rate_limited"
                limit = self._limiter.limit
                return refuse(
                    f"The bridge takes {limit} calls a minute. Try again in {wait} seconds."
                )
            result = await self._checked_call(name, arguments)
            code = CALL_CODE.get()
            rows = _row_count(result)
            return result
        except InputError:
            code = "bad_input"
            raise
        except ToolError as exc:
            if str(exc).startswith("Unknown tool"):
                code = "unknown_tool"
                raise
            # A crash inside a tool. The member gets one plain sentence, and the
            # log keeps the detail.
            log.exception("tool %s failed", name)
            raise ToolError("The bridge failed on this call. Try again.") from None
        finally:
            calllog.record(name, arguments, code, (time.monotonic() - start) * 1000, rows)

    def _check_names(self, name: str, arguments: dict[str, Any]) -> None:
        tool = self._tool_manager.get_tool(name)
        if tool is None or tool.parameters.get("additionalProperties") is not False:
            return
        known = tool.parameters.get("properties", {})
        if set(arguments) - set(known) - self.old_inputs.get(name, set()):
            # The wrong name is not in the text: it can hold any character.
            raise InputError(f"An input name is wrong. The inputs are: {', '.join(known)}.")

    async def _checked_call(self, name: str, arguments: dict[str, Any]) -> Any:
        self._check_names(name, arguments)
        try:
            return await super().call_tool(name, arguments)
        except ToolError as exc:
            cause = exc.__cause__
            if not isinstance(cause, ValidationError):
                raise
            fields = sorted({str(e["loc"][0]) for e in cause.errors() if e.get("loc")})
            if not fields:
                raise InputError("Check the inputs of this call.") from None
            raise InputError(f"Check these inputs: {', '.join(fields)}.") from None


class InputError(ToolError):
    """A missing or wrong input, as one plain sentence."""


def read_server(settings: Any, name: str) -> BridgeMCP:
    """A ``BridgeMCP`` with the call limit of *settings*."""
    return BridgeMCP(CallLimiter(settings.calls_per_minute), name=name)


def _row_count(result: Any) -> int | None:
    """The row count of an answer: ``row_count`` (Tally) or ``count`` (BC)."""
    if not isinstance(result, CallToolResult) or result.isError or not result.content:
        return None
    try:
        body = json.loads(result.content[0].text)
        value = body.get("row_count", body.get("count"))
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def compact_schemas(mcp: FastMCP, strict: bool = False) -> None:
    """Keep the tools/list answer small (brief section 6.4 rule 8).

    Pydantic adds a ``title`` to each input and wraps an optional input in
    ``anyOf`` with null. Neither tells the agent anything. An optional input
    keeps its default of null and stays out of ``required``. With *strict*
    each default goes too, because ``required`` already says which inputs are
    optional. And the schema then says that no other input exists, so a wrong
    input name is refused, here and in Metorite. Without it the name is
    dropped, and a read of one customer becomes a read of all.
    """
    for tool in mcp._tool_manager.list_tools():
        schema = tool.parameters
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
            kinds = prop.pop("anyOf", None)
            if kinds:
                # A list input keeps its ``items`` too.
                prop.update(next(k for k in kinds if k.get("type") != "null"))
            if strict:
                prop.pop("default", None)
        if strict and schema.get("properties"):
            schema["additionalProperties"] = False
