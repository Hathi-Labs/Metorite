"""The AI question of the ``notes`` pack (task 4727, P-4g).

Spec: ``project-docs/specs/chat_parity.md`` section 6.2. A member asks one
question about one of the own meetings from the chat. The tool sends one
route of ``gateway/routes/notes/``:

* :func:`notes_ask_meeting` sends ``POST /notes/meetings/{id}/ask``
  (``qa.ask_meeting``).

**The owner's decision** (Vijay, 2026-12-01, answer ``1c674848``, question
"How should the chat ask a question about a meeting?"): "One approval card
before each question. The card names the meeting, the question and that it
uses AI credits. The tool then also works in a marked chat."

**One card before each question, in each chat.** The tool reads the meeting
with ``GET /notes/meetings/{id}`` first. That route checks the owner, so a
meeting of another member answers 404, and the tool shows no card and spends
nothing. The card shows the title and the date from that server read, never
from the model. It shows the exact question, line by line and whole, and it
says that the question uses AI credits. Only an approve sends the question,
and the tool sends exactly the question of the card to the meeting of the
card. A decline, a timeout, a steer and a chat with no card send nothing.

**No person, no card, no spend.** Before any request, the tool refuses a run
that no person watches (``no_person_present``), a batch run, a delegated run
(``org_admin_more_tools._delegated``), a covered run, a ``no_egress`` run
outside a pack call and a run with no card channel (:func:`_no_person_here`).
``notes_write_tools._headers`` refuses a run with no member and a shared
room. The card itself asks with ``non_interactive_default="deny"``.

**A marked chat keeps it.** The tool says ``card_write=True``, and it is on
``egress.HELD_CARD_WRITE_TOOLS`` with its two parameters pinned. That is the
seam of every write that a held chat keeps behind its card (RX-1, D169). So
``egress.is_held_card_write`` keeps it in a chat that read outside text,
where ``HELD_CARD_WRITES_ORGS`` names the org. With that switch off, the tool
says ``open_world=True``, so a held chat drops it as before. A covered run
drops it too (``egress.covered_chain``). The annotation stays
``open_world=True``, as for the CRM writes: the list keeps the tool, never a
claim on the annotation.

**The server decides the right.** The ask route checks the owner with
``core.load_owned_meeting`` BEFORE it reads the transcript and before it calls
the model. Its session comes from ``_tenant_session``, which binds the tenant.
The tool takes no org, caller or owner argument (R5). The meeting id must be
one UUID, and it goes through ``urllib.parse.quote``.

**The answer is data.** The model wrote the answer from the transcript, and
people in the call wrote the transcript. So the answer, the numbers of the
cited segments and the note on a cut transcript come back in ONE untrusted
frame, ``MEETING ANSWER``. The tool marks the chat as one that read outside
text (``egress.mark_untrusted_answer``).

**A failed model run shows one fixed sentence.** The route answers 502 when
the model gives no answer. That happens when the model is down, or when the
AI credits of the organization are used up. The tool names both causes, and
never shows the error of a provider.

Fences: ``tests/unit/test_notes_ai_tools.py``,
``tests/unit/test_notes_ai_tools_r8.py`` and
``tests/unit/test_held_card_writes.py``.
"""

from __future__ import annotations

from typing import Any

from acb_skills import notes_meeting_write_tools as mw
from acb_skills import notes_read_tools as reads
from acb_skills import notes_write_tools as nw
from acb_skills.hidden_text import hidden_problem
from acb_skills.tool_annotations import annotate

__all__ = ["NOTES_AI_TOOLS", "notes_ask_meeting"]

#: The longest question that the tool sends. The route takes any length, and
#: each character goes into the prompt, so the tool keeps it short.
MAX_QUESTION = 500
#: The longest answer that a result shows. The route asks for 700 tokens.
MAX_ANSWER = 4000
#: The seconds that the tool waits for the model. The route makes one call with
#: one fallback model.
ASK_TIMEOUT = 90.0

_NOTHING = "Nothing was asked, and no AI credits were used."
_NO_QUESTION = f"question: Send one question about the meeting. {_NOTHING}"
_LONG_QUESTION = f"question: Send at most {MAX_QUESTION} characters. {_NOTHING}"
_NO_TEXT = f"question: Send text. {_NOTHING}"
_QUOTES = f"question: The text holds « or », and the card cannot show it. {_NOTHING}"
_NOT_FOUND = (f"No meeting with that id is in your library. {_NOTHING} Read "
              "notes_meetings for the ids.")
