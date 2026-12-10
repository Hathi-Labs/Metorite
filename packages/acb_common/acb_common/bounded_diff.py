"""A line diff that stops at a fixed amount of work (task 5988).

``difflib`` can take seconds on text that a member or a model wrote. Its time is
not lines times lines. It is the cost of each ``find_longest_match`` step.

The caller runs the diff in a thread (``asyncio.to_thread``). The diff is pure
Python, so the interpreter switches threads and the event loop stays alive. This
module is only the stop. A :class:`Budget` counts the real inner work of each
step, and it raises :class:`TooFar` before a step that would pass the limit. One
budget serves a request. Text that stays inside it gives exactly what
``difflib.unified_diff`` gives. A file that goes past it gets no line diff, and the
caller says so in words.

Fence: ``tests/unit/test_bounded_diff.py``.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence

#: Steps that one request may spend. About 3 s of work in a thread.
DEFAULT_LIMIT = 6_000_000
#: The cost that each ``find_longest_match`` call adds on top of its inner loop.
CALL_COST = 16


class TooFar(Exception):
    """The budget is spent. The file gets no line diff."""


class Budget:
    """The steps that a request may still spend. ``spent`` never passes ``limit``."""

    def __init__(self, limit: int = DEFAULT_LIMIT) -> None:
        self.limit = limit
        self.spent = 0

    def charge(self, steps: int) -> None:
        if self.spent + steps > self.limit:
            raise TooFar
        self.spent += steps

    def share(self) -> Budget:
        """The budget of one file: what is left, less a twentieth. A hostile file
        cannot take the last steps, so a small file after it still gets its lines."""
        left = self.limit - self.spent
        return Budget(left - left // 20)


class _Matcher(difflib.SequenceMatcher):
    """A matcher that counts the work of each step before it does the step."""

    def __init__(self, a: Sequence[str], b: Sequence[str], budget: Budget) -> None:
        budget.charge(len(a) + len(b) + CALL_COST)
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


def unified_diff(
    old: Sequence[str],
    new: Sequence[str],
    fromfile: str,
    tofile: str,
    budget: Budget,
    n: int = 0,
) -> list[str]:
    """What ``difflib.unified_diff(old, new, fromfile, tofile, lineterm="", n=n)``
    gives, line for line. The file may spend half of what is left of *budget*.
    Raise :class:`TooFar` when it needs more."""
    mine = budget.share()
    try:
        return _unified(old, new, fromfile, tofile, mine, n)
    finally:
        budget.spent += mine.spent


def _unified(
    old: Sequence[str], new: Sequence[str], fromfile: str, tofile: str, budget: Budget, n: int
) -> list[str]:
    out: list[str] = []
    for group in _Matcher(old, new, budget).get_grouped_opcodes(n):
        if not out:
            out += [f"--- {fromfile}", f"+++ {tofile}"]
        first, last = group[0], group[-1]
        out.append(f"@@ -{_range(first[1], last[2])} +{_range(first[3], last[4])} @@")
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                out.extend(" " + line for line in old[i1:i2])
                continue
            if tag in ("replace", "delete"):
                out.extend("-" + line for line in old[i1:i2])
            if tag in ("replace", "insert"):
                out.extend("+" + line for line in new[j1:j2])
    return out
