"""WS-STU STU-ART (task 6546) — the tool ``studio_image`` and its place in the packs.

The tool sends ONE POST to ``/studio/packages/{id}/assets/{name}`` as the member, with the
``chat:studio`` stamp. The route holds the owner check, the cooldown, the cap and the bill.
"""

from __future__ import annotations

import asyncio
import inspect
import uuid
from typing import Any

import pytest
from acb_skills import skill_families as sf
from acb_skills import studio_tools as st

PID = str(uuid.uuid4())


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    calls: list[tuple[Any, ...]] = []
    reply = {"r": st._Reply(200, {"name": "hero", "kind": "banner", "stamp": "a" * 64})}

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
    return asyncio.run(st.studio_image(**kw))


def test_a_graphic_is_one_post_as_mira(sent: list[Any]) -> None:
    out = _run(package_id=PID, name="hero", kind="banner", subject=" a market ")
    assert sent[1:] == [("POST", f"/studio/packages/{PID}/assets/hero",
                         {"subject": "a market", "kind": "banner"}, st.ACTOR_VIA)]
    assert out["ok"] is True and out["name"] == "hero" and out["kind"] == "banner"
    _run(package_id=PID, name="hero")
    assert sent[2][2] == {"subject": ""}  # no kind: the route keeps the kind of the name


@pytest.mark.parametrize("kw", [
    {"package_id": "x", "name": "hero"}, {"package_id": PID, "name": "../x"},
    {"package_id": PID, "name": "A"}, {"package_id": PID, "name": "hero", "kind": "gif"},
    {"package_id": PID, "name": "hero", "subject": "x" * 201},
])
def test_a_bad_input_sends_nothing(sent: list[Any], kw: dict[str, Any]) -> None:
    out = _run(**kw)
    assert out["ok"] is False and len(sent) == 1


def test_the_route_refusals_become_sentences(sent: list[Any]) -> None:
    sent[0]["r"] = st._Reply(404, {"detail": "Not found"})
    assert _run(package_id=PID, name="hero")["ok"] is False
    sent[0]["r"] = st._Reply(402, {"detail": {"code": "art_refused", "message": "Out of credits."}})
    out = _run(package_id=PID, name="hero")
    assert out["status"] == 402 and out["errors"][0]["message"] == "Out of credits."
    sent[0]["r"] = st._Reply(422, {"detail": {"message": "An app holds at most 40 graphics. Delete one first."}})
    assert "at most 40" in _run(package_id=PID, name="hero")["errors"][0]["message"]


def test_a_network_failure_says_the_picture_may_exist(sent: list[Any]) -> None:
    sent[0]["r"] = st._Refused(st._ART_MAYBE)
    assert "may still be in the making" in _run(package_id=PID, name="hero")["errors"][0]["message"]


def test_the_tool_is_a_write_in_the_dark_studio_art_pack_only() -> None:
    from acb_skills import tool_packs as tp

    assert st.studio_image.__tool_risk__["read_only"] is False
    owners = [slug for slug, fam in sf.SKILL_FAMILIES.items() if "studio_image" in fam["tools"]]
    assert owners == ["studio-art"]
    assert "studio-art" not in tp.FOLLOWS
    assert "studio-art" not in tp.with_followers({"studio", "studio-more"})
    assert tp.PACKS["studio-art"].surface_slugs == ()
    assert tp.matched_layer("studio-art", "make icons for my studio app") == "words"
    assert tp.matched_layer("studio-art", "change the logo of my organization") is None


# Each picture is bought, so the run drops the pack and its tool for an org off STUDIO_ART_ORGS.
# Mutation: return *allow* unchanged from ``_without_closed_art``, or the tools unchanged from
# ``_drop_studio_art_unless_on`` -> red.

ART_ORG = "33333333-3333-3333-3333-333333333333"


@pytest.mark.parametrize("listed,on", [("", False), ("44444444-4444-4444-4444-444444444444", False),
                                       (ART_ORG, True), ("*", True)])
def test_the_run_drops_the_art_pack_and_tool_off_the_flag(
        monkeypatch: pytest.MonkeyPatch, listed: str, on: bool) -> None:
    import orchestrator._tool_injection as ti
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_art_orgs", listed)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: ART_ORG)
    assert frozenset(fn.__name__ for fn in st.STUDIO_ART_TOOLS) == st.STUDIO_ART_NAMES
    allow = frozenset({"studio", "studio-art"})
    assert ("studio-art" in ti._without_closed_art(allow)) is on
    assert ti._without_closed_art(frozenset({"studio"})) == frozenset({"studio"})
    tools, dropped = ti._drop_studio_art_unless_on([st.studio_image, st.studio_plan], [])
    assert (st.studio_image in tools) is on and st.studio_plan in tools
    assert dropped == ([] if on else ["studio_image"])


