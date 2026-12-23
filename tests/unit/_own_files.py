"""List the files that a test made itself, in its own temp folder.

The picker runs each test file that lists files on every Python change, because
it cannot know what the file reads (``scanning_tests`` in
``scripts/affected_tests.py``). A test that lists only its own folder uses these
functions, so the picker does not count it (task 4037). Each one refuses a folder
of this repository, so a real scan cannot hide here.

A test that uses them loses the runs on other changes too. So it spells the path
of each script, unit and document that it reads in one string, because the picker
looks for the full path in the text. ``test_own_files.py`` checks that.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def _own(folder: Path) -> Path:
    real = folder.resolve()
    if real == _REPO or _REPO in real.parents or real in _REPO.parents:
        raise ValueError(f"{folder} is not a folder of the test. List it with rglob() in the test itself.")
    return folder


def entries(folder: Path) -> list[Path]:
    """Everything directly in *folder*."""
    return sorted(_own(folder).iterdir())


def files_below(folder: Path, pattern: str = "*") -> list[Path]:
    """Each file at any depth of *folder* that fits *pattern*."""
    return sorted(p for p in _own(folder).rglob(pattern) if p.is_file())


def committed(repo: Path, ref: str) -> list[str]:
    """The path of each file in the commit *ref* of a test's own git repo."""
    done = subprocess.run(
        ["git", "-C", str(_own(repo)), "ls-tree", "-r", "--name-only", ref],
        capture_output=True, encoding="utf-8", check=True, timeout=60,
    )
    return done.stdout.splitlines()
