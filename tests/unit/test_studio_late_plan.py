"""A late "Build it" still counts (task 6012, HIGH).

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, "A late Build it", and ``chat_run_continuity.md``
§4.12. Code: ``studio_tools.studio_plan`` and ``_build_card``, and ``late_approve.act_of``, the ONE test of
a card that may take a late yes. The seam itself (the park, the late answer and the one use) runs on a real
database in ``test_studio_late_plan_r8.py``. Here a stand-in of the card gate asks the real ``act_of``.

The owner met this on 2026-12-10: the plan card parked after ten minutes, the member pressed "Build it" an
hour later, and Mira drew the same card again.

R7, each with the mutation that turns it red:

* ``test_a_late_yes_counts`` - drop ``BUILD_TOOLS`` from ``late_approve.act_of``.
* ``test_a_plan_card_that_publishes_takes_no_late_yes`` and ``test_a_held_chat_takes_no_late_yes`` - bind
  the facts with no test of *first*, or of *held*.
* ``test_another_plan_shows_a_card_that_says_what_changed``, ``test_a_draft_that_moved_shows_the_draft`` and
  ``test_a_newer_plan_card_takes_the_place_of_an_older_one`` - drop the hash of the plan or of the draft, or
  the id of the last card, from the facts.
* ``test_a_late_not_now_closes_the_plan`` - drop the closed test of ``_build_card``.
"""

from __future__ import annotations

import copy
import json
import types
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.assistant_profile import member_typed
from acb_skills import ask_tools, late_approve, stored_call
from acb_skills import studio_plan_card as plan_card
from acb_skills import studio_tools as st
from acb_skills.whatsapp_acts import take_card_facts

from tests.unit.test_studio_package_tools import (  # noqa: F401 - the fixtures
    MEMBER,
    ORG,
    _internal_token_env,
    _visit,
    mark,
    redis,
    who,
)
from tests.unit.test_studio_publish_card import (  # noqa: F401 - the fixtures
    SCREEN,
    PublishGateway,
    _app,
    _msg,
    code_first,
    gw,
)

GAP = [{"need": "scan a code", "source": "custom", "kind": "screen", "gap": "No block scans a code."}]


class Parked(BaseException):
    """The run ended while its card waited, as the park ends it. So no line after the card runs."""


class Gate:
    """A stand-in of ``request_confirmation`` with the real test of a late yes (``late_approve.act_of``).

    ``answer`` is the answer of a card that shows, or :class:`Parked`. ``yes`` is an act that the member
    approved late. A card with an equal act takes it once, and does not show."""

    def __init__(self) -> None:
        self.answer: Any = True
        self.open = True
        self.shown: list[dict[str, Any]] = []
        self.acts: list[late_approve.Act | None] = []
        self.yes: late_approve.Act | None = None
        self.tool: Any = st.studio_plan

    async def __call__(self, title: str, detail: str = "", context: str = "", **kw: Any) -> Any:
        ask_tools._LATE_YES.set(False)
        body = str(context)[:4000]
        keys = ask_tools.act_keys("acb_skills.studio_tools", "studio_plan", {"package_id": "p"})
        act = late_approve.act_of(ask_tools.PlainCard(
            title, detail, body, take_card_facts(), keys, self.tool, len(body) < len(str(context))), "orchestrator")
        if self.yes is not None and act is not None and act == self.yes:
            self.yes = None
            ask_tools._LATE_YES.set(True)
            return True
        self.acts.append(act)
        self.shown.append({"title": title, "detail": detail, "context": context, **kw})
        if self.answer is Parked:
            raise Parked
        return self.answer


@pytest.fixture
def card(monkeypatch):
    gate = Gate()
    monkeypatch.setattr(ask_tools, "request_confirmation", gate)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: gate.open)
    return gate


async def _park(card: Gate, manifest: dict[str, Any], pid: str = "") -> late_approve.Act | None:
    """A plan whose card parks. The act that a late yes to it would cover, or None."""
    before, card.answer = card.answer, Parked
    try:
        with pytest.raises(Parked):
            await st.studio_plan(copy.deepcopy(manifest), GAP, pid)
    finally:
        card.answer = before
    return card.acts[-1]


