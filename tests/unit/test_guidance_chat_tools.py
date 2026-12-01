"""SW-31c (task 1531): the chat reads and saves the agent guidance.

Spec: ``project-docs/specs/agent_coordination.md`` SW-31 (D140.6) and
``project-docs/specs/chat_parity.md``. The module is
``packages/acb_skills/acb_skills/guidance_tools.py``. The two tools are in the
dark pack ``settings`` (owner ``settings-keeper``, PAR-5). The brief named
``projects-bulk``, and two more tools there break the cap of a measured turn
(``test_projects_packs.py``, 56 + 31 + 24 = 111 > 110).

The fence holds:

* the read gives the blocks nearest first, for a task and for a project;
* the history read gives the versions of one scope, newest first;
* the save shows ONE card that names the scope (from the server) and shows
  the whole new text, and it sends no write before the approve;
* text that does not fit whole on the card gets a refusal and no card;
* a held chat drops the save, at the pack and in the tool;
* a 403 and a 404 each give one sentence;
* no tool takes a member or an org, and each request goes as the run member;
* the parity rows and the ceiling of ``chat_parity``.

Each case names, in its docstring, the mutation that turns it red (R7).
"""

from __future__ import annotations

import inspect
import json
from typing import Any

import httpx
import pytest
from acb_skills import chat_parity as cp
from acb_skills import egress as eg
from acb_skills import guidance_tools as gt
from acb_skills.skill_families import SKILL_FAMILIES

MEMBER = "lead@acme.com"
SPACE = "11111111-1111-4111-8111-111111111111"
PROJECT = "22222222-2222-4222-8222-222222222222"
TASK = "33333333-3333-4333-8333-333333333333"


def _row(rid: str, version: int, body: str, pid: str | None) -> dict[str, Any]:
    return {"id": rid, "project_id": pid, "version": version, "body": body,
            "written_by": "lead@acme.com", "written_at": "2026-11-30T10:00:00+00:00"}


