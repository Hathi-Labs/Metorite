"""The path rules of a draft file are the same in Python and in the browser (G8c).

``tests/fixtures/studio_file_path_cases.json`` holds the cases. This test checks
``check_file_paths`` against them. ``src/lib/studio/filePaths.test.ts`` checks
``checkFilePaths`` against the same file. So the client gives the sentence that the
server gives, and a change to one rule fails one of the two tests.

PUB-2a moved the rule to ``acb_common/studio_paths.py``. The gateway store puts
its sentence in a ``PackageStoreError`` at ``$.files``. The second test checks
that the store answer holds the same sentence, byte for byte.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from acb_common.studio_paths import StudioPathError, check_file_paths
from gateway.studio.packages_store import PackageStoreError, check_draft_files

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "studio_file_path_cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


def test_the_cases_cover_both_outcomes() -> None:
    messages = {c["message"] for c in CASES}
    assert None in messages
    assert len(messages) >= 9


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_check_file_paths_gives_the_sentence_of_the_case(case: dict) -> None:
    files = {p: "" for p in case["paths"]}
    if case["message"] is None:
        check_file_paths(files)
        return
    with pytest.raises(StudioPathError) as raised:
        check_file_paths(files)
    assert raised.value.message == case["message"]


@pytest.mark.parametrize("case", [c for c in CASES if c["message"] is not None],
                         ids=[c["name"] for c in CASES if c["message"] is not None])
def test_the_store_gives_the_same_sentence_at_files(case: dict) -> None:
    files = {p: "" for p in case["paths"]}
    with pytest.raises(PackageStoreError) as raised:
        check_draft_files(files)
    assert [(e.path, e.message) for e in raised.value.errors] == [("$.files", case["message"])]
