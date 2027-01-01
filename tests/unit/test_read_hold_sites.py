"""The accepted places that act on outside text (task 6023). R7 fence ``read-hold-sites``.

THE OWNER RULE (2026-12-07, task 5527, and 2026-12-10, task 6023): no READ is
held because the chat read outside content, across the app. A WRITE or a SEND
still shows its approval card. The flag is ``PERM_READ_GRANT_ORGS``. Spec:
``project-docs/specs/agent_architecture.md`` §12.2 WS-8c items 34 to 36.

One direction of that rule was missed for three days, because no list named
each place that can hold a call back. This file is that list. A function that
uses one of :data:`NAMES` and is not in :data:`SITES` fails the test. Its
author then says which kind the new place is:

* ``open``: it can hold a READ, and with the flag on it lets the read run.
* ``held``: it holds a READ also with the flag on. The line says why. A new
  one needs the owner's word.
* ``write``: it holds a WRITE, a SEND or a stored copy.
* ``none``: it reads, sets or names the mark, and holds nothing itself.

Run: ``uv run pytest tests/unit/test_read_hold_sites.py -q``.
"""
from __future__ import annotations

import ast
import functools
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

#: The readers of the mark of a chat, and the tests of an outside source.
NAMES = frozenset({
    "UNTRUSTED_INPUT_AGENTS", "_from_mcp", "_holds_untrusted_pack", "_beside_mcp",
    "session_is_marked", "session_mark_state", "read_untrusted_answer", "run_holds_mail",
    "marked_sessions", "no_egress_for_this_run", "chat_marked_now",
    "session_is_known_marked", "hold_is_for_mail", "write_must_show_card",
    "run_read_outside_text", "_run_holds_mail_here", "_reads_strangers",
    "_builds_read_mail", "no_egress",
})
#: The ends of the log events that say that a run held tools back.
EVENTS = ("untrusted_pack_skipped", "egress_tools_withheld")

_PACKS = "packages/acb_skills/acb_skills/"
_ORCH = "apps/services/orchestrator/orchestrator/"
_GW = "apps/services/gateway/gateway/"
_INJECT = _ORCH + "_tool_injection.py::"
_EGRESS = _PACKS + "egress.py::"

