"""The adapter registry of team channels (CH-TEAM-1b, task 5124).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1,
"The adapters". CH-TEAM-1b builds the registry with NO real adapter.
CH-TEAM-2a adds the email adapter in ``email_adapter.py``, and nothing
registers it at startup yet (CH-TEAM-2b does). CH-TEAM-4 adds the WhatsApp
adapter and CH-TEAM-6 the Slack adapter.

Rules that must stay true:

* :func:`send_to_channel` is the ONE path to an adapter. It runs
  ``send_check.send_check`` first, and it gives the adapter only the
  :class:`~gateway.team_channels.send_check.CheckedMessage` of that check.
  No other code of the gateway calls ``deliver_checked``.
* An adapter takes a checked message only. :func:`send_to_channel` checks
  the seal again before it calls the adapter.
* The adapter gets the sender as its third argument: ``run.reader``, the
  bound reader of the run (D-CHT-2). It gets the caller's tenant session as
  the keyword ``db``. An adapter that refuses before its send
  starts raises :class:`ChannelSendRefused`, and :func:`send_to_channel`
  gives ``SendResult(False, code)``. Any other raise goes up as it is.
* A paused channel, a channel of another org and a text that is empty after
  the check send nothing.
* The path is dark: while ``flags.channel_open`` does not open the channel for
  the org, nothing goes out. No slice of §19 sends a live message (D-CHT-6).
* **A linked WhatsApp group never reaches a registered adapter** (FO-71b part 3,
  TR3). It goes to ``wa_answer.deliver_checked``, and only as the answer to a tag
  (``run.answer``). A group whose link ended gets ``not_linked``.

Fences: ``tests/unit/test_team_channel_read_scope_r8.py`` (done-when 6) and
``tests/unit/test_team_channel_email_adapter_r8.py`` (CH-TEAM-2a).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from gateway.team_channels import wa_link
from gateway.team_channels.flags import channel_open
from gateway.team_channels.send_check import (
    CheckedMessage,
    SendRefused,
    SendVerdict,
    is_checked,
    send_check,
)
from gateway.team_channels.store import CHANNEL_KINDS, TeamChannel, resolve_channel


class ChannelSendRefused(Exception):
    """An adapter did not send the message as a whole.

    Most codes mean a refusal before the send started, and no message went.
    A code that starts ``partial_refused:`` means that the mail server
    refused some addresses after the send, and the message went to the
    others. ``unsure`` of a linked WhatsApp group means that the message may be
    in the group. No code tries the send again (B8). ``code`` is a short code, and
    :func:`send_to_channel` gives it as the reason of its :class:`SendResult`."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class ChannelAdapter(Protocol):
    """One way out to one kind of channel."""

    #: A kind of ``store.CHANNEL_KINDS``.
    kind: str

    async def deliver_checked(
        self, channel: TeamChannel, message: CheckedMessage, sender: str, *, db: Any,
    ) -> None:
        """Send *message* to *channel* as *sender*. It gets only a checked
        message. *sender* is the bound reader of the run, never a value of a
        model or a request (R5). *db* is the tenant session of the caller, so
        the adapter opens no session of its own."""


_ADAPTERS: dict[str, ChannelAdapter] = {}


def register_adapter(adapter: ChannelAdapter) -> None:
    """Add *adapter* for its kind. One adapter for each kind."""
    kind = str(getattr(adapter, "kind", "") or "")
    if kind not in CHANNEL_KINDS:
        raise ValueError(f"unknown channel kind {kind!r}")
    if kind in _ADAPTERS:
        raise ValueError(f"an adapter for {kind!r} is already registered")
    _ADAPTERS[kind] = adapter


def unregister_adapter(kind: str) -> None:
    """Remove the adapter of *kind*, if one is registered."""
    _ADAPTERS.pop(kind, None)


def registered_kinds() -> tuple[str, ...]:
    """The kinds that have an adapter, sorted."""
    return tuple(sorted(_ADAPTERS))


@dataclass(frozen=True)
class SendResult:
    """What :func:`send_to_channel` did. ``sent`` is True only when the
    adapter took the checked message."""

    sent: bool
    reason: str | None
    verdict: SendVerdict | None = None
    #: What the link service said of an answer in a linked WhatsApp group
    #: (``wa_answer.Posted``). None for each other channel.
    posted: Any = None


async def send_to_channel(db: Any, run: Any, text: str) -> SendResult:
    """Send *text* of the channel run *run*, through the send check.

    *run* is a ``run_tools.ChannelRun``. It runs in the caller's tenant
    session.
    """
    channel = await resolve_channel(db, run.channel_id)
    if channel is None:
        return SendResult(False, "no_channel")
    linked = await wa_link.is_linked(db, channel)
    if linked is None:
        return SendResult(False, "not_linked")
    if not channel_open(channel.organization_id, linked):
        return SendResult(False, "flag_off")
    adapter = _ADAPTERS.get(channel.kind)
    if adapter is None and not linked:
        return SendResult(False, "no_adapter")
    verdict = await send_check(db, run, text)
    if verdict.message is None:
        return SendResult(False, verdict.reason, verdict)
    if not is_checked(verdict.message):
        raise SendRefused("A send needs the message of the send check.")
    posted = None
    try:
        if linked:
            # Inside the function: `wa_answer` imports this module.
            from gateway.team_channels import wa_answer

            posted = await wa_answer.deliver_checked(channel, verdict.message, run.answer, db=db)
        elif adapter is not None:
            await adapter.deliver_checked(channel, verdict.message, run.reader, db=db)
    except ChannelSendRefused as refused:
        return SendResult(False, refused.code, verdict)
    return SendResult(True, None, verdict, posted)
