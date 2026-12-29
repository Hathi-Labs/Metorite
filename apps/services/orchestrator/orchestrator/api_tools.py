"""API connections: the shared tools of the chat (API-4, task 3790).

Spec: ``project-docs/specs/api_connections.md`` §2.4 and §4.2. Three tools
serve every connection of the org. The connection is an argument, so the schema
cost is the same for one connection or for twenty.

* ``api_find_operations(connection, words)`` and
  ``api_describe_operation(connection, op)``: plain native reads. They make no
  outbound call, carry no MCP marker, ask no card and log no ``mcp.call``
  line. Their risk note says ``read_only`` and ``open_world=False``.
* ``api_read(connection, op, args, total)``: one class A op through the read
  route. It carries the MCP marker and Metorite's read hints.
  ``_maf_mcp.McpPermissionGate`` finds it by identity (``_maf_mcp.ApiTool``),
  and :func:`attach` installs that gate also when no MCP server attached.
  ``api_read`` refuses to run outside a call that the gate allowed.
  API-10c-P: ``summary`` asks the gateway for the summary walk, and ``file``
  saves the rows of the walk to an Excel file through the DOC-6 writer
  (:func:`_save_file`). The rows never come back to the model.

**The call path.** Each tool calls the body of its route in process:
``gateway.routes.api_connections.find_for``, ``describe_for`` and
``read_for``. So the chat gets the same grant, the same "not found", the same
limits, the same egress seam and the same ``api.call`` line as the route. No
loopback HTTP, no internal token and no ``org_read``.

**The org and the member (R5, R11).** :func:`attach` takes them from the run
binding: the org of ``executor._current_run_org`` and the verified member of
``executor._verified_run_member``. Each call reads both again, and refuses when
either one differs, or when a flag turned off. No tool takes an org, a member,
a host, a path or a method. The permission check is the folded access of the
run (``executor._integration_authorizer``), so a shared chat uses the
intersection of its members.

**The answer.** A tool answers the JSON of the route, or a fixed text for the
code of a refusal (:func:`refusal_text`). A refusal never carries the text of
an error, a host, a token or an argument value. A failure of the API says what
happened, what the platform tried and the next step, through the ONE seam
``acb_common.outside_failures`` (task 6024, §2.4a). ``api_read`` waits one
time for a busy API (:func:`busy_notice`), and the ``mcp.call`` line holds the
true outcome (:func:`note_refusal`). The text of a template that is
not T1 goes in an untrusted frame (:func:`_answer`). The gate frames each answer
of ``api_read``. FLOW-5 (``integrations_console.md`` §3.11.5): while
``API_RECONNECT_ORGS`` holds the org, a connection that needs a new sign-in or
more access names what it needs. Only a member with ``integrations:manage``
gets the gateway's deep link (:func:`_connect_link`). Nothing here marks the session (D-API-9).

Fences: ``tests/unit/test_api_chat_tools.py``,
``tests/unit/test_maf_mcp_confirm.py`` and
``tests/unit/test_api_connections_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded
from acb_common.outside_failures import OutsideFailure, failure_text, waiting_text
from acb_skills.tool_result_spill import DATA_FETCH_HINT

_log = get_logger("orchestrator.api_tools")

FIND_TOOL = "api_find_operations"
DESCRIBE_TOOL = "api_describe_operation"
READ_TOOL = "api_read"
#: The three tools, in the order of the tool list.
TOOL_NAMES = (FIND_TOOL, DESCRIBE_TOOL, READ_TOOL)

#: Metorite's own hints of ``api_read``, in the MCP form (§2.4).
READ_HINTS: Mapping[str, bool] = {"readOnlyHint": True, "destructiveHint": False}


def _risk(name: str) -> dict[str, bool]:
    """The risk note of the tool *name*, from the ONE risk registry
    (``acb_skills.tool_annotations``, API-10c-P). Find and describe read our
    template and send nothing off the platform. ``api_read`` reaches an
    outside API. A sub-agent may use them since API-10c-S (task 5435): a spawn
    job may name them, and the worker run attaches them with the parent's
    member (``api_connections.md`` §4.0)."""
    from acb_skills.tool_annotations import get_annotations

    return dict(get_annotations(name) or {})

#: The longest words of one find, as the route's query allows.
MAX_WORDS = 200

# ── The fixed texts ─────────────────────────────────────────────────────────

NOT_FOUND_TEXT = "Not found: no API connection of that name is open to you in this chat."
OP_NOT_FOUND_TEXT = ("Not found: the connection has no operation of that name. Call "
                     "api_find_operations to see its operations.")
BAD_ARGUMENT_TEXT = ("An argument is not allowed or has the wrong shape. Call "
                     "api_describe_operation for the arguments of the operation.")
BAD_CALL_TEXT = ("The call is not valid. Send the connection, the op and the args as "
                 "api_describe_operation shows them.")
NO_TOTAL_TEXT = "This operation has no total. Call it without total."
#: What the model does after an answer that is too large. ``{page}`` names
#: the page argument of the op.
_SMALLER_PAGE = "Ask for a smaller page{page}, or use a narrower filter."
TOO_LARGE_TEXT = failure_text("", OutsideFailure("too_large"), fix=_SMALLER_PAGE)
NOT_EXACT_TEXT = ("The gateway cannot add up this total exactly. Say so, and do not add "
                  "the numbers yourself.")
NO_SUMMARY_TEXT = "This operation has no summary. Call it without summary."
BAD_SUMMARY_TEXT = "The summary takes field {fields} and by {by}. Call it again with these."
TOTAL_OR_SUMMARY_TEXT = "Ask for total or for summary, not both."
FILE_NEEDS_SUMMARY_TEXT = ("A file comes only from a summary. Send summary with file, or "
                           "call it without file.")
#: The fixed reasons of a file that the tool did not make (API-10c-P).
FILE_NO_TOOL_TEXT = "No file was made: this assistant cannot make files."
FILE_WHATSAPP_TEXT = "No file was made: a file cannot be sent on WhatsApp yet."
FILE_FAILED_TEXT = "No file was made: the file could not be written."
#: The second sentence of each reason above. It reads the ``partial`` of
#: the walk, so the text never calls a partial sum complete.
SUMS_COMPLETE = " The sums below are complete."
SUMS_PARTIAL = (" The sums below are partial: the walk stopped at {bound}. Say so, and "
                "do not call them a full total.")
#: The answer of ``api_read`` when it is larger than the chat takes whole.
NO_SPILL_TOO_LARGE_TEXT = ("The answer is too large for this chat. Ask for a summary, a "
                           "smaller page or a narrower filter.")
#: DATA-2f: ``DATA_FETCH_HINT``, the sentence that names ``data_fetch``, is a
#: member of ``tool_result_spill.SPILL_HINTS``. It joins a too-large text, and
#: it is the line before the spill footer of a list answer. Only a run that
#: holds ``data_fetch`` (``data_tools.holds_fetch``) gets it, so with
#: ``DATASETS_ORGS`` off every text stays as it was.
#: The head of a plain ``api_read`` answer (no total, no summary): its
#: ``status`` and ``data`` keys follow ``connection`` and ``op``. The spill
#: runs inside the gate on the raw answer, so the head is at offset 0. A
#: check uses ``match``, never ``search``, so a key deep in the API's own
#: ``data`` never counts.
_PLAIN_ANSWER = re.compile(r'\{"connection": "[^"]*", "op": "[^"]*", "status": [^,]*, "data": ')
#: The most characters of an ``api_read`` answer when ``TOOL_RESULT_SPILL`` is
#: not ``on`` (API-10c-P, owner task 5428). With the spill on, an answer up
#: to the 1 MiB cap reaches the model as a preview and a handle
#: (``tool_result_spill.MAX_STORED_CHARS`` holds it whole). With it off, the
#: answer would go whole into each later model call, so the tool keeps the
#: older 64 KiB cap. ``test_api_projection.py`` holds the caps together.
NO_SPILL_ANSWER_CHARS = 64 * 1024
#: The seconds that a walk of the chat tool leaves before the tool limit of
#: the watchdog (``COPILOT_TOOL_TIMEOUT_SECONDS``, 300 s), for the last page,
#: the file and the answer. So the watchdog never cuts a walk that is in time.
TOOL_LIMIT_MARGIN_S = 40.0
#: The note of a file that holds fewer rows than the walk read.
FILE_FIRST_ROWS = ("The file holds the first {rows} rows only. The sums count every row "
                   "that the walk read. Say so.")
FILE_NOTE = ("A card in the chat shows the file. Name it and say how many rows it holds. "
             "Paste no link. The rows are in the file, not in this answer.")
NOT_GATED_TEXT = branded("api_read did not run: Metorite could not check this call.")
FAILED_TEXT = failure_text("", OutsideFailure("our_fault"))

#: The codes of a refusal that are a fault of Metorite. No request went out.
_OUR_FAULTS = frozenset({
    "limiter_unavailable", "budget_unavailable", "refresh_failed", "credential_unusable",
    "untrusted_host", "sign_in_unsupported", "refused",
})
#: The codes of a 429 of Metorite's own limits of one day. Each other 429 is a
#: limit of one minute.
_OUR_DAY_LIMITS = frozenset({"daily_budget", "member_budget", "fetch_budget"})
#: The codes of a connection that an admin must connect again.
_RECONNECT = frozenset({"operations_changed", "needs_reconnect", "connection_incomplete"})
#: The kind of an error status of the API. Each other one is ``refused``.
_STATUS_KINDS: Mapping[int, str] = {401: "needs_sign_in", 403: "not_allowed", 408: "timed_out",
                                    413: "too_large", 429: "busy", 503: "busy",
                                    504: "timed_out"}
#: The statuses that a wrong argument of the model can cause.
_FIXABLE = frozenset({400, 404, 405, 422})
_FIX_ARGUMENTS = "If an argument is wrong, fix it and call the tool one more time."
_KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")
#: The note of the text of a template that is not T1.
_DOCUMENT_WHAT = (
    branded("The answer below comes from the template of an API connection that an admin "
    "added. Its names and texts come from the API's own document, and Metorite did "
    "not write them.")
)


def _parts(exc: Any) -> tuple[int, str | None, Mapping[str, Any]]:
    """The status, the code and the detail of one refusal of a route."""
    detail = getattr(exc, "detail", None)
    extra = detail if isinstance(detail, dict) else {}
    code = extra.get("code")
    return getattr(exc, "status_code", 0), code if isinstance(code, str) else None, extra


def _count(value: Any) -> int | None:
    """*value* when it is a whole number of zero or more, else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def failure_of(exc: Any) -> OutsideFailure | None:
    """The failure of the outside system in one refusal, or None when the
    refusal is about the call itself, such as a bad argument (task 6024).

    It reads the status, the code, closed words and numbers. No text of the
    API or of an error goes in."""
    status, code, extra = _parts(exc)
    tries = _count(extra.get("tries")) or 1
    seconds = _count(extra.get("seconds")) or 0
    if code in _RECONNECT:
        return OutsideFailure("needs_sign_in", tries=0)
    if status == 429:
        day = code in _OUR_DAY_LIMITS
        return OutsideFailure("daily_limit" if day else "busy", tries=0, ours=True,
                              wait_s=_count(extra.get("retry_after")))
    if code == "transport_error" or (code == "refused" and extra.get("reason") == "timeout"):
        # ``timeout`` is the guard's own word (``outbound_guard``).
        return OutsideFailure("timed_out", tries=tries, seconds=seconds)
    if code in _OUR_FAULTS:
        return OutsideFailure("our_fault", tries=0)
    if code in ("answer_too_large", "walk_too_large"):
        return OutsideFailure("too_large")
    if code in ("not_json", "too_deep"):
        return OutsideFailure("refused")
    if code == "upstream_error":
        got = _count(extra.get("status"))
        kind = ("daily_limit" if extra.get("limit") == "daily_limit"
                else _STATUS_KINDS.get(got or 0, "refused"))
        return OutsideFailure(kind, tries=tries, seconds=seconds, status=got,
                              wait_s=_count(extra.get("wait_s")))
    return None


