"""CIV-33d and CIV-4e-1 (task 4495): the scanner budget, in one place.

Two readers share it. ``tests/unit/test_scanner_budget.py`` is the fence of a
pull request. ``scripts/refresh_test_durations.py`` is the daily timing
refresh. The list of known debt, ``OVER_BUDGET``, stays a literal in the test
file. The refresh reads it with ``listed`` and writes it with ``refresh_list``.

A scanner file is a test file that ``affected_tests.scanning_tests`` adds to
each selection with a Python change. Its cost is the sum of its entries in
``.test_durations``. A new scanner has no timing at its own pull request, so the
refresh that first gives it a cost over the budget records it in
``OVER_BUDGET`` and names it in the refresh PR body.

Fence: tests/unit/test_scanner_budget.py, tests/unit/test_refresh_test_durations.py.
"""

from __future__ import annotations

import ast
import functools
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests  # noqa: E402

BUDGET_S = 30.0
#: A listed file must leave the list only below this cost. The margin
#: absorbs the normal drift between two timing refreshes.
LEAVE_BELOW_S = 20.0
#: The file that holds ``OVER_BUDGET``.
TEST_FILE = "tests/unit/test_scanner_budget.py"
#: A change to one of these paths is a full audit: both rules check every file.
AUDIT_PATHS = frozenset({TEST_FILE, "scripts/scanner_budget.py"})
#: The task that a refresh names for each file it adds to ``OVER_BUDGET``.
REFRESH_TASK = "task 4495"

_LIST_START = "OVER_BUDGET: dict[str, str] = {"


def file_costs(durations: dict[str, float]) -> dict[str, float]:
    cost: dict[str, float] = defaultdict(float)
    for key, seconds in durations.items():
        cost[key.partition("::")[0]] += seconds
    return cost


def over_budget(durations: dict[str, float], scanners: set[str]) -> set[str]:
    cost = file_costs(durations)
    return {f for f in scanners if cost[f] > BUDGET_S}


def stale_entries(durations: dict[str, float], listed_files: set[str]) -> set[str]:
    cost = file_costs(durations)
    return {f for f in listed_files if cost[f] < LEAVE_BELOW_S}


@functools.cache
def _scanner_files_cached(root: Path) -> frozenset[str]:
    tests = affected_tests._texts(sorted((root / "tests" / "unit").glob("test_*.py")), root)
    return frozenset(affected_tests.scanning_tests(tests))


def scanner_files(root: Path = ROOT) -> set[str]:
    return set(_scanner_files_cached(root))


def listed(text: str) -> dict[str, str]:
    """The ``OVER_BUDGET`` literal of the test file text."""
    for node in ast.parse(text).body:
        target = node.target if isinstance(node, ast.AnnAssign) else None
        if isinstance(target, ast.Name) and target.id == "OVER_BUDGET" and node.value is not None:
            return dict(ast.literal_eval(node.value))
    raise ValueError("OVER_BUDGET is not in the text")


def crossed(
    old: dict[str, float], new: dict[str, float], scanners: set[str], listed_files: set[str]
) -> dict[str, float]:
    """The scanners over the budget that the list does not hold, with their cost.

    ``old`` is not subtracted. A file that was already over in ``old`` and is
    still unlisted is recorded too: it can become a scanner through a change
    to the scanner rules (``scripts/affected_tests.py``) with no edit of its
    own, and a later full audit would then turn the refresh PR red."""
    del old  # kept in the signature for the callers and the body text
    cost = file_costs(new)
    files = over_budget(new, scanners) - listed_files
    return {f: cost[f] for f in sorted(files)}


def refresh_list(
    text: str, old: dict[str, float], new: dict[str, float], scanners: set[str], stamp: str
) -> tuple[str, dict[str, float], set[str]]:
    """The new test file text, the files it adds, and the files it drops.

    It adds each scanner that crosses the budget. It drops each listed file
    under ``LEAVE_BELOW_S``. A refresh that edits the file is a full audit
    (``AUDIT_PATHS``), so both changes keep that audit green."""
    have = listed(text)
    added = crossed(old, new, scanners, set(have))
    dropped = stale_entries(new, set(have))
    if not added and not dropped:
        return text, added, dropped
    lines = text.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line.startswith(_LIST_START))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].rstrip() == "}")
    body = [
        line for line in lines[start + 1:end]
        if not any(line.lstrip().startswith(f'"{f}":') for f in dropped)
    ]
    if added:
        body.append(f"    # Over the budget in the refresh of {stamp} (CIV-4e-1).\n")
        body += [
            f'    "{f}": "{REFRESH_TASK}, new in the refresh of {stamp}, {s:.0f} s",\n'
            for f, s in added.items()
        ]
    out = "".join(lines[: start + 1] + body + lines[end:])
    assert set(listed(out)) == (set(have) - dropped) | set(added)
    return out, added, dropped


def body_block(added: dict[str, float], dropped: set[str]) -> str:
    """The lines of the refresh PR body that name the changes to ``OVER_BUDGET``."""
    out = [f"New over budget (scanner files over {BUDGET_S:.0f} s, added to OVER_BUDGET):"]
    out += [f"- {f}: {s:.1f} s" for f, s in added.items()] or ["- none"]
    if dropped:
        out.append(f"Left OVER_BUDGET (under {LEAVE_BELOW_S:.0f} s):")
        out += [f"- {f}" for f in sorted(dropped)]
    return "\n".join(out)
