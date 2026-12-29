"""CIV-SMOKE-TURN (task 4061) — the release smoke runs one real model turn.

Spec: ``project-docs/specs/projects_ai_chat.md`` §21.10.

``scripts/smoke_chat_turn.py`` is DARK. This file is the fence (R7) for its
claims, with a fake stream, a fake journal and a fake spend read:

  1. Off by default: no turn, no spend read, no model call.
  2. On with no cap: REFUSED, exit 2, and nothing is written.
  3. A spend at or over the cap, or a spend that cannot be read: a WARNING
     line, no turn, and exit 0.
  4. A stream with no ``done``, an empty saved answer, or a Traceback in the
     log window: red (exit 1), and no PASS line.
  5. The cookie never reaches the argv or the environment of journalctl, and
     journalctl reads ``/dev/null``.
  6. The sub-bounds of the turn fit inside ``SMOKE_TURN_S``.
"""
from __future__ import annotations

import fcntl
import importlib.util
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
COOKIE = "__Secure-authjs.session-token=JWE-turn-0815"
NOW = datetime(2026, 11, 27, 6, 0, tzinfo=UTC)


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # a dataclass reads its module from sys.modules
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def turn(tmp_path):
    mod = _load("smoke_chat_turn")
    mod._test_state = str(tmp_path / "smoke-chat-turn.json")
    return mod


def _jl(msg: str, ts_s: int = 1_795_752_000) -> str:
    """One line of ``journalctl -o json``."""
    return json.dumps({"MESSAGE": msg, "__REALTIME_TIMESTAMP": str(ts_s * 1_000_000)})


QUIET_LOG = "\n".join([_jl("INFO run.start"), _jl("INFO run.finished")]) + "\n"


def _rollup(*costs: tuple[str, float]) -> dict:
    return {"days": [{"date": d, "cost": c} for d, c in costs], "totals": {}}


class Fake:
    """The BFF, the stream and the journal of one run."""

    def __init__(self, *, spend=(200, _rollup(("2026-10-31", 50.0), ("2026-11-26", 1.25))),
                 frames=None, status=200, answer="There are 3 integrations.",
                 journal=(0, QUIET_LOG)):
        self.spend = spend
        self.frames = frames if frames is not None else [
            b'data: {"type":"tool_start","id":"t1","name":"list_integrations"}\n',
            b"\n",
            b'data: {"type":"delta","content":"There are 3."}\n',
            b'data: {"type":"done","run_id":"r1"}\n',
        ]
        self.status = status
        self.answer = answer
        self.journal_out = journal
        self.calls: list[tuple[str, str]] = []
        self.posted: dict | None = None
        self.windows: list[tuple[float, float]] = []

    def call(self, base, cookie, method, path, body=None):
        assert cookie == COOKIE
        self.calls.append((method, path))
        if path.startswith("/api/observability/cost"):
            return self.spend
        if path.endswith("/messages") and method == "GET":
            aid = self.posted["assistantMessageId"] if self.posted else None
            return 200, [{"id": "u1", "role": "user", "content": "hi"},
                         {"id": aid, "role": "assistant", "content": self.answer}]
        return 200, {}

    def stream(self, base, cookie, body):
        self.posted = body
        if self.status != 200:
            return self.status, "upstream refused"
        return 200, iter(self.frames)

    def journal(self, since, until):
        self.windows.append((since, until))
        return self.journal_out


def _run(turn, fake: Fake, cfg) -> int:
    return turn.run("https://app.example", COOKIE, "sid-1", cfg, fake.call,
                    stream=fake.stream, journal=fake.journal, now=lambda: NOW,
                    nap=lambda _s: None)


def _on(turn, cap="5", **extra):
    env = {"SMOKE_CHAT_TURN": "1", "SMOKE_CHAT_TURN_CAP_USD": cap,
           "SMOKE_TURN_STATE": turn._test_state, **extra}
    return turn.read_config(env)


