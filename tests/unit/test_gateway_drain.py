"""A gateway restart is a gap shorter than the holds that hide it (H-60 follow-up).

Measured on 2026-10-08. Sixteen gateway restarts. Most of them were down for
11 to 16 s, which Caddy's 30 s hold and the workbench's 25 s retry hide. Four
were not: uvicorn's drain after SIGTERM had no bound and ran 30, 32, 90 and
90 s, the last two ending in SIGKILL. The port is closed for the whole drain,
so each one showed "Metorite is updating" to every member.

The fix has two halves, and this file fences both:

1. ``deploy/hostinger/gateway-drain.sh`` runs as ``ExecStop=``, BEFORE the
   stop signal, while the old process still serves. It waits for running chat
   answers and Projects agent runs, read from ``GET /internal/drain``.
2. ``--timeout-graceful-shutdown`` bounds the drain after the signal, so the
   gap is that bound plus the start.

RESUME-5 (``chat_run_continuity.md`` §4.12.5, task 3265) adds a step before
the first count. The script calls ``POST /internal/drain/park`` once, with its
own bound, inside the bound of the wait. A failed call lets the drain go on.
While a park runs, the count reads it as a running run. Each with the mutation
that turns it red:

* ``test_it_parks_once_before_the_first_count``: call the park after the
  count, or twice.
* ``test_a_gateway_with_no_park_route_still_drains``: ``exit 0`` on a failed
  park, and the first release skips the wait for working runs.
* ``test_a_park_that_hangs_cannot_hold_the_stop``: drop the ``-m`` bound.
* ``test_nothing_to_park_logs_as_before``: log a line for ``parked 0``.
* ``test_the_park_fits_inside_the_bound``: take ``start`` after the park.
* ``test_a_park_in_flight_counts_as_a_running_run``: drop
  ``parking_threads`` from ``_chat_runs``, and the stop cuts a park before
  its drain saves the reply.
"""
from __future__ import annotations

import http.server
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fastapi import BackgroundTasks

ROOT = Path(__file__).resolve().parents[2]
UNIT = ROOT / "deploy/hostinger/acb-gateway.service"
SCRIPT = ROOT / "deploy/hostinger/gateway-drain.sh"
GATEWAY_FETCH = ROOT / "workbench/control_plane/src/lib/gatewayFetch.ts"
MAIN = ROOT / "apps/services/gateway/gateway/main.py"

#: The slowest start measured on the box, from "Started acb-gateway.service" to
#: "Uvicorn running", on 2026-10-08 (09:33:05 to 09:33:21). Python imports
#: take nearly all of it; `uv run` takes 0.09 s.
WORST_START_S = 16

#: The lifespan shutdown on a clean restart, from "Waiting for application
#: shutdown" to "Finished server process". It read under 1 s on every restart
#: of 2026-10-08. ⚠️ It is longer only when the stop step gave up at its bound
#: with work still live. Then `stop_runs` (6 s) and the audit drain (5 s) can
#: add up to 11 s. That case is rare, and it still ends far sooner than the
#: 90 s SIGKILL it replaces.
CLEAN_LIFESPAN_S = 1


def _org_send_drain_s() -> float:
    """WS-WB WB-1c. The longest wait of the org send drain in the lifespan:
    its wait for the writes plus its grace for the cancels. A write takes
    some milliseconds, so the full wait comes only with a stalled database
    link. The restart gap counts it in full, from the real constants."""
    from gateway.routes.whatsapp.org_send import DRAIN_GRACE_S, DRAIN_TIMEOUT_S

    return DRAIN_TIMEOUT_S + DRAIN_GRACE_S


def _handover_stop_s() -> float:
    """WS-WB WB-5b. The longest wait of the lifespan for the hand-over
    consumer to stop, from the real constant. It runs before the org send
    drain, so the restart gap counts it too."""
    from gateway.routes.whatsapp.org_handover import CONSUMER_STOP_S

    return CONSUMER_STOP_S


def _media_stop_s() -> float:
    """WS-WB WB-1d-1. The longest wait of the lifespan for the media fetch of
    the org numbers to stop, from the real constant. The restart gap counts
    it too."""
    from gateway.routes.whatsapp.org_media import FETCH_STOP_S

    return FETCH_STOP_S


def _unit() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for ln in UNIT.read_text(encoding="utf-8").splitlines():
        if "=" in ln and not ln.lstrip().startswith(("#", ";")):
            k, v = ln.split("=", 1)
            out.setdefault(k.strip(), []).append(v.strip())
    return out


