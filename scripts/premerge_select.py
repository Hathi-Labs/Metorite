#!/usr/bin/env python3
"""Pick the tests that a merge can break and a single PR cannot (CIV-MT, task 3277).

premerge.sh calls this on the trial merge. It reads two file lists: the files
the PR changed (``--pr``) and the files main changed since the merge base
(``--main``). It prints one test file a line, in run order, and ``--first-out`` names a file
that gets the length of tier 1:

  1. a test file that one side changed and that the other side's source changes
     reach through an import (the shape of both collisions of 2026-11-13/14);
  2. every other test file that either side added or changed. A new fence on
     one side meets the new code of the other even when no import links them;
  3. the tests that BOTH sides can affect (the intersection of the two
     ``affected_tests.select`` sets). Each side passed alone, so only a test
     that both sides reach can go red from the merge.

Each tier runs its small files first. When one side is FULL (a file such as
pyproject.toml changed), the other side's set stands alone. When both sides are
FULL it prints ``FULL`` on the first line, then the changed test files. The
full suite is the job of pr-check and main, not of this script.

With ``--ran-map`` (the run map of CIV-33g, task 6878) scripts/premerge_map.py takes the tests out
that import the changed code of a side and run nothing of it. ``--pr-refs`` and ``--main-refs`` are
the two commits of each side. A map that cannot be read changes nothing.

Fence: tests/unit/test_premerge_select.py, tests/unit/test_premerge_map.py.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected_tests as at
import premerge_map


def _read(path: str) -> list[str]:
    return [ln.strip().replace("\\", "/") for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def _tests(files: list[str], root: Path) -> set[str]:
    return {
        f for f in files
        if f.startswith("tests/") and f.endswith(".py") and Path(f).name.startswith("test_") and (root / f).is_file()
    }


def _by_size(files: set[str], root: Path) -> list[str]:
    """Small files first: more tests a minute, so a red shows sooner."""
    def size(f: str) -> int:
        try:
            return (root / f).stat().st_size
        except OSError:
            return 0
    return sorted(files, key=lambda f: (size(f), f))


# Data files that tests read as TEXT (task 3369, comment of 2026-11-15: a 4-space line in
# tests/fences.json passed alone and broke main's round-trip test). A change to one of
# these, on either side, runs every test that names it (tier 2).
DATA_FILE_KEYS = (
    ("tests/fences.json", "fences.json"),
    ("docs/flag_reload.md", "flag_reload.md"),
    ("project-docs/specs/ai_studio_rows/", "ai_studio_rows"),
)


def data_file_readers(files: list[str], root: Path) -> set[str]:
    """The test files that name a data file (by its name) among `files`."""
    needles = [needle for prefix, needle in DATA_FILE_KEYS
               if any(f == prefix or (prefix.endswith("/") and f.startswith(prefix)) for f in files)]
    if not needles:
        return set()
    out: set[str] = set()
    for t in (root / "tests").rglob("test_*.py"):
        try:
            body = t.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if any(n in body for n in needles):
            out.add(t.relative_to(root).as_posix())
    return out


_CACHE: dict = {}


def _reach(files: list[str], root: Path, *, src_only: bool = False) -> tuple[set[str], bool]:
    key = (tuple(files), str(root), src_only)
    if key not in _CACHE:
        _CACHE[key] = _reach_uncached(files, root, src_only=src_only)
    return _CACHE[key]


def _reach_uncached(files: list[str], root: Path, *, src_only: bool = False) -> tuple[set[str], bool]:
    """(the test files these changes reach, whether the selector says FULL).

    This is the selector of pr-check, `affected_tests.gate`, without the diff text that its
    flag rule and fence rule read. So a data file, a registry and a scanner count as they
    do in pr-check, and a flag or fence-list change does not. If the selector fails
    it answers FULL, and the caller then says UNPROVEN. An older `affected_tests.py`
    with no `gate` falls back to `select`."""
    files = [f for f in files if f not in _tests(files, root)] if src_only else files
    # gate() reads tests/fences.json only with the text of the change, which this
    # picker does not have, and it answers FULL when it cannot. So the file stays out
    # here, and `pick_tiers` adds the tests that read it (FENCE_GUARD_TESTS) by name.
    files = [f for f in files if f != "tests/fences.json"]
    if not files:
        return set(), False
    if hasattr(at, "gate"):
        g = at.gate(files, root)
        got = {f for f in g.get("files", []) if f.startswith("tests/") and f.endswith(".py")}
        return got, bool(g.get("full"))
    picked, full, _ = at.select(files)
    return set(picked), bool(full)


#: The run map: (test file -> the files that it ran, the tests with a child process), and the two
#: commits of each side. None: there is no map, and `_side` is `_reach`.
_MAP: tuple[dict[str, set[str]], set[str]] | None = None
_REFS: dict[str, tuple[str, str]] = {}


def _side(name: str, files: list[str], root: Path) -> tuple[set[str], bool]:
    """`_reach`, without the tests that run no changed code when there is a run map."""
    picked, full = _reach(files, root)
    if full or _MAP is None or name not in _REFS:
        return picked, full
    try:
        return premerge_map.narrow(picked, files, *_MAP, _REFS[name], root), False
    except Exception as exc:  # a fault of the map must not stop a merge check
        print(f"premerge_select: the run map gave no answer, so the gate picks: {exc!r}", file=sys.stderr)
        return picked, False


def full_sides(pr: list[str], main: list[str], root: Path = at.ROOT) -> list[str]:
    """The sides that the selector calls FULL (a file such as pyproject.toml changed)."""
    return [name for name, files in (("pr", pr), ("main", main)) if _reach(files, root)[1]]


def pick_tiers(pr: list[str], main: list[str], root: Path = at.ROOT) -> tuple[list[str], int] | None:
    """(the test files in run order, the length of the first tier), or None when both sides are FULL.

    Tier 1: a test file that one side changed AND that the other side's SOURCE
    changes reach through an import. This is the shape of both collisions of
    2026-11-13 and 2026-11-14. Tier 2: every other test file that a side changed.
    Tier 3: the tests both sides reach. Each tier runs small files first."""
    pr_sel, pr_full = _side("pr", pr, root)
    main_sel, main_full = _side("main", main, root)
    changed = _tests(pr, root) | _tests(main, root)
    if "tests/fences.json" in (*pr, *main):
        # A changed fence list: the guards that read tests/fences.json run (tier 2 at least).
        changed |= {t for t in getattr(at, "FENCE_GUARD_TESTS", ()) if (root / t).is_file()}
    changed |= data_file_readers([*pr, *main], root)
    if pr_full and main_full:
        return (["FULL", *_by_size(changed, root)], 0) if changed else None
    if pr_full:
        both = set(main_sel)
    elif main_full:
        both = set(pr_sel)
    else:
        both = set(pr_sel) & set(main_sel)
    # Scanner tests are left out here: any .py change picks all of them.
    pr_src, _ = _reach(pr, root, src_only=True)
    main_src, _ = _reach(main, root, src_only=True)
    tier1 = ((_tests(main, root) & pr_src) | (_tests(pr, root) & main_src))
    tier2 = changed - tier1
    tier3 = both - changed
    return _by_size(tier1, root) + _by_size(tier2, root) + _by_size(tier3, root), len(tier1)


def pick(pr: list[str], main: list[str], root: Path = at.ROOT) -> list[str] | None:
    """The test files to run in order, or None when both sides are FULL."""
    got = pick_tiers(pr, main, root)
    return None if got is None else got[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pr", required=True, help="file with the PR's changed files, one a line")
    ap.add_argument("--main", required=True, help="file with main's changed files since the merge base")
    ap.add_argument("--first-out", help="write the count of the leading changed-test part to this file")
    ap.add_argument("--note-out", help="write the sides that are FULL (pr, main) to this file; empty when none")
    ap.add_argument("--ran-map", type=Path, help="the run map of `ran_map.py fetch`; without it the gate picks")
    for side in ("pr", "main"):
        ap.add_argument(f"--{side}-refs", nargs=2, metavar=("BASE", "HEAD"), help=f"the two commits of the {side} side")
    args = ap.parse_args(argv)
    global _MAP
    if args.ran_map and args.pr_refs and args.main_refs:
        _REFS.update(pr=tuple(args.pr_refs), main=tuple(args.main_refs))
        try:
            _MAP = premerge_map.load(args.ran_map)
        except Exception as exc:
            print(f"premerge_select: the run map cannot be read, so the gate picks: {exc!r}", file=sys.stderr)
    got = pick_tiers(_read(args.pr), _read(args.main))
    out, first = got if got else (["FULL"], 0)
    if args.note_out:
        pr_files, main_files = _read(args.pr), _read(args.main)
        with open(args.note_out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(" ".join(full_sides(pr_files, main_files)) + "\n")
    if args.first_out:
        with open(args.first_out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"{first}\n")
    # Bytes with LF only, on every platform: premerge.sh reads these lines in Git Bash,
    # and a CR on a path made pytest stop with "file not found" (review of 2026-11-15).
    sys.stdout.buffer.write(("".join(f"{line}\n" for line in out)).encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
