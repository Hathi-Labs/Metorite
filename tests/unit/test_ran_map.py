"""CIV-33g: the recorder of the files that each test runs, and the shadow report of the map."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_ROOT / "scripts"))

import ran_map  # noqa: E402


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _record(root: Path, *extra: str) -> dict:
    """Run pytest in a small repo that holds a copy of the plugin, and merge its records."""
    _write(root, "scripts/ran_map_plugin.py", (_ROOT / "scripts/ran_map_plugin.py").read_text(encoding="utf-8"))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env |= {"PYTHONPATH": os.pathsep.join([str(root / "scripts"), str(root)]), "SHARD_RAN_DIR": "out"}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "ran_map_plugin", "-p", "no:cacheprovider",
         "--rootdir", str(root), "-c", os.devnull, *extra, "tests/unit"],
        cwd=root, env=env, capture_output=True, text=True, timeout=120, check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Exception ignored" not in done.stderr, done.stderr
    data = ran_map.merge(root / "out")
    data["ran"] = {t: [data["files"][i] for i in ids] for t, ids in data["ran"].items()}
    return data


@pytest.fixture
def small(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    _write(root, "app/shared.py", "def go():\n    return 1\n")
    _write(root, "app/setup.py", "def made():\n    return 2\n\nVALUE = made()\n")
    _write(root, "app/late.py", "def late():\n    return 3\n")
    head = "from app import setup\nfrom app.shared import go\n\n"
    _write(root, "tests/unit/test_one.py", head + "def test_a():\n    assert go()\n\ndef test_b():\n    assert go()\n")
    _write(root, "tests/unit/test_two.py", head + "def test_a():\n    assert go() and setup.VALUE\n")
    _write(root, "tests/unit/test_three.py", head + """
import threading

def test_a():
    from app.late import late
    t = threading.Thread(target=late)
    t.start()
    t.join()
""")
    return root


def test_each_test_file_has_the_files_that_it_ran(small: Path) -> None:
    """`go` runs in two test files, and the second one counts too. A call in a thread counts."""
    got = _record(small)
    assert got["ran"] == {
        "tests/unit/test_one.py": ["app/shared.py"],
        "tests/unit/test_two.py": ["app/shared.py"],
        "tests/unit/test_three.py": ["app/late.py"],
    }
    assert got["child"] == {}


def test_what_runs_in_an_import_does_not_count_and_a_later_call_does(small: Path) -> None:
    """Only the first test file of a process runs an import, so the map must not hold it."""
    _write(small, "app/model.py", "from enum import Enum\n\nclass Mode(Enum):\n    A = 1\n")
    _write(small, "app/deco.py", "def keep(f):\n    return f\n\ndef other():\n    return 1\n")
    _write(small, "app/user.py", "from app.deco import keep\n\n@keep\ndef use():\n    return 1\n")
    for name in ("test_x1", "test_x2"):
        _write(small, f"tests/unit/{name}.py", """
def test_a():
    from app.model import Mode
    from app.user import use
    assert Mode.A and use()
""")
    _write(small, "tests/unit/test_x3.py", """
def test_a():
    import importlib, app.user
    importlib.reload(app.user)
    app.user.keep(1)
""")
    got = _record(small)["ran"]
    assert got["tests/unit/test_x1.py"] == got["tests/unit/test_x2.py"] == ["app/user.py"]
    assert got["tests/unit/test_x3.py"] == ["app/deco.py"], "the call after the import counts"


def test_a_script_that_runs_as_main_counts(small: Path) -> None:
    _write(small, "app/tool.py", "def main():\n    return 1\n\nif __name__ == '__main__':\n    main()\n")
    _write(small, "tests/unit/test_tool.py", """
import runpy

def test_a():
    runpy.run_path("app/tool.py", run_name="__main__")
""")
    assert _record(small)["ran"]["tests/unit/test_tool.py"] == ["app/tool.py"]


def test_the_workers_of_xdist_give_the_same_map(small: Path) -> None:
    pytest.importorskip("xdist")
    alone = _record(small)["ran"]
    for old in (small / "out").iterdir():
        old.unlink()
    assert _record(small, "-n", "2", "--dist", "loadfile")["ran"] == alone


def test_a_child_process_is_named_and_records_nothing(small: Path) -> None:
    _write(small, "tests/unit/test_child.py", """
import os, subprocess, sys

def test_a():
    assert "SHARD_RAN_DIR" not in os.environ
    subprocess.run([sys.executable, "-c", "pass"], check=True)
