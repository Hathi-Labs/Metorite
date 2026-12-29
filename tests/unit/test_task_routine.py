"""Every development session runs the Metorite task routine (D135).

Spec: root `CLAUDE.md` §4 "WORK UNDER A METORITE TASK" ·
`.claude/commands/next-ticket.md` "The task board" · Metorite task 1552.

Owner, 2026-11-03: "Why aren't you properly using Metorite MCP and updating
the task status and approvals over there?" In one session, claimed runs went
15 to 34 hours with no line, five branches in flight had no reference, and 16
new spec slices had no task. The rule existed in `CLAUDE.md`, but the loop
command never bound it to its steps. These tests fail when an edit drops a
step of the routine from either file, or drops the pointer between them.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
NEXT_TICKET = (ROOT / ".claude" / "commands" / "next-ticket.md").read_text(encoding="utf-8")

# The calls that make a session's work visible on the board, from the first
# claim to the last line. A step that loses one goes dark in silence.
ROUTINE = (
    "my_work",
    "claim_task",
    "post_agent_activity",
    "add_task_reference",
    "set_task_status",
    "finish_agent_run",
    "release_task",
)


def _flat(text: str) -> str:
    """One space between words, so a line break never hides a phrase."""
    return " ".join(text.split())


def _claude_routine() -> str:
    start = CLAUDE.index("WORK UNDER A METORITE TASK")
    return _flat(CLAUDE[start:CLAUDE.index("Rules that make it work:", start)])


def _task_board() -> str:
    start = NEXT_TICKET.index("## The task board")
    return _flat(NEXT_TICKET[start:NEXT_TICKET.index("## The cycle", start)])


def test_claude_md_names_every_call_of_the_routine():
    routine = _claude_routine()
    for call in ROUTINE + ("search_tasks", "create_task", "get_agent_run"):
        assert f"`{call}`" in routine, call


def test_claude_md_points_to_the_task_board_and_its_fence():
    routine = _claude_routine()
    assert "The task board" in routine
    assert "tests/unit/test_task_routine.py" in routine


def test_a_wait_gets_a_line_on_every_open_run():
    routine = _claude_routine()
    assert "Before each wait" in routine
    assert "EVERY open run" in routine


def test_each_spec_slice_gets_a_task():
    routine = _claude_routine()
    assert "Give each spec slice a task" in routine
    assert "Write each task number in its row" in routine


def test_the_loop_binds_every_call_to_a_step():
    board = _task_board()
    for call in ROUTINE + ("ask_on_task", "get_agent_run", "create_task"):
        assert f"`{call}`" in board, call


def test_the_loop_sets_done_only_after_the_merge_then_finishes_the_run():
    board = _task_board()
    land = board[board.index("7 Land"):]
    assert "After the merge" in land
    assert land.index("After the merge") < land.index("`finish_agent_run`")


def test_a_hand_over_waits_for_the_bots_line_and_shows_the_wait():
    """CIV-28c fix round 1: no box actor writes to Metorite, so the session waits for
    the bot's DONE or BACK line. The run shows the wait, and DONE is the merge."""
    board = _task_board()
    land = board[board.index("7 Land"):board.index("A test run in the background")]
    assert "`waiting: {on: ci}`" in land and "The bot's `DONE` line is the merge" in land
    assert "keep the task in review, then `finish_agent_run`" not in land
    routine = _claude_routine()
    assert "the session waits for the bot's line" in routine
    assert "its `DONE` line is the merge" in routine


def test_the_loop_reads_the_answer_before_it_reports_awaiting_owner():
    board = _task_board()
    assert "Do not report `AWAITING-OWNER` before that read" in board


def test_an_answer_in_chat_is_recorded_on_the_task():
    """WS-55 MCP-G15 (Metorite task 1567). The owner may answer a question in
    the chat and not on the task. The session records that answer with the
    tool, or the task keeps waiting on the owner. Both files name the tool."""
    assert "`record_outside_decision`" in _claude_routine()
    board = _task_board()
    preview = board[board.index("4b Preview"):board.index("7 Land")]
    assert "`record_outside_decision`" in preview
    assert "answers in chat" in preview


def test_the_final_report_states_the_run():
    report = NEXT_TICKET[NEXT_TICKET.index("## Final report"):]
    assert "run state" in report


def test_cleanup_rule_is_in_claude_md_and_next_ticket():
    """CIV-16: both files every session loads carry the clean-up rule."""
    claude = _flat(CLAUDE[CLAUDE.index("CLEAN UP AFTER YOURSELF"):])[:1400]
    for phrase in (
        "Give every wait a deadline",
        "under `timeout`",
        "worktree.sh remove",
        "list your background jobs",
        "Name the ones that stay",
        "stop-children.mjs",
    ):
        assert phrase in claude, phrase
    nt = _flat(NEXT_TICKET[NEXT_TICKET.index("## Clean up after yourself"):NEXT_TICKET.index("## Final report")])
    for phrase in ("timeout", "worktree.sh remove", "list your background jobs", "Name the ones that stay"):
        assert phrase in nt, phrase


