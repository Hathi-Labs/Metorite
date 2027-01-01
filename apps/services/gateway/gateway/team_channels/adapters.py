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
* An adapter whose send is slow makes each check on ``db`` and returns a
  :class:`ReadySend`. :func:`send_to_channel` then sends nothing. The caller
  closes its session and calls :func:`finish_send` (EM-T4a-4 slice 4d).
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

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from acb_common.db import current_tenant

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


#: The code of a :class:`ReadySend` that runs outside the org of its channel.
WRONG_TENANT = "wrong_tenant"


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


class ReadySend:
    """A send that passed each check of its adapter, and did not start yet.

    :func:`finish_send` runs it, with no database session open. It runs only
    while *organization_id*, the org of the channel, is the bound tenant. It
    runs one time only: a second run raises and sends nothing (B8). It is
    spent before its first wait, so a cancel or two runs at one time never
    send two times."""

    def __init__(self, organization_id: str, send: Callable[[], Awaitable[None]]) -> None:
        self._org = str(organization_id or "").lower()
        self._send: Callable[[], Awaitable[None]] | None = send

    async def run(self) -> None:
        if not self._org or str(current_tenant() or "").lower() != self._org:
            raise ChannelSendRefused(WRONG_TENANT)
        send, self._send = self._send, None
        if send is None:
            raise RuntimeError("this send already ran")
        await send()


class ChannelAdapter(Protocol):
    """One way out to one kind of channel."""

    #: A kind of ``store.CHANNEL_KINDS``.
    kind: str

    async def deliver_checked(
        self, channel: TeamChannel, message: CheckedMessage, sender: str, *, db: Any,
    ) -> ReadySend | None:
        """Send *message* to *channel* as *sender*. It gets only a checked
        message. *sender* is the bound reader of the run, never a value of a
        model or a request (R5). *db* is the tenant session of the caller, and
        each check uses it. None means that the message went. An adapter that
        calls an outside system returns a :class:`ReadySend` and sends nothing
        here, because *db* is still open."""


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


#: The reason of a result whose send waits for :func:`finish_send`. No message
#: went, so a caller that forgets that call reads a send that failed.
NOT_DELIVERED = "not_delivered"


@dataclass(frozen=True)
class SendResult:
    """What :func:`send_to_channel` did. ``sent`` is True only when the
    adapter took the checked message. With ``ready`` set, nothing went yet:
    the caller closes its session and calls :func:`finish_send`."""

    sent: bool
    reason: str | None
    verdict: SendVerdict | None = None
    #: What the link service said of an answer in a linked WhatsApp group
    #: (``wa_answer.Posted``). None for each other channel.
    posted: Any = None
    #: The send that waits, or None.
    ready: ReadySend | None = field(default=None, repr=False, compare=False)


async def send_to_channel(db: Any, run: Any, text: str) -> SendResult:
    """Send *text* of the channel run *run*, through the send check.

    *run* is a ``run_tools.ChannelRun``. It runs in the caller's tenant
    session. When the result has ``ready``, no message went yet, and the
    caller calls :func:`finish_send` after that session closes.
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
    ready = None
    try:
        if linked:
            # Inside the function: `wa_answer` imports this module.
            from gateway.team_channels import wa_answer

            posted = await wa_answer.deliver_checked(channel, verdict.message, run.answer, db=db)
        elif adapter is not None:
            ready = await adapter.deliver_checked(channel, verdict.message, run.reader, db=db)
    except ChannelSendRefused as refused:
        return SendResult(False, refused.code, verdict)
    if ready is not None:
        return SendResult(False, NOT_DELIVERED, verdict, ready=ready)
    return SendResult(True, None, verdict, posted)


async def finish_send(result: SendResult) -> SendResult:
    """Run the send that *result* holds, and return the final result.

    Call it with NO database session open, and with the org of the run bound
    as the tenant. ``channel_post._deliver`` is the one caller. A result with no ``ready`` comes
    back as it is. A :class:`ChannelSendRefused` gives its code, as in
    :func:`send_to_channel`. Any other raise goes up as it is, because the
    message may have gone (B8)."""
    if result.ready is None:
        return result
    try:
        await result.ready.run()
    except ChannelSendRefused as refused:
        return SendResult(False, refused.code, result.verdict)
    return SendResult(True, None, result.verdict)