""")
    got = _record(small)
    assert got["ran"]["tests/unit/test_child.py"] == []
    [name] = got["child"]["tests/unit/test_child.py"]
    assert name not in ran_map.SAFE_CHILD


@pytest.mark.parametrize("call, name", [("os.system('true')", "os.system"), ("os.waitpid(os.fork() or os._exit(0), 0)", "os.fork")])
def test_a_child_with_no_program_is_named_by_its_call(small: Path, call: str, name: str) -> None:
    _write(small, "tests/unit/test_child.py", f"import os\n\ndef test_a():\n    {call}\n")
    assert _record(small)["child"]["tests/unit/test_child.py"] == [name]


def test_the_plugin_does_nothing_when_the_slot_is_taken(small: Path) -> None:
    _write(small, "tests/unit/conftest.py", "")
    _write(small, "scripts/holder.py", 'import sys\nsys.monitoring.use_tool_id(4, "other")\n')
    _write(small, "out/keep.txt", "")
    assert _record(small, "-p", "holder")["ran"] == {}


TESTS = {t: "" for t in ("ran", "not_ran", "new", "child", "fence", "outside")} | {"names": "app/shared.py"}


def _mapped(verdict: dict, changed: tuple[str, ...] = ("app/shared.py",)) -> set[str]:
    ran = {t: set() for t in TESTS if t != "new"} | {"ran": {"app/shared.py"}, "outside": {"app/shared.py"}}
    ran["elsewhere"] = {"app/other.py"}
    return ran_map.with_map(list(changed), verdict, ran, {"child"}, TESTS, {"fence"})


def test_the_map_drops_only_a_test_that_the_import_graph_picked() -> None:
    picked = {"full": False, "reasons": [], "files": sorted(set(TESTS) - {"outside"})}
    assert _mapped(picked) == set(TESTS) - {"not_ran"}
    assert "not_ran" in _mapped(picked, ("app/shared.py", "not_ran")), "a changed test file runs"


@pytest.mark.parametrize("path", [
    "infra/postgres/99_x.sql", "app/no_function.py", "packages/acb_common/acb_common/x.schema.json",
])
def test_the_pick_of_the_gate_stays_when_the_map_is_blind(path: str) -> None:
    """The recorder names no migration, no data file and no module without a function."""
    picked = {"full": False, "reasons": [], "files": ["not_ran", "ran"]}
    assert _mapped(picked, ("app/shared.py", path)) == {"not_ran", "ran", "outside"}
    assert "not_ran" not in _mapped(picked, ("app/shared.py", "docs/x.md", "tests/unit/test_x.py"))


def test_the_map_answers_a_full_run_of_the_import_graph_and_no_other() -> None:
    graph = "acb_common.x: 2927 test files load it, more than 680 (20% of the test files)"
    assert _mapped({"full": True, "files": [], "reasons": [graph]}) == set(TESTS) - {"not_ran"}
    assert _mapped({"full": True, "files": [], "reasons": [graph, "uv.lock: shared config"]}) == set(TESTS)


def test_the_words_of_the_full_reasons_are_the_ones_of_the_gate() -> None:
    import affected_tests as sel

    source = Path(sel.__file__).read_text(encoding="utf-8")
    assert "test files import it, more than" in source and "test files load it, more than" in source


def test_merge_writes_one_map(tmp_path: Path) -> None:
    _write(tmp_path, "a/ran-x-1.json", json.dumps({"ran": {"t1": ["b.py"], "t2": []}, "child": {}}))
    _write(tmp_path, "b/ran-x-2.json", json.dumps({"ran": {"t1": ["a.py"]}, "child": {"t1": ["git"]}}))
    # A shadow must not turn a green run red: a broken record is left out.
    for i, bad in enumerate(['{"ran": {}}{', "[]", '{"ran": {"t9": ["z.py"]}}', '{"ran": {"t9": 3}, "child": {}}', ""]):
        _write(tmp_path, f"b/ran-bad-{i}.json", bad)
    assert ran_map.main(["merge", "--records", str(tmp_path), "--out", str(tmp_path / "map.json")]) == 0
    got = json.loads((tmp_path / "map.json").read_text(encoding="utf-8"))
    assert got == {"files": ["a.py", "b.py"], "ran": {"t1": [0, 1], "t2": []}, "child": {"t1": ["git"]}}
    assert ran_map.load(tmp_path / "map.json") == ({"t1": {"a.py", "b.py"}, "t2": set()}, set())


def test_a_full_run_of_pr_check_records_and_keeps_the_map() -> None:
    import yaml

    jobs = yaml.safe_load((_ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))["jobs"]
    run = next(s["run"] for s in jobs["test"]["steps"] if s.get("name") == "Run unit tests (this shard)")
    line = next(ln for ln in run.splitlines() if "-p ran_map_plugin" in ln)
    assert line.strip().startswith("if $PRESPLIT; then"), "a selection records nothing"
    assert 'SHARD_RAN_DIR="$PWD/junit"' in line, "the junit folder is what the shard uploads"
    steps = jobs["unit-tests"]["steps"]
    at = next(i for i, s in enumerate(steps) if "ran_map.py merge" in s.get("run", ""))
    full = "${{ needs.changes.result == 'success' && needs.changes.outputs.full == 'true' }}"
    assert steps[at]["if"] == steps[at + 1]["if"] == full
    assert steps[at + 1]["with"]["name"] == "ran-map"
    assert steps[at]["continue-on-error"] is steps[at + 1]["continue-on-error"] is True


def test_two_shards_with_one_host_name_and_one_process_id_keep_both_records(tmp_path, monkeypatch) -> None:
    """The machines of GitHub share one host name, and the shards put their records in one folder."""
    import ran_map_plugin as plugin

    monkeypatch.setattr(sys.monitoring, "set_events", lambda *a: None)
    monkeypatch.setattr(sys.monitoring, "free_tool_id", lambda *a: None)
    for _ in range(2):
        monkeypatch.setattr(plugin, "_folder", tmp_path)
        plugin.pytest_unconfigure(None)
    assert len(list(tmp_path.glob("ran-*.json"))) == 2
