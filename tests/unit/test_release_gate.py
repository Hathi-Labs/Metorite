"""One job stands between the test shards and the clock of a release (task 6915).

GitHub gives this account 20 jobs at once, so a job waits 20 to 60 min for a
runner. In run 52011426477 the last shard was green at 00:16 UTC, and the
window closed at 02:00 with no runner for the job that reads the clock.
Production got nothing. So the job ``release-gate`` of deploy.yml does the
checks of the aggregate, the R8 guard and the window decision.

What this file fences:

1. THE CHAIN. It computes the waits for a runner from the two workflow files:
   one between the last shard and the clock, on each kind of release run.
2. THE JOB, run for real. Each ``run:`` step runs in bash, in the order of the
   file, in a real git checkout of the release commit. Fakes stand in for
   ``gh``, ``uv``, ``date`` and ``sleep``, and for the three actions. Then the
   ``if`` of ``publish-release`` reads the result of the job and its ``open``.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tests.unit.test_daily_release import _BASH, _eval

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import batch_verdict as bv  # noqa: E402  scripts/batch_verdict.py

GATE = "release-gate"
SHARD_JOBS = bv.RELEASE_JOBS[1:]
needs_bash = pytest.mark.skipif(_BASH is None, reason="no bash on this machine")

SCHEDULE = {"github.event_name": "schedule"}
NIGHTLY = {"github.event_name": "workflow_dispatch", "inputs.nightly": True, "inputs.skip_tests": False}
PLAIN = {"github.event_name": "workflow_dispatch", "inputs.nightly": False, "inputs.skip_tests": False}
PLAIN_SKIP = {**PLAIN, "inputs.skip_tests": True}
NIGHTLY_SKIP = {**NIGHTLY, "inputs.skip_tests": True}
PUSH = {"github.event_name": "push"}
RELEASES = [pytest.param(SCHEDULE, id="schedule"), pytest.param(NIGHTLY, id="nightly"),
            pytest.param(PLAIN, id="plain")]


def _yaml(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def deploy() -> dict:
    return _yaml("deploy.yml")


def _needs(job: dict) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


# ── 1. The chain ─────────────────────────────────────────────────────────────


def _runs(cond: object, ctx: dict) -> bool:
    text = str(cond if cond is not None else "always()").strip()
    return bool(_eval(text if text.startswith("${{") else f"${{{{ {text} }}}}", ctx))


def _graph(ctx: dict) -> dict[str, list[str]]:
    """The jobs that take a runner on this kind of run, with their needs.

    A job that calls a workflow of this repo takes no runner. Its inner jobs
    stand in its place, and a job that needs it needs each of them."""
    deploy = _yaml("deploy.yml")
    base = {"github.ref": "refs/heads/main", "vars.RELEASE_HOLD": "", **ctx}
    inner: dict[str, list[str]] = {}
    out: dict[str, list[str]] = {}
    for name, job in deploy["jobs"].items():
        if "uses" not in job:
            continue
        called = yaml.safe_load((ROOT / job["uses"]).read_text(encoding="utf-8"))
        given = {k: _eval(str(v), base) if "${{" in str(v) else v for k, v in job.get("with", {}).items()}
        spec = called.get("on", called.get(True))["workflow_call"]["inputs"]
        inputs = {f"inputs.{k}": given.get(k, v.get("default")) for k, v in spec.items()}
        live = {k: j for k, j in called["jobs"].items() if _runs(j.get("if"), {**base, **inputs})}
        inner[name] = [f"{name}/{k}" for k in live]
        for k, j in live.items():
            out[f"{name}/{k}"] = [f"{name}/{n}" for n in _needs(j) if n in live] or _needs(job)
    for name, job in deploy["jobs"].items():
        if "uses" not in job:
            out[name] = _needs(job)
    return {name: [i for n in needs for i in inner.get(n, [n])] for name, needs in out.items()}


def _shards(graph: dict[str, list[str]]) -> set[str]:
    """Each job with a matrix of test shards."""
    deploy, batch = _yaml("deploy.yml")["jobs"], _yaml("unit-batch.yml")["jobs"]
    found = {n for n, j in deploy.items() if "shard" in ((j.get("strategy") or {}).get("matrix") or {})}
    found |= {f"test/{n}" for n, j in batch.items() if "shard" in ((j.get("strategy") or {}).get("matrix") or {})}
    assert found == {"test/shard", "r8-suite"} and found <= set(graph)
    return found


def _waits(graph: dict[str, list[str]], job: str, shards: set[str]) -> int | None:
    """The waits for a runner after the last shard, up to and with `job`."""
    if job in shards:
        return 0
    seen = [w for n in graph[job] if (w := _waits(graph, n, shards)) is not None]
    return max(seen) + 1 if seen else None


def _job_with_step(deploy: dict, step_id: str) -> str:
    found = [n for n, j in deploy["jobs"].items() if any(s.get("id") == step_id for s in j.get("steps", []))]
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize("ctx", RELEASES)
def test_one_wait_for_a_runner_between_the_last_shard_and_the_clock(deploy: dict, ctx: dict) -> None:
    graph = _graph(ctx)
    shards = _shards(graph)
    clock = _job_with_step(deploy, "clock")
    assert _waits(graph, clock, shards) == 1, "a job between the shards and the clock costs 20 to 60 min"
    # The job that reads the clock reads every shard itself, not another job.
    assert shards <= set(graph[clock])
    # After the clock, the two waits that a release always had: the job with
    # the write right, and the deploy.
    assert _waits(graph, "publish-release", shards) == 2
    assert _waits(graph, "deploy", shards) == 3


@pytest.mark.parametrize("ctx", RELEASES)
def test_a_cancelled_run_starts_no_gate_and_publishes_nothing(ctx: dict) -> None:
    """A person cancels a run to stop a bad release. ``always()`` runs after a
    cancel too, and then the release still ships."""
    graph = _graph({**ctx, "cancelled()": False})
    assert {GATE, "publish-release"} <= set(graph)
    jobs = _yaml("deploy.yml")["jobs"]
    base = {"github.ref": "refs/heads/main", "vars.RELEASE_HOLD": "", **ctx, "needs.release-gate.outputs.open": "true",
            **{f"needs.{n}.result": "success" for n in jobs}}
    for name in (GATE, "publish-release"):
        assert _runs(jobs[name]["if"], base), f"{name} must run on a live run"
        assert not _runs(jobs[name]["if"], {**base, "cancelled()": True}), f"{name} runs after a cancel"


def test_a_push_batch_keeps_its_aggregate() -> None:
    graph = _graph(PUSH)
    assert graph["test/aggregate"] == ["test/tip", "test/shard"]
    assert graph["mark-green"] == ["test/tip", "test/shard", "test/aggregate"]


@pytest.mark.parametrize("ctx", RELEASES)
def test_a_release_skips_the_aggregate(ctx: dict) -> None:
    assert not [n for n in _graph(ctx) if n.endswith("/aggregate")]


def test_the_clock_is_the_last_thing_that_the_gate_does(deploy: dict) -> None:
    steps = deploy["jobs"][GATE]["steps"]
    assert [s.get("id") for s in steps[-2:]] == ["clock", "once"], "every check goes before the clock"
    for step in steps[:-2]:
        label = step.get("name") or step["uses"]
        assert "if" not in step and "continue-on-error" not in step, f"{label} must fail the gate"
    # `once` fails open (CIV-13), and `publish-release` needs this job green.
    assert steps[-1]["continue-on-error"] is True
    assert 0 < steps[-1]["timeout-minutes"] < deploy["jobs"][GATE]["timeout-minutes"]
    assert "continue-on-error" not in steps[-2], "a broken clock holds the release"


def test_the_gate_reads_and_never_writes(deploy: dict) -> None:
    job = deploy["jobs"][GATE]
    assert job["permissions"] == {"contents": "read", "actions": "read"}
    assert "concurrency" not in job, "the next run must not cancel a release"
    assert "GITHUB_TOKEN" not in str(job) and "secrets." not in str(job)
    assert GATE in _needs(deploy["jobs"]["publish-release"])


def test_the_gate_and_the_aggregate_run_the_same_checks(deploy: dict) -> None:
    """Both call scripts/ci_batch_checks.sh, so no second copy can drift."""
    def checks(steps: list[dict]) -> list[tuple[str, str]]:
        found = [(s["name"], re.search(r"ci_batch_checks\.sh\"? ([\w-]+)", s.get("run", "")))
                 for s in steps if "name" in s]
        return [(name, m.group(1)) for name, m in found if m]

    ours = checks(deploy["jobs"][GATE]["steps"])
    assert ours == checks(_yaml("unit-batch.yml")["jobs"]["aggregate"]["steps"])
    assert [c for _, c in ours] == ["reports", "r8-skips", "files"]


# ── 2. The job, run for real ─────────────────────────────────────────────────

_FILES = [f"tests/unit/test_{c}.py" for c in "abcdefgh"]
_R8 = "tests/unit/test_r8_one.py"
#: In two parts, so `affected_tests.py --r8` does not take this file for an R8
#: suite. It needs no database.
_UNSET = "CUSTOMER_CONSOLE_DATABASE" + "_URL unset: no database"
_NOW = "2026-12-26T21:50:00"

_BIN = {
    # The clock of the test. The step's own arguments stay.
    "date": '#!/bin/sh\nexec {date} -d "@$NOW_S" "$@"\n',
    "sleep": '#!/bin/sh\necho "$1" >> "$W/sleeps"\n',
    "python3": '#!/bin/sh\nexec "$PYTHON" "$@"\n',
    "uv": '#!/bin/sh\nif [ "$1 $2" = "run python" ]; then shift 2; exec "$PYTHON" "$@"; fi\nexit 0\n',
    "gh": """#!/bin/sh
