"""RSA-2 (task 4550): the chat path retires the Email and Projects specialists.

``project-docs/specs/one_assistant_context.md`` §10.7, block RSA-2, and §10.8.
With ``SPECIALISTS_RETIRED_ORGS`` naming the bound tenant, a pack-turn run of
the orchestrator holds no tool, persona line, registry entry or docstring
name of a retired owner (``tool_packs.RETIRED_OWNERS``). A failed or refused
load answers ``tool_packs.LOAD_RETIRED_PLAIN``. With the flag empty, each
surface stays byte for byte as on main. Each case names, in its docstring,
the mutation that turns it red (R7).

The golden file ``tests/unit/golden/specialists_retired_off.json`` came from
the code of main BEFORE RSA-2 (base ``e44f58713c``). It holds, for the three
turns of ``test_tool_search_off.py``, the SHA-256 of the whole tool list of
the first model request (each name, description and schema) and of its
system text. The golden of ``test_tool_search_off.py`` holds the names only,
so it cannot see a changed description of ``delegate_to_agent``.

A change on main that changes a tool or the persona of the orchestrator
changes the golden too. Then write it again on the code of main WITHOUT a
change to RSA-2 (``--write``), and say so in the PR.

Run: ``uv run pytest tests/unit/test_specialists_retired.py -q -p no:xdist``.
Write: ``uv run python -m tests.unit.test_specialists_retired --write``.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from tests.unit import test_tool_search_off as ts
from tests.unit._egress_mark_store import install_memory_mark_store

GOLDEN = Path(__file__).parent / "golden" / "specialists_retired_off.json"
#: The commit of main that the golden came from.
GOLDEN_BASE = "e44f58713c"


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def request_view(body: dict[str, Any]) -> dict[str, Any]:
    """What the golden keeps of one request: the whole tool list and the
    system text, as hashes."""
    return {
        "tools_sha256": _sha(body.get("tools") or []),
        "system_sha256": hashlib.sha256(ts.system_text(body).encode("utf-8")).hexdigest(),
    }


def capture(monkeypatch: Any) -> dict[str, dict[str, Any]]:
    """The view of the first request of each turn of ``ts.TURNS``, with the
    flags of ``test_tool_search_off`` (production's packs, no search)."""
    ts._flags(monkeypatch, "")
    ts._studio(monkeypatch)
    out: dict[str, dict[str, Any]] = {}
    for name in ts.TURNS:
        got = ts.drive(monkeypatch, name)
        kinds = [e.get("type") for e in got["events"]]
        assert kinds and kinds[-1] == "RUN_FINISHED" and "RUN_ERROR" not in kinds, got["events"]
        out[name] = request_view(got["bodies"][0])
    return out


if __name__ == "__main__":  # write the golden again, on the code of main only
    if "--write" not in sys.argv:
        raise SystemExit("usage: python -m tests.unit.test_specialists_retired --write")
    patcher = pytest.MonkeyPatch()
    try:
        install_memory_mark_store(patcher)
        turns = capture(patcher)
        install_memory_mark_store(patcher)
        again = capture(patcher)
    finally:
        patcher.undo()
    if turns != again:
        raise SystemExit("two captures differ, so the golden would not hold")
    GOLDEN.write_text(
        json.dumps({"base": GOLDEN_BASE, "turns": turns}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {GOLDEN}")
