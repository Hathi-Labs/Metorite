"""Read the task counts that an answer states (task 6364).

A number belongs to one state: to the label before it ("Done: 3"), or to the state
after it ("3 of them are done"). So "3 open tasks, 2 done" does not read as 2 open.
English only.
"""

from __future__ import annotations

import re

_WORDS = {w: n for n, w in enumerate(
    ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))}
_NUM = r"(?:\d{1,3}|" + "|".join(_WORDS) + r")\b"
_DONE = r"(?:done|completed?|finished|closed)\b"
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
          r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")

#: "Done (3)" and "Done - 3" are labels, as "Done: 3" is (``render_board`` prints the first).
#: A dash is a label sign only when the number ends its part: "done - 2 open" is none.
_LABELLED = re.compile(rf"\(\s*({_NUM})\s*\)|\s[-–—]\s*({_NUM})(?=\s*(?:$|[.,;·•|\n]))",
                       re.IGNORECASE)
#: Numbers that count no task: a percentage, an ISO date, a list number, "#21", a day of a month.
_NOISE = re.compile(
    rf"\d+(?:\.\d+)?\s*(?:%|percent\b)(?:\s+{_DONE})?|\d{{4}}-\d\d-\d\d|^\s*\d+[.)]\s|#\d+|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\b"
    rf"|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.IGNORECASE | re.MULTILINE)
#: "of the 5", "out of 5" and the "/5" of "3/5": a total, not the count of a state.
_TOTAL = re.compile(rf"(?:\b(?:out\s+)?of\s+(?:the\s+|its\s+|all\s+)?|(?<=\d)\s*/\s*)({_NUM})",
                    re.IGNORECASE)
_TOKEN = re.compile(
    rf"(?P<open>\b(?:not|\w+n['’]t)\s+(?:(?:yet|be|been|fully)\s+){{0,3}}{_DONE}|\bto\s+be\s+{_DONE}"
    r"|\b(?:open|remaining|left|incomplete|unfinished|outstanding)\b)"
    r"|(?P<part>\b(?:to[ -]?do|in[ -]progress|in review)\b)"
    rf"|(?P<done>\b{_DONE})"
    rf"|(?P<num>\b{_NUM})"
    r"|(?P<sep>[:=|])|(?P<stop>[.,;·•\n])|(?P<word>[\w'’]+)", re.IGNORECASE)
_STATES = ("open", "part", "done")
#: The most words between a number and its state.
_REACH = 6


def _value(word: str) -> int:
    return _WORDS[word.lower()] if word.lower() in _WORDS else int(word)


def read(text: str) -> tuple[dict[str, list[int]], set[int]]:
    """``(the counts of each state, every number)``. The states are ``open``, ``done``
    and ``part``: a named part of the open tasks, such as "in progress"."""
    text = _NOISE.sub(" ", re.sub(r"[*_`]", "", text or ""))
    text = _LABELLED.sub(lambda m: f" = {m.group(1) or m.group(2)} ; ", text)
    numbers = {_value(n) for n in _TOTAL.findall(text)}
    toks = [(str(m.lastgroup), m.group()) for m in _TOKEN.finditer(_TOTAL.sub(" ", text))]
    counts: dict[str, list[int]] = {s: [] for s in _STATES}
    claimed: set[int] = set()
    for i, (kind, word) in enumerate(toks):
        if kind == "num":
            numbers.add(_value(word))
            if i in claimed:
                continue
            j = i + 1
            while j < len(toks) and toks[j][0] == "word" and j - i <= _REACH:
                j += 1
            if j < len(toks) and toks[j][0] in _STATES:
                counts[toks[j][0]].append(_value(word))
                claimed.add(j)
        elif kind in _STATES and i not in claimed:
            j = i + 1
            if j < len(toks) and toks[j][1].lower() in ("task", "tasks"):
                j += 1
            if j + 1 < len(toks) and toks[j][0] == "sep" and toks[j + 1][0] == "num":
                counts[kind].append(_value(toks[j + 1][1]))
                claimed.add(j + 1)
    return counts, numbers


def states_counts(text: str, total: int, still_open: int, done: int) -> bool:
    """True when *text* gives the right count: the open tasks, or the done tasks with the
    total or with each part of the open ones. A wrong open or done count is False."""
    counts, numbers = read(text)
    if any(n != still_open for n in counts["open"]) or any(n != done for n in counts["done"]):
        return False
    if counts["open"]:
        return True
    parts = sum(counts["part"])
    return bool(counts["done"]) and parts <= still_open and (
        total in numbers or parts == still_open)
