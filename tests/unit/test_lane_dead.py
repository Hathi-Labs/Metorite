"""LANE-LIFE-4 (task 4632): the dead-lane recovery of the lane keeper.

Spec: docs/home_box.md §3.11.7. Hermetic: a temp HOME, a fake `claude agents`
list and a FAKE MCP. The keeper's call of `lane_mcp.py` runs the real
`lane_mcp.main` in this process, and the box-token wrappers of `idle_work.py`
under it are fakes that record each call. No session starts, no network call
runs, and no token is read.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "scripts" / "home_server"
NOW = 1_800_000_000.0
HOST = socket.gethostname()
#: Never a real name: a fixed one is this very machine on one of our boxes.
OTHER_HOST = f"not-{HOST}"
TASK_ID = "abcdef12-3456-7890-abcd-ef1234567890"
PR_URL = "https://github.com/hathilabs/metorite/pull/3400"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _ts(t):
    return dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


PROMPT = {"type": "user", "message": {"role": "user", "content": "Go on."}, "timestamp": _ts(NOW - 9000)}
TOOL = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "tu1", "name": "Bash", "input": {}}]}}
SIGNOUT = {"type": "assistant", "timestamp": _ts(NOW - 8000), "isApiErrorMessage": True,
           "error": "authentication_failed", "apiErrorStatus": 403,
           "message": {"model": "<synthetic>", "role": "assistant",
                       "content": [{"type": "text", "text": "Please run /login · API Error: 403"}]}}


def _write(home, sid, recs, age_s):
    d = home / ".claude" / "projects" / "-p"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{sid}.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    os.utime(f, (NOW - age_s, NOW - age_s))


def _agent(name="lane-a", sid="s-a", pid=None, short="sa1"):
    a = {"name": name, "sessionId": sid, "state": "working", "startedAt": 1,
         "kind": "background", "status": "idle", "id": short}
    if pid:
        a["pid"] = pid
    return a


class FakeMcp:
    """The box-token wrappers of idle_work.py, faked. Each write is recorded."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.runs = [
            {"id": "run-1", "task_id": TASK_ID, "status": "in_progress",
             "agent_label": {"untrusted_text": "lane-a"}, "agent_host": {"untrusted_text": HOST},
             "agent_model": {"untrusted_text": "claude-opus-5-5"}},
            # Another lane, and the same lane on another machine: never touched.
            {"id": "run-2", "task_id": "11111111-0000-0000-0000-000000000000", "status": "in_progress",
             "agent_label": {"untrusted_text": "lane-b"}, "agent_host": {"untrusted_text": HOST}},
            {"id": "run-3", "task_id": "22222222-0000-0000-0000-000000000000", "status": "awaiting",
             "agent_label": {"untrusted_text": "lane-a"}, "agent_host": {"untrusted_text": OTHER_HOST}},
        ]
        self.prs = [
            {"number": 3400, "url": PR_URL, "headRefName": "devx-thing-mt-abcdef12"},
            {"number": 3401, "url": "https://github.com/hathilabs/metorite/pull/3401",
             "headRefName": "devx-other-mt-abcdef12"},
            {"number": 3402, "url": "https://x/3402", "headRefName": "devx-mt-99999999"},
        ]
        self.kill_on: str | None = None
        self.fail_release = False
        self.wakes: list[str] = []

    def open_runs(self):
        self.calls.append(("read",))
        return self.runs

    def number(self, task_id):
        return 4632 if task_id == TASK_ID else None

    def release(self, run_id, handoff):
        if self.kill_on == "release":
            raise KeyboardInterrupt("the unit stops the pass")  # a kill, not an Exception
        self.calls.append(("release", run_id, handoff))
        return not self.fail_release

    def comment(self, task_id, body):
        self.calls.append(("comment", task_id, body))
        return True

    def writes(self):
        return [c for c in self.calls if c[0] != "read"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("KEEPER_LANES_DIR", str(tmp_path / "lanes"))
    monkeypatch.setenv("ORCH_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("IDLE_WORK_KEEP", str(tmp_path / ".claude" / "idle-keep.txt"))
    monkeypatch.setenv("KEEPER_LIFE_MODE", "on")
    for k in ("KEEPER_SKIP_LANES", "KEEPER_SWITCH_CMD", "KEEPER_SKIP_ACCOUNTS", "CLAUDE_CONFIG_DIR",
              "KEEPER_LANE_PREFIXES", "KEEPER_LANE_SLICE", "KEEPER_LANE_CAP",
              "METORITE_WATCHER_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    lanes = tmp_path / "lanes"
    lanes.mkdir()
    (lanes / "keeper-lanes.txt").write_text("lane-a\nlane-b\n", encoding="utf-8")
    # The merge bot holds PR 3401: a hand-over and no result line.
    (lanes / "merge-bot-queue.tsv").write_text(
        "\t".join(("3401", "lane-a", "/wt/x", "branch", "a" * 40, "HIGH", "2026-12-01T00:00:00Z")) + "\n",
        encoding="utf-8")
    # No seed: each test that is about the path after the wakes calls _post_wake.
    (lanes / "keeper-state.json").write_text("{}", encoding="utf-8")
    lk = _load("lane_keeper")
    lm = _load("lane_mcp")
    fake = FakeMcp()
    monkeypatch.setattr(lm.idle_work, "LANES_DIR", lanes)
    monkeypatch.setattr(lm.idle_work, "metorite_open_runs", fake.open_runs)
    monkeypatch.setattr(lm.idle_work, "metorite_task_number", fake.number)
    monkeypatch.setattr(lm.idle_work, "metorite_release", fake.release)
    monkeypatch.setattr(lm.idle_work, "metorite_comment", fake.comment)
    monkeypatch.setattr(lm, "open_prs", lambda: fake.prs)

    def lane_mcp(args, stdin="", timeout=30):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = lm.main(list(args), stdin=io.StringIO(stdin))
        return rc, out.getvalue()

    monkeypatch.setattr(lk, "lane_mcp", lane_mcp)
    releases: list[str] = []

    def run_release(lane, mode, timeout=300):
        releases.append(lane)
        return 0

    monkeypatch.setattr(lk, "run_release", run_release)
    monkeypatch.setattr(lk, "has_shell_child", lambda pid: False)

    def no_subprocess(argv, **kw):  # no claude, no git, no gh
        raise AssertionError(f"unexpected command {argv}")

    monkeypatch.setattr(lk.subprocess, "run", no_subprocess)

    def wake(name, sid, agent, note=None):  # claude --bg exits 0 once it spawns
        fake.wakes.append(name)
        return 0, ""

    monkeypatch.setattr(lk, "_wake", wake)
    # A dead lane: no process, and no end record in the last turn (memory).
    _write(tmp_path, "s-a", [PROMPT, TOOL], 7200)
    return lk, lm, fake, releases, tmp_path


def _post_wake(lk, home):
    """The path after the wakes: lane-a was woken in this half hour, and its
    dead spell (since NOW, the first write of state.tsv) had two wake tries."""
    seed = {"lane-a": NOW, "_dead_wakes": {"lane-a": {"since": lk._iso(NOW), "tries": 2}}}
    (home / "lanes" / "keeper-state.json").write_text(json.dumps(seed), encoding="utf-8")


def _note_lines(home):
    p = home / "lanes" / "merge-queue.log"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _queue(home):
    p = home / "lanes" / "queue.tsv"
    return [ln.split("\t") for ln in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _log(home):
    p = home / "lanes" / "keeper.log"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _book(home):
    s = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
    return s.get("_life_on", {}).get("dead", {})


def test_a_dead_lane_gets_one_release_one_comment_one_note_one_event_and_one_row(env):
    lk, _, fake, releases, home = env
    _post_wake(lk, home)
    agents = json.dumps([_agent()])
    lk.run_pass(agents, now=NOW)

    state_rows = (home / "lanes" / "state.tsv").read_text(encoding="utf-8")
    assert "lane-a\tdead\t" in state_rows
    writes = fake.writes()
    rel = [c for c in writes if c[0] == "release"]
    com = [c for c in writes if c[0] == "comment"]
    assert len(rel) == 1 and len(com) == 1
    _, run_id, handoff = rel[0]
    assert run_id == "run-1"  # never run-2 (lane-b) or run-3 (another machine)
    assert set(handoff) == {"done", "left", "next", "evidence"}
    assert "lane-a" in handoff["done"] and "dead" in handoff["done"]
    assert PR_URL in handoff["evidence"] and "3401" not in handoff["evidence"]
    assert all(len(v) <= 1000 for v in handoff.values())
    _, task_id, body = com[0]
    assert task_id == TASK_ID and PR_URL in body and "3401" not in body  # the bot holds 3401
    notes = _note_lines(home)
    assert len(notes) == 1
    note = notes[0].split("\t")
    assert note[:2] == ["NOTE", "lane-keeper"]
    assert "lane-a is dead" in note[2] and "run-1" in note[2] and "4632" in note[2]
    assert "held by the merge bot: #3401" in note[2]
    rows = _queue(home)
    assert len(rows) == 1
    row = lk.parse_row("\t".join(rows[0]))
    assert row is not None
    assert (row.task, row.tier, row.model, row.lane, row.dispatched_by) == (
        "4632", "HIGH", "claude-opus-5-5", "*", "-")
    assert releases == ["lane-a"]
    assert _book(home)["lane-a"]["recovery"] == "done"

    ow = _load("orch_watch")
    events = ow.run_pass(agents=[], now=NOW)
    assert [(k, s) for k, s, _ in events] == [("dead", "lane-a")]
    assert "memory" in events[0][2]

    # The next pass of each writes nothing again.
    before = (_note_lines(home), _queue(home), list(fake.calls), list(releases))
    lk.run_pass(agents, now=NOW + 600)
    assert (_note_lines(home), _queue(home), fake.calls, releases) == before
    assert ow.run_pass(agents=[], now=NOW + 600) == []


def test_the_plain_wake_leaves_a_lane_whose_recovery_started(env):
    lk, _, _, _, home = env
    _post_wake(lk, home)
    agents = [_agent()]
    lk.run_pass(json.dumps(agents), now=NOW)
    state = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
    plan = lk.life_plan(lk.life_pass(agents, {"lane-a"}, set(), {"s-a": 7200.0},
                                     home / ".claude" / "projects", {}, NOW + 3600),
                        agents, set(), state, NOW + 3600, "on")
    assert "lane-a" in plan.skip


def test_a_signout_lane_is_never_dead_so_never_recovered(env):
    lk, _, fake, releases, home = env
    _write(home, "s-a", [PROMPT, SIGNOUT], 7200)
    lk.run_pass(json.dumps([_agent()]), now=NOW)
    assert "lane-a\twaiting\tsignout" in (home / "lanes" / "state.tsv").read_text(encoding="utf-8")
    assert fake.calls == [] and releases == [] and _queue(home) == []
    assert not any("is dead" in ln for ln in _note_lines(home))


def test_mode_off_does_nothing(env, monkeypatch):
    lk, _, fake, releases, home = env
    monkeypatch.setenv("KEEPER_LIFE_MODE", "off")
    lk.run_pass(json.dumps([_agent()]), now=NOW)
    assert fake.calls == [] and releases == []
    assert not (home / "lanes" / "state.tsv").exists()
    assert not (home / "lanes" / "queue.tsv").exists()
    assert _note_lines(home) == []
    state = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
    assert not any(k.startswith("_life") for k in state)
    assert "dead" not in _log(home)


def test_mode_dry_logs_the_recovery_once_and_acts_on_nothing(env, monkeypatch):
    lk, _, fake, releases, home = env
    monkeypatch.setenv("KEEPER_LIFE_MODE", "dry")
    lk.run_pass(json.dumps([_agent()]), now=NOW)
    lk.run_pass(json.dumps([_agent()]), now=NOW + 600)
    assert fake.calls == [] and releases == [] and _queue(home) == [] and _note_lines(home) == []
    assert _log(home).count("would recover dead lane lane-a") == 1


def test_a_killed_pass_mid_recovery_never_repeats_the_release(env):
    lk, _, fake, releases, home = env
    _post_wake(lk, home)
    fake.kill_on = "release"
    with pytest.raises(KeyboardInterrupt):
        lk.run_pass(json.dumps([_agent()]), now=NOW)
    # The record went to disk BEFORE the first write.
    assert _book(home)["lane-a"]["recovery"] == "started"
    fake.kill_on = None
    lk.run_pass(json.dumps([_agent()]), now=NOW + 600)
    assert [c for c in fake.calls if c[0] == "release"] == []
    assert _book(home)["lane-a"]["recovery"] == "unfinished"
    notes = _note_lines(home)
    assert len(notes) == 1 and "did not finish" in notes[0]
    assert "run-1 (task 4632)" in notes[0]  # the NOTE names each run that it read
    assert _queue(home) == [] and releases == []
    lk.run_pass(json.dumps([_agent()]), now=NOW + 1200)
    assert len(_note_lines(home)) == 1 and fake.writes() == []


def test_wakes_that_exit_0_still_count_so_the_recovery_runs_after_the_second(env):
    lk, _, fake, releases, home = env
    agents = json.dumps([_agent()])  # every wake exits 0, and the lane stays dead
    for i in range(4):
        lk.run_pass(agents, now=NOW + 600 * i)
    assert fake.wakes == ["lane-a", "lane-a"]  # NOW, then NOW + 1800 after the cap
    assert fake.calls == [] and releases == []
    lk.run_pass(agents, now=NOW + 2400)  # still dead at a later pass: the recovery
    assert len([c for c in fake.calls if c[0] == "release"]) == 1 and releases == ["lane-a"]
    for i in range(5, 18):  # three hours: no third wake, no second recovery
        lk.run_pass(agents, now=NOW + 600 * i)
    assert fake.wakes == ["lane-a", "lane-a"]
    assert len([c for c in fake.calls if c[0] == "release"]) == 1 and len(_queue(home)) == 1
    assert not any("never woken" in ln for ln in _note_lines(home))


def test_a_dead_shape_that_plan_never_wakes_recovers_after_45_minutes_with_one_note(env):
    lk, _, fake, releases, home = env
    # No status, state working, no pid: plan() gives it no wake.
    a = {"name": "lane-a", "sessionId": "s-a", "state": "working", "startedAt": 1, "kind": "background"}
    agents = json.dumps([a])
    for t in (0, 600, 1200, 1800, 2400):
        lk.run_pass(agents, now=NOW + t)
    assert fake.wakes == [] and fake.calls == [] and _note_lines(home) == []
    lk.run_pass(agents, now=NOW + 2700)
    notes = _note_lines(home)
    assert sum("dead lane lane-a was never woken in its spell" in n for n in notes) == 1
    assert len([c for c in fake.calls if c[0] == "release"]) == 1 and releases == ["lane-a"]
    lk.run_pass(agents, now=NOW + 3300)
    assert _note_lines(home) == notes


def test_a_new_dead_spell_starts_at_0_wake_tries(env):
    lk, _, fake, _, home = env
    old = {"lane-a": NOW, "_dead_wakes": {"lane-a": {"since": "2026-01-01T00:00:00Z", "tries": 2}}}
    (home / "lanes" / "keeper-state.json").write_text(json.dumps(old), encoding="utf-8")
    lk.run_pass(json.dumps([_agent()]), now=NOW)  # the cap holds the wake in this pass
    assert fake.calls == [] and "0 wake tries in this spell" in _log(home)
    state = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
    assert state["_dead_wakes"]["lane-a"] == {"since": lk._iso(NOW), "tries": 0}


def test_a_live_fork_that_carries_the_lane_keeps_the_runs_held(env):
    lk, _, fake, releases, home = env
    _post_wake(lk, home)
    # A person resumed lane-a with no -n: the fork has another name, a live
    # process and the header of lane-a. It is not busy between turns.
    fork = {**_agent(name="fix-the-thing", sid="s-fork", pid=os.getpid(), short="sf1"), "state": "done"}
    _write(home, "s-fork", [{"type": "custom-title", "customTitle": "lane-a"}, PROMPT, TOOL], 7200)
    agents = json.dumps([_agent(), fork])
    lk.run_pass(agents, now=NOW)
    lk.run_pass(agents, now=NOW + 600)
    assert fake.calls == [] and releases == [] and _queue(home) == [] and _note_lines(home) == []
    assert _log(home).count("the live session s-fork carries the lane") == 1
    assert "recovery" not in _book(home)["lane-a"]
    # The fork ends: the recovery runs.
    lk.run_pass(json.dumps([_agent(), {**fork, "pid": None}]), now=NOW + 1200)
    assert len([c for c in fake.calls if c[0] == "release"]) == 1


def test_two_failed_wakes_stop_the_plain_wake_so_the_recovery_runs(env, monkeypatch):
    lk, _, fake, releases, home = env
    (home / "lanes" / "keeper-state.json").write_text("{}", encoding="utf-8")
    wakes: list[str] = []

    def wake(name, sid, agent, note=None):
        wakes.append(name)
        return 1, " resume failed"

    monkeypatch.setattr(lk, "_wake", wake)
    agents = json.dumps([_agent()])
    for i in range(3):
        lk.run_pass(agents, now=NOW + 600 * i)
    assert wakes == ["lane-a", "lane-a"]  # no third wake in the spell
    assert len([c for c in fake.calls if c[0] == "release"]) == 1 and releases == ["lane-a"]
    lk.run_pass(agents, now=NOW + 1800)
    assert wakes == ["lane-a", "lane-a"]


def test_mode_off_and_dry_write_no_wake_counter(env, monkeypatch):
    lk, _, _, _, home = env
    monkeypatch.setattr(lk, "_wake", lambda *a, **k: (1, " x"))
    for mode in ("off", "dry"):
        monkeypatch.setenv("KEEPER_LIFE_MODE", mode)
        lk.run_pass(json.dumps([_agent()]), now=NOW)
        state = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
        assert "_dead_wakes" not in state and "_wake_fails" not in state


def test_a_row_waits_for_time_left_and_the_next_pass_writes_it_once(env, monkeypatch):
    lk, _, _, _, home = env
    rec = {"since": "x", "recovery": "done", "released": ["run-1"], "rowed": [],
           "runs": [{"run": "run-1", "task": 4632, "task_id": TASK_ID, "model": "opus"}]}
    state = {"_life_on": {"dead": {"lane-a": rec}}}
    monkeypatch.setattr(lk, "_left", lambda t0: 60.0)  # under the lock wait and the margin
    assert lk._dead_rows("lane-a", rec, state, NOW, 0.0) == []
    assert _queue(home) == [] and "gets its row next pass" in _log(home)
    monkeypatch.setattr(lk, "_left", lambda t0: 500.0)
    assert len(lk._dead_rows("lane-a", rec, state, NOW, 0.0)) == 1
    assert lk._dead_rows("lane-a", rec, state, NOW, 0.0) == []
    assert [r[1] for r in _queue(home)] == ["4632"]


def test_a_run_that_lane_release_frees_later_gets_its_row_once(env):
    lk, _, fake, _, home = env
    _post_wake(lk, home)
    fake.fail_release = True
    agents = json.dumps([_agent()])
    lk.run_pass(agents, now=NOW)
    notes = _note_lines(home)
    assert len(notes) == 1 and "Runs still held: run-1" in notes[0] and _queue(home) == []
    # lane_release.sh step 7 releases run-1 later, and writes release.log.
    line = "\t".join(("2026-12-01T00:00:00Z", "lane-a", "FREED", "-", "-", "-", "-", "run-1", "-"))
    (home / "lanes" / "release.log").write_text(line + "\n", encoding="utf-8")
    lk.run_pass(agents, now=NOW + 600)
    assert [r[1] for r in _queue(home)] == ["4632"]
    lk.run_pass(agents, now=NOW + 1200)
    assert len(_queue(home)) == 1 and len(_note_lines(home)) == 1


def test_too_little_time_in_the_pass_waits(env, monkeypatch):
    lk, _, fake, releases, home = env
    _post_wake(lk, home)
    monkeypatch.setattr(lk, "PASS_BUDGET_S", 150)  # 90 s left: under the read and one act
    lk.run_pass(json.dumps([_agent()]), now=NOW)
    assert fake.calls == [] and releases == [] and _note_lines(home) == []
    assert "so the recovery waits" in _log(home)


def test_runs_that_cannot_be_read_change_nothing(env):
    lk, _, fake, releases, home = env
    _post_wake(lk, home)
    fake.runs = None
    lk.run_pass(json.dumps([_agent()]), now=NOW)
    lk.run_pass(json.dumps([_agent()]), now=NOW + 600)
    assert fake.writes() == [] and releases == [] and _note_lines(home) == []
    assert "recovery" not in _book(home)["lane-a"]
    assert _log(home).count("the open runs cannot be read (exit 3)") == 1


def _plan_with_live_dead_lane(lk, home, pid):
    agents = [{**_agent(pid=pid), "state": "done"}]
    st = lk.LaneState("lane-a", "dead", session="s-a", evidence="2 wakes in a row changed nothing")
    (home / "lanes" / "state.tsv").write_text(
        f"# machine={HOST} updated=x\n" + lk.state_line(st, "2026-12-01T00:00:00Z") + "\n",
        encoding="utf-8")
    state: dict = {}
    return agents, state, lk.life_plan([st], agents, set(), state, NOW, "on")


def test_a_live_session_that_the_gate_refuses_gets_one_note_and_keeps_its_runs(env, monkeypatch):
    lk, _, fake, releases, home = env
    (home / ".claude" / "idle-keep.txt").write_text("lane-a\n", encoding="utf-8")
    agents, state, plan = _plan_with_live_dead_lane(lk, home, os.getpid())
    monkeypatch.setattr(lk, "read_agents", lambda: agents)
    import time

    for _ in range(2):
        lk.life_acts(plan, agents, set(), home / ".claude" / "projects", state, NOW, time.monotonic())
    assert fake.calls == [] and releases == [] and _queue(home) == []
    notes = _note_lines(home)
    assert len(notes) == 1 and "gated stop refused" in notes[0] and "idle-keep" in notes[0]
    assert plan.dead[0][2]["recovery"] == "refused"


def test_a_live_session_that_rule_2_refuses_asks_again_with_one_note(env, monkeypatch):
    lk, _, fake, _, home = env
    _write(home, "s-a", [PROMPT, TOOL], 600)
    agents, state, plan = _plan_with_live_dead_lane(lk, home, os.getpid())
    monkeypatch.setattr(lk, "read_agents", lambda: agents)
    import time

    for _ in range(2):
        lk.life_acts(plan, agents, set(), home / ".claude" / "projects", state, NOW, time.monotonic())
    assert fake.calls == [] and len(_note_lines(home)) == 1
    assert "recovery" not in plan.dead[0][2]  # rule 2: the next pass asks again
    assert _log(home).count("stop session=s-a: rule2") == 2


def test_lane_mcp_read_keeps_one_lane_on_one_host_and_drops_held_prs(env, monkeypatch):
    _, lm, fake, _, _ = env
    data = lm.read("lane-a", HOST)
    assert data == {"runs": [{"run": "run-1", "task_id": TASK_ID, "task": 4632, "model": "claude-opus-5-5",
                              "prs": [{"number": 3400, "url": PR_URL}], "held": [3401]}]}
    assert lm.read("lane-z", HOST) == {"runs": []}
    monkeypatch.setattr(lm, "open_prs", lambda: None)
    assert lm.read("lane-a", HOST) is None
    fake.runs = None
    assert lm.main(["read", "--lane", "lane-a", "--host", HOST]) == lm.EXIT_UNREAD
    assert lm.main(["release", "--run", "r"], stdin=io.StringIO("not json")) == lm.EXIT_USAGE
    assert lm.main(["comment", "--task", "t"], stdin=io.StringIO("  ")) == lm.EXIT_USAGE
    assert fake.writes() == []


def test_the_keeper_runs_lane_mcp_from_the_checkout_with_a_timeout(env, monkeypatch):
    lk, _, _, _, home = env
    # The installed keeper has no idle_work.py beside it, so it runs the checkout copy.
    assert lk.lane_mcp_script() == home / "Metorite" / "scripts" / "home_server" / "lane_mcp.py"
    _load("lane_keeper")  # the real lane_mcp, not the fake of the fixture
    real = sys.modules["lane_keeper"]
    assert real.lane_mcp(["read", "--lane", "x", "--host", "y"]) == (127, "")  # no checkout copy
    seen = {}

    def run(argv, **kw):
        seen.update(argv=argv, **kw)
        return real.subprocess.CompletedProcess(argv, 0, stdout='{"runs": []}', stderr="")

    script = real.lane_mcp_script()
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    monkeypatch.setattr(real.subprocess, "run", run)
    assert real.lane_mcp(["read"], "", 12) == (0, '{"runs": []}')
    assert seen["argv"][1:] == [str(script), "read"] and seen["timeout"] == 12


def test_the_one_queue_writer_serves_queue_sh_and_the_recovery(env):
    lq = _load("lane_queue")
    assert lq.lk.append_queue_row is sys.modules["lane_keeper"].append_queue_row
    src = (DIR / "lane_queue.py").read_text(encoding="utf-8")
    assert "append_queue_row" in src and 'open("a"' not in src


def test_orch_watch_writes_a_new_event_only_for_a_new_dead_spell(env, monkeypatch):
    lk, _, _, _, home = env
    path = home / "lanes" / "state.tsv"

    def put(since):
        st = lk.LaneState("lane-b", "dead", evidence="stop_cause memory")
        path.write_text(f"# machine={HOST} updated=x\n" + lk.state_line(st, since) + "\n", encoding="utf-8")

    def recovery(since, value):
        book = {"_life_on": {"dead": {"lane-b": {"since": since, "recovery": value}}}}
        (home / "lanes" / "keeper-state.json").write_text(json.dumps(book), encoding="utf-8")

    ow = _load("orch_watch")
    monkeypatch.setattr(ow, "read_agents", lambda: None)
    put("2026-12-01T00:00:00Z")
    assert [e[:2] for e in ow.run_pass(agents=[], now=NOW)] == [("dead", "lane-b")]
    assert ow.run_pass(agents=None, now=NOW + 60) == []  # no sessions read: still no repeat
    recovery("2026-12-01T00:00:00Z", "started")
    assert ow.run_pass(agents=[], now=NOW + 90) == []
    recovery("2026-12-01T00:00:00Z", "done")  # the keeper wrote its NOTE
    second = ow.run_pass(agents=[], now=NOW + 100)
    assert [e[:2] for e in second] == [("dead", "lane-b")] and "recovery done" in second[0][2]
    assert ow.run_pass(agents=[], now=NOW + 110) == []  # two events in the spell, no more
    put("2026-12-01T02:00:00Z")
    assert [e[:2] for e in ow.run_pass(agents=[], now=NOW + 120)] == [("dead", "lane-b")]
    path.write_text(f"# machine={HOST} updated=x\n", encoding="utf-8")
    assert ow.run_pass(agents=[], now=NOW + 180) == []


@pytest.mark.parametrize("mode", ["off", "dry", None])
def test_orch_watch_writes_no_dead_event_unless_the_mode_is_on(env, monkeypatch, mode):
    lk, _, _, _, home = env
    st = lk.LaneState("lane-b", "dead", evidence="stop_cause memory")
    (home / "lanes" / "state.tsv").write_text(  # a stale file after a switch from on
        f"# machine={HOST} updated=x\n" + lk.state_line(st, "2026-12-01T00:00:00Z") + "\n",
        encoding="utf-8")
    if mode is None:
        monkeypatch.delenv("KEEPER_LIFE_MODE")  # no env and no keeper env file: off
    else:
        monkeypatch.setenv("KEEPER_LIFE_MODE", mode)
    ow = _load("orch_watch")
    assert ow.run_pass(agents=[], now=NOW) == []


def test_orch_watch_reads_the_mode_from_the_keeper_env_file(env, monkeypatch):
    _, _, _, _, home = env
    monkeypatch.delenv("KEEPER_LIFE_MODE")
    (home / ".config").mkdir()
    (home / ".config" / "metorite-lane-keeper.env").write_text(
        "KEEPER_SKIP_LANES=lane-chat\nKEEPER_LIFE_MODE='on'\n", encoding="utf-8")
    ow = _load("orch_watch")
    assert ow.keeper_mode() == "on"


@pytest.mark.parametrize(("mode", "idle"), [("on", False), ("dry", True)])
def test_orch_watch_writes_no_idle_event_for_a_dead_lane_in_mode_on(env, monkeypatch, mode, idle):
    lk, _, _, _, home = env
    monkeypatch.setenv("KEEPER_LIFE_MODE", mode)
    _write(home, "s-b", [PROMPT, {"type": "system", "subtype": "turn_duration"}], 7200)
    st = lk.LaneState("lane-b", "dead", evidence="2 wakes in a row changed nothing")
    (home / "lanes" / "state.tsv").write_text(
        f"# machine={HOST} updated=x\n" + lk.state_line(st, "2026-12-01T00:00:00Z") + "\n",
        encoding="utf-8")
    ow = _load("orch_watch")
    agents = [{"name": "lane-b", "sessionId": "s-b", "state": "done", "startedAt": 1, "status": "idle"}]
    kinds = [e[0] for e in ow.run_pass(agents=agents, now=NOW, child=lambda pid: False)]
    assert ("idle" in kinds) is idle


def test_a_lane_killed_minutes_ago_gets_two_wakes_before_the_recovery(env, monkeypatch):
    lk, _, fake, releases, home = env
    (home / "lanes" / "keeper-state.json").write_text("{}", encoding="utf-8")
    _write(home, "s-a", [PROMPT, TOOL], 300)  # killed 5 minutes ago
    wakes: list[str] = []

    def wake(name, sid, agent, note=None):
        wakes.append(name)
        return 1, " resume failed"

    monkeypatch.setattr(lk, "_wake", wake)
    agents = json.dumps([{**_agent(), "state": "done"}])
    lk.run_pass(agents, now=NOW)  # the record is under 10 minutes old: no wake
    assert wakes == [] and fake.calls == [] and releases == [] and _queue(home) == []
    assert "0 wake tries in this spell, so the recovery waits" in _log(home)
    lk.run_pass(agents, now=NOW + 600)
    lk.run_pass(agents, now=NOW + 1200)
    assert wakes == ["lane-a", "lane-a"] and fake.calls == [] and releases == []
    lk.run_pass(agents, now=NOW + 1800)
    lk.run_pass(agents, now=NOW + 2400)
    assert wakes == ["lane-a", "lane-a"]
    assert len([c for c in fake.calls if c[0] == "release"]) == 1 and releases == ["lane-a"]
    assert len(_queue(home)) == 1


def test_the_wake_count_resets_when_the_lane_leaves_dead(env):
    lk, _, fake, _, home = env
    # A person resumed lane-a: a live, busy session. It is not dead.
    _write(home, "s-a", [PROMPT, TOOL], 60)
    _post_wake(lk, home)  # an old spell with two tries
    lk.run_pass(json.dumps([{**_agent(pid=os.getpid()), "status": "busy"}]), now=NOW)
    state = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
    assert "lane-a" not in state.get("_dead_wakes", {})
    # It dies again: the new spell starts at 0, and its first wake is try 1.
    _write(home, "s-a", [PROMPT, TOOL], 7200)
    lk.run_pass(json.dumps([_agent()]), now=NOW + 2400)
    state = json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8"))
    assert state["_dead_wakes"]["lane-a"] == {"since": lk._iso(NOW + 2400), "tries": 1}
    assert fake.calls == [] and fake.wakes == ["lane-a"]


def test_keeper_state_is_written_through_a_temp_file_and_a_rename(env, monkeypatch):
    lk, _, _, _, home = env
    seen: list[tuple[str, str]] = []
    real = os.replace

    def replace(src, dst):
        seen.append((Path(src).name, Path(dst).name))
        assert json.loads(Path(src).read_text(encoding="utf-8")) == {"x": 1}
        real(src, dst)

    monkeypatch.setattr(lk.os, "replace", replace)
    lk._save_state({"x": 1})
    assert seen == [("keeper-state.json.tmp", "keeper-state.json")]
    assert json.loads((home / "lanes" / "keeper-state.json").read_text(encoding="utf-8")) == {"x": 1}
    assert not (home / "lanes" / "keeper-state.json.tmp").exists()
