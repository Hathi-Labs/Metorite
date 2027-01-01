"""HITL elicitation tool — agent asks the user clarifying questions mid-stream.

Provides ``ask_questions`` which mirrors VS Code Copilot Chat's
``vscode_askQuestions`` tool.  The agent pauses execution, the Control Plane
renders an interactive card with structured questions, and the user's answers
are injected as the next user message so the agent can continue with context.

Design (VS Code parity)
-----------------------
- Accepts an array of question objects, each with a ``header``, ``question``
  text, optional ``options`` (single/multi-select), and optional freeform input.
- One question can be marked ``recommended`` to highlight the default choice.
- The tool emits a ``CUSTOM`` AG-UI event (``elicitation_requested``) into the
  active SSE queue; the frontend renders an ``ElicitationCard`` inline.
- The agent MUST stop after calling this tool — the user's response will
  arrive as the next chat message.

Usage by agents::

    await ask_questions(json.dumps({
        "questions": [
            {
                "header": "Target Environment",
                "question": "Should I deploy to staging or production?",
                "options": [
                    {"label": "Staging", "recommended": true},
                    {"label": "Production"}
                ]
            }
        ]
    }))
"""
from __future__ import annotations

import contextlib as _contextlib
import contextvars as _contextvars
import json as _json
import re as _re
from collections.abc import Iterator as _Iterator
from dataclasses import dataclass as _dataclass
from typing import TYPE_CHECKING, Any
from typing import NamedTuple as _NamedTuple

from acb_common.brand import branded, product_name
from acb_common.no_person import no_person_present as _no_person_present

from acb_skills.memory_tools import run_member_address

if TYPE_CHECKING:  # the edit cards (EAC-1, EM-5), for the annotations only
    from acb_skills.plan_edit_card import PlanEdit
    from acb_skills.task_card import TaskEdit

# ── A run with no card channel (WS-47 WAC-3) ──────────────────────────────────
#
# A run that the server starts for a channel with no cards (WhatsApp) has no
# person who can see a card. Path C below would still find the run's thread,
# push the card to a stream that nobody reads and wait an hour on it. So the
# caller of such a run opens :func:`refuse_cards`, and inside it every card
# tool here answers at once: ``request_confirmation`` denies, and
# ``ask_questions`` returns a fixed line. Nothing is pushed, nothing waits,
# and the tool writes nothing, because every class B tool writes only after
# an approval.
#
# A ContextVar, so it is per run. A task that the run starts copies it, and
# ``orchestrator.copilot_agent.carry_run_context`` carries it into the
# Copilot SDK's callbacks. The default is False, so every web run is exactly
# as before. Fence: ``tests/unit/test_wac_bot_run.py`` (A6).
_CARDS_REFUSED: _contextvars.ContextVar[bool] = _contextvars.ContextVar(
    "acb_cards_refused", default=False,
)

# WS-47 WAC-4 adds one exception, and ``request_confirmation`` asks it first:
# ``acb_skills.whatsapp_acts.answer_card`` parks an allowed act for the
# member's Confirm, or answers that Confirm. Every other card is denied here.

#: What ``ask_questions`` returns in a run with no card channel.
NO_CARD_QUESTIONS = (
    "This chat cannot show questions. Ask the member in plain text in your "
    "reply, and stop."
)


@_contextlib.contextmanager
def refuse_cards() -> _Iterator[None]:
    """Deny every card for the run that this scope holds (WS-47 WAC-3)."""
    token = _CARDS_REFUSED.set(True)
    try:
        yield
    finally:
        _CARDS_REFUSED.reset(token)


def cards_refused() -> bool:
    """True inside :func:`refuse_cards`: this run has no card channel.

    A run with no person present has none either (AUTO-7a). So each reader
    of this switch closes for that run too.
    """
    return _CARDS_REFUSED.get() or _no_person_present()


def refuse_cards_for_run(refused: bool) -> _contextvars.Token[bool]:
    """Set the switch for a run whose scope is not a ``with`` block.

    ``executor.run_agent_stream`` is an async generator, so it holds the
    token from its start to its ``finally`` (review of PR #888, P2).
    *refused* is ``not shows_cards``. A stream that says it shows cards,
    inside a scope that refuses them, stays refused: a run never widens what
    its caller allowed. Give the token to :func:`release_cards_switch`.

    It is a ContextVar, so it covers the callers of ``run_agent_stream`` on
    MAF, whose tools run in the run's context. A Copilot SDK tool starts on a
    JSON-RPC thread with a fresh context. ``carry_run_context`` runs it in a
    copy of the run's context, so it is covered too. An agent that the carry
    cannot wrap is not. Fence: ``tests/unit/test_no_person_present.py``. The
    email chat route that passed ``shows_cards=False`` is gone (WS-17
    EM-G11f3). The chat pane of the Email app runs on ``/agent/run/stream``."""
    return _CARDS_REFUSED.set(bool(refused) or _CARDS_REFUSED.get())


def release_cards_switch(token: _contextvars.Token[bool]) -> None:
    """Undo :func:`refuse_cards_for_run`. A token from another context sets
    the default, so the switch never leaks into the next run on this task."""
    try:
        _CARDS_REFUSED.reset(token)
    except ValueError:
        _CARDS_REFUSED.set(False)


# Tools that PARK the turn waiting on a human. When a run's last tool is one of
# these, the turn ending with no closing assistant text is CORRECT, not a
# failure: the card these render IS the output, and (as the module docstring
# says) "the agent MUST stop after calling this tool".
#
# Anything reasoning about "the agent produced no text" must consult this set
# first, or it will report a normal question as a truncated answer — and tell
# the user to say "continue" when the right move is to answer the question.
#
# ``ask_user`` is the GitHub Copilot SDK's NATIVE elicitation tool (not defined
# in this module); it is listed because it parks the turn identically.
HITL_BLOCKING_TOOLS: frozenset[str] = frozenset({
    "ask_questions",
    "ask_user",
    "request_confirmation",
    # emit_generative_ui blocks only when the spec sets ``hitl: true``
    # (generative_ui_2 Phase 1) — but listing it unconditionally is correct
    # for every consumer of this set: the per-tool-timeout exemption is
    # harmless for the instant non-blocking emit, and a turn that ends on a
    # rendered UI card with no closing text is a legitimate ending (the card
    # IS the output), exactly like the other card tools above.
    "emit_generative_ui",
})


def is_hitl_blocking_tool(name: str) -> bool:
    """True if *name* is a tool that parks the turn awaiting user input."""
    return (name or "").strip().lower() in HITL_BLOCKING_TOOLS


# ── The text limits of a question card (owner report, 2026-10-13) ────────────
#
# The card cut the question at 200 characters, in the middle of a word and
# with no mark: "…should be in the same plac". The member could not tell
# that text was missing. Now a long text is cut at a word, with an ellipsis,
# and the question may run to 1000 characters, so a cut is rare and never
# silent. The executor's bridge (``orchestrator.executor``) cuts the header
# and the question with the same function. It passes the options on as the
# model wrote them, uncut, so no option loses a word there either.
# Fence: ``tests/unit/test_ask_questions_text.py``.

#: The longest header (a short label) the card keeps.
QUESTION_HEADER_MAX = 50
#: The longest question text the card keeps.
QUESTION_TEXT_MAX = 1000
#: The longest option label the card keeps.
OPTION_LABEL_MAX = 100
#: The longest option description the card keeps.
OPTION_DESCRIPTION_MAX = 200
#: The marks a cut text drops at its end, before the ellipsis: a space,
#: a comma and the like, and the en and em dashes (by code, not as glyphs).
_CUT_MARKS = " ,;:.-" + chr(0x2013) + chr(0x2014)
#: The mark at the end of a cut text.
ELLIPSIS = "…"


#: The shape of the id of a CRM question on a card (``crm_tools``). WS-53
#: CRM-Q33: ``rule:<token>`` is the confirm of a held business rule.
_CRM_QUESTION = _re.compile(
    r"^(revenue|purpose:[A-Za-z][A-Za-z0-9_]{0,99}"
    r"|key:[A-Za-z][A-Za-z0-9_]{0,99}:(amount|date|status|parent)"
    r"|rule:[0-9a-f]{16}"
    # WS-53 §18.16 part 4: the question of a term.
    r"|term:[A-Za-z][A-Za-z0-9_]{0,99}:[a-z0-9-]{1,40})$"
)
#: The shape of the key of an option of a CRM question card.
_CARD_KEY = _re.compile(r"^[@A-Za-z0-9_]{1,100}$")


def crm_card_tag(question: Any) -> str | None:
    """The id of the CRM question that a card asks, or None (WS-53
    CRM-Q32-8). Only a well-formed id passes, so no other text rides along."""
    raw = question.get("crm_question") if isinstance(question, dict) else None
    return raw if isinstance(raw, str) and _CRM_QUESTION.match(raw) else None


def card_option_key(option: Any) -> str | None:
    """The key of an option of a CRM question card, or None."""
    raw = option.get("key") if isinstance(option, dict) else None
    return raw if isinstance(raw, str) and _CARD_KEY.match(raw) else None


def clip_words(text: str, limit: int) -> str:
    """*text*, stripped, and cut at a word to at most *limit* characters.

    A text that fits comes back whole. A longer text is cut at the last
    space inside the limit, and ends with an ellipsis, so the member sees
    that text is missing. A text with no space inside the limit (one very
    long token) is cut at the limit, with the ellipsis. The result is never
    longer than *limit*.
    """
    t = str(text or "").strip()
    if len(t) <= limit:
        return t
    room = max(limit - len(ELLIPSIS), 0)
    head = t[:room]
    cut = head.rstrip()
    # The limit fell inside a word: go back to the space before it. Do so
    # only when that keeps most of the text, because a space near the start
    # would throw away almost all of it.
    inside_word = not t[room].isspace() and not head[-1:].isspace()
    space = cut.rfind(" ")
    if inside_word and space >= room // 2:
        cut = cut[:space]
    cut = cut.rstrip(_CUT_MARKS)
    return f"{cut}{ELLIPSIS}"


def _record_crm_pick(cleaned: list[dict], result: Any) -> None:
    """WS-53 CRM-Q33 fix round 1 (P0): hand the member's answer of a CRM
    question card to ``crm_tools.record_card_answer``. The answer is the
    gateway's, from the member's click, never the model's. Any fault records
    nothing, so a pick then saves nothing."""
    if not any(crm_card_tag(q) for q in cleaned):
        return
    # ASK-1: typed words close a CRM card with no pick. They never save a rule.
    if question_closed_by_message(result):
        return
    # An empty answer is no pick. A decline ("Not now") goes on, so a
    # CRM card that offers the default can keep it (record_card_answer).
    if not is_declined(result) and not str(
            (result or {}).get("answer", "") if isinstance(result, dict) else "").strip():
        return
    try:
        from acb_skills.crm_tools import record_card_answer

        record_card_answer(cleaned, result)
    except Exception:  # noqa: BLE001 - a pick that is not recorded saves nothing
        return


# ── "Not now": the member declines a card (owner request, 2026-10-18) ────────
#
# The owner wrote: "if I don't want to answer a question for some reason, I
# should be allowed to turn off the card. The agent should take it as input
# that the user does not want to answer the question at the moment and might
# want to do something else later on."
#
# **The envelope.** The chat posts ``POST /agent/respond-input`` with
# ``{"declined": true, "answer": ""}``. The gateway refuses a decline that
# carries an answer, and a ``declined`` that is not a JSON boolean. The
# parked Future resolves with ``{"answer": "", "declined": True}``, and the
# run RESUMES: a decline is an answer, never a cancel. :func:`is_declined` is
# the one reader of it on the run side.
#
# **What the model reads.** :func:`declined_text`, in plain words. It names
# a default only where the question STATES one (:func:`question_defaults`):
# the "Use the default" option of a CRM card, or the card's own ``default``
# field. A recommended option is NOT a default (review of #1152). A decline
# must never become an answer: "Archive the 8 done tasks?", Yes recommended,
# Not now, must not lead to an archive. So a question with no stated default
# tells the model not to act on it, or on anything that depends on it. A CRM
# question card also gets the line that sends its ``@default``, which holds
# the question for the member for 24 hours (``crm_tools``), so the chat does
# not ask it again the next day either.
# Fence: ``tests/unit/test_question_decline.py``.

#: The key of the decline, in the respond-input body and in the result of a
#: parked Future.
DECLINED_KEY = "declined"

#: The key of the option of a CRM card that keeps the default
#: (``crm_tools.DEFAULT_KEY``). A test holds the two equal.
CRM_DEFAULT_KEY = "@default"


def _answer_came(cleaned: list[dict], result: Any) -> None:
    """The member answered a question card: the pick of a CRM card goes on record, and the run holds words
    of the member now (``assistant_profile.only_a_click``, task 6012)."""
    _record_crm_pick(cleaned, result)
    if not is_declined(result):
        from acb_common.assistant_profile import note_member_answer

        note_member_answer()


def is_declined(result: Any) -> bool:
    """True when a parked Future's *result* is the member's "Not now"."""
    return isinstance(result, dict) and result.get(DECLINED_KEY) is True


def _sentence(text: str) -> str:
    t = " ".join(str(text or "").split()).rstrip(" .")
    return f"{t}." if t else ""


def card_default(q: Any) -> str | None:
    """The ``default`` a model set on a question, cut for the card, or None.

    The ONE reader of the key for a card, so the tool's own paths (A and C)
    and the executor's bridge (B1) draw the same words, and the member SEES
    each default that a decline may name (review of #1152): the card draws
    "If you skip: <default>" under the question.
    """
    said = q.get("default") if isinstance(q, dict) else None
    if not isinstance(said, str) or not said.strip():
        return None
    return clip_words(said, OPTION_DESCRIPTION_MAX)


def stated_default(q: Any) -> str:
    """The default a question STATES, or ``""`` when it states none.

    Two sources only: the "Use the default" option of a CRM card, in the
    words of its description ("Billed, until a CRM admin answers"), and the
    question's own ``default`` field. A recommended option is never a
    default: a decline must never become an answer (review of #1152).
    """
    if not isinstance(q, dict):
        return ""
    options = [o for o in q.get("options") or [] if isinstance(o, dict)]
    kept = next((o for o in options if o.get("key") == CRM_DEFAULT_KEY), None)
    if kept is not None:
        return str(kept.get("description") or kept.get("label") or "").strip()
    # The same words the card draws ("If you skip: ..."), never more.
    return card_default(q) or ""


def question_defaults(questions: Any) -> list[tuple[str, str]]:
    """``(header, default)`` of each question of a card that STATES a
    default (:func:`stated_default`). A question with none is left out."""
    out: list[tuple[str, str]] = []
    for q in questions if isinstance(questions, list) else []:
        said = stated_default(q)
        if said:
            out.append((str(q.get("header") or "").strip(), said))
    return out


def _crm_questions_with_default(questions: Any) -> list[str]:
    """The ids of the CRM questions of a card that offer ``@default``."""
    out: list[str] = []
    for q in questions if isinstance(questions, list) else []:
        qid = crm_card_tag(q)
        if qid and any(isinstance(o, dict) and o.get("key") == CRM_DEFAULT_KEY
                       for o in q.get("options") or []):
            out.append(qid)
    return out


def declined_text(questions: Any = None, *, what: str = "question") -> str:
    """What the model reads when the member pressed "Not now" on a card.

    *questions* are the card's cleaned questions, so the text can name each
    default. *what* names the card: ``question`` or ``form``.
    """
    lines = [
        f"The member chose not to answer this {what} now.",
        "Do not ask it again in this reply.",
    ]
    qs = [q for q in questions if isinstance(q, dict)] if isinstance(questions, list) else []
    found = question_defaults(qs)
    # A question with no stated default, or a card with no questions to read
    # (an ask_user prompt, a form): the member set it aside, so nothing that
    # needs its answer may happen. Never a guess, never the recommended one.
    open_left = not qs or len(found) < len(qs)
    if len(qs) == 1 and found:
        lines.append("Continue with what you can do without the answer.")
        lines.append(_sentence(f"Use the default that the question states: {found[0][1]}"))
    elif found:
        lines.extend(
            _sentence(f'For "{h or "the question"}", use the default that it states: {d}')
            for h, d in found
        )
    if open_left:
        which = f"this {what}" if not found else "a question with no stated default"
        lines.append(f"Do not act on {which}, or on anything that depends on it.")
        lines.append("Do only the work that does not depend on it, or stop and let the member lead.")
    for qid in _crm_questions_with_default(qs):
        lines.append(
            f'Send the default for the member: crm_answer_question(question_id="{qid}", '
            f'choice="{CRM_DEFAULT_KEY}"). Then {product_name()} does not ask it again for 24 hours.'
        )
    if found:
        lines.append("Tell the member in one line what you assumed.")
    if open_left:
        lines.append("Tell the member in one line what you did not do.")
    lines.append("The member can come back to it later.")
    return " ".join(lines)


def answer_text(result: Any, questions: Any = None) -> str:
    """The tool result of a question card, from its parked Future's result.

    The one place the three blocking paths of :func:`ask_questions` phrase
    an answer, so a decline reads the same on each of them.
    """
    if is_declined(result):
        return declined_text(questions)
    if question_closed_by_message(result):
        return closed_question_text(result)
    answer = str((result or {}).get("answer", "") or "").strip() if isinstance(result, dict) else ""
    if not answer:
        return "User provided an empty response."
    return f"User response: {answer}"


# ── ASK-1: words typed while a question card waits (task 5887) ───────────────
#
# Owner report, 2026-12-10. A card asked which address to use, with four
# options. The owner typed the answer in the message box. The chat sent the
# words as a steer, and a steer is read only at the next tool result. The
# question card was that tool, so the run never read the words, and only
# "Not now" moved it on.
#
# **The rule.** Words that a member types while a question card waits never
# sit unread. They answer the card (the chat sends them as the answer), or a
# NEW steer closes the card here, on the server. The tool then returns
# :data:`QUESTION_CLOSED_TEXT`, and the steer reaches the model as a user turn
# of its next call (``orchestrator.steer.SteerTurns``), with its typed mark,
# its paste frame and its files. The server holds the rule, so a second tab,
# a message with files, the phone and an old client all get it.
#
# **Each blocking question.** :func:`ask_questions` (its three waits),
# ``ask_user`` (``executor._make_user_input_handler``) and a generative-UI
# card with a request id (``write_artifact``) call :func:`watch_question`.
# An approval card never does: typed words never approve anything. That card
# keeps ``close_on_steer`` of :func:`request_confirmation`.
#
# **Picks made so far.** A card of several questions can hold picks when the
# member writes. The chat sends them with the steer (``cardPicks`` of the chat route, ``card_picks`` of the run
# body). The gateway keeps them only when the sender is the run's member, and
# the steer carries them (``steer.guidance_picks``). The tool result then
# holds them, so the model asks again only for what is missing.
#
# **The event.** :data:`QUESTION_RESOLVED` closes a question card in each open
# tab and on a replay, as ``confirmation_resolved`` closes an approval card.
# Fences: ``tests/unit/test_question_closes_on_steer.py``,
# ``tests/unit/test_pending_ask_store.py`` (R8).

#: The event that closes a question card in each tab. ``answer`` is one of
#: :data:`QUESTION_OUTCOMES`.
QUESTION_RESOLVED = "question_resolved"
#: The member answered on the card (here or in another tab).
QUESTION_ANSWERED = "ANSWERED"
#: The member chose "Not now".
QUESTION_DECLINED = "DECLINED"
#: The member wrote in the chat, and the words closed the card.
QUESTION_CLOSED_BY_MESSAGE = "CLOSED_BY_MESSAGE"
QUESTION_OUTCOMES: frozenset[str] = frozenset({
    QUESTION_ANSWERED, QUESTION_DECLINED, QUESTION_CLOSED_BY_MESSAGE,
    "TIMEOUT", "CANCELLED",
})

#: What the model reads when the member's chat message closed a question.
QUESTION_CLOSED_TEXT = (
    "The member answered in the chat. Their words are the next message.")

#: What an ``ask_user`` card adds: the Copilot SDK run reads no steer inside
#: the run, so the words arrive only in the next turn.
END_TURN_TEXT = "Do not guess the answer. End your turn now."

#: The key of a Future result that a steer closed.
QUESTION_CLOSED_KEY = "closed_by_message"


def question_closed_by_message(result: Any) -> bool:
    """True when a steer closed the question card (:func:`watch_question`)."""
    return isinstance(result, dict) and result.get(QUESTION_CLOSED_KEY) is True


