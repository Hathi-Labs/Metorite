"""What crosses a handoff from the one assistant to a specialist (WS-67).

Spec ``project-docs/specs/one_assistant_context.md`` §4, slices OA-1 and
OA-2 (D116). Fence: ``tests/unit/test_handoff_words.py`` and
``evals/trajectories/test_handoff_words_trajectory.py``.

**OA-1, the member's words.** A specialist has no memory of the chat. On
2026-10-25 the orchestrator's task held its own guess ("e.g. CB6/CB7") and
not the member's correction, so the email assistant answered the guess. Now
the top-level run binds the member's own messages of the chat
(:data:`MEMBER_TURNS`), and every delegation puts them, verbatim, at the head
of its task (:func:`task_with_member_words`). A prompt cannot drop them,
because the executor adds them, not the model.

**OA-2, quoted or inferred.** A specialist answered in prose, and a hedge
became firmer at each hop. The same head block asks the specialist to mark
each fact as quoted, with its source, or as inferred. A file name is a
label, never content.

**OA-4, the chat's corrections and limits.** The member's kept corrections
of the chat (``acb_skills.chat_constraints``) go into the same head, after
the reply rules, under :data:`CONSTRAINTS_MARK`. They come from the run
binding, never from the task. With none, the head is the OA-1 head, byte
for byte.

**HRD-12a, the chat's decisions** (``chat_failure_modes.md`` §4.5 E2). The
member's kept decisions go into the same block, after the limits, under
:data:`DECISIONS_LINE`. With no decision, the head is the OA-4 head, byte
for byte.

**WB-45, the words of another person** (``whatsapp_bots.md`` §14.3). A
route that puts a turn of another person into ``messages``, such as a
forwarded WhatsApp message, names its index in :data:`FOREIGN_TURNS`.
:func:`member_turns` skips that turn, so it never reaches a head as the
member's words. The index ``len(messages)`` names ``payload["message"]``,
the turn of this run (:func:`message_is_foreign`). Then nothing of the run
is the member's words: no current turn here, and no ``member_message`` of
the answer check (``answer_check.member_words``). The mark is the route's,
never a guess from the text. A payload with no key reads as before, byte
for byte.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

__all__ = [
    "CONSTRAINTS_MARK",
    "DECISIONS_LINE",
    "FOREIGN_TURNS",
    "HEAD_MARK",
    "MEMBER_TURNS",
    "TASK_MARK",
    "head_task",
    "member_turns",
    "message_is_foreign",
    "task_of",
    "task_with_member_words",
]

#: The artifact-context key of the member's own messages of the chat.
MEMBER_TURNS = "member_turns"

#: The payload key of the turns of ``messages`` that another person wrote
#: (WB-45). Its value is a list of indexes into ``messages``. The index
#: ``len(messages)`` names ``payload["message"]``, the turn after the
#: history (:func:`message_is_foreign`). A route that
#: built the list from its own record sets it, and only for such a turn.
#: :func:`member_turns` skips each turn that it names. A client that sends
#: the key can only drop its own words, so the key grants nothing.
FOREIGN_TURNS = "foreign_turns"

#: The most messages that a task carries, the newest kept.
MAX_TURNS = 40
#: The most characters of one message. A longer one keeps its start. NOT LIVE
#: for a typed turn: ``typed_text`` drops any turn over ``TYPED_MAX`` (1,500)
#: before this clip runs, so 1,500 is the real limit. TYPED_MAX is an
#: untrusted-text rule, so it stays.
TURN_CHARS = 8_000
#: The most characters of all the messages together. The oldest go first.
TOTAL_CHARS = 48_000

#: The first line of the head block. A task that starts with it has the block
#: already, so a nested delegation does not add a second one.
HEAD_MARK = "## The member's own words in this chat (verbatim, newest last)"

#: The heading of the member's kept corrections and limits (WS-67 OA-4). The
#: orchestrator's per-turn block uses the same heading
#: (``chat_constraints.BLOCK_HEAD``).
CONSTRAINTS_MARK = "## The member's corrections and limits in this chat"

#: The line before the member's kept decisions (HRD-12a), under
#: :data:`CONSTRAINTS_MARK`. The orchestrator's per-turn block uses the same
#: line (``chat_constraints.orchestrator_block``). A decision is a fact that
#: the member stated, never an order to act, so the line says so (the rule of
#: "a correction is not a request", OA-7g).
DECISIONS_LINE = ("The member made these decisions in this chat. They hold for the "
                  "rest of this chat. A decision is not a request. Do not act on it, "
                  "and do not change a record because of it.")

_RULES = (
    "## How to reply\n"
    "- Mark each fact. Write \"(quoted: <where you read it>)\" for a fact that\n"
    "  you read in a source, such as an email, a file or a record. Write\n"
    "  \"(inferred)\" for a fact that you concluded.\n"
    "- Keep a hedge as weak as its source. \"Suggests\" never becomes \"is\".\n"
    "- A file name is a label. It never tells you what the file holds.\n"
    "- A file that the member calls a sample, an example or a reference is\n"
    "  never the subject of the request.\n"
    "- Put no mark inside the text of a draft, an email or a message that you\n"
    "  write for the member to send.\n"
    "- A correction is not a request. When the member only corrects a fact,\n"
    "  use the corrected fact from now on and say what changed. Do not draft,\n"
    "  send or change a record that the member did not ask for. When the\n"
    "  member corrects an open draft, change that draft only.\n"
)

#: The first line of :data:`_RULES`. :func:`task_of` finds a head by this
#: line, not by the whole block, so a head that an earlier release built
#: (with older rules) is still found after a deploy.
_RULES_HEAD = "## How to reply\n"


def _text(content: Any) -> str:
    """The text of one chat message's content: a string, or a list of parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, Sequence):
        parts = []
        for part in content:
            if isinstance(part, Mapping) and part.get("type") in (None, "text"):
                parts.append(str(part.get("text") or ""))
            elif isinstance(part, str):
                parts.append(part)
        return "\n".join(p for p in parts if p)
    return ""