echo "$2" >> "$W/calls"
case "$2" in
  # Every job, and only its newest attempt. The default page holds 30.
  */actions/runs/500/jobs"?filter=latest&per_page=100") f="$W/own_jobs.json" ;;
  *event=schedule*) f="$W/schedule.json" ;;
  *event=workflow_dispatch*) f="$W/dispatch.json" ;;
  */jobs*) f="${2#*/runs/}"; f="$W/jobs_${f%%/*}.json" ;;
  *) f=none ;;
esac
[ -f "$f" ] || { echo '{"message":"Server Error"}'; exit 1; }
cat "$f"
""",
}


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True,
                          encoding="utf-8", timeout=60).stdout.strip()


def _case(path: str, skip: str | None = None) -> str:
    body = f'<skipped message="{skip}"/>' if skip else ""
    return f'<testcase classname="{path[:-3].replace("/", ".")}" name="test_ok" file="{path}">{body}</testcase>'


def _report(*cases: str) -> str:
    return f'<testsuites><testsuite name="pytest">{"".join(cases)}</testsuite></testsuites>'


@dataclass
class Gate:
    result: str
    open: str
    ran: list[str]
    log: str
    calls: list[str]
    failed: str = ""


@dataclass
class Release:
    """One release run, at the moment when the gate gets its runner."""

    root: Path
    ctx: dict = field(default_factory=lambda: dict(NIGHTLY))
    unit: str = "success"
    r8: str = "success"
    tested: str | None = None
    now: str = _NOW
    picked: str = "2026-12-26T21:32:00"
    attempt: str = "1"
    hold: str = ""
    old_guard: bool = False     # a release tree from before CIV-4g
    own_jobs: dict[str, str | None] = field(default_factory=lambda: dict.fromkeys(bv.RELEASE_JOBS, "success"))
    unit_reports: dict[int, str] = field(default_factory=dict)
    r8_report: str = field(default_factory=lambda: _report(_case(_R8)))
    other_runs: list[dict] = field(default_factory=list)
    other_jobs: dict[int, list[dict]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for n, path in enumerate(_FILES, 1):
            cases = [_case(path)] + ([_case(_R8, _UNSET)] if n == 1 else [])
            self.unit_reports[n] = _report(*cases)

    def _commits(self) -> tuple[str, str]:
        """origin with two commits: the release commit from before task 6915,
        then the commit of the workflow file, which holds the two scripts."""
        origin = self.root / "origin"
        for folder in ("scripts", "tests/unit"):
            (origin / folder).mkdir(parents=True)
        for path in [*_FILES, _R8]:
            (origin / path).write_text("def test_ok():\n    pass\n", encoding="utf-8")
        guard = (SCRIPTS / "ci_unit_guard.py").read_text(encoding="utf-8")
        if self.old_guard:
            guard = guard.replace('"batch-complete"', '"no-such-check"')
        (origin / "scripts/ci_unit_guard.py").write_text(guard, encoding="utf-8")
        (origin / "scripts/affected_tests.py").write_text(f"print({_R8!r})\n", encoding="utf-8")
        (origin / "scripts/fences.py").write_text("print('')\n", encoding="utf-8")
        (origin / "tests/fences.json").write_text(json.dumps({
            "python": {"process": []},
            "r8": {"must_run": [_R8], "never_skip": [_R8], "disarmed": [_UNSET.split(":")[0]]},
        }), encoding="utf-8")
        _git(origin, "init", "-q", "-b", "main")
        _git(origin, "add", "-A")
        _git(origin, "commit", "-q", "-m", "the release commit")
        release = _git(origin, "rev-parse", "HEAD")
        for name in ("ci_batch_checks.sh", "batch_verdict.py"):
            shutil.copy(SCRIPTS / name, origin / "scripts" / name)
        _git(origin, "add", "-A")
        _git(origin, "commit", "-q", "-m", "the commit of the workflow file")
        return release, _git(origin, "rev-parse", "HEAD")

    def _fakes(self) -> dict[str, str]:
        bin_dir, temp = self.root / "bin", self.root / "temp"
        bin_dir.mkdir()
        temp.mkdir()
        for name, text in _BIN.items():
            text = text.replace("{date}", shutil.which("date") or "date")
            (bin_dir / name).write_text(text, encoding="utf-8", newline="\n")
            (bin_dir / name).chmod(0o755)

        def put(name: str, doc: object) -> None:
            (self.root / name).write_text(json.dumps(doc), encoding="utf-8")

        if self.own_jobs:
            put("own_jobs.json", {"jobs": [{"name": n, "status": "completed" if c else "in_progress",
                                            "conclusion": c} for n, c in self.own_jobs.items()]})
        for event in ("schedule", "workflow_dispatch"):
            rows = [r for r in self.other_runs if r["event"] == event]
            put("schedule.json" if event == "schedule" else "dispatch.json", {"workflow_runs": rows})
        for run_id, jobs in self.other_jobs.items():
            put(f"jobs_{run_id}.json", {"jobs": jobs})
        now = int(dt.datetime.fromisoformat(self.now).replace(tzinfo=dt.UTC).timestamp())
        return {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "W": str(self.root),
                "NOW_S": str(now), "PYTHON": sys.executable, "RUNNER_TEMP": str(temp),
                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GITHUB_REPOSITORY": "Hathi-Labs/Metorite", "GITHUB_RUN_ID": "500",
                "GITHUB_SERVER_URL": "https://github.com", "GITHUB_RUN_ATTEMPT": self.attempt,
                "GITHUB_STEP_SUMMARY": str(self.root / "summary")}

    def _use(self, step: dict, work: Path, expr: dict[str, str]) -> None:
        action, given = step["uses"].split("@")[0], step.get("with", {})
        if action == "actions/checkout":
            sha = expr[given["ref"]]
            assert "fetch-depth" not in given
            # One commit deep, as on the runner. So the commit of the workflow
            # is not there until a step of the job fetches it.
            _git(self.root, "init", "-q", str(work))
            _git(work, "remote", "add", "origin", (self.root / "origin").as_uri())
            _git(work, "fetch", "-q", "--depth=1", "origin", sha)
            _git(work, "checkout", "-q", sha)
        elif action == "actions/download-artifact":
            assert given["merge-multiple"] is True
            stored = {f"unit-junit-shard-{n}": (f"shard-{n}.xml", t) for n, t in self.unit_reports.items()}
            stored["r8-junit-shard-1"] = ("r8-shard-1.xml", self.r8_report)
            for name, (file, text) in stored.items():
                if fnmatch.fnmatchcase(name, given["pattern"]):
                    (work / given["path"]).mkdir(exist_ok=True)
                    (work / given["path"] / file).write_text(text, encoding="utf-8")
        else:
            assert action == "astral-sh/setup-uv", action

    def run(self) -> Gate:
        job = _yaml("deploy.yml")["jobs"][GATE]
        ctx = {"vars.RELEASE_HOLD": self.hold, **self.ctx}
        if not _eval(job["if"], ctx):
            return Gate("skipped", "", [], "", [])
        release, tip = self._commits()
        env = self._fakes()
        picked = int(dt.datetime.fromisoformat(self.picked).replace(tzinfo=dt.UTC).timestamp())
        expr = {
            "${{ needs.test.result }}": self.unit,
            "${{ needs.r8-suite.result }}": self.r8,
            "${{ needs.test.outputs.tested }}": release if self.tested is None else self.tested,
            "${{ needs.release-commit.outputs.sha }}": release,
            "${{ needs.release-commit.outputs.picked_at }}": str(picked),
            "${{ github.workflow_sha }}": tip,
            "${{ github.token }}": "t",
        }
        work, start = self.root / "work", self.root / "start"
        start.mkdir()
        ran, log, failed = [], "", ""
        for step in job["steps"]:
            label = step.get("name") or step["uses"].split("@")[0]
            # GitHub adds success() to an `if` with no status function.
            if failed or not _runs(step.get("if"), ctx):
                continue
            ran.append(label)
            if "uses" in step:
                self._use(step, work, expr)
                continue
            assert "${{" not in step["run"], label
            out = self.root / "output"
            out.write_text("", encoding="utf-8")
            script = self.root / "step.sh"
            script.write_text(step["run"], encoding="utf-8", newline="\n")
            own = {k: expr[v] if str(v).startswith("${{") else str(v) for k, v in step.get("env", {}).items()}
            done = subprocess.run([_BASH, "--noprofile", "--norc", "-e", str(script)],
                                  env={**env, **own, "GITHUB_OUTPUT": str(out)}, capture_output=True, text=True,
                                  encoding="utf-8", timeout=120, cwd=work if work.exists() else start)
            log += done.stdout + done.stderr
            for line in out.read_text(encoding="utf-8").splitlines():
                key, _, value = line.partition("=")
                ctx[f"steps.{step['id']}.outputs.{key}"] = value
            if done.returncode and not step.get("continue-on-error"):
                failed = label
        calls = self.root / "calls"
        return Gate("failure" if failed else "success", str(_eval(job["outputs"]["open"], ctx) or ""), ran, log,
                    calls.read_text(encoding="utf-8").splitlines() if calls.exists() else [], failed)

    def publishes(self, gate: Gate) -> bool:
        return bool(_eval(str(_yaml("deploy.yml")["jobs"]["publish-release"]["if"]), {
            "github.ref": "refs/heads/main", "vars.RELEASE_HOLD": self.hold, **self.ctx,
            "needs.release-commit.result": "success", "needs.workbench-types.result": "success",
            "needs.test.result": self.unit, "needs.release-gate.result": gate.result,
            "needs.release-gate.outputs.open": gate.open,
        }))


@pytest.fixture
def release(tmp_path: Path) -> Release:
    return Release(tmp_path)


def _held(release: Release, failed: str) -> Gate:
    gate = release.run()
    assert (gate.result, gate.failed) == ("failure", failed), gate.log
    assert "Read the clock" not in gate.ran and gate.open == "", "a red check never reaches the clock"
    assert not release.publishes(gate)
    return gate


@needs_bash
@pytest.mark.parametrize("ctx", [pytest.param(SCHEDULE, id="schedule"), pytest.param(NIGHTLY, id="nightly")])
def test_all_green_in_the_window_publishes(release: Release, ctx: dict) -> None:
    """The release tree is from before this change, and it still ships."""
    release.ctx = ctx
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "true"), gate.log
    assert gate.ran[-2:] == ["Read the clock", "Ship once per slot"]
    # Each check really ran, over its own reports.
    assert "The tip job and the 8 shards passed." in gate.log
    assert "R8 skips checked: 1 files" in gate.log
    assert "test files checked: 9." in gate.log
    assert release.publishes(gate)


@needs_bash
def test_an_older_release_tree_ships_with_no_file_check(release: Release) -> None:
    release.old_guard = True
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "true"), gate.log
    assert "the tested commit has no file check (CIV-4g)" in gate.log
    assert release.publishes(gate)


@needs_bash
@pytest.mark.parametrize(("unit", "r8"), [
    ("failure", "success"), ("cancelled", "success"), ("skipped", "success"), ("", "success"),
    ("success", "failure"), ("success", "cancelled"), ("success", "skipped"),
])
def test_a_job_that_did_not_pass_holds_the_release(release: Release, unit: str, r8: str) -> None:
    release.unit, release.r8 = unit, r8
    gate = _held(release, "Every job before this gate passed")
    assert gate.calls == [], "it stops at once"


@needs_bash
@pytest.mark.parametrize("tested", ["", "f" * 40])
def test_reports_of_another_commit_hold_the_release(release: Release, tested: str) -> None:
    release.tested = tested
    gate = _held(release, "Every job before this gate passed")
    assert "Another commit was tested" in gate.log


@needs_bash
@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped", "timed_out", None])
@pytest.mark.parametrize("job", [bv.RELEASE_JOBS[0], SHARD_JOBS[0], SHARD_JOBS[7]])
def test_a_shard_that_did_not_pass_holds_a_release_with_a_green_caller(
        release: Release, job: str, conclusion: str | None) -> None:
    """The aggregate skips on a release. So a caller that reads `success`
    does not prove each shard, and the jobs API must."""
    release.own_jobs[job] = conclusion
    gate = _held(release, "Every unit shard passed")
    assert f"{job}: {conclusion or 'in_progress'}" in gate.log
    assert len(gate.calls) == 5, "the API can lag, so it asks again"


@needs_bash
@pytest.mark.parametrize("case", ["no answer", "no shard 5"])
def test_a_jobs_api_with_no_proof_holds_the_release(release: Release, case: str) -> None:
    if case == "no answer":
        release.own_jobs = {}
    else:
        del release.own_jobs[SHARD_JOBS[4]]
    gate = _held(release, "Every unit shard passed")
    assert "Unit shards not proven" in gate.log


@needs_bash
@pytest.mark.parametrize("missing", [1, 8])
def test_a_missing_report_holds_the_release(release: Release, missing: int) -> None:
    del release.unit_reports[missing]
    gate = _held(release, "Each shard left its report")
    assert f"unit-junit/shard-{missing}.xml is not there" in gate.log


@needs_bash
def test_an_r8_file_that_skipped_and_runs_nowhere_holds_the_release(release: Release) -> None:
    release.unit_reports[3] = _report(_case(_FILES[2], _UNSET))
    gate = _held(release, "Every R8 skip is in the release gate's R8 list")
    assert f"{_FILES[2]} skipped for an R8 reason" in gate.log


@needs_bash
@pytest.mark.parametrize("report", [_report(_case(_R8, _UNSET)), _report(_case(_FILES[0]))],
                         ids=["skipped", "did-not-run"])
def test_a_disarmed_r8_shard_holds_the_release(release: Release, report: str) -> None:
    release.r8_report = report
    _held(release, "The R8 suites ran, and no fence skipped")


@needs_bash
def test_a_test_file_that_ran_in_no_shard_holds_the_release(release: Release) -> None:
    release.unit_reports[2] = _report(_case(_FILES[0]).replace("test_ok", "test_other"))
    gate = _held(release, "Each test file ran in one shard")
    assert _FILES[1] in gate.log


@needs_bash
def test_a_slow_release_ships_until_the_window_closes(release: Release) -> None:
    """The release of 26 December read its clock at 02:32 UTC. Its window closed
    at 02:00 then, so it shipped nothing. The window now closes at 04:00."""
    release.now = "2026-12-27T02:32:00"
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "true"), gate.log
    assert release.publishes(gate)


@needs_bash
def test_the_closed_window_holds_a_green_release(release: Release) -> None:
    """The same release, when its gate gets a runner after 04:00 UTC."""
    release.now = "2026-12-27T04:00:00"
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "false"), gate.log
    assert "Ship once per slot" not in gate.ran
    assert "Release waits for the next slot" in gate.log
    assert not release.publishes(gate)


@needs_bash
def test_another_nightly_that_shipped_holds_the_release(release: Release) -> None:
    release.other_runs = [{"id": 401, "event": "schedule", "display_title": "deploy"}]
    release.other_jobs = {401: [{"name": _yaml("deploy.yml")["jobs"]["publish-release"]["name"],
                                 "conclusion": "success", "completed_at": "2026-12-26T21:45:00Z"}]}
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "false"), gate.log
    assert "Release shipped in this slot" in gate.log
    assert not release.publishes(gate)


@needs_bash
def test_a_crash_of_once_falls_back_to_the_clock(release: Release, monkeypatch: pytest.MonkeyPatch) -> None:
    """FAIL OPEN (CIV-13). `publish-release` needs this job green, so a crash
    of `once` must not turn it red."""
    real = _yaml

    def broken(name: str) -> dict:
        doc = real(name)
        if name == "deploy.yml":
            doc["jobs"][GATE]["steps"][-1]["run"] = "exit 9"
        return doc

    monkeypatch.setattr(sys.modules[__name__], "_yaml", broken)
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "true"), gate.log
    assert release.publishes(gate)


@needs_bash
def test_a_clock_step_that_fails_holds_the_release(release: Release, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(_BIN, "date", "#!/bin/sh\nexit 1\n")
    gate = release.run()
    assert (gate.failed, gate.open) == ("Read the clock", ""), gate.log
    assert not release.publishes(gate)


@needs_bash
def test_a_rerun_publishes_outside_the_window(release: Release) -> None:
    """A rerun is a person's act: no clock and no `once`. The checks stay."""
    release.now, release.attempt = "2026-12-27T04:10:00", "2"
    release.other_runs = [{"id": 401, "event": "schedule", "display_title": "deploy"}]
    gate = release.run()
    assert (gate.result, gate.open) == ("success", "true"), gate.log
    assert release.publishes(gate)
    assert len(gate.calls) == 1, "it reads its own shards, and no other run"