def test_a_run_with_no_org_drops_the_graphics(monkeypatch: pytest.MonkeyPatch) -> None:
    import orchestrator._tool_injection as ti
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_art_orgs", "*")
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: None)
    assert "studio-art" not in ti._without_closed_art(frozenset({"studio-art"}))


def test_the_read_of_an_app_lists_its_graphics_with_their_stamps() -> None:
    package = {"manifest": {"assets": {"hero": {"stamp": "a" * 64, "kind": "banner"},
                                       "../x": {"stamp": "b" * 64, "kind": "icon"}}}}
    assert st._graphics(package) == [{"name": "hero", "kind": "banner", "stamp": "a" * 12}]
    assert st._graphics({"manifest": {}}) == [] and st._graphics({}) == []


async def test_the_run_wires_both_drops_of_a_closed_org(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each picture costs credits, so the drops must be CALLED. Mutation: remove
    ``allow = _without_closed_art(allow)``, or the ``_drop_studio_art_unless_on``
    call of the owner filter -> red."""
    import orchestrator._tool_injection as ti
    from acb_common import get_settings

    body = inspect.getsource(ti._apply_tool_packs)
    assert "allow = _without_closed_art(allow)" in body
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_art_orgs", "")
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: ART_ORG)
    monkeypatch.setattr(ti, "_studio_open", lambda: True)

    async def held() -> bool:
        return True

    monkeypatch.setattr(ti, "_studio_member_open", held)
    out, dropped = await ti._drop_pack_unless_studio([st.studio_image, st.studio_plan], [])
    assert st.studio_image not in out and "studio_image" in dropped and st.studio_plan in out


# ── studio_image_delete (task 6705) ──────────────────────────────────────────


def _delete_env(monkeypatch: pytest.MonkeyPatch, decision: str, status: int = 200,
                access: str = "owner", second: str = "a" * 64) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    async def _send(method: str, path: str, body: Any, act: str = "", miss: str = "",
                    timeout: float = 15.0, *, via: str = "") -> Any:
        calls.append((method, path))
        if method == "GET":
            stamp = second if any(c[0] == "CARD" for c in calls) else "a" * 64
            manifest = {"assets": {"hero": {"stamp": stamp, "kind": "banner"}}}
            return st._Reply(200, {"package": {"name": "Stall", "access": access,
                                              "manifest": manifest}})
        assert via == st.ACTOR_VIA
        return st._Reply(status, {"name": "hero", "deleted": True})

    async def _decide(*a: Any, **k: Any) -> str:
        calls.append(("CARD", a[0]))
        return decision

    async def _held() -> bool:
        return False

    monkeypatch.setattr(st, "_send", _send)
    monkeypatch.setattr(st, "_decide", _decide)
    monkeypatch.setattr(st, "_chat_is_held", _held)
    return calls


def test_a_delete_shows_one_card_then_sends_one_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _delete_env(monkeypatch, "approved")
    out = asyncio.run(st.studio_image_delete(PID, "hero"))
    assert out["ok"] is True
    assert [c[0] for c in calls] == ["GET", "CARD", "GET", "DELETE"]
    assert calls[-1][1] == f"/studio/packages/{PID}/assets/hero"
    assert st.studio_image_delete.__tool_risk__["destructive"] is True


@pytest.mark.parametrize("decision", ["stopped", "revised", "no_card"])
def test_a_delete_without_approval_sends_nothing(
        monkeypatch: pytest.MonkeyPatch, decision: str) -> None:
    calls = _delete_env(monkeypatch, decision)
    out = asyncio.run(st.studio_image_delete(PID, "hero"))
    assert out["ok"] is False and out["decision"] == decision
    assert "DELETE" not in [c[0] for c in calls]
    assert "restore" not in out["note"].lower() and "History" not in out["note"]
    if decision == "no_card":
        assert st._ART_NO_CARD in out["note"]


def test_an_unknown_name_shows_no_card(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _delete_env(monkeypatch, "approved")
    out = asyncio.run(st.studio_image_delete(PID, "cover"))
    assert out["ok"] is False and [c[0] for c in calls] == ["GET"]


def test_a_broken_answer_of_the_delete_says_it_may_be_out(monkeypatch: pytest.MonkeyPatch) -> None:
    _delete_env(monkeypatch, "approved", status=502)
    out = asyncio.run(st.studio_image_delete(PID, "hero"))
    assert "may or may not be out" in out["errors"][0]["message"]


def test_a_member_who_only_uses_the_app_gets_no_card(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _delete_env(monkeypatch, "approved", access="viewer")
    out = asyncio.run(st.studio_image_delete(PID, "hero"))
    assert out["ok"] is False and [c[0] for c in calls] == ["GET"]


def test_a_picture_made_while_the_card_waits_stays(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _delete_env(monkeypatch, "approved", second="b" * 64)
    out = asyncio.run(st.studio_image_delete(PID, "hero"))
    assert out["ok"] is False and "DELETE" not in [c[0] for c in calls]
