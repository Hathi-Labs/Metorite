"""CIV-20 slice 3: INDEX.md merges with the union driver, and no row repeats.

The union driver keeps both sides of a clash, so a second row for one spec
could slip in. The first test is the fence for that.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "project-docs" / "INDEX.md"
# The first cell of a table row is its key. A row can name more than one spec,
# so the key is the whole cell and not one file name (task 4539).
ROW = re.compile(r"^\|([^|]*)\|")


def _key(line: str) -> str | None:
    m = ROW.match(line)
    if not m:
        return None
    cell = m.group(1).replace("*", "").replace("`", "").strip()
    if not cell or cell == "Spec" or set(cell) <= {"-", ":"}:
        return None
    return cell


def _repeats(text: str) -> dict[str, list[int]]:
    seen: dict[str, list[int]] = {}
    section = ""
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            section = line
        key = _key(line)
        if key:
            seen.setdefault(f"{section}|{key}", []).append(n)
    return {k: v for k, v in seen.items() if len(v) > 1}


def test_no_spec_is_listed_twice_in_a_table_section():
    dups = _repeats(INDEX.read_text(encoding="utf-8"))
    assert not dups, f"a spec row repeats in one section (union merge?): {dups}"


def test_a_repeated_row_with_two_specs_is_found():
    row = "| `specs/a.md` · `specs/b.md` | WS-1 |"
    assert _repeats(f"## ACTIVE\n{row}\n{row}\n")
    assert not _repeats(f"## ACTIVE\n{row}\n## DEFERRED\n{row}\n")


def test_the_attribute_names_the_index():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "project-docs/INDEX.md merge=union" in text


def _git(cwd, *a, check=True):
    return subprocess.run(["git", *a], cwd=cwd, check=check, capture_output=True, text=True)


def test_two_branches_that_append_a_row_merge_without_a_conflict(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@x.io"), ("user.name", "t")):
        _git(tmp_path, "config", k, v)
    idx = tmp_path / "project-docs" / "INDEX.md"
    idx.parent.mkdir()
    (tmp_path / ".gitattributes").write_text("project-docs/INDEX.md merge=union\n", encoding="utf-8")
    idx.write_text("| a.md |\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    for name in ("b.md", "c.md"):
        _git(tmp_path, "checkout", "-q", "-b", name[0], "main")
        idx.write_text(f"| a.md |\n| {name} |\n", encoding="utf-8")
        _git(tmp_path, "commit", "-qam", name)
    r = _git(tmp_path, "merge", "-q", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    rows = idx.read_text(encoding="utf-8").split("\n")
    assert "| b.md |" in rows and "| c.md |" in rows
