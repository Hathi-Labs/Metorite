"""The path rule of a screen is the same in Python and in the browser (L1b-2 D9).

Spec: ``project-docs/specs/ai_studio_rows/L1.md``, section L1b-2 (task 5543).
``tests/fixtures/studio_screen_source_cases.json`` holds one row for each
input. This test checks ``studio_paths.is_source_file`` (the approve) and
``studio_paths.is_screen_source`` (the viewer read and each compile map)
against the rows. PUB-2a moved both to ``acb_common/studio_paths.py``, and
the gateway ``packages_store`` imports them. ``src/lib/studio/filePaths.test.ts`` checks ``isSourceFile``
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
from acb_common import studio_paths as paths
from gateway.studio import packages_store as store

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "studio_screen_source_cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


def test_the_cases_cover_each_outcome() -> None:
    outcomes = {(c["source"], c["screen"]) for c in CASES}
    assert outcomes == {(True, True), (True, False), (False, False)}
    assert len(CASES) >= 40


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_gateway_rules_give_the_row(case: dict) -> None:
    assert paths.is_source_file(case["path"]) is case["source"]
    assert paths.is_screen_source(case["path"]) is case["screen"]
    assert store.is_source_file is paths.is_source_file
    assert store.is_screen_source is paths.is_screen_source


@pytest.mark.parametrize("case", [c for c in CASES if c["source"]],
                         ids=[c["name"] for c in CASES if c["source"]])
def test_a_source_file_passes_the_draft_save(case: dict) -> None:
    """The approve takes no file that a draft save refuses, so the rule is
    no wider than the path rules of G8a."""
    paths.check_file_paths({case["path"]: ""})
    store.check_draft_files({case["path"]: ""})


def test_the_approve_takes_a_dot_file_beside_a_screen() -> None:
    """D9 reading 7: such a file is approved and hashed, and it never runs."""
    files = ["screens/App.tsx", "lib/.helpers.ts"]
    assert paths.only_code_files(files, screens=True)
    assert not store._review_waits(files, True, True)
