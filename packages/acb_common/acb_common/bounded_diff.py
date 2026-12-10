"""A line diff with a fixed ceiling on its work (task 5988).

``difflib`` can cost seconds on text that a member or a model wrote. Its time is
not lines times lines. It is the cost of each ``find_longest_match`` step, and a
diff makes many steps. A thread does not help, because Python holds the GIL.

This module counts the real inner work of each step in a :class:`Budget`, and it
raises :class:`TooFar` before a step that would pass the limit. One budget serves
a whole request, so twenty files share one ceiling. For text that stays inside the
budget the output is the same as ``difflib.unified_diff``.

A diff must never hide a changed line. So no path of this module gives a count
instead of lines. A file that finds no budget gets a plain diff that needs no
matcher: :func:`plain_diff`, one hunk of every changed line.

Fence: ``tests/unit/test_bounded_diff.py`` pins the output and the steps.
"""

from __future__ import annotations

import difflib
from bisect import bisect_left
from collections import Counter
from collections.abc import Sequence

#: Steps that one request may spend. A step costs about 0.5 us of CPU in all.
DEFAULT_LIMIT = 300_000
#: The part of the budget that one file may spend on a diff of the whole files.
FULL_TRY = 60_000
#: The cost of each line to build the matcher or to find anchors.
LINE_COST = 2
#: The cost that each ``find_longest_match`` call adds on top of its inner loop.
CALL_COST = 16
#: A middle of more lines than this (both sides) is split at anchor lines first.
ANCHOR_FROM = 1_000


class TooFar(Exception):  # noqa: N818 - a signal, not an error
    """The budget is spent. The caller gives a plain diff."""


class Budget:
    """The steps that a request may still spend. ``spent`` never passes ``limit``."""

    def __init__(self, limit: int = DEFAULT_LIMIT) -> None:
        self.limit = limit
        self.spent = 0

    def charge(self, steps: int) -> None:
        if self.spent + steps > self.limit:
            raise TooFar
        self.spent += steps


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


