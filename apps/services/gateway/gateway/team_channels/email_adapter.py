"""The email adapter of a team channel (CH-TEAM-2a, task 6007).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the
CH-TEAM-2 block and ``CH-TEAM-2a``. The adapter sends ONE plain mail to the
member addresses of an email channel, from the reader's own private mailbox.

Rules that must stay true:

* :func:`~gateway.team_channels.adapters.send_to_channel` is the one caller
  of :meth:`EmailChannelAdapter.deliver_checked`. The adapter takes a checked
  message only, and it sends the text that the send check left.
* The flag is read again here: while ``TEAM_CHANNELS_ORGS`` does not hold the
  org of the channel, nothing goes out.
* The sender is the reader of the run. Just before the mailbox read, the
  adapter checks again that the reader is an active member of the channel's
  org, and it refuses with ``reader_not_in_org`` when not.
* The mailbox is the ONE private mailbox of the reader in the bound org
  (``mailbox_access.private_predicate`` and the bound org). No mailbox, or
  more than one, refuses. A shared mailbox is never used, whatever
  ``EMAIL_SHARED_MAILBOX`` says. ⚠️ The clause of the bound org is the only
  tenant guard of that read on a database where ``email_accounts`` has no
  FORCE RLS. Do not remove it.
* The addresses come from ``audience.channel_audience``, read again at send
  time. A paused channel, a ``participants_version`` that is not the one of
  the check, and an empty allowed set each refuse. The adapter reads no
  participant row and no ``people`` row of its own. It adds no Cc and no Bcc.
* The subject is the title of the channel, and the body is the checked text.
* ``deliver_checked`` makes each check on the session of the caller, and it
  loads the mailbox there too. Then it returns a ``ReadySend``. The mailbox
  signs in and sends in ``adapters.finish_send``, after that session closes
  (EM-T4a-4 slice 4d). No later read chooses a mailbox, so the mail goes from
  the one that passed the check of a private mailbox. The flag is read once
  more at the start of that send.
* A refusal before the send starts raises
  :class:`~gateway.team_channels.adapters.ChannelSendRefused`. A raise after
  the send starts goes up as it is, because the mail may have gone (B8).
* When the mail server refuses some addresses, the mail went to the others.
  The adapter raises ``ChannelSendRefused("partial_refused:<n>")``, so the
  send does not read as a plain success, and nothing tries it again (B8).
* CH-TEAM-2b registers the adapter on first use. The workflow step calls
  :func:`ensure_email_adapter` before its send, and that call registers the
  adapter only when no adapter holds the kind ``email``. A test that
  registered a fake keeps its fake. :func:`register_email_adapter` has one
  caller, the test.

Fence: ``tests/unit/test_team_channel_email_adapter_r8.py``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from gateway.team_channels.adapters import (
    ChannelSendRefused,
    ReadySend,
    register_adapter,
    unregister_adapter,
)
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.flags import team_channels_allowed
from gateway.team_channels.read_scope import NO_READER
from gateway.team_channels.send_check import CheckedMessage, SendRefused, is_checked
from gateway.team_channels.store import _BOUND_ORG, TeamChannel

#: The channel kind of this adapter.
KIND = "email"

#: The codes of a refusal before the send starts.
WRONG_CHANNEL = "wrong_channel"
FLAG_OFF = "flag_off"
NO_SENDER = "no_sender"
NO_CHANNEL = "no_channel"
PAUSED = "paused"
AUDIENCE_CHANGED = "audience_changed"
NO_AUDIENCE = "no_audience"
NO_MAILBOX = "no_mailbox"
MANY_MAILBOXES = "many_mailboxes"
#: The start of the code when the mailbox did not load or sign in. The code
#: of ``PlainSendNotStarted`` follows it.
NOT_STARTED = "send_not_started:"
#: The start of the code when the mail server refused some addresses after
#: the send. The count of refused addresses follows it. The mail went to
#: each other address.
PARTLY_REFUSED = "partial_refused:"

#: An active member of the bound org, with the email of the reader. The
#: channel's org must be the bound org too.
_ACTIVE_READER_SQL = f"""
SELECT 1 FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND organization_id = CAST(:org AS uuid)
   AND status = 'active'
   AND lower(email) = :email
 LIMIT 1
