"""The merge check picks tests with the run map (CIV-33g, task 6878)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_ROOT / "scripts"))

import affected_tests as at  # noqa: E402
import premerge_map as pm  # noqa: E402
import premerge_select as ps  # noqa: E402
import ran_map  # noqa: E402

_MOD = "import os\nLIMIT = 3\n\ndef go(a):\n    return a\n\nclass Box:\n    size = 1\n    def get(self):\n        return 1\n"


@pytest.mark.parametrize("old,new,seen", [
    ("return a\n", "return a + 1\n", False),
    ("def go(a)", "def go(a, b=2)", False),
    ("        return 1", "        return 2", False),
    ("LIMIT = 3\n", "LIMIT = 3\nOTHER = 4\n", False),
    ("import os\n", '"""Words."""\nimport os\nimport re\n', False),
    ("class Box", "def new():\n    return 1\n\nclass Box", False),
    ("LIMIT = 3", "LIMIT = 4", True),
    ("size = 1", "size = 2", True),
    ("def go", "@cache\ndef go", True),
    ("import os\n", "", True),
    ("def go(a):\n    return a\n", "", True),
    ("class Box", "@route\ndef new():\n    return 1\n\nclass Box", True),
    ("class Box", "LIMIT = 9\n\nclass Box", True),
    ("def go(a)", "def go(a", True),
])
def test_only_a_change_that_an_importer_can_see_counts(old, new, seen):
    assert old in _MOD
    assert pm.runs_on_import(_MOD, _MOD.replace(old, new, 1)) is seen


def test_a_byte_order_mark_is_no_syntax_error():
    assert pm.runs_on_import("\ufeffA = 1\n", "\ufeffA = 1\nB = 2\n") is False


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=root, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch):
    """A repo of two modules and a test for each case. `change` gives what is left of a pick of
    every test, after a commit that writes these files."""
    root = tmp_path / "repo"
    files = {
        "evals/__init__.py": "",
        "evals/low.py": _LOW,
        "evals/high.py": "from evals.low import LIMIT\n\ndef high():\n    return LIMIT\n",
        "tests/unit/test_low.py": "from evals.low import low\n",
        "tests/unit/test_high.py": "from evals.high import high\n",
        "tests/unit/test_loads.py": "import evals.low\nimport evals.high\n",
        "tests/unit/test_names.py": "WHERE = 'evals/low.py'\n",
        "tests/unit/test_child.py": "",
        "tests/unit/test_new.py": "",
        "tests/unit/test_fence.py": "",
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q", "-b", "trunk")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    monkeypatch.setattr(at, "_safety_fences", lambda root: ["tests/unit/test_fence.py"])
    every = {t.relative_to(root).as_posix() for t in (root / "tests/unit").iterdir()}
    ran = {t: set() for t in every if t != "tests/unit/test_new.py"}
    ran |= {"tests/unit/test_low.py": {"evals/low.py"}, "tests/unit/test_high.py": {"evals/high.py"}}

    def change(files: dict[str, str], picked: set[str] = frozenset(every)) -> set[str]:
        for rel, text in files.items():
            (root / rel).write_text(text, encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "two")
        got = pm.narrow(set(picked), list(files), ran, {"tests/unit/test_child.py"}, ("HEAD~1", "HEAD"), root)
        return {Path(t).stem.removeprefix("test_") for t in got}

    return change


_LOW = "LIMIT = 3\n\ndef low():\n    return 1\n"
#: These stay for each change: a child process, no record, a safety fence, a test with the path.
_STAY = {"child", "new", "fence", "names"}


def test_a_test_that_only_imports_the_changed_function_goes(repo):
    assert repo({"evals/low.py": _LOW.replace("return 1", "return 2")}) == _STAY | {"low"}


def test_a_constant_keeps_the_tests_that_ran_an_importer(repo):
    assert repo({"evals/low.py": _LOW.replace("LIMIT = 3", "LIMIT = 4")}) == _STAY | {"low", "high"}


def test_the_map_never_adds_a_test(repo):
    assert repo({"evals/low.py": _LOW.replace("return 1", "return 2")}, {"tests/unit/test_loads.py"}) == set()


def test_the_gate_answers_for_a_file_that_the_map_does_not_know(repo):
    got = repo({"evals/low.py": _LOW.replace("return 1", "return 2"), "tests/unit/test_loads.py": "import evals.low\n"})
    assert got == _STAY | {"low", "loads"}


@pytest.mark.parametrize("files", [
    {"evals/other.py": "def other():\n    return 1\n"},
    {"evals/low.py": _LOW + "# new\n", "tests/unit/conftest.py": "# new\n"},
])
def test_a_change_that_the_map_cannot_judge_takes_nothing_out(repo, files):
    assert repo(files) == _STAY | {"low", "high", "loads"}


@pytest.fixture
def picker(monkeypatch, tmp_path):
    """Run the picker for a change of a.py and of b.py. The gate picks one.py and two.py for both,
    and every test for full.py."""
    monkeypatch.setattr(ps, "_MAP", None)
    monkeypatch.setattr(ps, "_REFS", {})
    monkeypatch.setattr(
        ps, "_reach", lambda files, root=None, *, src_only=False: ({"tests/unit/one.py", "tests/unit/two.py"}, "full.py" in files))
    path = tmp_path / "map.json"

    def run(capfd, *args: str, main: str = "b.py", data: str = '{"files": ["a.py"], "ran": {"t": [0]}, "child": {}}'):
        (tmp_path / "pr").write_text("a.py\n", encoding="utf-8")
        (tmp_path / "main").write_text(main + "\n", encoding="utf-8")
        path.write_text(data, encoding="utf-8")
        assert ps.main(["--pr", str(tmp_path / "pr"), "--main", str(tmp_path / "main"), *args]) == 0
        out, err = capfd.readouterr()
        return out.split(), err

    run.args = ("--ran-map", str(path), "--pr-refs", "a", "b", "--main-refs", "a", "c")
    return run


_BOTH = ["tests/unit/one.py", "tests/unit/two.py"]


def test_the_map_narrows_each_side_with_its_own_commits(picker, monkeypatch, capfd):
    def narrow(picked, files, ran, child, refs, root):
        assert picked == set(_BOTH) and ran == {"t": {"a.py"}}
        return picked - {{("a", "b"): "tests/unit/one.py", ("a", "c"): "tests/unit/two.py"}[refs]}

    monkeypatch.setattr(pm, "narrow", narrow)
    assert picker(capfd, *picker.args)[0] == []


def test_a_side_that_is_every_test_is_not_narrowed(picker, monkeypatch, capfd):
    monkeypatch.setattr(pm, "narrow", lambda picked, files, *a: {"tests/unit/one.py"} if files == ["a.py"] else 1 / 0)
    assert picker(capfd, *picker.args, main="full.py") == (["tests/unit/one.py"], "")


def test_a_map_that_cannot_be_read_leaves_the_pick_to_the_gate(picker, capfd):
    out, err = picker(capfd, *picker.args, data="no map")
    assert out == _BOTH and "cannot be read" in err


def test_a_fault_in_the_map_leaves_the_pick_to_the_gate(picker, monkeypatch, capfd):
    monkeypatch.setattr(pm, "narrow", lambda *a: 1 / 0)
    out, err = picker(capfd, *picker.args)
    assert out == _BOTH and "the gate picks" in err


def test_with_no_map_the_pick_is_that_of_the_gate(picker, capfd):
    assert picker(capfd) == (_BOTH, "")


def _artifact(number: int, day: str, **over) -> dict:
    run = {"repository_id": 1, "head_repository_id": over.pop("fork", 1)}
    return {"id": number, "created_at": f"2026-12-{day}T10:00:00Z", "expired": False, "workflow_run": run, **over}


def _serve(monkeypatch, artifacts: list[dict]) -> list[int]:
    """Each artifact holds one test that ran the file `<id>.py`."""
    read = []

    def gh(path: str) -> bytes:
        if "?" in path:
            return json.dumps({"artifacts": artifacts}).encode()
        number = path.split("/")[-2]
        read.append(int(number))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("ran_map.json", json.dumps({"files": [f"{number}.py"], "ran": {"t": [0]}, "child": {"t": ["git"]}}))
        return out.getvalue()

    monkeypatch.setattr(ran_map, "_gh", gh)
    return read


_NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)


def test_fetch_joins_the_three_newest_maps_of_this_repo(monkeypatch):
    read = _serve(monkeypatch, [_artifact(1, "23"), _artifact(2, "24"), _artifact(3, "25"), _artifact(4, "26"),
                                _artifact(5, "26", fork=9), _artifact(6, "26", expired=True)])
    data = ran_map.fetch(_NOW)
    assert read == [4, 3, 2]
    assert [data["files"][i] for i in data["ran"]["t"]] == ["2.py", "3.py", "4.py"]


def test_fetch_takes_no_old_map(monkeypatch):
    read = _serve(monkeypatch, [_artifact(1, "20")])
    with pytest.raises(SystemExit, match="no run map"):
        ran_map.fetch(_NOW)
    assert read == []
