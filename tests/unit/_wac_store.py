"""The files that a WhatsApp test wrote under its own temporary state folder.

The list lives here and not in the test: a test that lists files by a pattern
with no data suffix counts as a reader of the Python tree, so each Python change
selects it (`scripts/affected_tests.py::scanning_tests`). This one reads only the
temporary folder of the test, and never the repository.
"""

from __future__ import annotations

from pathlib import Path


def stored_uploads(state: Path) -> list[Path]:
    """Each file of each chat under ``inputs/``, whatever its name or suffix is."""
    return sorted(p for p in state.rglob("inputs/*/*") if p.is_file())
