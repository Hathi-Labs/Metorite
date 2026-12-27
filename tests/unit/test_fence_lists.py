"""The two-speed CI wiring (owner directive, 2026-10-19). R7 — the rule names its fence.

While a feature is in build, only the SAFETY fences and the product tests
block a PR. The PROCESS fences are advisory until the hardening pass, when
the PR carries the `harden` label. This file proves the wiring that makes
that true, because each failure of it is silent:

* a listed file that moved drops out of every run, and nothing says so;
* a process fence left in the shards still blocks, so "advisory" is a lie;
* a safety fence behind `ci_advisory.sh` stops blocking at all;
* the `changes` job that fails CLOSED skips a job the PR did touch.

Lists: tests/fences.json. Reader: scripts/fences.py.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[2]
_PR_CHECK = _ROOT / ".github/workflows/pr-check.yml"
_ADVISORY = _ROOT / "scripts/ci_advisory.sh"

sys.path.insert(0, str(_ROOT / "scripts"))
import fences  # noqa: E402


def _jobs() -> dict:
    return yaml.safe_load(_PR_CHECK.read_text(encoding="utf-8"))["jobs"]


def _step(job: str, name_starts: str) -> dict:
    steps = [s for s in _jobs()[job]["steps"] if s.get("name", "").startswith(name_starts)]
    assert len(steps) == 1, f"{job}: expected one step named {name_starts!r}"
    return steps[0]


def test_every_listed_fence_exists_and_is_listed_once():
    assert fences.problems(fences.load()) == []


def test_the_lists_have_both_tiers_for_both_languages():
    data = json.loads((_ROOT / "tests/fences.json").read_text(encoding="utf-8"))
    for lang in ("python", "ts"):
        assert set(data[lang]) == {"safety", "process"}


def test_this_file_is_a_safety_fence_so_it_always_blocks():
    assert "tests/unit/test_fence_lists.py" in fences.load()["python"]["safety"]


def test_no_safety_fence_runs_behind_the_advisory_wrapper():
    # The safety fences block in the shards. A step that ran them through
    # ci_advisory.sh would turn a red safety fence into a warning.
    for job in _jobs().values():
        for step in job.get("steps", []):
            run = step.get("run", "")
            if "ci_advisory.sh" in run:
                assert "safety" not in run, step.get("name")


def test_lint_runs_the_process_fences_through_the_advisory_wrapper():
    step = _step("lint", "Process fences")
    assert "scripts/ci_advisory.sh" in step["run"]
    assert "fences.py run process" in step["run"]
    assert _jobs()["lint"]["permissions"]["pull-requests"] == "read"


def test_the_shards_skip_the_process_fences_and_report_every_failure():
    run = _step("test", "Run unit tests")["run"]
    assert "fences.py pytest-ignore" in run
    assert "--reruns 1" in run
    # `-x` stopped each shard at its first failure, so a run showed one
    # failure a round, at about 30 minutes a round.
    assert " -x " not in f" {run} "


def test_the_release_gate_skips_the_process_fences_too():
    # Advisory means advisory: a process fence must not hold the nightly
    # release of a main that pr-check let through.
    # CIV-4d: deploy.yml's `test` calls unit-batch.yml, and its shards run pytest.
    deploy = yaml.safe_load((_ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8"))
    assert deploy["jobs"]["test"]["uses"] == "./.github/workflows/unit-batch.yml"
    batch = yaml.safe_load((_ROOT / ".github/workflows/unit-batch.yml").read_text(encoding="utf-8"))
    run = next(s["run"] for s in batch["jobs"]["shard"]["steps"] if s.get("name") == "Run unit tests (this shard)")
    assert "fences.py pytest-ignore" in run


def test_pytest_ignore_names_only_process_fences():
    data = fences.load()
    out = subprocess.run(
        [sys.executable, str(_ROOT / "scripts/fences.py"), "pytest-ignore"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert sorted(a.removeprefix("--ignore=") for a in out) == sorted(data["python"]["process"])
    assert not set(data["python"]["safety"]) & {a.removeprefix("--ignore=") for a in out}


def test_an_empty_tier_runs_nothing(monkeypatch, capsys):
    monkeypatch.setattr(fences, "load", lambda: {"python": {"safety": [], "process": []}, "ts": {"safety": [], "process": []}})
    assert fences.main(["run", "process"]) == 0
    assert "no process fences listed" in capsys.readouterr().out


def test_the_changes_job_fails_open():
    run = _jobs()["changes"]["steps"][-1]["run"]
    assert "cannot read the diff, so every area runs" in run
    assert 'echo "$a=true"' in run
    # A change to CI itself runs everything.
    assert "^\\.github/" in run


@pytest.mark.parametrize("job,area", [
    ("e2e", "frontend"),
    ("frontend-operator", "operator"),
    ("backup-restore", "database"),
    ("migrations", "database"),
    ("caddy", "caddy"),
    ("wa-group-trial", "wa_group_trial"),
])
def test_a_path_skip_is_an_if_on_the_job_never_a_trigger_filter(job, area):
    # GitHub counts a job skipped by `if:` as satisfied. A workflow skipped by
    # a trigger filter reports nothing, and a required check then waits forever.
    cond = _jobs()[job]["if"]
    assert f"needs.changes.outputs.{area} == 'true'" in cond
    # A FAILED `changes` job must run the job, or every required check below
    # it skips, and a skip counts as a pass.
    assert "needs.changes.result != 'success' ||" in cond
    # `always()` starts the job even in a run that a newer push cancelled.
    assert cond.startswith("!cancelled() &&")
    assert "always()" not in cond


def test_the_unit_shards_follow_the_changes_job_and_the_aggregate_is_never_skipped():
    # CIV-3. The shards run a selection. A FAILED `changes` job must not skip
    # them (a skip counts as a pass), and the required aggregate runs after a red one.
    jobs = _jobs()
    assert "changes" in jobs["test"]["needs"]
    cond = jobs["test"]["if"]
    assert "!cancelled()" in cond and "always()" not in cond
    assert "needs.changes.outputs.full" not in cond, "the shards decide inside, not by an if"
    assert jobs["unit-tests"]["if"] == "${{ !cancelled() }}"
    assert jobs["unit-tests"]["name"] == "Unit tests"
    assert "paths" not in (yaml.safe_load(_PR_CHECK.read_text(encoding="utf-8"))[True]["pull_request"] or {})


def test_no_job_of_a_replaced_run_waits_for_a_runner():
    # Task 6761. A new push cancels the old run. A job with `always()` still asks
    # for a runner then, and the old run holds the concurrency group until it
    # gets one, so the new run waits. A plain `cancelled()` does the same.
    text = _PR_CHECK.read_text(encoding="utf-8")
    assert yaml.safe_load(text)["concurrency"]["cancel-in-progress"] is True
    for name, job in _jobs().items():
        cond = str(job.get("if", "")).replace("!cancelled()", "")
        assert not re.search(r"\b(always|cancelled)\(\)", cond), (
            f"{name}: this job keeps a cancelled run open. Use !cancelled()")


def test_the_frontend_unit_job_is_never_skipped_by_path():
    # Its tests read files across the whole repo.
    assert "if" not in _jobs()["frontend"]


def test_the_visual_review_line_runs_in_a_required_job():
    # The UI gate (DESIGN_SYSTEM.md §11). "Changed areas" is not a required
    # check, and a red `changes` job fails open, so the step lives in the
    # Frontend job. The body comes from the event FILE: an expression would
    # paste the body into the script, and the local CI cannot render one.
    step = _step("frontend", "Visual review line")
    run = step["run"]
    assert step["if"] == "!cancelled()"
    assert "${{" not in run
    assert "GITHUB_EVENT_PATH" in run
    assert "git fetch" in run and "--depth=1" in run
    assert "frontend=true" in run, "an unreadable diff must require the line"
    # Opus review of PR 2252 (P2): at depth 1, HEAD^2 does not resolve, so every PR
    # would need the line. The step reads HEAD^1..HEAD on the merge ref.
    checkout = _jobs()["frontend"]["steps"][0]
    assert "actions/checkout" in checkout.get("uses", ""), checkout
    assert checkout["with"]["fetch-depth"] == 2, checkout
    assert "^workbench/control_plane/src/" in run
    assert "^Visual review:" in run
    assert "github.event.pull_request.body" not in _PR_CHECK.read_text(encoding="utf-8")
    assert not any(s.get("name", "").startswith("Visual review") for s in _jobs()["changes"]["steps"])


def test_the_visual_review_line_reads_the_live_body_first():
    """CIV-8. A rerun replays the first EVENT, so the event body alone made a
    missing line cost a push and a whole run. The step reads the live body."""
    step = _step("frontend", "Visual review line")
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}"}
    assert "${{" not in step["run"]
    assert 'gh api "repos/${GITHUB_REPOSITORY}/pulls/${pr}"' in step["run"]
    assert "gh run rerun <run id> --failed" in step["run"]


_BASH = shutil.which("bash")


def _make_merge_repo(tmp_path: Path, *, pr_file: str, main_file: str | None = None, merge: bool = True):
    """A repo shaped like the pull_request checkout. HEAD is a merge commit.
    Its first parent is main, and main may be NEWER than the event base."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              check=True, env={**os.environ, "GIT_AUTHOR_NAME": "t",
                              "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                              "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()

    def put(rel: str) -> None:
        f = repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(rel, encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", rel)

    git("init", "-q", "-b", "main")
    put("a.txt")
    base = git("rev-parse", "HEAD")
    git("switch", "-q", "-c", "pr")
    put(pr_file)
    git("switch", "-q", "main")
    if main_file:
        put(main_file)
    if merge:
        git("merge", "-q", "--no-ff", "-m", "merge", "pr")
    else:
        git("switch", "-q", "pr")
    return repo, base


def _run_visual_review(tmp_path: Path, *, event_body, live: str | None, token: bool = True,
                       touch_frontend: bool = True, event: bool = True,
                       main_frontend: bool = False, merge: bool = True):
    """Run the step's script in a tiny repo, with a `gh` shim for the live body."""
    repo, base = _make_merge_repo(
        tmp_path,
        pr_file="workbench/control_plane/src/x.ts" if touch_frontend else "docs/x.md",
        main_file="workbench/control_plane/src/main_only.ts" if main_frontend else "b.txt",
        merge=merge)
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps({"pull_request": {"number": 77, "body": event_body,
                                               "base": {"sha": base}}}), encoding="utf-8")
    shim = tmp_path / "bin"
    shim.mkdir()
    gh = shim / "gh"
    gh.write_text("#!/usr/bin/env bash\n" + (
        f"printf '%s' {json.dumps(live)}\n" if live is not None
        else "echo '{\"message\":\"Bad credentials\"}'\nexit 1\n"), encoding="utf-8")
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{shim}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r"}
    env.pop("GH_TOKEN", None)
    if token:
        env["GH_TOKEN"] = "t"
    if event:
        env["GITHUB_EVENT_PATH"] = str(ev)
    else:
        env["GITHUB_EVENT_PATH"] = str(tmp_path / "missing.json")
    run = _step("frontend", "Visual review line")["run"]
    return subprocess.run([_BASH or "bash", "-eo", "pipefail", "-c", run], cwd=repo, env=env, capture_output=True, text=True)