def connection_name(connection: object) -> str:
    """The name of *connection* for a text (task 6024): our own label of a T1
    template, or the checked id of any other. Never the label of a template
    that is not T1, because the API's own document wrote it."""
    from gateway.connections import api as api_templates

    found = api_templates.template(connection)  # T1 only
    if found is not None:
        return found.label
    return connection if isinstance(connection, str) and _KEY.fullmatch(connection) else ""


def busy_notice(connection: object) -> Callable[[float], Awaitable[object]]:
    """The line that the member sees while a read waits for a busy API (task
    6024). ``progress_notice.emit_progress`` is the ONE writer of the line."""
    name = connection_name(connection)

    async def _tell(seconds: float) -> object:
        from acb_skills.progress_notice import emit_progress

        return await emit_progress(waiting_text(name, seconds))

    return _tell


def note_refusal(exc: Any = None) -> None:
    """Put the true outcome of this call on its ``mcp.call`` line (task 6024).

    A call that sent no request is ``refused``, or ``error`` when the fault is
    ours. A failure of the API is ``error``, or ``timeout`` when it did not
    answer. None is a refusal of the tool itself. Outside a gated call it does
    nothing."""
    from orchestrator import _maf_mcp

    failure = failure_of(exc)
    status = _parts(exc)[0]
    if failure is None or failure.tries < 1:
        outcome = "error" if status >= 500 else "refused"
    else:
        outcome = "timeout" if failure.kind == "timed_out" else "error"
        status = failure.status or status
    _maf_mcp.note_call(outcome, failure=failure.kind if failure is not None else "",
                       status=status or None)


