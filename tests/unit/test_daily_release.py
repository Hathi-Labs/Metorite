"""Production moves three times a day, at 05:30, 13:30 and 21:30 UTC
(CIV-21, D194). A merge moves `staging` and deploys nothing.

WS-38, ``project-docs/specs/staging_and_daily_release.md`` §4 and §5.6 phase 1.

Measured 2026-10-16: 36 gateway starts on production in 24 hours, because
every merge to ``main`` deployed. Each start ended every live agent run. The
owner asked for one production release a day. On 2026-11-07 the owner
moved to three release slots a day (CIV-21, D194).

What this file fences, in ``.github/workflows/deploy.yml``:

1. A push publishes ``staging`` and never ``release``, and never deploys.
2. The slot schedule and a manual dispatch publish ``release``, and the
   unit tests gate them. ``skip_tests`` on a dispatch is the only way past.
3. ``RELEASE_HOLD=1`` stops the schedule and says so. It does not stop a
   dispatch, which is a person's deliberate act.
4. The deploy waits for ``release`` to move, and sends that exact commit.
5. A schedule run that GitHub starts so late that it reaches the release
   outside the window of each slot waits for the next slot, and says so
   (spec §4.1a). A window opens 30 min before its slot: 21:00 to 04:00,
   05:00 to 12:00 and 13:00 to 20:00 UTC. A plain dispatch never waits.
6. CIV-13 (D178): the home box dispatches with ``nightly=true`` at each slot.
   A nightly dispatch is a nightly run: ``RELEASE_HOLD`` holds it, the window
   holds it, and it cannot skip the tests. A slot ships once. A nightly run
   does not publish when another nightly run published since the window of
   the current slot opened.

And in ``.github/workflows/vps-health.yml``: the hourly delivery check
compares the box with ``release``, not with ``main``. ``main`` is hours ahead
by design. It also names a slot that did not ship what waited for it (CIV-21b, task 2219).

The behaviour of ``vps_apply.sh`` with a named commit is fenced next door,
in ``test_deploy_target_ref.py``.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess

import pytest
import yaml

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_DEPLOY = _ROOT / ".github/workflows/deploy.yml"
_HEALTH = _ROOT / ".github/workflows/vps-health.yml"


def _load(path: pathlib.Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def deploy() -> dict:
    return _load(_DEPLOY)


def _gate_step(deploy: dict, step_id: str) -> dict:
    """The step `clock` or `once` of the gate of a release (task 6915)."""
    found = [s for s in deploy["jobs"]["release-gate"]["steps"] if s.get("id") == step_id]
    assert len(found) == 1, f"`release-gate` needs exactly one step with the id {step_id}"
    return found[0]


def _on(doc: dict) -> dict:
    # PyYAML reads the bare key `on` as the boolean True.
    return doc.get("on", doc.get(True))


def _if(job: dict) -> str:
    return " ".join(str(job.get("if", "")).split())


def _needs(job: dict) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


# ── 1. A push moves staging only ─────────────────────────────────────────────


def test_a_push_still_runs_the_workflow(deploy: dict) -> None:
    assert _on(deploy)["push"]["branches"] == ["main"]


def test_a_push_never_publishes_release(deploy: dict) -> None:
    assert "github.event_name != 'push'" in _if(deploy["jobs"]["publish-release"])


def test_the_deploy_runs_only_when_release_moved(deploy: dict) -> None:
    job = deploy["jobs"]["deploy"]
    assert "publish-release" in _needs(job), (
        "the deploy must wait for `release`. If it shipped a sha that `release` "
        "then failed to reach, the pull timer would roll the box back to "
        "`release` five minutes later."
    )
    assert _if(job) == "${{ always() && needs.publish-release.result == 'success' }}"


@pytest.mark.parametrize("name", ["pull-delivery", "chat-smoke", "smoke"])
def test_every_job_that_touches_the_box_hangs_off_the_deploy(deploy: dict, name: str) -> None:
    job = deploy["jobs"][name]
    assert "deploy" in _needs(job)
    assert "needs.deploy.result == 'success'" in _if(job)


def _after(jobs: dict, root: str) -> set[str]:
    """Every job that needs ``root``, directly or through another job."""
    out: set[str] = set()
    grew = True
    while grew:
        grew = False
        for name, job in jobs.items():
            if name not in out and ({root} | out) & set(_needs(job)):
                out.add(name)
                grew = True
    return out


def test_no_job_after_a_skipped_job_reads_a_bare_success(deploy: dict) -> None:
    """``success()`` is FALSE when any ancestor job SKIPPED. ``release-gate``
    and ``test`` skip on a ``skip_tests`` dispatch. So each job after them
    starts its ``if`` with ``always()``, or with ``!cancelled()`` where a cancel
    must stop the release. Each one tests the result that it needs. A bare ``success()`` skipped the smoke test on the
    dispatch of 2026-10-29 (run 40888027282)."""
    jobs = deploy["jobs"]
    after = _after(jobs, "release-gate") | _after(jobs, "test")
    assert {"publish-release", "deploy", "pull-delivery", "chat-smoke", "smoke"} <= after
    bare = sorted(n for n in after if not _if(jobs[n]).startswith(("${{ always()", "${{ !cancelled()")))
    assert not bare, f"these jobs skip when an earlier job skips: {bare}"
    # `always()` alone also runs after a FAILED job. So each job reads the
    # result that it needs. `release-gate` must turn red, not skip, so it
    # reads the results in its first step (test_release_gate.py).
    blind = sorted(
        n for n in after - {"release-gate"}
        if not re.search(r"needs\.[a-z-]+\.result ==", _if(jobs[n]))
    )
    assert not blind, f"these jobs run after a failed job: {blind}"


# ── 2. The schedule and the dispatch publish release, behind the tests ───────


# CIV-21 (D194): the three slots, in UTC, as (hour, minute).
_SLOTS = [(5, 30), (13, 30), (21, 30)]
# The window of each slot, in minutes of the UTC day, as (open, close).
# Each opens 30 min before its slot. The 21:30 window spans midnight.
# Each closes 6.5 h after its slot (the owner's answer on task 6915).
_WINDOWS = [(21 * 60, 4 * 60), (5 * 60, 12 * 60), (13 * 60, 20 * 60)]


def _crons(deploy: dict) -> list[str]:
    return [c["cron"] for c in _on(deploy)["schedule"]]


def _windows(deploy: dict) -> list[tuple[int, int]]:
    env = _gate_step(deploy, "clock")["env"]
    out = []
    for w in env["WINDOWS"].split():
        lo, hi = w.split("-")
        out.append((int(lo), int(hi)))
    return out


def _inside(minute: int, window: tuple[int, int]) -> bool:
    lo, hi = window
    if lo < hi:
        return lo <= minute < hi
    return minute >= lo or minute < hi


def test_the_slot_schedule_exists(deploy: dict) -> None:
    assert _crons(deploy) == ["30 5 * * *", "30 13 * * *", "30 21 * * *"], (
        "05:30, 13:30 and 21:30 UTC are 11:00, 19:00 and 03:00 IST (CIV-21, D194)"
    )


@pytest.mark.parametrize(("hour", "minute"), _SLOTS)
def test_each_slot_has_a_cron(deploy: dict, hour: int, minute: int) -> None:
    assert f"{minute} {hour} * * *" in _crons(deploy), f"the {hour:02d}:{minute:02d} UTC slot has no cron"


def test_a_dispatch_can_release_outside_the_clock(deploy: dict) -> None:
    inputs = _on(deploy)["workflow_dispatch"]["inputs"]
    assert {"reason", "skip_tests", "force", "reinstall", "nightly"} <= set(inputs)


def test_the_nightly_input_is_a_boolean_off_by_default(deploy: dict) -> None:
    """CIV-13: a person's dispatch stays a plain dispatch unless it asks."""
    nightly = _on(deploy)["workflow_dispatch"]["inputs"]["nightly"]
    assert nightly["type"] == "boolean"
    assert nightly["default"] is False