#: Each accepted place, as ``<file>::<function>``, with its kind and why.
SITES: dict[str, str] = {
    # ── A member's chat: reads that are open with the flag on ──────────────
    _PACKS + "tool_packs.py::_beside_mcp": "open: the mail pack joins (6023)",
    _PACKS + "tool_packs.py::LoadSkillTools._admit_pack": "open: a load asks _beside_mcp",
    _PACKS + "tool_packs.py::_admit_found": "open: find_tools asks _beside_mcp",
    _INJECT + "_plan_pack_loader": "open: the plan of the loader follows _beside_mcp",
    _INJECT + "_inject_mcp_servers": "open: servers attach beside mail (PERM-1, 6023)",
    _INJECT + "_api_run_gate": "open: the API reads attach beside mail (PERM-1)",
    _INJECT + "_inject_api_connections": "open: the mirror reads and data_query (6023)",
    _INJECT + "_apply_no_egress": "open: a held run keeps platform reads (PERM-1b)",
    _INJECT + "_pack_call": "open: a pack read runs, and an egress write is held",
    _INJECT + "_pack_held": "open: a held pack keeps platform reads (PERM-1b)",
    _INJECT + "_permission_gate": "open: decide() step 3a lets a granted read run",
    _INJECT + "_gate_injected_tool": "open: the card of step 3a, for a write or a send",
    _INJECT + "_after_untrusted_answer": "open: a granted read is not the card",
    _INJECT + "_mcp_reasons": "open: the words of the card, a granted read gets none",
    _ORCH + "_maf_mcp.py::_make_gate_class": "open: a granted read runs with no card",
    _EGRESS + "is_egress_tool": "open: is_held_egress takes each platform read out",
    _PACKS + "permission_policy.py::guard_shared_agent_shell":
        "open: a platform read passes. A URL or a shell cannot prove a read",
    _PACKS + "tool_packs.py::catalog": "open: the note of a mail pack goes (6023)",
    _PACKS + "tool_packs.py::plan_loader": "open: the reach follows _beside_mcp",
    _EGRESS + "held_reads_open": "open: a held run keeps platform reads (PERM-1b)",
    # ── Reads that stay held, and why ──────────────────────────────────────
    _PACKS + "tool_packs.py::_server_named": "held: CSY-4 takes a sticky mail pack out",
    _PACKS + "tool_packs.py::batch_allowed": "held: a WhatsApp turn loads no mail pack",
    _PACKS + "agent_tools.py::_session_marked":
        "held: a hand-off from a chat that read mail gets no connected system",
    _PACKS + "agent_tools.py::_reads_any": "held: a child that reads mail, no chat",
    _ORCH + "executor.py::_assemble_batch_agents": "held: a child or a batch run, no chat",
    _ORCH + "executor.py::_self_anneal": "held: a child or a batch run, no chat",
    _ORCH + "executor.py::_EarlyReads.start": "held: a delegated or a covered run, no chat",
    _ORCH + "executor.py::_batch_packs_for_run": "held: a WhatsApp turn",
    _INJECT + "_add_crm_facts_block": "held: a delegated or a covered run, no chat",
    _INJECT + "_skill_mcp_map": "held: a skill with a server tool, which can write",
    _INJECT + "_keep_skill_packs": "held: a skill with a server tool, which can write",
    _ORCH + "app_tools.py::load_app_action_tools":
        "write: the mail agent gets no app write, and keeps each app read (566)",
    _INJECT + "_inject_agent_tools": "write: the memory stores, in the email agent",
    _INJECT + "_delegated_no_egress":
        "held: a child run of a chat that read mail gets no connected system",
    _INJECT + "_inject_job_api_tools": "held: a spawn worker with a mail pack, no chat",
    _INJECT + "_mcp_reach_rows": "held: a skill with a server tool, which can write",
    _INJECT + "_apply_tool_packs": "held: the same skill rule at the pick of the packs",
    _INJECT + "_with_server_words": "held: CSY-4 takes a sticky mail pack out. It loads again",
    _GW + "chat_search.py::search_own_chats":
        "held: a hit brings mail text into a chat with no mark, so a write asks no card",
    _GW + "datasets/fetch.py::run_fetch": "write: a dataset keeps a copy (datasets.md 4.4)",
    _GW + "datasets/store.py::_holds_mail": "write: a dataset keeps a copy (datasets.md 4.4)",
    # ── Writes, sends and stored copies ────────────────────────────────────
    "apps/agents/agent-email-assistant/agents.py::_egress_held": "write: a way out of mail",
    "apps/agents/agent-email-assistant/agents.py::_older_mail_held": "write: two mail writes",
    "apps/skills/skill-projects/skill_projects/writes.py::_refuse_agent_assignee":
        "write: a task for an agent",
    _GW + "chat_fold.py::_run_holds_mail": "write: the memory stores",
    _GW + "main.py::copilot_chat": "write: the memory stores",
    _GW + "routes/agent.py::_extract_run_memory": "write: the memory stores",
    _GW + "routes/agent.py::run_agent_stream_endpoint": "write: the memory stores",
    _GW + "routes/shell/item_chat.py::_summary":
        "write: a new item chat keeps no copy of the summary of a held chat (NDG-3)",
    _INJECT + "_drop_mirror_record_writes": "write: the CRM record writes",
    _INJECT + "_run_holds_mail_here": "write: the memory stores",
    _INJECT + "_covered_hold": "write: the card writes of a held chat",
    _INJECT + "_store_write_refusal": "write: the memory stores",
    _EGRESS + "ChatHoldProvider._off": "write: the card writes of a held chat",
    _PACKS + "chat_pin_tools.py::_must_ask": "write: a write shows its card",
    _PACKS + "home_tools.py::_must_ask": "write: a write shows its card",
    _PACKS + "studio_tools.py::_chat_must_ask": "write: a write shows its card",
    _PACKS + "studio_tools.py::_ask_first": "write: a write shows its card",
    "apps/agents/agent-crm/agents.py::_draft_form_acts_at_once": "write: a write shows its card",
    "apps/skills/skill-projects/skill_projects/writes.py::_reminder_acts_at_once":
        "write: a write shows its card",
    _PACKS + "chat_room_tools.py::_target_marked": "write: a post in a room",
    _PACKS + "chat_room_tools.py::_write_held": "write: a post in a room",
    _PACKS + "profile_tools.py::_still_open": "write: the member's profile",
    _PACKS + "profile_tools.py::_write_gate": "write: the member's profile",
    _PACKS + "user_tool_build.py::_repair_gates": "write: the build of a tool",
    _PACKS + "user_tool_build.py::build_tool": "write: the build of a tool",
    _EGRESS + "_passes_card_write_tests": "write: the card writes of a held chat",
    _PACKS + "late_approve.py::is_build_tool":
        "write: the late yes of a plan card, which starts a build. A server tool takes none",
    _EGRESS + "chat_is_held": "write: the card writes of a held chat",
    _EGRESS + "write_must_show_card": "write: a write shows its card",
    _EGRESS + "run_holds_mail": "write: the memory stores",
    # ── The mark itself, words, sizes and engines ──────────────────────────
    _INJECT + "_builds_read_mail": "none: a fact for the plan",
    _INJECT + "_holds_untrusted_pack": "none: a fact for the attach steps",
    _INJECT + "_chat_marked": "none: the mark at the run boundary",
    _INJECT + "_mail_mark_set": "none: the mark for CSY-4",
    _INJECT + "_mcp_may_attach": "none: a lookahead of the registry",
    _INJECT + "_run_reads_mail_itself": "none: names the email agent",
    _ORCH + "_maf_mcp.py::_with_call_capture": "none: the log of a failed call",
    _ORCH + "tool_gap_path.py::_first_party_in": "none: the search for a missing tool",
    _ORCH + "tool_gap_path.py::nearest_tools": "none: the search for a missing tool",
    _PACKS + "agent_tools.py::_answer_of": "none: marks the chat",
    _PACKS + "agent_tools.py::_mark_before_children": "none: marks the chat",
    _PACKS + "agent_tools.py::_reads_strangers": "none: a fact for the spawn",
    _PACKS + "permission_policy.py::_egress_withheld_result": "none: words",
    _EGRESS + "egress_held_answer": "none: words",
    _EGRESS + "egress_hold_note": "none: words",
    _PACKS + "decide_tools.py::_decide_route": "none: which engine answers",
    _PACKS + "narrowing.py::_pick": "none: which engine answers",
    _EGRESS + "_owner_reads_mail": "none: words",
    _EGRESS + "chat_marked_now": "none: the mark",
    _EGRESS + "hold_is_for_mail": "none: words",
    _EGRESS + "is_platform_read": "none: what a read is",
    _EGRESS + "mark_source": "none: words",
    _EGRESS + "mark_untrusted_session": "none: marks the chat",
    _EGRESS + "run_clear_call": "none: the mark of one run",
    _EGRESS + "session_is_known_marked": "none: the mark",
    _EGRESS + "session_is_marked": "none: the mark",
    _PACKS + "skill_dry_run.py::_may_run": "none: the dry run of a skill",
    _PACKS + "skill_dry_run.py::_writes": "none: the dry run of a skill",
    _PACKS + "skill_dry_run.py::attach": "none: the dry run of a skill",
    _PACKS + "tool_packs.py::FindTools._fit": "none: a size",
    _PACKS + "tool_packs.py::_reads_strangers": "none: a fact for the plan",
    _PACKS + "tool_packs.py::marks_chat": "none: marks the chat",
    _PACKS + "tool_result_spill.py::_of_mail_pack": "none: the frame of a long answer",
    _PACKS + "tool_result_spill.py::_source": "none: the frame of a long answer",
    _PACKS + "tool_result_spill.py::_sync_untrusted": "none: the frame of a long answer",
    _PACKS + "tool_result_spill.py::_untrusted": "none: the frame of a long answer",
    _PACKS + "tool_result_spill.py::shrink_stored": "none: the frame of a long answer",
}

