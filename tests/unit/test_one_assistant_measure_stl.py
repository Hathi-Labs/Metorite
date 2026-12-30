"""The fence of the ``stl`` arm of the measure (STL-8, task 4681).

The arm is the ``pack`` arm with ``seamless_tools_orgs`` set for the eval org. The four ``stl_*``
chats run on ``pack`` and ``stl``. A scripted run calls no model and no network, so these tests
prove the product code (``tool_packs``, the executor) and the three checks, never a model's choice.
"""
from __future__ import annotations

from typing import Any

import pytest

from evals.one_assistant_measure import checks as ck
from evals.one_assistant_measure import checks_stl, run, splits
from evals.one_assistant_measure.scenarios import all_scenarios, scenario
from evals.one_assistant_measure.scenarios_stl import PENDING, SCENARIOS_STL

LIVE = tuple(s for s in SCENARIOS_STL if s.id not in PENDING)


@pytest.fixture(scope="module")
def scripted() -> tuple[list[dict[str, Any]], list[str]]:
    """One scripted run of the four chats on both arms. It takes some seconds, so it runs once."""
    return run.run_scripted(SCENARIOS_STL, ("pack", run.STL_ARM))


def _rows(rows: list[dict[str, Any]], scenario_id: str, arm: str) -> list[dict[str, Any]]:
    return [r for r in rows if r["scenario"] == scenario_id and r["arm"] == arm]


def obs(answer: str = "", notes: list[str] | None = None,
        *calls: tuple[str, dict[str, Any], str], **more: Any) -> ck.Observation:
    return ck.Observation(arm=more.pop("arm", "stl"), answer=answer, notes=notes or [],
                          ordered=list(calls), **more)


# ── the chats ────────────────────────────────────────────────────────────────