def _effective_exec_start() -> list[str]:
    """The ExecStart list that systemd runs: the base unit, then each drop-in
    of ``acb-gateway.service.d`` in name order. An empty ``ExecStart=`` resets
    the list (WS-49 BH-2, B1). ``50-hardening.conf`` resets it and runs the
    venv binary, so a flag on the base line alone is not a flag that runs."""
    files = [UNIT, *sorted((UNIT.parent / f"{UNIT.name}.d").glob("*.conf"))]
    starts: list[str] = []
    for f in files:
        for ln in f.read_text(encoding="utf-8").splitlines():
            s = ln.strip()
            if s.startswith(("#", ";")) or not s.startswith("ExecStart="):
                continue
            value = s.split("=", 1)[1].strip()
            starts = [] if value == "" else [*starts, value]
    return starts


def _drain_bound_s() -> int:
    (start,) = _effective_exec_start()
    m = re.search(r"--timeout-graceful-shutdown[ =](\d+)", start)
    assert m, "ExecStart has no --timeout-graceful-shutdown, so the drain has no bound"
    return int(m.group(1))


def _retry_deadline_s() -> float:
    src = GATEWAY_FETCH.read_text(encoding="utf-8")
    m = re.search(r"deadlineMs:\s*([\d_]+)", src)
    assert m, "GATEWAY_RETRY.deadlineMs moved; read it from its new home"
    return int(m.group(1).replace("_", "")) / 1000


def _script_wait_s() -> int:
    m = re.search(r'GATEWAY_DRAIN_WAIT_SECONDS:-(\d+)', SCRIPT.read_text(encoding="utf-8"))
    assert m
    return int(m.group(1))


def _script_park_s() -> int:
    m = re.search(r'GATEWAY_DRAIN_PARK_SECONDS:-(\d+)', SCRIPT.read_text(encoding="utf-8"))
    assert m, "the park call has no bound of its own"
    return int(m.group(1))


class TestTheRestartGapFitsTheHolds:
    def test_the_drain_has_a_bound(self) -> None:
        assert 1 <= _drain_bound_s()

    def test_the_effective_exec_start_is_the_one_that_runs(self) -> None:
        """WS-49 BH-2 B1. The drain bound must be on the ExecStart that systemd
        runs. The base unit and the hardening drop-in each carry the flag."""
        (start,) = _effective_exec_start()
        assert "--timeout-graceful-shutdown" in start
        if (UNIT.parent / f"{UNIT.name}.d" / "50-hardening.conf").is_file():
            assert start.startswith("/opt/acb/app/.venv/bin/uvicorn "), start
        (base,) = _unit()["ExecStart"]
        assert "--timeout-graceful-shutdown" in base, (
            "the base unit lost the flag. A rollback that drops the drop-in "
            "would run a drain with no bound"
        )

    def test_the_drain_plus_the_start_fits_the_workbench_retry(self) -> None:
        # The workbench calls the gateway on localhost, so Caddy's hold does not
        # cover it. Its own retry does, and it is the shorter of the two. The
        # org send drain (WB-1c), the stop of the hand-over consumer (WB-5b)
        # and the stop of the media fetch (WB-1d-1) run in the lifespan, so
        # their worst cases count.
        gap = (_drain_bound_s() + CLEAN_LIFESPAN_S + _org_send_drain_s()
               + _handover_stop_s() + _media_stop_s() + WORST_START_S)
        assert gap < _retry_deadline_s(), (
            f"a restart can be down {gap}s, and the workbench retries only "
            f"{_retry_deadline_s()}s, so members see 'Metorite is updating'"
        )

    def test_the_stop_step_runs_the_drain_script_from_the_checkout(self) -> None:
        (stop,) = _unit()["ExecStop"]
        assert stop == "/bin/bash /opt/acb/app/deploy/hostinger/gateway-drain.sh"
        assert SCRIPT.is_file()

    def test_systemd_outwaits_the_script(self) -> None:
        # TimeoutStopSec= bounds EACH ExecStop= command. A bound below the
        # script's own wait makes systemd kill the script and send SIGTERM
        # early, which is safe, but then the wait does not do its job.
        (timeout,) = _unit()["TimeoutStopSec"]
        # The script's last poll can start just before its bound: one poll
        # interval plus one curl of at most 2 s, and a margin.
        assert int(timeout) >= _script_wait_s() + 1 + 2 + 5

    def test_systemd_outwaits_the_drain(self) -> None:
        # The same bound then covers SIGTERM to exit. Below the drain plus the
        # lifespan shutdown, systemd would SIGKILL a gateway that is closing
        # cleanly, and lose the audit flush at the end of the lifespan.
        (timeout,) = _unit()["TimeoutStopSec"]
        assert int(timeout) >= (_drain_bound_s() + _org_send_drain_s()
                                + _handover_stop_s() + _media_stop_s() + 20)

    def test_the_park_fits_inside_the_bound(self) -> None:
        """RESUME-5. The bound starts before the park call, so the park time
        is inside the wait and ``test_systemd_outwaits_the_script`` still
        holds. The route answers before curl gives up on it."""
        from orchestrator import pending_ask

        code = [
            ln.strip() for ln in SCRIPT.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")
        ]
        start = code.index("start=$(now_ms)")
        park = next(i for i, ln in enumerate(code) if 'call POST "$park_url"' in ln)
        first_count = next(i for i, ln in enumerate(code) if ln == 'runs="$(runs_now)"')
        assert start < park < first_count
        assert sum("call POST" in ln for ln in code) == 2, "one park call and one last call"
        assert pending_ask.STOP_PARK_SECONDS < _script_park_s() < _script_wait_s()
        (timeout,) = _unit()["TimeoutStopSec"]
        # Plus the 3 s of the last call.
        assert int(timeout) >= _script_wait_s() + 1 + 2 + 3 + 5

    def test_the_apply_installs_the_unit_before_it_restarts_the_gateway(self) -> None:
        apply = (ROOT / "scripts/vps_apply.sh").read_text(encoding="utf-8")
        cp = apply.index('deploy/hostinger/acb-gateway.service" /etc/systemd/system/')
        reload_ = apply.index("sudo systemctl daemon-reload", cp)
        restart = apply.index("sudo systemctl restart acb-gateway", cp)
        assert cp < reload_ < restart


