"""WS43-F4 — exec hygiene, the restart, the output cap and the disk checks.

Spec ``project-docs/specs/maf_coding_engine.md`` §7.1 rules 9, 10 and 11, the
done-when 3 of WS-43c, and §10 WS43-F4.

What breaks this fence: a pipe loses the exit code, a child that calls
``setsid`` or forks twice outlives its exec, a broken container is not
restarted, a timeout does not kill, output passes the cap, or a disk check
fails to refuse.

Two halves. The first half drives the broker with a fake Docker, and runs in
the default unit job. The second half carries the ``sandbox_docker`` marker
and runs a real container of the coding image (WS-43b). The default run
deselects it. ``.github/workflows/sandbox-docker.yml`` builds the image, gives
its ID in ``CODING_SANDBOX_IMAGE``, runs this half, and fails on any skip, so a
Docker test that skips proves nothing (§10). With no such variable, the
fixture of ``test_coding_sandbox_image.py`` builds the image here.

⚠️ Docker Desktop on a Windows dev box refuses host bind mounts (spec §5.2).
There, the Docker half swaps each bind mount for a named volume, and the one
test that needs the real bind mount skips. On Linux, in CI, every test runs
with the real bind mount of production.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
import structlog
from orchestrator import sandbox_broker as sb

from tests.unit._sandbox_broker_fakes import FakeDocker, bound_run, configure_env, until
from tests.unit.test_coding_sandbox_image import coding_sandbox_image  # noqa: F401

ORG = "dddddddd-0000-0000-0000-00000000000d"
_REAL_PROCESS_IDS = sb._process_ids



@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    return configure_env(monkeypatch, tmp_path)


@pytest.fixture
def docker() -> FakeDocker:
    return FakeDocker()


@pytest.fixture
def broker(docker: FakeDocker, env: dict[str, Any]) -> sb.SandboxBroker:
    return sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]


async def _acquire(broker: sb.SandboxBroker, thread: str = "t-1") -> sb.SandboxHandle:
    with bound_run(ORG, thread=thread):
        return await broker.acquire()


def _stream(rc: int | None, out: str = "", err: str = "", *, host_timeout: bool = False) -> Any:
    data = out.encode()
    return sb.StreamResult(rc, out, len(data), False, err, host_timeout)


# ═════════════════════════ the fake-Docker half ═════════════════════════════


async def test_each_exec_runs_under_timeout_kill_and_pipefail(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    await broker.exec(handle, "false | true", 30)
    argv = docker.command_execs()[-1]
    assert argv[:4] == ["exec", "--workdir", "/workspace", handle.name]
    assert argv[4:7] == ["bash", "-c", sb.EXEC_WRAPPER]
    assert argv[-2:] == ["30", "false | true"], "the command must be ONE argv entry"
    assert 'timeout -s KILL "$1"' in sb.EXEC_WRAPPER
    assert 'bash -o pipefail -c "$2"' in sb.EXEC_WRAPPER
    assert sb.EXEC_WRAPPER.rstrip().endswith("2>&1")


@pytest.mark.parametrize("asked,used", [(9999, 300), (0, 1), (-5, 1), (45, 45)])
async def test_the_timeout_is_clamped(
    broker: sb.SandboxBroker, docker: FakeDocker, asked: int, used: int,
) -> None:
    handle = await _acquire(broker)
    await broker.exec(handle, "true", asked)
    assert docker.command_execs()[-1][-2] == str(used)


async def test_every_exec_ends_with_the_kill_sweep(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    assert handle.init_pid == 1 and handle.keepalive_pid == 7
    await broker.exec(handle, "echo a", 5)
    await broker.exec(handle, "echo b", 5)
    sweeps = docker.sweeps()
    assert len(sweeps) == 2
    assert all(s[-1] == "7" for s in sweeps), "the sweep must spare the keep-alive PID"
    verbs = [c[0] for c in docker.calls if c[0] == "exec"]
    order = ["cmd" if sb.EXEC_WRAPPER in c else "sweep" if sb.KILL_SWEEP in c else "probe"
             for c in docker.calls if c[0] == "exec"]
    assert order == ["probe", "cmd", "sweep", "cmd", "sweep"], (verbs, order)


def test_the_kill_sweep_walks_proc_and_spares_only_init_keepalive_and_itself() -> None:
    script = sb.KILL_SWEEP
    assert 'case "$pid" in 1|"$keep"|"$self") continue' in script
    assert "/proc/[0-9]*" in script, "a process group or a session must not limit the sweep"
    assert "kill -9" in script
    assert "pkill" not in script and " ps " not in script, "the image may lack procps"


async def test_a_survivor_restarts_the_container(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    old_id = handle.container_id
    docker.stream_results.append(_stream(0, "done\n"))
    docker.sweep_results.append(sb.DockerResult(3, "survivors: 41\n", ""))
    result = await broker.exec(handle, "stubborn &", 5)
    assert result.restarted and result.message == sb.SURVIVOR_MESSAGE
    assert result.output == "done\n" and result.exit_code == 0
    assert docker.removals() == [old_id] and handle.container_id != old_id
    assert len(docker.runs()) == 2


async def test_a_failed_sweep_restarts_the_container(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    docker.sweep_results.append(
        sb.DockerResult(126, "", "OCI runtime exec failed: procReady not received")
    )
    result = await broker.exec(handle, "true", 5)
    assert result.restarted
    assert len(docker.runs()) == 2


@pytest.mark.parametrize("err", [
    "Error response from daemon: container abc is not running",
    "Error response from daemon: No such container: mtr-sbx-1",
    "OCI runtime exec failed: exec failed: unable to start container process",
])
async def test_a_broken_container_restarts_once_and_the_command_does_not_rerun(
    broker: sb.SandboxBroker, docker: FakeDocker, err: str,
) -> None:
    handle = await _acquire(broker)
    old_id = handle.container_id
    docker.stream_results.append(_stream(1, err=err))
    result = await broker.exec(handle, "make build", 5)
    assert result.restarted and result.exit_code is None
    assert result.message == sb.RESTART_MESSAGE
    assert "/tmp is empty" in result.message and "run the command again" in result.message
    assert len(docker.command_execs()) == 1, "the broker must not run the command again"
    assert len(docker.runs()) == 2
    assert docker.removals() == [old_id]
    again = await broker.exec(handle, "make build", 5)
    assert not again.restarted and again.exit_code == 0


async def test_a_command_that_fails_by_itself_is_not_a_broken_container(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    docker.stream_results.append(_stream(127, "bash: nope: command not found\n"))
    result = await broker.exec(handle, "nope", 5)
    assert result.exit_code == 127 and not result.restarted
    assert len(docker.runs()) == 1


async def test_a_failed_restart_raises_and_never_runs_on_the_host(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    docker.stream_results.append(_stream(1, err="Error response from daemon: is not running"))
    docker.fail_run = True
    with pytest.raises(sb.SandboxUnavailable, match="Nothing runs on the host"):
        await broker.exec(handle, "true", 5)
    with pytest.raises(sb.SandboxRefused, match="stopped"):
        await broker.exec(handle, "true", 5)
    assert len(docker.command_execs()) == 1


class _RemovalRaceDocker(FakeDocker):
    """Task 4003: the daemon removes a stopped ``--rm`` container by itself.

    While the race container stays, ``rm -f`` answers "already in progress"
    and ``run`` answers that the name is in use. A poll by id finds it
    *polls_until_gone* times, then reports it gone. ``None`` never does.
    """

    def __init__(self, polls_until_gone: int | None) -> None:
        super().__init__()
        self.race_id = ""
        self.polls_left = polls_until_gone
        #: A fake broker clock. Each poll moves it by *poll_cost*, but never
        #: past the timeout of that poll, as the real runner kills the CLI then.
        self.clock: _FakeClock | None = None
        self.poll_cost = 0.0
        #: ``(clock, timeout)`` of each poll by id.
        self.poll_log: list[tuple[float, float]] = []
        #: A poll by id gives this rc with an empty stdout, when not 0.
        self.poll_rc = 0
        #: A poll by id waits on this event, when set.
        self.block_poll: asyncio.Event | None = None

    def _present(self) -> bool:
        return bool(self.race_id) and (self.polls_left is None or self.polls_left >= 0)

    async def run(self, args: Any, *, timeout: float) -> sb.DockerResult:
        argv = list(args)
        if not self._present():
            return await super().run(argv, timeout=timeout)
        if argv[:2] == ["rm", "-f"] and self.race_id in argv[2:]:
            self.calls.append(argv)
            return sb.DockerResult(
                1, "", "Error response from daemon: removal of container "
                f"{self.race_id} is already in progress",
            )
        if argv[:2] == ["ps", "-aq"] and f"id={self.race_id}" in argv:
            self.calls.append(argv)
            if self.clock is not None:
                self.poll_log.append((self.clock.now, timeout))
                self.clock.now += min(self.poll_cost, timeout)
            if self.block_poll is not None:
                await self.block_poll.wait()
            if self.poll_rc:
                return sb.DockerResult(self.poll_rc, "", "error during connect: EOF")
            if self.polls_left is not None:
                self.polls_left -= 1
                if self.polls_left < 0:
                    return sb.DockerResult(0, "", "")
            return sb.DockerResult(0, f"{self.race_id}\n", "")
        if argv[0] == "run":
            self.calls.append(argv)
            return sb.DockerResult(
                125, "", "docker: Error response from daemon: Conflict. The container "
                "name is already in use",
            )
        if argv[0] == "inspect":
            self.calls.append(argv)
            labels = json.dumps({sb.LABEL_ORG: ORG, sb.LABEL_AGENT: "agent-x"})
            return sb.DockerResult(0, f"{self.race_id}|{labels}", "")
        return await super().run(argv, timeout=timeout)

    def polls(self) -> list[list[str]]:
        return [c for c in self.calls if c[:2] == ["ps", "-aq"] and f"id={self.race_id}" in c]


class _FakeClock:
    """The broker clock seam, moved only by the fake Docker."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _watch_removal(
    monkeypatch: pytest.MonkeyPatch, broker: sb.SandboxBroker,
) -> list[list[str]]:
    """Record each orphan note, and give ``capture_logs`` a fresh logger proxy."""
    noted: list[list[str]] = []
    monkeypatch.setattr(broker, "_note_orphans", lambda ids: noted.append(list(ids)))
    monkeypatch.setattr(sb, "_log", structlog.get_logger("orchestrator.sandbox_broker"))
    monkeypatch.setattr(sb, "_REMOVAL_POLL_SECONDS", 0.0)
    return noted


