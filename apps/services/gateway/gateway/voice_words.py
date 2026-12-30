"""The words of ONE voice note: the one paid call, for each channel.

Specs: ``project-docs/specs/team_chats.md`` §7.11 (a WhatsApp group) and
``project-docs/specs/whatsapp_assistant_channel.md`` §20.3 (a note to Mira).

``acb_skills.voice_note`` makes the WAV. :func:`words_of` sends it to the metered
transcribe door of the Console, one time and with no retry, because the Console
charges for each call. The caller claims the note first. The mic of the web chat
has its own door, ``routes/chat_transcribe.py``.

**The member comes from a row of our own tables**, never from a request (R11). A
log line holds a code and a status, and no word.

Fences: ``tests/unit/test_team_chats_voice_r8.py``, ``tests/unit/test_wac_voice.py``
and ``tests/unit/test_wac_voice_r8.py``.
"""

from __future__ import annotations

from acb_common import get_logger

from gateway.team_channels.ingest import MAX_BODY
from gateway.team_channels.store import clean_text

_log = get_logger("gateway.voice_words")


def wired() -> bool:
    """True when this box has a speech service to ask."""
    from acb_auth.console_resolve import router_is_wired

    return router_is_wired()


async def words_of(wav: bytes, *, member: str, agent: str, module: str,
                   language: str | None = None) -> tuple[str, str]:
    """The end state of a note and its words. *member* pays, as a proven member.

    The state is ``done``, ``empty``, ``no_credits``, ``no_model`` or ``failed``,
    and only ``done`` has words. *agent* names the call on the Usage page, and it
    starts the name of each log line. *language* is the member's own choice."""
    from acb_auth.console_resolve import transcribe_on_console
    from acb_common import job_member_scope

    from gateway.routes.chat_transcribe import console_answer

    try:
        with job_member_scope(member, app=module, agent=agent):
            status, answer = await transcribe_on_console(
                wav, filename="note.wav", content_type="audio/wav", member=member,
                member_proven=True, agent=agent, module_slug=module, language=language)
    except Exception as exc:  # the type only: a text of the error can hold a word
        _log.warning(f"{agent}_call_failed", error=type(exc).__name__)
        return "failed", ""
    if status == 402:
        return "no_credits", ""
    text = answer.get("text") if status == 200 else None
    if not isinstance(text, str):
        _log.warning(f"{agent}_call_refused", status=status)
        refusal = console_answer(status, answer)
        no_model = not isinstance(refusal, str) and refusal[1] == "no_model"
        return ("no_model" if no_model else "failed"), ""
    words = clean_text(text, MAX_BODY).strip()
    return ("done", words) if words else ("empty", "")