# ── The script, run for real against a real HTTP server ─────────────────────


def _bash() -> str | None:
    if os.name == "nt":
        # Not WSL's bash.exe: a WSL shell cannot reach a Windows 127.0.0.1.
        git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


BASH = _bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="no bash with curl on this machine")


class _Counts:
    """A fake gateway: answers each GET with the next status and count.

    RESUME-5: *park* is the answer of ``POST .../park``, and *park_delay*
    holds that answer back. With no *park*, a POST gets the 501 of a server
    with no such route. ``calls`` and ``seen_auth`` count the GETs only, and
    ``order`` holds each method in the order it came."""

    def __init__(self, answers: list[tuple[int, str]], *,
                 park: tuple[int, str] | None = None, park_delay: float = 0.0) -> None:
        self.answers = answers
        self.seen_auth: list[str | None] = []
        self.calls = 0
        self.park_auth: list[str | None] = []
        self.park_stop: list[str | None] = []
        self.park_paths: list[str] = []
        self.order: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                outer.order.append("GET")
                outer.seen_auth.append(self.headers.get("Authorization"))
                i = min(outer.calls, len(outer.answers) - 1)
                outer.calls += 1
                status, body = outer.answers[i]
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

            def do_POST(self) -> None:
                outer.order.append("POST")
                outer.park_auth.append(self.headers.get("Authorization"))
                outer.park_stop.append(self.headers.get("X-Gateway-Stop"))
                outer.park_paths.append(self.path)
                if park is None:
                    self.send_error(501)
                    return
                if park_delay:
                    time.sleep(park_delay)
                status, body = park
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body.encode())
                except OSError:
                    return  # curl gave up first

            def log_message(self, *_a: object) -> None:
                return

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/internal/drain"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _runs(n: int) -> tuple[int, str]:
    return 200, f'{{"runs":{n},"chat":{n},"projects":0}}'


def _run_script(url: str, wait_s: int = 5,
                park_s: int | None = None) -> tuple[subprocess.CompletedProcess[str], float]:
    env = {
        **os.environ,
        "GATEWAY_DRAIN_URL": url,
        "GATEWAY_DRAIN_WAIT_SECONDS": str(wait_s),
        "GATEWAY_DRAIN_POLL_SECONDS": "0.2",
        "GATEWAY_INTERNAL_TOKEN": "tok-123",
    }
    env.pop("GATEWAY_DRAIN_PARK_URL", None)
    env.pop("GATEWAY_DRAIN_PARK_SECONDS", None)
    if park_s is not None:
        env["GATEWAY_DRAIN_PARK_SECONDS"] = str(park_s)
    t0 = time.monotonic()
    proc = subprocess.Popen(
        [BASH, str(SCRIPT)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=os.name != "nt",
    )
    try:
        stdout, stderr = proc.communicate(timeout=40)
    except subprocess.TimeoutExpired:
        # Kill the whole tree. On Windows a plain kill stops only Git Bash's
        # launcher, and its MSYS child keeps the pipe open, so the test hangs
        # instead of failing (verifier, 2026-10-08).
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, 9)
        proc.communicate(timeout=10)
        pytest.fail("the drain script ran past 40 s, so its bound does not hold")
    out = subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
    return out, time.monotonic() - t0