async def _late(card: Gate, act: late_approve.Act | None, manifest: dict[str, Any], pid: str = "") -> dict[str, Any]:
    """The late yes to *act*: the seam calls the tool once more with the arguments of its card."""
    assert act is not None, "the card takes a late yes"
    card.yes = act
    with stored_call.resuming({"tool": "studio_plan"}):
        return await st.studio_plan(copy.deepcopy(manifest), GAP, pid)


def _notes(shown: dict[str, Any]) -> list[str]:
    return shown["plan"]["notes"]


# ── 1. The yes counts ──────────────────────────────────────────────────────


async def test_a_late_yes_counts(gw, card, redis) -> None:  # noqa: F811
    """The owner's sequence: plan, park, "Build it" an hour later, then the file saves with no card."""
    m = _visit()
    pid = _app(gw, m, files={})
    act = await _park(card, m, pid)
    out = await _late(card, act, m, pid)
    assert out["ok"] and out["decision"] == "approved", out
    assert len(card.shown) == 1, "the member saw ONE card"
    assert out["note"].startswith(st._PLAN_LATE_YES) and "context" not in out and out["package_id"] == pid
    found = await st._approved_plan(m)
    assert found is not None and found.first is True and found.hash == st.manifest_hash(m) and found.pid == pid
    read = await st.studio_files(pid)
    saved = await st.studio_file_save(pid, read["based_on"], [
        {"path": "screens/visits/index.tsx", "op": "write", "text": SCREEN}])
    assert saved["ok"], saved
    again = await st.studio_plan(copy.deepcopy(m), GAP, pid)
    assert again["ok"] and "decision" not in again and len(card.shown) == 1, "no second plan card"
    # The yes is for the build alone. The publish shows its own card.
    card.answer = False
    out = await st.studio_publish(pid)
    assert out["decision"] == "stopped" and len(card.shown) == 2 and gw.posts() == [], out


async def test_a_late_yes_counts_with_no_package(gw, card, redis) -> None:  # noqa: F811
    m = _visit()
    act = await _park(card, m)
    out = await _late(card, act, m)
    assert out["decision"] == "approved" and len(card.shown) == 1, out


async def test_a_long_plan_takes_a_late_yes_too(gw, card, redis) -> None:  # noqa: F811
    """The text of a big plan is cut at 4,000 characters. The facts name the whole plan, so the yes covers it."""
    m = _visit()
    pieces = [{"need": f"need number {n} " + "x" * 150, "source": "custom", "kind": "screen",
               "gap": f"gap {n} " + "y" * 200} for n in range(20)]
    card.answer = Parked
    with pytest.raises(Parked):
        await st.studio_plan(m, pieces)
    assert len(card.shown[0]["context"]) > 4000, "non-vacuity"
    act = card.acts[-1]
    card.answer, card.yes = True, act
    with stored_call.resuming({}):
        out = await st.studio_plan(m, pieces)
    assert act is not None and out["decision"] == "approved" and len(card.shown) == 1


async def test_a_plan_that_the_member_approved_is_forgotten(gw, card, redis) -> None:  # noqa: F811
    """After an approval, the same plan gets a new card id. So a stale twin of the old card takes no yes."""
    m = _visit()
    act = await _park(card, m)
    assert (await _late(card, act, m))["decision"] == "approved"
    redis.data.clear()  # the two hours of the approval are over
    again = await _park(card, m)
    assert again is not None and act is not None and again.digest != act.digest


# ── 2. What moved shows a new card ─────────────────────────────────────────


async def test_another_plan_shows_a_card_that_says_what_changed(gw, card, redis) -> None:  # noqa: F811
    m = _visit()
    pid = _app(gw, m, files={})
    act = await _park(card, m, pid)
    other = copy.deepcopy(m)
    other["objects"][0]["fields"].append({"key": "crew", "type": "text", "label": "Crew"})
    out = await _late(card, act, other, pid)
    assert out["decision"] == "approved" and len(card.shown) == 2, out
    assert _notes(card.shown[1]) == ["Changed since the last card:", "Visit: new field Crew"]
    assert "Changed since the last card:\n- «Visit: new field Crew»" in card.shown[1]["context"]
    assert _notes(card.shown[0]) == [] and "Changed since" not in card.shown[0]["context"]