def _diff(
    a: Sequence[str],
    b: Sequence[str],
    fromfile: str,
    tofile: str,
    astart: int,
    bstart: int,
    budget: Budget,
    n: int,
) -> list[str]:
    """The unified diff of two slices that begin at line *astart* and *bstart*."""
    out: list[str] = []
    for group in _Matcher(a, b, budget).get_grouped_opcodes(n):
        if not out:
            out += [f"--- {fromfile}", f"+++ {tofile}"]
        first, last = group[0], group[-1]
        out.append(
            f"@@ -{_range(first[1] + astart, last[2] + astart)} "
            f"+{_range(first[3] + bstart, last[4] + bstart)} @@"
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


def _hunk(old: Sequence[str], new: Sequence[str], astart: int, bstart: int) -> list[str]:
    """ONE hunk: each old line as ``-``, each new line as ``+``. No matcher."""
    if not old and not new:
        return []
    return [
        f"@@ -{_range(astart, astart + len(old))} +{_range(bstart, bstart + len(new))} @@",
        *("-" + line for line in old),
        *("+" + line for line in new),
    ]


def plain_diff(old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str) -> list[str]:
    """The true diff that needs no matcher. The common head and tail are cut, and
    ONE hunk holds every old line of the middle as ``-`` and every new line as
    ``+``. It is linear. It shows every changed line, so a member never loses one
    that a real diff would show."""
    start, old_end, new_end = _trim(old, new, 0)
    hunk = _hunk(old[start:old_end], new[start:new_end], start, start)
    return [f"--- {fromfile}", f"+++ {tofile}", *hunk] if hunk else []


def _anchors(a: Sequence[str], b: Sequence[str]) -> list[tuple[int, int]]:
    """Pairs ``(i, j)`` of lines that occur once in each side and keep their order
    (the longest such chain). Linear in the lines, and a sure match."""
    count_a, count_b = Counter(a), Counter(b)
    at_b = {line: j for j, line in enumerate(b) if count_b[line] == 1 and count_a.get(line) == 1}
    seq = [(i, at_b[line]) for i, line in enumerate(a) if line in at_b]
    tails: list[int] = []  # the least j that ends a chain of each length
    ends: list[int] = []  # the index in seq of that end
    back = [-1] * len(seq)
    for k, (_, j) in enumerate(seq):
        at = bisect_left(tails, j)
        if at == len(tails):
            tails.append(j)
            ends.append(k)
        else:
            tails[at] = j
            ends[at] = k
        back[k] = ends[at - 1] if at else -1
    chain: list[tuple[int, int]] = []
    k = ends[-1] if ends else -1
    while k >= 0:
        chain.append(seq[k])
        k = back[k]
    chain.reverse()
    return chain


def _anchored(
    a: Sequence[str], b: Sequence[str], fromfile: str, tofile: str, start: int, budget: Budget
) -> list[str]:
    """The diff of a big middle: cut it at the anchor lines, and diff each gap. A
    gap that finds no budget gets one plain hunk. Each hunk has no context."""
    budget.charge(LINE_COST * (len(a) + len(b)))
    out: list[str] = []
    cur_a = cur_b = 0
    for i, j in [*_anchors(a, b), (len(a), len(b))]:
        ga, gb = a[cur_a:i], b[cur_b:j]
        s, a_end, b_end = _trim(ga, gb, 0)
        astart, bstart = start + cur_a + s, start + cur_b + s
        ga, gb = ga[s:a_end], gb[s:b_end]
        cur_a, cur_b = i + 1, j + 1
        if not ga and not gb:
            continue
        try:
            part = _diff(ga, gb, fromfile, tofile, astart, bstart, budget, 0)[2:]
        except TooFar:
            part = _hunk(ga, gb, astart, bstart)
        out.extend(part)
    return [f"--- {fromfile}", f"+++ {tofile}", *out] if out else []


def bounded_unified_diff(
    old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str, budget: Budget, n: int = 0
) -> list[str]:
    """What ``difflib.unified_diff(old, new, fromfile, tofile, lineterm="", n=n)``
    gives. Raise :class:`TooFar` when the work passes the budget.

    The whole files go first, with a small try-budget, so an ordinary edit gives the
    same text as ``difflib``. When that is too dear, the common head and tail are
    cut. A middle of more than :data:`ANCHOR_FROM` lines is split at the lines that
    occur once on each side, and each gap is diffed alone. Then the text can differ
    from ``difflib`` by an equal anchor line, on a few edits of about 5,000 lines or
    more (accepted). The work of every try is charged to *budget*."""
    if old == new:
        return []
    if not old or not new:  # a new or an emptied file: no matching, so no budget
        lines = old or new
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
    attempt = Budget(max(min(FULL_TRY, budget.limit - budget.spent), 0))
    try:
        out = _diff(old, new, fromfile, tofile, 0, 0, attempt, n)
    except TooFar:
        budget.charge(attempt.spent)
    else:
        budget.charge(attempt.spent)
        return out
    start, old_end, new_end = _trim(old, new, n)
    a, b = old[start:old_end], new[start:new_end]
    if len(a) + len(b) > ANCHOR_FROM:
        return _anchored(a, b, fromfile, tofile, start, budget)
    return _diff(a, b, fromfile, tofile, start, start, budget, n)


def unified_or_plain(
    old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str, budget: Budget, n: int = 0
) -> list[str]:
    """The bounded diff, or :func:`plain_diff` when the budget is spent."""
    try:
        return bounded_unified_diff(old, new, fromfile, tofile, budget, n)
    except TooFar:
        return plain_diff(old, new, fromfile, tofile)


def diff_many(
    items: Sequence[tuple[Sequence[str], Sequence[str], str, str]], budget: Budget, n: int = 0
) -> list[list[str]]:
    """The diff of each ``(old, new, fromfile, tofile)`` item, in the order given.
    The budget goes to the smallest item first, so one big file cannot take the
    matcher from the others. A file that finds no budget gets :func:`plain_diff`."""
    order = sorted(range(len(items)), key=lambda k: len(items[k][0]) + len(items[k][1]))
    out: list[list[str]] = [[] for _ in items]
    for k in order:
        old, new, fromfile, tofile = items[k]
        out[k] = unified_or_plain(old, new, fromfile, tofile, budget, n)
    return out