#: The right that connects an API: the gate of the connect routes.
MANAGE = "integrations:manage"
#: FLOW-5: the first sentence of a refusal of an op whose scope is missing.
MORE_ACCESS_TEXT = "Only this operation needs new access. The other operations still work."
#: FLOW-5: the start of the sentence that carries the link.
_CAN_CONNECT = "This member can connect it. Give this link:"


def _connect_link(binding: Binding, label: str, href: str) -> str:
    """The deep link *href* as the member's screen shows it, or "" (FLOW-5).

    "" while ``API_RECONNECT_ORGS`` does not hold the org, for a member
    without :data:`MANAGE` (the folded check, so a shared chat needs it of
    each member), and with no *href*. The chat draws a path of the app.
    WhatsApp opens a full address only, so a WhatsApp run gets the address of
    this brand with ``org=`` (``whatsapp_ui.safe_link``). The page then opens
    in the member's account of THIS org, and never connects another one."""
    from acb_common.api_connections_flag import api_reconnect_allowed

    if not href or not api_reconnect_allowed(binding.org) or not binding.has(MANAGE):
        return ""
    from acb_common.assistant_profile import channel

    if channel() == "whatsapp":
        from acb_skills.whatsapp_ui import link_host, safe_link

        return safe_link(f"https://{link_host()}{href}", org=binding.org) or ""
    return f"[Connect {label} again]({href})"