def _state(turn) -> dict | None:
    p = Path(turn._test_state)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ── 1. The switch and the cap ───────────────────────────────────────────────


@pytest.mark.parametrize("value", ["", "0", "off", "false", "no", "2", "enabled"])
def test_the_turn_is_off_unless_the_switch_says_on(turn, value) -> None:
    cfg = turn.read_config({"SMOKE_CHAT_TURN": value, "SMOKE_CHAT_TURN_CAP_USD": "5"})
    assert cfg.on is False and cfg.refusal is None


def test_off_by_default_runs_no_turn(turn, capsys) -> None:
    fake = Fake()
    assert _run(turn, fake, turn.read_config({})) == 0
    assert fake.calls == [] and fake.posted is None and fake.windows == []
    assert "skip T0 turn: SMOKE_CHAT_TURN is off" in capsys.readouterr().out


@pytest.mark.parametrize("cap", ["", "  ", "0", "-1", "nan", "inf", "five"])
def test_on_with_no_valid_cap_is_a_refusal(turn, cap) -> None:
    cfg = turn.read_config({"SMOKE_CHAT_TURN": "1", "SMOKE_CHAT_TURN_CAP_USD": cap})
    assert cfg.on is True and cfg.refusal
    assert "SMOKE_CHAT_TURN_CAP_USD" in cfg.refusal


def test_a_valid_cap_is_read(turn) -> None:
    cfg = _on(turn, "2.50")
    assert cfg.refusal is None and cfg.cap_usd == 2.5


# ── 2. The spend ────────────────────────────────────────────────────────────


def test_the_spend_is_this_utc_month_only(turn) -> None:
    body = _rollup(("2026-10-31", 99.0), ("2026-11-01", 1.0), ("2026-11-27", 0.5))
    assert turn.month_spend(200, body, NOW) == 1.5


@pytest.mark.parametrize(("status", "body"), [
    (200, {"days": [], "by_model": {}, "totals": {"cost": 0}}),  # the BFF's EMPTY
    (403, {"detail": "no"}),
    (200, None),
    (200, {"days": [{"date": "2026-11-27", "cost": "x"}]}),
])
def test_a_spend_that_cannot_be_read_is_unknown_and_never_zero(turn, status, body) -> None:
    assert turn.month_spend(status, body, NOW) is None


@pytest.mark.parametrize(("spent", "cap"), [(5.0, "5"), (7.5, "5")])
def test_a_spend_at_or_over_the_cap_skips_the_turn(turn, capsys, spent, cap) -> None:
    fake = Fake(spend=(200, _rollup(("2026-11-02", spent))))
    assert _run(turn, fake, _on(turn, cap)) == turn.SKIPPED
    out = capsys.readouterr().out
    assert "WARNING T1 turn skipped" in out and "at or over the cap" in out
    assert fake.posted is None, "no model call over the cap"


@pytest.mark.parametrize(("spend", "why"), [
    ((200, {"days": [], "totals": {}}), "gave no days"),
    ((403, {"detail": "no"}), "gave HTTP 403"),
    ((0, None), "gave no answer"),
    ((200, None), "gave no list of days"),
    ((200, {"days": [{"date": "2026-11-27", "cost": "x"}]}), "does not parse"),
    ((200, {"days": ["x"]}), "does not parse"),
])
def test_an_unknown_spend_runs_the_turn_and_names_the_case(turn, capsys, spend, why) -> None:
    """Task 6936: the count guard holds the cap, so the metering may be blind."""
    fake = Fake(spend=spend)
    assert _run(turn, fake, _on(turn)) == 0
    out = capsys.readouterr().out
    assert fake.posted is not None and _state(turn)["turns"] == 1
    assert "note T1 the metered spend is not known" in out and why in out, out
    assert "metered unknown of $5.00" in out
    assert "WARNING T1" not in out, "deploy.yml reads a WARNING T1 as a skipped turn"


