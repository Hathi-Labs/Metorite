"""CIV-33f (task 6838): a pull request leaves out a scan test that reads nothing it changed.

``tests/scan_map.json`` holds what each scan test read when ``scripts/scan_map.py`` ran it
alone. A wrong "leave out" lets red code merge, so most cases here prove that the rule FAILS
OPEN: with any doubt, the scanner runs.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
import affected_tests as sel  # noqa: E402
import scan_map  # noqa: E402

SCANNER = "tests/unit/test_scan_src.py"
SCANNER_BODY = 'from pathlib import Path\n\ndef test_a():\n    assert list(Path("src").rglob("*.py"))\n'


def _write(root: Path, path: str, body: str = "X = 1\n") -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(body, encoding="utf-8")


def _entry(root: Path, **over) -> dict:
    sources = over.pop("sources", [SCANNER])
    return {"scan": ["src"], "files": ["lib/one.py"], "loads": ["mods"], "sources": sources,
            "sig": sel.scan_signature(sources, root), **over}


def _save(root: Path, entries: object) -> None:
    _write(root, sel.SCAN_MAP, json.dumps(entries))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _write(tmp_path, SCANNER, SCANNER_BODY)
    _write(tmp_path, "src/a.py")
    _write(tmp_path, "lib/one.py")
    _write(tmp_path, "lib/two.py")
    _write(tmp_path, "srcs/a.py")
    _write(tmp_path, "mods/router.py")
    _write(tmp_path, "mods/new.py")
    _write(tmp_path, "mods/deep/x.py")
    _write(tmp_path, "mods/notes.md")
    _write(tmp_path, "src/new/deep.py")
    _write(tmp_path, "scripts/scan_map.py")
    _write(tmp_path, "scripts/scan_map_plugin.py")
    _write(tmp_path, "tests/unit/_helper.py")
    _write(tmp_path, "tests/unit/test_leaf.py", "def test_x(): pass\n")
    _save(tmp_path, {SCANNER: _entry(tmp_path)})
    return tmp_path


def _left_out(root: Path, *changed: str) -> bool:
    return sel.scanners_not_reached({SCANNER}, list(changed), root) == {SCANNER}


# ── The rule ────────────────────────────────────────────────────────────────


def test_a_scanner_that_reads_nothing_of_the_change_is_left_out(repo):
    assert _left_out(repo, "lib/two.py")
    assert _left_out(repo, "tests/unit/test_leaf.py", "srcs/a.py")
    assert _left_out(repo, "mods/deep/x.py", "mods/notes.md"), "only the Python files beside a loaded module"


@pytest.mark.parametrize("changed", [
    "src/a.py", "src/new/deep.py", "lib/one.py", "mods/router.py", "mods/new.py", SCANNER])
def test_a_scanner_runs_when_the_change_is_in_what_it_read(repo, changed):
    assert not _left_out(repo, "lib/two.py", changed)


def test_a_scanner_that_lists_the_repo_root_always_runs(repo):
    _save(repo, {SCANNER: _entry(repo, scan=["."])})
    assert not _left_out(repo, "lib/two.py")


@pytest.mark.parametrize("path", [sel.SCAN_MAP, "scripts/scan_map.py", "scripts/scan_map_plugin.py"])
def test_a_change_to_the_map_or_its_maker_leaves_out_nothing(repo, path):
    assert not _left_out(repo, "lib/two.py", path)


def test_a_deleted_file_leaves_out_nothing(repo):
    """A test can ask if a file exists, and the recorder cannot see that."""
    (repo / "lib/two.py").unlink()
    assert not _left_out(repo, "lib/two.py")
    assert _left_out(repo, "srcs/a.py")


def test_no_entry_runs(repo):
    _save(repo, {})
    assert not _left_out(repo, "lib/two.py")


def test_no_map_and_a_broken_map_run(repo):
    for body in ("{", "[]", "null", ""):
        (repo / sel.SCAN_MAP).write_text(body, encoding="utf-8")
        assert not _left_out(repo, "lib/two.py"), body
    (repo / sel.SCAN_MAP).unlink()
    assert not _left_out(repo, "lib/two.py")


def test_an_edited_scanner_or_an_edited_helper_of_it_runs(repo):
    _save(repo, {SCANNER: _entry(repo, sources=[SCANNER, "tests/unit/_helper.py"])})
    assert _left_out(repo, "lib/two.py")
    _write(repo, "tests/unit/_helper.py", "X = 2\n")
    assert not _left_out(repo, "lib/two.py")
    _save(repo, {SCANNER: _entry(repo)})
    _write(repo, SCANNER, SCANNER_BODY.replace("src", "lib"))
    assert not _left_out(repo, "lib/two.py")


def test_a_source_that_is_gone_runs(repo):
    _save(repo, {SCANNER: _entry(repo, sources=[SCANNER, "tests/unit/_helper.py"])})
    (repo / "tests/unit/_helper.py").unlink()
    assert not _left_out(repo, "lib/two.py")


@pytest.mark.parametrize("over", [
    {"scan": None}, {"scan": "lib"}, {"files": None}, {"scan": [1]}, {"loads": None}, {"sig": None}, {"sources": []},
])
def test_an_entry_of_another_shape_runs(repo, over):
    _save(repo, {SCANNER: _entry(repo, **over)})
    assert not _left_out(repo, "lib/two.py")


def test_an_entry_that_is_no_object_runs(repo):
    for value in (None, [], "src", 3):
        _save(repo, {SCANNER: value})
        assert not _left_out(repo, "lib/two.py")


def test_line_ends_do_not_change_the_signature(repo):
    (repo / SCANNER).write_bytes(SCANNER_BODY.replace("\n", "\r\n").encode())
    assert _left_out(repo, "lib/two.py")


# ── The gate ────────────────────────────────────────────────────────────────


def test_the_gate_uses_the_map_and_keeps_each_safety_fence(repo, monkeypatch):
    monkeypatch.setattr(sel, "_safety_fences", lambda root: [])
    assert SCANNER not in sel.gate(["lib/two.py"], repo)["files"]
    assert SCANNER in sel.gate(["src/a.py"], repo)["files"]
    monkeypatch.setattr(sel, "_safety_fences", lambda root: [SCANNER])
    assert SCANNER in sel.gate(["lib/two.py"], repo)["files"]


# ── The measurement ─────────────────────────────────────────────────────────


def _seen(**over) -> dict:
    return {"folders": ["src", "src/deep"], "files": ["src/a.py", "lib/one.py"], "sources": [], "written": [],
            "loads": ["mods/router.py"], "child": False, "outcomes": {"passed": 1}, **over}


def test_an_entry_keeps_the_top_folders_and_the_files_outside_them(repo):
    assert scan_map.entry(SCANNER, _seen(), repo) == _entry(repo)


def test_an_entry_goes_old_when_a_helper_with_the_folder_list_changes(repo):
    """The helper only holds the list, and another helper names it. Neither lists a folder."""
    _write(repo, "tests/unit/_roots.py", 'ROOTS = ["src"]\n')
    _write(repo, "tests/unit/_helper.py", "from _roots import ROOTS\n")
    _write(repo, SCANNER, SCANNER_BODY + "import _helper\n")
    got = scan_map.entry(SCANNER, _seen(), repo)
    assert got is not None and got["sources"] == ["tests/unit/_helper.py", "tests/unit/_roots.py", SCANNER]
    _save(repo, {SCANNER: got})
    assert _left_out(repo, "lib/two.py")
    _write(repo, "tests/unit/_roots.py", 'ROOTS = ["src", "lib"]\n')
    assert not _left_out(repo, "lib/two.py")


def test_a_script_counts_by_a_string_and_not_by_a_comment(repo):
    """A docstring named affected_tests.py, and that one name tied 47 entries to eleven scripts."""
    _write(repo, "scripts/tool.py")
    _write(repo, SCANNER, SCANNER_BODY + 'P = "scripts/tool.py"\n# see scan_map.py\n')
    assert scan_map.entry(SCANNER, _seen(), repo)["sources"] == ["scripts/tool.py", SCANNER]


def test_a_module_that_only_the_test_loads_counts_as_read(repo):
    """test_app_door_coverage.py loads a router by its name in a manifest and checks its routes.
    No import rule sees that, and the test opens no file of the router (review of PR 5101)."""
    seen = _seen(loads=["core/log.py", "mods/router.py", "tests/unit/_helper.py"])
    got = scan_map.entry(SCANNER, seen, repo, {"loads": ["core/log.py"], "files": []})
    assert got is not None and got["loads"] == ["mods"]
    assert scan_map.entry(SCANNER, seen, repo)["loads"] == ["core", "mods"], "with no baseline, each load counts"


def test_an_entry_goes_old_with_a_test_module_or_a_data_file_that_it_uses(repo):
    """test_crm_mirror_readonly_scan.py takes its folders from test_crm_mirror_readonly.py."""
    _write(repo, "lib/list.json", "[]")
    seen = _seen(loads=["tests/unit/test_leaf.py"], files=["lib/list.json", "lib/gone.json", "lib/all.toml"])
    _write(repo, "lib/all.toml", "")
    base = {"loads": [], "files": ["lib/all.toml"]}
    got = scan_map.entry(SCANNER, seen, repo, base)
    assert got is not None and got["sources"] == ["lib/list.json", "tests/unit/test_leaf.py", SCANNER]
    for source in ("lib/list.json", "tests/unit/test_leaf.py"):
        _save(repo, {SCANNER: scan_map.entry(SCANNER, seen, repo, base)})
        assert _left_out(repo, "lib/two.py")
        _write(repo, source, "[1]\n")
        assert not _left_out(repo, "lib/two.py")


@pytest.mark.parametrize("where", ["loads", "sources"])
def test_a_name_that_is_no_file_is_no_source(repo, where):
    """exec(compile(text, "tests/unit/fake.py", "exec")) runs a name with no file behind it."""
    got = scan_map.entry(SCANNER, _seen(**{where: ["tests/unit/fake.py", "tests/unit/test_leaf.py"]}), repo)
    assert got is not None and got["sources"] == ["tests/unit/test_leaf.py", SCANNER]


def test_the_baseline_only_shrinks_and_the_kept_entries_get_what_left_it(repo):
    have = {SCANNER: _entry(repo), scan_map.BASELINE: {"loads": ["core/a.py", "old/b.py"], "files": []}}
    other = "tests/unit/test_leaf.py"
    got = scan_map.merged(have, {other: _seen(loads=["core/a.py", "mods/router.py"])}, repo)
    assert got[scan_map.BASELINE]["loads"] == ["core/a.py"]
    assert got[SCANNER]["loads"] == ["mods", "old"] and got[other]["loads"] == ["mods"]
    # A test that did not finish loaded too little to say what every test loads.
    bad = scan_map.merged(have, {other: _seen(loads=[], outcomes={"failed": 1})}, repo)
    assert bad == have


def test_a_few_records_make_no_baseline(repo, monkeypatch):
    seen = _seen(loads=["core/a.py", "mods/router.py"])
    few = scan_map.merged({SCANNER: _entry(repo)}, {SCANNER: seen}, repo)
    assert few[SCANNER]["loads"] == ["core", "mods"] and few[scan_map.BASELINE]["loads"] == []
    monkeypatch.setattr(scan_map, "MANY", 2)
    two = {SCANNER: seen, "tests/unit/test_leaf.py": _seen(loads=["core/a.py"])}
    assert scan_map.merged({}, two, repo)[SCANNER]["loads"] == ["mods"]


def test_a_file_that_the_test_made_and_removed_is_left_out(repo):
    seen = _seen(files=["lib/one.py", "lib/soon.json", "x.tmp"], written=["x.tmp", "lib/one.py"])
    got = scan_map.entry(SCANNER, seen, repo)
    assert got is not None and got["files"] == ["lib/one.py", "lib/soon.json"]


@pytest.mark.parametrize("over", [
    {"outcomes": {}}, {"outcomes": {"skipped": 1}}, {"outcomes": {"passed": 3, "skipped": 1}},
    {"outcomes": {"passed": 3, "failed": 1}}, {"outcomes": {"passed": 1, "collect-failed": 1}},
])
def test_a_run_that_proves_too_little_gives_no_entry(repo, over):
    """A skipped R8 test lists nothing."""
    assert scan_map.entry(SCANNER, _seen(**over), repo) is None
    assert scan_map.entry(SCANNER, _seen(**over, child=True), repo) is None


def test_a_scanner_that_starts_a_process_always_runs(repo):
    """The child reads where no hook sees it, so the entry is the whole repo."""
    got = scan_map.entry(SCANNER, _seen(child=True), repo)
    assert got is not None and got["scan"] == ["."]
    _save(repo, {SCANNER: got})
    assert not _left_out(repo, "lib/two.py")


@pytest.fixture
def tool(repo, monkeypatch):
    """The command on the small repo, with a measurement that only notes its calls."""
    calls: list[str] = []
    other = "tests/unit/test_scan_db.py"
    _write(repo, other, SCANNER_BODY + "_DB" + "_GATE = 1\n")
    _save(repo, {SCANNER: _entry(repo), scan_map.BASELINE: {"loads": [], "files": []}})
    new = _seen(folders=["lib"], files=[])
    monkeypatch.setattr(scan_map, "ROOT", repo)
    monkeypatch.setattr(sel, "scanning_tests", lambda tests: {SCANNER, other})
    monkeypatch.setattr(scan_map.affected_tests, "scan_map", lambda root: json.loads((repo / sel.SCAN_MAP).read_text()))
    monkeypatch.setattr(scan_map, "measure", lambda t, limit: (calls.append(t), new)[1])
    for v in scan_map.DB_VARS:
        monkeypatch.delenv(v, raising=False)

    def run(*argv: str) -> tuple[list[str], dict]:
        calls.clear()
        assert scan_map.main(list(argv)) == 0
        saved = json.loads((repo / sel.SCAN_MAP).read_text(encoding="utf-8"))
        assert saved.pop(scan_map.BASELINE) == {"loads": [], "files": []}
        return list(calls), saved

    return run, other


def test_the_command_measures_only_what_is_missing_or_old(tool, repo, monkeypatch):
    run, other = tool
    assert run() == ([], {SCANNER: _entry(repo)}), "the R8 scanner waits for a database"
    assert run("--check")[0] == []
    _write(repo, SCANNER, SCANNER_BODY + "# edited\n")
    calls, saved = run()
    assert calls == [SCANNER] and saved[SCANNER]["scan"] == ["lib"]
    for v in scan_map.DB_VARS:
        monkeypatch.setenv(v, "postgresql://x")
    assert run("--all")[0] == [other, SCANNER]


def test_no_time_left_keeps_a_good_entry(tool, repo):
    run, _ = tool
    assert run("--all", "--minutes", "0.0000001") == ([], {SCANNER: _entry(repo)})


def test_the_nightly_refresh_saves_the_map_and_survives_a_failure(monkeypatch):
    import refresh_test_durations as nightly

    src = (_ROOT / "scripts/refresh_test_durations.py").read_text(encoding="utf-8")
    assert '"tests/scan_map.json")\n    git("commit"' in src and "{refresh_scan_map()}" in src

    def fails(*a, **k):
        raise subprocess.TimeoutExpired("uv", 600)

    monkeypatch.setattr(nightly.subprocess, "run", fails)
    assert nightly.refresh_scan_map() == "tests/scan_map.json was not refreshed: TimeoutExpired"


def _record(root: Path, body: str) -> dict:
    _write(root, "tests/unit/test_probe.py", body)
    out = root.parent / "seen.json"
    env = {**os.environ, "PYTHONPATH": str(_ROOT / "scripts")}
    env.pop("PYTEST_ADDOPTS", None)
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "scan_map_plugin", "-p", "no:cacheprovider",
         "--rootdir", str(root), "-c", os.devnull, f"--scan-map-out={out}", "tests/unit/test_probe.py"],
        cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=240)
    assert out.is_file(), done.stdout + done.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def test_the_recorder_sees_a_listing_and_a_read_through_a_helper(tmp_path):
    root = tmp_path / "repo"
    for p in ("src/deep/a.py", "lib/one.py", "lib/two.py", "pkg/mod.py", "data/x.json"):
        _write(root, p)
    _write(root, "tests/unit/_look.py",
           'import os\nfrom pathlib import Path\n\ndef look():\n    list(os.walk("src"))\n'
           '    Path("lib/one.py").read_text()\n    Path("data/x.json").read_text()\n'
           '    Path("data/made.txt").write_text("")\n'
           '    fd = os.open("fdir", os.O_RDONLY)\n    os.listdir(fd)\n    os.close(fd)\n'
           '    fd = os.open("only_open", os.O_RDONLY)\n    os.close(os.open("in.txt", os.O_RDONLY, dir_fd=fd))\n')
    (root / "fdir").mkdir()
    _write(root, "only_open/in.txt")
    seen = _record(root, 'import sys\nsys.path[:0] = ["tests/unit", "."]\nimport _look\nimport pkg.mod\n\n'
                         'def test_a():\n    _look.look()\n')
    assert seen["outcomes"] == {"passed": 1} and seen["child"] is False
    assert seen["written"] == ["data/made.txt"]
    assert seen["folders"] == ["fdir", "only_open", "src", "src/deep"], "two of them by a descriptor"
    # An import is not a read, and lib/two.py was not opened. in.txt comes with its folder.
    assert seen["files"] == ["data/x.json", "in.txt", "lib/one.py"]
    assert seen["sources"] == ["tests/unit/_look.py", "tests/unit/test_probe.py"]
    assert {"pkg/mod.py", "tests/unit/_look.py"} <= set(seen["loads"]), "but it is a load"


def test_the_recorder_sees_what_is_not_there_a_worker_thread_and_a_file_run_by_path(tmp_path):
    """test_tally_bridge_run5.py asserts that a fixture does not exist. A new fixture turns it
    red, and the first map left it out (verifier of PR 5101)."""
    root = tmp_path / "repo"
    _write(root, "src/a.py")
    _write(root, "lib/one.py")
    _write(root, "apps/agents.py")
    seen = _record(root, """