def closed_question_text(result: Any) -> str:
    """The tool result of a question that the member's message closed.

    With picks that the member made before writing, the text holds them, so
    the model asks again only for what is still missing."""
    picks = ""
    if isinstance(result, dict):
        picks = " ".join(str(result.get("picks") or "").split())[:QUESTION_TEXT_MAX * 4]
    if not picks:
        return QUESTION_CLOSED_TEXT
    return (f"{QUESTION_CLOSED_TEXT} Before they wrote, they picked on the card: "
            f"{picks} Ask again only for what is still missing.")


def question_outcome(result: Any) -> str:
    """The :data:`QUESTION_RESOLVED` answer of a settled question wait."""
    if question_closed_by_message(result):
        return QUESTION_CLOSED_BY_MESSAGE
    if is_declined(result):
        return QUESTION_DECLINED
    return QUESTION_ANSWERED


def question_resolved_event(request_id: str, outcome: str) -> dict[str, Any]:
    """The CUSTOM event that closes the question card *request_id*."""
    return {
        "type": "CUSTOM",
        "name": QUESTION_RESOLVED,
        "value": {"request_id": request_id,
                  "answer": outcome if outcome in QUESTION_OUTCOMES else QUESTION_ANSWERED},
    }


def question_baseline(thread_id: str | None = None) -> tuple[str, frozenset[int]] | None:
    """The thread and its waiting steer notes, or None with no steer seam.

    Read it BEFORE the card can reach the member, so a fast message is never
    in it. A note in it waited before the card, and the model reads it at its
    next call, so it never closes this card."""
    tid = thread_id or ""
    if not tid:
        try:
            from orchestrator.executor import resolve_relay_thread_id  # noqa: PLC0415
            tid = resolve_relay_thread_id() or ""
        except Exception:  # noqa: BLE001 - no orchestrator: nothing can steer
            return None
    marks = _steer_marks(tid)
    return None if marks is None else (tid, marks)


def _steer_picks(thread_id: str) -> dict[int, dict[str, str]]:
    """The card picks that rode each waiting steer note, by its mark."""
    try:
        from orchestrator.steer import guidance_picks  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - no orchestrator: no picks
        return {}
    return guidance_picks(thread_id)


def _steer_authors(thread_id: str) -> dict[int, str]:
    """The author of each waiting steer note, by its mark."""
    try:
        from orchestrator.steer import guidance_authors  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - no orchestrator: no authors
        return {}
    return guidance_authors(thread_id)


async def _asked_member(thread_id: str) -> str:
    """The member that the run asks: the run's own actor, from the server's
    run record (``stream_relay.get_run_actor``). "" when it is unknown."""
    try:
        from orchestrator.executor import _RUN_ORG  # noqa: PLC0415
        from orchestrator.stream_relay import get_run_actor  # noqa: PLC0415

        actor = await get_run_actor(thread_id, organization_id=_RUN_ORG.get(thread_id))
    except Exception:  # noqa: BLE001 - unknown: each steer closes the card
        return ""
    return str(actor or "").strip().lower()


async def _close_question_on_steer(fut: Any, thread_id: str, before: frozenset[int],
                                   request_id: str) -> None:
    """Close the question *fut* when a NEW steer for *thread_id* arrives.

    A question closes on each new steer of the member it asks, unlike an
    approval card, which closes only on a steer that is about it
    (:func:`_close_on_new_steer`): a question that the member wrote past is
    answered in those words, and no words may wait behind it. In a room, a
    steer of another member never answers the card: it goes into *before*,
    and the model reads it at its next call. With no known actor, each steer
    closes the card. The check and the set run with no await between them, on
    the run's loop, so an answer that arrives at the same time wins or loses
    whole: the card is never answered twice."""
    import asyncio as _asyncio

    asked = await _asked_member(thread_id)
    while not fut.done():
        await _asyncio.sleep(_STEER_POLL_S)
        new = (_steer_marks(thread_id) or frozenset()) - before
        if not new or fut.done():
            continue
        if asked:
            authors = _steer_authors(thread_id)
            others = frozenset(m for m in new if authors.get(m, "") != asked)
            before = before | others
            new = new - others
            if not new:
                continue
        picks = ""
        for mark, sent in sorted(_steer_picks(thread_id).items()):
            if mark in new and sent.get("request_id") == request_id:
                picks = str(sent.get("answer") or "")
        result: dict[str, Any] = {
            "answer": "", "wasFreeform": True, QUESTION_CLOSED_KEY: True,
        }
        if picks:
            result["picks"] = picks
        fut.set_result(result)
        return


def watch_question(fut: Any, baseline: tuple[str, frozenset[int]] | None,
                   request_id: str) -> Any:
    """Start the watch that closes the question *fut* on a new steer.

    Returns the task, which the caller cancels when the wait ends, or None
    with no steer seam. Never raises."""
    if baseline is None or not request_id:
        return None
    try:
        import asyncio as _asyncio

        return _asyncio.ensure_future(
            _close_question_on_steer(fut, baseline[0], baseline[1], request_id))
    except Exception:  # noqa: BLE001 - a card is never lost to the watch
        return None


def stop_question_watch(watch: Any) -> None:
    """Cancel a watch of :func:`watch_question`. Never raises."""
    if watch is not None:
        with __import__("contextlib").suppress(Exception):
            watch.cancel()


def question_was_parked(request_id: str) -> bool:
    """True when the run parked on *request_id*: its card stays open."""
    return _was_parked(request_id)


def _crm_follow_up(cleaned: list[dict]) -> tuple[float | None, list[dict]]:
    """The early park of a CRM follow-up card, and the events of the note
    that the answer left out (WS-53 §18.16 part 2). ``(None, [])`` for each
    other card. Never raises: a card is never lost to a CRM fault."""
    try:
        from acb_skills.crm_tools import follow_up_park_after, missing_note_events

        park = follow_up_park_after(cleaned)
        return (park, missing_note_events()) if park is not None else (None, [])
    except Exception:  # noqa: BLE001
        return None, []


_QUESTIONS_SHAPE_HINT = (
    'Pass a JSON string like \'{"questions":[{"header":"Confirm",'
    '"question":"Proceed?"}]}\'. A JSON array of question objects also works.'
)
# Task 6156: production sent the object as a JSON string with its last "}"
# left out, 4 times. The text names the shape and the next step on one line.
_QUESTIONS_SHAPE_ERROR = (
    "Error: questions is not valid JSON of the expected shape. Check that each { and [ "
    "has its closing } and ]. " + _QUESTIONS_SHAPE_HINT)


def _member_waits() -> None:
    """Tell the line of a slow tool (HRD-6) that this call now waits for the
    member on a card (``progress_notice.member_wait``). Never raises."""
    try:
        from acb_skills.progress_notice import member_wait
    except Exception:  # pragma: no cover — ships with the package
        return
    member_wait()


async def _wait_question(fut: Any, request_id: str,
                         baseline: tuple[str, frozenset[int]] | None,
                         publish: Any, **wait_kw: Any) -> dict | None:
    """Wait on a question card, and close it in each tab when the wait ends.

    The one wait of the three paths of :func:`ask_questions` (ASK-1). A new
    steer closes the card (:func:`watch_question`). Returns the Future's
    result, or None on a timeout. A park raises ``CancelledError`` as before,
    and its card stays open (WS-51 S2), so no event goes."""
    import asyncio as _asyncio
    import contextlib as _contextlib

    from orchestrator.executor import wait_user_future  # noqa: PLC0415

    watch = watch_question(fut, baseline, request_id)
    outcome = "CANCELLED"
    try:
        result = await wait_user_future(fut, 3600, **wait_kw)
        outcome = question_outcome(result)
        return result
    except _asyncio.TimeoutError:
        outcome = "TIMEOUT"
        return None
    finally:
        stop_question_watch(watch)
        with _contextlib.suppress(Exception):
            if not question_was_parked(request_id):
                await publish(question_resolved_event(request_id, outcome))


async def ask_questions(questions: str) -> str:
    """Ask the user one or more clarifying questions before proceeding.

    The chat shows each question as a card. The user picks options, types an
    answer, or both, and the answers arrive as the next chat message.

    Use it when a request has more than one meaning, lacks a required value,
    needs a choice from known options, or has a security, cost or
    irreversible effect. Do NOT use it for a simple yes/no (use your best
    judgment), or for what a web search or a tool call can answer.

    **After calling this tool, STOP and wait** for the next message.

    Args:
        questions: JSON string. ``header`` and ``question`` are required;
            ``options`` is optional (each needs ``label``);
            the member can always type an answer, and their words
            answer the card. Every question needs an answer. Set
            ``"required": false`` on one the user may skip. Set
            ``"default"`` only to what you use with no answer. Shape:
            {
              "questions": [
                {
                  "header": "Short label (max 50 chars)",
                  "question": "The full question text (aim for 200 chars)",
                  "multiSelect": false,
                  "options": [
                    {"label": "Option A", "description": "What this means",
                     "recommended": true},
                    {"label": "Option B"}
                  ]
                }
              ]
            }

    Returns:
        The member's answer. When the member wrote in the chat instead, the
        result says so, and their words are the next message.
    """
    if cards_refused():
        # WS-47 WAC-3: no card channel. Answer at once, push and park nothing.
        return NO_CARD_QUESTIONS
    # Task 1533: a model sends three shapes. A JSON string of an object with a
    # 'questions' key (the documented one), a JSON string of the list itself,
    # and a list or object that is already parsed. All three are accepted.
    # MAF reads the parameter as `questions: str`. Task 6156: with
    # TOOL_ARG_SHAPES on, a native list or object of the model becomes its JSON
    # string before the check of MAF (`pack_tool_guard.STRING_PARAMS`), so this
    # body reads it as the documented shape. The parsed branch serves a direct
    # Python caller. Fence: tests/unit/test_ask_questions_shapes.py.
    data: Any = questions
    if isinstance(questions, (str, bytes)):
        try:
            data = _json.loads(questions)
        except (_json.JSONDecodeError, TypeError, UnicodeDecodeError):
            return _QUESTIONS_SHAPE_ERROR
    if isinstance(data, list):
        qs = data
    elif isinstance(data, dict):
        qs = data.get("questions", [])
    else:
        return _QUESTIONS_SHAPE_ERROR
    if isinstance(qs, str):  # a doubly encoded list
        try:
            qs = _json.loads(qs)
        except (_json.JSONDecodeError, TypeError):
            return _QUESTIONS_SHAPE_ERROR
    if not isinstance(qs, list) or len(qs) == 0:
        return "Error: 'questions' must be a non-empty array. " + _QUESTIONS_SHAPE_HINT

    cleaned: list[dict] = []
    for i, q in enumerate(qs):
        if not isinstance(q, dict):
            return f"Error: question {i} is not an object"
        header = clip_words(str(q.get("header", f"Question {i + 1}")), QUESTION_HEADER_MAX)
        question = clip_words(str(q.get("question", "")), QUESTION_TEXT_MAX)
        if not question:
            return f"Error: question {i} has no question text"

        opts_raw = q.get("options", [])
        options: list[dict] = []
        if isinstance(opts_raw, list):
            for o in opts_raw:
                if isinstance(o, dict) and o.get("label"):
                    option = {
                        "label": clip_words(str(o["label"]), OPTION_LABEL_MAX),
                        "description": clip_words(str(o.get("description", "")), OPTION_DESCRIPTION_MAX) or None,
                        "recommended": bool(o.get("recommended", False)),
                    }
                    # WS-53 CRM-Q32-8: the key of an option of a CRM
                    # question card. Only when the card names its question.
                    if crm_card_tag(q) and card_option_key(o):
                        option["key"] = card_option_key(o)
                    options.append(option)

        has_options = len(options) > 0
        entry = {
            "header": header,
            "question": question,
            "multiSelect": bool(q.get("multiSelect", False)),
            # ASK-1 (task 5887): every question card takes typed text, so
            # the model cannot turn the box off. Only a CRM question card
            # keeps the model's choice: its pick saves a CRM rule.
            "allowFreeformInput": bool(q.get(
                "allowFreeformInput", not has_options,
            )) if crm_card_tag(q) else True,
            "options": options if has_options else None,
        }
        # A question the member may skip never blocks the card's Submit
        # (owner report, 2026-10-17). The key goes only when it is False,
        # so every other card is exactly as before.
        if q.get("required") is False:
            entry["required"] = False
        # The default the question states, if any: what a "Not now" may use
        # (``stated_default``). The card draws it, so the member sees it. The
        # key goes only when the model set it.
        if card_default(q):
            entry["default"] = card_default(q)
        # WS-53 CRM-Q32-8: a CRM question card keeps the id of its question,
        # so a late answer of the member can be tied to it (the gateway).
        if crm_card_tag(q):
            entry["crm_question"] = crm_card_tag(q)
        cleaned.append(entry)

    # HRD-6: a card is the sign of a wait for the member. A tool call that
    # asks here gets no "Please wait" line, and a line that shows goes.
    _member_waits()

    # ── Emit elicitation event ──────────────────────────────────────────
    # Two paths, unified on the same _pending_user_input mechanism as the
    # Copilot SDK's native ask_user tool:
    #
    # Path A — MAF Tier 2 (blocking):  When _active_run_queue is set we
    #   are running inside the executor's instrumented batch path.  We
    #   create a Future, park on it, and return the user's answer directly
    #   as the tool result.  The agent truly blocks — same reliability as
    #   the Copilot SDK's native ask_user.  The frontend POSTs to
    #   /api/agent/respond-input to resolve the Future.
    #
    # Path B — Copilot SDK / standalone (non-blocking):  The elicitation
    #   card renders and the answer arrives as the next chat message.
    #   The agent must self-regulate (stop after the tool call).
    try:
        from orchestrator.executor import (  # noqa: PLC0415
            _active_run_queue,
            _pending_user_input,
        )
        queue = _active_run_queue.get(None)
    except Exception:  # noqa: BLE001
        queue = None

    # WS-53 §18.16 part 2: the follow-up card of a CRM answer comes AFTER
    # the answer, so it never holds the run. The wait parks the run at once,
    # and the member's later pick takes the late path of CRM-Q32-8.
    _park_after, _notes = _crm_follow_up(cleaned)

    if queue is not None:
        # ── Path A: blocking Future (MAF Tier 2) ─────────────────────
        import asyncio as _asyncio
        import uuid as _uuid

        _request_id = _uuid.uuid4().hex
        _loop = _asyncio.get_running_loop()
        _fut: "_asyncio.Future[dict[str, object]]" = _loop.create_future()
        _pending_user_input[_request_id] = _fut

        for _note in _notes:
            # The note of the answer goes before the card, because a parked
            # run never reaches the add before RUN_FINISHED.
            await queue.put(_note)
        # ASK-1: read the steers BEFORE the card can reach the member.
        _baseline = question_baseline()
        await queue.put({
            "type": "CUSTOM",
            "name": "elicitation_requested",
            "value": {"questions": cleaned, "request_id": _request_id},
        })

        async def _publish_a(event: dict) -> None:
            await queue.put(event)

        _result = await _wait_question(
            _fut, _request_id, _baseline, _publish_a, park_after=_park_after)
        if _result is None:
            _pending_user_input.pop(_request_id, None)
            return "User did not respond in time."

        _answer_came(cleaned, _result)
        return answer_text(_result, cleaned)

    # ── Path B: Copilot SDK / standalone ──────────────────────────────
    # Two sub-paths:
    #
    # B1 — Executor-bridged blocking (preferred):  When the executor
    #   detected this ask_questions call and pre-created a Future in
    #   _pending_user_input (signalled via _active_elicitation_request_id
    #   ContextVar), we block on that Future.  The user's answer resolves
    #   the Future; we return the answer as the tool result; the LLM
    #   continues and produces text.  This prevents the "chat dies without
    #   output" bug that occurred when Path B returned immediately.
    #
    # B2 — Legacy non-blocking (fallback):  When no Future was pre-created
    #   (standalone use or executor bridge unavailable), emit the CUSTOM
    #   event (if queue available) and return immediately.  The answer
    #   arrives as the next chat message.
    try:
        from orchestrator.executor import (  # noqa: PLC0415
            _active_elicitation_request_id,
            _pending_user_input,
        )
        _req_id = _active_elicitation_request_id.get(None)
        # ── Briefly poll for the executor bridge ──────────────────
        # The executor may set this ContextVar concurrently with tool
        # execution. When it IS visible (native-MAF, and Copilot when the
        # context happens to carry over) B1 is the preferred path — its Future is
        # keyed to the tool_call_id for correct cleanup. But on the Copilot SDK
        # the tool runs in a thread-hopped context that usually RESETS this
        # ContextVar, so it stays None; a short poll then falls through to the
        # thread-hop-safe Path C below (resolve_relay_thread_id) rather than
        # stalling. 0.5s is ample — if it's going to appear it appears at once.
        if _req_id is None:
            import asyncio as _asyncio
            _deadline = _asyncio.get_running_loop().time() + 0.5
            while _req_id is None:
                await _asyncio.sleep(0.05)
                _req_id = _active_elicitation_request_id.get(None)
                if _asyncio.get_running_loop().time() >= _deadline:
                    break
        if _req_id:
            _fut = _pending_user_input.get(_req_id)
            if _fut is not None:
                # ── B1: blocking bridge ──────────────────────────
                # ASK-1: the executor drew this card from the call, so the
                # baseline is read now. A steer of the first poll of the
                # bridge can be in it: the model reads that note at its next
                # call, after the card closes.
                _baseline_b = question_baseline()

                async def _publish_b(event: dict) -> None:
                    from orchestrator.executor import (  # noqa: PLC0415
                        _push_sse_to_stream as _push_b,
                    )
                    if _baseline_b is not None:
                        await _push_b(_baseline_b[0], f"data: {_json.dumps(event)}\n\n")

                _result = await _wait_question(
                    _fut, _req_id, _baseline_b, _publish_b, park_after=_park_after)
                if _result is None:
                    return "User did not respond in time."
                _answer_came(cleaned, _result)
                return answer_text(_result, cleaned)
    except Exception:  # noqa: BLE001
        pass

    # ── Path C: self-contained blocking (universal fallback) ──────────
    # Works when neither _active_run_queue (Tier 2) nor
    # _active_elicitation_request_id (Tier 1.5) is set — covers
    # Tier 1 MAF AG-UI streaming and standalone calls.  Pushes the
    # elicitation event directly to the Redis relay and blocks on
    # a self-created Future until the user answers.
    try:
        from orchestrator.executor import (  # noqa: PLC0415
            _pending_user_input,
            _push_sse_to_stream,
            resolve_relay_thread_id,
        )
        # resolve_relay_thread_id survives the Copilot SDK thread hop (the raw
        # _stream_relay_thread_id ContextVar does NOT) — so this blocking path now
        # engages for BOTH Copilot-SDK and native-MAF agents.
        _tid = resolve_relay_thread_id()
        if _tid:
            import asyncio as _asyncio
            import uuid as _uuid

            _request_id = _uuid.uuid4().hex
            _loop = _asyncio.get_running_loop()
            _fut: "_asyncio.Future[dict[str, object]]" = (
                _loop.create_future())
            _pending_user_input[_request_id] = _fut

            _payload = _json.dumps({
                "type": "CUSTOM",
                "name": "elicitation_requested",
                "value": {
                    "questions": cleaned,
                    "request_id": _request_id,
                },
            })
            _line = f"data: {_payload}\n\n"
            for _note in _notes:
                await _push_sse_to_stream(_tid, f"data: {_json.dumps(_note)}\n\n")
            # ASK-1: read the steers BEFORE the card can reach the member.
            _baseline_c = question_baseline(_tid)
            await _push_sse_to_stream(_tid, _line)

            async def _publish_c(event: dict) -> None:
                await _push_sse_to_stream(_tid, f"data: {_json.dumps(event)}\n\n")

            try:
                _result = await _wait_question(
                    _fut, _request_id, _baseline_c, _publish_c,
                    thread_id=_tid, park_after=_park_after)
            finally:
                _pending_user_input.pop(_request_id, None)
            if _result is None:
                return "User did not respond in time."

            _answer_came(cleaned, _result)
            return answer_text(_result, cleaned)
    except Exception:  # noqa: BLE001
        pass

    # ── B2: legacy non-blocking (last resort) ─────────────────────────
    try:
        from orchestrator.executor import _active_run_queue  # noqa: PLC0415
        queue_b = _active_run_queue.get(None)
        if queue_b is not None:
            await queue_b.put({
                "type": "CUSTOM",
                "name": "elicitation_requested",
                "value": {"questions": cleaned},
            })
    except Exception:  # noqa: BLE001
        pass

    return (
        "Questions displayed to the user. "
        "Waiting for response — do NOT continue until you receive "
        "the user's answers in the next message."
    )


#: The event that closes a confirmation card. ``answer`` is one of
#: :data:`CONFIRMATION_ANSWERS`. The client drops the card whose
#: ``request_id`` it names, live and on a replay. Fence:
#: ``tests/unit/test_genui_hitl.py`` (the ``confirmation_resolved`` tests).
CONFIRMATION_RESOLVED = "confirmation_resolved"
CONFIRMATION_ANSWERS: frozenset[str] = frozenset(
    {"APPROVE", "REJECT", "TIMEOUT", "CANCELLED"}
)