def test_a_cost_read_that_ends_the_process_is_an_unknown_spend(turn, capsys) -> None:
    """The real ``_call`` prints FAIL and exits when the box does not answer."""
    fake = Fake()
    real = fake.call

    def call(base, cookie, method, path, body=None):
        if path.startswith("/api/observability/cost"):
            print("FAIL GET /api/observability/cost: the box did not answer")
            raise SystemExit(1)
        return real(base, cookie, method, path, body)

    fake.call = call
    assert _run(turn, fake, _on(turn)) == 0
    out = capsys.readouterr().out
    assert fake.posted is not None and "gave no answer" in out
    assert "FAIL" not in out, "deploy.yml reads a FAIL line as red"


def test_a_lost_count_file_is_named(turn, capsys) -> None:
    assert _run(turn, Fake(), _on(turn)) == 0
    assert "note T1 there is no count file" in capsys.readouterr().out
    assert _run(turn, Fake(), _on(turn)) == 0
    assert "no count file" not in capsys.readouterr().out


@pytest.mark.parametrize("spend", [(200, {"days": [], "totals": {}}), (403, None)])
def test_an_unknown_spend_never_runs_past_the_cap(turn, spend) -> None:
    """A cap of $1 at $0.25 a turn is 4 turns, and no more, with no metering."""
    posted = 0
    for _ in range(10):
        fake = Fake(spend=spend)
        rc = _run(turn, fake, _on(turn, "1"))
        assert rc == (0 if fake.posted else turn.SKIPPED)
        posted += fake.posted is not None
    assert posted == 4 and _state(turn)["turns"] == 4


# ── 3. The turn ─────────────────────────────────────────────────────────────


def test_a_good_turn_passes_all_four_checks(turn, capsys) -> None:
    fake = Fake()
    assert _run(turn, fake, _on(turn)) == 0
    out = capsys.readouterr().out
    for line in ("ok   T1 turn 1 this month, counted $0.25 and metered $1.25 of $5.00", "ok   T2 stream done (tools: list_integrations)",
                 "ok   T3 saved answer", "ok   T4 no Traceback"):
        assert line in out, out
    body = fake.posted
    assert body["agentName"] == "orchestrator" and body["mode"] == "copilot"
    assert body["threadId"] == "sid-1" and "list_integrations" in body["message"]
    since, until = fake.windows[0]
    assert since <= until


def test_a_stream_without_done_is_red(turn, capsys) -> None:
    fake = Fake(frames=[b'data: {"type":"delta","content":"half"}\n'])
    assert _run(turn, fake, _on(turn)) == 1
    out = capsys.readouterr().out
    assert "FAIL T2 stream: the stream ended with no done event" in out
    assert fake.windows, "the log is still read after a failed stream"


def test_an_error_event_is_red(turn, capsys) -> None:
    fake = Fake(frames=[b'data: {"type":"error","content":"Gateway error: 500"}\n',
                        b'data: {"type":"done"}\n'])
    assert _run(turn, fake, _on(turn)) == 1
    assert "FAIL T2 stream: an error event: Gateway error: 500" in capsys.readouterr().out


def test_a_refused_stream_is_red(turn, capsys) -> None:
    fake = Fake(status=429)
    assert _run(turn, fake, _on(turn)) == 1
    assert "FAIL T2 stream: HTTP 429" in capsys.readouterr().out


def test_a_stream_past_its_deadline_is_red(turn) -> None:
    ticks = iter([0.0, 500.0])
    got = turn.read_stream(iter([b'data: {"type":"delta"}\n', b'data: {"type":"done"}\n']),
                           deadline=100.0, clock=lambda: next(ticks))
    assert got.late and not got.done


@pytest.mark.parametrize("answer", ["", "   ", None])
def test_an_empty_saved_answer_is_red(turn, capsys, answer) -> None:
    fake = Fake(answer=answer)
    assert _run(turn, fake, _on(turn)) == 1
    out = capsys.readouterr().out
    assert "FAIL T3 saved answer" in out
    reads = [p for m, p in fake.calls if p.endswith("/messages")]
    assert len(reads) == turn.READ_TRIES


