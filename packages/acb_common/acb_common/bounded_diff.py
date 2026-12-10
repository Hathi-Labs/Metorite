"""A line diff with a fixed ceiling on its work (task 5988).

``difflib`` can cost seconds on text that a member or a model wrote. Its time is
not lines times lines. It is the cost of each ``find_longest_match`` step, and a
diff makes many steps. A thread does not help, because Python holds the GIL.

This module counts the real inner work of each step in a :class:`Budget`, and it
raises :class:`TooFar` before a step that would pass the limit. One budget serves
a whole request, so twenty files share one ceiling. For text that stays inside the
budget the output is the same as ``difflib.unified_diff``. Text that goes past it
gets a short count in plain words, from :func:`summary_lines`.

Fence: ``tests/unit/test_bounded_diff.py`` pins the output and the CPU time.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence

#: Steps that one request may spend. A step costs about 0.5 us of CPU in all, so
#: the ceiling is near 0.1 s on this machine and under 0.5 s on a slow one.
DEFAULT_LIMIT = 200_000
#: The part of the budget that one file may spend on a diff of the whole files.
FULL_TRY = 60_000
#: The cost of each line to build the matcher (measured: about 2 us a line).
LINE_COST = 4
#: The cost that each ``find_longest_match`` call adds on top of its inner loop.
CALL_COST = 16


class TooFar(Exception):
    """The budget is spent. The caller shows a count and not a line diff."""


class Budget:
    """The inner steps that a request may still spend."""

    def __init__(self, limit: int = DEFAULT_LIMIT) -> None:
        self.limit = limit
        self.spent = 0

    def charge(self, steps: int) -> None:
        self.spent += steps
        if self.spent > self.limit:
            raise TooFar


class _Matcher(difflib.SequenceMatcher):
    """A matcher that counts the work of each step before it does the step."""

    def __init__(self, a: Sequence[str], b: Sequence[str], budget: Budget) -> None:
        budget.charge(LINE_COST * (len(a) + len(b)) + CALL_COST)
        super().__init__(None, a, b)
        self._budget = budget

    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):  # type: ignore[override]
        a = self.a
        if ahi is None:
            ahi = len(a)
        get = self.b2j.get
        cost = sum(len(get(a[i], ())) for i in range(alo, ahi))
        self._budget.charge(cost + (ahi - alo) + CALL_COST)
        return super().find_longest_match(alo, ahi, blo, bhi)


def _range(start: int, stop: int) -> str:
    """The range of an ``@@`` line, as ``difflib`` writes it."""
    beginning = start + 1
    length = stop - start
    if length == 1:
        return str(beginning)
    if not length:
        beginning -= 1
    return f"{beginning},{length}"


def _trim(old: Sequence[str], new: Sequence[str], context: int) -> tuple[int, int, int]:
    """The common head and tail. Return ``(start, old_end, new_end)`` of the part
    to compare, with *context* lines kept on each side so the hunks stay equal."""
    top = min(len(old), len(new))
    head = 0
    while head < top and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < top - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    start = max(0, head - context)
    keep = min(tail, context)
    return start, len(old) - tail + keep, len(new) - tail + keep


def changed_part(old: Sequence[str], new: Sequence[str]) -> tuple[int, int, int]:
    """``(first changed line, lines of old in the change, lines of new in it)``."""
    start, old_end, new_end = _trim(old, new, 0)
    return start, old_end - start, new_end - start


def _diff(
    a: Sequence[str],
    b: Sequence[str],
    fromfile: str,
    tofile: str,
    start: int,
    budget: Budget,
    n: int,
) -> list[str]:
    """The unified diff of two slices that begin at line *start* of their files."""
    out: list[str] = []
    for group in _Matcher(a, b, budget).get_grouped_opcodes(n):
        if not out:
            out += [f"--- {fromfile}", f"+++ {tofile}"]
        first, last = group[0], group[-1]
        out.append(
            f"@@ -{_range(first[1] + start, last[2] + start)} "
            f"+{_range(first[3] + start, last[4] + start)} @@"
        )
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                out.extend(" " + line for line in a[i1:i2])
                continue
            if tag in ("replace", "delete"):
                out.extend("-" + line for line in a[i1:i2])
            if tag in ("replace", "insert"):
                out.extend("+" + line for line in b[j1:j2])
    return out


def bounded_unified_diff(
    old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str, budget: Budget, n: int = 0
) -> list[str]:
    """What ``difflib.unified_diff(old, new, fromfile, tofile, lineterm="", n=n)``
    gives. Raise :class:`TooFar` when the work passes the budget.

    The whole files go first, with a small try-budget, so an ordinary edit gives the
    same text as ``difflib`` (it picks the same line among equal lines). When that
    is too dear, the common head and tail are cut and only the middle is compared.
    The work of both tries is charged to *budget*."""
    if old == new:
        return []
    if not old or not new:  # a new or an emptied file: no matching, so no budget
        lines = new if not old else old
        sign = "+" if not old else "-"
        count = len(lines)
        span = f"-0,0 +1,{count}" if not old else f"-1,{count} +0,0"
        if count == 1:
            span = span.replace(",1", "")
        return [
            f"--- {fromfile}",
            f"+++ {tofile}",
            f"@@ {span} @@",
            *(sign + line for line in lines),
        ]
    room = min(FULL_TRY, budget.limit - budget.spent)
    attempt = Budget(max(room, 0))
    try:
        out = _diff(old, new, fromfile, tofile, 0, attempt, n)
    except TooFar:
        budget.charge(attempt.spent)
    else:
        budget.charge(attempt.spent)
        return out
    start, old_end, new_end = _trim(old, new, n)
    return _diff(old[start:old_end], new[start:new_end], fromfile, tofile, start, budget, n)


def count_words(old: Sequence[str], new: Sequence[str]) -> str:
    """The count line, in plain words, for a change too large to show."""
    _, gone, came = changed_part(old, new)
    return (
        f"The change is too large to show line by line. The changed part holds "
        f"{came} new lines and {gone} old lines."
    )


def summary_lines(old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str) -> list[str]:
    """The diff of a file that is too large to show: two header lines, one range
    line and the count in words."""
    start, gone, came = changed_part(old, new)
    if not gone and not came:
        return []
    return [
        f"--- {fromfile}",
        f"+++ {tofile}",
        f"@@ -{_range(start, start + gone)} +{_range(start, start + came)} @@",
        count_words(old, new),
    ]


def unified_or_summary(
    old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str, budget: Budget, n: int = 0
) -> list[str]:
    """The bounded diff, or the count lines when the budget is spent."""
    try:
        return bounded_unified_diff(old, new, fromfile, tofile, budget, n)
    except TooFar:
        return summary_lines(old, new, fromfile, tofile)
