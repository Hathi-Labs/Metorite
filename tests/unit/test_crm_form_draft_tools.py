"""CRM-FORMS WF-3c (task 6092): the chat, and the draft of a live form.

Spec: ``project-docs/specs/crm_conversational.md`` "WF-3c build notes".
Code: ``apps/agents/agent-crm/agents.py`` and the dark pack
``crm-form-drafts``. No model runs, and no database: a fake gateway answers.

1. A change of a live form goes to the draft, on top of what waits. A free key
   saves with no card, and an ask of WF-6a shows its card.
2. Publishing the changes always shows a card, with each value.
3. Going back shows a card, and it says that visitors see nothing new.
4. With the flag off, each tool does what it did before.
5. The pack and its tools reach no org off ``CRM_FORM_DRAFT_ORGS``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agent_framework")

from acb_common import get_settings
from acb_skills import tool_packs as tp

from tests.unit.test_crm_form_write_tools import (
    _M,
    _ME,
    FORM_ID,
    TOKEN,
    _card_text,
    _chat,
    _form,
    _gateway,
    approve,
    deny,
    writes,
)

GOLDEN = Path(__file__).parent / "golden"
ORG = "00000000-0000-0000-0000-00000000aaaa"
TOOLS = ("crm_publish_form_changes", "crm_restore_form")
_ITEMS = [{"number": 2, "by": _ME, "at": "2026-12-03", "live": True, "changed": ["name"]},
          {"number": 1, "by": None, "at": "2026-12-02", "live": False, "changed": None}]
_ABSENT = object()


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


def _route(pending: Any = None, *, write: Any = None, items: Any = None, gone: Any = (),
           left: Any = (), **over: Any) -> Any:
    """The gateway of an org on the flag. *pending* ``_ABSENT`` is the flag off."""
    held = {} if pending is _ABSENT else {"pending": pending}

    def answer(call: dict) -> tuple[int, Any]:
        path, method = call["path"], call["method"]
        if path == "/crm/mode":
            return 200, {"mode": "native", "forms": True}
        if method == "GET" and path == "/crm/forms":
            return 200, {"items": [{"id": FORM_ID, "name": "Demo request"}], "next_cursor": None}
        if method == "GET" and path == f"/crm/forms/{FORM_ID}":
            return 200, _form(**held, **over)
        if method == "GET" and path.endswith("/versions"):
            return 200, {"items": _ITEMS if items is None else items}
        if method == "GET":
            return 200, {"items": []}
        if write is not None:
            return write(call)
        body = {k: v for k, v in (call.get("json") or {}).items() if k != "version"}
        if path.endswith("/pending"):
            return 200, _form(pending=body, version=4)
        if path.endswith("/restore"):
            return 200, _form(pending={"daily_cap": 9}, version=4, missing_pictures=list(gone),
                              left_out=list(left))
        return 200, _form(**{**held, **({} if path.endswith("/update") else body)}, version=4)

    return answer


# ── 1. A change of a live form ──────────────────────────────────────────────


@pytest.mark.parametrize("status", ["live", "paused"])
async def test_a_free_key_saves_to_the_draft_with_no_card(status: str, monkeypatch) -> None:
    """Mutation: send the PATCH -> the live page moves with no card -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route({"daily_cap": 9}, status=status))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"name": "Demo today", "version": 3})
    assert cards == []
    (sent,) = writes(calls)
    assert (sent["method"], sent["path"]) == ("PUT", f"/crm/forms/{FORM_ID}/pending")
    assert sent["json"] == {"daily_cap": 9, "name": "Demo today", "version": 3}
    assert f"Changed the {status} form" in out and "It is not published." in out
    assert "draft form" not in out and TOKEN not in out
    assert "name: «Demo request» → «Demo today»" in out


