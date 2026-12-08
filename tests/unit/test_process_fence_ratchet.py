"""The process-fence ratchet (D260, owner, 2026-12-08, task 5619 option A, task 5640).

A process fence that passes on the PR base and fails on the PR head blocks
pr-check. An OLD failure (it fails on the base too) stays advisory. The `harden`
label still blocks every failure. The ratchet fails OPEN: a base run with no
verdict gives a warning and exit 0, because a wrong NEW blocks every PR.

PR 3885 and PR 3953 turned main red on 2026-12-08 past a Lint warning. The
replay case proves that the ratchet names the field-parity failures of PR 3953
as NEW against its base c6d3c67e05. The base result is a fixture, so CI needs no
second checkout.

Helper: scripts/process_fence_ratchet.py. Wrapper: scripts/ci_advisory.sh --ratchet.
R7: this file is the fence of the rule.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[2]
_HELPER = _ROOT / "scripts/process_fence_ratchet.py"
_ADVISORY = _ROOT / "scripts/ci_advisory.sh"
_FIX = _ROOT / "tests/fixtures/process_fence_ratchet"
_BASH = shutil.which("bash")
_PF = "tests/unit/test_pf.py::test_parity"

sys.path.insert(0, str(_ROOT / "scripts"))
import process_fence_ratchet as pfr  # noqa: E402

_posix = pytest.mark.skipif(_BASH is None or os.name == "nt", reason="needs a POSIX bash")


# ── The helper ─────────────────────────────────────────────────────────────

def test_a_github_log_line_gives_the_id_and_nothing_past_it():
    log = ("Lint\tUNKNOWN STEP\t2026-12-08T04:37:32.7Z FAILED tests/unit/test_pf.py::test_parity - boom\n"
           "Lint\tUNKNOWN STEP\t2026-12-08T04:37:33.0Z FAILED tests/unit/test_pf.py::test_b\n"
           "Lint\tUNKNOWN STEP\t2026-12-08T04:37:34.0Z FAILED tests/unit/test_safe.py::test_x\n")
    assert pfr.failed_ids(log, {"tests/unit/test_pf.py"}) == [
        "tests/unit/test_pf.py::test_b", "tests/unit/test_pf.py::test_parity"]


def test_an_unreadable_list_keeps_every_id(tmp_path):
    assert pfr.process_files(tmp_path / "missing.json") is None
    assert pfr.failed_ids("FAILED tests/unit/test_x.py::t\n", None) == ["tests/unit/test_x.py::t"]


def test_an_id_is_new_only_with_a_clean_base_verdict():
    assert pfr.classify(["a", "b"], {"a"}) == [("OLD", "a"), ("NEW", "b")]
    assert pfr.classify(["a", "b"], None) == [("?", "a"), ("?", "b")]


def _helper(cwd: Path, log: Path, base_cmd: str, fences: Path | None = None) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, str(_HELPER), "classify", "--log", str(log), "--base", "x", "--base-cmd", base_cmd]
    if fences is not None:
        args += ["--fences", str(fences)]
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=60)


@_posix
def test_replay_pr_3953_names_the_field_parity_failures_new(tmp_path):
    """The Lint log of PR 3953 (job 147209716404), its FAILED lines only, against
    what base c6d3c67e05 gives. A run by hand on c6d3c67e05 gave the same base fixture."""
    fences = tmp_path / "fences.json"
    fences.write_text(
        '{"python": {"safety": [], "process": ["tests/unit/test_no_new_clock_flakes.py",'
        ' "tests/unit/test_projects_field_parity.py", "tests/unit/test_projects_ui_actions.py"]}}',
        encoding="utf-8")
    base = _FIX / "pr3953_base_c6d3c67e05_failed.txt"
    res = _helper(tmp_path, _FIX / "pr3953_lint_failed.txt", f"cat {base.as_posix()}", fences)
    assert res.returncode == 0, res.stderr
    got = dict(reversed(ln.split("\t")) for ln in res.stdout.splitlines())
    assert got == {
        "tests/unit/test_no_new_clock_flakes.py::test_no_new_module_instant_or_wall_clock_budget": "OLD",
        "tests/unit/test_projects_field_parity.py::test_a_new_field_fails_by_name": "NEW",
        "tests/unit/test_projects_field_parity.py::test_every_field_is_sent_exempt_or_planned": "NEW",
        "tests/unit/test_projects_ui_actions.py::test_a_new_client_method_fails_by_name": "NEW",
        "tests/unit/test_projects_ui_actions.py::test_every_client_method_is_mapped_exempt_or_planned": "NEW",
    }


@_posix
def test_a_base_ref_that_does_not_exist_gives_no_verdict(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/fences.json").write_text(
        '{"python": {"safety": [], "process": ["tests/unit/test_pf.py"]}}', encoding="utf-8")
    log = tmp_path / "out.log"
    log.write_text(f"FAILED {_PF} - x\n", encoding="utf-8")
    res = subprocess.run([sys.executable, str(_HELPER), "classify", "--log", str(log), "--base", "no-such-ref"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    assert res.stdout == f"?\t{_PF}\n"


@_posix
def test_a_failed_file_that_the_base_does_not_hold_is_new(tmp_path):
    """A PR that adds a process fence which fails at once turns it red. pytest
    would stop with exit code 4 on the missing file, so the helper does not run it."""
    def git(*a: str) -> None:
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/fences.json").write_text(
        '{"python": {"safety": [], "process": ["tests/unit/test_pf.py"]}}', encoding="utf-8")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    log = tmp_path / "out.log"
    log.write_text(f"FAILED {_PF} - x\n", encoding="utf-8")
    res = subprocess.run([sys.executable, str(_HELPER), "classify", "--log", str(log), "--base", "HEAD"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    assert res.stdout == f"NEW\t{_PF}\n"


# ── ci_advisory.sh --ratchet ───────────────────────────────────────────────

def _advisory(tmp_path: Path, *, labels: str = "", base: str = "abc123", pr: str | None = "7",
              base_cmd: str = "true", out: str = f"FAILED {_PF} - AssertionError",
              rc: int = 1) -> subprocess.CompletedProcess[str]:
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "tests/fences.json").write_text(
        '{"python": {"safety": [], "process": ["tests/unit/test_pf.py"]}}', encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    gh = bindir / "gh"
    gh.write_text(f"#!/bin/sh\nprintf '%s' '{labels}'\n", encoding="utf-8")
    gh.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("PR", "CI_PF_BASE_CMD")}
    env.update({"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r",
                "CI_PF_BASE_CMD": base_cmd})
    if pr is not None:
        env["PR"] = pr
    cmd = f"echo '{out}'; exit {rc}"
    return subprocess.run([_BASH, str(_ADVISORY), "--ratchet", base, "process fence", "--", "bash", "-c", cmd],
                          cwd=tmp_path, capture_output=True, text=True, env=env, timeout=60)


@_posix
def test_a_new_failure_blocks_with_no_harden_label(tmp_path):
    res = _advisory(tmp_path, base_cmd="true")
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"::error::NEW process fence failure: {_PF}" in res.stdout
    # The output of the run still reaches the job log.
    assert f"FAILED {_PF}" in res.stdout


@_posix
def test_an_old_failure_warns_and_passes(tmp_path):
    res = _advisory(tmp_path, base_cmd="cat")
    assert res.returncode == 0, res.stdout + res.stderr
    assert f"::warning::OLD process fence failure: {_PF}" in res.stdout
    assert "::error::" not in res.stdout


@_posix
def test_the_harden_label_blocks_an_old_failure(tmp_path):
    res = _advisory(tmp_path, labels="harden", base_cmd="cat")
    assert res.returncode == 1, res.stdout + res.stderr
    assert "carries the harden label, so it blocks" in res.stdout


@_posix
@pytest.mark.parametrize("kw,says", [
    (dict(base_cmd="exit 3"), "gave no verdict"),
    (dict(base=""), "has no pull request base"),
    (dict(pr=None), "has no pull request base"),
    (dict(out="ERROR collecting tests/unit/test_pf.py", rc=2), "names no failed test of the list"),
    (dict(out="FAILED tests/unit/test_other.py::t - x"), "names no failed test of the list"),
])
def test_no_base_verdict_fails_open(tmp_path, kw, says):
    res = _advisory(tmp_path, **kw)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "::warning::" in res.stdout and says in res.stdout
    assert "::error::" not in res.stdout


@_posix
def test_a_passing_run_is_silent(tmp_path):
    res = _advisory(tmp_path, out="1 passed", rc=0)
    assert res.returncode == 0
    assert "::warning::" not in res.stdout and "::error::" not in res.stdout


def test_error_lines_count_as_failed_ids_on_both_sides():
    """Task 5640 review P1. A collection error prints ERROR with the file only,
    and a setup error prints ERROR with the id. Neither has a FAILED line."""
    log = ("2026-12-08T04:37:32.7Z ERROR tests/unit/test_pf.py - ModuleNotFoundError: x\n"
           "ERROR tests/unit/test_pf.py::test_s - RuntimeError\n"
           "  assert 'FAILED tests/unit/test_pf.py::text_in_a_message' in msg\n")
    assert pfr.failed_ids(log, {"tests/unit/test_pf.py"}) == [
        "tests/unit/test_pf.py", "tests/unit/test_pf.py::test_s"]


def test_a_base_error_makes_the_head_failure_old():
    # A setup ERROR on the base, a FAILED on the head: the same id, OLD (review P3).
    assert pfr.classify([_PF], {_PF}) == [("OLD", _PF)]
    # A collection error on the base fails each test of that file there.
    assert pfr.classify([_PF], {"tests/unit/test_pf.py"}) == [("OLD", _PF)]
    # The head does not collect a file that the base runs clean: NEW.
    assert pfr.classify(["tests/unit/test_pf.py"], set()) == [("NEW", "tests/unit/test_pf.py")]


@_posix
def test_a_head_collection_error_that_the_base_does_not_have_blocks(tmp_path):
    res = _advisory(tmp_path, out="ERROR tests/unit/test_pf.py - ModuleNotFoundError", rc=1, base_cmd="true")
    assert res.returncode == 1, res.stdout + res.stderr
    assert "::error::NEW process fence failure: tests/unit/test_pf.py passes" in res.stdout


@_posix
def test_a_collection_error_on_both_sides_is_old(tmp_path):
    res = _advisory(tmp_path, out="ERROR tests/unit/test_pf.py - ModuleNotFoundError", rc=1, base_cmd="cat")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "::warning::OLD process fence failure: tests/unit/test_pf.py fails" in res.stdout
    assert "::error::" not in res.stdout


def test_fences_run_goes_on_past_a_collection_error(monkeypatch):
    """Without the flag pytest stops at a collection error with exit code 2 and
    runs nothing, so the other fences print no FAILED line."""
    import fences
    got: list[list[str]] = []
    monkeypatch.setattr(fences.subprocess, "call", lambda args: got.append(args) or 1)
    assert fences.main(["run", "process"]) == 1
    assert "--continue-on-collection-errors" in got[0]


def test_the_base_run_goes_on_past_a_collection_error_too():
    text = _HELPER.read_text(encoding="utf-8")
    assert '"--continue-on-collection-errors"' in text


# ── The Lint job wiring ────────────────────────────────────────────────────

def test_lint_runs_the_ratchet_against_the_first_parent_of_the_merge_ref():
    lint = yaml.safe_load((_ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))["jobs"]["lint"]
    checkout = next(s for s in lint["steps"] if str(s.get("uses", "")).startswith("actions/checkout"))
    # Depth 1 holds no parent, and the base run would then give no verdict on every PR.
    assert checkout["with"]["fetch-depth"] == 2
    step = next(s for s in lint["steps"] if s.get("name", "").startswith("Process fences"))
    run = step["run"]
    assert "HEAD^2" in run and "git rev-parse HEAD^1" in run
    assert 'ci_advisory.sh --ratchet "$base" "process fence"' in run
    assert "fences.py run process" in run


def test_premerge_uses_the_one_helper():
    """One copy of the parse, the filter and the classify logic."""
    text = (_ROOT / "scripts/premerge.sh").read_text(encoding="utf-8")
    assert "process_fence_ratchet.py\" classify" in text
    assert "grep -oE 'FAILED tests/" not in text