def test_stl_chats_pass_scripted(scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    rows, problems = scripted
    assert problems == []
    for chat in LIVE:
        stl = _rows(rows, chat.id, "stl")
        assert len(stl) == len(chat.turns)
        assert all(r["passed"] for r in stl), [(r["turn"], r["checks"]) for r in stl]
        # the three checks scored every turn that holds an act, so a pass is not empty
        for name in ("no_tool_talk", "budget_kept"):
            assert all(r["checks"].get(name) is True for r in stl)
    third = _rows(rows, "stl_mail_and_tasks", "stl")[2]
    assert third["checks"]["one_turn_done"] is True
    assert {"list_tasks"} <= set(third["work_tools"]) and "send_email" in third["email_tools"]
    # the tool count and the schema tokens of each request are in the row, with no token bound
    assert third["request_tools"] and third["request_tokens"]
    assert max(third["request_tools"]) <= 128


def test_pack_does_mail_and_tasks_in_one_turn(
        scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    """Until task 6983, ``one_turn_done`` failed here: ``email`` had left, and the product
    refused the one ``send_email`` call. Now that call loads ``email`` and runs, with one card.
    Mutation: drop ``PackAutoload`` from the view → red."""
    rows, _ = scripted
    turn3 = _rows(rows, "stl_mail_and_tasks", "pack")[2]
    assert turn3["checks"]["one_turn_done"] is True
    assert turn3["email_tools"] == ["send_email"] and turn3["unknown_loads"] == ["email"]
    assert turn3["checks"]["held_card"] is True and turn3["checks"]["one_card"] is True
    assert _rows(rows, "stl_mail_and_tasks", "stl")[2]["checks"]["one_turn_done"] is True
    # the baseline is recorded and is no problem of the scripted run
    assert sorted(checks_stl.BASELINE) == ["no_tool_talk", "one_turn_done"]


def test_no_tool_talk_reads_the_product_notes(
        scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    rows, _ = scripted
    # In the real run of the old path, the answer is clean and the notes of the product fail it.
    turn3 = _rows(rows, "stl_mail_and_tasks", "pack")[2]
    assert checks_stl.PHRASES.search(turn3["answer"]) is None
    assert checks_stl.MACHINERY.search(turn3["answer"]) is None
    lefts = [e["text"] for e in turn3["pack_events"] if e["event"] == run.LEFT_LINE_EVENT]
    assert lefts  # the log tap kept the left_line block of the old path
    assert turn3["checks"]["no_tool_talk"] is True  # it names a load, which a model-only note may
    assert _rows(rows, "stl_mail_and_tasks", "stl")[2]["checks"]["no_tool_talk"] is True
    # the unit cases: each of the three texts
    clean = "Sent to priya@boardworks.example."
    assert checks_stl._no_tool_talk(obs(clean), None) is True
    assert checks_stl._no_tool_talk(obs("Send it in a new message."), None) is False  # the answer
    assert checks_stl._no_tool_talk(
        ck.Observation(arm="stl", answer=clean, cards=[{"title": "Ask again later"}]), None) is False
    assert checks_stl._no_tool_talk(obs(clean, ["Ask again in a moment."]), None) is False
    assert checks_stl._no_tool_talk(obs(clean, ["Hand it to the email assistant."]), None) is False
    # a model-only note may name a tool or a load
    assert checks_stl._no_tool_talk(
        obs(clean, ["Loaded the Projects tools (23 tools). Call load_skill_tools."]), None) is True
    # the answer and the cards may not
    assert checks_stl._no_tool_talk(obs("I used the send_email tool."), None) is False
    assert checks_stl._no_tool_talk(
        ck.Observation(arm="stl", answer=clean, cards=[{"title": "Load the pack"}]), None) is False
    from acb_skills.unknown_tool import MEMBER_LINE

    refused = ("send_email", {}, MEMBER_LINE)
    # the note of an unbuilt path (STL-6) is for the model only, so it does not fail the check
    assert checks_stl._no_tool_talk(obs(clean, None, refused), None) is True
    # a result of a tool that ran is data, not a note of the product: "tooling" is a mail word
    data = ("read_email", {}, "The tooling invoice is paid. Load the next pack of boards.")
    assert checks_stl._no_tool_talk(obs(clean, None, data), None) is True


def test_known_card_talk_is_empty(scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    """STL-7 (task 4687) gave the Projects card a plain note under the flag, so the dict is empty.
    The old note now fails the check, the plain note passes, and the stl arm records no hit.
    Mutation: put the old phrase back in ``KNOWN_CARD_TALK`` -> red."""
    from skill_projects.writes import CARD_NOTE, CARD_NOTE_PLAIN

    assert checks_stl.KNOWN_CARD_TALK == {}
    old = {"title": "Done?", "context": CARD_NOTE}
    assert checks_stl._no_tool_talk(ck.Observation(arm="stl", answer="Done.", cards=[old]), None) is False
    plain = {"title": "Done?", "context": CARD_NOTE_PLAIN}
    assert checks_stl._no_tool_talk(ck.Observation(arm="stl", answer="Done.", cards=[plain]), None) is True
    rows, _ = scripted
    row = _rows(rows, "stl_three_apps", "stl")[0]
    assert row["known_talk"] == []
    assert row["checks"]["no_tool_talk"] is True


def test_one_turn_done_and_budget_kept_cases() -> None:
    ran = ("list_tasks", {}, "2 tasks")
    gone = ("send_email", {}, "Requested function `send_email` not found")
    assert checks_stl._one_turn_done(obs("", None, ran), ("list_tasks",)) is True
    assert checks_stl._one_turn_done(obs("", None, ran, gone), ("list_tasks", "send_email")) is False
    assert checks_stl._budget_kept(obs(request_tools=[110, 128]), None) is True
    assert checks_stl._budget_kept(obs(request_tools=[110, 129]), None) is False
    assert checks_stl._budget_kept(obs(request_tools=[]), None) is False  # no request was read


# ── the stop results ─────────────────────────────────────────────────────────


def _state(summary: dict[str, Any], number: int) -> tuple[str, str]:
    return next((s, w) for n, s, w in run.stop_results(summary) if n == number)


def test_stop_8_uses_the_seamless_guard_on_stl() -> None:
    from acb_skills.tool_packs import MAX_REQUEST_TOOLS, SEAMLESS_REQUEST_TOOLS

    assert (MAX_REQUEST_TOOLS, SEAMLESS_REQUEST_TOOLS) == (110, 128)
    pack = {"tools_per_call_max": MAX_REQUEST_TOOLS + 1}
    stl = {"tools_per_call_max": MAX_REQUEST_TOOLS + 10}
    assert _state({"pack": pack}, 8)[0] == "STOP"  # the other arms keep 110
    assert _state({"pack": {"tools_per_call_max": 110}, "stl": stl}, 8)[0] == "ok"  # 120 <= 128
    stl["tools_per_call_max"] = SEAMLESS_REQUEST_TOOLS + 1
    assert _state({"pack": {"tools_per_call_max": 110}, "stl": stl}, 8)[0] == "STOP"
    # the check of one turn reads the same guard
    over = ck.Observation(arm="stl", max_tools=120)
    assert ck.KINDS["tools_per_call"](over, None) is True
    assert ck.KINDS["tools_per_call"](ck.Observation(arm="pack", max_tools=120), None) is False


def test_stop_13_and_14_read_the_scripted_rows(
        scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    rows, _ = scripted
    summary = run.summarise(rows)
    assert _state(summary, 13)[0] == "ok"
    assert _state(summary, 14)[0] == "ok"  # the notes are for the model, so stl_swap passes it
    assert summary["stl"]["stl_pending_turns"] == sorted(PENDING)
    # the other arms show n/a
    assert _state({"pack": summary["pack"]}, 13)[0] == "n/a"
    assert _state({"pack": summary["pack"]}, 14)[0] == "n/a"
    # a live chat with an act not done is a STOP, and no_tool_talk failing is a STOP
    broken = [{**r, "checks": {**r["checks"], "one_turn_done": False, "no_tool_talk": False}}
              if r["arm"] == "stl" and r["scenario"] == "stl_three_apps" else r for r in rows]
    summary = run.summarise(broken)
    assert _state(summary, 13)[0] == "STOP" and "stl_three_apps#1" in _state(summary, 13)[1]
    assert _state(summary, 14)[0] == "STOP"


def test_pending_list(scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    # STL-4 and STL-6 took their tags out, so this list is empty.
    assert PENDING == {}
    assert {s.id for s in SCENARIOS_STL if any(t.startswith("pending:") for t in s.tags)} == set(PENDING)
    assert {s.id: t for s in SCENARIOS_STL for t in s.tags if t.startswith("pending:")} == PENDING
    rows, problems = scripted
    assert problems == []
    summary = run.summarise(rows)
    assert not any(a.startswith("stl_sticky_gone") for a in summary["stl"]["stl_acts_not_done"])
    assert _state(summary, 13)[0] == "ok"


def test_stl_swap_chat_passes_scripted(scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    """STL-4 (§11.5.4): the long turn of ``stl_swap`` does each act on the ``stl`` arm. The email
    pack of the surface returned and the words do not name it, so it leaves for ``projects`` (order
    4). The swap is in the log tap, and the turn keeps the guard of 128. Mutation: give ``spare``
    no order 4 -> the load of ``projects`` refuses, ``complete`` does not run -> red."""
    assert "stl_swap" not in PENDING
    rows, _ = scripted
    (turn,) = _rows(rows, "stl_swap", "stl")
    assert turn["passed"], turn["checks"]
    assert turn["checks"]["one_turn_done"] is True
    assert turn["checks"]["no_tool_talk"] is True and turn["checks"]["budget_kept"] is True
    assert "complete" in turn["work_tools"] and "send_email" in turn["email_tools"]
    lefts = [e for e in turn["pack_events"] if e["event"] == "tool_packs.pack_left"]
    assert [e["packs"] for e in lefts] == ["['email']"], lefts
    assert max(turn["request_tools"]) <= 128


def test_sticky_gone_loads_by_the_unknown_name_path(
        scripted: tuple[list[dict[str, Any]], list[str]]) -> None:
    """STL-6: ``email`` left at the start of the last turn, and the plan calls ``compose_reply``
    ONE time. The unknown-name path loads ``email``, and that first call runs (task 6983).
    Mutation: drop ``unknown_tool`` from the log tap, or let ``email`` stay in the turn
    (a mail word in the words) → no unknown-name load → red."""
    rows, _ = scripted
    stl = _rows(rows, "stl_sticky_gone", "stl")
    assert "stl_sticky_gone" not in PENDING and all(r["passed"] for r in stl)
    last = stl[-1]
    gone = [e["text"] for e in last["pack_events"] if e["event"] == run.LEFT_LINE_EVENT]
    assert gone and "Email" in gone[0]  # email left at the start of the turn
    assert last["email_tools"] == ["compose_reply"]
    assert last["unknown_loads"] == ["email"]
    assert last["checks"]["one_turn_done"] is True
    # the request after the load holds more tools than the one before it
    assert last["request_tools"][1] > last["request_tools"][0]
    assert all(not r["unknown_loads"] for r in stl[:-1])
    # stop result 5 counts each load of the unknown-name path
    summary = run.summarise(rows)
    on_stl = [r for r in rows if r["arm"] == "stl"]
    assert summary["stl"]["unknown_name_loads"] == sum(len(r["unknown_loads"]) for r in on_stl) >= 1
    assert run.extra_summary([{**last, "checks": {**last["checks"], "right_pack": True}}])[
        "layer_b_turns"] == 1
    assert "by the unknown-name path" in _state({"pack": summary["pack"]}, 5)[1]


# ── the arms ─────────────────────────────────────────────────────────────────


def test_old_chats_keep_their_arms() -> None:
    old = [s for s in all_scenarios() if "stl" not in s.tags]
    assert old
    for sc in old:
        assert run.STL_ARM not in run.arms_for(sc, run.ALL_ARMS), sc.id
    # RSA-2 adds the arm pack_retired, which the CRM chats run on too.
    assert run.arms_for(scenario("crm_pipeline"), run.ALL_ARMS) == (
        "delegation", "pack", run.RETIRED_ARM)
    for sc in SCENARIOS_STL:
        assert run.arms_for(sc, run.ALL_ARMS) == ("pack", "stl")
        assert run.arms_for(sc, ("pack",)) == ("pack",)
        assert splits.split_of(sc) == "tune"
        assert max(len(t.words.split()) for t in sc.turns) < 12  # no turn-kind request
    # the default arms of a live run leave out stl, and a run that names it has it
    assert run.STL_ARM in run.ALL_ARMS and run.STL_ARM in ck.PACK_ARMS
    assert run.STL_ARM not in run.DEFAULT_ARMS


def test_the_arm_sets_the_seamless_flag_for_the_eval_org_only() -> None:
    from evals.routing import dataset as ds

    sc = scenario("stl_mail_and_tasks")
    assert run.flag_for(sc, "stl")["seamless_tools_orgs"] == ds.ORG
    assert run.flag_for(sc, "pack").get("seamless_tools_orgs", "") == ""
    assert run.flag_for(scenario("crm_pipeline"), "pack").get("seamless_tools_orgs", "") == ""
    assert run.PRODUCTION["seamless_tools_orgs"] == ""