RULE = (
    "THE OWNER RULE (2026-12-07, task 5527, and 2026-12-10, task 6023): no READ is "
    "held because the chat read outside content, across the app. A write or a send "
    "still shows its approval card. If your new code can hold a READ in a member's "
    "chat, open it under PERM_READ_GRANT_ORGS (permission_policy.read_grant_on). If "
    "it holds a write only, add it to SITES in this file with its kind and why."
)


def _functions(node: ast.AST, prefix: str = "") -> Iterator[tuple[str, ast.AST]]:
    """Each top function and method under *node*, with its dotted name. A
    nested function counts as a part of the function that holds it."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield prefix + child.name, child
        elif isinstance(child, ast.ClassDef):
            yield from _functions(child, f"{prefix}{child.name}.")
        else:
            yield from _functions(child, prefix)


def _uses(fn: ast.AST) -> bool:
    for node in ast.walk(fn):
        word = (node.id if isinstance(node, ast.Name)
                else node.attr if isinstance(node, ast.Attribute)
                else node.name if isinstance(node, ast.alias) else "")
        if word in NAMES:
            return True
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and node.value.endswith(EVENTS)):
            return True
    return False


@functools.cache
def _found() -> frozenset[str]:
    out: set[str] = set()
    words = (*NAMES, *EVENTS)
    for base in ("packages", "apps"):
        for path in (REPO / base).rglob("*.py"):
            if ".venv" in path.parts:
                continue
            text = path.read_text(encoding="utf-8-sig")
            if not any(word in text for word in words):
                continue
            rel = path.relative_to(REPO).as_posix()
            out |= {f"{rel}::{name}" for name, fn in _functions(ast.parse(text)) if _uses(fn)}
    return frozenset(out)


def test_each_place_that_acts_on_outside_text_is_on_the_list() -> None:
    """Mutation: add a function that reads ``session_is_marked`` -> red."""
    new = sorted(_found() - set(SITES))
    assert not new, f"Not on the list: {new}\n{RULE}"


def test_the_scan_reads_the_code() -> None:
    """Non-vacuity: the scan finds the place that task 6023 opened, and most
    of the list. A row whose code is gone breaks no owner rule, so it fails
    nothing."""
    assert _PACKS + "tool_packs.py::_beside_mcp" in _found()
    assert len(_found() & set(SITES)) > len(SITES) * 3 // 4


def test_each_place_says_its_kind_and_why() -> None:
    for site, text in SITES.items():
        kind, _, why = text.partition(": ")
        assert kind in {"open", "held", "write", "none"} and why, site
