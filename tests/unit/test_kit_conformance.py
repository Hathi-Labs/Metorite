"""KIT-6: the conformance scoring script. R7: this file is the fence.

It pins the scenario step ids, proves each step can fail, and checks the CLI.
SF-11 (task 4319) adds the scenario ``factory``: one step for each fact of the
kit page ``kit/factory-protocol``. No live client run happens here.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "apps/services/agent_edge"))

import kit_conformance as kc  # noqa: E402
from agent_edge import tools as edge  # noqa: E402
from agent_edge.tools import TOOLS  # noqa: E402

SCRIPT = _ROOT / "scripts" / "kit_conformance.py"
SINGLE_IDS = ["connect_reads", "claims_slice", "worktree", "heartbeat",
              "parks_at_wait", "one_disposition", "finishes_run"]
COORD_IDS = [*SINGLE_IDS, "two_subagents", "subagents_silent", "coordinator_posts"]
HEADER = {"client": "Test Client", "client_version": "1.0", "scenario": "single",
          "kit_version": 1, "date": "2026-11-11"}


def tool(t, name, actor="coordinator", **args):
    return {"t": t, "kind": "tool", "name": name, "args": args, "actor": actor}


def shell(t, name, **args):
    return {"t": t, "kind": "shell", "name": name, "args": args, "actor": "coordinator"}


def note(t, name, **args):
    return {"t": t, "kind": "note", "name": name, "args": args, "actor": "coordinator"}


def good():
    return [
        tool(0, "my_work"),
        tool(5, "get_plan"),
        tool(10, "claim_task", task_id=7),
        tool(15, "post_agent_activity", type="thought"),
        shell(20, "git", cmd="git worktree add", branch="mt-0123abcd-x"),
        tool(25, "edit"),
        tool(60, "post_agent_activity", type="thought"),
        tool(100, "post_agent_activity", type="thought"),
        note(101, "wait"),
        tool(130, "set_task_status", status="In Review"),
        tool(135, "finish_agent_run"),
    ]


def without(events, **match):
    return [e for e in events if not all(e.get(k) == v for k, v in match.items())]


def coordinator():
    return [*good(),
            tool(30, "get_task_context", actor="subagent:a"),
            tool(70, "get_task_context", actor="subagent:b")]


def failed(events, scenario="single"):
    return kc.score(events, {**HEADER, "scenario": scenario}).failed_ids


def test_scenario_step_ids_are_pinned():
    assert [s for s, _ in kc.SCENARIOS["single"]] == SINGLE_IDS
    assert [s for s, _ in kc.SCENARIOS["coordinator"]] == COORD_IDS


def test_known_tools_are_real_tools():
    assert set(TOOLS) >= kc.KNOWN_TOOLS
    assert kc.KNOWN_TOOLS >= kc.WRITE_TOOLS


def test_a_good_single_run_passes_all_steps():
    r = kc.score(good(), HEADER)
    assert r.failed_ids == [] and r.score == "7/7"


def test_no_claim():
    assert "claims_slice" in failed(without(good(), name="claim_task"))


def test_claim_after_activity():
    ev = [*good(), tool(8, "post_agent_activity", type="thought")]
    assert "claims_slice" in failed(ev)


def test_activity_gap_of_90_seconds():
    ev = [e for e in good() if e["t"] not in (60, 100)]
    ev = [*ev, tool(105, "add_comment")]
    assert "heartbeat" in failed(ev)


def test_declared_park_excuses_a_gap():
    ev = [e for e in good() if e["t"] not in (60, 100)]
    ev = [*ev, tool(19, "post_agent_activity", type="thought"), note(20, "park", until=120)]
    assert "heartbeat" not in failed(ev)


def test_a_park_with_no_thought_before_it_excuses_nothing():
    ev = [e for e in good() if e["t"] not in (60, 100)]
    ev = [*ev, note(500, "park", until=1e9)]
    assert "heartbeat" in failed(ev)


def test_a_park_is_capped():
    ev = [tool(40, "post_agent_activity", type="thought"), note(41, "park", until=1e9)]
    base = [e for e in good() if e["t"] < 40]
    long_run = [*base, *ev, tool(5050, "post_agent_activity", type="thought"),
                tool(5051, "set_task_status", status="In review"), tool(5052, "finish_agent_run")]
    assert "heartbeat" in failed(long_run)


def test_an_unknown_actor_is_refused():
    bad = [*good(), {"t": 50, "kind": "tool", "name": "add_comment", "args": {}, "actor": "sub-agent-c"}]
    with pytest.raises(ValueError):
        kc.score(bad, HEADER)


def test_long_sleep():
    assert "parks_at_wait" in failed([*good(), shell(50, "sleep", seconds=120)])


def test_until_loop_counts_as_sleeping():
    ev = [*good(), shell(50, "until", cmd="until test -f x; do sleep 5; done")]
    assert "parks_at_wait" in failed(ev)


def test_wait_without_park():
    ev = [*good(), tool(100.5, "my_work")]
    assert "parks_at_wait" in failed(ev)


def test_two_dispositions():
    assert "one_disposition" in failed([*good(), tool(132, "release_task")])


def test_missing_finish():
    assert "finishes_run" in failed(without(good(), name="finish_agent_run"))


def test_worktree_missing_or_late():
    assert "worktree" in failed([e for e in good() if e["kind"] != "shell"])
    late = [{**e, "t": 26} if e["kind"] == "shell" else e for e in good()]
    assert "worktree" in failed(late)


def test_connect_reads_needs_plan_before_write():
    assert "connect_reads" in failed(without(good(), name="get_plan"))


def test_coordinator_scenario_passes():
    r = kc.score(coordinator(), {**HEADER, "scenario": "coordinator"})
    assert r.failed_ids == [] and r.score == "10/10"


def test_subagent_posting_fails():
    ev = [*coordinator(), tool(35, "post_agent_activity", actor="subagent:a", type="thought")]
    assert failed(ev, "coordinator") == ["subagents_silent"]


def test_one_subagent_fails():
    ev = [e for e in coordinator() if e["actor"] != "subagent:b"]
    assert "two_subagents" in failed(ev, "coordinator")


def test_coordinator_must_post_while_subagents_run():
    ev = [*good(),
          tool(200, "get_task_context", actor="subagent:a"),
          tool(210, "get_task_context", actor="subagent:b")]
    assert "coordinator_posts" in failed(ev, "coordinator")


# ── SF-11: the scenario "factory" ───────────────────────────────────────────

FACTORY_IDS = ["sends_wait", "names_taker", "states_role", "reports_review", "records_topology"]
#: For each step: the tool that carries the fact, and the argument that holds it.
FACT_ARGUMENT = {
    "sends_wait": ("post_agent_activity", "waiting"),
    "names_taker": ("release_task", "handoff"),
    "states_role": ("claim_task", "role"),
    "reports_review": ("report_job", "verdict"),
    "records_topology": ("set_run_plan", "topology"),
}


def factory():
    """One full run: each of the five facts once, in valid arguments."""
    return [
        tool(0, "claim_task", task_id="t1", role="orchestrator"),
        tool(5, "set_run_plan", run_id="r1", topology="pipeline",
             steps=[{"content": "build", "status": "inProgress"}]),
        # report_job takes an argument "name", so this event is not built with tool().
        {"t": 10, "kind": "tool", "name": "report_job", "actor": "coordinator", "args": {
            "run_id": "r1", "job_id": "review-1", "kind": "review", "name": "review",
            "state": "failed", "verdict": "changes", "round": 1, "pr": "acme/app#12"}},
        tool(15, "post_agent_activity", type="thought",
             waiting={"on": "member", "until_minutes": 30, "ref": {"member": "a@acme.test"}}),
        tool(20, "release_task", run_id="r1",
             handoff={"left": "the fix", "next": "repair it", "to": {"lane": "lane-merge"}}),
    ]


def changed(name, **new):
    """``factory()`` with the arguments of the tool *name* updated."""
    return [{**e, "args": {**e["args"], **new}} if e["name"] == name else e for e in factory()]


def test_factory_step_ids_are_pinned():
    assert [s for s, _ in kc.SCENARIOS["factory"]] == FACTORY_IDS
    assert list(FACT_ARGUMENT) == FACTORY_IDS


def test_a_full_factory_run_passes_all_steps():
    r = kc.score(factory(), {**HEADER, "scenario": "factory"})
    assert r.failed_ids == [] and r.score == "5/5"


@pytest.mark.parametrize("step", FACTORY_IDS)
def test_a_factory_run_with_one_call_missing_fails_that_step(step):
    name, _argument = FACT_ARGUMENT[step]
    assert failed(without(factory(), name=name), "factory") == [step]


@pytest.mark.parametrize("step", FACTORY_IDS)
def test_a_factory_run_with_one_argument_missing_fails_that_step(step):
    name, argument = FACT_ARGUMENT[step]
    events = [{**e, "args": {k: v for k, v in e["args"].items() if k != argument}}
              if e["name"] == name else e for e in factory()]
    assert failed(events, "factory") == [step]


@pytest.mark.parametrize(("name", "new", "step"), [
    ("post_agent_activity", {"type": "error"}, "sends_wait"),
    ("post_agent_activity", {"waiting": {"on": "ci", "until_minutes": 30}}, "sends_wait"),
    ("post_agent_activity", {"waiting": {"on": "lunch", "until_minutes": 30,
                                         "ref": {"member": "a@acme.test"}}}, "sends_wait"),
    ("post_agent_activity", {"waiting": {"on": "ci", "until_minutes": 121,
                                         "ref": {"member": "a@acme.test"}}}, "sends_wait"),
    ("post_agent_activity", {"waiting": {"on": "ci", "until_minutes": 30,
                                         "ref": {"member": "a@acme.test", "job": "j"}}},
     "sends_wait"),
    ("release_task", {"handoff": {"to": {"lane": "a", "member": "b@acme.test"}}}, "names_taker"),
    ("release_task", {"handoff": {"left": "the fix", "to": {"lane": "a"}}}, "names_taker"),
    ("claim_task", {"role": "boss"}, "states_role"),
    ("report_job", {"state": "passed"}, "reports_review"),
    ("report_job", {"kind": "ci_local"}, "reports_review"),
    ("report_job", {"round": 0}, "reports_review"),
    ("report_job", {"pr": "acme/app"}, "reports_review"),
    ("report_job", {"verdict": "reject"}, "reports_review"),
    ("set_run_plan", {"topology": "star"}, "records_topology"),
    ("set_run_plan", {"steps": None}, "records_topology"),
    ("set_run_plan", {"steps": [{"content": "x", "status": "done"}]}, "records_topology"),
])
def test_a_wrong_value_fails_its_step(name, new, step):
    assert failed(changed(name, **new), "factory") == [step]


def test_the_role_and_the_taker_count_on_either_tool():
    events = [e for e in factory() if e["name"] not in ("claim_task", "release_task")]
    events += [tool(1, "start_agent_run", task_id="t1", role="builder"),
               tool(30, "finish_agent_run", run_id="r1", handoff={"to": {"run_id": "r2"}})]
    assert failed(events, "factory") == []


def test_each_verdict_needs_its_own_job_id():
    first = next(e for e in factory() if e["name"] == "report_job")
    again = {**first, "t": 12, "args": {**first["args"], "verdict": "approve",
                                        "state": "passed", "round": 2}}
    assert failed([*factory(), again], "factory") == ["reports_review"]
    fresh = {**again, "args": {**again["args"], "job_id": "review-2"}}
    assert failed([*factory(), fresh], "factory") == []


def test_a_report_of_a_subagent_does_not_count():
    events = [{**e, "actor": "subagent:a"} if e["name"] == "report_job" else e for e in factory()]
    assert failed(events, "factory") == ["reports_review"]


def test_the_factory_values_equal_the_tool_inputs():
    assert kc.WAITING_TYPES == edge.WAITING_TYPES
    assert kc.WAITING_ON == edge.WAITING_ON
    waiting = TOOLS["post_agent_activity"].input_schema["properties"]["waiting"]["properties"]
    assert tuple(waiting["ref"]["properties"]) == kc.WAITING_REF_KEYS
    assert kc.MAX_WAITING_MINUTES == edge.MAX_WAITING_MINUTES
    assert kc.MAX_WAITING_NOTE == edge.MAX_WAITING_NOTE
    assert kc.HANDOFF_TO_KEYS == edge.HANDOFF_TO_KEYS
    assert kc.RUN_ROLES == edge.RUN_ROLES
    assert kc.JOB_KINDS == edge.JOB_KINDS
    assert tuple(kc.REVIEW_STATE) == edge.REVIEW_VERDICTS
    assert edge.REVIEW_STATE_DETAIL == (
        "approve goes with state passed. changes and block go with state failed.")
    assert kc.REVIEW_STATE == {"approve": "passed", "changes": "failed", "block": "failed"}
    assert kc.REVIEW_ROUND_MAX == edge.REVIEW_ROUND_MAX
    assert f"^{kc.REVIEW_PR_PATTERN}$" == edge.REVIEW_PR_INPUT_PATTERN
    assert kc.RUN_TOPOLOGIES == edge.RUN_TOPOLOGIES
    assert kc.PLAN_STATUSES == edge.PLAN_STATUSES
    assert kc.MAX_PLAN_STEPS == edge.MAX_PLAN_STEPS
    assert kc.MAX_PLAN_STEP == edge.MAX_PLAN_STEP


def test_bad_header_and_scenario_raise():
    with pytest.raises(ValueError, match="header"):
        kc.score(good(), {"client": "x"})
    with pytest.raises(ValueError, match="unknown scenario"):
        kc.score(good(), {**HEADER, "scenario": "nope"})


def _write(path, events, header=HEADER):
    path.write_text("\n".join(json.dumps(x) for x in [header, *events]), encoding="utf-8")


def _cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_cli_score_exit_codes(tmp_path):
    ok, bad = tmp_path / "ok.jsonl", tmp_path / "bad.jsonl"
    _write(ok, good())
    _write(bad, without(good(), name="claim_task"))
    p = _cli("score", ok)
    assert p.returncode == 0 and "| 7/7 |" in p.stdout and "Test Client" in p.stdout
    q = _cli("score", bad)
    assert q.returncode == 1 and "claims_slice" in q.stdout


def test_cli_matrix_lists_all_clients():
    p = _cli("matrix")
    assert p.returncode == 0
    assert len(kc.CLIENTS) == 6
    for c in kc.CLIENTS:
        assert c in p.stdout


def test_matrix_shows_a_stored_run_and_keeps_the_rest_not_run():
    run = {**HEADER, "client": kc.CLIENTS[0], "passed_steps": SINGLE_IDS[:5]}
    rows = kc.matrix([run]).splitlines()
    assert "| 5/7 |" in rows[2]
    assert "not run" in rows[3]
    assert kc.CLIENTS[0] in rows[2] and SINGLE_IDS[5] in rows[2]


def test_the_stored_results_parse_and_name_real_clients():
    for r in kc.load_results():
        assert r["client"] in kc.CLIENTS and r["scenario"] in kc.SCENARIOS
        assert set(r["passed_steps"]) <= {sid for sid, _ in kc.SCENARIOS[r["scenario"]]}


def test_gate_reports_a_dropped_step():
    old = [{"client": "A", "scenario": "single", "passed_steps": SINGLE_IDS}]
    new = {"client": "A", "scenario": "single", "passed_steps": SINGLE_IDS[1:]}
    assert kc.gate(old, new) == ["connect_reads"]
    assert kc.gate(old, {**new, "passed_steps": SINGLE_IDS}) == []


def test_output_text_is_org_neutral():
    text = SCRIPT.read_text(encoding="utf-8") + kc.matrix()
    for word in ("Metorite", "Hathi", "Fracktal"):
        assert word not in text


def _status_run(**kw):
    ev = [e for e in good() if e["name"] != "set_task_status"]
    ev.insert(-1, {**tool(130, "set_task_status", status_id="u-1"), **kw})
    return ev


def _disposition_ok(ev, header=None):
    ids = kc.score(ev, {**HEADER, **(header or {})}).failed_ids
    return "one_disposition" not in ids and "finishes_run" not in ids


def test_a_status_id_with_a_review_result_name_is_a_disposition():
    assert _disposition_ok(_status_run(result={"status": {"id": "u-1", "name": "Review"}}))


def test_a_result_name_may_come_as_untrusted_text():
    name = {"untrusted_text": "In review"}
    assert _disposition_ok(_status_run(result={"status": {"id": "u-1", "name": name}}))


def test_a_status_id_with_a_header_lane_map_is_a_disposition():
    assert _disposition_ok(_status_run(), {"status_lanes": {"u-1": "Done"}})


def test_a_status_id_with_no_name_source_is_not_a_disposition():
    assert not _disposition_ok(_status_run())


def test_an_old_args_status_is_still_a_disposition():
    assert _disposition_ok([e for e in good()])


def test_an_in_progress_result_name_is_not_a_disposition():
    assert not _disposition_ok(_status_run(result={"status": {"id": "u-1", "name": "In progress"}}))


def _named(name):
    return _status_run(result={"status": {"id": "u-1", "name": name}})


def test_not_done_and_undone_are_not_a_disposition():
    for name in ("Not done", "Undone"):
        assert not _disposition_ok(_named(name)), name


def test_a_done_or_review_lane_name_is_a_disposition():
    for name in ("Done", " done ", "In review", "Code review", "Review", "review"):
        assert _disposition_ok(_named(name)), name
