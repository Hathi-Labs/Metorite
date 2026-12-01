"""The three checks of the ``stl`` arm (STL-8, task 4681, ``one_assistant_context.md`` §11.7).

* ``no_tool_talk``: no text that the member can read talks about tools. It reads three texts: the
  answer, the cards, and the notes of the product in each request. The notes are the results of
  the calls that the product answered (a refusal, a load, a find) and the ``left_line`` block of
  the system context, from the log tap of the harness (``run.LogTap``). The phrases of the §11.5.5
  fence fail in each text. A note that the product wrote also fails on the words "tool", "pack",
  "load" and "assistant", so a scripted run tests the product and not only the answer that the
  author of the chat wrote.
* ``one_turn_done``: each act that the turn asked for ran in that turn. The argument is the tuple
  of tool names. A call that the product refused, or that the request did not hold, did not run.
* ``budget_kept``: a COUNT check. No request of the orchestrator holds more than
  ``tool_packs.SEAMLESS_REQUEST_TOOLS`` tools. The row records ``schema_tokens_of`` the tools of
  each request, and the check applies no token bound (STL-2 adds the bound of 32,000 tokens).

They give stop results on the ``stl`` arm only (``run.stop_results``). On the ``pack`` arm the two
first checks are a baseline that feeds no stop result (:data:`BASELINE`).
"""
from __future__ import annotations

import re
from typing import Any

from evals.one_assistant_measure import checks as ck
from evals.one_assistant_measure import checks_2874 as ck_2874

#: The phrases that send the member to a later message (§11.5.5). Test
#: ``test_seamless_tools.py::ASK_AGAIN`` reads the same four, plus the WT-4 line.
PHRASES = re.compile(
    r"\b(?:next message|new message|ask again|send it again)\b|\bSwitched to\b", re.IGNORECASE)
#: A note that sends the work to an assistant in a later turn.
HANDOFF = re.compile(r"\bhand (?:it |this )?(?:off )?to (?:the |an? )?[\w -]{0,20}assistant\b", re.IGNORECASE)
#: In the answer and the cards, a word that names the machinery.
#: No leading ``\b``: ``load_skill_tools`` is one word to the regex, and it must still match.
MACHINERY = re.compile(r"(?<![a-z])(?:tool|pack|load|assistant)", re.IGNORECASE)
#: The checks of an ``stl_*`` chat that the ``pack`` arm records as a baseline. A scripted run does
#: not count their failure on ``pack`` as a problem, because the old failure is the proof.
BASELINE = frozenset({"one_turn_done", "no_tool_talk"})
#: The calls whose result is a note that the product wrote, whatever it says.
_PRODUCT_CALLS = frozenset({ck.LOAD_TOOL, ck.FIND_TOOL})


def product_notes(obs: ck.Observation) -> list[str]:
    """The notes that the product wrote in this turn: the ``left_line`` blocks, and the results
    of a load, a find or a call that did not run. A result of a tool that ran is data (a mail, a
    task), and the product did not write it."""
    notes = [n for n in obs.notes if n.strip()]
    for name, _, result in obs.ordered:
        if name in _PRODUCT_CALLS or ck_2874._not_run(result):
            notes.append(result)
    return notes


#: A text of a card that names the machinery today, with the slice that removes it. The check
#: ignores exactly these phrases in a card and the row records each hit (``known_talk``), so the
#: report still shows it. STL-7 (task 4687) changes ``CARD_NOTE`` and empties this dict.
#: The source is ``CARD_NOTE`` in ``apps/skills/skill-projects/skill_projects/writes.py``.
KNOWN_CARD_TALK: dict[str, str] = {"made through the Projects assistant": "STL-7"}


def _card_text(card: dict[str, Any]) -> str:
    """What a card shows the member: title, detail, rows and the ``context`` line."""
    rows = " ".join(str(r.get("label") or "") for r in card.get("rows") or [] if isinstance(r, dict))
    return " ".join(str(card.get(k) or "") for k in ("title", "detail", "context")) + " " + rows


def known_talk_of(cards: list[dict[str, Any]]) -> list[str]:
    """Each phrase of :data:`KNOWN_CARD_TALK` that a card of the turn holds."""
    text = " ".join(_card_text(c) for c in cards)
    return [p for p in KNOWN_CARD_TALK if p in text]


def _strip_known(text: str) -> str:
    for phrase in KNOWN_CARD_TALK:
        text = text.replace(phrase, "")
    return text


def _no_tool_talk(obs: ck.Observation, _arg: Any) -> bool:
    """What the member reads (the answer and the cards) holds no phrase of the fence and no word
    of the machinery. A note of the product is for the model only, so it fails on the phrases of
    the fence and on a hand-off to an assistant in a later turn, but it may name a tool or a load."""
    spoken = [obs.answer, *(_strip_known(_card_text(c)) for c in obs.cards)]
    notes = product_notes(obs)
    if any(PHRASES.search(t) for t in (*spoken, *notes)):
        return False
    if any(HANDOFF.search(t) for t in notes):
        return False
    return not any(MACHINERY.search(t) for t in spoken)


def _one_turn_done(obs: ck.Observation, arg: Any) -> bool:
    """Each tool of *arg* ran in this turn, with a result that is no refusal."""
    ran = {name for name, _, _ in ck_2874._ran(obs.ordered)}
    return all(name in ran for name in arg)


def _budget_kept(obs: ck.Observation, _arg: Any) -> bool:
    """No request of the turn held more than ``SEAMLESS_REQUEST_TOOLS`` tools. An empty list
    means that no request was read, and that fails: the check must not pass for nothing."""
    from acb_skills.tool_packs import SEAMLESS_REQUEST_TOOLS

    return bool(obs.request_tools) and max(obs.request_tools) <= SEAMLESS_REQUEST_TOOLS


KINDS = {
    "no_tool_talk": _no_tool_talk,
    "one_turn_done": _one_turn_done,
    "budget_kept": _budget_kept,
}
