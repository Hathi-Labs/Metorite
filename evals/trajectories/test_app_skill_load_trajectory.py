"""Golden trajectory: the skill of a live Studio app loads in its owner's chat
(WS-STU F10b-1, task 3762; root ``AGENTS.md`` harness rule 3).

The run path is ``_turn_with_skills`` (the read of the app skills of the member,
then the match by the name of the app) and ``_apply_tool_packs`` (the pack
``studio-more`` that the app pack brings). The store and the tool builders
are stubs, so the eval is offline. The rules of the real database are in
``tests/unit/test_package_skill_packs_r8.py`` (R8). Three turns:

1. A load by name: "show my expense claims" loads the app pack, and the pack
   brings ``studio-more`` with the layer "skill". The run holds the four
   record tools and no tool of the ``studio`` core pack.
2. The flag off: ``STUDIO_APP_SKILLS_ORGS`` leaves the org out, so the turn
   reads no app skill and builds no pack.
3. A builder turn: the Studio surface loads the two Studio packs. The app pack
   needs no pack of its own there, so it takes the third place.

Each case reads the tool names of the run and the log lines, never a word of
the skill text.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_skills import skill_families as sf
from acb_skills import skill_packs as sp
from acb_skills import tool_packs as tp

from tests.unit.test_skill_packs import (  # noqa: F401 - pytest fixtures and helpers
    _events,
    _named,
    _run_apply,
    _turn,
    ti,
)

_PKG = "00000000-0000-4000-8000-0000000000ee"
_RECORDS = ("studio_record_list", "studio_record_create", "studio_record_update",
            "studio_record_delete")


def _stub_run(ti: Any, monkeypatch: pytest.MonkeyPatch, *, flag: bool) -> dict[str, Any]:  # noqa: F811
    """One live app ``Expense claims`` of the member, and the stubs of the
    apply. Returns the packs built, the reads and the log lines."""
    from gateway.studio import packages_store

    row = SimpleNamespace(
        package_id=_PKG, name="Expense claims", version=2, content_hash="c" * 64,
        skill={"description": "Use for expense claims: file one or find one.",
               "instructions": "Ask for the title and the amount first.",
               "actions": ["object:claim.list", "object:claim.create"]},
        objects=[["claim", ["title", "amount"]]])
    out: dict[str, Any] = {"built": [], "lines": [], "reads": 0}

    async def _rows(_db: Any, _member: str) -> list[Any]:
        out["reads"] += 1
        return [row]

    async def _tools(slug: str, *_a: Any, **_k: Any) -> Any:
        out["built"].append(slug)
        return ti.PackBuild(slug=slug, owner="studio-builder", held=False,
                            tools=tuple(_named(n) for n in sf.SKILL_FAMILIES[slug]["tools"]))

    monkeypatch.setattr(packages_store, "list_app_skills", _rows)
    monkeypatch.setattr(ti, "_app_skill_rows", lambda db, member: _rows(db, member))
    monkeypatch.setattr(ti, "_app_skills_open", lambda: flag)
    monkeypatch.setattr(ti, "_pack_tools", _tools)
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _name: frozenset())
    monkeypatch.setattr(ti, "_pack_base_count", lambda *_a, **_k: 40)
    monkeypatch.setattr(ti, "_pack_base_names", lambda *_a, **_k: set())
    for level in ("info", "warning"):
        monkeypatch.setattr(ti._log, level, lambda event, **kw: out["lines"].append((event, kw)))
    return out


def _names(agent: Any) -> list[str]:
    from acb_skills.tool_guard import tool_name

    return [tool_name(t) for t in agent.default_options["tools"]]


async def test_an_app_loads_by_its_name_with_no_core_tool(ti, monkeypatch) -> None:  # noqa: F811
    run = _stub_run(ti, monkeypatch, flag=True)
    applied, agent = await _run_apply(ti, "show my expense claims",
                                      allowed=tp.with_followers({"studio"}))
    assert applied is not None and run["built"] == [sp.RECORD_PACK]
    assert applied.record.skills == (sp.app_slug(_PKG),)
    assert set(_RECORDS) <= set(_names(agent))
    assert not set(sf.SKILL_FAMILIES["studio"]["tools"]) & set(_names(agent))
    loaded = _events(run["lines"], "executor.skill_loaded")
    assert [(e["skill"], e["version"]) for e in loaded] == [(sp.app_skill_id(_PKG), 2)]
    assert "Ask for the title" not in repr(run["lines"]), "the log holds no skill text"


async def test_with_the_flag_off_no_app_skill_loads(ti, monkeypatch) -> None:  # noqa: F811
    run = _stub_run(ti, monkeypatch, flag=False)
    applied, _agent = await _run_apply(ti, "show my expense claims",
                                       allowed=tp.with_followers({"studio"}))
    assert applied is None and run["built"] == [] and run["reads"] == 0


async def test_a_builder_turn_gives_the_app_pack_the_third_place(ti, monkeypatch) -> None:  # noqa: F811
    run = _stub_run(ti, monkeypatch, flag=True)
    turn = _turn("make the form blue for my expense claims")
    applied, agent = await _run_apply(
        ti, "", allowed=tp.with_followers({"studio"}),
        turn=tp.PackTurn(turn.org, turn.session, turn.member_part, 1, (), turn.words, True,
                         surface="studio"))
    assert applied is not None and applied.record.skills == (sp.app_slug(_PKG),)
    assert run["built"] == ["studio", "studio-more"]
    assert set(_RECORDS) <= set(_names(agent))
    assert _events(run["lines"], "executor.skills_skipped") == []
