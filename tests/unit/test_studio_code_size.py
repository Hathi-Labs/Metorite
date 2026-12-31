"""A refusal over a size limit says why, and the kit counts as the server does (STU-CAP-4, task 7368).

Spec: ``project-docs/specs/ai_studio.md`` §19.10. R7: this file is the fence, with
``src/lib/studio/outsideKit/codeSize.test.ts`` over the same fixture. The database
half is ``test_mcp_edge_studio_folder_r8.py``. This file is database-free. STU-ISO-1: a
large folder is checked in a child, and ``test_studio_child.py`` holds that the child
gives the same problems.

Mutations, each turns a named test red:

* S1. ``_files_size`` counts raw text: ``test_the_store_counts_each_case_of_the_shared_fixture``.
* S2. ``studio_checks.join_checked`` lets ``FilesLimitExceeded`` escape:
  ``test_a_folder_over_the_code_limit_names_the_size_the_limit_and_the_files``.
* S3. ``_hidden_problems`` leaves the line out: ``test_a_hidden_character_names_its_file_and_line``.
* S4. A folder joins the kit zip and not ``KIT_FOLDERS``: ``test_the_kit_folders_are_the_folders_of_the_zip``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from acb_common.studio_folder import is_manifest_file, join_folder, split_folder
from acb_common.studio_limits import LIMITS, source_limit_text
from acb_playbook.kit_zip import build_studio_files
from acb_skills import studio_checks
from fastapi import HTTPException
from gateway.routes.studio import packages as routes
from gateway.studio import packages_store as store

from tests.unit.test_studio_folder import _valid

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "tests/fixtures/studio_code_size_cases.json").read_text(
    encoding="utf-8"))["cases"]
LIMIT = LIMITS["browser"]["source_bytes"]
SCREEN = "export default function App() { return null }\n"


def _join(files: dict[str, str]) -> list[dict[str, Any]]:
    """The problems that the four folder routes give for a good manifest and *files*."""
    folder = {**split_folder(_valid(), {}), **files}
    _, _, problems, _ = studio_checks.join_checked(folder)
    return problems


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_store_counts_each_case_of_the_shared_fixture(case: dict[str, Any]) -> None:
    _, files, _ = join_folder(case["folder"])
    assert files == case["stored"]
    assert store._files_size(files) == case["bytes"]
    assert len([p for p in case["folder"] if not is_manifest_file(p)]) == len(case["stored"])


def test_a_folder_over_the_code_limit_names_the_size_the_limit_and_the_files() -> None:
    """A new line is one byte raw and two bytes as JSON text. So this folder is
    under the limit as raw text, and the store refuses it."""
    screen, tests = "pages/map/index.tsx", "pages/map/tests/big.test.ts"
    files = {screen: SCREEN, tests: "\n" * (LIMIT // 2)}
    assert sum(len(t) for t in files.values()) < LIMIT
    [problem] = _join(files)
    limit = problem["limit"]
    stored = {"screens/map/index.tsx": files[screen], "screens/map/tests/big.test.ts": files[tests]}
    assert limit["bytes"] == store._files_size(stored) > LIMIT
    assert problem["code"] == "limit_exceeded" and limit["part"] == "code"
    assert (limit["max_bytes"], limit["files"], limit["max_files"]) == (LIMIT, 2, 2000)
    assert limit["largest"][0] == {"file": tests, "bytes": LIMIT // 2}
    for part in (f"{limit['bytes']:,}", f"{LIMIT:,}", tests, "also the test files of a page"):
        assert part in problem["message"], part
    detail = routes._folder_refused([problem]).detail
    assert detail["code"] == "limit_exceeded" and detail["limit"] == limit
    assert "code" not in routes._folder_refused([{"message": "x"}]).detail


def test_too_many_files_name_the_count() -> None:
    [problem] = _join({f"pages/map/f{i}.ts": "" for i in range(2001)})
    assert problem["code"] == "limit_exceeded" and problem["limit"]["files"] == 2001
    assert "2,001 code files" in problem["message"] and "2,000 files" in problem["message"]


@pytest.mark.parametrize(("files", "words"), [(1, "holds 1 code file with"), (2, "holds 2 code files with")])
def test_the_text_of_one_file_has_no_plural(files: int, words: str) -> None:
    assert words in source_limit_text("code", 9, 8, files, 2000)


def test_a_manifest_over_its_limit_names_the_size_and_its_files() -> None:
    folder = split_folder(_valid(), {})
    big = json.dumps({"views": ["x" * 2000] * 600})
    folder["data/big.json"] = big
    _, _, problems, _ = studio_checks.join_checked(folder)
    first = problems[0]
    assert first["code"] == "limit_exceeded" and first["limit"]["part"] == "manifest"
    assert first["limit"]["max_bytes"] == store.MAX_MANIFEST_BYTES < first["limit"]["bytes"]
    assert first["limit"]["largest"][0] == {"file": "data/big.json", "bytes": len(big)}
    assert all(is_manifest_file(row["file"]) for row in first["limit"]["largest"])


def test_a_manifest_nested_too_deep_keeps_its_own_problem() -> None:
    """The size read must not turn a problem with a place into a general refusal."""
    folder = split_folder(_valid(), {})
    folder["data/deep.json"] = '{"fields": ' + "[" * 400 + "]" * 400 + "}"
    _, _, problems, _ = studio_checks.join_checked(folder)
    assert problems and "nesting" in problems[0]["message"]


@pytest.mark.parametrize(("body", "line", "column"), [
    ("\ufeffexport const a = 1\n", 1, 1),
    ("const a = 1\nconst b = 'x\ufeff'\n", 2, 13),
])
def test_a_hidden_character_names_its_file_and_line(body: str, line: int, column: int) -> None:
    [problem] = _join({"pages/map/index.tsx": SCREEN, "pages/map/csv.ts": body})
    assert (problem["file"], problem["line"]) == ("pages/map/csv.ts", line)
    assert problem["code"] == "hidden_character"
    assert problem["message"].startswith(f"Column {column} ") and "U+FEFF" in problem["message"]
    assert "const" not in problem["message"]
    # The escape of the same character is plain text, so it passes.
    assert _join({"pages/map/csv.ts": "const b = '\\uFEFF'\n"}) == []


def test_the_files_route_of_the_page_keeps_its_sentence() -> None:
    with pytest.raises(HTTPException) as exc, routes._store_errors():
        store.check_draft_files({"a.ts": "x" * LIMIT})
    assert exc.value.status_code == 422 and exc.value.detail["code"] == "limit_exceeded"


def test_the_kit_folders_are_the_folders_of_the_zip() -> None:
    """The kit does not count its own files. ``samples/`` and each other folder
    of the zip must be in ``KIT_FOLDERS`` of ``codeSize.ts``."""
    source = (ROOT / "workbench/control_plane/src/lib/studio/outsideKit/codeSize.ts").read_text(
        encoding="utf-8")
    named = re.search(r"KIT_FOLDERS = \[([^\]]*)\]", source)
    assert named is not None
    folders = set(re.findall(r'"([a-z]+)"', named.group(1)))
    kit = build_studio_files(code_first=True, maps=True)
    assert folders == {p.split("/")[0] for p in kit if "/" in p}
    # The topic tells the author to keep other files out of each of these folders.
    [told] = re.findall(r"`npm run check` opens none of the folders of this kit: (.*?)\. ", kit["AGENTS.md"].decode()
                        if isinstance(kit["AGENTS.md"], bytes) else kit["AGENTS.md"])
    assert set(re.findall(r"`([a-z]+)/`", told)) == folders
