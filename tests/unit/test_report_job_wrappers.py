"""SW-116b (task 4223): the lane wrappers report their jobs on the Agents map.

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.11, "Who reports a
job". ``scripts/gh_checks.sh`` wraps ``gh pr checks`` (``github_action``), and
``scripts/ci_local.sh`` reports ``ci_local``. Both call
``scripts/report_job_lib.sh``. A fake report command stands in for
``scripts/report_job.mjs`` (its own fence is ``scripts/report_job.test.mjs``).

The rule that each case pins: a report never changes the output or the exit
code of the wrapped command, and with no run nothing is reported.
``hand_over.sh`` and the merge bot have their cases in ``test_hand_over.py``
and ``test_merge_bot.py``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GH_CHECKS = ROOT / "scripts" / "gh_checks.sh"
LIB = ROOT / "scripts" / "report_job_lib.sh"
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None or shutil.which("timeout") is None,
                                reason="needs bash and timeout")

RUN = "6a0c6c1e-6f8e-4a51-9a52-2f3b1b2e9d10"
SHA = "b" * 40


def _script(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)
    return path


def _reporter(tmp: Path, code: int = 0, sleep: int = 0) -> dict[str, str]:
    fake = _script(
        tmp / "bin" / "fake_report.sh",
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{(tmp / "reports").as_posix()}"\n'
        f"sleep {sleep}\necho noise; echo noise >&2\nexit {code}\n",
    )
    return {"REPORT_JOB_CMD": f"bash {fake.as_posix()}", "METORITE_RUN_ID": RUN}


def _reports(tmp: Path) -> list[str]:
    p = tmp / "reports"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _env(tmp: Path, **extra: str | None) -> dict[str, str]:
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    for k in ("METORITE_RUN_ID", "REPORT_JOB_CMD", "REPORT_JOB", "REPORT_JOB_TIMEOUT", "CI_LANE"):
        env.pop(k, None)
    env.update({k: v for k, v in extra.items() if v is not None})
    return env


# ── The library ─────────────────────────────────────────────────────────────


def test_the_library_never_stops_a_set_e_caller(tmp_path):
    rep = _reporter(tmp_path, code=3)
    script = f'set -euo pipefail\n. "{LIB.as_posix()}"\nreport_job ci_local x running n\necho after\n'
    r = subprocess.run([BASH, "-c", script], env=_env(tmp_path, **rep),
                       capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0 and r.stdout == "after\n" and r.stderr == ""
    assert _reports(tmp_path) == ["ci_local x running n"]


def test_the_library_does_nothing_with_no_run_or_the_off_switch(tmp_path):
    rep = _reporter(tmp_path)
    script = f'. "{LIB.as_posix()}"\nreport_job ci_local x running n\n'
    for extra in ({"METORITE_RUN_ID": None}, {"REPORT_JOB": "off"}):
        r = subprocess.run([BASH, "-c", script], env=_env(tmp_path, **(rep | extra)),
                           capture_output=True, text=True, timeout=60, check=False)
        assert r.returncode == 0 and r.stdout + r.stderr == ""
    assert _reports(tmp_path) == []
    # An explicit --run reports with no METORITE_RUN_ID (the merge bot's way).
    script = f'. "{LIB.as_posix()}"\nreport_job --run {RUN} merge_queue j passed n\n'
    subprocess.run([BASH, "-c", script], env=_env(tmp_path, **(rep | {"METORITE_RUN_ID": None})),
                   check=True, timeout=60)
    assert _reports(tmp_path) == [f"--run {RUN} merge_queue j passed n"]


# ── scripts/gh_checks.sh ────────────────────────────────────────────────────

FAKE_GH = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$FAKE_GH_LOG"
case "$*" in
  "pr view"*) [ -n "${FAKE_NO_VIEW:-}" ] && exit 1
              printf '77 %s https://github.com/o/r/pull/77\\n' "$FAKE_SHA" ;;
  *--json*) [ -n "${FAKE_NO_JSON:-}" ] && exit 1
            echo "https://github.com/o/r/actions/runs/700/job/1" ;;
  "pr checks"*) echo "Lint  pass  1m"; echo "Unit tests  ${FAKE_STATE:-pass}  9m"; exit "${FAKE_GH_RC:-0}" ;;
esac
"""


