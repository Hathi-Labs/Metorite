"""WS-SF SF-7 — one writer of the GitHub issue tables (task 4314).

Spec: ``project-docs/specs/software_factory.md`` §4.2. ``gateway/github_issues.py``
holds the one apply function, so the webhook and the reconcile cannot differ.
A second writer of ``pm_github_repos`` or ``pm_github_issues`` could skip the
claim, the order or the tombstone, so this test refuses one.

Hermetic: it reads source and opens no database. The behaviour is proved by
``test_github_issues_r8.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

_SERVICES = Path(__file__).resolve().parents[2] / "apps" / "services"
_OWNER = "gateway/gateway/github_issues.py"

_WRITE = re.compile(
    r"(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+pm_github_(repos|issues)\b", re.IGNORECASE)


def _writers() -> set[str]:
    return {
        p.relative_to(_SERVICES).as_posix()
        for p in _SERVICES.rglob("*.py")
        if ".venv" not in p.parts and "tests" not in p.parts
        and _WRITE.search(p.read_text(encoding="utf-8"))
    }


def test_only_github_issues_writes_the_two_tables() -> None:
    assert _writers() == {_OWNER}


def test_the_pattern_sees_what_it_claims() -> None:
    assert _WRITE.search('"INSERT INTO pm_github_issues (a) VALUES (1)"')
    assert _WRITE.search('"UPDATE pm_github_repos SET a = 1"')
    assert _WRITE.search('"DELETE FROM pm_github_repos"')
    assert not _WRITE.search('"SELECT * FROM pm_github_repos"')
    assert not _WRITE.search('"SELECT 1 FROM pm_github_issues FOR UPDATE"')
