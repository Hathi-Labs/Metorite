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
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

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
        assert "probe_present_tests.sh" not in git(repo, "ls-tree", "-r", "--name-only", sha)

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
        assert args[0] == "true", calls
        assert "--collect-only" in args[1] and args[1].endswith(" -- test_a.py"), calls
        assert args[2].endswith(f"-x -q -p no:cacheprovider -- {test_id}"), calls
        assert "pytest" in args[1] and "pytest" in args[2], calls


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
)


@pytest.mark.skipif(
    not _private_network_works(),
    reason=(
        "ADVISORY (R7): this host refuses an unprivileged network namespace "
        "(unshare -rn), as GitHub runners and Docker do. The fence runs on the box."
    ),
)
def test_civ31g_the_probe_cannot_reach_a_port_of_the_host(tmp_path: Path) -> None:
    """F3 (advisory): the test listens on a host loopback port. Through the REAL
    default wrapper, a connect to it is refused within 1 s. Before CIV-31g, the
    probe ran on the host network, the connect worked, and the probe was bad."""
    root = tree(tmp_path, {"test_net.py": REFUSED_TEST})
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = str(listener.getsockname()[1])
        base = env(tmp_path, HOST_PORT=port)
        del base["PROBE_NETNS_CMD"]  # the real default wrapper
        got = subprocess.run(
            [BASH or "bash", HELPER.as_posix(), "test_net.py::test_the_host_port_is_refused"],
            cwd=root,
            env=base,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        assert got.returncode == 0, got.stdout + got.stderr
        assert "1 passed" in got.stdout
        # The control: on the shared network the same test reaches the port.
        shared = probe(
            tmp_path, root, "test_net.py::test_the_host_port_is_refused", HOST_PORT=port
        )
        assert shared.returncode == 1, shared.stdout + shared.stderr
