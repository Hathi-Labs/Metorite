"""The path rule of a screen is the same in Python and in the browser (L1b-2 D9).

Spec: ``project-docs/specs/ai_studio_rows/L1.md``, section L1b-2 (task 5543).
``tests/fixtures/studio_screen_source_cases.json`` holds one row for each
input. This test checks ``packages_store.is_source_file`` (the approve) and
``packages_store.is_screen_source`` (the viewer read and each compile map)
against the rows. ``src/lib/studio/filePaths.test.ts`` checks ``isSourceFile``
and ``isScreenSource`` against the same file. So a change to one twin fails
one of the two tests.

Mutation: drop the dot rule of ``is_screen_source`` -> the four dot rows fail
here. Drop the segment rule of ``isSourceFile`` -> the twin rows fail in
``filePaths.test.ts``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from gateway.studio import packages_store as store

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "studio_screen_source_cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


def test_the_cases_cover_each_outcome() -> None:
    outcomes = {(c["source"], c["screen"]) for c in CASES}
    assert outcomes == {(True, True), (True, False), (False, False)}
    assert len(CASES) >= 40


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_gateway_rules_give_the_row(case: dict) -> None:
    assert store.is_source_file(case["path"]) is case["source"]
    assert store.is_screen_source(case["path"]) is case["screen"]


@pytest.mark.parametrize("case", [c for c in CASES if c["source"]],
                         ids=[c["name"] for c in CASES if c["source"]])
def test_a_source_file_passes_the_draft_save(case: dict) -> None:
    """The approve takes no file that a draft save refuses, so the rule is
    no wider than the path rules of G8a."""
    store.check_file_paths({case["path"]: ""})


def test_the_approve_takes_a_dot_file_beside_a_screen() -> None:
    """D9 reading 7: such a file is approved and hashed, and it never runs."""
    paths = ["screens/App.tsx", "lib/.helpers.ts"]
    assert store.only_code_files(paths, screens=True)
    assert not store._review_waits(paths, True, True)
