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
from collections.abc import Sequence

#: Steps that one request may spend. A step costs about 0.5 us of CPU in all.
DEFAULT_LIMIT = 300_000
#: The part of the budget that one file may spend on a diff of the whole files.
FULL_TRY = 60_000
#: The cost of each line to build the matcher or to find anchors.
LINE_COST = 2
#: The cost that each ``find_longest_match`` call adds on top of its inner loop.
CALL_COST = 16
#: Steps of Myers' diff that one request may spend (a diagonal visit or a line).
MYERS_LIMIT = 1_500_000
#: Myers stops at this edit distance. A diff that is farther has no small hunk.
MYERS_MAX_D = 200


class TooFar(Exception):
    """The budget is spent. The caller gives a plain diff."""


class PlainDiff(list):
    """A diff from :func:`plain_diff`. A caller that has a cap on its rows puts it
    last, so it never takes the rows of the other files."""


class Budget:
    """The steps that a request may still spend. ``spent`` never passes ``limit``."""

    def __init__(self, limit: int = DEFAULT_LIMIT, myers_limit: int = MYERS_LIMIT) -> None:
        self.limit = limit
        self.spent = 0
        self.myers_limit = myers_limit
        self.myers_spent = 0

    def charge_myers(self, steps: int) -> None:
        self.myers_spent += steps
        if self.myers_spent > self.myers_limit:
            raise TooFar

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
    return PlainDiff([f"--- {fromfile}", f"+++ {tofile}", *hunk]) if hunk else PlainDiff()


def _myers_edits(a: list[int], b: list[int], budget: Budget) -> tuple[bytearray, bytearray]:
    """Myers' greedy O(ND) diff of two lists of line ids. Return a flag for each old
    line that is deleted and a flag for each new line that is added. Raise
    :class:`TooFar` when D passes :data:`MYERS_MAX_D` or the steps pass the budget.
    It does not care about repeated lines. Its cost is about lines times D."""
    n, m = len(a), len(b)
    dmax = min(n + m, MYERS_MAX_D)
    off = dmax + 1
    v = [0] * (2 * dmax + 3)
    trace: list[list[int]] = []
    found = -1
    for d in range(dmax + 1):
        trace.append(v[:])
        steps = d + 1
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v[off + k - 1] < v[off + k + 1]):
                x = v[off + k + 1]
            else:
                x = v[off + k - 1] + 1
            y = x - k
            begin = x
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            steps += x - begin
            v[off + k] = x
            if x >= n and y >= m:
                found = d
                break
        budget.charge_myers(steps + len(v) // 8)
        if found >= 0:
            break
    if found < 0:
        raise TooFar
    gone, came = bytearray(n), bytearray(m)
    x, y = n, m
    for d in range(found, 0, -1):
        prev = trace[d]
        k = x - y
        pk = k + 1 if k == -d or (k != d and prev[off + k - 1] < prev[off + k + 1]) else k - 1
        px = prev[off + pk]
        py = px - pk
        if pk == k + 1:
            came[py] = 1  # a line of b is added
        else:
            gone[px] = 1  # a line of a is deleted
        x, y = px, py
    return gone, came


def _myers_diff(
    a: Sequence[str], b: Sequence[str], fromfile: str, tofile: str, start: int, budget: Budget
) -> list[str]:
    """The diff of two slices that begin at line *start*, from Myers' edit script,
    as hunks with no context. Raise :class:`TooFar` when it is too dear."""
    budget.charge_myers(len(a) + len(b))
    ids: dict[str, int] = {}
    ia = [ids.setdefault(line, len(ids)) for line in a]
    ib = [ids.setdefault(line, len(ids)) for line in b]
    gone, came = _myers_edits(ia, ib, budget)
    out: list[str] = []
    i = j = 0
    n, m = len(a), len(b)
    while i < n or j < m:
        if (i < n and gone[i]) or (j < m and came[j]):
            i0, j0 = i, j
            while (i < n and gone[i]) or (j < m and came[j]):
                if i < n and gone[i]:
                    i += 1
                if j < m and came[j]:
                    j += 1
            out.extend(_hunk(a[i0:i], b[j0:j], start + i0, start + j0))
        else:
            i += 1
            j += 1
    return [f"--- {fromfile}", f"+++ {tofile}", *out] if out else []


def bounded_unified_diff(
    old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str, budget: Budget, n: int = 0
) -> list[str]:
    """What ``difflib.unified_diff(old, new, fromfile, tofile, lineterm="", n=n)``
    gives. Raise :class:`TooFar` when the work passes the budget.

    The whole files go first, with a small try-budget, so an ordinary edit gives the
    same text as ``difflib``. When that is too dear, the common head and tail are
    cut, and the middle goes to the budgeted ``difflib``. When that is too dear, the
    middle goes to Myers' O(ND) diff (:func:`_myers_diff`), which has its own step
    budget and does not care about repeated lines. Then the text can differ from
    ``difflib`` by an equal line, and it has no context lines (accepted). Past that,
    :class:`TooFar` is raised. The work of every try is charged to *budget*."""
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
    try:
        return _diff(a, b, fromfile, tofile, start, start, budget, n)
    except TooFar:
        return _myers_diff(a, b, fromfile, tofile, start, budget)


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
