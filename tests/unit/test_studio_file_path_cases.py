"""The path rules of a draft file are the same in Python and in the browser (G8c).

``tests/fixtures/studio_file_path_cases.json`` holds the cases. This test checks
``check_file_paths`` against them. ``src/lib/studio/filePaths.test.ts`` checks
``checkFilePaths`` against the same file. So the client gives the sentence that the
server gives, and a change to one rule fails one of the two tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from gateway.studio.packages_store import PackageStoreError, check_file_paths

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
    with pytest.raises(PackageStoreError) as raised:
        check_file_paths(files)
    assert [e.message for e in raised.value.errors] == [case["message"]]