_LINE = "Visual review: no UI change"


@pytest.mark.skipif(shutil.which("bash") is None or (os.name == "nt" and not os.environ.get("RUN_BASH_FENCES")),
                    reason="needs a POSIX bash")
@pytest.mark.parametrize("kw,code,says", [
    # the live body names the review, the event body does not: pass (the fix)
    (dict(event_body="x", live=_LINE), 0, "live body"),
    # the live body lost the line after the event had it: the live body wins
    (dict(event_body=_LINE, live="no line"), 1, "no line of its body"),
    # the API fails: the event body decides, a line in it passes
    (dict(event_body=_LINE, live=None), 0, "event is checked"),
    # the API fails and the event body has no line: fail closed
    (dict(event_body="x", live=None), 1, "no line of its body"),
    # no token (a fork PR or the local CI): the event body decides
    (dict(event_body="x", live=_LINE, token=False), 1, "no line of its body"),
    # an empty live body is a body: it has no line
    (dict(event_body=_LINE, live=""), 1, "no line of its body"),
    # a PR that changes nothing under the control plane needs no line
    (dict(event_body="x", live="x", touch_frontend=False), 0, "no change under"),
    # no event file (the local CI): nothing to check
    (dict(event_body="x", live="x", event=False), 0, "no pull request event"),
    # CIV-39. Main moved after the event and gained a frontend change. The PR has none.
    (dict(event_body="x", live="x", touch_frontend=False, main_frontend=True), 0, "no change under"),
    # CIV-39. The PR changes the frontend while main also moved: the line is still required.
    (dict(event_body="x", live="x", main_frontend=True), 1, "no line of its body"),
    # CIV-39. HEAD is not a merge commit: fail closed, the line is required.
    (dict(event_body="x", live="x", touch_frontend=False, merge=False), 1, "no line of its body"),
])
def test_the_visual_review_line_step_behaves(tmp_path, kw, code, says):
    got = _run_visual_review(tmp_path, **kw)
    assert got.returncode == code, got.stdout + got.stderr
    assert says in got.stdout + got.stderr, got.stdout + got.stderr