@pytest.mark.parametrize("changes", [
    {"thank_you": {"kind": "redirect", "url": "https://shop.example/t"}},
    {"allowed_origins": ["https://shop.example"]}, {"privacy_contact": "x@shop.example"},
    {"owner_rule": {"kind": "member", "email": "x@shop.example"}}, {"fields": [], "version": 3}])
async def test_each_ask_of_the_draft_rule_shows_its_card(changes: dict, monkeypatch) -> None:
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _route(None))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, changes)
    assert len(cards) == 1 and writes(calls) == [] and out.startswith("Declined:")
    assert "see no change until a CRM admin publishes the changes" in _card_text(cards[0])


async def test_a_chat_that_read_outside_text_shows_the_card(monkeypatch) -> None:
    async def no() -> bool:
        return False

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route(None))
    monkeypatch.setattr(_M, "_draft_form_acts_at_once", no)
    await _M.crm_update_form(FORM_ID, {"name": "Demo today"})
    assert len(cards) == 1 and "«Demo request» → «Demo today»" in _card_text(cards[0])
    assert writes(calls)[0]["path"].endswith("/pending")


@pytest.mark.parametrize(("pending", "status", "path"), [
    (_ABSENT, "live", f"/crm/forms/{FORM_ID}"), (None, "draft", f"/crm/forms/{FORM_ID}")])
async def test_with_the_flag_off_or_a_draft_the_write_is_the_patch_of_before(
        pending: Any, status: str, path: str, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route(pending, status=status))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"name": "Demo today"})
    (sent,) = writes(calls)
    assert (sent["method"], sent["path"]) == ("PATCH", path)
    assert len(cards) == (1 if status == "live" else 0)
    assert "not published" not in out


# ── 2. What crm_get_form says ───────────────────────────────────────────────


async def test_the_read_names_what_waits_and_the_versions(monkeypatch) -> None:
    _gateway(monkeypatch, _route({"name": "Demo today", "confirmation_mail": {"enabled": True}}))
    out = await _M.crm_get_form(FORM_ID)
    assert "NOT PUBLISHED YET: name" in out.splitlines()[1]
    assert out.startswith("Form «Demo today»"), "the form to edit has its changes"
    assert "  - Name: «Demo request»" in out, "what visitors see now"
    assert "version 2, from 2026-12-03, by «sales@fracktal.in», changed name, live now" in out
    assert "version 1, from 2026-12-02" in out and TOKEN not in out


async def test_the_read_of_a_draft_form_or_of_an_org_off_the_flag_is_of_before(monkeypatch) -> None:
    for route in (_route(_ABSENT), _route(None, status="draft")):
        calls = _gateway(monkeypatch, route)
        out = await _M.crm_get_form(FORM_ID)
        assert "publish" not in out.lower() and "versions" not in out
        assert [c for c in calls if c["path"].endswith("/versions")] == []


async def test_the_read_gives_the_page_and_the_questions_to_edit(monkeypatch) -> None:
    """The next change replaces the whole page, so the read gives the one that waits."""
    pic = "0b5a050f-8196-4cb9-944a-2ebe82daa1ee"
    page = {"parts": [{"kind": "picture", "id": pic, "alt": "New printer"}, {"kind": "form"}]}
    fields = [{"key": "city", "label": "Which city?", "type": "text", "required": False}]
    _gateway(monkeypatch, _route({"landing": page, "fields": fields},
                                 landing={"parts": [{"kind": "text", "text": "Old words"},
                                                    {"kind": "form"}]}))
    out = await _M.crm_get_form(FORM_ID)
    top, _, now = out.partition("What visitors see now")
    assert f'"id": "{pic}"' in top and "Which city?" in top and "Old words" not in top
    assert "Old words" in now and "Fields (1):" in top


