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

CIV-4e-1c (task 4671): the budget follows the speed of the run. pytest-xdist
makes each test slower, and so does a slow runner. ``DURATIONS_BASIS`` in the
test file holds the slowdown of the timings in ``.test_durations`` against the
timings that ``BUDGET_S`` was set on. Each refresh multiplies it by
``run_slowdown``: the median ratio, new cost over recorded cost, of the files
that cost at least ``PROBE_MIN_S``. Both rules then compare a cost with the
limit times the basis. So a uniform slowdown flags no file, and a file that
grew more than the run as a whole still crosses. The rule needs no worker
count. The file then holds mostly the newest run, so the product of the ratios
tracks the speed of that run. It does not add up the noise of each run.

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
_BASIS_START = "DURATIONS_BASIS: float = "
#: CIV-4e-1c. A file is a probe of the run speed when its recorded cost is at
#: least this. On 2026-12-01 the files of 20 s to 60 s ran 1.32 times slower
#: under xdist -n 4, and the files of 5 s or more 1.34 times. Smaller files
#: slow down more (1.59 under 1 s), so they would set the budget too high.
PROBE_MIN_S = 5.0
#: With fewer probe files than this, the run speed is unknown and the basis
#: stays the same. A real FULL run has about 290.
PROBE_MIN_FILES = 20


def file_costs(durations: dict[str, float]) -> dict[str, float]:
    cost: dict[str, float] = defaultdict(float)
    for key, seconds in durations.items():
        cost[key.partition("::")[0]] += seconds
    return cost


def over_budget(durations: dict[str, float], scanners: set[str], basis: float = 1.0) -> set[str]:
    """The scanners that cost more than the budget. ``basis`` is the slowdown
    of ``durations`` (``DURATIONS_BASIS``), so the limit is ``BUDGET_S * basis``."""
    cost = file_costs(durations)
    return {f for f in scanners if cost[f] > BUDGET_S * basis}


def stale_entries(durations: dict[str, float], listed_files: set[str], basis: float = 1.0) -> set[str]:
    cost = file_costs(durations)
    return {f for f in listed_files if cost[f] < LEAVE_BELOW_S * basis}


def run_slowdown(old: dict[str, float], new: dict[str, float]) -> float:
    """CIV-4e-1c. How much slower ``new`` ran than ``old``: the median ratio
    of the file costs, over the files that cost at least ``PROBE_MIN_S`` in
    ``old`` and that ran in ``new``. It is 1.0 with too few such files."""
    before, after = file_costs(old), file_costs(new)
    ratios = sorted(
        after[f] / before[f] for f in before if before[f] >= PROBE_MIN_S and after.get(f, 0) > 0
    )
    if len(ratios) < PROBE_MIN_FILES:
        return 1.0
    mid = len(ratios) // 2
    return ratios[mid] if len(ratios) % 2 else (ratios[mid - 1] + ratios[mid]) / 2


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


def basis(text: str) -> float:
    """The ``DURATIONS_BASIS`` literal of the test file text."""
    for node in ast.parse(text).body:
        target = node.target if isinstance(node, ast.AnnAssign) else None
        if isinstance(target, ast.Name) and target.id == "DURATIONS_BASIS" and node.value is not None:
            return float(ast.literal_eval(node.value))
    raise ValueError("DURATIONS_BASIS is not in the text")


def crossed(
    old: dict[str, float],
    new: dict[str, float],
    scanners: set[str],
    listed_files: set[str],
    basis: float = 1.0,
) -> dict[str, float]:
    """The scanners over the budget that the list does not hold, with their cost.

    ``old`` is not subtracted. A file that was already over in ``old`` and is
    still unlisted is recorded too: it can become a scanner through a change
    to the scanner rules (``scripts/affected_tests.py``) with no edit of its
    own, and a later full audit would then turn the refresh PR red."""
    del old  # kept in the signature for the callers and the body text
    cost = file_costs(new)
    files = over_budget(new, scanners, basis) - listed_files
    return {f: cost[f] for f in sorted(files)}


def refresh_list(
    text: str,
    old: dict[str, float],
    new: dict[str, float],
    scanners: set[str],
    stamp: str,
    slowdown: float = 1.0,
) -> tuple[str, dict[str, float], set[str], float]:
    """The new test file text, the files it adds, the files it drops, and the
    new ``DURATIONS_BASIS``.

    The new basis is the old basis times ``slowdown`` (``run_slowdown``). It
    adds each scanner that crosses the budget at that basis. It drops each
    listed file under ``LEAVE_BELOW_S`` at that basis. A refresh that edits the
    file is a full audit (``AUDIT_PATHS``). The fence reads the same basis, so
    the audit stays green."""
    have = listed(text)
    old_basis = basis(text)
    new_basis = round(old_basis * slowdown, 3)
    added = crossed(old, new, scanners, set(have), new_basis)
    dropped = stale_entries(new, set(have), new_basis)
    if new_basis != old_basis:
        text = "".join(
            f"{_BASIS_START}{new_basis}\n" if line.startswith(_BASIS_START) else line
            for line in text.splitlines(keepends=True)
        )
    if not added and not dropped:
        return text, added, dropped, new_basis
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
    assert basis(out) == new_basis
    return out, added, dropped, new_basis


def body_block(
    added: dict[str, float],
    dropped: set[str],
    slowdown: float = 1.0,
    old_basis: float = 1.0,
    new_basis: float = 1.0,
) -> str:
    """The lines of the refresh PR body that name the changes to ``OVER_BUDGET``."""
    limit, leave = BUDGET_S * new_basis, LEAVE_BELOW_S * new_basis
    out = [
        f"New over budget (scanner files over {BUDGET_S:.0f} s x {new_basis} = {limit:.1f} s, "
        "added to OVER_BUDGET):"
    ]
    out += [f"- {f}: {s:.1f} s" for f, s in added.items()] or ["- none"]
    if dropped:
        out.append(f"Left OVER_BUDGET (under {LEAVE_BELOW_S:.0f} s x {new_basis} = {leave:.1f} s):")
        out += [f"- {f}" for f in sorted(dropped)]
    out.append(
        f"Run slowdown against the recorded file: {slowdown:.2f} (median over the files of "
        f"{PROBE_MIN_S:.0f} s or more). DURATIONS_BASIS {old_basis} -> {new_basis}."
    )
    return "\n".join(out)