class TestTheTokenStaysOffTheCommandLine:
    """Any user on the box can read a command line with `ps`. The service
    token grants everything, so it goes to curl on stdin only."""

    def _code(self) -> list[str]:
        return [
            ln for ln in SCRIPT.read_text(encoding="utf-8").splitlines()
            if not ln.lstrip().startswith("#")
        ]

    def test_the_token_is_used_once_and_through_stdin(self) -> None:
        uses = [
            i for i, ln in enumerate(self._code())
            if re.search(r"\$\{?token\b", ln)
        ]
        assert len(uses) == 1, "the token is used in more than one place"
        line = self._code()[uses[0]]
        follow = self._code()[uses[0] + 1]
        assert line.lstrip().startswith('body="$(printf ') and line.rstrip().endswith("\\")
        assert "curl" in follow and "-K -" in follow

    def test_no_header_flag_carries_anything(self) -> None:
        code = "\n".join(self._code())
        assert not re.search(r"(^|\s)(-H|--header)(\s|=)", code)
        assert code.count("Authorization") == 1


@needs_bash
class TestTheDrainScript:
    def test_it_waits_until_every_run_ends(self) -> None:
        fake = _Counts([_runs(2), _runs(1), _runs(1), _runs(0)])
        try:
            out, _ = _run_script(fake.url)
        finally:
            fake.close()
        assert out.returncode == 0
        assert fake.calls == 4, "it stopped polling before the count reached 0"
        assert "every run ended" in out.stdout

    def test_it_sends_the_internal_token(self) -> None:
        fake = _Counts([_runs(0)])
        try:
            _run_script(fake.url)
        finally:
            fake.close()
        assert fake.seen_auth == ["Bearer tok-123"]

    def test_a_run_that_never_ends_cannot_hold_the_stop(self) -> None:
        fake = _Counts([_runs(1)])
        try:
            out, took = _run_script(fake.url, wait_s=1)
        finally:
            fake.close()
        assert out.returncode == 0
        assert 1 <= took < 10
        assert "still going" in out.stdout

    def test_zero_runs_stops_at_once(self) -> None:
        fake = _Counts([_runs(0)])
        try:
            out, took = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0 and took < 10 and fake.calls == 1

    def test_an_older_gateway_with_no_route_stops_at_once(self) -> None:
        # The first deploy runs the NEW script against the OLD process.
        fake = _Counts([(404, '{"detail":"Not Found"}')])
        try:
            out, took = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0 and took < 10
        assert "no count" in out.stdout

    def test_a_body_with_no_count_stops_at_once(self) -> None:
        fake = _Counts([(200, '{"status":"ok"}')])
        try:
            out, took = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0 and took < 10

    def test_a_crashed_gateway_stops_at_once(self) -> None:
        fake = _Counts([_runs(0)])
        url = fake.url
        fake.close()  # nothing listens on the port now
        out, took = _run_script(url, wait_s=30)
        assert out.returncode == 0 and took < 10

    def test_one_missed_read_mid_wait_does_not_end_the_wait(self) -> None:
        fake = _Counts([_runs(2), (500, "{}"), _runs(1), _runs(0)])
        try:
            out, _ = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0 and fake.calls == 4
        assert "every run ended" in out.stdout

    def test_a_count_that_stops_answering_mid_wait_stops_the_wait(self) -> None:
        fake = _Counts([_runs(3), (500, "{}")])
        try:
            out, took = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0 and took < 10
        assert "stopped answering" in out.stdout

    def test_the_last_call_says_that_the_stop_comes(self) -> None:
        """Task 7069. Also at the bound, which is when a stop cuts an answer."""
        for answers, wait_s in ([_runs(1)], 1), ([_runs(0)], 5), ([_runs(3), (500, "{}")], 30):
            fake = _Counts(answers)
            try:
                out, _ = _run_script(fake.url, wait_s=wait_s)
            finally:
                fake.close()
            assert out.returncode == 0
            assert fake.order[-1] == "POST"
            assert fake.park_paths == ["/internal/drain/park", "/internal/drain/cut"]

    def test_the_cut_word_makes_only_the_last_call(self) -> None:
        """`release.sh` sends it before it stops the front ends."""
        fake = _Counts([_runs(5)])
        try:
            subprocess.run([BASH, str(SCRIPT), "cut"], check=True, timeout=20, env={
                **os.environ, "GATEWAY_DRAIN_URL": fake.url, "GATEWAY_INTERNAL_TOKEN": "tok-123"})
        finally:
            fake.close()
        assert (fake.order, fake.park_paths) == (["POST"], ["/internal/drain/cut"])

    # ── RESUME-5: the park before the first count ───────────────────────────

    def test_it_parks_once_before_the_first_count(self) -> None:
        fake = _Counts([_runs(1), _runs(0)], park=(200, '{"tried": 2, "parked": 2}'))
        try:
            out, _ = _run_script(fake.url)
        finally:
            fake.close()
        assert out.returncode == 0
        # The last call is the notice of task 7069, after the last count.
        assert fake.order == ["POST", "GET", "GET", "POST"]
        assert fake.park_paths == ["/internal/drain/park", "/internal/drain/cut"]
        assert set(fake.park_auth) == {"Bearer tok-123"}, "each sends the internal token"
        assert fake.park_stop == ["1", "1"], "each says that it is the stop step"
        assert "gateway-drain: parked 2 run(s) that wait on a person" in out.stdout
        assert "every run ended" in out.stdout

    def test_a_gateway_with_no_park_route_still_drains(self) -> None:
        """The first release runs the NEW script against the OLD process, which
        answers 404. The drain still waits for the working runs."""
        fake = _Counts([_runs(2), _runs(1), _runs(0)], park=(404, '{"detail":"Not Found"}'))
        try:
            out, _ = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0
        assert fake.calls == 3, "a failed park must not end the drain"
        assert "no park answer" in out.stdout and "every run ended" in out.stdout

    def test_a_server_with_no_post_and_a_crashed_gateway_go_on(self) -> None:
        fake = _Counts([_runs(0)])  # no park: the POST gets 501
        try:
            out, took = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0 and took < 10 and fake.calls == 1
        assert "no park answer" in out.stdout

    def test_a_park_that_hangs_cannot_hold_the_stop(self) -> None:
        # The park answers after 20 s, and its bound is 1 s. A bash on Windows
        # spends some seconds to start its processes, so the margin is wide.
        fake = _Counts([_runs(0)], park=(200, '{"tried": 1, "parked": 1}'), park_delay=20)
        try:
            out, took = _run_script(fake.url, wait_s=30, park_s=1)
        finally:
            fake.close()
        assert out.returncode == 0
        assert took < 12, f"the park held the stop {took:.1f}s, past its 1 s bound"
        assert fake.calls == 1 and "no park answer" in out.stdout

    def test_nothing_to_park_logs_as_before(self) -> None:
        fake = _Counts([_runs(0)], park=(200, '{"tried": 0, "parked": 0}'))
        try:
            out, _ = _run_script(fake.url, wait_s=30)
        finally:
            fake.close()
        assert out.returncode == 0
        assert out.stdout == "gateway-drain: 0 runs, so the stop goes ahead now\n"