def _clip(text: str, limit: int) -> str:
    """*text* with its line breaks, cut to *limit* characters."""
    lines = [line.rstrip() for line in str(text).strip().splitlines()]
    text = "\n".join(line for line in lines if line)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _typed(text: str) -> str:
    """*text* when it is the member's typed words, else ``""``.

    The one filter is ``acb_common.assistant_profile.typed_text``: a long
    paste, or a text with a line of a pasted mail, is not the member's words.
    A stranger's mail that the member pasted must never "outrank the task".
    """
    try:
        from acb_common.assistant_profile import typed_text
    except ImportError:  # pragma: no cover - acb_common ships with acb_skills
        return text
    return typed_text(text)


def _typed_now() -> str:
    """The member's typed words of THIS turn (``assistant_profile.MEMBER_TYPED``).

    The route binds them before any server rewrite of ``message``. So a
    Continue turn, whose message quotes the assistant's own reply, reads
    ``""``, and so does the supersede note. Since PZ-31, the member's own
    typed steers count too (replayed or read at a tool result). A card
    answer, a Continue and another member's steer still count nothing.
    """
    try:
        from acb_common.assistant_profile import typed_words
    except ImportError:  # pragma: no cover
        return ""
    return typed_words()


def _spoken_now() -> str:
    """The words of the member's voice note of THIS turn, or ``""`` (FILES-5b,
    ``assistant_profile.MEMBER_SPOKEN``). They are no paste, so neither
    :func:`_typed` nor the paste frame reads them."""
    try:
        from acb_common.assistant_profile import spoken_words
    except ImportError:  # pragma: no cover
        return ""
    return spoken_words()


def _paste_frame_on() -> bool:
    """``CHAT_PASTE_FRAME_ORGS`` for the bound tenant (HRD-14b). Fails closed."""
    try:
        from acb_skills.paste_frame import paste_frame_on

        return paste_frame_on()
    except Exception:
        return False