#: The event that gives the receipt of an approved card its Undo
#: (one_assistant_context.md §9.4 WT-6a). The value names the card's
#: ``request_id``, the kind and the id of the row, and the row's version after
#: the write. The browser then calls the unarchive route itself, under the
#: member's own session, with that version as ``If-Match``. The event carries
#: no token. ``workbench/control_plane/src/lib/archiveUndo.ts`` reads it.
CONFIRMATION_UNDO = "confirmation_undo"
#: The kinds of row that a receipt can restore, each with its unarchive route.
UNDO_KINDS: frozenset[str] = frozenset({"task", "project"})
#: EM-5: a saved plan of Projects. Its undo is ``POST /projects/plan/undo``
#: with the plan id, and that route checks the later changes, so it has no version.
UNDO_PLAN = "plan"
_UUID_RE = _re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def undo_value(kind: str, row_id: str, version: str | None) -> dict[str, Any] | None:
    """The value of a :data:`CONFIRMATION_UNDO` event, or None.

    *kind* is one of :data:`UNDO_KINDS`, *row_id* a UUID and *version* the
    row's ``updated_at`` with a UTC offset. The Undo sends that version as
    ``If-Match``, so a missing one gives None too. Any other value gives None,
    so no line offers an Undo that cannot work."""
    rid = str(row_id or "").strip().lower()
    if kind == UNDO_PLAN:
        return {"kind": kind, "id": rid} if _UUID_RE.fullmatch(rid) else None
    if kind not in UNDO_KINDS or not _UUID_RE.fullmatch(rid):
        return None
    stamp = str(version or "").strip()
    if not _re.fullmatch(r"\d{4}-\d{2}-\d{2}T[0-9:.]+(Z|[+-]\d{2}:?\d{2})", stamp):
        return None
    return {"kind": kind, "id": rid, "version": stamp}


def approved_card() -> Any:
    """The card that the member just approved, as an opaque value, or None.

    For a tool that shows a second card before its write ends (EM-5): it keeps
    the first card and gives it to :func:`publish_card_undo`. Read it right
    after the approve, because each new card replaces it."""
    return _APPROVED_CARD.get()


async def publish_card_undo(
    kind: str, row_id: str, version: str | None, *, card: Any = None,
) -> bool:
    """Offer Undo on the receipt of the card that the member just approved.

    WT-6a. A tool calls it after the write that its card approved. It sends
    one :data:`CONFIRMATION_UNDO` event on the channel that carried the card,
    keyed by that card's ``request_id``. The tool names no card: the id comes
    from :data:`_APPROVED_CARD`. True when the event went out. A frame with no
    approved card, a value that :func:`undo_value` refuses, or a fault gives
    False, and the receipt then offers no Undo. It never raises.

    *card* is an earlier value of :func:`approved_card`, for a write that two
    cards approved. The Undo then goes on the receipt of that card."""
    card = card or _APPROVED_CARD.get()
    # One card gives one Undo. A second call names no card.
    _APPROVED_CARD.set(None)
    value = undo_value(kind, row_id, version)
    if card is None or value is None:
        return False
    request_id, publish = card
    try:
        await publish({"type": "CUSTOM", "name": CONFIRMATION_UNDO,
                       "value": {"request_id": request_id, **value}})
    except Exception:  # the receipt then offers no Undo
        return False
    return True


#: The event that gives the receipt of a held sandbox card the result of each
#: row (SBX-3b, ``agent_sandbox.md`` §12.5 decision 8). The value names the
#: card's ``request_id`` and, for each row, its id, its HTTP status and its
#: door code. It carries no body. ``src/lib/confirmationQueue.ts`` holds the
#: same name (``CONFIRMATION_ROW_RESULTS``). Fence:
#: ``tests/unit/test_confirmation_rows.py::test_row_results_carry_no_body``.
CONFIRMATION_ROW_RESULTS = "confirmation_row_results"
#: The id of a row of a held sandbox card (``gateway/sandbox_batch.py``).
_RESULT_ROW_ID = _re.compile(r"row-[0-9]{1,2}")
#: A door code of a row result.
_RESULT_CODE = _re.compile(r"sandbox_[a-z_]{1,48}")


def row_results_value(request_id: str, rows: Any) -> dict[str, Any] | None:
    """The value of a :data:`CONFIRMATION_ROW_RESULTS` event, or None.

    *request_id* is the card id (32 lower-case hex digits). *rows* is a list
    of ``{id, status, code?}``. Only those three keys go on, so no body, no
    path and no text of a route reach the stream. A bad value gives None."""
    rid = str(request_id or "")
    if not _re.fullmatch(r"[0-9a-f]{32}", rid):
        return None
    if not isinstance(rows, list) or not rows or len(rows) > MAX_CARD_ROWS:
        return None
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        row_id, status, code = row.get("id"), row.get("status"), row.get("code")
        if not isinstance(row_id, str) or not _RESULT_ROW_ID.fullmatch(row_id):
            return None
        if isinstance(status, bool) or not isinstance(status, int) or not 100 <= status <= 599:
            return None
        entry: dict[str, Any] = {"id": row_id, "status": status}
        if isinstance(code, str) and _RESULT_CODE.fullmatch(code):
            entry["code"] = code
        out.append(entry)
    return {"request_id": rid, "rows": out}


async def _live_publisher() -> Any:
    """The publisher of the chat stream of this run, or None.

    The same two channels as :func:`request_confirmation`: the queue of a
    native run, or the relay of the run's thread."""
    try:
        from orchestrator.executor import _active_run_queue

        queue = _active_run_queue.get(None)
    except Exception:
        queue = None
    if queue is not None:
        return queue.put
    try:
        from orchestrator.executor import (
            _push_sse_to_stream,
            resolve_relay_thread_id,
        )
        tid = resolve_relay_thread_id()
    except Exception:
        return None
    if not tid:
        return None

    async def _publish(ev: dict, _t: str = tid) -> None:
        await _push_sse_to_stream(_t, f"data: {_json.dumps(ev)}\n\n")

    return _publish


async def publish_card_rows(request_id: str, rows: Any) -> bool:
    """Send the result of each row of one held sandbox card to the chat.

    SBX-3b. The watcher of a held batch (``acb_skills.sandbox_held``) calls
    it when the gateway gives the results of a card. It sends one
    :data:`CONFIRMATION_ROW_RESULTS` event, keyed by the card's
    ``request_id``, on the stream of this run. The client draws the results
    on the receipt of that card (``receiptText``). True when the event went
    out. A bad value, no stream, or a fault gives False. It never raises."""
    value = row_results_value(request_id, rows)
    if value is None:
        return False
    publish = await _live_publisher()
    if publish is None:
        return False
    try:
        await publish({"type": "CUSTOM", "name": CONFIRMATION_ROW_RESULTS, "value": value})
    except Exception:  # the receipt then shows no result
        return False
    return True


#: A confirmation card with ROWS (WS-46 P13 one-card). The member ticks the
#: rows the act covers, and the answer names them:
#: ``APPROVE {"rows": ["row-1", "row-3"]}``. A card with no rows keeps the
#: plain ``APPROVE``. The client builds the answer in
#: ``workbench/control_plane/src/lib/confirmationQueue.ts`` (``approveRows``),
#: and ``tests/unit/test_confirmation_rows.py`` holds the two in step.
ROWS_ANSWER_PREFIX = "APPROVE "
#: The most rows one card may carry. A card nobody reads is not consent.
MAX_CARD_ROWS = 100
_ROW_ID_MAX = 64
#: The longest row label the card draws. A tool whose label is its write
#: (a task title) refuses a longer one, because a cut card is not consent.
ROW_LABEL_MAX = 500
#: A hint carries every fact the row writes, so it is as long as a card body.
_ROW_HINT_MAX = 4000


def _card_seen(text: Any) -> str:
    """A text of a card with no hidden character (``hidden_text.hidden_marked``)."""
    from acb_skills.hidden_text import hidden_marked

    return hidden_marked(str(text or ""))


def clean_card_rows(rows: list[dict] | None) -> list[dict] | None:
    """The rows of a card, checked and clipped, or ``None`` for a card with none.

    Each row is ``{id, label, hint?, checked?}``. An id is a short string that
    is unique on the card. A bad row is a programming error of the calling
    tool, so it raises ``ValueError`` before any card is drawn.
    """
    if rows is None:
        return None
    if not isinstance(rows, list) or not rows or len(rows) > MAX_CARD_ROWS:
        raise ValueError(f"rows is a list of 1 to {MAX_CARD_ROWS} rows")
    out: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        rid = str((row or {}).get("id") or "").strip() if isinstance(row, dict) else ""
        if not rid or len(rid) > _ROW_ID_MAX or rid in seen:
            raise ValueError("each row needs its own short id")
        seen.add(rid)
        clean = {
            "id": rid,
            "label": _card_seen(row.get("label") or rid).strip()[:ROW_LABEL_MAX],
            "hint": _card_seen(row.get("hint")).strip()[:_ROW_HINT_MAX],
            "checked": row.get("checked", True) is not False,
        }
        # A held send card (``email_app_master_plan.md`` §21) tells the client
        # what each row is and how the server classed it. A row with none of
        # the three keys is exactly as before.
        for name in _ROW_EXTRA_KEYS:
            value = row.get(name)
            if isinstance(value, str) and value.strip():
                clean[name] = _card_seen(value).strip()[:_ROW_EXTRA_MAX]
        out.append(clean)
    return out


#: The optional keys of a row of a held send card: ``kind`` (to, cc, bcc,
#: file, ...), ``class`` (org, sent, thread, new) and ``warning`` (a lookalike
#: domain). The gateway sets them, and the client reads them
#: (``sendCard.ts``). The card's answer names ids only, as before.
_ROW_EXTRA_KEYS: tuple[str, ...] = ("kind", "class", "warning")
_ROW_EXTRA_MAX = 300


#: The longest answer a rows card can honestly send: the prefix, the JSON
#: frame, and every row id of the largest card, each quoted, with a comma
#: and a space. A longer answer is refused before the parse.
MAX_ROWS_ANSWER = len(ROWS_ANSWER_PREFIX) + len('{"rows": []}') + MAX_CARD_ROWS * (
    _ROW_ID_MAX + 4
)


def ticked_rows(answer: str, offered: frozenset[str]) -> frozenset[str] | None:
    """The row ids an answer approves, or ``None`` when it approves nothing.

    Only ``APPROVE {"rows": [...]}`` approves a rows card. The ids must be a
    non-empty subset of the card's own ids. A forged id, a list that is
    empty, an answer that is not JSON, and a plain ``APPROVE`` each approve
    NOTHING: the whole answer is refused, never trimmed to the ids that fit.

    The answer is bounded before the parse (PR #691 review): it is at most
    :data:`MAX_ROWS_ANSWER` characters, and it names no more ids than the
    card offered.
    """
    text = str(answer or "").strip()
    if not text.upper().startswith(ROWS_ANSWER_PREFIX):
        return None
    if len(text) > MAX_ROWS_ANSWER:
        return None
    try:
        body = _json.loads(text[len(ROWS_ANSWER_PREFIX):])
    except (TypeError, ValueError, RecursionError):
        return None
    ids = body.get("rows") if isinstance(body, dict) else None
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        return None
    if len(ids) > len(offered):
        return None
    ticked = frozenset(ids)
    if not ticked <= offered:
        return None
    return ticked


# ── The reply form of a confirmation card (EM-CR, email_app_master_plan §18) ──
#
# ``request_confirmation(..., reply=form)`` draws the ONE confirmation card with
# a reply form in its body: the mail it answers, the recipients the gateway
# derived for Reply and for Reply all, a toggle, the editable body, and Send,
# Save to Drafts and Discard. Its answer is ``acb_skills.reply_card``'s
# ``APPROVE {"reply": {...}}``. A client that does not know the form draws a
# plain card, and its plain ``APPROVE`` is no reply answer, so nothing acts.

#: The longest text of one field of the form, but the body.
_REPLY_FIELD_MAX = 500
#: The longest excerpt of the mail the card answers.
_REPLY_EXCERPT_MAX = 1200


def _clip_line(value: Any, limit: int = _REPLY_FIELD_MAX) -> str:
    """One line of the form, cut at a word with an ellipsis (:func:`clip_words`).
    The card draws it and no answer sends it back, so a hidden character shows
    as its sign (:func:`_card_seen`, task 7477)."""
    return clip_words(" ".join(_card_seen(value).split()), limit)


#: The longest address the form takes. A longer one is refused, never cut.
_REPLY_ADDRESS_MAX = 320


def _clean_recipients(value: Any) -> dict[str, list[str]]:
    """The To, Cc and Bcc lists of one choice. An address is never cut and a
    list is never shortened, because the card must show each recipient in
    full. A list that is too long, or an address that is too long, raises
    ``ValueError`` before any card is drawn. ``bcc`` (§21.15) is the Bcc
    that the gateway recorded for the card, and it shows apart."""
    from acb_skills.hidden_text import holds_hidden
    from acb_skills.reply_card import MAX_REPLY_RECIPIENTS

    v = value if isinstance(value, dict) else {}
    out: dict[str, list[str]] = {}
    for name in ("to", "cc", "bcc"):
        items = v.get(name) if isinstance(v.get(name), list) else []
        if len(items) > MAX_REPLY_RECIPIENTS:
            raise ValueError("a reply form names too many recipients")
        clean = [" ".join(str(a or "").split()) for a in items]
        if any(len(a) > _REPLY_ADDRESS_MAX for a in clean):
            raise ValueError("a reply form names an address that is too long")
        if any(holds_hidden(a) for a in clean):
            # Task 7477: the answer sends each address back, so the card can show
            # no sign in its place. An address with a hidden character shows no card.
            raise ValueError("a reply form names an address with a hidden character")
        out[name] = [a for a in clean if a]
    if not out["bcc"]:
        # A card with no Bcc is exactly as before (§21.15).
        del out["bcc"]
    return out


def _excerpt(value: Any) -> str:
    """The excerpt of the mail that the card answers. A newsletter fills its first
    line with hidden characters, so here they go, with no sign. The excerpt is no
    part of the act."""
    from acb_skills.hidden_text import strip_hidden

    text = _re.sub("[\u2028\u2029]", " ", strip_hidden(str(value or "")))
    return _card_seen(text).strip()[:_REPLY_EXCERPT_MAX]


def clean_reply_form(form: dict | None) -> dict | None:
    """The reply form of a card, checked and clipped, or None for no form.

    The recipients are the gateway's, for Reply and for Reply all. The card
    shows them in full and never edits them. A form with no Reply recipient
    is a programming error of the calling tool, so it raises ``ValueError``
    before any card is drawn. The body is the draft, up to
    ``reply_card.MAX_REPLY_BODY``, cleaned of each hidden character
    (``reply_card.clean_reply_body``), so the card shows all of it.
    ``message_id`` names the email, and the answer echoes it. Each
    ``notices`` line says what the card must not hide: a Reply-To that is
    not the sender, and the text that the send adds.
    """
    if form is None:
        return None
    from acb_skills.reply_card import MAX_REPLY_BODY, clean_reply_body

    if not isinstance(form, dict):
        raise ValueError("reply is a dict")
    if form.get("kind") == "new":
        return _clean_new_mail_form(form)
    recipients = form.get("recipients") if isinstance(form.get("recipients"), dict) else {}
    reply = _clean_recipients(recipients.get("reply"))
    reply_all = _clean_recipients(recipients.get("reply_all"))
    if not reply["to"] or not reply_all["to"]:
        raise ValueError("a reply form needs a recipient")
    original = form.get("original") if isinstance(form.get("original"), dict) else {}
    message_id = " ".join(str(form.get("message_id") or "").split())
    if not message_id or len(message_id) > 200:
        raise ValueError("a reply form names the email it answers")
    notices = form.get("notices") if isinstance(form.get("notices"), list) else []
    if len(notices) > 4:
        raise ValueError("a reply form has at most four notices")
    body = clean_reply_body(str(form.get("body") or ""))
    if len(body) > MAX_REPLY_BODY:
        # Never cut: the card must show each character that the send carries.
        raise ValueError("a reply draft is too long for the card")
    return {
        "message_id": message_id,
        "mailbox": _clip_line(form.get("mailbox")),
        "subject": _clip_line(form.get("subject")),
        "original": {
            "from": _clip_line(original.get("from")),
            "subject": _clip_line(original.get("subject")),
            "received": _clip_line(original.get("received"), 64),
            "excerpt": _excerpt(original.get("excerpt")),
        },
        "recipients": {"reply": reply, "reply_all": reply_all},
        "reply_all": form.get("reply_all") is True,
        "body": body,
        # The local id of the draft that the card wrote. The member's Discard
        # names it, and the gateway checks it before a trash.
        "draft_id": _draft_id(form.get("draft_id")),
        # Task 1526, item 11: the draft write had an unknown outcome, so the
        # card shows its Send and Save stopped. A form with none is as before.
        **({"draft_unsaved": True} if form.get("draft_unsaved") is True else {}),
        # Task 5536: a held run sends the text part alone. The card then
        # previews the text part, so it shows the mail that goes out.
        **({"held": True} if form.get("held") is True else {}),
        "note": _clip_line(form.get("note")),
        # A notice names addresses, so it is never cut: an over-long one fails.
        "notices": [_whole_line(n) for n in notices if str(n or "").strip()],
        # §21: the server's class of each address, in a held chat only. A form
        # with no classes is exactly as before.
        **({"classes": _reply_classes(form["classes"])}
           if isinstance(form.get("classes"), dict) and form["classes"] else {}),
        # The tick boxes (owner, 2026-10-24): the people of each choice that
        # start ticked. Each one is a person of that choice's list, or the
        # form raises before any card is drawn. A form with none starts with
        # each person ticked.
        **({"ticked": _reply_ticked(form["ticked"], reply, reply_all)}
           if isinstance(form.get("ticked"), dict) else {}),
        # Item 8 (owner, 2026-10-24): the server's words for each person
        # ("on Dr Sagar's original email"), by lower case. A form with none
        # draws the class mark only, as before.
        **({"marks": _reply_marks(form["marks"], reply_all)}
           if isinstance(form.get("marks"), dict) and form["marks"] else {}),
    }


#: The most file rows of a new-mail form (``held_card.MAX_ROWS``).
_NEW_MAIL_FILES_MAX = 100
#: The longest note of a new-mail form. It holds whole warning lines, one for
#: each look-alike domain past the four notices, so it is long.
_NEW_MAIL_NOTE_MAX = 40_000


