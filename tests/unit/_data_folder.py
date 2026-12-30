"""List a folder of DATA in a test: a temporary folder, or a store that the test made.

``scripts/affected_tests.py`` reads the text of each test. A test that calls
``iterdir()`` or ``rglob("*")`` can list Python source, so each Python change
runs it (a scanner). Many tests list only files that they wrote themselves.
They call this helper, and then they are no scanners.

The helper refuses a folder that holds, or is in, the repository. So a test
that reads this source tree cannot hide here. It calls ``rglob`` itself, and it
stays a scanner. Do not use the helper on a copy or a clone of the source: it knows
only its own checkout. Fences: ``test_affected_tests.py`` (``test_the_data_folder_*``).
"""
from __future__ import annotations

from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def _data(folder: str | Path) -> Path:
    path = Path(folder)
    real = path.resolve()
    if real == _REPO or _REPO in real.parents or real in _REPO.parents:
        raise ValueError(
            f"{real} is a folder of the repository. Call rglob() or iterdir() in the "
            "test itself, so that a change of the source runs the test.")
    return path


def names(folder: str | Path) -> list[str]:
    """The sorted names of the direct entries. A folder that is gone raises."""
    return sorted(p.name for p in _data(folder).iterdir())


def below(folder: str | Path) -> list[Path]:
    """Each path below the folder, sorted. A folder that is gone gives none. A file raises."""
    path = _data(folder)
    if path.exists() and not path.is_dir():
        raise NotADirectoryError(str(path))
    return sorted(path.rglob("*"))


def files_below(folder: str | Path) -> list[Path]:
    """Each FILE below the folder, sorted. A folder that is gone gives none."""
    return [p for p in below(folder) if p.is_file()]
