"""probe"""
from __future__ import annotations

import functools
import json
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
from acb_common import get_settings
from orchestrator import executor as ex

from tests.unit import test_tool_search_off as ts
from tests.unit.test_tool_search_off import store  # noqa: F401


def test_probe(store, monkeypatch) -> None:  # noqa: F811
    ts._flags(monkeypatch)
    ts._studio(monkeypatch)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", ts.ORG)
    stored = {"v": 1, "kind": "confirmation", "tool": "studio_plan", "module": "acb_skills.studio_tools",
              "agent": "orchestrator", "arguments": {"manifest": {"id": "x"}}, "call_id": None}
    real = ex.run_agent_stream
    monkeypatch.setattr(ex, "run_agent_stream", functools.partial(
        real, resume_call={"stored": stored, "request_id": "r1", "title": "Build «x»?"}))
    got = ts.drive(monkeypatch, "late", words="", surface="")
    names = ts.tool_names(got["bodies"][0])
    print("NAMES", [n for n in names if n.startswith("studio")], len(names))
    print("OTHERS", [n for n in names if not n.startswith("studio")])
    print([e for e in got["events"] if e.get("type") in ("TOOL_CALL_RESULT", "CUSTOM")][:6])
    print(json.dumps(got["bodies"][0]["messages"][-1])[:1500])
    monkeypatch.setattr(ex, "run_agent_stream", real)
    got = ts.drive(monkeypatch, "surf", words="make the form blue", surface="studio")
    print("SURF", [n for n in ts.tool_names(got["bodies"][0]) if n.startswith("studio")])
    raise AssertionError
