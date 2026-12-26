"""No two tracked files in one folder differ only in letter case.

Task 1103. `BriefCard.tsx` and `briefCard.ts` sat in one folder. Linux sees two
files. Windows and macOS see one, so `tsc` resolved both imports to the same file
and failed there, while Linux CI stayed green.

An import names no extension. So for a script file the name counts without it:
`./BriefCard` finds `briefCard.ts` first on Windows.
"""

from __future__ import annotations

import re
import subprocess
from collections import defaultdict
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO, capture_output=True, check=True
    ).stdout.decode("utf-8")
    return [p for p in out.split("\0") if p]


#: What an import leaves out: the extension, and the `index` file of a folder.
_IMPORT_END = re.compile(r"(/index)?\.(d\.ts|[cm]?[jt]sx?)$")


def case_collisions(paths: list[str]) -> list[list[str]]:
    """The groups of paths that are one name when the case does not count."""
    groups: dict[str, dict[str, str]] = defaultdict(dict)
    for p in paths:
        for name in {p, _IMPORT_END.sub("", p)}:
            groups[name.lower()].setdefault(name, p)
    found = {tuple(sorted(g.values())) for g in groups.values() if len(g) > 1}
    return sorted(list(g) for g in found)


def test_no_two_tracked_files_differ_only_in_case() -> None:
    assert case_collisions(_tracked()) == []


_SHELL = "workbench/control_plane/src/lib/shell/"


@pytest.mark.parametrize("pair", [
    ["BriefCard.tsx", "briefcard.tsx"],
    ["BriefCard.tsx", "briefCard.ts"],  # the pair of task 1103
    ["BriefCard.tsx", "briefCard/index.ts"],
    ["Notes.md", "notes.md"],
])
def test_the_reader_finds_a_case_only_pair(pair: list[str]) -> None:
    paths = sorted(_SHELL + name for name in pair)
    assert case_collisions([*paths, _SHELL + "other.ts"]) == [paths]


@pytest.mark.parametrize("pair", [
    ["BriefCard.tsx", "briefCardModel.ts"],
    ["BriefCard.tsx", "briefCard.test.ts"],  # no import names a test file
    ["BriefCard.tsx", "BriefCard.ts"],  # the same case: each system reads one file
    ["Notes.md", "notes.txt"],
])
def test_the_reader_leaves_other_pairs_alone(pair: list[str]) -> None:
    assert case_collisions([_SHELL + name for name in pair]) == []