def test_the_tests_gate_the_release(deploy: dict) -> None:
    job = deploy["jobs"]["publish-release"]
    assert "test" in _needs(job)
    cond = _if(job)
    assert "needs.release-commit.result == 'success'" in cond
    assert "needs.test.result == 'success'" in cond
    # The one way past: a person's PLAIN dispatch with skip_tests. A nightly
    # dispatch with skip_tests does not publish (CIV-13).
    assert (
        "(github.event_name == 'workflow_dispatch' && inputs.skip_tests "
        "&& !inputs.nightly && needs.test.result == 'skipped')"
    ) in cond
    assert "github.ref == 'refs/heads/main'" in cond


def test_release_is_fast_forward_only(deploy: dict) -> None:
    body = "\n".join(s.get("run", "") for s in deploy["jobs"]["publish-release"]["steps"])
    # CIV-30: the release commit, which is green/main on a slot run.
    assert 'git push origin "${RELEASE_SHA}:refs/heads/release"' in body
    assert "--force" not in body and " -f " not in body


# ── 3. The hold switch ───────────────────────────────────────────────────────


def test_a_hold_stops_a_nightly_run_and_not_a_plain_dispatch(deploy: dict) -> None:
    cond = _if(deploy["jobs"]["publish-release"])
    assert (
        "!((github.event_name == 'schedule' || inputs.nightly) && vars.RELEASE_HOLD == '1')"
    ) in cond


def test_a_held_day_says_so(deploy: dict) -> None:
    job = deploy["jobs"]["release-hold"]
    assert _if(job) == (
        "${{ (github.event_name == 'schedule' || inputs.nightly) && vars.RELEASE_HOLD == '1' }}"
    )
    body = "\n".join(s.get("run", "") for s in job["steps"])
    assert "::warning" in body and "GITHUB_STEP_SUMMARY" in body


# ── 4. The deploy names its commit ───────────────────────────────────────────


def test_the_deploy_sends_its_own_sha(deploy: dict) -> None:
    raw = _DEPLOY.read_text(encoding="utf-8")
    assert '"DEPLOY_REF=${RELEASE_SHA} DEPLOY_FORCE=' in raw


# ── 5. A late schedule run waits for the next slot ──────────────────────────


def test_a_late_nightly_run_waits_for_the_next_slot(deploy: dict) -> None:
    job = deploy["jobs"]["release-gate"]
    assert _if(_gate_step(deploy, "clock")) == (
        "${{ (github.event_name == 'schedule' || inputs.nightly) "
        "&& vars.RELEASE_HOLD != '1' }}"
    ), "nightly runs only, and not on a held day, which release-hold reports"
    # After every test shard, and after every other check of this job.
    assert {"test", "r8-suite"} <= set(_needs(job))
    # `once` writes `open` when the clock is open. A crash of `once` before
    # it writes falls back to the clock: the release ships (fail open, CIV-13).
    assert job["outputs"]["open"] == "${{ steps.once.outputs.open || steps.clock.outputs.open }}"
    # A renamed step id would leave `open` empty, and hold every slot.
    assert [s["id"] for s in job["steps"] if "id" in s] == ["clock", "once"]
    publish = deploy["jobs"]["publish-release"]
    assert "release-gate" in _needs(publish)
    # Empty reads as closed, so a failed clock step holds the release.
    assert (
        "(!(github.event_name == 'schedule' || inputs.nightly) "
        "|| needs.release-gate.outputs.open == 'true')"
    ) in _if(publish), "a plain dispatch never waits, and a nightly run waits outside the window"