def test_a_traceback_of_this_turn_is_red_and_prints_no_log_text(turn, capsys) -> None:
    tb = ('{"event": "run.failed", "thread_id": "sid-1", "exception": '
          '"Traceback (most recent call last):\\n  File \\"x.py\\"\\nValueError: secret-of-x"}')
    fake = Fake(journal=(0, "\n".join([_jl("INFO run.start"), _jl(tb, 1_795_752_007)])))
    assert _run(turn, fake, _on(turn)) == 1
    out = capsys.readouterr().out
    assert "FAIL T4 gateway log: 1 Traceback(s) of this turn at 04:00:07 UTC" in out, out
    assert "secret-of-x" not in out and "ValueError" not in out and "x.py" not in out
    assert "journalctl -u acb-gateway" in out


def test_a_traceback_of_another_run_is_a_warning_and_prints_no_log_text(turn, capsys) -> None:
    """Review P1: the window is shared with every tenant on the box."""
    lines = [_jl("INFO run.start"),
             _jl('{"thread_id": "other-tenant", "exception": "Traceback (most recent call last):'
                 ' tenant-secret"}', 1_795_752_003),
             _jl("Traceback (most recent call last):", 1_795_752_004),
             _jl('  File "/opt/acb/app/tenant_code.py", line 9', 1_795_752_004)]
    fake = Fake(journal=(0, "\n".join(lines)))
    assert _run(turn, fake, _on(turn)) == 0
    out = capsys.readouterr().out
    assert "WARNING T4 gateway log: 2 Traceback(s)" in out and "04:00:03, 04:00:04" in out
    assert "FAIL" not in out
    assert "tenant-secret" not in out and "tenant_code" not in out and "other-tenant" not in out


def test_a_message_of_control_bytes_is_read(turn) -> None:
    """journald keeps a message with ANSI colour as a list of bytes."""
    raw = list(b"\x1b[31mTraceback (most recent call last): sid-1")
    line = json.dumps({"MESSAGE": raw, "__REALTIME_TIMESTAMP": "1795752000000000"})
    level, _ = turn.judge_journal(0, line, "sid-1")
    assert level == "fail"


@pytest.mark.parametrize(("rc", "text", "why"), [
    (1, "", "exited 1"),
    (0, "", "no line"),
])
def test_an_unread_log_is_a_warning_and_never_red(turn, capsys, rc, text, why) -> None:
    fake = Fake(journal=(rc, text))
    assert _run(turn, fake, _on(turn)) == 0
    out = capsys.readouterr().out
    assert "WARNING T4" in out and why in out


# ── 3b. The count guard (fix round 1: the cap must not trust Redis) ─────────

ZERO_ROLLUP = {"days": [{"date": f"2026-11-{d:02d}", "cost": 0.0} for d in range(1, 28)]
               + [{"date": f"2026-10-{d:02d}", "cost": 0.0} for d in range(28, 32)],
               "totals": {"cost": 0.0, "tokens": 0, "calls": 0}}


def test_the_count_is_written_before_the_turn(turn) -> None:
    seen: list = []
    fake = Fake()
    real_stream = fake.stream

    def stream(base, cookie, body):
        seen.append(_state(turn))
        return real_stream(base, cookie, body)

    fake.stream = stream
    assert _run(turn, fake, _on(turn)) == 0
    assert seen == [{"month": "2026-11", "turns": 1}], "a crash in the turn must still count"


def test_a_missing_file_is_zero_turns(turn) -> None:
    assert _state(turn) is None
    assert _run(turn, Fake(), _on(turn)) == 0
    assert _state(turn) == {"month": "2026-11", "turns": 1}