def sign_in_fix(exc: Any, connection: object, binding: Binding) -> str:
    """The sentence of FLOW-5 for a refusal that a new sign-in repairs, or "".
    It goes in the ``fix`` of ``outside_failures.failure_text``, so the seam
    keeps the text of the failure. A 401 of the API marks no row, so the
    console still shows the connection as working. It gives no link."""
    from acb_common.api_connections_flag import api_reconnect_allowed

    failure = failure_of(exc)
    if (failure is None or _parts(exc)[1] not in _RECONNECT
            or not api_reconnect_allowed(binding.org)):
        return ""
    from gateway.connections.api import connect

    link = _connect_link(binding, connection_name(connection), connect.connect_href(connection))
    return " ".join(part for part in (
        MORE_ACCESS_TEXT if _parts(exc)[2].get("reason") == connect.REASON_MISSING_SCOPE else "",
        f"{_CAN_CONNECT} {link}" if link else "") if part)


def _note_line(binding: Binding, found: Any) -> str:
    """The brief line of a connection that is not usable. With no FLOW-5 text
    it is the fixed ``reconnect`` line of before."""
    from acb_common.api_connections_flag import api_reconnect_allowed
    from acb_skills import server_brief

    if found.first_party and found.connect_href and api_reconnect_allowed(binding.org):
        return server_brief.api_attention_line(
            found.label, found.name, found.reasons,
            link=_connect_link(binding, found.label, found.connect_href))
    # The label of a template that is not T1 is third-party text, so its
    # line names the connection only.
    return server_brief.reason_line(
        found.label if found.first_party else found.name, found.name, "reconnect")


def refusal_text(exc: Any, *, connection: object = "", sign_in: str = "") -> str:
    """The fixed text of one refusal of a route (an ``HTTPException``).

    It reads the status, the code and numbers only. It never passes on the
    text of an error, a reason, a host, a message of the API or an argument.
    A failure of the API gives the text of ``acb_common.outside_failures``,
    with the name of *connection* (:func:`connection_name`). *sign_in* is the
    sentence of :func:`sign_in_fix`."""
    status, code, extra = _parts(exc)
    if status == 404 and code is None:
        return NOT_FOUND_TEXT
    if code == "operation_not_found":
        return OP_NOT_FOUND_TEXT
    if code is not None and code in _FIXED_TEXTS:
        return _FIXED_TEXTS[code]
    if code == "answer_too_large":
        page = extra.get("page_argument")
        return _with_fetch_hint(failure_text(
            connection_name(connection), OutsideFailure("too_large"), fix=_SMALLER_PAGE.format(
                page=f" with {page}" if isinstance(page, str) and _KEY.fullmatch(page) else "")))
    failure = failure_of(exc)
    if failure is not None:
        fix = (_FIX_ARGUMENTS if failure.kind == "refused" and failure.status in _FIXABLE
               else sign_in if failure.kind == "needs_sign_in" else "")
        return failure_text(connection_name(connection), failure, fix=fix,
                            member_can_fix=_CAN_CONNECT in fix)
    if code == "bad_summary":
        return _bad_summary_text(extra)
    return FAILED_TEXT


#: The codes whose text holds no value of the refusal.
_FIXED_TEXTS: Mapping[str, str] = {
    "bad_argument": BAD_ARGUMENT_TEXT,
    "bad_body": BAD_CALL_TEXT,
    "no_total": NO_TOTAL_TEXT,
    "not_exact": NOT_EXACT_TEXT,
    "walk_too_large": ("One page or the answer of the walk is too large. Use a narrower "
                       "filter, such as a status or a date range."),
    "no_summary": NO_SUMMARY_TEXT,
    "total_or_summary": TOTAL_OR_SUMMARY_TEXT,
}