def test_the_gate_reads_the_actions_api_for_the_dedupe(deploy: dict) -> None:
    job = deploy["jobs"]["release-gate"]
    assert job["permissions"] == {"contents": "read", "actions": "read"}, "read only, and nothing else"
    once = _gate_step(deploy, "once")
    assert once["if"] == "${{ steps.clock.outputs.open == 'true' }}"
    assert once["env"]["GH_TOKEN"] == "${{ github.token }}"
    # The jobs API names a job by its `name:`. A renamed job would never match.
    assert once["env"]["PUBLISH_JOB"] == deploy["jobs"]["publish-release"]["name"]
    assert once["env"]["GATE_JOB"] == deploy["jobs"]["release-gate"]["name"]


def test_the_run_name_marks_a_nightly_dispatch(deploy: dict) -> None:
    """The runs API does not return the inputs. So a nightly dispatch says
    "nightly" in its run name, and the dedupe and the box script read that.
    A push keeps its commit message, and every other run keeps "deploy"."""
    assert deploy["run-name"] == (
        "${{ inputs.nightly && 'deploy (nightly)' "
        "|| github.event_name == 'push' && github.event.head_commit.message "
        "|| 'deploy' }}"
    )


def test_the_windows_are_the_planned_windows(deploy: dict) -> None:
    assert _windows(deploy) == _WINDOWS, (
        "21:00 to 04:00, 05:00 to 12:00 and 13:00 to 20:00 UTC (CIV-21, D194, task 6915)"
    )


@pytest.mark.parametrize(("hour", "minute"), _SLOTS)
def test_each_slot_has_its_window(deploy: dict, hour: int, minute: int) -> None:
    """Each window opens 30 min before its slot. Move a window with its
    cron, or an on-time run of that slot is held each day."""
    planned = hour * 60 + minute
    mine = [w for w in _windows(deploy) if w[0] == planned - 30]
    assert len(mine) == 1, f"the {hour:02d}:{minute:02d} UTC slot has no window"
    assert _inside(planned, mine[0]), "an on-time run must find the window open"


def test_each_cron_finds_a_window_open(deploy: dict) -> None:
    for cron in _crons(deploy):
        minute, hour = (int(p) for p in cron.split()[:2])
        assert any(_inside(hour * 60 + minute, w) for w in _windows(deploy)), cron


def test_the_windows_do_not_overlap(deploy: dict) -> None:
    """Two windows that overlap would let one slot see the release of the
    other as its own, and the step `once` would hold it."""
    windows = _windows(deploy)
    for minute in range(24 * 60):
        inside = [w for w in windows if _inside(minute, w)]
        assert len(inside) <= 1, f"minute {minute} is in {inside}"


def _bash() -> str | None:
    if os.name == "nt":
        # Git's bash, not WSL's bash.exe, as in test_gateway_drain.py.
        git_bash = pathlib.Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


_BASH = _bash()