async def test_a_draft_that_moved_shows_the_draft(gw, card, redis) -> None:  # noqa: F811
    """The member, or another chat, changed the draft after the card. The card shows the draft as it is now,
    and says what changed. A late yes to THAT card counts."""
    m = _visit()
    pid = _app(gw, m, files={})
    act = await _park(card, m, pid)
    now = copy.deepcopy(m)
    now["objects"][0]["fields"].append({"key": "crew", "type": "text", "label": "Crew"})
    gw.packages[pid]["manifest"] = now
    card.answer = Parked
    with pytest.raises(Parked):
        await _late(card, act, m, pid)
    assert len(card.shown) == 2 and _notes(card.shown[1]) == ["Changed since the last card:", "Visit: new field Crew"]
    card.answer = True
    out = await _late(card, card.acts[-1], m, pid)
    assert out["decision"] == "approved" and len(card.shown) == 2, out
    assert out["manifest"]["objects"][0]["fields"][-1]["key"] == "crew" and st._PLAN_DRAFT_MOVED in out["note"]
    found = await st._approved_plan(now)
    assert found is not None and found.hash == st.manifest_hash(now), "the yes is for the draft of that card"


async def test_a_draft_that_became_the_plan_did_not_move(gw, card, redis) -> None:  # noqa: F811
    """Mira planned before her save. The save then wrote that very plan, so nothing moved."""
    m = _visit()
    old = {**copy.deepcopy(m), "purpose": "An older purpose."}
    pid = _app(gw, old, files={})
    act = await _park(card, m, pid)
    gw.packages[pid]["manifest"] = copy.deepcopy(m)
    out = await _late(card, act, m, pid)
    assert out["decision"] == "approved" and len(card.shown) == 1, out


async def test_a_newer_plan_card_takes_the_place_of_an_older_one(gw, card, redis) -> None:  # noqa: F811
    m = _visit()
    act = await _park(card, m)
    other = {**copy.deepcopy(m), "purpose": "Another purpose."}
    newer = await _park(card, other)
    out = await _late(card, act, m)
    assert len(card.shown) == 3 and out["decision"] == "approved", "the older card takes no late yes"
    assert newer is not None and act is not None and newer.digest != act.digest


async def test_an_unchanged_card_keeps_its_text(gw, card, redis) -> None:  # noqa: F811
    """The second card says what changed since the first. A late yes to the second finds the same words."""
    m = _visit()
    await _park(card, m)
    other = {**copy.deepcopy(m), "purpose": "Another purpose."}
    act = await _park(card, other)
    assert _notes(card.shown[1])[0] == "Changed since the last card:"
    out = await _late(card, act, other)
    assert out["decision"] == "approved" and len(card.shown) == 2, out


def test_a_long_change_counts_the_rest() -> None:
    last = st._LastCard("x", "a", "a", "", st.studio_publish_card.parts_of({"name": "x"}, {}))
    doc = {"name": "x", "pages": [{"id": f"p{n}", "title": f"Page {n}"} for n in range(20)]}
    lines = st._since_last(last, "b", "", doc)
    assert len(lines) == st.MAX_SINCE_LINES + 1 and lines[-1] == "and 14 more"
    # The client draws at most 10 notes (``planCard.ts``). Two notes of the check can come first.
    assert len(plan_card.plan_card_data(doc, since=lines, first=True)["notes"]) <= 8
    assert st._since_last(last, "a", "", doc) == ()
    big = st._LastCard("x", "a", "a", "", {f"part{n}": "0" * 16 for n in range(5_000)})
    kept = st._last_card_of(big.value())
    assert kept is not None and kept.parts == {} and st._since_last(kept, "b", "", doc) == (st._PLAN_CHANGED,)


# ── 3. The cards that take no late yes ─────────────────────────────────────