@pytest.mark.parametrize(("turns", "est", "runs"), [
    (19, None, True),    # 19 x 0.25 = 4.75 < 5
    (20, None, False),   # 20 x 0.25 = 5.00, at the cap
    (25, None, False),
    (4, "1.25", False),  # 4 x 1.25 = 5.00
    (0, "3", True),      # 1 x 3 = 3.00
    (1, "3", False),     # 2 x 3 = 6.00, and the first turn alone is under 5
    (49, "0.1", True),   # 50 x 0.1 = 5.00, whatever the float says
    (50, "0.1", False),
])
def test_counted_turns_at_the_cap_skip_with_no_spend_read(turn, capsys, turns, est,
                                                         runs) -> None:
    Path(turn._test_state).write_text(json.dumps({"month": "2026-11", "turns": turns}),
                                      encoding="utf-8")
    extra = {"SMOKE_CHAT_TURN_EST_USD": est} if est else {}
    fake = Fake()
    assert _run(turn, fake, _on(turn, "5", **extra)) == (0 if runs else turn.SKIPPED)
    out = capsys.readouterr().out
    if runs:
        assert fake.posted is not None and _state(turn)["turns"] == turns + 1
    else:
        assert "WARNING T1 turn skipped" in out and "one more turn is over the cap" in out
        assert fake.posted is None and fake.calls == [], "the count guard needs no Redis"
        assert _state(turn)["turns"] == turns, "a skip does not count"


def test_the_month_rolls_over(turn) -> None:
    Path(turn._test_state).write_text(json.dumps({"month": "2026-10", "turns": 999}),
                                      encoding="utf-8")
    fake = Fake()
    assert _run(turn, fake, _on(turn)) == 0
    assert fake.posted is not None
    assert _state(turn) == {"month": "2026-11", "turns": 1}


@pytest.mark.parametrize("body", [
    "{not json", "", "[]", '{"month": "2026-11"}', '{"month": "2026-11", "turns": -1}',
    '{"month": "2026-11", "turns": "3"}', '{"month": "2026-11", "turns": true}',
    '{"month": "Nov", "turns": 1}', '{"month": "2026-11", "turns": 1.5}',
])
def test_a_corrupt_count_file_fails_closed(turn, capsys, body) -> None:
    Path(turn._test_state).write_text(body, encoding="utf-8")
    fake = Fake()
    assert _run(turn, fake, _on(turn)) == turn.SKIPPED
    assert "does not parse" in capsys.readouterr().out
    assert fake.posted is None and fake.calls == []
    assert Path(turn._test_state).read_text(encoding="utf-8") == body, "never repaired by hand"


def test_a_count_dir_that_does_not_exist_skips(turn, tmp_path, capsys) -> None:
    fake = Fake()
    cfg = _on(turn, SMOKE_TURN_STATE=str(tmp_path / "no-such-dir" / "c.json"))
    assert _run(turn, fake, cfg) == turn.SKIPPED
    assert "cannot be opened" in capsys.readouterr().out
    assert fake.posted is None


def test_a_count_that_cannot_be_written_skips(turn, monkeypatch, capsys) -> None:
    monkeypatch.setattr(turn, "write_count", lambda *a: False)
    fake = Fake()
    assert _run(turn, fake, _on(turn)) == turn.SKIPPED
    assert "cannot be written" in capsys.readouterr().out
    assert fake.posted is None


