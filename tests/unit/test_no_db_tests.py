"""Task 5744: pr-check runs the changed database tests with no database too.

Main's batch has no database. scripts/no_db_tests.py finds a missing gate on the
PR, before main turns red.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import no_db_tests  # noqa: E402

DSN = "TENANT_LADDER_DATABASE_URL"
HEAD = f'import os\nimport pytest\n_DB_GATE = pytest.mark.skipif(not os.environ.get("{DSN}"), reason="no database")\n'
NEEDS_DB = f'def test_reads_a_row():\n    assert os.environ["{DSN}"]\n'


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=root, check=True,
                   capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    unit = tmp_path / "tests" / "unit"
    unit.mkdir(parents=True)
    (tmp_path / "tests" / "fences.json").write_text('{"python": {"process": ["tests/unit/test_fence_r8.py"]}}',
                                                    encoding="utf-8")
    for name in ("test_old_r8.py", "test_gone_r8.py", "test_untouched_r8.py", "test_fence_r8.py"):
        (unit / name).write_text(HEAD, encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def test_it_takes_the_added_and_changed_database_tests_only(repo: Path) -> None:
    unit = repo / "tests" / "unit"
    (unit / "test_old_r8.py").write_text(HEAD + "X = 1\n", encoding="utf-8")
    (unit / "test_fence_r8.py").write_text(HEAD + "X = 1\n", encoding="utf-8")
    (unit / "test_new_r8.py").write_text(HEAD, encoding="utf-8")
    (unit / "test_plain.py").write_text("X = 1\n", encoding="utf-8")
    (unit / "test_gone_r8.py").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "change")
    assert no_db_tests.changed_r8_files("HEAD^1", repo) == ["tests/unit/test_new_r8.py", "tests/unit/test_old_r8.py"]


@pytest.mark.parametrize(("body", "rc"), [
    (HEAD + NEEDS_DB, 1),                    # the defect: no gate
    (HEAD + "@_DB_GATE\n" + NEEDS_DB, 0),    # skipped, as main's batch wants
    (HEAD, 0),                               # no test at all
    ("import no_such_module\n", 1),          # does not collect
])
def test_a_missing_gate_fails_even_when_the_caller_has_a_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, rc: int,
) -> None:
    monkeypatch.setenv(DSN, "postgresql://a-database")
    (tmp_path / "test_x_r8.py").write_text(body, encoding="utf-8")
    assert no_db_tests.run(["test_x_r8.py"], tmp_path) == rc


def test_a_slow_run_gives_a_warning_and_no_block(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "test_x_r8.py").write_text("import time\ndef test_a():\n    time.sleep(60)\n", encoding="utf-8")
    assert no_db_tests.run(["test_x_r8.py"], tmp_path, timeout=0.5) == 0
    assert "::warning" in capsys.readouterr().out


def test_every_database_variable_of_the_shards_is_dropped() -> None:
    ci = yaml.safe_load((ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))
    point = next(s for s in ci["jobs"]["test"]["steps"] if s.get("name") == "Point the tests at the service containers")
    names = set(ci["jobs"]["test"]["env"]) | {
        ln.split('"')[1].split("=")[0] for ln in point["run"].splitlines() if "GITHUB_ENV" in ln}
    assert names == set(no_db_tests.DROP) & names and len(names) >= 3
    assert not names & set(no_db_tests.clean_env(dict.fromkeys(names, "x")))


def test_the_lint_job_runs_it_and_it_blocks() -> None:
    lint = yaml.safe_load((ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))["jobs"]["lint"]
    step = next(s for s in lint["steps"] if "no_db_tests.py" in s.get("run", ""))
    assert "continue-on-error" not in step and "|| true" not in step["run"]
    assert "services" not in lint  # the point: this job has no database
    assert lint["steps"][0]["with"]["fetch-depth"] == 2  # HEAD^1 is main
