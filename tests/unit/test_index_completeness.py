"""Every spec is named in `INDEX.md`. R7's fence for CLAUDE.md §5 (H-57).

CLAUDE.md §5: *"Do not add product specs to `docs/` or leave a new spec out of
`INDEX.md` — a spec enters the index in the PR that creates it."*
`INDEX.md`'s own header: *"A spec missing from INDEX is a defect — say so."*

Both statements were **advisory** until this file existed, and R7 calls that a
defect in itself: a rule with no test is a rule that degrades silently. Measured
2026-08-26 while adding `operator_identity_and_access.md`.

⚠️ **This checks presence, never classification.** Whether a spec belongs under
ACTIVE, DEFERRED or HISTORICAL is a judgement about the work, and a test that
guessed would be wrong in the interesting cases. The gap this closes is narrower
and real: a spec that no section mentions **at all** is invisible to every agent
that navigates from the index, and the author is the last person able to notice.
"""
from __future__ import annotations

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
INDEX = ROOT / "project-docs" / "INDEX.md"
SPECS = ROOT / "project-docs" / "specs"


def _index_text() -> str:
    return INDEX.read_text(encoding="utf-8")


def _spec_files() -> list[pathlib.Path]:
    return sorted(SPECS.glob("*.md"))


def test_the_index_and_the_spec_folder_both_exist() -> None:
    """If either moved, every assertion below would pass while checking nothing."""
    assert INDEX.is_file(), f"{INDEX} is gone — this fence now guards nothing"
    assert SPECS.is_dir(), f"{SPECS} is gone — this fence now guards nothing"
    assert _spec_files(), "no specs found; the glob is wrong, not the tree"


@pytest.mark.parametrize("spec", _spec_files(), ids=lambda p: p.name)
def test_every_spec_is_named_in_the_index(spec: pathlib.Path) -> None:
    """🔴 A spec the index does not name is invisible to every agent.

    ⚠️ **Name the file in FULL.** A shorthand like `(+ _implementation)` reads
    as complete to a human and as a gap to this test — which is the one reader
    that cannot ask what was meant. `saas_multitenancy_implementation.md` was
    exactly that case, and expanding the row was part of closing H-57.
    """
    assert spec.name in _index_text(), (
        f"{spec.name} is not named in project-docs/INDEX.md.\n"
        "CLAUDE.md §5: a spec enters the index in the PR that creates it.\n"
        "Add a row under ACTIVE, DEFERRED or HISTORICAL — whichever is true — "
        "and name the file in full rather than by a suffix shorthand."
    )


def test_the_index_names_no_spec_that_is_gone() -> None:
    """The other direction. A row pointing at a deleted file sends an agent to
    a path that does not exist, and it reads as authoritative on the way.

    Only `specs/`-prefixed mentions are checked. The index legitimately names
    files elsewhere (`work_plan.md`, `../FOUNDATION_BUILDOUT_CHECKLIST.md`,
    `docs/multiplayer/…`), and this test owns one folder.
    """
    named = set(re.findall(r"`specs/([A-Za-z0-9_./-]+\.md)`", _index_text()))
    on_disk = {p.name for p in _spec_files()}
    dangling = sorted(n for n in named if "/" not in n and n not in on_disk)

    assert not dangling, (
        f"project-docs/INDEX.md names {dangling}, which no longer exist in "
        "project-docs/specs/. Delete the row or fix the filename."
    )


# ---------------------------------------------------------------------------
# Task 4539: an INDEX row holds the state and the epic of a spec. The spec
# header holds the state of each slice. A row that every slice PR rewrites
# conflicts on GitHub, which does not run the union merge driver, and a local
# merge then writes the row twice. `test_index_union.py` fails on the repeat.
# This fence stops the cause.
# ---------------------------------------------------------------------------

_SLICE_STATUS = re.compile(
    # The capital words, but not a name such as BUILT-IN.
    r"(?<![\w-])(?:BUILT|MERGED)(?![\w-])"
    # The same words in a sentence about a slice, in any case.
    r"|(?i:\b(?:is|are|was|were|been|has|have|partly|not yet)(?: now| not)? (?:built|merged)\b"
    r"|\bbuilt(?:,| and)? (?:dark|so far)\b"
    r"|\bbuilt and dark\b"
    r"|\bbuilt:"
    r"|\bbuilt \(task"
    r"|\(built\b"
    r"|\bmerged (?:dark\b|in PR\b|\(PR\b|on \d{4}|\d{4}-))"
)
#: The first cell of a row, then the first spec that the cell names.
_ROW_CELL = re.compile(r"^\|([^|]*)\|")
_SPEC_NAME = re.compile(r"[\w./-]+\.md")