class Gateway:
    """A fake gateway. The key is the verb, the path and the ``project_id``
    of the query. Each call is logged with its body and its member header."""

    def __init__(self, answers: dict[tuple[str, str, str | None], Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, str | None, Any, str]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        pid = request.url.params.get("project_id")
        key = (request.method, request.url.path, pid)
        self.calls.append((*key, body, request.headers.get("X-User-Email", "")))
        answer = self.answers.get(key, (404, {"detail": "Not Found"}))
        if isinstance(answer, list):  # a list answers in turn
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        status, data = answer
        return httpx.Response(status, json=data)

    def writes(self) -> list[tuple[str, str, Any]]:
        return [(v, p, b) for v, p, _q, b, _m in self.calls if v != "GET"]


@pytest.fixture()
def gw(monkeypatch: pytest.MonkeyPatch):
    """The member is verified, the chat is not held, and the gateway is fake."""

    def make(answers: dict[tuple[str, str, str | None], Any]) -> Gateway:
        gate = Gateway(answers)
        monkeypatch.setattr(gt, "_transport", lambda: httpx.MockTransport(gate.handler))
        return gate

    monkeypatch.setattr(gt, "_member", lambda: MEMBER)

    async def not_held() -> bool:
        return False

    monkeypatch.setattr(gt, "_held", not_held)
    return make


@pytest.fixture()
def cards(monkeypatch: pytest.MonkeyPatch):
    """Record each card. The answer is ``cards.answer`` (True approves)."""

    class Cards(list):
        answer = True

    shown = Cards()

    async def approved(title: str, detail: str, context: str, member: str) -> bool:
        shown.append({"title": title, "detail": detail, "context": context, "member": member})
        return shown.answer

    monkeypatch.setattr(gt, "_approved", approved)
    monkeypatch.setattr(gt, "_not_done", lambda: "Not done. The guidance did not change.")
    return shown


def _tree() -> dict[tuple[str, str, str | None], Any]:
    """A space with one project under it, as the Projects route gives them."""
    return {
        ("GET", f"/projects/nodes/{PROJECT}", None): (200, {
            "id": PROJECT, "name": "Website", "parent_project_id": SPACE,
            "parent_hidden": False}),
        ("GET", f"/projects/nodes/{SPACE}", None): (200, {
            "id": SPACE, "name": "Marketing", "parent_project_id": None,
            "parent_hidden": False}),
    }


# ── R5: no member and no org from input ─────────────────────────────────────


@pytest.mark.parametrize("fn", gt.GUIDANCE_TOOLS)
def test_no_tool_takes_a_member_or_an_org(fn) -> None:
    """Mutation: add a ``member`` or an ``org`` parameter -> red."""
    params = set(inspect.signature(fn).parameters)
    for bad in ("member", "email", "user", "org", "organization_id", "tenant", "written_by"):
        assert bad not in params, (fn.__name__, bad)


def test_each_tool_carries_its_risk() -> None:
    """The read is read only. The save is a destructive write that stays in
    Metorite. Mutation: drop ``read_only=True`` from the read -> red."""
    assert gt.agent_guidance.__tool_risk__["read_only"] is True
    assert gt.agent_guidance.__tool_risk__["open_world"] is False
    risk = gt.set_agent_guidance.__tool_risk__
    assert risk["read_only"] is False and risk["destructive"] is True
    assert risk["open_world"] is False


async def test_no_member_sends_no_request(gw, cards, monkeypatch) -> None:
    """Mutation: drop the member check -> a request goes out -> red."""
    gate = gw({})
    monkeypatch.setattr(gt, "_member", lambda: "")
    assert await gt.set_agent_guidance("Be brief.", whole_organization=True) == gt.NO_MEMBER
    assert "confirm who asked" in await gt.agent_guidance(project_id=PROJECT)
    assert gate.calls == [] and cards == []


# ── The read: nearest first ─────────────────────────────────────────────────


async def test_a_task_read_gives_the_blocks_nearest_first_as_the_member(gw) -> None:
    """The route's order is kept, and each body is quoted. Mutation: sort the
    blocks -> red."""
    gate = gw({("GET", f"/agent-guidance/tasks/{TASK}", None): (200, {"blocks": [
        {"id": "b1", "level": "project", "version": 3, "body": "Ship small PRs.",
         "source": {"kind": "project", "project_id": PROJECT, "name": "Website",
                    "hidden": False}},
        {"id": "b2", "level": "space", "version": 1, "body": "Use the house style.",
         "source": {"hidden": True}},
        {"id": "b3", "level": "company", "version": 7, "body": "# Rule\nBe kind.",
         "source": {"kind": "company", "project_id": None, "name": None, "hidden": False}},
    ], "dropped": 0})})
    out = await gt.agent_guidance(task_id=TASK)
    assert out.startswith(gt.READ_HEADER)
    a, b, c = (out.index(x) for x in ('Project "Website"', "Space that you cannot see",
                                      "Whole organization"))
    assert a < b < c
    assert "> # Rule\n> Be kind." in out
    assert [(v, p, m) for v, p, _q, _b, m in gate.calls] == [
        ("GET", f"/agent-guidance/tasks/{TASK}", MEMBER)]


async def test_a_project_read_walks_up_nearest_first_then_the_org(gw) -> None:
    """THE acceptance: a lead asks for the guidance of a project and gets it
    nearest first. Mutation: read the org first -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": [
        _row("p2", 2, "Website rule.", PROJECT)]})
    answers[("GET", "/agent-guidance/history", SPACE)] = (200, {"rows": [
        _row("s1", 1, "Marketing rule.", SPACE)]})
    answers[("GET", "/agent-guidance/history", None)] = (200, {"rows": [
        _row("o4", 4, "Org rule.", None)]})
    gate = gw(answers)
    out = await gt.agent_guidance(project_id=PROJECT)
    first, second, third = (out.index(x) for x in ("> Website rule.", "> Marketing rule.",
                                                   "> Org rule."))
    assert first < second < third
    assert '1. Project "Website" (version 2' in out
    assert '2. Space "Marketing" (version 1' in out
    assert "3. Whole organization (version 4" in out
    assert {m for *_x, m in gate.calls} == {MEMBER}
    assert gate.writes() == []


async def test_a_project_under_a_hidden_parent_says_so(gw) -> None:
    """The walk stops at a parent that the member cannot see, and says that
    a task read shows each block. Mutation: read the hidden parent -> red."""
    answers = {("GET", f"/projects/nodes/{PROJECT}", None): (200, {
        "id": PROJECT, "name": "Website", "parent_project_id": SPACE, "parent_hidden": True}),
        ("GET", "/agent-guidance/history", PROJECT): (200, {"rows": []}),
        ("GET", "/agent-guidance/history", None): (200, {"rows": []})}
    gate = gw(answers)
    out = await gt.agent_guidance(project_id=PROJECT)
    assert "A parent that you cannot see" in out
    assert ("GET", f"/projects/nodes/{SPACE}") not in {(v, p) for v, p, *_r in gate.calls}


async def test_the_history_read_gives_one_scope_newest_first(gw) -> None:
    """Mutation: drop the ``limit`` or the order of the route -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": [
        _row("p2", 2, "New text.", PROJECT), _row("p1", 1, "Old text.", PROJECT)]})
    gate = gw(answers)
    out = await gt.agent_guidance(project_id=PROJECT, versions=5)
    assert out.startswith(gt.HISTORY_HEADER)
    assert 'Scope: the project "Website".' in out
    assert out.index("Version 2") < out.index("Version 1")
    history = [c for c in gate.calls if c[1] == "/agent-guidance/history"]
    assert len(history) == 1