def test_a_count_held_by_another_smoke_skips(turn, capsys) -> None:
    with open(turn._test_state + ".lock", "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fake = Fake()
        assert _run(turn, fake, _on(turn)) == turn.SKIPPED
    assert "another smoke holds the turn count" in capsys.readouterr().out
    assert fake.posted is None


def test_the_write_is_atomic_and_leaves_no_temp_file(turn) -> None:
    assert turn.write_count(turn._test_state, "2026-11", 7)
    d = Path(turn._test_state).parent
    assert sorted(p.name for p in d.iterdir()) == ["smoke-chat-turn.json"]
    assert turn.read_count(turn._test_state, "2026-11") == 7


def test_a_rollup_of_zeros_after_a_counted_turn_does_not_stop_the_month(turn, capsys) -> None:
    """Task 6936: the Console meters a routed turn, so the rollup stays at zero
    after a good turn. That is unknown (verifier F1), and it is no skip."""
    Path(turn._test_state).write_text(json.dumps({"month": "2026-11", "turns": 2}),
                                      encoding="utf-8")
    fake = Fake(spend=(200, ZERO_ROLLUP))
    assert turn.month_spend(200, ZERO_ROLLUP, NOW, turns_this_month=2) is None
    assert _run(turn, fake, _on(turn)) == 0
    out = capsys.readouterr().out
    assert "holds no call after a counted turn" in out and "WARNING T1" not in out
    assert fake.posted is not None and _state(turn)["turns"] == 3


def test_a_redis_rollup_of_zeros_is_zero_before_the_first_turn(turn) -> None:
    """No turn this month: zero is the expected answer, or the turn never starts."""
    fake = Fake(spend=(200, ZERO_ROLLUP))
    assert _run(turn, fake, _on(turn)) == 0
    assert fake.posted is not None


def test_zeros_with_calls_are_a_real_zero(turn) -> None:
    body = dict(ZERO_ROLLUP, totals={"cost": 0.0, "calls": 4})
    assert turn.month_spend(200, body, NOW, turns_this_month=3) == 0.0


@pytest.mark.parametrize("est", ["0", "-1", "x", "nan"])
def test_a_bad_estimate_is_a_refusal(turn, est) -> None:
    cfg = _on(turn, SMOKE_CHAT_TURN_EST_USD=est)
    assert cfg.refusal and "SMOKE_CHAT_TURN_EST_USD" in cfg.refusal


def test_the_estimate_defaults_to_a_quarter(turn) -> None:
    assert _on(turn).est_usd == 0.25


# ── 4. The journal child: no cookie, no stdin, a time window ────────────────


def test_journalctl_gets_no_cookie_and_reads_dev_null(turn, monkeypatch) -> None:
    seen: dict = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return subprocess.CompletedProcess(argv, 0, "{}\n", "")

    monkeypatch.setenv("SMOKE_COOKIE", COOKIE)
    monkeypatch.setattr(turn.subprocess, "run", fake_run)
    assert turn.read_journal(1_800_000_000.4, 1_800_000_090.9) == (0, "{}\n")
    argv, kw = seen["argv"], seen["kw"]
    assert COOKIE not in " ".join(argv)
    assert "SMOKE_COOKIE" not in kw["env"] and COOKIE not in kw["env"].values()
    assert kw["stdin"] is subprocess.DEVNULL
    assert kw["timeout"] == turn.JOURNAL_S
    assert argv[:3] == ["journalctl", "-u", "acb-gateway"]
    assert argv[argv.index("--since") + 1] == "@1800000000"
    assert argv[argv.index("--until") + 1] == "@1800000091"
    assert argv[argv.index("-o") + 1] == "json"


def test_a_journal_that_hangs_is_an_unread_log(turn, monkeypatch) -> None:
    def hang(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    monkeypatch.setattr(turn.subprocess, "run", hang)
    rc, _ = turn.read_journal(0, 1)
    assert rc != 0 and turn.judge_journal(rc, "", "sid-1")[0] == "warn"


def test_the_module_writes_only_the_count_file() -> None:
    """The source holds one subprocess call. It opens two files to write: the
    temp file of the count and the lock beside it."""
    text = (SCRIPTS / "smoke_chat_turn.py").read_text(encoding="utf-8")
    assert text.count("subprocess.run(") == 1
    writes = re.findall(r"open\(([^,]+), ['\"][wa]", text)
    assert writes == ["tmp", 'f"{path}.lock"'], writes
    assert 'json.dump({"month": month, "turns": turns}, fh)' in text
    assert "SMOKE_COOKIE" in text  # only to strip it from the child's env


# ── 5. The persist smoke runs the turn, and no PASS follows a red turn ──────


@pytest.fixture()
def persist(monkeypatch):
    mod = _load("smoke_chat_persist")
    for k, v in {"SMOKE_BASE_URL": "https://app.example", "SMOKE_COOKIE": COOKIE,
                 "SMOKE_MEMBER_EMAIL": "smoke@x.invalid", "SMOKE_ORG_SLUG": "smoke-chat"}.items():
        monkeypatch.setenv(k, v)
    for k in ("SMOKE_CHAT_TURN", "SMOKE_CHAT_TURN_CAP_USD", "SMOKE_TURN_ONLY"):
        monkeypatch.delenv(k, raising=False)
    calls: list[tuple[str, str]] = []
    saved: dict = {}

    def fake_call(base, cookie, method, path, body=None):
        calls.append((method, path))
        if path == "/api/auth/me":
            return 200, {"email": "smoke@x.invalid", "organization": {"slug": "smoke-chat"}}
        if path == "/api/chat/sessions" and method == "GET":
            return 200, []
        if path.endswith("/messages") and method == "POST":
            saved["row"] = body[0]
            return 200, {"saved": 1}
        if path.endswith("/messages") and method == "GET":
            return 200, [{"id": saved["row"]["id"], "content": saved["row"]["content"]}]
        return 200, {}

    monkeypatch.setattr(mod, "_call", fake_call)
    turn_runs: list = []
    real = mod._turn_module

    def with_turn(rc: int):
        def loader():
            t = real()
            t.run = lambda *a, **k: (turn_runs.append(a), rc)[1]
            return t
        monkeypatch.setattr(mod, "_turn_module", loader)

    mod.calls, mod.turn_runs, mod.with_turn = calls, turn_runs, with_turn
    return mod


def test_persist_off_prints_pass_and_the_skip_line(persist, capsys) -> None:
    assert persist.main() == 0
    out = capsys.readouterr().out
    assert "skip T0 turn" in out and "PASS chat persistence" in out
    assert out.index("ok   3 read it back") < out.index("skip T0") < out.index("ok   4 delete")


def test_persist_on_with_no_cap_refuses_and_writes_nothing(persist, monkeypatch,
                                                            capsys) -> None:
    monkeypatch.setenv("SMOKE_CHAT_TURN", "1")
    assert persist.main() == 2
    out = capsys.readouterr().out
    assert out.startswith("REFUSED T0 turn:") and "PASS" not in out
    assert persist.calls == [], "a refusal writes nothing and calls nothing"


def test_a_red_turn_gives_exit_1_and_no_pass_line(persist, monkeypatch, capsys) -> None:
    monkeypatch.setenv("SMOKE_CHAT_TURN", "1")
    monkeypatch.setenv("SMOKE_CHAT_TURN_CAP_USD", "5")
    persist.with_turn(1)
    assert persist.main() == 1
    out = capsys.readouterr().out
    assert "PASS" not in out and "ok   4 delete session" in out
    assert len(persist.turn_runs) == 1


def test_turn_only_skips_the_save_steps(persist, monkeypatch, capsys) -> None:
    monkeypatch.setenv("SMOKE_CHAT_TURN", "1")
    monkeypatch.setenv("SMOKE_CHAT_TURN_CAP_USD", "5")
    monkeypatch.setenv("SMOKE_TURN_ONLY", "1")
    persist.with_turn(0)
    assert persist.main() == 0
    out = capsys.readouterr().out
    assert "PASS chat turn on" in out and "PASS chat persistence" not in out
    assert "2 save one row" not in out and "swept" not in out
    sid = persist.turn_runs[0][2]
    assert ("DELETE", f"/api/chat/sessions/{sid}") in persist.calls


def test_a_skipped_turn_alone_is_no_pass(persist, monkeypatch, capsys) -> None:
    """Task 6936: a flip said "the smoke passed" when no turn ran."""
    monkeypatch.setenv("SMOKE_CHAT_TURN", "1")
    monkeypatch.setenv("SMOKE_CHAT_TURN_CAP_USD", "5")
    monkeypatch.setenv("SMOKE_TURN_ONLY", "1")
    persist.with_turn(3)
    assert persist.main() == 3
    out = capsys.readouterr().out
    assert "PASS" not in out and "SKIP chat turn on" in out
    assert "NOTE chat ANSWERS were not checked" in out and "ok   4 delete session" in out


def test_a_skipped_turn_keeps_the_save_pass_and_says_so(persist, monkeypatch, capsys) -> None:
    monkeypatch.setenv("SMOKE_CHAT_TURN", "1")
    monkeypatch.setenv("SMOKE_CHAT_TURN_CAP_USD", "5")
    persist.with_turn(3)
    assert persist.main() == 0
    out = capsys.readouterr().out
    assert out.index("NOTE chat ANSWERS were not checked") < out.index("PASS chat persistence")


def test_turn_only_with_the_switch_off_writes_nothing(persist, monkeypatch, capsys) -> None:
    monkeypatch.setenv("SMOKE_TURN_ONLY", "1")
    assert persist.main() == 3, "nothing was checked, so it is no pass"
    out = capsys.readouterr().out
    assert "skip T0 turn" in out and "SKIP chat turn on" in out and "PASS" not in out
    assert persist.calls == [("GET", "/api/auth/me")]


# ── 6. The time bound ───────────────────────────────────────────────────────


def test_the_turn_fits_inside_its_bound(turn) -> None:
    worst = (turn.CALL_S                                  # T1
             + turn.STREAM_S + turn.STREAM_READ_S         # T2
             + turn.READ_TRIES * turn.CALL_S + (turn.READ_TRIES - 1) * turn.READ_NAP_S  # T3
             + turn.JOURNAL_S)                            # T4
    doc = turn.__doc__ or ""
    m = re.search(r"sum\s+(\d+) s", doc)
    assert m and int(m.group(1)) == worst, (worst, m and m.group(1))
    sh = (ROOT / "deploy" / "smoke_chat.sh").read_text(encoding="utf-8")
    turn_s = int(re.search(r'^SMOKE_TURN_S="\$\{SMOKE_TURN_S:-(\d+)\}"', sh, re.M).group(1))
    assert turn_s == turn.TURN_S
    assert worst < turn_s, "the module must report before the shell kills it"



# ── Task 4104: a turn that never reached the model gives its count back ─────


def test_a_refused_stream_open_gives_the_count_back(turn, capsys) -> None:
    """The 11-27 turn: the Console answered 403 at the open, so no model call
    ran. Its count would block every later turn of the month (F1)."""
    Path(turn._test_state).write_text(json.dumps({"month": "2026-11", "turns": 0}),
                                      encoding="utf-8")
    fake = Fake(status=403)
    assert _run(turn, fake, _on(turn)) == 1  # T2 still fails the smoke
    out = capsys.readouterr().out
    assert "the count is given back: 0 turns this month" in out
    assert _state(turn)["turns"] == 0


def test_a_stream_open_with_no_status_keeps_its_count(turn) -> None:
    """A status of 0 is a timeout or a lost connection. The gateway may have
    started the model, so the turn keeps its count."""
    Path(turn._test_state).write_text(json.dumps({"month": "2026-11", "turns": 0}),
                                      encoding="utf-8")
    assert _run(turn, Fake(status=0), _on(turn)) == 1
    assert _state(turn)["turns"] == 1


def test_a_stream_that_opened_keeps_its_count(turn) -> None:
    """A 200 stream may have called the model before it broke, so it counts."""
    fake = Fake(frames=[b'data: {"type":"error","message":"boom"}\n'])
    _run(turn, fake, _on(turn))
    assert _state(turn)["turns"] == 1


def test_a_good_turn_keeps_its_count(turn) -> None:
    fake = Fake()
    assert _run(turn, fake, _on(turn)) == 0
    assert _state(turn)["turns"] == 1


def test_the_give_back_never_goes_below_zero(turn) -> None:
    Path(turn._test_state).write_text(json.dumps({"month": "2026-11", "turns": 0}),
                                      encoding="utf-8")
    assert "not given back" in turn.give_back_turn(turn._test_state, "2026-11")
    assert _state(turn)["turns"] == 0
