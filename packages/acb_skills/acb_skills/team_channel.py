"""The pin of a team channel run, as a tool reads it (CH-TEAM-1b, task 5124).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1,
"The read rule" and step 1 "On read", and ``front_office_apps.md`` §2.7
rules 3 and 4a.

The read rule of a channel run lives in the gateway
(``gateway/team_channels/read_scope.channel_read_scope``). The tools of the
named list live here and in ``skill_projects``, and they cannot import the
gateway. So the gateway pins ONE object on the run, and each listed tool
asks it about each row. This module holds the pin and nothing that decides.

Rules that must stay true:

* A tool that finds a pin passes each row through it. A row that the pin
  refuses never reaches the text of the answer.
* A tool that finds a pin prints no total and no paging line that counts the
  rows that the pin removed (D-CHT-4).
* A tool asks the pin before its read. When no row of the kind can pass,
  the tool reads nothing (``reads_crm``, ``task_projects``).
* A tool refuses a filter on a field that the policy does not name
  (``crm_fields``), because the rows that match would show its value.
* A tool that the pin does not allow answers :func:`channel_refusal` and
  reads nothing. The middleware pair of ``tool_guard`` does the same before
  the call (``gateway/team_channels/run_tools.py``).
* With no pin, a tool does not change.

The gateway sets the pin with :func:`pin_channel_run`. Nothing else sets it.
Fence: ``tests/unit/test_team_channel_read_scope_r8.py``.
"""

from __future__ import annotations

import contextlib
import contextvars
from collections.abc import Iterator, Mapping
from typing import Any, Protocol

__all__ = [
    "CHANNEL_REFUSAL",
    "ChannelRunPin",
    "channel_pin",
    "channel_refusal",
    "pin_channel_run",
]

#: What the model reads for a tool or a record that a channel run may not
#: read. It names the rule, and it holds no data.
CHANNEL_REFUSAL = (
    "Refused by the team channel rule. A run for a team channel reads only "
    "the records that the channel policy shares, through the channel tools. "
    "This call gives no data here."
)


def channel_refusal(tool: str = "") -> str:
    """The channel error for *tool*. It holds no data of the tool."""
    return f"{CHANNEL_REFUSAL} Tool: {tool}." if tool else CHANNEL_REFUSAL


class ChannelRunPin(Protocol):
    """What a listed tool asks about one channel run.

    The gateway builds the object from ``channel_read_scope``. Each method
    is pure and makes no read, so a tool can call it for each row.
    """

    def allows(self, tool: str) -> bool:
        """True when *tool* is on the named list of the channel run."""

    def reads_crm(self, kind: str) -> bool:
        """True when a record of the CRM kind *kind* can pass. A tool asks
        it before its read, so a kind that cannot pass is never read."""

    def crm_fields(self, kind: str) -> frozenset[str]:
        """The fields of the CRM kind *kind* that the policy names, or an
        empty set. A tool refuses a filter on any other field, because the
        rows that match would show the hidden value."""

    def task_projects(self) -> tuple[str, ...]:
        """The projects whose tasks can pass, sorted, or an empty tuple. A
        tool reads only these projects."""

    def crm_row(self, kind: str, row: Mapping[str, Any]) -> dict[str, Any] | None:
        """*row* of the CRM kind *kind*, cut to the fields that the policy
        names, or None when the channel may not read the record."""

    def task_row(self, row: Mapping[str, Any]) -> dict[str, Any] | None:
        """*row* of a task, or None when the channel may not read it."""


_PIN: contextvars.ContextVar[ChannelRunPin | None] = contextvars.ContextVar(
    "team_channel_pin", default=None,
)


def channel_pin() -> ChannelRunPin | None:
    """The pin of the current channel run, or None outside a channel run."""
    return _PIN.get()


@contextlib.contextmanager
def pin_channel_run(pin: ChannelRunPin) -> Iterator[ChannelRunPin]:
    """Pin *pin* on the current run until the block ends."""
    token = _PIN.set(pin)
    try:
        yield pin
    finally:
        _PIN.reset(token)
