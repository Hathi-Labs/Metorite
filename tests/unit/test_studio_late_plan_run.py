"""The run of Mira after a late "Build it" (task 6012): the real pack path and the real gate wrapper.

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, "A late Build it". ``test_studio_late_plan.py`` tests the
tool, and ``test_studio_late_plan_r8.py`` the seam on a real database. Here the REAL ``run_agent_stream`` runs
twice with a scripted model (the harness of ``test_tool_search_off.py``), with production's ``TOOL_PACKS``:

1. A Studio turn. The model calls ``studio_plan``, and its card waits. The gate wrapper of the run must give
   the card its act keys and the arguments of the call, or no late yes can ever find it.
2. The continuation that a late "Build it" starts, with the call that the card stored, no words and no
   surface. No card shows, the note tells Mira to go on, and the run holds the tools that save a file.

R7: drop ``resume_packs`` for ``pack_of_tool`` in ``executor._start_pack_turn`` -> no file tool -> red. Put the
note of a late yes back at the end of the result -> the quote of the note loses it -> red.
"""

from __future__ import annotations

import functools
import json
import types
from typing import Any

import httpx
import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
from acb_common import get_settings
from acb_skills import ask_tools, egress, late_approve, stored_call
from acb_skills import studio_tools as st
from acb_skills import tool_packs as tp
from orchestrator import _tool_injection as ti
from orchestrator import executor as ex

from tests.unit import test_studio_package_tools as base
from tests.unit import test_tool_search_off as ts
from tests.unit._native_maf_harness import text_turn, tool_turn
from tests.unit.test_late_approve_grant import _Store
from tests.unit.test_studio_publish_card import PublishGateway
from tests.unit.test_tool_search_off import store  # noqa: F401 - the fixture

#: A plan with no record action, so the check adds them and the result holds the manifest, over 4,000 characters.
PLAN = {
    "studio": 1, "id": "visits", "name": "Visits", "purpose": "Track install visits.",
    "objects": [{"name": "visit", "label": "Visits", "fields": [
        {"key": f"field_{n}", "type": "text", "label": f"A field with a long label, number {n}"} for n in range(60)]}],
    "views": [{"id": "main", "block": "code", "screen": "visits", "title": "Visits"}],
}
GAP = [{"need": "scan a code", "source": "custom", "kind": "screen", "gap": "No block scans a code."}]
FILE_TOOLS = {"studio_files", "studio_file_save", "studio_check_screen"}


def _cards(got: dict[str, Any]) -> list[str]:
    return [e["value"]["title"] for e in got["events"] if e.get("name") == "confirmation_requested"]


def test_the_run_after_a_late_build_it_goes_on(store, monkeypatch) -> None:  # noqa: F811
    ts._flags(monkeypatch)
    ts._studio(monkeypatch)
    for flag in ("studio_code_first_orgs", "chat_resume_orgs", "chat_late_approve_orgs"):
        monkeypatch.setattr(get_settings(), flag, ts.ORG)
    gw = PublishGateway()
    gw.seed({**PLAN}, ts.MEMBER)
    # Only the Studio tools speak to the stand-in gateway. The run keeps its own ``httpx``.
    monkeypatch.setattr(st, "httpx", types.SimpleNamespace(
        AsyncClient=lambda **_kw: base._Client(gw), HTTPError=httpx.HTTPError))
    monkeypatch.setattr(st, "_current_user_email", lambda: ts.MEMBER)
    plans, late = base.Redis(), _Store()
    monkeypatch.setattr(st, "_plan_redis", lambda: plans)
    monkeypatch.setattr(st, "_UNWITHDRAWN", {})
    monkeypatch.setattr(late_approve, "_redis", lambda: late)

    async def clear(_ctx: Any = None) -> bool:
        return False

    monkeypatch.setattr(egress, "write_must_show_card", clear)

    async def writer(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(ti, "_code_right_writable", writer)  # the member may write code
    held: dict[str, Any] = {}

    async def wait(_future: Any, _seconds: Any = None) -> dict[str, Any]:
        """The card waits here, in the frame of its call. It stores its call, and then the run ends."""
        card = ask_tools._WAITING_CARD.get()
        held["card"] = card[1] if card else None
        held["stored"] = stored_call.stored_call_of(held["card"], ask_tools._CARD_ARGS.get())
        raise TimeoutError

    monkeypatch.setattr(ex, "wait_user_future", wait)
    args = json.dumps({"manifest": PLAN, "pieces": GAP})
    first = ts.drive(monkeypatch, "late", words="make the form blue", surface="studio",
                     turns=[tool_turn("studio_plan", args), text_turn("I wait.")])
    assert _cards(first) == ["Build «Visits»?"], [e for e in first["events"] if "RESULT" in str(e.get("type"))]
    stored = held["stored"]
    assert stored is not None, "the real wrapper gives the card its act keys and its arguments"
    assert (stored["tool"], stored["module"], stored["agent"]) == (
        "studio_plan", "acb_skills.studio_tools", "orchestrator")
    assert stored["arguments"]["manifest"]["id"] == "visits" and stored["act_keys"]
    assert set(ts.tool_names(first["bodies"][0])) >= FILE_TOOLS, "non-vacuity: a Studio turn holds them"

    real_run = ex.run_agent_stream
    monkeypatch.setattr(ex, "run_agent_stream", functools.partial(
        real_run, resume_call={"stored": stored, "request_id": "card-1", "title": "Build «Visits»?"}))
    then = ts.drive(monkeypatch, "late", words="", surface="", turns=[text_turn("I go on.")])
    assert _cards(then) == [], "no second card"
    asked = json.dumps(then["bodies"][0]["messages"], ensure_ascii=False)
    assert "Go on with the build now." in asked and "do not ask again" in asked
    assert len(json.dumps(PLAN)) > 4_000, "non-vacuity: the quote of the result is cut"
    names = set(ts.tool_names(then["bodies"][0]))
    assert names >= FILE_TOOLS | {"studio_plan", "studio_save", "studio_publish"}, sorted(names)
    records = [json.loads(v) for k, v in plans.records().items() if f":{st.PLAN_NAMESPACE}:" in k]
    assert len(records) == 1 and records[0]["first"] is True and gw.posts() == []


def test_a_continuation_holds_the_code_pack_only_with_its_parent(monkeypatch) -> None:
    allowed = {"studio", "studio-code", "crm-records"}
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", ts.ORG)
    assert tp.resume_packs("studio_plan", allowed, ts.ORG) == ("studio", "studio-code")
    assert tp.resume_packs("studio_plan", {"studio"}, ts.ORG) == ("studio",), "an org off the pack loads no pack"
    assert tp.resume_packs("update_deal_status", allowed, ts.ORG) == ("crm-records",)
    assert tp.resume_packs("studio_plan", allowed, ts.OTHER) == ("studio",), "off the flag, as before"
    assert tp.resume_packs("", allowed, ts.ORG) == ()
    assert tp.resume_packs("studio_plan", set(), ts.ORG) == ()