# ── The route ────────────────────────────────────────────────────────────────


class _Task:
    def __init__(self, done: bool) -> None:
        self._done = done

    def done(self) -> bool:
        return self._done


AUTH = {"Authorization": "Bearer tok-123"}
#: What the stop step sends: the token and its own header.
STOP = {**AUTH, "X-Gateway-Stop": "1"}


@pytest.fixture
def idle(monkeypatch: pytest.MonkeyPatch):
    """No chat run, no Projects run, no parked question."""
    from gateway.routes.projects import agent_dispatch
    from orchestrator import executor, pending_ask, stream_relay

    monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {})
    monkeypatch.setattr(agent_dispatch, "_RUNS", set())
    monkeypatch.setattr(executor, "_pending_user_input", executor._PendingUserInput())
    monkeypatch.setattr(pending_ask, "_STOP_WAITS", {})


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch, idle):
    from fastapi import FastAPI
    from fastapi.responses import StreamingResponse
    from gateway.routes import drain

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "tok-123")
    app = FastAPI()
    app.include_router(drain.router)
    app.add_middleware(drain.AfterResponseCounter)
    app.state.seen = []

    @app.post("/send")
    async def send(background: BackgroundTasks) -> dict[str, bool]:
        async def close_thread() -> None:
            app.state.seen.append(await drain.drain())

        background.add_task(close_thread)
        return {"sent": True}

    @app.get("/stream")
    async def stream() -> StreamingResponse:
        async def body():
            yield "data: one\n\n"
            app.state.seen.append(await drain.drain())
            yield "data: two\n\n"

        return StreamingResponse(body(), media_type="text/event-stream")

    return app


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    return TestClient(app)