async def test_the_owner_can_turn_the_free_save_off_in_one_line(monkeypatch) -> None:
    monkeypatch.setattr(_M, "_FORM_WAITS_ACTS_AT_ONCE", False)
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route(None))
    with _chat():
        await _M.crm_update_form(FORM_ID, {"name": "Demo today"})
    assert len(cards) == 1 and writes(calls)[0]["path"].endswith("/pending")
    cards.clear()
    _gateway(monkeypatch, _route(None, status="draft"))
    with _chat():
        await _M.crm_update_form(FORM_ID, {"name": "Demo today"})
    assert cards == [], "a draft form keeps the rule of WF-6a"


async def test_a_publish_of_a_live_form_points_to_its_changes(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route({"name": "Demo today"}))
    out = await _M.crm_publish_form(FORM_ID)
    assert "crm_publish_form_changes" in out and cards == [] and writes(calls) == []
    for route in (_route(None), _route(_ABSENT)):
        calls = _gateway(monkeypatch, route)
        assert "is live. Its public link takes posts." in await _M.crm_publish_form(FORM_ID)
        assert len(writes(calls)) == 1


async def test_a_resume_names_the_changes_that_stay_unpublished(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route({"name": "Demo today"}, status="paused"))
    out = await _M.crm_publish_form(FORM_ID)
    assert "These changes wait" in _card_text(cards[0]) and len(writes(calls)) == 1
    assert "still not published" in out


# ── 3. Publish the changes ──────────────────────────────────────────────────


async def test_publishing_always_shows_a_card_with_each_value(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route({"name": "Demo today", "daily_cap": 9}))
    with _chat():
        out = await _M.crm_publish_form_changes("Demo request")
    (card,) = cards
    shown = _card_text(card)
    assert "«Demo request» → «Demo today»" in shown and "500 → 9" in shown
    assert "see the new page on the next load" in shown
    (sent,) = writes(calls)
    assert (sent["method"], sent["path"], sent["json"]) == (
        "POST", f"/crm/forms/{FORM_ID}/update", {"version": 3})
    assert out.startswith("Published the changes of the form") and TOKEN not in out


@pytest.mark.parametrize(("route", "said"), [
    (_route(None), "has no changes to publish"), (_route({}), "has no changes to publish"),
    (_route(_ABSENT), "does not keep unpublished changes"),
    (_route({"name": "X"}, status="draft"), "This form is a draft."),
    (_route({"name": "X"}, status="closed"), "closed"),
    (_route({"confirmation_mail": {"enabled": True}}), "Publish them in the form editor"),
    (_route({"name": "X", "a_later_key": 1}), "Publish them in the form editor")])
async def test_a_publish_that_cannot_be_shown_asks_nothing_and_writes_nothing(
        route: Any, said: str, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, route)
    out = await _M.crm_publish_form_changes(FORM_ID)
    assert said in out and cards == [] and writes(calls) == []


async def test_changes_that_fit_no_card_are_not_published(monkeypatch) -> None:
    cards = approve(monkeypatch)
    many = [{"key": f"f{n}", "label": "x" * 100, "type": "text", "required": False}
            for n in range(60)]
    calls = _gateway(monkeypatch, _route({"fields": many}))
    out = await _M.crm_publish_form_changes(FORM_ID)
    assert "too long to show on one card" in out and cards == [] and writes(calls) == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("person", [True, False])
async def test_a_no_and_a_run_with_no_person_write_nothing(
        tool: str, person: bool, monkeypatch) -> None:
    if person:
        deny(monkeypatch)
    calls = _gateway(monkeypatch, _route({"name": "X"}))
    out = await getattr(_M, tool)(FORM_ID)
    assert out.startswith("Declined:" if person else "Not shown:") and writes(calls) == []


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize(("status", "code"), [
    (409, "version_conflict"), (409, "nothing_pending"), (409, "version_gone"), (409, "live_changed"),
    (403, "not_crm_admin"), (422, "unknown_picture")])
