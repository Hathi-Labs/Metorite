"""List the files that a test made itself, in its own temp folder.

The picker runs each test file that lists files on every Python change, because
it cannot know what the file reads (``scanning_tests`` in
``scripts/affected_tests.py``). A test that lists only its own folder uses these
functions, so the picker does not count it (task 4037). Each one refuses a folder
of this repository, so a real scan cannot hide here.

A test that uses them loses the runs on other changes too. So it spells the path
of each script and document that it reads in one string, because the picker looks
for the full path in the text. ``test_own_files.py`` checks that. A test that runs
a chain of scripts (``test_merge_bot.py``) stays a scanner: it reaches most of
``scripts/``, and no list of names stays right.
"""

from __future__ import annotations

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


def all_below(folder: Path, pattern: str = "*") -> list[Path]:
    """Each file and folder at any depth of *folder* that fits *pattern*."""
    return sorted(_own(folder).rglob(pattern))