async def test_the_org_history_sends_no_project(gw) -> None:
    """With no project, the read is the org. Mutation: send a project id -> red."""
    gate = gw({("GET", "/agent-guidance/history", None): (200, {"rows": [
        _row("o1", 1, "Org rule.", None)]})})
    out = await gt.agent_guidance(versions=1)
    assert "Scope: the whole organization." in out
    assert [(v, p, q) for v, p, q, _b, _m in gate.calls] == [
        ("GET", "/agent-guidance/history", None)]


async def test_a_read_of_an_off_org_is_one_sentence(gw) -> None:
    """The flag off gives 404 on every route. Mutation: answer the raw status -> red."""
    gw({})
    assert await gt.agent_guidance() == gt.OFF
    assert await gt.agent_guidance(task_id=TASK) == gt.TASK_HIDDEN


async def test_a_bad_id_sends_nothing(gw) -> None:
    """An id is a UUID, so no path is built from model text. Mutation: drop
    the UUID check -> red."""
    gate = gw({})
    assert await gt.agent_guidance(project_id="../admin") == gt.BAD_PROJECT
    assert await gt.agent_guidance(task_id="#12") == gt.BAD_TASK
    assert await gt.set_agent_guidance("x", project_id="../admin") == gt.BAD_PROJECT
    assert gate.calls == []


# ── The save: one card, the scope and the whole text ────────────────────────


async def test_the_save_shows_one_card_with_the_scope_and_the_text_then_saves(gw, cards) -> None:
    """THE acceptance: a lead asks to change it, sees one card, approves,
    and a new version is saved. The scope name comes from the server.
    Mutation: name the scope from the model, or cut the text -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": [
        _row("p2", 2, "Old text.", PROJECT)]})
    answers[("POST", "/agent-guidance", None)] = (201, _row("p3", 3, "x", PROJECT))
    gate = gw(answers)
    text = "Ship small PRs.\nWrite tests first."
    out = await gt.set_agent_guidance(text, project_id=PROJECT)
    assert len(cards) == 1
    card = cards[0]
    assert card["member"] == MEMBER
    assert card["title"] == 'Change the agent guidance of the project "Website"?'
    assert 'Scope: Project "Website"' in card["context"]
    assert "Now: version 2" in card["context"]
    assert "Saves: version 3." in card["context"]
    assert card["context"].endswith(text)
    assert gate.writes() == [("POST", "/agent-guidance", {"project_id": PROJECT, "body": text})]
    assert out == 'Saved version 3 of the agent guidance of the project "Website".'
    assert {m for *_x, m in gate.calls} == {MEMBER}


async def test_a_space_is_named_a_space(gw, cards) -> None:
    """A root of the tree is a space. Mutation: call every node a project -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", SPACE)] = (200, {"rows": []})
    answers[("POST", "/agent-guidance", None)] = (201, _row("s1", 1, "x", SPACE))
    gw(answers)
    await gt.set_agent_guidance("Marketing rule.", project_id=SPACE)
    assert 'Scope: Space "Marketing"' in cards[0]["context"]
    assert "Now: no guidance is saved" in cards[0]["context"]


async def test_the_org_save_names_the_whole_organization(gw, cards) -> None:
    """Mutation: send a project id for the org -> red."""
    gate = gw({("GET", "/agent-guidance/history", None): (200, {"rows": []}),
               ("POST", "/agent-guidance", None): (201, _row("o1", 1, "x", None))})
    out = await gt.set_agent_guidance("Org rule.", whole_organization=True)
    assert cards[0]["title"] == "Change the agent guidance of the whole organization?"
    assert gate.writes() == [("POST", "/agent-guidance", {"project_id": None, "body": "Org rule."})]
    assert out.startswith("Saved version 1")


