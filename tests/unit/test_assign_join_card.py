"""WS-64 PJM-4: the card of an assign names who joins the project (hermetic).

Code: ``skill_projects.writes._join_rows`` and its callers (create, assign, the
bulk card and the batch card). The server decides (``authority.assign_scope``),
and its R8 suite is ``test_project_assign_adds_r8.py``.

Mutations (R7): drop the ``may_add`` test in ``_join_rows``; drop its call in
``assign``, in ``create_task``, in ``bulk_update`` or in ``create_tasks``.
"""
from __future__ import annotations

import copy
import json
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

import skill_projects
from skill_projects import forms, guarded, writes

from tests.unit._projects_agent_fakes import approve, fake_gateway
from tests.unit.test_projects_agent_writes import UUID, responder

NEW = "new@y.test"
#: The server's words. The tool quotes them, and it writes no reason itself.
SAID = "The server says why."


def _server(may_add: bool | None) -> Any:
    def answer(call: dict) -> Any:
        if call["path"].endswith("/audience"):
            asked = str(call["params"]["people"]).split(",")
            return {} if may_add is None else {
                "joins": asked, "may_add": may_add, "refused": "" if may_add else SAID}
        # A copy: `assign` writes the new set into the task that it read.
        return copy.deepcopy(responder(call))
    return answer


async def _batch(monkeypatch) -> tuple[Any, list[str]]:
    cards: list[str] = []

    async def ticks_all(*_a: Any, **kw: Any) -> frozenset[str]:
        cards.append(str(kw["context"]))
        return frozenset(r["id"] for r in kw["rows"])
    monkeypatch.setattr(forms, "_confirm", ticks_all)
    out = await skill_projects.create_tasks(
        UUID, json.dumps([{"title": "One", "assignees": NEW}]))
    return out, cards


DOORS = {
    "create": lambda: skill_projects.create_task(UUID, "Survey", assignees=NEW),
    "assign": lambda: skill_projects.assign(UUID, NEW),
    "bulk": lambda: skill_projects.bulk_update(UUID, assignees_add=NEW),
}


@pytest.mark.parametrize("door", sorted(DOORS))
async def test_the_card_names_who_joins(monkeypatch, door) -> None:
    asked = approve(monkeypatch)
    fake_gateway(monkeypatch, _server(True))
    await DOORS[door]()
    assert f"joins the project: «{NEW}»" in str(asked[-1])


@pytest.mark.parametrize("door", sorted(DOORS))
async def test_a_plain_member_is_refused_before_the_card(monkeypatch, door) -> None:
    asked = approve(monkeypatch)
    calls = fake_gateway(monkeypatch, _server(False))
    out = await DOORS[door]()
    assert SAID in out and NEW in out
    assert asked == [] and all(c["method"] == "GET" for c in calls)


@pytest.mark.parametrize("door", sorted(DOORS))
async def test_no_row_when_nobody_joins(monkeypatch, door) -> None:
    asked = approve(monkeypatch)
    fake_gateway(monkeypatch, _server(None))
    await DOORS[door]()
    assert asked and "joins the project" not in str(asked[-1])


async def test_the_batch_card(monkeypatch) -> None:
    fake_gateway(monkeypatch, _server(True))
    _, cards = await _batch(monkeypatch)
    assert f"joins the project: «{NEW}»" in cards[-1]
    fake_gateway(monkeypatch, _server(False))
    out, more = await _batch(monkeypatch)
    assert more == [] and SAID in out


async def test_an_agent_and_a_name_are_not_asked_about(monkeypatch) -> None:
    calls = fake_gateway(monkeypatch, _server(True))
    assert await writes._join_rows(UUID, ["agent:x", "Bob"]) == {}
    assert calls == []


@pytest.mark.parametrize("door", ["assign", "bulk"])
async def test_a_project_that_the_member_does_not_see(monkeypatch, door) -> None:
    """They hold the task and not the project. The write decides, as before."""
    def server(call: dict) -> Any:
        if call["path"].endswith("/audience"):
            raise writes.GatewayRefusal("no", status=404)
        return copy.deepcopy(responder(call))
    asked = approve(monkeypatch)
    calls = fake_gateway(monkeypatch, server)
    await DOORS[door]()
    assert asked and "joins the project" not in str(asked[-1])
    assert any(c["method"] != "GET" for c in calls)


