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
makes each test slower, and so does a slow runner. ``ANCHOR_FILE`` holds fixed
file costs from xdist FULL runs of merged PRs. So every cost, ``BUDGET_S``
included, is in xdist seconds (CIV-4e-1d, task 4905). ``durations_basis`` is
the median ratio, cost in ``.test_durations`` over anchor cost, of the anchor
files. It reads nothing but those two files, so it holds no state. Noise and a
hand edit cannot add up from one refresh to the next. Both rules compare a cost
with the limit times the basis. So a uniform slowdown flags no file, and a file
that grew more than the run as a whole still crosses. The rule needs no worker
count. The basis is never under 1.0, so the limit is never under ``BUDGET_S``.
A raw median outside ``BASIS_BAND`` fails loud: re-anchor, or refresh the file.
To re-anchor, run ``python scripts/scanner_budget.py --anchor`` (see ``main``)
in a PR of its own. ``ANCHOR_FILE`` is in ``AUDIT_PATHS``, so that PR is a full
audit.

Fence: tests/unit/test_scanner_budget.py, tests/unit/test_refresh_test_durations.py.
"""

from __future__ import annotations

import argparse
import ast
import functools
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests  # noqa: E402

#: CIV-4e-1d. In seconds of an xdist -n 4 FULL run, the unit of the anchor. The
#: old limit was 30 s of a serial run. The xdist runs of 2026-12-02 read 1.68
#: times slower, so 50 s keeps the same limit (30 x 1.68).
BUDGET_S = 50.0
#: A listed file must leave the list only below this cost. The margin
#: absorbs the normal drift between two timing refreshes.
LEAVE_BELOW_S = 34.0
#: The file that holds ``OVER_BUDGET``.
TEST_FILE = "tests/unit/test_scanner_budget.py"
#: CIV-4e-1c. The fixed anchor of the run speed. ``--anchor`` writes it.
ANCHOR_FILE = "scripts/scanner_budget_anchor.json"
#: A change to one of these paths is a full audit: both rules check every file.
AUDIT_PATHS = frozenset({TEST_FILE, "scripts/scanner_budget.py", ANCHOR_FILE})
#: The task that a refresh names for each file it adds to ``OVER_BUDGET``.
REFRESH_TASK = "task 4495"

_LIST_START = "OVER_BUDGET: dict[str, str] = {"
#: CIV-4e-1c. A file is in the anchor when its anchor cost is at least this.
#: The anchor cost selects it, never the new cost. On 2026-12-01 the files of
#: 20 s to 60 s ran 1.32 times slower under xdist -n 4, and the files of 5 s to
#: 20 s 1.34 times. Smaller files slow down more (1.59 under 1 s), so they would
#: set the budget too high.
PROBE_MIN_S = 5.0
#: With fewer anchor files than this in the durations, the anchor is too old.
#: The anchor of 2026-12-01 holds 387 files.
PROBE_MIN_FILES = 100
#: A raw median outside this band is not a run speed. It is a broken run, a
#: broken hand edit or an old anchor. On 2026-12-02 five xdist runs read 0.88 to
#: 1.00 against the xdist anchor. A serial run reads about 0.6.
BASIS_BAND = (0.5, 3.0)
#: ADVISORY (R7: the refresh prints a line, and nothing fails). The basis
#: follows the growth of the suite as well as the run speed. So the refresh PR
#: body says ``RE-ANCHOR DUE`` when the raw basis leaves this band, or when
#: fewer than ``REANCHOR_MIN_FILES`` anchor files ran. Fence of the line:
#: tests/unit/test_refresh_test_durations.py.
REANCHOR_BAND = (0.9, 1.1)
REANCHOR_MIN_FILES = 200


class BasisError(ValueError):
    """The durations and the anchor give no run speed. Fail loud."""


def file_costs(durations: dict[str, float]) -> dict[str, float]:
    cost: dict[str, float] = defaultdict(float)
    for key, seconds in durations.items():
        cost[key.partition("::")[0]] += seconds
    return cost


def over_budget(durations: dict[str, float], scanners: set[str], basis: float = 1.0) -> set[str]:
    """The scanners that cost more than the budget. ``basis`` is the
    ``durations_basis`` of ``durations``, so the limit is ``BUDGET_S * basis``."""
    cost = file_costs(durations)
    return {f for f in scanners if cost[f] > BUDGET_S * basis}


def stale_entries(durations: dict[str, float], listed_files: set[str], basis: float = 1.0) -> set[str]:
    cost = file_costs(durations)
    return {f for f in listed_files if cost[f] < LEAVE_BELOW_S * basis}


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2


def raw_basis(durations: dict[str, float], anchor: dict[str, float]) -> tuple[float, int]:
    """The median of ``cost / anchor cost`` over the anchor files of
    ``PROBE_MIN_S`` or more that have a cost, and the count of those files."""
    cost = file_costs(durations)
    ratios = [cost[f] / a for f, a in anchor.items() if a >= PROBE_MIN_S and cost.get(f, 0) > 0]
    return (_median(ratios) if ratios else 0.0), len(ratios)


def durations_basis(durations: dict[str, float], anchor: dict[str, float]) -> float:
    """CIV-4e-1c. The slowdown of ``durations`` against the fixed anchor.

    It is the raw median, never under 1.0, at 3 places. It raises
    ``BasisError`` with too few anchor files or a raw median outside
    ``BASIS_BAND``."""
    raw, n = raw_basis(durations, anchor)
    if n < PROBE_MIN_FILES:
        raise BasisError(
            f"only {n} anchor files have a cost, under {PROBE_MIN_FILES}. Re-anchor {ANCHOR_FILE}."
        )
    lo, hi = BASIS_BAND
    if not lo <= raw <= hi:
        raise BasisError(
            f"the median slowdown against {ANCHOR_FILE} is {raw:.3f}, outside {BASIS_BAND}. "
            "The timings are broken, or the anchor is old."
        )
    return round(max(1.0, raw), 3)


def load_anchor(root: Path = ROOT) -> dict[str, float]:
    data = json.loads((root / ANCHOR_FILE).read_text(encoding="utf-8"))
    return {str(k): float(v) for k, v in data["files"].items()}


def make_anchor(runs: list[dict[str, float]]) -> dict[str, float]:
    """The anchor of some xdist FULL runs: the median cost of each file that
    is in every run, for each median of ``PROBE_MIN_S`` or more."""
    costs = [file_costs(r) for r in runs]
    common = set.intersection(*(set(c) for c in costs))
    med = {f: round(_median([c[f] for c in costs]), 3) for f in common}
    return dict(sorted((f, v) for f, v in med.items() if v >= PROBE_MIN_S))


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
    anchor: dict[str, float],
) -> tuple[str, dict[str, float], set[str], float]:
    """The new test file text, the files it adds, the files it drops, and the
    basis of ``new``.

    The basis is ``durations_basis(new, anchor)``. It reads no basis of an
    earlier refresh. It adds each scanner that crosses the budget at that
    basis. It drops each listed file under ``LEAVE_BELOW_S`` at that basis. A
    refresh that edits the file is a full audit (``AUDIT_PATHS``). The fence
    computes the same basis from the same file, so the audit stays green."""
    have = listed(text)
    new_basis = durations_basis(new, anchor)
    added = crossed(old, new, scanners, set(have), new_basis)
    dropped = stale_entries(new, set(have), new_basis)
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
    return out, added, dropped, new_basis


def reanchor_due(raw: float, ran: int) -> str | None:
    """The ``RE-ANCHOR DUE`` line of the refresh PR body, or None."""
    lo, hi = REANCHOR_BAND
    if lo <= raw <= hi and ran >= REANCHOR_MIN_FILES:
        return None
    return (
        f"RE-ANCHOR DUE: the raw basis is {raw:.3f} (want {lo} to {hi}), and {ran} anchor files "
        f"ran (want {REANCHOR_MIN_FILES} or more). Re-anchor {ANCHOR_FILE} in a PR of its own: "
        "python scripts/scanner_budget.py --anchor (ci_velocity.md, CIV-4e-1c)."
    )


def body_block(
    added: dict[str, float],
    dropped: set[str],
    new_basis: float = 1.0,
    raw: float = 1.0,
    ran: int = REANCHOR_MIN_FILES,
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
        f"Slowdown against {ANCHOR_FILE}: {raw:.3f} (median over its files of "
        f"{PROBE_MIN_S:.0f} s or more, {ran} of them ran). The basis is {new_basis} "
        "(never under 1.0)."
    )
    due = reanchor_due(raw, ran)
    if due:
        out.append(due)
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    """``--anchor RUN.json ...`` writes ``ANCHOR_FILE`` from the
    ``test_durations.json`` of xdist FULL runs of merged PRs. Name the runs
    in ``--source``."""
    p = argparse.ArgumentParser(description="CIV-4e-1c: write the scanner budget anchor")
    p.add_argument("--anchor", nargs="+", required=True, type=Path, help="test_durations.json files")
    p.add_argument("--source", required=True, help="the runs and the merged PRs, for the reviewer")
    args = p.parse_args(argv)
    runs = [json.loads(f.read_text(encoding="utf-8")) for f in args.anchor]
    files = make_anchor(runs)
    print(reanchor_body(files, args.source))
    text = json.dumps({"source": args.source, "min_s": PROBE_MIN_S, "files": files}, indent=0)
    (ROOT / ANCHOR_FILE).write_text(text + "\n", encoding="utf-8")
    return 0


def reanchor_body(files: dict[str, float], source: str) -> str:
    """The lines that a re-anchor PR puts in its body: the count of files, and
    the median ratio of ``.test_durations`` against the old and the new anchor."""
    durations_path, anchor_path = ROOT / ".test_durations", ROOT / ANCHOR_FILE
    durations = json.loads(durations_path.read_text(encoding="utf-8")) if durations_path.exists() else {}
    out = [f"Re-anchor {ANCHOR_FILE}: {len(files)} files. Source: {source}"]
    if anchor_path.exists():
        raw, n = raw_basis(durations, load_anchor(ROOT))
        out.append(f"Median ratio of .test_durations against the old anchor: {raw:.3f} over {n} files.")
    raw, n = raw_basis(durations, files)
    out.append(f"Median ratio of .test_durations against the new anchor: {raw:.3f} over {n} files.")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
