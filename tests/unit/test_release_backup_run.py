"""Task 6921: GitHub's backup run does not release a slot a second time (R7 fence).

Spec: ``project-docs/specs/ci_velocity.md``, "One line for each workflow file".

The home box dispatches each slot. GitHub's crons are the backup, and GitHub
starts them mostly 2 to 8 hours late. Until 2026-12-27 each one ran the full release
again, in the same line of ``deploy.yml`` as the next release. Now the first job
of a cron run asks for a run of the box, and it ends there when one exists.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit.test_daily_release import _BASH, _crons, _eval, needs_bash
from tests.unit.test_release_gate import NIGHTLY, PLAIN, PUSH, SCHEDULE, _needs, _yaml

JOB = "release-commit"
READS = "needs.release-commit.outputs.stand_down != 'true'"


def _step() -> dict:
    return next(s for s in _yaml("deploy.yml")["jobs"][JOB]["steps"] if s.get("id") == "backup")


def _run(tmp: Path, at: str, runs: list[dict] | None, attempt: str = "1") -> tuple[str, str, str]:
    """Run the step at the UTC time `at`. The fake GitHub holds `runs`, and
    None makes the API fail. Return stand_down, the log and the query."""
    now = int(dt.datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC).timestamp())
    bin_, out, asked = tmp / "bin", tmp / "out", tmp / "asked"
    bin_.mkdir(exist_ok=True)
    out.write_text("", encoding="utf-8")
    (tmp / "runs.json").write_text(json.dumps(runs or []), encoding="utf-8")
    # The API answers with the runs created at or after `created`, newest first.
    keep = ('{workflow_runs: ([.[] | select(.created_at >= $since)] | sort_by(.created_at) | reverse)}')
    (bin_ / "gh").write_text(
        "#!/bin/bash\n"
        f"echo \"$2\" >> {shlex.quote(str(asked))}\n"
        + ("exit 1\n" if runs is None else
           'since="${2#*created=>=}"; since="${since%%&*}"\n'
           '[ "$1" = api ] && [ "$3" = --jq ] || exit 9\n'
           f"jq --arg since \"$since\" {shlex.quote(keep)} {shlex.quote(str(tmp / 'runs.json'))} | jq -r \"$4\"\n"),
        encoding="utf-8")
    (bin_ / "date").write_text(
        f'#!/bin/sh\nif [ "$*" = "-u +%s" ]; then echo {now}; else exec {shutil.which("date")} "$@"; fi\n',
        encoding="utf-8")
    for name in ("gh", "date"):
        (bin_ / name).chmod(0o755)
    step = _step()
    env = {**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "GITHUB_OUTPUT": str(out),
           "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ATTEMPT": attempt, "SLOTS": step["env"]["SLOTS"]}
    done = subprocess.run([_BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]], env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0 or runs is None, done.stdout + done.stderr
    return (out.read_text(encoding="utf-8").strip(), done.stdout,
            asked.read_text(encoding="utf-8") if asked.exists() else "")


def _box(at: str, status: str = "completed", conclusion: str | None = "success",
         title: str = "deploy (nightly)") -> dict:
    return {"id": 7, "created_at": at, "display_title": title, "status": status, "conclusion": conclusion}


@needs_bash
@pytest.mark.parametrize(("at", "runs", "ends"), [
    # 2026-12-27: the 05:30 cron came at 11:56, and the box had shipped the slot.
    ("2026-12-27 11:56", [_box("2026-12-27T05:30:04Z")], True),
    ("2026-12-27 08:00", [_box("2026-12-27T05:30:04Z", "queued", None)], True),
    ("2026-12-27 08:00", [_box("2026-12-27T05:30:04Z", "in_progress", None)], True),
    # The box did not start the slot: this is what the backup is for.
    ("2026-12-27 08:00", [], False),
    ("2026-12-27 08:00", [_box("2026-12-26T21:30:04Z")], False),
    # A run of the box that shipped nothing. The backup tries, as before.
    ("2026-12-27 08:00", [_box("2026-12-27T05:30:04Z", conclusion="failure")], False),
    ("2026-12-27 08:00", [_box("2026-12-27T05:30:04Z", conclusion="cancelled")], False),
    ("2026-12-27 08:00", [_box("2026-12-27T05:30:04Z", conclusion="failure"),
                          _box("2026-12-27T07:10:00Z", "queued", None)], True),
    # A person's hotfix is no slot run.
    ("2026-12-27 08:00", [_box("2026-12-27T06:00:00Z", title="deploy")], False),
    # The 21:30 slot, after midnight.
    ("2026-12-28 00:57", [_box("2026-12-27T21:30:01Z")], True),
    ("2026-12-28 00:57", [_box("2026-12-27T13:30:01Z")], False),
    # A cron that waited for its slot sees the run of that slot, not the last one.
    ("2026-12-27 13:32", [_box("2026-12-27T05:30:04Z"), _box("2026-12-27T13:30:01Z", "queued", None)], True),
    ("2026-12-27 13:32", [_box("2026-12-27T05:30:04Z")], False),
])
def test_a_backup_run_ends_only_when_the_box_has_the_slot(tmp_path: Path, at: str, runs: list[dict],
                                                          ends: bool) -> None:
    said, log, _ = _run(tmp_path, at, runs)
    assert said == ("stand_down=true" if ends else ""), log


@needs_bash
def test_no_answer_of_github_lets_the_backup_go_on(tmp_path: Path) -> None:
    said, log, asked = _run(tmp_path, "2026-12-27 08:00", None)
    assert said == "" and "event=workflow_dispatch&branch=main&created=>=2026-12-27T05:30:00Z" in asked, log
    step = _step()
    assert step["continue-on-error"] is True and step["timeout-minutes"] <= 5


@needs_bash
def test_a_rerun_of_a_person_goes_on(tmp_path: Path) -> None:
    said, _, asked = _run(tmp_path, "2026-12-27 11:56", [_box("2026-12-27T05:30:04Z")], attempt="2")
    assert (said, asked) == ("", "")


# ── What the answer stops ────────────────────────────────────────────────────


def _starts(name: str, ctx: dict, stand_down: str) -> bool:
    cond = str(_yaml("deploy.yml")["jobs"][name].get("if", "${{ true }}"))
    return bool(_eval(cond, {"github.ref": "refs/heads/main", **ctx,
                             "needs.release-commit.outputs.stand_down": stand_down}))


def test_only_a_cron_run_can_end_early() -> None:
    job = _yaml("deploy.yml")["jobs"][JOB]
    assert _step()["if"] == "${{ github.event_name == 'schedule' }}"
    assert job["outputs"]["stand_down"] == "${{ steps.backup.outputs.stand_down }}"
    assert job["permissions"]["actions"] == "read"
    # After the wait, so a cron just before a slot sees the run of the box.
    names = [s.get("id") or s.get("name") or s["uses"] for s in job["steps"]]
    assert names == ["Wait for the slot", "backup", "actions/checkout@v5", "pick"]
    for step in job["steps"][2:]:
        assert "steps.backup.outputs.stand_down != 'true'" in step["if"]


def test_a_backup_run_that_ends_starts_no_other_job() -> None:
    jobs = _yaml("deploy.yml")["jobs"]
    for name in ("workbench-types", "test", "r8-suite", "release-gate"):
        assert JOB in _needs(jobs[name]) and READS in jobs[name]["if"], name
        assert not _starts(name, SCHEDULE, "true"), name
        assert _starts(name, SCHEDULE, ""), name
        assert _starts(name, NIGHTLY, "") and _starts(name, PLAIN, ""), name
    for name in ("workbench-types", "test"):
        assert _starts(name, PUSH, ""), f"{name}: a push gives no answer, and it must run"
    # `publish-release` needs a green type check and a green gate. Both skip.
    ship = str(jobs["publish-release"]["if"])
    for needed in ("needs.workbench-types.result == 'success'", "needs.release-gate.result == 'success'"):
        assert needed in ship


def test_the_step_knows_the_slots_of_the_crons() -> None:
    minutes = [str(int(h) * 60 + int(m)) for m, h, *_ in (c.split() for c in _crons(_yaml("deploy.yml")))]
    assert _step()["env"]["SLOTS"].split() == minutes
    # The box names its run "nightly" (`run-name`), and the step looks for it.
    assert re.search(r"inputs\.nightly && 'deploy \(nightly\)'", _yaml("deploy.yml")["run-name"])