class TestTheDrainRoute:
    def test_it_refuses_a_caller_without_the_internal_token(self, client) -> None:
        assert client.get("/internal/drain").status_code == 401
        bad = client.get("/internal/drain", headers={"Authorization": "Bearer nope"})
        assert bad.status_code == 401

    def test_it_counts_live_chat_and_projects_runs_and_skips_ended_ones(
        self, client, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from gateway.routes.projects import agent_dispatch
        from orchestrator import stream_relay

        monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {
            "t1": _Task(False), "t2": _Task(False), "t3": _Task(True),
        })
        monkeypatch.setattr(agent_dispatch, "_RUNS", {_Task(False), _Task(True)})
        r = client.get("/internal/drain", headers=AUTH)
        assert r.status_code == 200
        assert r.json() == {
            "runs": 3, "chat": 2, "projects": 1,
            "after_response": 0, "email_teardowns": 0,
            "channel_reports": 0, "waiting_on_a_person": 0,
        }

    def test_it_counts_a_held_mailbox_teardown(
        self, client, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # WS-17 EM-G11f1b, fix round 1. A purge door stops its wait at 60 s,
        # and the rest of the teardown runs on in `_TEARDOWNS`. The
        # credentials went with the rows, so a stop must wait for it.
        from gateway.routes.email import teardown

        monkeypatch.setattr(teardown, "_TEARDOWNS", {_Task(False), _Task(True)})
        body = client.get("/internal/drain", headers=AUTH).json()
        assert body["email_teardowns"] == 1
        assert body["runs"] == 1

    def test_it_counts_a_pending_channel_report(
        self, client, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # CH-TEAM-2e. The report at Act and report runs after the node in
        # `_REPORT_TASKS`. `park.file_owner_report` has no idempotency key,
        # so a stop must wait for a report that has not ended.
        from gateway.routes.workflows import channel_post

        monkeypatch.setattr(channel_post, "_REPORT_TASKS", {_Task(False), _Task(True)})
        body = client.get("/internal/drain", headers=AUTH).json()
        assert body["channel_reports"] == 1
        assert body["runs"] == 1

    def test_a_run_waiting_on_a_person_is_not_waited_for(
        self, client, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # An ask_user card can wait an hour. Counting it would make every
        # restart in that hour wait the full bound, and then end it anyway.
        from orchestrator import executor, stream_relay

        monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {
            "asks": _Task(False), "works": _Task(False),
        })
        parked = executor._PendingUserInput()
        parked.park("req-1", _Task(False), "asks")
        parked.park("req-2", _Task(True), "works")  # answered already
        monkeypatch.setattr(executor, "_pending_user_input", parked)
        body = client.get("/internal/drain", headers=AUTH).json()
        assert body["chat"] == 1 and body["waiting_on_a_person"] == 1
        assert body["runs"] == 1

    def test_an_idle_gateway_reads_zero(self, client) -> None:
        assert client.get("/internal/drain", headers=AUTH).json()["runs"] == 0

    def test_work_after_the_response_is_counted_while_it_runs(self, app, client) -> None:
        # The email send closes the thread in a BackgroundTask. The bounded
        # drain would cut it, so the stop step must wait for it.
        assert client.post("/send").json() == {"sent": True}
        (during,) = app.state.seen
        assert during["after_response"] == 1 and during["runs"] == 1
        assert client.get("/internal/drain", headers=AUTH).json()["after_response"] == 0

    def test_an_open_stream_is_never_counted(self, app, client) -> None:
        # A stream ends only when its client goes. Counting it would make every
        # restart wait the full bound.
        assert "two" in client.get("/stream").text
        (during,) = app.state.seen
        assert during["after_response"] == 0 and during["runs"] == 0

    # ── RESUME-5: the park route ────────────────────────────────────────────

    def test_the_park_route_refuses_a_caller_without_the_internal_token(self, client) -> None:
        assert client.post("/internal/drain/park").status_code == 401
        bad = client.post("/internal/drain/park", headers={"Authorization": "Bearer nope"})
        assert bad.status_code == 401

    def test_the_park_route_takes_only_the_stop_step(self, client) -> None:
        """It takes the token and the header of the stop step, in that order."""
        assert client.post("/internal/drain/park", headers=AUTH).status_code == 404
        assert client.post("/internal/drain/park",
                           headers={**AUTH, "X-Gateway-Stop": "0"}).status_code == 404
        assert client.post("/internal/drain/park",
                           headers={"X-Gateway-Stop": "1"}).status_code == 401

    def test_with_nothing_to_park_the_route_answers_zero(self, client) -> None:
        r = client.post("/internal/drain/park", headers=STOP)
        assert r.status_code == 200
        assert r.json() == {"tried": 0, "parked": 0}

    def test_the_park_route_reads_nothing_from_the_request(
        self, client, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """R5: no tenant and no member come from the request. Each park uses
        the org of its own run (``pending_ask.park_for_stop``). The route
        takes no parameter, and a body or a query that names an org changes
        nothing. Mutation: give the route an ``org`` parameter -> red. The
        route adds no database or Redis site: ``test_db_engine_seam.py`` and
        ``test_tenant_redis.py`` fence the seams."""
        import inspect

        from gateway.routes import drain
        from orchestrator import pending_ask

        assert inspect.signature(drain.drain_park).parameters == {}
        seen: list[tuple[tuple, dict]] = []

        async def _park_at_stop(*a, **k):
            seen.append((a, k))
            return {"tried": 0, "parked": 0}

        monkeypatch.setattr(pending_ask, "park_at_stop", _park_at_stop)
        r = client.post("/internal/drain/park?organization_id=org-x&org=org-x",
                        headers=STOP, json={"organization_id": "org-x", "member": "a@b.c"})
        assert r.status_code == 200 and r.json() == {"tried": 0, "parked": 0}
        assert seen == [((), {})], "the route passes nothing from the request"

    def test_a_park_in_flight_counts_as_a_running_run(
        self, client, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Until its park pops the Future, the thread reads as waiting on a
        person. The count must read it as running, or a first count of 0 lets
        the stop cut the park before the drain of the run saves the reply."""
        import asyncio

        from orchestrator import executor, pending_ask, stream_relay

        monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {"asks": _Task(False)})
        waits = executor._PendingUserInput()
        waits.park("req-1", _Task(False), "asks")
        monkeypatch.setattr(executor, "_pending_user_input", waits)
        loop = asyncio.new_event_loop()
        try:
            wake, outcome = loop.create_future(), loop.create_future()
            monkeypatch.setattr(pending_ask, "_STOP_WAITS", {"req-1": (wake, outcome, "asks")})
            body = client.get("/internal/drain", headers=AUTH).json()
            assert body["chat"] == 0 and body["waiting_on_a_person"] == 1, "not woken yet"
            wake.set_result(None)
            body = client.get("/internal/drain", headers=AUTH).json()
            assert body["chat"] == 1 and body["runs"] == 1, "a park in flight is counted"
            assert body["waiting_on_a_person"] == 0
            outcome.set_result(False)  # the park refused: the run waits again
            body = client.get("/internal/drain", headers=AUTH).json()
            assert body["chat"] == 0 and body["waiting_on_a_person"] == 1
        finally:
            loop.close()

    def test_the_gateway_mounts_the_route_outside_a_try(self) -> None:
        # A mount inside `try: ... except: pass` fails silently, and the stop
        # step then reads a 404 on every restart and never waits.
        src = MAIN.read_text(encoding="utf-8")
        i = src.index("from gateway.routes.drain import router as _drain_router")
        line_start = src.rindex("\n", 0, i) + 1
        assert src[line_start:i] == "", "the drain import is indented, so it sits in a block"
        assert "app.include_router(_drain_router)\n" in src
        assert "\napp.add_middleware(AfterResponseCounter)\n" in src


@pytest.mark.parametrize(("brand", "told"), [("aroh", True), ("metorite", False)])
def test_only_aroh_tells_the_console(monkeypatch, brand: str, told: bool) -> None:
    """Task 7069. Only Aroh bills a cut answer, so Metorite makes no call."""
    import asyncio

    from acb_auth import console_resolve
    from acb_common import brand as brand_mod
    from gateway.routes.drain import drain_cut

    calls: list[int] = []

    async def _tell() -> bool:
        calls.append(1)
        return True

    monkeypatch.setattr(console_resolve, "serving_stops_on_console", _tell)
    monkeypatch.setattr(brand_mod, "current_brand", lambda: type("B", (), {"key": brand}))
    assert asyncio.run(drain_cut()) == {"told": told}
    assert len(calls) == int(told)


def test_the_notice_takes_the_token_and_the_header(monkeypatch) -> None:
    """Task 7069."""
    from acb_auth import deps
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import drain

    monkeypatch.setattr(deps, "_get_internal_token", lambda: "tok-123")
    app = FastAPI()
    app.include_router(drain.router)
    client = TestClient(app)
    url = "/internal/drain/cut"
    token, step = {"Authorization": "Bearer tok-123"}, {"X-Gateway-Stop": "1"}
    assert client.post(url).status_code == 401, "the token comes before the header"
    assert client.post(url, headers=step).status_code == 401
    assert client.post(url, headers={**step, "Authorization": "Bearer other"}).status_code == 401
    assert client.post(url, headers=token).status_code == 404
    good = client.post(url, headers={**token, **step})
    assert (good.status_code, good.json()) == (200, {"told": False})


def test_the_stop_step_sends_the_header() -> None:
    """These two files name it, and no other file does."""
    found = {
        str(p.relative_to(ROOT)) for top in ("apps", "packages", "deploy", "workbench", "scripts")
        for p in (ROOT / top).rglob("*")
        if p.suffix in {".py", ".sh", ".ts", ".tsx"} and "node_modules" not in p.parts
        and p.is_file() and "X-Gateway-Stop" in p.read_text(encoding="utf-8", errors="ignore")
    }
    assert found == {"deploy/hostinger/gateway-drain.sh",
                     "apps/services/gateway/gateway/routes/drain.py"}


def test_a_release_says_it_before_it_cuts_a_front_end() -> None:
    code = (ROOT / "deploy/gcp/release.sh").read_text(encoding="utf-8")
    live = code[code.index("zdr_live_stop() {"):]
    assert live.index("tell_stop") < live.index("systemctl stop acb-workbench")
    cand = code[code.index("zdr_cand_stop() {"):]
    # Both front ends in one call: two waits in a row are longer than the free time.
    assert cand.index("tell_stop") < cand.index(
        "systemctl stop aroh-cand-op.service aroh-cand-wb.service") < cand.index("for u in")
    boot = (ROOT / "deploy/gcp/bootstrap.sh").read_text(encoding="utf-8")
    assert boot.count("systemctl restart caddy") == 1
    assert boot.index('tell_stop "$APP_LINK/.env"') < boot.index("systemctl restart caddy")


def test_the_free_time_is_longer_than_each_wait_of_a_stop() -> None:
    """Task 7069. A cut in the last second of a wait must still be free."""
    from customer_console.cut_answer import RESTART_SECONDS

    settle = 6  # the Console needs this long at most to write the row
    front_ends = 90  # DefaultTimeoutStopSec: their units name no other bound
    for unit in ("acb-workbench", "acb-operator-console"):
        text = (ROOT / f"deploy/hostinger/{unit}.service").read_text(encoding="utf-8")
        assert "TimeoutStopSec" not in text
    drain = _script_wait_s() + 1 + 2 + 3
    (gateway,) = _unit()["TimeoutStopSec"]
    # The first notice to the second one, then the second one to the end.
    assert front_ends + drain + settle < RESTART_SECONDS
    assert int(gateway) + settle < RESTART_SECONDS


@needs_bash
@pytest.mark.parametrize("fault", ["hangs", "refuses", "no env file", "none"])
def test_a_notice_that_fails_does_not_hold_a_release(tmp_path: Path, fault: str) -> None:
    """Run the real function of lib.sh, under the same `set -e`."""
    code = (ROOT / "deploy/gcp/lib.sh").read_text(encoding="utf-8")
    fn = code[code.index("tell_stop() {"):]
    fn = fn[: fn.index("\n}\n") + 3]
    fake = _Counts([_runs(1)], park=(200, '{"told":true}'), park_delay=8 if fault == "hangs" else 0)
    port = fake.server.server_address[1]
    if fault in ("refuses", "no env file"):
        fake.close()
    env_file = tmp_path / ".env"
    if fault != "no env file":
        env_file.write_text("GATEWAY_INTERNAL_TOKEN=tok-123\n", encoding="utf-8")
    t0 = time.monotonic()
    try:
        out = subprocess.run(
            [BASH, "-c", f'set -euo pipefail\nGCP_DIR="$1"\nnote() {{ echo "$*"; }}\n{fn}'
             'tell_stop "$2" "$3"\necho "goes on"',
             "x", str(ROOT / "deploy/gcp"), str(env_file), str(port)],
            capture_output=True, text=True, timeout=30)
    finally:
        if fault in ("hangs", "none"):
            fake.close()
    told, last = out.stdout.splitlines()
    assert (out.returncode, last) == (0, "goes on"), out.stderr
    assert ("did NOT take" in told) == (fault != "none") and "tok-123" not in out.stdout
    assert time.monotonic() - t0 < 6
    if fault in ("hangs", "none"):
        assert fake.park_paths == ["/internal/drain/cut"]
        assert fake.park_auth == ["Bearer tok-123"]


def test_a_console_that_hangs_does_not_hold_the_gateway(monkeypatch) -> None:
    """The gateway gives up before the 3 s of the stop step, and never raises."""
    import asyncio
    import socket

    from acb_auth import console_resolve

    with socket.socket() as mute:
        mute.bind(("127.0.0.1", 0))
        mute.listen(1)  # it takes the call and never answers
        settings = type("S", (), {
            "customer_console_url": f"http://127.0.0.1:{mute.getsockname()[1]}",
            "customer_console_deployment_key": "k"})
        monkeypatch.setattr(console_resolve, "get_settings", lambda: settings)
        monkeypatch.setattr(console_resolve, "is_wired", lambda: True)
        t0 = time.monotonic()
        assert asyncio.run(console_resolve.serving_stops_on_console()) is False
        assert 1.5 < time.monotonic() - t0 < 3


@pytest.mark.parametrize(("status", "told"), [(204, True), (403, False), (500, False)])
def test_the_client_says_true_only_when_the_console_took_it(monkeypatch, status, told) -> None:
    import asyncio

    import httpx
    from acb_auth import console_resolve

    seen: list[str] = []

    def _answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(status)

    settings = type("S", (), {
        "customer_console_url": "http://console", "customer_console_deployment_key": "k"})
    monkeypatch.setattr(console_resolve, "get_settings", lambda: settings)
    monkeypatch.setattr(console_resolve, "is_wired", lambda: True)
    monkeypatch.setattr(console_resolve, "_new_http_client", lambda *_a: httpx.AsyncClient(
        transport=httpx.MockTransport(_answer)))
    assert asyncio.run(console_resolve.serving_stops_on_console()) is told
    assert seen == ["/registry/serving/stops"]