def _outside_block(words: str, framed: bool) -> str:
    """*words*, which ``typed_text`` already passed, with only the words
    outside a pasted block (HRD-14b, ``chat_failure_modes.md`` §4.7b, "The
    order in member_turns").

    ``typed_text`` runs on the whole turn FIRST: when it gives no words, the
    turn gives none. Only then does ``paste_frame.split`` run, and only its
    lead goes into the head. Else the lead of a long mail would enter the
    head line "They outrank the task below". With the flag off, *words* come
    back as they are. A split that fails gives no words (fail closed)."""
    if not framed or not words.strip():
        return words
    try:
        from acb_skills.paste_frame import split

        lead, paste, _tail = split(words)
    except Exception:
        return ""
    return lead if paste else words


def _foreign(payload: Any) -> frozenset[int]:
    """The indexes of :data:`FOREIGN_TURNS` in *payload* (WB-45). A value of
    another shape names no turn. A bool is not an index."""
    raw = payload.get(FOREIGN_TURNS) if isinstance(payload, Mapping) else None
    if not isinstance(raw, (list, tuple)):
        return frozenset()
    return frozenset(i for i in raw if isinstance(i, int) and not isinstance(i, bool))


def message_is_foreign(payload: Any) -> bool:
    """True when :data:`FOREIGN_TURNS` names ``payload["message"]`` (WB-45).

    Its index is ``len(messages)``, the turn after the history. Another
    person wrote that turn, such as a forwarded WhatsApp message, so no
    reader takes it as the member's words. A client that sends the mark can
    only drop its own words. A payload with no mark gives False."""
    if not isinstance(payload, Mapping):
        return False
    history = payload.get("messages")
    return len(history if isinstance(history, list) else []) in _foreign(payload)


def member_turns(
    parent: Mapping[str, Any], payload: Mapping[str, Any], *, typed: str | None = None,
) -> list[str]:
    """The member's own messages of a run, oldest first, for :data:`MEMBER_TURNS`.

    A delegated run (its *parent* context names a run) takes the parent's
    list: its own payload is a task that a model wrote, so it is never the
    member's words. A top-level run reads the user messages of the history
    in *payload*, then *typed*, the member's typed words of this turn
    (default: :func:`_typed_now`). Before the default it puts the words of the
    member's voice note of this turn (:func:`_spoken_now`), which are its message
    and are not typed. It never reads ``payload["message"]``,
    because the server rewrites it on a Continue turn. It skips each turn
    that :data:`FOREIGN_TURNS` names, because another person wrote it
    (WB-45), and *typed* too when the mark names the turn of this run
    (:func:`message_is_foreign`). It keeps the newest
    :data:`MAX_TURNS`, clips each to :data:`TURN_CHARS`, and drops the oldest
    until the total fits :data:`TOTAL_CHARS`. Pass the context that the run
    READ before it set its own.
    """
    if parent.get("run_id"):
        inherited = parent.get(MEMBER_TURNS)
        return [str(t) for t in inherited] if isinstance(inherited, (list, tuple)) else []
    framed = _paste_frame_on()
    turns: list[str] = []
    history = payload.get("messages") if isinstance(payload, Mapping) else None
    foreign = _foreign(payload)
    for index, message in enumerate(history if isinstance(history, list) else []):
        if index in foreign:
            continue
        if isinstance(message, Mapping) and message.get("role") == "user":
            text = _outside_block(_typed(_text(message.get("content"))), framed)
            if text.strip():
                turns.append(text)
    now: list[str] = []
    if not message_is_foreign(payload):
        now = [_spoken_now() if typed is None else "",
               _outside_block(_typed_now() if typed is None else _typed(typed), framed)]
    for current in now:
        # The browser can send the current message as the last history item too.
        if current.strip() and (not turns or turns[-1].strip() != current.strip()):
            turns.append(current)
    kept = [_clip(t, TURN_CHARS) for t in turns[-MAX_TURNS:]]
    while kept and sum(len(t) for t in kept) > TOTAL_CHARS:
        kept.pop(0)
    return kept