async def test_a_removal_already_in_progress_waits_and_the_restart_starts_clean(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, Any],
) -> None:
    """Task 4003: ``rm -f`` races the ``--rm`` removal of a killed container.

    CI runs 45787602947 and 46361052510 failed so: the broker noted an orphan,
    and the next ``docker run`` hit the name that the old container held.
    """
    docker = _RemovalRaceDocker(polls_until_gone=1)
    broker = sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]
    noted = _watch_removal(monkeypatch, broker)
    handle = await _acquire(broker)
    docker.race_id = handle.container_id
    docker.stream_results.append(_stream(1, err="Error response from daemon: is not running"))
    with structlog.testing.capture_logs() as logs:
        result = await broker.exec(handle, "true", 5)
    assert result.restarted and result.message == sb.RESTART_MESSAGE
    assert handle.container_id and handle.container_id != docker.race_id
    assert len(docker.polls()) == 2, "the broker must poll until the daemon reports it gone"
    assert noted == [], "a container that the daemon removed is not an orphan"
    assert not [x for x in logs if x["event"] == "sandbox_broker.remove_failed"]
    assert not [x for x in logs if x["event"] == "sandbox_broker.start_failed"]
    assert (await broker.exec(handle, "echo hello", 5)).exit_code == 0


def _stuck_removal(
    monkeypatch: pytest.MonkeyPatch, *, poll_cost: float,
) -> tuple[sb.SandboxBroker, _RemovalRaceDocker, _FakeClock, list[list[str]]]:
    """A broker on a fake clock, and a container that the daemon never removes."""
    clock = _FakeClock()
    docker = _RemovalRaceDocker(polls_until_gone=None)
    docker.clock, docker.poll_cost, docker.race_id = clock, poll_cost, "cid-stuck"
    broker = sb.SandboxBroker(docker=docker, clock=clock)  # type: ignore[arg-type]
    noted = _watch_removal(monkeypatch, broker)
    return broker, docker, clock, noted