"""


def _mailbox_sql() -> str:
    # Inside the function: ``gateway.routes.email`` loads the email routes,
    # and this package must not load them when another module imports it.
    from gateway.routes.email.mailbox_access import private_predicate

    return (
        "SELECT id::text AS id FROM email_accounts WHERE "
        + private_predicate(uid="uid")
        + f" AND organization_id = {_BOUND_ORG} ORDER BY id LIMIT 2"
    )


async def reader_is_active(db: Any, organization_id: str, reader: str) -> bool:
    """True when *reader* is an active member of *organization_id*, and that
    org is the bound org. *reader* is in lower case."""
    row = (await db.execute(text(_ACTIVE_READER_SQL),
                            {"org": organization_id, "email": reader})).first()
    return row is not None


async def private_mailbox_of(db: Any, reader: str) -> str:
    """The id of the ONE private mailbox of *reader* in the bound org.

    ``user_id`` must equal *reader* exactly, so the caller gives the lower
    case form. Raises :class:`ChannelSendRefused` with ``no_mailbox`` or
    ``many_mailboxes``."""
    rows = (await db.execute(text(_mailbox_sql()), {"uid": reader})).all()
    if not rows:
        raise ChannelSendRefused(NO_MAILBOX)
    if len(rows) > 1:
        raise ChannelSendRefused(MANY_MAILBOXES)
    return str(rows[0]._mapping["id"])


class EmailChannelAdapter:
    """The adapter for the kind ``email``. It holds no state."""

    kind = KIND

    async def deliver_checked(
        self, channel: TeamChannel, message: CheckedMessage, sender: str, *, db: Any,
    ) -> ReadySend:
        """Check the send of *message* to the members of *channel*, from the
        private mailbox of *sender*. *db* is the tenant session of the caller.
        No mail goes here: the returned ``ReadySend`` sends it."""
        # Inside the function, for the reason of ``_mailbox_sql``.
        from gateway.routes.email.transport.send import (
            PlainSendNotStarted,
            PlainSendPartlyRefused,
            load_plain_mailbox,
            send_plain_to_many_as_owner,
        )

        if not is_checked(message):
            raise SendRefused("A send needs the message of the send check.")
        if channel.kind != KIND or channel.id != message.channel_id:
            raise ChannelSendRefused(WRONG_CHANNEL)
        if not team_channels_allowed(channel.organization_id):
            raise ChannelSendRefused(FLAG_OFF)
        reader = (sender or "").strip().lower()
        if not reader:
            raise ChannelSendRefused(NO_SENDER)
        audience = await channel_audience(db, channel.id)
        if audience is None:
            raise ChannelSendRefused(NO_CHANNEL)
        if audience.paused:
            raise ChannelSendRefused(PAUSED)
        if audience.participants_version != message.participants_version:
            raise ChannelSendRefused(AUDIENCE_CHANGED)
        to = list(audience.allowed)
        if not to:
            raise ChannelSendRefused(NO_AUDIENCE)
        if not await reader_is_active(db, channel.organization_id, reader):
            raise ChannelSendRefused(NO_READER)
        account_id = await private_mailbox_of(db, reader)
        try:
            mailbox = await load_plain_mailbox(db, reader, account_id)
        except PlainSendNotStarted as exc:
            raise ChannelSendRefused(NOT_STARTED + exc.code) from exc

        async def _send() -> None:
            if not team_channels_allowed(channel.organization_id):
                raise ChannelSendRefused(FLAG_OFF)
            try:
                await send_plain_to_many_as_owner(mailbox, to, channel.title, message.text)
            except PlainSendNotStarted as exc:
                raise ChannelSendRefused(NOT_STARTED + exc.code) from exc
            except PlainSendPartlyRefused as exc:
                # The mail went to the others. Nothing tries it again (B8).
                raise ChannelSendRefused(f"{PARTLY_REFUSED}{len(exc.refused)}") from exc

        return ReadySend(channel.organization_id, _send)


def register_email_adapter() -> EmailChannelAdapter:
    """Register the email adapter, and return it. Only the test calls this
    in CH-TEAM-2a. It raises when an adapter for ``email`` is registered."""
    adapter = EmailChannelAdapter()
    register_adapter(adapter)
    return adapter


def ensure_email_adapter() -> None:
    """Register the email adapter when no adapter holds the kind ``email``
    (CH-TEAM-2b). The one caller is ``routes/workflows/channel_post.py``,
    just before its send. The send stays dark: the adapter and
    ``send_to_channel`` each read ``TEAM_CHANNELS_ORGS`` again."""
    from gateway.team_channels.adapters import registered_kinds

    if KIND not in registered_kinds():
        register_adapter(EmailChannelAdapter())


def unregister_email_adapter() -> None:
    """Remove the adapter of the kind ``email``."""
    unregister_adapter(KIND)