async def test_a_card_that_did_nothing_sends_no_write(gw, cards) -> None:
    """Mutation: write before the card, or on a decline -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": []})
    answers[("POST", "/agent-guidance", None)] = (201, _row("p1", 1, "x", PROJECT))
    gate = gw(answers)
    cards.answer = False
    out = await gt.set_agent_guidance("New rule.", project_id=PROJECT)
    assert len(cards) == 1
    assert gate.writes() == []
    assert out.startswith("Not done.")


async def test_no_write_goes_out_before_the_card(gw, monkeypatch) -> None:
    """Each request before the card is a read. Mutation: post first -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": []})
    gate = gw(answers)
    seen: list[list[tuple[str, str, Any]]] = []

    async def approved(title: str, detail: str, context: str, member: str) -> bool:
        seen.append(gate.writes())
        return False

    monkeypatch.setattr(gt, "_approved", approved)
    monkeypatch.setattr(gt, "_not_done", lambda: "Not done.")
    await gt.set_agent_guidance("New rule.", project_id=PROJECT)
    assert seen == [[]]


async def test_text_that_cannot_fit_whole_gets_no_card(gw, cards) -> None:
    """Mutation: cut the text to fit the card -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": []})
    gate = gw(answers)
    out = await gt.set_agent_guidance("a" * 5000, project_id=PROJECT)
    assert out.startswith("Nothing changed. The text is too long to show in full on one card")
    assert cards == [] and gate.writes() == []


async def test_text_over_the_block_cap_sends_nothing(gw, cards) -> None:
    """Mutation: drop the cap -> a request goes out -> red."""
    gate = gw({})
    out = await gt.set_agent_guidance("a" * (gt.BLOCK_MAX + 1), whole_organization=True)
    assert out.startswith("Nothing changed. Guidance holds at most 8000")
    assert gate.calls == [] and cards == []


async def test_one_scope_is_named_or_nothing_goes_out(gw, cards) -> None:
    """No scope, or two, is a refusal. An empty project id never means the
    org. Mutation: default to the org -> red."""
    gate = gw({})
    assert await gt.set_agent_guidance("x") == gt.ONE_SCOPE
    assert await gt.set_agent_guidance("x", project_id=PROJECT,
                                       whole_organization=True) == gt.ONE_SCOPE
    assert gate.calls == [] and cards == []


async def test_a_new_version_while_the_card_waited_stops_the_save(gw, cards) -> None:
    """The card showed version 2. Version 3 came while it waited, so the save
    stops. Mutation: drop the second read -> red."""
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = [
        (200, {"rows": [_row("p2", 2, "Old.", PROJECT)]}),
        (200, {"rows": [_row("p3", 3, "Other.", PROJECT)]}),
    ]
    gate = gw(answers)
    assert await gt.set_agent_guidance("Mine.", project_id=PROJECT) == gt.CHANGED_MEANWHILE
    assert gate.writes() == []


async def test_a_403_is_one_sentence(gw, cards) -> None:
    """A member without the right sees the refusal of the route in one
    sentence. Mutation: show the raw status -> red."""
    gw({("GET", "/agent-guidance/history", None): (200, {"rows": []}),
        ("POST", "/agent-guidance", None): (403, {
            "detail": "Only an organization admin can change the agent guidance of the "
                      "whole organization."})})
    out = await gt.set_agent_guidance("Org rule.", whole_organization=True)
    assert out == ("Nothing changed. Only an organization admin can change the agent "
                   "guidance of the whole organization.")
    assert out.count(". ") == 1


async def test_a_403_with_no_reason_is_one_sentence(gw, cards) -> None:
    answers = _tree()
    answers[("GET", "/agent-guidance/history", PROJECT)] = (200, {"rows": []})
    answers[("POST", "/agent-guidance", None)] = (403, {"detail": ["not a string"]})
    gw(answers)
    out = await gt.set_agent_guidance("x", project_id=PROJECT)
    assert out == f"Nothing changed. {gt.NOT_ALLOWED}"


async def test_a_404_says_off_or_not_visible(gw, cards) -> None:
    """The flag off gives 404. Mutation: answer the raw status -> red."""
    gw({})
    out = await gt.set_agent_guidance("x", whole_organization=True)
    assert out == f"Nothing changed. {gt.OFF}"
    out = await gt.set_agent_guidance("x", project_id=PROJECT)
    assert out.startswith("Nothing changed. You cannot see that project")
    assert cards == []


# ── A held chat drops the save ──────────────────────────────────────────────


async def test_the_tool_refuses_in_a_held_chat(gw, cards, monkeypatch) -> None:
    """Mutation: drop the held check in the tool -> a card shows -> red."""
    gate = gw({})

    async def held() -> bool:
        return True

    monkeypatch.setattr(gt, "_held", held)
    assert await gt.set_agent_guidance("x", whole_organization=True) == gt.HELD
    assert gate.calls == [] and cards == []


def test_a_held_chat_holds_the_save_off_and_keeps_the_read(monkeypatch) -> None:
    """The save is named for the ``settings`` pack in ``HELD_OFF_PACK_WRITES``,
    so a held build drops it. The read stays. Mutation: take the entry out of
    the table, or put the save on ``HELD_CARD_WRITE_TOOLS`` -> red."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "*")
    tools = SKILL_FAMILIES["settings"]["tools"]
    assert "set_agent_guidance" in tools and "agent_guidance" in tools
    assert "set_agent_guidance" not in eg.HELD_CARD_WRITE_TOOLS
    assert eg.is_held_off_pack_write(gt.set_agent_guidance, "settings") is True
    assert eg.is_held_off_pack_write(gt.agent_guidance, "settings") is False
    assert eg.is_held_chat_off(gt.agent_guidance) is False