async def test_a_removal_that_never_ends_is_an_orphan_after_the_deadline(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, Any],
) -> None:
    broker, docker, clock, noted = _stuck_removal(monkeypatch, poll_cost=1.0)
    began = clock.now
    with structlog.testing.capture_logs() as logs:
        await broker._remove_container("cid-stuck", "")
    assert docker.polls(), "the wait must poll by id"
    assert all("name=" not in a for c in docker.polls() for a in c), "never poll by name"
    assert clock.now - began == pytest.approx(sb._REMOVAL_WAIT_SECONDS)
    assert noted == [["cid-stuck"]]
    failed = [x for x in logs if x["event"] == "sandbox_broker.remove_failed"]
    assert len(failed) == 1 and failed[0]["ids"] == ["cid-stuck"]


async def test_a_slow_poll_never_carries_the_wait_past_the_deadline(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, Any],
) -> None:
    """Task 4003: on ssh:// each poll is a new connection, and it can be slow.

    The wait holds the start gate, on remote the one global lock. So each poll
    gets only the time that is left, and the wait ends at the deadline.
    """
    broker, docker, clock, noted = _stuck_removal(monkeypatch, poll_cost=sb._SMALL_TIMEOUT_SECONDS)
    deadline = clock.now + sb._REMOVAL_WAIT_SECONDS
    await broker._remove_container("cid-stuck", "")
    assert docker.poll_log, "the wait must poll at least once"
    for at, timeout in docker.poll_log:
        assert 0 < timeout <= deadline - at, f"a poll at {at} asked for {timeout} s"
    assert clock.now <= deadline + 1e-9, "the wait ran past _REMOVAL_WAIT_SECONDS"
    assert noted == [["cid-stuck"]]


async def test_a_poll_that_fails_is_not_a_gone_container(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, Any],
) -> None:
    """Task 4003: an empty stdout with ``rc != 0`` is no answer, so it is never gone."""
    broker, docker, _clock, noted = _stuck_removal(monkeypatch, poll_cost=1.0)
    docker.poll_rc = 1
    with structlog.testing.capture_logs() as logs:
        await broker._remove_container("cid-stuck", "")
    assert docker.polls(), "the wait must poll by id"
    assert noted == [["cid-stuck"]], "a failed poll must leave the container an orphan"
    assert [x for x in logs if x["event"] == "sandbox_broker.remove_failed"]


async def test_a_cancel_during_the_wait_keeps_the_orphan_record(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, Any],
) -> None:
    """Task 4003: a cancel must not drop the record that the reaper needs."""
    broker, docker, _clock, noted = _stuck_removal(monkeypatch, poll_cost=0.0)
    docker.block_poll = asyncio.Event()
    task = asyncio.create_task(broker._remove_container("cid-stuck", ""))
    await until(lambda: bool(docker.polls()), "the wait must poll by id")
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert noted == [["cid-stuck"]]