async def test_a_plan_card_that_publishes_takes_no_late_yes(gw, card, redis, monkeypatch) -> None:  # noqa: F811
    """Off the flag, Approve of the plan opens a publish. Such a card shows again, and its record is as before."""
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    m = _visit()
    pid = (await st.studio_save(m))["package_id"]
    assert await _park(card, m, pid) is None
    out = await st.studio_plan(m, GAP, pid)
    assert out["decision"] == "approved" and len(card.shown) == 2 and "context" in out
    assert not [k for k in redis.data if st.LAST_CARD_NAMESPACE in k], "off the flag, no card is kept"


async def test_an_org_that_left_the_flag_gets_no_late_yes_and_no_publish(gw, card, redis, monkeypatch) -> None:  # noqa: F811
    m = _visit()
    pid = (await st.studio_save(m))["package_id"]
    act = await _park(card, m, pid)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    card.answer = False
    out = await _late(card, act, m, pid)
    assert out["decision"] == "stopped" and len(card.shown) == 2, "the card of before shows"
    assert await st._approved_plan(m) is None
    out = await st.studio_publish(pid)
    assert out["ok"] is False and gw.posts() == [], out


async def test_a_late_yes_publishes_nothing_off_the_flag(gw, card, redis, monkeypatch) -> None:  # noqa: F811
    """The yes counted on the flag. Then the org left it. The record starts a build, so it opens no publish."""
    m = _visit()
    pid = (await st.studio_save(m))["package_id"]
    assert (await _late(card, await _park(card, m, pid), m, pid))["decision"] == "approved"
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PLAN_BUILDS_ONLY and gw.posts() == [], out


@pytest.mark.parametrize("when", ["at the card", "before the yes"])
async def test_a_held_chat_takes_no_late_yes(gw, card, redis, mark, when) -> None:  # noqa: F811
    """A chat that read outside mail shows the plan card again, as today."""
    m = _visit()
    mark.held = when == "at the card"
    act = await _park(card, m)
    if when == "at the card":
        assert act is None
        return
    mark.held = True
    out = await _late(card, act, m)
    assert out["decision"] == "approved" and len(card.shown) == 2, out


@pytest.mark.parametrize("op", ["get", "set"])
async def test_a_fault_of_the_store_binds_no_late_yes(gw, card, redis, op) -> None:  # noqa: F811
    redis.fault = {op}
    assert await _park(card, _visit()) is None


async def test_a_draft_that_cannot_be_read_binds_no_late_yes(gw, card, redis, monkeypatch) -> None:  # noqa: F811
    m = _visit()
    pid = _app(gw, m, files={})
    real, calls = st._pkg_get, []

    async def once(path: str) -> Any:
        calls.append(path)
        if len(calls) > 2:  # the read of `_build_card`, after the two of the plan
            raise st._Refused("no")
        return await real(path)

    monkeypatch.setattr(st, "_pkg_get", once)
    assert await _park(card, m, pid) is None and len(calls) == 3


def _card(facts: dict[str, Any] | None, tool: Any = st.studio_plan, cut: bool = False) -> ask_tools.PlainCard:
    keys = ask_tools.act_keys("acb_skills.studio_tools", "studio_plan", {"package_id": "p"})
    return ask_tools.PlainCard("Build x?", "", "text", facts, keys, tool, cut)


def test_only_the_bound_card_of_the_real_tool_takes_a_late_yes() -> None:
    fact = {late_approve.BUILD_FACT: True}
    assert late_approve.act_of(_card(fact), "orchestrator") is not None
    assert late_approve.act_of(_card(fact, cut=True), "orchestrator") is not None, "the facts name the whole plan"
    for facts in (None, {}, {late_approve.BUILD_FACT: False}, {late_approve.BUILD_FACT: "yes"}, {"plan": "x"}):
        assert late_approve.act_of(_card(facts), "orchestrator") is None, facts

    async def studio_plan(manifest=None, pieces=None, package_id="", audience=None): ...
    studio_plan.__module__ = "acb_skills.other"
    assert late_approve.act_of(_card(fact, tool=studio_plan), "orchestrator") is None, "a borrowed name"

    async def wide(manifest=None, pieces=None, package_id="", audience=None, publish=False): ...
    wide.__name__, wide.__module__ = "studio_plan", "acb_skills.studio_tools"
    assert late_approve.act_of(_card(fact, tool=wide), "orchestrator") is None, "a new parameter needs a person"
    # The fact of another tool opens nothing.
    assert late_approve.act_of(_card(fact, tool=st.studio_publish), "orchestrator") is None
    assert not late_approve.may_take_late_yes(st.studio_publish) and not late_approve.may_take_late_yes(None)