def test_the_ux_review_line_runs_in_the_frontend_job_and_warns_in_build():
    """Task 5593 (STU-UX-2). The "UX review:" line sits beside "Visual review:".
    It WARNS in build and BLOCKS with the `harden` label, so it turns no open
    PR red in build. It reads the body from the event FILE or the API, never
    from an expression."""
    step = _step("frontend", "UX review line")
    run = step["run"]
    assert step["if"] == "!cancelled()"
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}"}
    assert "${{" not in run
    assert "GITHUB_EVENT_PATH" in run
    assert "^workbench/control_plane/src/" in run
    assert "^UX review:" in run
    assert "grep -qx harden" in run
    assert "UX_RUBRIC.md" in run
    names = [s.get("name", "") for s in _jobs()["frontend"]["steps"]]
    assert names.index(step["name"]) == names.index(_step("frontend", "Visual review line")["name"]) + 1
    template = (_ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")
    assert "\nUX review:" in template and "\nVisual review:" in template
    assert (_ROOT / "workbench/control_plane/UX_RUBRIC.md").is_file()


def _run_ux_review(tmp_path: Path, *, event_body: str, live_body: str | None, live_labels=(),
                   event_labels=(), touch_frontend: bool = True, event: bool = True):
    """Run the UX step's script in a tiny repo, with a `gh` shim for the live PR."""
    repo, base = _make_merge_repo(
        tmp_path, pr_file="workbench/control_plane/src/x.ts" if touch_frontend else "docs/x.md")
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps({"pull_request": {
        "number": 77, "body": event_body, "base": {"sha": base},
        "labels": [{"name": n} for n in event_labels]}}), encoding="utf-8")
    shim = tmp_path / "bin"
    shim.mkdir()
    live = json.dumps({"body": live_body, "labels": [{"name": n} for n in live_labels]})
    gh = shim / "gh"
    gh.write_text("#!/usr/bin/env bash\n" + (
        f"printf '%s' {json.dumps(live)}\n" if live_body is not None
        else "echo '{\"message\":\"Bad credentials\"}'\nexit 1\n"), encoding="utf-8")
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{shim}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r", "GH_TOKEN": "t"}
    env["GITHUB_EVENT_PATH"] = str(ev if event else tmp_path / "missing.json")
    run = _step("frontend", "UX review line")["run"]
    return subprocess.run([_BASH or "bash", "-eo", "pipefail", "-c", run], cwd=repo, env=env,
                          capture_output=True, text=True)


