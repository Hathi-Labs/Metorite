"""The listing helper of the tests refuses a folder of the repository (task 4037)."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import pytest

from tests.unit._own_files import _REPO, committed, entries, files_below


@pytest.mark.parametrize("folder", [_REPO, _REPO / "scripts", _REPO.parent, Path(_REPO.anchor)])
def test_a_folder_of_the_repository_is_refused(folder: Path) -> None:
    for call in (entries, files_below, lambda f: committed(f, "HEAD")):
        with pytest.raises(ValueError, match="not a folder of the test"):
            call(folder)


def test_a_link_to_the_repository_is_refused(tmp_path: Path) -> None:
    (tmp_path / "link").symlink_to(_REPO / "scripts", target_is_directory=True)
    with pytest.raises(ValueError, match="not a folder of the test"):
        files_below(tmp_path / "link")


def _split_paths(body: str, tracked: dict[str, list[str]]) -> list[str]:
    """Each tracked file, not Python, that *body* names only by the end of its path."""
    out = set()
    for node in ast.walk(ast.parse(body)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            name = node.value.rsplit("/", 1)[-1]
            hits = [f for f in tracked.get(name, ()) if f.endswith("/" + node.value.lstrip("/"))]
            if len(hits) == 1 and not name.endswith(".py") and hits[0] not in body:
                out |= {f"{hits[0]} (line {node.lineno})"}
    return sorted(out)


def test_each_user_spells_the_files_that_it_reads_in_full() -> None:
    """The picker finds a test of a script by the full path in its text. A user of
    the helper is no scanner, so nothing else picks it (PR 4911 review)."""
    done = subprocess.run(
        ["git", "-C", str(_REPO), "ls-files"], capture_output=True, encoding="utf-8", check=True, timeout=60
    )
    tracked: dict[str, list[str]] = {}
    for path in done.stdout.splitlines():
        tracked.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    users = 0
    for test in sorted((_REPO / "tests/unit").glob("test_*.py")):
        body = test.read_text(encoding="utf-8")
        if "from tests.unit._own_files import" in body and test.name != Path(__file__).name:
            users += 1
            assert _split_paths(body, tracked) == [], f"{test.name}: write each path in one string"
    assert users >= 9
    sample = 'T = (HOME / "merge_bot.sh").read_text()'
    assert _split_paths(sample, tracked) == ["scripts/home_server/merge_bot.sh (line 1)"]


def test_it_lists_what_the_test_made(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.txt").write_text("x", encoding="utf-8")
    assert entries(tmp_path) == [tmp_path / "a"]
    assert files_below(tmp_path) == files_below(tmp_path, "*.txt") == [tmp_path / "a" / "x.txt"]
    assert files_below(tmp_path, "*.md") == []
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.test"]
    for step in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"]):
        subprocess.run([*git, *step], check=True, capture_output=True, timeout=60)
    assert committed(tmp_path, "HEAD") == ["a/x.txt"]