def test_the_two_doors_of_the_seam_take_the_plan_and_no_publish() -> None:
    """The gateway's claim and the executor's call ask the same list. Mutation: read
    ``HELD_CARD_WRITE_TOOLS`` in one of them -> red."""
    pytest.importorskip("agent_framework", reason="MAF not installed")
    from gateway.routes.agent import _stored_call_resumes
    from orchestrator.executor import _resume_refusal

    stored = {"v": 1, "kind": "confirmation", "tool": "studio_plan", "module": "acb_skills.studio_tools",
              "agent": "orchestrator", "arguments": {"manifest": {}}}
    assert _stored_call_resumes(stored, {"agent_name": "orchestrator"}) is True
    assert _stored_call_resumes({**stored, "tool": "studio_publish"}, {"agent_name": "orchestrator"}) is False
    tool = types.SimpleNamespace(func=st.studio_plan, name="studio_plan")
    assert _resume_refusal(tool, "orchestrator", stored) is None
    publish = types.SimpleNamespace(func=st.studio_publish, name="studio_publish")
    assert _resume_refusal(publish, "orchestrator", {**stored, "tool": "studio_publish"}) == "not_card_write"


# ── 4. A late "Not now" ────────────────────────────────────────────────────


def _stored(manifest: dict[str, Any], tool: str = "studio_plan") -> dict[str, Any]:
    return {"tool": tool, "arguments": {"manifest": manifest, "package_id": ""}}


async def test_a_late_not_now_closes_the_plan(gw, card, redis) -> None:  # noqa: F811
    """The plan of that app ends. Mira shows it again only in a run that holds words of the member."""
    m, other = _visit(), _visit("other")
    await st._record_plan(m, first=True)
    await st._record_plan(other, first=True)
    assert await st.close_late_plan(ORG, MEMBER, _stored(m)) is True
    assert await st._approved_plan(m) is None, "its approval is gone"
    assert await st._approved_plan(other) is not None, "the plan of another app stays"
    out = await st.studio_plan(m, GAP)
    assert out["ok"] is False and _msg(out) == st._PLAN_CLOSED and out["decision"] == "stopped" and card.shown == []
    # The member asks for it. The card shows, and a late yes to that card counts in a run with no words.
    with member_typed("Yes, build the visits app", sent="Yes, build the visits app"):
        act = await _park(card, m)
    out = await _late(card, act, m)
    assert out["decision"] == "approved" and len(card.shown) == 1, out


async def test_a_late_not_now_of_another_card_or_member_closes_nothing(gw, card, redis) -> None:  # noqa: F811
    m = _visit()
    for stored in (None, {}, _stored(m, "studio_save"), _stored([]), {"tool": "studio_plan"}):
        assert await st.close_late_plan(ORG, MEMBER, stored) is False, stored
    assert await st.close_late_plan(ORG, "", _stored(m)) is False
    assert await st.close_late_plan(ORG, "ben@acme.test", _stored(m)) is True
    assert (await st.studio_plan(m, GAP))["decision"] == "approved", "the plan of this member stays open"


async def test_a_close_that_fails_never_raises(gw, redis) -> None:  # noqa: F811
    redis.fault = {"set"}
    assert await st.close_late_plan(ORG, MEMBER, _stored(_visit())) is False


@pytest.mark.parametrize("raw", ["", "x", "[]", "{}", json.dumps({"id": 1, "asked": "", "plan": "", "draft": "",
                                                                 "parts": {}, "since": []}),
                                 json.dumps({"id": "", "asked": "", "plan": "", "draft": "", "parts": {"a": 1},
                                             "since": []})])
def test_a_card_that_cannot_be_read_is_none(raw: str) -> None:
    assert st._last_card_of(raw) is None