async def test_each_refusal_reaches_the_member_in_words(
        tool: str, status: int, code: str, monkeypatch) -> None:
    approve(monkeypatch)
    _gateway(monkeypatch, _route({"name": "X"}, write=lambda _c: (
        status, {"detail": {"code": code, "message": "No."}})))
    out = await getattr(_M, tool)(FORM_ID)
    assert "Nothing was changed" in out and f"(code {code})" in out


# ── 4. Go back ──────────────────────────────────────────────────────────────


async def test_going_back_picks_the_newest_old_version_and_shows_a_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _route({"name": "Waits"}))
    with _chat():
        out = await _M.crm_restore_form(FORM_ID)
    shown = _card_text(cards[0])
    assert "Visitors see nothing new until a CRM admin publishes them." in shown
    assert "version 1" in shown and "Goes away" in shown and "name" in shown
    (sent,) = writes(calls)
    assert (sent["path"], sent["json"]) == (f"/crm/forms/{FORM_ID}/versions/1/restore",
                                            {"version": 3})
    assert "Version 1 of the form" in out and "It is not published." in out


async def test_going_back_says_a_picture_that_is_gone_and_a_version_that_is_not(monkeypatch) -> None:
    approve(monkeypatch)
    _gateway(monkeypatch, _route(None, gone=["a"], left=["closes_at"]))
    out = await _M.crm_restore_form(FORM_ID, 1)
    assert "1 picture of that version is gone." in out and "did not come back: closes" in out
    calls = _gateway(monkeypatch, _route(None))
    out = await _M.crm_restore_form(FORM_ID, 7)
    assert "has no version 7." in out and "version 1" in out and writes(calls) == []
    calls = _gateway(monkeypatch, _route(None, items=[]))
    assert "no old version" in await _M.crm_restore_form(FORM_ID) and writes(calls) == []
    for route in (_route(_ABSENT), _route(None, status="closed")):
        calls = _gateway(monkeypatch, route)
        assert "othing was changed" in await _M.crm_restore_form(FORM_ID) and writes(calls) == []


# ── 5. The pack is dark ─────────────────────────────────────────────────────


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch):
    s = get_settings()
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("crm_enabled", True),
                        ("crm_orgs", "*"), ("crm_forms_orgs", "*"), ("crm_form_draft_orgs", "")):
        monkeypatch.setattr(s, name, value, raising=False)
    return s


def test_an_org_off_the_flag_never_gets_the_pack(box, monkeypatch) -> None:
    for drafts, forms, crm, on in (("", "*", True, False), ("other", "*", True, False),
                                   (ORG, "", True, False), (ORG, "*", False, False),
                                   (ORG, "*", True, True), ("*", ORG, True, True)):
        monkeypatch.setattr(box, "crm_form_draft_orgs", drafts)
        monkeypatch.setattr(box, "crm_forms_orgs", forms)
        monkeypatch.setattr(box, "crm_enabled", crm)
        assert (tp.FORM_DRAFTS_PACK in tp.packs_on(ORG)) is on, (drafts, forms, crm)
        assert (tp.FORM_DRAFTS_PACK not in tp.hidden_packs(ORG)) is on, (drafts, forms, crm)
    monkeypatch.setattr(box, "tool_packs", "projects")
    assert tp.FORM_DRAFTS_PACK not in tp.packs_on(ORG), "it follows crm-records"


def test_the_flag_reader_is_the_one_of_the_gateway(box, monkeypatch) -> None:
    from gateway.routes.crm import flags

    for drafts, forms in (("", "*"), (ORG, "*"), (ORG, ""), ("*", ORG), ("other", "*")):
        monkeypatch.setattr(box, "crm_form_draft_orgs", drafts)
        monkeypatch.setattr(box, "crm_forms_orgs", forms)
        assert tp._form_drafts_on(box, ORG) == flags.form_draft_allowed(ORG)