def _clean_new_mail_form(form: dict) -> dict:
    """The form of a NEW mail (§18.10, owner 2026-11-03), checked.

    It keeps the shape of a reply form, so the one card draws it: the one
    list of people sits under both ``reply`` and ``reply_all``. It names no
    email that it answers and no draft. The subject is editable, so it shows
    whole: a subject over ``reply_card.MAX_SUBJECT``, or one with a line
    break, raises ``ValueError`` before any card is drawn. ``files`` are the
    fixed rows of the files that go, each line whole. The text shows whole,
    cleaned of each hidden character, as a reply's does."""
    from acb_skills.reply_card import (
        MAX_REPLY_BODY,
        MAX_SUBJECT,
        NEW_MAIL_KIND,
        clean_reply_body,
        has_hidden_text,
    )

    recipients = form.get("recipients") if isinstance(form.get("recipients"), dict) else {}
    people = _clean_recipients(recipients.get("reply_all"))
    if not people["to"]:
        raise ValueError("a new-mail form needs a recipient")
    subject = form.get("subject")
    subject = subject if isinstance(subject, str) else ""
    if len(subject) > MAX_SUBJECT or any(ch in subject for ch in "\r\n\u2028\u2029"):
        raise ValueError("a new-mail subject shows whole on one line")
    if has_hidden_text(subject):
        # The rule of the gateway (``held_card._clean_subject``), at the card too.
        raise ValueError("a new-mail subject holds no hidden character")
    notices = form.get("notices") if isinstance(form.get("notices"), list) else []
    if len(notices) > 4:
        raise ValueError("a new-mail form has at most four notices")
    files = form.get("files") if isinstance(form.get("files"), list) else []
    if len(files) > _NEW_MAIL_FILES_MAX:
        raise ValueError("a new-mail form names too many files")
    # Fix round 1 (P3): the longest text that the act of this card takes. A
    # held card takes HELD_TEXT_MAX, and the card says so before Send.
    max_body = form.get("max_body", MAX_REPLY_BODY)
    if not isinstance(max_body, int) or isinstance(max_body, bool) or not (
            0 < max_body <= MAX_REPLY_BODY):
        raise ValueError("a new-mail form names a text limit the server takes")
    body = clean_reply_body(str(form.get("body") or ""))
    if len(body) > max_body:
        raise ValueError("a new mail is too long for the card")
    # The note holds the warnings that did not fit as notices (a look-alike
    # domain). It is never cut, so no warning loses its end (fix round 1, P3).
    note = " ".join(_card_seen(form.get("note")).split())
    if len(note) > _NEW_MAIL_NOTE_MAX:
        raise ValueError("a new-mail note is too long for the card")
    out: dict = {
        "kind": NEW_MAIL_KIND,
        "message_id": "",
        "mailbox": _clip_line(form.get("mailbox")),
        "subject": subject,
        "original": {"from": "", "subject": "", "received": "", "excerpt": ""},
        "recipients": {"reply": people, "reply_all": people},
        "reply_all": True,
        "body": body,
        "max_body": max_body,
        "draft_id": "",
        "note": note,
        "notices": [_whole_line(n) for n in notices if str(n or "").strip()],
        "files": [_whole_line(f) for f in files if str(f or "").strip()],
    }
    if form.get("held") is True:
        out["held"] = True  # task 5536: the card previews the text part
    if isinstance(form.get("classes"), dict) and form["classes"]:
        out["classes"] = _reply_classes(form["classes"])
    if isinstance(form.get("ticked"), dict):
        # The one list: the start of the ticks is the same for both keys.
        start = form["ticked"].get("reply_all", form["ticked"])
        ticked = _reply_ticked({"reply": start, "reply_all": start}, people, people)
        out["ticked"] = ticked
    if isinstance(form.get("marks"), dict) and form["marks"]:
        out["marks"] = _reply_marks(form["marks"], people)
    if isinstance(form.get("file_rows"), list) and form["file_rows"]:
        out["file_rows"] = _new_mail_file_rows(form["file_rows"])
    # §18.11 rule 7: the people that start unticked because the member
    # unticked them on the draft before. The gateway names them, and the card
    # says so. Each is a person of the card that starts unticked, or no card shows.
    if "unticked" in form:
        out["unticked"] = _new_mail_unticked(form["unticked"], people, out.get("ticked"))
    # Task 3978 (§18.13.1): the draft of this email that the chat saved
    # earlier. Discard then asks "Keep the earlier draft, or delete it?" on
    # this card. The tool sets it only with CHAT_DRAFT_CHOICE_ORGS on.
    out.update(clean_earlier(form))
    out.update(_new_mail_redraft(form))
    return out


def _new_mail_redraft(form: dict) -> dict:
    """The redraft fields of a new-mail form (§18.11), checked.

    ``revises`` and ``draft`` (step 6): the card that this card replaces, and
    its draft number. The gateway sets both, and the tool copies them from its
    answer. The client draws the card in that card's slot, as "Draft <n>". A
    bad pair raises ``ValueError``.

    ``reopened`` (fix round 5): the SAME card, shown again because a revise
    did not run. The client puts it back in its slot, with the member's edits.
    Only ``True`` stands."""
    out: dict = {"reopened": True} if form.get("reopened") is True else {}
    if "revises" in form or "draft" in form:
        revises, draft = form.get("revises"), form.get("draft")
        if (not isinstance(revises, str) or not _CARD_ID_RE.fullmatch(revises)
                or not isinstance(draft, int) or isinstance(draft, bool)
                or not 1 < draft <= _NEW_MAIL_DRAFT_MAX):
            raise ValueError("a new-mail form names the card it revises and its draft")
        out["revises"], out["draft"] = revises, draft
    if "changed" in form:
        if "revises" not in out:
            raise ValueError("a new-mail form names what changed only with the card it revises")
        out["changed"] = _new_mail_changed(form["changed"])
    return out


#: The act kinds that a link names (``redraft.ACT_OF_KIND``), and the parts of ``changed``.
_CHANGED_ACTS = frozenset({"new", "forward", "reply"})
_CHANGED_PEOPLE = ("to", "cc", "bcc")


def _new_mail_changed(value: Any) -> dict:
    """What differs from the card that this card replaces (HRD-8b), checked.

    The gateway sets it (``redraft.changed_since``), and the tool copies it. It
    holds an ``act`` of ``{was, now}`` and the ``to``, ``cc`` and ``bcc`` of
    ``{added, removed}``, each a short list of text. Anything else raises
    ``ValueError``, so no card draws a claim of a model."""
    from acb_skills.reply_card import MAX_REPLY_RECIPIENTS

    if not isinstance(value, dict) or not value or set(value) - {"act", *_CHANGED_PEOPLE}:
        raise ValueError("a new-mail form names what changed as act, to, cc and bcc")
    out: dict = {}
    if "act" in value:
        act = value["act"]
        if (not isinstance(act, dict) or set(act) != {"was", "now"}
                or act["was"] not in _CHANGED_ACTS or act["now"] not in _CHANGED_ACTS):
            raise ValueError("a new-mail form names a changed act as was and now")
        out["act"] = {"was": act["was"], "now": act["now"]}
    for name in _CHANGED_PEOPLE:
        if name not in value:
            continue
        part = value[name]
        if not isinstance(part, dict) or set(part) != {"added", "removed"}:
            raise ValueError(f"a new-mail form names changed {name} as added and removed")
        lists = {}
        for side in ("added", "removed"):
            items = part[side]
            if (not isinstance(items, list) or len(items) > MAX_REPLY_RECIPIENTS
                    or not all(isinstance(a, str) and 0 < len(a) <= 320 for a in items)):
                raise ValueError(f"a new-mail form names {name} {side} as a list of addresses")
            lists[side] = [_card_seen(a) for a in items]
        if lists["added"] or lists["removed"]:
            out[name] = lists
    return out


#: The highest draft number of a new-mail card (``redraft.MAX_DRAFT``).
_NEW_MAIL_DRAFT_MAX = 99


def _new_mail_unticked(value: Any, people: dict, ticked: dict | None) -> list[str]:
    """The kept unticks of a new-mail form (§18.11 rule 7), in lower case.

    Each name is a person of the card, and none of them starts ticked, so the
    note never names a person that the card ticks. A form
    with no ticked start ticks each person, so it can name nobody. A bad name
    raises ``ValueError`` before any card is drawn."""
    from acb_skills.reply_card import MAX_REPLY_RECIPIENTS

    if not isinstance(value, list) or len(value) > 3 * MAX_REPLY_RECIPIENTS:
        raise ValueError("a new-mail form names its unticked people as a list")
    have = {a.lower() for part in people.values() for a in part}
    start = (ticked or {}).get("reply_all") if ticked else None
    on = ({a.lower() for part in start.values() for a in part} if isinstance(start, dict)
          else have)
    out: list[str] = []
    for item in value:
        addr = " ".join(str(item or "").split()).lower()
        if addr not in have or addr in on:
            raise ValueError("an unticked person is a person of the card who starts unticked")
        if addr not in out:
            out.append(addr)
    return out


def _new_mail_file_rows(rows: list) -> list[dict]:
    """The file rows of a held new mail (fix round 1, §21.1 item 3): each
    with its own short id, its label and its hint whole, and its tick. The
    member can untick a file, and the answer names the ticked ids. A bad row
    raises ``ValueError`` before any card is drawn."""
    if len(rows) > _NEW_MAIL_FILES_MAX:
        raise ValueError("a new-mail form names too many files")
    out: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        rid = str((row or {}).get("id") or "").strip() if isinstance(row, dict) else ""
        if not rid or len(rid) > _ROW_ID_MAX or rid in seen:
            raise ValueError("each file row needs its own short id")
        seen.add(rid)
        label = _whole_line(row.get("label"))
        if not label:
            raise ValueError("each file row names its file")
        out.append({"id": rid, "label": label, "hint": _whole_line(row.get("hint")),
                    "checked": row.get("checked", True) is not False})
    return out


def _reply_marks(value: dict, reply_all: dict) -> dict[str, str]:
    """The words of each person, each a person of the card's list. A mark of
    a person that is not on the card, or an over-long mark, raises."""
    have = {a.lower() for a in [*reply_all["to"], *reply_all["cc"], *reply_all.get("bcc", [])]}
    out: dict[str, str] = {}
    for addr, words in value.items():
        a = " ".join(str(addr or "").split()).lower()
        if a not in have:
            raise ValueError("a mark names a person of the card")
        line = _whole_line(words)
        if len(line) > 200:
            raise ValueError("a mark is too long")
        if line:
            out[a] = line
    return out


def _reply_ticked(value: dict, reply: dict, reply_all: dict) -> dict:
    """The ticked start of each choice, each a subset of the choice's lists."""
    out: dict[str, dict[str, list[str]]] = {}
    for key, lists in (("reply", reply), ("reply_all", reply_all)):
        raw = value.get(key) if isinstance(value.get(key), dict) else {}
        out[key] = {}
        for part in ("to", "cc", "bcc"):
            if part not in lists:
                continue
            have = {a.lower(): a for a in lists[part]}
            got = raw.get(part, lists[part])
            if not isinstance(got, list):
                raise ValueError("a ticked list is a list")
            picked = [str(a).strip().lower() for a in got]
            if any(a not in have for a in picked):
                raise ValueError("a ticked address is a person of the card")
            out[key][part] = [a for a in lists[part] if a.lower() in set(picked)]
    return out


#: The classes of a person on a held card (``acb_skills.held_card.CLASSES``).
_PERSON_CLASSES = frozenset({"org", "sent", "thread", "new"})


def _reply_classes(value: dict) -> dict[str, str]:
    """The class of each address of a reply form, by its lower-case form.

    An unknown class reads as ``new``, the class that marks a person. A key
    that is not an address, or too many keys, raises ``ValueError`` before
    any card is drawn."""
    if len(value) > 4 * 100:
        raise ValueError("a reply form names too many classes")
    out: dict[str, str] = {}
    for addr, cls in value.items():
        a = " ".join(str(addr or "").split()).lower()
        if not a or "@" not in a or len(a) > _REPLY_ADDRESS_MAX:
            raise ValueError("a reply form classes a value that is not an address")
        out[a] = cls if cls in _PERSON_CLASSES else "new"
    return out


def _draft_id(value: Any) -> str:
    """The draft id of a reply form, whole, or "" for none. An id is never
    cut, because a cut id names no draft."""
    did = str(value or "").strip()
    return did if 0 < len(did) <= 64 and did.isprintable() and " " not in did else ""


def _whole_line(value: Any) -> str:
    """One notice line, whole. A line that does not fit is a programming error
    of the calling tool, because a cut line could hide an address."""
    line = " ".join(_card_seen(value).split())
    if len(line) > 1000:
        raise ValueError("a reply form notice is too long")
    return line


class _Revised:
    """The member wrote in the chat while the card waited (:data:`REVISED`)."""

    __slots__ = ()

    def __bool__(self) -> bool:  # no approval, for each caller that tests truth
        return False

    def __repr__(self) -> str:
        return "REVISED"


#: What :func:`request_confirmation` gives when ``close_on_steer`` is on and
#: the member wrote in the chat while the card waited. It is falsy, so a
#: caller that only asks "approved?" reads it as no, and nothing is written.
#: The member's words reach the model as a USER turn of its next call
#: (``orchestrator.steer.SteerTurns``, task 2494), never on the tool's result,
#: so the agent can change the act and show a new card. Without this, the
#: words waited behind the card, and the card kept the old text. The cards
#: of Projects (``skill_projects.writes._confirm``) and CRM turn it on.
REVISED = _Revised()


class _RevisedRows(frozenset):
    """:data:`REVISED` of a card with rows (:data:`REVISED_ROWS`)."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "REVISED_ROWS"


#: What a card with ``rows`` gives in place of :data:`REVISED`. It is an
#: EMPTY ``frozenset``, so each caller that writes the ticked rows writes
#: nothing. It is a distinct object, so :func:`is_revised` can tell it from
#: a card where the member ticked nothing.
REVISED_ROWS = _RevisedRows()


def is_revised(answer: Any) -> bool:
    """True when the member wrote in the chat while the card was open.

    That is :data:`REVISED`, or :data:`REVISED_ROWS` for a card with rows. The
    card closed with no answer, so the tool writes nothing. Its text must not
    read as a decline: the member's words come next as their own turn, and
    the model can show a new card with the change (task 2494).
    """
    return answer is REVISED or answer is REVISED_ROWS


#: The closing answer of a card that a steer closed.
REVISED_ANSWER = "REVISED"

#: How often a waiting card looks for a new steer, in seconds.
_STEER_POLL_S = 0.5


def _steer_marks(thread_id: str) -> frozenset[int] | None:
    """The waiting steer notes of *thread_id*, or None with no steer seam."""
    if not thread_id:
        return None
    try:
        from orchestrator.steer import guidance_marks  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - no orchestrator: nothing can steer
        return None
    return guidance_marks(thread_id)


def _steer_texts(thread_id: str) -> dict[int, str]:
    """The text of each waiting steer note of *thread_id*, by its mark."""
    try:
        from orchestrator.steer import guidance_texts  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - no orchestrator: no text
        return {}
    return guidance_texts(thread_id)


#: The cards of each thread that a steer can close, in the order they
#: opened: ``{thread: {request id: (order, title)}}``.
_STEER_CARDS: dict[str, dict[str, tuple[int, str]]] = {}
#: The card that each steer note closed: ``{thread: {mark: request id}}``.
#: The first card that sees a note decides, so two cards never both close.
_STEER_DECIDED: dict[str, dict[int, str]] = {}
_STEER_ORDER = __import__("itertools").count()

#: Words of a card title that name no card.
_TITLE_STOP = frozenset({
    "send", "this", "that", "draft", "reply", "email", "mail", "with", "from",
    "your", "recipient", "recipients", "save", "forward", "change", "label",
    "the", "and", "for", "to", "of", "it", "a", "an", "at", "on", "in", "now",
})


def _title_words(title: str) -> set[str]:
    """The words of a card title that can name it: each address, the local
    part of each address, and each other word of four letters or more."""
    words: set[str] = set()
    for raw in _re.findall(r"[\w.+-]+@[\w.-]+|[\w'-]+", title.lower()):
        w = raw.strip(".-'")
        if "@" in w:
            words.add(w)
            words.add(w.split("@", 1)[0])
        elif len(w) >= 4 and w not in _TITLE_STOP:
            words.add(w)
    return words


def _steer_target(thread_id: str, texts: list[str]) -> set[str]:
    """The cards that a steer is about (item 5, owner 2026-10-24).

    A card whose title holds a word of the steer that no other open card
    holds is named, and only the named cards close. With no card named, each
    open card is the target (review P3-b)."""
    cards = _STEER_CARDS.get(thread_id) or {}
    if not cards:
        return set()
    said = set(_re.findall(r"[\w.+@-]+", " ".join(texts).lower()))
    words = {rid: _title_words(title) for rid, (_o, title) in cards.items()}
    named: set[str] = set()
    for rid, mine in words.items():
        others = set().union(*(w for r, w in words.items() if r != rid)) if len(words) > 1 \
            else set()
        if (mine - others) & said:
            named.add(rid)
    if named:
        return named
    # Review P3-b: a steer that names no card closes EVERY waiting card, the
    # safe default, so no older card stays answerable with its old text.
    return set(cards)


def _steer_register(thread_id: str, rid: str, title: str) -> None:
    _STEER_CARDS.setdefault(thread_id, {})[rid] = (next(_STEER_ORDER), title)


def _steer_forget(thread_id: str, rid: str) -> None:
    cards = _STEER_CARDS.get(thread_id)
    if cards is not None:
        cards.pop(rid, None)
        if not cards:
            _STEER_CARDS.pop(thread_id, None)
            _STEER_DECIDED.pop(thread_id, None)


async def _close_on_new_steer(fut: Any, thread_id: str, before: frozenset[int],
                              rid: str = "", title: str = "") -> None:
    """Answer *fut* as revised when a NEW steer for *thread_id* is about it.

    The card closes as the member writes, and the run goes on. Only a note
    that is not in *before* counts, so a note that waited before the card
    cannot close each new card at once. The caller reads *before* before the
    card can reach the member, so a fast answer is never in it.

    Item 5 (owner, 2026-10-24): a steer closes only the card that it is
    about (:func:`_steer_target`), never each open card. A card that the
    steer is not about takes the note into its own *before* and stays open."""
    import asyncio as _asyncio

    if rid:
        _steer_register(thread_id, rid, title)
    try:
        while not fut.done():
            await _asyncio.sleep(_STEER_POLL_S)
            now = _steer_marks(thread_id) or frozenset()
            new = now - before
            if not new or fut.done():
                continue
            if not rid:
                fut.set_result({"answer": REVISED_ANSWER, "revised": True})
                return
            decided = _STEER_DECIDED.setdefault(thread_id, {})
            undecided = sorted(m for m in new if m not in decided)
            if undecided:
                texts = _steer_texts(thread_id)
                targets = _steer_target(thread_id, [texts.get(m, "") for m in undecided])
                for m in undecided:
                    decided[m] = ",".join(sorted(targets))
            if any(rid in decided.get(m, "").split(",") for m in new):
                fut.set_result({"answer": REVISED_ANSWER, "revised": True})
                return
            before = before | new
    finally:
        if rid:
            _steer_forget(thread_id, rid)


# ── A card that the member's chat message closed (task 3130) ─────────────────
#
# Production, 2026-11-13: a member asked for an email reply, and the reply
# card opened. The member typed two more messages, and the first one closed
# the card (``close_on_steer``). The answer of the turn met only the last
# message, and it never said that the reply was not sent. So the SERVER, not
# the model, ends that answer with one line (:func:`take_closed_card_line`).
# Every app's write card closes in :func:`request_confirmation`, so this one
# record covers email, Projects, CRM, Studio and each later app.

# ── The one vocabulary of card outcomes (HRD-7) ─────────────────────────────
#
# ``chat_failure_modes.md`` C1: in Projects a reject, a timeout and a cancel
# were ONE string, and email and CRM had their own. On 2026-11-11 the model
# said that a card the member had discarded was "up for your decision". So
# each outcome of a card has ONE word and ONE text, here, and each card family
# (Projects, CRM, email) takes its words from :data:`CARD_OUTCOMES`. Add each
# outcome here, and never start a second list. Fence:
# ``tests/unit/test_card_outcome_vocabulary.py``.

#: The member approved the card.
CARD_APPROVED = "approved"
#: The member said no on the card. Discard on a reply card is a no too.
CARD_DECLINED = "declined"
#: The card got no answer before the wait ended.
CARD_TIMED_OUT = "timed out"
#: The outcome of a card that a chat message of the member closed before the
#: member answered it (task 3130). The run's answer also ends with
#: :func:`closed_card_line`.
CLOSED_BY_YOUR_MESSAGE = "closed by your message"
#: No card could show: a WhatsApp run, a batch or scheduled run, or a run
#: with no person present (AUTO-7a).
CARD_NOT_SHOWN = "no card"
#: The card asked one member, and the answer came from someone else (PZ-32).
CARD_OTHER_MEMBER = "another member answered"
#: The card stays open after the run ends (WS-51 S2). No caller reads it yet:
#: RESUME-4 owns the model's side of a parked card.
CARD_PARKED = "parked"
#: The object changed after the card showed. HRD-10a gives the first caller:
#: ``update_task`` of Projects, behind :func:`card_precondition_on`.
CARD_CHANGED_SINCE = "changed since"


class CardOutcome(_NamedTuple):
    """The text of one card outcome: the lead, what happened, the next step.

    The text reads ``"<lead>: <happened> <next>"``. A card family can put one
    sentence that names its act between the two parts (:func:`card_outcome_text`).
    The lead is the first word that the model and a chat card read. The chat
    cards draw by the lead (``src/lib/cardOutcomes.ts``)."""

    lead: str
    happened: str
    next: str


#: THE table of card outcomes (HRD-7). Each text says what happened and the
#: next step. Each text of a card that did nothing says "nothing was done",
#: so the measure of ``evals/one_assistant_measure`` reads it as an act that
#: did not happen. ``src/lib/cardOutcomes.ts`` holds the same leads.
CARD_OUTCOMES: dict[str, CardOutcome] = {
    CARD_APPROVED: CardOutcome(
        "Approved",
        "the member approved the card.",
        "Do the act now, and say what it did."),
    CARD_DECLINED: CardOutcome(
        "Declined",
        "the member said no on the card, so nothing was done. The card is "
        "closed, and no decision is open.",
        "Tell the member that it was not done. Show the card again only if "
        "the member asks for it."),
    CARD_TIMED_OUT: CardOutcome(
        "Timed out",
        "the card got no answer in time, so nothing was done. The card is "
        "closed.",
        "Tell the member that it was not done. Ask whether to show the card "
        "again."),
    CLOSED_BY_YOUR_MESSAGE: CardOutcome(
        "Closed by your message",
        "the member wrote in the chat while the card was open, and nothing "
        "was done.",
        "Read the member's words next, as their own chat message. If they "
        "change this act, keep each part that they do not change. Then call "
        "the tool again, so that a new card shows. If they ask about "
        "something else, answer that first. Then ask whether to show the "
        "card again."),
    CARD_NOT_SHOWN: CardOutcome(
        "Not shown",
        "a card cannot show here, so nothing was done.",
        branded("Tell the member that this needs their approval on a card. Ask them "
        "to ask for it again in the Metorite web app, where a card can show.")),
    CARD_OTHER_MEMBER: CardOutcome(
        "Answered by another member",
        "someone other than the member who asked answered the card, so "
        "nothing was done.",
        "Tell the member that only they can approve this card. Ask whether "
        "to show it again."),
    CARD_PARKED: CardOutcome(
        "Parked",
        "the card waits in the chat for the member's answer, and nothing was "
        "done yet.",
        "Tell the member that the card waits for them. Do not say that it is "
        "done."),
    # Owner decision A (HRD-10a, 2026-11-16): text first. The model tells the
    # member, and a new card shows only when the member asks for it.
    CARD_CHANGED_SINCE: CardOutcome(
        "Changed since the card",
        "the item changed after the card showed, so nothing was done.",
        "Tell the member what changed. Show a new card only if the member "
        "asks for it."),
}

#: The leads of each outcome of a card that did nothing.
CARD_NOT_DONE_LEADS: tuple[str, ...] = tuple(
    o.lead for k, o in CARD_OUTCOMES.items() if k != CARD_APPROVED)


#: Task 3827: the card that the member approved last in this frame, with the
#: publisher of its stream. Only :func:`request_confirmation` writes it, and
#: only on an APPROVE. :func:`card_outcome_head` reads it once, for a
#: "Changed since the card" text. The default is None, never a mutable object.
#: WT-6a: :func:`publish_card_undo` reads it once too, after the write that
#: the card approved. So one card gives a "Changed since" text or an Undo,
#: never both. A ContextVar, so two tools that run at once each read their own.
_APPROVED_CARD: _contextvars.ContextVar[Any] = _contextvars.ContextVar(
    "acb_approved_card", default=None)

#: The event that tells the chat an approved card did nothing (task 3827). The
#: chat reads it to change its "Approved" line. ``src/lib/confirmationQueue.ts``
#: holds the same name (``CONFIRMATION_NOT_DONE``).
CONFIRMATION_NOT_DONE = "confirmation_not_done"

#: Tasks that publish the event. A set keeps each one alive until it ends.
_NOT_DONE_TASKS: set[Any] = set()


def _announce_changed_since() -> None:
    """Tell the chat that the card the member just approved did nothing,
    because the object changed after the card (task 3827).

    The tool answer holds the same words for the model. The member read
    "Approved" on the receipt line before the tool ran, and the id of the
    card is the only link between that line and this result. It fires once
    for a card, and only after an APPROVE of that card in this frame. It
    never raises, and it never waits."""
    held = _APPROVED_CARD.get()
    if held is None:
        return
    _APPROVED_CARD.set(None)
    rid, publish = held
    try:
        import asyncio as _asyncio

        task = _asyncio.get_running_loop().create_task(publish({
            "type": "CUSTOM",
            "name": CONFIRMATION_NOT_DONE,
            "value": {"request_id": rid, "outcome": CARD_CHANGED_SINCE},
        }))
    except Exception:  # no loop, or no publisher: the text still goes out
        return
    _NOT_DONE_TASKS.add(task)
    task.add_done_callback(lambda t: (_NOT_DONE_TASKS.discard(t),
                                      t.cancelled() or t.exception()))


def card_outcome_head(outcome: str, act: str = "") -> str:
    """The lead and what happened of *outcome*, then *act*, with no next step.

    A card family that keeps its own next step uses it: the email redraft
    texts keep theirs (HRD-8a). *act* is one sentence that names the act,
    such as "No lead was created for Veena." A ``KeyError`` names an outcome
    that is not in :data:`CARD_OUTCOMES`.

    Task 3827: a "Changed since the card" head also tells the chat, by the
    id of the approved card, so its receipt line stops reading "Approved".
    Each text with this head says that nothing was done: a batch that wrote
    some rows holds no such head (``skill_projects.writes``)."""
    o = CARD_OUTCOMES[outcome]
    if outcome == CARD_CHANGED_SINCE:
        _announce_changed_since()
    head = f"{o.lead}: {o.happened}"
    act = " ".join(str(act or "").split())
    return f"{head} {act}" if act else head


def card_outcome_text(outcome: str, act: str = "") -> str:
    """The whole text of *outcome* (:data:`CARD_OUTCOMES`): the lead, what
    happened, *act* when given, and the next step."""
    return f"{card_outcome_head(outcome, act)} {CARD_OUTCOMES[outcome].next}"


#: HRD-7: the outcome of the last card of this frame, or None. Only
#: :func:`request_confirmation` writes it: None when it starts, then one
#: outcome on each way out but a raise. A ContextVar, so each task reads its
#: own. A tool reads it right after its own ``await`` of the card, in the same
#: task, so a card of a parallel tool call never reaches it. ⚠️ The default is
#: None, never a mutable object.
_LAST_OUTCOME: _contextvars.ContextVar[str | None] = _contextvars.ContextVar(
    "acb_last_card_outcome", default=None)


#: Task 6012: True when the last card of this frame took a late yes, so it did
#: not show. ⚠️ Set it on each card, as :data:`_LAST_OUTCOME`.
_LATE_YES: _contextvars.ContextVar[bool] = _contextvars.ContextVar(
    "acb_late_yes", default=False)


def last_card_was_late() -> bool:
    """True when the member approved the last card of this frame after its run
    parked: the card took that late yes and did not show (task 6012)."""
    return _LATE_YES.get()


def last_card_outcome() -> str | None:
    """The outcome of the last :func:`request_confirmation` of this frame,
    a key of :data:`CARD_OUTCOMES`, or None when no card asked yet, or when
    the card raised. The bool or the sentinel of the card stays its answer.
    This only says WHY a card did nothing."""
    return _LAST_OUTCOME.get()


#: Task 3978 (``email_app_master_plan.md`` §18.13.1): the answer of a card
#: that names an ``earlier`` draft (a new-mail form, or the plain card of
#: ``edit_draft``), when the member pressed Discard or Reject and then
#: "Delete it". It is a decline: the card sends and saves nothing.
#: :func:`earlier_draft_choice` then says "delete", and the tool trashes that
#: one draft. Each other answer keeps the draft.
DELETE_EARLIER_ANSWER = 'REJECT {"earlier":"delete"}'
#: The choice of the last card of this frame: "delete:<responder>", or "".
_EARLIER_CHOICE: _contextvars.ContextVar[str] = _contextvars.ContextVar(
    "acb_earlier_draft_choice", default="")
#: The longest line that names the earlier draft on a card.
EARLIER_LINE_MAX = 300


def clean_earlier(src: Any) -> dict:
    """The keys of the earlier-draft question of a card, checked: the ONE
    cleaner of a new-mail form and of a plain card.

    ``earlier`` is one line that names the draft, at most
    :data:`EARLIER_LINE_MAX` characters. ``earlier_effect`` is what "Delete
    it" does at the mailbox's provider, and it is kept only when it is one
    sentence of ``draft_choice.DELETE_EFFECTS``. So the card never draws an
    effect that the server did not choose. With no line, the answer is {}
    and the card asks nothing."""
    if not isinstance(src, dict) or not isinstance(src.get("earlier"), str):
        return {}
    line = _clip_line(src["earlier"], EARLIER_LINE_MAX)
    if not line:
        return {}
    from acb_skills.draft_choice import DELETE_EFFECTS

    effect = src.get("earlier_effect")
    return {"earlier": line,
            **({"earlier_effect": effect} if effect in DELETE_EFFECTS else {})}


#: Task 3978: the text of a card that the member declined and then answered
#: "Delete it". Its lead is the lead of :data:`CARD_DECLINED`, so each chat
#: card still reads the act of the card as declined. What happened says only
#: what is true for each case: nothing was sent or saved. The act sentence
#: then says what became of the draft. It is not a row of
#: :data:`CARD_OUTCOMES`: the outcome stays "declined".
#: ``src/lib/cardOutcomes.ts`` holds the same words (``DECLINED_DRAFT``).
DECLINED_DRAFT = CardOutcome(
    CARD_OUTCOMES[CARD_DECLINED].lead,
    "the member said no on the card, so nothing was sent or saved. The card "
    "is closed, and no decision is open.",
    "Tell the member what became of the draft, as the line before this step "
    "says. Do not say that the draft did not change. Show the card again "
    "only if the member asks for it.")


def card_declined_draft_text(act: str) -> str:
    """The text of :data:`DECLINED_DRAFT` with *act*: one plain sentence for
    the member that says what became of the draft. The chat draws the head
    and *act* as the member's line (``memberLineOf``)."""
    act = " ".join(str(act or "").split())
    o = DECLINED_DRAFT
    return f"{o.lead}: {o.happened} {act} {o.next}" if act else f"{o.lead}: {o.happened} {o.next}"