@pytest.fixture
def gh(tmp_path):
    _script(tmp_path / "bin" / "gh", FAKE_GH)
    return tmp_path


def _gh_run(tmp: Path, *args: str, **extra: str | None) -> subprocess.CompletedProcess:
    env = _env(tmp, FAKE_GH_LOG=(tmp / "gh.log").as_posix(), FAKE_SHA=SHA, **extra)
    return subprocess.run([BASH, str(GH_CHECKS), *args], env=env, capture_output=True,
                          text=True, timeout=120, check=False)


def _gh_calls(tmp: Path) -> list[str]:
    p = tmp / "gh.log"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


PLAIN = "Lint  pass  1m\nUnit tests  pass  9m\n"
RUN_LINK = "https://github.com/o/r/actions/runs/700"


def test_gh_a_green_run_reports_running_then_passed_with_the_run_link(gh):
    r = _gh_run(gh, "77", "--watch", "--required", **_reporter(gh))
    assert r.returncode == 0 and r.stdout == PLAIN and r.stderr == ""
    assert "pr checks 77 --watch --required" in _gh_calls(gh)
    assert _reports(gh) == [
        f"github_action gh:77:{SHA} running GitHub checks {RUN_LINK}",
        f"github_action gh:77:{SHA} passed GitHub checks {RUN_LINK}",
    ]


def test_gh_a_red_run_reports_failed_and_keeps_the_exit_code(gh):
    r = _gh_run(gh, "77", **_reporter(gh), FAKE_GH_RC="1", FAKE_STATE="fail")
    assert r.returncode == 1 and r.stdout == "Lint  pass  1m\nUnit tests  fail  9m\n"
    assert [x.split()[2] for x in _reports(gh)] == ["running", "failed"]


def test_gh_a_pending_run_stays_running(gh):
    r = _gh_run(gh, "77", **_reporter(gh), FAKE_GH_RC="8", FAKE_STATE="pending")
    assert r.returncode == 8
    assert [x.split()[2] for x in _reports(gh)] == ["running"]


def test_gh_with_no_run_it_is_plain_gh(gh):
    rep = _reporter(gh)
    rep.pop("METORITE_RUN_ID")
    r = _gh_run(gh, "77", **rep, FAKE_GH_RC="1")
    assert r.returncode == 1 and r.stdout == PLAIN and r.stderr == ""
    assert _gh_calls(gh) == ["pr checks 77"] and _reports(gh) == []


def test_gh_with_no_pr_number_gh_finds_the_pr_of_the_branch(gh):
    r = _gh_run(gh, "--watch", **_reporter(gh))
    assert r.returncode == 0 and r.stdout == PLAIN
    assert "pr checks --watch" in _gh_calls(gh)
    assert _reports(gh)[0].startswith(f"github_action gh:77:{SHA} running")


def test_gh_with_no_check_link_the_link_is_the_checks_page(gh):
    _gh_run(gh, "77", **_reporter(gh), FAKE_NO_JSON="1")
    assert _reports(gh)[0].endswith("https://github.com/o/r/pull/77/checks")


def test_gh_with_no_pr_view_nothing_is_reported_and_gh_still_runs(gh):
    r = _gh_run(gh, "77", **_reporter(gh), FAKE_NO_VIEW="1")
    assert r.returncode == 0 and r.stdout == PLAIN and _reports(gh) == []


def test_gh_a_failed_or_slow_report_changes_nothing(gh):
    rep = _reporter(gh, code=1, sleep=5) | {"REPORT_JOB_TIMEOUT": "1"}
    r = _gh_run(gh, "77", **rep, FAKE_GH_RC="1")
    assert r.returncode == 1 and r.stdout == PLAIN and r.stderr == ""
    assert len(_reports(gh)) == 2


# ── scripts/ci_local.sh ─────────────────────────────────────────────────────