_UX = "UX review: P0 0, P1 0, P2 1, P3 0"


@pytest.mark.skipif(shutil.which("bash") is None or (os.name == "nt" and not os.environ.get("RUN_BASH_FENCES")),
                    reason="needs a POSIX bash")
@pytest.mark.parametrize("kw,code,says", [
    # the live body names the UX review: pass
    (dict(event_body="x", live_body=_UX), 0, "names its UX review"),
    # no line in build: a warning, and the step passes
    (dict(event_body="x", live_body="Visual review: no UI change"), 0, "::warning::"),
    # no line with the live harden label: it blocks
    (dict(event_body="x", live_body="x", live_labels=("harden",)), 1, "::error::"),
    # the live label wins over the event: the label came after the event
    (dict(event_body="x", live_body="x", live_labels=("harden",), event_labels=()), 1, "::error::"),
    # the API fails: the event decides, and its harden label blocks
    (dict(event_body="x", live_body=None, event_labels=("harden",)), 1, "::error::"),
    # the API fails: a line in the event body passes
    (dict(event_body=_UX, live_body=None, event_labels=("harden",)), 0, "names its UX review"),
    # a placeholder is not a review
    (dict(event_body="x", live_body="UX review: <the count>", live_labels=("harden",)), 1, "::error::"),
    # no change under the control plane: no line needed
    (dict(event_body="x", live_body="x", live_labels=("harden",), touch_frontend=False), 0, "no change under"),
    # no event file (the local CI): nothing to check
    (dict(event_body="x", live_body="x", event=False), 0, "no pull request event"),
])
def test_the_ux_review_line_step_behaves(tmp_path, kw, code, says):
    got = _run_ux_review(tmp_path, **kw)
    assert got.returncode == code, got.stdout + got.stderr
    assert says in got.stdout + got.stderr, got.stdout + got.stderr