async def test_a_bulk_card_names_the_project_that_refuses(monkeypatch) -> None:
    """One project of two refuses, so the card shows and the rest can go."""
    async def rows(home: str, who: list[str]) -> dict[str, str]:
        if home == "closed":
            raise writes.AssignRefused(SAID)
        return {writes.JOINS_KEY: ",".join(who)} if who else {}
    monkeypatch.setattr(guarded, "_join_rows", rows)
    both = [{"project_id": "closed"}, {"project_id": "mine"}]
    got = await guarded._bulk_joins(both, [NEW])
    assert got == {writes.JOINS_KEY: NEW, "will fail": f"1 project: {SAID}"}
    with pytest.raises(writes.AssignRefused, match="Nothing was changed"):
        await guarded._bulk_joins(both[:1], [NEW])
    # A holder of the task is not new on it.
    assert await guarded._bulk_joins(
        [{"project_id": "mine", "assignees": [NEW.upper()]}], [NEW]) == {}


MY_DOORS = {
    "organize": lambda core: core.my_tasks_organize(
        UUID, "delegate", project_id=UUID, assignee_name="N", assignee_email=NEW),
    # An address in the name is an address for the server too.
    "organize by the name": lambda core: core.my_tasks_organize(
        UUID, "delegate", project_id=UUID, assignee_name=NEW),
    # Each kind that hands over (`personal._is_delegated`).
    "organize next": lambda core: core.my_tasks_organize(
        UUID, "next", project_id=UUID, assignee_name="N", assignee_email=NEW),
    "organize calendar": lambda core: core.my_tasks_organize(
        UUID, "calendar", project_id=UUID, assignee_name="N", assignee_email=NEW),
    "delegate": lambda core: core.my_tasks_delegate(UUID, "N", assignee_email=NEW),
    "delegate and move": lambda core: core.my_tasks_delegate(
        UUID, "N", assignee_email=NEW, project_id=UUID, next_action="do"),
}


@pytest.mark.parametrize("door", sorted(MY_DOORS))
async def test_my_tasks_asks_before_a_person_joins(monkeypatch, door) -> None:
    """D-OP-9: a write of access has a card. The receipt says who joined."""
    core = pytest.importorskip("skill_my_tasks.core")
    writes_seen: list[str] = []
    cards: list[str] = []
    state: dict[str, Any] = {"view": {"joins": [NEW], "may_add": True}, "answer": ""}

    async def request(method: str, path: str, **_kw: Any) -> Any:
        if path.endswith("/audience"):
            return state["view"]
        if method == "GET":
            if path.startswith("/projects/my/tasks/") and not writes_seen:
                raise core._GatewayError("not mine yet", 404)
            return {"id": UUID, "title": "Fix it", "name": "Villa", "project_id": UUID,
                    "rows": []}
        writes_seen.append(path)
        return {"id": UUID, "title": "T", "project_id": UUID,
                "members_added": [{"subject": NEW}]}

    async def card(_title: str, detail: str, context: str = "") -> str:
        cards.append(detail)
        return state["answer"]
    monkeypatch.setattr(core, "_request", request)
    monkeypatch.setattr(core, "_card", card)
    out = await MY_DOORS[door](core)
    assert NEW in out and writes_seen
    assert all(w in cards[0] for w in (NEW, "«Villa»", "«Fix it»"))
    # Denied, or not allowed: nothing is written.
    writes_seen.clear()
    state["answer"] = "denied"
    assert await MY_DOORS[door](core) == "denied"
    cards.clear()
    state["view"] = {"joins": [NEW], "may_add": False, "refused": SAID}
    assert SAID in await MY_DOORS[door](core)
    assert not cards and not writes_seen
    # Nobody joins: no card, as before.
    state["view"] = {}
    await MY_DOORS[door](core)
    assert not cards and writes_seen


async def test_the_plan_card(monkeypatch) -> None:
    from tests.unit._projects_agent_fakes import form_stub
    from tests.unit.test_projects_agent_writes import _plan_gateway, _plan_submit
    rows = [{"key": f"t{n}", "title": t, "owner": NEW, "effort_mins": 60, "due": "2026-10-1" + n}
            for n, t in (("1", "Order the steel"), ("2", "Weld the frame"), ("3", "Paint it"))]
    plan, joins = _plan_gateway(), _server(True)
    form_stub(monkeypatch, _plan_submit(rows))
    asked = approve(monkeypatch)
    fake_gateway(monkeypatch, lambda c: joins(c) if c["path"].endswith("/audience") else plan(c))
    await skill_projects.propose_plan("Frame", json.dumps(rows), parent_project_id=UUID)
    assert f"joins the project: «{NEW}»" in asked[0]["context"]