# The lane is a fake ssh. `true` and the slot check pass, and the suite prints
# one line and exits $FAKE_SUITE_RC. Every other command (git on the lane, the
# bundle) passes and reads its stdin.
FAKE_SSH = """#!/usr/bin/env bash
cmd="${@: -1}"
case "$cmd" in
  *ci_remote_run*) echo "suite: 12 passed"; exit "${FAKE_SUITE_RC:-0}" ;;
  *) cat > /dev/null; exit 0 ;;
esac
"""


@pytest.fixture
def ci(tmp_path):
    """A clone whose main holds ci_local.sh and the files that it sends."""
    origin = tmp_path / "origin.git"
    wt = tmp_path / "wt"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(wt)], check=True, capture_output=True)
    for k, v in (("user.email", "t@x.io"), ("user.name", "t")):
        subprocess.run(["git", "config", k, v], cwd=wt, check=True)
    for rel in ("scripts/ci_local.sh", "scripts/report_job_lib.sh",
                "scripts/ci_pc/slots.sh", "scripts/ci_pc/remote_run.sh"):
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, wt / rel)
    subprocess.run(["git", "add", "-A"], cwd=wt, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=wt, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=wt, check=True, capture_output=True)
    _script(tmp_path / "bin" / "ssh", FAKE_SSH)
    _script(tmp_path / "bin" / "id", "#!/usr/bin/env bash\nexit 1\n")  # not the home server
    return tmp_path, wt


def _ci_run(tmp: Path, wt: Path, **extra: str | None) -> subprocess.CompletedProcess:
    return subprocess.run([BASH, "scripts/ci_local.sh", "--home"], cwd=wt, env=_env(tmp, **extra),
                          capture_output=True, text=True, timeout=120, check=False)


def _head(wt: Path) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, check=True,
                          capture_output=True, text=True).stdout.strip()


def test_ci_local_reports_queued_running_then_passed(ci):
    tmp, wt = ci
    r = _ci_run(tmp, wt, **_reporter(tmp))
    assert r.returncode == 0, r.stderr
    assert "suite: 12 passed" in r.stdout and "noise" not in r.stdout + r.stderr
    job = f"ci_local:{_head(wt)}"
    assert _reports(tmp) == [f"ci_local {job} {s} local CI" for s in ("queued", "running", "passed")]


def test_ci_local_a_red_suite_reports_failed_and_keeps_the_exit_code(ci):
    tmp, wt = ci
    r = _ci_run(tmp, wt, **_reporter(tmp), FAKE_SUITE_RC="1")
    assert r.returncode == 1
    assert [x.split()[2] for x in _reports(tmp)] == ["queued", "running", "failed"]


def test_ci_local_a_commit_not_on_origin_goes_as_a_bundle_and_the_ref_is_cleaned(ci):
    # The one trap of ci_local.sh removes the bundle ref and ends the job.
    tmp, wt = ci
    (wt / "x.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=wt, check=True)
    subprocess.run(["git", "commit", "-qm", "local"], cwd=wt, check=True)
    r = _ci_run(tmp, wt, **_reporter(tmp), FAKE_SUITE_RC="2")
    assert r.returncode == 2, r.stderr
    refs = subprocess.run(["git", "for-each-ref", "refs/ci-local"], cwd=wt, check=True,
                          capture_output=True, text=True).stdout
    assert refs == ""
    assert [x.split()[2] for x in _reports(tmp)] == ["queued", "running", "failed"]


def test_ci_local_with_no_run_reports_nothing(ci):
    tmp, wt = ci
    rep = _reporter(tmp)
    rep.pop("METORITE_RUN_ID")
    r = _ci_run(tmp, wt, **rep)
    assert r.returncode == 0 and _reports(tmp) == []


def test_ci_local_a_failed_or_slow_report_changes_nothing(ci):
    tmp, wt = ci
    plain = _ci_run(tmp, wt)
    rep = _reporter(tmp, code=1, sleep=5) | {"REPORT_JOB_TIMEOUT": "1"}
    r = _ci_run(tmp, wt, **rep, FAKE_SUITE_RC="0")
    assert r.returncode == plain.returncode == 0
    assert r.stdout == plain.stdout and r.stderr == plain.stderr
    assert len(_reports(tmp)) == 3