def _holds_fetch() -> bool:
    """True when this run holds ``data_fetch`` (DATA-2f). A fault gives False."""
    try:
        from orchestrator import data_tools

        return data_tools.holds_fetch()
    except Exception:
        return False


def _with_fetch_hint(text: str) -> str:
    """*text*, and :data:`DATA_FETCH_HINT` when the run holds ``data_fetch``."""
    return f"{text} {DATA_FETCH_HINT}" if _holds_fetch() else text


def _is_list_answer(text: str) -> bool:
    """True when *text* is a plain ``api_read`` answer of a list (DATA-2f).

    The head must match at offset 0 (:data:`_PLAIN_ANSWER`), and the whole
    text must be the JSON of one object. Its ``data`` is a list, or an
    object with a list value at its top level (the raw page, such as
    ``{"invoices": [...]}``), or with a table of ``columns`` and ``rows``
    there (a projection, ``call.table``). A single record, such as the
    ``{"invoice": {...}}`` of ``get_invoice``, holds no list at that level."""
    if not _PLAIN_ANSWER.match(text):
        return False
    try:
        data = json.loads(text).get("data")
    except (ValueError, AttributeError, RecursionError):
        return False
    if isinstance(data, list):
        return True
    if not isinstance(data, dict):
        return False
    return any(isinstance(v, list) or (
        isinstance(v, dict) and isinstance(v.get("columns"), list)
        and isinstance(v.get("rows"), list)) for v in data.values())


def spill_hint(text: str) -> str:
    """The line before the spill footer of a plain ``api_read`` answer of a
    list, or "" (DATA-2f). The spill calls it as ``__spill_hint__`` of
    ``api_read``. A run that does not hold ``data_fetch`` parses nothing."""
    return DATA_FETCH_HINT if _holds_fetch() and _is_list_answer(text) else ""


def _bad_summary_text(extra: Mapping[str, Any]) -> str:
    """The text of ``bad_summary`` (API-10c-P). The names come from the
    reviewed template, and each one must be a key, so no value of the caller
    or of the API passes on."""
    fields = [f for f in extra.get("fields") or [] if isinstance(f, str) and _KEY.fullmatch(f)]
    by = [w for w in extra.get("by") or [] if isinstance(w, str) and _KEY.fullmatch(w)]
    return BAD_SUMMARY_TEXT.format(fields=" or ".join(fields) or "?", by=" or ".join(by) or "?")


# ── The binding of one run ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Binding:
    """What the tools of ONE run hold: the org and the verified member of the
    run binding, and the folded permission check of the run. No tool argument
    sets any of them."""

    org: str
    member: str
    has: Callable[[str], bool] = field(repr=False)
    #: True when ``TOOL_RESULT_SPILL`` covers the agent of this run
    #: (``_tool_injection.spill_covers``, read at the attach). False keeps
    #: each ``api_read`` answer to 64 KiB (fail closed).
    spill: bool = False


def _bound_org() -> str:
    """The org of the run on this frame (``executor._current_run_org``)."""
    try:
        from orchestrator.executor import _current_run_org

        return str(_current_run_org() or "")
    except Exception:
        return ""


def _bound_member() -> str:
    """The verified member of the run on this frame, or ``""``."""
    try:
        from orchestrator.executor import _verified_run_member

        return str(_verified_run_member() or "")
    except Exception:
        return ""


def flags_on(org: str) -> bool:
    """True when ``API_CONNECTIONS_ORGS`` AND ``API_CHAT_ORGS`` hold *org*."""
    from acb_common.api_connections_flag import api_chat_allowed, api_connections_allowed

    return api_connections_allowed(org) and api_chat_allowed(org)


def _caller(binding: Binding) -> Any:
    """The ``ChatCaller`` of a call, or None. It reads the flags and the run
    binding again, so a flag that turned off, or another org or member on
    this frame, refuses the call."""
    if not binding.org or not binding.member or not flags_on(binding.org):
        return None
    if _bound_org() != binding.org or _bound_member() != binding.member:
        return None
    from gateway.routes.api_connections import ChatCaller

    return ChatCaller(organization_id=binding.org, email=binding.member,
                      has_permission=binding.has)


def _first_party(connection: str) -> bool:
    from gateway.connections import api as api_templates

    return api_templates.is_first_party(api_templates.template(connection))