_NO_TRANSCRIPT = ("This meeting has no transcript yet, so there is nothing to ask about. "
                  f"{_NOTHING}")
_NO_PERSON = ("No person can approve a card in this run, and each question needs one. "
              f"{_NOTHING} Ask in your own chat.")
_NO_CARD = f"This chat shows no card. {_NOTHING} Ask in your own chat."
_NOT_DONE = f"{_NOTHING} The decision was {{decision}}."
_WONT_FIT = f"This question does not fit on one card. {_NOTHING} Send a shorter question."
#: The one sentence of a 502. It names both causes, and no provider text.
NO_ANSWER = ("No answer came back. The AI model is not available now, or your "
             "organization has used up its AI credits. Try again later, or ask an "
             "admin to check the AI credits.")
_NO_REPLY = ("The Notes route did not answer in time. The question may have used AI "
             "credits. Try again later.")
_FAILED = "The Notes route could not answer (status {status}). Try again later."
_CUT = ("The transcript was too long to read whole. The answer used only the parts "
        "that match the question best, so the answer can be in another part.")
_TEXT_NOTE = ("The AI wrote this answer from the meeting transcript, and people in "
              "the call wrote the transcript.")

#: The words of the card.
CARD_TITLE = "Ask the AI about this meeting?"
CARD_DETAIL = "This question uses AI credits."
CREDITS_ROW = ("Cost: this question uses AI credits of your organization. A used "
               "credit does not come back.")
_CARD_NOTE = ("The AI reads the transcript of this meeting and answers the question "
              "below. The question changes nothing in the meeting. The meeting title "
              "came from your meeting, and other people may have written it. Approve "
              "to ask. Reject to ask nothing.")
#: A line break that is not a new line. The card could not show it.
_OTHER_BREAKS = (chr(0x2028), chr(0x2029))


def _question(raw: Any) -> str:
    """*raw* as the route gets it, or a refusal before any request. The card
    shows this exact text, so a text that the card cannot show is refused."""
    if not isinstance(raw, str):
        raise nw._Refused(_NO_TEXT)
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise nw._Refused(_NO_QUESTION)
    problem = hidden_problem(text, "question")
    if problem is not None:
        raise nw._Refused(f"{problem} {_NOTHING}")
    if "«" in text or "»" in text or any(mark in text for mark in _OTHER_BREAKS):
        raise nw._Refused(_QUOTES)
    if len(text) > MAX_QUESTION:
        raise nw._Refused(_LONG_QUESTION)
    return text


def _no_person_here() -> bool:
    """True when no person can approve a card in this run: a frame with no
    run or no member, a batch run, a run with no person present, a delegated
    run, or a run with no card channel. Each test fails closed.

    ``no_egress`` refuses only outside a pack call. A pack call in a held chat
    binds ``no_egress=True`` for its owner (``tool_packs.owner_scope``), and
    the member of that chat still sees the card. A run is ``no_egress`` only
    when it is delegated or covered, so the delegation test and
    ``egress.covered_chain`` refuse such a run inside a pack call too."""
    from acb_common.no_person import no_person_present

    from acb_skills import ask_tools
    from acb_skills.egress import NO_EGRESS_KEY, PACK_CALL_KEY, covered_chain
    from acb_skills.org_admin_more_tools import _delegated
    from acb_skills.write_artifact import artifact_context

    ctx = artifact_context()
    if not ctx.get("member") or ctx.get("batch_thread") is True:
        return True
    if ctx.get(NO_EGRESS_KEY, True) is not False and ctx.get(PACK_CALL_KEY) is not True:
        return True
    return (no_person_present() or covered_chain() or _delegated()
            or not ask_tools.confirmation_channel_open())


def card_rows(meeting: dict[str, Any], question: str) -> list[tuple[str, str]]:
    """The rows of the one card: the meeting and its date from the server
    read, the exact question, and the cost."""
    rows = [("meeting", f"Meeting: {mw._shown(meeting.get('title'))}")]
    if meeting.get("scheduled_at"):
        rows.append(("date", f"Planned for: {mw._shown(meeting['scheduled_at'])}"))
    if meeting.get("start_at"):
        rows.append(("date", f"Started: {mw._shown(meeting['start_at'])}"))
    if not meeting.get("scheduled_at") and not meeting.get("start_at"):
        rows.append(("date", "Date: (no date)"))
    rows += [("question", f"Question line {n}: «{line}»")
             for n, line in enumerate(question.split("\n"), start=1)]
    rows.append(("cost", CREDITS_ROW))
    return rows


