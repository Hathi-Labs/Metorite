"""Post one answer of Mira in a linked WhatsApp group (FO-71b part 3, task 6751).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 3.
This module has no route. The tag run of part 4 (task 6752) calls :func:`post`.

It owns the sessions, because the package ``team_channels`` opens none:

0. It asks who is in the group now, with no session open during the wait.
1. It claims the answer and commits. From here a second try posts nothing.
2. ``adapters.send_to_channel`` checks the text and calls the link service.
3. It writes the end: ``sent``, ``unsure`` or ``refused``. A cancel or a fault
   after the claim is ``unsure``.
4. It stores the message of Mira, so a reply to it is a tag. A fault here never
   undoes ``sent``.

No log line and no audit row holds the text, a name, a phone, a JID or an id of
WhatsApp.

Fence: ``tests/unit/test_wa_trial_transport.py`` (R8).
"""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant
from gateway.db import tenant_session
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats import people_refresh
from gateway.team_channels import answers, ingest, wa_answer, wa_link
from gateway.team_channels.adapters import SendResult, send_to_channel
from gateway.team_channels.run_tools import ChannelRun
from gateway.team_channels.send_check import NOT_HERE
from gateway.team_channels.store import clean_text

_log = get_logger("gateway.routes.team_chats.answer")

#: The send check can add one sentence, and the claim is used by then.
MAX_BODY = answers.MAX_TEXT - len(NOT_HERE) - 2

#: The name of the sender of a stored answer.
LABEL = "Mira"


@dataclasses.dataclass(frozen=True)
class Outcome:
    """What :func:`post` did. ``state`` is ``sent``, ``unsure`` or ``refused``.
    ``reason`` is a fixed word, and None for ``sent``."""

    state: str
    reason: str | None = None


async def post(run: ChannelRun, message_id: Any, body: str) -> Outcome:
    """Post *body* as the answer of *run* to the tagged message *message_id*, for
    the org that the caller bound. It posts at most once."""
    org = str(current_tenant() or "").lower()
    if not run.asker or not org or run.organization_id.lower() != org:
        return _refused(run, "no_asker" if org and not run.asker else "wrong_org")
    body = clean_text(body, len(body))  # the service refuses a NUL
    # A card with no words still posts: the check writes its line (FO-76).
    if not body.strip() and not run.parked:
        return _refused(run, "empty")
    if run.parked and len(body) > MAX_BODY:
        # The words give way to the line of the card. The cut is between two words,
        # because the send check does not know half a link.
        body = body[:MAX_BODY + 1].rsplit(None, 1)[0][:MAX_BODY]
    if len(body) > MAX_BODY:
        return _refused(run, "too_long")
    if not await people_refresh.refresh(run.channel_id):
        return _refused(run, "people_unknown")
    try:
        async with tenant_session() as db:
            claim = await answers.claim(db, run.channel_id, message_id)
    except answers.AnswerRefused as refused:
        return _refused(run, refused.code)
    try:
        async with tenant_session() as db:
            result = await send_to_channel(db, dataclasses.replace(run, answer=claim), body)
    except BaseException as exc:
        # A cancel too. The row says `unsure` before the raise goes on.
        await asyncio.shield(_finish(run, claim, "unsure", type(exc).__name__))
        raise
    state = "sent" if result.sent else (
        "unsure" if result.reason == wa_answer.UNSURE else "refused")
    await asyncio.shield(_finish(run, claim, state, result.reason))
    if state == "sent":
        await _keep(run, result)
    return Outcome(state, result.reason)


def _refused(run: ChannelRun, code: str) -> Outcome:
    _log.info("team_chats.answer", channel_id=run.channel_id, state="refused", reason=code)
    return Outcome("refused", code)


async def _finish(run: ChannelRun, claim: str, state: str, reason: str | None) -> None:
    """Write the end of the claim and its audit row. It never raises for a fault
    of the database: a row that stays ``sending`` counts as ``unsure``."""
    try:
        async with tenant_session() as db:
            await answers.finish(db, claim, state)
    except Exception as exc:  # the type only, never the text
        _log.warning("team_chats.answer_end_failed", channel_id=run.channel_id,
                     error=type(exc).__name__)
    _log.info("team_chats.answer", channel_id=run.channel_id, state=state, reason=reason)
    record_admin_change(run.asker, "org.team_chat_answered", f"team_chat:{run.channel_id}",
                        organization_id=run.organization_id, answer_id=claim, state=state)


async def _keep(run: ChannelRun, result: SendResult) -> None:
    """Store the message of Mira with its id of WhatsApp."""
    posted, verdict = result.posted, result.verdict
    if posted is None or verdict is None or verdict.message is None:
        return
    try:
        async with tenant_session() as db:
            await ingest.ingest_messages(db, run.channel_id, "trial", [ingest.SourceMessage(
                source_key=posted.answer_key,
                sent_at=datetime.strptime(posted.sent_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC),
                kind="text", sender_label=LABEL, sender_id=posted.sender_id,
                sender_address=await wa_link.device_phone(db), body=verdict.message.text,
                from_bot=True, reply_to_key=posted.message_key)])
    except Exception as exc:  # the type only, never the text
        _log.warning("team_chats.answer_not_kept", channel_id=run.channel_id,
                     error=type(exc).__name__)