def earlier_draft_choice(member: str) -> str:
    """"delete" when *member* answered the last card of this frame with
    :data:`DELETE_EARLIER_ANSWER`, on a card that names an earlier draft.
    The responder is the gateway's session member, never a field of the
    answer. Else "": a Keep, a plain Discard, a timeout, a close, an answer
    of another member, or no member. "" keeps the draft, so each fault
    keeps it."""
    me = str(member or "").strip().lower()
    return "delete" if me and _EARLIER_CHOICE.get() == f"delete:{me}" else ""


def clear_card_outcome() -> None:
    """Forget the outcome of the last card of this frame, as the start of
    :func:`request_confirmation` does. TOF-3a F12b calls it before a tool of
    a loaded skill runs, so a call with no card of its own reads None."""
    _LAST_OUTCOME.set(None)
    _APPROVED_CARD.set(None)


def card_not_done_text(act: str = "") -> str:
    """The text of a tool whose card did nothing, from the outcome of the
    last card of this frame (:func:`last_card_outcome`), with *act*.

    An approve reads as declined here: a tool calls this only when it did not
    act, such as a card with rows whose approve left out the row that the act
    needs. No outcome reads as declined too, so a tool that a test drives
    with a fake card keeps one text."""
    outcome = _LAST_OUTCOME.get()
    if outcome is None or outcome == CARD_APPROVED or outcome not in CARD_OUTCOMES:
        outcome = CARD_DECLINED
    return card_outcome_text(outcome, act)


def card_precondition_on(org: object = None) -> bool:
    """True when ``CHAT_CARD_PRECONDITION_ORGS`` names *org*. THE reader
    (HRD-10a).

    *org* defaults to the bound tenant of the run (``acb_common.db``), never
    to a value of the request (R5). A comma list of org ids, or ``*`` for
    each one. Empty means off, the default. It reads the settings on each
    call, so a flag reload (``docs/flag_reload.md``) applies a change with no
    restart. Any fault reads as off.
    """
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "chat_card_precondition_orgs", "") or "")
        entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
        if not entries:
            return False
        if "*" in entries:
            return True
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        name = str(org or "").strip().lower()
        return bool(name) and name in entries
    except Exception:
        return False


#: CO-17: the card id of the last card that the member approved on this frame,
#: the chat it was in, and the tool call frame (:data:`_CARD_FRAME`) of the
#: card, or None. :func:`note_record_link` and :func:`note_sent_message` read
#: it. ⚠️ The default is None, never a mutable object.
_LAST_APPROVED: _contextvars.ContextVar[tuple[str, str, object | None] | None] = (
    _contextvars.ContextVar("acb_last_approved_card", default=None))

#: Task 3594: the frame of ONE tool call. :func:`card_call` sets a new object
#: for each call, and the approved card keeps it. On the Copilot path one
#: context is copied to each tool of a run, so a card that one tool approved
#: could reach a later tool that showed no card. A send counts only in the
#: same frame as its card. ⚠️ The default is None, never a mutable object.
_CARD_FRAME: _contextvars.ContextVar[object | None] = _contextvars.ContextVar(
    "acb_card_frame", default=None)


async def _record_approved_card(request_id: str | None, responder: str = "") -> None:
    """CO-17 (``chat_organization.md`` §16.3): write the card record of the
    card *request_id* that the member just approved. The record holds the
    chat, the member, the card id and the act kind (the tool's own name), and
    no text of the card. Dark behind ``CHAT_CARD_RECORD_ORGS``. A fault is no
    fault of the card: it writes nothing and the answer stands. Never raises.

    *responder* is the gateway's session member who answered the card, never
    a field of the answer. In a room it can be another member than the run's
    own, and the row then names the member who approved. A path with no card
    id of its own (a late approve, a stored call, a WhatsApp reply code)
    passes None, and a new id is made."""
    _LAST_APPROVED.set(None)
    try:
        import uuid as _uuid

        from orchestrator.card_record import act_kind_of, record_approved
        from orchestrator.executor import resolve_relay_thread_id

        request_id = request_id or _uuid.uuid4().hex

        tid = resolve_relay_thread_id() or ""
        if not tid:
            return
        _LAST_APPROVED.set((tid, request_id, _CARD_FRAME.get()))
        await record_approved(tid, request_id, act_kind_of(_CARD_TOOL.get()),
                              responder=responder)
    except Exception:  # noqa: BLE001
        return


async def _record_card_act(outcome: str, request_id: str | None, responder: str = "",
                           *, late: bool = False) -> None:
    """WS-PZ MM-1b (``personalization.md`` §19.4, ``proactive_loop.md``
    §5.3): the member's own answer to a chat card, in the act record. The
    outcome is a key of :data:`CARD_OUTCOMES`, and
    ``orchestrator.card_act.record_card_act`` keeps only an approve and a
    decline of the run's own member. *responder* is the gateway's session
    member who answered, never a field of the answer. *late* is True only for
    a late approve and the yes of a stored call. Dark behind
    ``MEMBER_ACTIONS_ORGS``. No text of the card goes in. Never raises."""
    try:
        from orchestrator.card_act import record_card_act
        from orchestrator.executor import resolve_relay_thread_id

        tid = resolve_relay_thread_id() or ""
        if tid:
            await record_card_act(tid, request_id, outcome, responder, late=late)
    except Exception:
        return


async def note_sent_message(message_id: str, recipients: Any = (), *,
                            request_id: str | None = None) -> bool:
    """CO-17 and task 3594: a send tool says what went, AFTER the provider
    took the mail. Never before the send, and never on a decline, a close or
    a failure.

    *message_id* is the provider id of the mail, a token. *recipients* are the
    addresses that the member approved on the card. *request_id* is the id of
    the card that the tool itself awaited, when the tool knows it.

    The card record of the approved card takes them once, so the next turn
    of the chat reads the send (``orchestrator.card_record.set_sent``). The
    bind is explicit: the approved card must be of THIS tool call frame
    (:data:`_CARD_FRAME`). With no frame, *request_id* must name the card.
    A use spends the hold, so a second send of the same card counts for
    nothing. False with no approved card, with the flag off and on a fault.
    Never raises."""
    held = _LAST_APPROVED.get()
    if held is None:
        return False
    tid, rid, frame = held
    if frame is not _CARD_FRAME.get():
        return False
    if frame is None and (request_id is None or request_id != rid):
        return False
    _LAST_APPROVED.set(None)
    try:
        from orchestrator.card_record import set_sent

        return await set_sent(tid, rid, message_id, list(recipients or []))
    except Exception:  # noqa: BLE001
        return False


async def note_record_link(link: str) -> bool:
    """CO-17: a tool that made a record after an approved card says its app
    path, such as ``/projects?task=<id>``. The card record of the last
    approved card of this frame takes it once. Only an app path counts, never
    free text. False with no approved card, with the flag off and on a fault.
    Never raises."""
    held = _LAST_APPROVED.get()
    if held is None:
        return False
    try:
        from orchestrator.card_record import set_link

        return await set_link(held[0], held[1], link)
    except Exception:  # noqa: BLE001
        return False


def _noted(outcome: str, answer: Any) -> Any:
    """Record *outcome* for :func:`last_card_outcome`, and give *answer*."""
    _LAST_OUTCOME.set(outcome)
    return answer


#: The act keys of one card: one key for each act that the card can do. A
#: single card has one key. A batch card has one key for each item.
ActKeys = frozenset[tuple[Any, ...]]


class ClosedCards:
    """The write cards of one run that a chat message closed (task 3130).

    Each entry is a card title and the act keys of the tool call that drew
    the card (:func:`card_call`). A later card takes the place of a closed
    one ONLY when it holds every act key of the closed card. A card with no
    keys takes the place of none, and a closed card with no keys is never
    taken. A card that the member approved or declined is never in the list.

    PERM-1 (task 5527): the same record of the run keeps ``skipped``, the
    calls of a connected system that did not run (:func:`note_skipped_call`).
    So the one seam of a run-end line names both, and the run opens and
    releases one record only."""

    __slots__ = ("entries", "skipped")

    def __init__(self) -> None:
        self.entries: list[tuple[str, ActKeys | None]] = []
        self.skipped: list[tuple[str, str]] = []

    def opened(self, keys: ActKeys | None) -> None:
        """A card opens: it takes the place of each closed card whose every
        act it draws again."""
        if not keys:
            return
        self.entries = [(t, k) for t, k in self.entries if not (k and k <= keys)]

    def closed(self, title: str, keys: ActKeys | None) -> None:
        """A chat message closed the card titled *title*."""
        self.entries.append((title, keys))

    def take(self) -> list[str]:
        """Each closed title once, in order. The list is then empty."""
        out = list(dict.fromkeys(t for t, _k in self.entries))
        self.entries = []
        return out


# ⚠️ The default is None, never a mutable object. A module-level object would
# be shared by each run and each org (orchestrator ``AGENTS.md`` rule 23).
_RUN_CLOSED_CARDS: _contextvars.ContextVar[ClosedCards | None] = _contextvars.ContextVar(
    "acb_closed_cards", default=None,
)


def open_closed_cards_for_run() -> _contextvars.Token[ClosedCards | None]:
    """Open a fresh record for the run that starts now. ``run_agent_stream``
    calls it beside ``crm_tools.open_asks_for_run``, and gives the token to
    :func:`release_closed_cards` in the same ``finally``. One object for the
    run, so a tool call in its own copy of the context still records."""
    return _RUN_CLOSED_CARDS.set(ClosedCards())


def release_closed_cards(token: _contextvars.Token[ClosedCards | None]) -> None:
    """Undo :func:`open_closed_cards_for_run`. A token of another context sets
    the default, so a record never leaks into the next run on this task."""
    try:
        _RUN_CLOSED_CARDS.reset(token)
    except ValueError:
        _RUN_CLOSED_CARDS.set(None)


class ApprovedActs:
    """The approved acts that ran in one reply (task 3595, PARK-LINE).

    Each entry is the title of a card that the member approved, whose tool
    then said at its own success site that the act ran (:func:`act_ran`). A
    park names them in one line (:func:`take_park_line`) as inert acts
    (:func:`card_act`), so the member hears what the reply made before it
    stopped at a card. The same title twice stays twice: two tasks are two
    acts."""

    __slots__ = ("acts",)

    def __init__(self) -> None:
        self.acts: list[str] = []

    def ran(self, title: str) -> None:
        """The act of the approved card titled *title* ran."""
        self.acts.append(str(title))

    def take(self) -> list[str]:
        """Each title in order. The list is then empty."""
        out, self.acts = self.acts, []
        return out


# ⚠️ The default is None, never a mutable object (orchestrator rule 23).
_RUN_APPROVED_ACTS: _contextvars.ContextVar[ApprovedActs | None] = _contextvars.ContextVar(
    "acb_approved_acts", default=None,
)

#: The title of the last card of this frame, or None. :func:`request_confirmation`
#: sets it as it sets :data:`_LAST_OUTCOME` to None (:func:`_open_card_frame`).
#: The gate wrapper of ``_tool_injection`` clears it before each tool call
#: (:func:`forget_card_marks`), so a title of an earlier call never names this
#: call's act.
_LAST_TITLE: _contextvars.ContextVar[str | None] = _contextvars.ContextVar(
    "acb_last_card_title", default=None)

#: True when the tool of THIS call said that the act of its last card ran
#: (:func:`act_ran`). A new card sets it to False, and so does the gate
#: wrapper before each call. The park line names an act ONLY on this proof:
#: the default is "not named", so a tool that never calls :func:`act_ran`
#: names nothing (task 3595, the redesign after two reviews).
_ACT_RAN: _contextvars.ContextVar[bool] = _contextvars.ContextVar(
    "acb_card_act_ran", default=False)


