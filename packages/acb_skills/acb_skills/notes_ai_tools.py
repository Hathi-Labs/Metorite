"""The AI question of the ``notes`` pack (task 4727, P-4g).

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. A member asks one
question about one of the own meetings from the chat. The tool sends one
route of ``gateway/routes/notes/``:

* :func:`notes_ask_meeting` sends ``POST /notes/meetings/{id}/ask``
  (``qa.ask_meeting``).

**The server decides the right.** The route checks the owner with
``core.load_owned_meeting`` BEFORE it reads the transcript and before it calls
the model. Its session comes from ``_tenant_session``, which binds the tenant.
A meeting of another member answers 404, so no model runs and no AI credit
goes. The tool takes no org, caller or owner argument (R5). The meeting id
must be one UUID, and it goes through ``urllib.parse.quote``.

**No card in a clear chat.** The route writes no row. It reads the transcript
and asks the model once, so it spends AI credits. The member asks for that
spend in the question itself, so a clear chat runs it at once. This follows
PAR-8a and D169: a spend that a person asked for in this turn needs no card.

**A held chat drops it.** A model run spends AI credits, and nothing can undo
that (D169, task 4001). So the tool says ``open_world=True``, as
``crm_rerun_analysis`` does, and it is not on
``egress.HELD_CARD_WRITE_TOOLS``. A ``no_egress`` run and a covered run drop
it by ``egress.is_egress_tool``. It also says ``read_only=False``, and the
owner of the pack is ``org-admin``, so ``egress.HELD_WRITE_OWNERS`` holds it
off in a held chat too. No list changed.

**The answer is data.** The model wrote the answer from the transcript, and
people in the call wrote the transcript. So the answer, the numbers of the
cited segments and the note on a cut transcript come back in ONE untrusted
frame, ``MEETING ANSWER``. The tool marks the chat as one that read outside
text (``egress.mark_untrusted_answer``).

**A failed model run shows one fixed sentence.** The route answers 502 when
the model gives no answer. That happens when the model is down, or when the
AI credits of the organization are used up. The tool names both causes, and
never shows the error of a provider.

Fences: ``tests/unit/test_notes_ai_tools.py`` and
``tests/unit/test_notes_ai_tools_r8.py``.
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

_NO_QUESTION = "question: Send one question about the meeting. Nothing was asked."
_LONG_QUESTION = (f"question: Send at most {MAX_QUESTION} characters. "
                  "Nothing was asked.")
_NO_TEXT = "question: Send text. Nothing was asked."
_NOT_FOUND = ("No meeting with that id is in your library, so nothing was asked. Read "
              "notes_meetings for the ids.")
_NO_TRANSCRIPT = ("This meeting has no transcript yet, so there is nothing to ask about. "
                  "Nothing was asked.")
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


def _question(raw: Any) -> str:
    """*raw* as the route gets it, or a refusal before any request."""
    if not isinstance(raw, str):
        raise nw._Refused(_NO_TEXT)
    text = raw.strip()
    if not text:
        raise nw._Refused(_NO_QUESTION)
    problem = hidden_problem(text, "question")
    if problem is not None:
        raise nw._Refused(f"{problem} Nothing was asked.")
    if len(text) > MAX_QUESTION:
        raise nw._Refused(_LONG_QUESTION)
    return text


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


@annotate(read_only=False, idempotent=False, open_world=True)
async def notes_ask_meeting(meeting_id: str, question: str) -> dict[str, Any]:
    """Ask one question about one of your meetings. The AI answers from the transcript only, and names the transcript segments that it used. Each question uses AI credits. It changes nothing in the meeting. A meeting with no transcript yet gets no answer."""
    try:
        nw._headers()
        mid = mw._mid(meeting_id)
        text = _question(question)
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