async def test_a_held_build_of_the_settings_pack_drops_the_save(monkeypatch) -> None:
    """THE seam: the pack builder in a held chat. Mutation: skip
    ``is_held_off_pack_write`` in ``_pack_tools`` -> the save stays -> red."""
    from acb_common import get_settings
    from acb_skills import tool_packs as tp
    from acb_skills.tool_guard import tool_name
    from orchestrator import _tool_injection as ti

    from tests.unit._egress_mark_store import install_memory_mark_store
    from tests.unit.test_tool_packs_choice import _bound, _run_ctx, _tenant

    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "*")
    install_memory_mark_store(monkeypatch)
    with _tenant(), _bound(**_run_ctx()):
        assert await eg.mark_untrusted_answer()
    ctx = {**_run_ctx(), tp.PACK_RUN_KEY: "rk-sw31c"}
    with _tenant():
        build = await ti._pack_tools("settings", ctx, holds=())
    names = {tool_name(t) for t in build.tools}
    assert build.held is True
    assert "agent_guidance" in names
    assert "set_agent_guidance" not in names
    assert "set_agent_guidance" in build.dropped


def test_the_tools_are_in_no_projects_pack() -> None:
    """The cap of a measured turn keeps them out of the Projects packs. The
    brief keeps them out of projects-reminders too, so "remind me" fits."""
    for slug, family in SKILL_FAMILIES.items():
        if slug.startswith("projects"):
            assert not set(family["tools"]) & {"agent_guidance", "set_agent_guidance"}, slug


def test_the_settings_owner_builds_both_tools_for_the_pack() -> None:
    """The pack builder takes the tools from ``_agent_tools()``. Mutation: drop
    them from the owner -> the pack has no guidance tool -> red."""
    import importlib.util
    from pathlib import Path

    from acb_skills import tool_packs as tp
    from acb_skills.tool_guard import tool_name

    path = (Path(__file__).resolve().parents[2] / "apps" / "agents"
            / "agent-settings-keeper" / "agents.py")
    spec = importlib.util.spec_from_file_location("sw31c_settings_keeper", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = [tool_name(t) for t in tp.owner_tools("settings", module)]
    assert names[-2:] == ["agent_guidance", "set_agent_guidance"]


# ── The parity rows and the ceiling ─────────────────────────────────────────


def test_the_parity_rows_name_the_tools_and_the_ceiling_went_down() -> None:
    """Mutation: leave a row in DEBT, or raise the ceiling -> red."""
    assert cp.COVERED["GET /api/agent-guidance/history"] == "agent_guidance"
    assert cp.COVERED["POST /api/agent-guidance"] == "set_agent_guidance"
    assert not {k for k in cp.DEBT if k.startswith(("GET /api/agent-guidance",
                                                     "POST /api/agent-guidance"))}
    assert cp.DEBT_CEILING["settings"] == 8
    assert "packages/acb_skills/acb_skills/guidance_tools.py" in cp.TOOL_SOURCES
