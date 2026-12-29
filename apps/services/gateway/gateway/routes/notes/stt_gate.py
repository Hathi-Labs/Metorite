"""Notes: a closed organization does not spend on speech-to-text (task 6836).

Spec: ``project-docs/specs/customer_console.md`` §6A.10d, slices 2a and 3. A
recording and the live captions call the vendor directly, so the Console never
refused them. This module asks ``acb_stt.stt_access()`` first, and it holds the words.

* Off, the default, it asks nothing and refuses nothing (``STT_LIFECYCLE_ORGS``).
* A recording needs a clear yes. Its file stays, so the member can retry.
* Captions stop only on a clear "closed". To lose the captions of an active
  organization is worse than the spend of one meeting (task 4126).

⚠️ The member scope goes around the question only. Around the whole job, it would
change who pays for the notes and the speaker names.

* The meeting bot has no session. The payer is the owner of the meeting, and for an
  old meeting with no owner it is the member who sent the bot.

Fences: ``tests/unit/test_notes_stt_gate_r8.py`` and
``tests/unit/test_stt_lifecycle_gate.py``.
"""
from __future__ import annotations

import asyncio

from acb_common import get_settings, job_member_scope
from acb_stt import SttAccess
from fastapi import HTTPException
from gateway.routes.notes.core import _log

WORDS_CLOSED = (
    "Your organization is suspended or closed, so the recording was not transcribed. "
    "The recording is saved. Ask an owner or an admin of your organization to contact support."
)
WORDS_NOT_CHECKED = (
    "The recording was not transcribed, because the account check gave no answer. "
    "The recording is saved. Try again later. "
    "If this continues, ask an admin of your organization to contact support."
)
WORDS_NO_CAPTIONS = (
    "Your organization is suspended or closed, so live captions are off. "
    "The recording continues without them."
)

#: Seconds before each ask of a recording. The gate itself has no retry.
_ASK_AFTER = (0, 5, 20)


class RecordingRefused(Exception):
    """The recording was not sent to the vendor. The text is for the member."""


def lifecycle_gate_on(organization_id: str | None) -> bool:
    """True when ``STT_LIFECYCLE_ORGS`` holds the org, or holds ``*``. The one
    reader of the flag. An empty org is off, and a flag reload applies."""
    org = str(organization_id or "").strip().lower()
    raw = str(getattr(get_settings(), "stt_lifecycle_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return bool(org) and ("*" in listed or org in listed)


async def _ask(member: str) -> SttAccess:
    """One question for *member*, whom our own rows or the session named."""
    from acb_stt import stt_access

    with job_member_scope(member, app="notes", agent="notes.automation"):
        return await stt_access()


async def _is_here(org: str, member: str) -> bool:
    """Whether *member* is still an active member of *org*. Under the box key the
    Console finds the org from the member, so a member who moved to another org
    would bring the answer of that org. A failed read is a no."""
    from gateway.my_day_loop import departed

    if "@" not in member:
        return False
    try:
        return await departed(org, member) is None
    except Exception as exc:
        _log.warning("notes.stt_payer_unread", error=type(exc).__name__)
        return False


async def refuse_a_closed_recording(
    org: str | None, owner: str | None, triggered_by: str,
) -> None:
    """Raise :class:`RecordingRefused` unless the Console says yes.

    The payer is the owner of the meeting. An old row with no owner takes the
    member who started the job. Call it before the audio is read, with no open
    database session: it can wait 40 seconds."""
    if not lifecycle_gate_on(org):
        return
    payer = str(owner or triggered_by or "").strip()
    access = SttAccess.UNKNOWN
    if await _is_here(str(org), payer):
        for wait in _ASK_AFTER:
            await asyncio.sleep(wait)
            access = await _ask(payer)
            if access is not SttAccess.UNKNOWN:
                break
    if access is SttAccess.CLOSED:
        raise RecordingRefused(WORDS_CLOSED)
    if access is not SttAccess.OPEN:
        raise RecordingRefused(WORDS_NOT_CHECKED)


async def refuse_closed_captions(org: str | None, member: str | None) -> None:
    """403 for the browser captions of a closed organization. No answer is a yes.
    The session bound *member* to *org*, so no second membership read runs."""
    if lifecycle_gate_on(org) and member and await _ask(member) is SttAccess.CLOSED:
        raise HTTPException(status_code=403, detail=WORDS_NO_CAPTIONS)


async def closed_for_the_bot(org: str, payer: str | None) -> bool:
    """True only when the Console says that the org of a bot meeting is closed.

    The worker has no session, so the caller reads *payer* from the meeting. Call it
    with no open database session. A payer who left the org asks nothing. The worker
    asks each 30 seconds, so the next question is the retry."""
    payer = str(payer or "").strip()
    return (lifecycle_gate_on(org) and await _is_here(org, payer)
            and await _ask(payer) is SttAccess.CLOSED)
