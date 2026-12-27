"""Task 6921: a merge does not stand in front of a release (R7 fence).

Spec: ``project-docs/specs/ci_velocity.md``.

GitHub gives this account 20 jobs at once. We measured that the waiting jobs of
one workflow FILE start in turn. GitHub does not document it. On 2026-12-27 each merge put five jobs into the line of
``deploy.yml``, and the job ``Lint & type-check`` of the 05:30 release waited
behind 23 of them. Two of the five did nothing that anybody read. These tests
hold the two rules of the note in ``deploy.yml``.
"""

from __future__ import annotations

from tests.unit.test_daily_release import _eval
from tests.unit.test_release_gate import NIGHTLY, PLAIN, PUSH, SCHEDULE, _needs, _yaml


def _takes_a_runner(ctx: dict) -> set[str]:
    """The jobs of deploy.yml itself that start on this kind of run, when all
    is green. A job that calls unit-batch.yml waits in the line of that file."""
    jobs = _yaml("deploy.yml")["jobs"]
    full = {"github.ref": "refs/heads/main", "vars.RELEASE_HOLD": "",
            "needs.release-gate.outputs.open": "true", **ctx}
    full |= {f"needs.{n}.result": "success" for n in jobs}
    out: set[str] = set()
    for name, job in jobs.items():
        cond = str(job.get("if", "")).strip()
        # With no status function, GitHub also asks that no needed job skipped.
        plain = "always()" not in cond and "cancelled()" not in cond
        if plain and any(n not in out and "uses" not in jobs[n] for n in _needs(job)):
            continue
        if not cond or _eval(cond if cond.startswith("${{") else f"${{{{ {cond} }}}}", full):
            out.add(name)
    return {n for n in out if "uses" not in jobs[n]}


def test_a_push_adds_three_jobs_to_the_line_of_the_release() -> None:
    """The commit, its type check, and the mark of a green batch. The mark needs
    a green batch, and one batch tests many merges."""
    got = _takes_a_runner(PUSH) - {"deploy", "pull-delivery", "chat-smoke", "smoke", "release-record"}
    assert got == {"release-commit", "workbench-types", "mark-green"}, (
        "a job that a push adds to deploy.yml stands in front of the release. "
        "Put it in unit-batch.yml, or run it on a release only."
    )


def test_each_job_after_the_deploy_needs_a_release() -> None:
    """The set that the test above leaves out hangs off `publish-release`."""
    jobs = _yaml("deploy.yml")["jobs"]
    assert "needs.publish-release.result == 'success'" in jobs["deploy"]["if"]
    assert "publish-release" not in _takes_a_runner(PUSH)
    for name in ("pull-delivery", "chat-smoke", "smoke", "release-record"):
        assert "deploy" in _needs(jobs[name]), name


def test_the_suites_of_a_release_start_after_the_pick() -> None:
    """Each job between them costs one more wait in the line."""
    jobs = _yaml("deploy.yml")["jobs"]
    for name in ("test", "r8-suite", "workbench-types"):
        assert _needs(jobs[name]) == ["release-commit"], name
    assert _needs(jobs["release-commit"]) == []


def test_a_release_still_runs_each_check() -> None:
    for ctx in (SCHEDULE, NIGHTLY, PLAIN):
        got = _takes_a_runner(ctx)
        assert {"release-commit", "workbench-types", "r8-suite", "release-gate", "publish-release"} <= got
        assert "mark-green" not in got
