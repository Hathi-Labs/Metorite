"""The picker against the real tree: the cases that parse nearly every file.

The first of them parses about 4,800 files, so they have their own file (task
5747). One file runs in one worker. The rest is in ``test_affected_tests.py``.

The picker reads the whole tree, as os.walk() does, so any Python change can
turn a case red. The name of that function makes this file a scanner, and so the picker
adds it to each Python change. The first test holds that.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import affected_tests as sel  # noqa: E402

_AC = "packages/acb_common/acb_common/"


def test_this_file_runs_on_each_python_change() -> None:
    body = Path(__file__).read_text(encoding="utf-8")
    assert sel.scanning_tests({"tests/unit/test_affected_tests_real_tree.py": body})


@pytest.mark.parametrize(
    ("module", "test"),
    [
        # The verifier, 2026-11-14: `REFUSED = "Declined:"` failed 7 tests of this
        # file on main, through `skill_projects`, and the gate did not pick it.
        ("tool_refusals.py", "tests/unit/test_projects_grant_tools.py"),
        # A raise in each function of `card_body` failed 55 tests in 6 files.
        ("card_body.py", "tests/unit/test_projects_cycle_tools.py"),
        # Fix round 2: no `"*" in listed` in `guide_allowed` failed 11 tests of
        # this file. It reaches `guide_flags` through an evals harness and an
        # import inside a function of `orchestrator/agents.py`.
        ("guide_flags.py", "tests/unit/test_routing_eval.py"),
    ],
)
def test_the_real_verifier_misses_are_picked_or_full(module: str, test: str) -> None:
    out = sel.gate([_AC + module], _ROOT)
    assert out["full"] is True or test in out["files"], out["reasons"]


def test_the_real_composed_path_readers_are_picked() -> None:
    cases = {
        "apps/skills/skill-projects/skill_projects/guarded.py": "test_held_card_writes.py",
        "apps/skills/skill-projects/skill_projects/writes.py": "test_held_card_writes.py",
        "apps/skills/skill-projects/skill_projects/forms.py": "test_held_card_writes.py",
        "apps/skills/skill-projects/skill_projects/inbox.py": "test_held_card_writes.py",
        "apps/services/email_ingestion/email_ingestion/inbound.py": "test_recipient_intent.py",
        "apps/services/meeting_bot/app/meet.py": "test_meeting_bot_call_end.py",
        "apps/services/meeting_bot/app/main.py": "test_meeting_bot_concurrency.py",
    }
    for path, test in cases.items():
        out = sel.gate([path])
        assert out["full"] or f"tests/unit/{test}" in out["files"], path


def test_a_change_to_the_chat_text_runs_its_goldens() -> None:
    """Task 5471. A docstring edit in `documents.py` changes the hash of both
    suites. The import graph reaches them only through a hub, so it lost them."""
    out = sel.gate(["packages/acb_skills/acb_skills/documents.py"], _ROOT)
    assert out["full"] or set(sel.CHAT_TEXT_GOLDENS) <= set(out["files"])


def test_each_chat_text_path_selects_the_goldens_and_no_other_does() -> None:
    for path in (
        "packages/acb_skills/acb_skills/knowledge_tools.py",
        "apps/skills/skill-my-tasks/skill_my_tasks/core.py",
        "apps/agents/agent-email-assistant/agents.py",
        "apps/services/orchestrator/orchestrator/paste_turns.py",
        "packages/acb_llm/acb_llm/voice.py",
    ):
        assert (_ROOT / path).is_file(), path
        assert sel.chat_text_goldens([path]) == set(sel.CHAT_TEXT_GOLDENS), path
    for path in ("project-docs/HANDOFF.md", "apps/services/gateway/gateway/main.py"):
        assert sel.chat_text_goldens([path]) == set(), path


def test_the_chat_text_goldens_and_paths_exist() -> None:
    """A renamed suite, folder or file must not switch the rule off in silence."""
    for path in (*sel.CHAT_TEXT_GOLDENS, *sel.CHAT_TEXT_PATHS):
        assert (_ROOT / path).exists(), path
    for path in sel.CHAT_TEXT_GOLDENS:
        assert "tests/unit/golden/" in (_ROOT / path).read_text(encoding="utf-8"), path