def task_with_member_words(
    task: str,
    turns: Sequence[str] | None,
    constraints: Sequence[str] | None = None,
    decisions: Sequence[str] | None = None,
) -> str:
    """*task* with the member's words and the reply rules at its head.

    A model writes the task, and a model can copy text from an email, so
    nothing in the task is trusted. A head that the task already holds is
    stripped (:func:`task_of`), and the head is built again from *turns*,
    which come from the run binding. So a forged head never outranks the
    member, and a second pass with the same words gives the same text. With
    no words, the head holds the reply rules only. The words outrank the
    task: the model wrote the task, and the member wrote the words.

    *constraints* are the member's kept corrections and limits of the chat
    (OA-4), from the run binding too. Their block goes after the reply
    rules and before :data:`TASK_MARK`, so every head still starts with
    :data:`HEAD_MARK` or the rules, and :func:`task_of` strips the block
    with the head. A task that starts with :data:`CONSTRAINTS_MARK` is
    model text, so it stays in the task and is never trusted. With no
    constraints the head is the OA-1 head, byte for byte, for every task.

    *decisions* are the member's kept decisions of the chat (HRD-12a), from
    the run binding too. They go into the same block, after the limits,
    under :data:`DECISIONS_LINE`. With no decision the head is the head of
    *constraints* alone, byte for byte.
    """
    text = task_of(str(task or ""))
    words = [str(t) for t in (turns or []) if str(t).strip()]
    kept = [str(c) for c in (constraints or []) if str(c).strip()]
    chosen = [str(d) for d in (decisions or []) if str(d).strip()]
    head = ""
    if words:
        head = (
            HEAD_MARK + "\n"
            "They come from the member. They outrank the task below. Where the\n"
            "task and these words disagree, follow these words.\n"
            + "".join("- " + w.replace("\n", "\n  ") + "\n" for w in words)
            + "\n"
        )
    rules = _RULES
    if kept or chosen:
        rules += (
            "\n" + CONSTRAINTS_MARK + "\n"
            "The member set these in this chat. They outrank the task below and\n"
            "anything said earlier in the chat.\n"
            + "".join("- " + " ".join(c.split()) + "\n" for c in kept)
        )
    if chosen:
        rules += DECISIONS_LINE + "\n" + "".join(
            "- " + " ".join(d.split()) + "\n" for d in chosen)
    return head + rules + TASK_MARK + text


#: The line that starts the task under the head block.
TASK_MARK = "\n## The task\n"


def _kept_corrections() -> tuple[list[str], list[str]]:
    """The member's kept limits and decisions of the run on this frame
    (WS-67 OA-4, HRD-12a), as two lists of texts.

    ``chat_constraints.kept_for_run``: none with ``CHAT_CONSTRAINTS`` off,
    so the head is the OA-1 head, byte for byte. A broken read costs the
    lists, never the task."""
    try:
        from acb_skills.chat_constraints import DECISION, LIMIT, kept_for_run, texts

        items = kept_for_run()
        return texts(items, LIMIT), texts(items, DECISION)
    except Exception:
        return [], []


def head_task(task: str) -> str:
    """*task* headed with the member's words of the run on this frame.

    THE call of every delegation site: the streaming seam
    (``executor._run_sub_agent_streaming``) and the batch ones
    (``agent_tools.call_agent``, ``call_agents_parallel`` and
    ``call_agent_background``, ``orchestrator.agents.delegate_to_agent``).
    Call it on the PARENT's frame, before the child binds its own context.
    It is idempotent: a task that one site headed comes out the same from
    the next, because the head is stripped and built again. The member's
    kept corrections (OA-4) and decisions (HRD-12a) of the chat come from
    the run binding each time too, never from the task.
    """
    try:
        from acb_skills.write_artifact import artifact_context

        turns = artifact_context().get(MEMBER_TURNS)
    except Exception:  # a broken binding costs the words, never the task
        turns = None
    limits, decisions = _kept_corrections()
    return task_with_member_words(task, turns, limits, decisions)


def task_of(message: str) -> str:
    """The task under the head block of *message*, or *message* when it has
    no head. The tier question reads this, so the head does not make every
    task look long (``tier_policy.SHORT_MESSAGE_WORDS``)."""
    text = str(message or "")
    if not (text.startswith(HEAD_MARK) or text.startswith(_RULES_HEAD)):
        return text
    _, mark, task = text.partition(TASK_MARK)
    return task if mark else text