def _open_card_frame(title: str) -> None:
    """A new card of this frame, titled *title*: no act of it ran yet.
    :func:`request_confirmation` calls it on every card."""
    _LAST_TITLE.set(title)
    _ACT_RAN.set(False)


def act_ran() -> None:
    """The act of this call's card really ran (task 3595, PARK-LINE).

    A tool calls it at its SUCCESS SITE only: after the write succeeded and
    its receipt names what the write made (an id came back, each row of a
    batch landed). Never before the write, and never on a partial or a
    refused path. The park line of the reply then names the act, if the
    member approved the card. A tool that never calls it names nothing,
    which is the safe side. ``tests/unit/test_park_made_line.py`` holds the
    list of the tools that call it."""
    _ACT_RAN.set(True)


def open_approved_acts_for_run() -> _contextvars.Token[ApprovedActs | None]:
    """Open a fresh record of approved acts for the run that starts now.
    ``run_agent_stream`` calls it for a run that is not delegated, so a
    child run writes into its parent's record. It gives the token to
    :func:`release_approved_acts` in the same ``finally``."""
    return _RUN_APPROVED_ACTS.set(ApprovedActs())


def release_approved_acts(token: _contextvars.Token[ApprovedActs | None] | None) -> None:
    """Undo :func:`open_approved_acts_for_run`. None (a delegated run opened
    no record) does nothing. A token of another context sets the default."""
    if token is None:
        return
    try:
        _RUN_APPROVED_ACTS.reset(token)
    except ValueError:
        _RUN_APPROVED_ACTS.set(None)


def forget_card_marks() -> None:
    """Clear the title of the last card and the proof of its act. The gate
    wrapper calls it just before a tool runs, so only a card of that call,
    and only the success site of that call, names an act."""
    _LAST_TITLE.set(None)
    _ACT_RAN.set(False)


def note_approved_act() -> bool:
    """Record the act of this call's last card. True when it recorded.

    It records only on three proofs together: the member approved the card
    (:func:`last_card_outcome`), the tool said at its success site that the
    act ran (:func:`act_ran`), and the run has a record. The gate wrapper
    calls it after a normal return only, so a raise records nothing. It
    reads no result text: a text cannot prove an act."""
    holder = _RUN_APPROVED_ACTS.get()
    title = _LAST_TITLE.get()
    if holder is None or title is None or _LAST_OUTCOME.get() != CARD_APPROVED:
        return False
    if not _ACT_RAN.get():
        return False
    holder.ran(title)
    return True


# ── The act key of a card: the tool call that drew it ────────────────────────
#
# Review of task 3130: a title names no act. "Update this task?" is the title
# of each task, so a card for task 15 erased the line of task 12. The key is
# the tool and the arguments that name the act:
#
# * Each id, and the people of ``to``, are always in the key.
# * A call with no OBJECT id adds its identity arguments (:data:`IDENTITY_ARGS`):
#   a new lead is "Veena" or "Raj", a new task is its title. An id names an
#   object when the tool does not create one (:data:`_CREATE_VERBS`) and the
#   id is not a container (:data:`CONTAINER_IDS`, such as ``project_id``).
# * A batch tool shares its family with the single tool
#   (:data:`ACT_FAMILIES`), and each of its items is one key.
#
# Each error goes to the fail-closed side: a key that differs keeps the line.
# A renamed redraft of a new object keeps a line that is no longer true. A
# change to an object with an id never changes its key, so two changes to one
# task share a key, and an approved second change takes away the line of the
# first.

#: The arguments of a tool call that name a target and are not ids.
_TARGET_ARGS = frozenset({"to"})

#: The arguments that name a NEW object: what tells "lead Veena" from "lead
#: Raj". They count only in a call with no object id. A dict argument (a
#: Studio ``manifest``) gives the same keys one level down.
IDENTITY_ARGS = frozenset({
    "title", "name", "lead_name", "subject", "deal_name", "contact_name",
    "company_name", "account_name", "project_name", "app_name",
})

#: Ids of a place, never of the object that the act changes.
CONTAINER_IDS = frozenset({
    "account_id", "project_id", "parent_task_id", "parent_id", "folder_id",
    "mailbox_id", "workspace_id", "space_id", "pipeline_id", "board_id",
    "organization_id", "org_id",
})

#: A tool whose name holds one of these verbs makes a new object, so each of
#: its ids is a place (``log_activity`` on ``record_id``).
_CREATE_VERBS = frozenset({"create", "add", "log", "new", "make", "send"})

#: The batch tools, by name: the single tool of the family, the argument that
#: holds the items, and how one item reads. "json" is a JSON list of objects.
#: "ids" is a list of ids, each one ``id_arg`` of one item.
ACT_FAMILIES: dict[str, tuple[str, str, str, str]] = {
    "create_tasks": ("create_task", "tasks", "json", ""),
    "update_tasks": ("update_task", "changes", "json", ""),
    "bulk_update": ("update_task", "task_ids", "ids", "task_id"),
}

#: The single tools that a batch tool shares a family with.
_FAMILY_SINGLES = frozenset(f for f, _a, _k, _i in ACT_FAMILIES.values())

_CARD_CALL: _contextvars.ContextVar[ActKeys | None] = _contextvars.ContextVar(
    "acb_card_call", default=None,
)

#: HRD-22: the tool of the call that a card belongs to (:func:`card_call`),
#: so the late-approve grant tests the REAL tool and not the family head of
#: its act key (``bulk_update`` keys as ``update_task``). ⚠️ The default is
#: None, never a mutable object.
_CARD_TOOL: _contextvars.ContextVar[Any] = _contextvars.ContextVar(
    "acb_card_tool", default=None,
)

#: RESUME-1a: the bound arguments of the call that a card belongs to
#: (:func:`card_call`), by parameter name, for the stored call of the card
#: (``acb_skills.stored_call``). None for a delegation tool and for a call
#: whose arguments do not bind by name. ⚠️ The default is None, never a
#: mutable object.
_CARD_ARGS: _contextvars.ContextVar[dict[str, Any] | None] = _contextvars.ContextVar(
    "acb_card_args", default=None,
)


@_dataclass(frozen=True)
class PlainCard:
    """A plain confirmation card, as the late-approve grant reads it (HRD-22).

    The clipped title, detail and context, the facts that the tool bound
    (``whatsapp_acts.card_facts``), the act keys and the tool of the call, and
    *cut*: True when the gate clipped a field or the body holds a cut."""

    title: str
    detail: str
    context: str
    facts: dict[str, Any] | None
    keys: ActKeys | None
    tool: Any
    cut: bool


#: HRD-22: the plain card that waits on this frame, with its request id.
#: ``_block_on`` sets it around its wait, so ``orchestrator.pending_ask.park``,
#: which runs in that wait, reads the card it parks (:func:`waiting_card`).
#: ⚠️ The default is None, never a mutable object.
_WAITING_CARD: _contextvars.ContextVar[tuple[str, PlainCard] | None] = (
    _contextvars.ContextVar("acb_waiting_card", default=None))


def waiting_card(request_id: str) -> PlainCard | None:
    """The plain card *request_id* that waits on this frame, or None (HRD-22,
    ``acb_skills.late_approve``). Only a plain confirmation card is held: no
    rows, no reply form and no held send id. A card of another id gives None."""
    held = _WAITING_CARD.get()
    if held is None or held[0] != request_id:
        return None
    return held[1]


async def _late_approved(card: PlainCard) -> bool:
    """True when the member of this run approved this very card late, in this
    thread, and the grant is unused (HRD-22). It reads the grant once. Off, a
    miss and each fault give False, and the card shows as before."""
    try:
        from acb_skills.late_approve import take_grant

        return await take_grant(card)
    except Exception:  # fail closed: the card shows
        return False


async def _resume_yes(card: PlainCard | None) -> bool:
    """True when this card is the card of a stored call that the member
    approved late (RESUME-2a, ``acb_skills.stored_call.resume_answer``).
    Outside the scope of one stored call it is False at once. A fault gives
    False, and the card shows as before."""
    try:
        from acb_skills.stored_call import resume_answer

        return await resume_answer(card)
    except Exception:  # fail closed: the card shows
        return False


def _take_card_facts() -> dict[str, Any] | None:
    """The facts that the tool bound for this card
    (``whatsapp_acts.take_card_facts``), or None. A fault gives None."""
    try:
        from acb_skills.whatsapp_acts import take_card_facts

        return take_card_facts()
    except Exception:
        return None


def _body_cut(text: Any) -> bool:
    """True when a card body holds a cut (``card_body.is_cut``). A fault
    reads True, so a card that cannot be read takes no grant."""
    try:
        from acb_common.card_body import is_cut

        return bool(is_cut(text or ""))
    except Exception:
        return True


async def _late_approve_spent(card: PlainCard) -> None:
    """The member approved this card live (HRD-22): no stale twin of it may
    act again on a late approve. Off, it does nothing. Never raises."""
    try:
        from acb_skills.late_approve import note_approved

        await note_approved(card)
    except Exception:  # the answer stands
        return


def _bind_stored_call(request_id: str, card: PlainCard | None) -> bool:
    """Bind the stored call of the plain card *card* to *request_id*, BEFORE
    the card goes out (RESUME-1a, ``chat_run_continuity.md`` §4.12.4 item 1).

    ``acb_skills.stored_call.stored_call_of`` decides whether the card stores
    a call, and ``orchestrator.pending_ask.bind_call`` holds it by the request
    id, out of band. On path A the row is written in the executor's drain,
    which cannot read this frame's context, so a ContextVar would not reach
    it. A card with rows, a reply form or a held send id has no *card*. With
    ``CHAT_RESUME_ORGS`` off it binds nothing. True when bound. A fault binds
    nothing, and the card shows as before. Never raises."""
    if card is None:
        return False
    try:
        from acb_skills.stored_call import stored_call_of

        stored = stored_call_of(card, _CARD_ARGS.get())
        if stored is None:
            return False
        from orchestrator.pending_ask import bind_call

        return bool(bind_call(request_id, stored))
    except Exception:
        return False


def _unbind_stored_call(request_id: str) -> None:
    """Drop what :func:`_bind_stored_call` left for *request_id* (RESUME-1a).
    The wait of the card calls it on every way out, so nothing stays with
    ``CHAT_DURABLE_ASKS`` off. Never raises."""
    try:
        from orchestrator.pending_ask import unbind_call

        unbind_call(request_id)
    except Exception:
        return


def _is_id_arg(name: str) -> bool:
    return name == "id" or name.endswith(("_id", "_ids"))


def _norm(value: Any) -> str:
    return " ".join(str(value).split()).lower()


def _key_value(value: Any) -> Any:
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(sorted(_norm(v) for v in value))
    return _norm(value)


def _given(value: Any) -> bool:
    return value not in (None, "", [], (), {}) and value is not False


def _creates(name: str) -> bool:
    head, _, rest = str(name).lower().partition("_")
    return bool({head, rest.partition("_")[0]} & _CREATE_VERBS)


def _identity(arguments: dict[str, Any]) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    for k, v in arguments.items():
        if k in IDENTITY_ARGS and _given(v):
            out.append((k, _norm(v)))
        elif isinstance(v, dict):
            out.extend((f"{k}.{ik}", _norm(iv)) for ik, iv in v.items()
                       if ik in IDENTITY_ARGS and _given(iv))
    return out


def act_key(module: str, name: str, arguments: dict[str, Any]) -> tuple[Any, ...] | None:
    """The act key of one act: who does it, and its targets. None with no name.

    The head is the family for a tool of :data:`ACT_FAMILIES`, else the
    module and the tool. The targets are each id and ``to``, and, in a call
    with no object id, the identity arguments (:data:`IDENTITY_ARGS`)."""
    if not name:
        return None
    args = {str(k): v for k, v in (arguments or {}).items()}
    targets = [(k, _key_value(v)) for k, v in args.items()
               if (_is_id_arg(k) or k in _TARGET_ARGS) and _given(v)]
    object_id = not _creates(name) and any(
        _is_id_arg(k) and k not in CONTAINER_IDS and _given(v) for k, v in args.items())
    if not object_id:
        targets.extend(_identity(args))
    head = ("family", name) if name in _FAMILY_SINGLES else (module, name)
    return (*head, tuple(sorted(targets)))


def _batch_items(spec: tuple[str, str, str, str], arguments: dict[str, Any]) -> list[dict[str, Any]]:
    """The items of one batch call, each with the batch's own arguments. A
    value that does not read gives no item."""
    _family, field, kind, id_arg = spec
    raw = arguments.get(field)
    shared = {k: v for k, v in arguments.items() if k != field}
    if kind == "ids":
        values = raw if isinstance(raw, (list, tuple)) else _re.split(r"[\s,]+", str(raw or ""))
        return [{**shared, id_arg: v} for v in values if str(v).strip()]
    try:
        items = _json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    if not isinstance(items, list):
        return []
    return [{**shared, **item} for item in items if isinstance(item, dict)]


def act_keys(module: str, name: str, arguments: dict[str, Any]) -> ActKeys | None:
    """The act keys of one tool call: one key, or one key for each item of a
    batch tool (:data:`ACT_FAMILIES`). None when no key reads."""
    spec = ACT_FAMILIES.get(name)
    if spec is None:
        key = act_key(module, name, arguments)
        return frozenset({key}) if key else None
    keys = {act_key(module, spec[0], item) for item in _batch_items(spec, arguments)}
    keys.discard(None)
    return frozenset(keys) or None


@_contextlib.contextmanager
def card_call(fn: Any, args: tuple[Any, ...], kwargs: dict[str, Any], *,
              keyless: bool = False) -> _Iterator[None]:
    """Name the tool call that a card of this call belongs to (task 3130).

    ``orchestrator._tool_injection`` opens it around each tool call that it
    gates, beside ``whatsapp_acts.tool_call``. A nested call opens its own,
    so a card reads the innermost call. *keyless* (a delegation tool) opens
    a scope with no key, so a card of a child run never takes the key of
    the call that started the child. A fault gives no key. Never raises.

    RESUME-1a: it also holds the bound arguments of the call (``_CARD_ARGS``),
    for the stored call of a card. A delegation tool holds none."""
    keys: ActKeys | None = None
    arguments: dict[str, Any] | None = None
    if not keyless:
        try:
            import inspect as _inspect

            try:
                signature = _inspect.signature(fn)
                bound = dict(signature.bind_partial(*args, **kwargs).arguments)
                arguments = _by_name(signature, bound)
            except (TypeError, ValueError):
                bound = {} if args else dict(kwargs)
                arguments = None if args else dict(kwargs)
            keys = act_keys(str(getattr(fn, "__module__", "") or ""),
                            str(getattr(fn, "__name__", "") or ""), bound)
        except Exception:
            keys = None
    token = _CARD_CALL.set(keys)
    tool_token = _CARD_TOOL.set(None if keyless else fn)
    args_token = _CARD_ARGS.set(None if keyless else arguments)
    # Task 3594: a new frame for this call, and no approved card of an
    # earlier call. A send of this call counts only after a card of this call.
    frame_token = _CARD_FRAME.set(object())
    approved_token = _LAST_APPROVED.set(None)
    try:
        yield
    finally:
        try:
            _LAST_APPROVED.reset(approved_token)
        except ValueError:
            _LAST_APPROVED.set(None)
        try:
            _CARD_FRAME.reset(frame_token)
        except ValueError:
            _CARD_FRAME.set(None)
        try:
            _CARD_ARGS.reset(args_token)
        except ValueError:
            _CARD_ARGS.set(None)
        try:
            _CARD_TOOL.reset(tool_token)
        except ValueError:
            _CARD_TOOL.set(None)
        try:
            _CARD_CALL.reset(token)
        except ValueError:
            _CARD_CALL.set(None)


def _by_name(signature: Any, bound: dict[str, Any]) -> dict[str, Any] | None:
    """*bound* when each value binds a named parameter, or None (RESUME-1a).

    A ``*args`` or ``**kwargs`` value cannot go back to the tool by name, so
    such a call stores no call."""
    import inspect as _inspect

    star = (_inspect.Parameter.VAR_POSITIONAL, _inspect.Parameter.VAR_KEYWORD)
    params = signature.parameters
    if any(params[name].kind in star for name in bound if name in params):
        return None
    return dict(bound)


def _card_opened(keys: ActKeys | None) -> None:
    holder = _RUN_CLOSED_CARDS.get()
    if holder is not None:
        holder.opened(keys)


def _card_closed_by_message(title: str, keys: ActKeys | None) -> None:
    holder = _RUN_CLOSED_CARDS.get()
    if holder is not None:
        holder.closed(title, keys)


#: The characters that markdown or a link reads, and the fence marks. An
#: underscore is apart (:func:`_edge_underscores`): inside a word it is part
#: of an address, and GFM never reads it as emphasis there.
_INERT_DROP = _re.compile(r"[\[\]()<>*`#!~|\\«»]")

#: A run of slashes after a colon: "https://", "https:////".
_SCHEME_SLASHES = _re.compile(r":/+")

#: "www." that a GFM renderer links with no scheme.
_WWW = _re.compile(r"(?i)\bwww\.")

#: The longest act in the line, in characters.
ACT_MAX = 120


def _edge_underscores(text: str) -> str:
    """*text* with each underscore that can open or close emphasis removed.
    An underscore between two letters or digits stays: ``john_doe@a.test``."""
    def keep(m: Any) -> str:
        s, e = m.start(), m.end()
        inside = s > 0 and e < len(text) and text[s - 1].isalnum() and text[e].isalnum()
        return m.group(0) if inside else ""

    return _re.sub(r"_+", keep, text)


def card_act(title: str) -> str:
    """The act of a card, from its title, as INERT text (task 3130).

    "Reply to kim@a.test?" gives "reply to kim@a.test". A title can hold a
    record name, a display name or an address that a stranger wrote. So no
    markdown or link character stays, an underscore stays only inside a
    word, a line break is a space, slashes after a colon go, "www." loses
    its dot, and no fence mark stays: the line puts the act in « ». At most
    :data:`ACT_MAX` characters. No words give "the act on the card"."""
    import unicodedata as _ud

    text = "".join(
        " " if ch in "\r\n\t" else ("" if _ud.category(ch) in ("Cc", "Cf") else ch)
        for ch in str(title or "")
    )
    text = _INERT_DROP.sub("", text)
    text = _edge_underscores(_SCHEME_SLASHES.sub(":", text))
    text = _WWW.sub(lambda m: str(m.group(0))[:3] + " ", text)
    text = " ".join(text.split()).rstrip("?.:;, ").strip()
    if not text:
        return "the act on the card"
    first, _, rest = text.partition(" ")
    if str(first)[:1].isupper() and first[1:].islower():
        # "Reply" reads as "reply". A name in capitals, such as "CRM", stays.
        first = first.lower()
    text = f"{first} {rest}".strip()
    if len(text) > ACT_MAX:
        text = str(text)[: ACT_MAX - 1].rstrip() + "…"
    return text


def closed_card_line(titles: list[str]) -> str:
    """The line that ends the answer of a run whose write cards a chat message
    closed (task 3130). Empty for no title. Each act comes from the card's
    own title (:func:`card_act`), in a « » fence. The words hold in a shared
    room too, where another member's message can close the card."""
    acts = list(dict.fromkeys(f"«{card_act(t)}»" for t in titles or []))
    if not acts:
        return ""
    if len(acts) == 1:
        return (f"Not done: {acts[0]}. The card closed when a new message came in. "
                "Say 'do it' to get it back.")
    return (f"Not done: {_listed(acts)}. The cards closed when a new message came in. "
            "Say 'do it' to get them back.")


def _listed(items: list[str]) -> str:
    """"a", "a and b", or "a, b, and c"."""
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + f", and {items[-1]}"


#: The lead of the park line (task 3595).
PARK_LINE_LEAD = "Approved and run in this reply"


def park_line(acts: list[str], waiting: str = "") -> str:
    """The line of a parked reply that ran approved acts (task 3595).

    Empty for no act. Each act is inert text (:func:`card_act`) in one « »
    fence. *waiting* is the question of the card that parked. The words are
    history, so they stay true after a late Approve of that card. They have
    no word "done", no link and no id."""
    fenced = [f"«{card_act(a)}»" for a in acts or []]
    if not fenced:
        return ""
    stop = (f"This reply stopped at the card «{card_act(waiting)}» to wait for your answer."
            if str(waiting or "").strip()
            else "This reply stopped at a card to wait for your answer.")
    return f"{PARK_LINE_LEAD}: {_listed(fenced)}. {stop}"