def _answer(out: Mapping[str, Any], *, first_party: bool) -> str:
    """The text of a find or describe answer. T1 text is our own reviewed
    text, so it goes as plain JSON. Other text goes ESCAPED (ASCII JSON) in
    ONE untrusted frame (§2.4)."""
    if first_party:
        return json.dumps(out, ensure_ascii=False)
    from acb_skills.untrusted import UntrustedFrame

    frame = UntrustedFrame.new()
    body = json.dumps(out, ensure_ascii=True)
    # The label is a literal, so the frame label fence can read it. It is the
    # generic label (``untrusted.GENERIC_LABEL``).
    return f"{frame.note(_DOCUMENT_WHAT)}\n{frame.wrap('TOOL DATA', body)}"


async def _guarded(tool: str, connection: str, call: Callable[[], Any],
                   binding: Binding) -> tuple[Any, str | None]:
    """Run *call*. A refusal gives its fixed text, and any other fault gives
    :data:`FAILED_TEXT` with the class of the fault in the log only."""
    from fastapi import HTTPException

    from orchestrator import _maf_mcp

    try:
        return await call(), None
    except HTTPException as exc:
        note_refusal(exc)
        return None, refusal_text(exc, connection=connection,
                                  sign_in=sign_in_fix(exc, connection, binding))
    except Exception as exc:  # the class only: a text can hold a value
        _log.warning("api.tool_failed", tool=tool, error=type(exc).__name__)
        _maf_mcp.note_call("error", failure="our_fault")
        return None, FAILED_TEXT


# ── The three tools ─────────────────────────────────────────────────────────

_CONNECTION_SCHEMA = {"type": "string", "description": (
    "The name of the API connection, as the Connected systems block names it.")}
_FIND_DESCRIPTION = (
    "Find the operations of one API connection of this organization by words. It "
    "makes no outside call. Then call api_describe_operation, and then api_read."
)
_DESCRIBE_DESCRIPTION = (
    "Give the arguments of one operation of an API connection, with the shape of "
    "each. It makes no outside call."
)
_READ_DESCRIPTION = (
    "Run one read operation of an API connection, and get the API's answer as "
    "data. Send only the arguments that api_describe_operation gives. Set total to "
    "true to let the gateway add up a list operation that has a total. With "
    "summary, the gateway reads every page and gives sums by group and age, not "
    "rows. file true saves the rows to an Excel file."
)


def fit_answer(text: str, *, spill: bool) -> str:
    """*text*, or :data:`NO_SPILL_TOO_LARGE_TEXT` when it passes
    :data:`NO_SPILL_ANSWER_CHARS` and the spill does not cover this run's
    agent (*spill* is ``Binding.spill``, from ``_tool_injection.spill_covers``
    at the attach). The global mode alone is not enough: the spill attaches
    only to an agent that holds ``read_tool_result``. A run that does not
    hold ``data_fetch`` parses nothing (DATA-2f)."""
    if len(text) > NO_SPILL_ANSWER_CHARS and not spill:
        if _holds_fetch() and _is_list_answer(text):
            return f"{NO_SPILL_TOO_LARGE_TEXT} {DATA_FETCH_HINT}"
        return NO_SPILL_TOO_LARGE_TEXT
    return text


def walk_seconds() -> float:
    """The time of a walk of the chat tool: the tool limit of the watchdog
    less :data:`TOOL_LIMIT_MARGIN_S`. The route takes the smaller of this
    and ``WALK_SECONDS``."""
    from orchestrator.watchdog import default_watchdog

    return max(0.0, default_watchdog().tool_execution - TOOL_LIMIT_MARGIN_S)


def _sums_line(out: Mapping[str, Any]) -> str:
    """The sentence about the sums, from the ``partial`` of the walk."""
    if not out.get("partial"):
        return SUMS_COMPLETE
    bound = out.get("stopped_by")
    return SUMS_PARTIAL.format(bound=bound if isinstance(bound, str) and _KEY.fullmatch(bound)
                               else "a bound")


def _not_made(why: str, out: Mapping[str, Any]) -> dict[str, Any]:
    return {"made": False, "why": why + _sums_line(out)}