async def _meeting(mid: str) -> dict[str, Any]:
    """The meeting as the owner-checked read gives it. A 404 is the fixed
    refusal, and the tool then shows no card."""
    try:
        return await mw._meeting(mid)
    except nw._Refused as exc:
        if exc.result.get("status") == 404:
            raise nw._Refused(_NOT_FOUND, status=404) from None
        raise


async def _approve(meeting: dict[str, Any], question: str) -> None:
    """Show the ONE card and wait. Return only on an approve."""
    try:
        await nw._decide(CARD_TITLE, CARD_DETAIL, _CARD_NOTE, card_rows(meeting, question))
    except nw._Refused as exc:
        decision = exc.result.get("decision")
        if exc.result.get("error") == nw._WONT_FIT:
            raise nw._Refused(_WONT_FIT) from None
        if decision == "no_card":
            raise nw._Refused(_NO_CARD, decision="no_card") from None
        if decision in ("revised", "stopped"):
            raise nw._Refused(_NOT_DONE.format(decision=decision),
                              decision=decision) from None
        raise


def _refusal_of(exc: nw._Refused) -> nw._Refused:
    """The refusal of the ask route in fixed words. No text of the route, and
    so no text of a provider, reaches the model."""
    status = exc.result.get("status")
    if status is None:
        if exc.result.get("error") in (nw._NO_MEMBER, nw._SHARED_ROOM):
            return exc
        return nw._Refused(_NO_REPLY)
    if status == 404:
        return nw._Refused(_NOT_FOUND, status=404)
    if status == 409:
        return nw._Refused(_NO_TRANSCRIPT, status=409)
    if status == 502:
        return nw._Refused(NO_ANSWER, status=502)
    if status in (401, 403):
        return exc
    return nw._Refused(_FAILED.format(status=int(status)), status=int(status))


def _cited(data: dict[str, Any]) -> list[int]:
    """The segment numbers that the route cites, in order, each once."""
    out: list[int] = []
    for row in data.get("citations") or []:
        idx = row.get("idx") if isinstance(row, dict) else None
        if isinstance(idx, int) and not isinstance(idx, bool) and idx not in out:
            out.append(idx)
    return out


# card_write: a held chat keeps it only through ``egress.HELD_CARD_WRITE_TOOLS``
# (owner answer 1c674848). open_world stays True: the route sends the
# transcript to the AI model and spends AI credits.
@annotate(read_only=False, idempotent=False, open_world=True, card_write=True)
async def notes_ask_meeting(meeting_id: str, question: str) -> dict[str, Any]:
    """Ask the AI one question about one of your meetings, after one card that names the meeting, the question and the AI credits. The AI answers from the transcript only, and names the transcript segments that it used. It changes nothing in the meeting. A meeting with no transcript yet gets no answer."""
    try:
        nw._headers()
        mid = mw._mid(meeting_id)
        text = _question(question)
        if _no_person_here():
            raise nw._Refused(_NO_PERSON)
        meeting = await _meeting(mid)
        await _approve(meeting, text)
        try:
            data = await nw._send(
                "POST", reads._meeting_path("/notes/meetings/{}/ask", mid),
                {"question": text}, timeout=ASK_TIMEOUT)
        except nw._Refused as exc:
            raise _refusal_of(exc) from None
        if not isinstance(data, dict) or not isinstance(data.get("answer"), str):
            raise nw._Refused(reads._SHAPE)
    except nw._Refused as exc:
        return exc.result
    truncated = data.get("truncated") is True
    body: dict[str, Any] = {
        "answer": reads._long(data["answer"], MAX_ANSWER),
        "cited_segments": _cited(data),
        "truncated": truncated,
    }
    if truncated:
        body["truncated_note"] = _CUT
    await reads._mark_read()
    return reads._framed("MEETING ANSWER", body, "answer", note=_TEXT_NOTE, meeting_id=mid)


#: The AI tools of the ``notes`` pack, in the order of its skill family.
NOTES_AI_TOOLS = (notes_ask_meeting,)