import asyncio, os, importlib.util
from pathlib import Path

def test_a():
    assert not Path("fixtures/R03b.xml").exists() and not os.path.isdir("nowhere")
    assert not os.access("no_access.txt", os.R_OK) and Path("lib/one.py").exists()
    async def look():
        await asyncio.to_thread(os.listdir, "src")
        await asyncio.to_thread(Path("lib/one.py").read_text)
    asyncio.run(look())
    spec = importlib.util.spec_from_file_location("x", "apps/agents.py")
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
""")
    assert seen["outcomes"] == {"passed": 1}
    assert seen["files"] == ["fixtures/R03b.xml", "lib/one.py", "no_access.txt", "nowhere"]
    assert seen["folders"] == ["src"] and "apps/agents.py" in seen["loads"]


def test_the_recorder_sees_a_glob_with_no_wildcard_that_finds_nothing(tmp_path):
    """Python 3.13 asks for the path. Python 3.12 lists the folder. A new file hits both."""
    root = tmp_path / "repo"
    _write(root, "lib/one.py")
    seen = _record(root, """
from pathlib import Path

def test_a():
    assert not list(Path("lib").glob("plain.json"))
""")
    assert seen["outcomes"] == {"passed": 1}
    entry = {"scan": seen["folders"], "files": seen["files"], "loads": []}
    assert sel.scan_hits(entry, ["lib/plain.json"])


def test_a_scanner_runs_when_a_file_comes_below_a_folder_that_was_not_there(repo):
    _save(repo, {SCANNER: _entry(repo, files=["nowhere"])})
    _write(repo, "nowhere/new.json")
    _write(repo, "nowhere2.json")
    assert _left_out(repo, "nowhere2.json") and not _left_out(repo, "nowhere/new.json")


def test_an_app_module_that_only_calls_the_lister_at_import_is_no_source(tmp_path):
    """The one that lists is a source, and so is a function that picks the folder."""
    root = tmp_path / "repo"
    _write(root, "apps/lister.py", 'import os\n\ndef names(d="src"):\n    return os.listdir(d)\n')
    _write(root, "apps/const.py", "from apps.lister import names\nNAMES = names()\n")
    _write(root, "apps/picks.py", 'from apps.lister import names\n\ndef pick():\n    return names("lib")\n')
    _write(root, "src/a.py")
    _write(root, "lib/a.py")
    head = 'import sys\nsys.path[:0] = ["."]\nimport apps.const\n'
    seen = _record(root, head + "\ndef test_a():\n    pass\n")
    assert seen["folders"] == ["src"] and seen["sources"] == ["apps/lister.py"]
    seen = _record(root, head + "from apps.picks import pick\n\ndef test_a():\n    pick()\n")
    assert seen["sources"] == ["apps/lister.py", "apps/picks.py", "tests/unit/test_probe.py"]


def test_the_recorder_reports_a_child_process(tmp_path):
    root = tmp_path / "repo"
    seen = _record(root, 'import subprocess, sys\n\ndef test_a():\n    subprocess.run([sys.executable, "-c", ""])\n')
    assert seen["child"] is True


# ── The committed map ───────────────────────────────────────────────────────


def test_the_committed_map_has_the_known_shape():
    entries = sel.scan_map()
    assert entries, "tests/scan_map.json is empty or does not parse, so each scanner runs on each PR"
    assert set(entries.pop(scan_map.BASELINE)) == {"loads", "files"}
    for test, e in entries.items():
        assert test.startswith("tests/unit/test_") and test in e["sources"], test
        assert set(e) == {"scan", "files", "loads", "sources", "sig"}, test
        assert all(isinstance(s, str) and s and not s.startswith("/") for k in ("scan", "files") for s in e[k]), test