#: Rows that held slice status when this fence landed. The list only shrinks.
#: To clean a row, move its slice status into the spec header and delete the
#: name here. Do not add a name.
_ROWS_WITH_OLD_STATUS = frozenset({
    "specs/agent_coordination.md",
    "specs/agent_writing_voice.md",
    "specs/agents_view.md",
    "specs/ai_studio.md",
    "specs/ai_tier_routing.md",
    "specs/artifact_management.md",
    "specs/box_hardening.md",
    "specs/calendar_events_reminders.md",
    "specs/chat_connected_systems.md",
    "specs/chat_first_surface.md",
    "specs/chat_organization.md",
    "specs/chat_parity.md",
    "specs/chat_run_continuity.md",
    "specs/ci_velocity.md",
    "specs/core_brief.md",
    "specs/crm_conversational.md",
    "specs/customer_console.md",
    "specs/data_narrowing_pipeline.md",
    "specs/email_app_master_plan.md",
    "specs/external_agent_access.md",
    "specs/find_engine.md",
    "specs/front_office_apps.md",
    "specs/github_integration.md",
    "specs/glass_look.md",
    "specs/knowledge_base.md",
    "specs/knowledge_graph.md",
    "specs/maf_coding_engine.md",
    "specs/my_day_command_centre.md",
    "specs/navigation_shell.md",
    "specs/number_sense.md",
    "specs/onboarding.md",
    "specs/operator_console_money.md",
    "specs/orchestration_playbook.md",
    "specs/package_host.md",
    "specs/personalization.md",
    "specs/proactive_agent.md",
    "specs/proactive_loop.md",
    "specs/project_alignment.md",
    "specs/project_planning.md",
    "specs/projects_agent_parity.md",
    "specs/projects_ai_chat.md",
    "specs/projects_reports.md",
    "specs/shared_mailbox.md",
    "specs/studio_layouts.md",
    "specs/task_references.md",
    "specs/ticket_queues.md",
    "specs/tool_failure_log.md",
    "specs/waiting_on_me.md",
    "specs/web_research.md",
    "specs/whatsapp_message_manager.md",
})


def _rows_with_slice_status() -> set[str]:
    found = set()
    for line in _index_text().splitlines():
        cell = _ROW_CELL.match(line)
        name = _SPEC_NAME.search(cell.group(1)) if cell else None
        if name and _SLICE_STATUS.search(line):
            found.add(name.group(0))
    return found


@pytest.mark.parametrize(
    "text",
    [
        "SF-1 is BUILT, dark.",
        "Nothing is built.",
        "KG-4 and KG-5 are built.",
        "PZ-1 built dark behind a flag.",
        "The PR is merged.",
        "**Built dark:** SBX-8 and SBX-15a.",
        "SF-4 is Built, dark.",
        "SF-4 built (task 1).",
        "SF-4 was built",
        "SF-4 has merged.",
        "SF-4 merged dark (PR 5).",
        "SF-4: merged 2026-11-30.",
        "Two parts are now built",
        "Built so far: PB-1.",
        "Built and dark: BR-1a.",
        "Built: CSY-1.",
        "AP-BUG-1 (built, task 1896).",
    ],
)
def test_the_slice_status_pattern_reads_a_status(text: str) -> None:
    assert _SLICE_STATUS.search(text)


def test_the_slice_status_pattern_leaves_purpose_text() -> None:
    assert not _SLICE_STATUS.search("It compares a hosted service and the broker as built.")
    assert not _SLICE_STATUS.search("It lists the BUILT-IN tools.")


def test_no_index_row_gains_slice_status() -> None:
    new = sorted(_rows_with_slice_status() - _ROWS_WITH_OLD_STATUS)
    assert not new, (
        f"These INDEX.md rows hold the status of a slice: {new}. "
        "Write that status in the spec header. The row keeps the state and the epic."
    )


def test_the_list_of_old_rows_only_shrinks() -> None:
    clean = sorted(_ROWS_WITH_OLD_STATUS - _rows_with_slice_status())
    assert not clean, (
        f"These rows hold no slice status now: {clean}. "
        "Delete them from _ROWS_WITH_OLD_STATUS, so the status cannot come back."
    )
