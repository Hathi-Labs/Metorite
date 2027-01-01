"""WS-55 EA-7a (task 7198): one module names the public scope of the limiter.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7a.
``acb_common.door_limiter.take_public`` counts with no organization in one
reserved scope. A module that names the scope could write a key of its own
there, so each other module calls ``take_public``. This file holds the scan
only, because a scan runs on each Python change.
"""
from __future__ import annotations

import re
from pathlib import Path

from acb_common import door_limiter

_ROOT = Path(__file__).resolve().parents[2]


def test_only_the_limiter_names_the_public_scope() -> None:
    names = re.compile(rf"\bPUBLIC_SCOPE\b|{re.escape(door_limiter.PUBLIC_SCOPE)}")
    found = sorted(
        path.relative_to(_ROOT).as_posix()
        for top in ("apps", "packages", "scripts")
        for path in (_ROOT / top).rglob("*.py")
        if names.search(path.read_text(encoding="utf-8", errors="replace")))
    assert found == ["packages/acb_common/acb_common/door_limiter.py"]
