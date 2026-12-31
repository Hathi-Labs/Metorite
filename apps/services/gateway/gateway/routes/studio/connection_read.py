"""The words and the small checks of a connection read (WS-STU CONN-1, task 7421).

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
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext
from acb_common.no_person import no_person_present
from gateway.connections import mcp_tools
from gateway.connections.labels import provider_label

__all__ = [
    "ACCOUNT_CHANGED",
    "CONNECTION_NOT_OPEN",
    "MARKER",
    "NOT_DECLARED_NOTE",
    "account_text",
    "asks_connection",
    "busy_text",
    "closed_text",
    "fault_text",
    "is_person",
    "label_of",
]

#: The query marker of a connection read: ``connection=1``. With it, the door
#: runs an ``mcp:`` action and nothing else. A page can be older than the app,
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


def label_of(server: Any) -> str:
    """The name of the MCP server *server* on a screen, the label of I10c-1."""
    return provider_label(f"mcp:{server}")


def closed_text(note: str | None, server: Any, tool: Any) -> str:
    """The sentence of :data:`CONNECTION_NOT_OPEN` for the audit note *note*."""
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