@pytest.mark.skipif(_BASH is None, reason="no bash on this machine")
@pytest.mark.parametrize(("clock", "attempt", "is_open"), [
    ("2059", "1", False), ("2100", "1", True), ("2130", "1", True), ("2359", "1", True),
    ("0000", "1", True), ("0200", "1", True), ("0359", "1", True), ("0400", "1", False),
    # CIV-21: the 05:30 and 13:30 slots. 08 and 09 are not octal, and 10#
    # reads them as base 10.
    ("0459", "1", False), ("0500", "1", True), ("0530", "1", True),
    ("0806", "1", True), ("0959", "1", True), ("1000", "1", True),
    ("1159", "1", True), ("1200", "1", False), ("1259", "1", False), ("1300", "1", True),
    ("1330", "1", True), ("1800", "1", True), ("1959", "1", True),
    ("2000", "1", False),
    # A person's rerun of a held run releases, as a dispatch does.
    ("0430", "2", True), ("1200", "3", True),
])
def test_the_window_reads_the_clock(deploy: dict, tmp_path: pathlib.Path,
                                    clock: str, attempt: str, is_open: bool) -> None:
    step = _gate_step(deploy, "clock")
    # CIV-30c: one read gives the minute of the day and the Unix time.
    assert '''read -r hm epoch <<< "$(date -u '+%H%M %s')"''' in step["run"], "it reads the real clock"
    out, summary = tmp_path / "out", tmp_path / "summary"
    # A shell function shadows `date`, so the step's own text runs unchanged.
    # The Unix time is the same minute on 2026-11-05. The run picked at the
    # slot itself, as the box's run does, so this test reads the window
    # alone. test_green_slot.py fences the pick time (CIV-30c).
    import datetime as _dt
    at = _dt.datetime(2026, 11, 5, int(clock[:2]), int(clock[2:]), tzinfo=_dt.UTC)
    epoch = int(at.timestamp())
    picked = epoch
    for h, m in _SLOTS:
        for day in (-1, 0):
            slot = at.replace(hour=h, minute=m) + _dt.timedelta(days=day)
            if _dt.timedelta(minutes=-30) <= at - slot < _dt.timedelta(hours=6, minutes=30):
                picked = int(slot.timestamp())
    script = f"date() {{ echo {clock} {epoch}; }}\n" + step["run"]
    # GITHUB_RUN_ATTEMPT is pinned: a rerun of CI itself sets it to 2.
    env = {**os.environ, **{k: v for k, v in step["env"].items() if "${{" not in v},
           "PICKED_AT": str(picked), "GITHUB_RUN_ATTEMPT": attempt,
           "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)}
    done = subprocess.run([_BASH, "-c", script], env=env, capture_output=True,
                          text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert out.read_text(encoding="utf-8").strip() == f"open={'true' if is_open else 'false'}"
    if is_open:
        assert not summary.exists()
    else:
        assert "::warning title=Release waits for the next slot::" in done.stdout
        text = summary.read_text(encoding="utf-8")
        assert "Release WAITS" in text and "The next slot ships." in text


# ── 6. Each kind of run, through the release conditions (CIV-13) ─────────────
#
# A small evaluator for the three `if` lines. It reads only `&&`, `||`, `!`,
# brackets, `==`, `!=`, names and quoted strings. That is all those lines use.
# It follows GitHub's rules: `&&` and `||` give an operand, not a boolean,
# and a missing input is null, which is falsy.

_TOKEN = re.compile(r"\s*(\(|\)|&&|\|\||!=|==|!|'[^']*'|[A-Za-z_][\w.\-]*(?:\(\))?)")


def _tokens(expr: str) -> list[str]:
    out, pos = [], 0
    expr = expr.strip()
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        assert m, f"cannot read {expr[pos:]!r}"
        out.append(m.group(1))
        pos = m.end()
    return out


def _eval(expr: str, ctx: dict) -> object:
    expr = expr.strip()
    assert expr.startswith("${{") and expr.endswith("}}")
    toks = _tokens(expr[3:-2])
    pos = 0

    def peek() -> str | None:
        return toks[pos] if pos < len(toks) else None

    def take() -> str:
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def primary() -> object:
        tok = take()
        if tok == "(":
            val = or_()
            assert take() == ")"
            return val
        if tok == "!":
            return not primary()
        if tok.startswith("'"):
            return tok[1:-1]
        if tok in ("always()", "success()"):
            return True
        if tok in ("true", "false"):
            return tok == "true"
        return ctx.get(tok)

    def cmp() -> object:
        left = primary()
        while peek() in ("==", "!="):
            op = take()
            right = primary()
            left = (left == right) if op == "==" else (left != right)
        return left

    def and_() -> object:
        left = cmp()
        while peek() == "&&":
            take()
            right = cmp()
            left = right if left else left
        return left

    def or_() -> object:
        left = and_()
        while peek() == "||":
            take()
            right = and_()
            left = left if left else right
        return left

    val = or_()
    assert pos == len(toks), f"unread tokens: {toks[pos:]}"
    return val


def _ctx(event: str, *, nightly: bool | None = None, skip_tests: bool | None = None,
         hold: str = "", test: str = "success", window_open: str = "",
         gate: str | None = None, types: str = "success") -> dict:
    # `release-gate` runs on the same release events as `test`, and a
    # `skip_tests` dispatch skips both. So its result follows `test` here.
    return {
        "github.event_name": event,
        "github.ref": "refs/heads/main",
        "inputs.nightly": nightly,
        "inputs.skip_tests": skip_tests,
        "vars.RELEASE_HOLD": hold,
        "needs.release-commit.result": "success",
        # Task 6303: the type check gates every release, skip_tests too.
        "needs.workbench-types.result": types,
        "needs.test.result": test,
        "needs.release-gate.result": test if gate is None else gate,
        "needs.release-gate.outputs.open": window_open,
    }


def _runs(deploy: dict, job: str, ctx: dict) -> bool:
    return bool(_eval(str(deploy["jobs"][job]["if"]), ctx))


def _reads_the_clock(deploy: dict, ctx: dict) -> bool:
    return _runs(deploy, "release-gate", ctx) and bool(_eval(_gate_step(deploy, "clock")["if"], ctx))


def test_a_plain_dispatch_is_not_held(deploy: dict) -> None:
    """A plain dispatch behaves as before CIV-13: no hold, no window."""
    ctx = _ctx("workflow_dispatch", nightly=False, skip_tests=False, hold="1")
    assert not _runs(deploy, "release-hold", ctx)
    assert not _reads_the_clock(deploy, ctx)
    assert _runs(deploy, "publish-release", ctx), "RELEASE_HOLD does not stop a person"
    # With skip_tests the test job skips, and a plain dispatch still publishes.
    ctx = _ctx("workflow_dispatch", nightly=False, skip_tests=True, test="skipped")
    assert _runs(deploy, "publish-release", ctx)


def test_a_nightly_dispatch_is_held_by_release_hold(deploy: dict) -> None:
    ctx = _ctx("workflow_dispatch", nightly=True, hold="1", window_open="true")
    assert _runs(deploy, "release-hold", ctx)
    assert not _reads_the_clock(deploy, ctx)
    assert not _runs(deploy, "publish-release", ctx)


def test_a_nightly_dispatch_obeys_the_window(deploy: dict) -> None:
    ctx = _ctx("workflow_dispatch", nightly=True)
    assert _reads_the_clock(deploy, ctx)
    for shut in ("", "false"):
        assert not _runs(deploy, "publish-release", {**ctx, "needs.release-gate.outputs.open": shut})
    assert _runs(deploy, "publish-release", {**ctx, "needs.release-gate.outputs.open": "true"})
    # A red gate holds a nightly release, even with an open window.
    for gate in ("failure", "cancelled", "skipped"):
        held = {**_ctx("workflow_dispatch", nightly=True, gate=gate),
                "needs.release-gate.outputs.open": "true"}
        assert not _runs(deploy, "publish-release", held), gate


def test_a_nightly_dispatch_cannot_skip_the_tests(deploy: dict) -> None:
    ctx = _ctx("workflow_dispatch", nightly=True, skip_tests=True, test="skipped",
               window_open="true")
    assert not _runs(deploy, "publish-release", ctx)


def test_the_schedule_still_releases_as_before(deploy: dict) -> None:
    ctx = _ctx("schedule", window_open="true")
    assert _reads_the_clock(deploy, ctx)
    assert _runs(deploy, "publish-release", ctx)
    assert not _runs(deploy, "publish-release", {**ctx, "needs.release-gate.outputs.open": "false"})
    held = _ctx("schedule", hold="1", window_open="true")
    assert _runs(deploy, "release-hold", held)
    assert not _runs(deploy, "publish-release", held)


@pytest.mark.parametrize("types", ["failure", "cancelled", "skipped"])
@pytest.mark.parametrize("kind", ["schedule", "nightly", "plain skip_tests"])
def test_a_type_check_that_did_not_pass_publishes_nothing(
        deploy: dict, kind: str, types: str) -> None:
    """Task 6303: the box build skips the type check, so this job is the
    check. No release passes it, and `skip_tests` is no way past it."""
    ctx = {
        "schedule": _ctx("schedule", window_open="true"),
        "nightly": _ctx("workflow_dispatch", nightly=True, window_open="true"),
        "plain skip_tests": _ctx("workflow_dispatch", nightly=False, skip_tests=True,
                                 test="skipped"),
    }[kind]
    assert _runs(deploy, "publish-release", ctx), "the green case must publish"
    assert not _runs(deploy, "publish-release", {**ctx, "needs.workbench-types.result": types})


def test_a_push_never_releases_or_reads_the_window(deploy: dict) -> None:
    ctx = _ctx("push", window_open="true")
    for job in ("release-hold", "release-gate", "publish-release"):
        assert not _runs(deploy, job, ctx), job


@pytest.mark.parametrize(("ctx", "title"), [
    ({"inputs.nightly": True, "github.event_name": "workflow_dispatch"}, "deploy (nightly)"),
    ({"inputs.nightly": False, "github.event_name": "workflow_dispatch"}, "deploy"),
    ({"github.event_name": "schedule"}, "deploy"),
    ({"github.event_name": "push", "github.event.head_commit.message": "WS-1: a fix (#9)"},
     "WS-1: a fix (#9)"),
])
def test_the_run_name_of_each_kind_of_run(deploy: dict, ctx: dict, title: str) -> None:
    assert _eval(deploy["run-name"], ctx) == title


# ── 7. A slot ships once (CIV-13, CIV-21) ───────────────────────────────────

_REPO_ENV = {"GITHUB_REPOSITORY": "Hathi-Labs/Metorite", "GITHUB_RUN_ID": "500",
             "GITHUB_SERVER_URL": "https://github.com"}

# A fake `gh`. It writes each call to calls.log, and it answers from files in
# FAKE_DIR. FAKE_FAIL=1 makes every call fail, as a down API does.
_FAKE_GH = r"""#!/usr/bin/env bash
echo "$*" >> "$FAKE_DIR/calls.log"
[ "${FAKE_FAIL:-0}" = 1 ] && { echo '{"message":"Server Error"}'; exit 1; }
url="$2"
case "$url" in
  *event=schedule*) f="$FAKE_DIR/schedule.json" ;;
  *event=workflow_dispatch*) f="$FAKE_DIR/dispatch.json" ;;
  */jobs*) id="${url#*/runs/}"; f="$FAKE_DIR/jobs_${id%%/*}.json" ;;
  *) exit 1 ;;
esac
[ -f "$f" ] || { echo '{"message":"Not Found"}'; exit 1; }
cat "$f"
"""


def _write_json(path: pathlib.Path, doc: object) -> None:
    import json
    path.write_text(json.dumps(doc), encoding="utf-8")


def _run_once(deploy: dict, tmp_path: pathlib.Path, *, now: str = "2026-11-05T22:40:00Z",
              attempt: str = "1", schedule: list | None = None, dispatch: list | None = None,
              jobs: dict | None = None, fail: bool = False) -> tuple[str, str, str, list[str]]:
    step = _gate_step(deploy, "once")
    fake = tmp_path / "fake"
    (fake / "bin").mkdir(parents=True)
    gh = fake / "bin" / "gh"
    gh.write_text(_FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)
    _write_json(fake / "schedule.json", {"workflow_runs": schedule or []})
    _write_json(fake / "dispatch.json", {"workflow_runs": dispatch or []})
    for run_id, run_jobs in (jobs or {}).items():
        _write_json(fake / f"jobs_{run_id}.json", {"jobs": run_jobs})
    out, summary = tmp_path / "out", tmp_path / "summary"
    script = f"date() {{ echo {now}; }}\n" + step["run"]
    env = {**os.environ, **_REPO_ENV, "PUBLISH_JOB": step["env"]["PUBLISH_JOB"],
           "GATE_JOB": step["env"]["GATE_JOB"],
           "GITHUB_RUN_ATTEMPT": attempt, "FAKE_DIR": str(fake),
           "FAKE_FAIL": "1" if fail else "0",
           "PATH": f"{fake / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
           "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)}
    done = subprocess.run([_BASH, "-c", script], env=env, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    log = fake / "calls.log"
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    text = summary.read_text(encoding="utf-8") if summary.exists() else ""
    return out.read_text(encoding="utf-8").strip(), done.stdout, text, calls


def _publish(conclusion: str | None, completed_at: str | None = None) -> list[dict]:
    job = {"name": "Publish release ref", "conclusion": conclusion}
    if completed_at:
        job["completed_at"] = completed_at
    return [{"name": "Lint & type-check", "conclusion": "success"}, job]


_SCHEDULE_RUN = {"id": 401, "event": "schedule", "display_title": "deploy"}
_NIGHTLY_RUN = {"id": 402, "event": "workflow_dispatch", "display_title": "deploy (nightly)"}
# Run 41969146897: the owner's plain dispatch of 2026-11-05. It published,
# and it must never count as a nightly release.
_PLAIN_RUN = {"id": 41969146897, "event": "workflow_dispatch", "display_title": "deploy"}
_SELF_RUN = {"id": 500, "event": "workflow_dispatch", "display_title": "deploy (nightly)"}

needs_bash = pytest.mark.skipif(_BASH is None, reason="no bash on this machine")


@needs_bash
def test_once_ships_when_no_nightly_run_shipped(deploy: dict, tmp_path: pathlib.Path) -> None:
    open_, stdout, summary, calls = _run_once(
        deploy, tmp_path, schedule=[_SCHEDULE_RUN], dispatch=[_SELF_RUN],
        jobs={"401": _publish("skipped")})
    assert open_ == "open=true"
    assert "::warning" not in stdout and not summary
    # It reads the window of this slot, and never its own run.
    assert any("created=>=2026-11-05T18:00:00Z" in c for c in calls)
    assert not any("/runs/500/" in c for c in calls)


@needs_bash
def test_once_holds_when_a_nightly_dispatch_shipped(deploy: dict, tmp_path: pathlib.Path) -> None:
    open_, stdout, summary, _ = _run_once(
        deploy, tmp_path, dispatch=[_SELF_RUN, _NIGHTLY_RUN],
        jobs={"402": _publish("success")})
    assert open_ == "open=false"
    assert "::notice title=Release shipped in this slot::" in stdout
    assert "Release SKIPPED" in summary and "/actions/runs/402" in summary


@needs_bash
def test_once_holds_when_the_schedule_run_shipped(deploy: dict, tmp_path: pathlib.Path) -> None:
    open_, _, _, _ = _run_once(deploy, tmp_path, schedule=[_SCHEDULE_RUN],
                               jobs={"401": _publish("success")})
    assert open_ == "open=false"


@needs_bash
def test_once_ships_after_an_earlier_failure(deploy: dict, tmp_path: pathlib.Path) -> None:
    open_, stdout, _, _ = _run_once(
        deploy, tmp_path, schedule=[_SCHEDULE_RUN], dispatch=[_NIGHTLY_RUN],
        jobs={"401": _publish("failure"), "402": _publish("cancelled")})
    assert open_ == "open=true"
    assert "::warning" not in stdout


@needs_bash
def test_a_plain_dispatch_never_counts(deploy: dict, tmp_path: pathlib.Path) -> None:
    open_, _, _, calls = _run_once(deploy, tmp_path, dispatch=[_PLAIN_RUN],
                                   jobs={"41969146897": _publish("success")})
    assert open_ == "open=true"
    assert not any("/runs/41969146897/" in c for c in calls), "it never reads its jobs"


@needs_bash
def test_once_ships_with_a_warning_when_the_api_fails(deploy: dict, tmp_path: pathlib.Path) -> None:
    """FAIL OPEN, on purpose. A second ship of one slot is one more apply of
    the same or a newer commit. A missed slot holds merges back until the
    next slot."""
    open_, stdout, _, calls = _run_once(deploy, tmp_path, fail=True)
    assert open_ == "open=true"
    assert "::warning title=Release may ship twice::" in stdout
    assert calls, "it tried the API"


@needs_bash
def test_once_ships_with_a_warning_when_the_jobs_api_fails(deploy: dict, tmp_path: pathlib.Path) -> None:
    # No jobs file for run 402, so the fake answers 404.
    open_, stdout, _, _ = _run_once(deploy, tmp_path, dispatch=[_NIGHTLY_RUN])
    assert open_ == "open=true"
    assert "::warning title=Release may ship twice::" in stdout


@needs_bash
def test_a_rerun_skips_the_check(deploy: dict, tmp_path: pathlib.Path) -> None:
    open_, _, _, calls = _run_once(deploy, tmp_path, attempt="2", schedule=[_SCHEDULE_RUN],
                                   jobs={"401": _publish("success")})
    assert open_ == "open=true"
    assert calls == [], "a person's rerun does not ask the API"


@needs_bash
@pytest.mark.parametrize(("now", "since"), [
    ("2026-11-05T21:00:00Z", "2026-11-05T21:00:00Z"),
    ("2026-11-05T23:59:59Z", "2026-11-05T21:00:00Z"),
    # After midnight the window opened on the day before.
    ("2026-11-06T00:00:00Z", "2026-11-05T21:00:00Z"),
    ("2026-11-06T01:59:00Z", "2026-11-05T21:00:00Z"),
    ("2026-12-01T01:30:00Z", "2026-11-30T21:00:00Z"),
    ("2027-01-01T00:10:00Z", "2026-12-31T21:00:00Z"),
    ("2026-11-06T04:59:59Z", "2026-11-05T21:00:00Z"),
    # CIV-21: the 05:30 slot looks back to 05:00, not to the night before.
    ("2026-11-06T05:00:00Z", "2026-11-06T05:00:00Z"),
    ("2026-11-06T05:40:00Z", "2026-11-06T05:00:00Z"),
    ("2026-11-06T09:59:00Z", "2026-11-06T05:00:00Z"),
    # The 13:30 slot looks back to 13:00, not to 05:00.
    ("2026-11-06T13:00:00Z", "2026-11-06T13:00:00Z"),
    ("2026-11-06T13:40:00Z", "2026-11-06T13:00:00Z"),
    ("2026-11-06T17:59:00Z", "2026-11-06T13:00:00Z"),
    ("2026-11-06T20:59:00Z", "2026-11-06T13:00:00Z"),
    ("2027-01-01T05:10:00Z", "2027-01-01T05:00:00Z"),
])
def test_once_looks_back_to_the_window_open_of_this_slot(deploy: dict, tmp_path: pathlib.Path,
                                            now: str, since: str) -> None:
    _, _, _, calls = _run_once(deploy, tmp_path, now=now)
    runs = [c for c in calls if "/workflows/deploy.yml/runs?" in c]
    assert len(runs) == 2, "one list for the schedule, one for the dispatch"
    # The list starts 3 h before the window opens (the gap), so a cron that
    # GitHub started in the gap and that published inside the window shows.
    import datetime as _dt
    start = (_dt.datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ") - _dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert all(f"created=>={start}&" in c for c in runs), runs


# ── The hourly delivery check reads release ──────────────────────────────────


def test_the_health_check_compares_with_release_not_main() -> None:
    job = _load(_HEALTH)["jobs"]["delivery"]
    run = "\n".join(s.get("run", "") for s in job["steps"])
    assert 'want="$(git rev-parse origin/release)"' in run
    assert 'want="$(git rev-parse HEAD)"' not in run, (
        "HEAD is main. Under the daily clock main is ahead by design, and the "
        "check would fail every day."
    )
    # It also notices a slot that shipped nothing.
    assert "origin/release..origin/main" in run


# CIV-30b: a slot ships `green/main` (CIV-30). When main stays red, the slots
# run and ship `green/main` again, and release falls behind main. The alarm
# must name a red main then, not a release that did not run.


def _git(cwd: pathlib.Path, *args: str, when: str | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True,
                          text=True, encoding="utf-8", timeout=60).stdout.strip()


def _run_delivery_check(tmp_path: pathlib.Path, green: str | None, *, now: str | None = None,
                        merged: str | None = None, newest: str | None = None, waiting: int = 2,
                        hold: str = "", serving: str | None = None,
                        moved: str | None = None) -> tuple[int, str, list[str]]:
    """The step of the delivery job, in a clone whose main is 2 commits ahead
    of release, both 40 h old. `green` is "release", "main" or None (no ref).
    A curl stub gives no /version answer, so only the release check speaks.
    `serving` makes it answer: "release", "before" (its parent), "null" or a commit.
    `moved` is what the activity log says of `release`. None makes `gh` fail.
    `now` and `merged` (UTC) set the clock of the step and the commit time.
    `newest` gives the last waiting commit its own time. `waiting` is their count."""
    import datetime as _dt
    import time

    def epoch(at: str) -> int:
        return int(_dt.datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=_dt.UTC).timestamp())

    origin, work, bin_ = tmp_path / "origin.git", tmp_path / "work", tmp_path / "bin"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True, timeout=60)
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    old = f"@{epoch(merged) if merged else int(time.time()) - 40 * 3600} +0000"
    _git(work, "commit", "-q", "--allow-empty", "-m", "before", when=old)
    before = _git(work, "rev-parse", "HEAD")
    _git(work, "commit", "-q", "--allow-empty", "-m", "base", when=old)
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "origin", "HEAD:refs/heads/release")
    base = _git(work, "rev-parse", "HEAD")
    shas = []
    for n in range(1, waiting + 1):
        when = f"@{epoch(newest)} +0000" if newest and n == waiting else old
        _git(work, "commit", "-q", "--allow-empty", "-m", f"red {n}", when=when)
        shas.append(_git(work, "rev-parse", "HEAD"))
    _git(work, "push", "-q", "origin", "HEAD:refs/heads/main")
    if green:
        tip = base if green == "release" else _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q", "origin", f"{tip}:refs/heads/green/main")
    bin_.mkdir()
    sha = {"release": base, "before": before}.get(str(serving), serving)
    log = json.dumps([{"timestamp": moved, "after": base}, {"timestamp": "2026-01-02T00:00:00Z", "after": base},
                      {"timestamp": "2026-01-01T00:00:00Z", "after": before}])
    asked = "repos/o/r/activity?ref=refs/heads/release&per_page=30"
    (bin_ / "gh").write_text(
        f"#!/bin/sh\n[ \"$*\" = 'api {asked}' ] || exit 9\necho '{log}'\n" if moved else "#!/bin/sh\nexit 1\n",
        encoding="utf-8")
    (bin_ / "gh").chmod(0o755)
    answer = f"echo '{json.dumps({'sha': None if sha == 'null' else sha})}'" if serving else "exit 7"
    (bin_ / "curl").write_text(f"#!/bin/sh\n{answer}\n", encoding="utf-8")
    (bin_ / "curl").chmod(0o755)
    if now:
        real = shutil.which("date")
        (bin_ / "date").write_text(
            f'#!/bin/sh\nif [ "$*" = "+%s" ]; then echo {epoch(now)}; else exec {real} "$@"; fi\n', encoding="utf-8")
        (bin_ / "date").chmod(0o755)
    job = _load(_HEALTH)["jobs"]["delivery"]
    step = next(s for s in job["steps"] if s.get("name") == "Compare the serving SHA against origin/release")
    env = {**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
           "BASE": "http://127.0.0.1:9", "RELEASE_HOLD": hold, "GH_TOKEN": "",
           "GITHUB_REPOSITORY": "o/r",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    proc = subprocess.run([_BASH, "-eo", "pipefail", "-c", step["run"]], cwd=work, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return proc.returncode, proc.stdout, shas


@needs_bash
def test_a_red_main_with_green_main_at_release_names_the_red_main(tmp_path: pathlib.Path) -> None:
    rc, out, shas = _run_delivery_check(tmp_path, green="release")
    assert rc == 1, out
    assert f"main has been red since {shas[0][:12]}. green/main holds the release." in out
    assert "did not run" not in out
    assert "--event push --branch main" in out


@needs_bash
@pytest.mark.parametrize("green", ["main", None])
def test_a_release_that_did_not_run_keeps_its_message(tmp_path: pathlib.Path, green: str | None) -> None:
    """green/main is ahead of release, or does not exist: the slot did not ship."""
    rc, out, _ = _run_delivery_check(tmp_path, green=green)
    assert rc == 1, out
    assert "UTC release slot did not ship it." in out
    assert "--event workflow_dispatch" in out
    assert "main has been red" not in out


@needs_bash
@pytest.mark.parametrize(("now", "merged", "slot", "alarm"), [
    # The lost slot of 2026-12-22 13:30. Its window closes at 20:00.
    ("2026-12-22 20:54", "2026-12-22 05:42", "2026-12-22 13:30", True),
    # The slot can still ship, so the 05:30 slot counts, and it shipped.
    ("2026-12-22 20:29", "2026-12-22 05:42", "2026-12-22 05:30", False),
    ("2026-12-22 20:30", "2026-12-22 05:42", "2026-12-22 13:30", True),
    # A commit 6 h old at the slot raises it. A younger one can wait for its
    # batch, because a slot ships green/main.
    ("2026-12-22 21:00", "2026-12-22 07:30", "2026-12-22 13:30", True),
    ("2026-12-22 21:00", "2026-12-22 07:31", "2026-12-22 13:30", False),
    # The rule holds until the next slot closes, after midnight.
    ("2026-12-23 04:29", "2026-12-22 07:00", "2026-12-22 13:30", True),
    ("2026-12-23 04:30", "2026-12-22 15:30", "2026-12-22 21:30", True),
    ("2026-12-23 12:29", "2026-12-22 15:31", "2026-12-22 21:30", False),
    ("2026-12-23 12:30", "2026-12-22 23:30", "2026-12-23 05:30", True),
    ("2027-01-01 05:00", "2026-12-31 15:00", "2026-12-31 21:30", True),
])
def test_the_alarm_names_a_slot_that_did_not_ship(
    tmp_path: pathlib.Path, now: str, merged: str, slot: str, alarm: bool,
) -> None:
    """CIV-21b (task 2219). Before it, the alarm waited 30 h, about four slots."""
    rc, out, _ = _run_delivery_check(tmp_path, green="main", now=now, merged=merged)
    assert rc == (1 if alarm else 0), out
    assert ("::error::release is 2 commit(s) behind main" in out) is alarm
    assert (f"The {slot} UTC release slot did not ship it." if alarm else f"Normal: the {slot} UTC slot") in out


def test_the_alarm_reads_the_slots_of_the_deploy_workflow(deploy: dict) -> None:
    """Move a slot, or its window, and the alarm must move with it."""
    job = _load(_HEALTH)["jobs"]["delivery"]
    run = "\n".join(s.get("run", "") for s in job["steps"])
    seconds = " ".join(str(int(h) * 3600 + int(m) * 60) for m, h, *_ in (c.split() for c in _crons(deploy)))
    assert f"for s in {seconds}; do" in run
    assert f"slot=$(( day - 86400 + {seconds.split()[-1]} ))" in run
    # Task 6921: a slot is lost only when it cannot ship any more. The windows
    # are in the order of _WINDOWS: 21:30 first.
    slots = [_SLOTS[-1], *_SLOTS[:-1]]
    late = max((close - (h * 60 + m)) % 1440 for (h, m), (_, close) in zip(slots, _windows(deploy), strict=True))
    assert f"closed=$(( now - {(late + 30) * 60} ))" in run


@needs_bash
def test_the_alarm_reads_the_oldest_waiting_commit(tmp_path: pathlib.Path) -> None:
    """main takes a merge every few minutes. A step that reads the newest one
    stays silent for ever."""
    rc, out, _ = _run_delivery_check(tmp_path, green="main", now="2026-12-22 21:00",
                                     merged="2026-12-22 05:42", newest="2026-12-22 20:30")
    assert rc == 1, out
    assert "the oldest has waited 15h. The 2026-12-22 13:30 UTC release slot did not ship it." in out


@needs_bash
def test_no_waiting_commit_gives_no_alarm(tmp_path: pathlib.Path) -> None:
    rc, out, _ = _run_delivery_check(tmp_path, green="main", waiting=0)
    assert rc == 0, out
    assert "behind main" not in out


@needs_bash
@pytest.mark.parametrize(("hold", "alarm"), [("1", False), ("0", True), ("", True)])
def test_only_release_hold_1_silences_the_slot_alarm(tmp_path: pathlib.Path, hold: str, alarm: bool) -> None:
    rc, out, _ = _run_delivery_check(tmp_path, green="main", hold=hold)
    assert rc == (1 if alarm else 0), out
    assert ("RELEASE_HOLD=1, so no slot ships" in out) is not alarm
    assert "Normal" not in out


def test_a_stale_rerun_does_not_roll_production_back(deploy: dict) -> None:
    steps = deploy["jobs"]["deploy"]["steps"]
    ids = [s.get("id") for s in steps]
    assert ids.index("stale") < ids.index("deploy"), "check before the ssh opens"
    stale = steps[ids.index("stale")]["run"]
    assert 'git merge-base --is-ancestor "$RELEASE_SHA" "$rel"' in stale
    assert steps[ids.index("deploy")]["if"] == "${{ steps.stale.outputs.stale != 'true' }}"


@needs_bash
def test_once_ignores_a_publish_that_ended_before_the_window(deploy: dict, tmp_path: pathlib.Path) -> None:
    # The 13:30 slot published at 17:50. At 22:40 the 21:00 window is the
    # slot, so that publish is the slot before and must not hold this run.
    open_, _, _, _ = _run_once(deploy, tmp_path, schedule=[_SCHEDULE_RUN], dispatch=[],
                               jobs={"401": _publish("success", "2026-11-05T17:50:00Z")})
    assert open_ == "open=true"


@needs_bash
def test_once_holds_for_a_run_created_in_the_gap_that_published_in_the_window(
        deploy: dict, tmp_path: pathlib.Path) -> None:
    # A cron that GitHub started at 20:40 published at 21:20, inside the window.
    open_, _, _, _ = _run_once(deploy, tmp_path, schedule=[_SCHEDULE_RUN], dispatch=[],
                               jobs={"401": _publish("success", "2026-11-05T21:20:00Z")})
    assert open_ == "open=false"


@needs_bash
@pytest.mark.parametrize(("gate", "attempts", "is_open"), [
    # The 13:30 slot read its clock at 19:58, inside its window. Its publish
    # waited for a runner until 21:05. It is not the release of the 21:30 slot.
    ("2026-11-05T19:58:00Z", (1, 1), True),
    # A gate that read its clock in this window is a release of this slot.
    ("2026-11-05T21:01:00Z", (1, 1), False),
    # The old gate of another attempt says nothing on this publish.
    ("2026-11-05T19:58:00Z", (1, 2), False),
])
def test_a_late_publish_of_one_slot_does_not_hold_the_next(
        deploy: dict, tmp_path: pathlib.Path, gate: str, attempts: tuple[int, int], is_open: bool) -> None:
    """Task 6915: the gap between two windows is 1 h, and a job can wait that
    long for a runner. Without this rule the next slot ships nothing."""
    jobs = [{"name": deploy["jobs"]["release-gate"]["name"], "conclusion": "success",
             "completed_at": gate, "run_attempt": attempts[0]},
            {"name": deploy["jobs"]["publish-release"]["name"], "conclusion": "success",
             "completed_at": "2026-11-05T21:05:00Z", "run_attempt": attempts[1]}]
    open_, stdout, _, _ = _run_once(deploy, tmp_path, dispatch=[_NIGHTLY_RUN], jobs={"402": jobs})
    assert open_ == f"open={'true' if is_open else 'false'}"
    assert "::warning" not in stdout
