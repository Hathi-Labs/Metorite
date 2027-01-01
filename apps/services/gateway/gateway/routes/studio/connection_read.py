"""The words and the small checks of a connection read (WS-STU CONN-1, task 7421,
and CONN-3, task 7440).

Spec: ``project-docs/specs/ai_studio_rows/CONN-1.md``. An installed Studio app
reads a class A tool of an MCP server of its org, with the org account that an
admin approved. The order of the checks stays in ``invoke.py``. The network
call stays in ``connections/mcp_tools.py``, the one path to a tool. This
module opens no session and calls nothing.

**The sentences.** A member of the org reads each one in the app, so each one
is plain and says who can act. The frame of a code screen drops a sentence with
a word of the code, such as "action" or "call" (``DEV_REASON_SOURCE`` of
``screenMemberWords.ts``), so none of them holds one. A sentence names the connection and the tool,
which are in the manifest of the app. None of them holds a URL, a credential or
the text of an error, and :func:`fault_text` gets a reason code and no more.

**An "Add API" connection (CONN-3).** :func:`api_refusal` maps the code of each
refusal of ``api_connections.read_for`` to a public code, a status and one
sentence. It is a closed table. The detail of the refusal stays here: it can
hold the words of the API (``upstream_error``), and no answer shows them.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from acb_auth import UserContext
from acb_common.no_person import no_person_present
from gateway.connections import mcp_tools
from gateway.connections.api import call as api_call
from gateway.connections.labels import provider_label

__all__ = [
    "ACCOUNT_CHANGED",
    "API_BAD_ARGS",
    "CONNECTION_NOT_OPEN",
    "MARKER",
    "NOT_DECLARED_NOTE",
    "ApiRefusal",
    "account_text",
    "api_note",
    "api_refusal",
    "asks_connection",
    "busy_text",
    "closed_text",
    "fault_text",
    "is_person",
    "label_of",
]

#: The query marker of a connection read: ``connection=1``. With it, the door
#: runs an ``mcp:`` action or a read of an API (CONN-3) and nothing else. A page can be older than the app,
#: and its action id can name a write now. The marker stops that call.
MARKER = ("connection", "1")

#: The 403 code of a connection read that the org, the app or the member does
#: not allow. The audit row holds the exact reason.
CONNECTION_NOT_OPEN = "connection_not_open"

#: The audit note of an action whose manifest does not name its connection.
NOT_DECLARED_NOTE = "connection_not_declared"

#: The audit note of an approved account that is not the account of now.
ACCOUNT_CHANGED = "account_changed"

_CLOSED: dict[str, str] = {
    NOT_DECLARED_NOTE: (
        "This app does not name the connection {label}, so its owner must add it and "
        "publish again."),
    mcp_tools.LIVE_NO_GRANT: (
        "You have no access to the connection {label}, so ask an admin for it."),
    mcp_tools.LIVE_NO_SCOPE: (
        "The connection {label} is not open to apps, so ask an admin to open it to all "
        "agents under Integrations."),
    mcp_tools.LIVE_TOOL_CHANGED: (
        "The tool {tool} of {label} waits for the approval of an admin, so ask an admin "
        "to check it."),
    mcp_tools.LIVE_NO_TOOL: (
        "The connection {label} has no tool {tool} now, so the owner must change this app."),
    mcp_tools.LIVE_NOT_A: (
        "The tool {tool} of {label} can change data or asks each time, so this app cannot "
        "read with it."),
    mcp_tools.LIVE_NEEDS_CARD: (
        "The connection {label} asks each time, so this app cannot read from it."),
}
_CLOSED_ELSE = "This app cannot read from the connection {label} now, so ask an admin."

_FAULTS: dict[str, str] = {
    mcp_tools.REASON_TOOL_ERROR: (
        "The connection {label} answered with an error, so try again later or tell the owner "
        "of this app."),
    mcp_tools.REASON_REFUSED: (
        "The connection {label} refused to answer, so ask an admin to check it under "
        "Integrations."),
    mcp_tools.REASON_TOO_LARGE: (
        "The answer of {label} is too large, so the owner must make this app ask for less."),
    mcp_tools.REASON_CACHE: "Aroh cannot read from {label} now, so try again later.",
}
_FAULTS_ELSE = "The connection {label} does not answer now, so try again later."


class ApiRefusal(NamedTuple):
    """One refusal of a read of an API, as the member sees it (CONN-3)."""

    #: The public code. Each code of a read that failed starts with ``api_``.
    code: str
    status: int
    text: str
    retry_after: int | None = None


#: CONN-3. The code of arguments that the seam refused. The door has its own
#: sentence for them, because their author is the code of the app.
API_BAD_ARGS = "api_bad_args"
#: The one mark of the sentence of a busy connection (:func:`busy_text`).
_BUSY = "busy"
_RECONNECT = (
    "The connection {label} lost its sign-in, so an admin must connect it again under "
    "Integrations.")
_CHECK = (
    "Aroh cannot use the connection {label}, so ask an admin to check it under Integrations.")
_LATER = "Aroh cannot read from {label} now, so try again later."
_DAY = "The connection {label} reached its limit for today, so try again tomorrow."

#: The code of ``read_for``, and the public code, the status and the sentence.
#: A code that is not here is :data:`_API_ELSE`.
_API: dict[str, tuple[str, int, str]] = {
    "not_allowed": (CONNECTION_NOT_OPEN, 403, (
        "You have no access to the connection {label} now, so ask an admin for it.")),
    "operation_not_found": (CONNECTION_NOT_OPEN, 403, (
        "The connection {label} has no read {op} now, so the owner must change this app.")),
    "wrong_class": (CONNECTION_NOT_OPEN, 403, (
        "The part {op} of {label} can change data, so this app cannot read with it.")),
    "operations_changed": ("api_operations_changed", 409, (
        "The connection {label} changed in Aroh, so an admin must connect it again under "
        "Integrations.")),
    "needs_reconnect": ("api_needs_reconnect", 409, _RECONNECT),
    "connection_incomplete": ("api_needs_reconnect", 409, _RECONNECT),
    "missing_scope": ("api_missing_scope", 409, (
        "The connection {label} lacks a right that this app needs, so an admin must connect "
        "it again under Integrations.")),
    "bad_body": (API_BAD_ARGS, 422, ""),
    "bad_argument": (API_BAD_ARGS, 422, ""),
    "answer_too_large": ("api_too_large", 502, (
        "The answer of {label} is too large, so the owner must make this app ask for less.")),
    "rate_limit": ("api_rate_limited", 429, _BUSY),
    "daily_budget": ("api_daily_limit", 429, _DAY),
    "member_budget": ("api_daily_limit", 429, (
        "You reached your limit for {label} for today, so try again tomorrow.")),
    "app_budget": ("api_daily_limit", 429, (
        "This app used its part of {label} for today, so try again tomorrow.")),
    "limiter_unavailable": ("api_unavailable", 503, _LATER),
    "budget_unavailable": ("api_unavailable", 503, _LATER),
    "refresh_failed": ("api_unavailable", 503, _LATER),
    "transport_error": ("api_no_answer", 502, (
        "The connection {label} does not answer now, so try again later.")),
    "credential_unusable": ("api_not_usable", 502, _CHECK),
    "sign_in_unsupported": ("api_not_usable", 502, _CHECK),
    "untrusted_host": ("api_not_usable", 502, _CHECK),
    "refused": ("api_not_usable", 502, _CHECK),
}
_API_ELSE = ("api_failed", 502, (
    "The connection {label} answered with an error, so try again later or tell the owner of "
    "this app."))


def _api_code(detail: Any) -> tuple[str, str | None]:
    """The code of the detail of ``read_for``, and the kind of a limit of the
    API itself. Nothing else of the detail leaves this function."""
    if not isinstance(detail, dict):
        return "not_allowed", None  # the one 404: no grant, no row or no template
    code = str(detail.get("code") or "")
    if code == "needs_reconnect" and detail.get("reason") == "missing_scope":
        return "missing_scope", None
    limit = detail.get("limit")
    return code, limit if code == "upstream_error" and isinstance(limit, str) else None


def api_note(detail: Any) -> str:
    """The code of *detail* for the audit row, from the closed table only."""
    code = _api_code(detail)[0]
    return code if code in _API or code == "account_changed" else "failed"


def api_refusal(detail: Any, name: Any, op: Any, retry_after: Any = None) -> ApiRefusal:
    """CONN-3. The refusal *detail* of ``read_for`` as the member sees it.

    *name* and *op* come from the manifest of the app. *retry_after* is the
    header of a 429 of our own limits. A limit of the API itself is a busy
    connection too: 429, or the sentence of the day."""
    code, limit = _api_code(detail)
    if limit is not None:
        code = "daily_budget" if limit == api_call.LIMIT_DAILY else "rate_limit"
    public, status, text = _API.get(code, _API_ELSE)
    provider = f"api:{name}"
    try:
        seconds = max(1, int(str(retry_after)))
    except ValueError:
        seconds = 60
    if text is _BUSY:
        return ApiRefusal(public, status, busy_text(provider, seconds), seconds)
    words = text.format(label=provider_label(provider), op=op)
    return ApiRefusal(public, status, words, seconds if status == 429 else None)


def label_of(name: Any) -> str:
    """The name of a connection on a screen, the label of I10c-1. *name* is the
    key of an MCP server, or ``api:<name>`` (CONN-3)."""
    text = str(name)
    return provider_label(text if text.startswith("api:") else f"mcp:{text}")


def closed_text(note: str | None, server: Any, tool: Any) -> str:
    """The sentence of :data:`CONNECTION_NOT_OPEN` for the audit note *note*."""
    if str(server).startswith("api:") and str(note) != NOT_DECLARED_NOTE:
        return api_refusal({"code": note}, str(server)[4:], tool).text
    return _CLOSED.get(str(note), _CLOSED_ELSE).format(label=label_of(server), tool=tool)


def fault_text(reason: str, server: Any) -> str:
    """The sentence of a server that failed, from the ``REASON_*`` code only."""
    return _FAULTS.get(reason, _FAULTS_ELSE).format(label=label_of(server))


def busy_text(server: Any, seconds: int) -> str:
    """The sentence of a read over a limit. It is never an empty answer."""
    unit = "second" if seconds == 1 else "seconds"
    return (f"The connection {label_of(server)} is busy, so try again in "
            f"{max(1, seconds)} {unit}.")


def account_text(provider: str, changed: bool) -> str:
    """The sentence of an org account that no admin approved for this version,
    or that is not the approved account any more (*changed*)."""
    label = provider_label(provider)
    if changed:
        return (f"The connection {label} changed, so an admin must approve it for this app "
                "again.")
    return (f"An admin must approve the connection {label} for this app before the app can "
            "show its data.")


def asks_connection(query: Any) -> bool:
    """True when the query holds :data:`MARKER`. Any value counts, so a wrong
    value can only close a call, and never open one."""
    return query.get(MARKER[0]) is not None


def is_person(user: UserContext, direct: bool) -> bool:
    """True only for a person at a screen of the app (CONN-1).

    *direct* is the proof of the BFF for this member, this method and this
    path. Mira, a chat, an internal bearer and a workflow have none. An
    outside agent, an agent run, a run that an agent started for the member, a
    sandbox call and a run with no person present fail here too. It is the
    test of ``invoke._export_refusal``, plus the proof."""
    return bool(direct) and not (
        user.agent is not None or getattr(user, "is_agent", False)
        or getattr(user, "run_agent", None) or getattr(user, "sandbox", None) is not None
        or no_person_present())