async def test_a_host_side_timeout_counts_as_a_kill(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    docker.stream_results.append(_stream(None, "partial", host_timeout=True))
    result = await broker.exec(handle, "sleep 999", 2)
    assert result.timed_out and result.exit_code == 137
    assert len(docker.sweeps()) == 1, "the sweep must still kill what the command left"


async def test_one_exec_at_a_time_per_container(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    active = 0
    peak = 0

    async def slow(_argv: list[str]) -> None:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.05)
        active -= 1

    docker.on_stream = slow
    await asyncio.gather(*(broker.exec(handle, f"echo {i}", 5) for i in range(4)))
    assert peak == 1


async def test_host_files_holds_the_exec_lock(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    handle = await _acquire(broker)
    events: list[str] = []

    async def mark(_argv: list[str]) -> None:
        events.append("exec")

    docker.on_stream = mark
    async with broker.host_files(handle):
        task = asyncio.create_task(broker.exec(handle, "true", 5))
        await asyncio.sleep(0.05)
        events.append("host-done")
    await task
    assert events == ["host-done", "exec"]


async def _two_on_one_dir(broker: sb.SandboxBroker) -> tuple[sb.SandboxHandle, sb.SandboxHandle]:
    h1 = await _acquire(broker, thread="t-a")
    h2 = await _acquire(broker, thread="t-b")
    assert h1.lock is h2.lock, "two threads of one org share the tenant dir"
    return h1, h2


async def test_a_cancelled_exec_sweeps_before_the_dir_is_free(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    """Review round 2: a cancel kills only the CLI, so the sweep must still run.

    The dir stays locked until exactly one sweep ends. A host call on the
    other container of the same dir waits for it.
    """
    h1, h2 = await _two_on_one_dir(broker)

    async def long(_argv: list[str]) -> None:
        await asyncio.sleep(30)

    docker.on_stream = long
    docker.block_sweep = asyncio.Event()
    task = asyncio.create_task(broker.exec(h1, "npm install", 300))
    await until(docker.command_execs, "the command must be running")
    task.cancel()
    await until(docker.sweeps, "the cancel must start the kill sweep")
    assert len(docker.sweeps()) == 1, "the cancel must start ONE kill sweep"
    seen: list[int] = []

    async def host_call() -> None:
        async with broker.host_files(h2):
            seen.append(len(docker.sweeps()))

    host = asyncio.create_task(host_call())
    await asyncio.sleep(0.1)
    assert h1.lock.locked() and not host.done(), "the dir was free while the sweep ran"
    docker.block_sweep.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=5)
    await asyncio.wait_for(host, timeout=5)
    assert seen == [1], "exactly one sweep must end before the dir is free"
    assert not h1.lock.locked()


async def test_a_second_cancel_still_holds_the_dir_until_the_sweep_ends(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    """A second cancel ends the exec's wait, and the sweep task keeps the lock."""
    h1, h2 = await _two_on_one_dir(broker)

    async def long(_argv: list[str]) -> None:
        await asyncio.sleep(30)

    docker.on_stream = long
    docker.block_sweep = asyncio.Event()
    task = asyncio.create_task(broker.exec(h1, "npm install", 300))
    await until(docker.command_execs, "the command must be running")
    task.cancel()
    await until(docker.sweeps, "the first cancel must start the kill sweep")
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=5)
    assert h1.lock.locked(), "a second cancel freed the dir while the sweep ran"
    docker.on_stream = None
    host = asyncio.create_task(broker.exec(h2, "true", 5))
    await asyncio.sleep(0.1)
    assert not host.done()
    docker.block_sweep.set()
    assert (await asyncio.wait_for(host, timeout=5)).exit_code == 0
    await broker.settle()


async def test_an_error_before_the_command_needs_no_sweep(
    broker: sb.SandboxBroker, docker: FakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = await _acquire(broker)
    monkeypatch.setattr(env["settings"], "sandbox_min_free_disk_mb", 5120)
    monkeypatch.setattr(broker, "free_disk_mb", lambda: 1)
    with pytest.raises(sb.SandboxRefused):
        await broker.exec(handle, "true", 5)
    assert docker.sweeps() == [] and not handle.lock.locked()


# ── the output cap ───────────────────────────────────────────────────────────


def test_capped_output_keeps_head_and_tail_and_the_total() -> None:
    """The cap keeps the head, the tail and the total. Task 5354: the
    token-like run at each side of the cut goes, and the marker counts it."""
    capped = sb.CappedOutput(6, 6)
    for chunk in (b"ABC DEFGH", b"-" * 100, b"012345 789"):
        capped.feed(chunk)
    assert capped.total == 119 and capped.truncated
    text = capped.text()
    assert text.startswith("ABC \n... [output cut") and text.endswith("] ...\n 789")
    assert "119 bytes in total" in text
    assert "drops 4 characters of a token-like run" in text
    small = sb.CappedOutput(6, 6)
    small.feed(b"hello world")
    assert small.text() == "hello world" and not small.truncated


def test_capped_output_drops_a_token_run_at_the_cut() -> None:
    """Task 5354 criterion 1. A token sits across each cut: its two
    fragments match no scrub shape, so the cut drops both.

    Mutation: return the head and the tail as they are -> red."""
    first = "msbx_" + "P" * 43
    second = "msbx_" + "Q" * 43
    capped = sb.CappedOutput(64, 40)
    capped.feed(b"line one\n" + b"x" * 30 + b" " + first.encode() + b"\n")
    capped.feed(b"#" * 5000 + b"\n")
    capped.feed(second.encode() + b" tail end\n")
    assert capped.truncated
    text = capped.text()
    head_part = first[: 64 - 40]
    tail_part = second[-(40 - len(" tail end\n")):]
    assert head_part not in text and tail_part not in text
    assert "msbx_" not in text and "PPPP" not in text and "QQQQ" not in text
    assert text.startswith("line one\n" + "x" * 30 + " \n... [output cut")
    assert text.endswith("] ...\n tail end\n")
    dropped = len(head_part) + len(tail_part)
    assert f"drops {dropped} characters of a token-like run" in text


def test_capped_output_untruncated_keeps_every_byte() -> None:
    """Task 5354 criterion 2. An output inside the cap keeps every byte,
    token-like runs too. Mutation: drop the runs when not truncated -> red."""
    raw = "msbx_" + "R" * 43 + " plain\nend=abc+/~"
    capped = sb.CappedOutput(40, 40)
    capped.feed(raw.encode())
    assert not capped.truncated and capped.text() == raw


async def test_the_cli_stream_caps_five_million_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real streaming path, with python in place of the docker binary.
    Lines of ten bytes: the head cut drops 4 characters, the tail cut 3."""
    cli = sb.DockerCLI()
    monkeypatch.setattr(cli, "_binary", lambda: sys.executable)
    result = await cli.stream(
        ["-c", "import sys; sys.stdout.write('aaaaaaaaa\\n' * 500_000)"],
        timeout=60, head=6144, tail=6144,
    )
    assert result.rc == 0 and result.total_bytes == 5_000_000 and result.truncated
    assert result.output.startswith("aaaaaaaaa\n" * 614 + "\n... [output cut")
    assert result.output.endswith("] ...\n\n" + "aaaaaaaaa\n" * 614)
    assert len(result.output) < 12288 + 200
    assert "5000000 bytes in total" in result.output
    assert "drops 7 characters of a token-like run" in result.output


async def test_the_cli_stream_kills_at_the_host_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = sb.DockerCLI()
    monkeypatch.setattr(cli, "_binary", lambda: sys.executable)
    started = time.monotonic()
    result = await cli.stream(
        ["-c", "import time; print('x', flush=True); time.sleep(30)"],
        timeout=1.5, head=100, tail=100,
    )
    assert result.host_timed_out and result.rc is None
    assert time.monotonic() - started < 10


async def test_the_exec_cap_comes_from_settings(
    broker: sb.SandboxBroker, docker: FakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, int] = {}
    original = docker.stream

    async def spy(args: Any, *, timeout: float, head: int, tail: int) -> Any:
        seen.update(head=head, tail=tail)
        return await original(args, timeout=timeout, head=head, tail=tail)

    monkeypatch.setattr(docker, "stream", spy)
    handle = await _acquire(broker)
    await broker.exec(handle, "true", 5)
    assert seen == {"head": 6144, "tail": 6144}


# ── rule 10: the disk checks ─────────────────────────────────────────────────


async def test_the_free_space_floor_refuses_a_start_and_an_exec(
    broker: sb.SandboxBroker, docker: FakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = await _acquire(broker)
    monkeypatch.setattr(env["settings"], "sandbox_min_free_disk_mb", 5120)
    monkeypatch.setattr(broker, "free_disk_mb", lambda: 100)
    with pytest.raises(sb.SandboxRefused, match="below the floor"):
        await broker.exec(handle, "true", 5)
    with pytest.raises(sb.SandboxRefused, match="below the floor"):
        await _acquire(broker, thread="t-new")
    assert docker.command_execs() == []
    assert len(docker.runs()) == 1


def test_the_free_space_is_measured_on_the_state_root_file_system(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[Path] = []

    def usage(path: Any) -> Any:
        seen.append(Path(path))
        return shutil._ntuple_diskusage(10, 5, 42 * 1024 * 1024)  # type: ignore[attr-defined]

    monkeypatch.setattr(sb.shutil, "disk_usage", usage)
    assert sb.SandboxBroker().free_disk_mb() == 42
    from acb_skills.agent_paths import state_root

    assert state_root().is_relative_to(seen[0]) or seen[0] == state_root()


async def test_the_quota_refuses_the_next_exec_until_space_is_free(
    broker: sb.SandboxBroker, docker: FakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_workspace_quota_mb", 1)
    with bound_run(ORG, thread="t-q") as ws:
        handle = await broker.acquire()
    big = ws / "outputs" / "big.bin"
    big.parent.mkdir(parents=True, exist_ok=True)

    async def write_big(_argv: list[str]) -> None:
        big.write_bytes(b"x" * (2 * 1024 * 1024))

    docker.on_stream = write_big
    first = await broker.exec(handle, "make big", 5)
    assert first.exit_code == 0
    assert broker.quota_exceeded(handle), "the measure after the exec must set the flag"
    docker.on_stream = None
    with pytest.raises(sb.SandboxRefused, match="over its quota"):
        await broker.exec(handle, "true", 5)
    assert len(docker.command_execs()) == 1
    big.unlink()  # file_access_delete still works, so the agent frees space
    again = await broker.exec(handle, "true", 5)
    assert again.exit_code == 0 and not broker.quota_exceeded(handle)


async def test_the_quota_bounds_the_count_of_files(
    broker: sb.SandboxBroker, docker: FakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A flood of small files must not use up the inodes of the host."""
    monkeypatch.setattr(env["settings"], "sandbox_workspace_max_files", 5)
    with bound_run(ORG, thread="t-files") as ws:
        handle = await broker.acquire()
    flood = ws / "outputs" / "flood"

    async def write_many(_argv: list[str]) -> None:
        flood.mkdir(parents=True, exist_ok=True)
        for i in range(10):
            (flood / f"f{i}").write_bytes(b"")

    docker.on_stream = write_many
    await broker.exec(handle, "make many", 5)
    assert broker.quota_exceeded(handle) and handle.workspace_files > 5
    docker.on_stream = None
    with pytest.raises(sb.SandboxRefused, match="files"):
        await broker.exec(handle, "true", 5)
    shutil.rmtree(flood)
    assert (await broker.exec(handle, "true", 5)).exit_code == 0


async def test_the_cli_kills_and_reaps_its_process_on_a_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled run or stream leaves no docker CLI process (review P1-b).

    The cancel waits for the spawn, under the hang guard, never a fixed
    sleep: a busy box takes more than 0.5 s to start a process, and a cancel
    before the spawn proves nothing (SBX-15 review P3).
    """
    cli = sb.DockerCLI()
    monkeypatch.setattr(cli, "_binary", lambda: sys.executable)
    spawned: list[asyncio.subprocess.Process] = []
    original = cli._spawn

    async def spy(args: Any, *rest: Any) -> asyncio.subprocess.Process:
        proc = await original(args, *rest)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(cli, "_spawn", spy)
    sleeper = ["-c", "import time; time.sleep(60)"]
    calls = [
        lambda: cli.run(sleeper, timeout=120),
        lambda: cli.stream(sleeper, timeout=120, head=10, tail=10),
    ]
    for call in calls:
        before = len(spawned)
        task = asyncio.create_task(call())
        await until(lambda b=before: len(spawned) > b, "the docker CLI must have started")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert spawned[-1].returncode is not None, "a cancel left the docker CLI running"


def test_the_quota_measure_follows_no_link(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_bytes(b"x" * 100)
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "b.txt").write_bytes(b"y" * 50)
    assert sb._dir_usage(tmp_path) == (150, 3)


# ═════════════════════════ the real-Docker half ═════════════════════════════


#: The Docker half uses its own organization per test process. Two runs on one
#: daemon (a dev box, a verifier) then never share a container name, and the
#: teardown removes only this run's containers.
DOCKER_ORG = f"dddddddd-0000-0000-0000-{uuid.uuid4().hex[:12]}"


def _docker(*args: str, timeout: float = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout,
        encoding="utf-8", errors="replace",
    )


@pytest.fixture(scope="module")
def docker_image(coding_sandbox_image: str) -> str:  # noqa: F811
    """The coding image of WS-43b, by its immutable ID. No registry pull."""
    return coding_sandbox_image


@pytest.fixture(scope="module")
def bind_mounts_work(docker_image: str, tmp_path_factory: pytest.TempPathFactory) -> bool:
    probe = tmp_path_factory.mktemp("bind-probe")
    result = _docker(
        "run", "--rm", "--mount", f"type=bind,source={probe},target=/w", docker_image, "true",
    )
    return result.returncode == 0


def _use_named_volumes(monkeypatch: pytest.MonkeyPatch, image: str, made: list[str]) -> None:
    """Docker Desktop only: mount a named volume where production binds a dir."""
    names: dict[str, str] = {}

    def args(self: sb.Mount) -> list[str]:
        key = str(self.source)
        if key not in names:
            name = f"mtr-test-{uuid.uuid4().hex[:10]}"
            assert _docker("volume", "create", name).returncode == 0
            fix = _docker(
                "run", "--rm", "--user", "0:0",
                "--mount", f"type=volume,source={name},target=/v",
                image, "chown", "1000:1000", "/v",
            )
            assert fix.returncode == 0, fix.stderr
            names[key] = name
            made.append(name)
        spec = f"type=volume,source={names[key]},target={self.target}"
        return ["--mount", spec + (",readonly" if self.readonly else "")]

    monkeypatch.setattr(sb.Mount, "args", args)


@pytest.fixture
async def real(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, docker_image: str, bind_mounts_work: bool,
) -> Any:
    env = configure_env(monkeypatch, tmp_path)
    monkeypatch.setattr(env["settings"], "sandbox_image", docker_image)
    monkeypatch.setattr(sb, "_process_ids", _REAL_PROCESS_IDS)
    volumes: list[str] = []
    if not bind_mounts_work:
        _use_named_volumes(monkeypatch, docker_image, volumes)
    broker = sb.SandboxBroker()
    env.update(broker=broker, bind=bind_mounts_work)
    try:
        yield env
    finally:
        await broker.settle()  # a sweep after a cancel may still run
        await broker.stop()
        left = _docker("ps", "-aq", "--filter", f"label=metorite.org={DOCKER_ORG}").stdout.split()
        if left:
            _docker("rm", "-f", *left)
        for name in volumes:
            _docker("volume", "rm", "-f", name)


def _strays(handle: sb.SandboxHandle) -> list[str]:
    """Every PID in the container except init, the keep-alive and the probe."""
    probe = _docker("exec", handle.name, "bash", "-c", sb.PID_PROBE)
    assert probe.returncode == 0, probe.stderr
    pids = [p for p in probe.stdout.split() if p.isdigit()]
    return [p for p in pids if p != str(handle.keepalive_pid)]


async def _real_handle(real: dict[str, Any], thread: str = "t-docker") -> sb.SandboxHandle:
    with bound_run(DOCKER_ORG, thread=thread):
        return await real["broker"].acquire()


@pytest.mark.sandbox_docker
async def test_docker_a_pipe_keeps_the_exit_code(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    broker = real["broker"]
    assert (await broker.exec(handle, "false | true", 20)).exit_code == 1
    assert (await broker.exec(handle, "(exit 7) | cat", 20)).exit_code == 7
    assert (await broker.exec(handle, "echo ok | cat", 20)).exit_code == 0


@pytest.mark.sandbox_docker
async def test_docker_a_setsid_child_dies_with_its_exec(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    result = await real["broker"].exec(
        handle, "setsid sleep 300 >/dev/null 2>&1 </dev/null & echo started", 20,
    )
    assert result.exit_code == 0 and "started" in result.output and not result.restarted
    assert _strays(handle) == [], "a setsid child outlived its exec"


@pytest.mark.sandbox_docker
async def test_docker_a_double_forked_child_dies_with_its_exec(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    result = await real["broker"].exec(
        handle, "( (sleep 300 >/dev/null 2>&1 </dev/null &) & ); echo forked", 20,
    )
    assert result.exit_code == 0 and "forked" in result.output
    assert _strays(handle) == [], "a double-forked child outlived its exec"


@pytest.mark.sandbox_docker
async def test_docker_many_orphans_die_with_their_exec(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    result = await real["broker"].exec(
        handle,
        "for i in $(seq 1 40); do (setsid sleep 300 >/dev/null 2>&1 </dev/null &); done; "
        "echo spawned",
        30,
    )
    assert "spawned" in result.output
    assert _strays(handle) == []


#: A leader that leaves by ``syscall(SYS_exit)`` while a worker thread runs
#: shows State Z, and the worker keeps writing (review P1-a, zombie_probe.py).
ZOMBIE_LEADER = """cat > /tmp/zl.py <<'PY'
import ctypes, platform, threading, time
def work():
    while True:
        with open("/tmp/alive", "a") as fh:
            fh.write("x")
        time.sleep(0.1)
threading.Thread(target=work).start()
time.sleep(0.3)
ctypes.CDLL(None).syscall(60 if platform.machine() == "x86_64" else 93, 0)
PY
setsid python3 /tmp/zl.py >/dev/null 2>&1 </dev/null &
leader=$!
sleep 1.5
grep -q '^State:.Z' /proc/$leader/status && echo leader-is-zombie
echo started"""


@pytest.mark.sandbox_docker
async def test_docker_a_zombie_leader_with_a_live_thread_dies(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    broker = real["broker"]
    result = await broker.exec(handle, ZOMBIE_LEADER, 20)
    assert "leader-is-zombie" in result.output, f"the probe did not make the case: {result.output}"
    assert not result.restarted, result.message
    first = await broker.exec(handle, "wc -c < /tmp/alive", 20)
    await asyncio.sleep(1.5)
    second = await broker.exec(handle, "wc -c < /tmp/alive", 20)
    assert first.output.strip() == second.output.strip(), (
        "the worker thread kept writing after the sweep said clean"
    )
    assert _strays(handle) == []


@pytest.mark.sandbox_docker
async def test_docker_a_background_child_that_holds_stdout_cannot_hang_the_exec(
    real: dict[str, Any],
) -> None:
    handle = await _real_handle(real)
    started = time.monotonic()
    result = await real["broker"].exec(handle, "sleep 300 & echo bg", 2)
    assert time.monotonic() - started < 2 + sb._HOST_GRACE_SECONDS + 10
    assert "bg" in result.output
    assert _strays(handle) == []


@pytest.mark.sandbox_docker
async def test_docker_a_cancelled_exec_leaves_nothing_running(real: dict[str, Any]) -> None:
    """Review round 2: Stop kills the CLI, and the sweep must kill the command.

    The checks use a raw ``docker exec``, so no later broker exec can sweep
    for us and hide the defect.
    """
    handle = await _real_handle(real)
    task = asyncio.create_task(real["broker"].exec(
        handle, "while :; do echo x >> /tmp/beat; sleep 0.2; done", 300,
    ))
    await asyncio.sleep(2.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=60)
    assert _strays(handle) == [], "the command outlived the cancel"

    def beats() -> str:
        result = _docker("exec", handle.name, "sh", "-c", "wc -c < /tmp/beat")
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    first = beats()
    await asyncio.sleep(1.5)
    assert beats() == first, "the file kept growing after the cancel returned"
    assert int(first) > 0, "the loop never ran, so the test proved nothing"


@pytest.mark.sandbox_docker
async def test_docker_a_timeout_kills(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    started = time.monotonic()
    result = await real["broker"].exec(handle, "sleep 30", 2)
    elapsed = time.monotonic() - started
    assert result.exit_code == 137 and result.timed_out
    # The container's timeout fires at 2 s. The host grace would fire at 17 s,
    # so 14 s leaves room for a slow runner and still tells the two apart.
    assert elapsed < 2 + sb._HOST_GRACE_SECONDS - 3, (
        f"the timeout did not kill in time ({elapsed:.1f} s)"
    )
    assert _strays(handle) == []


@pytest.mark.sandbox_docker
async def test_docker_output_is_capped(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    # Lines of ten bytes. Task 5354: the cut drops the token-like run on each
    # side of it, 4 characters of the head and 3 of the tail. The exec runs
    # with pipefail, and `yes` dies by SIGPIPE, so `|| true` keeps rc 0.
    result = await real["broker"].exec(
        handle, "(yes aaaaaaaaa || true) | head -c 5000000", 60)
    assert result.exit_code == 0
    assert result.output_bytes == 5_000_000 and result.truncated
    assert result.output.startswith("aaaaaaaaa\n" * 614 + "\n... [output cut")
    assert result.output.endswith("] ...\n\n" + "aaaaaaaaa\n" * 614)
    assert len(result.output) < 12288 + 200
    assert "5000000 bytes in total" in result.output


@pytest.mark.sandbox_docker
async def test_docker_a_broken_container_is_restarted(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    broker = real["broker"]
    await broker.exec(handle, "echo stale > /tmp/marker", 20)
    assert _docker("kill", handle.name).returncode == 0
    result = await broker.exec(handle, "echo hello", 20)
    assert result.restarted and result.exit_code is None
    assert result.message == sb.RESTART_MESSAGE
    after = await broker.exec(handle, "ls -A /tmp | wc -l", 20)
    assert after.exit_code == 0 and after.output.strip() == "0", "/tmp must be empty"
    assert (await broker.exec(handle, "echo hello", 20)).output.strip() == "hello"


@pytest.mark.sandbox_docker
async def test_docker_the_flags_of_rule_6_hold_in_a_real_container(real: dict[str, Any]) -> None:
    handle = await _real_handle(real)
    broker = real["broker"]
    uid, _gid = _REAL_PROCESS_IDS()
    assert (await broker.exec(handle, "id -u", 20)).output.strip() == str(uid)
    status = (await broker.exec(handle, "cat /proc/self/status", 20)).output
    assert "CapEff:\t0000000000000000" in status
    assert "NoNewPrivs:\t1" in status
    assert (await broker.exec(handle, "ls /sys/class/net", 20)).output.split() == ["lo"]
    assert (await broker.exec(handle, "touch /usr/x", 20)).exit_code != 0, "the root is writable"
    assert (await broker.exec(handle, "touch /tmp/x", 20)).exit_code == 0
    assert (await broker.exec(handle, "getent hosts example.com", 20)).exit_code != 0


@pytest.mark.sandbox_docker
async def test_docker_the_bind_mount_writes_show_on_the_host_with_the_gateway_uid(
    real: dict[str, Any],
) -> None:
    """WS-43c done-when 3. Production binds the tenant dir, so CI proves it."""
    if not real["bind"]:
        pytest.skip("Docker Desktop refused the host bind mount (spec §5.2). CI runs this.")
    with bound_run(DOCKER_ORG, thread="t-bind") as ws:
        (ws / "outputs").mkdir(exist_ok=True)
        (ws / ".git" / "hooks").mkdir(parents=True)
        (ws / ".git" / "config").write_text("[remote]\n url = https://x-token:TOKEN@h\n")
        handle = await real["broker"].acquire()
    broker = real["broker"]
    wrote = await broker.exec(handle, "echo from-sandbox > /workspace/outputs/f.txt", 20)
    assert wrote.exit_code == 0, wrote.output
    host_file = ws / "outputs" / "f.txt"
    assert host_file.read_text().strip() == "from-sandbox"
    if hasattr(os, "getuid"):
        assert host_file.stat().st_uid == os.getuid()
    listing = await broker.exec(handle, "ls -A /workspace/.git | wc -l", 20)
    assert listing.output.strip() == "0", "the container must see an empty .git"
    hook = await broker.exec(handle, "echo evil > /workspace/.git/hooks/post-commit", 20)
    assert hook.exit_code != 0, "the container wrote into the covered .git"
    assert not (ws / ".git" / "hooks" / "post-commit").exists()
    assert "TOKEN" in (ws / ".git" / "config").read_text()