def take_park_line(waiting: str = "") -> str:
    """The park line of this run's approved acts, once (:func:`park_line`).
    ``pending_ask.park`` sends it after the "Not done" line and before its
    ``RUN_FINISHED``. Empty when the run has no record or no act."""
    holder = _RUN_APPROVED_ACTS.get()
    if holder is None:
        return ""
    return park_line(holder.take(), waiting)


def take_closed_card_line() -> str:
    """The line of this run's closed cards, once (:func:`closed_card_line`).

    The executor takes it before it saves the native session, and sends it
    as the last text of the answer, just before ``RUN_FINISHED``. A parked
    run sends it before its own ``RUN_FINISHED`` (``pending_ask.park``).
    Empty when the run has no record, or no closed card."""
    holder = _RUN_CLOSED_CARDS.get()
    if holder is None:
        return ""
    return closed_card_line(holder.take())


def closed_card_text_events(line: str) -> list[dict[str, Any]]:
    """The chat events of *line*: one text message, or none. One delta, as
    the CRM note, so no word chunk leaves a space after the line."""
    if not line:
        return []
    import uuid as _uuid

    mid = _uuid.uuid4().hex
    return [
        {"type": "TEXT_MESSAGE_START", "messageId": mid, "role": "assistant"},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": mid, "delta": "\n\n" + line},
        {"type": "TEXT_MESSAGE_END", "messageId": mid},
    ]


# ── PERM-1: name each skipped call of a connected system (task 5527) ────────
#
# The report of 2026-12-07: two Zoho Books searches got no approval, so they
# never ran, and the answer gave no notice. With ``PERM_READ_GRANT_ORGS`` on,
# the gate of the MCP and API tools and the HRD-1d answer record each call
# that did not run, and the SERVER, not the model, ends the answer with one
# line. The line goes through the run-end seam of task 3130
# (``executor._take_card_line``). Fence: tests/unit/test_perm_read_grant.py.

#: Why a call of a connected system did not run. A closed list.
SKIP_NOT_APPROVED = "not approved"
SKIP_REFUSED = "refused"
SKIP_HELD_AFTER_MAIL = "held, because this chat read email"
SKIP_REASONS = (SKIP_NOT_APPROVED, SKIP_REFUSED, SKIP_HELD_AFTER_MAIL)
#: The most calls that one line names. The rest are counted.
SKIP_LINE_MAX = 5
#: The most characters of one name in the line.
SKIP_NAME_CHARS = 80
_SKIP_NAME_DROP = _re.compile(r"[^A-Za-z0-9 _.\-]")


def _skip_name(name: Any) -> str:
    """*name* with each character that is not a letter, a digit, a space,
    ``_``, ``.`` or ``-`` left out, and cut. A tool name of a server is the
    server's text, so the line never shows a fence mark or a new line. A cut
    name ends with an ellipsis (:func:`clip_words`)."""
    text = " ".join(_SKIP_NAME_DROP.sub("", str(name or "")).split())
    return clip_words(text, SKIP_NAME_CHARS)


def note_skipped_call(name: Any, why: str) -> bool:
    """Record that the call *name* of a connected system did not run, for the
    line of :func:`take_skipped_call_line`. *why* is a code of
    :data:`SKIP_REASONS`. True when the run's record took it. A run with no
    record (a batch run, a step, a frame with no run) records nothing. The
    caller checks the flag. Never raises."""
    try:
        holder = _RUN_CLOSED_CARDS.get()
        shown = _skip_name(name)
        if holder is None or not shown or why not in SKIP_REASONS:
            return False
        if (shown, why) not in holder.skipped:
            holder.skipped.append((shown, why))
        return True
    except Exception:  # a line is never worth a failed call
        return False


def skipped_call_line(entries: list[tuple[str, str]]) -> str:
    """The line that ends the answer of a run with skipped calls. Empty for
    none. Each call is in a « » fence, with why it did not run."""
    if not entries:
        return ""
    shown = [f"«{name}» ({why})" for name, why in entries[:SKIP_LINE_MAX]]
    more = len(entries) - SKIP_LINE_MAX
    if more > 0:
        shown.append(f"{more} more")
    if len(entries) == 1:
        return (f"Not run: {shown[0]}. This answer does not include what that call "
                "would read or do.")
    return (f"Not run: {_listed(shown)}. This answer does not include what those calls "
            "would read or do.")


def take_skipped_call_line() -> str:
    """The line of this run's skipped calls, once (:func:`skipped_call_line`).
    Empty when the run has no record, or no skipped call."""
    holder = _RUN_CLOSED_CARDS.get()
    if holder is None or not holder.skipped:
        return ""
    entries, holder.skipped = list(holder.skipped), []
    return skipped_call_line(entries)


class ReplyAnswer:
    """The member's answer to a reply card: the exact text, and its parse.

    ``answer`` is what the member's browser posted. The tool hands it to the
    gateway unchanged, and the gateway checks it against its own record
    (``reply_card.take_reply_answer``). ``responder`` is the gateway's
    session email of the member who answered.
    """

    __slots__ = ("answer", "choice", "request_id", "responder", "thread_id")

    def __init__(self, request_id: str, answer: str, choice: Any, responder: str,
                 thread_id: str = "") -> None:
        self.request_id = request_id
        self.answer = answer
        self.choice = choice
        self.responder = responder
        #: The thread that owns the card: the key of the gateway's record.
        self.thread_id = thread_id


class RowsAnswer:
    """The member's answer to a held send card (``email_app_master_plan.md`` §21).

    ``answer`` is the exact text that the member's browser posted, and
    ``ticked`` is its parse against the rows that the card offered. The tool
    hands ``answer`` to the gateway unchanged, and the gateway checks it
    against its own record and its own rows. ``request_id`` is the card id
    that the gateway minted. It is falsy when no row is ticked.
    """

    __slots__ = ("answer", "request_id", "responder", "thread_id", "ticked")

    def __init__(self, request_id: str, answer: str, ticked: frozenset[str],
                 responder: str, thread_id: str = "") -> None:
        self.request_id = request_id
        self.answer = answer
        self.ticked = ticked
        self.responder = responder
        #: The thread that owns the card: the key of the gateway's record.
        self.thread_id = thread_id

    def __bool__(self) -> bool:
        return bool(self.ticked)


#: A card id that the gateway minted: 32 lower-case hex digits.
_CARD_ID_RE = _re.compile(r"[0-9a-f]{32}")


#: The wait of a card when the caller sets no ``timeout_s``, in seconds.
CARD_WAIT_S = 3600


def card_wait_s(timeout_s: object) -> float:
    """The wait of one card: :data:`CARD_WAIT_S` for ``None``, else *timeout_s*.

    SBX-3b (``agent_sandbox.md`` §12.5 decision 8). The watcher of a held
    batch passes the time left to the deadline of its batch. A value of 0 or
    less gives 0, so the card times out at once. A bool, a value that is not a
    number, NaN or an infinity raises ``ValueError``: a NaN wait never ends.
    """
    if timeout_s is None:
        return float(CARD_WAIT_S)
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
        raise ValueError("timeout_s is a number of seconds")
    wait = float(timeout_s)
    if wait != wait or wait in (float("inf"), float("-inf")):
        raise ValueError("timeout_s is a finite number of seconds")
    return max(wait, 0.0)


def _check_card_args(request_id: str | None, with_answer: bool, rows: Any) -> bool:
    """Check the two arguments of a held send card (§21), and give
    ``with_answer`` as a bool. A bad one is a programming error of the
    calling tool, so it raises ``ValueError`` before any card is drawn."""
    if request_id is not None and not _CARD_ID_RE.fullmatch(str(request_id)):
        raise ValueError("request_id is a card id that the gateway minted")
    if with_answer and rows is None:
        raise ValueError("with_answer needs rows")
    return bool(with_answer)


def _card_id(request_id: str | None, pending: Any) -> str | None:
    """The card id that the caller named, or None to mint one. An id that a
    waiting card already holds raises, because two cards on one id would
    share one answer."""
    if request_id is None:
        return None
    if request_id in pending:
        raise ValueError("a card with this id already waits")
    return request_id


def _was_parked(request_id: str) -> bool:
    """True when the run parked this card (WS-51 S2). It must stay open."""
    try:
        from orchestrator.pending_ask import was_parked  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return False
    return was_parked(request_id)


def _resolved_event(request_id: str, answer: str) -> dict:
    return {
        "type": "CUSTOM",
        "name": CONFIRMATION_RESOLVED,
        "value": {"request_id": request_id, "answer": answer},
    }


def confirmation_channel_open() -> bool:
    """True when this run has a channel that can show a card to a member.

    It reads the two channels that :func:`request_confirmation` tries: path A
    (``_active_run_queue``) and path C (the relay thread). A tool reads it
    AFTER a denial, to tell a refusal from a run with no live chat (WS-17
    EM-T13a). A tool may also read it BEFORE a card, to choose a narrower
    act that writes less. One reader reads it before a card to choose a
    card in place of a refusal: ``profile_tools._card_channel`` (WS-63
    PZ-32, behind ``ASSISTANT_PROFILE_CARD_WRITES_ORGS``). True there asks
    the member a card for a value that they did not type. It never approves
    a write. ``request_confirmation`` stays the one gate, and it fails
    closed, so a drift here can change a message, ask a card or skip a
    write, and never writes with no approve.
    A run inside :func:`refuse_cards` has no channel (WS-47 WAC-3).
    """
    if cards_refused():
        return False
    try:
        from orchestrator.executor import (
            _active_run_queue,
            resolve_relay_thread_id,
        )
        if _active_run_queue.get(None) is not None:
            return True
        return bool(resolve_relay_thread_id())
    except Exception:
        return False


def _whatsapp_run() -> bool:
    """True for a run of the WhatsApp channel, which draws no card. A fault
    reads True, so a reply form fails closed (EM-CR)."""
    try:
        from acb_skills.whatsapp_ui import current_run
    except ImportError:
        return False
    try:
        return current_run() is not None
    except Exception:
        return True


def reply_card_channel_open() -> bool:
    """True when this run can show the reply card (EM-CR): a card channel
    (:func:`confirmation_channel_open`) and no WhatsApp run. The reply tool
    asks it BEFORE it drafts, so a run with no card drafts, saves and sends
    nothing.

    H-391: a WhatsApp run with writes on is a reply path too. Its card parks
    for the member's reply code (:func:`_whatsapp_email_path`)."""
    if _whatsapp_email_path():
        return True
    return confirmation_channel_open() and not _whatsapp_run()


def rows_card_channel_open() -> bool:
    """True when this run can draw a card with checkbox rows that the member
    ticks (task 3977): a card channel (:func:`confirmation_channel_open`) and
    no WhatsApp run, whose reply code approves no rows card of ``manage_inbox``."""
    return confirmation_channel_open() and not _whatsapp_run()


def edit_card_channel_open() -> bool:
    """True when this run can show a card that the member EDITS (§18.10):
    ``EMAIL_EDIT_CARD_ORGS`` names the run's organization
    (``reply_card.edit_card_on``), a card channel is open
    (:func:`confirmation_channel_open`), and the run is not of WhatsApp.

    With the flag off, a new mail shows the cards of before, exactly. A
    WhatsApp run draws no card to edit, so a new mail there keeps the card
    of before, which parks for the member's reply code (H-391). A run with no
    channel keeps it too, and that card fails closed. A fault reads False."""
    try:
        from acb_skills.reply_card import edit_card_on

        return edit_card_on() and confirmation_channel_open() and not _whatsapp_run()
    except Exception:
        return False


def task_edit_card_channel_open() -> bool:
    """True when this run can show the card of a new task that the member
    EDITS (``projects_ai_chat.md`` §32, EAC-1): ``PROJECT_EDIT_CARD_ORGS``
    names the run's organization (``task_card.task_edit_card_on``), a card
    channel is open (:func:`confirmation_channel_open`), and the run is not of
    WhatsApp. The tool checks a held chat itself, before it asks.

    Off, the card is the card of before, exactly. A WhatsApp run parks the
    act for the member's Confirm (WAC-4), with no card. A fault reads False."""
    try:
        from acb_skills.task_card import task_edit_card_on

        return task_edit_card_on() and confirmation_channel_open() and not _whatsapp_run()
    except Exception:
        return False


def plan_card_channel_open() -> bool:
    """True when this run can show the plan card that the member EDITS
    (``project_management_app.md`` §13.10.7, EM-5): ``PROJECTS_PLAN_VIEW_ORGS``
    names the run's organization (``plan_view_flag.plan_view_on``), a card
    channel is open, and the run is not of WhatsApp. The tool checks a held
    chat itself. A fault reads False."""
    try:
        from acb_common.plan_view_flag import plan_view_on

        return plan_view_on() and confirmation_channel_open() and not _whatsapp_run()
    except Exception:
        return False


def _is_plan_form(form: Any) -> bool:
    """True for the form of a plan card (``plan_edit_card``, EM-5)."""
    return isinstance(form, dict) and form.get("kind") == "plan"


def _task_edit_form(edit: dict | None, rows: list[dict] | None, reply: dict | None,
                    with_answer: bool, request_id: str | None,
                    member: str) -> dict | None:
    """The edit form of a card (EAC-1), checked, or None for the card of before.

    A bad form, or a form beside rows, a reply form or a held send id, is a
    programming error of the calling tool, so it raises ``ValueError`` before
    any card is drawn. The form is dropped, and the card is the card of
    before, when :func:`task_edit_card_channel_open` is False or no member is
    bound (``responder``). Only the run's own member may edit the values."""
    if edit is None:
        return None
    if rows is not None or reply is not None or with_answer or request_id is not None:
        raise ValueError("an edit form goes on a plain card only")
    if _is_plan_form(edit):
        from acb_skills.plan_edit_card import clean_plan_form

        plan = clean_plan_form(edit)
        shows = run_member_address(member) is not None and plan_card_channel_open()
        return plan if shows else None
    from acb_skills.task_card import clean_task_edit_form

    form = clean_task_edit_form(edit)
    if run_member_address(member) is None or not task_edit_card_channel_open():
        return None
    return form


def _whatsapp_email_path() -> bool:
    """True in a WhatsApp run with writes on, where an email card can park
    for a reply code or take the yes of one (H-391). A fault reads False."""
    try:
        from acb_skills.whatsapp_ui import current_run

        run = current_run()
    except Exception:
        return False
    return run is not None and bool(getattr(run, "writes", False))


#: The answer of :func:`_whatsapp_email_answer` that leaves the card to the gate.
_NOT_EMAIL = object()


async def _whatsapp_email_answer(title: str, detail: str, context: str,
                                 rows: list[dict] | None, reply: dict | None,
                                 request_id: str | None, with_answer: bool,
                                 cut: bool = False) -> Any:
    """``acb_skills.whatsapp_acts.answer_email_card``, or :data:`_NOT_EMAIL`.

    H-391: an email card of a WhatsApp run parks for the member's reply code,
    or takes the yes of the code that approved it. A fault is no answer from
    here, so the card goes to the gate below, which denies inside
    ``refuse_cards``. It fails closed."""
    if not _whatsapp_email_path():
        return _NOT_EMAIL
    try:
        from acb_skills.whatsapp_acts import NOT_EMAIL, answer_email_card

        answer = await answer_email_card(title, detail, context, rows, reply,
                                         request_id, with_answer, cut=cut)
    except Exception:
        return _NOT_EMAIL
    return _NOT_EMAIL if answer is NOT_EMAIL else answer


def _whatsapp_answer(title: str, detail: str, context: str,
                     rows: list[dict] | None) -> bool | frozenset[str] | None:
    """``acb_skills.whatsapp_acts.answer_card``, or None (WS-47 WAC-4).

    A card with rows gets an empty set, never an approval. A fault here is
    no answer, so the card falls to the gate, which denies inside
    ``refuse_cards``. It fails closed.
    """
    try:
        from acb_skills.whatsapp_acts import answer_card
        answer = answer_card(title, detail, context, rows)
    except Exception:
        return None
    if answer is None:
        return None
    return frozenset() if rows is not None else answer


