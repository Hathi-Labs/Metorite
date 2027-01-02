"""Read the task counts that an answer states (task 6364).

A number belongs to one state: to the label before it ("Done: 3"), or to the state
after it ("3 of them are done"). So "3 open tasks, 2 done" does not read as 2 open.
English only. When a live row fails this check, read its answer before you count it as
a fault of the model.
"""

from __future__ import annotations

import re

_WORDS = {w: n for n, w in enumerate(
    ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))}
_NUM = r"(?:\d{1,3}|" + "|".join(_WORDS) + r")\b"
_DONE = r"(?:done|completed?|finished|closed)\b"
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
          r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_FLAGS = re.IGNORECASE | re.MULTILINE

#: Typographic signs to plain ones: the apostrophe, the two dashes, the dot and the bullet.
_PLAIN = str.maketrans({0x2019: "'", 0x2013: "-", 0x2014: "-", 0x00B7: ";", 0x2022: ";",
                        "*": None, "_": None, "`": None})
#: Numbers that count no task: a percentage, an ISO date, a list number, "#21", a day of a month.
_NOISE = re.compile(
    rf"\d+(?:\.\d+)?\s*(?:%|percent\b)|\d{{4}}-\d\d-\d\d|\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b"
    rf"|\b\d{{1,2}}/(?:1[1-9]|[23]\d)\b|\b(?:due|by|on|until)\s+\d{{1,2}}/\d{{1,2}}\b|^\s*\d+[.)]\s|#\d+"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\b|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b", _FLAGS)
#: "Done (3)", "Done (3 tasks)" and "Done - 3" are labels, as "Done: 3" is. A dash is a
#: label sign only when the number ends its part: "3 done - 2 open" holds no label.
_LABELLED = re.compile(rf"\(\s*({_NUM})(?:\s+tasks?)?\s*\)|\s-\s*({_NUM})(?=\s*(?:$|[.,:;|]))", _FLAGS)
_STATE_WORD = (r"(?:open|remaining|left|pending|outstanding|unfinished|incomplete|to[ -]?do"
               rf"|in[ -]progress|in review|not\s+\w+|{_DONE})\b")
#: "of the 5", "out of 5" and the "/5" of "3/5": a total, not the count of a state. The 2
#: of "1 of the 2 open tasks" is a state count, so it is no total.
_OF_TOTAL = re.compile(
    rf"(?:\b(?:out\s+)?of\s+(?:the\s+|its\s+|all\s+)?|(?<=\d)\s*/\s*)({_NUM})"
    rf"(?!\s+{_STATE_WORD}\s+tasks?\b)", _FLAGS)
#: "5 tasks" with no word that says which tasks: "5 tasks, ...", "5 tasks in Website ...".
_N_TASKS = re.compile(
    rf"\b({_NUM})\s+tasks?\b(?=\s*(?:[,:;.(-]|$)|\s+(?:are\s+)?(?:in|on)\s+(?!progress|review|total|to\b)"
    rf"|\s+(?:and|of which|where)\b|\s+with\s+{_NUM})", _FLAGS)
#: "5 tasks in total" and "Total: 5". The first form comes before the second, so
#: "5 tasks in total: 3 done" gives 5. Each form stays on one line.
_SAID_TOTAL = re.compile(
    rf"\b({_NUM})[ \t]+(?:tasks?[ \t]+)?(?:in[ \t]+)?total\b"
    rf"|\btotal(?:[ \t]+tasks?)?[ \t]*[:=|]?[ \t]*({_NUM})(?![ \t]+(?:tasks?[ \t]+)?{_STATE_WORD})",
    _FLAGS)
_TOKEN = re.compile(
    rf"(?P<open>\b(?:not|\w+n't)\s+(?:[a-z]+\s+){{0,2}}{_DONE}|\bto\s+be\s+{_DONE}"
    r"|\b(?:open|remaining|left|incomplete|unfinished|outstanding|pending)\b)"
    r"|(?P<part>\b(?:to[ -]?do|in[ -]progress|in review|not (?:yet )?started)\b)"
    rf"|(?P<done>\b{_DONE})"
    rf"|(?P<num>\b{_NUM})"
    r"|(?P<sep>[:=|])|(?P<stop>[.,;/\n])|(?P<word>[\w']+)", re.IGNORECASE)
_STATES = ("open", "part", "done")
#: The most words between a number and its state.
_REACH = 6

Token = tuple[str, str]


def _value(word: str) -> int:
    return _WORDS[word.lower()] if word.lower() in _WORDS else int(word)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _flat_tables(text: str) -> str:
    """Each row of a Markdown table whose header names a state, as "Open: 2 ; Done: 3".
    Any other table stays: "| Done | 3 |" is a label already."""
    out: list[str] = []
    header: list[str] | None = None  # None: outside a table
    for line in text.split("\n"):
        if line.count("|") < 2:
            header = None
        elif re.fullmatch(r"[\s|:-]+", line):
            continue
        elif header is None:
            named = re.search(rf"\b{_STATE_WORD}", line, _FLAGS) and not re.search(r"\d", line)
            header = _cells(line) if named else []
        elif header and len(cells := _cells(line)) == len(header):
            line = " ; ".join(f"{h}: {c}" for h, c in zip(header, cells, strict=True))
        out.append(line)
    return "\n".join(out)


def _label_number(toks: list[Token], i: int) -> int | None:
    """The index of the number that the state at *i* labels, or None."""
    j = i + 1
    if j < len(toks) and toks[j][1].lower() in ("task", "tasks"):
        j += 1
    sep = j < len(toks) and toks[j][0] == "sep"
    j += sep
    if j >= len(toks) or toks[j][0] != "num":
        return None
    after = toks[j + 1] if j + 1 < len(toks) else ("stop", "")
    # "completed 3 weeks ago" has no sign and goes on with a word, so it is no label.
    return j if sep or after[0] != "word" or after[1].lower() in ("and", "task", "tasks") else None


def _state_after(toks: list[Token], i: int) -> int | None:
    """The index of the state that the number at *i* counts, or None."""
    j = i + 1
    while j < len(toks) and toks[j][0] == "word" and j - i <= _REACH:
        j += 1
    return j if j < len(toks) and toks[j][0] in _STATES else None


def read(text: str) -> tuple[dict[str, list[int]], set[int], set[int]]:
    """``(the counts of each state, the totals, every number)``. The states are ``open``,
    ``done`` and ``part``: a named part of the open tasks, such as "in progress"."""
    text = _NOISE.sub(" ", _flat_tables((text or "").translate(_PLAIN)))
    text = _LABELLED.sub(lambda m: f" = {m.group(1) or m.group(2)} ; ", text)
    totals = {_value(n) for n in _OF_TOTAL.findall(text)}
    # The first "N tasks" is the size of the project, unless a state labels it ("Done: 3
    # tasks") or a count comes before it ("3 done, 2 open. You own 2 tasks: ..."). A state
    # word alone does not stop it: "It is open in the app. It has 5 tasks, ...".
    first = _N_TASKS.search(text)
    if first:
        before = text[:first.start()]
        if not re.search(rf"\b{_STATE_WORD}[\s:=|-]*$", before, re.IGNORECASE) and not any(
                read(before)[0].values()):
            totals.add(_value(first.group(1)))
    text = _OF_TOTAL.sub(" ", text)
    totals |= {_value(a or b) for a, b in _SAID_TOTAL.findall(text)}
    toks: list[Token] = [(str(m.lastgroup), m.group()) for m in _TOKEN.finditer(text)]
    counts: dict[str, list[int]] = {s: [] for s in _STATES}
    numbers = totals | {_value(w) for kind, w in toks if kind == "num"}
    claimed: set[int] = set()
    for i, (kind, word) in enumerate(toks):
        if i in claimed:
            continue
        if kind == "num":
            state = _state_after(toks, i)
            if state is not None:
                counts[toks[state][0]].append(_value(word))
                claimed.add(state)
        elif kind in _STATES:
            num = _label_number(toks, i)
            if num is None:
                continue
            # "complete: 2 open": the number counts the next state, unless that state is a
            # label too, as in "Open 3 Done 2".
            state = _state_after(toks, num)
            if state is None or _label_number(toks, state) is not None:
                counts[kind].append(_value(toks[num][1]))
                claimed.add(num)
    return counts, totals, numbers


def states_counts(text: str, total: int, still_open: int, done: int) -> bool:
    """True when *text* gives the right count: the open tasks, or the done tasks with the
    total or with each part of the open ones. A wrong total, open or done count is False."""
    counts, totals, numbers = read(text)
    if (any(n != still_open for n in counts["open"]) or any(n != done for n in counts["done"])
            or any(n != total for n in totals)):
        return False
    if counts["open"]:
        return True
    parts = sum(counts["part"])
    return bool(counts["done"]) and parts <= still_open and (
        total in numbers or parts == still_open)