@needs_bash
def test_a_rerun_does_not_pass_a_red_shard(release: Release) -> None:
    release.attempt = "2"
    release.own_jobs[SHARD_JOBS[2]] = "cancelled"
    _held(release, "Every unit shard passed")


@needs_bash
@pytest.mark.parametrize("hold", ["", "1"])
def test_a_plain_dispatch_does_the_checks_and_never_reads_the_clock(release: Release, hold: str) -> None:
    release.ctx, release.now, release.hold = PLAIN, "2026-12-27T04:10:00", hold
    gate = release.run()
    assert (gate.result, gate.open) == ("success", ""), gate.log
    assert gate.ran[-1] == "Each test file ran in one shard"
    assert release.publishes(gate), "no hold and no window stops a person"


@needs_bash
def test_a_plain_dispatch_with_a_red_shard_publishes_nothing(release: Release) -> None:
    release.ctx = PLAIN
    release.own_jobs[SHARD_JOBS[6]] = "failure"
    _held(release, "Every unit shard passed")


@needs_bash
def test_release_hold_stops_a_nightly_run_before_the_clock(release: Release) -> None:
    release.hold = "1"
    gate = release.run()
    assert (gate.result, gate.open) == ("success", ""), gate.log
    assert "Read the clock" not in gate.ran
    assert not release.publishes(gate)


@pytest.mark.parametrize(("ctx", "ships"), [(PLAIN_SKIP, True), (NIGHTLY_SKIP, False), (PUSH, False)],
                         ids=["plain", "nightly", "push"])
def test_skip_tests_skips_the_gate_and_ships_on_a_plain_dispatch_only(
        release: Release, ctx: dict, ships: bool) -> None:
    release.ctx, release.unit = ctx, "skipped"
    gate = release.run()
    assert gate.result == "skipped"
    assert release.publishes(gate) is ships