async def _save_file(connection: str, op_name: str, words: str,
                     rows: list[dict[str, Any]], out: Mapping[str, Any]) -> dict[str, Any]:
    """The Excel file of the rows of a summary walk (API-10c-P, DOC-6).

    The gateway's ONE XLSX writer builds it (``routes.workbook``), and
    ``documents.save_outputs`` saves it in this chat's outputs, the place of
    each DOC-6 file. The working dir, the thread and the member come from the
    run's artifact context, never from the model (R5). The file stays in
    Metorite: nothing here sends it. A run that does not hold
    ``make_document`` gets no file, so the file follows the same tool grant
    as each other file of the chat. Each reason of a file that was not made
    says whether the sums are complete (:func:`_sums_line`). It never
    raises."""
    try:
        from acb_skills import documents as docs
        from acb_skills.spreadsheets import filename_of
        from acb_skills.whatsapp_ui import current_run
        from acb_skills.write_artifact import run_holds_tool
        from gateway.connections import api as api_templates
        from gateway.routes import api_connections as routes

        if current_run() is not None:
            return _not_made(FILE_WHATSAPP_TEXT, out)
        if not run_holds_tool("make_document"):
            return _not_made(FILE_NO_TOOL_TEXT, out)
        template = api_templates.template(connection)
        op = template.op(op_name) if template is not None else None
        if template is None or op is None or op.summary is None:
            return _not_made(FILE_FAILED_TEXT, out)
        built = await asyncio.to_thread(routes.workbook, op, rows)
        name = filename_of(f"{template.label} {op_name} {words}")
        data = built.data
        saved = await docs.save_outputs(name[: -len(".xlsx")], (".xlsx",),
                                        lambda _rels: {".xlsx": data}, announce=True)
    except Exception as exc:  # the class only: a text can hold a value
        _log.warning("api.file_failed", error=type(exc).__name__)
        return _not_made(FILE_FAILED_TEXT, out)
    if "error" in saved:
        return _not_made(FILE_FAILED_TEXT, out)
    written = saved["files"][".xlsx"]
    note = FILE_NOTE
    if not out.get("file_complete", True):
        note = f"{FILE_FIRST_ROWS.format(rows=built.rows)} {FILE_NOTE}"
    return {"made": True, "path": written["path"], "download_url": written.get("download_url"),
            "rows": built.rows, "partial": bool(out.get("partial")), "note": note}


def build_tools(binding: Binding) -> tuple[Any, Any, Any]:
    """The three tools of one run, bound to *binding*."""
    from agent_framework import FunctionTool
    from gateway.routes import api_connections as routes

    from orchestrator import _maf_mcp

    async def api_find_operations(connection: str, words: str = "") -> str:
        caller = _caller(binding)
        if caller is None or not isinstance(connection, str):
            return NOT_FOUND_TEXT
        out, refused = await _guarded(FIND_TOOL, connection, lambda: routes.find_for(
            caller, connection, str(words or "")[:MAX_WORDS]), binding)
        return refused or _answer(out, first_party=_first_party(connection))

    async def api_describe_operation(connection: str, op: str) -> str:
        caller = _caller(binding)
        if caller is None or not isinstance(connection, str) or not isinstance(op, str):
            return NOT_FOUND_TEXT
        out, refused = await _guarded(DESCRIBE_TOOL, connection, lambda: routes.describe_for(
            caller, connection, op), binding)
        return refused or _answer(out, first_party=_first_party(connection))

    async def api_read(connection: str, op: str, args: dict[str, Any] | None = None,
                       total: bool = False, summary: dict[str, Any] | None = None,
                       file: bool = False) -> str:
        if not _maf_mcp.gate_allowed_this_call():
            # Fail closed: only a call that the gate allowed may reach out.
            _log.warning("api.read_not_gated")
            return NOT_GATED_TEXT
        caller = _caller(binding)
        if caller is None or not isinstance(connection, str):
            note_refusal()
            return NOT_FOUND_TEXT
        if file is True and summary is None:
            note_refusal()
            return FILE_NEEDS_SUMMARY_TEXT
        # API-10c-P: the rows of a summary walk go to the file only, never to
        # the model. The route never passes this list.
        rows: list[dict[str, Any]] | None = [] if file is True else None
        out, refused = await _guarded(READ_TOOL, connection, lambda: routes.read_for(
            caller, connection, routes.chat_body(op, args, total, summary), rows_out=rows,
            walk_seconds=walk_seconds(), on_wait=busy_notice(connection)), binding)
        if refused is not None:
            return refused
        if rows is not None and isinstance(summary, dict):
            words = f"{summary.get('field', '')} by {summary.get('by', '')}"
            out = {**out, "file": await _save_file(connection, str(op), words, rows, out)}
        text = json.dumps(out, ensure_ascii=False, default=str)
        fitted = fit_answer(text, spill=binding.spill)
        if fitted is text:
            # The answer holds the API's data: the gate frames it. The fixed
            # too-large text is Metorite's own, so the gate leaves it bare.
            _maf_mcp._note_server_answer()
        return fitted

    # The risk note of each tool rides on its function (``egress._risk_of``).
    for fn in (api_find_operations, api_describe_operation, api_read):
        fn.__tool_risk__ = _risk(fn.__name__)
    api_read.__spill_hint__ = spill_hint  # DATA-2f

    find = FunctionTool(
        name=FIND_TOOL, description=_FIND_DESCRIPTION, func=api_find_operations,
        input_model={"type": "object", "properties": {
            "connection": _CONNECTION_SCHEMA,
            "words": {"type": "string", "description": "Words of what to read."},
        }, "required": ["connection"], "additionalProperties": False},
    )
    describe = FunctionTool(
        name=DESCRIBE_TOOL, description=_DESCRIBE_DESCRIPTION, func=api_describe_operation,
        input_model={"type": "object", "properties": {
            "connection": _CONNECTION_SCHEMA,
            "op": {"type": "string", "description": "The operation name."},
        }, "required": ["connection", "op"], "additionalProperties": False},
    )
    read = FunctionTool(
        name=READ_TOOL, description=_READ_DESCRIPTION, func=api_read,
        input_model={"type": "object", "properties": {
            "connection": _CONNECTION_SCHEMA,
            "op": {"type": "string", "description": "The operation name."},
            "args": {"type": "object", "description": "The arguments of the operation."},
            "total": {"type": "boolean", "description": "True: the gateway adds up the total."},
            "summary": {
                "type": "object",
                "description": "The field and grouping that api_describe_operation names.",
                "properties": {"field": {"type": "string"}, "by": {"type": "string"}},
                "required": ["field", "by"], "additionalProperties": False,
            },
            "file": {"type": "boolean", "description": "With summary: save the rows to a file."},
        }, "required": ["connection", "op"], "additionalProperties": False},
        # The MCP marker: the egress rules and the gate treat it as a tool
        # that reaches outside (H-236, OA-7b). The gate finds it by identity.
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": "read"},
    )
    return find, describe, read


