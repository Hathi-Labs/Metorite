"""WS-STU STU-LOGO (task 5588) — the tool ``studio_logo`` and its place in the packs.

The tool sends ONE POST to ``/studio/packages/{id}/logo`` as the member, with the
``chat:studio`` stamp. The route holds the owner check, the cooldown and the
bill. The tool holds the id and hint checks and the sentence of each refusal.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from acb_skills import skill_families as sf
from acb_skills import studio_tools as st

PID = str(uuid.uuid4())


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    calls: list[tuple[Any, ...]] = []
    reply = {"r": st._Reply(200, {"logo": "0123456789ab", "manifest_hash": "h" * 64})}

    async def _send(method: str, path: str, body: Any, act: str = "", miss: str = "",
                    timeout: float = 15.0, *, via: str = "") -> Any:
        calls.append((method, path, body, via))
        if isinstance(reply["r"], Exception):
            raise reply["r"]
        return reply["r"]

    monkeypatch.setattr(st, "_send", _send)
    calls.append(reply)  # type: ignore[arg-type]
    return calls


def _run(**kw: Any) -> dict[str, Any]:
    return asyncio.run(st.studio_logo(**kw))


def test_a_logo_is_one_post_as_mira(sent: list[Any]) -> None:
    out = _run(package_id=PID, hint=" a blue basket ")
    assert sent[1:] == [("POST", f"/studio/packages/{PID}/logo", {"hint": "a blue basket"},
                         st.ACTOR_VIA)]
    assert out["ok"] is True and out["logo"] == "0123456789ab"
    assert out["package_id"] == PID and out["manifest_hash"] == "h" * 64


@pytest.mark.parametrize("kw", [{"package_id": "x"}, {"package_id": PID, "hint": "x" * 201},
                                {"package_id": PID, "hint": 5}])
def test_a_bad_input_sends_nothing(sent: list[Any], kw: dict[str, Any]) -> None:
    out = _run(**kw)
    assert out["ok"] is False and len(sent) == 1


def test_the_route_refusals_become_sentences(sent: list[Any]) -> None:
    sent[0]["r"] = st._Reply(404, {"detail": "Not found"})
    assert _run(package_id=PID)["ok"] is False
    sent[0]["r"] = st._Reply(402, {"detail": {"code": "logo_refused", "message": "Out of credits."}})
    out = _run(package_id=PID)
    assert out["ok"] is False and out["status"] == 402
    assert out["errors"][0]["message"] == "Out of credits."
    sent[0]["r"] = st._Reply(502, {"detail": {"code": "logo_unavailable"}})
    assert "could not be made" in _run(package_id=PID)["errors"][0]["message"]


def test_a_network_failure_says_the_logo_may_exist(sent: list[Any]) -> None:
    sent[0]["r"] = st._Refused(st._LOGO_MAYBE)
    assert "may have been made" in _run(package_id=PID)["errors"][0]["message"]


def test_the_tool_is_a_write_in_the_dark_studio_logo_pack_only() -> None:
    from acb_skills import tool_packs as tp

    assert st.studio_logo in st.STUDIO_LOGO_TOOLS
    assert st.studio_logo.__tool_risk__["read_only"] is False
    owners = [slug for slug, fam in sf.SKILL_FAMILIES.items() if "studio_logo" in fam["tools"]]
    assert owners == ["studio-logo"]
    assert sf.SKILL_FAMILIES["studio-logo"]["owner"] == "studio-builder"
    # A Studio turn is at its tool budget, so the pack follows no pack and has no surface.
    assert "studio-logo" not in tp.FOLLOWS
    assert "studio-logo" not in tp.with_followers({"studio", "studio-more"})
    assert tp.PACKS["studio-logo"].surface_slugs == ()
    order = list(tp.PACKS)
    at = order.index("studio-logo")
    assert order[at - 1:at + 2] == ["studio-look", "studio-logo", "studio-history"]


@pytest.mark.parametrize("words", [
    "make a logo for my studio app", "give the app logo a new look", "regenerate the logo",
])
def test_the_words_load_the_pack(words: str) -> None:
    from acb_skills import tool_packs as tp

    assert tp.matched_layer("studio-logo", words) == "words", words


@pytest.mark.parametrize("words", ["change the logo of my organization", "send the logo by email"])
def test_the_settings_logo_words_do_not_load_the_pack(words: str) -> None:
    from acb_skills import tool_packs as tp

    assert tp.matched_layer("studio-logo", words) is None, words


# STU-LAND (task 5554). Each logo buys a picture, and a box with TOOL_PACKS=* turns each pack on,
# so the run drops the logo pack and its tool for an org off STUDIO_LOGO_ORGS (empty by default).
# Mutation: return *allow* unchanged from ``_without_closed_logo``, or the tools unchanged from
# ``_drop_studio_logo_unless_on`` -> red.

LOGO_ORG = "33333333-3333-3333-3333-333333333333"


@pytest.mark.parametrize("listed,on", [("", False), ("44444444-4444-4444-4444-444444444444", False),
                                       (LOGO_ORG, True), ("*", True)])
def test_the_run_drops_the_logo_pack_and_tool_off_the_flag(
        monkeypatch: pytest.MonkeyPatch, listed: str, on: bool) -> None:
    import orchestrator._tool_injection as ti
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", listed)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: LOGO_ORG)
    assert st.STUDIO_LOGO_NAMES == frozenset(fn.__name__ for fn in st.STUDIO_LOGO_TOOLS)
    allow = frozenset({"studio", "studio-more", "studio-logo"})
    assert ("studio-logo" in ti._without_closed_logo(allow)) is on
    assert ti._without_closed_logo(frozenset({"studio"})) == frozenset({"studio"})
    tools, dropped = ti._drop_studio_logo_unless_on([st.studio_logo, st.studio_plan], [])
    assert (st.studio_logo in tools) is on and st.studio_plan in tools
    assert dropped == ([] if on else ["studio_logo"])


def test_a_run_with_no_org_drops_the_logo(monkeypatch: pytest.MonkeyPatch) -> None:
    import orchestrator._tool_injection as ti
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", "*")
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: None)
    assert "studio-logo" not in ti._without_closed_logo(frozenset({"studio-logo"}))
