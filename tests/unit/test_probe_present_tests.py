"""CIV-31e: scripts/probe_present_tests.sh, the default probe of
scripts/bisect_main.sh and scripts/home_server/auto_revert.py.

A failed test of a red batch can be new in the range. The good commit does not
hold it. The helper leaves out each test id that is not in the probed tree, so
that commit is good. When the file of an id is in the tree and pytest cannot
collect it, the probe never passes. CIV-31f: the rule applies to each file. A
file that collects no test (a module-level skip) keeps its ids. A trailing CR
of an id goes, and the match of a node id is exact.

Each case runs the REAL helper in a small tree in tmp_path, with a real pytest
of the current interpreter (PROBE_PYTEST_CMD). The end-to-end case runs the
REAL bisect_main.sh with its default probe on a fixture repo whose commits do
not hold the helper.

CIV-31g: the helper runs each pytest call in a private network namespace
(PROBE_NETNS_CMD), with Python 3.12. The cases set the wrapper to `env`, a
pass-through, because a GitHub runner refuses an unprivileged namespace. The
CIV-31g cases at the end fence the wrapper itself.

CIV-31h: exit 0 is not a pass of each id. A pytest plugin of the helper
records the outcome of each node id of the run, by its exact node id. A
present id with a skip, an xfail or no run goes in the NOT_PASSED note. With
no run record that it can read, the helper exits 3.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tests.unit._own_files import committed

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts" / "probe_present_tests.sh"
BISECT = ROOT / "scripts" / "bisect_main.sh"
PY = Path(sys.executable).as_posix()
#: The runner of the cases: the pytest of this interpreter, not `uv run`.
RUNNER = '"$PY" -m pytest'

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}


def _bash() -> str | None:
    if os.name == "nt":
        # Git's bash, not WSL's bash.exe, as in test_auto_revert.py.
        git_bash = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


BASH = _bash()
pytestmark = pytest.mark.skipif(
    BASH is None or shutil.which("git") is None, reason="needs bash and git"
)

PASSING = "def test_ok():\n    assert True\n"
PARAM = (
    "import pytest\n\n"
    '@pytest.mark.parametrize("state", ["requests closed", "requests open"])\n'
    "def test_rank(state):\n"
    '    assert state != "requests closed"\n'
)


def env(tmp_path: Path, **extra: str) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k != "BISECT_TEST_CMD"}
    return {
        **base,
        **GIT_ENV,
        "PY": PY,
        "PROBE_PYTEST_CMD": RUNNER,
        "PROBE_NETNS_CMD": "env",
        "TMPDIR": tmp_path.as_posix(),
        **extra,
    }


def tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """A probed tree: the files of one commit."""
    root = tmp_path / "tree"
    root.mkdir()
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="\n")
    return root


def probe(tmp_path: Path, root: Path, *ids: str, **extra: str) -> subprocess.CompletedProcess[str]:
    assert BASH is not None
    return subprocess.run(
        [BASH, HELPER.as_posix(), *ids],
        cwd=root,
        env=env(tmp_path, **extra),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


# ── The absent rule ────────────────────────────────────────────────────────


def test_a_file_that_is_not_in_the_tree_is_good(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_other.py": PASSING})
    got = probe(tmp_path, root, "test_new.py::test_x")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "ALL_ABSENT" in got.stderr
    assert "test_new.py::test_x" in got.stderr


def test_a_test_function_that_is_not_in_the_file_is_good(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(tmp_path, root, "test_a.py::test_new")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "ALL_ABSENT" in got.stderr


def test_a_test_file_with_an_import_error_is_not_good(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_a.py": "import no_such_module_civ31e\n\n" + PASSING})
    got = probe(tmp_path, root, "test_a.py::test_ok")
    assert got.returncode not in (0, 1), got.stdout + got.stderr
    # The id of a function that is not there is not good either: the file
    # does not collect, so nothing is left out.
    got = probe(tmp_path, root, "test_a.py::test_new")
    assert got.returncode not in (0, 1), got.stdout + got.stderr
    assert "ALL_ABSENT" not in got.stderr


def test_a_broken_conftest_is_not_good(tmp_path: Path) -> None:
    root = tree(
        tmp_path,
        {"conftest.py": 'raise RuntimeError("a broken conftest")\n', "test_a.py": PASSING},
    )
    for test_id in ("test_a.py::test_ok", "test_a.py::test_new"):
        got = probe(tmp_path, root, test_id)
        assert got.returncode not in (0, 1), (test_id, got.stdout + got.stderr)
        assert "ALL_ABSENT" not in got.stderr


def test_one_absent_and_one_present_that_passes_is_good(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(tmp_path, root, "test_gone.py::test_x", "test_a.py::test_ok")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "test_gone.py::test_x" in got.stderr
    assert "1 passed" in got.stdout
    assert "ALL_ABSENT" not in got.stderr


def test_one_absent_and_one_present_that_fails_is_bad(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_a.py": "def test_bad():\n    assert False\n"})
    got = probe(tmp_path, root, "test_gone.py::test_x", "test_a.py::test_bad")
    assert got.returncode == 1, got.stdout + got.stderr
    assert "1 failed" in got.stdout


def test_a_param_id_with_a_space_matches_exactly(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_a.py": PARAM})
    got = probe(tmp_path, root, "test_a.py::test_rank[requests closed]")
    assert got.returncode == 1, got.stdout + got.stderr
    assert "ALL_ABSENT" not in got.stderr
    got = probe(tmp_path, root, "test_a.py::test_rank[requests open]")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 passed" in got.stdout
    # A param id that the file does not make is absent.
    got = probe(tmp_path, root, "test_a.py::test_rank[requests gone]")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "ALL_ABSENT" in got.stderr


def test_a_collection_that_prints_no_node_id_leaves_nothing_out(tmp_path: Path) -> None:
    """A second -q makes pytest print "file: count", with no node id. The helper
    cannot read that list, so it runs the id, and pytest says "not found"."""
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(tmp_path, root, "test_a.py::test_new", PROBE_PYTEST_CMD=RUNNER + " -q")
    assert got.returncode not in (0, 1), got.stdout + got.stderr
    assert "ALL_ABSENT" not in got.stderr


def test_no_test_id_is_a_usage_error(tmp_path: Path) -> None:
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(tmp_path, root)
    assert got.returncode == 2


# ── CIV-31f: the rule applies to each file ────────────────────────────────

#: A file in the tree that collects no test: a module-level skip.
MODULE_SKIPS = {
    "importorskip": 'import pytest\n\npytest.importorskip("no_such_module_civ31f")\n\n' + PASSING,
    "skip-module": 'import pytest\n\npytest.skip("not here", allow_module_level=True)\n\n'
    + PASSING,
}


@pytest.mark.parametrize("kind", sorted(MODULE_SKIPS))
def test_civ31f_a_module_level_skip_is_not_good(tmp_path: Path, kind: str) -> None:
    """F3: the file collects no test (exit 5). Its ids are not absent, so they
    run, and pytest exits 4: the caller cannot judge the commit."""
    root = tree(tmp_path, {"test_a.py": MODULE_SKIPS[kind]})
    for test_id in ("test_a.py::test_ok", "test_a.py::test_new"):
        got = probe(tmp_path, root, test_id)
        assert got.returncode not in (0, 1), (test_id, got.stdout + got.stderr)
        assert "absent from this tree" not in got.stderr
        assert "gives no node id of test_a.py" in got.stderr


@pytest.mark.parametrize("kind", sorted(MODULE_SKIPS))
def test_civ31f_a_module_level_skip_beside_a_normal_file_is_not_good(
    tmp_path: Path, kind: str
) -> None:
    """F3: the collection exits 0 and lists only the node ids of the normal
    file. The ids of the skipped file still run, so the probe is not good."""
    root = tree(tmp_path, {"test_a.py": MODULE_SKIPS[kind], "test_b.py": PASSING})
    got = probe(tmp_path, root, "test_a.py::test_ok", "test_b.py::test_ok")
    assert got.returncode not in (0, 1), got.stdout + got.stderr
    assert "absent from this tree" not in got.stderr
    # An id that the normal file does not hold is still absent.
    got = probe(tmp_path, root, "test_a.py::test_ok", "test_b.py::test_gone")
    assert got.returncode not in (0, 1), got.stdout + got.stderr
    assert "  test_b.py::test_gone" in got.stderr
    assert "ALL_ABSENT" not in got.stderr


def test_civ31f_an_id_with_a_trailing_cr_is_the_same_id(tmp_path: Path) -> None:
    """F4: an id from a CRLF file ends with a CR. The helper removes it, so the
    id names its file, and a test that fails gives exit 1."""
    root = tree(tmp_path, {"test_a.py": "def test_bad():\n    assert False\n"})
    got = probe(tmp_path, root, "test_a.py::test_bad\r")
    assert got.returncode == 1, got.stdout + got.stderr
    assert "1 failed" in got.stdout
    assert "absent from this tree" not in got.stderr


def test_civ31f_a_prefix_of_a_node_id_is_absent(tmp_path: Path) -> None:
    """F5: the match is exact. test_x_s is a prefix of the node id test_x_sum,
    and the file holds no test_x_s, so it is absent. A substring match (grep -F
    with no -x) calls it present, and then pytest exits 4."""
    root = tree(tmp_path, {"test_a.py": "def test_x_sum():\n    assert False\n"})
    got = probe(tmp_path, root, "test_a.py::test_x_s")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "ALL_ABSENT" in got.stderr and "  test_a.py::test_x_s" in got.stderr
    got = probe(tmp_path, root, "test_a.py::test_x_sum")
    assert got.returncode == 1, got.stdout + got.stderr


# ── CIV-31h: the helper reads the run result ──────────────────────────────

NOT_PASSED = "NOT_PASSED: these ids ran with no pass"
#: One test of each outcome that exits 0.
OUTCOMES = (
    "import pytest\n\n\n"
    "def test_ok():\n    pass\n\n\n"
    '@pytest.mark.skip(reason="later")\ndef test_skip():\n    pass\n\n\n'
    "def test_skip_inside():\n    pytest.skip('inside')\n\n\n"
    "@pytest.mark.xfail\ndef test_xfail():\n    assert False\n\n\n"
    "@pytest.mark.xfail\ndef test_xpass():\n    pass\n\n\n"
    "class TestBox:\n    def test_in(self):\n        pass\n"
)


def _unproven(stderr: str) -> list[str]:
    """The ids after the NOT_PASSED note, in order."""
    lines = stderr.splitlines()
    at = next(i for i, ln in enumerate(lines) if NOT_PASSED in ln)
    out = []
    for ln in lines[at + 1 :]:
        if not ln.startswith("  "):
            break
        out.append(ln[2:])
    return out


@pytest.mark.parametrize("test_id", ["test_a.py::test_skip", "test_a.py::test_skip_inside"])
def test_civ31h_a_skipped_test_is_no_pass(tmp_path: Path, test_id: str) -> None:
    """P2: pytest exits 0 for a skip. The helper still exits 0, so the bisect
    reads it as good, but it names the id in the NOT_PASSED note. Before
    CIV-31h, no note came, and auto_revert.py read a pass."""
    root = tree(tmp_path, {"test_a.py": OUTCOMES})
    got = probe(tmp_path, root, test_id)
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 skipped" in got.stdout
    assert _unproven(got.stderr) == [test_id]
    assert "ALL_ABSENT" not in got.stderr


def test_civ31h_each_id_gets_its_own_result(tmp_path: Path) -> None:
    """A pass and an xpass are a pass. A skip and an xfail are not. An id of
    a whole file owns each test case of it, so one skip makes it no pass."""
    root = tree(tmp_path, {"test_a.py": OUTCOMES, "test_b.py": PASSING})
    ids = [
        "test_a.py::test_ok",
        "test_a.py::test_skip",
        "test_a.py::test_xfail",
        "test_a.py::test_xpass",
        "test_a.py::TestBox::test_in",
        "test_b.py",
    ]
    got = probe(tmp_path, root, *ids)
    assert got.returncode == 0, got.stdout + got.stderr
    assert _unproven(got.stderr) == ["test_a.py::test_skip", "test_a.py::test_xfail"]
    whole = probe(tmp_path, root, "test_a.py")
    assert whole.returncode == 0, whole.stdout + whole.stderr
    assert _unproven(whole.stderr) == ["test_a.py"]
    # With every id a pass, the helper writes no note.
    clean = probe(tmp_path, root, "test_a.py::test_ok", "test_b.py")
    assert clean.returncode == 0 and NOT_PASSED not in clean.stderr, clean.stderr


def test_civ31h_a_present_id_that_did_not_run_is_no_pass(tmp_path: Path) -> None:
    """The collection lists the id, and the run drops it. pytest exits 0 for
    the other id. The id has no test case, so it is no pass."""
    conftest = (
        "def pytest_collection_modifyitems(config, items):\n"
        "    if not config.option.collectonly:\n"
        "        items[:] = [i for i in items if i.name != 'test_dropped']\n"
    )
    root = tree(
        tmp_path,
        {"conftest.py": conftest, "test_a.py": PASSING + "\n\ndef test_dropped():\n    pass\n"},
    )
    got = probe(tmp_path, root, "test_a.py::test_ok", "test_a.py::test_dropped")
    assert got.returncode == 0, got.stdout + got.stderr
    assert _unproven(got.stderr) == ["test_a.py::test_dropped"]


#: A conftest that drops the test of DROP_ID from the run, not from the collection.
DROP_AT_RUN = (
    "import os\n\n\n"
    "def pytest_collection_modifyitems(config, items):\n"
    "    if not config.option.collectonly:\n"
    "        items[:] = [i for i in items if i.nodeid != os.environ['DROP_ID']]\n"
)


def test_civ31h_a_function_id_does_not_own_a_file_of_its_name(tmp_path: Path) -> None:
    """The verify of PR 3194 (F1). The JUnit classname of test_c.py::test_x is
    the classname of each test in test_c/test_x.py. The run drops test_x, and
    test_y passes. The JUnit match took test_y as the result of test_x: rc 0
    and no note, a false pass. Now the id has no run, so it is no pass."""
    root = tree(
        tmp_path,
        {
            "conftest.py": DROP_AT_RUN,
            "test_c.py": "def test_x():\n    pass\n",
            "test_c/test_x.py": "def test_y():\n    pass\n",
        },
    )
    ids = ("test_c.py::test_x", "test_c/test_x.py::test_y")
    got = probe(tmp_path, root, *ids, DROP_ID="test_c.py::test_x")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 passed" in got.stdout
    assert _unproven(got.stderr) == ["test_c.py::test_x"]
    # The other way: test_y skips, and test_x passes. test_x is a pass.
    (root / "test_c/test_x.py").write_text(
        'import pytest\n\n\n@pytest.mark.skip(reason="x")\ndef test_y():\n    pass\n',
        encoding="utf-8",
    )
    got = probe(tmp_path, root, *ids, DROP_ID="none")
    assert got.returncode == 0, got.stdout + got.stderr
    assert _unproven(got.stderr) == ["test_c/test_x.py::test_y"]


def test_civ31h_an_id_in_a_subdirectory_gets_its_own_result(tmp_path: Path) -> None:
    """F2: each real id is tests/unit/... A pass in a subdirectory is a pass,
    and a skip there is not. A directory id owns each node id under it."""
    root = tree(
        tmp_path,
        {
            "sub/deep/test_d.py": "def test_d():\n    pass\n",
            "sub/deep/test_s.py": 'import pytest\n\n\n@pytest.mark.skip(reason="x")\n'
            "def test_s():\n    pass\n",
        },
    )
    got = probe(tmp_path, root, "sub/deep/test_d.py::test_d", "sub/deep/test_s.py::test_s")
    assert got.returncode == 0, got.stdout + got.stderr
    assert _unproven(got.stderr) == ["sub/deep/test_s.py::test_s"]
    alone = probe(tmp_path, root, "sub/deep/test_d.py::test_d")
    assert alone.returncode == 0 and NOT_PASSED not in alone.stderr, alone.stderr
    folder = probe(tmp_path, root, "sub/deep")
    assert folder.returncode == 0, folder.stdout + folder.stderr
    assert _unproven(folder.stderr) == ["sub/deep"]
    file_id = probe(tmp_path, root, "sub/deep/test_d.py")
    assert file_id.returncode == 0 and NOT_PASSED not in file_id.stderr, file_id.stderr


def test_civ31h_a_file_id_owns_the_tests_that_a_class_inherits(tmp_path: Path) -> None:
    """N1, the verify of round 1. TestSub takes test_inh from BaseMix in
    base_mix.py. JUnit gives that test the file base_mix.py, so the file match
    of round 1 left it out: a skip of it read as a pass. Its node id is
    test_sub.py::TestSub::test_inh, so the file id owns it now."""
    base = "import pytest\n\n\nclass BaseMix:\n    {mark}def test_inh(self):\n        pass\n"
    root = tree(
        tmp_path,
        {
            "conftest.py": DROP_AT_RUN,
            "base_mix.py": base.format(mark='@pytest.mark.skip(reason="x")\n    '),
            "test_sub.py": "from base_mix import BaseMix\n\n\n"
            "class TestSub(BaseMix):\n    def test_own(self):\n        pass\n",
        },
    )
    skipped = probe(tmp_path, root, "test_sub.py", DROP_ID="none")
    assert skipped.returncode == 0, skipped.stdout + skipped.stderr
    assert "1 passed, 1 skipped" in skipped.stdout
    assert _unproven(skipped.stderr) == ["test_sub.py"]
    # The inherited test passes: the file id is a pass.
    (root / "base_mix.py").write_text(base.format(mark=""), encoding="utf-8")
    clean = probe(tmp_path, root, "test_sub.py", DROP_ID="none")
    assert clean.returncode == 0 and NOT_PASSED not in clean.stderr, clean.stderr
    # The run drops the inherited test: the file id and the test id are no pass.
    inh = "test_sub.py::TestSub::test_inh"
    dropped = probe(tmp_path, root, "test_sub.py", inh, DROP_ID=inh)
    assert dropped.returncode == 0, dropped.stdout + dropped.stderr
    assert "1 passed" in dropped.stdout
    assert _unproven(dropped.stderr) == ["test_sub.py", inh]


def test_civ31h_ids_with_the_same_junit_names_get_their_own_result(tmp_path: Path) -> None:
    """N2, the verify of round 1. test_c.py::Test_x_test::test_y and
    test_c/Test_x_test.py::test_y have the same JUnit classname and name. The
    run drops each one in turn. The other one passes, and it never stands in
    for the one that the run dropped."""
    in_class = "test_c.py::Test_x_test::test_y"
    in_dir = "test_c/Test_x_test.py::test_y"
    root = tree(
        tmp_path,
        {
            "conftest.py": DROP_AT_RUN,
            "test_c.py": "class Test_x_test:\n    def test_y(self):\n        pass\n",
            "test_c/Test_x_test.py": "def test_y():\n    pass\n",
        },
    )
    for dropped, kept in ((in_class, in_dir), (in_dir, in_class)):
        got = probe(tmp_path, root, in_class, in_dir, DROP_ID=dropped)
        assert got.returncode == 0, (dropped, got.stdout + got.stderr)
        assert "1 passed" in got.stdout, dropped
        assert _unproven(got.stderr) == [dropped], (dropped, got.stderr)
        assert f"  {kept}" not in got.stderr
    both = probe(tmp_path, root, in_class, in_dir, DROP_ID="none")
    assert both.returncode == 0 and NOT_PASSED not in both.stderr, both.stderr


def test_civ31h_a_deselection_by_m_is_not_a_drop(tmp_path: Path) -> None:
    """The -m filter of the tree deselects test_slow, and pytest says so. The
    batch does not run it either, so the file id is a pass. A drop with no
    deselection stays due (N1)."""
    root = tree(
        tmp_path,
        {
            "pytest.ini": '[pytest]\naddopts = -m "not slow"\nmarkers =\n    slow: slow\n',
            "test_m.py": "import pytest\n\n\ndef test_a():\n    pass\n\n\n"
            "@pytest.mark.slow\ndef test_slow():\n    pass\n",
        },
    )
    got = probe(tmp_path, root, "test_m.py")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 passed, 1 deselected" in got.stdout
    assert NOT_PASSED not in got.stderr


def test_civ31h_a_test_with_no_call_report_is_no_pass(tmp_path: Path) -> None:
    """The verify of round 2 (P3-a). pytest.exit in the call phase ends the
    run with exit 0. The test has a setup report and no call report, so it
    is no pass. A rule that reads only "no phase failed" calls it a pass."""
    root = tree(
        tmp_path,
        {"test_e.py": 'import pytest\n\n\ndef test_exit():\n    pytest.exit("stop", returncode=0)\n'},
    )
    got = probe(tmp_path, root, "test_e.py::test_exit")
    assert got.returncode == 0, got.stdout + got.stderr
    assert _unproven(got.stderr) == ["test_e.py::test_exit"]


#: A conftest hookwrapper (tryfirst) that drops test_dropped from the run
#: before each other hook of the modifyitems call sees the items.
WRAPPER_DROP = (
    "import pytest\n\n\n"
    "@pytest.hookimpl(hookwrapper=True, tryfirst=True)\n"
    "def pytest_collection_modifyitems(session, config, items):\n"
    "    if not config.option.collectonly:\n"
    "        items[:] = [i for i in items if i.name != 'test_dropped']\n"
    "    yield\n"
)


def test_civ31h_a_drop_by_a_conftest_wrapper_stays_due(tmp_path: Path) -> None:
    """The verify of round 2 (P3-b). The conftest wrapper registers after the
    plugin, so it runs outside the plugin's modifyitems hook. The plugin now
    reads each item in pytest_itemcollected, before any modifyitems hook. So
    test_dropped stays due with no report, and the file id is no pass."""
    root = tree(
        tmp_path,
        {
            "conftest.py": WRAPPER_DROP,
            "test_w.py": PASSING + "\n\ndef test_dropped():\n    pass\n",
        },
    )
    got = probe(tmp_path, root, "test_w.py")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 passed" in got.stdout
    assert _unproven(got.stderr) == ["test_w.py"]


def test_civ31h_a_tree_file_cannot_hide_the_plugin(tmp_path: Path) -> None:
    """The verify of round 2 (P3-c). The cwd comes before PYTHONPATH, so a
    file _probe_present_outcome.py in the tree hid a plugin of that name.
    The plugin name now has the random suffix of the temp dir."""
    root = tree(
        tmp_path,
        {
            "_probe_present_outcome.py": 'raise RuntimeError("a file of the tree")\n',
            "test_a.py": PASSING,
        },
    )
    got = probe(tmp_path, root, "test_a.py::test_ok")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 passed" in got.stdout and NOT_PASSED not in got.stderr


FLAKY_TEST = (
    "import os\n\n\ndef test_flaky():\n"
    "    path = os.environ['FLAKY_COUNT']\n"
    "    n = int(open(path).read()) if os.path.exists(path) else 0\n"
    "    open(path, 'w').write(str(n + 1))\n"
    "    assert n >= 1\n"
)


@pytest.mark.skipif(
    importlib.util.find_spec("pytest_rerunfailures") is None,
    reason="needs pytest-rerunfailures (a dev dependency)",
)
def test_civ31h_with_reruns_the_last_run_wins(tmp_path: Path) -> None:
    """The first run fails, and the rerun passes. The record of the first run
    goes when the rerun starts, so the id is a pass."""
    root = tree(tmp_path, {"test_r.py": FLAKY_TEST})
    got = probe(
        tmp_path,
        root,
        "test_r.py::test_flaky",
        PROBE_PYTEST_CMD=RUNNER + " --reruns 1",
        FLAKY_COUNT=(tmp_path / "count.txt").as_posix(),
    )
    assert got.returncode == 0, got.stdout + got.stderr
    assert "1 passed, 1 rerun" in got.stdout
    assert NOT_PASSED not in got.stderr


#: A pytest command that drops the plugin of the helper (missing), or writes
#: text that is not JSON as its record (garbage).
OUTCOME_STUB = (
    "args=(); skip=0\n"
    'for a in "$@"; do\n'
    '  if [ "$skip" -eq 1 ]; then skip=0; continue; fi\n'
    '  if [ "$a" = "-p" ] && [ "$OUTCOME_MODE" = missing ]; then skip=2; fi\n'
    '  if [ "$skip" -eq 2 ]; then skip=1; continue; fi\n'
    '  args+=("$a")\n'
    "done\n"
    'rc=0; "$PY" -m pytest "${args[@]}" || rc=$?\n'
    'if [ "$OUTCOME_MODE" = garbage ] && [ -n "${PROBE_OUTCOME_FILE:-}" ]; then\n'
    '  echo "not json" > "$PROBE_OUTCOME_FILE"\n'
    "fi\n"
    'exit "$rc"\n'
)


@pytest.mark.parametrize("outcome_mode", ["missing", "garbage"])
def test_civ31h_a_green_run_with_no_result_is_cannot_judge(
    tmp_path: Path, outcome_mode: str
) -> None:
    """Fail closed. pytest exits 0, and the helper cannot read the run record:
    the plugin did not load, or the record is not JSON. The helper exits 3."""
    stub = tmp_path / "outcome_stub.sh"
    stub.write_text(OUTCOME_STUB, encoding="utf-8", newline="\n")
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(
        tmp_path,
        root,
        "test_a.py::test_ok",
        PROBE_PYTEST_CMD=f'bash "{stub.as_posix()}"',
        OUTCOME_MODE=outcome_mode,
    )
    assert "1 passed" in got.stdout, got.stdout + got.stderr
    assert got.returncode == 3, got.stdout + got.stderr
    if outcome_mode == "missing":
        assert "plugin of the helper did not load" in got.stderr
    else:
        assert "cannot read the run result" in got.stderr


@pytest.mark.parametrize("test_id", ["test_a.py::test_ok", "test_a.py::test_bad"])
def test_civ31h_a_plugin_that_does_not_load_is_cannot_judge(tmp_path: Path, test_id: str) -> None:
    """The diff-review of PR 3194. python -E drops PYTHONPATH, so pytest cannot
    import the plugin, and it exits 1. That 1 is no fail of a test. With no
    loaded mark, the helper exits 3, for a pass and for a fail."""
    root = tree(tmp_path, {"test_a.py": PASSING + "\n\ndef test_bad():\n    assert False\n"})
    got = probe(tmp_path, root, test_id, PROBE_PYTEST_CMD='"$PY" -E -m pytest')
    assert got.returncode == 3, got.stdout + got.stderr
    assert "plugin of the helper did not load" in got.stderr


def test_civ31h_no_python_to_read_the_result_is_cannot_judge(tmp_path: Path) -> None:
    """PROBE_PYTHON cannot start. The helper exits 3."""
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(tmp_path, root, "test_a.py::test_ok", PROBE_PYTHON="false")
    assert got.returncode == 3, got.stdout + got.stderr
    assert "cannot read the run result" in got.stderr


# ── bisect_main.sh with its default probe ─────────────────────────────────


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **GIT_ENV},
    )
    return out.stdout.strip()


def test_the_bisect_names_the_commit_that_added_a_failing_test(tmp_path: Path) -> None:
    """The red batch of 2026-11-14: the failed test is new in the range. The good
    commit does not hold it, nor the helper, and the bisect judges it good."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    shas: dict[int, str] = {}
    for pr in range(101, 106):
        files = {"note.txt": f"{pr}\n"}
        if pr == 101:
            files["calc.py"] = "def add(a, b):\n    return a + b\n"
        subject = f"change number {pr} (#{pr})"
        if pr == 103:
            files["test_rank.py"] = (
                "import pytest\n\nfrom calc import add\n\n"
                '@pytest.mark.parametrize("state", ["requests closed"])\n'
                "def test_rank(state):\n"
                "    assert add(1, 2) == 4\n"
            )
            subject = f"add a test that fails (#{pr})"
        for name, text in files.items():
            (repo / name).write_text(text, encoding="utf-8", newline="\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", subject)
        shas[pr] = git(repo, "rev-parse", "HEAD")
    # No probed commit holds the helper. Only an absolute path can reach it.
    for sha in shas.values():
        assert "probe_present_tests.sh" not in committed(repo, sha)

    assert BASH is not None
    got = subprocess.run(
        [BASH, BISECT.as_posix(), shas[101], shas[105], "test_rank.py::test_rank[requests closed]"],
        cwd=repo,
        env=env(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    assert got.returncode == 0, got.stdout + got.stderr
    # Stdout holds the one answer line. The output of the probes is on stderr.
    assert got.stdout.splitlines() == [
        f"FIRST_BAD {shas[103]} add a test that fails (#103) PR=103"
    ], got.stdout
    assert f"{shas[101][:12]} is good" in got.stderr
    assert "ALL_ABSENT" in got.stderr
    assert "1 failed" in got.stderr
    assert len(git(repo, "worktree", "list").splitlines()) == 1


# ── CIV-31g: the probe runs in a private loopback, as CI does ─────────────

#: A wrapper stub. It logs its argv and UV_PYTHON, and then it runs the command.
NETNS_STUB = (
    'printf "%s|%s\\n" "${UV_PYTHON:-unset}" "$*" >> "$NETNS_LOG"\n'
    'exec "$@"\n'
)


def test_civ31g_a_wrapper_that_fails_is_cannot_judge(tmp_path: Path) -> None:
    """F1: the private network does not start. The helper exits 3, and pytest
    does not run on the shared network."""
    marker = tmp_path / "ran.txt"
    root = tree(
        tmp_path,
        {
            "test_a.py": "import os\n\n\ndef test_ok():\n"
            "    open(os.environ['RAN'], 'w').close()\n"
        },
    )
    for test_id in ("test_a.py::test_ok", "test_a.py"):
        got = probe(tmp_path, root, test_id, PROBE_NETNS_CMD="false", RAN=marker.as_posix())
        assert got.returncode == 3, (test_id, got.stdout + got.stderr)
        assert "private network did not start" in got.stderr
        assert "passed" not in got.stdout
        assert not marker.exists(), test_id


def test_civ31g_a_failed_sync_is_cannot_judge(tmp_path: Path) -> None:
    """The namespace has no network, so the sync runs first on the host. When
    it fails, the helper exits 3 and runs no test."""
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(tmp_path, root, "test_a.py::test_ok", PROBE_SYNC_CMD="false")
    assert got.returncode == 3, got.stdout + got.stderr
    assert "sync on the host exited" in got.stderr


def test_civ31g_both_pytest_calls_go_through_the_wrapper_with_python_312(
    tmp_path: Path,
) -> None:
    """F2: the collection and the run both go through the wrapper, and
    UV_PYTHON is 3.12. A fail inside the wrapper is still 1, a pass 0."""
    stub = tmp_path / "netns_stub.sh"
    stub.write_text(NETNS_STUB, encoding="utf-8", newline="\n")
    log = tmp_path / "netns.log"
    root = tree(tmp_path, {"test_a.py": PASSING + "\n\ndef test_bad():\n    assert False\n"})
    for test_id, want in (("test_a.py::test_ok", 0), ("test_a.py::test_bad", 1)):
        log.write_text("", encoding="utf-8")
        got = probe(
            tmp_path,
            root,
            test_id,
            PROBE_NETNS_CMD='bash "$NETNS_STUB"',
            NETNS_STUB=stub.as_posix(),
            NETNS_LOG=log.as_posix(),
            UV_PYTHON="3.13",
        )
        assert got.returncode == want, (test_id, got.stdout + got.stderr)
        calls = log.read_text(encoding="utf-8").splitlines()
        assert [c.split("|")[0] for c in calls] == ["3.12"] * 3, calls
        args = [c.split("|", 1)[1] for c in calls]
        # CIV-31g: the marker step comes between the wrapper and the command.
        assert args[0].startswith("sh -c ") and args[0].endswith(" true"), calls
        assert all(" probe-mark " in a for a in args), calls
        assert "--collect-only" in args[1] and args[1].endswith(" -- test_a.py"), calls
        assert args[2].endswith(f"-x -q -p no:cacheprovider -- {test_id}"), calls
        # CIV-31h: the run loads the plugin of the helper.
        assert re.search(r" -p _probe_present_outcome_\w+ ", args[2]), calls
        assert "pytest" in args[1] and "pytest" in args[2], calls


#: A wrapper stub that fails before the command on call number $FAIL_AT.
#: Call 1 is the check, 2 the collection, 3 the run.
FLAKY_STUB = (
    'n=$(($(cat "$COUNT_FILE" 2>/dev/null || echo 0) + 1))\n'
    'echo "$n" > "$COUNT_FILE"\n'
    '[ "$n" -eq "$FAIL_AT" ] && exit 1\n'
    'exec "$@"\n'
)


@pytest.mark.parametrize("fail_at", [2, 3])
def test_civ31g_a_wrapper_that_fails_later_is_cannot_judge_not_bad(
    tmp_path: Path, fail_at: int
) -> None:
    """The review of PR 3145: each call starts a new namespace, and a later
    unshare can fail under load (exit 1). The marker is then absent, so the
    helper exits 3. Before the marker, the run call read that exit as bad."""
    stub = tmp_path / "flaky_stub.sh"
    stub.write_text(FLAKY_STUB, encoding="utf-8", newline="\n")
    root = tree(tmp_path, {"test_a.py": PASSING})
    got = probe(
        tmp_path,
        root,
        "test_a.py::test_ok",
        PROBE_NETNS_CMD='bash "$FLAKY_STUB"',
        FLAKY_STUB=stub.as_posix(),
        COUNT_FILE=(tmp_path / "count.txt").as_posix(),
        FAIL_AT=str(fail_at),
    )
    assert got.returncode == 3, got.stdout + got.stderr
    assert "failed before pytest started (exit 1)" in got.stderr
    assert "passed" not in got.stdout


def _private_network_works() -> bool:
    if BASH is None or shutil.which("unshare") is None:
        return False
    try:
        got = subprocess.run(
            ["unshare", "-rn", "sh", "-c", "ip link set lo up"],
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return got.returncode == 0


REFUSED_TEST = (
    "import os\nimport socket\nimport time\n\n\n"
    "def test_the_host_port_is_refused():\n"
    "    start = time.monotonic()\n"
    "    s = socket.socket()\n"
    "    s.settimeout(1)\n"
    "    try:\n"
    "        s.connect(('127.0.0.1', int(os.environ['HOST_PORT'])))\n"
    "    except ConnectionRefusedError:\n"
    "        assert time.monotonic() - start < 1\n"
    "        return\n"
    "    finally:\n"
    "        s.close()\n"
    "    raise AssertionError('the probe reached a port of the host')\n"
    "\n\n"
    "def test_the_probe_runs_as_the_real_user():\n"
    "    assert os.getuid() == int(os.environ['HOST_UID']) != 0\n"
    "    assert os.getgid() == int(os.environ['HOST_GID'])\n"
    "    try:\n"
    "        open(os.environ['SEALED_FILE'], encoding='utf-8').close()\n"
    "    except PermissionError:\n"
    "        return\n"
    "    raise AssertionError('the probe read a mode-000 file: it runs as root')\n"
)


@pytest.mark.skipif(
    not _private_network_works() or not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason=(
        "ADVISORY (R7): this host refuses an unprivileged network namespace "
        "(unshare -rn), as GitHub runners and Docker do, or it runs as root. "
        "The fence runs on the box."
    ),
)
def test_civ31g_the_probe_cannot_reach_a_port_of_the_host(tmp_path: Path) -> None:
    """F3 (advisory): the test listens on a host loopback port. Through the REAL
    default wrapper, a connect to it is refused within 1 s. Before CIV-31g, the
    probe ran on the host network, the connect worked, and the probe was bad.
    The review of PR 3145: the tests run as the real user, not as the root of
    `unshare -r`, so a mode-000 file stays sealed, as on CI."""
    root = tree(tmp_path, {"test_net.py": REFUSED_TEST})
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = str(listener.getsockname()[1])
        sealed = tmp_path / "sealed.txt"
        sealed.write_text("x", encoding="utf-8")
        sealed.chmod(0)
        base = env(
            tmp_path,
            HOST_PORT=port,
            HOST_UID=str(os.getuid()),
            HOST_GID=str(os.getgid()),
            SEALED_FILE=sealed.as_posix(),
        )
        del base["PROBE_NETNS_CMD"]  # the real default wrapper
        got = subprocess.run(
            [
                BASH or "bash",
                HELPER.as_posix(),
                "test_net.py::test_the_host_port_is_refused",
                "test_net.py::test_the_probe_runs_as_the_real_user",
            ],
            cwd=root,
            env=base,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        assert got.returncode == 0, got.stdout + got.stderr
        assert "2 passed" in got.stdout
        # CIV-31h: the plugin loaded and wrote its record as the real uid.
        assert "NOT_PASSED" not in got.stderr
        # The control: on the shared network the same test reaches the port.
        shared = probe(
            tmp_path, root, "test_net.py::test_the_host_port_is_refused", HOST_PORT=port
        )
        assert shared.returncode == 1, shared.stdout + shared.stderr