# ── The attach of one run ───────────────────────────────────────────────────


async def attach(agent: Any, *, org: str, member: str, has: Callable[[str], bool]) -> list[str]:
    """Give *agent* the three tools, the gate and the brief lines (§2.4).

    The caller checked the flags, the member, the run and the agent
    (``_tool_injection._inject_api_connections``). This reads the
    connections that the caller may use (``chat_connections``: the row read,
    the status rule and the grant of the routes). Nothing attaches when no
    connection is usable, or when the agent holds a tool of one of the three
    names. A connection whose ops changed, or that needs a reconnect, gets the
    line of :func:`_note_line` and no tool. Returns the names that attached."""
    from acb_skills import server_brief
    from gateway.routes import api_connections as routes

    from orchestrator import _maf_mcp
    from orchestrator._tool_injection import spill_covers

    binding = Binding(org=org, member=member, has=has, spill=spill_covers(agent))
    caller = routes.ChatCaller(organization_id=org, email=member, has_permission=has)
    rows = await routes.chat_connections(caller)
    usable = [c for c in rows if c.usable]
    notes = [(f"api:{c.name}", _note_line(binding, c)) for c in rows if not c.usable]
    clash = sorted(_maf_mcp._names_held(agent) & set(TOOL_NAMES)) if usable else []
    if clash:
        _log.warning("api.name_collision", tools=clash)
    if not usable or clash:
        server_brief.set_api_attached([], notes)
        return []
    tools = build_tools(binding)
    opts = getattr(agent, "default_options", None)
    if not isinstance(opts, dict):
        server_brief.set_api_attached([], notes)
        return []
    # The gate goes on BEFORE the tools, so no fault can leave a tool with no
    # gate. ``api_read`` also refuses outside the gate.
    _maf_mcp.install_api_gate(agent, [_maf_mcp.ApiTool(
        function=tools[2], hints=dict(READ_HINTS), description=_READ_DESCRIPTION,
        ops={c.name: frozenset(c.ops) for c in usable},
    )], member_present=True)
    # A NEW dict and list, so an agent object that another run holds never
    # changes (a per-run view shares the dict of its agent).
    agent.default_options = {**opts, "tools": [*list(opts.get("tools") or []), *tools]}
    if any(not c.first_party for c in usable):
        # SBX-20c (agent_sandbox.md §12.8): the brief carries the text of a
        # template that is not T1, and the model reads it with no tool call.
        from acb_skills.egress import flag_outside_text

        flag_outside_text(agent)
    server_brief.set_api_attached(
        [(f"api:{c.name}", server_brief.api_brief(c.label, c.name, c.summary, c.ops,
                                                  first_party=c.first_party))
         for c in usable], notes)
    _log.info("api.attached", connections=[c.name for c in usable],
              reconnect=[c.name for c in rows if not c.usable])
    return list(TOOL_NAMES)


__all__ = [
    "FAILED_TEXT",
    "NOT_FOUND_TEXT",
    "NOT_GATED_TEXT",
    "OP_NOT_FOUND_TEXT",
    "READ_HINTS",
    "TOOL_NAMES",
    "Binding",
    "attach",
    "build_tools",
    "busy_notice",
    "connection_name",
    "failure_of",
    "flags_on",
    "note_refusal",
    "refusal_text",
]
