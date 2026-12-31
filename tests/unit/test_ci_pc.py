"""Local CI on this PC reads pr-check.yml, so the two cannot drift (2026-10-19).

R7 — the rule names its fence. `scripts/ci_pc/steps.py` renders a pr-check
job as bash, and `scripts/ci_pc/run_suite.sh` runs those jobs in the preset
`metorite-ci` distro. Each failure here is silent in use:

* a job that no longer renders makes local CI fail for a reason that is not
  the branch, and people stop trusting it;
* an expression rendered as an empty string turns a check into a no-op;
* a skip rule that matches a TEST step makes local CI green while it tests
  nothing;
* a job that run_suite.sh names and pr-check.yml lost runs nothing.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts" / "ci_pc"))
import steps  # noqa: E402

_CTX = {
    "github.workspace": "/w",
    "github.event_name": "pull_request",
    "github.token": "",
    "github.event.pull_request.number": "",
    "runner.os": "Linux",
    "matrix.shard": "1",
    "needs.test.result": "success",
    # CIV-3: run_suite.sh gives the `changes` job a FULL result.
    "needs.changes.result": "success",
    "needs.changes.outputs.full": "true",
    "needs.changes.outputs.files": "",
    "steps.pick.outputs.mode": "full",
    "steps.pick.outputs.paths": "",
    "steps.pick.outputs.splits": "6",
    "needs.changes.outputs.shards": "[1,2,3,4,5,6]",
    "github.event.pull_request.base.sha": "abc",
}

_RUN_SUITE = (_ROOT / "scripts/ci_pc/run_suite.sh").read_text(encoding="utf-8")


def _named_jobs() -> set[str]:
    # `job <label> <pod> <pr-check job> ...` in run_suite.sh
    return set(re.findall(r"^\s*job \S+ \S+ ([a-z][\w-]*)", _RUN_SUITE, re.M))


def test_run_suite_names_only_jobs_that_exist():
    jobs = steps.load_jobs()
    named = _named_jobs()
    assert named, "the regex found no job lines; it is wrong, not the file"
    assert named <= set(jobs), named - set(jobs)


def test_every_pr_check_job_is_run_locally_or_named_as_left_out():
    # `changes` decides what GitHub skips. Locally every job runs.
    # `e2e` runs as one process in run_suite.sh, not through steps.py.
    left_out = {"changes", "e2e"}
    assert set(steps.load_jobs()) - left_out == _named_jobs()


@pytest.mark.parametrize("job", sorted(steps.load_jobs()))
def test_every_job_renders(job):
    if job in {"changes"}:
        pytest.skip("not run locally")
    out = steps.render(job, _CTX, {})
    assert "${{" not in out
    assert out.rstrip().endswith('echo "== job ok"')


def test_an_unknown_expression_is_an_error_not_a_blank():
    with pytest.raises(SystemExit, match="unknown expression"):
        steps.render("test", {k: v for k, v in _CTX.items() if k != "matrix.shard"}, {})


def test_the_skip_list_never_drops_a_test_or_a_check():
    for name, job in steps.load_jobs().items():
        for step in job.get("steps", []):
            label = step.get("name", "")
            if label.startswith(steps.SKIP_STEPS):
                assert not re.search(r"pytest|vitest|playwright test|tsc|ruff|xenon|guard|fence|Rehearse|Replay",
                                     step.get("run", "")), f"{name}: {label!r} is skipped but checks something"


def test_an_override_beats_the_job_env():
    out = steps.render("test", _CTX, {"TENANT_LADDER_DATABASE_URL": "postgresql://x@127.0.0.1:6701/t"})
    assert "6701" in out
    assert "5434" not in out.split("== Run unit tests")[1]


def test_the_local_shard_count_rewrites_the_split_that_pr_check_names():
    # run_suite.sh splits finer than pr-check on a PC with more cores. It
    # swaps the literal `--splits 6`, so that text must stay in pr-check.
    out = steps.render("test", _CTX, {}, {"--splits 6": "--splits 12"})
    assert "--splits 12 --group 1" in out
    assert '"--replace=--splits 6=>--splits $SHARDS"' in _RUN_SUITE


def test_the_local_shards_run_without_xdist_workers():
    # CIV-4e-2. pr-check runs 4 xdist workers in each shard. A PC shard has a
    # 4 GB cap for one pytest process, so run_suite.sh swaps the literal for
    # `-n 0`. The swap is an error when the text is gone, so pr-check keeps it.
    run = steps.render("test", _CTX, {}, {"-n 4 --dist loadfile": "-n 0"}).split(
        "== Run unit tests")[1]
    assert "--reruns 1 \\\n  -n 0 \\" in run
    assert "-n 4" not in run and "--dist" not in run
    assert '"--replace=-n 4 --dist loadfile=>-n 0"' in _RUN_SUITE


def test_a_replacement_that_matches_nothing_is_an_error():
    # A silent miss would run 12 groups of a 6-way split: half the suite twice.
    with pytest.raises(SystemExit, match="not found"):
        steps.render("test", _CTX, {}, {"--splits 9": "--splits 12"})


def test_no_job_can_reach_the_dev_stack_on_this_pc():
    # Every WSL2 distro shares one network, and Docker Desktop publishes the
    # dev stack's Postgres on *:5432 there. The first local run reached it.
    # So no service publishes a port, and every job runs in a container.
    assert not re.search(r"docker run[^\n]*\s-p\s", _RUN_SUITE)
    assert '"$IMAGE" bash "$RUN/$label.sh"' in _RUN_SUITE
    assert "--network \"container:$pod\"" in _RUN_SUITE


def test_no_container_can_run_the_vm_out_of_memory():
    # 2026-10-20: 12 uncapped shards ran the shared WSL2 VM out of memory, and
    # WSL, git and Docker Desktop hung for every session on the PC.
    # Join `\`-continued lines first, so a cap on the next line counts.
    joined = re.sub(r"\\\r?\n", " ", _RUN_SUITE)
    runs = [line for line in joined.splitlines() if "docker run " in line]
    assert runs, "the regex found no docker run; it is wrong, not the file"
    for cmd in runs:
        assert "--memory " in cmd, f"an uncapped container: {cmd[:80]}"
    assert "--tmpfs /var/lib/postgresql/data:size=" in _RUN_SUITE
    # The shard count follows free memory, never the core count alone.
    assert "MemAvailable" in _RUN_SUITE


def test_a_bare_ci_local_call_passes_no_empty_argument():
    # `printf ' %q'` with no arguments prints `''`, and run_suite.sh refused
    # it: every `bash scripts/ci_local.sh` with no options failed at once.
    text = (_ROOT / "scripts/ci_local.sh").read_text(encoding="utf-8")
    assert '[ ${#pass[@]} -gt 0 ] && args="$(printf' in text


def test_the_browser_suite_is_opt_in_and_runs_in_three_fresh_parts():
    # 2026-10-20: one `next dev` for the whole suite was OOM-killed at its
    # cap, and 409 of 482 tests "failed" on runs GitHub passed.
    assert re.search(r"^E2E=no\b", _RUN_SUITE, re.M)
    assert "--shard=$p/3" in _RUN_SUITE
    # It starts only after the unit phase has finished.
    e2e = _RUN_SUITE.index('if [ "$E2E" = yes ]; then')
    guard = _RUN_SUITE.index('job unit-tests "" unit-tests')
    assert guard < e2e


def test_the_summary_reads_the_verdict_not_a_test_name():
    # A parameter id like "pg_restore FAILED in the verify container" is a
    # PASSED test. The verdict sits at the end of the line.
    pattern = re.search(r'grep -hE "( \(FAILED\|ERROR\)[^"]*)"', _RUN_SUITE).group(1)
    rx = re.compile(pattern.replace("\\|", "|"))
    assert rx.search("tests/unit/t.py::test_x FAILED [ 40%]")
    assert not rx.search("tests/unit/t.py::test_y[pg_restore FAILED in the verify] PASSED [  6%]")


def test_run_suite_refuses_a_starved_vm():
    # Run by hand (no slot grant), a VM with under 8 GB free is refused.
    assert re.search(r'\[ "\$avail_gb" -lt 8 \]; then', _RUN_SUITE)


_DOCTOR = (_ROOT / "scripts/ci_pc/doctor.sh").read_text(encoding="utf-8")


def test_every_doctor_probe_has_a_timeout():
    # A doctor that hangs on the thing it checks is no use on the day it
    # matters. Every wsl.exe and docker call goes through `timeout`.
    for line in _DOCTOR.splitlines():
        code = line.split("#", 1)[0]
        for tool in ("wsl.exe ", "docker info", "docker ps", "docker start"):
            if tool in code:
                assert "timeout " in code, f"no timeout: {line.strip()}"


def test_the_doctor_repairs_in_the_order_that_worked():
    # 2026-10-20: `wsl --shutdown` did not stop the stuck VM. The WSL service
    # restart (UAC) did. Docker Desktop then needed its OWN distro
    # terminated, and the containers without a restart policy needed a start.
    body = _DOCTOR.split("restart_wsl() {")[1]
    assert body.index("wsl.exe --shutdown") < body.index("Start-Service WSLService")
    assert "wsl.exe --terminate docker-desktop" in _DOCTOR
    assert "restore_containers" in _DOCTOR.split('if restart_docker_desktop; then')[1].split("\n")[0]
    # It changes nothing without --fix.
    assert 'FIX=false; [ "${1:-}" = "--fix" ] && FIX=true' in _DOCTOR


def test_the_distro_is_locked_down():
    prov = (_ROOT / "scripts/ci_pc/provision.sh").read_text(encoding="utf-8")
    conf = prov.split("cat > /etc/wsl.conf <<'CONF'")[1].split("CONF")[0]
    assert re.search(r"\[automount\]\s*\nenabled = false", conf)
    assert re.search(r"\[interop\]\s*\nenabled = false", conf)


@pytest.mark.parametrize("tool", ["jq", "shellcheck"])
def test_the_job_image_holds_the_tool(tool: str) -> None:
    """Task 7423: GitHub's runners have both tools, and the image had none. With
    no ``jq``, 14 tests of ``test_release_alarm.py`` failed there on every full
    run. Other tests skipped, which hid the gap."""
    text = (_ROOT / "scripts/ci_pc/Dockerfile").read_text(encoding="utf-8")
    code = " ".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    installs = re.findall(r"apt-get install ([^>&]*)", code)
    assert any(tool in cmd.split() for cmd in installs), installs


def test_the_local_run_is_full_for_the_selection_jobs() -> None:
    """CIV-3: pr-check's `test` and `unit-tests` read the `changes` job.
    The local CI tests the whole commit, so run_suite.sh passes a FULL
    result to both jobs, and steps.py renders them with it."""
    text = (_ROOT / "scripts" / "ci_pc" / "run_suite.sh").read_text(encoding="utf-8")
    assert "--ctx needs.changes.outputs.full=true" in text
    # A full run passes FULL_RUN through SHARD_CTX. A selected run swaps it (CIV-6).
    assert 'SHARD_CTX=("${FULL_RUN[@]}")' in text
    assert re.search(r'job "shard-\$i" .* test .*"\$\{SHARD_CTX\[@\]\}"', text)
    assert re.search(r'job unit-tests .*"\$\{FULL_RUN\[@\]\}"', text)
    assert "--ctx steps.pick.outputs.mode=full" in text
    for job in ("test", "unit-tests"):
        out = steps.render(job, _CTX, {})
        # The pick step appends to $GITHUB_OUTPUT. Unset, `tee -a ""` fails.
        assert 'export GITHUB_OUTPUT="${GITHUB_OUTPUT:-/dev/null}"' in out


def _ctx_keys(block: str) -> dict[str, str]:
    return {k: "x" for k in re.findall(r'--ctx\s+"?([\w.]+)=', block)}


def test_every_expression_of_the_shard_job_is_given_by_a_full_and_a_selected_run() -> None:
    """Task 2198: CIV-17 added `steps.pick.outputs.splits` to pr-check, and the
    local run died in 0 s on every shard, because run_suite.sh gave a value to
    the full run only. Both contexts render the `test` job, so a new
    `${{ ... }}` in it that a context lacks fails here, and not on a box."""
    text = (_ROOT / "scripts" / "ci_pc" / "run_suite.sh").read_text(encoding="utf-8")
    full = re.search(r"FULL_RUN=\((.*?)\)\nrm -rf junit", text, re.S)
    selected = re.search(r"SHARD_CTX=\(--ctx(.*?)\)\nfi\n", text, re.S)
    assert full and selected, "run_suite.sh no longer builds FULL_RUN and SHARD_CTX this way"
    for name, block in (("full", full.group(1)), ("selected", "--ctx" + selected.group(1))):
        ctx = {"matrix.shard": "1", **_ctx_keys(block)}
        try:
            steps.render("test", ctx, {})
        except SystemExit as exc:
            raise AssertionError(f"the {name} run lacks a value: {exc}") from exc


# ── CIV-6: several runs at once on one lane (task 1634) ─────────────────────
_CI_LOCAL = (_ROOT / "scripts/ci_local.sh").read_text(encoding="utf-8")
_REMOTE = (_ROOT / "scripts/ci_pc/remote_run.sh").read_text(encoding="utf-8")


def test_each_run_gets_its_own_worktree():
    # Two runs in one working tree overwrite each other's checkout, `.next`
    # and `junit/`. The run's worktree is named by its pid.
    assert 'git -C "$CI_BASE" worktree add -q --detach "$wt" "$sha"' in _REMOTE
    assert 'wt="$CI_WT_DIR/${sha:0:12}-$$-$(date +%s)"' in _REMOTE
    # No run checks out into the shared clone any more.
    assert "checkout -q -f" not in _CI_LOCAL
    assert "git clean -fdxq" not in _CI_LOCAL


def test_ci_local_no_longer_holds_the_lane_exclusively():
    assert "flock -w 3600 9" not in _CI_LOCAL
    # A new run holds the old lane lock SHARED, so an older ci_local.sh (which
    # holds it exclusive and works in ~/metorite) cannot overlap with it.
    assert 'flock -s -w 3600 9' in _REMOTE
    assert "ci_slot_acquire" in _REMOTE


def test_ci_local_ships_the_slot_code_with_the_run():
    assert "scripts/ci_pc/slots.sh scripts/ci_pc/remote_run.sh" in _CI_LOCAL
    assert "ci_remote_run $sha$args" in _CI_LOCAL


def test_the_shared_clone_has_one_git_writer_at_a_time():
    assert _CI_LOCAL.count("$GITLOCK") >= 2
    assert "flock -w 300 5" in _REMOTE


def test_the_default_run_is_the_civ2_selection_and_full_is_opt_in():
    assert "affected_tests.py --gate --base" in _REMOTE and "origin/main" in _REMOTE
    assert "--full) full=yes" in _REMOTE
    assert "--select-file" in _RUN_SUITE
    # A selector that fails, or says full, runs every test (it fails open).
    assert 'sel_args=(--select-file' in _REMOTE
    assert "the selector says full" in _REMOTE


def test_a_selected_run_gives_the_shards_a_selection_and_skips_the_whole_suite_guard():
    ctx = {
        **_CTX,
        "needs.changes.outputs.full": "false",
        "steps.pick.outputs.mode": "selection",
        "steps.pick.outputs.paths": "tests/unit/test_a.py ",
    }
    out = steps.render("test", ctx, {})
    assert "tests/unit/test_a.py" in out
    assert 'SHARD_CTX=(--ctx needs.changes.result=success' in _RUN_SUITE
    assert "--ctx steps.pick.outputs.mode=selection" in _RUN_SUITE
    # The guard wants every must-run file in the reports. A selected run has
    # not run them, so the guard job is inside the "not selected" branch.
    guard = _RUN_SUITE.index('job unit-tests "" unit-tests')
    assert _RUN_SUITE.rindex('if [ -z "$SELECT_FILE" ]; then', 0, guard) > _RUN_SUITE.index("shards_ok=success")


def test_two_runs_started_in_one_second_do_not_share_a_name():
    # Container names and the log folder carry the pid.
    assert re.search(r'^TAG="\$\(date \+%H%M%S\)-\$\$"', _RUN_SUITE, re.M)
    assert re.search(r'^RUN="\$HOME/runs/.*-\$SHA-\$\$"', _RUN_SUITE, re.M)


def test_a_run_under_slots_does_not_use_the_one_run_memory_refusal():
    # Another run lowers MemAvailable on purpose; slots.sh has reserved room.
    assert 'if [ -z "${CI_SLOT_GRANTED:-}" ] && [ "$avail_gb" -lt 8 ]; then' in _RUN_SUITE


def test_node_modules_come_from_a_store_keyed_by_the_lockfile():
    assert 'store="$CI_DEPS_DIR/$app-${lock:0:16}"' in _RUN_SUITE
    # A hard-linked tool cache must not be written through the link.
    assert 'rm -rf "$store/node_modules/.cache"' in _RUN_SUITE


def test_the_lane_choice_asks_for_room_not_for_an_idle_lane():
    assert "has_room" in _CI_LOCAL
    assert "lock_free" not in _CI_LOCAL


def test_every_job_container_runs_in_this_runs_checkout():
    # The image's WORKDIR is ~/metorite. A job without `-w "$PWD"` tests the
    # shared clone, not the run's own worktree (CIV-6, found 2026-11-04: a
    # selected run could not find a test file that its commit had added).
    joined = re.sub(r"\\\r?\n", " ", _RUN_SUITE)
    jobs = [ln for ln in joined.splitlines() if "docker run --rm" in ln]
    assert len(jobs) >= 2
    for cmd in jobs:
        assert '-w "$PWD"' in cmd, cmd[:90]


def test_the_exit_trap_expands_the_worktree_path_when_it_is_set():
    # `$wt` is a local of ci_remote_run. In a single-quoted trap it is empty
    # at exit, so no worktree was ever removed (found 2026-11-04).
    trap = next(ln for ln in _REMOTE.splitlines() if ln.strip().startswith("trap "))
    assert trap.strip().startswith('trap "')
    assert '\\"$wt\\"' in trap


def test_one_backup_job_runs_at_a_time_on_the_daemon():
    # rehearse_verify_scratch.sh counts the verify containers of the whole
    # Docker daemon. A second run's container made two runs fail (2026-11-04).
    assert 'lk=(flock "$HOME/.ci-backup-restore.lock")' in _RUN_SUITE
    assert '"${lk[@]}" docker run --rm --name "ci-job-$label-$TAG"' in _RUN_SUITE
    count = (_ROOT / "scripts/rehearse_verify_scratch.sh").read_text(encoding="utf-8")
    assert "docker ps -aq --filter label=acb.backup-verify=1" in count


def test_the_timed_frontend_tests_do_not_share_the_cpu_with_another_run():
    # bodyLook.test.ts asserts "under 100 ms". Two runs at once gave 110 ms.
    assert '[ "$label" = frontend ] && lk=(flock "$HOME/.ci-frontend.lock")' in _RUN_SUITE


def _stop_harness(tmp_path: Path, stub_body: str, grace: int = 60) -> tuple[object, Path]:
    """Run the block of remote_run.sh that starts the suite, with a stub suite.
    The log records the order: stub events, `f-returned <rc>`, then the EXIT
    trap (`worktree-removed`)."""
    import subprocess

    block = _REMOTE.split("  local suite_pid=", 1)[1].split("\n}\n", 1)[0]
    stub = tmp_path / "scripts" / "ci_pc"
    stub.mkdir(parents=True)
    (stub / "run_suite.sh").write_text(stub_body, encoding="utf-8")
    log = tmp_path / "log"
    script = (
        f'cd "{tmp_path}"; export LOG="{log}" CI_STOP_GRACE_S={grace};'
        " CI_SHARDS_GRANTED=1; sel_args=(); fwd=()\n"
        'f() {\n  local suite_pid=' + block + '\n}\n'
        'trap "echo worktree-removed >> $LOG" EXIT\n'
        'f; echo "f-returned $?" >> $LOG\n'
    )
    return subprocess.Popen(["bash", "-c", script], start_new_session=True), log


def _wait_for(log: Path, text: str) -> None:
    import time

    for _ in range(100):
        if log.exists() and text in log.read_text(encoding="utf-8"):
            return
        time.sleep(0.1)


@pytest.mark.parametrize("sig", ["SIGTERM", "SIGHUP", "SIGINT"])
def test_a_stop_signal_ends_the_suite_before_the_worktree_goes(tmp_path: Path, sig: str) -> None:
    """CIV-6b. A dropped client sends HUP, INT or TERM to ci_remote_run. The
    suite must be stopped and reaped BEFORE the EXIT trap removes the worktree,
    or the job containers lose the folder they run in."""
    import signal

    proc, log = _stop_harness(
        tmp_path,
        'trap "echo suite-stopped >> $LOG; exit 7" TERM\n'
        "echo suite-started >> $LOG\n"
        "while true; do sleep 0.1; done\n",
    )
    _wait_for(log, "suite-started")
    proc.send_signal(getattr(signal, sig))
    proc.wait(timeout=30)
    lines = log.read_text(encoding="utf-8").split()
    assert lines == ["suite-started", "suite-stopped", "f-returned", "7", "worktree-removed"]


def test_a_suite_that_ignores_term_is_killed_after_the_grace_period(tmp_path: Path) -> None:
    """CIV-6b review. The wait is bounded: TERM, then KILL after the grace."""
    import signal
    import time

    proc, log = _stop_harness(
        tmp_path,
        'trap "" TERM\necho suite-started >> $LOG\nwhile true; do sleep 0.1; done\n',
        grace=2,
    )
    _wait_for(log, "suite-started")
    start = time.monotonic()
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=30)
    assert time.monotonic() - start < 20
    lines = log.read_text(encoding="utf-8").split()
    assert lines[0] == "suite-started" and lines[-1] == "worktree-removed"
    assert "f-returned" in lines


def test_a_signal_before_the_launch_still_stops_the_suite(tmp_path: Path) -> None:
    """CIV-6b review. The trap is installed before the suite starts, so a
    signal in that gap does not meet the default action (the shell dying and
    the worktree going under a live suite)."""
    block = _REMOTE.split("  local suite_pid=", 1)[1]
    assert block.index("trap '") < block.index("setsid bash scripts/ci_pc/run_suite.sh")
    assert '[ "$stopping" = 1 ] && kill -TERM' in block  # the signal that came first


def test_the_frontend_jobs_get_a_node_heap_that_tsc_needs():
    """Task 1304: tsc died at the 2 GB default in the 4 GB container, so the
    vitest step never ran. The heap must stay set, and stay inside the container."""
    import re

    m = re.search(r"-e NODE_OPTIONS=--max-old-space-size=(\d+)", _RUN_SUITE)
    assert m, "run_suite.sh no longer sets a Node heap for the frontend jobs"
    assert 2048 < int(m.group(1)) <= 3584  # above the default, inside --memory 4g
    assert "frontend|operator-console" in _RUN_SUITE
    assert '"${env[@]}"' in _RUN_SUITE  # and the docker run passes it


def test_the_full_changes_outputs_match_the_fallback_of_pr_check():
    """CIV-4e-2. A FULL context gets the outputs that pr-check's `changes` job
    writes when it cannot read the diff, so every area and every browser spec
    runs. The e2e job reads them, and `test_every_job_renders[e2e]` needs them."""
    run = next(s["run"] for s in steps.load_jobs()["changes"]["steps"] if s.get("id") == "diff")
    fallback = run.split("cannot read the diff", 1)[1].split("exit 0", 1)[0]
    for area in ("frontend", "operator", "database", "caddy", "wa_group_trial"):
        assert area in fallback
        assert steps.CHANGES_FULL[f"needs.changes.outputs.{area}"] == "true"
    printf = next(ln for ln in fallback.splitlines() if "e2e_files=" in ln)
    for name in ("e2e_files", "e2e_shards", "e2e_total"):
        value = steps.CHANGES_FULL[f"needs.changes.outputs.{name}"]
        assert f"{name}={value}\\n" in printf, (name, value, printf)
    assert set(steps.load_jobs()["changes"]["outputs"]) >= {
        k.rsplit(".", 1)[1] for k in steps.CHANGES_FULL}
    # A selection context gets no defaults: its values come from --ctx.
    with pytest.raises(SystemExit, match="unknown expression"):
        steps._sub("${{ needs.changes.outputs.e2e_files }}",
                   {"needs.changes.outputs.full": "false"}, "t")


def test_a_fallback_expression_takes_the_literal_when_the_value_is_empty():
    ctx = {"needs.changes.outputs.full": "false", "a": ""}
    assert steps._sub("${{ a || 3 }}", ctx, "t") == "3"
    assert steps._sub("${{ a || 'x' }}", {**ctx, "a": "7"}, "t") == "7"


def test_a_later_step_reads_the_output_of_an_earlier_step_when_it_runs(tmp_path):
    """The e2e job passes `steps.suite.outputs.code` to its next step. The
    script reads the file that the step with that id wrote."""
    text = steps._sub('echo "${{ steps.suite.outputs.code }}"', {}, "t", frozenset({"suite"}))
    (tmp_path / "suite").write_text("other=1\ncode=3\n", encoding="utf-8")
    out = subprocess.run(["bash", "-c", text], env={**os.environ, "CI_STEP_OUTPUTS": str(tmp_path)},
                         capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == "3", out
    with pytest.raises(SystemExit, match="unknown expression"):
        steps._sub("${{ steps.other.outputs.code }}", {}, "t", frozenset({"suite"}))


def test_each_pr_check_test_service_has_a_container_in_the_local_lane():
    """Task 5796. pr-check's `test` job starts two Postgres services and a
    Redis 7. The local lane skips the step that writes their URLs, so it
    starts each one in the shard pod and passes the URL with --set. A
    service with no local container leaves an R8 gate disarmed, and the
    guard then turns every full local run red."""
    services = set(steps.load_jobs()["test"]["services"])
    assert services == {"platform-postgres", "tenant-postgres", "redis"}, (
        f"pr-check's `test` services changed: {sorted(services)}. Start the new one "
        "in run_suite.sh, and add it here."
    )
    assert re.search(r'^\s*pg "ci-cc-\$i-\$TAG" postgres:16 5433', _RUN_SUITE, re.M)
    assert re.search(r'^\s*pg "ci-tn-\$i-\$TAG" pgvector/pgvector:pg16 5434', _RUN_SUITE, re.M)
    assert re.search(r'^\s*redis "ci-rd-\$i-\$TAG" "ci-cc-\$i-\$TAG"', _RUN_SUITE, re.M)
    assert "redis:7-alpine" in _RUN_SUITE
    assert "--set LINK_R8_REDIS_URL=redis://127.0.0.1:6379/0" in _RUN_SUITE
    assert "--set R8_REDIS_URL=redis://127.0.0.1:6379/1" in _RUN_SUITE