async def request_confirmation(
    title: str, detail: str = "", context: str = "",
    non_interactive_default: str = "deny",
    rows: list[dict] | None = None,
    fenced: bool | None = None,
    reply: dict | None = None,
    close_on_steer: bool | None = None,
    request_id: str | None = None,
    with_answer: bool = False,
    responder: str | None = None,
    edit: dict | None = None,
    earlier: dict | None = None,
    timeout_s: float | None = None,
    plan: dict | None = None,
) -> bool | frozenset[str] | ReplyAnswer | RowsAnswer | TaskEdit | PlanEdit | _Revised | None:
    """Emit a HITL confirmation card and BLOCK until the user approves/rejects.

    Renders a ``ConfirmationCard`` inline in the chat with Approve / Reject
    buttons and parks the agent on a Future (same blocking mechanism as
    :func:`ask_questions`).  Use this to gate an outward-facing or irreversible
    action — e.g. before actually sending an email.

    Args:
        title: short card heading, e.g. ``"Send this email?"``.
        detail: one-line summary, e.g. ``"To a@b.com · Subject: Hi"``.
        context: longer preformatted body shown in a scrollable block
            (e.g. the email body the user is about to send).
        non_interactive_default: what happens when there is NO channel to
            deliver the card (a non-interactive/automated run).  The default
            ``"deny"`` FAILS CLOSED — destructive actions never auto-approve
            without a human (HH-2, OWASP LLM06 excessive agency).  Pass
            ``"approve"`` ONLY for reversible actions where automation must
            proceed unattended.
        rows: optional ``[{id, label, hint, checked}]``. The card draws one
            checkbox per row, ticked when ``checked``, and Approve then
            names the ticked ids (:func:`ticked_rows`). With no rows the
            card, its event and its answer are exactly as before.
        fenced: ``True`` when the card's text wraps member values in
            «guillemets» (``skill_projects.client.data``). The client then
            draws each fenced value as a token, without the marks. With no
            flag the client draws the text exactly as sent, so an email body
            that holds a real « » keeps it. ``None`` leaves the event as it
            was.
        reply: optional reply form (:func:`clean_reply_form`, EM-CR). The
            card draws the form, and its Approve carries the member's choice
            and body. Neither ``rows`` nor the WhatsApp profile goes with it:
            a run with no card, a WhatsApp run included, gets ``None`` at
            once, whatever ``non_interactive_default`` says. A form with
            ``kind: "new"`` is the card of a new mail (§18.10), and only a
            new-mail answer (``reply_card.parse_new_mail_answer``) approves it.
        close_on_steer: close the card when the member writes in the chat
            while it waits, and give :data:`REVISED` (:data:`REVISED_ROWS`
            with ``rows``). On by default for a
            reply form. A send card turns it on, so "make it shorter" changes
            the mail instead of waiting behind the old card.
        request_id: the card id that the gateway minted for a held send
            card (§21), 32 lower-case hex digits. The card takes it as its
            ``request_id``, so the record of the answer and the gateway's
            record of the rows share one key. Any other value raises
            ``ValueError``. ``None`` mints an id, as before.
        with_answer: with ``rows``, give a :class:`RowsAnswer` (the exact
            text of the answer, its ticked ids and the card's thread) in
            place of the set of ids. ``None`` on no approval.
        plan: the sections of a Studio plan card (``studio_plan_card.plan_card_data``).
            The client draws them in place of ``context``. ``None`` leaves the event as it was.
        responder: the run's own member, from the run binding and never
            from input (WS-63 PZ-32). An answer then counts only when the
            gateway's session member who answered (``responder`` of the
            answer, which ``/agent/respond-input`` takes from the session)
            is this member. Any other answer, and an answer with no
            responder, is a REJECT. ``None`` binds no member, as before.
            The WhatsApp profile path is not a card answer, and its own
            gate binds the member (``whatsapp_acts``).
        edit: optional edit form of a new task
            (``task_card.create_task_form``, ``projects_ai_chat.md`` §32,
            EAC-1). It goes on a plain card only, and it needs
            ``responder``. The card draws the values as a form. A plain
            ``APPROVE`` approves the original values. Only
            ``task_card.parse_task_edit_answer`` reads an edited answer, and
            any other shape is a REJECT. With ``PROJECT_EDIT_CARD_ORGS`` off,
            in a WhatsApp run, with no channel and with no ``responder``, the
            form is dropped, and the card is the card of before.
            EM-5: a form of the kind ``plan`` (``plan_edit_card``) draws a
            plan of milestones. Its flag is ``PROJECTS_PLAN_VIEW_ORGS``, and an
            edited answer is a ``plan_edit_card.PlanEdit``.
        earlier: task 3978 (§18.13.1), a plain card only: ``{"earlier":
            line, "earlier_effect": sentence}`` (:func:`clean_earlier`). The
            card's Reject then asks "Keep the earlier draft, or delete it?"
            on the same card. :data:`DELETE_EARLIER_ANSWER` is a decline, and
            :func:`earlier_draft_choice` then says "delete". A card with
            rows, a reply form, an edit form or a held send id drops it.
            ``None`` is the card of before.
        timeout_s: the wait of the card, in seconds (SBX-3b, ``agent_sandbox.md``
            §12.5 decision 8). ``None`` keeps :data:`CARD_WAIT_S`. At the end
            of the wait the card closes, and :func:`last_card_outcome` gives
            :data:`CARD_TIMED_OUT`. A value of 0 or less closes the card at
            once. A value that is not a finite number raises ``ValueError``
            before any card shows.

    Returns:
        With no ``rows``: ``True`` if the user approved, ``False`` if they
        rejected or did not respond.  When no delivery channel exists,
        returns ``True`` only if ``non_interactive_default="approve"`` was
        explicitly passed.

        With ``rows``: the ``frozenset`` of the ticked row ids, each one an
        id the card offered. It is EMPTY, and so falsy, when the member did
        not approve, or when the answer named an id the card did not offer.

        With ``close_on_steer``, a card that a chat message of the member
        closed gives :data:`REVISED`, or :data:`REVISED_ROWS` with ``rows``.
        Both are falsy, and :func:`is_revised` tells them from a decline.

        In a run with no person present (AUTO-7a) it denies first, before
        every path, whatever ``non_interactive_default`` says. A denial is
        ``False``, an empty ``frozenset`` with ``rows``, and ``None`` with
        ``reply`` or ``with_answer``.

        Inside :func:`refuse_cards` (WS-47 WAC-3) it denies at once, before
        any channel is tried, whatever ``non_interactive_default`` says.
        One exception comes first (WS-47 WAC-4): the WhatsApp profile parks
        an allowed act and answers False, or answers the Confirm of a parked
        act (``acb_skills.whatsapp_acts.answer_card``).

        With ``reply``: a :class:`ReplyAnswer` when the member pressed Send
        or Save to Drafts, and ``None`` for Discard, a timeout, an answer
        that is not a reply answer, and a run with no card.

        With ``edit``: a ``task_card.TaskEdit`` when the member approved
        edited values, ``True`` for a plain ``APPROVE`` (the original
        values), and ``False`` for each other answer, as a plain card.

        HRD-7: the answer stays as above. :func:`last_card_outcome` then
        gives WHY, as a key of :data:`CARD_OUTCOMES`: approved, declined,
        timed out, closed by your message, no card, or another member
        answered. A raise (a park, a stop) records no outcome.
    """
    _LAST_OUTCOME.set(None)
    _LATE_YES.set(False)
    # Task 3978: the choice of an earlier card is never the choice of this one.
    _EARLIER_CHOICE.set("")
    # WT-6a: a card of an earlier call is never the card of this one. A path
    # with no chat card (WhatsApp, no channel) leaves this None.
    _APPROVED_CARD.set(None)
    # CO-17: a new card ends the hold on the link slot of an earlier one.
    _LAST_APPROVED.set(None)
    # Task 7408: a hidden character of a name shows as U+FFFD on every card,
    # so it turns no line around. The length stays, because each caller has
    # measured its text before this line.
    title, detail, context = (_card_seen(t) for t in (title, detail, context))
    _title = str(title or "Confirm action").strip()[:120]
    # Task 3595: the title of this card, beside its outcome, on every way
    # out, and no proof yet that its act ran (:func:`act_ran`).
    _open_card_frame(_title)
    _detail = str(detail or "").strip()[:500]
    _context = str(context or "").strip()[:4000]
    #: True when a field lost text to the clip above.
    _clipped = (len(str(title or "").strip()) > len(_title)
                or len(str(detail or "").strip()) > len(_detail)
                or len(str(context or "").strip()) > len(_context))
    #: HRD-22: the ids that the tool bound for this card. Read on each card,
    #: so they never reach a later one.
    _facts = _take_card_facts()
    _rows = clean_card_rows(rows)
    _reply = clean_reply_form(reply)
    _with_answer = _check_card_args(request_id, with_answer, _rows)
    #: SBX-3b: the wait of this card, in seconds.
    _wait_s = card_wait_s(timeout_s)
    #: EAC-1: the edit form of a new task, or None for the card of before.
    _edit = _task_edit_form(edit, _rows, _reply, _with_answer, request_id,
                            str(responder or "").strip().lower())
    #: Task 3978: the earlier-draft question of a plain card, or {}.
    _earlier = (clean_earlier(earlier) if earlier is not None and _rows is None
                and _reply is None and _edit is None and not _with_answer
                and request_id is None else {})
    if _no_person_present():
        # AUTO-7a: before every path, the WhatsApp paths too. A run with no
        # person cannot ask anyone, and no argument of a tool changes that.
        if _reply is not None or _with_answer:
            return _noted(CARD_NOT_SHOWN, None)
        return _noted(CARD_NOT_SHOWN, frozenset() if _rows is not None else False)
    # H-391: an email card in a WhatsApp run parks for the member's reply
    # code, or takes the yes of the code that approved it. Anything else
    # goes on below, as before.
    _email = await _whatsapp_email_answer(
        _title, _detail, _context, _rows, _reply, request_id, _with_answer,
        cut=_clipped)
    if _email is not _NOT_EMAIL:
        if _email:
            await _record_approved_card(None)
        return _noted(CARD_APPROVED if _email else CARD_NOT_SHOWN, _email)
    if _reply is not None:
        if _rows is not None:
            raise ValueError("a card has rows or a reply form, never both")
        # No WhatsApp profile and no default: a reply needs the card.
        if cards_refused() or _whatsapp_run():
            return _noted(CARD_NOT_SHOWN, None)
    # WS-47 WAC-4: the WhatsApp profile answers first. It parks an allowed
    # act ("not yet"), or answers the Confirm of a parked one. None leaves
    # the card to the gate below. It never approves a card with rows.
    _profile = _whatsapp_answer(_title, _detail, _context, _rows)
    if _profile is not None:
        # A held send card (§21) never takes an answer from a profile. A park
        # shows no card: the tool reads ``whatsapp_acts.parked_line``.
        _by_profile = None if _with_answer else _profile
        if _by_profile:
            await _record_approved_card(None)
        return _noted(CARD_APPROVED if _by_profile else CARD_NOT_SHOWN, _by_profile)
    if cards_refused():
        # A deny, never an approve: a channel with no card is no consent.
        if _with_answer:
            return _noted(CARD_NOT_SHOWN, None)
        return _noted(CARD_NOT_SHOWN, frozenset() if _rows is not None else False)
    # HRD-22 (chat_run_continuity.md S2 item 8): a plain card only. No rows,
    # no reply form and no held send id ever take a late approve, and a cut
    # card never does (the WhatsApp Confirm refuses one too).
    _plain = _rows is None and _reply is None and not _with_answer and request_id is None
    _card = PlainCard(
        _title, _detail, _context, _facts, _CARD_CALL.get(), _CARD_TOOL.get(),
        _clipped or _body_cut(context)) if _plain else None
    # RESUME-2a (chat_run_continuity.md §4.12.4 item 2): inside the one call
    # of a stored call, the first card asks the stored-call yes. Only the
    # card that the member approved takes it. Any other card shows.
    if await _resume_yes(_card) or (_card is not None and await _late_approved(_card)):
        # The member approved this very card late, in this thread. The grant
        # is gone, so this is its one use. It shows no card, and it takes the
        # place of a closed card with the same act (task 3130).
        _card_opened(_CARD_CALL.get())
        await _record_approved_card(None)
        # MM-1b: the late yes of the run's own member (the grant binds it).
        await _record_card_act(CARD_APPROVED, None, late=True)
        _LATE_YES.set(True)
        return _noted(CARD_APPROVED, True)
    # HRD-6: the card is the sign of the wait. The tool call that shows it
    # gets no "Please wait" line, and a line that shows goes.
    _member_waits()
    _offered = frozenset(r["id"] for r in _rows or [])
    _steer_closes = (_reply is not None) if close_on_steer is None else bool(close_on_steer)
    #: The member whose answer alone counts (PZ-32), or "" to bind none.
    _member = str(responder or "").strip().lower()

    def _event(request_id: str) -> dict:
        value = {
            "title": _title,
            "detail": _detail,
            "context": _context,
            "request_id": request_id,
        }
        if _rows is not None:
            value["rows"] = _rows
        if _reply is not None:
            value["reply"] = _reply
        if _edit is not None:
            value["edit"] = _edit
        value.update(_earlier)
        if fenced is not None:
            value["fenced"] = bool(fenced)
        if plan is not None:
            # STU-CF-R2: the sections of a Studio plan card (``studio_plan_card``). The text stays
            # in ``context``, for a client that does not read ``plan``.
            # Nothing sends it back, so a hidden character shows as its sign.
            from acb_skills.hidden_text import hidden_marked_deep

            value["plan"] = hidden_marked_deep(plan)
        return {"type": "CUSTOM", "name": "confirmation_requested", "value": value}

    _replied: list[ReplyAnswer] = []
    #: The answer of a held send card (§21), with its exact text.
    _rows_replied: list[RowsAnswer] = []
    #: The thread that owns each card of this call (EM-CR): the key of the
    #: gateway's record of a reply answer.
    _card_thread: dict[str, str] = {}
    #: HRD-7: set when a REJECT came from someone other than the member who
    #: asked (PZ-32), so the outcome is not the member's own no.
    _other_member: list[bool] = []
    #: EAC-1: the member's edited values of an edit card.
    _edited: list[TaskEdit | PlanEdit] = []

    #: CO-17: the gateway's session member who answered the card.
    _responded: list[str] = []

    def _verdict(result: dict, rid: str = "") -> tuple[str, frozenset[str] | None]:
        """The card's closing answer, and the ticked ids of a rows card."""
        said = str(result.get("answer", "")).strip()
        _responded.append(str(result.get("responder") or "").strip().lower())
        if result.get("revised") is True:
            return REVISED_ANSWER, None
        if _member and str(result.get("responder") or "").strip().lower() != _member:
            # PZ-32: the card asked the run's own member. An answer of anyone
            # else, or of nobody named, is no approval.
            _other_member.append(True)
            return "REJECT", None
        if _reply is not None:
            from acb_skills.reply_card import parse_new_mail_answer, parse_reply_answer

            # The exact text, not the stripped one: the gateway's record holds
            # the digest of what the browser posted. A new-mail card (§18.10)
            # takes a new-mail answer only, and a reply card a reply only.
            raw = str(result.get("answer", ""))
            choice = (parse_new_mail_answer(raw) if _reply.get("kind") == "new"
                      else parse_reply_answer(raw))
            if choice is None:
                # Task 3978: Discard, then "Delete it", on a form that names
                # an earlier draft. Only this exact text. The responder goes
                # with it, and earlier_draft_choice counts only the run's
                # own member. It stays a decline.
                if _reply.get("earlier") and raw == DELETE_EARLIER_ANSWER:
                    _EARLIER_CHOICE.set(
                        f"delete:{str(result.get('responder') or '').strip().lower()}")
                return "REJECT", None
            _replied.append(ReplyAnswer(rid, raw, choice,
                                        str(result.get("responder") or ""),
                                        _card_thread.get(rid, "")))
            return "APPROVE", None
        if _edit is not None and said.upper() != "APPROVE":
            from acb_skills.plan_edit_card import parse_plan_answer
            from acb_skills.task_card import parse_task_edit_answer

            # EAC-1: the one parser of the `edit` key. Any other shape, a
            # `reply` or `rows` answer too, is no answer. The responder is
            # the gateway's session member, never a field of the answer.
            # EM-5: a plan card has its own strict parser, which reads the form.
            _raw, _by = str(result.get("answer", "")), str(result.get("responder") or "")
            edited = (parse_plan_answer(_raw, _by, _edit) if _is_plan_form(_edit)
                      else parse_task_edit_answer(_raw, _by))
            if edited is None:
                return "REJECT", None
            _edited.append(edited)
            return "APPROVE", None
        if _rows is None:
            # Task 3978: Reject, then "Delete it", on a plain card that names
            # an earlier draft. Only this exact text. It stays a decline.
            if _earlier and str(result.get("answer", "")) == DELETE_EARLIER_ANSWER:
                _EARLIER_CHOICE.set(
                    f"delete:{str(result.get('responder') or '').strip().lower()}")
            return ("APPROVE" if said.upper() == "APPROVE" else "REJECT"), None
        ticked = ticked_rows(said, _offered)
        if ticked and _with_answer:
            # The exact text: the gateway's record holds its digest (§21).
            _rows_replied.append(RowsAnswer(rid, str(result.get("answer", "")), ticked,
                                            str(result.get("responder") or ""),
                                            _card_thread.get(rid, "")))
        return ("APPROVE" if ticked else "REJECT"), ticked

    def _steer_baseline() -> tuple[str, frozenset[int]] | None:
        """The thread and its waiting notes, read BEFORE the card is sent."""
        if not _steer_closes:
            return None
        try:
            from orchestrator.executor import resolve_relay_thread_id  # noqa: PLC0415
            tid = resolve_relay_thread_id() or ""
        except Exception:  # noqa: BLE001
            return None
        marks = _steer_marks(tid)
        return None if marks is None else (tid, marks)

    async def _block_on(
        _fut, _rid, _pending, _publish, _baseline=None,
    ) -> bool | frozenset[str] | ReplyAnswer | RowsAnswer | TaskEdit | PlanEdit | _Revised | None:
        """Park on the answer, then say on the stream that the card is closed.

        A model can call card-gated tools in parallel, so one stream can carry
        many ``confirmation_requested`` cards at once, and a replay sends all
        of them again. With no closing event, the client cannot tell an
        answered card from a waiting one. It showed the answered card again
        (2026-10-06). ``_publish`` sends ``confirmation_resolved`` on the
        stream that carried the card, on every way out: an answer, a timeout
        and a cancel.
        """
        import asyncio as _asyncio
        import contextlib as _contextlib
        # Any other failure is no approval, so it closes the card as a REJECT.
        _answer = "REJECT"
        _ticked: frozenset[str] | None = None
        _watch = None
        # Task 3130: the act key binds when the card opens. This card takes
        # the place of a closed card with the same key, and of no other.
        _act = _CARD_CALL.get()
        _card_opened(_act)
        if _baseline is not None:
            # The card's id and title: a steer closes only the card it is
            # about (item 5, owner 2026-10-24).
            _watch = _asyncio.ensure_future(
                _close_on_new_steer(_fut, *_baseline, _rid, _title))
        # HRD-22: the park reads this card in this wait, to record its offer.
        _waiting = _WAITING_CARD.set((_rid, _card) if _card is not None else None)
        try:
            from orchestrator.executor import wait_user_future  # noqa: PLC0415
            _result = await wait_user_future(_fut, _wait_s)
            _answer, _ticked = _verdict(_result, _rid)
        except _asyncio.CancelledError:
            _answer = "CANCELLED"
            raise
        except TimeoutError:
            _answer = "TIMEOUT"
        finally:
            try:
                _WAITING_CARD.reset(_waiting)
            except ValueError:
                _WAITING_CARD.set(None)
            if _watch is not None:
                _watch.cancel()
            _pending.pop(_rid, None)
            # RESUME-1a: the row took its stored call, or none was written.
            # Either way nothing of it stays in the process.
            _unbind_stored_call(_rid)
            # Best effort: the run's end clears a blocking card too. A PARKED
            # card (WS-51 S2) is not closed: it stays open for a late answer,
            # which a new run takes (``orchestrator.pending_ask``).
            with _contextlib.suppress(Exception):
                if not _was_parked(_rid):
                    await _publish(_resolved_event(_rid, _answer))
        # HRD-7: why the card closed. The answer below does not change.
        _LAST_OUTCOME.set(
            CARD_APPROVED if _answer == "APPROVE"
            else CLOSED_BY_YOUR_MESSAGE if _answer == REVISED_ANSWER
            else CARD_TIMED_OUT if _answer == "TIMEOUT"
            else CARD_OTHER_MEMBER if _other_member
            else CARD_DECLINED)
        # Task 3827: the id of this card, for a "Changed since" text that follows.
        # WT-6a: only an APPROVE of this card lets a later Undo name it.
        _APPROVED_CARD.set(
            (_rid, _publish) if _answer == "APPROVE" and not _other_member else None)
        # MM-1b: the member's own approve or decline, in the act record. The
        # outcome above decides the act, and the responder must be the run's
        # own member.
        await _record_card_act(_LAST_OUTCOME.get() or "", _rid,
                               _responded[-1] if _responded else "")
        if _answer == "APPROVE":
            # CO-17: the durable record of an approved card. No card text.
            await _record_approved_card(_rid, _responded[-1] if _responded else "")
        if _answer == REVISED_ANSWER:
            # Task 3130: the run's answer ends with the "Not done" line.
            _card_closed_by_message(_title, _act)
            if _with_answer:
                return REVISED
            return REVISED_ROWS if _rows is not None else REVISED
        if _reply is not None:
            return _replied[0] if _answer == "APPROVE" and _replied else None
        if _with_answer:
            return _rows_replied[0] if _answer == "APPROVE" and _rows_replied else None
        if _rows is not None:
            return _ticked or frozenset()
        if _answer == "APPROVE" and _card is not None:
            # HRD-22: the act runs now, so no stale twin of this card may run
            # it again on a late approve.
            await _late_approve_spent(_card)
        if _answer == "APPROVE" and _edited:
            # EAC-1: the member's edited values. A plain APPROVE is True.
            return _edited[0]
        return _answer == "APPROVE"

    # ── Path A: _active_run_queue (native MAF / Tier 2 blocking) ──────────
    try:
        from orchestrator.executor import (  # noqa: PLC0415
            _active_run_queue,
            _pending_user_input,
        )
        queue = _active_run_queue.get(None)
    except Exception:  # noqa: BLE001
        queue = None
    if queue is not None:
        import asyncio as _asyncio
        import uuid as _uuid

        _rid = _card_id(request_id, _pending_user_input) or _uuid.uuid4().hex
        _fut = _asyncio.get_running_loop().create_future()
        _pending_user_input[_rid] = _fut
        _card_thread[_rid] = str(getattr(_pending_user_input, "owner_of", lambda _r: "")(_rid)
                                 or "")
        _base = _steer_baseline()
        # RESUME-1a: the stored call binds BEFORE the card goes out, so the
        # drain's `pending_ask.note_event` finds it when it writes the row.
        _bind_stored_call(_rid, _card)
        try:
            await queue.put(_event(_rid))
        except BaseException:
            _unbind_stored_call(_rid)
            raise
        return await _block_on(_fut, _rid, _pending_user_input, queue.put, _base)

    # ── Path C: Redis relay (blocking on BOTH Copilot-SDK and native MAF) ──
    # resolve_relay_thread_id survives the Copilot SDK thread hop that resets the
    # _stream_relay_thread_id ContextVar. WITHOUT this, a Copilot agent's
    # request_confirmation found no thread_id, skipped this path, and fell through
    # to the non-interactive default below — silently DENYING the action without
    # ever showing the user the confirmation card. This is the safety gate for
    # send_email etc., so blocking must work on the Copilot path too.
    try:
        from orchestrator.executor import (  # noqa: PLC0415
            _pending_user_input,
            _push_sse_to_stream,
            resolve_relay_thread_id,
        )
        _tid = resolve_relay_thread_id()
        if _tid:
            import asyncio as _asyncio
            import uuid as _uuid

            _rid = _card_id(request_id, _pending_user_input) or _uuid.uuid4().hex
            _fut = _asyncio.get_running_loop().create_future()
            _pending_user_input[_rid] = _fut
            _card_thread[_rid] = str(_tid)
            _line = f"data: {_json.dumps(_event(_rid))}\n\n"
            _base = _steer_baseline()
            # RESUME-1a: the stored call binds BEFORE the push, which writes
            # the row (`pending_ask.note_event`).
            _bind_stored_call(_rid, _card)
            try:
                await _push_sse_to_stream(_tid, _line)
            except BaseException:
                _unbind_stored_call(_rid)
                raise

            async def _publish(ev: dict, _t: str = _tid) -> None:
                await _push_sse_to_stream(_t, f"data: {_json.dumps(ev)}\n\n")

            return await _block_on(_fut, _rid, _pending_user_input, _publish, _base)
    except Exception:  # noqa: BLE001
        pass

    # No delivery channel (non-interactive run) — fail CLOSED unless the
    # caller explicitly opted a reversible action into auto-approval. A reply
    # form never auto-approves: there is no body the member submitted.
    if _reply is not None or _with_answer:
        return _noted(CARD_NOT_SHOWN, None)
    approved = str(non_interactive_default).strip().lower() == "approve"
    _LAST_OUTCOME.set(CARD_APPROVED if approved else CARD_NOT_SHOWN)
    if _rows is not None:
        return frozenset(r["id"] for r in _rows if r["checked"]) if approved else frozenset()
    return approved