@pytest.mark.skipif(_BASH is None or os.name == "nt", reason="needs a POSIX bash")
@pytest.mark.parametrize("cmd,code,says", [
    ("true", 0, ""),
    ("false", 0, "::warning::"),
])
def test_ci_advisory_outside_a_pr_never_blocks(cmd, code, says):
    env = {k: v for k, v in os.environ.items() if k != "PR"}
    res = subprocess.run([_BASH, str(_ADVISORY), "a check", "--", cmd], capture_output=True, text=True, env=env)
    assert res.returncode == code
    assert says in res.stdout


def test_the_changes_job_reads_the_pr_own_change_on_the_merge_ref():
    """CIV-29b. The diff is HEAD^1..HEAD, so a main that moved after the event
    adds nothing to the PR. The old BASE...HEAD range did (PR 2213)."""
    run = _jobs()["changes"]["steps"][-1]["run"]
    assert "HEAD^2" in run and "HEAD^1 HEAD" in run


def _run_changes_diff(tmp_path: Path, **kw):
    repo, base = _make_merge_repo(tmp_path, **kw)
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    env = {**os.environ, "BASE": base, "GITHUB_OUTPUT": str(out)}
    run = _jobs()["changes"]["steps"][-1]["run"]
    done = subprocess.run([_BASH or "bash", "-eo", "pipefail", "-c", run], cwd=repo, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line)


@pytest.mark.skipif(shutil.which("bash") is None or (os.name == "nt" and not os.environ.get("RUN_BASH_FENCES")),
                    reason="needs a POSIX bash")
@pytest.mark.parametrize("kw,frontend", [
    # tests and docs only, while main gained a UI change after the event: no browser suite
    (dict(pr_file="tests/unit/t.py", main_file="workbench/control_plane/src/m.ts"), "false"),
    # the PR changes the UI: the browser suite runs
    (dict(pr_file="workbench/control_plane/src/x.ts", main_file="b.txt"), "true"),
    # HEAD is no merge commit: the old range runs, and a UI change still counts
    (dict(pr_file="workbench/control_plane/e2e/x.spec.ts", main_file="b.txt", merge=False), "true"),
])
def test_the_changes_job_frontend_output(tmp_path, kw, frontend):
    assert _run_changes_diff(tmp_path, **kw)["frontend"] == frontend


def test_the_gate_step_diffs_against_the_first_parent_on_a_merge_ref():
    """CIV-29b. `--gate --base` gets HEAD^1 on a merge ref, so main's later
    change cannot widen the unit selection. No merge commit keeps $BASE."""
    step = next(s for s in _jobs()["changes"]["steps"] if s.get("id") == "gate")
    run = step["run"]
    assert 'gate_base="$BASE"' in run
    assert 'git rev-parse -q --verify HEAD^2' in run and 'gate_base="HEAD^1"' in run
    assert '--gate --base "$gate_base"' in run
    assert '--gate --base "$BASE"' not in run


def test_the_lists_are_sorted_unique_and_one_entry_a_line():
    """CIV-HS (task 3284): a PR that adds one name lands it at its sorted place,
    not at the tail. Two PRs then edit different lines, and merge with no
    conflict unless their names are neighbours. docs/merge_hotspots.md."""
    data = json.loads((_ROOT / "tests/fences.json").read_text(encoding="utf-8"))
    lists = {f"{lang}.{tier}": data[lang][tier] for lang in ("python", "ts") for tier in ("safety", "process")}
    lists["r8.must_run"] = data["r8"]["must_run"]
    lists["r8.never_skip"] = data["r8"]["never_skip"]
    for name, items in lists.items():
        assert items == sorted(set(items)), f"{name} must be sorted with no repeat"
    text = (_ROOT / "tests/fences.json").read_text(encoding="utf-8")
    assert not [ln for ln in text.splitlines() if ln.count('"tests/') > 1], "one entry on a line"