def test_the_words_load_nothing_with_the_flag_off(box, monkeypatch) -> None:
    member = tp._member_part("sales@fracktal.in")
    turn = tp.PackTurn(ORG, "chat-1", member, 1, (), "go back to the old quote form", True)
    off = tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56)
    assert tp.FORM_DRAFTS_PACK not in off.slugs
    monkeypatch.setattr(box, "crm_form_draft_orgs", ORG)
    assert tp.FORM_DRAFTS_PACK in tp.choose(turn, allowed=tp.packs_on(ORG), base_tools=56).slugs


async def test_a_run_of_an_org_off_the_flag_loses_the_tools(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    assert frozenset(TOOLS) == ti.FORM_DRAFT_WRITES

    def tool(name: str):
        def fn() -> None: ...
        fn.__name__ = name
        return fn

    pool = [tool("crm_list_records"), *(tool(t) for t in TOOLS)]
    monkeypatch.setattr(ti, "_crm_form_drafts_open", lambda: False)
    kept, dropped = await ti._drop_pack_mirror_writes(list(pool), [], held=False)
    assert [t.__name__ for t in kept] == ["crm_list_records"] and set(TOOLS) <= set(dropped)
    monkeypatch.setattr(ti, "_crm_form_drafts_open", lambda: True)
    kept, dropped = await ti._drop_pack_mirror_writes(list(pool), [], held=False)
    assert set(TOOLS) <= {t.__name__ for t in kept} and not set(TOOLS) & set(dropped)


def test_the_flag_of_a_run_fails_closed(monkeypatch) -> None:
    from orchestrator import _tool_injection as ti

    monkeypatch.setattr(ti, "_run_org_or_none", lambda: None)
    assert ti._crm_form_drafts_open() is False

    def broken() -> str:
        raise RuntimeError("down")

    monkeypatch.setattr(ti, "_run_org_or_none", broken)
    assert ti._crm_form_drafts_open() is False


def test_the_pack_holds_the_two_tools_and_no_golden_row_names_them() -> None:
    from acb_skills import skill_packs as skp
    from acb_skills.skill_families import SKILL_FAMILIES

    assert SKILL_FAMILIES[tp.FORM_DRAFTS_PACK]["tools"] == TOOLS
    assert tp.PACKS[tp.FORM_DRAFTS_PACK].quiet_on == ("studio",)
    assert tp.PACKS[tp.FORM_DRAFTS_PACK].surface == "crm-forms"
    assert tp._FORM_LIVE in tp.PACKS[tp.FORM_DRAFTS_PACK].references
    assert tp.FORM_DRAFTS_PACK in skp.CHAT_TOOL_LEFT_OUT
    assert tp.FOLLOWS[tp.FORM_DRAFTS_PACK] == "crm-records"
    for name in TOOLS:
        assert name in tp.PACKS[tp.FORM_DRAFTS_PACK].rules
    for file in ("studio_split_matrix.json", "specialists_retired_off.json", "tool_search_off.json"):
        said = (GOLDEN / file).read_text(encoding="utf-8")
        assert tp.FORM_DRAFTS_PACK not in said and not any(t in said for t in TOOLS), file


def test_the_manifest_names_a_tool_or_a_reason_for_each_route() -> None:
    from acb_common.app_manifests.crm import CRM

    got = {(r.method, r.path.removeprefix("/crm/forms/{form_id}")): r.tool for r in CRM.routes
           if r.path.startswith("/crm/forms/{form_id}/")}
    assert got[("PUT", "/pending")] == "crm_update_form"
    assert got[("DELETE", "/pending")] == ""
    assert got[("POST", "/update")] == "crm_publish_form_changes"
    assert got[("GET", "/versions")] == "crm_get_form"
    assert got[("POST", "/versions/{number}/restore")] == "crm_restore_form"
    discard = next(r for r in CRM.routes if (r.method, r.path) == (
        "DELETE", "/crm/forms/{form_id}/pending"))
    assert discard.cls == "X" and discard.reason
