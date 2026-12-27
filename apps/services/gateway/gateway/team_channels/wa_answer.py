"""The adapter of a linked WhatsApp group (FO-71b part 3, task 6751).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 3.

``adapters.send_to_channel`` is its one caller, after the send check. It gives
the checked text to the link service of D272, and to nothing else. It shares no
code with the Meta Cloud API (TR3).

* A code of :data:`UNSURE` means that the message may be in the group. Each
  other :class:`~gateway.team_channels.adapters.ChannelSendRefused` means that
  nothing was posted. No code sends again.
* An answer that did not come, or that is not signed, is ``unsure``.

Fence: ``tests/unit/test_wa_trial_transport.py`` (R8).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from gateway.team_channels import answers, wa_control
from gateway.team_channels.adapters import ChannelSendRefused
from gateway.team_channels.send_check import CheckedMessage
from gateway.team_channels.store import TeamChannel

UNSURE = "unsure"
#: The faults of the control client from before it calls the service.
_NOT_CALLED = frozenset({"closed", "not_loopback", "unbound"})


@dataclass(frozen=True)
class Posted:
    """An answer that WhatsApp took."""

    answer_key: str = field(repr=False)
    message_key: str = field(repr=False)
    sent_at: str
    sender_id: str = field(repr=False)


async def deliver_checked(channel: TeamChannel, message: CheckedMessage, claim_id: str | None,
                          *, db: Any) -> Posted:
    """Post *message* for the claim *claim_id* of this run."""
    if not claim_id:
        # A standup, a digest and a post of a workflow answer no tag.
        raise ChannelSendRefused("no_tag")
    if message.changed:
        raise ChannelSendRefused("audience_changed")
    if len(message.text) > answers.MAX_TEXT:
        raise ChannelSendRefused("too_long")
    try:
        to = await answers.ready(db, channel.id, claim_id)
    except answers.AnswerRefused as refused:
        raise ChannelSendRefused(refused.code) from None
    try:
        got = await wa_control.answer(
            group=to.group, to=to.message_key, answer_id=to.answer_key, text=message.text)
    except wa_control.ControlError as exc:
        raise ChannelSendRefused(
            exc.code if exc.code in _NOT_CALLED else UNSURE) from None
    if got.status == 200:
        return Posted(answer_key=to.answer_key, message_key=to.message_key,
                      sent_at=got.body["sent_at"], sender_id=got.body["sender_id"])
    code = str(got.body["error"])
    # `answered`: the service marked this message before, so it may be posted.
    raise ChannelSendRefused(UNSURE if code in ("answered", UNSURE) else code)