def test_sweep_rule_is_in_claude_md_and_next_ticket():
    """Task 6299 (owner, 2026-12-13): the orchestrator sweeps at least once a day,
    or gives the owner the one-line count. Both files every session loads say so."""
    start = CLAUDE.index("CLEAN UP AFTER YOURSELF")
    bullet = _flat(CLAUDE[start:CLAUDE.index("\n- **", start)])
    for phrase in ("at least once a day", "`/sweep`", "`scripts/sweep.py`", "one-line count"):
        assert phrase in bullet, phrase
    nt = _flat(NEXT_TICKET[NEXT_TICKET.index("## Clean up after yourself"):NEXT_TICKET.index("## Final report")])
    for phrase in ("at least once a day", "`/sweep`", "one-line count"):
        assert phrase in nt, phrase


def test_the_sweep_command_asks_the_peers_and_keeps_the_refusals():
    """Task 6299: `/sweep` asks each peer, runs the script dry then for real, and
    leaves interactive, lane and forge sessions to their owners."""
    cmd = _flat((ROOT / ".claude" / "commands" / "sweep.md").read_text(encoding="utf-8"))
    for phrase in (
        "`ListAgents`",
        "`SendMessage`",
        "scripts/sweep.py",
        "--apply",
        "`claude rm <id>`",
        "Only the owner closes an interactive session",
        "Never end a `lane-` or `gcp-` session",
        "Only `forge stop` ends",
        "scripts/worktree.sh remove",
        "scripts/reaper.py",
    ):
        assert phrase in cmd, phrase
    assert cmd.index("`ListAgents`") < cmd.index("--apply")


def test_the_sweep_command_runs_the_dry_run_before_apply_and_never_includes_closed_prs():
    """Task 6299, review round 1: the steps run the dry run first, and no command of
    `/sweep` or of the CLAUDE.md rule passes `--include-closed` (an owner choice)."""
    raw = (ROOT / ".claude" / "commands" / "sweep.md").read_text(encoding="utf-8")
    steps = _flat(raw[raw.index("## Steps"):raw.index("## The one-line count")])
    dry = steps.index("**Run the dry run.** Run `timeout 900 uv run python scripts/sweep.py`.")
    assert dry < steps.index("uv run python scripts/sweep.py --apply")
    commands = [ln for ln in raw.splitlines() if "uv run python scripts/sweep.py" in ln]
    assert commands and not [ln for ln in commands if "--include-closed" in ln]
    start = CLAUDE.index("CLEAN UP AFTER YOURSELF")
    assert "--include-closed" not in CLAUDE[start:CLAUDE.index("\n- **", start)]
    assert "git worktree lock" in _flat(raw)


def test_the_sweep_nudge_reads_the_cache_the_script_writes():
    """Task 6299: the session-start hook and the script name one cache file, and the
    hook that prints the nudge is wired at SessionStart."""
    import json

    hook = (ROOT / ".claude" / "hooks" / "worktree-notice.mjs").read_text(encoding="utf-8")
    script = (ROOT / "scripts" / "sweep.py").read_text(encoding="utf-8")
    assert "export const SWEEP_STAMP = 'metorite-sweep.json'" in hook
    assert 'STAMP_NAME = "metorite-sweep.json"' in script
    assert "Run /sweep." in hook
    cfg = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    cmds = [h["command"] for g in cfg["hooks"]["SessionStart"] for h in g["hooks"]]
    assert any("worktree-notice.mjs" in c for c in cmds)


def test_stop_hook_is_wired_in_settings():
    import json

    cfg = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    cmds = [h["command"] for g in cfg["hooks"]["Stop"] for h in g["hooks"]]
    assert any("stop-children.mjs" in c for c in cmds)


def test_stop_hook_fence_runs_in_pr_check():
    """CIV-16, R7: the hook test runs in pr-check, or its fence is a word only."""
    import yaml

    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "pr-check.yml").read_text(encoding="utf-8"))
    runs = [s.get("run", "") for job in wf["jobs"].values() for s in job.get("steps", [])]
    assert "node .claude/hooks/stop-children.test.mjs" in runs
    assert "node .claude/hooks/stop-disposition.test.mjs" in runs
    # Task 465: a hook whose test no job runs can break with no signal.
    tested = set(re.findall(r"^\s*node (?:--test )?(\.claude/hooks/\S+\.test\.mjs)\s*$", "\n".join(runs), re.M))
    present = {p.relative_to(ROOT).as_posix() for p in (ROOT / ".claude" / "hooks").glob("*.test.mjs")}
    assert present and present == tested, sorted(present ^ tested)


def test_next_ticket_step_1_names_get_task_context_and_the_20_comment_limit():
    """CIV-14i: a session reads the description and every comment before it builds."""
    step = _flat(NEXT_TICKET[NEXT_TICKET.index("**1 — Select.**"):NEXT_TICKET.index("**1b")])
    assert "`get_task_context`" in step
    assert "more than 20 comments" in step and "`get_task_timeline`" in step
    assert "`get_task_context`" in _task_board()
